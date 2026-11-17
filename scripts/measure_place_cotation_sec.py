"""Phase 0 de R30 — la place de cotation officielle dans la recherche.

Protocole : `docs/phase0/place-cotation-sec.md` (commité avant la lecture,
`f7ad77c`). Relit les points figés `docs/phase0/place-cotation-sec-brut.json`
(transcrits des réponses MCP de `symbol_search` et `ticker_profile`) : aucun
réseau, aucune base, rejouable au bit près.

    python -m scripts.measure_place_cotation_sec [--json <f>]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
FROZEN = DOCS / "place-cotation-sec-brut.json"
OUT = DOCS / "place-cotation-sec.json"

#: Protocole §2 — code Yahoo vers libellé SEC, fixé avant la lecture.
YAHOO_TO_SEC = {
    "NYQ": "NYSE",
    "NMS": "Nasdaq", "NGM": "Nasdaq", "NCM": "Nasdaq", "NAS": "Nasdaq",
    "PNK": "OTC", "OQB": "OTC", "OQX": "OTC", "OEM": "OTC", "OBB": "OTC",
    "BTS": "CBOE", "CBO": "CBOE",
}
#: Les deux raisons d'absence que le protocole §3 (C2) compte comme « la SEC
#: ne connaît pas la ligne ». Toute autre raison veut dire que la SEC n'a pas
#: été interrogée : comptée à part, jamais confondue.
SEC_SAYS_ABSENT = "not_in_sec_ticker_table"


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    searches = frozen["searches"]
    profiles = frozen["profiles"]

    agree: list[str] = []
    disagree: list[dict[str, Any]] = []
    unmapped: list[dict[str, Any]] = []
    sec_absent: list[dict[str, Any]] = []
    not_asked: list[dict[str, Any]] = []
    sec_only: list[dict[str, Any]] = []
    calls_per_query: dict[str, int] = {}
    ciks: set[str] = set()

    for query, rows in searches.items():
        calls_per_query[query] = len(rows)
        served = {r["symbol"] for r in rows}
        seen_sec: dict[str, str | None] = {}
        for row in rows:
            sym = row["symbol"]
            prof = profiles[sym]
            if prof["listings"] is None:
                entry = {"query": query, "symbol": sym, "reason": prof["reason"],
                         "quote_type": row["quote_type"]}
                (sec_absent if prof["reason"] == SEC_SAYS_ABSENT else not_asked).append(entry)
                continue
            ciks.add(prof["cik"])
            pairs = {p["ticker"]: p["exchange"] for p in prof["listings"]}
            seen_sec.update(pairs)
            if sym not in pairs:
                sec_absent.append({"query": query, "symbol": sym,
                                   "reason": "listings_without_symbol",
                                   "quote_type": row["quote_type"]})
                continue
            expected = YAHOO_TO_SEC.get(row["exchange_code"])
            if expected is None:
                unmapped.append({"symbol": sym, "yahoo": row["exchange_code"],
                                 "sec": pairs[sym]})
            elif expected == pairs[sym]:
                agree.append(sym)
            else:
                disagree.append({"symbol": sym, "yahoo": row["exchange_code"],
                                 "expected": expected, "sec": pairs[sym]})
        for ticker, exchange in seen_sec.items():
            if ticker not in served:
                sec_only.append({"query": query, "ticker": ticker, "exchange": exchange})

    n_us = sum(calls_per_query.values())
    no_disagreement = not disagree
    c2_empty = not sec_absent
    return {
        "protocol": "docs/phase0/place-cotation-sec.md",
        "queries": len(searches),
        "us_listings": n_us,
        "C1": {"agree": len(agree), "disagree": disagree, "unmapped": unmapped,
               "compared": len(agree) + len(disagree) + len(unmapped)},
        "C2": {"sec_says_absent": sec_absent, "sec_not_asked": not_asked},
        "C3": {"sec_only": sec_only},
        "C4": {"submissions_calls_per_query": calls_per_query,
               "max_calls_one_query": max(calls_per_query.values()),
               "total_calls": n_us, "distinct_ciks": len(ciks)},
        "decision": {
            "c1_no_disagreement": no_disagreement,
            "c2_empty": c2_empty,
            "close_without_code": no_disagreement and c2_empty,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(OUT))
    args = ap.parse_args(argv)
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(frozen)
    Path(args.json).write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    sys.stdout.write(
        f"C1 accords {result['C1']['agree']}/{result['C1']['compared']}, "
        f"desaccords {len(result['C1']['disagree'])} ; "
        f"C2 absentes {len(result['C2']['sec_says_absent'])}, "
        f"non interrogees {len(result['C2']['sec_not_asked'])} ; "
        f"C3 {len(result['C3']['sec_only'])} ; "
        f"clore sans code : {result['decision']['close_without_code']}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
