"""D126 — la variation d'un indice entre l'ouverture de sa place et le premier cours de Yahoo.

    python -m scripts.measure_ouverture_indices --watch 2026-12-07T02:25:00Z
    python -m scripts.measure_ouverture_indices           # relit le gel, rend le verdict

`--watch` relit chaque indice toutes les deux minutes jusqu'à l'heure donnée et
fige les lectures à chaque tour. Panel : les indices d'Asie dont la place ouvre
entre 01:00 et 02:00 UTC (Taipei, Singapour, Kuala Lumpur, Hong Kong, Shanghai,
Shenzhen, Jakarta), et les treize indices de `markets_indices`, lus une fois au
début (témoins de C3).

Connu AVANT d'écrire ces critères : `^N225` seul, le 2026-12-07 de 00:10 à
00:12 UTC (veille = cours = 59 944,73, pourcentage 0, cours daté du vendredi),
et `markets_indices` au MCP à 00:25 UTC (treize indices sans veille confondue).
Aucune lecture du panel.

Définitions, pour une lecture :

- « confondue » : `previousClose` égal au cours à 1e-6 près en relatif ;
- « état E » : confondue, et `regularMarketChangePercent` absent ou inférieur à
  0,001 en valeur absolue ;
- « cours d'avant séance » : `regularMarketTime` antérieur à
  `currentTradingPeriod.regular.start` des mêmes métadonnées ;
- « ligne précédente » : dernière clôture quotidienne datée avant la date
  locale du cours.

Critères fixés AVANT la lecture :

- C1 (le défaut est général) : l'état E se lit sur au moins 2 indices du panel.
  Sinon rien n'est changé dans `app/` sur cette seule mesure.
- C2 (la ligne précédente dit la vraie variation) : pour chaque indice vu en
  état E ET lu avant lui avec une veille non confondue pour la même date de
  cours, la ligne précédente lue en état E est à moins de 0,02 % de cette
  veille officielle. Passe à 100 %, sur au moins 2 indices.
- C3 (elle la dit aussi hors du défaut) : sur chaque indice, panel et témoins,
  à sa première lecture non confondue, ligne précédente à moins de 0,02 % de
  `previousClose`. Passe à 100 %, sur au moins 15 indices.
- C4 (le défaut se reconnaît sans regarder le zéro) : 100 % des lectures en
  état E portent un cours d'avant séance.
- Retenu si C1 et C4 passent :
  - C2 et C3 passent : variation recalculée sur la ligne précédente ;
  - sinon : `null` avec sa raison.
  Si C4 échoue, une variation réellement nulle ne se distingue pas du défaut
  par l'heure : ne rien retenir sans une autre mesure.

Informatif : durée de l'état E, en minutes depuis l'ouverture déclarée.

Un symbole illisible à une lecture est noté `error` à cette lecture, jamais
remplacé. Sortie 3, rien d'écrit, si aucune lecture du panel n'aboutit.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

OUT = "docs/phase0/ouverture-indices.json"
PANEL = ("^TWII", "^STI", "^KLSE", "^HSI", "000001.SS", "399001.SZ", "^JKSE")
EVERY_SECONDS = 120
SAME_RATIO = 1e-6
ZERO_PCT = 0.001
PREV_GAP_PCT = 0.02
META_FIELDS = (
    "instrumentType", "exchangeTimezoneName", "regularMarketPrice", "regularMarketTime",
    "regularMarketChangePercent", "previousClose",
)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_symbol(session, symbol: str) -> dict:
    import yfinance as yf

    from app.services.yfinance_service import YFinanceService as Svc

    out: dict = {"symbol": symbol, "read_at": _now()}
    try:
        ticker = yf.Ticker(symbol, session=session)
        rows = Svc._daily_closes(ticker.history(period="1mo"))  # noqa: SLF001 — même lecture que le service
        meta = ticker.history_metadata or {}
        out.update({k: meta.get(k) for k in META_FIELDS})
        start = ((meta.get("currentTradingPeriod") or {}).get("regular") or {}).get("start")
        out["session_start"] = int(start.timestamp()) if hasattr(start, "timestamp") else start
        out["rows"] = [[d[:10], c] for d, c in rows[-4:]]
        if not out["regularMarketPrice"] or not rows:
            out["error"] = "cotation vide"
    except Exception as e:  # noqa: BLE001 — nommée dans le gel
        out["error"] = type(e).__name__
    return out


def watch(until: datetime) -> int:
    from curl_cffi import requests as curl_requests

    from app.services.yfinance_service import YFinanceService as Svc

    session = curl_requests.Session(impersonate="chrome124")
    started = _now()
    reads = [
        read_symbol(session, s) for s in Svc.YAHOO_INDICES.values() if s not in PANEL
    ]
    n_panel = 0
    while datetime.now(timezone.utc) < until:
        turn = time.monotonic()
        batch = [read_symbol(session, s) for s in PANEL]
        n_panel += sum("error" not in r for r in batch)
        reads += batch
        # Réécrit à chaque tour : un arrêt du poste ne perd pas l'ouverture lue.
        if n_panel:
            with open(OUT, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"started_at": started, "ended_at": _now()})[:-1])
                fh.write(', "reads": [\n')
                fh.write(",\n".join(json.dumps(r, ensure_ascii=False) for r in reads))
                fh.write("\n]}\n")
        time.sleep(max(0.0, EVERY_SECONDS - (time.monotonic() - turn)))
    if not n_panel:
        sys.stdout.write("aucune lecture du panel -- rien d'ecrit\n")
        return 3
    return 0


def judge(read: dict) -> dict:
    price, prev = read["regularMarketPrice"], read["previousClose"]
    pct, start = read["regularMarketChangePercent"], read["session_start"]
    day = (
        datetime.fromtimestamp(read["regularMarketTime"], timezone.utc)
        .astimezone(ZoneInfo(read["exchangeTimezoneName"])).date().isoformat()
    )
    merged = bool(prev) and abs(price / prev - 1) <= SAME_RATIO
    before = [c for d, c in read["rows"] if d < day]
    return {
        "symbol": read["symbol"], "read_at": read["read_at"], "day": day,
        "price": price, "prev": prev, "pct": pct,
        "merged": merged,
        "state_e": merged and (pct is None or abs(pct) < ZERO_PCT),
        "before_session": start is not None and read["regularMarketTime"] < start,
        "session_start": start,
        "row_before": before[-1] if before else None,
    }


def _close(a: float | None, b: float | None) -> bool:
    return bool(a and b) and abs(a / b - 1) * 100 <= PREV_GAP_PCT


def analyse(frozen: dict) -> dict:
    by_symbol: dict[str, list[dict]] = {}
    errors = 0
    for read in frozen["reads"]:
        if "error" in read:
            errors += 1
            continue
        by_symbol.setdefault(read["symbol"], []).append(judge(read))
    c2: dict[str, bool] = {}
    c3: dict[str, bool] = {}
    state_e: dict[str, dict] = {}
    c4: list[bool] = []
    for symbol, reads in by_symbol.items():
        clean = next((r for r in reads if r["prev"] and not r["merged"]), None)
        if clean:
            c3[symbol] = _close(clean["row_before"], clean["prev"])
        hits = [r for r in reads if r["state_e"]]
        if not hits:
            continue
        c4 += [r["before_session"] for r in hits]
        first = hits[0]
        state_e[symbol] = {
            "first": first["read_at"], "last": hits[-1]["read_at"], "reads": len(hits),
            "session_start": first["session_start"], "day": first["day"],
            "price": first["price"], "row_before": first["row_before"],
        }
        earlier = [
            r for r in reads
            if r["read_at"] < first["read_at"] and r["day"] == first["day"]
            and r["prev"] and not r["merged"]
        ]
        if earlier:
            state_e[symbol]["official_prev"] = earlier[-1]["prev"]
            c2[symbol] = all(_close(h["row_before"], earlier[-1]["prev"]) for h in hits)
    return {
        "started_at": frozen["started_at"], "ended_at": frozen["ended_at"],
        "reads": len(frozen["reads"]), "errors": errors, "state_e": state_e,
        "c1": [len([s for s in state_e if s in PANEL]), len([s for s in state_e if s in PANEL]) >= 2],
        "c2": [sum(c2.values()), len(c2), len(c2) >= 2 and all(c2.values())],
        "c3": [sum(c3.values()), len(c3), len(c3) >= 15 and all(c3.values())],
        "c3_failed": [s for s, ok in c3.items() if not ok],
        "c4": [sum(c4), len(c4), bool(c4) and all(c4)],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch", metavar="JUSQU_A", help="instant ISO 8601 avec fuseau")
    args = parser.parse_args()
    if args.watch:
        code = watch(datetime.fromisoformat(args.watch))
        if code:
            return code
    with open(OUT, encoding="utf-8") as fh:
        result = analyse(json.load(fh))
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
