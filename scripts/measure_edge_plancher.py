"""Phase 0 de D232 — le plancher de l'écart estimé, sur une volatilité variable.

    python -m scripts.measure_edge_plancher --fetch     # relit Yahoo, fige les fenêtres
    python -m scripts.measure_edge_plancher             # premier protocole (5 min)
    python -m scripts.measure_edge_plancher --second    # second protocole
    python -m scripts.measure_edge_plancher --third     # troisième, celui qui tranche

**LECTURE SEULE** : yfinance et une simulation, aucune base. Le protocole, les
trois règles et les critères sont dans `docs/phase0/edge-plancher.md`, commités
avant la première lecture ; ce script les applique et ne les choisit pas.

Le gel (`docs/phase0/edge-plancher-gel.json`) porte, par fenêtre réelle, les
trois nombres dont les règles ont besoin, pas les cours.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import sys
import warnings
from typing import Any

import numpy as np

logger = logging.getLogger("measure_edge_plancher")

GEL = "docs/phase0/edge-plancher-gel.json"
TRACE = "docs/phase0/edge-plancher-mesure.md"
TRACE_2 = "docs/phase0/edge-plancher-mesure-2.md"
TRACE_3 = "docs/phase0/edge-plancher-mesure-3.md"

SEED_TUNE = 20261220
SEED_JUDGE = 20261221
SEED_SECOND = 20261222
SEED_THIRD = 20261223
DRAWS = 1000
DAYS = 252
TICKS = 390

SCHEMES = ("S0", "S1", "S2")
SIGMAS = (0.01, 0.02, 0.04)
SPREADS = (0.0, 0.0002, 0.001, 0.003, 0.005, 0.01, 0.02)
NULL_SPREADS = (0.0, 0.0002)

PANEL_TUNE = ("SPY QQQ IWM AAPL MSFT NVDA AMZN GOOGL JPM XOM JNJ PG KO BAC WMT INTC").split()
PANEL_JUDGE = ("IVV VOO DIA TLT GLD META TSLA V MA HD UNH PFE CSCO MRK CVX DIS").split()
PANEL_SECOND = ("AVGO LLY COST NFLX AMD CRM ORCL ABBV MCD TXN QCOM CAT LOW UNP XLK XLF").split()
PANEL_THIRD = ("PEP TMO ABT LIN HON AMGN IBM GE AXP GS MS VZ SCHW DE XLE XLV").split()

#: Second protocole : la constante est figée, pas réglée de nouveau.
Z_SECOND = 2.2
SCHEMES_SECOND = ("S1", "S2", "S3")

GRIDS = {
    "A": np.round(np.arange(0.001, 0.0301, 0.0001), 4),
    "B": np.round(np.arange(0.05, 1.001, 0.005), 3),
    "C": np.round(np.arange(0.5, 6.01, 0.05), 2),
}

EXIT_OK, EXIT_NO_DATA = 0, 3


def edge_square(o, h, lo, c) -> tuple[float, float]:
    """Le carré SIGNÉ d'EDGE et son erreur type.

    Recopié, comme les deux Phases 0 d'avant : une mesure datée ne doit pas
    changer le jour où `app/` bouge.
    """
    o, h, lo, c = (np.log(np.asarray(x, dtype=float)) for x in (o, h, lo, c))
    m = (h + lo) / 2.0
    h1, l1, c1, m1 = h[:-1], lo[:-1], c[:-1], m[:-1]
    o, h, lo, c, m = o[1:], h[1:], lo[1:], c[1:], m[1:]
    r1, r2, r3, r4, r5 = m - o, o - m1, m - c1, c1 - m1, o - c1
    tau = ((h != lo) | (lo != c1)).astype(float)
    pt = tau.mean()
    po = (tau * (o != h)).mean() + (tau * (o != lo)).mean()
    pc = (tau * (c1 != h1)).mean() + (tau * (c1 != l1)).mean()
    if tau.sum() < 2 or po == 0 or pc == 0:
        return float("nan"), float("nan")
    d1 = r1 - r1.mean() / pt * tau
    d3 = r3 - r3.mean() / pt * tau
    d5 = r5 - r5.mean() / pt * tau
    x1 = -4.0 / po * d1 * r2 + -4.0 / pc * d3 * r4
    x2 = -4.0 / po * d1 * r5 + -4.0 / pc * d5 * r4
    v1, v2 = x1.var(), x2.var()
    vt = v1 + v2
    w1 = v2 / vt if vt > 0 else 0.5
    x = w1 * x1 + (1.0 - w1) * x2
    return float(x.mean()), float(x.std(ddof=1) / np.sqrt(x.size))


def stats(o, h, lo, c) -> tuple[float, float, float]:
    """(carré signé, erreur type, σ de clôture à clôture) d'une fenêtre."""
    s2, se = edge_square(o, h, lo, c)
    return s2, se, float(np.diff(np.log(np.asarray(c, dtype=float))).std(ddof=1))


def simulate(scheme: str, sigma: float, rng) -> tuple[np.ndarray, np.ndarray]:
    """Le prix efficace (séances × transactions) et le côté de chaque transaction."""
    if scheme == "S0":
        day_sigma, night = np.full(DAYS, sigma), np.zeros(DAYS)
        intraday = day_sigma
    else:
        phi, sd = 0.97, (0.7 if scheme == "S3" else 0.5)
        logs = np.empty(DAYS)
        logs[0] = rng.normal(0.0, sd)
        shocks = rng.normal(0.0, sd * np.sqrt(1 - phi**2), size=DAYS)
        for t in range(1, DAYS):
            logs[t] = phi * logs[t - 1] + shocks[t]
        # Recentré pour que la variance moyenne reste sigma² : sans ce terme, la
        # case « 2 % » en simulerait une plus volatile.
        day_sigma = sigma * np.exp(logs - sd**2)
        intraday = day_sigma * np.sqrt(0.75)
        night = day_sigma * 0.5 * rng.normal(size=DAYS)
        if scheme in ("S2", "S3"):
            when = rng.choice(DAYS, size=4, replace=False)
            night[when] += rng.choice([-1.0, 1.0], size=4) * 5.0 * day_sigma[when]
    steps = rng.normal(size=(DAYS, TICKS)) * (intraday / np.sqrt(TICKS))[:, None]
    steps[:, 0] += night
    price = np.cumsum(steps.ravel()).reshape(DAYS, TICKS)
    return price, rng.choice([-1.0, 1.0], size=(DAYS, TICKS))


def run_simulation(seed: int, draws: int) -> dict[tuple[str, float, float], np.ndarray]:
    """Par case, un tableau (tirages × 3) de `stats`. Le même chemin sert aux
    sept écarts vrais."""
    rng = np.random.default_rng(seed)
    out: dict[tuple[str, float, float], np.ndarray] = {}
    for scheme in SCHEMES:
        for sigma in SIGMAS:
            cells: dict[float, list] = {s: [] for s in SPREADS}
            for _ in range(draws):
                price, side = simulate(scheme, sigma, rng)
                for s in SPREADS:
                    obs = np.exp(price + side * s / 2.0)
                    cells[s].append(stats(obs[:, 0], obs.max(1), obs.min(1), obs[:, -1]))
            for s in SPREADS:
                out[(scheme, sigma, s)] = np.asarray(cells[s])
            logger.info("graine %s %s sigma %s", seed, scheme, sigma)
    return out


def served(rule: str, k: float, arr: np.ndarray) -> np.ndarray:
    """Masque des fenêtres servies par la règle à cette constante."""
    s2, se, sigma = arr[:, 0], arr[:, 1], arr[:, 2]
    est = np.sqrt(np.maximum(s2, 0.0))
    positive = s2 > 0
    if rule == "A":
        return positive & (est >= k)
    if rule == "B":
        return positive & (est >= k * sigma)
    return positive & (s2 >= k * se)


def tune(rule: str, sim, real: np.ndarray) -> float | None:
    for k in GRIDS[rule]:
        worst = max(served(rule, k, sim[(sc, sg, s)]).mean()
                    for sc in SCHEMES for sg in SIGMAS for s in NULL_SPREADS)
        if worst <= 0.04 and served(rule, k, real).mean() <= 0.08:
            return float(k)
    return None


def judge(rule: str, k: float, sim, real: np.ndarray) -> dict[str, Any]:
    def rate(sc, sg, s):
        return float(served(rule, k, sim[(sc, sg, s)]).mean())

    def off(s):
        arr = sim[("S1", 0.02, s)]
        est = np.sqrt(arr[served(rule, k, arr), 0])
        return float((np.abs(est / s - 1.0) > 0.5).mean()) if est.size else None

    c1 = max(rate(sc, sg, s) for sc in SCHEMES for sg in SIGMAS for s in NULL_SPREADS)
    at1, at05 = rate("S1", 0.02, 0.01), rate("S1", 0.02, 0.005)
    c3 = [off(s) for s in (0.005, 0.01, 0.02)]
    c4 = float(served(rule, k, real).mean())
    return {
        "k": k, "c1": c1, "c2_at_1pct": at1, "c2_at_0_5pct": at05, "c3": c3, "c4": c4,
        "power": float(np.mean([rate("S1", sg, 0.005) for sg in SIGMAS])),
        "passes": bool(c1 <= 0.05 and at1 >= 0.90 and at05 >= 0.50
                       and all(x is not None and x <= 0.10 for x in c3) and c4 <= 0.10),
    }


def fetch(panel: list[str]) -> dict[str, Any]:
    import yfinance as yf

    out: dict[str, Any] = {}
    for sym in panel:
        frame = yf.Ticker(sym).history(period="10y", interval="1d", auto_adjust=False)
        if frame is None or frame.empty:
            out[sym] = {"error": "aucune séance"}
            continue
        frame = frame[["Open", "High", "Low", "Close"]].dropna()
        rows = []
        # À reculons depuis la dernière séance : la fenêtre la plus récente est
        # celle que la fiche d'ordre servirait.
        for end in range(len(frame), DAYS - 1, -DAYS):
            w = frame.iloc[end - DAYS:end]
            s2, se, sigma = stats(*(w[c].to_numpy() for c in ("Open", "High", "Low", "Close")))
            rows.append({"from": w.index[0].date().isoformat(), "to": w.index[-1].date().isoformat(),
                         "s2": s2, "se": se, "sigma": sigma})
        out[sym] = {"windows": rows}
        logger.info("%s : %s fenêtres", sym, len(rows))
    return out


def windows_of(gel: dict[str, Any], panel: list[str]) -> np.ndarray:
    return np.asarray([[w["s2"], w["se"], w["sigma"]]
                       for sym in panel for w in gel[sym].get("windows", [])])


def band_rows(sim, rule: str, k: float) -> list[str]:
    """La bande de l'estimateur sous `S1` à 2 %, sur les nombres SERVIS."""
    out = []
    for s in SPREADS[2:]:
        arr = sim[("S1", 0.02, s)]
        mask = served(rule, k, arr)
        est = np.sqrt(arr[mask, 0])
        if est.size < 30:
            out.append(f"| {s:.2%} | {mask.mean():.0%} | trop peu servis | | |")
            continue
        p10, p50, p90 = np.percentile(est, (10, 50, 90))
        out.append(f"| {s:.2%} | {mask.mean():.0%} | {p50:.3%} | {p10:.3%} | {p90:.3%} |")
    return out


def _cell(job: tuple[int, int, str, float, int]) -> tuple[str, float, dict[float, np.ndarray]]:
    seed, index, scheme, sigma, draws = job
    rng = np.random.default_rng([seed, index])
    cells: dict[float, list] = {s: [] for s in SPREADS}
    for _ in range(draws):
        price, side = simulate(scheme, sigma, rng)
        for s in SPREADS:
            obs = np.exp(price + side * s / 2.0)
            cells[s].append(stats(obs[:, 0], obs.max(1), obs.min(1), obs[:, -1]))
    return scheme, sigma, {s: np.asarray(v) for s, v in cells.items()}


def simulate_parallel(seed: int, draws: int) -> dict[tuple[str, float, float], np.ndarray]:
    from concurrent.futures import ProcessPoolExecutor

    jobs = [(seed, i, sc, sg, draws) for i, (sc, sg) in
            enumerate((sc, sg) for sc in SCHEMES_SECOND for sg in SIGMAS)]
    sim: dict[tuple[str, float, float], np.ndarray] = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for scheme, sigma, cells in pool.map(_cell, jobs):
            for s, arr in cells.items():
                sim[(scheme, sigma, s)] = arr
    return sim


def wrong(arr: np.ndarray, s: float, z: float) -> float:
    """Part des fenêtres qui reçoivent un nombre faux (défini au § 3)."""
    mask = served("C", z, arr)
    if s in NULL_SPREADS:
        return float(mask.mean())
    est = np.sqrt(np.maximum(arr[:, 0], 0.0))
    return float((mask & (np.abs(est / s - 1.0) > 0.5)).mean())


def second(gel: dict[str, Any], draws: int) -> int:
    """Le second protocole : une règle figée, trois critères, des données neuves."""
    return verdict(simulate_parallel(SEED_SECOND, draws), windows_of(gel, PANEL_SECOND),
                   Z_SECOND, draws, "second", TRACE_2)


def third(gel: dict[str, Any], draws: int) -> int:
    """Mêmes critères, constante réglée sur ce qui est déjà lu, données neuves."""
    sim = simulate_parallel(SEED_SECOND, draws)
    read = windows_of(gel, PANEL_TUNE + PANEL_JUDGE + PANEL_SECOND)
    for z in GRIDS["C"]:
        if max(wrong(arr, key[2], z) for key, arr in sim.items()) <= 0.04 \
                and served("C", z, read).mean() <= 0.08:
            break
    else:
        logger.error("aucune constante de la grille ne tient")
        return EXIT_OK
    logger.info("constante reglee : %s", z)
    return verdict(simulate_parallel(SEED_THIRD, draws), windows_of(gel, PANEL_THIRD),
                   float(z), draws, "troisième", TRACE_3)


def verdict(sim, real: np.ndarray, z: float, draws: int, name: str, trace: str) -> int:
    if not len(real):
        logger.error("panel reel vide")
        return EXIT_NO_DATA
    lines = ["# Mesure — le plancher de l'écart estimé, " + name + " protocole (D232)", "",
             "Écrit par `scripts/measure_edge_plancher.py` ; protocole et "
             f"lecture : `docs/phase0/edge-plancher.md`. Règle C, z = {z}, {draws} tirages "
             f"par case, {len(real)} fenêtres réelles.", "",
             "Par case : part servie, puis part qui reçoit un nombre FAUX.", "",
             "| schéma | σ | " + " | ".join(f"{s:.2%}" for s in SPREADS) + " |",
             "|---|---:|" + "---:|" * len(SPREADS)]
    worst = 0.0
    for sc in SCHEMES_SECOND:
        for sg in SIGMAS:
            row = []
            for s in SPREADS:
                arr = sim[(sc, sg, s)]
                w = wrong(arr, s, z)
                worst = max(worst, w)
                row.append(f"{served('C', z, arr).mean():.0%}, {w:.1%}")
            lines.append(f"| {sc} | {sg:.0%} | " + " | ".join(row) + " |")
    g2 = float(served("C", z, real).mean())
    g3 = [float(served("C", z, sim[("S1", x, x)]).mean()) for x in (0.01, 0.02)]
    old = float((np.sqrt(np.abs(real[:, 0])) >= 0.002).mean())
    ok = worst <= 0.05 and g2 <= 0.10 and min(g3) >= 0.90
    lines += ["", f"- G1, pire case : {worst:.1%} (5 % au plus) ;",
              f"- G2, fenêtres réelles servies : {g2:.1%} (10 % au plus), contre {old:.0%} "
              "avec la règle d'aujourd'hui ;",
              f"- G3 : {g3[0]:.0%} et {g3[1]:.0%} (90 % au moins).", "",
              f"**{'Les trois critères tiennent' if ok else 'La règle est refusée'}.**", "",
              "## La bande servie à côté du nombre (`S1`, nombres servis seulement)", "",
              "| σ | écart vrai | nombres | médiane | p10 | p90 |", "|---:|---:|---:|---:|---:|---:|"]
    for sg in SIGMAS:
        for s in SPREADS[2:]:
            arr = sim[("S1", sg, s)]
            est = np.sqrt(arr[served("C", z, arr), 0])
            if est.size >= 100:
                p10, p50, p90 = np.percentile(est, (10, 50, 90))
                lines.append(f"| {sg:.0%} | {s:.2%} | {est.size} | {p50:.4f} | {p10:.4f} | {p90:.4f} |")
    with io.open(trace, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    logger.info("G1 %.3f G2 %.3f G3 %s : %s", worst, g2, g3, "passe" if ok else "refuse")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    warnings.filterwarnings("ignore")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--third", action="store_true")
    parser.add_argument("--draws", type=int, default=DRAWS)
    args = parser.parse_args(argv)

    gel: dict[str, Any] = {}
    if args.fetch:
        # Chaque protocole ne lit QUE ses titres ; ceux de l'autre restent au gel.
        if args.second or args.third:
            with io.open(GEL, encoding="utf-8") as fh:
                gel = json.load(fh)
        gel.update(fetch(PANEL_THIRD if args.third else PANEL_SECOND if args.second
                         else PANEL_TUNE + PANEL_JUDGE))
        with io.open(GEL, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(gel, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
    with io.open(GEL, encoding="utf-8") as fh:
        gel = json.load(fh)
    if args.second:
        return second(gel, args.draws)
    if args.third:
        return third(gel, args.draws)
    real_tune, real_judge = windows_of(gel, PANEL_TUNE), windows_of(gel, PANEL_JUDGE)
    if not len(real_tune) or not len(real_judge):
        logger.error("panel reel vide")
        return EXIT_NO_DATA

    sim_tune = run_simulation(SEED_TUNE, args.draws)
    constants = {r: tune(r, sim_tune, real_tune) for r in GRIDS}
    sim_judge = run_simulation(SEED_JUDGE, args.draws)

    lines = ["# Mesure — le plancher de l'écart estimé (D232)", "",
             "Écrit par `python -m scripts.measure_edge_plancher` ; protocole et lecture : "
             "`docs/phase0/edge-plancher.md`.", "",
             f"Fenêtres réelles : {len(real_tune)} de réglage, {len(real_judge)} de jugement. "
             f"{args.draws} tirages par case.", ""]

    def today(arr):
        return float((np.sqrt(np.abs(arr[:, 0])) >= 0.002).mean())

    lines += ["## La règle d'aujourd'hui (0,20 % fixe, valeur absolue)", "",
              f"- fenêtres réelles servies : réglage {today(real_tune):.0%}, jugement {today(real_judge):.0%} ;"]
    for sc in SCHEMES:
        cells = ", ".join(f"σ {sg:.0%} : {today(sim_judge[(sc, sg, 0.0002)]):.0%}" for sg in SIGMAS)
        lines.append(f"- `{sc}`, écart vrai 0,02 %, servies : {cells} ;")
    lines += ["", "## Les trois règles, jugées", "",
              "| règle | constante | C1 pire case | C2 à 1 % | C2 à 0,5 % | C3 (0,5 / 1 / 2 %) | C4 réel | servies à 0,5 %, trois σ | passe |",
              "|---|---:|---:|---:|---:|---|---:|---:|---|"]
    verdicts = {}
    for rule, k in constants.items():
        if k is None:
            lines.append(f"| {rule} | aucune de la grille | | | | | | | non |")
            continue
        v = verdicts[rule] = judge(rule, k, sim_judge, real_judge)
        c3 = " / ".join("—" if x is None else f"{x:.1%}" for x in v["c3"])
        lines.append(f"| {rule} | {k:g} | {v['c1']:.1%} | {v['c2_at_1pct']:.1%} | {v['c2_at_0_5pct']:.1%} | "
                     f"{c3} | {v['c4']:.1%} | {v['power']:.1%} | {'oui' if v['passes'] else 'non'} |")
    passing = [r for r, v in verdicts.items() if v["passes"]]
    chosen = max(passing, key=lambda r: verdicts[r]["power"]) if passing else None
    lines += ["", f"**Règle retenue : {chosen or 'aucune'}.**", ""]
    for rule, k in constants.items():
        if k is None:
            continue
        lines += [f"## Règle {rule} : ce qu'elle sert sous `S1` à σ 2 %", "",
                  "| écart vrai | servies | médiane | p10 | p90 |", "|---:|---:|---:|---:|---:|",
                  *band_rows(sim_judge, rule, k), ""]
        lines += ["Part servie à 0,5 % et 1 % d'écart vrai, par σ : " + " ; ".join(
            f"σ {sg:.0%} : {served(rule, k, sim_judge[('S1', sg, 0.005)]).mean():.0%} et "
            f"{served(rule, k, sim_judge[('S1', sg, 0.01)]).mean():.0%}" for sg in SIGMAS) + ".", ""]
    with io.open(TRACE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines).rstrip() + "\n")
    logger.info("trace ecrite, regle retenue : %s", chosen)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
