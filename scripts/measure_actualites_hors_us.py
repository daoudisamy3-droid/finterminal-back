"""Phase 0 de R46 — actualités hors US en repli (recherche Yahoo par nom).

Protocole : `docs/phase0/actualites-hors-us.md` (commité avant ce script). Deux temps :

    python -m scripts.measure_actualites_hors_us --fetch   # réseau Yahoo, fige
    python -m scripts.measure_actualites_hors_us           # relit le figé

R46-0b (`docs/phase0/actualites-hors-us-nom-long.md`) : la même sonde avec
`--name-field longName`, gel et résultat à part.

`--fetch` sort en 3 sans rien écrire si la recherche par nom ne répond pas en
200 sur une cotation du panel : un refus réseau ne doit jamais se lire « aucun
article ». Sans gel, la mesure sort en 3 aussi. Aucun texte n'est jugé : la
sonde compte des articles qui portent une cotation ou un nom.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.services.committee_risks import label_key
from scripts.measure_actualites_regles import SUFFIXES, matches_name

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "actualites-hors-us-brut.json"
OUT = DOCS / "actualites-hors-us.json"
#: R46-0b (`docs/phase0/actualites-hors-us-nom-long.md`) : seule différence, le
#: nom envoyé est `longName` ; son gel et son résultat vivent à part.
FROZEN_LONG = DOCS / "actualites-hors-us-nom-long-brut.json"
OUT_LONG = DOCS / "actualites-hors-us-nom-long.json"
NAME_FIELDS = {"shortName": ("longName", FROZEN, OUT), "longName": ("shortName", FROZEN_LONG, OUT_LONG)}

#: Protocole §1.
PANEL = [
    "AIXA.DE", "6525.T", "RIO.L", "NOVO-B.CO",
    "ASML.AS", "SAP.DE", "MC.PA", "NESN.SW", "7203.T", "SHEL.L",
]
PORTFOLIO = ("AIXA.DE", "6525.T")
CONTROL = "EOG"
UNKNOWN = "ZZQXJWV"
SEARCH = "https://query2.finance.yahoo.com/v1/finance/search"
NEWS_COUNT = 50
PAUSE_S = 0.5
#: Protocole §2 : formes juridiques ajoutées à la liste du lot 12.
EXTRA_SUFFIXES = frozenset("a/s asa ab oyj spa s.p.a n.v s.a holding kk k.k".split())
ALL_SUFFIXES = SUFFIXES | EXTRA_SUFFIXES
#: Protocole §4.
FED_PER_30_DAYS = 4
MIN_FED = 6
C3_MAX_ARTICLE_BYTES = 1024
C3_MAX_MEDIAN_S = 2.0
KEPT = ("uuid", "providerPublishTime", "publisher", "title", "type", "relatedTickers")


def _compact(body: Any) -> int:
    return len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def short_name(company: str) -> str:
    """Nom court du lot 12 (`measure_actualites_regles.short_name`), liste élargie."""
    s = label_key(company)
    while True:
        s = s.rstrip(" .,")
        words = s.split(" ")
        if len(words) > 1 and words[-1].strip(".,") in ALL_SUFFIXES:
            s = " ".join(words[:-1])
            continue
        return s


# ------------------------------------------------------------------ mesure


def measure_one(symbol: str, read: dict[str, Any], read_at: float) -> dict[str, Any]:
    arts = read["l2"]["news"]
    name = read["name"]
    r_cote = [a for a in arts if symbol in (a.get("relatedTickers") or [])]
    r_nom = [a for a in arts if name and matches_name(a.get("title") or "", name)]
    linked = {a["uuid"] for a in r_cote} | {a["uuid"] for a in r_nom}
    times = [a["providerPublishTime"] for a in arts if a.get("providerPublishTime")]
    oldest = min(times) if times else None
    window = max((read_at - oldest) / 86400, 1.0) if oldest else None
    sizes = [_compact(a) for a in arts]
    return {
        "l0": read["l0"],
        "l1_status": read["l1"]["status"], "l1_news": read["l1"]["count"],
        "name_source": read["name_source"], "raw_name": read["raw_name"], "name": name,
        "l2_status": read["l2"]["status"], "l2_elapsed_s": read["l2"]["elapsed_s"],
        "l2_news": len(arts),
        "newest": datetime.fromtimestamp(max(times), timezone.utc).strftime("%Y-%m-%d") if times else None,
        "oldest": datetime.fromtimestamp(oldest, timezone.utc).strftime("%Y-%m-%d") if oldest else None,
        "window_days": round(window, 1) if window else None,
        "r_cote": len(r_cote), "r_nom": len(r_nom), "linked": len(linked),
        "linked_per_30_days": round(len(linked) * 30 / window, 1) if window else None,
        "fed": bool(window) and len(linked) * 30 / window >= FED_PER_30_DAYS,
        "article_bytes_median": statistics.median(sizes) if sizes else None,
        "article_bytes_max": max(sizes) if sizes else None,
        "publishers": sorted({a.get("publisher") for a in arts if a.get("publisher")}),
    }


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    read_at = datetime.fromisoformat(frozen["read_at"].replace("Z", "+00:00")).timestamp()
    per = {s: measure_one(s, frozen["reads"][s], read_at) for s in PANEL}
    control = measure_one(CONTROL, frozen["reads"][CONTROL], read_at)
    fed = [s for s in PANEL if per[s]["fed"]]
    lat = statistics.median(per[s]["l2_elapsed_s"] for s in PANEL)
    maxes = [per[s]["article_bytes_max"] for s in PANEL if per[s]["article_bytes_max"] is not None]
    unknown = frozen["unknown"]
    return {
        "read_at": frozen["read_at"],
        "per_symbol": per,
        "control": control,
        "C1": all(per[s]["l2_status"] == 200 for s in PANEL),
        "fed": fed, "fed_count": len(fed),
        "C2": len(fed) >= MIN_FED,
        "portfolio": {s: {k: per[s][k] for k in ("l2_news", "linked", "linked_per_30_days", "fed")} for s in PORTFOLIO},
        "l0_raised": [s for s in PANEL + [CONTROL] if frozen["reads"][s]["l0"].get("raised")],
        "l1_zero": [s for s in PANEL if per[s]["l1_news"] == 0],
        "articles": sum(per[s]["l2_news"] for s in PANEL),
        "linked": sum(per[s]["linked"] for s in PANEL),
        "article_bytes_max": max(maxes) if maxes else None,
        "latency_median_s": round(lat, 3),
        "C3": bool(maxes) and max(maxes) <= C3_MAX_ARTICLE_BYTES and lat <= C3_MAX_MEDIAN_S,
        "unknown": unknown,
        "C4": unknown["status"] == 200 and unknown["count"] == 0,
    }


# ------------------------------------------------------------------ réseau


def _search(session: Any, q: str) -> dict[str, Any]:
    start = time.perf_counter()
    resp = session.get(SEARCH, params={"q": q, "newsCount": NEWS_COUNT, "quotesCount": 1}, timeout=30)
    elapsed = round(time.perf_counter() - start, 3)
    news: list[dict[str, Any]] | None = None
    if resp.status_code == 200:
        news = [{k: a.get(k) for k in KEPT} for a in (resp.json().get("news") or [])]
    return {"status": resp.status_code, "elapsed_s": elapsed, "count": None if news is None else len(news), "news": news}


def _l0(ticker: Any) -> dict[str, Any]:
    try:
        return {"count": len(ticker.news or [])}
    except Exception as exc:  # noqa: BLE001 — la levée EST la mesure (§2, L0)
        return {"raised": type(exc).__name__, "message": str(exc)[:120]}


def pick_name(info: dict[str, Any], field: str) -> tuple[str | None, str]:
    """Le champ du protocole, l'autre s'il manque ; la source retenue est figée."""
    fallback = NAME_FIELDS[field][0]
    if info.get(field):
        return info[field], field
    return info.get(fallback), fallback


def _read(session: Any, symbol: str, field: str) -> dict[str, Any] | None:
    import yfinance as yf

    t = yf.Ticker(symbol, session=session)
    l0 = _l0(t)
    time.sleep(PAUSE_S)
    l1 = _search(session, symbol)
    time.sleep(PAUSE_S)
    raw, src = pick_name(t.info or {}, field)
    name = short_name(raw) if raw else None
    time.sleep(PAUSE_S)
    l2 = _search(session, name) if name else {"status": None, "elapsed_s": None, "count": None, "news": None}
    if l2["status"] != 200:
        sys.stdout.write(f"recherche par nom en {l2['status']} sur {symbol} : rien n'est ecrit\n")
        return None
    time.sleep(PAUSE_S)
    return {"l0": l0, "l1": {"status": l1["status"], "count": l1["count"]},
            "raw_name": raw, "name_source": src, "name": name, "l2": l2}


def fetch(field: str = "shortName") -> tuple[int, dict[str, Any] | None]:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")
    reads: dict[str, Any] = {}
    try:
        for s in PANEL + [CONTROL]:
            r = _read(session, s, field)
            if r is None:
                return 3, None
            reads[s] = r
        u = _search(session, UNKNOWN)
    except Exception as exc:  # noqa: BLE001 — tout échec réseau sort en 3, nommé
        sys.stdout.write(f"Yahoo injoignable : {type(exc).__name__}\n")
        return 3, None
    read_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return 0, {"read_at": read_at, "search_url": SEARCH, "news_count": NEWS_COUNT, "panel": PANEL,
               "control": CONTROL, "name_field": field, "reads": reads,
               "unknown": {"status": u["status"], "count": u["count"]}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit Yahoo et fige")
    ap.add_argument("--name-field", choices=sorted(NAME_FIELDS), default="shortName",
                    help="shortName : R46-0 ; longName : R46-0b")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args(argv)
    _, frozen_path, out_path = NAME_FIELDS[args.name_field]
    if args.fetch:
        code, frozen = fetch(args.name_field)
        if code:
            return code
        frozen_path.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not frozen_path.exists():
        sys.stdout.write("pas de gel : lancer --fetch depuis le poste\n")
        return 3
    result = measure(json.loads(frozen_path.read_text(encoding="utf-8")))
    args.json = args.json or out_path
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(" | ".join(f"{c} {result[c]}" for c in ("C1", "C2", "C3", "C4")) + f" | alimentees {result['fed_count']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
