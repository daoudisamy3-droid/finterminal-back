"""`GET /api/v1/ticker/{symbol}/presented-statements` — LECTURE seule du jeu (R34-1b).

Sert ce que le job hebdomadaire `presented_statements` a écrit dans la table du
même nom : les trois états d'un titre tels que l'émetteur les présente, une
colonne par dépôt annuel, assemblés par `app/services/presented_statements.py`.

**La route ne lit jamais la SEC pour les états** : un 20-F de RIO se lit en 16 à
40 s, cinq en 135 s (R34-0, C6) — aucune requête ne peut attendre ça. Elle ne
touche la SEC (table `company_tickers`, déjà cachée par `EDGARService`) que pour
nommer un titre ABSENT du jeu : hors de la table, il n'a pas de dépôt SEC (404
`out_of_coverage`) ; dans la table, il n'est simplement pas suivi (200,
`not_in_dataset`).

Trois absences, trois étiquettes, jamais un tableau vide à la place :

- titre sans dépôt SEC → 404 `out_of_coverage` ;
- titre absent du jeu → 200, `data: null`, `unavailable_reason: "not_in_dataset"` ;
- base injoignable → 200, `source: "none"`, `unavailable_reason: "store_unreachable"`.

Et un jeu PÉRIMÉ est servi, avec `stale: true` : le seuil est celui de
`/health` (`FRESHNESS_MAX_AGE_DAYS["presented_statements"]`), sur `checked_on`,
le jour de la dernière vérification. Un dépôt annuel arrive une fois par an : l'âge
de la DONNÉE (`latest_filing_date`) mesure le calendrier de l'émetteur, celui de
la vérification mesure notre job.

Pas de cache Redis, même arbitrage que `/estimate-revisions` : lecture par clé
primaire dans notre propre base.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import PresentedStatements
from app.exceptions import (
    OutOfCoverageError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routes.ticker import get_services
from app.routing import is_sec_class_ticker, is_us_ticker
from app.services.presented_statements import mark_sign_flips

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ticker", tags=["fundamentals"])

FAMILY = "presented_statements"
SOURCE = "presented_statements_store"
WHAT = "États tels que présentés"

#: Le périmètre du job, dit au lecteur d'un titre absent : sans lui, « absent »
#: se lirait « la SEC n'a rien ».
NOT_IN_DATASET_DETAIL = (
    "Le jeu ne couvre que la watchlist et les positions ouvertes, relues chaque "
    "dimanche à 04:00 UTC : ce titre n'y est pas encore, ou le job n'a pas "
    "encore tourné depuis son ajout."
)


def today_utc() -> date:
    """Jour de référence des âges servis. UTC, comme `checked_on` écrit par le job."""
    return datetime.now(timezone.utc).date()


async def _read_row(symbol: str) -> PresentedStatements | None:
    """La ligne du titre, ou `None`. Lève `SourceUnavailableError` si la base manque.

    « Le titre n'est pas dans le jeu » et « je n'ai pas pu ouvrir le jeu » sont
    deux faits différents — même règle que `routes/estimate_revisions._read`.
    """
    # Lu SUR LE MODULE à la requête : `AsyncSessionLocal` est figé à l'import.
    factory = db_module.AsyncSessionLocal
    if factory is None:
        raise SourceUnavailableError("postgres", "DATABASE_URL absente")
    try:
        async with factory() as session:
            return (
                await session.execute(
                    select(PresentedStatements).where(PresentedStatements.symbol == symbol)
                )
            ).scalar_one_or_none()
    except Exception as e:  # noqa: BLE001
        logger.warning("presented-statements %s : lecture impossible : %s", symbol, type(e).__name__)
        raise SourceUnavailableError("postgres", type(e).__name__) from e


def build_payload(row: PresentedStatements, *, today: date) -> dict[str, Any]:
    """La ligne telle qu'écrite, plus ses âges et le drapeau `stale`.

    Les états sont servis TELS QUE STOCKÉS : valeur stockée, signe présenté à
    côté, dépôt d'origine de chaque valeur, retraitements et lignes recodées
    nommés. Aucune valeur n'est recalculée ici ; seul `sign_flip` est posé sur
    chaque retraitement (D77).
    """
    filings = json.loads(row.filings or "[]")
    threshold = FRESHNESS_MAX_AGE_DAYS[FAMILY]
    checked_age = (today - row.checked_on).days
    latest_filing = filings[0].get("filing_date") if filings else None
    return {
        "form": row.form,
        "latest_accession": row.latest_accession,
        "latest_filing_date": latest_filing,
        "filings": filings,
        "checked_on": row.checked_on.isoformat(),
        "checked_age_days": checked_age,
        "computed_on": row.computed_on.isoformat(),
        "computed_at": row.computed_at.isoformat() if row.computed_at else None,
        "computed_age_days": (today - row.computed_on).days,
        "stale": checked_age > threshold,
        "stale_after_days": threshold,
        "statements": mark_sign_flips(json.loads(row.statements or "{}")),
    }


async def _absent(symbol: str, edgar: Any) -> dict[str, Any]:
    """Titre absent du jeu : hors SEC (404), ou SEC mais pas suivi (200).

    Aucune lecture SEC sur une forme qui ne peut pas être un symbole SEC
    (`AIXA.DE`). Table SEC illisible : on ne sait pas dire « hors SEC », donc
    on sert l'absence du jeu, qui reste vraie, et `sec_listed: null`.
    """
    if not (is_us_ticker(symbol) or is_sec_class_ticker(symbol)):
        raise OutOfCoverageError(
            symbol,
            f"{WHAT} — {symbol} n'est pas un symbole SEC : le jeu ne lit que les "
            f"dépôts annuels 10-K, 20-F et 40-F.",
        )
    sec_listed: bool | None
    try:
        await edgar.get_cik(symbol)
        sec_listed = True
    except TickerNotFoundError:
        raise OutOfCoverageError(
            symbol,
            f"{WHAT} — {symbol} n'est pas dans la table company_tickers de la SEC : "
            f"aucun dépôt annuel à lire.",
        )
    except (SourceUnavailableError, RateLimitError) as e:
        logger.warning("table SEC illisible pour %s : %s", symbol, type(e).__name__)
        sec_listed = None
    return {
        "source": "none",
        "data": None,
        "unavailable_reason": "not_in_dataset",
        "detail": NOT_IN_DATASET_DETAIL,
        "sec_listed": sec_listed,
        "symbol": symbol,
        "family": FAMILY,
    }


@router.get("/{symbol}/presented-statements")
async def get_presented_statements(
    symbol: str,
    services: tuple[Any, Any, Any] = Depends(get_services),
) -> dict[str, Any]:
    """Compte de résultat, bilan et flux de trésorerie TELS QUE L'ÉMETTEUR LES PRÉSENTE.

    Cinq derniers dépôts annuels (10-K, 20-F ou 40-F), une colonne par dépôt :
    l'exercice qu'il clôt. Chaque ligne porte le concept XBRL, le libellé du
    dépôt le plus récent, le niveau, la valeur STOCKÉE par colonne et
    `presented_sign` (−1 : l'émetteur l'affiche en déduction), `origin` (le
    dépôt qui porte la valeur), `restated` (un dépôt plus ancien disait autre
    chose, à plus de 0,5 %), `computed` (les colonnes dont la valeur n'est
    pas un chiffre publié mais la somme des membres faite par la
    bibliothèque) et `same_label_concepts` (même libellé, autre concept :
    ligne recodée, jamais fusionnée).

    **La valeur servie est celle du dépôt le plus RÉCENT qui porte l'exercice**
    — CRWD, recherche et développement de l'exercice clos le 2024-01-31 :
    780,3 M$, le premier chiffre publié (768,5 M$) nommé dans `restated`.
    Rien n'est converti ni retourné. `units` porte, par colonne, l'unité
    déclarée par le dépôt d'origine (`USD`, `DKK`, `USD/shares`, `shares`),
    `null` si elle n'est pas lue ; la clé est absente d'un jeu écrit avant D79.
    `restated` ne relie que deux chiffres
    publiés : une colonne de `computed` n'en porte jamais (D78 : EOG, chiffre
    d'affaires 2021, 19 669 puis 18 642 M$ étaient deux sommes de membres
    différents, le total publié restant 18 642).
    `restated[].sign_flip: true` : même montant, signe contraire d'un dépôt à
    l'autre (convention de présentation, pas un chiffre corrigé).

    Lu dans le jeu reconstruit chaque dimanche, jamais à la SEC. `stale: true`
    quand la dernière vérification a plus de `stale_after_days` jours. Titre
    sans dépôt SEC → 404 `out_of_coverage` ; titre absent du jeu → 200,
    `unavailable_reason: "not_in_dataset"` ; base injoignable → 200,
    `unavailable_reason: "store_unreachable"`.
    """
    symbol_u = symbol.upper()
    try:
        row = await _read_row(symbol_u)
    except SourceUnavailableError:
        return {
            "source": "none",
            "data": None,
            "unavailable_reason": "store_unreachable",
            "symbol": symbol_u,
            "family": FAMILY,
        }
    if row is None:
        _, edgar, _ = services
        return await _absent(symbol_u, edgar)
    return {
        "source": SOURCE,
        "data": build_payload(row, today=today_utc()),
        "symbol": symbol_u,
        "family": FAMILY,
    }
