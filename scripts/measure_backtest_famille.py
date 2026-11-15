"""Phase 0 — lot 6b : la famille du backtest, son univers, et la puissance du SPA.

Arbitrage `#189` (Daoudi, 2026-11-15 : « crée une famille et mesure si c'est la
meilleure option ») : la famille est faite des variantes des règles DÉJÀ
livrées, sur un univers fixé d'avance. Cette Phase 0 l'écrit AVANT tout
résultat, puis mesure si le SPA de Hansen peut conclure sur la profondeur
d'historique disponible. AUCUN rendement d'un actif n'est lu ici : la
puissance se mesure sur des séries SIMULÉES, de rapport d'information connu.

Trois sous-mesures :

1. `famille`   — les candidats, leur référence, et les doublons que l'univers
                 impose par construction (taille égale sur 9 lignes = 11,1 %,
                 sous le plafond de 20 % : le plafond n'y mord jamais).
2. `univers`   — la profondeur des neuf ETF, figée dans
                 `docs/phase0/backtest-famille-univers.json` (MCP
                 `ticker_ohlcv`, `1month`, `max`, lu le 2026-11-15).
3. `puissance` — taux de rejet du SPA (p « consistent » < 5 %) quand UN
                 candidat a un rapport d'information annuel `ir` contre la
                 référence et les autres zéro. Graine fixe, processus
                 parallèles. Long : ~10 min sur le poste.

Sous-mesures positionnelles : `python -m scripts.measure_backtest_famille famille`.
Sans argument, les trois.
"""

from __future__ import annotations

import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE = ROOT / "docs" / "phase0" / "backtest-famille-univers.json"
SEED = 20261115
ALPHA = 0.05
SESSIONS_PER_YEAR = 252

#: Les trois axes de la famille, chacun réduit à « la règle livrée » ou « rien ».
#: Aucune variante de paramètre : relever un plafond ou déplacer le seuil de 0,5
#: serait une recherche de paramètre, exactement ce que le SPA doit payer.
AXES = {
    "sizing": ("equal", "inverse_vol"),   # lot 9a : 1/σ, σ propre à la ligne
    "cap": ("none", "line_20"),           # lot 9a : LINE_CAP = 0,20 par sous-jacent
    "regime": ("none", "stress_cash"),    # lot 10a : p filtrée > 0,5 -> trésorerie
}
BENCHMARK = {"sizing": "equal", "cap": "none", "regime": "none"}
#: Les neuf Select Sector SPDR présents à leur lancement commun (déc. 1998).
#: XLRE (2015) et XLC (2018) sont hors univers par la RÈGLE, pas par le résultat.
SYMBOLS = ("XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY")
#: Fenêtre du σ glissant et chauffe : le σ « toute l'histoire » du lot 9a
#: verrait le futur dans un backtest.
SIGMA_WINDOW = 252


def _key(c: dict[str, str]) -> str:
    return "/".join(c[a] for a in AXES)


def measure_famille() -> dict[str, Any]:
    members = [
        {"sizing": s, "cap": c, "regime": r}
        for s in AXES["sizing"] for c in AXES["cap"] for r in AXES["regime"]
    ]
    equal_weight = 1 / len(SYMBOLS)
    # Doublon par construction : en taille égale, le plafond ne mord que si
    # 1/N > 20 %, donc jamais à N = 9. Le candidat plafonné EST le non plafonné.
    def canonical(c: dict[str, str]) -> dict[str, str]:
        if c["sizing"] == "equal" and equal_weight <= 0.20:
            return {**c, "cap": "none"}
        return c
    distinct: dict[str, list[str]] = {}
    for m in members:
        distinct.setdefault(_key(canonical(m)), []).append(_key(m))
    candidates = [k for k in distinct if k != _key(BENCHMARK)]
    return {
        "axes": {a: list(v) for a, v in AXES.items()},
        "members": len(members),
        "benchmark": _key(BENCHMARK),
        "equal_weight": round(equal_weight, 4),
        "duplicates": {k: v for k, v in distinct.items() if len(v) > 1},
        "distinct_candidates": candidates,
        "k_distinct": len(candidates),
        "k_upper_bound": len(members) - 1,
    }


def measure_univers() -> dict[str, Any]:
    raw = json.loads(UNIVERSE.read_text(encoding="utf-8"))
    rows = raw["rows"]
    assert tuple(r["symbol"] for r in rows) == SYMBOLS, "univers figé différent"
    common_first = max(r["first_month"] for r in rows)
    common_last = min(r["last_month"] for r in rows)
    years = (int(common_last[:4]) - int(common_first[:4])
             + (int(common_last[5:7]) - int(common_first[5:7])) / 12)
    sessions = round(years * SESSIONS_PER_YEAR)
    return {
        "symbols": len(rows),
        "common_first_month": common_first,
        "common_last_month": common_last,
        "null_closes": sum(r["null_closes"] for r in rows),
        "years": round(years, 2),
        "sessions_approx": sessions,
        "sessions_after_sigma_warmup": sessions - SIGMA_WINDOW,
    }


def n_for_power(ir: float, power: float = 0.80) -> int:
    """Séances qu'un test t unilatéral à UN candidat exige — la borne basse."""
    z_a, z_b = 1.6448536, {0.80: 0.8416212}[power]
    daily = ir / math.sqrt(SESSIONS_PER_YEAR)
    return math.ceil(((z_a + z_b) / daily) ** 2)


def _cell(args: tuple[int, int, float, float, int, int, int]) -> dict[str, Any]:
    from arch.bootstrap import SPA  # noqa: PLC0415

    n, k, ir, rho, sims, reps, seed = args
    rng = np.random.default_rng(seed)
    te = 0.01  # l'échelle se simplifie : seul le rapport moyenne / écart compte
    mu = np.zeros(k)
    mu[0] = ir / math.sqrt(SESSIONS_PER_YEAR) * te
    cov = te ** 2 * (rho * np.ones((k, k)) + (1 - rho) * np.eye(k))
    chol = np.linalg.cholesky(cov)
    rejects = 0
    for i in range(sims):
        # Écarts quotidiens candidat − référence. Pertes = −rendement, donc la
        # référence a une perte nulle et le candidat la perte −écart.
        d = mu + rng.standard_normal((n, k)) @ chol.T
        spa = SPA(np.zeros(n), -d, reps=reps, seed=seed + i + 1)
        spa.compute()
        rejects += float(spa.pvalues["consistent"]) < ALPHA
    return {"n": n, "k": k, "ir": ir, "rho": rho, "sims": sims,
            "power": round(rejects / sims, 3)}


def measure_puissance(sims: int = 200, reps: int = 500) -> dict[str, Any]:
    full = measure_univers()["sessions_after_sigma_warmup"]
    grid = []
    for n in (full // 2, full):
        for ir in (0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8):
            grid.append((n, 7, ir, 0.5))
    for ir in (0.3, 0.5, 0.6):
        grid.append((full, 5, ir, 0.5))
        grid.append((full, 7, ir, 0.9))
        grid.append((full, 1, ir, 0.5))
    args = [(n, k, ir, rho, sims, reps, SEED + 1000 * j)
            for j, (n, k, ir, rho) in enumerate(grid)]
    with ProcessPoolExecutor() as pool:
        cells = list(pool.map(_cell, args))
    return {
        "alpha": ALPHA,
        "pvalue": "consistent",
        "sims_per_cell": sims,
        "bootstrap_reps": reps,
        "cells": cells,
        "single_candidate_t_test_n80": {str(ir): n_for_power(ir)
                                        for ir in (0.2, 0.3, 0.4, 0.5, 0.6, 0.8)},
    }


MEASURES = {"famille": measure_famille, "univers": measure_univers,
            "puissance": measure_puissance}


def main(argv: list[str]) -> None:
    names = argv or list(MEASURES)
    out = {name: MEASURES[name]() for name in names}
    print(json.dumps(out, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
