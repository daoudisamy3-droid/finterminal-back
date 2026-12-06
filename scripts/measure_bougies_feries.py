"""D123 — bougies `1wk` / `1mo` ouvertes au cours de la veille quand le seau
commence par un jour férié.

    python -m scripts.measure_bougies_feries --fetch B   # lit Yahoo, fige le panel
    python -m scripts.measure_bougies_feries --fetch C
    python -m scripts.measure_bougies_feries             # relit les gels, rend le verdict

Deux panels. A : le gel de D121-0 (`bougies-aberrantes.json`), déjà lu en partie.
B, neuf, choisi par une règle : les quatre plus grosses capitalisations que le
screener de Yahoo rend pour chacune des onze régions de `REGIONS`. Mêmes appels
que D121-0 (`auto_adjust=True`, `1wk` et `1mo` sur un an, `1d` sur deux ans).
**Le verdict se prend sur B seul** : A a fait naître la règle.

Connu AVANT d'écrire ces critères : les trois bougies de `6525.T` et les quatre de
`^STOXX50E` citées par la ligne D123 (plus haut ou plus bas hors des séances).
L'ouverture n'a été comparée sur aucun autre symbole ; B n'est pas lu.

Définitions (première bougie de chaque série écartée ; seaux à dividende ou
division comptés à part ; écart = plus de 0,01 %) :

- « trou » : le premier jour ouvré (lundi à vendredi) du seau n'a pas de séance
  quotidienne, et le seau en a au moins une ;
- « veille » : `Open` à moins de 0,001 % de la clôture de la dernière séance
  quotidienne AVANT le seau ;
- « fausse » : `Open` s'écarte de l'ouverture de la première séance, ou `High` /
  `Low` de ceux des séances ;
- « cas » : trou, veille et fausse à la fois.

Critères fixés AVANT la lecture, sur B :

- C1 (le défaut n'est pas propre à `6525.T`) : des cas sur au moins 3 symboles.
- C2 (la cause) : au moins 95 % des bougies fausses à trou sont « veille ».
- C3 (les séances sont complètes) : sur les cas, le volume de la bougie est à
  moins de 0,1 % de la somme des séances dans au moins 95 % des cas. Sinon une
  séance peut manquer au quotidien, et c'est la bougie qui aurait raison.
- C4 (les séances redonnent la bougie) : sur les bougies SANS trou, `Open`,
  `High` et `Low` à moins de 0,01 % des séances, à 99 %.
- C5 (la réparation est étroite) : sur les cas, le plus haut et le plus bas qui
  s'écartent des séances valent l'ouverture fictive, à 0,001 % près, dans 100 %
  des cas. Un extrême qui s'écarte sans valoir cette ouverture a une autre cause.

Retenu si C1 à C5 passent : sur un cas, `Open`, et `High` / `Low` s'ils s'écartent,
repris des séances et nommés dans `corrected_fields`. C1 échoue : rien ne change.
C2 à C5, un seul échoue : `null` nommé sur l'ouverture seule si C2 passe, sinon
rien. Une bougie qui n'est pas un cas n'est jamais touchée.

Informatifs : le déclencheur sans appel de plus (`Open` = `Close` de la bougie
précédente, à 0,001 %) attrape-t-il chaque cas, et sur combien de séries
se déclenche-t-il ; les bougies fausses sans être un cas ; les bougies sans
aucune séance ; les séances quotidiennes plates au cours de la veille et sans
volume ; les bougies à trou dans un seau à dividende.

Sortie 3, rien d'écrit, si une région ne se lit pas, ou n'a pas quatre titres
lisibles parmi ses douze premiers. Amendé AVANT toute lecture de B : le premier
passage s'est arrêté sur `RELIANCE.BO`, que yfinance refuse (dividende hors de la
série) ; un titre illisible en deux essais cède sa place au suivant de sa région
et reste nommé dans `skipped`.

SECONDE RÈGLE, écrite après lecture de B et AVANT celle de C. Sur B, C1 à C4
passent et C5 échoue : 55 cas sur 56. Le cas fautif (`RELIANCE.NS`, semaine du
2026-01-26) a un volume supérieur de 14 % à ses séances : une séance manque au
quotidien (la bourse indienne a ouvert le dimanche 01/02), et la bougie a raison
sur ses extrêmes. Même forme sur `^STOXX50E` au panel A. La règle exige donc le
volume, bougie par bougie. Sur un cas :

- les champs fictifs sont `Open`, et `High` ou `Low` s'il s'écarte des séances EN
  VALANT cette ouverture (à 0,001 %) ; un autre extrême n'est pas touché ;
- volume de la bougie à 0,1 % de la somme des séances : repris des séances ;
- sinon : `null`, nommé.

Panel C : quatre titres par région de `REGIONS_C`, par la même règle, ceux de B
exclus. Critères sur C seul :

- C1, C2 et C4 inchangés ;
- C5 bis : au moins 20 cas à volume égal, et 100 % d'entre eux « étroits » (tout
  extrême qui s'écarte vaut l'ouverture fictive).

Si tout passe, cette règle est retenue. Sinon, la décision écrite plus haut
s'applique : `null` sur l'ouverture seule, si C2 passe sur C.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

from scripts.measure_bougies_aberrantes import OUT as PANEL_A
from scripts.measure_bougies_aberrantes import _rows

OUT = {"B": "docs/phase0/bougies-feries.json", "C": "docs/phase0/bougies-feries-c.json"}
REGIONS = ("jp", "kr", "hk", "cn", "tw", "in", "de", "fr", "ch", "us", "br")
REGIONS_C = ("jp", "kr", "hk", "in", "ca", "au", "it", "se", "id", "th", "mx")
PER_REGION = 4
CANDIDATES = 12
GAP = 1e-4
SAME = 1e-5
VOLUME = 1e-3


def _twice(label: str, call):
    for attempt in range(2):
        try:
            return call()
        except Exception as e:  # noqa: BLE001 — nommée, puis sortie 3
            sys.stdout.write(f"{label} essai {attempt + 1} : {type(e).__name__}\n")
            time.sleep(5)
    return None


def _compact(record: dict) -> dict:
    """Neuf chiffres significatifs, et le quotidien depuis un mois avant la 1re bougie."""
    first = date.fromisoformat(min(record["1wk"][0][0], record["1mo"][0][0]))
    since = (first - timedelta(days=31)).isoformat()
    return {
        interval: [
            [v if isinstance(v, (str, bool)) or v is None else float(f"{v:.9g}") for v in r]
            for r in rows if interval != "1d" or r[0] >= since
        ]
        for interval, rows in record.items()
    }


def fetch(panel: str) -> int:
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")

    def top(region: str) -> list[str]:
        raw = yf.screen(
            yf.EquityQuery("eq", ["region", region]),
            sortField="intradaymarketcap", sortAsc=False, size=CANDIDATES, session=session,
        )
        return [q["symbol"] for q in raw["quotes"]]

    def series(symbol: str) -> dict:
        record = {}
        for interval, period in (("1wk", "1y"), ("1mo", "1y"), ("1d", "2y")):
            frame = yf.Ticker(symbol, session=session).history(
                period=period, interval=interval, auto_adjust=True
            )
            if frame is None or frame.empty:
                raise RuntimeError(f"{interval} vide")
            record[interval] = _rows(frame)
        return record

    out: dict = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "regions": {}, "skipped": [], "symbols": {},
    }
    read: set = set()
    if panel == "C":
        with open(OUT["B"], encoding="utf-8") as fh:
            read = set(json.load(fh)["symbols"])
    for region in REGIONS if panel == "B" else REGIONS_C:
        symbols = _twice(region, lambda: top(region))
        if symbols is None:
            return 3
        kept = out["regions"][region] = []
        for symbol in symbols:
            if len(kept) == PER_REGION:
                break
            if symbol in read:
                continue
            record = _twice(symbol, lambda: series(symbol))
            if record is None:
                out["skipped"].append(symbol)
                continue
            kept.append(symbol)
            out["symbols"][symbol] = _compact(record)
        if len(kept) < PER_REGION:
            sys.stdout.write(f"{region} : {len(kept)} titres lisibles\n")
            return 3
    with open(OUT[panel], "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    return 0


def _off(a: float, b: float, tolerance: float) -> bool:
    return abs(a / b - 1) > tolerance


def analyse(symbols: dict) -> dict:
    from app.services.ohlcv_intervals import bucket_start

    cases, other, no_session, event_gaps, flat_days, unreadable = [], [], [], [], [], []
    false_gap = false_gap_veille = healthy = within = 0
    triggered: set = set()
    missed = []
    for symbol, rec in symbols.items():
        daily = rec["1d"]
        for prev, d in zip(daily, daily[1:]):
            if d[5] == 0 and d[1] == d[2] == d[3] == d[4] and not _off(d[4], prev[4], SAME):
                flat_days.append([symbol, d[0]])
        for interval in ("1wk", "1mo"):
            buckets: dict = {}
            for d in daily:
                buckets.setdefault(bucket_start(date.fromisoformat(d[0]), interval), []).append(d)
            for before, row in zip(rec[interval], rec[interval][1:]):
                start = bucket_start(date.fromisoformat(row[0]), interval)
                days = buckets.get(start, [])
                if not days:
                    no_session.append([symbol, interval, *row])
                    continue
                if any(not v for r in (before, row, *days) for v in r[1:5]):
                    unreadable.append([symbol, interval, row[0]])
                    continue
                first = start
                while first.weekday() > 4:
                    first += timedelta(days=1)
                gap = date.fromisoformat(days[0][0]) > first
                if row[6] or any(d[6] for d in days):
                    if gap:
                        event_gaps.append([symbol, interval, row[0]])
                    continue
                trigger = not _off(row[1], before[4], SAME)
                if trigger:
                    triggered.add((symbol, interval))
                last_close = [d for d in daily if d[0] < start.isoformat()][-1][4]
                sessions = [days[0][1], max(d[2] for d in days), min(d[3] for d in days)]
                off = [
                    name for name, a, b in zip(("Open", "High", "Low"), row[1:4], sessions)
                    if _off(a, b, GAP)
                ]
                veille = not _off(row[1], last_close, SAME)
                if not gap:
                    healthy += 1
                    within += not off
                if gap and off:
                    false_gap += 1
                    false_gap_veille += veille
                if not off:
                    continue
                total = sum(d[5] or 0 for d in days)
                line = {
                    "symbol": symbol, "interval": interval, "date": row[0],
                    "first_session": days[0][0], "off": off, "candle": row[1:4],
                    "sessions": sessions, "last_close": last_close,
                    "volume": [row[5], total], "gap": gap, "veille": veille,
                }
                if not (gap and veille):
                    other.append(line)
                    continue
                line["volume_ok"] = (
                    row[5] == total if not total else not _off(row[5] or 0, total, VOLUME)
                )
                line["narrow"] = all(
                    not _off(row[2 if name == "High" else 3], row[1], SAME)
                    for name in off if name != "Open"
                )
                cases.append(line)
                if not trigger:
                    missed.append([symbol, interval, row[0]])
    n = len(cases)
    volume_ok, narrow = sum(c["volume_ok"] for c in cases), sum(c["narrow"] for c in cases)
    touched = sorted({c["symbol"] for c in cases})
    return {
        "c1": [len(touched), len(touched) >= 3],
        "c2": [false_gap_veille, false_gap, bool(false_gap) and false_gap_veille / false_gap >= 0.95],
        "c3": [volume_ok, n, bool(n) and volume_ok / n >= 0.95],
        "c4": [within, healthy, bool(healthy) and within / healthy >= 0.99],
        "c5": [narrow, n, bool(n) and narrow == n],
        "c5_bis": [
            sum(c["narrow"] for c in cases if c["volume_ok"]), volume_ok,
            volume_ok >= 20 and all(c["narrow"] for c in cases if c["volume_ok"]),
        ],
        "trigger_series": [len(triggered), 2 * len(symbols)],
        "trigger_missed": missed,
        "event_gaps": len(event_gaps),
        "flat_days": len(flat_days),
        "flat_days_symbols": sorted({s for s, _ in flat_days}),
        "unreadable": unreadable,
        "symbols_touched": touched,
        "cases": cases, "other": other, "no_session": no_session,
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
    for panel, path in (("A", PANEL_A), *OUT.items()):
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            frozen = json.load(fh)
        result = analyse(frozen["symbols"])
        sys.stdout.write(f"=== panel {panel}, {frozen['measured_at']}\n")
        for name in ("cases", "other", "no_session"):
            rows = result.pop(name)
            sys.stdout.write(f"{name} : {len(rows)}\n")
            for row in rows:
                sys.stdout.write("  " + json.dumps(row) + "\n")
        sys.stdout.write(json.dumps(result) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
