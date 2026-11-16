"""Phase 0 de R3 — dette / EBITDA et couverture des intérêts depuis le XBRL.

Protocole : `docs/phase0/ratios-solidite.md` (commité avant la lecture des
séries). Relit les points figés `docs/phase0/ratios-solidite-brut.json` :
aucun réseau, aucune base, rejouable au bit près.

    python -m scripts.measure_ratios_solidite [--json <f>]
    python -m scripts.measure_ratios_solidite --freeze <réponse MCP>... --extra <f>

`--freeze` réécrit les points figés à partir des réponses brutes de
`ticker_fundamentals_long` enregistrées par le client MCP, en ne gardant que
les postes du protocole §2 à l'exercice de référence ; `--extra` ajoute les
réponses que le client a rendues en ligne, recopiées dans
`docs/phase0/ratios-solidite-transcrit.json`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "ratios-solidite-brut.json"
OUT = DOCS / "ratios-solidite.json"

#: Protocole §1.
PANEL = ("RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX", "6525.T")
#: Protocole §2.
CONCEPTS = (
    "operating_income",
    "depreciation_amortization",
    "interest_expense",
    "long_term_debt",
    "debt_current",
    "long_term_debt_current",
    "short_term_borrowings",
    "cash_and_equivalents",
)
#: Protocole §4.
C1_MIN_SERVABLE = 6


# --------------------------------------------------------------------- gel


def _reference_year(concepts: dict[str, Any]) -> int | None:
    """Dernier exercice où `operating_income` est servi, sinon le dernier de tout poste."""
    oi = [p["year"] for p in concepts.get("operating_income", {}).get("series", [])]
    if oi:
        return max(oi)
    years = [p["year"] for c in CONCEPTS for p in concepts.get(c, {}).get("series", [])]
    return max(years) if years else None


def freeze_one(raw: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    body = raw.get("body") or {}
    symbol = body.get("symbol")
    if raw.get("http_status") != 200:
        return symbol, {"http_status": raw.get("http_status"), "error": body.get("error")}
    data = body["data"]
    concepts = data["concepts"]
    ref = _reference_year(concepts)
    points: dict[str, list[Any]] = {}
    for name in CONCEPTS:
        for p in concepts.get(name, {}).get("series", []):
            if p["year"] == ref:
                points[name] = [p["value"], p["tag_used"]]
    ltd = [p["year"] for p in concepts.get("long_term_debt", {}).get("series", [])]
    out = {
        "source": body.get("source"),
        "taxonomy": data.get("taxonomy"),
        "currency": data.get("currency"),
        "reference_year": ref,
        "points": points,
    }
    if ltd and max(ltd) != ref:
        out["long_term_debt_last_year_served"] = max(ltd)
    return symbol, out


def freeze(paths: list[str], extra: str | None) -> dict[str, Any]:
    symbols: dict[str, Any] = {}
    origin: dict[str, str] = {}
    for path in paths:
        symbol, row = freeze_one(json.loads(Path(path).read_text(encoding="utf-8")))
        symbols[symbol] = row
        origin[symbol] = "mcp_response_file"
    if extra:
        transcribed = json.loads(Path(extra).read_text(encoding="utf-8"))
        for symbol, row in transcribed["symbols"].items():
            symbols[symbol] = row
            origin[symbol] = "transcribed_inline_response"
    missing = [s for s in PANEL if s not in symbols]
    if missing:
        raise SystemExit(f"panel incomplet : {missing}")
    return {
        "read_at": "2026-11-16",
        "tool": "ticker_fundamentals_long",
        "origin": origin,
        "symbols": {s: symbols[s] for s in PANEL},
    }


# ------------------------------------------------------------------ mesure


def _v(points: dict[str, Any], name: str) -> float | None:
    p = points.get(name)
    return None if p is None else float(p[0])


def current_debt(points: dict[str, Any]) -> tuple[float | None, str]:
    """La règle de `quality_scores.resolve_current_debt`, rejouée."""
    total = _v(points, "debt_current")
    if total is not None:
        return total, "debt_current"
    ltc, stb = _v(points, "long_term_debt_current"), _v(points, "short_term_borrowings")
    if ltc is not None and stb is None:
        return ltc, "long_term_debt_current_only"
    if stb is not None and ltc is None:
        return stb, "short_term_borrowings_only"
    if ltc is not None and stb is not None:
        return None, "current_debt_components_without_total"
    return None, "current_debt_not_reported"


def _block(value: float | None, status: str, reason: str | None = None,
           missing: list[str] | None = None, **extra: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"value": None if value is None else round(value, 4), "status": status}
    if reason:
        out["reason"] = reason
    if missing:
        out["missing_inputs"] = missing
    out.update(extra)
    return out


def ratios(points: dict[str, Any]) -> dict[str, Any]:
    oi = _v(points, "operating_income")
    da = _v(points, "depreciation_amortization")
    ie = _v(points, "interest_expense")
    ltd = _v(points, "long_term_debt")
    cash = _v(points, "cash_and_equivalents")
    cd, cd_basis = current_debt(points)

    # Couverture des intérêts.
    miss = [n for n, v in (("operating_income", oi), ("interest_expense", ie)) if v is None]
    if miss:
        cover = _block(None, "missing_inputs", missing=miss)
    elif ie <= 0:
        cover = _block(None, "undefined", "non_positive_interest_expense")
    else:
        cover = _block(oi / ie, "computed")

    # Dette / EBITDA, nette et brute.
    miss = [n for n, v in (("operating_income", oi), ("depreciation_amortization", da),
                           ("long_term_debt", ltd)) if v is None]
    net_miss = miss + (["cash_and_equivalents"] if cash is None else [])
    ebitda = oi + da if oi is not None and da is not None else None
    gross_debt = ltd + (cd or 0.0) if ltd is not None else None
    basis = {"current_debt_basis": cd_basis}

    def debt_block(debt: float | None, missing: list[str]) -> dict[str, Any]:
        if missing:
            return _block(None, "missing_inputs", missing=missing, **basis)
        if ebitda <= 0:
            return _block(None, "undefined", "non_positive_ebitda", **basis)
        return _block(debt / ebitda, "computed", **basis)

    net = debt_block(gross_debt - cash if gross_debt is not None and cash is not None else None,
                     net_miss)
    gross = debt_block(gross_debt, miss)
    return {
        "ebitda": ebitda,
        "interest_coverage": cover,
        "net_debt_to_ebitda": net,
        "gross_debt_to_ebitda": gross,
    }


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    for symbol, row in frozen["symbols"].items():
        points = row["points"]
        r = ratios(points)
        rows[symbol] = {
            "source": row["source"],
            "currency": row["currency"],
            "reference_year": row["reference_year"],
            "inputs_present": sorted(points),
            "tags": {k: v[1] for k, v in sorted(points.items())},
            "long_term_debt_last_year_served": row.get("long_term_debt_last_year_served"),
            **r,
        }

    def servable(name: str) -> list[str]:
        return [s for s, r in rows.items() if r[name]["status"] in ("computed", "undefined")]

    decision = {}
    for name in ("interest_coverage", "net_debt_to_ebitda", "gross_debt_to_ebitda"):
        ok = servable(name)
        decision[name] = {
            "servable": len(ok),
            "of": len(rows),
            "c1_passes": len(ok) >= C1_MIN_SERVABLE,
            "not_servable": sorted(set(rows) - set(ok)),
        }
    net_computed = [s for s, r in rows.items() if r["net_debt_to_ebitda"]["status"] == "computed"]
    not_reported = [s for s in net_computed
                    if rows[s]["net_debt_to_ebitda"]["current_debt_basis"] == "current_debt_not_reported"]
    decision["c2_current_debt_not_reported"] = {
        "among_net_computed": len(not_reported), "of": len(net_computed), "symbols": not_reported,
        "gross_only_with_basis": len(not_reported) * 2 > len(net_computed),
    }
    decision["c3_chain_holes"] = [
        s for s, r in rows.items()
        if "long_term_debt" not in r["inputs_present"] and "interest_expense" in r["inputs_present"]
    ]

    # Protocole §3.4 : le poids d'un exercice ajouté à `/quality`, format servi.
    sizes = {
        s: len(json.dumps({k: r[k] for k in ("interest_coverage", "net_debt_to_ebitda",
                                               "gross_debt_to_ebitda")},
                          separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        for s, r in rows.items()
    }
    decision["bytes_per_year_max"] = max(sizes.values())
    return {"protocol": "docs/phase0/ratios-solidite.md", "rows": rows, "decision": decision}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", nargs="*")
    parser.add_argument("--extra")
    parser.add_argument("--json", default=str(OUT))
    args = parser.parse_args(argv)
    if args.freeze is not None:
        frozen = freeze(args.freeze, args.extra)
        FROZEN.write_text(json.dumps(frozen, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        sys.stdout.write(f"fige : {len(frozen['symbols'])} titres\n")
        return 0
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(frozen)
    Path(args.json).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n",
                               encoding="utf-8")
    for name, d in result["decision"].items():
        sys.stdout.write(f"{name}: {json.dumps(d, ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
