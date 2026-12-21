"""R116 : confronter les clôtures du fonds à un SECOND fournisseur.

    railway run python -m scripts.measure_ipv_cloture --fetch
    python -m scripts.measure_ipv_cloture              # relit le gel

Protocole et critères, commités et poussés AVANT la première requête à un
second fournisseur : `docs/phase0/ipv-cloture.md` (commit `83aa3f0e`).

Le panel n'est PAS le livre du fonds : il est vide (mesuré au MCP le
2026-12-21). Ce sont les symboles que le fonds pourrait tenir — portefeuille
plus liste de suivi — c'est-à-dire ceux dont le terminal sert déjà une série.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

BRUT = Path("docs/phase0/ipv-cloture-brut.json")
OUT = Path("docs/phase0/ipv-cloture.json")

#: Les 30 dernières séances closes, comme `series_for` les borne.
SESSIONS = 30
#: C1 : au moins 8 des 13 symboles servis par le second fournisseur.
C1_MIN_SYMBOLS = 8
C4_SECONDS = 300


def _closes_twelvedata(payload: Any) -> dict[str, float]:
    """Les clôtures de TwelveData, par date ISO.

    Trois traits mesurés que la docstring du client nomme et qu'il faut
    reproduire ici : les valeurs sont des CHAÎNES, l'ordre est DESCENDANT, et
    il n'y a ni dividendes ni splits. Le dernier est le point sensible du lot :
    si la série est BRUTE quand `series_for` lit une série ajustée des splits,
    les deux divergent du ratio de split — un désaccord systématique et
    explicable, qu'il faut voir avant de poser un seuil.
    """
    out: dict[str, float] = {}
    for row in ((payload or {}).get("values") or []):
        jour = (row.get("datetime") or "")[:10]
        brut = row.get("close")
        if not jour or brut in (None, ""):
            continue
        try:
            out[jour] = float(brut)
        except (TypeError, ValueError):
            continue
    return out


def _closes_yfinance(rows: Any) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in rows or []:
        jour = str(row.get("Date") or row.get("date") or "")[:10]
        val = row.get("Close")
        if jour and isinstance(val, (int, float)):
            out[jour] = float(val)
    return out


def ecart_bps(reference: float, second: float) -> float | None:
    """L'écart en points de base, rapporté à la clôture de RÉFÉRENCE.

    La référence est celle du fonds (yfinance) : c'est elle qui est écrite dans
    `fund_valuation`, donc c'est d'elle que l'écart se mesure. Rapporter au
    second fournisseur ferait dépendre le chiffre de la source qu'on contrôle.
    """
    if not reference:
        return None
    return (second - reference) / reference * 10_000


async def fetch() -> None:
    from app.cache import Cache
    from app.routes.portfolio import CASH_TICKER
    from app.services.estimates_snapshot import capture_symbols
    from app.config import TWELVEDATA_API_KEY
    from app.services.twelvedata import TwelveDataClient
    from app.services.yfinance_service import YFinanceService
    from scripts.snapshot_estimates import portfolio_symbols, watchlist_symbols
    from app.services.ticker_mapping import resolve_quote_ticker

    if not TWELVEDATA_API_KEY:
        print("TWELVEDATA_API_KEY absente : lancer sous `railway run`.", flush=True)
        raise SystemExit(1)
    held = await portfolio_symbols()
    symbols = capture_symbols(held, await watchlist_symbols(), cash_ticker=CASH_TICKER)
    cache = Cache()
    yf = YFinanceService(cache)
    td = TwelveDataClient(TWELVEDATA_API_KEY, cache)
    rows: dict[str, Any] = {}
    appels = 0
    started = time.monotonic()
    try:
        for symbol in symbols:
            quote = resolve_quote_ticker(symbol)
            entry: dict[str, Any] = {"quote_symbol": quote}
            try:
                ref = _closes_yfinance(
                    await yf.get_history(quote, period="3mo", interval="1d", auto_adjust=False)
                )
            except Exception as e:  # noqa: BLE001
                entry["reference_error"] = f"{type(e).__name__}: {e}"[:140]
                ref = {}
            appels += 1
            second = _closes_twelvedata(await td.get_time_series(quote, "1day", SESSIONS * 2))
            communes = sorted(set(ref) & set(second))[-SESSIONS:]
            ecarts = [
                e
                for jour in communes
                if (e := ecart_bps(ref[jour], second[jour])) is not None
            ]
            entry.update(
                {
                    "reference_sessions": len(ref),
                    "second_sessions": len(second),
                    "common_sessions": len(communes),
                    "served_by_second": bool(second),
                    "ecarts_bps": [round(e, 3) for e in ecarts],
                    "median_abs_bps": round(statistics.median([abs(e) for e in ecarts]), 3)
                    if ecarts
                    else None,
                    "max_abs_bps": round(max((abs(e) for e in ecarts), default=0.0), 3)
                    if ecarts
                    else None,
                    "sample": {j: [ref[j], second[j]] for j in communes[-3:]},
                }
            )
            rows[symbol] = entry
            print(
                f"  {symbol:7} ref={len(ref):>3} td={len(second):>3} "
                f"communes={len(communes):>3} median={entry['median_abs_bps']}",
                flush=True,
            )
    finally:
        await yf.close()
        await td.close()
        await cache.close()
    BRUT.write_text(
        json.dumps(
            {
                "read_at": date.today().isoformat(),
                "seconds_total": round(time.monotonic() - started, 1),
                "twelvedata_calls": appels,
                "rows": rows,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print("gel ecrit :", BRUT.resolve(), flush=True)


def juger() -> None:
    raw = json.loads(BRUT.read_text(encoding="utf-8"))
    rows = raw["rows"]
    servis = {s: r for s, r in rows.items() if r.get("served_by_second")}
    comparables = {s: r for s, r in servis.items() if r.get("ecarts_bps")}
    tous = [abs(e) for r in comparables.values() for e in r["ecarts_bps"]]
    tous.sort()

    def pct(p: float) -> float | None:
        if not tous:
            return None
        return round(tous[min(len(tous) - 1, int(p * len(tous)))], 3)

    resume = {
        "panel": len(rows),
        "servis_par_le_second": len(servis),
        "comparables": len(comparables),
        "symbols_sans_second": sorted(s for s in rows if s not in servis),
        "points_compares": len(tous),
        "median_abs_bps": round(statistics.median(tous), 3) if tous else None,
        "p95_abs_bps": pct(0.95),
        "p99_abs_bps": pct(0.99),
        "max_abs_bps": round(tous[-1], 3) if tous else None,
        "par_symbole": {
            s: {"median": r["median_abs_bps"], "max": r["max_abs_bps"], "n": len(r["ecarts_bps"])}
            for s, r in sorted(comparables.items())
        },
        "seconds_total": raw["seconds_total"],
        "twelvedata_calls": raw["twelvedata_calls"],
        "verdicts": {
            "C1": len(servis) >= C1_MIN_SYMBOLS,
            "C4": raw["seconds_total"] < C4_SECONDS,
        },
    }
    OUT.write_text(json.dumps(resume, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in resume.items():
        print(f"{k}: {v}")
    print("juge ecrit :", OUT.resolve())


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args()
    if args.fetch:
        asyncio.run(fetch())
    juger()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
