"""Phase 0 du lot 7 — la logique de décision de la sonde, sans réseau.

La sonde ne peut pas tourner en session cloud (Yahoo y est refusé par le
proxy) : ce qui se teste ici, c'est qu'au jour où elle tournera, elle ne
confondra ni vide et levée, ni zéro et absence, et qu'elle appliquera les
critères écrits avant la mesure.
"""

from datetime import date

import pandas as pd

from scripts.measure_inities_hors_us import (
    ATTRIBUTES,
    MAX_MEDIAN_AGE_DAYS,
    summarise,
    verdict,
)

TODAY = date(2026, 11, 9)


def _purchases(shares, trans):
    return pd.DataFrame(
        {
            "Insider Purchases Last 6m": ["Purchases", "Sales"],
            "Shares": shares,
            "Trans": trans,
        }
    )


def test_les_six_attributs_de_la_feuille_et_leurs_dates():
    assert set(ATTRIBUTES) == {
        "major_holders",
        "institutional_holders",
        "mutualfund_holders",
        "insider_roster_holders",
        "insider_transactions",
        "insider_purchases",
    }
    assert ATTRIBUTES["insider_purchases"] is None
    assert ATTRIBUTES["institutional_holders"] == "Date Reported"


def test_une_levee_nest_pas_un_vide():
    cell = summarise("major_holders", None, "YFDataException: boom", TODAY)
    assert cell["status"] == "exception"
    assert cell["error"].startswith("YFDataException")
    assert summarise("major_holders", None, None, TODAY)["status"] == "none"
    assert summarise("major_holders", pd.DataFrame(), None, TODAY)["status"] == "empty"


def test_un_cadre_de_zeros_nest_pas_une_mesure():
    # Le défaut de netSharePurchaseActivity mesuré le 24/10 : il répond, à zéro.
    assert summarise("insider_purchases", _purchases([0, 0], [0, 0]), None, TODAY)["status"] == "zeros"
    assert summarise("insider_purchases", _purchases([None, None], [None, None]), None, TODAY)["status"] == "zeros"
    assert summarise("insider_purchases", _purchases([1200, 0], [1, 0]), None, TODAY)["status"] == "ok"


def test_la_date_la_plus_recente_et_son_age():
    frame = pd.DataFrame(
        {
            "Holder": ["A", "B"],
            "Date Reported": pd.to_datetime(["2026-06-30", "2025-12-31"]),
        }
    )
    cell = summarise("institutional_holders", frame, None, TODAY)
    assert cell == {"status": "ok", "rows": 2, "latest": "2026-06-30", "age_days": 132}


def test_criteres_ecrits_avant_la_mesure():
    ok_recent = {"status": "ok", "age_days": 100}
    ok_vieux = {"status": "ok", "age_days": MAX_MEDIAN_AGE_DAYS + 1}
    vide = {"status": "empty", "age_days": None}

    assert verdict([ok_recent, ok_recent, vide, vide], dated=True)["verdict"] == "servable"
    # Couvert mais trop vieux : pas servable.
    assert verdict([ok_vieux, ok_vieux, vide], dated=True)["verdict"] == "partiel"
    # Non daté : la couverture seule décide.
    assert verdict([ok_recent, vide], dated=False)["verdict"] == "servable"
    # Sous 20 % : refusé.
    assert verdict([ok_recent] + [vide] * 5, dated=True)["verdict"] == "refuse"
    # Les zéros comptent comme non couverts.
    zeros = {"status": "zeros", "age_days": None}
    v = verdict([zeros] * 7, dated=False)
    assert v["ok"] == 0 and v["verdict"] == "refuse" and v["statuses"] == {"zeros": 7}


def test_une_source_injoignable_ne_rend_aucun_verdict():
    # Le défaut trouvé en relisant la première trace : 31 levées sur 31
    # sortaient en `refuse`, un faux verdict sur une source jamais lue.
    levee = {"status": "exception", "age_days": None}
    v = verdict([levee] * 31, dated=True)
    assert v["verdict"] is None
    assert v["coverage"] is None
    assert v["n"] == 31 and v["answered"] == 0


def test_les_levees_sortent_du_denominateur():
    levee = {"status": "exception", "age_days": None}
    ok = {"status": "ok", "age_days": 30}
    vide = {"status": "empty", "age_days": None}
    v = verdict([levee] * 10 + [ok, vide], dated=True)
    assert v["answered"] == 2 and v["coverage"] == 0.5 and v["verdict"] == "servable"
