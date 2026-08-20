"""Normalisation des réponses des sources de fallback vers le format FMP.

Objectif : les endpoints migrés (news, quote, earnings-calendar) renvoient
EXACTEMENT la même structure JSON quelle que soit la source qui a répondu,
pour que le front ne voie aucune différence.

Une seule dérogation, additive et documentée : le quote porte trois clés de
datation en plus du contrat FMP (`priced_at`, `market_state`, `price_source`,
cf. `_QUOTE_DATING_KEYS`). Elles n'enlèvent ni ne renomment rien — le front lit
les mêmes champs qu'avant. La règle qu'elles servent prime ici sur
l'uniformité : un prix servi doit pouvoir être daté, sinon rien ne distingue
une cotation de l'instant d'une clôture d'il y a une semaine.

**Les TROIS sources de quote datent désormais leur prix.** yfinance le faisait
depuis les PR #32/#33 ; FMP et TwelveData servaient un prix nu alors que les
deux portent l'information. Mesuré avant correctif sur `/ticker/AAPL/quote`
(source `fmp`) : ni `priced_at`, ni `market_state`, ni `price_source`, pendant
que le même endpoint sur EOG (source `yfinance`) les servait tous les trois.

Chaque source date à partir du champ QU'ELLE fournit, jamais d'une horloge :

| source | `priced_at` | `market_state` | `price_source` |
|---|---|---|---|
| yfinance | `regularMarketTime` | `marketState` (4 valeurs) | nom du champ de prix |
| FMP | `timestamp` | **`null`** — champ inexistant | `"fmp"` |
| TwelveData | **`last_quote_at`** | `is_market_open` si vrai, sinon `null` | `"twelvedata"` |
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _iso_from_unix(ts: Any) -> str | None:
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()
    except (ValueError, OSError, TypeError):
        return None


def _epoch_to_iso(ts: Any) -> str | None:
    """Comme `_iso_from_unix`, mais un epoch <= 0 est une ABSENCE, pas une date.

    Pourquoi une seconde fonction : `_iso_from_unix(0)` rend
    `1970-01-01T00:00:00+00:00`. Pour une date de publication de news c'est
    une vieillerie visible ; pour un `priced_at` c'est un chiffre faux servi
    dans le champ dont tout le propos est d'être vrai — et le lecteur retient
    la date, pas l'invraisemblance.

    `null ≠ 0` appliqué au temps : un horodatage absent, nul ou négatif ne
    date rien. On ne le remplace ni par l'epoch, ni par `now()`.

    `_iso_from_unix` est laissé tel quel : le durcir changerait le
    comportement de `finnhub_news_to_fmp`, hors du périmètre de ce correctif.
    """
    if ts is None or isinstance(ts, bool):
        return None
    try:
        seconds = int(ts)
    except (ValueError, TypeError):
        return None
    if seconds <= 0:
        return None
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat()
    except (ValueError, OSError, OverflowError):
        return None


def finnhub_news_to_fmp(items: list[dict] | None, symbol: str) -> list[dict]:
    """Mappe une liste de news Finnhub vers le format FMP.

    FMP : {symbol, publishedDate, title, image, site, text, url}
    """
    if not items:
        return []
    out: list[dict] = []
    for it in items:
        out.append(
            {
                "symbol": symbol,
                "publishedDate": _iso_from_unix(it.get("datetime")),
                "title": it.get("headline"),
                "image": it.get("image"),
                "site": it.get("source"),
                "text": it.get("summary"),
                "url": it.get("url"),
            }
        )
    return out


# Champs de datation ajoutés au quote, mêmes noms que dans
# `/portfolio/summary`. Ils ne viennent PAS de FMP : ce sont trois clés en plus
# du contrat FMP, additives, jamais en remplacement. Le front lit `price` comme
# avant ; qui veut savoir de quand date ce prix a désormais de quoi répondre.
#
# Raison d'être : la chaîne quote tombe réellement sur yfinance en prod (mesuré
# le 20/08 — EOG et RIO servis par le fallback pendant qu'AAPL passait par FMP)
# et ce fallback servait un prix sans aucune indication d'âge. Un prix nu est
# exactement ce qui a permis au bug de fraîcheur de la PR #32 de vivre une
# semaine sans être vu.
#
# Les trois sources les portent maintenant. Le nom a perdu son préfixe `_YF_` :
# ce n'est plus une particularité du fallback yfinance mais le contrat de la
# famille quote.
_QUOTE_DATING_KEYS = ("priced_at", "market_state", "price_source")


def yfinance_quote_to_fmp(info: dict | None, symbol: str) -> list[dict]:
    """Mappe un .info yfinance vers le format FMP quote (liste à 1 objet).

    Format FMP préservé à l'identique, plus les trois clés de datation
    (`priced_at`, `market_state`, `price_source`) — cf. `_QUOTE_DATING_KEYS`.
    """
    if not info:
        return []
    # `regularMarketPrice` d'abord : c'est lui que date `regularMarketTime`.
    # Même arbitrage que `portfolio_service._get_quote` — servir un prix qu'on
    # ne sait pas dater est précisément ce qu'on corrige.
    price = info.get("regularMarketPrice")
    price_source = "regularMarketPrice"
    if not price:
        price = info.get("currentPrice")
        price_source = "currentPrice" if price else None
    return [
        {
            "symbol": symbol,
            "name": info.get("shortName") or info.get("longName"),
            "price": price,
            "priced_at": _iso_from_unix(info.get("regularMarketTime")) if price else None,
            "market_state": info.get("marketState"),
            "price_source": price_source,
            "changePercentage": info.get("regularMarketChangePercent"),
            "change": info.get("regularMarketChange"),
            "dayLow": info.get("dayLow"),
            "dayHigh": info.get("dayHigh"),
            "yearHigh": info.get("fiftyTwoWeekHigh"),
            "yearLow": info.get("fiftyTwoWeekLow"),
            "marketCap": info.get("marketCap"),
            "volume": info.get("volume") or info.get("regularMarketVolume"),
            "avgVolume": info.get("averageVolume"),
            "open": info.get("open") or info.get("regularMarketOpen"),
            "previousClose": info.get("previousClose")
            or info.get("regularMarketPreviousClose"),
        }
    ]


def fmp_quote_enrich(payload: Any) -> Any:
    """Ajoute les trois clés de datation à un quote FMP. Additif, jamais destructif.

    FMP `/stable/quote` rend une liste d'un objet. Le contrat FMP est déjà le
    format cible du dépôt : il n'y a rien à *traduire* ici, seulement à
    **exposer** une information que FMP fournit et que nous jetions.

    Mesuré sur `/ticker/AAPL/quote` en prod : les 17 clés servies contenaient
    `timestamp: 1787169601`, soit `2026-08-19T20:00:01Z` — la clôture US du
    19/08, à deux secondes du `priced_at` que le chemin yfinance servait pour
    EOG le même jour (`20:00:03Z`). La donnée était là, elle n'était pas mappée.

    **`market_state` reste `null`, et c'est délibéré.** FMP ne publie aucun
    champ d'état de marché — vérifié sur les 17 clés du payload réel. La règle
    appliquée est la même que pour yfinance : *lire le champ que la source
    fournit*. Yfinance en fournit un, FMP non. Déduire « REGULAR » d'une heure
    d'horloge fabriquerait une information que la source ne donne pas, sur un
    ticker dont on ne connaît même pas la place de cotation ici.

    `price_source` vaut `"fmp"`. Asymétrie assumée à signaler : côté yfinance
    ce champ nomme le *champ de prix* retenu (`regularMarketPrice` contre
    `currentPrice`), parce qu'il y avait un choix à tracer. FMP n'a qu'un
    champ `price`, donc rien à discriminer.

    Toute forme inattendue est rendue telle quelle : ce chemin ne doit jamais
    transformer une réponse valide en `None`, ce que `try_sources_chain` lirait
    comme un échec de source.
    """
    if isinstance(payload, dict):
        return _fmp_quote_row(payload)
    if not isinstance(payload, list):
        return payload
    return [_fmp_quote_row(row) if isinstance(row, dict) else row for row in payload]


def _fmp_quote_row(row: dict) -> dict:
    price = row.get("price")
    return {
        **row,
        # Pas de prix -> pas d'horodatage, même si `timestamp` existe. Dater un
        # prix absent n'a pas de sens ; même arbitrage que `yfinance_quote_to_fmp`.
        "priced_at": _epoch_to_iso(row.get("timestamp")) if price is not None else None,
        "market_state": None,
        "price_source": "fmp" if price is not None else None,
    }


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def twelvedata_quote_to_fmp(quote: dict | None, symbol: str) -> list[dict]:
    """Mappe une quote TwelveData vers le format FMP quote (liste à 1 objet).

    Plus les trois clés de datation — cf. `_QUOTE_DATING_KEYS`.

    **`last_quote_at`, et surtout PAS `timestamp`.** Le champ a été identifié
    par mesure, pas par lecture de la documentation, et la supposition
    naturelle était fausse. Payload réel AAPL, séance ouverte :

        datetime      "2026-08-20"   -> une DATE, sans heure
        timestamp     1787232600     -> 09:30:00 ET, l'OUVERTURE de séance
        last_quote_at 1787235900     -> 10:25:00 ET, 35 s avant l'appel
        open  317.455   close  316.63

    La preuve est interne au payload : `open` et `close` valent deux prix
    différents. `timestamp` date le premier, `close` est le second. Mapper
    `timestamp` sur `priced_at` daterait donc chaque prix intraday à l'heure
    d'ouverture — un horodatage figé toute la séance, c'est-à-dire exactement
    la classe de défaut que la PR #32 a corrigée.

    `market_state` : TwelveData rend un booléen `is_market_open`, là où le
    vocabulaire de la famille en compte quatre (`PRE`/`REGULAR`/`POST`/
    `CLOSED`). Vrai se traduit sans perte en `REGULAR`. **Faux ne se traduit
    pas** : il recouvre indistinctement PRE, POST et CLOSED, et choisir l'un
    des trois inventerait une distinction que la source ne fait pas. Donc
    `null`, comme partout ailleurs quand l'information n'existe pas.
    """
    if not quote:
        return []
    week52 = quote.get("fifty_two_week") or {}
    price = _to_float(quote.get("close"))
    is_open = quote.get("is_market_open")
    return [
        {
            "symbol": symbol,
            "name": quote.get("name"),
            "price": price,
            "priced_at": _epoch_to_iso(quote.get("last_quote_at")) if price is not None else None,
            "market_state": "REGULAR" if is_open is True else None,
            "price_source": "twelvedata" if price is not None else None,
            "changePercentage": _to_float(quote.get("percent_change")),
            "change": _to_float(quote.get("change")),
            "dayLow": _to_float(quote.get("low")),
            "dayHigh": _to_float(quote.get("high")),
            "yearHigh": _to_float(week52.get("high")),
            "yearLow": _to_float(week52.get("low")),
            "marketCap": None,
            "volume": _to_float(quote.get("volume")),
            "avgVolume": _to_float(quote.get("average_volume")),
            "open": _to_float(quote.get("open")),
            "previousClose": _to_float(quote.get("previous_close")),
        }
    ]


def twelvedata_market_entry(quote: dict | None) -> dict | None:
    """Normalise une quote TwelveData pour /markets/* (indices/forex/commodities).

    Format de sortie : {symbol, name, price, change, percent_change, currency}.
    """
    if not quote:
        return None
    return {
        "symbol": quote.get("symbol"),
        "name": quote.get("name") or quote.get("symbol"),
        "price": _to_float(quote.get("close")),
        "change": _to_float(quote.get("change")),
        "percent_change": _to_float(quote.get("percent_change")),
        "currency": quote.get("currency"),
    }


def finnhub_earnings_to_fmp(payload: dict | None) -> list[dict]:
    """Mappe le calendrier earnings Finnhub vers le format FMP earnings-surprises."""
    if not payload:
        return []
    items = payload.get("earningsCalendar") or []
    out: list[dict] = []
    for it in items:
        out.append(
            {
                "date": it.get("date"),
                "symbol": it.get("symbol"),
                "actualEarningResult": it.get("epsActual"),
                "estimatedEarning": it.get("epsEstimate"),
                "revenueActual": it.get("revenueActual"),
                "revenueEstimate": it.get("revenueEstimate"),
                "quarter": it.get("quarter"),
                "year": it.get("year"),
            }
        )
    return out


# Clé additive du price target normalisé, hors contrat FMP — même principe que
# `_QUOTE_DATING_KEYS` : elle s'ajoute, elle ne remplace rien.
_PRICE_TARGET_EXTRA_KEYS = ("numberOfAnalystOpinions",)


def yfinance_price_target_to_fmp(info: dict | None, symbol: str) -> list[dict]:
    """Mappe un price target yfinance vers le format FMP (liste à 1 objet).

    Contrairement aux estimations d'analystes, le price target EST la même
    donnée des deux côtés — un consensus de cibles de cours. Seule la forme
    diffère, donc un normalizer est légitime ici : il traduit, il n'invente pas.

    Mesuré en prod avant correctif, sur le MÊME endpoint :

        /ticker/AAPL/price-target  source=fmp       type=list
          [{"symbol": "AAPL", "targetHigh": 400, "targetLow": 245,
            "targetConsensus": 340.72, "targetMedian": 360}]

        /ticker/EOG/price-target   source=yfinance  type=dict
          {"targetMeanPrice": 158.51852, "targetHighPrice": 193.0,
           "targetLowPrice": 127.0, "numberOfAnalystOpinions": 27}

    Type différent (liste contre dict) ET noms de champs différents : le front
    devait renifler la source pour savoir quoi lire.

    **`targetMedian` reste `null`.** yfinance ne publie pas de médiane. Y
    recopier `targetMeanPrice` remplirait le champ avec une valeur juste sous
    un nom faux — moyenne et médiane divergent d'autant plus que les cibles
    sont dispersées, et c'est précisément quand elles divergent que la médiane
    aurait de l'intérêt. Sur AAPL, FMP publie les deux : 340,72 contre 360,
    soit 5,7 % d'écart. `null ≠ une valeur voisine`.

    `numberOfAnalystOpinions` est conservé en clé **additive** : FMP ne le
    fournit pas, mais le nombre d'analystes derrière un consensus est ce qui
    dit s'il vaut quelque chose. Le perdre pour l'uniformité serait jeter de
    la donnée au nom d'un contrat.

    Aucune cible exploitable -> `[]`. Un objet dont les trois cibles sont
    `null` n'est pas un consensus, c'est une réponse vide déguisée : mieux
    vaut une liste vide, que le front sait lire, qu'une ligne de `null` qu'il
    doit inspecter champ par champ.

    À savoir : `try_sources` ne bascule sur la source suivante que sur
    EXCEPTION, jamais sur un résultat vide (contrairement à
    `try_sources_chain`, qui traite `None` comme un échec). Ce `[]` est donc
    servi tel quel, avec `source: "yfinance"` et un 200 — et c'est le
    comportement voulu : une absence de couverture analyste est un fait, pas
    une panne. FMP, lui, lève `DataIncompleteError` sur liste vide, donc son
    absence de couverture laisse bien la main à yfinance.
    """
    if not info:
        return []
    consensus = _to_float(info.get("targetMeanPrice"))
    high = _to_float(info.get("targetHighPrice"))
    low = _to_float(info.get("targetLowPrice"))
    if consensus is None and high is None and low is None:
        return []
    return [
        {
            "symbol": symbol,
            "targetHigh": high,
            "targetLow": low,
            "targetConsensus": consensus,
            # yfinance ne fournit pas de médiane. Ne pas y mettre la moyenne.
            "targetMedian": None,
            "numberOfAnalystOpinions": info.get("numberOfAnalystOpinions"),
        }
    ]


# Contrat de la famille `recommendations` : un comptage d'avis d'analystes par
# période. Six champs, pas un de plus — `index` que `_df_to_records` ajoute côté
# yfinance n'en fait PAS partie (il duplique la position dans la liste).
_RECOMMENDATIONS_KEYS = ("period", "strongBuy", "buy", "hold", "sell", "strongSell")

# Clé additive, servie par FMP seul : le libellé de consensus qu'il publie
# ("Buy", "Hold"…). Relayé tel quel, jamais calculé par nous — même principe
# que `board_recommendation` dans la gouvernance.
_RECOMMENDATIONS_EXTRA_KEYS = ("consensus",)


def _rec_int(value: Any) -> int | None:
    """Un comptage est un entier. Absent ou illisible -> `null`, jamais 0.

    `null ≠ 0` : zéro analyste à « vendre » est une mesure (EOG en a
    exactement zéro sur les quatre périodes), une absence de donnée n'en est
    pas une. Les confondre ferait passer un trou pour un consensus.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def yfinance_recommendations_to_contract(records: Any) -> list[dict]:
    """Ramène la sortie de `get_recommendations` au contrat de la famille.

    Mesuré : `YFinanceService.get_recommendations` rend bien les six champs,
    mais `_df_to_records` y ajoute une clé `index` (0, 1, 2, 3) issue du
    RangeIndex du DataFrame. Elle ne porte aucune information — elle répète la
    position dans la liste — et n'a rien à faire dans une réponse d'API.

    Les quatre périodes natives (`0m`, `-1m`, `-2m`, `-3m`) sont conservées :
    c'est de la donnée, pas du remplissage. Voir la révision d'un consensus sur
    trois mois est précisément ce qui distingue cette famille d'un instantané.

    Une ligne sans `period` est écartée : sans elle, un comptage ne se rattache
    à rien.
    """
    if not records or not isinstance(records, list):
        return []
    out: list[dict] = []
    for row in records:
        if not isinstance(row, dict):
            continue
        period = row.get("period")
        if not period:
            continue
        out.append(
            {
                "period": str(period),
                "strongBuy": _rec_int(row.get("strongBuy")),
                "buy": _rec_int(row.get("buy")),
                "hold": _rec_int(row.get("hold")),
                "sell": _rec_int(row.get("sell")),
                "strongSell": _rec_int(row.get("strongSell")),
            }
        )
    return out


def fmp_grades_to_recommendations(payload: Any) -> list[dict]:
    """Mappe FMP `/stable/grades-consensus` vers le contrat `recommendations`.

    FMP rend une ligne unique, SANS aucune date ni période :

        {"symbol": "AAPL", "strongBuy": 1, "buy": 69, "hold": 32,
         "sell": 9, "strongSell": 0, "consensus": "Buy"}

    Elle est étiquetée `period: "0m"` — c'est bien le consensus courant, la
    seule chose que cet endpoint publie. **Mais la profondeur, elle, ne se
    fabrique pas** : une réponse FMP compte 1 période contre 4 pour yfinance.
    Un lecteur ne doit pas lire cette ligne unique comme « aucune révision en
    trois mois » ; `source` dit laquelle des deux il tient, et c'est à ça qu'il
    sert. Inventer `-1m`, `-2m` et `-3m` en recopiant `0m` serait fabriquer une
    stabilité que FMP n'a jamais mesurée.

    `consensus` est conservé en clé additive : c'est le libellé publié par FMP,
    relayé et non calculé. yfinance ne le fournit pas.

    Couverture mesurée : AAPL rend une ligne, EOG et RIO rendent `[]` — d'où
    yfinance en source primaire de cette famille, seule à couvrir les trois.
    """
    if not payload:
        return []
    rows = payload if isinstance(payload, list) else [payload]
    out: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        counts = {key: _rec_int(row.get(key)) for key in _RECOMMENDATIONS_KEYS[1:]}
        if all(value is None for value in counts.values()):
            continue
        out.append({"period": "0m", **counts, "consensus": row.get("consensus")})
    return out
