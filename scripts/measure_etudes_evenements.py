"""Phase 0 — R82-0 : quelle méthode d'étude d'événements tient sur nos titres.

Protocole : `docs/phase0/etudes-evenements.md`, écrit avant toute lecture (C1 à C7).

    python -m scripts.measure_etudes_evenements --fetch   # relit les sources
    python -m scripts.measure_etudes_evenements           # rejoue le gel

Le gel porte les clôtures, les détachements et les instants des événements ;
tout le calcul se rejoue dessus, sans réseau.

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import csv
import io
import json
import math
import os
import sys
import time
from bisect import bisect_left
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "etudes-evenements-gel.json"
PANEL = {
    **{s: "^GSPC" for s in (
        "EOG", "TMDX", "TTAN", "ADBE", "BSX", "PODD", "NAVN", "RS", "MPWR", "KEX", "ARDX")},
    "AIXA.DE": "^GDAXI",
}
ZONES = {"^GSPC": "America/New_York", "^GDAXI": "Europe/Berlin"}
CLOSE_HOUR = {"^GSPC": (16, 0), "^GDAXI": (17, 30)}
START = "2014-01-01"
WINDOWS = (120, 250, 378)
GAP = 11          # l'estimation finit à la séance -11
COUNTS = (4, 8, 12, 20, 40)
DRAWS = 2_000
SEED = 82
MONTHS_ESTIMATION = 60


# --- Calcul ------------------------------------------------------------------


def day_zero(sessions: list[str], instant: str, zone: str, close: tuple[int, int]) -> int | None:
    """Rang de la première séance dont la clôture suit `instant`."""
    if len(instant) > 10:
        local = datetime.fromisoformat(instant.replace("Z", "+00:00")).astimezone(ZoneInfo(zone))
        day = local.date()
        if (local.hour, local.minute) >= close:
            day += timedelta(days=1)
    else:
        day = date.fromisoformat(instant)
    rank = bisect_left(sessions, day.isoformat())
    if rank >= len(sessions):
        return None
    # Au-delà de cinq jours sans séance, la série ne couvre pas la date.
    if (date.fromisoformat(sessions[rank]) - day).days > 5:
        return None
    return rank


def abnormal(
    y: np.ndarray, x: np.ndarray, rank: int, length: int,
    before: int = 1, after: int = 1, model: str = "market",
    skip: set[int] | None = None,
) -> tuple[np.ndarray, float] | None:
    """Rendements anormaux de -before à +after, et écart-type résiduel."""
    stop = rank - GAP + 1
    start = stop - length
    if start < 0 or rank + after >= len(y):
        return None
    index = np.arange(start, stop)
    if skip:
        index = np.array([i for i in index if i not in skip])
    ye, xe = y[index], x[index]
    if model == "market":
        centred = xe - xe.mean()
        beta = float(centred @ ye / (centred @ centred))
        alpha, parameters = float(ye.mean() - beta * xe.mean()), 2
    elif model == "mean":
        alpha, beta, parameters = float(ye.mean()), 0.0, 1
    else:  # indice retranché tel quel
        alpha, beta, parameters = 0.0, 1.0, 0
    residual = ye - alpha - beta * xe
    sigma = math.sqrt(float(residual @ residual) / (len(index) - parameters))
    window = slice(rank - before, rank + after + 1)
    return y[window] - alpha - beta * x[window], sigma


def series(frozen: dict[str, Any], symbol: str) -> tuple[list[str], np.ndarray, np.ndarray]:
    """Séances communes, rendement total du titre, rendement de l'indice."""
    title, index = frozen["titles"][symbol], frozen["indices"][PANEL[symbol]]
    common = sorted(set(title["closes"]) & set(index))
    dividends = title["dividends"]
    y, x = [], []
    for a, b in zip(common, common[1:]):
        # Un détachement tombé entre deux séances communes revient à la seconde.
        paid = sum(v for d, v in dividends.items() if a < d <= b)
        y.append((title["closes"][b] + paid) / title["closes"][a] - 1)
        x.append(index[b] / index[a] - 1)
    return common[1:], np.array(y), np.array(x)


def event_ranks(frozen: dict[str, Any], symbol: str, sessions: list[str]) -> dict[str, list[int]]:
    title, index = frozen["titles"][symbol], PANEL[symbol]
    instants = {
        "resultats": title["earnings"],
        "detachements": list(title["dividends"]),
        "fed": [f"{d}T14:00:00-05:00" for d in frozen["fomc"]],
        "depots_sec": [f[0] for f in title["filings"]],
    }
    return {
        kind: sorted({
            r for i in values
            if i[:10] >= sessions[0]
            and (r := day_zero(sessions, i, ZONES[index], CLOSE_HOUR[index])) is not None
        })
        for kind, values in instants.items()
    }


def near(rank: int, others: list[int], distance: int) -> bool:
    return any(abs(rank - o) <= distance for o in others)


def false_alarm(cars: np.ndarray, count: int, rng: np.random.Generator) -> float:
    draws = rng.choice(cars - cars.mean(), size=(DRAWS, count))
    t = draws.mean(axis=1) / (draws.std(axis=1, ddof=1) / math.sqrt(count))
    return float((np.abs(t) > stats.t.ppf(0.975, count - 1)).mean())


def report(frozen: dict[str, Any]) -> list[str]:
    lines = [f"lu le {frozen['read_at']}"]
    rng = np.random.default_rng(SEED)
    spread: dict[Any, list[float]] = {}
    contamination, zero_ok, alarms = [], [], {n: [] for n in COUNTS}
    on_earnings: dict[int, list[float]] = {n: [] for n in COUNTS}
    counts: dict[str, dict[str, int]] = {}
    wins = eligible = 0
    confounded = {"depots_sec": [0, 0], "detachements": [0, 0]}

    for symbol in PANEL:
        sessions, y, x = series(frozen, symbol)
        ranks = event_ranks(frozen, symbol, sessions)
        earnings = ranks["resultats"]
        skip = {r + k for r in earnings for k in (-1, 0, 1)}
        base = max(WINDOWS) + GAP
        ordinary = [r for r in range(base, len(y) - 1) if not near(r, earnings, 5)]
        counts[symbol] = {
            k: sum(1 for r in v if abnormal(y, x, r, 120) is not None) for k, v in ranks.items()
        }
        lines.append(f"{symbol}: {len(sessions)} seances de {sessions[0]} a {sessions[-1]} ; "
                     f"evenements {counts[symbol]}")
        if len(ordinary) >= 250:
            # C1, C2 : mêmes dates pour toutes les variantes.
            deviations = {}
            for key in [("market", w) for w in WINDOWS] + [("mean", 250), ("adjusted", 250)]:
                cars = np.array([
                    abnormal(y, x, r, key[1], model=key[0])[0].sum() for r in ordinary])
                deviations[key] = float(cars.std(ddof=1))
                spread.setdefault(key, []).append(deviations[key])
                if key == ("market", 250):
                    for n in COUNTS:
                        alarms[n].append(false_alarm(cars, n, rng))
            eligible += 1
            wins += min(("market", "mean", "adjusted"), key=lambda m: deviations[(m, 250)]) == "market"
            lines.append("  ecart-type du cumul (-1,+1), % : " + ", ".join(
                f"{k[0]}/{k[1]} {v * 100:.2f}" for k, v in deviations.items()))
        # C3, C4
        usable = [r for r in earnings if abnormal(y, x, r, 250) is not None]
        if len(usable) >= 8:
            ratios = [abnormal(y, x, r, 250, skip=skip)[1] / abnormal(y, x, r, 250)[1] for r in usable]
            contamination.append(float(np.median(ratios)))
            size = np.mean([np.abs(abnormal(y, x, r, 250)[0]) for r in usable], axis=0) * 100
            zero_ok.append(int(np.argmax(size)) == 1)
            # Hors protocole : C5 rejoué sur les résultats eux-mêmes, plus dispersés.
            cars = np.array([abnormal(y, x, r, 120, skip=skip)[0].sum() for r in usable])
            own = np.random.default_rng(SEED)
            for n in COUNTS:
                on_earnings[n].append(false_alarm(cars, n, own))
            lines.append(f"  resultats, cumul (-1,+1) moyen {cars.mean() * 100:+.2f} % "
                         f"+- {cars.std(ddof=1) / math.sqrt(len(cars)) * 100:.2f}")
            lines.append(f"  resultats n={len(usable)} : |AR| moyen -1/0/+1 = "
                         + "/".join(f"{v:.2f}" for v in size)
                         + f" % ; sigma sans resultats / avec = {contamination[-1]:.3f}")
        # C7
        for kind in confounded:
            confounded[kind][0] += sum(near(r, earnings, 1) for r in ranks[kind])
            confounded[kind][1] += len(ranks[kind])
        # Ampleur au jour 0 des autres types, en écarts-types résiduels.
        for kind, values in ranks.items():
            z = [(a[0][1] / a[1]) ** 2 for r in values if (a := abnormal(y, x, r, 250, skip=skip))]
            if len(z) >= 8:
                lines.append(f"  {kind} : variance au jour 0 = {np.mean(z):.2f} x l'ordinaire "
                             f"(mediane {np.median(z):.2f}, n={len(z)})")
        # Artefact du dividende : ce que le prix seul perdrait au jour 0.
        paid = [v / frozen["titles"][symbol]["closes"][sessions[r - 1]]
                for d, v in frozen["titles"][symbol]["dividends"].items()
                if d in sessions and (r := sessions.index(d)) > 0]
        if paid:
            lines.append(f"  coupon median / cours : {np.median(paid) * 100:.2f} %")

    medians = {k: float(np.median(v)) for k, v in spread.items()}
    best = min(medians[("market", w)] for w in WINDOWS)
    kept = next(w for w in WINDOWS if medians[("market", w)] <= best * 1.02)
    lines.append("C1: " + ", ".join(
        f"{w} -> {medians[('market', w)] * 100:.3f} %" for w in WINDOWS) + f" ; retenue {kept}")
    lines.append(f"C2: modele de marche le meilleur sur {wins} titres sur {eligible} ; medianes "
                 + ", ".join(f"{m} {medians[(m, 250)] * 100:.3f} %" for m in ("market", "mean", "adjusted")))
    lines.append(f"C3: sigma sans / avec resultats, mediane {np.median(contamination):.3f} (exclure si < 0,95)")
    lines.append(f"C4: jour 0 le plus fort sur {sum(zero_ok)} titres sur {len(zero_ok)}")
    for n in COUNTS:
        lines.append(f"C5: n={n} fausse alerte panel {np.mean(alarms[n]):.1%}, pire {max(alarms[n]):.1%}"
                     f" ; sur les resultats {np.mean(on_earnings[n]):.1%}, pire {max(on_earnings[n]):.1%}")
    for kind in ("resultats", "detachements", "fed", "depots_sec"):
        values = [c[kind] for c in counts.values() if c[kind]]
        lines.append(f"C6: {kind} : {len(values)} titres, effectifs {sorted(values)}")
    lines += recessions(frozen)
    for kind, (hit, total) in confounded.items():
        lines.append(f"C7: {kind} confondus avec un resultat : {hit}/{total} ({hit / max(total, 1):.1%})")
    return lines


def recessions(frozen: dict[str, Any]) -> list[str]:
    """C6 en mensuel : entrées en récession que chaque titre peut porter."""
    flags = frozen["usrec"]
    starts = [b[0] for a, b in zip(flags, flags[1:]) if a[1] == 0 and b[1] == 1]
    out = []
    for symbol, title in frozen["titles"].items():
        months = title["months"]
        usable = [s for s in starts if s[:7] in months and months.index(s[:7]) > MONTHS_ESTIMATION]
        out.append(f"{symbol} {len(usable)}")
    return [f"C6: recessions NBER en serie : {len(starts)} entrees, derniere {starts[-1][:7]}, "
            f"dont {sum(s >= '1931-07' for s in starts)} depuis 1931-07 ; "
            f"utilisables par titre : " + ", ".join(out)]


# --- Lecture des sources --------------------------------------------------------


def fetch() -> dict[str, Any]:
    import yfinance as yf
    from curl_cffi import requests

    from app.services.filing_alerts import ITEM_TO_TYPE
    from app.services.fomc import CALENDAR_URL, parse_calendar
    from app.services.watchlist_filings import rows_from_index

    def history(symbol: str) -> Any:
        frame = yf.Ticker(symbol).history(period="max", interval="1d", auto_adjust=False)
        if frame.empty:
            raise ValueError(f"{symbol} : réponse vide")
        return frame

    def sec(url: str) -> Any:
        for attempt in range(3):
            response = requests.get(
                url, headers={"User-Agent": os.environ["SEC_EDGAR_USER_AGENT"]}, timeout=60)
            time.sleep(0.5)
            if response.status_code == 200:
                return response.json()
        raise ValueError(f"SEC HTTP {response.status_code}")

    def closes(frame: Any) -> dict[str, float]:
        return {i.date().isoformat(): round(float(c), 4) for i, c in frame["Close"].items()
                if c == c and i.date().isoformat() >= START}

    today = datetime.now(timezone.utc).date()
    ciks = {row["ticker"]: row["cik_str"]
            for row in sec("https://www.sec.gov/files/company_tickers.json").values()}
    since = datetime(2014, 1, 1, tzinfo=timezone.utc)
    titles: dict[str, Any] = {}
    for symbol, index in PANEL.items():
        frame = history(symbol)
        dates = yf.Ticker(symbol).get_earnings_dates(limit=40)
        filings = []
        if index == "^GSPC":
            rows = rows_from_index(
                symbol, sec(f"https://data.sec.gov/submissions/CIK{ciks[symbol]:010d}.json"), since)
            filings = [[r["accepted_at"], [i for i in r["items"] if i in ITEM_TO_TYPE]]
                       for r in rows if r["form"] == "8-K" and r["accepted_at"]
                       and any(i in ITEM_TO_TYPE for i in r["items"] or [])]
        titles[symbol] = {
            "closes": closes(frame),
            "dividends": {i.date().isoformat(): round(float(v), 6)
                          for i, v in frame["Dividends"].items()
                          if v > 0 and i.date().isoformat() >= START},
            "earnings": sorted(i.isoformat() for i, row in dates.iterrows()
                               if row["Reported EPS"] == row["Reported EPS"]),
            "filings": filings,
            "months": sorted({i.date().isoformat()[:7] for i in frame.index}),
        }
        time.sleep(1.0)
    page = requests.get(CALENDAR_URL, impersonate="chrome124", timeout=60)
    usrec = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=USREC",
                         impersonate="chrome124", timeout=60)
    if page.status_code != 200 or usrec.status_code != 200:
        raise ValueError(f"Fed {page.status_code}, FRED {usrec.status_code}")
    meetings = parse_calendar(page.text)
    return {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "indices": {s: closes(history(s)) for s in ZONES},
        "titles": titles,
        "fomc": sorted(m["meeting_date"] for m in meetings
                       if m["meeting_date"] and m["statement_path"] and m["scheduled"]
                       and m["meeting_date"] <= today.isoformat()),
        "usrec": [[r[0], int(r[1])] for r in list(csv.reader(io.StringIO(usrec.text)))[1:]],
    }


def main() -> int:
    if "--fetch" in sys.argv:
        try:
            frozen = fetch()
        except Exception as error:  # source muette : rien n'est écrit
            sys.stderr.write(f"source muette ({type(error).__name__}: {error})\n".encode(
                "ascii", "replace").decode())
            return 3
        FROZEN.write_text(json.dumps(frozen, separators=(",", ":")) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stderr.write("gel absent\n")
        return 3
    lines = report(json.loads(FROZEN.read_text(encoding="utf-8")))
    sys.stdout.write("\n".join(lines).encode("ascii", "replace").decode() + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
