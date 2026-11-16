"""La sonde de R13-1b : hors réseau, rejoue le gel de R13-0 et la complétude de la borne."""

from __future__ import annotations

import json

from scripts import measure_dilution as d0
from scripts import measure_dilution_atm as m


def _gel():
    return json.loads(d0.FROZEN.read_text(encoding="utf-8"))


def test_sign_roots_are_the_protocol_ones():
    assert all(m.is_sign(r) for r in ("424B5", "S-3", "S-3ASR", "F-3", "F-3ASR"))
    assert not any(m.is_sign(r) for r in ("424B7", "SC 13D", "10-K", "10-Q", "8-K", "DEF 14A"))


def test_rule_on_the_frozen_r13_0_reading():
    # Mesuré le 2026-11-16 : ARDX 1 comme écrit, mais RIOT 3 et non 2 — sa
    # `S-3ASR` du 2024-08-09 contient l'expression. Le protocole §3 disait 2 :
    # la règle n'est donc pas adoptée, et ce test épingle le constat.
    r = m.measure_rule(_gel())
    signs = {s: len(p["signs"]) for s, p in r["per_symbol"].items()}
    assert signs["ARDX"] == 1 and signs["RIOT"] == 3 and signs["MSTR"] >= 1
    assert r["rule_holds"] is False
    assert all(x["root"] not in ("424B7", "SC 13D") for p in r["per_symbol"].values() for x in p["signs"])
    assert {x["root"] for v in r["excluded_seen"].values() for x in v} == {"424B7", "SC 13D"}


def _q(adsh, total=None, relation="eq"):
    hits = [[f"{a}:doc", a, "424B5", "424B5", "2025-01-01"] for a in adsh]
    return {"total": len(hits) if total is None else total, "relation": relation,
            "returned": len(hits), "hits": hits}


def _gel_mstr(n):
    return {"index": {"MSTR": {"rows": [{"form": "424B5", "accessionNumber": f"a{i}"} for i in range(n)]}},
            "search": {"MSTR": {q: {"hits": [["a0", "424B5", "424B5", "2025-01-01"]]} for q in d0.QUERIES}}}


def test_bound_complete_when_every_index_supplement_is_returned():
    names = [f"a{i}" for i in range(31)]
    frozen = {"queries": {"Q0": _q(names), "Q1": _q(["a0"]), "Q2": _q([])}}
    out = m.measure_bound(frozen, _gel_mstr(31))
    assert out["B1"] and out["B2"] and out["B3"]


def test_bound_cut_page_is_not_complete():
    # le défaut de R13-0 : 9 rendus pour 31 dans l'index, et la réponse le sait
    frozen = {"queries": {"Q0": _q([f"a{i}" for i in range(9)], total=31), "Q1": _q(["a0"]), "Q2": _q([])}}
    out = m.measure_bound(frozen, _gel_mstr(31))
    assert out["B1"] is False and len(out["q0_missing_from_index_count"]) == 22
