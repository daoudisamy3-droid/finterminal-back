"""Capture quotidienne des multiples de valorisation et de la volatilité implicite.

P26, priorité 1 de l'entrepôt d'analyse (R132) : « capturer ce qui se perd ».
Les ratios du jour (`/ticker/{s}/ratios`, voie yfinance) et la volatilité
implicite (`/ticker/{s}/implied-volatility`) sont LUS à la demande et jamais
gardés. Aucune source gratuite ne revend ce passé : un jour sans capture est un
jour perdu.

Ce module est PUR : aucun réseau, aucune base. Il transforme ce que les
services EXISTANTS rendent déjà — `YFinanceService.get_quote_snapshot` (la
lecture de `/ratios`) et `RiskService.compute_implied_volatility` (la lecture
de `/implied-volatility`) — en lignes « une valeur par ligne ». Le fetch et
l'écriture vivent dans `scripts/refresh_capture_multiples.py`.

Quatre règles, toutes héritées des routes, aucune réinventée :

1. **Les mêmes clés et les mêmes unités que `/ratios`** : `UNITES_YFINANCE`
   (D264), mesurées. Rien n'est converti ; l'unité est NOMMÉE sur la ligne.
2. **Les ratios à deux devises sortent à `null`** avec la raison de
   `withhold_mixed_currency_ratios` (D13), exactement comme la route.
3. **Une valeur absente est une ligne à `null` avec sa raison**, jamais un 0 et
   jamais une ligne manquante : « on a regardé et il n'y avait rien » se
   distingue ainsi de « on n'a pas regardé ».
4. **La volatilité implicite reste une FRACTION** (0,2345), unité de la source,
   comme `implied_volatility` dans le payload de la route — pas le pourcentage
   du bloc `comparison`. L'unité est écrite sur chaque ligne.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any

from app.services.option_chain import CLASS_NO_LISTED, NO_LISTED_REASON
from app.services.ratio_currency import withhold_mixed_currency_ratios
from app.services.ratio_units import UNITES_YFINANCE

#: Les deux familles de la table, nommées comme les routes qu'elles figent.
SOURCE_QUOTE = "yfinance quote (/ticker/{symbol}/ratios)"
SOURCE_OPTIONS = "yfinance option_chain (/ticker/{symbol}/implied-volatility)"

FREQUENCY = "daily"

#: Le cours du même `.info` : sans lui, un P/E capturé ne se recoupe pas.
PRICE_FIELD = "regularMarketPrice"

#: Champs de la famille cotation, dans l'ordre de la route `/ratios`, puis le
#: cours. La liste vient de la table d'unités MESURÉE, pas d'une recopie.
QUOTE_FIELDS: tuple[str, ...] = (*UNITES_YFINANCE.keys(), PRICE_FIELD)

IV_CALL_FIELD = "iv_atm_call"
IV_PUT_FIELD = "iv_atm_put"
IV_FIELDS: tuple[str, ...] = (IV_CALL_FIELD, IV_PUT_FIELD)

#: Unité de la volatilité implicite telle que la source la sert.
UNIT_IV = "fraction_annualized"

#: Une ligne sans échéance (tout sauf la volatilité implicite) porte cette
#: valeur, et pas `NULL` : une colonne NULL dans une clé primaire composite ne
#: déclenche jamais le conflit de l'upsert sous Postgres, donc un second passage
#: le même jour doublerait les lignes au lieu de les remplacer.
NO_EXPIRATION = ""

# Raisons d'absence propres à la capture. Les autres viennent des services.
REASON_ABSENT = "absent_from_source"
REASON_NOT_A_NUMBER = "not_a_number_in_source"
REASON_UNKNOWN_SYMBOL = "symbol_unknown_to_source"
REASON_NO_ATM = "no_at_the_money_contract_with_iv"


def _number(value: Any) -> float | None:
    """Un nombre exploitable, ou `None`. `bool` et NaN refusés."""
    if value is None or isinstance(value, bool):
        return None
    if not isinstance(value, (int, float)):
        return None
    value = float(value)
    return None if math.isnan(value) else value


def _epoch_to_utc(value: Any) -> datetime | None:
    number = _number(value)
    if number is None:
        return None
    return datetime.fromtimestamp(number, tz=UTC)


def _iso_to_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _row(
    *,
    symbol: str,
    quote_symbol: str,
    field: str,
    expiration: str,
    value: float | None,
    unit: str | None,
    value_as_of: datetime | None,
    reason: str | None,
    source: str,
    capture_date: date,
    fetched_at: datetime,
) -> dict[str, Any]:
    return {
        "capture_date": capture_date,
        "symbol": symbol,
        "field": field,
        "expiration": expiration,
        "quote_symbol": quote_symbol,
        "value": value,
        # L'unité est servie même quand la valeur manque : elle dit ce que la
        # case AURAIT porté, et le jour où elle se remplit rien ne change.
        "unit": unit,
        "value_as_of": value_as_of,
        "unavailable_reason": None if value is not None else reason,
        "frequency": FREQUENCY,
        "source": source,
        "fetched_at": fetched_at,
    }


def rows_from_quote(
    symbol: str,
    quote_symbol: str,
    info: Mapping[str, Any],
    *,
    capture_date: date,
    fetched_at: datetime,
) -> list[dict[str, Any]]:
    """`.info` (lecture de `/ratios`) → une ligne par champ de `QUOTE_FIELDS`.

    Toujours `len(QUOTE_FIELDS)` lignes : un champ que la source omet sort à
    `null` avec `absent_from_source`, un champ retiré pour devises mêlées sort à
    `null` avec la raison de D13.
    """
    if not info:
        return failure_rows(
            symbol, quote_symbol, REASON_UNKNOWN_SYMBOL,
            capture_date=capture_date, fetched_at=fetched_at, family="quote",
        )
    ratio_keys = tuple(UNITES_YFINANCE)
    served = {k: info.get(k) for k in ratio_keys if k in info}
    checked = withhold_mixed_currency_ratios(dict(info), served)
    withheld = set(checked["currency_check"]["withheld"])
    withheld_reason = checked["currency_check"]["reason"]
    as_of = _epoch_to_utc(info.get("regularMarketTime"))

    rows: list[dict[str, Any]] = []
    for field in QUOTE_FIELDS:
        if field == PRICE_FIELD:
            raw, unit = info.get(PRICE_FIELD), info.get("currency")
        else:
            raw, unit = checked.get(field), UNITES_YFINANCE[field]
        value = _number(raw)
        if field in withheld:
            reason = withheld_reason
        elif field not in info:
            reason = REASON_ABSENT
        elif value is None:
            reason = REASON_NOT_A_NUMBER
        else:
            reason = None
        rows.append(
            _row(
                symbol=symbol, quote_symbol=quote_symbol, field=field,
                expiration=NO_EXPIRATION, value=value, unit=unit,
                value_as_of=as_of, reason=reason, source=SOURCE_QUOTE,
                capture_date=capture_date, fetched_at=fetched_at,
            )
        )
    return rows


def rows_from_implied_volatility(
    symbol: str,
    payload: Mapping[str, Any],
    *,
    capture_date: date,
    fetched_at: datetime,
) -> list[dict[str, Any]]:
    """Payload de `compute_implied_volatility` → l'IV à la monnaie, call et put,
    de CHAQUE échéance mesurée de la structure par terme.

    Call et put restent deux lignes, jamais moyennées (règle de la route). Une
    cotation sans options listées écrit UNE ligne par champ, sans échéance, à
    `null` avec `no_listed_options_on_this_quotation`.
    """
    quote_symbol = str(payload.get("resolved_symbol") or symbol)
    points = ((payload.get("term_structure") or {}).get("points")) or []
    if payload.get("classification") == CLASS_NO_LISTED or not points:
        reason = payload.get("unavailable_reason") or NO_LISTED_REASON
        return [
            _row(
                symbol=symbol, quote_symbol=quote_symbol, field=field,
                expiration=NO_EXPIRATION, value=None, unit=UNIT_IV,
                value_as_of=None, reason=reason, source=SOURCE_OPTIONS,
                capture_date=capture_date, fetched_at=fetched_at,
            )
            for field in IV_FIELDS
        ]

    rows: list[dict[str, Any]] = []
    for point in points:
        expiration = str(point.get("expiration") or NO_EXPIRATION)
        for field, key in ((IV_CALL_FIELD, "call_at_the_money"), (IV_PUT_FIELD, "put_at_the_money")):
            leg = point.get(key) or {}
            value = _number(leg.get("implied_volatility"))
            reason = leg.get("implied_volatility_unavailable_reason") or REASON_NO_ATM
            rows.append(
                _row(
                    symbol=symbol, quote_symbol=quote_symbol, field=field,
                    expiration=expiration, value=value, unit=UNIT_IV,
                    # La date du DERNIER ÉCHANGE du contrat, pas de la lecture :
                    # 43,73 % des contrats mesurés n'avaient pas traité depuis
                    # plus de 7 jours. L'âge se relit contre `fetched_at`.
                    value_as_of=_iso_to_utc(leg.get("as_of")),
                    reason=reason, source=SOURCE_OPTIONS,
                    capture_date=capture_date, fetched_at=fetched_at,
                )
            )
    return rows


def failure_rows(
    symbol: str,
    quote_symbol: str,
    reason: str,
    *,
    capture_date: date,
    fetched_at: datetime,
    family: str,
) -> list[dict[str, Any]]:
    """Une lecture en échec écrit ses champs à `null` avec la cause.

    Sans ces lignes, un jour de panne serait indiscernable d'un jour non
    planifié : la série porterait un trou muet.
    """
    if family == "quote":
        fields = [(f, UNITES_YFINANCE.get(f)) for f in QUOTE_FIELDS]
        source = SOURCE_QUOTE
    else:
        fields = [(f, UNIT_IV) for f in IV_FIELDS]
        source = SOURCE_OPTIONS
    return [
        _row(
            symbol=symbol, quote_symbol=quote_symbol, field=field,
            expiration=NO_EXPIRATION, value=None, unit=unit, value_as_of=None,
            reason=reason[:200], source=source, capture_date=capture_date,
            fetched_at=fetched_at,
        )
        for field, unit in fields
    ]
