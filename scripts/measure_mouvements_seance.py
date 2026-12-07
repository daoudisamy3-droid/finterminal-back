"""D130 — de quelle séance parlent les quatre écrans de « mouvements du jour » ?

Décision et mesures : `docs/phase0/mouvements-seance.md`.

    python -m scripts.measure_mouvements_seance collecte --label avant-ouverture
    python -m scripts.measure_mouvements_seance analyse

`collecte` (réseau) lit les quatre écrans servis par `/markets/movers`, à 100
lignes, par le même `yf.screen` que le service, et ajoute une lecture au gel
`docs/phase0/mouvements-seance.json` : par ligne, les seuls champs qui datent
la cotation. `analyse` (hors réseau) relit le gel et rend les critères.

## Critères, fixés AVANT la première lecture

- C1 : `regularMarketTime` est un epoch sur au moins 95 % des lignes de
  chaque écran. Sinon, l'heure par ligne ne suffit pas à dater l'écran.
- C2 : `exchangeTimezoneName` est présent sur CHAQUE ligne qui porte une heure.
  C'est lui qui donne la date de séance (au fuseau de la place) ; une ligne
  sans fuseau sert une date `null` avec sa raison, jamais la date UTC.
- C3 : le nombre de dates de séance distinctes par écran. Une seule date par
  écran avant l'ouverture est attendu ; plus d'une se sert avec le nombre de
  lignes de chacune, et ne se « corrige » pas.
- C4 : les valeurs brutes de `marketState` rencontrées. Elles sont servies
  telles quelles : aucun « ouvert / fermé » n'en est dérivé.

Sortie 3 si un écran ne répond pas (rien n'est écrit) ; aucune valeur absente
n'est complétée.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parent.parent
FREEZE = REPO / "docs" / "phase0" / "mouvements-seance.json"
SCREENS = ("day_gainers", "day_losers", "most_actives", "most_shorted_stocks")
FIELDS = (
    "symbol",
    "regularMarketTime",
    "marketState",
    "exchangeTimezoneName",
    "gmtOffSetMilliseconds",
    "fullExchangeName",
)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def collecte(label: str) -> int:
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome")
    reading = {"label": label, "read_at": _now(), "screens": {}}
    for screen in SCREENS:
        try:
            raw = yf.screen(screen, count=100, session=session)
        except Exception as e:  # noqa: BLE001 — une panne sort en 3
            sys.stdout.write(f"{screen} illisible : {type(e).__name__}\n")
            return 3
        quotes = (raw or {}).get("quotes") or []
        if not quotes:
            sys.stdout.write(f"{screen} vide\n")
            return 3
        reading["screens"][screen] = {
            "total": (raw or {}).get("total"),
            "rows": [{k: q.get(k) for k in FIELDS} for q in quotes],
        }
    frozen = json.loads(FREEZE.read_text(encoding="utf-8")) if FREEZE.exists() else []
    frozen.append(reading)
    FREEZE.write_text(
        json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    sys.stdout.write(f"lecture {label} ajoutee ({len(frozen)} au gel)\n")
    return 0


def _local_date(row: dict) -> str | None:
    ts, tz = row.get("regularMarketTime"), row.get("exchangeTimezoneName")
    if not isinstance(ts, (int, float)) or not tz:
        return None
    return datetime.fromtimestamp(ts, timezone.utc).astimezone(ZoneInfo(tz)).date().isoformat()


def analyse() -> int:
    frozen = json.loads(FREEZE.read_text(encoding="utf-8"))
    for reading in frozen:
        sys.stdout.write(f"== {reading['label']} lu a {reading['read_at']}\n")
        for screen, block in reading["screens"].items():
            rows = block["rows"]
            n = len(rows)
            timed = [r for r in rows if isinstance(r.get("regularMarketTime"), (int, float))]
            zoned = [r for r in timed if r.get("exchangeTimezoneName")]
            dates = Counter(_local_date(r) for r in rows)
            states = Counter(r.get("marketState") for r in rows)
            zones = Counter(r.get("exchangeTimezoneName") for r in rows)
            c1 = len(timed) >= 0.95 * n
            c2 = len(zoned) == len(timed)
            sys.stdout.write(
                f"{screen}: {n} lignes / total {block['total']} | "
                f"C1 heure {len(timed)}/{n} {'passe' if c1 else 'ECHOUE'} | "
                f"C2 fuseau {len(zoned)}/{len(timed)} {'passe' if c2 else 'ECHOUE'} | "
                f"C3 dates {dict(dates)} | C4 etats {dict(states)} | fuseaux {dict(zones)}\n"
            )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mesure", choices=("collecte", "analyse"))
    parser.add_argument("--label", default="lecture")
    args = parser.parse_args()
    if args.mesure == "collecte":
        return collecte(args.label)
    return analyse()


if __name__ == "__main__":
    sys.exit(main())
