"""D120 — la variation du jour quand `previousClose` de Yahoo est le cours lui-même.

    python -m scripts.measure_variation_dimanche --fetch   # lit Yahoo, fige le JSON
    python -m scripts.measure_variation_dimanche           # relit le gel, rend le verdict

Les 32 symboles des trois instantanés de Marchés, plus `^NZ50`, la seule place
ouverte un dimanche soir UTC (témoin en séance). Pour chacun : les champs
`regularMarket…` et `previousClose` des métadonnées d'historique et de `.info` ;
pour un contrat à terme, les dix dernières clôtures du contrat coté (D118).

Connu AVANT d'écrire ces critères (gel D118 du 2026-12-06 à 20:33 UTC) :
`previousClose` égal au cours sur 9 matières premières sur 9, et
`regularMarketChangePercent` en accord avec la ligne de la veille sur `NG=F`,
`CL=F`, `ZW=F` et `GC=F`. Le reste n'est pas lu.

« Confondu » : `previousClose` égal au cours à 1e-6 près en relatif.

Critères fixés AVANT la lecture :

- C1 (le défaut est là) : au moins une matière première confondue dont
  `regularMarketChangePercent` vaut au moins 0,01 en valeur absolue. Sinon
  sortie 3, rien d'écrit : la fenêtre est passée.
- C2 (le champ dit vrai quand la veille est confondue) : la veille déduite,
  cours / (1 + pourcentage / 100), est à moins de 0,02 % de la ligne du contrat
  coté qui précède la date de la cotation. Passe à 100 % des confondus.
- C3 (le champ dit la même chose quand la veille est bonne) : sur chaque symbole
  NON confondu, et dont la cotation n'est pas écartée par `weekend_quote_day`,
  `regularMarketChangePercent` à moins de 0,01 point de cours / previousClose - 1.
  Passe à 100 %, sur au moins 10 symboles.
- Retenu si C2 et C3 passent : veille confondue -> variation officielle de
  Yahoo ; pourcentage absent -> `null` avec sa raison ; pourcentage nul -> 0.
  Si C2 ou C3 échoue : `null` avec sa raison pour toute veille confondue.
  Une veille non confondue n'est changée dans aucun cas.

Informatifs : les indices et paires confondus ; ce que `.info` sert comme veille
(`regularMarketPreviousClose`) et comme variation au même instant.

Sortie 3, rien d'écrit, si un symbole ne se lit pas en deux essais.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

OUT = "docs/phase0/variation-dimanche.json"
WITNESS = "^NZ50"
SAME_RATIO = 1e-6
PREV_GAP_PCT = 0.02
POINT_GAP = 0.01

META_FIELDS = (
    "instrumentType", "exchangeTimezoneName", "regularMarketPrice", "regularMarketTime",
    "regularMarketChange", "regularMarketChangePercent", "previousClose", "chartPreviousClose",
)
INFO_FIELDS = (
    "marketState", "regularMarketPrice", "regularMarketTime", "regularMarketChange",
    "regularMarketChangePercent", "regularMarketPreviousClose", "previousClose",
    "underlyingExchangeSymbol",
)


def read_symbol(session, symbol: str) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    meta = ticker.history_metadata or {}
    info = ticker.info or {}
    if not meta.get("regularMarketPrice") or not info.get("regularMarketPrice"):
        raise RuntimeError("cotation vide")
    rows = []
    if meta.get("instrumentType") == "FUTURE":
        frame = yf.Ticker(info["underlyingExchangeSymbol"], session=session).history(period="1mo")
        rows = [
            [ts.date().isoformat(), float(c)]
            for ts, c in zip(frame.index, frame["Close"])
            if c == c
        ][-10:]
        if not rows:
            raise RuntimeError("contrat vide")
    return {
        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "metadata": {k: meta.get(k) for k in META_FIELDS},
        "info": {k: info.get(k) for k in INFO_FIELDS},
        "contract": rows,
    }


def fetch() -> int:
    from curl_cffi import requests as curl_requests

    from app.services.yfinance_service import YFinanceService as Svc

    session = curl_requests.Session(impersonate="chrome124")
    symbols = [
        *Svc.YAHOO_COMMODITIES.values(), *Svc.YAHOO_INDICES.values(),
        *Svc.YAHOO_FOREX.values(), WITNESS,
    ]
    out: dict = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symbols": {},
    }
    failed: list[str] = []
    for symbol in symbols:
        for attempt in range(2):
            try:
                out["symbols"][symbol] = read_symbol(session, symbol)
                break
            except Exception as e:  # noqa: BLE001 — nommée, puis sortie 3
                sys.stdout.write(f"{symbol} essai {attempt + 1} : {type(e).__name__}\n")
                time.sleep(5)
        else:
            failed.append(symbol)
    if failed:
        sys.stdout.write(f"illisibles : {failed} -- rien d'ecrit\n")
        return 3
    if not analyse(out)["c1"]:
        sys.stdout.write("aucune matiere premiere confondue -- rien d'ecrit\n")
        return 3
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return 0


def analyse(frozen: dict) -> dict:
    from app.services.markets_enrichment import weekend_quote_day

    rows = []
    for symbol, rec in frozen["symbols"].items():
        meta, info = rec["metadata"], rec["info"]
        price, prev = meta["regularMarketPrice"], meta["previousClose"]
        pct = meta["regularMarketChangePercent"]
        day = (
            datetime.fromtimestamp(meta["regularMarketTime"], timezone.utc)
            .astimezone(ZoneInfo(meta["exchangeTimezoneName"])).date().isoformat()
        )
        row: dict = {
            "symbol": symbol,
            "type": meta["instrumentType"],
            "day": day,
            "state": info["marketState"],
            "price": price,
            "prev": prev,
            "pct": pct,
            "info_prev": info["regularMarketPreviousClose"],
            "info_pct": info["regularMarketChangePercent"],
            "discarded": weekend_quote_day({
                "price": price, "time": meta["regularMarketTime"],
                "timezone": meta["exchangeTimezoneName"],
                "instrument_type": meta["instrumentType"],
            }) is not None,
            "merged": bool(prev) and abs(price / prev - 1) <= SAME_RATIO,
        }
        if row["merged"] and rec["contract"]:
            before = [r for r in rec["contract"] if r[0] < day]
            row["contract_prev"] = before[-1] if before else None
            row["c2"] = bool(
                before and pct is not None
                and abs(price / (1 + pct / 100) / before[-1][1] - 1) * 100 <= PREV_GAP_PCT
            )
        elif prev and not row["merged"] and not row["discarded"]:
            row["c3"] = pct is not None and abs(pct - (price / prev - 1) * 100) <= POINT_GAP
        rows.append(row)
    c2 = [r["c2"] for r in rows if "c2" in r]
    c3 = [r["c3"] for r in rows if "c3" in r]
    return {
        "measured_at": frozen["measured_at"],
        "c1": any("c2" in r and abs(r["pct"] or 0) >= 0.01 for r in rows),
        "c2": [sum(c2), len(c2), bool(c2) and all(c2)],
        "c3": [sum(c3), len(c3), len(c3) >= 10 and all(c3)],
        "merged": [r["symbol"] for r in rows if r["merged"]],
        "rows": rows,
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
