"""« Cher ou pas cher » (`/shareholder-returns`, `/valuation-bands`,
`/relative-valuation`) — hors réseau, fixtures réelles.

Trois sortes d'entrées, exactement comme `test_quality_scores.py` :

- des companyfacts RÉELS réduits — `tests/fixtures/quality/` (AAPL, CAT, JPM)
  et `tests/fixtures/xbrl/RIO.json` pour le cas NON-US, figés depuis le bulk
  SEC ;
- les clôtures et splits yfinance RÉELS autour des fins d'exercice
  (`tests/fixtures/quality/market.json`) ;
- des payloads minimaux écrits à la main, quand une garde de signe se lit
  mieux sur trois lignes que sur un dépôt entier.

Les valeurs de référence sont RECALCULÉES À LA MAIN, depuis les montants des
10-K / 20-F recopiés en clair — jamais relues dans le module testé.
`rel=1e-12` : ce sont des identités arithmétiques.
"""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.exceptions import OutOfCoverageError
from app.main import out_of_coverage_handler
from app.routes.ticker import router
from app.services import (
    peer_selection,
    quality,
    quality_scores,
    relative_valuation as rv,
    relative_value,
    sec_frames,
    xbrl_facts,
)


class StoreCache:
    """Cache en mémoire : `FakeCache` est un no-op, or ces tests vérifient
    précisément ce qui ENTRE dans le cache et ce qui n'y entre pas."""

    enabled = True

    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value

    @staticmethod
    def build_key(namespace: str, *parts: Any) -> str:
        chunks = [namespace]
        for p in parts:
            chunks.append(p.upper() if isinstance(p, str) else str(p))
        return ":".join(chunks)


ROOT = Path(__file__).parent / "fixtures"
REL = 1e-12

PATHS = {"AAPL": "quality/AAPL", "CAT": "quality/CAT", "JPM": "quality/JPM",
         "RIO": "xbrl/RIO"}


@lru_cache(maxsize=None)
def _fundamentals(path: str) -> dict[str, Any]:
    facts = json.loads((ROOT / f"{path}.json").read_text(encoding="utf-8"))
    return xbrl_facts.extract_fundamentals(facts)


@lru_cache(maxsize=None)
def _market_raw() -> dict[str, Any]:
    return json.loads((ROOT / "quality" / "market.json").read_text(encoding="utf-8"))


def market(symbol: str) -> dict[str, Any]:
    """Le bloc de marché tel que `relative_value._load_market` le construit."""
    raw = _market_raw()[symbol]
    return {
        "status": "loaded",
        "reason": None,
        "source": quality.PRICE_SOURCE,
        "price_series": quality.PRICE_SERIES,
        "quote_currency": raw["currency"],
        "closes": quality._closes(raw["history"]),
        "splits": quality._splits(raw["splits"]),
    }


def no_market(reason: str = rv.ADR_BASIS_UNKNOWN) -> dict[str, Any]:
    return {"status": "not_requested", "reason": reason,
            "source": quality.PRICE_SOURCE}


@lru_cache(maxsize=None)
def returns(symbol: str) -> dict[str, Any]:
    m = market(symbol) if symbol in ("AAPL", "CAT") else no_market()
    return rv.compute_shareholder_returns(_fundamentals(PATHS[symbol]), m)


@lru_cache(maxsize=None)
def bands(symbol: str) -> dict[str, Any]:
    m = market(symbol) if symbol in ("AAPL", "CAT") else no_market()
    return rv.compute_valuation_bands(_fundamentals(PATHS[symbol]), m)


def year_of(payload: dict[str, Any], fy: int) -> dict[str, Any]:
    return next(r for r in payload["years"] if r["year"] == fy)


def run(coro):
    return asyncio.run(coro)


def series(*points: tuple[int, float], form: str = "10-K",
           filed: str = "2026-01-01") -> list[dict[str, Any]]:
    return [
        {"year": y, "value": v, "end": f"{y}-12-31", "filed": filed,
         "form": form, "tag_used": "T", "taxonomy": "us-gaap"}
        for y, v in points
    ]


def payload(currency: str = "USD", **concepts: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "currency": currency,
        "concepts": {name: {"unit": currency, "period_type": "duration",
                            "series": rows}
                     for name, rows in concepts.items()},
    }


# ---------------------------------------------------------------------------
# Les montants recopiés des dépôts, en unités natives
# ---------------------------------------------------------------------------

# Apple, 10-K FY2025 déposé le 2025-10-31 (exercice clos le 2025-09-27) et
# 10-K FY2024 (clos le 2024-09-28). Montants en dollars.
AAPL = {
    2025: dict(div=15_421_000_000, buyback=90_711_000_000, ni=112_010_000_000,
               cfo=111_482_000_000, capex=12_715_000_000, eq=73_733_000_000,
               ebit=133_050_000_000, dep=11_698_000_000,
               shares_end=14_773_260_000, shares_diluted=15_004_697_000,
               close=255.4600067138672, close_date="2025-09-26"),
    2024: dict(div=15_234_000_000, buyback=94_949_000_000, ni=93_736_000_000,
               cfo=118_254_000_000, capex=9_447_000_000,
               shares_end=15_116_786_000, shares_diluted=15_408_095_000,
               close=227.7899932861328),
}

# Caterpillar, 10-K FY2025 déposé le 2026-02-13, exercice clos le 2025-12-31.
CAT = {
    2025: dict(div=2_749_000_000, buyback=5_190_000_000, ni=8_882_000_000,
               cfo=12_628_000_000, capex=3_710_000_000,
               shares_end=465_300_000, shares_diluted=472_300_000,
               close=572.8699951171875, close_date="2025-12-31"),
}

# Rio Tinto, 20-F FY2025 (IFRS, devise de présentation USD). Déposant privé
# étranger : ses actions XBRL sont des actions ORDINAIRES, son cours est celui
# d'un ADR — aucun multiple ne lui est servi, par construction.
RIO = {
    2025: dict(div=6_410_000_000, ni=9_966_000_000, cfo=13_566_000_000,
               capex=9_069_000_000, shares_diluted=1_638_000_000),
    2024: dict(div=7_553_000_000, ni=11_552_000_000, shares_diluted=1_633_400_000),
}


# ---------------------------------------------------------------------------
# Bloc 1 — rendement pour l'actionnaire, recalculé à la main
# ---------------------------------------------------------------------------


def test_aapl_2025_shareholder_yield_by_hand():
    """(dividendes + rachats nets) / capitalisation, tout recalculé ici.

    Apple ne tague aucun produit d'émission sur cet exercice : le rachat NET
    est donc le rachat BRUT, et `basis` doit le dire plutôt que de laisser
    croire qu'Apple n'a rien émis.
    """
    a = AAPL[2025]
    row = year_of(returns("AAPL"), 2025)

    assert row["dividends_paid"] == a["div"]
    assert row["share_repurchases_gross"] == a["buyback"]
    assert row["share_issuance_proceeds"] is None
    assert row["net_buybacks"] == {"value": a["buyback"], "basis": rv.GROSS_ONLY}
    assert row["cash_returned_to_shareholders"] == a["div"] + a["buyback"]

    # Capitalisation : clôture du 2025-09-26 × actions à la clôture. Aucun
    # split après le dépôt du 2025-10-31, donc facteur 1.
    cap = a["close"] * a["shares_end"]
    mv = row["market_value_of_equity"]
    assert mv["value"] == pytest.approx(cap, rel=REL)
    assert mv["price_date"] == a["close_date"]
    assert mv["split_factor_since_filing"] == 1.0
    assert mv["shares_basis"] == rv.SHARES_END

    assert row["shareholder_yield"]["status"] == quality_scores.COMPUTED
    assert row["shareholder_yield"]["value"] == pytest.approx(
        (a["div"] + a["buyback"]) / cap, rel=REL
    )
    assert row["dividend_yield"]["value"] == pytest.approx(a["div"] / cap, rel=REL)
    assert row["buyback_yield"]["value"] == pytest.approx(a["buyback"] / cap, rel=REL)


def test_aapl_2025_payout_and_dividend_coverage_by_hand():
    a = AAPL[2025]
    row = year_of(returns("AAPL"), 2025)

    assert row["payout_ratio"]["value"] == pytest.approx(a["div"] / a["ni"], rel=REL)
    fcf = a["cfo"] - a["capex"]
    assert row["fcf_dividend_coverage"]["free_cash_flow"] == pytest.approx(fcf, rel=REL)
    assert row["fcf_dividend_coverage"]["value"] == pytest.approx(
        fcf / a["div"], rel=REL
    )


def test_aapl_share_count_change_is_the_diluted_weighted_average():
    """La dilution se lit sur la moyenne pondérée diluée, pas sur la clôture.

    Les deux nombres existent chez Apple et ne disent pas la même chose :
    15 004 697 milliers de moyenne diluée FY2025 contre 14 773 260 milliers
    d'actions à la clôture. C'est le premier qui dilue le BPA.
    """
    a, b = AAPL[2025], AAPL[2024]
    payload_ = returns("AAPL")
    assert payload_["shares_concept"] == rv.SHARES_DILUTED
    assert payload_["shares_concept_reason"] is None

    shares = year_of(payload_, 2025)["shares"]
    assert shares["value"] == a["shares_diluted"]
    assert shares["previous"] == b["shares_diluted"]
    expected = 100 * (a["shares_diluted"] - b["shares_diluted"]) / b["shares_diluted"]
    assert shares["change_pct"] == pytest.approx(expected, rel=REL)
    assert expected < 0
    assert shares["direction"] == "accretion"


def test_cat_2025_shareholder_yield_by_hand():
    c = CAT[2025]
    row = year_of(returns("CAT"), 2025)
    cap = c["close"] * c["shares_end"]

    assert row["market_value_of_equity"]["value"] == pytest.approx(cap, rel=REL)
    assert row["shareholder_yield"]["value"] == pytest.approx(
        (c["div"] + c["buyback"]) / cap, rel=REL
    )
    assert row["payout_ratio"]["value"] == pytest.approx(c["div"] / c["ni"], rel=REL)
    assert row["fcf_dividend_coverage"]["value"] == pytest.approx(
        (c["cfo"] - c["capex"]) / c["div"], rel=REL
    )


def test_net_buybacks_deduct_issuance_proceeds_when_tagged():
    """Rachats − émissions quand le produit d'émission est tagué, et `basis` le dit.

    Payload minimal : la règle se lit sur deux lignes, et aucune des trois
    fixtures réelles ne tague le produit d'émission sur son dernier exercice —
    ce qui est en soi la mesure (19 émetteurs sur 50 le taguent).
    """
    data = payload(
        dividends_paid=series((2025, 100.0)),
        share_repurchases=series((2025, 60.0)),
        share_issuance_proceeds=series((2025, 25.0)),
    )
    row = year_of(rv.compute_shareholder_returns(data, no_market()), 2025)
    assert row["net_buybacks"] == {"value": 35.0, "basis": rv.NET_OF_ISSUANCE}
    assert row["cash_returned_to_shareholders"] == 135.0


def test_an_untagged_issuance_is_not_a_zero_issuance():
    """Sans tag, on sert le rachat BRUT et on le dit — jamais un net supposé."""
    data = payload(
        dividends_paid=series((2025, 100.0)),
        share_repurchases=series((2025, 60.0)),
    )
    row = year_of(rv.compute_shareholder_returns(data, no_market()), 2025)
    assert row["share_issuance_proceeds"] is None
    assert row["net_buybacks"] == {"value": 60.0, "basis": rv.GROSS_ONLY}


# ---------------------------------------------------------------------------
# Jamais un ratio sur base négative
# ---------------------------------------------------------------------------


def test_payout_ratio_is_undefined_on_a_loss():
    """Un taux de distribution sur une perte n'est pas négatif, il n'existe pas."""
    data = payload(
        dividends_paid=series((2025, 100.0)),
        net_income=series((2025, -40.0)),
    )
    block = year_of(rv.compute_shareholder_returns(data, no_market()), 2025)["payout_ratio"]
    assert block["value"] is None
    assert block["status"] == quality_scores.UNDEFINED
    assert block["reason"] == "non_positive_net_income"


def test_dividend_coverage_is_undefined_without_a_dividend():
    """Zéro dividende n'est pas une couverture infinie — la BASE est le dividende."""
    data = payload(
        dividends_paid=series((2025, 0.0)),
        operating_cash_flow=series((2025, 500.0)),
        capex=series((2025, 100.0)),
    )
    block = year_of(
        rv.compute_shareholder_returns(data, no_market()), 2025
    )["fcf_dividend_coverage"]
    assert block["value"] is None
    assert block["status"] == quality_scores.UNDEFINED
    assert block["reason"] == "no_dividend_paid"
    # Le flux libre RESTE servi : il est connu, seul le quotient ne l'est pas.
    assert block["free_cash_flow"] == 400.0


def test_a_negative_free_cash_flow_is_a_value_not_a_refusal():
    """Une couverture de −0,3× est une information ; c'est le dénominateur qui garde."""
    data = payload(
        dividends_paid=series((2025, 100.0)),
        operating_cash_flow=series((2025, 50.0)),
        capex=series((2025, 80.0)),
    )
    block = year_of(
        rv.compute_shareholder_returns(data, no_market()), 2025
    )["fcf_dividend_coverage"]
    assert block["status"] == quality_scores.COMPUTED
    assert block["value"] == pytest.approx(-0.3, rel=REL)


@pytest.mark.parametrize(
    "tagged, payout_missing, coverage_missing",
    [
        # `TTAN` (D168) : ni dividende ni rachat.
        (("net_income", "operating_cash_flow", "capex"),
         ["dividends_paid[2025]"], ["dividends_paid[2025]"]),
        (("dividends_paid",),
         ["net_income[2025]"], ["operating_cash_flow[2025]", "capex[2025]"]),
    ],
)
def test_a_ratio_names_only_the_inputs_it_reads(tagged, payout_missing, coverage_missing):
    """Les rachats n'entrent dans aucun des deux ratios, ni le résultat dans la couverture."""
    data = payload(**{name: series((2025, 100.0)) for name in tagged})
    row = year_of(rv.compute_shareholder_returns(data, no_market()), 2025)
    assert row["payout_ratio"]["missing_inputs"] == payout_missing
    assert row["fcf_dividend_coverage"]["missing_inputs"] == coverage_missing


@pytest.mark.parametrize(
    "concept, value, name, reason",
    [
        ("net_income", -10.0, "pe", "non_positive_earnings"),
        ("stockholders_equity", -10.0, "pb", "non_positive_equity"),
    ],
)
def test_no_multiple_on_a_negative_base(concept, value, name, reason):
    """Un P/E de −4 n'est pas « bon marché » : `null`, `undefined`, raison nommée."""
    concepts = {
        "net_income": series((2025, 10.0)),
        "stockholders_equity": series((2025, 10.0)),
        "shares_outstanding_end": series((2025, 100.0)),
    }
    concepts[concept] = series((2025, value))
    data = payload(**concepts)
    m = {"status": "loaded", "reason": None, "source": "yfinance",
         "price_series": "close_split_adjusted_only", "quote_currency": "USD",
         "closes": [("2025-12-31", 5.0)], "splits": []}
    block = rv.compute_valuation_bands(data, m)["history"][0]["multiples"][name]
    assert block["value"] is None
    assert block["status"] == quality_scores.UNDEFINED
    assert block["reason"] == reason


def test_a_missing_market_value_never_reads_as_a_negative_base():
    """Le défaut le plus dangereux du bloc, et il est verrouillé ici.

    Sans capitalisation, tous les multiples sont nuls. Si la raison servie
    était celle de la base (« résultat non positif »), un agent lirait
    « JPMorgan perd de l'argent » alors que la seule chose manquante est un
    cours. Les deux refus doivent rester distincts.
    """
    data = payload(
        net_income=series((2025, 500.0)),
        stockholders_equity=series((2025, 900.0)),
    )
    served = rv.compute_valuation_bands(data, no_market(rv.CURRENCY_MISMATCH))
    for name, block in served["history"][0]["multiples"].items():
        assert block["value"] is None, name
        assert block["reason"] == rv.CURRENCY_MISMATCH, name
        assert "non_positive" not in str(block["reason"]), name


# ---------------------------------------------------------------------------
# Le nombre d'actions de la capitalisation
# ---------------------------------------------------------------------------


def test_the_market_value_share_basis_falls_back_only_when_it_must():
    """Trois cas, trois bases, et la base est toujours SERVIE."""
    full = payload(
        shares_outstanding_end=series(*[(y, 100.0) for y in range(2016, 2026)]),
        shares_outstanding_diluted=series(*[(y, 101.0) for y in range(2016, 2026)]),
    )
    assert rv.share_count_concept(quality_scores._Series(full)) == (rv.SHARES_END, None)

    none_at_all = payload(
        shares_outstanding_diluted=series(*[(y, 101.0) for y in range(2016, 2026)]),
    )
    assert rv.share_count_concept(quality_scores._Series(none_at_all)) == (
        rv.SHARES_DILUTED, "no_period_end_share_count",
    )

    # Le cas Walmart : 4 exercices de nombre de clôture contre 19 de moyenne
    # diluée. Une bande de 4 points n'a pas de quartile lisible.
    too_short = payload(
        shares_outstanding_end=series(*[(y, 100.0) for y in range(2022, 2026)]),
        shares_outstanding_diluted=series(*[(y, 101.0) for y in range(2007, 2026)]),
    )
    assert rv.share_count_concept(quality_scores._Series(too_short)) == (
        rv.SHARES_DILUTED,
        "period_end_share_count_covers_fewer_than_half_the_years",
    )


def test_the_capitalisation_matches_quality_bit_for_bit():
    """Une seule capitalisation dans le dépôt, vérifiée par ÉGALITÉ.

    `capitalisation` généralise `quality_scores.market_value_of_equity` sur le
    concept d'actions et sur la date du cours. Sur le cas commun — nombre
    d'actions à la clôture, cours de fin d'exercice — les deux doivent rendre
    exactement le même flottant, sinon `/quality` et `/valuation-bands`
    serviraient deux capitalisations différentes pour la même société le même
    jour, et aucun test de valeur ne l'attraperait.
    """
    fundamentals = _fundamentals(PATHS["AAPL"])
    series_ = quality_scores._Series(fundamentals)
    m = rv.normalise_market(market("AAPL"))
    for year in (2025, 2024, 2023):
        period_end = rv._period_end(series_, year)
        mine, _ = rv.capitalisation(
            series_, year, rv.SHARES_END, m, "USD",
            at="fiscal_year_end", period_end=period_end,
        )
        theirs, _ = quality_scores.market_value_of_equity(
            series_, year, period_end, m, "USD"
        )
        assert repr(mine["value"]) == repr(theirs["value"]), year
        assert mine["price_date"] == theirs["price_date"]
        assert mine["split_factor_since_filing"] == theirs["split_factor_since_filing"]


# ---------------------------------------------------------------------------
# Bloc 2 — bandes, quantiles, percentile
# ---------------------------------------------------------------------------


def test_aapl_2025_multiples_by_hand():
    a = AAPL[2025]
    cap = a["close"] * a["shares_end"]
    multiples = next(
        h for h in bands("AAPL")["history"] if h["year"] == 2025
    )["multiples"]

    assert multiples["pe"]["value"] == pytest.approx(cap / a["ni"], rel=REL)
    assert multiples["pfcf"]["value"] == pytest.approx(
        cap / (a["cfo"] - a["capex"]), rel=REL
    )
    assert multiples["pb"]["value"] == pytest.approx(cap / a["eq"], rel=REL)

    ebitda = a["ebit"] + a["dep"]
    assert multiples["ev_ebitda"]["ebitda"] == pytest.approx(ebitda, rel=REL)
    ev = multiples["ev_ebitda"]["enterprise_value"]
    assert multiples["ev_ebitda"]["value"] == pytest.approx(ev / ebitda, rel=REL)


def test_the_quantile_interpolates_like_numpy_percentile():
    """Quartiles par interpolation linéaire sur `n−1`, pas la méthode de `statistics`.

    Sur dix à vingt points — exactement notre cas — les deux définitions ne
    donnent pas le même Q1, et un quartile servi doit être reproductible.
    """
    values = [1.0, 2.0, 3.0, 4.0]
    assert rv._quantile(values, 0.0) == 1.0
    assert rv._quantile(values, 0.25) == pytest.approx(1.75, rel=REL)
    assert rv._quantile(values, 0.5) == pytest.approx(2.5, rel=REL)
    assert rv._quantile(values, 0.75) == pytest.approx(3.25, rel=REL)
    assert rv._quantile(values, 1.0) == 4.0
    assert rv._quantile([], 0.5) is None
    assert rv._quantile([7.0], 0.25) == 7.0


def test_the_percentile_is_the_share_of_values_at_or_below():
    """Définition SERVIE, parce qu'il en existe plusieurs."""
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert rv.percentile_of(values, 5.0) == 100.0
    assert rv.percentile_of(values, 3.0) == 60.0
    assert rv.percentile_of(values, 0.5) == 0.0
    assert rv.percentile_of(values, 6.0) == 100.0
    assert rv.percentile_of(values, None) is None
    assert rv.percentile_of([], 3.0) is None


def test_the_aapl_band_quartiles_are_those_of_its_own_history():
    """La distribution est faite des clôtures d'EXERCICE ; le courant n'y entre pas."""
    band = bands("AAPL")["bands"]["pe"]
    history = sorted(
        h["multiples"]["pe"]["value"]
        for h in bands("AAPL")["history"]
        if h["multiples"]["pe"]["value"] is not None
    )
    assert band["distribution"]["n"] == len(history) == 18
    assert band["distribution"]["long_history"] is True
    assert band["distribution"]["min"] == history[0]
    assert band["distribution"]["max"] == history[-1]
    assert band["distribution"]["median"] == pytest.approx(
        rv._quantile(history, 0.5), rel=REL
    )
    assert band["distribution"]["current_percentile"] == rv.percentile_of(
        history, band["current"]
    )


def test_the_current_multiple_uses_the_latest_close_not_the_fiscal_year_end():
    """« Cher AUJOURD'HUI » se lit à la dernière clôture, pas à la fin d'exercice.

    **Ce test a survécu à l'ajout d'une BORDURE, et ça se dit.** Depuis le lot
    `fix/current-multiple-partial-candle`, le prix courant est borné à la
    dernière séance CLOSE (`relative_valuation.price_cutoff`). Son intention
    tient — la dernière clôture reste la dernière clôture, et ce qu'il
    interdit c'est de retomber sur la fin d'exercice — mais sa dernière ligne
    de fixture ne tombe PAS, parce qu'elle est datée de plus d'un an avant la
    borne du jour.

    La ligne ajoutée ci-dessous rend ce fait EXPLICITE : sans elle, le test
    affirmerait « la dernière ligne de la série » là où le code sert « la
    dernière clôture éligible », et ne mesurerait plus son intention — le
    symétrique de la leçon de `tests/test_portfolio_dca.py:490`. La garde
    elle-même vit dans `tests/test_current_multiple_close.py`.
    """
    served = bands("AAPL")
    current = served["current"]["market_value_of_equity"]
    last_close = quality._closes(_market_raw()["AAPL"]["history"])[-1]
    # La dernière ligne de la fixture est éligible : elle précède la borne.
    assert date.fromisoformat(str(last_close[0])[:10]) <= rv.price_cutoff()
    assert current["price_close_split_adjusted"] == pytest.approx(
        last_close[1], rel=REL
    )
    assert served["as_of"] == current["price_date"]


def test_years_cuts_the_history_but_never_the_distribution():
    """Un « percentile sur 10 ans » qui change avec un paramètre d'affichage
    serait le pire des deux mondes."""
    full = bands("AAPL")
    cut = relative_value._cut(full, 5, "history")
    assert len(cut["history"]) == 5
    assert cut["coverage"]["years_served"] == 5
    assert cut["bands"] == full["bands"]


# ---------------------------------------------------------------------------
# Le cas NON-US : RIO, déposant 20-F en IFRS
# ---------------------------------------------------------------------------


def test_rio_gets_no_multiple_and_the_reason_is_the_adr_ratio():
    """RIO publie ET cote en USD : la concordance de devise ne suffit PAS.

    Ses actions XBRL sont des actions ordinaires, son cours new-yorkais est
    celui d'un ADR, et le ratio n'est pas dans les companyfacts. Même refus que
    l'Altman Z d'origine.
    """
    served = bands("RIO")
    assert served["currency"] == "USD"
    assert served["price_basis"]["annual_report_form"] == "20-F"
    assert served["price_basis"]["usable"] is False
    assert served["price_basis"]["reason"] == rv.ADR_BASIS_UNKNOWN
    assert served["status"] == quality_scores.UNDEFINED
    for name, band in served["bands"].items():
        assert band["current"] is None, name
        assert band["distribution"]["n"] == 0, name


def test_rio_2025_payout_and_coverage_are_served_anyway():
    """Les ratios SANS PRIX vivent : ce sont des chiffres publiés, rien d'autre.

    C'est tout l'intérêt de séparer les gardes — un refus de capitalisation ne
    doit pas emporter le taux de distribution d'un émetteur qui en a un.
    """
    r = RIO[2025]
    row = year_of(returns("RIO"), 2025)
    assert row["dividends_paid"] == r["div"]
    assert row["payout_ratio"]["status"] == quality_scores.COMPUTED
    assert row["payout_ratio"]["value"] == pytest.approx(r["div"] / r["ni"], rel=REL)
    assert row["fcf_dividend_coverage"]["value"] == pytest.approx(
        (r["cfo"] - r["capex"]) / r["div"], rel=REL
    )
    assert row["shareholder_yield"]["value"] is None


def test_rio_dilution_is_served_and_is_a_dilution():
    """Rio : les deux nombres sont servis, la VARIATION est refusée — D260.

    Elle l'était servie jusqu'au 2026-12-25, et c'était une comparaison NON
    VÉRIFIÉE : `_load_market` court-circuite le chargement pour un déposant non
    domestique (pas de ratio d'ADR, donc pas de capitalisation), donc le bloc de
    marché n'a AUCUN plan de divisions — et les deux nombres d'actions viennent
    de deux dépôts différents.

    Le refus est la position que le dépôt tient déjà sur la même question :
    `quality_scores.c_shares` refuse tout déposant 20-F sous
    `foreign_private_issuer_share_basis_unknown`. Coût mesuré et assumé : les
    déposants 20-F/40-F (20 sur les 50 du panel de référence) perdent ce
    chiffre. Le vrai correctif — charger le plan de divisions indépendamment de
    la base de prix, dont il ne dépend pas — est inscrit en dette.
    """
    now, before = RIO[2025]["shares_diluted"], RIO[2024]["shares_diluted"]
    shares = year_of(returns("RIO"), 2025)["shares"]
    assert shares["concept"] == rv.SHARES_DILUTED
    assert shares["value"] == now
    assert shares["previous"] == before
    assert shares["change_pct"] is None
    assert shares["direction"] is None
    assert shares["change_unavailable_reason"] == "split_plan_unavailable"
    # Et le nombre déposé reste lisible : on ne cache pas la donnée, on refuse
    # seulement la division qu'on ne peut pas remettre dans une base commune.
    assert shares["previous_adjusted"] is None


def test_rio_falls_back_to_the_diluted_share_basis_and_says_so():
    served = returns("RIO")
    assert served["market_value_share_basis"] == rv.SHARES_DILUTED
    assert served["market_value_share_basis_reason"] == "no_period_end_share_count"


def test_a_currency_mismatch_is_refused_and_both_currencies_are_served():
    """ASML publie en EUR et cote en USD : aucun multiple, et les deux devises servies."""
    data = payload(
        currency="EUR",
        net_income=series((2025, 100.0)),
        shares_outstanding_end=series((2025, 10.0)),
    )
    m = {"status": "loaded", "reason": None, "source": "yfinance",
         "price_series": "close_split_adjusted_only", "quote_currency": "USD",
         "closes": [("2025-12-31", 5.0)], "splits": []}
    basis = rv.price_basis(data, m)
    assert basis["usable"] is False
    assert basis["reason"] == rv.CURRENCY_MISMATCH
    assert basis["presentation_currency"] == "EUR"
    assert basis["quote_currency"] == "USD"


# ---------------------------------------------------------------------------
# Le type de déposant
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("symbol, form", [("AAPL", "10-K"), ("CAT", "10-K"),
                                          ("JPM", "10-K"), ("RIO", "20-F")])
def test_the_filer_form_is_read_on_all_concepts_not_just_one(symbol, form):
    """La forme se lit sur l'exercice le plus récent, TOUS concepts confondus.

    La lire sur le seul `shares_outstanding_end` — ce que fait `/quality`,
    correctement pour son usage — classerait 20-F dix émetteurs domestiques
    qui ne taguent pas ce concept.
    """
    assert rv.filer_form(_fundamentals(PATHS[symbol])) == form
    assert rv.is_domestic_filer(_fundamentals(PATHS[symbol])) is (form == "10-K")


def test_jpm_keeps_its_market_data_although_its_balance_sheet_is_unclassified():
    """`/quality` saute le chargement des prix d'une banque ; ici c'est faux.

    JPMorgan n'a ni Altman ni Piotroski, mais il a un P/E et un P/B
    parfaitement définis. Le court-circuit de `quality.load_market` sur le
    bilan non classé ne doit donc PAS être hérité — seul celui du déposant
    étranger l'est.
    """
    fundamentals = _fundamentals(PATHS["JPM"])
    assert quality.load_market
    assert rv.is_domestic_filer(fundamentals) is True
    quality_block = run(quality.load_market("JPM", fundamentals, None))
    assert quality_block["status"] == "not_requested"
    assert quality_block["reason"] == "unclassified_balance_sheet"

    ours = run(relative_value._load_market("JPM", fundamentals, None))
    assert ours["status"] == "unavailable"
    assert ours["reason"] == "price_source_not_configured"


# ---------------------------------------------------------------------------
# Bloc 3 — pairs et secteur
# ---------------------------------------------------------------------------


def test_the_peer_median_needs_three_comparable_peers():
    """Une « médiane » de deux points est une moyenne déguisée."""
    target = {"pe": 30.0, "pfcf": 30.0, "pb": 30.0, "ev_ebitda": 30.0}
    peers = {
        "A": {"pe": 10.0, "pfcf": 10.0, "pb": None, "ev_ebitda": None},
        "B": {"pe": 20.0, "pfcf": 20.0, "pb": 5.0, "ev_ebitda": None},
        "C": {"pe": 30.0, "pfcf": None, "pb": 15.0, "ev_ebitda": None},
    }
    out = rv.peer_comparison(target, peers)
    assert out["pe"]["peer_median"] == pytest.approx(20.0, rel=REL)
    assert out["pe"]["peers_used"] == ["A", "B", "C"]
    assert out["pe"]["premium_pct"] == pytest.approx(50.0, rel=REL)
    for name in ("pfcf", "pb", "ev_ebitda"):
        assert out[name]["peer_median"] is None, name
        assert out[name]["reason"] == "fewer_than_three_comparable_peers", name


def _aapl_with(**latest: float | None) -> dict[str, Any]:
    """AAPL, dont le DERNIER exercice de certains concepts est récrit ou retiré."""
    fundamentals = copy.deepcopy(_fundamentals(PATHS["AAPL"]))
    year = max(p["year"] for p in fundamentals["concepts"]["net_income"]["series"])
    for concept, value in latest.items():
        block = fundamentals["concepts"][concept]
        if value is None:
            block["series"] = [p for p in block["series"] if p["year"] != year]
        else:
            for point in block["series"]:
                if point["year"] == year:
                    point["value"] = value
    return fundamentals


def test_an_empty_target_multiple_says_why():
    """`TTAN` servait `pe.target: null` avec `reason: null` (MCP, 2026-12-05).

    La raison était calculée puis jetée par `current_multiples`. Elle se sert à
    côté de la valeur : base négative nommée, base absente dite absente.
    """
    blocks = rv.current_multiple_blocks(
        _aapl_with(net_income=-1.0, long_term_debt=None), market("AAPL")
    )
    assert blocks["pe"] == {"value": None, "reason": "non_positive_earnings"}
    assert blocks["ev_ebitda"] == {"value": None, "reason": "missing_inputs"}
    assert blocks["pb"]["value"] is not None
    assert blocks["pb"]["reason"] is None


def test_an_unusable_price_basis_is_the_reason_of_all_four_multiples():
    blocks = rv.current_multiple_blocks(_fundamentals(PATHS["RIO"]), no_market())
    assert blocks == {
        name: {"value": None, "reason": rv.ADR_BASIS_UNKNOWN}
        for name in rv.MULTIPLE_DEFINITIONS
    }


def test_the_comparison_serves_the_target_reason_beside_the_peer_reason():
    """Deux questions distinctes : pourquoi la cible, pourquoi les pairs."""
    target = {"pe": None, "pfcf": 30.0, "pb": None, "ev_ebitda": None}
    peers = {s: {"pe": 10.0, "pfcf": 10.0, "pb": 10.0, "ev_ebitda": None}
             for s in "ABC"}
    out = rv.peer_comparison(target, peers, {
        "pe": "non_positive_earnings", "ev_ebitda": "non_positive_ebitda",
    })
    assert out["pe"]["target_reason"] == "non_positive_earnings"
    assert out["pe"]["reason"] is None
    assert out["ev_ebitda"]["target_reason"] == "non_positive_ebitda"
    assert out["ev_ebitda"]["reason"] == "fewer_than_three_comparable_peers"
    assert out["pfcf"]["target_reason"] is None
    # Aucune raison fournie : on ne l'invente pas.
    assert out["pb"]["target_reason"] is None


@pytest.mark.parametrize(("loaded", "expected"), [
    (True, "non_positive_earnings"),
    (False, "issuer_data_unavailable"),
])
def test_the_peer_block_carries_the_reason_of_the_target(monkeypatch, loaded, expected):
    async def fake(symbol, edgar, yfsvc):
        if not loaded:
            raise RuntimeError("SEC muette")
        return _aapl_with(net_income=-1.0), market("AAPL")

    monkeypatch.setattr(relative_value, "_load_inputs", fake)
    block = run(relative_value.load_peer_block("AAPL", [], _FrameEdgar({}), None))
    assert block["multiples"]["pe"]["target"] is None
    assert block["multiples"]["pe"]["target_reason"] == expected


def test_the_peer_cache_was_bumped_for_the_target_reason():
    """Une entrée chaude `v3` n'a pas de `target_reason` : 24 h de silence."""
    assert int(relative_value.PEERS_CACHE_VERSION[1:]) >= 4


def test_the_sector_percentile_needs_twenty_issuers():
    values = [float(i) for i in range(25)]
    out = rv.sector_comparison(
        {"payout_ratio": 5.0, "fcf_dividend_coverage": 1.0, "shares_change_pct": 0.0},
        {"payout_ratio": {"values": values},
         "fcf_dividend_coverage": {"values": [1.0, 2.0, 3.0]},
         "shares_change_pct": {"values": []}},
    )
    assert out["payout_ratio"]["n"] == 25
    assert out["payout_ratio"]["percentile"] == 24.0
    assert out["fcf_dividend_coverage"]["percentile"] is None
    assert out["fcf_dividend_coverage"]["reason"] == "fewer_than_twenty_sector_issuers"
    assert out["shares_change_pct"]["percentile"] is None


def test_the_sector_quartiles_need_twenty_issuers_too():
    """Une « médiane du secteur » d'une seule société n'en est pas une.

    `TTAN` servait `n: 1` et ses trois quartiles à 0 (MCP, 2026-11-28) : le
    percentile était refusé, la médiane non. Même seuil que l'écran secteurs
    (`/discovery/sectors/fundamentals`), qui les refusait déjà.
    """
    out = rv.sector_comparison(
        {"payout_ratio": 5.0, "fcf_dividend_coverage": 1.0, "shares_change_pct": 0.0},
        {"payout_ratio": {"values": [float(i) for i in range(20)]},
         "fcf_dividend_coverage": {"values": [1.0, 2.0, 3.0]},
         "shares_change_pct": {"values": [0.0]}},
    )
    assert out["payout_ratio"]["median"] is not None
    for name in ("fcf_dividend_coverage", "shares_change_pct"):
        assert out[name]["n"] in (3, 1), name
        assert out[name]["q1"] is None, name
        assert out[name]["median"] is None, name
        assert out[name]["q3"] is None, name


def test_the_sector_block_names_the_company_cause_when_the_sector_is_large_enough():
    """`ADBE` sortait « — » à côté d'une médiane sur 105 sociétés, sans un mot (D167).

    Le poste non lu rend `missing_inputs`, jamais « pas de dividende » ; la perte
    garde sa raison ; sous vingt sociétés, c'est le secteur qui parle.
    """
    values = [float(i) for i in range(25)]
    out = rv.sector_comparison(
        {"payout_ratio": None, "fcf_dividend_coverage": None, "shares_change_pct": 1.0},
        {"payout_ratio": {"values": values},
         "fcf_dividend_coverage": {"values": [1.0]},
         "shares_change_pct": {"values": values}},
        {"payout_ratio": "non_positive_net_income",
         "fcf_dividend_coverage": "missing_inputs",
         "shares_change_pct": "missing_inputs"},
    )
    assert out["payout_ratio"]["reason"] == "non_positive_net_income"
    assert out["fcf_dividend_coverage"]["reason"] == "fewer_than_twenty_sector_issuers"
    assert out["shares_change_pct"]["reason"] is None


class _FrameEdgar:
    """Un EDGAR minimal qui rend des cadres `frames` figés et compte ses appels."""

    def __init__(self, frames: dict[str, Any]) -> None:
        self.cache = StoreCache()
        self.frames = frames
        self.urls: list[str] = []
        self.ticker_to_cik = {"AAA": "0000000001", "BBB": "0000000002"}
        self.skip_cache_seen: list[bool] = []

    async def _get(self, url, namespace, cache_id, ttl_key, params=None,
                   skip_cache=False):
        self.urls.append(url)
        self.skip_cache_seen.append(skip_cache)
        for tag, payload_ in self.frames.items():
            if f"/{tag}/" in url:
                return payload_
        raise Exception("HTTP 404")


def _frame(*rows: tuple[int, float]) -> dict[str, Any]:
    return {"data": [{"cik": cik, "val": val} for cik, val in rows]}


def test_the_frame_chain_is_coalesced_by_semantic_priority():
    """Le premier tag de la chaîne gagne, quel que soit l'ordre d'arrivée.

    Sans cette coalescence, `PaymentsOfDividends` seul ne couvrait que 944
    sociétés sur CY2024 : le percentile sectoriel aurait été calculé sur un
    dixième du secteur sans que rien ne le dise.
    """
    edgar = _FrameEdgar({
        "PaymentsOfDividends": _frame((1, 10.0)),
        "PaymentsOfDividendsCommonStock": _frame((1, 999.0), (2, 20.0)),
    })
    merged, calls = run(
        relative_value._coalesced_frame(edgar, "dividends_paid", "USD", "CY2025")
    )
    assert merged == {1: 10.0, 2: 20.0}
    assert calls == len(xbrl_facts.CONCEPTS["dividends_paid"].usgaap) == 3


def test_a_raw_frame_never_enters_the_cache():
    """Un Mo par cadre, six par exercice : c'est le RÉSULTAT RÉDUIT qu'on cache."""
    edgar = _FrameEdgar({"PaymentsOfDividends": _frame((1, 10.0))})
    run(sec_frames.fetch_frame(edgar, "PaymentsOfDividends", "USD", "CY2025"))
    assert edgar.skip_cache_seen == [True]
    assert edgar.cache.store == {}


def test_a_missing_frame_is_data_not_a_failure():
    """`ifrs-full` rend 404 sur tous les cadres : c'est un fait, pas une panne."""
    edgar = _FrameEdgar({})
    assert run(sec_frames.fetch_frame(edgar, "Assets", "USD", "CY2025",
                                      taxonomy="ifrs-full")) == {}


def test_the_frame_period_distinguishes_duration_from_instant():
    """`CY2025` pour un flux, `CY2025Q4I` pour un bilan — la SEC rend 404 sinon."""
    assert sec_frames.annual_period(2025) == "CY2025"
    assert sec_frames.instant_period(2025) == "CY2025Q4I"


def test_the_sector_block_refuses_ifrs_full_by_name():
    """Aucun cadre `ifrs-full` n'existe : le refus est nommé, pas un `n` de zéro."""
    edgar = _FrameEdgar({})
    fundamentals = _fundamentals(PATHS["RIO"])
    core = {
        "entity_name": "RIO", "cik": "1", "taxonomy": "ifrs-full",
        "computed_at": "2026-09-18",
        "shareholder_returns": returns("RIO"),
        "valuation_bands": bands("RIO"),
    }
    edgar.cache.store[
        relative_value.Cache.build_key(
            "relative_valuation", "RIO", relative_value.RELATIVE_VALUATION_CACHE_VERSION
        )
    ] = core
    edgar.cache.store[
        relative_value.Cache.build_key(
            "relative_valuation_peers", "RIO", relative_value.PEERS_CACHE_VERSION
        )
    ] = {"status": "missing_inputs", "peers_requested": [], "peers_comparable": [],
         "multiples": {}}
    served = run(relative_value.get_relative_valuation(
        "RIO", [], "Materials", edgar, None, None
    ))
    assert served["sector"]["status"] == quality_scores.NOT_APPLICABLE
    assert served["sector"]["reason"] == "sector_frames_cover_us_gaap_only"
    assert fundamentals["taxonomy"] == "ifrs-full"
    assert edgar.urls == []


@pytest.mark.parametrize(("period_end", "frame_year"), [
    ("2026-01-31", 2025),   # TTAN, CRWD : CY2025 dans l'archive SEC
    ("2026-01-25", 2025),   # NVDA
    ("2026-05-31", 2025),   # ORCL
    ("2025-06-29", 2024),   # 212 faits sur 217 en CY-1 (D75-0)
    ("2025-06-30", 2025),   # MSFT : CY2025
    ("2025-09-27", 2025),   # AAPL
    ("2025-12-31", 2025),   # EOG
    ("2026-01-02", 2025),   # exercice de 52-53 semaines
    (None, None),
    ("2026", None),
])
def test_the_frame_year_follows_the_sec_rule(period_end, frame_year):
    """La SEC range un exercice clos AVANT le 30 juin dans l'année précédente.

    Mesuré par D75-0 sur `companyfacts.zip` (`docs/phase0/cadre-secteur.md`) :
    99,9989 % de 440 121 faits annuels ; l'année de la clôture n'en explique
    que 89,9 %, celle du milieu de l'exercice 95,7 %.
    """
    assert sec_frames.frame_year(period_end) == frame_year


def _january_core() -> dict[str, Any]:
    return {
        "entity_name": "TTAN", "cik": "1638826", "taxonomy": "us-gaap",
        "computed_at": "2026-11-29",
        "shareholder_returns": {
            "coverage": {"years_max": 2026},
            "years": [{
                "year": 2026, "period_end": "2026-01-31",
                "payout_ratio": {"value": None},
                "fcf_dividend_coverage": {"value": None},
                "shares": {"change_pct": 1.5},
            }],
        },
        "valuation_bands": {"currency": "USD", "price_basis": "close"},
    }


def _seed(edgar: _FrameEdgar, symbol: str, core: dict[str, Any]) -> None:
    edgar.cache.store[relative_value.Cache.build_key(
        "relative_valuation", symbol, relative_value.RELATIVE_VALUATION_CACHE_VERSION
    )] = core
    edgar.cache.store[relative_value.Cache.build_key(
        "relative_valuation_peers", symbol, relative_value.PEERS_CACHE_VERSION
    )] = {"status": "missing_inputs", "peers_requested": [], "peers_comparable": [],
          "multiples": {}}


def test_an_exercise_closed_in_january_is_compared_to_the_previous_calendar_year():
    """`TTAN` clôt au 31/01/2026 : la SEC range cet exercice dans `CY2025`.

    Demander `CY2026` le comparait à 143 sociétés (une seule pour la variation
    du nombre d'actions) au lieu de 4 174 — mesuré au MCP le 2026-11-28.
    L'exercice servi garde son nom : seul le cadre change.
    """
    edgar = _FrameEdgar({})
    _seed(edgar, "TTAN", _january_core())
    served = run(relative_value.get_relative_valuation(
        "TTAN", [], "Technology", edgar, None, None
    ))
    sector = served["sector"]
    assert sector["year"] == 2026
    assert sector["period_end"] == "2026-01-31"
    assert sector["period_annual"] == "CY2025"
    assert sector["period_instant"] == "CY2025Q4I"
    assert any(url.endswith("/CY2025.json") for url in edgar.urls)
    assert any(url.endswith("/CY2024Q4I.json") for url in edgar.urls)
    assert not any("CY2026" in url for url in edgar.urls)


def test_the_sector_block_reads_the_company_cause_from_the_fiscal_year():
    """La cause vient du bloc de l'exercice : sa `reason`, sinon son `status` (D167)."""
    core = _january_core()
    latest = core["shareholder_returns"]["years"][0]
    latest["payout_ratio"] = {"value": None, "status": "undefined",
                              "reason": "non_positive_net_income"}
    latest["fcf_dividend_coverage"] = {"value": None, "status": "missing_inputs",
                                       "reason": None}
    latest["shares"] = {"change_pct": None}
    edgar = _FrameEdgar({})
    _seed(edgar, "TTAN", core)
    edgar.cache.store[sec_frames.sector_cache_key(2025)] = {"sectors": {"Technology": {
        name: [float(i) for i in range(20)] for name in rv.SECTOR_METRIC_DEFINITIONS
    }}}
    metrics = run(relative_value.get_relative_valuation(
        "TTAN", [], "Technology", edgar, None, None
    ))["sector"]["metrics"]
    assert {name: m["reason"] for name, m in metrics.items()} == {
        "payout_ratio": "non_positive_net_income",
        "fcf_dividend_coverage": "missing_inputs",
        "shares_change_pct": "missing_inputs",
    }


def test_an_unknown_closing_date_refuses_the_sector_by_name():
    """Sans date de clôture, le cadre ne se choisit pas : refus nommé, aucun appel."""
    core = _january_core()
    core["shareholder_returns"]["years"][0]["period_end"] = None
    edgar = _FrameEdgar({})
    _seed(edgar, "TTAN", core)
    served = run(relative_value.get_relative_valuation(
        "TTAN", [], "Technology", edgar, None, None
    ))
    assert served["sector"]["status"] == quality_scores.NOT_APPLICABLE
    assert served["sector"]["reason"] == "fiscal_period_end_unknown"
    assert edgar.urls == []


# ---------------------------------------------------------------------------
# Caches — clé, version, TTL
# ---------------------------------------------------------------------------


def test_the_cache_keys_carry_a_shape_version():
    """Sans version dans la clé, un correctif ne touche que les tickers froids."""
    key = relative_value.Cache.build_key(
        "relative_valuation", "AAPL", relative_value.RELATIVE_VALUATION_CACHE_VERSION
    )
    assert key.endswith(relative_value.RELATIVE_VALUATION_CACHE_VERSION.upper())
    peers = relative_value.Cache.build_key(
        "relative_valuation_peers", "AAPL", relative_value.PEERS_CACHE_VERSION
    )
    assert peers.endswith(relative_value.PEERS_CACHE_VERSION.upper())
    assert sec_frames.SECTOR_FRAMES_CACHE_VERSION.upper() in sec_frames.sector_cache_key(2025)
    # La clé sectorielle ne porte AUCUN symbole : un cadre sert tout le secteur.
    assert "AAPL" not in sec_frames.sector_cache_key(2025)


def test_the_peer_cache_version_was_bumped_when_the_peer_LIST_changed():
    """La liste de pairs a changé de critère, donc son cache change de clé.

    `/peers` classe désormais par proximité de capitalisation au lieu de l'ordre
    alphabétique : les pairs changent, donc les médianes et les primes changent.
    Sans bump, un ticker déjà chaud aurait servi l'ancienne comparaison pendant
    les 24 h du TTL — sur AAPL, un P/B à +3 769,7 % au lieu de +702,9 %.

    `RELATIVE_VALUATION_CACHE_VERSION` n'a PAS bougé POUR CETTE RAISON-LÀ : les
    blocs `shareholder_returns` et `valuation_bands` ne lisent aucun pair, leur
    contenu est inchangé par le tri des pairs, et on ne bumpe pas un cache dont
    le contenu ne change pas (même règle que `history_…_raw` au chantier pence).

    Elle est passée à `v2` pour une raison INDÉPENDANTE, arrivée après : les
    deux blocs portent désormais `cik_source`, la provenance du CIK servi
    (`app/services/cik_resolution.py`), donc leur FORME change pour tous les
    émetteurs. Les deux versions valaient `v2` sans que ce soit la même
    décision — d'où deux commentaires distincts sur les deux constantes.

    **Puis une TROISIÈME raison, encore indépendante, les a passées à `v3`** :
    le prix du multiple courant est borné à la dernière séance close
    (`fix/current-multiple-partial-candle`). Les deux épingles littérales de
    ce test sont tombées à cette occasion, sur un changement qui n'avait rien
    à voir avec le tri des pairs — exactement la leçon de
    `tests/test_portfolio_dca.py:490`. Il est donc rouvert sur son INTENTION :
    le bump obtenu alors ne doit pas être défait, et les deux constantes
    restent deux décisions séparées.
    """
    import re

    for constant in (
        relative_value.PEERS_CACHE_VERSION,
        relative_value.RELATIVE_VALUATION_CACHE_VERSION,
    ):
        assert re.fullmatch(r"v[0-9]+", constant), constant
        # `2` est le palier que CE test protège : celui du changement de
        # critère de `/peers`. Un retour en dessous serait une régression ;
        # un passage au-dessus est le travail d'un autre chantier.
        assert int(constant[1:]) >= 2, constant


def test_the_peer_block_echoes_the_selection_it_was_given():
    """La prime ne se lit pas sans savoir comment la liste a été bâtie.

    Le bloc est RECOPIÉ depuis `/peers`, jamais recalculé ici : deux sélections
    calculées séparément divergeraient sans qu'aucun test ne casse.
    """
    selection = {
        "criterion": peer_selection.CRITERION_SIZE_BAND,
        "band_factor": 10.0,
        "candidates": 132,
        "candidates_with_market_cap": 79,
        "candidates_without_market_cap": 53,
        "candidates_within_band": 28,
        "served": 10,
    }
    edgar = _FrameEdgar({})
    block = run(
        relative_value.load_peer_block("EOG", [], edgar, None, selection)
    )
    assert block["selection"] == selection
    # Et il traverse le cache : une entrée chaude doit rester auditable.
    cached = run(
        relative_value.load_peer_block("EOG", [], edgar, None, None)
    )
    assert cached["selection"] == selection


def test_the_three_ttls_exist_and_are_what_the_doctrine_says():
    from app.config import CACHE_TTL

    assert CACHE_TTL["relative_valuation"] == 86400
    assert CACHE_TTL["relative_valuation_peers"] == 86400
    assert CACHE_TTL["sector_frames"] == 604800
    # 24 h et pas 7 jours : deux caches superposés multiplient leurs retards.
    assert CACHE_TTL["relative_valuation"] < CACHE_TTL["fundamentals"]


def test_the_two_routes_share_one_cache_entry():
    """Blocs 1 et 2 lisent les mêmes entrées : deux clés paieraient deux fois
    la série de cours `period="max"`."""
    calls: list[str] = []

    class _Edgar:
        cache = StoreCache()

        async def get_fundamentals_long(self, symbol):
            calls.append(symbol)
            return _fundamentals(PATHS["AAPL"])

    class _YF:
        async def get_info(self, symbol):
            return {"currency": "USD"}

        async def get_history(self, symbol, period=None, auto_adjust=None):
            return [{**row, "Stock Splits": 0.0} for row in _market_raw()["AAPL"]["history"]]

    edgar, yf = _Edgar(), _YF()
    a = run(relative_value.get_shareholder_returns("AAPL", edgar, yf))
    b = run(relative_value.get_valuation_bands("AAPL", edgar, yf))
    assert calls == ["AAPL"]
    assert a["currency"] == b["currency"] == "USD"
    assert b["market_data"]["status"] == "loaded"
    assert a["computed_at"] == b["computed_at"]


# ---------------------------------------------------------------------------
# Les routes
# ---------------------------------------------------------------------------


@pytest.fixture()
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = None
    app.state.edgar = None
    app.state.yfinance = None
    # `/relative-valuation` lit `universe` pour ses pairs et son secteur. La
    # gate US se lève AVANT toute requête, mais FastAPI résout la dépendance
    # d'abord : sans surcharge, un dépôt sans `DATABASE_URL` sortirait en 500
    # là où la réponse attendue est un 404 `out_of_coverage`.
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


@pytest.mark.parametrize("path", ["shareholder-returns", "valuation-bands",
                                  "relative-valuation"])
def test_the_three_routes_are_us_only(client: TestClient, path: str):
    """Elles ne lisent que le payload de `/fundamentals/long` : même gate, même 404."""
    response = client.get(f"/api/v1/ticker/AIXA.DE/{path}")
    assert response.status_code == 404
    body = response.json()
    assert body["error"] == "out_of_coverage"
    assert body["symbol"] == "AIXA.DE"


def test_the_payload_stays_far_under_the_mcp_ceiling():
    """Plafond MCP : 200 Ko par réponse. Mesuré ici sur la plus longue fixture."""
    for served in (returns("AAPL"), bands("AAPL"), returns("CAT"), bands("CAT")):
        assert len(json.dumps(served).encode()) < 200_000


def test_no_verdict_vocabulary_leaks_into_the_payload():
    """Même doctrine que `/quality` : on sert une coordonnée, jamais un jugement."""
    text = json.dumps(bands("AAPL"), ensure_ascii=False).lower()
    for word in ("surévalué", "sous-évalué", "cher", "bon marché", "overvalued",
                 "undervalued", "expensive", "achat", "vente", "buy", "sell"):
        assert word not in text, word


# ---------------------------------------------------------------------------
# Les descriptions MCP, qui sont des garanties
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def mcp_tools() -> dict:
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    server = FastMCP("test")
    register(server)
    return {t.name: t for t in asyncio.run(server.list_tools())}


@pytest.mark.parametrize(
    "name, warnings",
    [
        ("ticker_shareholder_returns",
         ["gross_repurchases_only", "foreign_private_issuer_adr_ratio_unknown",
          "AUCUNE CONVERSION", "DEVISE DE PRÉSENTATION", "undefined",
          "404", "US"]),
        ("ticker_valuation_bands",
         ["AUCUNE CONVERSION DE CHANGE", "BASE NÉGATIVE", "undefined",
          "current_percentile", "404", "US"]),
        ("ticker_relative_valuation",
         ["us-gaap", "404", "ifrs-full", "peers_used", "AUCUNE CONVERSION",
          "not_applicable"]),
    ],
)
def test_the_mcp_descriptions_carry_the_warnings_the_agent_cannot_infer(
    mcp_tools: dict, name: str, warnings: list[str]
):
    """Une description d'outil est une GARANTIE, pas de la documentation.

    Chacun de ces avertissements nomme un piège que le MCP ne peut pas résoudre
    seul : un rachat « net » qui vaut le brut, un multiple absent pour cause
    d'ADR et non de perte, un percentile sectoriel qui n'existe qu'en us-gaap,
    une « prime » de +3 306 % contre des micro-capitalisations.
    """
    description = mcp_tools[name].description
    for warning in warnings:
        assert warning in description, warning
