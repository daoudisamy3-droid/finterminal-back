"""D273 — comparer la devise d'une COTATION à celle d'un ORDRE.

`CLAUDE.md` n'est pas versionne : `docs/phase0/d273-devises-dividendes.md` est
l'exemplaire de reference de la decision.

Le rapprochement des dividendes divise un BRUT DU, calcule depuis un montant par
action dans la devise de COTATION, par un RECU, saisi dans la devise de l'ORDRE.
Le quotient n'est sans unite que si les deux coincident, et rien ne le verifiait.

Deux modules du depot savent deja la moitie de ce qu'il faut :
`total_return.MINOR_UNIT_CURRENCIES` nomme les sous-unites mesurees fautives, et
`tax_sheet` compare deja le PAYE a l'ORDRE. Ce module ferme le troisieme cote du
triangle, le seul qui manquait : COTATION contre ORDRE.
"""

from __future__ import annotations

from typing import Any

from app.services.total_return import MINOR_UNIT_CURRENCIES

#: Les deux devises coincident : le rapport est sans unite.
MATCH = "match"
#: L'une des deux n'est pas connue. Ce n'est PAS un accord.
UNKNOWN = "unknown"
#: Deux devises differentes, sans rapport d'echelle connu entre elles.
MISMATCH = "currency_mismatch"
#: La cotation est la SOUS-UNITE de la devise de l'ordre (GBp contre GBP) : le
#: rapport serait faux d'un facteur exactement 100, et il resterait plausible.
MINOR_UNIT = "quote_is_a_minor_unit_of_order_currency"
#: L'inverse : l'ordre est passe dans la sous-unite, la cotation dans l'unite.
MAJOR_UNIT = "order_is_a_minor_unit_of_quote_currency"

#: L'unite majeure de chaque sous-unite mesuree. Une TABLE, pas un
#: `rstrip("p")` : `ILA` est l'agorot de `ILS`, et aucune regle de chaine ne
#: relie les deux. Les cles sont EXACTEMENT celles de
#: `MINOR_UNIT_CURRENCIES`, et un test verifie l'egalite des deux ensembles —
#: une sous-unite ajoutee la-bas sans son unite majeure ici serait classee
#: `MISMATCH`, donc refusee : le bon defaut, mais pas la bonne raison.
MAJOR_OF: dict[str, str] = {
    "GBp": "GBP",
    "GBX": "GBP",
    "ZAc": "ZAR",
    "ILA": "ILS",
}

#: Le facteur entre une sous-unite et son unite majeure. Cent partout : les
#: quatre sous-unites mesurees sont des centiemes.
MINOR_UNIT_FACTOR = 100


def _lire(valeur: Any) -> str | None:
    """La devise telle qu'elle est servie, ou `None`. JAMAIS la chaine vide.

    Une chaine vide comparee a une autre chaine vide serait un accord, et deux
    sources muettes se confirmeraient l'une l'autre.
    """
    if valeur is None:
        return None
    texte = str(valeur).strip()
    return texte or None


def _est_sous_unite(devise: str) -> bool:
    """Compare a la casse EXACTE de `MINOR_UNIT_CURRENCIES`, puis sans elle.

    `GBp` et `GBP` ne different que par une minuscule, et c'est tout ce qui
    separe un penny d'une livre. Mais une source peut servir `gbp` ou `GBX` :
    on reconnait la sous-unite sur sa forme exacte, et on ne la DEDUIT jamais
    d'une comparaison insensible a la casse.
    """
    return devise in MINOR_UNIT_CURRENCIES


def compare(quote_currency: Any, order_currency: Any) -> str:
    """Le statut du couple (cotation, ordre). Ne leve jamais.

    L'ordre des deux arguments compte, et les deux statuts de sous-unite le
    disent : savoir DANS QUEL SENS l'echelle penche est ce qui permettrait un
    jour de corriger plutot que de refuser.
    """
    cote = _lire(quote_currency)
    ordre = _lire(order_currency)
    if cote is None or ordre is None:
        return UNKNOWN
    if cote == ordre:
        return MATCH
    cote_mineure, ordre_mineur = _est_sous_unite(cote), _est_sous_unite(ordre)
    if cote_mineure and not ordre_mineur and MAJOR_OF.get(cote) == ordre:
        return MINOR_UNIT
    if ordre_mineur and not cote_mineure and MAJOR_OF.get(ordre) == cote:
        return MAJOR_UNIT
    # Meme devise ecrite dans deux casses : un accord, pas un ecart d'echelle.
    # Teste APRES les sous-unites, sans quoi `GBp` contre `GBP` sortirait
    # `MATCH` et le facteur 100 passerait en silence. C'est l'ordre qui porte
    # la correction, pas la comparaison elle-meme.
    if cote.upper() == ordre.upper():
        return MATCH
    return MISMATCH


def comparable(statut: str) -> bool:
    """Le rapport recu / brut a-t-il un sens ? `MATCH` seul le permet."""
    return statut == MATCH
