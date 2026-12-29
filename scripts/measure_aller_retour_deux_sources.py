"""Phase 0 — R89-2c : la règle de l'aller-retour à deux sources tient-elle ?

Protocole : `docs/phase0/aller-retour-deux-sources.md`, écrit et poussé avant
toute lecture (E0 à E4, commit `77a2dc58`).

    python -m scripts.measure_aller_retour_deux_sources --fetch   # relit BCE, Yahoo, FRED
    python -m scripts.measure_aller_retour_deux_sources           # rejoue le gel

Règle : un aller-retour vu sur une source A à la date J est « confirmé » si la
source B porte, à sa séance d'avant J, à celle datée J ou à celle d'après, un
mouvement de même signe et d'au moins la moitié du saut. L'arbitre (FRED H.10)
juge avec la même tolérance. Le gel garde, par aller-retour, les mouvements de
B et de l'arbitre autour de J : les verdicts se recalculent sans réseau.

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import bisect
import csv
import io
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from scripts.measure_detail_devise import ROUND_TRIP_SHARE
from scripts.measure_detail_devise_bce import cross, read_ecb

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "aller-retour-deux-sources-gel.json"
BCE_FROZEN = ROOT / "docs" / "phase0" / "detail-devise-bce-gel.json"
YAHOO_FROZEN = ROOT / "docs" / "phase0" / "detail-devise-gel.json"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
PANEL = {
    "USD/SEK": ("SEK", "USDSEK=X", "DEXSDUS"),
    "USD/NOK": ("NOK", "USDNOK=X", "DEXNOUS"),
    "USD/MXN": ("MXN", "USDMXN=X", "DEXMXUS"),
    "USD/ZAR": ("ZAR", "USDZAR=X", "DEXSFUS"),
    "USD/BRL": ("BRL", "USDBRL=X", "DEXBZUS"),
    "USD/KRW": ("KRW", "USDKRW=X", "DEXKOUS"),
    "USD/SGD": ("SGD", "USDSGD=X", "DEXSIUS"),
    "USD/INR": ("INR", "USDINR=X", "DEXINUS"),
}
TEST_PCT = 3.0
ROUTE_PCT = 5.0
HALF = 0.5
ARBITER_REACH_DAYS = 3
MIN_JUDGED, MIN_EACH = 10, 3
AGREEMENT = 0.90

Rows = list[tuple[date, float]]


def round_trips(rows: Rows, pct: float) -> list[list[Any]]:
    """[séance, saut %, retour %] : saut au-delà de pct, effacé à 80 % le lendemain (R89-2)."""
    out = []
    for k in range(1, len(rows) - 1):
        before, at, after = rows[k - 1][1], rows[k][1], rows[k + 1][1]
        move = at / before - 1
        if abs(move) * 100 <= pct:
            continue
        if (at - after) / (at - before) >= ROUND_TRIP_SHARE:
            out.append([rows[k][0].isoformat(), round(move * 100, 3), round((after / at - 1) * 100, 3)])
    return out


def moves_around(rows: Rows, day: date) -> list[list[Any]]:
    """Mouvements d'une séance de B : séance d'avant J, séance datée J, séance d'après.

    Chaque mouvement est pris contre la séance précédente de B elle-même.
    """
    dates = [d for d, _ in rows]
    i = bisect.bisect_left(dates, day)
    picks = {i - 1}
    if i < len(dates) and dates[i] == day:
        picks |= {i, i + 1}
    else:
        picks.add(i)
    return [
        [dates[k].isoformat(), round((rows[k][1] / rows[k - 1][1] - 1) * 100, 3)]
        for k in sorted(picks) if 1 <= k < len(rows)
    ]


def confirms(move_pct: float, moves: list[list[Any]]) -> bool:
    """Un mouvement de même signe et d'au moins la moitié du saut."""
    return any(m * move_pct > 0 and abs(m) >= HALF * abs(move_pct) for _, m in moves)


def reachable(rows: Rows, day: date) -> bool:
    """L'arbitre a une valeur entre J-3 et J+3 : sinon l'aller-retour n'est pas jugé."""
    dates = [d for d, _ in rows]
    i = bisect.bisect_left(dates, day - timedelta(days=ARBITER_REACH_DAYS))
    return i < len(dates) and dates[i] <= day + timedelta(days=ARBITER_REACH_DAYS)


def events(source: str, a: Rows, b: Rows, arbiter: Rows, start: date, end: date) -> list[dict[str, Any]]:
    """Allers-retours de A au seuil d'épreuve, avec les fenêtres de B et de l'arbitre."""
    window = [(d, v) for d, v in a if start <= d <= end]
    out = []
    for day, move, back in round_trips(window, TEST_PCT):
        j = date.fromisoformat(day)
        out.append({
            "source": source,
            "date": day,
            "move_pct": move,
            "back_pct": back,
            "second": moves_around(b, j),
            "arbiter": moves_around(arbiter, j) if reachable(arbiter, j) else None,
        })
    return out


def read_fred(series: str) -> Rows:
    from curl_cffi import requests as cffi

    response = cffi.get(FRED_CSV.format(series=series), impersonate="chrome124", timeout=90)
    response.raise_for_status()
    rows = []
    for record in csv.reader(io.StringIO(response.text)):
        if len(record) < 2:
            continue
        try:
            value = float(record[1])
            day = date.fromisoformat(record[0])
        except ValueError:  # en-tête et trous « . » ou vides
            continue
        if value > 0:
            rows.append((day, value))
    if not rows:
        raise ValueError(f"{series} : série FRED vide")
    return sorted(rows)


def read_yahoo(symbol: str) -> Rows:
    import yfinance as yf

    daily = yf.Ticker(symbol).history(period="max", interval="1d", auto_adjust=True)
    if daily.empty:
        raise ValueError(f"{symbol} : réponse Yahoo vide")
    return sorted((i.date(), float(c)) for i, c in daily["Close"].items() if c == c and c > 0)


def fetch() -> dict[str, Any]:
    ecb = {"USD": dict(read_ecb("USD")[0])}
    pairs: dict[str, Any] = {}
    for pair, (currency, symbol, series) in PANEL.items():
        time.sleep(1.0)
        ecb[currency] = dict(read_ecb(currency)[0])
        bce, _ = cross(ecb, pair)
        yahoo = read_yahoo(symbol)
        fred = read_fred(series)
        start = max(bce[0][0], yahoo[0][0], fred[0][0])
        end = min(bce[-1][0], yahoo[-1][0], fred[-1][0])
        pairs[pair] = {
            "common": [start.isoformat(), end.isoformat()],
            "counts": {"bce": len(bce), "yahoo": len(yahoo), "fred": len(fred)},
            "firsts": {"bce": bce[0][0].isoformat(), "yahoo": yahoo[0][0].isoformat(),
                       "fred": fred[0][0].isoformat()},
            "events": events("bce", bce, yahoo, fred, start, end)
            + events("yahoo", yahoo, bce, fred, start, end),
        }
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "pairs": pairs}


def judge(event: dict[str, Any]) -> tuple[bool, bool | None]:
    """(règle : confirmé ?, arbitre : marché ? — None si non jugé)."""
    rule = confirms(event["move_pct"], event["second"])
    arbiter = None if event["arbiter"] is None else confirms(event["move_pct"], event["arbiter"])
    return rule, arbiter


def tally(evts: list[dict[str, Any]]) -> dict[str, int]:
    out = {"judged": 0, "agree": 0, "market": 0, "defect": 0, "unjudged": 0,
           "confirmed_but_defect": 0, "isolated_but_market": 0}
    for e in evts:
        rule, arbiter = judge(e)
        if arbiter is None:
            out["unjudged"] += 1
            continue
        out["judged"] += 1
        out["market" if arbiter else "defect"] += 1
        out["agree"] += rule == arbiter
        out["confirmed_but_defect"] += rule and not arbiter
        out["isolated_but_market"] += arbiter and not rule
    return out


def share(t: dict[str, int]) -> float | None:
    return t["agree"] / t["judged"] if t["judged"] else None


def replay_r89_2b() -> list[str]:
    """E4 : les cas de R89-2b rejoués depuis leurs gels (fenêtre étroite côté Yahoo)."""
    if not (BCE_FROZEN.exists() and YAHOO_FROZEN.exists()):
        return ["E4: gels de R89-2b absents"]
    bce = json.loads(BCE_FROZEN.read_text(encoding="utf-8"))
    yahoo = json.loads(YAHOO_FROZEN.read_text(encoding="utf-8"))
    lines = []
    for pair, e in bce["pairs"].items():
        for day, window in e.get("trip_context", {"trips": {}})["trips"].items():
            move = next(j[1] for j in e["jumps"] if j[0] == day)
            ys = [(r[0], r[-1]) for r in window if r[-1] is not None]
            ymoves = [[ys[k][0], round((ys[k][1] / ys[k - 1][1] - 1) * 100, 3)] for k in range(1, len(ys))]
            i = next((k for k, m in enumerate(ymoves) if m[0] == day), None)
            near = ymoves[max(0, i - 1): i + 2] if i is not None else []
            lines.append(f"E4 BCE {pair} {day} {move} % -> {'confirme' if confirms(move, near) else 'isole'} "
                         f"(Yahoo aux dates BCE {near})")
        for day, bmove in e["yahoo_round_trips"].items():
            ymove = next(j[1] for j in yahoo["pairs"][pair]["jumps"] if j[0] == day)
            ok = bmove is not None and confirms(ymove, [[day, bmove]])
            lines.append(f"E4 Yahoo {pair} {day} {ymove} % -> {'confirme' if ok else 'isole'} (BCE a J {bmove} %)")
    return lines


def report(frozen: dict[str, Any]) -> list[str]:
    lines = [f"lu le {frozen['read_at']}"]
    every, bce_side, at_route = [], [], []
    for pair, p in frozen["pairs"].items():
        lines.append(f"{pair}: commun {p['common'][0]} -> {p['common'][1]} ; lignes {p['counts']} ; debuts {p['firsts']}")
        for e in p["events"]:
            rule, arbiter = judge(e)
            verdict = "non juge" if arbiter is None else ("marche" if arbiter else "defaut")
            mark = "" if arbiter is None or rule == arbiter else "  <-- DESACCORD"
            lines.append(
                f"  {e['source']:5} {e['date']} saut {e['move_pct']} % retour {e['back_pct']} % : "
                f"regle {'confirme' if rule else 'isole'}, arbitre {verdict}{mark} "
                f"| B {e['second']} | H.10 {e['arbiter']}"
            )
            every.append(e)
            if e["source"] == "bce":
                bce_side.append(e)
            if abs(e["move_pct"]) > ROUTE_PCT:
                at_route.append(e)
    t_all, t_bce, t_route = tally(every), tally(bce_side), tally(at_route)
    e1 = t_all["judged"] >= MIN_JUDGED and t_all["market"] >= MIN_EACH and t_all["defect"] >= MIN_EACH
    e2 = (share(t_all) or 0) >= AGREEMENT
    e3 = (t_bce["judged"] == 0 or (share(t_bce) or 0) >= AGREEMENT) and t_bce["confirmed_but_defect"] == 0
    lines.append(f"E1 tous sens ({TEST_PCT} %): {t_all} -> {e1}")
    lines.append(f"E2 accord global: {share(t_all)} -> {e2}")
    lines.append(f"E3 cote BCE: {t_bce} accord {share(t_bce)} -> {e3}")
    lines.append(f"info au seuil de la route ({ROUTE_PCT} %): {t_route} accord {share(t_route)}")
    lines += replay_r89_2b()
    adopted = e1 and e2 and e3
    lines.append(f"verdicts E1={e1} E2={e2} E3={e3} -> regle adoptee : {adopted}")
    return lines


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
