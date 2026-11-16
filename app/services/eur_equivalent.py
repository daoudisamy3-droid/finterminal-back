"""R8-1 — l'équivalent en euro au cours du jour, servi À CÔTÉ d'un montant publié.

Arbitrage `#266`, tranché par Daoudi le 2026-11-16 : un montant reste dans la
devise où la société le publie, et l'écran ajoute l'équivalent en euro au cours
actuel, indicatif, avec son taux, sa source et son heure. Ce module ne remplace
donc **aucun** montant : il rend un taux daté, et c'est l'appelant qui le pose
à côté du payload.

Les règles viennent de la Phase 0 (`docs/phase0/equivalent-euro.md` §4 et §6.4,
lue le 2026-11-16 sur 14 devises) :

- **spot Yahoo `EUR<C>=X`, inversé** — servi à 5 ou 6 chiffres significatifs,
  à 0,76 % au pire du fixing BCE ; `<C>EUR=X` n'est **jamais** lu (quatre
  chiffres, 0,16 % d'arrondi sur l'AUD, faux de 1 % sur le SAR) ;
- **repli sur le fixing BCE** quand le spot manque ou a plus de 4 jours, et
  seulement s'il a lui-même moins de 5 jours ; la BCE ne publie ni SAR ni TWD
  (série arrêtée le 30/10/2020) ;
- sinon `null` et `fx_unavailable` — **jamais** un taux croisé par le dollar,
  jamais un taux d'une autre date ;
- la devise est celle **du montant**, les sous-unités ramenées (pence, cents
  sud-africains, agorot : facteur 100, pas un change).

Un seul taux suffit à tout un payload de comptes : `/fundamentals/long` ne sert
qu'une devise et écarte les faits dans une autre (`coverage.currency_mismatched`).
L'équivalent d'un montant est donc `valeur × rate`, sur les unités que nomme
`applies_to_units` — jamais sur un nombre d'actions.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.services.total_return import MINOR_UNIT_FACTOR, MINOR_UNIT_PARENT

logger = logging.getLogger(__name__)

SOURCE_SPOT = "yahoo_spot"
SOURCE_ECB = "ecb_reference_rate"

# T1 de la Phase 0 : au-delà, un taux n'est plus « du jour ». Le spot de
# lundi matin datait de moins de quatre minutes sur les 14 devises ; le fixing
# du vendredi avait trois jours, d'où 5 jours pour couvrir un week-end prolongé.
SPOT_MAX_AGE = timedelta(days=4)
ECB_MAX_AGE_DAYS = 5

# Fenêtre demandée à la BCE : plus large que l'âge admis, pour trouver le
# dernier fixing quand des jours fériés TARGET précèdent la lecture.
ECB_LOOKBACK_DAYS = 10

ECB_SERIES = "EXR.D.{currency}.EUR.SP00.A"

REASON_IN_EUR = "amount_in_eur"
REASON_CURRENCY_UNKNOWN = "amount_currency_unknown"
REASON_FX_UNAVAILABLE = "fx_unavailable"
SPOT_UNAVAILABLE = "spot_unavailable"
SPOT_STALE = "spot_stale"


def spot_pair(currency: str) -> str:
    """La paire Yahoo lue pour une devise : toujours `EUR<C>=X`."""
    return f"EUR{currency}=X"


def major_unit(currency: str) -> tuple[str, int | None]:
    """Devise principale et facteur de sous-unité (`GBp` → `GBP`, 100)."""
    parent = MINOR_UNIT_PARENT.get(currency)
    if parent:
        return parent, MINOR_UNIT_FACTOR
    return currency, None


def _positive(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number <= 0:
        return None
    return number


def _spot_time(epoch: Any) -> datetime | None:
    if epoch is None or isinstance(epoch, bool):
        return None
    try:
        seconds = int(epoch)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


def _usable_spot(spot: dict[str, Any] | None, now: datetime) -> tuple[float, datetime] | str:
    """`(cotation, instant)` si le spot est servi et du jour, sinon sa raison."""
    if not isinstance(spot, dict):
        return SPOT_UNAVAILABLE
    quoted = _positive(spot.get("price"))
    when = _spot_time(spot.get("time"))
    # Sans heure, pas d'équivalent « au cours du jour » (T1).
    if quoted is None or when is None:
        return SPOT_UNAVAILABLE
    if now - when > SPOT_MAX_AGE:
        return SPOT_STALE
    return quoted, when


def _usable_ecb(ecb: dict[str, Any] | None, now: datetime) -> tuple[float, date] | None:
    if not isinstance(ecb, dict):
        return None
    quoted = _positive(ecb.get("value"))
    try:
        day = date.fromisoformat(str(ecb.get("date")))
    except (TypeError, ValueError):
        return None
    if quoted is None or (now.date() - day).days > ECB_MAX_AGE_DAYS:
        return None
    return quoted, day


def latest_reference_rate(rates: dict[str, float] | None) -> dict[str, Any] | None:
    """Le dernier fixing d'un `{date ISO: taux}` rendu par `EcbClient`."""
    if not rates:
        return None
    day = max(rates)
    return {"value": rates[day], "date": day}


def build_eur_equivalent(
    amount_currency: str | None,
    spot: dict[str, Any] | None,
    ecb: dict[str, Any] | None,
    now: datetime,
) -> tuple[dict[str, Any] | None, str | None]:
    """Le bloc `eur_equivalent` et sa raison d'absence. Pur.

    `spot` : `{price, time}` de `EUR<C>=X` (`regularMarketPrice`,
    `regularMarketTime`). `ecb` : `{value, date}`, dernier fixing BCE de la
    devise principale. Les deux cotent la devise **pour 1 EUR** ; le taux servi
    est l'inverse, en euro pour UNE unité du montant.
    """
    if not amount_currency:
        return None, REASON_CURRENCY_UNKNOWN
    currency, factor = major_unit(amount_currency)
    if currency == "EUR":
        return None, REASON_IN_EUR

    divisor = factor or 1
    spot_checked = _usable_spot(spot, now)
    if isinstance(spot_checked, tuple):
        quoted, when = spot_checked
        source, quoted_on, as_of, spot_reason = (
            SOURCE_SPOT, spot_pair(currency), when.isoformat(), None,
        )
    else:
        ecb_checked = _usable_ecb(ecb, now)
        if ecb_checked is None:
            return None, REASON_FX_UNAVAILABLE
        quoted, day = ecb_checked
        source, quoted_on, as_of, spot_reason = (
            SOURCE_ECB, ECB_SERIES.format(currency=currency), day.isoformat(),
            spot_checked,
        )

    return {
        "amount_currency": amount_currency,
        "rate_currency": currency,
        "minor_unit_factor": factor,
        # Euro pour UNE unité du montant : équivalent = valeur × rate.
        "rate": 1.0 / quoted / divisor,
        "quoted": quoted,
        "quoted_as": f"{currency} pour 1 EUR",
        "source": source,
        "quoted_on": quoted_on,
        "as_of": as_of,
        "spot_unavailable_reason": spot_reason,
        "applies_to_units": [amount_currency, f"{amount_currency}/shares"],
        "indicative": True,
    }, None


async def read_eur_equivalent(
    amount_currency: str | None,
    fx: Any,
    ecb: Any,
    now: datetime | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Lit le spot, puis la BCE seulement si le spot ne sert pas.

    Aucun appel pour un montant en euro ou de devise inconnue. Un service
    absent ou en panne vaut une source muette — la raison servie le dit, et le
    payload de comptes reste servi.
    """
    now = now or datetime.now(timezone.utc)
    if not amount_currency:
        return None, REASON_CURRENCY_UNKNOWN
    currency, _ = major_unit(amount_currency)
    if currency == "EUR":
        return None, REASON_IN_EUR

    spot = None
    if fx is not None:
        spot = await fx.get_eur_cross_quote(currency)
    ecb_latest = None
    if not isinstance(_usable_spot(spot, now), tuple) and ecb is not None:
        today = now.date()
        rates = await ecb.get_reference_rates(
            currency, today - timedelta(days=ECB_LOOKBACK_DAYS), today
        )
        ecb_latest = latest_reference_rate(rates)
    return build_eur_equivalent(amount_currency, spot, ecb_latest, now)
