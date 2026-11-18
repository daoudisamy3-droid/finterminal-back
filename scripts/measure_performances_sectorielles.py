"""Phase 0 de F12 — les performances des onze secteurs (ETF SPDR).

Protocole : `docs/phase0/performances-sectorielles.md` (§0 à §4 commités avant
la lecture, `3648f6e`). Relit le gel `docs/phase0/performances-sectorielles-gel.json`,
recopié des payloads `ticker_ohlcv(period="1y")` et `markets_sector(key)` du MCP
FinTerminal : aucun réseau, aucune base, rejouable au bit près.

    python -m scripts.measure_performances_sectorielles [--json <f>]
    python -m scripts.measure_performances_sectorielles --freeze <payload> ... --sectors <f> --read-at <iso>

Sort en 3 sans rien écrire si le gel manque.
"""

from __future__ import annotations

import argparse
import calendar
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
FROZEN = DOCS / "performances-sectorielles-gel.json"
OUT = DOCS / "performances-sectorielles.json"

#: Protocole §1 : les onze ETF sectoriels SPDR, un par secteur GICS.
PANEL = (
    "XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY",
)
#: Protocole §3.
C1_MIN_SESSIONS = 245
C1_MAX_AGE_DAYS = 5
C1_FAIL_BELOW = 9
C5_MAX_BYTES = 8 * 1024
#: Un split mal ajusté se voit comme un saut d'un facteur 2 ; une séance réelle
#: d'ETF sectoriel ne bouge pas de 20 %.
SPLIT_JUMP_MAX = 0.20


def _compact(obj: Any) -> int:
    """Taille au format SERVI (JSON compact), cf. la doctrine."""
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())


def minus_months(d: date, months: int) -> date:
    """`d` moins `months` mois calendaires, jour borné à la fin du mois."""
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


HORIZONS = {
    "day": None,
    "week": lambda d: d - timedelta(days=7),
    "month": lambda d: minus_months(d, 1),
    "year": lambda d: minus_months(d, 12),
}


def reference(rows: list[tuple[date, float]], i_d: int, horizon: str) -> dict[str, Any]:
    """La séance `R` de l'horizon (protocole §2), ou son absence nommée."""
    if horizon == "day":
        if i_d == 0:
            return {"date": None, "reason": "no_prior_session"}
        return {"date": rows[i_d - 1][0], "close": rows[i_d - 1][1]}
    bound = HORIZONS[horizon](rows[i_d][0])
    candidates = [r for r in rows[: i_d + 1] if r[0] <= bound]
    if not candidates:
        return {
            "date": None,
            "bound": bound,
            "reason": "window_starts_after_bound",
            "missing_days": (rows[0][0] - bound).days,
        }
    return {"date": candidates[-1][0], "close": candidates[-1][1]}


def measure(gel: dict[str, Any]) -> dict[str, Any]:
    read_at = datetime.fromisoformat(gel["read_at"].replace("Z", "+00:00")).date()
    out: dict[str, Any] = {"read_at": gel["read_at"], "etfs": {}}

    # --- C1, C2, C3 par ETF -------------------------------------------------
    c1_ok = c2_ok = 0
    split_checks: list[dict[str, Any]] = []
    for sym in PANEL:
        e = gel["etfs"].get(sym)
        if e is None:
            out["etfs"][sym] = {"served": False}
            continue
        rows = [(date.fromisoformat(r[0]), r[1]) for r in e["rows"]]
        partial = e.get("partial_last")
        # D = dernière séance COMPLÈTE : la bougie nommée en cours par le bloc
        # `partial_candles` du payload est écartée, et dite.
        i_d = len(rows) - 1
        if partial and rows[i_d][0].isoformat() == partial:
            i_d -= 1
        d = rows[i_d][0]
        age = (read_at - rows[-1][0]).days
        c1 = len(rows) >= C1_MIN_SESSIONS and age < C1_MAX_AGE_DAYS
        c1_ok += c1
        perf: dict[str, Any] = {}
        for h in HORIZONS:
            ref = reference(rows, i_d, h)
            if ref.get("date") is None:
                perf[h] = {
                    "value": None,
                    "reason": ref["reason"],
                    **({"bound": ref["bound"].isoformat(),
                        "missing_days": ref["missing_days"]} if "bound" in ref else {}),
                }
            else:
                perf[h] = {
                    "value": round(rows[i_d][1] / ref["close"] - 1, 6),
                    "ref_date": ref["date"].isoformat(),
                }
        c2 = perf["year"]["value"] is not None
        c2_ok += c2
        for sd, factor in e.get("splits", []):
            j = next(k for k, r in enumerate(rows) if r[0].isoformat() == sd)
            jump = rows[j][1] / rows[j - 1][1] - 1
            split_checks.append({
                "symbol": sym, "date": sd, "factor": factor,
                "close_before": rows[j - 1][1], "close_on": rows[j][1],
                "move": round(jump, 6), "adjusted": abs(jump) < SPLIT_JUMP_MAX,
            })
        out["etfs"][sym] = {
            "served": True,
            "sessions": len(rows),
            "first": rows[0][0].isoformat(),
            "last": rows[-1][0].isoformat(),
            "partial_last": partial,
            "d": d.isoformat(),
            "age_days": age,
            "c1": c1,
            "c2": c2,
            "dividends": len(e.get("dividends", [])),
            "perf": perf,
        }
    out["c1"] = {
        "passing": c1_ok, "of": len(PANEL),
        "verdict": "passe" if c1_ok == len(PANEL)
        else ("passe_avec_null" if c1_ok >= C1_FAIL_BELOW else "echoue"),
    }
    out["c2"] = {
        "passing": c2_ok, "of": len(PANEL),
        "verdict": "passe" if c2_ok == len(PANEL) else "echoue",
        "missing_days": sorted({
            v["perf"]["year"].get("missing_days")
            for v in out["etfs"].values() if v.get("served") and not v["c2"]
        }),
    }
    rules = {gel["etfs"][s]["adjustment_rule"] for s in PANEL if s in gel["etfs"]}
    out["c3"] = {
        "adjustment_rules": sorted(rules),
        "etfs_with_dividends": sum(
            1 for s in PANEL if gel["etfs"].get(s, {}).get("dividends")
        ),
        "split_checks": split_checks,
        "splits_adjusted": all(c["adjusted"] for c in split_checks),
        "label": "rendement, distributions reinvesties"
        if rules == {"source_adj_close"} else None,
    }

    # --- C4 : la bijection ETF SPDR <-> secteur Yahoo, lue dans `top_etfs` ---
    where: dict[str, list[str]] = {s: [] for s in PANEL}
    for key, sec in gel["sectors"].items():
        for sym in sec["top_etfs"]:
            if sym in where:
                where[sym].append(key)
    per_sector = {
        key: [s for s in PANEL if key in where[s]] for key in gel["sectors"]
    }
    pairs = {s: v[0] for s, v in where.items() if len(v) == 1}
    bij = (
        len(pairs) == len(PANEL)
        and all(len(v) == 1 for v in per_sector.values())
        and len(gel["sectors"]) == len(PANEL)
    )
    out["c4"] = {
        "pairs": pairs,
        "unmatched_etfs": sorted(s for s, v in where.items() if len(v) != 1),
        "unmatched_sectors": sorted(k for k, v in per_sector.items() if len(v) != 1),
        "rank_in_top_etfs": {
            s: gel["sectors"][k]["top_etfs"].index(s) + 1 for s, k in pairs.items()
        },
        "verdict": "passe" if bij else "echoue",
    }

    # --- C5 : un payload de F12-1 construit sur les lignes réelles ----------
    sample = {
        "as_of": max(v["d"] for v in out["etfs"].values() if v.get("served")),
        "basis": out["c3"]["label"],
        "sectors": [
            {
                "symbol": s,
                "yahoo_sector": pairs.get(s),
                "yahoo_market_weight": gel["sectors"].get(pairs.get(s), {}).get("market_weight"),
                "d": out["etfs"][s]["d"],
                "perf": out["etfs"][s]["perf"],
            }
            for s in PANEL if out["etfs"][s].get("served")
        ],
    }
    size = _compact(sample)
    out["c5"] = {"bytes": size, "max": C5_MAX_BYTES,
                 "verdict": "passe" if size <= C5_MAX_BYTES else "echoue"}
    return out


def freeze(paths: list[str], sectors_path: str, read_at: str) -> dict[str, Any]:
    etfs: dict[str, Any] = {}
    for p in paths:
        b = json.loads(Path(p).read_text(encoding="utf-8"))["body"]
        rows = b["data"]
        last = (b.get("partial_candles") or {}).get("last") or {}
        etfs[b["symbol"]] = {
            "source": b["source"],
            "bytes": Path(p).stat().st_size,
            "adjustment_rule": (b.get("adjustment_rule") or {}).get("default"),
            "partial_last": last.get("bucket_start"),
            "rows": [[r["Date"][:10], round(r["Close"], 6)] for r in rows],
            "dividends": [[r["Date"][:10], r["Dividends"]] for r in rows if r["Dividends"]],
            "splits": [[r["Date"][:10], r["Stock Splits"]] for r in rows if r["Stock Splits"]],
        }
    sectors = json.loads(Path(sectors_path).read_text(encoding="utf-8"))
    return {"read_at": read_at, "etfs": etfs, "sectors": sectors}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(OUT))
    ap.add_argument("--freeze", nargs="*")
    ap.add_argument("--sectors")
    ap.add_argument("--read-at")
    a = ap.parse_args(argv)
    if a.freeze:
        if not (a.sectors and a.read_at):
            sys.stderr.write("--freeze exige --sectors et --read-at\n")
            return 2
        gel = freeze(a.freeze, a.sectors, a.read_at)
        FROZEN.write_text(
            json.dumps(gel, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        sys.stdout.write(f"gel ecrit : {len(gel['etfs'])} ETF\n")
        return 0
    if not FROZEN.exists():
        sys.stderr.write("gel absent : rien a mesurer\n")
        return 3
    res = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    Path(a.json).write_text(
        json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    for c in ("c1", "c2", "c4", "c5"):
        sys.stdout.write(f"{c}: {res[c]['verdict']}\n")
    sys.stdout.write(f"c3: {res['c3']['adjustment_rules']} label={res['c3']['label']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
