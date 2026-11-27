"""D32 — Phase 0 : quand la capitalisation repose sur la moyenne diluée.

`ticker_relative_valuation("NAVN")` multiplie le cours par la moyenne pondérée
diluée de l'exercice de l'introduction en bourse : 0,376 des actions réelles.
Cette sonde prend tous les émetteurs dont `share_count_concept` rend la
moyenne diluée, mesure la base servie contre les actions implicites de Yahoo
(témoin, jamais source), et met à l'épreuve deux gardes tirées des comptes
eux-mêmes. Protocole et critères, écrits avant la lecture :
`docs/phase0/base-moyenne-diluee.md`.

    python -m scripts.measure_base_moyenne_diluee --archive mesures/companyfacts.zip

Réseau : SEC (`company_tickers.json`) sous le User-Agent du poste, lu dans
l'environnement et jamais imprimé ; Yahoo pour les cours, les fractionnements
et les `marketCap`. Erreur réseau persistante sur la SEC : sortie 3, rien
d'écrit.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import discovery_metrics as dm  # noqa: E402
from app.services import relative_valuation as rv  # noqa: E402
from app.services import xbrl_facts  # noqa: E402
from app.services.quality_scores import DOMESTIC_ANNUAL_FORMS, _Series  # noqa: E402
from scripts import measure_capitalisation_sans_actions as d31  # noqa: E402
from scripts import refresh_discovery_metrics as rdm  # noqa: E402

OUT_JSON = Path("docs/phase0/base-moyenne-diluee.json")
NAMED_WRONG = "NAVN"
NAMED_RIGHT = "TTAN"
BAND = (0.9, 1.1)
QUARTER_DAYS = (80, 100)
JUMP = 1.25
P_MAX = 120
R_MAX = 150
K0_MIN_WRONG = 5
K1_SHARE = 0.80
K2_SHARE = 0.10
K3_SHARE = 2 / 3
GUARDS = ("G1", "G2", "G3")


def served_point(fundamentals: dict[str, Any]) -> dict[str, Any] | None:
    """Le point que `current_multiples` multiplie, si la base est la moyenne diluée."""
    series = _Series(fundamentals)
    concept, _reason = rv.share_count_concept(series)
    if concept != rv.SHARES_DILUTED:
        return None
    years = sorted(
        {y for name in ("net_income", "stockholders_equity") for y in (series.values.get(name) or {})},
        reverse=True,
    )
    if not years:
        return None
    point = series.point(concept, years[0])
    if point is None or str(point.get("form") or "") not in DOMESTIC_ANNUAL_FORMS:
        return None
    previous = series.point(concept, years[0] - 1)
    return {
        "year": years[0],
        "value": point["value"],
        "end": point.get("end"),
        "filed": point.get("filed"),
        "form": point.get("form"),
        "tag": point.get("tag_used"),
        "previous_value": previous["value"] if previous else None,
    }


def later_quarter(raw: dict[str, Any], tag: str | None, annual_end: str | None) -> dict[str, Any] | None:
    """G1 : le dernier 10-Q de 80 à 100 jours, du même concept, après l'exercice servi."""
    if not tag or not annual_end:
        return None
    rows = ((((raw.get("facts") or {}).get("us-gaap") or {}).get(tag) or {}).get("units") or {}).get("shares") or []
    best = None
    for row in rows:
        if row.get("form") not in ("10-Q", "10-Q/A") or not row.get("start") or not row.get("end"):
            continue
        if row["end"] <= annual_end:
            continue
        days = (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days
        if not (QUARTER_DAYS[0] <= days <= QUARTER_DAYS[1]):
            continue
        key = (row["end"], row.get("filed") or "")
        if best is None or key > best[0]:
            best = (key, row)
    if best is None:
        return None
    row = best[1]
    return {"value": row.get("val"), "start": row["start"], "end": row["end"],
            "filed": row.get("filed"), "form": row.get("form")}


def guards(point: dict[str, Any], quarter: dict[str, Any] | None) -> dict[str, Any]:
    q = (float(point["value"]) / float(quarter["value"])) if quarter and quarter.get("value") else None
    prev = point.get("previous_value")
    s = (float(point["value"]) / float(prev)) if prev else None
    g1 = q is not None and not (BAND[0] <= q <= BAND[1])
    g2 = s is not None and s > JUMP
    return {"q": q, "s": s, "G1": g1, "G2": g2, "G3": g1 or g2,
            "G1_no_quarter": q is None, "G2_no_previous": s is None}


def judge(symbol: str, point: dict[str, Any], prices: dict, yahoo: dict) -> dict[str, Any]:
    quote = prices.get(symbol) or {}
    y = yahoo.get(symbol) or {}
    filed = date.fromisoformat(point["filed"]) if point.get("filed") else None
    factor = float(dm.split_factor_since(quote.get("splits"), filed))
    implied = (y["marketCap"] / y["price"]) if y.get("marketCap") and y.get("price") else None
    effective = float(point["value"]) * factor
    ratio = effective / implied if implied else None
    return {
        "split_factor": factor, "effective_shares": effective,
        "yahoo_market_cap": y.get("marketCap"), "yahoo_price": y.get("price"),
        "yahoo_implied_shares": implied, "ratio": ratio,
        "verdict": None if ratio is None else ("juste" if BAND[0] <= ratio <= BAND[1] else "fausse"),
    }


def score(lines: list[dict[str, Any]], guard: str) -> dict[str, Any]:
    readable = [r for r in lines if r["verdict"] is not None]
    wrong = [r for r in readable if r["verdict"] == "fausse"]
    right = [r for r in readable if r["verdict"] == "juste"]
    caught = sum(1 for r in wrong if r["guards"][guard])
    spared_fail = sum(1 for r in right if r["guards"][guard])
    return {
        "readable": len(readable), "wrong": len(wrong), "right": len(right),
        "wrong_refused": caught, "right_refused": spared_fail,
        "wrong_refused_share": caught / len(wrong) if wrong else None,
        "right_refused_share": spared_fail / len(right) if right else None,
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()

    try:
        with zipfile.ZipFile(args.archive) as zf:
            available = set(zf.namelist())
        scope = await d31.read_scope(available)
    except d31.NetworkDown as exc:
        sys.stdout.write(f"reseau: {exc} -- sortie 3, rien d'ecrit\n")
        return 3

    population: list[dict[str, Any]] = []
    unreadable = 0
    with zipfile.ZipFile(args.archive) as zf:
        for symbol, cik in scope:
            try:
                raw = json.loads(zf.read(f"CIK{cik:010d}.json"))
                fundamentals = xbrl_facts.extract_fundamentals(raw)
            except Exception:  # noqa: BLE001 - compté
                unreadable += 1
                continue
            point = served_point(fundamentals)
            if point is None:
                continue
            quarter = later_quarter(raw, point["tag"], point["end"])
            population.append({"symbol": symbol, "cik": cik, "point": point,
                               "quarter": quarter, "guards": guards(point, quarter)})

    symbols = [r["symbol"] for r in population]
    n = len(population)
    p_step = max(1, n // P_MAX)
    panel_p = symbols[::p_step][:P_MAX]
    for named in (NAMED_WRONG, NAMED_RIGHT):
        if named in symbols and named not in panel_p:
            panel_p.append(named)
    refused_rest = [r["symbol"] for r in population if r["guards"]["G3"] and r["symbol"] not in panel_p]
    r_step = max(1, len(refused_rest) // R_MAX)
    panel_r = refused_rest[::r_step][:R_MAX]

    read = sorted(set(panel_p) | set(panel_r))
    prices = rdm.fetch_prices(read)
    yahoo = d31.yahoo_market_caps(read)
    by_symbol = {r["symbol"]: r for r in population}
    judged: dict[str, dict[str, Any]] = {}
    for symbol in read:
        row = by_symbol[symbol]
        judged[symbol] = {**row, **judge(symbol, row["point"], prices, yahoo),
                          "in_P": symbol in panel_p, "in_R": symbol in panel_r}

    lines_p = [judged[s] for s in panel_p]
    lines_pr = [judged[s] for s in read]
    results: dict[str, Any] = {}
    for guard in GUARDS:
        on_p = score(lines_p, guard)
        refused = [r for r in lines_pr if r["guards"][guard] and r["verdict"] is not None]
        founded = sum(1 for r in refused if r["verdict"] == "fausse")
        navn = judged.get(NAMED_WRONG)
        ttan = judged.get(NAMED_RIGHT)
        k3_share = founded / len(refused) if refused else None
        k1 = (on_p["wrong_refused_share"] is not None and on_p["wrong_refused_share"] >= K1_SHARE
              and bool(navn and navn["guards"][guard]))
        k2 = (on_p["right_refused_share"] is not None and on_p["right_refused_share"] <= K2_SHARE
              and not bool(ttan and ttan["guards"][guard]))
        k3 = k3_share is not None and k3_share >= K3_SHARE
        results[guard] = {
            "P": on_p, "refused_readable_PR": len(refused), "refused_founded_PR": founded,
            "k3_share": k3_share,
            "navn_refused": bool(navn and navn["guards"][guard]),
            "ttan_refused": bool(ttan and ttan["guards"][guard]),
            "K1": k1, "K2": k2, "K3": k3, "passes": k1 and k2 and k3,
        }

    wrong_p = sum(1 for r in lines_p if r["verdict"] == "fausse")
    k0 = wrong_p >= K0_MIN_WRONG
    retained = next((g for g in GUARDS if k0 and results[g]["passes"]), None)
    out = {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archive": str(args.archive),
        "counts": {
            "scope": len(scope), "unreadable": unreadable, "population": n,
            "G1_no_quarter": sum(1 for r in population if r["guards"]["G1_no_quarter"]),
            "G2_no_previous": sum(1 for r in population if r["guards"]["G2_no_previous"]),
            "refused": {g: sum(1 for r in population if r["guards"][g]) for g in GUARDS},
            "P": len(panel_p), "P_step": p_step, "R": len(panel_r), "R_step": r_step,
            "R_candidates": len(refused_rest),
        },
        "K0": {"wrong_in_P": wrong_p, "passes": k0},
        "guards": results,
        "retained": retained,
        "lines": [judged[s] for s in read],
        "seconds": round(time.monotonic() - started),
    }
    OUT_JSON.write_text(json.dumps(d31._plain(out), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"ecrit {OUT_JSON} en {out['seconds']} s\n")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
