"""D147 — la séance close sans cours : la cotation du même instant la dit-elle ?

    python -m scripts.measure_veille_sans_cours collecte   # un tour de lecture
    python -m scripts.measure_veille_sans_cours collecte --jusqua 2026-12-11T07:55:00Z
    python -m scripts.measure_veille_sans_cours            # relit le gel, rend le verdict

`collecte` AJOUTE ses lectures au gel. Par titre : la série quotidienne de
yfinance (`auto_adjust=False`, les prix cotés) et la cotation `.info` lue dans la
même minute.

Connu AVANT d'écrire ces critères, le vendredi 2026-12-11 vers 06:02 UTC au MCP :
la ligne du 10/12 sans cours sur `AIXA.DE`, `MC.PA`, `ISDW.L`, sans clôture sur
`HSBA.L`, complète sur `RIO` et `6525.T`. Ces six titres sont marqués `deja_lu`
et ne comptent dans aucun critère.

Panel, tiré par une règle et gelé au premier tour : pour chaque place de
`PLACES`, les cinq plus grosses capitalisations (`yf.screen`) dont le pays du
siège est celui de la place ; plus le portefeuille et la watchlist.

Définitions, pour une lecture :

- « D » : dernière séance close de la place à l'instant de la lecture
  (calendrier publié, séances écourtées comprises) ;
- « trouée » : la série porte la ligne D avec au moins un des quatre prix absent ;
- « la cotation clôt D » : un cours, horodaté le jour D de la place et à la
  cloche publiée ou après (la règle de D91) ;
- « référence » : la dernière lecture qui porte la ligne D avec ses quatre prix ;
- « accord » : moins de 0,05 % d'écart relatif avec la référence.

Critères fixés AVANT la lecture, sur les cas (titre, séance) vus troués, hors
`deja_lu`, dont la référence est lue :

- C0 (couverture) : au moins 15 cas sur au moins 3 places.
- C1 (la clôture) : là où la cotation clôt D, son cours s'accorde à la clôture
  de référence dans 100 % des cas.
- C2 (les trois autres) : de même pour l'ouverture, le plus haut et le plus bas
  de la cotation, dans 100 % des cas, prix par prix.

C0 et C1 tenus : la clôture absente se complète par la cotation qui clôt D, et se
nomme ; chacun des trois autres prix seulement si C2 le tient. C1 échoué : rien
n'est complété, la ligne trouée est nommée au payload avec sa raison.
Informatif : titres troués par place, heures où ils le sont, cotations qui ne
closent pas D.

Un titre illisible est noté `error`, jamais remplacé. Sortie 3, rien d'écrit, si
aucune lecture n'aboutit.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

OUT = "docs/phase0/veille-sans-cours.json"
EVERY_SECONDS = 900
GAP = 0.0005
PER_PLACE = 5
MIN_CASES = 15
MIN_PLACES = 3

# place Yahoo -> (région du screener, pays du siège, calendrier publié)
PLACES = {
    "GER": ("de", "Germany", "XETR"),
    "PAR": ("fr", "France", "XPAR"),
    "LSE": ("gb", "United Kingdom", "XLON"),
    "AMS": ("nl", "Netherlands", "XAMS"),
    "MIL": ("it", "Italy", "XMIL"),
    "MCE": ("es", "Spain", "XMAD"),
    "EBS": ("ch", "Switzerland", "XSWX"),
    "STO": ("se", "Sweden", "XSTO"),
    "JPX": ("jp", "Japan", "XTKS"),
    "HKG": ("hk", "Hong Kong", "XHKG"),
    "ASX": ("au", "Australia", "XASX"),
    "NYQ": ("us", "United States", "XNYS"),
}
CALENDARS = {**{place: mic for place, (_, _, mic) in PLACES.items()},
             "NMS": "XNYS", "NGM": "XNYS"}
HELD = ("RIO", "AIXA.DE", "EOG", "TMDX", "TTAN",
        "NAVN", "6525.T", "RS", "MPWR", "KEX", "ARDX")
SEEN = ("AIXA.DE", "MC.PA", "ISDW.L", "HSBA.L", "RIO", "6525.T")
PRICES = ("open", "high", "low", "close")
QUOTE_KEYS = {"open": "regularMarketOpen", "high": "regularMarketDayHigh",
              "low": "regularMarketDayLow", "close": "regularMarketPrice"}


def instant(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def now_text() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def draw_panel(session) -> dict:
    import yfinance as yf

    panel: dict[str, str] = {}
    for place, (region, country, _) in PLACES.items():
        query = yf.EquityQuery("and", [yf.EquityQuery("eq", ["region", region]),
                                       yf.EquityQuery("eq", ["exchange", place])])
        found = yf.screen(query, sortField="intradaymarketcap", sortAsc=False,
                          size=60, session=session)["quotes"]
        kept = 0
        for row in found:
            if kept == PER_PLACE:
                break
            symbol = row["symbol"]
            if (yf.Ticker(symbol, session=session).info or {}).get("country") == country:
                panel[symbol] = "tire"
                kept += 1
        sys.stdout.write(f"{place} : {kept} titres\n")
    for symbol in HELD:
        panel[symbol] = "detenu_ou_suivi"
    for symbol in SEEN:
        panel[symbol] = "deja_lu"
    return panel


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and value == value else None


def read_symbol(session, symbol: str) -> dict:
    import yfinance as yf

    out: dict = {"symbol": symbol, "read_at": now_text()}
    try:
        ticker = yf.Ticker(symbol, session=session)
        frame = ticker.history(period="1mo", interval="1d", auto_adjust=False)
        out["rows"] = [
            {"date": day.date().isoformat(), "volume": _number(row["Volume"]),
             **{p: _number(row[p.capitalize()]) for p in PRICES}}
            for day, row in frame.iterrows()
        ][-4:]
        info = ticker.info or {}
        out["place"] = info.get("exchange")
        out["tz"] = info.get("exchangeTimezoneName")
        out["market_state"] = info.get("marketState")
        out["quote"] = {p: _number(info.get(k)) for p, k in QUOTE_KEYS.items()}
        out["quote"]["volume"] = _number(info.get("regularMarketVolume"))
        out["quote"]["time"] = _number(info.get("regularMarketTime"))
        if not out["rows"]:
            out["error"] = "serie vide"
    except Exception as e:  # noqa: BLE001 — nommée dans le gel
        out["error"] = type(e).__name__
    return out


def load() -> dict:
    if not os.path.exists(OUT):
        return {"panel": {}, "reads": []}
    with open(OUT, encoding="utf-8") as fh:
        return json.load(fh)


def save(frozen: dict) -> None:
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('{"panel": ' + json.dumps(frozen["panel"]) + ',\n"reads": [\n')
        fh.write(",\n".join(json.dumps(r, separators=(",", ":")) for r in frozen["reads"]))
        fh.write("\n]}\n")


def collect(until: datetime) -> int:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")
    frozen, read_ok = load(), 0
    if not frozen["panel"]:
        try:
            frozen["panel"] = draw_panel(session)
        except Exception as e:  # noqa: BLE001 — pas de panel, pas de mesure
            sys.stdout.write(f"panel non tire ({type(e).__name__}) -- rien d'ecrit\n")
            return 3
    while True:
        turn = time.monotonic()
        batch = [read_symbol(session, s) for s in frozen["panel"]]
        read_ok += sum("error" not in r for r in batch)
        frozen["reads"] += batch
        # Réécrit à chaque tour : un arrêt du poste ne perd pas la matinée.
        if read_ok:
            save(frozen)
        wait = max(0.0, EVERY_SECONDS - (time.monotonic() - turn))
        if datetime.now(timezone.utc) + timedelta(seconds=wait) > until:
            break
        time.sleep(wait)
    if not read_ok:
        sys.stdout.write("aucune lecture -- rien d'ecrit\n")
        return 3
    return 0


def last_close(mic: str, at: datetime) -> tuple[str, datetime]:
    """(séance, cloche) : la dernière séance close de la place à `at`."""
    import exchange_calendars as xcals

    calendar = xcals.get_calendar(mic)
    day = at.date() + timedelta(days=1)
    for session in reversed(calendar.sessions_in_range(day - timedelta(days=12), day)):
        close = calendar.session_close(session).to_pydatetime()
        if close <= at:
            return session.date().isoformat(), close
    raise ValueError(f"aucune seance close avant {at.isoformat()}")


def row_of(read: dict, day: str) -> dict | None:
    return next((r for r in read["rows"] if r["date"] == day), None)


def complete(row: dict | None) -> bool:
    return row is not None and all(row[p] is not None for p in PRICES)


def quote_closes(read: dict, day: str, bell: datetime) -> bool:
    quote = read.get("quote") or {}
    if quote.get("close") is None or not quote.get("time") or not read.get("tz"):
        return False
    at = datetime.fromtimestamp(quote["time"], tz=timezone.utc)
    local: date = at.astimezone(ZoneInfo(read["tz"])).date()
    return local.isoformat() == day and at >= bell


def analyse(frozen: dict) -> dict:
    reads = sorted((r for r in frozen["reads"] if "error" not in r),
                   key=lambda r: r["read_at"])
    holed: dict[tuple[str, str], list[tuple[dict, datetime]]] = {}
    reference: dict[tuple[str, str], dict] = {}
    unjudged: set[str] = set()
    for read in reads:
        for row in read["rows"]:
            if complete(row):
                reference[(read["symbol"], row["date"])] = row
        mic = CALENDARS.get(read.get("place"))
        if mic is None:
            unjudged.add(read["symbol"])
            continue
        day, bell = last_close(mic, instant(read["read_at"]))
        row = row_of(read, day)
        if row is not None and not complete(row):
            holed.setdefault((read["symbol"], day), []).append((read, bell))

    cases, places = 0, set()
    compared = {p: [0, 0] for p in PRICES}  # [comparés, en accord]
    faults: list[str] = []
    not_closing: list[str] = []
    for (symbol, day), seen in sorted(holed.items()):
        if frozen["panel"].get(symbol) == "deja_lu" or (symbol, day) not in reference:
            continue
        cases += 1
        places.add(seen[0][0]["place"])
        ref = reference[(symbol, day)]
        closing = [read for read, bell in seen if quote_closes(read, day, bell)]
        if not closing:
            not_closing.append(f"{symbol} {day}")
        for price in PRICES:
            values = [r["quote"][price] for r in closing if r["quote"][price] is not None]
            if not values or not ref[price]:
                continue
            wrong = [v for v in values if abs(v / ref[price] - 1) > GAP]
            compared[price][0] += 1
            compared[price][1] += not wrong
            if wrong:
                faults.append(f"{symbol} {day} {price} : {wrong[0]} contre {ref[price]}")

    covered = cases >= MIN_CASES and len(places) >= MIN_PLACES

    def verdict(price: str) -> bool | None:
        total, agreed = compared[price]
        return total == agreed if covered and total else None

    by_place: dict[str, int] = {}
    for (_, _), seen in holed.items():
        by_place[seen[0][0]["place"]] = by_place.get(seen[0][0]["place"], 0) + 1
    return {
        "reads": len(frozen["reads"]),
        "errors": sum("error" in r for r in frozen["reads"]),
        "troues_par_place": by_place,
        "troues": sorted(f"{s} {d}" for s, d in holed),
        "heures": sorted({r["read_at"][:13] for seen in holed.values() for r, _ in seen}),
        "cas_avec_reference": cases,
        "places_avec_reference": sorted(places),
        "c0": covered,
        "c1": verdict("close"),
        "c2": {p: verdict(p) for p in ("open", "high", "low")},
        "compares_en_accord": compared,
        "fautes": faults,
        "cotation_ne_clot_pas": not_closing,
        "places_non_jugees": sorted(unjudged),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", nargs="?", choices=("collecte", "analyse"), default="analyse")
    parser.add_argument("--jusqua", help="instant ISO 8601 avec fuseau ; absent : un seul tour")
    args = parser.parse_args()
    if args.action == "collecte":
        code = collect(instant(args.jusqua) if args.jusqua else datetime.now(timezone.utc))
        if code:
            return code
    sys.stdout.write(json.dumps(analyse(load()), indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
