"""Phase 0 de R10-1a - un dividende jamais declare peut-il se servir comme un zero cite ?

Protocole : `docs/phase0/dividende-jamais-declare.md` (pousse avant la
lecture, `f64a9e9` puis l'amendement `3157e55`).

    python -m scripts.measure_dividende_jamais_declare --panel mesures/companyfacts.zip
    python -m scripts.measure_dividende_jamais_declare --fetch   # lit la rubrique 5 des 10-K
    python -m scripts.measure_dividende_jamais_declare           # applique la regle, juge Z1-Z4

Sortie 3 sans rien ecrire si l'archive manque, si aucun contact SEC n'est
pose, si un titre reste en erreur reseau, ou si un gel manque.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from scripts import measure_sections_10k as r0

ROOT = r0.ROOT
PANEL_FILE = ROOT / "dividende-jamais-declare-panel.json"
RAW = ROOT / "dividende-jamais-declare-brut.json"
TRUTH = ROOT / "dividende-jamais-declare-verite.json"
OUT = ROOT / "dividende-jamais-declare.json"

# §1 : A (R10-0) et RS, CIK relus dans `sections-10k-brut.json`.
TARGET = {"TMDX": 1756262, "TTAN": 1638826, "KEX": 56047, "ARDX": 1437402}
RS = {"RS": 861884}
B_SIZE = 20
C_SIZE = 10
YEAR = 2025

# Meme reprise que R47-0b : edgartools rend None quand la page ne vient pas.
RETRIES = 2
RETRY_PAUSE_SECONDS = 20

# §3, fixe avant la lecture. Le verbe ne compte pas apres « never », « not », « or ».
_NOT_AFTER = r"(?<!never )(?<!not )(?<!or )"
PAID = [
    re.compile(_NOT_AFTER + r"\bpaid (cash |quarterly |regular )?dividends? (of|totaling|aggregating)\b"),
    re.compile(_NOT_AFTER + r"\b(declared|paid) (a |an )?(quarterly|regular|special|annual|cash) (cash )?dividend"),
    re.compile(r"\bdividends? " + _NOT_AFTER + r"(paid|declared) (per share|of \$)"),
]
AMOUNT = re.compile(r"\$\s?\d")
NEGATION = re.compile(r"\b(not|no|never)\b")
NEVER = [
    re.compile(r"\bnever\b.*\b(declared|paid)\b.*\bdividend"),
    re.compile(r"\b(have|has) not (declared|paid)\b.*\bdividends?\b.*\b(since|in our|in its) (inception|history)\b"),
]
NOT_NOW = [
    re.compile(r"\b(have|has|did) not (declared|paid|declare|pay)\b.*\bdividends?\b"),
    re.compile(r"\b(do|does) not (currently )?pay\b.*\bdividends?\b"),
]
ZERO = ("never", "not_now")

# §4.
Z3_MIN = 0.80
Z4_MIN = 0.90


class Missing(Exception):
    """Un prealable manque : sortie 3, rien d'ecrit."""


# ------------------------------------------------------------------ panel


def eligibility(facts: dict) -> dict | None:
    """§1 : None si non eligible ; sinon le dividende 2025 et le nombre de points."""
    from app.services import xbrl_facts as xf

    taxonomy, currency = xf.profile(facts)
    if taxonomy != "us-gaap" or not currency:
        return None
    order = xf.taxonomy_order(taxonomy)

    def series(name: str) -> dict[int, dict]:
        rows, _ = xf.build_concept(facts, xf.CONCEPTS[name], currency, order)
        return {r["year"]: r for r in rows}

    ni = series("net_income")
    if YEAR not in ni or ni[YEAR].get("form") != "10-K":
        return None
    if YEAR not in series("stockholders_equity"):
        return None
    div = series("dividends_paid")
    return {"div_points": len(div), "div_2025": (div.get(YEAR) or {}).get("value")}


def _spaced(rows: list[dict], size: int) -> list[dict]:
    n = len(rows)
    return [rows[(i * n) // size] for i in range(size)] if n >= size else list(rows)


def select_panel(archive: Path) -> dict:
    from scripts.measure_chaines_bulk import ArchiveError, iter_archive

    excluded = set(TARGET.values()) | set(RS.values())
    b_pool, c_pool, unreadable, read = [], [], 0, 0
    try:
        for cik, facts in iter_archive(archive):
            if facts is None:
                unreadable += 1
                continue
            read += 1
            if int(cik) in excluded:
                continue
            e = eligibility(facts)
            if e is None:
                continue
            row = {"cik": int(cik), "name": facts.get("entityName")}
            if e["div_points"] == 0:
                b_pool.append(row)
            elif e["div_2025"] is not None and e["div_2025"] > 0:
                c_pool.append(row)
    except ArchiveError as exc:
        raise Missing(str(exc)) from exc
    b_pool.sort(key=lambda r: r["cik"])
    c_pool.sort(key=lambda r: r["cik"])
    return {
        "protocol": "docs/phase0/dividende-jamais-declare.md",
        "archive": str(archive.name),
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "counts": {"read": read, "unreadable": unreadable, "b_pool": len(b_pool), "c_pool": len(c_pool)},
        "A": [{"symbol": s, "cik": c} for s, c in TARGET.items()],
        "B": _spaced(b_pool, B_SIZE),
        "C": _spaced(c_pool, C_SIZE),
        "RS": [{"symbol": s, "cik": c} for s, c in RS.items()],
    }


# ------------------------------------------------------------------ lecture


def sentences(text: str | None) -> list[str]:
    """§2 : coupe sur `.`, `;` et les sauts de ligne ; ne garde que `dividend`."""
    out = []
    for part in re.split(r"(?<=[.;])\s+|\n+", (text or "").replace("\xa0", " ")):
        s = re.sub(r"\s+", " ", part).strip()
        if s and "dividend" in s.lower():
            out.append(s)
    return out


def _read_one(company_cls, cik: int) -> dict:
    from edgar.company_reports import TenK

    filing = company_cls(cik).get_filings(form="10-K").latest()
    if filing is None:
        return {"error": "no_10k"}
    tk = TenK(filing)
    text, err = r0._item_text(tk, "5")
    return {
        "accession_no": filing.accession_no,
        "filing_date": str(filing.filing_date),
        "period": str(getattr(filing, "period_of_report", None) or "") or None,
        "item5_chars": len(text) if text else None,
        "item5_error": None if text else (err or "empty"),
        "sentences": sentences(text),
        "error": None,
    }


def _read_with_retries(company_cls, cik: int) -> dict:
    last = None
    for attempt in range(RETRIES + 1):
        if attempt:
            time.sleep(RETRY_PAUSE_SECONDS)
        try:
            return _read_one(company_cls, cik)
        except (*r0.NETWORK_ERRORS, AttributeError) as exc:
            last = f"{type(exc).__name__}: {exc}"[:200]
    return {"error": last}


def fetch(panel: dict) -> dict:
    from edgar import Company, set_identity

    set_identity(r0._identity())
    rows = []
    for group in ("A", "B", "C", "RS"):
        for entry in panel[group]:
            rec = _read_with_retries(Company, entry["cik"])
            rows.append({"group": group, **entry, **rec})
    return {
        "protocol": "docs/phase0/dividende-jamais-declare.md",
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rows": rows,
    }


# ------------------------------------------------------------------ regle


def _is_paid(s: str) -> bool:
    if any(p.search(s) for p in PAID):
        return True
    return bool(AMOUNT.search(s)) and not NEGATION.search(s)


def classify(sents: list[str]) -> str:
    """§3, precedence `paid` > `never` > `not_now` > `silent`."""
    low = [s.lower() for s in sents]
    if any(_is_paid(s) for s in low):
        return "paid"
    if any(p.search(s) for s in low for p in NEVER):
        return "never"
    if any(p.search(s) for s in low for p in NOT_NOW):
        return "not_now"
    return "silent"


def analyse(raw: dict, truth: dict[str, str]) -> dict:
    rows = []
    for r in raw["rows"]:
        key = str(r["cik"])
        rows.append({
            "group": r["group"], "cik": r["cik"], "name": r.get("name") or r.get("symbol"),
            "readable": bool(r.get("item5_chars")),
            "rule": classify(r.get("sentences") or []),
            "truth": truth.get(key),
        })
    false_zero = [r for r in rows if r["rule"] in ZERO and r["truth"] in ("paid", "unclear")]
    witnesses = [r for r in rows if r["group"] in ("C", "RS")]
    witness_fail = [r for r in witnesses if r["rule"] not in ("paid", "silent")]
    b_zero = [r for r in rows if r["group"] == "B" and r["truth"] in ZERO]
    b_hit = [r for r in b_zero if r["rule"] in ZERO]
    readable = sum(r["readable"] for r in rows)
    z3 = len(b_hit) / len(b_zero) if b_zero else None
    z4 = readable / len(rows) if rows else None
    verdicts = {
        "Z1": not false_zero,
        "Z2": not witness_fail,
        "Z3": z3 is not None and z3 >= Z3_MIN,
        "Z4": z4 is not None and z4 >= Z4_MIN,
    }
    return {
        "protocol": "docs/phase0/dividende-jamais-declare.md",
        "rows": rows,
        "false_zero": [r["name"] for r in false_zero],
        "witness_fail": [r["name"] for r in witness_fail],
        "z3": {"b_truth_zero": len(b_zero), "b_rule_zero": len(b_hit), "share": z3},
        "z4": {"read": len(rows), "readable": readable, "share": z4},
        "verdicts": verdicts,
        "servable": all(verdicts.values()),
    }


# ------------------------------------------------------------------ main


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _load(path: Path) -> dict:
    if not path.is_file():
        raise Missing(f"gel absent : {path.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", type=Path, help="archive companyfacts.zip")
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.panel:
            panel = select_panel(args.panel)
            _write(PANEL_FILE, panel)
            sys.stdout.write(f"panel : {panel['counts']}\n")
            return 0
        if args.fetch:
            panel = _load(PANEL_FILE)
            if not r0._identity():
                raise Missing("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit")
            raw = fetch(panel)
            errors = [r["cik"] for r in raw["rows"] if r.get("error") and r["error"] != "no_10k"]
            if errors:
                raise Missing(f"erreur reseau persistante sur {errors}, rien d'ecrit")
            _write(RAW, raw)
            sys.stdout.write(f"lu : {len(raw['rows'])} titres\n")
            return 0
        result = analyse(_load(RAW), _load(TRUTH)["truth"])
        _write(OUT, result)
        sys.stdout.write(json.dumps({k: result[k] for k in ("verdicts", "z3", "z4", "false_zero", "witness_fail")}) + "\n")
        return 0
    except Missing as exc:
        sys.stdout.write(f"{exc}\n")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
