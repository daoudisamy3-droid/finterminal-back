"""D28 — l'ingestion des ratios relit le cas C sur l'entité qui dépose.

Avant : `XOM` sortait du filtre d'actions avec neuf ratios `null`, parce que
`company_tickers.json` désigne la holding (10-Q seulement). La règle de
`/fundamentals/long` (`docs/cik-entite-vide.md`) n'était pas appliquée par
`scripts/refresh_bulk_facts.py`.

Fixtures RÉELLES de `tests/fixtures/cik_resolution/` (companyfacts du bulk et
agrégats `entity_filter` tels quels), rangées dans une archive minuscule :
le script lit un zip, pas un dict.
"""

from __future__ import annotations

import asyncio
import json
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from scripts import refresh_bulk_facts as rbf

FIXTURES = Path(__file__).parent / "fixtures" / "cik_resolution"
TODAY = date(2026, 11, 25)


def _case(symbol: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{symbol}.json").read_text(encoding="utf-8"))


def _archive(tmp_path: Path, *symbols: str) -> tuple[Path, list[tuple[str, int]]]:
    path = tmp_path / "companyfacts.zip"
    scope = []
    with zipfile.ZipFile(path, "w") as zf:
        for symbol in symbols:
            data = _case(symbol)
            mapped = int(data["mapped_cik"])
            zf.writestr(f"CIK{mapped:010d}.json", json.dumps(data["mapped_facts"]))
            for cik, facts in data["candidate_facts"].items():
                zf.writestr(f"CIK{int(cik):010d}.json", json.dumps(facts))
            scope.append((symbol, mapped))
    return path, sorted(scope)


def _run(tmp_path: Path, *symbols: str, filers=None):
    archive, scope = _archive(tmp_path, *symbols)
    rows, counters, empties = rbf.build_rows(archive, scope, None, TODAY)
    if filers is None:
        filers = {s: _case(s)["entity_search_buckets"] for s, _ in empties}
    resolved = rbf.resolve_predecessors(archive, empties, filers, None, TODAY, counters)
    return rbf.apply_resolved(rows, resolved, counters), counters, empties


def test_xom_gets_its_ratios_from_the_entity_that_files_annual_reports(tmp_path):
    rows, counters, empties = _run(tmp_path, "XOM")
    assert empties == [("XOM", 2115436)]
    (row,) = rows
    assert row["roe"] is not None and row["net_margin"] is not None
    assert row["fiscal_year"] is not None
    assert counters["predecesseur_substitue"] == 1
    assert counters["avec_ratio"] == 1 and counters["sans_ratio"] == 0
    # Compté AVANT résolution : c'est le défaut de la table, pas de la ligne.
    assert counters["sans_fait_exploitable"] == 1


def test_the_row_keeps_the_TABLE_cik(tmp_path):
    """`refresh_discovery_metrics` joint ses quatre étapes sur `cik` : la page
    de garde et les achats d'initiés de XOM sont déposés par la holding."""
    rows, _, _ = _run(tmp_path, "XOM")
    assert rows[0]["cik"] == 2115436


@pytest.mark.parametrize("symbol", ["NVRI", "SHOT"])
def test_a_contradicted_candidate_leaves_the_row_empty(tmp_path, symbol):
    """Les comptes d'une AUTRE société sous ce ticker : refus, comme le service."""
    rows, counters, empties = _run(tmp_path, symbol)
    if not empties:
        pytest.skip(f"{symbol} n'est pas un cas C dans sa fixture")
    assert counters["predecesseur_substitue"] == 0
    assert counters["predecesseur_refuse"] == 1
    assert not any(rbf.financial_metrics.has_any_metric(r) for r in rows)


def test_an_unreachable_index_is_counted_not_taken_for_an_absence(tmp_path):
    rows, counters, _ = _run(tmp_path, "XOM", filers={"XOM": None})
    assert counters["index_injoignable"] == 1
    assert counters["predecesseur_aucun_candidat"] == 0
    assert counters["sans_ratio"] == 1
    assert rows[0]["roe"] is None


def test_no_candidate_named_by_the_index(tmp_path):
    rows, counters, _ = _run(tmp_path, "XOM", filers={"XOM": []})
    assert counters["predecesseur_aucun_candidat"] == 1
    assert rows[0]["roe"] is None


def test_the_index_is_read_twice_before_a_ticker_is_counted_unreachable(monkeypatch):
    """Phase 0 : SPME en échec trois fois de suite, 200 une minute après."""
    calls: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        symbol = request.url.params["entityName"]
        calls[symbol] = calls.get(symbol, 0) + 1
        if symbol == "DOWN" or calls[symbol] == 1 and symbol == "SPME":
            return httpx.Response(500)
        return httpx.Response(200, json={"aggregations": {"entity_filter": {
            "buckets": [{"key": "X  (CIK 0000000001)", "doc_count": 1}]}}})

    real = httpx.AsyncClient
    monkeypatch.setattr(rbf.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(rbf, "_user_agent", lambda: "test test@example.com")
    monkeypatch.setattr(rbf, "RETRY_PAUSE_S", 0.0)

    out = asyncio.run(rbf.fetch_annual_filers(["XOM", "SPME", "DOWN"]))
    assert out["XOM"] and out["SPME"]
    assert out["DOWN"] is None
    assert calls == {"XOM": 1, "SPME": 2, "DOWN": 2}


def test_an_ordinary_issuer_is_not_looked_up(tmp_path):
    """Le candidat d'XOM lu comme émetteur normal : aucun appel à l'index."""
    data = _case("XOM")
    cik, facts = next(iter(data["candidate_facts"].items()))
    path = tmp_path / "companyfacts.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(f"CIK{int(cik):010d}.json", json.dumps(facts))
    rows, counters, empties = rbf.build_rows(path, [("XOM", int(cik))], None, TODAY)
    assert empties == []
    assert counters["avec_ratio"] == 1
