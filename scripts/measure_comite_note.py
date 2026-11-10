"""Phase 0 du lot 11 — une affirmation de COURS se tranche-t-elle pareil selon le jour où on la relit ?

    python -m scripts.measure_comite_note                 # relit le JSON figé, imprime le résumé
    python -m scripts.measure_comite_note --json <f>      # écrit aussi le résultat complet

**LECTURE SEULE, ET HORS RÉSEAU.** L'API de production n'est pas joignable
depuis un script de session cloud (`CONNECT 403`, doctrine) : les données ont
été lues par le MCP FinTerminal et FIGÉES dans
`docs/phase0/comite-note-mesures.json`, que ce script relit. Rien n'est écrit
en base.

## La question

Le lot 11 transforme chaque argument du comité en affirmation falsifiable —
variable, seuil, horizon, et l'outil qui la tranchera — résolue par le code à
l'échéance. La variable la plus fréquente d'un comité d'actions est le COURS.
Or `ticker_ohlcv` sert en `1day`/`1week`/`1month` une clôture AJUSTÉE des
dividendes (`adjustment_rule.default = source_adj_close`) : chaque dividende
détaché RÉÉCRIT toutes les clôtures antérieures. Deux questions en découlent,
et aucune ne se suppose :

1. **La DÉRIVE d'un niveau.** « RIO ≥ 55 $ fin décembre 2024 », relu
   aujourd'hui sur la série servie, compare le seuil à une clôture que les
   dividendes suivants ont abaissée. De combien ?
2. **Le BASCULEMENT d'un rendement.** « +10 % en six mois » se lit en
   rendement de PRIX ou en rendement TOTAL selon la série qu'on relit. Sur
   combien de fenêtres réelles les deux lectures tombent-elles de part et
   d'autre du seuil ?

## La reconstitution, et son approximation nommée

Le prix brut n'est pas servi en `1month`. Il se reconstitue en remontant le
temps depuis la dernière bougie (facteur 1, rien n'a encore été détaché après
elle) : chaque dividende `D` détaché dans le mois `e` multiplie toutes les
clôtures ANTÉRIEURES à `e` par `1 - D / P_e`. `P_e` devrait être la clôture
brute de la veille du détachement ; la sonde prend la clôture brute du MOIS du
détachement, seule disponible en mensuel. L'erreur est du second ordre (un
rendement de 2 % mesuré sur un cours décalé de 10 % se trompe de 0,2 point du
rendement, soit 0,04 point de cours) et elle est la même dans les deux sens.

Le rendement TOTAL, lui, est EXACT sur la série servie : un facteur appliqué
à toutes les clôtures antérieures à une date se simplifie dans le rapport de
deux clôtures antérieures à cette date. **C'est le résultat qui commande le
lot** : un rendement relu sur la série ajustée ne dérive jamais ; un niveau
dérive à chaque détachement.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "comite-note-mesures.json"

# Horizons en mois et seuils en rendement : ceux qu'un comité écrit. Fixés
# AVANT la mesure, pour qu'elle ne choisisse pas les seuils qui l'arrangent.
HORIZONS_MONTHS = (3, 6, 12)
THRESHOLDS = (-0.15, 0.0, 0.05, 0.10, 0.20)


def raw_factors(months: list[str], adjusted: list[float], dividends: dict[str, float]) -> list[float]:
    """Facteur d'ajustement de chaque mois : clôture servie = brute × facteur.

    Remonte le temps depuis la dernière bougie. Un dividende détaché dans le
    mois `e` touche les mois STRICTEMENT antérieurs à `e`.
    """
    by_month: dict[str, float] = {}
    for day, amount in dividends.items():
        by_month[day[:7]] = by_month.get(day[:7], 0.0) + amount
    factors = [1.0] * len(months)
    running = 1.0
    for i in range(len(months) - 1, -1, -1):
        factors[i] = running
        paid = by_month.get(months[i])
        if paid:
            raw_close = adjusted[i] / running
            running *= 1.0 - paid / raw_close
    return factors


def measure_title(months: list[str], adjusted: list[float], dividends: dict[str, float],
                  last_complete: int) -> dict[str, Any]:
    factors = raw_factors(months, adjusted, dividends)
    raw = [a / f for a, f in zip(adjusted, factors)]

    # 1. La dérive d'un niveau : écart entre la clôture servie aujourd'hui et
    #    la clôture brute du même mois, c'est-à-dire ce qu'un seuil de cours
    #    écrit à l'époque comparait.
    drift = [
        {"month": m, "served": round(a, 4), "raw": round(r, 4), "drift_pct": round((1 - f) * 100, 3)}
        for m, a, r, f in zip(months, adjusted, raw, factors)
    ]

    # 2. Le basculement d'un rendement, fenêtre par fenêtre, sur les seules
    #    bougies complètes.
    by_horizon = []
    for h in HORIZONS_MONTHS:
        windows = []
        for s in range(0, last_complete - h + 1):
            e = s + h
            total = adjusted[e] / adjusted[s] - 1
            price = raw[e] / raw[s] - 1
            flips = [t for t in THRESHOLDS if (total >= t) != (price >= t)]
            windows.append({"start": months[s], "end": months[e], "total_return": total,
                            "price_return": price, "gap_pts": (total - price) * 100,
                            "flips": flips})
        gaps = [w["gap_pts"] for w in windows]
        flipped = [w for w in windows if w["flips"]]
        by_horizon.append({
            "horizon_months": h,
            "windows": len(windows),
            "gap_pts_min": round(min(gaps), 3) if gaps else None,
            "gap_pts_max": round(max(gaps), 3) if gaps else None,
            "windows_with_a_flip": len(flipped),
            "flip_pairs": sum(len(w["flips"]) for w in windows),
            "flipped": [{"start": w["start"], "end": w["end"],
                         "total_pct": round(w["total_return"] * 100, 2),
                         "price_pct": round(w["price_return"] * 100, 2),
                         "thresholds_pct": [round(t * 100) for t in w["flips"]]} for w in flipped],
        })
    return {"drift": drift, "max_drift_pct": max(d["drift_pct"] for d in drift), "returns": by_horizon}


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    months = frozen["months"]
    # La dernière bougie est servie EN COURS : elle ne ferme aucune fenêtre.
    last_complete = months.index(frozen["partial_last_month"]) - 1
    titles = {
        sym: {"currency": t["currency"],
              **measure_title(months, t["monthly_close_adjusted"], t["dividends"], last_complete)}
        for sym, t in frozen["titres"].items()
    }
    return {"as_of": frozen["as_of"], "last_complete_month": months[last_complete],
            "horizons_months": list(HORIZONS_MONTHS),
            "thresholds_pct": [round(t * 100) for t in THRESHOLDS], "titles": titles}


def summary_lines(result: dict[str, Any]) -> list[str]:
    # ASCII seul : la console du poste est en cp1252 (doctrine).
    lines = [f"as_of {result['as_of']}, last complete month {result['last_complete_month']}"]
    for sym, t in result["titles"].items():
        lines.append(f"{sym}: max level drift {t['max_drift_pct']:.3f} %")
        for r in t["returns"]:
            lines.append(
                f"  h={r['horizon_months']}m windows={r['windows']} gap_pts=[{r['gap_pts_min']}, {r['gap_pts_max']}]"
                f" flipped_windows={r['windows_with_a_flip']} flip_pairs={r['flip_pairs']}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, help="ecrire le resultat complet ici")
    args = parser.parse_args(argv)
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    if args.json:
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write("\n".join(summary_lines(result)) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
