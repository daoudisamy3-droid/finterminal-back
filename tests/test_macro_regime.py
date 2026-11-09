"""Lot 10a — l'axe stress : probabilités FILTRÉES, et rien d'inventé.

Hors réseau : la série est simulée avec une graine fixe, à deux régimes de
variance connus. Ce qui se teste ici n'est pas la justesse de l'estimateur — il
vient de statsmodels — mais que le module serve la base qu'il annonce, nomme le
régime agité au lieu de le supposer, et refuse plutôt que d'inventer.
"""

import numpy as np
import pytest

from app.services.macro_regime import (
    CALM,
    MIN_OBSERVATIONS,
    PROBABILITY_BASIS,
    REASON_INSUFFICIENT,
    REGIME_THRESHOLD,
    STRESSED,
    stress_regime,
)

SEED = 20261109


def _two_regime_series(n: int = 400, tail_stressed: bool = True) -> list[tuple[str, float]]:
    """Une série à deux régimes de variance, le second dix fois plus agité.

    La dernière moitié est le régime agité quand `tail_stressed`, pour que le
    test puisse vérifier le régime de la DERNIÈRE observation.
    """
    rng = np.random.default_rng(SEED)
    calme = rng.normal(0.0, 0.2, size=n // 2)
    agite = rng.normal(0.0, 2.0, size=n - n // 2)
    values = np.concatenate([calme, agite] if tail_stressed else [agite, calme])
    return [(f"2000-01-{i % 28 + 1:02d}", float(v)) for i, v in enumerate(values)]


def test_the_probabilities_served_are_the_FILTERED_ones_and_say_so():
    """La décision qui porte tout le module : les lissées voient le futur.

    Mesuré le 2026-11-09 : elles réétiquettent 2,33 % des dates sur NFCI et
    6,81 % sur INDPRO, avec des écarts jusqu'à 0,87.
    """
    out = stress_regime(_two_regime_series())
    assert out["probability_basis"] == PROBABILITY_BASIS == "filtered"
    assert out["unavailable_reason"] is None
    assert out["converged"] is True
    # Une probabilité par observation, et la série est servie pour qu'on puisse
    # recouper : une probabilité seule ne se vérifie pas.
    assert len(out["series"]) == out["observations"]
    assert all(0.0 <= row["stress_probability"] <= 1.0 for row in out["series"])


def test_the_STRESSED_regime_is_the_one_with_the_LARGEST_variance():
    """L'optimiseur numérote dans l'ordre où il trouve : si on ne lisait pas les
    variances, l'étiquette changerait de sens d'un ajustement à l'autre sans
    qu'aucun test ne casse."""
    out = stress_regime(_two_regime_series())
    variances = out["variances"]
    assert out["stressed_regime_index"] == int(np.argmax(variances))
    # Les deux variances sont bien distinctes : le modèle a séparé les régimes.
    assert max(variances) > 4 * min(variances)


def test_the_regime_of_the_LAST_observation_follows_the_series():
    """Série dont la fin est agitée → `stressed` ; dont la fin est calme →
    `calm`. C'est le contrôle qui autorise à servir ce champ."""
    agitee = stress_regime(_two_regime_series(tail_stressed=True))
    assert agitee["regime"] == STRESSED
    assert agitee["stress_probability"] > REGIME_THRESHOLD

    calme = stress_regime(_two_regime_series(tail_stressed=False))
    assert calme["regime"] == CALM
    assert calme["stress_probability"] <= REGIME_THRESHOLD


def test_a_TOO_SHORT_series_is_refused_with_its_reason():
    out = stress_regime(_two_regime_series(n=MIN_OBSERVATIONS - 2))
    assert out["stress_probability"] is None
    assert out["regime"] is None
    assert out["unavailable_reason"] == REASON_INSUFFICIENT
    assert out["series"] == []


def test_rows_without_a_value_are_not_counted_as_observations():
    """Une date sans valeur n'est pas une observation : elle sort du compte, elle
    n'est ni remplacée par zéro ni reportée de la veille."""
    rows = _two_regime_series()
    rows.insert(10, ("2000-02-01", None))
    rows.insert(11, ("2000-02-02", float("nan")))
    out = stress_regime(rows)
    assert out["observations"] == len(rows) - 2


def test_the_payload_carries_NO_verdict_word():
    """`calm` et `stressed` nomment les deux états du MODÈLE. Aucun mot de
    jugement de marché, aucune direction, aucune recommandation — même doctrine
    que `/quality`, qui ne dit jamais « zone de détresse »."""
    out = stress_regime(_two_regime_series())
    blob = repr(out).lower()
    for mot in (
        "risk_on", "risk_off", "crise", "crash", "danger", "achat", "vente",
        "buy", "sell", "bullish", "bearish", "recommand",
    ):
        assert mot not in blob


def test_the_threshold_is_the_estimators_convention_not_a_house_number():
    """0,5 : la probabilité marginale franchit la moitié ou non. Les seuils des
    autres axes sont un arbitrage, posé en ticket et pas dans le code."""
    assert REGIME_THRESHOLD == pytest.approx(0.5)
