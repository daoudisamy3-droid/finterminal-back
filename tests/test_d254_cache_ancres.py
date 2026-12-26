"""D254 (reste) — le cache d'ancres : la mesure RÉFUTE, les gardes restent.

Les quatre critères sont dans `docs/phase0/d254-cache-ancres.md`, poussés
avant toute lecture (commit `d395eedb`). Rejouables par
`python -m scripts.measure_d254_cache_ancres`.

| critère | mesuré | verdict |
|---|---|---|
| **C1** où il vit | aucun volume Railway → **éphémère**, effacé 17 à 51 fois par jour | accumulation impossible |
| **C2** croissance | **médiane 0 fichier** par lecture, 1 sur 5 émetteurs | fuite nulle |
| **C3** coût dans un processus | gain médian **2,39 s** | semblait porter |
| **C4** entre deux processus | **6,00 s contre 6,42 s de témoin** | le disque n'apporte RIEN |

Et le constat F249 annonçait « des soumissions SGML entières, sans plafond » :
le stockage local est **éteint**, et ce qui est écrit pèse 27 octets.

**Ce que ce fichier garde n'est donc pas un correctif, c'est la réfutation.**
Les deux interrupteurs qui rendraient F249 vrai — stockage local et stockage
nuage — doivent rester éteints, et aucun code du dépôt ne doit les allumer.
"""

from __future__ import annotations

import ast
import pathlib
import re

import pytest


def _sources_applicatives() -> list[pathlib.Path]:
    return [
        f
        for dossier in ("app", "scripts")
        for f in pathlib.Path(dossier).rglob("*.py")
    ]


# ---------------------------------------------------------------------------
# Les deux interrupteurs qui rendraient le constat VRAI
# ---------------------------------------------------------------------------


def test_le_stockage_LOCAL_d_edgartools_est_eteint() -> None:
    """C'est LUI qui garderait des soumissions SGML entières, pas le cache d'ancres.

    Le constat décrivait ce stockage ; il n'a jamais été allumé ici. La garde
    existe parce qu'un seul appel à `use_local_storage()` quelque part rendrait
    le constat exact, et que rien d'autre ne le dirait.
    """
    edgar = pytest.importorskip("edgar")
    assert edgar.is_using_local_storage() is False
    assert edgar.is_cloud_storage_enabled() is False


def test_AUCUN_code_du_depot_n_allume_ces_interrupteurs() -> None:
    """La garde précédente lit l'état ; celle-ci lit l'intention.

    Un test d'état passerait sur une machine où la variable n'est pas posée,
    alors même que le code l'allumerait en production. Les deux sont
    nécessaires — c'est la leçon de D251 : une constante juste et jamais
    appelée ne prouve rien, et un appel sans sa constante non plus.

    **Et ce test a d'abord été un FAUX ROUGE**, pour la raison inverse de
    l'habituelle : écrit en recherche de sous-chaîne, il a dénoncé
    `scripts/measure_d254_cache_ancres.py`, qui se contente de **LIRE**
    `EDGAR_LOCAL_DATA_DIR` par `os.getenv` pour la rapporter. Une recherche de
    texte ne distingue pas celui qui POSE une variable de celui qui la LIT —
    le même défaut que D283 a trouvé entre un producteur et un consommateur.
    D'où l'arbre syntaxique, qui, lui, distingue une lecture d'une écriture.
    """
    appels_interdits = {"use_local_storage", "enable_cloud_storage", "set_local_storage"}
    coupables: list[str] = []
    for f in _sources_applicatives():
        try:
            arbre = ast.parse(f.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:  # pragma: no cover - aucun fichier cassé attendu
            continue
        for noeud in ast.walk(arbre):
            # 1. un APPEL qui allume
            if isinstance(noeud, ast.Call):
                nom = getattr(noeud.func, "id", None) or getattr(noeud.func, "attr", None)
                if nom in appels_interdits:
                    coupables.append(f"{f.as_posix()}:{noeud.lineno} appelle {nom}()")
            # 2. une ÉCRITURE dans l'environnement, et jamais une lecture
            if isinstance(noeud, ast.Assign):
                for cible in noeud.targets:
                    if (
                        isinstance(cible, ast.Subscript)
                        and getattr(cible.value, "attr", "") == "environ"
                        and isinstance(cible.slice, ast.Constant)
                        and cible.slice.value in {"EDGAR_LOCAL_DATA_DIR", "EDGAR_USE_LOCAL_DATA"}
                    ):
                        coupables.append(f"{f.as_posix()}:{noeud.lineno} pose {cible.slice.value}")
    assert not coupables, f"le dépôt allume un stockage edgartools : {coupables}"


# ---------------------------------------------------------------------------
# Ce que la mesure a établi, et qui doit rester lisible
# ---------------------------------------------------------------------------


def test_la_mesure_porte_son_TEMOIN_et_ses_trois_processus() -> None:
    """Sans témoin, la variance du réseau de la SEC serait prise pour un gain.

    Et c'est arrivé : la première passe a conclu d'un **unique** échec à 18 s
    que le cache était portant. L'expérience à un facteur l'a réfutée — PFE
    répond en 6,11 s sur un cache vide. Le témoin est donc la pièce qui
    empêche de conclure, pas une précaution décorative.
    """
    source = pathlib.Path("scripts/measure_d254_cache_ancres.py").read_text(encoding="utf-8")
    assert source.count("subprocess.run") >= 1, "C4 se mesure entre PROCESSUS"

    # Les étapes se LISENT dans le tuple, pas par recherche de texte : la
    # première version cherchait les chaînes "A.", "B." et "C." dans le corps
    # de la fonction, et **le point de « SEC. » a suffi à valider l'étape C**
    # alors qu'on venait de la supprimer. Un jeton de deux caractères n'est
    # pas une ancre.
    arbre = ast.parse(source)
    etapes: list[str] = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.FunctionDef) and noeud.name == "c4_entre_processus":
            for sous in ast.walk(noeud):
                if isinstance(sous, ast.Assign) and any(
                    getattr(c, "id", "") == "etapes" for c in sous.targets
                ):
                    etapes = [
                        e.elts[0].value
                        for e in sous.value.elts  # type: ignore[attr-defined]
                        if isinstance(e.elts[0], ast.Constant)
                    ]
    assert len(etapes) == 3, f"l'expérience doit porter TROIS étapes, pas {len(etapes)} : {etapes}"
    assert any("temoin" in e or "témoin" in e for e in etapes), (
        "aucune étape n'est le TÉMOIN — sans lui, la variance du réseau de la "
        "SEC serait prise pour un gain du cache"
    )


def test_la_mesure_ne_touche_JAMAIS_le_cache_de_la_machine() -> None:
    """`EDGAR_CACHE_DIR` est détourné, et le répertoire est détruit à la fin.

    Mesurer ne doit pas effacer le cache de quelqu'un : une mesure
    destructrice n'est pas rejouable, et celle-ci doit l'être.
    """
    source = pathlib.Path("scripts/measure_d254_cache_ancres.py").read_text(encoding="utf-8")
    assert "tempfile.mkdtemp" in source
    assert 'os.environ["EDGAR_CACHE_DIR"]' in source
    assert "shutil.rmtree" in source
    assert "n'est jamais touche" in source or "jamais touché" in source


def test_le_script_dit_son_BUDGET_SEC() -> None:
    """Un script qui lit la SEC doit dire combien il demande, et par où.

    La sanction d'un dépassement est un ban par IP à déblocage manuel : le
    nombre d'émetteurs et le passage par le limiteur ne se déduisent pas de la
    lecture du code, ils s'annoncent.
    """
    source = pathlib.Path("scripts/measure_d254_cache_ancres.py").read_text(encoding="utf-8")
    entete = source.split('"""')[1]
    assert "Budget SEC" in entete
    assert "limiteur" in entete
    assert "martelant" in entete, "la règle « on ne mesure pas un fournisseur en le martelant »"


def test_le_plafond_dur_de_gouvernance_est_celui_du_code() -> None:
    """Le script compare le froid à 18 s : ce doit être la VRAIE borne.

    Un plafond recopié à la main se périmerait sans bruit le jour où le code
    change, et la mesure continuerait de dire « aucun franchissement ».
    """
    from app.services.edgar import GOVERNANCE_HARD_TIMEOUT_SECONDS
    from scripts.measure_d254_cache_ancres import PLAFOND_DUR

    assert PLAFOND_DUR == float(GOVERNANCE_HARD_TIMEOUT_SECONDS)


# ---------------------------------------------------------------------------
# Le débit : la question de D252 posée à la SEC
# ---------------------------------------------------------------------------


def test_le_budget_SEC_reste_sous_la_politique_du_regulateur() -> None:
    """Mesuré : 1,08 requête HTTP par jeton, donc 6,5 req/s effectives sur 10.

    C'est la question que D252 a posée à Yahoo — un de nos appels peut en
    valoir quatre — posée ici au régulateur, où la sanction est un ban par IP.
    La réponse est rassurante ET elle a une marge : le surplus d'une requête
    sur treize est compatible avec une seule redirection suivie par httpx.

    Le test garde la marge, pas le chiffre : si quelqu'un remonte le débit à
    9 req/s « puisque la SEC en autorise 10 », le surplus mesuré ferait
    dépasser, et c'est ce que la borne empêche.
    """
    from app.config import SEC_RATE_LIMIT_PER_SEC

    surplus_mesure = 13 / 12  # KO, mesuré le 2026-12-26
    politique_sec = 10.0
    assert SEC_RATE_LIMIT_PER_SEC * surplus_mesure < politique_sec, (
        "le débit réel dépasserait la politique SEC une fois le surplus compté"
    )


def test_edgartools_reste_en_mode_NORMAL_et_on_sait_ce_que_ca_veut_dire() -> None:
    """`EDGAR_ACCESS_MODE` ne règle PAS le cache — il règle le débit.

    Mesuré : le mode par défaut ouvre jusqu'à dix connexions simultanées. Ce
    n'est pas un problème ici parce que le ratio requêtes/jetons est de 1,08,
    donc notre limiteur borne bien le trafic et pas seulement les intentions —
    mais le jour où ce ratio grimpe, c'est de ce réglage qu'il faudra partir.
    """
    noyau = pytest.importorskip("edgar.core")
    assert noyau.edgar_mode.max_connections == 10
    assert noyau.edgar_mode.http_timeout == 15


# ---------------------------------------------------------------------------
# Ce que la file doit dire, et ne pas dire
# ---------------------------------------------------------------------------


def test_la_file_ne_promet_PAS_un_correctif_qui_n_existe_pas() -> None:
    """Le constat proposait « couper le cache » ; aucun interrupteur ne l'offre.

    Le seul levier supporté par edgartools est `EDGAR_CACHE_DIR`, qui DÉPLACE
    le cache sans l'éteindre. Couper reviendrait à remplacer un singleton
    privé de module — la fragilité que ce dépôt signale déjà pour les deux
    attributs privés de yfinance. Mieux vaut le dire que le promettre.
    """
    texte = pathlib.Path("docs/phase0/d254-cache-ancres.md").read_text(encoding="utf-8")

    # La section est NOMMÉE et son contenu est lu : les deux premières
    # versions cherchaient « aucun interrupteur » et « EDGAR_CACHE_DIR »
    # n'importe où dans le document, et les deux termes vivent aussi dans le
    # tableau de C1 — renommer le titre de la section ne cassait donc rien.
    titre = "### Et il n'y a AUCUN INTERRUPTEUR pour le faire"
    assert titre in texte, "la section qui dit l'absence d'interrupteur a disparu"
    section = texte.split(titre)[1].split("###")[0]
    assert "EDGAR_CACHE_DIR" in section, (
        "la section doit NOMMER le seul levier supporté, sinon le lecteur ira le chercher"
    )
    assert re.search(r"d.place", section), "elle doit dire que ce levier DÉPLACE, et n'éteint pas"
    assert "singleton" in section, "et nommer ce qu'il faudrait remplacer pour éteindre"
