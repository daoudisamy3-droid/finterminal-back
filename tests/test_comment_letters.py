"""R39-1 — lettres de commentaires de la SEC, rejouées sur l'index figé de la Phase 0.

`docs/phase0/lettres-commentaires-brut.json` porte, pour huit titres lus au MCP
le 2026-11-17, les lignes `UPLOAD` et `CORRESP` de l'index et ses bornes. Les
tests reconstruisent un index `submissions` minimal à partir de ce gel et
vérifient que le module rend les comptes et les dates du tableau §5.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services import comment_letters as cl

ROOT = Path(__file__).resolve().parents[1]
FROZEN = json.loads(
    (ROOT / "docs" / "phase0" / "lettres-commentaires-brut.json").read_text(encoding="utf-8")
)
# Le jour de la lecture : les âges du tableau §5 sont comptés à cette date.
READ_ON = date(2026, 11, 17)


def submissions(symbol: str, cik: str = "0000000001") -> dict:
    """Index minimal : les lignes de lettres figées, plus deux dépôts ordinaires
    aux bornes lues de `recent`, et autant de pages `files` que la SEC en portait."""
    frozen = FROZEN["symbols"][symbol]
    rows = [
        {"form": "10-K", "filingDate": frozen["newest_filing_date"], "accessionNumber": "X-NEWEST", "size": 1},
        *frozen["rows"],
        {"form": "10-K", "filingDate": frozen["oldest_filing_date"], "accessionNumber": "X-OLDEST", "size": 1},
    ]
    columns = ("form", "filingDate", "accessionNumber", "size")
    return {
        "cik": cik,
        "name": f"{symbol} entity",
        "filings": {
            "recent": {name: [row[name] for row in rows] for name in columns},
            "files": [{"name": f"page-{i}.json", "filingCount": 100} for i in range(frozen["files_pages"])],
        },
    }


# Tableau §5 de la Phase 0 : UPLOAD, CORRESP, dernière ligne, âge, pages.
PHASE0 = {
    "RIO": (18, 20, "2015-06-09", 4179, 1),
    "EOG": (8, 9, "2022-09-30", 1509, 2),
    "TMDX": (3, 8, "2020-05-19", 2373, 0),
    "TTAN": (5, 4, "2024-12-09", 708, 0),
    "RS": (2, 1, "2013-06-10", 4908, 1),
    "MPWR": (0, 0, None, None, 2),
    "KEX": (7, 4, "2020-12-14", 2164, 1),
    "ARDX": (4, 5, "2023-01-24", 1393, 1),
}


@pytest.mark.parametrize("symbol", sorted(PHASE0))
def test_each_frozen_index_replays_the_phase0_table(symbol: str):
    upload, corresp, latest, age, pages = PHASE0[symbol]
    payload = cl.build_payload(submissions(symbol), today=READ_ON)

    assert payload["counts"] == {"UPLOAD": upload, "CORRESP": corresp, "total": upload + corresp}
    assert payload["latest_filing_date"] == latest
    assert payload["latest_age_days"] == age
    assert payload["window"]["covers_from"] == FROZEN["symbols"][symbol]["oldest_filing_date"]
    assert payload["window"]["extra_pages_not_fetched"] == pages
    assert payload["window"]["complete"] is (pages == 0)


def test_the_panel_totals_are_those_of_the_phase0():
    totals = {"UPLOAD": 0, "CORRESP": 0}
    for symbol in PHASE0:
        counts = cl.build_payload(submissions(symbol), today=READ_ON)["counts"]
        totals["UPLOAD"] += counts["UPLOAD"]
        totals["CORRESP"] += counts["CORRESP"]
    assert totals == {"UPLOAD": 47, "CORRESP": 51}


def test_an_empty_block_says_the_window_it_read_not_nothing_ever():
    """MPWR : aucune ligne, mais deux pages plus anciennes n'ont pas été lues."""
    payload = cl.build_payload(submissions("MPWR"), today=READ_ON)
    assert payload["letters"] == []
    assert payload["latest_filing_date"] is None
    assert payload["latest_age_days"] is None
    assert payload["window"]["covers_from"] == "2019-12-17"
    assert payload["window"]["complete"] is False
    assert "covers_from" in payload["disclaimer"]


def test_lines_are_served_alone_newest_first_with_their_four_fields_and_link():
    payload = cl.build_payload(submissions("RIO", cik="0000863064"), today=READ_ON)
    letters = payload["letters"]
    dates = [row["filing_date"] for row in letters]
    assert dates == sorted(dates, reverse=True)
    for row in letters:
        assert set(row) == {"form", "filing_date", "accession_number", "size", "url"}
    first = letters[0]
    assert first == {
        "form": "UPLOAD",
        "filing_date": "2015-06-09",
        "accession_number": "0000000000-15-030699",
        "size": 36973,
        "url": "https://www.sec.gov/Archives/edgar/data/863064/000000000015030699/"
        "0000000000-15-030699-index.htm",
    }


def test_a_merged_index_links_each_line_to_its_own_cik():
    index = {
        "cik": "0000000001",
        "filings": {
            "recent": {
                "form": ["CORRESP", "UPLOAD"],
                "filingDate": ["2024-02-01", "2024-01-15"],
                "accessionNumber": ["0000000002-24-000001", "0000000000-24-000009"],
                "size": [10, 20],
                "cik": ["0000000002", "0000000001"],
            }
        },
    }
    letters = cl.build_payload(index, today=READ_ON)["letters"]
    assert "/data/2/" in letters[0]["url"]
    assert "/data/1/" in letters[1]["url"]


def test_other_forms_are_never_served():
    index = {
        "cik": "1",
        "filings": {
            "recent": {
                "form": ["8-K", "CORRESP", "10-K/A", "UPLOAD", "S-1"],
                "filingDate": ["2024-05-01", "2024-04-01", "2024-03-01", "2024-02-01", "2024-01-01"],
                "accessionNumber": ["a", "b", "c", "d", "e"],
            }
        },
    }
    payload = cl.build_payload(index, today=READ_ON)
    assert [row["form"] for row in payload["letters"]] == ["CORRESP", "UPLOAD"]
    assert payload["window"]["filings_scanned"] == 5
    assert payload["window"]["complete"] is True
    # Pas de colonne `size` dans l'index : `null`, jamais 0.
    assert payload["letters"][0]["size"] is None


def test_misaligned_columns_never_pair_a_date_with_another_accession():
    index = {
        "cik": "1",
        "filings": {
            "recent": {
                "form": ["UPLOAD", "CORRESP", "UPLOAD"],
                "filingDate": ["2024-03-01", "2024-02-01"],
                "accessionNumber": ["a", "b", "c"],
            }
        },
    }
    payload = cl.build_payload(index, today=READ_ON)
    assert [row["accession_number"] for row in payload["letters"]] == ["a", "b"]
    assert payload["window"]["filings_scanned"] == 2


@pytest.mark.parametrize("index", [None, [], {"filings": None}, {"filings": {"recent": "x"}}])
def test_an_unreadable_index_is_not_called_complete(index):
    payload = cl.build_payload(index, today=READ_ON)
    assert payload["letters"] == []
    assert payload["window"]["complete"] is None
    assert payload["window"]["covers_from"] is None


def test_the_heaviest_panel_title_stays_under_the_phase0_bound():
    """C4 : moins de 20 Ko pour le titre le plus chargé (RIO, 38 lignes),
    au format servi (JSON compact), lien EDGAR compris."""
    payload = cl.build_payload(submissions("RIO", cik="0000863064"), today=READ_ON)
    size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    assert size < 20 * 1024, size


_FORBIDDEN = re.compile(
    r"\b(fils?|threads?|r[ée]ponses?|responses?|alertes?|alerts?|risques?|risks?|"
    r"warning|danger|signal)\b",
    re.IGNORECASE,
)


def test_no_grouping_reply_or_alert_word_is_served():
    """Ni fil, ni réponse, ni alerte (Phase 0 §5) — dans le payload comme dans
    les libellés du module."""
    for symbol in PHASE0:
        text = json.dumps(cl.build_payload(submissions(symbol), today=READ_ON), ensure_ascii=False)
        assert not _FORBIDDEN.search(text), _FORBIDDEN.search(text)
    labels = json.dumps([cl.LETTER_FORMS, cl.DISCLAIMER], ensure_ascii=False)
    assert not _FORBIDDEN.search(labels)


# ---------------------------------------------------------------------------
# La route
# ---------------------------------------------------------------------------


@pytest.fixture
def client():
    import app.main as main_module

    with TestClient(main_module.app) as test_client:
        yield test_client


class _EdgarStub:
    def __init__(self, symbol="RIO"):
        self._index = submissions(symbol)
        self.calls = 0

    async def get_submissions_resolved(self, symbol):
        self.calls += 1
        return self._index, {"merged": False}

    async def close(self):
        pass


def test_non_us_ticker_is_gated_404_with_a_flat_body(client):
    response = client.get("/api/v1/ticker/AIXA.DE/comment-letters")
    assert response.status_code == 404
    body = response.json()
    assert body["error"] == "out_of_coverage"
    assert body["symbol"] == "AIXA.DE"


def test_the_route_reads_the_resolved_index_once_and_wraps_the_payload(client):
    import app.main as main_module

    stub = _EdgarStub("EOG")
    main_module.app.state.edgar = stub
    response = client.get("/api/v1/ticker/EOG/comment-letters")

    assert response.status_code == 200
    assert stub.calls == 1
    body = response.json()
    assert body["source"] == "edgar"
    assert body["family"] == "comment_letters"
    assert body["symbol"] == "EOG"
    assert set(body["data"]) == {
        "letters",
        "counts",
        "latest_filing_date",
        "latest_age_days",
        "window",
        "entity_name",
        "definitions",
        "disclaimer",
        "cik_source",
    }
    assert body["data"]["counts"]["total"] == 17
    assert body["data"]["cik_source"] == {"merged": False}


def test_an_unknown_us_ticker_is_a_frank_404_not_an_empty_200(client):
    import app.main as main_module
    from app.exceptions import TickerNotFoundError

    class _Missing:
        async def get_submissions_resolved(self, symbol):
            raise TickerNotFoundError()

        async def close(self):
            pass

    main_module.app.state.edgar = _Missing()
    response = client.get("/api/v1/ticker/ZZZZ/comment-letters")
    assert response.status_code == 404


def test_a_source_failure_is_503_and_leaks_nothing(client):
    import app.main as main_module
    from app.exceptions import SourceUnavailableError

    class _Down:
        async def get_submissions_resolved(self, symbol):
            raise SourceUnavailableError("edgar", "trace interne CompanyNotFoundError")

        async def close(self):
            pass

    main_module.app.state.edgar = _Down()
    response = client.get("/api/v1/ticker/EOG/comment-letters")
    assert response.status_code == 503
    assert "CompanyNotFoundError" not in response.json()["detail"]


def test_the_family_is_declared_in_both_routing_plans_and_reads_only_the_cik():
    from app.routing import _INTL_ROUTING, _US_ROUTING, SEC_CIK_ONLY_FAMILIES

    assert _US_ROUTING["comment_letters"] == ["edgar"]
    assert _INTL_ROUTING["comment_letters"] == []
    assert "comment_letters" in SEC_CIK_ONLY_FAMILIES
