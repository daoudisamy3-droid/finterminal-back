"""Lot 17-0 — Phase 0 : la VaR 95 % servie, rejouée hors échantillon.

La VaR de `/portfolio/risk` (lot 5b) est une statistique d'ordre sur les
rendements communs aux poids actuels. Ce script la REJOUE jour par jour : pour
chaque séance `t` après les 189 premières, la VaR 95 % est calculée sur les
189 séances qui la précèdent (`historical_var`, la fonction servie), puis
comparée à la perte réalisée en `t`. Une exception est `−r_t > VaR_t`, au sens
strict — même convention qu'arch 9.

Trois tests, recopiés d'arch 9.0.0 (`arch/univariate/backtest.py`, licence
NCSA) sans monter arch 9 (le dépôt épingle arch 8.0.0, qui ne les a pas) :
Kupiec (proportion d'exceptions), Christoffersen (indépendance, puis
couverture conditionnelle), feu de Bâle. Le portage est jugé contre les cas
rugarch que le test d'arch 9 transcrit (`var-backtest-references.json`) et
contre la Table 2 de Bâle.

PIÈGE NOMMÉ : `traffic_light` d'arch prend `p=0.01` par défaut, celui d'une
VaR 99 %. Une VaR 95 % y passerait au rouge à coup sûr. Le script mesure les
deux pour le montrer, et seul `p=0.05` est une mesure.

La PUISSANCE : à 291 jours testés, un test qui « ne rejette pas » peut
simplement ne rien voir. Elle se calcule exactement par la loi binomiale.

Usage :

    python -m scripts.measure_var_backtest --freeze   # sur le poste : yfinance + BCE
    python -m scripts.measure_var_backtest            # relit le gel, rend les mesures

Codes de sortie : 0 mesuré ; 2 le gel ne redonne pas la VaR servie (rien
d'écrit) ; 3 une source ne répond pas (rien d'écrit).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from datetime import date
from pathlib import Path
from typing import Any, Sequence

from scipy import stats
from scipy.special import xlogy

from app.services.risk_metrics import historical_var

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
POSITIONS = PHASE0 / "var-backtest-positions.json"
SERIES = PHASE0 / "var-backtest-series.json"
REFERENCES = PHASE0 / "var-backtest-references.json"
RESULTS = PHASE0 / "var-backtest.json"

WINDOW = 189  # le seuil servi de la VaR 95 % (`MIN_SESSIONS_DISPERSION`)
LEVEL = 0.95
P = 1 - LEVEL
SIZE = 0.05  # niveau des tests
BASEL_WINDOW = 250
YELLOW, RED = 0.95, 0.9999  # BCBS 1996, probabilités cumulées
ALTERNATIVES = (0.075, 0.10)  # taux d'exception réels contre lesquels la puissance est lue
BLOCKS = ("portfolio", "portfolio_eur")
# Point de % de perte : le gel doit redonner la VaR servie à ce près. Mesuré le
# 2026-11-30 à 01:55 UTC : 1,06e-6 point d'écart sur `portfolio`, les clôtures
# ajustées de la source bougeant au 7e chiffre d'un appel à l'autre. 1e-9
# refusait ce gel ; 1e-4 refuse encore toute séance décalée ou poids faux.
TOLERANCE = 1e-4


# --- Portage d'arch 9.0.0 (arch/univariate/backtest.py) ----------------------


def lr_pof(exceptions: int, nobs: int, p: float) -> float:
    """Kupiec : `_lr_pof` d'arch 9, `xlogy` donnant 0·log 0 = 0."""
    x, t = float(exceptions), float(nobs)
    stat = 2.0 * (xlogy(x, x / (t * p)) + xlogy(t - x, (t - x) / (t * (1.0 - p))))
    return max(float(stat), 0.0)


def lr_independence(flags: Sequence[bool]) -> float:
    """Christoffersen (1998), chaîne de Markov d'ordre 1 : `_lr_independence`."""
    prev, cur = flags[:-1], flags[1:]
    n11 = float(sum(a and b for a, b in zip(prev, cur)))
    n10 = float(sum(a and not b for a, b in zip(prev, cur)))
    n01 = float(sum((not a) and b for a, b in zip(prev, cur)))
    n00 = float(sum((not a) and (not b) for a, b in zip(prev, cur)))
    from_clear, from_exc = n00 + n01, n10 + n11
    pooled = (n01 + n11) / (from_clear + from_exc)
    pi01 = n01 / from_clear if from_clear > 0 else 0.0
    pi11 = n11 / from_exc if from_exc > 0 else 0.0
    markov = xlogy(n00, 1 - pi01) + xlogy(n01, pi01) + xlogy(n10, 1 - pi11) + xlogy(n11, pi11)
    iid = xlogy(n00 + n10, 1 - pooled) + xlogy(n01 + n11, pooled)
    return max(float(2.0 * (markov - iid)), 0.0)


def traffic_light(flags: Sequence[bool], p: float, window: int) -> dict[str, Any]:
    """Zone de Bâle des `window` dernières séances : `traffic_light` d'arch 9."""
    count = int(sum(flags[-window:]))
    probability = float(stats.binom.cdf(count, window, p))
    if count == 0 or probability < YELLOW:
        zone = "green"
    elif probability < RED:
        zone = "yellow"
    else:
        zone = "red"
    return {
        "zone": zone, "exceptions": count, "window": window, "p": p,
        "probability": probability,
        "type1_error": float(stats.binom.sf(count - 1, window, p)),
    }


# --- Puissance, exacte -------------------------------------------------------


def kupiec_power(nobs: int, p: float, alternatives: Sequence[float]) -> dict[str, Any]:
    """Région d'acceptation, taille exacte et puissance du test de Kupiec."""
    critical = float(stats.chi2.ppf(1 - SIZE, 1))
    reject = [x for x in range(nobs + 1) if lr_pof(x, nobs, p) > critical]
    accept = [x for x in range(nobs + 1) if x not in set(reject)]

    def rejection_probability(q: float) -> float:
        return float(sum(stats.binom.pmf(x, nobs, q) for x in reject))

    return {
        "nobs": nobs, "p": p, "size_nominal": SIZE, "critical_value": critical,
        "accept_exceptions_from": min(accept), "accept_exceptions_to": max(accept),
        "size_exact": rejection_probability(p),
        "power": {f"{q:g}": rejection_probability(q) for q in alternatives},
    }


# --- Jugement du portage -----------------------------------------------------


def check_port() -> dict[str, Any]:
    """Le portage contre rugarch (via le test d'arch 9) et contre Bâle, Table 2."""
    refs = json.loads(REFERENCES.read_text(encoding="utf-8"))
    out: dict[str, Any] = {"cases": {}}
    worst = 0.0
    for name, case in refs["cases"].items():
        flags = [-r > v for r, v in zip(case["returns"], case["var"])]
        uc = lr_pof(sum(flags), len(flags), case["p"])
        ind = lr_independence(flags)
        gaps = {
            "nexc": sum(flags) - case["nexc"],
            "uc": abs(uc - case["rugarch_uc"][0]),
            "uc_pval": abs(float(stats.chi2.sf(uc, 1)) - case["rugarch_uc"][1]),
            "ind": abs(ind - case["rugarch_ind"]),
            "cc": abs(uc + ind - case["rugarch_cc"][0]),
            "cc_pval": abs(float(stats.chi2.sf(uc + ind, 2)) - case["rugarch_cc"][1]),
        }
        worst = max(worst, *(v for k, v in gaps.items() if k != "nexc"))
        out["cases"][name] = {"nobs": len(flags), "nexc": sum(flags), "gaps": gaps}
    # Table 2 de Bâle : 250 jours, p = 0,01 → vert 0-4, jaune 5-9, rouge 10+.
    zones = [traffic_light([True] * k + [False] * (BASEL_WINDOW - k), 0.01, BASEL_WINDOW)["zone"]
             for k in range(16)]
    expected = ["green"] * 5 + ["yellow"] * 5 + ["red"] * 6
    cdf = [float(stats.binom.cdf(k, BASEL_WINDOW, 0.01)) for k in range(16)]
    out["basel_table2"] = {
        "zones_match": zones == expected,
        # `pbinom(0:15, 250, 0.01)` de R 4.6.1, transcrit par le test d'arch 9.
        "cdf_max_gap": max(abs(a - b) for a, b in zip(cdf, refs["pbinom_0_15_250_p001_r461"])),
    }
    out["worst_gap"] = worst
    return out


# --- Le backtest -------------------------------------------------------------


def backtest(returns: Sequence[float], expanding: bool = False) -> dict[str, Any]:
    """VaR sur les séances qui précèdent `t`, testée sur la séance `t`.

    Glissante (189 dernières) par défaut ; `expanding` prend TOUT ce qui
    précède, comme la VaR servie qui lit tout l'historique commun.
    """
    var_pct, flags = [], []
    for t in range(WINDOW, len(returns)):
        v = historical_var(returns[0 if expanding else t - WINDOW:t], LEVEL)["var_pct"]
        var_pct.append(v)
        flags.append(-returns[t] * 100 > v)
    nobs, nexc = len(flags), sum(flags)
    uc, ind = lr_pof(nexc, nobs, P), lr_independence(flags)
    return {
        "nobs": nobs, "exceptions": nexc, "expected_exceptions": nobs * P,
        "exception_rate": nexc / nobs,
        "kupiec": {"stat": uc, "pvalue": float(stats.chi2.sf(uc, 1))},
        "christoffersen_independence": {"stat": ind, "pvalue": float(stats.chi2.sf(ind, 1))},
        "christoffersen_conditional": {"stat": uc + ind, "pvalue": float(stats.chi2.sf(uc + ind, 2))},
        "consecutive_exceptions": sum(a and b for a, b in zip(flags[:-1], flags[1:])),
        "traffic_light_p005_250": traffic_light(flags, P, BASEL_WINDOW),
        "traffic_light_p005_all": traffic_light(flags, P, nobs),
        "traffic_light_p001_trap": traffic_light(flags, 0.01, BASEL_WINDOW),
        "var_pct_min": min(var_pct), "var_pct_max": max(var_pct),
        "power": kupiec_power(nobs, P, ALTERNATIVES),
    }


# --- Le gel ------------------------------------------------------------------


async def freeze() -> int:
    from app.cache import Cache
    from app.services.ecb import EcbClient
    from app.services.risk import RiskService, weighted_matrix
    from app.services.yfinance_service import YFinanceService

    spec = json.loads(POSITIONS.read_text(encoding="utf-8"))
    cutoff = date.fromisoformat(spec["as_of"])
    cache = Cache()  # sans connect() : no-op, on part de la SOURCE
    risk = RiskService(cache=cache, yfinance=YFinanceService(cache=cache), ecb=EcbClient(cache=cache))
    positions = spec["positions"]
    quotes, histories, eurusd = await risk._load_inputs(positions, cutoff)
    if eurusd is None or any(h is None for h in histories):
        print("source muette (BCE ou yfinance) : rien d'ecrit")
        return 3
    series = risk._series(positions, quotes, histories, eurusd)
    tickers = [row["ticker"] for row in series["rows"]]
    out: dict[str, Any] = {"as_of": spec["as_of"], "blocks": {}}
    for block, ret_key, w_key in (
        ("portfolio", "returns", "weights"), ("portfolio_eur", "eur_returns", "eur_weights"),
    ):
        weighted = weighted_matrix(series[ret_key], series[w_key], tickers)
        if weighted["reason"] is not None:
            print(f"{block} : {weighted['reason']} : rien d'ecrit")
            return 3
        values = [float(v) for v in weighted["weights"] @ weighted["matrix"]]
        sessions = [d.isoformat() for d in weighted["sessions"]]
        served = spec["served"][block]
        var = historical_var(values, LEVEL)
        gap = abs(var["var_pct"] - served["var_pct_95"])
        print(f"{block} : {len(values)} rendements, VaR 95 {var['var_pct']:.6f} servie "
              f"{served['var_pct_95']:.6f} ecart {gap:.2e}")
        if len(values) != served["n_sessions"] or gap > TOLERANCE or sessions[0] != served["first_session"]:
            print("le gel ne redonne pas la VaR servie : rien d'ecrit")
            return 2
        out["blocks"][block] = {"sessions": sessions, "returns": values}
    SERIES.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")
    return 0


def measure() -> int:
    frozen = json.loads(SERIES.read_text(encoding="utf-8"))
    results: dict[str, Any] = {
        "as_of": frozen["as_of"], "window": WINDOW, "level": LEVEL,
        "port": check_port(), "blocks": {},
        "power_by_nobs": {str(n): kupiec_power(n, P, ALTERNATIVES) for n in (100, 250, 291, 500, 1000)},
    }
    for block in BLOCKS:
        returns = frozen["blocks"][block]["returns"]
        results["blocks"][block] = backtest(returns)
        results["blocks"][block]["first_tested_session"] = frozen["blocks"][block]["sessions"][WINDOW]
        results["blocks"][f"{block}_expanding"] = backtest(returns, expanding=True)
    RESULTS.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    port = results["port"]
    print(f"portage : ecart max {port['worst_gap']:.2e}, Bale {port['basel_table2']}")
    for block, r in results["blocks"].items():
        tl = r["traffic_light_p005_250"]
        print(f"{block} : {r['exceptions']}/{r['nobs']} exceptions (attendu {r['expected_exceptions']:.2f}), "
              f"Kupiec p={r['kupiec']['pvalue']:.4f}, ind p={r['christoffersen_independence']['pvalue']:.4f}, "
              f"cc p={r['christoffersen_conditional']['pvalue']:.4f}, Bale {tl['zone']} "
              f"({tl['exceptions']}/250), piege p=0.01 : {r['traffic_light_p001_trap']['zone']}")
        pw = r["power"]
        print(f"   acceptation {pw['accept_exceptions_from']}-{pw['accept_exceptions_to']}, "
              f"taille exacte {pw['size_exact']:.4f}, puissance {pw['power']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    if args.freeze:
        return asyncio.run(freeze())
    return measure()


if __name__ == "__main__":
    sys.exit(main())
