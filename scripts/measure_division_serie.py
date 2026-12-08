"""D144-0 — la série quotidienne est-elle divisée avant de porter sa division ?

    python -m scripts.measure_division_serie collecte
    python -m scripts.measure_division_serie analyse

`collecte` (réseau) ajoute un passage au gel `docs/phase0/division-serie.json` ;
`analyse` le relit hors réseau. Les séries passent par le vrai
`YFinanceService.get_history(period="max", auto_adjust=False)`, sans cache.

Déjà vu avant d'écrire ces critères, et qui ne compte dans aucun : `RC` le
2026-12-08 (MCP `ticker_valuation_bands`, capitalisation de 725 M$ pour 80 M$ à la
cotation, `split_factor_since_filing` 1) et le saut d'échelle d'`AFX.VN` (D143-0).

Panel : celui de `measure_division_echelle`, lignes du 08/12 et du 09/12, six témoins.

## Les mots

- « orpheline » : le plan mensuel porte une division dont le jour est postérieur à la
  dernière clôture de la série. La série ne peut pas la porter : pas de bougie ce jour.
- Échelle de la série : sa clôture au jour du cours de référence (premier passage de
  `division-echelle.json`, échange antérieur à la division) vaut ce cours (« ancienne »)
  ou ce cours divisé par le rapport (« nouvelle »), à 2 % près ; sinon « non jugée »,
  comme tout rapport sous 1,1.

## Critères, fixés AVANT toute lecture

- S1 (défaut) : au moins une ligne orpheline, hors `RC` et `AFX.VN`, à l'échelle
  « nouvelle ». Zéro : `RC` reste un cas seul, rien n'est codé.
- S2 (règle) : « orpheline » reconnaît toute ligne à l'échelle « nouvelle » dont la
  colonne `Stock Splits` ne porte pas la division, et aucun témoin. Sinon la règle est
  refusée.
- S3 (corriger ou refuser) : ajouter la division orpheline au plan n'est juste que si
  TOUTES les orphelines jugées sont à l'échelle « nouvelle », `AFX.VN` comprise. Une
  seule à l'ancienne, ou non jugée avec un rapport d'au moins 1,1 : le prix est refusé
  (`null`, raison nommée, dix minutes), jamais corrigé.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from scripts import measure_division_echelle as echelle

FREEZE = echelle.REPO / "docs" / "phase0" / "division-serie.json"


async def _read(service, symbol: str) -> dict:
    row: dict = {"read_at": echelle._now()}
    try:
        rows = await service.get_history(symbol, period="max", auto_adjust=False)
        row["series"] = [[str(r["Date"])[:10], r["Close"], r["Stock Splits"]] for r in rows[-8:]]
    except Exception as e:  # noqa: BLE001 — l'erreur est une lecture, gardée nommée
        row["series_error"] = type(e).__name__
    try:
        events = await service.get_split_events(symbol)
        row["events"] = [e for e in events if e["at"] >= echelle.EVENTS_SINCE]
    except Exception as e:  # noqa: BLE001
        row["events_error"] = type(e).__name__
    return row


async def _collect() -> dict:
    from app.cache import Cache
    from app.services.yfinance_service import YFinanceService

    service = YFinanceService(Cache())  # jamais connecté : aucune lecture gardée
    return {s: await _read(service, s) for s in echelle.PANEL}


def collecte() -> int:
    reading = {"started_at": echelle._now(), "rows": asyncio.run(_collect())}
    if not any(
        reading["rows"][s].get("series")
        for s, (role, _, _) in echelle.PANEL.items()
        if role == echelle.NONE
    ):
        sys.stdout.write("aucun temoin lu, passage non ecrit\n")
        return 3
    frozen = json.loads(FREEZE.read_text(encoding="utf-8")) if FREEZE.exists() else []
    frozen.append(reading)
    FREEZE.write_text(
        json.dumps(frozen, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    return 0


def reference(passages: list[dict], symbol: str) -> tuple[str, float] | None:
    """Jour (à la place) et cours du premier échange lu, antérieur à la division."""
    for reading in passages:
        q = reading["rows"][symbol].get("quote") or {}
        if q.get("regularMarketPrice") and q.get("regularMarketTime"):
            zone = ZoneInfo(q["exchangeTimezoneName"])
            day = datetime.fromtimestamp(q["regularMarketTime"], timezone.utc).astimezone(zone)
            return str(day.date()), q["regularMarketPrice"]
    return None


def scale(series: list, ref: tuple[str, float] | None, ratio: float) -> str:
    if ref is None or abs(math.log(ratio)) < echelle.UNJUDGED:
        return "non jugee"
    close = next((c for day, c, _ in series if day == ref[0] and c), None)
    moved = echelle.rescaled(close, ref[1], ratio)
    return {True: "nouvelle", False: "ancienne", None: "non jugee"}[moved]


def analyse() -> int:
    before = json.loads(echelle.FREEZE.read_text(encoding="utf-8"))
    for reading in json.loads(FREEZE.read_text(encoding="utf-8")):
        sys.stdout.write(f"passage {reading['started_at']}\n")
        for symbol, (role, new, old) in echelle.PANEL.items():
            row = reading["rows"][symbol]
            if "series" not in row or "events" not in row:
                error = row.get("series_error") or row.get("events_error")
                sys.stdout.write(f"{symbol:13} {role:9} {error}\n")
                continue
            closes = [(day, c) for day, c, _ in row["series"] if c and c == c]
            orphans = [e["day"][:10] for e in row["events"] if e["day"][:10] > closes[-1][0]]
            carried = [day for day, _, ratio in row["series"] if ratio]
            ratio = row["events"][-1]["ratio"] if row["events"] else new / old
            verdict = scale(row["series"], reference(before, symbol), ratio)
            sys.stdout.write(
                f"{symbol:13} {role:9} orpheline {orphans} portee {carried} echelle {verdict}"
                f" rapport {ratio:.4g} ref {reference(before, symbol)} fin {closes[-3:]}\n"
            )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mesure", choices=("collecte", "analyse"))
    return collecte() if parser.parse_args().mesure == "collecte" else analyse()


if __name__ == "__main__":
    sys.exit(main())
