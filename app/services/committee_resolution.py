"""Comité noté — la règle qui tranche une affirmation de rendement total.

Logique pure : ce module n'ouvre aucune base et n'émet aucun appel réseau. Il
reçoit une affirmation inscrite (`committee_claim`) et la série de clôtures
QUOTIDIENNES ajustées que sert `ticker_ohlcv` `1day`, et rend un verdict — ou
l'attente, nommée. Le job, la table des verdicts et la notation par agent
viennent après (lots 11c-2 et 11c-3) : ils appelleront cette fonction, ils ne
la récriront pas.

## Pourquoi « à la demande » suffit pour `total_return`

Mesuré en Phase 0 (`docs/phase0/comite-note.md` §1) : chaque détachement
multiplie TOUTES les clôtures antérieures par le même facteur, qui se simplifie
dans le rapport de deux clôtures. Le verdict calculé demain sur la série servie
demain est donc le même qu'aujourd'hui. C'est la seule famille ouverte au
catalogue, et c'est pour ça qu'elle n'attend aucun job.

## Les trois dates, reprises du lot 1 et non réinventées

1. **La séance de base** est `fund_journal.entry_session` : la première séance
   dont la CLÔTURE suit l'inscription. Jamais la dernière séance connue : une
   affirmation écrite à 15 h sur la base de la clôture du soir connaîtrait le
   futur, exactement ce que le lot 1 interdit au prix d'entrée.
2. **L'échéance** est la base plus `horizon_days` jours calendaires — même
   arithmétique que `fund_scorecard.horizon_return`.
3. **La séance de fin** est la PREMIÈRE séance servie à l'échéance ou après,
   comme `horizon_return` : jamais la dernière séance avant l'échéance, qui
   jugerait une promesse à six mois sur une séance de moins.

## Ce qui est tranché, et ce qui ne l'est pas

Le rendement **à la séance de fin**, pas le chemin. « La ligne a touché
−15 % » au fil de l'horizon est une autre affirmation (un minimum glissant),
que le registre ne sait pas encore porter : aucun champ ne dit « au moins une
fois ». La forme servie le dit (`evaluated_at: "maturity_session"`) pour qu'on
ne la lise pas autrement.

Le seuil se compare au rendement ARRONDI à six décimales de point de
pourcentage, comparateurs inclusifs : un `>=` et un `>` ne se distinguent pas
sur une série servie à six décimales (`committee_claims.COMPARATORS`).

Le verdict est celui de l'AFFIRMATION (`claim_holds`), pas celui du côté : un
baissier dont « ≤ −15 % » est fausse a perdu, un haussier dont « ≥ +10 % » est
vraie a gagné. La notation de 11c-3 lira `side` à côté ; elle n'a pas à
réinterpréter le comparateur.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Mapping

from app.services.fund_journal import entry_session

__all__ = [
    "PENDING_BASE_SESSION",
    "PENDING_MATURITY",
    "RESOLVABLE_VARIABLES",
    "UNRESOLVED_NO_SESSION_AFTER_MATURITY",
    "CommitteeResolutionError",
    "resolve_total_return",
]


class CommitteeResolutionError(ValueError):
    """Affirmation que cette règle ne sait pas trancher. Jamais un verdict."""


#: Ce que cette règle tranche. Une variable fermée au catalogue n'arrive pas ici
#: (la garde de 11b l'a refusée à l'inscription) ; une variable ouverte plus
#: tard devra écrire SA règle, pas emprunter celle-ci.
RESOLVABLE_VARIABLES: tuple[str, ...] = ("total_return",)

#: Aucune séance servie n'a encore clos après l'inscription.
PENDING_BASE_SESSION = "no_session_after_recorded_at"
#: L'échéance n'est pas atteinte par la dernière séance close.
PENDING_MATURITY = "maturity_not_reached"
#: L'échéance est passée, mais la série ne porte aucune séance à partir d'elle
#: (titre radié, série coupée). Ce n'est PAS une attente : rien ne viendra. Le
#: verdict reste `None`, et la raison le dit plutôt qu'un « faux » de repli.
UNRESOLVED_NO_SESSION_AFTER_MATURITY = "no_session_after_maturity"

#: Une séance close peut encore manquer dans la série le lendemain (même séance
#: servie avec un close puis `NaN`, mesuré sur AIXA.DE — `risk.parse_closes`).
#: On ne déclare « aucune séance ne viendra » qu'après une semaine calendaire
#: sans séance, assez pour couvrir un pont de fêtes et ce retard de source.
_NO_SESSION_GRACE_DAYS = 7

_DECIMALS = 6


def resolve_total_return(
    claim: Mapping[str, Any],
    closes: Mapping[date, float],
    last_closed: date,
    timezone_name: str | None = None,
) -> dict[str, Any]:
    """Le verdict d'une affirmation `total_return`, ou son attente nommée.

    `closes` : les clôtures `1day` AJUSTÉES de la série servie, `{date: close}`,
    déjà bornées aux séances closes (`risk.parse_closes(rows, last_closed)`) —
    une bougie en cours ne doit jamais trancher. `last_closed` : la dernière
    date pouvant porter une séance close, horloge de la place
    (`risk.last_closed_session_date`). `timezone_name` : le fuseau de la place,
    pour l'heure de clôture de la séance de base.

    `claim_holds` vaut `True`, `False`, ou `None` tant que rien ne tranche —
    jamais `False` par défaut.
    """
    variable = claim.get("variable")
    if variable not in RESOLVABLE_VARIABLES:
        raise CommitteeResolutionError(
            f"variable {variable!r} : cette règle ne tranche que "
            f"{', '.join(RESOLVABLE_VARIABLES)}"
        )
    if claim.get("return_basis") != "total":
        raise CommitteeResolutionError(
            f"return_basis {claim.get('return_basis')!r} : seule la base 'total' "
            "se relit sans dépendre du jour de la relecture (Phase 0 §2)"
        )
    recorded_at = claim.get("recorded_at")
    if not isinstance(recorded_at, datetime):
        raise CommitteeResolutionError("recorded_at : instant attendu (horloge de la base)")
    comparator = claim.get("comparator")
    if comparator not in (">=", "<="):
        raise CommitteeResolutionError(f"comparator inconnu {comparator!r}")
    threshold = float(claim["threshold"])
    horizon_days = int(claim["horizon_days"])

    # Une séance après `last_closed` est une bougie en cours qui aurait passé
    # le filtre de l'appelant : elle ne tranche jamais.
    usable = {day: px for day, px in closes.items() if day <= last_closed and px > 0}

    out: dict[str, Any] = {
        "variable": variable,
        "return_basis": "total",
        "evaluated_at": "maturity_session",
        "comparator": comparator,
        "threshold_pct": threshold,
        "base_session": None,
        "base_close": None,
        "maturity_date": None,
        "end_session": None,
        "end_close": None,
        "total_return_pct": None,
        "claim_holds": None,
        "status": "pending",
        "reason": None,
    }

    base = entry_session(recorded_at, usable.keys(), timezone_name)
    if base is None:
        out["reason"] = PENDING_BASE_SESSION
        return out
    maturity = base + timedelta(days=horizon_days)
    out.update(base_session=base, base_close=usable[base], maturity_date=maturity)

    after = sorted(day for day in usable if day >= maturity)
    if not after:
        if last_closed >= maturity + timedelta(days=_NO_SESSION_GRACE_DAYS):
            out.update(status="unresolved", reason=UNRESOLVED_NO_SESSION_AFTER_MATURITY)
        else:
            out["reason"] = PENDING_MATURITY
        return out

    end = after[0]
    pct = round((usable[end] / usable[base] - 1.0) * 100.0, _DECIMALS)
    holds = pct >= threshold if comparator == ">=" else pct <= threshold
    out.update(
        end_session=end,
        end_close=usable[end],
        total_return_pct=pct,
        claim_holds=holds,
        status="resolved",
    )
    return out
