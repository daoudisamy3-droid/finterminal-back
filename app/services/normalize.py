"""Normalisation des réponses des sources de fallback vers le format FMP.

Objectif : les endpoints migrés (news, quote, earnings-calendar) renvoient
EXACTEMENT la même structure JSON quelle que soit la source qui a répondu,
pour que le front ne voie aucune différence.

Dérogation additive et documentée : le quote porte trois clés de
datation en plus du contrat FMP (`priced_at`, `market_state`, `price_source`,
cf. `_QUOTE_DATING_KEYS`). Elles n'enlèvent ni ne renomment rien — le front lit
les mêmes champs qu'avant. La règle qu'elles servent prime ici sur
l'uniformité : un prix servi doit pouvoir être daté, sinon rien ne distingue
une cotation de l'instant d'une clôture d'il y a une semaine. D133 y ajoute la
base du plus haut / plus bas d'un an (`_year_range_basis`), additive elle aussi.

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

from datetime import date, datetime, timezone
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


def _year_range_basis(source: str, high: Any, low: Any) -> dict[str, str | None]:
    """Base de `yearHigh` / `yearLow` : extrêmes EN SÉANCE, ou inconnue et nommée.

    D133, mesuré le 2026-12-07 (`docs/phase0/base-52-semaines.md`) : Yahoo sert
    les extrêmes de séance, 36 cas sur 36 sur 19 titres. FMP et TwelveData n'ont
    servi aucune cotation ce jour-là : leur base n'est pas déduite de la sienne.
    """
    basis, reason = None, None
    if high is None and low is None:
        reason = "not_served_by_source"
    elif source == "yfinance":
        basis = "intraday"
    else:
        reason = "basis_not_measured_for_source"
    return {"high_low_52w_basis": basis, "high_low_52w_basis_unavailable_reason": reason}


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
            **_year_range_basis(
                "yfinance", info.get("fiftyTwoWeekHigh"), info.get("fiftyTwoWeekLow")
            ),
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
        **_year_range_basis("fmp", row.get("yearHigh"), row.get("yearLow")),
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
            **_year_range_basis(
                "twelvedata", _to_float(week52.get("high")), _to_float(week52.get("low"))
            ),
            "marketCap": None,
            "volume": _to_float(quote.get("volume")),
            "avgVolume": _to_float(quote.get("average_volume")),
            "open": _to_float(quote.get("open")),
            "previousClose": _to_float(quote.get("previous_close")),
        }
    ]


def twelvedata_time_series_to_ohlcv(
    payload: dict | None,
) -> list[dict[str, Any]]:
    """Série `/time_series` TwelveData -> la forme d'enregistrement SERVIE.

    La cible n'est PAS la forme FMP, et c'est un choix mesuré. `/ohlcv` est
    l'une des familles dont `AUDIT_DATA.md` §1.1 constate déjà que la forme
    dépend de la source (FMP rend `date/open/...`, yfinance rend
    `Date/Open/...`). Depuis le 2026-09-18, yfinance est en TÊTE de la chaîne
    quotidienne : la forme que les consommateurs lisent réellement est la
    sienne, et c'est celle-là qu'on imite — `Date`, `Open`, `High`, `Low`,
    `Close`, `Volume`, ordre ASCENDANT, floats. Normaliser vers FMP ferait
    ressembler le troisième repli à une source que le premier n'imite pas.

    **Trois traits de la source, mesurés le 2026-09-18 et non supposés** :

    1. les valeurs sont des **chaînes** (`"close": "337"`), donc converties ;
    2. `values` est **descendant** (le plus récent d'abord), donc renversé —
       `parse_closes` et `close_at_or_before` du dépôt supposent tous l'ordre
       croissant, et une série à l'envers ferait de `closes[-1]` le point le
       plus VIEUX sans qu'aucune garde ne le voie ;
    3. `datetime` vaut `"2026-09-17"` en `1day`, sans heure. On l'étend en
       `"2026-09-17T00:00:00"` pour que `datetime.fromisoformat` rende la même
       chose que sur la voie yfinance. **Aucun fuseau n'est ajouté** : la voie
       groupée de yfinance n'en porte pas non plus, et fabriquer un décalage
       qu'on n'a pas lu serait inventer l'heure de clôture d'une place.

    **Ce que cette série N'EST PAS, et il faut le savoir avant de la lire** :
    TwelveData sert une série ajustée des **splits** et **pas des dividendes**,
    et n'expose aucun paramètre d'ajustement sur le plan gratuit. La voie
    yfinance de `/ohlcv`, elle, sert un **rendement total** reconstruit
    (`auto_adjust=True`, cf. la section « Séries de prix yfinance »). Les deux
    ne répondent donc pas à la même question — `source: "twelvedata"` dans
    l'enveloppe est la seule chose qui le dise, et c'est pourquoi ce repli est
    **dernier** : il ne sert que là où aucune série de rendement total n'existe.

    Une ligne dont la clôture est illisible est **écartée**, jamais servie à
    `null` : un point OHLCV sans clôture n'est pas un point.
    """
    if not payload:
        return []
    values = payload.get("values")
    if not isinstance(values, list) or not values:
        return []

    out: list[dict[str, Any]] = []
    for row in values:
        if not isinstance(row, dict):
            continue
        raw_date = row.get("datetime")
        close = _to_float(row.get("close"))
        if raw_date is None or close is None:
            continue
        stamp = str(raw_date).replace(" ", "T")
        if "T" not in stamp:
            stamp = f"{stamp}T00:00:00"
        volume = _to_float(row.get("volume"))
        out.append(
            {
                "Date": stamp,
                "Open": _to_float(row.get("open")),
                "High": _to_float(row.get("high")),
                "Low": _to_float(row.get("low")),
                "Close": close,
                # `Volume` reste un entier là où il est entier — c'est ce que
                # rend la voie yfinance, et un `36632800.0` dans une colonne de
                # volume se lit comme une moyenne.
                "Volume": int(volume) if volume is not None else None,
            }
        )
    out.reverse()
    return out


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


def yfinance_price_target_to_fmp(payload: dict | None, symbol: str) -> list[dict]:
    """Mappe un price target yfinance (payload v2) vers le format FMP (liste à 1 objet).

    Contrairement au comptage d'avis, le price target EST la même donnée des
    deux côtés — un consensus de cibles de cours. Seule la forme diffère, donc
    un normalizer est légitime ici : il traduit, il n'invente pas.

    Mesuré en prod avant le premier correctif, sur le MÊME endpoint :

        /ticker/AAPL/price-target  source=fmp       type=list
          [{"symbol": "AAPL", "targetHigh": 400, "targetLow": 245,
            "targetConsensus": 340.72, "targetMedian": 360}]

        /ticker/EOG/price-target   source=yfinance  type=dict

    Entrée (v2, `YFinanceService.get_price_target`) :

        {"targets": {"high", "low", "mean", "median"},
         "numberOfAnalystOpinions": n}

    **`targetMedian` est désormais SERVI** depuis `analyst_price_targets`. La
    v1 lisait quatre clés de `.info` sans `targetMedianPrice` et en concluait
    que yfinance ne publiait pas de médiane : c'était le fetcher qui ne la
    lisait pas. Mesuré le 2026-09-16 : AAPL médiane 335,0 contre moyenne
    327,20 ; EOG 157,0 contre 161,39. La règle d'origine tient toujours : la
    médiane ne se recopie JAMAIS depuis la moyenne — absente, elle sort `null`.

    `numberOfAnalystOpinions` est conservé en clé **additive** : FMP ne le
    fournit pas, et le nombre d'analystes derrière un consensus est ce qui dit
    s'il vaut quelque chose.

    **Le cours (`current`) n'est pas servi**, alors que la source le donne :
    ce payload vit 12 h en cache, et un prix caché 12 h est un prix faux. À
    lire sur `/quote`. Conséquence à connaître, mesurée : AIXA.DE a un objectif
    BAS (40,0) au-dessus du cours (34,21) — une « fourchette » ne contient pas
    toujours le cours.

    Aucune cible exploitable -> `[]`. Un objet dont les quatre cibles sont
    `null` n'est pas un consensus, c'est une réponse vide déguisée.

    À savoir : `try_sources` ne bascule sur la source suivante que sur
    EXCEPTION, jamais sur un résultat vide. Ce `[]` est donc servi tel quel,
    avec `source: "yfinance"` et un 200 — une absence de couverture analyste
    est un fait, pas une panne.
    """
    if not payload or not isinstance(payload, dict):
        return []
    targets = payload.get("targets") or {}
    if not isinstance(targets, dict):
        return []
    consensus = _to_float(targets.get("mean"))
    high = _to_float(targets.get("high"))
    low = _to_float(targets.get("low"))
    median = _to_float(targets.get("median"))
    if all(value is None for value in (consensus, high, low, median)):
        return []
    return [
        {
            "symbol": symbol,
            "targetHigh": high,
            "targetLow": low,
            "targetConsensus": consensus,
            "targetMedian": median,
            "numberOfAnalystOpinions": _rec_int(payload.get("numberOfAnalystOpinions")),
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


# ---------------------------------------------------------------------------
# `/analyst-estimates` — yfinance vers la forme FMP
# ---------------------------------------------------------------------------

# Les 22 clés d'une ligne FMP `/stable/analyst-estimates`, dans l'ordre FMP
# (fixture réelle `tests/fixtures/estimates/fmp_bac_2026_09_06.json`).
FMP_ESTIMATE_KEYS = (
    "symbol", "date",
    "revenueLow", "revenueHigh", "revenueAvg",
    "ebitdaLow", "ebitdaHigh", "ebitdaAvg",
    "ebitLow", "ebitHigh", "ebitAvg",
    "netIncomeLow", "netIncomeHigh", "netIncomeAvg",
    "sgaExpenseLow", "sgaExpenseHigh", "sgaExpenseAvg",
    "epsAvg", "epsHigh", "epsLow",
    "numAnalystsRevenue", "numAnalystsEps",
)

# Clés additives du chemin yfinance, hors contrat FMP — même principe que
# `_QUOTE_DATING_KEYS` : elles s'ajoutent, elles ne remplacent rien.
#
# - `periodLabel` : l'étiquette RELATIVE de la source (`0y`, `+1y`). `date`
#   est notre résolution ; l'étiquette brute permet de la vérifier.
# - `sourcePeriodEnd` : l'`endDate` que Yahoo publie pour cette étiquette,
#   arrondie au mois (AAPL `0y` -> `2026-09-30` pour un exercice clos le 27).
# - `yearAgoEps` / `yearAgoRevenue` : le réalisé de l'exercice précédent, tel
#   que la source le rattache à la période. AAPL `0y` -> 7,46, égal au BPA
#   dilué FY2025 du compte de résultat : c'est le recoupement qui prouve que
#   `0y` est bien FY2026.
# - `earningsCurrency` / `revenueCurrency` : la devise que Yahoo donne au
#   CONSENSUS (`earningsEstimate.earningsCurrency`, `revenueEstimate.revenueCurrency`),
#   `null` quand il se tait. Mesuré (D225-0, 2026-12-20, 16 titres) : elle
#   diffère de `financialCurrency`, celle des comptes, sur VALE3.SA (comptes
#   BRL, consensus USD), INFY.NS (comptes USD, consensus INR) et TSM (BPA USD,
#   comptes TWD). RIO.L cote en pence (`GBp`) mais son consensus est en USD :
#   formater ces chiffres dans la devise de cotation serait faux d'un facteur
#   100 et d'une devise.
# - `reportedCurrency` : la devise du BPA (`earningsCurrency`), gardée pour les
#   lecteurs existants. Elle ne reprend JAMAIS `financialCurrency` : un BPA
#   sans devise du consensus reste `null`, pas une devise des comptes.
YF_ESTIMATE_EXTRA_KEYS = (
    "periodLabel", "sourcePeriodEnd", "yearAgoEps", "yearAgoRevenue", "reportedCurrency",
    "earningsCurrency", "revenueCurrency",
)

# Tolérance entre la fin d'exercice exacte (`nextFiscalYearEnd`) et l'`endDate`
# arrondi que Yahoo attache à `0y`. Mesuré : 3 jours sur AAPL (27 contre 30
# septembre), 0 sur les trois émetteurs clos au 31 décembre. 7 jours couvrent
# un exercice de 52/53 semaines qui déborde sur le mois suivant ; un écart plus
# grand signifie que les deux champs ne désignent pas le même exercice — la
# situation exacte d'un passage d'exercice mal synchronisé.
PERIOD_END_TOLERANCE_DAYS = 7


def _iso_day(value: Any) -> date | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def yfinance_estimates_anchor(
    payload: dict | None, today: date
) -> tuple[date | None, str | None]:
    """Fin de l'exercice `0y`, résolue ET recoupée. `(date, None)` ou `(None, raison)`.

    **Même règle que le snapshot quotidien** (`estimates_snapshot.resolve_anchor`,
    garde de 400 jours comprise), importée et non recopiée : l'API et la table
    d'historique doivent dater une même étiquette de la même façon, sinon une
    révision lue d'un côté ne se retrouverait pas de l'autre.

    **Plus un recoupement que le snapshot n'a pas** : l'`endDate` que la source
    attache elle-même à `0y` doit tomber à `PERIOD_END_TOLERANCE_DAYS` jours de
    l'ancre. C'est une contradiction vérifiable entre deux champs de la même
    source — la seule que la doctrine autorise à trancher. Elle vise le
    passage d'exercice : si `nextFiscalYearEnd` avance avant que `0y` ne
    change d'exercice (ou l'inverse), les deux divergent d'un an, et on ne
    date rien plutôt que de dater faux.

    `endDate` absent (attribut privé disparu) -> la règle du snapshot seule.
    """
    from app.services.estimates_snapshot import resolve_anchor

    payload = payload or {}
    info = payload.get("info") or {}
    anchor, reason = resolve_anchor(info.get("nextFiscalYearEnd"), today)
    if anchor is None:
        return None, reason
    source_end = _iso_day((payload.get("period_end_dates") or {}).get("0y"))
    if source_end is not None:
        gap = abs((source_end - anchor).days)
        if gap > PERIOD_END_TOLERANCE_DAYS:
            return None, (
                f"nextFiscalYearEnd {anchor.isoformat()} et endDate de 0y "
                f"{source_end.isoformat()} à {gap} jours "
                f"(> {PERIOD_END_TOLERANCE_DAYS})"
            )
    return anchor, None


def yfinance_estimates_to_fmp(
    payload: dict | None, symbol: str, today: date
) -> list[dict]:
    """Prévisions yfinance (`earnings_estimate` + `revenue_estimate`) -> forme FMP.

    **Normaliser vers FMP, et pas une forme propre** : c'est la MÊME donnée des
    deux côtés — des fourchettes low/avg/high d'EPS et de chiffre d'affaires
    par exercice, avec un compte d'analystes par métrique. La doctrine qui a
    RETIRÉ le repli `.recommendations` (un comptage d'avis n'est pas une
    prévision) est celle qui AUTORISE celui-ci, exactement comme pour le price
    target : un normalizer qui traduit est légitime, un normalizer qui
    fabrique ne l'est pas.

    Ce qui en découle, et que le contrat dit :

    - **deux exercices, jamais dix** : seules `0y` et `+1y` sortent. Les
      trimestres (`0q`, `+1q`) n'ont pas de place dans une forme annuelle, et
      leur ancrage n'est pas mesuré ;
    - `date` = fin d'exercice RÉSOLUE (`yfinance_estimates_anchor`), `+1y` à
      l'anniversaire — une approximation de quelques jours chez un émetteur à
      exercice de 52/53 semaines, la même que la table d'historique ;
    - EBITDA, EBIT, résultat net et SG&A prévisionnels à `null` : **absence de
      concept** chez yfinance, que `source` suffit à lire ;
    - `null ≠ 0` par le COMPTE d'analystes, jamais par la valeur (RIO rend ses
      trimestres à 0 dans `revenue_estimate`) — règle importée du snapshot ;
    - ordre FMP : du plus lointain au plus proche.

    Ancre irrésoluble -> `[]` : une période mal datée est pire qu'une absente.
    """
    from app.services.estimates_snapshot import (
        coerce_count,
        coerce_estimate,
        period_end_for_label,
    )

    if not payload or not isinstance(payload, dict):
        return []
    earnings = payload.get("earnings_estimate") or {}
    revenue = payload.get("revenue_estimate") or {}
    if not earnings and not revenue:
        return []
    anchor, _reason = yfinance_estimates_anchor(payload, today)
    if anchor is None:
        return []
    info = payload.get("info") or {}
    end_dates = payload.get("period_end_dates") or {}
    currencies = payload.get("estimate_currencies") or {}

    rows: list[dict] = []
    for label in ("+1y", "0y"):
        eps = earnings.get(label) or {}
        rev = revenue.get(label) or {}
        n_eps_raw = eps.get("numberOfAnalysts")
        n_rev_raw = rev.get("numberOfAnalysts")
        n_eps = coerce_count(n_eps_raw)
        n_rev = coerce_count(n_rev_raw)
        if n_eps is None and n_rev is None:
            continue
        period_end = period_end_for_label(label, anchor)
        if period_end is None:
            continue
        period_currencies = currencies.get(label) or {}
        row: dict = {key: None for key in FMP_ESTIMATE_KEYS}
        row.update(
            {
                "symbol": symbol,
                "date": period_end.isoformat(),
                "revenueLow": coerce_estimate(rev.get("low"), n_rev_raw),
                "revenueHigh": coerce_estimate(rev.get("high"), n_rev_raw),
                "revenueAvg": coerce_estimate(rev.get("avg"), n_rev_raw),
                "epsAvg": coerce_estimate(eps.get("avg"), n_eps_raw),
                "epsHigh": coerce_estimate(eps.get("high"), n_eps_raw),
                "epsLow": coerce_estimate(eps.get("low"), n_eps_raw),
                "numAnalystsRevenue": n_rev,
                "numAnalystsEps": n_eps,
                "periodLabel": label,
                "sourcePeriodEnd": end_dates.get(label),
                "yearAgoEps": coerce_estimate(eps.get("yearAgoEps"), n_eps_raw),
                "yearAgoRevenue": coerce_estimate(rev.get("yearAgoRevenue"), n_rev_raw),
                "reportedCurrency": period_currencies.get("earnings"),
                "earningsCurrency": period_currencies.get("earnings"),
                "revenueCurrency": period_currencies.get("revenue"),
            }
        )
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# `/analyst-actions` — historique daté des notes (forme propre)
# ---------------------------------------------------------------------------

# Vocabulaire `Action` de Yahoo, mesuré sur AAPL, EOG et RIO le 2026-09-16 :
# {main, reit, up, down, init} et rien d'autre, sur 1 700 lignes. Traduction
# SANS perte, un mot pour un code ; une valeur inconnue passe telle quelle
# plutôt que d'être rangée de force dans une case voisine.
_ACTION_WORDS = {
    "up": "upgrade",
    "down": "downgrade",
    "main": "maintain",
    "reit": "reiterate",
    "init": "initiate",
}

ANALYST_ACTION_KEYS = (
    "date", "firm", "to_grade", "from_grade", "action",
    "price_target_action", "price_target", "prior_price_target",
)


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        stripped = " ".join(value.split())
        return stripped or None
    return value


def _positive_target(value: Any) -> float | None:
    """Un objectif de cours à 0 est une ABSENCE, pas un chiffre.

    Mesuré : Yahoo met `0.0` dans `currentPriceTarget` et `priorPriceTarget`
    quand la note ne porte pas d'objectif — 89 des 115 lignes de RIO le
    2026-09-16, dont 87 à `priceTargetAction` vide et 2 `Announces` sans
    montant — ou n'a pas d'objectif antérieur (94 `priorPriceTarget` à 0,
    tous sur une note sans objectif ou une annonce). Aucun courtier ne publie un objectif de zéro : le servir
    tel quel afficherait « objectif abaissé de 380 à 0 ».
    """
    number = _to_float(value)
    if number is None or number != number or number <= 0:
        return None
    return number


def yfinance_upgrades_downgrades_to_actions(records: Any) -> list[dict]:
    """Lignes brutes `upgrades_downgrades` -> contrat de la famille, ordre décroissant.

    **Forme propre, documentée, et c'est un choix** : FMP publie bien un
    historique de notes (`/stable/grades`), mais il n'a été ni appelé ni
    mesuré — aucune clé FMP dans l'environnement de mesure, et un plan qui
    refuse déjà `analyst-estimates` sur les lignes du portefeuille. Imiter un
    vocabulaire qu'on n'a pas vu serait affirmer une compatibilité non
    vérifiée. Le jour où FMP entre dans la chaîne, il vient avec SON
    normalizer vers ce contrat.

    Chaque ligne : `date` (ISO, UTC), `firm`, `to_grade`, `from_grade`
    (`null` quand vide — une initiation n'a pas de note antérieure),
    `action` (`upgrade` / `downgrade` / `maintain` / `reiterate` /
    `initiate`), `price_target_action` (`Raises`, `Lowers`, `Maintains`,
    `Announces`, `Adjusts`, tel que publié, `null` si vide), `price_target` et
    `prior_price_target` (`null` quand la source met 0).

    Une ligne sans date ou sans courtier est écartée : elle ne se rattache à
    rien.
    """
    if not records or not isinstance(records, list):
        return []
    out: list[dict] = []
    for row in records:
        if not isinstance(row, dict):
            continue
        stamp = _blank_to_none(row.get("GradeDate"))
        firm = _blank_to_none(row.get("Firm"))
        if not isinstance(stamp, str) or not firm:
            continue
        raw_action = _blank_to_none(row.get("Action"))
        out.append(
            {
                "date": stamp,
                "firm": firm,
                "to_grade": _blank_to_none(row.get("ToGrade")),
                "from_grade": _blank_to_none(row.get("FromGrade")),
                "action": _ACTION_WORDS.get(raw_action, raw_action),
                "price_target_action": _blank_to_none(row.get("priceTargetAction")),
                "price_target": _positive_target(row.get("currentPriceTarget")),
                "prior_price_target": _positive_target(row.get("priorPriceTarget")),
            }
        )
    out.sort(key=lambda item: item["date"], reverse=True)
    return out
