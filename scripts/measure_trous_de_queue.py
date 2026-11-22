"""Phase 0 de la dette D14-b — les séries servies qui s'arrêtent avant le dernier exercice.

Protocole : `docs/phase0/trous-de-queue.md` (commité avant toute lecture). Deux
temps :

    python -m scripts.measure_trous_de_queue --fetch     # réseau SEC, fige
    python -m scripts.measure_trous_de_queue [--json <f>]  # relit le figé

`--fetch` exige `SEC_EDGAR_USER_AGENT` et sort en 3 sans rien écrire si la
variable manque ou si une lecture échoue sur le réseau après cinq essais : une
panne ne doit jamais se lire « aucun trou ». Les années servies sont celles de
`xbrl_facts.extract_fundamentals`, la fonction même de la route.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from app.services import xbrl_facts

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "trous-de-queue-brut.json"
OUT = DOCS / "trous-de-queue.json"

#: Protocole §3, fixé avant la lecture.
PANEL = (
    "RIO", "EOG", "TMDX", "TTAN", "CRWD", "NVO", "VOXR", "AIXA",
    "NAVN", "RS", "MPWR", "KEX", "ARDX",
    "AAPL", "ASML", "BHP", "DEO", "EQNR", "GE", "JNJ", "SAP", "TM", "WMT", "XOM",
)
#: Protocole §4.
MIN_SERVED_YEARS = 3
MIN_SILENT_YEARS = 2
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
RETRIES = 5
RETRY_WAIT_S = 30


# ------------------------------------------------------------------ figé


def _trace_after(facts: dict[str, Any], name: str, taxonomies: tuple[str, ...],
                 last: int) -> dict[str, Any]:
    """Protocole §4 : les lignes BRUTES de la chaîne datées après `last`."""
    concept = xbrl_facts.CONCEPTS[name]
    all_facts = (facts.get("facts") or {})
    forms: Counter[str] = Counter()
    last_end = None
    for taxonomy in taxonomies:
        tax = all_facts.get(taxonomy) or {}
        for tag in concept.chain(taxonomy):
            for rows in ((tax.get(tag) or {}).get("units") or {}).values():
                for row in rows or ():
                    end = str(row.get("end") or "")
                    if not end[:4].isdigit() or int(end[:4]) <= last:
                        continue
                    forms[str(row.get("form") or "").strip().upper()] += 1
                    last_end = max(last_end or end, end)
    annual = sum(n for f, n in forms.items() if f in xbrl_facts.ANNUAL_REPORT_FORMS)
    return {"rows": sum(forms.values()), "annual_form_rows": annual,
            "by_form": dict(sorted(forms.items())), "last_end": last_end}


def freeze_entity(symbol: str, cik: str, facts: dict[str, Any]) -> dict[str, Any]:
    body = xbrl_facts.extract_fundamentals(facts)
    order = xbrl_facts.taxonomy_order(body["taxonomy"])
    concepts = {}
    for name, block in body["concepts"].items():
        years = sorted(row["year"] for row in block["series"])
        rec: dict[str, Any] = {"years": years}
        if years:
            rec["trace_after_last"] = _trace_after(facts, name, order, years[-1])
        concepts[name] = rec
    return {"symbol": symbol, "cik": cik, "entity_name": body["entity_name"],
            "taxonomy": body["taxonomy"], "currency": body["currency"],
            "years_max": body["coverage"]["years_max"], "concepts": concepts}


# ------------------------------------------------------------------ mesure


def classify_trace(trace: dict[str, Any]) -> str:
    if not trace["rows"]:
        return "silent"
    if trace["annual_form_rows"]:
        return "annual_rows_filtered"
    return "interim_only"


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    stops, lags, not_measured = [], [], []
    for ent in frozen["entities"]:
        if ent.get("not_measured"):
            not_measured.append({"symbol": ent["symbol"], "reason": ent["not_measured"]})
            continue
        last = ent["years_max"]
        for name, rec in ent["concepts"].items():
            years = rec["years"]
            if len(years) < MIN_SERVED_YEARS:
                continue
            row = {"symbol": ent["symbol"], "concept": name, "first": years[0],
                   "last_served": years[-1], "entity_last": last,
                   "served_years": len(years)}
            if years[-1] <= last - MIN_SILENT_YEARS:
                trace = rec["trace_after_last"]
                stops.append({**row, "silent_years": last - years[-1],
                              "trace": classify_trace(trace), "trace_rows": trace})
            elif years[-1] == last - 1:
                lags.append(row)
    measured = [e["symbol"] for e in frozen["entities"] if not e.get("not_measured")]
    tickers = sorted({s["symbol"] for s in stops})
    return {
        "panel": list(PANEL), "measured": measured, "not_measured": not_measured,
        "stops": stops, "lag_one_year": lags,
        "stops_by_trace": dict(Counter(s["trace"] for s in stops)),
        "stops_by_concept": dict(Counter(s["concept"] for s in stops).most_common()),
        "tickers_with_stop": tickers,
        "verdict": "spread" if len(tickers) >= 2 else "isolated",
    }


# ------------------------------------------------------------------ lecture


def _get(client: Any, url: str) -> Any:
    """Cinq essais sur une erreur RÉSEAU ; un statut HTTP est rendu tel quel."""
    import httpx

    for attempt in range(RETRIES):
        try:
            return client.get(url, timeout=120)
        except httpx.TransportError as exc:
            if attempt == RETRIES - 1:
                raise
            sys.stdout.write(f"reseau ({type(exc).__name__}), nouvel essai dans {RETRY_WAIT_S} s\n")
            time.sleep(RETRY_WAIT_S)
    raise AssertionError("inaccessible")


def fetch(agent: str) -> tuple[int, dict[str, Any] | None]:
    import httpx

    entities = []
    try:
        with httpx.Client(headers={"User-Agent": agent}) as client:
            resp = _get(client, TICKERS_URL)
            if resp.status_code != 200:
                sys.stdout.write(f"SEC en {resp.status_code} sur company_tickers : rien n'est ecrit\n")
                return 3, None
            mapping = {str(r["ticker"]).upper(): str(r["cik_str"]).zfill(10)
                       for r in resp.json().values()}
            for symbol in PANEL:
                cik = mapping.get(symbol)
                if not cik:
                    entities.append({"symbol": symbol, "not_measured": "absent_from_company_tickers"})
                    continue
                resp = _get(client, FACTS_URL.format(cik=cik))
                if resp.status_code == 404:
                    entities.append({"symbol": symbol, "cik": cik, "not_measured": "companyfacts_404"})
                    continue
                if resp.status_code != 200:
                    sys.stdout.write(f"SEC en {resp.status_code} sur {symbol} : rien n'est ecrit\n")
                    return 3, None
                ent = freeze_entity(symbol, cik, resp.json())
                if ent["years_max"] is None:
                    ent = {"symbol": symbol, "cik": cik, "not_measured": "no_annual_fact_on_mapped_cik"}
                entities.append(ent)
                time.sleep(0.2)
    except httpx.TransportError as exc:
        sys.stdout.write(f"SEC injoignable : {type(exc).__name__}, rien n'est ecrit\n")
        return 3, None
    return 0, {"source": FACTS_URL, "entities": entities}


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
        sys.stdout.write(f"fige : {len(frozen['entities'])} titres\n")
    if not FROZEN.exists():
        sys.stdout.write("aucun fichier fige : lancer d'abord --fetch\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"verdict {result['verdict']} | arrets {len(result['stops'])} | "
                     f"titres {len(result['tickers_with_stop'])}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
