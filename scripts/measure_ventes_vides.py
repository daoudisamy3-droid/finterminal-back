"""D42-0 — les ventes d'initiés de 0 action : d'où vient le zéro, et où.

    python -m scripts.measure_ventes_vides [--json <f>]

Critères écrits avant la mesure : `docs/phase0/ventes-vides.md` §2.

LECTURE SEULE de SEC EDGAR (`EDGAR_IDENTITY` requise). Chaque Form 4 de la
fenêtre est lu comme le sert la route (même cap, même extraction), puis son XML
est relu à part pour les seules lignes sorties à 0 titre : le XML dit si le
zéro est déclaré, absent, ou perdu en route.

La fenêtre GLISSE : rejouée un autre jour, la sonde rend d'autres comptes.
Sortie 3, rien d'écrit, si un titre reste illisible.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta

from app.services import discovery_metrics as dm
from app.services.edgar import EDGARService, _filing_date
from app.services.edgar_smart_money import extract_market_transactions
from scripts import refresh_discovery_metrics as rdm

# Portefeuille et watchlist du 2026-11-27 (MCP), puis le premier pair
# (`ticker_peers`) de chacun. Les cotations étrangères restent dans la liste :
# elles sortent « sans Form 4 », ce qui est la mesure.
PANEL = [
    "RIO", "AIXA", "EOG", "TMDX", "TTAN",
    "NAVN", "RS", "MPWR", "KEX", "ARDX",
    "BGL", "OXY", "AXGN", "ACIW", "RGLD", "ADI", "MATX", "COLL",
]
WINDOW_DAYS = 180
OUT = "docs/phase0/ventes-vides-mesure.json"


def xml_trades(content: str) -> list[dict]:
    """Les transactions non dérivées P/S du XML, telles que déposées."""
    root = ET.fromstring(content)
    out = []
    for tx in root.iter("nonDerivativeTransaction"):
        code = (tx.findtext("transactionCoding/transactionCode") or "").strip()
        if code not in ("P", "S"):
            continue
        out.append(
            {
                "code": code,
                "date": (tx.findtext("transactionDate/value") or "").strip() or None,
                "shares": tx.findtext("transactionAmounts/transactionShares/value"),
                "price": tx.findtext("transactionAmounts/transactionPricePerShare/value"),
                "footnotes": sorted(
                    {n.get("id") for n in tx.iter("footnoteId") if n.get("id")}
                ),
                "notes": {
                    n.get("id"): " ".join("".join(n.itertext()).split())[:600]
                    for n in root.iter("footnote")
                    if n.get("id") in {m.get("id") for m in tx.iter("footnoteId")}
                },
            }
        )
    return out


def cause(raw: str | None) -> str:
    if raw is None or not raw.strip():
        return "absent"
    try:
        return "zero_declare" if float(raw) == 0 else "perdu"
    except ValueError:
        return "perdu"


def measure(symbol: str) -> dict:
    from edgar import Company

    cutoff = (date.today() - timedelta(days=WINDOW_DAYS)).isoformat()
    try:
        company = Company(symbol)
        found = company.get_filings(form="4", filing_date=f"{cutoff}:")
    except Exception as e:  # noqa: BLE001
        if "CompanyNotFound" in type(e).__name__:
            return {"symbol": symbol, "status": "societe_inconnue"}
        raise
    filings = sorted(
        list(found or []), key=lambda f: (_filing_date(f) or date.min), reverse=True
    )[: EDGARService._SMART_MONEY_MAX_FILINGS]

    rows: list[dict] = []
    zeros: list[dict] = []
    failed = []
    for filing in filings:
        try:
            form4 = filing.obj()
            insider = getattr(form4, "insider_name", None) or None
            served = extract_market_transactions(form4, insider)
            rows.extend(served)
            if not any(r["shares"] == 0 for r in served):
                continue
            declared = xml_trades(filing.xml())
        except Exception as e:  # noqa: BLE001
            failed.append({"accession": filing.accession_no, "error": type(e).__name__})
            continue
        for i, row in enumerate(served):
            if row["shares"] != 0:
                continue
            # Appariement par rang : les deux listes sont les P/S non dérivées du
            # même document, dans l'ordre. Des longueurs différentes se disent.
            aligned = len(declared) == len(served)
            source = declared[i] if aligned else None
            zeros.append(
                {
                    "accession": filing.accession_no,
                    "insider": insider,
                    "served": row,
                    "xml": source,
                    "aligned": aligned,
                    "xml_all": None if aligned else declared,
                    "cause": cause(source["shares"]) if source else "non_apparie",
                }
            )

    def distinct(kind: str, keep) -> int:
        return len({r["insider"] for r in rows if r["type"] == kind and r["insider"] and keep(r)})

    return {
        "symbol": symbol,
        "status": "lu" if filings else "sans_form4",
        "filings": len(filings),
        "failed": failed,
        "market_lines": len(rows),
        "zero_lines": len(zeros),
        "n_sellers": distinct("sale", lambda r: True),
        "n_sellers_sans_zeros": distinct("sale", lambda r: r["shares"] != 0),
        "n_buyers": distinct("purchase", lambda r: True),
        "n_buyers_sans_zeros": distinct("purchase", lambda r: r["shares"] != 0),
        "zeros": zeros,
    }


def measure_form345() -> dict:
    """C4 : les lignes `P` à 0 titre ou vides du dernier jeu trimestriel publié.

    Lu en mémoire, rien n'est écrit sur le disque.
    """
    for quarter in rdm.calendar_quarters(date.today(), 4):
        request = urllib.request.Request(
            rdm.FORM345_URL.format(quarter=quarter),
            headers={"User-Agent": os.environ["SEC_EDGAR_USER_AGENT"]},
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                payload = response.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            raise
        break
    else:
        raise RuntimeError("aucun jeu publie")

    with zipfile.ZipFile(io.BytesIO(payload)) as zf:

        def rows(name: str):
            with zf.open(name) as handle:
                yield from csv.DictReader(
                    io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
                )

        submissions = {r["ACCESSION_NUMBER"]: r for r in rows("SUBMISSION.tsv")}
        owners: dict[str, set[str]] = {}
        for r in rows("REPORTINGOWNER.tsv"):
            owners.setdefault(r["ACCESSION_NUMBER"], set()).add(r["RPTOWNERCIK"].strip())
        purchases = [
            r for r in rows("NONDERIV_TRANS.tsv") if (r.get("TRANS_CODE") or "").strip() == "P"
        ]

    def shares_of(row: dict) -> str:
        return cause(row.get("TRANS_SHARES"))

    kept = [r for r in purchases if shares_of(r) == "perdu"]
    before = dm.aggregate_insider_buys(submissions, owners, purchases)
    after = dm.aggregate_insider_buys(submissions, owners, kept)
    changed = [
        {
            "cik": cik,
            "symbol": bucket["symbol"],
            "buyers": len(bucket["buyers"]),
            "buyers_without": len(after[cik]["buyers"]) if cik in after else 0,
        }
        for cik, bucket in before.items()
        if cik not in after or len(after[cik]["buyers"]) != len(bucket["buyers"])
    ]
    return {
        "quarter": quarter,
        "purchase_lines": len(purchases),
        "zero_lines": sum(shares_of(r) == "zero_declare" for r in purchases),
        "empty_lines": sum(shares_of(r) == "absent" for r in purchases),
        "issuers_with_purchases": len(before),
        "issuers_buyer_count_changed": len(changed),
        "changed": sorted(changed, key=lambda c: -c["buyers"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default=OUT)
    args = parser.parse_args()
    if not os.environ.get("EDGAR_IDENTITY"):
        sys.stdout.write("EDGAR_IDENTITY absente, rien de mesure.\n")
        return 3

    results = []
    for symbol in PANEL:
        for attempt in range(3):
            try:
                results.append(measure(symbol))
                break
            except Exception as e:  # noqa: BLE001
                sys.stdout.write(f"{symbol} : {type(e).__name__}, essai {attempt + 1}\n")
                time.sleep(5)
        else:
            sys.stdout.write(f"{symbol} illisible, rien d'ecrit.\n")
            return 3
        last = results[-1]
        sys.stdout.write(
            f"{symbol} {last['status']} depots={last.get('filings')} "
            f"lignes={last.get('market_lines')} zeros={last.get('zero_lines')} "
            f"echecs={len(last.get('failed') or [])}\n"
        )
        sys.stdout.flush()

    try:
        grouped = measure_form345()
    except Exception as e:  # noqa: BLE001
        sys.stdout.write(f"jeu trimestriel illisible ({type(e).__name__}), rien d'ecrit.\n")
        return 3
    sys.stdout.write(
        f"{grouped['quarter']} achats={grouped['purchase_lines']} "
        f"zero={grouped['zero_lines']} vides={grouped['empty_lines']} "
        f"emetteurs_changes={grouped['issuers_buyer_count_changed']}\n"
    )

    with open(args.json, "w", encoding="utf-8") as fh:
        json.dump(
            {
                "measured_on": date.today().isoformat(),
                "window_days": WINDOW_DAYS,
                "tickers": results,
                "form345": grouped,
            },
            fh,
            ensure_ascii=False,
            indent=1,
        )
        fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
