"""D225-0 : la devise des previsions d'analystes contre la devise des comptes.

    python -m scripts.measure_estimate_currency --fetch   # fige le panel (reseau)
    python -m scripts.measure_estimate_currency           # relit le gel

Meme source que le service (`yfinance_service` : `_analysis._earnings_trend`),
lue brute : `earningsEstimate.earningsCurrency` et `revenueEstimate.revenueCurrency`
face a `info.financialCurrency`, que `normalize.yfinance_estimates_to_fmp`
servait jusqu'ici sous `reportedCurrency`.

Ecrit AVANT la lecture : un titre est « en ecart » quand une des deux devises du
consensus differe de `financialCurrency`. Controle : AAPL, ou les trois sont USD.
"""
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "estimate-currency.json"

# Titres nommes par l'audit du 2026-12-19 (VALE3.SA, INFY.NS), portefeuille et
# watchlist (MCP, 2026-11-28), plus des cotes hors dollar.
PANEL = [
    "AAPL", "VALE3.SA", "INFY.NS", "RIO", "RIO.L", "AIXA.DE", "EOG", "TMDX",
    "6525.T", "RS", "MPWR", "NVO", "7203.T", "SAP.DE", "TSM", "BABA",
]
CONTROL = "AAPL"
PERIODS = ("0y", "+1y")


def _trend_currencies(trend):
    out = {}
    for item in trend if isinstance(trend, list) else []:
        if isinstance(item, dict) and item.get("period") in PERIODS:
            out[item["period"]] = {
                "earnings": (item.get("earningsEstimate") or {}).get("earningsCurrency"),
                "revenue": (item.get("revenueEstimate") or {}).get("revenueCurrency"),
            }
    return out


def fetch_one(symbol):
    import yfinance

    ticker = yfinance.Ticker(symbol)
    ticker.earnings_estimate  # noqa: B018 - charge `_earnings_trend`
    trend = ticker._analysis._earnings_trend  # noqa: SLF001
    info = ticker.info or {}
    return {
        "symbol": symbol,
        "financialCurrency": info.get("financialCurrency"),
        "quoteCurrency": info.get("currency"),
        "periods": _trend_currencies(trend),
    }


def fetch():
    rows, errors = [], {}
    for symbol in PANEL:
        try:
            rows.append(fetch_one(symbol))
        except Exception as e:  # noqa: BLE001
            errors[symbol] = f"{type(e).__name__}: {e}"
    if len(errors) == len(PANEL):
        sys.stdout.write("aucun titre lu, rien d'ecrit\n")
        return 3
    OUT.write_text(json.dumps({"rows": rows, "errors": errors}, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    return 0


def gaps(rows):
    out = []
    for row in rows:
        for label, pair in row["periods"].items():
            for kind in ("earnings", "revenue"):
                value = pair.get(kind)
                if value is not None and row["financialCurrency"] is not None \
                        and value != row["financialCurrency"]:
                    out.append((row["symbol"], label, kind, value, row["financialCurrency"]))
    return out


def report():
    data = json.loads(OUT.read_text(encoding="utf-8"))
    rows = data["rows"]
    found = gaps(rows)
    for symbol, label, kind, value, financial in found:
        sys.stdout.write(f"ECART {symbol} {label} {kind}={value} financialCurrency={financial}\n")
    silent = [r["symbol"] for r in rows
              if any(p.get(k) is None for p in r["periods"].values() for k in ("earnings", "revenue"))]
    titres = sorted({s for s, *_ in found})
    sys.stdout.write(f"{len(rows)} titres lus, {len(titres)} en ecart : {titres}\n")
    sys.stdout.write(f"devise du consensus absente chez Yahoo : {silent}\n")
    control = [r for r in rows if r["symbol"] == CONTROL]
    ok = bool(control) and not any(g[0] == CONTROL for g in found)
    sys.stdout.write(f"controle {CONTROL} sans ecart : {ok}\n")
    if data["errors"]:
        sys.stdout.write(f"erreurs : {data['errors']}\n")
    return 0 if ok else 1


def main(argv):
    return fetch() if "--fetch" in argv else report()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
