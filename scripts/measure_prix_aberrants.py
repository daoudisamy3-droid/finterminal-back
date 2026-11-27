"""D46 — les prix par action aberrants des achats groupés (un total dans la case du prix).

    python -m scripts.measure_prix_aberrants [--json <f>] [--zip <f>]
        [--quarter 2025q4] [--rule d46-0|d46-1]

LECTURE SEULE du jeu trimestriel SEC (`SEC_EDGAR_USER_AGENT` requise, jamais
imprimée ; `--zip` relit un jeu déjà téléchargé). Référence d'un achat : la
médiane des prix des AUTRES lignes `P`, `S`, `F` du même émetteur dans le jeu.
Classes, règle candidate et critères K1 à K4 : `docs/phase0/prix-aberrants.md`
§2 et §3, poussés avant la lecture (`35f79d2`). « Avant » est `read_form345`,
le code servi ; « après » retire de la valeur les achats GARDÉS que la règle
écarte (les acheteurs et les achats ne bougent pas par construction : K3 le
vérifie quand même). Sortie 3, rien d'écrit, si le jeu ne se lit pas.

`--rule d46-1` (§5, poussé avant la lecture de `2025q4`, `12d35aa`) : la
référence ne prend que les lignes du MÊME titre du papier, et le plafond de
100 Md$ vaut pour toute ligne, avec ou sans référence. `--quarter` lit un jeu
nommé et le garde dans `mesures/` pour la relecture.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import statistics
import sys
import urllib.request
import zipfile
from decimal import Decimal

from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm
from scripts.measure_achats_groupes_doublons import download

OUT = "docs/phase0/prix-aberrants-mesure.json"
MARKET_CODES = {"P", "S", "F"}
FACTOR = Decimal(100)
CEILING = Decimal(100_000_000_000)
NAMED = {"QUCY": Decimal("51036413"), "REEMF": Decimal("542109440")}
REAL = dm.split_duplicate_transactions


def _rows(zf: zipfile.ZipFile, name: str):
    with zf.open(name) as handle:
        yield from csv.DictReader(
            io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
        )


def title(row: dict) -> str:
    return " ".join((row.get("SECURITY_TITLE") or "").split()).casefold()


def download_quarter(quarter: str) -> bytes:
    request = urllib.request.Request(
        rdm.FORM345_URL.format(quarter=quarter),
        headers={"User-Agent": os.environ["SEC_EDGAR_USER_AGENT"]},
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        return response.read()


def classify(
    price: Decimal, shares: Decimal, reference: Decimal | None, rule: str = "d46-0"
) -> str | None:
    if rule == "d46-1" and price * shares > CEILING:
        return "au_dela_du_plafond"
    if reference is None:
        return "sans_reference" if price * shares > CEILING else None
    if price <= FACTOR * reference:
        return None
    per_share = price / shares
    if reference / 2 <= per_share <= reference * 2:
        return "total_dans_le_prix"
    return "prix_lointain"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default=OUT)
    parser.add_argument("--zip", default=None)
    parser.add_argument("--quarter", default=None)
    parser.add_argument("--rule", choices=("d46-0", "d46-1"), default="d46-0")
    args = parser.parse_args()
    if args.json == OUT and args.rule == "d46-1":
        args.json = "docs/phase0/prix-aberrants-d46-1-%s.json"
    if args.zip:
        with open(args.zip, "rb") as handle:
            quarter, payload = os.path.basename(args.zip).split(".")[0], handle.read()
        quarter = quarter.removeprefix("form345-")
    elif args.quarter:
        if not os.environ.get("SEC_EDGAR_USER_AGENT"):
            sys.stdout.write("SEC_EDGAR_USER_AGENT absente, rien de mesure.\n")
            return 3
        try:
            quarter, payload = args.quarter, download_quarter(args.quarter)
        except Exception as e:  # noqa: BLE001
            sys.stdout.write(f"jeu illisible ({type(e).__name__}), rien d'ecrit.\n")
            return 3
        with open(f"mesures/form345-{quarter}.zip", "wb") as handle:
            handle.write(payload)
    else:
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

    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        submissions = {r["ACCESSION_NUMBER"]: r for r in _rows(zf, "SUBMISSION.tsv")}
        market: list[dict] = [
            r
            for r in _rows(zf, "NONDERIV_TRANS.tsv")
            if (r.get("TRANS_CODE") or "").strip() in MARKET_CODES
        ]
        notes: dict[str, list[str]] = {}
        for r in _rows(zf, "FOOTNOTES.tsv"):
            notes.setdefault(r["ACCESSION_NUMBER"], []).append(
                f"{(r.get('FOOTNOTE_ID') or '').strip()}: {(r.get('FOOTNOTE_TXT') or '').strip()}"
            )

    def issuer(r: dict) -> int | None:
        s = submissions.get(r.get("ACCESSION_NUMBER"))
        try:
            return int(str(s.get("ISSUERCIK")).strip()) if s else None
        except (TypeError, ValueError):
            return None

    by_issuer: dict[int, list[dict]] = {}
    for r in market:
        cik = issuer(r)
        price = dm._dec(r.get("TRANS_PRICEPERSHARE"))
        if cik is not None and price is not None and price > 0:
            by_issuer.setdefault(cik, []).append(r)

    flagged: dict[int, dict] = {}  # id(row) -> ligne relue
    references = 0
    for cik, rows in by_issuer.items():
        for r in rows:
            if (r.get("TRANS_CODE") or "").strip() != "P":
                continue
            price = dm._dec(r.get("TRANS_PRICEPERSHARE"))
            shares = dm._dec(r.get("TRANS_SHARES"))
            if shares is None or shares <= 0:
                continue
            peers = [
                o for o in rows if o is not r and (args.rule == "d46-0" or title(o) == title(r))
            ]
            others = [dm._dec(o.get("TRANS_PRICEPERSHARE")) for o in peers]
            reference = Decimal(str(statistics.median(others))) if others else None
            references += reference is not None
            kind = classify(price, shares, reference, args.rule)
            if kind is None:
                continue
            accession = r.get("ACCESSION_NUMBER")
            flagged[id(r)] = {
                "classe": kind,
                "symbol": dm.clean_issuer_symbol(submissions[accession].get("ISSUERTRADINGSYMBOL")),
                "issuer_cik": cik,
                "depot": accession,
                "date": r.get("TRANS_DATE"),
                "titre_du_papier": r.get("SECURITY_TITLE"),
                "titres": str(shares),
                "prix": str(price),
                "reference": None if reference is None else str(reference),
                "lignes_de_reference": len(others),
                "montant": str(price * shares),
                "prix_sur_titres": str(price / shares),
                "lignes_de_reference_relues": [
                    f"{o.get('ACCESSION_NUMBER')} {o.get('TRANS_CODE')} {o.get('TRANS_DATE')} "
                    f"{o.get('TRANS_SHARES')} @ {o.get('TRANS_PRICEPERSHARE')} | {o.get('SECURITY_TITLE')}"
                    for o in peers
                ],
                "notes_du_depot": notes.get(accession, []),
            }

    # read_form345 relit le jeu : les lignes y sont d'autres objets. Clé de
    # rapprochement : (dépôt, date, quantité, prix) tels qu'écrits.
    def key(r: dict) -> tuple:
        return tuple((r.get(c) or "").strip() for c in ("ACCESSION_NUMBER", "TRANS_DATE", "TRANS_SHARES", "TRANS_PRICEPERSHARE"))

    flagged_keys = {}
    for r in market:
        if id(r) in flagged:
            flagged_keys[key(r)] = flagged[id(r)]

    removed: dict[int, Decimal] = {}
    kept_flagged: set[tuple] = set()

    def recording(transactions: list[dict]) -> tuple[list[dict], int]:
        kept, excluded = REAL(transactions)
        for k in kept:
            line = flagged_keys.get(key(k["_row"]))
            if line is None:
                continue
            kept_flagged.add(key(k["_row"]))
            removed[line["issuer_cik"]] = removed.get(line["issuer_cik"], Decimal(0)) + k["shares"] * k["price"]
        return kept, excluded

    dm.split_duplicate_transactions = recording
    try:
        aggregates, window = rdm.read_form345(payload)
    finally:
        dm.split_duplicate_transactions = REAL

    rows_out = []
    for cik, b in aggregates.items():
        after = b["value"] - removed.get(cik, Decimal(0))
        rows_out.append(
            {
                "issuer_cik": cik,
                "symbol": b["symbol"],
                "acheteurs": dm.count_buyers(b),
                "achats": b["transactions"],
                "valeur_avant": str(b["value"]),
                "valeur_apres": str(after),
                "_after": after,
            }
        )
    by_symbol = {r["symbol"]: r for r in rows_out}
    k1 = {
        s: {
            "valeur_apres": by_symbol[s]["valeur_apres"] if s in by_symbol else None,
            "capitalisation": str(cap),
            "sous_la_capitalisation": s in by_symbol and by_symbol[s]["_after"] < cap,
        }
        for s, cap in NAMED.items()
    }
    changed = [r for r in rows_out if r["valeur_avant"] != r["valeur_apres"]]
    k3_broken = [r["symbol"] for r in changed if r["issuer_cik"] not in removed]
    top = sorted(rows_out, key=lambda r: r["_after"], reverse=True)[:15]
    for r in rows_out:
        r.pop("_after")
    lines = []
    for k, line in flagged_keys.items():
        # Écartée comme doublon (D43-2), la ligne ne comptait déjà pas.
        lines.append({**line, "comptait_dans_la_valeur": k in kept_flagged})
    result = {
        "jeu": quarter,
        "fenetre_depots": [str(window[0]), str(window[1])],
        "achats_avec_reference": references,
        "lignes_ecartees": len(lines),
        "par_classe": {
            c: sum(1 for x in lines if x["classe"] == c)
            for c in ("total_dans_le_prix", "prix_lointain", "sans_reference", "au_dela_du_plafond")
        },
        "regle": args.rule,
        # L4 (§5) : les émetteurs dont une ligne est écartée, par CIK et symbole.
        "emetteurs_ecartes": sorted({(x["issuer_cik"], x["symbol"] or "") for x in lines}),
        "K1": k1,
        "K1_tient": all(v["sous_la_capitalisation"] for v in k1.values()),
        "K2_lignes_a_relire": lines,
        "K3_valeurs_changees_sans_ligne_ecartee": k3_broken,
        "K3_tient": not k3_broken,
        "emetteurs_changes": changed,
        # Le cas manqué, relu tel quel : ses lignes de référence.
        "REEMF_lignes_au_prix_du_marche": [
            f"{o.get('ACCESSION_NUMBER')} {o.get('TRANS_CODE')} {o.get('TRANS_DATE')} "
            f"{o.get('TRANS_SHARES')} @ {o.get('TRANS_PRICEPERSHARE')} | {o.get('SECURITY_TITLE')}"
            for rows in by_issuer.values()
            for o in rows
            if (submissions[o["ACCESSION_NUMBER"]].get("ISSUERTRADINGSYMBOL") or "").upper() == "REEMF"
        ],
        "K4_quinze_premieres_apres": top,
    }
    if "%s" in args.json:
        args.json = args.json % quarter
    with open(args.json, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    sys.stdout.write(
        f"{quarter} ecartees {len(lines)} {result['par_classe']} emetteurs_changes "
        f"{len(changed)} K1 {result['K1_tient']} K3 {result['K3_tient']} (K2 a relire)\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
