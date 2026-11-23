"""Phase 0 de R13-1b — le signe d'ATM au plein texte borné.

Protocole : `docs/phase0/dilution-atm.md` (commité avant ce script). Deux temps :

    python -m scripts.measure_dilution_atm --fetch   # réseau SEC, fige
    python -m scripts.measure_dilution_atm           # relit le figé

`--fetch` exige `SEC_EDGAR_USER_AGENT` et sort en 3 sans rien écrire si la
variable manque ou si la SEC ne répond pas en 200 : un refus réseau ne doit
jamais se lire « aucun supplément ». La règle de signe (§3) se rejoue hors
réseau sur le gel de R13-0 et se mesure même sans `--fetch` ; la complétude de
la borne (B1 à B3) exige le gel de `--fetch`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from scripts import measure_dilution as d0

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "dilution-atm-brut.json"
FROZEN_B4 = DOCS / "dilution-atm-b4-brut.json"
OUT = DOCS / "dilution-atm.json"

#: Protocole §1.
CIK = "0001050446"
URL = "https://efts.sec.gov/LATEST/search-index"
FORMS = "424B5"
PAGE = 100
MAX_PAGES = 10
QUERIES = {"Q0": None, "Q1": '"at-the-market"', "Q2": '"at the market offering"'}
#: Protocole §3.
SIGN_ROOTS = frozenset(("424B5", "S-3", "S-3ASR", "F-3", "F-3ASR"))
#: Les cinq faits attendus, écrits avant de lancer la règle sur le gel.
EXPECTED = {"RIOT": 2, "ARDX": 1}
#: Protocole §8 (B4) : une requête à cinq formes, une par phrase.
FORMS_B4 = "424B5,S-3,S-3ASR,F-3,F-3ASR"
CIKS_B4 = {"MSTR": "0001050446", "RIOT": "0001167419", "ARDX": "0001437402"}
QUERIES_B4 = {"Q3a": '"at-the-market"', "Q3b": '"at the market offering"'}
#: (symbole, forme racine, date de dépôt) attendus dans l'union, écrits avant lecture.
EXPECTED_B4 = (
    ("RIOT", "S-3ASR", "2024-08-09"), ("RIOT", "424B5", "2024-02-26"),
    ("RIOT", "424B5", "2025-12-31"), ("ARDX", "S-3ASR", "2025-11-03"),
)


def is_sign(root_form: str) -> bool:
    return root_form in SIGN_ROOTS


# ------------------------------------------------------------------ règle


def measure_rule(gel: dict[str, Any]) -> dict[str, Any]:
    """Protocole §3 : la règle appliquée aux documents déjà figés par R13-0."""
    per: dict[str, Any] = {}
    for sym in d0.PANEL + d0.CONTROLS:
        if sym not in gel["search"]:
            continue
        docs = d0._union(gel["search"][sym])
        signs = sorted((v[2], a, v[1]) for a, v in docs.items() if is_sign(v[1]))
        per[sym] = {"documents": len(docs), "signs": [{"file_date": f, "adsh": a, "root": r} for f, a, r in signs]}
    excluded = {}
    for sym, rec in gel["search"].items():
        for adsh, (form, root, day) in d0._union(rec).items():
            if root in ("424B7", "SC 13D", "SC 13D/A"):
                excluded.setdefault(sym, []).append({"adsh": adsh, "root": root, "file_date": day})
    holds = (
        all(len(per[s]["signs"]) == n for s, n in EXPECTED.items())
        and len(per["MSTR"]["signs"]) >= 1
        and not any(x["root"] in ("424B7", "SC 13D", "SC 13D/A") for p in per.values() for x in p["signs"])
    )
    return {"per_symbol": per, "excluded_seen": excluded, "rule_holds": holds}


# ------------------------------------------------------------------ borne


def freeze_pages(pages: list[dict[str, Any]]) -> dict[str, Any]:
    first = pages[0]["hits"]
    hits = [h for p in pages for h in p["hits"]["hits"]]
    return {
        "total": first["total"]["value"], "relation": first["total"]["relation"],
        "returned": len(hits), "pages": len(pages),
        "hits": [[h["_id"], h["_source"]["adsh"], h["_source"]["form"],
                  h["_source"]["root_forms"][0], h["_source"]["file_date"]] for h in hits],
    }


def measure_bound(frozen: dict[str, Any], gel: dict[str, Any]) -> dict[str, Any]:
    q = frozen["queries"]
    index_424b5 = {r["accessionNumber"] for r in gel["index"]["MSTR"]["rows"] if r["form"] == "424B5"}
    q0_adsh = {h[1] for h in q["Q0"]["hits"]}
    complete = lambda r: r["relation"] == "eq" and r["returned"] == r["total"]  # noqa: E731
    b1 = complete(q["Q0"]) and index_424b5 <= q0_adsh
    phrase = {h[1] for k in ("Q1", "Q2") for h in q[k]["hits"]}
    found_by_r13_0 = {a for a, v in d0._union(gel["search"]["MSTR"]).items() if v[1] == "424B5"}
    b2 = complete(q["Q1"]) and complete(q["Q2"]) and bool(phrase & found_by_r13_0)
    b3 = all(len({h[0] for h in r["hits"]}) == len(r["hits"]) for r in q.values())
    return {
        "index_424b5": len(index_424b5), "q0_total": q["Q0"]["total"], "q0_returned": q["Q0"]["returned"],
        "q0_missing_from_index_count": sorted(index_424b5 - q0_adsh),
        "phrase_documents": len(phrase), "phrase_found_by_r13_0": sorted(phrase & found_by_r13_0),
        "B1": b1, "B2": b2, "B3": b3,
    }


# ------------------------------------------------------------------ lecture


def _query(agent: str, cik: str, forms: str, phrase: str | None) -> dict[str, Any] | None:
    """Toutes les pages d'une requête bornée, figées ; `None` si la SEC refuse."""
    import httpx

    pages: list[dict[str, Any]] = []
    for n in range(MAX_PAGES):
        params = {"ciks": cik, "forms": forms, "dateRange": "custom",
                  "startdt": d0.WINDOW_START, "enddt": d0.WINDOW_END, "from": n * PAGE}
        if phrase:
            params["q"] = phrase
        try:
            resp = httpx.get(URL, params=params, headers={"User-Agent": agent}, timeout=60)
        except httpx.HTTPError as exc:
            sys.stdout.write(f"SEC injoignable : {type(exc).__name__}\n")
            return None
        if resp.status_code != 200:
            sys.stdout.write(f"SEC en {resp.status_code} : rien n'est ecrit\n")
            return None
        body = resp.json()
        pages.append(body)
        total = body["hits"]["total"]["value"]
        if (n + 1) * PAGE >= total or not body["hits"]["hits"]:
            break
    return freeze_pages(pages)


def fetch(agent: str) -> tuple[int, dict[str, Any] | None]:
    out: dict[str, Any] = {}
    for name, phrase in QUERIES.items():
        frozen = _query(agent, CIK, FORMS, phrase)
        if frozen is None:
            return 3, None
        out[name] = frozen
    return 0, {"cik": CIK, "window": [d0.WINDOW_START, d0.WINDOW_END], "forms": FORMS, "queries": out}


def fetch_b4(agent: str) -> tuple[int, dict[str, Any] | None]:
    out: dict[str, Any] = {}
    for sym, cik in CIKS_B4.items():
        out[sym] = {}
        for name, phrase in QUERIES_B4.items():
            frozen = _query(agent, cik, FORMS_B4, phrase)
            if frozen is None:
                return 3, None
            out[sym][name] = frozen
    return 0, {"ciks": CIKS_B4, "window": [d0.WINDOW_START, d0.WINDOW_END], "forms": FORMS_B4, "symbols": out}


def measure_b4(frozen_b4: dict[str, Any], frozen: dict[str, Any]) -> dict[str, Any]:
    """Protocole §8 : la requête à cinq formes rend-elle ce que §7 rendait ?"""
    complete = lambda r: r["relation"] == "eq" and r["returned"] == r["total"]  # noqa: E731
    per = frozen_b4["symbols"]
    all_complete = all(complete(r) for qs in per.values() for r in qs.values())
    union = {sym: {(h[1], h[3], h[4]) for r in qs.values() for h in r["hits"]} for sym, qs in per.items()}
    mstr_424b5 = {a for a, root, _ in union["MSTR"] if root == "424B5"}
    q7 = {h[1] for k in ("Q1", "Q2") for h in frozen["queries"][k]["hits"]}
    found = {(s, root, day) for s, docs in union.items() for _, root, day in docs}
    missing = [list(x) for x in EXPECTED_B4 if x not in found]
    stray = sorted({root for docs in union.values() for _, root, _ in docs} - set(FORMS_B4.split(",")))
    return {
        "all_complete": all_complete,
        "per_symbol": {s: {"documents": len({a for a, _, _ in d}),
                           "by_root": {r: sum(1 for _, x, _ in d if x == r) for r in sorted({x for _, x, _ in d})}}
                       for s, d in union.items()},
        "mstr_424b5": len(mstr_424b5), "mstr_424b5_equals_q1_q2": mstr_424b5 == q7,
        "expected_missing": missing, "roots_outside_five": stray,
        "B4": all_complete and mstr_424b5 == q7 and not missing and not stray,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit la SEC et fige (exige SEC_EDGAR_USER_AGENT)")
    ap.add_argument("--fetch-b4", action="store_true", help="lit la requete a cinq formes (protocole 8) et fige")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    gel = json.loads(d0.FROZEN.read_text(encoding="utf-8"))
    if args.fetch or args.fetch_b4:
        from dotenv import load_dotenv

        load_dotenv()
        agent = os.environ.get("SEC_EDGAR_USER_AGENT")
        if not agent:
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
            return 3
        for wanted, run, path in ((args.fetch, fetch, FROZEN), (args.fetch_b4, fetch_b4, FROZEN_B4)):
            if not wanted:
                continue
            code, frozen = run(agent)
            if code:
                return code
            path.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    result: dict[str, Any] = {"rule": measure_rule(gel), "bound": None, "b4": None}
    code = 3
    if FROZEN.exists():
        bound_frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
        result["bound"] = measure_bound(bound_frozen, gel)
        code = 0
        if FROZEN_B4.exists():
            result["b4"] = measure_b4(json.loads(FROZEN_B4.read_text(encoding="utf-8")), bound_frozen)
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    b, b4 = result["bound"], result["b4"]
    sys.stdout.write(
        f"regle {result['rule']['rule_holds']} | "
        + (f"B1 {b['B1']} B2 {b['B2']} B3 {b['B3']}" if b else "borne non mesuree : lancer --fetch")
        + (f" | B4 {b4['B4']}\n" if b4 else " | B4 non mesure : lancer --fetch-b4\n")
    )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
