"""`universe` alimentée depuis B3 — ce qui est écrit, et surtout ce qui ne l'est pas.

Aucun réseau, aucune base de production. Les fiches `GetDetail` sont RÉELLES,
figées par `python -m scripts.extract_b3_universe_fixtures` ; chacune protège
une décision nommée dans le docstring de ce script.

Décision : `docs/b3-universe.md`. Mesures : `docs/phase0/b3-universe-orphelins.md`
et le JSON des 180 orphelins qui l'accompagne.

**Le test le plus important du module est le premier** : une ligne
`provenance='financedatabase'` est intouchable par cette ingestion. Tout le
reste protège des `null` honnêtes.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.dialects import postgresql

from app.db.models import Universe
from app.models.universe import (
    PROVENANCE_B3_LISTED,
    PROVENANCE_FINANCEDATABASE,
    SNAPSHOT_SOURCE_B3,
)
from app.services import b3_universe as bu
from scripts.refresh_b3_universe import REQUIRED_COLUMNS, REQUIRED_DDL, build_upsert

FIXTURES = Path(__file__).parent / "fixtures" / "b3"
DETAILS = json.loads(
    (FIXTURES / "universe_details.json").read_text(encoding="utf-8")
)["fiches"]

AESO = DETAILS["26174"]
AZEV = DETAILS["11975"]
MOVI = DETAILS["23825"]
AZUL = DETAILS["24112"]
BIOM = DETAILS["19305"]
BBDC = DETAILS["906"]
VIDE = DETAILS["999999"]

TODAY = date(2026, 10, 3)


def _row(symbol: str, detail: dict | None, **kwargs):
    return bu.build_row(symbol=symbol, detail=detail, today=TODAY, **kwargs)


# ---------------------------------------------------------------------------
# LE test : une ligne FinanceDatabase est intouchable
# ---------------------------------------------------------------------------


def test_the_upsert_NEVER_updates_an_existing_line():
    """`ON CONFLICT (symbol) DO NOTHING`, et aucune clause `SET` nulle part.

    C'est la garde centrale du chantier : `universe` porte 112 687 lignes
    FinanceDatabase, et cette ingestion n'en ajoute que 177. Un
    `DO UPDATE` — la forme qu'a `refresh_universe`, et qu'on recopie
    d'instinct — effacerait le `sector` GICS, l'`industry` et la catégorie de
    capitalisation de toute ligne que la CVM rattraperait un jour, pour les
    remplacer par les `null` que A3 et A6 imposent aux lignes B3.
    """
    sql = str(
        build_upsert([_row("AESO3.SA", AESO)]).compile(
            dialect=postgresql.dialect()
        )
    )
    assert "ON CONFLICT (symbol) DO NOTHING" in sql
    assert "DO UPDATE" not in sql
    assert "excluded." not in sql


def test_an_existing_financedatabase_line_survives_the_ingestion_ON_A_REAL_ENGINE():
    """Le comportement, pas la forme du SQL : sur un moteur réel, la ligne
    FinanceDatabase ressort intacte, et la ligne B3 absente est insérée.

    `build_upsert` accepte un constructeur d'`insert` pour cette raison et
    pour elle seule — même seam que le `limiter` injectable d'`EDGARService`,
    qui n'existe que pour que les tests puissent le neutraliser. Postgres n'est
    pas joignable depuis la suite (`tests/db_guard.py` vide `DATABASE_URL`), et
    une garde dont on ne vérifie que la chaîne SQL n'est vérifiée qu'à moitié.
    """
    import asyncio

    from sqlalchemy.dialects.sqlite import insert as sqlite_insert
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import select

    async def scenario() -> tuple[tuple, int]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Universe.__table__.create)
            await conn.execute(
                Universe.__table__.insert(),
                [
                    {
                        "symbol": "AESO3.SA",
                        "name": "Ligne FinanceDatabase",
                        "sector": "Utilities",
                        "industry": "Electric Utilities",
                        "country": "Brazil",
                        "market_cap": "Mid Cap",
                        "exchange": "SAO",
                        "mic": "BVMF",
                        "summary": "resume amont",
                        "delisted": False,
                        "snapshot_date": date(2026, 8, 2),
                        "snapshot_date_source": "github_commit",
                        "provenance": PROVENANCE_FINANCEDATABASE,
                    }
                ],
            )
            await conn.execute(
                build_upsert(
                    [_row("AESO3.SA", AESO), _row("AZUL99.SA", AZUL)],
                    insert=sqlite_insert,
                )
            )
        async with engine.connect() as conn:
            gardee = (
                await conn.execute(
                    select(
                        Universe.name,
                        Universe.sector,
                        Universe.market_cap,
                        Universe.summary,
                        Universe.provenance,
                        Universe.snapshot_date_source,
                    ).where(Universe.symbol == "AESO3.SA")
                )
            ).one()
            total = (
                await conn.execute(select(Universe.symbol))
            ).scalars().all()
        await engine.dispose()
        return tuple(gardee), len(total)

    gardee, total = asyncio.run(scenario())
    # Pas un champ n'a bougé — y compris `provenance` et la source de date.
    assert gardee == (
        "Ligne FinanceDatabase",
        "Utilities",
        "Mid Cap",
        "resume amont",
        PROVENANCE_FINANCEDATABASE,
        "github_commit",
    )
    # Et la ligne vraiment absente, elle, est bien entrée.
    assert total == 2


def test_the_script_refuses_to_write_without_the_column_and_RENDERS_the_DDL():
    """`create_all` n'ajoute jamais une colonne à une table qui existe déjà :
    sans cette garde, l'ingestion échouerait à l'`INSERT`, en production, sur
    un message de driver. C'est le comportement qu'a eu `refresh_b3_market_cap`
    pour ses trois colonnes de change, et il a bien servi.

    **`upstream_confirmed_at` a rejoint la liste le 2026-10-10**, parce que
    `build_row` la NOMME désormais — à `null`, décidé : FinanceDatabase ne porte
    pas ces symboles, donc cet ingesteur n'observe rien en amont. Un `INSERT`
    qui nomme une colonne absente échoue sur un message de driver au lieu de ce
    refus. Le test épingle l'INVARIANT — toute colonne que ce script écrit est
    exigée et son DDL est rendu — et pas un effectif de colonnes.
    """
    from app.db.models import Universe

    assert set(REQUIRED_COLUMNS) == {"provenance", "upstream_confirmed_at"}
    # Toute colonne exigée existe vraiment dans le modèle : une faute de frappe
    # ferait refuser l'écriture pour toujours.
    assert set(REQUIRED_COLUMNS) <= {c.name for c in Universe.__table__.columns}
    assert "ALTER TABLE universe" in REQUIRED_DDL
    for colonne in REQUIRED_COLUMNS:
        assert colonne in REQUIRED_DDL, colonne
    assert "NOT NULL" in REQUIRED_DDL
    assert f"'{PROVENANCE_FINANCEDATABASE}'" in REQUIRED_DDL
    # `upstream_confirmed_at` est l'INVERSE délibéré : aucun défaut, parce
    # qu'aucune valeur n'est juste sur les lignes existantes — personne n'a
    # observé l'amont pour elles, et `null` est la seule réponse honnête.
    confirmation = REQUIRED_DDL[REQUIRED_DDL.index("upstream_confirmed_at"):]
    assert "NOT NULL" not in confirmation
    assert "DEFAULT" not in confirmation.upper()
    # L'index est dans le DDL : la colonne est filtrée par /health et par le
    # planificateur, sur 112 864 lignes dont 177 la portent.
    assert REQUIRED_DDL.count("CREATE INDEX") == len(REQUIRED_COLUMNS)


# ---------------------------------------------------------------------------
# La garde à trois témoins — le troisième est obligatoire ET suffisant
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "symbol, detail",
    [("AZEV11.SA", AZEV), ("AZEV12.SA", AZEV), ("MOVI9.SA", MOVI)],
)
def test_a_line_B3_does_not_declare_is_refused_BY_NAME(symbol: str, detail: dict):
    """Les trois refus mesurés le 2026-10-03, et la fiche est pourtant servie.

    B3 répond 200, la fiche est complète, le `codeCVM` est vrai — rien dans la
    réponse ne signale quoi que ce soit. Seule la confrontation du code de
    négociation aux codes DÉCLARÉS refuse ces lignes.
    """
    assert detail is not None and detail.get("companyName")
    assert bu.refusal(detail, symbol) == bu.REFUS_CODE_NON_DECLARE


@pytest.mark.parametrize(
    "symbol", ["AESO3.SA", "AZUL19.SA", "AZUL97.SA", "AZUL99.SA", "BBDC10.SA"]
)
def test_a_line_B3_declares_is_accepted(symbol: str):
    detail = AESO if symbol.startswith("AESO") else (AZUL if symbol.startswith("AZUL") else BBDC)
    assert bu.refusal(detail, symbol) is None


def test_an_empty_sheet_is_its_own_named_refusal():
    """`b3_fiche_vide` et `trading_code_not_declared` ne se diagnostiquent pas
    pareil : l'un dit que B3 n'a rien servi, l'autre qu'elle a servi autre
    chose. Les fondre sous une seule raison perdrait celle qui agit."""
    assert VIDE is None
    assert bu.refusal(VIDE, "AESO3.SA") == bu.REFUS_FICHE_VIDE
    assert bu.REFUS_FICHE_VIDE != bu.REFUS_CODE_NON_DECLARE


# ---------------------------------------------------------------------------
# A3 — le secteur B3 n'entre PAS dans `sector` / `industry`
# ---------------------------------------------------------------------------


def test_sector_and_industry_stay_NULL_on_a_B3_line():
    """`universe.sector` porte du GICS en anglais et ALIMENTE un filtre servi.

    B3 sert sa propre taxonomie, en portugais, à trois niveaux, et
    `industryClassificationEng` est `null` sur les 177 fiches mesurées. L'y
    écrire empoisonnerait le filtre : `sector=Utilities` ne trouverait plus
    `AESO3`, et la liste des secteurs gagnerait des valeurs portugaises à côté
    des onze GICS. Un `null` se voit ; une valeur dans la mauvaise langue se
    propage.
    """
    row = _row("AESO3.SA", AESO)
    assert row["sector"] is None
    assert row["industry"] is None
    # La classification existe pourtant, et elle n'est pas perdue : elle part
    # dans `summary`, qui n'alimente aucun filtre.
    assert AESO["industryClassification"].count("/") == 2
    assert AESO["industryClassificationEng"] is None
    assert AESO["industryClassification"] in row["summary"]


def test_market_cap_stays_NULL_because_it_is_a_CATEGORY_not_an_amount():
    """`universe.market_cap` est un libellé du vocabulaire FinanceDatabase
    (« Large Cap »…), pas un montant. B3 n'en sert aucun, et le montant vit
    déjà ailleurs (`discovery_metrics.market_cap_usd`). On ne l'invente pas."""
    assert _row("AESO3.SA", AESO)["market_cap"] is None


# ---------------------------------------------------------------------------
# A4 — `summary` reçoit les mots de B3, et rien d'autre
# ---------------------------------------------------------------------------


def test_summary_is_the_classification_then_the_activity():
    row = _row("AESO3.SA", AESO)
    assert row["summary"] == (
        f"{AESO['industryClassification']}. {AESO['activity']}"
    )


@pytest.mark.parametrize("activity", [None, "", "   "])
def test_summary_is_the_classification_ALONE_when_activity_is_missing(activity):
    """Pas de point orphelin, pas de « None » sérialisé : un champ qu'on n'a
    pas ne laisse aucune trace dans le texte servi."""
    fiche = {**AESO, "activity": activity}
    assert _row("AESO3.SA", fiche)["summary"] == AESO["industryClassification"]


def test_summary_is_NULL_when_B3_serves_neither_field():
    fiche = {**AESO, "activity": None, "industryClassification": None}
    assert _row("AESO3.SA", fiche)["summary"] is None


# ---------------------------------------------------------------------------
# A5 — les suffixes de droit/reçu sont ÉCRITS, et COMPTÉS
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "symbol, suffixe",
    [
        ("AESO3.SA", "3"),
        ("AZEV11.SA", "11"),
        ("BBDC10.SA", "10"),
        ("BBDC9.SA", "9"),
        ("AZUL97.SA", "97"),
        ("CRPG5B.SA", "5B"),
    ],
)
def test_the_class_suffix_is_what_follows_the_FOUR_letter_root(symbol, suffixe):
    """`BBDC10` n'est pas « BBDC1, classe 0 » : la racine B3 fait quatre
    caractères, le reste est le code de classe. Le lire autrement rangerait un
    reçu de souscription parmi les actions ordinaires."""
    assert bu.class_suffix(symbol) == suffixe


def test_a_right_or_receipt_line_is_WRITTEN_and_merely_counted():
    """On les écrit. Les refuser demanderait de classer une ligne SUR SON
    SUFFIXE, c'est-à-dire l'heuristique de libellé que ce dépôt s'interdit
    (`b3_listed` : « un champ écrit par la place à côté de l'identifiant,
    jamais une comparaison de libellés »). B3 DÉCLARE ces codes et la garde à
    trois témoins les confirme."""
    row = _row("AZUL99.SA", AZUL)
    assert row["symbol"] == "AZUL99.SA" and row["delisted"] is False
    assert bu.is_right_or_receipt("AZUL99.SA") is True
    assert bu.is_right_or_receipt("AESO3.SA") is False


def test_the_right_and_receipt_suffixes_are_exactly_those_A5_named():
    """Le recensement de A5, figé. Un suffixe ajouté ici change un compte
    publié dans la doc : il doit être une décision, pas un glissement."""
    assert bu.RIGHT_OR_RECEIPT_SUFFIXES == frozenset(
        {"9", "10", "12", "13", "14", "98", "99"}
    )


def test_the_census_counts_the_suffixes_A5_did_NOT_name():
    """MESURE CONTRAIRE À LA SPEC, servie plutôt que tue.

    Le recensement de A5 énumère 14 suffixes pour 170 lignes ; les 177
    corroborés en portent **20**, et les six absents (`6B`, `7`, `19`, `97`,
    `15`, `4B`, 7 lignes) comprennent `AZUL97`, qui appartient à la même
    famille `9x` de reçus de souscription que `98` et `99`. Le compteur sépare
    donc ce que A5 a tranché de ce qu'il n'a pas vu, au lieu d'élargir en
    silence un ensemble qui porte un chiffre publié.
    """
    recense = bu.suffix_census(
        ["AESO3.SA", "AZUL99.SA", "AZUL97.SA", "AZUL19.SA", "BBDC9.SA"]
    )
    assert recense["droits_recus"] == 2  # AZUL99, BBDC9
    assert recense["hors_recensement_A5"] == {"97": 1, "19": 1}
    assert recense["par_suffixe"]["3"] == 1


# ---------------------------------------------------------------------------
# A6 — les autres colonnes, et A2 — la date
# ---------------------------------------------------------------------------


def test_the_row_carries_exactly_the_columns_A6_decided():
    row = _row("AESO3.SA", AESO)
    assert row["symbol"] == "AESO3.SA"  # la clé de jointure du screener
    assert row["name"] == AESO["companyName"]
    assert row["country"] == "Brazil"
    assert row["exchange"] == "SAO"
    assert row["mic"] == "BVMF"
    assert row["delisted"] is False
    assert row["snapshot_date"] == TODAY
    assert row["snapshot_date_source"] == SNAPSHOT_SOURCE_B3
    assert row["provenance"] == PROVENANCE_B3_LISTED
    # Et rien de plus : une colonne de `universe` oubliée ici sortirait à sa
    # valeur par défaut sans que personne l'ait décidé.
    #
    # **`isin` est le seul écart, et il est DÉCIDÉ.** La colonne est arrivée le
    # 2026-11-01 pour la liste d'exclusion, remplie par l'amont
    # FinanceDatabase ; l'API B3 ne sert aucun identifiant d'instrument dans
    # les deux fiches que ce script lit. L'omettre est sans danger ici — et
    # seulement ici — parce que cet upsert est un `ON CONFLICT DO NOTHING` :
    # il ne peut écraser aucun ISIN déjà écrit, contrairement au `DO UPDATE` de
    # `refresh_universe`, qui doit nommer la colonne explicitement. Les 128
    # lignes `b3_listed` restent donc à `null`, comme leur
    # `upstream_confirmed_at`, et c'est le trou nommé dans
    # `docs/universe-withdrawn-upstream.md`.
    assert set(row) == {c.name for c in Universe.__table__.columns} - {"isin"}


def test_the_name_is_companyName_and_NOT_tradingName():
    """`tradingName` est un nom de NÉGOCIATION (`AESOPERACOES`), pas la raison
    sociale. Les deux sont servis sur 177 fiches ; seul le premier est un nom
    de société."""
    row = _row("AESO3.SA", AESO)
    assert row["name"] == "AUREN OPERAÇÕES S.A."
    assert row["name"] != AESO["tradingName"]


def test_the_B3_snapshot_source_is_a_NEW_value_and_not_the_failure_one():
    """B3 ne date pas son annuaire — mesuré : `lastDate` horodate la FICHE
    (131 valeurs distinctes, toutes du jour) et `dateQuotation` est la date de
    PREMIÈRE cotation. La date d'une ligne B3 est donc celle de l'ingestion, et
    ce n'est pas un échec de lecture.

    Réutiliser `ingestion_run` serait mentir : cette valeur-là signifie « l'API
    GitHub était indisponible », un incident.
    """
    from app.models.universe import SNAPSHOT_SOURCE_RUN

    assert SNAPSHOT_SOURCE_B3 == "b3_get_detail_run"
    assert SNAPSHOT_SOURCE_B3 != SNAPSHOT_SOURCE_RUN


# ---------------------------------------------------------------------------
# A1 — la provenance est une COLONNE, et `refresh_universe` l'écrit
# ---------------------------------------------------------------------------


def test_provenance_is_a_NOT_NULL_indexed_column_with_a_server_default():
    column = Universe.__table__.c.provenance
    assert column.nullable is False
    assert column.index is True
    assert column.server_default is not None
    assert PROVENANCE_FINANCEDATABASE in str(column.server_default.arg)


def test_a_row_written_WITHOUT_provenance_lands_as_financedatabase():
    """Le défaut PYTHON porte les inserts ORM, le défaut SERVEUR porte le DDL.

    Les deux sont nécessaires et ne couvrent pas le même chemin :
    `server_default` écrit `'financedatabase'` sur les 112 687 lignes au moment
    de l'`ALTER TABLE` et sur tout `INSERT` SQL brut qui omet la colonne ;
    `default` est ce qui fait qu'un `Universe.__table__.insert()` sans la clé —
    la forme qu'ont les fixtures `watchlist` et toutes celles à venir — n'arrive
    pas en `NULL` sur une colonne `NOT NULL`. Retirer l'un des deux en le
    croyant redondant casse l'autre chemin, et ce test est là pour ça.

    **ET LA MOITIÉ QUI COMPTE VRAIMENT : une clé PRÉSENTE à `None` est
    refusée, et aucun défaut ne peut la rattraper.** SQLAlchemy ne substitue un
    défaut qu'à une clé ABSENTE. C'est exactement ce qui a fait rougir la CI de
    ce lot : `tests/test_screener_bresil.py` bâtit ses lignes sur un
    `{colonne: None for ...}`, qui défait le défaut par construction. La
    correction appartenait donc à la fixture, pas à la colonne — et sans ce
    second volet, quelqu'un « réparerait » le cas en rendant la colonne
    nullable, ce qui rouvrirait la vraie faille : une ligne d'univers dont on
    ne sait plus qui l'a fournie.
    """
    import asyncio

    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.ext.asyncio import create_async_engine

    base = {
        "name": "Sans provenance",
        "country": "Brazil",
        "exchange": "SAO",
        "mic": "BVMF",
        "delisted": False,
        "snapshot_date": date(2026, 10, 3),
        "snapshot_date_source": "github_commit",
    }

    async def scenario() -> tuple[str | None, bool]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Universe.__table__.create)
            # 1. clé ABSENTE : le défaut Python doit la remplir.
            await conn.execute(
                Universe.__table__.insert(), [{**base, "symbol": "ABSENTE.SA"}]
            )
        refuse = False
        try:
            async with engine.begin() as conn:
                # 2. clé PRÉSENTE à None : aucun défaut ne s'applique.
                await conn.execute(
                    Universe.__table__.insert(),
                    [{**base, "symbol": "NULL.SA", "provenance": None}],
                )
        except IntegrityError:
            refuse = True
        async with engine.connect() as conn:
            servi = (
                await conn.execute(
                    select(Universe.provenance).where(
                        Universe.symbol == "ABSENTE.SA"
                    )
                )
            ).scalar_one()
        await engine.dispose()
        return servi, refuse

    servi, refuse = asyncio.run(scenario())
    assert servi == PROVENANCE_FINANCEDATABASE
    assert refuse is True, (
        "une clé posée à None doit être REFUSÉE : si elle passait, une ligne "
        "d'univers existerait sans qu'on sache qui l'a fournie"
    )
    # Les deux défauts sont déclarés, et chacun couvre un chemin différent.
    column = Universe.__table__.c.provenance
    assert column.default is not None and column.server_default is not None
    assert column.default.arg == PROVENANCE_FINANCEDATABASE


def test_provenance_is_served_by_to_dict():
    row = Universe(**_row("AESO3.SA", AESO))
    assert row.to_dict()["provenance"] == PROVENANCE_B3_LISTED


def test_refresh_universe_writes_its_provenance_EXPLICITLY():
    """Sans ça, une ligne B3 que FinanceDatabase rattraperait un jour garderait
    une provenance devenue FAUSSE — et une provenance fausse ne se remarque
    pas, contrairement à une absente. `docs/cvm-bresil.md` §6.3 dit que le trou
    est celui de l'amont, et un amont se répare."""
    from scripts.refresh_universe import build_rows
    import pandas as pd

    frame = pd.DataFrame(
        [
            {
                "symbol": "AESO3.SA",
                "name": "AUREN",
                "summary": "",
                "sector": "Utilities",
                "industry": "Electric Utilities",
                "exchange": "SAO",
                "mic": "BVMF",
                "country": "Brazil",
                "market_cap": "Mid Cap",
                "delisted": False,
            }
        ]
    )
    rows, _ = build_rows([("SAO.csv", frame)], date(2026, 9, 13), "github_commit")
    assert rows[0]["provenance"] == PROVENANCE_FINANCEDATABASE

    from scripts.refresh_universe import build_upsert as universe_upsert

    sql = str(universe_upsert(rows).compile(dialect=postgresql.dialect()))
    assert "provenance = excluded.provenance" in sql


# ---------------------------------------------------------------------------
# A7 — la cadence, le seuil, et le lecteur du seuil
# ---------------------------------------------------------------------------


def test_the_job_is_registered_with_its_own_dataset_and_lock():
    from app import config
    from app.routes.health import _FRESHNESS_SOURCES
    from app.services.scheduled_refresh import JOBS

    job = JOBS["b3_universe"]
    assert job.dataset == "universe_b3_listed"
    assert job.scheduled and job.where == "railway"
    assert job.cron == "0 2 1 * *"
    assert job.steps == (("scripts.refresh_b3_universe", "--apply"),)
    assert config.FRESHNESS_MAX_AGE_DAYS[job.dataset] == 45
    assert job.dataset in _FRESHNESS_SOURCES
    assert len({j.lock_key for j in JOBS.values()}) == len(JOBS)


def test_the_b3_slice_of_universe_is_aged_SEPARATELY_from_the_upstream_one():
    """Deux jeux dans une même table, deux cadences, deux pannes.

    `universe` est daté par la tranche la plus VIEILLE de FinanceDatabase (85
    CSV, de 7 à 110 jours) ; la tranche B3 est réécrite tous les mois par un
    autre job. Sans filtre propre, un `min()` global daterait la tranche B3 de
    110 jours et un `max()` daterait l'univers du jour — les deux faux, dans
    les deux sens.
    """
    from app.routes.health import _FRESHNESS_FILTERS, _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS, _SNAPSHOT_FILTERS

    amont, b3 = "universe", "universe_b3_listed"
    assert _FRESHNESS_SOURCES[amont] is _FRESHNESS_SOURCES[b3]  # même colonne
    # LES DEUX sont filtrés, et c'est la moitié qu'on oublie : restreindre la
    # tranche neuve sans restreindre l'ancienne laisse la neuve dater
    # l'ancienne (cf. le test de l'inertie du planificateur, plus bas).
    assert b3 in _FRESHNESS_FILTERS and amont in _FRESHNESS_FILTERS
    # Les deux registres décrivent la même chose et rien ne garantit qu'ils
    # restent en phase — sauf ce test.
    assert set(_FRESHNESS_FILTERS) == set(_SNAPSHOT_FILTERS)
    assert _SNAPSHOT_COLUMNS[b3] is _FRESHNESS_SOURCES[b3]


def test_the_monthly_b3_job_does_NOT_make_the_quarterly_universe_job_INERT():
    """La panne MUETTE que ce chantier aurait créée sans filtre sur l'amont.

    `read_snapshot_date` lit `max(snapshot_date)`. Les deux jeux partagent la
    table : sans filtre, l'ingestion B3 du mois rendrait l'univers
    FinanceDatabase « vieux de 0 jour » pour une garde de 60, donc le job
    trimestriel refuserait de travailler — **à chaque fois, et pour
    toujours**. Rien ne casse, rien ne crie : le jeu vieillit sans fin.
    """
    import asyncio

    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.services.scheduled_refresh import JOBS, decide
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS, _SNAPSHOT_FILTERS

    aujourdhui = date(2026, 10, 3)

    async def lire() -> tuple[date | None, date | None]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        base = {
            "country": "Brazil",
            "exchange": "SAO",
            "mic": "BVMF",
            "delisted": False,
        }
        async with engine.begin() as conn:
            await conn.run_sync(Universe.__table__.create)
            await conn.execute(
                Universe.__table__.insert(),
                [
                    {
                        **base,
                        "symbol": "PETR4.SA",
                        "snapshot_date": date(2026, 6, 1),  # amont vieux
                        "snapshot_date_source": "github_commit",
                        "provenance": PROVENANCE_FINANCEDATABASE,
                    },
                    {
                        **base,
                        "symbol": "AESO3.SA",
                        "snapshot_date": aujourdhui,  # B3 du jour
                        "snapshot_date_source": SNAPSHOT_SOURCE_B3,
                        "provenance": PROVENANCE_B3_LISTED,
                    },
                ],
            )
        colonne = _SNAPSHOT_COLUMNS["universe"]
        async with engine.connect() as conn:
            sans = (await conn.execute(select(func.max(colonne)))).scalar_one()
            avec = (
                await conn.execute(
                    select(func.max(colonne)).where(_SNAPSHOT_FILTERS["universe"])
                )
            ).scalar_one()
        await engine.dispose()
        return sans, avec

    sans_filtre, avec_filtre = asyncio.run(lire())
    assert sans_filtre == aujourdhui  # la tranche B3 masque l'amont
    assert avec_filtre == date(2026, 6, 1)

    job = JOBS["universe"]
    assert decide(job, snapshot_date=sans_filtre, today=aujourdhui).should_run is False
    assert decide(job, snapshot_date=avec_filtre, today=aujourdhui).should_run is True


def test_the_b3_filter_is_the_PROVENANCE_column_and_not_a_symbol_suffix():
    """Le discriminant est un champ écrit par l'ingestion, jamais une
    comparaison de libellés : `universe` porte déjà 1 453 lignes `.SA` venues
    de FinanceDatabase, dont 659 BDR. Filtrer sur le suffixe daterait la
    tranche B3 avec l'âge de l'amont, c'est-à-dire exactement l'inverse de ce
    que le filtre existe pour faire."""
    from app.routes.health import _FRESHNESS_FILTERS

    clause = str(_FRESHNESS_FILTERS["universe_b3_listed"])
    assert "provenance" in clause
    assert ".SA" not in clause


def test_the_b3_age_ignores_the_financedatabase_lines_ON_A_REAL_ENGINE():
    """Sur un moteur réel : c'est la REQUÊTE du planificateur qui est testée,
    pas le registre. Scénario : l'amont est du jour, la tranche B3 a deux mois.
    Sans filtre, le planificateur la croirait fraîche et ne travaillerait
    jamais."""
    import asyncio

    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.routes.health import _FRESHNESS_FILTERS, _FRESHNESS_SOURCES

    async def scenario() -> tuple[date | None, date | None]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        base = {
            "country": "Brazil",
            "exchange": "SAO",
            "mic": "BVMF",
            "delisted": False,
            "snapshot_date_source": "github_commit",
        }
        async with engine.begin() as conn:
            await conn.run_sync(Universe.__table__.create)
            await conn.execute(
                Universe.__table__.insert(),
                [
                    {
                        **base,
                        "symbol": "PETR4.SA",
                        "snapshot_date": date(2026, 10, 3),
                        "provenance": PROVENANCE_FINANCEDATABASE,
                    },
                    {
                        **base,
                        "symbol": "AESO3.SA",
                        "snapshot_date": date(2026, 8, 1),
                        "snapshot_date_source": SNAPSHOT_SOURCE_B3,
                        "provenance": PROVENANCE_B3_LISTED,
                    },
                ],
            )
        colonne = _FRESHNESS_SOURCES["universe_b3_listed"]
        async with engine.connect() as conn:
            sans = (await conn.execute(select(func.max(colonne)))).scalar_one()
            avec = (
                await conn.execute(
                    select(func.max(colonne)).where(
                        _FRESHNESS_FILTERS["universe_b3_listed"]
                    )
                )
            ).scalar_one()
        await engine.dispose()
        return sans, avec

    sans_filtre, avec_filtre = asyncio.run(scenario())
    assert sans_filtre == date(2026, 10, 3)  # l'amont masque la tranche B3
    assert avec_filtre == date(2026, 8, 1)  # le filtre la rend visible


# ---------------------------------------------------------------------------
# D27 — une ligne B3 déjà écrite se RELIT, sinon la tranche vieillit toujours
# ---------------------------------------------------------------------------


def _run_refresh_on_a_real_engine(monkeypatch, argv, details):
    """`main()` sur un moteur réel : deux lignes B3 et une FinanceDatabase du
    2026-10-03, toutes dans `cvm_financial_metrics` — donc AUCUN orphelin,
    l'état de la production depuis la première ingestion."""
    import asyncio

    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import StaticPool

    from app.db.models import CvmFinancialMetrics
    from scripts import refresh_b3_universe as script

    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    cvm = {"AESO3.SA": 26174, "AZUL99.SA": 24112, "BIOM3.SA": 19305}

    async def setup() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Universe.__table__.create)
            await conn.run_sync(CvmFinancialMetrics.__table__.create)
            await conn.execute(
                CvmFinancialMetrics.__table__.insert(),
                [
                    dict(
                        symbol=symbol,
                        cnpj=symbol,
                        cvm_code=code,
                        source="cvm_dfp",
                        currency="BRL",
                        snapshot_date=TODAY,
                    )
                    for symbol, code in cvm.items()
                ],
            )
            await conn.execute(
                Universe.__table__.insert(),
                [
                    _row("AESO3.SA", AESO),
                    _row("BIOM3.SA", BIOM),
                    dict(
                        _row("AZUL99.SA", AZUL),
                        provenance=PROVENANCE_FINANCEDATABASE,
                        snapshot_date_source="github_commit",
                    ),
                ],
            )

    async def dates() -> dict:
        async with engine.connect() as conn:
            rows = await conn.execute(
                select(Universe.symbol, Universe.snapshot_date)
            )
            return dict(rows.all())

    demandes: list[str] = []

    def fake_fetch(codes):
        demandes.extend(codes)
        return {code: details.get(code) for code in codes}, dict(appels=len(codes))

    asyncio.run(setup())
    monkeypatch.setattr(script, "engine", engine)
    monkeypatch.setattr(script, "fetch_details", fake_fetch)
    code = script.main(argv)
    return code, asyncio.run(dates()), demandes


def test_a_known_B3_line_confirmed_again_takes_the_date_of_the_RUN(monkeypatch):
    """Mesuré sur la production le 2026-11-25 : passage du 2026-11-01 en `ok`
    en 2 s, tranche restée au 2026-10-03, `stale: true` à 53 j pour un seuil de
    45. Sans orphelin le script n'écrivait rien, à jamais."""
    from datetime import datetime, timezone

    code, dates, demandes = _run_refresh_on_a_real_engine(
        monkeypatch, ["--apply"], {"26174": AESO, "19305": VIDE}
    )

    assert code == 0
    assert dates["AESO3.SA"] == datetime.now(timezone.utc).date()
    # Fiche vide : rien n'a été relu, la date ne bouge pas.
    assert dates["BIOM3.SA"] == TODAY
    # La ligne FinanceDatabase n'est ni redatée ni même demandée à B3.
    assert dates["AZUL99.SA"] == TODAY
    assert sorted(demandes) == ["19305", "26174"]


def test_the_SIMULATION_redates_nothing(monkeypatch):
    code, dates, _ = _run_refresh_on_a_real_engine(
        monkeypatch, [], {"26174": AESO}
    )

    assert code == 0
    assert set(dates.values()) == {TODAY}
