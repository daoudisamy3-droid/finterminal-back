"""Phase 0 de R13 — dilution à venir : étagère S-3 et programme ATM.

Protocole : `docs/phase0/dilution.md` (commité avant toute lecture, `f7e97cd`).
Relit le gel `docs/phase0/dilution-brut.json` : aucun réseau, aucune base,
aucun aléa, rejouable au bit près. Aucun document n'est lu : la sonde compte
des lignes d'index et des résultats de recherche plein texte.

    python -m scripts.measure_dilution [--json <f>]
    python -m scripts.measure_dilution --freeze-index <réponse MCP>... \\
        --freeze-search <réponse MCP>... --extra <f>

`--freeze-*` réécrit le gel à partir des réponses brutes de `ticker_filings`
et `ticker_filings_search` enregistrées par le client MCP, en ne gardant que
les champs du protocole §2. `--extra` porte ce qui n'est PAS arrivé en
fichier : les réponses non 200 de l'index (`_index`) et les recherches
arrivées en ligne, transcrites (doctrine, R7-0).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "dilution-brut.json"
OUT = DOCS / "dilution.json"

#: Protocole §1.
PANEL = ("RIO", "AIXA", "AIXA.DE", "EOG", "TMDX", "TTAN", "6525.T", "RS", "MPWR", "KEX", "ARDX")
CONTROLS = ("MSTR", "RIOT")
#: Protocole §2.
WINDOW_START = "2023-11-16"
WINDOW_END = "2026-11-16"
SHELF_FORMS = frozenset(
    "S-3 S-3/A S-3ASR S-3MEF S-3D S-3DPOS F-3 F-3/A F-3ASR".split() + ["POS AM", "EFFECT"]
)
REGISTRATION_FORMS = ("S-3", "S-3ASR", "F-3", "F-3ASR")
QUERIES = ('"at-the-market"', '"at the market offering"')
PERIODIC_OR_CURRENT = frozenset(("10-K", "10-Q", "8-K"))


def _in_window(d: str) -> bool:
    return WINDOW_START <= d <= WINDOW_END


def _is_prospectus(form: str) -> bool:
    return form.startswith("424B")


# --------------------------------------------------------------------- gel


def freeze_index(raw: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    body = raw.get("body") or {}
    symbol = body.get("symbol") or raw.get("symbol")
    if raw.get("http_status") != 200:
        return symbol, {"http_status": raw.get("http_status"), "error": raw.get("error"),
                        "detail": raw.get("detail")}
    recent = body["data"]["filings"]["recent"]
    rows = [
        {"form": recent["form"][i], "filingDate": recent["filingDate"][i],
         "accessionNumber": recent["accessionNumber"][i], "fileNumber": recent["fileNumber"][i]}
        for i in range(len(recent["form"]))
        if (recent["form"][i] in SHELF_FORMS or _is_prospectus(recent["form"][i]))
        and _in_window(recent["filingDate"][i])
    ]
    return symbol, {"http_status": 200, "recent_rows": len(recent["form"]),
                    "oldest_filing_date": min(recent["filingDate"]), "rows": rows}


def freeze_search(raw: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    body = raw["body"]
    data = body["data"]
    phrase = data["query"]["query"]["bool"]["must"][0]["match_phrase"]["doc_text"]
    hits = data["hits"]
    kept = [
        [h["_source"]["adsh"], h["_source"]["form"], h["_source"]["root_forms"][0],
         h["_source"]["file_date"]]
        for h in hits["hits"] if _in_window(h["_source"]["file_date"])
    ]
    return body["symbol"], f'"{phrase}"', {
        "total": hits["total"]["value"], "relation": hits["total"]["relation"],
        "returned": len(hits["hits"]), "hits": kept,
    }


# ------------------------------------------------------------------ mesure


def _union(searches: dict[str, Any]) -> dict[str, list[str]]:
    """Q1 ∪ Q2 par `adsh` : un document par dépôt, sa forme et sa date."""
    docs: dict[str, list[str]] = {}
    for q in QUERIES:
        for adsh, form, root, day in searches[q]["hits"]:
            docs.setdefault(adsh, [form, root, day])
    return docs


def measure_symbol(index: dict[str, Any], searches: dict[str, Any] | None) -> dict[str, Any]:
    if index["http_status"] != 200:
        return {"covered": False, "http_status": index["http_status"],
                "error": index.get("error"), "detail": index.get("detail")}
    rows = index["rows"]
    shelf = [r for r in rows if r["form"] in SHELF_FORMS]
    regs = sorted((r for r in rows if r["form"] in REGISTRATION_FORMS), key=lambda r: r["filingDate"])
    prospectus: dict[str, int] = {}
    for r in rows:
        if _is_prospectus(r["form"]):
            prospectus[r["form"]] = prospectus.get(r["form"], 0) + 1
    out: dict[str, Any] = {
        "covered": True,
        "truncated": index["oldest_filing_date"] > WINDOW_START,
        "M1_shelf_forms": {f: sum(r["form"] == f for r in shelf) for f in sorted({r["form"] for r in shelf})},
        "M1_latest_registration": (
            {k: regs[-1][k] for k in ("form", "filingDate", "fileNumber")} if regs else None
        ),
        "M1_has_s3asr": any(r["form"] == "S-3ASR" for r in regs),
        "M2_prospectus_forms": dict(sorted(prospectus.items())),
    }
    docs = _union(searches)
    by_root: dict[str, int] = {}
    for _, root, _ in docs.values():
        by_root[root] = by_root.get(root, 0) + 1
    p_docs = sorted((d[2], a) for a, d in docs.items() if _is_prospectus(d[1]))
    out["M3_documents"] = len(docs)
    out["M3_by_root_form"] = dict(sorted(by_root.items()))
    out["M3_prospectus_documents"] = [{"file_date": d, "adsh": a} for d, a in p_docs]
    # un 424B trouvé au plein texte doit aussi être dans l'index (même dépôt)
    index_adsh = {r["accessionNumber"] for r in rows}
    out["M3_prospectus_missing_from_index"] = [a for _, a in p_docs if a not in index_adsh]
    out["M4_mention_without_prospectus"] = bool(docs) and not p_docs and all(
        d[1] in PERIODIC_OR_CURRENT for d in docs.values()
    )
    out["M4_roots_without_prospectus"] = sorted(by_root) if docs and not p_docs else []
    out["C3_complete"] = {
        q: searches[q]["relation"] == "eq" and searches[q]["returned"] == searches[q]["total"]
        for q in QUERIES
    }
    return out


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    per = {
        s: measure_symbol(frozen["index"][s], frozen["search"].get(s))
        for s in PANEL + CONTROLS
    }
    covered = [s for s in PANEL + CONTROLS if per[s]["covered"]]
    c1_fail = sorted(s for s in covered if per[s]["truncated"])
    c2_fail = sorted(s for s in CONTROLS if not per[s]["M3_prospectus_documents"])
    c3_fail = sorted(s for s in covered if not all(per[s]["C3_complete"].values()))
    panel_cov = [s for s in PANEL if per[s]["covered"]]
    return {
        "window": [WINDOW_START, WINDOW_END],
        "queries": list(QUERIES),
        "symbols": per,
        "panel": {
            "covered": panel_cov,
            "out_of_coverage": [s for s in PANEL if not per[s]["covered"]],
            "with_registration": sorted(s for s in panel_cov if per[s]["M1_latest_registration"]),
            "with_prospectus_hit": sorted(s for s in panel_cov if per[s]["M3_prospectus_documents"]),
            "with_any_hit": sorted(s for s in panel_cov if per[s]["M3_documents"]),
            "M4_mention_without_prospectus": sorted(
                s for s in panel_cov if per[s]["M3_documents"] and not per[s]["M3_prospectus_documents"]
            ),
        },
        "verdict": {
            "C1_shelf_readable_from_index": not c1_fail,
            "C1_failing": c1_fail,
            "C2_atm_found_by_full_text": not c2_fail,
            "C2_failing": c2_fail,
            "C3_search_complete": not c3_fail,
            "C3_failing": c3_fail,
        },
    }


def main(argv: list[str] | None = None) -> int:
    # `@fichier` : une liste d'arguments par ligne (chemins MCP trop longs pour la console)
    ap = argparse.ArgumentParser(fromfile_prefix_chars="@")
    ap.add_argument("--json", type=Path, default=OUT)
    ap.add_argument("--freeze-index", nargs="+", type=Path)
    ap.add_argument("--freeze-search", nargs="*", type=Path, default=[])
    ap.add_argument("--extra", type=Path)
    args = ap.parse_args(argv)
    if args.freeze_index:
        index: dict[str, Any] = {}
        search: dict[str, dict[str, Any]] = {}
        for p in args.freeze_index:
            s, e = freeze_index(json.loads(p.read_text(encoding="utf-8")))
            index[s] = e
        for p in args.freeze_search:
            s, q, e = freeze_search(json.loads(p.read_text(encoding="utf-8")))
            search.setdefault(s, {})[q] = e
        transcribed: dict[str, list[str]] = {}
        if args.extra:
            extra = json.loads(args.extra.read_text(encoding="utf-8"))
            for s, raw in extra.get("_index", {}).items():
                index[s] = freeze_index(raw)[1]
            for s, qs in extra.items():
                if s.startswith("_"):
                    continue
                for q, e in qs.items():
                    search.setdefault(s, {})[q] = {k: e[k] for k in ("total", "relation", "returned", "hits")}
                    transcribed.setdefault(s, []).append(q)
        missing_index = [s for s in PANEL + CONTROLS if s not in index]
        missing_search = [
            f"{s} {q}" for s in PANEL + CONTROLS
            if index.get(s, {}).get("http_status") == 200 for q in QUERIES if q not in search.get(s, {})
        ]
        if missing_index or missing_search:
            sys.stdout.write(f"manquants : index {missing_index} recherche {missing_search}\n")
            return 2
        frozen = {
            "read_at": "2026-11-16", "tools": ["ticker_filings", "ticker_filings_search"],
            "window": [WINDOW_START, WINDOW_END],
            "transcribed_inline": {s: sorted(v) for s, v in sorted(transcribed.items())},
            "index": {s: index[s] for s in PANEL + CONTROLS},
            "search": {s: search[s] for s in PANEL + CONTROLS if s in search},
        }
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"fige : {sum(len(e.get('rows', [])) for e in index.values())} lignes d'index\n")
        return 0
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    v = result["verdict"]
    sys.stdout.write(
        f"C1 {v['C1_shelf_readable_from_index']} {v['C1_failing']} | "
        f"C2 {v['C2_atm_found_by_full_text']} {v['C2_failing']} | "
        f"C3 {v['C3_search_complete']} {v['C3_failing']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
