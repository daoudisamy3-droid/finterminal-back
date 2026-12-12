"""D155 - sous quelle forme FINRA range-t-il les classes d'actions en Reg SHO ?

Lit le fichier consolide du CDN FINRA et l'API `regShoDaily` pour les memes
seances, puis compare titre par titre. Sans cle, rejouable.

    python -m scripts.measure_regsho_classes 20261210 20261211

La somme est faite SANS filtrer la casse, comme l'API repond : `BCPC` tombe
expres (ses lignes portent aussi `BCpC`), c'est la seconde mesure de D155.
Sort 1 si un titre du panel differe, 3 si une lecture ne repond pas.
"""

from __future__ import annotations

import json
import sys
import urllib.request
from collections import Counter

CDN = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol{day}.txt"
API = "https://api.finra.org/data/group/otcMarket/name/regShoDaily"
FIELD = "securitiesInformationProcessorSymbolIdentifier"
# Classes d'actions connues, et `BCPC` comme temoin a symbole nu.
PANEL = ["BRK/A", "BRK/B", "BF/A", "BF/B", "HEI/A", "LEN/B", "MOG/A", "BCPC"]


def read_cdn(day: str) -> dict[str, tuple[float, float]]:
    # Le CDN refuse l'agent par defaut de urllib : nom generique, aucun contact.
    req = urllib.request.Request(
        CDN.format(day=day), headers={"User-Agent": "finterminal-measure"}
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        text = resp.read().decode("ascii", "replace")
    rows: dict[str, tuple[float, float]] = {}
    for line in text.splitlines()[1:]:
        parts = line.split("|")
        if len(parts) >= 5:
            rows[parts[1]] = (float(parts[2]), float(parts[4]))
    return rows


def read_api(symbol: str, day: str) -> list[dict]:
    iso = f"{day[:4]}-{day[4:6]}-{day[6:]}"
    body = {
        "limit": 100,
        "compareFilters": [
            {"fieldName": FIELD, "fieldValue": symbol, "compareType": "equal"}
        ],
        "dateRangeFilters": [
            {"fieldName": "tradeReportDate", "startDate": iso, "endDate": iso}
        ],
    }
    req = urllib.request.Request(
        API,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else []  # 204 : aucun corps


def main(days: list[str]) -> int:
    ok = True
    for day in days:
        try:
            cdn = read_cdn(day)
            shapes = Counter(
                "".join(c for c in s if not c.isalnum() or c.islower())
                for s in cdn
            )
            slash = sorted(s for s in cdn if "/" in s)
            print(f"{day} : {len(cdn)} symboles, formes non majuscules {dict(shapes)}")
            print(f"  avec barre : {len(slash)}, suffixes "
                  f"{dict(Counter(s.split('/', 1)[1] for s in slash))}")
            for symbol in PANEL:
                rows = read_api(symbol, day)
                short = sum(r.get("shortParQuantity") or 0 for r in rows)
                total = sum(r.get("totalParQuantity") or 0 for r in rows)
                ref = cdn.get(symbol)
                same = ref is not None and abs(short - ref[0]) < 1e-3 and abs(total - ref[1]) < 1e-3
                ok = ok and (same or (ref is None and not rows))
                print(f"  {symbol:6} api={len(rows)} lignes short={short:.2f} total={total:.2f} "
                      f"cdn={ref} egal={same}")
            for bare in ("BRKB", "BFB"):
                print(f"  {bare:6} api={len(read_api(bare, day))} lignes cdn={cdn.get(bare)}")
        except OSError as exc:
            print(f"{day} : lecture impossible ({type(exc).__name__})")
            return 3
    print("C1 (API = consolide sur le panel) :", "passe" if ok else "tombe")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["20261210", "20261211"]))
