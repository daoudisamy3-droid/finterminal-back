"""R121-0 — les chiffres « tels que connus à la date X », depuis companyfacts.

    python -m scripts.measure_r121_pit_companyfacts [--zip <f>] [--json <f>] [--sans-taille]

Protocole et critères écrits et poussés avant la lecture :
`docs/phase0/r121-pit-companyfacts.md`.

LECTURE SEULE. Les faits viennent du bulk `companyfacts.zip` déjà sur le poste
(jamais extrait : les entrées sont lues à la volée). La vérification de C3 et C5
lit l'index des dépôts de la SEC (`data.sec.gov/submissions`, identité
`SEC_EDGAR_USER_AGENT` lue dans l'environnement, jamais imprimée), C4 le texte
des trois rapports. Sortie 3, rien d'écrit, si la SEC ne répond pas.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

PANEL = ["EOG", "TMDX", "TTAN", "RIO", "BSX", "ADBE", "PODD", "NAVN", "RS", "MPWR"]
DATES = ["2022-03-15", "2024-03-15", "2026-03-15"]
ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A", "10-KT"}
NOTIONS = {
    "chiffre_affaires": [
        ("us-gaap", "Revenues"),
        ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
        ("us-gaap", "SalesRevenueNet"),
        ("ifrs-full", "Revenue"),
    ],
    "resultat_net": [("us-gaap", "NetIncomeLoss"), ("ifrs-full", "ProfitLoss")],
    "actif_total": [("us-gaap", "Assets"), ("ifrs-full", "Assets")],
}
ZIP = "mesures/companyfacts.zip"
OUT = "docs/phase0/r121-pit-companyfacts.json"
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik}.json"


class SecInjoignable(Exception):
    pass


def _get(url: str) -> bytes:
    ua = os.environ.get("SEC_EDGAR_USER_AGENT")
    if not ua:
        raise SecInjoignable("SEC_EDGAR_USER_AGENT absente")
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            time.sleep(0.15)  # limiteur SEC : 10 req/s au plus
            return data
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            time.sleep(2 * (attempt + 1))
    raise SecInjoignable(f"{url} : {last}")


def _facts_rows(payload: dict) -> list[dict]:
    """Toutes les lignes de faits, une par (taxonomie, notion, unité, dépôt)."""
    rows = []
    for tax, concepts in (payload.get("facts") or {}).items():
        for concept, body in concepts.items():
            for unit, items in (body.get("units") or {}).items():
                for it in items:
                    rows.append({"tax": tax, "concept": concept, "unit": unit, **it})
    return rows


def _annual_series(rows: list[dict], notion: str) -> tuple[str | None, list[dict]]:
    """Faits ANNUELS (exercice complet) de la première notion présente."""
    by_key = {(r["tax"], r["concept"]) for r in rows}
    for tax, concept in NOTIONS[notion]:
        if (tax, concept) not in by_key:
            continue
        out = []
        for r in rows:
            if (r["tax"], r["concept"]) != (tax, concept) or r.get("form") not in ANNUAL_FORMS:
                continue
            if r.get("fp") != "FY" or not r.get("filed") or not r.get("end"):
                continue
            if r.get("start"):  # flux : exercice complet seulement (> 300 jours)
                d0, d1 = date.fromisoformat(r["start"]), date.fromisoformat(r["end"])
                if (d1 - d0).days < 300:
                    continue
            out.append(r)
        if out:
            return f"{tax}:{concept}", out
    return None, []


def _known_at(series: list[dict], x: str) -> dict | None:
    """Dernier exercice connu à X, valeur du dépôt le plus récent ≤ X."""
    known = [r for r in series if r["filed"] <= x]
    if not known:
        return None
    last_end = max(r["end"] for r in known)
    cands = [r for r in known if r["end"] == last_end]
    return max(cands, key=lambda r: (r["filed"], r["accn"]))


def _today_view(series: list[dict], end: str) -> dict:
    cands = [r for r in series if r["end"] == end]
    return max(cands, key=lambda r: (r["filed"], r["accn"]))


def measure(zip_path: str, with_size: bool) -> dict:
    tickers = json.loads(_get(SEC_TICKERS))
    cik_of = {v["ticker"].upper(): int(v["cik_str"]) for v in tickers.values()}
    zf = zipfile.ZipFile(zip_path)
    names = set(zf.namelist())
    result: dict = {"panel": [], "dates": DATES, "zip": zip_path,
                    "zip_entries": len(names)}
    c1 = {}
    c2_cases = []
    c3 = []
    c5 = {}
    sizes = {}
    restated = Counter()
    for sym in PANEL:
        cik = cik_of.get(sym)
        entry = f"CIK{cik:010d}.json" if cik else None
        line = {"symbol": sym, "cik": cik, "in_zip": bool(entry and entry in names)}
        result["panel"].append(line)
        if not line["in_zip"]:
            continue
        payload = json.loads(zf.read(entry))
        rows = _facts_rows(payload)
        sizes[sym] = {"rows": len(rows),
                      "filings": len({r.get("accn") for r in rows}),
                      "bytes_json": zf.getinfo(entry).file_size}
        # C1 : un même fait sous plusieurs dépôts, et ses révisions
        multi = 0
        groups = defaultdict(set)
        for r in rows:
            if r.get("form") in ANNUAL_FORMS:
                key = (r["tax"], r["concept"], r["unit"], r.get("start"), r["end"])
                groups[key].add((r["accn"], r["val"]))
        for key, vals in groups.items():
            if len({a for a, _ in vals}) >= 2:
                multi += 1
                if len({v for _, v in vals}) >= 2:
                    restated[sym] += 1
        annual_filings = {r["accn"] for r in rows if r.get("form") in ANNUAL_FORMS}
        c1[sym] = {"annual_filings_in_zip": len(annual_filings),
                   "facts_under_2plus_filings": multi,
                   "facts_restated_between_filings": restated[sym]}
        # C2 : la vue à X contre la vue d'aujourd'hui
        for notion in NOTIONS:
            concept, series = _annual_series(rows, notion)
            latest_end = max((r["end"] for r in series), default=None)
            for x in DATES:
                k = _known_at(series, x)
                case = {"symbol": sym, "date": x, "notion": notion, "concept": concept}
                if k is None:
                    case.update(known=None, naive_end=latest_end,
                                differs="rien_de_public" if latest_end else "aucune_serie")
                else:
                    today = _today_view(series, k["end"])
                    case.update(end=k["end"], val=k["val"], filed=k["filed"], accn=k["accn"],
                                form=k["form"], val_today=today["val"],
                                filed_today=today["filed"], naive_end=latest_end)
                    if latest_end != k["end"]:
                        case["differs"] = "exercice_plus_recent_aujourd_hui"
                    elif today["val"] != k["val"]:
                        case["differs"] = "valeur_revisee_depuis"
                    else:
                        case["differs"] = None
                c2_cases.append(case)
        # C3 et C5 : index des dépôts de la SEC
        sub = json.loads(_get(SUBMISSIONS.format(cik=f"{cik:010d}")))
        recent = sub["filings"]["recent"]
        listing = list(zip(recent["accessionNumber"], recent["form"], recent["filingDate"],
                           recent.get("acceptanceDateTime", [None] * len(recent["form"]))))
        for extra in sub["filings"].get("files", []):
            more = json.loads(_get(f"https://data.sec.gov/submissions/{extra['name']}"))
            listing += list(zip(more["accessionNumber"], more["form"], more["filingDate"],
                                more.get("acceptanceDateTime", [None] * len(more["form"]))))
        index = {a: (f, d, t) for a, f, d, t in listing}
        zip_accns = {r["accn"] for r in rows}
        annual_index = [(a, f, d) for a, f, d, _ in listing
                        if f in ANNUAL_FORMS and d >= "2010-01-01"]
        missing = [{"accn": a, "form": f, "filed": d} for a, f, d in annual_index
                   if a not in zip_accns]
        c5[sym] = {"annual_reports_since_2010": len(annual_index),
                   "present_in_zip": len(annual_index) - len(missing), "missing": missing}
        for case in c2_cases:
            if case["symbol"] != sym or not case.get("accn"):
                continue
            idx = index.get(case["accn"])
            c3.append({"symbol": sym, "accn": case["accn"], "filed_zip": case["filed"],
                       "filing_date_sec": idx[1] if idx else None,
                       "acceptance_sec": idx[2] if idx else None,
                       "form_sec": idx[0] if idx else None,
                       "ok": bool(idx and idx[1] == case["filed"])})
    result["c1"] = c1
    result["c2"] = c2_cases
    seen = set()
    result["c3"] = [c for c in c3 if not (c["accn"] in seen or seen.add(c["accn"]))]
    result["c5"] = c5
    result["c6_panel"] = sizes
    if with_size:
        total_rows = 0
        entries = 0
        t0 = time.monotonic()
        for info in zf.infolist():
            if not info.filename.endswith(".json"):
                continue
            payload = json.loads(zf.read(info))
            n = 0
            for concepts in (payload.get("facts") or {}).values():
                for body in concepts.values():
                    for items in (body.get("units") or {}).values():
                        n += len(items)
            total_rows += n
            entries += 1
        result["c6_bulk"] = {"entries": entries, "rows": total_rows,
                             "seconds": round(time.monotonic() - t0, 1)}
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", default=ZIP)
    ap.add_argument("--json", default=OUT)
    ap.add_argument("--sans-taille", action="store_true")
    a = ap.parse_args()
    if not Path(a.zip).exists():
        sys.stdout.write(f"bulk absent : {a.zip}\n")
        return 3
    try:
        res = measure(a.zip, not a.sans_taille)
    except SecInjoignable as e:
        sys.stdout.write(f"SEC injoignable, rien d'ecrit : {e}\n")
        return 3
    Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.stdout.write(f"ecrit {a.json}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
