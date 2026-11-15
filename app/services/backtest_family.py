"""Backtest de la famille du lot 6b — le moteur pur (lot 6b-1).

`CLAUDE.md` n'est pas versionné : la famille, l'univers et les règles
d'exécution sont fixés dans `docs/phase0/backtest-famille.md`, écrit et commité
(`dcd7258`) AVANT qu'aucun rendement d'actif ne soit lu. Ce module les applique
et n'en ajoute aucune ; les deux règles que la Phase 0 ne couvrait pas sont
nommées plus bas, écrites elles aussi avant tout passage sur données réelles.

MESURE, jamais un conseil. Le module rend des rendements, une rotation et la
p-valeur du SPA de Hansen. Il ne dit pas qu'une règle « marche » : sous le seuil,
la conclusion est `not_demonstrated`, jamais « ne bat pas », et la puissance
minimale est servie à côté pour que l'absence de rejet se lise à sa juste taille.

**Pur au sens des I/O.** Il reçoit des séries déjà lues — clôtures quotidiennes,
`DGS3MO`, signal de stress daté — et ne va rien chercher. Le passage unique qui
lit les séries côté serveur est le lot 6b-2.

CE QUE LE MOTEUR FERME, UNE PORTE PAR RÈGLE (Phase 0, §3)
---------------------------------------------------------

- **σ glissant sur 252 séances**, lu sur les seules séances jusqu'à la décision
  incluse. Le σ « toute l'histoire » du lot 9a contient le futur.
- **Rééquilibrage à la clôture de la dernière séance de chaque mois.** Une
  séance est fin de mois si la SUIVANTE change de mois : la dernière séance de
  la série n'en est jamais une, le mois en cours n'étant pas clos.
- **La position d'une séance est décidée à la clôture de la VEILLE**, avec les
  seuls signaux datés de la veille ou avant. Un signal du vendredi agit donc dès
  la séance suivante ; un vendredi férié agit à la clôture de la séance qui le
  suit, jamais avant.
- **Trésorerie au taux `DGS3MO` de la veille / 252.** Un rendement nul ferait
  gagner la référence par construction quand les taux étaient à 5 %.
- **Rendements BRUTS, rotation à côté** (un aller, ½ Σ|Δw| trésorerie comprise,
  annualisée) : aucun coût inventé.

DEUX RÈGLES QUE LA PHASE 0 NE TRANCHAIT PAS, FIXÉES ICI AVANT TOUT RÉSULTAT
--------------------------------------------------------------------------

**1. Un vendredi sans signal garde l'état précédent, et ça se compte.** Un
ajustement qui ne converge pas rend `null` (`macro_regime`, décision 4) ; le
cron aurait servi `null` ce jour-là, et « aucune information neuve » n'est pas
une raison de trader. Le nombre de ces vendredis dans la fenêtre est servi
(`signal_missing_dates`), jamais tu.

**2. Les doublons se constatent sur les RENDEMENTS, pas sur les clés.** La
Phase 0 a mesuré que le plafond ne mord jamais en taille égale sur neuf lignes ;
il peut aussi ne jamais mordre en 1/σ, et alors les candidats 4 et 5 SONT 2 et
3. Deux séries identiques à 1e-12 près forment un seul candidat, et le SPA ne
paie que les candidats distincts — `k` est servi. Tester deux fois la même
série gonflerait le prix du test multiple sans rien essayer de plus.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from datetime import date, timedelta
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from app.services.macro_regime import STRESSED, stress_regime
from app.services.volatility_sizing import LINE_CAP, allocate

#: Les trois axes, chacun réduit à « rien » ou « la règle livrée » (Phase 0 §1).
SIZING = ("equal", "inverse_vol")
CAPS = ("none", "line_20")
REGIMES = ("none", "stress_cash")
MEMBERS = tuple(f"{s}/{c}/{r}" for s in SIZING for c in CAPS for r in REGIMES)
BENCHMARK = "equal/none/none"

SIGMA_WINDOW = 252
SESSIONS_PER_YEAR = 252

#: Le SPA de la Phase 0 §3 : bootstrap stationnaire d'`arch`, graine fixe,
#: p-valeur `consistent`, seuil 5 %. 1 000 tirages = le défaut d'`arch`.
SPA_ALPHA = 0.05
SPA_REPS = 1000
SPA_SEED = 20261115
SPA_PVALUE = "consistent"

#: Un férié obligataire accolé à un week-end laisse `DGS3MO` muet 4 jours.
#: Au-delà d'une semaine, la dernière valeur n'est plus « le taux de la veille ».
MAX_RATE_STALENESS_DAYS = 7

#: Quantiles d'un test unilatéral à 5 % et d'une puissance de 80 %.
_Z_ALPHA = 1.6448536
_Z_POWER_80 = 0.8416212

#: Écart sous lequel deux séries de rendements sont le même candidat.
DUPLICATE_TOLERANCE = 1e-12

CONCLUSION_SHOWN = "outperformance_demonstrated"
CONCLUSION_NOT_SHOWN = "not_demonstrated"


def _finite_positive(value: Any) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value) and value > 0


def aligned_returns(
    closes: Mapping[str, Mapping[date, float]],
) -> tuple[list[date], list[str], np.ndarray, int]:
    """Séances communes à toutes les lignes, et leurs rendements simples.

    Rend `(séances, symboles, rendements, séances_écartées)`. `rendements[j]`
    est le rendement de la séance `séances[j + 1]`. Une séance où une seule
    ligne manque est écartée pour TOUTES — le rendement suivant couvre alors
    deux séances pour chacune, ce qui garde les lignes comparables — et le
    nombre d'écartées est rendu, jamais tu.
    """
    symbols = sorted(closes)
    present = [
        {d for d, v in closes[s].items() if _finite_positive(v)} for s in symbols
    ]
    common = sorted(set.intersection(*present)) if present else []
    union = set.union(*present) if present else set()
    prices = np.array(
        [[float(closes[s][d]) for s in symbols] for d in common], dtype=float
    )
    returns = prices[1:] / prices[:-1] - 1.0 if len(common) > 1 else np.empty((0, 0))
    return common, symbols, returns, len(union) - len(common)


def month_end_indices(days: Sequence[date]) -> set[int]:
    """Indices des séances dont la SUIVANTE tombe dans un autre mois."""
    return {
        i
        for i in range(len(days) - 1)
        if (days[i].year, days[i].month) != (days[i + 1].year, days[i + 1].month)
    }


def target_weights(
    sizing: str, cap: str, sigma_pct: np.ndarray, symbols: Sequence[str]
) -> tuple[np.ndarray, list[str]]:
    """Poids cibles d'un membre, par `volatility_sizing.allocate` du lot 9a.

    La taille égale passe par le même `allocate` avec un σ uniforme : le
    plafond s'y applique par le même code. Aucun secteur n'est transmis — la
    famille n'a pas d'axe sectoriel, et chaque fonds EST un secteur. Un plafond
    infaisable (N × 20 % < 100 %) laisserait du budget non investi : refusé.
    """
    if sizing == "equal":
        sigma = {s: 1.0 for s in symbols}
    else:
        sigma = {s: float(v) for s, v in zip(symbols, sigma_pct)}
    res = allocate(
        sigma,
        sectors={s: None for s in symbols},
        line_cap=LINE_CAP if cap == "line_20" else 1.0,
    )
    if res["lines_refused"]:
        raise ValueError(f"σ inutilisable : {sorted(res['lines_refused'])}")
    weights = np.array([res["weights"][s] for s in symbols], dtype=float)
    total = weights.sum()
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"plafond infaisable : poids investis {total:.6f}")
    # `allocate` arrondit à 1e-8 : on renormalise l'arrondi, rien d'autre.
    return weights / total, list(res["binding"])


def _state_by_session(
    days: Sequence[date], signals: Mapping[date, bool | None]
) -> tuple[list[bool | None], list[date]]:
    """État connu à la clôture de chaque séance : dernier signal NON nul daté
    de la séance ou avant (règle 1). Rend aussi les dates des signaux nuls."""
    dated = sorted(signals.items())
    missing = [d for d, s in dated if s is None]
    state: bool | None = None
    out: list[bool | None] = []
    k = 0
    for day in days:
        while k < len(dated) and dated[k][0] <= day:
            if dated[k][1] is not None:
                state = bool(dated[k][1])
            k += 1
        out.append(state)
    return out, missing


class _CashRate:
    """Le taux `DGS3MO` de la veille, en rendement d'une séance."""

    def __init__(self, rate_pct: Mapping[date, float]):
        rows = sorted((d, float(v)) for d, v in rate_pct.items()
                      if isinstance(v, (int, float)) and math.isfinite(v))
        self._dates = [d for d, _ in rows]
        self._values = [v for _, v in rows]

    def session_return(self, eve: date) -> float:
        k = bisect_right(self._dates, eve)
        if k == 0:
            raise ValueError(f"aucun taux DGS3MO publié au {eve.isoformat()}")
        published = self._dates[k - 1]
        if (eve - published).days > MAX_RATE_STALENESS_DAYS:
            raise ValueError(
                f"DGS3MO muet depuis le {published.isoformat()} au {eve.isoformat()}"
            )
        return self._values[k - 1] / 100.0 / SESSIONS_PER_YEAR


def _simulate(
    member: str,
    days: Sequence[date],
    symbols: Sequence[str],
    returns: np.ndarray,
    month_ends: set[int],
    state: Sequence[bool | None],
    cash: _CashRate,
    start: int,
) -> dict[str, Any]:
    sizing, cap, regime = member.split("/")
    n = len(symbols)
    to_cash = np.zeros(n + 1)
    to_cash[-1] = 1.0
    weights: np.ndarray | None = None
    target = np.zeros(n + 1)
    previous_stressed: bool | None = None
    turnover = 0.0
    rebalances = binding_rebalances = stressed_sessions = 0
    out = np.empty(len(days) - 1 - start)

    for i, t in enumerate(range(start, len(days) - 1)):
        # Décision à la clôture de `days[t]`, rendement de la séance `t + 1`.
        if t == start or t in month_ends:
            sigma = returns[t - SIGMA_WINDOW:t].std(axis=0, ddof=1)
            sigma_pct = sigma * math.sqrt(SESSIONS_PER_YEAR) * 100.0
            risky, binding = target_weights(sizing, cap, sigma_pct, symbols)
            target = np.append(risky, 0.0)
            rebalances += 1
            binding_rebalances += bool(binding)
        stressed = regime == "stress_cash" and bool(state[t])
        desired = to_cash if stressed else target
        if weights is None:
            weights = desired.copy()
        elif t in month_ends or stressed != previous_stressed:
            turnover += 0.5 * float(np.abs(desired - weights).sum())
            weights = desired.copy()
        previous_stressed = stressed
        stressed_sessions += stressed

        cash_return = cash.session_return(days[t]) if weights[-1] > 0 else 0.0
        growth = np.append(1.0 + returns[t], 1.0 + cash_return)
        portfolio = float(weights @ growth) - 1.0
        out[i] = portfolio
        weights = weights * growth / (1.0 + portfolio)

    years = len(out) / SESSIONS_PER_YEAR
    return {
        "returns": out,
        "rebalances": rebalances,
        "cap_binding_rebalances": binding_rebalances,
        "stressed_share": round(stressed_sessions / len(out), 6) if len(out) else None,
        "turnover_annual": round(turnover / years, 6) if years else None,
    }


def _performance(r: np.ndarray) -> dict[str, Any]:
    n = len(r)
    growth = float(np.prod(1.0 + r))
    return {
        "observations": n,
        "annualized_return": round(growth ** (SESSIONS_PER_YEAR / n) - 1.0, 8),
        "annualized_volatility": round(
            float(r.std(ddof=1)) * math.sqrt(SESSIONS_PER_YEAR), 8
        ),
    }


def _active(r: np.ndarray, benchmark: np.ndarray) -> dict[str, Any]:
    d = r - benchmark
    sd = float(d.std(ddof=1))
    return {
        "tracking_error": round(sd * math.sqrt(SESSIONS_PER_YEAR), 8),
        # `null` et non 0 : une série identique à la référence n'a pas d'IR.
        "information_ratio": (
            round(float(d.mean()) / sd * math.sqrt(SESSIONS_PER_YEAR), 6)
            if sd > 0 else None
        ),
    }


def min_detectable_ir(observations: int) -> float | None:
    """IR annuel qu'un test t unilatéral à UN candidat détecte à 80 %.

    Borne BASSE pour le SPA : payer K candidats coûte environ 0,1 d'IR de plus
    sur cette famille (Phase 0 §4, simulée). Servie pour que « non démontré »
    se lise avec la taille d'effet qu'il était possible de voir.
    """
    if observations <= 0:
        return None
    return round(
        (_Z_ALPHA + _Z_POWER_80) * math.sqrt(SESSIONS_PER_YEAR / observations), 6
    )


def spa_test(
    benchmark: np.ndarray,
    candidates: Mapping[str, np.ndarray],
    reps: int = SPA_REPS,
    seed: int = SPA_SEED,
) -> dict[str, Any]:
    """Le SPA de Hansen sur rendements quotidiens (pertes = −rendement)."""
    from arch.bootstrap import SPA  # import paresseux : `arch` coûte au démarrage

    keys = list(candidates)
    spa = SPA(
        -np.asarray(benchmark, dtype=float),
        np.column_stack([-np.asarray(candidates[k], dtype=float) for k in keys]),
        reps=reps,
        seed=seed,
    )
    spa.compute()
    pvalues = {k: round(float(v), 6) for k, v in spa.pvalues.items()}
    rejected = pvalues[SPA_PVALUE] < SPA_ALPHA
    observations = len(benchmark)
    return {
        "test": "hansen_spa",
        "bootstrap": "stationary",
        "block_size": int(spa.block_size),
        "reps": reps,
        "seed": seed,
        "alpha": SPA_ALPHA,
        "pvalue_type": SPA_PVALUE,
        "pvalues": pvalues,
        "observations": observations,
        "k": len(keys),
        "candidates_tested": keys,
        "rejected": rejected,
        "conclusion": CONCLUSION_SHOWN if rejected else CONCLUSION_NOT_SHOWN,
        "min_detectable_ir_80_single_candidate": min_detectable_ir(observations),
    }


def run_family(
    closes: Mapping[str, Mapping[date, float]],
    cash_rate_pct: Mapping[date, float],
    stress_signals: Mapping[date, bool | None],
    spa_reps: int = SPA_REPS,
    spa_seed: int = SPA_SEED,
) -> dict[str, Any]:
    """Rejoue les huit membres sur une fenêtre commune, puis le SPA.

    `closes` : clôtures ajustées par symbole et par séance. `cash_rate_pct` :
    `DGS3MO` en pourcent par date de publication. `stress_signals` : `True`
    (stress), `False` (calme) ou `None` (ajustement sans résultat), datés du
    jour où le signal est connu — cf. `stress_signal_as_of`.

    La fenêtre commence à la première fin de mois où le σ glissant ET un état
    de régime existent : les huit membres sont mesurés sur les MÊMES séances,
    sans quoi le SPA comparerait des histoires différentes.
    """
    days, symbols, returns, dropped = aligned_returns(closes)
    month_ends = month_end_indices(days)
    state, missing = _state_by_session(days, stress_signals)
    starts = [m for m in sorted(month_ends)
              if m >= SIGMA_WINDOW and state[m] is not None]
    if not starts:
        raise ValueError(
            "aucune fin de mois avec 252 rendements et un état de régime connu"
        )
    start = starts[0]
    cash = _CashRate(cash_rate_pct)

    runs = {
        m: _simulate(m, days, symbols, returns, month_ends, state, cash, start)
        for m in MEMBERS
    }
    bench = runs[BENCHMARK]["returns"]

    groups: dict[str, list[str]] = {}
    for m in MEMBERS:
        for head in groups:
            if np.max(np.abs(runs[m]["returns"] - runs[head]["returns"])) <= DUPLICATE_TOLERANCE:
                groups[head].append(m)
                break
        else:
            groups[m] = [m]
    bench_head = next(h for h, ms in groups.items() if BENCHMARK in ms)
    distinct = [h for h in groups if h != bench_head]

    strategies: dict[str, Any] = {}
    for m, run in runs.items():
        row = {k: v for k, v in run.items() if k != "returns"}
        row.update(_performance(run["returns"]))
        if m != BENCHMARK:
            row["active"] = _active(run["returns"], bench)
        strategies[m] = row

    evaluated = days[start + 1:]
    window_missing = [d for d in missing if evaluated and d <= evaluated[-1]
                      and d >= days[start]]
    return {
        "symbols": symbols,
        "sessions_common": len(days),
        "sessions_dropped": dropped,
        "first_session": days[0].isoformat(),
        "evaluation_start": evaluated[0].isoformat() if evaluated else None,
        "last_session": days[-1].isoformat(),
        "observations": len(bench),
        "benchmark": BENCHMARK,
        "members": list(MEMBERS),
        "duplicates": {h: ms for h, ms in groups.items() if len(ms) > 1},
        "candidates_distinct": distinct,
        "signal_missing_dates": len(window_missing),
        "strategies": strategies,
        "spa": spa_test(
            bench, {h: runs[h]["returns"] for h in distinct},
            reps=spa_reps, seed=spa_seed,
        ) if distinct else None,
        "dates": [d.isoformat() for d in evaluated],
        "returns": {m: runs[m]["returns"].tolist() for m in MEMBERS},
    }


def fridays(first: date, last: date) -> list[date]:
    """Les vendredis de `first` à `last` inclus — les dates de décision du filtre."""
    day = first + timedelta(days=(4 - first.weekday()) % 7)
    out = []
    while day <= last:
        out.append(day)
        day += timedelta(days=7)
    return out


def stress_signal_as_of(
    rows: Sequence[tuple[str, float]],
    decision_dates: Sequence[date],
    publication_lag_days: int,
    fit: Callable[[Sequence[tuple[str, float]]], Mapping[str, Any]] = stress_regime,
) -> dict[date, bool | None]:
    """Rejoue le cron : à chaque date, un ajustement sur le seul publié.

    Les PARAMÈTRES du Markov estimés sur toute la série sauraient que 2008 et
    2020 ont existé (Phase 0 §3) ; on réajuste donc `stress_regime` à chaque
    date de décision sur les observations datées d'au moins
    `publication_lag_days` jours plus tôt, et on lit sa DERNIÈRE probabilité.
    Le délai de publication n'a pas de défaut : il se cite depuis le calendrier
    de l'éditeur de la série, au passage qui l'appelle (lot 6b-2).
    """
    parsed = sorted((date.fromisoformat(d), d, v) for d, v in rows)
    keys = [p[0] for p in parsed]
    out: dict[date, bool | None] = {}
    for decision in decision_dates:
        k = bisect_right(keys, decision - timedelta(days=publication_lag_days))
        res = fit([(iso, v) for _, iso, v in parsed[:k]])
        regime = res.get("regime")
        out[decision] = None if regime is None else regime == STRESSED
    return out
