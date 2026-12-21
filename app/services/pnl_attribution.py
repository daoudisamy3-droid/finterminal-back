"""Décomposer la variation de valeur d'une ligne en effet PRIX et effet CHANGE.

Spécification S3 du lot P10 (R115). Logique **pure** : ni réseau, ni base, ni
cache. Elle se calcule depuis les seules colonnes que `fund_valuation` porte
déjà — `close_native`, `fx_rate_to_eur` — et la quantité de la position.

## LE PIÈGE EST DANS LA SPÉCIFICATION

S3 écrit la décomposition en divisant par `X`, ce qui suppose `X` = unités de
devise étrangère par euro (1,08 USD pour un euro). **Le dépôt stocke
l'inverse** : `fund_book.py:701` fait `value_eur = quantity * close * fx_rate`,
donc `fx_rate_to_eur` est un nombre d'**euros par unité de devise** (0,92 €
pour un dollar) et il MULTIPLIE.

Appliquer la formule de S3 à la lettre sur la colonne stockée inverserait le
signe de l'effet de change sur toute ligne non-euro — **et refermerait quand
même la variation totale à peu près**, donc le défaut passerait les contrôles
les plus évidents. C'est pourquoi ce module note `R` et jamais `X`.

## L'identité, et pourquoi le résidu est nul PAR CONSTRUCTION

    V(t)         = q · P(t) · R(t)
    effet_prix   = q · (P(t) − P(t−1)) · R(t−1)
    effet_change = q · P(t) · (R(t) − R(t−1))

La somme vaut `q · [P(t)·R(t) − P(t−1)·R(t−1)]`, c'est-à-dire `ΔV` exactement.
Le résidu ne vaut donc pas zéro par chance numérique : il ne peut valoir autre
chose que l'erreur d'arrondi du flottant. **Un résidu au-dessus de la tolérance
est un défaut de code ou de données**, jamais une subtilité de marché — sur un
livre qui ne détient que des actions au comptant.

## L'asymétrie est un CHOIX, et il est servi

L'effet prix est pris à l'**ancien** change, l'effet change au **nouveau**
prix. L'autre répartition referme tout aussi exactement et place le terme
croisé `q · ΔP · ΔR` dans l'autre effet. S3 tranche ; `cross_term` est servi
pour que l'arbitrage reste lisible plutôt qu'enfoui dans une multiplication.

## Les trois cas limites de S3

- **place fermée** — `P(t) = P(t−1)` : effet prix **nul**, pas absent, et
  l'effet de change reste possible puisque l'euro, lui, cote. `null ≠ 0`.
- **division d'actions** — quantité et prix doivent être ajustés AVANT le
  calcul. Ce module ne les ajuste pas : il les reçoit ajustés, et `split_factor`
  dit ce qui a été appliqué en amont. Un ajustement caché ici serait une
  seconde source.
- **ligne achetée à la clôture de `t`** — elle ne contribue **qu'à partir de**
  `t+1`. La séance d'entrée n'a pas de séance précédente dans la ligne, donc
  aucune décomposition : `None`, et non un effet de zéro qui se serait additionné
  aux totaux.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable, Mapping, Sequence

#: Tolérance de FERMETURE, en euros. Ce n'est pas une tolérance de marché :
#: l'identité est exacte, et ce seuil ne couvre que l'arrondi du flottant.
RESIDUAL_TOLERANCE_EUR = 1e-9

#: Raisons d'une décomposition absente. Servies, jamais devinées.
NO_PREVIOUS_SESSION = "no_previous_session"
MISSING_PRICE = "missing_price"
MISSING_FX = "missing_fx"
MISSING_QUANTITY = "missing_quantity"


@dataclass(frozen=True)
class Attribution:
    """La décomposition d'UNE ligne entre deux séances consécutives."""

    session_date: date
    previous_session_date: date | None
    quantity: float | None
    close_native: float | None
    previous_close_native: float | None
    fx_rate_to_eur: float | None
    previous_fx_rate_to_eur: float | None
    value_eur: float | None
    previous_value_eur: float | None
    change_eur: float | None
    price_effect_eur: float | None
    fx_effect_eur: float | None
    cross_term_eur: float | None
    residual_eur: float | None
    closes: bool | None
    unavailable_reason: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_date": self.session_date.isoformat(),
            "previous_session_date": (
                self.previous_session_date.isoformat()
                if self.previous_session_date
                else None
            ),
            "quantity": self.quantity,
            "close_native": self.close_native,
            "previous_close_native": self.previous_close_native,
            "fx_rate_to_eur": self.fx_rate_to_eur,
            "previous_fx_rate_to_eur": self.previous_fx_rate_to_eur,
            "value_eur": self.value_eur,
            "previous_value_eur": self.previous_value_eur,
            "change_eur": self.change_eur,
            "price_effect_eur": self.price_effect_eur,
            "fx_effect_eur": self.fx_effect_eur,
            "cross_term_eur": self.cross_term_eur,
            "residual_eur": self.residual_eur,
            "closes": self.closes,
            "unavailable_reason": self.unavailable_reason,
        }


def _absent(
    session_date: date,
    previous_session_date: date | None,
    reason: str,
) -> Attribution:
    """Une décomposition impossible, avec sa raison — jamais des zéros.

    Des effets à zéro se seraient ADDITIONNÉS aux totaux et auraient dit « cette
    séance n'a rien apporté » là où l'on ne sait pas ce qu'elle a apporté.
    """
    return Attribution(
        session_date=session_date,
        previous_session_date=previous_session_date,
        quantity=None,
        close_native=None,
        previous_close_native=None,
        fx_rate_to_eur=None,
        previous_fx_rate_to_eur=None,
        value_eur=None,
        previous_value_eur=None,
        change_eur=None,
        price_effect_eur=None,
        fx_effect_eur=None,
        cross_term_eur=None,
        residual_eur=None,
        closes=None,
        unavailable_reason=reason,
    )


def attribute_one(
    session_date: date,
    quantity: float | None,
    close_native: float | None,
    fx_rate_to_eur: float | None,
    previous_session_date: date | None,
    previous_close_native: float | None,
    previous_fx_rate_to_eur: float | None,
) -> Attribution:
    """Décompose UNE séance contre la précédente.

    L'ordre des refus compte, comme dans `close_verification.check_one` : on
    nomme la cause la plus amont, celle qui rend les suivantes sans objet.
    """
    if previous_session_date is None:
        # Le cas « ligne achetée à la clôture de t » : elle ne contribue qu'à
        # partir de t+1, et sa première séance n'a rien à quoi se comparer.
        return _absent(session_date, None, NO_PREVIOUS_SESSION)
    if quantity is None:
        return _absent(session_date, previous_session_date, MISSING_QUANTITY)
    if close_native is None or previous_close_native is None:
        # Aucun report de la veille : une séance sans clôture reste une séance
        # sans décomposition, exactement comme `fund_valuation` la refuse.
        return _absent(session_date, previous_session_date, MISSING_PRICE)
    if fx_rate_to_eur is None or previous_fx_rate_to_eur is None:
        return _absent(session_date, previous_session_date, MISSING_FX)

    q = float(quantity)
    p1, p0 = float(close_native), float(previous_close_native)
    r1, r0 = float(fx_rate_to_eur), float(previous_fx_rate_to_eur)

    value = q * p1 * r1
    previous_value = q * p0 * r0
    change = value - previous_value

    # `R` et jamais `1/X` : cf. le piège en tête de module.
    price_effect = q * (p1 - p0) * r0
    fx_effect = q * p1 * (r1 - r0)
    # Le terme croisé est DANS l'effet de change par la répartition de S3 ; on
    # le sert à part pour que l'arbitrage soit lisible, pas pour le soustraire.
    cross_term = q * (p1 - p0) * (r1 - r0)
    residual = change - price_effect - fx_effect

    return Attribution(
        session_date=session_date,
        previous_session_date=previous_session_date,
        quantity=q,
        close_native=p1,
        previous_close_native=p0,
        fx_rate_to_eur=r1,
        previous_fx_rate_to_eur=r0,
        value_eur=value,
        previous_value_eur=previous_value,
        change_eur=change,
        price_effect_eur=price_effect,
        fx_effect_eur=fx_effect,
        cross_term_eur=cross_term,
        residual_eur=residual,
        closes=abs(residual) <= RESIDUAL_TOLERANCE_EUR,
        unavailable_reason=None,
    )


def attribute_series(
    valuations: Sequence[Mapping[str, Any]],
    quantity: float | None,
) -> list[Attribution]:
    """Décompose une série de valorisations, séance par séance.

    Les séances sont prises dans l'ordre CHRONOLOGIQUE, et la précédente est la
    séance précédente **de la série**, non la veille calendaire : un lundi se
    compare au vendredi, et une place fermée un jour férié se compare à la
    dernière séance qu'elle a réellement cotée.
    """
    rows = sorted(valuations, key=lambda r: r["session_date"])
    out: list[Attribution] = []
    previous: Mapping[str, Any] | None = None
    for row in rows:
        out.append(
            attribute_one(
                session_date=row["session_date"],
                quantity=quantity,
                close_native=row.get("close_native"),
                fx_rate_to_eur=row.get("fx_rate_to_eur"),
                previous_session_date=(
                    previous["session_date"] if previous is not None else None
                ),
                previous_close_native=(
                    previous.get("close_native") if previous is not None else None
                ),
                previous_fx_rate_to_eur=(
                    previous.get("fx_rate_to_eur") if previous is not None else None
                ),
            )
        )
        previous = row
    return out


def summarise(attributions: Iterable[Attribution]) -> dict[str, Any]:
    """Les totaux, et le pire résidu — jamais un booléen seul.

    `max_abs_residual_eur` vaut `null` et non `0` quand rien n'a pu être
    décomposé : un zéro dirait que tout referme là où rien n'a été calculé.
    """
    items = list(attributions)
    closed = [a for a in items if a.residual_eur is not None]
    residuals = [abs(a.residual_eur) for a in closed if a.residual_eur is not None]
    return {
        "sessions": len(items),
        "attributed": len(closed),
        "unavailable": [
            {"session_date": a.session_date.isoformat(), "reason": a.unavailable_reason}
            for a in items
            if a.unavailable_reason is not None
        ],
        "price_effect_eur": (sum(a.price_effect_eur or 0.0 for a in closed) if closed else None),
        "fx_effect_eur": (sum(a.fx_effect_eur or 0.0 for a in closed) if closed else None),
        "change_eur": (sum(a.change_eur or 0.0 for a in closed) if closed else None),
        "max_abs_residual_eur": max(residuals) if residuals else None,
        "residual_tolerance_eur": RESIDUAL_TOLERANCE_EUR,
        "all_close": all(a.closes for a in closed) if closed else None,
    }
