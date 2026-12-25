"""D264 — l'unité de chaque ratio de `/ratios`, parce qu'un nom ne la dit pas.

Mesuré le 2026-12-25 sur la production (`ticker_ratios` sur KO, source
`yfinance`) : un MÊME dictionnaire sert

    profitMargins   0.28654    une FRACTION      (28,65 %)
    dividendYield   2.25       un POURCENTAGE    (2,25 %)
    debtToEquity    107.449    un POURCENTAGE    (1,07× les fonds propres)
    trailingPE      27.58651   SANS UNITÉ

et rien dans la réponse ne les distinguait. **Le suffixe ne dit rien** :
`payoutRatio` est une fraction, `dividendYield` ne l'est pas, et aucun des deux
ne porte de marque. Un lecteur qui applique la même règle aux quatre se trompe
d'un facteur 100 sur la moitié des clés.

**Rien n'est converti.** L'unité est NOMMÉE, jamais appliquée — même doctrine
que `price_currency` sur le screener (D261) et que `currency_basis` sur les
états normalisés : convertir rendrait un nombre impossible à recouper avec la
source, et un nombre converti ressemble trait pour trait à un nombre publié.

**Le bloc n'est servi que sur la voie yfinance**, et c'est volontaire : FMP sert
`/ratios` **0 fois sur 7** (`app/routing.py`, `/stable/ratios` muet depuis le
2026-09-14) et ses unités n'ont donc **jamais été mesurées**. Les déclarer
reviendrait à affirmer ce qu'on n'a pas vu — le jour où FMP répond, il vient
avec sa propre table, mesurée.

Mesures : `docs/phase0/d264-unites-ratios.md`.
"""

from __future__ import annotations

from typing import Any

#: Un nombre sans unité : un multiple, un ratio de bilan, un bêta.
SANS_UNITE = "unitless"
#: `0.28654` se lit 28,65 % — multiplier par 100 pour afficher.
FRACTION = "fraction"
#: `2.25` se lit 2,25 % — ne JAMAIS multiplier par 100.
POUR_CENT = "percent"

#: L'unité de chaque clé servie, MESURÉE sur yfinance `.info`.
#:
#: Les trois groupes viennent du relevé du 2026-12-25 sur KO et EOG, pas d'une
#: lecture du nom. L'ordre est celui de la route, pour que la table se relise
#: en regard de la liste des clés.
UNITES_YFINANCE: dict[str, str] = {
    "trailingPE": SANS_UNITE,
    "forwardPE": SANS_UNITE,
    "priceToBook": SANS_UNITE,
    "priceToSalesTrailing12Months": SANS_UNITE,
    "pegRatio": SANS_UNITE,
    "enterpriseToRevenue": SANS_UNITE,
    "enterpriseToEbitda": SANS_UNITE,
    "profitMargins": FRACTION,
    "operatingMargins": FRACTION,
    "grossMargins": FRACTION,
    "returnOnAssets": FRACTION,
    "returnOnEquity": FRACTION,
    "debtToEquity": POUR_CENT,
    "currentRatio": SANS_UNITE,
    "quickRatio": SANS_UNITE,
    "dividendYield": POUR_CENT,
    "payoutRatio": FRACTION,
    "beta": SANS_UNITE,
}

#: Ce que chaque unité veut dire, servi avec la table : un code nu obligerait
#: chaque consommateur à deviner s'il doit multiplier.
SENS: dict[str, str] = {
    SANS_UNITE: (
        "Un nombre sans unite : un multiple, un ratio de bilan ou un beta. "
        "Ne jamais lui accoler un signe pour cent."
    ),
    FRACTION: (
        "Une fraction : 0.28654 se lit 28,65 %. Multiplier par 100 pour "
        "afficher."
    ),
    POUR_CENT: (
        "Deja un pourcentage : 2.25 se lit 2,25 %. Ne JAMAIS multiplier par "
        "100 — 107.449 sur debtToEquity vaut 1,07 fois les fonds propres."
    ),
}


def ratio_units(ratios: dict[str, Any]) -> dict[str, Any]:
    """L'unite des cles SERVIES, plus le sens de chaque unite.

    Ne declare que les cles presentes dans `ratios` — annoncer l'unite d'une
    cle absente promettrait un chiffre qui n'est pas la. Une cle servie que la
    table ne connait pas est NOMMEE dans `keys_without_measured_unit` plutot
    que rangee par defaut dans un des trois groupes : un defaut silencieux ici
    serait exactement le facteur 100 que ce bloc existe pour empecher.
    """
    connues = {k: UNITES_YFINANCE[k] for k in ratios if k in UNITES_YFINANCE}
    inconnues = sorted(
        k
        for k in ratios
        if k not in UNITES_YFINANCE and not k.startswith("_") and k not in _HORS_RATIOS
    )
    return {
        "by_key": connues,
        "meanings": {u: SENS[u] for u in sorted(set(connues.values()))},
        "keys_without_measured_unit": inconnues,
        "source_measured": "yfinance",
        "measured_in": "docs/phase0/d264-unites-ratios.md",
        "converted": False,
    }


#: Les cles que la route ajoute A COTE des ratios : ce ne sont pas des ratios,
#: et les compter comme « sans unite mesuree » ferait crier le bloc a chaque
#: appel.
_HORS_RATIOS = frozenset({"amounts", "currency_check", "units"})
