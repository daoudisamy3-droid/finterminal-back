"""D143-0 — après l'ouverture, la veille servie est-elle divisée, et sait-on le voir ?

    python -m scripts.measure_division_veille collecte --passages 12 --pause 300
    python -m scripts.measure_division_veille analyse
    python -m scripts.measure_division_veille rejeu

`collecte` (réseau) AJOUTE ses passages au gel `docs/phase0/division-veille.json`.
`analyse` et `rejeu` le relisent hors réseau. `analyse --gel <fichier>` relit un
autre gel : sur `division-echelle.json`, déjà lu, c'est un essai de l'instrument.

Déjà vu avant d'écrire ces critères, et qui ne compte dans aucun : `BID.VN` et les
autres lignes du 2026-12-08 (`docs/phase0/division-echelle.md`).

Panel, par règle : TOUTES les lignes du calendrier servi (`markets_splits_calendar`,
lu le 2026-12-08 à 16:33 UTC) datées du 2026-12-09 et du 2026-12-10, six témoins
sans division, et `BID.VN`, gardée pour la seule durée (V4).

## La vérité, lue sans les règles jugées

`P0` est le cours d'avant la division : celui du PREMIER passage qui porte le
dernier échange antérieur à l'instant (Yahoo réécrit parfois ce cours ensuite).
Une fois un échange postérieur à l'instant, la veille servie est « non divisée » si
elle vaut `P0` à 2 % près, « divisée » si elle vaut `P0 / rapport` à 2 % près, « non
jugée » sinon (échange manqué entre deux passages, séance suivante). Le rapport est
celui de l'événement, pas du calendrier (117,96 pour 100, et non 117). Sous 1,1, une
division se confond avec un écart de séance : non jugée.

## Les deux règles, servables sans mémoire

- R1 (série quotidienne) : la veille divisée par la dernière clôture quotidienne
  d'AVANT le jour du dernier échange vaut le rapport, à 2 % près. Coûte une lecture
  de plus ; ne dépend pas du mouvement du jour.
- R2 (cotation seule) : le dernier échange est du jour de la division, à l'heure de
  la place, et |ln(cours/veille) + ln(rapport)| < |ln(cours/veille)|. Ne coûte que le
  plan, mais une vraie chute de plus de la moitié du rapport la trompe.

## Critères, fixés AVANT toute lecture

- Couverture : une ligne est jugée avec un `P0` et trois passages au moins où sa
  veille est « divisée » ou « non divisée ». On ne conclut que sur deux lignes jugées
  de Ho Chi Minh ou Hanoi (`.VN`) et cinq lignes jugées en tout. Sinon la collecte
  continue sur les lignes du calendrier des jours suivants, ajoutées par la même règle.
- V1 (étendue) : les lignes à veille « non divisée » à un passage au moins. Zéro, et
  D143 se ferme sans code : `BID.VN` reste un cas seul, écrit comme tel.
- V2 (règle) : une règle est retenue si elle reconnaît TOUS les passages « non divisée »
  et AUCUN passage « divisée » ni de témoin. Les deux passent : R1.
  Une règle sans réponse (clôture absente) à un passage « non divisée » l'a manqué.
  Aucune ne passe : celle qui n'en manque aucun, avec au plus 5 % de fausses alertes
  sur les passages « divisée », sert `null` avec sa raison, sans correction. Sinon rien
  n'est codé.
- V3 (correction) : variation corrigée = cours / (veille / rapport) - 1. Servie si elle
  est à 0,5 point au plus de cours / (P0 / rapport) - 1 à tous les passages « non
  divisée » ; sinon `null` avec sa raison.
- V4 (durée) : l'intervalle entre le dernier passage « non divisée » et le premier où la
  veille a changé, `BID.VN` comprise. Au-delà du premier échange de la séance suivante,
  la règle doit couvrir cette séance aussi, et R2 est refusée d'office.
- V5 (contrôle) : chaque témoin reçoit une division FICTIVE de 117 pour 100, à l'instant
  de son dernier échange ; sa veille étant juste, une règle qui le reconnaît se trompe.
  C'est le plus petit rapport vu en défaut (`BID.VN`), donc le plus facile à confondre
  avec un mouvement. Avant la division, la garde « échange postérieur » tait les deux
  règles par construction : ces passages ne prouvent rien et ne comptent pas.
- V6 (D140) : `rejeu` sur les lignes du panel, attendu `servi_faux` 0. Un seul faux
  rouvre D140 par une ligne neuve, avec le titre et le passage.

Une lecture en erreur est gardée avec le nom de l'erreur, jamais complétée. Un
passage où aucun témoin ne répond n'est pas écrit (sortie 3).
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
from zoneinfo import ZoneInfo

from scripts import measure_division_echelle as echelle

FREEZE = echelle.REPO / "docs" / "phase0" / "division-veille.json"
NINTH, TENTH, WITNESS, SPAN = "09/12", "10/12", echelle.NONE, "duree"
FICTIVE = 1.17
# symbole : (rôle, actions nouvelles, actions anciennes), rapport du calendrier
PANEL = {
    **{s: (NINTH, n, o) for s, (role, n, o) in echelle.PANEL.items() if role == echelle.NEXT},
    "290740.KQ": (TENTH, 2, 1),
    "5078.T": (TENTH, 2, 1),
    "6108.TW": (TENTH, 700, 1000),
    "6141.TW": (TENTH, 793, 1000),
    "BUCIM.IS": (TENTH, 200, 100),
    "KAPSTON.NS": (TENTH, 5, 1),
    "KN5.F": (TENTH, 1, 20),
    "ORN.AX": (TENTH, 1, 20),
    "SPAL.BO": (TENTH, 5, 1),
    "SPAL.NS": (TENTH, 5, 1),
    "BID.VN": (SPAN, 117, 100),
    # Lignes du 11/12, même règle (calendrier servi, 2026-12-10 23:04 UTC, rapport d'au
    # moins 1,1), ajoutées avant toute lecture et avant leur ouverture.
    **{
        s: ("11/12", n, o)
        for s, n, o in (
            ("4464.KL", 1, 100), ("AVENIQUE.BO", 7, 1), ("JOJO.BO", 5, 1), ("BLNK", 1, 30),
            ("CETX", 1, 6), ("CYPH", 1, 10), ("JDZG", 1, 20), ("MYSZ", 1, 2),
        )
    },
    **{s: v for s, v in echelle.PANEL.items() if v[0] == echelle.NONE},
}
TOLERANCE = echelle.TOLERANCE
BEFORE, UNDIVIDED, DIVIDED, UNJUDGED = "avant", "non divisee", "divisee", "non jugee"


def _daily(session, symbol: str) -> dict:
    try:
        response = session.get(
            echelle.CHART.format(urlquote(symbol)),
            params={"range": "1mo", "interval": "1d"},
            timeout=20,
        )
        response.raise_for_status()
        result = response.json()["chart"]["result"][0]
        closes = result["indicators"]["quote"][0].get("close") or []
        return {"daily": [list(bar) for bar in zip(result.get("timestamp") or [], closes)][-5:]}
    except Exception as e:  # noqa: BLE001 — l'erreur est une lecture, gardée nommée
        return {"daily_error": type(e).__name__}


def collecte(passages: int, pause: int) -> int:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome")
    frozen = json.loads(FREEZE.read_text(encoding="utf-8")) if FREEZE.exists() else []
    for n in range(passages):
        reading = {"started_at": echelle._now(), "rows": {}}
        for symbol in PANEL:
            reading["rows"][symbol] = {
                **echelle._read(session, symbol),
                **_daily(session, symbol),
            }
        if not any(
            (reading["rows"][s].get("quote") or {}).get("regularMarketPrice")
            for s, (role, _, _) in PANEL.items()
            if role == WITNESS
        ):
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


def _near(value: float, target: float) -> bool:
    return abs(value / target - 1) <= TOLERANCE


def _local_day(stamp: float, zone: str):
    return datetime.fromtimestamp(stamp, timezone.utc).astimezone(ZoneInfo(zone)).date()


def truth(previous: float, before: float | None, ratio: float) -> str:
    """La veille servie contre `P0`, le cours d'avant la division."""
    if not before or abs(math.log(ratio)) < echelle.UNJUDGED:
        return UNJUDGED
    if _near(previous, before):
        return UNDIVIDED
    return DIVIDED if _near(previous, before / ratio) else UNJUDGED


def rule_daily(q: dict, daily: list | None, at: float, ratio: float) -> bool | None:
    """R1. `None` : aucune clôture d'avant le jour du dernier échange."""
    traded, zone = q["regularMarketTime"], q["exchangeTimezoneName"]
    if traded < at or abs(math.log(ratio)) < echelle.UNJUDGED:
        return False
    day = _local_day(traded, zone)
    closes = [c for stamp, c in daily or [] if c and _local_day(stamp, zone) < day]
    return _near(q["regularMarketPreviousClose"] / closes[-1], ratio) if closes else None


def rule_quote(q: dict, at: float, ratio: float) -> bool:
    """R2."""
    traded, zone = q["regularMarketTime"], q["exchangeTimezoneName"]
    if traded < at or abs(math.log(ratio)) < echelle.UNJUDGED:
        return False
    if _local_day(traded, zone) != _local_day(at, zone):
        return False
    move = math.log(q["regularMarketPrice"] / q["regularMarketPreviousClose"])
    return abs(move + math.log(ratio)) < abs(move)


def judge(rows: list[dict], *, witness: bool = False) -> list[dict]:
    """Un passage lisible par entrée : la vérité, les deux règles, l'écart de V3."""
    known = [e for row in rows for e in row.get("events") or []]
    at, new, old = max(known) if known else (math.inf, 1, 1)
    ratio = FICTIVE if witness else new / old
    before, before_time, out = None, None, []
    for row in rows:
        q = row.get("quote") or {}
        if not all(
            q.get(k)
            for k in (
                "regularMarketPrice",
                "regularMarketPreviousClose",
                "regularMarketTime",
                "exchangeTimezoneName",
            )
        ):
            continue
        price, previous, traded = (
            q["regularMarketPrice"],
            q["regularMarketPreviousClose"],
            q["regularMarketTime"],
        )
        entry = {"read_at": row["read_at"], "price": price, "previous": previous, "traded": traded}
        if witness:
            entry |= {"truth": WITNESS, "gap": None}
        elif traded < at:
            if traded != before_time:
                before, before_time = price, traded
            entry |= {"truth": BEFORE, "gap": None}
        else:
            entry["truth"] = truth(previous, before, ratio)
            entry["gap"] = (
                abs(price / (previous / ratio) - price / (before / ratio)) * 100
                if entry["truth"] == UNDIVIDED
                else None
            )
        instant = traded if witness else at
        entry["R1"] = rule_daily(q, row.get("daily"), instant, ratio)
        entry["R2"] = rule_quote(q, instant, ratio)
        out.append(entry)
    return out


def analyse(freeze: Path = FREEZE) -> int:
    frozen = json.loads(freeze.read_text(encoding="utf-8"))
    panel = {**echelle.PANEL, **PANEL}
    out = sys.stdout.write
    out(f"{len(frozen)} passages, {frozen[0]['started_at']} a {frozen[-1]['started_at']}\n")
    total: dict[str, dict[str, int]] = {}
    for symbol in frozen[-1]["rows"]:
        role = panel[symbol][0]
        rows = [r["rows"][symbol] for r in frozen if symbol in r["rows"]]
        entries = judge(rows, witness=role == WITNESS)
        counts: dict[str, dict[str, int]] = {}
        for e in entries:
            for box in (counts, total):
                c = box.setdefault(e["truth"], {"lus": 0, "R1": 0, "R1_muette": 0, "R2": 0})
                c["lus"] += 1
                c["R1"] += e["R1"] is True
                c["R1_muette"] += e["R1"] is None
                c["R2"] += e["R2"]
        judged = sum(e["truth"] in (UNDIVIDED, DIVIDED) for e in entries)
        gaps = [e["gap"] for e in entries if e["gap"] is not None]
        out(f"{symbol:11} {role:7} jugee {'oui' if judged >= 3 else 'non'} {counts}")
        out(f" V3 {max(gaps):.3f} pt\n" if gaps else "\n")
        last = None
        for e in entries if role != WITNESS else []:
            if last != (e["previous"], e["truth"]):
                last = (e["previous"], e["truth"])
                out(f"    {e['read_at']} cours {e['price']} veille {last[0]} {last[1]}\n")
    for kind, c in total.items():
        out(f"total {kind:12} {c}\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mesure", choices=("collecte", "analyse", "rejeu"))
    parser.add_argument("--passages", type=int, default=1)
    parser.add_argument("--pause", type=int, default=300)
    parser.add_argument("--gel", type=Path, default=FREEZE)
    args = parser.parse_args()
    if args.mesure == "collecte":
        return collecte(args.passages, args.pause)
    return analyse(args.gel) if args.mesure == "analyse" else echelle.rejeu(FREEZE, PANEL)


if __name__ == "__main__":
    sys.exit(main())
