"""Phase 0 du lot 12-2 — reconnaître une rubrique du 8-K dans un titre de presse.

Protocole : `docs/phase0/actualites-rubriques.md` (commité avant toute lecture).
Les mots viennent des seuls titres publiés des 24 rubriques
(`docs/sources/sec-form-8-k.md`) ; le juge est la liste des rubriques que
l'émetteur a cochées dans ses propres 8-K. Aucun texte n'est lu par un humain
ni par un modèle.

    python -m scripts.measure_actualites_rubriques --fetch   # fige les 8-K (SEC)
    python -m scripts.measure_actualites_rubriques           # relit les deux gels

`--fetch` lit le contact déclaré dans `EDGAR_IDENTITY` ou
`SEC_EDGAR_USER_AGENT` (jamais imprimé) ; sans lui, ou si le réseau reste en
panne après 5 essais à 30 s, sortie 3 sans rien écrire.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.services.committee_risks import label_key
from scripts.measure_actualites_regles import matches_symbol, short_name

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN_NEWS = DOCS / "actualites-rubriques-fil.json"
FROZEN_8K = DOCS / "actualites-rubriques-8k.json"
OUT = DOCS / "actualites-rubriques.json"

#: Les 24 rubriques retenues par 12-1, titres recopiés de
#: `docs/sources/sec-form-8-k.md` (un test vérifie qu'ils n'ont pas dérivé).
ITEMS: dict[str, str] = {
    "1.01": "Entry into a Material Definitive Agreement",
    "1.02": "Termination of a Material Definitive Agreement",
    "1.03": "Bankruptcy or Receivership",
    "1.04": "Mine Safety – Reporting of Shutdowns and Patterns of Violations",
    "1.05": "Material Cybersecurity Incidents",
    "2.01": "Completion of Acquisition or Disposition of Assets",
    "2.02": "Results of Operations and Financial Condition",
    "2.03": "Creation of a Direct Financial Obligation or an Obligation under an Off-Balance Sheet Arrangement of a Registrant",
    "2.04": "Triggering Events That Accelerate or Increase a Direct Financial Obligation or an Obligation under an Off-Balance Sheet Arrangement",
    "2.05": "Costs Associated with Exit or Disposal Activities",
    "2.06": "Material Impairments",
    "3.01": "Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard; Transfer of Listing",
    "3.02": "Unregistered Sales of Equity Securities",
    "3.03": "Material Modification to Rights of Security Holders",
    "4.01": "Changes in Registrant’s Certifying Accountant",
    "4.02": "Non-Reliance on Previously Issued Financial Statements or a Related Audit Report or Completed Interim Review",
    "5.01": "Changes in Control of Registrant",
    "5.02": "Departure of Directors or Certain Officers; Election of Directors; Appointment of Certain Officers; Compensatory Arrangements of Certain Officers",
    "5.03": "Amendments to Articles of Incorporation or Bylaws; Change in Fiscal Year",
    "5.04": "Temporary Suspension of Trading Under Registrant’s Employee Benefit Plans",
    "5.05": "Amendments to the Registrant’s Code of Ethics, or Waiver of a Provision of the Code of Ethics",
    "5.06": "Change in Shell Company Status",
    "5.07": "Submission of Matters to a Vote of Security Holders",
    "5.08": "Shareholder Director Nominations",
}

#: Protocole §1, étape 2 : mots-outils retirés (liste fermée).
FUNCTION_WORDS = frozenset("the and for under with that from its into".split())
#: Protocole §1, étape 4 : un mot présent dans ce nombre de titres ne distingue rien.
SHARED_IN_ITEMS = 3
#: Protocole §2.
PANEL_OWN = ("RIO", "AIXA", "AIXA.DE", "EOG", "TMDX", "TTAN", "6525.T",
             "NAVN", "RS", "MPWR", "KEX", "ARDX")
#: Premier pair servi par `ticker_peers` le 2026-11-24 vers 23:52 UTC ; AIXA : 404 (hors univers).
FIRST_PEER = {"RIO": "BGL", "AIXA": None, "AIXA.DE": "ELG.DE", "EOG": "EPD",
              "TMDX": "IRTC", "TTAN": "ACIW", "6525.T": "285A.T", "NAVN": "ACIW",
              "RS": "RGLD", "MPWR": "ADI", "KEX": "MATX", "ARDX": "LXRX"}
LOOKBACK_DAYS = 365
#: Protocole §4 : fenêtre autour de la date de l'article.
WINDOW_DAYS = 7
#: Protocole §5.
C1_MIN_PAIRS = 20
C2_MIN_PRECISION = 0.70
C3_MIN_LIFT = 0.30

NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError, OSError)
FETCH_TRIES = 5
FETCH_PAUSE_S = 30


# ------------------------------------------------------------------ les mots


def tokens(text: str) -> list[str]:
    """Étapes 1 à 3 du §1 : clé 11d, lettres a-z seules, 3 lettres et plus, singulier."""
    out = []
    for w in re.split(r"[^a-z]+", label_key(text)):
        if len(w) < 3 or w in FUNCTION_WORDS:
            continue
        if len(w) >= 5 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def lexicon() -> tuple[dict[str, frozenset[str]], list[str]]:
    """Les mots de chaque rubrique, après retrait de ceux partagés par 3 titres ou plus."""
    raw = {item: frozenset(tokens(title)) for item, title in ITEMS.items()}
    spread = Counter(w for words in raw.values() for w in words)
    shared = sorted(w for w, n in spread.items() if n >= SHARED_IN_ITEMS)
    return {item: words - set(shared) for item, words in raw.items()}, shared


def classify(title: str, name: str, lex: dict[str, frozenset[str]], min_words: int) -> list[str]:
    """Les rubriques dont le titre porte au moins `min_words` mots distincts."""
    found = set(tokens(title)) - set(tokens(name))
    return [item for item, words in lex.items() if len(found & words) >= min_words]


def matches_name_key(title: str, name: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", label_key(title)) is not None


# ------------------------------------------------------------------- lecture


def _identity() -> str | None:
    return os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")


def _get(url: str, headers: dict) -> bytes:
    last: Exception | None = None
    for attempt in range(FETCH_TRIES):
        time.sleep(0.12)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError:
            raise
        except NETWORK_ERRORS as exc:  # le DNS du poste tombe par moments (doctrine)
            last = exc
            if attempt < FETCH_TRIES - 1:
                time.sleep(FETCH_PAUSE_S)
    raise last  # type: ignore[misc]


def candidates() -> tuple[list[str], list[str]]:
    own = list(PANEL_OWN)
    peers = []
    for s in PANEL_OWN:
        p = FIRST_PEER.get(s)
        if p and p not in own and p not in peers:
            peers.append(p)
    return own, peers


def fetch() -> dict:
    headers = {"User-Agent": _identity() or "", "Accept-Encoding": "identity"}
    tickers = json.loads(_get("https://www.sec.gov/files/company_tickers.json", headers))
    ciks = {v["ticker"].upper(): int(v["cik_str"]) for v in tickers.values()}
    today = datetime.now(timezone.utc).date()
    since = (today - timedelta(days=LOOKBACK_DAYS)).isoformat()
    own, peers = candidates()
    rows: dict[str, dict] = {}
    for sym in own + peers:
        if "." in sym:
            rows[sym] = {"_excluded": "suffixe_de_place"}
            continue
        if sym not in ciks:
            rows[sym] = {"_excluded": "absent_de_company_tickers"}
            continue
        cik = ciks[sym]
        subs = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", headers))
        recent = subs["filings"]["recent"]
        eightk = [
            {"filing_date": recent["filingDate"][i], "items": recent["items"][i],
             "accession_no": recent["accessionNumber"][i]}
            for i, form in enumerate(recent["form"])
            if form == "8-K" and recent["filingDate"][i] >= since
        ]
        eightk.sort(key=lambda f: (f["filing_date"], f["accession_no"]), reverse=True)
        dates = recent["filingDate"]
        rows[sym] = {"cik": cik, "name": subs.get("name"),
                     "recent_oldest": min(dates) if dates else None,
                     "recent_covers_lookback": bool(dates) and min(dates) <= since,
                     "eight_k": eightk}
        if not eightk:
            rows[sym]["_excluded"] = "aucun_8k_sur_365_jours"
        sys.stdout.write(f"{sym} {len(eightk)} 8-K\n")
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "lookback_start": since, "own": own, "peers": peers, "symbols": rows}


# ------------------------------------------------------------------- mesure


def _day(ts: str) -> date:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).date()


def _items_near(filings: list[tuple[date, frozenset[str]]], d: date) -> set[str]:
    lo, hi = d - timedelta(days=WINDOW_DAYS), d + timedelta(days=WINDOW_DAYS)
    return {i for fd, items in filings if lo <= fd <= hi for i in items}


def _ratio(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def measure(news: dict[str, Any], filings: dict[str, Any]) -> dict[str, Any]:
    lex, shared = lexicon()
    read_day = _day(news["read_at"])
    own = set(filings["own"])
    per_symbol: dict[str, Any] = {}
    pairs: dict[str, list[dict]] = {"V1": [], "V2": []}
    recall_rows: list[dict] = []
    attached_total = 0
    unclassified = {"V1": 0, "V2": 0}
    for sym, frow in filings["symbols"].items():
        if frow.get("_excluded"):
            per_symbol[sym] = {"excluded": frow["_excluded"]}
            continue
        nrow = news["symbols"].get(sym)
        name = short_name(frow["name"])
        kfil = [(date.fromisoformat(f["filing_date"]),
                 frozenset(i for i in f["items"].split(",") if i in ITEMS))
                for f in frow["eight_k"]]
        arts = nrow["articles"] if nrow else []
        attached = [a for a in arts if matches_name_key(a[2], name) or matches_symbol(a[2], sym)]
        attached_total += len(attached)
        near = [_items_near(kfil, _day(a[0])) for a in attached]
        base = {item: _ratio(sum(item in s for s in near), len(near)) for item in ITEMS}
        sym_pairs = {"V1": [], "V2": []}
        for a, s in zip(attached, near):
            for v, k in (("V1", 1), ("V2", 2)):
                got = classify(a[2], name, lex, k)
                if not got:
                    unclassified[v] += 1
                for item in got:
                    p = {"symbol": sym, "date": a[0][:10], "title": a[2], "item": item,
                         "correct": item in s, "base": base[item],
                         "half": "own" if sym in own else "peers"}
                    sym_pairs[v].append(p)
                    pairs[v].append(p)
        # M4 : rubriques déposées entre l'article le plus ancien et la lecture
        if arts:
            oldest = min(_day(a[0]) for a in arts)
            for fd, items in kfil:
                if not (oldest <= fd <= read_day):
                    continue
                for item in sorted(items):
                    hit = any(item in classify(a[2], name, lex, 1)
                              and abs((_day(a[0]) - fd).days) <= WINDOW_DAYS for a in attached)
                    recall_rows.append({"symbol": sym, "filing_date": fd.isoformat(),
                                        "item": item, "found_v1": hit})
        per_symbol[sym] = {
            "half": "own" if sym in own else "peers",
            "short_name": name,
            "source": nrow.get("source") if nrow else None,
            "articles": len(arts),
            "attached": len(attached),
            "eight_k_365d": len(kfil),
            "eight_k_items_365d": dict(Counter(i for _, s in kfil for i in s).most_common()),
            "pairs_v1": len(sym_pairs["V1"]),
            "pairs_v2": len(sym_pairs["V2"]),
        }

    def summary(ps: list[dict]) -> dict[str, Any]:
        n = len(ps)
        ok = sum(p["correct"] for p in ps)
        prec = _ratio(ok, n)
        chance = round(sum(p["base"] for p in ps) / n, 4) if n else None
        lift = None if prec is None or chance is None else round(prec - chance, 4)
        by_item: dict[str, dict] = defaultdict(lambda: {"pairs": 0, "correct": 0})
        for p in ps:
            by_item[p["item"]]["pairs"] += 1
            by_item[p["item"]]["correct"] += p["correct"]
        return {"pairs": n, "correct": ok, "precision": prec, "chance": chance, "lift": lift,
                "by_item": dict(sorted(by_item.items()))}

    variants = {}
    for v in ("V1", "V2"):
        s = summary(pairs[v])
        c1 = s["pairs"] >= C1_MIN_PAIRS
        c2 = s["precision"] is not None and s["precision"] >= C2_MIN_PRECISION
        c3 = s["lift"] is not None and s["lift"] >= C3_MIN_LIFT
        variants[v] = {
            **s,
            "halves": {h: summary([p for p in pairs[v] if p["half"] == h]) for h in ("own", "peers")},
            "unclassified_attached": unclassified[v],
            "unclassified_share": _ratio(unclassified[v], attached_total),
            "criteria": {"C1_pairs": c1, "C2_precision": c2, "C3_lift": c3},
            "servable": c1 and c2 and c3,
            "pairs_list": [{k: p[k] for k in ("symbol", "date", "item", "correct", "title")}
                           for p in pairs[v]],
        }
    servable = [v for v in ("V2", "V1") if variants[v]["servable"]]
    return {
        "protocol": "docs/phase0/actualites-rubriques.md",
        "frozen": ["docs/phase0/actualites-rubriques-fil.json",
                   "docs/phase0/actualites-rubriques-8k.json"],
        "news_read_at": news["read_at"],
        "filings_read_at": filings["read_at"],
        "lexicon": {item: sorted(words) for item, words in lex.items()},
        "shared_words_removed": shared,
        "per_symbol": per_symbol,
        "attached_total": attached_total,
        "variants": variants,
        "recall_v1": {"filed_items": len(recall_rows),
                      "found": sum(r["found_v1"] for r in recall_rows),
                      "share": _ratio(sum(r["found_v1"] for r in recall_rows), len(recall_rows)),
                      "rows": recall_rows},
        "criteria": {"C1_min_pairs": C1_MIN_PAIRS, "C2_min_precision": C2_MIN_PRECISION,
                     "C3_min_lift": C3_MIN_LIFT, "window_days": WINDOW_DAYS},
        "verdict": {"servable_variant": servable[0] if servable else None},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--json", type=Path, default=OUT)
    args = parser.parse_args(argv)
    if args.fetch:
        if not _identity():
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit\n")
            return 3
        try:
            frozen = fetch()
        except NETWORK_ERRORS as exc:
            sys.stdout.write(f"reseau en panne apres {FETCH_TRIES} essais ({type(exc).__name__}) : rien d'ecrit\n")
            return 3
        FROZEN_8K.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 0
    result = measure(json.loads(FROZEN_NEWS.read_text(encoding="utf-8")),
                     json.loads(FROZEN_8K.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for v in ("V1", "V2"):
        r = result["variants"][v]
        sys.stdout.write(f"{v} couples={r['pairs']} justes={r['correct']} justesse={r['precision']} "
                         f"hasard={r['chance']} apport={r['lift']} servable={r['servable']}\n")
    sys.stdout.write(f"verdict={result['verdict']['servable_variant']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
