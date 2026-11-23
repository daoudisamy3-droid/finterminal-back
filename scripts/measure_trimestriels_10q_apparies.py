"""Phase 0 de R2-0b — les trimestres 10-Q contre Yahoo, postes appariés d'avance.

Protocole : `docs/phase0/trimestriels-10q-apparies.md` (commité avant toute
lecture, `e0eb53f`). Les définitions de R2-0 sont importées de
`scripts.measure_trimestriels_10q`, jamais recopiées. Deux temps :

    python -m scripts.measure_trimestriels_10q_apparies --archive <companyfacts.zip> --yahoo   # lit, fige
    python -m scripts.measure_trimestriels_10q_apparies [--json <f>]                           # relit le figé

Seuls les membres du panel sont lus dans l'archive. Sortie 3 sans rien écrire
si l'archive, un membre, la table des CIK ou une lecture Yahoo manque.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from scripts import measure_trimestriels_10q as r20

DOCS = r20.DOCS
FROZEN = DOCS / "trimestriels-10q-apparies-brut.json"
OUT = DOCS / "trimestriels-10q-apparies.json"

#: Protocole §2 : disjoint de `r20.PANEL`.
PANEL = ("NAVN", "MSFT", "JNJ", "XOM", "PG", "HD", "CAT", "NUE", "NEE", "PLD", "VZ", "JPM")
#: Protocole §3 : le résultat d'exploitation contre la ligne « as reported »,
#: les investissements hors comparaison.
PAIRS = (
    ("revenues", "income", "Total Revenue"),
    ("net_income", "income", "Net Income"),
    ("operating_income", "income", "Total Operating Income As Reported"),
    ("pretax_income", "income", "Pretax Income"),
    ("operating_cash_flow", "cashflow", "Operating Cash Flow"),
)
#: Protocole §4.
A1_MIN_SHARE, A1_MIN_PAIRS = 0.90, 100
A2_MIN_SHARE, A2_MIN_PAIRS = 0.90, 40


class ReadError(Exception):
    """Une lecture n'a pas abouti : sortie 3, rien d'écrit."""


# ------------------------------------------------------------------ valeurs 10-Q


def scale_refused(rows: list[dict[str, Any]]) -> set[str]:
    """Fins des trimestres d'un triplet « échelle » (R2-0 §6.1) : refusés."""
    quarters = sorted(r20.dedupe(r20.strict(rows, r20.QUARTER)).values(),
                      key=lambda r: r["start"])
    refused: set[str] = set()
    for nine in r20.dedupe(r20.strict(rows, r20.NINE)).values():
        q1 = next((q for q in quarters if r20.near(q["start"], nine["start"])), None)
        q2 = q1 and next((q for q in quarters if r20.follows(q1["end"], q["start"])), None)
        q3 = q2 and next((q for q in quarters if r20.follows(q2["end"], q["start"])), None)
        if not q3 or not r20.near(q3["end"], nine["end"]):
            continue
        if r20.classify_triplet([q1, q2, q3], nine)["status"] == "scale":
            refused.update(q["end"][:10] for q in (q1, q2, q3))
    return refused


def quarter_values(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Par date de fin : déclaré, sinon calculé par cumuls ; jamais de Q4 (§3)."""
    refused = scale_refused(rows)
    values: dict[str, dict[str, Any]] = {}
    for (_, end), row in r20.dedupe(r20.strict(rows, r20.QUARTER)).items():
        if end not in refused:
            values[end] = {"value": float(row["val"]), "mode": "reported"}
    cumuls = sorted(
        list(r20.dedupe(r20.strict(rows, r20.QUARTER)).values())
        + list(r20.dedupe(r20.strict(rows, r20.HALF)).values())
        + list(r20.dedupe(r20.strict(rows, r20.NINE)).values()),
        key=lambda r: (r["start"], r["end"]),
    )
    for longer in cumuls:
        for shorter in cumuls:
            if shorter is longer or not r20.near(shorter["start"], longer["start"]):
                continue
            if not r20._in((r20._d(longer["end"]) - r20._d(shorter["end"])).days, r20.QUARTER):
                continue
            end = longer["end"][:10]
            if end not in values and end not in refused:
                values[end] = {"value": float(longer["val"]) - float(shorter["val"]),
                               "mode": "derived_ytd"}
    q4_ends = sorted(q["end"] for q in r20.fourth_quarters(rows) if "q4" in q)
    return {"values": values, "refused": sorted(refused), "q4_ends": q4_ends}


# ------------------------------------------------------------------ lecture


def panel_ciks() -> dict[str, str]:
    agent = os.environ.get("SEC_EDGAR_USER_AGENT")
    if not agent:
        raise ReadError("contact SEC absent de l'environnement")
    req = urllib.request.Request(r20.TICKERS_URL, headers={"User-Agent": agent})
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


def read_members(archive: Path, ciks: dict[str, str]) -> dict[str, Any]:
    if not archive.is_file():
        raise ReadError(f"archive absente : {archive}")
    try:
        zf = zipfile.ZipFile(archive)
    except zipfile.BadZipFile as exc:
        raise ReadError(f"pas un zip : {archive}") from exc
    out: dict[str, Any] = {}
    with zf:
        names = {Path(n).name: n for n in zf.namelist()}
        for symbol, cik in ciks.items():
            name = names.get(f"CIK{cik}.json")
            if name is None:
                raise ReadError(f"membre absent : {symbol} CIK{cik}")
            try:
                facts = json.loads(zf.read(name))
            except (ValueError, zipfile.BadZipFile, OSError) as exc:
                raise ReadError(f"membre illisible : {symbol}") from exc
            tenq = {}
            for concept, *_ in PAIRS:
                tag, rows = r20.pick_tag(facts, concept)
                tenq[concept] = {"tag": tag, **quarter_values(rows)}
            out[symbol] = {"cik": cik, "entity_name": facts.get("entityName"), "tenq": tenq,
                           "tenq_coalesced": {c: coalesced(facts, c) for c, *_ in PAIRS}}
    return out


def coalesced(facts: dict[str, Any], concept: str) -> dict[str, Any]:
    """Lecture APRÈS COUP (§6), hors critères : la chaîne coalescée par période,
    comme `xbrl_facts.concept_series` le fait pour l'annuel — le premier tag qui
    couvre une fin de trimestre la garde. La règle du §3 (un seul tag par
    concept) laissait MSFT sur `Revenues`, muet depuis 2010."""
    merged: dict[str, Any] = {"values": {}, "refused": set(), "q4_ends": set(), "tags": {}}
    for tag in r20.xbrl_facts.CONCEPTS[concept].usgaap:
        qv = quarter_values(r20.usd_rows(facts, tag))
        for end, v in qv["values"].items():
            if end not in merged["values"]:
                merged["values"][end] = v
                merged["tags"][end] = tag
        merged["refused"].update(qv["refused"])
        merged["q4_ends"].update(qv["q4_ends"])
    return {"values": merged["values"], "tags": merged["tags"],
            "refused": sorted(merged["refused"]), "q4_ends": sorted(merged["q4_ends"])}


def yahoo_panel() -> dict[str, Any]:
    import yfinance as yf

    out: dict[str, Any] = {}
    for symbol in PANEL:
        t = yf.Ticker(symbol)
        frames = {"income": t.quarterly_financials, "cashflow": t.quarterly_cashflow}
        entry: dict[str, Any] = {}
        for _, frame_name, label in PAIRS:
            df = frames[frame_name]
            if df is None or df.empty:
                raise ReadError(f"Yahoo vide : {symbol} {frame_name}")
            if label not in df.index:
                entry[label] = None
                continue
            entry[label] = {str(col)[:10]: (None if val != val else float(val))
                            for col, val in df.loc[label].items()}
        out[symbol] = entry
    return out


def read(archive: Path) -> dict[str, Any]:
    panel = read_members(archive, panel_ciks())
    yahoo = yahoo_panel()
    for symbol in PANEL:
        panel[symbol]["yahoo"] = yahoo[symbol]
    return {"read_at": date.today().isoformat(), "panel": panel}


# ------------------------------------------------------------------ verdicts


def compare(panel: dict[str, Any], key: str = "tenq") -> dict[str, Any]:
    pairs: list[dict[str, Any]] = []
    info: Counter[str] = Counter()
    for symbol, entry in sorted(panel.items()):
        for concept, _, label in PAIRS:
            yseries = (entry.get("yahoo") or {}).get(label)
            if yseries is None:
                info["yahoo_line_absent"] += 1
                continue
            tenq = entry[key][concept]
            for ydate, yval in sorted(yseries.items()):
                if yval is None:
                    continue
                match = [e for e in tenq["values"] if r20.near(e, ydate, r20.MATCH_DAYS)]
                if not match:
                    if any(r20.near(e, ydate, r20.MATCH_DAYS) for e in tenq["refused"]):
                        info["scale_refused"] += 1
                    elif any(r20.near(e, ydate, r20.MATCH_DAYS) for e in tenq["q4_ends"]):
                        info["q4_excluded"] += 1
                    else:
                        info["no_tenq"] += 1
                    continue
                q = tenq["values"][match[0]]
                pairs.append({
                    "symbol": symbol, "concept": concept, "end": ydate,
                    "tenq": q["value"], "mode": q["mode"], "yahoo": yval,
                    "concordant": r20.concordant(q["value"], yval),
                    "scale": r20.scale(q["value"], yval),
                })
    return {"pairs": pairs, "info": dict(info)}


def _share(pairs: list[dict[str, Any]], mode: str) -> tuple[int, int]:
    sel = [p for p in pairs if p["mode"] == mode]
    return sum(p["concordant"] for p in sel), len(sel)


def summarize(frozen: dict[str, Any]) -> dict[str, Any]:
    comp = compare(frozen["panel"])
    pairs = comp["pairs"]
    ok1, n1 = _share(pairs, "reported")
    ok2, n2 = _share(pairs, "derived_ytd")
    n_scale = sum(p["scale"] for p in pairs)
    verdicts = {
        "A1": None if n1 < A1_MIN_PAIRS else ok1 / n1 >= A1_MIN_SHARE,
        "A2": None if n2 < A2_MIN_PAIRS else ok2 / n2 >= A2_MIN_SHARE,
        "A3": n_scale == 0,
    }
    by_cell: dict[str, Counter[str]] = {}
    for p in pairs:
        key = f"{p['symbol']}.{p['concept']}.{p['mode']}"
        by_cell.setdefault(key, Counter())["ok" if p["concordant"] else "ko"] += 1
    after = None
    if all("tenq_coalesced" in e for e in frozen["panel"].values()):
        cpairs = compare(frozen["panel"], "tenq_coalesced")
        okr, nr = _share(cpairs["pairs"], "reported")
        okd, nd = _share(cpairs["pairs"], "derived_ytd")
        after = {
            "note": "lu apres coup, hors criteres (section 6)",
            "reported": {"concordant": okr, "pairs": nr},
            "derived_ytd": {"concordant": okd, "pairs": nd},
            "scale_pairs": sum(p["scale"] for p in cpairs["pairs"]),
            "info": cpairs["info"],
            "divergent": [p for p in cpairs["pairs"] if not p["concordant"]],
        }
    return {
        "read_at": frozen["read_at"],
        "panel": list(PANEL),
        "coalesced_after_the_fact": after,
        "tags": {s: {c: e["tenq"][c]["tag"] for c, *_ in PAIRS}
                 for s, e in sorted(frozen["panel"].items())},
        "reported": {"concordant": ok1, "pairs": n1, "share": ok1 / n1 if n1 else None},
        "derived_ytd": {"concordant": ok2, "pairs": n2, "share": ok2 / n2 if n2 else None},
        "scale_pairs": n_scale,
        "info": comp["info"],
        "by_cell": {k: dict(v) for k, v in sorted(by_cell.items())},
        "divergent": [p for p in pairs if not p["concordant"]],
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
        if not args.yahoo:
            sys.stderr.write("--archive exige --yahoo : la mesure est une comparaison\n")
            return 2
        try:
            frozen = read(args.archive)
        except ReadError as exc:
            sys.stderr.write(f"lecture impossible, rien d'ecrit : {exc}\n")
            return 3
        args.json.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n",
                             encoding="utf-8")
    if not args.json.is_file():
        sys.stderr.write(f"gel absent : {args.json}\n")
        return 3
    summary = summarize(json.loads(args.json.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: summary[k] for k in
                                 ("reported", "derived_ytd", "scale_pairs", "info", "verdicts")},
                                ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
