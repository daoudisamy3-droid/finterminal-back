"""D272 — un taux de change saisi A L'ENVERS entrait sans aucun controle.

`fx_rate_to_eur` est le nombre d'EUROS que vaut UNE unite de la devise. Il
n'etait borne que par `gt=0`, et jamais compare a quoi que ce soit.

Or `/portfolio/fx/eurusd` sert DEUX nombres, et c'est l'ordre qui pique :

    rate        = 1.0715816   (USD par EUR)  <- servi EN PREMIER
    usd_to_eur  = 0.9332...   (EUR par USD)  <- celui qu'il faut

Coller le premier au lieu du second multiplie par **R au carre**, R etant le
taux EUR/USD. C'est une identite, pas une approximation : on divise par 1/R au
lieu de multiplier par 1/R. Mesure du 2026-12-25 :

    EUR/USD = 1,0716  ->  +14,83 %
    EUR/USD = 1,1700  ->  +36,89 %
    EUR/USD = 1,2500  ->  +56,25 %

Et sur la ligne RIO du portefeuille REEL, aux taux enregistres : l'investi
passe de 43,864743 EUR a 59,249499 EUR, soit **+35,07 %**. L'erreur se propage
a l'investi, aux dividendes, au P&L, a la DCA et au XIRR.

**Ce qui rend le controle possible est une mesure, pas une intuition.** Les 17
taux distincts du portefeuille reel tiennent dans [0,846800 ; 0,875300] ; leurs
inverses tiennent dans [1,142465 ; 1,180916]. Les deux bandes **ne se
chevauchent pas**, a 0,267165 l'une de l'autre. Une inversion est donc une
contradiction VERIFIABLE entre le taux saisi et le taux de reference du jour —
le seul type de defaut que la doctrine du depot autorise a trancher.

**Et la limite est nommee, pas contournee : a la parite, R vaut 1/R.** Le
controle ne peut alors PAS distinguer les deux sens, et il le DIT
(`too_close_to_parity_to_judge`) au lieu de deviner. C'est la meme forme que
`ratio_too_small_to_judge` de `previous_close_check`.
"""

from __future__ import annotations

import math

#: Le taux saisi colle au taux de reference du jour.
PLAUSIBLE = "plausible"
#: L'INVERSE du taux saisi colle a la reference, et le taux saisi, non. Refuse.
INVERTED = "inverted"
#: Taux loin de la reference, sans que l'inversion l'explique. Servi, nomme.
FAR_FROM_REFERENCE = "far_from_reference"
#: Pres de la parite, les deux sens se ressemblent : on ne tranche pas.
TOO_CLOSE_TO_PARITY = "too_close_to_parity_to_judge"
#: Aucune reference : l'echappatoire doit survivre a une panne de source.
REFERENCE_UNAVAILABLE = "reference_unavailable"

#: Ecart relatif en deca duquel un taux est tenu pour celui de la reference.
#:
#: 2 % et pas 0,5 % : le taux d'un courtier n'est pas le fixing BCE, et les
#: 17 taux reels du portefeuille viennent deja de trois provenances distinctes
#: (`auto_bce`, `auto_cours`, `auto`). Une tolerance serree refuserait des
#: saisies justes. 2 % et pas 20 % : il faut rester tres en dessous des
#: **26,7 points** qui separent la bande reelle de son inverse, sinon le
#: controle ne verrait plus l'inversion qu'il existe pour voir.
TOLERANCE = 0.02

#: Au-dela de cette distance a 1, les deux sens sont distinguables.
#:
#: Choisi POUR que la parite ne puisse jamais etre jugee a tort : un taux et son
#: inverse sont a plus de 2 x TOLERANCE l'un de l'autre des que |R - 1| depasse
#: ce seuil, donc en deca le controle se tait par construction, pas par
#: prudence.
PARITY_BAND = 0.021


def _fini(x: object) -> bool:
    return (
        not isinstance(x, bool)
        and isinstance(x, (int, float))
        and math.isfinite(x)
        and x > 0
    )


def check_manual_fx_rate(
    rate: object, reference: object
) -> tuple[str, float | None]:
    """(statut, ecart relatif a la reference) pour un taux SAISI A LA MAIN.

    `rate` et `reference` sont tous deux des EUROS PAR UNITE de la devise.
    L'ecart rendu est `rate / reference - 1`, et il est servi : un controle qui
    refuse sans dire de combien oblige a deviner ce qu'il a compare.

    Ne juge JAMAIS un taux automatique : celui-ci EST la reference, et se
    comparer a soi-meme n'apprend rien.
    """
    if not _fini(rate):
        return REFERENCE_UNAVAILABLE, None
    if not _fini(reference):
        # L'echappatoire de la panne de source : `fx_rate_to_eur` existe pour
        # passer outre un fournisseur muet, donc un controle qui exige ce
        # fournisseur fermerait la porte qu'il garde.
        return REFERENCE_UNAVAILABLE, None

    ecart = float(rate) / float(reference) - 1.0
    if abs(ecart) <= TOLERANCE:
        return PLAUSIBLE, ecart
    if abs(float(reference) - 1.0) < PARITY_BAND:
        return TOO_CLOSE_TO_PARITY, ecart
    inverse_ecart = (1.0 / float(rate)) / float(reference) - 1.0
    if abs(inverse_ecart) <= TOLERANCE:
        return INVERTED, ecart
    return FAR_FROM_REFERENCE, ecart


def inversion_message(rate: float, reference: float, devise: str) -> str:
    """Le message du refus — il donne LES DEUX nombres, et le bon en clair.

    Un refus qui dit seulement « taux invalide » laisse l'appelant recoller le
    meme nombre. Celui-ci nomme le sens attendu et sert la valeur a saisir.
    """
    return (
        f"fx_rate_to_eur = {rate!r} semble INVERSE : c'est le nombre d'EUROS "
        f"que vaut 1 {devise}, et non l'inverse. La reference du jour vaut "
        f"{reference!r}, et 1/{rate!r} = {1.0 / rate!r} la rejoint. Saisir "
        f"{1.0 / rate!r}, ou laisser le champ vide pour que le taux soit "
        f"resolu. Un taux inverse multiplie l'investi par le CARRE du taux "
        f"EUR/USD : +35,07 % mesure sur la ligne RIO du portefeuille."
    )
