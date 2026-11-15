"""Phase 0 du lot 11c-3c-1 — le nul : comment le compter dans le classement ?

    python -m scripts.measure_comite_nul

La Phase 0 de 11c-3d (`docs/phase0/comite-tirage.md` §5) a trouvé qu'un nul
compté ½ dans une vraisemblance logistique APLATIT l'écart entre deux agents :
δ̂ ≈ 0,22 pour un δ vrai de 0,40, à toutes les tailles. Le signe et l'ordre
restent justes, l'amplitude non. Trois manières de compter le nul :

1. **½** — la vraisemblance logistique, y ∈ {1, ½, 0} (celle de 11c-3d-0) ;
2. **décisives seules** — la logistique sur les parties où exactement une
   affirmation tient, les nuls comptés À PART (servis, jamais dans la force) ;
3. **Davidson (1970)** — le nul est une issue du modèle, de paramètre ν :
   P(haussier) ∝ e^a, P(nul) ∝ ν·e^(a/2), P(baissier) ∝ 1, a = s + δ·x.

Chacune est jugée sous DEUX mondes, parce qu'on ne sait pas encore lequel
la production portera (le registre est neuf, 0 partie figée) :

- **nul indépendant** — le monde de 11c-3d-0 : la part de nuls est fixe
  (37,5 %, mesurée à ±10 % sur 3 mois), la force ne joue que sur les décisives ;
- **nul de Davidson** — un agent plus fort fait aussi moins de nuls ; ν est
  calé pour rendre la même part de 37,5 % à forces égales.

Entrées lues dans `docs/phase0/comite-partie.json`, case `3m_pm10` : terme de
côté s = logit(0,72) = 0,944, part de nuls 37,5 %. Tirage par paire à p = ½
(décidé en 11c-3d), deux agents, δ = θ_A − θ_B.

Critère fixé d'avance : est retenu le comptage dont le biais |E[δ̂] − δ| reste
**sous 0,04** (10 % de l'écart) à 200 tirages, δ = 0,4, **dans les deux
mondes**. Entre deux qui le tiennent, la plus faible erreur quadratique à 50
tirages ; à 5 % près, le plus simple (le moins de paramètres). Aucun ne le
tient : code 2.

Aucun réseau, aucune base. Écrit `docs/phase0/comite-nul.json`.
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
OUT = Path("docs/phase0/comite-nul.json")

_SEED = 20261115
_CELL = "3m_pm10"
_SIZES = (25, 50, 100, 200, 400)
_DELTAS = (0.0, 0.4)
_RUNS = 2000
_BIAS_MAX = 0.04
_BIAS_N = 200
_RMSE_N = 50
_RMSE_TIE = 0.05
_SIGN_FLOOR = 0.8
_PARAMS = {"half": 2, "decisive": 2, "davidson": 3}


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _solve(m: list[list[float]], v: list[float]) -> list[float] | None:
    """Gauss avec pivot partiel ; None si la matrice est singulière."""
    n = len(v)
    a = [row[:] + [v[i]] for i, row in enumerate(m)]
    scale = max(abs(x) for row in m for x in row) or 1.0
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(a[r][c]))
        if abs(a[p][c]) <= 1e-10 * scale:
            return None
        a[c], a[p] = a[p], a[c]
        for r in range(c + 1, n):
            f = a[r][c] / a[c][c]
            for k in range(c, n + 1):
                a[r][k] -= f * a[c][k]
    out = [0.0] * n
    for r in range(n - 1, -1, -1):
        out[r] = (a[r][n] - sum(a[r][k] * out[k] for k in range(r + 1, n))) / a[r][r]
    return out


def _fit_logistic(rows: list[tuple[int, float]]) -> float | None:
    """δ̂ par Newton sur la logistique (s, δ) ; y = part du HAUSSIER."""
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
            h_dd += w
        step = _solve([[h_ss, h_sd], [h_sd, h_dd]], [g_s, g_d])
        if step is None:
            return None
        s, d = s + step[0], d + step[1]
        if abs(step[0]) + abs(step[1]) < 1e-10:
            break
    # Séparation complète (tout gagné d'un côté) : l'estimateur diverge.
    return d if abs(d) < 20 else None


def _fit_half(rows: list[tuple[int, float]]) -> float | None:
    return _fit_logistic(rows)


def _fit_decisive(rows: list[tuple[int, float]]) -> float | None:
    return _fit_logistic([(x, y) for x, y in rows if y != 0.5])


def _fit_davidson(rows: list[tuple[int, float]]) -> float | None:
    """δ̂ par Newton sur Davidson, paramètres (s, δ, η = log ν).

    Famille exponentielle : statistiques (t, u) = (1, 0) victoire du
    haussier, (½, 1) nul, (0, 0) victoire du baissier ; log D est sa fonction
    de partition, donc la hessienne en (a, η) est la covariance de (t, u) et
    la vraisemblance est concave.
    """
    if not any(y == 0.5 for _, y in rows):
        return None  # aucun nul : η part à −∞, ν n'est pas estimable
    s = d = 0.0
    eta = 0.0
    for _ in range(60):
        g = [0.0, 0.0, 0.0]
        h = [[0.0] * 3 for _ in range(3)]
        nu = math.exp(eta)
        for x, y in rows:
            a = s + d * x
            ew, et = math.exp(a), nu * math.exp(a / 2.0)
            den = ew + 1.0 + et
            pw, pt = ew / den, et / den
            mean_t = pw + pt / 2.0
            t = y
            u = 1.0 if y == 0.5 else 0.0
            ga, ge = t - mean_t, u - pt
            v_tt = pw + pt / 4.0 - mean_t * mean_t
            v_uu = pt * (1.0 - pt)
            v_tu = pt / 2.0 - mean_t * pt
            g[0] += ga
            g[1] += ga * x
            g[2] += ge
            h[0][0] += v_tt
            h[0][1] += v_tt * x
            h[1][1] += v_tt
            h[0][2] += v_tu
            h[1][2] += v_tu * x
            h[2][2] += v_uu
        h[1][0], h[2][0], h[2][1] = h[0][1], h[0][2], h[1][2]
        step = _solve(h, g)
        if step is None:
            return None
        s, d, eta = s + step[0], d + step[1], eta + step[2]
        if abs(eta) > 30:
            return None
        if sum(abs(z) for z in step) < 1e-10:
            break
    return d if abs(d) < 20 else None


_FITS = {"half": _fit_half, "decisive": _fit_decisive, "davidson": _fit_davidson}


def _davidson_nu(side: float, draw_share: float) -> float:
    """ν tel que la part de nuls vaille `draw_share` à forces égales."""
    e = math.exp(side / 2.0)
    return draw_share * (math.exp(side) + 1.0) / ((1.0 - draw_share) * e)


def _game(rng: random.Random, world: str, a: float, draw_share: float, nu: float) -> float:
    if world == "independent":
        if rng.random() < draw_share:
            return 0.5
        return 1.0 if rng.random() < _sigmoid(a) else 0.0
    ew, et = math.exp(a), nu * math.exp(a / 2.0)
    r = rng.random() * (ew + 1.0 + et)
    return 1.0 if r < ew else (0.5 if r < ew + et else 0.0)


def _world(world: str, side: float, draw_share: float, nu: float) -> dict:
    table = {}
    for delta in _DELTAS:
        for n in _SIZES:
            rng = random.Random(f"{_SEED}-{world}-{delta}-{n}")
            samples = []
            for _ in range(_RUNS):
                rows = []
                for _ in range(n):
                    x = 1 if rng.random() < 0.5 else -1  # la pièce de 11c-3d
                    rows.append((x, _game(rng, world, side + delta * x, draw_share, nu)))
                samples.append(rows)
            draws = statistics.fmean(sum(y == 0.5 for _, y in r) / n for r in samples)
            for name, fit in _FITS.items():
                est = [e for e in (fit(r) for r in samples) if e is not None]
                cell = {"runs": _RUNS, "not_identified": _RUNS - len(est),
                        "draw_share_observed": round(draws, 3)}
                if len(est) >= 2:
                    mean = statistics.fmean(est)
                    cell["delta_mean"] = round(mean, 3)
                    cell["bias"] = round(mean - delta, 3)
                    cell["delta_stdev"] = round(statistics.pstdev(est), 3)
                    cell["rmse"] = round(math.sqrt(statistics.fmean((e - delta) ** 2 for e in est)), 3)
                    if delta > 0:
                        # Un estimateur absent compte FAUX : ne pas savoir n'est pas juste.
                        cell["sign_correct"] = round(sum(e > 0 for e in est) / _RUNS, 3)
                else:
                    cell.update(delta_mean=None, bias=None, delta_stdev=None, rmse=None)
                table[f"{name}_d{delta:g}_n{n}"] = cell
    return table


def main() -> int:
    src = json.loads(SRC.read_text(encoding="utf-8"))
    cell = src["bull_vs_bear_same_window"][_CELL]
    bull = cell["bull_share_of_decisive"]
    side = math.log(bull / (1.0 - bull))
    draw_share = 1.0 - cell["decisive_share"]
    nu = _davidson_nu(side, draw_share)
    worlds = {w: _world(w, side, draw_share, nu) for w in ("independent", "davidson")}

    def bias_ok(name: str) -> bool:
        return all(
            worlds[w][f"{name}_d0.4_n{_BIAS_N}"]["bias"] is not None
            and abs(worlds[w][f"{name}_d0.4_n{_BIAS_N}"]["bias"]) <= _BIAS_MAX
            for w in worlds
        )

    def worst_rmse(name: str) -> float:
        return max(worlds[w][f"{name}_d0.4_n{_RMSE_N}"]["rmse"] for w in worlds)

    unbiased = [n for n in _FITS if bias_ok(n)]
    chosen = None
    if unbiased:
        best = min(worst_rmse(n) for n in unbiased)
        near = [n for n in unbiased if worst_rmse(n) <= best * (1.0 + _RMSE_TIE)]
        chosen = min(near, key=lambda n: (_PARAMS[n], worst_rmse(n)))

    needed = {
        w: {
            name: next((n for n in _SIZES
                        if (worlds[w][f"{name}_d0.4_n{n}"].get("sign_correct") or 0) >= _SIGN_FLOOR),
                       None)
            for name in _FITS
        }
        for w in worlds
    }
    result = {
        "source": str(SRC),
        "cell": _CELL,
        "side_advantage_logit": round(side, 3),
        "draw_share": round(draw_share, 3),
        "davidson_nu": round(nu, 4),
        "seed": _SEED,
        "runs": _RUNS,
        "worlds": worlds,
        "draws_for_sign_floor": {"delta": 0.4, "floor": _SIGN_FLOOR, "by_world": needed},
        "unbiased": unbiased,
        "criterion": (f"|biais| <= {_BIAS_MAX} a {_BIAS_N} tirages, delta 0.4, dans les deux "
                      f"mondes ; puis RMSE minimale a {_RMSE_N}, a {_RMSE_TIE:.0%} pres le plus simple"),
        "chosen": chosen,
        "criterion_holds": chosen is not None,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(
        {k: result[k] for k in ("davidson_nu", "unbiased", "chosen", "draws_for_sign_floor")},
        ensure_ascii=True) + "\n")
    return 0 if chosen else 2


if __name__ == "__main__":
    raise SystemExit(main())
