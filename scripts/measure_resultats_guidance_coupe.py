"""Phase 0 de R18, second temps (R18-0b) — la coupe de la guidance, la règle des tables.

Protocole : `docs/phase0/resultats-guidance-coupe.md` (commité avant toute
lecture d'un document). Trois temps :

    python -m scripts.measure_resultats_guidance_coupe --fetch   # réseau SEC, fige
    python -m scripts.measure_resultats_guidance_coupe --show    # copie pour l'œil
    python -m scripts.measure_resultats_guidance_coupe           # relit, mesure

`--fetch` lit `SEC_EDGAR_USER_AGENT` dans l'environnement (jamais `.env`,
jamais imprimée) et sort en 3 sans rien écrire si elle manque, si le premier
document ne se lit pas, ou si un document reste en erreur réseau après cinq
essais. `--show` n'affiche ni coupe ni règle : c'est la copie que l'œil lit
avant d'écrire `resultats-guidance-coupe-lecture.json` (§3).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from scripts.measure_resultats_guidance import (
    GUIDANCE_WORD, _cell, _error, _filing, normalize, served_bytes,
)
from scripts.measure_resultats_texte import (
    NETWORK_ATTEMPTS, NETWORK_ERRORS, PANEL, PAYLOAD_LIMIT_BYTES, RETRY_PAUSE_S,
)

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
SOURCE = DOCS / "resultats-guidance-brut.json"
FROZEN = DOCS / "resultats-guidance-coupe-brut.json"
READING = DOCS / "resultats-guidance-coupe-lecture.json"
OUT = DOCS / "resultats-guidance-coupe.json"
SHOW = ROOT / "mesures" / "r18-0b-copie-oeil-fenetres.txt"
SHOW_TABLES = ROOT / "mesures" / "r18-0b-copie-oeil-tables.txt"

#: Protocole §2.1.
TITLE_MAX, WINDOW_LINES, WINDOW_LINE_MAX = 80, 80, 160
TABLE_ROW = re.compile(r" {3,}")
FA_CAPS_SHARE = 0.60
FB_MARKERS = ("conference call", "webcast", "earnings call", "about ", "forward-looking",
              "forward looking", "cautionary", "safe harbor", "non-gaap financial measure",
              "use of non-gaap", "non-gaap measures", "investor contact", "media contact",
              "contacts", "investor relations")
#: Protocole §2.2.
HEADER_MAX, LABEL_MAX, LABELS_SHORT, LABELS_LONG = 80, 120, 6, 60
BROAD_NET = ("gaap", "ebitda", "free cash flow", "adjust", "reconcil", "exclud")
RECON_MARK = re.compile(r"non-gaap|adjusted|reconcil", re.I)
ANCHOR = re.compile(
    r"(?<!non-)gaap|net income|net loss|net earnings|operating income|operating loss"
    r"|income from operations|loss from operations|gross margin|gross profit"
    r"|net cash provided|net cash used", re.I)
#: Protocole §4.
KD_MIN, KF_MIN, KR_PRECISION_MIN, KR_COVERAGE_MIN, KT_MIN = 0.90, 0.90, 0.95, 0.90, 0.95
FIN_ORDER = ("FB", "FC", "FA")
TABLE_RULES = ("RT1", "RT2", "RT3")


# ------------------------------------------------------------------ règles


def is_start(line: str) -> bool:
    """Règle D : une ligne titre de guidance (§2.1)."""
    s = line.strip()
    return (0 < len(s) <= TITLE_MAX and bool(GUIDANCE_WORD.search(s))
            and "forward-looking" not in s.lower() and not TABLE_ROW.search(s)
            and s[-1] not in ".,;" and (s[0].isupper() or s[0].isdigit()))


def is_title_fa(line: str) -> bool:
    """FA : une ligne qui a la forme d'un titre (§2.1)."""
    s = line.strip()
    if not (0 < len(s) <= TITLE_MAX) or TABLE_ROW.search(s) or s[-1] in ".,;:":
        return False
    if "$" in s or "%" in s or not (s[0].isupper() or s[0].isdigit()):
        return False
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'\-]*", s) if len(w) >= 4]
    return bool(words) and sum(w[0].isupper() for w in words) / len(words) >= FA_CAPS_SHARE


def is_marker_fb(line: str) -> bool:
    return line.strip().lower().startswith(FB_MARKERS)


def cut(window: list[dict[str, Any]], rule: str) -> int | None:
    """Rang de la première ligne hors section selon FA, FB ou FC ; `null` au-delà."""
    for row in window[1:]:
        hit_a, hit_b = is_title_fa(row["line"]), is_marker_fb(row["line"])
        if (rule == "FA" and hit_a) or (rule == "FB" and hit_b) or (rule == "FC" and (hit_a or hit_b)):
            return row["rank"]
    return None


def table_text(t: dict[str, Any], labels: list[str]) -> str:
    return " ".join([t.get("title") or ""] + t["columns"] + labels)


def rule_hits(t: dict[str, Any]) -> dict[str, bool]:
    """RT1, RT2, RT3 (§2.2), sur le figé seul."""
    rt1 = bool(RECON_MARK.search(table_text(t, t["labels"][:LABELS_SHORT])))
    full = table_text(t, t["labels"])
    rt2 = bool(RECON_MARK.search(full))
    return {"RT1": rt1, "RT2": rt2, "RT3": rt2 and bool(ANCHOR.search(full))}


# ------------------------------------------------------------------ lecture


def lines_of(raw: str) -> list[str]:
    return [ln.strip() for ln in normalize(raw).splitlines() if ln.strip()]


def section_record(lines: list[str]) -> dict[str, Any] | None:
    starts = [i for i, ln in enumerate(lines) if is_start(ln)]
    if not starts:
        return None
    s0 = starts[0]
    window = [{"rank": i, "line": lines[i][:WINDOW_LINE_MAX]}
              for i in range(s0, min(len(lines), s0 + WINDOW_LINES + 1))]
    return {"starts": [{"rank": i, "line": lines[i]} for i in starts], "start": s0,
            "window": window, "lines_total": len(lines)}


def table_record(t: Any) -> dict[str, Any]:
    df = t.dataframe
    values = [[_cell(v) for v in row] for row in df.itertuples(index=False, name=None)]
    split = {"index": [str(i) for i in df.index], "columns": [str(c) for c in df.columns],
             "data": values}
    columns = [normalize(str(c))[:HEADER_MAX] for c in df.columns]
    labels = [normalize(str(i)) for i in df.index]
    title = (t.title or None) and normalize(t.title)[:LABEL_MAX]
    broad = any(w in " ".join([title or ""] + columns + labels).lower() for w in BROAD_NET)
    kept = LABELS_LONG if broad else LABELS_SHORT
    return {"raw_index": t.raw_index, "statement_type": t.statement_type.value, "title": title,
            "shape": list(df.shape), "columns": columns, "broad_net": broad,
            "labels": [x[:LABEL_MAX] for x in labels[:kept]],
            "labels_total": len(labels), "bytes": served_bytes(split)}


def read_one(doc: dict[str, Any]) -> dict[str, Any]:
    """Lit un communiqué : les pièces de type `EX-99*` (§1). Toute exception est nommée."""
    from edgar.earnings import EarningsRelease

    rec: dict[str, Any] = {k: doc[k] for k in ("symbol", "form", "filingDate", "accessionNumber")}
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


def fetch(source: dict[str, Any], agent: str) -> tuple[int, dict[str, Any] | None]:
    from edgar import set_identity

    set_identity(agent)
    docs = source["documents"]
    try:
        list(_filing(docs[0]).attachments)
    except Exception as exc:  # noqa: BLE001
        sys.stdout.write(f"controle SEC en echec : {_error(exc)}\n")
        return 3, None
    records = []
    for i, d in enumerate(docs, start=1):
        for attempt in range(1, NETWORK_ATTEMPTS + 1):
            try:
                rec = read_one(d)
            except Exception as exc:  # noqa: BLE001
                rec = {k: d.get(k) for k in ("symbol", "form", "filingDate", "accessionNumber")}
                rec["error"] = _error(exc)
            if not network_errors(rec) and "error" not in rec:
                break
            if attempt < NETWORK_ATTEMPTS:
                time.sleep(RETRY_PAUSE_S)
        else:
            sys.stdout.write(f"lecture perdue sur {d['symbol']} {d['filingDate']} "
                             f"apres {NETWORK_ATTEMPTS} essais\n")
            return 3, None
        records.append(rec)
        sys.stdout.write(f"{i}/{len(docs)} {d['symbol']} {d['filingDate']}\n")
    from importlib.metadata import version

    return 0, {"edgartools": version("edgartools"), "documents": records}


# -------------------------------------------------------------- copie à l'œil


def _key(rec: dict[str, Any], ex: dict[str, Any]) -> str:
    return f"{rec['symbol']}|{rec['filingDate']}|{ex['document']}"


def signature(symbol: str, t: dict[str, Any]) -> str:
    """Une table se lit une fois par forme : même titre et mêmes libellés, chiffres
    masqués (les dates et les exercices changent d'un trimestre à l'autre)."""
    raw = symbol + "\n" + "\n".join([t.get("title") or ""] + t["labels"])
    return hashlib.sha1(re.sub(r"\d", "#", raw).encode("utf-8")).hexdigest()[:10]


def show(frozen: dict[str, Any]) -> tuple[str, str]:
    """La copie de l'œil : fenêtres, puis tables du filet large regroupées par
    signature, sans coupe ni règle (§3)."""
    win = []
    groups: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for rec in frozen["documents"]:
        for ex in rec["exhibits"]:
            sec = ex.get("section")
            if sec:
                win.append(f"\n===== FENETRE {_key(rec, ex)}")
                win += [f"  [{r['rank']}] {r['line']}" for r in sec["window"]]
            for t in ex.get("tables") or []:
                if t["broad_net"]:
                    groups.setdefault(signature(rec["symbol"], t), []).append(
                        (f"{_key(rec, ex)}|{t['raw_index']}", t))
    tab = []
    for sig, members in groups.items():
        t = members[0][1]
        tab.append(f"\n----- {sig} x{len(members)} {members[0][0]}\n"
                   f"  titre={t['title']!r} colonnes={[c[:30] for c in t['columns'][:4]]}\n"
                   f"  " + " | ".join(t["labels"]))
    return "\n".join(win) + "\n", "\n".join(tab) + "\n"


# ------------------------------------------------------------------- mesure


def _share(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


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
            for rule in FIN_ORDER:
                c = cut(sec["window"], rule)
                if not lect["start_ok"]:
                    v = None
                elif c == lect["end"]:
                    v = "exact"
                elif lect["end"] is not None and (c is None or c > lect["end"]):
                    v = "longue"
                elif lect["end"] is None and c is None:
                    v = "exact"
                elif lect["end"] is None:
                    v = "courte"
                else:
                    v = "courte"
                row[rule] = {"cut": c, "verdict": v}
            if lect["start_ok"] and lect["end"] is not None:
                body = [r["line"] for r in sec["window"] if r["rank"] < lect["end"]]
                row["bytes"] = served_bytes(body)
            else:
                row["bytes"] = None
            rows.append(row)
    ok = [r for r in rows if r["start_ok"]]
    rules = {}
    for rule in FIN_ORDER:
        n_exact = sum(r[rule]["verdict"] == "exact" for r in ok)
        n_short = sum(r[rule]["verdict"] == "courte" for r in ok)
        rules[rule] = {"exact": n_exact, "courte": n_short,
                       "longue": sum(r[rule]["verdict"] == "longue" for r in ok),
                       "exact_share": _share(n_exact, len(ok)),
                       "passes": bool(ok) and n_exact / len(ok) >= KF_MIN and n_short == 0,
                       "failures": [{"key": r["key"], "cut": r[rule]["cut"], "end": r["end"],
                                     "verdict": r[rule]["verdict"]}
                                    for r in ok if r[rule]["verdict"] != "exact"]}
    passing = [r for r in FIN_ORDER if rules[r]["passes"]]
    retained = max(passing, key=lambda r: (rules[r]["exact"], -FIN_ORDER.index(r))) if passing else None
    kd_share = _share(len(ok), len(rows))
    by_symbol = {}
    for s in PANEL:
        mine = [r for r in rows if r["symbol"] == s]
        by_symbol[s] = {"windows": len(mine), "start_ok": sum(r["start_ok"] for r in mine),
                        **({f"{retained}_exact": sum(r[retained]["verdict"] == "exact"
                                                       for r in mine if r["start_ok"])} if retained else {})}
    return {"windows": len(rows), "start_ok": len(ok), "KD_share": kd_share,
            "KD": kd_share is not None and kd_share >= KD_MIN,
            "start_failures": [r["key"] for r in rows if not r["start_ok"]],
            "rules": rules, "KF_retained": retained, "by_symbol": by_symbol, "rows": rows}


def measure_tables(frozen: dict[str, Any], reading: dict[str, Any]) -> dict[str, Any]:
    eye = reading["signatures"]
    per_release, flagged = [], {r: {"true": 0, "false": 0} for r in TABLE_RULES}
    for rec in frozen["documents"]:
        rel = {"symbol": rec["symbol"], "filingDate": rec["filingDate"], "recon_tables": 0,
               **{r: {"found": 0, "false": [], "bytes": 0} for r in TABLE_RULES}}
        for ex in rec["exhibits"]:
            for t in ex.get("tables") or []:
                is_recon = bool(t["broad_net"] and eye[signature(rec["symbol"], t)]["recon"])
                rel["recon_tables"] += is_recon
                for r, hit in rule_hits(t).items():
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
    passing = [r for r in TABLE_RULES if rules[r]["passes"]]
    retained = (max(passing, key=lambda r: (rules[r]["true"], -TABLE_RULES.index(r)))
                if passing else None)
    by_symbol, kn = {}, {}
    for s in PANEL:
        mine = [x for x in per_release if x["symbol"] == s]
        mine_recon = [x for x in mine if x["recon_tables"]]
        row = {"releases": len(mine), "with_recon": len(mine_recon)}
        if retained:
            missed = [x["filingDate"] for x in mine_recon if not x[retained]["found"]]
            false = [f"{x['filingDate']}|{f}" for x in mine for f in x[retained]["false"]]
            row.update(missed=missed, false=false)
            if not mine_recon:
                kn[s] = "null_no_reconciliation_table"
            elif missed or false:
                kn[s] = "null_rule_unreliable"
            else:
                kn[s] = "served"
        else:
            kn[s] = "null_not_located"
        by_symbol[s] = row
    sizes = [x[retained]["bytes"] for x in per_release if retained and x[retained]["found"]]
    return {"tables_read": sum(t["broad_net"] for rec in frozen["documents"]
                               for ex in rec["exhibits"] for t in ex.get("tables") or []),
            "tables_total": sum(len(ex.get("tables") or []) for rec in frozen["documents"]
                                for ex in rec["exhibits"]),
            "recon_tables": total_recon, "releases_with_recon": len(with_recon),
            "rules": rules, "KR_retained": retained, "KN": kn, "by_symbol": by_symbol,
            "recon_bytes": {"n": len(sizes), "median": statistics.median(sizes) if sizes else None,
                            "max": max(sizes) if sizes else None}}


def measure(frozen: dict[str, Any], reading: dict[str, Any]) -> dict[str, Any]:
    sec = measure_sections(frozen, reading)
    tab = measure_tables(frozen, reading)
    # KT : la section et les tables marquées d'un même communiqué, servies ensemble
    by_release: dict[tuple[str, str], int] = {}
    for r in sec["rows"]:
        if r["bytes"] is not None:
            s, d, _ = r["key"].split("|", 2)
            by_release[(s, d)] = by_release.get((s, d), 0) + r["bytes"]
    if tab["KR_retained"]:
        for rec in frozen["documents"]:
            k = (rec["symbol"], rec["filingDate"])
            for ex in rec["exhibits"]:
                for t in ex.get("tables") or []:
                    if rule_hits(t)[tab["KR_retained"]]:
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
        code, frozen = fetch(json.loads(SOURCE.read_text(encoding="utf-8")), agent)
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
