"""Phase 0 de R38 — multiples justifiés (P/E en avant, P/B).

Protocole : `docs/phase0/multiples-justifies.md` (commité et poussé avant la
lecture du panel, `7475d51`). Relit les points figés
`docs/phase0/multiples-justifies-brut.json` : aucun réseau, aucune base,
rejouable au bit près.

    python -m scripts.measure_multiples_justifies [--json <f>]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "multiples-justifies-brut.json"
OUT = DOCS / "multiples-justifies.json"

#: Protocole §1.
PANEL = ("RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX", "6525.T",
         "KO", "JPM", "XOM")
#: Protocole §2 et §4.
GRID = (0.01, 0.02, 0.03)
PB_GRID = (0.0, 0.01, 0.02, 0.03)
C1_MIN_PB = 9
C2_MAX_MEDIAN_SWING = 0.25
C4_MAX_IDENTITY_GAP = 1e-4
C5_MAX_BASIS_GAP = 0.10
C6_MAX_BYTES = 2_000


def _r(x: float | None, d: int = 6) -> float | None:
    return None if x is None else round(x, d)


def justified_pe(d0: float, eps1: float, r: float, g: float) -> float | None:
    """P/E justifié en avant : D₀(1+g) / BPA₁ / (r − g) ; non défini si g ≥ r."""
    if g >= r:
        return None
    return d0 * (1.0 + g) / eps1 / (r - g)


def justified_pb(roe: float, r: float, g: float) -> float | None:
    """P/B justifié : (ROE − g) / (r − g) ; non défini si g ≥ r."""
    if g >= r:
        return None
    return (roe - g) / (r - g)


def implied_growth_pb(pb: float, roe: float, r: float) -> float | None:
    """g_PB = (r·PB − ROE) / (PB − 1), la croissance que le P/B observé suppose."""
    if pb == 1.0:
        return None
    return (r * pb - roe) / (pb - 1.0)


def swing(grid: dict[str, float | None]) -> float | None:
    """(M(3 %) − M(1 %)) / M(2 %), la sensibilité de la grille."""
    lo, mid, hi = grid.get("0.01"), grid.get("0.02"), grid.get("0.03")
    if lo is None or mid is None or hi is None or mid == 0:
        return None
    return (hi - lo) / mid


def row(ev: dict[str, Any], rv: dict[str, Any]) -> dict[str, Any]:
    """Un titre : servabilité, grilles, croissances implicites, identités (§2-§3)."""
    out: dict[str, Any] = {"http_status": ev.get("http_status"),
                           "relative_http_status": rv.get("http_status")}
    if ev.get("http_status") != 200:
        return {**out, "pb_servable": False, "pe_servable": False,
                "not_servable": ev.get("error")}
    p, r, b0, eps1 = ev["price"], ev["r"], ev["b0"], ev["eps1"]
    payer = ev["dividends_status"] == "payer"
    pb_ok = (None not in (p, r, b0, eps1) and b0 > 0 and ev["ri_status"] == "computed")
    pe_ok = pb_ok and payer and ev["ddm_status"] == "computed" and eps1 > 0
    out.update(payer=payer, pb_servable=pb_ok, pe_servable=pe_ok,
               not_servable=None if pb_ok else (ev.get("ri_reason") or ev["ri_status"]))
    if not pb_ok:
        return out

    roe = eps1 / b0
    pb_obs_same = p / b0
    pb_grid = {f"{g:.2f}": justified_pb(roe, r, g) for g in PB_GRID}
    pb_rel = rv.get("pb_observed")
    out.update(
        roe1=_r(roe), pb_same_basis=_r(pb_obs_same, 4),
        pb_observed_relative=_r(pb_rel, 4),
        pb_basis_gap=_r(pb_obs_same / pb_rel - 1.0, 4) if pb_rel else None,
        pb_grid={k: _r(v, 4) for k, v in pb_grid.items()},
        pb_swing=_r(swing(pb_grid), 4),
        g_pb=_r(implied_growth_pb(pb_obs_same, roe, r)),
        r=_r(r),
        identity_pb0_vs_ri=_r(pb_grid["0.00"] * b0 / ev["ri_value"] - 1.0, 8),
    )
    if not pe_ok:
        return out

    d0 = ev["d0_ttm"]
    p1 = d0 / eps1
    g_s = roe * (1.0 - p1)
    pe_grid = {f"{g:.2f}": justified_pe(d0, eps1, r, g) for g in GRID}
    served = ev["gordon_grid"]
    identity = max(abs(pe_grid[k] * eps1 / served[k] - 1.0) for k in served)
    # g implicite du P/E en avant : PE(g) = P/BPA₁ se résout en g* de Gordon.
    g_pe = (r * p - d0) / (p + d0)
    out.update(
        payout_forward=_r(p1, 4), payout_sec=_r(rv.get("payout_sec"), 4),
        sustainable_growth=_r(g_s), sustainable_below_r=g_s < r,
        pe_forward_same_basis=_r(p / eps1, 4),
        pe_observed_relative=_r(rv.get("pe_observed"), 4),
        pe_grid={k: _r(v, 4) for k, v in pe_grid.items()},
        pe_swing=_r(swing(pe_grid), 4),
        pe_at_sustainable=_r(justified_pe(d0, eps1, r, g_s), 4),
        pb_at_sustainable=_r(justified_pb(roe, r, g_s), 4),
        g_pe=_r(g_pe), g_star_served=ev["g_star"],
        identity_g_pe_vs_g_star=_r(g_pe - ev["g_star"], 8),
        identity_pe_vs_gordon=_r(identity, 8),
        dps_growth_5y=ev["dps_growth_5y"],
    )
    return out


def block_bytes(o: dict[str, Any]) -> int:
    """Poids compact d'un bloc `justified_multiples` (les champs servables)."""
    keys = ("roe1", "pb_same_basis", "pb_grid", "pb_swing", "g_pb", "payout_forward",
            "sustainable_growth", "pe_forward_same_basis", "pe_grid", "pe_swing",
            "pe_at_sustainable", "pb_at_sustainable", "g_pe")
    block = {k: o.get(k) for k in keys}
    block.update(status="computed", reason=None,
                 formula_pe="D0(1+g)/EPS1/(r-g)", formula_pb="(ROE1-g)/(r-g)")
    return len(json.dumps(block, separators=(",", ":"), ensure_ascii=False).encode())


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    rows = {s: row(frozen["equity_valuation"][s], frozen["relative_valuation"][s])
            for s in PANEL}
    pb_ok = [s for s in PANEL if rows[s]["pb_servable"]]
    pe_ok = [s for s in PANEL if rows[s]["pe_servable"]]
    # Distributeurs du panel : ceux de R36-0 (§5.1), y compris les deux hors SEC
    # que `/equity-valuation` refuse en 404 — un refus n'efface pas le versement.
    payers_r36 = ("RIO", "EOG", "RS", "MPWR", "KO", "XOM", "AIXA.DE", "6525.T", "JPM")
    s_pb = [rows[s]["pb_swing"] for s in pb_ok if rows[s]["pb_swing"] is not None]
    s_pe = [rows[s]["pe_swing"] for s in pe_ok if rows[s]["pe_swing"] is not None]
    sus = [s for s in pe_ok if rows[s]["sustainable_below_r"]]
    gaps = {s: rows[s]["pb_basis_gap"] for s in pb_ok if rows[s]["pb_basis_gap"] is not None}
    within = [s for s, v in gaps.items() if abs(v) <= C5_MAX_BASIS_GAP]
    ident = {s: max(abs(rows[s]["identity_pb0_vs_ri"]),
                    abs(rows[s].get("identity_pe_vs_gordon") or 0.0))
             for s in pb_ok}
    sizes = {s: block_bytes(rows[s]) for s in pb_ok}
    med_pb = statistics.median(s_pb) if s_pb else None
    med_pe = statistics.median(s_pe) if s_pe else None
    decision = {
        "c1": {"pb_servable": pb_ok, "pb_n": len(pb_ok), "pb_passes": len(pb_ok) >= C1_MIN_PB,
               "pe_servable": pe_ok, "pe_n": len(pe_ok), "payers": len(payers_r36),
               "pe_passes": len(pe_ok) * 3 >= len(payers_r36) * 2,
               "not_servable": {s: rows[s]["not_servable"] for s in PANEL
                                if not rows[s]["pb_servable"]},
               "pe_not_servable_among_pb": {
                   s: ("non_payer" if not rows[s]["payer"] else "eps_next_not_positive")
                   for s in pb_ok if not rows[s]["pe_servable"]}},
        "c2": {"median_pb_swing": _r(med_pb, 4), "median_pe_swing": _r(med_pe, 4),
               "implied_first": any(m is not None and m > C2_MAX_MEDIAN_SWING
                                    for m in (med_pb, med_pe))},
        "c3": {"sustainable_below_r": sus, "n": len(sus), "of": len(pe_ok),
               "default": len(pe_ok) > 0 and len(sus) * 3 >= len(pe_ok) * 2,
               "sustainable_growth": {s: rows[s]["sustainable_growth"] for s in pe_ok}},
        "c4": {"max_relative_gap": max(ident.values()) if ident else None,
               "by_symbol": ident,
               "inside_equity_valuation": bool(ident) and max(ident.values()) <= C4_MAX_IDENTITY_GAP},
        "c5": {"gaps": gaps, "within": within, "n": len(within), "of": len(gaps),
               "same_basis_only": bool(gaps) and len(within) * 3 >= len(gaps) * 2},
        "c6": {"bytes_max": max(sizes.values()) if sizes else None, "bytes_by_symbol": sizes,
               "split": bool(sizes) and max(sizes.values()) > C6_MAX_BYTES},
    }
    return {"protocol": "docs/phase0/multiples-justifies.md", "read_at": frozen["read_at"],
            "rows": rows, "decision": decision}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default=str(OUT))
    args = parser.parse_args(argv)
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(frozen)
    Path(args.json).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n",
                               encoding="utf-8")
    for name, d in result["decision"].items():
        sys.stdout.write(f"{name}: {json.dumps(d, ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
