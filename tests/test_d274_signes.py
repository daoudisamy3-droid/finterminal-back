"""D274 — deux conventions de SIGNE, mesurées sur les données du dépôt.

L'impôt de la CVM et le capex XBRL sont deux défauts LATENTS : rien ne les lit
aujourd'hui sur un chemin servi. Ils sont corrigés parce qu'ils sont INVISIBLES
— un taux d'impôt nul sur un émetteur bénéficiaire et un flux libre trop haut
sont deux nombres que personne ne vient vérifier.

La mesure complète est dans `docs/phase0/d274-signes.md`.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app.services import cvm_facts, info_amounts

FIXTURES = Path(__file__).parent / "fixtures" / "cvm"

PETROBRAS = "33000167000101"
ALPARGATAS = "61079117000105"


def load(vintage: int) -> dict:
    return json.loads((FIXTURES / f"dfp_{vintage}.json").read_text(encoding="utf-8"))


def collect(vintages: tuple[int, ...] = (2024, 2025)) -> cvm_facts.Collector:
    """Rejoue l'ordre exact de l'ingestion : millésimes croissants, `con` puis `ind`."""
    collector = cvm_facts.Collector()
    for vintage in sorted(vintages):
        payload = load(vintage)
        collector.note_documents(vintage, payload["index"])
        for statement in cvm_facts.STATEMENTS:
            for scope in cvm_facts.SCOPES:
                collector.begin(vintage, statement, scope)
                for row in payload["statements"].get(f"{statement}_{scope}", []):
                    collector.feed(row)
    return collector


@pytest.fixture(scope="module")
def collector() -> cvm_facts.Collector:
    return collect()


# ---------------------------------------------------------------------------
# (1) L'impôt de la CVM : la convention est RETOURNÉE
# ---------------------------------------------------------------------------


def test_l_impot_de_Petrobras_est_servi_POSITIF(collector: cvm_facts.Collector) -> None:
    """Le point le plus concret de la dette, sur la fixture qu'elle nomme.

    La CVM publie `3.08` à −17 721 000 milliers de BRL pour l'exercice 2024.
    XBRL et Yahoo écrivent une charge d'impôt POSITIVE. Si cette assertion
    tombe, c'est que la convention n'est plus retournée à l'écriture.
    """
    facts = collector.fundamentals(PETROBRAS)
    points = facts["concepts"]["income_tax"]["series"]
    assert points, "Petrobras doit porter une charge d'impôt"
    for point in points:
        assert point["value"] > 0, (
            f"impôt servi NÉGATIF sur {point['end']} : {point['value']:,.0f}. "
            "La CVM écrit une charge en négatif, XBRL en positif — "
            "`Account.negate` doit retourner le sens à l'écriture."
        )


def test_le_taux_d_impot_de_Petrobras_est_PLAUSIBLE(
    collector: cvm_facts.Collector,
) -> None:
    """Le défaut ne se voit pas sur l'impôt seul, il se voit sur le TAUX.

    C'est ce taux qui part dans `quality_scores.roic` et
    `dcf.effective_tax_rate`, tous deux bornés à [0 ; 0,5]. Un taux négatif y
    devient ZÉRO, donc un NOPAT égal à l'EBIT entier. Mesuré : le ROIC sortait
    surévalué de +41,80 % et +47,88 % sur les deux exercices de la fixture.

    La borne haute de 50 % n'est pas resserrée ici : le taux statutaire
    brésilien est de 34 %, mais un exercice à report déficitaire peut
    légitimement dépasser, et ce test protège le SIGNE, pas le niveau.
    """
    facts = collector.fundamentals(PETROBRAS)
    tax = {p["end"]: p["value"] for p in facts["concepts"]["income_tax"]["series"]}
    pretax = {
        p["end"]: p["value"] for p in facts["concepts"]["pretax_income"]["series"]
    }
    communs = sorted(set(tax) & set(pretax))
    assert communs, "aucun exercice ne porte les deux postes"
    for end in communs:
        if pretax[end] <= 0:
            continue  # un exercice déficitaire porte un crédit, voir plus bas
        taux = tax[end] / pretax[end]
        assert 0.0 < taux < 0.5, (
            f"taux d'impôt {taux:.2%} sur {end} — hors de [0 ; 50 %], donc "
            "ramené à une borne par /quality et /dcf, qui servent alors un "
            "NOPAT faux sans rien dire."
        )


def test_un_CREDIT_d_impot_reste_NEGATIF_apres_retournement(
    collector: cvm_facts.Collector,
) -> None:
    """La négation ne force pas un signe : elle retourne un SENS.

    C'est ce qui sépare `-value` d'un `abs()`. La même fixture porte `3.08` à
    **+217 383** en face d'un avant-impôt de **−2 084 867**, donc une PERTE :
    c'est un CRÉDIT d'impôt, et la CVM l'écrit positif parce que sa convention
    met les charges en négatif. Dans la convention XBRL un crédit s'écrit
    négatif. `-value` le rend bien à −217 383.

    Un `abs()` l'aurait rendu à +217 383, c'est-à-dire une CHARGE : le dépôt
    aurait servi un impôt payé là où l'émetteur en a reçu un.

    ALPARGATAS PORTE LE CAS, et il se lit sur la CHAÎNE. Première rédaction de
    ce test : il asserait `-217_383 == -217_383` en dur, donc il passait aussi
    bien avec `abs()` qu'avec `-value` — le défi l'a montré à ZÉRO test tombé.
    Un test qui recopie la transformation teste ma copie, pas le code.
    """
    facts = collector.fundamentals(ALPARGATAS)
    points = {
        pt["end"]: pt["value"]
        for pt in facts["concepts"]["income_tax"]["series"]
    }
    pretax = {
        pt["end"]: pt["value"]
        for pt in facts["concepts"]["pretax_income"]["series"]
    }
    assert points, "Alpargatas doit porter une ligne d'impôt"
    credits = [e for e in points if pretax.get(e, 0.0) < 0]
    assert credits, (
        "la fixture doit porter au moins un exercice DÉFICITAIRE chez "
        f"Alpargatas, sinon ce test ne prouve rien — avant-impôt : {pretax}"
    )
    for end in credits:
        assert points[end] < 0, (
            f"{end} : avant-impôt {pretax[end]:,.0f} (une PERTE) et impôt servi "
            f"{points[end]:,.0f}. Un impôt POSITIF sur une perte se lit comme "
            "une charge payée là où l'émetteur a reçu un crédit : c'est "
            "exactement ce qu'`abs()` aurait produit."
        )
    assert cvm_facts.ACCOUNT_MAP["income_tax"].negate is True


def test_la_convention_est_DECLAREE_sur_le_concept_et_sur_LUI_SEUL() -> None:
    """Déclarée dans `ACCOUNT_MAP`, pas testée sur le nom de la clé.

    Et un seul concept la porte : retourner un poste de plus serait un choix à
    mesurer, pas un effet de bord d'une garde trop large.
    """
    retournes = sorted(
        nom for nom, acc in cvm_facts.ACCOUNT_MAP.items() if acc.negate
    )
    assert retournes == ["income_tax"], retournes
    # Les postes voisins de la DRE gardent leur signe : un résultat
    # avant impôt NÉGATIF est une perte réelle, pas une convention.
    assert cvm_facts.ACCOUNT_MAP["pretax_income"].negate is False
    assert cvm_facts.ACCOUNT_MAP["assets"].negate is False


def test_le_resultat_avant_impot_de_Petrobras_reste_POSITIF(
    collector: cvm_facts.Collector,
) -> None:
    """Le contre-test du précédent : la négation n'a pas débordé.

    Si `negate` s'appliquait à tous les postes de la DRE, celui-ci tomberait.
    """
    facts = collector.fundamentals(PETROBRAS)
    points = facts["concepts"]["pretax_income"]["series"]
    assert points
    for point in points:
        assert point["value"] > 0, (point["end"], point["value"])


def test_les_actifs_de_Petrobras_restent_POSITIFS(
    collector: cvm_facts.Collector,
) -> None:
    """Et le bilan non plus n'a pas bougé."""
    facts = collector.fundamentals(PETROBRAS)
    points = facts["concepts"]["assets"]["series"]
    assert points
    for point in points:
        assert point["value"] > 0, (point["end"], point["value"])


# ---------------------------------------------------------------------------
# (2) Le capex : un négatif est une ANOMALIE DE SIGNE, pas un net
# ---------------------------------------------------------------------------


def _ttm(operating: float, capex: float) -> dict:
    """Une fenêtre douze mois prouvée, réduite à ses deux postes.

    `basis` est obligatoire : `trailing_reason` le lit pour savoir si la
    fenêtre s'appuie sur un exercice clos. Le découvrir a coûté un essai.
    """
    return {
        "end": "2025-12-31",
        "concepts": {
            "operating_cash_flow": {"value": operating, "basis": "trailing_twelve"},
            "capex": {"value": capex, "basis": "trailing_twelve"},
        },
    }


UNTIL = date(2026, 1, 1)


def test_un_capex_POSITIF_est_soustrait() -> None:
    """Le cas normal, et le seul que XBRL publie : un paiement."""
    out = info_amounts.trailing_free_cash_flow(_ttm(1_000.0, 300.0), UNTIL)
    assert out["freeCashflow"] == 700.0
    assert out["freeCashflow_unavailable_reason"] is None


def test_un_capex_NUL_passe() -> None:
    """Zéro n'est pas une anomalie : un émetteur peut n'avoir rien investi."""
    out = info_amounts.trailing_free_cash_flow(_ttm(1_000.0, 0.0), UNTIL)
    assert out["freeCashflow"] == 1_000.0
    assert out["freeCashflow_unavailable_reason"] is None


def test_un_capex_NEGATIF_est_REFUSE_en_se_nommant() -> None:
    """Le défaut : la soustraction devient une ADDITION.

    Sans garde, `1 000 − (−300)` rend **1 300**, soit un flux libre plus haut
    que le flux d'exploitation lui-même — et un P/FCF d'autant plus bas, donc
    un titre d'autant plus « bon marché ». Les quatre tags `us-gaap` et les
    deux `ifrs-full` de la chaîne sont tous des PAIEMENTS, publiés positifs :
    un négatif est un balisage retourné, pas un solde de cessions.
    """
    out = info_amounts.trailing_free_cash_flow(_ttm(1_000.0, -300.0), UNTIL)
    assert out["freeCashflow"] is None, (
        f"flux libre servi à {out['freeCashflow']} — c'est 1 000 + 300, "
        "une addition déguisée en soustraction."
    )
    assert (
        out["freeCashflow_unavailable_reason"] == info_amounts.CAPEX_SIGN_REVERSED
    )


def test_le_refus_NOMME_plutot_que_de_corriger_en_silence() -> None:
    """`abs()` aurait rendu le bon nombre sans jamais dire qu'il avait corrigé.

    Ce serait décider qu'on sait mieux que la source ce qu'elle voulait dire,
    sur la foi d'un seul signe. La raison servie dit QUOI et OÙ.
    """
    assert info_amounts.CAPEX_SIGN_REVERSED == "capex_sign_reversed_at_source"
    out = info_amounts.trailing_free_cash_flow(_ttm(1_000.0, -300.0), UNTIL)
    # Ni la valeur corrigée, ni la valeur gonflée.
    assert out["freeCashflow"] not in (700.0, 1_300.0)


def test_une_raison_ANTERIEURE_garde_la_priorite() -> None:
    """Un poste absent se dit avant un signe retourné.

    L'ordre compte : une fenêtre sans investissements publiés n'a pas de
    problème de signe, elle n'a pas de capex du tout. Annoncer
    `capex_sign_reversed_at_source` là serait une fausse piste.
    """
    # Le capex doit être NÉGATIF pour que la garde PUISSE se déclencher, sinon
    # le test passe quoi qu'il arrive — et le défi l'a montré à ZÉRO test tombé :
    # première rédaction, le capex était à `None`, donc `(None or 0) < 0` était
    # faux et l'ordre n'était jamais mis à l'épreuve.
    ttm = _ttm(1_000.0, -300.0)
    ttm["concepts"]["operating_cash_flow"] = {
        "value": None, "basis": None, "reason": "concept_absent"
    }
    # `basis` est TOUJOURS posé par `xbrl_ttm`, même à `None` et même sur une
    # cellule qui porte une raison : `trailing_reason` le lit sans garde. Une
    # cellule sans `basis` ne vient donc pas de la vraie chaîne, et l'omettre
    # ici testait mon faux payload, pas le code.
    out = info_amounts.trailing_free_cash_flow(ttm, UNTIL)
    assert out["freeCashflow"] is None
    assert out["freeCashflow_unavailable_reason"] == "concept_absent", (
        "une fenêtre sans flux d'exploitation publié n'a pas de problème de "
        "signe : annoncer `capex_sign_reversed_at_source` serait une fausse "
        "piste, et enverrait chercher la panne au mauvais endroit."
    )


def test_la_garde_ne_LEVE_jamais_sur_un_capex_manquant() -> None:
    """Le contrat de la fonction : « Ne lève jamais », les ratios restent servis."""
    ttm = _ttm(1_000.0, 0.0)
    ttm["concepts"]["capex"] = {"basis": None, "reason": "concept_absent"}
    out = info_amounts.trailing_free_cash_flow(ttm, UNTIL)
    assert out["freeCashflow"] is None
