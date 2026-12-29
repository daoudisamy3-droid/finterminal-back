"""R72-1 — dix séances neuves : chacune a-t-elle 98 % de ses titres (ligne FINRA + clôture) ?

Critère écrit et poussé avant la lecture : ``docs/phase0/indice-achats-hors-bourse.md``
§ 4 (« dix séances consécutives à partir du lundi 14/12/2026, lues une fois »).
Aucune lecture chez SqueezeMetrics : la formule est jugée par C3 à C5 (R72).

    python -m scripts.measure_indice_couverture            # juge le gel
    python -m scripts.measure_indice_couverture --fetch    # relit les sources, UNE fois

Sortie 3 : source injoignable, moins de dix séances lisibles ou gel absent —
rien n'est conclu, rien n'est écrit.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from scripts import measure_indice_hors_bourse as dix

FREEZE = Path("docs/phase0/indice-hors-bourse-couverture.json")
WORK = Path("mesures/dix-r72-1")
START = date(2026, 12, 14)
SESSIONS = 10
THRESHOLD = 0.98


def judge(sessions: list[dict]) -> dict:
    """Le critère tel qu'écrit : dix séances, et CHACUNE à 98 % au moins."""
    return {
        "dix_seances": len(sessions) == SESSIONS,
        "chaque_seance_a_98_pour_cent": bool(sessions) and all(s["coverage"] >= THRESHOLD for s in sessions),
    }


def fetch() -> dict:
    WORK.mkdir(parents=True, exist_ok=True)
    dix.WORK = WORK  # une composition et des clôtures neuves, pas la copie du 12/12
    current, changes = dix.read_composition()

    files: dict[str, dict] = {}
    day = START
    while len(files) < SESSIONS and day <= date.today():
        if day.weekday() < 5:
            rows = dix.read_finra(day.isoformat())
            if rows:
                files[day.isoformat()] = rows
        day += timedelta(days=1)
    days = sorted(files)
    if len(days) < SESSIONS:
        raise ConnectionError(f"{len(days)} séances lisibles sur {SESSIONS}")

    compositions = {d: dix.members_on(d, current, changes) for d in days}
    wanted = set().union(*compositions.values())
    closes = dix.read_closes(wanted, days[0], (date.today() + timedelta(days=1)).isoformat())

    sessions = []
    for d in days:
        by_symbol = {s: closes[s][d] for s in compositions[d] if d in closes.get(s, {})}
        result = dix.dollar_weighted(files[d], by_symbol, compositions[d])
        no_finra = sorted(s for s in compositions[d] if dix.finra_symbol(s) not in files[d])
        no_close = sorted(s for s in compositions[d] if d not in closes.get(s, {}))
        sessions.append({
            "date": d,
            "members": result["members"],
            "missing": result["missing"],
            "missing_finra": no_finra,
            "missing_close": no_close,
            "coverage": round(result["coverage"], 5),
        })
    return {
        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "composition": {"urls": [dix.COMPOSITION, dix.CHANGES], "current": len(current)},
        "changes_in_window": [
            c for c in changes if days[0] < c["date"] <= days[-1]
        ],
        "sessions": sessions,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        try:
            freeze = fetch()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            sys.stdout.write(f"source injoignable ou séances manquantes : {type(error).__name__} {error}\n")
            return 3
        FREEZE.write_text(json.dumps(freeze, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not FREEZE.exists():
        sys.stdout.write("gel absent : lancer --fetch\n")
        return 3
    freeze = json.loads(FREEZE.read_text(encoding="utf-8"))
    verdict = judge(freeze["sessions"])
    sys.stdout.write(json.dumps({
        "criteres": verdict,
        "couvertures": {s["date"]: s["coverage"] for s in freeze["sessions"]},
        "titres_manquants": sorted({m for s in freeze["sessions"] for m in s["missing"]}),
    }, indent=1) + "\n")
    return 0 if all(verdict.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
