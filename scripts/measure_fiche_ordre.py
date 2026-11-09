"""Phase 0 — lot 8, fiche d'ordre et frais réels XTB.

La cellule du lot dit : « `exchange_calendars` ; estimateur EDGE porté, pas
importé ; blocage "frais > 1 %" sur le coût complet ». La Phase 0 commune
(`docs/phase0/equipe-fonds.md`) n'y a rien mesuré. Quatre questions :

1. `fees`      — ce que le compte réel a VRAIMENT payé par ordre, en euros, et
                 en part du montant de l'ordre. Lu sur les transactions figées
                 dans `docs/phase0/fiche-ordre-transactions.json` (MCP
                 `portfolio_transactions`, 2026-11-09). Chaque ordre est
                 d'abord RAPPROCHÉ : `quantité × prix ± frais` doit retomber
                 sur `net_cash_flow` au centime, sinon l'ordre est écarté et
                 nommé — un frais lu sur une ligne qui ne se recoupe pas
                 n'est pas une mesure.
2. `fx`        — la jambe de change, que la table `transactions` ne porte
                 dans AUCUN champ. Lue en creux : une séance où l'euro sort
                 et le dollar entre (ou l'inverse) donne un taux implicite,
                 comparé au `fx_rate_to_eur` de la même séance. C'est une
                 LECTURE de jambes saisies à la main, pas un tarif.
3. `edge`      — l'estimateur d'Ardia, Guidotti & Kroencke (JFE 2024),
                 porté ici depuis l'implémentation de référence (MIT), sur
                 les OHLC figés dans `docs/phase0/fiche-ordre-ohlc-3mo.json`.
                 Le portage est contrôlé par SIMULATION, graine fixe : un prix
                 efficace en marche aléatoire, coté à un écart CONNU, agrégé
                 en bougies — l'estimateur doit retrouver l'écart. Le code de
                 référence n'est pas exécuté : le garde-fou de la session
                 refuse de lancer du code téléchargé, et c'est sain.
4. `calendars` — ce que `pip install exchange_calendars` ajoute À NOS
                 ÉPINGLES (installation À BLANC), et, si le paquet est
                 importable (`PYTHONPATH` sur un dossier à part, jamais
                 installé pour mesurer), la couverture des places du
                 portefeuille et deux séances témoins.

Sous-mesures positionnelles : `python -m scripts.measure_fiche_ordre fees fx`.
Sans argument, les quatre. `--json CHEMIN` écrit le résultat brut.

NE PAS LANCER `pytest` DANS UN SHELL QUI PORTE `FINTERMINAL_API_KEY`.
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import json
import subprocess
import sys
import tempfile
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
TRANSACTIONS = ROOT / "docs" / "phase0" / "fiche-ordre-transactions.json"
OHLC = ROOT / "docs" / "phase0" / "fiche-ordre-ohlc-3mo.json"

# Le seuil de la cellule du lot : « blocage frais > 1 % ».
FEE_LIMIT = 0.01
SEED = 20261109
# Les places des lignes du portefeuille réel et de la référence du livre
# fictif (ISDW.L), en codes MIC.
VENUES = ["XETR", "XNYS", "XNAS", "XLON", "XTSE"]


def _transactions() -> list[dict[str, Any]]:
    raw = json.loads(TRANSACTIONS.read_text(encoding="utf-8"))
    return [dict(zip(raw["columns"], row)) for row in raw["rows"]]


def measure_fees() -> dict[str, Any]:
    orders, rejected = [], []
    for t in _transactions():
        if t["transaction_type"] not in ("BUY", "SELL"):
            continue
        gross = t["quantity"] * t["unit_price"]
        sign = -1 if t["transaction_type"] == "BUY" else 1
        expected = sign * gross - t["fees"]
        gap = round(expected - t["net_cash_flow"], 4)
        row = {
            "id": t["id"], "date": t["date"], "type": t["transaction_type"],
            "ticker": t["ticker"], "currency": t["currency"],
            "gross": round(gross, 4), "fees": t["fees"],
            "fees_eur": round(t["fees"] * t["fx_rate_to_eur"], 4),
            "gross_eur": round(gross * t["fx_rate_to_eur"], 4),
            "fee_ratio": round(t["fees"] / gross, 6),
            "reconciliation_gap": gap,
        }
        # Un centime d'arrondi de saisie est toléré, pas davantage.
        (orders if abs(gap) <= 0.011 else rejected).append(row)
    paid = [o for o in orders if o["fees"] > 0]
    over = [o for o in orders if o["fee_ratio"] > FEE_LIMIT]
    return {
        "orders": orders,
        "rejected": rejected,
        "n_orders": len(orders),
        "n_paid": len(paid),
        "n_free": len(orders) - len(paid),
        "fees_eur_total": round(sum(o["fees_eur"] for o in orders), 2),
        "gross_eur_total": round(sum(o["gross_eur"] for o in orders), 2),
        "fees_eur_when_paid": sorted({round(o["fees_eur"], 2) for o in paid}),
        "n_over_limit": len(over),
        "over_limit_ids": [o["id"] for o in over],
        "fee_ratio_when_paid": {
            "min": min(o["fee_ratio"] for o in paid),
            "median": float(np.median([o["fee_ratio"] for o in paid])),
            "max": max(o["fee_ratio"] for o in paid),
        },
        # L'ordre au-dessus duquel un frais fixe d'un euro passe sous 1 %.
        "break_even_gross_eur": round(
            float(np.median([o["fees_eur"] for o in paid])) / FEE_LIMIT, 2),
    }


def measure_fx() -> dict[str, Any]:
    days: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    rates: dict[str, float] = {}
    for t in _transactions():
        if t["transaction_type"] not in ("DEPOSIT", "WITHDRAWAL"):
            continue
        sign = 1 if t["transaction_type"] == "DEPOSIT" else -1
        days[t["date"]][t["currency"]] += sign * t["net_cash_flow"]
        if t["currency"] == "USD":
            rates[t["date"]] = t["fx_rate_to_eur"]
    rows = []
    for day, legs in sorted(days.items()):
        eur, usd = round(legs.get("EUR", 0.0), 2), round(legs.get("USD", 0.0), 2)
        if eur == 0 or usd == 0 or (eur > 0) == (usd > 0):
            continue
        implied = abs(eur) / abs(usd)
        ref = rates[day]
        # Côté client : vendre de l'euro pour du dollar coûte quand le taux
        # implicite (€ par $) dépasse la référence ; l'inverse quand il est
        # en dessous.
        cost = (implied / ref - 1) if eur < 0 else (1 - implied / ref)
        rows.append({"date": day, "eur": eur, "usd": usd,
                     "implied_eur_per_usd": round(implied, 6),
                     "fx_rate_to_eur": round(ref, 6),
                     "cost_vs_reference": round(cost, 6)})
    # Au-delà de 5 % d'écart à la référence, ce n'est pas un coût de
    # conversion : c'est que les jambes saisies ne décrivent pas une
    # conversion (virements internes, arrondis de saisie). Mesuré le
    # 2026-11-09 : -68 % et -45 %, deux lectures impossibles.
    for r in rows:
        r["reads_as_conversion"] = abs(r["cost_vs_reference"]) <= 0.05
    readable = [r for r in rows if r["reads_as_conversion"]]
    return {"pairs": rows, "n_days_with_cash_legs": len(days),
            "n_readable_conversions": len(readable),
            "verdict": ("lisible" if readable else
                        "illisible : la table ne porte pas la jambe de change")}


def edge(open_, high, low, close) -> float:
    """EDGE, porté de `eguidotti/bidask` (MIT), signe non retenu.

    Même arithmétique que la référence ; seul le nom du premier argument
    change (`open` masque la fonction intégrée).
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
    tau = np.where(np.isnan(h) | np.isnan(lo) | np.isnan(c1), np.nan,
                   (h != lo) | (lo != c1))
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
        v1 = np.nanmean(x1 ** 2) - e1 ** 2
        v2 = np.nanmean(x2 ** 2) - e2 ** 2
    vt = v1 + v2
    s2 = (v2 * e1 + v1 * e2) / vt if vt > 0 else (e1 + e2) / 2.0
    return float(np.sqrt(np.abs(s2)))


def _windows(rows: list[list[Any]], size: int) -> list[list[list[Any]]]:
    return [rows[i:i + size] for i in range(0, len(rows) - size + 1, size)]


def _simulate(spread: float, days: int, ticks: int, rng: np.random.Generator) -> list[np.ndarray]:
    # Prix efficace en marche aléatoire (σ quotidien 2 %), chaque transaction
    # au bid ou à l'ask avec probabilité 1/2 : le schéma de l'article.
    steps = rng.normal(0.0, 0.02 / np.sqrt(ticks), size=days * ticks)
    p = np.cumsum(steps)
    side = rng.choice([-1.0, 1.0], size=p.size)
    obs = np.exp(p + side * spread / 2.0).reshape(days, ticks)
    return [obs[:, 0], obs.max(axis=1), obs.min(axis=1), obs[:, -1]]


def measure_edge() -> dict[str, Any]:
    raw = json.loads(OHLC.read_text(encoding="utf-8"))
    rng = np.random.default_rng(SEED)
    sim = []
    for spread in (0.001, 0.005, 0.01, 0.02):
        est = [edge(*_simulate(spread, 21, 390, rng)) for _ in range(200)]
        long_ = edge(*_simulate(spread, 2520, 390, rng))
        sim.append({"true_spread": spread,
                    "median_21d": round(float(np.median(est)), 6),
                    "p10_21d": round(float(np.percentile(est, 10)), 6),
                    "p90_21d": round(float(np.percentile(est, 90)), 6),
                    "estimate_2520d": round(long_, 6)})
    out: dict[str, Any] = {"simulation": sim, "by_symbol": {}}
    for sym, rows in raw["series"].items():
        cols = list(zip(*[r[1:] for r in rows]))
        whole = edge(*cols)
        # Fenêtres de 21 séances : le pas mensuel de l'article.
        monthly = [edge(*zip(*[r[1:] for r in w])) for w in _windows(rows, 21)]
        entry = {"n": len(rows), "first": rows[0][0], "last": rows[-1][0],
                 "edge_whole": round(whole, 6),
                 "edge_21d": [None if np.isnan(x) else round(x, 6) for x in monthly]}
        out["by_symbol"][sym] = entry
    return out


def measure_calendars() -> dict[str, Any]:
    out: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.json"
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--dry-run", "-q",
             "--report", str(report), "exchange_calendars"],
            capture_output=True, text=True, timeout=600,
        )
        if proc.returncode != 0:
            out["deps"] = {"error": proc.stderr.strip().splitlines()[-1:]}
        else:
            rows = []
            for item in json.loads(report.read_text())["install"]:
                meta = item["metadata"]
                try:
                    current = md.version(meta["name"])
                except md.PackageNotFoundError:
                    current = None
                rows.append({"name": meta["name"], "version": meta["version"],
                             "already_installed": current,
                             "license": meta.get("license_expression") or meta.get("license")})
            out["deps"] = rows
    try:
        import exchange_calendars as xcals
    except ImportError:
        out["coverage"] = {"skipped": "exchange_calendars non importable"}
        return out
    import pandas as pd
    cov = {}
    for mic in VENUES:
        try:
            cal = xcals.get_calendar(mic)
        except Exception as exc:  # noqa: BLE001 — on nomme l'échec, on ne le tait pas
            cov[mic] = {"error": f"{type(exc).__name__}: {exc}"}
            continue
        cov[mic] = {
            "tz": str(cal.tz),
            "last_session": str(cal.last_session.date()),
            "2026-11-26_open": bool(cal.is_session("2026-11-26")),
            "2026-12-24_open": bool(cal.is_session("2026-12-24")),
            "2026-11-27_close_utc": (str(cal.session_close("2026-11-27"))
                                     if cal.is_session("2026-11-27") else None),
            "early_closes_2026": [str(d.date()) for d in cal.early_closes
                                  if pd.Timestamp("2026-01-01") <= d <= pd.Timestamp("2026-12-31")],
        }
    out["coverage"] = cov
    out["version"] = md.version("exchange_calendars")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("parts", nargs="*", default=["fees", "fx", "edge", "calendars"])
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()
    result: dict[str, Any] = {}
    for part in args.parts:
        if part == "fees":
            result["fees"] = measure_fees()
        elif part == "fx":
            result["fx"] = measure_fx()
        elif part == "edge":
            result["edge"] = measure_edge()
        elif part == "calendars":
            result["calendars"] = measure_calendars()
        else:
            ap.error(f"sous-mesure inconnue : {part}")
    text = json.dumps(result, ensure_ascii=False, indent=1, default=str)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
