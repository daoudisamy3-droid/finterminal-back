"""Cônes de volatilité réalisée — SITUER, jamais prévoir.

Un cône répond à une seule question : **où se situe la volatilité réalisée du
moment dans son PROPRE historique ?** Pour plusieurs longueurs de fenêtre, il
sert la distribution de la volatilité réalisée glissante sur tout l'historique
disponible (min, p25, médiane, p75, max), la valeur COURANTE de cette même
fenêtre, et le percentile de cette valeur dans cette distribution.

Ce n'est **pas** une prévision — rien ici n'estime un paramètre, ne suppose une
loi, ni ne projette un horizon. C'est la différence de fond avec le bloc
`garch` de `/ticker/{s}/volatility`, qui ajuste un modèle et sert un H+1. Les
deux vivent sur le même onglet et ne se remplacent pas.

Aucun verdict
-------------

Une volatilité au 95ᵉ percentile de son histoire est une coordonnée, pas un
avis : elle ne dit ni ce que la volatilité va faire ensuite, ni si son niveau
est souhaitable pour qui que ce soit. Le vocabulaire servi est donc strictement
descriptif — un percentile, deux comptes, des quantiles nommés — et
`tests/test_volatility_cones.py::test_no_text_SERVED_by_this_case_carries_a
_VERDICT` balaie les textes réellement servis à la recherche de la quarantaine
de mots de couleur sémantique que le dépôt proscrit. Même doctrine que
`/quality`, qui sert des seuils de littérature et jamais de zone nommée, et que
le positionnement CFTC, dont le document de décision interdit explicitement un
adjectif de superlatif.

Corollaire du balayage, et il vaut comme règle de méthode : **ce module ne peut
pas citer les mots qu'il interdit**, même pour dire qu'il les interdit. La liste
vit dans le test, et nulle part ailleurs — un texte servi qui énumère ses
propres interdits est exactement le faux positif qui fait désactiver un
garde-fou.

Trois conventions héritées, aucune réinventée
---------------------------------------------

1. **La série est celle de `/volatility` et de `/risk-metrics`** :
   `YFinanceService.get_history(..., interval="1d")`, puis `parse_closes` et
   `simple_returns` de `app/services/risk.py`. La volatilité d'une fenêtre est
   `annualized_volatility_pct` de ce même module — pas une seconde écriture de
   la même formule. `rolling_annualized_volatility_pct` ne fait que l'appliquer
   en glissant, et un test exige l'égalité des deux chemins à `1e-12` près sur
   chaque fenêtre : **deux constructions de série divergeraient un jour sans
   crier.**
2. **La bougie du jour est EXCLUE.** `as_of` est la dernière séance close du
   marché du ticker, et l'horloge est **injectée** — lue une fois par l'appelant
   et passée en paramètre, jamais relue au milieu du calcul.
3. **`null` n'est jamais `0`.** Une fenêtre dont l'historique est trop court
   sort à `null`, avec sa raison nommée et **les deux comptes** — observations
   disponibles et observations requises — exactement comme
   `/portfolio/performance` sert ses ratios sous seuil.

La devise : celle de COTATION, et c'est tout
--------------------------------------------

Aucune conversion de change, comme `/volatility` et pour la même raison : hors
contexte portefeuille, la part EUR/USD d'une ligne en euros est du bruit
importé. Le chiffre n'est donc **pas** comparable à
`volatility_annualized_pct.eur` de `/portfolio/risk`, qui répond à une autre
question. `params.measured_in` et `currency` le disent dans le payload.

Le QUOTIDIEN seul, et c'est mesuré
----------------------------------

Les deux séries de Yahoo se contredisent sur Londres : sur tout l'historique de
RIO.L, **61 seaux hebdomadaires sur 1 998, soit 3,05 %**, portent une OUVERTURE
qu'aucune séance du quotidien ne porte, et les 61 tombent sur un premier jour de
seau férié ; **0 sur 2 392** pour AAPL, et la clôture coïncide toujours des deux
côtés. Le cône ne lit donc que l'intervalle `1d`, et `params.interval_reason`
porte la mesure dans le payload.

Et la sous-unité ne change RIEN à l'invariance, mais la reconstruction du coupon
change le chiffre
-------------------------------------------------------------------------------

Deux questions que « la volatilité de rendements est invariante d'unité »
confond. L'invariance d'échelle est **vérifiée** et non supposée : le cône de
RIO.L calculé sur la série en pence et sur la même série divisée par cent
coïncide à `1e-13` près sur les huit fenêtres. Ce qui déplace le chiffre, c'est
la RECONSTRUCTION du rendement total, qui n'est pas un effet d'unité : sur la
fenêtre de 60, le cône de RIO.L passe de 23,9547 % (prix seul) à 22,5108 %
(série servie), soit **1,4439 point**, contre **0,0224 point** sur AAPL — un
facteur 64, et c'est exactement la ligne que `docs/pence-total-return.md`
protège.

Mesures : `docs/phase0/volatility-cones.md`, décision :
`docs/volatility-cones.md`.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Any, Mapping, Sequence

import numpy as np

from app.services.risk import (
    ANNUALIZATION_FACTOR,
    annualized_volatility_pct,
    simple_returns,
)
from app.services.total_return import adjustment_rule, adjustment_rule_block

# --- Constantes de forme -----------------------------------------------------

#: Version de forme PROPRE à ce payload. Elle entre dans la clé de cache
#: (`build_cone_cache_key`), donc le bump n'est jamais documentaire : sans lui,
#: un ticker déjà chaud servirait l'ancienne forme jusqu'à expiration du TTL.
#: Une version par payload, jamais une pour deux — bumper celle de
#: `/volatility` prétendrait que le GARCH a changé.
#: **v2** : `session_check` (D90-3).
CONE_SHAPE_VERSION = "v2"

#: Tout l'historique servi par la source. Ce n'est PAS le `5y` de `/volatility`
#: ni le `10y` de `/risk-metrics`, et l'écart est le cœur de la case : un cône
#: situe la volatilité du moment dans son PROPRE historique, donc le plus long
#: dont on dispose. Mesuré : AAPL depuis 1980-12-12, RIO.L depuis 1988-07-01.
LOOKBACK_PERIOD = "max"

#: Longueurs de fenêtre servies, en séances. Huit paliers du très court au
#: plus-d'un-an, chacun avec son propre seuil (cf. `observations_required`).
WINDOWS: tuple[int, ...] = (10, 20, 30, 60, 90, 120, 180, 252)

#: L'estimateur est le close-to-close, et il est NOMMÉ dans le payload parce
#: qu'il y en a d'autres. Les estimateurs à fourchette (Parkinson,
#: Garman-Klass, Rogers-Satchell, Yang-Zhang) ne sont PAS servis, et le motif
#: est mesuré plutôt que doctrinal : sur RIO.L, **20,07 %** des séances
#: (1 970 sur 9 814) portent `High == Low`, donc une fourchette nulle qu'aucun
#: logarithme de rapport n'accepte, et **9** séances servent un `Close` hors de
#: `[Low ; High]` (1 sur AIXA.DE, 0 sur les cinq autres cotations du panel).
#: Une fourchette nulle forcerait soit la perte de l'observation, soit un zéro
#: qui n'est pas une volatilité nulle — la doctrine `null ≠ 0` appliquée à une
#: colonne. S'y ajoute qu'ils liraient `Open`, `High` et `Low`, c'est-à-dire une
#: SECONDE construction de série là où le dépôt n'en entretient qu'une.
#: Mesures : `docs/phase0/volatility-cones.md` §6.
ESTIMATOR = "close_to_close"

#: Les trois quantiles de corps du cône. Min et max sont servis à côté, et ils
#: ne sont PAS des quantiles : ce sont deux observations, dont la valeur
#: s'étend mécaniquement avec la longueur de l'historique. Ils portent donc
#: leur date (`min_session`, `max_session`), que les quantiles n'ont pas.
QUANTILES: tuple[float, ...] = (0.25, 0.50, 0.75)

#: Méthode de quantile, nommée parce qu'elles ne donnent pas le même chiffre.
QUANTILE_METHOD = "linear_interpolation"

#: Nombre minimal de fenêtres NON CHEVAUCHANTES exigé pour servir une fenêtre.
#:
#: Le seuil ne porte pas sur le nombre d'observations glissantes, et c'est la
#: décision centrale du chantier. 205 fenêtres glissantes de 252 séances tirées
#: de 457 séances d'historique ne sont pas 205 observations : elles se
#: recouvrent à 99,6 % et ne couvrent qu'une fois et demie la fenêtre
#: elle-même. Ce qui compte est le nombre de fenêtres réellement disjointes,
#: `⌊rendements / W⌋`.
#:
#: La valeur est posée sur un critère de RECOUVREMENT, et pas sur un critère de
#: convergence d'estimateur — celui-là a été mesuré INATTEIGNABLE. Le critère
#: `CV ≤ 20 %` qui a produit `MIN_SESSIONS_DISPERSION` pour
#: `/portfolio/performance` ne passe à aucun `k` jusqu'à 20 inclus : ce que le
#: CV capte ici est la dispersion des RÉGIMES de l'historique, pas le bruit
#: d'estimation d'un paramètre. Un cône n'estime rien, il décrit.
#:
#: Le critère retenu est arithmétique et mesurable : la fenêtre courante est
#: comparée à `N = k·W − W + 1` fenêtres dont `W` la recouvrent (elle-même
#: comprise, puisque le percentile l'inclut). Part recouvrante ≤ **25 %**,
#: c'est-à-dire au moins trois quarts du jeu de comparaison disjoint, tenue sur
#: les huit fenêtres à partir de `k = 5` (**24,4 %** sur la fenêtre de 10,
#: **25,0 %** sur celle de 252) et jamais avant — **99,6 %** à `k = 2`.
#: Ce que le seuil achète, mesuré sur 500 tirages de blocs contigus : la part
#: des cas où la fenêtre courante est l'extrême de sa propre distribution, donc
#: où le percentile n'ordonne rien, tombe de **43,2 %** à **12,4 %** sur la
#: fenêtre de 10 et de **23,4 %** à **9,0 %** sur celle de 252.
#: Mesures : `docs/phase0/volatility-cones.md` §2.
MIN_INDEPENDENT_WINDOWS = 5

#: Raison machine d'une fenêtre refusée. Une seule, et elle ne se confond pas
#: avec le `insufficient_history` du GARCH : celle-ci porte sur la longueur de
#: l'historique relativement à UNE fenêtre, pas sur l'estimation d'un modèle.
REASON_INSUFFICIENT_HISTORY = "insufficient_history"

STATUS_COMPUTED = "computed"

#: Définition du percentile, servie en clair : la part des fenêtres glissantes
#: dont la volatilité est inférieure ou égale à la courante, **courante
#: incluse**. C'est exactement la convention de `percentile_3y` du
#: positionnement CFTC — deux percentiles du dépôt qui se liraient
#: différemment seraient deux grandeurs sous un seul mot.
PERCENTILE_DEFINITION = (
    "part des fenêtres glissantes de l'historique dont la volatilité réalisée "
    "est inférieure ou égale à la fenêtre courante, courante INCLUSE "
    "(100 = plus haut de l'historique disponible)"
)

#: Pourquoi le quotidien seul. Les deux chiffres sont mesurés et le document de
#: mesure est nommé — un lecteur de l'API n'a pas à ouvrir le dépôt.
INTERVAL_REASON = (
    "les deux séries de la source se contredisent sur Londres : sur tout "
    "l'historique de RIO.L, 61 seaux hebdomadaires sur 1 998 — soit 3,05 % — "
    "portent une ouverture qu'aucune séance du quotidien ne porte, et les 61 "
    "tombent sur un premier jour de seau férié ; 0 sur 2 392 pour AAPL. La "
    "clôture, elle, coïncide toujours des deux côtés. Le cône ne lit donc que "
    "l'intervalle 1d (mesuré, docs/phase0/volatility-cones.md)."
)

#: La note servie dans le payload. Elle énonce ce que le cône EST et ce qu'il
#: n'est pas, sans une once de jugement sur le chiffre.
CONE_NOTE = (
    "Un cône situe la volatilité réalisée du moment dans la distribution de la "
    "même mesure sur tout l'historique disponible du titre. Un percentile est "
    "une coordonnée, pas un avis : il ne dit ni ce que la volatilité va faire, "
    "ni si son niveau est souhaitable. Chaque fenêtre porte son propre seuil, "
    "et une fenêtre sous le seuil sort à null avec ses deux comptes plutôt "
    "qu'avec un chiffre bâti sur des fenêtres qui se recouvrent presque "
    "entièrement. Mesures : docs/phase0/volatility-cones.md."
)


# --- Seuils ------------------------------------------------------------------


def observations_required(window: int) -> int:
    """Observations glissantes exigées pour servir une fenêtre de `window`.

    Traduction du seuil réel — `MIN_INDEPENDENT_WINDOWS` fenêtres disjointes —
    dans l'unité que le payload sert. Avec `k` fenêtres disjointes on dispose de
    `k·W` rendements, donc de `k·W − W + 1` fenêtres glissantes.

    Les deux comptes sont servis côte à côte (`observations`,
    `observations_required`) : un seuil annoncé sans la valeur qu'il refuse
    oblige le lecteur à deviner de combien il manque.
    """
    return MIN_INDEPENDENT_WINDOWS * window - window + 1


def independent_windows(returns_count: int, window: int) -> int:
    """Nombre de fenêtres NON CHEVAUCHANTES de `window` dans `returns_count`."""
    if window <= 0:
        return 0
    return returns_count // window


# --- Volatilité réalisée glissante -------------------------------------------


def rolling_annualized_volatility_pct(
    returns: Mapping[date, float], window: int
) -> dict[date, float]:
    """Volatilité réalisée annualisée en %, fenêtre glissante de `window`.

    Clé = **dernière séance de la fenêtre**, valeur = écart-type empirique
    (`ddof=1`) des `window` rendements qui s'y terminent, annualisé par
    `√252` et porté en points de pourcentage.

    C'est la MÊME convention que `risk.annualized_volatility_pct`, et ce n'est
    pas une promesse : `tests/test_volatility_cones.py` compare les deux
    chemins fenêtre par fenêtre à `1e-12` près. Le passage par numpy n'est là
    que pour le temps de calcul — 46 ans d'AAPL font 11 548 rendements et huit
    fenêtres, soit ~8,8 millions de termes par appel en Python pur.

    Une fenêtre non finie (rendement `NaN` dans la série, qui ne devrait jamais
    arriver après `parse_closes`) est **écartée**, jamais servie à zéro.
    """
    if window < 2:
        return {}
    days = sorted(returns)
    if len(days) < window:
        return {}
    values = np.asarray([returns[d] for d in days], dtype=float)
    blocks = np.lib.stride_tricks.sliding_window_view(values, window)
    stdev = blocks.std(axis=1, ddof=1)
    scale = math.sqrt(ANNUALIZATION_FACTOR) * 100
    out: dict[date, float] = {}
    for offset, raw in enumerate(stdev):
        if not math.isfinite(float(raw)):
            continue
        out[days[window - 1 + offset]] = float(raw) * scale
    return out


def percentile_of(values: Sequence[float], current: float) -> float:
    """Percentile de `current` dans `values`, convention `PERCENTILE_DEFINITION`.

    `current` est supposé appartenir à `values` — c'est la dernière fenêtre de
    l'historique, pas une valeur étrangère. D'où le « courante incluse » : le
    plus haut de l'historique rend exactement 100, jamais 99,99.
    """
    total = len(values)
    if total == 0:
        return float("nan")
    below_or_equal = sum(1 for v in values if v <= current)
    return 100.0 * below_or_equal / total


# --- Une ligne de cône -------------------------------------------------------


def cone_row(returns: Mapping[date, float], window: int) -> dict[str, Any]:
    """Une ligne de cône : la distribution, la valeur courante, le percentile.

    Rend toujours la forme COMPLÈTE, refus compris. Un champ qui apparaît et
    disparaît selon le cas force le consommateur à tester sa présence avant sa
    valeur, et c'est là que naissent les `?? 0` que ce dépôt a déjà payés.
    """
    returns_count = len(returns)
    available = max(returns_count - window + 1, 0)
    required = observations_required(window)
    disjoint = independent_windows(returns_count, window)

    if available < required:
        return _refused_row(window, available, required, disjoint)

    rolling = rolling_annualized_volatility_pct(returns, window)
    if len(rolling) < required:
        # Peut arriver si des fenêtres ont été écartées pour non-finitude.
        return _refused_row(window, len(rolling), required, disjoint)

    days = sorted(rolling)
    series = [rolling[d] for d in days]
    array = np.asarray(series, dtype=float)
    last_day = days[-1]
    current = rolling[last_day]

    q25, q50, q75 = (
        float(np.quantile(array, q, method="linear")) for q in QUANTILES
    )
    lowest_day = days[int(np.argmin(array))]
    highest_day = days[int(np.argmax(array))]

    return {
        "window_sessions": window,
        "status": STATUS_COMPUTED,
        "reason": None,
        "observations": len(series),
        "observations_required": required,
        "independent_windows": disjoint,
        "independent_windows_required": MIN_INDEPENDENT_WINDOWS,
        "current": {
            "annualized_pct": current,
            "percentile": percentile_of(series, current),
            "window_first_session": days[-1].isoformat()
            if len(days) == 1
            else _window_start(returns, last_day, window),
            "window_last_session": last_day.isoformat(),
        },
        "distribution": {
            "min_pct": float(array.min()),
            "p25_pct": q25,
            "median_pct": q50,
            "p75_pct": q75,
            "max_pct": float(array.max()),
        },
        # Min et max ne sont pas des quantiles : ce sont deux séances réelles,
        # et leur date est la seule chose qui empêche de les lire comme des
        # bornes de la distribution. La clé ne s'appelle PAS `extremes` : le
        # mot « extrême » est banni de tous les textes servis de cette case
        # (c'est le mot que la doctrine CFTC refuse), et un test le balaie en
        # mot entier — une clé structurelle ne doit pas lui ouvrir une porte.
        "min_max_sessions": {
            "min_window_last_session": lowest_day.isoformat(),
            "max_window_last_session": highest_day.isoformat(),
        },
        "first_window_last_session": days[0].isoformat(),
    }


def _window_start(
    returns: Mapping[date, float], last_day: date, window: int
) -> str:
    """Première séance de rendement de la fenêtre qui se termine à `last_day`."""
    days = sorted(returns)
    index = days.index(last_day)
    return days[max(index - window + 1, 0)].isoformat()


def _refused_row(
    window: int, available: int, required: int, disjoint: int
) -> dict[str, Any]:
    """Ligne entièrement `null`, raison nommée, LES DEUX COMPTES servis."""
    return {
        "window_sessions": window,
        "status": REASON_INSUFFICIENT_HISTORY,
        "reason": REASON_INSUFFICIENT_HISTORY,
        "observations": available,
        "observations_required": required,
        "independent_windows": disjoint,
        "independent_windows_required": MIN_INDEPENDENT_WINDOWS,
        "current": {
            "annualized_pct": None,
            "percentile": None,
            "window_first_session": None,
            "window_last_session": None,
        },
        "distribution": {
            "min_pct": None,
            "p25_pct": None,
            "median_pct": None,
            "p75_pct": None,
            "max_pct": None,
        },
        "min_max_sessions": {
            "min_window_last_session": None,
            "max_window_last_session": None,
        },
        "first_window_last_session": None,
    }


# --- Payload -----------------------------------------------------------------


def volatility_cones_payload(
    symbol: str,
    closes: Mapping[date, float],
    currency: str | None,
    timezone_name: str | None,
    *,
    computed_at: datetime,
    windows: Sequence[int] = WINDOWS,
) -> dict[str, Any]:
    """Payload complet, à partir de clôtures DÉJÀ bornées à la dernière close.

    Fonction pure : aucun appel réseau, aucune lecture d'horloge. `computed_at`
    est **injecté**, comme l'instant qui a produit `as_of` chez l'appelant —
    c'est la leçon du défaut de production où deux appelants lisaient deux
    horloges (`datetime.now(timezone.utc).date()` contre `date.today()`).

    Ne lève pas : un historique trop court pour TOUTE fenêtre rend un payload
    dont toutes les lignes sont refusées, et c'est la route qui décide d'en
    faire un 404 (`every_window_refused`).
    """
    returns = simple_returns(closes)
    rows = [cone_row(returns, window) for window in sorted(set(windows))]
    served = [r for r in rows if r["status"] == STATUS_COMPUTED]

    return {
        "symbol": symbol.upper(),
        "as_of": max(closes).isoformat() if closes else None,
        "computed_at": computed_at.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "currency": currency,
        "exchange_timezone": timezone_name,
        "shape_version": CONE_SHAPE_VERSION,
        "params": {
            "lookback_period": LOOKBACK_PERIOD,
            "interval": "1d",
            "interval_reason": INTERVAL_REASON,
            "estimator": ESTIMATOR,
            "return_type": "simple",
            "annualization_factor": ANNUALIZATION_FACTOR,
            "windows": [r["window_sessions"] for r in rows],
            "quantiles": list(QUANTILES),
            "quantile_method": QUANTILE_METHOD,
            "percentile_definition": PERCENTILE_DEFINITION,
            "min_independent_windows": MIN_INDEPENDENT_WINDOWS,
            # Dit dans le payload et pas seulement dans la doc : ce chiffre
            # n'est PAS comparable à `volatility_annualized_pct.eur` de
            # `/portfolio/risk` sur une ligne non-USD.
            "fx_converted": False,
            "measured_in": "quotation_currency",
            "dividend_adjustment": {
                "applied": adjustment_rule(currency),
                **adjustment_rule_block(),
            },
            # Ce que le cône n'est PAS, nommé : un GARCH projette, un cône
            # situe. Les deux vivent sur le même onglet.
            "is_forecast": False,
        },
        "coverage": {
            "sessions": len(closes),
            "returns_used": len(returns),
            "first_session": min(closes).isoformat() if closes else None,
            "last_session": max(closes).isoformat() if closes else None,
            "windows_requested": len(rows),
            "windows_served": len(served),
            "windows_refused": len(rows) - len(served),
        },
        "cones": rows,
        "note": CONE_NOTE,
    }


def every_window_refused(payload: Mapping[str, Any]) -> bool:
    """`True` si aucune fenêtre n'a pu être servie — la route en fait un 404."""
    return (payload.get("coverage") or {}).get("windows_served") == 0
