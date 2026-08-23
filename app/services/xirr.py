"""XIRR — taux de rendement interne des flux de trésorerie, en base annuelle.

Module stdlib pur, sans dépendance, testable hors ligne. Il répond à la seule
question qu'un DCA pose : **combien rapporte l'argent, compte tenu du moment où
il a été versé ?**

## Pourquoi ce chiffre et pas `total_pnl_pct`

`total_pnl_pct` traite un euro versé en mars et un euro versé en août comme
équivalents. XIRR pondère par la durée d'exposition. Mesuré sur les 26
transactions réelles au 2026-08-21 :

| | valeur |
|---|---|
| `total_pnl_pct` servi par `/summary` | **17,33 %** (non annualisé) |
| XIRR annualisé | **47,70 %** |

Un facteur **2,75**. Les deux sont justes ; ils ne mesurent pas la même chose,
et c'est pourquoi le second ne remplace pas le premier dans le payload.

## Pourquoi la bissection stdlib et pas `pyxirr`

La Phase 0 (§3.3) a établi que `pyxirr` s'installe sous les épingles du dépôt
sans en déplacer aucune, et qu'il est préférable en théorie. Elle a aussi
mesuré que la **bissection bornée de ce module donne le même chiffre à 2e-14**.

Trois raisons de rester en stdlib, dans cet ordre :

1. **Zéro épingle, zéro binaire.** `pyxirr` est une extension Rust ; l'ajouter
   à l'image de production pour vingt lignes de calcul est un coût permanent
   contre un gain de vitesse dont personne n'a besoin sur 22 flux.
2. **La décision D5 n'est pas tranchée.** « Unlicense » satisfait-il la grille
   « MIT/Apache/BSD » du §7 ? Une PR ne doit pas trancher à la place de
   Daoudi une question de licence, surtout quand le chantier n'en dépend pas.
3. **Le remplacement reste d'une ligne.** Si `pyxirr` entre un jour, `xirr()`
   devient un appel et la suite de tests de ce module vaut cahier de recette.

## La méthode, et pourquoi pas Newton

Bissection sur `npv(r) = Σ aᵢ / (1+r)^(dᵢ/365)`, bornée à `[-99,99 % ; +10000 %]`,
400 itérations. Newton-Raphson converge plus vite mais **diverge** sur des flux
serrés dans le temps — exactement le cas d'un DCA de six mois, où la dérivée
est petite et le pas envoie la solution hors du domaine. La bissection ne
converge pas vite ; elle converge **toujours**, ce qui est la propriété qu'on
veut sur un chiffre affiché en tête de page.

**`365` et non 365,25.** C'est la convention `ACT/365 Fixed`, celle de
l'`XIRR` d'Excel et de `pyxirr`. Changer de dénominateur changerait le chiffre
de ~0,07 point sans qu'aucun contrat le dise ; le nom de la convention est dans
le payload.

## Ce que ce module ne fait PAS

Il ne décide pas quels flux entrent dans le calcul. C'est le rôle de
`portfolio_service`, qui exclut les `DEPOSIT` — un versement sur le compte
n'est pas un placement, et le compter ferait passer pour un mauvais rendement
de l'argent qui n'a simplement pas encore été investi.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

logger = logging.getLogger(__name__)

DAY_COUNT_CONVENTION = "ACT/365F"
_DAYS_PER_YEAR = 365.0

# Bornes de la bissection. Le bas est ouvert (-100 % rendrait `(1+r)` nul, donc
# une division par zéro à la première période) ; le haut couvre les rendements
# absurdes que produit l'annualisation d'une fenêtre de quelques jours.
_RATE_LOW = -0.9999
_RATE_HIGH = 100.0
_ITERATIONS = 400

# Raisons machine d'un `xirr: null`. Chaînes stables : le front s'en sert pour
# choisir un libellé, et un libellé n'est pas une clé.
REASON_NO_CASH_FLOW = "no_cash_flow"
REASON_NO_SIGN_CHANGE = "no_sign_change"
REASON_SINGLE_DATE = "single_date"
REASON_DID_NOT_CONVERGE = "did_not_converge"
# Posée ici plutôt que dans le service : les raisons d'un `xirr: null` forment
# un ensemble, et l'éparpiller ferait qu'un consommateur devrait lire deux
# fichiers pour connaître les valeurs possibles d'un seul champ.
REASON_NO_VALUATION = "no_valuation"
REASON_FX_UNKNOWN = "fx_unknown"


def npv(rate: float, flows: list[tuple[date, float]]) -> float:
    """Valeur actuelle nette des flux au taux annuel `rate`.

    Le premier flux sert d'origine des temps : la VAN est invariante par
    translation du calendrier, mais pas par changement d'origine si les
    exposants sont calculés depuis une date arbitraire.
    """
    origin = flows[0][0]
    total = 0.0
    for when, amount in flows:
        years = (when - origin).days / _DAYS_PER_YEAR
        total += amount / (1.0 + rate) ** years
    return total


def xirr(flows: list[tuple[date, float]]) -> tuple[float | None, str | None]:
    """Taux annualisé des flux. `(taux, None)` ou `(None, raison)`.

    Les flux sont `(date, montant)` du point de vue de l'investisseur :
    **négatif** pour une sortie de poche (achat), **positif** pour une entrée
    (vente, dividende, valeur finale). Ils n'ont pas besoin d'être triés.

    **Jamais d'exception, jamais de `0.0` par défaut.** Un XIRR indéterminé se
    dit `null` avec sa raison — un `0` affirmerait « rendement nul », ce qui est
    une mesure, pas une absence de mesure.

    Le test `npv(bas) * npv(haut) > 0` n'est pas une optimisation : sans
    changement de signe dans les flux, il n'existe pas de racine, et la
    bissection convergerait vers une borne en la faisant passer pour une
    solution. C'est le cas d'un portefeuille qui n'a fait qu'acheter et dont
    la valeur finale est nulle, ou d'un portefeuille vide.
    """
    if not flows:
        return None, REASON_NO_CASH_FLOW
    ordered = sorted(flows, key=lambda item: item[0])
    if ordered[0][0] == ordered[-1][0]:
        # Tout au même jour : la durée d'exposition est nulle, donc le taux
        # annualisé n'existe pas — ce n'est pas 0 %, c'est indéfini.
        return None, REASON_SINGLE_DATE

    low, high = _RATE_LOW, _RATE_HIGH
    f_low, f_high = npv(low, ordered), npv(high, ordered)
    if f_low * f_high > 0:
        return None, REASON_NO_SIGN_CHANGE

    for _ in range(_ITERATIONS):
        mid = (low + high) / 2.0
        f_mid = npv(mid, ordered)
        if f_low * f_mid <= 0:
            high, f_high = mid, f_mid
        else:
            low, f_low = mid, f_mid

    rate = (low + high) / 2.0
    residual = npv(rate, ordered)
    scale = sum(abs(amount) for _, amount in ordered) or 1.0
    if abs(residual) / scale > 1e-6:
        # Filet de sécurité, jamais déclenché sur les jeux mesurés : la
        # bissection garantit la convergence dès qu'il y a changement de signe.
        # Il existe pour que « non convergé » soit une réponse possible plutôt
        # qu'un chiffre faux servi en silence.
        logger.warning("XIRR non convergé : résidu %.3e sur %.2f", residual, scale)
        return None, REASON_DID_NOT_CONVERGE
    return rate, None


# Sous cette fenêtre, l'annualisation extrapole plus qu'elle ne mesure : le
# payload lève `xirr_horizon_warning`. Un an, parce que c'est exactement la
# durée que l'annualisation prétend couvrir — en dessous, le taux servi n'a
# jamais été observé, il a été déduit.
HORIZON_WARNING_BELOW_DAYS = 365


def build_payload(
    flows: list[tuple[date, float]],
    *,
    valuation_date: date,
    amounts_without_net_cash_flow: int | None = None,
) -> dict[str, Any]:
    """Bloc `xirr` complet, prêt à poser dans `/summary`.

    **La fenêtre est servie avec le taux, et ce n'est pas décoratif.** Sur
    **171 jours**, l'annualisation extrapole moins d'un demi-exercice sur douze
    mois : elle amplifie mécaniquement. Un `xirr` de 47,70 % servi seul serait
    un chiffre spectaculaire et fragile ; servi avec `window_days: 171`,
    `xirr_annualized`, `xirr_horizon_warning` et son caveat, il reste juste et
    se lit pour ce qu'il est.

    **`xirr_window_days` EST le nombre de jours** — il n'y a pas de second
    champ `days`. Deux noms pour un même nombre finissent par diverger le jour
    où l'un des deux change de règle, et un XIRR n'expose que son taux : rien
    ne signalerait l'écart.

    **`valuation_date` est la date des PRIX, jamais celle du calendrier.**
    C'est l'appelant qui la fournit, et c'est le seul point du calcul où une
    erreur ne se voit pas : les flux sont datés par la base, la valeur
    terminale par le marché, mais rien dans `flows` ne dit de QUAND vient le
    dernier montant. Passer `date.today()` allonge la fenêtre à chaque minuit
    sans qu'aucun prix bouge, donc **fait baisser le taux annualisé d'un
    portefeuille immobile** — mesuré −0,89 point sur un week-end, −2,97 sur une
    semaine fermée (§8). Le taux doit être fonction des prix servis et d'eux
    seuls, sans quoi deux lectures d'un même écran donnent deux chiffres.

    `amounts_without_net_cash_flow` est fourni par l'appelant, seul à savoir
    d'où viennent ses flux : il compte les ordres dont `net_cash_flow` est
    absent, donc **combien de montants ont été reconstruits** depuis
    `quantity × unit_price ± frais` faute de relevé. Il vaut `0` depuis que la
    garde de `#75` exige la colonne à la saisie, et c'est ce `0` qui dit que le
    taux servi est adossé aux montants réellement débités. Il a d'abord mesuré
    le défaut inverse — la colonne manquait sur quatre ordres et le calcul ne
    pouvait que reconstruire ; le compteur est resté quand le défaut a été
    comblé, parce que la question qu'il tranche, elle, ne se ferme jamais.

    Le compteur jumeau « combien ont été reconstruits » a été retiré au §8 : à
    l'époque il valait toujours le nombre d'ordres, la reconstruction étant
    systématique par politique — un champ qui ne peut prendre qu'une valeur
    n'informe de rien. Celui qui reste porte désormais exactement ce sens, et
    peut prendre toutes ses valeurs.
    """
    rate, reason = xirr(flows)
    ordered = sorted(flows, key=lambda item: item[0]) if flows else []
    first = ordered[0][0].isoformat() if ordered else None
    window = (valuation_date - ordered[0][0]).days if ordered else None
    return {
        "xirr": rate,
        "xirr_unavailable_reason": reason,
        "xirr_window_days": window,
        "xirr_first_cash_flow": first,
        "xirr_cash_flows": len(ordered),
        "xirr_valuation_date": valuation_date.isoformat(),
        "xirr_day_count": DAY_COUNT_CONVENTION,
        # Constante `True`, et elle n'est pas décorative : elle dit qu'un
        # `xirr` de 0,477 se lit « 47,7 % PAR AN » et non « 47,7 % sur la
        # période ». Sur 171 jours, la seconde lecture serait fausse de 2,8x.
        "xirr_annualized": True,
        "xirr_horizon_warning": (
            window is not None and window < HORIZON_WARNING_BELOW_DAYS
        ),
        "xirr_horizon_warning_below_days": HORIZON_WARNING_BELOW_DAYS,
        "xirr_amounts_without_net_cash_flow": amounts_without_net_cash_flow,
        "xirr_annualisation_caveat": (
            "Taux ANNUALISÉ à partir d'une fenêtre de "
            f"{window if window is not None else '?'} jours : l'annualisation "
            "extrapole et amplifie d'autant plus que la fenêtre est courte. À "
            "lire avec `xirr_window_days`, jamais seul. Les versements "
            "(DEPOSIT) sont exclus des flux : un versement sur le compte n'est "
            "pas un placement."
        ),
    }
