"""Benchmark DCA : les MÊMES flux, aux MÊMES dates, placés dans un ETF.

Module stdlib pur. Il prend les flux du portefeuille, une série de cours du
benchmark et une série de change, et répond à une seule question : **qu'aurait
donné cet argent, versé aux mêmes dates, dans l'indice ?**

## « Flux pour flux », et pas « indice base 100 »

Les deux lectures d'un benchmark n'ont pas le même sens. Une courbe d'indice
ramenée à 100 mesure l'indice ; elle ne dit rien d'un DCA, où l'essentiel du
résultat vient de QUAND l'argent est entré. Seule la simulation flux pour flux
répond — c'est la précision que la Phase 0 §13.8 réclamait, et c'est ce que
fait ce module.

Chaque flux du portefeuille achète (ou vend) des parts du benchmark à la
clôture de sa date, converties en EUR au change du même jour. Les parts
s'accumulent ; la valeur finale est `parts × cours final ÷ change final`. Le
XIRR se calcule alors sur les **mêmes flux** avec cette valeur terminale, ce
qui rend les deux taux directement comparables : ils ne diffèrent que par le
support.

## Le cours utilisé est le RENDEMENT TOTAL, et c'est une décision

**Commentaire croisé — lire avec le bloc jumeau de `portfolio_history.py`.**
Les deux modules demandent des séries de prix OPPOSÉES au même fournisseur, et
ce n'est pas une incohérence à « harmoniser » : c'est deux questions.

| module | `auto_adjust` | série | question |
|---|---|---|---|
| `portfolio_history` | **`False`** | `close_split_adjusted_only` | ce que la ligne **VALAIT** ce jour-là |
| `portfolio_benchmark` (ici) | `True` (défaut) | `close_total_return` | ce que l'argent a **RAPPORTÉ** |

Ici, le rendement total est imposé par la SYMÉTRIE : le XIRR du portefeuille
compte ses dividendes comme des entrées de flux, donc c'est déjà un rendement
total. Comparer à un benchmark dont on ignorerait les distributions le
désavantagerait mécaniquement. Mesuré sur ISDW.L, qui a distribué une fois sur
la fenêtre :

```
série brute (distributions ignorées)      XIRR 34,90 %
série rendement total (réinvesties)       XIRR 36,40 %
```

**1,50 point** d'écart, entièrement artificiel.

Là-bas, la série brute est imposée par le FAIT : une courbe de valeur bâtie sur
la série ajustée passe sous les prix réellement payés — RIO cotait 93,37 le
2026-03-05, la série ajustée dit 88,88, et le prix saisi ce jour-là vaut 93,44.

Un test verrouille que les deux constantes `PRICE_SERIES` diffèrent : les
égaliser « pour la cohérence » casserait l'un des deux, et le payload cesserait
de dire lequel il sert.

## Trois asymétries, toutes en faveur du benchmark, toutes dites

1. **Le benchmark ne paie aucun frais.** Le portefeuille en a payé 11,99 € sur
   327,94 € achetés bruts (3,66 %). Un DCA réel sur ETF paierait les siens.
2. **Ses distributions sont réinvesties BRUTES**, quand celles du portefeuille
   sont encaissées NETTES de retenue à la source (AIXA à 73,2 % du brut).
3. **La simulation suppose que les flux auraient été identiques.** C'est une
   hypothèse, pas une mesure : personne ne sait si les mêmes montants auraient
   été versés aux mêmes dates sur un autre support.

Les trois vont dans le même sens. Un portefeuille qui bat ce benchmark le bat
donc *malgré* elles ; un portefeuille qui le perd de peu ne le perd peut-être
pas. Le payload porte ces trois phrases — un lecteur de l'API n'a pas à ouvrir
le dépôt pour l'apprendre.

## Ce que le module REFUSE

- Un benchmark dont la devise n'est ni EUR ni USD : le seul taux câblé est
  EUR/USD, et `ISWD.L` — le même fonds coté en PENCE — introduirait un facteur
  ~100 et un change GBP en silence.
- Une date de flux sans cours ni change exploitable : la simulation est
  refusée entière plutôt que d'ignorer un versement. Ignorer un flux d'achat
  ferait accumuler moins de parts, donc sous-estimer le benchmark, et rien ne
  le signalerait.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any, Mapping, Sequence

from app.services.xirr import HORIZON_WARNING_BELOW_DAYS as XIRR_HORIZON_WARNING_BELOW_DAYS
from app.services.xirr import build_payload as build_xirr_payload

logger = logging.getLogger(__name__)

# v2 : `window_days` renommé `xirr_window_days` (aux deux niveaux) et
# `amounts_reconstructed` retiré — cf. §8 de `bloc_c_corrections.md`. Bump
# DOCUMENTAIRE : cette version n'entre dans aucune clé de cache, le payload
# étant reconstruit à chaque appel. Elle existe pour que deux formes
# différentes ne portent pas le même numéro.
BENCHMARK_SHAPE_VERSION = "v2"
PRICE_SERIES = "close_total_return"

# Même seuil que `xirr.HORIZON_WARNING_BELOW_DAYS`, IMPORTÉ et non recopié : un
# avertissement d'horizon qui se déclencherait à 365 jours d'un côté et à 180
# de l'autre ferait dire à deux payloads du même chantier deux choses
# différentes du même portefeuille.
HORIZON_WARNING_BELOW_DAYS = XIRR_HORIZON_WARNING_BELOW_DAYS

REASON_NO_CASH_FLOW = "no_cash_flow"
REASON_NO_PRICE_SERIES = "no_price_series"
REASON_UNSUPPORTED_CURRENCY = "unsupported_currency"
REASON_MISSING_QUOTE = "missing_quote_on_cash_flow_date"
REASON_NO_FX = "no_fx_on_cash_flow_date"

CAVEATS: tuple[str, ...] = (
    "Le benchmark ne paie AUCUN frais de courtage ; le portefeuille en a payé "
    "11,99 € sur 327,94 € achetés bruts (3,66 %). Un DCA réel sur ETF paierait "
    "les siens.",
    "Les distributions du benchmark sont réinvesties BRUTES ; celles du "
    "portefeuille sont encaissées NETTES de retenue à la source.",
    "La simulation suppose que les mêmes montants auraient été versés aux mêmes "
    "dates sur un autre support. C'est une hypothèse, pas une mesure.",
    "Le taux est ANNUALISÉ : sur une fenêtre courte, l'annualisation amplifie "
    "des deux côtés. À lire avec `xirr_window_days`.",
)


def _close_at(series: Mapping[date, float], when: date) -> float | None:
    """Clôture du jour, ou la dernière connue avant lui.

    Un flux peut tomber un jour où la place du benchmark est fermée — un ordre
    passé le 1er mai sur une ligne londonienne, par exemple. Prendre la dernière
    clôture connue est ce qu'un ordre réel aurait fait ; refuser le flux
    perdrait un versement.
    """
    if when in series:
        return series[when]
    best: date | None = None
    for day in series:
        if day < when and (best is None or day > best):
            best = day
    return series[best] if best is not None else None


def simulate(
    flows: Sequence[tuple[date, float]],
    closes: Mapping[date, float],
    fx_series: Mapping[date, float],
    *,
    currency: str,
    valuation_date: date,
) -> dict[str, Any]:
    """Rejoue `flows` dans le benchmark. `(payload)` avec `unavailable_reason`.

    `flows` porte les montants EUR du point de vue de l'investisseur : négatif
    = sortie de poche. Un flux négatif ACHÈTE des parts, un flux positif en
    VEND — un dividende encaissé sur le portefeuille correspond donc à une
    vente de parts du benchmark, ce qui est bien la simulation symétrique.
    """
    currency = (currency or "EUR").upper()
    empty: dict[str, Any] = {
        "units": None,
        "final_value_eur": None,
        "first_price_native": None,
        "last_price_native": None,
    }
    if not flows:
        return {**empty, "unavailable_reason": REASON_NO_CASH_FLOW}
    if currency not in ("EUR", "USD"):
        # Refus explicite plutôt qu'une conversion au taux du dollar. C'est le
        # piège `ISWD.L` : le même fonds en pence, donc un facteur ~100.
        return {**empty, "unavailable_reason": REASON_UNSUPPORTED_CURRENCY}
    if not closes:
        return {**empty, "unavailable_reason": REASON_NO_PRICE_SERIES}

    ordered = sorted(flows, key=lambda item: item[0])
    units = 0.0
    first_price: float | None = None
    for when, amount in ordered:
        price = _close_at(closes, when)
        if price is None or price <= 0:
            # REFUS ENTIER, jamais un flux ignoré. Sauter un achat ferait
            # accumuler moins de parts, donc sous-estimer le benchmark, et rien
            # ne le signalerait dans le résultat.
            return {**empty, "unavailable_reason": REASON_MISSING_QUOTE}
        rate = 1.0
        if currency != "EUR":
            found = _close_at(fx_series, when)
            if not found:
                return {**empty, "unavailable_reason": REASON_NO_FX}
            rate = found
        price_eur = price / rate
        if first_price is None:
            first_price = price
        units += (-amount) / price_eur

    last_price = _close_at(closes, valuation_date)
    if last_price is None or last_price <= 0:
        return {**empty, "unavailable_reason": REASON_MISSING_QUOTE}
    last_rate = 1.0
    if currency != "EUR":
        found = _close_at(fx_series, valuation_date)
        if not found:
            return {**empty, "unavailable_reason": REASON_NO_FX}
        last_rate = found

    final_value = units * last_price / last_rate
    return {
        "units": units,
        "final_value_eur": final_value,
        "first_price_native": first_price,
        "last_price_native": last_price,
        "unavailable_reason": None,
    }


def compare(
    flows: Sequence[tuple[date, float]],
    closes: Mapping[date, float],
    fx_series: Mapping[date, float],
    *,
    portfolio_value_eur: float | None,
    symbol: str,
    currency: str,
    name: str,
    valuation_date: date,
    amounts_without_net_cash_flow: int | None = None,
) -> dict[str, Any]:
    """Payload complet : portefeuille, benchmark, et l'écart entre les deux.

    **L'écart est servi en POINTS annualisés, jamais en pourcentage d'un
    pourcentage.** « 30 % de mieux » sur deux taux de 36,40 % et 47,70 % serait
    lisible de trois façons ; « +11,31 point » n'en a qu'une.
    """
    simulated = simulate(
        flows,
        closes,
        fx_series,
        currency=currency,
        valuation_date=valuation_date,
    )

    terminal = (
        [(valuation_date, portfolio_value_eur)]
        if flows and portfolio_value_eur is not None
        else []
    )
    portfolio_block = build_xirr_payload(
        list(flows) + terminal,
        valuation_date=valuation_date,
        amounts_without_net_cash_flow=amounts_without_net_cash_flow,
    )

    benchmark_block: dict[str, Any]
    if simulated["unavailable_reason"] is None:
        benchmark_block = build_xirr_payload(
            list(flows) + [(valuation_date, simulated["final_value_eur"])],
            valuation_date=valuation_date,
        )
    else:
        benchmark_block = {"xirr": None, "xirr_unavailable_reason": simulated["unavailable_reason"]}

    portfolio_rate = portfolio_block.get("xirr")
    benchmark_rate = benchmark_block.get("xirr")
    delta = (
        portfolio_rate - benchmark_rate
        if portfolio_rate is not None and benchmark_rate is not None
        else None
    )

    return {
        "shape_version": BENCHMARK_SHAPE_VERSION,
        "base_currency": "EUR",
        "method": "same_cash_flows_same_dates",
        "price_series": PRICE_SERIES,
        "benchmark_symbol": symbol,
        "benchmark_currency": currency.upper(),
        "benchmark_name": name,
        "valuation_date": valuation_date.isoformat(),
        "cash_flows": len(flows),
        # Les DEUX taux sont annualisés, donc l'avertissement porte sur
        # l'ÉCART autant que sur chacun : sur une fenêtre courte,
        # l'annualisation amplifie des deux côtés, et un delta de +11,31 pt
        # peut valoir quelques points de moins une fois l'exercice complet.
        # Même seuil et même sémantique que `/summary`, par import.
        "annualized": True,
        # `xirr_window_days` et PAS `window_days` : c'est le nom que porte le
        # champ dans `/summary`, où le préfixe distingue le bloc XIRR du reste
        # d'un `totals` plat (`fees_eur`, `dividends_eur`, `payment_window_days`
        # y cohabitent). Le préfixe y est donc porteur et ne peut pas tomber ;
        # harmoniser signifie l'adopter ICI, pas l'inverse. Le 4e caveat le
        # cite — il était faux dans ce payload, il est vrai depuis le §8.
        "xirr_window_days": portfolio_block.get("xirr_window_days"),
        "horizon_warning": bool(portfolio_block.get("xirr_horizon_warning")),
        "horizon_warning_below_days": HORIZON_WARNING_BELOW_DAYS,
        "amounts_without_net_cash_flow": amounts_without_net_cash_flow,
        "portfolio": {
            "xirr": portfolio_rate,
            "xirr_unavailable_reason": portfolio_block.get("xirr_unavailable_reason"),
            "final_value_eur": portfolio_value_eur,
            "xirr_window_days": portfolio_block.get("xirr_window_days"),
            "first_cash_flow": portfolio_block.get("xirr_first_cash_flow"),
        },
        "benchmark": {
            "xirr": benchmark_rate,
            "xirr_unavailable_reason": benchmark_block.get("xirr_unavailable_reason"),
            "final_value_eur": simulated["final_value_eur"],
            "units": simulated["units"],
            "first_price_native": simulated["first_price_native"],
            "last_price_native": simulated["last_price_native"],
        },
        # En POINTS annualisés. Positif = le portefeuille devant.
        "delta_annualized_pt": delta * 100 if delta is not None else None,
        "delta_value_eur": (
            portfolio_value_eur - simulated["final_value_eur"]
            if portfolio_value_eur is not None
            and simulated["final_value_eur"] is not None
            else None
        ),
        "caveats": list(CAVEATS),
    }
