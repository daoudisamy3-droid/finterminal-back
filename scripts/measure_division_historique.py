"""D134-0, seconde mesure — combien de jours dure l'amputation, et la reconnaît-on ?

    python -m scripts.measure_division_historique collecte
    python -m scripts.measure_division_historique analyse

`collecte` (réseau) écrit `docs/phase0/division-historique.json` ; `analyse`
(hors réseau) le relit. La première mesure (`measure_division_du_jour`) a vu
11 lignes sur 12 amputées le jour de la division et 2 sur 2 la veille. Attendre
le lendemain ne daterait qu'un cas : on lit ici, au même instant, des titres
dont la division est passée ou à venir de quelques jours.

Panel, par règle : calendrier des divisions de Yahoo (`YahooSplitsClient`), du
2026-11-23 au 2026-12-16, lignes au rapport lisible. Par date : les 12 premiers
symboles `US` et les 6 premiers hors `US`, dans l'ordre alphabétique. Témoins
sans division : `WITNESSES`, lignes suivies, indices, et titres récents.

Par titre : clôtures quotidiennes sur `3mo` et `1y`, jours distincts des barres
d'une heure sur `3mo`, bougies mensuelles sur `1y`, première cotation déclarée.

## Critères, fixés AVANT lecture

VÉRITÉ, sans regarder la division : un titre est amputé quand ses barres d'une
heure couvrent au moins 20 jours distincts de plus que ses clôtures
quotidiennes sur trois mois. Barres d'une heure absentes : non jugé, compté.

RÈGLE candidate, sur la seule période demandée (`1y`) :
  soupçon (sans requête de plus) : moins de la moitié des jours de semaine
  entre le début attendu (début de la période, ou première cotation si elle est
  plus récente) et aujourd'hui ont une clôture, pour 20 jours de semaine au
  moins ;
  preuve (une requête, au seul cas de soupçon) : au moins un mois civil CLOS,
  commencé après le début attendu, a une bougie mensuelle à volume non nul et
  aucune clôture quotidienne... ou moins de la moitié de ses jours de semaine.

- D1 durée : part des titres amputés par écart en jours entre la division et la
  lecture. Dernier écart négatif et premier écart positif où un titre l'est.
- D2 : la règle retrouve au moins 95 % des amputés.
- D3 : zéro faux positif parmi les non amputés jugés. Un seul, et il se lit à
  la main : la vérité ou la règle a tort, et on dit laquelle.
- D4 : témoins sans division amputés. Attendu 0 ; sinon l'absence ne peut pas
  être attribuée à une division sans la lire au calendrier.

Décision : D2 et D3 tenus, la lecture d'historique refuse une série amputée en
la nommant ; sinon rien ne se code sur cette règle. Le message ne cite une
division que si le calendrier la porte.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FREEZE = REPO / "docs" / "phase0" / "division-historique.json"
START, END = date(2026, 11, 23), date(2026, 12, 16)
PER_DAY = {"US": 12, "other": 6}
WITNESSES = (
    "TMDX", "TTAN", "RIO", "AIXA.DE", "EOG", "NVO", "CRWD", "MPWR", "ARDX", "KEX",
    "6525.T", "BHP.AX", "RIO.L", "AAPL", "ISDW.L", "^GSPC", "^KS11", "GC=F", "EURUSD=X",
)
MIN_WEEKDAYS = 20


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(symbol: str) -> dict:
    import yfinance as yf

    row: dict = {"read_at": _now()}
    ticker = yf.Ticker(symbol)

    def history(name: str, period: str, interval: str):
        try:
            return ticker.history(period=period, interval=interval, auto_adjust=False)
        except Exception as e:  # noqa: BLE001 — l'erreur est une lecture, gardée nommée
            row[f"{name}_error"] = f"{type(e).__name__}: {e}"[:160]
            return None

    for name, period in (("daily_3mo", "3mo"), ("daily_1y", "1y")):
        frame = history(name, period, "1d")
        if frame is not None:
            row[name] = (
                [str(i.date()) for i, c in zip(frame.index, frame["Close"]) if c == c]
                if len(frame)
                else []
            )
            if name == "daily_1y":
                meta = ticker.history_metadata or {}
                row["first_trade"] = meta.get("firstTradeDate")
                row["instrument_type"] = meta.get("instrumentType")
    frame = history("hourly_3mo", "3mo", "1h")
    if frame is not None:
        row["hourly_days"] = sorted({str(i.date()) for i in frame.index}) if len(frame) else []
    frame = history("monthly_1y", "1y", "1mo")
    if frame is not None:
        row["monthly"] = (
            [
                [str(i.date()), None if v != v else float(v)]
                for i, c, v in zip(frame.index, frame["Close"], frame["Volume"])
                if c == c
            ]
            if len(frame)
            else []
        )
    return row


async def _panel() -> dict[str, list]:
    from app.cache import Cache
    from app.services.yahoo_splits import YahooSplitsClient

    client = YahooSplitsClient(Cache())
    data, reason = await client.get_splits(START, END)
    await client.close()
    if data is None:
        raise SystemExit(f"calendrier illisible : {reason}")
    by_day: dict[tuple[str, str], list] = defaultdict(list)
    for line in data["splits"]:
        if line["ratio"] is not None and line["payable_on"] and line["symbol"]:
            kind = "US" if line["place"] == "US" else "other"
            by_day[(line["payable_on"], kind)].append(line)
    panel: dict[str, list] = {}
    for (day, kind), lines in sorted(by_day.items()):
        for line in sorted(lines, key=lambda x: x["symbol"])[: PER_DAY[kind]]:
            panel.setdefault(line["symbol"], [day, line["ratio"]])
    return panel


def collecte() -> int:
    from concurrent.futures import ThreadPoolExecutor

    panel = asyncio.run(_panel())
    symbols = list(panel) + [w for w in WITNESSES if w not in panel]
    started = _now()
    with ThreadPoolExecutor(4) as pool:
        rows = dict(zip(symbols, pool.map(_read, symbols)))
    if not rows["AAPL"].get("daily_1y"):
        sys.stdout.write("temoin AAPL muet, rien d'ecrit\n")
        return 3
    FREEZE.write_text(
        json.dumps({"started_at": started, "splits": panel, "rows": rows}, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
    )
    sys.stdout.write(f"{len(panel)} divisions, {len(rows)} titres\n")
    return 0


def weekdays(start: date, end: date) -> int:
    """Jours de semaine de [start, end[."""
    return sum((start + timedelta(n)).weekday() < 5 for n in range((end - start).days))


def truth(row: dict) -> bool | None:
    hourly, daily = row.get("hourly_days"), row.get("daily_3mo")
    if not hourly:
        return None
    return len(set(hourly) - set(daily or [])) >= 20


def rule(row: dict, today: date) -> tuple[bool, bool]:
    """(soupçon, preuve)"""
    closes = {date.fromisoformat(d) for d in row.get("daily_1y") or []}
    start = date(today.year - 1, today.month, today.day)
    if row.get("first_trade"):
        # Pas `fromtimestamp` : il lève sous Windows avant 1970 (indices).
        listed = date(1970, 1, 1) + timedelta(seconds=row["first_trade"])
        start = max(start, listed)
    expected = weekdays(start, today)
    if expected < MIN_WEEKDAYS or 2 * len(closes) >= expected:
        return False, False
    for stamp, volume in row.get("monthly") or []:
        month = date.fromisoformat(stamp).replace(day=1)
        following = (month + timedelta(days=32)).replace(day=1)
        if month < start or following > today or not volume:
            continue
        inside = sum(month <= d < following for d in closes)
        if 2 * inside < weekdays(month, following):
            return True, True
    return True, False


def analyse() -> int:
    frozen = json.loads(FREEZE.read_text(encoding="utf-8"))
    today = date.fromisoformat(frozen["started_at"][:10])
    by_gap: dict[int, list] = defaultdict(list)
    counts: dict[str, int] = defaultdict(int)
    for symbol, row in frozen["rows"].items():
        real, (suspect, proven) = truth(row), rule(row, today)
        split = frozen["splits"].get(symbol)
        gap = (date.fromisoformat(split[0]) - today).days if split else None
        if gap is not None:
            by_gap[gap].append(real)
        counts[f"verite={real} soupcon={suspect} preuve={proven}"] += 1
        if split is None and real:
            counts["temoin ampute"] += 1
        if (real is not None and real != proven) or (real is None and suspect):
            sys.stdout.write(
                f"  ECART {symbol} ecart={gap} verite={real} soupcon={suspect} preuve={proven} "
                f"1y={len(row.get('daily_1y') or [])} 3mo={len(row.get('daily_3mo') or [])} "
                f"heures={len(row.get('hourly_days') or [])} mois={len(row.get('monthly') or [])}\n"
            )
    for gap in sorted(by_gap):
        seen = by_gap[gap]
        sys.stdout.write(
            f"J{gap:+d} : {sum(v is True for v in seen)} amputes, "
            f"{sum(v is False for v in seen)} entiers, {sum(v is None for v in seen)} non juges\n"
        )
    for key in sorted(counts):
        sys.stdout.write(f"{key} : {counts[key]}\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mesure", choices=("collecte", "analyse"))
    return collecte() if parser.parse_args().mesure == "collecte" else analyse()


if __name__ == "__main__":
    sys.exit(main())
