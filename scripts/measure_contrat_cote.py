"""D148 — matières premières : le contrat nommé est-il celui que Yahoo cote ?

    python -m scripts.measure_contrat_cote --fetch   # lit Yahoo, fige le JSON
    python -m scripts.measure_contrat_cote           # relit le gel, rend le verdict

D118 lit les clôtures du contrat que `.info` nomme dans
`underlyingExchangeSymbol` (9 sur 9 justes le 2026-12-06). Pour chaque symbole
`…=F` : sa cotation officielle, celle du contrat nommé, et, quand elles ne
s'accordent pas, celles des six échéances suivantes.

Lu AVANT d'écrire ces critères, au MCP le 2026-12-11 vers 11:47 UTC : les neuf
matières de `markets_commodities` (BZ=F seul en désaccord : veille 88,17 contre
90,18 sur BZG27.NYM, et BZH27.NYM à 83,48 comme BZ=F). Ce panel P1 ne juge donc
rien. P2, aucun de ses symboles lu : il juge.

Critères fixés AVANT la lecture de P2 :

- Règle R1 : le contrat nommé est ÉCARTÉ si sa veille (`previousClose`) diffère
  de celle du symbole `=F` de plus de 0,02 %.
- C1 (pas de fausse alerte) : chaque symbole écarté a bien un autre contrat —
  prix différent de plus de 0,02 %, ou une échéance suivante qui s'accorde.
- C2 (pas d'oubli) : chaque symbole non écarté a le prix de son contrat à moins
  de 0,1 % du sien (les deux lectures se suivent).
- C3 (remplacement) : une seule des six échéances suivantes s'accorde à la fois
  sur la veille (0,02 %) et le prix (0,1 %).
- R1 est retenue si C1 et C2 passent sur P2 et P1 entiers. Le contrat n'est
  remplacé que si C3 passe sur chaque cas écarté ; sinon `null` avec sa raison.
  Si P2 n'écarte rien, C1 et C3 ne reposent que sur BZ=F, et c'est dit.

Sortie 3, rien d'écrit, si plus d'un symbole sur dix ne se lit pas ; un symbole
illisible isolé est nommé dans le gel.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone

OUT = "docs/phase0/contrat-cote.json"
CLOSE_PCT = 0.02
PRICE_PCT = 0.1
MONTHS = "FGHJKMNQUVXZ"
PANEL_P2 = (
    "HO=F", "RB=F", "PA=F", "ZS=F", "ZM=F", "ZL=F", "ZO=F", "ZR=F", "KC=F",
    "SB=F", "CC=F", "CT=F", "OJ=F", "LE=F", "HE=F", "GF=F", "ES=F", "NQ=F",
    "YM=F", "RTY=F", "ZN=F", "ZB=F",
)
META_KEYS = ("regularMarketPrice", "previousClose", "regularMarketTime")


def following(contract: str, count: int = 6) -> list[str]:
    """`BZG27.NYM` -> `BZH27.NYM`, `BZJ27.NYM`, … (codes de mois CME)."""
    head, exchange = contract.split(".", 1)
    root, month, year = head[:-3], head[-3], int(head[-2:])
    index = MONTHS.index(month)
    out = []
    for step in range(1, count + 1):
        years, position = divmod(index + step, 12)
        out.append(f"{root}{MONTHS[position]}{(year + years) % 100:02d}.{exchange}")
    return out


def _quote(session, symbol: str) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    ticker.history(period="1y")
    meta = ticker.history_metadata or {}
    return {k: meta.get(k) for k in META_KEYS}


def read_symbol(session, symbol: str) -> dict:
    import yfinance as yf

    continuous = _quote(session, symbol)
    info = yf.Ticker(symbol, session=session).info or {}
    contract = info.get("underlyingExchangeSymbol")
    if not contract or not continuous["previousClose"]:
        raise RuntimeError("contrat ou veille absents")
    record = {
        "continuous": continuous,
        "contract": contract,
        "expires": info.get("expireIsoDate"),
        "named": _quote(session, contract),
        "following": {},
    }
    if not agrees(continuous["previousClose"], record["named"]["previousClose"], CLOSE_PCT):
        for other in following(contract):
            try:
                record["following"][other] = _quote(session, other)
            except Exception as e:  # noqa: BLE001 — échéance non cotée, nommée
                record["following"][other] = {"error": type(e).__name__}
    return record


def fetch() -> int:
    from curl_cffi import requests as curl_requests

    from app.services.yfinance_service import YFinanceService

    session = curl_requests.Session(impersonate="chrome124")
    p1 = tuple(YFinanceService.YAHOO_COMMODITIES.values())
    out: dict = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symbols": {},
        "unreadable": [],
    }
    for panel, symbols in (("P1", p1), ("P2", PANEL_P2)):
        for symbol in symbols:
            for attempt in range(2):
                try:
                    out["symbols"][symbol] = {"panel": panel, **read_symbol(session, symbol)}
                    break
                except Exception as e:  # noqa: BLE001 — nommée dans le gel
                    sys.stdout.write(f"{symbol} essai {attempt + 1} : {type(e).__name__}\n")
                    time.sleep(3)
            else:
                out["unreadable"].append(symbol)
    if len(out["unreadable"]) * 10 > len(p1) + len(PANEL_P2):
        sys.stdout.write(f"illisibles : {out['unreadable']} -- rien d'ecrit\n")
        return 3
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    return 0


def agrees(reference: float | None, value: float | None, tolerance_pct: float) -> bool:
    if not reference or not value:
        return False
    return abs(value - reference) / abs(reference) * 100.0 <= tolerance_pct


def judge(record: dict) -> dict:
    base, named = record["continuous"], record["named"]
    same_close = agrees(base["previousClose"], named["previousClose"], CLOSE_PCT)
    same_price = agrees(base["regularMarketPrice"], named["regularMarketPrice"], PRICE_PCT)
    matches = [
        symbol
        for symbol, quote in record["following"].items()
        if agrees(base["previousClose"], quote.get("previousClose"), CLOSE_PCT)
        and agrees(base["regularMarketPrice"], quote.get("regularMarketPrice"), PRICE_PCT)
    ]
    row = {"excluded": not same_close, "matches": matches}
    if same_close:
        row["c2"] = same_price
    else:
        row["c1"] = bool(matches) or not agrees(
            base["regularMarketPrice"], named["regularMarketPrice"], CLOSE_PCT
        )
        row["c3"] = len(matches) == 1
    return row


def analyse(frozen: dict) -> dict:
    rows = [
        {"symbol": s, "panel": r["panel"], "contract": r["contract"], **judge(r)}
        for s, r in frozen["symbols"].items()
    ]
    excluded = [r for r in rows if r["excluded"]]
    return {
        "measured_at": frozen["measured_at"],
        "n": {p: sum(1 for r in rows if r["panel"] == p) for p in ("P1", "P2")},
        "unreadable": frozen["unreadable"],
        "excluded": excluded,
        "missed": [r["symbol"] for r in rows if r.get("c2") is False],
        "pass": {
            "c1": all(r["c1"] for r in excluded),
            "c2": all(r["c2"] for r in rows if not r["excluded"]),
            "c3": all(r["c3"] for r in excluded),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        code = fetch()
        if code:
            return code
    with open(OUT, encoding="utf-8") as fh:
        sys.stdout.write(json.dumps(analyse(json.load(fh)), indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
