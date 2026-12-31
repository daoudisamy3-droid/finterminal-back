"""Découverte par le HAUT : secteurs, industries, résolution de symbole.

Tout le reste du dépôt part d'un titre. Ce module part d'un secteur, d'une
industrie ou d'un nom, et arrive à des titres — l'autre sens de la chaîne.

CE N'EST PAS UNE API PUBLIQUE, ET ÇA CHANGE TOUT
------------------------------------------------
`yf.Sector`, `yf.Industry`, `yf.Search`, `yf.Lookup` et `yf.screen` tapent des
endpoints INTERNES de Yahoo Finance (`query1.finance.yahoo.com`,
`/ws/screeners/v1`). Aucun contrat, aucune version, aucune documentation
publique, aucun engagement de disponibilité. La forme peut changer du jour au
lendemain sans préavis.

Trois conséquences, toutes portées dans le payload et dans les descriptions
MCP, pas seulement ici :

1. **`source_kind: "unofficial_yahoo_internal_api"`** sur chaque réponse.
2. **Cache agressif** — le coût d'une page morte est un utilisateur qui voit
   du vide ; le coût d'un appel de trop est un blocage par IP.
3. **Dégradation propre** — chaque accès est isolé, une clé morte rend `None`
   et n'emporte pas le reste. Mesuré : une clé de secteur inconnue fait
   journaliser huit `HTTP Error 404` par yfinance (sa propre boucle de
   réessai) puis rend `overview = None` **sans lever**.

L'UNIVERS EST US, ET IL A ÉTÉ VÉRIFIÉ PLUTÔT QUE SUPPOSÉ
--------------------------------------------------------
Mesuré le 2026-09-18 sur les 11 secteurs : **550 sociétés phares, 0 symbole à
suffixe de place** — donc que des cotations américaines. Le contrôle qui
tranche : `SKHY` (SK hynix, société coréenne) est dans le top technologie à
4,33 % ; son `fullExchangeName` est **NasdaqGS** et sa devise l'USD. C'est une
cotation américaine d'un émetteur étranger, pas une ligne de Séoul. À
l'inverse `TSM`, `ASML`, `SAP`, `SHEL`, `TM` et `BABA` ne sont dans AUCUN top
50 — les ADR ne sont pas systématiquement inclus.

Autrement dit : **la pondération sectorielle servie est celle du marché
actions américain, pas celle du monde.** `universe: "us_listings"` le dit dans
chaque réponse. Un poids de 32,75 % pour la technologie n'est pas le poids de
la technologie mondiale.

Contrôle d'intégrité gratuit et servi : la somme des onze poids sectoriels
vaut **1,000000013** et la somme des poids d'industries d'un secteur
**1,0000001** (technologie). `weights_sum` est dans le payload — une somme qui
s'éloigne de 1 dit qu'un secteur manque, sans qu'il faille le deviner.

DEUX CHAMPS ÉCARTÉS, ET CE SONT LES DEUX SEULS
-----------------------------------------------
- **`rating`** (colonne de `top_companies`, valeurs mesurées « Strong Buy »,
  « Buy »…). C'est un VERDICT, sans date, sans méthode, sans nombre
  d'analystes. Le dépôt sert déjà un consensus d'analystes là où il a du sens
  — `/recommendations` et `/analyst-grades`, qui rendent des COMPTES datés.
  Relayer « Strong Buy » à côté d'une pondération sectorielle le ferait lire
  comme un avis du terminal sur les sociétés phares du secteur. Mesuré en
  prime : il est absent (`NaN`) sur 11 des 550 lignes, donc même comme relais
  il serait troué.
- **`research_reports`** (4 rapports par secteur). Texte Morningstar sous
  copyright, avec `investmentRating` (« Bearish ») et `targetPrice`. Même
  raison, aggravée d'un doute de licence.

C'est la seule chose qu'on retire. Tout le reste de ce que Yahoo sert est
relayé, nommé, et daté par la fraîcheur du cache.

CE QUE CHAQUE OBJET EXPOSE — MESURÉ, PAS SUPPOSÉ (yfinance 0.2.66)
------------------------------------------------------------------
`yf.Sector(key)` : `overview` (7 clés — `companies_count`, `market_cap`,
`market_weight`, `industries_count`, `employee_count`, `description`,
`message_board_id`), `top_companies` (DataFrame de **50** lignes indexé par
symbole, colonnes `name` / `rating` / `market weight`), `industries`
(DataFrame indexé par clé d'industrie, colonnes `name` / `symbol` /
`market weight`), `top_etfs` et `top_mutual_funds` (dict symbole → nom, **10**
chacun), `research_reports`, `symbol` (`^YH311`), `ticker`.

`yf.Industry(key)` : les mêmes `overview` (avec `industries_count` à `None`),
`top_companies`, plus `sector_key` / `sector_name`, `top_performing_companies`
(**5** lignes, colonnes `name` / `ytd return` / `' last price'` /
`'target price'`) et `top_growth_companies` (**5** lignes, colonnes `name` /
`ytd return` / `' growth estimate'`).

**Deux noms de colonnes commencent par une ESPACE** — `' last price'`,
`' growth estimate'` — et c'est exactement le genre de détail qui casse sans
prévenir. Les colonnes sont donc lues par un mapping insensible aux espaces,
jamais par leur nom littéral.

`target price` de `top_performing_companies` est un objectif d'analyste : il
est relayé sous ce nom, avec le cours à côté, jamais transformé en écart ou
en potentiel — un « potentiel de +26 % » serait un verdict fabriqué par nous.

TOP COMPANIES : LE POIDS EST DANS LE SECTEUR, PAS DANS LE MARCHÉ
-----------------------------------------------------------------
`market weight` des sociétés est une part du SECTEUR (somme des 50 : 0,761 à
0,992 selon le secteur, mesuré) ; `market weight` des industries est une part
du secteur aussi (somme : 1,0) ; `market_weight` de l'`overview` d'un secteur
est une part du MARCHÉ. Trois grandeurs, le même nom chez Yahoo. Elles sont
donc renommées à la sortie — `weight_in_sector`, `weight_in_market` — et
`weights_sum` accompagne chaque liste. Les confondre, c'est multiplier deux
pourcentages qui ne se multiplient pas.

Le poids d'une société DANS LE MARCHÉ est servi
(`weight_in_market = weight_in_sector × poids du secteur`) parce qu'il est
exact par construction et qu'il répond à la seule question qui traverse les
secteurs. Il est **calculé, donc nommé comme tel** (`weight_in_market_basis`).

RÉSOLUTION DE SYMBOLE : DEUX OUTILS, DEUX QUESTIONS
----------------------------------------------------
`yf.Search(nom)` cherche par NOM ; `yf.Lookup(préfixe)` cherche par SYMBOLE.
Mesuré sur un panel de 20 noms (US, Europe, Asie), cf.
`docs/phase0/sectors-discovery.md` : 19 sur 20 rendent la bonne société au
premier rang, en 0,16 à 0,38 s, et le contrôle négatif rend 0 résultat sans
lever.

**Le biais mesuré, et il est systématique : l'ADR américain passe AVANT la
cotation principale.** Rio Tinto → `RIO` (NYSE) avant `RIO.L` ; Toyota → `TM`
avant `7203.T` ; Taiwan Semiconductor → `TSM` avant `2330.TW` ; Sanofi → `SNY`
avant `SAN.PA` ; Banco Santander → `SAN` (NYSE) avant `SAN.MC`. Ce n'est pas
une erreur de Yahoo — c'est son classement, orienté audience américaine. Mais
un appelant qui prend le premier résultat prend l'ADR sans le savoir. D'où
`listings` regroupé PAR SOCIÉTÉ et `is_us_listing` par ligne : le choix de la
place reste à l'appelant, et il le fait en voyant les options.

**Le champ `score` n'est PAS servi.** Mesuré : 430 464 pour « Apple », mais
**36 168 000** pour « ASML » — trois ordres de grandeur d'écart entre deux
requêtes. Ce n'est pas une pertinence normalisée et le servir laisserait
croire qu'on peut comparer deux recherches.

L'ISIN EST REFUSÉ, ET C'EST LA MESURE LA PLUS FORTE DU CHANTIER
----------------------------------------------------------------
`yfinance.Ticker.isin` est annoté `*** experimental ***` dans la lib et ne
parle PAS à Yahoo : il interroge `markets.businessinsider.com`, cherche par
`shortName`, et **quand il ne trouve pas le ticker exact, il prend la PREMIÈRE
ligne de la page de résultats**. Mesuré le 2026-09-18 :

| symbole | ISIN rendu | ISIN réel | ce que c'est |
|---|---|---|---|
| `AAPL` | `US0378331005` | idem | juste |
| `RIO` | `US7672041008` | idem | juste |
| `EOG` | `US26875P1012` | idem | juste |
| `ASML.AS` | **`AR0725224551`** | `NL0010273215` | un ISIN **argentin** |
| `MC.PA` (LVMH) | **`CA50244Q1037`** | `FR0000121014` | un ISIN **canadien** |
| `AIXA.DE` | `-` | `DE000A0WMPJ6` | absent |
| `RIO.L` | `-` | `GB0007188757` | absent |

**La validation par clé de contrôle n'est AUCUNE défense** : `AR0725224551` et
`CA50244Q1037` passent tous deux `app.utils.isin.is_valid_isin`. Ce sont de
vrais ISIN — d'autres sociétés. Un identifiant faux qui passe son propre
contrôle d'intégrité est le pire cas que ce dépôt connaisse, et il est ici
systématique sur les cotations hors États-Unis, c'est-à-dire exactement celles
pour lesquelles on voudrait un ISIN.

**Décision : aucun ISIN n'est servi par ce module.** Pas « servi avec un
avertissement » — le lecteur retient l'identifiant, pas l'astérisque, et un
ISIN sert à faire une jointure, pas à être lu. La réponse porte
`isin: null` et `isin_unavailable_reason: "yfinance_isin_is_unreliable"` :
l'absence est nommée, pour que personne ne recâble cette source en croyant
combler un trou. Ce serait en prime un TROISIÈME fournisseur
(`businessinsider.com`) sans limiteur ni contrat.

Ce qui reste ouvert : l'ISIN de `transactions` est saisi à la main
(cf. la doctrine `/halal`), et aucune source gratuite fiable n'a été trouvée.

MOUVEMENTS DU JOUR : SERVIS, MAIS LEURS FILTRES AUSSI
------------------------------------------------------
Les écrans prédéfinis de Yahoo (`yf.screen`) sont **filtrés**, et le filtre
n'est visible nulle part dans leur nom. Mesuré : `day_gainers` impose
`region=us`, `intradaymarketcap >= 2 Md$`, `intradayprice >= 5 $`,
`dayvolume > 15 000` — donc « les plus fortes hausses du jour » est en réalité
« les plus fortes hausses parmi les sociétés de plus de 2 Md$ cotées au-dessus
de 5 $ ». `most_shorted_stocks` n'impose **pas de plancher de
capitalisation** et abaisse celui du prix à **1 $**, d'où `AEMD` à
**+374,13 %** en tête d'un écran de 3 962 lignes. Les critères sont donc
SERVIS (`filters`), et le bruit spéculatif est nommé plutôt qu'écarté : un
écran dont on connaît le filtre est une mesure, un écran dont on l'ignore est
une impression.

La première version de `SCREEN_FILTERS` annonçait « aucun plancher » sur le
quatrième écran. C'était faux, et l'erreur venait de l'avoir inféré de la tête
du classement plutôt que d'avoir lu la requête. Les quatre requêtes sont
désormais recopiées depuis `yfinance.screener.screener.PREDEFINED_SCREENER_QUERIES`.

« Du jour » n'était daté nulle part (D130) : un lundi matin, `TTAN` à +8,08 %
sous « hausses du jour » était la variation du vendredi. Chaque ligne porte
désormais son instant, son état brut et sa date de séance à la place, et
l'écran ses dates avec leur nombre de lignes.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections import Counter
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.cache import Cache
from app.config import CACHE_TTL
from app.services import also_viewed

logger = logging.getLogger(__name__)

# Version de FORME des payloads cachés de ce module.
DISCOVERY_CACHE_VERSION = "v2"
# Les mouvements ont la leur (D130 : forme datée) : monter la commune aurait
# vidé les caches des secteurs, industries, recherche et « vus aussi ».
MOVERS_CACHE_VERSION = "v2"

SOURCE_KIND = "unofficial_yahoo_internal_api"
UNIVERSE = "us_listings"

# Les onze clés de secteur de Yahoo. Figées ici plutôt que découvertes : elles
# servent de `Literal` au schéma MCP, et un agent doit les voir sans avoir à
# provoquer une erreur. Mesurées une par une le 2026-09-18 — les onze
# répondent, et la somme de leurs poids vaut 1,000000013.
SECTOR_KEYS: tuple[str, ...] = (
    "basic-materials",
    "communication-services",
    "consumer-cyclical",
    "consumer-defensive",
    "energy",
    "financial-services",
    "healthcare",
    "industrials",
    "real-estate",
    "technology",
    "utilities",
)

# Écrans prédéfinis Yahoo retenus : les quatre qui décrivent la séance. Les
# onze autres (`undervalued_growth_stocks`, `portfolio_anchors`…) portent un
# JUGEMENT dans leur nom même — « sous-évalué », « valeur refuge » — et le
# dépôt ne sert pas de verdict, fût-il celui d'un tiers.
MOVER_SCREENS: tuple[str, ...] = (
    "day_gainers",
    "day_losers",
    "most_actives",
    "most_shorted_stocks",
)

# Filtres MESURÉS de chaque écran, le 2026-09-18, en lisant la requête que
# yfinance envoie. Servis avec la liste : un classement dont on ignore le
# filtre n'est pas une mesure.
SCREEN_FILTERS: dict[str, dict[str, Any]] = {
    "day_gainers": {
        "region": "us", "min_change_percent": 3.0,
        "min_intraday_market_cap_usd": 2_000_000_000,
        "min_intraday_price_usd": 5.0, "min_day_volume": 15_000,
    },
    "day_losers": {
        "region": "us", "max_change_percent": -2.5,
        "min_intraday_market_cap_usd": 2_000_000_000,
        "min_intraday_price_usd": 5.0, "min_day_volume": 20_000,
    },
    "most_actives": {
        "region": "us", "min_intraday_market_cap_usd": 2_000_000_000,
        "min_day_volume": 5_000_000,
    },
    # Pas de plancher de CAPITALISATION, et un plancher de prix cinq fois plus
    # bas que les trois autres (1 $ contre 5 $). C'est ce qui laisse une
    # micro-capitalisation à +374 % arriver en tête d'un écran de 3 962 lignes.
    # La première version de cette table annonçait « aucun plancher », ce qui
    # était FAUX : les deux ci-dessous existent. Lire la requête plutôt que
    # l'inférer de la tête du classement.
    "most_shorted_stocks": {
        "region": "us", "min_intraday_price_usd": 1.0,
        "min_average_volume_3m": 200_000,
        "no_market_cap_floor": True,
    },
}

_ESSENTIAL_QUOTE_FIELDS = (
    "symbol", "shortName", "longName", "fullExchangeName", "exchange",
    "currency", "quoteType", "regularMarketPrice", "regularMarketChangePercent",
    "regularMarketVolume", "marketCap", "averageDailyVolume3Month",
)


def _f(value: Any) -> float | None:
    """Un float exploitable, ou `None`. `NaN` n'est JAMAIS servi.

    `NaN` traverse `json.dumps` en `NaN`, qui n'est pas du JSON valide et que
    la plupart des parseurs refusent ou lisent en `null` selon leur humeur.
    La doctrine `null ≠ 0` impose en plus de ne pas le remplacer par zéro.
    """
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(out) or math.isinf(out) else out


def _s(value: Any) -> str | None:
    if value is None:
        return None
    try:
        if isinstance(value, float) and math.isnan(value):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    return text or None


def _int(value: Any) -> int | None:
    out = _f(value)
    return None if out is None else int(out)


def _col(row: dict[str, Any], *names: str) -> Any:
    """Lit une colonne en ignorant les espaces de bord de son NOM.

    Yahoo sert `' last price'` et `' growth estimate'` avec une espace
    initiale. Écrire le nom littéral marcherait aujourd'hui et casserait le
    jour où l'espace disparaît — et inversement.
    """
    normalised = {str(k).strip().lower(): v for k, v in row.items()}
    for name in names:
        if name.strip().lower() in normalised:
            return normalised[name.strip().lower()]
    return None


def _records(df: Any) -> list[dict[str, Any]]:
    """DataFrame → `list[dict]`, index compris. `[]` si vide ou absent."""
    if df is None:
        return []
    try:
        if hasattr(df, "empty") and df.empty:
            return []
        return df.reset_index().to_dict("records")
    except Exception as e:  # noqa: BLE001
        logger.debug("DataFrame illisible : %s", e)
        return []


def shape_overview(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """`overview` Yahoo → sept champs nommés, types normalisés.

    Contrairement à ce qu'une première mesure a laissé croire, les nombres
    arrivent DÉJÀ typés — `market_weight` est un `float`, `companies_count` et
    `market_cap` des `int`. Le premier relevé les avait vus en chaînes parce
    qu'il les avait lui-même passés à `str()` avant de les afficher : l'erreur
    était dans l'instrument, pas dans la source. C'est un test du chantier qui
    l'a attrapée, et la leçon vaut d'être écrite — **une mesure faite à travers
    une conversion ne mesure que la conversion.**

    La conversion reste, pour deux raisons qui n'ont rien à voir avec le type
    d'origine : elle neutralise `NaN` (qui n'est pas du JSON valide) et elle
    renomme `market_cap` en `market_cap_usd`, l'unité n'étant écrite nulle part
    chez Yahoo.
    """
    if not raw:
        return None
    weight = _f(raw.get("market_weight"))
    return {
        "description": _s(raw.get("description")),
        "companies_count": _int(raw.get("companies_count")),
        "industries_count": _int(raw.get("industries_count")),
        "employee_count": _int(raw.get("employee_count")),
        "market_cap_usd": _f(raw.get("market_cap")),
        # Un poids DE MARCHÉ pour un secteur ; un poids DANS SON SECTEUR pour
        # une industrie. Le nom est posé par l'appelant, jamais ici.
        "market_weight": weight,
    }


def shape_top_companies(
    df: Any,
    market_multiplier: float | None = None,
    *,
    scope: str = "sector",
    multiplier_basis: str | None = None,
    unavailable_reason: str | None = None,
) -> dict[str, Any]:
    """`top_companies` → liste nommée, `rating` RETIRÉ (cf. docstring module).

    **`scope` dit DANS QUOI le poids publié par Yahoo est une part**, et c'est
    tout l'objet du correctif D276. La colonne `market weight` de
    `top_companies` est une part du SECTEUR quand elle vient de `yf.Sector`, et
    une part de l'INDUSTRIE quand elle vient de `yf.Industry` — même nom chez
    Yahoo, deux grandeurs. Elle était servie sous `weight_in_sector` dans les
    deux cas : sur la page d'une industrie, le nom désignait le mauvais
    ensemble.

    **`market_multiplier` est le facteur qui mène jusqu'au MARCHÉ, pas jusqu'au
    parent.** Sur une industrie il en faut DEUX (industrie dans son secteur,
    puis secteur dans le marché) ; l'appelant les a multipliés. Le paramètre
    s'appelait `sector_weight` et recevait, depuis la page d'une industrie, le
    poids de l'INDUSTRIE DANS SON SECTEUR — donc `weight_in_market` valait une
    part du secteur, servie sous le nom du marché.

    Mesuré le 2026-12-25 sur `semiconductors` : NVDA était servie à
    **11,35 %** du marché actions US quand le produit complet vaut **3,64 %**,
    soit un facteur **3,12** — celui de la technologie (0,320384). Le facteur
    est l'inverse du poids du secteur, donc il atteint **50,3** sur une
    industrie de services aux collectivités (0,019893). Un poids de 11 % pour
    NVIDIA est parfaitement plausible, et c'est ce qui rend le défaut
    dangereux.

    `weight_in_market` reste `null` plutôt que faux quand un maillon de la
    chaîne manque, et `weight_in_market_unavailable_reason` le nomme.
    """
    champ = "weight_in_sector" if scope == "sector" else f"weight_in_{scope}"
    # Le nom du produit DÉCOULE de la portée, il n'est pas à la charge de
    # l'appelant : un produit servi sans nom est précisément ce qu'un test de ce
    # fichier interdit, et le lui faire passer en paramètre, c'est accepter
    # qu'un appelant l'oublie. Mesuré : au premier essai, il l'a oublié.
    if multiplier_basis is None:
        multiplier_basis = (
            "weight_in_sector x sector market_weight (calcule, non publie)"
            if scope == "sector"
            else f"{champ} x industry weight_in_sector x sector market_weight"
            " (calcule, non publie)"
        )
    rows = _records(df)
    out: list[dict[str, Any]] = []
    for row in rows:
        symbol = _s(row.get("symbol"))
        if symbol is None:
            continue
        weight = _f(_col(row, "market weight"))
        item: dict[str, Any] = {
            "symbol": symbol,
            "name": _s(_col(row, "name")),
            champ: weight,
            "weight_in_market": (
                weight * market_multiplier
                if weight is not None and market_multiplier is not None
                else None
            ),
        }
        out.append(item)
    weights = [x[champ] for x in out if x[champ] is not None]
    return {
        "companies": out,
        "n": len(out),
        "weights_sum": round(sum(weights), 9) if weights else None,
        "weight_key": champ,
        "weight_basis": f"share_of_{scope}_market_cap",
        "weight_in_market_basis": (
            multiplier_basis if market_multiplier is not None else None
        ),
        "weight_in_market_unavailable_reason": (
            None if market_multiplier is not None else unavailable_reason
        ),
    }


def shape_industries(df: Any) -> dict[str, Any]:
    """`industries` d'un secteur → clé, nom, poids DANS LE SECTEUR."""
    rows = _records(df)
    out: list[dict[str, Any]] = []
    for row in rows:
        key = _s(row.get("key"))
        if key is None:
            continue
        out.append(
            {
                "key": key,
                "name": _s(_col(row, "name")),
                "weight_in_sector": _f(_col(row, "market weight")),
                "yahoo_index_symbol": _s(_col(row, "symbol")),
            }
        )
    out.sort(key=lambda x: (x["weight_in_sector"] is None, -(x["weight_in_sector"] or 0)))
    weights = [x["weight_in_sector"] for x in out if x["weight_in_sector"] is not None]
    return {
        "industries": out,
        "n": len(out),
        "weights_sum": round(sum(weights), 9) if weights else None,
        "weight_basis": "share_of_sector_market_cap",
    }


def shape_funds(raw: dict[str, Any] | None, kind: str) -> list[dict[str, Any]]:
    """`top_etfs` / `top_mutual_funds` : dict symbole → nom.

    Une valeur `None` est MESURÉE (`FFOTX` du top technologie) : le symbole
    est conservé, son nom reste `null`. L'écarter perdrait une ligne réelle.
    """
    if not isinstance(raw, dict):
        return []
    return [{"symbol": k, "name": _s(v), "kind": kind} for k, v in raw.items() if k]


def _is_us_listing(symbol: str, quote_type: str | None) -> bool:
    """Une cotation US : ni suffixe de place (`.`), ni paire (`=`), ni jeton.

    Mesuré le 2026-11-17 (R30-0, D18) : `XOM-USD`, `BRKB-USD` et `BRKBB-USD`
    sortaient `is_us_listing: true` alors que Yahoo les type `CRYPTOCURRENCY`
    (place `CCC`). Le tiret ne se teste PAS : `BRK-B` est une vraie action
    NYSE. C'est le type de la source qui désigne le jeton.
    """
    if "." in symbol or "=" in symbol:
        return False
    return (quote_type or "").upper() != "CRYPTOCURRENCY"


def shape_ranked_companies(df: Any, kind: str) -> list[dict[str, Any]]:
    """`top_performing_companies` / `top_growth_companies` d'une industrie.

    `ytd return` et `growth estimate` sont des RATIOS chez Yahoo (mesuré :
    `5.846` pour Micron, soit +584,6 %), pas des pourcentages. Servis tels
    quels sous un nom qui dit `_ratio` — les multiplier par 100 en silence
    serait décider d'une unité à la place de la source.
    """
    out: list[dict[str, Any]] = []
    for row in _records(df):
        symbol = _s(row.get("symbol"))
        if symbol is None:
            continue
        item: dict[str, Any] = {
            "symbol": symbol,
            "name": _s(_col(row, "name")),
            "ytd_return_ratio": _f(_col(row, "ytd return")),
        }
        if kind == "performing":
            item["last_price"] = _f(_col(row, "last price"))
            # Objectif d'analyste relayé, jamais transformé en potentiel.
            item["analyst_target_price"] = _f(_col(row, "target price"))
        else:
            item["growth_estimate_ratio"] = _f(_col(row, "growth estimate"))
        out.append(item)
    return out


def shape_search_quotes(quotes: list[dict[str, Any]]) -> dict[str, Any]:
    """Résultats `yf.Search` → cotations groupées PAR SOCIÉTÉ.

    Le groupement est la décision de fond. Une recherche « Rio Tinto » rend
    cinq lignes qui sont la MÊME société sur cinq places ; les rendre à plat
    laisse l'appelant croire à cinq candidats et prendre le premier, c'est-à-
    dire l'ADR (cf. le biais mesuré dans le docstring du module).

    Le regroupement se fait sur `(nom normalisé, secteur, industrie)` — Yahoo
    ne donne aucun identifiant d'émetteur. C'est une HEURISTIQUE et elle est
    nommée (`grouping`) : deux sociétés homonymes du même secteur seraient
    fusionnées à tort. Le contre-exemple mesuré est rassurant :
    « Banco Santander » rend `SAN` (Espagne), `BSBR` (Brésil) et `BSAC`
    (Chili), qui portent trois noms différents et restent donc séparés.
    """
    groups: dict[tuple, dict[str, Any]] = {}
    order: list[tuple] = []
    for q in quotes:
        symbol = _s(q.get("symbol"))
        if symbol is None:
            continue
        name = _s(q.get("longname")) or _s(q.get("shortname"))
        quote_type = _s(q.get("quoteType"))
        sector = _s(q.get("sector"))
        industry = _s(q.get("industry"))
        key = ((name or symbol).strip().lower(), sector or "", industry or "")
        if key not in groups:
            groups[key] = {
                "name": name,
                "sector": sector,
                "industry": industry,
                "quote_type": quote_type,
                "listings": [],
            }
            order.append(key)
        groups[key]["listings"].append(
            {
                "symbol": symbol,
                "name": name,
                "exchange_code": _s(q.get("exchange")),
                "exchange": _s(q.get("exchDisp")),
                "quote_type": quote_type,
                # `is_us_listing` est une PROPRIÉTÉ de la ligne, pas un
                # conseil : c'est ce qui permet à l'appelant de choisir sa
                # place au lieu de prendre le premier rang de Yahoo.
                "is_us_listing": _is_us_listing(symbol, quote_type),
                # L'ISIN n'est jamais servi : mesuré faux hors US.
                "isin": None,
                "isin_unavailable_reason": "yfinance_isin_is_unreliable",
            }
        )
    return {
        "matches": [groups[k] for k in order],
        "n_matches": len(order),
        "n_listings": sum(len(groups[k]["listings"]) for k in order),
        "grouping": "name_sector_industry_heuristic",
    }


def shape_lookup(df: Any) -> list[dict[str, Any]]:
    """`yf.Lookup` → cotations par PRÉFIXE de symbole, SANS LES PRIX.

    Mesuré : les colonnes rendues sont `exchange`, `fulldayChange`,
    `fulldayChangePercent`, `fulldayPrice`, `industryLink`, `industryName`,
    `quoteType`, `rank`, `regularMarketChange`, `regularMarketPercentChange`,
    `regularMarketPrice`, `shortName`.

    **Les cinq champs de prix sont RETIRÉS.** C'est la règle du dépôt, écrite
    pour `/summary` qui a servi les clôtures du 14/08 le 20/08 : « un prix ne
    se cache pas sous `profile` ». Une résolution de symbole se cache des
    heures ; un prix vit soixante secondes. Les garder obligerait à cacher la
    résolution une minute, c'est-à-dire à ne pas la cacher. `/ticker/{s}/quote`
    sert le prix, daté, sous le bon TTL.

    À savoir : le résultat est un classement par PRÉFIXE, pas par pertinence.
    Mesuré, `RIO` rend `RIOT` (Riot Platforms, sans rapport) au deuxième rang
    et `005930` rend une CRYPTOMONNAIE au second. `quote_type` permet de
    filtrer ; il n'est jamais filtré d'office.
    """
    out: list[dict[str, Any]] = []
    for row in _records(df):
        symbol = _s(row.get("symbol"))
        if symbol is None:
            continue
        out.append(
            {
                "symbol": symbol,
                "name": _s(_col(row, "shortName")),
                "exchange_code": _s(_col(row, "exchange")),
                "quote_type": _s(_col(row, "quoteType")),
                "sector_name": _s(_col(row, "industryName")),
                "is_us_listing": _is_us_listing(
                    symbol, _s(_col(row, "quoteType"))
                ),
                "isin": None,
                "isin_unavailable_reason": "yfinance_isin_is_unreliable",
            }
        )
    return out


def _mover_moment(q: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    """(instant UTC, date de séance à la place, raison d'une date absente).

    D130 : la date se lit au fuseau de la PLACE (`exchangeTimezoneName`),
    jamais à l'horloge du serveur ; mesuré le lundi 2026-12-07 avant
    l'ouverture, 400 lignes sur 400 portent instant et fuseau, toutes datées du
    vendredi 04/12 (`docs/phase0/mouvements-seance.md`).
    """
    ts = q.get("regularMarketTime")
    if isinstance(ts, bool) or not isinstance(ts, (int, float)) or not math.isfinite(ts):
        return None, None, "source_time_missing"
    moment = datetime.fromtimestamp(ts, timezone.utc)
    quoted_at = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    tz = _s(q.get("exchangeTimezoneName"))
    if tz is None:
        return quoted_at, None, "exchange_timezone_missing"
    try:
        local = moment.astimezone(ZoneInfo(tz))
    except (ZoneInfoNotFoundError, ValueError):
        return quoted_at, None, "exchange_timezone_unknown"
    return quoted_at, local.date().isoformat(), None


def movers_sessions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Les dates de séance d'un écran, avec leur nombre de lignes.

    Plusieurs dates se servent toutes : dans les minutes qui suivent
    l'ouverture, un écran peut mêler la veille et le jour.
    """
    counts = Counter(r["session_date"] for r in rows if r.get("session_date"))
    return [{"date": d, "rows": n} for d, n in sorted(counts.items())]


def shape_movers(quotes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Un écran prédéfini → lignes réduites aux quatorze champs utiles.

    Mesuré : Yahoo rend **77 à 94 champs par ligne** selon l'écran, dont des
    objets de mise en forme. Relayer le brut pousserait un écran de 50 lignes
    au-delà du plafond MCP de 200 Ko pour rien.
    """
    out: list[dict[str, Any]] = []
    for q in quotes:
        symbol = _s(q.get("symbol"))
        if symbol is None:
            continue
        quoted_at, session_date, missing = _mover_moment(q)
        out.append(
            {
                "symbol": symbol,
                "name": _s(q.get("shortName")) or _s(q.get("longName")),
                "exchange": _s(q.get("fullExchangeName")),
                "currency": _s(q.get("currency")),
                "quote_type": _s(q.get("quoteType")),
                "price": _f(q.get("regularMarketPrice")),
                "change_percent": _f(q.get("regularMarketChangePercent")),
                "volume": _int(q.get("regularMarketVolume")),
                "average_volume_3m": _int(q.get("averageDailyVolume3Month")),
                "market_cap_usd": _f(q.get("marketCap")),
                "quoted_at": quoted_at,
                "market_state": _s(q.get("marketState")),
                "session_date": session_date,
                "session_date_missing_reason": missing,
            }
        )
    return out


class YahooDiscoveryService:
    """Accès réseau. yfinance est synchrone → tout passe par `to_thread`.

    Ce service **ne lève jamais** : `None` + `logger.warning`, comme FRED, la
    BCE, Finnhub, la CFTC, l'EIA et multpl. Une API interne sans contrat est
    précisément celle dont on ne veut pas qu'une panne remonte en 500.
    """

    def __init__(self, cache: Cache) -> None:
        self.cache = cache
        self._session = None

    def _get_session(self):
        """Session `curl_cffi`, comme `YFinanceService` — même raison.

        Construite paresseusement : le boot ne doit rien payer pour un service
        que la plupart des requêtes n'appellent pas.
        """
        if self._session is None:
            # D308 : la session mesurée, sinon elle remplace celle du service
            # dans le singleton de yfinance, budget et drapeau d'abandon compris.
            from app.services.yfinance_service import session_yahoo

            self._session = session_yahoo("chrome")
        return self._session

    async def close(self) -> None:
        session = self._session
        self._session = None
        if session is not None:
            try:
                await asyncio.to_thread(session.close)
            except Exception as e:  # noqa: BLE001
                logger.debug("Fermeture de session yahoo_discovery : %s", e)

    # --- Secteurs -----------------------------------------------------------

    def _fetch_sector_sync(self, key: str) -> dict[str, Any] | None:
        import yfinance as yf

        sector = yf.Sector(key, session=self._get_session())
        overview = sector.overview
        if not overview:
            # Clé inconnue : yfinance journalise huit 404 puis rend `None`.
            # Ce n'est pas une panne, c'est une clé qui n'existe pas.
            return None
        weight = _f(overview.get("market_weight"))
        return {
            "key": key,
            "name": _s(sector.name),
            "yahoo_index_symbol": _s(sector.symbol),
            "overview": shape_overview(overview),
            # Le secteur etait deja juste : la colonne est une part du secteur
            # et `weight` est la part du secteur dans le MARCHE, donc le produit
            # est bien une part du marche. Seuls les noms deviennent explicites.
            "top_companies": shape_top_companies(
                sector.top_companies,
                weight,
                scope="sector",
                unavailable_reason="sector_market_weight_unavailable",
            ),
            "industries": shape_industries(sector.industries),
            "top_etfs": shape_funds(sector.top_etfs, "etf"),
            "top_mutual_funds": shape_funds(sector.top_mutual_funds, "mutual_fund"),
        }

    async def get_sector(self, key: str) -> dict[str, Any] | None:
        cache_key = Cache.build_key("yahoo_sector", DISCOVERY_CACHE_VERSION, key)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            out = await asyncio.to_thread(self._fetch_sector_sync, key)
        except Exception as e:  # noqa: BLE001 — ne lève jamais
            logger.warning("yf.Sector(%s) indisponible : %s", key, e)
            return None
        if out is None:
            return None
        await self.cache.set(cache_key, out, CACHE_TTL["yahoo_sectors"])
        return out

    def _fetch_sector_overview_sync(self, key: str) -> dict[str, Any] | None:
        import yfinance as yf

        sector = yf.Sector(key, session=self._get_session())
        overview = sector.overview
        if not overview:
            return None
        return {
            "key": key,
            "name": _s(sector.name),
            "yahoo_index_symbol": _s(sector.symbol),
            "overview": shape_overview(overview),
        }

    async def get_all_sectors(self) -> dict[str, Any]:
        """Les onze secteurs, `overview` seulement — onze appels, pas onze pages.

        `top_companies` et `industries` ne sont PAS chargés ici : ils coûtent
        le même appel mais porteraient la réponse à ~600 Ko pour une vue dont
        toute la valeur est la colonne de poids. `/markets/sectors/{key}` les
        sert quand on en veut un.
        """
        cache_key = Cache.build_key("yahoo_sectors_all", DISCOVERY_CACHE_VERSION)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return {"data": cached, "cached": True}

        sectors: list[dict[str, Any]] = []
        missing: list[str] = []
        for key in SECTOR_KEYS:
            try:
                one = await asyncio.to_thread(self._fetch_sector_overview_sync, key)
            except Exception as e:  # noqa: BLE001
                logger.warning("yf.Sector(%s) indisponible : %s", key, e)
                one = None
            if one is None:
                missing.append(key)
                continue
            sectors.append(one)

        if not sectors:
            return {"data": None, "cached": False}

        sectors.sort(
            key=lambda s: -((s["overview"] or {}).get("market_weight") or 0)
        )
        weights = [
            (s["overview"] or {}).get("market_weight")
            for s in sectors
            if (s["overview"] or {}).get("market_weight") is not None
        ]
        payload = {
            "sectors": sectors,
            "n": len(sectors),
            # Un contrôle d'intégrité gratuit : mesuré à 1,000000013 sur les
            # onze. Une somme qui s'éloigne de 1 dit qu'un secteur manque.
            "weights_sum": round(sum(weights), 9) if weights else None,
            "weight_basis": "share_of_covered_us_equity_market_cap",
            "missing_sectors": missing,
        }
        if missing:
            # Une vue incomplète n'est PAS cachée : la somme des poids serait
            # fausse pendant tout le TTL, et c'est justement le contrôle qui
            # doit rester juste.
            return {"data": payload, "cached": False}
        await self.cache.set(cache_key, payload, CACHE_TTL["yahoo_sectors"])
        return {"data": payload, "cached": False}

    # --- Industries ---------------------------------------------------------

    def _fetch_industry_sync(self, key: str) -> dict[str, Any] | None:
        import yfinance as yf

        industry = yf.Industry(key, session=self._get_session())
        overview = industry.overview
        if not overview:
            return None
        # D276 — `overview["market_weight"]` d'une INDUSTRIE est une part de son
        # SECTEUR, pas du marche. Mesure du 2026-12-25 : il est EGAL AU BIT PRES
        # a la ligne de l'industrie dans la table `industries` de son secteur
        # (3 industries, ecart 0,00e+00), laquelle somme a 1,0 sur le secteur.
        # Le meme champ vaut une part du MARCHE sur un secteur. Il est donc
        # SERVI SOUS SON VRAI NOM ici, et le poids de marche de l'industrie ne
        # peut pas etre calcule dans ce fetch : il manque le poids du secteur,
        # qui demande un second appel. `get_industry` le pose.
        weight_in_sector = _f(overview.get("market_weight"))
        return {
            "key": key,
            "name": _s(industry.name),
            "sector_key": _s(industry.sector_key),
            "sector_name": _s(industry.sector_name),
            "yahoo_index_symbol": _s(industry.symbol),
            "weight_in_sector": weight_in_sector,
            "weight_in_sector_basis": "share_of_sector_market_cap",
            "weight_in_market": None,
            "weight_in_market_basis": None,
            "weight_in_market_unavailable_reason": "sector_weight_not_yet_read",
            "overview": shape_overview(overview),
            "top_companies": shape_top_companies(
                industry.top_companies,
                None,
                scope="industry",
                unavailable_reason="sector_weight_not_yet_read",
            ),
            "top_performing_companies": shape_ranked_companies(
                industry.top_performing_companies, "performing"
            ),
            "top_growth_companies": shape_ranked_companies(
                industry.top_growth_companies, "growth"
            ),
        }

    async def get_industry(self, key: str) -> dict[str, Any] | None:
        cache_key = Cache.build_key("yahoo_industry", DISCOVERY_CACHE_VERSION, key)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            out = await asyncio.to_thread(self._fetch_industry_sync, key)
        except Exception as e:  # noqa: BLE001
            logger.warning("yf.Industry(%s) indisponible : %s", key, e)
            return None
        if out is None:
            return None
        out = await self._poser_le_poids_de_marche(out)
        await self.cache.set(cache_key, out, CACHE_TTL["yahoo_sectors"])
        return out

    async def _poser_le_poids_de_marche(self, out: dict[str, Any]) -> dict[str, Any]:
        """D276 — ferme la chaîne industrie → secteur → marché.

        Il faut DEUX facteurs pour aller d'une part d'industrie à une part de
        marché, et `yf.Industry` n'en publie qu'un. Le second est lu chez le
        secteur, **par `get_sector`, donc par son cache** (TTL `yahoo_sectors`,
        même durée que celui de l'industrie) : sur un secteur déjà consulté,
        aucun appel sortant de plus.

        Secteur muet ⇒ `weight_in_market` reste `null` avec sa raison, et le
        reste de la page vit. Un poids de marché faux serait pire qu'absent :
        celui qui était servi l'était jusqu'à 50 fois trop grand.
        """
        cle_secteur = out.get("sector_key")
        poids_industrie = out.get("weight_in_sector")
        secteur = await self.get_sector(cle_secteur) if cle_secteur else None
        poids_secteur = ((secteur or {}).get("overview") or {}).get("market_weight")
        if poids_industrie is None or poids_secteur is None:
            raison = (
                "industry_weight_in_sector_unavailable"
                if poids_industrie is None
                else "sector_market_weight_unavailable"
            )
            out["weight_in_market_unavailable_reason"] = raison
            out["top_companies"]["weight_in_market_unavailable_reason"] = raison
            return out
        facteur = poids_industrie * poids_secteur
        base = (
            "weight_in_industry x industry weight_in_sector x sector market_weight"
            " (calcule, non publie)"
        )
        out["weight_in_market"] = facteur
        out["weight_in_market_basis"] = (
            "industry weight_in_sector x sector market_weight (calcule, non publie)"
        )
        out["weight_in_market_unavailable_reason"] = None
        entreprises = out["top_companies"]
        for ligne in entreprises["companies"]:
            part = ligne.get("weight_in_industry")
            ligne["weight_in_market"] = None if part is None else part * facteur
        entreprises["weight_in_market_basis"] = base
        entreprises["weight_in_market_unavailable_reason"] = None
        return out

    # --- Recherche ----------------------------------------------------------

    def _search_sync(self, query: str, max_results: int) -> dict[str, Any]:
        import yfinance as yf

        search = yf.Search(
            query,
            max_results=max_results,
            news_count=0,
            lists_count=0,
            include_research=False,
            enable_fuzzy_query=False,
            session=self._get_session(),
            raise_errors=False,
        )
        return shape_search_quotes(search.quotes or [])

    def _lookup_sync(self, query: str, count: int) -> list[dict[str, Any]]:
        import yfinance as yf

        return shape_lookup(
            yf.Lookup(query, session=self._get_session(), raise_errors=False)
            .get_all(count=count)
        )

    async def search(
        self, query: str, max_results: int = 10, include_lookup: bool = True
    ) -> dict[str, Any] | None:
        """Recherche par nom, complétée par la recherche par préfixe de symbole.

        Les deux sont servies **séparées**, jamais fusionnées : elles ne
        répondent pas à la même question, et un tri commun devrait inventer un
        classement entre deux scores incomparables.
        """
        cache_key = Cache.build_key(
            "yahoo_search", DISCOVERY_CACHE_VERSION,
            f"{query}:{max_results}:{int(include_lookup)}",
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            by_name = await asyncio.to_thread(self._search_sync, query, max_results)
        except Exception as e:  # noqa: BLE001
            logger.warning("yf.Search(%s) indisponible : %s", query, e)
            return None

        by_symbol: list[dict[str, Any]] = []
        if include_lookup:
            try:
                by_symbol = await asyncio.to_thread(
                    self._lookup_sync, query, max_results
                )
            except Exception as e:  # noqa: BLE001
                # Un `Lookup` muet ne fait pas tomber la recherche par nom :
                # c'est la moitié la plus utile des deux.
                logger.warning("yf.Lookup(%s) indisponible : %s", query, e)

        payload = {
            "query": query,
            "by_name": by_name,
            "by_symbol": by_symbol,
            "n_by_symbol": len(by_symbol),
        }
        await self.cache.set(cache_key, payload, CACHE_TTL["symbol_search"])
        return payload

    # --- Consultés aussi (R37-1) ---------------------------------------------

    def _also_viewed_sync(self, symbol: str) -> tuple[int, Any]:
        resp = self._get_session().get(also_viewed.URL.format(symbol), timeout=20)
        try:
            body = resp.json()
        except ValueError:
            body = None
        return resp.status_code, body

    async def also_viewed(self, symbol: str) -> dict[str, Any] | None:
        """`{"kind", "symbols", "read_at"}` ; `None` sur panne ou forme inattendue.

        Lecture directe, sans cookie ni `crumb` : 18 lectures sur 18 en 200
        ainsi (Phase 0, C1). Un symbole inconnu est caché lui aussi, une heure :
        c'est une réponse de Yahoo, pas une panne.
        """
        symbol = symbol.upper()
        cache_key = Cache.build_key("yahoo_also_viewed", DISCOVERY_CACHE_VERSION, symbol)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            status, body = await asyncio.to_thread(self._also_viewed_sync, symbol)
        except Exception as e:  # noqa: BLE001 — ne lève jamais
            logger.warning("recommendationsbysymbol(%s) indisponible : %s", symbol, e)
            return None
        if status != 200:
            logger.warning("recommendationsbysymbol(%s) HTTP %s", symbol, status)
            return None
        parsed = also_viewed.parse(symbol, body)
        if parsed is None:
            logger.warning("recommendationsbysymbol(%s) forme inattendue", symbol)
            return None
        parsed["read_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        await self.cache.set(cache_key, parsed, CACHE_TTL["yahoo_also_viewed"])
        return parsed

    # --- Mouvements du jour -------------------------------------------------

    def _screen_sync(self, screen: str, count: int) -> dict[str, Any]:
        import yfinance as yf

        raw = yf.screen(screen, count=count, session=self._get_session())
        quotes = (raw or {}).get("quotes") or []
        rows = shape_movers(quotes)
        return {
            "screen": screen,
            "filters": SCREEN_FILTERS.get(screen, {}),
            "matches_total": (raw or {}).get("total"),
            # Heure de LECTURE de la source : c'est elle que le cache de 15 min
            # sert, pas l'heure de la requête.
            "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "sessions": movers_sessions(rows),
            "rows_without_session_date": sum(1 for r in rows if not r["session_date"]),
            "quotes": rows,
        }

    async def get_movers(self, screen: str, count: int = 25) -> dict[str, Any] | None:
        cache_key = Cache.build_key(
            "yahoo_movers", MOVERS_CACHE_VERSION, f"{screen}:{count}"
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            out = await asyncio.to_thread(self._screen_sync, screen, count)
        except Exception as e:  # noqa: BLE001
            logger.warning("yf.screen(%s) indisponible : %s", screen, e)
            return None
        if not out.get("quotes"):
            # Un écran vide n'est pas caché : hors séance il se remplit.
            return out
        await self.cache.set(cache_key, out, CACHE_TTL["yahoo_movers"])
        return out
