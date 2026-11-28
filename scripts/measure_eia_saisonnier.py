"""R25 — l'ecart a la moyenne 5 ans du petrole, recoupe sans la cle.

    python -m scripts.measure_eia_saisonnier --fetch   # telecharge et gele
    python -m scripts.measure_eia_saisonnier           # rejoue sur le gel

Criteres fixes AVANT la mesure, sur les sept series servies :

- C1 : la moyenne 5 ans recalculee sur l'historique PUBLIC (pages `dnav`, sans
  cle) egale celle que la production sert par l'API v2, a 0,001 pres ;
- C2 : la valeur courante du rapport egale, a la meme date, celle de
  l'historique public, a 0,001 pres (unite et facteur 1 000 compris) ;
- C3 : le nombre d'observations est le meme.

Le payload rejoue sort de la VRAIE route (`energy_petroleum`), nourrie des
CSV publics et de l'historique gele : c'est aussi la fixture du front.

Sortie : 0 tout passe, 1 un critere tombe, 3 la source ne repond pas.
"""

import argparse
import asyncio
import json
import re
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from app.routes import macro
from app.services import eia as eia_client
from app.services import eia_energy as energy

PHASE0 = Path(__file__).resolve().parent.parent / "docs" / "phase0"
FROZEN = PHASE0 / "eia-saisonnier-brut.json"
SERVED = PHASE0 / "eia-saisonnier-servi.json"
OUTPUT = PHASE0 / "eia-saisonnier.json"
HISTORY_URL = "https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s={series}&f=W"
CSV_BASE = "https://ir.eia.gov/wpsr/"
TOLERANCE = 0.001

MONTHS = {m: i for i, m in enumerate(
    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), start=1)}
CELL = re.compile(r"<td class='B([356])'>(.*?)</td>", re.S)


def parse_history(html: str) -> list[tuple[str, float]]:
    """Lignes `annee-mois` puis couples (mm/dd, valeur) du tableau public."""
    out, year, day = [], None, None
    for kind, body in CELL.findall(html):
        text = body.replace("&nbsp;", "").strip()
        if kind == "6":
            found = re.match(r"(\d{4})-([A-Z][a-z]{2})$", text)
            year = int(found.group(1)) if found and found.group(2) in MONTHS else None
        elif kind == "5":
            found = re.match(r"(\d{2})/(\d{2})$", text)
            day = (int(found.group(1)), int(found.group(2))) if found else None
        elif year and day and text:
            value = energy.parse_number(text)
            if value is not None:
                out.append((date(year, *day).isoformat(), value))
            day = None
    return out


def _get(url: str) -> tuple[bytes, str | None]:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read(), response.headers.get("last-modified")


def fetch(fetched_on: str) -> None:
    csv, histories = {}, {}
    for number in sorted(energy.WPSR_TABLES):
        url = CSV_BASE + energy.WPSR_TABLE_URL.format(number=number)
        body, stamp = _get(url)
        csv[str(number)] = {"url": url, "last_modified": stamp,
                            "text": body.decode(energy.CSV_ENCODING)}
    for metric in energy.PETROLEUM_METRICS:
        if metric.v2_series is None:
            continue
        url = HISTORY_URL.format(series=metric.v2_series)
        body, _ = _get(url)
        rows = [r for r in parse_history(body.decode("latin-1")) if r[0] >= "2019-01-01"]
        if len(rows) < 200:
            raise ValueError(f"{metric.v2_series} : {len(rows)} observations lues")
        histories[metric.key] = {"url": url, "observations": rows}
    FROZEN.write_text(json.dumps(
        {"fetched_on": fetched_on, "csv": csv, "histories": histories},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


class _Frozen:
    """Le client EIA de la route, nourri du gel."""

    api_v2_enabled = True

    def __init__(self, frozen: dict) -> None:
        self.frozen = frozen

    async def get_petroleum_report(self) -> dict:
        csv = self.frozen["csv"]
        return {"tables": {n: csv[n]["last_modified"] for n in csv},
                "raw": {n: csv[n]["text"] for n in csv}}

    async def get_seasonal_histories(self, today: date) -> dict:
        start = today - timedelta(days=eia_client.SEASONAL_HISTORY_DAYS)
        scales = {m.key: m.v2_scale for m in energy.PETROLEUM_METRICS}
        return {
            key: [(date.fromisoformat(d), round(v * scales[key], 6))
                  for d, v in entry["observations"]
                  if start <= date.fromisoformat(d) <= today]
            for key, entry in self.frozen["histories"].items()
        }


def replay(frozen: dict, today: date) -> dict:
    macro.today_local = lambda: today
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(eia=_Frozen(frozen))))
    return asyncio.run(macro.energy_petroleum(request))


def judge(payload: dict, served: dict, frozen: dict) -> list[dict]:
    seasonal = payload["data"]["blocks"]["seasonal"]["series"]
    current = {}
    for block in ("stocks", "supply", "refining"):
        current.update(payload["data"]["blocks"][block]["series"])
    scales = {m.key: m.v2_scale for m in energy.PETROLEUM_METRICS}
    period_end = payload["data"]["period_end"]
    rows = []
    for key, expected in served["series"].items():
        got = seasonal[key]
        public = dict(frozen["histories"][key]["observations"]).get(period_end)
        public = None if public is None else public * scales[key]
        rows.append({
            "key": key,
            "average_served": expected["five_year_average"],
            "average_public": got.get("five_year_average"),
            "current_report": current[key]["value"],
            "current_public": None if public is None else round(public, 4),
            "observations_served": expected["observations"],
            "observations_public": got.get("observations"),
            "c1": got.get("five_year_average") is not None
            and abs(got["five_year_average"] - expected["five_year_average"]) <= TOLERANCE,
            "c2": public is not None and abs(public - current[key]["value"]) <= TOLERANCE,
            "c3": got.get("observations") == expected["observations"],
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    served = json.loads(SERVED.read_text(encoding="utf-8"))
    if args.fetch:
        try:
            fetch(date.today().isoformat())
        except (OSError, ValueError) as exc:
            sys.stdout.write(f"source muette ou illisible : {exc}\n")
            return 3
    if not FROZEN.exists():
        sys.stdout.write("aucun gel : lancer --fetch\n")
        return 3
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    payload = replay(frozen, date.fromisoformat(served["read_on"]))
    if payload["data"]["period_end"] != served["period_end"]:
        sys.stdout.write("le rapport gele n'est plus la semaine servie\n")
        return 3
    rows = judge(payload, served, frozen)
    passed = len(rows) == 7 and all(r["c1"] and r["c2"] and r["c3"] for r in rows)
    OUTPUT.write_text(json.dumps(
        {"period_end": served["period_end"], "passed": passed, "series": rows,
         "payload": payload}, ensure_ascii=False, indent=1), encoding="utf-8")
    for row in rows:
        sys.stdout.write(
            f"{row['key']:22} c1={row['c1']} c2={row['c2']} c3={row['c3']} "
            f"servi={row['average_served']} public={row['average_public']} "
            f"obs={row['observations_served']}/{row['observations_public']}\n")
    sys.stdout.write("PASSE\n" if passed else "REFUSE\n")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
