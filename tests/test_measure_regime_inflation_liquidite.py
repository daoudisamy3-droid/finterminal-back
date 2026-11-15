"""Lot 10c-0 — les trois pièces de la règle écrite avant la mesure.

`docs/phase0/regime-inflation-liquidite.md` §0 : transformation lue dans
`rate_like`, variation annuelle sans report, épisodes = franchissements
montants de la médiane, et la règle qui tranche la base.
"""

from datetime import date

from scripts.measure_regime_inflation_liquidite import (
    MIN_EPISODES,
    SERIES,
    annual_change,
    decide,
    episodes,
    rate_like,
)


def test_la_transformation_se_lit_dans_le_registre():
    assert rate_like("BREAKEVEN_5Y") is True
    assert rate_like("FED_BALANCE_SHEET") is False
    assert rate_like("RESERVES") is False
    for key in ("CPI", "CORE_CPI", "PCE", "M2", "NET_LIQUIDITY"):
        assert rate_like(key) is False


def test_un_mois_absent_ecarte_le_point_sans_report():
    # Octobre 2025 n'existe pas dans CPIAUCSL : octobre 2026 n'a pas de variation.
    obs = [
        (date(2025, 9, 1), 100.0),
        (date(2025, 11, 1), 101.0),
        (date(2026, 9, 1), 103.0),
        (date(2026, 10, 1), 104.0),
        (date(2026, 11, 1), 104.03),
    ]
    out = dict(annual_change(obs, "monthly"))
    assert out[date(2026, 9, 1)] == 3.0
    assert date(2026, 10, 1) not in out
    assert round(out[date(2026, 11, 1)], 6) == 3.0


def test_hebdomadaire_compare_au_meme_jour_de_semaine():
    obs = [(date(2025, 11, 12), 200.0), (date(2026, 11, 11), 210.0)]
    assert dict(annual_change(obs, "weekly")) == {date(2026, 11, 11): 5.0}


def test_un_episode_est_un_franchissement_montant():
    assert episodes([1, 3, 1, 3, 1], 2) == 2
    # Un point égal à la médiane ne change pas de côté.
    assert episodes([1, 2, 1, 2, 3], 2) == 1
    # Partir au-dessus ne compte pas.
    assert episodes([3, 3, 1], 2) == 0


def test_la_regle_prend_la_fenetre_commune_seulement_si_chaque_serie_suffit():
    def eps(c: int, h: int) -> dict:
        return {"C": {"episodes": c}, "H": {"episodes": h}}

    table = {k: eps(MIN_EPISODES, 20) for _a, k, _s, _f in SERIES}
    table["M2"] = eps(MIN_EPISODES - 1, 19)
    d = decide(table)
    assert d["inflation"]["base"] == "C" and d["inflation"]["shared_base"]
    assert d["liquidity"]["base"] == "H" and not d["liquidity"]["shared_base"]
    assert d["liquidity"]["few_episodes"] == []
