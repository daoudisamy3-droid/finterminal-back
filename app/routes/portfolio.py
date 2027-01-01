"""Endpoints REST du module Portfolio (préfixe /api/v1/portfolio).

Module 100% séparé : ne touche pas au router ticker existant.
"""

from __future__ import annotations

import hashlib
import json
import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any, ClassVar

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import Cache
from app.config import CACHE_TTL
from app.config_portfolio import (
    TRANSACTION_CURRENCIES,
    commodity_display_name,
    get_commodities_for_ticker,
    index_display_name,
)
from app.db.database import get_db, release_session
from app.db.models import PortfolioSettings, Transaction
from app.exceptions import (
    DataIncompleteError,
    ImportAbortedError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services import dca_projection
from app.services import dividend_calendar
from app.services import fx_sanity
from app.services import isin_ticker
from app.services import mirr
from app.services import portfolio_close_check
from app.services import sec_entity
from app.services import transactions_contract
from app.services.fx import FX_SOURCE_YFINANCE, FXService
from app.services.dividend_reconciliation import unrecorded_payments
from app.services.tax_sheet import tax_sheet
from app.services.capital_gains import capital_gains
from app.services.dividends_by_country import (
    FX_LOOKBACK_DAYS,
    dividends_by_country,
    needs_profile,
)
from app.services.portfolio_dca import compute_dca
from app.services.portfolio_engine import SECURITY_TYPES, compute_positions
from app.services.market_session import SUPPORTED_EXCHANGES, compute_session
from app.services.order_ticket import compute_order_ticket
from app.services.spread_edge import estimate_spread
from app.services.ticker_mapping import resolve_quote_ticker
from app.services.portfolio_import import import_from_excel
from app.services.portfolio_service import (
    PortfolioService,
    load_dividend_map,
    load_quote_currencies,
    load_positions,
    load_sector_map,
    load_split_map,
    read_portfolio,
)
from app.services.portfolio_stress import PortfolioStressService
from app.services.risk import RiskService, last_closed_session_date
from app.services.risk_metrics import select_benchmark
from app.services.ticker_mapping import resolve_quote_ticker
from app.services.volatility_sizing import (
    SIZING_SHAPE_VERSION,
    allocate,
    whole_shares,
)
from app.utils.isin import is_valid_isin

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/portfolio", tags=["portfolio"])


TRANSACTION_TYPES = (
    "BUY",
    "SELL",
    "DIVIDEND",
    "DEPOSIT",
    "WITHDRAWAL",
    "FX_CONVERSION_OUT",
    "FX_CONVERSION_IN",
)

# Les deux mouvements de TRÉSORERIE, et la seule chose qui les distingue est le
# SENS — que porte le mot, jamais le signe du montant.
#
# `net_cash_flow` y est **strictement positif dans les deux cas** : 18,83 € de
# retrait s'écrit `+18.83`, et c'est `WITHDRAWAL` qui dit qu'ils sortent. La
# convention inverse — un retrait en négatif, comme un achat — ferait dépendre
# le sens d'un caractère : la même somme s'écrirait `+18.83` ou `-18.83` selon
# l'appelant, et aucune addition en aval ne saurait laquelle elle lit. Le
# corollaire est la garde de `_coherent_with_its_type` : un `WITHDRAWAL` à
# montant négatif ou nul est refusé, exactement comme un `DEPOSIT`.
#
# Chaque valeur porte le verbe que le mouvement NE FAIT PAS et la confusion
# qu'un signe négatif produirait, pour que le message d'erreur nomme la faute
# de l'appelant plutôt que la règle. C'est la doctrine du module : une saisie
# se corrige en LISANT le message, sans calculette et sans rouvrir le relevé.
CASH_MOVEMENTS: dict[str, tuple[str, str, str, str]] = {
    "DEPOSIT": (
        "un versement",
        "n'achète rien",
        "le montant versé",
        "un retrait n'est pas un versement négatif",
    ),
    "WITHDRAWAL": (
        "un retrait",
        "ne vend rien",
        "le montant retiré, celui qui SORT",
        "un versement n'est pas un retrait négatif",
    ),
    # Les deux jambes d'un change (D65-2a, décision de Daoudi au ticket #654) :
    # le courtier voit une sortie dans une devise puis une entrée dans l'autre,
    # le change se faisant sur le compte personnel (`docs/cash-served.md` §1).
    # Deux types et non un montant signé : requalifier un retrait ne change
    # alors QUE son type, et un signe oublié ne peut pas faire entrer la somme
    # (`docs/phase0/type-change.md` §1).
    "FX_CONVERSION_OUT": (
        "une sortie de change",
        "ne vend rien",
        "le montant qui SORT dans la devise de la ligne",
        "une entrée de change n'est pas une sortie négative",
    ),
    "FX_CONVERSION_IN": (
        "une entrée de change",
        "n'achète rien",
        "le montant qui ENTRE dans la devise de la ligne",
        "une sortie de change n'est pas une entrée négative",
    ),
}

# Ticker conventionnel d'un mouvement de trésorerie. Ni un versement ni un
# retrait n'est attaché à AUCUN titre, mais `transactions.ticker` est NOT NULL
# — et altérer une table peuplée est précisément ce que le dépôt ne sait pas
# faire sans Alembic. La convention coûte zéro migration ; ce qui compte est
# que `compute_positions` écarte ces lignes AVANT de grouper, sinon la
# convention fabrique une position fantôme.
CASH_TICKER = "CASH"

# `portfolio_settings` ne porte qu'une ligne : un portefeuille, un jeu de
# réglages. L'identifiant est FIXE et non auto-incrémenté — sans ça, deux PUT
# créeraient deux lignes et la lecture prendrait la première venue.
SETTINGS_ROW_ID = 1

# EUR et USD, et rien d'autre — pas par frilosité, par honnêteté du change.
# `_resolve_fx_rate` ne connaît que deux chemins : EUR vaut 1,0, et TOUT LE
# RESTE prend le taux EUR/USD. Une devise de plus acceptée ici, c'est le taux
# du dollar appliqué en silence à une monnaie qui n'est pas le dollar, et une
# ligne qui entre dans les totaux EUR avec un change faux que rien ne signale.
# Élargir cet ensemble = câbler le taux correspondant d'abord.
CURRENCIES = TRANSACTION_CURRENCIES

# Une transaction antérieure à la cotation électronique est une faute de
# frappe, pas une archive. Borne haute : demain, et pas aujourd'hui — un
# appelant à Auckland peut légitimement dater une transaction de SON jour,
# lequel est déjà demain en UTC. Un jour de marge absorbe l'écart de fuseau
# sans laisser passer les « 2999 » mesurés avant ce chantier.
_MIN_TRANSACTION_DATE = date(1970, 1, 1)
# D253 (F62) : le plus grand `id` acceptable à la restauration. `TransactionIn`
# bornait `id` par le bas (`gt=0`) et **par rien en haut**, alors que
# `transactions.id` est un `INTEGER` Postgres — mesuré sur
# `Transaction.__table__.c.id`, donc 2 147 483 647 au maximum.
#
# La borne est STRICTE, et c'est la mesure qui le décide : un `id` ÉGAL au
# maximum est stockable, mais la séquence est alors recalée dessus
# (`sequence_reset_to`) et le `nextval` suivant dépasse la colonne. La
# transaction d'après échoue, définitivement, loin de sa cause — exactement le
# piège de `setval` que la restauration documente déjà, poussé d'un cran.
#
# **SQLite, le moteur des tests, ne reproduit PAS cette contrainte** : il
# accepte des entiers 64 bits et son `rowid` monte bien au-delà. Aucun test ne
# peut donc faire échouer la production par le chemin qu'il emprunte ; la borne
# est la seule garde, et c'est pour cela qu'elle est écrite ici plutôt que
# laissée à la base.
MAX_TRANSACTION_ID = 2_147_483_647

_FUTURE_TOLERANCE = timedelta(days=1)

# Tickers réels de l'univers : `AIXA`, `BRK-B`, `AIXA.DE`, `0NP9.IL`,
# `5538.TW`, `0P0001BJ4X.F`. Lettres, chiffres, point, tiret — plus `^` et `_`
# que certains flux emploient pour les préférentielles. Ce qui est exclu est
# l'espace et le caractère de contrôle, c'est-à-dire la saisie accidentelle.
_TICKER_PATTERN = r"^[A-Za-z0-9.\-^_]{1,24}$"

# Tolérance de la 12e garde — celle qui exige `net_cash_flow` sur un ordre.
# VOLONTAIREMENT large, et c'est tout son sens : le net attendu se calcule
# (`quantité × prix ± frais`), le net RÉEL vient du relevé du courtier — spread
# de conversion, arrondi de place, frais de règlement s'y ajoutent sans qu'on
# les connaisse. Mesuré sur les 13 ordres réels dont `net_cash_flow` est
# rempli : écart relatif maximal **0,0035 %** (la vente NVO #10, 98,08 déclaré
# contre 98,0835 calculé). La garde vise donc l'inversion de signe et l'erreur
# d'ordre de grandeur, jamais l'arrondi.
#
# Le plus PERMISSIF des deux s'applique. Le pourcentage seul écraserait les
# petites lignes : la vente VOXR #22 porte 0,03 $ de brut pour 1,15 $ de frais,
# et 5 % de 1,12 $ vaut 6 centimes — une tolérance qui n'en est pas une pour
# une ligne dont le net est presque entièrement composé de frais.
_NET_CASH_FLOW_TOLERANCE_PCT = 0.05
_NET_CASH_FLOW_TOLERANCE_ABS = 2.0


def expected_net_cash_flow(
    transaction_type: str, quantity: float, unit_price: float, fees: float
) -> float:
    """Flux net ATTENDU d'un ordre, signé : négatif à l'achat, positif à la
    vente — sauf quand les frais dépassent le brut, et c'est un cas réel.

    La vente VOXR #22 du 2026-08-06 porte 0,007 action à 4,29 $, soit 3
    centimes de brut pour 1,15 $ de frais : elle rend **−1,12 $**. Une vente à
    net négatif n'est pas une faute de saisie, c'est une ligne de solde de
    position, et la garde doit la laisser passer.

    C'est aussi la formule que `portfolio_engine._xirr_flows` emploie pour
    reconstruire les montants des ordres dont `net_cash_flow` est absent : le
    message d'erreur nomme donc exactement la valeur que le XIRR utiliserait
    à défaut.
    """
    gross = quantity * unit_price
    return -(gross + fees) if transaction_type == "BUY" else gross - fees


class DcaTargetIn(BaseModel):
    """Cible de versement mensuel, SAISIE par l'utilisateur.

    Toute la validation vit ici et rend donc **422**, comme `TransactionIn` — un
    seul contrat d'erreur pour tout le module. Les messages sont en français,
    comme le reste des messages destinés à l'utilisateur du dépôt.

    **`max_eur` est facultatif, et ce n'est pas une commodité.** « 150 €/mois »
    est une cible à une seule borne. Exiger un plafond obligerait à en inventer
    un, et un plafond inventé rendrait atteignable un statut `above_target` que
    personne n'a déclaré vouloir.
    """

    min_eur: float
    max_eur: float | None = None

    @field_validator("min_eur")
    @classmethod
    def _min_strictement_positif(cls, v: float) -> float:
        # `> 0` et pas `>= 0` : une cible de 0 € est une absence de cible, et
        # elle rendrait TOUS les mois `within_target`, y compris ceux sans le
        # moindre versement. Un objectif que rien ne peut manquer n'en est pas un.
        if v <= 0:
            raise ValueError("min_eur doit être strictement positif")
        return v

    @field_validator("max_eur")
    @classmethod
    def _max_strictement_positif(cls, v: float | None) -> float | None:
        if v is not None and v <= 0:
            raise ValueError("max_eur doit être strictement positif, ou absent")
        return v

    @model_validator(mode="after")
    def _bornes_ordonnees(self) -> "DcaTargetIn":
        if self.max_eur is not None and self.max_eur < self.min_eur:
            raise ValueError(
                "max_eur doit être supérieur ou égal à min_eur, ou absent"
            )
        return self


class TransactionIn(BaseModel):
    """Création/édition manuelle d'une transaction.

    **Toute la validation vit ici, et elle rend donc 422 — y compris pour
    `transaction_type`, qui rendait 400.** C'est un changement de contrat
    assumé : avant ce chantier, `{"transaction_type": "DEPOT"}` sortait en 400
    par un `raise` dupliqué dans deux handlers, tandis que
    `{"date": "pas-une-date"}` sortait en 422 par pydantic. Même classe
    d'erreur — un corps bien formé dont un champ est invalide — et deux codes,
    selon le champ. Un seul contrat vaut mieux qu'une exception mémorisée.

    Ce que ces gardes attrapent, mesuré avant leur écriture
    (`docs/phase0/phase0_portefeuille.md` §2.2) : **onze saisies absurdes
    étaient acceptées** — quantité, prix et frais négatifs, devise inventée,
    ticker vide ou de 200 caractères, ISIN bidon, taux de change nul ou
    négatif, dates en 1900 et en 2999.

    La **douzième** est venue après, d'un défaut d'omission et non
    d'absurdité : `net_cash_flow` était optionnel sur `BUY`/`SELL` et jamais
    calculé, si bien que l'écran de saisie écrivait `null` là où l'import Excel
    portait une valeur. Cf. `_check_net_cash_flow`.
    """

    # La 12e garde ne vaut que pour les écritures NEUVES. Une restauration
    # rejoue une histoire déjà écrite : la refuser au motif qu'elle porte un
    # trou reviendrait à rendre la seule table non reconstructible du dépôt
    # non restaurable — la garde aurait détruit de la donnée au lieu d'en
    # protéger. `TransactionRestoreIn` retourne ce drapeau ; c'est la doctrine
    # « le lecteur devient tolérant, l'écrivain devient strict » de CLAUDE.md,
    # appliquée entre deux routes plutôt qu'entre deux services.
    _REPLAYS_HISTORY: ClassVar[bool] = False

    date: date
    transaction_type: str
    # Optionnel POUR LES SEULS versements, complété par `CASH_TICKER` dans le
    # validateur de modèle. Le rendre optionnel tout court laisserait passer un
    # achat sans titre.
    ticker: str | None = Field(
        default=None, min_length=1, max_length=24, pattern=_TICKER_PATTERN
    )
    company: str | None = Field(default=None, max_length=200)
    isin: str | None = None
    # `gt=0` et non `ge=0` : une quantité nulle ne crée pas de position, elle
    # crée une ligne qui n'a aucun effet et qu'on ira chercher longtemps.
    quantity: float | None = Field(default=None, gt=0)
    # `ge=0` en revanche : un prix de zéro existe (attribution gratuite,
    # scission). C'est le NÉGATIF qui n'a pas de sens.
    unit_price: float | None = Field(default=None, ge=0)
    currency: str = "EUR"
    # Une ristourne de courtage se saisirait en frais négatifs et viendrait
    # RÉDUIRE le coût de revient — ce qui est peut-être juste, mais qu'aucune
    # mesure n'a établi ici. Interdit tant que le cas ne s'est pas présenté :
    # une faute de signe passerait autrement pour une remise.
    fees: float = Field(default=0.0, ge=0)
    # Seul champ dont le signe est libre : négatif à l'achat, positif à la
    # vente et au dividende. Le contraindre reviendrait à dupliquer le sens.
    net_cash_flow: float | None = None
    fx_rate_to_eur: float | None = Field(default=None, gt=0)
    dividend_amount: float | None = Field(default=None, ge=0)
    # Lot 22-3b : brut et retenue lus sur le relevé, devise native. Les règles
    # entre eux (ensemble, réservés au dividende, retenue ≤ brut, net ≤ brut)
    # sont celles de la base, une seule fois : un refus sort en 422 nommé.
    dividend_gross_amount: float | None = Field(default=None, ge=0)
    dividend_withholding_tax: float | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("transaction_type", "currency", mode="before")
    @classmethod
    def _upper(cls, value: Any) -> Any:
        """Casse normalisée AVANT le contrôle d'appartenance.

        `"achat"`/`"buy"` restent acceptés comme avant : c'est la casse qui est
        indifférente, pas le vocabulaire.
        """
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("transaction_type")
    @classmethod
    def _known_type(cls, value: str) -> str:
        if value not in TRANSACTION_TYPES:
            raise ValueError(
                f"type inconnu : {value!r}. Attendu : {', '.join(TRANSACTION_TYPES)}"
            )
        return value

    @field_validator("currency")
    @classmethod
    def _known_currency(cls, value: str) -> str:
        if value not in CURRENCIES:
            raise ValueError(
                f"devise non gérée : {value!r}. Attendu : {', '.join(CURRENCIES)}. "
                "Une devise supplémentaire exige d'abord un taux de change câblé."
            )
        return value

    @field_validator("ticker")
    @classmethod
    def _upper_ticker(cls, value: str | None) -> str | None:
        return value.strip().upper() if value else None

    @field_validator("isin")
    @classmethod
    def _checked_isin(cls, value: str | None) -> str | None:
        """ISIN vérifié par sa CLÉ, pas seulement par sa forme.

        Optionnel : tous les titres n'en ont pas, et `null` reste la bonne
        réponse. Mais un ISIN *fourni* et faux est une faute de frappe qu'on
        peut attraper sans référentiel — deux chiffres intervertis passent
        toutes les gardes de forme et n'échouent que sur la clé.
        """
        if value is None:
            return None
        code = value.strip().upper()
        if not code:
            return None
        if not is_valid_isin(code):
            raise ValueError(f"ISIN invalide (clé de contrôle) : {value!r}")
        return code

    @field_validator("date")
    @classmethod
    def _plausible_date(cls, value: date) -> date:
        latest = date.today() + _FUTURE_TOLERANCE
        if not (_MIN_TRANSACTION_DATE <= value <= latest):
            raise ValueError(
                f"date hors bornes : {value.isoformat()} "
                f"(attendu entre {_MIN_TRANSACTION_DATE.isoformat()} et "
                f"{latest.isoformat()})"
            )
        return value

    def _check_net_cash_flow(self) -> None:
        """12e garde — un ordre DIT ce qu'il a coûté ou rapporté.

        Le constat (`docs/phase0/bloc_c_corrections.md` §10) : `net_cash_flow`
        était optionnel sur `BUY`/`SELL` et n'était jamais calculé. L'import
        Excel le remplissait, l'écran de saisie du Bloc B ne l'envoyait pas —
        **quatre transactions réelles** (#16, #18, #21, #22) étaient donc en
        base à `null`, et le XIRR reconstruisait leurs montants depuis
        `quantité × prix ± frais` pour ne pas les perdre.

        Cette garde a fermé le trou à la saisie, Daoudi a comblé les quatre
        lignes depuis son relevé (§10.12), et le XIRR **lit désormais la
        colonne** (§10.13) : la reconstruction est passée du régime normal au
        repli, et `xirr_amounts_without_net_cash_flow` compte ce qu'il en reste
        — `0`. C'est cette garde qui rend ce `0` durable ; sans elle, une
        saisie de plus le remettrait à 1.

        Trois contrôles, du plus grossier au plus fin :

        1. **Présence.** Comme `DEPOSIT` l'exige déjà.
        2. **Signe à l'achat.** Un achat décaisse : `net_cash_flow` y est
           négatif ou nul (nul étant le cas réel de l'attribution gratuite, où
           `unit_price` vaut 0). À la vente le signe reste LIBRE — cf.
           `expected_net_cash_flow`.
        3. **Ordre de grandeur.** Tolérance large et volontairement grossière,
           cf. `_NET_CASH_FLOW_TOLERANCE_*`.

        Le message nomme la valeur attendue : une saisie se corrige en la
        lisant, sans calculette et sans rouvrir le relevé.
        """
        if self._REPLAYS_HISTORY:
            return

        expected = expected_net_cash_flow(
            self.transaction_type,
            self.quantity,  # type: ignore[arg-type]
            self.unit_price,  # type: ignore[arg-type]
            self.fees,
        )
        detail = (
            f"attendu ≈ {expected:+.2f} {self.currency} "
            f"({self.quantity:.10g} × {self.unit_price:.10g} "
            f"{'+' if self.transaction_type == 'BUY' else '-'} "
            f"{self.fees:.10g} de frais)"
        )

        if self.net_cash_flow is None:
            raise ValueError(
                f"{self.transaction_type} exige net_cash_flow, le montant "
                f"réellement débité ou crédité : {detail}"
            )

        if self.transaction_type == "BUY" and self.net_cash_flow > 0:
            raise ValueError(
                "BUY exige un net_cash_flow négatif ou nul : un achat "
                f"décaisse. Reçu {self.net_cash_flow:+.2f} "
                f"{self.currency}, {detail}"
            )

        tolerance = max(
            abs(expected) * _NET_CASH_FLOW_TOLERANCE_PCT,
            _NET_CASH_FLOW_TOLERANCE_ABS,
        )
        if abs(self.net_cash_flow - expected) > tolerance:
            raise ValueError(
                f"{self.transaction_type} : net_cash_flow incohérent. "
                f"Reçu {self.net_cash_flow:+.2f} {self.currency}, "
                f"{detail}. Tolérance : ±"
                f"{_NET_CASH_FLOW_TOLERANCE_PCT * 100:g} % ou ±"
                f"{_NET_CASH_FLOW_TOLERANCE_ABS:g} {self.currency}, le plus "
                "permissif des deux."
            )

    @model_validator(mode="after")
    def _coherent_with_its_type(self) -> "TransactionIn":
        """Un achat sans quantité ni prix produisait une ligne sans effet.

        Le moteur l'aurait avalée : `_num(None)` rend `0.0`, donc une position
        de zéro action pour un coût de zéro — invisible dans les totaux, et
        impossible à distinguer d'une ligne jamais saisie. C'est la garde qui
        manque le plus à un formulaire de saisie.
        """
        if self.transaction_type in CASH_MOVEMENTS:
            nom, ne_fait_pas, montant, confusion = CASH_MOVEMENTS[
                self.transaction_type
            ]
            # Un mouvement de trésorerie n'a ni titre, ni quantité, ni prix.
            # Les accepter ferait entrer une ligne à mi-chemin entre un
            # mouvement de cash et un ordre, que rien en aval ne saurait
            # interpréter.
            if self.quantity is not None or self.unit_price is not None:
                raise ValueError(
                    f"{self.transaction_type} n'a ni quantity ni unit_price : "
                    f"{nom} {ne_fait_pas}"
                )
            if self.net_cash_flow is None:
                raise ValueError(
                    f"{self.transaction_type} exige net_cash_flow, {montant}"
                )
            if self.net_cash_flow <= 0:
                # LES DEUX SENS SONT DES MONTANTS POSITIFS, et le type porte
                # le sens. Un retrait n'est pas un dépôt négatif — le
                # représenter ainsi ferait dire « versé » à un décaissement, et
                # la cadence DCA (PR 22) compterait un retrait comme un apport.
                # La réciproque tient depuis que `WITHDRAWAL` existe : un dépôt
                # n'est pas un retrait négatif non plus, et un `-18.83` sur un
                # `WITHDRAWAL` serait un retrait qui rapporte.
                raise ValueError(
                    f"{self.transaction_type} exige un net_cash_flow "
                    f"strictement positif ; {confusion}, et le sens est porté "
                    f"par le TYPE"
                )
            if self.ticker is None:
                object.__setattr__(self, "ticker", CASH_TICKER)
            return self

        # À la saisie, un ISIN seul est admis : la route le complète depuis les
        # lignes déjà saisies, ou refuse (`_ticker_from_isin`). Une
        # restauration, elle, ne déduit rien.
        if self.ticker is None and (self._REPLAYS_HISTORY or self.isin is None):
            raise ValueError(f"{self.transaction_type} exige un ticker")

        if self.transaction_type in ("BUY", "SELL"):
            missing = [
                name
                for name, value in (
                    ("quantity", self.quantity),
                    ("unit_price", self.unit_price),
                )
                if value is None
            ]
            if missing:
                raise ValueError(
                    f"{self.transaction_type} exige {' et '.join(missing)}"
                )
            self._check_net_cash_flow()
        elif self.dividend_amount is None and self.net_cash_flow is None:
            raise ValueError(
                "DIVIDEND exige dividend_amount ou net_cash_flow"
            )
        return self


def get_fx(request: Request) -> FXService:
    return request.app.state.fx


def get_portfolio_service(request: Request) -> PortfolioService:
    return request.app.state.portfolio


async def _refuse_an_inverted_manual_rate(
    payload: TransactionIn, fx: FXService
) -> None:
    """D272 — refuse un `fx_rate_to_eur` saisi A L\'ENVERS, et LUI SEUL.

    `fx_rate_to_eur` n\'etait borne que par `gt=0` et n\'etait compare a rien.
    Or `/portfolio/fx/eurusd` sert `rate` (USD par EUR) **avant**
    `usd_to_eur` (EUR par USD) : coller le premier multiplie l\'investi, les
    dividendes, le P&L, la DCA et le XIRR par le **CARRE** du taux EUR/USD.
    Mesure du 2026-12-25 sur la ligne RIO du portefeuille reel, aux taux
    enregistres : 43,864743 EUR d\'investi deviennent 59,249499 EUR, soit
    **+35,07 %**.

    **Trois choses que cette garde ne fait PAS, et chacune est deliberee.**

    1. **Elle ne juge pas un taux simplement eloigne.** Le taux d\'un courtier
       n\'est pas le fixing BCE ; `far_from_reference` est servi dans le journal,
       jamais refuse. On ne refuse que l\'inversion, parce qu\'elle seule est une
       contradiction VERIFIABLE : les 17 taux reels tiennent dans
       [0,846800 ; 0,875300], leurs inverses dans [1,142465 ; 1,180916], et les
       deux bandes sont a **0,267165** l\'une de l\'autre.
    2. **Elle ne ferme jamais l\'echappatoire de la panne.** `fx_rate_to_eur`
       est accepte en entree PRECISEMENT pour passer outre une source muette
       (c\'est ce que le message du 503 de cette fonction promet). Une reference
       indisponible — ou une jambe qui leve — laisse donc passer le taux :
       une garde qui exigerait le fournisseur qu\'elle garde serait une
       regression, pas un correctif.
    3. **Elle ne juge pas une RESTAURATION.** `TransactionRestoreIn` rejoue
       l\'existant, et la regle du tout ou rien ferait echouer un dump entier
       pour une ligne ancienne. Meme arbitrage que la 12e garde : la garde vaut
       pour les ecritures futures, elle n\'a pas a juger le passe qu\'on lui
       redonne.

    Et a la PARITE, un taux et son inverse se confondent : le controle se tait
    (`too_close_to_parity_to_judge`) plutot que de deviner.
    """
    if payload._REPLAYS_HISTORY:
        return
    rate = payload.fx_rate_to_eur
    if rate is None:
        return
    try:
        resolved = await fx.get_eurusd_rate_at_date(payload.date)
        eurusd = resolved[0] if resolved else None
        reference = FXService.usd_to_eur_rate(eurusd)
    except Exception as exc:  # noqa: BLE001
        # La panne de source ne doit pas se muer en refus de saisie.
        logger.info("D272 : reference de change indisponible (%s)", exc)
        return
    statut, ecart = fx_sanity.check_manual_fx_rate(rate, reference)
    if statut == fx_sanity.INVERTED:
        raise HTTPException(
            422,
            fx_sanity.inversion_message(
                float(rate), float(reference), payload.currency
            ),
        )
    if statut == fx_sanity.FAR_FROM_REFERENCE:
        logger.warning(
            "D272 : fx_rate_to_eur=%r a %+.2f %% de la reference %r (%s, %s)",
            rate,
            (ecart or 0.0) * 100.0,
            reference,
            payload.currency,
            payload.date.isoformat(),
        )


async def _resolve_fx_rate(
    payload: TransactionIn, fx: FXService
) -> tuple[float, str]:
    """Détermine fx_rate_to_eur + source pour une transaction manuelle.

    Un taux résolu ici est le fixing BCE du jour, ou le cours courant pour une
    saisie du jour avant sa publication ; `fx_rate_source` le dit (D62-2).

    **Lève plutôt que d'enregistrer un `null`, et c'est le correctif.** Quand
    yfinance ne répondait pas, `usd_to_eur_rate(None)` rendait `None` et la
    transaction partait en base avec `fx_rate_to_eur: null` et
    `fx_rate_source: "auto"` — sans erreur, sans avertissement. Conséquence
    mesurée en aval : `weighted_fx_rate` tombe à `None`, donc `invested_eur` et
    `dividends_eur` aussi, donc la ligne **sort silencieusement des totaux
    EUR** (`portfolio_service` garde ses compteurs derrière `is not None`). Une
    transaction saisie un jour où la source est muette devenait invisible dans
    le total du portefeuille, et rien ne la distinguait d'une ligne jamais
    saisie.

    503 et non 400 : la requête est bonne, c'est la source qui manque, et ça se
    retente. Le message nomme l'échappatoire — `fx_rate_to_eur` est accepté en
    entrée, précisément pour que l'appelant puisse passer outre une panne.
    """
    if payload.currency == "EUR":
        return 1.0, "auto"
    if payload.fx_rate_to_eur is not None:
        await _refuse_an_inverted_manual_rate(payload, fx)
        return payload.fx_rate_to_eur, "manual"
    resolved = await fx.get_eurusd_rate_at_date(payload.date)
    eurusd, source = resolved if resolved else (None, None)
    rate = FXService.usd_to_eur_rate(eurusd)
    if rate is None:
        raise SourceUnavailableError(
            "ecb",
            f"taux EUR/USD indisponible au {payload.date.isoformat()}",
        )
    return rate, source


class TransactionRestoreIn(TransactionIn):
    """Une ligne de sauvegarde, telle que `GET /transactions` la sert.

    Étend `TransactionIn` des trois champs que la création ignore — et c'est
    précisément l'écart mesuré (`docs/phase0/phase0_portefeuille.md` §2.7c) :
    `id`, `created_at` et `fx_rate_source` étaient perdus à la restauration.
    Le dernier était le plus vicieux : `fx_rate_to_eur` étant accepté en
    entrée, `_resolve_fx_rate` classait la ligne restaurée en `"manual"`. Le
    taux était préservé, **sa provenance était falsifiée** — et une provenance
    fausse est pire qu'absente, puisqu'elle ne se remarque pas.

    Les trois restent OPTIONNELS : une restauration à partir d'un fichier
    écrit à la main reste possible, et retombe alors sur les mêmes défauts que
    la création (id neuf, `created_at` au moment de l'écriture, provenance
    déduite). Ce qui compte est que le dump du dépôt, lui, revienne intact.
    """

    # Une restauration REJOUE l'existant : les quatre lignes réelles à
    # `net_cash_flow: null` (#16, #18, #21, #22) doivent y revenir telles
    # quelles. Exiger le champ ici rendrait la sauvegarde antérieure à la
    # 12e garde irrécupérable — et la règle du tout ou rien ferait échouer
    # les 26 lignes pour 4 trous. La garde vaut pour les écritures futures ;
    # elle n'a pas à juger le passé qu'on lui redonne.
    _REPLAYS_HISTORY: ClassVar[bool] = True

    id: int | None = Field(default=None, gt=0, lt=MAX_TRANSACTION_ID)
    fx_rate_source: str | None = Field(default=None, max_length=20)
    created_at: datetime | None = None


async def _resolved_fields(
    payload: TransactionIn, fx: FXService
) -> dict[str, Any]:
    """Champs prêts à écrire, partagés par POST et PUT.

    Les deux handlers portaient la MÊME séquence recopiée — contrôle du type,
    résolution du change, repli de `dividend_amount` sur `net_cash_flow`. Trois
    règles en double, donc trois occasions de n'en corriger qu'une. Le contrôle
    du type est parti dans le modèle ; le reste vit ici, une seule fois.

    C'est aussi ici que `SourceUnavailableError` devient un 503 : ce helper est
    du code de ROUTE, donc l'endroit où la traduction HTTP est permise. La
    faire dans les deux handlers dupliquerait ce qu'on vient de fusionner.
    """
    try:
        fx_rate, fx_source = await _resolve_fx_rate(payload, fx)
    except SourceUnavailableError as e:
        logger.warning("Transaction refusée : %s", e)
        raise HTTPException(
            503,
            f"{e.reason}. Réessayer, ou fournir `fx_rate_to_eur` pour "
            "enregistrer la transaction sans attendre la source.",
        ) from e
    dividend_amount = payload.dividend_amount
    if payload.transaction_type == "DIVIDEND" and dividend_amount is None:
        dividend_amount = payload.net_cash_flow
    return {
        "date": payload.date,
        "transaction_type": payload.transaction_type,
        "ticker": payload.ticker,
        "company": payload.company,
        "isin": payload.isin,
        "quantity": payload.quantity,
        "unit_price": payload.unit_price,
        "currency": payload.currency,
        "fees": payload.fees,
        "net_cash_flow": payload.net_cash_flow,
        "fx_rate_to_eur": fx_rate,
        "fx_rate_source": fx_source,
        "dividend_amount": dividend_amount,
        "dividend_gross_amount": payload.dividend_gross_amount,
        "dividend_withholding_tax": payload.dividend_withholding_tax,
        "notes": payload.notes,
    }


@asynccontextmanager
async def _refused_by_the_base(db: AsyncSession) -> AsyncIterator[None]:
    """Un refus d'un garde-fou de la base (lot 22-1) devient un 422 ou un 409.

    La base est plus stricte que `TransactionIn` sur quelques points (un
    dividende porte un montant égal à son flux, un versement est sur `CASH`),
    et le sera à chaque garde-fou ajouté. Sans cette traduction, la saisie qui
    les heurte sortirait en 500 sans dire laquelle. Le nom de la contrainte est
    le message : il dit la règle en français. Une autre erreur d'intégrité
    (clé primaire, NOT NULL) n'est pas traduite.
    """
    try:
        yield
    except IntegrityError as e:
        await db.rollback()
        name = transactions_contract.violated_constraint(str(e.orig))
        if name is None:
            raise
        if name == transactions_contract.UNIQUE_NAME:
            raise HTTPException(
                409,
                "Opération déjà saisie : une ligne porte la même date, le même "
                "type, le même titre, la même devise et les mêmes montants "
                f"({name}). Rien n'a été écrit.",
            ) from e
        if name == transactions_contract.EXCLUDE_NAME:
            raise HTTPException(
                409,
                "Ce titre est déjà saisi avec un autre ISIN : un ticker ne porte "
                f"qu'un ISIN ({name}). Rien n'a été écrit.",
            ) from e
        if name == transactions_contract.EXCLUDE_TICKER_NAME:
            raise HTTPException(
                409,
                "Cet ISIN est déjà saisi sous un autre ticker : un ISIN ne porte "
                f"qu'un ticker ({name}). Rien n'a été écrit.",
            ) from e
        raise HTTPException(
            422, f"Refusée par la base : règle {name}. Rien n'a été écrit."
        ) from e


async def _ticker_from_isin(
    payload: TransactionIn, db: AsyncSession, exclude_id: int | None = None
) -> TransactionIn:
    """Le ticker qu'impose l'ISIN déjà saisi — complété, ou refusé en 422.

    Vaut avant le DDL du lot 22-2 : sous deux tickers, l'un des deux passe et
    rien n'est complété.
    """
    if payload.isin is None or payload.transaction_type in CASH_MOVEMENTS:
        return payload
    known = await isin_ticker.entered_tickers(db, payload.isin, exclude_id)
    named = " et ".join(f"« {ticker} »" for ticker in known)
    if payload.ticker is None:
        if len(known) == 1:
            return payload.model_copy(update={"ticker": known[0]})
        raise HTTPException(
            422,
            f"{payload.transaction_type} exige un ticker : l'ISIN {payload.isin} "
            + (f"est saisi sous {named}." if known else "n'a encore jamais été saisi."),
        )
    if known and payload.ticker not in known:
        raise HTTPException(
            422,
            f"L'ISIN {payload.isin} est déjà saisi sous {named}, pas sous "
            f"« {payload.ticker} ». Rien n'a été écrit.",
        )
    return payload


@router.get("/isin/{isin}")
async def get_isin_ticker(
    isin: str, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Le ticker déjà saisi sous cet ISIN, et les cotations proposées.

    `ticker` ne vient QUE des opérations saisies (`source: transactions`) ;
    jamais saisi ou saisi sous deux tickers, il vaut `null` avec sa raison.
    `proposals` ne choisit rien. **422** sur un ISIN de clé fausse.
    """
    code = isin.strip().upper()
    if not is_valid_isin(code):
        raise HTTPException(422, f"ISIN invalide (clé de contrôle) : {isin!r}")
    known = await isin_ticker.entered_tickers(db, code)
    ticker = known[0] if len(known) == 1 else None
    return {
        "isin": code,
        "ticker": ticker,
        "source": "transactions" if ticker else None,
        "ticker_unavailable_reason": (
            None if ticker else "several_tickers" if known else "never_entered"
        ),
        "entered_tickers": known,
        "proposals": await isin_ticker.universe_proposals(db, code),
        "proposals_note": isin_ticker.PROPOSALS_NOTE,
    }


@router.post("/transactions")
async def create_transaction(
    payload: TransactionIn,
    db: AsyncSession = Depends(get_db),
    fx: FXService = Depends(get_fx),
) -> dict[str, Any]:
    """Crée une transaction. Le taux EUR/USD est résolu auto si non fourni.

    **422** sur un corps invalide — type inconnu, devise non gérée, quantité
    négative, ISIN de clé fausse, date hors bornes, `net_cash_flow` absent ou
    incohérent sur un ordre, ticker étranger à celui sous lequel l'ISIN est déjà
    saisi. `ticker` peut être omis quand l'ISIN est connu : il est complété.
    **503** quand le change ne se résout pas : fournir `fx_rate_to_eur` permet
    alors de passer outre.
    """
    payload = await _ticker_from_isin(payload, db)
    tx = Transaction(**await _resolved_fields(payload, fx))
    db.add(tx)
    async with _refused_by_the_base(db):
        await db.commit()
    await db.refresh(tx)
    return tx.to_dict()


# Plafond de lignes par restauration. Un portefeuille personnel à 10 000
# transactions représente une quarantaine d'années d'activité quotidienne : la
# borne ne gêne aucun usage réel et empêche qu'un corps mal formé fasse
# construire des dizaines de milliers d'objets ORM avant d'échouer.
MAX_BULK_ROWS = 10_000


@router.post("/transactions/bulk", response_model=None)
async def restore_transactions(
    payload: list[TransactionRestoreIn],
    replace: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    fx: FXService = Depends(get_fx),
) -> dict[str, Any] | JSONResponse:
    """Restaure en UN appel le tableau que `GET /transactions` sert.

    C'est ce qui rend la sauvegarde hebdomadaire de `CLAUDE.md` réellement
    utilisable. Avant, la promesse « la forme exacte que `POST /transactions`
    réavale » était approximative sur trois points mesurés : le dump est un
    **tableau** quand la création accepte un **objet** — restaurer 500 lignes
    demandait 500 appels ; et `id`, `created_at` et `fx_rate_source` ne
    survivaient pas.

    **Tout ou rien.** Une seule ligne invalide fait échouer le corps entier en
    422 avant que la base ne soit touchée, et les insertions partagent une
    transaction unique. Une restauration à moitié faite serait pire que pas de
    restauration : on ne saurait plus ce qui manque.

    **La 12e garde ne s'applique PAS ici**, et c'est délibéré : une
    restauration rejoue une histoire déjà écrite. Les quatre lignes réelles
    dont `net_cash_flow` est absent (#16, #18, #21, #22) sont antérieures à la
    garde ; l'appliquer ferait échouer les 26 lignes du dump pour 4 trous, sur
    la seule table que le dépôt ne sait pas reconstruire. Le lecteur reste
    tolérant, l'écrivain devient strict.

    **L'ORDRE des étapes est la garantie**, pas les étapes elles-mêmes. Le
    change de toutes les lignes est résolu AVANT la purge — sans quoi un 503
    sur la douzième ligne laisserait une table vidée et rien pour la remplir.
    C'est la leçon de `POST /import` (PR #58), appliquée avant d'en avoir eu
    besoin plutôt qu'après.
    """
    if not payload:
        raise HTTPException(422, "Corps vide : rien à restaurer.")
    if len(payload) > MAX_BULK_ROWS:
        raise HTTPException(
            422, f"{len(payload)} lignes : plafond de {MAX_BULK_ROWS} par appel."
        )

    # 1. Résolution complète AVANT toute écriture. Peut lever un 503.
    rows: list[dict[str, Any]] = []
    for line in payload:
        fields = await _resolved_fields(line, fx)
        if line.fx_rate_source is not None:
            # La provenance vient du dump, jamais d'une déduction : c'est
            # exactement le champ que la restauration falsifiait.
            fields["fx_rate_source"] = line.fx_rate_source
        if line.id is not None:
            fields["id"] = line.id
        if line.created_at is not None:
            fields["created_at"] = line.created_at
        rows.append(fields)

    # 2. État de la cible.
    existing = await db.scalar(select(func.count()).select_from(Transaction))
    if existing and not replace:
        raise HTTPException(
            409,
            f"{existing} transactions déjà présentes. Relancer avec "
            "replace=true pour les remplacer — les lignes écrasées sont "
            "rendues dans la réponse.",
        )

    # 3. Purge, en gardant de quoi la défaire. Même contrat que `/import`.
    replaced: list[dict[str, Any]] = []
    if replace and existing:
        current = await db.execute(
            select(Transaction).order_by(Transaction.date, Transaction.id)
        )
        replaced = [tx.to_dict() for tx in current.scalars().all()]
        await db.execute(delete(Transaction))

    # 4. Insertion.
    for fields in rows:
        db.add(Transaction(**fields))

    # 5. La séquence, et c'est le piège de la restauration fidèle. Insérer des
    # `id` EXPLICITES ne fait pas avancer la séquence Postgres : la prochaine
    # création automatique reprendrait à 1 et heurterait une clé primaire déjà
    # prise. Le défaut ne se voit pas à la restauration — il se voit à la
    # transaction SUIVANTE, c'est-à-dire loin de sa cause.
    explicit_ids = [f["id"] for f in rows if "id" in f]
    sequence_reset_to: int | None = None
    if explicit_ids:
        async with _refused_by_the_base(db):
            await db.flush()
        sequence_reset_to = max(explicit_ids)
        try:
            await db.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('transactions', 'id'), "
                    ":value)"
                ),
                {"value": sequence_reset_to},
            )
        except Exception as e:  # noqa: BLE001
            # Le moteur ne connaît pas les séquences (SQLite en test) ou la
            # colonne n'en a pas. La restauration reste bonne ; c'est la
            # création suivante qui est exposée, et le champ le dit.
            logger.warning("Séquence non recalée (%s)", e)
            sequence_reset_to = None

    # Un refus de la base annule TOUT, purge comprise : même tout ou rien que
    # le 422 de validation.
    async with _refused_by_the_base(db):
        await db.commit()
    logger.info(
        "Restauration : %d lignes, %d écrasées, séquence recalée à %s",
        len(rows),
        len(replaced),
        sequence_reset_to,
    )
    return {
        "restored": len(rows),
        "ids": [f.get("id") for f in rows],
        "replaced": replaced,
        "replaced_count": len(replaced),
        "sequence_reset_to": sequence_reset_to,
    }


@router.get("/transactions")
async def list_transactions(
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Liste toutes les transactions (ordre chronologique)."""
    result = await db.execute(
        select(Transaction).order_by(Transaction.date, Transaction.id)
    )
    return [tx.to_dict() for tx in result.scalars().all()]


@router.get("/transactions/{tx_id}")
async def get_transaction(
    tx_id: int, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Récupère une transaction par id."""
    tx = await db.get(Transaction, tx_id)
    if tx is None:
        raise HTTPException(404, f"Transaction {tx_id} introuvable")
    return tx.to_dict()


@router.put("/transactions/{tx_id}")
async def update_transaction(
    tx_id: int,
    payload: TransactionIn,
    db: AsyncSession = Depends(get_db),
    fx: FXService = Depends(get_fx),
) -> dict[str, Any]:
    """Met à jour une transaction existante. Mêmes gardes que la création.

    Date et devise inchangées, sans `fx_rate_to_eur` au corps : le taux
    enregistré et sa provenance sont CONSERVÉS. Le front n'envoie pas le champ,
    et le recalculer récrivait l'historique à chaque modification (D62-2).
    """
    tx = await db.get(Transaction, tx_id)
    if tx is None:
        raise HTTPException(404, f"Transaction {tx_id} introuvable")

    # Une ligne dont ni le ticker ni l'ISIN ne bougent n'est pas rejugée : une
    # note doit rester modifiable sur une ligne saisie avant la règle.
    if (payload.ticker, payload.isin) != (tx.ticker, tx.isin):
        payload = await _ticker_from_isin(payload, db, exclude_id=tx_id)

    # Le change est résolu AVANT la première écriture sur l'objet : un 503 en
    # cours de mise à jour laisserait sinon la ligne à moitié modifiée.
    keep = (
        payload.fx_rate_to_eur is None
        and tx.fx_rate_to_eur is not None
        and (tx.date, tx.currency) == (payload.date, payload.currency)
    )
    if keep:
        payload = payload.model_copy(update={"fx_rate_to_eur": tx.fx_rate_to_eur})
    fields = await _resolved_fields(payload, fx)
    if keep:
        fields["fx_rate_source"] = tx.fx_rate_source
    # Lot 22-3b : le formulaire du front n'envoie pas encore le brut ni la
    # retenue. Absents du corps, ils sont CONSERVÉS sur un dividende — sinon
    # corriger une note effacerait ce qui a été lu sur le relevé. Un `null`
    # envoyé les vide ; une ligne qui n'est plus un dividende les perd (la
    # base les y refuse).
    if payload.transaction_type == "DIVIDEND":
        for name in transactions_contract.DIVIDEND_COLUMN_NAMES:
            if name not in payload.model_fields_set:
                fields[name] = getattr(tx, name)
    for field, value in fields.items():
        setattr(tx, field, value)

    async with _refused_by_the_base(db):
        await db.commit()
    await db.refresh(tx)
    return tx.to_dict()


@router.delete("/transactions/{tx_id}")
async def delete_transaction(
    tx_id: int, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Supprime une transaction."""
    tx = await db.get(Transaction, tx_id)
    if tx is None:
        raise HTTPException(404, f"Transaction {tx_id} introuvable")
    await db.delete(tx)
    await db.commit()
    return {"deleted": tx_id}


@router.get("/summary")
async def get_summary(
    db: AsyncSession = Depends(get_db),
    service: PortfolioService = Depends(get_portfolio_service),
) -> dict[str, Any]:
    """Positions ouvertes/clôturées valorisées + agrégats EUR."""
    reads = await read_portfolio(db)
    # D304 : lire tout, RENDRE, puis appeler --- le motif de D291, sur la route
    # que le rail et la Synthèse ouvrent à CHAQUE visite. Mesuré hors réseau par
    # `scripts.measure_d291_connexion_pendant_reseau` : **23 appels réseau sur 23**
    # partaient avec la connexion tenue, quand les cinq autres routes mesurées
    # étaient déjà à 0. En production le 2026-12-28, ce sont les 25 connexions de
    # la réserve qui étaient tenues 37 min sur le même `SELECT transactions`,
    # pendant un appel Yahoo de 35 min, et toute route lisant la base sortait en
    # `store_unreachable` au bout de 10 s --- Eurostat, BRI et OFR mesurées.
    #
    # `read_portfolio` fait LES DEUX lectures de cette pile et rien d'autre, et
    # `get_portfolio_summary` acceptait déjà `PortfolioReads` : la lecture des
    # transactions passe par le MÊME `_select_transactions`, donc le même ordre.
    await release_session(db)
    return await service.get_portfolio_summary(reads)


@router.get("/dca")
async def get_dca(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Cible déclarée, versé réel par mois, écart. CONSTAT, jamais conseil.

    Endpoint DÉDIÉ et non une extension de `/summary`, pour trois raisons :
    il y a une écriture (la cible se saisit) et un `PUT` greffé sur une lecture
    agrégée mélangerait deux natures ; la série grandit d'un mois par mois, quand
    `/summary` est reconstruit à chaque appel sans cache ; et `SUMMARY_SHAPE_VERSION`
    ne bouge pas, donc aucun consommateur existant ne change de contrat.

    200 avec `unavailable_reason` quand la cible n'est pas encore saisie ou
    qu'aucun versement n'est enregistré — jamais 404 : ne pas avoir posé de
    cible est un état, pas une ressource absente.
    """
    result = await db.execute(
        select(Transaction).order_by(Transaction.date, Transaction.id)
    )
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    settings = await db.get(PortfolioSettings, SETTINGS_ROW_ID)
    target = settings.dca_target() if settings else None
    # `today` est passé et jamais lu dans le module : le mois courant décide d'un
    # statut, donc il doit être fixable par un test. Horloge UTC, comme le reste
    # des horodatages du dépôt.
    return compute_dca(transactions, target, datetime.now(timezone.utc).date())


@router.get("/order-ticket")
async def get_order_ticket(
    request: Request,
    amount_eur: float | None = Query(None, gt=0),
    exchange: str | None = Query(None, description="code MIC : " + ", ".join(SUPPORTED_EXCHANGES)),
    session_date: date | None = Query(None),
    symbol: str | None = Query(None, description="ticker du portefeuille, pour l'écart estimé"),
    account_currency: str | None = Query(
        None, description="devise du compte de courtage, DÉCLARÉE (jamais déduite)"
    ),
    order_currency: str | None = Query(
        None, description="devise de cotation de l'instrument, DÉCLARÉE"
    ),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Fiche d'ordre : frais d'ordre OBSERVÉ, montant d'équilibre, verdict, séance.

    Lecture seule de `transactions`. Le frais est la médiane de ce que le compte
    a réellement payé par ordre (Phase 0 du lot 8 : un euro fixe), jamais une
    grille tarifaire. `limit_exceeded` ne vaut que `true` ou `null` : le frais
    d'ordre seul est une borne basse du coût complet, dont la jambe de change
    n'est dans aucune table.

    `exchange` (lot 8b-2) : la séance de cette place le jour `session_date`
    (aujourd'hui UTC par défaut), ou la suivante s'il est fermé. Seules les cinq
    places recoupées en Phase 0 §4 sont acceptées ; la place n'est jamais
    déduite du symbole.

    `account_currency` et `order_currency` (lot 8c-1) : le barème publié de XTB,
    déposé dans `docs/sources/` avec son empreinte, est servi sous
    `published_schedule` — commission par palier de chiffre d'affaires du mois
    calendaire (**0 %, minimum 0 EUR** sur ce compte, ce que le relevé contredit,
    ticket `#209`), majoration de conversion de **0,5 %** quand les deux devises
    déclarées diffèrent, et taxe locale de la place déclarée. Les deux devises
    sont DÉCLARÉES et jamais déduites : la donnée ne dit pas si un ordre a été
    converti. `limit_exceeded` garde son asymétrie, sur une borne basse qui
    inclut désormais le barème.

    `symbol` (lot 8b-3) : l'écart acheteur-vendeur ESTIMÉ sur ce titre, par
    l'estimateur EDGE, sur les **252 dernières séances** — la seule fenêtre dont
    la bande de l'estimateur tienne sous 25 % de l'écart vrai à 0,50 %
    (`docs/phase0/edge-fenetre.md`). Servi avec sa bande de simulation, le
    nombre de séances, les bornes de la fenêtre et le pire rendement quotidien
    de la fenêtre — **aucune séance n'est écartée**, pas même celle d'un saut :
    retirer une séance fabriquerait un écart de nuit. L'écart n'entre pas dans
    le verdict de frais. Série NON ajustée des dividendes, comme l'Altman Z.
    """
    exchange = exchange.upper() if exchange else None
    if exchange is not None and exchange not in SUPPORTED_EXCHANGES:
        raise HTTPException(
            status_code=422,
            detail=f"place non recoupée : {exchange} (acceptées : {', '.join(SUPPORTED_EXCHANGES)})",
        )
    session = compute_session(exchange, session_date or datetime.now(timezone.utc).date())
    result = await db.execute(
        select(Transaction).order_by(Transaction.date, Transaction.id)
    )
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    spread = await _order_ticket_spread(request, symbol)
    today = datetime.now(timezone.utc).date()
    return compute_order_ticket(
        transactions,
        amount_eur,
        session,
        spread,
        # Le palier de commission se compte par MOIS CALENDAIRE : le mois est
        # donc une entrée, fixable par un test, comme le `today` de `/dca`.
        month=(session_date or today).strftime("%Y-%m"),
        exchange=exchange,
        account_currency=account_currency.upper() if account_currency else None,
        order_currency=order_currency.upper() if order_currency else None,
    )


async def _order_ticket_spread(
    request: Request, symbol: str | None
) -> dict[str, Any] | None:
    """L'écart estimé du titre, ou `None` si aucun titre n'est demandé.

    La série est lue NON AJUSTÉE des dividendes (`auto_adjust=False`) : une
    série rebasée déplace les relations entre séances consécutives dont EDGE
    est fait. Le ticker du portefeuille est résolu en symbole de cotation
    (`AIXA` → `AIXA.DE`) par le mapping existant, jamais par une seconde
    définition.

    Une série muette ne tue pas la fiche : elle rend un bloc dont
    `unavailable_reason` est nommé. Mesuré deux fois sur `VOXR.DE`, ligne du
    portefeuille réel, qui lève chez yfinance.
    """
    if not symbol:
        return None
    quote_symbol = resolve_quote_ticker(symbol)
    yfsvc = getattr(request.app.state, "yfinance", None)
    if yfsvc is None:
        return {
            **estimate_spread([]),
            "symbol": symbol,
            "quote_symbol": quote_symbol,
            "unavailable_reason": "source_unavailable",
        }
    try:
        rows = await yfsvc.get_history(
            quote_symbol, period="2y", interval="1d", auto_adjust=False
        )
    except Exception as exc:  # noqa: BLE001 — une série muette est un fait
        logger.info("order-ticket écart %s indisponible : %s", quote_symbol, exc)
        rows = None
    if not rows:
        return {
            **estimate_spread([]),
            "symbol": symbol,
            "quote_symbol": quote_symbol,
            "unavailable_reason": "source_unavailable",
        }
    normalised = [
        {
            "date": str(r.get("Date") or r.get("date") or "")[:10],
            "open": r.get("Open", r.get("open")),
            "high": r.get("High", r.get("high")),
            "low": r.get("Low", r.get("low")),
            "close": r.get("Close", r.get("close")),
        }
        for r in rows
    ]
    return {
        **estimate_spread(normalised),
        "symbol": symbol,
        "quote_symbol": quote_symbol,
    }


@router.put("/dca/target")
async def put_dca_target(
    payload: DcaTargetIn, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Enregistre la cible de versement mensuel. Hors MCP, à dessein.

    Les outils MCP sont en lecture seule par construction : un agent ne fixe pas
    l'objectif d'épargne de l'utilisateur. La lecture, elle, est exposée.

    La ligne est créée au premier appel et mise à jour ensuite — pas d'historique
    de cible, et le payload ne prétend pas en avoir : `set_at` date la DERNIÈRE
    saisie, il ne borne pas la période d'application.
    """
    settings = await db.get(PortfolioSettings, SETTINGS_ROW_ID)
    if settings is None:
        settings = PortfolioSettings(id=SETTINGS_ROW_ID)
        db.add(settings)

    settings.dca_target_min_eur = payload.min_eur
    settings.dca_target_max_eur = payload.max_eur
    settings.dca_target_set_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(settings)
    return settings.dca_target()


@router.get("/history")
async def get_history(
    db: AsyncSession = Depends(get_db),
    service: PortfolioService = Depends(get_portfolio_service),
) -> dict[str, Any]:
    """Courbe de valeur du portefeuille en EUR, une valeur par séance.

    Reconstruite depuis `transactions` à chaque appel : quantité détenue ce
    jour-là × clôture du jour ÷ change du jour. Rien n'est stocké.

    **200 avec `points: []` et une raison**, jamais 404 ni 503 : un portefeuille
    sans transaction n'a pas de courbe, et ce n'est ni une ressource absente ni
    une panne. Une ligne dont la source est muette sort dans `silent_sources`
    et dans les `unpriced_lines` des points concernés — la courbe vit, amputée
    et le disant.

    Trois choix nommés dans le payload plutôt que déduits :
    `calendar_rule: "union"` (contre l'intersection de `/portfolio/risk`),
    `stale_price_policy: "carry_forward"` avec son plafond, et
    `price_series: "close_split_adjusted_only"` — les clôtures sont ajustées
    des splits et PAS des dividendes.
    """
    reads = await read_portfolio(db)
    # D304 : même motif que `/summary` ci-dessus. Mesuré hors réseau :
    # **15 appels réseau sur 15** partaient avec la connexion tenue.
    #
    # Coût assumé et MESURÉ : `read_portfolio` lit aussi la carte des secteurs,
    # dont cette route n'a pas besoin --- une requête `IN (...)` de plus sur une
    # colonne indexée, donc `lectures` passe de 1 à 2 dans la mesure. On le paie
    # plutôt que de fabriquer un relevé à moitié rempli : `PortfolioReads` promet
    # le secteur de CHAQUE ticker, et un `{}` ferait compter « cherché, pas
    # trouvé » au prochain appelant qui lirait `sectors`.
    await release_session(db)
    return await service.get_portfolio_history(reads)


async def _open_tickers(db: AsyncSession) -> list[str]:
    """Les tickers des lignes OUVERTES, lus dans `transactions` (lecture seule)."""
    result = await db.execute(select(Transaction).order_by(Transaction.date))
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    return sorted(
        {p["ticker"] for p in compute_positions(transactions)["open_positions"]}
    )


@router.get("/close-check")
async def get_close_check(
    request: Request,
    db: AsyncSession = Depends(get_db),
    service: PortfolioService = Depends(get_portfolio_service),
) -> dict[str, Any]:
    """Les clôtures qui valorisent chaque ligne ouverte, recoupées par TwelveData.

    Lot 20-2. La référence est la série même de `/portfolio/history`
    (yfinance, ajustée des splits et pas des dividendes) ; le second avis est
    `/time_series` de TwelveData, sur les 60 dernières séances closes. Une
    séance est signalée au-delà de 10 points de base, seuil fixé avant la
    mesure 20-0 ; l'écart est servi brut. **Ne corrige rien.**

    200 dans tous les cas : sans ligne ouverte, `lines: []` et
    `unavailable_reason: no_open_position` ; une ligne que TwelveData refuse
    sort `checked: false`, `second_source_not_covered` ; sans clé,
    `second_source_unconfigured`.
    """
    tickers = await _open_tickers(db)
    await release_session(db)
    until = last_closed_session_date()

    cache: Cache | None = getattr(request.app.state, "cache", None)
    key = portfolio_close_check.cache_key(tickers, until)
    cached = await cache.get(key) if cache is not None else None
    if cached is not None:
        return cached

    td = getattr(request.app.state, "twelvedata", None)
    payload = await portfolio_close_check.collect(
        tickers,
        # La série de la courbe, pas une relecture à part : c'est elle qui
        # valorise, c'est donc elle qu'on contrôle.
        load_reference=service._load_close_series,
        try_time_series=(
            td.time_series_attempt
            if td is not None and getattr(td, "api_key", None)
            else None
        ),
        until=until,
    )
    if cache is not None and portfolio_close_check.cacheable(payload):
        await cache.set(key, payload, CACHE_TTL["portfolio_close_check"])
    return payload


@router.get("/benchmark")
async def get_benchmark(
    db: AsyncSession = Depends(get_db),
    service: PortfolioService = Depends(get_portfolio_service),
) -> dict[str, Any]:
    """Les MÊMES flux, aux MÊMES dates, placés dans l'ETF de référence.

    « Flux pour flux », pas « indice base 100 » : seule la première lecture
    répond à la question d'un DCA, où l'essentiel du résultat vient de QUAND
    l'argent est entré. L'écart est servi en **points annualisés** —
    « 30 % de mieux » sur deux taux serait lisible de trois façons.

    Le benchmark vit dans `app/config_portfolio.py`, édité par PR : c'est la
    même réponse qu'à la cible d'allocation, et pour la même raison —
    `transactions` est la seule table non reconstructible du dépôt, et en
    ajouter une seconde doublerait ce risque pour trois constantes.

    **200 avec `unavailable_reason`**, jamais 404 ni 503 : un portefeuille sans
    flux n'a rien à comparer, et un symbole de benchmark muet est un défaut de
    source, pas une ressource absente.

    `caveats` porte les trois asymétries, toutes en faveur du benchmark — pas
    de frais, distributions réinvesties brutes, flux supposés identiques.
    """
    reads = await read_portfolio(db)
    # D291 : lire tout, RENDRE, puis appeler. Mesuré : 41 appels réseau sur 41
    # partaient avec la connexion tenue, 20,27 s de bout en bout à froid (D290).
    await release_session(db)
    return await service.get_portfolio_benchmark(reads)


@router.get("/benchmark/composition")
async def get_benchmark_composition(
    service: PortfolioService = Depends(get_portfolio_service),
) -> dict[str, Any]:
    """Principales positions, poids sectoriels et frais du benchmark.

    Décrit le FONDS, pas le portefeuille — d'où l'absence de session : ce
    panneau répond même quand la base est absente.

    **« Principales positions » et jamais « composition » du fonds.**
    `top_holdings` sert 10 lignes, mesurées à **36,43 %** de l'encours ;
    `weight_covered`, `weight_not_covered` et `is_complete_portfolio: false`
    existent pour qu'un consommateur ne normalise pas ces dix poids à 100 %.

    **Les frais sont une FRACTION** (`0.006` = 0,60 %), et `fees.unit` le dit.
    Le second témoin mesuré, `.info.netExpenseRatio`, vaut `0.6` — un
    POURCENTAGE du même chiffre. Les deux concordent et ne s'additionnent
    jamais ; c'est la classe de défaut déjà payée sur les cotations en
    sous-unité (`GBp` ×100).

    **Le taux de rotation est une FRACTION lui aussi** (`0.3295` = 32,95 %), et
    `holdings_turnover.unit` le dit depuis le `shape_version` **`v2`** — il
    était servi en nombre nu. **Cette fraction n'est PAS bornée par 1** : la
    même ligne amont rend `6.35` sur BIL, donc aucun consommateur ne peut
    supposer `<= 1`. Contrairement aux frais, cette ligne n'a **aucun jumeau en
    pourcentage** chez la source : c'est la comparaison entre fonds qui a fixé
    l'unité (`docs/phase0/benchmark-turnover-unit.md`).

    **`refused_fields` nomme ce qui n'est PAS servi, avec sa mesure** :
    l'encours (deux témoins irréconciliables, dont un artefact démontré par sa
    colonne `Category Average`) et les quatre multiples d'`equity_holdings`
    (un P/E de 0,03911 n'existe pas). Un refus muet serait indiscernable d'un
    oubli.

    **200 avec `unavailable_reason`**, jamais 404 ni 503 — même contrat que
    `/benchmark`, dont ce panneau partage le sous-onglet. Quatre raisons
    distinctes : `not_a_fund` (le symbole répond mais n'est pas un fonds),
    `symbol_not_found`, `source_unavailable`, `no_benchmark_sector_weightings`.
    """
    return await service.get_benchmark_composition()


@router.get("/benchmark/sector-gaps")
async def get_benchmark_sector_gaps(
    db: AsyncSession = Depends(get_db),
    service: PortfolioService = Depends(get_portfolio_service),
) -> dict[str, Any]:
    """Écarts de poids sectoriel du portefeuille contre le benchmark.

    **Deux nomenclatures, une table EXPLICITE.** Le fonds est classé par Yahoo
    (11 clés snake_case), le portefeuille en GICS niveau 1 (`universe.sector`).
    La correspondance est une bijection 11↔11 écrite à la main : une
    normalisation de chaînes ne rapproche correctement que **4 paires sur 11**,
    et les 7 poids ratés tomberaient hors du total sans que la somme cesse
    d'avoir l'air juste. `sector_mapping_rule` nomme la règle, et les deux
    taxonomies sont servies.

    Elle rapproche des **libellés**, pas des **constituants** : Yahoo et GICS
    ne classent pas chaque société identiquement, et `caveats` le dit.

    **Les ONZE secteurs sont énumérés**, y compris les sept que le
    portefeuille ne détient pas — à `0.0`, parce que le dénominateur est connu
    et qu'aucun euro n'y est placé. C'est l'écart assumé avec `by_sector` de
    `/summary`, qui n'énumère que les secteurs présents : là-bas on décrit une
    répartition, ici on en compare deux.

    **Rien n'est jeté en silence.** Une ligne sans secteur connu va dans
    `portfolio_unknown_sector`, jamais répartie au prorata ni retirée du
    total ; une clé amont inconnue va dans `unmapped`. `totals` sert les trois
    termes de l'identité de clôture (`portfolio_mapped_pct`,
    `portfolio_unknown_pct`, `benchmark_pct`) et `gap_sum_closes` dit si elle
    tient — le benchmark sommant à **1,000000004** et non à 1.

    **AUCUN VERDICT.** Un écart se mesure : le signe porte l'information
    (positif = le portefeuille pèse plus), et il n'y a ni seuil, ni couleur
    d'alerte, ni « à renforcer ». La classification du portefeuille est
    communautaire et n'alimente aucun signal.
    """
    return await service.get_benchmark_sector_gaps(db)


@router.get("/performance")
async def get_performance(
    request: Request,
    db: AsyncSession = Depends(get_db),
    service: PortfolioService = Depends(get_portfolio_service),
    mirr_finance_rate: float | None = Query(
        None, ge=mirr.RATE_MIN, le=mirr.RATE_MAX,
        description=(
            "Taux de FINANCEMENT du MIRR imposé, en FRACTION (0.03 = 3 %). "
            "Il escompte les flux NÉGATIFS (les achats). Sans lui, le taux "
            "posé est l'€STR moyen de la fenêtre, celui que `risk_free` sert "
            "dans la même réponse — et sa provenance reste servie dans les "
            "deux cas."
        ),
    ),
    mirr_reinvestment_rate: float | None = Query(
        None, ge=mirr.RATE_MIN, le=mirr.RATE_MAX,
        description=(
            "Taux de RÉINVESTISSEMENT du MIRR imposé, en FRACTION. Il porte "
            "les flux POSITIFS (ventes, dividendes, valeur terminale) jusqu'à "
            "la date de valorisation. Hypothèse DISTINCTE de celle du "
            "financement, même quand les deux prennent la même valeur."
        ),
    ),
) -> dict[str, Any]:
    """Performance HORS FLUX (TWR) et mesures de risque, contre ISDW.L.

    Route distincte de `/benchmark`, qui répond à une autre question : « les
    mêmes flux dans l'ETF » est un rendement pondéré par l'ARGENT (XIRR),
    celle-ci pondère par le TEMPS. Les mêler ferait dire deux choses à un
    même payload.

    **TROIS mesures de rendement, et elles ne se réconcilient pas.** `twr`
    pondère par le TEMPS ; `money_weighted` porte les deux mesures pondérées
    par l'ARGENT — le `xirr` recopié de `/summary`, et le `mirr` calculé sur
    les MÊMES flux et la MÊME valeur terminale, sous deux taux DÉCLARÉS
    (financement et réinvestissement). Aucune des trois ne classe les autres.

    Le MIRR pose ce que le XIRR suppose. Quand les deux taux valent le XIRR,
    le MIRR vaut le XIRR : l'écart servi dans `mirr_vs_xirr_pp` mesure la
    distance entre les taux posés et le taux interne du portefeuille, et rien
    d'autre. Les deux taux sont surchargeables et leur source est servie.
    Mesures : `docs/phase0/portfolio-mirr.md`.

    **Les rendements sont corrigés des flux du jour** : la courbe de
    `/history` inclut les versements (+316 % mesurés au 2026-09-16), et des
    rendements lus dessus fabriquent une volatilité de 139 % et un krach par
    vente. Achats en début de séance, ventes et dividendes en fin de séance.

    Chaque ratio a son seuil d'observations mesuré : sous le seuil, `value:
    null` et `insufficient_history`, avec les deux comptes. Toutes les
    hypothèses sont servies dans `assumptions` ; le taux sans risque est
    l'€STR (base EUR), nommé dans `risk_free`.

    **200 avec `unavailable_reason`**, jamais 404 ni 503 : même contrat que
    `/history` et `/benchmark`. Payload non caché, reconstruit à chaque appel.
    """
    reads = await read_portfolio(db)
    # D291 : même pile que `/benchmark`, et pire — 70 appels réseau sur 70
    # partaient avec la connexion tenue (0,16 s à froid mesurés par D290).
    await release_session(db)
    return await service.get_portfolio_performance(
        reads,
        getattr(request.app.state, "ecb", None),
        mirr_finance_rate=mirr_finance_rate,
        mirr_reinvestment_rate=mirr_reinvestment_rate,
    )


# `response_model=None` est OBLIGATOIRE ici, et l'oubli ne se voit pas en
# relecture : FastAPI construit le modèle de réponse depuis l'annotation de
# retour AU MOMENT D'ENREGISTRER LA ROUTE, donc à l'import du module. Un
# `dict[str, Any] | JSONResponse` n'est pas un type Pydantic valide, et la
# tentative lève `FastAPIError` — l'application ne démarre plus du tout. Même
# famille de piège que le `from __future__ import annotations` interdit dans les
# modules MCP : une annotation qui casse le boot, pas la requête.
@router.post("/import", response_model=None)
async def import_excel(
    file: UploadFile = File(...),
    replace: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    fx: FXService = Depends(get_fx),
) -> dict[str, Any] | JSONResponse:
    """Importe les transactions depuis un fichier Excel (feuille Transactions).

    `replace=true` purge `transactions` avant d'importer — le seul chemin du
    dépôt qui puisse détruire la seule table non reconstructible. Deux
    garde-fous, décrits dans `portfolio_import.py` :

    - **400 `import_aborted`** quand la purge n'a rien remplacé, qu'une ligne
      en dollars est restée sans taux de change (D63) ou qu'une ligne porte
      une devise non gérée (D64). La purge est annulée par `rollback` et la
      table est intacte. Le corps porte le nombre
      de lignes présentes et le détail des lignes illisibles — c'est ce que
      l'ancien `200 {"imported": 0, "errors": []}` taisait.
    - **`replaced`** dans la réponse de succès : les lignes écrasées, sous la
      forme exacte que sert `GET /transactions`.

    400 et non 422 : le multipart est bien formé, c'est son contenu qui est
    inexploitable. 400 et non 500 : rien n'a échoué, on a refusé.
    """
    content = await file.read()
    try:
        # Une ligne du classeur que la base refuse annule l'import entier,
        # purge comprise (lot 22-1) : 422 nommé, jamais un 500.
        async with _refused_by_the_base(db):
            return await import_from_excel(content, db, fx, replace=replace)
    except ImportAbortedError as e:
        # `JSONResponse` et non `HTTPException` : FastAPI imbriquerait le corps
        # sous `detail`, alors que le dépôt sert des corps PLATS sur ses
        # erreurs étiquetées (`out_of_coverage`, `data_unavailable`). Un
        # troisième format d'erreur obligerait le front à savoir lequel il tient
        # avant de savoir ce qu'il lit.
        #
        # `ErrorResponse` n'est pas réutilisé ici : son troisième champ est
        # `symbol`, qui n'a aucun sens pour un import, et le remplir de `null`
        # pour respecter une forme serait plus trompeur que de ne pas la
        # respecter.
        logger.error("Import refusé : %s", e)
        return JSONResponse(
            status_code=400,
            content={
                "error": "import_aborted",
                "detail": str(e),
                "existing": e.existing,
                "unreadable_rows": e.unreadable_rows,
                "errors": e.errors,
            },
        )


@router.get("/fx/eurusd")
async def get_fx_eurusd(fx: FXService = Depends(get_fx)) -> dict[str, Any]:
    """Taux EUR/USD courant (utile au front pour le formulaire de saisie).

    Le même relevé que `/portfolio/summary`, avec son heure. La « clôture »
    de la barre quotidienne, servie jusqu'à D61, est le cours d'OUVERTURE de
    la journée (`docs/phase0/fx-courant.md`) : 0,31 % d'écart le 27/11.
    """
    snapshot = await fx.get_eurusd_snapshot()
    eurusd = snapshot.get("rate")
    return {
        "pair": "EURUSD",
        "rate": eurusd,
        "usd_to_eur": FXService.usd_to_eur_rate(eurusd),
        "fx_source": FX_SOURCE_YFINANCE if eurusd is not None else None,
        "fx_as_of": snapshot.get("as_of"),
    }


@router.get("/risk")
async def get_risk(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Mesure de risque du portefeuille : covariance empirique + GARCH(1,1).

    Deux blocs, deux niveaux de confiance (`app/services/risk.py`). Positions
    lues dynamiquement depuis les transactions, aucun ticker en dur. Mesure
    seulement : aucune allocation n'est proposée.

    CONTRIBUTION DE CHAQUE LIGNE AU RISQUE — `portfolio.risk_contribution` et
    son jumeau dans `portfolio_eur` : décomposition d'Euler du bloc EMPIRIQUE
    seul. Le bloc `garch` est univarié, il n'existe aucune covariance GARCH
    ici, donc rien n'y est décomposé. DEUX AXES ÉTIQUETÉS, jamais additionnés
    entre eux : `by_ticker` découpe par LIGNE, sur les mêmes clés que
    `weights` ; `by_quote_ticker` découpe par SYMBOLE DE COTATION, donc par
    sous-jacent, et chacun somme à 100 % du même risque. Le second existe
    parce que le premier peut masquer une concentration sans la fausser —
    mesuré, deux lignes de 11,95 % et 11,93 % de poids portent ensemble
    32,89 % du risque. Les σ de la décomposition sont ceux des séances
    INTERSECTÉES du bloc et jamais ceux de
    `positions[].volatility_annualized_pct` : les deux fenêtres s'écartent
    jusqu'à 12,07 points annualisés, et les mélanger fait manquer la
    recomposition de 1,439 %. D'où `recomposition`, qui sert l'écart entre
    Σ w_i·MCTR_i et la volatilité du bloc comme un CHAMP et non comme une
    promesse, avec sa tolérance. Une contribution de 0,0 est une MESURE ; une
    absence porte sa raison. Décision :
    `docs/portfolio-risk-contribution.md`, mesures :
    `docs/phase0/portfolio-risk-contribution.md`.

    404 `out_of_coverage` quand le portefeuille est vide — il n'y a alors pas
    de ressource à servir, et il n'y en aura pas tant qu'aucune transaction
    n'est saisie. 503 quand **aucune** ligne n'a d'historique de prix : c'est
    une panne de source, pas un portefeuille sans risque. Une ligne isolée qui
    tombe dégrade sa ligne, pas la réponse.
    """
    service: RiskService = request.app.state.risk
    positions = await _risk_positions(request, db)
    # D290 : la connexion est RENDUE ici. Mesuré en production : 10,52 s de bout en bout a froid, 0,10 s a chaud.
    await release_session(db)

    try:
        return await service.compute(positions)
    except SourceUnavailableError as e:
        logger.warning("risk : sources indisponibles (%s)", e.reason)
        raise HTTPException(503, "Sources de prix indisponibles")


async def _risk_positions(request: Request, db: AsyncSession) -> list[dict[str, Any]]:
    result = await db.execute(select(Transaction).order_by(Transaction.date))
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    # D291 : rendue ICI, entre la lecture et les plans de splits. Mesuré sur
    # `/sizing` : 7 appels réseau sur 8 partaient avec la connexion tenue, parce
    # que la fermeture de D290 venait APRÈS cette fonction. Les trois routes
    # qui l'appellent gardent leur fermeture : idempotente, elle reste la
    # garantie que leurs tests vérifient, y compris quand ceux-ci remplacent
    # cette fonction entière.
    await release_session(db)
    # Meme raison qu'au `/summary` : `close_native` vient d'un historique
    # retro-ajuste, `quantity` de la base. Sans le plan de splits,
    # `market_value_usd` et donc les POIDS de la covariance seraient faux sur
    # une ligne splittee.
    return await load_positions(request.app.state.yfinance, transactions)


# D252 (F25) : version de FORME du payload caché de la projection. Elle
# entre dans la clé — un changement de forme ne doit pas être servi
# depuis une entrée écrite sous l'ancienne.
_DCA_PROJECTION_VERSION = "v1"


def _dca_projection_cache_key(
    series: dict[str, Any],
    annual_rate_pct: float,
    monthly_contribution: float,
    months: int,
) -> str:
    """Clé CONTENT-ADRESSÉE de la projection : l'empreinte de ses entrées.

    D252 (F25). Une fonction, et pas six lignes dans la route, parce qu'un défi
    l'a exigé : remplacer l'empreinte du contenu par la seule date `as_of` ne
    faisait tomber AUCUN test tant que la construction vivait en ligne — les
    tests ne pouvaient que grepper la présence de `sha256`, pas vérifier ce
    qu'on lui donne. **Une clé de cache est de la logique, donc elle se teste
    comme telle.**

    Pourquoi l'empreinte du CONTENU et pas `as_of` : une transaction saisie
    aujourd'hui change les rendements sans changer la dernière clôture. Une clé
    datée aurait servi la projection d'avant la transaction. Une empreinte du
    contenu ne peut pas être périmée — toute entrée correspond exactement à ses
    entrées, et c'est ce qui rend le TTL libre de ne borner que
    l'accumulation.

    La graine et le nombre de tirages y entrent aussi : ce sont des entrées du
    calcul, et les omettre ferait servir un ancien tirage après leur
    changement.
    """
    empreinte = hashlib.sha256(
        json.dumps(
            [
                sorted((str(k), v) for k, v in series["returns"].items()),
                series["eur_market_value"],
                annual_rate_pct,
                monthly_contribution,
                months,
                dca_projection.SEED,
                dca_projection.DEFAULT_DRAWS,
            ],
            default=str,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    return Cache.build_key(
        "portfolio", "dca_projection", _DCA_PROJECTION_VERSION, empreinte
    )


@router.get("/dca/projection")
async def get_dca_projection(
    request: Request,
    annual_rate_pct: float = Query(..., description="taux annuel EFFECTIF saisi, en %, dans ]-99 ; 100]"),
    monthly_contribution: float = Query(..., ge=0, description="versement mensuel, en euros"),
    months: int = Query(..., ge=dca_projection.MIN_MONTHS, le=dca_projection.MAX_MONTHS, description="durée en mois"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Fourchette de la valeur finale d'un plan de versements (R50, arbitrage `#418`).

    Le rendement et le versement sont SAISIS, jamais proposés ; seul l'aléa
    vient de l'historique. La série est celle du bloc `portfolio_eur` de
    `/portfolio/risk` (mêmes séances intersectées, mêmes poids, par
    `weighted_matrix`), le départ la valeur du portefeuille en euros aux
    clôtures de `as_of`. Décisions et mesures : `docs/phase0/projection-versements.md`
    — rejeu des blocs de 21 séances servi, normale en témoin, sensibilité aux
    σ glissantes. Calcul de 0,4 s à 36 mois, 1,1 s à 120 mois, d'où la borne.

    404 portefeuille vide, 503 aucune ligne n'a d'historique, 422 saisie hors
    borne. Une série trop courte n'est pas une erreur : `replay` sort `null`
    avec `unavailable_reason`, le chiffre de `goal_simulator` reste servi.
    """
    service: RiskService = request.app.state.risk
    positions = await _risk_positions(request, db)
    # D252 (F24, F53) : LA CONNEXION EST RENDUE ICI, avant l'appel réseau et
    # avant les 913 ms de calcul. `Depends(get_db)` la tient jusqu'à la
    # réponse, alors que rien après cette ligne ne touche la base.
    #
    # **CETTE ROUTE GARDE SA FERMETURE EN LIGNE, et c'est D290 qui a cédé.**
    # L'aide `release_session` est née ici et sert les huit autres routes ;
    # celle-ci ne l'appelle pas, parce que D252 a VERROUILLÉ PAR TEXTE la
    # forme de ce bloc : `test_la_fermeture_tolere_une_session_ABSENTE` exige
    # `if db is not None:` et `test_la_projection_REND_sa_connexion_avant_le_
    # reseau_et_le_calcul` cherche `await db.close()` avant `compute_eur_series`.
    # Le critère C4 de D290, posé AVANT la mesure, disait : « si un seul test
    # doit être réécrit pour accommoder le correctif, c'est le correctif qu'on
    # revoit ». Deux devaient l'être. Le comportement est identique dans les
    # deux formes — `release_session(None)` est un no-op — donc rien ne
    # justifiait de toucher aux tests pour gagner une ligne.
    # Tenue mesurée sur cette route : l'appel réseau, puis 0,913 s de calcul
    # en thread, soit près d'une seconde de connexion prise pour rien.
    #
    # `close()` et non une portée explicite, et c'est un essai raté qui l'a
    # imposé : remplacer `Depends(get_db)` par un `async with` maison a cassé
    # trois tests d'un coup, parce que **`Depends` est aussi la couture par
    # laquelle les tests substituent leur session**. Retirer la dépendance
    # retire le point de substitution. `close()` rend la connexion à la
    # réserve sans toucher à la signature, et le `async with` de `get_db`
    # refermera une session déjà fermée — l'opération est idempotente.
    #
    # La garde n'est pas de la prudence décorative : les tests de cette
    # route substituent `lambda: None`, parce que `_risk_positions` lit les
    # positions par un chemin qu'ils remplacent entièrement. Une route qui
    # planterait faute de session serait cassée par sa propre doublure.
    if db is not None:
        await db.close()
    try:
        series = await service.compute_eur_series(positions)
    except SourceUnavailableError as e:
        logger.warning("dca/projection : sources indisponibles (%s)", e.reason)
        raise HTTPException(503, "Sources de prix indisponibles")

    # D252 (F25) : le calcul est DÉTERMINISTE (mesuré), donc cachable sans
    # changer ce qui est servi. La clé est CONTENT-ADRESSÉE — l'empreinte des
    # rendements servis plus les trois paramètres saisis — donc une entrée ne
    # peut pas être périmée : elle correspond exactement à ses entrées.
    # `getattr` et non un accès direct : la doctrine de dégradation
    # gracieuse du dépôt veut qu'un service absent désactive la
    # fonctionnalité, jamais le boot ni la route. Et c'est le cas réel ici —
    # les tests de cette route montent une application sans cache.
    cache: Cache | None = getattr(request.app.state, "cache", None)
    cle = _dca_projection_cache_key(
        series, annual_rate_pct, monthly_contribution, months
    )
    projection = await cache.get(cle) if cache is not None else None
    if projection is None:
        try:
            projection = await asyncio.to_thread(
                dca_projection.project,
                series["returns"],
                annual_rate_pct,
                present_value=series["eur_market_value"],
                monthly_contribution=monthly_contribution,
                months=months,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if cache is not None:
            await cache.set(cle, projection, CACHE_TTL["dca_projection"])
    if series["reason"] is not None:
        # La garde du bloc euro est plus précise que « historique court ».
        projection["unavailable_reason"] = series["reason"]
    return {
        "as_of": series["as_of"],
        "account_currency": "EUR",
        "lines": series["lines"],
        "present_value_basis": "valeur du portefeuille en euros aux clôtures de as_of, celle des poids du bloc portfolio_eur",
        **projection,
    }


@router.get("/sizing")
async def get_sizing(
    request: Request,
    amount: float | None = Query(
        None, gt=0,
        description=(
            "montant envisagé, **en USD**. D269 : nom conservé pour ne casser aucun "
            "appelant, mais il ne porte PAS sa devise là où toutes les autres sommes "
            "des routes portefeuille le font (`amount_eur` de /dca, "
            "`break_even_amount_eur` de la fiche d'ordre). Préférer `amount_usd`, qui "
            "dit la même chose en le nommant."
        ),
    ),
    amount_usd: float | None = Query(
        None, gt=0,
        description=(
            "montant envisagé, **en USD** — le même paramètre qu'`amount`, nommé. La "
            "devise est bien USD et non EUR : le panier est valorisé aux `close_usd` "
            "de l'`as_of` du bloc risque, la même valorisation que les σ. Donner les "
            "deux avec des valeurs différentes sort en 422."
        ),
    ),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Taille selon la volatilité : poids cibles 1/σ, plafonds, montant plancher.

    **ARITHMÉTIQUE, jamais un conseil.** Aucun optimiseur moyenne-variance,
    aucune corrélation : le poids d'une ligne ne dépend que de SA volatilité et
    des plafonds de la cellule du lot (20 % par sous-jacent, 40 % par secteur).
    Décisions et mesures : `docs/phase0/taille-volatilite.md`.

    **Les σ viennent de `/portfolio/risk`**, par le même appel : aucun second
    calcul de volatilité n'existe ici. Ce sont les σ PROPRES à chaque ligne
    (`positions[].volatility_annualized_pct`), pas ceux des séances
    intersectées — la fenêtre commune est fixée par la ligne la plus courte (466
    séances contre 1 254), et un σ qui dépend des autres lignes déplacerait la
    cible de toutes dès qu'on en ajoute une. `sizing.sigma_source` le dit.

    **Les plafonds se lisent par SOUS-JACENT**, et le secteur aussi : mesuré,
    lus par ligne, une seule société atteint 32,68 % et un secteur 47,97 % sans
    que rien ne le signale.

    **Ce que la mesure a trouvé et que ce payload SERT** : sur le portefeuille
    réel, cinq sous-jacents et un plafond de 20 % font 100 %, donc les plafonds
    déterminent toute l'allocation et la ligne la plus volatile (72,55 %) est
    poussée de 10,28 % à son plafond. `binding`, `passes` et les totaux par
    secteur et par sous-jacent sont là pour que ça se voie, jamais corrigé.

    `amount_usd` (facultatif, `amount` conservé en alias) ajoute le panier en
    actions ENTIÈRES, **en USD** et
    aux clôtures de l'`as_of` du bloc risque — la même valorisation que les σ,
    jamais un mélange avec les prix de marché de `/summary`, dont l'écart est
    mesuré à 0,90 point. Il porte `min_amount`, le montant en dessous duquel la
    cible n'est pas exprimable — même rôle que `break_even_amount_eur` de la
    fiche d'ordre — et nomme les lignes à zéro action.
    """
    risk = await get_risk(request, db)
    positions = risk.get("positions") or []
    tickers = [p["ticker"] for p in positions]
    # D291 : cette lecture dépend des lignes que le risque renvoie, elle ne se
    # remonte pas. La connexion est reprise pour elle seule et rendue aussitôt.
    sectors = await load_sector_map(db, tickers)
    await release_session(db)
    sigma_pct = {
        p["ticker"]: (p.get("volatility_annualized_pct") or {}).get("native")
        for p in positions
    }
    underlying = {t: resolve_quote_ticker(t) for t in tickers}
    sizing = allocate(sigma_pct, sectors, underlying=underlying)

    # D269 : `amount_usd` est le nom juste, `amount` est gardé pour les appelants
    # existants. Deux valeurs DIFFÉRENTES sortent en 422 plutôt que d'en élire
    # une : un alias qui choisit en silence est pire que pas d'alias du tout.
    if (
        amount is not None
        and amount_usd is not None
        and amount != amount_usd
    ):
        raise HTTPException(
            status_code=422,
            detail=(
                f"amount = {amount:g} et amount_usd = {amount_usd:g} : deux valeurs "
                "différentes pour le même montant. Les deux sont en USD ; n'en "
                "donner qu'un seul."
            ),
        )
    montant = amount_usd if amount_usd is not None else amount

    basket = None
    if montant is not None:
        prices = {
            p["ticker"]: p.get("close_usd")
            for p in positions
            if isinstance(p.get("close_usd"), (int, float))
        }
        basket = whole_shares(sizing["weights"], prices, montant)
    return {
        "shape_version": SIZING_SHAPE_VERSION,
        "as_of": risk.get("as_of"),
        "base_currency": risk.get("base_currency"),
        "lines": len(positions),
        # L'axe par sous-jacent est servi parce qu'il PORTE les plafonds : deux
        # lignes du même titre en partagent un, et ça doit se voir.
        "lines_sharing_a_quote_ticker": risk.get("lines_sharing_a_quote_ticker"),
        "sigma_annualized_pct": {
            k: v for k, v in sigma_pct.items() if isinstance(v, (int, float))
        },
        "sectors": sectors,
        "sizing": sizing,
        "whole_shares": basket,
    }


@router.get("/stress/historical")
async def get_historical_stress(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Stress tests historiques 2008 / 2020 / 2022 sur l'exposition d'AUJOURD'HUI.

    **CE QUE CETTE ROUTE MESURE : une EXPOSITION HYPOTHÉTIQUE.** Elle applique
    les poids de la clôture `as_of` à des rendements de 2008, 2020 et 2022,
    c'est-à-dire à une histoire où ce portefeuille n'existait pas. Elle répond
    à « ce que l'exposition d'aujourd'hui aurait subi pendant CET épisode », et
    à rien d'autre. Contrefactuelle par construction, et le champ
    `measure.kind` le dit dans chaque réponse.

    **Ce n'est donc jamais un rendement réellement obtenu.** L'histoire réelle
    du portefeuille est mesurée ailleurs, par le `twr` de
    `/api/v1/portfolio/performance`. Deux mesures, deux questions, jamais
    réconciliées — même idiome que `/portfolio/risk` (clôture `as_of`) contre
    `/portfolio/summary` (prix de marché), chacun disant lequel il est.

    **La couverture est servie avec chaque épisode, en POIDS et en LIGNES**, et
    chaque ligne non couverte porte sa raison nommée
    (`no_price_history_before_<date>`). La profondeur d'historique est mesurée
    par ligne : 2008 ne couvre pas tout le portefeuille, et un impact qui ne le
    dirait pas serait faux. **Les poids ne sont jamais renormalisés à 100 % sur
    les lignes couvertes** — ils somment à `weight_covered`.

    **Deux grandeurs étiquetées par bloc de devise, jamais l'une sans
    l'autre** : `impact_pct` (sur le portefeuille entier, INCOMPLÈTE quand une
    ligne manque, sens de l'écart inconnu, et le payload le dit) et
    `impact_on_covered_part_pct` (sur la part couverte seulement). Deux blocs symétriques, `portfolio` en USD et
    `portfolio_eur` en devise de compte, convertis au fixing ECB sur les PRIX
    avant le rendement — jamais d'interpolation, une séance sans fixing sort en
    refus nommé.

    **Aucune date d'épisode n'est écrite en dur.** Seule la fenêtre calendaire
    de recherche est une constante ; le pic et le creux sont mesurés sur les
    clôtures quotidiennes de `^GSPC`, et le payload sert les dates mesurées, le
    nom de la série et le drawdown de référence.

    **Aucun verdict.** Un drawdown n'est ni bon ni mauvais, une dispersion
    entre lignes est une mesure et pas un jugement.

    **ÉPISODES MESURÉS, et le choix de la série ne les déplace pas.** Sur
    `^GSPC` : pic 2007-10-09 → creux 2009-03-09, drawdown de référence
    **−56,775 %** ; 2020-02-19 → 2020-03-23, **−33,925 %** ; 2022-01-03 →
    2022-10-12, **−25,425 %**. Rejouée sur `^SP500TR`, la dérivation rend les
    MÊMES six dates (3 sur 3) avec des drawdowns de −55,250 %, −33,790 % et
    −24,492 % : c'est l'amplitude qui change, pas la datation. Les rendements
    de ligne sont des rendements TOTAUX — l'écart au prix seul atteint
    9,46 points sur RIO en 2022. Mesures :
    `docs/phase0/portfolio-historical-stress.md`.

    **AUCUN CHIFFRE DE COUVERTURE N'EST ÉCRIT DANS CETTE DESCRIPTION**, et
    c'est délibéré : la couverture dépend de la COMPOSITION du portefeuille et
    change à chaque transaction. Elle est mesurée à chaque appel et vit dans le
    payload. Un pourcentage de couverture figé dans une description serait faux
    dès la transaction suivante, sans que personne ne le relise.

    404 `out_of_coverage` quand le portefeuille est vide : il n'y a aucune
    exposition à stresser. 503 quand la série de référence ou tous les
    historiques de prix manquent — sans référence, aucun épisode ne peut être
    daté, et une date écrite en dur serait un chiffre sans mesure.
    """
    service: PortfolioStressService = request.app.state.portfolio_stress

    result = await db.execute(select(Transaction).order_by(Transaction.date))
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    # D304, dernier point : mesuré au banc de D291 le 2027-01-01, 20 appels
    # réseau sur 20 partaient ici avec la connexion tenue (plan de splits, puis
    # historiques et fixing BCE du service). Seule lecture de la route.
    await release_session(db)
    # Même raison qu'au `/risk` : sans le plan de splits, `quantity` (base du
    # jour de l'ordre) multiplié par une clôture rétro-ajustée donne une valeur
    # de marché divisée par le ratio, donc des POIDS faux.
    positions = await load_positions(request.app.state.yfinance, transactions)

    try:
        return await service.compute(positions)
    except SourceUnavailableError as e:
        logger.warning("stress : sources indisponibles (%s)", e.reason)
        raise HTTPException(503, "Sources de prix indisponibles")


@router.get("/dividends/unrecorded")
async def get_unrecorded_dividends(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Dividendes sûrement versés et jamais saisis (lot 26-3).

    `docs/phase0/saisie-fraicheur.md` §1 et §4. Lit une source externe (montants
    par action), donc ici et pas dans `/health`. Lignes soldées comprises : un
    dividende détaché avant la vente reste dû. 200 toujours.
    """
    transactions, splits, plan, devises = await _dividend_inputs(request, db)
    return unrecorded_payments(
        transactions,
        plan,
        as_of=datetime.now(timezone.utc).date(),
        splits=splits,
        quote_currencies=devises,
    )


async def _dividend_inputs(
    request: Request, db: AsyncSession
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Tout le carnet, les splits, les détachements et les devises de COTATION.

    La quatrième est arrivée avec D273 : le brut dû vient d'un montant par
    action dans la devise de cotation, le reçu est saisi dans celle de l'ordre,
    et le rapport des deux n'a de sens que si elles coïncident. Chargée en
    PARALLÈLE des deux autres — sous le TTL `profile` de 7 jours, puisque la
    devise d'une cotation ne change pas d'une semaine à l'autre.
    """
    result = await db.execute(
        select(Transaction).order_by(Transaction.date, Transaction.id)
    )
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    tickers = [
        tx["ticker"]
        for tx in transactions
        if str(tx["transaction_type"]).upper() in SECURITY_TYPES
    ]
    yfinance = request.app.state.yfinance
    unread: set[str] = set()
    splits, plan, devises = await asyncio.gather(
        load_split_map(yfinance, tickers, unread),
        load_dividend_map(yfinance, tickers),
        load_quote_currencies(yfinance, tickers),
    )
    # Le brut dû est un montant par action à l'échelle d'aujourd'hui : sans le plan
    # de divisions, il est inconnu (D137).
    plan.update(dict.fromkeys(unread))
    return transactions, splits, plan, devises


@router.get("/tax-sheet")
async def get_tax_sheet(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Fiche fiscale du compte et échéancier 2778-DIV (lot 27-1).

    `docs/phase0/fiche-fiscale.md` §5. Des citations et des dates, aucun montant
    d'impôt. 200 toujours.
    """
    transactions, splits, plan, devises = await _dividend_inputs(request, db)
    return tax_sheet(
        transactions,
        plan,
        as_of=datetime.now(timezone.utc).date(),
        splits=splits,
        quote_currencies=devises,
    )


async def _adr_profile(fmp: Any, ticker: str) -> dict[str, Any] | None:
    """`{is_adr, country}` selon FMP, seule source qui dise « ADR ». `None` si muette."""
    symbol = resolve_quote_ticker(ticker)
    try:
        data = await fmp.get_profile(symbol)
    except (
        TickerNotFoundError,
        RateLimitError,
        SourceUnavailableError,
        DataIncompleteError,
    ) as e:
        logger.warning("dividendes par pays : profil %s indisponible (%s)", symbol, e)
        return None
    row = data[0] if isinstance(data, list) and data else {}
    is_adr = row.get("isAdr")
    return {
        "is_adr": is_adr if isinstance(is_adr, bool) else None,
        "country": row.get("country") or None,
    }


@router.get("/dividends/by-country")
async def get_dividends_by_country(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Dividendes reçus par pays d'origine, lignes 203 à 207 de la 2047 (lot 28-1).

    `docs/phase0/dividendes-pays.md` §5. Montants en euros au fixing BCE du jour
    d'encaissement, aucun impôt dû. 200 toujours.
    """
    result = await db.execute(
        select(Transaction).order_by(Transaction.date, Transaction.id)
    )
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    # D290 : la connexion est RENDUE ici. Mesuré en production : 0,09 s, mais A CHAUD seulement — son cout a froid n'est pas mesure.
    await release_session(db)
    paid = [
        t for t in transactions if str(t["transaction_type"]).upper() == "DIVIDEND"
    ]
    today = datetime.now(timezone.utc).date()

    adr: dict[str, dict[str, Any] | None] = {}
    sec_states: dict[str, str | None] = {}
    for ticker in sorted({t["ticker"] for t in paid if needs_profile(t.get("isin"))}):
        adr[ticker] = await _adr_profile(request.app.state.fmp, ticker)
        if adr[ticker] and adr[ticker]["is_adr"]:
            block, _reason = await sec_entity.read_sec_entity(
                resolve_quote_ticker(ticker), request.app.state.edgar
            )
            sec_states[ticker] = (block or {}).get("state_of_incorporation")

    fx: dict[str, dict[str, float] | None] = {}
    # La saisie n'accepte que EUR et USD : un seul cours à lire.
    if any(t["currency"] == "USD" for t in paid):
        days = [date.fromisoformat(t["date"][:10]) for t in paid]
        end = min(max(days), today)
        fx["USD"] = await request.app.state.ecb.get_eurusd_reference_rates(
            min(days) - timedelta(days=FX_LOOKBACK_DAYS),
            end,
            # Le fixing du jour paraît vers 16:00 CET : pas de cache de 24 h.
            ttl=3600 if end == today else None,
        )

    return dividends_by_country(
        transactions, adr=adr, sec_states=sec_states, fx=fx, as_of=today
    )


@router.get("/capital-gains")
async def get_capital_gains(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Plus-values par vente, lignes 512 à 524 du cadre 510 de la 2074 (lot 29-1).

    `docs/phase0/plus-values-2074.md` §5. Montants en euros au fixing BCE du jour
    de chaque opération, aucun impôt dû. 200 toujours.
    """
    result = await db.execute(
        select(Transaction).order_by(Transaction.date, Transaction.id)
    )
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    # D290 : la connexion est RENDUE ici. Mesuré en production : 0,08 s, mais A CHAUD seulement — son cout a froid n'est pas mesure.
    await release_session(db)
    orders = [
        t for t in transactions if str(t["transaction_type"]).upper() in ("BUY", "SELL")
    ]
    sold = {t.get("isin") for t in orders if str(t["transaction_type"]).upper() == "SELL"}
    # Seules les séries vendues demandent des splits et des cours de change.
    needed = [t for t in orders if t.get("isin") in sold]
    today = datetime.now(timezone.utc).date()

    failed: set[str] = set()
    splits = await load_split_map(
        request.app.state.yfinance, [t["ticker"] for t in needed], failed
    )
    fx: dict[str, dict[str, float] | None] = {}
    # La saisie n'accepte que EUR et USD : un seul cours à lire.
    days = [date.fromisoformat(t["date"][:10]) for t in needed if t["currency"] == "USD"]
    if days:
        end = min(max(days), today)
        fx["USD"] = await request.app.state.ecb.get_eurusd_reference_rates(
            min(days),
            end,
            ttl=3600 if end == today else None,
        )

    return capital_gains(
        transactions, fx=fx, splits=splits, as_of=today, split_failures=failed
    )


@router.get("/dividends/calendar")
async def get_dividends_calendar(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Calendrier des dividendes À VENIR, ligne par ligne du portefeuille.

    Décision : `docs/yahoo-calendar-dates.md`. Mesures :
    `docs/phase0/yahoo-calendar-dates.md`.

    **« À venir » EXIGE un filtre sur la date du jour, et c'est la mesure qui
    le dit** : deux tiers des `Ex-Dividend Date` servies par la source sont
    dans le PASSÉ — jusqu'à `1989-08-08` sur un titre mesuré — parce que le
    champ porte la dernière date connue et non la prochaine. Chaque ligne sort
    donc avec son `status` (`upcoming`/`past`) et un `days_until` signé, et
    `upcoming_count` ne compte que les lignes réellement à venir. La donnée est
    servie telle qu'elle est ; elle n'est jamais présentée comme une promesse.

    **La date de paiement est ABSENTE sur la majorité des titres** (13 sur 21
    mesurés) et reste alors `null`, avec son motif. Elle n'est **jamais
    dérivée** du détachement : les décalages réellement mesurés sur ce
    portefeuille vont de +5 jours (AIXA) à +41 jours (RIO), soit un facteur 8.

    **Lignes OUVERTES seulement** : un dividende à venir sur une ligne vendue
    ne sera pas touché. Deux lignes peuvent partager un `quote_symbol` (AIXA et
    AIXA.DE sont deux lignes du même émetteur) — elles sont servies toutes les
    deux, sous leur propre ticker, et la cotation partagée n'est interrogée
    **qu'une fois**.

    Ne dit RIEN des dividendes déjà touchés : ils se lisent dans
    `dividends_reconciliation` de `/summary`, qui part d'une autre source
    (`Ticker.dividends`, avec les montants) et répond à une autre question.

    **200 toujours**, y compris sur un portefeuille vide (`items: []`) et quand
    toutes les sources sont muettes : aucune ligne ne disparaît jamais du
    calendrier, parce qu'une ligne qu'on ne voit plus est indiscernable d'une
    ligne perdue. Pas de 404 sur portefeuille vide, contrairement à `/risk` :
    un portefeuille sans ligne a bien un calendrier, il est vide.
    """
    result = await db.execute(select(Transaction).order_by(Transaction.date))
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    # Pas de plan de splits : ce calendrier ne lit aucune quantité ni aucun
    # prix, seulement des dates. Aller les chercher coûterait un appel réseau
    # par ligne pour un champ que personne ne lit — la raison de
    # `/macro-context`, appliquée au même endroit.
    positions = compute_positions(transactions)["open_positions"]
    lines = [(p["ticker"], resolve_quote_ticker(p["ticker"])) for p in positions]

    today = datetime.now(timezone.utc).date()
    items = await dividend_calendar.load_calendar(
        request.app.state.yfinance, lines, today
    )
    return dividend_calendar.build_payload(list(items.values()), as_of=today)


async def _line_benchmark(yfinance: Any, ticker: str) -> dict[str, Any]:
    """L'indice d'une ligne, par la règle de `/ticker/{symbol}/risk-metrics`.

    Le champ `market` n'est demandé à Yahoo que pour une ligne absente de la
    liste manuelle. Illisible, il laisse la ligne sans indice.
    """
    quote = resolve_quote_ticker(ticker)
    chosen = select_benchmark(quote, None)
    if chosen["symbol"] is not None:
        return chosen
    try:
        info = await yfinance.get_info(quote)
    except Exception as e:  # noqa: BLE001
        logger.warning("macro-context : marché de %s illisible (%s)", quote, e)
        return chosen
    return select_benchmark(quote, (info or {}).get("market"))


@router.get("/macro-context")
async def macro_context(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Croise positions ouvertes × indices de référence × commodities corrélées.

    L'indice suit la règle de `risk-metrics` (liste manuelle de
    `app/config_portfolio.py`, puis marché du titre), et `index_selection` dit
    lequel a tranché ; sans règle, `index_ref` vaut null. Les matières
    premières restent la liste manuelle seule. Cache Redis 5 min.
    """
    cache = request.app.state.cache
    yfinance = request.app.state.yfinance

    # `v4` (D103) : une entrée v3 porterait encore une cotation datée du samedi.
    # `v5` (D112) : une entrée v4, une cotation du dimanche matin.
    # `v6` (D120) : une entrée v5, une variation à 0 % à tort le dimanche.
    # `v7` (D126) : une entrée v6, un indice à 0 % à tort à son ouverture.
    cache_key = Cache.build_key("portfolio", "macro_context", "v7")
    cached = await cache.get(cache_key)
    if cached is not None:
        return cached

    result = await db.execute(select(Transaction).order_by(Transaction.date))
    transactions = [tx.to_dict() for tx in result.scalars().all()]
    # D290 : la connexion est RENDUE ici. Mesuré en production : 24 s a froid, et la passerelle rend 502 avant la fin.
    await release_session(db)
    # Pas de plan de splits ici, et c'est delibere : `/macro-context` ne lit que
    # `ticker`, `company` et `currency` — aucune quantite, aucun prix. Aller
    # chercher les splits couterait un appel reseau par ligne pour un champ que
    # cette route n'ouvre jamais.
    computed = compute_positions(transactions)

    # Collecte des tickers à interroger pour parallélisation.
    unique_tickers: set[str] = set()
    mappings: list[tuple[dict, str | None, str | None, list[str]]] = []
    open_positions = computed["open_positions"]
    benchmarks = await asyncio.gather(
        *(_line_benchmark(yfinance, p["ticker"]) for p in open_positions)
    )
    for pos, benchmark in zip(open_positions, benchmarks):
        idx = benchmark["symbol"]
        coms = get_commodities_for_ticker(pos["ticker"])
        if idx:
            unique_tickers.add(idx)
        unique_tickers.update(coms)
        mappings.append((pos, idx, benchmark["selection"], coms))

    ordered = sorted(unique_tickers)
    quotes = await asyncio.gather(
        # D60 : la même lecture que la page Marchés, sinon les deux se contredisent.
        *(yfinance.get_yahoo_quote_enriched(t) for t in ordered),
        return_exceptions=True,
    )
    quote_map: dict[str, dict | None] = {}
    for ticker, q in zip(ordered, quotes):
        quote_map[ticker] = None if isinstance(q, Exception) else q

    def _summarize(symbol: str, name: str, quote: dict | None) -> dict | None:
        if not quote:
            return None
        return {
            "symbol": symbol,
            "name": name,
            "price": quote.get("price"),
            "price_date": quote.get("price_date"),
            "percent_change": quote.get("percent_change"),
            "change_unavailable_reason": quote.get("change_unavailable_reason"),
        }

    positions_with_index: list[dict[str, Any]] = []
    for pos, idx, selection, coms in mappings:
        index_ref = (
            _summarize(idx, index_display_name(idx), quote_map.get(idx))
            if idx
            else None
        )
        commodities: list[dict] = []
        for ct in coms:
            summary = _summarize(
                ct, commodity_display_name(ct), quote_map.get(ct)
            )
            if summary is not None:
                commodities.append(summary)
        positions_with_index.append(
            {
                "ticker": pos["ticker"],
                "company": pos.get("company"),
                "currency": pos.get("currency"),
                "index_ref": index_ref,
                "index_selection": selection,
                "commodities": commodities,
            }
        )

    payload = {"positions_with_index": positions_with_index}
    await cache.set(cache_key, payload, CACHE_TTL["markets"])
    return payload
