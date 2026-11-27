"""D44 — les achats groupés, déclarants comptés un à un puis par dépôt conjoint.

    python -m scripts.measure_achats_conjoints [--json <f>]

LECTURE SEULE du jeu trimestriel SEC (`SEC_EDGAR_USER_AGENT` requise, jamais
imprimée). Le jeu est lu par `read_form345`, le code servi : « avant » est le
compte de D43-2 (déclarants distincts, `len(buyers)`), « après » celui de D44
(`count_buyers`). Critères K1 à K3 : `docs/phase0/achats-conjoints.md` §3,
poussés avant la lecture. Sortie 3, rien d'écrit, si le jeu ne se lit pas.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import zipfile

from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm
from scripts.measure_achats_groupes_doublons import download

OUT = "docs/phase0/achats-conjoints-mesure.json"
WATCH = ["MLYS", "RMCF", "LOGC", "TPVG", "SABR", "AHCO", "HTGC"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default=OUT)
    args = parser.parse_args()
    if not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absente, rien de mesure.\n")
        return 3
    try:
        got = download()
    except Exception as e:  # noqa: BLE001
        sys.stdout.write(f"jeu illisible ({type(e).__name__}), rien d'ecrit.\n")
        return 3
    if got is None:
        sys.stdout.write("aucun jeu publie, rien d'ecrit.\n")
        return 3
    quarter, payload = got
    aggregates, window = rdm.read_form345(payload)
    # Les noms des déclarants, pour relire chaque groupe réuni (jamais un critère).
    names: dict[str, str] = {}
    with zipfile.ZipFile(io.BytesIO(payload)) as zf, zf.open("REPORTINGOWNER.tsv") as h:
        for r in csv.DictReader(io.TextIOWrapper(h, "utf-8", errors="replace"), delimiter="\t"):
            names[(r.get("RPTOWNERCIK") or "").strip()] = (r.get("RPTOWNERNAME") or "").strip()

    rows = []
    for cik, a in aggregates.items():
        joint = [g for g in a["owner_groups"] if len(g) > 1]
        rows.append(
            {
                "issuer_cik": cik,
                "symbol": a["symbol"],
                "avant": len(a["buyers"]),
                "apres": dm.count_buyers(a),
                "depots_conjoints_gardes": len(joint),
                "declarants": sorted(names.get(b, b) for b in a["buyers"]),
            }
        )

    solo_only = [r for r in rows if r["depots_conjoints_gardes"] == 0]
    k2_broken = [r for r in solo_only if r["avant"] != r["apres"]]
    k3_broken = [r for r in rows if r["apres"] > r["avant"]]
    mlys = [r for r in rows if r["symbol"] == "MLYS"]
    crossed = sorted(
        (r for r in rows if r["avant"] >= 2 and r["apres"] < 2),
        key=lambda r: r["issuer_cik"],
    )
    result = {
        "jeu": quarter,
        "fenetre_depots": [str(window[0]), str(window[1])],
        "emetteurs_acheteurs": len(rows),
        "emetteurs_avec_depot_conjoint_garde": len(rows) - len(solo_only),
        "deux_acheteurs_ou_plus_avant": sum(r["avant"] >= 2 for r in rows),
        "deux_acheteurs_ou_plus_apres": sum(r["apres"] >= 2 for r in rows),
        "trois_acheteurs_ou_plus_avant": sum(r["avant"] >= 3 for r in rows),
        "trois_acheteurs_ou_plus_apres": sum(r["apres"] >= 3 for r in rows),
        "K1_mlys": mlys,
        "K1_tient": len(mlys) == 1 and mlys[0]["avant"] == 5 and mlys[0]["apres"] == 1,
        "K2_emetteurs_sans_conjoint": len(solo_only),
        "K2_changes": k2_broken,
        "K2_tient": not k2_broken,
        "K3_hausses": k3_broken,
        "K3_tient": not k3_broken,
        "passent_sous_deux": len(crossed),
        "emetteurs_passes_sous_deux": crossed,
        "relus": [r for r in rows if r["symbol"] in WATCH],
    }
    # Les noms ne sont gardés que là où on les relit : le gel reste petit.
    keep = {r["issuer_cik"] for r in crossed} | {r["issuer_cik"] for r in result["relus"]}
    for r in rows:
        if r["issuer_cik"] not in keep:
            r.pop("declarants")
    with open(args.json, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    sys.stdout.write(
        f"{quarter} deux+ {result['deux_acheteurs_ou_plus_avant']} -> "
        f"{result['deux_acheteurs_ou_plus_apres']} sous_deux {len(crossed)} "
        f"K1 {result['K1_tient']} K2 {result['K2_tient']} K3 {result['K3_tient']}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
