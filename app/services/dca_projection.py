"""Projection des versements — la fourchette autour du simulateur. Module pur.

Décisions et mesures : `docs/phase0/projection-versements.md` (R50-0),
arbitrage `#418` (option B : rendement et versement SAISIS, volatilité du
portefeuille mesurée et datée, jamais le rendement passé). Ce que le module en
reprend :

- la fourchette servie est un REJEU : les blocs glissants de 21 séances de la
  série du portefeuille en euros (celle que `portfolio_risk` construit pour sa
  VaR : poids du jour, séances intersectées), chaque bloc donnant un facteur
  mensuel, les facteurs multipliés par une constante qui ramène leur moyenne à
  `(1+a)^(1/12)` — le rendement passé est RETIRÉ, la forme gardée (C1 : la
  normale sort de ±5 % sur le 10ᵉ centile aux trois taux, +6,0 à +6,6 %) ;
- la log-normale à la σ de la même série est servie à côté comme TÉMOIN, avec
  son écart à la fourchette (réserve de R50-0 : 22 mois indépendants
  seulement, l'écart mesuré est dans le bruit de sa propre estimation) ;
- σ n'est pas stable (C2 : glissante sur 126 séances de 23,21 % à 33,87 %,
  −22,4 % contre ±20 %) : la sensibilité est servie, le témoin recalculé aux σ
  glissantes la plus basse et la plus haute, fenêtres datées ;
- versement en fin de mois, convention « effective » de `goal_simulator`.

Ni impôt, ni frais, ni inflation. La fourchette est celle de la composition du
jour : chaque versement déplace les poids (S2 : σ de 22,38 % à 43,05 % selon
les poids, sur la même fenêtre), elle ne prévoit pas ce que deviendra le
portefeuille.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any, Mapping

import numpy as np

from app.services import goal_simulator as gs
from app.services.risk import ANNUALIZATION_FACTOR, MIN_SESSIONS_PORTFOLIO

#: Un mois de bourse moyen, 252 / 12 : R50-0 §2.
BLOCK_SESSIONS = 21
#: Fenêtre des σ glissantes, ≈ 6 mois : R50-0 §3.
ROLLING_SESSIONS = 126
#: Le seuil de la série dont la fourchette est tirée : sous lui, `portfolio_risk`
#: ne sert pas de volatilité, la fourchette n'a rien sur quoi s'appuyer.
MIN_SESSIONS = MIN_SESSIONS_PORTFOLIO

SEED = 20261120
DEFAULT_DRAWS = 100_000
MIN_DRAWS = 1_000
MAX_DRAWS = 100_000
MIN_MONTHS = gs.MIN_MONTHS
# Pas les 1 200 mois du simulateur. Mesuré le 2026-11-20 sur le poste, série de
# R50-0, 100 000 tirages, rejeu + témoin + deux sensibilités : 36 mois 0,41 s,
# 120 mois 1,08 s, 360 mois 4,0 s, 1 200 mois 19,0 s. Et la forme est tirée
# d'environ 22 mois indépendants (R50-0) : dix ans la rejouent déjà cinq fois.
MAX_MONTHS = 120
# Tirages par paquet : un paquet de lignes consomme le générateur dans le même
# ordre qu'un seul tableau (vérifié sur `integers` et `normal`), donc le
# découpage ne change aucun chiffre, il borne la mémoire à ~8 Mo.
_CHUNK_CELLS = 1_000_000

REASON_INSUFFICIENT = "insufficient_history"

LAWS = {
    "replay": "rejeu des blocs de 21 séances consécutives de la série du portefeuille, recentrés sur le taux saisi",
    "normal": "log-normale mensuelle d'écart-type σ/√12, σ de la même série, centrée sur le taux saisi : sert de témoin",
}
COMPOSITION = "volatilité de la composition du jour, sur la fenêtre de séances datée ; chaque versement la déplace"
HYPOTHESIS = "le rendement est une hypothèse saisie, jamais une prévision ; seul l'aléa vient de l'historique"


def _sigma_pct(r: np.ndarray) -> float:
    """Même convention que `covariance_block` : ddof=1, √252."""
    return float(np.std(r, ddof=1) * math.sqrt(ANNUALIZATION_FACTOR) * 100.0)


def _block_factors(r: np.ndarray) -> np.ndarray:
    growth = np.cumprod(np.concatenate([[1.0], 1.0 + r]))
    return growth[BLOCK_SESSIONS:] / growth[:-BLOCK_SESSIONS]


def _paths(draw, months: int, draws: int, present: float, contribution: float) -> np.ndarray:
    """Valeur finale de chaque chemin ; `draw(n)` rend n × months facteurs."""
    chunk = max(1, _CHUNK_CELLS // months)
    out = []
    for start in range(0, draws, chunk):
        factors = draw(min(chunk, draws - start))
        value = np.full(factors.shape[0], present)
        for k in range(months):
            value = value * factors[:, k] + contribution
        out.append(value)
    return np.concatenate(out)


def _band(values: np.ndarray, paid_in: float) -> dict[str, Any]:
    p10, p50, p90 = np.percentile(values, [10, 50, 90])
    return {
        "p10_eur": float(p10),
        "p50_eur": float(p50),
        "p90_eur": float(p90),
        "mean_eur": float(values.mean()),
        # Rien de versé : « finir sous le versé » ne veut rien dire.
        "below_paid_in_pct": float((values < paid_in).mean() * 100.0) if paid_in > 0 else None,
    }


def _normal(sigma_pct: float, rate_pct: float, months: int, draws: int, present: float,
            contribution: float, paid_in: float, seed: int) -> dict[str, Any]:
    s = sigma_pct / 100.0 / math.sqrt(12)
    mu = math.log1p(rate_pct / 100.0) / 12 - s * s / 2
    rng = np.random.default_rng(seed)
    values = _paths(lambda n: np.exp(rng.normal(mu, s, size=(n, months))), months, draws, present, contribution)
    return {"sigma_annualized_pct": sigma_pct, **_band(values, paid_in)}


def _gap(witness: dict[str, Any], served: dict[str, Any]) -> dict[str, Any]:
    gaps = {f"{k[:-4]}_gap_pct": (witness[k] / served[k] - 1) * 100.0 if served[k] else None
            for k in ("p10_eur", "p50_eur", "p90_eur")}
    w, s = witness["below_paid_in_pct"], served["below_paid_in_pct"]
    gaps["below_paid_in_gap_pt"] = None if w is None or s is None else w - s
    return gaps


def project(
    returns_by_session: Mapping[date, float],
    annual_rate_pct: float,
    *,
    present_value: float,
    monthly_contribution: float,
    months: int,
    draws: int = DEFAULT_DRAWS,
    seed: int = SEED,
) -> dict[str, Any]:
    """Fourchette de la valeur finale d'un plan de versements.

    `returns_by_session` : rendements simples quotidiens du portefeuille en
    euros, aux poids du jour. Lève `ValueError` (message nommant le paramètre)
    sur une entrée hors borne : la route en fera un 422. Un historique trop
    court n'est pas une erreur : la fourchette sort `null`, raison nommée, et le
    chiffre du simulateur reste servi.
    """
    if not math.isfinite(annual_rate_pct) or not (gs.MIN_RATE_PCT_EXCLUSIVE < annual_rate_pct <= gs.MAX_RATE_PCT):
        raise ValueError("annual_rate_pct doit être dans ]-99 ; 100]")
    for name, v in (("present_value", present_value), ("monthly_contribution", monthly_contribution)):
        if not math.isfinite(v) or v < 0:
            raise ValueError(f"{name} doit être un nombre fini, positif ou nul")
    if not (MIN_MONTHS <= months <= MAX_MONTHS):
        raise ValueError(f"months doit être entre {MIN_MONTHS} et {MAX_MONTHS}")
    if not (MIN_DRAWS <= draws <= MAX_DRAWS):
        raise ValueError(f"draws doit être entre {MIN_DRAWS} et {MAX_DRAWS}")

    sessions = sorted(returns_by_session)
    r = np.array([returns_by_session[d] for d in sessions], dtype=float)
    paid_in = present_value + monthly_contribution * months
    simulator = gs.simulate("fv", annual_rate_pct, present_value=present_value,
                            monthly_contribution=monthly_contribution, months=months)["result"]
    out: dict[str, Any] = {
        "inputs": {
            "annual_rate_pct": annual_rate_pct,
            "present_value_eur": present_value,
            "monthly_contribution_eur": monthly_contribution,
            "months": months,
            "timing": "end",
        },
        "paid_in_eur": paid_in,
        "goal_simulator_fv_eur": simulator["future_value_eur"],
        "window": {
            "first_session": sessions[0].isoformat() if sessions else None,
            "last_session": sessions[-1].isoformat() if sessions else None,
            "sessions": len(sessions),
            "blocks": max(0, len(sessions) - BLOCK_SESSIONS + 1),
            "block_sessions": BLOCK_SESSIONS,
            "min_sessions": MIN_SESSIONS,
        },
        "law": "replay",
        "laws": LAWS,
        "draws": draws,
        "seed": seed,
        "replay": None,
        "witness_normal": None,
        "sensitivity": None,
        "unavailable_reason": None,
        "composition": COMPOSITION,
        "hypothesis": HYPOTHESIS,
        "not_included": gs.NOT_INCLUDED,
        "shape_version": 1,
    }
    if len(r) < MIN_SESSIONS or not np.isfinite(r).all():
        out["unavailable_reason"] = REASON_INSUFFICIENT
        return out

    # Rejeu : la moyenne des facteurs ramenée au taux saisi, la forme gardée.
    blocks = _block_factors(r)
    scaled = blocks * (math.exp(math.log1p(annual_rate_pct / 100.0) / 12) / blocks.mean())
    rng = np.random.default_rng(seed)
    replay = _band(_paths(lambda n: scaled[rng.integers(0, len(scaled), size=(n, months))],
                          months, draws, present_value, monthly_contribution), paid_in)
    out["replay"] = replay

    args = (annual_rate_pct, months, draws, present_value, monthly_contribution, paid_in, seed)
    witness = _normal(_sigma_pct(r), *args)
    out["witness_normal"] = witness | _gap(witness, replay)

    rolling = np.array([_sigma_pct(r[i - ROLLING_SESSIONS:i]) for i in range(ROLLING_SESSIONS, len(r) + 1)])
    sensitivity: dict[str, Any] = {"rolling_sessions": ROLLING_SESSIONS, "windows": len(rolling), "law": "normal"}
    for key, i in (("sigma_min", int(np.argmin(rolling))), ("sigma_max", int(np.argmax(rolling)))):
        row = _normal(float(rolling[i]), *args)
        sensitivity[key] = {
            "window_first_session": sessions[i].isoformat(),
            "window_last_session": sessions[i + ROLLING_SESSIONS - 1].isoformat(),
            **row,
            **_gap(row, witness),
        }
    out["sensitivity"] = sensitivity
    return out
