"""D135-0 et D140-0 — à quelle heure chaque champ passe à l'échelle d'une division ?

    python -m scripts.measure_division_echelle collecte --passages 6 --pause 600
    python -m scripts.measure_division_echelle analyse
    python -m scripts.measure_division_echelle rejeu

`collecte` (réseau) AJOUTE ses passages au gel `docs/phase0/division-echelle.json` ;
plusieurs réveils peuvent donc l'allonger. `analyse` (hors réseau) le relit.

Déjà vu avant d'écrire ces critères, et qui ne compte dans aucun : `SITM` et
`JMBRF` le 2026-12-07 (cours divisé devant une veille qui ne l'est pas, ou
l'inverse), et `division-du-jour.json` (14:31 à 14:40 UTC le 07/12).

Panel, par règle : TOUTES les lignes du calendrier servi (`markets_splits_calendar`,
lu le 2026-12-07 à 23:05 UTC) datées du 2026-12-08 (« jour »), toutes celles du
2026-12-09 (« lendemain », division pas encore passée), et six titres sans
division (« temoin ») : les lignes et places courantes du portefeuille.

## L'échelle, lue sans regarder la division

Un champ est comparé à LUI-MÊME. Tant que `regularMarketTime` ne bouge pas, le
dernier échange est le même : si le cours change pendant ce temps, c'est une
remise à l'échelle et rien d'autre. De même la veille, tant que la date de
séance du cours ne change pas. Le facteur observé est `valeur / première valeur`
du même segment ; il est dit « divisé » s'il vaut 1 / rapport à 2 % près.
Les rapports entre 1/1,1 et 1,1 (`5606.KL`) ne sont pas jugés : l'écart se
confond avec une correction de cours.

## Critères, fixés AVANT toute lecture

- E1 (heure) : pour chaque ligne « jour », l'intervalle entre le dernier passage
  à l'ancienne échelle et le premier à la nouvelle, pour le cours, la veille et
  l'événement mensuel. Un intervalle, jamais une heure inventée au milieu.
- E2 (D135, étendue) : lignes « jour » où, à un même passage, le cours et la
  veille ne sont pas à la même échelle. Une seule américaine hors `SITM` suffit à
  coder ; zéro sur des passages couvrant la bascule du cours, et la ligne se
  ferme sur ce constat. Zéro SANS avoir vu la bascule ne conclut rien.
- E3 (règle candidate, jugée sur E2) : « le dernier échange date d'avant la
  division ET |ln(cours/veille) + ln(rapport)| < |ln(cours/veille)| », ou son
  symétrique `- ln(rapport)`. Retenue si elle reconnaît TOUS les passages mêlés de
  E2 et AUCUN passage des lignes « lendemain » et « temoin » ni des passages
  « jour » à une seule échelle. Sinon la variation sort `null` avec sa raison tant
  que le dernier échange date d'avant la division, sans correction.
- E4 (D140) : passages où le cours est divisé alors que l'événement mensuel est
  absent ou que son instant n'est pas passé (`get_splits` l'écarte : la quantité
  détenue n'est pas corrigée), et passages inverses (événement passé, cours à
  l'ancienne échelle). Si le premier cas existe, raccourcir la durée du cache ne
  suffit PAS : la correction doit suivre l'échelle du cours, pas l'horloge.
- E5 (contrôle) : un « temoin » ou un « lendemain » dont un champ change
  d'échelle invalide la lecture de E1 à E4, à expliquer avant de conclure.

Une lecture en erreur est gardée avec le nom de l'erreur, jamais complétée. Un
passage où aucun témoin ne répond n'est pas écrit (sortie 3).

Instrument corrigé après le premier passage (23:06 UTC), critères inchangés : il
demandait le plan par `range=1y`, qui tait les divisions à venir (`5606.KL`,
`ATORX.ST`, `BID.VN` absentes, présentes par la requête de `get_splits`). La
sonde prend désormais la requête de l'application ; le plan de ce premier passage
est retiré du gel et nommé `wrong_request`, ses cotations restent.

`rejeu` (hors réseau), ajouté APRÈS lecture : une ligne achetée le 2026-12-01,
valorisée à chaque passage par trois règles (plan jamais relu de la journée, plan
jugé à l'horloge, règle servie par D140). Ce n'est pas un critère : la règle a été
écrite en connaissant ces passages.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote as urlquote

REPO = Path(__file__).resolve().parent.parent
FREEZE = REPO / "docs" / "phase0" / "division-echelle.json"
DAY, NEXT, NONE = "jour", "lendemain", "temoin"
# symbole : (rôle, actions nouvelles, actions anciennes)
PANEL = {
    "RC": (DAY, 1, 10),
    "APRE": (DAY, 1, 8),
    "0SZ.DU": (DAY, 1, 10),
    "0SZ.F": (DAY, 1, 10),
    "0SZ.SG": (DAY, 1, 10),
    "OSZ.MU": (DAY, 1, 10),
    "0RK9.IL": (DAY, 1, 1000),
    "7AL0.F": (DAY, 1, 1000),
    "7AL0.SG": (DAY, 1, 1000),
    "ATORX.ST": (DAY, 1, 1000),
    "ATORXs.XC": (DAY, 1, 1000),
    "5606.KL": (DAY, 42, 41),
    "BID.VN": (DAY, 117, 100),
    "CKKRETAIL.NS": (DAY, 6, 1),
    "AFX.VN": (NEXT, 13, 10),
    "DPR.VN": (NEXT, 2, 1),
    "DUB.AX": (NEXT, 1, 50),
    "DUBRF": (NEXT, 1, 50),
    "O5A.DU": (NEXT, 1, 50),
    "O5A.F": (NEXT, 1, 50),
    "O5A.SG": (NEXT, 1, 50),
    "ORN.JO": (NEXT, 1, 20),
    "T4Y.F": (NEXT, 1, 14),
    "TMX.AX": (NEXT, 1, 14),
    "RIO": (NONE, 1, 1),
    "EOG": (NONE, 1, 1),
    "TTAN": (NONE, 1, 1),
    "TMDX": (NONE, 1, 1),
    "AIXA.DE": (NONE, 1, 1),
    "ISDW.L": (NONE, 1, 1),
}
FIELDS = (
    "regularMarketPrice",
    "regularMarketTime",
    "regularMarketPreviousClose",
    "previousClose",
    "regularMarketChangePercent",
    "regularMarketDayLow",
    "regularMarketDayHigh",
    "fiftyTwoWeekLow",
    "fiftyTwoWeekHigh",
    "marketCap",
    "sharesOutstanding",
    "marketState",
    "exchangeTimezoneName",
    "lastSplitDate",
    "lastSplitFactor",
)
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{}"
EVENTS_SINCE = datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp()
TOLERANCE = 0.02
UNJUDGED = math.log(1.1)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(session, symbol: str) -> dict:
    import yfinance as yf

    from app.services.yfinance_service import CHART_MAX_SECONDS

    row: dict = {"read_at": _now()}
    try:
        info = yf.Ticker(symbol, session=session).info or {}
        row["quote"] = {k: info.get(k) for k in FIELDS}
    except Exception as e:  # noqa: BLE001 — l'erreur est une lecture, gardée nommée
        row["quote_error"] = type(e).__name__
    try:
        end = int(time.time())
        response = session.get(
            CHART.format(urlquote(symbol)),
            params={
                "period1": end - CHART_MAX_SECONDS,
                "period2": end,
                "interval": "1mo",
                "events": "splits",
            },
            timeout=20,
        )
        response.raise_for_status()
        result = response.json()["chart"]["result"][0]
        events = ((result.get("events") or {}).get("splits") or {}).values()
        row["events"] = [
            [e["date"], e["numerator"], e["denominator"]]
            for e in events
            if e["date"] >= EVENTS_SINCE
        ]
        closes = result["indicators"]["quote"][0].get("close") or []
        row["monthly_closes"] = closes[-3:]
    except Exception as e:  # noqa: BLE001
        row["events_error"] = type(e).__name__
    return row


def collecte(passages: int, pause: int) -> int:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome")
    frozen = json.loads(FREEZE.read_text(encoding="utf-8")) if FREEZE.exists() else []
    for n in range(passages):
        reading = {"started_at": _now(), "rows": {s: _read(session, s) for s in PANEL}}
        answered = [
            s
            for s, (role, _, _) in PANEL.items()
            if role == NONE
            and (reading["rows"][s].get("quote") or {}).get("regularMarketPrice")
        ]
        if not answered:
            sys.stdout.write("aucun temoin lu, passage non ecrit\n")
            return 3
        frozen.append(reading)
        FREEZE.write_text(
            json.dumps(frozen, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        sys.stdout.write(f"passage {n + 1}/{passages} {reading['started_at']}\n")
        sys.stdout.flush()
        if n + 1 < passages:
            time.sleep(pause)
    return 0


def rescaled(value: float | None, first: float | None, ratio: float) -> bool | None:
    """Vrai à la nouvelle échelle, faux à l'ancienne, `None` si ni l'une ni l'autre."""
    if not value or not first:
        return None
    if abs(value / first * ratio - 1) <= TOLERANCE:
        return True
    return False if abs(value / first - 1) <= TOLERANCE else None


def candidate(price: float, previous: float, ratio: float) -> bool:
    """E3, seconde moitié : retirer le rapport rapproche-t-il le cours de la veille ?"""
    move, step = math.log(price / previous), math.log(ratio)
    return min(abs(move + step), abs(move - step)) < abs(move)


def analyse() -> int:
    frozen = json.loads(FREEZE.read_text(encoding="utf-8"))
    out = sys.stdout.write
    out(f"{len(frozen)} passages, {frozen[0]['started_at']} a {frozen[-1]['started_at']}\n")
    out("par passage : cours veille evenement ; N nouvelle, a ancienne, ? non juge, - absent\n")
    for symbol, (role, new, old) in PANEL.items():
        ratio = new / old
        first: dict | None = None
        marks, changes = [], []
        for reading in frozen:
            row = reading["rows"][symbol]
            q = row.get("quote") or {}
            price, previous = q.get("regularMarketPrice"), q.get("regularMarketPreviousClose")
            if not price or not previous:
                marks.append("--")
                continue
            if first is None or first["regularMarketTime"] != q["regularMarketTime"]:
                first = q
                marks.append("|")
            sides = [
                rescaled(price, first["regularMarketPrice"], ratio),
                rescaled(previous, first["regularMarketPreviousClose"], ratio),
            ]
            if abs(math.log(ratio)) < UNJUDGED and role != NONE:
                sides = [None, None]
            mark = "".join({True: "N", False: "a", None: "?"}[s] for s in sides)
            if "events_error" in row:
                mark += "!"
            else:
                read = datetime.strptime(row["read_at"], "%Y-%m-%dT%H:%M:%SZ")
                stamp = read.replace(tzinfo=timezone.utc).timestamp()
                dates = [e[0] for e in row["events"]]
                mark += "-" if not dates else ("P" if max(dates) <= stamp else "f")
            if ratio != 1 and candidate(price, previous, ratio):
                mark += "*"
            marks.append(mark)
            state = (price, previous, q["regularMarketTime"], tuple(map(tuple, row.get("events") or [])))
            if not changes or changes[-1][1] != state:
                changes.append((row["read_at"], state))
        out(f"{symbol:13} {role:9} {new}/{old} {' '.join(marks)}\n")
        if role == DAY:
            for at, state in changes:
                out(f"    {at} cours {state[0]} veille {state[1]} echange {state[2]} ev {state[3]}\n")
    return 0


def rejeu(freeze: Path = FREEZE, panel: dict = PANEL) -> int:
    from datetime import date

    from app.services.portfolio_engine import split_scale_known

    frozen = json.loads(freeze.read_text(encoding="utf-8"))
    out = sys.stdout.write
    total: dict[str, dict[str, int]] = {}
    for symbol, (role, new, old) in panel.items():
        first: dict | None = None
        counts = {"lus": 0, "garde_faux": 0, "horloge_faux": 0, "servi_faux": 0, "servi_null": 0}
        for reading in frozen:
            row = reading["rows"].get(symbol) or {}  # ligne ajoutée après ce passage
            q = row.get("quote") or {}
            if "events" not in row or not q.get("regularMarketPrice"):
                continue
            price, traded = q["regularMarketPrice"], q["regularMarketTime"]
            if first is None or first["regularMarketTime"] != traded:
                first = q
            stamp = datetime.strptime(row["read_at"], "%Y-%m-%dT%H:%M:%SZ")
            now = stamp.replace(tzinfo=timezone.utc).timestamp()
            # L'échelle VRAIE du cours : un échange postérieur à l'instant se fait en
            # actions nouvelles ; sinon, le même échange dont le cours a été réécrit.
            moved = rescaled(price, first["regularMarketPrice"], new / old) if new != old else False
            events = [
                {"at": at, "day": f"{datetime.fromtimestamp(at, timezone.utc).date()}", "ratio": n / d}
                for at, n, d in row["events"]
            ]
            divided = any(traded >= e["at"] for e in events) or (
                abs(math.log(new / old)) >= UNJUDGED and moved is True
            )
            applied = [(date.fromisoformat(e["day"]), e["ratio"]) for e in events if e["at"] <= now]
            known = split_scale_known(
                events,
                applied,
                since=date(2026, 12, 1),
                traded_at=traded,
                price=price,
                previous=q.get("regularMarketPreviousClose"),
            )
            counts["lus"] += 1
            counts["garde_faux"] += divided
            counts["horloge_faux"] += divided != bool(applied)
            counts["servi_null"] += not known
            counts["servi_faux"] += known and divided != bool(applied)
        out(f"{symbol:13} {role:9} {counts}\n")
        for key, value in counts.items():
            total.setdefault(role, dict.fromkeys(counts, 0))[key] += value
    for role, counts in total.items():
        out(f"total {role:9} {counts}\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mesure", choices=("collecte", "analyse", "rejeu"))
    parser.add_argument("--passages", type=int, default=1)
    parser.add_argument("--pause", type=int, default=600)
    args = parser.parse_args()
    if args.mesure == "collecte":
        return collecte(args.passages, args.pause)
    return analyse() if args.mesure == "analyse" else rejeu()


if __name__ == "__main__":
    sys.exit(main())
