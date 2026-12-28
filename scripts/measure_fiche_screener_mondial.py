"""Lot 3-3c-0 — la fiche Yahoo des lignes du screener mondial porte-t-elle son industrie ?

    python -m scripts.measure_fiche_screener_mondial --fetch   # lit Yahoo, ecrit le gel
    python -m scripts.measure_fiche_screener_mondial           # relit le gel

Panel par regle, fixe avant lecture : les 25 premieres lignes par
capitalisation (tri par defaut de la route) de cinq regions de cotation, `fr`,
`de`, `gb`, `jp`, `sa`. Pour chaque ligne, `.info` de yfinance (la lecture que
`YFinanceService.get_info` cache 7 jours), chronometree, et sa cle
`industryKey` passee par `yahoo_label_from_key` puis `activity_screen`.

Criteres ecrits avant la lecture :
  C1 couverture : >= 90 % des lignes de type EQUITY portent une `industryKey`
     que `yahoo_label_from_key` reconnait ;
  C2 cout : mediane et 95e centile d'une lecture `.info` a froid, pour fixer
     combien de lignes une requete peut verifier ;
  C3 le pourquoi : combien de lignes du panel une portee `whole` retirerait,
     par methodologie, et lesquelles portent un libelle `part`.
Sortie 3 si Yahoo ne repond a aucune lecture (rien n'est ecrit), 1 si C1
echoue, 0 sinon. Aucun verdict sur une societe.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

from app.services import shariah_activities as sa

GEL = Path("docs/phase0/filtre-sectoriel-mondial.json")
REGIONS = ("fr", "de", "gb", "jp", "sa")
PER_REGION = 25


def fetch() -> dict:
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    from app.services.yahoo_global_screener import build_query, scope_clauses, to_equity_query

    session = curl_requests.Session(impersonate="chrome")
    rows = []
    for region in REGIONS:
        raw = yf.screen(to_equity_query(build_query(scope_clauses(region, None, None, None))),
                        size=PER_REGION, offset=0, sortField="intradaymarketcap",
                        sortAsc=False, session=session)
        for q in (raw or {}).get("quotes") or []:
            symbol = q.get("symbol")
            t0 = time.perf_counter()
            try:
                info = yf.Ticker(symbol, session=session).info or {}
                error = None
            except Exception as e:  # noqa: BLE001 - nommee dans le gel
                info, error = {}, type(e).__name__
            rows.append({
                "region": region,
                "symbol": symbol,
                "name": q.get("longName") or q.get("shortName"),
                "quote_type": q.get("quoteType"),
                "info_seconds": round(time.perf_counter() - t0, 3),
                "info_error": error,
                "info_keys": len(info),
                "industryKey": info.get("industryKey"),
                "industry": info.get("industry"),
                "sectorKey": info.get("sectorKey"),
            })
    # Ajoute apres la premiere lecture (C2 la demandait sans fixer la borne) :
    # les memes fiches relues 8 a la fois, la concurrence de `SERIES_CONCURRENCY`.
    from concurrent.futures import ThreadPoolExecutor

    def one(symbol: str) -> bool:
        try:
            return bool(yf.Ticker(symbol, session=session).info)
        except Exception:  # noqa: BLE001 - compte dans le gel
            return False

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=8) as pool:
        ok = list(pool.map(one, [r["symbol"] for r in rows]))
    concurrent = {"workers": 8, "reads": len(ok), "failed": ok.count(False),
                  "wall_seconds": round(time.perf_counter() - t0, 2)}
    return {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "regions": list(REGIONS), "per_region": PER_REGION, "rows": rows,
            "concurrent": concurrent}


def analyse(gel: dict) -> int:
    rows = gel["rows"]
    read = [r for r in rows if r["info_error"] is None and r["info_keys"] > 0]
    if not read:
        sys.stdout.write("Yahoo muet sur toutes les lectures\n")
        return 3
    equity = [r for r in rows if r["quote_type"] == "EQUITY"]
    known = [r for r in equity if sa.yahoo_label_from_key(r["industryKey"]) is not None]
    c1 = len(known) / len(equity) if equity else 0.0
    secs = sorted(r["info_seconds"] for r in read)
    p95 = secs[max(0, int(round(0.95 * len(secs))) - 1)]
    sys.stdout.write(f"lignes {len(rows)}, lues {len(read)}, EQUITY {len(equity)}\n")
    sys.stdout.write(f"C1 industryKey reconnue : {len(known)}/{len(equity)} = {c1:.1%}\n")
    sys.stdout.write(f"C2 lecture .info : mediane {statistics.median(secs):.2f} s, p95 {p95:.2f} s, "
                     f"max {secs[-1]:.2f} s, total {sum(secs):.1f} s\n")
    c = gel.get("concurrent")
    if c:
        sys.stdout.write(f"C2 en parallele ({c['workers']}) : {c['reads']} lectures en {c['wall_seconds']} s, "
                         f"{c['failed']} echecs\n")
    for r in equity:
        if r not in known:
            sys.stdout.write(f"  sans libelle : {r['region']} {r['symbol']} key={r['industryKey']!r} "
                             f"keys={r['info_keys']} err={r['info_error']}\n")
    for methodology in ("msci", "sp"):
        whole, part = [], []
        for r in known:
            screen = sa.activity_screen("yahoo_screener", sa.yahoo_label_from_key(r["industryKey"]))
            scopes = {a["scope"] for a in screen[methodology]["activities"]}
            if "whole" in scopes:
                whole.append(r["symbol"])
            elif "part" in scopes:
                part.append(r["symbol"])
        sys.stdout.write(f"C3 {methodology}: whole {len(whole)} {whole}\n")
        sys.stdout.write(f"   {methodology}: part {len(part)} {part}\n")
    labels = sorted({sa.yahoo_label_from_key(r["industryKey"]) for r in known})
    empty = [x for x in labels if x in sa.YAHOO_SCREENER_EMPTY_LABELS]
    sys.stdout.write(f"libelles vus {len(labels)}, dont {len(empty)} parmi les 56 vides du screener\n")
    return 0 if c1 >= 0.90 else 1


FIXTURE = Path("tests/fixtures/global_screener/par_page_fiches.json")


def freeze_fixture() -> int:
    """La page `exchange=PAR` (25 lignes, tri par defaut) et la fiche de chaque
    ligne, telles que Yahoo les rend : la fixture du test de la route. Seuls
    `industryKey`, `industry` et `quoteType` de `.info` sont gardes."""
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    from app.services.yahoo_global_screener import build_query, scope_clauses, to_equity_query

    session = curl_requests.Session(impersonate="chrome")
    query = build_query(scope_clauses(None, "PAR", None, None))
    raw = yf.screen(to_equity_query(query), size=25, offset=0, sortField="intradaymarketcap",
                    sortAsc=False, session=session)
    quotes = (raw or {}).get("quotes") or []
    if not quotes:
        sys.stdout.write("Yahoo muet : rien n'est ecrit\n")
        return 3
    fiches = {}
    for q in quotes:
        info = yf.Ticker(q["symbol"], session=session).info or {}
        fiches[q["symbol"]] = {k: info.get(k) for k in ("industryKey", "industry", "quoteType")}
    FIXTURE.write_text(json.dumps({
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "query": query,
        "response": {"total": raw.get("total"), "quotes": quotes},
        "fiches": fiches,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"fixture : {len(quotes)} lignes, {sum(1 for f in fiches.values() if f['industryKey'])} "
                     f"fiches avec industryKey\n")
    return 0


def main() -> int:
    if "--fixture" in sys.argv:
        return freeze_fixture()
    if "--fetch" in sys.argv:
        gel = fetch()
        if not any(r["info_error"] is None and r["info_keys"] > 0 for r in gel["rows"]):
            sys.stdout.write("Yahoo muet : rien n'est ecrit\n")
            return 3
        GEL.write_text(json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return analyse(json.loads(GEL.read_text(encoding="utf-8")))


if __name__ == "__main__":
    raise SystemExit(main())
