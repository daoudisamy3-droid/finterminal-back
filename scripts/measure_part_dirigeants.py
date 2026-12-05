"""Phase 0 de D97 - la part detenue par les dirigeants (`heldPercentInsiders`).

Protocole : `docs/phase0/part-dirigeants.md` §2, ecrit et pousse avant la
lecture (`0795ade`).

    python -m scripts.measure_part_dirigeants --fetch   # lit Yahoo et la SEC, fige
    python -m scripts.measure_part_dirigeants           # rejoue P1-P3 sur le gel

Sortie 3 sans rien ecrire si aucun contact SEC n'est pose, si Yahoo ne rend
aucun releve, ou si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import datetime, timezone

from scripts.measure_sections_10k import NETWORK_ERRORS, ROOT, _identity

RAW = ROOT / "part-dirigeants-brut.json"
OUT = ROOT / "part-dirigeants.json"

# §2 : positions, titres suivis, premier pair de chacun (MCP, 2026-12-05).
SUBJECTS = ["RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "NAVN", "6525.T", "RS",
            "MPWR", "KEX", "ARDX"]
PEERS = ["BGL", "ELG.DE", "OXY", "AXGN", "ACIW", "285A.T", "RGLD", "ADI",
         "MATX", "OLMA"]
PANEL = SUBJECTS + PEERS
# §2 P1 : americains hors emetteurs etrangers cotes a New York.
US_DOMESTIC = ["EOG", "TMDX", "TTAN", "NAVN", "RS", "MPWR", "KEX", "ARDX",
               "OXY", "AXGN", "ACIW", "RGLD", "ADI", "MATX", "OLMA"]
WITNESSES = ["EOG", "RS", "KEX"]

P1_MIN_PANEL = 15
P1_MIN_US = 8
P3_MAX_POINTS = 2.0
P3_RATIO = (0.5, 2.0)
P3_MIN_AGREE = 2

# Le libelle de la ligne du tableau de 17 CFR 229.403 varie d'un proxy a
# l'autre, et le texte extrait intercale parfois les colonnes dans le libelle
# (KEX : « Directors and Executive Officers as a 339,160 92,449 431,609 group »).
# Relu le 2026-12-05 : la premiere occurrence de « as a group » prenait sur EOG
# et KEX la phrase sur les administrateurs non dirigeants et le tableau des plans.
GROUP = re.compile(
    r"(?:directors\s+and\s+(?:current\s+)?executive\s+officers|executive\s+officers\s+and\s+directors)"
    r"[^.]{0,80}?\bas\s+a\s+(?:[\d,]+\s+){0,4}group",
    re.IGNORECASE)

# §2 P3 : la part du groupe TELLE QUE PUBLIEE, transcrite a la main depuis le
# gel (`group_excerpts`). `quote` doit s'y retrouver mot pour mot : une
# transcription qui ne s'y lit pas fait sortir P3 en echec.
#   pct       : la part publiee, en points ; None quand seul « < 1 % » l'est.
#   below_one : le proxy dit « moins de 1 % » sans chiffre.
TRANSCRIBED = {
    "EOG": {"pct": 0.2, "below_one": False,
            "quote": "had total ownership of approximately 0.2% of the shares"},
    "RS": {"pct": None, "below_one": True,
           "quote": "directors and executive officers as a group (12 persons) 204,474(13) * * Less than 1%."},
    "KEX": {"pct": None, "below_one": True,
            "quote": "(3) No percent of class is shown for holdings of less than 1%."},
}


# §4, ajoute APRES la lecture (dit comme tel) : OXY sert 26,8 % au panel, un
# chiffre qu'aucun groupe de dirigeants n'atteint. Contre-temoin : la ligne du
# groupe et celle du premier actionnaire, transcrites du meme proxy.
COUNTER = "OXY"
COUNTER_QUOTES = {
    "group": "executive officers and directors as a group (17 persons) 3,089,269 1,708,415 128,807 4,926,491",
    "largest_holder": "Warren E. Buffett and affiliated entities(1) 348,853,373 32.43%",
}
LARGEST_HOLDER = re.compile(r"Warren E\. Buffett and affiliated entities\(1\) [\d,]+ [\d.]+%")


def _yahoo(sym: str) -> dict:
    import yfinance as yf

    try:
        info = yf.Ticker(sym).info or {}
    except Exception as exc:  # nomme, jamais muet
        return {"_error": f"{type(exc).__name__}: {exc}"[:300]}
    return {"heldPercentInsiders": info.get("heldPercentInsiders"),
            "heldPercentInstitutions": info.get("heldPercentInstitutions"),
            "quoteType": info.get("quoteType"), "country": info.get("country")}


def _proxy(sym: str) -> dict:
    from edgar import Company

    try:
        filing = Company(sym).get_filings(form="DEF 14A").latest(1)
        text = " ".join((filing.text() or "").split())
    except NETWORK_ERRORS as exc:
        return {"_error": f"network: {type(exc).__name__}: {exc}"[:300]}
    except Exception as exc:
        return {"_error": f"{type(exc).__name__}: {exc}"[:300]}
    excerpts = [text[m.start():m.end() + 400] for m in GROUP.finditer(text)]
    # La note qui dit l'absence de chiffre sous 1 % (KEX) est hors de la ligne.
    excerpts += [text[max(0, m.start() - 40):m.end() + 40]
                 for m in re.finditer(r"no percent of class is shown[^.]*\.", text, re.IGNORECASE)]
    excerpts += [m.group(0) for m in LARGEST_HOLDER.finditer(text)][:1]
    return {"form": filing.form, "filing_date": str(filing.filing_date),
            "accession": filing.accession_no, "group_excerpts": excerpts}


def fetch() -> dict:
    import edgar
    import yfinance
    from edgar import set_identity

    set_identity(_identity())
    yahoo = {s: _yahoo(s) for s in PANEL}
    proxies = {s: _proxy(s) for s in WITNESSES + [COUNTER]}
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "yfinance": yfinance.__version__, "edgartools": edgar.__version__,
            "yahoo": yahoo, "proxies": proxies}


def receivable(v) -> bool:
    """§2 P2 : un nombre fini entre 0 et 1 inclus."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0 <= v <= 1


def agrees(yahoo_fraction: float, proxy_pct: float | None, below_one: bool) -> bool | None:
    y = yahoo_fraction * 100
    if proxy_pct is None:
        return (y < 1) if below_one else None
    if abs(y - proxy_pct) <= P3_MAX_POINTS:
        return True
    return proxy_pct > 0 and P3_RATIO[0] <= y / proxy_pct <= P3_RATIO[1]


def analyse(raw: dict) -> dict:
    yahoo = raw["yahoo"]
    served = {s: r.get("heldPercentInsiders") for s, r in yahoo.items()}
    published = [s for s, v in served.items() if v is not None]
    p1 = {"published": len(published), "panel": len(PANEL),
          "published_us": sum(1 for s in US_DOMESTIC if served.get(s) is not None),
          "us": len(US_DOMESTIC),
          "missing": sorted(set(PANEL) - set(published))}
    p1["pass"] = p1["published"] >= P1_MIN_PANEL and p1["published_us"] >= P1_MIN_US
    out_of_bounds = [s for s, v in served.items() if v is not None and not receivable(v)]
    witnesses = {}
    for s in WITNESSES:
        px = raw["proxies"].get(s) or {}
        t = TRANSCRIBED[s]
        found = any(t["quote"] in e for e in px.get("group_excerpts") or [])
        y = served.get(s)
        witnesses[s] = {
            "yahoo_pct": None if y is None else round(y * 100, 4),
            "proxy_pct": t["pct"], "proxy_below_one": t["below_one"],
            "proxy_filing_date": px.get("filing_date"), "accession": px.get("accession"),
            "quote": t["quote"], "quote_in_freeze": found, "error": px.get("_error"),
            "agrees": None if (y is None or not found) else agrees(y, t["pct"], t["below_one"]),
        }
    agree = sum(1 for w in witnesses.values() if w["agrees"] is True)
    cx = raw["proxies"].get(COUNTER) or {}
    counter = {
        "symbol": COUNTER, "yahoo_pct": None if served.get(COUNTER) is None
        else round(served[COUNTER] * 100, 4),
        "proxy_filing_date": cx.get("filing_date"), "accession": cx.get("accession"),
        "quotes": {k: {"quote": q, "in_freeze": any(q in e for e in cx.get("group_excerpts") or [])}
                   for k, q in COUNTER_QUOTES.items()},
    }
    return {"read_at": raw["read_at"], "values": served,
            "institutions": {s: r.get("heldPercentInstitutions") for s, r in yahoo.items()},
            "P1": p1, "P2": {"out_of_bounds": out_of_bounds, "count": len(out_of_bounds)},
            "P3": {"witnesses": witnesses, "agree": agree, "pass": agree >= P3_MIN_AGREE},
            "counter_witness": counter}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args(argv)
    if args.fetch:
        if not _identity():
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit\n")
            return 3
        raw = fetch()
        if all(r.get("_error") for r in raw["yahoo"].values()):
            sys.stdout.write("Yahoo n'a rendu aucun releve : rien d'ecrit\n")
            return 3
        if any(r.get("_error") for r in raw["proxies"].values()):
            sys.stdout.write("un proxy temoin reste illisible : rien d'ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if not RAW.exists():
        sys.stdout.write("gel absent : " + str(RAW) + "\n")
        return 3
    res = analyse(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for k in ("P1", "P2"):
        sys.stdout.write(f"{k}: {json.dumps(res[k], ensure_ascii=True)}\n")
    for s, w in res["P3"]["witnesses"].items():
        sys.stdout.write(f"P3 {s}: yahoo {w['yahoo_pct']} proxy {w['proxy_pct']} "
                         f"below1 {w['proxy_below_one']} quote_in_freeze {w['quote_in_freeze']} "
                         f"agrees {w['agrees']}\n")
    sys.stdout.write(f"P3 pass: {res['P3']['pass']}\n")
    sys.stdout.write(f"counter: {json.dumps(res['counter_witness'], ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
