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

D229 : le `freeCashflow` de Yahoo est son « Levered Free Cash Flow » (libellé de
sa page Statistics), pas exploitation moins investissements : `KO` 4,3 Md$ pour
14,3. Il sort sous `leveredFreeCashflow`, et `freeCashflow` est la différence des
deux postes déposés à la SEC, sur la fenêtre prouvée de D228. Les états de Yahoo
n'y servent pas : ses investissements ajoutent licences et logiciels, 78 % de
concordance pour 95 exigés (`docs/phase0/flux-libre-douze-mois.md`).
"""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import UTC, date, datetime
from typing import Any

from app.exceptions import (
    EntityWithoutXBRLFactsError,
    OutOfCoverageError,
    TickerNotFoundError,
)
from app.routing import may_have_sec_cik
from app.services.ratio_currency import quote_unit
from app.services.relative_valuation import trailing_reason
from app.services.sec_entity import REASON_OUT_OF_COVERAGE, REASON_SOURCE_UNAVAILABLE
from app.services.xbrl_ttm import NOT_US_GAAP_USD

logger = logging.getLogger(__name__)

#: §5.2 — montants dans la devise des comptes sur les deux cotations des paires :
#: clé servie, clé de `.info`.
ACCOUNT_AMOUNTS: dict[str, str] = {
    "ebitda": "ebitda",
    "leveredFreeCashflow": "freeCashflow",
    "totalDebt": "totalDebt",
    "totalCash": "totalCash",
}

FREE_CASH_FLOW_BASIS = "sec_operating_cash_flow_minus_capex_ttm"
#: Lecture à froid mesurée : 0,3 à 0,8 s. Une SEC lente ne retient pas les ratios.
SEC_TIMEOUT_SECONDS = 8.0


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

    for k, source in ACCOUNT_AMOUNTS.items():
        if financial is None:
            out[k] = None
            withheld.append(k)
        else:
            out[k] = _number(info.get(source))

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


#: D274 — un capex négatif, donc un balisage de signe retourné à la source.
#: Le flux libre sort `null` avec cette raison plutôt qu'additionné.
CAPEX_SIGN_REVERSED = "capex_sign_reversed_at_source"


def trailing_free_cash_flow(
    trailing: dict[str, Any] | None, until: date
) -> dict[str, Any]:
    """Exploitation moins investissements sur douze mois PROUVÉS (`xbrl_ttm`), en USD.

    Même définition et même âge limite que le P/FCF de `/valuation-bands`. Un
    poste absent rend `null` et sa raison : sans investissements publiés, le flux
    d'exploitation seul n'est pas un flux libre.
    """
    reason = trailing_reason(trailing, until)
    cells = (trailing or {}).get("concepts") or {}
    operating, capex = (cells.get(n) or {} for n in ("operating_cash_flow", "capex"))
    reason = reason or operating.get("reason") or capex.get("reason")
    # D274 — UN CAPEX NÉGATIF EST UNE ANOMALIE DE SIGNE, PAS UN NET.
    #
    # Les quatre tags `us-gaap` et les deux `ifrs-full` de la chaîne `capex`
    # (`xbrl_facts.CONCEPTS`) sont tous des PAIEMENTS — `PaymentsToAcquire…`,
    # `PurchaseOf…` — que XBRL publie POSITIFS. Un négatif n'est donc pas un
    # solde de cessions, c'est un balisage retourné.
    #
    # Et il gonfle le flux au lieu de le réduire : `operating − capex` devient
    # une ADDITION, donc un flux libre trop haut et un P/FCF trop bas, deux
    # chiffres parfaitement plausibles. `abs()` les rendrait justes en SILENCE
    # — ce qui reviendrait à décider qu'on sait mieux que la source ce qu'elle
    # voulait dire. On REFUSE en nommant, comme partout ailleurs ici.
    #
    # Aucune occurrence n'a été TROUVÉE : le cas est latent, et il est gardé
    # parce qu'il est invisible, pas parce qu'il a été observé. Ne pas lire
    # cette garde comme la trace d'un émetteur fautif.
    if not reason and (capex.get("value") or 0) < 0:
        reason = CAPEX_SIGN_REVERSED
    value = None if reason else operating["value"] - capex["value"]
    return {
        "freeCashflow": value,
        "freeCashflow_window_end": (trailing or {}).get("end"),
        "freeCashflow_basis": FREE_CASH_FLOW_BASIS,
        "freeCashflow_unavailable_reason": reason,
    }


async def read_free_cash_flow(
    symbol: str, financial_currency: Any, edgar: Any
) -> dict[str, Any]:
    """Les quatre clés `freeCashflow*`. Ne lève jamais : les ratios restent servis."""
    until = datetime.now(UTC).date()

    def absent(reason: str) -> dict[str, Any]:
        return trailing_free_cash_flow({"reason": reason}, until)

    if financial_currency != "USD":
        return absent(NOT_US_GAAP_USD)
    if edgar is None or not may_have_sec_cik(symbol):
        return absent(REASON_OUT_OF_COVERAGE)
    try:
        async with asyncio.timeout(SEC_TIMEOUT_SECONDS):
            fundamentals = await edgar.get_fundamentals_long(symbol)
    except EntityWithoutXBRLFactsError:
        return absent("entity_without_xbrl_facts")
    except (OutOfCoverageError, TickerNotFoundError):
        return absent(REASON_OUT_OF_COVERAGE)
    except Exception as e:  # noqa: BLE001 — nommée dans le bloc, jamais muette
        logger.warning("flux libre %s : comptes SEC illisibles (%r)", symbol, e)
        return absent(REASON_SOURCE_UNAVAILABLE)
    return trailing_free_cash_flow(fundamentals.get("trailing_twelve_months"), until)
