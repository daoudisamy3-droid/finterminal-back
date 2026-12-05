"""Phase 0 de D100 : la base du pourcentage de croissance attendue du BPA.

    python -m scripts.measure_croissance_base --fetch   # lit Yahoo et fige
    python -m scripts.measure_croissance_base           # rejuge le gel

Protocole et criteres : `docs/phase0/croissance-base-perte.md`. Sortie 3 si le
gel manque ou si aucune lecture n'a repondu : rien n'est alors ecrit.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yfinance as yf

from app.cache import Cache
from app.services.ticker_mapping import resolve_quote_ticker
from app.services.yfinance_service import YFinanceService, _frame_by_period

FROZEN = Path("docs/phase0/croissance-base-perte.json")

# Releves au MCP le 2026-12-05 (`portfolio_summary`, `watchlist`).
HELD = ("RIO", "AIXA", "EOG", "TMDX", "AIXA.DE", "TTAN")
WATCHED = ("NAVN", "6525.T", "RS", "MPWR", "KEX", "ARDX", "TTAN")

PERIODS = ("0q", "+1q", "0y", "+1y")
TOLERANCE = 0.02
SHARE = 0.90


def panel() -> list[str]:
    seen: dict[str, None] = {}
    for symbol in HELD + WATCHED:
        seen.setdefault(resolve_quote_ticker(symbol).upper(), None)
    return list(seen)


def read(service: YFinanceService, symbol: str) -> dict:
    ticker = yf.Ticker(symbol, session=service.session)
    growth = _frame_by_period(ticker.growth_estimates)
    calls: list[str] = []
    original = service.session.request

    def counted(*args, **kwargs):
        calls.append("request")
        return original(*args, **kwargs)

    service.session.request = counted
    try:
        earnings = _frame_by_period(ticker.earnings_estimate)
    finally:
        service.session.request = original
    # Releve ajoute apres C2, sans seuil : la devise n'est pas une colonne du
    # tableau, elle ne se lit que dans le brut `earningsEstimate`.
    currencies = {
        item["period"]: (item.get("earningsEstimate") or {}).get("earningsCurrency")
        for item in ticker._analysis._earnings_trend or []  # noqa: SLF001
        if item.get("period")
    }
    return {"symbol": symbol, "growth": growth, "earnings": earnings,
            "currencies": currencies, "added_requests": len(calls)}


async def fetch() -> int:
    service = YFinanceService(cache=Cache())
    lines = []
    try:
        for symbol in panel():
            try:
                lines.append(read(service, symbol))
            except Exception as exc:  # noqa: BLE001
                lines.append({"symbol": symbol, "error": type(exc).__name__})
    finally:
        await service.close()
    if not any(line.get("growth") for line in lines):
        print("aucune lecture n'a repondu : rien d'ecrit")
        return 3
    FROZEN.write_text(
        json.dumps({"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "held": HELD, "watched": WATCHED, "lines": lines},
                   indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return judge()


def judge() -> int:
    if not FROZEN.exists():
        print("gel absent : lancer --fetch")
        return 3
    lines = json.loads(FROZEN.read_text(encoding="utf-8"))["lines"]
    published = read_base = matched = added = 0
    not_positive, unread, apart, currencies = [], [], [], set()
    for line in lines:
        if "error" in line:
            print(f"  {line['symbol']} : lecture en erreur {line['error']}")
            continue
        added += line["added_requests"]
        for period in PERIODS:
            trend = (line["growth"].get(period) or {}).get("stockTrend")
            if trend is None:
                continue
            published += 1
            row = line["earnings"].get(period) or {}
            base, avg = row.get("yearAgoEps"), row.get("avg")
            currencies.add((line.get("currencies") or {}).get(period))
            tag = f"{line['symbol']} {period}"
            if base is None:
                unread.append(tag)
                continue
            read_base += 1
            if base <= 0:
                not_positive.append(f"{tag} base {base} avg {avg} publie {round(trend, 4)}")
            if base != 0 and avg is not None and (
                abs((avg - base) / abs(base) - trend) <= TOLERANCE * max(1.0, abs(trend))
            ):
                matched += 1
            else:
                apart.append(f"{tag} base {base} avg {avg} publie {round(trend, 4)}")
    if not published:
        print("aucun pourcentage publie : rien a juger")
        return 3
    c1 = read_base / published
    c2 = matched / read_base if read_base else 0.0
    print(f"titres {len(lines)}, periodes a pourcentage publie {published}")
    print(f"C1 base lue {read_base}/{published} = {c1:.1%} ; non lues {unread}")
    print(f"C2 base coherente {matched}/{read_base} = {c2:.1%} ; ecarts {apart}")
    print(f"C3 requetes ajoutees {added}")
    print(f"devises des lignes {sorted(str(c) for c in currencies)}")
    print(f"base negative ou nulle {len(not_positive)} :")
    for item in not_positive:
        print(f"  {item}")
    passed = c1 >= SHARE and c2 >= SHARE and added == 0
    print("passe" if passed else "refuse")
    return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    sys.exit(asyncio.run(fetch()) if parser.parse_args().fetch else judge())
