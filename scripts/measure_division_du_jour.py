"""D134-0 — le jour d'une division d'actions, la cotation mêle-t-elle deux échelles ?

    python -m scripts.measure_division_du_jour collecte --passages 12 --pause 240
    python -m scripts.measure_division_du_jour analyse

`collecte` (réseau) ajoute ses lectures au gel `docs/phase0/division-du-jour.json`
après chaque passage ; `analyse` (hors réseau) le relit.

Point de départ, lu au MCP le 2026-12-07 à 14:30 UTC : `SITM`, division 3 pour 1
datée du jour, sort à 141,44 $ (cours du 04/12 déjà divisé) contre une veille de
472,50 $ (non divisée), donc -70,07 % en tête des baisses ; sa série quotidienne
ne compte plus qu'une ou deux lignes. `SITM` a servi à écrire ces critères : il
est lu, mais ne compte dans aucun d'eux.

Panel, par règle : toutes les lignes de place `US` du calendrier servi
(`markets_splits_calendar`, lu à 14:28 UTC) datées du 2026-12-07, plus les lignes
`US` du 2026-12-08 (témoins : leur division n'est pas encore passée).

## Critères, fixés AVANT de lire une autre ligne que `SITM`

Un cours est « à deux échelles » quand il sort de [plus bas, plus haut] de sa
propre séance (tolérance 0,5 %) et que cours x rapport y rentre.

- C1 : nombre de lignes du 07/12 à deux échelles, au premier passage et à un
  passage quelconque. Une seule hors `SITM` suffit à dire que le défaut n'est
  pas propre à un titre ; zéro, et la règle ne se code pas sur `SITM` seul.
- C2 : témoins du 08/12 à deux échelles. Attendu 0 ; un seul, et la détection
  confond autre chose avec une division.
- C3 : durée. Heure du dernier passage où chaque ligne est à deux échelles, et
  date de son cours à ce moment (séance d'avant ou séance du jour).
- C4 : série quotidienne sur `3mo`, en nombre de lignes à clôture présente.
  Moins de 40 (trois mois en comptent une soixantaine) = historique amputé ;
  compté sur les lignes du jour et sur les témoins.

Une lecture en erreur est gardée avec le nom de l'erreur, jamais complétée.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parent.parent
FREEZE = REPO / "docs" / "phase0" / "division-du-jour.json"
SPLIT_DAY = "2026-12-07"
WITNESS_DAY = "2026-12-08"
SEEN_BEFORE = "SITM"
# symbole : (date « payable on », actions nouvelles, actions anciennes)
PANEL = {
    "SITM": (SPLIT_DAY, 3, 1),
    "ABTS": (SPLIT_DAY, 1, 22),
    "ACP": (SPLIT_DAY, 1, 4),
    "CIGL": (SPLIT_DAY, 1, 15),
    "FRSX": (SPLIT_DAY, 1, 10),
    "JMBRF": (SPLIT_DAY, 1, 10),
    "LABT": (SPLIT_DAY, 1, 17),
    "MYND": (SPLIT_DAY, 1, 7),
    "OGEN": (SPLIT_DAY, 1, 6),
    "RYDE": (SPLIT_DAY, 1, 150),
    "VIVS": (SPLIT_DAY, 1, 20),
    "VWAV": (SPLIT_DAY, 1, 200),
    "YMAT": (SPLIT_DAY, 1, 10),
    "APRE": (WITNESS_DAY, 1, 8),
    "RC": (WITNESS_DAY, 1, 10),
}
FIELDS = (
    "regularMarketPrice",
    "regularMarketTime",
    "regularMarketPreviousClose",
    "previousClose",
    "regularMarketChangePercent",
    "regularMarketOpen",
    "regularMarketDayLow",
    "regularMarketDayHigh",
    "regularMarketVolume",
    "fiftyTwoWeekLow",
    "fiftyTwoWeekHigh",
    "marketCap",
    "sharesOutstanding",
    "marketState",
    "lastSplitDate",
    "lastSplitFactor",
)
TOLERANCE = 0.005
MIN_DAILY_ROWS = 40


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(symbol: str) -> dict:
    import yfinance as yf

    row: dict = {"read_at": _now()}
    ticker = yf.Ticker(symbol)
    try:
        info = ticker.info or {}
        row["quote"] = {k: info.get(k) for k in FIELDS}
    except Exception as e:  # noqa: BLE001 — l'erreur est une lecture, gardée nommée
        row["quote_error"] = type(e).__name__
    try:
        bars = ticker.history(period="3mo", interval="1d", auto_adjust=False)
        closes = bars["Close"].dropna() if len(bars) else []
        row["daily"] = {
            "rows": len(bars),
            "closes": len(closes),
            "last": [
                [str(i.date()), None if c != c else round(float(c), 6), float(s)]
                for i, c, s in zip(
                    bars.index[-4:], bars["Close"][-4:], bars["Stock Splits"][-4:]
                )
            ]
            if len(bars)
            else [],
        }
    except Exception as e:  # noqa: BLE001
        row["daily_error"] = type(e).__name__
    return row


def collecte(passages: int, pause: int) -> int:
    frozen = json.loads(FREEZE.read_text(encoding="utf-8")) if FREEZE.exists() else []
    for n in range(passages):
        reading = {"started_at": _now(), "rows": {s: _read(s) for s in PANEL}}
        if all("quote" not in r for r in reading["rows"].values()):
            sys.stdout.write("aucune cotation lue, rien d'ecrit\n")
            return 3
        frozen.append(reading)
        FREEZE.write_text(
            json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        sys.stdout.write(f"passage {n + 1}/{passages} {reading['started_at']}\n")
        sys.stdout.flush()
        if n + 1 < passages:
            time.sleep(pause)
    return 0


def two_scales(quote: dict, ratio: float) -> bool | None:
    """Vrai si le cours sort de sa séance et que cours x rapport y rentre."""
    price = quote.get("regularMarketPrice")
    low, high = quote.get("regularMarketDayLow"), quote.get("regularMarketDayHigh")
    if not price or not low or not high:
        return None

    def inside(value: float) -> bool:
        return low * (1 - TOLERANCE) <= value <= high * (1 + TOLERANCE)

    return not inside(price) and inside(price * ratio)


def _price_date(quote: dict) -> str | None:
    ts = quote.get("regularMarketTime")
    if not isinstance(ts, (int, float)):
        return None
    moment = datetime.fromtimestamp(ts, timezone.utc)
    return moment.astimezone(ZoneInfo("America/New_York")).date().isoformat()


def analyse() -> int:
    frozen = json.loads(FREEZE.read_text(encoding="utf-8"))
    sys.stdout.write(
        f"{len(frozen)} passages, {frozen[0]['started_at']} a {frozen[-1]['started_at']}\n"
    )
    for symbol, (day, new, old) in PANEL.items():
        states, rows, last = [], [], None
        for reading in frozen:
            row = reading["rows"][symbol]
            quote = row.get("quote") or {}
            state = two_scales(quote, new / old)
            states.append({True: "X", False: ".", None: "?"}[state])
            rows.append((row.get("daily") or {}).get("closes"))
            if state:
                last = (row["read_at"], _price_date(quote))
        first = frozen[0]["rows"][symbol].get("quote") or {}
        short = sum(1 for r in rows if r is not None and r < MIN_DAILY_ROWS)
        role = "vu avant" if symbol == SEEN_BEFORE else ("jour" if day == SPLIT_DAY else "temoin")
        sys.stdout.write(
            f"{symbol:6} {role:8} {new}/{old} {''.join(states)} dernier={last} | "
            f"1er: cours {first.get('regularMarketPrice')} du {_price_date(first)} "
            f"veille {first.get('regularMarketPreviousClose')} "
            f"var {first.get('regularMarketChangePercent')} | "
            f"clotures 3mo {rows[0]}..{rows[-1]}, amputee {short}/{len(rows)}\n"
        )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mesure", choices=("collecte", "analyse"))
    parser.add_argument("--passages", type=int, default=1)
    parser.add_argument("--pause", type=int, default=240)
    args = parser.parse_args()
    if args.mesure == "collecte":
        return collecte(args.passages, args.pause)
    return analyse()


if __name__ == "__main__":
    sys.exit(main())
