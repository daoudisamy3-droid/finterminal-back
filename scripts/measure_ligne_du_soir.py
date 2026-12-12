"""D146 — après la cloche, la ligne du jour d'un ETF sectoriel est-elle finale ?

    python -m scripts.measure_ligne_du_soir collecte     # un tour, à chaque réveil
    python -m scripts.measure_ligne_du_soir collecte --jusqua 2026-12-12T05:00:00Z
    python -m scripts.measure_ligne_du_soir              # relit le gel, rend le verdict

`collecte` AJOUTE ses lectures au gel : plusieurs réveils se relaient sur une
soirée. Série lue comme `/markets/sector-performance` la lit : `history`
quotidien de yfinance, clôture ajustée, onze ETF SPDR.

Connu AVANT d'écrire ces critères, le vendredi 2026-12-11 vers 04:52 UTC au MCP :
`markets_sector_performance` sert `d` 2026-12-09 et écarte le 10 ;
`ticker_quote` donne `XLK` −4,15 % sur la séance close. Aucune ligne
quotidienne du soir lue sur les onze.

Définitions, pour une lecture :

- « D » : dernière séance XNYS close à l'instant de la lecture (calendrier
  publié, séances écourtées comprises) ;
- « du soir » : lue à New York le jour D ; « finale » : lue un jour suivant.
  La référence est la dernière lecture finale qui porte D et la ligne d'avant ;
- « rendement » : clôture(D) / clôture(ligne d'avant) − 1, pris dans la même
  lecture (un détachement postérieur rebase les deux, le rapport ne bouge pas) ;
- « accord » : moins de 0,02 point de rendement d'écart avec la référence.

Critères fixés AVANT la lecture :

- C0 (couverture) : une séance D n'est jugée que si les onze ont une référence,
  une lecture du soir entre 1 h et 4 h après la cloche et une à 4 h ou plus.
- C1 (la ligne tient) : sur les séances jugées, 100 % des lectures du soir
  prises 1 h ou plus après la cloche portent la ligne D, en accord avec la
  référence.

C1 tenu sur une séance jugée au moins : `/markets/sector-performance` sert D dès
une heure après la cloche du calendrier publié, et garde l'exclusion actuelle
avant, ou si le calendrier ne répond pas. C1 échoué : rien n'est changé dans
`app/` sur cette seule mesure. Informatif : pour chaque ETF, le délai depuis la
cloche à partir duquel toutes ses lectures du soir s'accordent.

Un symbole illisible est noté `error`, jamais remplacé. Sortie 3, rien d'écrit,
si aucune lecture n'aboutit.

VERDICT DU 2026-12-12 — C1 échoué sur la séance du 11/12 : les onze perdent la
ligne D chez la source de 01:04 à 02:00 UTC au moins (présente à 00:53 et à
02:24). Aucune des lignes présentes à +60 min ou plus ne s'écarte.

Règle R2, écrite APRÈS cette lecture, donc jugée sur les seules séances à
partir du 2026-12-14 : servir D une heure après la cloche quand la ligne D est
là ; absente, la réponse reste celle d'aujourd'hui (la séance d'avant, datée).

- R2a : sur les séances jugées (C0 inchangé), aucune lecture du soir à 1 h ou
  plus qui porte la ligne D ne s'écarte de la référence.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.services.sector_performance import PANEL as _SECTORS

OUT = "docs/phase0/ligne-du-soir.json"
PANEL = tuple(_SECTORS)
EVERY_SECONDS = 600
GAP_POINTS = 0.02
JUDGED_FROM_MIN = 60
LATE_FROM_MIN = 240
R2_FROM = "2026-12-14"
NEW_YORK = ZoneInfo("America/New_York")


def instant(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def read_symbol(session, symbol: str) -> dict:
    import yfinance as yf

    out: dict = {"symbol": symbol,
                 "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    try:
        frame = yf.Ticker(symbol, session=session).history(period="1mo")
        out["rows"] = [
            [day.date().isoformat(), float(close)]
            for day, close in frame["Close"].items() if close == close and close > 0
        ][-4:]
        if not out["rows"]:
            out["error"] = "serie vide"
    except Exception as e:  # noqa: BLE001 — nommée dans le gel
        out["error"] = type(e).__name__
    return out


def load() -> list[dict]:
    if not os.path.exists(OUT):
        return []
    with open(OUT, encoding="utf-8") as fh:
        return json.load(fh)["reads"]


def save(reads: list[dict]) -> None:
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('{"reads": [\n')
        fh.write(",\n".join(json.dumps(r, ensure_ascii=False) for r in reads))
        fh.write("\n]}\n")


def collect(until: datetime) -> int:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")
    reads, read_ok = load(), 0
    while True:
        turn = time.monotonic()
        batch = [read_symbol(session, s) for s in PANEL]
        read_ok += sum("error" not in r for r in batch)
        reads += batch
        # Réécrit à chaque tour : un arrêt du poste ne perd pas la soirée.
        if read_ok:
            save(reads)
        wait = max(0.0, EVERY_SECONDS - (time.monotonic() - turn))
        if datetime.now(timezone.utc) + timedelta(seconds=wait) > until:
            break
        time.sleep(wait)
    if not read_ok:
        sys.stdout.write("aucune lecture -- rien d'ecrit\n")
        return 3
    return 0


def last_close(at: datetime) -> tuple[str, datetime]:
    """(séance, cloche) : la dernière séance XNYS close à `at`."""
    import exchange_calendars as xcals

    calendar = xcals.get_calendar("XNYS")
    day = at.astimezone(NEW_YORK).date()
    sessions = calendar.sessions_in_range(day - timedelta(days=10), day)
    for session in reversed(sessions):
        close = calendar.session_close(session).to_pydatetime()
        if close <= at:
            return session.date().isoformat(), close
    raise ValueError(f"aucune seance close avant {at.isoformat()}")


def day_return(read: dict, day: str) -> float | None:
    rows = read["rows"]
    for i in range(1, len(rows)):
        if rows[i][0] == day:
            return rows[i][1] / rows[i - 1][1] - 1
    return None


def analyse(reads: list[dict]) -> dict:
    evening: dict[tuple[str, str], list[tuple[int, float | None]]] = {}
    reference: dict[tuple[str, str], float] = {}
    for read in sorted((r for r in reads if "error" not in r), key=lambda r: r["read_at"]):
        at = instant(read["read_at"])
        day, close = last_close(at)
        if at.astimezone(NEW_YORK).date().isoformat() == day:
            delay = int((at - close).total_seconds() // 60)
            evening.setdefault((read["symbol"], day), []).append((delay, day_return(read, day)))
        # Finale : toute séance de la lecture antérieure à son jour de New York.
        for d, _ in read["rows"]:
            if d < at.astimezone(NEW_YORK).date().isoformat():
                value = day_return(read, d)
                if value is not None:
                    reference[(read["symbol"], d)] = value

    def agrees(key: tuple[str, str], value: float | None) -> bool:
        return value is not None and abs(value - reference[key]) * 100 <= GAP_POINTS

    judged: dict[str, bool] = {}
    for day in sorted({d for _, d in evening}):
        judged[day] = all(
            (s, day) in reference
            and any(JUDGED_FROM_MIN <= m < LATE_FROM_MIN for m, _ in evening.get((s, day), []))
            and any(m >= LATE_FROM_MIN for m, _ in evening.get((s, day), []))
            for s in PANEL
        )
    faults: list[str] = []
    stable: dict[str, int | None] = {}
    for key, values in sorted(evening.items()):
        if key not in reference:
            continue
        since = None
        for delay, value in sorted(values, key=lambda v: v[0]):
            if not agrees(key, value):
                since = None
                if judged[key[1]] and delay >= JUDGED_FROM_MIN:
                    why = "ligne absente" if value is None else (
                        f"{value * 100:.2f} contre {reference[key] * 100:.2f}")
                    faults.append(f"{key[0]} {key[1]} +{delay} min : {why}")
            elif since is None:
                since = delay
        stable[f"{key[0]} {key[1]}"] = since
    later = [d for d, ok in judged.items() if ok and d >= R2_FROM]
    present = [
        (key, delay, value) for key, values in sorted(evening.items()) if key[1] in later
        for delay, value in values if delay >= JUDGED_FROM_MIN and value is not None
    ]
    wrong = [f"{k[0]} {k[1]} +{m} min" for k, m, v in present if not agrees(k, v)]
    return {
        "r2": {"seances": later, "lignes": len(present), "fausses": wrong,
               "r2a": (not wrong) if later else None},
        "reads": len(reads),
        "errors": sum("error" in r for r in reads),
        "jugees": judged,
        "c1": (not faults) if any(judged.values()) else None,
        "fautes": faults,
        "stable_depuis_min": stable,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", nargs="?", choices=("collecte", "analyse"), default="analyse")
    parser.add_argument("--jusqua", help="instant ISO 8601 avec fuseau ; absent : un seul tour")
    args = parser.parse_args()
    if args.action == "collecte":
        code = collect(instant(args.jusqua) if args.jusqua else datetime.now(timezone.utc))
        if code:
            return code
    sys.stdout.write(json.dumps(analyse(load()), indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
