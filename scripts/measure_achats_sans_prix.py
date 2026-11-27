"""D45 — les achats groupés, un prix vide ne reliant rien, puis reliant un prix vide.

    python -m scripts.measure_achats_sans_prix [--json <f>]

LECTURE SEULE du jeu trimestriel SEC (`SEC_EDGAR_USER_AGENT` requise, jamais
imprimée). Le jeu est lu deux fois par `read_form345`, le code servi :
« avant » masque chaque prix vide par une valeur propre à sa ligne (le
comportement de D44 : un prix vide ne relie rien), « après » est la règle de
D45. Critères K1 à K4 : `docs/phase0/achats-sans-prix.md` §3, poussés avant la
lecture. Sortie 3, rien d'écrit, si le jeu ne se lit pas.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm
from scripts.measure_achats_groupes_doublons import download

OUT = "docs/phase0/achats-sans-prix-mesure.json"
NAMED = ["BWIV", "IRAB", "ARCI", "PONO", "PAAC", "AACOU", "KTWO", "ZKP"]
WATCH = NAMED + ["NBRG", "XSLLU"]
REAL = dm.split_duplicate_transactions


def masked(transactions: list[dict]) -> tuple[list[dict], int]:
    """Le code de D44 : un prix vide propre à chaque ligne, donc jamais égal."""
    hidden = [
        {**t, "price": f"<vide {i}>"} if t.get("price") is None else t
        for i, t in enumerate(transactions)
    ]
    kept, excluded = REAL(hidden)
    return [{**k, "price": None} if isinstance(k.get("price"), str) else k for k in kept], excluded


def _line(t: dict) -> dict:
    declared = t.get("_form4") or {}
    return {
        "depot": declared.get("accession"),
        "date": t.get("date"),
        "titres": str(t.get("shares")),
        "prix": None if t.get("price") is None else str(t.get("price")),
        "declarants": declared.get("names"),
        "detention": declared.get("held"),
        "nature_et_notes": declared.get("said"),
    }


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

    dm.split_duplicate_transactions = masked
    try:
        before, window = rdm.read_form345(payload)
    finally:
        dm.split_duplicate_transactions = REAL

    # Les paires nouvellement reliées, émetteur par émetteur, pour K2 et K3.
    linked: list[dict] = []
    priced_changed: list[dict] = []

    def recording(transactions: list[dict]) -> tuple[list[dict], int]:
        kept, excluded = REAL(transactions)
        old = {id(k["_row"]) for k in masked(transactions)[0]}
        new = {id(k["_row"]) for k in kept}
        dropped = [t for t in transactions if id(t["_row"]) in old - new]
        revived = [t for t in transactions if id(t["_row"]) in new - old]
        symbol = dm.clean_issuer_symbol(transactions[0]["_submission"].get("ISSUERTRADINGSYMBOL"))
        for t in dropped + revived:
            if t.get("price") is not None:
                priced_changed.append({"symbol": symbol, **_line(t)})
        for t in dropped:
            same = [
                u
                for u in transactions
                if u is not t
                and u.get("price") is None
                and (u.get("date"), u.get("shares")) == (t.get("date"), t.get("shares"))
                and id(u["_row"]) in new
            ]
            linked.append(
                {
                    "symbol": symbol,
                    "ecartee": _line(t),
                    "gardee_meme_date_et_quantite": [_line(u) for u in same],
                }
            )
        return kept, excluded

    dm.split_duplicate_transactions = recording
    try:
        after, _ = rdm.read_form345(payload)
    finally:
        dm.split_duplicate_transactions = REAL

    rows = []
    for cik in sorted(set(before) | set(after)):
        b, a = before.get(cik), after.get(cik)
        rows.append(
            {
                "issuer_cik": cik,
                "symbol": (a or b)["symbol"],
                "acheteurs_avant": dm.count_buyers(b) if b else 0,
                "acheteurs_apres": dm.count_buyers(a) if a else 0,
                "achats_avant": b["transactions"] if b else 0,
                "achats_apres": a["transactions"] if a else 0,
                "valeur_avant": str(b["value"]) if b else None,
                "valeur_apres": str(a["value"]) if a else None,
            }
        )
    named = [r for r in rows if r["symbol"] in NAMED]
    k1_broken = [r for r in named if r["acheteurs_apres"] >= 2]
    value_changed = [r for r in rows if r["valeur_avant"] != r["valeur_apres"]]
    k4_broken = [
        r
        for r in rows
        if r["acheteurs_apres"] > r["acheteurs_avant"] or r["achats_apres"] > r["achats_avant"]
    ]
    crossed = [r for r in rows if r["acheteurs_avant"] >= 2 and r["acheteurs_apres"] < 2]
    result = {
        "jeu": quarter,
        "fenetre_depots": [str(window[0]), str(window[1])],
        "emetteurs_acheteurs": len(rows),
        "deux_acheteurs_ou_plus_avant": sum(r["acheteurs_avant"] >= 2 for r in rows),
        "deux_acheteurs_ou_plus_apres": sum(r["acheteurs_apres"] >= 2 for r in rows),
        "doublons_ecartes_en_plus": len(linked),
        "K1_nommes_trouves": len(named),
        "K1_restent_a_deux_ou_plus": k1_broken,
        "K1_tient": len(named) == len(NAMED) and not k1_broken,
        "K2_achats_au_prix_declare_changes": priced_changed,
        "K2_valeurs_changees": value_changed,
        "K2_tient": not priced_changed and not value_changed,
        "K3_paires_a_relire": linked,
        "K4_hausses": k4_broken,
        "K4_tient": not k4_broken,
        "passent_sous_deux": crossed,
        "relus": [r for r in rows if r["symbol"] in WATCH],
    }
    with open(args.json, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    sys.stdout.write(
        f"{quarter} deux+ {result['deux_acheteurs_ou_plus_avant']} -> "
        f"{result['deux_acheteurs_ou_plus_apres']} sous_deux {len(crossed)} "
        f"ecartes_en_plus {len(linked)} K1 {result['K1_tient']} K2 {result['K2_tient']} "
        f"K4 {result['K4_tient']} (K3 a relire)\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
