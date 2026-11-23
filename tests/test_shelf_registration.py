"""R13-1a — le bloc `shelf_registration` de `/quality`, rejoué sur des index réels.

Deux jeux d'entrées, aucun écrit à la main sauf les cas limites nommés comme tels :

- le gel de R13-0 (`docs/phase0/dilution-brut.json`, treize symboles lus par
  `ticker_filings` le 2026-11-16 : lignes de la famille étagère et 424B de la
  fenêtre) ;
- les index `submissions` ENTIERS de `tests/fixtures/cik_cinq_familles/`, qui
  portent le seul cas d'étagère NON automatique du dépôt (DMRC, `S-3` puis
  `EFFECT` sur le même numéro de dossier) et les pages `files` réelles.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.exceptions import (
    DataIncompleteError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routes import ticker as ticker_routes
from app.routes.ticker import get_services, router
from app.services import shelf_registration as shelf

ROOT = Path(__file__).resolve().parent.parent
GEL = json.loads((ROOT / "docs" / "phase0" / "dilution-brut.json").read_text(encoding="utf-8"))
FIXTURES = ROOT / "tests" / "fixtures" / "cik_cinq_familles"
AS_OF_R13_0 = date(2026, 11, 16)


def _fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"submissions_{name}.json").read_text(encoding="utf-8"))


def _index_from_gel(symbol: str) -> dict[str, Any]:
    """Les lignes figées remises en colonnes, comme `filings.recent`."""
    rows = GEL["index"][symbol]["rows"]
    recent = {k: [r[k] for r in rows] for k in ("form", "filingDate", "accessionNumber", "fileNumber")}
    return {"cik": "0", "filings": {"recent": recent, "files": []}}


def _compact(obj: Any) -> int:
    return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _summary(block: dict[str, Any]) -> list[tuple[str, str, str | None]]:
    return [(r["form"], r["filing_date"], r["three_year_limit"]) for r in block["registrations"]]


# ---------------------------------------------------------------------------
# le gel de R13-0 : ce que la Phase 0 a lu, rejoué par le module


@pytest.mark.parametrize(
    "symbol, expected",
    [
        ("ARDX", [("S-3ASR", "2025-11-03", "2028-11-03")]),
        ("EOG", [("S-3ASR", "2024-12-20", "2027-12-20")]),
        # l'`EFFECT` de mars 2025 (333-285906) ne répond à aucun enregistrement de la fenêtre
        ("RIO", [("F-3ASR", "2026-05-07", "2029-05-07")]),
        # l'`EFFECT` de décembre 2024 est celui de l'introduction en bourse, pas d'une étagère
        ("TTAN", []),
        ("TMDX", []),
        ("RS", []),
        ("MPWR", []),
        ("KEX", []),
        ("MSTR", [("S-3ASR", "2025-01-27", "2028-01-27"), ("S-3ASR", "2024-08-01", "2027-08-01")]),
        ("RIOT", [("S-3ASR", "2024-08-09", "2027-08-09")]),
    ],
)
def test_the_phase0_shelves_are_served_newest_first(symbol: str, expected: list[Any]):
    block = shelf.build_shelf_registration(_index_from_gel(symbol), AS_OF_R13_0)
    assert _summary(block) == expected
    assert block["index_complete_for_window"] is True


def test_an_automatic_shelf_is_effective_on_filing():
    block = shelf.build_shelf_registration(_index_from_gel("ARDX"), AS_OF_R13_0)
    row = block["registrations"][0]
    assert row["automatic"] is True
    assert row["effective_date"] == "2025-11-03"
    assert row["effective_date_basis"] == "automatic_shelf_effective_on_filing"
    assert row["file_number"] == "333-291230"
    assert row["accession_number"] == "0001193125-25-262712"


def test_a_prospectus_is_never_read_as_a_shelf():
    """EOG porte sept 424B dans la fenêtre : aucun n'est un enregistrement."""
    block = shelf.build_shelf_registration(_index_from_gel("EOG"), AS_OF_R13_0)
    assert [r["form"] for r in block["registrations"]] == ["S-3ASR"]


def test_the_block_is_small(symbol: str = "MSTR"):
    block = shelf.build_shelf_registration(_index_from_gel(symbol), AS_OF_R13_0)
    assert _compact(block) < 1500


def test_the_block_states_what_it_is_and_what_it_is_not():
    block = shelf.build_shelf_registration(_index_from_gel("EOG"), AS_OF_R13_0)
    assert block["source"] == "sec_submissions"
    assert block["meaning"] == "capacity_to_issue_not_an_issuance"
    assert block["rule"] == "17 CFR 230.415(a)(5)"
    assert block["forms_read"] == ["S-3", "S-3ASR", "F-3", "F-3ASR"]
    assert block["as_of"] == "2026-11-16"
    assert block["window_start"] == "2023-11-16"


# ---------------------------------------------------------------------------
# les index entiers : l'étagère non automatique, les pages `files`


def test_dmrc_non_automatic_shelf_runs_from_its_first_effect_notice():
    """`S-3` du 2023-06-23, `EFFECT` du 2023-07-19 ET un second du 2026-05-21
    sur le même dossier (amendement après effet) : la limite part du PREMIER."""
    block = shelf.build_shelf_registration(_fixture("DMRC_reporting"), date(2026, 6, 8))
    assert block["registrations"] == [
        {
            "form": "S-3",
            "filing_date": "2023-06-23",
            "file_number": "333-272903",
            "accession_number": block["registrations"][0]["accession_number"],
            "automatic": False,
            "effective_date": "2023-07-19",
            "effective_date_basis": "effect_notice_same_file_number",
            "three_year_limit": "2026-07-19",
            "three_year_limit_unavailable_reason": None,
        }
    ]
    assert block["index_complete_for_window"] is True


def test_dmrc_replaces_its_shelf_before_the_limit():
    """Index de la table au 2026-08-18 : nouvelle `S-3` le 2026-07-07, effet le
    2026-07-13 — six jours avant la limite de l'ancienne."""
    block = shelf.build_shelf_registration(_fixture("DMRC_table"), date(2026, 8, 18))
    assert _summary(block) == [("S-3", "2026-07-07", "2029-07-13")]


@pytest.mark.parametrize(
    "name, as_of, expected",
    [
        # la `S-3ASR` de 2021-12-16 a passé sa limite le 2024-12-16 : hors du bloc
        ("EOG_witness", date(2026, 9, 17), [("S-3ASR", "2024-12-20", "2027-12-20")]),
        # celle de 2023-03-10 a passé la sienne le 2026-03-10
        ("XOM_reporting", date(2026, 8, 7), [("S-3ASR", "2026-02-18", "2029-02-18")]),
        ("XOM_table", date(2026, 8, 28), []),
        ("CLBK_table", date(2026, 9, 9), []),
    ],
)
def test_a_shelf_past_its_limit_is_not_served(name: str, as_of: date, expected: list[Any]):
    assert _summary(shelf.build_shelf_registration(_fixture(name), as_of)) == expected


def test_real_pages_older_than_the_window_leave_it_complete():
    for name, as_of in (("EOG_witness", date(2026, 9, 17)), ("XOM_reporting", date(2026, 8, 7))):
        block = shelf.build_shelf_registration(_fixture(name), as_of)
        assert block["index_complete_for_window"] is True


def test_clbk_reporting_page_reaches_into_a_window_set_back_in_time():
    """Cas limite construit sur un index réel : sa page `files` finit le
    2022-03-27 ; vue du 2025-01-01, la fenêtre commence le 2022-01-01 et une
    partie n'est pas dans `recent`."""
    block = shelf.build_shelf_registration(_fixture("CLBK_reporting"), date(2025, 1, 1))
    assert block["index_complete_for_window"] is False


# ---------------------------------------------------------------------------
# cas limites, écrits à la main et nommés comme tels


def _index(rows: list[tuple[str, str, str]], files: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "cik": "1",
        "filings": {
            "recent": {
                "form": [r[0] for r in rows],
                "filingDate": [r[1] for r in rows],
                "accessionNumber": [f"acc-{i}" for i in range(len(rows))],
                "fileNumber": [r[2] for r in rows],
            },
            "files": files or [],
        },
    }


def test_a_non_automatic_shelf_without_effect_notice_has_no_limit():
    block = shelf.build_shelf_registration(_index([("F-3", "2026-10-01", "333-1")]), date(2026, 11, 16))
    row = block["registrations"][0]
    assert row["effective_date"] is None
    assert row["effective_date_basis"] is None
    assert row["three_year_limit"] is None
    assert row["three_year_limit_unavailable_reason"] == "no_effect_notice_in_index"


def test_an_effect_notice_before_the_filing_is_not_its_effectiveness():
    rows = [("S-3", "2026-10-01", "333-1"), ("EFFECT", "2026-09-01", "333-1")]
    row = shelf.build_shelf_registration(_index(rows), date(2026, 11, 16))["registrations"][0]
    assert row["effective_date"] is None


def test_an_effect_notice_of_another_file_number_is_not_matched():
    rows = [("S-3", "2026-10-01", "333-1"), ("EFFECT", "2026-10-05", "333-2")]
    row = shelf.build_shelf_registration(_index(rows), date(2026, 11, 16))["registrations"][0]
    assert row["effective_date"] is None


def test_an_old_non_automatic_shelf_without_effect_notice_is_not_served():
    """Déposée avant la fenêtre et jamais déclarée effective dans l'index : rien
    ne permet de la dire en vigueur."""
    block = shelf.build_shelf_registration(_index([("S-3", "2022-01-01", "333-1")]), date(2026, 11, 16))
    assert block["registrations"] == []


def test_a_shelf_filed_before_the_window_but_effective_inside_is_served():
    rows = [("S-3", "2023-11-01", "333-1"), ("EFFECT", "2023-12-01", "333-1")]
    block = shelf.build_shelf_registration(_index(rows), date(2026, 11, 16))
    assert _summary(block) == [("S-3", "2023-11-01", "2026-12-01")]


def test_february_29_limit_falls_on_february_28():
    block = shelf.build_shelf_registration(_index([("S-3ASR", "2024-02-29", "333-1")]), date(2026, 11, 16))
    assert block["registrations"][0]["three_year_limit"] == "2027-02-28"


def test_the_limit_day_itself_is_still_served():
    block = shelf.build_shelf_registration(_index([("S-3ASR", "2023-11-16", "333-1")]), date(2026, 11, 16))
    assert _summary(block) == [("S-3ASR", "2023-11-16", "2026-11-16")]


@pytest.mark.parametrize(
    "files",
    [
        [{"name": "p1", "filingFrom": "2020-01-01", "filingTo": "2024-01-01"}],
        [{"name": "p1", "filingFrom": "2020-01-01"}],  # borne absente : la page peut tout couvrir
    ],
)
def test_a_page_that_may_reach_the_window_makes_it_incomplete(files: list[dict[str, Any]]):
    block = shelf.build_shelf_registration(
        _index([("S-3ASR", "2025-01-01", "333-1")], files), date(2026, 11, 16)
    )
    assert block["index_complete_for_window"] is False
    # ce qui est trouvé reste servi : seule l'absence d'une autre ligne n'est pas établie
    assert _summary(block) == [("S-3ASR", "2025-01-01", "2028-01-01")]


def test_an_empty_recent_block_serves_an_empty_list_not_a_default():
    block = shelf.build_shelf_registration({"cik": "1", "filings": {"recent": {}}}, date(2026, 11, 16))
    assert block["registrations"] == []
    assert block["index_complete_for_window"] is True


# ---------------------------------------------------------------------------
# la lecture


class _Edgar:
    def __init__(self, result: Any = None, error: Exception | None = None) -> None:
        self.result = result
        self.error = error
        self.calls: list[str] = []

    async def get_submissions_resolved(self, symbol: str) -> Any:
        self.calls.append(symbol)
        if self.error is not None:
            raise self.error
        return self.result, {"merged": False}

    async def search_filings_bounded(self, *_: Any) -> Any:
        # R13-1b : la route lit aussi le plein texte pour `atm_program`, hors sujet ici
        raise SourceUnavailableError("edgar", "plein texte hors sujet ici")


def test_out_of_us_coverage_costs_no_call():
    edgar = _Edgar(result=_index_from_gel("EOG"))
    for symbol in ("AIXA.DE", "6525.T"):
        assert asyncio.run(shelf.read_shelf_registration(symbol, edgar, AS_OF_R13_0)) == (
            None, "out_of_coverage",
        )
    assert edgar.calls == []


@pytest.mark.parametrize(
    "error, reason",
    [
        (TickerNotFoundError(), "not_in_sec_ticker_table"),
        (SourceUnavailableError("edgar", "User-Agent absent"), "source_unavailable"),
        (DataIncompleteError(200), "empty_submissions"),
    ],
)
def test_each_known_refusal_has_its_own_reason(error: Exception, reason: str):
    assert asyncio.run(
        shelf.read_shelf_registration("EOG", _Edgar(error=error), AS_OF_R13_0)
    ) == (None, reason)


def test_an_unknown_defect_is_not_disguised_as_an_absence():
    with pytest.raises(RuntimeError):
        asyncio.run(shelf.read_shelf_registration("EOG", _Edgar(error=RuntimeError("bug")), AS_OF_R13_0))


def test_a_covered_title_is_read_on_the_resolved_index():
    """Le même index que `/filings` : XOM dépose ses étagères sous le CIK déclarant."""
    edgar = _Edgar(result=_fixture("XOM_reporting"))
    block, reason = asyncio.run(shelf.read_shelf_registration("XOM", edgar, date(2026, 8, 7)))
    assert reason is None
    assert edgar.calls == ["XOM"]
    assert _summary(block) == [("S-3ASR", "2026-02-18", "2029-02-18")]


# ---------------------------------------------------------------------------
# la route : le bloc est À CÔTÉ de `data`, jamais dedans


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Any:
    async def fake_quality(symbol: str, *_: Any, **__: Any) -> dict[str, Any]:
        return {"symbol": symbol, "years": []}

    monkeypatch.setattr(ticker_routes.quality, "get_quality", fake_quality)
    monkeypatch.setattr(ticker_routes.quality, "get_quality_without_sec", fake_quality)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def test_route_serves_the_block_beside_data(client: Any):
    client.app.dependency_overrides[get_services] = lambda: (
        None, _Edgar(result=_index_from_gel("ARDX")), None,
    )
    body = client.get("/api/v1/ticker/ARDX/quality").json()
    assert body["family"] == "quality"
    assert "shelf_registration" not in body["data"]
    assert body["shelf_registration"]["registrations"][0]["form"] == "S-3ASR"
    assert body["shelf_registration_unavailable_reason"] is None


def test_route_names_the_absence_out_of_the_us(client: Any):
    edgar = _Edgar(result=_index_from_gel("EOG"))
    client.app.dependency_overrides[get_services] = lambda: (None, edgar, object())
    response = client.get("/api/v1/ticker/AIXA.DE/quality")
    assert response.status_code == 200
    body = response.json()
    assert body["shelf_registration"] is None
    assert body["shelf_registration_unavailable_reason"] == "out_of_coverage"
    assert edgar.calls == []


def test_route_keeps_the_scores_when_the_sec_index_is_down(client: Any):
    edgar = _Edgar(error=SourceUnavailableError("edgar", "User-Agent absent"))
    client.app.dependency_overrides[get_services] = lambda: (None, edgar, None)
    response = client.get("/api/v1/ticker/EOG/quality")
    assert response.status_code == 200
    body = response.json()
    assert body["data"] == {"symbol": "EOG", "years": []}
    assert body["shelf_registration"] is None
    assert body["shelf_registration_unavailable_reason"] == "source_unavailable"
