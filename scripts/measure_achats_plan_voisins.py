"""D164 — l'achat sans note, voisin d'un achat de plan dans le même dépôt.

    python -m scripts.measure_achats_plan_voisins [--fetch]

LECTURE SEULE des jeux trimestriels SEC gardés dans `mesures/` ; `--fetch`
télécharge les manquants (`SEC_EDGAR_USER_AGENT` requise, jamais imprimée).
Règles et critères : `docs/phase0/achats-plan-voisins.md` §2 et §3, poussés avant
la lecture. Sortie 3, rien d'écrit, si plus de deux jeux manquent.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal

from app.services import discovery_metrics as dm
from app.services.edgar_smart_money import names_purchase_plan
from scripts import refresh_discovery_metrics as rdm
from scripts.measure_achats_plan import note_ids
from scripts.measure_papier_ordinaire import _rows

JUDGED = [f"{y}q{q}" for y in range(2016, 2026) for q in (1, 2, 3, 4)] + ["2026q1"]
CONTROL = ["2026q2", "2026q3"]
OUT = "docs/phase0/achats-plan-voisins.json"
READING = "docs/phase0/achats-plan-voisins-lecture.json"
PRICE_GAP = Decimal("0.01")
MIN_LINES, MIN_ISSUERS, MIN_RIGHT, MAX_SILENT = 30, 10, 0.95, 0.5


def path(quarter: str) -> str:
    return f"mesures/form345-{quarter}.zip"


def readable(quarter: str) -> bool:
    return os.path.exists(path(quarter)) and zipfile.is_zipfile(path(quarter))


async def fetch(quarters: list[str]) -> None:
    for quarter in quarters:
        try:
            response = await rdm.fetch_form345(quarter)
        except Exception as e:  # noqa: BLE001
            sys.stdout.write(f"{quarter} illisible ({type(e).__name__})\n")
            continue
        if response is None:
            sys.stdout.write(f"{quarter} non publie\n")
            continue
        with open(path(quarter), "wb") as handle:
            handle.write(response.content)
        sys.stdout.write(f"{quarter} {len(response.content)} octets\n")
        sys.stdout.flush()


def holding(row: dict) -> tuple[str, str]:
    return (
        (row.get("DIRECT_INDIRECT_OWNERSHIP") or "").strip(),
        " ".join((row.get("NATURE_OF_OWNERSHIP") or "").split()).casefold(),
    )


def same_lot(a: dict, b: dict) -> bool:
    return a.get("TRANS_DATE") == b.get("TRANS_DATE") and dm._security_title(
        a
    ) == dm._security_title(b)


def close_price(a: dict, b: dict) -> bool:
    x, y = dm._dec(a.get("TRANS_PRICEPERSHARE")), dm._dec(b.get("TRANS_PRICEPERSHARE"))
    return bool(x and y) and abs(x / y - 1) <= PRICE_GAP


def read_quarter(quarter: str) -> tuple[list[dict], dict[int, set[str]]]:
    """Les voisines du jeu, et par émetteur les dépôts qui notent deux lignes du même lot."""
    with zipfile.ZipFile(path(quarter)) as zf:
        filings: dict[str, list[dict]] = defaultdict(list)
        for r in _rows(zf, "NONDERIV_TRANS.tsv"):
            if (r.get("TRANS_CODE") or "").strip() == dm.INSIDER_BUY_CODE:
                filings[r["ACCESSION_NUMBER"]].append(r)
        notes: dict[str, dict[str, str]] = defaultdict(dict)
        for r in _rows(zf, "FOOTNOTES.tsv"):
            if r["ACCESSION_NUMBER"] in filings:
                notes[r["ACCESSION_NUMBER"]][(r.get("FOOTNOTE_ID") or "").strip()] = (
                    r.get("FOOTNOTE_TXT") or ""
                )
        mixed = {}
        for accession, lines in filings.items():
            planned = [
                r for r in lines
                if any(names_purchase_plan(notes[accession].get(i, "")) for i in note_ids(r))
            ]
            if planned:
                mixed[accession] = planned
        submissions = {
            r["ACCESSION_NUMBER"]: r
            for r in _rows(zf, "SUBMISSION.tsv") if r["ACCESSION_NUMBER"] in mixed
        }
        owners: dict[str, set[str]] = defaultdict(set)
        for r in _rows(zf, "REPORTINGOWNER.tsv"):
            if r["ACCESSION_NUMBER"] in mixed:
                owners[r["ACCESSION_NUMBER"]].add((r.get("RPTOWNERCIK") or "").strip())

    neighbours: list[dict] = []
    several: dict[int, set[str]] = defaultdict(set)
    for accession, planned in mixed.items():
        submission = submissions.get(accession)
        if submission is None:
            continue
        cik = int(submission["ISSUERCIK"])
        if any(same_lot(a, b) for i, a in enumerate(planned) for b in planned[:i]):
            several[cik].add(accession)
        for r in filings[accession]:
            shares = dm._dec(r.get("TRANS_SHARES"))
            if r in planned or note_ids(r) or not shares:
                continue
            beside = [p for p in planned if same_lot(r, p)]
            if not beside:
                continue
            neighbours.append(
                {
                    "jeu": quarter,
                    "depot": accession,
                    "cik": cik,
                    "symbole": submission.get("ISSUERTRADINGSYMBOL"),
                    "declarants": sorted(owners[accession]),
                    "jour": r.get("TRANS_DATE"),
                    "quantite": str(shares),
                    "prix": r.get("TRANS_PRICEPERSHARE"),
                    "detention": " ".join(holding(r)).strip(),
                    "plan": [
                        [p.get("TRANS_SHARES"), p.get("TRANS_PRICEPERSHARE"), " ".join(holding(p)).strip()]
                        for p in beside
                    ],
                    "B": any(holding(r) == holding(p) and close_price(r, p) for p in beside),
                    "textes": list(notes[accession].values())
                    + [t for t in [submission.get("REMARKS")] if t],
                }
            )
    return neighbours, several


def judge(line: dict, several: dict[int, set[str]], reading: dict[str, dict]) -> str:
    shares = Decimal(line["quantite"])
    said = reading.get(line["depot"], {}).get("dit")
    if shares % 100 == 0 or said == "decide":
        return "contredite"
    if shares % 1 != 0 or said == "plan" or several.get(line["cik"], set()) - {line["depot"]}:
        return "confirmee"
    return "muette"


def verdict(lines: list[dict]) -> dict:
    counts = Counter(line["jugement"] for line in lines)
    judged = [line for line in lines if line["jugement"] != "muette"]
    issuers = {line["cik"] for line in judged}
    wrong = {line["cik"] for line in judged if line["jugement"] == "contredite"}
    right = counts["confirmee"] / len(judged) if judged else None
    right_issuers = 1 - len(wrong) / len(issuers) if issuers else None
    silent = counts["muette"] / len(lines) if lines else None
    return {
        "voisines": len(lines),
        "emetteurs": len({line["cik"] for line in lines}),
        **{k: counts[k] for k in ("confirmee", "contredite", "muette")},
        "emetteurs_juges": len(issuers),
        "emetteurs_contredits": len(wrong),
        "justes_par_ligne": right and round(right, 4),
        "justes_par_emetteur": right_issuers and round(right_issuers, 4),
        "muettes": silent and round(silent, 4),
        "K1": len(judged) >= MIN_LINES and len(issuers) >= MIN_ISSUERS,
        "K2": bool(judged) and right >= MIN_RIGHT and right_issuers >= MIN_RIGHT,
        "K3": bool(lines) and silent <= MAX_SILENT,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        if not os.environ.get("SEC_EDGAR_USER_AGENT"):
            sys.stdout.write("SEC_EDGAR_USER_AGENT absente, rien de mesure.\n")
            return 3
        asyncio.run(fetch([q for q in JUDGED + CONTROL if not readable(q)]))
    missing = [q for q in JUDGED if not readable(q)]
    if len(missing) > 2 or any(not readable(q) for q in CONTROL):
        sys.stdout.write(f"{len(missing)} jeux manquants, rien d'ecrit.\n")
        return 3

    reading: dict[str, dict] = {}
    if os.path.exists(READING):
        with open(READING, encoding="utf-8") as handle:
            reading = json.load(handle)

    neighbours: list[dict] = []
    several: dict[int, set[str]] = defaultdict(set)
    for quarter in JUDGED + CONTROL:
        if quarter in missing:
            continue
        found, noted = read_quarter(quarter)
        neighbours += found
        for cik, accessions in noted.items():
            several[cik] |= accessions

    seen: set[tuple] = set()
    judged: list[dict] = []
    control: list[dict] = []
    for line in neighbours:
        line["jugement"] = judge(line, several, reading)
        if line["jeu"] in CONTROL:
            control.append(line)
            continue
        key = (line["cik"], *line["declarants"], line["jour"], line["quantite"], line["prix"])
        # Deux lignes égales d'un même dépôt sont deux achats ; d'un autre, un dépôt refait.
        if (key, line["depot"]) not in seen and any(k == key for k, _ in seen):
            continue
        seen.add((key, line["depot"]))
        judged.append(line)

    symptom = {
        rule: Counter(
            f"{line['jeu']} {line['symbole']}" for line in control if rule == "A" or line["B"]
        )
        for rule in ("A", "B")
    }
    result = {
        "jeux_manquants": missing,
        "textes_non_relus": sorted(
            {line["depot"] for line in judged if line["depot"] not in reading}
        ),
        "regles": {
            "A": {**verdict(judged), "K4": symptom["A"] == {"2026q3 SPG": 17}},
            "B": {
                **verdict([line for line in judged if line["B"]]),
                "K4": symptom["B"] == {"2026q3 SPG": 17},
            },
        },
        "controle": symptom,
        "voisines": judged,
    }
    for rule in result["regles"].values():
        rule["acceptee"] = all(rule[k] for k in ("K1", "K2", "K3", "K4"))
    with open(OUT, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    sys.stdout.write(json.dumps({"manquants": missing, **result["regles"]}, indent=1) + "\n")
    sys.stdout.write(f"depots non relus : {len(result['textes_non_relus'])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
