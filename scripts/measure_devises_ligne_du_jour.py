"""D116 — en semaine, de 17:00 à New York à minuit à Londres, la ligne du jour.

    python -m scripts.measure_devises_ligne_du_jour --fetch   # lit Yahoo, fige le JSON
    python -m scripts.measure_devises_ligne_du_jour           # relit le gel, rend le verdict

`--fetch` ne lit Yahoo que du lundi au jeudi, entre 17:00 à New York et minuit
à Londres (22:00 à 00:00 UTC en hiver) : hors de cette fenêtre il sort en 3
sans rien écrire, la situation mesurée n'existant pas. Pour les dix paires de
`YAHOO_FOREX` : `history_metadata` (la cotation officielle de `markets_forex`,
`previousClose` compris) et les barres d'une heure sur un mois.

Critères fixés AVANT la lecture (D115-0 a fait passer B : la ligne du jour
s'écarte de la clôture de 17:00 de 0,023 à 0,062 % en médiane). J = date de
la cotation à Londres (place de Yahoo pour le change). C17(J) = ligne J de
`fx_daily_closes` (dernière barre d'une heure commencée avant 17:00 à New
York) ; C17(J-1) = la ligne de semaine précédente. S = 0,02 % (D105).

Vu AVANT d'écrire ces critères, et donc pas compté : au gel de D115 (vendredi
2026-12-04, 22:29 UTC), `previousClose` de `EURUSD` (1,0821) est la clôture
de 17:00 du jeudi (1,08213), pas celle du vendredi (1,08307) ; `EURGBP` de
même (0,8339, à 0,014 % du jeudi et 0,038 % du vendredi). Deux paires, un
vendredi : c'est l'indice qui a dicté la question R, pas sa réponse.

- E (le cas existe au moment de la lecture) : paires dont la cotation est
  datée d'un lundi à jeudi J à Londres et horodatée à partir de 17:00 à New
  York ce jour-là. E passe à 5 paires sur 10 ou plus ; sinon rien n'est
  tranché (fenêtre manquée, relire un autre soir).
- R (Yahoo a-t-il déjà « roulé » la veille ?) : par paire de E,
  d_J = |previousClose − C17(J)| / C17(J), d_J1 = de même contre C17(J-1).
  « Roulée » si d_J < S et d_J < d_J1.
- Option N (séance suivante, convention du change) retenue si R est roulée
  sur au moins 5 paires de E sur 10 : une cotation de semaine horodatée à
  partir de 17:00 à New York se date du jour de semaine suivant ; la ligne J
  reste la clôture de 17:00, le spot s'ajoute comme ligne suivante, la
  variation reste celle de la veille officielle.
- Option B (ligne bornée) retenue sinon : les lignes (performances, plus haut /
  bas d'un an, courbe) s'arrêtent à C17(J) ; cours, heure et variation restent
  le spot contre la veille officielle, comme aujourd'hui, et un champ nomme la
  date de la dernière ligne.
- M (informatif) : par paire de E, l'écart du spot à C17(J), et `perf_5d_pct`
  tel que servi aujourd'hui (règle du dépôt rejouée sur le gel) contre N et B.

Sortie 3, rien d'écrit, si une paire ne se lit pas au premier passage ET à la
reprise.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

OUT = "docs/phase0/devises-ligne-du-jour.json"
NEW_YORK = ZoneInfo("America/New_York")
LONDON = ZoneInfo("Europe/London")
S = 0.02


def pairs() -> dict[str, str]:
    from app.services.yfinance_service import YFinanceService as Y

    return dict(Y.YAHOO_FOREX)


def in_window(now: datetime) -> bool:
    """Du lundi au jeudi, entre 17:00 à New York et minuit à Londres."""
    ny = now.astimezone(NEW_YORK)
    return ny.weekday() <= 3 and ny.hour >= 17 and now.astimezone(LONDON).date() == ny.date()


def read_pair(session, symbol: str) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    hourly = ticker.history(period="1mo", interval="1h")
    if hourly is None or hourly.empty:
        raise RuntimeError("barres d'une heure vides")
    meta = ticker.history_metadata or {}
    if meta.get("regularMarketPrice") is None:
        raise RuntimeError("metadonnees sans regularMarketPrice")
    return {
        "metadata": {
            k: meta.get(k)
            for k in (
                "regularMarketPrice",
                "regularMarketTime",
                "previousClose",
                "exchangeTimezoneName",
                "instrumentType",
            )
        },
        "hourly": [
            [ts.isoformat(), float(c)] for ts, c in zip(hourly.index, hourly["Close"]) if c == c
        ],
    }


def fetch() -> int:
    now = datetime.now(timezone.utc)
    if not in_window(now):
        sys.stdout.write("hors fenetre (lundi-jeudi, 17:00 New York - minuit Londres) -- rien d'ecrit\n")
        return 3
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")
    out: dict = {"measured_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "pairs": {}}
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


def _gap(value: float, base: float) -> float:
    return (value - base) / base * 100.0


def _perf_5d(values: list[float]) -> float | None:
    from app.services.markets_enrichment import compute_perf_n_back

    return compute_perf_n_back(values, 5)


def analyse_pair(symbol: str, rec: dict) -> dict:
    from app.services.markets_enrichment import build_enriched_quote, fx_daily_closes

    meta = rec["metadata"]
    bars = [(datetime.fromisoformat(t), c) for t, c in rec["hourly"]]
    closes = fx_daily_closes(bars)
    moment = datetime.fromtimestamp(meta["regularMarketTime"], timezone.utc)
    day = moment.astimezone(ZoneInfo(meta["exchangeTimezoneName"])).date()
    close_at = datetime(day.year, day.month, day.day, 17, tzinfo=NEW_YORK)
    evening = day.weekday() <= 3 and moment >= close_at
    by_day = dict(closes)
    c17 = by_day.get(day.isoformat())
    earlier = [d for d, _ in closes if d < day.isoformat()]
    c17_prev = by_day[earlier[-1]] if earlier else None
    prev, spot = meta["previousClose"], meta["regularMarketPrice"]
    row: dict = {
        "symbol": symbol,
        "quote_utc": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "quote_new_york": moment.astimezone(NEW_YORK).strftime("%Y-%m-%d %a %H:%M"),
        "day": day.isoformat(),
        "evening": evening,
        "spot": spot,
        "previous_close": prev,
        "c17_day": c17,
        "c17_prev": c17_prev,
    }
    if not (evening and c17 and c17_prev and prev):
        row["rolled"] = None
        return row
    d_j = abs(_gap(prev, c17))
    d_j1 = abs(_gap(prev, c17_prev))
    served = build_enriched_quote(
        symbol,
        closes,
        None,
        {
            "price": spot,
            "previous_close": prev,
            "time": meta["regularMarketTime"],
            "timezone": meta["exchangeTimezoneName"],
            "instrument_type": meta.get("instrumentType"),
        },
        "last_hourly_bar_before_17h_new_york",
    )
    upto = [v for d, v in closes if d <= day.isoformat()]
    row.update(
        {
            "d_j_pct": round(d_j, 4),
            "d_j1_pct": round(d_j1, 4),
            "rolled": d_j < S and d_j < d_j1,
            "spot_gap_to_c17_pct": round(_gap(spot, c17), 4),
            "perf_5d_served": served and served["perf_5d_pct"],
            "perf_5d_option_n": _perf_5d([*upto, spot]),
            "perf_5d_option_b": _perf_5d(upto),
        }
    )
    return row


def analyse(frozen: dict) -> dict:
    rows = [analyse_pair(s, rec) for s, rec in frozen["pairs"].items()]
    e = [r for r in rows if r["evening"]]
    rolled = [r["symbol"] for r in e if r["rolled"]]
    e_pass = len(e) >= 5
    return {
        "measured_at": frozen["measured_at"],
        "n": len(rows),
        "e_evening": [r["symbol"] for r in e],
        "e_pass": e_pass,
        "r_rolled": rolled,
        "option": ("N" if len(rolled) >= 5 else "B") if e_pass else None,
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
        sys.stdout.write(json.dumps(r) + "\n")
    summary = {k: v for k, v in result.items() if k != "rows"}
    sys.stdout.write(json.dumps(summary) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
