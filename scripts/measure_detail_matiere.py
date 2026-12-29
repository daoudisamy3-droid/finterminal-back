"""Phase 0 — R89-3 : ce que la vue détaillée d'une matière première peut servir.

Protocole : `docs/phase0/detail-matiere.md`, écrit et poussé avant toute lecture
(C0 à C8, commit `4145f9a6`).

    python -m scripts.measure_detail_matiere --fetch   # relit Yahoo et la Banque mondiale
    python -m scripts.measure_detail_matiere           # rejoue le gel

Le gel `docs/phase0/detail-matiere-gel.json` porte, par symbole, la dernière
clôture et la moyenne des clôtures de chaque mois (Yahoo), la série mensuelle du
Pink Sheet appariée, et ce qui ne se rejoue pas sans la série quotidienne entière
(trop lourde à commiter) : C0, week-ends, prix non positifs, séries figées,
sauts, part des clôtures collées à l'ouverture par an, tailles du moteur.

C8 applique le moteur commun TEL QUEL (`app.services.market_detail.compute`).

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from scripts.measure_detail_secteur import month_ends, monthly_returns, seasonal_spread

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "detail-matiere-gel.json"
#: `YAHOO_COMMODITIES`, les neuf, appariés AVANT lecture (protocole). Le
#: facteur convertit l'unité Yahoo dans celle du Pink Sheet :
#: cuivre $/lb -> $/t (2 204,62 lb), blé et maïs cents/boisseau -> $/t
#: (36,744 et 39,368 boisseaux par tonne, divisés par 100 pour les cents).
PANEL = {
    "GC=F": ("gold", 1.0),
    "SI=F": ("silver", 1.0),
    "CL=F": ("crude_oil_wti", 1.0),
    "BZ=F": ("crude_oil_brent", 1.0),
    "NG=F": ("natural_gas_us", 1.0),
    "HG=F": ("copper", 2204.62),
    "ZW=F": ("wheat_us_srw", 36.744 / 100),
    "ZC=F": ("maize", 39.368 / 100),
    "PL=F": ("platinum", 1.0),
}
DRAWS = 2_000
SEED = 89
STALE_RUN = 5
JUMP_PCT = 15.0
ROUND_TRIP_SHARE = 0.80
WEEKEND_SHARE = 0.01
LEVEL_MEDIAN_PCT = 3.0
LEVEL_P95_PCT = 10.0
SMOOTHING_RATIO = 0.85
SMOOTHING_MIN_SYMBOLS = 5
OPEN_SNAPSHOT = 0.0005
OPEN_SNAPSHOT_YEAR_SHARE = 0.20
SIZE_LIMIT = 102_400
NOTE = "mesure Phase 0 R89-3, aucune conclusion servie"


def stale_runs(rows: list[tuple[date, float]]) -> list[list[Any]]:
    """[début, fin, longueur] de chaque suite d'au moins STALE_RUN clôtures égales."""
    runs, start = [], 0
    for i in range(1, len(rows) + 1):
        if i == len(rows) or rows[i][1] != rows[start][1]:
            if i - start >= STALE_RUN:
                runs.append([rows[start][0].isoformat(), rows[i - 1][0].isoformat(), i - start])
            start = i
    return runs


def jumps(rows: list[tuple[date, float]]) -> list[list[Any]]:
    """[séance, variation %, variation suivante %, aller-retour ?] au-delà de JUMP_PCT.

    Sur les seules clôtures positives : une variation depuis un prix négatif
    n'a pas de sens (C2 les compte à part).
    """
    out = []
    for k in range(1, len(rows)):
        move = rows[k][1] / rows[k - 1][1] - 1
        if abs(move) * 100 <= JUMP_PCT:
            continue
        back = rows[k + 1][1] / rows[k][1] - 1 if k + 1 < len(rows) else None
        erased = (
            (rows[k][1] - rows[k + 1][1]) / (rows[k][1] - rows[k - 1][1])
            if back is not None else None
        )
        out.append([
            rows[k][0].isoformat(),
            round(move * 100, 2),
            round(back * 100, 2) if back is not None else None,
            erased is not None and erased >= ROUND_TRIP_SHARE,
        ])
    return out


def month_means(rows: list[tuple[date, float]]) -> list[list[Any]]:
    """[AAAA-MM, moyenne des clôtures du mois, séances] — le pendant Yahoo du Pink Sheet."""
    by: dict[str, list[float]] = {}
    for d, c in rows:
        by.setdefault(d.isoformat()[:7], []).append(c)
    return [[m, round(statistics.fmean(v), 6), len(v)] for m, v in sorted(by.items())]


def payload_size(symbol: str, rows: list[tuple[date, float]]) -> dict[str, Any]:
    from app.services import market_detail

    bars = [{"date": d.isoformat(), "close": c} for d, c in rows]
    data = market_detail.compute(symbol, bars, None, NOTE)
    blocks = {k: len(json.dumps(v, separators=(",", ":"))) for k, v in data.items() if isinstance(v, dict)}
    return {
        "bytes": len(json.dumps({"source": "yfinance", "data": data}, separators=(",", ":"))),
        "blocks": blocks,
        "dropped_rows": data["dropped_rows"],
        "max_drawdown_pct": data["drawdown"]["max_drawdown_pct"],
        "peak_date": data["drawdown"]["peak_date"],
        "trough_date": data["drawdown"]["trough_date"],
    }


def open_snapshot(daily: Any) -> dict[str, Any]:
    """C6, puis un diagnostic hors critères ajouté APRÈS la première lecture.

    La première lecture (19:12 UTC) a fait sortir l'or, l'argent et le platine
    de C6. Le diagnostic distingue deux causes que C6 confond : une clôture qui
    est un instantané d'ouverture (le défaut des devises, la barre a pourtant
    un plus haut et un plus bas), et une barre PLATE (ouverture = plus haut =
    plus bas = clôture), soit une séance sans échange, le cours répété.
    """
    ok = daily[(daily["Close"] > 0) & (daily["Open"] > 0)]
    near = (ok["Close"] / ok["Open"] - 1).abs() < OPEN_SNAPSHOT
    flat = (ok["High"] == ok["Low"]) & (ok["Open"] == ok["Close"])
    no_volume = ok["Volume"] == 0
    years = sorted(set(ok.index.year))

    def by_year(mask: Any) -> dict[str, float]:
        return {str(y): round(float(mask[ok.index.year == y].mean()), 3) for y in years}

    return {
        "share": round(float(near.mean()), 3),
        "by_year": by_year(near),
        "flat_by_year": by_year(flat),
        "no_volume_by_year": by_year(no_volume),
        "near_but_not_flat_by_year": by_year(near & ~flat),
    }


def fetch_pink() -> dict[str, Any]:
    from app.cache import Cache
    from app.services.worldbank import WorldBankClient

    async def run() -> tuple[dict[str, Any] | None, str | None]:
        client = WorldBankClient(cache=Cache())
        try:
            return await client.get_pink_sheet()
        finally:
            await client.close()

    parsed, reason = asyncio.run(run())
    if parsed is None:
        raise ValueError(f"Pink Sheet : {reason}")
    out = {"updated_on": parsed["updated_on"], "source_url": parsed["source_url"], "series": {}}
    for key, _ in PANEL.values():
        s = parsed["series"][key]
        out["series"][key] = {
            "unit": s.get("unit"),
            "points": [
                [f"{p['period'][:4]}-{p['period'][5:]}", p["value"]]
                for p in s["points"] if p["value"] is not None
            ],
        }
    return out


def fetch() -> dict[str, Any]:
    import yfinance as yf

    symbols: dict[str, Any] = {}
    for symbol in PANEL:
        ticker = yf.Ticker(symbol)
        started = time.perf_counter()
        daily = ticker.history(period="max", interval="1d", auto_adjust=True)
        seconds = time.perf_counter() - started
        raw = ticker.history(period="max", interval="1d", auto_adjust=False)
        if daily.empty or raw.empty:
            raise ValueError(f"{symbol} : réponse vide")
        all_rows = [(i.date(), float(c)) for i, c in daily["Close"].items() if c == c]
        rows = [(d, c) for d, c in all_rows if c > 0]
        raw_close = {i.date(): float(c) for i, c in raw["Close"].items() if c == c}
        gaps = [abs(c / raw_close[d] - 1) for d, c in rows if raw_close.get(d, 0) > 0]
        symbols[symbol] = {
            "first": rows[0][0].isoformat(),
            "last": rows[-1][0].isoformat(),
            "sessions": len(all_rows),
            "nan": int(len(daily) - len(all_rows)),
            "non_positive": [[d.isoformat(), round(c, 4)] for d, c in all_rows if c <= 0],
            "weekend_sessions": [d.isoformat() for d, _ in all_rows if d.weekday() >= 5],
            "read_seconds": round(seconds, 2),
            "c0_compared": len(gaps),
            "c0_differ": sum(g > 1e-9 for g in gaps),
            "c0_differ_at": [
                [d.isoformat(), c, raw_close[d]] for d, c in rows
                if raw_close.get(d, 0) > 0 and abs(c / raw_close[d] - 1) > 1e-9
            ],
            "stale_runs": stale_runs(rows),
            "jumps": jumps(rows),
            "open_snapshot": open_snapshot(daily),
            "size": payload_size(symbol, all_rows),
            "month_ends": month_ends(rows),
            "month_means": month_means(rows),
        }
        time.sleep(1.0)
    return {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "symbols": symbols,
        "pink": fetch_pink(),
    }


def pct_returns(points: list[list[Any]]) -> dict[str, float]:
    """Rendements mois sur mois entre mois CONSÉCUTIFS seulement."""
    out = {}
    for (m0, v0, *_), (m1, v1, *_) in zip(points, points[1:]):
        y0, mo0, y1, mo1 = int(m0[:4]), int(m0[5:7]), int(m1[:4]), int(m1[5:7])
        if y1 * 12 + mo1 - (y0 * 12 + mo0) == 1 and v0 > 0 and v1 > 0:
            out[m1] = (v1 / v0 - 1) * 100
    return out


def missing_months(months: list[str]) -> list[str]:
    have = set(months)
    first, last = months[0], months[-1]
    out = []
    for k in range(int(first[:4]) * 12 + int(first[5:7]) - 1, int(last[:4]) * 12 + int(last[5:7])):
        m = f"{k // 12:04d}-{k % 12 + 1:02d}"
        if m not in have:
            out.append(m)
    return out


def report(frozen: dict[str, Any]) -> list[str]:
    pink = frozen["pink"]
    lines = [f"lu le {frozen['read_at']} ; Pink Sheet {pink['updated_on']} {pink['source_url']}"]
    seasonal, smoothed, level_ok, opens_bad, trips_all, heaviest = [], [], [], [], [], ("", 0)
    for symbol, e in frozen["symbols"].items():
        key, factor = PANEL[symbol]
        ppoints = pink["series"][key]["points"]
        # C1
        ymonths = [m for m, *_ in e["month_means"]]
        pmonths = [m for m, _ in ppoints]
        # C4 : moyenne Yahoo convertie contre Pink Sheet, mois communs
        pmap = dict((m, v) for m, v in ppoints)
        gaps = sorted(
            ((v * factor / pmap[m] - 1) * 100, m)
            for m, v, _ in e["month_means"] if m in pmap and pmap[m] > 0
        )
        absg = sorted(abs(g) for g, _ in gaps)
        med = statistics.median(absg)
        p95 = absg[int(0.95 * (len(absg) - 1))]
        worst = max(gaps, key=lambda t: abs(t[0]))
        signed_med = statistics.median(g for g, _ in gaps)
        if med < LEVEL_MEDIAN_PCT and p95 < LEVEL_P95_PCT:
            level_ok.append(symbol)
        # C5 : écart-type des rendements, mois communs
        r_end = dict(monthly_returns(e["month_ends"]))
        r_pink = pct_returns(ppoints)
        r_mean = pct_returns([[m, v] for m, v, _ in e["month_means"]])
        common = sorted(set(r_end) & set(r_pink) & set(r_mean))
        sd_end = statistics.pstdev(r_end[m] for m in common)
        sd_pink = statistics.pstdev(r_pink[m] for m in common)
        sd_mean = statistics.pstdev(r_mean[m] for m in common)
        ratio = sd_pink / sd_end
        if ratio < SMOOTHING_RATIO:
            smoothed.append(symbol)
        corr = float(np.corrcoef([r_pink[m] for m in common], [r_mean[m] for m in common])[0, 1])
        # C6
        since = {y: s for y, s in e["open_snapshot"]["by_year"].items() if int(y) >= 2011}
        bad_years = {y: s for y, s in since.items() if s > OPEN_SNAPSHOT_YEAR_SHARE}
        if bad_years:
            opens_bad.append(symbol)
        # C7
        returns = monthly_returns(e["month_ends"])
        values = np.array([r for _, r in returns])
        months = np.array([int(m[5:]) for m, _ in returns])
        rng = np.random.default_rng(SEED)
        spread = seasonal_spread(values, months)
        p = (1 + sum(seasonal_spread(rng.permutation(values), months) >= spread for _ in range(DRAWS))) / (DRAWS + 1)
        seasonal.append((symbol, p))
        # C3
        trips = [j for j in e["jumps"] if j[3]]
        trips_all += [(symbol, j) for j in trips]
        size = e["size"]
        if size["bytes"] > heaviest[1]:
            heaviest = (symbol, size["bytes"])
        weekend = len(e["weekend_sessions"])
        lines.append(
            f"{symbol} ({key}): Yahoo {e['first']} -> {e['last']}, {e['sessions']} seances, NaN {e['nan']}, "
            f"lecture {e['read_seconds']} s ; C0 {e['c0_differ']} ecarts sur {e['c0_compared']} ; "
            f"C1 Yahoo mois {ymonths[0]}..{ymonths[-1]} manquants {missing_months(ymonths)[:8]} "
            f"week-end {weekend} ({weekend / e['sessions']:.2%}) ; Pink {pmonths[0]}..{pmonths[-1]} "
            f"manquants {missing_months(pmonths)[:8]} ; C2 non positifs {e['non_positive']} ; "
            f"C3 figees {e['stale_runs']} sauts {e['jumps']} ; "
            f"C4 {len(gaps)} mois, ecart median signe {signed_med:.2f} %, abs median {med:.2f} %, "
            f"p95 {p95:.2f} %, pire {worst[0]:.2f} % ({worst[1]}) ; "
            f"C5 {len(common)} mois, sd fin de mois {sd_end:.3f}, sd moyennes Yahoo {sd_mean:.3f}, "
            f"sd Pink {sd_pink:.3f}, ratio Pink/fin {ratio:.3f}, ratio moyennes Yahoo/fin {sd_mean / sd_end:.3f}, "
            f"correlation Pink/moyennes Yahoo {corr:.3f} ; "
            f"C6 part globale {e['open_snapshot']['share']}, annees > {OPEN_SNAPSHOT_YEAR_SHARE:.0%} depuis 2011 {bad_years} ; "
            f"C7 p={p:.3f} ; C8 {size['bytes']} o, ecartees {size['dropped_rows']}, "
            f"baisse max {size['max_drawdown_pct']} ({size['peak_date']}->{size['trough_date']})"
        )
    for symbol, e in frozen["symbols"].items():
        o = e["open_snapshot"]
        if "flat_by_year" not in o:
            continue
        recent = lambda d: {y: s for y, s in d.items() if int(y) >= 2011}  # noqa: E731
        lines.append(
            f"diag {symbol}: C0 ecarts {e.get('c0_differ_at')} ; depuis 2011, barres plates {recent(o['flat_by_year'])} ; "
            f"volume nul {recent(o['no_volume_by_year'])} ; collees a l'ouverture sans etre plates "
            f"{recent(o['near_but_not_flat_by_year'])}"
        )
    under = [s for s, p in seasonal if p < 0.05]
    lines.append(f"C3: {len(trips_all)} aller(s)-retour(s) : {trips_all}")
    lines.append(f"C4: tenu sur {len(level_ok)} / {len(PANEL)} : {', '.join(level_ok) or '-'}")
    lines.append(
        f"C5: ratio < {SMOOTHING_RATIO} sur {len(smoothed)} / {len(PANEL)} ({', '.join(smoothed) or '-'}) ; "
        f"lissage {'ETABLI' if len(smoothed) >= SMOOTHING_MIN_SYMBOLS else 'NON etabli'}"
    )
    lines.append(f"C6: {len(opens_bad)} symbole(s) au defaut des devises : {', '.join(opens_bad) or '-'}")
    lines.append(f"C7: {len(under)} symbole(s) sur {len(seasonal)} sous 5 % : {', '.join(under) or '-'}")
    lines.append(f"C8 detail {heaviest[0]} : {frozen['symbols'][heaviest[0]]['size']['blocks']}")
    lines.append(
        f"C8: lecture la plus longue {max(e['read_seconds'] for e in frozen['symbols'].values())} s ; "
        f"plus lourd {heaviest[0]} {heaviest[1]} o (plafond {SIZE_LIMIT})"
    )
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
