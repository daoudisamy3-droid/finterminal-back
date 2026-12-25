"""MIRR — taux de rendement interne MODIFIÉ, en base annuelle.

Module stdlib pur, sans dépendance, testable hors ligne. Il répond à une
question que le XIRR ne pose pas : **combien rapporte l'argent si l'on DÉCLARE
ce que deviennent les flux, au lieu de laisser le calcul le supposer ?**

## Les deux hypothèses, et pourquoi il en faut DEUX

Le XIRR escompte TOUS les flux au taux qu'il cherche. C'est sa force (aucune
hypothèse à poser) et sa limite (il suppose implicitement que chaque euro
encaissé est replacé au taux du portefeuille lui-même, et que chaque euro sorti
coûtait ce même taux). Le MIRR remplace cette supposition par deux taux
NOMMÉS :

- le **taux de financement**, appliqué aux flux NÉGATIFS (les achats), ramenés
  en valeur actuelle à la date du premier flux ;
- le **taux de réinvestissement**, appliqué aux flux POSITIFS (ventes,
  dividendes, valeur terminale), portés en valeur future à la date de
  valorisation.

    MIRR = (VF des flux positifs / −VA des flux négatifs)^(1/n) − 1

où `n` est la durée en années ACT/365F entre le premier flux et la
valorisation.

## L'identité qui VÉRIFIE le module, et qui dit ce que l'écart mesure

Quand les deux taux valent le XIRR lui-même, **le MIRR vaut exactement le
XIRR** — mesuré à 1,2e-16 sur le portefeuille réel (`docs/phase0/portfolio-mirr.md`
§4). Ce n'est pas une coïncidence : c'est la définition du TRI. Deux
conséquences, et la seconde est la seule lecture honnête du chiffre servi :

1. **C'est le test du module.** Aucune valeur de référence à maintenir : la
   propriété se vérifie sur n'importe quel jeu de flux.
2. **L'écart MIRR − XIRR mesure la distance entre les taux DÉCLARÉS et le taux
   interne du portefeuille, et RIEN d'autre.** Il ne mesure aucune qualité de
   gestion, ne classe pas les deux mesures, et ne devient pas un signal.

## Ce que la mesure donne sur le portefeuille réel

Au 2026-10-09, sous l'€STR moyen de la fenêtre (**2,09 %** par an, du
2026-03-03 au 2026-10-08) posé comme taux de financement ET de
réinvestissement : MIRR **13,05 %** contre un XIRR de **32,26 %**, sur 24 flux
et une fenêtre de 220 jours. L'écart tient entièrement à l'hypothèse — il
s'annule quand les deux taux valent le XIRR — et il ne qualifie aucune
gestion. Le mot qu'on serait tenté d'écrire ici est précisément celui que les
textes servis de ce lot s'interdisent, et un test l'en empêche.
Toutes ces mesures sont dans `docs/phase0/portfolio-mirr.md`, rejouables par
`python -m scripts.measure_mirr`.

## Ce que ce module ne fait PAS

Il ne décide pas quels flux entrent dans le calcul, ni quelle est la valeur
terminale, ni quels taux poser. L'appelant les lit là où ils sont déjà
décidés — `typed_portfolio_cash_flows` pour les flux, `/portfolio/summary` pour
la valeur terminale et la date de valorisation, `risk_free` pour l'€STR. Une
seconde dérivation des flux divergerait un jour sans rien casser.

Il ne sert **jamais `0.0` par défaut** : un MIRR indéterminé se dit `null` avec
sa raison, comme le XIRR et comme les ratios de risque.
"""

from __future__ import annotations

import logging
import math

from datetime import date
from typing import Any

from app.services.xirr import (
    DAY_COUNT_CONVENTION,
    HORIZON_WARNING_BELOW_DAYS,
)

logger = logging.getLogger(__name__)

_DAYS_PER_YEAR = 365.0

# Raisons machine d'un `mirr: null`. Chaînes stables : le front s'en sert pour
# choisir un libellé, et un libellé n'est pas une clé. Elles sont DISJOINTES —
# confondre « aucun achat » et « aucune rentrée » enverrait chercher le défaut
# du mauvais côté du calcul, la leçon du `reason` de FINRA.
REASON_NO_CASH_FLOW = "no_cash_flow"
REASON_NO_NEGATIVE_FLOW = "no_negative_cash_flow"
REASON_NO_POSITIVE_FLOW = "no_positive_cash_flow"
REASON_SINGLE_DATE = "single_date"
REASON_NO_VALUATION = "no_valuation"
REASON_RATE_UNAVAILABLE = "assumption_rate_unavailable"
REASON_NON_POSITIVE_BASE = "non_positive_base"
# Le XIRR est indisponible, donc la valeur terminale et la date de
# valorisation qu'il a utilisées le sont aussi : le MIRR ne les refabrique pas.
REASON_MONEY_WEIGHTED_UNAVAILABLE = "money_weighted_unavailable"


# ---------------------------------------------------------------------------
# L'hypothèse de taux — SOURCÉE, DATÉE, et elle se rafraîchit toute seule
# ---------------------------------------------------------------------------

# POURQUOI L'€STR ET PAS UNE CONSTANTE DATÉE : contrairement à la prime de
# risque Damodaran de `dcf.py` — un classeur mensuel figé en constante, avec son
# `age_days`, son seuil de péremption et sa procédure de mise à jour — l'€STR
# est DÉJÀ dans ce payload, lu à la BCE à chaque appel pour le taux sans risque.
# Le réutiliser coûte ZÉRO appel réseau de plus, ne crée AUCUNE quatrième
# autorité à joindre, et son âge se mesure sans que personne ait à s'en
# souvenir : il vaut `as_of − risk_free.last_date`, soit 1 jour sur la mesure
# du 2026-10-09.
#
# Une constante figée aurait été le mauvais choix ici pour une raison mesurable
# et non pour une préférence : le taux servi est une MOYENNE sur la fenêtre du
# portefeuille, donc il change à chaque séance que la fenêtre gagne. Le figer
# aurait servi la moyenne d'une autre fenêtre que celle du calcul.
#: Base de calcul de l'€STR tel que la BCE le publie : intérêts simples sur une
#: année de 360 jours. CE N'EST PAS un taux annuel effectif.
ESTR_DAY_COUNT_DAYS = 360.0


def effective_annual_from_act360(simple_act360_rate: float) -> float:
    """Un taux ACT/360 SIMPLE converti en taux annuel EFFECTIF ACT/365F.

    D267. L'€STR est un taux au jour le jour publié en ACT/360 : chaque jour
    accroît la position de `r / 360`. Le MIRR, lui, escompte et capitalise en
    **ACT/365F** (`_DAYS_PER_YEAR = 365`) et attend donc un taux annuel
    **effectif**. Prendre la moyenne de l'€STR telle quelle revient à mélanger
    deux conventions dans un même quotient.

    Mesuré sur la production le 2026-12-25 : l'€STR moyen servi vaut
    **2,184890 %** et son équivalent effectif **2,239885 %**, soit **5,500 pb**
    d'écart ; le MIRR passe de **11,5260347428 %** à **11,5577523599 %**, soit
    **3,172 pb**. L'écart croît avec le niveau du taux — 3,2 pb à 1,5 %,
    13,9 pb à 4 %.

    Et la contradiction était ÉCRITE DANS LE PAYLOAD : la même réponse sert
    `risk_free.day_count: "ACT/360"` et `mirr_day_count: "ACT/365F"`, la
    seconde consommant le taux de la première sans le convertir. Le bloc
    d'hypothèses allait jusqu'à dire « €STR capitalisé par jour calendaire en
    ACT/360 » — ce que le Sharpe fait bel et bien (`portfolio_performance.py`,
    `growth *= 1 + rate / 100 / 360`), et que le MIRR ne faisait pas.

    `expm1`/`log1p` et non `(1 + r/360) ** 365 - 1` : aux taux proches de zéro,
    la seconde forme perd des chiffres significatifs dans la soustraction. À
    taux nul la fonction rend exactement 0,0, et un taux négatif reste négatif.
    """
    return math.expm1(365.0 * math.log1p(simple_act360_rate / ESTR_DAY_COUNT_DAYS))


ESTR_ASSUMPTION: dict[str, Any] = {
    "series": "EST.B.EU000A2X2A25.WT",
    "name": "€STR",
    "author": "Banque centrale européenne (BCE)",
    "source": "ECB",
    "day_count": "ACT/360",
    "method": (
        "taux à court terme en euros (€STR) : moyenne des taux de la fenêtre du "
        "portefeuille, telle qu'elle est servie dans `risk_free.mean_annual_pct` "
        "du même payload. Lue à la BCE à chaque appel, jamais figée en "
        "constante — son âge vaut `as_of` moins `risk_free.last_date`. Ce taux "
        "est publié en ACT/360 SIMPLE ; le MIRR capitalise en ACT/365F, donc il "
        "est converti en taux annuel EFFECTIF avant d'entrer dans le calcul "
        "(`effective_annual_from_act360`). Le taux SERVI dans "
        "`mean_annual_pct` reste celui de la BCE, non converti ; le taux "
        "effectivement employé est `mirr_finance_rate` et "
        "`mirr_reinvestment_rate`."
    ),
    "reference_url": "https://data.ecb.europa.eu/data/datasets/EST/EST.B.EU000A2X2A25.WT",
    "measurement_doc": "docs/phase0/portfolio-mirr.md",
}

# Bornes de surcharge des deux taux par l'appelant. Larges à dessein : ce n'est
# pas à nous de dire quel taux de financement ou de réinvestissement est
# raisonnable, seulement de refuser ce qui n'est pas un taux. La borne basse
# est strictement au-dessus de −100 % : à −1 exactement, `(1 + r)` est nul et
# la mise en valeur actuelle divise par zéro.
RATE_MIN = -0.99
RATE_MAX = 1.0


def mirr(
    flows: list[tuple[date, float]],
    *,
    finance_rate: float,
    reinvestment_rate: float,
    valuation_date: date,
) -> tuple[float | None, str | None]:
    """Taux annualisé modifié des flux. `(taux, None)` ou `(None, raison)`.

    Les flux sont `(date, montant)` du point de vue de l'investisseur :
    **négatif** pour une sortie de poche (achat), **positif** pour une entrée
    (vente, dividende, valeur terminale). Ils n'ont pas besoin d'être triés.

    **Jamais d'exception, jamais de `0.0` par défaut.** Le MIRR exige au moins
    un flux négatif ET un flux positif — sans sortie il n'y a rien à financer,
    sans rentrée il n'y a rien à réinvestir — et une durée non nulle. Chacun de
    ces trois refus porte sa propre raison, parce qu'ils se corrigent
    différemment.

    Aucune racine à chercher, donc aucune bissection et aucun risque de non
    convergence : contrairement au XIRR, le MIRR est une FORMULE FERMÉE. C'est
    la seule chose qu'il a de plus simple que lui.
    """
    if not flows:
        return None, REASON_NO_CASH_FLOW
    positives = [(when, amount) for when, amount in flows if amount > 0.0]
    negatives = [(when, amount) for when, amount in flows if amount < 0.0]
    if not negatives:
        return None, REASON_NO_NEGATIVE_FLOW
    if not positives:
        return None, REASON_NO_POSITIVE_FLOW

    origin = min(when for when, _ in flows)
    years = (valuation_date - origin).days / _DAYS_PER_YEAR
    if years <= 0:
        # Tout au même jour, ou valorisation antérieure au premier flux : la
        # durée d'exposition est nulle ou négative, donc le taux annualisé
        # n'existe pas — ce n'est pas 0 %, c'est indéfini.
        return None, REASON_SINGLE_DATE

    future_value = sum(
        amount * (1.0 + reinvestment_rate) ** ((valuation_date - when).days / _DAYS_PER_YEAR)
        for when, amount in positives
    )
    present_value = -sum(
        amount / (1.0 + finance_rate) ** ((when - origin).days / _DAYS_PER_YEAR)
        for when, amount in negatives
    )
    if future_value <= 0.0 or present_value <= 0.0:
        # Atteignable avec un taux de réinvestissement très négatif, ou des
        # flux positifs postérieurs à la valorisation escomptés sous zéro. Une
        # puissance fractionnaire d'un rapport négatif n'est pas un réel : le
        # refus se nomme plutôt que de lever.
        logger.warning("MIRR : base non positive (VF %.4f, VA %.4f)", future_value, present_value)
        return None, REASON_NON_POSITIVE_BASE
    return (future_value / present_value) ** (1.0 / years) - 1.0, None


def build_payload(
    flows: list[tuple[date, float]],
    *,
    valuation_date: date,
    finance_rate: float | None,
    reinvestment_rate: float | None,
    finance_rate_overridden: bool = False,
    reinvestment_rate_overridden: bool = False,
    reference_rate: float | None = None,
    # D267 : le taux tel que la BCE le SERT, en ACT/360 simple — distinct de
    # `reference_rate`, qui est son équivalent annuel EFFECTIF, le seul qui
    # entre dans le quotient. L'hypothèse déclare le premier, parce que c'est
    # lui que `risk_free.mean_annual_pct` sert dans le même payload : annoncer
    # le converti sous le nom de l'€STR le ferait mentir sur sa source. Laissé
    # à `None`, l'hypothèse retombe sur `reference_rate` — le comportement
    # d'avant, pour un appelant qui ne convertit pas.
    reference_rate_as_published: float | None = None,
    reference_first_date: str | None = None,
    reference_last_date: str | None = None,
    xirr: float | None = None,
) -> dict[str, Any]:
    """Bloc `mirr_*`, prêt à poser à côté du `xirr_*` de `money_weighted`.

    **Le seuil d'horizon n'est pas recopié, il est IMPORTÉ.** `mirr_window_days`
    et `mirr_horizon_warning` sortent de la même constante
    `HORIZON_WARNING_BELOW_DAYS` que le XIRR : deux seuils nommés pareil et
    écrits deux fois finissent par diverger le jour où l'un change, et rien
    dans le payload ne signalerait que deux mesures de la même fenêtre
    n'avertissent plus ensemble.

    **L'exposant `1/n` AMPLIFIE sous un an**, et c'est pourquoi
    l'avertissement d'horizon porte autant ici que sur le XIRR : à `n = 0,60`
    année, `1/n = 1,66`. Le taux servi n'a jamais été observé sur douze mois,
    il a été déduit d'une fenêtre plus courte.

    `mirr_vs_xirr_pp` est servi pour que l'écart ne se refasse pas à la main, et
    il est accompagné de la phrase qui dit ce qu'il mesure — la distance entre
    les taux déclarés et le taux interne, jamais une qualité de gestion.
    """
    ordered = sorted(flows, key=lambda item: item[0]) if flows else []
    first = ordered[0][0] if ordered else None
    window = (valuation_date - first).days if first is not None else None

    if finance_rate is None or reinvestment_rate is None:
        value: float | None = None
        reason: str | None = REASON_RATE_UNAVAILABLE
    else:
        value, reason = mirr(
            ordered,
            finance_rate=finance_rate,
            reinvestment_rate=reinvestment_rate,
            valuation_date=valuation_date,
        )

    payload: dict[str, Any] = {
        "mirr": value,
        "mirr_unavailable_reason": reason,
        "mirr_window_days": window,
        "mirr_first_cash_flow": first.isoformat() if first is not None else None,
        "mirr_cash_flows": len(ordered),
        "mirr_valuation_date": valuation_date.isoformat(),
        "mirr_day_count": DAY_COUNT_CONVENTION,
        # Constante `True`, et elle n'est pas décorative : elle dit qu'un
        # `mirr` de 0,1305 se lit « 13,05 % PAR AN » et non « 13,05 % sur la
        # période ».
        "mirr_annualized": True,
        "mirr_horizon_warning": (
            window is not None and window < HORIZON_WARNING_BELOW_DAYS
        ),
        "mirr_horizon_warning_below_days": HORIZON_WARNING_BELOW_DAYS,
        "mirr_finance_rate": finance_rate,
        "mirr_finance_rate_source": "caller" if finance_rate_overridden else "estr",
        "mirr_finance_rate_overridden": finance_rate_overridden,
        "mirr_reinvestment_rate": reinvestment_rate,
        "mirr_reinvestment_rate_source": (
            "caller" if reinvestment_rate_overridden else "estr"
        ),
        "mirr_reinvestment_rate_overridden": reinvestment_rate_overridden,
        "mirr_rate_assumption": {
            **ESTR_ASSUMPTION,
            "mean_annual_pct": (
                (reference_rate_as_published if reference_rate_as_published is not None
                 else reference_rate) * 100
                if (reference_rate_as_published is not None or reference_rate is not None)
                else None
            ),
            "first_date": reference_first_date,
            "last_date": reference_last_date,
            "age_days": (
                (valuation_date - date.fromisoformat(reference_last_date)).days
                if reference_last_date
                else None
            ),
        },
        # Tiret ASCII et non U+2212 : cette chaîne est une FORMULE, donc
        # rendue en police à chasse fixe, et cette police n'a pas de glyphe
        # pour le moins mathématique. Même règle que `method.formula`.
        "mirr_formula": (
            "mirr = (VF(flux positifs au taux de reinvestissement) / "
            "-VA(flux negatifs au taux de financement))^(1/n) - 1, "
            "n en annees ACT/365F"
        ),
    }

    gap = None if (value is None or xirr is None) else (value - xirr) * 100
    payload["mirr_vs_xirr_pp"] = gap
    payload["mirr_vs_xirr_note"] = (
        "Le MIRR est pondéré par l'ARGENT comme le XIRR, mais sous une "
        "hypothèse de réinvestissement EXPLICITE, là où le XIRR escompte tous "
        "les flux au taux qu'il cherche. Quand les deux taux posés valent le "
        "XIRR, le MIRR vaut le XIRR : l'écart servi dans `mirr_vs_xirr_pp` "
        "mesure donc la distance entre les taux DÉCLARÉS et le taux interne du "
        "portefeuille, et rien d'autre. Un taux de réinvestissement plus bas "
        "que le taux interne donne mécaniquement un MIRR plus bas que le XIRR. "
        "Les trois mesures du payload ne se réconcilient pas et ne se classent "
        "pas : le TWR pondère le TEMPS, le XIRR et le MIRR l'ARGENT, le MIRR "
        "seul déclare ce que deviennent les flux. Mesures détaillées dans "
        "docs/phase0/portfolio-mirr.md."
    )
    return payload
