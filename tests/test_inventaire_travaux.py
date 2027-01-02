"""R137 : l'inventaire des travaux planifiés ne se lit juste que si ses trois garde-fous tiennent.

Aucune base, aucun réseau : le gel de `health` est un fichier du dépôt.
"""

from scripts.measure_inventaire_travaux import SECONDE_ETAPE, construire


def test_le_critere_tient_sur_le_code_et_le_gel():
    m = construire()
    assert m["problemes"] == []
    # 38 : `futures_curve` (R171), seconde étape de `valuation_multiples`, entrée après le gel.
    # 37 : `usgs_minerals` (R162), troisième étape de `worldbank_wdi`, entrée après le gel.
    # 36 : `faostat_production` (R154), quatrième étape de `bis`, entrée après le gel.
    # 35 : `fao_food_prices` (R152), troisième étape de `bis`, entrée après le gel.
    # 34 : `climat_oni` (R151), seconde étape de `bis`, entrée après le gel.
    # 33 : `eia_coal` (R149-5b), seconde étape de `worldbank_wdi`, entrée après
    # le gel. 32 : `imf_fiscal` (R149-1), entré après le gel comme le suivant, avant la
    # création de son service cron. 31 : `source_call_hours` (D310-2a), écrit par le service API lui-même,
    # a sa décision écrite et n'est pas encore dans le gel de production.
    assert m["nb_jeux"] == 38


def test_un_jeu_hors_gel_est_nomme_et_sa_decision_ecrite():
    m = construire()
    ligne = next(l for l in m["lignes"] if l["jeu"] == "source_call_hours")
    assert ligne["decision_ecrite"].startswith("ecrit par le service API")
    assert ligne["trous"] == []
    assert any("`source_call_hours` : absent du gel" in c for c in m["constats"])


def test_chaque_travail_a_cron_a_un_ecart_et_un_seuil_plus_long():
    for ligne in construire()["lignes"]:
        if ligne["cron"]:
            assert ligne["ecart_max_jours"] is not None, ligne["jeu"]
            assert ligne["seuil_jours"] > ligne["ecart_max_jours"], ligne["jeu"]


def test_une_seconde_etape_est_toujours_dans_son_travail_parent():
    from app.services.scheduled_refresh import JOBS

    for jeu, (parent, etape) in SECONDE_ETAPE.items():
        assert etape in [s[0] for s in JOBS[parent].steps], jeu


def test_un_echec_et_un_passage_manque_sont_nommes():
    constats = " ".join(construire()["constats"])
    assert "`exclusions` : dernier passage en ECHEC" in constats
    assert "`discovery_metrics_market_bvmf` : le passage attendu n'est PAS constate" in constats
