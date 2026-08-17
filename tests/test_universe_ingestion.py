"""Tests hors ligne de l'ingestion universe, sur la fixture réelle.

`tests/fixtures/universe_sample.csv` = 54 lignes extraites telles quelles des
CSV réels de FinanceDatabase (aucune donnée inventée), choisies pour couvrir
les cas limites du dataset : ticker « NA », champs nuls, sociétés délistées,
multi-cotations d'une même société, places hors whitelist US.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from app.db.models import Universe
from app.models.universe import EXPECTED_COLUMNS, SNAPSHOT_SOURCE_COMMIT
from scripts.refresh_universe import (
    SchemaError,
    build_rows,
    build_upsert,
    parse_csv,
    validate_columns,
)

FIXTURE = Path(__file__).parent / "fixtures" / "universe_sample.csv"
SNAPSHOT = date(2026, 8, 1)


def load_fixture_text() -> str:
    return FIXTURE.read_text(encoding="utf-8")


@pytest.fixture
def frame() -> pd.DataFrame:
    return parse_csv(load_fixture_text(), "universe_sample.csv")


def rows_of(frame: pd.DataFrame) -> list[dict]:
    rows, _ = build_rows([("universe_sample.csv", frame)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT)
    return rows


# ---------------------------------------------------------------------------
# Validation de schéma
# ---------------------------------------------------------------------------


def test_fixture_porte_toutes_les_colonnes_attendues(frame):
    for column in EXPECTED_COLUMNS:
        assert column in frame.columns


def test_colonne_manquante_fait_echouer_avant_toute_insertion(frame):
    ampute = frame.drop(columns=["market_cap"])
    with pytest.raises(SchemaError) as exc:
        validate_columns(ampute, "NYQ.csv")
    assert "market_cap" in str(exc.value)
    assert "aucune ligne n'a été insérée" in str(exc.value)


def test_schema_valide_ne_leve_pas(frame):
    validate_columns(frame, "universe_sample.csv")


# ---------------------------------------------------------------------------
# Pièges du dataset
# ---------------------------------------------------------------------------


def test_le_ticker_NA_survit_au_parsing(frame):
    """Sans keep_default_na=False, pandas transforme « NA » en NaN et perd la ligne."""
    assert "NA" in set(frame["symbol"])
    ligne = frame[frame["symbol"] == "NA"].iloc[0]
    assert ligne["name"] == "Nano Labs Ltd Class A Ordinary Shares"


def test_valeurs_manquantes_deviennent_null_jamais_vide_ni_zero(frame):
    rows = rows_of(frame)
    tait = next(r for r in rows if r["symbol"] == "TAIT")
    assert tait["sector"] is None
    assert tait["industry"] is None
    assert tait["market_cap"] is None
    for row in rows:
        for key, value in row.items():
            assert value != "", f"{row['symbol']}.{key} vaut la chaîne vide"


def test_delisted_est_un_booleen(frame):
    rows = {r["symbol"]: r for r in rows_of(frame)}
    assert rows["BCEI"]["delisted"] is True
    assert rows["EOG"]["delisted"] is False


def test_snapshot_reporte_sur_chaque_ligne(frame):
    for row in rows_of(frame):
        assert row["snapshot_date"] == SNAPSHOT
        assert row["snapshot_date_source"] == SNAPSHOT_SOURCE_COMMIT


# ---------------------------------------------------------------------------
# Rejets : comptés ET nommés
# ---------------------------------------------------------------------------


def test_symbole_absent_est_rejete_nominativement(frame):
    ampute = frame.copy()
    ampute.loc[ampute["symbol"] == "AAPL", "symbol"] = None
    rows, rejets = build_rows([("f.csv", ampute)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT)
    assert "AAPL" not in {r["symbol"] for r in rows}
    assert len(rejets) == 1
    assert "symbole absent" in rejets[0]
    assert "Apple Inc." in rejets[0]


def test_symbole_en_double_est_rejete_nominativement(frame):
    rows, rejets = build_rows(
        [("A.csv", frame), ("B.csv", frame)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT
    )
    assert len(rows) == len(frame)
    assert len(rejets) == len(frame)
    assert all("doublon ignoré" in r for r in rejets)
    assert any("'EOG'" in r and "A.csv" in r for r in rejets)


def test_fixture_ne_produit_aucun_rejet(frame):
    rows, rejets = build_rows(
        [("universe_sample.csv", frame)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT
    )
    assert rejets == []
    assert len(rows) == 54


# ---------------------------------------------------------------------------
# Idempotence de l'upsert
# ---------------------------------------------------------------------------


def test_transformation_deterministe(frame):
    """Deux passes sur la même source produisent exactement les mêmes lignes."""
    assert rows_of(frame) == rows_of(frame)


def test_upsert_est_un_on_conflict_do_update_sur_symbol(frame):
    from sqlalchemy.dialects import postgresql

    sql = str(
        build_upsert(rows_of(frame)[:2]).compile(dialect=postgresql.dialect())
    )
    assert "ON CONFLICT (symbol) DO UPDATE" in sql
    # Toute colonne non-PK doit être rafraîchie, sinon une relance laisse des
    # valeurs périmées en base.
    for column in Universe.__table__.columns:
        if column.name == "symbol":
            continue
        assert f"{column.name} = excluded.{column.name}" in sql
