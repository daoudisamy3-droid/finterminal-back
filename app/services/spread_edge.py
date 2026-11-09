"""Écart acheteur-vendeur ESTIMÉ — EDGE, servi avec sa bande (lot 8b-3).

`CLAUDE.md` n'est pas versionné : les décisions de ce module sont dans
`docs/phase0/edge-fenetre.md`, et ses mesures dans
`docs/phase0/edge-fenetre-mesure.md` (rejouables par
`python -m scripts.measure_edge_fenetre`).

ESTIMATION, jamais une cotation. Aucun écart coté n'existe dans le dépôt pour
recouper — `ticker_quote` ne sert ni bid ni ask, vérifié le 2026-11-09. Le
nombre servi est donc toujours accompagné de la bande de l'estimateur à son
niveau, et **d'aucun verdict** : ni « étroit », ni « large », ni « liquide ».
Même doctrine que les scores de qualité, qui servent une position et laissent
l'appelant décider.

QUATRE DÉCISIONS QUE LA MESURE A IMPOSÉES
-----------------------------------------

**1. La fenêtre est de 252 séances, et c'est la seule qui tienne.** Critère
écrit avant la mesure : la plus courte fenêtre dont la demi-bande p10-p90 reste
sous 25 % de l'écart vrai à 0,50 %. Mesuré sur 200 tirages par case : **19 % à
252 séances**, 40 % à 63, 55 % à 21. Le prix est nommé — c'est un écart MOYEN
SUR UN AN, qui ne réagit pas à un changement récent de liquidité.

**2. Aucune séance n'est écartée, et la consigne du lot disait le contraire.**
La cellule demandait « un seuil de saut N à fixer sur mesure ». La mesure dit de
n'en fixer aucun : EDGE ne lit que des relations entre séances CONSÉCUTIVES
(`open_t − mid_{t-1}`, `mid_t − close_{t-1}`, `open_t − close_{t-1}`), donc
retirer une séance rend adjacentes deux séances qui ne le sont pas et
**fabrique un écart de nuit**. Mesuré : AIXA.DE va de 0,14 % à 1,01 % selon le
seuil choisi, un facteur 7 entre deux seuils voisins, là où les deux titres sans
séance écartée ne bougent pas d'un point de base. Ce qui absorbe le saut est la
LONGUEUR de la fenêtre : TTAN, témoin du 2026-09-09 (−30 % en une séance),
passe de 5,00 % sur 21 séances à **1,61 % sur 252**.

**3. Le saut est donc NOMMÉ, pas retiré.** `max_abs_daily_return` sert le pire
rendement absolu de clôture à clôture de la fenêtre : le lecteur voit qu'une
séance à 35,6 % s'y trouve et juge lui-même. On ne répartit pas, on ne retire
pas, on nomme — comme `rows_without_exchange` et `unpriced_lines`.

**4. La série doit être celle RÉELLEMENT COTÉE** (`auto_adjust=False`). Une
série rétro-ajustée des dividendes rebase les clôtures antérieures au
détachement, donc déplace les relations entre séances consécutives dont EDGE est
fait. C'est la même raison que l'Altman Z du module `/quality`, qui lit lui
aussi la série non ajustée des dividendes.

TROIS `null` NOMMÉS, jamais un nombre fabriqué
----------------------------------------------

- `insufficient_sessions` — moins de `MIN_SESSIONS` séances exploitables ;
- `below_measurement_floor` — estimation sous `MEASUREMENT_FLOOR`. À 0,10 %
  vrai, la médiane de l'estimateur rend 0,13 % et sa demi-bande fait 76 % du
  nombre, même sur 252 séances : sous ce plancher, l'estimation ne distingue
  plus l'écart de son propre biais ;
- `estimator_undefined` — l'estimateur lui-même ne conclut pas (série sans
  variation intra-séance exploitable). Il rend alors `NaN`, jamais 0.
"""

from __future__ import annotations

import math
import warnings
from typing import Any, Sequence

import numpy as np

#: La fenêtre retenue, en séances. `docs/phase0/edge-fenetre.md` §1.
WINDOW_SESSIONS = 252

#: En dessous, la bande de l'estimateur dépasse ce qu'il mesure.
MIN_SESSIONS = 63

#: Le plancher de mesure, en fraction du prix. `docs/phase0/edge-fenetre.md` §1.
MEASUREMENT_FLOOR = 0.002

#: La bande de simulation du §1, à 252 séances : par écart vrai, la médiane de
#: l'estimateur et sa bande p10-p90. Servie À CÔTÉ de l'estimation, au niveau le
#: plus proche — sans elle, un 0,55 % se lit comme une précision qu'il n'a pas.
#: Graine `20261109`, 200 tirages, 390 transactions par séance.
SIMULATION_BAND: tuple[dict[str, float], ...] = (
    {"true_spread": 0.001, "median": 0.0013, "p10": 0.0006, "p90": 0.0021},
    {"true_spread": 0.005, "median": 0.0050, "p10": 0.0039, "p90": 0.0058},
    {"true_spread": 0.010, "median": 0.0101, "p10": 0.0089, "p90": 0.0109},
    {"true_spread": 0.020, "median": 0.0200, "p10": 0.0190, "p90": 0.0210},
)

REASON_INSUFFICIENT = "insufficient_sessions"
REASON_FLOOR = "below_measurement_floor"
REASON_UNDEFINED = "estimator_undefined"


def edge(open_: Sequence[float], high: Sequence[float], low: Sequence[float],
         close: Sequence[float]) -> float:
    """Estimateur EDGE d'Ardia, Guidotti & Kroencke (JFE 2024).

    Porté de `eguidotti/bidask` (licence MIT), même arithmétique, signe non
    retenu ; seul le nom du premier argument change (`open` masque la fonction
    intégrée). Le code de référence n'a jamais été exécuté dans le dépôt : le
    portage est jugé par simulation (`docs/phase0/fiche-ordre.md` et
    `docs/phase0/edge-fenetre.md`).

    Rend `nan` — jamais `0.0` — quand il ne conclut pas.
    """
    o = np.log(np.asarray(open_, dtype=float))
    h = np.log(np.asarray(high, dtype=float))
    lo = np.log(np.asarray(low, dtype=float))
    c = np.log(np.asarray(close, dtype=float))
    if len(o) < 3:
        return float("nan")
    m = (h + lo) / 2.0
    h1, l1, c1, m1 = h[:-1], lo[:-1], c[:-1], m[:-1]
    o, h, lo, c, m = o[1:], h[1:], lo[1:], c[1:], m[1:]
    r1, r2, r3, r4, r5 = m - o, o - m1, m - c1, c1 - m1, o - c1
    tau = np.where(
        np.isnan(h) | np.isnan(lo) | np.isnan(c1), np.nan, (h != lo) | (lo != c1)
    )
    po1 = tau * np.where(np.isnan(o) | np.isnan(h), np.nan, o != h)
    po2 = tau * np.where(np.isnan(o) | np.isnan(lo), np.nan, o != lo)
    pc1 = tau * np.where(np.isnan(c1) | np.isnan(h1), np.nan, c1 != h1)
    pc2 = tau * np.where(np.isnan(c1) | np.isnan(l1), np.nan, c1 != l1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        pt = np.nanmean(tau)
        po = np.nanmean(po1) + np.nanmean(po2)
        pc = np.nanmean(pc1) + np.nanmean(pc2)
        if np.nansum(tau) < 2 or po == 0 or pc == 0:
            return float("nan")
        d1 = r1 - np.nanmean(r1) / pt * tau
        d3 = r3 - np.nanmean(r3) / pt * tau
        d5 = r5 - np.nanmean(r5) / pt * tau
        x1 = -4.0 / po * d1 * r2 + -4.0 / pc * d3 * r4
        x2 = -4.0 / po * d1 * r5 + -4.0 / pc * d5 * r4
        e1, e2 = np.nanmean(x1), np.nanmean(x2)
        v1 = np.nanmean(x1**2) - e1**2
        v2 = np.nanmean(x2**2) - e2**2
    vt = v1 + v2
    s2 = (v2 * e1 + v1 * e2) / vt if vt > 0 else (e1 + e2) / 2.0
    return float(np.sqrt(np.abs(s2)))


def _band_for(estimate: float) -> dict[str, float]:
    """La ligne de simulation dont l'écart vrai est le plus proche."""
    return min(SIMULATION_BAND, key=lambda row: abs(row["true_spread"] - estimate))


def estimate_spread(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """L'écart estimé sur la fenêtre, avec ce qui permet d'en juger.

    `rows` est la série OHLC quotidienne NON AJUSTÉE des dividendes, la plus
    ancienne d'abord, telle que `YFinanceService.get_history(auto_adjust=False)`
    la rend. Seules les `WINDOW_SESSIONS` dernières séances entrent, et aucune
    n'est écartée (décision 2 du module).

    Fonction pure : aucun I/O, donc testable sans réseau.
    """
    usable = [
        r
        for r in rows
        if all(
            isinstance(r.get(k), (int, float)) and not math.isnan(float(r[k])) and r[k] > 0
            for k in ("open", "high", "low", "close")
        )
    ]
    window = usable[-WINDOW_SESSIONS:]
    out: dict[str, Any] = {
        "basis": "estimated",
        "estimator": "edge_ardia_guidotti_kroencke_2024",
        "window_sessions": WINDOW_SESSIONS,
        "sessions": len(window),
        "first_session": window[0].get("date") if window else None,
        "last_session": window[-1].get("date") if window else None,
        "sessions_dropped": 0,
        "spread_estimate": None,
        "max_abs_daily_return": None,
        "measurement_floor": MEASUREMENT_FLOOR,
        "simulation_band": None,
        "unavailable_reason": None,
    }
    if len(window) < MIN_SESSIONS:
        out["unavailable_reason"] = REASON_INSUFFICIENT
        return out

    closes = np.asarray([float(r["close"]) for r in window], dtype=float)
    logret = np.diff(np.log(closes))
    if logret.size:
        out["max_abs_daily_return"] = round(float(np.max(np.abs(logret))), 6)

    estimate = edge(
        [float(r["open"]) for r in window],
        [float(r["high"]) for r in window],
        [float(r["low"]) for r in window],
        [float(r["close"]) for r in window],
    )
    if math.isnan(estimate):
        out["unavailable_reason"] = REASON_UNDEFINED
        return out
    if estimate < MEASUREMENT_FLOOR:
        # Le nombre existe, et on refuse de le servir : à ce niveau il ne se
        # distingue plus du biais de l'estimateur. La raison le dit, et le
        # plancher est servi à côté pour que l'appelant sache de quoi on parle.
        out["unavailable_reason"] = REASON_FLOOR
        return out
    out["spread_estimate"] = round(estimate, 6)
    out["simulation_band"] = _band_for(estimate)
    return out
