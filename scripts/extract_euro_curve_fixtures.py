"""Fige les fixtures RÉELLES de la courbe des taux euro et du Bund 10 ans.

Onzième script d'extraction du dépôt. Comme les dix autres : il rejoue la
mesure d'origine et réécrit `tests/fixtures/euro_curve/`. **Les ré-extraire
fait bouger les nombres attendus de `tests/test_euro_curve_network.py`, et
c'est voulu** — un nombre attendu qui ne bouge pas quand la donnée bouge ne
teste rien.

Chaque fixture protège une décision nommée :

- `ecb_yc_aaa_sr_10y.json` — la forme SDMX de la BCE, `dataSets` et
  `structure` **à la racine**, et les attributs qui NOMMENT le modèle
  (`SV_C_YM`) ;
- `bundesbank_bund_10y.json` — la forme SDMX-JSON **1.0**, où tout vit sous
  `data` : c'est elle qui prouve que « même forme SDMX » est faux pour cet
  hôte et qu'un déballage est nécessaire ;
- `ecb_yc_srs_10y_3m.json` — l'écart OFFICIEL de la BCE, qui sert de témoin
  au recalcul (38/38) ;
- `curve_snapshot.json` — les 22 séries de la courbe sur quelques séances,
  plus le Bund : de quoi bâtir un payload complet sans réseau.

Usage : `python -m scripts.extract_euro_curve_fixtures`
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import httpx

from app.services.ecb import EcbClient
from app.services.euro_curve import CURVE_TENORS, RATING_VARIANTS, series_key

OUT_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "euro_curve"
ECB_BASE = "https://data-api.ecb.europa.eu/service/data"
BUND_URL = (
    "https://api.statistiken.bundesbank.de/rest/data/BBSIS/"
    "D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A"
)
TIMEOUT = httpx.Timeout(60.0, connect=15.0)


def _write(name: str, payload: Any) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / name
    with io.open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(f"  {name} ({path.stat().st_size} octets)")


def _ecb(full_key: str, params: dict[str, Any]) -> dict:
    flow, _, key = full_key.partition(".")
    url = f"{ECB_BASE}/{flow}/{key}"
    with httpx.Client(timeout=TIMEOUT, headers={"Accept": "application/json"}) as c:
        r = c.get(url, params={**params, "format": "jsondata"})
    r.raise_for_status()
    return r.json()


def _bund(params: dict[str, Any]) -> dict:
    """La Bundesbank refuse `format=jsondata` (406) : c'est un paramètre propre
    à la BCE. `Accept: application/json` suffit, et rend du SDMX-JSON 1.0.
    """
    with httpx.Client(timeout=TIMEOUT, headers={"Accept": "application/json"}) as c:
        r = c.get(BUND_URL, params=params)
    r.raise_for_status()
    return r.json()


def main() -> int:
    print("extraction des fixtures de la courbe euro…")

    _write(
        "ecb_yc_aaa_sr_10y.json",
        _ecb(series_key("aaa", "SR_10Y"), {"lastNObservations": 5}),
    )
    _write(
        "ecb_yc_srs_10y_3m.json",
        _ecb("YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SRS_10Y_3M", {"lastNObservations": 5}),
    )
    _write("bundesbank_bund_10y.json", _bund({"lastNObservations": 5}))

    # Instantané d'assemblage : les 22 séries PARSÉES, plus le Bund.
    #
    # Parsées et non brutes, délibérément : les trois fixtures ci-dessus sont
    # les témoins des deux FORMES (racine BCE contre `data` Bundesbank), et
    # c'est là que le parsing se teste. L'instantané, lui, alimente
    # l'assemblage et la route — y recopier 22 structures SDMX complètes
    # pèserait 377 Ko pour retester le même parseur vingt-deux fois.
    snapshot: dict[str, Any] = {"ecb": {}, "bund": []}
    for variant in RATING_VARIANTS:
        for label, data_type, _ in CURVE_TENORS:
            payload = _ecb(
                series_key(variant, data_type), {"lastNObservations": 30}
            )
            history = EcbClient._parse_history(payload)
            snapshot["ecb"][f"{variant}/{label}"] = [
                [d.isoformat(), v] for d, v in (history or [])
            ]
    bund_payload = _bund({"startPeriod": "2026-08-01"})
    bund_history = EcbClient._parse_history(bund_payload.get("data", {}))
    snapshot["bund"] = [[d.isoformat(), v] for d, v in (bund_history or [])]
    _write("curve_snapshot.json", snapshot)

    print(f"écrit dans {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
