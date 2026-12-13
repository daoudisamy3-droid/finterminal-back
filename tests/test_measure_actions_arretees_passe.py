"""Sonde de la dette D166 : l'archive à une date passée, l'émetteur comme unité, les critères."""

from __future__ import annotations

from typing import Any

from scripts import measure_actions_arretees_passe as m


def _raw() -> dict[str, Any]:
    """Clôture arrêtée en 2020, diluée jusqu'en 2025, une page de garde par rapport."""
    years = range(2014, 2026)

    def annual(values, duration):
        return [{"end": f"{y}-12-31", "filed": f"{y + 1}-02-15", "accn": f"k{y}", "form": "10-K", "val": v,
                 **({"start": f"{y}-01-01"} if duration else {})} for y, v in values.items()]

    dei = []
    for y in years:
        dei.append({"end": f"{y + 1}-02-01", "filed": f"{y + 1}-02-15", "accn": f"k{y}", "form": "10-K", "val": 1005})
        dei.append({"end": f"{y + 1}-05-01", "filed": f"{y + 1}-05-05", "accn": f"q{y}", "form": "10-Q",
                    "val": 1000 if y != 2022 else 3000})
    return {"entityName": "X", "cik": 1, "facts": {
        "us-gaap": {
            "NetIncomeLoss": {"units": {"USD": annual({y: 5 for y in years}, True)}},
            "CommonStockSharesOutstanding": {"units": {"shares": annual({y: 1000.0 for y in range(2014, 2021)}, False)}},
            "WeightedAverageNumberOfDilutedSharesOutstanding": {
                "units": {"shares": annual({y: 1010.0 for y in years}, True)}}},
        "dei": {m.d165.COVER: {"units": {"shares": dei}}}}}


def test_nothing_filed_after_the_day_is_read():
    past = m.as_filed(_raw(), "2021-02-15")
    assert max(r["filed"] for rows in m._units(past) for r in rows) == "2021-02-15"


def test_each_past_year_is_read_once_and_the_last_one_is_left_out():
    rows = {r["year"]: r for r in m.read_past(_raw())}
    assert sorted(rows) == list(range(2014, 2025))
    assert {y for y, r in rows.items() if r["kind"] == "served"} == set(range(2014, 2021))
    assert (rows[2021]["lag"], rows[2021]["judge"], rows[2021]["right"]) == (1, 1000.0, True)
    assert rows[2022]["right"] is False and rows[2023]["rules"] == ["R1", "R2", "R3"]


def _line(symbol: str, year: int, right: bool, **over: Any) -> dict[str, Any]:
    return {"symbol": symbol, "kind": "stopped", "year": year, "right": right, "rules": ["R1", "R2"],
            "common_years": 4, "common_near": 4, **over}


CONTROL = {2020: {"share": 0.8}, 2021: {"share": 0.6}}


def test_an_issuer_weighs_one_whatever_its_number_of_years():
    out = m.judge_rule([_line("A", 2020, True), _line("A", 2021, True), _line("B", 2020, False)], "R2", CONTROL)
    assert (out["issuers_judged"], out["exercises_judged"], out["right_share"]) == (2, 3, 0.5)
    assert out["gap"] == round((0.3 - 0.8) / 2, 4)


def test_the_floor_the_margin_and_bsx_each_refuse():
    good = [_line(f"S{i}", 2020, True) for i in range(39)] + [_line("BSX", 2020, True)]
    assert m.judge_rule(good, "R2", CONTROL)["passes"] is True
    assert m.judge_rule(good[:-1], "R2", CONTROL)["K3"] is False
    weak = [{**r, "right": i >= 8} for i, r in enumerate(good)]
    out = m.judge_rule(weak, "R2", CONTROL)
    assert out["right_share"] == 0.8 and out["K1b"] is False and out["K1a"] is False
    assert m.judge_rule(good, "R3", CONTROL)["passes"] is False
