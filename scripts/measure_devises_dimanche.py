"""D112 — une cotation de change du dimanche matin devient le cours du jour.

    python -m scripts.measure_devises_dimanche --fetch   # lit Yahoo, fige le JSON
    python -m scripts.measure_devises_dimanche           # relit le gel, rend le verdict

Pour les dix paires de `YAHOO_FOREX` : `history_metadata` (cotation officielle)
et les barres d'une heure sur un mois (quatre dimanches passés au moins).

Critères fixés AVANT la lecture. « Réouverture » = dimanche 17:00 à New York,
« clôture hebdomadaire » = vendredi 17:00 à New York (D103).

- S1 : cotations officielles datées d'un dimanche (date locale de la place) ;
  pour chacune, son heure à New York et sa position par rapport à la
  réouverture.
- S2 : sur chaque week-end du mois, barres d'une heure commencées entre la
  clôture hebdomadaire et la réouverture (marché fermé), et première barre
  commencée à partir de la réouverture. La réouverture est établie si, sur
  CHAQUE week-end complet et CHAQUE paire, une barre commence dans l'heure qui
  suit 17:00 à New York le dimanche, et si les barres de la fenêtre fermée sont
  au plus des points isolés (moins de trois par week-end et par paire).
- S3 : écart de chaque cotation de dimanche (avant réouverture) à T', la
  dernière barre d'une heure commencée avant le vendredi 17:00 à New York.
  Informatif : la règle ne dépend pas de sa taille (D103 : la date est fausse
  sur toutes, le cours sur une seule, et rien ne dit d'avance laquelle).
- Retenu si S2 passe : une cotation datée d'un dimanche et horodatée avant la
  réouverture suit la règle du samedi (écartée, nommée, cours = T', sans
  variation) ; après la réouverture, rien ne change.

Sortie 3, rien d'écrit, si une paire ne se lit pas au premier passage ET à la
reprise.

AMENDEMENT, écrit APRÈS la première lecture (et non avant, c'est dit) : S2
échoue sur 40 week-ends sur 40, parce que Yahoo ne pose AUCUNE barre d'une
heure entre la réouverture et le lundi 00:00 UTC (dimanche 19:00 à New York) :
la première barre de la semaine est celle de 00:00 UTC. S2 ne dit donc rien de
l'heure de réouverture ; il dit que la source ne la montre pas. Critère de
l'amendement, fixé avant son calcul :

- S2' : barres d'une heure datées d'un samedi ou d'un dimanche à Londres
  (fuseau de la place servi par Yahoo pour les dix paires). Zéro sur chaque
  week-end et chaque paire : une cotation datée du dimanche matin n'appartient
  à aucune séance que la source publie.
- Retenu si S2' passe : la règle de la ligne (cotation de dimanche avant 17:00
  à New York écartée). La fenêtre 22:00-00:00 UTC du dimanche n'est pas
  mesurable par les barres et reste à relever un dimanche soir ; elle n'est pas
  touchée.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

OUT = "docs/phase0/devises-dimanche.json"
NEW_YORK = ZoneInfo("America/New_York")
LONDON = ZoneInfo("Europe/London")


def pairs() -> dict[str, str]:
    from app.services.yfinance_service import YFinanceService as S

    return dict(S.YAHOO_FOREX)


def read_pair(session, symbol: str) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    hourly = ticker.history(period="1mo", interval="1h")
    if hourly is None or hourly.empty:
        raise RuntimeError("barres d'une heure vides")
    meta = ticker.history_metadata or {}
    return {
        "metadata": {
            k: meta.get(k)
            for k in ("regularMarketPrice", "regularMarketTime", "previousClose", "exchangeTimezoneName")
        },
        "hourly": [
            [ts.isoformat(), float(c)]
            for ts, c in zip(hourly.index, hourly["Close"])
            if c == c
        ],
    }


def fetch() -> int:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")
    out: dict = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pairs": {},
    }
    failed: list[str] = []
    for label, symbol in pairs().items():
        record = None
        for attempt in range(2):
            try:
                record = read_pair(session, symbol)
                break
            except Exception as e:  # noqa: BLE001 — nommée, puis sortie 3
                sys.stdout.write(f"{symbol} essai {attempt + 1} : {type(e).__name__}\n")
                time.sleep(5)
        if record is None:
            failed.append(symbol)
            continue
        out["pairs"][symbol] = {"label": label, **record}
    if failed:
        sys.stdout.write(f"illisibles : {failed} -- rien d'ecrit\n")
        return 3
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    sys.stdout.write(f"{len(out['pairs'])} paires figees dans {OUT}\n")
    return 0


def _at(day: date, hour: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=NEW_YORK)


def weekends(bars: list[tuple[datetime, float]], measured: datetime) -> list[dict]:
    """S2 : par week-end complet du gel, la fenêtre fermée et la réouverture."""
    out = []
    first = bars[0][0].astimezone(NEW_YORK).date()
    friday = first + timedelta(days=(4 - first.weekday()) % 7)
    while True:
        close_at, reopen_at = _at(friday, 17), _at(friday + timedelta(days=2), 17)
        if reopen_at + timedelta(hours=1) > measured:
            break
        closed = [b for b in bars if close_at <= b[0] < reopen_at]
        after = [b for b in bars if b[0] >= reopen_at]
        first_after = after[0][0] if after else None
        saturday = friday + timedelta(days=1)
        weekend_local = [
            b for b in bars
            if b[0].astimezone(LONDON).date() in (saturday, saturday + timedelta(days=1))
        ]
        out.append(
            {
                "friday": friday.isoformat(),
                "weekend_local_bars": len(weekend_local),
                "closed_bars": [[b[0].isoformat(), b[1]] for b in closed],
                "first_bar_after_reopen": first_after and first_after.isoformat(),
                "reopen_within_1h": bool(first_after and first_after < reopen_at + timedelta(hours=1)),
            }
        )
        friday += timedelta(days=7)
    return out


def last_before_close(bars: list[tuple[datetime, float]], friday: date) -> tuple[datetime, float] | None:
    kept = [b for b in bars if b[0] < _at(friday, 17) and b[0].astimezone(NEW_YORK).date() == friday]
    return max(kept) if kept else None


def analyse(frozen: dict) -> dict:
    measured = datetime.fromisoformat(frozen["measured_at"].replace("Z", "+00:00"))
    rows = []
    for symbol, rec in frozen["pairs"].items():
        meta = rec["metadata"]
        tz = ZoneInfo(meta["exchangeTimezoneName"])
        bars = [(datetime.fromisoformat(t), c) for t, c in rec["hourly"]]
        moment = datetime.fromtimestamp(meta["regularMarketTime"], timezone.utc)
        local_day = moment.astimezone(tz).date()
        row = {
            "symbol": symbol,
            "timezone": meta["exchangeTimezoneName"],
            "quote_local_day": local_day.isoformat(),
            "quote_weekday": local_day.weekday(),
            "quote_new_york": moment.astimezone(NEW_YORK).strftime("%Y-%m-%d %a %H:%M"),
            "price": meta["regularMarketPrice"],
            "previous_close": meta["previousClose"],
            "weekends": weekends(bars, measured),
        }
        if local_day.weekday() == 6:
            row["before_reopen"] = moment < _at(local_day, 17)
            friday = local_day - timedelta(days=2)
            t = last_before_close(bars, friday)
            row["t_prime"] = t and [t[0].isoformat(), t[1]]
            row["gap_to_t_prime_pct"] = (
                (meta["regularMarketPrice"] - t[1]) / t[1] * 100.0 if t else None
            )
        rows.append(row)
    full = [w for r in rows for w in r["weekends"]]
    return {
        "measured_at": frozen["measured_at"],
        "n": len(rows),
        "sunday_quotes": [r["symbol"] for r in rows if r["quote_weekday"] == 6],
        "weekends_checked": len(full),
        "reopen_within_1h": sum(1 for w in full if w["reopen_within_1h"]),
        "max_closed_bars": max((len(w["closed_bars"]) for w in full), default=None),
        "s2_pass": bool(full)
        and all(w["reopen_within_1h"] and len(w["closed_bars"]) < 3 for w in full),
        "weekend_local_bars": sum(w["weekend_local_bars"] for w in full),
        "s2_prime_pass": bool(full) and all(w["weekend_local_bars"] == 0 for w in full),
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        code = fetch()
        if code:
            return code
    with open(OUT, encoding="utf-8") as fh:
        frozen = json.load(fh)
    result = analyse(frozen)
    for r in result["rows"]:
        sys.stdout.write(
            f"{r['symbol']:<9} tz={r['timezone']} cote={r['quote_local_day']} j={r['quote_weekday']} "
            f"NY={r['quote_new_york']} prix={r['price']} veille={r['previous_close']}"
        )
        if r["quote_weekday"] == 6:
            gap = r["gap_to_t_prime_pct"]
            sys.stdout.write(
                f" avant_reouverture={r['before_reopen']} T'={r['t_prime']} "
                f"ecart={'-' if gap is None else f'{gap:+.3f}'}"
            )
        sys.stdout.write("\n")
        for w in r["weekends"]:
            sys.stdout.write(
                f"   we {w['friday']} barres_fermees={len(w['closed_bars'])} "
                f"{[b[0][5:16] for b in w['closed_bars']][:4]} "
                f"reouverture={w['first_bar_after_reopen']} <1h={w['reopen_within_1h']}\n"
            )
    summary = {k: v for k, v in result.items() if k != "rows"}
    sys.stdout.write(json.dumps(summary) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
