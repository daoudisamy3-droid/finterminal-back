"""D144-0 — la série quotidienne est-elle divisée avant de porter sa division ?

    python -m scripts.measure_division_serie collecte
    python -m scripts.measure_division_serie analyse
    python -m scripts.measure_division_serie temoins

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

## Premier passage (2026-12-08 17:24 UTC) : S2 refuse la règle

`AFX.VN` a toute sa série à la nouvelle échelle et AUCUNE division au plan, ni
mensuel ni quotidien : « orpheline » ne la voit pas. `DPR.VN`, `DUB.AX`, `TMX.AX` sont
l'inverse, division annoncée et série ancienne : S3 dit donc refuser, pas corriger.

## Seconde règle (`refused`), critères fixés AVANT de l'appliquer à autre chose

La règle est née de ce passage et de `RC` : ni eux ni `AFX.VN` ne comptent. Le prix est
refusé si la série ne porte pas (colonne `Stock Splits`) de division postérieure au
jour du dernier échange coté, et que l'un des deux est vrai :

- A, « cotation » : sa clôture du jour de cet échange s'écarte du cours coté d'un
  rapport d'au moins 1,1 ;
- B, « plan » : le plan porte une division postérieure à sa dernière clôture et
  qu'elle ne porte pas.

- T1 (fausses alertes), `temoins` : les titres américains du gel `plan-divisions.json`
  sans division depuis le 01/12, 100 lus au moins. Au plus 1 % refusés, chacun nommé.
- T2 (défaut vu) : à partir du deuxième passage, TOUTE lecture « nouvelle » sans division
  portée est refusée. Conclure exige deux lignes neuves au moins dans cet état ; sinon
  la collecte continue, `BLNK` et `CETX` (11/12, dès 05:00 UTC) comprises.
- T3 (retour) : aucune lecture où la série porte la division n'est refusée, cotation
  ancienne ou non : clôtures et plan y sont à la même échelle.
- T1, T2 et T3 tenus : la règle est codée dans `quality.load_prices`. Sinon rien.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from scripts import measure_division_echelle as echelle

FREEZE = echelle.REPO / "docs" / "phase0" / "division-serie.json"
WITNESSES = FREEZE.with_name("division-serie-temoins.json")
US = re.compile(r"^[A-Z]{1,5}$")
# Lignes du calendrier servi, lues le 2026-12-08 à 16:33 UTC : 10/12, et 11/12 aux États-Unis.
PANEL = {
    **echelle.PANEL,
    "290740.KQ": ("10/12", 2, 1),
    "5078.T": ("10/12", 2, 1),
    "6108.TW": ("10/12", 700, 1000),
    "6141.TW": ("10/12", 793, 1000),
    "BUCIM.IS": ("10/12", 200, 100),
    "KAPSTON.NS": ("10/12", 5, 1),
    "KN5.F": ("10/12", 1, 20),
    "ORN.AX": ("10/12", 1, 20),
    "SPAL.BO": ("10/12", 5, 1),
    "SPAL.NS": ("10/12", 5, 1),
    "BLNK": ("11/12", 1, 30),
    "CETX": ("11/12", 1, 6),
    # Le reste du 11/12 (calendrier servi, 2026-12-10 23:04 UTC, rapport d'au moins 1,1),
    # ajouté avant toute lecture de ces lignes et avant leur ouverture.
    "CYPH": ("11/12", 1, 10),
    "JDZG": ("11/12", 1, 20),
    "MYSZ": ("11/12", 1, 2),
    "BLNK.MX": ("11/12", 1, 30),
    "C421.MU": ("11/12", 1, 6),
    "4464.KL": ("11/12", 1, 100),
    "AVENIQUE.BO": ("11/12", 7, 1),
    "JOJO.BO": ("11/12", 5, 1),
}


async def _read(service, symbol: str) -> dict:
    row: dict = {"read_at": echelle._now()}
    try:
        rows = await service.get_history(symbol, period="max", auto_adjust=False)
        row["series"] = [[str(r["Date"])[:10], r["Close"], r["Stock Splits"]] for r in rows[-8:]]
    except Exception as e:  # noqa: BLE001 — l'erreur est une lecture, gardée nommée
        row["series_error"] = type(e).__name__
    try:
        quote = await service.get_quote_snapshot(symbol)
        row["quote"] = {k: quote.get(k) for k in echelle.FIELDS}
    except Exception as e:  # noqa: BLE001
        row["quote_error"] = type(e).__name__
    try:
        events = await service.get_split_events(symbol)
        row["events"] = [e for e in events if e["at"] >= echelle.EVENTS_SINCE]
    except Exception as e:  # noqa: BLE001
        row["events_error"] = type(e).__name__
    return row


async def _collect(symbols) -> dict:
    from app.cache import Cache
    from app.services.yfinance_service import YFinanceService

    service = YFinanceService(Cache())  # jamais connecté : aucune lecture gardée
    return {s: await _read(service, s) for s in symbols}


def collecte() -> int:
    reading = {"started_at": echelle._now(), "rows": asyncio.run(_collect(PANEL))}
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


def traded(quote: dict | None) -> tuple[str, float] | None:
    """Jour (à la place) et cours du dernier échange coté."""
    q = quote or {}
    if not all(q.get(k) for k in ("regularMarketPrice", "regularMarketTime", "exchangeTimezoneName")):
        return None
    at = datetime.fromtimestamp(q["regularMarketTime"], timezone.utc)
    return str(at.astimezone(ZoneInfo(q["exchangeTimezoneName"])).date()), q["regularMarketPrice"]


def refused(series: list, events: list[dict], last: tuple[str, float] | None) -> str | None:
    """La seconde règle : « cotation », « plan », ou `None` si le prix est servi."""
    closes = {day: c for day, c, _ in series if c and c == c}
    carried = {day for day, _, ratio in series if ratio}
    if any(e["day"][:10] > max(closes) and e["day"][:10] not in carried for e in events):
        return "plan"
    if last is None or any(day > last[0] for day in carried) or last[0] not in closes:
        return None
    return "cotation" if abs(math.log(closes[last[0]] / last[1])) >= echelle.UNJUDGED else None


def reference(passages: list[dict], symbol: str) -> tuple[str, float] | None:
    """Jour (à la place) et cours du premier échange lu, antérieur à la division."""
    lines = (reading["rows"].get(symbol) or {} for reading in passages)
    return next((t for t in (traded(row.get("quote")) for row in lines) if t), None)


def scale(series: list, ref: tuple[str, float] | None, ratio: float) -> str:
    if ref is None or abs(math.log(ratio)) < echelle.UNJUDGED:
        return "non jugee"
    close = next((c for day, c, _ in series if day == ref[0] and c), None)
    moved = echelle.rescaled(close, ref[1], ratio)
    return {True: "nouvelle", False: "ancienne", None: "non jugee"}[moved]


def analyse() -> int:
    frozen = json.loads(FREEZE.read_text(encoding="utf-8"))
    before = json.loads(echelle.FREEZE.read_text(encoding="utf-8")) + frozen
    for reading in frozen:
        sys.stdout.write(f"passage {reading['started_at']}\n")
        for symbol, (role, new, old) in PANEL.items():
            row = reading["rows"].get(symbol)
            if row is None:  # ajoutée après ce passage
                continue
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
                f" refus {refused(row['series'], row['events'], traded(row.get('quote')))}"
                f" rapport {ratio:.4g} ref {reference(before, symbol)} fin {closes[-3:]}\n"
            )
    return 0


def temoins() -> int:
    rows = json.loads(WITNESSES.read_text(encoding="utf-8"))["rows"] if WITNESSES.exists() else {}
    # Le premier gel n'a laissé que 74 titres lisibles sur les 100 exigés : le second
    # (D139) complète, par la même règle. Un titre déjà lu n'est pas relu.
    missing = [
        s
        for name in ("plan-divisions.json", "calendrier-dividendes.json")
        for s in json.loads(FREEZE.with_name(name).read_text(encoding="utf-8"))["rows"]
        if US.match(s) and s not in rows
    ]
    if missing:
        rows |= asyncio.run(_collect(dict.fromkeys(missing)))
        WITNESSES.write_text(
            json.dumps({"started_at": echelle._now(), "rows": rows}, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
    read, compared, alerts, left = 0, 0, [], []
    for symbol, row in rows.items():
        last = traded(row.get("quote"))
        if "series" not in row or "events" not in row or last is None or row["events"]:
            left.append(symbol)
            continue
        read += 1
        compared += any(day == last[0] and c and c == c for day, c, _ in row["series"])
        why = refused(row["series"], row["events"], last)
        if why:
            alerts.append((symbol, why, last, row["series"][-2:]))
    sys.stdout.write(f"lus {read}, cloture comparee {compared}, refuses {len(alerts)}\n")
    sys.stdout.write(f"ecartes (erreur ou division depuis le 01/12) {left}\n")
    for alert in alerts:
        sys.stdout.write(f"{alert}\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mesure", choices=("collecte", "analyse", "temoins"))
    return {"collecte": collecte, "analyse": analyse, "temoins": temoins}[parser.parse_args().mesure]()


if __name__ == "__main__":
    sys.exit(main())
