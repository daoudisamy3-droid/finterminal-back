"""Discipline DCA : cible déclarée, versé réel par mois, écart.

CONSTAT FACTUEL, aucun jugement. Le module ne projette rien, ne conseille rien
et ne qualifie pas un écart de « retard » : il sert un montant versé, une cible
saisie, et la distance entre les deux. Le vocabulaire des statuts est descriptif
pour cette raison — `below_target` dit où se situe le mois, pas ce qu'il aurait
fallu faire.

Ce qui entre : les `DEPOSIT` seuls. Un ACHAT mesure ce qu'on investit, un
VERSEMENT ce qu'on apporte, et seul le second se compare à une cible d'épargne.
Le plan (`phase0_portefeuille.md` §18, ligne PR 22) annonçait « mars 185,37 /
avril 42,57 / mai 25,61 » : vérifié, ces trois nombres tombent au centime sur
les ACHATS par mois, sur l'instantané à 15 transactions d'alors. Le type
`DEPOSIT` n'existait pas encore. La métrique a changé, et la ligne de contrôle
du plan ne peut donc pas servir de critère d'acceptation.

TROIS DÉCISIONS QUE LA MESURE A IMPOSÉES
----------------------------------------

**1. La série commence au PREMIER DÉPÔT, jamais avant.** Mesuré sur la base
réelle : avant le premier versement du 2026-05-07, `transactions` porte **11
achats pour 253,54 €** réellement sortis. Cet argent est venu de quelque part.
Servir « 0 € versé » pour mars et avril serait donc FAUX, pas neutre — c'est un
zéro qui affirme une absence de versement là où le registre est simplement muet.
Le drapeau de complétude porte le constat AVEC sa preuve chiffrée : une
affirmation sans son compte se relit comme une opinion.

**2. Le mois en cours a son propre statut.** Septembre au 7 du mois est à 0,00 €
après 7 jours sur 30. Le classer `no_deposit` serait un verdict sur un mois
inachevé. `month_in_progress` sert quand même son `gap_eur` — le chiffre est
mesurable — mais le statut interdit de le lire comme un manquement.

**3. Le premier mois n'est PAS proratisé.** Le premier dépôt tombe le 7 mai,
mais mai reste un mois calendaire entier et 33,81 € est bien ce qui y a été
versé. Ce qui commence au 7 mai, c'est l'OBSERVATION, pas le mois. Proratiser la
cible (150 × 25/31 = 120,97 €) fabriquerait un objectif que personne n'a déclaré
et le comparerait à un versé, lui, réel. La partialité se dit au niveau de la
série (`first_deposit_date`), jamais en modifiant la cible d'un mois.

LES RETRAITS ET L'APPORT NET (D65-1, ticket `#654`)
---------------------------------------------------

Les `WITHDRAWAL` sont servis À CÔTÉ, jamais soustraits des versements : la cible,
l'écart et le statut restent jugés sur les `DEPOSIT` seuls (décision de Daoudi).
`net_eur` est l'apport net, versé moins retiré. Les jambes `FX_CONVERSION_*`
n'entrent d'aucun côté. Aucune paire de change n'est devinée parmi les retraits :
tant qu'une ligne n'est pas requalifiée, elle reste un retrait.

LE CHANGE
---------

Chaque versement est converti au taux de SON jour, `fx_rate_to_eur`, déjà en
base. Convertir un total au spot d'aujourd'hui daterait de maintenant un
versement de mai. `_fx_for` est réutilisé depuis `portfolio_engine` et jamais
réécrit : deux implémentations de la même conversion divergeraient, et l'écart
ne se verrait qu'au moment où il compte.

Août est le mois qui l'exige — 127,79 € y agrègent TROIS taux différents (1,0 ;
0,8662 ; 0,8671). Un total sans son détail ne serait pas vérifiable, d'où
`deposits` par mois, chaque ligne portant son montant natif, son taux et son
converti.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Mapping, Sequence

from app.services.portfolio_engine import _as_date, _fx_for, _num

SHAPE_VERSION = "v2"

# Vocabulaire fermé des statuts mensuels. DESCRIPTIF, jamais évaluatif.
STATUS_WITHIN = "within_target"
STATUS_ABOVE = "above_target"
STATUS_BELOW = "below_target"
STATUS_NO_DEPOSIT = "no_deposit"
STATUS_IN_PROGRESS = "month_in_progress"

# Pourquoi les écarts ne sont pas calculables. `no_target_set` est l'état NORMAL
# tant que la cible n'a pas été saisie par le PUT — pas une panne.
REASON_NO_TARGET = "no_target_set"
REASON_NO_DEPOSIT_RECORDED = "no_deposit_recorded"

# État du registre des versements avant le premier dépôt connu.
COMPLETENESS_INCOMPLETE = "incomplete_before_first_deposit"
COMPLETENESS_COMPLETE = "complete_from_first_transaction"

# Un versement converti à un taux inconnu ne peut pas entrer dans un total.
DEGRADED_FX_UNKNOWN = "fx_unknown"


def _safe_date(value: Any) -> date | None:
    """Date d'une transaction, quelle que soit sa forme d'arrivée.

    `Transaction.to_dict()` sérialise en CHAÎNE ISO, un test qui construit ses
    lignes à la main passe un objet `date` : les deux chemins mènent à cette
    fonction. `_as_date` du moteur absorbe les deux formes — on ne réécrit pas
    son analyse, on la protège seulement d'une valeur illisible, qui doit faire
    ignorer la ligne et non tomber tout l'endpoint.
    """
    if value is None:
        return None
    try:
        return _as_date(value)
    except Exception:  # noqa: BLE001 - une date illisible écarte SA ligne
        return None


def _round_or_none(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def _next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def _months_between(first: date, last: date) -> list[str]:
    """Tous les mois calendaires de `first` à `last` inclus, sans trou.

    Les mois sans versement sont produits ici, et c'est voulu : un mois absent
    de la série se lirait comme un mois non observé, alors qu'il l'a été.
    """
    months: list[str] = []
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        months.append(f"{year:04d}-{month:02d}")
        year, month = _next_month(year, month)
    return months


def gap_to_target(
    deposited_eur: float, min_eur: float | None, max_eur: float | None
) -> float | None:
    """Distance SIGNÉE à l'intervalle [min, max]. Exactement 0 à l'intérieur.

    Négatif sous la borne basse, positif au-dessus de la haute. Avec `max` à
    `None` l'intervalle est ouvert vers le haut : tout versement au moins égal à
    la borne basse rend 0, et aucun `above_target` n'est atteignable — une cible
    à une seule borne ne peut pas être dépassée par le haut.

    Retourne `None` quand aucune cible n'est posée : l'écart à rien n'existe
    pas, et le servir à 0 prétendrait que la cible est atteinte.
    """
    if min_eur is None:
        return None
    if deposited_eur < min_eur:
        return deposited_eur - min_eur
    if max_eur is not None and deposited_eur > max_eur:
        return deposited_eur - max_eur
    return 0.0


def month_status(
    deposited_eur: float | None,
    min_eur: float | None,
    max_eur: float | None,
    *,
    is_current_month: bool,
) -> str | None:
    """Statut d'un mois. L'ORDRE des branches est le fond de la fonction.

    `month_in_progress` passe AVANT tout : un mois inachevé ne se juge pas, même
    quand son versé est déjà sous la cible — il lui reste des jours.

    `no_deposit` passe avant `below_target` : « rien versé » et « versé moins que
    prévu » sont deux constats différents, et les confondre effacerait celui qui
    se voit le mieux.

    Sans cible, le statut est `null` sur TOUS les mois, y compris ceux dont le
    statut ne dépendrait pas d'elle. Statuer sur certains et pas sur d'autres
    ferait passer une absence de cible pour une absence de donnée.
    """
    if min_eur is None or deposited_eur is None:
        return None
    if is_current_month:
        return STATUS_IN_PROGRESS
    if deposited_eur == 0:
        return STATUS_NO_DEPOSIT
    if deposited_eur < min_eur:
        return STATUS_BELOW
    if max_eur is not None and deposited_eur > max_eur:
        return STATUS_ABOVE
    return STATUS_WITHIN


def _record_completeness(
    transactions: Sequence[Mapping[str, Any]], first_deposit: date
) -> dict[str, Any]:
    """Ce que le registre des versements ne couvre pas, chiffré.

    On compte les ACHATS antérieurs au premier dépôt : ils prouvent qu'un
    financement a existé avant le premier versement enregistré. C'est une
    contradiction VÉRIFIABLE entre deux champs de la même table, pas une
    impression d'incomplétude.
    """
    count = 0
    total_eur = 0.0
    fx_known = True

    for tx in transactions:
        if str(tx.get("transaction_type", "")).upper() != "BUY":
            continue
        day = _safe_date(tx.get("date"))
        if day is None or day >= first_deposit:
            continue
        count += 1
        # La conversion se fait LIGNE PAR LIGNE : deux achats du même mois n'ont
        # pas le même taux, et sommer en natif avant de convertir appliquerait
        # celui de la dernière ligne à toutes les autres.
        fx = _fx_for(tx)
        if fx is None:
            fx_known = False
            continue
        native = _num(tx.get("quantity")) * _num(tx.get("unit_price")) + _num(
            tx.get("fees")
        )
        total_eur += native * fx

    return {
        "status": COMPLETENESS_INCOMPLETE if count else COMPLETENESS_COMPLETE,
        "purchases_before_first_deposit": count,
        # `None` plutôt qu'un total partiel : une preuve amputée n'est plus une
        # preuve, et le compte, lui, reste exact.
        "purchases_before_first_deposit_eur": (
            round(total_eur, 2) if fx_known else None
        ),
    }


def _cash_line(tx: Mapping[str, Any], day: date) -> dict[str, Any]:
    """Un mouvement de trésorerie converti au taux de SON jour."""
    fx = _fx_for(tx)
    amount = _num(tx.get("net_cash_flow"))
    return {
        "id": tx.get("id"),
        "date": day.isoformat(),
        "currency": (tx.get("currency") or "EUR").upper(),
        "amount": amount,
        "fx_rate_to_eur": fx,
        # Arrondi d'AFFICHAGE seulement. Le total du mois est calculé sur
        # `_amount_eur_exact` : sommer des valeurs déjà arrondies décale
        # le total d'un centime dès trois lignes — mesuré sur août,
        # 33,59 + 59,51 + 34,68 = 127,78 contre 127,79 réels.
        "amount_eur": None if fx is None else round(amount * fx, 2),
        "_amount_eur_exact": None if fx is None else amount * fx,
    }


def _total_eur(lines: Sequence[Mapping[str, Any]]) -> float | None:
    """Total NON arrondi ; `None` dès qu'une ligne n'a pas de taux."""
    if any(line["fx_rate_to_eur"] is None for line in lines):
        return None
    return float(sum(line["_amount_eur_exact"] for line in lines))


def _served(lines: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    # La clé de travail sort du payload : elle n'a servi qu'à éviter l'arrondi
    # prématuré, et la servir inviterait à la lire.
    return [{k: v for k, v in line.items() if k != "_amount_eur_exact"} for line in lines]


def compute_dca(
    transactions: Sequence[Mapping[str, Any]],
    target: Mapping[str, Any] | None,
    today: date,
) -> dict[str, Any]:
    """Cible, versé par mois et écart. Payload complet de `/portfolio/dca`.

    `today` est injecté et jamais lu de l'horloge ici : le mois courant décide
    d'un statut, donc un test doit pouvoir le fixer.
    """
    min_eur = target.get("min_eur") if target else None
    max_eur = target.get("max_eur") if target else None

    deposits_by_month: dict[str, list[dict[str, Any]]] = defaultdict(list)
    withdrawals_by_month: dict[str, list[dict[str, Any]]] = defaultdict(list)
    first_deposit: date | None = None

    for tx in transactions:
        kind = str(tx.get("transaction_type", "")).upper()
        if kind not in ("DEPOSIT", "WITHDRAWAL"):
            continue
        day = _safe_date(tx.get("date"))
        if day is None:
            continue
        if kind == "WITHDRAWAL":
            withdrawals_by_month[_month_key(day)].append(_cash_line(tx, day))
            continue
        if first_deposit is None or day < first_deposit:
            first_deposit = day
        deposits_by_month[_month_key(day)].append(_cash_line(tx, day))

    base: dict[str, Any] = {
        "shape_version": SHAPE_VERSION,
        "target": dict(target) if target else None,
        "fx": {
            "rule": "transaction_date_rate",
            "source_field": "fx_rate_to_eur",
            "note": (
                "chaque versement et chaque retrait est converti au taux de son "
                "jour, pas au spot d'aujourd'hui"
            ),
        },
    }

    if first_deposit is None:
        # Aucun versement : la série n'a pas de point de départ. 200 avec une
        # raison nommée, jamais 404 — ne pas avoir versé est un fait.
        base.update(
            {
                "coverage": {
                    "first_deposit_date": None,
                    "months_served": 0,
                    "record_completeness": None,
                    "purchases_before_first_deposit": None,
                    "purchases_before_first_deposit_eur": None,
                    "withdrawals_before_first_month": None,
                },
                "months": [],
                "unavailable_reason": REASON_NO_DEPOSIT_RECORDED,
            }
        )
        return base

    months: list[dict[str, Any]] = []
    current_key = _month_key(today)

    for key in _months_between(first_deposit, today):
        lines = deposits_by_month.get(key, [])
        deposited = _total_eur(lines)
        total = _round_or_none(deposited)
        outs = withdrawals_by_month.get(key, [])
        withdrawn = _total_eur(outs)
        is_current = key == current_key

        months.append(
            {
                "month": key,
                "deposited_eur": total,
                # Arrondi au centime comme `deposited_eur` : la soustraction de
                # deux montants à deux décimales sort sinon en 22,209999999999994,
                # une précision que ni le versé ni la cible ne portent.
                "gap_eur": _round_or_none(gap_to_target(total, min_eur, max_eur))
                if total is not None
                else None,
                "status": month_status(
                    total, min_eur, max_eur, is_current_month=is_current
                ),
                "deposits_count": len(lines),
                "deposits": _served(lines),
                "degraded_reason": DEGRADED_FX_UNKNOWN if deposited is None else None,
                "withdrawn_eur": _round_or_none(withdrawn),
                "withdrawals_count": len(outs),
                "withdrawals": _served(outs),
                "withdrawals_degraded_reason": (
                    DEGRADED_FX_UNKNOWN if withdrawn is None else None
                ),
                # Différence des deux totaux SERVIS, comme `gap_eur` : les trois
                # colonnes se vérifient de tête. Depuis les valeurs exactes, mars
                # sortait 140,29 à côté de 225,08 et 84,78.
                "net_eur": (
                    None
                    if deposited is None or withdrawn is None
                    else round(total - round(withdrawn, 2), 2)
                ),
            }
        )

    completeness = _record_completeness(transactions, first_deposit)
    base.update(
        {
            "coverage": {
                "first_deposit_date": first_deposit.isoformat(),
                "months_served": len(months),
                "record_completeness": completeness["status"],
                "purchases_before_first_deposit": completeness[
                    "purchases_before_first_deposit"
                ],
                "purchases_before_first_deposit_eur": completeness[
                    "purchases_before_first_deposit_eur"
                ],
                # La série s'ouvre au premier versement : un retrait d'un mois
                # antérieur n'y a pas de ligne, il se compte au lieu de disparaître.
                "withdrawals_before_first_month": sum(
                    len(outs)
                    for key, outs in withdrawals_by_month.items()
                    if key < _month_key(first_deposit)
                ),
            },
            "months": months,
            # La cible absente n'est pas une panne : c'est l'état du jour du
            # déploiement, avant la première saisie.
            "unavailable_reason": None if target else REASON_NO_TARGET,
        }
    )
    return base
