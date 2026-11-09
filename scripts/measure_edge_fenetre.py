"""Phase 0 du lot 8b-3 — la FENÊTRE d'EDGE et le SEUIL DE SAUT, par la mesure.

    python -m scripts.measure_edge_fenetre --out docs/phase0/edge-fenetre-mesure.md

**LECTURE SEULE.** Aucune base, aucune écriture : yfinance en lecture et une
simulation. Rien n'est servi par l'API tant que ce document n'a pas tranché.

## Les deux questions que la Phase 0 du lot 8a a laissées ouvertes

`docs/phase0/fiche-ordre.md` §EDGE a porté l'estimateur d'Ardia, Guidotti &
Kroencke (JFE 2024) et l'a jugé par simulation **sur une fenêtre de 21
séances** : il retrouve l'écart à 6 % près sur longue série, mais la bande
p10-p90 fait ±50 % de l'écart à 0,50 %, et **à 0,10 % la médiane le double**.
Deux choses n'étaient donc pas décidées, et la cellule du lot les nomme :

1. **Quelle fenêtre servir ?** 21 séances est le pas de l'article, pas une
   décision. Une fenêtre plus longue réduit le bruit et vieillit l'estimation.
2. **Quel seuil de saut ?** La fenêtre 2 de TTAN contenait le 2026-09-09
   (ouverture 67,13 après une clôture 81,58, −30 % en une séance) et EDGE a lu
   **5,00 %** d'écart. Un saut d'information n'est pas un écart de cotation.

## Comment elles sont tranchées ici

- **La fenêtre, par simulation à 21, 63 et 252 séances**, mêmes paramètres que
  le lot 8a (prix efficace en marche aléatoire, σ quotidien 2 %, 390
  transactions par séance, chaque transaction au bid ou à l'ask), graine fixée.
  On lit la médiane et la bande p10-p90 de l'estimateur pour quatre écarts
  vrais : **la fenêtre retenue est la plus courte dont la bande reste sous
  ±25 % de l'écart vrai à 0,50 %** — un écart estimé à ±50 % ne distingue pas
  un titre liquide d'un titre qui l'est deux fois moins.
- **Le seuil de saut, sur les séries RÉELLES**, en comparant l'estimation avec
  et sans les séances dont le rendement absolu dépasse un seuil. On cherche le
  seuil qui écarte le témoin TTAN du 2026-09-09 **sans** écarter de séances sur
  les lignes sans saut : un seuil qui mord sur une volatilité ordinaire
  retirerait de la vraie donnée.

Le panel est celui du portefeuille réel, plus le témoin TTAN.
"""

from __future__ import annotations

import argparse
import io
import logging
import sys
import warnings
from typing import Any

import numpy as np

logger = logging.getLogger("measure_edge_fenetre")

warnings.filterwarnings("ignore")

#: Graine de la Phase 0 du lot 8a, reprise pour que les deux tables se
#: comparent ligne à ligne.
SEED = 20261109

#: Le portefeuille réel, plus le témoin du saut.
PANEL = ["RIO.L", "AIXA.DE", "EOG", "VOXR.DE", "CRWD", "NVO", "TTAN"]

WINDOWS = (21, 63, 252)
TRUE_SPREADS = (0.001, 0.005, 0.01, 0.02)

#: Les seuils de rendement absolu quotidien essayés, en log.
JUMP_THRESHOLDS = (0.08, 0.10, 0.12, 0.15, 0.20, 0.25)

#: Le critère de choix de la fenêtre, écrit avant de regarder les nombres.
BAND_CRITERION = 0.25
BAND_AT_SPREAD = 0.005

EXIT_OK = 0
EXIT_NO_DATA = 3


def edge(open_, high, low, close) -> float:
    """EDGE, porté de `eguidotti/bidask` (MIT), signe non retenu.

    Recopié de `scripts/measure_fiche_ordre.py` **volontairement** : une Phase 0
    est une mesure datée, et importer la fonction d'une autre mesure ferait
    changer ce document le jour où l'autre bouge. Le portage servi par l'API,
    lui, n'existera qu'une fois, dans `app/`.
    """
    o = np.log(np.asarray(open_, dtype=float))
    h = np.log(np.asarray(high, dtype=float))
    lo = np.log(np.asarray(low, dtype=float))
    c = np.log(np.asarray(close, dtype=float))
    if len(o) < 3:
        return float("nan")
    m = (h + lo) / 2.0
    h1, l1, c1, m1 = h[:-1], lo[:-1], c[:-1], m[:-1]
    o, h, lo, c, m = o[1:], h[1:], lo[1:], c[1:], m[1:]
    r1, r2, r3, r4, r5 = m - o, o - m1, m - c1, c1 - m1, o - c1
    tau = np.where(
        np.isnan(h) | np.isnan(lo) | np.isnan(c1), np.nan, (h != lo) | (lo != c1)
    )
    po1 = tau * np.where(np.isnan(o) | np.isnan(h), np.nan, o != h)
    po2 = tau * np.where(np.isnan(o) | np.isnan(lo), np.nan, o != lo)
    pc1 = tau * np.where(np.isnan(c1) | np.isnan(h1), np.nan, c1 != h1)
    pc2 = tau * np.where(np.isnan(c1) | np.isnan(l1), np.nan, c1 != l1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        pt = np.nanmean(tau)
        po = np.nanmean(po1) + np.nanmean(po2)
        pc = np.nanmean(pc1) + np.nanmean(pc2)
        if np.nansum(tau) < 2 or po == 0 or pc == 0:
            return float("nan")
        d1 = r1 - np.nanmean(r1) / pt * tau
        d3 = r3 - np.nanmean(r3) / pt * tau
        d5 = r5 - np.nanmean(r5) / pt * tau
        x1 = -4.0 / po * d1 * r2 + -4.0 / pc * d3 * r4
        x2 = -4.0 / po * d1 * r5 + -4.0 / pc * d5 * r4
        e1, e2 = np.nanmean(x1), np.nanmean(x2)
        v1 = np.nanmean(x1**2) - e1**2
        v2 = np.nanmean(x2**2) - e2**2
    vt = v1 + v2
    s2 = (v2 * e1 + v1 * e2) / vt if vt > 0 else (e1 + e2) / 2.0
    return float(np.sqrt(np.abs(s2)))


def _simulate(spread: float, days: int, ticks: int, rng) -> list[np.ndarray]:
    """Le schéma de l'article, identique au lot 8a."""
    steps = rng.normal(0.0, 0.02 / np.sqrt(ticks), size=days * ticks)
    p = np.cumsum(steps)
    side = rng.choice([-1.0, 1.0], size=p.size)
    obs = np.exp(p + side * spread / 2.0).reshape(days, ticks)
    return [obs[:, 0], obs.max(axis=1), obs.min(axis=1), obs[:, -1]]


def measure_windows(draws: int = 200) -> list[dict[str, Any]]:
    """Médiane et bande p10-p90 de l'estimateur, par fenêtre et par écart vrai."""
    rng = np.random.default_rng(SEED)
    rows: list[dict[str, Any]] = []
    for days in WINDOWS:
        for spread in TRUE_SPREADS:
            est = np.array([edge(*_simulate(spread, days, 390, rng)) for _ in range(draws)])
            est = est[~np.isnan(est)]
            if est.size == 0:
                continue
            p10 = float(np.percentile(est, 10))
            p90 = float(np.percentile(est, 90))
            rows.append(
                {
                    "window": days,
                    "true_spread": spread,
                    "median": float(np.median(est)),
                    "p10": p10,
                    "p90": p90,
                    # La demi-largeur de la bande, rapportée à l'écart vrai :
                    # c'est le nombre que le critère de choix regarde.
                    "band_half_width_rel": (p90 - p10) / 2.0 / spread,
                    "draws": int(est.size),
                }
            )
    return rows


def pick_window(rows: list[dict[str, Any]]) -> int | None:
    """La plus courte fenêtre dont la bande tient le critère, écrit d'avance."""
    for days in WINDOWS:
        for r in rows:
            if r["window"] == days and r["true_spread"] == BAND_AT_SPREAD:
                if r["band_half_width_rel"] <= BAND_CRITERION:
                    return days
    return None


def fetch_series(symbols: list[str], period: str = "2y") -> dict[str, Any]:
    """OHLC quotidien, brut de yfinance. Un symbole muet est NOMMÉ, pas omis."""
    import yfinance as yf

    out: dict[str, Any] = {}
    for sym in symbols:
        try:
            frame = yf.Ticker(sym).history(period=period, interval="1d", auto_adjust=False)
        except Exception as exc:  # noqa: BLE001 — on MESURE l'échec
            out[sym] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
            continue
        if frame is None or frame.empty:
            out[sym] = {"error": "aucune séance"}
            continue
        out[sym] = {
            "dates": [d.date().isoformat() for d in frame.index],
            "open": frame["Open"].tolist(),
            "high": frame["High"].tolist(),
            "low": frame["Low"].tolist(),
            "close": frame["Close"].tolist(),
        }
    return out


def measure_jumps(series: dict[str, Any], window: int) -> list[dict[str, Any]]:
    """Effet de l'exclusion des séances à saut, seuil par seuil, par symbole.

    Une séance est écartée quand son rendement de clôture à clôture dépasse le
    seuil en valeur absolue. On compare l'estimation sur la dernière fenêtre
    avec et sans ces séances.
    """
    rows: list[dict[str, Any]] = []
    for sym, data in series.items():
        if "error" in data:
            rows.append({"symbol": sym, "error": data["error"]})
            continue
        close = np.asarray(data["close"], dtype=float)
        logret = np.diff(np.log(close))
        # La dernière fenêtre complète, celle qu'une fiche d'ordre servirait.
        tail = slice(max(0, len(close) - window), len(close))
        cols = [np.asarray(data[k], dtype=float)[tail] for k in ("open", "high", "low", "close")]
        base = edge(*cols)
        worst = float(np.nanmax(np.abs(logret[tail.start : tail.stop - 1]))) if len(logret) else float("nan")
        entry: dict[str, Any] = {
            "symbol": sym,
            "sessions": int(len(close)),
            "edge_window": None if np.isnan(base) else base,
            "worst_abs_logret_in_window": None if np.isnan(worst) else worst,
            "by_threshold": [],
        }
        for thr in JUMP_THRESHOLDS:
            keep = np.ones(len(close), dtype=bool)
            # Un saut vaut pour la séance d'arrivée : c'est elle qui porte le
            # prix disloqué qu'EDGE lit comme un écart.
            keep[1:] = np.abs(logret) <= thr
            kept = [c[keep[tail]] for c in cols]
            dropped = int((~keep[tail]).sum())
            est = edge(*kept) if len(kept[0]) >= 3 else float("nan")
            entry["by_threshold"].append(
                {
                    "threshold": thr,
                    "dropped_sessions": dropped,
                    "edge": None if np.isnan(est) else est,
                }
            )
        rows.append(entry)
    return rows


def render(windows: list[dict[str, Any]], chosen: int | None, jumps: list[dict[str, Any]]) -> str:
    out = io.StringIO()
    w = out.write
    w("# Mesure — la fenêtre d'EDGE et le seuil de saut (lot 8b-3)\n\n")
    w(
        "`python -m scripts.measure_edge_fenetre`, lecture seule. Graine "
        f"`{SEED}`, celle du lot 8a, pour que les deux tables se comparent.\n\n"
    )
    w("## 1. La fenêtre, par simulation\n\n")
    w(
        f"Critère écrit avant la mesure : **la plus courte fenêtre dont la "
        f"demi-bande p10-p90 reste sous {BAND_CRITERION:.0%} de l'écart vrai à "
        f"{BAND_AT_SPREAD:.2%}**.\n\n"
    )
    w("| fenêtre | écart vrai | médiane | p10 | p90 | demi-bande / écart |\n")
    w("|---:|---:|---:|---:|---:|---:|\n")
    for r in windows:
        w(
            f"| {r['window']} | {r['true_spread']:.2%} | {r['median']:.2%} | "
            f"{r['p10']:.2%} | {r['p90']:.2%} | {r['band_half_width_rel']:.0%} |\n"
        )
    w(
        f"\n**Fenêtre retenue : {chosen if chosen else 'aucune ne tient le critère'}**"
        f"{' séances.' if chosen else '.'}\n"
    )
    w("\n## 2. Le seuil de saut, sur les séries réelles\n\n")
    w(
        "Une séance est écartée quand son rendement de clôture à clôture "
        "dépasse le seuil en valeur absolue. `edge` est l'estimation sur la "
        "dernière fenêtre, avec puis sans ces séances.\n\n"
    )
    for e in jumps:
        if "error" in e:
            w(f"- `{e['symbol']}` : **{e['error']}**\n")
            continue
        worst = e["worst_abs_logret_in_window"]
        w(
            f"\n### `{e['symbol']}` — {e['sessions']} séances, "
            f"EDGE sur la fenêtre {e['edge_window']:.2%}"
            if e["edge_window"] is not None
            else f"\n### `{e['symbol']}` — {e['sessions']} séances, EDGE non calculable"
        )
        w(
            f", pire rendement absolu dans la fenêtre "
            f"{worst:.2%}\n\n" if worst is not None else "\n\n"
        )
        w("| seuil | séances écartées | EDGE |\n|---:|---:|---:|\n")
        for t in e["by_threshold"]:
            est = "—" if t["edge"] is None else f"{t['edge']:.2%}"
            w(f"| {t['threshold']:.0%} | {t['dropped_sessions']} | {est} |\n")
    return out.getvalue()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="", help="fichier de trace UTF-8")
    parser.add_argument("--draws", type=int, default=200)
    args = parser.parse_args(argv)

    logger.info("Simulation des fenêtres %s…", WINDOWS)
    windows = measure_windows(args.draws)
    chosen = pick_window(windows)
    logger.info("Fenêtre retenue : %s", chosen)
    logger.info("Séries réelles : %s", ", ".join(PANEL))
    series = fetch_series(PANEL)
    jumps = measure_jumps(series, chosen or WINDOWS[0])

    trace = render(windows, chosen, jumps)
    if args.out:
        io.open(args.out, "w", encoding="utf-8", newline="").write(trace)
        logger.info("Trace écrite dans %s", args.out)
    else:
        sys.stdout.write(trace)
    return EXIT_OK if windows else EXIT_NO_DATA


if __name__ == "__main__":
    sys.exit(main())
