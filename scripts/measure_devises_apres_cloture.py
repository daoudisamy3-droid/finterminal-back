"""D115 — une cotation de change du vendredi soir, après la clôture hebdomadaire.

    python -m scripts.measure_devises_apres_cloture --fetch   # lit Yahoo, fige le JSON
    python -m scripts.measure_devises_apres_cloture           # relit le gel, rend le verdict

Pour les dix paires de `YAHOO_FOREX` : `history_metadata` (cotation officielle,
celle de `markets_forex`) et les barres d'une heure sur un mois ; pour
`EURUSD=X`, en plus, `.info` (`regularMarketPrice`, `regularMarketTime`),
la cotation que lit `portfolio_fx_eurusd` (`FXService.get_eurusd_snapshot`).

Critères fixés AVANT la lecture. « Clôture hebdomadaire » = vendredi 17:00 à
New York (D103). T' = dernière barre d'une heure commencée le vendredi avant
17:00 à New York (`last_bar_before_weekly_close`). Seuil S = 0,02 %, celui de
D105 pour une barre dont la clôture « ressemble à l'ouverture ».

- A1 : sur chaque vendredi complet du mois et chaque paire, les barres d'une
  heure commencées à partir de 17:00 à New York ce vendredi-là (marché fermé
  pour le week-end), et l'écart de leur clôture à T'. Passe si au moins une
  paire-semaine porte une telle barre à |écart| >= S : un point publié après
  la clôture peut déplacer le cours servi de plus que le seuil.
- A2 : cotations officielles du gel datées d'un vendredi (date de la place) et
  horodatées à partir de 17:00 à New York, et leur écart à T'. Passe si au
  moins une : le cas se voit au moment de la mesure, pas seulement au MCP.
  L'écart est informatif (D112, S3 : la règle ne dépend pas de sa taille).
- Retenu si A1 et A2 passent : une cotation datée d'un vendredi et horodatée
  à partir de 17:00 à New York suit la règle du samedi (écartée, nommée, cours
  = T', sans variation). Avant 17:00, rien ne change.
- B (semaine) : pour chaque lundi à jeudi complet du mois et chaque paire,
  l'écart entre la clôture de 17:00 (dernière barre commencée avant 17:00 à
  New York, la ligne de `fx_daily_closes`) et la dernière barre commencée le
  même jour à Londres (23:00, l'instant le plus tardif où la cotation
  officielle remplace encore la ligne du jour). B passe si la médiane de
  |écart| >= S sur au moins 5 paires sur 10. B passe : la ligne du jour en
  semaine se traite dans une ligne de la file à part (le marché y est ouvert,
  le cours servi reste le spot) ; B échoue : rien à changer en semaine.
- P (portefeuille) : écart de la cotation `.info` de `EURUSD=X` à T' quand
  elle est horodatée entre le vendredi 17:00 et le dimanche 17:00 à New York.
  P passe si |écart| >= S : le portefeuille suit alors la même règle ; sinon
  il n'est pas touché, et c'est écrit.

Sortie 3, rien d'écrit, si une paire ne se lit pas au premier passage ET à la
reprise.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

OUT = "docs/phase0/devises-apres-cloture.json"
NEW_YORK = ZoneInfo("America/New_York")
LONDON = ZoneInfo("Europe/London")
S = 0.02


def pairs() -> dict[str, str]:
    from app.services.yfinance_service import YFinanceService as Y

    return dict(Y.YAHOO_FOREX)


def read_pair(session, symbol: str, with_info: bool) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    hourly = ticker.history(period="1mo", interval="1h")
    if hourly is None or hourly.empty:
        raise RuntimeError("barres d'une heure vides")
    meta = ticker.history_metadata or {}
    record = {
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
    if with_info:
        info = ticker.info or {}
        if not info.get("regularMarketPrice"):
            raise RuntimeError(".info sans regularMarketPrice")
        record["info"] = {k: info.get(k) for k in ("regularMarketPrice", "regularMarketTime")}
    return record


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
                record = read_pair(session, symbol, with_info=symbol == "EURUSD=X")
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


def _gap(value: float, base: float) -> float:
    return (value - base) / base * 100.0


def t_prime(bars: list[tuple[datetime, float]], friday: date) -> tuple[datetime, float] | None:
    kept = [b for b in bars if b[0] < _at(friday, 17) and b[0].astimezone(NEW_YORK).date() == friday]
    return max(kept) if kept else None


def fridays(bars: list[tuple[datetime, float]], measured: datetime) -> list[dict]:
    """A1 : par vendredi complet, les barres publiées après la clôture hebdomadaire."""
    out = []
    first = bars[0][0].astimezone(NEW_YORK).date()
    friday = first + timedelta(days=(4 - first.weekday()) % 7)
    while _at(friday + timedelta(days=2), 17) <= measured:
        t = t_prime(bars, friday)
        after = [b for b in bars if _at(friday, 17) <= b[0] < _at(friday + timedelta(days=2), 17)]
        out.append(
            {
                "friday": friday.isoformat(),
                "t_prime": t and [t[0].isoformat(), t[1]],
                "after_close": [
                    [b[0].isoformat(), b[1], t and round(_gap(b[1], t[1]), 4)] for b in after
                ],
            }
        )
        friday += timedelta(days=7)
    return out


def weekdays(bars: list[tuple[datetime, float]], measured: datetime) -> list[dict]:
    """B : du lundi au jeudi, la clôture de 17:00 contre la dernière barre du jour à Londres."""
    by_day: dict[date, list[tuple[datetime, float]]] = {}
    for b in bars:
        by_day.setdefault(b[0].astimezone(LONDON).date(), []).append(b)
    out = []
    for day in sorted(by_day):
        if day.weekday() > 3 or datetime(day.year, day.month, day.day, tzinfo=LONDON) + timedelta(days=1) > measured:
            continue
        day_bars = by_day[day]
        before = [b for b in day_bars if b[0] < _at(day, 17)]
        if not before or max(day_bars)[0] < _at(day, 17):
            continue
        close17, last = max(before), max(day_bars)
        out.append(
            {
                "day": day.isoformat(),
                "close_17h": [close17[0].isoformat(), close17[1]],
                "last_bar": [last[0].isoformat(), last[1]],
                "gap_pct": round(_gap(last[1], close17[1]), 4),
            }
        )
    return out


def _quote(moment_epoch: int, price: float, tz: ZoneInfo, bars) -> dict:
    moment = datetime.fromtimestamp(moment_epoch, timezone.utc)
    local_day = moment.astimezone(tz).date()
    ny = moment.astimezone(NEW_YORK)
    friday = ny.date() - timedelta(days=(ny.weekday() - 4) % 7)
    closed = _at(friday, 17) <= moment < _at(friday + timedelta(days=2), 17)
    t = t_prime(bars, friday) if closed else None
    return {
        "utc": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "new_york": ny.strftime("%Y-%m-%d %a %H:%M"),
        "local_day": local_day.isoformat(),
        "local_weekday": local_day.weekday(),
        "price": price,
        "in_weekend_window": closed,
        "friday_after_close": closed and local_day.weekday() == 4,
        "t_prime": t and [t[0].isoformat(), t[1]],
        "gap_to_t_prime_pct": round(_gap(price, t[1]), 4) if t else None,
    }


def analyse(frozen: dict) -> dict:
    measured = datetime.fromisoformat(frozen["measured_at"].replace("Z", "+00:00"))
    rows = []
    for symbol, rec in frozen["pairs"].items():
        meta = rec["metadata"]
        tz = ZoneInfo(meta["exchangeTimezoneName"])
        bars = [(datetime.fromisoformat(t), c) for t, c in rec["hourly"]]
        row = {
            "symbol": symbol,
            "quote": _quote(meta["regularMarketTime"], meta["regularMarketPrice"], tz, bars),
            "previous_close": meta["previousClose"],
            "fridays": fridays(bars, measured),
            "weekdays": weekdays(bars, measured),
        }
        if "info" in rec:
            row["info"] = _quote(rec["info"]["regularMarketTime"], rec["info"]["regularMarketPrice"], tz, bars)
        wk = [abs(d["gap_pct"]) for d in row["weekdays"]]
        row["weekday_median_abs_gap"] = round(statistics.median(wk), 4) if wk else None
        rows.append(row)
    after = [a for r in rows for f in r["fridays"] for a in f["after_close"] if a[2] is not None]
    pair_weeks = [f for r in rows for f in r["fridays"]]
    a2 = [r["symbol"] for r in rows if r["quote"]["friday_after_close"]]
    b_pairs = [r["symbol"] for r in rows if (r["weekday_median_abs_gap"] or 0) >= S]
    info = next((r["info"] for r in rows if "info" in r), None)
    p_gap = info and info["gap_to_t_prime_pct"]
    return {
        "measured_at": frozen["measured_at"],
        "n": len(rows),
        "pair_weeks": len(pair_weeks),
        "pair_weeks_with_after_close_bars": sum(1 for f in pair_weeks if f["after_close"]),
        "after_close_bars": len(after),
        "after_close_bars_ge_S": sum(1 for a in after if abs(a[2]) >= S),
        "after_close_max_abs_gap": max((abs(a[2]) for a in after), default=None),
        "a1_pass": any(abs(a[2]) >= S for a in after),
        "a2_friday_after_close": a2,
        "a2_pass": bool(a2),
        "b_pairs_median_ge_S": b_pairs,
        "b_pass": len(b_pairs) >= 5,
        "p_info": info,
        "p_pass": p_gap is not None and abs(p_gap) >= S,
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
        q = r["quote"]
        sys.stdout.write(
            f"{r['symbol']:<9} cote={q['local_day']} NY={q['new_york']} prix={q['price']} "
            f"fenetre_fermee={q['in_weekend_window']} vendredi_apres={q['friday_after_close']} "
            f"T'={q['t_prime']} ecart={q['gap_to_t_prime_pct']} semaine_mediane={r['weekday_median_abs_gap']}\n"
        )
        for f in r["fridays"]:
            sys.stdout.write(
                f"   ven {f['friday']} T'={f['t_prime'] and f['t_prime'][1]} "
                f"apres={[(a[0][11:16], a[2]) for a in f['after_close']]}\n"
            )
        if "info" in r:
            sys.stdout.write(f"   info {r['info']}\n")
    summary = {k: v for k, v in result.items() if k != "rows"}
    sys.stdout.write(json.dumps(summary) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
