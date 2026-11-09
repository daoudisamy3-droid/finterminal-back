"""Le barème publié de XTB, transcrit — et la SEULE copie de ces taux (lot 8c-1).

Chaque constante porte **la page du document** d'où elle est recopiée :
`docs/sources/xtb-table-frais-commissions-2026-05-29.pdf`, transcrit dans le
`.md` de même nom, déposé avec son empreinte SHA-256. Un taux sans page citée
n'a rien à faire ici.

**Ce module est la source unique, et la sonde l'importe.** `scripts.measure_
cout_complet_ordre` ne redéfinit aucun de ces taux : il appelle les mêmes
fonctions. C'est la leçon du lot 9, où la sonde plafonnait par ligne quand la
décision plafonnait par sous-jacent — deux copies d'une même règle divergent
sans qu'aucun test ne casse.

CE QUE LE BARÈME TRANCHE, ET CE QU'IL NE TRANCHE PAS
----------------------------------------------------

**Le palier qui s'applique à ce compte est 0 %, pas 0,20 %.** Mesuré : zéro mois
calendaire au-dessus des 100 000 EUR de chiffre d'affaires, le plus chargé à
0,29 % du seuil. Le taux de 0,20 % que tout résumé du barème annonce en premier
n'a jamais pu mordre.

**Et le barème CONTREDIT ce que le compte a payé** : il prévoit 0 EUR de
commission quand 14 ordres sur 19 ont payé 0,99 à 1,01 EUR, et un barème périmé
ne l'explique pas — 5 des 14 désaccords portent sur des ordres POSTÉRIEURS à sa
date d'entrée en vigueur. D'où la règle de ce module : **la commission du barème
est servie À CÔTÉ du frais observé, jamais à sa place.** Ticket `#209`.

**La conversion est enfin chiffrée**, et elle déplace le seuil au lieu de s'y
ajouter : une majoration proportionnelle **mange la limite**. Il reste 0,5 % pour
absorber un euro fixe, pas 1 % — le montant d'équilibre passe de 99,71 à
199,41 EUR, et à 498,53 EUR le week-end. Mais les 0,5 % restent une **borne
basse** : l'écart acheteur-vendeur de change n'est publié nulle part dans ce
barème.

Mesures : `docs/phase0/cout-complet-ordre.md`.
"""

from __future__ import annotations

from typing import Any, Sequence

SOURCE = {
    "name": "XTB — Table des frais et commissions",
    # La date que le document se donne lui-même (page 1), PAS celle de son
    # fichier (2026-05-15) : il a été produit avant son entrée en vigueur.
    "effective_date": "2026-05-29",
    "file": "docs/sources/xtb-table-frais-commissions-2026-05-29.pdf",
    "transcription": "docs/sources/xtb-table-frais-commissions-2026-05-29.md",
    "sha256": "4fa748c4f840061791a1b6611713967fabbb08abdfb83b09e7891cf9b4289e4c",
}

# --- Page 4, commissions sur les instruments des marchés organisés ------------
TURNOVER_THRESHOLD_EUR = 100_000.0
COMMISSION_UNDER = 0.0  # « 0%, minimum 0 EUR »
COMMISSION_OVER = 0.002  # « 0.2%, minimum 10 EUR »
COMMISSION_OVER_MIN_EUR = 10.0

# --- Page 4 note 2, et page 3 note 5 pour le week-end ------------------------
FX_MARKUP = 0.005
FX_MARKUP_WEEKEND = 0.008

# --- Page 5, frais et taxes imposés par les autorités locales ----------------
# `None` veut dire « aucune ligne pour ce marché dans le barème », ce qui n'est
# PAS « taxe nulle mesurée » : les deux sortent différemment.
LOCAL_TAX_ON_BUY: dict[str, float | None] = {
    "XETR": None,
    "XNYS": 0.0,  # « Sec Fee : 0% de la valeur des titres vendus »
    "XNAS": 0.0,
    "XLON": 0.005,  # SDRT hors Irlande ; 1 % si le siège est en Irlande
    "XTSE": None,
}
# Page 5, notes 2, 3 et 5 : trois taux ne s'appliquent qu'au-delà d'un seuil de
# capitalisation, et le barème renvoie à une LISTE NOMINATIVE publiée par
# l'administration. Les appliquer depuis notre propre capitalisation
# remplacerait une liste officielle par une estimation, sur 40 points de base.
TAX_NEEDS_OFFICIAL_LIST = {
    "France": 1_000_000_000,
    "Espagne": 1_000_000_000,
    "Italie": 500_000_000,
}


def commission_tier(turnover_eur: float) -> str:
    """« under » ou « over », selon le chiffre d'affaires du MOIS CALENDAIRE."""
    return "over" if turnover_eur > TURNOVER_THRESHOLD_EUR else "under"


def commission_eur(amount_eur: float, turnover_eur: float) -> float:
    """La commission du barème sur un ordre, le mois ayant déjà fait `turnover_eur`.

    Le palier supérieur ne mord que sur la **fraction qui dépasse** les
    100 000 EUR, et son minimum de 10 EUR s'applique à cette fraction — c'est
    l'exemple que le barème donne lui-même (page 4, note 3) : 95 000 EUR déjà
    faits, un ordre de 7 500 EUR, et la commission facturée est 10 EUR, parce
    que 2 500 × 0,2 % y est inférieur.
    """
    if turnover_eur + amount_eur <= TURNOVER_THRESHOLD_EUR:
        return amount_eur * COMMISSION_UNDER
    over = min(amount_eur, turnover_eur + amount_eur - TURNOVER_THRESHOLD_EUR)
    return max(over * COMMISSION_OVER, COMMISSION_OVER_MIN_EUR)


def monthly_turnover_eur(
    orders: Sequence[dict[str, Any]], month: str
) -> float:
    """Le chiffre d'affaires d'un mois calendaire, en euros.

    `orders` porte des dicts `{"date": "YYYY-MM-DD", "gross_eur": float}` — la
    forme que `order_ticket._reconcile` rend déjà, pour que les deux chemins
    lisent la même chose.
    """
    return sum(
        o["gross_eur"]
        for o in orders
        if o.get("date") and str(o["date"])[:7] == month
    )


def break_even_eur(fee_eur: float, limit_ratio: float, markup: float) -> float | None:
    """Le montant au-dessus duquel un frais FIXE passe sous la limite.

    **Le piège est ici.** Une majoration proportionnelle ne s'ajoute pas au
    frais, elle **retire de la limite** : il reste `limit_ratio − markup` pour
    absorber le frais fixe. Écrire `fee / limit_ratio` servirait un montant deux
    fois trop petit à 0,5 % de majoration, c'est-à-dire un ordre annoncé sous la
    limite alors qu'il la franchit. Une majoration qui atteint la limite ne se
    rachète par **aucun** montant : `None`, et jamais un nombre immense.
    """
    remaining = limit_ratio - markup
    if remaining <= 0:
        return None
    return fee_eur / remaining


def local_tax_eur(exchange: str | None, amount_eur: float) -> tuple[float | None, str | None]:
    """(taxe locale, raison du `null`) pour une place DÉCLARÉE.

    La place n'est jamais déduite d'un symbole (lot 8b-2). Trois `null`
    distincts : place non déclarée, place sans ligne au barème, et — pour les
    trois TTF — taux conditionné à une liste officielle.
    """
    if exchange is None:
        return None, "exchange_not_declared"
    if exchange not in LOCAL_TAX_ON_BUY:
        return None, "exchange_not_in_schedule"
    rate = LOCAL_TAX_ON_BUY[exchange]
    if rate is None:
        return None, "no_line_for_this_market_in_the_schedule"
    return amount_eur * rate, None
