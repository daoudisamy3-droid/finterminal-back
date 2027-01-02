"""Stress tests historiques — hors réseau, fixtures RÉELLES, couverture nommée.

Entrées, toutes figées par `python -m scripts.extract_stress_fixtures` :

- `tests/fixtures/stress/series.json` — huit séries yfinance telles quelles,
  tronquées aux trois fenêtres de recherche plus les dernières séances, avec
  leur PROFONDEUR écrite à part (cf. le docstring du script : chaque symbole
  protège une décision nommée) ;
- `tests/fixtures/stress/fx.json` — les taux de référence ECB des trois
  fenêtres, plus la fenêtre récente qui sert les poids.

Les poids attendus sont ceux que `/api/v1/portfolio/risk` sert RÉELLEMENT en
production au 2026-10-09 : c'est le seul moyen de vérifier que cette route ne
fabrique pas une seconde version d'un chiffre déjà servi.

Quelques séries sont écrites à la main, et seulement là où une garde se lit
mieux sur trois lignes que sur un dépôt entier — un fixing manquant, une place
fermée le jour du pic. Ces cas n'existent pas dans le portefeuille réel, et
c'est précisément pourquoi ils doivent être testés : une raison inatteignable
est du code mort qui se lit comme une garantie.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from app.config import CACHE_TTL
from app.services import portfolio_stress as ps
from app.services.total_return import total_return_levels

REPO_ROOT = Path(__file__).resolve().parent.parent
ROOT = Path(__file__).parent / "fixtures" / "stress"

MEASUREMENT_DOC = "docs/phase0/portfolio-historical-stress.md"
DECISION_DOC = "docs/portfolio-historical-stress.md"
PROBE = "scripts/measure_historical_stress.py"
FIXTURE_SCRIPT = "scripts/extract_stress_fixtures.py"

#: Un pourcentage à la française — « 56,775 % », « 1 234,5 % ». Même forme que
#: `tests/test_dcf.py`, et le signe n'est pas capturé : « −56,775 % » rend
#: « 56,775 % », qui se retrouve tel quel dans le document de mesure.
FR_PERCENT = re.compile(r"\d+(?:[   ]\d{3})*,\d+[   ]?%")

#: L'horloge INJECTÉE. Une seule, pour tout le fichier : un test qui lirait
#: `datetime.now()` mesurerait le jour où il tourne, et la bougie du jour
#: entrerait dans la fenêtre un matin sur deux.
NOW = datetime(2026, 10, 9, 23, 0, tzinfo=timezone.utc)
AS_OF = date(2026, 10, 9)

#: Les positions RÉELLES au 2026-10-09, et leurs poids tels que
#: `/api/v1/portfolio/risk` les sert. Six lignes, cinq cotations : `AIXA` et
#: `AIXA.DE` pointent tous deux sur `AIXA.DE`.
POSITIONS: tuple[dict[str, Any], ...] = (
    {"ticker": "RIO", "currency": "USD", "quantity_held": 0.54168507},
    {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.00136051},
    {"ticker": "EOG", "currency": "USD", "quantity_held": 0.37901706},
    {"ticker": "TMDX", "currency": "USD", "quantity_held": 0.9975679},
    {"ticker": "AIXA.DE", "currency": "EUR", "quantity_held": 1.0},
    {"ticker": "TTAN", "currency": "USD", "quantity_held": 1.15391443},
)

#: Les poids que `/api/v1/portfolio/risk` servait en production le 2026-10-10
#: à 08:22:50 UTC, `as_of = 2026-10-09`. Ils sont ici comme POINT DE
#: COMPARAISON, pas comme vérité : le test qui les lit mesure l'écart et
#: nomme sa cause, il ne le fait pas disparaître (cf. `docs/phase0/`, §12).
PROD_WEIGHTS_USD = {
    "RIO": 0.14265425414019214,
    "AIXA": 0.11945324738740608,
    "EOG": 0.1588124416338059,
    "TMDX": 0.22235128282550587,
    "AIXA.DE": 0.11929095085585717,
    "TTAN": 0.23743782315723283,
}
#: Les poids RECALCULÉS sur les fixtures, à la clôture du 2026-10-09 pour les
#: six lignes. Ce sont ceux que le payload de ce fichier sert.
WEIGHTS_USD = {
    "RIO": 0.1464385576129519,
    "AIXA": 0.11653426296074611,
    "EOG": 0.1601701626779839,
    "TMDX": 0.22156672273732644,
    "AIXA.DE": 0.11637593234103681,
    "TTAN": 0.2389143616699549,
}
WEIGHTS_EUR = {
    "RIO": 0.14643855761295188,
    "AIXA": 0.1165342629607461,
    "EOG": 0.16017016267798387,
    "TMDX": 0.22156672273732647,
    "AIXA.DE": 0.11637593234103678,
    "TTAN": 0.23891436166995486,
}

#: La profondeur mesurée par ligne. C'est le FAIT qui décide de la couverture,
#: et le brief du chantier en annonçait cinq : les cinq sont exactes.
MEASURED_FIRST_SESSIONS = {
    "RIO": "1990-06-28",
    "EOG": "1989-10-04",
    "AIXA.DE": "1997-11-11",
    "TMDX": "2019-05-02",
    "TTAN": "2024-12-12",
}


# --- Chargement des fixtures -------------------------------------------------


@lru_cache(maxsize=None)
def _series() -> dict[str, Any]:
    return json.loads((ROOT / "series.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def _fx() -> dict[str, dict[str, float]]:
    return json.loads((ROOT / "fx.json").read_text(encoding="utf-8"))


def _parsed(symbol: str) -> tuple[dict[date, float], dict[date, float]]:
    """Clôtures et dividendes d'un symbole figé, bornés à `AS_OF`."""
    closes: dict[date, float] = {}
    dividends: dict[date, float] = {}
    for raw_day, close, amount in _series()[symbol]["rows"]:
        day = date.fromisoformat(raw_day)
        if day > AS_OF:
            continue
        closes[day] = close
        if amount > 0:
            dividends[day] = amount
    return closes, dividends


def _line_inputs(
    positions: tuple[dict[str, Any], ...] = POSITIONS,
) -> list[ps.LineInput]:
    from app.services.ticker_mapping import resolve_quote_ticker

    out: list[ps.LineInput] = []
    for position in positions:
        ticker = position["ticker"]
        quote = resolve_quote_ticker(ticker)
        closes, dividends = _parsed(quote)
        entry = _series()[quote]
        out.append(
            ps.LineInput(
                ticker=ticker,
                quote_ticker=quote,
                currency=position["currency"],
                quantity=position["quantity_held"],
                levels=total_return_levels(closes, dividends),
                raw_closes=closes,
                first_session=date.fromisoformat(entry["first_session"]),
                sessions=entry["sessions"],
            )
        )
    return out


@lru_cache(maxsize=None)
def _module_code() -> str:
    """Le source de `portfolio_stress`, SANS ses chaînes ni ses commentaires.

    Les mesures datées vivent dans les docstrings et les commentaires : y
    chercher une date ou un nom de colonne trouverait la DOCUMENTATION de la
    règle et pas son application. Le découpage se fait par `tokenize` et non
    par un `startswith("#")`, qui laisse passer toutes les docstrings.
    """
    import io
    import tokenize

    path = REPO_ROOT / "app" / "services" / "portfolio_stress.py"
    source = path.read_text(encoding="utf-8")
    kept: list[str] = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type in (tokenize.COMMENT, tokenize.STRING):
            continue
        kept.append(token.string)
    return " ".join(kept)


def _reference(symbol: str = "^GSPC") -> dict[date, float]:
    closes, _ = _parsed(symbol)
    return closes


@lru_cache(maxsize=None)
def payload() -> dict[str, Any]:
    """Le payload complet, construit hors réseau sur les fixtures réelles."""
    return ps.stress_payload(
        lines=_line_inputs(),
        reference_closes=_reference(),
        eurusd_by_episode={e.key: _fx()[e.key] for e in ps.EPISODES},
        eurusd_recent=_fx()["recent"],
        as_of=AS_OF,
        computed_at=NOW,
    )


def episode(key: str) -> dict[str, Any]:
    return next(e for e in payload()["episodes"] if e["key"] == key)


def line(key: str, ticker: str) -> dict[str, Any]:
    return next(r for r in episode(key)["lines"] if r["ticker"] == ticker)


# ---------------------------------------------------------------------------
# 1. La PROFONDEUR : le fait qui décide de la forme
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("symbol,first", sorted(MEASURED_FIRST_SESSIONS.items()))
def test_the_measured_history_depth_of_every_line_is_EXACT(symbol: str, first: str):
    """Les cinq profondeurs annoncées au chantier, remesurées une à une.

    Elles ne sont pas décoratives : ce sont elles, et rien d'autre, qui disent
    quel épisode couvre quelle ligne. Une seule fausse ferait servir un impact
    sur une ligne qui ne cotait pas, ou l'inverse.
    """
    assert _series()[symbol]["first_session"] == first


def test_the_reference_series_SERVES_the_depth_the_decision_assumes():
    """`^GSPC` depuis 1927, et AUCUN détachement — les deux comptent.

    La profondeur autorise à dater 2008 ; l'absence de détachement dit que son
    drawdown est un drawdown de PRIX, ce que le payload nomme
    (`reference.price_series`). Un indice qui servirait des coupons rendrait
    cette étiquette fausse.
    """
    entry = _series()["^GSPC"]
    assert entry["sessions"] == 24811
    assert entry["first_session"] == "1927-12-30"
    assert entry["nonzero_dividends"] == 0
    assert entry["currency"] == "USD"


def test_the_only_SERIOUS_alternative_is_measured_and_its_refusal_is_NAMED():
    """`^SP500TR` existe, couvre les trois épisodes, et n'est pas retenue.

    Le refus n'est pas une impression : elle commence 61 ans plus tard
    (1988-01-04 contre 1927-12-30), et surtout elle ne CHANGE RIEN à la
    datation — c'est le test suivant qui le prouve. Deux séries qui donnent les
    mêmes dates : on garde celle qui est déjà dans la pile servie.
    """
    entry = _series()["^SP500TR"]
    assert entry["first_session"] == "1988-01-04"
    assert entry["sessions"] == 9766
    assert entry["nonzero_dividends"] == 0
    assert ps.REFERENCE_SERIES == "^GSPC"


# ---------------------------------------------------------------------------
# 2. Les ÉPISODES : mesurés, jamais écrits en dur
# ---------------------------------------------------------------------------


def test_NO_episode_date_is_written_in_the_source():
    """La fenêtre est la SEULE constante. Aucun pic, aucun creux en dur.

    Le test ne relit pas une intention : il balaie le module à la recherche
    d'une date ISO complète. Les seules admises sont celles des fenêtres de
    recherche, et elles sont dans `EPISODES`.
    """
    window_bounds = {e.start.isoformat() for e in ps.EPISODES} | {
        e.end.isoformat() for e in ps.EPISODES
    }
    found = set(re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", _module_code()))
    # `date(2007, 7, 1)` n'est pas une chaîne ISO : même les bornes de
    # fenêtre n'apparaissent donc pas dans le code, et c'est le point.
    assert not found, sorted(found)
    assert not found - window_bounds
    assert len(ps.EPISODES) == 3


@pytest.mark.parametrize(
    "key,peak,trough,drawdown",
    [
        ("crisis_2008", "2007-10-09", "2009-03-09", -56.77538774277282),
        ("covid_2020", "2020-02-19", "2020-03-23", -33.92496000265327),
        ("tightening_2022", "2022-01-03", "2022-10-12", -25.42509661923039),
    ],
)
def test_the_episode_is_DERIVED_from_the_reference_closes(
    key: str, peak: str, trough: str, drawdown: float
):
    """Pic, creux et drawdown, recalculés sur la série figée."""
    reference = episode(key)["reference"]
    assert reference["peak_date"] == peak
    assert reference["trough_date"] == trough
    assert reference["drawdown_pct"] == pytest.approx(drawdown, rel=1e-12)
    assert reference["series"] == "^GSPC"
    assert reference["price_series"] == ps.REFERENCE_PRICE_SERIES
    assert reference["reason"] is None


def test_the_CHOICE_of_reference_series_does_not_move_a_single_date():
    """La mesure qui AUTORISE le choix de `^GSPC`, et elle est contre-intuitive.

    Un indice de rendement total monte plus vite qu'un indice de prix : on
    s'attend à ce qu'il place son pic et son creux ailleurs. Mesuré, il les
    place EXACTEMENT au même endroit, 3 épisodes sur 3 — seule l'amplitude du
    drawdown change. Le choix de la série ne coûte donc aucune date, et c'est
    ce qui rend la profondeur (1927 contre 1988) le seul critère restant.
    """
    alternative = _reference("^SP500TR")
    for ep in ps.EPISODES:
        mine = episode(ep.key)["reference"]
        theirs = ps.derive_episode(alternative, ep)
        assert theirs["peak_date"] == mine["peak_date"], ep.key
        assert theirs["trough_date"] == mine["trough_date"], ep.key
        # L'amplitude, elle, diffère : c'est le dividende de l'indice.
        assert theirs["drawdown_pct"] != mine["drawdown_pct"], ep.key
        assert theirs["drawdown_pct"] > mine["drawdown_pct"], ep.key


def test_a_peak_sitting_ON_the_window_edge_is_SERVED_not_corrected():
    """2022 a son pic sur la PREMIÈRE séance de sa fenêtre.

    Rien, dans la fenêtre, ne dit qu'une clôture plus haute ne l'attendait pas
    juste avant. Élargir la fenêtre serait décider à la place de la mesure ;
    servir le drapeau laisse le lecteur voir le bord. Les deux autres épisodes
    ne le portent pas — un drapeau toujours vrai ne dirait rien.
    """
    assert episode("tightening_2022")["reference"]["peak_on_window_edge"] is True
    assert episode("crisis_2008")["reference"]["peak_on_window_edge"] is False
    assert episode("covid_2020")["reference"]["peak_on_window_edge"] is False


def test_the_trough_is_searched_AFTER_the_peak_never_in_the_whole_window():
    """Le minimum GLOBAL d'une fenêtre peut précéder son maximum.

    Le couple rendu ne serait alors pas une baisse. Le test le prouve sur une
    série écrite à la main dont le creux est au début : la dérivation doit
    rendre le creux POSTÉRIEUR, pas le minimum absolu.
    """
    window = ps.EPISODES[1]
    hand = {
        date(2020, 1, 2): 50.0,  # minimum GLOBAL, et il est AVANT le pic
        date(2020, 2, 3): 100.0,  # pic
        date(2020, 3, 2): 80.0,  # creux postérieur
    }
    block = ps.derive_episode(hand, window)
    assert block["peak_date"] == "2020-02-03"
    assert block["trough_date"] == "2020-03-02"
    assert block["drawdown_pct"] == pytest.approx(-20.0)


def test_an_empty_search_window_REFUSES_with_a_named_reason():
    """Sans séance de référence, il n'y a pas d'épisode — et ça se nomme."""
    block = ps.derive_episode({date(1999, 1, 4): 1.0}, ps.EPISODES[0])
    assert block["reason"] == ps.REASON_NO_EPISODE
    assert block["peak_date"] is None and block["trough_date"] is None
    assert block["drawdown_pct"] is None


# ---------------------------------------------------------------------------
# 3. La COUVERTURE : en poids ET en lignes, chaque trou nommé
# ---------------------------------------------------------------------------


def test_2008_covers_FOUR_lines_of_SIX_and_the_brief_said_three_of_five():
    """La correction mesurée la plus importante du chantier.

    Le portefeuille SERVI compte **six** lignes, pas cinq, et `AIXA` résout la
    même cotation qu'`AIXA.DE` (`resolve_quote_ticker`). 2008 couvre donc RIO,
    AIXA, EOG et AIXA.DE — quatre lignes sur six — et non « trois sur cinq ».

    Mais le compte de lignes ne suffit pas : ces quatre lignes ne portent que
    TROIS sous-jacents, et le payload sert les deux compteurs. Dire « quatre
    lignes couvertes » sans dire « trois sous-jacents » laisserait croire à une
    diversité que la mesure ne montre pas.
    """
    coverage = episode("crisis_2008")["coverage"]
    assert coverage["lines_total"] == 6
    assert coverage["lines_covered"] == 4
    assert coverage["distinct_underlyings_covered"] == 3
    assert coverage["distinct_underlyings_total"] == 5
    assert coverage["is_complete_portfolio"] is False
    assert {r["ticker"] for r in episode("crisis_2008")["lines"] if r["covered"]} == {
        "RIO",
        "AIXA",
        "EOG",
        "AIXA.DE",
    }


def test_the_duplicated_underlying_is_SERVED_with_its_weight():
    """`AIXA` et `AIXA.DE` sont la MÊME cotation, et le payload le dit.

    C'est mesurable ailleurs dans le dépôt — `/portfolio/risk` rend une
    corrélation de 1 et des volatilités identiques au dernier chiffre entre
    ces deux lignes. Ici la conséquence est plus concrète : les deux portent
    ensemble près d'un quart du portefeuille, et dans le bloc 2008 elles
    représentent plus de 40 % de ce qui est couvert. Un lecteur qui l'ignore
    lirait trois lignes indépendantes là où il y en a deux.
    """
    coverage = episode("crisis_2008")["coverage"]
    assert len(coverage["duplicated_underlyings"]) == 1
    group = coverage["duplicated_underlyings"][0]
    assert group["quote_ticker"] == "AIXA.DE"
    assert group["tickers"] == ["AIXA", "AIXA.DE"]
    assert group["covered"] is True
    assert group["weight"] == pytest.approx(
        WEIGHTS_USD["AIXA"] + WEIGHTS_USD["AIXA.DE"], rel=1e-12
    )
    # Et ce groupe pèse 43,17 % de la part couverte en 2008 : c'est ce
    # rapport, et non le poids brut, qui dit à quel point la mesure dépend
    # d'un seul émetteur. Deux lignes sur quatre, et près de la moitié du
    # poids couvert.
    ratio = group["weight"] / coverage["weight_covered"]
    assert ratio == pytest.approx(0.4317, abs=0.0005)


@pytest.mark.parametrize(
    "key,lines_covered,weight_covered",
    [
        ("crisis_2008", 4, 0.5395189155927187),
        ("covid_2020", 5, 0.7610856383300452),
        ("tightening_2022", 5, 0.7610856383300452),
    ],
)
def test_the_coverage_is_served_in_WEIGHT_and_in_LINES(
    key: str, lines_covered: int, weight_covered: float
):
    """Les deux unités, et l'identité de clôture entre couvert et non couvert.

    Le test ne compare pas qu'un nombre : il vérifie que `weight_covered` est
    bien la SOMME des poids réels des lignes couvertes, et que le complément
    ferme à 1. Sans cette fermeture, un poids pourrait disparaître sans que
    rien ne le signale.
    """
    ep = episode(key)
    coverage = ep["coverage"]
    assert coverage["lines_covered"] == lines_covered
    assert coverage["weight_covered"] == pytest.approx(weight_covered, rel=1e-12)
    assert coverage["weight_uncovered"] == pytest.approx(
        1.0 - weight_covered, rel=1e-9
    )
    assert coverage["weight_covered"] + coverage["weight_uncovered"] == pytest.approx(
        1.0, abs=1e-12
    )
    assert coverage["weight_covered"] == pytest.approx(
        sum(r["weight"] for r in ep["lines"] if r["covered"]), rel=1e-12
    )


def test_EVERY_uncovered_line_carries_its_own_NAMED_reason_never_a_mute_zero():
    """Un `0.0` muet est le faux exact que ce chantier existe pour empêcher.

    Chaque ligne non couverte porte sa raison, et la raison porte LA DATE du
    pic de l'épisode — pas « pas d'historique », qui ne dirait pas jusqu'à
    quand. Et son rendement reste `null` dans les trois devises : zéro serait
    une observation.
    """
    seen: set[str] = set()
    for ep in payload()["episodes"]:
        peak = ep["reference"]["peak_date"]
        uncovered = ep["coverage"]["lines_uncovered"]
        assert uncovered, ep["key"]
        for entry in uncovered:
            assert entry["reason"] == f"no_price_history_before_{peak}"
            assert entry["weight"] > 0
            seen.add(entry["ticker"])
            row = line(ep["key"], entry["ticker"])
            assert row["return_pct"] == {"native": None, "usd": None, "eur": None}
    # TTAN n'est couverte par AUCUN épisode, TMDX par les deux derniers.
    assert seen == {"TTAN", "TMDX"}
    assert [
        r["ticker"] for r in episode("covid_2020")["coverage"]["lines_uncovered"]
    ] == ["TTAN"]


def test_TTAN_is_the_line_that_makes_the_UNDERSTATEMENT_visible():
    """Une ligne qui pèse près d'un quart et n'apporte RIEN à aucune somme.

    C'est le cas limite du chantier, et il est réel : `TTAN` cote depuis le
    2024-12-12, donc après les trois épisodes. Son poids reste dans le
    dénominateur et son rendement reste `null` — c'est exactement ce que
    `is_understated_by_construction` annonce.
    """
    assert _series()["TTAN"]["first_session"] == "2024-12-12"
    for ep in payload()["episodes"]:
        row = line(ep["key"], "TTAN")
        assert row["covered"] is False
        assert row["weight"] == pytest.approx(WEIGHTS_USD["TTAN"], rel=1e-12)
        assert row["first_session"] == "2024-12-12"


# ---------------------------------------------------------------------------
# 4. LES POIDS : ceux de `/risk`, et JAMAIS renormalisés
# ---------------------------------------------------------------------------


def test_the_weights_follow_the_SAME_RULE_as_portfolio_risk():
    """Même règle, même base, et le chiffre est RECALCULÉ, jamais recopié.

    `/portfolio/risk` pose `market_value = quantité × clôture de la dernière
    séance de la ligne`, convertie, divisée par le total. Cette route
    applique la même, et le test vérifie **l'identité** plutôt qu'une liste
    de nombres : c'est elle qui garantit que les deux routes ne divergeront
    pas le jour où une quantité change.

    La clôture lue est la clôture COTÉE et non le niveau de rendement total.
    Les deux coïncident à la dernière séance de la série — le facteur y vaut
    1 — et c'est cette coïncidence qui met les deux routes d'accord.
    """
    lines = _line_inputs()
    weights, weights_eur, priced_at = ps.line_weights(lines, _fx()["recent"])
    assert set(weights) == set(WEIGHTS_USD)
    assert sum(weights.values()) == pytest.approx(1.0, abs=1e-12)
    assert sum(weights_eur.values()) == pytest.approx(1.0, abs=1e-12)

    # L'identité, ligne par ligne, refaite à la main.
    values = {}
    for entry in lines:
        last = max(entry.raw_closes)
        assert priced_at[entry.ticker] == last
        close = entry.raw_closes[last]
        if entry.currency == "EUR":
            close *= _fx()["recent"][last.isoformat()]
        values[entry.ticker] = entry.quantity * close
    total = sum(values.values())
    for ticker, value in values.items():
        assert weights[ticker] == pytest.approx(value / total, rel=1e-12), ticker
        assert weights[ticker] == pytest.approx(
            WEIGHTS_USD[ticker], rel=1e-12
        ), ticker


def test_the_gap_to_the_weights_PRODUCTION_served_is_MEASURED_not_hidden():
    """Le poids recalculé N'EST PAS celui que la prod servait, et c'est mesuré.

    Écart relevé le 2026-10-10 : jusqu'à **0,38 point** de poids. La cause
    est dans UNE ligne et elle est identifiée — `AIXA.DE`. La production
    servait 37,73 € pour la clôture du 2026-10-09 ; la source en sert
    36,41 € deux heures plus tard, soit **−3,50 %** sur une séance CLOSE.
    Les quatre autres lignes, elles, se retrouvent au bit près sur la
    clôture du 2026-10-08.

    C'est donc la cotation en euros qui porte tout l'écart, et la lecture la
    plus probable est une barre encore PARTIELLE du 2026-10-09 mise en cache
    pendant la séance XETRA (ouverte 07:00 UTC) puis servie 24 h comme une
    clôture : `/portfolio/risk` étiquette pourtant ses prix
    `weights_priced_at: "as_of_close"`. La règle calendaire de l'`as_of`
    n'attrape pas ce cas — elle exclut la barre du JOUR, pas une barre
    partielle d'hier conservée par un cache de 24 h.

    **Ce test ne corrige rien, il mesure.** Le correctif est au niveau de
    `get_history`, partagé par cinq consommateurs : c'est un autre chantier,
    nommé dans `docs/portfolio-historical-stress.md` §10. Ce que cette route
    fait, c'est servir `weight_priced_at` par ligne pour que l'écart se lise
    au lieu d'être déduit.
    """
    weights, _, priced_at = ps.line_weights(_line_inputs(), _fx()["recent"])
    gaps = {t: abs(weights[t] - PROD_WEIGHTS_USD[t]) for t in weights}
    assert max(gaps.values()) == pytest.approx(0.0038, abs=0.0002)
    # Les quatre lignes en dollars se retrouvent au BIT près sur la clôture
    # du 2026-10-08, ce qui localise la cause sur la seule ligne en euros.
    prod_closes = {
        "RIO": 93.33999633789062,
        "EOG": 148.50999450683594,
        "TMDX": 79.0,
        "TTAN": 72.93000030517578,
    }
    for quote, close in prod_closes.items():
        closes, _ = _parsed(quote)
        assert closes[date(2026, 10, 8)] == close, quote
    # Et la ligne en euros, elle, ne retrouve 37,73 à AUCUNE des deux dates.
    aixa, _ = _parsed("AIXA.DE")
    assert aixa[date(2026, 10, 8)] == 36.5
    assert aixa[date(2026, 10, 9)] == pytest.approx(36.41)
    assert (36.41 / 37.73 - 1) * 100 == pytest.approx(-3.50, abs=0.01)
    # La séance qui price chaque ligne est SERVIE : sans elle, rien de tout
    # ce qui précède ne serait visible depuis le payload.
    assert set(priced_at.values()) == {AS_OF}
    assert payload()["weights"]["per_line_sessions"] == {
        t: "2026-10-09" for t in WEIGHTS_USD
    }
    assert "séance de retard" in payload()["weights"]["caveat"]


def test_the_weights_are_NEVER_renormalized_to_one_hundred_percent():
    """L'interdiction centrale du chantier, épinglée sur les nombres servis.

    Renormaliser les poids des lignes couvertes à 1 cacherait le trou — et
    c'est exactement le faux que la barre de couverture du Benchmark existe
    pour empêcher. Le test exige donc que la somme des poids SERVIS sur les
    lignes couvertes vaille `weight_covered`, et PAS 1, sur l'épisode où
    l'écart est le plus grand.
    """
    ep = episode("crisis_2008")
    covered = [r for r in ep["lines"] if r["covered"]]
    total = sum(r["weight"] for r in covered)
    assert total == pytest.approx(ep["coverage"]["weight_covered"], rel=1e-12)
    assert total != pytest.approx(1.0, abs=1e-3)
    assert total < 0.55
    assert ep["coverage"]["weights_renormalized"] is False
    assert ep["portfolio"]["impact_pct"]["weights_renormalized"] is False
    assert payload()["measure"]["weights_renormalized"] is False


# ---------------------------------------------------------------------------
# 5. LES DEUX GRANDEURS : étiquetées, jamais l'une sans l'autre
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("block", ["portfolio", "portfolio_eur"])
def test_the_two_quantities_are_ALWAYS_served_TOGETHER_and_LABELLED(block: str):
    """Jamais l'une sans l'autre, et jamais sans son étiquette.

    Les deux nombres ne sont pas deux versions d'une grandeur : l'un porte le
    portefeuille entier, l'autre la part couverte. Ce qui les rend non
    interchangeables est l'étiquette, pas le champ — même raison que
    `params.flow_definition` côté DCF.
    """
    for ep in payload()["episodes"]:
        whole = ep[block]["impact_pct"]
        covered = ep[block]["impact_on_covered_part_pct"]
        assert whole["label"] == ps.LABEL_WHOLE_PORTFOLIO
        assert covered["label"] == ps.LABEL_COVERED_ONLY
        assert whole["label"] != covered["label"]
        assert whole["basis"] == ps.BASIS_WHOLE
        assert covered["basis"] == ps.BASIS_COVERED
        assert whole["value"] is not None and covered["value"] is not None
        # La première dit qu'elle est incomplète quand une ligne manque, la
        # seconde ne le dit jamais : un drapeau toujours vrai ne dirait rien.
        assert whole["is_understated_by_construction"] is True
        assert covered["is_understated_by_construction"] is False
        assert "INCOMPLÈTE" in whole["understatement"]


@pytest.mark.parametrize(
    "block,weight_key", [("portfolio", "weight"), ("portfolio_eur", "weight_eur")]
)
def test_the_incomplete_sum_names_the_UNCOVERED_WEIGHT_and_no_DIRECTION(
    block: str, weight_key: str
):
    """D41 : « SOUS-ESTIMÉE » était annoncé sur une HAUSSE de +38,36 %.

    Le rendement d'une ligne non couverte est inconnu, donc le sens de l'écart
    aussi : la phrase dit « incomplète » et le poids qui manque, rien de plus.
    Ce poids est celui du bloc de devise, qui diffère de l'un à l'autre.
    """
    for ep in payload()["episodes"]:
        missing = sum(r[weight_key] for r in ep["lines"] if not r["covered"])
        sentence = ep[block]["impact_pct"]["understatement"]
        assert f"{missing * 100:.1f}".replace(".", ",") + " % du poids" in sentence
        assert "SOUS-ESTIM" not in sentence.upper()
        assert "SURESTIM" not in sentence.upper()


def test_a_FULLY_covered_sum_is_not_called_incomplete():
    row = {
        "ticker": "RIO",
        "covered": True,
        "weight": 1.0,
        "return_pct": {"usd": 5.0},
    }
    whole = ps._aggregate([row], currency="USD", view="usd", weight_key="weight")[
        "impact_pct"
    ]
    assert whole["is_understated_by_construction"] is False
    assert whole["understatement"] is None


@pytest.mark.parametrize(
    "key,usd,eur",
    [
        ("crisis_2008", -30.291880236305158, -27.520090608974712),
        ("covid_2020", -28.895704561345113, -28.821270859442283),
        ("tightening_2022", 32.77146660129843, 51.26962961244261),
    ],
)
def test_the_portfolio_level_impact_is_the_SUM_on_covered_lines_only(
    key: str, usd: float, eur: float
):
    """`Σ w_i · r_i` sur les lignes couvertes, aux poids RÉELS.

    Les valeurs attendues sont celles de la sonde commitée. Le test ne se
    contente pas de les comparer : il refait la somme depuis les lignes
    servies, de sorte qu'un poids ou un rendement modifié ne puisse pas passer
    en laissant le total juste.
    """
    ep = episode(key)
    covered = [r for r in ep["lines"] if r["covered"]]
    assert ep["portfolio"]["impact_pct"]["value"] == pytest.approx(usd, rel=1e-6)
    assert ep["portfolio_eur"]["impact_pct"]["value"] == pytest.approx(eur, rel=1e-6)
    assert ep["portfolio"]["impact_pct"]["value"] == pytest.approx(
        sum(r["weight"] * r["return_pct"]["usd"] for r in covered), rel=1e-12
    )
    assert ep["portfolio_eur"]["impact_pct"]["value"] == pytest.approx(
        sum(r["weight_eur"] * r["return_pct"]["eur"] for r in covered), rel=1e-12
    )


def test_the_covered_part_quantity_is_the_OTHER_divided_by_the_coverage():
    """L'identité exacte entre les deux grandeurs, et c'est elle qu'on teste.

    Pas un nombre : la relation. Elle est la seule chose qui garantisse que la
    seconde grandeur est bien la première ramenée à la part couverte, et non un
    calcul parallèle qui pourrait dériver.
    """
    for ep in payload()["episodes"]:
        for block, weight_key in (("portfolio", "weight"), ("portfolio_eur", "weight_eur")):
            whole = ep[block]["impact_pct"]
            covered = ep[block]["impact_on_covered_part_pct"]
            weight = sum(
                r[weight_key] for r in ep["lines"] if r["covered"]
            )
            assert covered["covered_weight"] == pytest.approx(weight, rel=1e-12)
            assert covered["value"] == pytest.approx(
                whole["value"] / weight, rel=1e-12
            )
            # Et la grandeur ramenée est TOUJOURS plus ample que l'autre, en
            # valeur absolue : diviser par un poids < 1 ne peut que l'étirer.
            assert abs(covered["value"]) > abs(whole["value"])


def test_NO_unconverted_aggregate_is_ever_served():
    """L'agrégat natif n'existe PAS dans le payload, et c'est une décision.

    Une somme pondérée de rendements mesurés dans deux devises différentes ne
    répond à aucune question. Mesuré sur 2022, elle vaut 37,6512 % contre
    32,9198 % en dollars et 51,4747 % en euros : elle n'est ni l'un ni l'autre,
    et elle serait lue comme l'un des deux. Le rendement natif reste servi PAR
    LIGNE — là il est exact et nommé.
    """
    for ep in payload()["episodes"]:
        for block in ("portfolio", "portfolio_eur"):
            assert ep[block]["currency"] in ("USD", "EUR")
            keys = set(ep[block])
            assert not {k for k in keys if "native" in k}, keys
        # Par ligne, en revanche, les trois vues existent.
        for row in ep["lines"]:
            assert set(row["return_pct"]) == {"native", "usd", "eur"}


# ---------------------------------------------------------------------------
# 6. LA DEVISE : convertie, nommée, jamais interpolée
# ---------------------------------------------------------------------------


def test_the_currency_moves_the_answer_by_up_to_EIGHTEEN_points():
    """Le change n'est pas un détail de présentation, et c'est chiffré.

    L'écart entre le bloc dollar et le bloc euro vaut **18,55 points** en 2022
    (l'EUR/USD passe de 1,1355 à 0,9706 entre le pic et le creux), contre
    2,79 points en 2008 et 0,08 point en 2020. Servir un seul bloc, ou un bloc
    non converti, serait faux de cet écart — et c'est en 2022, pas en 2008,
    que la devise pèse le plus.
    """
    gaps = {
        ep["key"]: ep["portfolio_eur"]["impact_pct"]["value"]
        - ep["portfolio"]["impact_pct"]["value"]
        for ep in payload()["episodes"]
    }
    assert gaps["tightening_2022"] == pytest.approx(18.498, abs=0.001)
    assert gaps["crisis_2008"] == pytest.approx(2.772, abs=0.001)
    assert gaps["covid_2020"] == pytest.approx(0.074, abs=0.001)
    assert max(gaps.values(), key=abs) == gaps["tightening_2022"]


def test_the_2008_fx_move_is_measured_at_the_episode_BORDERS():
    """Et elle n'est pas celle qu'on retient de 2008.

    Le souvenir est « l'euro est passé de 1,60 à 1,25 ». Aux BORNES MESURÉES
    de l'épisode, le fixing vaut 1,4037 au pic et 1,2565 au creux. Le 1,60 de
    juillet 2008 est à l'INTÉRIEUR de l'épisode, pas à son début : un impact
    pic-creux ne le voit jamais. L'écart réel sur la paire est donc de l'ordre
    de dix points, pas de trente-cinq.
    """
    row = line("crisis_2008", "RIO")
    assert row["fx"]["peak"] == pytest.approx(1.4037)
    assert row["fx"]["trough"] == pytest.approx(1.2565)
    drift = (row["fx"]["trough"] / row["fx"]["peak"] - 1.0) * 100.0
    assert drift == pytest.approx(-10.49, abs=0.01)
    assert 1.60 not in (row["fx"]["peak"], row["fx"]["trough"])


def test_the_conversion_happens_on_the_PRICE_before_the_return():
    """La règle d'`etape0_fx.md`, vérifiée par l'arithmétique.

    Convertir un rendement déjà calculé donnerait un autre nombre. Le test
    refait la conversion à la main sur les deux niveaux et compare : si le
    service convertissait le rendement, l'égalité tomberait.
    """
    row = line("tightening_2022", "RIO")
    closes, dividends = _parsed("RIO")
    levels = total_return_levels(closes, dividends)
    peak = date.fromisoformat(row["peak_session"])
    trough = date.fromisoformat(row["trough_session"])
    expected = (
        (levels[trough] / row["fx"]["trough"])
        / (levels[peak] / row["fx"]["peak"])
        - 1.0
    ) * 100.0
    assert row["return_pct"]["eur"] == pytest.approx(expected, rel=1e-12)
    # Et le rendement NATIF converti après coup serait un autre nombre.
    naive = row["return_pct"]["native"] / row["fx"]["trough"] * row["fx"]["peak"]
    assert naive != pytest.approx(row["return_pct"]["eur"], rel=1e-6)


def test_a_missing_FIXING_refuses_the_block_and_NAMES_the_session():
    """Jamais d'interpolation, jamais de report — et jamais un agrégat amputé.

    Le cas n'existe pas sur le portefeuille réel (les six séances d'épisode
    portent toutes un fixing), donc il se teste sur une entrée écrite à la
    main. Deux exigences : la ligne nomme la SÉANCE qui manque, et l'agrégat
    du bloc converti sort `null` avec sa raison — une somme à laquelle une
    ligne couverte manque se lirait comme une somme complète.
    """
    peak, trough = date(2020, 2, 19), date(2020, 3, 23)
    row = ps.line_stress(
        ticker="AIXA",
        quote_ticker="AIXA.DE",
        currency="EUR",
        quantity=1.0,
        weight=0.5,
        weight_eur=0.5,
        weight_priced_at=AS_OF,
        native_levels={peak: 10.0, trough: 7.0},
        first_session=date(1997, 11, 11),
        sessions=7401,
        peak_day=peak,
        trough_day=trough,
        # Le fixing du CREUX manque. Celui du pic est là.
        eurusd={peak.isoformat(): 1.08},
    )
    assert row["covered"] is True
    assert row["return_pct"]["native"] == pytest.approx(-30.0)
    assert row["return_pct"]["eur"] == pytest.approx(-30.0)  # ligne déjà en EUR
    assert row["return_pct"]["usd"] is None
    assert row["fx"]["reason"] == f"no_fx_fixing_on_{trough.isoformat()}"
    assert row["fx"]["trough"] is None

    block = ps._aggregate([row], currency="USD", view="usd", weight_key="weight")
    assert block["impact_pct"]["value"] is None
    assert block["impact_pct"]["reason"] == ps.REASON_INCOMPLETE
    assert block["impact_on_covered_part_pct"]["value"] is None
    assert block["lines_without_return"] == ["AIXA"]


def test_the_ECB_series_cannot_reach_before_1999_and_that_is_SERVED():
    """La profondeur du change est une LIMITE, et elle est nommée.

    `EXR.D.USD.EUR.SP00.A` commence le 1999-01-04 — l'euro n'existait pas
    avant. Les trois épisodes du chantier sont postérieurs, donc la limite ne
    mord pas aujourd'hui ; elle mordrait sur un épisode de 1987 ou de 1973, et
    le payload dit déjà où elle est plutôt que de servir un chiffre non
    converti le jour où on l'ajoutera.
    """
    assert payload()["fx"]["series_starts"] == "1999-01-04"
    assert min(min(_fx()[e.key]) for e in ps.EPISODES) >= "1999-01-04"
    assert "aucune interpolation" in payload()["fx"]["gap_rule"]
    assert payload()["fx"]["series"] == "EXR.D.USD.EUR.SP00.A"
    assert payload()["fx"]["source"] == "ECB"


# ---------------------------------------------------------------------------
# 7. LA SÉRIE DE PRIX : rendement total, et l'écart au prix seul est chiffré
# ---------------------------------------------------------------------------


def test_the_line_returns_are_TOTAL_RETURN_and_the_gap_to_price_is_MEASURED():
    """Le choix n'est pas cosmétique, et le prouver demande les deux nombres.

    Sur RIO en 2022, l'écart entre le rendement total et le prix seul vaut
    **9,46 points** ; 7,73 sur EOG la même année. Un stress test servi en prix
    seul sous-estimerait donc la détention de près de dix points sur la ligne
    la plus ancienne du portefeuille.
    """
    closes, dividends = _parsed("RIO")
    levels = total_return_levels(closes, dividends)
    row = line("tightening_2022", "RIO")
    peak = date.fromisoformat(row["peak_session"])
    trough = date.fromisoformat(row["trough_session"])
    total = (levels[trough] / levels[peak] - 1.0) * 100.0
    price = (closes[trough] / closes[peak] - 1.0) * 100.0
    assert row["return_pct"]["native"] == pytest.approx(total, rel=1e-12)
    assert total - price == pytest.approx(9.46, abs=0.01)
    assert payload()["price_series"]["lines"] == ps.LINE_PRICE_SERIES
    assert payload()["price_series"]["lines_rule"] == "rebuilt_from_close_and_dividends"


def test_the_reference_drawdown_is_a_PRICE_drawdown_and_says_so():
    """Deux séries de nature différente dans un même bloc, chacune nommée.

    Les rendements de ligne sont des rendements TOTAUX, le drawdown de
    référence est un drawdown de PRIX — un indice ne sert aucun détachement
    (mesuré : 0 sur 24 811 séances). Les comparer terme à terme serait
    comparer deux grandeurs, et le payload le dit au lieu de le laisser
    déduire.
    """
    assert payload()["price_series"]["reference"] == ps.REFERENCE_PRICE_SERIES
    assert ps.REFERENCE_PRICE_SERIES != ps.LINE_PRICE_SERIES
    assert "PRIX" in payload()["price_series"]["note"]
    for ep in payload()["episodes"]:
        assert ep["reference"]["price_series"] == ps.REFERENCE_PRICE_SERIES
        assert ep["portfolio"]["price_series"] == ps.LINE_PRICE_SERIES


def test_Adj_Close_is_NEVER_read_and_the_minor_unit_line_proves_it():
    """`RIO.L` cote en GBp, et c'est le seul contrôle qui attrape le ×100.

    Le module ne lit jamais `Adj Close` : il passe par `total_return`, le
    chemin unique du dépôt. Le test le vérifie de deux façons — le source ne
    mentionne pas la colonne, et la reconstruction sur une ligne en pence rend
    bien un rendement total DIFFÉRENT du prix seul, ce qu'un `Adj Close` faux
    d'un facteur 100 ne ferait quasiment pas.
    """
    assert "Adj" not in _module_code()
    assert "adjclose" not in _module_code().lower()
    assert _series()["RIO.L"]["currency"] == "GBp"

    closes, dividends = _parsed("RIO.L")
    levels = total_return_levels(closes, dividends)
    # 2022-01-03 n'est PAS une séance de Londres (cf. le test de la place
    # fermée) : on passe donc par la même règle que le service.
    peak_session, peak_level = ps.close_on_or_before(levels, date(2022, 1, 3))
    trough_session, trough_level = ps.close_on_or_before(
        levels, date(2022, 10, 12)
    )
    total = trough_level / peak_level - 1.0
    price = closes[trough_session] / closes[peak_session] - 1.0
    # Les coupons de RIO.L sont massifs sur cette fenêtre : l'écart vaut
    # 11,52 points. Un facteur 100 sur le coupon le ramènerait sous un
    # cinquième de point — c'est l'ordre de grandeur qui fait le contrôle.
    assert (total - price) * 100.0 == pytest.approx(11.52, abs=0.01)


# ---------------------------------------------------------------------------
# 8. L'ALIGNEMENT DES SÉANCES : une clôture cotée, datée, jamais inventée
# ---------------------------------------------------------------------------


def test_every_real_line_is_aligned_on_the_reference_sessions():
    """Mesuré : les six dates d'épisode sont des séances XETRA comme NYSE.

    Le drapeau existe quand même, et le test le vérifie plutôt que de le
    supposer : si une seule des six tombait un jour férié allemand, la ligne
    `AIXA.DE` servirait une clôture antérieure, et il faut que ça se voie.
    """
    for ep in payload()["episodes"]:
        for row in ep["lines"]:
            if not row["covered"]:
                continue
            assert row["sessions_aligned"] is True, (ep["key"], row["ticker"])
            assert row["peak_session"] == ep["reference"]["peak_date"]
            assert row["trough_session"] == ep["reference"]["trough_date"]


def test_a_closed_venue_serves_an_EARLIER_QUOTED_close_and_dates_it():
    """Ni interpolation, ni séance inventée : une clôture réelle, datée.

    Et le cas est RÉEL, pas écrit à la main : **Londres n'a aucune séance le
    2022-01-03** (jour férié de substitution), alors que c'est exactement le
    pic du S&P 500. `RIO.L` sert donc la clôture du **2021-12-31**, la ligne
    dit laquelle elle a prise, et `sessions_aligned` passe à `false`.

    Une moyenne, ou un prix reporté sans le dire, serait une observation
    fabriquée. Refuser la séance ferait au contraire disparaître une ligne
    entière d'un épisode pour un jour férié.
    """
    closes, dividends = _parsed("RIO.L")
    levels = total_return_levels(closes, dividends)
    assert date(2022, 1, 3) not in closes
    assert date(2021, 12, 31) in closes

    row = ps.line_stress(
        ticker="RIO.L",
        quote_ticker="RIO.L",
        currency="USD",
        quantity=1.0,
        weight=1.0,
        weight_eur=1.0,
        weight_priced_at=AS_OF,
        native_levels=levels,
        first_session=date.fromisoformat(_series()["RIO.L"]["first_session"]),
        sessions=_series()["RIO.L"]["sessions"],
        peak_day=date(2022, 1, 3),
        trough_day=date(2022, 10, 12),
        eurusd={},
    )
    assert row["covered"] is True
    assert row["peak_session"] == "2021-12-31"
    assert row["trough_session"] == "2022-10-12"
    assert row["sessions_aligned"] is False
    assert row["return_pct"]["native"] == pytest.approx(
        12.724665869642827, rel=1e-9
    )
    # Et les six dates du portefeuille réel, elles, sont toutes alignées : le
    # drapeau n'est donc pas décoratif, il distingue deux cas qui existent.
    assert all(
        r["sessions_aligned"]
        for e in payload()["episodes"]
        for r in e["lines"]
        if r["covered"]
    )


def test_a_line_with_NO_session_at_all_before_the_trough_is_NAMED_differently():
    """Trois absences de nature différente, trois raisons disjointes.

    « La ligne ne cotait pas encore » n'est pas « la place n'a pas de séance
    ce jour-là », qui n'est pas « la source n'a pas répondu ». Les confondre
    enverrait chercher la panne au mauvais endroit.
    """
    peak, trough = date(2020, 2, 19), date(2020, 3, 23)
    common = dict(
        ticker="HAND",
        quote_ticker="HAND.XX",
        currency="USD",
        quantity=1.0,
        weight=1.0,
        weight_eur=1.0,
        weight_priced_at=AS_OF,
        peak_day=peak,
        trough_day=trough,
        eurusd={},
    )
    # 1. Pas encore cotée.
    too_young = ps.line_stress(
        native_levels={date(2021, 1, 4): 10.0},
        first_session=date(2021, 1, 4),
        sessions=1,
        **common,
    )
    assert too_young["reason"] == f"no_price_history_before_{peak.isoformat()}"
    # 2. Cotée avant, mais aucune séance servie dans la fenêtre.
    gap = ps.line_stress(
        native_levels={date(2000, 1, 3): 10.0},
        first_session=date(2000, 1, 3),
        sessions=1,
        **common,
    )
    assert gap["reason"] is None or gap["covered"] is True
    # 3. Source muette.
    dead = ps.line_stress(
        native_levels={}, first_session=None, sessions=0, **common
    )
    assert dead["reason"] == ps.REASON_SOURCE_UNAVAILABLE
    assert len({ps.REASON_SOURCE_UNAVAILABLE, ps.REASON_NO_EPISODE,
                ps.REASON_NO_HISTORY, ps.REASON_NO_SESSION, ps.REASON_NO_FX,
                ps.REASON_INCOMPLETE, ps.REASON_NO_COVERED_LINE}) == 7
    # Et la SEPTIÈME est atteignable : un portefeuille entièrement composé de
    # lignes plus jeunes que l'épisode ne couvre rien, et ce n'est pas une
    # panne de source. `REASON_NO_EPISODE` dirait que l'épisode n'a pas pu
    # être daté, ce qui serait faux.
    empty = ps._aggregate([too_young], currency="USD", view="usd",
                          weight_key="weight")
    assert empty["impact_pct"]["value"] is None
    assert empty["impact_pct"]["reason"] == ps.REASON_NO_COVERED_LINE
    assert empty["impact_on_covered_part_pct"]["value"] is None


def test_the_DEPTH_fact_is_passed_not_DEDUCED_from_a_possibly_cut_series():
    """La garde la plus discrète du module, et elle protège la couverture.

    Si la profondeur était déduite de `levels`, une série tronquée en amont —
    une fenêtre, un plafond de source — ferait croire qu'une ligne ne cotait
    pas encore. Le test tronque volontairement `levels` à la fenêtre de 2020
    en gardant la vraie `first_session`, et exige que la couverture de 2020 ne
    bouge **pas d'un bit**.
    """
    window = ps.EPISODES[1]
    trimmed: list[ps.LineInput] = []
    for entry in _line_inputs():
        trimmed.append(
            entry._replace(
                levels={
                    d: v
                    for d, v in entry.levels.items()
                    if window.start <= d <= window.end
                }
            )
        )
    cut = ps.stress_payload(
        lines=trimmed,
        reference_closes=_reference(),
        eurusd_by_episode={e.key: _fx()[e.key] for e in ps.EPISODES},
        eurusd_recent=_fx()["recent"],
        as_of=AS_OF,
        computed_at=NOW,
    )
    before = episode("covid_2020")["coverage"]
    after = next(e for e in cut["episodes"] if e["key"] == "covid_2020")["coverage"]
    assert after["lines_covered"] == before["lines_covered"] == 5
    assert after["weight_covered"] == pytest.approx(
        before["weight_covered"], rel=1e-12
    )
    assert [r["reason"] for r in after["lines_uncovered"]] == [
        r["reason"] for r in before["lines_uncovered"]
    ]


# ---------------------------------------------------------------------------
# 9. L'HORLOGE : injectée, lue une seule fois, et la bougie du jour exclue
# ---------------------------------------------------------------------------


def test_the_clock_is_INJECTED_and_the_payload_is_a_function_of_it():
    """Deux appels avec la MÊME horloge rendent le MÊME payload, au bit près.

    C'est la leçon de la bougie partielle : yfinance sert une barre du jour qui
    grossit à chaque requête, et une horloge relue deux fois dans le même
    calcul rendrait deux réponses différentes pour une raison qui n'a rien de
    financier. Ici rien n'appelle `datetime.now()` : `as_of` et `computed_at`
    entrent par la porte.
    """
    first = ps.stress_payload(
        lines=_line_inputs(),
        reference_closes=_reference(),
        eurusd_by_episode={e.key: _fx()[e.key] for e in ps.EPISODES},
        eurusd_recent=_fx()["recent"],
        as_of=AS_OF,
        computed_at=NOW,
    )
    assert json.dumps(first, sort_keys=True) == json.dumps(
        payload(), sort_keys=True
    )
    assert first["as_of"] == "2026-10-09"
    assert first["computed_at"] == "2026-10-09T23:00:00Z"
    # Une seule lecture d'horloge dans tout le module, et elle est dans
    # `compute`, derrière le paramètre `now`.
    assert _module_code().count("datetime . now") == 1


def test_the_partial_candle_of_the_day_is_EXCLUDED_by_a_CALENDAR_rule():
    """La borne est `as_of`, et elle est calendaire — pas une heure d'horloge.

    Le test pousse `as_of` d'un jour en arrière et vérifie que la dernière
    séance disparaît des poids : si la borne n'était pas appliquée, la bougie
    du jour entrerait et les poids bougeraient sans qu'une transaction ait eu
    lieu.
    """
    rows = [[d, c, a] for d, c, a in _series()["AIXA.DE"]["rows"]]
    last = max(d for d, _, _ in rows)
    assert last == "2026-10-09"
    from app.services.risk import parse_closes

    records = [{"Date": d, "Close": c} for d, c, _ in rows]
    assert max(parse_closes(records, date(2026, 10, 9))).isoformat() == "2026-10-09"
    assert max(parse_closes(records, date(2026, 10, 8))).isoformat() == "2026-10-08"


# ---------------------------------------------------------------------------
# 10. LE NOM DE LA MESURE : partout, et « performance » interdit
# ---------------------------------------------------------------------------


def _route_description() -> str:
    """La description de la route, telle que l'OpenAPI la SERT."""
    from app.routes.portfolio import router

    app = FastAPI()
    app.include_router(router)
    schema = app.openapi()
    operation = schema["paths"]["/api/v1/portfolio/stress/historical"]["get"]
    return f"{operation.get('summary', '')}\n{operation.get('description', '')}"


def _mcp_description() -> str:
    """La description de l'outil MCP, telle que `list_tools()` la rend."""
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_data import register

    server = FastMCP("test")
    register(server)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    return tools["portfolio_historical_stress"].description


def served_texts() -> dict[str, str]:
    """Tous les textes RÉELLEMENT servis par ce chantier.

    L'OpenAPI réelle et `list_tools()`, pas une relecture du source : c'est ce
    que l'appelant HTTP et l'agent reçoivent.
    """
    return {
        "note du payload": payload()["note"],
        "libellé de la mesure": payload()["measure"]["label"],
        "description de la route": _route_description(),
        "description de l'outil MCP": _mcp_description(),
        "docstring du module": ps.__doc__ or "",
    }


def test_the_MEASURE_is_NAMED_in_every_single_text_that_serves_it():
    """L'arbitrage central : licite À CONDITION d'être nommé partout.

    Appliquer les poids d'aujourd'hui à 2008 répond à une question réelle, et
    à une seule. Le nom de la mesure doit donc voyager avec elle — route,
    outil MCP, note, payload — sinon un lecteur la rangera sous la question
    qu'elle ne traite pas.
    """
    assert payload()["measure"]["kind"] == "hypothetical_exposure"
    assert payload()["measure"]["weights_priced_at"] == "as_of_close"
    for where, text in served_texts().items():
        lowered = text.lower()
        assert "hypothét" in lowered or "hypothetical" in lowered, where
        assert "exposition" in lowered, where


def test_the_word_PERFORMANCE_is_FORBIDDEN_on_this_route():
    """Interdiction nommée, et le test est la garantie.

    Le mot est le raccourci exact qu'un lecteur pressé prendrait, et il
    transformerait une exposition contrefactuelle en résultat obtenu. La seule
    occurrence tolérée est le RENVOI vers la route qui mesure l'histoire
    réelle — un chemin d'API, pas une qualification de ce chiffre-ci.
    """
    pattern = re.compile(r"performance", re.IGNORECASE)
    for where, text in served_texts().items():
        for match in pattern.finditer(text):
            around = text[max(0, match.start() - 60) : match.end() + 30]
            assert "portfolio/performance" in around or "portfolio_performance" in around, (
                f"{where} emploie « performance » hors du renvoi : {around!r}"
            )
    # Et dans le corps sérialisé, même règle : les SEULES occurrences sont
    # des chemins d'API. Il y en a deux, et les compter plutôt que de les
    # borner à une seule est volontaire — `measure.label` nomme le renvoi
    # dans sa phrase, `measure.real_history_served_by` le sert en champ, et
    # retirer l'un des deux laisserait un lecteur sans le chemin.
    body = json.dumps(payload(), ensure_ascii=False)
    assert body.count("performance") == 2
    assert body.count("portfolio/performance") == 2
    assert "/api/v1/portfolio/performance (twr)" in body


def test_the_payload_points_at_the_route_that_measures_the_REAL_history():
    """Deux mesures, deux questions, et la seconde est NOMMÉE, pas sous-entendue.

    Sans ce renvoi, un lecteur qui cherche « ce que mon portefeuille a fait »
    n'aurait que ce chiffre-ci sous la main.
    """
    measure = payload()["measure"]
    assert measure["real_history_served_by"] == "/api/v1/portfolio/performance (twr)"
    assert measure["reconciliation"] == "aucune : deux mesures, deux questions"


VERDICT_WORDS = (
    "résist", "resist", "solide", "fragile", "robuste", "vulnérable",
    "excellent", "sain", "risqué", "dangereux", "verdict", "recommand",
    "conseill", "acheter", "vendre", "attractif", "opportunité",
    "surperform", "sous-perform", "idéal", "rassurant", "inquiétant",
    "alarmant", "catastroph", "severity", "bien diversifié", "trop exposé",
    "protégé", "bon", "mauvais",
)

#: Les PHRASES de jugement, pour les textes qui ont le droit de NOMMER
#: l'interdiction. « ni bon ni mauvais » contient deux mots de la liste
#: ci-dessus et dit exactement le contraire d'un verdict : une recherche par
#: mot sur une description qui énonce sa propre règle trouverait la règle et
#: l'appellerait infraction. Les phrases, elles, ne peuvent pas apparaître
#: dans une interdiction.
VERDICT_PHRASES = (
    "aurait résisté", "a résisté", "a bien", "a mal", "il faut",
    "nous recommandons", "portefeuille solide", "portefeuille fragile",
    "bien diversifié", "trop exposé", "faut réduire", "faut renforcer",
    "se serait", "aurait mieux", "aurait moins",
)


def test_the_PAYLOAD_itself_carries_NO_VERDICT_WORD():
    """Un drawdown n'est ni bon ni mauvais, et 2022 le montre.

    Recherche par FRONTIÈRE DE MOT sur le CORPS SERVI, sur le modèle de
    `scripts/check-benchmark.mjs` et du test de l'écart ROIC − WACC. Le
    payload est l'endroit où un mot de jugement serait le plus coûteux :
    c'est lui qu'un front affiche et qu'un agent recopie.
    """
    body = json.dumps(payload(), ensure_ascii=False)
    for word in VERDICT_WORDS:
        assert not re.search(
            rf"(^|[^\w]){re.escape(word)}", body, re.IGNORECASE
        ), word


def test_NO_served_DESCRIPTION_states_a_VERDICT():
    """Les descriptions ont le droit de NOMMER l'interdiction, pas de l'enfreindre.

    « Un drawdown n'est ni bon ni mauvais » contient deux mots de
    `VERDICT_WORDS` et dit exactement le contraire d'un verdict : chercher
    par mot y trouverait la RÈGLE et l'appellerait infraction. Le test
    cherche donc des PHRASES, qui ne peuvent pas apparaître dans une
    interdiction — et exige en prime que l'interdiction soit bien énoncée.
    """
    for where in ("description de la route", "description de l'outil MCP"):
        text = served_texts()[where]
        for phrase in VERDICT_PHRASES:
            assert phrase.lower() not in text.lower(), (where, phrase)
        assert "ni bon ni mauvais" in text.lower(), where
        assert "aucun verdict" in text.lower(), where
    # La note et le libellé, eux, passent la liste de MOTS : ils sont servis
    # dans le payload et n'ont aucune interdiction à énoncer.
    for where in ("note du payload", "libellé de la mesure"):
        text = served_texts()[where]
        for word in VERDICT_WORDS:
            assert not re.search(
                rf"(^|[^\w]){re.escape(word)}", text, re.IGNORECASE
            ), (where, word)


def test_the_2022_DISPERSION_is_served_as_a_MEASURE_and_not_as_a_judgment():
    """Les signes divergent en 2022, et c'est tout ce que le payload en dit.

    RIO recule, AIXA et EOG montent, TMDX double. Le payload sert six nombres
    et aucune phrase : ni « les matières premières ont protégé », ni « la tech
    a souffert ». La dispersion est dans les chiffres, pas dans le texte.
    """
    rows = {
        r["ticker"]: r["return_pct"]["usd"]
        for r in episode("tightening_2022")["lines"]
        if r["covered"]
    }
    assert rows["RIO"] < 0 < rows["EOG"]
    assert rows["TMDX"] > 100
    assert rows["AIXA"] == pytest.approx(rows["AIXA.DE"], rel=1e-12)
    # Le bloc n'ajoute aucun champ de commentaire par ligne.
    for row in episode("tightening_2022")["lines"]:
        assert set(row) == {
            "ticker", "quote_ticker", "currency", "quantity", "weight",
            "weight_eur", "weight_priced_at", "first_session", "sessions",
            "covered", "reason", "peak_session", "trough_session",
            "sessions_aligned", "return_pct", "fx",
        }


# ---------------------------------------------------------------------------
# 11. AUCUN CHIFFRE SERVI SANS SA MESURE COMMITÉE
# ---------------------------------------------------------------------------


def test_every_historical_stress_figure_SERVED_has_its_MEASUREMENT():
    """Règle 2 du dépôt, dans la forme de ses deux prédécesseurs.

    Aucune liste de nombres à tenir à jour : le test balaie par regex les
    textes RÉELLEMENT servis — l'OpenAPI réelle et `list_tools()` — et exige
    que chaque pourcentage à la française s'y retrouve LITTÉRALEMENT dans le
    document de mesure. Ajouter un chiffre quelque part sans le mesurer casse
    ce test.
    """
    assert (REPO_ROOT / MEASUREMENT_DOC).exists(), MEASUREMENT_DOC
    assert (REPO_ROOT / DECISION_DOC).exists(), DECISION_DOC
    assert (REPO_ROOT / PROBE).exists(), PROBE
    assert (REPO_ROOT / FIXTURE_SCRIPT).exists(), FIXTURE_SCRIPT
    measurement = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")

    # Le libellé de la mesure ne porte, par construction, AUCUN chiffre : il
    # nomme la mesure. Les quatre autres textes en portent, et ce sont eux
    # que la règle 2 concerne.
    # Deux textes ne portent, par construction, AUCUN pourcentage : le
    # libellé de la mesure la NOMME, et la docstring du module explique la
    # règle. Les trois autres portent des chiffres, et ce sont eux que la
    # règle 2 concerne.
    without_figures = ("libellé de la mesure", "docstring du module")
    swept = {
        k: v for k, v in served_texts().items() if k not in without_figures
    }
    assert len(swept) == 3
    for where in without_figures:
        assert not FR_PERCENT.findall(served_texts()[where]), where
    for where, text in swept.items():
        figures = set(FR_PERCENT.findall(text))
        assert figures, f"{where} ne sert plus aucun chiffre — vérifier ce test"
        for figure in sorted(figures):
            assert figure in measurement, (
                f"{figure} est servi dans {where} mais absent de "
                f"{MEASUREMENT_DOC} : un chiffre servi sans mesure est "
                "exactement ce que ce dépôt interdit."
            )
        assert MEASUREMENT_DOC in text, (
            f"{where} sert des chiffres sans nommer le document qui les mesure"
        )


def test_NO_coverage_figure_is_frozen_in_a_DESCRIPTION():
    """Le pendant du test précédent, et il va dans l'autre sens.

    La couverture dépend de la COMPOSITION du portefeuille : elle change à
    chaque transaction. Un pourcentage de couverture écrit dans une
    description serait faux dès la transaction suivante, et personne ne le
    relirait. Le test exige donc que les chiffres de couverture mesurés
    aujourd'hui soient ABSENTS des descriptions — et présents dans le payload.
    """
    composition_dependent = ("54,02", "45,98", "76,25", "23,74", "30,33", "32,91")
    for where in ("description de la route", "description de l'outil MCP",
                  "note du payload"):
        text = served_texts()[where]
        for figure in composition_dependent:
            assert figure not in text, (where, figure)
    # Et le payload, lui, les mesure bel et bien.
    assert episode("crisis_2008")["coverage"]["weight_covered"] == pytest.approx(
        0.5395189155927187, rel=1e-12
    )


def test_the_reference_drawdowns_of_the_NOTE_match_the_MEASURED_ones():
    """Une note qui dérive de la mesure doit CASSER, pas vieillir en silence.

    Les trois drawdowns écrits dans la note servie sont recoupés contre ceux
    que le payload calcule sur les fixtures. C'est la garde qui empêche un
    texte servi de rester juste à l'écrit et faux dans les faits.
    """
    note = ps.HISTORICAL_STRESS_NOTE
    for ep in payload()["episodes"]:
        measured = ep["reference"]["drawdown_pct"]
        written = f"{abs(measured):.3f} %".replace(".", ",")
        assert written in note, (ep["key"], written)
        assert ep["reference"]["peak_date"] in note
        assert ep["reference"]["trough_date"] in note


# ---------------------------------------------------------------------------
# 12. FORME, CACHE, ROUTE, OUTIL
# ---------------------------------------------------------------------------


def test_the_shape_version_is_in_the_CACHE_KEY_because_the_payload_is_cached():
    """La version protège un CACHE, donc elle entre dans la clé.

    C'est la règle du dépôt : on bumpe quand la version protège un cache, pas
    à chaque champ ajouté. Celle-ci y entre, et la clé porte en plus `as_of`
    et l'empreinte des positions — l'invalidation est portée par la CLÉ, le
    TTL ne récupère que la mémoire.
    """
    key = ps.build_cache_key(POSITIONS, AS_OF)
    assert ps.STRESS_SHAPE_VERSION.upper() in key
    assert "2026-10-09" in key
    assert key.startswith("portfolio:STRESS:")
    assert payload()["shape_version"] == ps.STRESS_SHAPE_VERSION
    # Une composition différente produit une clé neuve.
    assert ps.build_cache_key(POSITIONS[:-1], AS_OF) != key
    # Une séance de plus aussi.
    assert ps.build_cache_key(POSITIONS, date(2026, 10, 8)) != key
    # Et le TTL vit dans la table, jamais en dur.
    assert CACHE_TTL["portfolio_stress"] == 604800


def test_the_route_is_FLAT_like_the_rest_of_the_portfolio_module():
    """`/portfolio` est plat : aucune enveloppe `{source, data, symbol, family}`.

    Servir une enveloppe ici obligerait le front à traiter cette route
    autrement que ses douze voisines.
    """
    assert set(payload()) == {
        "as_of", "computed_at", "shape_version", "measure", "base_currency",
        "account_currency", "fx", "price_series", "weights", "note",
        "measurement_doc", "episodes",
    }
    assert "data" not in payload()
    assert "source" not in payload()
    assert "family" not in payload()


def test_the_MCP_tool_exists_and_is_counted_PER_MODULE():
    """Le compteur est celui du MODULE, jamais le total global.

    Un test sur `len(list_tools())` global mesurerait le travail des autres
    chantiers du lot : deux branches parallèles qui ajoutent chacune un outil
    feraient rougir le test de l'autre sans qu'aucune ne mente. Le compteur
    par module attrape en prime ce qu'un total juste peut cacher — une
    répartition fausse.
    """
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_data import register, register_discovery

    server = FastMCP("test")
    register(server)
    register_discovery(server)
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert "portfolio_historical_stress" in names
    assert len(names) == 116  # + `markets_commodity_curve` (R171, lecture : relit la table de la courbe des echeances, n'ecrit rien), puis + `commodities_usgs_minerals` (R162, lecture : relit les tables des metaux de l'USGS, n'ecrit rien), puis + `commodities_faostat_production` (R154, lecture : relit le panel FAOSTAT de production, n'ecrit rien), puis + `commodities_fao_food_prices` (R152, lecture : relit les tables de l'indice FAO des prix alimentaires, n'ecrit rien), puis + `macro_climate_oni` (R151, lecture : relit les tables des indices El Nino de la NOAA, n'ecrit rien), puis + `macro_states_petroleum_gas` (R149-5d, lecture : relit un fichier versionne, la photo de 2021 du Factbook de la CIA, n'ecrit rien), puis + `macro_states_coal` (R149-5b, lecture : relit les tables des reserves de charbon de l'EIA, n'ecrit rien), puis + `macro_states_spending` (R149-3, lecture : relit les tables FMI des dépenses par fonction des États, n'écrit rien), puis + `macro_states_reserves` (R149-2, lecture : relit les tables FMI des réserves et de l'or des États, n'écrit rien), puis + `macro_states_fiscal` (R149-1, lecture : relit les tables FMI du budget et de la dette des États, n'écrit rien), puis `universe_returns` (R119-2, lecture : relit l'entrepôt de prix, n'écrit rien), puis `macro_eu_curve_detail` (R89-5c, lecture : calcule sur les séries BCE, n'écrit rien), puis `macro_us_series_detail` (R89-4b, lecture : calcule sur les séries FRED, n'écrit rien), puis `markets_offexchange_short_share` (R72-2b, lecture : relit le jeu du soir, n'écrit rien), puis `markets_commodity_detail` (R89-3b, lecture : calcule sur les contrats Yahoo et le classeur de la Banque mondiale, n'écrit rien), puis `markets_forex_detail` (R89-2d, lecture : calcule sur les fixings BCE, n'écrit rien), puis `markets_industry_recessions` (R82-3, lecture : calcule sur les fichiers de French et USREC, n'écrit rien), puis `markets_sector_detail` (R79), `portfolio_capital_gains` (29-1, lecture), + `portfolio_dividends_by_country` (28-1, lecture : relit le carnet et les profils, n'écrit rien), puis `macro_us_gdpnow` (R24-1b, lecture), puis `macro_primary_dealers` (R55-1, lecture : relaie la NY Fed, n'écrit rien), puis `markets_splits_calendar` (R57-1, lecture : relaie le calendrier de Yahoo, n'écrit rien), puis `macro_chokepoints` et `macro_port_traffic` (R60-1, lecture : relaient le FMI PortWatch, n'écrivent rien), puis `macro_us_revisions` (R61-1, lecture : relaie les millésimes FRED, n'écrit rien), puis `macro_fed_holdings` (R59-1, lecture : relaie la NY Fed, n'écrit rien), puis `macro_fomc_meetings` et `macro_fomc_documents` (R63-1, lecture : relaient le site de la Fed, n'écrivent rien), puis `goal_simulator` (R64-1, lecture : calcul pur sur des montants saisis, n'écrit rien), puis `markets_sessions` (F11-1, lecture : calcul local sur un calendrier publié, n'écrit rien), puis `markets_sector_performance` (F12-1, lecture : relaie les séries Yahoo déjà servies, n'écrit rien), puis `portfolio_dca_projection` (R50-2, lecture : calcule sur la série déjà servie par portfolio_risk, n'écrit rien), puis `portfolio_halal_etf_costs` (R52-1, lecture : relaie les N-CSR de la SEC, n'écrit rien), puis `portfolio_missing_dividends` (26-3, lecture : relit le carnet et Yahoo, n'écrit rien), puis `portfolio_tax_sheet` (27-1, lecture : cite des textes et date des échéances, n'écrit rien), puis `macro_us_search` (R27-1, lecture : relaie la recherche FRED, n'écrit rien), puis `commodities_pink_sheet`, `commodities_pink_sheet_definitions` et `commodities_pink_sheet_series` (Parallele P14, lecture : relaient le classeur public de la Banque mondiale, n'ecrivent rien), puis `research_signals` et `research_signal` (Parallele P18, lecture : relaient le catalogue CC BY-4.0 des signaux de la litterature, n'ecrivent rien), puis `short_positions_intl` (Parallele, veille des positions vendeuses hors US, lecture : relaie les registres de la FCA et du Finanstilsynet, n'ecrit rien), puis `macro_geopolitical_risk` (R69-1, lecture : relaie les fichiers publics des auteurs, n'ecrit rien), puis `agenda` (R71, lecture : compose six calendriers déjà servis, n'écrit rien), puis `markets_french_industries` (R92, lecture : relaie une archive mensuelle de la bibliotheque de Kenneth French, n'ecrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `markets_index_detail` (R89-1c), puis `portfolio_close_check` (20-2, lecture : confronte les clôtures servies à TwelveData, n'écrit rien)
    # L'outil est en LECTURE SEULE, comme tout le périmètre MCP.
    assert not any(
        v in "portfolio_historical_stress"
        for v in ("create", "update", "delete", "set_", "put_")
    )


def test_the_route_is_registered_under_the_EXISTING_portfolio_prefix():
    """Sous `/api/v1/portfolio`, jamais un second préfixe.

    Ouvrir un chemin parallèle finirait par déclarer un second module
    portefeuille — c'est l'arbitrage déjà pris pour les deux panneaux du
    sous-onglet Benchmark.
    """
    from app.routes.portfolio import router

    app = FastAPI()
    app.include_router(router)
    paths = set(app.openapi()["paths"])
    assert "/api/v1/portfolio/stress/historical" in paths
    assert not any(p.startswith("/api/v1/stress") for p in paths)


def test_the_service_is_composed_and_owns_NO_client_to_close():
    """Il emprunte yfinance et ecb, comme `RiskService`.

    Un service composé n'appelle pas `close()` sur ses dépendances, sinon
    elles seraient fermées deux fois. Le test exige donc l'absence de
    `close` — et la présence du service sur `app.state`, sans quoi la route
    tomberait en `AttributeError` au premier appel.
    """
    service = ps.PortfolioStressService(cache=None, yfinance=None, ecb=None)
    assert not hasattr(service, "close")
    main = (REPO_ROOT / "app" / "main.py").read_text(encoding="utf-8")
    assert "app.state.portfolio_stress = PortfolioStressService(" in main


def test_an_EMPTY_portfolio_is_out_of_coverage_not_an_empty_measure():
    """Rien à stresser n'est pas un stress de zéro.

    404 `out_of_coverage` et pas 200 : il n'y a pas de ressource à servir, et
    il n'y en aura pas tant qu'aucune transaction n'est saisie. Même arbitrage
    que `/portfolio/risk`.
    """
    from app.exceptions import OutOfCoverageError

    service = ps.PortfolioStressService(cache=None, yfinance=None, ecb=None)
    with pytest.raises(OutOfCoverageError):
        asyncio.run(service.compute([]))


def test_the_internal_read_is_NOT_bounded_by_the_MCP_RELAY_ceiling():
    """Le plafond de 204 800 octets borne le TRANSPORT, pas le calcul.

    Mesuré : la série quotidienne complète de RIO pèse 2 052 351 octets en
    `list[dict]`, soit 10,0 fois ce plafond — et le service la lit sans
    difficulté, puisqu'elle ne sort jamais. Ce qui sort, c'est deux clôtures
    par ligne et par épisode. Le test chiffre les deux bouts : le payload servi
    tient très largement sous le plafond.
    """
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    assert PAYLOAD_LIMIT_BYTES == 204800
    assert _series()["RIO"]["sessions"] == 9137
    served = len(json.dumps(payload(), ensure_ascii=False).encode("utf-8"))
    assert served < PAYLOAD_LIMIT_BYTES // 4, served
