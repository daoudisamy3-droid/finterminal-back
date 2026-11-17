"""Sonde de la Phase 0 de R27-0 (`docs/phase0/recherche-fred.md`).

Le gel FRED n'existe pas encore : la lecture se lance sur le poste de Daoudi
(`FRED_API_KEY` y est dans `.env`, ni le pilote ni le cloud ne l'ont). Ces tests
épinglent la mesure sur des réponses synthétiques à valeur connue, le plan
d'appels, et le refus franc (code 3) quand il n'y a rien à mesurer.
"""

import json

from scripts import measure_recherche_fred as m

READ_AT = "2026-11-17T10:00:00Z"


def _row(sid, end="2026-10-01", popularity=50, **over):
    row = {"id": sid, "title": sid, "frequency": "Monthly", "units": "Percent",
           "observation_start": "1948-01-01", "observation_end": end,
           "popularity": popularity, "last_updated": "2026-11-06 07:44:03-06"}
    row.update(over)
    return row


def _call(query, order, limit, rows, status=200, elapsed=0.5, count=None):
    body = {"count": len(rows) if count is None else count, "limit": limit, "offset": 0,
            "order_by": order, "seriess": rows}
    return {"query": query, "order_by": order, "limit": limit, "status": status,
            "elapsed_s": elapsed, "body": body}


def _frozen(top_for=None, *, hit_order=m.ORDERS[0], extra=()):
    """Un gel complet : l'attendu est en tête sous `hit_order`, absent de l'autre."""
    calls = []
    for query, expected in m.PANEL:
        for order in m.ORDERS:
            rows = [_row(expected[0])] if order == hit_order else [_row("AUTRE")]
            if top_for is not None and query in top_for:
                rows = [_row("AUTRE")]
            calls.append(_call(query, order, m.LIMIT, rows))
    calls.append(_call(m.NO_MATCH, m.ORDERS[0], m.LIMIT, []))
    calls.append(_call(m.SIZE_QUERY, m.ORDERS[0], m.SIZE_LIMIT, [_row(f"S{i}") for i in range(100)]))
    calls.extend(extra)
    return {"read_at": READ_AT, "calls": calls}


def test_plan_is_twenty_seven_calls_and_no_key_in_it():
    plan = m.plan()
    assert len(plan) == 12 * 2 + 1 + 1
    assert (m.NO_MATCH, m.ORDERS[0], m.LIMIT) in plan
    assert (m.SIZE_QUERY, m.ORDERS[0], m.SIZE_LIMIT) in plan


def test_every_criterion_passes_on_a_clean_freeze():
    r = m.measure(_frozen())
    assert all(r[c] for c in ("C1", "C2", "C4", "C5", "C6", "C7"))
    assert r["relevance_hits"] == {"search_rank": 12, "popularity": 0}
    assert r["C3_order"] == "search_rank"
    assert r["rows_at_100"] == 100


def test_the_order_that_finds_more_wins_and_a_tie_keeps_fred_default():
    assert m.measure(_frozen(hit_order="popularity"))["C3_order"] == "popularity"
    both = _frozen()
    for c in both["calls"]:
        if c["order_by"] == "popularity" and c["query"] in dict(m.PANEL):
            c["body"]["seriess"] = [_row(dict(m.PANEL)[c["query"]][0])]
    assert m.measure(both)["relevance_hits"] == {"search_rank": 12, "popularity": 12}
    assert m.measure(both)["C3_order"] == "search_rank"


def test_relevance_looks_only_at_the_first_five_rows():
    frozen = _frozen()
    for c in frozen["calls"]:
        if c["query"] == "unemployment rate" and c["order_by"] == "search_rank" and c["limit"] == m.LIMIT:
            c["body"]["seriess"] = [_row(f"X{i}") for i in range(5)] + [_row("UNRATE")]
    r = m.measure(frozen)
    assert r["relevance_hits"]["search_rank"] == 11
    assert r["C2"]  # 11 sur 12 : le seuil est 10
    assert frozen["calls"][0]["body"]["seriess"][-1]["id"] == "UNRATE"


def test_c2_fails_below_ten_hits_in_both_orders():
    r = m.measure(_frozen(top_for={q for q, _ in m.PANEL[:3]}))
    assert r["relevance_hits"]["search_rank"] == 9
    assert not r["C2"]


def test_either_expected_series_counts():
    # la fédérale effective : DFF ou FEDFUNDS
    assert dict(m.PANEL)["effective federal funds rate"] == ("DFF", "FEDFUNDS")
    frozen = _frozen()
    for c in frozen["calls"]:
        if c["query"] == "effective federal funds rate":
            c["body"]["seriess"] = [_row("FEDFUNDS")]
    assert m.measure(frozen)["relevance_hits"]["search_rank"] == 12


def test_a_non_200_or_a_missing_row_field_fails_c1():
    bad_status = _frozen(extra=[_call("x", "search_rank", 20, [], status=400)])
    assert not m.measure(bad_status)["C1"]
    frozen = _frozen()
    del frozen["calls"][0]["body"]["seriess"][0]["units"]
    assert not m.measure(frozen)["C1"]
    headless = _frozen()
    del headless["calls"][0]["body"]["order_by"]
    assert not m.measure(headless)["C1"]


def test_empty_search_must_be_200_with_count_zero():
    frozen = _frozen()
    empty = next(c for c in frozen["calls"] if c["query"] == m.NO_MATCH)
    empty["body"]["count"] = 3
    assert not m.measure(frozen)["C5"]
    empty["body"]["count"] = 0
    empty["status"] = 400
    assert not m.measure(frozen)["C5"]


def test_a_page_over_the_size_ceiling_fails_c4_and_size_is_served():
    frozen = _frozen()
    fat = next(c for c in frozen["calls"] if c["query"] == "M2 money stock" and c["order_by"] == "search_rank")
    fat["body"]["seriess"] = [_row("M2SL", title="x" * 3000) for _ in range(10)]
    r = m.measure(frozen)
    assert r["C4_worst_bytes"] > m.C4_MAX_BYTES and not r["C4"]
    assert r["bytes_at_100"] > 0 and r["limit_within_mcp_cap"] > 0


def test_zero_popularity_is_a_value_and_empty_dates_are_an_absence():
    frozen = _frozen()
    first = frozen["calls"][0]["body"]["seriess"][0]
    first["popularity"] = 0
    assert m.measure(frozen)["popularity_min"] == 0
    first["observation_end"] = ""
    r = m.measure(frozen)
    assert not r["C6"] and r["C6_share"] < 1


def test_stale_share_counts_series_ended_more_than_two_years_ago():
    frozen = _frozen()
    frozen["calls"][0]["body"]["seriess"][0]["observation_end"] = "2020-01-01"
    r = m.measure(frozen)
    assert r["stale_rows_share"] == round(1 / 12, 3)
    assert m._old("pas une date", date_of(READ_AT)) is None


def date_of(stamp):
    from datetime import date
    return date.fromisoformat(stamp[:10])


def test_slow_median_fails_c7():
    frozen = _frozen()
    for c in frozen["calls"]:
        c["elapsed_s"] = 4.0
    r = m.measure(frozen)
    assert r["C7_median_s"] == 4.0 and not r["C7"]


def test_missing_key_exits_3_and_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "brut.json")
    assert m.fetch(None) == (3, None)
    assert m.fetch("") == (3, None)
    assert "absente" in capsys.readouterr().out
    assert not (tmp_path / "brut.json").exists()


def test_no_frozen_file_exits_3(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    assert m.main(["--json", str(tmp_path / "out.json")]) == 3
    assert not (tmp_path / "out.json").exists()


def test_main_measures_a_frozen_file(tmp_path, monkeypatch, capsys):
    frozen = tmp_path / "brut.json"
    frozen.write_text(json.dumps(_frozen()), encoding="utf-8")
    monkeypatch.setattr(m, "FROZEN", frozen)
    out = tmp_path / "out.json"
    assert m.main(["--json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["C2"] is True
    assert "C1 True" in capsys.readouterr().out
