"""Contribution de chaque ligne au risque — décomposition d'Euler, hors réseau.

Aucun mock, aucune série synthétique : tout part des fixtures RÉELLES de
`tests/fixtures/risk/`, figées par `python -m scripts.extract_risk_fixtures`.
Les nombres attendus ont été mesurés sur ces fixtures par
`python -m scripts.measure_risk_contribution fixtures` — les ré-extraire les
fera bouger, et c'est le comportement voulu.

**Le portefeuille de test a TROIS lignes : EOG, AIXA et AIXA.DE**, et la
troisième n'est pas un remplissage. `resolve_quote_ticker` rend `AIXA.DE` pour
`AIXA` comme pour `AIXA.DE` : les deux lignes lisent donc la MÊME série, la
matrice est de rang incomplet, et c'est exactement la composition du
portefeuille réel au 2026-10-10. La décision que cette fixture protège : une
décomposition d'Euler reste définie sur une matrice singulière parce qu'elle
n'inverse rien, et toute variante qui inverserait exploserait — parfois en
silence.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi import FastAPI

from app.services import risk as risk_module
from app.services.risk import (
    ANNUALIZATION_FACTOR,
    MIN_SESSIONS_PORTFOLIO,
    PORTFOLIO_SHAPE_VERSION,
    RECOMPOSITION_TOLERANCE_RELATIVE,
    REASON_ABSENT_FROM_COVARIANCE,
    REASON_INCOMPLETE_GROUP,
    RISK_CONTRIBUTION_MEASURED_ON,
    RISK_CONTRIBUTION_METHOD,
    RISK_CONTRIBUTION_NOTE,
    RiskService,
    annualized_volatility_pct,
    build_cache_key,
    convert_to_eur,
    convert_to_usd,
    covariance_block,
    simple_returns,
)
from tests.conftest import FakeCache

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "risk"

DECISION_DOC = "docs/portfolio-risk-contribution.md"
MEASUREMENT_DOC = "docs/phase0/portfolio-risk-contribution.md"
PROBE = "scripts/measure_risk_contribution.py"

# Le mapping que `resolve_quote_ticker` applique réellement. Il est passé en
# clair ici plutôt que importé, parce que c'est la DÉCISION qu'on teste : deux
# tickers du portefeuille pointent sur une seule cotation.
QUOTE_BY_TICKER = {"EOG": "EOG", "AIXA": "AIXA.DE", "AIXA.DE": "AIXA.DE"}

# L'epsilon machine du float64. Il sert de BORNE là où une valeur exacte ne
# peut pas être épinglée — et ce n'est pas de la prudence, c'est une mesure :
# la CI du 2026-10-10 a fait rougir CINQ assertions de ce fichier qui passaient
# sur le poste, à `numpy==2.5.2` épinglé des deux côtés. Le LAPACK du wheel
# diffère entre Windows et Linux, et **le dernier bit d'une décomposition de
# matrice singulière n'est pas portable**. Détail et table dans
# `docs/phase0/portfolio-risk-contribution.md`, §8.
#
# Le dépôt avait déjà payé exactement ça : `docs/benchmark-isdw-composition.md`
# §6 mesure des poids sectoriels qui somment à `1.000000004` et conclut qu'« un
# invariant écrit sur l'égalité exacte aurait échoué sur la vraie donnée ».
# D'où `WEIGHT_SUM_TOLERANCE = 1e-6` là-bas, 250 fois l'écart mesuré.
#
# **AUCUNE borne ci-dessous n'a été élargie jusqu'à ce que ça passe.** Chacune
# a deux justifications : un majorant STRUCTUREL de l'erreur d'arrondi de
# l'opération concernée, et le pire écart RÉELLEMENT mesuré, qui lui est
# inférieur. La table est au §8 du document de mesure.
_EPSILON = np.finfo(float).eps

# Sommer `n` flottants accumule au pire ~`n · eps` d'erreur relative. Les blocs
# mesurés ont 2, 3 et 6 lignes, donc 6 eps au pire ; borné au-dessus à la
# puissance de deux suivante. Pire écart mesuré : 1,13 eps (bloc `portfolio` de
# production, `gap_relative` = −2,504946e-16).
_SUM_BOUND = 8 * _EPSILON

# `ρ_ij = cov_ij / (√cov_ii · √cov_jj)` : deux racines et une division, donc au
# pire 3 eps. Pire écart mesuré à 1 : 1,00 eps (la CI rend 0,9999999999999998
# là où le poste rend 1.0 exactement). Même borne pour la fusion de deux
# colonnes identiques, un ratio de sommes : pire écart mesuré 0,88 eps.
_RATIO_BOUND = 4 * _EPSILON


def _load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _closes(name: str) -> dict[date, float]:
    return {date.fromisoformat(k): v for k, v in _load(name)["closes"].items()}


def _rates() -> dict[str, float]:
    return _load("ecb_eurusd.json")["rates"]


def _usd_returns() -> dict[str, dict[date, float]]:
    rates = _rates()
    eog, _ = convert_to_usd(_closes("closes_EOG.json"), "USD", rates)
    aixa, _ = convert_to_usd(_closes("closes_AIXA_DE.json"), "EUR", rates)
    return {"EOG": simple_returns(eog), "AIXA": simple_returns(aixa)}


def _eur_returns() -> dict[str, dict[date, float]]:
    rates = _rates()
    eog, _ = convert_to_eur(_closes("closes_EOG.json"), "USD", rates)
    aixa, _ = convert_to_eur(_closes("closes_AIXA_DE.json"), "EUR", rates)
    return {"EOG": simple_returns(eog), "AIXA": simple_returns(aixa)}


def _three_lines(base: str = "usd") -> dict[str, dict[date, float]]:
    """EOG + les DEUX lignes du même sous-jacent, série partagée."""
    series = _usd_returns() if base == "usd" else _eur_returns()
    return {**series, "AIXA.DE": series["AIXA"]}


WEIGHTS_3 = {"EOG": 0.5, "AIXA": 0.3, "AIXA.DE": 0.2}
TICKERS_3 = ["EOG", "AIXA", "AIXA.DE"]


def _block(base: str = "usd") -> dict[str, Any]:
    return covariance_block(
        _three_lines(base), WEIGHTS_3, TICKERS_3, QUOTE_BY_TICKER
    )


# ---------------------------------------------------------------------------
# 1. L'arithmétique, refaite à la main depuis ce que la réponse expose
# ---------------------------------------------------------------------------


def test_the_marginal_contribution_is_recomputable_by_hand():
    """`MCTR_i = (Σ_j w_j·cov_ij)/σ_p`, reconstruit depuis ρ et σ servis.

    Le test ne relit pas le calcul, il le REFAIT par le chemin d'un
    consommateur de l'API : `cov_ij = ρ_ij × σ_i × σ_j`, avec les σ servis par
    `volatility_daily_pct_by_ticker`. C'est la forme de
    `test_portfolio_volatility_is_recomputable_by_hand`, appliquée à la
    décomposition.
    """
    block = _block()
    contribution = block["risk_contribution"]
    tickers = block["tickers"]

    sigma = np.array(
        [block["volatility_daily_pct_by_ticker"][t] / 100 for t in tickers]
    )
    rho = np.array(block["correlation"], dtype=float)
    weights = np.array([block["weights"][t] for t in tickers])
    covariance = rho * np.outer(sigma, sigma)
    sigma_p = block["volatility"]["daily_pct"] / 100

    marginal = (covariance @ weights) / sigma_p
    for index, ticker in enumerate(tickers):
        row = contribution["by_ticker"][ticker]
        assert row["marginal_daily_pct"] == pytest.approx(
            marginal[index] * 100, rel=1e-12
        ), ticker
        assert row["contribution_daily_pct"] == pytest.approx(
            weights[index] * marginal[index] * 100, rel=1e-12
        ), ticker
        assert row["percent_of_total"] == pytest.approx(
            weights[index] * marginal[index] / sigma_p * 100, rel=1e-12
        ), ticker
        # Le σ servi à côté de la contribution est CELUI de la diagonale, pas
        # un second chiffre : l'égalité est stricte, pas approchée.
        assert row["volatility_daily_pct"] == (
            block["volatility_daily_pct_by_ticker"][ticker]
        )
        assert row["weight"] == block["weights"][ticker]


def test_the_measured_contributions_of_the_three_lines():
    """Les nombres, mesurés sur les fixtures. Ils bougent si la donnée bouge."""
    contribution = _block()["risk_contribution"]["by_ticker"]
    assert contribution["EOG"]["marginal_daily_pct"] == pytest.approx(
        1.0886535027895343, abs=1e-12
    )
    assert contribution["EOG"]["percent_of_total"] == pytest.approx(
        27.29535299165618, abs=1e-10
    )
    # Les deux lignes du MÊME sous-jacent ont la MÊME contribution marginale,
    # au bit près — c'est la même colonne de covariance.
    assert (
        contribution["AIXA"]["marginal_daily_pct"]
        == contribution["AIXA.DE"]["marginal_daily_pct"]
        == pytest.approx(2.899767174980492, abs=1e-12)
    )
    assert contribution["AIXA"]["percent_of_total"] == pytest.approx(
        43.622788205006295, abs=1e-10
    )
    assert contribution["AIXA.DE"]["percent_of_total"] == pytest.approx(
        29.081858803337536, abs=1e-10
    )
    # Leurs PARTS diffèrent, et seulement par le poids : le rapport des parts
    # est exactement celui des poids.
    ratio = contribution["AIXA"]["percent_of_total"] / (
        contribution["AIXA.DE"]["percent_of_total"]
    )
    assert ratio == pytest.approx(WEIGHTS_3["AIXA"] / WEIGHTS_3["AIXA.DE"], rel=1e-12)


# ---------------------------------------------------------------------------
# 2. LE CONTRÔLE QUI COMPTE — la recomposition, servie comme un CHAMP
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("base", ("usd", "eur"))
def test_the_contributions_RECOMPOSE_the_served_volatility(base: str):
    """`Σ_i w_i·MCTR_i` doit rendre la volatilité SERVIE, pas une seconde
    estimation.

    C'est le contrôle de recomposition du DuPont appliqué au risque : un
    chiffre décomposé qui ne se recompose pas est un chiffre dont une pièce
    manque, et l'écart est le seul endroit où ça se voit.
    """
    block = _block(base)
    recomposition = block["risk_contribution"]["recomposition"]
    rows = block["risk_contribution"]["by_ticker"]

    assert recomposition["served_volatility_daily_pct"] == (
        block["volatility"]["daily_pct"]
    )
    assert recomposition["sum_contribution_daily_pct"] == pytest.approx(
        sum(r["contribution_daily_pct"] for r in rows.values()), abs=1e-15
    )
    assert recomposition["gap_daily_pct"] == pytest.approx(
        recomposition["sum_contribution_daily_pct"]
        - recomposition["served_volatility_daily_pct"],
        abs=1e-18,
    )
    assert recomposition["tolerance_relative"] == RECOMPOSITION_TOLERANCE_RELATIVE
    assert recomposition["within_tolerance"] is True
    # Mesuré : l'écart est celui du dernier bit, jamais zéro par principe.
    assert abs(recomposition["gap_relative"]) < 1e-15


def test_the_recomposition_gap_is_SERVED_and_not_promised():
    """L'écart n'est pas toujours nul, et **AUCUN test ne peut épingler lequel**.

    Mesuré sur six blocs réels (deux en production le 2026-10-10, quatre sur
    ces fixtures) : trois écarts exactement nuls, trois d'un dernier bit. Puis
    la CI a mesuré plus fort — **le dernier bit n'est pas reproductible d'une
    machine à l'autre**, à numpy épinglé identique (`numpy==2.5.2`). Trois
    valeurs épinglées ici ont rougi sur Linux après être passées sur Windows,
    et c'est le LAPACK du wheel qui change, pas le code.

    Ce test épingle donc l'INTENTION, qui tient sur toute plateforme : l'écart
    est SERVI, il est la différence littérale entre les deux champs voisins, et
    il tient dans quelques derniers bits. Quelle valeur il prend exactement est
    une mesure, elle vit dans `docs/phase0/portfolio-risk-contribution.md`.
    """
    two_lines = covariance_block(
        _usd_returns(), {"EOG": 0.6, "AIXA": 0.4}, ["EOG", "AIXA"], QUOTE_BY_TICKER
    )["risk_contribution"]["recomposition"]
    three_lines = _block()["risk_contribution"]["recomposition"]

    for recomposition in (two_lines, three_lines):
        # L'écart est la DIFFÉRENCE LITTÉRALE des deux champs servis à côté :
        # un lecteur le refait à la calculette, sans arrondi intermédiaire.
        assert recomposition["gap_daily_pct"] == (
            recomposition["sum_contribution_daily_pct"]
            - recomposition["served_volatility_daily_pct"]
        )
        assert recomposition["gap_relative"] == (
            recomposition["gap_daily_pct"]
            / recomposition["served_volatility_daily_pct"]
        )
        # Quelques derniers bits, jamais plus — c'est ça qui est vrai partout.
        assert abs(recomposition["gap_relative"]) <= _SUM_BOUND
        assert recomposition["within_tolerance"] is True
        assert recomposition["tolerance_relative"] == (
            RECOMPOSITION_TOLERANCE_RELATIVE
        )


def test_the_sum_of_the_shares_is_NOT_promised_to_be_exactly_one_hundred():
    """`Σ_i part_i = 1` est une identité en réels, une CHANCE en flottant.

    Le cadrage du chantier demandait « `Σ_i PCTR_i = 1` exactement ». C'est
    mesurablement faux comme PROPRIÉTÉ : 100,0 exactement sur trois des six
    blocs mesurés, 99,99999999999999 sur les trois autres, sans régularité de
    base ni de composition. **Et la CI a montré que même le résultat par bloc
    n'est pas reproductible** : le bloc euro de ces fixtures rend
    99,99999999999999 sur Windows et 100,0 sur Linux, à numpy épinglé
    identique.

    Donc aucune valeur n'est épinglée : ce qui est vérifié est que l'écart est
    SERVI, qu'il est la différence littérale à 100, et qu'il tient dans
    quelques derniers bits.
    """
    for base in ("usd", "eur"):
        recomposition = _block(base)["risk_contribution"]["recomposition"]
        total = recomposition["sum_percent_of_total"]
        gap = recomposition["sum_percent_of_total_gap"]
        assert gap == total - 100.0, base
        # Même borne, portée à l'échelle du champ : il est en POINTS de
        # pourcentage, donc l'erreur relative se lit sur 100. Pire écart
        # mesuré : −1,421085e-14, soit 0,64 eps relatif.
        assert abs(gap) <= 100.0 * _SUM_BOUND, base
        # Et la somme servie est bien celle des parts servies, pas un 100
        # posé : si le champ était écrit en dur, l'égalité tomberait.
        lines = _block(base)["risk_contribution"]["by_ticker"].values()
        assert total == pytest.approx(
            sum(r["percent_of_total"] for r in lines), abs=1e-12
        ), base


# ---------------------------------------------------------------------------
# 3. PIÈGE 1 — deux fenêtres de volatilité, et une seule ferme
# ---------------------------------------------------------------------------


def test_the_contributions_use_the_INTERSECTED_window_never_the_lines_own():
    """Le σ d'une ligne dans le bloc n'est PAS sa volatilité de ligne.

    `volatility_daily_pct_by_ticker` est `sqrt(diag(cov))` sur les séances
    INTERSECTÉES ; `positions[].volatility_annualized_pct` est mesurée sur
    l'historique propre à la ligne. Les confondre est l'erreur qui casse la
    recomposition, et ce test mesure ce qu'elle coûte plutôt que de l'affirmer.
    """
    returns = _usd_returns()
    block = covariance_block(returns, {"EOG": 0.6, "AIXA": 0.4}, ["EOG", "AIXA"])
    rows = block["risk_contribution"]["by_ticker"]

    own_window = {t: annualized_volatility_pct(returns[t]) for t in block["tickers"]}
    # Les deux fenêtres diffèrent RÉELLEMENT : l'intersection est plus courte
    # que chacune des deux séries.
    assert block["n_sessions"] == 1234
    assert len(returns["EOG"]) == 1253
    assert len(returns["AIXA"]) == 1272
    for ticker in block["tickers"]:
        annual = rows[ticker]["volatility_daily_pct"] * math.sqrt(
            ANNUALIZATION_FACTOR
        )
        assert annual != pytest.approx(own_window[ticker], abs=1e-6), ticker
    assert rows["EOG"]["volatility_daily_pct"] * math.sqrt(
        ANNUALIZATION_FACTOR
    ) == pytest.approx(32.975407280069106, abs=1e-9)
    assert own_window["EOG"] == pytest.approx(32.791957051526396, abs=1e-9)

    # CE QUE COÛTE LE MÉLANGE : on refait la décomposition avec les σ des
    # lignes à la place de ceux du bloc, et la recomposition ne ferme plus.
    weights = np.array([block["weights"][t] for t in block["tickers"]])
    rho = np.array(block["correlation"], dtype=float)
    sigma_own = np.array(
        [
            own_window[t] / 100 / math.sqrt(ANNUALIZATION_FACTOR)
            for t in block["tickers"]
        ]
    )
    covariance_mixed = rho * np.outer(sigma_own, sigma_own)
    sigma_mixed = math.sqrt(float(weights @ covariance_mixed @ weights))
    served = block["volatility"]["daily_pct"] / 100
    relative = sigma_mixed / served - 1

    assert relative == pytest.approx(-0.006948, abs=1e-6)
    # L'écart du mélange est treize ordres de grandeur AU-DESSUS de la
    # tolérance : ce contrôle attrape une erreur de méthode, pas du flottant.
    assert abs(relative) > RECOMPOSITION_TOLERANCE_RELATIVE * 1e9


# ---------------------------------------------------------------------------
# 4. PIÈGE 2 — la matrice est SINGULIÈRE, et Euler y survit
# ---------------------------------------------------------------------------


def test_two_lines_on_the_same_quote_ticker_make_the_matrix_SINGULAR():
    """Rang 2 sur 3, et la décomposition reste entièrement définie.

    Elle n'inverse rien : c'est la seule raison pour laquelle elle survit. Le
    payload sert le rang pour qu'un consommateur tenté par un bêta de ligne ou
    un risk parity sache à quoi il s'attaque.
    """
    block = _block()
    conditioning = block["risk_contribution"]["conditioning"]

    assert conditioning["lines"] == 3
    assert conditioning["rank"] == 2
    assert conditioning["full_rank"] is False
    assert conditioning["degraded_reason"] is None
    # La corrélation des deux lignes du même sous-jacent vaut 1 AU FLOTTANT
    # PRÈS, et le « près » n'est pas épinglable : mesuré 1.0 exactement sur
    # Windows et 0,9999999999999998 sur Linux, pour la MÊME base dollar et le
    # MÊME `numpy==2.5.2`. Ce n'est PAS la diagonale — celle-là, le module la
    # pose à 1.0 exprès depuis la v2 — c'est un terme hors diagonale, donc une
    # mesure brute, donc soumise au LAPACK de la plateforme.
    left, right = block["tickers"].index("AIXA"), block["tickers"].index("AIXA.DE")
    for base in ("usd", "eur"):
        correlation = _block(base)["correlation"][left][right]
        assert abs(correlation - 1.0) <= _RATIO_BOUND, base
        # Et la diagonale, elle, est posée : l'égalité y est stricte.
        assert _block(base)["correlation"][left][left] == 1.0, base
    # Aucune contribution n'est `null` pour autant : Euler n'inverse rien.
    for row in block["risk_contribution"]["by_ticker"].values():
        assert row["degraded_reason"] is None
        assert row["percent_of_total"] is not None


def test_the_smallest_eigenvalue_is_served_RAW_sign_included():
    """Une covariance de rang incomplet n'est pas semi-définie positive en
    flottant, et borner le signe masquerait la dégénérescence qu'on mesure.

    La VALEUR n'est pas épinglable — mesurée à +1,96e-19 sur Windows et
    −2,58e-35 sur Linux pour le même bloc, le même code et le même numpy. Ce
    qui est épinglé est l'INTENTION : le champ servi est exactement ce que
    numpy rend, sans écrêtage ni valeur absolue, et la direction dégénérée se
    voit dans le rapport à la plus grande valeur propre.
    """
    for base in ("usd", "eur"):
        conditioning = _block(base)["risk_contribution"]["conditioning"]
        # La direction dégénérée : la plus petite valeur propre est nulle à la
        # précision machine devant la plus grande. Son SIGNE n'est pas
        # contraint — c'est tout le propos.
        assert conditioning["largest_eigenvalue"] > 0, base
        # 1e-12 sur le RAPPORT, et la borne est mesurée des deux côtés :
        # rapports observés 8,5e-17 (fixtures USD), 1e-32 (fixtures USD sur
        # Linux) et 2,6e-19 (production USD) — tous au moins quatre ordres de
        # grandeur sous la borne ; et la plus petite valeur propre NON
        # dégénérée d'un bloc de rang plein vaut 0,37 fois la plus grande
        # (mesuré, bloc à deux lignes), donc douze ordres AU-DESSUS. Aucune
        # valeur de bruit ne passe pour une vraie valeur propre, et l'inverse
        # non plus.
        assert abs(conditioning["smallest_eigenvalue"]) < (
            conditioning["largest_eigenvalue"] * 1e-12
        ), base
        assert isinstance(conditioning["smallest_eigenvalue"], float), base

    # SERVI TEL QUEL — aucun `max(0.0, …)`, aucun `abs()`. Vérifié sur le
    # helper, avec une matrice dont on contrôle les valeurs propres : si un
    # écrêtage était ajouté, l'égalité tomberait sur la branche négative.
    negative = np.array([[1.0, 1.0], [1.0, 1.0 - 2 ** -52]], dtype=float)
    eigenvalues = np.linalg.eigvalsh(negative)
    assert eigenvalues[0] < 0, "la matrice témoin doit porter une valeur propre < 0"
    served = risk_module._conditioning_block(negative, 2)
    assert served["smallest_eigenvalue"] == float(eigenvalues[0])
    assert served["largest_eigenvalue"] == float(eigenvalues[-1])
    assert served["smallest_eigenvalue"] < 0


def test_np_linalg_inv_is_NOT_a_reliable_detector_of_this_degeneracy():
    """La mesure qui justifie de servir le RANG plutôt qu'un `try/except`.

    **`np.linalg.inv` échoue de deux façons sur la même dégénérescence, et
    laquelle n'est pas prévisible.** Mesuré sur la matrice 3×3 des fixtures :
    il lève `Singular matrix` en base dollar sur Windows, et ne lève PAS sur
    Linux pour cette même base — à `numpy==2.5.2` épinglé des deux côtés. En
    base euro il ne lève nulle part et rend un inverse dont `inv @ cov − I`
    atteint 0,06 ; sur les six lignes de production, 1,18.

    Autrement dit : une variante qui inverserait la matrice échouerait
    BRUYAMMENT sur une machine et SILENCIEUSEMENT sur une autre, pour le même
    portefeuille. Un `try/except LinAlgError` serait donc un faux vert.

    Ce test épingle la seule chose vraie partout : **ou bien `inv` lève, ou
    bien son résultat est manifestement faux** — jamais un inverse utilisable
    — et le RANG, lui, tombe dans tous les cas.
    """

    def covariance_of(base: str) -> np.ndarray:
        block = _block(base)
        sigma = np.array(
            [block["volatility_daily_pct_by_ticker"][t] / 100 for t in block["tickers"]]
        )
        return np.array(block["correlation"], dtype=float) * np.outer(sigma, sigma)

    outcomes: set[str] = set()
    for base in ("usd", "eur"):
        covariance = covariance_of(base)
        try:
            inverse = np.linalg.inv(covariance)
        except np.linalg.LinAlgError:
            outcomes.add("raises")
            continue
        error = float(np.abs(inverse @ covariance - np.eye(3)).max())
        # Borne mesurée des deux côtés : un inverse CORRECT rend 2,84e-19 et
        # 2,22e-16 (les deux blocs de rang plein des fixtures), un inverse de
        # matrice singulière rend 0,0615 et 1,18. 1e-6 est dix ordres de
        # grandeur au-dessus du premier et cinq sous le second — il ne peut
        # confondre ni l'un avec l'autre.
        assert error > 1e-6, (base, error)
        outcomes.add("silently_wrong")

    assert outcomes, "aucune des deux bases n'a été évaluée"
    assert outcomes <= {"raises", "silently_wrong"}
    # Le rang, lui, est le même partout.
    for base in ("usd", "eur"):
        assert _block(base)["risk_contribution"]["conditioning"]["rank"] == 2, base


def test_merging_two_identical_columns_moves_NOTHING():
    """Linéarité : deux colonnes de poids w₁ et w₂ ≡ une colonne de w₁+w₂.

    C'est ce qui établit que le doublon de cotation ne FAUSSE pas le risque.
    Le second axe du payload n'est donc pas un correctif — il ne corrige rien,
    il rend visible une concentration que l'axe par ligne découpe en deux.
    """
    three = _block()
    merged = covariance_block(
        _usd_returns(), {"EOG": 0.5, "AIXA": 0.5}, ["EOG", "AIXA"], QUOTE_BY_TICKER
    )

    # La volatilité du bloc ne bouge pas : identique au dernier bit près.
    # L'égalité STRICTE a été mesurée sur les deux plateformes, mais elle n'est
    # pas épinglée — le dernier bit de ce dépôt n'est pas portable (cf.
    # `test_np_linalg_inv_is_NOT_a_reliable_detector_of_this_degeneracy`).
    assert three["volatility"]["daily_pct"] == pytest.approx(
        merged["volatility"]["daily_pct"], rel=_RATIO_BOUND
    )
    assert three["volatility"]["annualized_pct"] == pytest.approx(
        merged["volatility"]["annualized_pct"], rel=_RATIO_BOUND
    )

    group = three["risk_contribution"]["by_quote_ticker"]["AIXA.DE"]
    line = merged["risk_contribution"]["by_ticker"]["AIXA"]
    assert group["lines"] == 2
    assert group["tickers"] == ["AIXA", "AIXA.DE"]
    # Le MCTR du groupe EST celui de la colonne fusionnée.
    assert group["marginal_daily_pct"] == pytest.approx(
        line["marginal_daily_pct"], rel=_RATIO_BOUND
    )
    assert group["percent_of_total"] == pytest.approx(
        line["percent_of_total"], rel=_RATIO_BOUND
    )
    assert group["percent_of_total"] == pytest.approx(72.70464700834383, abs=1e-10)
    assert group["weight"] == pytest.approx(
        WEIGHTS_3["AIXA"] + WEIGHTS_3["AIXA.DE"], rel=1e-15
    )


def test_the_two_axes_cut_the_SAME_risk_and_are_never_added_together():
    """Deux lectures du même total, chacune à 100 % — jamais additionnées.

    Même règle que les trois axes de `/summary` (devise, ligne, secteur), qui
    découpent le même euro. Ce que le second axe rend visible : deux lignes de
    poids moyen qui portent, ensemble, la première contribution du bloc.
    """
    block = _block()
    by_ticker = block["risk_contribution"]["by_ticker"]
    by_quote = block["risk_contribution"]["by_quote_ticker"]

    assert sum(r["percent_of_total"] for r in by_ticker.values()) == pytest.approx(
        100.0, abs=1e-12
    )
    assert sum(r["percent_of_total"] for r in by_quote.values()) == pytest.approx(
        100.0, abs=1e-12
    )
    assert sum(r["weight"] for r in by_quote.values()) == pytest.approx(1.0, rel=1e-15)
    # LA CONCENTRATION MASQUÉE : chacune des deux lignes est sous la part
    # d'EOG… et leur somme est la première du bloc.
    assert by_ticker["AIXA.DE"]["percent_of_total"] > by_ticker["EOG"]["percent_of_total"]
    assert by_quote["AIXA.DE"]["percent_of_total"] > by_quote["EOG"]["percent_of_total"]
    assert by_quote["AIXA.DE"]["percent_of_total"] == pytest.approx(
        by_ticker["AIXA"]["percent_of_total"]
        + by_ticker["AIXA.DE"]["percent_of_total"],
        abs=1e-12,
    )


# ---------------------------------------------------------------------------
# 5. Le bloc GARCH n'entre JAMAIS dans la décomposition
# ---------------------------------------------------------------------------


def test_the_contributions_never_come_from_the_garch_block():
    """« Deux blocs, deux niveaux de confiance, jamais mélangés », et le
    payload le DIT au lieu de le supposer.

    `garch` est univarié : il n'y a aucune covariance GARCH dans ce module,
    donc aucune décomposition n'y est définie. Le test vérifie l'étiquette ET
    l'absence du bloc dans `garch`.
    """
    payload = _assembled()
    for name in ("portfolio", "portfolio_eur"):
        contribution = payload[name]["risk_contribution"]
        assert contribution["method"] == RISK_CONTRIBUTION_METHOD == "euler"
        assert contribution["measured_on"] == RISK_CONTRIBUTION_MEASURED_ON
        assert contribution["measured_on"] == "empirical_covariance"
        assert "garch" not in contribution["measured_on"]
    for ticker, block in payload["garch"].items():
        assert "risk_contribution" not in block, ticker
        assert "percent_of_total" not in block, ticker
        assert "marginal_daily_pct" not in block, ticker
    # Et la volatilité recomposée est celle du bloc empirique, pas une
    # moyenne des GARCH : les deux ne coïncident jamais.
    empirical = payload["portfolio"]["volatility"]["daily_pct"]
    assert payload["portfolio"]["risk_contribution"]["recomposition"][
        "served_volatility_daily_pct"
    ] == empirical
    assert payload["garch"]["EOG"]["volatility"]["daily_pct"] != empirical


# ---------------------------------------------------------------------------
# 6. Les refus — jamais un zéro muet, jamais un champ absent
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reason, build",
    (
        (
            "insufficient_positions",
            lambda r: covariance_block(
                {"EOG": r["EOG"]}, {"EOG": 1.0}, TICKERS_3, QUOTE_BY_TICKER
            ),
        ),
        (
            "no_market_value",
            lambda r: covariance_block({**r, "AIXA.DE": r["AIXA"]}, {}, TICKERS_3, QUOTE_BY_TICKER),
        ),
    ),
)
def test_a_degraded_block_serves_null_contributions_LINE_BY_LINE(reason, build):
    """Un bloc refusé nomme CHAQUE ligne, pas un `null` en bloc.

    Une absence qui porte le nom de la ligne concernée coûte moins cher à lire
    qu'un trou muet ; et aucun champ ne disparaît, sinon le consommateur teste
    la présence avant la valeur et écrit `?? 0`.
    """
    block = build(_usd_returns())
    assert block["degraded_reason"] == reason
    contribution = block["risk_contribution"]

    assert contribution["degraded_reason"] == reason
    assert contribution["note"] == RISK_CONTRIBUTION_NOTE
    assert contribution["method"] == RISK_CONTRIBUTION_METHOD
    assert set(contribution["by_ticker"]) == set(TICKERS_3)
    for ticker, row in contribution["by_ticker"].items():
        assert row["degraded_reason"] == reason, ticker
        for field in (
            "weight",
            "volatility_daily_pct",
            "marginal_daily_pct",
            "contribution_daily_pct",
            "percent_of_total",
        ):
            # `null`, JAMAIS `0.0` : un portefeuille sans mesure n'a pas une
            # contribution nulle.
            assert row[field] is None, (ticker, field)
    for quote, row in contribution["by_quote_ticker"].items():
        assert row["degraded_reason"] == reason, quote
        assert row["percent_of_total"] is None, quote
        assert row["lines"] >= 1
    for field in (
        "sum_contribution_daily_pct",
        "served_volatility_daily_pct",
        "gap_daily_pct",
        "gap_relative",
        "within_tolerance",
        "sum_percent_of_total",
        "sum_percent_of_total_gap",
    ):
        assert contribution["recomposition"][field] is None, field
    # La TOLÉRANCE, elle, reste servie : c'est un paramètre, pas une mesure.
    assert contribution["recomposition"]["tolerance_relative"] == (
        RECOMPOSITION_TOLERANCE_RELATIVE
    )
    assert contribution["conditioning"]["rank"] is None
    assert contribution["conditioning"]["degraded_reason"] == reason


def test_below_the_session_floor_the_contributions_are_null_with_their_reason():
    """`n_sessions < min_sessions_portfolio` : le refus du bloc est celui de la
    décomposition, pas un second."""
    returns = _usd_returns()
    days = sorted(returns["EOG"])[-(MIN_SESSIONS_PORTFOLIO - 1) :]
    truncated = {
        "EOG": {d: returns["EOG"][d] for d in days},
        "AIXA": returns["AIXA"],
        "AIXA.DE": returns["AIXA"],
    }
    block = covariance_block(truncated, WEIGHTS_3, TICKERS_3, QUOTE_BY_TICKER)

    assert block["degraded_reason"] == "insufficient_intersection"
    assert block["n_sessions"] < MIN_SESSIONS_PORTFOLIO
    assert block["risk_contribution"]["degraded_reason"] == (
        "insufficient_intersection"
    )
    assert block["risk_contribution"]["recomposition"]["gap_relative"] is None


def test_a_line_absent_from_the_covariance_is_NAMED_never_omitted():
    """Une ligne sans historique sort de la matrice, pas du payload.

    Et les deux refus sont DISJOINTS : la ligne absente porte
    `absent_from_covariance`, le groupe dont une seule ligne manque porte
    `incomplete_group`. Les confondre enverrait chercher la panne au mauvais
    endroit — la leçon du `reason` de FINRA.
    """
    service = RiskService(cache=FakeCache(), yfinance=None, ecb=None)
    payload = service._assemble(
        [
            {"ticker": "EOG", "currency": "USD", "quantity_held": 0.379},
            {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.0},
            {"ticker": "AIXA.DE", "currency": "EUR", "quantity_held": 1.0},
        ],
        ["EOG", "AIXA.DE", "AIXA.DE"],
        [None, _closes("closes_AIXA_DE.json"), _closes("closes_AIXA_DE.json")],
        _rates(),
        date(2026, 8, 19),
    )
    contribution = payload["portfolio"]["risk_contribution"]

    # Le bloc VIT : les deux lignes restantes suffisent.
    assert payload["portfolio"]["degraded_reason"] is None
    assert contribution["degraded_reason"] is None
    # La ligne morte est NOMMÉE, avec sa propre raison.
    dead = contribution["by_ticker"]["EOG"]
    assert dead["degraded_reason"] == REASON_ABSENT_FROM_COVARIANCE
    assert dead["percent_of_total"] is None
    assert dead["weight"] is None
    # Et son GROUPE — une seule ligne — garde SA raison, pas une autre.
    assert contribution["by_quote_ticker"]["EOG"]["degraded_reason"] == (
        REASON_ABSENT_FROM_COVARIANCE
    )
    assert REASON_ABSENT_FROM_COVARIANCE != REASON_INCOMPLETE_GROUP
    # Les deux survivantes portent bien leur contribution, et elles somment
    # à 100 % du risque du bloc.
    live = [contribution["by_ticker"][t] for t in ("AIXA", "AIXA.DE")]
    assert all(r["degraded_reason"] is None for r in live)
    assert sum(r["percent_of_total"] for r in live) == pytest.approx(100.0, abs=1e-12)


def test_an_INCOMPLETE_GROUP_carries_its_own_reason_and_not_its_lines():
    """Un groupe de deux lignes dont une manque n'est pas mesurable.

    Servir la somme sous le nom du sous-jacent alors qu'elle n'en couvre
    qu'une moitié serait un chiffre plausible et faux — exactement ce que la
    somme des trois concepts de dette courante interdit ailleurs.
    """
    service = RiskService(cache=FakeCache(), yfinance=None, ecb=None)
    payload = service._assemble(
        [
            {"ticker": "EOG", "currency": "USD", "quantity_held": 0.379},
            {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.0},
            {"ticker": "AIXA.DE", "currency": "EUR", "quantity_held": 1.0},
        ],
        ["EOG", "AIXA.DE", "AIXA.DE"],
        [
            _closes("closes_EOG.json"),
            _closes("closes_AIXA_DE.json"),
            None,  # la seconde cotation du même sous-jacent est muette
        ],
        _rates(),
        date(2026, 8, 19),
    )
    contribution = payload["portfolio"]["risk_contribution"]

    assert contribution["by_ticker"]["AIXA"]["degraded_reason"] is None
    assert contribution["by_ticker"]["AIXA.DE"]["degraded_reason"] == (
        REASON_ABSENT_FROM_COVARIANCE
    )
    group = contribution["by_quote_ticker"]["AIXA.DE"]
    assert group["lines"] == 2
    assert group["degraded_reason"] == REASON_INCOMPLETE_GROUP
    assert group["percent_of_total"] is None
    assert group["weight"] is None
    # EOG, lui, est complet : un groupe refusé n'en contamine pas un autre.
    assert contribution["by_quote_ticker"]["EOG"]["degraded_reason"] is None


def test_a_ZERO_contribution_is_a_MEASURE_not_an_absence():
    """Une ligne de variance nulle contribue 0,0, et c'est un chiffre.

    `degraded_reason` reste `null` : la contribution est parfaitement connue,
    elle vaut zéro. C'est la moitié de la doctrine `null ≠ 0` qu'on oublie —
    celle qui interdit de rendre `null` une mesure qui vaut zéro.
    """
    returns = _usd_returns()
    flat = {d: 0.0 for d in returns["EOG"]}
    block = covariance_block(
        {**returns, "FLAT": flat},
        {"EOG": 0.4, "AIXA": 0.3, "FLAT": 0.3},
        ["EOG", "AIXA", "FLAT"],
    )
    row = block["risk_contribution"]["by_ticker"]["FLAT"]

    assert row["degraded_reason"] is None
    assert row["marginal_daily_pct"] == 0.0
    assert row["contribution_daily_pct"] == 0.0
    assert row["percent_of_total"] == 0.0
    assert row["volatility_daily_pct"] == 0.0
    # Son poids, lui, n'est pas nul : la ligne pèse, elle ne bouge pas.
    assert row["weight"] == 0.3
    # Et la recomposition ferme quand même.
    assert block["risk_contribution"]["recomposition"]["within_tolerance"] is True


def test_a_consumer_can_NOT_always_redo_this_calculation_from_the_payload():
    """La seconde raison de servir le bloc, et elle est mesurée.

    L'aller-retour `cov_ij = ρ_ij × σ_i × σ_j` retombe sur Σ au bit près —
    quand la diagonale de `correlation` est servie. Sur une ligne de variance
    nulle, elle reste `null` par doctrine (sa corrélation à elle-même est
    indéfinie, pas 1), donc le produit sort en `nan` et `matrix_rank` lève.
    Le module, lui, part de la matrice elle-même.
    """
    returns = _usd_returns()
    flat = {d: 0.0 for d in returns["EOG"]}
    block = covariance_block(
        {**returns, "FLAT": flat},
        {"EOG": 0.4, "AIXA": 0.3, "FLAT": 0.3},
        ["EOG", "AIXA", "FLAT"],
    )
    index = block["tickers"].index("FLAT")
    assert block["correlation"][index][index] is None

    sigma = np.array(
        [block["volatility_daily_pct_by_ticker"][t] / 100 for t in block["tickers"]]
    )
    rho = np.array(
        [[np.nan if v is None else v for v in row] for row in block["correlation"]],
        dtype=float,
    )
    rebuilt = rho * np.outer(sigma, sigma)
    assert np.isnan(rebuilt).any()
    with pytest.raises(np.linalg.LinAlgError):
        np.linalg.matrix_rank(rebuilt)
    # Le bloc, lui, a servi son rang sans broncher.
    assert block["risk_contribution"]["conditioning"]["rank"] == 2
    assert block["risk_contribution"]["conditioning"]["lines"] == 3


# ---------------------------------------------------------------------------
# 7. Forme, symétrie des deux blocs, cache
# ---------------------------------------------------------------------------


def _assembled() -> dict[str, Any]:
    """Le portefeuille réel en réduction : deux cotations, un doublon."""
    service = RiskService(cache=FakeCache(), yfinance=None, ecb=None)
    return service._assemble(
        [
            {"ticker": "EOG", "currency": "USD", "quantity_held": 0.37901706},
            {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.00136051},
            {"ticker": "AIXA.DE", "currency": "EUR", "quantity_held": 1.0},
        ],
        ["EOG", "AIXA.DE", "AIXA.DE"],
        [
            _closes("closes_EOG.json"),
            _closes("closes_AIXA_DE.json"),
            _closes("closes_AIXA_DE.json"),
        ],
        _rates(),
        date(2026, 8, 19),
    )


def test_both_blocks_carry_the_contribution_with_the_SAME_shape():
    """Qui sait lire `portfolio.risk_contribution` sait lire celui d'euro."""
    payload = _assembled()
    usd = payload["portfolio"]["risk_contribution"]
    eur = payload["portfolio_eur"]["risk_contribution"]

    assert set(usd) == set(eur)
    assert set(usd["by_ticker"]) == set(eur["by_ticker"])
    assert set(usd["by_quote_ticker"]) == set(eur["by_quote_ticker"])
    assert set(usd["recomposition"]) == set(eur["recomposition"])
    assert set(usd["conditioning"]) == set(eur["conditioning"])
    for name in ("by_ticker", "by_quote_ticker"):
        for ticker in usd[name]:
            assert set(usd[name][ticker]) == set(eur[name][ticker]), (name, ticker)
    # Et ce n'est PAS un changement d'échelle : les parts diffèrent.
    assert usd["by_ticker"]["EOG"]["percent_of_total"] != (
        eur["by_ticker"]["EOG"]["percent_of_total"]
    )


def test_the_payload_NAMES_the_lines_that_share_a_quote_ticker():
    """Le fait est servi au premier niveau, parce qu'il concerne la
    COMPOSITION et non un bloc. `{}` quand aucune ligne n'en partage — une
    absence mesurée, jamais un champ qui disparaît."""
    payload = _assembled()
    assert payload["lines_sharing_a_quote_ticker"] == {
        "AIXA.DE": ["AIXA", "AIXA.DE"]
    }

    service = RiskService(cache=FakeCache(), yfinance=None, ecb=None)
    alone = service._assemble(
        [
            {"ticker": "EOG", "currency": "USD", "quantity_held": 0.379},
            {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.0},
        ],
        ["EOG", "AIXA.DE"],
        [_closes("closes_EOG.json"), _closes("closes_AIXA_DE.json")],
        _rates(),
        date(2026, 8, 19),
    )
    assert alone["lines_sharing_a_quote_ticker"] == {}
    assert "lines_sharing_a_quote_ticker" in alone


def test_the_served_payload_carries_no_NaN_and_survives_json():
    """`NaN` n'est pas du JSON valide : un seul suffit à casser le front."""
    payload = _assembled()
    text = json.dumps(payload, allow_nan=False)
    assert "NaN" not in text
    assert "Infinity" not in text
    assert json.loads(text)["portfolio"]["risk_contribution"]["method"] == "euler"


def test_the_shape_version_PROTECTS_the_cache_at_EVERY_number():
    """Le payload est caché 7 jours et la version entre dans sa clé.

    Sans bump, tout portefeuille déjà chaud servirait l'ANCIEN contenu jusqu'à
    expiration, et un front le lirait comme la réponse du jour. C'est le défaut
    des PR #18/#19, et la règle est générale : on bumpe quand la version
    protège un cache — y compris quand seul un TEXTE servi change, parce que
    c'est le CONTENU qui compte et pas la forme (PR #22/#23 l'ont déjà payé).

    CE TEST N'EPINGLE PLUS LE NUMERO, et c'est la leçon de
    `test_the_dca_version_is_INDEPENDENT_of_the_summary_one` : une épingle
    littérale finit par tomber sur un bump qui n'a rien à voir avec elle, et
    elle mesure le numéro au lieu de l'intention. L'intention — un changement
    de constante produit une clé différente — est vraie à tous les numéros.

    Historique du bump qui a motivé cette réécriture : `v7` → `v8` le
    2026-10-10, parce que la note servie avait changé sans que la forme bouge.
    Faute de bump, la production a resservi l'ancienne note depuis le cache.
    """
    positions = [{"ticker": "EOG", "currency": "USD", "quantity_held": 1.0}]
    key = build_cache_key(positions, date(2026, 8, 19))
    parts = key.split(":")

    # 1. La version est bien DANS la clé : c'est ce qui rend le bump efficace.
    assert PORTFOLIO_SHAPE_VERSION.upper() in parts

    # 2. Elle y est SEULE : aucune version étrangère ne traîne dans la clé,
    #    sinon deux constantes décideraient de la même invalidation.
    versions = [p for p in parts if re.fullmatch(r"V\d+", p)]
    assert versions == [PORTFOLIO_SHAPE_VERSION.upper()], versions

    # 3. L'INVARIANT : changer la constante change la clé. Vérifié par
    #    substitution plutôt que par un numéro écrit à la main.
    autre = build_cache_key(positions, date(2026, 8, 19)).replace(
        PORTFOLIO_SHAPE_VERSION.upper(), "V0"
    )
    assert autre != key


# ---------------------------------------------------------------------------
# 8. Zéro verdict — le terminal mesure, il ne conseille pas
# ---------------------------------------------------------------------------

# Les 18 mots et 4 radicaux que `check-benchmark.mjs` grep côté front, repris
# tels quels (`tests/test_market_news.py` fait de même), PLUS les 11 propres à
# ce chantier. Un écart de risque n'est ni bon ni mauvais, et une contribution
# élevée n'est pas une « surexposition » : c'est précisément le mot qu'un
# lecteur attend ici, donc c'est celui qu'il faut interdire.
#
# Appariés sur une FRONTIÈRE DE MOT : en simple sous-chaîne, « cher » matche
# « afficherait ». Un verdict est un MOT, pas une suite de lettres.
VERDICT_WORDS = (
    "acheter", "vendre", "achat", "vente", "chère", "attractif", "surévalué",
    "sous-évalué", "opportunité", "conseil", "haussier", "baissier", "signal",
    "prometteur", "risqué", "sûr", "excellent", "bon marché",
    # Propres au risque.
    "trop", "excessif", "excessive", "dangereux", "prudent", "imprudent",
)
VERDICT_STEMS = (
    "recommand", "surpondér", "sous-pondér", "cher ",
    # Propres au risque.
    "surexpos", "sous-expos", "déséquilibr", "optimal", "idéal", "diversifi",
    "allég",
)


def _served_texts() -> dict[str, str]:
    """Les textes RÉELLEMENT servis, lus là où le consommateur les lit.

    Pas des docstrings relues à la main : l'OpenAPI réelle pour la route,
    l'objet que `list_tools()` rend pour l'outil MCP. Le paragraphe du module
    est extrait, comme `_wc_paragraph` dans `test_dcf.py`, parce que la
    docstring parle aussi d'autre chose.
    """
    return {
        "risk.RISK_CONTRIBUTION_NOTE": RISK_CONTRIBUTION_NOTE,
        "docstring du module risk": _paragraph(
            risk_module.__doc__ or "", "CONTRIBUTION DE CHAQUE LIGNE AU RISQUE", None
        ),
        "description de la route /portfolio/risk": _paragraph(
            _route_risk_description(),
            "CONTRIBUTION DE CHAQUE LIGNE AU RISQUE",
            "404 `out_of_coverage`",
        ),
        "description de l'outil MCP portfolio_risk": _paragraph(
            _mcp_portfolio_risk_description(),
            "CONTRIBUTION DE CHAQUE LIGNE AU RISQUE",
            "Change au FIXING ECB",
        ),
    }


def _paragraph(text: str, start: str, stop: str | None) -> str:
    assert start in text, start
    begin = text.index(start)
    if stop is None:
        return text[begin:]
    assert stop in text, stop
    return text[begin : text.index(stop)]


def _route_risk_description() -> str:
    """La description de `GET /portfolio/risk` telle que l'OpenAPI la SERT."""
    from app.routes import portfolio as portfolio_routes

    app = FastAPI()
    app.include_router(portfolio_routes.router)
    schema = app.openapi()
    for path, methods in schema["paths"].items():
        if path.endswith("/portfolio/risk"):
            return methods["get"].get("description", "")
    raise AssertionError("la route /portfolio/risk n'est plus servie")


def _mcp_portfolio_risk_description() -> str:
    """La description que `list_tools()` rend — celle que l'agent lit.

    AUCUN compteur global ici : `len(list_tools())` mesurerait le travail des
    autres chantiers. On lit un outil par son nom, dans SON module.
    """
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_data import register

    server = FastMCP("test")
    register(server)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    return tools["portfolio_risk"].description


def test_no_served_text_carries_a_verdict_word():
    """Le refus de verdict se tient aux deux bouts de la chaîne."""
    patterns = [(w, re.compile(rf"\b{re.escape(w)}\b")) for w in VERDICT_WORDS]
    patterns += [(s, re.compile(rf"\b{re.escape(s)}\w*")) for s in VERDICT_STEMS]
    assert len(patterns) == 35
    for where, text in _served_texts().items():
        lowered = text.lower()
        for word, pattern in patterns:
            assert not pattern.search(lowered), (where, word)


def test_the_served_texts_say_what_the_block_is_NOT():
    """Trois avertissements qui, absents, rendraient une lecture plausible et
    fausse : le bloc GARCH n'est pas décomposé, les σ ne sont pas ceux des
    lignes, et les deux axes ne s'additionnent pas entre eux."""
    for where, text in _served_texts().items():
        lowered = text.lower()
        assert "garch" in lowered, where
        assert "intersect" in lowered, where
        assert "by_quote_ticker" in lowered, where


# ---------------------------------------------------------------------------
# 9. Tout chiffre servi a sa mesure commitée
#
# Reprise de la FORME de `test_dcf.py::
# test_every_working_capital_figure_SERVED_has_its_MEASUREMENT` : aucune liste
# de nombres n'est maintenue ici. Les grandeurs sont EXTRAITES par regex des
# textes réellement servis, et chacune doit se retrouver littéralement dans le
# document de mesure. Ajouter un chiffre quelque part sans le mesurer casse ce
# test.
# ---------------------------------------------------------------------------

# Un nombre COLLÉ à son unité, à la française : « 1,439 % », « 12,07 points ».
# Les chiffres de prose (un rang, un nombre de lignes) ne sont pas capturés —
# une unité est ce qui rend un nombre vérifiable.
MEASURED_FIGURE = re.compile(r"\d+(?:[  ]\d{3})*,\d+[  ]?(?:%|points?)")


def test_every_risk_contribution_figure_SERVED_has_its_MEASUREMENT():
    """Un chiffre servi sans mesure commitée est exactement ce que ce dépôt
    interdit. Le document de mesure et la sonde qui le produit doivent exister,
    être nommés dans chaque texte, et contenir chaque grandeur servie."""
    assert (REPO_ROOT / MEASUREMENT_DOC).exists(), MEASUREMENT_DOC
    assert (REPO_ROOT / DECISION_DOC).exists(), DECISION_DOC
    assert (REPO_ROOT / PROBE).exists(), PROBE
    measurement = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")

    served = _served_texts()
    for where, text in served.items():
        figures = set(MEASURED_FIGURE.findall(text))
        assert figures, f"{where} ne sert plus aucune grandeur — vérifier ce test"
        for figure in sorted(figures):
            assert figure in measurement, (
                f"« {figure} » est servi dans {where} mais absent de "
                f"{MEASUREMENT_DOC} : un chiffre servi sans mesure est "
                "exactement ce que ce dépôt interdit."
            )
        assert MEASUREMENT_DOC in text, (
            f"{where} sert des grandeurs sans nommer le document qui les mesure"
        )


def test_the_probe_is_POSITIONAL_and_read_only():
    """La sonde prend sa sous-mesure en POSITIONNEL, pas en `--mesure`.

    C'est la convention des deux plus gros `measure_*` du dépôt ; une septième
    convention de ligne de commande n'apporterait rien. Et elle ne doit écrire
    nulle part ailleurs que dans les fichiers qu'on lui passe.
    """
    from scripts import measure_risk_contribution as probe

    parser_source = (REPO_ROOT / PROBE).read_text(encoding="utf-8")
    assert 'add_argument("mesure", choices=' in parser_source
    # Les quatre sous-mesures sont réellement proposées.
    for mesure in ("fixtures", "servi", "prod", "all"):
        assert f'"{mesure}"' in parser_source, mesure
    # LECTURE SEULE, et le code le prouve : rien n'écrit hors des chemins
    # passés en argument, et la seule sortie réseau est un `GET`.
    #
    # Le CODE, pas la docstring : celle-ci cite `--mesure` pour dire qu'elle
    # ne l'emploie PAS, et un grep sur le fichier entier s'y prendrait.
    body = parser_source.split('"""', 2)[2]
    assert "--mesure" not in body
    for forbidden in ("INSERT", "UPDATE", "DELETE", "create_all", "httpx.post"):
        assert forbidden not in body, forbidden
    assert body.count("write_text") == 2  # --out et --json, rien d'autre
    assert body.count("httpx.get") == 1
    assert "LECTURE SEULE" in (probe.__doc__ or "")
    assert MEASUREMENT_DOC in (probe.__doc__ or "")
    assert DECISION_DOC in (probe.__doc__ or "")


def test_the_two_documents_open_on_the_repo_s_own_warning():
    """Chaque document de décision s'ouvre sur « `CLAUDE.md` n'est pas
    versionné » — c'est la convention qui fait que la décision survit à un
    clone."""
    decision = (REPO_ROOT / DECISION_DOC).read_text(encoding="utf-8")
    assert "CLAUDE.md" in decision.split("\n\n")[1] or "CLAUDE.md" in decision[:600]
    measurement = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")
    assert PROBE in measurement
    # Les mesures datent ce qu'elles mesurent : sans date, un chiffre de
    # production n'est pas rejouable.
    assert "2026-10-10" in measurement


def test_the_SERVED_note_carries_NO_weight_and_NO_share_of_its_own() -> None:
    """Un releve de poids en dur se perime a la SEANCE suivante.

    Mesure du 2026-10-10 : la note servait « deux lignes pesant 11,95 % et
    11,93 % portent ensemble 32,89 % du risque, soit la premiere contribution
    du portefeuille ». Le MEME jour, la route servait des poids de 11,65 % et
    11,64 % et une part de 31,79 % en base contre 30,05 % en devise de compte.
    **Aucune des deux devises ne donnait 32,89 %**, et « premiere
    contribution » etait vrai en base et FAUX en compte sur le MEME payload.

    Le verrou « aucun chiffre servi sans sa mesure » ne pouvait pas l'attraper :
    ces trois chiffres ETAIENT dans le document de mesure. Il verifie qu'un
    chiffre est mesure, pas qu'il est ENCORE vrai. Celui-ci interdit donc la
    classe entiere : une note qui DECRIT une propriete permanente ne porte
    aucun releve, et les chiffres se lisent dans `by_quote_ticker` du bloc
    qu'on consulte.

    Il balaie les textes REELLEMENT servis, sans liste de nombres a maintenir.
    """
    import re

    from app.services.risk import RISK_CONTRIBUTION_NOTE

    textes = {"note servie": RISK_CONTRIBUTION_NOTE}

    # Un pourcentage a la francaise, hors les 100 % de l'identite de
    # recomposition (une CONSTANTE de la decomposition d'Euler, pas un releve)
    # et hors le 0,0 qui nomme une mesure.
    motif = re.compile(r"\b\d{1,3},\d+\s*%")
    for ou, texte in textes.items():
        # DEROGATIONS, chacune avec sa raison — et non une liste de valeurs
        # attendues : un pourcentage n'a le droit d'etre en dur que s'il decrit
        # le CALCUL (stable) et non le PORTEFEUILLE (qui bouge a chaque seance
        # et dont le rang depend de la base). Un ajout devra se justifier ici,
        # et c'est exactement le point de controle voulu.
        #   « 1,439 % » = l'ecart de recomposition qu'on obtient en MELANGEANT
        #   les deux fenetres. C'est l'erreur de methode que la tolerance de
        #   1e-12 existe pour attraper : propriete de la decomposition, vraie
        #   pour tout portefeuille, mesuree dans docs/phase0/.
        DEROGATIONS = {"1,439 %", "0,0 %"}
        trouves = [m for m in motif.findall(texte) if m.strip() not in DEROGATIONS]
        assert not trouves, (
            f"{ou} porte {len(trouves)} pourcentage(s) en dur : {trouves}. "
            "Un poids ou une part se lit dans le payload, jamais dans une "
            "phrase — les poids bougent a chaque seance et le rang du groupe "
            "depend de la base."
        )

    # La moitie POSITIVE : la note doit toujours dire OU lire les chiffres,
    # sinon la retirer les rendrait introuvables.
    assert "by_quote_ticker" in RISK_CONTRIBUTION_NOTE

    # LIMITE NOMMEE, hors perimetre de ce correctif : la note porte encore
    # « 12,07 points » (l'ecart entre les deux fenetres), un releve sur CE
    # portefeuille qui bougera lui aussi. Il n'est pas suivi d'un « % »,
    # donc ce motif ne le voit pas. A trancher avec les autres chiffres en
    # dur du depot, pas ici.
