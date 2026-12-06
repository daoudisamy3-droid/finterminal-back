"""D117 — un achat fait par un plan (salariés, dividendes réinvestis) en code `P`.

    python -m scripts.measure_achats_plan [--quarter 2026q3] [--zip <f>] [--rule d117-1]

LECTURE SEULE du jeu trimestriel SEC (`SEC_EDGAR_USER_AGENT` requise, jamais
imprimée ; `--quarter` garde le jeu dans `mesures/`, `--zip` le relit). Règles et
critères : `docs/phase0/achats-plan.md` §2 et §3, puis §5 et §6, poussés avant
chaque lecture. Sortie 3, rien d'écrit, si le jeu ne se lit pas.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import os
import re
import sys
import zipfile
from collections import defaultdict

from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm
from scripts.measure_papier_ordinaire import _rows

OUT = "docs/phase0/achats-plan-%s.json"
TSM_CIK = 1046179
TRANSACTION_NOTE_COLUMNS = (
    "SECURITY_TITLE_FN", "TRANS_DATE_FN", "DEEMED_EXECUTION_DATE_FN",
    "EQUITY_SWAP_TRANS_CD_FN", "TRANS_TIMELINESS_FN", "TRANS_SHARES_FN",
    "TRANS_PRICEPERSHARE_FN", "TRANS_ACQUIRED_DISP_CD_FN",
)
GAP = r"(?: \w+){0,5} "
PLAN = re.compile(
    r"\bespp\b|\bdrip\b"
    rf"|\bemployees?{GAP}(?:plan|program|programme|scheme)s?\b"
    rf"|\b(?:dividend|distribution)s?{GAP}reinvest\w*"
    rf"|\breinvest\w*{GAP}(?:dividend|distribution)s?\b"
)
# D117-1 (§5, poussé avant la lecture de `2026q2`).
EMPLOYEE_PLAN = re.compile(
    rf"\bespp\b|(?<!\bnon )\bemployees?{GAP}(?:plan|program|programme|scheme)s?\b"
)
REINVESTED = re.compile(
    r"(?:^(?:\w+ ){0,3}|\b(?:through|to|under|via|from|by|of|with|as) (?:\w+ ){0,6})"
    rf"(?:drip\b|(?:dividend|distribution)s?{GAP}reinvest"
    rf"|reinvest\w*{GAP}(?:dividend|distribution)s?\b)"
)
DECIDED = re.compile(r"\b(?:optional|voluntary|ocp|(?:stock|share) purchase)\b")
PARTIAL = re.compile(r"^(?:\w+ ){0,5}includ")
TO_READ = re.compile(r"\b(?:plans?|programs?|programmes?|schemes?|reinvest\w*|payroll|espp|drip)\b")


def normalized(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.casefold()).split())


def names_plan(text: str, rule: str) -> bool:
    words = normalized(text)
    if rule == "d117-0":
        return bool(PLAN.search(words))
    if PARTIAL.search(words):
        return False
    return bool(
        EMPLOYEE_PLAN.search(words)
        or (REINVESTED.search(words) and not DECIDED.search(words))
    )


def note_ids(row: dict, columns=TRANSACTION_NOTE_COLUMNS) -> list[str]:
    return sorted(
        {i.strip() for c in columns for i in str(row.get(c) or "").split(",") if i.strip()}
    )


def without_lines(payload: bytes, dropped: set[tuple[str, str]]) -> bytes:
    """Le même jeu sans les lignes `(dépôt, NONDERIV_TRANS_SK)` données."""
    source = zipfile.ZipFile(io.BytesIO(payload))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            if name != "NONDERIV_TRANS.tsv":
                target.writestr(name, source.read(name))
                continue
            reader = csv.DictReader(
                io.TextIOWrapper(source.open(name), "utf-8", errors="replace"), delimiter="\t"
            )
            buffer = io.StringIO()
            writer = csv.DictWriter(
                buffer, fieldnames=reader.fieldnames, delimiter="\t", lineterminator="\n"
            )
            writer.writeheader()
            for row in reader:
                if (row["ACCESSION_NUMBER"], row["NONDERIV_TRANS_SK"]) not in dropped:
                    writer.writerow(row)
            target.writestr(name, buffer.getvalue().encode("utf-8"))
    return out.getvalue()


def without_rule(payload: bytes):
    """`read_form345` sans la règle que D117 a mise dans `app/` : le calcul d'avant."""
    served = dm.split_plan_purchases
    dm.split_plan_purchases = lambda transactions: (transactions, 0)
    try:
        return rdm.read_form345(payload)
    finally:
        dm.split_plan_purchases = served


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip")
    parser.add_argument("--quarter")
    parser.add_argument("--rule", default="d117-1", choices=("d117-0", "d117-1"))
    args = parser.parse_args()
    if args.zip:
        with open(args.zip, "rb") as handle:
            payload = handle.read()
        quarter = os.path.basename(args.zip).split(".")[0].removeprefix("form345-")
    elif args.quarter:
        if not os.environ.get("SEC_EDGAR_USER_AGENT"):
            sys.stdout.write("SEC_EDGAR_USER_AGENT absente, rien de mesure.\n")
            return 3
        try:
            quarter, response = args.quarter, asyncio.run(rdm.fetch_form345(args.quarter))
        except Exception as e:  # noqa: BLE001
            sys.stdout.write(f"jeu illisible ({type(e).__name__}), rien d'ecrit.\n")
            return 3
        if response is None:
            sys.stdout.write("jeu non publie, rien d'ecrit.\n")
            return 3
        payload = response.content
        with open(f"mesures/form345-{quarter}.zip", "wb") as handle:
            handle.write(payload)
    else:
        sys.stdout.write("--zip ou --quarter requis.\n")
        return 2

    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        submissions = {r["ACCESSION_NUMBER"]: r for r in _rows(zf, "SUBMISSION.tsv")}
        buys = [
            r for r in _rows(zf, "NONDERIV_TRANS.tsv")
            if (r.get("TRANS_CODE") or "").strip() == dm.INSIDER_BUY_CODE
        ]
        wanted = {r["ACCESSION_NUMBER"] for r in buys}
        notes: dict[str, dict[str, str]] = defaultdict(dict)
        for r in _rows(zf, "FOOTNOTES.tsv"):
            if r["ACCESSION_NUMBER"] in wanted:
                notes[r["ACCESSION_NUMBER"]][(r.get("FOOTNOTE_ID") or "").strip()] = (
                    r.get("FOOTNOTE_TXT") or ""
                )

    def issuer(r: dict) -> int:
        return int(submissions[r["ACCESSION_NUMBER"]]["ISSUERCIK"])

    def symbol(r: dict) -> str:
        s = submissions[r["ACCESSION_NUMBER"]]
        return dm.clean_issuer_symbol(s.get("ISSUERTRADINGSYMBOL")) or s["ISSUERCIK"]

    excluded: dict[str, dict] = {}
    to_read: dict[str, dict] = {}
    dropped: set[tuple[str, str]] = set()
    touched: set[int] = set()
    tsm: dict[str, int] = defaultdict(int)
    groups: dict[tuple, list[dict]] = defaultdict(list)

    def add(store: dict, origin: str, text: str, r: dict) -> None:
        key = origin + " | " + re.sub(r"\d+", "#", normalized(text))
        b = store.setdefault(
            key, {"lignes": 0, "emetteurs": set(), "texte": text, "depot": r["ACCESSION_NUMBER"]}
        )
        b["lignes"] += 1
        b["emetteurs"].add(symbol(r))

    for r in buys:
        filing = notes[r["ACCESSION_NUMBER"]]
        called = note_ids(r)
        own = [filing.get(i, "") for i in called]
        hits = [t for t in own if names_plan(t, args.rule)]
        remarks = submissions[r["ACCESSION_NUMBER"]].get("REMARKS") or ""
        if issuer(r) == TSM_CIK:
            for origin, text in (
                [("transaction", t) for t in own]
                + [("autre note", t) for i, t in filing.items() if i not in called]
                + [("remarques", remarks)]
            ):
                tsm[f"{origin} | {text}"] += 1
        groups[(issuer(r), r.get("TRANS_DATE"), r.get("TRANS_PRICEPERSHARE"))].append(r)
        if hits:
            dropped.add((r["ACCESSION_NUMBER"], r["NONDERIV_TRANS_SK"]))
            touched.add(issuer(r))
            for t in hits:
                add(excluded, "transaction", t, r)
            continue
        for origin, text in (
            [("transaction", t) for t in own]
            + [("autre note", t) for i, t in filing.items() if i not in called]
            + [("remarques", remarks)]
        ):
            if TO_READ.search(normalized(text)):
                add(to_read, origin, text, r)

    before, window = without_rule(payload)
    after, _ = without_rule(without_lines(payload, dropped))

    def view(b: dict | None) -> dict | None:
        if b is None:
            return None
        return {
            "acheteurs": dm.count_buyers(b),
            "achats": b["transactions"],
            "valeur": str(b["value"]),
            "doublons": b["duplicates_excluded"],
        }

    changed = [
        {
            "cik": cik,
            "symbole": before[cik]["symbol"],
            "avant": view(before[cik]),
            "apres": view(after.get(cik)),
        }
        for cik in sorted(before)
        if view(before[cik]) != view(after.get(cik))
    ]

    def buyers(v: dict | None) -> int:
        return v["acheteurs"] if v else 0

    big = [g for g in groups.values() if len({r["ACCESSION_NUMBER"] for r in g}) >= 3]
    silent = [g for g in big if not any(note_ids(r) for r in g)]
    flagged = [
        g for g in big
        if any((r["ACCESSION_NUMBER"], r["NONDERIV_TRANS_SK"]) in dropped for r in g)
    ]

    def dump(store: dict) -> list[dict]:
        return [
            {"cle": k.split(" | ")[0], **v, "emetteurs": sorted(v["emetteurs"])[:12]}
            for k, v in sorted(store.items(), key=lambda kv: -kv[1]["lignes"])
        ]

    result = {
        "jeu": quarter,
        "regle": args.rule,
        "fenetre_depots": [str(window[0]), str(window[1])],
        "achats_P": len(buys),
        "lignes_ecartees": len(dropped),
        "emetteurs_touches": len(touched),
        "au_moins_2_acheteurs_avant": sum(dm.count_buyers(b) >= 2 for b in before.values()),
        "au_moins_2_acheteurs_apres": sum(dm.count_buyers(b) >= 2 for b in after.values()),
        "passent_sous_deux": [
            c for c in changed if buyers(c["avant"]) >= 2 and buyers(c["apres"]) < 2
        ],
        "P3_changes_sans_ligne_ecartee": [c for c in changed if c["cik"] not in touched],
        "groupes_meme_jour_meme_prix": {
            "au_moins_3_depots": len(big),
            "dont_plan_declare": len(flagged),
            "dont_sans_aucune_note": len(silent),
            "sans_note_les_plus_gros": sorted(
                (
                    [symbol(g[0]), g[0].get("TRANS_DATE"), g[0].get("TRANS_PRICEPERSHARE"),
                     len({r["ACCESSION_NUMBER"] for r in g})]
                    for g in silent
                ),
                key=lambda x: -x[3],
            )[:15],
        },
        "TSM": {
            "avant": view(before.get(TSM_CIK)),
            "apres": view(after.get(TSM_CIK)),
            "textes": dict(sorted(tsm.items(), key=lambda kv: -kv[1])),
        },
        "P1_notes_qui_ecartent": dump(excluded),
        "P2_textes_gardes_a_relire": dump(to_read),
        "emetteurs_changes": changed,
    }
    with open(OUT % f"{quarter}-{args.rule}", "w", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    sys.stdout.write(
        f"{quarter} achats {len(buys)} ecartees {len(dropped)} notes {len(excluded)} "
        f"a_relire {len(to_read)} changes {len(changed)} "
        f"sous_deux {len(result['passent_sous_deux'])} "
        f"P3 {not result['P3_changes_sans_ligne_ecartee']}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
