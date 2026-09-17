"""Extraction des fixtures RÉELLES de la macro étendue.

Fige sur disque, une fois, ce que les tests hors réseau rejouent :

- les observations FRED de toutes les séries des groupes étendus (et de la
  courbe), lues sur l'export public SANS CLÉ
  `fred.stlouisfed.org/graph/fredgraph.csv` — mêmes séries, mêmes valeurs que
  l'API, qui exige une clé absente du poste. Les valeurs manquantes y sont
  vides ; elles sont réécrites en `"."`, la convention de l'API ;
- les lignes CFTC des deux rapports servis (Disaggregated et TFF), telles que
  l'API Socrata les rend, avec les mêmes `$select`/`$where` que le client.

Usage :

    python -m scripts.extract_macro_extended_fixtures

Fichiers gzippés : ~2 000 lignes CFTC et ~9 000 observations FRED pèseraient
plus d'un mégaoctet en clair. Ré-extraire change les nombres attendus des
tests : c'est voulu.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from app.services import cot_positioning as cot
from app.services import macro_extended as mx
from app.services.cftc import HISTORY_DAYS
from app.services.fred import FredClient

FIXTURES_DIR = (
    Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "macro_extended"
)
FREDGRAPH = "https://fred.stlouisfed.org/graph/fredgraph.csv"

# Profondeur par fréquence : de quoi calculer les deltas à 12 mois et la
# courbe « il y a un an », sans figer 400 points par série.
START_BY_FREQUENCY = {
    "daily": 400,  # jours calendaires
    "weekly": 800,
    "monthly": 800,
    "quarterly": 800,
}


def _group_keys() -> list[str]:
    keys: list[str] = []
    for group in mx.GROUPS.values():
        for k in group:
            if k not in keys:
                keys.append(k)
    return keys


def extract_fred(client: httpx.Client, today: date) -> dict:
    out: dict[str, list[list[str]]] = {}
    for key in _group_keys():
        spec = mx.spec_for(key)
        series_id = FredClient.SERIES[key]
        start = today - timedelta(days=START_BY_FREQUENCY[spec.frequency])
        resp = client.get(FREDGRAPH, params={"id": series_id, "cosd": start.isoformat()})
        resp.raise_for_status()
        rows = list(csv.reader(io.StringIO(resp.text)))[1:]
        out[series_id] = [[d, v if v not in ("", ".") else "."] for d, v in rows]
        time.sleep(0.3)
    return out


def extract_cftc(client: httpx.Client, today: date) -> dict:
    start = today - timedelta(days=HISTORY_DAYS)
    out = {}
    for report, dataset in cot.DATASETS.items():
        codes = sorted(c.code for c in cot.CONTRACTS if c.report == report)
        quoted = ",".join(f"'{c}'" for c in codes)
        resp = client.get(
            f"https://publicreporting.cftc.gov/resource/{dataset}.json",
            params={
                "$select": cot.select_fields(report),
                "$where": (
                    f"cftc_contract_market_code in({quoted}) AND "
                    f"report_date_as_yyyy_mm_dd >= '{start.isoformat()}T00:00:00'"
                ),
                "$order": "report_date_as_yyyy_mm_dd DESC",
                "$limit": 5000,
            },
        )
        resp.raise_for_status()
        out[report] = {
            "rows": resp.json(),
            "last_modified": resp.headers.get("x-soda2-truth-last-modified"),
        }
    return out


def main() -> None:
    today = date.today()
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        fred = extract_fred(client, today)
        cftc = extract_cftc(client, today)
    for name, payload in (
        ("fred_observations.json.gz", {"extracted_at": stamp, "series": fred}),
        ("cftc_rows.json.gz", {"extracted_at": stamp, "today": today.isoformat(), "reports": cftc}),
    ):
        with gzip.open(FIXTURES_DIR / name, "wt", encoding="utf-8") as fh:
            json.dump(payload, fh, separators=(",", ":"))
        print(name, (FIXTURES_DIR / name).stat().st_size, "octets")


if __name__ == "__main__":
    main()
