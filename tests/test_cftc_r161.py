"""R161 : les douze contrats agricoles, platine et palladium du positionnement CFTC.

Lignes RÉELLES du jeu `72hh-3qpy`, ajoutées au gel des tests par
`python -m scripts.extract_r161_cftc_fixture`. Mesures : `docs/phase0/p22-cftc.md`.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.services import cot_positioning as cot
from tests.test_cftc_positioning import TODAY, contract, rows_for

R161_KEYS = ("ZW", "KE", "ZC", "ZS", "SB", "KC", "CC", "CT", "LE", "GF", "PL", "PA")
R161_NAMES = {
    "ZW": "WHEAT-SRW", "KE": "WHEAT-HRW", "ZC": "CORN", "ZS": "SOYBEANS",
    "SB": "SUGAR NO. 11", "KC": "COFFEE C", "CC": "COCOA", "CT": "COTTON NO. 2",
    "LE": "LIVE CATTLE", "GF": "FEEDER CATTLE", "PL": "PLATINUM", "PA": "PALLADIUM",
}


def test_the_codes_match_the_names_the_cftc_publishes():
    """Le code est la clé ; le nom lu dans le jeu confirme qu'on n'a pas pris le voisin."""
    for key in R161_KEYS:
        rows = rows_for(key)
        assert len(rows) >= cot.PERCENTILE_MIN_REPORTS, key
        names = {r["market_and_exchange_names"].split(" - ")[0] for r in rows}
        assert names == {R161_NAMES[key]}, key


def test_the_contracts_are_the_ones_phase0_measured():
    path = Path(__file__).parent.parent / "docs" / "phase0" / "p22-cftc.json"
    frozen = json.loads(path.read_text(encoding="utf-8"))
    assert {c["cle"]: c["code"] for c in frozen["contrats"]} == {
        c.key: c.code for c in cot.CONTRACTS if c.key in R161_KEYS
    }
    assert all(c["verdict"].startswith("servable") for c in frozen["contrats"])


def test_positioning_is_managed_money_with_a_full_window():
    for key in R161_KEYS:
        out = cot.build_contract_positioning(contract(key), rows_for(key), TODAY)
        assert out["status"] == "ok", key
        assert out["category"] == "managed_money" and "secondary" not in out, key
        assert out["report_date"] == "2026-09-08", key
        assert out["percentile_3y"] is not None, key
        assert out["net"] == out["long"] - out["short"], key
