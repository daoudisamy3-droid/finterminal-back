"""D270 — un tri de montants dont chaque ligne a sa propre devise.

`/screener/global` trie `market_cap` (son DEFAUT) et `price` chez Yahoo, sur des
montants qui sont chacun dans la devise de leur ligne. La route refusait deja
toute BORNE monetaire pour cette raison exacte — sa notice le dit : « un meme
nombre valant une unite de dollar, de yen ou de real selon la ligne » — mais
elle servait toujours le TRI.

MESURE DU 2026-12-25, `exchange=LSE`, `sort=price`, ordre decroissant, 10 lignes
sur un perimetre de 3 352. **Quatre unites dans la colonne triee**, et c'est le
payload lui-meme qui les declare, champ `price_unit` :

    0HN0.L  Berkshire Hathaway    882 940,5   USD
    0QKN.L  Lindt & Spruengli      86 700     CHF
    KNM.L   Konami Group           32 020     JPY
    GLDW.L  WisdomTree Gold        28 251     GBp   <- SOUS-UNITE
    NXT.L   NEXT plc               14 980     GBp

Et le defaut ne se limite pas a l'etiquette : **l'ORDRE est faux**. Sur la
capitalisation, toujours dans ce payload :

    Konami     4 340 513 767 424  JPY
    Berkshire  1 280 678 690 816  USD

Le nombre de Konami vaut **3,39 fois** celui de Berkshire, donc un tri numerique
decroissant met Konami DEVANT — alors que Berkshire est l'une des plus grosses
capitalisations du monde et Konami une societe de jeux video de taille moyenne.
Ce n'est pas un libelle approximatif, c'est un classement inverse.

**GBp est une sous-unite de GBP, et le payload le dit DEJA** : `price_unit` vaut
`GBp` quand `market_cap_unit` vaut `GBP`, sous la regle
`market_cap_unit_rule: "unite_majeure_mesuree"`. Les deux montants d'une meme
ligne sont donc a 100 pres l'un de l'autre, et la source le sait.

**CE MODULE NE RETRIE RIEN ET NE REFUSE RIEN.** Le tri a lieu chez Yahoo, avant
nous, et chaque valeur est JUSTE dans sa devise. Retrier demanderait un taux de
change par devise et par ligne — une source de plus dans une route qui n'en a
qu'une, et un classement recalcule ne serait plus celui de la source. Refuser le
tri par defaut viderait la route de son usage principal. Reste la troisieme
voie, celle de D268 : **nommer**.
"""

from __future__ import annotations

from typing import Any, Iterable

#: Les champs de tri dont la valeur est un MONTANT, donc liee a une devise.
#:
#: `volume` n'y est PAS : il compte des ACTIONS, et une action est une action
#: quelle que soit la place. `symbol` est une chaine. Les quatre autres
#: (`net_debt_to_ebitda`, `roe`, `pe`, `dividend_yield`) sont des RAPPORTS, donc
#: sans unite. La liste est courte parce que le defaut est etroit : l'elargir
#: « par prudence » ferait porter un avertissement a des tris qui n'en ont pas
#: besoin, et un avertissement qui crie partout ne s'entend nulle part.
CURRENCY_DEPENDENT_SORTS: frozenset[str] = frozenset({"market_cap", "price"})

#: La clé d'unité à lire selon le champ trié. Les deux ne sont PAS
#: interchangeables : `price_unit` peut être une sous-unité quand
#: `market_cap_unit` est l'unité majeure de la même devise.
UNIT_KEY_BY_SORT: dict[str, str] = {
    "market_cap": "market_cap_unit",
    "price": "price_unit",
}

COMPARABLE = "comparable"
NOT_COMPARABLE = "ranking_mixes_currencies"
SORT_IS_UNITLESS = "sort_field_carries_no_currency"
UNITS_UNKNOWN = "units_absent_from_the_served_rows"


def sort_comparability(sort: str, items: Iterable[Any]) -> dict[str, Any]:
    """Le classement servi est-il comparable d'une ligne a l'autre ?

    Rendu APRES l'appel, parce que le tri a lieu chez la source et que les
    devises du perimetre ne sont connues qu'une fois les lignes revenues. Un
    perimetre peut etre mono-devise (`exchange=PAR`) ou en melanger quatre
    (`exchange=LSE`, mesure du 2026-12-25) : la question ne se tranche pas sur
    le nom du perimetre.
    """
    cle = UNIT_KEY_BY_SORT.get(sort)
    if cle is None:
        return {
            "sort": sort,
            "sort_is_currency_dependent": False,
            "status": COMPARABLE,
            "reason": SORT_IS_UNITLESS,
            "units_in_page": [],
            "distinct_units": 0,
            "unit_key": None,
        }

    unites = sorted({
        u for u in (_lire(it, cle) for it in items)
        if isinstance(u, str) and u.strip()
    })

    if not unites:
        statut, raison = COMPARABLE, UNITS_UNKNOWN
    elif len(unites) > 1:
        statut, raison = NOT_COMPARABLE, NOT_COMPARABLE
    else:
        statut, raison = COMPARABLE, None

    return {
        "sort": sort,
        "sort_is_currency_dependent": True,
        "status": statut,
        "reason": raison,
        "units_in_page": unites,
        "distinct_units": len(unites),
        "unit_key": cle,
    }


def _lire(item: Any, cle: str) -> Any:
    """Une ligne peut etre un modele Pydantic ou un dict selon le chemin."""
    if isinstance(item, dict):
        return item.get(cle)
    return getattr(item, cle, None)
