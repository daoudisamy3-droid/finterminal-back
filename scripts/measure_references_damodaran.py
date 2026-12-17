"""Relit les classeurs de Damodaran, les contrôle et fige ce que l'application sert.

    python -m scripts.measure_references_damodaran --dir <dossier>            # mesure
    python -m scripts.measure_references_damodaran --dir <dossier> --fetch    # télécharge d'abord
    python -m scripts.measure_references_damodaran --dir <dossier> --write    # écrit le jeu figé

C'est la PROCÉDURE DE MISE À JOUR de `app/data/references_damodaran.json` : les
secteurs paraissent une fois par an (janvier), les primes par pays deux à trois
fois. Le jeu n'est jamais écrit si un contrôle C1, C2 ou C3 tombe, hors
exceptions NOMMÉES ci-dessous. Critères et lecture :
`docs/phase0/references-damodaran.md`.

Les classeurs par secteur sont au vieux format `.xls`, qu'`openpyxl` ne lit pas :
il faut `xlrd` (`pip install --no-deps --target <dossier> xlrd`, puis
`PYTHONPATH`). Il n'entre pas dans les dépendances de l'application, qui ne lit
que le JSON.

Codes de sortie : 0 tout passe, 1 un critère tombe, 3 une source est illisible.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import openpyxl

BASE = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/"
COUNTRY_FILE = "ctrypremJuly26.xlsx"
COMPANIES_FILE = "indname.xlsx"
REGION_FILES = {
    "us": ("wacc.xls", "margin.xls"),
    "europe": ("waccEurope.xls", "marginEurope.xls"),
    "global": ("waccGlobal.xls", "marginGlobal.xls"),
}
SEC_FILE = "company_tickers_exchange.json"
SEC_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
OUT = Path("app/data/references_damodaran.json")
MEASURE = Path("docs/phase0/references-damodaran.json")

# `Broad Group` de l'auteur -> le tableau de secteurs qui contient la société.
REGION_OF_GROUP = {"United States": "us", "Developed Europe": "europe"}

US_EXCHANGES = frozenset(
    {"NYSE", "NasdaqGS", "NasdaqGM", "NasdaqCM", "NYSEAM", "BATS", "OTCPK"}
)
# Préfixe de place de l'auteur -> suffixe Yahoo. Une place absente d'ici n'est
# pas servie : on ne devine pas un suffixe.
SUFFIX = {
    "XTRA": ".DE", "ENXTPA": ".PA", "ENXTAM": ".AS", "ENXTBR": ".BR",
    "ENXTLS": ".LS", "LSE": ".L", "AIM": ".L", "BIT": ".MI", "BME": ".MC",
    "SWX": ".SW", "CPSE": ".CO", "OM": ".ST", "OB": ".OL", "HLSE": ".HE",
    "WBAG": ".VI", "TSX": ".TO", "TSXV": ".V",
}

LEGAL_WORDS = frozenset(
    "inc incorporated corp corporation co company plc ltd limited sa ag nv se as "
    "asa ab spa group holding holdings the adr ads a s n v sab de cv llc lp".split()
)

# Deux écarts de l'AUTEUR, lus et acceptés par leur nom ; tout autre fait tomber
# le contrôle. Son tableau européen compte 12 pétrolières intégrées, sa liste 11.
# Sa prime américaine est SAISIE à 4,42 %, la formule donne 4,4186 %.
KNOWN_C1 = [["europe", "Oil/Gas (Integrated)", 12, 11]]
KNOWN_C3 = ["United States"]

# Le même pays, écrit de deux façons dans deux classeurs du même auteur.
COUNTRY_SPELLING = {
    "South Korea": "Korea", "Macau": "Macao", "Curaçao": "Curacao",
    "Jersey": "Jersey (States of)", "Guernsey": "Guernsey (States of)",
}

PORTFOLIO = ("RIO", "AIXA", "AIXA.DE", "EOG", "TMDX", "TTAN", "CRWD", "NVO", "VOXR")
WATCHLIST = ("BSX", "ADBE", "PODD", "NAVN", "RS", "MPWR")


def fetch(folder: Path) -> None:
    names = [n for pair in REGION_FILES.values() for n in pair]
    names += [COUNTRY_FILE, COMPANIES_FILE]
    with httpx.Client(timeout=180, follow_redirects=True) as client:
        for name in names:
            reply = client.get(BASE + name)
            reply.raise_for_status()
            (folder / name).write_bytes(reply.content)
        agent = os.environ.get("SEC_EDGAR_USER_AGENT")
        if not agent:
            raise SystemExit("SEC_EDGAR_USER_AGENT absente : liste SEC non lue")
        reply = client.get(SEC_URL, headers={"User-Agent": agent})
        reply.raise_for_status()
        (folder / SEC_FILE).write_bytes(reply.content)


def read_industries(path: Path) -> tuple[str, dict[str, dict[str, Any]], dict[str, Any]]:
    """(date du classeur, {secteur: {en-tête: valeur}}, paramètres du haut)."""
    import xlrd

    book = xlrd.open_workbook(path)
    sheet = book.sheet_by_name("Industry Averages")
    stamp = None
    params: dict[str, Any] = {}
    header = None
    rows: dict[str, dict[str, Any]] = {}
    for i in range(sheet.nrows):
        values = sheet.row_values(i)
        label = str(values[0]).strip()
        if label == "Date updated:":
            stamp = (date(1899, 12, 30) + timedelta(days=int(values[1]))).isoformat()
        elif label == "Industry Name":
            header = [str(v).strip() for v in values]
        elif header is None and label.endswith("="):
            params[label] = next((v for v in values[1:] if isinstance(v, float)), None)
        elif header is not None and label and label != "Grand Total":
            rows[label] = dict(zip(header, values))
    if stamp is None or header is None:
        raise SystemExit(f"{path.name} : date ou en-tête introuvable, mise en page changée")
    return stamp, rows, params


def number(value: Any) -> float | None:
    """Une cellule « NA », vide ou en erreur est une absence, jamais un zéro."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def read_countries(path: Path) -> tuple[str, float, dict[str, dict[str, Any]], list[str]]:
    book = openpyxl.load_workbook(path, data_only=True, read_only=True)
    rows = list(book["ERPs by country"].iter_rows(values_only=True))
    stamp = next(r[1] for r in rows if r[0] == "Date of update:")
    mature = next(
        float(next(v for v in r[1:] if isinstance(v, (int, float))))
        for r in rows if str(r[0] or "").startswith("Enter the current risk premium for a mature")
    )
    at = next(i for i, r in enumerate(rows) if r[0] == "Country")
    header = [str(c).strip() if c is not None else "" for c in rows[at]]
    rating = header.index("Moody's rating")
    total = header.index("Total Equity Risk Premium")
    spread = header.index("Rating-based Default Spread")
    premium = header.index("Country Risk Premium")
    out: dict[str, dict[str, Any]] = {}
    unread: list[str] = []
    for row in rows[at + 1:]:
        if not row[0]:
            continue
        values = [number(row[c]) for c in (total, premium, spread)]
        if None in values:
            unread.append(str(row[0]).strip())
            continue
        out.setdefault(str(row[0]).strip(), {
            "rating": str(row[rating]).strip() if row[rating] else None,
            "total": values[0], "country": values[1], "spread": values[2],
        })
    return stamp.date().isoformat() if isinstance(stamp, datetime) else str(stamp), mature, out, unread


def read_companies(path: Path) -> list[dict[str, str]]:
    book = openpyxl.load_workbook(path, data_only=True, read_only=True)
    rows = book["By company name"].iter_rows(values_only=True)
    header = [str(c).strip() for c in next(rows)]
    return [dict(zip(header, r)) for r in rows if r[0]]


def yahoo_symbol(listing: str) -> str | None:
    place, _, code = str(listing).partition(":")
    code = code.strip().replace(".", "-").replace(" ", "-").rstrip("-")
    if not code:
        return None
    if place in US_EXCHANGES:
        return code
    return code + SUFFIX[place] if place in SUFFIX else None


def name_key(name: str) -> str:
    """Nom sans accent, ponctuation ni forme juridique."""
    text = unicodedata.normalize("NFKD", re.sub(r"\([^()]*:[^()]*\)\s*$", "", name))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"/[a-z]{2,3}/?$", "", text.strip())
    text = re.sub(r"['\u2019]", "", text).replace("&", " and ")
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    while words and words[-1] in LEGAL_WORDS:
        words.pop()
    while words and words[0] == "the":
        words.pop(0)
    return " ".join(words)


def unrelated(left: str, right: str) -> bool:
    """Deux noms sans un mot commun ni début commun : symbole sans doute réattribué."""
    if set(left.split()) & set(right.split()):
        return False
    return left.replace(" ", "")[:5] != right.replace(" ", "")[:5]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", required=True, type=Path)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    args.dir.mkdir(parents=True, exist_ok=True)
    if args.fetch:
        try:
            fetch(args.dir)
        except httpx.HTTPError as exc:
            print(f"source illisible : {type(exc).__name__}")
            return 3

    companies = read_companies(args.dir / COMPANIES_FILE)
    stamp_country, mature, countries, unread = read_countries(args.dir / COUNTRY_FILE)
    result: dict[str, Any] = {"companies": len(companies)}

    # --- C1 et C2 ---------------------------------------------------------
    regions: dict[str, Any] = {}
    c1: list[Any] = []
    c2: list[Any] = []
    for region, (wacc_name, margin_name) in REGION_FILES.items():
        stamp, wacc, params = read_industries(args.dir / wacc_name)
        stamp_margin, margin, _ = read_industries(args.dir / margin_name)
        if stamp != stamp_margin:
            raise SystemExit(f"{region} : deux millésimes ({stamp}, {stamp_margin})")
        counted = collections.Counter(
            str(c["Industry Group"]).strip() for c in companies
            if region == "global" or REGION_OF_GROUP.get(c["Broad Group"]) == region
        )
        industries = {}
        for name, row in wacc.items():
            firms = int(row["Number of Firms"])
            if not name.startswith("Total Market"):
                if counted.get(name, 0) != firms:
                    c1.append([region, name, firms, counted.get(name, 0)])
                if int(margin[name]["Number of firms"]) != firms:
                    c1.append([region, name, "margin", int(margin[name]["Number of firms"])])
            rebuilt = (row["Cost of Equity"] * row["E/(D+E)"]
                       + row["After-tax Cost of Debt"] * row["D/(D+E)"])
            if abs(rebuilt - row["Cost of Capital"]) > 1e-6:
                c2.append([region, name, row["Cost of Capital"], rebuilt])
            industries[name] = {
                "firms": firms,
                "cost_of_equity": round(row["Cost of Equity"], 6),
                "cost_of_capital": round(row["Cost of Capital"], 6),
                "gross_margin": round(margin[name]["Gross Margin"], 6),
                "operating_margin": round(margin[name]["Pre-tax Unadjusted Operating Margin"], 6),
                "net_margin": round(margin[name]["Net Margin"], 6),
            }
        regions[region] = {"as_of": stamp, "files": [wacc_name, margin_name],
                           "params": params, "industries": industries}
        result[f"{region}_industries"] = len(industries)
    result["C1_ecarts"], result["C2_ecarts"] = c1, c2

    # --- C3 ---------------------------------------------------------------
    result["pays"] = len(countries)
    result["pays_sans_chiffre"] = unread
    result["C3_ecarts"] = [
        [name, c["total"], mature + c["country"]] for name, c in countries.items()
        if abs(c["total"] - mature - c["country"]) > 1e-6
    ]

    # --- Rattachement -----------------------------------------------------
    by_symbol: dict[str, tuple[str, str, str]] = {}
    name_of: dict[str, str] = {}
    clash: set[str] = set()
    by_name: dict[str, set[tuple[str, str, str]]] = collections.defaultdict(set)
    for c in companies:
        entry = (str(c["Industry Group"]).strip(),
                 REGION_OF_GROUP.get(c["Broad Group"], "global"),
                 COUNTRY_SPELLING.get(str(c["Country"]).strip(), str(c["Country"]).strip()))
        by_name[name_key(c["Company Name"])].add((*entry, c["Exchange:Ticker"]))
        symbol = yahoo_symbol(c["Exchange:Ticker"])
        if symbol is None:
            continue
        if symbol in by_symbol and by_symbol[symbol] != entry:
            clash.add(symbol)
        by_symbol[symbol] = entry
        name_of[symbol] = name_key(c["Company Name"])
    for symbol in clash:
        del by_symbol[symbol]

    sec = json.loads((args.dir / SEC_FILE).read_text("utf-8"))
    listed = [dict(zip(sec["fields"], r)) for r in sec["data"]]
    right = wrong = 0
    wrong_names, alias = [], {}
    ambiguous = []
    reused: dict[str, list[str]] = {}
    for row in listed:
        symbol = str(row["ticker"]).upper().replace(".", "-")
        key = name_key(row["name"])
        found = by_name.get(key, set()) if len(key) >= 3 else set()
        # Plusieurs sociétés du même nom : refusé, même si leur secteur concorde.
        unique = next(iter(found))[:3] if len(found) == 1 else None
        if symbol in by_symbol:
            if unrelated(key, name_of[symbol]):
                reused[symbol] = [row["name"], name_of[symbol], by_symbol[symbol][0]]
            if unique:
                if unique == by_symbol[symbol]:
                    right += 1
                else:
                    wrong += 1
                    wrong_names.append([symbol, row["name"], unique[0], by_symbol[symbol][0]])
        elif symbol in clash or len(found) > 1:
            ambiguous.append(symbol)
        elif unique:
            alias[symbol] = unique
    result["C4_justes"], result["C4_faux"] = right, wrong
    result["C4_exemples"] = wrong_names[:40]
    result["alias_par_nom"] = len(alias)
    result["refus_ambigus"] = len(ambiguous)

    # Un symbole dont le titulaire d'aujourd'hui n'a plus rien du nom de l'auteur
    # est refusé : `SATS` est passé d'EchoStar (« Cable TV ») à Strive.
    result["symboles_reattribues"] = reused
    table = {s: e for s, e in {**by_symbol, **alias}.items() if s not in reused}
    main_listed = [str(r["ticker"]).upper().replace(".", "-") for r in listed
                   if r["exchange"] in ("NYSE", "Nasdaq")]
    result["C5_portefeuille"] = {s: table.get(s) for s in PORTFOLIO}
    result["C5_watchlist"] = {s: table.get(s) for s in WATCHLIST}
    result["couverture_nyse_nasdaq"] = [sum(s in table for s in main_listed), len(main_listed)]
    used = {e[2] for e in table.values()}
    result["pays_de_societe_sans_prime"] = sorted(used - countries.keys())
    result["symboles"] = len(table)

    text = json.dumps(result, ensure_ascii=False, indent=1)
    print(text.encode("ascii", "backslashreplace").decode())
    MEASURE.write_text(text + "\n", encoding="utf-8")

    failed = bool(
        [x for x in c1 if x not in KNOWN_C1] or c2
        or [x for x in result["C3_ecarts"] if x[0] not in KNOWN_C3]
    )
    if args.write and not failed:
        packed: dict[str, list[str]] = collections.defaultdict(list)
        for symbol, entry in sorted(table.items()):
            packed["|".join(entry)].append(symbol)
        files = {n: hashlib.sha256((args.dir / n).read_bytes()).hexdigest()
                 for n in sorted({COUNTRY_FILE, COMPANIES_FILE,
                                  *(n for p in REGION_FILES.values() for n in p)})}
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_text(json.dumps({
            "read_on": date.today().isoformat(), "base_url": BASE, "sha256": files,
            "companies_file": COMPANIES_FILE,
            "regions": regions,
            "countries": {"as_of": stamp_country, "file": COUNTRY_FILE,
                          "mature_market_premium": mature, "rows": countries},
            "symbols_by_name": sorted(alias),
            "symbols_reassigned": sorted(reused),
            "symbols": {k: " ".join(v) for k, v in sorted(packed.items())},
        }, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        print("ecrit", OUT.as_posix(), OUT.stat().st_size, "octets")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
