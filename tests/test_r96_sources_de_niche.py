"""R96 -- sources de niche, mesurees le 2026-12-27.

Aucun test ne rejoue un appel reseau : ils gardent ce que la mesure a dit.
Et l'un d'eux garde une mesure qui ne porte PAS sur un candidat, mais sur
notre propre route -- c'est le vrai resultat du lot.
"""

from __future__ import annotations

import pathlib
import re
import unicodedata

RACINE = pathlib.Path(__file__).resolve().parent.parent
PAGE = RACINE / "docs" / "parallele" / "veille" / "P6-sources-de-niche.md"


def _plie(s: str) -> str:
    """Replie les accents ET le balisage avant de comparer.

    TROIS pieges, tous trois rencontres dans ce lot :

    1. les accents -- la page ecrit « resout » avec, un test sans rougit ;
    2. le balisage -- « les **DEPOTS**, pas » ne contient pas « les depots,
       pas » ;
    3. et le plus vicieux, LA COUPURE DE LIGNE -- le document est a lignes
       courtes, donc « il porte sur\nles depots » ne contient pas « porte sur
       les depots ». Toute assertion de plusieurs mots depend alors de
       l'endroit ou l'auteur a coupe sa ligne, ce qui n'a aucun rapport avec
       ce que la page affirme.

    Un test qui cherche une phrase doit chercher LA PHRASE, jamais sa mise en
    page.
    """
    sans = unicodedata.normalize("NFKD", s)
    sans = "".join(c for c in sans if not unicodedata.combining(c))
    sans = sans.replace("*", "").replace("`", "")
    return " ".join(sans.split()).lower()


def _texte() -> str:
    return PAGE.read_text(encoding="utf-8")


# --- le livrable : zero source retenue, et c'est dit -------------------------

def test_le_lot_conclut_ZERO_source_retenue_et_l_ecrit() -> None:
    t = _plie(_texte())
    assert "zero source retenue" in t, "le verdict du lot a disparu"


def test_aucun_des_trois_n_est_une_source_primaire() -> None:
    """La condition de P6. Les trois re-presentent un publieur situe ailleurs."""
    t = _texte()
    for candidat in ("OpenInsider", "Quiver", "X"):
        assert candidat in t, f"{candidat} n'est plus nomme"
    assert "aucun des trois n'est une source primaire" in _plie(t)


# --- robots.txt lu EN PREMIER, et respecte ----------------------------------

def test_les_trois_regles_de_robots_sont_ecrites_telles_que_mesurees() -> None:
    t = _texte()
    assert "Disallow: /api/" in t, "la regle de Quiver a disparu"
    assert "Disallow: /" in t, "la regle de X a disparu"
    assert "SemrushBot" in t, "le detail du robots d'OpenInsider a disparu"


def test_aucun_chemin_interdit_n_a_ete_visite_et_la_page_le_dit() -> None:
    t = _plie(_texte())
    assert "aucun chemin interdit" in t


def test_la_page_ne_propose_AUCUN_contournement() -> None:
    t = _plie(_texte())
    interdits = ["contourner le robots", "ignorer le robots", "user-agent deguis", "bypass"]
    trouves = [m for m in interdits if m in t]
    assert not trouves, f"la page propose un contournement : {trouves}"


# --- C1 : le contenu est identique, la portee ne l'est pas -------------------

def test_la_comparaison_ligne_pour_ligne_garde_ses_CINQ_couples() -> None:
    """5 sur 5 identiques : c'est ce qui PROUVE que la source primaire est la
    meme. Sans les chiffres, l'affirmation redevient une supposition -- ce que
    la ligne de file reprochait justement a l'etat anterieur.
    """
    t = _texte()
    couples = ["142,34", "140,61", "148,00", "152,097", "136,17"]
    manquants = [c for c in couples if c not in t]
    assert not manquants, f"prix de comparaison disparus : {manquants}"
    assert "5 lignes sur 5" in t or "5 sur 5" in t


def test_l_absence_d_avantage_de_FRAICHEUR_est_mesuree_et_non_supposee() -> None:
    t = _plie(_texte())
    assert "aucun avantage de fraicheur" in t


# --- le vrai resultat : le plafond de NOTRE route ---------------------------

def test_le_plafond_de_notre_route_est_nomme_avec_sa_CONSTANTE_et_son_FICHIER() -> None:
    """Un lot qui dit « notre route tronque » sans nommer ou, oblige le suivant
    a refaire la recherche.
    """
    t = _texte()
    assert "_SMART_MONEY_MAX_FILINGS" in t
    assert "edgar.py" in t


def test_la_constante_citee_existe_VRAIMENT_et_vaut_bien_50() -> None:
    """Le seul test du lot qui lit le code : une citation qui se perime en
    silence est pire qu'une absence de citation.
    """
    source = (RACINE / "app" / "services" / "edgar.py").read_text(encoding="utf-8")
    trouve = re.search(r"_SMART_MONEY_MAX_FILINGS\s*=\s*(\d+)", source)
    assert trouve, "la constante citee par la page n'existe plus dans edgar.py"
    assert trouve.group(1) == "50", (
        f"la page mesure un plafond de 50, le code en porte {trouve.group(1)} : "
        "la mesure de portee (237 jours sur 730 demandes) est a refaire"
    )


def test_les_chiffres_de_la_troncature_sont_tous_la() -> None:
    t = _texte()
    for chiffre in ("730", "237", "filings_count", "window_truncated"):
        assert chiffre in t, f"{chiffre} a disparu de la mesure de troncature"
    assert "12 transactions sur 17" in t or "Douze transactions sur dix-sept" in t


def test_le_plafond_porte_sur_les_DEPOTS_et_pas_sur_les_transactions() -> None:
    """Le mecanisme, et non seulement son effet : 50 depots n'ont donne que 5
    transactions. Sans cela, le lot suivant releverait le plafond au hasard.
    """
    t = _plie(_texte())
    assert "porte sur les depots" in t
    assert "dix pour un" in t or "10 pour 1" in t


def test_l_achat_de_sept_actions_est_garde_avec_SES_DEUX_dates() -> None:
    """Le seul achat en deux ans, et le retard de declaration qui le rend
    invisible. Les deux dates comptent : sans celle du depot, le retard
    disparait.
    """
    t = _texte()
    assert "2025-04-14" in t, "la date de transaction a disparu"
    assert "2025-10-27" in t, "la date de DEPOT a disparu, donc le retard aussi"
    assert "107,83" in t


# --- X : paye, et jamais de carte -------------------------------------------

def test_le_tarif_de_X_est_cite_depuis_la_source_et_le_signalement_est_pose() -> None:
    t = _texte()
    assert "0,005" in t, "le tarif par ressource lue a disparu"
    assert "No subscriptions" in t, "la citation de la source a disparu"
    assert "SIGNALEMENT OBLIGATOIRE" in t


def test_la_carte_bancaire_est_refusee_en_toutes_lettres() -> None:
    """Le seul credit « gratuit » de X exige d'enregistrer une carte. C'est l'un
    des sept cas qui demandent le go de l'utilisateur, et il n'a pas ete demande
    parce qu'il n'avait pas a l'etre : mesurer ne justifie pas une carte.
    """
    t = _plie(_texte())
    assert "carte bancaire" in t
    assert "jamais" in t


# --- Quiver : intestable, et les deux portes nommees -------------------------

def test_les_DEUX_portes_fermees_de_quiver_sont_nommees() -> None:
    t = _texte()
    assert "/register/?next=pricing" in t, "la redirection mesuree a disparu"
    assert "/api/" in t


def test_quiver_est_dit_INTESTABLE_et_non_ecarte_sur_une_supposition() -> None:
    """« Je n'ai pas pu lire la grille » n'est pas « la grille dit non ».

    C'est la meme distinction que la quatrieme raison d'absence d'ISIN de R106 :
    ne pas avoir pu regarder n'est pas avoir regarde.
    """
    t = _plie(_texte())
    assert "intestable" in t
    assert "mur d'inscription" in t


def test_aucun_compte_n_a_ete_cree() -> None:
    t = _plie(_texte())
    assert "aucun compte cree" in t


# --- le fait imprevu : HTTP clair -------------------------------------------

def test_le_defaut_de_TLS_d_openinsider_est_garde() -> None:
    """Aucun critere ne l'avait prevu, et il disqualifie a lui seul : une donnee
    financiere transportee en clair est modifiable en transit.
    """
    t = _texte()
    assert "HTTP CLAIR" in t or "http clair" in t.lower()
    assert "443" in t and "80" in t
    assert "modifiable en transit" in _plie(t)


def test_ce_qui_a_ete_vu_sans_etre_mesure_est_NOMME_et_non_interprete() -> None:
    """Les marques D, M, DM de la premiere colonne n'ont aucune legende sur la
    page. Les interpreter serait inventer.
    """
    t = _texte()
    assert "`D`, `M`, `DM`" in t
    assert "je ne les interprete pas" in _plie(t)


# --- les transactions des elus restent ecartees ------------------------------

def test_la_decision_sur_les_elus_du_congres_n_est_pas_rouverte() -> None:
    t = _plie(_texte())
    assert "elus" in t and "ecart" in t
