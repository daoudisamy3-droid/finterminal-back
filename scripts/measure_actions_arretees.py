"""Phase 0 de la dette D165 — la série des actions de clôture s'arrête avant le dernier exercice.

Protocole : `docs/phase0/actions-cloture-arretees.md` (commité avant la lecture).

    python -m scripts.measure_actions_arretees --archive mesures/companyfacts.zip

Réseau : SEC (`company_tickers.json`) seulement, sous le User-Agent du poste, jamais
imprimé. Erreur réseau persistante : sortie 3, rien d'écrit.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from app.services import relative_valuation as rv
from app.services import xbrl_facts as xf
from app.services.quality_scores import DOMESTIC_ANNUAL_FORMS, _Series
from scripts import measure_capitalisation_sans_actions as d31

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "actions-cloture-arretees.json"
COVER = "EntityCommonStockSharesOutstanding"
NEAR = 0.10
COVER_MAX_DAYS, QUARTER_MAX_DAYS = 150, 240
MIN_ISSUERS, K_SHARE, MIN_COMMON = 30, 0.90, 3
RULES = ("R1", "R2", "R3")


def _days(later: str, earlier: str) -> int:
    return (date.fromisoformat(later[:10]) - date.fromisoformat(earlier[:10])).days


def near(a: float, b: float) -> bool:
    return b > 0 and abs(a / b - 1) <= NEAR


def _cover_rows(raw: dict[str, Any]) -> list[dict[str, Any]]:
    node = ((raw.get("facts") or {}).get("dei") or {}).get(COVER) or {}
    return [r for r in (node.get("units") or {}).get("shares") or ()
            if r.get("val") and r.get("end") and r.get("filed") and r.get("accn")]


def annual_cover(raw: dict[str, Any], period_end: str) -> float | None:
    values = {float(r["val"]) for r in _cover_rows(raw)
              if xf._is_annual_report(r) and 0 < _days(r["end"], period_end) <= COVER_MAX_DAYS}
    return values.pop() if len(values) == 1 else None


def next_quarter_cover(raw: dict[str, Any], filed: str) -> float | None:
    rows = [r for r in _cover_rows(raw)
            if r.get("form") == "10-Q" and 0 < _days(r["filed"], filed) <= QUARTER_MAX_DAYS]
    if not rows:
        return None
    first = min(rows, key=lambda r: (r["filed"], r["accn"]))["accn"]
    values = {float(r["val"]) for r in rows if r["accn"] == first}
    return values.pop() if len(values) == 1 else None


def read_issuer(raw: dict[str, Any], judge_raw: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """La ligne d'un émetteur ; `kind` : `stopped` (population) ou `served` (témoin).

    `judge_raw` : l'archive où lire le juge quand `raw` est arrêté à une date passée (D166)."""
    series = _Series(xf.extract_fundamentals(raw))
    series.diluted_count_confirmed = False  # la base d'AVANT D166, pour que la sonde se rejoue
    years = [y for name in ("net_income", "stockholders_equity") for y in (series.values.get(name) or {})]
    if not years or rv.share_count_concept(series) != (rv.SHARES_END, None):
        return None
    latest = max(years)
    closing = series.point(rv.SHARES_END, latest)
    point = closing or series.point(rv.SHARES_DILUTED, latest)
    if not point or not point.get("value") or point["value"] <= 0 or not point.get("filed"):
        return None
    if str(point.get("form") or "") not in DOMESTIC_ANNUAL_FORMS:
        return None
    value = float(point["value"])
    judge = next_quarter_cover(judge_raw or raw, point["filed"])
    if closing:
        return {"kind": "served", "right": near(value, judge) if judge else None}
    ends, diluted = series.values[rv.SHARES_END], series.values[rv.SHARES_DILUTED]
    common = [near(float(diluted[y]), float(ends[y])) for y in sorted(ends) if y in diluted]
    cover = annual_cover(raw, point["end"])
    confirmed = cover is not None and near(value, cover)
    coherent = len(common) >= MIN_COMMON and sum(common) >= K_SHARE * len(common)
    return {
        "kind": "stopped", "year": latest, "lag": latest - max(ends), "diluted": value,
        "cover": cover, "judge": judge, "right": near(value, judge) if judge else None,
        "common_years": len(common), "common_near": sum(common),
        "rules": [r for r, held in zip(RULES, (True, confirmed, confirmed and coherent)) if held],
    }


def _share(hits: int, total: int) -> float | None:
    return round(hits / total, 4) if total else None


def judge_rule(rows: list[dict[str, Any]], rule: str) -> dict[str, Any]:
    covered = [r for r in rows if rule in r["rules"]]
    judged = [r for r in covered if r["right"] is not None]
    right = sum(r["right"] for r in judged)
    pairs, close = sum(r["common_years"] for r in covered), sum(r["common_near"] for r in covered)
    bsx = next((r for r in covered if r["symbol"] == "BSX"), None)
    out = {"covered": len(covered), "judged": len(judged), "right": right, "K1_share": _share(right, len(judged)),
           "pairs": pairs, "pairs_near": close, "K2_share": _share(close, pairs)}
    out["K0"] = len(judged) >= MIN_ISSUERS
    out["K1"] = out["K1_share"] is not None and out["K1_share"] >= K_SHARE
    out["K2"] = out["K2_share"] is not None and out["K2_share"] >= K_SHARE
    out["K3"] = bool(bsx and bsx["right"])
    out["passes"] = all(out[k] for k in ("K0", "K1", "K2", "K3"))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    counts: Counter[str] = Counter()
    rows: list[dict[str, Any]] = []
    control: Counter[str] = Counter()
    with zipfile.ZipFile(args.archive) as zf:
        try:
            scope = asyncio.run(d31.read_scope(set(zf.namelist())))
        except d31.NetworkDown as exc:
            sys.stdout.write(f"reseau: {exc} -- sortie 3, rien d'ecrit\n")
            return 3
        for symbol, cik in scope:
            counts["scope"] += 1
            try:
                row = read_issuer(json.loads(zf.read(f"CIK{cik:010d}.json")))
            except Exception as exc:  # noqa: BLE001 - compté et nommé
                counts[f"unreadable_{type(exc).__name__}"] += 1
                continue
            if row is None:
                continue
            if row["kind"] == "served":
                control["all"] += 1
                if row["right"] is not None:
                    control["judged"] += 1
                    control["right"] += row["right"]
                continue
            rows.append({"symbol": symbol, **row})
    rules = {rule: judge_rule(rows, rule) for rule in RULES}
    retained = next((rule for rule in RULES if rules[rule]["passes"]), None)
    result = {
        "protocol": "docs/phase0/actions-cloture-arretees.md",
        "counts": {**counts, "population": len(rows), "no_judge": sum(r["right"] is None for r in rows),
                   "no_cover": sum(r["cover"] is None for r in rows)},
        "lag": dict(sorted(Counter(r["lag"] for r in rows).items())),
        "rules": rules, "retained": retained,
        "control_period_end_count": {**control, "share": _share(control["right"], control["judged"])},
        "lines": sorted(rows, key=lambda r: r["symbol"]),
    }
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: v for k, v in result.items() if k != "lines"}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
