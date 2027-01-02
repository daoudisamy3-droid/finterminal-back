"""Client Eurostat — inflation, chômage, PIB, production industrielle (lot P24, R130) et stocks de gaz (R170) par pays.

Gratuit, sans clé, usage commercial autorisé « provided the source is
acknowledged » : chaque réponse servie porte **« Source : Eurostat »**.
Mesure : `docs/parallele/vague1/mesure-eurostat.md` (2026-12-28).

Ce que ce client ajoute à la BCE déjà servie (`app/services/ecb.py`, zone euro
seule, qui reste la source de l'agrégat zone euro du tableau de bord) : **le
détail par pays** (38 à 46 zones selon le jeu) et **la production industrielle
européenne**, absente de FinTerminal jusqu'ici.

## Les pièges, tous mesurés le 2026-12-28

1. **`prc_hicp_manr` est FIGÉ à 2025-12** (titre « (1997-2025) »). L'inflation
   vivante est `prc_hicp_minr`, dimension **`coicop18`** (et non `coicop`),
   code **`TOTAL`** (et non `CP00`), à jour jusqu'à 2026-11.
2. **Jamais d'appel sans filtre** : `sts_inpr_m` sans filtre pèse 311 Mo.
   Chaque indicateur porte ses filtres dans `INDICATORS`, et `build_params`
   refuse d'en construire un sans eux. Le parseur refuse en plus toute
   réponse dont une dimension autre que `geo` et `time` a plus d'une valeur :
   un filtre perdu ne mélange jamais deux unités dans une série.
3. **Les codes de zone diffèrent d'un jeu à l'autre** : `EA21` est le seul
   présent dans les quatre, `EA20 ≠ EA21` (inflation 2026-11 : 3,6 contre
   3,7). Le code est gardé TEL QUEL, jamais fusionné avec un voisin.
4. **Trous dans `value`** : une période absente MANQUE du dictionnaire (elle
   n'est pas `null`). On indexe par la position calculée avec les pas des
   dimensions, jamais en zippant. Mesuré : 75 valeurs sur 90 cases dans la
   fixture d'inflation (les États-Unis n'ont aucune valeur depuis 2025-09),
   70 sur 75 dans celle du chômage (2026-11 publié pour d'autres pays seulement).
5. **Drapeaux de statut** (`p` provisoire, `b` rupture, `d` définition
   différente, `e` estimé, `i` imputé) gardés avec chaque valeur, avec leur
   libellé lu dans la réponse.
6. **Une zone inconnue du jeu ne lève pas d'erreur** : `une_rt_m` filtré sur
   `geo=EA20` rend 200 avec `value: {}` et `size` à 0 sur `geo`. Zéro
   observation est donc traité comme un échec nommé (`empty_response`).
7. Les grosses extractions passent en asynchrone : `{"warning": {"status":
   413, ...}}` dans un corps 200. Non atteint sur nos appels filtrés (230 Ko
   au plus), mais reconnu (`asynchronous_response`) plutôt que lu comme vide.

Comme les autres clients du dépôt, celui-ci **ne lève jamais** : il rend
`(None, raison)` et journalise un avertissement.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    EUROSTAT_BASE_URL,
    EUROSTAT_RATE_BURST,
    EUROSTAT_RATE_LIMIT_PER_SEC,
)
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

SOURCE = "eurostat"
ATTRIBUTION = "Source : Eurostat"
LICENCE_URL = "https://ec.europa.eu/eurostat/web/main/help/copyright-notice"

# User-Agent générique : aucun nom, aucun contact.
_UA = "FinTerminal/1.0"

# Budget PROPRE : aucune limite de débit écrite par Eurostat (guide de l'API lu
# le 2026-12-28 : ni « rate limit », ni « quota », ni « 429 »). Une sanction
# inconnue se paie plus cher qu'un débit bridé, même prudence que la Bundesbank.
EUROSTAT_LIMITER = RateLimiter(EUROSTAT_RATE_LIMIT_PER_SEC, capacity=EUROSTAT_RATE_BURST)

_CACHE_VERSION = "v1"

FREQUENCY_LABELS = {"M": "monthly", "Q": "quarterly"}


@dataclass(frozen=True)
class Indicator:
    """Un indicateur servi : le jeu Eurostat et les filtres qui le réduisent à UNE série par zone."""

    key: str
    dataset: str
    filters: tuple[tuple[str, str], ...]
    frequency: str  # "M" ou "Q", celle que le jeu doit rendre
    label: str
    # Âge maximal de la DERNIÈRE PÉRIODE, en jours depuis la fin de la période.
    # Délais mesurés le 2026-12-28 : inflation 17 j, chômage 52 j, production
    # industrielle 47 j, PIB 84 j. Le seuil laisse un mois de marge au-dessus
    # du cycle normal (délai + une période entière, juste avant la publication
    # suivante) ; au-delà, le jeu est peut-être figé (piège 1).
    max_period_age_days: int


INDICATORS: dict[str, Indicator] = {
    "inflation": Indicator(
        key="inflation",
        dataset="prc_hicp_minr",
        filters=(("coicop18", "TOTAL"), ("unit", "RCH_A")),
        frequency="M",
        label="Inflation IPCH, glissement annuel (%)",
        max_period_age_days=80,
    ),
    "unemployment": Indicator(
        key="unemployment",
        dataset="une_rt_m",
        filters=(("s_adj", "SA"), ("age", "TOTAL"), ("sex", "T"), ("unit", "PC_ACT")),
        frequency="M",
        label="Taux de chômage, CVS (% de la population active)",
        max_period_age_days=110,
    ),
    "gdp": Indicator(
        key="gdp",
        dataset="namq_10_gdp",
        filters=(("unit", "CLV_PCH_SM"), ("s_adj", "SCA"), ("na_item", "B1GQ")),
        frequency="Q",
        label="PIB en volume, variation sur un an (%), CVS-CJO",
        # 84 j de délai + 92 j de trimestre = 176 j juste avant la publication suivante.
        max_period_age_days=200,
    ),
    "industrial_production": Indicator(
        key="industrial_production",
        dataset="sts_inpr_m",
        filters=(
            ("indic_bt", "PRD"),
            ("nace_r2", "B-D"),
            ("s_adj", "SCA"),
            ("unit", "I21"),
        ),
        frequency="M",
        label="Production industrielle hors construction (B-D), indice 2021=100, CVS-CJO",
        max_period_age_days=110,
    ),
    # Stocks de gaz naturel (R170, lot P22 ; Phase 0 `docs/phase0/p22-gaz-europe.md`).
    # Un STOCK absolu en millions de m³, jamais un taux de remplissage : le jeu ne
    # publie aucune capacité. Un 0 publié (CY, EE, LU : aucun stockage) reste un 0.
    # Délai mesuré le 2027-01-02 : 2026-11 publié le 2026-12-21 (21 j), DE, LT,
    # NL et SE un mois plus tard ; 21 j + 31 j de mois + un mois de marge.
    "gas_storage": Indicator(
        key="gas_storage",
        dataset="nrg_stk_gasm",
        filters=(("stk_flow", "STKCL_NAT"), ("unit", "MIO_M3")),
        frequency="M",
        label="Stock de gaz naturel en fin de mois, territoire national (millions de m³)",
        max_period_age_days=85,
    ),
}


class UnfilteredRequestError(ValueError):
    """Un appel sans les filtres de l'indicateur : il pèserait jusqu'à 311 Mo."""


def build_params(indicator: Indicator, *, since: str | None = None) -> list[tuple[str, str]]:
    """Les paramètres de l'appel, filtres de l'indicateur COMPRIS — toujours.

    Liste de couples et non dictionnaire : l'API répète `geo=` pour plusieurs
    zones, et un dictionnaire ne le pourrait pas (aucune zone n'est filtrée
    ici : on prend toutes celles que le jeu publie).
    """
    if not indicator.filters:
        raise UnfilteredRequestError(indicator.dataset)
    params = [("format", "JSON"), ("lang", "EN"), *indicator.filters]
    if since:
        params.append(("sinceTimePeriod", since))
    return params


# ---------------------------------------------------------------------------
# Périodes
# ---------------------------------------------------------------------------


def period_start(period: str) -> date:
    """`2026-11` → 2026-11-01 ; `2026-Q3` → 2026-07-01. Lève `ValueError` sinon."""
    if "-Q" in period:
        year, q = period.split("-Q")
        return date(int(year), 3 * (int(q) - 1) + 1, 1)
    year, month = period.split("-")
    return date(int(year), int(month), 1)


def period_end(period: str) -> date:
    """Dernier jour de la période (`2026-Q3` → 2026-09-30)."""
    start = period_start(period)
    months = 3 if "-Q" in period else 1
    m = start.month - 1 + months
    nxt = date(start.year + m // 12, m % 12 + 1, 1)
    return date.fromordinal(nxt.toordinal() - 1)


def shift_period(period: str, steps: int) -> str:
    """Recule (ou avance) d'un nombre de périodes de la même fréquence."""
    if "-Q" in period:
        year, q = period.split("-Q")
        idx = int(year) * 4 + int(q) - 1 + steps
        return f"{idx // 4}-Q{idx % 4 + 1}"
    year, month = period.split("-")
    idx = int(year) * 12 + int(month) - 1 + steps
    return f"{idx // 12}-{idx % 12 + 1:02d}"


# ---------------------------------------------------------------------------
# Parseur JSON-stat 2.0
# ---------------------------------------------------------------------------


def _ordered_codes(category: dict[str, Any]) -> list[str]:
    index = category.get("index")
    if isinstance(index, dict):
        return [c for c, _ in sorted(index.items(), key=lambda kv: kv[1])]
    if isinstance(index, list):
        return list(index)
    return []


def parse_jsonstat(payload: Any, indicator: Indicator) -> tuple[dict[str, Any] | None, str | None]:
    """Réponse JSON-stat → observations à plat, ou `(None, raison)`.

    Rend `{"dataset", "label", "updated", "unit", "unit_label", "frequency",
    "status_labels", "observations": [...]}` où chaque observation porte
    `geo`, `geo_label`, `period`, `value`, `status`.
    """
    if not isinstance(payload, dict):
        return None, "invalid_payload"
    warning = payload.get("warning")
    if isinstance(warning, dict) and warning.get("status") == 413:
        return None, "asynchronous_response"
    if "error" in payload and "value" not in payload:
        return None, "api_error"
    ids = payload.get("id")
    sizes = payload.get("size")
    dims = payload.get("dimension")
    values = payload.get("value")
    if not (isinstance(ids, list) and isinstance(sizes, list) and isinstance(dims, dict)):
        return None, "invalid_payload"
    if len(ids) != len(sizes) or "geo" not in ids or "time" not in ids:
        return None, "invalid_payload"

    codes = {d: _ordered_codes((dims.get(d) or {}).get("category") or {}) for d in ids}
    # Piège 2 : toute dimension hors `geo`/`time` doit être réduite à une valeur.
    for d, n in zip(ids, sizes):
        if d not in ("geo", "time") and n != 1:
            return None, f"unfiltered_dimension:{d}"
    wanted = dict(indicator.filters)
    for d, expected in wanted.items():
        if codes.get(d) != [expected]:
            return None, f"filter_not_applied:{d}"
    freq_codes = codes.get("freq") or [indicator.frequency]
    if freq_codes != [indicator.frequency]:
        return None, "unexpected_frequency"

    # Pas (strides) des dimensions : la position d'une case est la somme des
    # index pondérés, la dernière dimension variant le plus vite.
    strides = [1] * len(sizes)
    for i in range(len(sizes) - 2, -1, -1):
        strides[i] = strides[i + 1] * sizes[i + 1]
    g, t = ids.index("geo"), ids.index("time")

    if isinstance(values, list):  # forme dense, autorisée par JSON-stat
        values = {str(i): v for i, v in enumerate(values) if v is not None}
    if not isinstance(values, dict):
        return None, "invalid_payload"
    status = payload.get("status") or {}
    if isinstance(status, list):
        status = {str(i): s for i, s in enumerate(status) if s}

    geo_labels = ((dims["geo"].get("category") or {}).get("label")) or {}
    observations: list[dict[str, Any]] = []
    for gi, geo in enumerate(codes["geo"]):
        for ti, period in enumerate(codes["time"]):
            pos = str(gi * strides[g] + ti * strides[t])
            raw = values.get(pos)
            if raw is None:  # piège 4 : absente, jamais zéro
                continue
            try:
                period_start(period)
            except ValueError:
                return None, f"unreadable_period:{period}"
            observations.append(
                {
                    "geo": geo,
                    "geo_label": geo_labels.get(geo),
                    "period": period,
                    "value": float(raw),
                    "status": status.get(pos) or None,
                }
            )
    if not observations:
        return None, "empty_response"

    unit_code = wanted.get("unit")
    unit_cat = ((dims.get("unit") or {}).get("category") or {}).get("label") or {}
    status_labels = ((payload.get("extension") or {}).get("status") or {}).get("label") or {}
    return {
        "dataset": indicator.dataset,
        "label": payload.get("label"),
        "updated": payload.get("updated"),
        "unit": unit_code,
        "unit_label": unit_cat.get(unit_code) if unit_code else None,
        "frequency": FREQUENCY_LABELS[indicator.frequency],
        "status_labels": status_labels,
        "observations": observations,
    }, None


def parse_updated(raw: str | None) -> datetime | None:
    """`2026-12-17T11:00:00+0100` → datetime avec fuseau, ou `None`."""
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            return None


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


class EurostatClient:
    """Wrapper async de l'API Statistics d'Eurostat (JSON-stat 2.0)."""

    def __init__(self, cache: Cache | None = None, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or EUROSTAT_LIMITER
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=10.0),
            headers={"User-Agent": _UA, "Accept": "application/json"},
            follow_redirects=True,
        ), "eurostat")

    async def close(self) -> None:
        await self.client.aclose()

    async def fetch(
        self, key: str, *, since: str | None = None, use_cache: bool = True
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Observations d'un indicateur, toutes zones, depuis `since` (période) ou depuis l'origine.

        `use_cache=False` pour le job : il doit lire ce qu'Eurostat publie
        aujourd'hui, pas une entrée Redis de six heures.
        """
        indicator = INDICATORS.get(key)
        if indicator is None:
            return None, "unknown_indicator"
        params = build_params(indicator, since=since)
        cache_key = None
        if self.cache is not None and use_cache:
            cache_key = Cache.build_key(
                "eurostat", _CACHE_VERSION, indicator.dataset, since or "all"
            )
            cached = await self.cache.get(cache_key)
            if isinstance(cached, dict) and cached.get("observations"):
                return cached, None

        url = f"{EUROSTAT_BASE_URL}/{indicator.dataset}"
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url, params=params)
        except httpx.TimeoutException as e:
            logger.warning("eurostat %s timeout : %s", indicator.dataset, type(e).__name__)
            return None, "timeout"
        except httpx.RequestError as e:
            logger.warning("eurostat %s erreur réseau : %s", indicator.dataset, type(e).__name__)
            return None, "network_error"
        if resp.status_code >= 400:
            logger.warning("eurostat %s HTTP %s", indicator.dataset, resp.status_code)
            return None, f"http_{resp.status_code}"
        try:
            payload = resp.json()
        except ValueError:
            logger.warning("eurostat %s réponse non JSON", indicator.dataset)
            return None, "invalid_payload"
        parsed, reason = parse_jsonstat(payload, indicator)
        if parsed is None:
            logger.warning("eurostat %s illisible : %s", indicator.dataset, reason)
            return None, reason
        if cache_key is not None:
            await self.cache.set(cache_key, parsed, CACHE_TTL["macro"])
        return parsed, None
