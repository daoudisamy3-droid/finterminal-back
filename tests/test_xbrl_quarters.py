"""R2-1 — le témoin trimestriel 10-Q (`app/services/xbrl_quarters.py`).

Règles : `docs/phase0/trimestriels-10q.md` (R2-0) et
`docs/phase0/trimestriels-10q-apparies.md` (R2-0b). Le rejeu final relit les
faits bruts du panel de R2-0b et doit retrouver ses comptes à l'unité.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

from app.services import xbrl_quarters as xq

ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "tests" / "fixtures" / "xbrl_quarters" / "panel-r2-0b.json.gz"
FROZEN = ROOT / "docs" / "phase0" / "trimestriels-10q-apparies-brut.json"


def _row(start, end, val, form="10-Q", filed="2025-11-01", accn="a"):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed, "accn": accn}


Q1 = _row("2025-01-01", "2025-03-31", 100)
Q2 = _row("2025-04-01", "2025-06-30", 200)
Q3 = _row("2025-07-01", "2025-09-30", 300)
H1 = _row("2025-01-01", "2025-06-30", 300)
N9 = _row("2025-01-01", "2025-09-30", 600)
FY = _row("2025-01-01", "2025-12-31", 1000, form="10-K", filed="2026-02-20")
FY24 = _row("2024-01-01", "2024-12-31", 900, form="10-K", filed="2025-02-20")


def _facts(by_tag, entity="Test Corp", cik=1):
    return {
        "cik": cik,
        "entityName": entity,
        "facts": {"us-gaap": {tag: {"units": {"USD": rows}} for tag, rows in by_tag.items()}},
    }


def _by_end(facts, concept="revenues"):
    return {p["end"]: p for p in xq.build_quarters(facts, concept)}


def test_trimestre_declare_servi_avec_son_tag_et_son_recoupement():
    q = _by_end(_facts({"Revenues": [Q1, Q2, Q3, N9, FY24, FY]}))
    assert q["2025-06-30"]["value"] == 200.0
    assert q["2025-06-30"]["mode"] == xq.REPORTED
    assert q["2025-06-30"]["tag"] == "Revenues"
    check = q["2025-06-30"]["nine_month_check"]
    assert check["status"] == xq.CHECK_CONCORDANT
    assert check["nine_months_value"] == 600.0


def test_quatrieme_trimestre_jamais_calcule():
    q = _by_end(_facts({"Revenues": [Q1, Q2, Q3, N9, FY]}))
    q4 = q["2025-12-31"]
    assert q4["value"] is None
    assert q4["reason"] == xq.FOURTH_QUARTER
    # 1 000 − 600 n'apparaît nulle part.
    assert 400.0 not in [p.get("value") for p in q.values()]


def test_exercice_sans_trimestre_servi_n_ajoute_pas_de_q4():
    q = _by_end(_facts({"Revenues": [Q1, Q2, Q3, N9, FY24, FY]}))
    assert "2024-12-31" not in q


def test_trimestre_calcule_par_cumuls_nomme_jamais_servi():
    q = _by_end(_facts({"Revenues": [Q1, H1, FY]}))
    assert q["2025-06-30"]["value"] is None
    assert q["2025-06-30"]["reason"] == xq.DERIVED_NOT_VALIDATED
    assert "mode" not in q["2025-06-30"]


def test_triplet_a_l_echelle_retire_ses_trois_trimestres_sans_les_diviser():
    q2_mille = _row("2025-04-01", "2025-06-30", 200_000)
    q = _by_end(_facts({"Revenues": [Q1, q2_mille, Q3, N9]}))
    for end in ("2025-03-31", "2025-06-30", "2025-09-30"):
        assert q[end]["value"] is None
        assert q[end]["reason"] == xq.SCALE_REFUSED
    assert q["2025-06-30"]["value_filed"] == 200_000.0


def test_trimestre_refuse_jamais_comble_par_un_tag_moins_prioritaire():
    q2_mille = _row("2025-04-01", "2025-06-30", 200_000)
    autre = _row("2025-04-01", "2025-06-30", 195)
    facts = _facts({
        "Revenues": [Q1, q2_mille, Q3, N9],
        "RevenueFromContractWithCustomerExcludingAssessedTax": [autre],
    })
    assert _by_end(facts)["2025-06-30"]["reason"] == xq.SCALE_REFUSED


def test_triplet_divergent_reste_servi_et_marque():
    n9_ecart = _row("2025-01-01", "2025-09-30", 650)
    q = _by_end(_facts({"Revenues": [Q1, Q2, Q3, n9_ecart]}))
    assert q["2025-06-30"]["value"] == 200.0
    assert q["2025-06-30"]["nine_month_check"]["status"] == xq.CHECK_DIVERGENT


def test_coalesce_par_trimestre_le_premier_tag_garde():
    ancien = _row("2010-10-01", "2010-12-31", 50, filed="2011-01-27")
    recent = _row("2025-04-01", "2025-06-30", 210)
    meme_fin = _row("2010-10-01", "2010-12-31", 49, filed="2011-01-27")
    facts = _facts({
        "Revenues": [ancien],
        "RevenueFromContractWithCustomerExcludingAssessedTax": [recent, meme_fin],
    })
    q = _by_end(facts)
    assert (q["2010-12-31"]["value"], q["2010-12-31"]["tag"]) == (50.0, "Revenues")
    assert q["2025-06-30"]["value"] == 210.0
    assert q["2025-06-30"]["tag"] == "RevenueFromContractWithCustomerExcludingAssessedTax"


def test_amendement_plus_recent_remplace_le_10q():
    amende = _row("2025-04-01", "2025-06-30", 205, form="10-Q/A", filed="2025-12-01")
    assert _by_end(_facts({"Revenues": [Q2, amende]}))["2025-06-30"]["value"] == 205.0


def test_trimestre_hors_10q_ignore():
    huit_k = _row("2025-04-01", "2025-06-30", 999, form="8-K", filed="2025-12-01")
    dix_k = _row("2025-10-01", "2025-12-31", 400, form="10-K", filed="2026-02-20")
    q = _by_end(_facts({"Revenues": [Q2, huit_k, dix_k]}))
    assert q["2025-06-30"]["value"] == 200.0
    assert "2025-12-31" not in q


KR = json.loads((PANEL.parent / "KR.json").read_text(encoding="utf-8"))


def test_premier_trimestre_de_16_semaines_servi_et_dit():
    """D235 : Kroger coupe son année en 16, 12, 12 et 12 semaines."""
    q = _by_end(KR)
    first, third = q["2026-05-23"], q["2025-11-08"]
    assert first["value"] == 46_121_000_000.0
    assert (first["start"], first["days"], first["long_quarter"]) == ("2026-02-01", 112, True)
    assert (third["days"], third["long_quarter"]) == (84, False)
    # Le premier trimestre 2025 étant lu, le neuf-mois recoupe enfin les trois.
    for end in ("2025-05-24", "2025-08-16", "2025-11-08"):
        assert q[end]["nine_month_check"]["status"] == xq.CHECK_CONCORDANT
        assert q[end]["nine_month_check"]["nine_months_value"] == 112_917_000_000.0


def test_flux_de_tresorerie_de_kroger_le_premier_trimestre_seul():
    q = _by_end(KR, "operating_cash_flow")
    assert q["2026-05-23"]["value"] == 1_774_000_000.0
    assert q["2025-08-16"]["value"] is None
    assert q["2025-08-16"]["reason"] == xq.DERIVED_NOT_VALIDATED


def test_112_jours_sans_cloture_annuelle_avant_n_est_pas_un_trimestre():
    """Société née en cours d'année : sa première période n'est pas un trimestre."""
    stub = _row("2025-02-02", "2025-05-24", 100)
    assert "2025-05-24" not in _by_end(_facts({"Revenues": [stub]}))
    year = _row("2024-02-04", "2025-02-01", 900, form="10-K", filed="2025-04-01")
    assert _by_end(_facts({"Revenues": [stub, year]}))["2025-05-24"]["value"] == 100.0


def test_quatre_mois_de_transition_ne_sont_pas_un_trimestre():
    transition = _row("2025-01-01", "2025-04-30", 100)
    assert "2025-04-30" not in _by_end(_facts({"Revenues": [FY24, transition]}))


def test_trimestre_court_garde_sa_fin_devant_un_long():
    year = _row("2024-02-04", "2025-02-01", 900, form="10-K", filed="2025-04-01")
    long = _row("2025-02-02", "2025-05-24", 160)
    court = _row("2025-03-02", "2025-05-24", 120)
    q = _by_end(_facts({"Revenues": [year, court, long]}))
    assert (q["2025-05-24"]["value"], q["2025-05-24"]["long_quarter"]) == (120.0, False)


def test_36_semaines_recoupent_trois_trimestres_de_12():
    """PepsiCo, Domino's : 252 jours, sous l'ancienne borne de 260."""
    rows = [_row("2024-12-29", "2025-03-22", 100), _row("2025-03-23", "2025-06-14", 200),
            _row("2025-06-15", "2025-09-06", 300), _row("2024-12-29", "2025-09-06", 600)]
    q = _by_end(_facts({"Revenues": rows}))
    assert q["2025-09-06"]["nine_month_check"]["status"] == xq.CHECK_CONCORDANT


def test_24_semaines_sans_trimestre_isole_nommees_jamais_servies():
    rows = [_row("2024-12-29", "2025-03-22", 100), _row("2024-12-29", "2025-06-14", 300)]
    q = _by_end(_facts({"Revenues": rows}))
    assert q["2025-06-14"]["value"] is None
    assert q["2025-06-14"]["reason"] == xq.DERIVED_NOT_VALIDATED


def test_emetteur_non_us_gaap_rien_servi():
    facts = {"cik": 2, "entityName": "IFRS SA",
             "facts": {"ifrs-full": {"Revenue": {"units": {"EUR": [
                 _row("2025-01-01", "2025-12-31", 1, form="20-F")]}}}}}
    out = xq.extract_quarters(facts)
    assert out["available"] is False
    assert out["reason"] == "not_us_gaap_usd"
    assert out["concepts"] == {}


def test_emetteur_sans_rapport_annuel_lit_sa_devise_sur_les_10q():
    out = xq.extract_quarters(_facts({"Revenues": [Q1, Q2]}))
    assert out["currency"] == "USD"
    assert out["available"] is True
    assert out["concepts"]["revenues"]["counts"][xq.REPORTED] == 2


def test_profondeur_coupe_les_plus_anciens_et_recompte():
    """R2-2 : la coupe garde les N fins les plus récentes, recompte sur la
    fenêtre servie, et dit combien il y en avait."""
    full = xq.extract_quarters(_facts({"Revenues": [Q1, Q2, Q3, N9, FY24, FY]}))
    rev = full["concepts"]["revenues"]
    assert [p["end"] for p in rev["quarters"]] == [
        "2025-12-31", "2025-09-30", "2025-06-30", "2025-03-31"]
    cut = xq.limit_depth(full, 2)
    served = cut["concepts"]["revenues"]
    assert [p["end"] for p in served["quarters"]] == ["2025-12-31", "2025-09-30"]
    assert served["counts"][xq.REPORTED] == 1
    assert served["counts"][xq.FOURTH_QUARTER] == 1
    assert served["quarter_ends_available"] == 4
    assert cut["depth"] == 2
    # L'original n'est pas touché : le jeu caché reste entier.
    assert len(full["concepts"]["revenues"]["quarters"]) == 4
    assert "quarter_ends_available" not in rev


def test_profondeur_sur_un_emetteur_hors_temoin():
    out = xq.limit_depth(xq.extract_quarters({"cik": 1, "facts": {}}), 4)
    assert out["available"] is False
    assert out["concepts"] == {}
    assert out["depth"] == 4


RESOLUTION = {"cik": "0000000002", "entity_name": "Old Corp", "evidence": {"passes": True}}

# Réorganisation en holding, comme XOM (CIK 34088 -> 2115436) : la nouvelle
# entité dépose les derniers 10-Q, comparatifs de l'an passé compris ;
# l'ancienne porte l'historique et son dernier trimestre.
NEW = _facts({"Revenues": [
    _row("2026-04-01", "2026-06-30", 260, accn="n1"),
    _row("2025-04-01", "2025-06-30", 200, accn="n1"),
]}, entity="New Holdings", cik=1)
OLD = _facts({"Revenues": [
    _row("2026-01-01", "2026-03-31", 250, accn="o2"),
    Q1, Q2, Q3, N9, FY,
]}, entity="Old Corp", cik=2)


def test_fusion_de_l_entite_qui_depose_les_comptes():
    out = xq.merge_reporting_entity(
        xq.extract_quarters(NEW), xq.extract_quarters(OLD), RESOLUTION)
    rev = {p["end"]: p for p in out["concepts"]["revenues"]["quarters"]}
    assert list(rev) == ["2026-06-30", "2026-03-31", "2025-12-31", "2025-09-30",
                         "2025-06-30", "2025-03-31"]
    assert rev["2026-06-30"]["cik"] == "0000000001"
    assert rev["2026-03-31"]["cik"] == "0000000002"
    # Trimestre commun : la table garde la main, l'accord est compté.
    assert rev["2025-06-30"]["cik"] == "0000000001"
    assert rev["2025-12-31"]["reason"] == xq.FOURTH_QUARTER
    assert out["concepts"]["revenues"]["counts"][xq.REPORTED] == 5
    src = out["cik_source"]
    assert src["merged"] is True and src["substituted"] is False
    assert src["cik"] == "0000000001"
    assert src["reporting_cik"] == "0000000002"
    assert src["overlap"] == {"quarters_compared": 1, "agreeing": 1, "contradicted": 0}
    assert src["row_columns"] == ["cik"]


def test_fusion_refusee_si_un_trimestre_commun_se_contredit():
    old = _facts({"Revenues": [_row("2025-04-01", "2025-06-30", 999), Q1]}, cik=2)
    out = xq.merge_reporting_entity(
        xq.extract_quarters(NEW), xq.extract_quarters(old), RESOLUTION)
    assert [p["end"] for p in out["concepts"]["revenues"]["quarters"]] == [
        "2026-06-30", "2025-06-30"]
    src = out["cik_source"]
    assert src["merged"] is False
    assert src["not_merged_reason"] == "overlap_contradicted"
    assert src["overlap"]["contradicted"] == 1
    assert "cik" not in out["concepts"]["revenues"]["quarters"][0]


def test_table_sans_10q_lisible_sert_l_entite_qui_depose():
    empty = xq.extract_quarters({"cik": 1, "entityName": "Shell", "facts": {}})
    out = xq.merge_reporting_entity(empty, xq.extract_quarters(OLD), RESOLUTION)
    assert out["available"] is True
    assert out["currency"] == "USD"
    assert "reason" not in out  # pas le `not_us_gaap_usd` de la table
    assert out["entity_name"] == "Shell"
    assert out["cik_source"]["merged"] is True
    assert {p["cik"] for p in out["concepts"]["revenues"]["quarters"]} == {"0000000002"}


def test_sans_resolution_la_provenance_dit_pas_de_fusion():
    out = xq.not_merged(xq.extract_quarters(NEW))
    assert out["cik_source"]["merged"] is False
    assert out["cik_source"]["substituted"] is False
    assert out["cik_source"]["cik"] == "0000000001"


def test_capex_hors_du_temoin():
    assert "capex" not in xq.QUARTER_CONCEPTS


def test_rejeu_du_panel_r2_0b():
    """Mêmes positions et mêmes tags que la lecture coalescée de R2-0b (§6.2),
    puis 162 paires déclarées concordantes sur 168 avec Yahoo."""
    raw = json.loads(gzip.decompress(PANEL.read_bytes()))
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))["panel"]
    labels = {
        "revenues": "Total Revenue",
        "net_income": "Net Income",
        "operating_income": "Total Operating Income As Reported",
        "pretax_income": "Pretax Income",
        "operating_cash_flow": "Operating Cash Flow",
    }
    assert set(raw) == set(frozen)
    positions = ok = pairs = q4 = derived = 0
    for symbol, facts in raw.items():
        out = xq.extract_quarters(facts)
        assert out["available"], symbol
        for concept, label in labels.items():
            mine = {p["end"]: p for p in out["concepts"][concept]["quarters"]}
            ref = frozen[symbol]["tenq_coalesced"][concept]
            for end, v in ref["values"].items():
                point = mine[end]
                assert point["tag"] == ref["tags"][end]
                if v["mode"] == "reported":
                    assert point["value"] == v["value"]
                else:
                    assert point["reason"] == xq.DERIVED_NOT_VALIDATED
                positions += 1
            served = {e: p["value"] for e, p in mine.items() if p.get("value") is not None}
            assert set(served) <= set(ref["values"])
            for yend, yval in (frozen[symbol]["yahoo"].get(label) or {}).items():
                if yval is None:
                    continue
                hit = [e for e in served if abs((xq._d(e) - xq._d(yend)).days) <= 7]
                if hit:
                    pairs += 1
                    ok += xq.concordant(served[hit[0]], yval)
                    continue
                reasons = {mine[e].get("reason") for e in mine
                           if abs((xq._d(e) - xq._d(yend)).days) <= 7}
                q4 += xq.FOURTH_QUARTER in reasons
                derived += xq.DERIVED_NOT_VALIDATED in reasons
    assert positions == 2491
    assert (ok, pairs) == (162, 168)
    assert (q4, derived) == (51, 27)
