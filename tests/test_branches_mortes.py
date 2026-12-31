"""R142 : le rangement des branches se teste hors réseau, sur des cas écrits."""

from datetime import datetime, timedelta, timezone

from scripts.measure_branches_mortes import ranger

MAINTENANT = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)


def _b(nom="feat/x", sha="aaa", age=timedelta(days=3), ancetre=False):
    return {"nom": nom, "sha": sha, "date": (MAINTENANT - age).isoformat(), "ancetre_de_main": ancetre}


def _pr(etat="closed", fusionnee=False, sha="aaa", numero=1):
    return {"numero": numero, "sha": sha, "etat": etat, "fusionnee": fusionnee}


def test_noms_proteges_jamais_ranges():
    for nom in ("main", "verrou-agent", "journal-agent"):
        assert ranger(_b(nom=nom), [], MAINTENANT) == "nom_protege"


def test_pr_ouverte_exclue_meme_si_une_autre_est_fusionnee():
    prs = [_pr(fusionnee=True), _pr(etat="open", numero=2)]
    assert ranger(_b(), prs, MAINTENANT) == "pr_ouverte"


def test_fusionnee_pointe_identique():
    assert ranger(_b(), [_pr(fusionnee=True)], MAINTENANT) == "fusionnee_rien_en_plus"


def test_fusionnee_pointe_ancetre_de_main():
    assert ranger(_b(sha="bbb", ancetre=True), [_pr(fusionnee=True)], MAINTENANT) == "fusionnee_rien_en_plus"


def test_fusionnee_puis_prolongee_ne_se_confond_pas_avec_la_precedente():
    assert ranger(_b(sha="bbb"), [_pr(fusionnee=True)], MAINTENANT) == "fusionnee_puis_prolongee"


def test_pr_fermee_sans_fusion():
    assert ranger(_b(), [_pr()], MAINTENANT) == "pr_fermee_sans_fusion"


def test_sans_pr_ancienne_et_recente():
    assert ranger(_b(), [], MAINTENANT) == "sans_pr"
    assert ranger(_b(age=timedelta(minutes=89)), [], MAINTENANT) == "recente_sans_pr"
    assert ranger(_b(age=timedelta(minutes=91)), [], MAINTENANT) == "sans_pr"
