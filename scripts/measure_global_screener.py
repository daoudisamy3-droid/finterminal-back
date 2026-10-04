#!/usr/bin/env python
"""Sonde du screener MONDIAL (`yf.screen`) — la mesure derrière le lot.

Elle n'écrit rien en base et n'appelle aucune route du dépôt : elle interroge
l'endpoint de screener de Yahoo, celui que `yfinance.screen` poste, et rend
des comptes. Tout chiffre de `docs/phase0/global-screener.md` sort d'ici.

POURQUOI ELLE POSTE LE CORPS À LA MAIN AU LIEU D'APPELER `yf.screen`
-------------------------------------------------------------------
Parce que la question mesurée est précisément **ce que la bibliothèque laisse
passer et ce qu'elle refuse**. `EquityQuery` valide les noms de champs contre
sa propre table ; pour mesurer qu'un de ces noms est faux, il faut pouvoir
l'envoyer quand même. Le code de PRODUCTION, lui, passe par `EquityQuery`
(cf. `app/services/yahoo_global_screener.py`) : la sonde mesure, la route
sert.

MODES (positionnels, jamais `--mesure`)
---------------------------------------
    python scripts/measure_global_screener.py criteres
    python scripts/measure_global_screener.py categories
    python scripts/measure_global_screener.py places
    python scripts/measure_global_screener.py pannes
    python scripts/measure_global_screener.py bornes
    python scripts/measure_global_screener.py unites
    python scripts/measure_global_screener.py base
    python scripts/measure_global_screener.py tout

`base` est le seul mode qui sorte du périmètre Yahoo : il interroge NOTRE
screener en production pour chiffrer le gain, et exige donc deux variables
d'environnement, `FINTERMINAL_BASE_URL` et `FINTERMINAL_API_KEY`. Sans elles
il le dit et s'arrête — il n'invente aucun compte.
"""

from __future__ import annotations

import collections
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

SCREENER_URL = "https://query2.finance.yahoo.com/v1/finance/screener"
PARAMS = {
    "corsDomain": "finance.yahoo.com",
    "formatted": "false",
    "lang": "en-US",
    "region": "US",
}

# Les cinq champs CATÉGORIELS de la table de la bibliothèque. Ils n'acceptent
# ni `GT` ni `LT`, d'où leur mise à l'écart des sondes numériques.
CATEGORICAL = ("region", "sector", "industry", "exchange", "peer_group")

# Le nom que la bibliothèque annonce et que Yahoo REFUSE : deux vrais champs
# collés faute d'une virgule dans `yfinance.const`. Mesuré, pas recopié.
CONCATENATED = "netepsbasic.lasttwelvemonthsnetepsdiluted.lasttwelvemonths"
SPLIT_INTO = ("netepsbasic.lasttwelvemonths", "netepsdiluted.lasttwelvemonths")


def _data() -> Any:
    from yfinance.data import YfData

    return YfData()


def eq(field: str, value: Any) -> dict[str, Any]:
    return {"operator": "EQ", "operands": [field, value]}


def gt(field: str, value: float) -> dict[str, Any]:
    return {"operator": "GT", "operands": [field, value]}


def and_(*ops: dict[str, Any]) -> dict[str, Any]:
    return {"operator": "AND", "operands": list(ops)}


class Probe:
    """Un posteur qui ne lève jamais et qui NOMME ce qui s'est passé."""

    def __init__(self) -> None:
        self._d = _data()
        self.calls = 0

    def post(
        self,
        query: dict[str, Any] | None,
        size: int = 0,
        offset: int = 0,
        sort_field: str = "ticker",
        sort_desc: bool = True,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "offset": offset,
            "size": size,
            "sortField": sort_field,
            "sortType": "DESC" if sort_desc else "ASC",
            "userId": "",
            "userIdType": "guid",
            "quoteType": "EQUITY",
        }
        if query is not None:
            body["query"] = query
        self.calls += 1
        try:
            resp = self._d.post(SCREENER_URL, body=body, params=PARAMS)
        except Exception as e:  # noqa: BLE001
            return {"kind": "exception", "detail": type(e).__name__}
        try:
            payload = resp.json()
        except Exception:  # noqa: BLE001
            return {"kind": "not_json", "status": resp.status_code}
        finance = payload.get("finance") or {}
        if finance.get("error"):
            return {
                "kind": "error",
                "status": resp.status_code,
                "detail": (finance["error"] or {}).get("description"),
            }
        result = (finance.get("result") or [{}])[0]
        return {
            "kind": "ok",
            "status": resp.status_code,
            "total": result.get("total"),
            "quotes": result.get("quotes") or [],
        }

    def total(self, query: dict[str, Any] | None, **kw: Any) -> Any:
        out = self.post(query, **kw)
        return out.get("total") if out["kind"] == "ok" else out


def library_fields() -> tuple[list[str], list[str]]:
    """(noms numériques utilisables, noms annoncés par la bibliothèque)."""
    from yfinance.screener.query import EQUITY_SCREENER_FIELDS as F

    announced: list[str] = []
    for group in F.values():
        for name in group:
            if name not in announced:
                announced.append(name)
    numeric = [n for n in announced if n not in CATEGORICAL and n != CONCATENATED]
    return numeric, announced


def declared_values(field: str) -> list[str]:
    from yfinance.screener.query import EQUITY_SCREENER_EQ_MAP as M

    raw = M[field]
    if isinstance(raw, dict):
        return sorted(set().union(*raw.values()))
    return sorted(raw)


# --- criteres ---------------------------------------------------------------


def mode_criteres(p: Probe) -> None:
    """Un critère par ligne : Yahoo connaît-il le nom, et qui répond.

    Trois oracles, parce qu'un seul ne sépare pas les cas :

    1. `sortField` — Yahoo VALIDE le champ de tri et refuse un nom inconnu en
       400. C'est le seul oracle exact du « ce nom existe-t-il ».
    2. `GT(champ, -1e15)` — combien de lignes PORTENT une valeur.
    3. `GT(champ, +1e15)` — doit rendre 0. Si ça rend le total du périmètre,
       le filtre a été IGNORÉ, et c'est le faux vert le plus dangereux de
       cette source.
    """
    numeric, announced = library_fields()
    names = [*numeric, *SPLIT_INTO]
    print("annonces_bibliotheque=%d  numeriques=%d  sondes=%d"
          % (len(announced), len(numeric), len(names)))

    print("\n-- oracle sortField (nom connu de Yahoo ?) --")
    rejected = []
    for name in [*announced, *SPLIT_INTO]:
        out = p.post(eq("region", "fr"), sort_field=name)
        if out["kind"] != "ok":
            rejected.append((name, out.get("status"), out.get("detail")))
    print("noms_refuses_par_yahoo=%d" % len(rejected))
    for name, status, detail in rejected:
        print("   REFUSE %s -> %s %s" % (name, status, detail))

    base_fr = p.total(eq("region", "fr"))
    base_us = p.total(eq("region", "us"))
    print("\n-- couverture par critere (region fr=%s, us=%s) --" % (base_fr, base_us))
    ignored, empty_fr, broken = [], [], []
    rows = []
    for name in sorted(names):
        with_fr = p.total(and_(eq("region", "fr"), gt(name, -1e15)))
        impossible = p.total(and_(eq("region", "fr"), gt(name, 1e15)))
        with_us = p.total(and_(eq("region", "us"), gt(name, -1e15)))
        rows.append((name, with_fr, impossible, with_us))
        if not isinstance(with_fr, int):
            broken.append((name, with_fr))
            continue
        if impossible == base_fr:
            ignored.append(name)
        if with_fr == 0:
            empty_fr.append((name, with_us))
        print("%-62s fr=%-10s borne_impossible=%-10s us=%-10s"
              % (name, with_fr, impossible, with_us))
    print("\ncriteres_ignores_en_silence=%d" % len(ignored))
    for name in ignored:
        print("   IGNORE %s" % name)
    print("criteres_en_panne=%d" % len(broken))
    for name, detail in broken:
        print("   PANNE %s -> %s" % (name, detail))
    print("criteres_vides_hors_us=%d" % len(empty_fr))
    for name, with_us in empty_fr:
        print("   VIDE_FR %-50s us=%s" % (name, with_us))

    print("\n-- le champ CONCATENE de la bibliotheque --")
    print("concat_en_filtre   total=%s (vs base_fr=%s)"
          % (p.total(and_(eq("region", "fr"), gt(CONCATENATED, -1e15))), base_fr))
    for name in SPLIT_INTO:
        print("vrai_champ %-34s total=%s"
              % (name, p.total(and_(eq("region", "fr"), gt(name, -1e15)))))


# --- categories ------------------------------------------------------------


def mode_categories(p: Probe) -> None:
    """Les valeurs que la bibliothèque DÉCLARE, confrontées à Yahoo."""
    for field in CATEGORICAL:
        values = declared_values(field)
        dead = []
        for value in values:
            out = p.post(eq(field, value))
            if out["kind"] != "ok" or not out.get("total"):
                dead.append(value)
        print("%-11s declarees=%-4d a_zero=%-4d" % (field, len(values), len(dead)))
        print("   mortes: %s" % json.dumps(dead, ensure_ascii=False))


# --- places ----------------------------------------------------------------

PLACES: tuple[tuple[str, str], ...] = (
    ("PAR", "Euronext Paris"), ("AMS", "Euronext Amsterdam"),
    ("BRU", "Euronext Bruxelles"), ("LIS", "Euronext Lisbonne"),
    ("GER", "Xetra"), ("MIL", "Borsa Italiana"), ("MCE", "BME Madrid"),
    ("LSE", "London Stock Exchange"), ("EBS", "SIX Swiss"),
    ("VIE", "Wiener Boerse"), ("STO", "Nasdaq Stockholm"),
    ("CPH", "Nasdaq Copenhague"), ("HEL", "Nasdaq Helsinki"),
    ("OSL", "Oslo Boers"), ("ATH", "Athex"), ("WSE", "GPW Varsovie"),
    ("IST", "Borsa Istanbul"), ("SAO", "B3 Sao Paulo"), ("MEX", "BMV Mexico"),
    ("BUE", "BYMA Buenos Aires"), ("SGO", "Santiago"), ("TOR", "TSX Toronto"),
    ("JPX", "Tokyo"), ("HKG", "HKEX"), ("KSC", "KRX Kospi"),
    ("KOE", "KRX Kosdaq"), ("TAI", "TWSE Taipei"), ("NSI", "NSE Inde"),
    ("BSE", "BSE Inde"), ("SES", "SGX Singapour"), ("KLS", "Bursa Malaisie"),
    ("SET", "SET Thailande"), ("JKT", "IDX Jakarta"), ("ASX", "ASX Australie"),
    ("NZE", "NZX"), ("SAU", "Tadawul"), ("DOH", "QSE Doha"),
    ("KUW", "Boursa Koweit"), ("JNB", "JSE Johannesburg"),
    ("TLV", "TASE Tel-Aviv"), ("SHH", "Shanghai"), ("SHZ", "Shenzhen"),
    ("NYQ", "NYSE"), ("NMS", "Nasdaq GS"),
)
US_PLACES = ("NYQ", "NMS")


def mode_places(p: Probe) -> None:
    """Le panel de places, NOMMÉ et DIMENSIONNÉ. C'est le gain de la case."""
    rows = []
    for code, name in PLACES:
        total = p.total(eq("exchange", code))
        revenue = p.total(and_(eq("exchange", code),
                              gt("totalrevenues.lasttwelvemonths", -1e15)))
        leverage = p.total(and_(eq("exchange", code),
                               gt("netdebtebitda.lasttwelvemonths", -1e15)))
        sample = p.post(and_(eq("exchange", code), gt("intradaymarketcap", -1e15)),
                        size=50, sort_field="intradaymarketcap")
        quotes = sample.get("quotes") or []
        currencies = collections.Counter(q.get("currency") for q in quotes)
        rows.append({"code": code, "name": name, "total": total,
                     "with_revenue": revenue, "with_net_debt_to_ebitda": leverage,
                     "currencies": currencies.most_common(3)})
        print("%-5s %-24s total=%-7s avec_CA=%-7s avec_dette_nette_EBITDA=%-7s devises=%s"
              % (code, name, total, revenue, leverage, currencies.most_common(2)))
    non_us = [r for r in rows if r["code"] not in US_PLACES]
    print("\nplaces=%d dont_hors_us=%d" % (len(rows), len(non_us)))
    for key in ("total", "with_revenue", "with_net_debt_to_ebitda"):
        print("hors_us_%s=%d" % (key, sum(r[key] or 0 for r in non_us)))


# --- pannes ----------------------------------------------------------------


def mode_pannes(p: Probe) -> None:
    """Chaque zéro doit porter sa raison. Ce mode les fabrique tous."""
    cases: tuple[tuple[str, dict[str, Any] | None, dict[str, Any]], ...] = (
        ("temoin_region_fr", eq("region", "fr"), {}),
        ("critere_inconnu", and_(eq("region", "fr"), gt("zzz_pas_un_champ", -1e15)), {}),
        ("champ_concatene", and_(eq("region", "fr"), gt(CONCATENATED, -1e15)), {}),
        ("region_inconnue", eq("region", "zz"), {}),
        ("place_inconnue", eq("exchange", "ZZZ"), {}),
        ("industrie_sans_ponctuation", eq("industry", "Oil Gas Integrated"), {}),
        ("operandes_vides", {"operator": "AND", "operands": []}, {}),
        # Les DEUX façons de ne rien demander, et elles ne font pas la même
        # chose : la clé absente est refusée, la clé VIDE rend tout Yahoo.
        ("aucune_requete", None, {}),
        ("requete_vide", {}, {}),
        ("tri_inconnu", eq("region", "fr"), {"sort_field": "zzz_pas_un_champ"}),
        ("bornes_impossibles",
         and_(eq("region", "fr"), gt("returnonequity.lasttwelvemonths", 1e9)), {}),
    )
    for label, query, kw in cases:
        out = p.post(query, **kw)
        print("%-28s kind=%-9s status=%-5s total=%-8s detail=%s"
              % (label, out["kind"], out.get("status"), out.get("total"),
                 out.get("detail")))


# --- bornes ----------------------------------------------------------------


def mode_bornes(p: Probe) -> None:
    """Taille de page, pagination, et le faux vert de la page nulle."""
    for size in (0, 1, 100, 249, 250, 251, 300, 1000):
        out = p.post(eq("region", "fr"), size=size)
        print("size=%-5s kind=%-6s status=%-5s total=%-8s lignes=%-4s detail=%s"
              % (size, out["kind"], out.get("status"), out.get("total"),
                 len(out.get("quotes") or []), out.get("detail")))
    total = p.total(eq("region", "fr"))
    for offset in (0, 7000, 7400, 7549, 9999, 100000):
        out = p.post(eq("region", "fr"), size=250, offset=offset)
        print("offset=%-7s total=%-8s lignes=%-4s (total_du_perimetre=%s)"
              % (offset, out.get("total"), len(out.get("quotes") or []), total))
    print("\n-- debit : rafale sans pause --")
    start = time.time()
    seen: collections.Counter = collections.Counter()
    for _ in range(400):
        out = p.post(eq("exchange", "PAR"))
        seen[(out["kind"], out.get("status"))] += 1
    print("400 requetes en %.1f s -> %s" % (time.time() - start, dict(seen)))

    print("\n-- une liste de champs demandee dans le corps est-elle honoree ? --")
    body_fields = ["symbol", "netdebtebitda.lasttwelvemonths", "intradaymarketcap"]
    d = p._d  # noqa: SLF001
    body = {
        "offset": 0, "size": 1, "sortField": "ticker", "sortType": "DESC",
        "userId": "", "userIdType": "guid", "quoteType": "EQUITY",
        "query": and_(eq("region", "fr"), gt("netdebtebitda.lasttwelvemonths", -1e15)),
        "fields": body_fields,
    }
    resp = d.post(SCREENER_URL, body=body, params=PARAMS)
    quote = (((resp.json().get("finance") or {}).get("result") or [{}])[0]
             .get("quotes") or [{}])[0]
    present = [f for f in body_fields if f in quote]
    print("champs_demandes=%d presents_dans_la_reponse=%d -> %s"
          % (len(body_fields), len(present), present))
    print("cles_rendues=%d" % len(quote))


# --- unites ----------------------------------------------------------------

UNIT_FIELDS: tuple[tuple[str, str | None], ...] = (
    ("returnonequity.lasttwelvemonths", "returnOnEquity"),
    ("returnonassets.lasttwelvemonths", "returnOnAssets"),
    ("returnontotalcapital.lasttwelvemonths", None),
    ("grossprofitmargin.lasttwelvemonths", "grossMargins"),
    ("netincomemargin.lasttwelvemonths", "profitMargins"),
    ("ebitdamargin.lasttwelvemonths", "ebitdaMargins"),
    ("ltdebtequity.lasttwelvemonths", None),
    ("totaldebtequity.lasttwelvemonths", "debtToEquity"),
    ("netdebtebitda.lasttwelvemonths", None),
    ("totaldebtebitda.lasttwelvemonths", None),
    ("lastclosetevebitda.lasttwelvemonths", "enterpriseToEbitda"),
    ("lastclosetevtotalrevenue.lasttwelvemonths", "enterpriseToRevenue"),
    ("ebitinterestexpense.lasttwelvemonths", None),
    ("ebitdainterestexpense.lasttwelvemonths", None),
    ("quickratio.lasttwelvemonths", "quickRatio"),
    ("currentratio.lasttwelvemonths", "currentRatio"),
    ("peratio.lasttwelvemonths", "trailingPE"),
    ("pricebookratio.quarterly", "priceToBook"),
    ("forward_dividend_yield", "dividendYield"),
    ("totalrevenues1yrgrowth.lasttwelvemonths", "revenueGrowth"),
    ("dilutedeps1yrgrowth.lasttwelvemonths", None),
)


def _isolate(p: Probe, place: str) -> tuple[dict[str, Any] | None, str | None]:
    """Isole la plus forte capitalisation d'une place : un seul émetteur."""
    low, high = 0.0, 1e15
    for _ in range(80):
        mid = (low + high) / 2
        count = p.total(and_(eq("exchange", place), gt("intradaymarketcap", mid)))
        if isinstance(count, int) and count >= 1:
            low = mid
        else:
            high = mid
        scope = and_(eq("exchange", place), gt("intradaymarketcap", low))
        out = p.post(scope, size=2)
        if out.get("total") == 1 and out.get("quotes"):
            return scope, out["quotes"][0].get("symbol")
    return None, None


def _value_of(p: Probe, scope: dict[str, Any], field: str) -> float | None:
    """Reconstitue la VALEUR du critère par dichotomie sur un singleton.

    C'est le seul moyen de la lire : l'endpoint ne rend AUCUNE valeur de
    critère (cf. mode `bornes`). Sans ça, l'unité d'un critère resterait une
    supposition.
    """
    if not p.total(and_(scope, gt(field, -1e15))):
        return None
    low, high = -1e9, 1e9
    for _ in range(90):
        if high - low < max(1e-6, abs(high) * 1e-9):
            break
        mid = (low + high) / 2
        if p.total(and_(scope, gt(field, mid))):
            low = mid
        else:
            high = mid
    return low


def mode_unites(p: Probe) -> None:
    """L'unité de chaque critère, confrontée à `.info` sur le MÊME titre."""
    import yfinance as yf

    print("-- unite de la capitalisation servie : capi / (prix x actions) --")
    for place in ("LSE", "JNB", "TLV", "GER", "JPX", "SAO", "PAR"):
        out = p.post(and_(eq("exchange", place), gt("intradaymarketcap", -1e15)),
                     size=40, sort_field="intradaymarketcap")
        for quote in (out.get("quotes") or [])[:5]:
            price = quote.get("regularMarketPrice")
            shares = quote.get("sharesOutstanding")
            cap = quote.get("marketCap")
            if not (price and shares and cap):
                continue
            print("   %-5s %-12s devise_cours=%-5s devise_comptes=%-5s rapport=%.4f"
                  % (place, quote.get("symbol"), quote.get("currency"),
                     quote.get("financialCurrency"), cap / (price * shares)))

    for place in ("SAU", "JPX"):
        scope, symbol = _isolate(p, place)
        if not symbol:
            print("%s : aucun emetteur isole" % place)
            continue
        print("\n-- %s : emetteur isole = %s --" % (place, symbol))
        try:
            info = yf.Ticker(symbol).info
        except Exception:  # noqa: BLE001
            info = {}
        for field, info_key in UNIT_FIELDS:
            value = _value_of(p, scope, field)
            other = info.get(info_key) if info_key else None
            ratio = (value / other) if (value and isinstance(other, (int, float))
                                        and other) else None
            print("   %-46s ecran=%-22s .info[%s]=%-14s rapport=%s"
                  % (field, value, info_key, other,
                     ("%.4f" % ratio) if ratio else "n/a"))


# --- base ------------------------------------------------------------------

PANEL_COUNTRIES: tuple[tuple[str, str], ...] = (
    ("fr", "France"), ("de", "Germany"), ("gb", "United Kingdom"),
    ("jp", "Japan"), ("br", "Brazil"), ("in", "India"), ("kr", "South Korea"),
    ("tw", "Taiwan"), ("hk", "Hong Kong"), ("au", "Australia"),
    ("ca", "Canada"), ("ch", "Switzerland"), ("nl", "Netherlands"),
    ("it", "Italy"), ("es", "Spain"), ("se", "Sweden"), ("sa", "Saudi Arabia"),
    ("tr", "Turkey"), ("my", "Malaysia"), ("th", "Thailand"),
    ("id", "Indonesia"), ("mx", "Mexico"), ("za", "South Africa"),
    ("sg", "Singapore"), ("pl", "Poland"), ("no", "Norway"),
    ("dk", "Denmark"), ("fi", "Finland"), ("us", "United States"),
)


def mode_base(p: Probe) -> None:
    """Ce que NOTRE base sert aujourd'hui sur le même panel, en production."""
    base_url = os.environ.get("FINTERMINAL_BASE_URL")
    api_key = os.environ.get("FINTERMINAL_API_KEY")
    if not base_url or not api_key:
        print("FINTERMINAL_BASE_URL et FINTERMINAL_API_KEY sont requises pour "
              "ce mode : il interroge NOTRE screener en production. Aucun "
              "compte n'est inventé en leur absence.")
        return
    endpoint = base_url.rstrip("/") + "/api/v1/screener"

    def ours(query: str) -> Any:
        request = urllib.request.Request(
            endpoint + "?" + query, headers={"X-FinTerminal-Key": api_key}
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as resp:
                return json.loads(resp.read()).get("total")
        except urllib.error.HTTPError as e:
            return "HTTP %s" % e.code

    rows = []
    for region, country in PANEL_COUNTRIES:
        quoted = urllib.parse.quote(country)
        universe = ours("country=%s&mic=all&limit=1" % quoted)
        # Une borne financière ACTIVE, volontairement si large qu'elle
        # n'écarte aucune valeur : ce qui reste est le nombre de lignes dont
        # on peut POSER la question, et rien d'autre.
        reachable = ours("country=%s&mic=all&limit=1&min_roe=-1000000" % quoted)
        yahoo = p.total(eq("region", region))
        yahoo_rev = p.total(and_(eq("region", region),
                                 gt("totalrevenues.lasttwelvemonths", -1e15)))
        rows.append((region, country, universe, reachable, yahoo, yahoo_rev))
        print("%-4s %-16s base_univers=%-7s base_borne_financiere=%-7s "
              "yahoo_total=%-7s yahoo_avec_CA=%-7s" % rows[-1])
    non_us = [r for r in rows if r[0] != "us"]
    print("\nHORS US (%d pays)" % len(non_us))
    print("base_univers=%d" % sum(r[2] or 0 for r in non_us if isinstance(r[2], int)))
    print("base_borne_financiere=%d"
          % sum(r[3] or 0 for r in non_us if isinstance(r[3], int)))
    print("yahoo_avec_CA=%d" % sum(r[5] or 0 for r in non_us if isinstance(r[5], int)))


# --- fixtures ---------------------------------------------------------------

FIXTURE_DIR = ("tests", "fixtures", "global_screener")

# Chaque entrée est une réponse de Yahoo FIGÉE TELLE QUELLE, pour que la suite
# de tests travaille hors réseau sans jamais inventer un payload. Même
# doctrine que `tests/fixtures/discovery/` : les ré-extraire fait bouger les
# nombres attendus, et c'est voulu.
FIXTURE_CASES: tuple[tuple[str, dict[str, Any] | None, dict[str, Any]], ...] = (
    ("par_scope", eq("exchange", "PAR"), {"size": 0}),
    ("par_with_net_debt_to_ebitda",
     and_(eq("exchange", "PAR"), gt("netdebtebitda.lasttwelvemonths", -1e15)),
     {"size": 0}),
    ("par_leverage_page",
     and_(eq("exchange", "PAR"),
          {"operator": "LT", "operands": ["netdebtebitda.lasttwelvemonths", 3.0]},
          {"operator": "GT", "operands": ["returnonequity.lasttwelvemonths", 10.0]}),
     {"size": 5, "sort_field": "intradaymarketcap"}),
    ("par_with_roe",
     and_(eq("exchange", "PAR"), gt("returnonequity.lasttwelvemonths", -1e15)),
     {"size": 0}),
    ("lse_subunit_page",
     and_(eq("exchange", "LSE"), gt("intradaymarketcap", -1e15)),
     {"size": 10, "sort_field": "intradaymarketcap"}),
    ("jnb_subunit_page",
     and_(eq("exchange", "JNB"), gt("intradaymarketcap", -1e15)),
     {"size": 5, "sort_field": "intradaymarketcap"}),
    ("jpx_bank_page",
     and_(eq("exchange", "JPX"), gt("intradaymarketcap", -1e15)),
     {"size": 5, "sort_field": "intradaymarketcap"}),
    ("jpx_scope", eq("exchange", "JPX"), {"size": 0}),
    ("jpx_leverage_page",
     and_(eq("exchange", "JPX"),
          {"operator": "LT", "operands": ["netdebtebitda.lasttwelvemonths", 3.0]}),
     {"size": 5, "sort_field": "intradaymarketcap"}),
    ("jpx_leverage_coverage",
     and_(eq("exchange", "JPX"), gt("netdebtebitda.lasttwelvemonths", -1e15)),
     {"size": 0}),
    ("zero_region_inconnue", eq("region", "zz"), {"size": 5}),
    ("zero_industrie_sans_ponctuation", eq("industry", "Oil Gas Integrated"),
     {"size": 5}),
    ("zero_bornes_trop_etroites",
     and_(eq("exchange", "PAR"),
          {"operator": "GT", "operands": ["returnonequity.lasttwelvemonths", 1e9]}),
     {"size": 5}),
    ("page_au_dela_du_total", eq("exchange", "DOH"), {"size": 5, "offset": 9999}),
    ("critere_inconnu_elargit",
     and_(eq("exchange", "PAR"), gt("zzz_pas_un_champ", -1e15)), {"size": 0}),
    ("champ_concatene_elargit",
     and_(eq("exchange", "PAR"), gt(CONCATENATED, -1e15)), {"size": 0}),
)


def mode_fixtures(p: Probe) -> None:
    """Fige les réponses RÉELLES dont la suite de tests a besoin."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent
    out_dir = root.joinpath(*FIXTURE_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, query, kw in FIXTURE_CASES:
        out = p.post(query, **kw)
        path = out_dir / ("%s.json" % name)
        path.write_text(
            json.dumps({"query": query, "params": kw, "response": out},
                       indent=1, ensure_ascii=False),
            encoding="utf-8",
        )
        print("%-34s kind=%-7s total=%-8s lignes=%-4s -> %s"
              % (name, out["kind"], out.get("total"),
                 len(out.get("quotes") or []), path.relative_to(root)))


MODES = {
    "criteres": mode_criteres,
    "fixtures": mode_fixtures,
    "categories": mode_categories,
    "places": mode_places,
    "pannes": mode_pannes,
    "bornes": mode_bornes,
    "unites": mode_unites,
    "base": mode_base,
}


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in (*MODES, "tout"):
        print(__doc__)
        print("modes : %s, tout" % ", ".join(MODES))
        return 2
    probe = Probe()
    chosen = list(MODES) if argv[1] == "tout" else [argv[1]]
    for mode in chosen:
        print("\n" + "=" * 74)
        print("MODE %s" % mode)
        print("=" * 74)
        MODES[mode](probe)
    print("\nrequetes_yahoo=%d" % probe.calls)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
