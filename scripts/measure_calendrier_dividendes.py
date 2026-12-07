"""D139, Phase 0 — où lire un calendrier de dividendes entier, qui lève sur une panne ?

    python -m scripts.measure_calendrier_dividendes collecte
    python -m scripts.measure_calendrier_dividendes analyse

`collecte` (réseau) écrit `docs/phase0/calendrier-dividendes.json` ; `analyse`
(hors réseau) le relit. Sort en 3, sans rien écrire, si le témoin `KO` est muet.

Le défaut est déjà mesuré (D137, S4) : réseau coupé, `get_dividends` rend `{}`,
gardé 604 800 s. Reste à choisir la lecture qui le remplace.

Panel, par règle : les titres gelés par D134 (calendrier des divisions, donc des
séries amputées), les lignes détenues et suivies, et `PAYERS` : mensuels,
hebdomadaires, versements exceptionnels, places en sous-unité (pence, cents
sud-africains, agorot), sociétés qui déclarent dans une autre devise que leur
cours, fonds.

Par titre, au même instant : le calendrier servi aujourd'hui (`Ticker.dividends`,
tiré du quotidien), et les événements `dividends` de la réponse BRUTE de Yahoo,
en quotidien et en mensuel, au jour de la place, avec leur devise quand elle y est.

## Critères, fixés AVANT lecture

- V1. Titres entiers (règle D134 non déclenchée) : le mensuel brut égale le
  quotidien brut, date ET montant (écart relatif 1e-6), sur TOUS. Chaque écart se
  lit à la main. Deux détachements d'un même mois fusionnés ou perdus, ne
  serait-ce que sur un titre : le mensuel est refusé.
- V2. Même comparaison, quotidien brut contre calendrier servi. Tenu : la lecture
  brute ne change rien à ce que les écrans montrent.
- V3. Titres amputés qui versent : lequel des deux bruts porte le calendrier
  entier ? Le quotidien est refusé s'il perd un détachement que l'autre porte.
- V4. Devise : nombre d'événements dont la devise diffère de celle du cours, et
  ce que le calendrier servi en fait. yfinance y colle la devise au montant
  (« 0.5 USD », lu dans son code) et `parse_dividends` écarte alors la ligne en
  silence : un détachement perdu. Compter, ne rien convertir.
- V5. Nombre de détachements FUTURS à l'instant de la lecture. Au moins un : il
  est écarté, comme une division.
- V6. Trois états séparés : réseau coupé → exception ; symbole inconnu → 404 ;
  titre sans versement → réponse avec bougies, calendrier vide.

Décision : le mensuel si V1, V3 et V6 tiennent ; sinon le quotidien brut s'il
tient V2, V3 et V6 ; sinon l'union des deux, si elle ne crée aucun doublon sur
les titres entiers. Dans tous les cas, une panne lève.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from scripts.measure_division_historique import FREEZE as D134
from scripts.measure_division_historique import WITNESSES, rule

OUT = D134.with_name("calendrier-dividendes.json")
PAYERS = (
    # détenues ou suivies, hors WITNESSES
    "VOXR", "NAVN", "RS",
    # trimestriels anciens, divisions multiples
    "KO", "PG", "JNJ", "XOM", "MSFT", "NVDA", "WMT", "GE", "AVGO", "TSLA",
    # versements exceptionnels proches d'un ordinaire
    "COST", "CME", "F", "PGR", "EOG", "DDS", "CALM",
    # mensuels et hebdomadaires
    "O", "MAIN", "AGNC", "STAG", "LTC", "JEPI", "TLT", "TSLY", "NVDY", "ULTY", "XDTE", "QDTE",
    # sous-unités
    "VOD.L", "BHP.L", "SHEL.L", "ULVR.L", "LGEN.L", "HSBA.L", "BP.L", "AZN.L", "GSK.L", "VUSA.L",
    "NPN.JO", "SOL.JO", "AGL.JO", "TEVA.TA", "LUMI.TA", "ICL.TA",
    # autres places
    "7203.T", "8035.T", "MC.PA", "TTE.PA", "SAP.DE", "ALV.DE", "ASML.AS", "NOVO-B.CO", "EQNR.OL",
    "0700.HK", "0005.HK", "RELIANCE.NS", "SHOP.TO", "ENB.TO", "CBA.AX", "RIO.AX", "PETR4.SA", "NESN.SW",
    # ADR et fonds
    "TM", "SONY", "BHP", "SHEL", "SPUS", "HLAL", "SPY", "SMH",
)
URL = "https://query2.finance.yahoo.com/v8/finance/chart/{}"
ORIGIN = datetime(1970, 1, 1, tzinfo=timezone.utc)


def raw_calendar(session: Any, symbol: str, interval: str) -> dict[str, Any]:
    now = int(datetime.now(timezone.utc).timestamp())
    response = session.get(
        URL.format(quote(symbol, safe="^=")),
        params={"period1": now - 3122064000, "period2": now, "interval": interval, "events": "div"},
        timeout=20,
    )
    if response.status_code != 200:
        return {"status": response.status_code}
    result = response.json()["chart"]["result"][0]
    zone = ZoneInfo(result["meta"]["exchangeTimezoneName"])
    events = ((result.get("events") or {}).get("dividends") or {}).values()
    return {
        "status": 200,
        "candles": len(result.get("timestamp") or []),
        "currency": result["meta"].get("currency"),
        # jour à la place, montant, devise, en avance sur la lecture ?
        "plan": sorted(
            (
                [
                    str((ORIGIN + timedelta(seconds=e["date"])).astimezone(zone).date()),
                    e.get("amount"),
                    e.get("currency"),
                    e["date"] > now,
                ]
                for e in events
            ),
            key=lambda e: (e[0], str(e[1])),
        ),
    }


def _read(symbol: str) -> dict[str, Any]:
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    row: dict[str, Any] = {}
    session = curl_requests.Session(impersonate="chrome124")
    try:
        ticker = yf.Ticker(symbol, session=session)
        row["served"] = sorted(
            [str(i.date()), a if isinstance(a, str) else float(a)] for i, a in ticker.dividends.items()
        )
        frame = ticker.history(period="1y", interval="1d", auto_adjust=False)
        row["daily_1y"] = [str(i.date()) for i, c in zip(frame.index, frame["Close"]) if c == c]
        row["first_trade"] = (ticker.history_metadata or {}).get("firstTradeDate")
        frame = ticker.history(period="1y", interval="1mo", auto_adjust=False)
        row["monthly"] = [
            [str(i.date()), None if v != v else float(v)] for i, v in zip(frame.index, frame["Volume"])
        ]
    except Exception as e:  # noqa: BLE001 — l'erreur est une lecture, gardée nommée
        row["error"] = f"{type(e).__name__}: {e}"[:160]
    for interval in ("1d", "1mo"):
        try:
            row[f"raw_{interval}"] = raw_calendar(session, symbol, interval)
        except Exception as e:  # noqa: BLE001 — idem
            row[f"raw_{interval}"] = {"status": f"{type(e).__name__}: {e}"[:160]}
    return row


def _states() -> dict[str, Any]:
    """V6."""
    from curl_cffi import requests as curl_requests

    from scripts.measure_prix_manquant_cache import DeadSession

    live, out = curl_requests.Session(impersonate="chrome124"), {}
    for interval in ("1d", "1mo"):
        try:
            raw_calendar(DeadSession(impersonate="chrome124"), "KO", interval)
            out[f"coupe_{interval}"] = "rendu"
        except Exception as e:  # noqa: BLE001 — la classe d'erreur EST la lecture
            out[f"coupe_{interval}"] = type(e).__name__
        out[f"inconnu_{interval}"] = raw_calendar(live, "ZZZQQX", interval)
        out[f"sans_versement_{interval}"] = raw_calendar(live, "TTAN", interval)
    return out


def collecte() -> int:
    frozen = json.loads(D134.read_text(encoding="utf-8"))
    symbols = list(dict.fromkeys([*frozen["rows"], *WITNESSES, *PAYERS]))
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    states = _states()
    with ThreadPoolExecutor(4) as pool:
        rows = dict(zip(symbols, pool.map(_read, symbols)))
    if not rows["KO"].get("served"):
        sys.stdout.write("temoin KO muet, rien d'ecrit\n")
        return 3
    OUT.write_text(
        json.dumps(
            {"started_at": started, "splits": frozen["splits"], "states": states, "rows": rows},
            separators=(",", ":"), ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return analyse()


def _missing(left: list, right: list) -> list:
    """Les lignes de `left` sans jumelle (même jour, même montant) dans `right`."""

    def same(a: Any, b: Any) -> bool:
        if isinstance(a, str) or isinstance(b, str) or a is None or b is None:
            return a == b
        return abs(a - b) <= 1e-6 * max(abs(a), abs(b))

    rest, out = [e[:2] for e in right], []
    for day, amount, *_ in left:
        twin = next((e for e in rest if e[0] == day and same(e[1], amount)), None)
        if twin is None:
            out.append([day, amount])
        else:
            rest.remove(twin)
    return out


def analyse() -> int:
    data = json.loads(OUT.read_text(encoding="utf-8"))
    today = date.fromisoformat(data["started_at"][:10])
    tally: Counter[str] = Counter()
    for symbol, row in data["rows"].items():
        daily, monthly = row["raw_1d"].get("plan"), row["raw_1mo"].get("plan")
        if daily is None or monthly is None or "error" in row:
            tally["non_lus"] += 1
            sys.stdout.write(f"  NON LU {symbol} {row['raw_1d']['status']} {row['raw_1mo']['status']}\n")
            continue
        served, cut = row["served"], rule(row, today)[1]
        kind = "ampute" if cut else "entier"
        tally[kind] += 1
        tally[f"{kind}_verse"] += bool(daily or monthly)
        tally["detachements"] += len(daily)
        months = Counter(e[0][:7] for e in daily)
        tally["mois_a_deux_detachements"] += sum(n > 1 for n in months.values())
        tally["futurs"] += sum(e[3] for e in daily + monthly)
        other = [e for e in daily if e[2] and e[2] != row["raw_1d"]["currency"]]
        tally["devise_autre"] += len(other)
        texts = [e for e in served if isinstance(e[1], str)]
        tally["servis_en_texte"] += len(texts)
        if other or texts:
            sys.stdout.write(
                f"  DEVISE {symbol} cours={row['raw_1d']['currency']} autres={len(other)} sur {len(daily)} "
                f"textes={len(texts)} exemple={(other or texts)[-1]}\n"
            )
        pairs = {
            "quotidien-mensuel": _missing(daily, monthly),
            "mensuel-quotidien": _missing(monthly, daily),
            "quotidien-servi": _missing(daily, served),
            "servi-quotidien": _missing(served, daily),
        }
        tally[f"{kind}_mensuel_egal"] += not (pairs["quotidien-mensuel"] or pairs["mensuel-quotidien"])
        tally[f"{kind}_servi_egal"] += not (pairs["quotidien-servi"] or pairs["servi-quotidien"])
        for name, gap in pairs.items():
            if gap:
                sys.stdout.write(
                    f"  {kind.upper()} {symbol} {name} : {len(gap)} "
                    f"(q={len(daily)} m={len(monthly)} s={len(served)}) {gap[:2]} .. {gap[-2:]}\n"
                )
    for key in sorted(tally):
        sys.stdout.write(f"{key} : {tally[key]}\n")
    for key, value in data["states"].items():
        sys.stdout.write(f"{key} : {value}\n")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mesure", choices=("collecte", "analyse"))
    sys.exit(collecte() if parser.parse_args().mesure == "collecte" else analyse())
