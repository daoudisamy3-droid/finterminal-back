"""Dette D13 — retirer de `/ratios` les clés qui mêlent deux devises.

Yahoo calcule certains ratios d'une cotation en mêlant sa devise de COTATION et
la devise des COMPTES : `NVO` (USD, comptes en DKK) sert `enterpriseToEbitda`
1,496 quand `NOVO-B.CO`, mêmes comptes, sert 7,248. Mesuré le 2026-11-16 sur
six sociétés à deux cotations (`docs/phase0/ratios-devises.md`) :

- **touchées** (écart > 10 % sur au moins une cotation) : `priceToBook`
  (ASML ×56), `priceToSalesTrailing12Months` et les deux ratios d'EV (SONY
  −99 %, la capitalisation en USD divisée par un chiffre d'affaires en JPY),
  `dividendYield` (SONY −26 %), `payoutRatio` (SONY −60 %) ;
- **indéterminées** (3 à 10 %) : `trailingPE` (NVO −6,5 %) et `forwardPE` —
  un ratio qu'on ne sait pas juste n'est pas servi ;
- **saines** (≤ 3 % sur les sept cotations) : marges, ROA, ROE, dette sur
  fonds propres, liquidité, PEG et bêta — elles restent servies.

On ne convertit jamais (arbitrage `#266`) : la clé sort à `null`, et
`currency_check` dit lesquelles et pourquoi.
"""

from __future__ import annotations

from typing import Any

#: Phase 0 §6 — touchées puis indéterminées, dans l'ordre de la route.
MIXED_CURRENCY_RATIOS: tuple[str, ...] = (
    "trailingPE",
    "forwardPE",
    "priceToBook",
    "priceToSalesTrailing12Months",
    "enterpriseToRevenue",
    "enterpriseToEbitda",
    "dividendYield",
    "payoutRatio",
)

#: Sous-unités de cotation ramenées à leur devise (RIO.L cote en pence).
_SUBUNITS = {"GBp": "GBP", "GBX": "GBP", "ZAc": "ZAR", "ILA": "ILS"}


def quote_unit(currency: str | None) -> str | None:
    return _SUBUNITS.get(currency, currency) if currency is not None else None


def withhold_mixed_currency_ratios(info: dict[str, Any], ratios: dict[str, Any]) -> dict[str, Any]:
    """Les ratios de la route, avec les clés à deux devises mises à `null`.

    Une devise absente des deux côtés ne se devine pas : les clés sont
    retirées avec `currency_unknown`, comme sur une cotation à deux devises.
    """
    quote, financial = info.get("currency"), info.get("financialCurrency")
    unit = quote_unit(quote)
    if unit is None or financial is None:
        reason: str | None = "currency_unknown"
    elif unit != financial:
        reason = "quote_and_financial_currency_differ"
    else:
        reason = None

    out = dict(ratios)
    withheld: list[str] = []
    if reason is not None:
        for k in MIXED_CURRENCY_RATIOS:
            out[k] = None
            withheld.append(k)
    out["currency_check"] = {
        "quote_currency": quote,
        "quote_unit": unit,
        "financial_currency": financial,
        "withheld": withheld,
        "reason": reason,
        "measured_in": "docs/phase0/ratios-devises.md",
    }
    return out
