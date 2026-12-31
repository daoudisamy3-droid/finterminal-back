"""R137 : l'inventaire des travaux planifiés ne se lit juste que si ses trois garde-fous tiennent.

Aucune base, aucun réseau : le gel de `health` est un fichier du dépôt.
"""

from scripts.measure_inventaire_travaux import SECONDE_ETAPE, construire


def test_le_critere_tient_sur_le_code_et_le_gel():
    m = construire()
    assert m["problemes"] == []
    assert m["nb_jeux"] == 30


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
