"""Lot 22-1 — les garde-fous de `transactions`, sans base Postgres.

Ce qui est vérifié ici : les seize règles sont EXACTEMENT celles qui ont tenu à
la Phase 0 (rapprochées du JSON mesuré), les énumérations recopiées suivent
leur source, le modèle les déclare, SQLite les applique aux 46 opérations
réelles sans en refuser une, une ligne fautive est refusée sous le nom de sa
règle, et la route traduit ce refus en 422 ou 409. Le chemin Postgres (DDL
rendu, `NULLS NOT DISTINCT`, lecture seule) est dans
`test_transactions_contract_pg.py`.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from sqlalchemy import CheckConstraint, UniqueConstraint, create_engine, insert
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateTable

from app.db.models import Transaction
from app.routes import portfolio as routes
from app.services import transactions_contract as contract
from scripts import measure_contrat_transactions as measure
from scripts.transactions_contract_ddl import report

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
MEASURED = json.loads((PHASE0 / "contrat-transactions.json").read_text(encoding="utf-8"))
SERVED = json.loads((PHASE0 / "contrat-transactions-served.json").read_text(encoding="utf-8"))

# Les deux candidates témoins de 22-0 : l'une refuse une vente réelle (#22),
# l'autre rendrait l'ISIN obligatoire alors qu'il est optionnel à la saisie.
WITNESSES = {"vente_encaisse", "isin_present_sur_titre"}


def run(coro: Any) -> Any:
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Les règles sont celles qui ont été mesurées, ni plus ni moins
# ---------------------------------------------------------------------------


def test_les_seize_regles_sont_celles_qui_ont_tenu_a_la_phase_0():
    retained = [
        (r["name"], r["sql"]) for r in MEASURED["rules"] if r["name"] not in WITNESSES
    ]
    assert all(not r["violations"] for r in MEASURED["rules"] if r["name"] not in WITNESSES)
    assert list(contract.CHECKS) == retained
    assert len(contract.CHECKS) == 16


def test_la_sonde_22_0_et_le_module_disent_la_meme_chose():
    """La sonde dérive ses SQL des énumérations du dépôt ; le module les recopie."""
    by_name = {r.name: r.sql for r in measure.RULES}
    assert [(n, by_name[n]) for n, _ in contract.CHECKS] == list(contract.CHECKS)


def test_les_enumerations_recopiees_suivent_leur_source():
    """Un type ou une devise ajouté au dépôt exige un DDL : ce test le dit."""
    assert contract._TYPES == routes.TRANSACTION_TYPES
    assert contract._CURRENCIES == tuple(routes.CURRENCIES)
    assert contract._FX_SOURCES == measure.FX_SOURCES
    assert routes.CASH_TICKER == "CASH"


def test_la_cle_naturelle_est_celle_de_la_phase_0():
    assert ", ".join(contract.NATURAL_KEY) == MEASURED["unique"]["natural_key"]
    assert MEASURED["unique"]["duplicate_groups"] == []


def test_chaque_ligne_reelle_porte_un_null_dans_la_cle():
    """Pourquoi `NULLS NOT DISTINCT` : sans lui, l'UNIQUE n'attraperait rien."""
    rows = SERVED["transactions"]
    assert len(rows) == 46
    assert all(any(r[c] is None for c in contract.NATURAL_KEY) for r in rows)


# ---------------------------------------------------------------------------
# Le modèle les déclare
# ---------------------------------------------------------------------------


def test_le_modele_declare_seize_check_et_la_cle_naturelle():
    table = Transaction.__table__
    checks = {c.name: str(c.sqltext) for c in table.constraints if isinstance(c, CheckConstraint)}
    assert checks == {contract.check_name(n): sql for n, sql in contract.CHECKS}
    (unique,) = [c for c in table.constraints if isinstance(c, UniqueConstraint)]
    assert unique.name == contract.UNIQUE_NAME
    assert tuple(c.name for c in unique.columns) == contract.NATURAL_KEY
    assert unique.dialect_options["postgresql"]["nulls_not_distinct"] is True


# ---------------------------------------------------------------------------
# Lot 22-1b : un ticker = un ISIN, règle ENTRE lignes
# ---------------------------------------------------------------------------


def test_un_ticker_un_isin_tient_sur_les_46_lignes_a_la_phase_0():
    """La règle n'entre dans la base que parce qu'elle a tenu à 22-0."""
    assert MEASURED["ticker_with_several_isins"] == {}


def test_le_modele_declare_l_exclusion_pour_postgres_seul():
    table = Transaction.__table__
    excludes = [c for c in table.constraints if isinstance(c, ExcludeConstraint)]
    assert contract.EXCLUDE_NAME in {c.name for c in excludes}
    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert f"CONSTRAINT {contract.EXCLUDE_NAME} EXCLUDE USING gist (ticker WITH =, isin WITH <>)" in ddl
    # SQLite ne connaît pas EXCLUDE : la contrainte n'y est pas rendue.
    assert "EXCLUDE" not in str(CreateTable(table).compile(dialect=sqlite.dialect()))


def test_l_exclusion_rendue_est_celle_que_le_modele_declare():
    assert contract.exclude_ddl() == (
        f"ALTER TABLE transactions ADD CONSTRAINT {contract.EXCLUDE_NAME} "
        "EXCLUDE USING gist (ticker WITH =, isin WITH <>);"
    )


def test_le_refus_d_exclusion_postgres_est_reconnu():
    message = (
        'conflicting key value violates exclusion constraint "ex_transactions_un_isin_par_ticker"'
    )
    assert contract.violated_constraint(message) == contract.EXCLUDE_NAME


# ---------------------------------------------------------------------------
# Lot 22-2 : un ISIN = un ticker, tranché par Daoudi au ticket #736
# ---------------------------------------------------------------------------


def test_un_isin_un_ticker_ne_tenait_que_par_aixtron_a_la_phase_0():
    """La seule contradiction mesurée est celle que le renommage lève."""
    assert MEASURED["isin_with_several_tickers"] == {"DE000A0WMPJ6": ["AIXA", "AIXA.DE"]}


def test_le_modele_declare_les_deux_exclusions_pour_postgres_seul():
    table = Transaction.__table__
    names = {c.name for c in table.constraints if isinstance(c, ExcludeConstraint)}
    assert names == set(contract.EXCLUDE_NAMES)
    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert (
        f"CONSTRAINT {contract.EXCLUDE_TICKER_NAME} EXCLUDE USING gist (isin WITH =, ticker WITH <>)"
        in ddl
    )


def test_l_exclusion_de_22_2_rendue_est_celle_que_le_modele_declare():
    assert contract.exclude_ddl(contract.EXCLUDE_TICKER_NAME) == (
        f"ALTER TABLE transactions ADD CONSTRAINT {contract.EXCLUDE_TICKER_NAME} "
        "EXCLUDE USING gist (isin WITH =, ticker WITH <>);"
    )
    message = (
        'conflicting key value violates exclusion constraint "ex_transactions_un_ticker_par_isin"'
    )
    assert contract.violated_constraint(message) == contract.EXCLUDE_TICKER_NAME


def test_les_isin_a_plusieurs_tickers_sont_cherches_sans_les_null():
    sql = contract.SEVERAL_TICKERS_SQL
    assert "isin IS NOT NULL" in sql and "count(DISTINCT ticker) > 1" in sql


def test_un_isin_a_deux_tickers_bloque_tout_et_est_nomme(capsys):
    state, reasons, to_add = _state(several_tickers=[("DE000A0WMPJ6", [7, 8, 9, 15, 30])])
    assert (state, to_add) == ("refused", [])
    assert (
        f"{contract.EXCLUDE_TICKER_NAME} : DE000A0WMPJ6 porte plusieurs tickers, "
        "lignes 7, 8, 9, 15, 30"
    ) in reasons
    assert report(state, reasons, to_add) == 2
    assert "ALTER TABLE" not in capsys.readouterr().out


def test_le_renommage_documente_est_celui_que_la_ci_rejoue():
    from tests.test_transactions_contract_pg import AIXA_RENAME_SQL

    doc = (PHASE0 / "contrat-transactions.md").read_text(encoding="utf-8")
    assert AIXA_RENAME_SQL in doc


def test_les_lignes_qui_contrediraient_la_regle_sont_cherchees_sans_les_null():
    """Même règle que la sonde 22-0 : une ligne sans ISIN n'entre pas en conflit."""
    sql = contract.SEVERAL_ISINS_SQL
    assert "isin IS NOT NULL" in sql and "count(DISTINCT isin) > 1" in sql


# ---------------------------------------------------------------------------
# SQLite applique les CHECK : les 46 lignes passent, une ligne fautive non
# ---------------------------------------------------------------------------


def _row(r: dict[str, Any]) -> dict[str, Any]:
    return {**r, "date": date.fromisoformat(r["date"])}


@pytest.fixture
def sqlite_engine():
    engine = create_engine("sqlite://")
    Transaction.__table__.create(engine)
    try:
        yield engine
    finally:
        engine.dispose()


def test_les_46_operations_reelles_passent_les_garde_fous(sqlite_engine):
    with sqlite_engine.begin() as conn:
        conn.execute(insert(Transaction), [_row(r) for r in SERVED["transactions"]])
    with sqlite_engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM transactions").scalar() == 46


_DIVIDEND = next(r for r in SERVED["transactions"] if r["transaction_type"] == "DIVIDEND")


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ({"quantity": 1.0}, "dividende_complet"),
        ({"dividend_amount": 0.5}, "dividende_egal_flux"),
        ({"transaction_type": "GIFT"}, "type_connu"),
        ({"fees": -1.0}, "frais_positifs"),
        ({"currency": "EUR"}, "change_euro_a_un"),
        ({"ticker": "CASH"}, "cash_reserve_a_la_tresorerie"),
    ],
)
def test_une_ligne_fautive_est_refusee_sous_le_nom_de_sa_regle(sqlite_engine, change, rule):
    bad = {**_row(_DIVIDEND), "id": 999, **change}
    with pytest.raises(IntegrityError) as excinfo:
        with sqlite_engine.begin() as conn:
            conn.execute(insert(Transaction), [bad])
    assert contract.violated_constraint(str(excinfo.value.orig)) == contract.check_name(rule)


def test_le_message_postgres_est_reconnu_aussi():
    message = (
        'new row for relation "transactions" violates check constraint '
        '"ck_transactions_dividende_complet"'
    )
    assert contract.violated_constraint(message) == "ck_transactions_dividende_complet"
    assert (
        contract.violated_constraint(
            'duplicate key value violates unique constraint "uq_transactions_natural_key"'
        )
        == contract.UNIQUE_NAME
    )


def test_un_refus_etranger_aux_garde_fous_n_est_pas_traduit():
    assert contract.violated_constraint("NOT NULL constraint failed: transactions.date") is None
    assert contract.violated_constraint('violates check constraint "ck_transactions_inventee"') is None


# ---------------------------------------------------------------------------
# La route traduit le refus : 422 nommé, 409 pour un doublon, rien d'écrit
# ---------------------------------------------------------------------------


class _Session:
    def __init__(self) -> None:
        self.rolled_back = False

    async def rollback(self) -> None:
        self.rolled_back = True


def _refusal(message: str) -> IntegrityError:
    return IntegrityError("INSERT", {}, Exception(message))


def _through_the_route(error: Exception) -> tuple[_Session, BaseException]:
    session = _Session()

    async def _go() -> None:
        async with routes._refused_by_the_base(session):  # type: ignore[arg-type]
            raise error

    with pytest.raises(BaseException) as excinfo:
        run(_go())
    return session, excinfo.value


def test_une_regle_refusee_sort_en_422_nommee():
    session, exc = _through_the_route(
        _refusal("CHECK constraint failed: ck_transactions_dividende_complet")
    )
    assert isinstance(exc, HTTPException) and exc.status_code == 422
    assert "ck_transactions_dividende_complet" in exc.detail
    assert session.rolled_back


def test_un_doublon_sort_en_409():
    session, exc = _through_the_route(
        _refusal('duplicate key value violates unique constraint "uq_transactions_natural_key"')
    )
    assert isinstance(exc, HTTPException) and exc.status_code == 409
    assert session.rolled_back


def test_un_titre_saisi_sous_un_autre_isin_sort_en_409_nomme():
    session, exc = _through_the_route(
        _refusal(
            "conflicting key value violates exclusion constraint "
            '"ex_transactions_un_isin_par_ticker"'
        )
    )
    assert isinstance(exc, HTTPException) and exc.status_code == 409
    assert "autre ISIN" in exc.detail and contract.EXCLUDE_NAME in exc.detail
    assert session.rolled_back


def test_un_isin_saisi_sous_un_autre_ticker_sort_en_409_nomme():
    session, exc = _through_the_route(
        _refusal(
            "conflicting key value violates exclusion constraint "
            '"ex_transactions_un_ticker_par_isin"'
        )
    )
    assert isinstance(exc, HTTPException) and exc.status_code == 409
    assert "autre ticker" in exc.detail and contract.EXCLUDE_TICKER_NAME in exc.detail
    assert session.rolled_back


def test_une_autre_erreur_d_integrite_reste_ce_qu_elle_est():
    _, exc = _through_the_route(_refusal("NOT NULL constraint failed: transactions.date"))
    assert isinstance(exc, IntegrityError)


# ---------------------------------------------------------------------------
# Le verdict du script, sans base
# ---------------------------------------------------------------------------


def _state(**over: Any) -> tuple[str, list[str], list[str]]:
    facts: dict[str, Any] = {
        "server_version_num": 160004,
        "table_exists": True,
        "present": set(),
        "violations": {},
        "duplicates": [],
        "extension_available": True,
        "several_isins": [],
        "several_tickers": [],
    }
    facts.update(over)
    return contract.check_state(**facts)


def test_base_nue_les_dix_neuf_contraintes_sont_rendues():
    """Dix-sept au lot 22-1, l'exclusion de 22-1b, puis celle de 22-2."""
    state, _, to_add = _state()
    assert state == "ddl"
    assert to_add == list(contract.CONSTRAINT_NAMES)
    assert len(contract.CONSTRAINT_NAMES) == 19
    ddl = contract.required_ddl(to_add)
    assert ddl.startswith("BEGIN;") and ddl.endswith("COMMIT;")
    assert ddl.count("ADD CONSTRAINT") == 19
    assert "UNIQUE NULLS NOT DISTINCT (date, transaction_type" in ddl
    # L'extension précède les deux exclusions, une seule fois, dans la même transaction.
    lines = ddl.splitlines()
    assert lines.count(contract.EXTENSION_DDL) == 1
    for name in contract.EXCLUDE_NAMES:
        assert lines.index(contract.EXTENSION_DDL) < lines.index(contract.exclude_ddl(name))


def test_sans_l_exclusion_a_poser_aucune_extension_n_est_creee():
    ddl = contract.required_ddl([contract.UNIQUE_NAME])
    assert "EXTENSION" not in ddl


def test_un_ticker_a_deux_isin_bloque_tout_et_est_nomme(capsys):
    state, reasons, to_add = _state(several_isins=[("AIXA", [7, 30])])
    assert (state, to_add) == ("refused", [])
    assert f"{contract.EXCLUDE_NAME} : AIXA porte plusieurs ISIN, lignes 7, 30" in reasons
    assert report(state, reasons, to_add) == 2
    assert "ALTER TABLE" not in capsys.readouterr().out


def test_sans_btree_gist_l_exclusion_est_nommee_non_posable_et_le_reste_rendu():
    state, reasons, to_add = _state(extension_available=False)
    assert state == "ddl"
    assert not set(contract.EXCLUDE_NAMES) & set(to_add) and len(to_add) == 17
    assert "EXTENSION" not in contract.required_ddl(to_add)
    assert sum("btree_gist" in r and "non posable" in r for r in reasons) == 2
    present = set(contract.CONSTRAINT_NAMES) - set(contract.EXCLUDE_NAMES)
    state, _, _ = _state(extension_available=False, present=present)
    assert state == "refused"


def test_tout_pose_sort_en_0(capsys):
    state, reasons, to_add = _state(present=set(contract.CONSTRAINT_NAMES))
    assert (state, reasons, to_add) == ("ok", [], [])
    assert report(state, reasons, to_add) == 0


def test_seules_les_contraintes_absentes_sont_rendues():
    present = set(contract.CONSTRAINT_NAMES) - {"ck_transactions_type_connu"}
    state, _, to_add = _state(present=present)
    assert (state, to_add) == ("ddl", ["ck_transactions_type_connu"])
    assert contract.required_ddl(to_add).count("ADD CONSTRAINT") == 1


def test_une_ligne_fautive_bloque_tout_et_est_nommee(capsys):
    state, reasons, to_add = _state(violations={"ck_transactions_dividende_complet": [11, 15]})
    assert (state, to_add) == ("refused", [])
    assert "ck_transactions_dividende_complet : refusée par les lignes 11, 15" in reasons
    assert report(state, reasons, to_add) == 2
    assert "ALTER TABLE" not in capsys.readouterr().out


def test_un_doublon_bloque_tout_et_est_nomme():
    state, reasons, _ = _state(duplicates=[[40, 50]])
    assert state == "refused"
    assert f"{contract.UNIQUE_NAME} : doublons, lignes 40, 50" in reasons


def test_sous_postgres_15_l_unique_est_nomme_non_posable_et_les_check_rendus():
    state, reasons, to_add = _state(server_version_num=140010)
    assert state == "ddl"
    assert contract.UNIQUE_NAME not in to_add and len(to_add) == 18
    assert any("non posable" in r for r in reasons)
    present = set(contract.CONSTRAINT_NAMES) - {contract.UNIQUE_NAME}
    state, _, _ = _state(server_version_num=140010, present=present)
    assert state == "refused"


def test_table_absente_refusee():
    state, reasons, _ = _state(table_exists=False)
    assert state == "refused" and "n'existe pas" in reasons[0]
