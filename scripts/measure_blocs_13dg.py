"""Phase 0 de R16 — un bloc 13D/G comparé au dépôt précédent du même détenteur.

Protocole : `docs/phase0/blocs-13dg.md` (poussé avant toute lecture, `97e2e52`).
Relit le gel `docs/phase0/blocs-13dg-brut.json` : aucun réseau, aucune base,
aucun aléa, rejouable au bit près.

    python -m scripts.measure_blocs_13dg [--json <f>]
    python -m scripts.measure_blocs_13dg --freeze <transcription>

Les treize réponses de `ticker_ownership_filings` sont TOUTES arrivées en
ligne (aucune en fichier) : `--freeze` part donc de leur transcription champ
par champ (doctrine, R7-0). `schedule`, `is_amendment` et `era` n'y sont pas
recopiés : ils sont rendus par `ownership.classify_form`, la fonction même qui
les pose dans la route, et `degraded` vaut « `degraded_reason` non nul », la
règle de `build_block_row`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from app.services.committee_risks import label_key
from app.services.ownership import MAX_BLOCKS, classify_form

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "blocs-13dg-brut.json"
OUT = DOCS / "blocs-13dg.json"

#: Protocole §1.
PANEL = ("RIO", "AIXA", "AIXA.DE", "EOG", "TMDX", "TTAN", "6525.T", "RS", "MPWR", "KEX", "ARDX")
WITNESSES = ("CVI", "AAPL")


# --------------------------------------------------------------------- gel


def freeze(extra: dict[str, Any]) -> dict[str, Any]:
    fields = extra["_fields"]
    symbols: dict[str, Any] = {}
    for s in PANEL + WITNESSES:
        raw = extra[s]
        if raw["http_status"] != 200:
            symbols[s] = {k: raw.get(k) for k in ("http_status", "error", "detail")}
            continue
        rows = []
        for values in raw["rows"]:
            r = dict(zip(fields, values, strict=True))
            meta = classify_form(r["form"])
            r.update(schedule=meta["schedule"], is_amendment=meta["is_amendment"], era=meta["era"],
                     degraded=r["degraded_reason"] is not None)
            rows.append(r)
        symbols[s] = {"http_status": 200, "counts": raw["counts"], "blocks": rows}
    return {
        "read_at": "2026-11-16", "tool": "ticker_ownership_filings",
        "transcribed_inline": list(PANEL + WITNESSES),
        "issuer_cik_from_edgar_url": extra["_issuer_cik_from_edgar_url"],
        "symbols": symbols,
    }


# ------------------------------------------------------------------ mesure


def _k1(r: dict[str, Any]) -> str | None:
    return (r["holder_cik"] or "").lstrip("0") or None


def _k2(r: dict[str, Any]) -> str | None:
    return label_key(r["holder"]) if r["holder"] else None


def _readable(r: dict[str, Any]) -> bool:
    return r["percent_of_class"] is not None


def _previous(rows: list[dict[str, Any]], i: int, key: Any) -> tuple[int | None, bool]:
    """Indice du précédent par la clé, et s'il existe une autre ligne au même jour."""
    k = key(rows[i])
    if k is None:
        return None, False
    day = rows[i]["filed_date"]
    same_day = any(j != i and key(r) == k and r["filed_date"] == day for j, r in enumerate(rows))
    earlier = [j for j, r in enumerate(rows) if key(r) == k and r["filed_date"] < day]
    if not earlier:
        return None, same_day
    return max(earlier, key=lambda j: (rows[j]["filed_date"], -j)), same_day


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def measure_symbol(sym: dict[str, Any], issuer_cik: str | None) -> dict[str, Any]:
    if sym["http_status"] != 200:
        return {"covered": False, **sym}
    rows = sym["blocks"]
    full = len(rows) >= MAX_BLOCKS
    readable = [i for i, r in enumerate(rows) if _readable(r)]
    out: dict[str, Any] = {
        "covered": True,
        "M1": {
            "served": len(rows), "blocks_available": sym["counts"]["blocks_available"],
            "parse_skipped_budget": sym["counts"]["parse_skipped_budget"],
            "by_era": {e: sum(r["era"] == e for r in rows) for e in ("structured", "legacy")},
            "by_schedule": {s: sum(r["schedule"] == s for r in rows) for s in ("13D", "13G")},
            "readable": len(readable),
            "readable_with_holder_cik": sum(_k1(rows[i]) is not None for i in readable),
            "oldest_filed_date": min(r["filed_date"] for r in rows),
            "list_full": full,
        },
    }
    pairs: dict[str, dict[str, Any]] = {}
    for name, key in (("K1", _k1), ("K2", _k2)):
        found = {}
        same_day = []
        no_prev = []
        for i in readable:
            j, sd = _previous(rows, i, key)
            if sd:
                same_day.append(rows[i]["accession_number"])
            if j is None:
                if key(rows[i]) is not None:
                    no_prev.append(rows[i]["accession_number"])
                continue
            found[rows[i]["accession_number"]] = rows[j]["accession_number"]
        by_acc = {r["accession_number"]: r for r in rows}
        comparable = {a: p for a, p in found.items() if _readable(by_acc[p])}
        pairs[name] = {"found": found, "comparable": comparable, "same_day": same_day, "no_previous": no_prev}
        out[f"M2_{name}"] = {
            "readable_rows_with_key": sum(key(rows[i]) is not None for i in readable),
            "with_previous": len(found), "comparable": len(comparable),
            "previous_unreadable": len(found) - len(comparable),
        }
    # M3 (par K1, protocole) : sans précédent, liste pleine ou non
    k1_no_prev = pairs["K1"]["no_previous"]
    out["M3_K1_no_previous"] = {"list_full": len(k1_no_prev) if full else 0,
                                "list_not_full": 0 if full else len(k1_no_prev)}
    out["M3_K1_readable_without_key"] = out["M1"]["readable"] - out["M2_K1"]["readable_rows_with_key"]
    # M4 : les deux clés
    f1, f2 = pairs["K1"]["found"], pairs["K2"]["found"]
    both = sorted(set(f1) & set(f2))
    out["M4"] = {
        "K1_only": sorted(set(f1) - set(f2)), "K2_only": sorted(set(f2) - set(f1)), "both": len(both),
        "both_same_previous": sum(f1[a] == f2[a] for a in both),
    }
    # M5 : signe de Δ% contre Δactions, paires comparables par K1 (protocole) et par K2 (constat)
    by_acc = {r["accession_number"]: r for r in rows}
    for name in ("K1", "K2"):
        disagree = []
        n = 0
        for a, p in sorted(pairs[name]["comparable"].items()):
            cur, prev = by_acc[a], by_acc[p]
            if cur["aggregate_shares"] is None or prev["aggregate_shares"] is None:
                continue
            n += 1
            dp = round(cur["percent_of_class"] - prev["percent_of_class"], 6)
            ds = cur["aggregate_shares"] - prev["aggregate_shares"]
            if _sign(dp) != _sign(ds):
                disagree.append({"holder": cur["holder"], "filed": cur["filed_date"], "previous": prev["filed_date"],
                                 "percent": [prev["percent_of_class"], cur["percent_of_class"]],
                                 "shares": [prev["aggregate_shares"], cur["aggregate_shares"]]})
        out[f"M5_{name}"] = {"pairs_with_both": n, "sign_disagree": disagree}
    # M6 : bascules 13G <-> 13D par K1, et même jour
    switches = []
    for a, p in sorted(pairs["K1"]["found"].items()):
        if by_acc[a]["schedule"] != by_acc[p]["schedule"]:
            switches.append([by_acc[p]["schedule"], by_acc[a]["schedule"], by_acc[a]["filed_date"]])
    out["M6"] = {"schedule_switch_K1": switches, "same_day_K1": pairs["K1"]["same_day"]}
    # Constat hors protocole (ajouté après lecture) : le détenteur servi EST l'émetteur
    out["observed_holder_is_issuer"] = sum(
        _k1(r) is not None and _k1(r) == (issuer_cik or "").lstrip("0") for r in rows
    )
    out["observed_structured_without_numbers"] = sum(
        r["era"] == "structured" and not _readable(r) for r in rows
    )
    out["_pairs"] = {n: pairs[n]["comparable"] for n in ("K1", "K2")}
    return out


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    cik = frozen["issuer_cik_from_edgar_url"]
    per = {s: measure_symbol(frozen["symbols"][s], cik.get(s)) for s in PANEL + WITNESSES}
    cov = [s for s in PANEL + WITNESSES if per[s]["covered"]]
    panel_cov = [s for s in PANEL if per[s]["covered"]]

    def tot(path: tuple[str, str], syms: list[str]) -> int:
        return sum(per[s][path[0]][path[1]] for s in syms)

    c1_fail = sorted(s for s in WITNESSES if per[s]["M2_K1"]["comparable"] == 0)
    k1_only = sum(len(per[s]["M4"]["K1_only"]) for s in cov)
    k2_only = sum(len(per[s]["M4"]["K2_only"]) for s in cov)
    both = sum(per[s]["M4"]["both"] for s in cov)
    both_same = sum(per[s]["M4"]["both_same_previous"] for s in cov)
    c3_fail = sorted(s for s in panel_cov if per[s]["M3_K1_no_previous"]["list_full"])
    return {
        "symbols": per,
        "panel": {
            "covered": panel_cov,
            "out_of_coverage": [s for s in PANEL if not per[s]["covered"]],
            "rows_served": tot(("M1", "served"), panel_cov),
            "rows_readable": tot(("M1", "readable"), panel_cov),
            "rows_readable_with_holder_cik": tot(("M1", "readable_with_holder_cik"), panel_cov),
            "K1_comparable": tot(("M2_K1", "comparable"), panel_cov),
            "K2_comparable": tot(("M2_K2", "comparable"), panel_cov),
            "K2_with_previous": tot(("M2_K2", "with_previous"), panel_cov),
            "K2_previous_unreadable": tot(("M2_K2", "previous_unreadable"), panel_cov),
            "K2_sign_disagree": sum(len(per[s]["M5_K2"]["sign_disagree"]) for s in panel_cov),
            "K2_pairs_with_both": sum(per[s]["M5_K2"]["pairs_with_both"] for s in panel_cov),
        },
        "verdict": {
            "C1_witnesses_find_a_pair": not c1_fail,
            "C1_failing": c1_fail,
            "C2_keys_agree": k1_only == 0 and k2_only == 0 and both_same == both,
            "C2_counts": {"K1_only": k1_only, "K2_only": k2_only, "both": both, "both_same_previous": both_same},
            "C3_depth_never_cuts": not c3_fail,
            "C3_failing": c3_fail,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path, default=OUT)
    ap.add_argument("--freeze", type=Path)
    args = ap.parse_args(argv)
    if args.freeze:
        frozen = freeze(json.loads(args.freeze.read_text(encoding="utf-8")))
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        n = sum(len(v.get("blocks", [])) for v in frozen["symbols"].values())
        sys.stdout.write(f"fige : {n} lignes\n")
        return 0
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    v = result["verdict"]
    sys.stdout.write(
        f"C1 {v['C1_witnesses_find_a_pair']} {v['C1_failing']} | "
        f"C2 {v['C2_keys_agree']} {v['C2_counts']} | "
        f"C3 {v['C3_depth_never_cuts']} {v['C3_failing']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
