"""Phase 0 de la dette D14-b-1 — les arrêts de queue se chaînent-ils dans le rapport annuel ?

Protocole : `docs/phase0/instances-trous.md` (commité avant toute lecture). Deux
temps :

    python -m scripts.measure_instances_trous --fetch     # réseau SEC, fige
    python -m scripts.measure_instances_trous [--json <f>]  # relit le figé

`--fetch` exige `SEC_EDGAR_USER_AGENT` et sort en 3 sans rien écrire si la
variable manque, si une lecture échoue sur le réseau après cinq essais, ou si
la SEC répond autre chose que 200 sur un fichier qu'elle a listé : une panne ne
doit jamais se lire « aucun tag ». Les séries servies sont celles de
`xbrl_facts.extract_fundamentals`, la fonction même de la route.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from app.services import xbrl_facts
from scripts.measure_trous_de_queue import _get

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
STOPS = DOCS / "trous-de-queue.json"
STOPS_FROZEN = DOCS / "trous-de-queue-brut.json"
FROZEN = DOCS / "instances-trous-brut.json"
OUT = DOCS / "instances-trous.json"

FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/{name}"
ARCHIVES = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/"

#: Protocole §2 : rapports annuels ORIGINAUX, jamais un `/A`.
ANNUAL_FORMS = frozenset({"10-K", "10-KT", "20-F", "40-F"})
#: Protocole §3 : le filet du figé ; §4 : la tolérance du chaînage (K2).
FREEZE_TOL = 0.05
CHAIN_TOL = 0.005
#: Protocole §4 : le témoin fixé d'avance.
WITNESS = ("RS", "dividends_paid",
           "rs:PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents")
#: Espaces de noms des taxonomies standard ; tout autre préfixe est `custom`.
STANDARD_NS = ("fasb.org/us-gaap", "xbrl.ifrs.org", "xbrl.sec.gov/dei", "fasb.org/srt")

_NS = re.compile(r"xmlns:([\w-]+)=\"([^\"]+)\"")
_UNIT = re.compile(r"<(?:xbrli:)?unit\b[^>]*\bid=\"([^\"]+)\"[^>]*>(.*?)</(?:xbrli:)?unit>", re.S)
_MEASURE = re.compile(r"<(?:xbrli:)?measure>\s*([^<\s]+)\s*</(?:xbrli:)?measure>")
_CONTEXT = re.compile(r"<(?:xbrli:)?context\b[^>]*\bid=\"([^\"]+)\"[^>]*>(.*?)</(?:xbrli:)?context>", re.S)
_FACT = re.compile(r"<([\w-]+):([\w.-]+)\b([^>]*?)>([^<]*)</\1:\2>")
_ATTR = re.compile(r"\b(contextRef|unitRef)=\"([^\"]+)\"")


# ------------------------------------------------------------------ instance


def _num(text: str) -> float | None:
    try:
        return float(Decimal(text.strip()))
    except (InvalidOperation, ValueError):
        return None


def parse_instance(xml: str) -> dict[str, Any]:
    """Faits numériques SANS dimension, rangés par (tag, période, unité).

    Protocole §2 : la règle de `series_for_tag` — contexte sans `segment` ni
    `scenario`, durée de 350 à 400 jours ou instantané, exercice = année de fin.
    """
    namespaces = dict(_NS.findall(xml))
    units = {}
    for uid, body in _UNIT.findall(xml):
        measures = _MEASURE.findall(body)
        if len(measures) == 1 and "divide" not in body:
            units[uid] = measures[0]
    contexts: dict[str, tuple[str, int]] = {}
    for cid, body in _CONTEXT.findall(xml):
        if "segment" in body or "scenario" in body:
            continue
        inst = re.search(r"instant>([\d-]+)<", body)
        s = re.search(r"startDate>([\d-]+)<", body)
        e = re.search(r"endDate>([\d-]+)<", body)
        if inst:
            contexts[cid] = (xbrl_facts.INSTANT, int(inst[1][:4]))
        elif s and e:
            span = (date.fromisoformat(e[1]) - date.fromisoformat(s[1])).days
            if 350 <= span <= 400:
                contexts[cid] = (xbrl_facts.DURATION, int(e[1][:4]))
    facts: dict[str, dict[str, dict[str, list[float]]]] = {}
    for prefix, name, attrs, text in _FACT.findall(xml):
        refs = dict(_ATTR.findall(attrs))
        ctx = contexts.get(refs.get("contextRef", ""))
        unit = units.get(refs.get("unitRef", ""))
        value = _num(text)
        if ctx is None or unit is None or value is None:
            continue
        period, year = ctx
        slot = facts.setdefault(f"{prefix}:{name}", {}).setdefault(f"{period}|{unit}", {})
        values = slot.setdefault(str(year), [])
        if value not in values:
            values.append(value)
    standard = {p for p, uri in namespaces.items() if any(s in uri for s in STANDARD_NS)}
    return {"facts": facts, "standard_prefixes": sorted(standard), "contexts": len(contexts)}


def expected_unit(kind: str, currency: str) -> str:
    return "xbrli:shares" if kind == xbrl_facts.SHARES else f"iso4217:{currency}"


def _gap(a: float, b: float) -> float | None:
    return None if b == 0 else abs(a - b) / abs(b)


def tags_near(parsed: dict[str, Any], slot_key: str, served: dict[str, float],
              tol: float) -> list[str]:
    """Tags dont UNE valeur tombe à `tol` ou moins d'une valeur servie du même exercice."""
    out = []
    for tag, slots in parsed["facts"].items():
        by_year = slots.get(slot_key) or {}
        for year, values in by_year.items():
            ref = served.get(year)
            if ref is None:
                continue
            if any((g := _gap(v, ref)) is not None and g <= tol for v in values):
                out.append(tag)
                break
    return sorted(out)


# ------------------------------------------------------------------ lecture


def _annual_filings(client: Any, cik: str) -> list[dict[str, Any]]:
    """Protocole §2 : les rapports annuels originaux, pages anciennes comprises."""
    resp = _get(client, SUBMISSIONS_URL.format(name=f"CIK{cik}.json"))
    if resp.status_code != 200:
        raise _SecStatus(f"submissions {cik} en {resp.status_code}")
    body = resp.json()
    pages = [body["filings"]["recent"]]
    for f in body["filings"].get("files") or ():
        r = _get(client, SUBMISSIONS_URL.format(name=f["name"]))
        if r.status_code != 200:
            raise _SecStatus(f"{f['name']} en {r.status_code}")
        pages.append(r.json())
        time.sleep(0.15)
    out = []
    for page in pages:
        for i, form in enumerate(page["form"]):
            if form in ANNUAL_FORMS:
                out.append({"form": form, "accession": page["accessionNumber"][i],
                            "filed": page["filingDate"][i],
                            "report_date": page["reportDate"][i] or None})
    return sorted(out, key=lambda f: (f["report_date"] or "", f["filed"]))


class _SecStatus(Exception):
    pass


def pick_instance(names: list[str]) -> str | None:
    """L'instance d'un dépôt : le `_htm.xml` extrait d'un inline XBRL, sinon le
    `.xml` qui porte le nom de la taxonomie d'extension (`<nom>.xsd`).

    Le premier lancer du 2026-11-23 prenait « le premier `.xml` qui n'est ni
    `_cal` ni `_def`… » : sur le 10-K 2010 de GE, c'était `defnref.xml`, une
    page de définitions sans un seul fait, et l'arrêt sortait `no_candidate`
    sans avoir rien lu. Les `R<n>.xml` sont des rendus, pas des instances.
    """
    inst = next((n for n in names if n.endswith("_htm.xml")), None)
    if inst:
        return inst
    stems = {n[:-4] for n in names if n.endswith(".xsd")}
    return next((n for n in names if n.endswith(".xml") and n[:-4] in stems), None)


def _instance(client: Any, cik: str, acc: str) -> tuple[str | None, str | None]:
    base = ARCHIVES.format(cik=int(cik), acc=acc.replace("-", ""))
    idx = _get(client, base + "index.json")
    if idx.status_code != 200:
        raise _SecStatus(f"index {acc} en {idx.status_code}")
    inst = pick_instance([it["name"] for it in idx.json()["directory"]["item"]])
    if not inst:
        return None, None
    time.sleep(0.15)
    x = _get(client, base + inst)
    if x.status_code != 200:
        raise _SecStatus(f"{inst} en {x.status_code}")
    return inst, x.text


def fetch(agent: str) -> tuple[int, dict[str, Any] | None]:
    import httpx

    stops = json.loads(STOPS.read_text(encoding="utf-8"))["stops"]
    ciks = {e["symbol"]: e["cik"] for e in
            json.loads(STOPS_FROZEN.read_text(encoding="utf-8"))["entities"] if e.get("cik")}
    frozen_stops = []
    try:
        with httpx.Client(headers={"User-Agent": agent}) as client:
            parsed_cache: dict[str, dict[str, Any]] = {}
            for symbol in sorted({s["symbol"] for s in stops}):
                cik = ciks[symbol]
                resp = _get(client, FACTS_URL.format(cik=cik))
                if resp.status_code != 200:
                    raise _SecStatus(f"companyfacts {symbol} en {resp.status_code}")
                body = xbrl_facts.extract_fundamentals(resp.json())
                order = xbrl_facts.taxonomy_order(body["taxonomy"])
                currency = body["currency"]
                filings = _annual_filings(client, cik)
                latest = max(filings, key=lambda f: f["filed"]) if filings else None
                sys.stdout.write(f"{symbol} : {len(filings)} rapports annuels\n")
                for stop in (s for s in stops if s["symbol"] == symbol):
                    name = stop["concept"]
                    concept = xbrl_facts.CONCEPTS[name]
                    series = {str(r["year"]): r for r in body["concepts"][name]["series"]}
                    served = {y: r["value"] for y, r in series.items()}
                    y_today = max(int(y) for y in series)
                    end_y = series[str(y_today)]["end"]
                    chain = sorted(f"{t}:{tag}" for t in order for tag in concept.chain(t))
                    rec: dict[str, Any] = {
                        "symbol": symbol, "cik": cik, "concept": name,
                        "kind": concept.kind, "period_type": concept.period_type,
                        "currency": currency, "chain": chain,
                        "last_served_d14b0": stop["last_served"], "last_served": y_today,
                        "entity_last": body["coverage"]["years_max"],
                        "served": {y: {"value": r["value"], "end": r["end"]}
                                   for y, r in sorted(series.items())},
                    }
                    a = next((f for f in filings if f["report_date"] and f["report_date"] > end_y), None)
                    rec["a"] = a
                    rec["b"] = latest
                    if a is None:
                        rec["not_read"] = "no_annual_report_after_last_served"
                        frozen_stops.append(rec)
                        continue
                    slot_key = f"{concept.period_type}|{expected_unit(concept.kind, currency)}"
                    rec["slot"] = slot_key
                    loaded = {}
                    for role, filing in (("a", a), ("b", latest)):
                        acc = filing["accession"]
                        if acc not in parsed_cache:
                            inst, xml = _instance(client, cik, acc)
                            parsed_cache[acc] = {"instance": inst,
                                                 "parsed": parse_instance(xml) if xml else None}
                            time.sleep(0.15)
                        filing = {**filing, "instance": parsed_cache[acc]["instance"]}
                        rec[role] = filing
                        loaded[role] = parsed_cache[acc]["parsed"]
                    if loaded["a"] is None or not loaded["a"]["contexts"]:
                        rec["not_read"] = ("no_instance_in_a" if loaded["a"] is None
                                           else "instance_without_contexts")
                        frozen_stops.append(rec)
                        continue
                    pa, pb = loaded["a"], loaded["b"]
                    near = tags_near(pa, slot_key, served, FREEZE_TOL)
                    rec["standard_prefixes"] = pa["standard_prefixes"]
                    rec["near_tags"] = {
                        tag: {"a": pa["facts"][tag].get(slot_key) or {},
                              "b": ((pb or {}).get("facts", {}).get(tag) or {}).get(slot_key) or {}}
                        for tag in near}
                    frozen_stops.append(rec)
                time.sleep(0.2)
    except httpx.TransportError as exc:
        sys.stdout.write(f"SEC injoignable : {type(exc).__name__}, rien n'est ecrit\n")
        return 3, None
    except _SecStatus as exc:
        sys.stdout.write(f"SEC : {exc}, rien n'est ecrit\n")
        return 3, None
    return 0, {"stops": frozen_stops}


# ------------------------------------------------------------------ mesure


def classify(rec: dict[str, Any]) -> dict[str, Any]:
    """Protocole §4 : une classe par arrêt."""
    out = {k: rec[k] for k in ("symbol", "concept", "last_served", "entity_last")}
    out["last_served_moved"] = rec["last_served"] != rec["last_served_d14b0"]
    if rec.get("not_read"):
        return {**out, "class": "not_read", "reason": rec["not_read"]}
    y = rec["last_served"]
    served = {int(k): v["value"] for k, v in rec["served"].items()}
    std = tuple(f"{p}:" for p in rec["standard_prefixes"])
    chain = set(rec["chain"])
    chained, inconsistent = [], []
    for tag, vals in rec["near_tags"].items():
        if tag in chain:
            continue
        a = {int(k): v for k, v in vals["a"].items()}
        if any(len(v) > 1 for v in a.values()):
            inconsistent.append(tag)
            continue
        a = {k: v[0] for k, v in a.items()}
        common = sorted(set(a) & set(served))
        gaps = {yr: _gap(a[yr], served[yr]) for yr in common}
        post = sorted(yr for yr in a if yr > y)
        if not common or not post or not all(g is not None and g <= CHAIN_TOL for g in gaps.values()):
            continue
        b_year = int(rec["b"]["report_date"][:4]) if rec["b"].get("report_date") else None
        b = {int(k): v for k, v in vals["b"].items()}
        chained.append({
            "tag": tag, "origin": "standard_off_chain" if tag.startswith(std) else "custom",
            "common_gaps": {str(k): round(v, 6) for k, v in gaps.items()},
            "a_after": {str(k): a[k] for k in post},
            "first_after": (post[0], a[post[0]]),
            "in_b": b_year is not None and b_year in b,
            "b_values": {str(k): v for k, v in sorted(b.items())},
        })
    out["inconsistent"] = inconsistent
    out["chained"] = chained
    if not chained:
        return {**out, "class": "no_candidate"}
    ref_year, ref_val = chained[0]["first_after"]
    agree = all(c["first_after"][0] == ref_year and (_gap(c["first_after"][1], ref_val) or 0) <= CHAIN_TOL
                for c in chained)
    if not agree:
        return {**out, "class": "ambiguous"}
    through = any(c["in_b"] for c in chained)
    return {**out, "class": "chained_through" if through else "chained_lost"}


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    rows = [classify(r) for r in frozen["stops"]]
    witness = next((r for r in rows if (r["symbol"], r["concept"]) == WITNESS[:2]), None)
    witness_ok = bool(witness and witness["class"] == "chained_through"
                      and any(c["tag"] == WITNESS[2] for c in witness["chained"]))
    found = [r for r in rows if r["class"] in ("chained_through", "chained_lost")
             and (r["symbol"], r["concept"]) != WITNESS[:2]]
    if not witness_ok:
        verdict = "witness_failed"
    else:
        verdict = "chain_found" if found else "none_chain"
    return {
        "stops": rows,
        "by_class": dict(Counter(r["class"] for r in rows)),
        "witness_ok": witness_ok,
        "chained_outside_witness": [
            {"symbol": r["symbol"], "concept": r["concept"], "class": r["class"],
             "tags": [(c["tag"], c["origin"]) for c in r["chained"]]} for r in found],
        "verdict": verdict,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit la SEC et fige (exige SEC_EDGAR_USER_AGENT)")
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
        sys.stdout.write(f"fige : {len(frozen['stops'])} arrets\n")
    if not FROZEN.exists():
        sys.stdout.write("aucun fichier fige : lancer d'abord --fetch\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"verdict {result['verdict']} | {result['by_class']}\n")
    return 0 if result["verdict"] != "witness_failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
