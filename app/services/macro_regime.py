"""Régime macro — l'axe stress, en probabilités FILTRÉES (lot 10a).

`CLAUDE.md` n'est pas versionné : les décisions de ce module sont dans
`docs/phase0/regime-macro.md`, ses mesures dans
`docs/phase0/regime-macro-mesure.md` (rejouables par
`python -m scripts.measure_regime_macro`).

MESURE, jamais un verdict. Le module rend une probabilité, le régime qu'elle
désigne au seuil de l'estimateur, et la base de lecture. Il ne dit pas
« marché tendu », il ne classe pas, et il ne compare pas deux dates pour en
tirer une tendance.

QUATRE DÉCISIONS QUE LA MESURE A IMPOSÉES
-----------------------------------------

**1. Les probabilités servies sont les FILTRÉES, et le payload le dit.** Les
lissées utilisent tout l'échantillon, donc elles voient le futur. Mesuré le
2026-11-09 : lire les lissées plutôt que les filtrées **réétiquette 68 dates sur
2 913 (2,33 %)** sur `NFCI` et **88 sur 1 292 (6,81 %)** sur `INDPRO`, avec des
écarts de probabilité jusqu'à **0,8694**. Une même date est « calme à 90 % » en
lissé et tendue en filtré, et les deux courbes se ressemblent — seules 68 à 88
dates basculent. Un backtest bâti sur les lissées mesure une stratégie qui
connaît la suite. `probability_basis` porte donc `filtered`, et **une seule base
pour toute la série** : servir les lissées pour la dernière date, où les deux
coïncident par construction, ferait une courbe dont le passé et le présent ne se
mesurent pas pareil.

**2. Le seuil est 0,5, et ce n'est PAS un choix maison.** C'est la convention de
l'estimateur : la probabilité marginale du régime franchit la moitié ou non.
Tout autre seuil serait un arbitrage, et l'arbitrage des seuils des autres axes
est posé en ticket (`#204`) au lieu d'être tranché dans le code.

**3. Le régime 1 est celui de VARIANCE la plus haute, nommé et non deviné.**
`MarkovRegression` numérote ses régimes dans l'ordre où l'optimiseur les trouve :
rien ne garantit que le régime 1 soit le régime agité. On lit donc les variances
estimées et on nomme le régime par la plus grande — sinon l'étiquette changerait
de sens d'un ajustement à l'autre, sans qu'aucun test ne casse.

**4. Un ajustement qui ne converge pas ne rend RIEN.** `null` avec sa raison,
jamais une probabilité tirée d'un optimiseur qui n'a pas convergé.

**5. Vérifié sur la série RÉELLE, pas seulement sur des tests** — `NFCI`,
2 913 observations, 1971-01-08 → 2026-10-30, ajustement convergé, variances
estimées **0,0463** et **1,2754** (rapport 27), régime agité correctement
identifié comme l'indice de la plus grande. Les épisodes connus sortent où on
les attend : **2008-09-19 p = 1,0000** (NFCI +1,52), **2008-10-10 p = 1,0000**
(+2,33), **2009-03-06 p = 1,0000** (+2,15). Le début de série n'est pas un
artefact de démarrage : janvier 1971 sort à 1,0000 avec un NFCI de **+0,605 à
+0,803** contre une médiane globale de **−0,385** — les conditions y étaient
réellement tendues, au sortir de la récession de 1970.

**ET LA LIMITE QUI VA AVEC, mesurée : une probabilité filtrée est EN RETARD.**
Le 2020-03-20, au plus fort du choc, elle vaut **0,2923** — donc « calme » — et
elle ne passe à **0,9998** que le **2020-04-03**, deux semaines plus tard. C'est
le prix exact de la décision 1 : ne pas voir le futur signifie attendre que
l'évidence s'accumule. Les lissées, elles, auraient étiqueté mars 2020 tout de
suite — en lisant avril. **Ce retard n'est donc pas un défaut à corriger, c'est
la propriété qu'on a achetée**, et elle est écrite ici pour que personne ne la
« répare » en basculant sur les lissées.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np

#: La base de lecture servie. Voir la décision 1.
PROBABILITY_BASIS = "filtered"

#: Le seuil d'étiquetage : la convention de l'estimateur, pas un choix maison.
REGIME_THRESHOLD = 0.5

#: En dessous, un Markov à deux régimes n'a pas de quoi les distinguer. Mesuré
#: sur les deux séries du panel : 1 292 et 2 913 observations, convergence dans
#: les deux cas ; ce plancher est volontairement très en dessous.
MIN_OBSERVATIONS = 120

REASON_INSUFFICIENT = "insufficient_observations"
REASON_NO_CONVERGENCE = "fit_did_not_converge"
REASON_FIT_FAILED = "fit_failed"

CALM = "calm"
STRESSED = "stressed"


def _usable(rows: Sequence[tuple[str, float]]) -> list[tuple[str, float]]:
    return [
        (d, float(v))
        for d, v in rows
        if isinstance(v, (int, float)) and not math.isnan(float(v))
    ]


def stress_regime(rows: Sequence[tuple[str, float]]) -> dict[str, Any]:
    """Le régime de stress de la dernière observation, et la série filtrée.

    `rows` est la série `(date ISO, valeur)`, la plus ancienne d'abord — un
    indice de conditions financières servi en NIVEAU, tel que `NFCI` le publie.
    Fonction pure au sens des I/O : elle ne va rien chercher, elle ajuste.

    Le payload ne porte **aucun** mot de verdict : `regime` vaut `calm` ou
    `stressed`, qui nomment les deux états du modèle, et la probabilité est
    servie à côté pour que l'appelant juge lui-même.
    """
    usable = _usable(rows)
    out: dict[str, Any] = {
        "probability_basis": PROBABILITY_BASIS,
        "threshold": REGIME_THRESHOLD,
        "observations": len(usable),
        "first_observation": usable[0][0] if usable else None,
        "last_observation": usable[-1][0] if usable else None,
        "stress_probability": None,
        "regime": None,
        "stressed_regime_index": None,
        "variances": None,
        "converged": None,
        "unavailable_reason": None,
        "series": [],
    }
    if len(usable) < MIN_OBSERVATIONS:
        out["unavailable_reason"] = REASON_INSUFFICIENT
        return out

    values = np.asarray([v for _, v in usable], dtype=float)
    try:
        from statsmodels.tsa.regime_switching.markov_regression import (
            MarkovRegression,
        )

        res = MarkovRegression(
            values, k_regimes=2, trend="c", switching_variance=True
        ).fit(disp=False, maxiter=200)
    except Exception as exc:  # noqa: BLE001 — un ajustement raté est un fait
        out["unavailable_reason"] = REASON_FIT_FAILED
        out["fit_error"] = f"{type(exc).__name__}: {exc}"[:200]
        return out

    converged = bool(res.mle_retvals.get("converged", False))
    out["converged"] = converged
    if not converged:
        # Décision 4 : pas de probabilité tirée d'un optimiseur qui a renoncé.
        out["unavailable_reason"] = REASON_NO_CONVERGENCE
        return out

    # Décision 3 : le régime agité est celui de la plus grande variance, lu et
    # non supposé — l'optimiseur numérote dans l'ordre où il trouve.
    # `res.params` est un TABLEAU quand on ajuste sur un numpy nu : il n'est
    # indexable par nom que si l'entrée portait un index pandas. On lit donc les
    # noms de paramètres du modèle et on y cherche les variances — explicite, et
    # insensible à l'ordre dans lequel statsmodels les range.
    names = list(res.model.param_names)
    params = np.asarray(res.params, dtype=float)
    variances = [
        float(params[names.index(f"sigma2[{k}]")])
        for k in (0, 1)
        if f"sigma2[{k}]" in names
    ]
    if len(variances) != 2:
        out["unavailable_reason"] = REASON_FIT_FAILED
        out["fit_error"] = f"variances introuvables dans {names}"[:200]
        return out
    stressed_index = int(np.argmax(variances))
    filtered = np.asarray(res.filtered_marginal_probabilities)[:, stressed_index]

    out["variances"] = [round(v, 8) for v in variances]
    out["stressed_regime_index"] = stressed_index
    probability = float(filtered[-1])
    out["stress_probability"] = round(probability, 6)
    out["regime"] = STRESSED if probability > REGIME_THRESHOLD else CALM
    # La série entière est servie parce que c'est elle qui permet de recouper :
    # une probabilité seule ne se vérifie pas, et une étiquette historique bâtie
    # sur une autre base que celle annoncée ne se verrait pas.
    out["series"] = [
        {"date": d, "stress_probability": round(float(p), 6)}
        for (d, _), p in zip(usable, filtered)
    ]
    return out
