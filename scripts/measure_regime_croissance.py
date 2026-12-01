"""Lot 10b-0 — l'élan 3 mois contre 12 mois dit-il autre chose que l'écran ?

Protocole : `docs/phase0/regime-croissance.md` §0, commité avant ce script.
FRED sans clé (`fredgraph.csv`, comme à 10c-0).

Usage : `python -m scripts.measure_regime_croissance`
Écrit `docs/phase0/regime-croissance.json`.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.measure_regime_inflation_liquidite import fetch_fred_csv  # noqa: E402

RESULT_FILE = ROOT / "docs" / "phase0" / "regime-croissance.json"
SERIES = ("PAYEMS", "INDPRO", "RSAFS")
SINCE = date(2000, 1, 1)


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def measure(obs: list[tuple[date, float]]) -> dict[str, Any]:
    """Un mois ne compte que si les 24 niveaux qu'il lit se suivent sans trou."""
    n = same = momentum_up = level_up = skipped = 0
    for i in range(len(obs)):
        d = obs[i][0]
        if d < SINCE:
            continue
        # 12 variations mensuelles = 13 niveaux consécutifs.
        if i < 12 or _months_between(obs[i - 12][0], d) != 12:
            skipped += 1
            continue
        v = [x for _, x in obs[i - 12 : i + 1]]
        monthly = [v[k] / v[k - 1] - 1 for k in range(1, 13)]
        computed = _sign(mean(monthly[-3:]) - mean(monthly))
        # Ce que l'écran montre : les variations 3 mois et 1 an, à 2 décimales.
        c3 = round((v[-1] / v[-4] - 1) * 100, 2)
        c12 = round((v[-1] / v[0] - 1) * 100, 2)
        read = _sign(((1 + c3 / 100) ** (1 / 3)) - ((1 + c12 / 100) ** (1 / 12)))
        n += 1
        same += computed == read
        momentum_up += computed > 0
        level_up += mean(v[-3:]) > mean(v[-12:])
    return {
        "months": n,
        "skipped_for_gap": skipped,
        "monthly_reading_agrees_with_screen_pct": round(100 * same / n, 2),
        "monthly_momentum_positive_pct": round(100 * momentum_up / n, 2),
        "level_avg_3m_above_12m_pct": round(100 * level_up / n, 2),
        "level_minority_sign_pct": round(100 * min(level_up, n - level_up) / n, 2),
    }


def main() -> int:
    out: dict[str, Any] = {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "since": SINCE.isoformat(),
        "series": {},
    }
    for sid in SERIES:
        obs, digest = fetch_fred_csv(sid)
        out["series"][sid] = {
            "sha256": digest,
            "last_date": obs[-1][0].isoformat(),
            "last_value": obs[-1][1],
            **measure(obs),
        }
    RESULT_FILE.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(out, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
