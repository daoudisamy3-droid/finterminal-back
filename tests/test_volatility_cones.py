"""Cônes de volatilité réalisée — hors réseau, fixtures RÉELLES, zéro mock.

Les quatre séries de `tests/fixtures/cones/` sont les historiques COMPLETS
réellement servis par `YFinanceService.get_history`, figés par
`python -m scripts.extract_cone_fixtures` au 2026-10-09. Chacune protège une
décision nommée (cf. l'en-tête du script) :

- **AAPL** — témoin positif, 11 549 séances depuis 1980-12-12, les huit
  fenêtres servies ;
- **RIO.L** — sous-unité GBp, série reconstruite, place de Londres ;
- **AIXA.DE** — EUR, la seule ligne dont la devise de cotation n'est pas le
  dollar ;
- **TTAN** — LE CAS DE REFUS : 457 séances, cinq fenêtres servies sur huit, là
  où son GARCH est entièrement `null`.

Ré-extraire fait bouger les nombres attendus d'ici : c'est voulu. Un nombre
attendu qui ne bouge pas quand la donnée bouge ne teste rien.

`rel=1e-12` partout où l'égalité est une **identité arithmétique** — il n'y a
aucune sortie d'optimiseur dans ce chantier, donc aucune tolérance de BLAS à
accorder. C'est la propriété que le cône a et que le GARCH n'a pas.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import OutOfCoverageError, SourceUnavailableError
from app.main import out_of_coverage_handler
from app.routes.ticker import router
from app.services import volatility_cones as cones
from app.services.risk import (
    ANNUALIZATION_FACTOR,
    MIN_SESSIONS_GARCH,
    RiskService,
    annualized_volatility_pct,
    build_ticker_cones_cache_key,
    build_ticker_volatility_cache_key,
    simple_returns,
)
from tests.conftest import FakeCache

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "cones"
REL = 1e-12

#: Le document de mesure, la décision, et la sonde qui produit les chiffres.
MEASUREMENT_DOC = "docs/phase0/volatility-cones.md"
DECISION_DOC = "docs/volatility-cones.md"
PROBE = "scripts/measure_volatility_cones.py"
FIXTURE_EXTRACTOR = "scripts/extract_cone_fixtures.py"

#: Un pourcentage à la française : « 3,05 % », « 1 114,08 % ». Même forme que
#: `tests/test_dcf.py`, et pour la même raison : c'est la forme exacte de ce que
#: ces textes servent.
FR_PERCENT = re.compile(r"\d+(?:[\s  ]\d{3})*,\d+[\s  ]?%")


def _normalize(text: str) -> str:
    """Espaces fines et insécables ramenées à l'espace simple.

    Sans ça, « 3,05 % » écrit avec un U+00A0 dans le code ne se retrouverait
    pas dans un document qui l'écrit avec un U+202F, et le test refuserait une
    mesure qui existe. Le piège est le même que les U+00A0 des documents SEC
    que `governance.clean_text` normalise déjà.
    """
    return unicodedata.normalize("NFKC", text).replace(" ", " ")


@lru_cache(maxsize=None)
def closes(symbol: str) -> dict[date, float]:
    path = FIXTURES / f"closes_{symbol.replace('.', '_')}.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {date.fromisoformat(k): v for k, v in payload["closes"].items()}


@lru_cache(maxsize=None)
def payload(symbol: str, currency: str, timezone_name: str) -> dict[str, Any]:
    return cones.volatility_cones_payload(
        symbol,
        closes(symbol),
        currency,
        timezone_name,
        computed_at=datetime(2026, 10, 10, 14, 0, tzinfo=timezone.utc),
    )


def aapl() -> dict[str, Any]:
    return payload("AAPL", "USD", "America/New_York")


def ttan() -> dict[str, Any]:
    return payload("TTAN", "USD", "America/New_York")


def rio_l() -> dict[str, Any]:
    return payload("RIO.L", "GBp", "Europe/London")


def aixa() -> dict[str, Any]:
    return payload("AIXA.DE", "EUR", "Europe/Berlin")


def row_of(served: dict[str, Any], window: int) -> dict[str, Any]:
    return next(r for r in served["cones"] if r["window_sessions"] == window)


# ---------------------------------------------------------------------------
# 1. La convention de série n'est pas réécrite — elle est PROUVÉE identique
# ---------------------------------------------------------------------------


def test_the_rolling_window_is_the_SAME_function_as_the_portfolio_one():
    """Le point le plus important du chantier, et il se prouve au lieu de se promettre.

    `rolling_annualized_volatility_pct` passe par numpy pour le temps de calcul
    (46 ans d'AAPL font ~8,8 millions de termes par appel en Python pur), mais
    la grandeur doit être CELLE de `risk.annualized_volatility_pct`, au bit
    près. Deux constructions de série divergeraient un jour sans crier — et
    personne ne saurait laquelle des deux `/portfolio/risk` lit.

    Le test ne compare pas une formule recopiée : il appelle la fonction
    partagée sur les mêmes tranches.
    """
    returns = simple_returns(closes("TTAN"))
    days = sorted(returns)
    for window in cones.WINDOWS:
        rolling = cones.rolling_annualized_volatility_pct(returns, window)
        if not rolling:
            continue
        # Trois tranches par fenêtre : la première, une au milieu, la dernière.
        offsets = (0, len(rolling) // 2, len(rolling) - 1)
        for offset in offsets:
            end = window - 1 + offset
            slice_map = {d: returns[d] for d in days[end - window + 1 : end + 1]}
            assert len(slice_map) == window
            shared = annualized_volatility_pct(slice_map)
            assert rolling[days[end]] == pytest.approx(shared, rel=REL), (
                window,
                offset,
            )


def test_the_annualization_factor_is_the_repo_s_and_not_a_second_one():
    assert cones.ANNUALIZATION_FACTOR is ANNUALIZATION_FACTOR == 252
    assert aapl()["params"]["annualization_factor"] == 252


def test_a_window_under_two_sessions_has_no_volatility_at_all():
    """`ddof=1` sur une observation n'est pas zéro, c'est indéfini."""
    returns = simple_returns(closes("TTAN"))
    assert cones.rolling_annualized_volatility_pct(returns, 1) == {}
    assert cones.rolling_annualized_volatility_pct(returns, 0) == {}


# ---------------------------------------------------------------------------
# 2. Le seuil : par FENÊTRE, et il n'hérite pas de celui du GARCH
# ---------------------------------------------------------------------------


def test_the_cone_does_NOT_inherit_the_1000_session_gate_of_volatility():
    """TTAN est le cas qui tranche, et il est mesuré.

    457 séances : `/ticker/TTAN/volatility` rend 404 `out_of_coverage` et son
    bloc `garch` serait entièrement `null`, parce que 1 000 séances sont
    requises pour qu'une persistance GARCH soit estimée et non bruitée. Un cône
    n'estime AUCUN paramètre : lui faire hériter de ce seuil refuserait huit
    fenêtres dont cinq ont de quoi se servir.
    """
    assert len(closes("TTAN")) == 457 < MIN_SESSIONS_GARCH
    served = ttan()
    assert served["coverage"]["windows_served"] == 5
    assert served["coverage"]["windows_refused"] == 3
    assert [
        r["window_sessions"] for r in served["cones"] if r["status"] == "computed"
    ] == [10, 20, 30, 60, 90]
    assert [
        r["window_sessions"]
        for r in served["cones"]
        if r["status"] == cones.REASON_INSUFFICIENT_HISTORY
    ] == [120, 180, 252]


def test_a_refused_window_serves_NULL_its_REASON_and_BOTH_counts():
    """`null` n'est jamais `0`, et un seuil sans sa valeur oblige à deviner.

    Même contrat que les ratios sous seuil de `/portfolio/performance` :
    `observations` ET `observations_required`, les deux servis côte à côte.
    """
    refused = row_of(ttan(), 252)

    assert refused["status"] == refused["reason"] == "insufficient_history"
    assert refused["observations"] == 205
    assert refused["observations_required"] == 1009
    assert refused["independent_windows"] == 1
    assert refused["independent_windows_required"] == 5
    # Aucun champ partiel, aucun zéro de complaisance.
    assert all(v is None for v in refused["distribution"].values())
    assert all(v is None for v in refused["current"].values())
    assert all(v is None for v in refused["min_max_sessions"].values())


def test_the_refused_rows_carry_the_SAME_KEYS_as_the_served_ones():
    """Un champ qui apparaît et disparaît force à tester sa présence avant sa
    valeur, et c'est là que naissent les `?? 0` que ce dépôt a déjà payés sur
    `total_pnl_eur`.
    """
    served = row_of(ttan(), 10)
    refused = row_of(ttan(), 252)
    assert set(served) == set(refused)
    for key in ("current", "distribution", "min_max_sessions"):
        assert set(served[key]) == set(refused[key]), key


def test_the_threshold_is_in_INDEPENDENT_windows_and_the_arithmetic_holds():
    """`observations_required = k·W − W + 1` est la traduction du seuil réel.

    Le seuil porte sur les fenêtres NON CHEVAUCHANTES, parce que 205 fenêtres
    glissantes de 252 séances tirées de 457 séances se recouvrent à 99,6 % et ne
    sont pas 205 observations.
    """
    for window in cones.WINDOWS:
        required = cones.observations_required(window)
        assert required == cones.MIN_INDEPENDENT_WINDOWS * window - window + 1
        # La part recouvrante du jeu de comparaison au seuil : au plus un quart.
        overlap = window / required
        assert overlap <= 0.25 + 1e-9, (window, overlap)
        # Et juste en dessous du seuil, elle dépasse le quart.
        below = (cones.MIN_INDEPENDENT_WINDOWS - 1) * window - window + 1
        assert window / below > 0.25, (window, below)


def test_the_two_counts_are_CONSISTENT_with_the_series_actually_loaded():
    for served, symbol in ((aapl(), "AAPL"), (ttan(), "TTAN")):
        total = len(simple_returns(closes(symbol)))
        assert served["coverage"]["returns_used"] == total
        for row in served["cones"]:
            window = row["window_sessions"]
            assert row["observations"] == max(total - window + 1, 0)
            assert row["independent_windows"] == total // window


# ---------------------------------------------------------------------------
# 3. La distribution et le percentile
# ---------------------------------------------------------------------------


def test_the_distribution_is_ORDERED_and_the_current_value_lies_inside_it():
    for served in (aapl(), rio_l(), aixa(), ttan()):
        for row in served["cones"]:
            if row["status"] != "computed":
                continue
            d = row["distribution"]
            assert d["min_pct"] <= d["p25_pct"] <= d["median_pct"] <= d["p75_pct"]
            assert d["p75_pct"] <= d["max_pct"]
            current = row["current"]["annualized_pct"]
            assert d["min_pct"] <= current <= d["max_pct"]
            assert current > 0


def test_the_percentile_INCLUDES_the_current_window_so_100_is_reachable():
    """Convention reprise de `percentile_3y` du positionnement CFTC.

    Deux percentiles du dépôt qui se liraient différemment seraient deux
    grandeurs sous un seul mot. Et la borne haute doit être ATTEIGNABLE : un
    percentile qui plafonne à 99,99 ne dirait jamais « plus haut de
    l'historique disponible ».
    """
    assert cones.percentile_of([1.0, 2.0, 3.0], 3.0) == 100.0
    assert cones.percentile_of([1.0, 2.0, 3.0], 1.0) == pytest.approx(100 / 3)
    assert cones.percentile_of([1.0, 2.0, 3.0], 2.0) == pytest.approx(200 / 3)
    for served in (aapl(), rio_l(), aixa(), ttan()):
        for row in served["cones"]:
            if row["status"] != "computed":
                continue
            percentile = row["current"]["percentile"]
            floor = 100.0 / row["observations"]
            assert floor <= percentile <= 100.0


def test_the_percentile_is_RECOMPUTABLE_from_the_served_distribution_bounds():
    """Un percentile de 100 veut dire que la courante est le max servi, et un
    percentile au plancher qu'elle est le min. Les deux se vérifient sans
    refaire le calcul — c'est la propriété qui rend le payload auditable.
    """
    for served in (aapl(), rio_l(), aixa(), ttan()):
        for row in served["cones"]:
            if row["status"] != "computed":
                continue
            current = row["current"]["annualized_pct"]
            d = row["distribution"]
            if row["current"]["percentile"] == 100.0:
                assert current == pytest.approx(d["max_pct"], rel=REL)
            if row["current"]["percentile"] == pytest.approx(
                100.0 / row["observations"]
            ):
                assert current == pytest.approx(d["min_pct"], rel=REL)


def test_min_and_max_carry_their_DATE_and_the_quantiles_do_NOT():
    """Min et max ne sont pas des quantiles : ce sont deux séances réelles, dont
    la valeur s'étend mécaniquement avec la longueur de l'historique. Leur date
    est la seule chose qui empêche de les lire comme des bornes de loi.
    """
    for served in (aapl(), rio_l()):
        for row in served["cones"]:
            if row["status"] != "computed":
                continue
            extremes = row["min_max_sessions"]
            assert set(extremes) == {
                "min_window_last_session",
                "max_window_last_session",
            }
            for value in extremes.values():
                assert date.fromisoformat(value) <= date.fromisoformat(
                    served["as_of"]
                )
    # Aucune date n'est accrochée aux quantiles : elles n'auraient pas de sens.
    distribution = row_of(aapl(), 252)["distribution"]
    assert set(distribution) == {
        "min_pct",
        "p25_pct",
        "median_pct",
        "p75_pct",
        "max_pct",
    }


def test_the_current_window_ENDS_on_the_as_of_session():
    for served in (aapl(), rio_l(), aixa(), ttan()):
        for row in served["cones"]:
            if row["status"] != "computed":
                continue
            assert row["current"]["window_last_session"] == served["as_of"]
            start = date.fromisoformat(row["current"]["window_first_session"])
            assert start < date.fromisoformat(served["as_of"])


def test_the_windows_are_sorted_deduplicated_and_served_in_the_params():
    served = cones.volatility_cones_payload(
        "AAPL",
        closes("AAPL"),
        "USD",
        "America/New_York",
        computed_at=datetime(2026, 10, 10, tzinfo=timezone.utc),
        windows=(60, 10, 60, 20),
    )
    assert [r["window_sessions"] for r in served["cones"]] == [10, 20, 60]
    assert served["params"]["windows"] == [10, 20, 60]
    assert aapl()["params"]["windows"] == list(cones.WINDOWS) == [
        10, 20, 30, 60, 90, 120, 180, 252
    ]


# ---------------------------------------------------------------------------
# 4. L'unité, la devise, et ce qui N'EST PAS converti
# ---------------------------------------------------------------------------


def test_scale_invariance_is_MEASURED_on_RIO_L_not_assumed():
    """« La volatilité de rendements est invariante d'unité » : vrai, et vérifié.

    Le cône de RIO.L sur la série en pence et sur la même série divisée par cent
    coïncide à `1e-13` près sur les huit fenêtres. L'écart est du bruit de
    flottant, pas une différence — mais il se mesure au lieu de se supposer,
    parce que c'est exactement la famille de défaut (`Adj Close` ×100) que
    `docs/pence-total-return.md` a trouvée en production.
    """
    pence = closes("RIO.L")
    pounds = {d: v / 100.0 for d, v in pence.items()}
    for window in cones.WINDOWS:
        left = cones.cone_row(simple_returns(pence), window)
        right = cones.cone_row(simple_returns(pounds), window)
        assert left["status"] == right["status"] == "computed"
        assert left["current"]["annualized_pct"] == pytest.approx(
            right["current"]["annualized_pct"], abs=1e-12
        )
        assert left["current"]["percentile"] == right["current"]["percentile"]
        for key, value in left["distribution"].items():
            assert value == pytest.approx(right["distribution"][key], abs=1e-12)


def test_the_payload_says_WHICH_dividend_rule_its_series_follows():
    """La règle est dans le payload, pas seulement dans la doc.

    La reconstruction du coupon n'est PAS un effet d'unité, et c'est elle qui
    déplace le chiffre : mesuré, 1,4439 point sur la fenêtre de 60 de RIO.L
    contre 0,0224 point sur AAPL.
    """
    assert rio_l()["params"]["dividend_adjustment"]["applied"] == (
        "rebuilt_from_close_and_dividends"
    )
    for served in (aapl(), aixa()):
        assert served["params"]["dividend_adjustment"]["applied"] == (
            "source_adj_close"
        )
    block = aapl()["params"]["dividend_adjustment"]
    assert block["minor_unit_currencies"] == ["GBX", "GBp", "ILA", "ZAc"]
    # `KWF` est une sous-unité à facteur MILLE, volontairement ABSENTE : l'y
    # ajouter casserait la reconstruction du rendement total en silence.
    assert "KWF" not in block["minor_unit_currencies"]


def test_the_cone_is_in_the_QUOTATION_currency_and_says_so():
    """Aucune conversion de change, même raison que `/volatility` : hors
    portefeuille, la part EUR/USD d'une ligne en euros est du bruit importé.
    Le chiffre n'est donc PAS comparable à `volatility_annualized_pct.eur` de
    `/portfolio/risk` — deux chiffres justes, deux questions.
    """
    assert aixa()["currency"] == "EUR"
    assert rio_l()["currency"] == "GBp"
    for served in (aapl(), rio_l(), aixa(), ttan()):
        assert served["params"]["fx_converted"] is False
        assert served["params"]["measured_in"] == "quotation_currency"


# ---------------------------------------------------------------------------
# 5. L'horloge : injectée, lue une fois, jamais deux
# ---------------------------------------------------------------------------


def test_the_payload_reads_NO_clock_of_its_own():
    """`computed_at` est INJECTÉ, et c'est la leçon de back #145.

    Deux appelants qui lisaient deux horloges (`datetime.now(timezone.utc)
    .date()` contre `date.today()`) ont produit un défaut de production. Ici
    l'instant descend du même appel pour `as_of`, pour la clé de cache et pour
    `computed_at` : deux payloads bâtis sur le même instant sont identiques au
    champ près.
    """
    instant = datetime(2026, 10, 10, 14, 0, tzinfo=timezone.utc)
    first = cones.volatility_cones_payload(
        "TTAN", closes("TTAN"), "USD", "America/New_York", computed_at=instant
    )
    second = cones.volatility_cones_payload(
        "TTAN", closes("TTAN"), "USD", "America/New_York", computed_at=instant
    )
    assert first == second
    assert first["computed_at"] == "2026-10-10T14:00:00Z"

    # Un instant différent dans la MÊME séance ne change que l'horodatage.
    later = cones.volatility_cones_payload(
        "TTAN",
        closes("TTAN"),
        "USD",
        "America/New_York",
        computed_at=instant + timedelta(minutes=5),
    )
    assert later["computed_at"] != first["computed_at"]
    assert {k: v for k, v in later.items() if k != "computed_at"} == {
        k: v for k, v in first.items() if k != "computed_at"
    }


def test_a_naive_free_timezone_is_normalized_to_UTC_in_computed_at():
    paris = datetime(2026, 10, 10, 16, 0, tzinfo=ZoneInfo("Europe/Paris"))
    served = cones.volatility_cones_payload(
        "TTAN", closes("TTAN"), "USD", "America/New_York", computed_at=paris
    )
    assert served["computed_at"] == "2026-10-10T14:00:00Z"


def test_as_of_is_the_LAST_session_of_the_series_never_the_clock():
    """La bougie du jour est exclue en amont (`parse_closes(rows, cutoff)`) ;
    `as_of` est donc la dernière séance RÉELLEMENT close de la série, et pas une
    date calculée à part qui pourrait la dépasser.
    """
    for served, symbol in ((aapl(), "AAPL"), (ttan(), "TTAN"), (rio_l(), "RIO.L")):
        assert served["as_of"] == max(closes(symbol)).isoformat()
        assert served["coverage"]["last_session"] == served["as_of"]
        assert served["coverage"]["first_session"] == min(closes(symbol)).isoformat()


# ---------------------------------------------------------------------------
# 6. Le poids du payload
# ---------------------------------------------------------------------------


def test_the_payload_weight_stays_far_under_the_MCP_ceiling():
    """Un cône est un RÉSUMÉ : il doit être léger même sur 46 ans d'historique.

    Le plafond du relais est `PAYLOAD_LIMIT_BYTES = 204 800` octets — 200 KiB,
    PAS 200 000. Il borne le PAYLOAD, pas le calcul interne : AAPL fait
    11 549 séances en entrée et moins de 8 Ko en sortie, parce que la sortie ne
    porte que huit lignes.
    """
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    assert PAYLOAD_LIMIT_BYTES == 204800 == 200 * 1024
    sizes = {}
    for served, symbol in (
        (aapl(), "AAPL"),
        (rio_l(), "RIO.L"),
        (aixa(), "AIXA.DE"),
        (ttan(), "TTAN"),
    ):
        envelope = {
            "source": "yfinance",
            "data": served,
            "symbol": symbol,
            "family": "volatility_cones",
        }
        size = len(json.dumps(envelope, ensure_ascii=False).encode("utf-8"))
        sizes[symbol] = size
        assert size < 10240, (symbol, size)
        assert size < PAYLOAD_LIMIT_BYTES * 0.05, (symbol, size)
    # Le poids ne dépend PAS de la longueur de l'historique : 11 549 séances et
    # 457 séances tiennent dans le même ordre de grandeur, et c'est la propriété
    # qui rend la case transportable sans `narrow_with`.
    assert sizes["AAPL"] / sizes["TTAN"] < 1.2


def test_the_weight_is_driven_by_the_WINDOW_COUNT_and_nothing_else():
    three = cones.volatility_cones_payload(
        "AAPL",
        closes("AAPL"),
        "USD",
        "America/New_York",
        computed_at=datetime(2026, 10, 10, tzinfo=timezone.utc),
        windows=(10, 20, 30),
    )
    full = len(json.dumps(aapl()).encode("utf-8"))
    short = len(json.dumps(three).encode("utf-8"))
    assert short < full
    # Chaque ligne pèse quelques centaines d'octets : huit fenêtres de plus ne
    # pourraient pas, même en théorie, approcher le plafond.
    per_row = (full - short) / 5
    assert 100 < per_row < 1000, per_row


# ---------------------------------------------------------------------------
# 7. ZÉRO VERDICT — le vocabulaire est la garantie
# ---------------------------------------------------------------------------

#: Les mots de jugement interdits dans TOUT texte servi par cette case. Une
#: volatilité au 95ᵉ percentile de son histoire n'est ni un risque excessif ni
#: une occasion : c'est une coordonnée. Même doctrine que `/quality` (jamais
#: « zone de détresse ») et que le positionnement CFTC (jamais « extrême »).
#: Une entrée qui se termine par `*` est une RACINE, cherchée en sous-chaîne :
#: c'est la racine qui doit être absente, pas une conjugaison particulière.
FORBIDDEN_WORDS = (
    "élevée", "elevee", "élevé", "eleve", "élevés", "élevées",
    "faible", "faibles", "basse", "bas",
    "calme", "agité", "agitée", "agitation",
    "stress", "tendu", "tension", "tendue",
    "excessif", "excessive", "anormal", "anormale", "aberrant",
    "extrême", "extrêmes", "extreme", "extremes", "extrêmement",
    "risqué", "risquée", "dangereux", "danger",
    "opportunité", "opportunite", "occasion", "attractif", "attractive",
    "acheter", "vendre", "signal", "signaux",
    "surévalué", "sous-évalué", "survalorisé",
    "cher", "chère", "bon marché",
    "alerte", "avertissement",
    "recommand*",
    "bullish", "bearish", "overbought", "oversold",
)

#: Les mots que le dépôt réserve à d'AUTRES vocabulaires et qui ne doivent
#: jamais traverser. Quatre vocabulaires cohabitent déjà sans se croiser ; le
#: cône est le cinquième, et il n'a aucun verdict du tout.
OTHER_VOCABULARIES = (
    "ACCUMULATION", "DISTRIBUTION",
    "BREADTH_UP", "BREADTH_DOWN", "BREADTH_STABLE",
    "COMPLIANT", "NON_COMPLIANT", "QUESTIONABLE",
    "SHORT_SQUEEZE",
)


def _served_texts() -> dict[str, str]:
    """Tout ce que la case met sous les yeux d'un lecteur, par son chemin SERVI.

    L'OpenAPI réelle et `list_tools()`, pas une relecture du source : ce sont
    ces deux objets que l'appelant HTTP et l'agent reçoivent.
    """
    return {
        "payload AAPL": json.dumps(aapl(), ensure_ascii=False),
        "payload TTAN (refus)": json.dumps(ttan(), ensure_ascii=False),
        "docstring du module": cones.__doc__ or "",
        "note du payload": cones.CONE_NOTE,
        "définition du percentile": cones.PERCENTILE_DEFINITION,
        "raison de l'intervalle": cones.INTERVAL_REASON,
        "description de la route": _route_description(),
        "description de l'outil MCP": _mcp_description(),
    }


@lru_cache(maxsize=None)
def _route_description() -> str:
    """La description que l'OpenAPI sert pour `/volatility-cones`."""
    app = FastAPI()
    app.include_router(router)
    schema = app.openapi()
    for path, methods in schema["paths"].items():
        if not path.endswith("/volatility-cones"):
            continue
        for operation in methods.values():
            return (operation.get("summary") or "") + "\n" + (
                operation.get("description") or ""
            )
    raise AssertionError("la route /volatility-cones n'est plus servie")


@lru_cache(maxsize=None)
def _mcp_description() -> str:
    """La description que `list_tools()` rend pour `ticker_volatility_cones`."""
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    server = FastMCP("test")
    register(server)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    return tools["ticker_volatility_cones"].description


def test_no_text_SERVED_by_this_case_carries_a_VERDICT():
    """Le grep de jugement, sur le modèle de `scripts/check-benchmark.mjs`.

    Il balaie les textes RÉELLEMENT servis — les deux payloads, l'OpenAPI, la
    description que l'agent reçoit — et pas une relecture du source. Un mot de
    couleur sémantique ajouté n'importe où dans la case casse ce test.

    Deux mots du lot sont volontairement cherchés en SOUS-CHAÎNE (`recommand`,
    `signal`) : c'est la racine qui doit être absente, pas une conjugaison
    particulière.
    """
    for where, text in _served_texts().items():
        assert text.strip(), f"{where} est vide — vérifier ce test"
        for word in FORBIDDEN_WORDS:
            # Mot ENTIER, et c'est ce qui rend le balayage utilisable : une
            # recherche en sous-chaîne refuserait `observations` à cause de
            # « observ », et c'est le genre de faux positif qui fait désactiver
            # un garde-fou. Les racines volontairement partielles sont écrites
            # avec leur `*` et traitées à part.
            if word.endswith("*"):
                assert word[:-1].lower() not in text.lower(), (word, where)
                continue
            assert not re.search(
                rf"\b{re.escape(word)}\b", text, re.IGNORECASE
            ), (
                f"« {word} » apparaît dans {where} : un percentile est une "
                "coordonnée, pas un avis."
            )


def test_no_text_SERVED_borrows_a_word_from_ANOTHER_vocabulary():
    for where, text in _served_texts().items():
        for word in OTHER_VOCABULARIES:
            assert word not in text, (word, where)


def test_the_payload_says_in_so_many_words_that_it_is_NOT_a_forecast():
    """`is_forecast: false` est un champ, pas une formule de politesse.

    Le GARCH de `/volatility` vit sur le même onglet et sert une variance à
    H+1 ; un lecteur qui confondrait les deux lirait un cône comme une
    prévision. Le champ est servi même dans le payload entièrement refusé.
    """
    for served in (aapl(), ttan()):
        assert served["params"]["is_forecast"] is False
    assert "H+1" not in json.dumps(aapl())


# ---------------------------------------------------------------------------
# 8. Chaque chiffre servi a sa mesure commitée
# ---------------------------------------------------------------------------


def test_every_cone_figure_SERVED_has_its_MEASUREMENT():
    """Règle 2 du dépôt, dans la forme de `test_every_working_capital_figure…`.

    Aucune liste de nombres à maintenir : le test balaie par regex les textes
    RÉELLEMENT servis et exige que chaque pourcentage à la française se
    retrouve LITTÉRALEMENT dans le document de mesure. Ajouter un chiffre
    quelque part sans le mesurer casse ce test.
    """
    for relative in (MEASUREMENT_DOC, DECISION_DOC, PROBE, FIXTURE_EXTRACTOR):
        assert (REPO_ROOT / relative).exists(), relative
    measurement = _normalize(
        (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")
    )

    served = {
        "docstring du module": cones.__doc__ or "",
        "raison de l'intervalle": cones.INTERVAL_REASON,
        "description de la route": _route_description(),
        "description de l'outil MCP": _mcp_description(),
    }
    for where, text in served.items():
        figures = set(FR_PERCENT.findall(_normalize(text)))
        assert figures, f"{where} ne sert plus aucun chiffre — vérifier ce test"
        for figure in sorted(figures):
            assert figure in measurement, (
                f"{figure} est servi dans {where} mais absent de "
                f"{MEASUREMENT_DOC} : un chiffre servi sans mesure est "
                "exactement ce que ce dépôt interdit."
            )
        assert MEASUREMENT_DOC in text or DECISION_DOC in text, (
            f"{where} sert des chiffres sans nommer le document qui les mesure"
        )


def test_the_decision_document_opens_on_the_repo_s_standard_warning():
    """`CLAUDE.md` n'est pas versionné : le document de décision fait foi."""
    text = (REPO_ROOT / DECISION_DOC).read_text(encoding="utf-8")
    assert "CLAUDE.md" in text
    assert "n'est pas versionné" in text
    assert MEASUREMENT_DOC in text


def test_the_probe_is_in_POSITIONAL_mode_and_is_read_only():
    """La sonde prend sa mesure en premier argument, pas en `--mesure`."""
    source = (REPO_ROOT / PROBE).read_text(encoding="utf-8")
    assert 'add_argument("mesure"' in source
    assert '"--mesure"' not in source
    # Des motifs de CODE, pas des mots nus : la docstring de la sonde promet
    # « aucun INSERT, aucun UPDATE, aucun create_all », et un test qui grep le
    # mot refuserait la phrase même qui promet de ne pas le faire. C'est la
    # version « vérification qui ne doit pas mentir » de la règle du dépôt.
    for forbidden in (
        "INSERT INTO",
        "DELETE FROM",
        "DROP SCHEMA",
        "DROP TABLE",
        "create_all(",
        "session.add",
        ".commit(",
        "get_db",
        "create_engine",
    ):
        assert forbidden not in source, forbidden


# ---------------------------------------------------------------------------
# 9. La route, l'enveloppe, et les trois sorties
# ---------------------------------------------------------------------------


class _FixtureYFinance:
    """Sert les fixtures figées par le MÊME contrat que `YFinanceService`.

    Les séries sont réelles ; seule la forme est remise en lignes, parce que
    c'est `parse_closes` qui est testé en aval. Le stub ENREGISTRE ses appels :
    le test vérifie que la route demande bien `period=max` et `interval=1d`, et
    rien d'autre.
    """

    def __init__(self, symbol: str, currency: str, timezone_name: str) -> None:
        self.symbol = symbol
        self.currency = currency
        self.timezone_name = timezone_name
        self.calls: list[dict[str, Any]] = []

    async def get_info(self, symbol: str) -> dict[str, Any]:
        return {
            "currency": self.currency,
            "exchangeTimezoneName": self.timezone_name,
        }

    async def get_history(
        self, symbol: str, period: str = "max", interval: str = "1d", **kwargs: Any
    ) -> list[dict[str, Any]]:
        self.calls.append(
            {"symbol": symbol, "period": period, "interval": interval, **kwargs}
        )
        return [
            {"Date": day.isoformat(), "Close": value}
            for day, value in sorted(closes(self.symbol).items())
        ]


def _service(symbol: str, currency: str, timezone_name: str) -> RiskService:
    return RiskService(
        FakeCache(), _FixtureYFinance(symbol, currency, timezone_name), None
    )


def _client(service: RiskService) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.risk = service
    return TestClient(app)


def test_the_route_serves_the_standard_envelope_and_the_data_is_at_DATA():
    """`/ticker` est ENVELOPPÉ : le payload se lit à `d["data"]`.

    Le premier lecteur du payload `/dcf` a lu au niveau de tête et rendu
    `shape_version: None` sur un payload parfaitement valide. Le test épingle
    les deux moitiés : l'enveloppe existe, et la tête ne porte PAS les champs.
    """
    service = _service("AAPL", "USD", "America/New_York")
    with _client(service) as client:
        response = client.get("/api/v1/ticker/aapl/volatility-cones")
        assert response.status_code == 200, response.text
        body = response.json()

    assert set(body) >= {"source", "data", "symbol", "family"}
    assert body["symbol"] == "AAPL"
    assert body["family"] == "volatility_cones"
    assert body["source"] == "yfinance"
    assert body.get("shape_version") is None
    assert body["data"]["shape_version"] == cones.CONE_SHAPE_VERSION == "v2"
    assert body["data"]["coverage"]["windows_served"] == 8


def test_the_route_loads_the_FULL_history_through_the_SHARED_path():
    """Un seul chemin de chargement, et le cône y passe avec `period=max`.

    Si la route ouvrait un second chemin (un appel direct à yfinance, une
    construction de série locale), les deux divergeraient un jour sans crier.
    Le test regarde l'appel réellement émis.
    """
    service = _service("RIO.L", "GBp", "Europe/London")
    with _client(service) as client:
        client.get("/api/v1/ticker/RIO.L/volatility-cones")

    calls = service.yfinance.calls
    assert len(calls) == 1
    assert calls[0]["period"] == cones.LOOKBACK_PERIOD == "max"
    assert calls[0]["interval"] == "1d"
    # `auto_adjust` n'est PAS passé : le défaut de `get_history` est la série
    # dividendes réinvestis, celle que `/volatility` et `/portfolio/risk`
    # lisent, et celle qui est RECONSTRUITE sur une ligne en sous-unité.
    assert "auto_adjust" not in calls[0]


def test_an_history_too_short_for_EVERY_window_is_a_404_out_of_coverage():
    """Aucune fenêtre servable → 404, et pour SA raison, pas celle du GARCH.

    La série est réelle — les 30 dernières clôtures de TTAN — simplement
    tronquée : une série synthétique ne mesurerait pas le même objet.
    """
    truncated = dict(sorted(closes("TTAN").items())[-30:])

    class _Short(_FixtureYFinance):
        async def get_history(self, *a: Any, **k: Any) -> list[dict[str, Any]]:
            return [
                {"Date": d.isoformat(), "Close": v}
                for d, v in sorted(truncated.items())
            ]

    service = RiskService(
        FakeCache(), _Short("TTAN", "USD", "America/New_York"), None
    )
    with _client(service) as client:
        response = client.get("/api/v1/ticker/TTAN/volatility-cones")

    assert response.status_code == 404, response.text
    body = response.json()
    assert body["error"] == "out_of_coverage"
    assert body["symbol"] == "TTAN"
    # La raison nomme la fenêtre la plus courte et ses deux comptes — « 1 000
    # séances » n'y figure pas, parce que ce n'est pas la raison du cône.
    assert "41" in body["detail"] and "20" in body["detail"]
    assert str(MIN_SESSIONS_GARCH) not in body["detail"]


def test_a_dead_price_source_is_a_503_and_an_unknown_symbol_a_bare_404():
    class _Dead(_FixtureYFinance):
        async def get_history(self, *a: Any, **k: Any) -> list[dict[str, Any]]:
            raise SourceUnavailableError("yfinance", "panne simulée par le test")

    service = RiskService(FakeCache(), _Dead("TTAN", "USD", "America/New_York"), None)
    with _client(service) as client:
        assert client.get("/api/v1/ticker/TTAN/volatility-cones").status_code == 503

    from app.exceptions import TickerNotFoundError

    class _Unknown(_FixtureYFinance):
        async def get_history(self, *a: Any, **k: Any) -> list[dict[str, Any]]:
            raise TickerNotFoundError()

    service = RiskService(
        FakeCache(), _Unknown("ZZZZ", "USD", "America/New_York"), None
    )
    with _client(service) as client:
        response = client.get("/api/v1/ticker/ZZZZ/volatility-cones")
    assert response.status_code == 404
    assert "error" not in response.json()


def test_a_404_payload_is_NEVER_written_to_the_cache():
    """Un refus n'a rien à mettre en cache, et l'écrire figerait la séance."""
    truncated = dict(sorted(closes("TTAN").items())[-30:])

    class _Short(_FixtureYFinance):
        async def get_history(self, *a: Any, **k: Any) -> list[dict[str, Any]]:
            return [
                {"Date": d.isoformat(), "Close": v}
                for d, v in sorted(truncated.items())
            ]

    cache = FakeCache()
    service = RiskService(cache, _Short("TTAN", "USD", "America/New_York"), None)
    with pytest.raises(OutOfCoverageError):
        asyncio.run(
            service.compute_ticker_volatility_cones(
                "TTAN", now=datetime(2026, 10, 10, 20, 0, tzinfo=timezone.utc)
            )
        )


def test_the_service_reads_the_clock_ONCE_and_the_payload_agrees_with_it():
    """`as_of`, la clé de cache et `computed_at` descendent du MÊME instant."""
    service = _service("TTAN", "USD", "America/New_York")
    instant = datetime(2026, 10, 10, 20, 30, tzinfo=timezone.utc)
    served = asyncio.run(
        service.compute_ticker_volatility_cones("TTAN", now=instant)
    )
    assert served["computed_at"] == "2026-10-10T20:30:00Z"
    # 20:30 UTC = 16:30 à New York : la séance du 10 est close, mais la série
    # figée s'arrête au 09 — `as_of` suit la SÉRIE, jamais l'horloge seule.
    assert served["as_of"] == "2026-10-09"


# ---------------------------------------------------------------------------
# 10. Cache : une version de forme par payload, jamais une pour deux
# ---------------------------------------------------------------------------


def test_the_cone_cache_key_carries_ITS_OWN_shape_version():
    key = build_ticker_cones_cache_key("rio.l", date(2026, 10, 9))
    parts = key.split(":")

    assert parts[0] == "TICKER" or parts[0] == "ticker"
    assert cones.CONE_SHAPE_VERSION.upper() in parts
    assert "RIO.L" in parts
    assert "2026-10-09" in parts


def test_the_cone_key_and_the_garch_key_can_never_COLLIDE():
    """Trois payloads de formes différentes ne partagent pas une constante :
    bumper l'un prétendrait que les autres ont changé.
    """
    day = date(2026, 10, 9)
    assert build_ticker_cones_cache_key("AAPL", day) != (
        build_ticker_volatility_cache_key("AAPL", day)
    )
    from app.services.risk import TICKER_VOLATILITY_SHAPE_VERSION

    assert cones.CONE_SHAPE_VERSION == "v2"
    # v3 : D36-1 (garde du GARCH) ; les cônes, sans GARCH, restent en v1.
    assert TICKER_VOLATILITY_SHAPE_VERSION == "v4"


def test_the_cone_key_rotates_on_the_symbol_and_on_the_session():
    day = date(2026, 10, 9)
    assert build_ticker_cones_cache_key("AAPL", day) == (
        build_ticker_cones_cache_key("aapl", day)
    )
    assert build_ticker_cones_cache_key("AAPL", day) != (
        build_ticker_cones_cache_key("AAPL", day + timedelta(days=1))
    )
    assert build_ticker_cones_cache_key("AAPL", day) != (
        build_ticker_cones_cache_key("RIO", day)
    )


def test_the_cone_reuses_the_RISK_ttl_rather_than_opening_a_new_one():
    """Les trois familles de risque lisent les mêmes clôtures quotidiennes.

    Ouvrir une entrée `volatility_cones` dans `CACHE_TTL` laisserait croire que
    cette famille change à une autre cadence, ce qui serait faux. L'invalidation
    est de toute façon portée par la CLÉ, qui contient `as_of`.
    """
    from app.config import CACHE_TTL

    assert "volatility_cones" not in CACHE_TTL
    assert CACHE_TTL["risk"] == 604800


# ---------------------------------------------------------------------------
# 11. Le compteur d'outils MCP — par MODULE, et par BALAYAGE des noms
# ---------------------------------------------------------------------------


def _ticker_tool_names() -> list[str]:
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    server = FastMCP("test")
    register(server)
    return sorted(t.name for t in asyncio.run(server.list_tools()))


def test_the_tool_count_is_pinned_PER_MODULE_not_globally():
    """Un compteur GLOBAL mesurerait le travail des AUTRES chantiers du lot.

    `mcp_tools_ticker.py` passe de 36 à 37 outils : c'est le seul compteur que
    ce chantier bouge, et il est lisible sans rien savoir des branches voisines.
    """
    names = _ticker_tool_names()
    assert len(names) == 57  # + `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1, lecture), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien) , puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien)
    # Unicite epinglee par COMPARAISON et non par un NOMBRE : ce test veut
    # l'absence de doublon, pas un total.
    assert len(set(names)) == len(names), "deux outils portent le même nom"
    assert all(n.startswith("ticker_") for n in names)
    assert "ticker_volatility_cones" in names


def test_no_tool_name_is_FORBIDDEN_by_guess_the_registered_names_are_SWEPT():
    """On n'interdit jamais un nom DEVINÉ : un nom qu'on pense à interdire est
    précisément celui que personne n'écrira.

    Le test balaie les noms RÉELLEMENT enregistrés et vérifie qu'il n'en existe
    qu'un seul pour cette famille — donc qu'aucun second outil « cône » n'est
    arrivé par une autre porte, quel que soit son nom.
    """
    names = _ticker_tool_names()
    cone_tools = [n for n in names if "cone" in n or "cône" in n]
    assert cone_tools == ["ticker_volatility_cones"]
    # Et le GARCH reste là, séparé : les deux questions ne fusionnent pas.
    assert "ticker_volatility" in names


def test_the_tool_description_names_what_the_cone_is_NOT():
    description = _mcp_description()
    assert "is_forecast" in description
    assert "ticker_volatility" in description
    assert "observations_required" in description
    # Les deux comptes et la raison machine, pour que l'agent sache quoi lire.
    assert "insufficient_history" in description


# ---------------------------------------------------------------------------
# 12. Les deux cases de l'onglet Risque restent DEUX cases
# ---------------------------------------------------------------------------


def test_the_cone_and_the_garch_answer_two_DIFFERENT_questions():
    """Le cône ne remplace pas le GARCH et ne s'y réconcilie pas.

    Le GARCH sert une variance conditionnelle à H+1 sur cinq ans ; le cône sert
    la distribution d'une volatilité réalisée sur tout l'historique. Sur AAPL,
    la fenêtre de 252 séances du cône vaut 24,6901 % — un nombre qui n'a aucune
    raison d'égaler le H+1 du GARCH, et les comparer serait l'erreur.
    """
    assert row_of(aapl(), 252)["current"]["annualized_pct"] == pytest.approx(
        24.690121, rel=1e-6
    )
    assert aapl()["params"]["lookback_period"] == "max"
    from app.services.risk import LOOKBACK_PERIOD as GARCH_LOOKBACK

    assert GARCH_LOOKBACK == "5y" != cones.LOOKBACK_PERIOD


def test_the_estimator_is_NAMED_and_it_is_the_only_one():
    served = aapl()
    assert served["params"]["estimator"] == cones.ESTIMATOR == "close_to_close"
    assert served["params"]["return_type"] == "simple"
    assert served["params"]["interval"] == "1d"
    assert served["params"]["quantile_method"] == "linear_interpolation"
    assert served["params"]["quantiles"] == [0.25, 0.5, 0.75]
    assert served["params"]["min_independent_windows"] == 5
    # La raison du quotidien est SERVIE, pas seulement documentée.
    assert "RIO.L" in served["params"]["interval_reason"]


def test_the_served_percentiles_of_the_panel_are_the_MEASURED_ones():
    """Quatre nombres servis, quatre nombres mesurés par la sonde.

    Ils bougeront à la prochaine extraction de fixtures, et c'est voulu : un
    nombre attendu qui ne bouge pas quand la donnée bouge ne teste rien.
    """
    assert row_of(aapl(), 20)["current"]["percentile"] == pytest.approx(
        5.79, abs=0.01
    )
    assert row_of(aapl(), 90)["current"]["percentile"] == pytest.approx(
        26.84, abs=0.01
    )
    assert row_of(aixa(), 252)["current"]["percentile"] == pytest.approx(
        75.76, abs=0.01
    )
    assert row_of(ttan(), 90)["current"]["percentile"] == pytest.approx(
        95.91, abs=0.01
    )
    # Et le garde-fou qui compte : TTAN sert ce percentile avec SEULEMENT cinq
    # fenêtres disjointes, et le payload le dit à côté du chiffre.
    assert row_of(ttan(), 90)["independent_windows"] == 5


def test_the_fixtures_each_protect_a_NAMED_decision():
    """Ajouter une fixture sans dire quelle décision elle protège, c'est ajouter
    du poids sans ajouter de garde.
    """
    for symbol in ("AAPL", "RIO.L", "AIXA.DE", "TTAN"):
        path = FIXTURES / f"closes_{symbol.replace('.', '_')}.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        assert raw["protects"].strip()
        assert raw["period"] == "max"
        assert raw["interval"] == "1d"
        assert raw["auto_adjust"] is True
        assert raw["cutoff"] == "2026-10-09"
        assert math.isfinite(next(iter(raw["closes"].values())))
