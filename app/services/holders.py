"""Holders v2 — Smart Money brique 2.

Composite : breadth institutionnelle 13F pré-calculée depuis les jeux
structurés SEC (table `thirteenf_breadth`, alimentée par
`scripts/refresh_13f.py`) + top détenteurs et % institutionnel via yfinance.

FMP est sorti du chemin 13F : son endpoint `institutional-ownership` est
verrouillé sur le plan souscrit (« Restricted Endpoint »), et l'audit a montré
qu'il n'a jamais répondu en production — 100 % des tickers dégradaient sur
yfinance avec un verdict null.

Discipline (invariants PR-A / PR #19) :
- `null ≠ 0` : 0 = variation nulle mesurée (BREADTH_STABLE) ; null = donnée
  manquante ou couverture insuffisante (verdict null).
- La source annoncée est la source RÉELLE, champ par champ.
- Signal = BREADTH (nombre d'institutions détentrices), PAS un net flow en
  actions. Vocabulaire distinct du flux insiders, cf. `app/services/thirteenf.py`.
- Tout changement de forme du payload ⇒ bump de `_CACHE_KEY_VERSION`.
"""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.cache import Cache
from app.config import CACHE_TTL
from app.db.models import ThirteenFBreadth
from app.routing import is_us_ticker
from app.services.thirteenf import (
    SOURCE_SEC_BULK,
    compute_breadth_signal,
    period_to_label,
)
from app.services.yfinance_service import YFinanceService

logger = logging.getLogger(__name__)

SOURCE_YFINANCE = "yfinance"

# Limites top holders côté yfinance
TOP_INSTITUTIONAL_LIMIT = 15
TOP_MUTUALFUND_LIMIT = 10

# v3 : passage de l'agrégat FMP 13F à la breadth SEC pré-calculée. La forme du
# payload change (nouveaux champs de signal, `sources` par champ), donc la clé
# doit changer — sinon les tickers déjà chauds serviraient l'ancienne forme
# pendant 7 jours (cf. PR #19).
# v4 : `data.breadth_unavailable_reason` entre dans la forme (ouverture de
# l'endpoint hors US, lot 7b). Sans bump, tout ticker déjà chaud servirait
# l'ancienne forme pendant les 7 jours du TTL — le cas de la PR #18.
# v5 : `aggregate.insiders_ownership_pct` et sa raison (D97).
# v6 (D265) : la FORME des lignes de détenteur change. `value_usd` ne porte plus
# le montant que si la devise de cotation est le dollar — mesuré sur AIXA.DE, il
# servait des EUROS sous un nom qui dit dollars, 11 lignes sur 11, et un lecteur
# s'y trompait de 14,48 %. `value` + `value_currency` portent désormais la
# vérité, `holder_row_units` nomme l'unité de chaque champ, et la part
# institutionnelle a sa raison d'absence. Un payload déjà en cache aurait servi
# l'ancienne forme pendant les 7 jours du TTL.
_CACHE_KEY_VERSION = "v6"

#: D97 — la part des initiés, absente ou refusée. Hors de [0, 1], la fraction
#: n'est pas bornée : elle sort `null` (0 cas sur 21 au panel du 2026-12-05).
INSIDERS_NOT_PUBLISHED = "not_published_by_source"
INSIDERS_OUT_OF_BOUNDS = "out_of_bounds"
#: Le relevé `info` a levé : on ne sait pas si Yahoo publie le chiffre.
INSIDERS_SOURCE_FAILED = "source_unavailable"

# D265 : pourquoi `value_usd` n'est pas servi. Trois causes distinctes, parce
# qu'elles se corrigent différemment : la source ne publie pas le montant, elle
# le publie dans une AUTRE devise (le cas mesuré, et de loin le plus fréquent
# hors US), ou on ne sait pas dans quelle devise il est libellé.
VALUE_NOT_PUBLISHED = "not_published_by_source"
VALUE_NOT_IN_USD = "value_is_not_in_usd"
VALUE_CURRENCY_UNKNOWN = "quote_currency_unknown"

#: L'unité de chaque champ d'une ligne de détenteur, SERVIE à côté d'elles.
#: `pct_out` est une FRACTION là où `institutional_ownership_pct` et
#: `insiders_ownership_pct` du même payload sont des POURCENTAGES — mesuré sur
#: `AIXA.DE` : `pct_out` 0,0146 pour 1,46 %, à côté d'un 63,106 qui vaut
#: 63,106 %. Deux conventions dans une seule réponse, et rien ne les disait.
HOLDER_ROW_UNITS: dict[str, str] = {
    "shares": "shares",
    "pct_out": "fraction",
    "value": "quote_currency",
    "value_usd": "USD",
}


# ---------------------------------------------------------------------------
# Helpers de conversion
# ---------------------------------------------------------------------------


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _money_to_float(value: Any) -> float | None:
    """Decimal-safe pour les montants ; float final pour sérialisation JSON."""
    if value is None:
        return None
    try:
        return float(Decimal(str(value)))
    except Exception:  # noqa: BLE001
        return None


def insiders_pct(held: Any) -> tuple[float | None, str | None]:
    """`heldPercentInsiders` (fraction) -> (pourcentage, raison d'absence).

    Yahoo y compte aussi les gros actionnaires : OXY à 26,8 % le 2026-12-05,
    quand son proxy donne ≈ 0,5 % à tout le groupe des dirigeants et 32,43 %
    à Berkshire (`docs/phase0/part-dirigeants.md`). Servi tel quel, jamais
    retraité : c'est la nature du chiffre, dite par les consommateurs.
    """
    if held is None:
        return None, INSIDERS_NOT_PUBLISHED
    if (
        isinstance(held, bool)
        or not isinstance(held, (int, float))
        or not math.isfinite(held)
        or not 0 <= held <= 1
    ):
        return None, INSIDERS_OUT_OF_BOUNDS
    return float(held) * 100.0, None


def institutional_pct(held: Any) -> tuple[float | None, str | None]:
    """`heldPercentInstitutions` (fraction) -> (pourcentage, raison d'absence).

    D265. Cette part était convertie par un `* 100.0` nu, sans aucune des
    gardes que sa voisine `insiders_pct` applique depuis le lot des initiés :
    un booléen, un `inf`, un `NaN` ou une fraction hors de [0, 1] passaient et
    sortaient en pourcentage. Deux champs du MÊME relevé Yahoo, servis côte à
    côte dans le même bloc `aggregate`, avec deux niveaux d'exigence.

    Les deux fonctions sont volontairement jumelles, pas fusionnées : leurs
    raisons d'absence sont celles de LEUR champ, et une seule fonction
    partagée ferait croire que les deux chiffres mesurent la même population —
    ce que la notice de l'outil prend soin de démentir.
    """
    if held is None:
        return None, INSIDERS_NOT_PUBLISHED
    if (
        isinstance(held, bool)
        or not isinstance(held, (int, float))
        or not math.isfinite(held)
        or not 0 <= held <= 1
    ):
        return None, INSIDERS_OUT_OF_BOUNDS
    return float(held) * 100.0, None


def apply_quote_currency(
    rows: list[dict[str, Any]], currency: str | None
) -> list[dict[str, Any]]:
    """Nomme la DEVISE de `value`, et refuse de la servir sous un nom faux.

    D265. `value_usd` portait la colonne `Value` de Yahoo **dans la devise de
    cotation, sans conversion**, et cette route sert l'étranger depuis le lot
    7b. Mesuré en production le 2026-12-25 sur `AIXA.DE` : les **11 lignes sur
    11** donnent exactement **30,12** par action, soit au centime le cours que
    `ticker_quote` sert **en EUROS** (écart maximal 0,0030 %). Un lecteur qui
    croit lire des dollars se trompe de **14,48 %**.

    Deux règles, et la seconde est celle du dépôt :

    1. **On NOMME, on ne convertit pas.** Convertir demanderait un taux à la
       DATE DE CHAQUE DÉCLARATION — les lignes mesurées s'étalent du
       2026-06-30 au 2026-10-31 — et un montant converti ressemble trait pour
       trait à un montant publié. Même arbitrage que la devise de présentation
       de `/fundamentals/long`.
    2. **`value_usd` n'est PLUS servi quand la devise n'est pas le dollar.**
       Le flanquer d'un avertissement ne suffirait pas : « le lecteur retient
       le chiffre, pas l'astérisque » (doctrine de `/governance`). Il sort
       `null` avec sa raison, et `value` + `value_currency` portent la vérité.

    Devise inconnue : `value` est servi, `value_currency` est `null` et
    `value_usd` se refuse — on ne sait pas dans quoi le montant est libellé,
    donc on ne peut pas affirmer que ce sont des dollars.
    """
    devise = (currency or "").strip().upper() or None
    for row in rows:
        montant = row.pop("value_usd", None)
        row["value"] = montant
        row["value_currency"] = devise
        if montant is None:
            row["value_usd"] = None
            row["value_usd_unavailable_reason"] = VALUE_NOT_PUBLISHED
        elif devise == "USD":
            row["value_usd"] = montant
            row["value_usd_unavailable_reason"] = None
        elif devise is None:
            row["value_usd"] = None
            row["value_usd_unavailable_reason"] = VALUE_CURRENCY_UNKNOWN
        else:
            row["value_usd"] = None
            row["value_usd_unavailable_reason"] = VALUE_NOT_IN_USD
    return rows


def _stringify_date(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()[:10]
        except Exception:  # noqa: BLE001
            return str(value)[:10]
    return str(value)[:10] or None


# ---------------------------------------------------------------------------
# Fetchers
# ---------------------------------------------------------------------------


async def _fetch_breadth(symbol: str, session_factory: Any) -> dict[str, Any] | None:
    """Dernière ligne `thirteenf_breadth` du symbole. None sans base ou sans ligne.

    Lève si la lecture échoue : « pas de ligne » et « pas lu » ne sont pas le
    même fait. L'appelant dégrade, l'endpoint ne tombe pas.
    """
    if session_factory is None:
        logger.info("holders %s : pas de base configurée, breadth 13F absente", symbol)
        return None
    async with session_factory() as session:
        row = (
            await session.execute(
                select(ThirteenFBreadth)
                .where(ThirteenFBreadth.symbol == symbol)
                .order_by(ThirteenFBreadth.period.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    return row.to_dict() if row is not None else None


async def _fetch_yfinance_block(
    symbol: str, yfinance: YFinanceService
) -> dict[str, Any]:
    """Agrégat yfinance + top institutional + top mutualfund en parallèle.

    Robuste aux exceptions : champ par champ, jamais d'exception remontée.
    `leg_failed` dit qu'au moins une jambe a levé : un vide de panne et un vide
    répondu se ressemblent dans le payload, pas pour le cache.
    """
    failed: list[str] = []

    async def _info_pct() -> tuple[
        tuple[float | None, str | None], tuple[float | None, str | None], str | None
    ]:
        # Un seul relevé pour les deux parts, les initiés ET la devise.
        #
        # D265 : la devise vient de CE relevé-ci, jamais du suffixe du symbole.
        # `.L` porte des lignes en GBP, en GBp et en USD — c'est la leçon des
        # sous-unités de `total_return.py`, et elle ne coûte ici aucun appel de
        # plus puisque `get_info` est déjà dans le chemin.
        try:
            info = await yfinance.get_info(symbol)
            held = info.get("heldPercentInstitutions") if info else None
            return (
                institutional_pct(held),
                insiders_pct(info.get("heldPercentInsiders") if info else None),
                (info.get("currency") if info else None),
            )
        except Exception as e:  # noqa: BLE001
            logger.info("holders yfinance info %s indispo : %s", symbol, e)
            failed.append("info")
            return (
                (None, INSIDERS_SOURCE_FAILED),
                (None, INSIDERS_SOURCE_FAILED),
                None,
            )

    async def _top_inst() -> list[dict[str, Any]]:
        try:
            rows = await yfinance.get_institutional_holders(symbol)
        except Exception as e:  # noqa: BLE001
            logger.info("holders yfinance inst %s indispo : %s", symbol, e)
            failed.append("inst")
            return []
        return _normalize_yf_holders(rows, TOP_INSTITUTIONAL_LIMIT)

    async def _top_mf() -> list[dict[str, Any]]:
        try:
            rows = await yfinance.get_mutualfund_holders(symbol)
        except Exception as e:  # noqa: BLE001
            logger.info("holders yfinance mf %s indispo : %s", symbol, e)
            failed.append("mf")
            return []
        return _normalize_yf_holders(rows, TOP_MUTUALFUND_LIMIT)

    (
        (pct, pct_reason),
        (insiders, insiders_reason),
        currency,
    ), inst, mf = await asyncio.gather(_info_pct(), _top_inst(), _top_mf())
    # La devise est appliquée APRÈS le rassemblement : les trois jambes partent
    # en parallèle, donc le normaliseur des lignes ne peut pas la connaître
    # pendant qu'il travaille. L'appliquer ici garde l'unique `get_info` du
    # chemin et n'ajoute aucun aller-retour.
    return {
        "institutional_ownership_pct": pct,
        "institutional_ownership_unavailable_reason": pct_reason,
        "insiders_ownership_pct": insiders,
        "insiders_ownership_unavailable_reason": insiders_reason,
        "quote_currency": (currency or "").strip().upper() or None,
        "top_institutional": apply_quote_currency(inst, currency),
        "top_mutualfund": apply_quote_currency(mf, currency),
        "holder_row_units": dict(HOLDER_ROW_UNITS),
        "leg_failed": bool(failed),
    }


def _normalize_yf_holders(rows: Any, limit: int) -> list[dict[str, Any]]:
    """yfinance retourne une liste de dicts (déjà aplatie par yfinance_service)."""
    if not rows or not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in rows[:limit]:
        if not isinstance(row, dict):
            continue
        out.append(
            {
                "holder": row.get("Holder") or row.get("holder"),
                "shares": _to_int(row.get("Shares") or row.get("shares")),
                "pct_out": _to_float(row.get("pctHeld") or row.get("% Out")),
                "value_usd": _money_to_float(row.get("Value") or row.get("value")),
                "date_reported": _stringify_date(
                    row.get("Date Reported") or row.get("dateReported")
                ),
                "source": SOURCE_YFINANCE,
            }
        )
    return out


# ---------------------------------------------------------------------------
# Orchestrateur
# ---------------------------------------------------------------------------


#: Les raisons d'une breadth absente, et elles ne se réparent pas pareil.
#: « Hors couverture US » est DÉFINITIF — un 13F est déposé par un gérant
#: américain, donc un émetteur étranger n'y est jamais compté. « Pas de ligne »
#: se répare par `python -m scripts.refresh_13f`. Les fondre en un `null` muet
#: enverrait chercher la panne au mauvais endroit.
BREADTH_OUT_OF_US_COVERAGE = "out_of_us_coverage"
BREADTH_NO_ROW = "no_breadth_row"
#: La base a levé : on ne sait pas si la ligne existe.
BREADTH_READ_FAILED = "breadth_read_failed"


def build_payload(
    symbol: str,
    breadth: dict[str, Any] | None,
    yf_block: dict[str, Any],
    us_covered: bool = True,
    breadth_failed: bool = False,
) -> dict[str, Any]:
    """Assemble l'enveloppe holders. Fonction pure, testable sans I/O.

    `us_covered` dit si l'émetteur entre dans la couverture du 13F. Il ne
    change RIEN aux jambes yfinance — elles répondent hors US, mesuré sur 30
    cotations locales (`docs/phase0/inities-hors-us.md` §5) — il nomme
    seulement ce que la breadth ne peut pas dire.
    """
    investors_holding = breadth.get("investors_holding") if breadth else None
    previous_holding = breadth.get("previous_investors_holding") if breadth else None
    change_qoq = (
        investors_holding - previous_holding
        if investors_holding is not None and previous_holding is not None
        else None
    )

    signal = compute_breadth_signal(
        investors_holding=investors_holding,
        previous_investors_holding=previous_holding,
        quarter_median=breadth.get("quarter_median_pct_change") if breadth else None,
        excess=breadth.get("excess_vs_median") if breadth else None,
        source=SOURCE_SEC_BULK if breadth else SOURCE_YFINANCE,
    )

    pct = yf_block["institutional_ownership_pct"]
    insiders = yf_block["insiders_ownership_pct"]
    breadth_source = SOURCE_SEC_BULK if breadth else None
    aggregate = {
        "institutional_ownership_pct": pct,
        # D265 : la part institutionnelle a maintenant SA raison d'absence, à
        # côté de celle des initiés. Les deux viennent du même relevé Yahoo et
        # l'une seule la portait.
        "institutional_ownership_unavailable_reason": yf_block[
            "institutional_ownership_unavailable_reason"
        ],
        "insiders_ownership_pct": insiders,
        "insiders_ownership_unavailable_reason": yf_block["insiders_ownership_unavailable_reason"],
        "investors_holding": investors_holding,
        "previous_investors_holding": previous_holding,
        "investors_holding_change_qoq": change_qoq,
        # Source par champ : l'agrégat mélange deux provenances, et un champ
        # absent n'a pas de source. Ne jamais annoncer une source qui n'a rien
        # fourni (invariant PR-A).
        "sources": {
            "institutional_ownership_pct": SOURCE_YFINANCE if pct is not None else None,
            "insiders_ownership_pct": SOURCE_YFINANCE if insiders is not None else None,
            "investors_holding": breadth_source if investors_holding is not None else None,
            "previous_investors_holding": breadth_source if previous_holding is not None else None,
            "investors_holding_change_qoq": breadth_source if change_qoq is not None else None,
        },
    }

    return {
        # L'enveloppe nomme la source du SIGNAL, qui est la raison d'être de
        # l'endpoint. Sans breadth, on ne sert que du yfinance : autant le dire.
        "source": SOURCE_SEC_BULK if breadth else SOURCE_YFINANCE,
        "symbol": symbol,
        "family": "holders",
        "cached": False,
        "data": {
            # NOMMÉE, jamais déduite par l'appelant : sans ce champ, un titre
            # étranger ressemble trait pour trait à un titre US dont le
            # trimestre n'est pas ingéré.
            "breadth_unavailable_reason": (
                None
                if breadth
                else BREADTH_OUT_OF_US_COVERAGE
                if not us_covered
                else BREADTH_READ_FAILED
                if breadth_failed
                else BREADTH_NO_ROW
            ),
            "as_of_quarter": (
                period_to_label(date.fromisoformat(breadth["period"]))
                if breadth and breadth.get("period")
                else None
            ),
            "as_of_source_dataset": breadth.get("source_dataset") if breadth else None,
            "snapshot_date": breadth.get("snapshot_date") if breadth else None,
            "aggregate": aggregate,
            "signal": signal,
            # D265 : la devise de `value`, et l'unité de chaque champ des
            # lignes ci-dessous. `pct_out` est une FRACTION quand les deux
            # pourcentages de `aggregate` sont des POURCENTAGES — mesuré sur
            # AIXA.DE, 0,0146 à côté de 63,106 — et rien ne le disait.
            "quote_currency": yf_block["quote_currency"],
            "holder_row_units": yf_block["holder_row_units"],
            "top_holders": yf_block["top_institutional"],
            "top_mutual_funds": yf_block["top_mutualfund"],
        },
    }


async def get_holders(
    symbol: str,
    cache: Cache,
    yfinance: YFinanceService,
    session_factory: Any = None,
) -> dict[str, Any]:
    """Construit l'enveloppe holders complète {source, data, symbol, family, cached}.

    Stratégie :
    1. cache hit → renvoie avec `cached: True`
    2. lecture breadth 13F (Postgres) en parallèle du bloc yfinance
    3. assemble, cache 7j (sauf lecture en échec), renvoie `cached: False`

    Aucun appel SEC ici : la breadth est pré-calculée hors ligne, ce qui garde
    l'endpoint très en dessous du timeout de 20 s du front.
    """
    symbol = symbol.upper()

    cache_key = Cache.build_key("holders", symbol, _CACHE_KEY_VERSION)
    cached_payload = await cache.get(cache_key)
    if cached_payload is not None:
        # Flip cached flag à True (le payload stocké a cached:false).
        return {**cached_payload, "cached": True}

    async def _breadth_or_failure() -> tuple[dict[str, Any] | None, bool]:
        try:
            return await _fetch_breadth(symbol, session_factory), False
        except Exception as e:  # noqa: BLE001
            logger.warning("holders %s : lecture breadth 13F impossible : %s", symbol, e)
            return None, True

    (breadth, breadth_failed), yf_block = await asyncio.gather(
        _breadth_or_failure(),
        _fetch_yfinance_block(symbol, yfinance),
    )

    # La couverture se décide ICI, par la même regex que la grille des sept
    # endpoints EDGAR (`app.routing.is_us_ticker`), et pas par la présence
    # d'une ligne : « pas de ligne » et « hors couverture » sont deux faits.
    us_covered = is_us_ticker(symbol)
    payload = build_payload(
        symbol, breadth, yf_block, us_covered=us_covered, breadth_failed=breadth_failed
    )

    # Mesuré (`scripts/measure_holders_panne_cache.py`) : une jambe yfinance en
    # échec ou une base qui lève était gardée 604 800 s et relue comme une
    # absence. Servie, pas gardée ; les jambes qui ont répondu ont leur propre
    # cache. Hors US la base n'avait rien à dire : son échec ne retient rien.
    if not yf_block["leg_failed"] and not (breadth_failed and us_covered):
        await cache.set(cache_key, payload, CACHE_TTL["holders"])
    logger.info(
        "holders %s résolu via %s (as_of=%s, verdict=%s, top_inst=%d, top_mf=%d)",
        symbol,
        payload["source"],
        payload["data"]["as_of_quarter"],
        payload["data"]["signal"]["verdict"],
        len(yf_block["top_institutional"]),
        len(yf_block["top_mutualfund"]),
    )
    return payload
