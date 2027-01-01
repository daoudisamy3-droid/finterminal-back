"""Le report d'une clôture : la dernière connue à une date, écrite UNE fois.

D253, lot 5. Le même report était écrit trois fois dans le dépôt — relevé au
lot 3 (`docs/d253-balayages-quadratiques.md`) :

| appelant | module | borne de report |
|---|---|---|
| `_carry` | `portfolio_history` | `MAX_CARRY_FORWARD_DAYS`, en dur |
| `close_on_or_before` | `risk_metrics` | `max_days`, en paramètre |
| `close_on_or_before` | `portfolio_stress` | aucune |

La doctrine du dépôt interdit deux implémentations d'un même ajustement : elles
divergent sur le cas limite sans qu'aucun test ne casse. Le correctif D253 de
la dichotomie avait dû être écrit trois fois, c'est le coût mesuré.

**Les trois contrats de borne ne sont PAS tranchés ici, ils sont conservés** :
chaque appelant garde son nom, sa borne et la forme de son retour, et passe sa
borne en paramètre. Unifier l'ÉCRITURE ne change aucune valeur servie ; unifier
les BORNES en changerait, et c'est une autre question (`stress` sert une
clôture que les deux autres taisent au-delà de dix jours, et le dit par
`sessions_aligned`).

Module pur, sans dépendance du dépôt : `risk_metrics` importe
`portfolio_history`, donc l'écriture commune ne pouvait vivre dans aucun des
deux sans import circulaire.
"""

from __future__ import annotations

from bisect import bisect_right
from datetime import date
from typing import Mapping, Sequence


def dates_triees(series: Mapping[date, float]) -> list[date]:
    """Les dates d'une série, triées une fois pour toutes.

    D253 : à préparer PAR SÉRIE et non par jour. C'est le prix d'entrée de la
    dichotomie de `derniere_cloture`, et il se paie une fois.
    """
    return sorted(series)


def derniere_cloture(
    series: Mapping[date, float],
    when: date,
    *,
    max_days: int | None = None,
    keys: Sequence[date] | None = None,
) -> tuple[float | None, date | None]:
    """Clôture du jour, ou la dernière connue AVANT (jamais après).

    `max_days` borne le report en jours calendaires ; au-delà, `(None, None)`.
    `None` : aucune borne. Même invariant que la PR #40 : une valeur n'est
    jamais datée après sa propre date de référence.

    `keys` sont les dates DÉJÀ TRIÉES de `series`. Sans elles, la fonction
    retombe sur un tri à l'appel — même réponse, mais le coût revient. Le
    paramètre reste optionnel pour ne casser aucun appelant, jamais pour qu'il
    s'en dispense.

    La dichotomie rend exactement le jour du balayage linéaire d'avant D253 :
    les dates sont distinctes (ce sont les clés d'un dict), donc le
    prédécesseur au sens large est unique et ne dépend d'aucun ordre.
    """
    if when in series:
        return series[when], when
    jours = keys if keys is not None else sorted(series)
    index = bisect_right(jours, when)
    if index == 0:
        return None, None
    best = jours[index - 1]
    if max_days is not None and (when - best).days > max_days:
        return None, None
    return series[best], best
