"""Phase 0 de R2 — les trimestres américains lus dans les 10-Q, filtre strict.

Protocole : `docs/phase0/trimestriels-10q.md` (commité avant toute lecture,
`d2fab1d`). Deux temps :

    python -m scripts.measure_trimestriels_10q --archive <companyfacts.zip> --yahoo   # lit, fige
    python -m scripts.measure_trimestriels_10q [--json <f>]                           # relit le figé

L'archive est celle que la SEC publie, lue hors réseau. `--yahoo` lit en plus
`company_tickers.json` à la SEC (contact déclaré pris dans l'environnement,
jamais imprimé) et les trimestres de Yahoo pour le panel du §3. Sortie 3 sans
rien écrire si l'archive manque ou si une lecture réseau échoue : une archive
absente ne doit jamais se lire « aucune échelle fausse ».
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Iterator

from app.services import xbrl_facts

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
#: Compressé : 13,4 Mo en clair (5 997 émetteurs), 0,97 Mo ainsi.
FROZEN = DOCS / "trimestriels-10q-brut.json.gz"
OUT = DOCS / "trimestriels-10q.json"

#: Protocole §2.
STRICT_FORMS = frozenset({"10-Q", "10-Q/A"})
TENK_FORMS = frozenset({"10-K", "10-K/A", "10-KT", "10-KT/A"})
QUARTER = (80, 100)
HALF = (170, 195)
NINE = (260, 285)
YEAR = (350, 400)
SAME_DAY = 3
REL_TOL = 0.01
ABS_TOL = 1.0
SCALE_BANDS = ((900.0, 1100.0), (1 / 1100.0, 1 / 900.0))
RECENT_FILED = "2025-01-01"
CONCEPTS = tuple(
    name for name, c in xbrl_facts.CONCEPTS.items()
    if c.period_type == xbrl_facts.DURATION and c.kind == xbrl_facts.MONETARY
)
#: Protocole §3, M5.
PANEL = ("EOG", "CRWD", "TMDX", "TTAN", "KEX", "RS", "MPWR", "ARDX")
YAHOO_PAIRS = (
    ("revenues", "income", "Total Revenue", 1),
    ("net_income", "income", "Net Income", 1),
    ("operating_income", "income", "Operating Income", 1),
    ("pretax_income", "income", "Pretax Income", 1),
    ("operating_cash_flow", "cashflow", "Operating Cash Flow", 1),
    ("capex", "cashflow", "Capital Expenditure", -1),
)
MATCH_DAYS = 7
#: Protocole §4.
C1_MAX_SHARE = 0.01
C2_MIN_SHARE = 0.95
C3_MIN_SHARE = 0.95
C3_MIN_WITNESSES = 200
C4_SYMBOL, C4_END = "EOG", "2026-06-30"
C4_CONCEPTS = ("revenues", "net_income", "operating_cash_flow")
C5_MIN_SHARE = 0.90
C5_MIN_PAIRS = 100

_MEMBER_RE = re.compile(r"^(?:.*/)?CIK(\d{10})\.json$")
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"


class ReadError(Exception):
    """Une lecture n'a pas abouti : sortie 3, rien d'écrit."""


# ------------------------------------------------------------------ primitives


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


def days(row: dict[str, Any]) -> int | None:
    if not row.get("start") or not row.get("end"):
        return None
    return (_d(row["end"]) - _d(row["start"])).days


def _in(n: int | None, band: tuple[int, int]) -> bool:
    return n is not None and band[0] <= n <= band[1]


def near(a: str, b: str, tol: int = SAME_DAY) -> bool:
    return abs((_d(a) - _d(b)).days) <= tol


def follows(prev_end: str, start: str) -> bool:
    """Contigu : `start` suit `prev_end` de 0 à 3 jours (§2)."""
    return 0 <= (_d(start) - _d(prev_end)).days <= SAME_DAY


def concordant(a: float, b: float) -> bool:
    diff = abs(a - b)
    return diff <= ABS_TOL or diff <= REL_TOL * max(abs(a), abs(b))


def scale(a: float, b: float) -> bool:
    if a == 0 or b == 0:
        return False
    r = abs(a / b)
    return any(lo <= r <= hi for lo, hi in SCALE_BANDS)


def _form(row: dict[str, Any]) -> str:
    return str(row.get("form") or "").strip().upper()


def dedupe(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    """Par (start, end), le dépôt le plus récent (`filed`, puis `accn`)."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (row["start"][:10], row["end"][:10])
        cur = out.get(key)
        if cur is None or (str(row.get("filed")), str(row.get("accn"))) > (
            str(cur.get("filed")), str(cur.get("accn"))
        ):
            out[key] = row
    return out


def _numeric(rows: list[Any]) -> list[dict[str, Any]]:
    out = []
    for row in rows or []:
        if not isinstance(row, dict) or not row.get("start") or not row.get("end"):
            continue
        val = row.get("val")
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            continue
        out.append(row)
    return out


def usd_rows(facts: dict[str, Any], tag: str) -> list[dict[str, Any]]:
    node = ((facts.get("facts") or {}).get(xbrl_facts.USGAAP) or {}).get(tag) or {}
    return _numeric((node.get("units") or {}).get("USD") or [])


def strict(rows: list[dict[str, Any]], band: tuple[int, int]) -> list[dict[str, Any]]:
    return [r for r in rows if _form(r) in STRICT_FORMS and _in(days(r), band)]


def pick_tag(facts: dict[str, Any], concept: str) -> tuple[str | None, list[dict[str, Any]]]:
    """Le premier tag de la chaîne us-gaap qui porte un trimestre strict (§2)."""
    for tag in xbrl_facts.CONCEPTS[concept].usgaap:
        rows = usd_rows(facts, tag)
        if strict(rows, QUARTER):
            return tag, rows
    return None, []


# ------------------------------------------------------------------ mesures


def triplets(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """M2 : chaque neuf-mois strict avec ses trois trimestres stricts contigus."""
    quarters = sorted(dedupe(strict(rows, QUARTER)).values(), key=lambda r: r["start"])
    out = []
    for nine in dedupe(strict(rows, NINE)).values():
        q1 = next((q for q in quarters if near(q["start"], nine["start"])), None)
        if q1 is None:
            continue
        q2 = next((q for q in quarters if follows(q1["end"], q["start"])), None)
        if q2 is None:
            continue
        q3 = next((q for q in quarters if follows(q2["end"], q["start"])), None)
        if q3 is None or not near(q3["end"], nine["end"]):
            continue
        out.append(classify_triplet([q1, q2, q3], nine))
    return out


def classify_triplet(qs: list[dict[str, Any]], nine: dict[str, Any]) -> dict[str, Any]:
    vals = [float(q["val"]) for q in qs]
    n = float(nine["val"])
    status = "concordant" if concordant(sum(vals), n) else "divergent"
    for i in range(3):
        implied = n - sum(v for j, v in enumerate(vals) if j != i)
        if scale(vals[i], implied):
            status = "scale"
            break
    return {
        "end": nine["end"][:10],
        "quarters": vals,
        "nine": n,
        "status": status,
        "accn": [q.get("accn") for q in qs] + [nine.get("accn")],
    }


def outside_filter(rows: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """M3 : trimestres hors 10-Q, par formulaire, et ceux à une échelle du 10-Q."""
    kept = dedupe(strict(rows, QUARTER))
    out: dict[str, dict[str, int]] = {}
    for row in rows:
        form = _form(row)
        if form in STRICT_FORMS or not _in(days(row), QUARTER):
            continue
        entry = out.setdefault(form or "?", {"facts": 0, "overlap": 0, "scale": 0})
        entry["facts"] += 1
        ref = kept.get((row["start"][:10], row["end"][:10]))
        if ref is not None:
            entry["overlap"] += 1
            if scale(float(row["val"]), float(ref["val"])):
                entry["scale"] += 1
    return out


def annual_rows(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    return dedupe([
        r for r in rows
        if _form(r) in xbrl_facts.ANNUAL_REPORT_FORMS and _in(days(r), YEAR)
    ])


def fourth_quarters(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """M4 : Q4 = année (10-K) − neuf mois (10-Q), et son témoin 10-K s'il existe."""
    nines = list(dedupe(strict(rows, NINE)).values())
    witnesses = [r for r in rows if _form(r) in TENK_FORMS and _in(days(r), QUARTER)]
    out = []
    for year in annual_rows(rows).values():
        nine = next((n for n in nines if near(n["start"], year["start"])), None)
        if nine is None:
            out.append({"end": year["end"][:10], "status": "no_nine_months"})
            continue
        rest = (_d(year["end"]) - _d(nine["end"])).days
        if not _in(rest, QUARTER):
            out.append({"end": year["end"][:10], "status": "rest_not_a_quarter"})
            continue
        q4 = float(year["val"]) - float(nine["val"])
        wit = [
            w for w in witnesses
            if follows(nine["end"], w["start"]) and near(w["end"], year["end"])
        ]
        entry: dict[str, Any] = {"end": year["end"][:10], "q4": q4, "status": "no_witness"}
        if wit:
            w = max(wit, key=lambda r: (str(r.get("filed")), str(r.get("accn"))))
            entry["witness"] = float(w["val"])
            entry["status"] = "concordant" if concordant(q4, float(w["val"])) else "divergent"
        out.append(entry)
    return out


def quarter_values(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """M5 : par date de fin, la valeur 10-Q d'un trimestre et son mode (§3)."""
    out: dict[str, dict[str, Any]] = {}
    for (_, end), row in dedupe(strict(rows, QUARTER)).items():
        out[end] = {"value": float(row["val"]), "mode": "reported"}
    cumuls = sorted(
        list(dedupe(strict(rows, QUARTER)).values())
        + list(dedupe(strict(rows, HALF)).values())
        + list(dedupe(strict(rows, NINE)).values()),
        key=lambda r: (r["start"], r["end"]),
    )
    for longer in cumuls:
        for shorter in cumuls:
            if shorter is longer or not near(shorter["start"], longer["start"]):
                continue
            span = (_d(longer["end"]) - _d(shorter["end"])).days
            if not _in(span, QUARTER):
                continue
            end = longer["end"][:10]
            if end not in out:
                out[end] = {
                    "value": float(longer["val"]) - float(shorter["val"]),
                    "mode": "derived_ytd",
                }
    for q4 in fourth_quarters(rows):
        if "q4" in q4 and q4["end"] not in out:
            out[q4["end"]] = {"value": q4["q4"], "mode": "derived_q4"}
    return out


def last_four_contiguous(rows: list[dict[str, Any]]) -> bool:
    """M1 : les quatre derniers trimestres stricts directs sont contigus."""
    qs = sorted(dedupe(strict(rows, QUARTER)).values(), key=lambda r: r["end"])
    if len(qs) < 4:
        return False
    last = qs[-1]
    chain = [last]
    for _ in range(3):
        prev = next((q for q in qs if follows(q["end"], chain[-1]["start"])), None)
        if prev is None:
            return False
        chain.append(prev)
    return True


def measure_entity(facts: dict[str, Any]) -> dict[str, Any] | None:
    """Les comptes d'un émetteur ; `None` hors univers (§2)."""
    taxonomy, currency = xbrl_facts.profile(facts)
    if taxonomy != xbrl_facts.USGAAP or currency != "USD":
        return None
    out: dict[str, Any] = {"concepts": {}}
    recent = False
    for concept in CONCEPTS:
        tag, rows = pick_tag(facts, concept)
        if tag is None:
            continue
        if any(str(r.get("filed") or "") >= RECENT_FILED for r in strict(rows, QUARTER)):
            recent = True
        trip = triplets(rows)
        q4 = fourth_quarters(rows)
        entry = {
            "tag": tag,
            "triplets": dict(Counter(t["status"] for t in trip)),
            "q4": dict(Counter(q["status"] for q in q4)),
            "outside": outside_filter(rows),
        }
        bad = [t for t in trip if t["status"] != "concordant"]
        if bad:
            entry["triplets_detail"] = bad
        bad4 = [q for q in q4 if q["status"] == "divergent"]
        if bad4:
            entry["q4_detail"] = bad4
        if concept in ("revenues", "net_income"):
            entry["last_four"] = last_four_contiguous(rows)
        out["concepts"][concept] = entry
    if not recent:
        return None
    return out


# ------------------------------------------------------------------ lecture


def iter_archive(path: Path) -> Iterator[tuple[str, dict[str, Any] | None]]:
    if not path.is_file():
        raise ReadError(f"archive absente : {path}")
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ReadError(f"pas un zip : {path}") from exc
    with zf:
        members = [(m, _MEMBER_RE.match(m)) for m in zf.namelist()]
        members = [(m, mt.group(1)) for m, mt in members if mt]
        if not members:
            raise ReadError(f"aucun membre CIK*.json : {path}")
        for name, cik in members:
            try:
                payload = json.loads(zf.read(name))
            except (ValueError, zipfile.BadZipFile, OSError):
                yield cik, None
                continue
            yield cik, payload if isinstance(payload, dict) else None


def panel_ciks() -> dict[str, str]:
    agent = os.environ.get("SEC_EDGAR_USER_AGENT")
    if not agent:
        raise ReadError("contact SEC absent de l'environnement")
    req = urllib.request.Request(TICKERS_URL, headers={"User-Agent": agent})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            table = json.loads(resp.read())
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ReadError(f"company_tickers.json illisible : {type(exc).__name__}") from exc
    by_ticker = {str(v["ticker"]).upper(): str(v["cik_str"]).zfill(10) for v in table.values()}
    missing = [s for s in PANEL if s not in by_ticker]
    if missing:
        raise ReadError(f"tickers sans CIK : {missing}")
    return {s: by_ticker[s] for s in PANEL}


def yahoo_panel() -> dict[str, Any]:
    import yfinance as yf

    out: dict[str, Any] = {}
    for symbol in PANEL:
        t = yf.Ticker(symbol)
        frames = {"income": t.quarterly_financials, "cashflow": t.quarterly_cashflow}
        entry: dict[str, Any] = {}
        for _, frame_name, label, _ in YAHOO_PAIRS:
            df = frames[frame_name]
            if df is None or df.empty:
                raise ReadError(f"Yahoo vide : {symbol} {frame_name}")
            if label not in df.index:
                entry[label] = None
                continue
            series = {}
            for col, val in df.loc[label].items():
                series[str(col)[:10]] = None if val != val else float(val)
            entry[label] = series
        out[symbol] = entry
    return out


def read(archive: Path, with_yahoo: bool) -> dict[str, Any]:
    ciks = panel_ciks() if with_yahoo else {}
    wanted = {c: s for s, c in ciks.items()}
    entities: dict[str, Any] = {}
    panel: dict[str, Any] = {}
    unreadable = 0
    members = 0
    for cik, facts in iter_archive(archive):
        members += 1
        if facts is None:
            unreadable += 1
            continue
        measured = measure_entity(facts)
        if measured is not None:
            entities[cik] = measured
        if cik in wanted:
            panel[wanted[cik]] = {
                "cik": cik,
                "entity_name": facts.get("entityName"),
                "tenq": {
                    concept: quarter_values(pick_tag(facts, concept)[1])
                    for concept, *_ in YAHOO_PAIRS
                },
            }
    if with_yahoo:
        lost = [s for s in PANEL if s not in panel]
        if lost:
            raise ReadError(f"panel absent de l'archive : {lost}")
        yahoo = yahoo_panel()
        for s in PANEL:
            panel[s]["yahoo"] = yahoo[s]
    return {
        "read_at": date.today().isoformat(),
        "archive": {"members": members, "unreadable": unreadable},
        "entities": entities,
        "panel": panel,
    }


# ------------------------------------------------------------------ verdicts


def compare_panel(panel: dict[str, Any]) -> dict[str, Any]:
    pairs = []
    for symbol, entry in sorted(panel.items()):
        for concept, _, label, sign in YAHOO_PAIRS:
            yseries = (entry.get("yahoo") or {}).get(label) or {}
            tenq = entry["tenq"].get(concept) or {}
            for ydate, yval in sorted(yseries.items()):
                if yval is None:
                    continue
                match = [e for e in tenq if near(e, ydate, MATCH_DAYS)]
                if not match:
                    continue
                q = tenq[match[0]]
                yv = sign * yval
                pairs.append({
                    "symbol": symbol, "concept": concept, "end": ydate,
                    "tenq": q["value"], "mode": q["mode"], "yahoo": yv,
                    "concordant": concordant(q["value"], yv),
                })
    by_mode: dict[str, Counter[str]] = {}
    for p in pairs:
        by_mode.setdefault(p["mode"], Counter())["concordant" if p["concordant"] else "divergent"] += 1
    return {"pairs": pairs, "by_mode": {k: dict(v) for k, v in by_mode.items()}}


def c4(panel: dict[str, Any]) -> dict[str, Any]:
    tenq = panel.get(C4_SYMBOL, {}).get("tenq", {})
    found = {}
    for concept in C4_CONCEPTS:
        series = tenq.get(concept) or {}
        hit = [e for e in series if near(e, C4_END, MATCH_DAYS)]
        found[concept] = series[hit[0]] if hit else None
    yahoo = panel.get(C4_SYMBOL, {}).get("yahoo", {})
    yahoo_at = {
        label: (yahoo.get(label) or {}).get(C4_END)
        for _, _, label, _ in YAHOO_PAIRS
    }
    return {
        "found": found,
        "yahoo_at_end": yahoo_at,
        "passes": all(v is not None for v in found.values()),
    }


def summarize(frozen: dict[str, Any]) -> dict[str, Any]:
    entities = frozen["entities"]
    trip = Counter()
    q4 = Counter()
    outside: dict[str, Counter[str]] = {}
    with_triplet = 0
    with_scale: list[str] = []
    m1_both = 0
    for cik, ent in entities.items():
        has_trip = False
        has_scale = False
        rev = ent["concepts"].get("revenues", {}).get("last_four", False)
        ni = ent["concepts"].get("net_income", {}).get("last_four", False)
        m1_both += bool(rev and ni)
        for c in ent["concepts"].values():
            trip.update(c["triplets"])
            q4.update(c["q4"])
            has_trip |= sum(c["triplets"].values()) > 0
            has_scale |= c["triplets"].get("scale", 0) > 0
            for form, counts in c["outside"].items():
                outside.setdefault(form, Counter()).update(counts)
        with_triplet += has_trip
        if has_scale:
            with_scale.append(cik)
    n_trip = sum(trip.values())
    witnessed = q4["concordant"] + q4["divergent"]
    comp = compare_panel(frozen.get("panel") or {})
    n_pairs = len(comp["pairs"])
    ok_pairs = sum(p["concordant"] for p in comp["pairs"])
    c1_share = len(with_scale) / with_triplet if with_triplet else None
    c2_share = trip["concordant"] / n_trip if n_trip else None
    c3_share = q4["concordant"] / witnessed if witnessed else None
    c5_share = ok_pairs / n_pairs if n_pairs else None
    c4_res = c4(frozen.get("panel") or {})
    verdicts = {
        "C1": c1_share is not None and c1_share <= C1_MAX_SHARE,
        "C2": c2_share is not None and c2_share >= C2_MIN_SHARE,
        "C3": (None if witnessed < C3_MIN_WITNESSES
               else c3_share >= C3_MIN_SHARE),
        "C4": c4_res["passes"],
        "C5": n_pairs >= C5_MIN_PAIRS and c5_share >= C5_MIN_SHARE,
    }
    top_outside = sorted(outside.items(), key=lambda kv: -kv[1]["facts"])
    return {
        "read_at": frozen["read_at"],
        "archive": frozen["archive"],
        "universe": len(entities),
        "m1_last_four_revenues_and_net_income": m1_both,
        "m2": {"triplets": dict(trip), "entities_with_triplet": with_triplet,
               "entities_with_scale": len(with_scale), "scale_ciks": sorted(with_scale)},
        "m3_outside_filter": {k: dict(v) for k, v in top_outside},
        "m4": dict(q4),
        "m5": {"pairs": n_pairs, "concordant": ok_pairs, "by_mode": comp["by_mode"],
               "divergent": [p for p in comp["pairs"] if not p["concordant"]]},
        "c4": c4_res,
        "shares": {"C1": c1_share, "C2": c2_share, "C3": c3_share, "C5": c5_share},
        "verdicts": verdicts,
    }


# ------------------------------------------------------------------ CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--yahoo", action="store_true")
    parser.add_argument("--json", type=Path, default=FROZEN)
    args = parser.parse_args(argv)
    if args.archive:
        try:
            frozen = read(args.archive, args.yahoo)
        except ReadError as exc:
            sys.stderr.write(f"lecture impossible, rien d'ecrit : {exc}\n")
            return 3
        args.json.write_bytes(gzip.compress(
            json.dumps(frozen, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            mtime=0))
    if not args.json.is_file():
        sys.stderr.write(f"gel absent : {args.json}\n")
        return 3
    summary = summarize(json.loads(gzip.decompress(args.json.read_bytes())))
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: summary[k] for k in ("universe", "shares", "verdicts")},
                                ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
