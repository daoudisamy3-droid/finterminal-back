"""D262-a — la capitalisation de l'ÉMETTEUR B3 : calculée, comptée, son DDL rendu, PAS encore écrite.

Go de Daoudi le 2026-12-27 : coder la colonne émetteur, rendre son `ALTER`
par un script idempotent. La colonne n'est pas mappée avant l'`ALTER` de
production (même ordre que 22-3a / 22-3b et D285-a) ; D262-b l'écrit et y
branche le tri, le filtre et la bande de pairs.
"""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from sqlalchemy import text

from app.db.database import Base
from app.db.models import DiscoveryMetrics
from app.services import b3_market_cap as mc
from scripts import discovery_metrics_issuer_ddl as ddl
from scripts import refresh_b3_market_cap as script

SEANCE = date(2026, 12, 23)

# Le relevé de production du 2026-12-25 (`test_d262_capitalisation_b3.py`).
PETR3, PETR4 = 61_031_092_228.05, 39_552_000_000.0

FICHE_DEUX_CATEGORIES = {"numberCommonShares": "7.442.231.382", "numberPreferredShares": "5.446.501.379"}
FICHE_ON_SEULE = {"numberCommonShares": "5.365.304.100", "numberPreferredShares": "0"}


def _ligne(symbol, root, klass, cap, day=SEANCE):
    return {"symbol": symbol, "root": root, "class": klass, "market_cap": cap, "price_date": day}


def test_petrobras_pese_la_somme_de_ses_deux_classes_sur_chaque_ligne():
    caps = mc.issuer_market_caps(
        [_ligne("PETR3.SA", "PETR", "ON", PETR3), _ligne("PETR4.SA", "PETR", "PN", PETR4)],
        {"PETR": FICHE_DEUX_CATEGORIES},
    )
    total, statut = caps["PETR3.SA"]
    assert statut == mc.ISSUER_CAP_COMPUTED
    assert total == pytest.approx(100_583_092_228.05, rel=1e-12)
    # La même taille sur les deux lignes : c'est l'émetteur, pas une part.
    assert caps["PETR4.SA"] == caps["PETR3.SA"]


def test_un_emetteur_a_une_seule_categorie_pese_sa_ligne():
    caps = mc.issuer_market_caps(
        [_ligne("WEGE3.SA", "WEGE", "ON", 30e9)], {"WEGE": FICHE_ON_SEULE}
    )
    assert caps["WEGE3.SA"] == (30e9, mc.ISSUER_CAP_COMPUTED)


def test_une_classe_sans_chiffre_ne_laisse_JAMAIS_une_somme_partielle():
    """EQPA, mesuré le 2026-12-25 : EQPA3 a un chiffre, les deux PN non."""
    caps = mc.issuer_market_caps(
        [
            _ligne("EQPA3.SA", "EQPA", "ON", 2e9),
            _ligne("EQPA5.SA", "EQPA", "PN", None),
            _ligne("EQPA6.SA", "EQPA", "PN", None),
        ],
        {"EQPA": FICHE_DEUX_CATEGORIES},
    )
    for symbol in ("EQPA3.SA", "EQPA5.SA", "EQPA6.SA"):
        assert caps[symbol] == (None, mc.ISSUER_CAP_CLASS_WITHOUT_CAP)


def test_une_categorie_declaree_mais_non_cotee_n_est_pas_valorisee_au_cours_de_l_autre():
    caps = mc.issuer_market_caps(
        [_ligne("XPTO3.SA", "XPTO", "ON", 1e9)], {"XPTO": FICHE_DEUX_CATEGORIES}
    )
    assert caps["XPTO3.SA"] == (None, mc.ISSUER_CAP_CATEGORY_NOT_LISTED)


def test_deux_classes_closes_a_des_seances_differentes_ne_se_somment_pas():
    caps = mc.issuer_market_caps(
        [
            _ligne("PETR3.SA", "PETR", "ON", PETR3),
            _ligne("PETR4.SA", "PETR", "PN", PETR4, day=date(2026, 12, 22)),
        ],
        {"PETR": FICHE_DEUX_CATEGORIES},
    )
    assert caps["PETR3.SA"] == (None, mc.ISSUER_CAP_DIFFERENT_SESSIONS)


def test_un_emetteur_non_corrobore_n_a_pas_de_capitalisation():
    """Sans fiche, la ligne est déjà refusée : le refus se propage, rien n'est deviné."""
    caps = mc.issuer_market_caps([_ligne("EMBR3.SA", "EMBR", "ON", None)], {"EMBR": None})
    assert caps["EMBR3.SA"] == (None, mc.ISSUER_CAP_CLASS_WITHOUT_CAP)


def test_le_script_compte_ce_qu_il_ecrirait_racine_par_racine():
    scope = [
        {"symbol": "PETR3.SA", "root": "PETR", "class": "ON"},
        {"symbol": "PETR4.SA", "root": "PETR", "class": "PN"},
        {"symbol": "WEGE3.SA", "root": "WEGE", "class": "ON"},
    ]
    rows = [
        {"symbol": "PETR3.SA", "market_cap": PETR3, "price_date": SEANCE},
        {"symbol": "PETR4.SA", "market_cap": PETR4, "price_date": SEANCE},
        {"symbol": "WEGE3.SA", "market_cap": 30e9, "price_date": SEANCE},
    ]
    b3 = {
        "PETR": {"supplement": FICHE_DEUX_CATEGORIES, "detail": None},
        "WEGE": {"supplement": FICHE_ON_SEULE, "detail": None},
    }
    counters = script.issuer_counters(scope, rows, b3)
    assert counters["racines_par_statut"] == {mc.ISSUER_CAP_COMPUTED: 2}
    petr = counters["racines_a_plusieurs_lignes"]["PETR"]
    assert petr["emetteur_usd"] == pytest.approx(100_583_092_228.05, rel=1e-12)
    assert set(counters["racines_a_plusieurs_lignes"]) == {"PETR"}


def test_les_lignes_ecrites_ne_portent_PAS_la_colonne_emetteur():
    """L'upsert nomme chaque clé des lignes : une clé non mappée y ferait échouer
    l'écriture, et une clé mappée avant l'`ALTER` ferait tomber la production."""
    scope = [{"symbol": "WEGE3.SA", "trading_code": "WEGE3", "root": "WEGE", "class": "ON"}]
    rows, counters = script.build_rows(
        scope, {}, {"WEGE": {"supplement": None, "detail": None}}, {}, ({}, {}), SEANCE
    )
    assert not any(key.startswith("issuer_") for key in rows[0])
    assert counters["capitalisation_emetteur"]["racines_par_statut"] == {
        mc.ISSUER_CAP_CLASS_WITHOUT_CAP: 1
    }


# --- Le script DDL ----------------------------------------------------------


def test_une_base_sans_les_colonnes_rend_leur_alter():
    state, reasons, to_add = ddl.check_state(
        table_exists=True, columns_present={"symbol", "market_cap"}
    )
    assert state == "ddl_required"
    assert to_add == ["issuer_market_cap", "issuer_market_cap_status"]
    assert reasons == [
        "colonne discovery_metrics.issuer_market_cap absente",
        "colonne discovery_metrics.issuer_market_cap_status absente",
    ]


def test_une_base_a_moitie_posee_ne_rend_que_ce_qui_manque():
    assert ddl.check_state(
        table_exists=True, columns_present={"issuer_market_cap"}
    )[2] == ["issuer_market_cap_status"]


def test_une_base_qui_porte_les_colonnes_n_a_rien_a_faire():
    assert ddl.check_state(
        table_exists=True,
        columns_present={"symbol", "issuer_market_cap", "issuer_market_cap_status"},
    ) == ("ok", [], [])


def test_sans_la_table_aucun_ddl_n_est_rendu(capsys):
    state, reasons, to_add = ddl.check_state(table_exists=False, columns_present=set())
    assert (state, to_add) == ("refused", [])
    assert ddl.report(state, reasons, to_add) == 2
    assert "ALTER" not in capsys.readouterr().out


def test_le_ddl_est_rejouable_et_tient_en_une_transaction():
    rendered = ddl.required_ddl()
    assert rendered.startswith("BEGIN;") and rendered.endswith("COMMIT;")
    assert (
        "ALTER TABLE discovery_metrics ADD COLUMN IF NOT EXISTS issuer_market_cap DOUBLE PRECISION"
        in rendered
    )
    assert (
        "ALTER TABLE discovery_metrics ADD COLUMN IF NOT EXISTS issuer_market_cap_status VARCHAR"
        in rendered
    )
    assert "DROP" not in rendered and "UPDATE" not in rendered


def test_le_rapport_sort_en_2_avec_le_ddl_puis_en_0(capsys):
    assert ddl.report(*ddl.check_state(table_exists=True, columns_present={"symbol"})) == 2
    assert "issuer_market_cap DOUBLE PRECISION" in capsys.readouterr().out
    assert (
        ddl.report(*ddl.check_state(table_exists=True, columns_present=set(ddl.COLUMNS)))
        == 0
    )


def test_print_rend_le_ddl_sans_base(capsys):
    assert ddl.main(["--print"]) == 0
    assert "issuer_market_cap_status" in capsys.readouterr().out


def test_sans_base_le_script_sort_en_3(monkeypatch):
    monkeypatch.setattr(ddl.db_module, "engine", None)
    assert ddl.main([]) == 3


def test_les_colonnes_ne_sont_pas_mappees_avant_le_ddl():
    """La garde de l'ordre : mappées avant l'`ALTER` de production, toute lecture
    de `discovery_metrics` (le screener, les pairs) sortirait en « column does
    not exist ». Ce test tombe le jour où D262-b les mappe — c'est voulu : ce
    jour-là, le script doit sortir en 0 sur la production, et le test se
    retourne en disant pourquoi."""
    for name in ddl.COLUMNS:
        assert name not in DiscoveryMetrics.__table__.columns


def test_le_type_rendu_est_celui_de_market_cap():
    """La somme se compare à `market_cap` : même type, sinon le tri mêle deux précisions."""
    from sqlalchemy.dialects import postgresql

    rendered = DiscoveryMetrics.__table__.c.market_cap.type.compile(dialect=postgresql.dialect())
    assert rendered == "FLOAT"  # `Float` SQLAlchemy = double precision sous Postgres
    assert ddl.COLUMNS["issuer_market_cap"] == "DOUBLE PRECISION"


# --- Sur un vrai Postgres ---------------------------------------------------


def _pg_engine():
    from tests.db_guard import make_engine

    return make_engine("d262_issuer_ddl_test")


def test_sur_postgres_le_script_voit_la_table_nue_puis_les_colonnes_posees():
    engine = _pg_engine()
    schema = "d262_issuer_ddl_test"

    async def _go():
        async with engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            await conn.run_sync(Base.metadata.create_all, tables=[DiscoveryMetrics.__table__])
        try:
            async with engine.connect() as conn:
                await conn.execute(text(f'SET search_path TO "{schema}"'))
                avant = ddl.check_state(**await ddl.read_state(conn))
            for _ in range(2):  # `IF NOT EXISTS` : rejouable sans erreur
                async with engine.begin() as conn:
                    await conn.execute(text(f'SET LOCAL search_path TO "{schema}"'))
                    raw = (await conn.get_raw_connection()).driver_connection
                    for statement in ddl.required_ddl().split(";\n\n")[1:-1]:
                        await raw.execute(statement)
            async with engine.connect() as conn:
                await conn.execute(text(f'SET search_path TO "{schema}"'))
                apres = ddl.check_state(**await ddl.read_state(conn))
        finally:
            async with engine.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
            await engine.dispose()
        return avant, apres

    avant, apres = asyncio.run(_go())
    assert avant[0] == "ddl_required" and avant[2] == list(ddl.COLUMNS)
    assert apres == ("ok", [], [])
