"""D302-2 — les trois postes pétrole que l'API v2 ne sert pas encore.

`crude_spr`, `total_ex_spr` et `net_imports_total` n'ont pas d'identifiant v2
dans `PETROLEUM_METRICS` : depuis D302 ils sortent `no_v2_series`. On ne les
reconstitue PAS par addition (doctrine énergie). Cette sonde vérifie, avec la
clé, les identifiants candidats que l'EIA publie pour ces lignes du rapport.

Critères FIXÉS D'AVANCE, par série :
  C1  la route rend HTTP 200 et au moins 260 observations hebdomadaires
      (5 ans, la profondeur que lit la moyenne saisonnière) ;
  C2  sa dernière semaine est celle de `WCESTUS1` (référence déjà vérifiée) ;
  C3  l'unité servie est celle attendue (`MBBL` pour les stocks,
      `MBBL/D` pour les flux) — c'est elle qui fixe `v2_scale`.
Passe si C1, C2 et C3 tiennent pour la série.

Sorties : 0 mesure écrite (passée ou non), 3 sans clé ou sans réseau (rien
d'écrit). La clé n'est JAMAIS imprimée ni écrite ; l'URL non plus.

Lancer depuis le poste, la clé étant sur Railway :
    railway run -s finterminal-back .venv/Scripts/python -m scripts.measure_d302_2_series_v2
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import httpx

OUT = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "d302-2-series-v2.json"
BASE = "https://api.eia.gov/v2"
REFERENCE = ("WCESTUS1", "petroleum/stoc/wstk")
# (clé de la métrique, identifiant candidat, route, unité attendue)
CANDIDATES = (
    ("crude_spr", "WCSSTUS1", "petroleum/stoc/wstk", "MBBL"),
    ("total_ex_spr", "WTTSTUS1", "petroleum/stoc/wstk", "MBBL"),
    ("net_imports_total", "WTTNTUS2", "petroleum/sum/sndw", "MBBL/D"),
)
MIN_OBSERVATIONS = 260
EXIT_NO_SOURCE = 3


def _fetch(client: httpx.Client, key: str, series: str, route: str) -> dict:
    start = (date.today() - timedelta(days=365 * 5 + 30)).isoformat()
    params = {
        "api_key": key,
        "frequency": "weekly",
        "data[0]": "value",
        "facets[series][]": series,
        "start": start,
        "sort[0][column]": "period",
        "sort[0][direction]": "desc",
        "length": 5000,
        "offset": 0,
    }
    resp = client.get(f"{BASE}/{route}/data/", params=params)
    rows = []
    if resp.status_code == 200:
        rows = ((resp.json() or {}).get("response") or {}).get("data") or []
    return {
        "series": series,
        "route": route,
        "http_status": resp.status_code,
        "observations": len(rows),
        "last_period": rows[0].get("period") if rows else None,
        "last_value": rows[0].get("value") if rows else None,
        "units": sorted({str(r.get("units")) for r in rows}) if rows else [],
        "description": rows[0].get("series-description") if rows else None,
    }


def main() -> int:
    key = os.environ.get("EIA_API_KEY")
    if not key:
        sys.stdout.write("EIA_API_KEY absente : rien mesure, rien ecrit\n")
        return EXIT_NO_SOURCE
    try:
        with httpx.Client(timeout=30.0) as client:
            reference = _fetch(client, key, *REFERENCE)
            measured = [
                (metric, unit, _fetch(client, key, series, route))
                for metric, series, route, unit in CANDIDATES
            ]
    except httpx.HTTPError as e:
        sys.stdout.write(f"reseau : {type(e).__name__}, rien ecrit\n")
        return EXIT_NO_SOURCE
    if reference["http_status"] != 200 or not reference["last_period"]:
        sys.stdout.write("reference WCESTUS1 illisible : rien ecrit\n")
        return EXIT_NO_SOURCE

    rows = []
    for metric, unit, row in measured:
        c1 = row["http_status"] == 200 and row["observations"] >= MIN_OBSERVATIONS
        c2 = row["last_period"] == reference["last_period"]
        c3 = row["units"] == [unit]
        rows.append({"key": metric, "expected_unit": unit, **row,
                     "c1": c1, "c2": c2, "c3": c3, "passed": c1 and c2 and c3})
        sys.stdout.write(
            f"{metric} {row['series']} : {row['observations']} obs, "
            f"{row['last_period']}, {row['units']} -> "
            f"{'passe' if rows[-1]['passed'] else 'echoue'}\n"
        )
    OUT.write_text(
        json.dumps(
            {"measured_on": date.today().isoformat(), "reference": reference,
             "series": rows, "passed": all(r["passed"] for r in rows)},
            ensure_ascii=False, indent=1,
        ) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
