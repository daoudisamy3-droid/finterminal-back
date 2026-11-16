"""Tests OFFLINE du bloc synchrone ownership et de son endpoint.

Robustesse hors échantillon : l'endpoint doit tenir sur ~7 700 émetteurs
vivants qu'on ne peut pas tester un par un. Ce fichier verrouille les
garanties qui rendent ça possible — jamais d'exception qui fait tomber la
réponse, jamais d'omission silencieuse, temps de réponse borné.

Le module `edgar` est remplacé par un faux dans `sys.modules` : aucun réseau.
"""

from __future__ import annotations

import sys
import types
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.exceptions import TickerNotFoundError
from app.services.edgar import _fetch_ownership_sync
from app.services.ownership import (
    ERA_LEGACY,
    ERA_STRUCTURED,
    INTENT_ACTIVE,
    build_block_row,
    build_payload,
    build_planned_sale_row,
)
from app.services.rate_limiter import RateLimiter
from tests.test_ownership import (
    BERKSHIRE_LEGACY,
    CAPITAL_WORLD,
    _Person,
    COMMON,
    SALE_COMMON,
    _Filer,
    _Form144,
)


class _Header:
    def __init__(self, filers):
        self.filers = filers


class _FakeFiling:
    """Filing edgartools minimal, avec compteur d'appels à `.obj()`."""

    def __init__(self, form, filing_date, filers=None, obj=None, raises=None, delay=0.0):
        self.form = form
        self.filing_date = filing_date
        self.accession_no = f"acc-{form}-{filing_date}"
        self.url = f"https://www.sec.gov/{self.accession_no}"
        self.header = _Header(filers or [])
        self._obj = obj
        self._raises = raises
        self._delay = delay
        self.obj_calls = 0

    def obj(self):
        self.obj_calls += 1
        if self._delay:
            import time as _time

            _time.sleep(self._delay)
        if self._raises:
            raise self._raises
        return self._obj


class _FakeFilings:
    def __init__(self, items):
        self._items = list(items)

    def head(self, n):
        return _FakeFilings(self._items[:n])

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class _Parsed:
    def __init__(self, persons):
        self.reporting_persons = persons


def _install_company(monkeypatch, blocks, sales, cik=1529274):
    class _Company:
        def __init__(self, symbol):
            self.cik = cik

        def get_filings(self, form):
            return _FakeFilings(sales if form == "144" else blocks)

    module = types.ModuleType("edgar")
    module.Company = _Company
    monkeypatch.setitem(sys.modules, "edgar", module)


def _limiter():
    # Débit énorme : on teste la logique, pas la cadence.
    return RateLimiter(100_000)


# ---------------------------------------------------------------------------
# La décision structurante : jamais de .obj() sur un dépôt legacy
# ---------------------------------------------------------------------------


def test_legacy_filings_are_never_obj_parsed(monkeypatch):
    """Mesuré : le parse legacy monte à 13 s et ne rend AUCUN chiffre.

    L'en-tête donne le nom du déposant en 0,02 s. Cette asymétrie est la
    décision centrale de la PR, elle doit être verrouillée par un test.
    """
    legacy = _FakeFiling(
        "SC 13G/A",
        date(2024, 2, 14),
        filers=[_Filer("BERKSHIRE HATHAWAY INC", "0001067983")],
        obj=_Parsed([BERKSHIRE_LEGACY]),
    )
    structured = _FakeFiling(
        "SCHEDULE 13D", date(2026, 6, 29), obj=_Parsed([CAPITAL_WORLD])
    )
    _install_company(monkeypatch, [structured, legacy], [])

    out = _fetch_ownership_sync("ALKT", _limiter())

    assert legacy.obj_calls == 0, "aucun .obj() ne doit partir sur un dépôt legacy"
    assert structured.obj_calls == 1
    rows = {r["era"]: r for r in out["blocks"]}
    assert rows[ERA_LEGACY]["holder"] == "BERKSHIRE HATHAWAY INC"
    assert rows[ERA_LEGACY]["percent_of_class"] is None
    assert rows[ERA_STRUCTURED]["percent_of_class"] == 9.7


# ---------------------------------------------------------------------------
# Isolation des pannes unitaires
# ---------------------------------------------------------------------------


def test_one_broken_filing_does_not_sink_the_endpoint(monkeypatch):
    """Un ConnectTimeout a été observé sur 3 % des dépôts en conditions réelles."""
    ok = _FakeFiling("SCHEDULE 13D", date(2026, 6, 29), obj=_Parsed([CAPITAL_WORLD]))
    ko = _FakeFiling(
        "SCHEDULE 13G", date(2026, 4, 29), raises=ConnectionError("timeout")
    )
    _install_company(monkeypatch, [ok, ko], [])

    out = _fetch_ownership_sync("ALKT", _limiter())

    assert len(out["blocks"]) == 2, "le dépôt illisible reste listé"
    assert out["counts"]["parse_failed"] == 1
    broken = [r for r in out["blocks"] if r["degraded_reason"] == "parse_failed"][0]
    assert broken["accession_number"] and broken["edgar_url"]


def test_broken_form_144_is_isolated_too(monkeypatch):
    _install_company(
        monkeypatch,
        [],
        [_FakeFiling("144", date(2026, 5, 28), raises=ValueError("document illisible"))],
    )
    out = _fetch_ownership_sync("EOG", _limiter())
    assert len(out["planned_sales"]) == 1
    assert out["counts"]["parse_failed"] == 1
    assert out["planned_sales"][0]["edgar_url"]


def test_listing_failure_degrades_to_empty_not_exception(monkeypatch):
    class _Company:
        def __init__(self, symbol):
            self.cik = 1

        def get_filings(self, form):
            raise RuntimeError("EDGAR indisponible")

    module = types.ModuleType("edgar")
    module.Company = _Company
    monkeypatch.setitem(sys.modules, "edgar", module)

    out = _fetch_ownership_sync("EOG", _limiter())
    assert out["blocks"] == [] and out["planned_sales"] == []


def test_unknown_company_maps_to_ticker_not_found(monkeypatch):
    class CompanyNotFoundError(LookupError):
        pass

    def _company(symbol):
        raise CompanyNotFoundError("Company not found: 'ZZZZ'")

    module = types.ModuleType("edgar")
    module.Company = _company
    monkeypatch.setitem(sys.modules, "edgar", module)

    with pytest.raises(TickerNotFoundError):
        _fetch_ownership_sync("ZZZZ", _limiter())


# ---------------------------------------------------------------------------
# Budget de temps : le pire cas doit être borné
# ---------------------------------------------------------------------------


def test_parse_budget_degrades_the_tail(monkeypatch):
    """Passé le budget, les dépôts restants sortent dégradés — jamais omis."""
    import app.services.ownership as ownership_module

    monkeypatch.setattr(ownership_module, "PARSE_BUDGET_SECONDS", 0.15)
    slow = _FakeFiling(
        "SCHEDULE 13D", date(2026, 6, 29), obj=_Parsed([CAPITAL_WORLD]), delay=0.2
    )
    rest = [
        _FakeFiling("SCHEDULE 13G", date(2026, 4, i + 1), obj=_Parsed([CAPITAL_WORLD]))
        for i in range(3)
    ]
    _install_company(monkeypatch, [slow] + rest, [])

    out = _fetch_ownership_sync("ALKT", _limiter())

    assert len(out["blocks"]) == 4, "aucune ligne perdue"
    assert out["counts"]["parse_skipped_budget"] == 3
    assert all(f.obj_calls == 0 for f in rest), "rien ne doit être parsé hors budget"
    skipped = [
        r for r in out["blocks"] if r["degraded_reason"] == "parse_budget_exhausted"
    ]
    assert len(skipped) == 3
    assert all(r["edgar_url"] for r in skipped)


# ---------------------------------------------------------------------------
# Détenteur et comptage
# ---------------------------------------------------------------------------


def test_structured_without_reporting_person_falls_back_to_header(monkeypatch):
    """GME : le 13D/A structuré n'expose parfois aucun reporting person."""
    filing = _FakeFiling(
        "SCHEDULE 13D/A",
        date(2026, 7, 17),
        filers=[
            _Filer("GameStop Corp.", "0001326380"),
            _Filer("RC Ventures LLC", "0001822844"),
        ],
        obj=_Parsed([]),
    )
    _install_company(monkeypatch, [filing], [], cik=1326380)

    out = _fetch_ownership_sync("GME", _limiter())

    assert out["blocks"][0]["holder"] == "RC Ventures LLC"
    assert out["blocks"][0]["intent"] == INTENT_ACTIVE
    assert out["blocks"][0]["degraded"] is True


def test_structured_row_takes_holder_cik_from_header_not_issuer(monkeypatch):
    """R16-1a : edgartools rend le CIK du déclarant vide (2 lignes sur 64)."""
    filing = _FakeFiling(
        "SCHEDULE 13D/A",
        date(2026, 11, 6),
        filers=[
            _Filer("Corvus Issuer Inc", "0000000777"),
            _Filer("ICAHN CARL C", "0000921669"),
        ],
        obj=_Parsed([CAPITAL_WORLD]),
    )
    _install_company(monkeypatch, [filing], [], cik=777)

    row = _fetch_ownership_sync("CVI", _limiter())["blocks"][0]

    assert row["holder_cik"] == "0000921669"  # jamais celui de l'émetteur
    assert row["holder"] == "Capital World Investors"  # le nom reste celui du déclarant
    assert row["percent_of_class"] == 9.7  # les chiffres ne bougent pas


def test_structured_row_keeps_person_cik_when_edgartools_gives_one(monkeypatch):
    person = _Person(**{**CAPITAL_WORLD.__dict__, "cik": "0000111222"})
    filing = _FakeFiling(
        "SCHEDULE 13G",
        date(2026, 11, 6),
        filers=[_Filer("AUTRE", "0000999999")],
        obj=_Parsed([person]),
    )
    _install_company(monkeypatch, [filing], [])

    assert _fetch_ownership_sync("ALKT", _limiter())["blocks"][0]["holder_cik"] == "0000111222"


def test_structured_row_with_unreadable_header_stays_served_with_null_cik(monkeypatch):
    class _BrokenFiling(_FakeFiling):
        @property
        def header(self):
            raise RuntimeError("en-tête illisible")

        @header.setter
        def header(self, _):
            pass

    filing = _BrokenFiling(
        "SCHEDULE 13D", date(2026, 6, 29), obj=_Parsed([CAPITAL_WORLD])
    )
    _install_company(monkeypatch, [filing], [])

    out = _fetch_ownership_sync("ALKT", _limiter())

    row = out["blocks"][0]
    assert row["holder_cik"] is None
    assert row["percent_of_class"] == 9.7, "la ligne chiffrée n'est pas perdue"
    assert row["degraded_reason"] is None


def test_counts_and_form_144_nominal_path(monkeypatch):
    _install_company(
        monkeypatch,
        [_FakeFiling("SCHEDULE 13G", date(2026, 4, 29), obj=_Parsed([CAPITAL_WORLD]))],
        [_FakeFiling("144", date(2026, 5, 28), obj=_Form144())],
    )
    out = _fetch_ownership_sync("EOG", _limiter())
    counts = out["counts"]
    assert counts["blocks_returned"] == 1 and counts["blocks_available"] == 1
    assert counts["planned_sales_returned"] == 1
    assert counts["parse_failed"] == 0 and counts["parse_skipped_budget"] == 0
    assert out["planned_sales"][0]["seller"] == "CHARLES CRISP"
    assert out["planned_sales"][0]["shares_to_be_sold"] == 1887


def test_ticker_with_no_ownership_filings_returns_empty_lists(monkeypatch):
    _install_company(monkeypatch, [], [])
    out = _fetch_ownership_sync("NOFILINGS", _limiter())
    assert out["blocks"] == [] and out["planned_sales"] == []
    assert out["counts"]["blocks_available"] == 0
    assert "disclaimer" in out


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@pytest.fixture
def client():
    import app.main as main_module

    with TestClient(main_module.app) as test_client:
        yield test_client


def test_non_us_ticker_is_gated_404(client):
    response = client.get("/api/v1/ticker/AIXA.DE/ownership-filings")
    assert response.status_code == 404
    body = response.json()
    assert body["error"] == "out_of_coverage"
    assert body["symbol"] == "AIXA.DE"


def test_endpoint_wraps_payload_in_the_standard_envelope(client):
    import app.main as main_module

    class _EdgarStub:
        async def get_ownership_filings(self, symbol):
            return build_payload(
                [
                    build_block_row(
                        form="SCHEDULE 13D",
                        filed_date=date(2026, 6, 29),
                        person=CAPITAL_WORLD,
                        **COMMON,
                    )
                ],
                [
                    build_planned_sale_row(
                        notice_date=date(2026, 5, 28), notice=_Form144(), **SALE_COMMON
                    )
                ],
                {
                    "blocks_returned": 1,
                    "blocks_available": 1,
                    "planned_sales_returned": 1,
                    "planned_sales_available": 1,
                    "parse_failed": 0,
                    "parse_skipped_budget": 0,
                },
            )

        async def close(self):
            pass

    main_module.app.state.edgar = _EdgarStub()
    response = client.get("/api/v1/ticker/ALKT/ownership-filings")

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "edgar"
    assert body["family"] == "ownership_filings"
    # `block_changes` ajouté par R16-1b, à côté des blocs (voir test_ownership).
    assert set(body["data"]) == {
        "blocks", "block_changes", "planned_sales", "counts", "disclaimer",
    }
    # Le déclarant de la fixture n'a pas de CIK : rien n'est apparié par le nom.
    assert body["data"]["block_changes"]["rows"][0]["status"] == "no_holder_cik"
    assert body["data"]["blocks"][0]["intent"] == INTENT_ACTIVE
    assert body["data"]["planned_sales"][0]["seller"] == "CHARLES CRISP"
    # Pas de double enveloppe : `data.data` n'existe pas.
    assert "data" not in body["data"]


def test_endpoint_503_does_not_leak_internals(client):
    import app.main as main_module
    from app.exceptions import SourceUnavailableError

    class _EdgarStub:
        async def get_ownership_filings(self, symbol):
            raise SourceUnavailableError(
                "edgar", "ownership failed: CompanyNotFoundError trace interne"
            )

        async def close(self):
            pass

    main_module.app.state.edgar = _EdgarStub()
    response = client.get("/api/v1/ticker/ALKT/ownership-filings")
    assert response.status_code == 503
    assert "CompanyNotFoundError" not in response.json()["detail"]


def test_unknown_us_ticker_is_404_not_503(client):
    import app.main as main_module

    class _EdgarStub:
        async def get_ownership_filings(self, symbol):
            raise TickerNotFoundError()

        async def close(self):
            pass

    main_module.app.state.edgar = _EdgarStub()
    response = client.get("/api/v1/ticker/ZZZZ/ownership-filings")
    assert response.status_code == 404
    assert response.json().get("error") != "out_of_coverage"


def test_hard_ceiling_returns_a_clean_error(monkeypatch):
    """Un appel edgartools bloqué ne doit jamais dépasser le budget du front.

    Mesuré sur KO : un ReadTimeout d'edgartools a porté la réponse à 34 s. Ni
    son timeout ni ses tentatives ne sont réglables depuis l'extérieur, d'où ce
    plafond mural.
    """
    import asyncio

    import app.services.edgar as edgar_module
    from app.cache import Cache
    from app.exceptions import SourceUnavailableError
    from tests.conftest import FakeCache

    monkeypatch.setattr(edgar_module, "OWNERSHIP_HARD_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setenv("EDGAR_IDENTITY", "FinTerminal test@example.com")

    service = edgar_module.EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=FakeCache(),
        limiter=RateLimiter(100_000),
    )

    async def _hang(fn, *args):
        await asyncio.sleep(5)

    monkeypatch.setattr(service, "_run_metered", _hang)

    with pytest.raises(SourceUnavailableError) as exc:
        asyncio.run(service.get_ownership_filings("EOG"))
    assert "timeout" in exc.value.reason
    assert Cache  # le module reste importable, garde-fou de lisibilité


def test_planned_sales_are_parsed_before_blocks(monkeypatch):
    """Quand le budget mord, ce sont les blocs qui tombent, pas les préavis.

    Un Form 144 est de la donnée fraîche et actionnable ; un bloc legacy est
    ancien et déjà dégradé par construction. Mesuré avant inversion : MSFT
    sacrifiait 13 lignes et EOG 9, toutes côté préavis.

    Le budget est réglé pour ne couvrir qu'un seul parse : celui qui passe doit
    être le préavis.
    """
    import app.services.ownership as ownership_module

    monkeypatch.setattr(ownership_module, "PARSE_BUDGET_SECONDS", 0.15)
    sale = _FakeFiling("144", date(2026, 5, 28), obj=_Form144(), delay=0.2)
    blocks = [
        _FakeFiling("SCHEDULE 13G", date(2026, 4, i + 1), obj=_Parsed([CAPITAL_WORLD]))
        for i in range(3)
    ]
    _install_company(monkeypatch, blocks, [sale])

    out = _fetch_ownership_sync("MSFT", _limiter())

    assert sale.obj_calls == 1, "le préavis doit être parsé"
    assert out["planned_sales"][0]["seller"] == "CHARLES CRISP"
    assert out["planned_sales"][0]["degraded"] is False

    assert all(f.obj_calls == 0 for f in blocks), "les blocs cèdent le budget"
    assert out["counts"]["parse_skipped_budget"] == 3
    assert all(
        r["degraded_reason"] == "parse_budget_exhausted" for r in out["blocks"]
    )
    # Aucune ligne perdue malgré l'arbitrage.
    assert len(out["blocks"]) == 3


def test_ownership_cache_version_is_bumped():
    """Le contenu servi change (arbitrage du budget) : la clé doit changer.

    Même raisonnement qu'en PR #19 — sans bump, les tickers déjà chauds
    serviraient l'ancien arbitrage pendant 24 h.
    """
    from app.services.edgar import EDGARService

    version = EDGARService._OWNERSHIP_CACHE_VERSION
    assert version.startswith("v")
    assert version not in ("v1", "v2", "v3"),"chaque révision d'ordre change le contenu servi"


def test_three_tier_parse_order(monkeypatch):
    """Préavis, puis blocs structurés, puis blocs legacy.

    Budget artificiellement serré pour ne couvrir que les deux premiers
    niveaux : le préavis et le bloc structuré doivent passer, seul le legacy
    doit céder. C'est exactement le cas mesuré à froid sur MSFT, où l'ordre
    précédent laissait le budget partir dans les legacy et sacrifiait les
    2 blocs structurés — la donnée la plus riche pour la plus pauvre.
    """
    import app.services.ownership as ownership_module

    monkeypatch.setattr(ownership_module, "PARSE_BUDGET_SECONDS", 0.30)

    # Les délais portent sur .obj(), que le chemin legacy n'emprunte jamais :
    # ce sont donc le préavis et le structuré qui consomment tout le budget,
    # exactement comme en conditions réelles.
    sale = _FakeFiling("144", date(2026, 8, 5), obj=_Form144(), delay=0.20)
    # Ordre de DÉPÔT : legacy en tête, structuré au milieu — donc l'ordre de
    # traitement doit différer de l'ordre de la liste.
    legacy_old = _FakeFiling(
        "SC 13G/A",
        date(2024, 2, 13),
        filers=[_Filer("VANGUARD GROUP INC", "0000102909")],
    )
    structured = _FakeFiling(
        "SCHEDULE 13G", date(2026, 4, 29), obj=_Parsed([CAPITAL_WORLD]), delay=0.20
    )
    legacy_older = _FakeFiling(
        "SC 13G/A",
        date(2023, 2, 13),
        filers=[_Filer("BlackRock Inc.", "0001364742")],
    )
    _install_company(monkeypatch, [legacy_old, structured, legacy_older], [sale])

    out = _fetch_ownership_sync("MSFT", _limiter())

    # Niveau 1 : le préavis passe.
    assert out["planned_sales"][0]["seller"] == "CHARLES CRISP"
    assert out["planned_sales"][0]["degraded"] is False

    rows = out["blocks"]
    assert len(rows) == 3, "aucune ligne perdue"

    # Niveau 2 : le bloc structuré passe, avec ses chiffres.
    served = {r["form"]: r for r in rows}
    assert served["SCHEDULE 13G"]["percent_of_class"] == 9.7
    assert served["SCHEDULE 13G"]["degraded"] is False

    # Niveau 3 : les legacy cèdent le budget.
    assert out["counts"]["parse_skipped_budget"] == 2
    skipped = [r for r in rows if r["degraded_reason"] == "parse_budget_exhausted"]
    assert len(skipped) == 2
    assert all(r["era"] == ERA_LEGACY for r in skipped)
    assert all(r["edgar_url"] for r in skipped)


def test_payload_order_stays_chronological_not_processing_order(monkeypatch):
    """L'ordre de traitement est interne : le payload garde l'ordre de dépôt.

    Sans ça, prioriser les structurés remonterait les blocs récents en tête et
    casserait la lecture chronologique côté consommateur.
    """
    legacy_first = _FakeFiling(
        "SC 13G/A", date(2024, 2, 13), filers=[_Filer("VANGUARD GROUP INC", "0000102909")]
    )
    structured_second = _FakeFiling(
        "SCHEDULE 13G", date(2026, 4, 29), obj=_Parsed([CAPITAL_WORLD])
    )
    _install_company(monkeypatch, [legacy_first, structured_second], [])

    out = _fetch_ownership_sync("MSFT", _limiter())

    assert [r["form"] for r in out["blocks"]] == ["SC 13G/A", "SCHEDULE 13G"]
    assert [r["filed_date"] for r in out["blocks"]] == ["2024-02-13", "2026-04-29"]
