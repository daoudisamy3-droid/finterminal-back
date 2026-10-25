"""Courbe des taux zone euro — logique pure, sans réseau.

Chaque test protège une décision de `docs/phase0/euro-yield-curve.md`. Les
valeurs numériques sont celles mesurées le 2026-10-22 ; ce qui est épinglé,
c'est l'INTENTION (concordance, présence/absence, alignement), pas le tirage.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.services import euro_curve as ec


# --- Le registre -------------------------------------------------------------


def test_the_registry_has_no_maturity_below_three_months():
    """Mesuré : `SR_3M` est la plus courte des 358 séries de taux au comptant.

    `/macro/us/curve` sert un 1 mois ; la courbe euro n'en a pas, et on n'en
    fabrique pas un par interpolation.
    """
    assert ec.CURVE_TENORS[0][0] == "3M"
    assert all(years >= 0.25 for _, _, years in ec.CURVE_TENORS)
    assert "1M" not in {label for label, _, _ in ec.CURVE_TENORS}


def test_the_registry_serves_both_rating_variants_and_excludes_the_third():
    """L'écart toutes notations − AAA vaut 71,93 pb au 10 ans : les deux sont
    servies. `G_N_W` est écarté — 404 sur 9 maturités sur 11, calendrier propre.
    """
    instruments = {v["instrument"] for v in ec.RATING_VARIANTS.values()}
    assert instruments == {"G_N_A", "G_N_C"}
    assert "G_N_W" not in instruments


def test_every_variant_label_names_its_rating_perimeter():
    """Règle #172 : un nom servi est une affirmation. « la courbe zone euro »
    sans son périmètre de notation est l'affirmation qui coûte 72 pb.
    """
    for variant in ec.RATING_VARIANTS.values():
        assert variant["label"]
        assert "notation" in variant["label"].lower()


def test_the_series_key_is_the_measured_sdmx_identifier():
    assert (
        ec.series_key("aaa", "SR_10Y")
        == "YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y"
    )
    assert (
        ec.series_key("all_ratings", "SR_3M")
        == "YC.B.U2.EUR.4F.G_N_C.SV_C_YM.SR_3M"
    )


def test_the_forward_family_is_never_used():
    """`IF_10Y` vaut 3,8585 contre 3,3844 pour `SR_10Y` — 47 pb sous le même
    nom de maturité. La famille forward n'entre nulle part.
    """
    assert all(dt.startswith("SR_") for _, dt, _ in ec.CURVE_TENORS)


# --- Une courbe est UNE séance -----------------------------------------------


def _hist(**by_tenor: list[tuple[date, float]]) -> dict[str, dict]:
    """Même historique pour les deux variantes, sauf mention contraire."""
    return {"aaa": dict(by_tenor), "all_ratings": dict(by_tenor)}


def test_the_curve_is_read_at_one_session_taken_on_the_reference_tenor():
    hist = _hist(
        **{
            "10Y": [(date(2026, 10, 21), 3.42), (date(2026, 10, 22), 3.3844)],
            "2Y": [(date(2026, 10, 21), 3.01), (date(2026, 10, 22), 3.0075)],
        }
    )
    curve = ec.build_euro_curve(hist)
    assert curve["as_of"] == "2026-10-22"
    for variant in curve["variants"].values():
        assert variant["curves"]["as_of"]["date"] == "2026-10-22"


def test_a_tenor_missing_at_as_of_is_null_and_named_never_borrowed():
    """Le garde-fou du §3 : l'alignement est parfait aujourd'hui, et c'est
    précisément pourquoi il faut le dire. Une valeur prise un autre jour
    mélangerait deux séances dans une même courbe.
    """
    hist = _hist(
        **{
            "10Y": [(date(2026, 10, 21), 3.42), (date(2026, 10, 22), 3.3844)],
            "2Y": [(date(2026, 10, 21), 3.01)],  # rien le 22
        }
    )
    curve = ec.build_euro_curve(hist)
    points = {
        p["tenor"]: p["value"]
        for p in curve["variants"]["aaa"]["curves"]["as_of"]["points"]
    }
    assert points["2Y"] is None
    assert "2Y" in curve["variants"]["aaa"]["curves"]["as_of"]["missing_tenors"]
    assert 3.01 not in [v for v in points.values() if v is not None]


def test_as_of_is_the_last_session_published_in_BOTH_variants():
    """Mesuré : 0 date propre à une variante sur 520 observations. La règle
    existe pour le jour où elles divergeront — prendre la date de l'une
    servirait l'autre vide sans le dire, et choisir laquelle serait une
    préférence silencieuse.
    """
    hist = {
        "aaa": {"10Y": [(date(2026, 10, 22), 3.3844), (date(2026, 10, 23), 3.37)]},
        "all_ratings": {"10Y": [(date(2026, 10, 22), 4.1037)]},
    }
    curve = ec.build_euro_curve(hist)
    assert curve["as_of"] == "2026-10-22"


def test_a_requested_date_resolves_to_the_last_session_at_or_before():
    """2026-05-01 est une fête TARGET : 13 jours ouvrés manquants mesurés sur
    deux ans. Un jour férié se résout à la séance antérieure, jamais à une
    valeur reportée depuis la suivante.
    """
    hist = _hist(
        **{
            "10Y": [(date(2026, 4, 30), 3.30), (date(2026, 5, 4), 3.33)],
        }
    )
    curve = ec.build_euro_curve(hist, requested=date(2026, 5, 1))
    assert curve["as_of"] == "2026-04-30"
    assert curve["requested_date"] == "2026-05-01"


def test_an_empty_reference_history_yields_nothing():
    assert ec.build_euro_curve({"aaa": {}, "all_ratings": {}}) is None


def test_comparison_dates_are_each_aligned_to_one_session():
    hist = _hist(
        **{
            "10Y": [
                (date(2025, 10, 22), 2.80),
                (date(2026, 9, 22), 3.20),
                (date(2026, 10, 22), 3.3844),
            ],
        }
    )
    curve = ec.build_euro_curve(hist)
    curves = curve["variants"]["aaa"]["curves"]
    assert curves["1m_ago"]["date"] == "2026-09-22"
    assert curves["1y_ago"]["date"] == "2025-10-22"


# --- Les écarts sont recalculés ----------------------------------------------


def test_spreads_are_recomputed_on_the_served_curve():
    """Recoupé 38 fois sur 38 contre les `SRS_*` publiés par la BCE, 0
    désaccord au-delà de 0,01 pb. Et `SRS_*` n'existe PAS en `G_N_C` :
    recalculer est le seul choix uniforme.
    """
    hist = _hist(
        **{
            "10Y": [(date(2026, 10, 22), 3.3844008945)],
            "3M": [(date(2026, 10, 22), 2.5875792968)],
            "2Y": [(date(2026, 10, 22), 3.0074951382)],
        }
    )
    spreads = ec.build_euro_curve(hist)["variants"]["aaa"]["spreads"]
    assert spreads["10Y_3M"] == pytest.approx(0.796822, abs=1e-6)
    assert spreads["10Y_2Y"] == pytest.approx(0.376906, abs=1e-6)


def test_a_spread_whose_leg_is_missing_is_null_never_partial():
    hist = _hist(**{"10Y": [(date(2026, 10, 22), 3.3844)]})
    spreads = ec.build_euro_curve(hist)["variants"]["aaa"]["spreads"]
    assert spreads["10Y_2Y"] is None
    assert spreads["10Y_3M"] is None


def test_each_variant_carries_its_own_spreads():
    """71,93 pb d'écart au 10 ans : un écart de pente servi sans sa variante
    serait la différence de deux taux que personne n'a identifiés.
    """
    hist = {
        "aaa": {
            "10Y": [(date(2026, 10, 22), 3.3844)],
            "2Y": [(date(2026, 10, 22), 3.0075)],
        },
        "all_ratings": {
            "10Y": [(date(2026, 10, 22), 4.1037)],
            "2Y": [(date(2026, 10, 22), 3.2935)],
        },
    }
    curve = ec.build_euro_curve(hist)
    assert curve["variants"]["aaa"]["spreads"]["10Y_2Y"] == pytest.approx(
        0.3769, abs=1e-4
    )
    assert curve["variants"]["all_ratings"]["spreads"][
        "10Y_2Y"
    ] == pytest.approx(0.8102, abs=1e-4)


# --- Le modèle est NOMMÉ ------------------------------------------------------


def test_the_payload_names_the_svensson_model_and_its_compounding():
    """La trouvaille centrale : `PROVIDER_FM_ID = SV_C_YM`. Aucune courbe euro
    cotée n'existe, donc on sert l'ajustement — mais une courbe ajustée servie
    sans le dire se lit comme une courbe cotée.
    """
    hist = _hist(**{"10Y": [(date(2026, 10, 22), 3.3844)]})
    method = ec.build_euro_curve(hist)["method"]
    assert method["provider_model"] == "SV_C_YM"
    assert "svensson" in method["model"].lower()
    assert method["compounding"] == "continuous"
    assert method["rate_type"] == "zero_coupon_spot"


def test_the_payload_states_it_is_not_comparable_to_quoted_par_yields():
    """2,81 pb au 10 ans, 6,51 pb au 20 ans contre les `PY_`, que les `DGS*`
    américains servent. Un lecteur de l'API n'a pas à ouvrir le dépôt.
    """
    hist = _hist(**{"10Y": [(date(2026, 10, 22), 3.3844)]})
    method = ec.build_euro_curve(hist)["method"]
    assert method["not_directly_comparable_to"]
    assert "par" in method["not_directly_comparable_to"].lower()


def test_the_unit_is_percent_per_annum_as_the_source_declares():
    hist = _hist(**{"10Y": [(date(2026, 10, 22), 3.3844)]})
    assert ec.build_euro_curve(hist)["unit"] == "percent_per_annum"


# --- Le Bund 10 ans ----------------------------------------------------------


def test_the_bund_is_read_at_the_curve_as_of_not_at_its_own_last_date():
    """Mesuré : le Bund porte le 2026-10-23, la courbe s'arrête au 22. Prendre
    « la dernière valeur » de chaque série mettrait un Bund du vendredi à côté
    d'une courbe du jeudi.
    """
    hist = _hist(**{"10Y": [(date(2026, 10, 22), 3.3844)]})
    bund = [(date(2026, 10, 22), 3.44), (date(2026, 10, 23), 3.39)]
    served = ec.build_euro_curve(hist, bund=bund)["bund_10y"]
    assert served["date"] == "2026-10-22"
    assert served["value"] == 3.44


def test_the_bund_own_latest_date_is_served_beside_it():
    """Comme `fx_as_of` face à `as_of` dans le bloc risque : l'écart doit être
    lisible, pas déduit.
    """
    hist = _hist(**{"10Y": [(date(2026, 10, 22), 3.3844)]})
    bund = [(date(2026, 10, 22), 3.44), (date(2026, 10, 23), 3.39)]
    served = ec.build_euro_curve(hist, bund=bund)["bund_10y"]
    assert served["source_last_date"] == "2026-10-23"


def test_a_bund_absent_at_as_of_is_null_with_its_reason_never_carried():
    hist = _hist(**{"10Y": [(date(2026, 10, 22), 3.3844)]})
    bund = [(date(2026, 10, 20), 3.48)]
    served = ec.build_euro_curve(hist, bund=bund)["bund_10y"]
    assert served["value"] is None
    assert served["unavailable_reason"] == "no_observation_at_as_of"


def test_an_absent_bund_series_is_named_not_omitted():
    hist = _hist(**{"10Y": [(date(2026, 10, 22), 3.3844)]})
    served = ec.build_euro_curve(hist, bund=None)["bund_10y"]
    assert served["value"] is None
    assert served["unavailable_reason"] == "series_unavailable"


def test_the_bund_names_its_source_and_its_own_model():
    """Lui aussi est un ajustement de Svensson, à 2 décimales contre 6 côté
    BCE : les deux ne sont pas également précis et le payload le dit.
    """
    hist = _hist(**{"10Y": [(date(2026, 10, 22), 3.3844)]})
    bund = [(date(2026, 10, 22), 3.44)]
    served = ec.build_euro_curve(hist, bund=bund)["bund_10y"]
    assert served["source"] == "bundesbank"
    assert "svensson" in served["method"]["model"].lower()
    assert served["method"]["decimals"] == 2


def test_the_bund_is_not_a_tenor_of_the_curve():
    """Deux objets du libellé, et un seul est un composite zone euro. Le Bund
    est allemand : l'insérer comme point de la courbe mélangerait un émetteur
    et un agrégat.
    """
    hist = _hist(**{"10Y": [(date(2026, 10, 22), 3.3844)]})
    bund = [(date(2026, 10, 22), 3.44)]
    curve = ec.build_euro_curve(hist, bund=bund)
    for variant in curve["variants"].values():
        values = [p["value"] for p in variant["curves"]["as_of"]["points"]]
        assert 3.44 not in values
