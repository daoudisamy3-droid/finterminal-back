"""D127 — bougies `1wk` / `1mo` servies sans prix le premier jour de leur seau.

    python -m scripts.measure_bougies_sans_prix --fetch 1   # lit Yahoo, fige le passage 1
    python -m scripts.measure_bougies_sans_prix --fetch 2
    python -m scripts.measure_bougies_sans_prix             # relit les gels

Lu AVANT d'écrire ces critères, le lundi 2026-12-07 à 06:17 UTC, `6525.T` seul : Yahoo
envoie DEUX lignes hebdomadaires au même horodatage (lundi 00:00), la première sans
`Close` ni `Adj Close`, la seconde complète. yfinance ne les fusionne pas (horodatages
égaux) et garde la première ; en série ajustée, le facteur absent efface les quatre
prix. En `auto_adjust=False`, seul `Close` manque. Le mensuel est sain. `6525.T`
ne compte dans aucun critère.

Panel : celui de D121-0 (portefeuille, liste suivie, indices) et le panel D de D124-0
(quatre titres dans 22 régions). Par titre, les appels de `get_history` : `1wk` et `1mo`
ajustés sur six mois, puis le quotidien COTÉ depuis un mois avant. Plus les deux
dernières lignes reçues de Yahoo avant la fusion de yfinance.

Deux passages : pendant la séance de Tokyo, puis après sa clôture (06:30 UTC). Au même
instant Sydney est fermée, Hong Kong et Bombay sont ouvertes, l'Europe et New York ne
sont pas encore ouvertes : avant, pendant et après se lisent d'un coup. Les ouvertures
d'Europe et de New York, et un premier jour de mois, ne sont PAS couvertes.

« Sans prix » : un des quatre prix absent. « Reprise » : première ouverture, plus haut,
plus bas et dernière clôture des séances cotées du seau, au facteur `Adj Close / Close`
de la dernière séance (D124).

Critères fixés AVANT la lecture du panel, jugés sur les deux passages réunis :

- N1 (le défaut est répandu) : au moins 10 titres à bougie sans prix, dans au moins
  3 fuseaux horaires.
- N2 (la cause) : au moins 95 % des bougies sans prix sont la dernière de leur série, et
  la ligne que yfinance écarte porte le même horodatage et quatre prix.
- N3 (les séances redonnent la bougie) : sur les bougies complètes et closes (ni la
  première ni la dernière), hors division et hors seau à férié initial (D123), chacun
  des quatre prix à 0,01 % de la reprise, à 99 %, champ par champ. Seaux à
  dividende et sans dividende jugés à part.
- N4 (la reprise est juste là où elle sert) : sur les bougies sans prix, `Open` à 0,01 %
  de celui de la ligne écartée, et les trois autres à 0,5 % (quelques secondes de
  cotation séparent les deux lectures), à 95 %.
- N5 (la reprise est cohérente) : `Low` <= ouverture et clôture <= `High` sur 100 % des
  bougies reprises, sauf si la séance reprise porte déjà l'incohérence.

N2, N4 et N5 passent : chaque champ absent qui passe N3 est repris des séances, nommé
`daily_sessions` ; un champ qui échoue à N3 sort `null`, nommé `unavailable`. N2, N4 ou
N5 échoue : `null` nommé partout. N1 échoue : la règle reste la même, et le compte rendu
dit que le défaut est rare. N3 échoue sur les seaux à dividende : `null` nommé
dans ces seaux. Une division dans le seau, ou une séance sans prix : `null` nommé.

Ajouté APRÈS la lecture du passage 1 et AVANT celle du passage 2. Le passage 1 montre
une seconde forme : sur `^N225`, `^HSI` et `^AXJO`, à volume nul, yfinance prend la
première ligne pour une ligne vide (`keepna=False`) et la bougie en cours DISPARAÎT. Le
passage 2 lit en plus `EXTRA` : indices d'Asie, devises, matières premières, crypto.
« Disparue » : la dernière séance tombe dans un seau postérieur à la dernière bougie. Par
famille (titres et indices, `=X`, `=F`, `-USD`), au passage 2 seul, les trois indices
ci-dessus exclus :

- N6 (la cause) : sur au moins 95 % des bougies disparues, Yahoo avait envoyé deux
  lignes de ce seau au même horodatage, la seconde à quatre prix.
- N7 (la reprise est juste) : N4 sur ces bougies, à 95 %.

Passent : la bougie est ajoutée, reprise des séances, ses quatre prix nommés
`daily_sessions`. Une famille qui échoue, ou sans cas, n'a pas prouvé la règle : elle est
laissée telle quelle si elle échoue, et dite non mesurée si elle n'a pas de cas. N2 à
N5 se jugent aussi par famille, et une famille où N4 échoue sort `null` nommé.

Informatif : séances quotidiennes sans prix.

Sortie 3, rien d'écrit, si plus de 5 % des titres ne se lisent pas en deux essais.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

from scripts.measure_bougies_aberrantes import OUT as PANEL_A
from scripts.measure_bougies_aberrantes import PRICES
from scripts.measure_bougies_feries import _twice
from scripts.measure_bougies_feries_dividende import OUT as PANELS_D124
from scripts.measure_bougies_feries_dividende import _g

OUT = {"1": "docs/phase0/bougies-sans-prix-1.json", "2": "docs/phase0/bougies-sans-prix-2.json"}
KNOWN = "6525.T"
SEEN_GONE = ("^N225", "^HSI", "^AXJO")
EXTRA = (
    "^TWII", "^BSESN", "^NSEI", "^STI", "^JKSE", "^KLSE", "000001.SS", "399001.SZ", "^NZ50",
    "^AORD", "^KQ11", "EURUSD=X", "GBPUSD=X", "USDJPY=X", "AUDUSD=X", "USDCAD=X", "USDCHF=X",
    "EURGBP=X", "EURJPY=X", "GC=F", "SI=F", "CL=F", "BZ=F", "NG=F", "HG=F", "ZW=F", "ZC=F",
    "BTC-USD", "ETH-USD", "SOL-USD",
)
CLOSE_GAP, LIVE_GAP = 1e-4, 5e-3


def family(symbol: str) -> str:
    return next((f for f in ("=X", "=F", "-USD") if symbol.endswith(f)), "titres")


def _symbols(run: str) -> list[str]:
    out: dict = dict.fromkeys(EXTRA if run == "2" else ())
    for path in (PANEL_A, PANELS_D124["D"]):
        with open(path, encoding="utf-8") as fh:
            out.update(dict.fromkeys(json.load(fh)["symbols"]))
    return list(out)


def _line(ts, row, *extra: str) -> list:
    return [ts.isoformat(), *(_g(row[k]) for k in (*PRICES, *extra, "Volume"))]


def read_symbol(session, symbol: str) -> dict:
    import yfinance as yf
    from yfinance import utils

    original = utils.fix_Yahoo_returning_live_separate
    seen: list = []

    def spy(quotes, *args, **kwargs):
        seen.append([_line(ts, r) for ts, r in quotes.iloc[-2:].iterrows()])
        return original(quotes, *args, **kwargs)

    ticker = yf.Ticker(symbol, session=session)
    record: dict = {"read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    utils.fix_Yahoo_returning_live_separate = spy
    try:
        since = None
        for interval in ("1wk", "1mo"):
            seen.clear()
            frame = ticker.history(period="6mo", interval=interval, auto_adjust=True)
            if frame is None or frame.empty:
                raise RuntimeError(f"{interval} vide")
            record[interval] = [_line(ts, r) for ts, r in frame.iterrows()]
            record[f"{interval}_received"] = seen[-1] if seen else []
            first = frame.index[0].date()
            since = first if since is None else min(since, first)
        daily = ticker.history(
            start=(since - timedelta(days=31)).isoformat(), interval="1d", auto_adjust=False
        )
    finally:
        utils.fix_Yahoo_returning_live_separate = original
    # date, O, H, L, C, Adj Close, volume, dividende, division
    record["1d"] = [
        [*_line(ts, r, "Adj Close"), _g(r["Dividends"]), _g(r["Stock Splits"])]
        for ts, r in daily.iterrows()
    ]
    return record


def fetch(run: str) -> int:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")
    symbols = _symbols(run)
    out: dict = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "unreadable": [], "symbols": {},
    }
    for symbol in symbols:
        record = _twice(symbol, lambda: read_symbol(session, symbol))
        if record is None:
            out["unreadable"].append(symbol)
        else:
            out["symbols"][symbol] = record
    if len(out["unreadable"]) > 0.05 * len(symbols):
        sys.stdout.write(f"illisibles : {out['unreadable']} -- rien d'ecrit\n")
        return 3
    with open(OUT[run], "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    return 0


def _near(a: float | None, b: float | None, tolerance: float) -> bool:
    return bool(a and b) and abs(a / b - 1) <= tolerance


def _coherent(prices: list[float]) -> bool:
    o, h, low, c = prices
    return low <= min(o, c) * (1 + 1e-5) and h >= max(o, c) * (1 - 1e-5)


def rebuilt(sessions: list[list]) -> list[float] | None:
    """Les quatre prix de la bougie, repris des séances ; `None` si l'une est sans prix."""
    if not sessions or not all(v for s in sessions for v in s[1:6]):
        return None
    factor = sessions[-1][5] / sessions[-1][4]
    return [
        sessions[0][1] * factor, max(s[2] for s in sessions) * factor,
        min(s[3] for s in sessions) * factor, sessions[-1][4] * factor,
    ]


def analyse(frozen: dict, run: str) -> tuple[list[dict], list[dict], list]:
    from app.services.ohlcv_intervals import bucket_start

    missing, healthy, daily_missing = [], [], []
    for symbol, rec in frozen["symbols"].items():
        daily_missing += [[symbol, d[0]] for d in rec["1d"] if None in d[1:5]]
        for interval in ("1wk", "1mo"):
            buckets: dict = {}
            for d in rec["1d"]:
                start = bucket_start(date.fromisoformat(d[0][:10]), interval)
                buckets.setdefault(start, []).append(d)
            candles = rec[interval]
            for i, row in enumerate(candles):
                start = bucket_start(date.fromisoformat(row[0][:10]), interval)
                days = buckets.get(start, [])
                base = {
                    "run": run, "symbol": symbol, "interval": interval, "row": row,
                    "read_at": rec["read_at"], "rebuilt": rebuilt(days),
                    "sessions": len(days), "dividend": any(d[7] for d in days),
                    "split": any(d[8] for d in days),
                }
                last = i == len(candles) - 1
                if None in row[1:5]:
                    received = rec[f"{interval}_received"]
                    dropped = received[-1] if received else None
                    missing.append({
                        **base, "last": last, "dropped": dropped,
                        "cause": last and len(received) == 2
                        and received[0][0] == dropped[0] and None not in dropped[1:5],
                    })
                    continue
                first = start
                while first.weekday() > 4:
                    first += timedelta(days=1)
                holiday = not days or date.fromisoformat(days[0][0][:10]) > first
                if 0 < i and not last and not base["split"] and not holiday:
                    healthy.append(base)
    return missing, healthy, daily_missing


def _live(m: dict) -> bool:
    """La reprise contre la ligne que yfinance écarte (N4, N7)."""
    return bool(m["rebuilt"] and m["dropped"]) and _near(
        m["rebuilt"][0], m["dropped"][1], CLOSE_GAP
    ) and all(_near(a, b, LIVE_GAP) for a, b in zip(m["rebuilt"][1:], m["dropped"][2:5]))


def gone(frozen: dict) -> list[dict]:
    from app.services.ohlcv_intervals import bucket_start

    out = []
    for symbol, rec in frozen["symbols"].items():
        for interval in ("1wk", "1mo"):
            def start(line: list) -> date:
                return bucket_start(date.fromisoformat(line[0][:10]), interval)

            last = start(rec["1d"][-1])
            if last <= start(rec[interval][-1]):
                continue
            received = rec[f"{interval}_received"]
            dropped = received[-1] if received else None
            out.append({
                "symbol": symbol, "interval": interval, "read_at": rec["read_at"],
                "received": received, "dropped": dropped,
                "rebuilt": rebuilt([d for d in rec["1d"] if start(d) == last]),
                "cause": len(received) == 2 and received[0][0] == dropped[0]
                and start(dropped) == last and None not in dropped[1:5],
            })
    return out


def verdict(missing: list[dict], healthy: list[dict]) -> dict:
    judged = [m for m in missing if m["symbol"] != KNOWN]
    healthy = [h for h in healthy if h["symbol"] != KNOWN]
    names = {m["symbol"] for m in judged}
    zones = {m["row"][0][19:] for m in judged}
    cause = sum(m["cause"] for m in judged)
    usable = [m for m in judged if m["rebuilt"] and m["dropped"]]
    right = sum(_live(m) for m in judged)
    coherent = sum(_coherent(m["rebuilt"]) for m in usable)
    n3 = {}
    for dividend in (False, True):
        rows = [h for h in healthy if h["dividend"] == dividend]
        for i, key in enumerate(PRICES):
            ok = sum(bool(h["rebuilt"]) and _near(h["rebuilt"][i], h["row"][i + 1], CLOSE_GAP)
                     for h in rows)
            n3[f"{key}{' dividende' if dividend else ''}"] = [
                ok, len(rows), bool(rows) and ok / len(rows) >= 0.99]
    return {
        "n1": [len(names), sorted(zones), len(names) >= 10 and len(zones) >= 3],
        "n2": [cause, len(judged), bool(judged) and cause / len(judged) >= 0.95],
        "n3": n3,
        "n4": [right, len(judged), bool(judged) and right / len(judged) >= 0.95],
        "n5": [coherent, len(usable), bool(usable) and coherent == len(usable)],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", choices=sorted(OUT))
    run = parser.parse_args().fetch
    if run:
        code = fetch(run)
        if code:
            return code
    missing, healthy, cases = [], [], []
    for run, path in OUT.items():
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            frozen = json.load(fh)
        m, h, daily = analyse(frozen, run)
        missing += m
        healthy += h
        for g in gone(frozen):
            sys.stdout.write(f"  disparue {run} juste={_live(g)} " + json.dumps(g) + "\n")
        if run == "2":
            cases = [g for g in gone(frozen) if g["symbol"] not in SEEN_GONE]
        sys.stdout.write(
            f"passage {run}, {frozen['measured_at']}, {len(frozen['symbols'])} titres, "
            f"illisibles {frozen['unreadable']}, {len(m)} bougies sans prix, "
            f"seances sans prix {len(daily)} {daily[:10]}\n"
        )
    for m in missing:
        sys.stdout.write("  " + json.dumps(m) + "\n")
    for h in healthy:
        if not h["rebuilt"] or not all(
            _near(a, b, CLOSE_GAP) for a, b in zip(h["rebuilt"], h["row"][1:5])
        ):
            sys.stdout.write("  ecart " + json.dumps(h) + "\n")
    for name in ("titres", "=X", "=F", "-USD"):
        rows = [[r for r in group if family(r["symbol"]) == name] for group in (missing, healthy)]
        lost = [g for g in cases if family(g["symbol"]) == name]
        result = verdict(*rows)
        for key, ok in (("n6", sum(g["cause"] for g in lost)), ("n7", sum(map(_live, lost)))):
            result[key] = [ok, len(lost), bool(lost) and ok / len(lost) >= 0.95]
        sys.stdout.write(f"{name} " + json.dumps(result) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
