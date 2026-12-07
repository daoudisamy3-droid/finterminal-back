"""D133 — plus haut et plus bas sur 52 semaines : clôtures ou extrêmes en séance ?

Décision et mesures : `docs/phase0/base-52-semaines.md`.

    python -m scripts.measure_base_52_semaines collecte --served mesures/d133-servi.json
    python -m scripts.measure_base_52_semaines analyse

`collecte` (réseau) lit un an de séances par symbole, comme le service
(`auto_adjust=False`, session `chrome124`), et n'en garde que les extrêmes des
deux bases, plus `fiftyTwoWeekHigh` / `Low` de Yahoo. `--served` apporte ce que
la production sert au même moment, transcrit du MCP `ticker_quote` :
`{symbole: {"source": …, "yearHigh": …, "yearLow": …}}`. Le tout va au gel
`docs/phase0/base-52-semaines.json`, que `analyse` relit hors réseau.

## Critères, fixés AVANT la lecture

Un extrême est DISCRIMINANT quand les deux bases s'écartent de plus de 0,1 % ;
il « s'accorde » à une base quand il en est à 0,1 % au plus.

- C1, par source de cotation (Yahoo, écran Yahoo, FMP, TwelveData) : la base
  est nommée `intraday` si au moins 5 titres la portent, qu'au moins 90 % des
  extrêmes discriminants s'accordent aux extrêmes de séance, et qu'aucun ne
  s'accorde aux clôtures. `close` par la règle symétrique. Sinon la base reste
  `null` avec sa raison : jamais devinée d'une autre source.
- C2 : l'écart entre les deux bases dépasse 0,5 % sur au moins un quart des
  titres (portefeuille et liste suivie). Sinon une phrase de description
  suffit, sans champ.
- C3 : nommer la base suffit, sans servir une seconde paire d'extrêmes, si
  Yahoo sert déjà les extrêmes de séance (donc `ticker_quote`) pour au moins
  90 % des titres et des indices affichés sur clôtures.

Les symboles de moins de 350 jours d'historique sont écartés et nommés (garde
de `app/services/watchlist.py`). Sortie 3, rien d'écrit, si un symbole du
panel ne répond pas.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FREEZE = REPO / "docs" / "phase0" / "base-52-semaines.json"

#: Portefeuille et liste suivie au 2026-12-07 (MCP).
HELD_AND_WATCHED = (
    "RIO", "AIXA.DE", "EOG", "TMDX", "TTAN",
    "NAVN", "MPWR", "KEX", "ARDX", "6525.T", "ATRC",
)
#: Témoins : de quoi atteindre cinq titres servis par FMP.
WITNESSES = ("AAPL", "MSFT", "NVDA", "KO", "JPM", "XOM", "DIS", "WMT")
MIN_SPAN_DAYS = 350
TOLERANCE = 0.001
MATERIAL = 0.005


def _extremes(yf, session, symbol: str) -> dict | None:
    df = yf.Ticker(symbol, session=session).history(period="1y", auto_adjust=False)
    df = df[df["Close"].notna()]
    if df.empty:
        return None
    # Une ligne à 0 est un prix absent (D121), pas un plus bas.
    lows, highs = df["Low"][df["Low"] > 0], df["High"][df["High"] > 0]
    return {
        "first": df.index[0].date().isoformat(),
        "last": df.index[-1].date().isoformat(),
        "span_days": (df.index[-1] - df.index[0]).days,
        "close_high": float(df["Close"].max()),
        "close_low": float(df["Close"].min()),
        "session_high": float(highs.max()),
        "session_low": float(lows.min()),
        "zero_rows": int(len(df) - min(len(lows), len(highs))),
    }


def collecte(served_path: str) -> int:
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    from app.services.yfinance_service import YFinanceService

    served = json.loads(Path(served_path).read_text(encoding="utf-8"))
    session = curl_requests.Session(impersonate="chrome124")
    rows: list[dict] = []
    groups = (
        ("title", HELD_AND_WATCHED),
        ("witness", WITNESSES),
        ("index", tuple(YFinanceService.YAHOO_INDICES.values())),
    )
    try:
        for group, symbols in groups:
            for symbol in symbols:
                row = _extremes(yf, session, symbol)
                if row is None:
                    sys.stdout.write(f"{symbol} sans seance\n")
                    return 3
                info = yf.Ticker(symbol, session=session).info or {}
                rows.append({
                    "symbol": symbol, "group": group, **row,
                    "yahoo": [info.get("fiftyTwoWeekHigh"), info.get("fiftyTwoWeekLow")],
                    "served": served.get(symbol),
                })
        quotes = (yf.screen("most_actives", count=25, session=session) or {}).get("quotes") or []
        for q in quotes:
            row = _extremes(yf, session, q["symbol"])
            if row is not None:
                rows.append({
                    "symbol": q["symbol"], "group": "screen", **row,
                    "yahoo": [q.get("fiftyTwoWeekHigh"), q.get("fiftyTwoWeekLow")],
                    "served": None,
                })
    except Exception as e:  # noqa: BLE001 — une panne sort en 3
        sys.stdout.write(f"source illisible : {type(e).__name__}\n")
        return 3
    FREEZE.write_text(json.dumps({
        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rows": rows,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"{len(rows)} symboles au gel\n")
    return 0


def _near(a: float, b: float) -> bool:
    return abs(a / b - 1) <= TOLERANCE


def c1(pairs: list[tuple[dict, list]]) -> dict:
    """Base d'une source : `pairs` = (ligne du gel, [plus haut, plus bas] servis)."""
    titles, intraday, close, neither, tested = set(), 0, 0, [], 0
    for row, values in pairs:
        for side, value in zip(("high", "low"), values):
            on_close, on_session = row[f"close_{side}"], row[f"session_{side}"]
            if value is None or _near(on_close, on_session):
                continue
            titles.add(row["symbol"])
            tested += 1
            if _near(value, on_session):
                intraday += 1
            elif _near(value, on_close):
                close += 1
            else:
                neither.append(f"{row['symbol']}:{side}")
    basis = None
    if len(titles) >= 5 and tested:
        if intraday >= 0.9 * tested and not close:
            basis = "intraday"
        elif close >= 0.9 * tested and not intraday:
            basis = "close"
    return {"titles": len(titles), "tested": tested, "intraday": intraday,
            "close": close, "neither": neither, "basis": basis}


def gap(row: dict) -> float:
    """Le plus grand des deux écarts entre bases, en fraction."""
    return max(row["session_high"] / row["close_high"] - 1,
               1 - row["session_low"] / row["close_low"])


def analyse() -> int:
    frozen = json.loads(FREEZE.read_text(encoding="utf-8"))
    kept = [r for r in frozen["rows"] if r["span_days"] >= MIN_SPAN_DAYS]
    short = sorted({r["symbol"] for r in frozen["rows"]} - {r["symbol"] for r in kept})
    sys.stdout.write(f"lu a {frozen['read_at']} ; moins d'un an : {short}\n")

    sources: dict[str, list] = {
        "yahoo titres": [(r, r["yahoo"]) for r in kept if r["group"] in ("title", "witness")],
        "yahoo indices": [(r, r["yahoo"]) for r in kept if r["group"] == "index"],
        "yahoo ecran": [(r, r["yahoo"]) for r in kept if r["group"] == "screen"],
    }
    for r in kept:
        if r["served"]:
            sources.setdefault(f"servi {r['served']['source']}", []).append(
                (r, [r["served"].get("yearHigh"), r["served"].get("yearLow")]))
    for name, pairs in sources.items():
        sys.stdout.write(f"C1 {name}: {c1(pairs)}\n")

    for group in ("title", "index"):
        rows = [r for r in kept if r["group"] == group]
        gaps = {r["symbol"]: round(100 * gap(r), 2) for r in rows}
        over = sum(1 for r in rows if gap(r) > MATERIAL)
        sys.stdout.write(
            f"C2 {group}: {over}/{len(rows)} au-dessus de 0,5 %, "
            f"mediane {statistics.median(gaps.values())} %, {gaps}\n")
    shown = [r for r in kept if r["group"] in ("title", "index")]
    have = sum(1 for r in shown if None not in r["yahoo"])
    sys.stdout.write(f"C3 extremes de seance servis par Yahoo: {have}/{len(shown)}\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mesure", choices=("collecte", "analyse"))
    parser.add_argument("--served")
    args = parser.parse_args()
    if args.mesure == "collecte":
        if not args.served:
            parser.error("--served est requis")
        return collecte(args.served)
    return analyse()


if __name__ == "__main__":
    sys.exit(main())
