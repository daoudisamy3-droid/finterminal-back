"""D43-0 — les mêmes transactions d'initiés déclarées sous deux noms.

    python -m scripts.measure_ventes_doublees [--json <f>]

Critères écrits et poussés avant la mesure : `docs/phase0/ventes-doublees.md` §2.

LECTURE SEULE de SEC EDGAR (`EDGAR_IDENTITY` requise). Chaque Form 4 de la
fenêtre est lu comme le sert la route (même cap, même extraction), puis son XML
est relu pour dire, ligne par ligne, qui déclare, en détention directe ou
indirecte, et pour quel porteur. Les paires candidates (même date, sens,
quantité et prix, deux déclarants) sont classées par ce que les dépôts
déclarent ; la classe proposée ici est relue à la main dans le document.

La fenêtre GLISSE : rejouée un autre jour, la sonde rend d'autres comptes.
Sortie 3, rien d'écrit, si un titre reste illisible.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta
from itertools import combinations

from app.services.edgar import EDGARService, _filing_date
from app.services.edgar_smart_money import (
    compute_smart_money_signal,
    extract_market_transactions,
    split_zero_share_transactions,
)
from scripts import refresh_discovery_metrics as rdm

# Le panel de D42-0 (règle : portefeuille et watchlist du 2026-11-27, plus le
# premier pair de chacun), pour que les deux mesures se lisent ensemble.
PANEL = [
    "RIO", "AIXA", "EOG", "TMDX", "TTAN",
    "NAVN", "RS", "MPWR", "KEX", "ARDX",
    "BGL", "OXY", "AXGN", "ACIW", "RGLD", "ADI", "MATX", "COLL",
]
WINDOW_DAYS = 180
OUT = "docs/phase0/ventes-doublees-mesure.json"


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def xml_lines(content: str) -> dict:
    """Déclarants du dépôt et ses transactions non dérivées P/S, telles que déposées."""
    root = ET.fromstring(content)
    notes = {n.get("id"): _text(n)[:800] for n in root.iter("footnote")}
    owners = [
        {
            "cik": (o.findtext("reportingOwnerId/rptOwnerCik") or "").strip(),
            "name": (o.findtext("reportingOwnerId/rptOwnerName") or "").strip(),
        }
        for o in root.iter("reportingOwner")
    ]
    lines = []
    for tx in root.iter("nonDerivativeTransaction"):
        code = (tx.findtext("transactionCoding/transactionCode") or "").strip()
        if code not in ("P", "S"):
            continue
        ids = sorted({m.get("id") for m in tx.iter("footnoteId") if m.get("id")})
        lines.append(
            {
                "code": code,
                "date": (tx.findtext("transactionDate/value") or "").strip() or None,
                "shares": tx.findtext("transactionAmounts/transactionShares/value"),
                "price": tx.findtext("transactionAmounts/transactionPricePerShare/value"),
                "ownership": (
                    tx.findtext("ownershipNature/directOrIndirectOwnership/value") or ""
                ).strip()
                or None,
                "nature": (
                    tx.findtext("ownershipNature/natureOfOwnership/value") or ""
                ).strip()
                or None,
                "notes": {i: notes.get(i) for i in ids},
            }
        )
    return {"owners": owners, "lines": lines, "remarks": _text(root.find("remarks"))[:800]}


def _norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())


def _words(s: str | None) -> set[str]:
    stop = {"the", "of", "and", "by", "for", "l", "p", "lp", "llc", "ltd", "inc", "a", "b"}
    return {w for w in _norm(s).split() if len(w) > 1 and w not in stop}


def propose(a: dict, b: dict) -> tuple[str, str]:
    """Classe proposée pour une paire candidate, et la raison lue dans les dépôts.

    Proposée seulement : le document de mesure relit chaque paire non triviale.
    """
    if a["accession"] == b["accession"]:
        return "meme_depot", "meme numero d'acces"
    own_a = {o["cik"] for o in a["owners"]}
    own_b = {o["cik"] for o in b["owners"]}
    if own_a & own_b:
        return "memes_titres", "un declarant figure dans les deux depots"
    xa, xb = a["xml"] or {}, b["xml"] or {}
    if xa.get("ownership") == "D" and xb.get("ownership") == "D":
        return "titres_distincts", "deux detentions directes de declarants differents"
    # Une détention indirecte d'un côté : le porteur qu'elle nomme (nature, notes)
    # est-il un déclarant de l'autre dépôt ?
    for x, other in ((xa, b), (xb, a)):
        if x.get("ownership") != "I":
            continue
        said = " ".join([x.get("nature") or ""] + list((x.get("notes") or {}).values()))
        said_n = _norm(said)
        for o in other["owners"]:
            name = _norm(o["name"])
            if name and name in said_n:
                return "memes_titres", f"la detention indirecte nomme {o['name']}"
    if xa.get("ownership") == "I" and xb.get("ownership") == "I":
        if _words(xa.get("nature")) and _words(xa.get("nature")) == _words(xb.get("nature")):
            return "memes_titres", "meme nature de detention indirecte"
    return "indetermine", "rien de declare ne relie les deux porteurs"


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
    failed = []
    accessions = [f.accession_no for f in filings]
    for filing in filings:
        try:
            form4 = filing.obj()
            insider = getattr(form4, "insider_name", None) or None
            served = extract_market_transactions(form4, insider)
            if not served:
                continue
            declared = xml_lines(filing.xml())
        except Exception as e:  # noqa: BLE001
            failed.append({"accession": filing.accession_no, "error": type(e).__name__})
            continue
        aligned = len(declared["lines"]) == len(served)
        for i, row in enumerate(served):
            rows.append(
                {
                    **row,
                    "accession": filing.accession_no,
                    "owners": declared["owners"],
                    "xml": declared["lines"][i] if aligned else None,
                    "aligned": aligned,
                    "remarks": declared["remarks"],
                }
            )

    kept, _ = split_zero_share_transactions(rows)
    pairs = []
    for a, b in combinations(kept, 2):
        if a["insider"] == b["insider"]:
            continue
        if (a["date"], a["type"], a["shares"], a["price"]) != (
            b["date"], b["type"], b["shares"], b["price"]
        ):
            continue
        klass, why = propose(a, b)
        pairs.append({"classe": klass, "raison": why, "a": a, "b": b})

    # Effet de C2 : un doublon `memes_titres` ou `meme_depot` compte une fois.
    drop = set()
    for p in pairs:
        if p["classe"] in ("memes_titres", "meme_depot"):
            drop.add(id(p["b"]))
    deduped = [r for r in kept if id(r) not in drop]

    def sig(lines):
        s = compute_smart_money_signal(lines, filings_count=len(filings), filings_failed=0)
        return {
            k: s[k]
            for k in ("verdict", "verdict_reason", "n_sellers", "n_buyers",
                      "shares_disposed", "value_disposed", "shares_acquired")
        }

    by_class: dict[str, int] = {}
    for p in pairs:
        key = f"{p['classe']}_{p['a']['type']}"
        by_class[key] = by_class.get(key, 0) + 1

    return {
        "symbol": symbol,
        "status": "lu" if filings else "sans_form4",
        "filings": len(filings),
        "distinct_accessions": len(set(accessions)),
        "failed": failed,
        "market_lines": len(kept),
        "unaligned_filings": len({r["accession"] for r in rows if not r["aligned"]}),
        "pairs_by_class": by_class,
        "signal_servi": sig(kept),
        "signal_sans_doublons": sig(deduped),
        "pairs": [
            {
                "classe": p["classe"],
                "raison": p["raison"],
                "date": p["a"]["date"],
                "type": p["a"]["type"],
                "shares": p["a"]["shares"],
                "price": p["a"]["price"],
                "cotes": [
                    {
                        "insider": s["insider"],
                        "accession": s["accession"],
                        "owners": s["owners"],
                        "xml": s["xml"],
                        "remarks": s["remarks"],
                    }
                    for s in (p["a"], p["b"])
                ],
            }
            for p in pairs
        ],
    }


def measure_form345() -> dict:
    """C4 : achats `P` d'un même émetteur déclarés à l'identique sous deux dépôts.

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
        owner_rows: dict[str, list[dict]] = {}
        for r in rows("REPORTINGOWNER.tsv"):
            owners.setdefault(r["ACCESSION_NUMBER"], set()).add(r["RPTOWNERCIK"].strip())
            owner_rows.setdefault(r["ACCESSION_NUMBER"], []).append(
                {"cik": r["RPTOWNERCIK"].strip(), "name": (r.get("RPTOWNERNAME") or "").strip()}
            )
        footnotes: dict[tuple[str, str], str] = {
            (r["ACCESSION_NUMBER"], (r.get("FOOTNOTE_ID") or "").strip()): (
                r.get("FOOTNOTE_TXT") or ""
            )[:800]
            for r in rows("FOOTNOTES.tsv")
        }
        columns: list[str] = []
        purchases = []
        for r in rows("NONDERIV_TRANS.tsv"):
            columns = columns or list(r)
            if (r.get("TRANS_CODE") or "").strip() != "P":
                continue
            try:
                if float(r.get("TRANS_SHARES") or "nan") == 0:
                    continue
            except ValueError:
                pass
            purchases.append(r)

    # Acheteurs distincts par émetteur, servis comme `aggregate_insider_buys`
    # (CIK de déclarant), puis sans les achats déjà vus sous un autre dépôt.
    groups: dict[tuple, list[dict]] = {}
    for r in purchases:
        sub = submissions.get(r["ACCESSION_NUMBER"]) or {}
        key = (
            (sub.get("ISSUERCIK") or "").strip(),
            (r.get("TRANS_DATE") or "").strip(),
            (r.get("TRANS_SHARES") or "").strip(),
            (r.get("TRANS_PRICEPERSHARE") or "").strip(),
        )
        groups.setdefault(key, []).append(r)

    def side(row: dict) -> dict:
        """Une ligne du jeu, mise à la forme lue par `propose`."""
        acc = row["ACCESSION_NUMBER"]
        ids = {
            i.strip()
            for col, val in row.items()
            if col.endswith("_FN") and val
            for i in val.split(",")
            if i.strip()
        }
        return {
            "accession": acc,
            "owners": owner_rows.get(acc, []),
            "xml": {
                "ownership": (row.get("DIRECT_INDIRECT_OWNERSHIP") or "").strip() or None,
                "nature": (row.get("NATURE_OF_OWNERSHIP") or "").strip() or None,
                "notes": {i: footnotes.get((acc, i)) for i in sorted(ids)},
            },
        }

    # Acheteurs distincts par émetteur, comptés comme `aggregate_insider_buys`
    # (CIK de déclarant). Deux variantes : la clé « chiffres égaux » seule
    # (borne haute), puis la règle de C3 (ce que les dépôts déclarent).
    buyers: dict[str, set[str]] = {}
    naive: dict[str, set[str]] = {}
    ruled: dict[str, set[str]] = {}
    classes: dict[str, int] = {}
    examples: dict[str, list] = {}
    for key, members in groups.items():
        issuer = key[0]
        by_acc: dict[str, dict] = {}
        for m in members:
            by_acc.setdefault(m["ACCESSION_NUMBER"], m)
            buyers.setdefault(issuer, set()).update(owners.get(m["ACCESSION_NUMBER"], ()))
        accs = sorted(by_acc)
        naive.setdefault(issuer, set()).update(owners.get(accs[0], ()))
        # Union des dépôts que la règle relie : un groupe relié compte une fois,
        # sous le dépôt en détention directe s'il y en a un (le porteur).
        parent = {a: a for a in accs}

        def root(a: str) -> str:
            while parent[a] != a:
                a = parent[a]
            return a

        for a, b in combinations(accs, 2):
            klass, why = propose(side(by_acc[a]), side(by_acc[b]))
            classes[klass] = classes.get(klass, 0) + 1
            bucket = examples.setdefault(klass, [])
            if len(bucket) < 8:
                bucket.append(
                    {
                        "symbol": (submissions.get(a) or {}).get("ISSUERTRADINGSYMBOL"),
                        "date": key[1],
                        "shares": key[2],
                        "price": key[3],
                        "raison": why,
                        "cotes": [side(by_acc[a]), side(by_acc[b])],
                    }
                )
            if klass in ("memes_titres", "meme_depot"):
                parent[root(b)] = root(a)
        clusters: dict[str, list[str]] = {}
        for a in accs:
            clusters.setdefault(root(a), []).append(a)
        for cluster in clusters.values():
            direct = [
                a for a in cluster
                if (by_acc[a].get("DIRECT_INDIRECT_OWNERSHIP") or "").strip() == "D"
            ]
            keep = (direct or cluster)[0]
            ruled.setdefault(issuer, set()).update(owners.get(keep, ()))

    def crossing(variant: dict[str, set[str]]) -> list[dict]:
        return [
            {"issuer_cik": i, "buyers": len(buyers[i]), "apres": len(variant.get(i, ()))}
            for i in buyers
            if len(buyers[i]) >= 2 and len(variant.get(i, ())) < 2
        ]

    # Vu en lisant, hors critère : un dépôt CONJOINT (plusieurs déclarants pour
    # une même détention) compte chacun de ses déclarants comme un acheteur.
    by_issuer_accs: dict[str, set[str]] = {}
    for r in purchases:
        sub = submissions.get(r["ACCESSION_NUMBER"]) or {}
        by_issuer_accs.setdefault((sub.get("ISSUERCIK") or "").strip(), set()).add(
            r["ACCESSION_NUMBER"]
        )
    joint_accs = {a for accs in by_issuer_accs.values() for a in accs if len(owners.get(a, ())) > 1}
    joint_only = [
        {
            "issuer_cik": i,
            "symbol": (submissions.get(next(iter(accs))) or {}).get("ISSUERTRADINGSYMBOL"),
            "buyers": len(buyers.get(i, ())),
            "accessions": sorted(accs),
        }
        for i, accs in by_issuer_accs.items()
        if len(accs) == 1 and len(buyers.get(i, ())) >= 2
    ]

    naive_cross = crossing(naive)
    ruled_cross = crossing(ruled)
    return {
        "quarter": quarter,
        "columns": columns,
        "purchase_lines": len(purchases),
        "issuers_with_purchases": len(buyers),
        "issuers_two_buyers_or_more": sum(len(b) >= 2 for b in buyers.values()),
        "pairs_by_class": classes,
        "duplicate_lines_across_filings": sum(
            len({m["ACCESSION_NUMBER"] for m in ms}) - 1 for ms in groups.values()
        ),
        "issuers_below_two_naive": len(naive_cross),
        "issuers_below_two_ruled": len(ruled_cross),
        "crossed_naive": naive_cross,
        "crossed_ruled": ruled_cross,
        "examples": examples,
        "joint_filings_with_purchases": len(joint_accs),
        "owners_in_joint_filings": sum(len(owners.get(a, ())) for a in joint_accs),
        "issuers_two_buyers_from_one_filing": len(joint_only),
        "joint_only": joint_only,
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
                result = measure(symbol)
                if result.get("failed"):
                    raise RuntimeError(f"{len(result['failed'])} depots illisibles")
                results.append(result)
                break
            except Exception as e:  # noqa: BLE001
                sys.stdout.write(f"{symbol} : {type(e).__name__} {e}, essai {attempt + 1}\n")
                time.sleep(10)
        else:
            sys.stdout.write(f"{symbol} illisible, rien d'ecrit.\n")
            return 3
        last = results[-1]
        sys.stdout.write(
            f"{symbol} {last['status']} depots={last.get('filings')} "
            f"lignes={last.get('market_lines')} paires={last.get('pairs_by_class')} "
            f"non_alignes={last.get('unaligned_filings')}\n"
        )
        sys.stdout.flush()

    try:
        grouped = measure_form345()
    except Exception as e:  # noqa: BLE001
        sys.stdout.write(f"jeu trimestriel illisible ({type(e).__name__}), rien d'ecrit.\n")
        return 3
    sys.stdout.write(
        f"{grouped['quarter']} achats={grouped['purchase_lines']} "
        f"doublons={grouped['duplicate_lines_across_filings']} "
        f"classes={grouped['pairs_by_class']} "
        f"sous_deux_naif={grouped['issuers_below_two_naive']} "
        f"sous_deux_regle={grouped['issuers_below_two_ruled']} "
        f"conjoints_seuls={grouped['issuers_two_buyers_from_one_filing']}\n"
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
