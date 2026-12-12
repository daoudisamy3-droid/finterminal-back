"""R72 — la formule publiée du DIX, sur les fichiers FINRA, rend-elle le chiffre publié ?

Critères C1 à C5 écrits et poussés avant la lecture :
``docs/phase0/indice-achats-hors-bourse.md``.

    python -m scripts.measure_indice_hors_bourse            # juge le gel
    python -m scripts.measure_indice_hors_bourse --fetch    # relit les sources (~10 min)

Le gel porte NOS valeurs et les écarts agrégés, jamais les valeurs de
SqueezeMetrics (ses conditions l'interdisent) : leur fichier est lu une fois,
gardé dans ``mesures/`` (hors dépôt), et un ``--fetch`` suivant relit cette copie.

Sortie 3 : source injoignable ou gel absent — rien n'est conclu, rien n'est écrit.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

FREEZE = Path("docs/phase0/indice-achats-hors-bourse.json")
WORK = Path("mesures/dix")
PUBLISHED = "https://squeezemetrics.com/monitor/static/DIX.csv"
COMPOSITION = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
# Les entrées et sorties datées ont quitté la page de la liste le 2026-08-11.
CHANGES = "https://en.wikipedia.org/wiki/Historical_components_of_the_S%26P_500"
FINRA = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol{day}.txt"
USER_AGENT = "research-probe"
SESSIONS = 250


def finra_symbol(symbol: str) -> str:
    """``BF.B`` et ``BF-B`` se lisent ``BFB`` ou ``BF/B`` selon le jeu : clé commune."""
    return re.sub(r"[^A-Z0-9]", "", symbol.upper())


def members_on(day: str, current: set[str], changes: list[dict]) -> set[str]:
    """La composition d'une séance : celle du jour, changements postérieurs défaits."""
    members = set(current)
    for change in sorted(changes, key=lambda c: c["date"], reverse=True):
        if change["date"] <= day:
            break
        if change["added"]:
            members.discard(change["added"])
        if change["removed"]:
            members.add(change["removed"])
    return members


def dollar_weighted(rows: dict, closes: dict, members: set[str]) -> dict:
    """Σ(short × cours) / Σ(total × cours) ; un titre sans cours ou sans ligne est NOMMÉ."""
    short = total = 0.0
    missing = []
    for symbol in sorted(members):
        row, close = rows.get(finra_symbol(symbol)), closes.get(symbol)
        if row is None or close is None:
            missing.append(symbol)
            continue
        short += row[0] * close
        total += row[1] * close
    return {
        "value": short / total if total > 0 else None,
        "members": len(members),
        "missing": missing,
        "coverage": 1 - len(missing) / len(members) if members else 0.0,
    }


def unadjusted(closes: pd.Series, splits: pd.Series) -> pd.Series:
    """Yahoo rend une clôture déjà divisée par les divisions POSTÉRIEURES : on les défait."""
    factor = pd.Series(1.0, index=closes.index)
    for stamp, ratio in splits[splits > 0].items():
        factor[factor.index < stamp] *= ratio
    return closes * factor


def _correlation(left: list[float], right: list[float]) -> float:
    return statistics.correlation(left, right)


def compare(ours: dict[str, float], published: dict[str, float]) -> dict:
    """Écarts en points (1 point = 0,01), sur les séances communes dans l'ordre."""
    days = sorted(set(ours) & set(published))
    a, b = [ours[d] * 100 for d in days], [published[d] * 100 for d in days]
    gaps = [x - y for x, y in zip(a, b)]
    moves_a = [y - x for x, y in zip(a, a[1:])]
    moves_b = [y - x for x, y in zip(b, b[1:])]
    worst = max(range(len(gaps)), key=lambda i: abs(gaps[i]))
    return {
        "sessions": len(days),
        "first": days[0],
        "last": days[-1],
        "mean_signed_gap_pts": round(statistics.fmean(gaps), 4),
        "median_abs_gap_pts": round(statistics.median(abs(g) for g in gaps), 4),
        "max_abs_gap_pts": round(abs(gaps[worst]), 4),
        "max_abs_gap_day": days[worst],
        "level_correlation": round(_correlation(a, b), 5),
        "daily_change_correlation": round(_correlation(moves_a, moves_b), 5),
        "published_median_abs_daily_move_pts": round(statistics.median(abs(m) for m in moves_b), 4),
    }


def judge(freeze: dict) -> dict:
    gap = freeze["against_published"]["dollar_weighted_sp500"]
    sessions = freeze["sessions"]
    return {
        "C1": 500 <= freeze["composition"]["current"] <= 506
        and all(500 <= s["members"] <= 506 for s in sessions),
        "C2": len(sessions) == SESSIONS and all(s["coverage"] >= 0.98 for s in sessions),
        "C3": abs(gap["mean_signed_gap_pts"]) <= 0.5,
        "C4": gap["level_correlation"] >= 0.95,
        "C5": gap["daily_change_correlation"] >= 0.90,
    }


# --- Lecture des sources ---------------------------------------------------


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def _cached(name: str, url: str) -> bytes:
    path = WORK / name
    if not path.exists():
        content = _get(url)
        path.write_bytes(content)
    return path.read_bytes()


def read_published() -> dict[str, float]:
    frame = pd.read_csv(io.BytesIO(_cached("published.csv", PUBLISHED)))
    return {str(d)[:10]: float(v) for d, v in zip(frame["date"], frame["dix"]) if pd.notna(v)}


def read_composition() -> tuple[set[str], list[dict]]:
    page = _cached("composition.html", COMPOSITION).decode("utf-8")
    current = {str(s).strip() for s in pd.read_html(io.StringIO(page))[0]["Symbol"]}
    page = _cached("changes.html", CHANGES).decode("utf-8")
    table = next(
        t for t in pd.read_html(io.StringIO(page))
        if isinstance(t.columns, pd.MultiIndex) and "Added" in t.columns.get_level_values(0)
    )

    def cell(row, *key):
        value = row[key]
        return None if pd.isna(value) else str(value).strip()

    stamp = next(c for c in table.columns if "Date" in c[0])
    changes = []
    for _, row in table.iterrows():
        changes.append({
            "date": pd.to_datetime(row[stamp]).date().isoformat(),
            "added": cell(row, "Added", "Ticker"),
            "removed": cell(row, "Removed", "Ticker"),
        })
    return current, changes


def read_finra(day: str) -> dict[str, tuple[float, float]] | None:
    """``None`` sur 403 : le fichier n'existe pas (jour férié), jamais « refusé »."""
    name = f"CNMSshvol{day.replace('-', '')}.txt"
    fresh = not (WORK / name).exists()
    try:
        body = _cached(name, FINRA.format(day=day.replace("-", "")))
    except urllib.error.HTTPError as error:
        if error.code == 403:
            return None
        raise
    finally:
        if fresh:
            time.sleep(0.3)
    rows: dict[str, tuple[float, float]] = {}
    for line in body.decode("utf-8").splitlines()[1:]:
        parts = line.split("|")
        if len(parts) < 6:
            continue
        key = finra_symbol(parts[1])
        short, total = rows.get(key, (0.0, 0.0))
        rows[key] = (short + float(parts[2]), total + float(parts[4]))
    return rows


def read_closes(symbols: set[str], start: str, end: str) -> dict[str, dict[str, float]]:
    """Clôtures non ajustées par séance, par lots de 100 titres."""
    import yfinance as yf

    path = WORK / "closes.json"
    stored = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    # Deuxième passage sur les seuls titres restés vides : un lot de 100 rend
    # parfois une erreur passagère, qui se lirait sinon « titre sans cours ».
    for _ in range(2):
        todo = sorted(s for s in symbols if not stored.get(s))
        for i in range(0, len(todo), 100):
            batch = {s: s.replace(".", "-") for s in todo[i:i + 100]}
            frame = yf.download(
                list(batch.values()), start=start, end=end, auto_adjust=False, actions=True,
                group_by="ticker", progress=False, threads=4,
            )
            for symbol, name in batch.items():
                stored[symbol] = {}
                if name not in frame.columns.get_level_values(0):
                    continue
                one = frame[name].dropna(subset=["Close"])
                if one.empty:
                    continue
                raw = unadjusted(one["Close"], one["Stock Splits"].fillna(0.0))
                stored[symbol] = {d.date().isoformat(): round(float(v), 6) for d, v in raw.items()}
            path.write_text(json.dumps(stored), encoding="utf-8")
    return stored


def fetch() -> dict:
    WORK.mkdir(parents=True, exist_ok=True)
    published = read_published()
    current, changes = read_composition()
    last = max(published)

    files: dict[str, dict] = {}
    day = date.fromisoformat(last)
    while len(files) < SESSIONS:
        iso = day.isoformat()
        if iso in published:
            rows = read_finra(iso)
            if rows:
                files[iso] = rows
        day -= timedelta(days=1)
    days = sorted(files)

    compositions = {d: members_on(d, current, changes) for d in days}
    wanted = set().union(*compositions.values())
    # Jusqu'à AUJOURD'HUI : Yahoo ajuste sur les divisions postérieures à la
    # fenêtre aussi, que `unadjusted` ne verrait pas si on s'arrêtait à `last`.
    closes = read_closes(wanted, days[0], (date.today() + timedelta(days=1)).isoformat())

    sessions, weighted, shares = [], {}, {}
    for d in days:
        by_symbol = {s: closes[s][d] for s in compositions[d] if d in closes.get(s, {})}
        result = dollar_weighted(files[d], by_symbol, compositions[d])
        weighted[d] = result["value"]
        shares[d] = sum(r[0] for r in files[d].values()) / sum(r[1] for r in files[d].values())
        sessions.append({
            "date": d,
            "value": round(result["value"], 6),
            "members": result["members"],
            "missing": result["missing"],
            "coverage": round(result["coverage"], 5),
        })
    return {
        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "published": {"url": PUBLISHED, "rows": len(published), "first": min(published), "last": last},
        "composition": {
            "urls": [COMPOSITION, CHANGES],
            "current": len(current),
            "changes_in_window": sum(days[0] < c["date"] <= days[-1] for c in changes),
        },
        "finra_bytes_median": statistics.median(
            (WORK / f"CNMSshvol{d.replace('-', '')}.txt").stat().st_size for d in days
        ),
        "against_published": {
            "dollar_weighted_sp500": compare(weighted, published),
            "shares_all_symbols": compare(shares, published),
        },
        "sessions": sessions,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        try:
            freeze = fetch()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            sys.stdout.write(f"source injoignable : {type(error).__name__} {getattr(error, 'code', '')}\n")
            return 3
        FREEZE.write_text(json.dumps(freeze, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not FREEZE.exists():
        sys.stdout.write("gel absent : lancer --fetch\n")
        return 3
    freeze = json.loads(FREEZE.read_text(encoding="utf-8"))
    verdict = judge(freeze)
    sys.stdout.write(json.dumps({"criteres": verdict, **freeze["against_published"]}, indent=1) + "\n")
    return 0 if all(verdict.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
