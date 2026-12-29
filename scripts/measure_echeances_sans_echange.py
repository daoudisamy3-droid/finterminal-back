"""Phase 0 — R89-3c : fins d'échéance et séances sans échange.

Protocole : `docs/phase0/echeances-seances-sans-echange.md`, écrit et poussé
avant toute lecture des cours (E1 à E4, S1, S2, commit `4cc8ccde`).

    python -m scripts.measure_echeances_sans_echange --fetch   # relit Yahoo et FRED
    python -m scripts.measure_echeances_sans_echange           # rejoue le gel

Le calendrier vient des règlements CME déposés dans
`docs/sources/cme-fin-de-cotation-2026-12-29.md`. Un jour ouvré est une séance
que Yahoo sert pour le symbole lui-même (aucun calendrier de jours fériés de la
bourse n'est déposé).

Le gel `docs/phase0/echeances-sans-echange-gel.json` porte les résultats et les
barres qui les fondent (les séries quotidiennes entières sont trop lourdes).
E4 applique le moteur commun TEL QUEL (`app.services.market_detail.compute`).

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import csv
import io
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from scripts.measure_detail_matiere import jumps

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "echeances-sans-echange-gel.json"
#: Les cinq refusés par R89-3, et la règle de fin de cotation de leur chapitre.
RULES = {"CL=F": "wti", "NG=F": "gas", "PL=F": "metal", "GC=F": "metal", "SI=F": "metal"}
#: Les allers-retours de R89-3 (gel `detail-matiere-gel.json`).
ROUND_TRIPS = {
    "CL=F": ["2008-09-22"],
    "NG=F": ["2018-11-14", "2022-01-27", "2022-02-02"],
    "PL=F": ["2000-04-25"],
}
#: Prix comptant publié par l'EIA, lu via FRED (E3, descriptif).
SPOT = {"CL=F": "DCOILWTICO", "NG=F": "DHHNGSP"}
#: Fonds cotés adossés au métal physique (S2).
ETF = {"GC=F": "GLD", "SI=F": "SLV", "PL=F": "PPLT"}
WEIGHT_FACTOR = 3.0
REPEAT_SHARE = 0.10
CORR_FLOOR = 0.8
CORR_GAP = 0.1
NOTE = "mesure Phase 0 R89-3c, aucune conclusion servie"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"


def by_month(sessions: list[date]) -> dict[tuple[int, int], list[date]]:
    out: dict[tuple[int, int], list[date]] = {}
    for d in sessions:
        out.setdefault((d.year, d.month), []).append(d)
    return out


def last_trading_day(rule: str, month: list[date]) -> date | None:
    """La fin de cotation du contrat qui EXPIRE dans ce mois, séances du mois données.

    WTI (200102.F) : 3e jour ouvré avant le 25 ; si le 25 n'est pas ouvré, 3e
    jour ouvré avant le dernier jour ouvré qui le précède. Gaz (220102.F) : 3e
    jour ouvré avant le 1er du mois suivant. Métaux (105102.E, 113102.E,
    112102.E) : 3e dernier jour ouvré du mois.
    """
    if rule == "wti":
        y, m = month[0].year, month[0].month
        prior = [d for d in month if d < date(y, m, 25)]
        if date(y, m, 25) in month:
            return prior[-3] if len(prior) >= 3 else None
        return prior[-4] if len(prior) >= 4 else None
    return month[-3] if len(month) >= 3 else None


def calendar(rule: str, sessions: list[date]) -> list[date]:
    """Toutes les fins de cotation calculables, une par mois servi en entier."""
    months = by_month(sessions)
    keys = sorted(months)[1:-1]  # premier et dernier mois peut-être partiels
    out = [last_trading_day(rule, months[k]) for k in keys]
    return [d for d in out if d is not None]


def distance(sessions: list[date], day: date, ltds: list[date]) -> dict[str, Any]:
    idx = {d: i for i, d in enumerate(sessions)}
    best = min(ltds, key=lambda t: abs(idx[t] - idx[day]))
    return {"nearest_last_trading_day": best.isoformat(), "sessions_from_it": idx[day] - idx[best]}


def fred(series_id: str) -> dict[date, float]:
    from curl_cffi import requests

    r = requests.get(FRED_CSV.format(series_id), impersonate="chrome124", timeout=60)
    if r.status_code != 200:
        raise ValueError(f"FRED {series_id} : HTTP {r.status_code}")
    out = {}
    for row in csv.reader(io.StringIO(r.text)):
        if len(row) == 2 and row[0][:2] in ("19", "20") and row[1] not in ("", "."):
            out[date.fromisoformat(row[0])] = float(row[1])
    if not out:
        raise ValueError(f"FRED {series_id} : aucune valeur")
    return out


def bar(daily: Any, d: date) -> dict[str, Any]:
    r = daily.loc[daily.index.date == d].iloc[0]
    return {
        "date": d.isoformat(), "open": round(float(r["Open"]), 4), "high": round(float(r["High"]), 4),
        "low": round(float(r["Low"]), 4), "close": round(float(r["Close"]), 4), "volume": int(r["Volume"]),
    }


def engine_view(symbol: str, rows: list[tuple[date, float]]) -> dict[str, Any]:
    from app.services import market_detail

    data = market_detail.compute(symbol, [{"date": d.isoformat(), "close": c} for d, c in rows], None, NOTE)
    points = data["monthly_returns"]["points"]
    worst = min(points, key=lambda p: p[1])
    best = max(points, key=lambda p: p[1])
    dd = data["drawdown"]
    return {
        "max_drawdown_pct": dd["max_drawdown_pct"], "peak_date": dd["peak_date"], "trough_date": dd["trough_date"],
        "worst_month": worst, "best_month": best,
    }


def flat_sessions(daily: Any, etf_close: dict[date, float] | None) -> dict[str, Any]:
    ok = daily[(daily["Close"] > 0) & (daily["Open"] > 0)]
    dates = [i.date() for i in ok.index]
    o, h, lo, c, v = (ok[k].to_numpy(dtype=float) for k in ("Open", "High", "Low", "Close", "Volume"))
    flat = (h == lo) & (o == c)
    repeated = np.zeros(len(c), dtype=bool)
    repeated[1:] = c[1:] == c[:-1]
    out: dict[str, Any] = {
        "sessions": len(c),
        "flat": int(flat.sum()),
        "flat_no_volume": int((flat & (v == 0)).sum()),
        "flat_repeating_previous_close": int((flat & repeated).sum()),
        "traded_repeating_previous_close": int((~flat & (v > 0) & repeated).sum()),
        "flat_by_year": {},
    }
    for y in sorted({d.year for d in dates}):
        mask = np.array([d.year == y for d in dates])
        out["flat_by_year"][str(y)] = [int((flat & mask).sum()), int(mask.sum()), int((flat & repeated & mask).sum())]
    if etf_close is None:
        return out
    etf_dates = sorted(etf_close)
    etf_prev = {d: p for p, d in zip(etf_dates, etf_dates[1:])}
    groups: dict[str, list[tuple[float, float]]] = {"flat": [], "traded": []}
    for k in range(1, len(dates)):
        d, p = dates[k], dates[k - 1]
        if etf_prev.get(d) != p:
            continue
        fut = c[k] / c[k - 1] - 1
        fund = etf_close[d] / etf_close[p] - 1
        if flat[k]:
            groups["flat"].append((fut, fund))
        elif v[k] > 0:
            groups["traded"].append((fut, fund))
    for name, pairs in groups.items():
        a = np.array(pairs)
        out[f"etf_{name}"] = {
            "pairs": len(pairs),
            "correlation": round(float(np.corrcoef(a[:, 0], a[:, 1])[0, 1]), 4) if len(pairs) > 2 else None,
            "median_abs_gap_pct": round(float(np.median(np.abs(a[:, 0] - a[:, 1]))) * 100, 4) if len(pairs) else None,
        }
    out["etf_first"] = etf_dates[0].isoformat()
    out["flat_before_etf"] = int(sum(1 for k, d in enumerate(dates) if flat[k] and d <= etf_dates[0]))
    return out


def fetch() -> dict[str, Any]:
    import yfinance as yf

    out: dict[str, Any] = {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": {}}
    for symbol, rule in RULES.items():
        daily = yf.Ticker(symbol).history(period="max", interval="1d", auto_adjust=True)
        if daily.empty:
            raise ValueError(f"{symbol} : réponse vide")
        daily = daily[daily["Close"].notna()]
        sessions = [i.date() for i in daily.index]
        all_rows = [(i.date(), float(x)) for i, x in daily["Close"].items()]
        rows = [(d, x) for d, x in all_rows if x > 0]
        ltds = calendar(rule, sessions)
        roll = {sessions[sessions.index(t) + 1] for t in ltds if sessions.index(t) + 1 < len(sessions)}
        # Contrôle du calendrier : D118 a vu la série rejoindre le contrat
        # suivant le 23/11/2026 (WTI) et le 27/11/2026 (gaz).
        sym: dict[str, Any] = {"rule": rule, "first": sessions[0].isoformat(), "sessions": len(sessions),
                               "last_trading_days": len(ltds),
                               "recent_last_trading_days": [t.isoformat() for t in ltds[-3:]],
                               "recent_roll_sessions": sorted(d.isoformat() for d in roll)[-3:]}
        all_jumps = jumps(rows)
        sym["e2"] = {
            "jumps": len(all_jumps),
            "on_last_trading_day": [j[0] for j in all_jumps if date.fromisoformat(j[0]) in set(ltds)],
            "on_roll_session": [j[0] for j in all_jumps if date.fromisoformat(j[0]) in roll],
            "session_share": round((len(ltds) + len(roll)) / len(sessions), 4),
        }
        spot = fred(SPOT[symbol]) if symbol in SPOT else None
        trips = []
        for day in ROUND_TRIPS.get(symbol, []):
            d = date.fromisoformat(day)
            jump = next(j for j in all_jumps if j[0] == day)
            k = sessions.index(d)
            trip: dict[str, Any] = {"date": day, "move_pct": jump[1], "next_pct": jump[2],
                                    **distance(sessions, d, ltds)}
            trip["bars"] = [bar(daily, sessions[i]) for i in (k - 1, k, k + 1)]
            if spot is not None:
                before = max(x for x in spot if x < d)
                trip["spot"] = {
                    "series": SPOT[symbol], "date": day if d in spot else None, "previous": before.isoformat(),
                    "move_pct": round((spot[d] / spot[before] - 1) * 100, 2) if d in spot else None,
                    "next_move_pct": (
                        round((spot[min(x for x in spot if x > d)] / spot[d] - 1) * 100, 2) if d in spot else None
                    ),
                }
            if trip["sessions_from_it"] != 0:
                trip["e4"] = {
                    "with": engine_view(symbol, all_rows),
                    "without": engine_view(symbol, [r for r in all_rows if r[0] != d]),
                }
            trips.append(trip)
        sym["round_trips"] = trips
        if rule == "metal":
            etf = yf.Ticker(ETF[symbol]).history(period="max", interval="1d", auto_adjust=True)
            closes = {i.date(): float(x) for i, x in etf["Close"].items() if x == x and x > 0}
            if not closes:
                raise ValueError(f"{ETF[symbol]} : réponse vide")
            sym["s"] = {"etf": ETF[symbol], **flat_sessions(daily, closes)}
        out["symbols"][symbol] = sym
        time.sleep(1.0)
    return out


def report(frozen: dict[str, Any]) -> list[str]:
    lines = [f"lu le {frozen['read_at']}"]
    for symbol, s in frozen["symbols"].items():
        lines.append(f"== {symbol} ({s['rule']}) depuis {s['first']}, {s['sessions']} seances, "
                     f"{s['last_trading_days']} fins de cotation, dernieres {s['recent_last_trading_days']}, "
                     f"changements {s['recent_roll_sessions']}")
        e2 = s["e2"]
        hits = len(e2["on_last_trading_day"]) + len(e2["on_roll_session"])
        share = hits / e2["jumps"] if e2["jumps"] else 0
        lines.append(f"  E2 sauts>15% {e2['jumps']}, fin {len(e2['on_last_trading_day'])}, "
                     f"changement {len(e2['on_roll_session'])} = {share:.1%} contre {e2['session_share']:.1%} "
                     f"des seances ({'au-dela' if share >= WEIGHT_FACTOR * e2['session_share'] else 'en deca'} "
                     f"de x{WEIGHT_FACTOR:g})")
        for t in s["round_trips"]:
            verdict = "fin d'echeance" if t["sessions_from_it"] == 0 else "non expliquee par E1"
            lines.append(f"  E1 {t['date']} {t['move_pct']:+.2f} puis {t['next_pct']:+.2f} : fin de cotation "
                         f"la plus proche {t['nearest_last_trading_day']}, distance {t['sessions_from_it']} "
                         f"-> {verdict}")
            if "spot" in t:
                sp = t["spot"]
                lines.append(f"  E3 {sp['series']} le {t['date']} : {sp['move_pct']} puis {sp['next_move_pct']}")
            for b in t["bars"]:
                lines.append(f"     barre {b['date']} O {b['open']} H {b['high']} B {b['low']} C {b['close']} "
                             f"V {b['volume']}")
            if "e4" in t:
                w, wo = t["e4"]["with"], t["e4"]["without"]
                same = w == wo
                lines.append(f"  E4 {'tenu' if same else 'MANQUE'} : avec {w} | sans {wo}")
        if "s" in s:
            f = s["s"]
            rep = f["flat_repeating_previous_close"] / f["flat"] if f["flat"] else 0
            lines.append(f"  S1 barres plates {f['flat']} sur {f['sessions']}, volume nul {f['flat_no_volume']}, "
                         f"repetent la veille {f['flat_repeating_previous_close']} = {rep:.1%} "
                         f"({'tenu' if rep <= REPEAT_SHARE else 'MANQUE'}) ; seances echangees qui repetent "
                         f"{f['traded_repeating_previous_close']}")
            fl, tr = f["etf_flat"], f["etf_traded"]
            ok = (fl["correlation"] is not None and tr["correlation"] is not None
                  and fl["correlation"] >= CORR_FLOOR and fl["correlation"] >= tr["correlation"] - CORR_GAP)
            lines.append(f"  S2 {f['etf']} depuis {f['etf_first']} : barres plates {fl}, echangees {tr} -> "
                         f"{'tenu' if ok else 'MANQUE'} ; barres plates avant le fonds {f['flat_before_etf']}")
    return lines


def main() -> int:
    if "--fetch" in sys.argv:
        try:
            frozen = fetch()
        except Exception as exc:  # source muette : rien d'écrit
            sys.stdout.write(f"source muette : {type(exc).__name__}: {exc}\n")
            return 3
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    elif not FROZEN.exists():
        sys.stdout.write("gel absent : lancer --fetch\n")
        return 3
    else:
        frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    sys.stdout.write("\n".join(report(frozen)).encode("ascii", "replace").decode() + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
