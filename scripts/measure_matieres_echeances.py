"""D118 — matières premières : la série continue de Yahoo contre le contrat coté.

    python -m scripts.measure_matieres_echeances --fetch   # lit Yahoo, fige le JSON
    python -m scripts.measure_matieres_echeances           # relit le gel, rend le verdict

Pour les neuf symboles de `YAHOO_COMMODITIES` : les clôtures quotidiennes d'un an
de la série continue (`ZW=F`, celle de `markets_commodities`), sa cotation
officielle, le contrat que `.info` nomme dans `underlyingExchangeSymbol`
(`ZWH27.CBT`), et les clôtures d'un an de CE contrat.

Lu AVANT d'écrire ces critères, sur `ZW=F` seul : le nom du champ, et que
`ZWH27.CBT` rend 250 lignes sur un an. Les écarts du blé et du maïs sur cinq
séances étaient connus par la ligne D118 de la file. Le reste n'est pas lu.

Critères fixés AVANT la lecture :

- C1 (le contrat est le bon) : `underlyingExchangeSymbol` servi, et la ligne du
  contrat à la date de la cotation officielle à moins de 0,02 % de
  `regularMarketPrice`. Passe à 9 / 9.
- C2 (le défaut existe) : écart d'au moins 0,5 point entre la performance de la
  série et celle du contrat, sur 5 séances, 1 mois (22 séances) ou depuis
  janvier. Passe si au moins 3 symboles sur 9 en portent un.
- C3 (profondeur) : le contrat a au moins 95 % des séances de la série sur un
  an, et sa première ligne tombe au plus 7 jours après celle de la série.
  Passe à 9 / 9.
- C4 (des cours, pas des lignes recopiées) : un contrat lointain s'échange peu.
  Part des clôtures égales à la précédente, sur l'année : au plus celle de la
  série plus 5 points. Passe à 9 / 9.
- Retenu si les quatre passent : performances, plage d'un an et courbe d'un
  contrat à terme se lisent sur le contrat coté. Si C1 et C2 passent mais que
  C3 ou C4 échoue, seulement sur les horizons couverts, `null` au-delà. Si C1
  échoue, rien n'est lu sur le contrat.

Informatifs : la date où la série rejoint le contrat (première ligne à partir
de laquelle toutes les suivantes s'accordent à 0,02 %), le volume nul, la durée
des deux requêtes de plus.

Sortie 3, rien d'écrit, si un symbole ne se lit ni au premier passage ni à la
reprise.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

OUT = "docs/phase0/matieres-echeances.json"
SAME_PCT = 0.02
GAP_POINTS = 0.5


def _rows(frame) -> list[list]:
    return [
        [ts.date().isoformat(), float(c), int(v)]
        for ts, c, v in zip(frame.index, frame["Close"], frame["Volume"])
        if c == c
    ]


def read_symbol(session, symbol: str) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    series = _rows(ticker.history(period="1y"))
    meta = ticker.history_metadata or {}
    if not series or not meta.get("regularMarketPrice"):
        raise RuntimeError("serie ou cotation vide")
    started = time.monotonic()
    info = ticker.info or {}
    if not info.get("regularMarketPrice"):
        raise RuntimeError(".info vide")
    contract = info.get("underlyingExchangeSymbol")
    rows = _rows(yf.Ticker(contract, session=session).history(period="1y")) if contract else []
    return {
        "metadata": {
            k: meta.get(k)
            for k in (
                "instrumentType", "regularMarketPrice", "regularMarketTime",
                "regularMarketChangePercent", "previousClose",
                "exchangeTimezoneName", "shortName", "currency",
            )
        },
        "info": {k: info.get(k) for k in ("underlyingExchangeSymbol", "expireIsoDate", "regularMarketPrice")},
        "extra_seconds": round(time.monotonic() - started, 2),
        "series": series,
        "contract": rows,
    }


def fetch() -> int:
    from curl_cffi import requests as curl_requests

    from app.services.yfinance_service import YFinanceService

    session = curl_requests.Session(impersonate="chrome124")
    out: dict = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symbols": {},
    }
    failed: list[str] = []
    for label, symbol in YFinanceService.YAHOO_COMMODITIES.items():
        record = None
        for attempt in range(2):
            try:
                record = read_symbol(session, symbol)
                break
            except Exception as e:  # noqa: BLE001 — nommée, puis sortie 3
                sys.stdout.write(f"{symbol} essai {attempt + 1} : {type(e).__name__}\n")
                time.sleep(5)
        if record is None:
            failed.append(symbol)
            continue
        out["symbols"][symbol] = {"label": label, **record}
    if failed:
        sys.stdout.write(f"illisibles : {failed} -- rien d'ecrit\n")
        return 3
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    return 0


def _gap(value: float, base: float) -> float:
    return (value - base) / base * 100.0


def _repeated_pct(rows: list[list]) -> float:
    same = sum(1 for a, b in zip(rows, rows[1:]) if a[1] == b[1])
    return round(same / max(1, len(rows) - 1) * 100.0, 2)


def _joined_on(series: list[list], contract: dict[str, float]) -> str | None:
    """Première séance à partir de laquelle la série EST le contrat coté."""
    joined = None
    for day, close, _ in reversed(series):
        if day not in contract or abs(_gap(close, contract[day])) > SAME_PCT:
            break
        joined = day
    return joined


def analyse(frozen: dict) -> dict:
    from app.services.markets_enrichment import compute_perf_n_back, compute_perf_ytd

    def perfs(rows: list[list]) -> dict:
        values = [r[1] for r in rows]
        return {
            "5d": compute_perf_n_back(values, 5),
            "1mo": compute_perf_n_back(values, 22),
            "ytd": compute_perf_ytd([(r[0], r[1]) for r in rows]),
        }

    out = []
    for symbol, rec in frozen["symbols"].items():
        meta, series, rows = rec["metadata"], rec["series"], rec["contract"]
        by_day = {r[0]: r[1] for r in rows}
        day = (
            datetime.fromtimestamp(meta["regularMarketTime"], timezone.utc)
            .astimezone(ZoneInfo(meta["exchangeTimezoneName"]))
            .date()
            .isoformat()
        )
        on_day = by_day.get(day)
        row: dict = {
            "symbol": symbol,
            "contract": rec["info"]["underlyingExchangeSymbol"],
            "expires": rec["info"]["expireIsoDate"],
            "quote_day": day,
            "c1": on_day is not None and abs(_gap(on_day, meta["regularMarketPrice"])) <= SAME_PCT,
            "joined_on": _joined_on(series, by_day),
            "extra_seconds": rec["extra_seconds"],
        }
        if rows:
            s, c = perfs(series), perfs(rows)
            row["perf_series"] = {k: round(v, 2) for k, v in s.items()}
            row["perf_contract"] = {k: round(v, 2) for k, v in c.items()}
            row["c2"] = any(abs(s[k] - c[k]) >= GAP_POINTS for k in s)
            days = {r[0] for r in series}
            row["coverage_pct"] = round(len(days & set(by_day)) / len(days) * 100.0, 1)
            row["late_days"] = (
                date.fromisoformat(rows[0][0]) - date.fromisoformat(series[0][0])
            ).days
            row["c3"] = row["coverage_pct"] >= 95.0 and row["late_days"] <= 7
            row["repeated_pct"] = [_repeated_pct(series), _repeated_pct(rows)]
            row["c4"] = row["repeated_pct"][1] <= row["repeated_pct"][0] + 5.0
            row["zero_volume_days"] = sum(1 for r in rows if r[2] == 0)
        else:
            row.update(c2=False, c3=False, c4=False)
        out.append(row)
    n = len(out)
    counts = {k: sum(1 for r in out if r[k]) for k in ("c1", "c2", "c3", "c4")}
    return {
        "measured_at": frozen["measured_at"],
        "n": n,
        "counts": counts,
        "pass": {
            "c1": counts["c1"] == n,
            "c2": counts["c2"] >= 3,
            "c3": counts["c3"] == n,
            "c4": counts["c4"] == n,
        },
        "rows": out,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        code = fetch()
        if code:
            return code
    with open(OUT, encoding="utf-8") as fh:
        result = analyse(json.load(fh))
    for row in result.pop("rows"):
        sys.stdout.write(json.dumps(row) + "\n")
    sys.stdout.write(json.dumps(result) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
