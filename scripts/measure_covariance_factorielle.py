"""Phase 0 — lot 14-0 : la covariance factorielle B·F·Bᵀ + D contre la VaR du lot 5.

Protocole : `docs/phase0/covariance-factorielle.md`, écrit avant toute lecture
des résultats (critères K1 à K3 et règle de décision).

    python -m scripts.measure_covariance_factorielle --fetch   # relit les sources
    python -m scripts.measure_covariance_factorielle           # rejoue sur le gel

`--fetch` relit les quatre fichiers quotidiens French de R49 et les clôtures
ajustées des cinq sous-jacents, puis écrit `docs/phase0/covariance-factorielle-gel.json`.
Le calcul ne lit QUE le gel. Sortie : `docs/phase0/covariance-factorielle.json`.

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from scripts import measure_fama_french_expositions as r49

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "covariance-factorielle-gel.json"
OUT = ROOT / "docs" / "phase0" / "covariance-factorielle.json"

# Poids de `portfolio_risk` (MCP, as_of 2026-11-30, bloc USD, clôture) ; AIXA et
# AIXA.DE réunies : même sous-jacent, `lines_sharing_a_quote_ticker`.
WEIGHTS_AS_OF = "2026-11-30"
WEIGHTS = {
    "TMDX": 0.28178422332965397,
    "TTAN": 0.24806933481059257,
    "AIXA.DE": 0.08900404698370012 + 0.08888312060927998,
    "EOG": 0.16903142011403555,
    "RIO": 0.12322785415273778,
}
# VaR du lot 5 servie au même jour (MCP `portfolio_risk`, bloc USD, 481 séances).
LOT5 = {"as_of": "2026-11-30", "var95_historique_pct": 2.5372989438620133,
        "var95_parametrique_pct": 3.063001044787627, "controle_exceptions": 15, "controle_jours": 292}

WINDOW = 189  # fenêtre du contrôle après coup du lot 5
Z95 = 1.6448536269514722
SEUILS = {"K1_kupiec_p_min": 0.05, "K2_ecart_familles_max": 0.10, "K3_ecart_empirique_min": 0.10}


def fetch() -> int:
    gel: dict[str, Any] = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           "weights_as_of": WEIGHTS_AS_OF, "weights": WEIGHTS, "factors": {}, "prices": {}}
    for key, name in r49.FILES.items():
        req = urllib.request.Request(f"{r49.BASE}/{name}", headers={"User-Agent": r49.USER_AGENT})
        try:
            raw = urllib.request.urlopen(req, timeout=60).read()
        except Exception as exc:  # source muette : rien d'écrit
            sys.stdout.write(f"source muette {name}: {exc!r}\n")
            return 3
        rows = r49._parse_french(raw)
        dates = sorted(rows)
        gel["factors"][key] = {"file": name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                               "first_date": dates[0], "last_date": dates[-1], "rows_total": len(rows),
                               "rows": {d: rows[d] for d in dates if d >= r49.FACTORS_FROM}}
        time.sleep(r49.PAUSE_SECONDS)

    import yfinance as yf  # même source et même règle d'ajustement que le dépôt

    px = yf.download(list(WEIGHTS) + ["EURUSD=X"], start=r49.PRICES_FROM, auto_adjust=True, progress=False)["Close"]
    if px.empty or any(c not in px.columns or px[c].dropna().empty for c in list(WEIGHTS) + ["EURUSD=X"]):
        sys.stdout.write("source muette: yfinance\n")
        return 3
    for col in px.columns:
        s = px[col].dropna()
        gel["prices"][col] = {d.strftime("%Y-%m-%d"): round(float(v), 6) for d, v in s.items()}
    FROZEN.write_text(json.dumps(gel, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    sys.stdout.write(f"gel ecrit: {FROZEN.name}\n")
    return 0


def _line_returns(prices: dict[str, dict[str, float]]) -> tuple[list[str], list[tuple[str, np.ndarray]]]:
    """Rendements USD par titre sur les séances communes : [(date b, vecteur)], avec a."""
    fx = prices["EURUSD=X"]
    fx_dates = sorted(fx)
    usd: dict[str, dict[str, float]] = {}
    for t in WEIGHTS:
        s = prices[t]
        if t.endswith(".DE"):  # même conversion que R49 : report avant du dernier cours connu
            conv, j, last = {}, 0, None
            for d in sorted(s):
                while j < len(fx_dates) and fx_dates[j] <= d:
                    last = fx[fx_dates[j]]
                    j += 1
                if last is not None:
                    conv[d] = s[d] * last
            s = conv
        usd[t] = s
    common = sorted(set.intersection(*(set(v) for v in usd.values())))
    out = [(a, b, np.array([usd[t][b] / usd[t][a] - 1 for t in WEIGHTS])) for a, b in zip(common, common[1:])]
    return list(WEIGHTS), out


def _factor_cov(Y: np.ndarray, X: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Σ_F = B·F·Bᵀ + D, la covariance empirique S, les R² par titre, et les résidus."""
    A = np.column_stack([np.ones(len(X)), X])
    coef, *_ = np.linalg.lstsq(A, Y, rcond=None)
    B = coef[1:].T  # titres × facteurs ; la constante est estimée, jamais rapportée
    E = Y - A @ coef
    n, k = A.shape
    D = np.diag((E * E).sum(axis=0) / (n - k))
    F = np.cov(X, rowvar=False)
    S = np.cov(Y, rowvar=False)
    r2 = 1 - (E * E).sum(axis=0) / ((Y - Y.mean(axis=0)) ** 2).sum(axis=0)
    return B @ F @ B.T + D, S, r2, E


def _hist_var(losses: np.ndarray) -> float:
    """VaR historique 95 % : même statistique d'ordre que le lot 5 (perte au rang ⌈0,05·n⌉)."""
    r = np.sort(losses)[::-1]
    return float(r[int(np.ceil(0.05 * len(r))) - 1])


def _kupiec(x: int, n: int, p: float = 0.05) -> float | None:
    if n == 0:
        return None
    from scipy.stats import chi2

    ph = x / n
    ll0 = (n - x) * np.log(1 - p) + x * np.log(p)
    ll1 = ((n - x) * np.log(1 - ph) if x < n else 0.0) + (x * np.log(ph) if x > 0 else 0.0)
    return float(chi2.sf(-2 * (ll0 - ll1), 1))


def compute(gel: dict[str, Any]) -> dict[str, Any]:
    tickers, rets = _line_returns(gel["prices"])
    w = np.array([WEIGHTS[t] for t in tickers])
    fetched = gel["fetched_at"][:10]
    result: dict[str, Any] = {
        "protocole": "docs/phase0/covariance-factorielle.md", "seuils": SEUILS, "lot5": LOT5,
        "fetched_at": gel["fetched_at"], "weights_as_of": gel["weights_as_of"], "tickers": tickers,
        "window": WINDOW,
        "sources": {k: {kk: v[kk] for kk in ("file", "sha256", "first_date", "last_date")}
                    | {"lag_days": (date.fromisoformat(fetched) - date.fromisoformat(v["last_date"])).days}
                    for k, v in gel["factors"].items()},
        "families": {},
    }
    for fam, (k5, km) in r49.FAMILIES.items():
        f5, fm = gel["factors"][k5]["rows"], gel["factors"][km]["rows"]
        mom_col = next(iter(next(iter(fm.values()))))
        d5, dm = sorted(f5), sorted(fm)
        dates, Ys, Xs = [], [], []
        for a, b, r in rets:
            vals = [r49._span(f5, d5, a, b, c) for c in r49.FACTORS[:5] + ["RF"]] + [r49._span(fm, dm, a, b, mom_col)]
            if any(v is None for v in vals):
                continue
            dates.append(b)
            Ys.append(r - vals[5])
            Xs.append(vals[:5] + vals[6:])
        Y, X = np.array(Ys), np.array(Xs)

        # Dernière date, toutes les séances communes : K2, K3 et les annexes.
        SF, S, r2, E = _factor_cov(Y, X)
        sf, ss = float(np.sqrt(w @ SF @ w)), float(np.sqrt(w @ S @ w))
        Ec = np.cov(E, rowvar=False)
        off = Ec - np.diag(np.diag(Ec))
        losses_all = -(Y @ w)
        last = {"sessions": len(dates), "first": dates[0], "last": dates[-1],
                "sigma_factoriel_pct": round(100 * sf, 4), "sigma_empirique_pct": round(100 * ss, 4),
                "ratio_factoriel_sur_empirique": round(sf / ss, 4),
                "var95_factorielle_pct": round(100 * Z95 * sf, 4), "var95_empirique_normale_pct": round(100 * Z95 * ss, 4),
                "var95_historique_pct": round(100 * _hist_var(losses_all), 4),
                "part_variance_residus_hors_diagonale": round(float(w @ off @ w) / ss ** 2, 4),
                "r2_par_titre": {t: round(float(v), 3) for t, v in zip(tickers, r2)}}

        # Contrôle après coup, fenêtre glissante de 189 séances.
        exc = {"factorielle": 0, "empirique_normale": 0, "historique": 0}
        n_test = 0
        for i in range(WINDOW, len(dates)):
            Yw, Xw = Y[i - WINDOW:i], X[i - WINDOW:i]
            SFw, Sw, _, _ = _factor_cov(Yw, Xw)
            loss = -float(Y[i] @ w)
            exc["factorielle"] += loss > Z95 * float(np.sqrt(w @ SFw @ w))
            exc["empirique_normale"] += loss > Z95 * float(np.sqrt(w @ Sw @ w))
            exc["historique"] += loss > _hist_var(-(Yw @ w))
            n_test += 1
        bt = {"tested_days": n_test, "first_tested": dates[WINDOW] if n_test else None,
              "expected": round(0.05 * n_test, 2),
              "exceptions": {k: int(v) for k, v in exc.items()},
              "kupiec_p": {k: (round(p, 4) if (p := _kupiec(int(v), n_test)) is not None else None)
                           for k, v in exc.items()}}
        result["families"][fam] = {"momentum_column": mom_col, "derniere_date": last, "controle": bt}

    us, dev = result["families"]["us"], result["families"]["dev"]
    var_emp = us["derniere_date"]["var95_empirique_normale_pct"]
    ecart_fam = abs(us["derniere_date"]["var95_factorielle_pct"] - dev["derniere_date"]["var95_factorielle_pct"]) / var_emp
    ecart_emp = max(abs(f["derniere_date"]["ratio_factoriel_sur_empirique"] - 1) for f in (us, dev))
    k1 = all((f["controle"]["kupiec_p"]["factorielle"] or 0) >= SEUILS["K1_kupiec_p_min"] for f in (us, dev))
    k2 = ecart_fam <= SEUILS["K2_ecart_familles_max"]
    k3 = ecart_emp >= SEUILS["K3_ecart_empirique_min"]
    result["criteres"] = {"K1": k1, "K2_ecart_familles": round(ecart_fam, 4), "K2": k2,
                          "K3_ecart_empirique_max": round(ecart_emp, 4), "K3": k3}
    result["decision"] = ("14-1 ouvert" if k1 and k2 and k3 else
                          "clos sans code (K3)" if k1 and k2 else "BLOQUE (K1 ou K2)")
    return result


def measure() -> int:
    if not FROZEN.exists():
        sys.stdout.write("gel absent: lancer --fetch\n")
        return 3
    result = compute(json.loads(FROZEN.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for fam, fo in result["families"].items():
        d, c = fo["derniere_date"], fo["controle"]
        sys.stdout.write(f"{fam}: n={d['sessions']} last={d['last']} ratio={d['ratio_factoriel_sur_empirique']} "
                         f"VaR F={d['var95_factorielle_pct']} E={d['var95_empirique_normale_pct']} "
                         f"H={d['var95_historique_pct']} | test={c['tested_days']} exc={c['exceptions']} "
                         f"p={c['kupiec_p']}\n")
    sys.stdout.write(f"criteres: {result['criteres']}\ndecision: {result['decision']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(fetch() if "--fetch" in sys.argv else measure())
