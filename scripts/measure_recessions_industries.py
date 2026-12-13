"""Phase 0 — R82-2 : les entrées en récession, industrie par industrie.

Protocole : `docs/phase0/recessions-par-industrie.md`, écrit avant toute lecture (R1 à R7).

    python -m scripts.measure_recessions_industries --fetch   # relit les sources et mesure
    python -m scripts.measure_recessions_industries           # réimprime le gel

Le gel ne porte AUCUN rendement de French (la bibliothèque ne publie qu'un
copyright) : des statistiques calculées ici, les dates, les empreintes des
archives. Rejouer le calcul demande donc `--fetch`, graine fixe.

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import sys
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats

from scripts.measure_historiques_sectoriels import BASE, MISSING, USER_AGENT, first_block, iso

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "recessions-par-industrie-gel.json"
FILES = {
    "12": "12_Industry_Portfolios_CSV.zip",
    "48": "48_Industry_Portfolios_CSV.zip",
    "market": "F-F_Research_Data_Factors_CSV.zip",
}
ESTIMATION = 60
GAP = 7            # l'estimation finit au mois -7
COUNTS = (4, 8, 12)
DRAWS = 2_000
SEED = 82
WINDOWS = ("autour", "six_mois", "entiere")


# --- Calcul ------------------------------------------------------------------


def episodes(flags: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Premier mois et durée de chaque récession entrée dans la série."""
    out = []
    for i in range(1, len(flags)):
        if flags[i][1] == 1 and flags[i - 1][1] == 0:
            stop = i
            while stop < len(flags) and flags[stop][1] == 1:
                stop += 1
            out.append((flags[i][0], stop - i))
    return out


def bounds(window: str, rank: int, duration: int) -> tuple[int, int]:
    """Premier et dernier mois de la fenêtre, bornes comprises."""
    if window == "autour":
        return rank - 1, rank + 1
    return rank, rank + (5 if window == "six_mois" else duration - 1)


def fit(y: np.ndarray, x: np.ndarray, rank: int, skip: np.ndarray | None = None
        ) -> tuple[float, float, float] | None:
    """Constante, bêta et écart-type résiduel sur les 60 mois finissant à -7."""
    stop = rank - GAP + 1
    start = stop - ESTIMATION
    if start < 0:
        return None
    index = np.arange(start, stop)
    if skip is not None:
        index = index[~skip[index]]
    ye, xe = y[index], x[index]
    if np.isnan(ye).any():
        return None
    centred = xe - xe.mean()
    beta = float(centred @ ye / (centred @ centred))
    alpha = float(ye.mean() - beta * xe.mean())
    residual = ye - alpha - beta * xe
    return alpha, beta, math.sqrt(float(residual @ residual) / (len(index) - 2))


def car(y: np.ndarray, x: np.ndarray, rank: int, window: str, duration: int,
        skip: np.ndarray | None = None, adjusted: bool = False) -> float:
    """Cumul des rendements anormaux ; `nan` si la série ne couvre pas."""
    first, last = bounds(window, rank, duration)
    model = fit(y, x, rank, skip)
    if model is None or last >= len(y):
        return float("nan")
    alpha, beta, _ = (0.0, 1.0, 0.0) if adjusted else model
    return float((y[first:last + 1] - alpha - beta * x[first:last + 1]).sum())


def student(cars: np.ndarray) -> np.ndarray:
    """t de Student le long du dernier axe."""
    n = cars.shape[-1]
    return cars.mean(axis=-1) / (cars.std(axis=-1, ddof=1) / math.sqrt(n))


def threshold(count: int) -> float:
    return float(stats.t.ppf(0.975, count - 1))


def measure(industries: dict[str, np.ndarray], x: np.ndarray, months: list[str],
            flags: dict[str, int], events: list[tuple[str, int]]) -> dict[str, Any]:
    recession = np.array([flags[m] == 1 for m in months])
    position = {m: i for i, m in enumerate(months)}
    ranks = [(position[m], d) for m, d in events if m in position and position[m] >= ESTIMATION + GAP - 1]
    names = list(industries)
    durations = [d for _, d in ranks]
    longest = max(durations)
    # Mois ordinaires : ni récession, ni les six mois qui la précèdent, fenêtre entière comprise.
    ordinary = [r for r in range(ESTIMATION + GAP - 1, len(months) - longest)
                if not recession[r - 1:r + max(longest, 7)].any()]

    # R3
    ratios = [fit(y, x, r, recession)[2] / fit(y, x, r)[2]
              for y in industries.values() for r, _ in ranks if recession[r - GAP + 1 - ESTIMATION:r - GAP + 1].any()]
    contamination = float(np.median(ratios))
    skip = recession if contamination < 0.95 else None

    out: dict[str, Any] = {
        "events": [[months[r], d] for r, d in ranks], "ordinary_months": len(ordinary),
        "contamination": round(contamination, 4), "contaminated_fits": len(ratios),
        "recession_months_excluded": skip is not None, "windows": {}}
    rng = np.random.default_rng(SEED)
    critical = threshold(len(ranks))
    for window in WINDOWS:
        # Une durée par colonne : le cumul d'un mois ordinaire dépend de la durée tirée.
        lengths = sorted(set(durations)) if window == "entiere" else [durations[0]]
        table = {d: np.array([[car(y, x, r, window, d, skip) for r in ordinary]
                              for y in industries.values()]) for d in lengths}
        plain = {d: np.array([[car(y, x, r, window, d, adjusted=True) for r in ordinary]
                              for y in industries.values()]) for d in lengths}
        middle = lengths[len(lengths) // 2]
        centred = {d: v - v.mean(axis=1, keepdims=True) for d, v in table.items()}

        def draw(source: dict[int, np.ndarray], count: int) -> np.ndarray:
            """Un jeu de dates communes à toutes les industries."""
            picks = rng.choice(len(ordinary), size=count, replace=False)
            sizes = [durations[0]] * count if window != "entiere" else rng.choice(durations, count)
            return np.stack([source[int(d)][:, p] for d, p in zip(sizes, picks)], axis=1)

        alarms = {}
        for count in COUNTS:
            hits = np.mean([np.abs(student(draw(centred, count))) > threshold(count)
                            for _ in range(DRAWS)], axis=0)
            alarms[count] = {"panel": round(float(hits.mean()), 4), "worst": round(float(hits.max()), 4)}

        cars = np.array([[car(y, x, r, window, d, skip) for r, d in ranks] for y in industries.values()])
        t = student(cars)
        observed = int((np.abs(t) > critical).sum())
        placebo = np.array([(np.abs(student(draw(table, len(ranks)))) > critical).sum()
                            for _ in range(DRAWS)])
        raw = np.array([[(y[slice(*_open(window, r, d))] - x[slice(*_open(window, r, d))]).sum()
                         for r, d in ranks] for y in industries.values()])
        rows = {}
        for i, name in enumerate(names):
            row: dict[str, Any] = {
                "mean_pct": round(float(cars[i].mean()), 2),
                "standard_error_pct": round(float(cars[i].std(ddof=1) / math.sqrt(len(ranks))), 2),
                "t": round(float(t[i]), 2),
                "same_sign": int((np.sign(cars[i]) == np.sign(cars[i].mean())).sum()),
                "minus_market_pct": round(float(raw[i].mean()), 2),
            }
            if abs(t[i]) > critical:
                row["lost_without"] = [
                    months[ranks[k][0]] for k in range(len(ranks))
                    if abs(student(np.delete(cars[i], k))) <= threshold(len(ranks) - 1)]
            rows[name] = row
        out["windows"][window] = {
            "spread_model_pct": round(float(np.median(table[middle].std(axis=1, ddof=1))), 3),
            "spread_minus_market_pct": round(float(np.median(plain[middle].std(axis=1, ddof=1))), 3),
            "false_alarm": alarms,
            "beyond_threshold": observed,
            "chance_mean": round(float(placebo.mean()), 2),
            "chance_at_least_as_many": round(float((placebo >= observed).mean()), 4),
            "industries": rows,
        }
    return out


def _open(window: str, rank: int, duration: int) -> tuple[int, int]:
    first, last = bounds(window, rank, duration)
    return first, last + 1


def report(frozen: dict[str, Any]) -> list[str]:
    m = frozen["measure"]
    lines = [f"lu le {frozen['read_at']}, rendements jusqu'a {frozen['last_month']}",
             f"R1: 12 industries, {len(m['events'])} entrees : "
             + ", ".join(f"{a} ({d} mois)" for a, d in m["events"]),
             f"R1: 48 industries, entrees utilisables {frozen['usable_48']}",
             f"R3: sigma sans / avec recessions, mediane {m['contamination']} sur "
             f"{m['contaminated_fits']} ajustements ; retirees : {m['recession_months_excluded']}",
             f"mois ordinaires : {m['ordinary_months']}"]
    for window, w in m["windows"].items():
        lines.append(f"--- {window}")
        lines.append(f"R2: modele {w['spread_model_pct']} %, marche retranche {w['spread_minus_market_pct']} %")
        lines.append("R4: " + ", ".join(
            f"n={n} panel {a['panel']:.1%} pire {a['worst']:.1%}" for n, a in w["false_alarm"].items()))
        lines.append(f"R5: {w['beyond_threshold']} industries au-dela du seuil, hasard {w['chance_mean']} "
                     f"en moyenne, autant ou plus dans {w['chance_at_least_as_many']:.1%} des tirages")
        for name, r in w["industries"].items():
            lines.append(f"  {name}: {r['mean_pct']:+.2f} +- {r['standard_error_pct']} (t {r['t']}), "
                         f"meme signe {r['same_sign']}, moins marche {r['minus_market_pct']:+.2f}"
                         + (f" ; R6 perdu sans {r['lost_without']}" if "lost_without" in r else ""))
    return lines


# --- Lecture des sources --------------------------------------------------------


def archive(name: str) -> tuple[list[str], list[tuple[str, list[float]]], dict[str, Any]]:
    request = urllib.request.Request(f"{BASE}/{name}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read()
    with zipfile.ZipFile(io.BytesIO(body)) as content:
        text = content.read(content.namelist()[0]).decode("latin-1")
    columns, rows = first_block(text)
    return columns, rows, {
        "file": name, "sha256": hashlib.sha256(body).hexdigest(),
        "preamble": text.splitlines()[0].strip(),
        "copyright": next((l.strip() for l in text.splitlines() if "opyright" in l), None)}


def fetch() -> dict[str, Any]:
    from curl_cffi import requests

    response = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=USREC",
                            impersonate="chrome124", timeout=60)
    if response.status_code != 200:
        raise ValueError(f"FRED {response.status_code}")
    flags = [(r[0][:7], int(r[1])) for r in list(csv.reader(io.StringIO(response.text)))[1:]]
    events = episodes(flags)

    columns, rows, about = archive(FILES["market"])
    market = {iso(d): v[columns.index("Mkt-RF")] + v[columns.index("RF")] for d, v in rows}
    sources = [about]
    tables = {}
    for size in ("12", "48"):
        columns, rows, about = archive(FILES[size])
        sources.append(about)
        months = [iso(d) for d, _ in rows]
        values = np.array([v for _, v in rows], dtype=float)
        values[np.isin(values, MISSING)] = np.nan
        tables[size] = (months, {c: values[:, i] for i, c in enumerate(columns)})
    months, industries = tables["12"]
    if sorted(market) != months or tables["48"][0] != months:
        raise ValueError("mois différents entre les fichiers")
    known = dict(flags)
    if months[-1] not in known:
        raise ValueError("USREC plus court que les rendements")
    x = np.array([market[m] for m in months])
    position = {m: i for i, m in enumerate(months)}
    usable = {
        name: sum(not math.isnan(car(y, x, position[m], "entiere", d))
                  for m, d in events if m in position)
        for name, y in tables["48"][1].items()}
    return {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "last_month": months[-1], "sources": sources,
        "all_entries": len(events), "usable_48": usable,
        "measure": measure(industries, x, months, known, events),
    }


def main() -> int:
    if "--fetch" in sys.argv:
        try:
            frozen = fetch()
        except Exception as error:  # source muette : rien n'est écrit
            sys.stderr.write(f"source muette ({type(error).__name__}: {error})\n".encode(
                "ascii", "replace").decode())
            return 3
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stderr.write("gel absent\n")
        return 3
    lines = report(json.loads(FROZEN.read_text(encoding="utf-8")))
    sys.stdout.write("\n".join(lines).encode("ascii", "replace").decode() + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
