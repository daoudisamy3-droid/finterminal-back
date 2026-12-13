"""Sonde de la dette D165 : la population, les deux pages de garde et les trois règles."""

from __future__ import annotations

from typing import Any

from scripts import measure_actions_arretees as m


def _raw(closing: dict[int, float], diluted: dict[int, float], covers: list[float], quarter: list[float]) -> dict[str, Any]:
    def annual(values, duration):
        return [{"end": f"{y}-12-31", "filed": f"{y + 1}-02-15", "accn": f"k{y}", "form": "10-K", "val": v,
                 **({"start": f"{y}-01-01"} if duration else {})} for y, v in values.items()]

    last = max(diluted)
    dei = [{"end": f"{last + 1}-02-01", "filed": f"{last + 1}-02-15", "accn": f"k{last}", "form": "10-K", "val": v}
           for v in covers]
    dei += [{"end": f"{last + 1}-05-01", "filed": f"{last + 1}-05-05", "accn": "q1", "form": "10-Q", "val": v}
            for v in quarter]
    dei.append({"end": f"{last + 1}-08-01", "filed": f"{last + 1}-08-05", "accn": "q2", "form": "10-Q", "val": 1})
    return {"entityName": "X", "cik": 1, "facts": {
        "us-gaap": {
            "NetIncomeLoss": {"units": {"USD": annual({y: 5 for y in diluted}, True)}},
            "CommonStockSharesOutstanding": {"units": {"shares": annual(closing, False)}},
            "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": annual(diluted, True)}}},
        "dei": {m.COVER: {"units": {"shares": dei}}}}}


YEARS = {y: 1010.0 for y in range(2016, 2026)}


def test_a_stopped_series_enters_the_population_and_is_judged_by_the_next_quarter():
    row = m.read_issuer(_raw({y: 1000.0 for y in range(2016, 2022)}, YEARS, [990], [1005]))
    assert row["kind"] == "stopped" and (row["year"], row["lag"]) == (2025, 4)
    assert (row["cover"], row["judge"], row["right"]) == (990.0, 1005.0, True)
    assert row["rules"] == ["R1", "R2", "R3"] and (row["common_years"], row["common_near"]) == (6, 6)


def test_the_cover_page_and_the_history_narrow_the_rules():
    ends = {y: 1000.0 for y in range(2016, 2022)}
    assert m.read_issuer(_raw(ends, YEARS, [2000], [2000]))["rules"] == ["R1"]
    assert m.read_issuer(_raw(ends, YEARS, [990, 40], [990]))["cover"] is None
    far = {**ends, 2016: 10.0}
    assert m.read_issuer(_raw(far, YEARS, [990], [990]))["rules"] == ["R1", "R2"]


def test_a_current_series_is_the_control_and_a_short_one_is_out():
    assert m.read_issuer(_raw(YEARS, YEARS, [990], [2000])) == {"kind": "served", "right": False}
    assert m.read_issuer(_raw({2016: 1000.0}, YEARS, [990], [990])) is None


def test_the_rule_needs_bsx_and_enough_issuers():
    row = {"rules": ["R1"], "right": True, "common_years": 4, "common_near": 4}
    rows = [{**row, "symbol": f"S{i}"} for i in range(30)]
    assert m.judge_rule(rows, "R1")["passes"] is False
    assert m.judge_rule([*rows[1:], {**row, "symbol": "BSX"}], "R1")["passes"] is True
    assert m.judge_rule([{**row, "symbol": "BSX"}], "R1")["K0"] is False
