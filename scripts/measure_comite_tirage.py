"""Phase 0 du lot 11c-3d — l'inversion des rôles : quel tirage, combien de parties ?

    python -m scripts.measure_comite_tirage

La Phase 0 de 11c-3c (`docs/phase0/comite-partie.md`) a tranché qu'une partie
est un haussier contre un baissier sur la même fenêtre, classée par un
Bradley-Terry avec terme d'avantage de côté — et que ce classement attend
l'inversion des rôles, faute de quoi la force d'un agent qui ne joue qu'un
côté se confond avec le terme de côté. Trois questions se mesurent sans base :

1. **Tirer par agent ou par PAIRE ?** Deux tirages indépendants (chaque agent
   tire son côté) donnent deux haussiers une fois sur deux : pas de partie.
   Un tirage par paire (une pièce désigne qui est haussier) en forme une à
   chaque tirage.
2. **Quelle probabilité d'inversion ?** La sonde simule le modèle retenu,
   P(le haussier gagne | décisive) = σ(s + θ_haussier − θ_baissier), avec
   s = logit de la part haussière MESURÉE à ±10 % sur 3 mois (0,72) et la
   part de nuls MESURÉE au même seuil (37,5 %), lues dans
   `docs/phase0/comite-partie.json`. Un nul compte ½, comme décidé en 11c-3c.
   Elle ajuste (s, δ = θ_A − θ_B) par maximum de vraisemblance et mesure la
   dispersion de δ̂ selon la probabilité que A soit haussier.
3. **Combien de tirages** avant que le signe de δ̂ soit juste quatre fois sur
   cinq, pour un écart de 0,4 logit (≈ 60/40 à côté neutre) ?

Critère fixé d'avance : le tirage par paire à ½ est retenu s'il forme une
partie à chaque tirage ET si la dispersion de δ̂ y est la plus faible de la
grille à chaque taille. Sinon la probabilité se choisit sur la mesure.

Aucun réseau, aucune base. Écrit `docs/phase0/comite-tirage.json`.
Code de sortie : 0 critère tenu, 2 critère non tenu.
"""

from __future__ import annotations

import json
import math
import random
import statistics
import sys
from pathlib import Path

SRC = Path("docs/phase0/comite-partie.json")
OUT = Path("docs/phase0/comite-tirage.json")

_SEED = 20261112
_CELL = "3m_pm10"  # le seuil du critère de 11c-3c
_P_BULL_A = (1.0, 0.9, 0.75, 0.5)  # 1.0 = rôles fixes, A toujours haussier
_SIZES = (25, 50, 100, 200, 400)
_DELTAS = (0.0, 0.4)
_RUNS = 2000
_SIGN_FLOOR = 0.8
_PAIR_DRAWS = 100_000


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _fit(rows: list[tuple[int, float]]) -> tuple[float, float] | None:
    """(s, δ) par Newton sur la vraisemblance logistique, nul compté ½.

    Une ligne : (x, y), x = +1 si A est haussier, −1 sinon ; y = la part de
    la partie gagnée par le HAUSSIER (1, ½ ou 0). Rend None quand la matrice
    d'information est singulière — rôles fixes : x constant, s et δ confondus.
    """
    s = d = 0.0
    for _ in range(50):
        g_s = g_d = h_ss = h_sd = h_dd = 0.0
        for x, y in rows:
            p = _sigmoid(s + d * x)
            w = p * (1.0 - p)
            g_s += y - p
            g_d += (y - p) * x
            h_ss += w
            h_sd += w * x
            h_dd += w * x * x
        det = h_ss * h_dd - h_sd * h_sd
        if det <= 1e-9 * max(h_ss * h_dd, 1e-300):
            return None
        ds = (h_dd * g_s - h_sd * g_d) / det
        dd = (h_ss * g_d - h_sd * g_s) / det
        s, d = s + ds, d + dd
        if abs(ds) + abs(dd) < 1e-10:
            break
    # Séparation complète (tout gagné d'un côté) : l'estimateur diverge.
    return (s, d) if abs(d) < 20 else None


def _simulate(rng: random.Random, n: int, p_bull_a: float, delta: float,
              side: float, draw_share: float) -> tuple[list[tuple[int, float]], float]:
    rows = []
    a_points = 0.0
    for _ in range(n):
        x = 1 if rng.random() < p_bull_a else -1
        if rng.random() < draw_share:
            y = 0.5
        else:
            y = 1.0 if rng.random() < _sigmoid(side + delta * x) else 0.0
        rows.append((x, y))
        a_points += y if x == 1 else 1.0 - y
    return rows, a_points / n


def _identifiability(side: float, draw_share: float) -> dict:
    rng = random.Random(_SEED)
    table = {}
    for delta in _DELTAS:
        for p in _P_BULL_A:
            for n in _SIZES:
                estimates, naive, singular = [], [], 0
                for _ in range(_RUNS):
                    rows, a_share = _simulate(rng, n, p, delta, side, draw_share)
                    naive.append(a_share)
                    fit = _fit(rows)
                    if fit is None:
                        singular += 1
                    else:
                        estimates.append(fit[1])
                cell = {
                    "runs": _RUNS,
                    "not_identified": singular,
                    # Ce qu'un taux brut de parties gagnées par A dirait :
                    # à rôles fixes et δ = 0, c'est la direction du marché.
                    "naive_a_points_share": round(statistics.fmean(naive), 3),
                }
                if len(estimates) >= 2:
                    cell["delta_mean"] = round(statistics.fmean(estimates), 3)
                    cell["delta_stdev"] = round(statistics.pstdev(estimates), 3)
                    if delta > 0:
                        cell["sign_correct"] = round(
                            sum(e > 0 for e in estimates) / _RUNS, 3)
                else:
                    cell["delta_mean"] = cell["delta_stdev"] = None
                table[f"d{delta:g}_p{p:g}_n{n}"] = cell
    return table


def _pairing() -> dict:
    rng = random.Random(_SEED)
    indep = 0
    for _ in range(_PAIR_DRAWS):
        if (rng.random() < 0.5) != (rng.random() < 0.5):
            indep += 1
    return {
        "draws": _PAIR_DRAWS,
        "independent_per_agent": round(indep / _PAIR_DRAWS, 4),
        "per_pair": 1.0,  # une pièce désigne le haussier : l'autre est baissier
    }


def main() -> int:
    src = json.loads(SRC.read_text(encoding="utf-8"))
    cell = src["bull_vs_bear_same_window"][_CELL]
    bull = cell["bull_share_of_decisive"]
    side = math.log(bull / (1.0 - bull))
    draw_share = 1.0 - cell["decisive_share"]
    ident = _identifiability(side, draw_share)

    minimal = all(
        min(
            (ident[f"d{d:g}_p{p:g}_n{n}"]["delta_stdev"], p)
            for p in _P_BULL_A
            if ident[f"d{d:g}_p{p:g}_n{n}"]["delta_stdev"] is not None
        )[1] == 0.5
        for d in _DELTAS for n in _SIZES
    )
    pairing = _pairing()
    holds = minimal and pairing["per_pair"] == 1.0
    needed = next(
        (n for n in _SIZES
         if (ident[f"d0.4_p0.5_n{n}"].get("sign_correct") or 0) >= _SIGN_FLOOR),
        None,
    )
    result = {
        "source": str(SRC),
        "cell": _CELL,
        "side_advantage_logit": round(side, 3),
        "bull_share_of_decisive": bull,
        "draw_share": round(draw_share, 3),
        "seed": _SEED,
        "pairing": pairing,
        "identifiability": ident,
        "draws_for_sign_floor": {"delta": 0.4, "floor": _SIGN_FLOOR, "p": 0.5, "n": needed},
        "criterion": "partie a chaque tirage ET dispersion de delta minimale a p=1/2",
        "criterion_holds": holds,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=2) + "\n")
    return 0 if holds else 2


if __name__ == "__main__":
    raise SystemExit(main())
