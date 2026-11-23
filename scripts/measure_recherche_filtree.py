"""Phase 0 de R19 — la recherche de dépôts filtrée par formulaire, item et dates.

Protocole : `docs/phase0/recherche-filtree.md` (poussé avant ce script). Deux temps :

    python -m scripts.measure_recherche_filtree --fetch   # réseau SEC, fige
    python -m scripts.measure_recherche_filtree           # relit le gel

`--fetch` exige `SEC_EDGAR_USER_AGENT` dans l'environnement du poste (jamais
imprimée) et sort en 3 sans rien écrire si la variable manque ou si la SEC ne
répond pas en 200 : un refus réseau ne doit jamais se lire « aucun dépôt ».
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "recherche-filtree-brut.json"
OUT = DOCS / "recherche-filtree.json"

#: Protocole §1.
PANEL = ("EOG", "CRWD", "MSTR", "JPM")
WINDOW = ("2023-11-23", "2026-11-23")
EFTS = "https://efts.sec.gov/LATEST/search-index"
TICKERS = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik}.json"
PAGE = 100
MAX_PAGES = 30
ITEM = "5.02"
#: Protocole §2.
C2_MIN = 0.99
CEILING = 200_000


class Refused(Exception):
    """La SEC n'a pas répondu en 200 : rien ne s'écrit."""


def compact_size(body: Any) -> int:
    return len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def items_of(raw: Any) -> list[str]:
    """Les items d'un 8-K, triés : liste EFTS ou chaîne « 5.02,9.01 » de l'index."""
    if not raw:
        return []
    parts = raw if isinstance(raw, list) else str(raw).split(",")
    return sorted({p.strip() for p in parts if p and p.strip()})


# ------------------------------------------------------------------ lecture


def _get(client: Any, url: str, params: dict[str, Any] | None = None) -> Any:
    import httpx

    for attempt in (1, 2):  # un document en erreur réseau se relit une fois (DNS du poste)
        try:
            resp = client.get(url, params=params, timeout=60)
        except httpx.HTTPError as exc:
            if attempt == 2:
                raise Refused(f"SEC injoignable : {type(exc).__name__}") from exc
            time.sleep(3)
            continue
        if resp.status_code != 200:
            raise Refused(f"SEC en {resp.status_code} sur {url.split('/')[2]}")
        time.sleep(0.15)  # sous les 10 requêtes par seconde de la SEC
        return resp.json()
    raise Refused("inatteignable")


def freeze_query(pages: list[dict[str, Any]]) -> dict[str, Any]:
    first = pages[0]["hits"]
    hits = [h for p in pages for h in p["hits"]["hits"]]
    return {
        "total": first["total"]["value"], "relation": first["total"]["relation"],
        "returned": len(hits), "pages": len(pages),
        "page_bytes": [compact_size(p) for p in pages],
        "hits": [[h["_id"], h["_source"]["adsh"], h["_source"]["form"],
                  (h["_source"].get("root_forms") or [None])[0], h["_source"]["file_date"],
                  items_of(h["_source"].get("items"))] for h in hits],
    }


def _query(client: Any, cik: str, forms: str, extra: dict[str, Any], max_pages: int) -> dict[str, Any]:
    pages: list[dict[str, Any]] = []
    for n in range(max_pages):
        params = {"ciks": cik, "forms": forms, "dateRange": "custom",
                  "startdt": WINDOW[0], "enddt": WINDOW[1], "from": n * PAGE, **extra}
        body = _get(client, EFTS, params)
        pages.append(body)
        if (n + 1) * PAGE >= body["hits"]["total"]["value"] or not body["hits"]["hits"]:
            break
    return freeze_query(pages)


def freeze_index(sub: dict[str, Any]) -> dict[str, Any]:
    r = sub["filings"]["recent"]
    rows = list(zip(r["accessionNumber"], r["form"], r["filingDate"], r.get("items") or [""] * len(r["form"])))
    return {
        "oldest": min(r["filingDate"]) if r["filingDate"] else None,
        "rows_8k": [[a, f, d, items_of(i)] for a, f, d, i in rows
                    if f in ("8-K", "8-K/A") and WINDOW[0] <= d <= WINDOW[1]],
    }


def fetch(agent: str) -> dict[str, Any]:
    import httpx

    out: dict[str, Any] = {"window": list(WINDOW), "item": ITEM, "symbols": {}}
    with httpx.Client(headers={"User-Agent": agent}) as client:
        table = _get(client, TICKERS)
        ciks = {row["ticker"]: str(row["cik_str"]).zfill(10) for row in table.values()}
        for sym in PANEL:
            cik = ciks[sym]
            out["symbols"][sym] = {
                "cik": cik,
                "index": freeze_index(_get(client, SUBMISSIONS.format(cik=cik))),
                "R1": _query(client, cik, "8-K", {}, MAX_PAGES),
                "R2": _query(client, cik, "8-K", {"items": ITEM}, MAX_PAGES),
                "R3": _query(client, cik, "10-K,10-Q", {}, 1),
            }
    return out


# ------------------------------------------------------------------ mesure


def _complete(q: dict[str, Any]) -> bool:
    return q["relation"] == "eq" and q["returned"] == q["total"]


def _by_adsh(q: dict[str, Any]) -> dict[str, list[str]]:
    """Un dépôt = un `adsh` ; ses pièces portent les mêmes items."""
    out: dict[str, list[str]] = {}
    for _id, adsh, _form, _root, _day, items in q["hits"]:
        out.setdefault(adsh, items)
    return out


def measure_symbol(s: dict[str, Any]) -> dict[str, Any]:
    r1, r2 = _by_adsh(s["R1"]), _by_adsh(s["R2"])
    start = max(WINDOW[0], s["index"]["oldest"] or WINDOW[0])
    index = {a: (f, d, i) for a, f, d, i in s["index"]["rows_8k"] if d >= start}
    missing = sorted(a for a, (f, _, _) in index.items() if f == "8-K" and a not in r1)
    common = [a for a in index if a in r1]
    same = [a for a in common if index[a][2] == r1[a]]
    differ = [{"adsh": a, "index": index[a][2], "efts": r1[a]} for a in common if index[a][2] != r1[a]]
    with_item = {a for a, items in r1.items() if ITEM in items}
    r2_all_carry = all(ITEM in items for items in r2.values())
    r2_smaller = s["R2"]["total"] < s["R1"]["total"] or not with_item
    return {
        "index_from": start, "index_8k": len(index), "r1_filings": len(r1),
        "r1_total": s["R1"]["total"], "r1_pages": s["R1"]["pages"], "r1_complete": _complete(s["R1"]),
        "missing_from_r1": missing,
        "c2_common": len(common), "c2_same": len(same),
        "c2_rate": round(len(same) / len(common), 4) if common else None, "c2_differ": differ[:10],
        "r1_with_item": len(with_item), "r2_total": s["R2"]["total"], "r2_filings": len(r2),
        "r2_all_carry_item": r2_all_carry, "r2_equals_r1_with_item": set(r2) == with_item,
        "r2_smaller": r2_smaller,
        "max_page_bytes": {"R1": max(s["R1"]["page_bytes"]), "R2": max(s["R2"]["page_bytes"]),
                           "R3": max(s["R3"]["page_bytes"])},
    }


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    per = {sym: measure_symbol(s) for sym, s in frozen["symbols"].items()}
    c1 = all(p["r1_complete"] and not p["missing_from_r1"] for p in per.values())
    c2 = all(p["c2_rate"] is not None and p["c2_rate"] >= C2_MIN for p in per.values())
    c3 = all(p["r2_smaller"] and p["r2_all_carry_item"] and p["r2_equals_r1_with_item"] for p in per.values())
    biggest = max(max(p["max_page_bytes"]["R1"], p["max_page_bytes"]["R3"]) for p in per.values())
    return {"per_symbol": per, "max_page_bytes": biggest,
            "C1": c1, "C2": c2, "C3": c3, "C4": biggest < CEILING}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit la SEC et fige (exige SEC_EDGAR_USER_AGENT)")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        agent = os.environ.get("SEC_EDGAR_USER_AGENT")
        if not agent:
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
            return 3
        try:
            frozen = fetch(agent)
        except Refused as exc:
            sys.stdout.write(f"{exc} : rien n'est ecrit\n")
            return 3
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("gel absent : lancer --fetch\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"C1 {result['C1']} C2 {result['C2']} C3 {result['C3']} C4 {result['C4']}"
                     f" | page max {result['max_page_bytes']} octets\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
