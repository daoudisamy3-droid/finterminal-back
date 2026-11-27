"""D36-0 — un GARCH collé à sa borne : quelle garde, et la prévision H+1 ?

    python -m scripts.measure_garch_persistance --fetch   # lit Yahoo + BCE, fige
    python -m scripts.measure_garch_persistance           # relit le gel, mesure

Protocole, règle et critères : `docs/phase0/garch-persistance.md`, poussés
AVANT la lecture. Lecture seule : aucune base, aucune ligne dans `app/`.

L'ajustement est celui de `app.services.risk.fit_garch` (même `arch_model`,
mêmes options), refait ici SANS les gardes pour lire les paramètres bruts ; la
décision actuelle de `fit_garch` est relevée à côté, par l'appel lui-même.

Sorties : 0 mesure écrite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from app.services.risk import (
    ANNUALIZATION_FACTOR,
    ARCH_SCALE,
    MIN_SESSIONS_GARCH,
    convert_to_usd,
    fit_garch,
    last_closed_session_date,
    parse_closes,
    simple_returns,
)

ROOT = Path(__file__).resolve().parent.parent
FROZEN = ROOT / "docs" / "phase0" / "garch-persistance-brut.json"
OUT = ROOT / "docs" / "phase0" / "garch-persistance-mesure.md"

EXIT_OK = 0
EXIT_NO_DATA = 3

# Le panel du protocole §3, dans son ordre. (symbole, devise de cotation, rôle)
PANEL: list[tuple[str, str, str]] = [
    ("RIO", "USD", "portefeuille"),
    ("AIXA.DE", "EUR", "portefeuille"),
    ("EOG", "USD", "portefeuille"),
    ("TMDX", "USD", "portefeuille"),
    ("TTAN", "USD", "portefeuille"),
    ("NAVN", "USD", "watchlist"),
    ("6525.T", "JPY", "watchlist"),
    ("RS", "USD", "watchlist"),
    ("MPWR", "USD", "watchlist"),
    ("KEX", "USD", "watchlist"),
    ("ARDX", "USD", "watchlist"),
    ("BGL", "USD", "pair de RIO"),
    ("GMTL", "USD", "pair de RIO"),
    ("ELG.DE", "EUR", "pair de AIXA.DE"),
    ("WAF.DE", "EUR", "pair de AIXA.DE"),
    ("OXY", "USD", "pair de EOG"),
    ("FANG", "USD", "pair de EOG"),
    ("AXGN", "USD", "pair de TMDX"),
    ("ITGR", "USD", "pair de TMDX"),
    ("ACIW", "USD", "pair de TTAN"),
    ("AGYS", "USD", "pair de TTAN"),
]
TRUNCATIONS = (0, 63, 126, 189, 252)

# Critères du protocole §4.
REAL_PERSISTENCE = 0.995
BAND = (0.5, 2.0)
C3_SHARE = 0.95
C4_TOLERANCE = 0.25
EWMA_LAMBDA = 0.94  # RiskMetrics, Technical Document 4e éd. (1996), données quotidiennes


def half_life_bound(n: int) -> float:
    """Règle H : `alpha + beta` au-delà duquel la demi-vie dépasse `n`."""
    return 0.5 ** (1.0 / n)


def half_life(persistence: float) -> float | None:
    if not 0 < persistence < 1:
        return None
    return math.log(0.5) / math.log(persistence)


def ewma_h1_pct(returns: np.ndarray) -> float:
    """Prévision RiskMetrics H+1, en % quotidien. Moyenne nulle, λ = 0,94.

    Départ sur la variance de l'échantillon : à 1 000 rendements, son poids
    résiduel est 0,94^1000 ≈ 1e-27.
    """
    scaled = returns * ARCH_SCALE
    variance = float(np.var(scaled))
    for r in scaled:
        variance = EWMA_LAMBDA * variance + (1 - EWMA_LAMBDA) * r * r
    return math.sqrt(variance)


def raw_fit(returns: np.ndarray) -> dict[str, Any]:
    """Le fit de `fit_garch`, sans ses gardes."""
    from arch import arch_model

    model = arch_model(
        returns * ARCH_SCALE, mean="Constant", vol="GARCH", p=1, q=1, dist="normal"
    )
    result = model.fit(disp="off", show_warning=False)
    variance_h1 = float(result.forecast(horizon=1, reindex=False).variance.iloc[-1, 0])
    return {
        "omega": float(result.params["omega"]),
        "alpha": float(result.params["alpha[1]"]),
        "beta": float(result.params["beta[1]"]),
        "convergence_flag": int(result.convergence_flag),
        "variance_h1": variance_h1,
    }


# --- gel ----------------------------------------------------------------------


async def fetch() -> int:
    from app.cache import Cache
    from app.services.ecb import EcbClient
    from app.services.yfinance_service import YFinanceService

    cache = Cache()
    yf = YFinanceService(cache=cache)
    ecb = EcbClient(cache=cache)
    cutoff = last_closed_session_date()
    start = cutoff - timedelta(days=int(365.25 * 5) + 1)
    eurusd = await ecb.get_eurusd_reference_rates(start, cutoff)
    if not eurusd:
        sys.stdout.write("BCE muette : rien d'ecrit\n")
        return EXIT_NO_DATA

    series: dict[str, Any] = {}
    for symbol, currency, role in PANEL:
        closes = None
        error = None
        for _ in range(2):
            try:
                rows = await yf.get_history(symbol, period="5y", interval="1d")
                closes = parse_closes(rows, cutoff)
                break
            except Exception as e:  # noqa: BLE001 — l'erreur est un résultat
                error = f"{type(e).__name__}: {e}"
        series[symbol] = {
            "currency": currency,
            "role": role,
            "error": None if closes else error,
            "closes": {d.isoformat(): c for d, c in sorted((closes or {}).items())},
        }
    if not any(s["closes"] for s in series.values()):
        sys.stdout.write("Yahoo muet sur tout le panel : rien d'ecrit\n")
        return EXIT_NO_DATA

    FROZEN.write_text(
        json.dumps(
            {
                "fetched_at": datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),
                "cutoff": cutoff.isoformat(),
                "eurusd_ecb": eurusd,
                "series": series,
            },
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    sys.stdout.write(f"gel ecrit : {len(series)} series\n")
    return EXIT_OK


# --- mesure -------------------------------------------------------------------


def measure_one(symbol: str, view: str, rets: dict[date, float], cut: int) -> dict[str, Any]:
    days = sorted(rets)
    if cut:
        days = days[:-cut]
    values = np.array([rets[d] for d in days], dtype=float)
    row: dict[str, Any] = {
        "symbol": symbol,
        "view": view,
        "cut": cut,
        "n": len(values),
        "end": days[-1].isoformat() if days else None,
    }
    if len(values) < MIN_SESSIONS_GARCH:
        row["status"] = "insufficient_history"
        return row
    served = fit_garch(list(values))
    row["served_reason"] = served.get("degraded_reason")
    try:
        fit = raw_fit(values)
    except Exception as e:  # noqa: BLE001
        row["status"] = f"fit_failed ({type(e).__name__})"
        return row
    row.update(fit)
    p = fit["alpha"] + fit["beta"]
    row["persistence"] = p
    row["half_life"] = half_life(p)
    row["bound"] = half_life_bound(len(values))
    row["flag_h"] = p > row["bound"]
    empirical = float(np.std(values * ARCH_SCALE, ddof=1))
    row["empirical_ann"] = empirical * math.sqrt(ANNUALIZATION_FACTOR)
    if fit["omega"] > 0 and p < 1:
        uncond = math.sqrt(fit["omega"] / (1 - p) * ANNUALIZATION_FACTOR)
        row["uncond_ann"] = uncond
        row["ratio_uncond"] = uncond / row["empirical_ann"]
    else:
        row["uncond_ann"] = None
        row["ratio_uncond"] = None
    h1 = math.sqrt(fit["variance_h1"]) if fit["variance_h1"] > 0 else None
    row["h1_ann"] = h1 * math.sqrt(ANNUALIZATION_FACTOR) if h1 else None
    ewma = ewma_h1_pct(values)
    row["ewma_ann"] = ewma * math.sqrt(ANNUALIZATION_FACTOR)
    row["ratio_h1_ewma"] = (h1 / ewma) if h1 else None
    row["status"] = "fitted"
    return row


def _f(v: Any, digits: int = 2) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "oui" if v else "non"
    if isinstance(v, float):
        return f"{v:,.{digits}f}".replace(",", " ").replace(".", ",")
    return str(v)


def measure() -> int:
    if not FROZEN.exists():
        sys.stdout.write("gel absent : lancer --fetch\n")
        return EXIT_NO_DATA
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    eurusd = frozen["eurusd_ecb"]

    rows: list[dict[str, Any]] = []
    missing: list[str] = []
    for symbol, _currency, _role in PANEL:
        entry = frozen["series"].get(symbol)
        if not entry or not entry["closes"]:
            missing.append(f"{symbol} ({(entry or {}).get('error')})")
            continue
        closes = {date.fromisoformat(d): c for d, c in entry["closes"].items()}
        views = [("cotation", closes)]
        if entry["currency"] == "EUR":
            usd, _ = convert_to_usd(closes, "EUR", eurusd)
            views.append(("USD", usd))
        for view, series in views:
            rets = simple_returns(series)
            for cut in TRUNCATIONS:
                rows.append(measure_one(symbol, view, rets, cut))

    fitted = [r for r in rows if r["status"] == "fitted"]
    flagged = [r for r in fitted if r["flag_h"]]
    kept = [r for r in fitted if not r["flag_h"]]

    target = next(
        (r for r in fitted if r["symbol"] == "AIXA.DE" and r["view"] == "USD" and r["cut"] == 0),
        None,
    )
    c1 = bool(target and target["flag_h"])
    c2_fail = [r for r in flagged if r["persistence"] <= REAL_PERSISTENCE]
    c2 = not c2_fail

    def in_band(r: dict[str, Any]) -> bool:
        x = r["ratio_uncond"]
        return x is not None and BAND[0] <= x <= BAND[1]

    kept_served = [r for r in kept if r.get("served_reason") is None]
    kept_out = [r for r in kept_served if not in_band(r)]
    flagged_in = [r for r in flagged if in_band(r)]
    share = (1 - len(kept_out) / len(kept_served)) if kept_served else None
    c3 = share is not None and share >= C3_SHARE and not flagged_in

    def h1_ok(r: dict[str, Any]) -> bool:
        x = r["ratio_h1_ewma"]
        return x is not None and abs(x - 1) <= C4_TOLERANCE

    c4_fail = [r for r in flagged if not h1_ok(r)]
    c4 = bool(flagged) and not c4_fail
    kept_h1_out = [r for r in kept if not h1_ok(r)]

    L: list[str] = []
    w = L.append
    w("# D36-0 — mesure : un GARCH collé à sa borne")
    w("")
    w(f"`python -m scripts.measure_garch_persistance`, gel du {frozen['fetched_at']} "
      f"(clôtures jusqu'au {frozen['cutoff']}). Protocole : `docs/phase0/garch-persistance.md`.")
    w("")
    w(f"- séries : {len(PANEL) - len(missing)} sur {len(PANEL)} lues"
      + (f" ; absentes : {', '.join(missing)}" if missing else ""))
    w(f"- fenêtres : {len(rows)}, dont {len(fitted)} ajustées, "
      f"{sum(1 for r in rows if r['status'] == 'insufficient_history')} sous {MIN_SESSIONS_GARCH} rendements, "
      f"{sum(1 for r in rows if r['status'].startswith('fit_failed'))} en échec")
    w(f"- marquées par la règle H : **{len(flagged)}** ; "
      f"refusées aujourd'hui par `fit_garch` : **{sum(1 for r in fitted if r.get('served_reason'))}**")
    w("")
    w("## Critères")
    w("")
    w(f"- **C1** (AIXA.DE en USD, fenêtre entière, marquée) : **{'passe' if c1 else 'tombe'}**"
      + (f" — `alpha + beta` {target['persistence']:.12f}, borne {target['bound']:.6f}" if target else " — fenêtre absente"))
    w(f"- **C2** (aucune persistance ≤ {REAL_PERSISTENCE} marquée) : **{'passe' if c2 else 'tombe'}**"
      + (" — " + ", ".join(f"{r['symbol']} {r['view']} −{r['cut']}" for r in c2_fail) if c2_fail else ""))
    w(f"- **C3** (non marquées servies dans la bande ≥ {C3_SHARE:.0%}, aucune marquée dans la bande) : "
      f"**{'passe' if c3 else 'tombe'}** — {_f(share * 100 if share is not None else None, 1)} % "
      f"({len(kept_served) - len(kept_out)} sur {len(kept_served)}) ; marquées dans la bande : {len(flagged_in)}")
    for r in kept_out:
        w(f"  - hors bande, non marquée : `{r['symbol']}` {r['view']} −{r['cut']} — "
          f"`alpha + beta` {r['persistence']:.6f}, inconditionnelle {_f(r['uncond_ann'])} % "
          f"pour {_f(r['empirical_ann'])} % d'empirique")
    for r in flagged_in:
        w(f"  - dans la bande, marquée : `{r['symbol']}` {r['view']} −{r['cut']}")
    w(f"- **C4** (H+1 des marquées à ±{C4_TOLERANCE:.0%} de RiskMetrics) : "
      f"**{'passe' if c4 else 'tombe'}**" + (" — aucune fenêtre marquée" if not flagged else "")
      + (f" — {len(c4_fail)} sur {len(flagged)} hors tolérance" if c4_fail else ""))
    w(f"  - repère, non marquées hors tolérance : {len(kept_h1_out)} sur {len(kept)}")
    w("")
    w("## Toutes les fenêtres ajustées")
    w("")
    w("Colonnes : vue, rendements retirés en fin de fenêtre, `n`, `alpha + beta`, demi-vie "
      "(séances), borne H, marquée, raison actuelle de `fit_garch`, inconditionnelle, empirique, "
      "rapport, H+1, RiskMetrics H+1, rapport H+1 / RiskMetrics (toutes en % annualisés).")
    w("")
    w("| titre | vue | −k | n | α+β | demi-vie | borne H | H | refus actuel | incond. | empir. | rapport | H+1 | RM | H+1/RM |")
    w("|---|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---:|---:|---:|")
    for r in sorted(fitted, key=lambda r: -r["persistence"]):
        w(
            f"| `{r['symbol']}` | {r['view']} | {r['cut']} | {r['n']} | {r['persistence']:.10f} | "
            f"{_f(r['half_life'], 0)} | {r['bound']:.6f} | {_f(r['flag_h'])} | {r.get('served_reason') or '—'} | "
            f"{_f(r['uncond_ann'])} | {_f(r['empirical_ann'])} | {_f(r['ratio_uncond'], 3)} | "
            f"{_f(r['h1_ann'])} | {_f(r['ewma_ann'])} | {_f(r['ratio_h1_ewma'], 3)} |"
        )
    others = [r for r in rows if r["status"] != "fitted"]
    if others:
        w("")
        w("## Fenêtres non ajustées")
        w("")
        for r in others:
            w(f"- `{r['symbol']}` {r['view']} −{r['cut']} : {r['n']} rendements, {r['status']}")
    w("")
    OUT.write_text("\n".join(L), encoding="utf-8")
    sys.stdout.write(
        f"C1={'ok' if c1 else 'KO'} C2={'ok' if c2 else 'KO'} C3={'ok' if c3 else 'KO'} "
        f"C4={'ok' if c4 else 'KO'} fitted={len(fitted)} flagged={len(flagged)}\n"
    )
    return EXIT_OK


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        code = asyncio.run(fetch())
        if code != EXIT_OK:
            return code
    return measure()


if __name__ == "__main__":
    raise SystemExit(main())
