"""Client du Trésor américain — Fiscal Data (`api.fiscaldata.treasury.gov`).

Lot P25, ligne de file R127. Mesure : `docs/parallele/vague1/mesure-treasury-fiscal-data.md`
(28/12/2026).

Deux jeux branchés
------------------
- `debt_to_penny` : la dette fédérale totale, quotidienne (jours ouvrés),
  depuis le 1993-04-01, et ses deux parts (détenue par le public,
  intragouvernementale). Trois séries : `debt_total`, `debt_held_public`,
  `debt_intragov`. Dollars, au cent près.
- `interest_expense` : la charge d'intérêts MENSUELLE de la dette, depuis
  2010-05, en ~38 lignes par mois (47 libellés distincts sur l'historique).
  Une série par ligne publiée, identifiée par ses trois libellés.
  **Le jeu ne publie AUCUN total** : celui que la route sert est calculé par
  nous et le dit.

Écartés, et pourquoi
--------------------
- Le solde du TGA (DTS) : FRED le sert déjà (`WDTGAL`, identique au million
  près le mercredi, mesuré).
- Les adjudications (`auctions_query`) : 117 champs par ligne, 33 Mo pour
  10 000 lignes, et **rien publié depuis le 2026-10-15** à la mesure. Pas
  « simple » au sens de la consigne : laissées pour un lot à part.

Pièges codés ici (tous mesurés)
-------------------------------
- Tous les montants sont des CHAÎNES, et l'absence vaut la chaîne `"null"`,
  pas le `null` JSON : `parse_amount` rend `None`, jamais 0.
- Les parts public / intragouvernemental valent `"null"` sur 2 958 dates :
  toutes celles d'avant le 1997-09-30, puis par intermittence jusqu'au
  2005-03-30 (seul le total est publié ces jours-là).
- `page[size]` plafonne à 10 000 (20 000 rend un 404, pas un 400) : on pagine.
- Une page qui manque fait échouer TOUT l'appel (`None`) : un historique à
  moitié lu ressemblerait à un historique complet.

Contrat d'erreur : ce client ne lève jamais ; panne = `None` + `logger.warning`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    TREASURY_FISCAL_BASE_URL,
    TREASURY_FISCAL_RATE_BURST,
    TREASURY_FISCAL_RATE_LIMIT_PER_SEC,
)
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

TREASURY_FISCAL_LIMITER = RateLimiter(
    TREASURY_FISCAL_RATE_LIMIT_PER_SEC, capacity=TREASURY_FISCAL_RATE_BURST
)

SOURCE = "treasury_fiscal_data"
CACHE_VERSION = "v1"
#: Plafond mesuré de `page[size]` (20 000 rend 404).
PAGE_SIZE = 10_000
#: Garde-fou contre une pagination qui ne finirait pas : 8 461 lignes de dette
#: et 7 435 d'intérêts au 2026-12-28 tiennent chacune dans une page.
MAX_PAGES = 20

DATASET_DEBT = "debt_to_penny"
DATASET_INTEREST = "interest_expense"

ENDPOINTS: dict[str, str] = {
    DATASET_DEBT: "/v2/accounting/od/debt_to_penny",
    DATASET_INTEREST: "/v2/accounting/od/interest_expense",
}

UNIT_USD = "USD"
FREQ_DAILY = "daily_business_days"
FREQ_MONTHLY = "monthly"

#: série -> (champ du jeu, libellé publié par la source)
DEBT_SERIES: dict[str, tuple[str, str]] = {
    "debt_total": ("tot_pub_debt_out_amt", "Total Public Debt Outstanding"),
    "debt_held_public": ("debt_held_public_amt", "Debt Held by the Public"),
    "debt_intragov": ("intragov_hold_amt", "Intragovernmental Holdings"),
}

INTEREST_PREFIX = "interest_expense|"
_INTEREST_LABEL_FIELDS = ("expense_catg_desc", "expense_group_desc", "expense_type_desc")


@dataclass(frozen=True)
class TreasuryValue:
    """Une valeur publiée, prête à écrire. `value` n'est jamais `None` ici :
    une absence n'est pas une valeur, elle est comptée à part."""

    dataset: str
    series_id: str
    value_date: date
    value: Decimal
    unit: str
    frequency: str


def parse_amount(raw: Any) -> Decimal | None:
    """Montant publié en chaîne -> `Decimal` exact. `"null"`, vide ou illisible -> `None`."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() == "null":
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def interest_series_id(row: dict[str, Any]) -> str | None:
    """`interest_expense|<catégorie>|<groupe>|<type>`, les libellés tels que publiés."""
    parts = [str(row.get(f) or "").strip() for f in _INTEREST_LABEL_FIELDS]
    if not all(parts):
        return None
    return INTEREST_PREFIX + "|".join(parts)


def interest_category(series_id: str) -> str:
    """La catégorie publiée (premier libellé) d'une série d'intérêts."""
    return series_id[len(INTEREST_PREFIX):].split("|", 1)[0]


def parse_debt_rows(rows: list[dict[str, Any]]) -> tuple[list[TreasuryValue], dict[str, int]]:
    """Lignes de `debt_to_penny` -> valeurs, et le nombre d'absences par série."""
    values: list[TreasuryValue] = []
    absent: dict[str, int] = {s: 0 for s in DEBT_SERIES}
    for row in rows:
        try:
            day = date.fromisoformat(str(row.get("record_date")))
        except ValueError:
            continue
        for series_id, (field, _label) in DEBT_SERIES.items():
            amount = parse_amount(row.get(field))
            if amount is None:
                absent[series_id] += 1
                continue
            values.append(
                TreasuryValue(DATASET_DEBT, series_id, day, amount, UNIT_USD, FREQ_DAILY)
            )
    return values, absent


def parse_interest_rows(
    rows: list[dict[str, Any]],
) -> tuple[list[TreasuryValue], dict[str, int]]:
    """Lignes de `interest_expense` -> une valeur par ligne (montant DU MOIS).

    `fytd_expense_amt` (cumul de l'exercice) n'est pas repris : il se déduit
    des mois et le stocker doublerait la table pour une même information.
    """
    values: list[TreasuryValue] = []
    absent: dict[str, int] = {}
    for row in rows:
        series_id = interest_series_id(row)
        try:
            day = date.fromisoformat(str(row.get("record_date")))
        except ValueError:
            continue
        if series_id is None:
            continue
        amount = parse_amount(row.get("month_expense_amt"))
        if amount is None:
            absent[series_id] = absent.get(series_id, 0) + 1
            continue
        values.append(
            TreasuryValue(DATASET_INTEREST, series_id, day, amount, UNIT_USD, FREQ_MONTHLY)
        )
    return values, absent


PARSERS = {DATASET_DEBT: parse_debt_rows, DATASET_INTEREST: parse_interest_rows}


class TreasuryFiscalClient:
    """Client async de Fiscal Data. `limiter` injectable pour les tests seulement."""

    def __init__(
        self,
        cache: Cache,
        limiter: RateLimiter | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.cache = cache
        self.limiter = limiter or TREASURY_FISCAL_LIMITER
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=10.0),
            headers={"Accept": "application/json", "User-Agent": "FinTerminal"},
            transport=transport,
        ), "treasury")

    async def close(self) -> None:
        await self.client.aclose()

    async def _get_page(self, dataset: str, params: dict[str, Any]) -> dict[str, Any] | None:
        url = f"{TREASURY_FISCAL_BASE_URL}{ENDPOINTS[dataset]}"
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url, params=params)
        except httpx.TimeoutException as e:
            logger.warning("treasury %s timeout: %s", dataset, type(e).__name__)
            return None
        except httpx.RequestError as e:
            logger.warning("treasury %s erreur réseau: %s", dataset, type(e).__name__)
            return None
        if resp.status_code != 200:
            logger.warning("treasury %s HTTP %s", dataset, resp.status_code)
            return None
        try:
            body = resp.json()
        except Exception:  # noqa: BLE001
            logger.warning("treasury %s corps non JSON", dataset)
            return None
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            logger.warning("treasury %s forme inattendue", dataset)
            return None
        return body

    async def fetch_rows(
        self, dataset: str, since: date | None = None
    ) -> list[dict[str, Any]] | None:
        """Toutes les lignes du jeu depuis `since` (tout l'historique si `None`).

        Tri par date croissante, pages de 10 000. `None` si UNE page manque.
        Un résultat vide n'est pas mis en cache.
        """
        since_key = since.isoformat() if since else "all"
        cache_key = Cache.build_key("treasury", CACHE_VERSION, dataset, since_key)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        rows: list[dict[str, Any]] = []
        page = 1
        while True:
            params: dict[str, Any] = {
                "sort": "record_date",
                "page[size]": PAGE_SIZE,
                "page[number]": page,
            }
            if since is not None:
                params["filter"] = f"record_date:gte:{since.isoformat()}"
            body = await self._get_page(dataset, params)
            if body is None:
                return None
            rows.extend(body["data"])
            meta = body.get("meta") or {}
            total_pages = meta.get("total-pages")
            if not isinstance(total_pages, int) or page >= total_pages:
                break
            page += 1
            if page > MAX_PAGES:
                logger.warning("treasury %s : plus de %s pages, arrêt", dataset, MAX_PAGES)
                return None
        if rows:
            await self.cache.set(cache_key, rows, CACHE_TTL["treasury_fiscal"])
        return rows
