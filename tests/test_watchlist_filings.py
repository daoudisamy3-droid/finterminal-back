"""R22-1 — les nouveaux dépôts SEC des titres suivis.

Les index sont REBÂTIS depuis les lignes figées par la Phase 0
(`docs/phase0/depots-watchlist-brut.json`, lues par le MCP `ticker_filings` le
2026-11-16) : aucune ligne n'est écrite à la main, sauf les cas de bord
nommés (heure illisible, colonnes de longueurs différentes).
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.services import watchlist_filings as F

ROOT = Path(__file__).resolve().parent.parent
BRUT = json.loads(
    (ROOT / "docs" / "phase0" / "depots-watchlist-brut.json").read_text(encoding="utf-8")
)
# L'instant de la lecture de la Phase 0 (fin de la fenêtre 21:55-22:00 UTC).
NOW = datetime(2026, 11, 16, 22, 0, 0, tzinfo=timezone.utc)
US = ["RS", "MPWR", "KEX", "ARDX", "TTAN"]


def run(coro):
    return asyncio.run(coro)


def index_of(symbol: str) -> dict[str, Any]:
    """L'index `submissions` de `symbol`, en colonnes, depuis la Phase 0."""
    t = BRUT["tickers"][symbol]
    cols = ("accessionNumber", "filingDate", "acceptanceDateTime", "form", "items")
    return {
        "cik": t["cik"].lstrip("0"),
        "name": t["cik_source"]["entity_name"],
        "filings": {"recent": {c: [r[c] for r in t["rows_90d"]] for c in cols}},
    }


class FakeEdgar:
    """Rend l'index figé ; lève ce qu'on lui dit pour un symbole donné."""

    def __init__(self, errors: dict[str, Exception] | None = None) -> None:
        self.errors = errors or {}
        self.calls: list[str] = []

    async def get_submissions_fresh(self, symbol: str) -> Any:
        self.calls.append(symbol)
        if symbol in self.errors:
            raise self.errors[symbol]
        return index_of(symbol)


# ---------------------------------------------------------------------------
# La famille : une liste fermée
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("form", ["3", "4", "5", "144", "4/A", "144/A", " 4 "])
def test_insider_forms(form):
    assert F.family_of(form) == "insider"


@pytest.mark.parametrize(
    "form", ["8-K", "10-Q", "10-K/A", "SCHEDULE 13G/A", "SC 13D", "S-8", "", None, "40"]
)
def test_everything_else_is_other_never_insider_by_resemblance(form):
    assert F.family_of(form) == "other"


def test_phase0_composition_is_found_again():
    """Phase 0 D3 : 46 lignes d'initiés sur 62 à 90 jours."""
    rows = [r for s in US for r in F.rows_from_index(s, index_of(s), NOW - timedelta(days=90))]
    assert len(rows) == 62
    assert sum(r["family"] == "insider" for r in rows) == 46


# ---------------------------------------------------------------------------
# L'heure d'acceptation fixe la fenêtre, pas la date de dépôt
# ---------------------------------------------------------------------------


def test_acceptance_is_read_as_utc_to_the_second():
    assert F.parse_acceptance("2026-11-03T21:05:48.000Z") == datetime(
        2026, 11, 3, 21, 5, 48, tzinfo=timezone.utc
    )


@pytest.mark.parametrize("raw", ["", None, "pas une date", "2026-11-03T21:05:48"])
def test_an_acceptance_without_zone_is_never_guessed(raw):
    assert F.parse_acceptance(raw) is None


def test_every_phase0_row_carries_its_acceptance():
    """Phase 0 D1 : 62 sur 62."""
    rows = [r for s in US for r in F.rows_from_index(s, index_of(s), NOW - timedelta(days=90))]
    assert all(r["accepted_at"] for r in rows)
    assert not any("accepted_at_unavailable_reason" in r for r in rows)


def test_nine_evening_rows_are_a_day_after_their_filing_date():
    """Phase 0 D1 : neuf lignes acceptées le soir à New York."""
    rows = [r for s in US for r in F.rows_from_index(s, index_of(s), NOW - timedelta(days=90))]
    later = [r for r in rows if r["accepted_at"][:10] > r["filing_date"]]
    assert len(later) == 9
    assert {r["form"] for r in later} == {"144", "4"}


def test_the_window_counts_on_acceptance():
    """30 jours avant 2026-11-16 22:00 UTC, sur l'heure d'acceptation.

    La Phase 0 comptait 21 sur la date de dépôt ; le décompte sur l'heure peut
    différer d'une ligne en bord de fenêtre, et ce test fige le compte servi.
    """
    since = NOW - timedelta(days=30)
    per = {s: len(F.rows_from_index(s, index_of(s), since)) for s in US}
    phase0 = {"RS": 4, "MPWR": 8, "KEX": 4, "ARDX": 2, "TTAN": 3}
    assert per == phase0
    assert sum(per.values()) == 21


def test_a_row_without_readable_hour_is_kept_by_its_date_and_says_why():
    index = {
        "cik": "1437402",
        "filings": {
            "recent": {
                "form": ["8-K", "4"],
                "filingDate": ["2026-11-10", "2026-01-02"],
                "accessionNumber": ["0001437402-26-000099", "0001437402-26-000001"],
                "acceptanceDateTime": ["", ""],
                "items": ["8.01", ""],
            }
        },
    }
    rows = F.rows_from_index("ARDX", index, NOW - timedelta(days=30))
    assert len(rows) == 1
    assert rows[0]["accepted_at"] is None
    assert rows[0]["accepted_at_unavailable_reason"] == "not_published"
    assert rows[0]["items"] == ["8.01"]


def test_parallel_columns_are_cut_to_the_shortest():
    index = index_of("ARDX")
    index["filings"]["recent"]["accessionNumber"] = index["filings"]["recent"][
        "accessionNumber"
    ][:1]
    rows = F.rows_from_index("ARDX", index, NOW - timedelta(days=90))
    assert len(rows) == 1


# ---------------------------------------------------------------------------
# La ligne servie
# ---------------------------------------------------------------------------


def test_an_8k_row_has_its_items_and_the_edgar_index_page():
    rows = F.rows_from_index("ARDX", index_of("ARDX"), NOW - timedelta(days=30))
    eight_k = next(r for r in rows if r["form"] == "8-K")
    assert eight_k == {
        "symbol": "ARDX",
        "form": "8-K",
        "family": "other",
        "items": ["2.02", "7.01", "9.01"],
        "filing_date": "2026-11-03",
        "accepted_at": "2026-11-03T21:03:50Z",
        "accession": "0001437402-26-000058",
        "url": "https://www.sec.gov/Archives/edgar/data/1437402/"
        "000143740226000058/0001437402-26-000058-index.htm",
    }


def test_items_are_null_outside_an_8k_never_an_empty_list():
    rows = F.rows_from_index("ARDX", index_of("ARDX"), NOW - timedelta(days=30))
    ten_q = next(r for r in rows if r["form"] == "10-Q")
    assert ten_q["items"] is None


def test_a_row_weighs_what_phase0_measured():
    """Phase 0 D4 : 247 à 264 o par ligne en JSON compact."""
    rows = [r for s in US for r in F.rows_from_index(s, index_of(s), NOW - timedelta(days=90))]
    sizes = [len(json.dumps(r, separators=(",", ":"), ensure_ascii=False)) for r in rows]
    assert max(sizes) <= 300


# ---------------------------------------------------------------------------
# Le panneau : tri, coupe, titres nommés
# ---------------------------------------------------------------------------


def panel(edgar, symbols, *, days=30, limit=F.LIMIT_DEFAULT):
    rows, entries = run(F.load_filings(edgar, symbols, now=NOW, days=days))
    return F.build_payload(
        rows, entries, now=NOW, days=days, limit=limit, total_symbols=len(symbols)
    )


def test_most_recently_accepted_first():
    body = panel(FakeEdgar(), US + ["6525.T"])
    moments = [r["accepted_at"] for r in body["items"]]
    assert moments == sorted(moments, reverse=True)
    assert body["items"][0]["symbol"] == "MPWR"
    assert body["items"][0]["accepted_at"] == "2026-11-13T23:39:26Z"


def test_tokyo_is_named_out_of_coverage_and_never_asked():
    edgar = FakeEdgar()
    body = panel(edgar, US + ["6525.T"])
    tokyo = next(e for e in body["symbols"] if e["symbol"] == "6525.T")
    assert tokyo["status"] == "out_of_coverage"
    assert tokyo["reason"]
    assert tokyo["in_window"] is None
    assert "6525.T" not in edgar.calls
    assert len(body["symbols"]) == 6


def test_each_read_symbol_says_its_count_and_latest_filing():
    body = panel(FakeEdgar(), US)
    ardx = next(e for e in body["symbols"] if e["symbol"] == "ARDX")
    assert ardx == {
        "symbol": "ARDX",
        "status": "read",
        "cik": "0001437402",
        "entity_name": "ARDELYX, INC.",
        "in_window": 2,
        "latest_accepted_at": "2026-11-03T21:05:48Z",
        "reason": None,
    }


def test_a_silent_source_and_an_unknown_symbol_are_two_states():
    edgar = FakeEdgar(
        {
            "RS": SourceUnavailableError("edgar", "HTTP 503"),
            "KEX": TickerNotFoundError(),
        }
    )
    body = panel(edgar, US)
    states = {e["symbol"]: e["status"] for e in body["symbols"]}
    assert states["RS"] == "source_unavailable"
    assert states["KEX"] == "not_in_sec_tickers"
    assert states["MPWR"] == "read"
    assert {r["symbol"] for r in body["items"]} == {"MPWR", "ARDX", "TTAN"}


def test_no_edgar_service_is_source_unavailable_not_an_empty_list():
    body = panel(None, ["ARDX"])
    assert body["symbols"][0]["status"] == "source_unavailable"
    assert body["items"] == []


def test_the_cut_is_said():
    body = panel(FakeEdgar(), US, limit=5)
    assert body["count"] == 5
    assert body["total"] == 21
    assert body["truncated"] is True
    assert body["limit"] == 5


def test_empty_watchlist_is_200_shape_with_nothing():
    body = panel(FakeEdgar(), [])
    assert body["items"] == [] and body["symbols"] == []
    assert body["total"] == 0 and body["truncated"] is False


def test_envelope_names_its_window_and_freshness():
    body = panel(FakeEdgar(), US)
    assert body["shape_version"] == "v1"
    assert body["source"] == "sec_edgar_submissions"
    assert body["as_of"] == "2026-11-16T22:00:00Z"
    assert body["window"] == {
        "days": 30,
        "since": "2026-10-17T22:00:00Z",
        "basis": "accepted_at",
    }
    assert body["freshness"]["index_cache_seconds"] == 900
    assert body["families"]["insider"] == ["3", "4", "5", "144", "3/A", "4/A", "5/A", "144/A"]


def test_watchlist_at_30_days_fits_far_under_the_mcp_ceiling():
    """Phase 0 D4 : 5 340 o servis à 30 jours ; le panneau entier ≤ 12 Ko."""
    body = panel(FakeEdgar(), US + ["6525.T"])
    assert len(json.dumps(body, separators=(",", ":"), ensure_ascii=False)) < 12_000


# ---------------------------------------------------------------------------
# Le cache : une clé à elle, de 15 minutes, qui ne touche pas celle de /filings
# ---------------------------------------------------------------------------


def test_fresh_ttl_is_fifteen_minutes_and_filings_keeps_its_day():
    assert CACHE_TTL["filings_fresh"] == 900
    assert CACHE_TTL["filings"] == 86400
    assert F.FRESH_INDEX_TTL_SECONDS == CACHE_TTL["filings_fresh"]


def test_fresh_index_uses_its_own_namespace_and_ttl():
    from app.services.edgar import EDGARService

    seen: dict[str, Any] = {}

    class Probe(EDGARService):
        def __init__(self):  # pas de client réseau
            self.ticker_to_cik = {"ARDX": "0001437402"}
            self.user_agent = "test"
            self.client = object()

        async def _get(self, url, cache_namespace, cache_id, ttl_key, **kw):
            seen.update(url=url, ns=cache_namespace, id=cache_id, ttl=ttl_key)
            return {}

    run(Probe().get_submissions_fresh("ARDX"))
    assert seen == {
        "url": "https://data.sec.gov/submissions/CIK0001437402.json",
        "ns": "submissions_fresh",
        "id": "ARDX",
        "ttl": "filings_fresh",
    }


# ---------------------------------------------------------------------------
# La route, montée nue (sans lifespan, sans base)
# ---------------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch):
    from app.db.database import get_db
    from app.routes import watchlist as route

    async def fake_items(db):
        return [{"symbol": s} for s in ["ARDX", "6525.T"]]

    async def no_db():
        yield None

    monkeypatch.setattr(route, "_read_items", fake_items)
    app = FastAPI()
    app.include_router(route.router)
    app.dependency_overrides[get_db] = no_db
    app.state.edgar = FakeEdgar()
    return TestClient(app)


def test_route_serves_the_panel(client):
    body = client.get("/api/v1/portfolio/watchlist/filings?days=90").json()
    assert body["window"]["days"] == 90
    assert [e["symbol"] for e in body["symbols"]] == ["ARDX", "6525.T"]
    assert body["total_symbols"] == 2


@pytest.mark.parametrize(
    "query", ["days=0", "days=91", "limit=0", "limit=501", "days=abc"]
)
def test_route_refuses_out_of_bounds_in_422(client, query):
    assert client.get(f"/api/v1/portfolio/watchlist/filings?{query}").status_code == 422
