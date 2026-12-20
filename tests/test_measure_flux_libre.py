"""D229 : la Phase 0 se relit hors réseau et rend la synthèse commitée."""

from __future__ import annotations

import json
from pathlib import Path

from scripts import measure_flux_libre as m

ROOT = Path(__file__).resolve().parents[1]
FROZEN = json.loads((ROOT / m.FROZEN).read_text(encoding="utf-8"))


def test_the_committed_summary_is_what_the_frozen_reading_gives():
    assert m.summarise(FROZEN) == json.loads((ROOT / m.OUT).read_text(encoding="utf-8"))


def test_the_yahoo_candidate_failed_its_criterion_and_is_not_the_one_served():
    out = m.summarise(FROZEN)

    assert out["criteria"]["c1"] is False
    assert (out["sec"]["agree"], out["sec"]["compared"]) == (25, 32)
    # L'écart est dans les investissements : le flux d'exploitation, lui, concorde.
    source = out["sec_source"]
    assert source["operating_cash_flow_agree"] == source["operating_cash_flow_compared_with_yahoo"]
