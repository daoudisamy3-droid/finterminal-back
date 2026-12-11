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

1. **Le benchmark ne paie aucun frais.** Le portefeuille paie les siens, et la
   phrase servie les chiffre avec les totaux de `/summary`. Un DCA réel sur ETF
   paierait aussi les siens.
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

from app.services.portfolio_history import CALENDAR_RULE as HISTORY_CALENDAR_RULE
from app.services.portfolio_history import FX_RULE as HISTORY_FX_RULE
from app.services.xirr import HORIZON_WARNING_BELOW_DAYS as XIRR_HORIZON_WARNING_BELOW_DAYS
from app.services.xirr import build_payload as build_xirr_payload

logger = logging.getLogger(__name__)

# v3 : `points[]`, la SÉRIE et non plus ses seules bornes, plus la datation
# qui va avec (`fx_source`, `fx_rule`, `fx_max_staleness_days`,
# `carried_forward_points`, `calendar_rule`) — cf. §9 de
# `bloc_c_corrections.md`. Ajout PUR : aucun champ de v2 ne change de nom, de
# type ni de valeur, et le contrôle négatif du §9 le vérifie champ à champ.
#
# v2 : `window_days` renommé `xirr_window_days` (aux deux niveaux) et
# `amounts_reconstructed` retiré — cf. §8 de `bloc_c_corrections.md`. Bump
# DOCUMENTAIRE : cette version n'entre dans aucune clé de cache, le payload
# étant reconstruit à chaque appel. Elle existe pour que deux formes
# différentes ne portent pas le même numéro.
# v4 : `session_check` et la datation du dernier cours (`last_price_date`,
# `last_price_source`, `last_price_priced_at`) — D91. Ajout pur ; seul
# `last_price_native` peut changer de valeur, quand la cotation officielle
# clôt une séance que la série n'a pas encore écrite.
# v5 : une ligne OUVERTE non valorisée rend `portfolio.xirr` et l'écart `null`
# en `no_valuation` — D142. Aucun champ ne change de nom ; la valeur change
# seulement dans ce cas, où le taux des seuls flux était servi.
#
# v6 : `last_price_source` a une troisième valeur, `session_quote` — D150. En
# séance, l'indice est pris à sa cotation du jour au lieu de la veille.
BENCHMARK_SHAPE_VERSION = "v6"
PRICE_SERIES = "close_total_return"

# Même seuil que `xirr.HORIZON_WARNING_BELOW_DAYS`, IMPORTÉ et non recopié : un
# avertissement d'horizon qui se déclencherait à 365 jours d'un côté et à 180
# de l'autre ferait dire à deux payloads du même chantier deux choses
# différentes du même portefeuille.
HORIZON_WARNING_BELOW_DAYS = XIRR_HORIZON_WARNING_BELOW_DAYS

# IMPORTÉES de `portfolio_history`, jamais recopiées — même discipline que le
# seuil d'horizon juste au-dessus. Les deux courbes doivent se superposer : si
# l'une nommait « union » un calendrier que l'autre construit autrement, le
# payload cesserait de dire ce qu'il sert. Ici la règle n'est pas seulement la
# même, c'est le MÊME calendrier — l'appelant passe celui de `/history`.
CALENDAR_RULE = HISTORY_CALENDAR_RULE
FX_RULE = HISTORY_FX_RULE

REASON_NO_CASH_FLOW = "no_cash_flow"
REASON_NO_PRICE_SERIES = "no_price_series"
REASON_UNSUPPORTED_CURRENCY = "unsupported_currency"
REASON_MISSING_QUOTE = "missing_quote_on_cash_flow_date"
REASON_NO_FX = "no_fx_on_cash_flow_date"

CAVEATS: tuple[str, ...] = (
    "Les distributions du benchmark sont réinvesties BRUTES ; celles du "
    "portefeuille sont encaissées NETTES de retenue à la source.",
    "La simulation suppose que les mêmes montants auraient été versés aux mêmes "
    "dates sur un autre support. C'est une hypothèse, pas une mesure.",
    "Le taux est ANNUALISÉ : sur une fenêtre courte, l'annualisation amplifie "
    "des deux côtés. À lire avec `xirr_window_days`.",
)


def _fr(value: float) -> str:
    return f"{value:,.2f}".replace(",", " ").replace(".", ",")


def fee_caveat(
    fees_eur: float | None,
    gross_invested_eur: float | None,
    fees_pct_of_gross: float | None,
) -> str:
    """La réserve sur les frais, chiffrée par les totaux de `/summary`.

    Écrite en dur, elle annonçait encore 11,99 € sur 327,94 € (3,66 %) quand le
    compte était à 13,99 € sur 419,38 € (3,33 %), mesuré le 2026-11-27. Un total
    inconnu retire les chiffres, jamais la réserve.
    """
    paid = "le portefeuille, lui, paie les siens"
    if None not in (fees_eur, gross_invested_eur, fees_pct_of_gross):
        paid = (
            f"le portefeuille en a payé {_fr(fees_eur)} € sur "
            f"{_fr(gross_invested_eur)} € achetés bruts "
            f"({_fr(fees_pct_of_gross * 100)} %)"
        )
    return (
        f"Le benchmark ne paie AUCUN frais de courtage ; {paid}. Un DCA réel "
        "sur ETF paierait aussi les siens."
    )


def _close_at(
    series: Mapping[date, float], when: date, *, with_date: bool = False
) -> Any:
    """Clôture du jour, ou la dernière connue avant lui.

    Un flux peut tomber un jour où la place du benchmark est fermée — un ordre
    passé le 1er mai sur une ligne londonienne, par exemple. Prendre la dernière
    clôture connue est ce qu'un ordre réel aurait fait ; refuser le flux
    perdrait un versement.

    **Recherche vers l'ARRIÈRE uniquement**, jamais « le plus proche dans les
    deux sens » : c'est l'invariant de la PR #40, un point ne peut pas être
    converti ni valorisé par une donnée postérieure à lui.

    `with_date` rend `(valeur, date de la valeur)` au lieu de la valeur seule.
    C'est ce qui permet à `build_series` de DIRE qu'un point est reporté au lieu
    de le laisser deviner : sans la date retenue, une clôture reportée est
    indiscernable d'une clôture du jour.
    """
    found: date | None = None
    if when in series:
        found = when
    else:
        for day in series:
            if day < when and (found is None or day > found):
                found = day
    value = series[found] if found is not None else None
    return (value, found) if with_date else value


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


LAST_PRICE_FROM_SERIES = "daily_series"
LAST_PRICE_FROM_QUOTE = "official_quote"
LAST_PRICE_FROM_SESSION_QUOTE = "session_quote"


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
    calendar: Sequence[date] | None = None,
    fees_eur: float | None = None,
    gross_invested_eur: float | None = None,
    fees_pct_of_gross: float | None = None,
    day_quote: Mapping[str, Any] | None = None,
    exchange_had_session: bool | None = None,
    exchange_calendar: str | None = None,
    portfolio_unavailable_reason: str | None = None,
) -> dict[str, Any]:
    """Payload complet : portefeuille, benchmark, et l'écart entre les deux.

    **L'écart est servi en POINTS annualisés, jamais en pourcentage d'un
    pourcentage.** « 30 % de mieux » sur deux taux de 36,40 % et 47,70 % serait
    lisible de trois façons ; « +11,31 point » n'en a qu'une.

    `day_quote` (`date`, `price`, `priced_at`, `source`) : la cotation
    officielle du benchmark pour la séance de valorisation. Elle remplace le
    report quand la série ne l'a pas encore écrite, jamais une séance écrite ;
    `source` dit si elle clôt la séance ou si la séance court encore (D150).
    D91, mesuré le 2026-12-05
    (`docs/phase0/benchmark-seance.md`) : Yahoo servait la ligne du 04/12 sans
    clôture onze heures après la cloche, et le portefeuille, valorisé aux
    cotations du 04, était comparé à l'indice du 03 (écart 12,04 € au lieu de
    16,95 €). La cotation est la clôture que la série écrit ensuite : 4 titres
    sur 4 dont la ligne était arrêtée, écart 0.

    `exchange_had_session` : la place du benchmark a-t-elle coté le jour de
    valorisation, au calendrier publié (`None` : non jugé). C'est ce qui
    sépare un férié de Londres, report légitime, d'une clôture en retard.

    `portfolio_unavailable_reason` : la valeur finale est INCONNUE (une ligne
    ouverte non valorisée), pas absente. `portfolio_value_eur` vaut `None` dans
    les deux cas, et tout vendu le taux des seuls flux est le bon : seul
    l'appelant, qui voit les positions ouvertes, sait lequel des deux. D142,
    mesuré en F103 : −98,80 % et −111,40 points servis sur les seuls flux.
    """
    from_quote = (
        day_quote is not None
        and day_quote.get("date") == valuation_date
        and valuation_date not in closes
        and (day_quote.get("price") or 0) > 0
    )
    if from_quote:
        closes = {**closes, valuation_date: float(day_quote["price"])}
    simulated = simulate(
        flows,
        closes,
        fx_series,
        currency=currency,
        valuation_date=valuation_date,
    )

    # LA COURBE, sur le calendrier de `/portfolio/history` passé par l'appelant.
    # Il est BORNÉ à la date de valorisation et se termine dessus : les deux
    # taux ne sont comparables que datés du même jour (§8), et le dernier point
    # doit être `final_value_eur`, pas la valeur d'une séance postérieure.
    axis = [day for day in (calendar or []) if day <= valuation_date]
    if not axis or axis[-1] != valuation_date:
        axis.append(valuation_date)
    series = (
        build_series(flows, closes, fx_series, axis, currency=currency)
        if simulated["unavailable_reason"] is None
        else {"points": [], "carried_forward_points": 0, "fx_max_staleness_days": None}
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
    if portfolio_unavailable_reason is not None:
        # La fenêtre et le premier flux restent des faits ; seul le taux tombe.
        portfolio_block = {
            **portfolio_block,
            "xirr": None,
            "xirr_unavailable_reason": portfolio_unavailable_reason,
        }

    benchmark_block: dict[str, Any]
    if simulated["unavailable_reason"] is None:
        benchmark_block = build_xirr_payload(
            list(flows) + [(valuation_date, simulated["final_value_eur"])],
            valuation_date=valuation_date,
        )
    else:
        benchmark_block = {"xirr": None, "xirr_unavailable_reason": simulated["unavailable_reason"]}

    last_day: date | None = None
    if simulated["unavailable_reason"] is None:
        _, last_day = _close_at(closes, valuation_date, with_date=True)
    # `None` et non `False` quand la séance n'a pas été jugée : « pas de
    # retard » serait une affirmation que rien n'a vérifiée.
    close_behind = (
        None
        if exchange_had_session is None or last_day is None
        else bool(exchange_had_session and last_day < valuation_date)
    )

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
            "last_price_date": last_day.isoformat() if last_day else None,
            "last_price_source": (
                None
                if last_day is None
                else day_quote["source"] if from_quote else LAST_PRICE_FROM_SERIES
            ),
            "last_price_priced_at": (
                day_quote["priced_at"] if from_quote and last_day else None
            ),
        },
        # D91 : le cours terminal est-il celui de la séance de valorisation ?
        # `close_behind: true` = la place a coté ce jour-là et le cours servi
        # est plus ancien ; un férié de la place n'est pas un retard.
        "session_check": {
            "session": valuation_date.isoformat(),
            "exchange_calendar": exchange_calendar,
            "rule": "published_exchange_calendar",
            "exchange_had_session": exchange_had_session,
            "close_behind": close_behind,
        },
        # LA SÉRIE, et la datation qui la rend lisible. Les quatre champs de
        # datation sont TOUJOURS présents, y compris quand la courbe est vide —
        # un champ qui apparaît et disparaît force le consommateur à tester sa
        # présence avant sa valeur, et c'est là que naissent les `?? 0`.
        "calendar_rule": CALENDAR_RULE,
        "fx_rule": FX_RULE,
        "fx_max_staleness_days": series["fx_max_staleness_days"],
        "carried_forward_points": series["carried_forward_points"],
        "sessions": len(series["points"]),
        "points": series["points"],
        # En POINTS annualisés. Positif = le portefeuille devant.
        "delta_annualized_pt": delta * 100 if delta is not None else None,
        "delta_value_eur": (
            portfolio_value_eur - simulated["final_value_eur"]
            if portfolio_value_eur is not None
            and simulated["final_value_eur"] is not None
            else None
        ),
        "caveats": [
            fee_caveat(fees_eur, gross_invested_eur, fees_pct_of_gross),
            *CAVEATS,
        ],
    }


# --- v3 : la SÉRIE, et pas seulement ses bornes ------------------------------
#
# Jusqu'à v2 ce module ne servait que des scalaires terminaux — `units`,
# `final_value_eur`, `first_price_native`, `last_price_native`. La Phase 0 de la
# PR 19 front l'a constaté : superposer la courbe du benchmark à celle de
# `/portfolio/history` demandait alors de REJOUER les 21 flux côté écran, de
# racheter des parts à chaque date et de convertir jour par jour. C'est un
# calcul financier dans un front qui n'a pas le droit d'en faire un, et surtout
# c'est une deuxième implémentation de la même règle : le jour où l'une des
# deux traiterait un cas de plus, les deux courbes divergeraient sans que rien
# ne le signale.
#
# La série est donc servie ici, par le module qui décide déjà des unités.


def units_timeline(
    flows: Sequence[tuple[date, float]],
    closes: Mapping[date, float],
    fx_series: Mapping[date, float],
    *,
    currency: str,
) -> list[tuple[date, float]] | None:
    """Paliers `[(date de flux, unités cumulées après ce flux), ...]`.

    Même arithmétique que `simulate`, et c'est voulu : un flux négatif achète
    des parts au cours de sa date, un flux positif en vend. La fonction rend
    `None` dès qu'un flux n'est pas jouable, exactement là où `simulate` rend
    une raison — les deux refusent ensemble ou acceptent ensemble.
    """
    units = 0.0
    steps: list[tuple[date, float]] = []
    for when, amount in sorted(flows, key=lambda item: item[0]):
        price = _close_at(closes, when)
        if price is None or price <= 0:
            return None
        rate = 1.0
        if currency != "EUR":
            found = _close_at(fx_series, when)
            if not found:
                return None
            rate = found
        units += (-amount) / (price / rate)
        if steps and steps[-1][0] == when:
            steps[-1] = (when, units)
        else:
            steps.append((when, units))
    return steps


def _units_on(steps: Sequence[tuple[date, float]], when: date) -> float:
    """Unités détenues à la clôture de `when`, flux du jour INCLUS.

    Un flux passé le jour J achète ses parts à la clôture de J : à cette
    clôture, elles sont détenues. C'est ce qui fait sauter la courbe le jour
    d'un versement — le même saut que porte `/portfolio/history`, pour la même
    raison, et c'est pourquoi `units` est servi par point : sans lui, un bond
    de 36 € le 2026-08-05 se lirait comme un mouvement de marché.
    """
    held = 0.0
    for effective, units in steps:
        if effective > when:
            break
        held = units
    return held


def build_series(
    flows: Sequence[tuple[date, float]],
    closes: Mapping[date, float],
    fx_series: Mapping[date, float],
    calendar: Sequence[date],
    *,
    currency: str,
) -> dict[str, Any]:
    """Valeur du portefeuille benchmark, un point par séance de `calendar`.

    `calendar` est celui de `/portfolio/history`, passé par l'appelant et non
    reconstruit : deux courbes qui doivent se superposer ne peuvent pas dériver
    chacune son axe. Une date de plus d'un côté, et le lecteur compare deux
    abscisses différentes sans le voir.

    ## Le report N'EST PAS borné ici, à l'inverse de `/portfolio/history`

    Là-bas, `MAX_CARRY_FORWARD_DAYS` existe parce qu'une LIGNE peut être
    suspendue des semaines pendant que le reste du portefeuille cote : reporter
    sa dernière clôture produirait une courbe lisse et fausse sur une
    composante, invisible dans la somme. Ici il n'y a qu'une ligne, et c'est le
    même `_close_at` qui décide déjà de `last_price_native` et de
    `final_value_eur`. Borner la courbe en laissant sa valeur terminale non
    bornée créerait deux règles dans un module qui n'en a qu'une, et ferait
    diverger le dernier point du chiffre servi juste à côté.

    L'invariant tient donc **par construction** : le point daté de la date de
    valorisation vaut `final_value_eur`, sans recollement ni cas particulier.

    Le report reste SIGNALÉ point par point (`carried_forward`) et son ampleur
    est lisible — mesuré sur la fenêtre réelle : 3 séances sur 123, au plus 4
    jours de report, tous des jours fériés du LSE où XETRA ou le NYSE cotaient
    encore (2026-04-06, 2026-05-04, 2026-05-25).
    """
    currency = (currency or "EUR").upper()
    empty: dict[str, Any] = {
        "points": [],
        "carried_forward_points": 0,
        "fx_max_staleness_days": None,
    }
    steps = units_timeline(flows, closes, fx_series, currency=currency)
    if steps is None or not closes or not calendar:
        return empty

    points: list[dict[str, Any]] = []
    carried = 0
    # Même définition qu'au §5.3 de `bloc_c_corrections.md` : le plus grand
    # écart, en jours CALENDAIRES, entre un point et le taux qui l'a converti.
    # Compté SEULEMENT là où un taux a servi — `null` sur un benchmark libellé
    # en euros, jamais `0`, qui affirmerait « le change était frais » sur des
    # points où il n'y a jamais eu de change.
    fx_max_staleness: int | None = None
    for day in calendar:
        price, price_day = _close_at(closes, day, with_date=True)
        rate, rate_day = (1.0, None)
        if currency != "EUR":
            rate, rate_day = _close_at(fx_series, day, with_date=True)
        if price is None or price <= 0 or not rate:
            # `null` et non `0` : un jour sans cours exploitable ne vaut pas
            # zéro, on ignore ce qu'il vaut. Un `0` ferait plonger la courbe.
            points.append({"date": day.isoformat(), "value_eur": None})
            continue
        units = _units_on(steps, day)
        stale = price_day != day
        if stale:
            carried += 1
        if rate_day is not None:
            staleness = (day - rate_day).days
            if fx_max_staleness is None or staleness > fx_max_staleness:
                fx_max_staleness = staleness
        points.append(
            {
                "date": day.isoformat(),
                "value_eur": units * price / rate,
                "units": units,
                # Une seule ligne, donc un BOOLÉEN — là où `/portfolio/history`
                # sert `stale_lines`, une liste, parce qu'il en suit sept.
                "carried_forward": stale,
            }
        )

    return {
        "points": points,
        "carried_forward_points": carried,
        "fx_max_staleness_days": fx_max_staleness,
    }
