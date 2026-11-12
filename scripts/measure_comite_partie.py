"""Phase 0 du lot 11c-3c — qu'est-ce qu'une « partie » pour classer les agents ?

    python -m scripts.measure_comite_partie

Un Elo met à jour deux joueurs sur une partie ; le registre du comité n'en a
pas (`docs/comite-notation.md` §11c-3c). Deux lectures se mesurent sans base :

1. **Chaque agent contre le marché** (un adversaire fixe). La sonde rejoue,
   graine fixe, les MÊMES issues dans des ordres différents : le taux de
   réussite ne bouge pas, l'Elo final si. Ce que l'Elo ajoute au taux de
   11c-3a est alors l'ordre d'arrivée des verdicts, pas une information.
2. **Haussier contre baissier sur la même fenêtre** (même titre, même horizon,
   même séance de départ). Les deux affirmations se tranchent seules contre
   le rendement : les deux peuvent tenir (seuils qui se recouvrent) ou aucune
   (rendement entre les deux seuils). La sonde compte, sur les rendements
   totaux figés au lot 11a (`docs/phase0/comite-note-mesures.json`, quatre
   titres, 24 mois, source `source_adj_close`), la part des fenêtres où
   EXACTEMENT une des deux tient — les seules qui désignent un vainqueur.

Critère fixé d'avance : la partie haussier/baissier est retenue si, au seuil
symétrique ±10 % sur 3 mois, au moins la moitié des fenêtres désignent un
vainqueur. Sinon une partie est d'abord un nul, et l'Elo mesure surtout le
choix des seuils.

Aucun réseau, aucune base. Écrit `docs/phase0/comite-partie.json`.
Code de sortie : 0 critère tenu, 2 critère non tenu.
"""

from __future__ import annotations

import json
import random
import statistics
import sys
from pathlib import Path

SRC = Path("docs/phase0/comite-note-mesures.json")
OUT = Path("docs/phase0/comite-partie.json")

_SEED = 20261112
_HORIZONS_MONTHS = (1, 3, 6, 12)
_THRESHOLDS = (0.0, 5.0, 10.0, 15.0)  # haussier >= +t, baissier <= -t (points)
_CRITERION = (3, 10.0, 0.5)  # horizon, seuil, part décisive minimale
_ELO_K = 32.0
_ELO_START = 1500.0
_ORDERS = 1000


def _windows(closes: list[float], months: int) -> list[float]:
    """Rendements totaux en points sur toutes les fenêtres complètes.

    La dernière bougie est EN COURS (`partial_last_month`) : exclue, elle
    n'est pas une clôture.
    """
    full = closes[:-1]
    return [
        (full[i + months] / full[i] - 1.0) * 100.0
        for i in range(len(full) - months)
    ]


def _outcomes(returns: list[float], bull: float, bear: float) -> dict[str, int]:
    out = {"bull_only": 0, "bear_only": 0, "both": 0, "neither": 0}
    for r in returns:
        b, s = r >= bull, r <= bear
        out["both" if b and s else "bull_only" if b else "bear_only" if s else "neither"] += 1
    return out


def _bull_share(o: dict[str, int]) -> float | None:
    decisive = o["bull_only"] + o["bear_only"]
    return round(o["bull_only"] / decisive, 3) if decisive else None


def _pairs(titres: dict) -> dict:
    table = {}
    for months in _HORIZONS_MONTHS:
        returns = [r for t in titres.values() for r in _windows(t["monthly_close_adjusted"], months)]
        for t in _THRESHOLDS:
            o = _outcomes(returns, t, -t)
            n = len(returns)
            table[f"{months}m_pm{t:g}"] = {
                "windows": n,
                **o,
                "decisive_share": round((o["bull_only"] + o["bear_only"]) / n, 3),
                # Part des parties décisives gagnées par le CÔTÉ haussier : sur
                # une fenêtre commune, c'est la direction du marché qui la fixe.
                "bull_share_of_decisive": _bull_share(o),
            }
        # Seuils qui se recouvrent : haussier >= -5, baissier <= +5.
        o = _outcomes(returns, -5.0, 5.0)
        table[f"{months}m_overlap5"] = {
            "windows": len(returns),
            **o,
            "decisive_share": round((o["bull_only"] + o["bear_only"]) / len(returns), 3),
            "bull_share_of_decisive": _bull_share(o),
        }
    return table


def _elo_vs_market(results: list[bool]) -> float:
    r = _ELO_START
    for won in results:
        expected = 1.0 / (1.0 + 10 ** ((_ELO_START - r) / 400.0))
        r += _ELO_K * ((1.0 if won else 0.0) - expected)
    return r


def _order_dependence() -> dict:
    rng = random.Random(_SEED)
    table = {}
    for n, hits in ((25, 15), (50, 30), (100, 60)):
        results = [True] * hits + [False] * (n - hits)
        finals = []
        for _ in range(_ORDERS):
            rng.shuffle(results)
            finals.append(_elo_vs_market(results))
        table[f"{hits}/{n}"] = {
            "hit_rate": round(hits / n, 3),
            "elo_min": round(min(finals), 1),
            "elo_max": round(max(finals), 1),
            "elo_stdev": round(statistics.pstdev(finals), 1),
        }
    return table


def main() -> int:
    src = json.loads(SRC.read_text(encoding="utf-8"))
    pairs = _pairs(src["titres"])
    months, t, floor = _CRITERION
    share = pairs[f"{months}m_pm{t:g}"]["decisive_share"]
    holds = share >= floor
    result = {
        "source": str(SRC),
        "as_of": src["as_of"],
        "titres": sorted(src["titres"]),
        "seed": _SEED,
        "elo": {"k": _ELO_K, "start": _ELO_START, "orders": _ORDERS},
        "order_dependence_vs_market": _order_dependence(),
        "bull_vs_bear_same_window": pairs,
        "criterion": f"part decisive >= {floor} a +-{t:g} % sur {months} mois",
        "criterion_value": share,
        "criterion_holds": holds,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=2) + "\n")
    return 0 if holds else 2


if __name__ == "__main__":
    raise SystemExit(main())
