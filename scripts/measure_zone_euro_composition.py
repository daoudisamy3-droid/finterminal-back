"""D55 : sous quel code de zone la BCE publie-t-elle le PIB et le chômage ?

Lit, pour les deux séries du tableau de bord zone euro, les codes `I8`, `I9`,
`I10` et `U2` : première et dernière période, nombre d'observations, titre
publié, et écarts avec la série lue jusqu'ici (`I9`).

Sortie : `docs/phase0/zone-euro-composition.json`. Code 3, sans rien écrire, si
le témoin (`I9`, qui répond depuis toujours) ne répond pas.

    python -m scripts.measure_zone_euro_composition
"""

from __future__ import annotations

import csv
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

BASE = "https://data-api.ecb.europa.eu/service/data"
SERIES = {
    "GDP_EUR": "MNA/Q.Y.{zone}.W2.S1.S1.B.B1GQ._Z._Z._Z.EUR.LR.GY",
    "UNEMPLOYMENT_EUR": "LFSI/M.{zone}.S.UNEHRT.TOTAL0.15_74.T",
}
ZONES = ("I8", "I9", "I10", "U2")
OUT = Path("docs/phase0/zone-euro-composition.json")


def read(client: httpx.Client, path: str) -> dict:
    resp = client.get(f"{BASE}/{path}", params={"format": "csvdata"})
    if resp.status_code != 200 or not resp.text.strip():
        return {"status": resp.status_code, "obs": {}, "title": None}
    rows = list(csv.DictReader(io.StringIO(resp.text)))
    obs = {r["TIME_PERIOD"]: float(r["OBS_VALUE"]) for r in rows if r.get("OBS_VALUE")}
    title = (rows[0].get("TITLE_COMPL") or rows[0].get("TITLE")) if rows else None
    return {"status": resp.status_code, "obs": obs, "title": title}


def main() -> int:
    measured: dict = {}
    with httpx.Client(timeout=60.0) as client:
        for key, template in SERIES.items():
            raw = {z: read(client, template.format(zone=z)) for z in ZONES}
            reference = raw["I9"]["obs"]
            if not reference:
                sys.stdout.write(f"temoin {key} I9 muet, rien d'ecrit\n")
                return 3
            measured[key] = {}
            for zone, r in raw.items():
                obs = r["obs"]
                periods = sorted(obs)
                common = sorted(set(obs) & set(reference))
                gaps = [abs(obs[p] - reference[p]) for p in common]
                measured[key][zone] = {
                    "http_status": r["status"],
                    "title": r["title"],
                    "count": len(periods),
                    "first": periods[0] if periods else None,
                    "last": periods[-1] if periods else None,
                    "last_values": {p: obs[p] for p in periods[-4:]},
                    "common_with_i9": len(common),
                    "max_gap_with_i9": max(gaps) if gaps else None,
                    "mean_gap_with_i9": sum(gaps) / len(gaps) if gaps else None,
                    "i9_periods_missing": len(set(reference) - set(obs)),
                }
    payload = {
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "series": SERIES,
        "zones": measured,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(f"ecrit {OUT.as_posix()}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
