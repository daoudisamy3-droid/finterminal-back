"""D16 : un dépôt listé sous l'émetteur n'est pas toujours un dépôt SUR lui.

Mesuré au MCP le 2026-11-17 sur RIO : `ticker_ownership_filings('RIO')` sert
deux `SCHEDULE 13D/A` dont le déclarant est `Rio Tinto plc`, CIK 0000863064 —
celui de l'émetteur — à 19 004 925 actions (9,5 puis 8,42 %), et
`block_changes` les compare entre eux (Δ −1,08 point). C'est une participation
de Rio Tinto dans une autre société. Le pouvoir de le dire est dans le dépôt :
`issuerCIK` du XML, `SUBJECT COMPANY` de l'en-tête. Aucun jugement.
"""

from __future__ import annotations

from datetime import date

from app.services.edgar import _fetch_ownership_sync
from app.services.ownership import (
    EXCLUDED_ISSUER_IS_DECLARANT,
    EXCLUDED_SUBJECT_IS_OTHER,
    MAX_BLOCKS,
    build_payload,
    exclusion_reason,
    subject_ciks_from_header,
)
from tests.test_ownership import CAPITAL_WORLD, _Filer, _Person
from tests.test_ownership_fetch import (
    _FakeFiling,
    _install_company,
    _limiter,
)

RIO_CIK = 863064

# Relevé servi le 2026-11-17 : le déclarant porte le CIK de l'émetteur.
RIO_AS_DECLARANT = _Person(
    name="Rio Tinto plc",
    cik="0000863064",
    citizenship="X0",
    percent_of_class=8.42,
    aggregate_amount=19004925,
    sole_voting_power=0,
    shared_voting_power=19004925,
    sole_dispositive_power=0,
    shared_dispositive_power=19004925,
)


class _Subject:
    def __init__(self, cik):
        self.company_information = type("CI", (), {"cik": cik, "name": "X"})()


class _HeaderWithSubject:
    def __init__(self, filers, subjects):
        self.filers = filers
        self.subject_companies = [_Subject(c) for c in subjects]


class _Issuer:
    def __init__(self, cik):
        self.cik = cik


class _ParsedWithIssuer:
    def __init__(self, persons, issuer_cik):
        self.reporting_persons = persons
        self.issuer_info = _Issuer(issuer_cik)


# ---------------------------------------------------------------------------
# La règle, pure
# ---------------------------------------------------------------------------


def test_subject_other_than_issuer_is_excluded():
    assert exclusion_reason(["0001234567"], None, RIO_CIK) == EXCLUDED_SUBJECT_IS_OTHER


def test_subject_is_issuer_keeps_the_row():
    assert exclusion_reason(["0000863064"], "0001364742", RIO_CIK) is None


def test_one_of_several_subjects_is_the_issuer_keeps_the_row():
    assert exclusion_reason(["0001234567", "863064"], None, RIO_CIK) is None


def test_declarant_with_the_issuer_cik_is_excluded_when_subject_unread():
    assert exclusion_reason([], "0000863064", RIO_CIK) == EXCLUDED_ISSUER_IS_DECLARANT


def test_nothing_readable_decides_nothing():
    """Ligne hors budget, illisible ou sans en-tête : servie, jamais écartée."""
    assert exclusion_reason([], None, RIO_CIK) is None
    assert exclusion_reason(["", None, "000"], None, RIO_CIK) is None


def test_unknown_issuer_cik_decides_nothing():
    assert exclusion_reason(["0001234567"], "0000863064", None) is None


def test_subjects_are_read_from_the_header():
    header = _HeaderWithSubject([], ["0001234567", "", None])
    assert subject_ciks_from_header(header) == ["0001234567"]
    assert subject_ciks_from_header(object()) == []
    assert subject_ciks_from_header(None) == []


# ---------------------------------------------------------------------------
# Le bloc synchrone
# ---------------------------------------------------------------------------


def test_rio_declaring_on_another_company_is_not_served(monkeypatch):
    """Le cas mesuré : le XML vise une autre société, le déclarant est RIO."""
    own = _FakeFiling(
        "SCHEDULE 13D/A",
        date(2026, 4, 1),
        obj=_ParsedWithIssuer([RIO_AS_DECLARANT], "0001234567"),
    )
    holder = _FakeFiling(
        "SCHEDULE 13G/A",
        date(2025, 4, 23),
        obj=_ParsedWithIssuer([CAPITAL_WORLD], "0000863064"),
    )
    _install_company(monkeypatch, [own, holder], [], cik=RIO_CIK)

    out = _fetch_ownership_sync("RIO", _limiter())

    assert [b["holder"] for b in out["blocks"]] == ["Capital World Investors"]
    assert out["counts"]["blocks_excluded_not_about_issuer"] == 1
    assert out["counts"]["blocks_available"] == 2
    assert out["counts"]["blocks_returned"] == 1
    assert [r["accession_number"] for r in out["block_changes"]["rows"]] == [
        out["blocks"][0]["accession_number"]
    ], "une ligne écartée n'est jamais le précédent d'une autre"


def test_declarant_cik_alone_excludes_when_xml_has_no_issuer(monkeypatch):
    own = _FakeFiling(
        "SCHEDULE 13D/A",
        date(2025, 6, 18),
        obj=_ParsedWithIssuer([RIO_AS_DECLARANT], ""),
    )
    _install_company(monkeypatch, [own], [], cik=RIO_CIK)

    out = _fetch_ownership_sync("RIO", _limiter())

    assert out["blocks"] == []
    assert out["counts"]["blocks_excluded_not_about_issuer"] == 1


def test_legacy_filing_by_the_issuer_is_read_by_its_subject_company(monkeypatch):
    """Les `SC 13D/A` de 2021-2023 sous RIO sortent sans détenteur : l'émetteur
    est le seul déclarant. L'en-tête nomme la société visée."""
    own = _FakeFiling("SC 13D/A", date(2022, 11, 25))
    own.header = _HeaderWithSubject(
        [_Filer("RIO TINTO PLC", "0000863064")], ["0001158041"]
    )
    blackrock = _FakeFiling("SC 13G/A", date(2024, 1, 25))
    blackrock.header = _HeaderWithSubject(
        [_Filer("BlackRock Inc.", "0001364742")], ["0000863064"]
    )
    _install_company(monkeypatch, [blackrock, own], [], cik=RIO_CIK)

    out = _fetch_ownership_sync("RIO", _limiter())

    assert [b["holder"] for b in out["blocks"]] == ["BlackRock Inc."]
    assert out["counts"]["blocks_excluded_not_about_issuer"] == 1
    assert own.obj_calls == 0, "jamais de .obj() sur un legacy, même pour écarter"


def test_header_without_subject_keeps_the_legacy_row(monkeypatch):
    """Un en-tête sans `SUBJECT COMPANY` ne décide rien : la ligne reste."""
    filing = _FakeFiling(
        "SC 13D/A", date(2022, 11, 25), filers=[_Filer("RIO TINTO PLC", "0000863064")]
    )
    _install_company(monkeypatch, [filing], [], cik=RIO_CIK)

    out = _fetch_ownership_sync("RIO", _limiter())

    assert len(out["blocks"]) == 1 and out["blocks"][0]["holder"] is None
    assert out["counts"]["blocks_excluded_not_about_issuer"] == 0


def test_budget_exhausted_rows_are_never_excluded(monkeypatch):
    import app.services.ownership as ownership

    monkeypatch.setattr(ownership, "PARSE_BUDGET_SECONDS", -1.0)
    filing = _FakeFiling(
        "SCHEDULE 13D/A",
        date(2026, 4, 1),
        obj=_ParsedWithIssuer([RIO_AS_DECLARANT], "0001234567"),
    )
    _install_company(monkeypatch, [filing], [], cik=RIO_CIK)

    out = _fetch_ownership_sync("RIO", _limiter())

    assert out["blocks"][0]["degraded_reason"] == "parse_budget_exhausted"
    assert out["counts"]["blocks_excluded_not_about_issuer"] == 0


# ---------------------------------------------------------------------------
# La fenêtre reste celle de la liste SEC
# ---------------------------------------------------------------------------


def test_window_full_counts_listed_filings_not_served_rows():
    """RIO : 20 listés, 4 servis. La liste a été coupée à 20 : un précédent
    peut exister au-delà, `full` doit le dire."""
    row = {"holder_cik": "1", "filed_date": "2026-01-01", "accession_number": "a",
           "percent_of_class": 6.0, "aggregate_shares": 100}
    payload = build_payload([row], [], {"blocks_available": MAX_BLOCKS})
    assert payload["block_changes"]["window"] == {"rows": 1, "full": True}
    payload = build_payload([row], [], {"blocks_available": 3})
    assert payload["block_changes"]["window"] == {"rows": 1, "full": False}
