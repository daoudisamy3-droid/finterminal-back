"""Phase 0 de R34 - les etats financiers tels que l'emetteur les presente.

Protocole : `docs/phase0/etats-presentes.md` (ecrit et pousse avant la sonde,
`e8a5faf`).

    python -m scripts.measure_etats_presentes --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_etats_presentes           # relit le gel, rend C1-C9

Le gel porte, par titre, les cinq derniers depots annuels du formulaire du plus
recent, chaque etat tel que chaque depot le presente, et l'assemblage
d'edgartools (`standard=False`) : les criteres se rejouent sans reseau.

Sortie 3 sans rien ecrire si ni `EDGAR_IDENTITY` ni `SEC_EDGAR_USER_AGENT`
n'est pose (la SEC refuse un client sans contact declare), ou si aucun titre
n'a repondu ; sortie 3 aussi si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "etats-presentes-brut.json"
OUT = ROOT / "etats-presentes.json"

PANEL = ["EOG", "TMDX", "TTAM", "RS", "MPWR", "KEX", "ARDX", "CRWD", "RIO", "NVO", "VOXR", "AAPL", "XOM"]
FOREIGN = ["RIO", "NVO", "VOXR"]
FORMS = ["10-K", "20-F", "40-F"]
STATEMENTS = ["IncomeStatement", "BalanceSheet", "CashFlowStatement"]
N_FILINGS = 5
MAX_PERIODS = 10

# Seuils recopies du protocole §3.
C1_MIN_ROWS = 5
C1_MIN_YEARS = 3
C1_MIN = 9
C2_YEARS = 5
C2_MIN = 9
C3_MIN_TITLES = 3
C4_TOL = 0.005
C4_MIN_TITLES = 3
C5_MAX_BYTES = 100_000
C6_MAX_SECONDS = 10.0
C7_MIN_SHARE = 0.95

PERIOD_RE = re.compile(r"^(duration)_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})$|^(instant)_(\d{4}-\d{2}-\d{2})$")


def _identity() -> str | None:
    return os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")


def _num(v):
    """Valeur figee : un nombre, ou `None` - jamais une valeur fabriquee."""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def _rows(items: list[dict], signs: bool = False) -> list[dict]:
    out = []
    for it in items or []:
        values = {k: n for k, v in (it.get("values") or {}).items() if (n := _num(v)) is not None}
        row = {
            "concept": it.get("concept"),
            "label": it.get("label"),
            "level": it.get("level"),
            "abstract": bool(it.get("is_abstract")),
            "values": values,
        }
        if "is_dimension" in it:
            row["dimension"] = bool(it.get("is_dimension"))
        if signs:
            row["total"] = bool(it.get("is_total"))
            row["preferred_signs"] = {k: s for k, s in (it.get("preferred_signs") or {}).items() if k in values}
        out.append(row)
    return out


def _fetch_one(sym: str) -> dict:
    from edgar import Company
    from edgar.xbrl import XBRL, XBRLS

    filings = Company(sym).get_filings(form=FORMS, amendments=False)
    latest = filings.latest()
    if latest is None:
        return {"_error": "aucun depot annuel 10-K, 20-F ou 40-F"}
    same = [f for f in filings if f.form == latest.form][:N_FILINGS]
    row: dict = {"form": latest.form, "filings": [], "stitched": {}}
    xbrls = []
    for f in same:
        rec = {"filing_date": str(f.filing_date), "accession_no": f.accession_no}
        t0 = time.perf_counter()
        try:
            x = XBRL.from_filing(f)
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            rec["seconds"] = round(time.perf_counter() - t0, 3)
            rec["_error"] = f"{type(exc).__name__}: {exc}"
            row["filings"].append(rec)
            continue
        rec["seconds"] = round(time.perf_counter() - t0, 3)
        if x is None:
            rec["_error"] = "depot sans XBRL"
            row["filings"].append(rec)
            continue
        rec["period_of_report"] = x.period_of_report
        rec["statements"] = {}
        for st in STATEMENTS:
            try:
                rec["statements"][st] = _rows(x.get_statement(st))
            except Exception as exc:  # noqa: BLE001
                rec["statements"][st] = {"_error": f"{type(exc).__name__}: {exc}"}
        row["filings"].append(rec)
        xbrls.append(x)
    if not xbrls:
        row["_error"] = "aucun depot lisible"
        return row
    stitched = XBRLS.from_xbrl_objects(xbrls)
    for st in STATEMENTS:
        try:
            res = stitched.get_statement(st, max_periods=MAX_PERIODS, standard=False)
            row["stitched"][st] = {
                "periods": [list(p) for p in res.get("periods", [])],
                "rows": _rows(res.get("statement_data", []), signs=True),
            }
        except Exception as exc:  # noqa: BLE001
            row["stitched"][st] = {"_error": f"{type(exc).__name__}: {exc}"}
    return row


def fetch() -> dict:
    from edgar import set_identity

    set_identity(_identity())
    rows: dict[str, dict] = {}
    for sym in PANEL:
        try:
            rows[sym] = _fetch_one(sym)
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            rows[sym] = {"_error": f"{type(exc).__name__}: {exc}"}
        sys.stdout.write(f"{sym}: {'erreur' if rows[sym].get('_error') else 'lu'}\n")
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "edgartools": _edgar_version(), "symbols": rows}


def _edgar_version() -> str | None:
    try:
        import edgar
        return getattr(edgar, "__version__", None)
    except ImportError:
        return None


# --- analyse -----------------------------------------------------------------

def _period(key: str) -> tuple[str, str | None, str] | None:
    """`duration_A_B` -> ("duration", A, B) ; `instant_B` -> ("instant", None, B)."""
    m = PERIOD_RE.match(key or "")
    if not m:
        return None
    if m.group(1):
        return ("duration", m.group(2), m.group(3))
    return ("instant", None, m.group(5))


def _is_year(key: str, fy_ends: set[str]) -> bool:
    p = _period(key)
    if p is None:
        return False
    if p[0] == "instant":
        return p[2] in fy_ends
    days = (date.fromisoformat(p[2]) - date.fromisoformat(p[1])).days
    return 330 <= days <= 400


def _lines(rows) -> list[dict]:
    if not isinstance(rows, list):
        return []
    return [r for r in rows if not r["abstract"] and r["values"] and not r.get("dimension")]


def _norm(label: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (label or "").lower())


def _technical(label: str | None, concept: str | None) -> bool:
    if not label:
        return True
    local = (concept or "").split(":")[-1].split("_")[-1]
    return ":" in label or "_" in label or label == local


def _analyse_one(sym: str, row: dict) -> dict:
    filings = [f for f in row.get("filings", []) if "statements" in f]
    fy_ends = {f["period_of_report"] for f in filings if f.get("period_of_report")}
    out: dict = {"form": row.get("form"), "filings_read": len(filings),
                 "filings_failed": [f.get("_error") for f in row.get("filings", []) if "statements" not in f],
                 "error": row.get("_error")}
    if not filings:
        out["covered"] = False
        return out

    latest = filings[0]["statements"]
    out["latest_rows"] = {st: len(_lines(latest.get(st))) for st in STATEMENTS}
    stitched = row.get("stitched", {})
    years, cut, labels, technical, negated = {}, [], 0, 0, 0
    for st in STATEMENTS:
        lines = _lines(stitched.get(st, {}).get("rows"))
        keys = {k for r in lines for k in r["values"]}
        years[st] = len({k for k in keys if _is_year(k, fy_ends)})
        # C3 : meme libelle normalise, concepts differents, periodes disjointes.
        by_label: dict[str, list[dict]] = {}
        for r in lines:
            by_label.setdefault(_norm(r["label"]), []).append(r)
        for lab, rs in by_label.items():
            for i, a in enumerate(rs):
                for b in rs[i + 1:]:
                    if a["concept"] != b["concept"] and not set(a["values"]) & set(b["values"]):
                        cut.append({"statement": st, "label": a["label"], "concepts": [a["concept"], b["concept"]]})
        labels += len(lines)
        technical += sum(1 for r in lines if _technical(r["label"], r["concept"]))
        negated += sum(1 for r in lines if any(s == -1 for s in r.get("preferred_signs", {}).values()))
    out["years"] = years
    out["cut_lines"] = cut
    out["lines"] = labels
    out["technical_labels"] = technical
    out["negated_lines"] = negated

    # C4 : couples concept x periode portes par plusieurs depots (index 0 = le plus recent).
    restated, stitch_not_newest = [], []
    for st in STATEMENTS:
        seen: dict[tuple[str, str], list[tuple[int, float]]] = {}
        for i, f in enumerate(filings):
            for r in _lines(f["statements"].get(st)):
                for k, v in r["values"].items():
                    seen.setdefault((r["concept"], k), []).append((i, v))
        st_vals = {(r["concept"], k): v for r in _lines(stitched.get(st, {}).get("rows")) for k, v in r["values"].items()}
        for (concept, k), vals in seen.items():
            if len({i for i, _ in vals}) < 2:
                continue
            newest = min(vals)[1]
            base = max(abs(v) for _, v in vals)
            if base and (max(v for _, v in vals) - min(v for _, v in vals)) / base > C4_TOL:
                restated.append({"statement": st, "concept": concept, "period": k,
                                 "values": [[filings[i]["accession_no"], v] for i, v in sorted(vals)]})
            s = st_vals.get((concept, k))
            if s is not None and newest and abs(s - newest) / abs(newest) > C4_TOL:
                stitch_not_newest.append({"statement": st, "concept": concept, "period": k,
                                          "stitched": s, "newest": newest})
    out["restated"] = restated
    out["stitch_not_newest"] = stitch_not_newest

    compact = {st: [{"concept": r["concept"], "label": r["label"], "level": r["level"], "values": r["values"]}
                    for r in (stitched.get(st, {}).get("rows") or []) if isinstance(r, dict)]
               for st in STATEMENTS}
    out["bytes_three"] = len(json.dumps(compact, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    out["bytes_by_statement"] = {st: len(json.dumps(v, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
                                 for st, v in compact.items()}
    secs = [f["seconds"] for f in row.get("filings", []) if f.get("seconds") is not None]
    out["seconds_total"] = round(sum(secs), 3)
    out["covered"] = all(out["latest_rows"][st] >= C1_MIN_ROWS for st in STATEMENTS) \
        and years["IncomeStatement"] >= C1_MIN_YEARS
    return out


def analyse(raw: dict) -> dict:
    rows = {s: _analyse_one(s, r) for s, r in raw["symbols"].items()}
    n = len(rows)
    covered = sum(1 for r in rows.values() if r.get("covered"))
    deep = sum(1 for r in rows.values() if r.get("years", {}).get("IncomeStatement", 0) >= C2_YEARS)
    cut_titles = sorted(s for s, r in rows.items() if r.get("cut_lines"))
    restated_titles = sorted(s for s, r in rows.items() if r.get("restated"))
    not_newest = {s: len(r["stitch_not_newest"]) for s, r in rows.items() if r.get("stitch_not_newest")}
    sized = {s: r["bytes_three"] for s, r in rows.items() if "bytes_three" in r}
    worst = max(sized.items(), key=lambda kv: kv[1]) if sized else (None, 0)
    secs = {s: r["seconds_total"] for s, r in rows.items() if "seconds_total" in r}
    slowest = max(secs.items(), key=lambda kv: kv[1]) if secs else (None, 0.0)
    lines = sum(r.get("lines", 0) for r in rows.values())
    technical = sum(r.get("technical_labels", 0) for r in rows.values())
    negated = {s: r["negated_lines"] for s, r in rows.items() if r.get("negated_lines")}
    return {
        "read_at": raw["read_at"],
        "edgartools": raw.get("edgartools"),
        "rows": rows,
        "C1_covered": f"{covered}/{n}",
        "C1_pass": covered >= C1_MIN,
        "C2_five_years": f"{deep}/{n}",
        "C2_years_income": {s: r.get("years", {}).get("IncomeStatement") for s, r in rows.items()},
        "C2_five_filings_default": deep >= C2_MIN,
        "C3_cut_titles": cut_titles,
        "C3_front_notice": len(cut_titles) >= C3_MIN_TITLES,
        "C4a_stitch_not_newest": not_newest,
        "C4a_route_stitches_itself": bool(not_newest),
        "C4b_restated_titles": restated_titles,
        "C4b_mark_restated": len(restated_titles) >= C4_MIN_TITLES,
        "C5_worst": {"symbol": worst[0], "bytes": worst[1]},
        "C5_one_call": worst[1] < C5_MAX_BYTES,
        "C6_slowest": {"symbol": slowest[0], "seconds": slowest[1]},
        "C6_median_seconds": round(statistics.median(secs.values()), 3) if secs else None,
        "C6_on_demand": slowest[1] <= C6_MAX_SECONDS,
        "C7_readable": f"{lines - technical}/{lines}",
        "C7_pass": bool(lines) and (lines - technical) / lines >= C7_MIN_SHARE,
        "C8_foreign": {s: {"form": rows[s].get("form"), "covered": rows[s].get("covered"),
                           "latest_rows": rows[s].get("latest_rows"), "error": rows[s].get("error")}
                       for s in FOREIGN if s in rows},
        "C9_negated": negated,
        "C9_serve_sign": bool(negated),
    }


SUMMARY = ("C1_covered", "C1_pass", "C2_five_years", "C2_years_income", "C2_five_filings_default",
           "C3_cut_titles", "C3_front_notice", "C4a_stitch_not_newest", "C4a_route_stitches_itself",
           "C4b_restated_titles", "C4b_mark_restated", "C5_worst", "C5_one_call", "C6_slowest",
           "C6_median_seconds", "C6_on_demand", "C7_readable", "C7_pass", "C8_foreign", "C9_negated",
           "C9_serve_sign")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args(argv)
    if args.fetch:
        if not _identity():
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit\n")
            return 3
        raw = fetch()
        if all(r.get("_error") and not r.get("filings") for r in raw["symbols"].values()):
            sys.stdout.write("SEC muette sur tout le panel : rien d'ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    if not RAW.exists():
        sys.stdout.write("gel absent : " + str(RAW) + "\n")
        return 3
    res = analyse(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for k in SUMMARY:
        sys.stdout.write(f"{k}: {json.dumps(res[k], ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
