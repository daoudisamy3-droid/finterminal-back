"""Service yfinance (wrapper async).

yfinance est synchrone : on délègue chaque appel à un thread via asyncio.to_thread.
Toutes les exceptions yfinance sont traduites en exceptions custom.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import re
import threading
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable
from urllib.parse import quote
from zoneinfo import ZoneInfo

import yfinance as yf
from curl_cffi import requests as curl_requests

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    YAHOO_CALL_CEILING_SECONDS,
    YAHOO_RATE_BURST,
    YAHOO_RATE_LIMIT_PER_SEC,
)
from app.services.rate_limiter import RateLimiter
from app.exceptions import (
    HistoryTruncatedError,
    NotAFundError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services import (
    closing_quote,
    exchange_sessions,
    markets_enrichment,
    truncated_history,
    yf_fundamentals,
    yf_ttm,
)
from app.services.benchmark_composition import FUND_PROBE_ATTRIBUTE
from app.services.ohlcv_intervals import (
    BUCKET_RULES,
    INTRADAY_BUCKET_MINUTES,
    REBUILT_INTERVALS,
    add_missing_last_candle,
    aggregate_records,
    correct_holiday_opens,
    correct_missing_prices,
    sessions_window_start,
)
# `last_closed_session_date` est une fonction d'HORLOGE, sans dépendance au
# reste du module risque. L'import est à sens UNIQUE et mesuré : `risk` ne
# charge pas `yfinance_service`, ni directement ni transitivement, donc aucun
# cycle. Elle est importée et non recopiée — deux horloges qui dériveraient
# feraient dériver la clé de cache de la série et l'`as_of` qui la borne.
from app.services.risk import last_closed_session_date
from app.services.total_return import is_minor_unit_currency, rebuild_adjusted_records

logger = logging.getLogger(__name__)

#: Le format de l'empreinte de seau dans la clé. Il RÉALISE la période annoncée
#: par `INTRADAY_KEY_ROTATION_MINUTES`, qui vit dans `ohlcv_intervals` parce que
#: c'est le VERDICT de la bougie en cours qui en dépend : une entrée rangée sous
#: `…THH` ne peut pas être plus fraîche que `HH:00`, et le bloc ne déclare une
#: barre finale que si son seau est fermé AVANT ce plancher.
#:
#: Tout changement ici change la période réelle, donc rend faux à la fois le TTL
#: ci-dessous ET le plancher du verdict. Un test compare les deux sur la clé
#: réellement construite, pas sur la constante.
_INTRADAY_BUCKET_STAMP = "%Y-%m-%dT%H"

#: Clé de `CACHE_TTL` des intervalles intraday. **Une seule pour `1h` et `4h`**,
#: et sa valeur est la période de ROTATION de la clé, pas la durée du seau : la
#: clé tourne à l'heure pour les deux, donc un TTL de 4 h sur `4h` ne serait
#: jamais atteint — un réglage mort qui se lirait comme une garantie. Ce n'est
#: pas le TTL qui protège la justesse ici, c'est la clé (#163 transposé).
_INTRADAY_TTL_KEY = "ohlcv_intraday_bucket"

# Profondeur de `get_earnings_dates` : 40 trimestres demandes (10 ans), mesure
# docs/phase0/surprises-profondeur.md.
EARNINGS_DATES_LIMIT = 40

# Recherche Yahoo des actualités hors US (R46-1) : l'adresse, le nombre et les
# champs de la lecture mesurée en R46-0b (`docs/phase0/actualites-hors-us-nom-long.md`),
# plus `link`, que la mesure ne figeait pas et que la route sert.
NEWS_SEARCH_URL = "https://query2.finance.yahoo.com/v1/finance/search"
NEWS_SEARCH_COUNT = 50
NEWS_SEARCH_FIELDS = ("uuid", "providerPublishTime", "publisher", "title", "type", "relatedTickers", "link")

# La réponse brute des graphiques de Yahoo, que yfinance lit aussi. Elle seule
# porte l'instant d'une division en mensuel (D137). La profondeur est celle de
# `period="max"` chez yfinance.
CHART_URL = "https://query2.finance.yahoo.com/v8/finance/chart/{}"
CHART_MAX_SECONDS = 3122064000

# La cotation `v7`, celle que `.info` lit parmi trois requêtes (D296-a1). Elle
# exige le jeton (`crumb`) d'yfinance, d'où une lecture par `ticker._data` et
# non par `self.session.get` comme `CHART_URL`.
YAHOO_V7_QUOTE_URL = "https://query1.finance.yahoo.com/v7/finance/quote"

_HISTORY_TTL_KEY: dict[str, str] = {
    interval: _INTRADAY_TTL_KEY for interval in INTRADAY_BUCKET_MINUTES
}

# `Response.raise_for_status` de curl_cffi : `HTTP Error {code}: {raison}`.
# Ancré sur trois chiffres pour ne pas capturer un nombre qui traînerait dans
# un message — et confronté au type de l'exception, cf. `_http_status`.
_HTTP_STATUS_RE = re.compile(r"HTTP Error (\d{3})")


def _stringify_keys(obj: Any) -> Any:
    """Convertit récursivement les clés non-str (Timestamp...) en str."""
    if isinstance(obj, dict):
        return {str(k): _stringify_keys(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_stringify_keys(v) for v in obj]
    return obj


def _top_holdings_records(df: Any) -> list[dict[str, Any]]:
    """`top_holdings` (DataFrame 10×2) → `[{symbol, name, weight}]`.

    L'index porte les SYMBOLES Yahoo, suffixe de place compris (`ASML.AS`
    mesuré) — ce ne sont pas des identifiants d'émetteur. L'ordre amont est
    décroissant et il est conservé : retrier ici ferait mentir
    `weight_covered`, qui décrit les PREMIÈRES lignes du fonds.
    """
    if df is None:
        return []
    try:
        if df.empty:
            return []
        out: list[dict[str, Any]] = []
        for symbol, row in df.iterrows():
            out.append(
                {
                    "symbol": str(symbol),
                    "name": row.get("Name"),
                    "weight": row.get("Holding Percent"),
                }
            )
        return out
    except Exception:
        logger.exception("top_holdings illisible")
        return []


def _fund_operation(df: Any, symbol: str, row_label: str) -> Any:
    """Une ligne de `fund_operations`, dans la colonne DU FONDS.

    La colonne est nommée d'après le symbole (`ISDW.L` mesuré) ; la seconde,
    `Category Average`, n'est JAMAIS lue — elle est `null` sur 2 des 3 lignes
    et répète exactement la valeur du fonds sur la troisième (`Total Net
    Assets`, 220805.7 des deux côtés), ce qui en fait un artefact et non une
    moyenne. Lire la colonne par son nom plutôt que par sa position est ce qui
    garantit qu'on ne servira jamais l'une pour l'autre.
    """
    if df is None:
        return None
    try:
        if df.empty or row_label not in df.index:
            return None
        column = symbol if symbol in df.columns else df.columns[0]
        if column == "Category Average":
            return None
        return df.loc[row_label, column]
    except Exception:
        logger.exception("fund_operations illisible (ligne=%s)", row_label)
        return None


def _df_to_records(df: Any) -> list[dict[str, Any]]:
    """DataFrame → list[dict] avec dates en isoformat."""
    if df is None:
        return []
    try:
        if hasattr(df, "empty") and df.empty:
            return []
        records = df.reset_index().to_dict("records")
        cleaned: list[dict[str, Any]] = []
        for rec in records:
            cleaned_rec: dict[str, Any] = {}
            for k, v in rec.items():
                key = str(k)
                if hasattr(v, "isoformat"):
                    cleaned_rec[key] = v.isoformat()
                else:
                    cleaned_rec[key] = v
            cleaned.append(cleaned_rec)
        return cleaned
    except Exception as e:
        logger.debug("DataFrame conversion error : %s", e)
        return []


def last_row_is_closed(rows: list[dict[str, Any]], session: date) -> bool:
    """La dernière ligne d'une série quotidienne est-elle une séance close ?

    Close = datée au plus tard de `session` (la séance de la clé de cache) ET
    portant une clôture. Mesuré à D54 : le 26/11/2026, la série lue juste après
    la rotation ne portait pas la clôture européenne du jour, et l'entrée l'a
    servie 24 h ; le 2026-12-01 pendant XETRA, Yahoo servait la séance en cours
    en valeur partielle, donc datée après la séance de la clé. Les deux cas
    rendent `False`, et l'appelant garde alors l'entrée dix minutes au lieu de
    24 h. Une date illisible rend `False` aussi : relire coûte un fetch, garder
    une série douteuse coûte une journée.
    """
    if not rows:
        return False
    last = rows[-1]
    close = last.get("Close")
    if close is None or close != close:
        return False
    try:
        day = date.fromisoformat(str(last.get("Date"))[:10])
    except ValueError:
        return False
    return day <= session


def _statement_ttl_key(payload: Any) -> str:
    """TTL d'un relevé Yahoo : sept jours s'il porte des comptes, 10 min sinon.

    D251 (F67). `_df_to_dict` rend `{}` dans TROIS cas que rien ne distingue :
    relevé vide, relevé illisible, relevé absent. Mesuré — les trois sont
    indiscernables — et le dict vide était écrit sous `fundamentals`, donc
    **gardé SEPT JOURS comme « cet émetteur ne publie pas de comptes »**. Une
    coupure passagère de la source devenait une absence de comptes pour une
    semaine, sur l'écran des fondamentaux.

    `input_unavailable` (600 s) existait déjà et porte exactement ce sens :
    l'entrée n'est pas une mesure, c'est une entrée manquante. Dix minutes
    suffisent à amortir une rafale d'appels sans figer une panne.

    Ce que ce correctif ne fait PAS, et c'est délibéré : il ne distingue
    toujours pas le vide de l'illisible. Les séparer demanderait de faire
    remonter une sentinelle à travers `_get_or_fetch`, donc de changer ce qui
    est SERVI — et le protocole de D251 l'interdit : un correctif de cache a
    le droit de refuser d'écrire, jamais de changer la réponse. Le TTL court
    referme le dommage des deux cas à la fois.
    """
    return "fundamentals" if payload else "input_unavailable"


def _df_to_dict(df: Any) -> dict[str, Any]:
    """DataFrame → dict (orient='index') avec dates stringifiées."""
    if df is None:
        return {}
    try:
        if hasattr(df, "empty") and df.empty:
            return {}
        d = df.to_dict(orient="index")
        return _stringify_keys(d)
    except Exception as e:
        logger.debug("DataFrame to_dict error : %s", e)
        return {}


def _native(value: Any) -> Any:
    """Scalaire numpy -> scalaire Python ; `NaN` -> `None`.

    Même garde que `scripts/snapshot_estimates._native` : `frame.loc[...]`
    rend des `numpy.int64` / `numpy.float64` que `json` refuse — et un payload
    qui ne se sérialise pas ne se met pas en cache.
    """
    if value is None:
        return None
    if hasattr(value, "item"):
        try:
            value = value.item()
        except (AttributeError, ValueError):
            return None
    if isinstance(value, float) and value != value:
        return None
    return value


def _iso_or_native(value: Any) -> Any:
    """Une date -> ISO ; tout le reste -> scalaire Python.

    `Ticker.calendar` rend des `datetime.date` NUS (pas des `Timestamp`), que
    `json` refuse : un payload qui ne se sérialise pas ne se met pas en cache,
    et l'échec apparaîtrait au `set`, après l'appel réseau, donc à chaque fois.
    """
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return _native(value)


def _calendar_to_dict(calendar: Any) -> dict[str, Any]:
    """`Ticker.calendar` -> dict sérialisable, dates en ISO, listes préservées.

    `Earnings Date` est une LISTE de dates (parfois vide) : elle reste une
    liste. L'aplatir en scalaire perdrait les publications multiples et
    transformerait `[]` — une réponse — en `None`, une absence.

    `calendar` peut rendre `None` : la garde est ici, en un seul endroit.
    """
    if not isinstance(calendar, dict):
        return {}
    out: dict[str, Any] = {}
    for key, value in calendar.items():
        if isinstance(value, (list, tuple)):
            out[str(key)] = [_iso_or_native(v) for v in value]
        else:
            out[str(key)] = _iso_or_native(value)
    return out


def _frame_by_period(frame: Any) -> dict[str, dict[str, Any]]:
    """DataFrame indexé par période (`0q`, `+1y`, `LTG`…) -> `{période: {col: val}}`.

    L'ordre des périodes est celui de la source. Les `NaN` deviennent `None`
    ici, à la frontière : la logique pure de `normalize` ne connaît pas pandas.
    """
    out: dict[str, dict[str, Any]] = {}
    if frame is None or getattr(frame, "empty", True):
        return out
    for label in frame.index:
        out[str(label)] = {
            str(column): _native(frame.loc[label, column]) for column in frame.columns
        }
    return out


def _trend_end_dates(ticker: Any) -> dict[str, str | None]:
    """`endDate` brut de chaque période de `earningsTrend`, ou `{}`.

    **Lecture d'un attribut PRIVÉ de yfinance** (`Ticker._analysis.
    _earnings_trend`), et c'est assumé : `_get_periodic_df` jette ce champ,
    alors qu'il est la seule preuve, fournie par la source elle-même, de
    l'exercice qu'une étiquette relative (`0y`) désigne. Mesuré le 2026-09-16 :
    AAPL `0y` -> `2026-09-30` pour un `nextFiscalYearEnd` au `2026-09-27`.

    Aucun appel réseau : le brut est déjà en mémoire après l'accès à
    `earnings_estimate`. Attribut absent ou de forme inattendue (montée de
    version) -> `{}`, et l'appelant retombe sur la seule règle
    `nextFiscalYearEnd`, celle du snapshot quotidien.
    """
    try:
        trend = ticker._analysis._earnings_trend  # noqa: SLF001
    except AttributeError:
        return {}
    if not isinstance(trend, list):
        return {}
    out: dict[str, str | None] = {}
    for item in trend:
        if isinstance(item, dict) and item.get("period"):
            end = item.get("endDate")
            out[str(item["period"])] = end if isinstance(end, str) else None
    return out


def _trend_currencies(ticker: Any) -> dict[str, dict[str, str | None]]:
    """`{période: {earnings, revenue}}` : la devise que Yahoo donne au CONSENSUS.

    Lue dans le même brut privé que `_trend_end_dates`
    (`earningsEstimate.earningsCurrency`, `revenueEstimate.revenueCurrency`).
    Distincte de `info.financialCurrency`, celle des COMPTES : mesuré le
    2026-12-20 (D225-0) sur 16 titres, VALE3.SA a des comptes en BRL et un
    consensus en USD, INFY.NS l'inverse, TSM un BPA en USD pour des comptes en
    TWD. Attribut absent ou de forme inattendue -> `{}`, jamais une devise
    reprise des comptes.
    """
    try:
        trend = ticker._analysis._earnings_trend  # noqa: SLF001
    except AttributeError:
        return {}
    if not isinstance(trend, list):
        return {}
    out: dict[str, dict[str, str | None]] = {}
    for item in trend:
        if isinstance(item, dict) and item.get("period"):
            earnings = (item.get("earningsEstimate") or {}).get("earningsCurrency")
            revenue = (item.get("revenueEstimate") or {}).get("revenueCurrency")
            out[str(item["period"])] = {
                "earnings": earnings if isinstance(earnings, str) and earnings else None,
                "revenue": revenue if isinstance(revenue, str) and revenue else None,
            }
    return out


def _eps_bases(ticker: Any) -> dict[str, dict[str, Any]]:
    """`{période: {base, estimate, currency}}` d'`earnings_estimate`.

    Aucun appel réseau après `growth_estimates` (0 requête ajoutée sur 11
    titres, D100). La devise n'est pas une colonne du tableau : elle se lit
    dans le même brut privé que `_trend_end_dates`, `None` quand il manque.
    """
    frame = _frame_by_period(ticker.earnings_estimate)
    try:
        trend = ticker._analysis._earnings_trend  # noqa: SLF001
    except AttributeError:
        trend = None
    currencies = {
        str(item["period"]): (item.get("earningsEstimate") or {}).get("earningsCurrency")
        for item in (trend if isinstance(trend, list) else [])
        if isinstance(item, dict) and item.get("period")
    }
    return {
        label: {
            "base": row.get("yearAgoEps"),
            "estimate": row.get("avg"),
            "currency": currencies.get(label) or None,
        }
        for label, row in frame.items()
    }


# D252 (F36) — LE BUDGET DE DÉBIT YAHOO EST POSÉ SUR LA SESSION, PAS SUR
# NOS MÉTHODES, et c'est la mesure qui l'impose.
#
# Mesuré le 2026-12-26 : **UN de nos appels émet de UNE à QUATRE requêtes
# HTTP**, sur deux hôtes, avec un échange de jeton que `yfinance` déclenche
# seul (`/v1/test/getcrumb`). `get_quote_snapshot` en émet quatre,
# `get_history` deux — la même adresse deux fois — et `get_financials` une.
# Un limiteur posé sur nos méthodes aurait donc compté un là où le trafic
# vaut quatre : il aurait rassuré sans borner.
#
# La première mesure avait d'ailleurs compté **ZÉRO** requête sur trois
# appels qui ont pourtant répondu, parce qu'elle n'instrumentait que
# `session.request` quand `yfinance` passe par `get`. Un faux zéro, et la
# raison de couvrir les trois verbes ici.
YAHOO_LIMITER = RateLimiter(YAHOO_RATE_LIMIT_PER_SEC, YAHOO_RATE_BURST)


# D304-3b — LE DRAPEAU D'ABANDON d'un appel plafonné. `asyncio.to_thread`
# recopie le contexte dans le fil, donc la session lit le drapeau de SON appel.
# Mesuré par D304-3 (m1) : `wait_for` expiré rend la réponse et garde le fil,
# 4 fonctions sur 4 encore en cours ; sous le verrou global de yfinance
# (`YfData._cookie_lock`), six appels d'1 s sortent en série jusqu'à 12,21 s
# (m3). Avec le drapeau lu avant chaque requête, le fil sort à 1,54 s au lieu
# de 4,07 s (m4) : un appel abandonné qui obtient le verrou lève sans émettre.
_ABANDON: contextvars.ContextVar[threading.Event | None] = contextvars.ContextVar(
    "yahoo_abandon", default=None
)


class AppelAbandonne(Exception):
    """Levée DANS le fil d'un appel dont le plafond a expiré ; personne ne la lit."""


def _verifier_abandon() -> None:
    drapeau = _ABANDON.get()
    if drapeau is not None and drapeau.is_set():
        raise AppelAbandonne()


class _SessionMesuree(curl_requests.Session):
    """Session `curl_cffi` dont CHAQUE requête émise consomme le budget.

    **Une SOUS-CLASSE, et pas un proxy, parce que `yfinance` vérifie le
    TYPE.** La première version enveloppait la session dans un objet
    délégant par `__getattr__` ; `yfinance` l'a refusée en clair :
    « Yahoo API requires curl_cffi session not <class '_SessionMesuree'> ».
    Un `isinstance` chez le consommateur interdit le duck typing, et aucune
    lecture du code appelant ne l'avait annoncé — c'est l'essai qui l'a dit.

    `yfinance` est synchrone et tourne sous `asyncio.to_thread` : le budget
    se prend par `acquire_sync`, qui bloque le thread appelant et jamais la
    boucle d'événements — exactement la porte des blocs edgartools.
    """

    def __init__(self, *args: Any, limiter: RateLimiter, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._fin_limiter = limiter

    def request(self, *args: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        """Le point de passage le plus bas de `curl_cffi`.

        Mesuré : `Session.get` ne délègue PAS à `self.request` sur cette
        version — instrumenter `request` seul comptait **zéro** requête sur
        trois appels qui ont pourtant répondu. Les deux portes sont donc
        couvertes, et le compte réel est vérifié par test plutôt que déduit.

        Le drapeau d'abandon (D304-3b) se lit AVANT le jeton, qui peut coûter
        60 s (m5), et APRÈS, avant d'émettre.
        """
        _verifier_abandon()
        self._fin_limiter.acquire_sync()
        _verifier_abandon()
        return super().request(*args, **kwargs)

    def get(self, *args: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        _verifier_abandon()
        self._fin_limiter.acquire_sync()
        _verifier_abandon()
        return super().get(*args, **kwargs)

    def post(self, *args: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        _verifier_abandon()
        self._fin_limiter.acquire_sync()
        _verifier_abandon()
        return super().post(*args, **kwargs)


def session_yahoo(impersonate: str) -> _SessionMesuree:
    """La session à passer à yfinance HORS de ce service (D308).

    `YfData` est un singleton et chaque `yf.Ticker(..., session=X)` remplace
    sa session pour tout le processus. Mesuré le 2026-12-31 (m7 de D304-3b) :
    après un `Ticker` de `fx.py` sur une `Session` ordinaire, même un `Ticker`
    du service créé AVANT émettait hors du budget (D252) et sans le drapeau
    d'abandon (D304-3b). Chaque module garde son empreinte navigateur.
    """
    return _SessionMesuree(impersonate=impersonate, limiter=YAHOO_LIMITER)


class YFinanceService:
    """Wrapper async pour yfinance."""

    # D304-3b : attribut de CLASSE, donc aussi porté par les instances que les
    # tests fabriquent par `__new__` ; un test le resserre sur son instance.
    call_ceiling_s: float = YAHOO_CALL_CEILING_SECONDS

    # Versions de forme des payloads analystes cachés. Elles entrent dans le
    # NAMESPACE (même convention qu'`earnings_dates_v2`) : changer la forme
    # stockée sans les incrémenter servirait l'ancienne jusqu'à expiration.
    #
    # `price_target` passe à v2 : le payload caché était un extrait de `.info`
    # à quatre clés, il devient `analyst_price_targets` (médiane comprise) plus
    # le compte d'analystes. Les entrées v1 meurent avec leur TTL de 7 jours.
    _PRICE_TARGET_CACHE_VERSION = "v2"
    # `analyst_estimates` passe à v2 : le payload porte `estimate_currencies`
    # (D225), sans quoi une entrée v1 servirait jusqu'à 12 h un consensus sans devise.
    _ANALYST_ESTIMATES_CACHE_VERSION = "v2"
    _ANALYST_ACTIONS_CACHE_VERSION = "v1"
    # Série ajustée des dividendes (`get_history(auto_adjust=True)`).
    # v2 : rendement total RECONSTRUIT sur les lignes cotées en sous-unité
    # (GBp, GBX, ZAc, ILA), cf. `total_return`. Contenu changé pour ces lignes,
    # forme inchangée : bump quand même, sinon l'entrée fausse vit 24 h.
    # L'absence de version (v1) était l'ancien `history_{period}_{interval}`.
    _ADJUSTED_HISTORY_CACHE_VERSION = "v2"
    _ENRICHED_QUOTE_CACHE_VERSION = "v1"
    _GROWTH_ESTIMATES_CACHE_VERSION = "v2"
    # Dates de `Ticker.calendar`. Famille neuve : elle expose sa version dès
    # l'écriture, comme l'invariant du dépôt l'exige.
    _CALENDAR_CACHE_VERSION = "v1"

    # Tickers Yahoo officiels pour les indices mondiaux.
    YAHOO_INDICES: dict[str, str] = {
        "SP500": "^GSPC",
        "NASDAQ": "^IXIC",
        "DOW": "^DJI",
        "RUSSELL2000": "^RUT",
        "VIX": "^VIX",
        "CAC40": "^FCHI",
        "DAX": "^GDAXI",
        "FTSE100": "^FTSE",
        "EURO_STOXX_50": "^STOXX50E",
        "NIKKEI": "^N225",
        "HANG_SENG": "^HSI",
        "KOSPI": "^KS11",
        "ASX200": "^AXJO",
    }

    # D209 : calendrier (`exchange_calendars`) des séances de chaque indice.
    # ^VIX cote quelques jours fériés de New York : ces lignes en plus ne
    # gênent pas, seule une séance absente est cherchée.
    INDEX_CALENDARS: dict[str, str] = {
        "^GSPC": "XNYS", "^IXIC": "XNYS", "^DJI": "XNYS", "^RUT": "XNYS", "^VIX": "XNYS",
        "^FCHI": "XPAR", "^GDAXI": "XETR", "^FTSE": "XLON", "^STOXX50E": "XETR",
        "^N225": "XTKS", "^HSI": "XHKG", "^KS11": "XKRX", "^AXJO": "XASX",
    }

    # Forex via yfinance (format SYMBOL=X).
    YAHOO_FOREX: dict[str, str] = {
        "EUR/USD": "EURUSD=X",
        "GBP/USD": "GBPUSD=X",
        "USD/JPY": "USDJPY=X",
        "USD/CHF": "USDCHF=X",
        "USD/CAD": "USDCAD=X",
        "AUD/USD": "AUDUSD=X",
        "NZD/USD": "NZDUSD=X",
        "EUR/GBP": "EURGBP=X",
        "EUR/JPY": "EURJPY=X",
        "EUR/CHF": "EURCHF=X",
    }

    # Commodities via yfinance futures (=F).
    YAHOO_COMMODITIES: dict[str, str] = {
        "GOLD": "GC=F",
        "SILVER": "SI=F",
        "WTI": "CL=F",
        "BRENT": "BZ=F",
        "NATGAS": "NG=F",
        "COPPER": "HG=F",
        "WHEAT": "ZW=F",
        "CORN": "ZC=F",
        "PLATINUM": "PL=F",
    }

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        # Injectable pour les tests ; en prod tout le monde partage
        # `YAHOO_LIMITER`, comme `SEC_LIMITER` côté SEC.
        self.limiter = limiter or YAHOO_LIMITER
        self.session = _SessionMesuree(
            impersonate="chrome124", limiter=self.limiter
        )

    async def close(self) -> None:
        """Ferme la session curl_cffi."""
        try:
            self.session.close()
        except Exception:
            pass

    @staticmethod
    def _http_status(e: Exception) -> int | None:
        """Remonte la chaîne d'exceptions et rend le code HTTP de curl_cffi.

        Pourquoi il faut creuser au lieu de lire `str(e)` : sur un symbole
        inconnu, yfinance **plante dans son propre gestionnaire d'erreur**.
        `_fetch` rattrape l'HTTPError puis fait `e.response.text` alors que
        `raise_for_status` n'attache jamais de `response` — d'où un
        `AttributeError("'NoneType' object has no attribute 'text'")` qui
        masque complètement la cause.

        Ce message est le MÊME pour 404, 500, 502, 503, 429 et 401 (mesuré).
        Le lire pour en déduire « ticker introuvable » transformerait chaque
        panne Yahoo en faux 404 — pire que le 503 qu'on corrige. Le code de
        statut, lui, ne survit que dans `__context__`, sous la forme
        `HTTP Error {code}: {raison}` produite par `Response.raise_for_status`
        de curl_cffi — une chaîne de la LIBRAIRIE, pas de Yahoo.

        On exige donc le type `curl_cffi HTTPError` en plus du motif : un
        message qui ressemblerait à un statut sans en être un ne passe pas.
        Chaîne non reconnue -> `None` -> l'ancien comportement s'applique.
        """
        node: BaseException | None = e
        seen: set[int] = set()
        for _ in range(10):
            if node is None or id(node) in seen:
                break
            seen.add(id(node))
            if isinstance(node, curl_requests.exceptions.HTTPError):
                found = _HTTP_STATUS_RE.search(str(node))
                if found:
                    return int(found.group(1))
            node = node.__context__ or node.__cause__
        return None

    @classmethod
    def _classify_error(cls, e: Exception) -> Exception:
        # Le statut HTTP d'abord : c'est une mesure, pas une heuristique de
        # sous-chaîne. Les tests de message ci-dessous restent en second.
        status = cls._http_status(e)
        if status == 404:
            # Yahoo répond 404 sur `quoteSummary/{symbole}` pour un symbole
            # qu'il ne connaît pas. Loggé en WARNING à dessein : si Yahoo
            # déplaçait un jour la route, TOUS les tickers tomberaient ici et
            # le flot de warnings le dirait — un 404 en masse est un symptôme,
            # pas une routine.
            logger.warning("yfinance : HTTP 404 -> ticker traité comme introuvable")
            return TickerNotFoundError()
        if status == 429:
            return RateLimitError("yfinance")
        if status is not None:
            # 5xx, 401, 403… : la source est en panne ou nous refuse. Surtout
            # PAS un 404 — le ticker n'est pas en cause.
            return SourceUnavailableError("yfinance", f"HTTP {status} ({e})")

        msg = str(e)
        msg_lower = msg.lower()
        if (
            "expecting value" in msg_lower
            or "429" in msg
            or "rate limit" in msg_lower
            or "too many requests" in msg_lower
        ):
            return RateLimitError("yfinance")
        if (
            "delisted" in msg_lower
            or "not found" in msg_lower
            or "no data found" in msg_lower
        ):
            return TickerNotFoundError()
        # Panne réseau (DNSError, ConnectionError, Timeout de curl_cffi) : pas
        # d'HTTPError dans la chaîne, donc pas de statut, donc 503. C'est la
        # branche qui garantit qu'une coupure ne devient jamais un 404.
        return SourceUnavailableError("yfinance", msg)

    async def _in_thread(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """`to_thread` plafonné à `call_ceiling_s`, qui REND le fil à l'expiration.

        Les deux portes vers un fil du service y passent (`_safe_call` et
        `get_yahoo_quote_enriched`, D304-3 : la seconde est celle des pages
        Marchés). À l'expiration, le drapeau de CET appel se lève — la session
        le lit avant chaque requête — et la réponse sort en
        `SourceUnavailableError`, jamais en vide.

        `asyncio.wait` et pas `wait_for` : un `TimeoutError` levé PAR la source
        dans le fil ne doit pas se lire comme un dépassement du plafond.
        """
        drapeau = threading.Event()
        jeton = _ABANDON.set(drapeau)
        try:
            # La tâche recopie le contexte à sa création, `to_thread` le
            # recopie dans le fil : le drapeau y est.
            tache = asyncio.ensure_future(asyncio.to_thread(func, *args, **kwargs))
        finally:
            _ABANDON.reset(jeton)
        try:
            fini, _ = await asyncio.wait({tache}, timeout=self.call_ceiling_s)
        except asyncio.CancelledError:
            drapeau.set()
            tache.cancel()
            raise
        if not fini:
            drapeau.set()
            tache.cancel()
            raise SourceUnavailableError(
                "yfinance",
                f"la source n'a pas répondu dans le délai ({self.call_ceiling_s:g} s)",
            )
        return tache.result()

    async def _safe_call(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        try:
            return await self._in_thread(func, *args, **kwargs)
        # `NotAFundError` traverse comme les trois autres : c'est une
        # classification DÉJÀ faite, par `_classify_funds_error`, sur une
        # chaîne d'exceptions que `_classify_error` lirait comme une panne de
        # source. La relire ici la transformerait en 503.
        except (
            TickerNotFoundError,
            RateLimitError,
            SourceUnavailableError,
            NotAFundError,
        ):
            raise
        except Exception as e:
            logger.exception("yfinance call failed (func=%s)", getattr(func, "__name__", "?"))
            raise self._classify_error(e)

    async def _get_or_fetch(
        self,
        symbol: str,
        namespace: str,
        ttl_key: str,
        fetch_callable: Callable[[], Any],
        *,
        ttl_key_of: Callable[[Any], str] | None = None,
        fresh: bool = False,
    ) -> Any:
        cache_key = Cache.build_key("yfinance", namespace, symbol)
        # `fresh` SAUTE LA LECTURE DU CACHE, jamais son ÉCRITURE (D236-5).
        # La surveillance des lignes Yahoo tourne chaque soir ; les trois
        # états sont cachés 7 JOURS sous `fundamentals`, donc une
        # surveillance qui relit le cache relirait la même réponse six
        # soirs de suite et ne verrait une disparition qu'une semaine après
        # — c'est la règle « deux caches superposés MULTIPLIENT leurs
        # retards » de `CLAUDE.md`, ici entre un cache et un cron.
        #
        # L'écriture est conservée À DESSEIN : la lecture du soir réchauffe
        # l'entrée pour `/fundamentals`, qui sert alors une donnée d'un jour
        # au lieu de sept sur les titres du panel. Personne n'y perd, et
        # aucune requête n'est payée deux fois.
        cached = None if fresh else await self.cache.get(cache_key)
        if cached is not None:
            return cached

        async def _fetch_and_store() -> Any:
            data = await self._safe_call(fetch_callable)
            key_for_ttl = ttl_key_of(data) if ttl_key_of is not None else ttl_key
            await self.cache.set(cache_key, data, CACHE_TTL[key_for_ttl])
            return data

        # PERF — VOL COMMUN PAR CLÉ. Une fiche froide ouvre ses routes en
        # parallèle, et plusieurs lisent la MÊME clé (`info:KO`, …) avant que
        # la première n'ait écrit le cache : chacune payait sa propre lecture
        # Yahoo, dans le même `YAHOO_LIMITER`. Une clé manquée n'a plus qu'une
        # lecture en vol ; les suivantes l'attendent. `fresh` garde sa propre
        # lecture : il existe pour NE PAS servir ce qu'un autre a lu.
        if fresh:
            return await _fetch_and_store()
        inflight = self.__dict__.setdefault("_inflight_fetches", {})
        loop = asyncio.get_running_loop()
        entry = inflight.get(cache_key)
        if entry is None or entry["task"].done() or entry["task"].get_loop() is not loop:
            entry = {"task": loop.create_task(_fetch_and_store()), "waiters": 0}
            inflight[cache_key] = entry

            def _forget(t: asyncio.Task, key: str = cache_key, e: dict = entry) -> None:
                if inflight.get(key) is e:
                    inflight.pop(key, None)
                if not t.cancelled():
                    t.exception()  # marque l'exception comme lue

            entry["task"].add_done_callback(_forget)
        # Le DERNIER appelant annulé annule la lecture (et `_in_thread` lève
        # alors le drapeau d'abandon, comme avant) ; tant qu'un autre attend,
        # elle continue.
        entry["waiters"] += 1
        try:
            return await asyncio.shield(entry["task"])
        except asyncio.CancelledError:
            if entry["waiters"] == 1:
                entry["task"].cancel()
            raise
        finally:
            entry["waiters"] -= 1

    def _info_fetcher(self, symbol: str) -> Callable[[], dict[str, Any]]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            info = ticker.info or {}
            if not info or not any(
                info.get(k) for k in ("symbol", "shortName", "longName")
            ):
                raise TickerNotFoundError()
            return _stringify_keys(info)

        return _fetch

    async def get_info(self, symbol: str, *, fresh: bool = False) -> dict[str, Any]:
        """Profil : identité, devise, place, fuseau. Caché 7 jours (`profile`).

        **Ne pas y lire un prix.** `.info` mêle deux natures de données sous
        une seule clé : un profil qui ne bouge pas d'une semaine à l'autre, et
        un instantané de marché (`regularMarketPrice`, `regularMarketTime`,
        `marketState`) qui bouge à chaque tick. Un cache ne peut servir les
        deux : le TTL du plus lent gagne, et le prix se fige avec le profil.

        Le cas s'est produit. `/portfolio/summary` lisait son prix ici et a
        servi les quatre lignes du portefeuille aux clôtures du 14/08 jusqu'au
        20/08 — AIXA à 41,27 contre 37,30 en clôture, soit +10,6 %. Pour un
        prix, utiliser `get_quote_snapshot`.
        """
        return await self._get_or_fetch(
            symbol, "info", "profile", self._info_fetcher(symbol), fresh=fresh
        )

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        """Le même `.info`, sous sa propre clé et son propre TTL (`quote`, 60 s).

        Même appel réseau, deux caches : la donnée est une, ses fréquences de
        changement sont deux. Le namespace `quote` porte celle du marché, le
        namespace `info` celle du profil — et aucun des deux ne périme l'autre.

        Coût mesuré : 1,67 s pour les 4 lignes du portefeuille en série, soit
        le plafond par minute écoulée. 8 % du timeout front de 20 s.
        """
        return await self._get_or_fetch(symbol, "quote", "quote", self._info_fetcher(symbol))

    async def get_history(
        self,
        symbol: str,
        period: str = "max",
        interval: str = "1d",
        *,
        auto_adjust: bool = True,
        settled_day: date | None = None,
    ) -> list[dict[str, Any]]:
        """Séries OHLCV. `auto_adjust=False` rend le prix RÉELLEMENT COTÉ.

        **Le défaut de yfinance rétro-ajuste les DIVIDENDES**, pas seulement
        les splits : `Close` y vaut `Adj Close`, c'est-à-dire une série
        rebasée pour qu'un réinvestissement des coupons donne une performance
        continue. C'est ce qu'il faut pour un rendement — d'où le défaut
        inchangé, que `/ticker/{symbol}/ohlcv` et `/portfolio/risk` gardent.

        Ce n'est PAS ce qu'il faut pour une valeur de portefeuille. Mesuré sur
        RIO au 2026-03-05 : clôture réelle **93,37**, clôture ajustée
        **88,88**, et le prix de transaction saisi ce jour-là vaut 93,44.
        Une courbe bâtie sur la série ajustée descend donc sous ce qui a
        réellement été payé. Effet mesuré sur le portefeuille : **117 points
        sur 123 déplacés, jusqu'à −4,77 %.**

        Le paramètre entre dans le NAMESPACE DE CACHE, pas seulement dans
        l'appel : deux séries de contenus différents sous une même clé
        serviraient l'une pour l'autre selon qui a chauffé le cache en
        premier.

        **Lignes cotées en sous-unité (GBp, GBX, ZAc, ILA) : la série ajustée
        est RECONSTRUITE.** L'`Adj Close` de Yahoo y applique le coupon cent
        fois trop faiblement (RIO.L : +52,0 % servis contre +113,8 % réels
        sur 5 ans). La devise est lue dans les métadonnées de LA MÊME réponse
        (`history_metadata`), jamais devinée par le suffixe ; sur ces lignes
        seulement, un second appel `auto_adjust=False` fournit `Close` et
        `Dividends`, et `total_return.rebuild_adjusted_records` rend la même
        forme. Toute autre devise sort telle que yfinance la sert, au bit
        près.

        **`1wk` et `1mo` sont corrigés AUSSI, mais par un autre chemin.** La
        version précédente de cette docstring disait « seul l'intervalle `1d`
        est corrigé : un facteur reconstruit sur des clôtures hebdomadaires ne
        serait pas celui de la veille ». La réserve est JUSTE et elle est
        mesurée — reconstruire directement sur les bougies hebdomadaires rend
        +406,75 % au lieu de +429,13 % sur RIO.L en mensuel sur 10 ans — mais
        la conclusion qu'on en tirait, laisser ces intervalles à la source,
        servait le défaut ×100 intact : +137,74 % au lieu de +429,13 %. Le
        chemin retenu agrège la série QUOTIDIENNE déjà corrigée
        (`ohlcv_intervals.aggregate_records`), de sorte que chaque bougie ne
        porte que des prix réellement cotés, chacun multiplié par le facteur
        de SA séance. Mesures : `docs/phase0/ohlcv-weekly-monthly.md`.

        Le namespace ajusté porte `_ADJUSTED_HISTORY_CACHE_VERSION`, et il
        reste à `v2` : tous les appelants du dépôt passent `1d` (mesuré —
        `portfolio_service`, `risk`, `watchlist`, `watchlist_chart`,
        `quality`, `relative_value`), donc aucune entrée `1wk` ni `1mo` n'a
        jamais été écrite et il n'y a rien de faux à faire expirer. Le
        namespace brut est inchangé — son contenu ne l'est pas.

        **LA SÉANCE ENTRE DANS LE NAMESPACE**, cf. `history_namespace`. Sans
        elle, un défaut de cache survenu EN SÉANCE y figeait une bougie
        partielle et la servait pendant tout le TTL de 86 400 s, soit la
        séance du jour et la quasi totalité de la suivante.
        """

        def _source_records(ticker: Any, df: Any) -> list[dict[str, Any]]:
            """La série de la source ; D121, D127 : ses prix à 0 ou absents corrigés,
            sa bougie en cours rendue ; D123 : ses ouvertures fictives de seau à férié
            corrigées aussi.

            En hebdomadaire et en mensuel, les séances sont lues à chaque fois :
            mesuré, 0,1 à 0,5 s de plus sur un à dix ans, 1,3 s sur toute la
            profondeur, une fois par entrée de cache. Si cet appel échoue, un prix
            à 0 ou absent sort `null`, nommé ; l'ouverture reste servie, rien ne prouvant
            alors qu'elle est fictive. Elles sont lues en prix COTÉS même pour une
            série ajustée : D124, dans un seau à dividende la veille ajustée ne se
            compare pas à la bougie.
            """
            records = _df_to_records(df)
            if interval not in BUCKET_RULES:
                return records
            try:
                daily = _df_to_records(
                    ticker.history(
                        start=sessions_window_start(records),
                        interval="1d",
                        auto_adjust=False,
                    )
                )
            except Exception as e:  # noqa: BLE001 — cf. docstring
                logger.warning("yfinance %s : séances illisibles (%s)", symbol, e)
                daily = []
            # D127-0 : sur les devises et les contrats à terme, les séances ne
            # redonnent pas la bougie (clôture 35 sur 240, 205 sur 216).
            lenders = [] if symbol.upper().endswith(("=X", "=F")) else daily
            records = add_missing_last_candle(records, lenders, interval)
            records = correct_missing_prices(records, lenders, interval, adjusted=auto_adjust)
            return correct_holiday_opens(records, daily, interval, adjusted=auto_adjust)

        def _closing_quote(
            ticker: Any, records: list[dict[str, Any]], adjusted: bool
        ) -> list[dict[str, Any]]:
            """D147-1 : la clôture absente de la dernière séance close, reprise ou nommée.

            La cotation n'est lue que sur une dernière ligne sans clôture : le
            matin, avant l'ouverture européenne (32 titres sur 68 au gel de
            D147-0) ; sinon aucun appel de plus. Illisible, la ligne le dit.
            """
            if interval != "1d" or not closing_quote.last_row_holed(records):
                return records
            try:
                info: dict[str, Any] | None = ticker.info or {}
            except Exception as e:  # noqa: BLE001 — nommée sur la ligne
                logger.warning("yfinance %s : cotation illisible (%s)", symbol, e)
                info = None
            return closing_quote.fill_last_closed_session(
                records, info, adjusted=adjusted, now=datetime.now(timezone.utc)
            )

        def _fetch() -> list[dict[str, Any]]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = ticker.history(
                period=period, interval=interval, auto_adjust=auto_adjust
            )
            self._refuse_truncated(ticker, symbol, df, period, interval)
            if df is None or df.empty:
                raise TickerNotFoundError()
            if not auto_adjust or interval not in REBUILT_INTERVALS:
                return _closing_quote(ticker, _source_records(ticker, df), auto_adjust)
            metadata = getattr(ticker, "history_metadata", None) or {}
            currency = metadata.get("currency")
            if not is_minor_unit_currency(currency):
                return _closing_quote(ticker, _source_records(ticker, df), auto_adjust)
            # Le second appel est TOUJOURS quotidien, quel que soit
            # l'intervalle demandé : c'est la seule granularité où le facteur
            # de rendement total est celui de la veille.
            raw = ticker.history(period=period, interval="1d", auto_adjust=False)
            if raw is None or raw.empty:
                raise TickerNotFoundError()
            logger.info(
                "yfinance %s coté en %s : rendement total reconstruit (%s)",
                symbol,
                currency,
                interval,
            )
            # Complétée en prix COTÉS, avant que le rendement total soit rebâti.
            daily = rebuild_adjusted_records(_closing_quote(ticker, _df_to_records(raw), False))
            if interval == "1d":
                return daily
            return aggregate_records(daily, interval)

        session = last_closed_session_date()
        namespace = self.history_namespace(
            period,
            interval,
            auto_adjust=auto_adjust,
            session=session,
            now=datetime.now(timezone.utc),
        )
        if settled_day:
            # D146 : une entrée lue avant la clôture + 1 h ne vaut pas clôture.
            namespace += f"_settled_{settled_day.isoformat()}"
        ttl = _HISTORY_TTL_KEY.get(interval) or (
            "ohlcv_periodic" if interval in BUCKET_RULES else "ohlcv_daily"
        )
        if interval != "1d":
            return await self._get_or_fetch(symbol, namespace, ttl, _fetch)
        # D54-1 : seule une série dont la dernière ligne est close vit 24 h.
        return await self._get_or_fetch(
            symbol,
            namespace,
            ttl,
            _fetch,
            ttl_key_of=lambda rows: (
                "ohlcv_daily"
                if last_row_is_closed(rows, session)
                # La ligne du soir disparaît parfois une heure chez la source.
                and (not settled_day or str(rows[-1].get("Date"))[:10] == settled_day.isoformat())
                else "ohlcv_daily_open"
            ),
        )

    @staticmethod
    def _refuse_truncated(ticker: Any, symbol: str, df: Any, period: str, interval: str) -> None:
        """D134 : lève `HistoryTruncatedError` sur une série amputée par la source.

        Aucune requête de plus sur une série entière. Au seul soupçon, le mensuel
        d'un an est lu (et trois mois de la série, si la fenêtre demandée est
        trop courte pour contenir un mois clos). Preuve illisible : la série
        sort comme avant, l'amputation n'étant pas établie.
        """
        if interval not in truncated_history.WEEKDAYS_PER_CANDLE:
            return

        def days(frame: Any) -> list[date]:
            if frame is None or frame.empty:
                return []
            return [ts.date() for ts, close in zip(frame.index, frame["Close"]) if close == close]

        today = datetime.now(timezone.utc).date()
        first_trade = (getattr(ticker, "history_metadata", None) or {}).get("firstTradeDate")
        closes = days(df)
        start = truncated_history.expected_start(period, first_trade, today)
        if not truncated_history.looks_truncated(closes, start, today, interval):
            return
        received, asked_from = len(closes), start or today - timedelta(days=365)
        proof_from = asked_from
        try:
            if (today - asked_from).days < truncated_history.PROOF_DAYS:
                wider = truncated_history.PROOF_PERIOD
                proof_from = truncated_history.expected_start(wider, first_trade, today)
                closes = days(ticker.history(period=wider, interval=interval, auto_adjust=False))
            frame = ticker.history(period="1y", interval="1mo", auto_adjust=False)
            monthly = (
                []
                if frame is None or frame.empty
                else [
                    (ts.date(), None if volume != volume else volume)
                    for ts, volume in zip(frame.index, frame["Volume"])
                ]
            )
        except Exception as e:  # noqa: BLE001 — cf. docstring
            logger.warning("yfinance %s : série courte, preuve illisible (%s)", symbol, e)
            return
        if truncated_history.proves_truncation(closes, monthly, proof_from, today, interval):
            raise HistoryTruncatedError(symbol, received, asked_from)

    @staticmethod
    def history_namespace(
        period: str,
        interval: str,
        *,
        auto_adjust: bool,
        session: date,
        now: datetime | None = None,
    ) -> str:
        """Namespace de cache d'une série historique. **La séance en fait partie.**

        ## Et pour l'INTRADAY, c'est le SEAU, pas la séance

        `1h` et `4h` portent `_bucket_<AAAA-MM-JJTHH>` à la place de
        `_session_<AAAA-MM-JJ>`. C'est #163 transposé d'une granularité : la
        séance en clé pour la série quotidienne, le seau en clé pour l'horaire.
        Le chemin quotidien, hebdomadaire et mensuel n'est PAS touché.

        **L'empreinte est à l'HEURE pour LES DEUX intervalles, et c'est une
        LIMITE, pas un choix de confort.** Le seau de `4h` est ancré sur
        l'OUVERTURE DE SÉANCE (09:30 et 13:30 à New York, mesuré) : une grille
        UTC de quatre heures tournerait au milieu d'un seau, et l'heure
        d'ouverture d'une place n'est connue que par `exchangeTimezoneName`,
        donc par un appel réseau AVANT de regarder le cache. L'heure est donc la
        granularité la plus FINE que cette clé puisse porter. Conséquence
        assumée : une série `4h` est re-téléchargée jusqu'à **quatre fois plus
        souvent que son seau ne l'exige** — 7 fetchs par séance au lieu de 2 sur
        une place américaine. C'est aussi pourquoi `1h` et `4h` partagent UN
        SEUL TTL, calé sur la rotation de la clé et non sur la durée du seau :
        un TTL de 4 h ne serait jamais atteint (cf. `ohlcv_intraday_bucket`).

        **Ce que la clé à la séance coûtait en horaire, mesuré** : 1 seule
        rotation de clé sur 36 heures (à 16:00 New York), donc une série
        fetchée à 10:00 servie jusqu'à 16:00 et une fetchée à 16:01 servie
        pendant 24 heures — sur une barre d'une heure. Jusqu'à 6 barres
        manquantes, et une dernière barre servie qui diverge de +1,17 % à
        +2,26 % de la vraie (séance MPWR du 2026-10-16, borne INFÉRIEURE).

        **LE COÛT, et il ne se maquille pas derrière le précédent de #163** :
        7 fetchs par séance et par symbole au lieu de 1, soit **+6 fetchs par
        séance et par symbole CONSULTÉ**, quand #163 coûtait **+0,8
        fetch/jour**. L'ordre de grandeur n'est pas le même. Ce qui le rend
        acceptable est que `/ohlcv` est une route **à la demande** : vérifié par
        grep, aucun appelant du dépôt ne demande `1h` ni `4h` — les six autres
        appelants de `get_history` (`portfolio_service`, `portfolio_stress`,
        `risk`, `risk_metrics`, `watchlist`, `watchlist_chart`) passent tous
        `1d`. Le coût est donc proportionnel aux consultations, pas un coût de
        fond.

        **L'INVARIANT, et il n'est pas exactement celui qu'on écrirait** : une
        barre FINALE n'est servie périmée que si la fin de son seau tombe
        STRICTEMENT à l'intérieur d'une heure d'horloge. Les places dont la
        grille est à l'heure pleine en UTC (Tokyo `+09:00`, Londres `+00:00`,
        Francfort `+01:00`, Sydney `+11:00` — mesuré) sont à **zéro
        exposition** : la fin du seau coïncide avec la rotation de clé. New York
        ouvre à **09:30**, donc ses seaux se terminent à la demie et la barre
        finale peut être servie périmée **jusqu'à 30 minutes**. Mesuré sur le
        panel : 2 symboles sur 6. Une clé à la demi-heure ramènerait cette
        exposition à zéro, au prix de 14 fetchs par séance au lieu de 7 ;
        l'arbitrage n'est pas rendu, et il est NOMMÉ plutôt que tu.

        La barre EN COURS, elle, peut être figée jusqu'à la durée de son seau —
        et c'est voulu : le bloc `partial_candles` la DIT en cours, ce qui est
        la doctrine de cette route (« `/ohlcv` ne borne pas, il nomme »).

        **`auto_adjust` reste dans le namespace, et en horaire il n'y sert à
        RIEN** : mesuré, les deux séries sont identiques au bit près à cet
        intervalle (6 538 barres de RIO.L, 0 clôture différente), donc les deux
        clés porteraient le même contenu. Il n'est pas retiré — ce serait
        toucher le chemin quotidien, où il distingue deux séries de sens
        opposé — il est nommé.

        ## Le défaut que cette fonction referme

        La clé servie valait `yfinance:HISTORY_1Y_1D_RAW:RS` : ni date de
        séance, ni horloge, sous un TTL de 86 400 s. Un défaut de cache à
        09:31 ET y gelait donc le prix d'UNE MINUTE de séance et le servait
        1 440 minutes. Les 390 minutes d'exposition d'une séance en
        devenaient 1 440 — la séance du jour ET la quasi totalité de la
        suivante.

        C'est ce mécanisme, et lui seul, qui explique le cas du 10/10 :
        `/portfolio/risk` a servi 37,73 € pour la clôture AIXA.DE du
        2026-10-09 que la source donne à 36,41 € (−3,50 %), alors que
        `risk.parse_closes` BORNE déjà. La bordure n'y pouvait rien — son
        `cutoff` valait 10-09, donc elle a GARDÉ la bougie du 10-09, qui était
        la bougie partielle capturée pendant la séance XETRA du 10-09 et
        conservée par le cache. **Une bordure au parse ne protège pas d'une
        bougie partielle d'HIER. Seule la clé peut.**

        ## Pourquoi `last_closed_session_date` est utilisable ICI

        Employée en BORDURE, elle DÉTRUIT de la donnée : une place non tabulée
        (`Asia/Tokyo`, `Europe/Paris`) retombe sur `now_local.date() - 1 j`,
        donc elle coûterait un jour de retard PERMANENT à `6525.T`. Employée
        en CLÉ DE CACHE, le même repli ne fait que PLANIFIER UN RE-FETCH :
        « cette série se re-télécharge à minuit local au lieu de 15:00 ».
        Aucune donnée perdue. C'est ce qui autorise cette réutilisation là où
        une autre ne le serait pas.

        ## Pourquoi le fuseau par DÉFAUT, et pas celui du symbole

        `get_history` ne reçoit aucun fuseau. Celui de la place vit dans
        `exchangeTimezoneName`, servi par `get_info` — donc un appel réseau.
        L'exiger coûterait UN APPEL AVANT DE REGARDER LE CACHE, exactement le
        raccourci que `valuation.current_session` refuse déjà en prose.

        Mesuré sur les onze symboles servis (watchlist, portefeuille,
        benchmark), quatre fuseaux : la rotation de clé tombe à 16:00 EDT,
        c'est-à-dire 05:00 JST, 22:00 CEST et 21:00 BST. Elle ne tombe DANS
        aucune barre de séance observée (0 sur 11) et chaque séance locale
        tient ENTIÈREMENT dans une seule fenêtre de validité de clé (11 sur
        11). La contamination inter-séance passe de 128 lectures à 0.

        Ce que le défaut coûte, et il est nommé : sur une place asiatique, la
        première lecture après la rotation peut tomber à l'OUVERTURE de Tokyo
        et y capturer une bougie d'une minute, servie jusqu'à la rotation
        suivante. Mesuré : 2 couples (profil, symbole) sur 65 régressent sur
        ce point, tous deux sur `6525.T`, et aucun ne régresse sur la
        contamination inter-séance.

        ## Le coût réseau, mesuré

        `last_closed_session_date` est une fonction d'HORLOGE — ni calendrier
        de bourse, ni férié, ni week-end. Elle prend EXACTEMENT une valeur
        nouvelle par jour CIVIL, samedi et dimanche compris, soit la cadence
        que le TTL de 86 400 s imposait déjà. Simulé sur 28 jours et cinq
        profils de lecture : +1 fetch au pire (trois profils), 0 sur les deux
        autres.
        Le nombre de fetchs ne monte pas ; c'est son MOMENT qui change.

        Mesures : `docs/phase0/bougie-partielle-cache.md`.
        Décision : `docs/bougie-partielle-cache.md`.
        """
        if auto_adjust:
            base = (
                f"history_{YFinanceService._ADJUSTED_HISTORY_CACHE_VERSION}"
                f"_{period}_{interval}"
            )
        else:
            base = f"history_{period}_{interval}_raw"
        if interval in INTRADAY_BUCKET_MINUTES:
            # L'heure UTC, et non l'heure de la place : le fuseau du symbole vit
            # dans `exchangeTimezoneName`, donc derrière un appel réseau, et
            # l'exiger coûterait UN APPEL AVANT DE REGARDER LE CACHE — le
            # raccourci que `valuation.current_session` refuse déjà en prose.
            # La granularité, elle, ne change pas avec le fuseau : tous les
            # décalages mesurés sont des heures entières.
            moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
            return f"{base}_bucket_{moment.strftime(_INTRADAY_BUCKET_STAMP)}"
        # `_session_` est écrit en clair plutôt qu'accolé : la date se repère
        # dans la clé sans la connaître, et aucune `period` de requête ne peut
        # produire la même chaîne par accident.
        return f"{base}_session_{session.isoformat()}"

    async def get_financials(
        self, symbol: str, period: str = "annual", *, fresh: bool = False
    ) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = (
                ticker.financials if period == "annual" else ticker.quarterly_financials
            )
            return _df_to_dict(df)

        namespace = f"financials_{period}"
        return await self._get_or_fetch(
            symbol,
            namespace,
            "fundamentals",
            _fetch,
            ttl_key_of=_statement_ttl_key,
            fresh=fresh,
        )

    async def get_balance_sheet(
        self, symbol: str, period: str = "annual", *, fresh: bool = False
    ) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = (
                ticker.balance_sheet
                if period == "annual"
                else ticker.quarterly_balance_sheet
            )
            return _df_to_dict(df)

        namespace = f"balance_{period}"
        return await self._get_or_fetch(
            symbol,
            namespace,
            "fundamentals",
            _fetch,
            ttl_key_of=_statement_ttl_key,
            fresh=fresh,
        )

    async def get_cashflow(
        self, symbol: str, period: str = "annual", *, fresh: bool = False
    ) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = ticker.cashflow if period == "annual" else ticker.quarterly_cashflow
            return _df_to_dict(df)

        namespace = f"cashflow_{period}"
        return await self._get_or_fetch(
            symbol,
            namespace,
            "fundamentals",
            _fetch,
            ttl_key_of=_statement_ttl_key,
            fresh=fresh,
        )

    async def get_fundamentals_long(self, symbol: str) -> dict[str, Any]:
        """Séries annuelles de fondamentaux SANS la SEC, forme `/fundamentals/long`.

        Trois états annuels et `.info`, déjà cachés chacun sous sa propre clé
        (`fundamentals` 7 jours, `profile` 7 jours) — **aucune clé de cache
        neuve** : le payload est recomposé par un parcours pur à chaque appel,
        et « on ne cache pas ce qui ne coûte rien à reconstruire ». Le mapping,
        les signes et la profondeur mesurée vivent dans
        `app/services/yf_fundamentals.py`.

        Lève `TickerNotFoundError` quand la source ne sert AUCUN état : c'est
        la même sémantique que les autres fetchers yfinance, et elle laisse
        `try_sources` rendre un 404 « ticker introuvable » plutôt qu'un 200
        avec 37 séries vides.
        """
        income, balance, cashflow, info = await asyncio.gather(
            self.get_financials(symbol, period="annual"),
            self.get_balance_sheet(symbol, period="annual"),
            self.get_cashflow(symbol, period="annual"),
            self.get_info(symbol),
        )
        payload = yf_fundamentals.build_fundamentals_long(
            income, balance, cashflow, info
        )
        if not yf_fundamentals.has_series(payload):
            raise TickerNotFoundError()
        return payload

    def _chart_events(
        self, symbol: str, interval: str, request: str, kind: str
    ) -> list[tuple[str, dict[str, Any]]]:
        """Événements de la réponse brute, `(minuit du jour à la place, événement)`.

        Lève sur une panne, un refus, ou une réponse sans bougie : une liste vide
        veut dire « aucun événement », jamais « pas lu ». Un événement À VENIR y
        est aussi : l'appelant le compare à son instant, `event["date"]`.
        """
        end = int(datetime.now(timezone.utc).timestamp())
        response = self.session.get(
            CHART_URL.format(quote(symbol, safe="^=")),
            params={
                "period1": end - CHART_MAX_SECONDS,
                "period2": end,
                "interval": interval,
                "events": request,
            },
            timeout=20,
        )
        response.raise_for_status()
        result = ((response.json().get("chart") or {}).get("result") or [{}])[0]
        if not result.get("timestamp"):
            raise SourceUnavailableError("yfinance", f"{kind} de {symbol} : réponse sans bougie")
        zone = ZoneInfo(result["meta"]["exchangeTimezoneName"])
        events = ((result.get("events") or {}).get(kind) or {}).values()
        out: list[tuple[str, dict[str, Any]]] = []
        for event in sorted(events, key=lambda e: e["date"]):
            # Pas `fromtimestamp` : il lève sous Windows avant 1970.
            effective = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=event["date"])
            day = datetime.combine(effective.astimezone(zone).date(), time(), zone)
            out.append((str(day), event))
        return out

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        """Détachements passés, `{date stringifiée: montant par action}`.

        **`{}` veut dire « aucun dividende », jamais « pas lu »** (D139).
        `Ticker.dividends` rendait `{}` réseau coupé, gardé 7 jours, et la ligne
        sortait `none_detached`, 0.0. Deux séries, parce qu'aucune ne suffit
        (`docs/phase0/calendrier-dividendes.md`) : le mensuel ne garde qu'un
        détachement par mois (`MAIN` : 224 sur 257), le quotidien est amputé la
        veille et le jour d'une division (`RC` : 1 sur 57). Leur union égale le
        quotidien sur 258 titres entiers sur 258. L'une non lue, l'autre ne vaut
        pas un calendrier : on lève.

        TTL `splits` et non `fundamentals` : le montant est rétro-ajusté des
        divisions et se multiplie par une quantité remise à l'échelle par leur
        plan, il ne doit pas lui survivre six jours.
        """

        def _fetch() -> dict[str, Any]:
            now = datetime.now(timezone.utc).timestamp()
            daily, monthly = (
                {
                    day: e["amount"]
                    for day, e in self._chart_events(symbol, step, "div", "dividends")
                    if e["date"] <= now
                }
                for step in ("1d", "1mo")
            )
            return dict(sorted({**monthly, **daily}.items()))

        # `v2` : les calendriers vides ou partiels écrits sous `dividends` ne sont plus lus.
        return await self._get_or_fetch(symbol, "dividends_v2", "splits", _fetch)

    async def get_calendar(self, symbol: str) -> dict[str, Any]:
        """`Ticker.calendar` : dates ex-dividende, de paiement, de résultats.

        TTL `calendar_dates` (24 h), namespace porteur de
        `_CALENDAR_CACHE_VERSION`. Pas `fundamentals` : le raisonnement est en
        commentaire dans `app/config.py`, et il tient à ce que ce champ
        BASCULE — un détachement passe d'« à venir » à « passé » du jour au
        lendemain.

        **Cette méthode ne rattrape RIEN**, et c'est délibéré. Sur quatre
        titres mesurés (ISDW.L, VOXR.DE, VUSA.L, CSWI), `calendar` lève
        `AttributeError: 'NoneType' object has no attribute 'text'`, le vrai
        motif étant un `HTTP Error 404` dans `__context__`.
        `_safe_call` -> `_classify_error` -> `_http_status` sait déjà remonter
        cette chaîne et en faire un `TickerNotFoundError` ; rattraper ici
        écraserait cette classification et transformerait une panne Yahoo (5xx)
        en « ce titre n'a pas de calendrier ».

        Rend `{}` quand la source répond sans rien porter — une réponse, à ne
        pas confondre avec l'exception ci-dessus.
        """

        def _fetch() -> dict[str, Any]:
            return _calendar_to_dict(yf.Ticker(symbol, session=self.session).calendar)

        return await self._get_or_fetch(
            symbol,
            f"calendar_{self._CALENDAR_CACHE_VERSION}",
            "calendar_dates",
            _fetch,
        )

    # --- Composition d'un FONDS ---------------------------------------------
    #
    # Mesures : `docs/phase0/benchmark-isdw-composition.md` (2026-10-04).
    #
    # Trois comportements MESURÉS, et il faut les trois pour écrire la garde :
    #
    # | symbole | signature |
    # |---|---|
    # | fonds (`ISDW.L`) | les 9 attributs répondent |
    # | action (`MSFT`) | `YFDataException("No Fund data found.")` ← `KeyError('topHoldings')`, **aucun statut HTTP** |
    # | inconnu | `curl_cffi HTTPError "HTTP Error 404: "` au PREMIER maillon |
    #
    # **`funds_data` n'a PAS le gestionnaire d'erreur cassé de `.info`.** Sur
    # un symbole inconnu, `.info` lève `AttributeError: 'NoneType' object has
    # no attribute 'text'` et le 404 ne survit que dans `__context__` ;
    # `funds_data` lève l'`HTTPError` directement. `_http_status` y trouve donc
    # le 404 au premier tour de boucle, et `_classify_error` en fait un
    # `TickerNotFoundError` — la classification existante est RÉUTILISÉE, pas
    # réécrite.
    #
    # **`t.funds_data` ne lève jamais à la construction**, ce qui interdit de
    # garder sur l'accès à l'attribut. La sonde porte sur
    # `sector_weightings` — et SURTOUT PAS sur `description`, qui RÉPOND sur
    # une action ordinaire avec le résumé d'activité de l'émetteur (1 977
    # caractères sur MSFT). C'est le faux vert de ce chantier : une structure
    # plausible là où l'on attend un refus, même famille que `?mic=BVMF` seul.

    async def get_funds_data(self, symbol: str) -> dict[str, Any]:
        """Composition d'un fonds. Lève `NotAFundError` sur une action ordinaire.

        **Un seul appel réseau**, et c'est une décision : les frais existent
        aussi dans `.info` (`netExpenseRatio`, en POURCENTAGE), mais `.info`
        est précisément l'appel au mode de panne dégradé ci-dessus. Le chemin
        `funds_data` porte le témoin en FRACTION et échoue proprement ; aller
        chercher le second coûterait un appel de plus pour la même valeur dans
        une unité de plus, donc une occasion de les confondre.

        Ce que cette méthode NE fait pas : aucune décision de fond. Elle
        extrait les attributs exploitables de leurs `DataFrame` et s'arrête.
        Les refus, les unités et les `""` → `null` sont dans
        `app/services/benchmark_composition.py`, en un seul endroit.
        """

        def _fetch() -> dict[str, Any]:
            data = yf.Ticker(symbol, session=self.session).funds_data
            # LA SONDE. `getattr` sur l'attribut mesuré comme levant, jamais
            # sur `description`. La classification a lieu ICI et pas dans
            # `_safe_call` : lui ne connaît que `_classify_error`, qui ne peut
            # pas distinguer « pas un fonds » d'une panne (cf. docstring de
            # `_classify_funds_error`). Les quatre exceptions que celle-ci rend
            # traversent `_safe_call` sans retouche.
            try:
                weightings = getattr(data, FUND_PROBE_ATTRIBUTE)
            except Exception as e:  # noqa: BLE001
                raise self._classify_funds_error(e) from e
            return {
                "sector_weightings": _stringify_keys(dict(weightings or {})),
                "top_holdings": _top_holdings_records(data.top_holdings),
                "asset_classes": _stringify_keys(dict(data.asset_classes or {})),
                "fund_overview": _stringify_keys(dict(data.fund_overview or {})),
                "description": data.description,
                # `Annual Report Expense Ratio`, une FRACTION (0.006 = 0,60 %).
                "expense_ratio": _fund_operation(
                    data.fund_operations, symbol, "Annual Report Expense Ratio"
                ),
                # `Annual Holdings Turnover`, une FRACTION elle aussi (0.3295
                # = 32,95 %), mais NON bornée par 1 : la même ligne rend 6.35
                # sur BIL. Mesurée sur 24 fonds, et c'est l'inter-fonds qui a
                # tranché l'unité — `.info` n'a AUCUN jumeau pour cette ligne,
                # contrairement aux frais
                # (`docs/phase0/benchmark-turnover-unit.md`).
                "holdings_turnover": _fund_operation(
                    data.fund_operations, symbol, "Annual Holdings Turnover"
                ),
                # `Total Net Assets` n'est PAS extrait : la colonne
                # `Category Average` du même DataFrame répète la valeur du
                # fonds à l'identique (220805.7 des deux côtés) alors qu'elle
                # est `null` sur les deux autres lignes, et `.info.netAssets`
                # rend 1 621 580 930 pour la même grandeur. Ne pas l'extraire
                # est plus sûr que l'extraire puis refuser de le servir.
            }

        return await self._get_or_fetch(
            symbol, "funds_data", "fund_composition", _fetch
        )

    # --- Chaîne d'options et volatilité implicite ---------------------------
    #
    # Mesures : `docs/phase0/implied-volatility-options.md` (2026-10-10).
    #
    # **`Ticker.options` et `Ticker.option_chain` ne suffisent PAS, et c'est la
    # décision structurante de cette famille.** Mesuré sur le panel de 14
    # cotations :
    #
    # | symbole | `options` | `option_chain()` | bloc de cotation |
    # |---|---|---|---|
    # | `AAPL` | 21 échéances | la chaîne la plus proche | 90 clés |
    # | `RIO.L`, `AIXA.DE`, `PETR4.SA`, `6758.T`, `ISDW.L`, `VUSA.L` | `()` | trois champs `None` | **62 à 84 clés** |
    # | `ZZZZ`, `AIXA` | `()` | trois champs `None` | **0 clé** |
    #
    # Une cotation connue SANS options listées et un symbole qui N'EXISTE PAS
    # servent donc exactement le même vide, et **aucun des deux ne lève**.
    # C'est le piège #1 du dépôt — le gestionnaire d'erreur de yfinance — et il
    # se reproduit ICI en **0.2.66**, pas seulement dans la 1.7.0 refusée le
    # 2026-10-04. Servir ce vide tel quel rendrait 200 avec un payload creux
    # sur un symbole inexistant, au lieu d'un 404 propre.
    #
    # Le discriminateur est l'attribut privé `Ticker._underlying`, que
    # `_download_options` ne renseigne QUE lorsque `optionChain.result` est non
    # vide, c'est-à-dire lorsque Yahoo connaît le symbole. **Lecture d'un
    # attribut privé assumée**, même famille que `Ticker._analysis
    # ._earnings_trend` : aucun appel réseau en plus, et c'est la SEULE preuve
    # fournie par la source elle-même de la différence entre les deux vides.
    # À revérifier à chaque montée de version ; son absence dégrade sans
    # casser (`underlying` vide ⇒ traité comme inconnu, donc 404, le sens
    # prudent).
    #
    # **Aucune dépendance à l'ordre n'a été mesurée** sur trois ordres
    # d'appel : les empreintes `repr` des IV et des strikes sont identiques, et
    # le vide reste vide au second accès. La parade du dépôt est quand même
    # appliquée — **la sonde et la donnée sont la MÊME lecture** : le cours de
    # référence est lu dans le bloc `underlying` que porte la réponse de
    # chaîne, et jamais dans un `.info` séparé, donc le cours et les strikes
    # auxquels on le compare ne peuvent pas venir de deux instants.
    #
    # Ni cache ni classification ici : cette méthode rend le BRUT. Le cache et
    # les refus sont dans `app/services/option_chain.py` et dans la route, en
    # un seul endroit.

    async def get_option_chain(
        self, symbol: str, expiration: str | None = None
    ) -> dict[str, Any]:
        """Chaîne d'options brute, plus le bloc de cotation de la MÊME lecture.

        Rend `{"underlying", "expirations", "calls", "puts", "expiration"}`.
        `underlying` vide ⇒ Yahoo ne connaît pas le symbole (mesuré : 0 clé
        sur `ZZZZ` contre 62 à 84 sur une cotation hors US sans options).
        `expirations` vide avec un `underlying` peuplé ⇒ cotation connue sans
        options listées. **Les deux ne se confondent pas.**

        `expiration` à `None` rend la chaîne la plus proche, qui vient de la
        même réponse que la liste d'échéances — une lecture au lieu de deux.
        """

        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            # `ticker.options` déclenche la lecture SANS date, celle qui
            # renseigne `_underlying` et la liste d'échéances. yfinance la fait
            # de toute façon avant une chaîne datée (`option_chain` appelle
            # `_download_options()` quand son cache d'échéances est vide), donc
            # elle ne coûte aucune lecture de plus — et elle évite le
            # `ValueError` que `option_chain(date)` lève sur une échéance
            # absente, qui sortirait de `_safe_call` en 503 alors que c'est une
            # faute d'appelant.
            expirations = list(ticker.options)
            underlying = getattr(ticker, "_underlying", {}) or {}  # noqa: SLF001
            if expiration is not None and expiration not in expirations:
                return {
                    "underlying": _stringify_keys(dict(underlying)),
                    "expirations": expirations,
                    "expiration": None,
                    "expiration_rejected": expiration,
                    "calls": [],
                    "puts": [],
                }
            chain = (
                ticker.option_chain()
                if expiration is None
                else ticker.option_chain(expiration)
            )
            served = expiration
            if served is None and expirations:
                served = expirations[0]
            return {
                "underlying": _stringify_keys(dict(underlying)),
                "expirations": expirations,
                "expiration": served,
                "expiration_rejected": None,
                "calls": (
                    chain.calls.to_dict(orient="records")
                    if chain.calls is not None
                    else []
                ),
                "puts": (
                    chain.puts.to_dict(orient="records")
                    if chain.puts is not None
                    else []
                ),
            }

        return await self._safe_call(_fetch)

    @classmethod
    def _classify_funds_error(cls, e: Exception) -> Exception:
        """« Pas un fonds » AVANT de déléguer à `_classify_error`.

        Déroulé de la chaîne de MSFT dans `_classify_error`, à la lettre :
        `_http_status` rend `None` (aucune `HTTPError`), puis « no fund data
        found » ne contient ni `"not found"`, ni `"no data found"`, ni
        `"expecting value"`, ni `"rate limit"` — dernière branche,
        **`SourceUnavailableError` → 503**.

        Un 503 serait FAUX : Yahoo a répondu, correctement, « cet instrument
        n'est pas un fonds ». Et un 503 pousse le front à retenter trois fois
        (React Query) une réponse qui ne changera jamais — exactement le
        raisonnement qui a fixé le 404 de `_require_us_coverage`.

        Le discriminant alternatif `info["quoteType"]` est mesuré fiable
        (`"ETF"` sur ISDW.L, `"EQUITY"` sur MSFT) mais NON retenu : un second
        appel réseau, au mode de panne dégradé, pour une information que
        `funds_data` donne déjà.
        """
        # Le statut d'abord, comme partout : c'est une mesure, pas une
        # heuristique de sous-chaîne. Un symbole inconnu rend 404 ici.
        if cls._http_status(e) is not None:
            return cls._classify_error(e)
        node: BaseException | None = e
        seen: set[int] = set()
        for _ in range(10):
            if node is None or id(node) in seen:
                break
            seen.add(id(node))
            if isinstance(node, KeyError) and "topHoldings" in str(node):
                return NotAFundError(symbol=None)
            if type(node).__name__ == "YFDataException" and (
                "no fund data" in str(node).lower()
            ):
                return NotAFundError(symbol=None)
            node = node.__context__ or node.__cause__
        return cls._classify_error(e)

    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        """Divisions passées ET à venir : `{"at": instant Unix, "day", "ratio"}`.

        Gardées avec leur instant (D140) : écartée à la LECTURE de la source, une
        division du jour manquait au plan jusqu'à 24 h après son entrée en
        vigueur. Elle entre à minuit à la place, 7 h 56 au moins avant de valoir
        (`docs/phase0/division-echelle.md`) ; le TTL `splits` est plus court.
        """

        def _fetch() -> list[dict[str, Any]]:
            return [
                {"at": e["date"], "day": day, "ratio": e["numerator"] / e["denominator"]}
                for day, e in self._chart_events(symbol, "1mo", "splits", "splits")
            ]

        # `v2` : les plans vides ou partiels écrits sous `splits` ne sont plus lus.
        # `v3` : l'instant de chaque division, celles à venir comprises.
        return await self._get_or_fetch(symbol, "splits_v3", "splits", _fetch)

    async def get_recent_daily_closes(self, symbol: str) -> list[list[Any]]:
        """Un mois de clôtures quotidiennes brutes, `[[instant d'ouverture, clôture], …]`.

        La lecture même de la sonde de D143-0 (`v8/finance/chart`, `1mo`, `1d`),
        celle sur laquelle la règle R1 a été jugée : `split_previous_close`. Une
        clôture absente reste `None`. Lève sur une panne ou une réponse sans bougie.
        Lue seulement après une division récente : TTL `quote`, une ligne d'une
        séance close peut être récrite (vu sur les indices, D145-0).
        """

        def _fetch() -> list[list[Any]]:
            response = self.session.get(
                CHART_URL.format(quote(symbol, safe="^=")),
                params={"range": "1mo", "interval": "1d"},
                timeout=20,
            )
            response.raise_for_status()
            result = ((response.json().get("chart") or {}).get("result") or [{}])[0]
            stamps = result.get("timestamp") or []
            closes = (((result.get("indicators") or {}).get("quote") or [{}])[0]).get("close") or []
            if not stamps:
                raise SourceUnavailableError("yfinance", f"clôtures de {symbol} : réponse sans bougie")
            return [list(bar) for bar in zip(stamps, closes)]

        return await self._get_or_fetch(symbol, "daily_closes_v1", "quote", _fetch)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        """Historique des splits, `{date stringifiée: ratio}`.

        TTL `splits` et non `fundamentals` (7 j) : `/portfolio/summary`
        et `/portfolio/risk` s'en servent pour remettre les quantités saisies
        dans la base du prix rétro-ajusté, et un plan périmé laisse la ligne
        valorisée à `1/ratio`.

        **`{}` veut dire « aucune division », jamais « pas lu »** (D137).
        `Ticker.splits` rendait `{}` réseau coupé, gardé 24 h, et un plan partiel
        la veille et le jour d'une division, où le quotidien est amputé. Le
        mensuel brut y est entier (14 titres sur 14) et lève sur une panne ; une
        réponse sans bougie n'est pas un plan non plus. Mesuré égal sur 206
        titres entiers sur 212, les six écarts expliqués
        (`docs/phase0/plan-divisions.md`) : il perd deux divisions anciennes
        (`KO` 1965, `TM` 1980), et rend le vrai jour là où yfinance glissait à la
        séance voisine. Une division dont l'instant n'est pas passé est écartée,
        à l'heure de l'APPEL et non à celle de la mise en cache.
        """
        events = await self.get_split_events(symbol)
        now = datetime.now(timezone.utc).timestamp()
        return {e["day"]: e["ratio"] for e in events if e["at"] <= now}

    async def get_shares_full(self, symbol: str) -> dict[str, float]:
        """Nombres d'actions datés, `{AAAA-MM-JJ: nombre}`, à l'échelle de LEUR date.

        Lot 3-1b : la capitalisation moyenne de 36 mois de S&P (`shariah_ratios`)
        multiplie chaque clôture de fin de mois par le dernier nombre connu à
        cette date. Cinq ans lus : la fenêtre, plus le relevé qui la précède.
        Plusieurs relevés le même jour : le dernier lu est gardé, comme la sonde
        3-0 dont le gel a fixé les nombres attendus.

        Les relevés NE SONT PAS ajustés des divisions (les clôtures Yahoo le
        sont) : c'est `shariah_ratios.shares_at` qui les remet à l'échelle.
        Caché sous `fundamentals` (7 jours) : un nombre d'actions change avec un
        dépôt, pas d'un jour à l'autre. Une réponse vide n'est pas « aucune
        action » : gardée dix minutes (`_statement_ttl_key`).
        """

        def _fetch() -> dict[str, float]:
            start = datetime.now(timezone.utc).date() - timedelta(days=5 * 365)
            series = yf.Ticker(symbol, session=self.session).get_shares_full(start=start.isoformat())
            if series is None:
                return {}
            out: dict[str, float] = {}
            for ts, v in series.items():
                n = _native(v)
                # Un relevé à 0 n'est pas un nombre d'actions : la sonde l'écartait
                # aussi, et `spikes` diviserait par lui.
                if n is not None and n > 0:
                    out[ts.strftime("%Y-%m-%d")] = float(n)
            return out

        return await self._get_or_fetch(
            symbol, "shares_full_v1", "fundamentals", _fetch, ttl_key_of=_statement_ttl_key
        )

    async def get_institutional_holders(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).institutional_holders
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "institutional_holders", "fundamentals", _fetch
        )

    async def get_mutualfund_holders(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).mutualfund_holders
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "mutualfund_holders", "fundamentals", _fetch
        )

    async def get_insider_transactions(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).insider_transactions
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "insider_transactions", "fundamentals", _fetch
        )

    async def get_recommendations(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).recommendations
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "recommendations", "fundamentals", _fetch
        )

    async def get_earnings_dates(self, symbol: str) -> Any:
        """Dates de publication. TTL `earnings_dates` (24 h), namespace `_v2`.

        Même raison que `FMPService.get_earnings_surprises` : le TTL suit la
        fréquence à laquelle une date se CONFIRME, et la clé change avec lui
        pour que les entrées de 7 jours déjà écrites ne survivent pas au
        déploiement.
        """
        def _fetch() -> Any:
            # `limit=40` : la propriete `earnings_dates` n'en demande que 12
            # (EOG : 25 lignes, depuis 2021-02). 40 en rend 50, depuis
            # 2014-11, soit ~12 ans (docs/phase0/surprises-profondeur.md).
            df = yf.Ticker(symbol, session=self.session).get_earnings_dates(
                limit=EARNINGS_DATES_LIMIT
            )
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "earnings_dates_v2", "earnings_dates", _fetch
        )

    async def get_news(self, symbol: str) -> list[dict[str, Any]]:
        def _fetch() -> list[dict[str, Any]]:
            news = yf.Ticker(symbol, session=self.session).news or []
            return list(news)

        return await self._get_or_fetch(symbol, "news", "news", _fetch)

    async def search_news(self, query: str) -> list[dict[str, Any]]:
        """Articles de la recherche Yahoo pour `query` (R46-1), 50 au plus.

        **Une liste VIDE n'est jamais mise en cache.** Mesuré le 2026-11-17 à
        R46-0b §5.2 : `toyota motor` rendait 0 article en 200, puis 50, 50, 50
        quarante secondes plus tard. Cacher ce vide une heure servirait une
        absence qui n'en est pas une. Statut autre que 200 → `SourceUnavailableError`.
        """
        cache_key = Cache.build_key("yfinance", "news_search_v1", query)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        def _fetch() -> list[dict[str, Any]]:
            resp = self.session.get(
                NEWS_SEARCH_URL,
                params={"q": query, "newsCount": NEWS_SEARCH_COUNT, "quotesCount": 1},
                timeout=20,
            )
            if resp.status_code != 200:
                raise SourceUnavailableError("yahoo_search", f"HTTP {resp.status_code}")
            return [
                {k: a.get(k) for k in NEWS_SEARCH_FIELDS}
                for a in (resp.json().get("news") or [])
                if isinstance(a, dict)
            ]

        articles = await self._safe_call(_fetch)
        if articles:
            await self.cache.set(cache_key, articles, CACHE_TTL["news"])
        return articles

    async def get_price_target(self, symbol: str) -> dict[str, Any]:
        """Objectifs de cours : `analyst_price_targets` + compte d'analystes.

        Payload caché (v2) : `{"targets": {high, low, mean, median},
        "numberOfAnalystOpinions": n}`.

        **La médiane existe chez yfinance** — le fetcher v1 ne la lisait pas,
        et le normalizer en concluait à tort qu'elle n'était pas publiée.
        Mesuré le 2026-09-16 : AAPL 335,0 pour une moyenne de 327,20 ; EOG
        157,0 pour 161,39.

        `current` (le cours) est lu par `analyst_price_targets` et **jeté ici**
        : ce payload vit 12 h en cache, et un prix ne se cache pas sous un TTL
        de cette taille (cf. `CACHE_TTL["quote"]`). Le cours se lit sur
        `/quote`.

        Le compte d'analystes vient de `.info`, dans le MÊME thread : l'accesseur
        public le jette alors que le module `financialData` le porte. Relire le
        profil caché 7 jours mélangerait deux fraîcheurs dans une même ligne.
        Il est additif : son échec rend `null`, jamais la ligne entière.
        """

        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            raw = ticker.analyst_price_targets or {}
            targets = {
                key: _native(raw.get(key)) for key in ("high", "low", "mean", "median")
            }
            count = None
            if any(value is not None for value in targets.values()):
                try:
                    count = _native((ticker.info or {}).get("numberOfAnalystOpinions"))
                except Exception as e:  # noqa: BLE001
                    logger.info("price target %s : compte d'analystes illisible (%s)", symbol, e)
            return {"targets": targets, "numberOfAnalystOpinions": count}

        return await self._get_or_fetch(
            symbol,
            f"price_target_{self._PRICE_TARGET_CACHE_VERSION}",
            "price_target",
            _fetch,
        )

    async def get_analyst_estimates(self, symbol: str) -> dict[str, Any]:
        """Prévisions EPS et chiffre d'affaires, brutes, pour `/analyst-estimates`.

        Payload caché : `{"info": {symbol, nextFiscalYearEnd, financialCurrency},
        "earnings_estimate": {période: {...}}, "revenue_estimate": {...},
        "period_end_dates": {période: endDate brut},
        "estimate_currencies": {période: {earnings, revenue}}}`. La traduction vers la
        forme FMP (`normalize.yfinance_estimates_to_fmp`) se fait APRÈS le
        cache : une règle d'ancrage corrigée s'applique aux entrées chaudes.

        `.info` n'est appelé que si la source sert au moins une estimation :
        c'est lui qui donne la fin d'exercice exacte, et il ne sert à rien sur
        un titre non couvert.
        """

        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            earnings = _frame_by_period(ticker.earnings_estimate)
            revenue = _frame_by_period(ticker.revenue_estimate)
            payload: dict[str, Any] = {
                "info": {},
                "earnings_estimate": earnings,
                "revenue_estimate": revenue,
                "period_end_dates": _trend_end_dates(ticker),
                "estimate_currencies": _trend_currencies(ticker),
            }
            if earnings or revenue:
                info = ticker.info or {}
                payload["info"] = {
                    "symbol": info.get("symbol"),
                    "nextFiscalYearEnd": _native(info.get("nextFiscalYearEnd")),
                    "financialCurrency": info.get("financialCurrency"),
                }
            return payload

        return await self._get_or_fetch(
            symbol,
            f"analyst_estimates_{self._ANALYST_ESTIMATES_CACHE_VERSION}",
            "analyst_estimates",
            _fetch,
        )

    async def get_growth_estimates(self, symbol: str) -> dict[str, Any]:
        """Croissance attendue du titre contre sa référence, par période.

        Payload caché : `{"periods": {période: {stockTrend, indexTrend, …}},
        "period_end_dates": {…}, "index_symbol": "SP5" | None,
        "eps_bases": {période: {base, estimate, currency}} | None}`.

        `index_symbol` vient d'un second appel `quoteSummary` (0,16 s mesuré) :
        l'accesseur public jette le symbole de l'indice de comparaison, et
        c'est pourtant ce qui dit à QUOI le titre est comparé. Mesuré le
        2026-09-16 : `SP5` pour AAPL et EOG, mais AUSSI pour RIO.L et AIXA.DE —
        une allemande est comparée au S&P 500. Illisible -> `None`, jamais une
        supposition.
        """

        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            periods = _frame_by_period(ticker.growth_estimates)
            index_symbol = None
            if periods:
                try:
                    raw = ticker._analysis._fetch(["indexTrend"])  # noqa: SLF001
                    trend = raw["quoteSummary"]["result"][0]["indexTrend"]
                    value = trend.get("symbol")
                    index_symbol = value if isinstance(value, str) and value else None
                except Exception as e:  # noqa: BLE001
                    logger.info("growth %s : symbole d'indice illisible (%s)", symbol, e)
            eps_bases = None
            if periods:
                try:
                    eps_bases = _eps_bases(ticker)
                except Exception as e:  # noqa: BLE001
                    logger.info("growth %s : base du BPA illisible (%s)", symbol, e)
            return {
                "periods": periods,
                "period_end_dates": _trend_end_dates(ticker),
                "index_symbol": index_symbol,
                "eps_bases": eps_bases,
            }

        return await self._get_or_fetch(
            symbol,
            f"growth_estimates_{self._GROWTH_ESTIMATES_CACHE_VERSION}",
            "growth_estimates",
            _fetch,
        )

    async def get_upgrades_downgrades(self, symbol: str) -> list[dict[str, Any]]:
        """Historique daté des relèvements / abaissements, BRUT et COMPLET.

        Rend la liste entière (969 lignes sur AAPL, 2012 → 2026, ~190 Ko) :
        la fenêtre et le plafond de lignes sont appliqués APRÈS le cache, pour
        que les paramètres de la route n'entrent pas dans la clé.

        Historique vide chez Yahoo -> `[]`, servi comme un fait : yfinance lève
        `YFDataException("No upgrade/downgrade history found")`, qu'on
        distingue d'une panne. Un symbole que Yahoo refuse (mesuré : RIO.L et
        AIXA.DE, via l'`AttributeError` masquant de yfinance) reste une erreur
        de source, classée par `_classify_error`.
        """

        def _fetch() -> list[dict[str, Any]]:
            from yfinance.exceptions import YFDataException

            ticker = yf.Ticker(symbol, session=self.session)
            try:
                frame = ticker.upgrades_downgrades
            except YFDataException as e:
                if "no upgrade/downgrade history" in str(e).lower():
                    return []
                raise
            if frame is None or getattr(frame, "empty", True):
                return []
            records: list[dict[str, Any]] = []
            for stamp, row in frame.iterrows():
                # Index naïf issu d'un epoch (`pd.to_datetime(unit="s")`) : UTC.
                iso = stamp.isoformat()
                record = {"GradeDate": iso if stamp.tzinfo else iso + "+00:00"}
                for column in frame.columns:
                    record[str(column)] = _native(row[column])
                records.append(record)
            return records

        return await self._get_or_fetch(
            symbol,
            f"upgrades_downgrades_{self._ANALYST_ACTIONS_CACHE_VERSION}",
            "analyst_actions",
            _fetch,
        )

    def _sync_fetch_market_history(
        self, yahoo_ticker: str
    ) -> dict[str, Any] | None:
        """Fetch history(1y) + currency pour l'enrichissement marchés."""
        ticker = yf.Ticker(yahoo_ticker, session=self.session)
        closes = self._daily_closes(ticker.history(period="1y"))
        if not closes:
            return None
        # D59 : la cotation officielle vient des métadonnées, que
        # `fast_info.currency` téléchargeait déjà (requête `5d`/`1h`, yfinance
        # 0.2.66) — la lire ici ne coûte aucune requête de plus. Mesuré le
        # 2026-11-28 : `regularMarketPrice` et `previousClose` s'y accordent à
        # `.info` sur 32 symboles sur 32 (`docs/phase0/marches-variation.md`).
        try:
            meta = ticker.history_metadata or {}
        except Exception as e:  # noqa: BLE001 — absence nommée par la quote
            logger.warning("yfinance métadonnées %s : %s", yahoo_ticker, e)
            meta = {}
        session = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
        quote = {
            "price": meta.get("regularMarketPrice"),
            "previous_close": meta.get("previousClose"),
            "change_percent": meta.get("regularMarketChangePercent"),
            "time": meta.get("regularMarketTime"),
            "session_start": session.get("start"),
            "timezone": meta.get("exchangeTimezoneName"),
            "instrument_type": meta.get("instrumentType"),
        }
        if yahoo_ticker in self.INDEX_CALENDARS:
            quote["sessions"] = exchange_sessions.recent_sessions(
                self.INDEX_CALENDARS[yahoo_ticker], datetime.now(timezone.utc).date()
            )
        # D105 : la « clôture » quotidienne du change est une ouverture ; ses
        # lignes viennent des barres d'une heure d'un an (une requête de plus
        # par paire, ~0,15 s et ~6 200 barres mesurées le 2026-12-05).
        basis, hourly = "daily_bar", None
        if quote["instrument_type"] == "CURRENCY":
            hourly = self._hourly_bars(ticker, "1y")
            fx_closes = markets_enrichment.fx_daily_closes(hourly or [])
            if fx_closes:
                closes, basis = fx_closes, markets_enrichment.FX_17H_BASIS
            else:
                basis = "fx_daily_bar_near_open"
        # D118 : la série continue d'un contrat à terme change d'échéance sans
        # raccord ; ses lignes viennent du contrat coté (deux requêtes de plus
        # par symbole, 0,17 à 0,29 s mesurées le 2026-12-06).
        elif quote["instrument_type"] == "FUTURE":
            listed = self._listed_contract(ticker, closes[0][0], quote)
            # D149 : une reprise, sur un objet neuf (il gardait son `.info`,
            # que D296-a1 ne lit plus). Pas sur « Too Many Requests » : la source
            # demande d'attendre, la minute de cache s'en charge.
            if (
                isinstance(listed, str)
                and markets_enrichment.passing_refusal(listed)
                and not listed.endswith("YFRateLimitError")
            ):
                again = yf.Ticker(yahoo_ticker, session=self.session)
                listed = self._listed_contract(again, closes[0][0], quote)
            if isinstance(listed, str):
                basis = markets_enrichment.CONTRACT_UNAVAILABLE
                quote["futures_contract_refusal"] = listed
            else:
                closes, quote["futures_contract"] = listed
                basis = "listed_contract"
        # D103 : une requête de plus, seulement quand la cotation est datée d'un
        # samedi (5 paires sur 32 symboles le 2026-12-05) ou d'un dimanche avant
        # la réouverture (D112 : 1 sur 10 le 2026-12-06), ou d'un vendredi
        # après la clôture pour le change (D115 : 2 sur 10) ; aucune pour une
        # paire dont l'année d'heures est déjà lue.
        weekend_day = markets_enrichment.weekend_quote_day(quote)
        if weekend_day is not None:
            bars = hourly if hourly is not None else self._hourly_bars(ticker, "5d")
            quote["last_traded"] = self._last_traded_before_weekend(bars, weekend_day)
        return {
            "closes": closes,
            "currency": meta.get("currency"),
            "quote": quote,
            "closes_basis": basis,
        }

    @staticmethod
    def _daily_closes(df: Any) -> list[tuple[str, float]]:
        """`(date ISO, clôture)` d'un historique, lignes sans clôture écartées."""
        closes: list[tuple[str, float]] = []
        if df is None or df.empty:
            return closes
        for ts, close in zip(df.index, df["Close"]):
            if close is None:
                continue
            try:
                if isinstance(close, float) and close != close:  # NaN
                    continue
                value = float(close)
            except (TypeError, ValueError):
                continue
            try:
                iso = ts.isoformat() if hasattr(ts, "isoformat") else str(ts)
            except Exception:
                iso = str(ts)
            closes.append((iso, value))
        return closes

    def _listed_contract(
        self, ticker: Any, series_start: str, quote: dict[str, Any]
    ) -> tuple[list[tuple[str, float]], dict[str, Any]] | str:
        """Clôtures d'un an et identité du contrat que cote un symbole `…=F`.

        Mesuré le 2026-12-06 (`docs/phase0/matieres-echeances.md`) :
        `underlyingExchangeSymbol` nomme le contrat de la cotation officielle
        sur 9 symboles sur 9, et son historique couvre l'année de la série.
        Un contrat qui commence plus de 7 jours après elle (critère C3) est
        refusé : sa première ligne passerait pour celle de janvier.

        D148, mesuré le 2026-12-11 (`docs/phase0/contrat-cote.md`) : le champ
        peut nommer un AUTRE contrat que celui qui est coté (7 symboles sur 30,
        `BZ=F` compris). Le contrat n'est gardé que si sa cotation s'accorde à
        celle du symbole, veille ou cours, à 0,02 % ; sinon refusé.

        D149 : un refus rend le NOM de sa branche, servi dans
        `futures_contract_refusal` — les journaux de production ne se lisent
        pas d'ici.

        D296-a1, mesuré le 2026-12-29 (`docs/phase0/d296-requetes-par-symbole.md`) :
        les deux champs lus sont dans la `v7` 6 fois sur 6, dans `quoteSummary`
        0 fois sur 6 ; `.info` tirait les deux plus `fundamentals-timeseries`.
        Lue directement et non par `_quote._fetch_additional_info`, qui avale
        l'`HTTPError` en `None` : une source muette sortirait en
        `contract_not_named`.
        """
        try:
            info = self._v7_quote(ticker)
            symbol = info.get("underlyingExchangeSymbol")
            if not symbol:
                logger.warning("yfinance : contrat coté non nommé")
                return "contract_not_named"
            named = yf.Ticker(symbol, session=self.session)
            closes = self._daily_closes(named.history(period="1y"))
            meta = named.history_metadata or {}
        except Exception as e:  # noqa: BLE001 — absence nommée (`closes_basis`)
            logger.warning("yfinance contrat coté illisible : %s", e)
            return f"contract_read_error:{type(e).__name__}"
        if not closes:
            logger.warning("yfinance contrat %s : historique vide", symbol)
            return "contract_history_empty"
        if not (meta.get("previousClose") or meta.get("regularMarketPrice")):
            logger.warning("yfinance contrat %s : sans cotation", symbol)
            return "contract_quote_unavailable"
        if not any(
            quote.get(key)
            and meta.get(source)
            and abs(meta[source] - quote[key]) <= abs(quote[key]) * 0.0002
            for key, source in (("previous_close", "previousClose"), ("price", "regularMarketPrice"))
        ):
            logger.warning("yfinance contrat %s : ce n'est pas le contrat coté", symbol)
            return "other_contract_quoted"
        late = date.fromisoformat(closes[0][0][:10]) - date.fromisoformat(series_start[:10])
        if late.days > 7:
            logger.warning("yfinance contrat %s : %d jours de moins", symbol, late.days)
            return "contract_history_too_short"
        expires = info.get("expireIsoDate")
        return closes, {"symbol": symbol, "expires": expires[:10] if expires else None}

    @staticmethod
    def _v7_quote(ticker: Any) -> dict[str, Any]:
        """La cotation `v7` du seul symbole de `ticker`, `{}` s'il n'y figure pas.

        Par la session du service, donc par le limiteur Yahoo ; une `HTTPError`
        ou un « Too Many Requests » (`YFRateLimitError`) remonte. Le symbole
        d'un `yf.Ticker` est `.ticker` : `.symbol` n'existe pas, et le premier
        relevé sur le réseau a refusé les six contrats en `AttributeError`.
        """
        raw = ticker._data.get_raw_json(
            YAHOO_V7_QUOTE_URL, params={"symbols": ticker.ticker, "formatted": "false"}
        )
        results = ((raw or {}).get("quoteResponse") or {}).get("result") or []
        return next((r for r in results if r.get("symbol") == ticker.ticker), {})

    @staticmethod
    def _hourly_bars(ticker: Any, period: str) -> list[tuple[datetime, float]] | None:
        """Barres d'une heure `(début, clôture)`, `None` si la source ne répond pas."""
        try:
            df = ticker.history(period=period, interval="1h")
            return [
                (ts.to_pydatetime(), float(close))
                for ts, close in zip(df.index, df["Close"])
                if close == close  # NaN écarté
            ]
        except Exception as e:  # noqa: BLE001 — repli nommé (`closes_basis`, `discarded_quote`)
            logger.warning("yfinance barres d'une heure : %s", e)
            return None

    @staticmethod
    def _last_traded_before_weekend(
        bars: list[tuple[datetime, float]] | None, weekend_day: date
    ) -> dict | None:
        """Cours et heure du dernier échange du vendredi, lus en barres d'une heure."""
        bar = markets_enrichment.last_bar_before_weekly_close(bars or [], weekend_day)
        if bar is None:
            return None
        return {"price": bar[1], "time": int(bar[0].timestamp())}

    async def get_yahoo_quote_enriched(
        self, yahoo_ticker: str
    ) -> dict[str, Any] | None:
        """Quote enrichie : snapshot + perfs 5d/1mo/YTD + 52w + sparkline 30j.

        **Cachée PAR SYMBOLE, et c'est D292.** Mesuré le 2026-12-27 : un
        chargement de `/macro-context` émet **48 requêtes HTTP pour 9 symboles**
        (5,3 par symbole — une quote enrichie est un historique, une cotation et
        leurs dépendances, pas une requête). Sous le budget propre de Yahoo
        (`YAHOO_RATE_LIMIT_PER_SEC = 2.0`, rafale 8), l'attente théorique vaut
        `(48 - 8) / 2 = 20,00 s` et la durée mesurée **20,84 s** : la théorie et
        la mesure tombent à la seconde. La passerelle abandonne vers 24 s, et
        **ce sont ces trois secondes de marge qui font le 502**.

        Le budget **ne se desserre pas** — « on borne l'appelant, on ne desserre
        pas le budget », et Yahoo est un fournisseur sans contrat. Le seul
        correctif légitime est donc de **ne plus émettre ces requêtes**, et il
        est possible parce que `_market_snapshot` appelle CETTE MÊME fonction
        pour la page Marchés : **9 des 9 symboles de `/macro-context` sont déjà
        dans les snapshots indices et commodities**, au bit près. Les 48
        requêtes étaient payées deux fois pour un résultat identique.

        TTL `markets` (300 s) et **pas `quote` (60 s)** : à 60 s, l'entrée
        expirerait quatre fois pendant la vie du payload qui la contient, donc
        les 48 requêtes reviendraient quatre fois par TTL externe — le correctif
        ne corrigerait presque rien tout en ajoutant un étage. L'empilement est
        assumé et mesuré : **600 s au pire** pour une donnée servie, contre 300
        aujourd'hui. Les quatre versions de `macro_context` (`v4` à `v7`) ont
        toutes été posées pour des défauts de week-end et d'ouverture, jamais
        pour de la fraîcheur intrajournalière : ces pages servent un contexte,
        pas un carnet d'ordres.

        **Ce que ce cache ne répare pas** : le tout premier appelant, sur un
        cache réellement froid, paie encore ~21 s et reçoit encore un 502. Il le
        rend rare — une page sur trois, une fois par TTL au lieu de trois — il
        ne le fait pas disparaître. Inscrit en **D296**, et pas annoncé réparé.
        """
        cache_key = Cache.build_key(
            "yfinance",
            f"enriched_quote_{YFinanceService._ENRICHED_QUOTE_CACHE_VERSION}",
            yahoo_ticker,
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            # Plafonnée comme `_safe_call` (D304-3b). Un dépassement sort en
            # `None` comme tout échec ici : les deux appelants
            # (`_market_snapshot`, la route des positions) rendent `None` pour
            # toute exception, donc le lever ne changerait rien de servi.
            raw = await self._in_thread(
                self._sync_fetch_market_history, yahoo_ticker
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "yfinance enriched %s failed: %s", yahoo_ticker, e
            )
            return None
        if raw is None:
            return None
        if len(raw["closes"]) < 30:
            logger.warning(
                "yfinance %s : moins de 30 closes (%d), sparkline tronquée",
                yahoo_ticker,
                len(raw["closes"]),
            )
        payload = markets_enrichment.build_enriched_quote(
            yahoo_ticker,
            raw["closes"],
            raw["currency"],
            raw.get("quote"),
            raw.get("closes_basis", "daily_bar"),
        )
        # On ne cache QUE ce qui a abouti : les deux sorties `None` ci-dessus
        # (échec de lecture, source muette) retournent sans écrire. Sinon une
        # panne passagère de Yahoo serait servie 300 s à la page Marchés comme
        # à `/macro-context` — et un échec caché est indiscernable d'un symbole
        # qui n'existe pas. Même règle que `try_sources_chain` : un échec ne se
        # mémorise pas.
        if payload is not None:
            await self.cache.set(cache_key, payload, CACHE_TTL["markets"])
        return payload

    async def _market_snapshot(
        self, mapping: dict[str, str], *, sequential: bool = False
    ) -> dict[str, dict[str, Any] | None]:
        """Une quote enrichie par symbole, en parallèle — ou EN FILE.

        `sequential=True` est le mode du rafraîchissement de fond (PERF,
        `app/routes/markets.py`) : un symbole à la fois, donc **une seule**
        réservation en attente à tout instant dans `YAHOO_LIMITER`. En
        parallèle, les 32 symboles des trois bandeaux réservent ~160 créneaux
        d'un coup, soit ~80 s de file à 2 req/s, et toute page qui demande
        Yahoo pendant ce temps passe DERRIÈRE. En file, elle passe entre deux.
        """
        labels = list(mapping.keys())
        if sequential:
            results: list[Any] = []
            for k in labels:
                try:
                    results.append(await self.get_yahoo_quote_enriched(mapping[k]))
                except Exception as e:  # noqa: BLE001 — même contrat que gather
                    results.append(e)
        else:
            results = await asyncio.gather(
                *(self.get_yahoo_quote_enriched(mapping[k]) for k in labels),
                return_exceptions=True,
            )
        out: dict[str, dict[str, Any] | None] = {}
        for label, res in zip(labels, results):
            out[label] = None if isinstance(res, Exception) else res
        return out

    async def get_indices_snapshot(self, *, sequential: bool = False) -> dict[str, Any]:
        """Snapshot des indices mondiaux via yfinance (parallélisé)."""
        return await self._market_snapshot(self.YAHOO_INDICES, sequential=sequential)

    async def get_yfx_snapshot(self, *, sequential: bool = False) -> dict[str, Any]:
        """Snapshot forex via yfinance."""
        return await self._market_snapshot(self.YAHOO_FOREX, sequential=sequential)

    async def get_ycommodities_snapshot(self, *, sequential: bool = False) -> dict[str, Any]:
        """Snapshot commodities via yfinance."""
        return await self._market_snapshot(self.YAHOO_COMMODITIES, sequential=sequential)

    # --- Agrégat glissant (TTM), ajouté en fin de classe ---------------------
    #
    # `_TTM_CACHE_VERSION` entre dans le NAMESPACE, comme les familles
    # analystes : la forme stockée est celle des cadres BRUTS de Yahoo, et si
    # elle changeait, une entrée écrite avant resterait servie jusqu'à son TTL.

    _TTM_CACHE_VERSION = "v1"

    async def get_ttm_income_statement(self, symbol: str) -> dict[str, Any]:
        """`Ticker.ttm_income_stmt` aplati, sous son propre TTL (`fundamentals_ttm`).

        **Pas sous `fundamentals`** (7 jours) : un agrégat glissant change à
        chaque publication intermédiaire. Cf. le commentaire du TTL dans
        `app/config.py`.
        """

        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            return _df_to_dict(ticker.ttm_income_stmt)

        namespace = f"ttm_income_{self._TTM_CACHE_VERSION}"
        return await self._get_or_fetch(symbol, namespace, "fundamentals_ttm", _fetch)

    async def get_ttm_cashflow(self, symbol: str) -> dict[str, Any]:
        """`Ticker.ttm_cashflow` aplati, même TTL que le compte de résultat TTM.

        Mesuré le 2026-10-04 : ce cadre est VIDE là où le compte de résultat
        répond sur 2 cotations sur 31 hors US (`IBE.MC` et `RELIANCE.NS`). Le
        vide est relayé tel quel — c'est `yf_ttm` qui en fait un refus NOMMÉ, et
        non une levée qui effacerait le compte de résultat.
        """

        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            return _df_to_dict(ticker.ttm_cashflow)

        namespace = f"ttm_cashflow_{self._TTM_CACHE_VERSION}"
        return await self._get_or_fetch(symbol, namespace, "fundamentals_ttm", _fetch)

    async def get_fundamentals_ttm(self, symbol: str) -> dict[str, Any]:
        """Agrégat glissant des 19 concepts de FLUX, AVEC la preuve de sa fenêtre.

        Sept appels, et quatre d'entre eux ne servent qu'à PROUVER la fenêtre de
        douze mois : les deux cadres TTM portent une date d'arrêté mais ne
        déclarent jamais la durée qu'ils couvrent, et les cadres trimestriels et
        annuels sont les seules pièces qui permettent de la recomposer. Ils sont
        déjà cachés chacun sous sa clé (`fundamentals`, 7 jours ; `profile`,
        7 jours) : les mobiliser ici ne coûte **aucune** requête neuve quand le
        cache est chaud. Le mapping, les signes et la qualification de la
        fenêtre vivent dans `app/services/yf_ttm.py`.

        **Le 404 vient de `.info`, PAS des cadres TTM**, et c'est une mesure du
        2026-10-04 qui l'impose : sur un symbole inconnu, `ttm_income_stmt`,
        `ttm_cashflow`, `income_stmt` et `quarterly_income_stmt` rendent tous un
        cadre VIDE et **ne lèvent pas** — un ETF, un indice, une paire de
        devises et un ticker inexistant y sont indiscernables. Seul `.info`
        lève, et c'est `_http_status` qui y lit le 404 réel dans le
        `__context__` de l'`HTTPError` de curl_cffi. `get_info` est donc appelé
        SANS `return_exceptions`, pour que sa levée traverse.

        Lève `TickerNotFoundError` quand la source ne sert AUCUNE valeur : même
        sémantique que `get_fundamentals_long`, et elle laisse `try_sources`
        rendre un 404 plutôt qu'un 200 avec 19 concepts vides.
        """
        # `.info` d'abord et seul : c'est le seul appel dont la levée NOMME un
        # ticker introuvable. Le mettre dans le `gather` ferait qu'un cadre vide
        # arrivé plus vite déciderait à sa place.
        info = await self.get_info(symbol)
        (
            ttm_income,
            ttm_cashflow,
            quarterly_income,
            quarterly_cashflow,
            annual_income,
            annual_cashflow,
        ) = await asyncio.gather(
            self.get_ttm_income_statement(symbol),
            self.get_ttm_cashflow(symbol),
            self.get_financials(symbol, period="quarterly"),
            self.get_cashflow(symbol, period="quarterly"),
            self.get_financials(symbol, period="annual"),
            self.get_cashflow(symbol, period="annual"),
        )
        payload = yf_ttm.build_ttm(
            ttm_income,
            ttm_cashflow,
            quarterly_income,
            quarterly_cashflow,
            annual_income,
            annual_cashflow,
            info,
        )
        if not yf_ttm.has_value(payload):
            raise TickerNotFoundError()
        return payload
