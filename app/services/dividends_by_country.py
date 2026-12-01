"""Les dividendes reçus, par pays d'origine, pour la 2047 (lot 28-1).

Module stdlib pur, sans réseau. Décision et sources :
`docs/phase0/dividendes-pays.md` ; documents cités dans `docs/sources/`.

La fiche reproduit les lignes 203 à 207 du formulaire, sans choisir à la place
du déclarant et **sans calculer d'impôt dû**. La retenue étrangère n'est lue que
SAISIE : brut − net porte aussi des frais de dépositaire et des centimes
tronqués, et en ferait un crédit fabriqué (§4).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.services.portfolio_engine import _as_date

NOTICE = "impots-notice-2047-2026.md"
NOTICE_REVENUE_YEAR = 2025
# Taux « div. » sur le NET, transcrits ligne à ligne. Seuls les pays des titres
# du compte : un autre pays sort sans taux, jamais avec celui d'un voisin.
NET_RATES: dict[str, dict[str, Any]] = {
    "DE": {"net_rate": 0.176, "source": f"{NOTICE} page 5, ALLEMAGNE"},
    "CA": {"net_rate": 0.176, "source": f"{NOTICE} page 5, CANADA (QUÉBEC COMPRIS)"},
    "DK": {"net_rate": 0.176, "source": f"{NOTICE} page 5, DANEMARK"},
    "US": {"net_rate": 0.176, "source": f"{NOTICE} page 5, ÉTATS-UNIS"},
    "GB": {"net_rate": 0.176, "source": f"{NOTICE} page 6, ROYAUME-UNI"},
}
# Codes d'État EDGAR servant de témoin au pays d'un ADR. Seul `X0` a été mesuré
# sur un ADR du compte (RIO) : un autre code ne confirme rien.
SEC_WITNESS = {"X0": "GB"}

FX_SET = "ecb_reference"
# La plus longue fermeture TARGET compte quatre jours.
FX_LOOKBACK_DAYS = 10

TO_VERIFY: tuple[dict[str, str], ...] = (
    {
        "item": "received_outside_france",
        "source": "impots-brochure-ir-2026-etranger.md page 4, folio 368",
        "note": "des titres étrangers encaissés en France vont directement sur la "
        "2042, sans 2047 ; l'établissement du courtier n'est pas établi",
    },
    {
        "item": "gross_basis_vs_form_net_basis",
        "source": f"{NOTICE} page 1, NOTA ; impots-formulaire-2047-2026.md",
        "note": "le formulaire plafonne sur le net, les conventions s'expriment sur "
        "le brut ; les deux ne coïncident que pour une retenue de 15 %",
    },
)


def needs_profile(isin: str | None) -> bool:
    """Un ADR porte un ISIN américain : seuls ceux-là demandent un profil."""
    return bool(isin) and isin.startswith("US")


def _country(
    isin: str | None, profile: dict[str, Any] | None
) -> tuple[str | None, str | None, str | None]:
    """`(pays, base, raison)` : l'ISIN, sauf ADR → pays du profil (§2)."""
    if not isin:
        return None, None, "no_isin"
    if not needs_profile(isin):
        return isin[:2], "isin", None
    is_adr = (profile or {}).get("is_adr")
    if is_adr is None:
        return None, None, "adr_status_unknown"
    if not is_adr:
        return "US", "isin", None
    country = profile.get("country")
    if not country:
        return None, None, "adr_country_unknown"
    return country, "adr_profile", None


def _fixing(
    currency: Any, paid_on: date, fx: dict[str, dict[str, float] | None], as_of: date
) -> tuple[float | None, str | None, str | None]:
    """`(devise pour 1 EUR, jour du fixing, raison)` au jour d'encaissement."""
    if currency == "EUR":
        return 1.0, paid_on.isoformat(), None
    rates = fx.get(currency) or {}
    day = paid_on.isoformat()
    # Aujourd'hui avant la publication : la veille ne serait pas le cours du jour.
    if paid_on >= as_of and day not in rates:
        return None, None, "fixing_not_published_yet"
    floor = (paid_on - timedelta(days=FX_LOOKBACK_DAYS)).isoformat()
    days = [d for d in rates if floor <= d <= day]
    if not days:
        return None, None, "no_ecb_fixing"
    return rates[max(days)], max(days), None


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def dividends_by_country(
    txs: list[dict[str, Any]],
    *,
    adr: dict[str, dict[str, Any] | None],
    sec_states: dict[str, str | None],
    fx: dict[str, dict[str, float] | None],
    as_of: date,
) -> dict[str, Any]:
    """Une ligne par dividende saisi. `adr`, `sec_states` : par ticker."""
    lines: list[dict[str, Any]] = []
    for tx in txs:
        if str(tx.get("transaction_type", "")).upper() != "DIVIDEND":
            continue
        ticker, isin = tx["ticker"], tx.get("isin")
        paid_on = _as_date(tx["date"])
        net = tx.get("dividend_amount")
        if net is None:
            net = tx.get("net_cash_flow")
        country, basis, country_reason = _country(isin, adr.get(ticker))
        rate = NET_RATES.get(country or "")
        fx_per_eur, fx_date, fx_reason = _fixing(tx.get("currency"), paid_on, fx, as_of)

        def in_eur(amount: Any) -> float | None:
            return None if amount is None or not fx_per_eur else amount / fx_per_eur

        net_eur = in_eur(net)
        line_205 = None if net_eur is None or rate is None else net_eur * rate["net_rate"]
        withholding = tx.get("dividend_withholding_tax")
        line_206 = in_eur(withholding)
        credit = (
            None if line_205 is None or line_206 is None else min(line_205, line_206)
        )

        to_verify: list[str] = []
        sec_state = sec_states.get(ticker) if basis == "adr_profile" else None
        if basis == "adr_profile" and SEC_WITNESS.get(sec_state or "") != country:
            to_verify.append("adr_country_without_sec_witness")
        gross = tx.get("dividend_gross_amount")
        if withholding is not None and gross and round(withholding / gross, 4) > 0.15:
            to_verify.append("withholding_above_15pct_of_gross")
        if rate is not None and paid_on.year != NOTICE_REVENUE_YEAR:
            to_verify.append(f"rate_from_{NOTICE_REVENUE_YEAR}_notice")

        lines.append(
            {
                "ticker": ticker,
                "isin": isin,
                "paid_on": paid_on.isoformat(),
                "revenue_year": paid_on.year,
                "currency": tx.get("currency"),
                "net_native": net,
                "country": country,
                "country_basis": basis,
                "country_unavailable_reason": country_reason,
                "sec_state_of_incorporation": sec_state,
                "fx_per_eur": fx_per_eur,
                "fx_date": fx_date,
                "fx_unavailable_reason": fx_reason,
                "line_203_net_eur": _round(net_eur),
                "line_204_net_rate": None if rate is None else rate["net_rate"],
                "rate_source": None if rate is None else rate["source"],
                "rate_unavailable_reason": (
                    None
                    if rate is not None
                    else "country_unknown" if country is None else "rate_not_deposited"
                ),
                "line_205_eur": _round(line_205),
                "line_206_withholding_eur": _round(line_206),
                "line_207_credit_eur": _round(credit),
                "excess_eur": _round(None if credit is None else line_206 - credit),
                "withholding_unavailable_reason": (
                    "withholding_not_entered" if withholding is None else None
                ),
                "to_verify": to_verify,
            }
        )
    lines.sort(key=lambda r: (r["paid_on"], r["ticker"]))

    return {
        "as_of": as_of.isoformat(),
        "form": "2047",
        "notice_revenue_year": NOTICE_REVENUE_YEAR,
        "sources_dir": "docs/sources",
        "fx_set": FX_SET,
        "to_verify": [dict(item) for item in TO_VERIFY],
        "lines": lines,
    }
