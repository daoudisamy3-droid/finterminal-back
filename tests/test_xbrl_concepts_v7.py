"""Tests OFFLINE de la v7 de `xbrl_facts` : capex complet, dettes fournisseurs,
et le refus nommé quand le CIK résolu ne porte aucun fait.

Deux chantiers, une seule version de cache, parce qu'ils déplacent le MÊME
payload et qu'un lecteur qui n'aurait bumpé qu'une fois aurait servi l'autre
correctif en retard.

Fixtures : les extraits réduits de companyfacts réels figés par
`python -m scripts.extract_xbrl_fixtures --archive companyfacts.zip` (bulk SEC
du 2026-09-16) — aucun réseau. `XOM_mapped` et `XOM_filer` sont les DEUX CIK
d'ExxonMobil, et ils ne se lisent qu'ensemble.

Mesures sur l'univers : `docs/phase0/xbrl-concepts-v7.md`.
Décision : `docs/xbrl-concepts-v7.md`.
"""

from __future__ import annotations

import asyncio
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.exceptions import EntityWithoutXBRLFactsError, OutOfCoverageError
from app.services import xbrl_facts
from app.services.edgar import EDGARService
from app.services.rate_limiter import RateLimiter
from app.services.xbrl_facts import CONCEPTS, IFRS, INSTANT, USGAAP
from tests.conftest import FakeCache, attach_mock

FIXTURES = Path(__file__).parent / "fixtures" / "xbrl"


@lru_cache(maxsize=None)
def _served(name: str) -> dict[str, Any]:
    facts = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return xbrl_facts.extract_fundamentals(facts)


def served(name: str) -> dict[str, Any]:
    return _served(name)


def raw(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def point(data: dict[str, Any], concept: str, year: int) -> dict[str, Any] | None:
    for row in data["concepts"][concept]["series"]:
        if row["year"] == year:
            return row
    return None


def _run(coro):
    return asyncio.run(coro)


def _service(handler) -> EDGARService:
    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=FakeCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(svc, handler)
    return svc


def _handler_for(cik: int, ticker: str, facts: dict[str, Any]):
    def handler(request: httpx.Request) -> httpx.Response:
        if "company_tickers" in str(request.url):
            return httpx.Response(200, json={"0": {"cik_str": cik, "ticker": ticker}})
        return httpx.Response(200, json=facts)

    return handler


# ---------------------------------------------------------------------------
# 1. Capex — le tag englobant devant sa composante
# ---------------------------------------------------------------------------


def test_eog_capex_is_the_development_spending_not_the_acquisitions():
    """Le défaut mesuré, et le seul chiffre qui compte.

    EOG tague ses acquisitions de gisements sous
    `PaymentsToAcquireOilAndGasProperty` (269 M$ en 2025) et son investissement
    de développement sous `…OilAndGasPropertyAndEquipment` (6 115 M$). La
    chaîne ne retenait que le premier : flux de trésorerie libre 2,7 fois trop
    haut, sur un émetteur dont le capex est le poste dominant.
    """
    data = served("EOG")
    row = point(data, "capex", 2025)
    assert row["value"] == 6_115_000_000.0
    assert row["tag_used"] == "PaymentsToAcquireOilAndGasPropertyAndEquipment"


def test_the_encompassing_oil_and_gas_tag_comes_before_its_component():
    """« Le plus englobant avant sa composante, jamais l'inverse. »

    L'ordre n'est pas une intuition : sur les 15 émetteurs du bulk qui taguent
    les deux, l'englobant est plus grand 29 fois, plus petit 17 fois et égal 10
    fois. Et il reste DERRIÈRE le tag corporel générique et
    `PaymentsToAcquireProductiveAssets`, mesurés plus larges.
    """
    chain = CONCEPTS["capex"].usgaap
    assert chain.index("PaymentsToAcquireOilAndGasPropertyAndEquipment") < chain.index(
        "PaymentsToAcquireOilAndGasProperty"
    )
    assert chain.index("PaymentsToAcquirePropertyPlantAndEquipment") == 0
    assert chain.index("PaymentsToAcquireProductiveAssets") == 1


def test_a_lower_priority_tag_never_replaces_a_higher_one_on_a_covered_year():
    """La règle générale, vérifiée sur le couple qui vient d'entrer : même
    déposé plus tard, la composante ne reprend pas une année déjà couverte."""
    facts = {
        "cik": 1, "entityName": "E&P",
        "facts": {"us-gaap": {
            "PaymentsToAcquireOilAndGasPropertyAndEquipment": {"units": {"USD": [
                {"val": 6_115, "start": "2025-01-01", "end": "2025-12-31",
                 "filed": "2026-02-01", "form": "10-K", "accn": "a"},
            ]}},
            "PaymentsToAcquireOilAndGasProperty": {"units": {"USD": [
                {"val": 269, "start": "2025-01-01", "end": "2025-12-31",
                 "filed": "2026-11-01", "form": "10-K", "accn": "b"},
            ]}},
        }},
    }
    row = point(xbrl_facts.extract_fundamentals(facts), "capex", 2025)
    assert row["value"] == 6_115.0


def test_the_sector_component_tags_measured_on_the_bulk_stay_out():
    """Recensés sur les 7 007 émetteurs, écartés un par un — immobilier,
    minier, services publics, transport, logiciels.

    Chacun est soit une COMPOSANTE d'un tag déjà présent, soit une autre
    notion. Les faire entrer gagnerait de la couverture au prix de séries qui
    mélangeraient entretien, acquisitions et développement dans une même
    colonne, ce qui est exactement le défaut corrigé chez EOG, à l'envers.
    """
    excluded = {
        # immobilier — décision d'origine, reconfirmée sur l'univers
        "PaymentsForCapitalImprovements", "PaymentsToAcquireRealEstate",
        "PaymentsToDevelopRealEstateAssets",
        # énergie : exploration/développement et équipement seul
        "PaymentsToExploreAndDevelopOilAndGasProperties",
        "PaymentsToAcquireOilAndGasEquipment",
        # minier
        "PaymentsToAcquireMiningAssets", "PaymentsToAcquireMineralRights",
        # composantes nommées du corporel
        "PaymentsToAcquireMachineryAndEquipment",
        "PaymentsToAcquireOtherPropertyPlantAndEquipment",
        "PaymentsToAcquireOtherProductiveAssets",
        "PaymentsForConstructionInProcess",
        # services publics, transport, flotte louée
        "PaymentsToAcquireWaterAndWasteWaterSystems", "PaymentsForFlightEquipment",
        "PaymentsToAcquireEquipmentOnLease",
        # incorporels
        "PaymentsToDevelopSoftware", "PaymentsForSoftware",
        "PaymentsToAcquireSoftware",
    }
    assert not excluded & set(CONCEPTS["capex"].usgaap)
    assert not excluded & set(CONCEPTS["capex"].ifrs)


def test_the_other_concepts_do_not_claim_the_new_capex_tag():
    """Un tag dans deux chaînes rendrait le même montant sous deux concepts."""
    others = {
        tag
        for name, concept in CONCEPTS.items()
        if name != "capex"
        for tag in concept.usgaap + concept.ifrs
    }
    assert "PaymentsToAcquireOilAndGasPropertyAndEquipment" not in others


# ---------------------------------------------------------------------------
# 2. Dettes fournisseurs — la ressource du BFR, et la symétrie des bases
# ---------------------------------------------------------------------------


def test_accounts_payable_is_a_current_instant_monetary_concept():
    concept = CONCEPTS["accounts_payable"]
    assert concept.period_type == INSTANT
    assert concept.kind == xbrl_facts.MONETARY
    assert CONCEPTS["accounts_receivable"].period_type == INSTANT


def test_the_payable_chain_mirrors_the_receivable_one_tag_for_tag():
    """Le ΔBFR soustrait les dettes fournisseurs aux créances et aux stocks.

    Deux bases de mesure différentes dans une même différence donneraient un
    chiffre faux qui ressemble à un chiffre juste. La chaîne des dettes est
    donc le miroir de celle des créances, à la même profondeur : le poste
    COURANT et COMMERCIAL d'abord, sa variante non bornée au courant ensuite.
    """
    payable = CONCEPTS["accounts_payable"]
    receivable = CONCEPTS["accounts_receivable"]
    assert payable.ifrs == (
        "TradeAndOtherCurrentPayablesToTradeSuppliers",
        "TradeAndOtherPayablesToTradeSuppliers",
    )
    assert receivable.ifrs == ("CurrentTradeReceivables", "TradeReceivables")
    assert len(payable.ifrs) == len(receivable.ifrs)


def test_the_broad_ifrs_payable_tag_is_excluded_like_its_receivable_twin():
    """`TradeAndOtherCurrentPayables` couvre 422 émetteurs contre 312 — et vaut
    1,84 fois la variante fournisseurs (médiane sur 1 313 exercices communs).

    Son jumeau côté créances, `TradeAndOtherCurrentReceivables`, est déjà
    écarté pour la même raison. Prendre l'un sans l'autre ferait un ΔBFR dont
    la ressource est plus large que ses emplois.
    """
    assert "TradeAndOtherCurrentPayables" not in CONCEPTS["accounts_payable"].ifrs
    assert "TradeAndOtherCurrentReceivables" not in CONCEPTS["accounts_receivable"].ifrs


def test_accrued_liabilities_are_never_folded_into_accounts_payable():
    """`AccountsPayableAndAccruedLiabilitiesCurrent` agrège les charges à payer.

    Mesuré sur le bulk : les dettes fournisseurs seules valent 0,463 fois ce
    tag (médiane, 3 333 exercices communs), soit un poste 2,2 fois trop grand.
    388 émetteurs n'ont QUE lui et sortent donc à null — honnêtement.
    """
    assert "AccountsPayableAndAccruedLiabilitiesCurrent" not in CONCEPTS[
        "accounts_payable"
    ].usgaap
    facts = {
        "cik": 2, "entityName": "Accrued Co",
        "facts": {"us-gaap": {
            "Assets": {"units": {"USD": [
                {"val": 100, "end": "2025-12-31", "filed": "2026-02-01",
                 "form": "10-K", "accn": "a"},
            ]}},
            "AccountsPayableAndAccruedLiabilitiesCurrent": {"units": {"USD": [
                {"val": 90, "end": "2025-12-31", "filed": "2026-02-01",
                 "form": "10-K", "accn": "a"},
            ]}},
        }},
    }
    data = xbrl_facts.extract_fundamentals(facts)
    assert data["concepts"]["accounts_payable"]["series"] == []
    assert "accounts_payable" in data["coverage"]["missing_concepts"]


def test_the_us_total_comes_before_its_trade_variant():
    """`AccountsPayableTradeCurrent` est mesuré plus étroit (526 exercices
    contre 85, rapport médian 0,790) : total d'abord, composante ensuite."""
    chain = CONCEPTS["accounts_payable"].usgaap
    assert chain == ("AccountsPayableCurrent", "AccountsPayableTradeCurrent")


@pytest.mark.parametrize(
    "symbol,tag",
    [
        ("RIO", "TradeAndOtherCurrentPayablesToTradeSuppliers"),
        ("SAP", "TradeAndOtherPayablesToTradeSuppliers"),
        ("TM", "TradeAndOtherCurrentPayablesToTradeSuppliers"),
        ("ASML", "AccountsPayableCurrent"),
    ],
)
def test_real_issuers_serve_their_payables_with_the_tag_they_file(symbol, tag):
    """Le repli IFRS gagne sa place sur des dépôts réels : SAP et BHP ne
    taguent pas la variante COURANTE, seulement la variante générale.

    Le tag de l'exercice le plus récent, pas l'ensemble : un émetteur change de
    tag au fil des années (SAP et Toyota en changent), et c'est exactement ce
    que `tag_used` existe pour rendre visible.
    """
    series = served(symbol)["concepts"]["accounts_payable"]["series"]
    assert series, symbol
    assert series[0]["tag_used"] == tag


def test_the_payable_series_never_mixes_two_currencies():
    """Même garde-fou que partout : la devise de présentation, et elle seule."""
    data = served("TM")
    assert data["currency"] == "JPY"
    block = data["concepts"]["accounts_payable"]
    assert block["unit"] == "JPY"
    assert block["series"]


def test_diageo_has_no_payables_and_says_so_rather_than_guessing():
    """DEO ne tague aucun des deux tags retenus : série vide et
    `missing_concepts`, jamais un voisin plus large."""
    data = served("DEO")
    assert data["concepts"]["accounts_payable"]["series"] == []
    assert "accounts_payable" in data["coverage"]["missing_concepts"]


def test_the_three_working_capital_legs_share_one_currency_and_one_period():
    """Ce que la présence d'`accounts_payable` DÉBLOQUE : un ΔBFR calculable
    par l'appelant, sur les mêmes exercices et dans la même devise."""
    data = served("RIO")
    legs = ["accounts_receivable", "inventory", "accounts_payable"]
    units = {data["concepts"][leg]["unit"] for leg in legs}
    assert units == {data["currency"]}
    years = [
        {row["year"] for row in data["concepts"][leg]["series"]} for leg in legs
    ]
    assert years[0] & years[1] & years[2]


# ---------------------------------------------------------------------------
# 3. L'entité vide — un refus NOMMÉ, jamais un payload muet
# ---------------------------------------------------------------------------


def test_the_mapped_xom_cik_carries_no_series_at_all():
    """Le point de départ : `company_tickers.json` fait correspondre `XOM` au
    CIK 2115436, qui dépose bien en us-gaap mais dont les seuls faits viennent
    de 10-Q et de POSASR. Zéro concept, `currency: null`."""
    data = served("XOM_mapped")
    assert data["taxonomy"] == USGAAP
    assert data["currency"] is None
    assert data["coverage"]["concepts_with_data"] == 0


def test_the_other_xom_cik_carries_nineteen_years():
    """Et c'est pour ça que le payload vide était la pire des sorties : la
    donnée existe, sous le CIK 34088, que la table de correspondance ne cite
    plus. « Société sans données » aurait été une affirmation fausse."""
    data = served("XOM_filer")
    assert data["currency"] == "USD"
    assert data["coverage"]["concepts_with_data"] >= 30
    assert data["coverage"]["years_min"] <= 2007
    assert data["coverage"]["years_max"] >= 2025


def test_the_service_refuses_the_empty_entity_with_its_own_label():
    service = _service(_handler_for(2115436, "XOM", raw("XOM_mapped")))
    with pytest.raises(EntityWithoutXBRLFactsError) as exc:
        _run(service.get_fundamentals_long("XOM"))
    assert exc.value.symbol == "XOM"
    assert exc.value.cik == "0002115436"
    assert "2115436" in exc.value.detail
    # Les formes réellement déposées sont dans le message : c'est la seule
    # chose qui distingue les trois causes mesurées les unes des autres.
    assert exc.value.forms_present == ["10-Q"]
    assert "10-Q" in exc.value.detail


def test_the_refusal_does_not_claim_the_sec_stops_at_this_issuer():
    """`out_of_coverage` affirme que la SEC ne couvre pas le titre. Sur XOM
    c'est FAUX. La leçon du `reason` de FINRA, appliquée une seconde fois : le
    statut est partagé, la justification ne l'est pas."""
    service = _service(_handler_for(2115436, "XOM", raw("XOM_mapped")))
    with pytest.raises(EntityWithoutXBRLFactsError) as exc:
        _run(service.get_fundamentals_long("XOM"))
    detail = exc.value.detail
    assert "ne porte aucun fait XBRL" in detail
    assert "plusieurs CIK" in detail
    assert "couverture SEC" in detail


def test_the_refusal_is_an_out_of_coverage_so_every_route_lets_it_through():
    """Sous-classe VOULUE : les huit routes adossées à EDGAR portent déjà
    `except OutOfCoverageError: raise`. Sans ce lien de parenté, le refus
    tomberait dans leur `except Exception` et sortirait en 500."""
    assert issubclass(EntityWithoutXBRLFactsError, OutOfCoverageError)


def test_the_two_post_fetch_gates_are_not_the_same_refusal():
    """Un fonds ne dépose dans AUCUNE taxonomie : `out_of_coverage` est exact
    chez lui. L'entité muette, elle, dépose — deux causes, deux étiquettes."""
    fund = {
        "entityName": "SOME CLOSED-END FUND", "cik": 1234567,
        "facts": {"dei": {}, "ffd": {"TotalFeeAmt": {"units": {}}}},
    }
    service = _service(_handler_for(1234567, "FUND", fund))
    with pytest.raises(OutOfCoverageError) as exc:
        _run(service.get_fundamentals_long("FUND"))
    assert not isinstance(exc.value, EntityWithoutXBRLFactsError)


def test_the_empty_entity_is_never_written_to_the_parsed_cache():
    """Un payload vide en cache reviendrait servi tel quel pendant 7 jours, et
    le refus ne se verrait qu'au premier appel."""
    written: dict[str, Any] = {}

    class _RecordingCache(FakeCache):
        async def set(self, key, value, ttl):
            written[key] = value

    service = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=_RecordingCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(service, _handler_for(2115436, "XOM", raw("XOM_mapped")))
    with pytest.raises(EntityWithoutXBRLFactsError):
        _run(service.get_fundamentals_long("XOM"))
    assert not any("FUNDAMENTALS_LONG" in key for key in written)


def test_an_issuer_with_a_single_series_is_served_not_refused():
    """La gate porte sur « aucune série », pas sur « peu de séries ». Un
    émetteur qui ne tague qu'un poste reste servi, avec ses trous nommés."""
    facts = {
        "entityName": "Thin Co", "cik": 999,
        "facts": {"us-gaap": {"Assets": {"units": {"USD": [
            {"val": 50, "end": "2024-09-28", "filed": "2024-11-01", "form": "10-K"},
        ]}}}},
    }
    service = _service(_handler_for(999, "THIN", facts))
    out = _run(service.get_fundamentals_long("THIN"))
    assert out["coverage"]["concepts_with_data"] == 1


# ---------------------------------------------------------------------------
# 4. Les routes — le refus traverse toutes les familles qui lisent ce payload
# ---------------------------------------------------------------------------


class _RefusingEdgar:
    """Un EDGAR qui ne sait faire qu'une chose : refuser l'entité muette.

    C'est exactement ce que fait le vrai service après le parse, et c'est le
    seul comportement dont dépendent les cinq familles testées ici.
    """

    def __init__(self) -> None:
        self.cache = FakeCache()

    async def get_fundamentals_long(self, symbol: str) -> dict[str, Any]:
        raise EntityWithoutXBRLFactsError(
            symbol, "0002115436", "Exxon Mobil Corporation", USGAAP, ["10-Q"]
        )


class _NeverCalledFMP:
    async def get_income_statement(self, symbol: str, limit: int = 20):
        raise AssertionError(
            "le refus d'entité doit sortir AVANT tout repli : un historique "
            "FMP servi ici cacherait le défaut au lieu de le nommer"
        )


def _client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.main import entity_without_xbrl_facts_handler, out_of_coverage_handler
    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    # L'ordre de déclaration ne décide de rien : Starlette remonte la MRO de
    # l'exception et retient le handler le plus spécifique.
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.add_exception_handler(
        EntityWithoutXBRLFactsError, entity_without_xbrl_facts_handler
    )
    app.state.edgar = _RefusingEdgar()
    # FMP est le repli déclaré de `fundamentals_long` : s'il répondait, le
    # refus serait masqué par un historique court. Il ne doit jamais être
    # atteint, donc le faux lève si on l'appelle.
    app.state.fmp = _NeverCalledFMP()
    app.state.yfinance = None
    app.state.risk = None
    app.state.fred = None
    return TestClient(app)


@pytest.mark.parametrize(
    "path",
    [
        "fundamentals/long",
        "quality",
        "valuation-bands",
        "shareholder-returns",
        "dcf",
        "cost-of-capital",
    ],
)
def test_every_family_that_reads_the_payload_serves_the_named_refusal(path):
    """Les six familles lisent `get_fundamentals_long` : elles héritent de sa
    gate, donc du refus, sans une ligne de route en plus. C'est la propriété
    qui a fait choisir la sous-classe plutôt qu'une exception neuve."""
    with _client() as client:
        response = client.get(f"/api/v1/ticker/XOM/{path}")
        assert response.status_code == 404, response.text
        body = response.json()
        assert body["error"] == "entity_without_xbrl_facts"
        assert body["symbol"] == "XOM"
        assert "2115436" in body["detail"]


def test_the_refusal_body_is_flat_and_never_says_out_of_coverage():
    """Corps plat {error, detail, symbol}, comme `/peers` et la gate US — et
    surtout PAS l'étiquette qui affirmerait que la SEC ne couvre pas XOM."""
    with _client() as client:
        body = client.get("/api/v1/ticker/XOM/fundamentals/long").json()
        assert set(body) == {"error", "detail", "symbol"}
        assert body["error"] != "out_of_coverage"


def test_a_non_us_ticker_never_reaches_the_entity_refusal():
    """Le refus d'entité muette est un verdict sur des COMPANYFACTS.

    `AIXA.DE` n'a pas de CIK et ne va donc jamais les chercher : depuis le
    2026-09-18 elle est routée vers les états normalisés de Yahoo, et ce qui
    compte ici est qu'elle ne reçoive JAMAIS `entity_without_xbrl_facts` — une
    étiquette qui affirmerait qu'on a lu ses dépôts SEC et qu'ils sont vides.
    """
    with _client() as client:
        response = client.get("/api/v1/ticker/AIXA.DE/fundamentals/long")
        body = response.json()
        assert body.get("error") != "entity_without_xbrl_facts"


def test_the_forms_present_name_the_three_measured_causes():
    """Trois émetteurs, trois raisons différentes de ne rien servir, et seule
    la liste des formes les distingue :

    - `XOM` : 10-Q et POSASR — le ticker pointe sur la mauvaise entité ;
    - `CNI` : 7 028 faits, TOUS en 6-K — déposant MJDS dont l'annuel n'est pas
      sous ce CIK, et le 6-K est délibérément hors `ANNUAL_REPORT_FORMS` ;
    - un fonds fermé : N-CSRS.

    Un refus qui dirait la même phrase aux trois n'apprendrait rien.
    """
    assert xbrl_facts.forms_present(raw("XOM_mapped")) == ["10-Q"]
    assert xbrl_facts.forms_present(raw("XOM_filer"))[0] == "10-K"
    assert xbrl_facts.forms_present({"facts": {}}) == []
    assert xbrl_facts.forms_present(None) == []


def test_forms_present_ignores_taxonomies_we_do_not_extract():
    """`ffd` et `cef` ne sont pas des taxonomies comptables : les citer dans
    un refus enverrait chercher la cause du mauvais côté."""
    facts = {"facts": {
        "ffd": {"NetFeeAmt": {"units": {"USD": [{"form": "424B2", "val": 1}]}}},
        "us-gaap": {"Assets": {"units": {"USD": [{"form": "10-Q", "val": 1}]}}},
    }}
    assert xbrl_facts.forms_present(facts) == ["10-Q"]
