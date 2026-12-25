"""D269 — une saisie ou « 1 » peut vouloir dire 1 % ou 100 %.

Deux conventions cohabitent dans le depot, et c'est ce qui rend l'ambiguite
reelle plutot que theorique :

- **en FRACTION** (`/dcf`, `/cost-of-capital`) : 0,02 vaut 2 %. Une saisie de
  « 1 » pour 1 % y devient **100 %** ;
- **en POURCENT** (le seuil d'un pari du comite) : 15 vaut 15 %. Une saisie de
  « 0,15 » pour 15 % y devient **0,15 %**.

Les deux fautes sont symetriques et aucune ne declenche d'erreur.

MESURE DU 2026-12-25, EN PRODUCTION, et elle se verifie dans le payload servi
lui-meme. `ticker_dcf("EOG", revenue_growth=1)` — la saisie de quelqu'un qui
voulait 1 % — rend **HTTP 200** :

    dcf_fcff.scenarios.central.value_per_share  =  94 424,36 USD
    dcf_fcff.scenarios.central.price            =     147,72 USD
    dcf_fcff.scenarios.central.margin_of_safety_pct = 63 821,17 %

Soit une valeur **639 fois** le cours, servie sans un seul drapeau. Le champ
`overridden_by_caller: ["revenue_growth"]` dit bien que l'appelant a impose la
valeur — il ne dit pas qu'elle est absurde.

**Ce module ne corrige aucune valeur.** Il dit quand une saisie ne peut pas
etre tranchee, et le refus nomme LES DEUX LECTURES pour que l'appelant choisisse
— la forme de `fx_sanity` (D272), appliquee a une autre ambiguite d'unite.
"""

from __future__ import annotations

import math

#: La saisie est sans ambiguite dans sa convention.
PLAUSIBLE = "plausible"
#: La saisie se lit aussi bien dans l'autre convention : indecidable.
AMBIGUOUS = "ambiguous_fraction_or_percent"
#: La valeur n'est pas un nombre utilisable (None, NaN, infini).
NOT_A_NUMBER = "not_a_number"

#: Au-dela de 50 % en FRACTION, la lecture « pourcent » devient aussi probable.
#:
#: Le seuil vient de la borne de la route elle-meme : `/dcf` plafonne ses
#: croissances et marges a 1,0, donc la bande douteuse est [0,5 ; 1,0]. En
#: dessous de 0,5 une fraction se lit sans hesitation (0,02 n'est pas 2).
FRACTION_AMBIGUITY_THRESHOLD = 0.5

#: Sous 1 % en POURCENT, la lecture « fraction » devient aussi probable.
#:
#: Le seuil du comite est un rendement total EN POURCENT. « 0,15 » s'y lit
#: 0,15 %, un seuil qu'un rendement franchit presque surement — donc une
#: affirmation decidee d'avance, exactement ce que la garde voisine
#: (`threshold <= -100`) refuse deja pour l'autre borne.
PERCENT_AMBIGUITY_THRESHOLD = 1.0


def _fini(x: object) -> bool:
    if x is None or isinstance(x, bool) or not isinstance(x, (int, float)):
        return False
    return math.isfinite(float(x))


def check_fraction(value: object) -> str:
    """Une saisie attendue EN FRACTION est-elle lisible sans ambiguite ?

    Zero est toujours lisible : 0 % et 0,00 sont le meme nombre, donc la faute
    de convention n'y change rien. C'est la seule valeur de la bande qui
    echappe au doute, et elle y echappe par arithmetique, pas par indulgence.
    """
    if not _fini(value):
        return NOT_A_NUMBER
    if abs(float(value)) >= FRACTION_AMBIGUITY_THRESHOLD:
        return AMBIGUOUS
    return PLAUSIBLE


def check_percent(value: object) -> str:
    """Une saisie attendue EN POURCENT est-elle lisible sans ambiguite ?

    Zero echappe au doute pour la meme raison qu'en fraction.
    """
    if not _fini(value):
        return NOT_A_NUMBER
    v = abs(float(value))
    if v == 0.0:
        return PLAUSIBLE
    if v < PERCENT_AMBIGUITY_THRESHOLD:
        return AMBIGUOUS
    return PLAUSIBLE


def fraction_message(name: str, value: float) -> str:
    """Le refus, avec LES DEUX lectures et ce qu'il faut retaper pour chacune.

    Un refus qui dit seulement « valeur hors bornes » laisse l'appelant deviner
    laquelle des deux il voulait — et il retapera la meme.
    """
    v = float(value)
    return (
        f"{name} = {v:g} : saisie ambigue, refusee. Ce paramètre est en "
        f"FRACTION — 0.02 vaut 2 %. Lue ainsi, votre valeur vaut "
        f"{v * 100:g} % par an sur toute la période explicite. Si vous vouliez "
        f"{v:g} %, saisissez {v / 100:g}. Si vous vouliez réellement "
        f"{v * 100:g} %, ce taux n'est pas exprimable sur cette route : mesuré "
        f"le 2026-12-25, une croissance de 100 % imposée à /dcf sert EOG à "
        f"94 424 $ par action contre un cours de 148 $, soit une marge de "
        f"sécurité de 63 821 %, en HTTP 200 et sans aucun drapeau."
    )


def percent_message(name: str, value: float) -> str:
    """Le meme refus, dans l'autre convention."""
    v = float(value)
    return (
        f"{name} = {v:g} : saisie ambigue, refusee. Ce champ est en POURCENT — "
        f"15 vaut 15 %. Lue ainsi, votre valeur vaut {v:g} %, un seuil qu'un "
        f"rendement total franchit presque sûrement, donc une affirmation "
        f"décidée d'avance. Si vous vouliez {v * 100:g} %, saisissez "
        f"{v * 100:g}."
    )
