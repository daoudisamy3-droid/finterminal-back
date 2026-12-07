"""D137, Phase 0 — où lire un plan de divisions entier, et que coûte un plan vide ?

    python -m scripts.measure_plan_divisions collecte
    python -m scripts.measure_plan_divisions analyse

`collecte` (réseau) écrit `docs/phase0/plan-divisions.json` ; `analyse` (hors
réseau) le relit. Sort en 3, sans rien écrire, si le témoin `NVDA` est muet.

Panel, par règle : les titres gelés par D134 (`division-historique.json` :
calendrier des divisions du 23/11 au 16/12, et témoins), plus `SPLITTERS`, des
titres à divisions multiples ou anciennes, places non américaines comprises.

Par titre, au même instant : le plan servi aujourd'hui (`Ticker.splits`, tiré du
quotidien), et les événements `splits` de la réponse BRUTE de Yahoo, en
quotidien et en mensuel, chacun au jour de la place (`exchangeTimezoneName`). La
série mensuelle de yfinance range une division au premier du mois ; la réponse
brute porte son instant.

## Critères, fixés AVANT lecture

- S1. Titres entiers (règle D134 non déclenchée) : le plan mensuel brut égale le
  plan servi, date ET rapport, sur TOUS. Chaque écart se lit à la main. Un écart
  non expliqué, et le mensuel ne remplace rien.
- S2. Titres amputés : le plan mensuel contient tout le plan quotidien brut, et
  la division du calendrier quand sa date est passée ou d'aujourd'hui.
- S3. Nombre de plans portant une division FUTURE (après aujourd'hui, à la
  place). Au moins un : elle doit être écartée, le cours n'étant pas divisé.
- S4. Livre factice (10 `NVDA` achetées le 2024-01-02, division 10 pour 1 le
  2024-06-10), vrai `PortfolioService`, plan lu réseau coupé puis rétabli.
  Défaut confirmé si la valeur servie reste divisée par 10 après le retour, et si
  l'entrée est écrite pour 86 400 s. Même lecture des dividendes, qui sortent de
  la même série : statut servi et durée écrite.
- S5. La lecture brute distingue les trois états : réseau coupé → exception ;
  symbole inconnu → 404 ; titre sans division → réponse entière, plan vide.

Décision : S1, S2 et S5 tenus, `get_splits` lit le mensuel brut et lève sur une
panne. Sinon il lève sur une série vide ou amputée, sans autre source.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from scripts.measure_division_historique import FREEZE as D134
from scripts.measure_division_historique import WITNESSES, rule

OUT = D134.with_name("plan-divisions.json")
SPLITTERS = (
    "NVDA", "TSLA", "GE", "KO", "WMT", "AMZN", "GOOGL", "AVGO", "CMG", "SONY", "TM", "NVO",
    "7203.T", "8035.T", "9984.T", "MC.PA", "AIR.PA", "SAP.DE", "ASML.AS", "NOVO-B.CO",
    "BHP.L", "VOD.L", "RELIANCE.NS", "0700.HK", "SHOP.TO", "CBA.AX", "SPUS", "SMH",
)
URL = "https://query2.finance.yahoo.com/v8/finance/chart/{}"


def raw_plan(session: Any, symbol: str, interval: str) -> dict[str, Any]:
    now = int(datetime.now(timezone.utc).timestamp())
    response = session.get(
        URL.format(symbol),
        params={"period1": now - 3122064000, "period2": now, "interval": interval, "events": "splits"},
        timeout=20,
    )
    if response.status_code != 200:
        return {"status": response.status_code}
    result = response.json()["chart"]["result"][0]
    zone = ZoneInfo(result["meta"]["exchangeTimezoneName"])
    events = ((result.get("events") or {}).get("splits") or {}).values()
    origin = datetime(1970, 1, 1, tzinfo=timezone.utc)
    return {
        "status": 200,
        "candles": len(result.get("timestamp") or []),
        "first_trade": result["meta"].get("firstTradeDate"),
        "plan": sorted(
            [
                str((origin + timedelta(seconds=e["date"])).astimezone(zone).date()),
                e["numerator"] / e["denominator"],
            ]
            for e in events
        ),
    }


def _read(symbol: str) -> dict[str, Any]:
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    row: dict[str, Any] = {}
    session = curl_requests.Session(impersonate="chrome124")
    try:
        ticker = yf.Ticker(symbol, session=session)
        row["served"] = sorted([str(i.date()), float(r)] for i, r in ticker.splits.items())
        frame = ticker.history(period="1y", interval="1d", auto_adjust=False)
        row["daily_1y"] = [str(i.date()) for i, c in zip(frame.index, frame["Close"]) if c == c]
        row["first_trade"] = (ticker.history_metadata or {}).get("firstTradeDate")
        frame = ticker.history(period="1y", interval="1mo", auto_adjust=False)
        row["monthly"] = [
            [str(i.date()), None if v != v else float(v)] for i, v in zip(frame.index, frame["Volume"])
        ]
    except Exception as e:  # noqa: BLE001 — l'erreur est une lecture, gardée nommée
        row["error"] = f"{type(e).__name__}: {e}"[:160]
    for interval in ("1d", "1mo"):
        try:
            row[f"raw_{interval}"] = raw_plan(session, symbol, interval)
        except Exception as e:  # noqa: BLE001 — idem
            row[f"raw_{interval}"] = {"status": f"{type(e).__name__}: {e}"[:160]}
    return row


async def _book() -> dict[str, Any]:
    """S4 et S5 : le vrai service sur un livre factice, réseau coupé puis rétabli."""
    from curl_cffi import requests as curl_requests

    from app.services.fx import FXService
    from app.services.portfolio_service import PortfolioService
    from scripts.measure_prix_manquant_cache import DeadSession, MemoryCache, service

    cache = MemoryCache()
    live = service(cache, curl_requests.Session(impersonate="chrome124"))
    dead = service(cache, DeadSession(impersonate="chrome124"))
    line = {
        "id": 1, "ticker": "NVDA", "company": "NVIDIA", "isin": None, "date": "2024-01-02",
        "transaction_type": "BUY", "quantity": 10.0, "unit_price": 481.68, "fees": 0.0,
        "currency": "USD", "fx_rate_to_eur": 0.91, "dividend_amount": None, "net_cash_flow": None,
    }

    class Book(PortfolioService):
        async def _load_transactions(self, db: Any) -> list[dict[str, Any]]:
            return [dict(line)]

    class NoUniverse:
        """Les secteurs, seule lecture de base qui reste : aucune ligne."""

        async def execute(self, _: Any) -> "NoUniverse":
            return self

        def mappings(self) -> "NoUniverse":
            return self

        def all(self) -> list[Any]:
            return []

    async def read() -> dict[str, Any]:
        summary = await Book(cache, FXService(cache), live).get_portfolio_summary(NoUniverse())  # type: ignore[arg-type]
        row = summary["open_positions"][0]
        return {
            k: row[k]
            for k in ("quantity", "current_price_native", "current_value_native", "capital_pnl_pct",
                      "split_adjusted", "dividends_native", "dividends_status")
        }

    out: dict[str, Any] = {}
    for name in ("get_splits", "get_dividends"):
        try:
            out[f"coupe_{name}"] = f"rendu ({len(await getattr(dead, name)('NVDA'))})"
        except Exception as e:  # noqa: BLE001 — la classe d'erreur EST la lecture
            out[f"coupe_{name}"] = type(e).__name__
    out["durees"] = dict(cache.ttl)
    # yfinance garde la dernière session dans un singleton : `Ticker(session=)` la repose.
    out["apres_retour"] = await read()
    cache.drop("SPLITS", "DIVIDENDS")
    out["plan_retabli"] = await read()
    try:
        raw_plan(dead.session, "NVDA", "1mo")
        out["brut_coupe"] = "rendu"
    except Exception as e:  # noqa: BLE001 — idem
        out["brut_coupe"] = type(e).__name__
    out["brut_inconnu"] = raw_plan(live.session, "ZZZQQX", "1mo")
    out["brut_sans_division"] = raw_plan(live.session, "TTAN", "1mo")
    return out


def collecte() -> int:
    frozen = json.loads(D134.read_text(encoding="utf-8"))
    symbols = list(dict.fromkeys([*frozen["rows"], *WITNESSES, *SPLITTERS]))
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    book = asyncio.run(_book())
    with ThreadPoolExecutor(4) as pool:
        rows = dict(zip(symbols, pool.map(_read, symbols)))
    if not rows["NVDA"].get("served"):
        sys.stdout.write("temoin NVDA muet, rien d'ecrit\n")
        return 3
    OUT.write_text(
        json.dumps(
            {"started_at": started, "splits": frozen["splits"], "book": book, "rows": rows},
            separators=(",", ":"), ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return analyse()


def analyse() -> int:
    data = json.loads(OUT.read_text(encoding="utf-8"))
    today = date.fromisoformat(data["started_at"][:10])
    tally = dict.fromkeys(("entiers", "egaux", "avec_division", "amputes", "s2_tenus", "futures", "non_lus"), 0)
    for symbol, row in data["rows"].items():
        monthly, daily = row["raw_1mo"].get("plan"), row["raw_1d"].get("plan")
        if monthly is None or "error" in row:
            tally["non_lus"] += 1
            sys.stdout.write(f"  NON LU {symbol} {row.get('error')} {row['raw_1mo']['status']}\n")
            continue
        future = [e for e in monthly + (daily or []) if date.fromisoformat(e[0]) > today]
        if future:
            tally["futures"] += 1
            sys.stdout.write(f"  FUTURE {symbol} {future}\n")
        if rule(row, today)[1]:
            tally["amputes"] += 1
            split = data["splits"].get(symbol)
            due = split is not None and date.fromisoformat(split[0]) <= today
            held = all(e in monthly for e in daily or []) and (
                not due or any(e[0] == split[0] for e in monthly)
            )
            tally["s2_tenus"] += held
            sys.stdout.write(
                f"  AMPUTE {symbol} tenu={held} calendrier={split} servi={row['served']} "
                f"brut_1d={daily} brut_1mo={monthly}\n"
            )
            continue
        tally["entiers"] += 1
        tally["avec_division"] += bool(monthly)
        same = [(d, round(r, 6)) for d, r in monthly] == [(d, round(r, 6)) for d, r in row["served"]]
        tally["egaux"] += same
        if not same:
            sys.stdout.write(
                f"  ECART {symbol} calendrier={data['splits'].get(symbol)} "
                f"servi-mensuel={[e for e in row['served'] if e not in monthly]} "
                f"mensuel-servi={[e for e in monthly if e not in row['served']]}\n"
            )
    sys.stdout.write(f"{tally}\n")
    for key, value in data["book"].items():
        sys.stdout.write(f"{key.encode('ascii', 'replace').decode()} : {value}\n")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mesure", choices=("collecte", "analyse"))
    sys.exit(collecte() if parser.parse_args().mesure == "collecte" else analyse())
