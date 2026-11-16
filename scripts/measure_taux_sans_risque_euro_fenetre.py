"""R11-1b — sur combien de jours lire le rendement quotidien des titres fédéraux ?

Le protocole est fixé dans `docs/phase0/taux-sans-risque-euro.md` §8, commité
et poussé seul (`d01f6bd`) AVANT que ce script existe. Ce script ne décide rien
que le §8.2 ne dise.

- C : `BBSIS` `D.I.UMU.RD.EUR.S1311.B.A604.R0910.R.A.A._Z._Z.A`, lue par le
  même chemin que R11-0b (`fetch_c`, importée), du 2000-01-01 au jour de la
  mesure.
- M7 : écart en jours civils entre deux séances consécutives.

Usage : `python -m scripts.measure_taux_sans_risque_euro_fenetre [--today AAAA-MM-JJ]`
Écrit `docs/phase0/taux-sans-risque-euro-fenetre.json`. Sort en 3 sans rien
écrire si la Bundesbank ne répond pas.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import date
from typing import Any

from scripts.measure_taux_sans_risque_euro import ROOT, _out
from scripts.measure_taux_sans_risque_euro_c import C_FLOW, C_KEY, fetch_c

RESULT_FILE = ROOT / "docs" / "phase0" / "taux-sans-risque-euro-fenetre.json"

#: §8.2 — début de la lecture et fenêtres candidates, fixés avant la lecture.
M7_START = date(2000, 1, 1)
RECENT_START = date(2015, 1, 1)
WINDOW_CANDIDATES = (7, 10, 14, 21)


def m7_gaps(c: list[tuple[date, float]]) -> list[dict[str, Any]]:
    """Écarts en jours civils entre séances consécutives, du plus grand au plus petit."""
    gaps = [
        {"after": prev.isoformat(), "before": cur.isoformat(), "days": (cur - prev).days}
        for (prev, _), (cur, _) in zip(c, c[1:])
    ]
    return sorted(gaps, key=lambda g: (-g["days"], g["after"]))


def choose_window(max_gap: int) -> dict[str, Any]:
    """§8.2 : la plus petite candidate STRICTEMENT supérieure au plus long trou."""
    for w in WINDOW_CANDIDATES:
        if w > max_gap:
            return {"window_days": w, "longer_gaps_named": False}
    return {"window_days": WINDOW_CANDIDATES[-1], "longer_gaps_named": True}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--today", default=None)
    args = parser.parse_args(argv)
    today = date.fromisoformat(args.today) if args.today else date.today()

    _out(f"lecture Bundesbank C {M7_START} -> {today}")
    c = asyncio.run(fetch_c(M7_START, today))
    if not c:
        _out("Bundesbank muette sur C : aucune mesure ecrite")
        return 3

    gaps = m7_gaps(c)
    recent = [g for g in gaps if g["after"] >= RECENT_START.isoformat()]
    choice = choose_window(gaps[0]["days"])
    result = {
        "measured_on": today.isoformat(),
        "protocol": "docs/phase0/taux-sans-risque-euro.md#8",
        "protocol_commit": "d01f6bd",
        "series_c": {"flow": C_FLOW, "key": C_KEY, "sessions": len(c),
                     "first": c[0][0].isoformat(), "last": c[-1][0].isoformat(),
                     "last_value_percent": c[-1][1]},
        "m7_max_gap": gaps[0],
        "m7_top5": gaps[:5],
        "m7_max_gap_since_2015": recent[0] if recent else None,
        "window_candidates": list(WINDOW_CANDIDATES),
        "verdict": choice,
    }
    RESULT_FILE.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _out(f"M7 max {gaps[0]['days']} j ({gaps[0]['after']} -> {gaps[0]['before']}) ; "
         f"W = {choice['window_days']} j")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
