"""Le multiple COURANT se calcule sur la dernière séance CLOSE — hors réseau.

Décision : `docs/multiple-courant-cloture.md`.
Mesures : `docs/phase0/multiple-courant-cloture.md`.
Sonde : `scripts/measure_current_multiple_close.py`.

## Le défaut que ces tests verrouillent

`relative_valuation.capitalisation(..., at="latest")` prenait `closes[-1]`
**sans aucune bordure**. Ce n'est pas une date qui est servie, c'est un PRIX :
de lui découlent, en élasticité 1:1, la capitalisation et les trois multiples
COURANTS (P/E, P/FCF, P/B), donc leurs percentiles.

## Aucune donnée inventée, et c'est ce qui dicte la forme des tests

On ne fabrique **aucune** bougie partielle. La fixture `quality/market.json`
porte des clôtures RÉELLES ; il suffit de placer la BORNE à l'intérieur de la
série pour que les clôtures qui la suivent jouent exactement le rôle d'une
barre non close. `2025-09-24`, `2025-09-25` et `2025-09-26` sont trois
clôtures réelles d'AAPL : borner au 24 doit servir le 24, jamais le 26.

Les valeurs du panel de percentiles sont, elles, des chiffres **servis par la
production** le 2026-10-11 (`ticker_valuation_bands`), recopiés avec leur
provenance et jamais relus dans le module testé.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

from app.cache import Cache
from app.services import (
    quality,
    quality_scores,
    relative_valuation as rv,
    relative_value,
    xbrl_facts,
)

ROOT = Path(__file__).parent / "fixtures"
REL = 1e-12


@lru_cache(maxsize=None)
def _market_raw() -> dict[str, Any]:
    return json.loads((ROOT / "quality/market.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def _fundamentals(symbol: str) -> dict[str, Any]:
    facts = json.loads(
        (ROOT / f"quality/{symbol}.json").read_text(encoding="utf-8")
    )
    return xbrl_facts.extract_fundamentals(facts)


@lru_cache(maxsize=None)
def _market(symbol: str) -> dict[str, Any]:
    raw = _market_raw()[symbol]
    closes = quality._closes(raw["history"])
    return {
        "status": "loaded",
        "reason": None,
        "source": quality.PRICE_SOURCE,
        "price_series": quality.PRICE_SERIES,
        "quote_currency": raw["currency"],
        "history_start": closes[0][0],
        "history_end": closes[-1][0],
        "closes": closes,
        "splits": quality._splits(raw["splits"]),
    }


# Les trois dernières clôtures RÉELLES d'AAPL dans la fixture. Borner au 24
# fait des deux suivantes l'équivalent exact d'une barre non close.
LAST_CLOSED = date(2025, 9, 24)
AFTER_CUTOFF = date(2025, 9, 26)

# La RÉFÉRENCE « aucune borne ». Depuis ce lot, le défaut EST la garde : il
# n'existe plus de chemin non borné, donc l'ancien comportement se rejoue par
# une borne postérieure à toute la série. Une date et pas `None` — `None`
# voudrait dire « la règle », c'est-à-dire l'inverse.
NO_BOUND = date(2099, 1, 1)


def _closes() -> dict[date, float]:
    return {
        date.fromisoformat(str(d)[:10]): float(c)
        for d, c in _market("AAPL")["closes"]
    }


def _bands(until: date = NO_BOUND) -> dict[str, Any]:
    return rv.compute_valuation_bands(
        _fundamentals("AAPL"), _market("AAPL"), until=until
    )


# ---------------------------------------------------------------------------
# 1. La garde : le prix courant est celui de la dernière séance CLOSE
# ---------------------------------------------------------------------------


def test_the_current_price_is_the_last_CLOSED_session_not_the_bar_after_it():
    """La clôture du 26 existe dans la série et ne doit PAS être servie."""
    closes = _closes()
    assert closes[LAST_CLOSED] != closes[AFTER_CUTOFF]  # la borne change bien

    served = _bands(until=LAST_CLOSED)["current"]["market_value_of_equity"]
    assert served["price_date"] == LAST_CLOSED.isoformat()
    assert served["price_close_split_adjusted"] == pytest.approx(
        closes[LAST_CLOSED], rel=REL
    )


def test_the_unbounded_series_served_the_bar_after_the_cutoff():
    """Sans borne, c'est la dernière ligne de la série qui sort — le défaut."""
    served = _bands(until=NO_BOUND)["current"]["market_value_of_equity"]
    assert served["price_date"] == AFTER_CUTOFF.isoformat()


def test_the_payload_dates_what_it_SERVED_and_the_source_header_stays_apart():
    """`price_date` dit ce qui a été CHOISI, `history_end` ce que la source A.

    Le décalage devient LISIBLE au lieu d'être masqué : c'est la raison pour
    laquelle `history_end` n'est pas borné (cf. le document de décision).
    """
    served = _bands(until=LAST_CLOSED)
    assert served["market_data"]["history_end"] == AFTER_CUTOFF.isoformat()
    assert served["as_of"] == LAST_CLOSED.isoformat()
    assert served["current"]["market_value_of_equity"]["price_date"] == (
        LAST_CLOSED.isoformat()
    )


def test_the_cutoff_is_the_NEW_YORK_session_not_the_calendar_rule_of_162():
    """Les deux règles existent, elles ne sont PAS interchangeables.

    `watchlist.session_cutoff` (#162) retire toute séance datée du jour UTC.
    Sur une ligne US les deux règles coïncident la plupart du temps — et c'est
    pour ça qu'il faut l'instant où elles diffèrent : entre **16:00 ET** et
    **00:00 UTC**, soit 4 h en heure d'été, la clôture US est close pour
    New York et pas encore pour le calendrier. La règle calendaire coûterait
    ce retard-là à chaque séance.
    """
    from app.services.risk import last_closed_session_date
    from app.services.watchlist import session_cutoff

    # 21:00 UTC = 17:00 ET : la séance US est CLOSE.
    after_close = datetime(2026, 10, 9, 21, 0, tzinfo=timezone.utc)
    assert rv.price_cutoff(after_close) == date(2026, 10, 9)
    assert rv.price_cutoff(after_close) == last_closed_session_date(after_close)
    assert session_cutoff(after_close) == date(2026, 10, 8)
    assert rv.price_cutoff(after_close) != session_cutoff(after_close)

    # 10:30 UTC = 06:30 ET : la séance n'a pas commencé, les deux coïncident.
    before_open = datetime(2026, 10, 9, 10, 30, tzinfo=timezone.utc)
    assert rv.price_cutoff(before_open) == session_cutoff(before_open)
    assert rv.price_cutoff() == last_closed_session_date()


def test_the_default_IS_the_guard_and_capitalisation_APPLIES_it():
    """Un appelant qui ne passe rien obtient la règle, jamais « pas de borne ».

    Même forme que `watchlist.parse_closes(rows, until=None)` depuis #162 : le
    défaut EST la garde. On le prouve en détournant l'horloge, pas en
    comparant deux dates — un défaut à « aucune borne » passerait l'un et pas
    l'autre.
    """
    real = rv.price_cutoff
    rv.price_cutoff = lambda now=None: LAST_CLOSED  # type: ignore[assignment]
    try:
        served = rv.compute_valuation_bands(
            _fundamentals("AAPL"), _market("AAPL")
        )
        peers = rv.current_multiples(_fundamentals("AAPL"), _market("AAPL"))
        bounded = rv.compute_valuation_bands(
            _fundamentals("AAPL"), _market("AAPL"), until=LAST_CLOSED
        )
    finally:
        rv.price_cutoff = real  # type: ignore[assignment]

    assert served["current"]["market_value_of_equity"]["price_date"] == (
        LAST_CLOSED.isoformat()
    )
    assert served["price_basis"]["price_cutoff"] == LAST_CLOSED.isoformat()
    # `/relative-valuation` passe par `current_multiples` : même défaut.
    for name in ("pe", "pfcf", "pb"):
        assert peers[name] == pytest.approx(
            bounded["current"]["multiples"][name]["value"], rel=REL
        ), name


def test_a_cutoff_before_the_whole_series_yields_null_and_names_why():
    """`null` honnête, jamais la première clôture connue par défaut."""
    spot, reason = rv.capitalisation(
        rv._Series(_fundamentals("AAPL")),
        2025,
        rv.SHARES_END,
        rv.normalise_market(_market("AAPL")),
        "USD",
        at="latest",
        until=date(1990, 1, 1),
    )
    assert spot is None
    assert reason == rv.NO_CLOSED_SESSION


# ---------------------------------------------------------------------------
# 2. L'élasticité 1:1 — pourquoi le prix n'est PAS un détail d'en-tête
# ---------------------------------------------------------------------------


def test_the_price_moves_the_capitalisation_and_THREE_multiples_1_to_1():
    """Un prix faux de x % rend la capitalisation et TROIS multiples faux de x %.

    TROIS et pas quatre, et la nuance est une mesure : `ev_ebitda` croise une
    valeur d'ENTREPRISE, donc l'écart y est ABSORBÉ par la dette nette. Son EV
    bouge bien 1:1 en MONTANT, son multiple non.
    """
    closes = _closes()
    ratio = closes[AFTER_CUTOFF] / closes[LAST_CLOSED]

    bounded = _bands(until=LAST_CLOSED)["current"]
    unbounded = _bands(until=NO_BOUND)["current"]

    assert unbounded["market_value_of_equity"]["value"] == pytest.approx(
        bounded["market_value_of_equity"]["value"] * ratio, rel=REL
    )

    one_to_one = 0
    for name in ("pe", "pfcf", "pb"):
        low = bounded["multiples"][name]["value"]
        high = unbounded["multiples"][name]["value"]
        assert low is not None and high is not None, name
        assert high == pytest.approx(low * ratio, rel=REL), name
        one_to_one += 1
    assert one_to_one == 3

    # `ev_ebitda` : l'ÉCART de capitalisation passe intégralement dans l'EV…
    delta_cap = (
        unbounded["market_value_of_equity"]["value"]
        - bounded["market_value_of_equity"]["value"]
    )
    low_ev = bounded["multiples"]["ev_ebitda"]
    high_ev = unbounded["multiples"]["ev_ebitda"]
    assert high_ev["enterprise_value"] - low_ev["enterprise_value"] == (
        pytest.approx(delta_cap, rel=REL)
    )
    # … et le multiple bouge donc MOINS que 1:1, sans jamais rester immobile.
    assert low_ev["value"] < high_ev["value"] < low_ev["value"] * ratio


# ---------------------------------------------------------------------------
# 3. CE QUI NE BOUGE PAS — et chaque immobilité est une mesure
# ---------------------------------------------------------------------------


def test_under_the_REAL_rule_the_whole_payload_is_unchanged_on_this_fixture():
    """La règle réelle (séance close de New York) ne déplace RIEN ici.

    Les clôtures de la fixture s'arrêtent au 2025-09-26, soit plus d'un an
    avant la borne du jour. **C'est la mesure qui décide du sort de
    `tests/test_relative_valuation.py:516`** : sa fixture ne tombe PAS, parce
    qu'elle n'a aucune ligne postérieure à la borne. Un test littéral peut
    donc survivre à un changement qui aurait dû le déplacer — l'inverse de la
    leçon de `tests/test_portfolio_dca.py:490`, et aussi peu rassurant.
    """
    assert max(_closes()) < rv.price_cutoff()
    real, unbounded = _bands(until=rv.price_cutoff()), _bands(until=NO_BOUND)
    # `price_cutoff` est le SEUL champ qui doit différer : c'est la date de la
    # borne, pas un résultat de calcul.
    assert real["price_basis"].pop("price_cutoff") == rv.price_cutoff().isoformat()
    assert unbounded["price_basis"].pop("price_cutoff") == NO_BOUND.isoformat()
    assert real == unbounded


def test_the_bound_applies_to_BOTH_branches_and_that_is_the_invariant():
    """Aucune clôture postérieure à la borne n'entre dans AUCUNE capitalisation.

    Mesure faite en chemin, et contraire au brief : la branche
    `fiscal_year_end` **peut** elle aussi choisir la dernière ligne de la
    série. Dans cette fixture la fin d'exercice AAPL 2025 vaut `2025-09-27` et
    la série s'arrête au 26, donc `bisect_right` retombe sur `closes[-1]` à 1
    jour près (`PRICE_MAX_GAP_DAYS` en autorise 7).

    En production ce chemin est inatteignable — une fin d'exercice vient d'un
    rapport DÉPOSÉ, donc datée de plusieurs mois — mais on ne s'appuie pas sur
    cette circonstance : la borne couvre les deux branches, et c'est pour ça
    que ce test peut l'observer.
    """
    bounded = _bands(until=LAST_CLOSED)
    for row in bounded["history"]:
        mv = row["market_value_of_equity"]
        if mv is None:
            continue
        assert date.fromisoformat(mv["price_date"]) <= LAST_CLOSED, row["year"]
    # Et la preuve que ce n'est pas une immobilité : le point 2025 bouge.
    unbounded = _bands(until=NO_BOUND)
    assert (
        bounded["history"][0]["market_value_of_equity"]["price_date"]
        != unbounded["history"][0]["market_value_of_equity"]["price_date"]
    )


def test_shareholder_returns_never_ASKS_for_the_latest_close():
    """`/shareholder-returns` ne croise AUCUN prix courant — mesure structurelle.

    Le brief de ce chantier la comptait parmi les deux routes affectées. Elle
    ne l'est pas : toutes ses capitalisations sont `at="fiscal_year_end"`. On
    le prouve en observant les appels, pas en comparant deux payloads — une
    égalité de payloads ne dirait pas POURQUOI.
    """
    seen: list[str] = []
    real = rv.capitalisation

    def spy(*args: Any, **kwargs: Any):
        seen.append(kwargs.get("at", "fiscal_year_end"))
        return real(*args, **kwargs)

    rv.capitalisation = spy  # type: ignore[assignment]
    try:
        rv.compute_shareholder_returns(_fundamentals("AAPL"), _market("AAPL"))
    finally:
        rv.capitalisation = real  # type: ignore[assignment]

    assert seen
    assert set(seen) == {"fiscal_year_end"}


def test_the_altman_Z_can_never_pick_a_bar_dated_after_the_fiscal_year_end():
    """`/ticker/quality` ne voit bouger que `history_end`, jamais un score.

    `quality_scores.market_value_of_equity` borne par `bisect_right` sur la
    FIN D'EXERCICE : une barre postérieure n'est pas candidate, et un écart de
    plus de `PRICE_MAX_GAP_DAYS` la refuse en plus. Aucune ligne de ce lot ne
    touche ce chemin, et ce test est la mesure qui le dit.
    """
    series = quality_scores._Series(_fundamentals("AAPL"))
    market = rv.normalise_market(_market("AAPL"))
    for year, period_end in ((2024, "2024-09-28"), (2023, "2023-09-30")):
        mv, reason = quality_scores.market_value_of_equity(
            series, year, period_end, market, "USD"
        )
        assert reason is None, (year, reason)
        assert mv is not None, year
        assert date.fromisoformat(mv["price_date"]) <= date.fromisoformat(
            period_end
        ), year
        assert mv["price_date"] != AFTER_CUTOFF.isoformat(), year


# ---------------------------------------------------------------------------
# 4. LE PERCENTILE EST UN BORD ACTIF SUR LE PANEL MESURÉ — 3 sur 14
# ---------------------------------------------------------------------------
#
# Panel NOMMÉ et DIMENSIONNÉ : les CINQ lignes US de la watchlist (MPWR, RS,
# ARDX, KEX, TTAN), relevées en production le 2026-10-11 par l'outil MCP
# `ticker_valuation_bands`, avec `years` portant TOUTE l'histoire servie.
# **14 multiples y portent un percentile servi.**
#
# TROIS d'entre eux changent de percentile pour un mouvement de prix PLUS
# PETIT que l'amplitude intraséance RÉELLE, de même SIGNE, mesurée sur la même
# ligne les 5 séances du 05 au 09/10/2026. Le percentile n'est donc PAS un
# bord seulement conditionnel, contrairement à ce qu'une mesure sur le seul
# P/E de MPWR laissait croire.
#
# Les valeurs sont celles que la production a servies ; le tableau complet et
# ses onze lignes conditionnelles vivent dans
# `scripts/measure_current_multiple_close.py percentile`.

ACTIVE = {
    # (symbole, multiple) : (courant, pct servi, barre voisine, pct après,
    #                        amplitude intraséance de même signe)
    ("ARDX", "pb"): (4.800705103289313, 50.0, 4.8020158161946815, 58.3, 1.687),
    ("KEX", "pe"): (21.53637585350101, 73.3, 21.53403711135524, 66.7, -1.340),
    ("MPWR", "pfcf"): (
        99.62849611776134, 93.8, 101.15462502277016, 100.0, 3.077
    ),
}

# Un bord CONDITIONNEL du même panel, pour que les deux faits cohabitent dans
# le même test : le P/E de MPWR demande −5,56 % pour quitter 100.
MPWR_PE = (106.79521113239672, 100.85556749699232, -2.826)


def test_three_of_the_fourteen_percentiles_are_ACTIVE_borders():
    """Le seuil est franchi par l'amplitude réelle, de même signe."""
    for (symbol, name), (current, _, neighbour, _, amplitude) in ACTIVE.items():
        threshold = (neighbour / current - 1.0) * 100.0
        assert threshold * amplitude > 0, (symbol, name)  # même signe
        assert abs(threshold) < abs(amplitude), (symbol, name)


def test_crossing_the_threshold_MOVES_the_served_percentile():
    """Et le percentile d'après est celui que la distribution impose."""
    for (symbol, name), (current, served, neighbour, after, _) in ACTIVE.items():
        # On ne recopie pas la distribution : deux points suffisent à montrer
        # le basculement, puisque `percentile_of` ne compare que des rangs. Le
        # test est AGNOSTIQUE au sens — ARDX et MPWR basculent vers le haut,
        # KEX vers le bas.
        low, high = sorted((current, neighbour))
        assert rv.percentile_of([low, high], low) == 50.0, (symbol, name)
        assert rv.percentile_of([low, high], high) == 100.0, (symbol, name)
        assert served != after, (symbol, name)


def test_the_mpwr_pe_is_a_CONDITIONAL_border_and_the_two_facts_coexist():
    """−5,56 % pour quitter 100 : non franchi sur les 5 séances mesurées.

    Les deux faits tiennent ensemble — un percentile peut être conditionnel
    sur un multiple et actif sur un autre DU MÊME ÉMETTEUR (`MPWR` `pe` contre
    `MPWR` `pfcf`). Généraliser l'un des deux serait faux. Ce qui le décide
    n'est pas la volatilité, c'est la DISTANCE à la barre voisine.
    """
    current, neighbour, amplitude = MPWR_PE
    threshold = (neighbour / current - 1.0) * 100.0
    assert threshold == pytest.approx(-5.5617, abs=5e-4)
    assert abs(threshold) > abs(amplitude)
    # Et sur le même émetteur, `pfcf` est actif :
    assert ("MPWR", "pfcf") in ACTIVE


# ---------------------------------------------------------------------------
# 5. CE QUI EST SERVI : la règle est NOMMÉE, et sans aucun verdict
# ---------------------------------------------------------------------------


def test_the_served_price_basis_NAMES_the_boundary_and_its_cutoff():
    """Un lecteur de l'API n'a pas à ouvrir le dépôt pour savoir sur quoi il lit."""
    basis = _bands(until=LAST_CLOSED)["price_basis"]
    assert basis["session_boundary"] == rv.SESSION_BOUNDARY
    assert basis["price_cutoff"] == LAST_CLOSED.isoformat()


def test_the_boundary_is_named_on_the_two_payloads_that_serve_price_basis():
    f, m = _fundamentals("AAPL"), _market("AAPL")
    returns = rv.compute_shareholder_returns(f, m, until=LAST_CLOSED)
    bands = rv.compute_valuation_bands(f, m, until=LAST_CLOSED)
    for payload in (returns, bands):
        assert payload["price_basis"]["session_boundary"] == rv.SESSION_BOUNDARY
        assert payload["price_basis"]["price_cutoff"] == LAST_CLOSED.isoformat()


_VERDICT_WORDS = re.compile(
    r"cher|bon march|surévalu|sous-évalu|detresse|détresse|manipulat|"
    r"fiable|suspect|anormal|aberrant|risqu|sain|mauvais|bon\b",
    re.IGNORECASE,
)


def test_no_verdict_in_the_texts_this_lot_serves():
    """Zéro mot de jugement dans les chaînes neuves servies."""
    for text in (rv.SESSION_BOUNDARY, rv.NO_CLOSED_SESSION):
        assert not _VERDICT_WORDS.search(text), text


# ---------------------------------------------------------------------------
# 6. LE CACHE : le contenu servi change, donc les deux versions bougent
# ---------------------------------------------------------------------------


def test_both_cache_versions_left_the_value_that_shipped_the_unbounded_price():
    """On épingle l'INTENTION, pas le numéro (`test_portfolio_dca.py:490`).

    `v2` est la valeur sous laquelle le prix NON BORNÉ a été servi. Les deux
    payloads sont cachés 24 h et leur clé ne porte AUCUNE date de séance : sans
    bump, un ticker déjà chaud aurait servi l'ancien prix pendant tout le TTL.
    C'est la leçon #158 -> #159, payée une fois.
    """
    assert relative_value.RELATIVE_VALUATION_CACHE_VERSION != "v2"
    assert relative_value.PEERS_CACHE_VERSION != "v2"
    for constant in (
        relative_value.RELATIVE_VALUATION_CACHE_VERSION,
        relative_value.PEERS_CACHE_VERSION,
    ):
        assert re.fullmatch(r"v[0-9]+", constant), constant


def test_the_two_cache_keys_carry_their_shape_version():
    core = Cache.build_key(
        "relative_valuation", "MPWR",
        relative_value.RELATIVE_VALUATION_CACHE_VERSION,
    )
    peers = Cache.build_key(
        "relative_valuation_peers", "MPWR", relative_value.PEERS_CACHE_VERSION
    )
    assert relative_value.RELATIVE_VALUATION_CACHE_VERSION.upper() in core
    assert relative_value.PEERS_CACHE_VERSION.upper() in peers
    # Et la mesure qui justifie le bump : AUCUNE des deux clés ne porte de
    # date de séance, contrairement à `portfolio:risk` et `ticker:volatility`.
    assert rv.price_cutoff().isoformat() not in core
    assert rv.price_cutoff().isoformat() not in peers
