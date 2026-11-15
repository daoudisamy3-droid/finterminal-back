"""Lot 10c-1a — inflation et liquidité : une coordonnée, son passé, et rien d'inventé.

Hors réseau : séries synthétiques à valeur connue. Ce qui se teste ici est la
règle de la Phase 0 (`docs/phase0/regime-inflation-liquidite.md`) : la
transformation lue dans le registre, la base fixée par axe, l'absence nommée,
et aucun verdict.
"""

import json
import math
from datetime import date, timedelta

from app.services.macro_inflation_liquidity import (
    AXES,
    BASE_COMMON,
    BASE_FULL,
    COMMON_WINDOW_START,
    MIN_EPISODES,
    REASON_EMPTY_BASE,
    REASON_NO_ANNUAL_CHANGE,
    REASON_NO_OBSERVATION,
    REASON_YEAR_AGO_MISSING,
    annual_change,
    describe_axes,
    episodes,
)
from app.services.multpl import describe_position


def _monthly(start: date, values: list[float]) -> list[tuple[date, float]]:
    out = []
    y, m = start.year, start.month
    for v in values:
        out.append((date(y, m, 1), v))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def _weekly(start: date, values: list[float]) -> list[tuple[date, float]]:
    return [(start + timedelta(days=7 * i), v) for i, v in enumerate(values)]


def _daily(start: date, values: list[float]) -> list[tuple[date, float]]:
    return [(start + timedelta(days=i), v) for i, v in enumerate(values)]


def test_les_dix_series_de_la_phase_0_et_leur_axe():
    assert {k: a for a, keys in AXES.items() for k in keys} == {
        "CPI": "inflation", "CORE_CPI": "inflation", "PCE": "inflation",
        "BREAKEVEN_5Y": "inflation", "BREAKEVEN_10Y": "inflation",
        "FORWARD_INFLATION_5Y5Y": "inflation",
        "NET_LIQUIDITY": "liquidity", "FED_BALANCE_SHEET": "liquidity",
        "RESERVES": "liquidity", "M2": "liquidity",
    }
    # §1.3 : la règle à 10 épisodes a tranché le 2026-11-15, base figée.
    assert MIN_EPISODES == 10
    assert COMMON_WINDOW_START == {"inflation": date(2003, 1, 2)}


def test_variation_annuelle_mensuelle_et_hebdomadaire():
    m = _monthly(date(2020, 1, 1), [100.0 + i for i in range(13)])
    assert annual_change(m, "monthly") == [(date(2021, 1, 1), 12.0)]
    w = _weekly(date(2020, 1, 1), [200.0] * 52 + [210.0])
    # t − 364 jours, même jour de semaine.
    assert annual_change(w, "weekly") == [(date(2020, 1, 1) + timedelta(days=364), 5.0)]


def test_une_valeur_absente_un_an_avant_ecarte_le_point_sans_report():
    m = _monthly(date(2020, 1, 1), [100.0 + i for i in range(14)])
    del m[1]  # 2020-02 absent : 2021-02 n'a pas de variation annuelle
    out = annual_change(m, "monthly")
    assert [d for d, _ in out] == [date(2021, 1, 1)]


def test_episodes_franchissements_montants_de_la_mediane():
    assert episodes([1, 3, 1, 3, 2, 3], 2) == 2  # 2 = médiane, ne change pas de côté
    assert episodes([3, 1, 3], 2) == 1
    assert episodes([1, 1, 1], 2) == 0


def test_un_taux_se_percentile_en_niveau_sur_la_fenetre_commune():
    start = date(2002, 12, 1)
    vals = [float(i % 7) for i in range(400)]
    raw = {"BREAKEVEN_5Y": _daily(start, vals)}
    row = describe_axes(raw)["inflation"]["series"]["BREAKEVEN_5Y"]
    base = [(d, v) for d, v in raw["BREAKEVEN_5Y"] if d >= date(2003, 1, 2)]
    expected = describe_position(
        [{"date": d.isoformat(), "value": v} for d, v in base], vals[-1]
    )
    assert row["quantity"] == "level"
    assert row["value"] == vals[-1]
    assert row["date"] == raw["BREAKEVEN_5Y"][-1][0].isoformat()
    assert row["percentile"] == expected["percentile"]
    assert row["n"] == len(base)
    assert row["first_date"] == "2003-01-02"
    assert row["base"] == BASE_COMMON


def test_un_indice_de_prix_se_percentile_en_variation_annuelle():
    raw = {"CPI": _monthly(date(2001, 1, 1), [100.0 * 1.002 ** i for i in range(60)])}
    row = describe_axes(raw)["inflation"]["series"]["CPI"]
    assert row["quantity"] == "annual_change_pct"
    # 1,002^12 − 1 = 2,4266 %, constant : chaque point vaut la valeur lue.
    assert abs(row["value"] - 2.4266) < 1e-3
    # Base commune : les variations de 2002 sont hors de la fenêtre.
    assert row["first_date"] == "2003-02-01"
    assert row["n"] == 60 - 12 - 13


def test_la_liquidite_se_percentile_sur_toute_son_histoire():
    raw = {"M2": _monthly(date(1990, 1, 1), [1000.0 + i for i in range(48)])}
    axis = describe_axes(raw)["liquidity"]
    assert axis["base"] == BASE_FULL
    assert axis["shared_base"] is False
    assert axis["common_window_start"] is None
    row = axis["series"]["M2"]
    assert row["first_date"] == "1991-01-01"
    assert row["n"] == 36
    assert row["base"] == BASE_FULL


def test_l_axe_inflation_dit_qu_il_partage_sa_base():
    axis = describe_axes({})["inflation"]
    assert axis["base"] == BASE_COMMON
    assert axis["shared_base"] is True
    assert axis["common_window_start"] == "2003-01-02"


def test_variation_annuelle_absente_au_dernier_mois_servie_au_precedent_et_nommee():
    # Le cas d'octobre 2025 du CPI : le niveau d'octobre 2026 existe, sa
    # variation annuelle non.
    pts = _monthly(date(2024, 1, 1), [100.0 + i for i in range(36)])
    pts = [p for p in pts if p[0] != date(2025, 10, 1)]
    row = describe_axes({"CORE_CPI": pts})["inflation"]["series"]["CORE_CPI"]
    assert row["latest_observation_date"] == "2026-12-01"
    assert row["date"] == "2026-12-01"
    assert row["latest_unavailable_reason"] is None
    pts2 = [p for p in pts if p[0] <= date(2026, 10, 1)]
    row2 = describe_axes({"CORE_CPI": pts2})["inflation"]["series"]["CORE_CPI"]
    assert row2["latest_observation_date"] == "2026-10-01"
    assert row2["date"] == "2026-09-01"
    assert row2["latest_unavailable_reason"] == REASON_YEAR_AGO_MISSING
    assert row2["value"] is not None


def test_serie_absente_rend_null_nomme_sans_toucher_les_autres():
    raw = {"M2": _monthly(date(1990, 1, 1), [1000.0 + i for i in range(48)])}
    liq = describe_axes(raw)["liquidity"]["series"]
    absent = liq["RESERVES"]
    assert absent["unavailable_reason"] == REASON_NO_OBSERVATION
    for k in ("value", "date", "percentile", "n", "first_date", "episodes", "few_episodes"):
        assert absent[k] is None
    assert liq["M2"]["unavailable_reason"] is None
    assert liq["M2"]["percentile"] is not None


def test_serie_trop_courte_pour_une_variation_annuelle():
    raw = {"PCE": _monthly(date(2010, 1, 1), [100.0] * 6)}
    row = describe_axes(raw)["inflation"]["series"]["PCE"]
    assert row["unavailable_reason"] == REASON_NO_ANNUAL_CHANGE
    assert row["value"] is None and row["percentile"] is None
    assert row["latest_observation_date"] == "2010-06-01"


def test_inflation_avant_la_fenetre_seulement_rend_null():
    raw = {"CPI": _monthly(date(1990, 1, 1), [100.0 + i for i in range(36)])}
    row = describe_axes(raw)["inflation"]["series"]["CPI"]
    assert row["percentile"] is None
    assert row["unavailable_reason"] == REASON_EMPTY_BASE


def test_peu_d_episodes_est_nomme_sans_retirer_le_percentile():
    # Une variation annuelle monotone ne franchit jamais sa médiane en montant.
    raw = {"RESERVES": _weekly(date(2005, 1, 5), [100.0 + i for i in range(120)])}
    row = describe_axes(raw)["liquidity"]["series"]["RESERVES"]
    assert row["episodes"] == 0
    assert row["few_episodes"] is True
    assert row["percentile"] is not None


def test_beaucoup_d_episodes():
    vals = [2.0 + math.sin(i / 5.0) for i in range(400)]
    raw = {"BREAKEVEN_10Y": _daily(date(2003, 1, 2), vals)}
    row = describe_axes(raw)["inflation"]["series"]["BREAKEVEN_10Y"]
    assert row["episodes"] >= MIN_EPISODES
    assert row["few_episodes"] is False


def test_aucun_verdict_dans_le_payload():
    raw = {"CPI": _monthly(date(2001, 1, 1), [100.0 * 1.002 ** i for i in range(60)])}
    text = json.dumps(describe_axes(raw), ensure_ascii=False).lower()
    for mot in ("élev", "eleve", "haut", "tendu", "signal", "regime", "régime"):
        assert mot not in text, mot
