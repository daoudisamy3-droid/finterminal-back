"""D268 — l'unite d'une DIFFERENCE n'est pas celle de ses termes.

Un ecart de deux taux est en POINTS DE POURCENTAGE, pas en pourcent. Le depot
servait les deux sous une seule etiquette `percent`, et le mot
`percentage_points` existait deja dans son vocabulaire — une seule fois, sur
`SAHM_RULE` (`macro_extended.py`). Ce module en fait la regle.

Mesure du 2026-12-25, sur le payload de `/macro/us/curve` au 2026-12-22, et elle
se verifie DEPUIS CE PAYLOAD, sans rien d'autre :

    curves.as_of.nominal : 10Y = 5,02   2Y = 4,85   3M = 4,45   -> des POURCENTS
    spreads              : 10Y_2Y = 0,17 = 5,02 - 4,85
                           10Y_3M = 0,57 = 5,02 - 4,45         -> des POINTS

Un seul champ `unit: "percent"` en tete couvrait les deux blocs. La valeur est
juste, l'etiquette ne l'est pas — et un consommateur qui lit « 0,17 percent »
peut en tirer 0,17 % DE quelque chose au lieu de 17 points de base.

Meme defaut, memes termes, sur trois autres chemins :

- `euro_curve.py` : `percent_per_annum` couvrait ses `spreads` eux aussi ;
- `alfred_revisions.py` : `revision = latest - first`, donc une difference,
  servie sous l'unite de la serie ;
- `routes/macro.py` : `units=pc1/pch/chg/...` TRANSFORME la serie, et l'unite
  du registre etait servie telle quelle — le code portait meme un commentaire
  qui le reconnaissait.

**Ce module ne convertit rien.** Il nomme. Les valeurs ne bougent pas.
"""

from __future__ import annotations

#: L'unite d'un ecart entre deux grandeurs exprimees en pourcent.
PERCENTAGE_POINTS = "percentage_points"
#: L'unite n'est pas connue — jamais devinee, jamais recopiee de la source.
UNKNOWN_UNIT = "unknown"

#: Les unites qui designent un pourcentage, quelle que soit la facon de le dire.
#:
#: Relevees dans le depot : `macro_extended.SERIES` (41 occurrences de
#: `percent`), `euro_curve` (`percent_per_annum`) et `eia_energy`
#: (`UNIT_PERCENT`). Un ensemble explicite plutot qu'un test sur la sous-chaine
#: « percent » : `percentage_points` le contient deja, et serait pris pour un
#: pourcentage alors qu'il EST l'unite d'une difference.
PERCENT_LIKE_UNITS: frozenset[str] = frozenset(
    {"percent", "percent_per_annum", "percent_per_year", "pct"}
)


def difference_unit(unit: str | None) -> str:
    """L'unite d'une DIFFERENCE de deux valeurs exprimees dans `unit`.

    - un pourcentage moins un pourcentage fait des POINTS DE POURCENTAGE ;
    - des points de pourcentage moins des points de pourcentage en font encore
      (l'operation est stable, et c'est ce qui rend la regle composable) ;
    - toute autre unite se soustrait a elle-meme : des barils moins des barils
      font des barils ;
    - unite inconnue : on le DIT, on ne la suppose pas.
    """
    if unit is None or not str(unit).strip():
        return UNKNOWN_UNIT
    u = str(unit).strip().lower()
    if u in PERCENT_LIKE_UNITS:
        return PERCENTAGE_POINTS
    return u


def is_percent_like(unit: str | None) -> bool:
    """`unit` designe-t-elle un pourcentage ? `percentage_points` : NON.

    C'est la distinction qui rend l'ensemble explicite necessaire — une
    difference de points de pourcentage n'est pas un « pourcentage d'un
    pourcentage », et un test sur la sous-chaine « percent » le dirait.
    """
    return unit is not None and str(unit).strip().lower() in PERCENT_LIKE_UNITS


#: Ce que chaque transformation FRED rend, quelle que soit l'unite de la serie.
#:
#: `None` = la transformation ne change pas l'unite. Les libelles viennent de la
#: documentation FRED du parametre `units`, et `lin` est la serie telle quelle.
FRED_UNITS_RESULT: dict[str, str | None] = {
    "lin": None,
    "chg": "change_in_series_units",
    "ch1": "change_from_year_ago_in_series_units",
    "pch": "percent",
    "pc1": "percent",
    "pca": "percent_per_annum",
    "cch": "percent_per_annum",
    "cca": "percent_per_annum",
    "log": "natural_log_of_series_units",
}


def unit_after_fred_transform(unit: str | None, units: str | None) -> str:
    """L'unite REELLEMENT servie apres la transformation FRED `units`.

    `routes/macro.py` servait l'unite du registre quelle que soit la
    transformation demandee, et portait un commentaire qui le reconnaissait :
    « `units` (transformation FRED) peut changer l'unite servie : `pc1` rend
    des % ». Le commentaire disait vrai, le champ non.

    Une transformation en `chg`/`ch1` rend une DIFFERENCE : son unite passe donc
    par `difference_unit`, et un taux transforme en `chg` sort bien en points de
    pourcentage.
    """
    cle = (units or "lin").strip().lower()
    if cle not in FRED_UNITS_RESULT:
        # Une transformation inconnue ne doit pas faire affirmer une unite : la
        # route refuse deja les valeurs hors liste en 422, donc ce chemin ne
        # sert que de garde.
        return UNKNOWN_UNIT
    resultat = FRED_UNITS_RESULT[cle]
    if resultat is None:
        # `lin` : la serie telle quelle, donc son unite propre.
        return str(unit).strip().lower() if unit else UNKNOWN_UNIT
    if cle in ("chg", "ch1"):
        return difference_unit(unit)
    return resultat
