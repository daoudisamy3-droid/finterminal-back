"""D299-0 — le plafond de 50 dépôts du signal d'initiés : portée et coût.

    python -m scripts.measure_d299_plafond_depots [--json <f>]

Protocole et critères écrits et poussés avant la lecture :
`docs/phase0/d299-plafond-depots-inities.md` §2.

LECTURE SEULE de SEC EDGAR (`EDGAR_IDENTITY` requise). Une passe par titre sur
730 jours, sous le limiteur SEC de production et avec l'extraction de la route
(`_fetch_smart_money_sync`), chaque dépôt chronométré. Les plafonds sont ensuite
rejoués sur les dépôts déjà lus, sans nouvel appel.

La fenêtre GLISSE : rejouée un autre jour, la sonde rend d'autres comptes.
Sortie 3, rien d'écrit, si un titre reste illisible.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time
from datetime import date, timedelta

from app.services.edgar import SEC_LIMITER, _accession, _filing_date
from app.services.edgar_smart_money import (
    compute_smart_money_signal,
    extract_market_transactions,
    form4_declarations,
    mark_purchases_beside_plan,
    split_duplicate_transactions,
    split_plan_purchases,
    split_zero_share_transactions,
)

# Règle : lignes ouvertes US + watchlist, relues au MCP le 2026-12-29.
# RIO (émetteur étranger) est un contrôle : 0 dépôt attendu.
PANEL = ["EOG", "TMDX", "TTAN", "RIO", "BSX", "ADBE", "PODD", "NAVN", "RS", "MPWR"]
WINDOW_MAX = 730
WINDOW_DEFAULT = 180
CAPS = [50, 75, 100, 150, 200, None]  # None = la fenêtre entière
SONDE_MAX_READ = 600
USEFUL_TARGET = 50
TIME_LIMIT_S = 20.0
PAYLOAD_LIMIT_BYTES = 200_000
OUT = "docs/phase0/d299-plafond-depots-inities.json"


def read_filings(symbol: str) -> dict:
    """Une passe : sélection 730 j, puis chaque dépôt lu comme la route le lit."""
    from edgar import Company

    today = date.today()
    t0 = time.monotonic()
    SEC_LIMITER.acquire_sync()
    try:
        company = Company(symbol)
    except Exception as e:  # noqa: BLE001
        if "CompanyNotFound" in type(e).__name__:
            return {"symbol": symbol, "status": "societe_inconnue", "filings": []}
        raise
    cutoff = (today - timedelta(days=WINDOW_MAX)).isoformat()
    SEC_LIMITER.acquire_sync()
    found = company.get_filings(form="4", filing_date=f"{cutoff}:")
    filings = sorted(list(found or []), key=lambda f: (_filing_date(f) or date.min), reverse=True)
    selection_s = time.monotonic() - t0

    total = len(filings)
    read = []
    for filing in filings[:SONDE_MAX_READ]:
        t1 = time.monotonic()
        entry = {"filing_date": str(_filing_date(filing)), "accession": _accession(filing)}
        try:
            SEC_LIMITER.acquire_sync()
            form4 = filing.obj()
            if form4 is None:
                entry.update(failed="obj_none", rows=[])
            else:
                insider = getattr(form4, "insider_name", None) or None
                rows = extract_market_transactions(form4, insider)
                if rows:
                    rows = form4_declarations(rows, filing.xml(), _accession(filing))
                entry["rows"] = rows
        except Exception as e:  # noqa: BLE001
            entry.update(failed=type(e).__name__, rows=[])
        entry["seconds"] = round(time.monotonic() - t1, 4)
        read.append(entry)
    return {
        "symbol": symbol,
        "status": "lu",
        "filings_in_730": total,
        "filings_in_180": sum(
            1 for f in filings
            if (_filing_date(f) or date.min) >= today - timedelta(days=WINDOW_DEFAULT)
        ),
        "sonde_cut": total > SONDE_MAX_READ,
        "selection_seconds": round(selection_s, 4),
        "filings": read,
    }


def simulate(read: dict, window: int, cap: int | None) -> dict:
    """Ce que la route servirait avec ce plafond, rejoué sur les dépôts lus."""
    today = date.today()
    start = (today - timedelta(days=window)).isoformat()
    in_window = [f for f in read["filings"] if f["filing_date"] >= start]
    kept = in_window if cap is None else in_window[:cap]
    truncated = cap is not None and len(in_window) > cap
    rows = [r for f in kept for r in copy.deepcopy(f["rows"])]
    failed = sum(1 for f in kept if f.get("failed"))
    if truncated and kept:
        effective = (today - date.fromisoformat(min(f["filing_date"] for f in kept))).days
    else:
        effective = window
    rows, zero = split_zero_share_transactions(rows)
    rows = mark_purchases_beside_plan(rows)
    rows, plan = split_plan_purchases(rows)
    rows, dup = split_duplicate_transactions(rows)
    signal = compute_smart_money_signal(
        rows,
        zero_share_excluded=zero,
        duplicates_excluded=dup,
        plan_purchases_excluded=plan,
        filings_count=len(kept),
        filings_failed=failed,
        window_truncated=truncated,
        window_days_requested=window,
        window_days_effective=effective,
        market_cap=None,
    )
    payload = json.dumps(
        {"transactions": rows, "signal": signal}, separators=(",", ":"), ensure_ascii=False,
        default=str,
    )
    return {
        "cap": cap,
        "filings_read": len(kept),
        "truncated": truncated,
        "window_days_effective": effective,
        "seconds": round(read["selection_seconds"] + sum(f["seconds"] for f in kept), 2),
        "payload_bytes": len(payload.encode("utf-8")),
        "transactions": len(rows),
        "purchases": sum(1 for r in rows if r.get("type") == "purchase"),
        "sales": sum(1 for r in rows if r.get("type") == "sale"),
        "verdict": signal.get("verdict"),
        "n_buyers": signal.get("n_buyers"),
        "n_sellers": signal.get("n_sellers"),
        "failed": failed,
    }


def useful_reach(read: dict) -> int | None:
    """Dépôts à lire pour réunir 50 dépôts portant une ligne P/S ; None si jamais."""
    useful = 0
    for i, f in enumerate(read["filings"], 1):
        if f["rows"]:
            useful += 1
            if useful == USEFUL_TARGET:
                return i
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default=OUT)
    args = parser.parse_args()
    if not os.environ.get("EDGAR_IDENTITY"):
        sys.stdout.write("EDGAR_IDENTITY absente, rien de mesure.\n")
        return 3

    results = []
    for symbol in PANEL:
        for attempt in range(3):
            try:
                read = read_filings(symbol)
                bad = [f for f in read["filings"] if f.get("failed")]
                if read["filings"] and len(bad) > len(read["filings"]) // 10:
                    raise RuntimeError(f"{len(bad)} depots illisibles")
                break
            except Exception as e:  # noqa: BLE001
                sys.stdout.write(f"{symbol} : {type(e).__name__}, essai {attempt + 1}\n")
                sys.stdout.flush()
                time.sleep(15)
        else:
            sys.stdout.write(f"{symbol} illisible, rien d'ecrit.\n")
            return 3

        sims730 = [simulate(read, WINDOW_MAX, c) for c in CAPS]
        sims180 = [simulate(read, WINDOW_DEFAULT, c) for c in (50, None)]
        useful_filings = sum(1 for f in read["filings"] if f["rows"])
        per = [f["seconds"] for f in read["filings"]]
        results.append(
            {
                "symbol": symbol,
                "status": read["status"],
                "filings_in_730": read.get("filings_in_730", 0),
                "filings_in_180": read.get("filings_in_180", 0),
                "filings_read": len(read["filings"]),
                "filings_failed": sum(1 for f in read["filings"] if f.get("failed")),
                "useful_filings": useful_filings,
                "reads_for_50_useful": useful_reach(read),
                "sonde_cut": read.get("sonde_cut", False),
                "selection_seconds": read.get("selection_seconds"),
                "seconds_per_filing_median": sorted(per)[len(per) // 2] if per else None,
                "seconds_per_filing_max": max(per) if per else None,
                "window_730": sims730,
                "window_180": sims180,
                "purchases_read": [
                    {k: r.get(k) for k in ("date", "insider", "shares", "price")}
                    | {"filing_date": f["filing_date"], "accession": f["accession"]}
                    for f in read["filings"]
                    for r in f["rows"]
                    if r.get("type") == "purchase"
                ],
            }
        )
        last = results[-1]
        sys.stdout.write(
            f"{symbol} depots730={last['filings_in_730']} depots180={last['filings_in_180']} "
            f"utiles={useful_filings} pour50utiles={last['reads_for_50_useful']} "
            f"achats_lus={len(last['purchases_read'])} "
            f"k50={sims730[0]['window_days_effective']}j/{sims730[0]['seconds']}s "
            f"tout={sims730[-1]['seconds']}s/{sims730[-1]['payload_bytes']}o\n"
        )
        sys.stdout.flush()

    tenable = []
    for i, cap in enumerate(CAPS):
        worst_s = max(r["window_730"][i]["seconds"] for r in results)
        worst_b = max(r["window_730"][i]["payload_bytes"] for r in results)
        tenable.append(
            {
                "cap": cap,
                "worst_seconds": worst_s,
                "worst_payload_bytes": worst_b,
                "tenable": worst_s <= TIME_LIMIT_S and worst_b <= PAYLOAD_LIMIT_BYTES,
            }
        )
    with open(args.json, "w", encoding="utf-8") as fh:
        json.dump(
            {
                "measured_on": date.today().isoformat(),
                "limits": {"seconds": TIME_LIMIT_S, "payload_bytes": PAYLOAD_LIMIT_BYTES},
                "caps": tenable,
                "tickers": results,
            },
            fh,
            ensure_ascii=False,
            indent=1,
            default=str,
        )
        fh.write("\n")
    for t in tenable:
        sys.stdout.write(f"cap={t['cap']} pire={t['worst_seconds']}s/{t['worst_payload_bytes']}o tenable={t['tenable']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
