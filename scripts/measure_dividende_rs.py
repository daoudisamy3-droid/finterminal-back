"""Phase 0 de la dette D14 — le dividende de RS après 2014.

Protocole : `docs/phase0/dividende-rs.md` (commité avant toute lecture). Deux
temps :

    python -m scripts.measure_dividende_rs --fetch     # réseau SEC, fige
    python -m scripts.measure_dividende_rs [--json <f>]  # relit le figé

`--fetch` exige `SEC_EDGAR_USER_AGENT` (politique SEC) et sort en 3 sans rien
écrire si la variable manque ou si la SEC ne répond pas en 200 : un refus
réseau ne doit jamais se lire « aucun dividende ». La mesure, elle, ne touche
ni réseau ni base et se rejoue au bit près sur le fichier figé.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from app.services import xbrl_facts

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "dividende-rs-brut.json"
OUT = DOCS / "dividende-rs.json"

#: Protocole §1 — CIK servi par `ticker_shareholder_returns("RS")` le 2026-11-16.
CIK = "0000861884"
URL = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json"
#: Protocole §1 — la série servie, relue au MCP le 2026-11-16 (2008-2014 : 2013
#: et 2014 seuls recopiés, les deux que le tableau du §1 cite).
SERVED = {2013: 96_900_000.0, 2014: 108_700_000.0}
#: Protocole §4.
WINDOW = tuple(range(2015, 2026))
K1_MIN_YEARS = 9
K2_SERVED_TOL = 0.005
K2_DECLARED_TOL = 0.05
K2_DECLARED_MIN_YEARS = 8
DECLARED_TAGS = ("DividendsCommonStockCash", "DividendsCommonStock")
TAXONOMIES = (xbrl_facts.USGAAP, xbrl_facts.IFRS)


def chain_tags() -> tuple[str, ...]:
    """La chaîne `us-gaap` de `dividends_paid`, lue dans l'application."""
    return xbrl_facts.CONCEPTS["dividends_paid"].chain(xbrl_facts.USGAAP)


def _span_days(row: dict[str, Any]) -> int | None:
    try:
        return (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days
    except (KeyError, TypeError, ValueError):
        return None


def _raw_after_2014(node: dict[str, Any]) -> dict[str, Any]:
    """Protocole §3.4 : les lignes brutes datées de 2015+, toutes formes."""
    rows = [r for rows in (node.get("units") or {}).values() for r in rows or ()
            if str(r.get("end") or "")[:4] >= "2015"]
    spans = Counter("instant" if not r.get("start") else
                    ("annual" if 350 <= (_span_days(r) or 0) <= 400 else "other")
                    for r in rows)
    return {"rows": len(rows), "by_form": dict(Counter(str(r.get("form")) for r in rows)),
            "by_span": dict(spans)}


def freeze(facts: dict[str, Any]) -> dict[str, Any]:
    """Protocole §3 : les seuls concepts « Dividend », séries annuelles USD."""
    chain = set(chain_tags())
    concepts = []
    for taxonomy in TAXONOMIES:
        tax = (facts.get("facts") or {}).get(taxonomy) or {}
        for tag in sorted(tax):
            if "dividend" not in tag.lower():
                continue
            node = tax[tag]
            series, skipped = xbrl_facts.series_for_tag(
                tax, tag, xbrl_facts.DURATION, "USD", taxonomy, xbrl_facts.MONETARY)
            rec: dict[str, Any] = {
                "taxonomy": taxonomy, "tag": tag,
                "label": node.get("label"), "description": node.get("description"),
                "units": sorted((node.get("units") or {}).keys()),
                "series": {str(y): {k: v[k] for k in ("value", "end", "filed", "form")}
                           for y, v in sorted(series.items())},
                "skipped_unit": skipped.unit, "skipped_currency": skipped.currency,
            }
            if taxonomy == xbrl_facts.USGAAP and tag in chain:
                rec["raw_after_2014"] = _raw_after_2014(node)
            concepts.append(rec)
    return {"cik": CIK, "entity_name": facts.get("entityName"), "url": URL,
            "chain": list(chain_tags()), "concepts": concepts}


# ------------------------------------------------------------------ mesure


def _years(rec: dict[str, Any]) -> dict[int, float]:
    return {int(y): v["value"] for y, v in rec["series"].items()}


def _gap(a: float, b: float) -> float | None:
    return None if b == 0 else abs(a - b) / abs(b)


def _k2(rec: dict[str, Any], declared: dict[int, float] | None) -> dict[str, Any]:
    years = _years(rec)
    common = sorted(set(years) & set(SERVED))
    if common:
        gaps = {y: _gap(years[y], SERVED[y]) for y in common}
        ok = all(g is not None and g <= K2_SERVED_TOL for g in gaps.values())
        return {"basis": "served_series", "gaps": gaps, "holds": ok}
    if not declared:
        return {"basis": None, "gaps": {}, "holds": False}
    both = [y for y in WINDOW if y in years and y in declared]
    gaps = {y: _gap(years[y], declared[y]) for y in both}
    within = sum(1 for g in gaps.values() if g is not None and g <= K2_DECLARED_TOL)
    return {"basis": "declared_dividend", "gaps": gaps, "within": within,
            "holds": within >= K2_DECLARED_MIN_YEARS}


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    concepts = frozen["concepts"]
    chain = set(frozen["chain"])
    per = []
    for rec in concepts:
        years = _years(rec)
        per.append({"taxonomy": rec["taxonomy"], "tag": rec["tag"],
                    "years": sorted(years),
                    "window_years": sum(1 for y in WINDOW if y in years),
                    "in_chain": rec["tag"] in chain and rec["taxonomy"] == xbrl_facts.USGAAP})
    chain_recs = [r for r in concepts if r["taxonomy"] == xbrl_facts.USGAAP and r["tag"] in chain]
    chain_window = any(any(y in _years(r) for y in WINDOW) for r in chain_recs)
    chain_raw = sum((r.get("raw_after_2014") or {}).get("rows", 0) for r in chain_recs)

    declared = None
    by_tag = {r["tag"]: r for r in concepts if r["taxonomy"] == xbrl_facts.USGAAP}
    for tag in DECLARED_TAGS:
        if tag in by_tag and any(y in _years(by_tag[tag]) for y in WINDOW):
            declared = {"tag": tag, "years": _years(by_tag[tag])}
            break

    candidates = []
    for rec in concepts:
        if not rec["tag"].startswith("Payments") or (
                rec["tag"] in chain and rec["taxonomy"] == xbrl_facts.USGAAP):
            continue
        n = sum(1 for y in WINDOW if y in _years(rec))
        if n < K1_MIN_YEARS:
            continue
        candidates.append({"taxonomy": rec["taxonomy"], "tag": rec["tag"], "window_years": n,
                           "k2": _k2(rec, declared["years"] if declared else None)})

    if chain_window:
        verdict = "chain_already_covers"
    elif chain_raw:
        verdict = "chain_rows_filtered_out"
    elif any(c["k2"]["holds"] for c in candidates):
        verdict = "add_tag"
    elif candidates:
        verdict = "candidate_does_not_chain"
    elif declared and sum(1 for y in WINDOW if y in declared["years"]) >= K1_MIN_YEARS:
        verdict = "declared_only"
    else:
        verdict = "none"
    chosen = next((c["tag"] for c in candidates if c["k2"]["holds"]), None)
    return {
        "cik": frozen["cik"], "entity_name": frozen.get("entity_name"),
        "concepts": per, "chain_window_served": chain_window, "chain_raw_rows_2015_plus": chain_raw,
        "declared": {"tag": declared["tag"]} if declared else None,
        "candidates": candidates,
        "verdict": verdict, "tag_to_add": chosen if verdict == "add_tag" else None,
    }


# ------------------------------------------------------------------ lecture


def fetch(agent: str) -> tuple[int, dict[str, Any] | None]:
    import httpx

    try:
        resp = httpx.get(URL, headers={"User-Agent": agent}, timeout=60)
    except httpx.HTTPError as exc:
        sys.stdout.write(f"SEC injoignable : {type(exc).__name__}\n")
        return 3, None
    if resp.status_code != 200:
        sys.stdout.write(f"SEC en {resp.status_code} : rien n'est ecrit\n")
        return 3, None
    return 0, freeze(resp.json())


# ------------------------------------------------- §7 : les rapports annuels
#
# Verdict du 2026-11-22 : `chain_rows_filtered_out`, 91 lignes 2015+ sur la
# chaîne, toutes en 10-Q, aucune annuelle. Les companyfacts ne servent que les
# taxonomies standard : un tag propre à l'émetteur y est absent par
# construction. Cette lecture va donc dans l'instance XBRL de chaque 10-K.

FROZEN_10K = DOCS / "dividende-rs-10k.json"
ARCHIVES = "https://www.sec.gov/Archives/edgar/data/861884/"
SUBMISSIONS = f"https://data.sec.gov/submissions/CIK{CIK}.json"
_CONTEXT = re.compile(r"<(?:xbrli:)?context\b[^>]*\bid=\"([^\"]+)\"[^>]*>(.*?)</(?:xbrli:)?context>", re.S)
_FACT = re.compile(r"<([\w-]+):(\w*Dividend\w*)\b([^>]*)>([^<]*)</\1:\2>", re.I)


def _annual_contexts(xml: str) -> dict[str, tuple[str, str]]:
    """Contextes d'une durée de 350 à 400 jours SANS dimension : la même règle
    que `series_for_tag`, qui ne garde que l'annuel."""
    out = {}
    for cid, body in _CONTEXT.findall(xml):
        if "segment" in body or "scenario" in body:
            continue
        s = re.search(r"startDate>([\d-]+)<", body)
        e = re.search(r"endDate>([\d-]+)<", body)
        if s and e and 350 <= (date.fromisoformat(e[1]) - date.fromisoformat(s[1])).days <= 400:
            out[cid] = (s[1], e[1])
    return out


def instance_dividends(xml: str) -> dict[str, dict[str, Any]]:
    """Tous les faits « Dividend » d'une instance : nombre, et valeurs annuelles
    sans dimension par date de fin."""
    ctx = _annual_contexts(xml)
    out: dict[str, dict[str, Any]] = {}
    for prefix, name, attrs, value in _FACT.findall(xml):
        rec = out.setdefault(f"{prefix}:{name}", {"facts": 0, "annual": {}})
        rec["facts"] += 1
        ref = re.search(r"contextRef=\"([^\"]+)\"", attrs)
        if ref and ref[1] in ctx and value.strip():
            rec["annual"][ctx[ref[1]][1]] = float(value)
    return out


def fetch_10k(agent: str) -> tuple[int, dict[str, Any] | None]:
    import httpx

    h = {"User-Agent": agent}
    try:
        sub = httpx.get(SUBMISSIONS, headers=h, timeout=60)
        if sub.status_code != 200:
            sys.stdout.write(f"SEC en {sub.status_code} : rien n'est ecrit\n")
            return 3, None
        rec = sub.json()["filings"]["recent"]
        filings = []
        for i, form in enumerate(rec["form"]):
            if form != "10-K" or rec["filingDate"][i] < "2016":
                continue
            acc = rec["accessionNumber"][i]
            base = ARCHIVES + acc.replace("-", "") + "/"
            idx = httpx.get(base + "index.json", headers=h, timeout=60)
            if idx.status_code != 200:
                sys.stdout.write(f"SEC en {idx.status_code} sur {acc} : rien n'est ecrit\n")
                return 3, None
            names = [it["name"] for it in idx.json()["directory"]["item"]]
            inst = next((n for n in names if n.endswith("_htm.xml")), None) or next(
                (n for n in names if n.endswith(".xml") and not re.search(
                    r"_(cal|def|lab|pre)\.xml$|FilingSummary", n)), None)
            entry: dict[str, Any] = {"accession": acc, "filed": rec["filingDate"][i],
                                     "instance": inst, "tags": None}
            if inst:
                x = httpx.get(base + inst, headers=h, timeout=120)
                if x.status_code != 200:
                    sys.stdout.write(f"SEC en {x.status_code} sur {inst} : rien n'est ecrit\n")
                    return 3, None
                entry["tags"] = instance_dividends(x.text)
            filings.append(entry)
    except httpx.HTTPError as exc:
        sys.stdout.write(f"SEC injoignable : {type(exc).__name__}\n")
        return 3, None
    return 0, {"cik": CIK, "filings": filings}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit la SEC et fige (exige SEC_EDGAR_USER_AGENT)")
    ap.add_argument("--fetch-10k", action="store_true",
                    help="lit les instances XBRL des 10-K depuis 2016 et fige (§7)")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch_10k:
        from dotenv import load_dotenv

        load_dotenv()
        agent = os.environ.get("SEC_EDGAR_USER_AGENT")
        if not agent:
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
            return 3
        code, frozen = fetch_10k(agent)
        if code:
            return code
        FROZEN_10K.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"fige : {len(frozen['filings'])} rapports annuels\n")
        return 0
    if args.fetch:
        from dotenv import load_dotenv

        load_dotenv()
        agent = os.environ.get("SEC_EDGAR_USER_AGENT")
        if not agent:
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
            return 3
        code, frozen = fetch(agent)
        if code:
            return code
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"fige : {len(frozen['concepts'])} concepts Dividend\n")
    if not FROZEN.exists():
        sys.stdout.write("aucun fichier fige : lancer d'abord --fetch\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"verdict {result['verdict']} | tag {result['tag_to_add']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
