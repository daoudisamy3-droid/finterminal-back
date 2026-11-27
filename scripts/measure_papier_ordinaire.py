"""D47 — un achat d'un autre papier que l'action (préférence, obligation, bon).

    python -m scripts.measure_papier_ordinaire [--quarter 2025q2] [--zip <f>]

LECTURE SEULE du jeu trimestriel SEC (`SEC_EDGAR_USER_AGENT` requise, jamais
imprimée ; `--zip` relit un jeu déjà téléchargé, `--quarter` le garde dans
`mesures/`). Règle candidate et critères P1 à P5 :
`docs/phase0/papier-ordinaire.md` §2 et §3, poussés avant la lecture
(`2a97207`). « Avant » est `read_form345`, le code servi ; « après » le rejoue
sans les lignes `P` dont le libellé porte un mot de la liste. Sortie 3, rien
d'écrit, si le jeu ne se lit pas.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import zipfile
from decimal import Decimal

from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm
from scripts.measure_prix_aberrants import download_quarter

OUT = "docs/phase0/papier-ordinaire-%s.json"
OTHER_PAPER_WORDS = frozenset(
    {
        "preferred", "preference", "pref", "note", "notes", "debenture",
        "debentures", "bond", "bonds", "warrant", "warrants",
    }
)
ORDINARY_WORDS = ("common", "ordinary")
# D47-1 (§5, poussé avant la lecture de `2025q1`, `526d883`).
DEPOSITARY_WORDS = frozenset({"depositary", "depository"})
NOT_PREFERRED_DEPOSITARY_WORDS = frozenset({"american", "common", "ordinary"})


def words(title: str | None) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (title or "").casefold()))


def other_paper_clause(
    title: str | None, filing_notes: str = "", rule: str = "d47-0", issuer_name: str = ""
) -> str | None:
    """La clause qui écarte la ligne (`a`, `b`, `c`), ou `None` si elle reste l'action."""
    w = words(title)
    # D47-2 (n) (§8, poussé avant la lecture de `2024q4`, `800c989`) : `ISD`
    # déclare ses parts sous son nom, « PGIM High Yield Bond Fund, Inc. ».
    if rule == "d47-2" and w and w <= words(issuer_name):
        return None
    if w & OTHER_PAPER_WORDS:
        return "a"
    if rule not in ("d47-1", "d47-2") or not w & DEPOSITARY_WORDS:
        return None
    if not w & NOT_PREFERRED_DEPOSITARY_WORDS:
        return "b"
    if "preferred" in words(filing_notes):
        return "c"
    return None


def is_other_paper(
    title: str | None, filing_notes: str = "", rule: str = "d47-0", issuer_name: str = ""
) -> bool:
    return other_paper_clause(title, filing_notes, rule, issuer_name) is not None


def filing_notes(zf: zipfile.ZipFile) -> dict[str, str]:
    """Toutes les notes d'un dépôt, jointes, par numéro d'accession."""
    out: dict[str, list[str]] = {}
    for r in _rows(zf, "FOOTNOTES.tsv"):
        out.setdefault(r["ACCESSION_NUMBER"], []).append(r.get("FOOTNOTE_TXT") or "")
    return {k: " ".join(v) for k, v in out.items()}


def _rows(zf: zipfile.ZipFile, name: str):
    with zf.open(name) as handle:
        yield from csv.DictReader(
            io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
        )


def without_other_paper(payload: bytes, rule: str = "d47-0") -> bytes:
    """Le même jeu, sans les lignes `P` d'un autre papier (le seul fichier
    réécrit est `NONDERIV_TRANS.tsv`)."""
    source = zipfile.ZipFile(io.BytesIO(payload))
    notes = filing_notes(source)
    names = {r["ACCESSION_NUMBER"]: r.get("ISSUERNAME") or "" for r in _rows(source, "SUBMISSION.tsv")}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            if name != "NONDERIV_TRANS.tsv":
                target.writestr(name, source.read(name))
                continue
            text = io.TextIOWrapper(source.open(name), "utf-8", errors="replace")
            reader = csv.DictReader(text, delimiter="\t")
            buffer = io.StringIO()
            writer = csv.DictWriter(
                buffer, fieldnames=reader.fieldnames, delimiter="\t", lineterminator="\n"
            )
            writer.writeheader()
            for row in reader:
                if (row.get("TRANS_CODE") or "").strip() == "P" and is_other_paper(
                    row.get("SECURITY_TITLE"), notes.get(row.get("ACCESSION_NUMBER"), ""), rule,
                    names.get(row.get("ACCESSION_NUMBER"), ""),
                ):
                    continue
                writer.writerow(row)
            target.writestr(name, buffer.getvalue().encode("utf-8"))
    return out.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", default=None)
    parser.add_argument("--quarter", default=None)
    parser.add_argument("--rule", default="d47-0", choices=("d47-0", "d47-1", "d47-2"))
    args = parser.parse_args()
    rule = args.rule
    if args.zip:
        with open(args.zip, "rb") as handle:
            payload = handle.read()
        quarter = os.path.basename(args.zip).split(".")[0].removeprefix("form345-")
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
        sys.stdout.write("--zip ou --quarter requis.\n")
        return 2

    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        submissions = {r["ACCESSION_NUMBER"]: r for r in _rows(zf, "SUBMISSION.tsv")}
        buys = [
            r for r in _rows(zf, "NONDERIV_TRANS.tsv")
            if (r.get("TRANS_CODE") or "").strip() == "P"
        ]
        notes: dict[str, list[str]] = {}
        for r in _rows(zf, "FOOTNOTES.tsv"):
            notes.setdefault(r["ACCESSION_NUMBER"], []).append(
                f"{(r.get('FOOTNOTE_ID') or '').strip()}: {(r.get('FOOTNOTE_TXT') or '').strip()}"
            )
        joined = filing_notes(zf)

    def clause(r: dict) -> str | None:
        return other_paper_clause(
            r.get("SECURITY_TITLE"), joined.get(r.get("ACCESSION_NUMBER"), ""), rule,
            (submissions.get(r.get("ACCESSION_NUMBER")) or {}).get("ISSUERNAME") or "",
        )

    def clause_d47_1(r: dict) -> str | None:
        return other_paper_clause(
            r.get("SECURITY_TITLE"), joined.get(r.get("ACCESSION_NUMBER"), ""), "d47-1"
        )

    def symbol(r: dict) -> str | None:
        s = submissions.get(r.get("ACCESSION_NUMBER")) or {}
        return dm.clean_issuer_symbol(s.get("ISSUERTRADINGSYMBOL"))

    def amount(r: dict) -> Decimal:
        shares = dm._dec(r.get("TRANS_SHARES"))
        price = dm._dec(r.get("TRANS_PRICEPERSHARE"))
        if shares is None or price is None or shares <= 0 or price <= 0:
            return Decimal(0)
        return shares * price

    # P1 : chaque libellé distinct écarté, avec ses lignes et les notes d'un dépôt.
    excluded: dict[str, dict] = {}
    # P2 : chaque libellé distinct gardé sans « common » ni « ordinary ».
    to_read: dict[str, dict] = {}
    for r in buys:
        raw = " ".join((r.get("SECURITY_TITLE") or "").split())
        c = clause(r)
        if c is not None:
            bucket = excluded.setdefault(raw, {"lignes": 0, "montant": Decimal(0), "emetteurs": set(), "exemple": None, "clauses": set()})
            bucket["clauses"].add(c)
        elif not any(w in words(raw) for w in ORDINARY_WORDS):
            bucket = to_read.setdefault(raw, {"lignes": 0, "montant": Decimal(0), "emetteurs": set(), "exemple": None})
        else:
            continue
        bucket["lignes"] += 1
        bucket["montant"] += amount(r)
        bucket["emetteurs"].add(symbol(r) or str((submissions.get(r.get("ACCESSION_NUMBER")) or {}).get("ISSUERCIK")))
        if bucket["exemple"] is None:
            bucket["exemple"] = {
                "depot": r.get("ACCESSION_NUMBER"),
                "titres": r.get("TRANS_SHARES"),
                "prix": r.get("TRANS_PRICEPERSHARE"),
                "notes_du_depot": notes.get(r.get("ACCESSION_NUMBER"), [])[:6],
            }

    # D47-2 : chaque ligne que (n) rend à l'action alors que D47-1 l'écartait.
    restored = [
        {
            "symbole": symbol(r),
            "emetteur": (submissions.get(r.get("ACCESSION_NUMBER")) or {}).get("ISSUERNAME"),
            "libelle": " ".join((r.get("SECURITY_TITLE") or "").split()),
            "clause_d47_1": clause_d47_1(r),
            "depot": r.get("ACCESSION_NUMBER"),
            "titres": r.get("TRANS_SHARES"),
            "prix": r.get("TRANS_PRICEPERSHARE"),
        }
        for r in buys
        if rule == "d47-2" and clause(r) is None and clause_d47_1(r) is not None
    ]

    # « Avant » est le code servi SANS la règle (D47-2 l'a mise dans `app/`).
    before, window = rdm.read_form345(payload, exclude_other_paper=False)
    after, _ = rdm.read_form345(without_other_paper(payload, rule), exclude_other_paper=False)

    def view(b: dict | None) -> dict | None:
        if b is None:
            return None
        return {"valeur": str(b["value"]), "acheteurs": dm.count_buyers(b), "achats": b["transactions"]}

    touched_ciks: set[int] = set()
    for r in buys:
        if clause(r) is not None:
            try:
                touched_ciks.add(int(str(submissions[r["ACCESSION_NUMBER"]].get("ISSUERCIK")).strip()))
            except (KeyError, TypeError, ValueError):
                pass
    changed = []
    for cik in sorted(set(before) | set(after)):
        a, b = view(before.get(cik)), view(after.get(cik))
        if a != b:
            changed.append({
                "issuer_cik": cik,
                "symbol": (before.get(cik) or after.get(cik))["symbol"],
                "avant": a,
                "apres": b,
                "ligne_ecartee": cik in touched_ciks,
            })
    total_before = sum((b["value"] for b in before.values()), Decimal(0))
    total_after = sum((b["value"] for b in after.values()), Decimal(0))

    def dump(d: dict) -> list[dict]:
        return [
            {"libelle": k, "lignes": v["lignes"], "montant": str(v["montant"]),
             "emetteurs": sorted(v["emetteurs"])[:10], "exemple": v["exemple"],
             **({"clauses": sorted(v["clauses"])} if "clauses" in v else {})}
            for k, v in sorted(d.items(), key=lambda kv: -kv[1]["montant"])
        ]

    result = {
        "jeu": quarter,
        "regle": rule,
        "fenetre_depots": [str(window[0]), str(window[1])],
        "achats_P": len(buys),
        "lignes_ecartees": sum(v["lignes"] for v in excluded.values()),
        "montant_ecarte": str(sum((v["montant"] for v in excluded.values()), Decimal(0))),
        "valeur_totale_avant": str(total_before),
        "valeur_totale_apres": str(total_after),
        "emetteurs_avant": len(before),
        "emetteurs_apres": len(after),
        "emetteurs_disparus": [c for c in changed if c["apres"] is None],
        "P1_libelles_ecartes": dump(excluded),
        "P2_libelles_gardes_a_relire": dump(to_read),
        "rendues_a_l_action_par_n": restored,
        "P3_changes_sans_ligne_ecartee": [c for c in changed if not c["ligne_ecartee"]],
        "P3_tient": all(c["ligne_ecartee"] for c in changed),
        "emetteurs_changes": changed,
    }
    name = quarter if rule == "d47-0" else f"{quarter}-{rule}"
    with open(OUT % name, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    sys.stdout.write(
        f"{quarter} achats {len(buys)} ecartees {result['lignes_ecartees']} "
        f"libelles_ecartes {len(excluded)} a_relire {len(to_read)} "
        f"changes {len(changed)} P3 {result['P3_tient']} rendues_n {len(restored)}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
