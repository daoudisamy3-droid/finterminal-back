"""Phase 0 de R18, troisième temps (R18-0c) — règles réécrites, panel neuf.

Protocole : `docs/phase0/resultats-guidance-regles.md` (commité avant toute
lecture d'un document). Trois temps, comme R18-0b :

    python -m scripts.measure_resultats_guidance_regles --fetch   # réseau SEC, fige
    python -m scripts.measure_resultats_guidance_regles --show    # copie pour l'œil
    python -m scripts.measure_resultats_guidance_regles           # relit, mesure

`--fetch` lit `SEC_EDGAR_USER_AGENT` dans l'environnement (jamais `.env`,
jamais imprimée) et sort en 3 sans rien écrire si elle manque, si le premier
titre ne se lit pas, ou si un document reste en erreur réseau après cinq
essais. La règle D, FC, RT2, le figé des fenêtres et des tables et la copie de
l'œil sont ceux de R18-0b, importés et non recopiés.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from scripts.measure_resultats_guidance import _error
from scripts.measure_resultats_guidance_coupe import (
    ANCHOR, KD_MIN, KF_MIN, KR_COVERAGE_MIN, KR_PRECISION_MIN, KT_MIN, _key, _share,
    is_marker_fb, is_title_fa, lines_of, rule_hits, section_record, served_bytes, show,
    signature, table_record,
)
from scripts.measure_resultats_texte import (
    NETWORK_ATTEMPTS, NETWORK_ERRORS, PAYLOAD_LIMIT_BYTES, RETRY_PAUSE_S,
)

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
FROZEN = DOCS / "resultats-guidance-regles-brut.json"
READING = DOCS / "resultats-guidance-regles-lecture.json"
OUT = DOCS / "resultats-guidance-regles.json"
SHOW = ROOT / "mesures" / "r18-0c-copie-oeil-fenetres.txt"
SHOW_TABLES = ROOT / "mesures" / "r18-0c-copie-oeil-tables.txt"

#: Protocole §1 — CRWD (portefeuille), NAVN (watchlist), puis le premier pair
#: servi par `ticker_peers` de RS, MPWR, KEX, ARDX, TTAN, EOG, TMDX.
PANEL = ("CRWD", "NAVN", "RGLD", "ADI", "MATX", "ORIC", "ACIW", "EPD", "IRTC")
RELEASES_PER_SYMBOL = 4
FILED_ON_OR_BEFORE = "2026-11-24"

#: Protocole §2.1 — FD.
FD1_MARKERS = ("for further information", "for more information", "contact")
FD2_PAGE = re.compile(r"^(?:\d{1,3}|page \d{1,3}(?: of \d{1,3})?)$", re.I)
FD3_MIN_CHARS = 80
FD3_CAPITAL = re.compile(
    r"\b(?:repurchase|repurchased|repurchases|repurchasing|buyback|buy-back|dividend|dividends)\b",
    re.I)
FD3_FORWARD = re.compile(
    r"\b(?:expect|expects|expected|anticipate|anticipates|outlook|guidance|forecast|project"
    r"|projects|projected|estimate|estimates|plan|plans|intend|intends|target)\b", re.I)
FIN_RULES = ("FD", "FC")

#: Protocole §2.2 — RF.
RF_ADJUSTED = re.compile(r"non-gaap|adjusted|ebitda|free cash flow", re.I)
RF_LEAD = re.compile(r"^[\s(*•]+")
RF_ADJ_START = ("add", "less", "plus", "minus", "exclud", "+", "-")
RF_ADJ_WORDS = re.compile(
    r"amortization|depreciation|stock-based|share-based|stock based|equity-based|compensation"
    r"|restructuring|impairment|acquisition|integration|severance|litigation|tax effect"
    r"|income tax|interest expense|interest income|gain|loss on|capital expenditure"
    r"|purchases of property|transaction", re.I)
TABLE_RULES = ("RF", "RT2")


# ------------------------------------------------------------------ règles


def is_end_fd(line: str) -> bool:
    """FD (§2.1) : FC, ou un repère ajouté, un numéro de page, une phrase de capital."""
    s = line.strip()
    low = s.lower()
    if is_title_fa(s) or is_marker_fb(s) or low.startswith(FD1_MARKERS) or FD2_PAGE.match(s):
        return True
    return len(s) > FD3_MIN_CHARS and bool(FD3_CAPITAL.search(s)) and not FD3_FORWARD.search(s)


def cut(window: list[dict[str, Any]], rule: str) -> int | None:
    for row in window[1:]:
        line = row["line"]
        hit = is_end_fd(line) if rule == "FD" else (is_title_fa(line) or is_marker_fb(line))
        if hit:
            return row["rank"]
    return None


def is_anchor(label: str) -> bool:
    return bool(ANCHOR.search(label)) and not RF_ADJUSTED.search(label)


def is_adjusted(label: str) -> bool:
    return bool(RF_ADJUSTED.search(label))


def is_adjustment(label: str) -> bool:
    if is_anchor(label) or is_adjusted(label):
        return False
    s = RF_LEAD.sub("", label).lower()
    return s.startswith(RF_ADJ_START) or bool(RF_ADJ_WORDS.search(s))


def rule_rf(labels: list[str]) -> bool:
    """RF (§2.2) : une ligne comptable, puis une ligne d'ajustement, puis une ligne ajustée."""
    seen_anchor = seen_adjust = False
    for lab in labels:
        if seen_adjust and is_adjusted(lab):
            return True
        if is_anchor(lab):
            seen_anchor = True
        elif seen_anchor and is_adjustment(lab):
            seen_adjust = True
    return False


def table_hits(t: dict[str, Any]) -> dict[str, bool]:
    return {"RF": rule_rf(t["labels"]), "RT2": rule_hits(t)["RT2"]}


# ------------------------------------------------------------------ lecture


def _filing(doc: dict[str, Any]) -> Any:
    from edgar import Filing

    return Filing(cik=doc["cik"], company=doc["symbol"], form=doc["form"],
                  filing_date=doc["filingDate"], accession_no=doc["accessionNumber"])


def releases_of(symbol: str) -> dict[str, Any]:
    """Les quatre 8-K 2.02 les plus récents à pièce HTML `EX-99*` (§1)."""
    from edgar import Company

    co = Company(symbol)
    picked, skipped = [], []
    for f in co.get_filings(form="8-K", amendments=False):
        if str(f.filing_date) > FILED_ON_OR_BEFORE or f.form != "8-K":
            continue
        if "2.02" not in [x.strip() for x in (f.items or "").split(",")]:
            continue
        doc = {"symbol": symbol, "cik": int(co.cik), "form": f.form,
               "filingDate": str(f.filing_date), "accessionNumber": f.accession_no}
        if any((a.document_type or "").upper().startswith("EX-99") and a.is_html()
               for a in f.attachments):
            picked.append(doc)
        else:
            skipped.append(doc["accessionNumber"])
        if len(picked) == RELEASES_PER_SYMBOL:
            break
    return {"cik": int(co.cik), "releases": picked, "skipped_without_exhibit": skipped}


def read_one(doc: dict[str, Any]) -> dict[str, Any]:
    """Les pièces de type `EX-99*` (§1, R18-0b). Toute exception est nommée."""
    from edgar.earnings import EarningsRelease

    rec: dict[str, Any] = {k: doc[k] for k in ("symbol", "cik", "form", "filingDate", "accessionNumber")}
    exhibits = []
    for att in _filing(doc).attachments:
        if not ((att.document_type or "").upper().startswith("EX-99") and att.is_html()):
            continue
        ex: dict[str, Any] = {"document": att.document, "document_type": att.document_type}
        try:
            er = EarningsRelease(att)
            if er.document is None:
                ex["error"] = "NoDocument: contenu de la piece illisible"
            else:
                ex["section"] = section_record(lines_of(er.document.text()))
                ex["tables"] = [table_record(t) for t in er.tables]
        except Exception as exc:  # noqa: BLE001 — nommée dans le figé, jamais avalée
            ex["error"] = _error(exc)
        exhibits.append(ex)
    rec["exhibits"] = exhibits
    return rec


def network_errors(rec: dict[str, Any]) -> list[str]:
    slots = [rec.get("error")] + [e.get("error") for e in rec.get("exhibits") or []]
    return [e for e in slots if e and e.split(":", 1)[0] in NETWORK_ERRORS]


def _retry(fn: Any, *args: Any) -> tuple[Any, str | None]:
    last = None
    for attempt in range(1, NETWORK_ATTEMPTS + 1):
        try:
            return fn(*args), None
        except Exception as exc:  # noqa: BLE001
            last = _error(exc)
            if last.split(":", 1)[0] not in NETWORK_ERRORS:
                return None, last
        if attempt < NETWORK_ATTEMPTS:
            time.sleep(RETRY_PAUSE_S)
    return None, last


def fetch(agent: str) -> tuple[int, dict[str, Any] | None]:
    from edgar import set_identity

    set_identity(agent)
    index, err = _retry(releases_of, PANEL[0])
    if err or not index["releases"]:
        sys.stdout.write(f"controle SEC en echec : {err or 'aucun communique'}\n")
        return 3, None
    symbols = {PANEL[0]: index}
    for s in PANEL[1:]:
        idx, err = _retry(releases_of, s)
        if err:
            if err.split(":", 1)[0] in NETWORK_ERRORS:
                sys.stdout.write(f"index perdu sur {s}\n")
                return 3, None
            idx = {"error": err, "releases": []}
        symbols[s] = idx
    records = []
    docs = [d for s in PANEL for d in symbols[s]["releases"]]
    for i, d in enumerate(docs, start=1):
        for attempt in range(1, NETWORK_ATTEMPTS + 1):
            try:
                rec = read_one(d)
            except Exception as exc:  # noqa: BLE001
                rec = {k: d.get(k) for k in ("symbol", "cik", "form", "filingDate", "accessionNumber")}
                rec["error"] = _error(exc)
            if not network_errors(rec):
                break  # une erreur non réseau est une réponse : nommée dans le figé
            if attempt < NETWORK_ATTEMPTS:
                time.sleep(RETRY_PAUSE_S)
        else:
            sys.stdout.write(f"lecture perdue sur {d['symbol']} {d['filingDate']}\n")
            return 3, None
        records.append(rec)
        sys.stdout.write(f"{i}/{len(docs)} {d['symbol']} {d['filingDate']}\n")
    from importlib.metadata import version

    return 0, {"edgartools": version("edgartools"),
               "index": {s: {k: v for k, v in symbols[s].items() if k != "releases"}
                         | {"releases": len(symbols[s]["releases"])} for s in PANEL},
               "documents": records}


# ------------------------------------------------------------------- mesure


def _verdict(c: int | None, end: int | None) -> str:
    if c == end:
        return "exact"
    if end is None or (c is not None and c < end):
        return "courte"
    return "longue"


def measure_sections(frozen: dict[str, Any], reading: dict[str, Any]) -> dict[str, Any]:
    eye = reading["windows"]
    rows = []
    for rec in frozen["documents"]:
        for ex in rec["exhibits"]:
            sec = ex.get("section")
            if not sec:
                continue
            k = _key(rec, ex)
            lect = eye[k]
            row = {"key": k, "symbol": rec["symbol"], "start_ok": lect["start_ok"], "end": lect["end"]}
            for rule in FIN_RULES:
                c = cut(sec["window"], rule)
                row[rule] = {"cut": c, "verdict": _verdict(c, lect["end"]) if lect["start_ok"] else None}
            ok_end = lect["start_ok"] and lect["end"] is not None
            row["bytes"] = (served_bytes([r["line"] for r in sec["window"] if r["rank"] < lect["end"]])
                            if ok_end else None)
            rows.append(row)
    ok = [r for r in rows if r["start_ok"]]
    rules = {}
    for rule in FIN_RULES:
        n_exact = sum(r[rule]["verdict"] == "exact" for r in ok)
        n_short = sum(r[rule]["verdict"] == "courte" for r in ok)
        rules[rule] = {"exact": n_exact, "courte": n_short,
                       "longue": sum(r[rule]["verdict"] == "longue" for r in ok),
                       "exact_share": _share(n_exact, len(ok)),
                       "passes": bool(ok) and n_exact / len(ok) >= KF_MIN and n_short == 0,
                       "failures": [{"key": r["key"], "cut": r[rule]["cut"], "end": r["end"],
                                     "verdict": r[rule]["verdict"]}
                                    for r in ok if r[rule]["verdict"] != "exact"]}
    retained = next((r for r in FIN_RULES if rules[r]["passes"]), None)
    kd_share = _share(len(ok), len(rows))
    by_symbol = {s: {"windows": sum(r["symbol"] == s for r in rows),
                     "start_ok": sum(r["symbol"] == s and r["start_ok"] for r in rows)}
                 for s in PANEL}
    return {"windows": len(rows), "start_ok": len(ok), "KD_share": kd_share,
            "KD": kd_share is not None and kd_share >= KD_MIN,
            "start_failures": [r["key"] for r in rows if not r["start_ok"]],
            "rules": rules, "KF_retained": retained, "by_symbol": by_symbol, "rows": rows}


def measure_tables(frozen: dict[str, Any], reading: dict[str, Any]) -> dict[str, Any]:
    eye = reading["signatures"]
    per_release, flagged = [], {r: {"true": 0, "false": 0} for r in TABLE_RULES}
    for rec in frozen["documents"]:
        rel = {"symbol": rec["symbol"], "filingDate": rec["filingDate"], "recon_tables": 0,
               "missed_tables": [], **{r: {"found": 0, "false": [], "bytes": 0} for r in TABLE_RULES}}
        for ex in rec["exhibits"]:
            for t in ex.get("tables") or []:
                is_recon = bool(t["broad_net"] and eye[signature(rec["symbol"], t)]["recon"])
                rel["recon_tables"] += is_recon
                hits = table_hits(t)
                if is_recon and not hits["RF"]:
                    rel["missed_tables"].append(f"{ex['document']}|{t['raw_index']}")
                for r, hit in hits.items():
                    if not hit:
                        continue
                    flagged[r]["true" if is_recon else "false"] += 1
                    if is_recon:
                        rel[r]["found"] += 1
                        rel[r]["bytes"] += t["bytes"]
                    else:
                        rel[r]["false"].append(f"{ex['document']}|{t['raw_index']}")
        per_release.append(rel)
    total_recon = sum(x["recon_tables"] for x in per_release)
    with_recon = [x for x in per_release if x["recon_tables"]]
    rules = {}
    for r in TABLE_RULES:
        tp, fp = flagged[r]["true"], flagged[r]["false"]
        cov = _share(sum(x[r]["found"] > 0 for x in with_recon), len(with_recon))
        prec = _share(tp, tp + fp)
        rules[r] = {"flagged": tp + fp, "true": tp, "false": fp, "precision": prec,
                    "table_recall": _share(tp, total_recon), "release_coverage": cov,
                    "passes": prec is not None and prec >= KR_PRECISION_MIN
                    and cov is not None and cov >= KR_COVERAGE_MIN}
    retained = "RF" if rules["RF"]["passes"] else None
    by_symbol, kn = {}, {}
    for s in PANEL:
        mine = [x for x in per_release if x["symbol"] == s]
        mine_recon = [x for x in mine if x["recon_tables"]]
        missed = [x["filingDate"] for x in mine_recon if not x["RF"]["found"]]
        false = [f"{x['filingDate']}|{f}" for x in mine for f in x["RF"]["false"]]
        by_symbol[s] = {"releases": len(mine), "with_recon": len(mine_recon),
                        "missed": missed, "false": false,
                        "missed_tables": [f"{x['filingDate']}|{f}" for x in mine for f in x["missed_tables"]]}
        if not retained:
            kn[s] = "null_not_located"
        elif not mine_recon:
            kn[s] = "null_no_reconciliation_table"
        elif missed or false:
            kn[s] = "null_rule_unreliable"
        else:
            kn[s] = "served"
    sizes = [x["RF"]["bytes"] for x in per_release if x["RF"]["found"]]
    return {"tables_read": sum(t["broad_net"] for rec in frozen["documents"]
                               for ex in rec["exhibits"] for t in ex.get("tables") or []),
            "tables_total": sum(len(ex.get("tables") or []) for rec in frozen["documents"]
                                for ex in rec["exhibits"]),
            "recon_tables": total_recon, "releases": len(per_release),
            "releases_with_recon": len(with_recon),
            "rules": rules, "KR_retained": retained, "KN": kn, "by_symbol": by_symbol,
            "recon_bytes": {"n": len(sizes), "median": statistics.median(sizes) if sizes else None,
                            "max": max(sizes) if sizes else None}}


def measure(frozen: dict[str, Any], reading: dict[str, Any]) -> dict[str, Any]:
    sec = measure_sections(frozen, reading)
    tab = measure_tables(frozen, reading)
    by_release: dict[tuple[str, str], int] = {}
    for r in sec["rows"]:
        if r["bytes"] is not None:
            s, d, _ = r["key"].split("|", 2)
            by_release[(s, d)] = by_release.get((s, d), 0) + r["bytes"]
    for rec in frozen["documents"]:
        k = (rec["symbol"], rec["filingDate"])
        for ex in rec["exhibits"]:
            for t in ex.get("tables") or []:
                if rule_rf(t["labels"]):
                    by_release[k] = by_release.get(k, 0) + t["bytes"]
    sizes = list(by_release.values())
    under = sum(b <= PAYLOAD_LIMIT_BYTES for b in sizes)
    heaviest = max(by_release.items(), key=lambda kv: kv[1]) if by_release else None
    return {"edgartools": frozen.get("edgartools"), "sections": sec, "tables": tab,
            "KT": {"releases": len(sizes), "under_limit": under,
                   "median": statistics.median(sizes) if sizes else None,
                   "heaviest": {"symbol": heaviest[0][0], "filingDate": heaviest[0][1],
                                "bytes": heaviest[1]} if heaviest else None,
                   "whole": bool(sizes) and under / len(sizes) >= KT_MIN},
            "verdict": {"KD": sec["KD"], "KF": sec["KF_retained"], "KR": tab["KR_retained"],
                        "KN": tab["KN"]}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit la SEC et fige (exige SEC_EDGAR_USER_AGENT)")
    ap.add_argument("--show", action="store_true", help="ecrit la copie de l'oeil, sans coupe ni regle")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        agent = os.environ.get("SEC_EDGAR_USER_AGENT")
        if not agent:
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
            return 3
        code, frozen = fetch(agent)
        if code:
            return code
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"fige : {len(frozen['documents'])} communiques\n")
        return 0
    if not FROZEN.exists():
        sys.stdout.write("aucun fichier fige : lancer d'abord --fetch\n")
        return 3
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    if args.show:
        win, tab = show(frozen)
        SHOW.write_text(win, encoding="utf-8")
        SHOW_TABLES.write_text(tab, encoding="utf-8")
        sys.stdout.write("copies ecrites sous mesures/\n")
        return 0
    if not READING.exists():
        sys.stdout.write("aucune lecture a l'oeil : lancer --show puis ecrire la lecture\n")
        return 3
    result = measure(frozen, json.loads(READING.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    v = result["verdict"]
    sys.stdout.write(f"KD {v['KD']} | KF {v['KF']} | KR {v['KR']} | KT {result['KT']['whole']}\n"
                     f"KN {v['KN']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
