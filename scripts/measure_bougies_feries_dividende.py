"""D124 — bougies `1wk` / `1mo` à férié initial ET à dividende ou division.

    python -m scripts.measure_bougies_feries_dividende --fetch E   # lit Yahoo, fige
    python -m scripts.measure_bougies_feries_dividende --fetch D
    python -m scripts.measure_bougies_feries_dividende             # relit les gels

D123 n'a pas jugé ces seaux : en série ajustée, la bougie et la veille n'y portent
pas le même facteur. Ici tout est lu en `auto_adjust=False`, où `Close` est coté et
`Adj Close` à côté ; le facteur d'une ligne est `Adj Close / Close`.

Panel E, exploration : les titres des gels B et C de D123 qui ont un tel seau, sur
un an. Lu AVANT d'écrire ces critères, il ne juge rien : 47 seaux à férié initial et
à dividende, 19 faux, 19 ouverts à la clôture cotée de la veille ; 170 seaux à
dividende sans férié initial, aucun faux ; le facteur de la bougie est celui de sa
dernière séance, 217 sur 217. Aucune division.

Panel D, neuf : quatre titres par région de `REGIONS`, les plus grosses
capitalisations du screener de Yahoo absentes de A, B et C, hors cotations en
sous-unité ; cinq ans. Définitions, seuils et « fausse » de D123, en prix cotés.

La règle jugée : celle de D123, sans changement, en prix cotés ; les valeurs reprises
des séances sont portées au facteur de la DERNIÈRE séance du seau.

Critères fixés AVANT la lecture de D, sur les seaux à dividende sans division :

- K1 (le défaut est répandu) : au moins 20 bougies fausses à férié initial, sur au
  moins 10 titres.
- K2 (la cause) : au moins 95 % d'entre elles ouvrent à la clôture cotée de la veille.
- K3 (les séances redonnent la bougie) : SANS férié initial, `Open`, `High` et `Low`
  cotés à moins de 0,01 % des séances, à 99 %.
- K4 (le facteur) : facteur de la bougie à 0,001 % de celui de sa dernière séance,
  à 99 % de tous les seaux.
- K5 (la réparation est étroite) : au moins 20 cas à volume égal, et dans 100 %
  d'entre eux tout extrême qui s'écarte vaut l'ouverture fictive.
- K6 (la bougie rendue est cohérente) : aucune bougie cohérente (`Low` <= ouverture et
  clôture <= `High`, à 0,001 %) ne cesse de l'être une fois réparée.

Tout passe : règle retenue. K1 échoue : rien ne change. K3, K5 ou K6 échoue : `null`
nommé sur l'ouverture seule, si K2 et K4 passent. K2 ou K4 échoue : rien ne change.

Divisions, jugées à part par K2 à K6 sur leurs seuls seaux : sous 20 bougies fausses
à férié initial, elles restent servies telles quelles.

Sortie 3, rien d'écrit, si une région n'a pas quatre titres lisibles parmi ses
vingt-cinq premiers.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

from scripts.measure_bougies_aberrantes import OUT as PANEL_A
from scripts.measure_bougies_feries import GAP, SAME, VOLUME, _off, _twice
from scripts.measure_bougies_feries import OUT as PANELS_D123

OUT = {
    "E": "docs/phase0/bougies-feries-dividende-e.json",
    "D": "docs/phase0/bougies-feries-dividende.json",
}
PERIOD = {"E": "1y", "D": "5y"}
REGIONS = (
    "jp", "kr", "hk", "cn", "tw", "in", "de", "fr", "ch", "br", "ca",
    "au", "it", "se", "id", "th", "mx", "es", "nl", "sg", "my", "no",
)
PER_REGION = 4
CANDIDATES = 25
#: Cotées en sous-unité : la série ajustée y est agrégée du quotidien, pas lue.
MINOR = ("GBp", "GBX", "ZAc", "ILA")


def _g(value) -> float | None:
    number = float(value)
    return float(f"{number:.9g}") if number == number else None


def _buckets(candles, daily, interval: str) -> list[dict]:
    """Les seaux à événement, en prix NON ajustés, première bougie écartée."""
    from app.services.ohlcv_intervals import bucket_start

    sessions: dict = {}
    for ts, r in daily.iterrows():
        sessions.setdefault(bucket_start(ts.date(), interval), []).append((ts.date(), r))
    starts = sorted(sessions)
    before = {b: sessions[a][-1][1] for a, b in zip(starts, starts[1:])}
    out = []
    for ts, row in list(candles.iterrows())[1:]:
        start = bucket_start(ts.date(), interval)
        if start not in before:
            continue
        days = sessions[start]
        everything = [row, *(r for _, r in days)]
        dividend = any(r["Dividends"] > 0 for r in everything)
        split = any(r["Stock Splits"] > 0 for r in everything)
        if not (dividend or split):
            continue
        first = start
        while first.weekday() > 4:
            first += timedelta(days=1)
        prices = [r for _, r in days]
        out.append({
            "interval": interval, "date": ts.date().isoformat(),
            "first_session": days[0][0].isoformat(), "gap": days[0][0] > first,
            "ex": [d.isoformat() for d, r in days if r["Dividends"] > 0],
            "split": split,
            # O, H, L, C, Adj Close, volume
            "candle": [_g(row[k]) for k in ("Open", "High", "Low", "Close", "Adj Close", "Volume")],
            "sessions": [
                _g(prices[0]["Open"]), _g(max(r["High"] for r in prices)),
                _g(min(r["Low"] for r in prices)), _g(prices[-1]["Close"]),
                _g(prices[-1]["Adj Close"]), _g(sum(r["Volume"] for r in prices)),
            ],
            "veille": [_g(before[start]["Close"]), _g(before[start]["Adj Close"])],
        })
    return out


def _known() -> tuple[set, list]:
    """Les titres déjà lus (A, B, C), et ceux de B et C à seau férié et à événement."""
    from app.services.ohlcv_intervals import bucket_start

    read, touched = set(), []
    for panel, path in (("A", PANEL_A), *PANELS_D123.items()):
        with open(path, encoding="utf-8") as fh:
            symbols = json.load(fh)["symbols"]
        read |= set(symbols)
        if panel == "A":
            continue
        for symbol, rec in symbols.items():
            for interval in ("1wk", "1mo"):
                days: dict = {}
                for d in rec["1d"]:
                    days.setdefault(bucket_start(date.fromisoformat(d[0]), interval), []).append(d)
                for start, rows in days.items():
                    first = start
                    while first.weekday() > 4:
                        first += timedelta(days=1)
                    if rows[0][0] > first.isoformat() and any(r[6] for r in rows):
                        touched.append(symbol)
    return read, sorted(set(touched))


def fetch(panel: str) -> int:
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")

    def top(region: str) -> list[str]:
        raw = yf.screen(
            yf.EquityQuery("eq", ["region", region]),
            sortField="intradaymarketcap", sortAsc=False, size=CANDIDATES, session=session,
        )
        return [q["symbol"] for q in raw["quotes"] if q.get("currency") not in MINOR]

    def series(symbol: str) -> list[dict]:
        ticker = yf.Ticker(symbol, session=session)
        frames = {
            i: ticker.history(period=PERIOD[panel], interval=i, auto_adjust=False)
            for i in ("1wk", "1mo")
        }
        if any(f is None or f.empty for f in frames.values()):
            raise RuntimeError("vide")
        since = min(f.index[0].date() for f in frames.values()) - timedelta(days=31)
        daily = ticker.history(start=since.isoformat(), interval="1d", auto_adjust=False)
        return [b for i, f in frames.items() for b in _buckets(f, daily, i)]

    read, touched = _known()
    out: dict = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "regions": {}, "skipped": [], "symbols": {},
    }
    groups = {"gels": None} if panel == "E" else dict.fromkeys(REGIONS)
    for region in groups:
        symbols = touched if panel == "E" else _twice(region, lambda: top(region))
        if symbols is None:
            return 3
        wanted = len(symbols) if panel == "E" else PER_REGION
        kept = out["regions"][region] = []
        for symbol in symbols:
            if len(kept) == wanted:
                break
            if panel == "D" and symbol in read:
                continue
            record = _twice(symbol, lambda: series(symbol))
            if record is None:
                out["skipped"].append(symbol)
                continue
            kept.append(symbol)
            read.add(symbol)
            out["symbols"][symbol] = record
        if panel == "D" and len(kept) < wanted:
            sys.stdout.write(f"{region} : {len(kept)} titres lisibles\n")
            return 3
    with open(OUT[panel], "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    return 0


def _coherent(o: float, h: float, low: float, c: float) -> bool:
    return low <= min(o, c) * (1 + SAME) and h >= max(o, c) * (1 - SAME)


def judge(symbol: str, b: dict) -> dict:
    """Une bougie contre ses séances, en prix cotés."""
    candle, sessions = b["candle"], b["sessions"]
    names = ("Open", "High", "Low")
    off = [n for n, a, s in zip(names, candle, sessions) if _off(a, s, GAP)]
    fictitious = [n for n, a in zip(names, candle) if n in off and not _off(a, candle[0], SAME)]
    fixed = [s if n in fictitious else a for n, a, s in zip(names, candle, sessions)]
    return {
        "symbol": symbol, **b, "off": off,
        "veille_ok": not _off(candle[0], b["veille"][0], SAME),
        "volume_ok": abs(candle[5] - sessions[5]) <= VOLUME * sessions[5],
        "narrow": fictitious == off,
        "broken": _coherent(*candle[:4]) and not _coherent(*fixed, candle[3]),
        "factor_gap": (candle[4] / candle[3]) / (sessions[4] / sessions[3]) - 1,
    }


def criteria(rows: list[dict]) -> dict:
    healthy = [r for r in rows if not r["gap"]]
    false = [r for r in rows if r["gap"] and r["off"]]
    cases = [r for r in false if r["veille_ok"] and "Open" in r["off"]]
    equal = [r for r in cases if r["volume_ok"]]
    touched = {r["symbol"] for r in false}
    veille = sum(r["veille_ok"] for r in false)
    within = sum(not r["off"] for r in healthy)
    factor = sum(abs(r["factor_gap"]) <= SAME for r in rows)
    narrow = sum(r["narrow"] for r in equal)
    broken = sum(r["broken"] for r in equal)
    return {
        "gaps": sum(r["gap"] for r in rows),
        "k1": [len(false), len(touched), len(false) >= 20 and len(touched) >= 10],
        "k2": [veille, len(false), bool(false) and veille / len(false) >= 0.95],
        "k3": [within, len(healthy), bool(healthy) and within / len(healthy) >= 0.99],
        "k4": [factor, len(rows), bool(rows) and factor / len(rows) >= 0.99],
        "k5": [narrow, len(equal), len(equal) >= 20 and narrow == len(equal)],
        "k6": [broken, len(equal), bool(equal) and not broken],
        "extreme_too": sum(len(r["off"]) > 1 for r in cases),
        "worst_extreme_pct": max(
            (abs(r["candle"][i] / r["sessions"][i] - 1) * 100
             for r in equal for i, n in ((1, "High"), (2, "Low")) if n in r["off"]),
            default=None,
        ),
        "unequal_volume": len(cases) - len(equal),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", choices=sorted(OUT))
    panel = parser.parse_args().fetch
    if panel:
        code = fetch(panel)
        if code:
            sys.stdout.write("illisible -- rien d'ecrit\n")
            return code
    for panel, path in OUT.items():
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            frozen = json.load(fh)
        readable, unreadable = [], 0
        for symbol, buckets in frozen["symbols"].items():
            for b in buckets:
                if all((*b["candle"][:5], *b["sessions"][:5], *b["veille"])):
                    readable.append(judge(symbol, b))
                else:
                    unreadable += 1
        sys.stdout.write(
            f"=== panel {panel}, {frozen['measured_at']}, {len(frozen['symbols'])} titres, "
            f"{unreadable} seaux illisibles, ecartes {frozen['skipped']}\n"
        )
        for split in (False, True):
            rows = [r for r in readable if r["split"] == split]
            sys.stdout.write(f"division={split} " + json.dumps(criteria(rows)) + "\n")
            for r in rows:
                if r["off"] or abs(r["factor_gap"]) > SAME:
                    sys.stdout.write("  " + json.dumps(r) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
