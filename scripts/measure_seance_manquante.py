"""D209 — à l'ouverture d'une place, la séance de la veille manque aux lignes.

    python -m scripts.measure_seance_manquante fige   # un an de lignes, 33 indices, réseau
    python -m scripts.measure_seance_manquante        # relit les deux gels, rend le verdict

Connu AVANT d'écrire ces critères : le gel de D145
(`docs/phase0/veille-indices.json`) montre la ligne de la veille absente à
l'ouverture sur douze indices d'Asie-Pacifique ; le 2026-12-16 à 02:18 UTC,
`markets_indices` sert Tokyo, Hong Kong, Séoul et Sydney sans leur séance du
15/12. Jamais lu : ce que donnerait la règle ci-dessous, et les lignes d'un an
face au calendrier.

Règle candidate, sur un indice dont le cours est daté du jour J :

- « séances manquantes » : séances du calendrier de la place
  (`exchange_calendars`) strictement entre la dernière ligne d'avant J et J ;
- aucune : rien ne change (jour férié compris) ;
- une seule, veille annoncée et veille publiée d'accord à 0,02 %, et en
  désaccord avec la dernière ligne : la veille annoncée est posée à la date de
  cette séance (« posée ») ;
- sinon (« refusée ») : les performances sur 5 séances et 1 mois sortent `null`
  avec leur raison. La veille égale à la dernière ligne alors qu'une séance
  manque est le cas de Shanghai à l'ouverture (D145) : les métadonnées parlent
  encore de la séance d'avant.

Critères fixés AVANT la lecture :

- P1 : 0 ligne posée en désaccord (0,02 %) avec la clôture de ce jour vue
  séance close à une AUTRE lecture (`references` de D145, cours compris). Une
  ligne posée sans référence est comptée à part, jamais dite juste ;
- P2 : au moins 50 lignes posées et jugées, sur au moins 5 indices ;
- P3 : lectures refusées, 2 % au plus des lectures où une séance manque ;
- P4 (le calendrier ne ment pas) : aucune ligne d'un an, sur les treize indices
  servis, datée d'un jour que le calendrier dit fermé.

Informatif : séances d'un an absentes des lignes (trous intérieurs) ; première
et dernière lecture où la veille manque, par indice et par jour, donc la durée
vue et les places d'Europe et d'Amérique touchées.

Sortie 3, rien d'écrit, si aucune lecture n'aboutit.

Ajout du 2026-12-16 vers 02:30 UTC, APRÈS lecture : bloc `servis`, le même
compte sur les treize indices servis, et l'effet sur leurs performances à la
dernière lecture. P1 échoue sur `^NZ50` seul (non servi), P4 sur `^VIX` (coté
des jours fériés de New York). La règle codée diffère en un point de la
candidate : veille confirmée ET égale à la dernière ligne -> rien ne change au
lieu d'un refus, parce que le calendrier peut ouvrir un jour que la place ferme
(`^KS11`, 2026-07-17) ou qu'une tempête l'a fermée.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from scripts.measure_veille_indices import NEUFS, SERVIS, agree, load, read_day, references

OUT = "docs/phase0/seance-manquante.json"
CALENDARS = {
    "^GSPC": "XNYS", "^IXIC": "XNYS", "^DJI": "XNYS", "^RUT": "XNYS", "^VIX": "XNYS",
    "^FCHI": "XPAR", "^GDAXI": "XETR", "^FTSE": "XLON", "^STOXX50E": "XETR",
    "^N225": "XTKS", "^HSI": "XHKG", "^KS11": "XKRX", "^AXJO": "XASX",
    "^NZ50": "XNZE", "^AORD": "XASX", "^TWII": "XTAI", "^STI": "XSES", "^KLSE": "XKLS",
    "^JKSE": "XIDX", "000001.SS": "XSHG", "399001.SZ": "XSHG", "^BSESN": "XBOM",
    "^NSEI": "XBOM", "^HSCE": "XHKG", "^KQ11": "XKRX", "^IBEX": "XMAD", "^AEX": "XAMS",
    "^SSMI": "XSWX", "^BFX": "XBRU", "FTSEMIB.MI": "XMIL", "^GSPTSE": "XTSE",
    "^BVSP": "BVMF", "^MXX": "XMEX",
}


def sessions(symbol: str, start: str, end: str) -> list[str]:
    import exchange_calendars as xcals

    cal = xcals.get_calendar(CALENDARS[symbol])
    return [d.date().isoformat() for d in cal.sessions_in_range(start, end)]


def freeze() -> int:
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    from app.services.yfinance_service import YFinanceService as Svc
    from scripts.measure_ouverture_indices import META_FIELDS

    session = curl_requests.Session(impersonate="chrome124")
    reads = []
    for symbol in (*SERVIS, *NEUFS):
        read: dict = {
            "symbol": symbol,
            "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        try:
            ticker = yf.Ticker(symbol, session=session)
            rows = Svc._daily_closes(ticker.history(period="1y"))  # noqa: SLF001
            meta = ticker.history_metadata or {}
            read.update({k: meta.get(k) for k in META_FIELDS})
            read["rows"] = [[d[:10], c] for d, c in rows]
        except Exception as e:  # noqa: BLE001 — nommée dans le gel
            read["error"] = type(e).__name__
        reads.append(read)
    if all("error" in r or not r["rows"] for r in reads):
        sys.stdout.write("aucune lecture -- rien d'ecrit\n")
        return 3
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('{"reads": [\n')
        fh.write(",\n".join(json.dumps(r, ensure_ascii=False) for r in reads))
        fh.write("\n]}\n")
    return 0


def apply_rule(read: dict) -> dict | None:
    """`None` sans séance manquante ; sinon la ligne posée, ou le refus."""
    day = read_day(read)
    before = [(d, c) for d, c in read["rows"] if day and d < day]
    if not before:
        return None
    last_date, last_close = before[-1]
    missing = [d for d in sessions(read["symbol"], last_date, day) if last_date < d < day]
    if not missing:
        return None
    out = {"symbol": read["symbol"], "read_at": read["read_at"], "day": day, "missing": missing}
    price, prev = read["regularMarketPrice"], read["previousClose"]
    pct = read["regularMarketChangePercent"]
    published = price / (1 + pct / 100) if price and pct is not None else None
    if len(missing) > 1:
        return {**out, "refused": "several_sessions_missing"}
    if not agree(prev, published):
        return {**out, "refused": "previous_close_not_confirmed"}
    if agree(prev, last_close):
        return {**out, "refused": "previous_close_is_last_row"}
    return {**out, "row": [missing[0], prev]}


def perf(before: list[float], price: float, n: int) -> float:
    return round((price / before[-n] - 1) * 100, 3)


def analyse(reads: list[dict], year: list[dict]) -> dict:
    usable = [r for r in [*reads, *year] if "error" not in r and r["rows"]]
    found = [o for o in map(apply_rule, usable) if o]
    truth = references(reads, by_price=True)
    good, bad, no_ref = [], [], []
    for o in found:
        if "row" not in o:
            continue
        d, value = o["row"]
        ref = truth.get(o["symbol"], {}).get(d)
        (no_ref if ref is None else good if agree(value, ref) else bad).append(o)
    refused = [o for o in found if "refused" in o]
    spans: dict[str, list] = {}
    for o in found:
        span = spans.setdefault(f"{o['symbol']} {o['day']}", [o["read_at"], o["read_at"], 0])
        span[0], span[1] = min(span[0], o["read_at"]), max(span[1], o["read_at"])
        span[2] += 1
    holes, closed_days = {}, {}
    for r in year:
        if "error" in r or not r["rows"]:
            holes[r["symbol"]] = r.get("error", "vide")
            continue
        dates = [d for d, _ in r["rows"]]
        expected = sessions(r["symbol"], dates[0], dates[-1])
        holes[r["symbol"]] = sorted(set(expected) - set(dates))
        extra = sorted(set(dates) - set(expected))
        if extra:
            closed_days[r["symbol"]] = extra
    judged = sorted({o["symbol"] for o in good})
    servis: dict[str, dict] = {}
    for verdict, group in (("juste", good), ("fausse", bad), ("sans_reference", no_ref),
                           ("refusee", refused)):
        for o in group:
            if o["symbol"] in SERVIS:
                count = servis.setdefault(o["symbol"], {})
                count[verdict] = count.get(verdict, 0) + 1
    for r in year:
        o = apply_rule(r) if r["symbol"] in servis and "error" not in r else None
        if o and "row" in o:
            before = [c for d, c in r["rows"] if d < o["day"]]
            price = r["regularMarketPrice"]
            servis[r["symbol"]]["perf_5_et_22"] = {
                "servie": [perf(before, price, n) for n in (5, 22)],
                "completee": [perf([*before, o["row"][1]], price, n) for n in (5, 22)],
            }
    return {
        "servis": servis,
        "lectures": len(usable), "seance_manquante": len(found),
        "posees_justes": len(good), "indices": judged,
        "posees_fausses": [[o["symbol"], o["read_at"], o["row"]] for o in bad],
        "sans_reference": [[o["symbol"], o["read_at"], o["row"]] for o in no_ref],
        "refusees": [[o["symbol"], o["read_at"], o["missing"], o["refused"]] for o in refused],
        "p1": not bad,
        "p2": len(good) >= 50 and len(judged) >= 5,
        "p3": len(refused) <= 0.02 * len(found),
        "p4": bool(year) and not any(s in closed_days for s in SERVIS),
        "durees": spans, "trous_un_an": holes, "lignes_un_jour_ferme": closed_days,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", nargs="?", choices=("fige", "analyse"), default="analyse")
    if parser.parse_args().action == "fige":
        return freeze()
    with open(OUT, encoding="utf-8") as fh:
        year = json.load(fh)["reads"]
    sys.stdout.write(json.dumps(analyse(load(), year), indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
