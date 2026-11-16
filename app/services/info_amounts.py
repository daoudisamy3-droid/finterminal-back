"""R9-1 — EV, EBITDA, flux libre, dette, trésorerie et flottant de `.info`.

Mesuré le 2026-11-16 (`docs/phase0/info-normalisees.md`, 10 titres et deux
sociétés à deux cotations) :

- `ebitda`, `freeCashflow`, `totalDebt`, `totalCash` sont dans la devise des
  COMPTES (`financialCurrency`) : écart 0 entre `RIO` et `RIO.L`, entre `NVO`
  et `NOVO-B.CO` ;
- `enterpriseValue` n'est dans AUCUNE devise quand la cotation diffère des
  comptes : capitalisation en devise de cotation plus dette moins trésorerie
  en devise des comptes, sans conversion (NVO : 183,5 G USD + 134,5 G DKK
  − 46,4 G DKK). Servi seulement quand les deux devises coïncident, tel que
  Yahoo le sert — jamais recalculé (6525.T reste à 10,3 % de ses
  composantes, un titre sur dix) ;
- `floatShares` dépasse le nombre d'actions de RIO (1 432 M pour 1 255 M,
  plc seule contre groupe) : le nombre brut seul, aucune part flottante.

Aucune conversion (arbitrage `#266`).
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from app.services.ratio_currency import quote_unit

#: §5.2 — montants dans la devise des comptes sur les deux cotations des paires.
ACCOUNT_AMOUNTS: tuple[str, ...] = ("ebitda", "freeCashflow", "totalDebt", "totalCash")


def _number(value: Any) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return value if math.isfinite(value) else None


def _date(value: Any) -> str | None:
    """Les deux dates de `.info` sont des instants Unix à minuit UTC."""
    seconds = _number(value)
    if seconds is None:
        return None
    return datetime.fromtimestamp(seconds, tz=UTC).date().isoformat()


def info_amounts(info: dict[str, Any]) -> dict[str, Any]:
    """Le bloc `amounts` de `/ratios`, lu dans le `.info` qui sert les ratios.

    Une devise des comptes absente ne se devine pas : les cinq montants
    sortent `null` avec `currency_unknown`, le flottant (des actions) reste.
    """
    financial = info.get("financialCurrency")
    unit = quote_unit(info.get("currency"))

    withheld: list[str] = []
    reason: str | None = None
    out: dict[str, Any] = {"currency": financial}

    if financial is None or unit is None:
        reason = "currency_unknown"
    elif unit != financial:
        reason = "quote_and_financial_currency_differ"

    if reason is None:
        out["enterpriseValue"] = _number(info.get("enterpriseValue"))
    else:
        out["enterpriseValue"] = None
        withheld.append("enterpriseValue")

    for k in ACCOUNT_AMOUNTS:
        if financial is None:
            out[k] = None
            withheld.append(k)
        else:
            out[k] = _number(info.get(k))

    floating = _number(info.get("floatShares"))
    shares = _number(info.get("sharesOutstanding"))
    out["floatShares"] = floating
    out["float_exceeds_shares_outstanding"] = (
        floating > shares if floating is not None and shares is not None else None
    )
    out["mostRecentQuarter"] = _date(info.get("mostRecentQuarter"))
    out["lastFiscalYearEnd"] = _date(info.get("lastFiscalYearEnd"))
    out["withheld"] = withheld
    out["reason"] = reason
    out["basis"] = "as_served_by_yahoo"
    out["measured_in"] = "docs/phase0/info-normalisees.md"
    return out
