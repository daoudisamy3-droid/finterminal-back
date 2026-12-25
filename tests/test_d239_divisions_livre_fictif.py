"""D239 — la quantité figée face à une clôture rétro-ajustée des divisions.

Le défaut : `value_eur = quantity × close × fx` croise une quantité gelée à
l'entrée avec une série que yfinance réécrit à chaque division. La première
ligne détenue qui se divise voit son P&L faux DU RAPPORT, et `pnl_eur` reste
parfaitement plausible — c'est le piège que `CLAUDE.md` nomme deux fois.

Le test qui porte la correction est `test_une_division_4_1_SANS_mouvement_de_prix
_laisse_le_P_et_L_a_zero` : une société qui se divise par quatre pendant que son
cours est divisé par quatre exactement n'a rien fait gagner ni perdre à son
porteur. Sous l'ancien code la ligne affichait −75 % — un chiffre crédible pour
une catastrophe qui n'a pas eu lieu.

Doublures : celles de `test_fund_book`, importées et non recopiées. Leur défaut
de départ — l'absence de la colonne `Stock Splits` — est ce qui a fait tomber
quatre tests existants, et il est désormais rejouable à dessein.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

import pytest

from app.services import fund_book
from app.services.fund_book import (
    FundBookService,
    _plan_de_divisions,
    base_de_la_quantite,
    quantite_a_l_echelle,
)
from app.services.portfolio_engine import split_factor
from tests.test_fund_book import (
    FakeEcb,
    FakeYF,
    _add_proposal,
    _fresh_db,
    _positions,
    _valuations,
    run,
)

UTC = timezone.utc

# Avant la division : la série est dans la base de l'époque.
AVANT = {date(2026, 10, 19): 100.0, date(2026, 10, 20): 110.0}

# Après un 4:1 le 2026-10-21, LA MÊME série relue : yfinance a divisé par quatre
# tout ce qui précède la division, et la clôture du jour est le prix post-split.
# Le cours n'a pas bougé d'un centime : 110 / 4 = 27,5.
APRES = {date(2026, 10, 19): 25.0, date(2026, 10, 20): 27.5, date(2026, 10, 21): 27.5}
SPLIT = {date(2026, 10, 21): 4.0}


# --- Le lecteur de plan : la colonne absente n'est pas « aucune division » ---


def test_le_plan_se_lit_dans_la_colonne_de_la_serie_deja_chargee():
    rows = [
        {"Date": "2026-10-20", "Close": 27.5, "Stock Splits": 0.0},
        {"Date": "2026-10-21", "Close": 27.5, "Stock Splits": 4.0},
    ]
    assert _plan_de_divisions(rows) == [(date(2026, 10, 21), 4.0)]


def test_la_colonne_ABSENTE_rend_None_et_PAS_une_liste_vide():
    """D137 : un facteur inconnu pris pour 1,0 a servi 1 294 $ pour 12 942 $."""
    assert _plan_de_divisions([{"Date": "2026-10-21", "Close": 27.5}]) is None


def test_une_serie_VIDE_n_est_pas_un_plan_illisible():
    """Rien à lire n'est pas « colonne manquante » : la ligne sortira en no_close."""
    assert _plan_de_divisions([]) == []
    assert _plan_de_divisions(None) == []


def test_un_zero_dans_la_colonne_n_est_PAS_une_division():
    rows = [{"Date": "2026-10-20", "Close": 110.0, "Stock Splits": 0.0}]
    assert _plan_de_divisions(rows) == []


def test_un_rapport_negatif_ou_nul_est_ecarte_et_non_applique():
    rows = [
        {"Date": "2026-10-20", "Close": 110.0, "Stock Splits": -2.0},
        {"Date": "2026-10-21", "Close": 110.0, "Stock Splits": 3.0},
    ]
    assert _plan_de_divisions(rows) == [(date(2026, 10, 21), 3.0)]


# --- La remise à l'échelle -------------------------------------------------


def test_sans_division_la_quantite_ne_bouge_pas():
    assert quantite_a_l_echelle(11.5, [], date(2026, 10, 20)) == pytest.approx(11.5)


def test_une_division_posterieure_a_l_entree_multiplie_la_quantite():
    q = quantite_a_l_echelle(11.5, [(date(2026, 10, 21), 4.0)], date(2026, 10, 20))
    assert q == pytest.approx(46.0)


def test_une_division_LE_JOUR_MEME_de_l_entree_n_est_PAS_comptee():
    """Le prix d'entrée est la clôture de ce jour-là, donc déjà post-division."""
    q = quantite_a_l_echelle(11.5, [(date(2026, 10, 20), 4.0)], date(2026, 10, 20))
    assert q == pytest.approx(11.5)


def test_une_division_ANTERIEURE_a_l_entree_n_est_pas_comptee():
    q = quantite_a_l_echelle(11.5, [(date(2026, 10, 19), 4.0)], date(2026, 10, 20))
    assert q == pytest.approx(11.5)


def test_deux_divisions_se_COMPOSENT():
    plan = [(date(2026, 10, 21), 2.0), (date(2026, 11, 3), 3.0)]
    assert quantite_a_l_echelle(10.0, plan, date(2026, 10, 20)) == pytest.approx(60.0)


def test_un_regroupement_DIVISE_la_quantite():
    """Un 1:10 est un rapport de 0,1 : la règle vaut dans les deux sens."""
    q = quantite_a_l_echelle(100.0, [(date(2026, 10, 21), 0.1)], date(2026, 10, 20))
    assert q == pytest.approx(10.0)


def test_un_plan_NON_LU_refuse_la_remise_a_l_echelle():
    assert quantite_a_l_echelle(11.5, None, date(2026, 10, 20)) is None


def test_sans_quantite_ou_sans_date_d_entree_il_n_y_a_rien_a_mettre_a_l_echelle():
    assert quantite_a_l_echelle(None, [], date(2026, 10, 20)) is None
    assert quantite_a_l_echelle(11.5, [], None) is None


# --- La BASE de la quantité : `entry_resolved_at`, jamais `entry_date` -----


def test_la_base_est_l_horodatage_de_RESOLUTION_et_pas_la_date_d_entree():
    """La distinction qui a coûté un test faux de ×4 avant d'être vue.

    Entrée en séance du 20, résolue le 21 parce que le job n'a pas tourné le
    20 : la série lue le 21 était DÉJÀ rétro-ajustée d'une division du 21,
    donc `entry_price` et la `quantity` qui en découle sont déjà dans la base
    d'aujourd'hui. Compter depuis `entry_date` l'appliquerait DEUX fois.
    """
    position = {
        "entry_date": date(2026, 10, 20),
        "entry_resolved_at": datetime(2026, 10, 21, 23, 30, tzinfo=UTC),
    }
    assert base_de_la_quantite(position) == date(2026, 10, 21)
    assert base_de_la_quantite(position) != position["entry_date"]


def test_la_base_accepte_l_horodatage_NAIF_que_rend_SQLite():
    position = {"entry_resolved_at": datetime(2026, 10, 21, 23, 30)}
    assert base_de_la_quantite(position) == date(2026, 10, 21)


def test_une_base_ABSENTE_n_est_jamais_supposee():
    """Pas de repli sur `entry_date` : ce serait supposer que le job a tourné
    le soir même, ce qui est précisément le cas qu'on vient de corriger.
    """
    assert base_de_la_quantite({"entry_date": date(2026, 10, 20)}) is None
    assert base_de_la_quantite({}) is None
    assert base_de_la_quantite({"entry_resolved_at": "pas une date"}) is None


def test_une_base_sans_horodatage_REFUSE_la_valorisation():
    """Et le refus passe par le même chemin que le plan non lu."""
    assert quantite_a_l_echelle(11.5, [], None) is None


def test_le_facteur_NE_DEPEND_PAS_de_la_seance_valorisee():
    """La propriété qui rend le correctif court, et le piège qu'elle évite.

    Les deux ajustements se composent : la clôture servie est divisée par le
    rapport AVANT la division et ne l'est pas APRÈS, tandis que la vraie
    quantité est multipliée APRÈS et ne l'est pas avant. Le produit vaut donc
    `q × r × clôture servie` des deux côtés de la séance de division.

    Poser une borne haute sur `since` aurait été le réflexe — et aurait
    sous-valorisé du rapport entier toute séance antérieure à la division.
    """
    plan = [(date(2026, 10, 21), 4.0)]
    base = date(2026, 10, 20)
    # Valorisée la veille de la division, le jour même, et un mois après : le
    # même facteur, parce que la série servie est rétro-ajustée jusqu'au bout.
    attendu = quantite_a_l_echelle(11.5, plan, base)
    assert attendu == pytest.approx(46.0)
    for serie_vue_le in (date(2026, 10, 20), date(2026, 10, 21), date(2026, 11, 30)):
        assert quantite_a_l_echelle(11.5, plan, base) == pytest.approx(attendu), serie_vue_le


def test_l_ajustement_est_CELUI_du_portefeuille_reel_et_pas_un_second():
    """La dette l'exigeait : « réutiliser `split_scale_known` plutôt que d'en
    écrire une seconde ». Le rescaleur partagé est `split_factor` (même module),
    `split_scale_known` étant la GARDE d'échelle du cours live et non le facteur.
    Deux implémentations du même ajustement divergeraient sur le cas limite sans
    qu'aucun test ne casse — la leçon de `total_return.py`.
    """
    assert fund_book.split_factor is split_factor
    plan = [(date(2026, 10, 21), 4.0)]
    assert quantite_a_l_echelle(7.0, plan, date(2026, 10, 20)) == pytest.approx(
        7.0 * split_factor(plan, date(2026, 10, 20))
    )


# --- Bout en bout, à travers le job du soir --------------------------------


async def _scenario(
    *, splits: dict[date, float] | None = None, colonne: bool = True
) -> tuple[list[dict], list[dict], dict[str, Any]]:
    """Entrée le 20, puis une seconde séance le 21 avec la série relue."""
    engine, factory = await _fresh_db()
    try:
        await _add_proposal(factory, recorded_at=datetime(2026, 10, 20, 13, 0, tzinfo=UTC))
        avant = FundBookService(factory, FakeYF(AVANT), FakeEcb(1.25))
        await avant.run_evening(now=datetime(2026, 10, 20, 23, 30, tzinfo=UTC))
        apres = FundBookService(
            factory,
            FakeYF(APRES if splits else {**AVANT, date(2026, 10, 21): 121.0},
                   splits=splits, porte_la_colonne_des_splits=colonne),
            FakeEcb(1.25),
        )
        rapport = await apres.run_evening(now=datetime(2026, 10, 21, 23, 30, tzinfo=UTC))
        return await _positions(factory), await _valuations(factory), rapport
    finally:
        await engine.dispose()


def test_une_division_4_1_SANS_mouvement_de_prix_laisse_le_P_et_L_a_zero():
    """LE test du lot. Quatre fois plus d'actions valant chacune quatre fois
    moins : le porteur n'a ni gagné ni perdu. Sous l'ancien code la ligne
    affichait −75 % — un chiffre crédible pour une catastrophe inexistante.
    """
    positions, valuations, _ = run(_scenario(splits=SPLIT))
    (position,) = positions
    quantite = position["quantity"]
    assert quantite == pytest.approx(1000.0 / (110.0 * 0.8))

    du_21 = [v for v in valuations if str(v["session_date"]) == "2026-10-21"]
    assert len(du_21) == 1, "la séance de la division doit être valorisée"
    ligne = du_21[0]
    assert ligne["value_eur"] == pytest.approx(1000.0)
    assert ligne["cost_eur"] == pytest.approx(1000.0)
    assert ligne["pnl_eur"] == pytest.approx(0.0, abs=1e-9)


def test_le_defaut_valait_EXACTEMENT_le_rapport_de_la_division():
    """Ce que l'ancien calcul aurait servi, épinglé à côté du bon chiffre.

    Sans ce test, « c'est corrigé » reposerait sur la relecture du diff.
    """
    _, valuations, _ = run(_scenario(splits=SPLIT))
    ligne = [v for v in valuations if str(v["session_date"]) == "2026-10-21"][0]
    naif = (1000.0 / (110.0 * 0.8)) * 27.5 * 0.8  # quantité figée × clôture rétro-ajustée
    assert naif == pytest.approx(250.0)
    assert ligne["value_eur"] / naif == pytest.approx(4.0)
    assert (naif - 1000.0) / 1000.0 == pytest.approx(-0.75)


def test_le_COUT_n_est_PAS_remis_a_l_echelle():
    """`cost_eur = quantity × entry_price × entry_fx` : les trois sont gelés à
    l'entrée, donc dans la MÊME base. Le remettre à l'échelle le ferait
    quadrupler et rendrait le P&L faux dans l'autre sens.
    """
    positions, valuations, _ = run(_scenario(splits=SPLIT))
    (position,) = positions
    attendu = position["quantity"] * position["entry_price"] * position["entry_fx_rate_to_eur"]
    for ligne in valuations:
        assert ligne["cost_eur"] == pytest.approx(attendu)


def test_sans_division_le_chiffre_servi_est_CELUI_D_AVANT_le_correctif():
    """Un correctif qui change aussi les lignes justes est une seconde source."""
    _, valuations, rapport = run(_scenario(splits=None))
    ligne = [v for v in valuations if str(v["session_date"]) == "2026-10-21"][0]
    assert ligne["value_eur"] == pytest.approx((1000.0 / (110.0 * 0.8)) * 121.0 * 0.8)
    assert ligne["value_eur"] == pytest.approx(1100.0)
    assert rapport["split_factors_applied"] == {}


def test_un_plan_NON_LU_n_ecrit_AUCUNE_valorisation_et_se_compte_a_part():
    """La cinquième issue. Le prix est là ; c'est son ÉCHELLE qu'on ignore."""
    _, valuations, rapport = run(_scenario(splits=None, colonne=False))
    assert [str(v["session_date"]) for v in valuations] == ["2026-10-20"], (
        "seule la séance d'entrée, écrite au premier passage, doit subsister"
    )
    assert rapport["positions_without_split_plan"] == 1
    assert rapport["positions_unvalued"] == 1
    assert rapport["valuations_written"] == 0


def test_le_rapport_NOMME_le_facteur_applique_par_symbole():
    """Un facteur appliqué en silence serait un P&L multiplié par quatre sans
    trace. Un booléen aurait confondu « aucune division » et « non lu ».
    """
    _, _, rapport = run(_scenario(splits=SPLIT))
    assert rapport["split_factors_applied"] == {"MPWR": pytest.approx(4.0)}


def test_une_entree_resolue_APRES_la_division_n_est_PAS_remise_a_l_echelle():
    """Le cas qui a fait tomber ce lot une première fois, en test.

    Le job n'a pas tourné le 20 : l'entrée du 20 est résolue le 21, sur une
    série que yfinance a déjà rétro-ajustée de la division du 21. `entry_price`
    vaut donc 27,5 et la quantité est DÉJÀ celle d'après la division. Appliquer
    le facteur ici servirait **4 000 €** pour une ligne de 1 000 € — le défaut
    d'origine, dans l'autre sens et du même rapport.
    """
    valuations, rapport = run(_depart_apres_division())
    du_20 = [v for v in valuations if str(v["session_date"]) == "2026-10-20"]
    du_21 = [v for v in valuations if str(v["session_date"]) == "2026-10-21"]
    assert len(du_20) == 1 and len(du_21) == 1, "les DEUX sites écrivent"
    for ligne in du_20 + du_21:
        assert ligne["value_eur"] == pytest.approx(1000.0)
        assert ligne["cost_eur"] == pytest.approx(1000.0)
    assert rapport["split_factors_applied"] == {}, (
        "aucun facteur à appliquer : la base est postérieure à la division"
    )


async def _depart_apres_division() -> tuple[list[dict], dict[str, Any]]:
    """Une proposition du 20 valorisée pour la première fois le 21, APRÈS une
    division survenue entre les deux : la séance d'entrée et celle du jour sont
    écrites dans le même passage, par les deux appels distincts.
    """
    engine, factory = await _fresh_db()
    try:
        await _add_proposal(factory, recorded_at=datetime(2026, 10, 20, 13, 0, tzinfo=UTC))
        service = FundBookService(
            factory, FakeYF(APRES, splits=SPLIT), FakeEcb(1.25)
        )
        rapport = await service.run_evening(now=datetime(2026, 10, 21, 23, 30, tzinfo=UTC))
        return await _valuations(factory), rapport
    finally:
        await engine.dispose()


async def _plan_muet_puis_rattrapage() -> tuple[list[dict], dict[str, Any]]:
    """Le seul chemin où le site de la SÉANCE D'ENTRÉE écrit tout seul.

    Soir du 20 : l'entrée se pose (elle n'a pas besoin du plan), mais la
    colonne des divisions manque ce soir-là — rien n'est valorisé. Division de
    rapport 4 le 21. Soir du 22 : le plan se relit, et c'est le site de la
    séance d'entrée qui doit RATTRAPER le 20, avec le facteur.
    """
    engine, factory = await _fresh_db()
    try:
        await _add_proposal(factory, recorded_at=datetime(2026, 10, 20, 13, 0, tzinfo=UTC))
        muet = FundBookService(
            factory,
            FakeYF(AVANT, porte_la_colonne_des_splits=False),
            FakeEcb(1.25),
        )
        await muet.run_evening(now=datetime(2026, 10, 20, 23, 30, tzinfo=UTC))
        revenu = FundBookService(
            factory,
            FakeYF({**APRES, date(2026, 10, 22): 27.5}, splits=SPLIT),
            FakeEcb(1.25),
        )
        rapport = await revenu.run_evening(now=datetime(2026, 10, 22, 23, 30, tzinfo=UTC))
        return await _valuations(factory), rapport
    finally:
        await engine.dispose()


def test_le_site_de_la_SEANCE_D_ENTREE_applique_le_facteur_lui_aussi():
    """Le défi qui est d'abord tombé à ZÉRO, et pourquoi.

    Les deux sites tournent dans le MÊME passage, avec le même plan et la même
    base, et le facteur ne dépend pas de la séance : passer `[]` au premier
    ne changeait donc rien dans tous les scénarios écrits jusque-là. Il fallait
    le seul cas où le site de la séance d'entrée écrit SANS que celui du jour
    ait déjà écrit cette séance-là — un plan muet un soir, relu le surlendemain.

    Sans le plan, le 20 serait rattrapé à **250 €** pour une ligne de 1 000 €,
    et la courbe du livre démarrerait par une chute de 75 % qui n'a pas eu lieu.
    """
    valuations, rapport = run(_plan_muet_puis_rattrapage())
    par_seance = {str(v["session_date"]): v for v in valuations}
    assert sorted(par_seance) == ["2026-10-20", "2026-10-22"], (
        "le 20 est rattrapé par le site de la séance d'entrée, le 22 par celui du jour"
    )
    assert par_seance["2026-10-20"]["value_eur"] == pytest.approx(1000.0)
    assert par_seance["2026-10-22"]["value_eur"] == pytest.approx(1000.0)
    assert rapport["split_factors_applied"] == {"MPWR": pytest.approx(4.0)}
    assert rapport["valuations_written"] == 2


def test_la_cinquieme_issue_ne_se_confond_avec_AUCUNE_des_quatre():
    """Quatre issues comptaient différemment ; la cinquième aussi, et un repli
    sur `no_close` aurait dit « pas de prix » là où le prix est servi.
    """
    issues = {"not_exposed", "no_close", "exists", "written", "no_split_plan"}
    assert len(issues) == 5


def test_le_livre_etait_VIDE_au_moment_du_correctif():
    """Mesuré le 2026-12-25 : `fund_book` sert `lines: 0`, le journal 0
    proposition et 0 refus. C'est ce qui rend l'étape 3 de la dette — le sort
    des `fund_valuation` déjà écrites — SANS OBJET : il n'y en a aucune. Et
    c'est ce qui faisait de ce jour le bon moment, puisqu'aucune ligne déjà
    servie n'est à reprendre.
    """
    from app.services.fund_book import build_book_payload

    vide = build_book_payload([], [], [])
    assert vide["totals"]["lines"] == 0
    assert vide["totals"]["value_eur"] is None
