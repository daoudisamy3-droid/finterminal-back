"""D289 — un conflit de la file est mécaniquement résoluble, et rien d'autre.

Critères poussés avant toute lecture (`docs/phase0/d289-pile-de-branches.md`,
commit `3e1527e9`).

**La mesure corrige les DEUX moitiés du constat :**

1. Les branches n'étaient pas empilées — les trois PR ouvertes partaient toutes
   de `origin/main` (`git merge-base --is-ancestor`). La prescription « ne plus
   jamais empiler » ne corrige donc rien : la règle était déjà tenue.
2. Le facteur est un **fichier partagé**, pas une topologie. Et le conflit tient
   en **une ligne**, un compteur dérivé : `docs/chantiers.md` fusionne tout seul
   (386 lignes de dette, zéro doublon, les deux lots marqués `LIVRÉ`).
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.format_etat_chantiers import DERIVED  # noqa: E402
from scripts.resoudre_etat_chantiers import resoudre_texte  # noqa: E402


def _bloc(nous: list[str], eux: list[str], fin: str = "\n") -> str:
    """Un bloc de conflit, dans la fin de ligne demandée.

    **`fin` existe parce que mes premiers tests ne construisaient que du LF**,
    alors que `docs/etat-chantiers.json` est sorti du dépôt en CRLF : le
    résolveur n'avait jamais été éprouvé sur la forme réelle du fichier. Le trou
    s'est vu le 2026-12-26, quand un script ad hoc écrit sur le même motif a
    échoué en production sur un `=======\\r\\n` — et je l'avais poussé sans
    vérifier. Les tests couvrent maintenant les deux formes.
    """
    return (
        f"avant{fin}<<<<<<< nous{fin}"
        + "".join(l + fin for l in nous)
        + f"======={fin}"
        + "".join(l + fin for l in eux)
        + f">>>>>>> eux{fin}apres{fin}"
    )


_COMPTEUR_A = '  { "cle": "dettes_ouvertes", "libelle": "Dettes ouvertes", "valeur": 22 },'
_COMPTEUR_B = '  { "cle": "dettes_ouvertes", "libelle": "Dettes ouvertes", "valeur": 20 },'
_DETTE = '    { "ref": "D999", "titre": "une dette", "etat": "PRÊT" },'


# ---------------------------------------------------------------------------
# Ce qu'il résout : les compteurs dérivés, et eux seuls
# ---------------------------------------------------------------------------


def test_un_conflit_de_COMPTEUR_DERIVE_est_resolu() -> None:
    """Les deux valeurs sont justes depuis leur propre base — le défaut des
    compteurs d'outils MCP de `CLAUDE.md`, transposé à la file. Le formateur les
    recalcule, donc en garder un côté ne perd rien."""
    texte, resolus, refuses = resoudre_texte(_bloc([_COMPTEUR_A], [_COMPTEUR_B]))
    assert resolus == ["dettes_ouvertes"]
    assert refuses == []
    assert "<<<<<<<" not in texte and ">>>>>>>" not in texte
    assert "avant\n" in texte and "apres\n" in texte, "le hors-conflit est intact"


@pytest.mark.parametrize("fin,nom", [("\n", "LF"), ("\r\n", "CRLF")])
def test_le_resolveur_marche_sur_LES_DEUX_fins_de_ligne(fin: str, nom: str) -> None:
    """`docs/etat-chantiers.json` sort du dépôt en CRLF, et le dépôt est MIXTE.

    Mes premiers tests ne construisaient que du LF. Le résolveur, lui, était
    juste — il `rstrip` avant de comparer le `=======` — mais rien ne le
    prouvait, et un script écrit sur le même motif a échoué en production le
    jour même. Un test qui ne couvre qu'une forme de fin de ligne ne dit rien
    de l'autre, et c'est la première ligne de `CLAUDE.md`.
    """
    texte, resolus, refuses = resoudre_texte(_bloc([_COMPTEUR_A], [_COMPTEUR_B], fin=fin))
    assert resolus == ["dettes_ouvertes"], f"en {nom} : {resolus}"
    assert refuses == []
    assert "<<<<<<<" not in texte and "=======" not in texte


def test_le_resolveur_tient_sur_le_VRAI_fichier_mis_en_conflit() -> None:
    """La forme réelle, octets compris, et pas une reconstitution.

    On prend `docs/etat-chantiers.json` tel qu'il est sur le disque, on y
    injecte le bloc de conflit exact qu'une fusion produit, et on vérifie que le
    résultat est un JSON valide. C'est le seul test qui aurait attrapé le défaut
    du 2026-12-26.
    """
    brut = (ROOT / "docs" / "etat-chantiers.json").read_bytes().decode("utf-8")
    fin = "\r\n" if "\r\n" in brut else "\n"
    ligne = next(l for l in brut.splitlines(keepends=True) if '"dettes_ouvertes"' in l)
    creux = ligne[: len(ligne) - len(ligne.lstrip())]
    corps = ligne.strip().rstrip(",")
    conflit = (
        f"<<<<<<< HEAD{fin}{creux}{corps},{fin}======={fin}"
        f"{creux}{corps.replace('99999', '0')},{fin}>>>>>>> branche{fin}"
    )
    en_conflit = brut.replace(ligne, conflit)
    assert "<<<<<<<" in en_conflit

    texte, resolus, refuses = resoudre_texte(en_conflit)
    assert resolus == ["dettes_ouvertes"] and refuses == []
    assert "<<<<<<<" not in texte
    json.loads(texte), "le résultat doit être un JSON valide"


@pytest.mark.parametrize("cle", DERIVED)
def test_CHAQUE_compteur_derive_est_resoluble(cle: str) -> None:
    """La liste est relue dans le formateur, jamais recopiée ici.

    Une clé ajoutée là-bas devient résoluble ici sans que personne y pense —
    c'est la leçon des sept fichiers de compteurs MCP, prise à l'envers.
    """
    a = f'  {{ "cle": "{cle}", "libelle": "x", "valeur": 1 }},'
    b = f'  {{ "cle": "{cle}", "libelle": "x", "valeur": 2 }},'
    _, resolus, refuses = resoudre_texte(_bloc([a], [b]))
    assert resolus == [cle] and refuses == []


# ---------------------------------------------------------------------------
# Ce qu'il REFUSE — la moitié qui fait la valeur de l'outil
# ---------------------------------------------------------------------------


def test_un_conflit_de_CONTENU_est_refuse_et_ses_marqueurs_RESTENT() -> None:
    """Un résolveur qui tranche « au mieux » est un faux vert avec un script autour."""
    texte, resolus, refuses = resoudre_texte(_bloc([_DETTE], [_DETTE.replace("une dette", "autre")]))
    assert resolus == []
    assert len(refuses) == 1
    assert "<<<<<<<" in texte, "l'humain doit voir le conflit qu'on n'a pas su trancher"


def test_un_bloc_MIXTE_est_refuse_EN_ENTIER() -> None:
    """Un compteur dérivé voisinant une vraie dette ne rend pas le bloc résoluble.

    C'est le cas le plus traître : résoudre « la partie facile » laisserait la
    dette tranchée en silence au profit d'un côté.
    """
    _, resolus, refuses = resoudre_texte(_bloc([_COMPTEUR_A, _DETTE], [_COMPTEUR_B]))
    assert resolus == [] and len(refuses) == 1


def test_une_cle_NON_derivee_est_refusee_meme_si_elle_est_dans_la_barre() -> None:
    """`pr_ouvertes` vit dans la même barre mais porte une DATE, pas un calcul.

    Le formateur refuse de la dériver (`pr_ouvertes sans date`), donc la résoudre
    ici choisirait un horodatage au hasard.
    """
    a = '  { "cle": "pr_ouvertes", "libelle": "PR ouvertes au 26/12/2026 10:00 UTC", "valeur": 3 },'
    b = '  { "cle": "pr_ouvertes", "libelle": "PR ouvertes au 26/12/2026 22:00 UTC", "valeur": 1 },'
    assert "pr_ouvertes" not in DERIVED
    _, resolus, refuses = resoudre_texte(_bloc([a], [b]))
    assert resolus == [] and len(refuses) == 1


def test_la_cle_est_LUE_par_parsing_et_jamais_cherchee_en_SOUS_CHAINE() -> None:
    """« Dettes ouvertes » et « PR ouvertes » partagent un mot.

    Chercher `"dettes_ouvertes"` en sous-chaîne dans une ligne qui ne porte que
    le libellé l'aurait classée résoluble. C'est le faux positif qui a coûté
    deux tests à D254, évité ici par un `json.loads`.
    """
    # Le piège porte la clé dérivée EXACTE — soulignés compris — dans son
    # libellé, et une clé NON dérivée dans son champ `cle`. La première version
    # écrivait « Dettes ouvertes » avec une espace et une majuscule : aucune
    # recherche en sous-chaîne ne l'aurait matchée, donc le défi ne tombait pas.
    # Un piège qui ne pique pas vaut moins que pas de piège.
    piege = (
        '  { "cle": "pr_ouvertes", "libelle": "suivi de dettes_ouvertes", "valeur": 3 },'
    )
    assert "dettes_ouvertes" in piege and '"cle": "pr_ouvertes"' in piege
    _, resolus, refuses = resoudre_texte(_bloc([piege], [piege.replace("3", "4")]))
    assert resolus == [], "la ligne a été classée sur son libellé, pas sur sa clé"
    assert len(refuses) == 1


def test_un_bloc_de_conflit_TRONQUE_est_refuse() -> None:
    """Un fichier coupé au milieu d'un conflit ne se devine pas."""
    _, resolus, refuses = resoudre_texte("avant\n<<<<<<< nous\n" + _COMPTEUR_A + "\n")
    assert resolus == [] and refuses


def test_une_ligne_ILLISIBLE_n_est_jamais_prise_pour_un_compteur() -> None:
    """Le parsing échoue, donc la ligne n'est pas dérivée : on refuse."""
    _, resolus, refuses = resoudre_texte(_bloc(["  ceci n'est pas du json,"], ["  ni cela,"]))
    assert resolus == [] and len(refuses) == 1


# ---------------------------------------------------------------------------
# L'enregistrement, et ce qu'il ne faut SURTOUT pas déclarer
# ---------------------------------------------------------------------------


def test_gitattributes_declare_le_pilote_pour_CE_fichier_seulement() -> None:
    texte = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    lignes = [l.strip() for l in texte.splitlines() if l.strip() and not l.startswith("#")]
    assert lignes == ["docs/etat-chantiers.json merge=etat-chantiers"], (
        f"une seule règle attendue, trouvé : {lignes}"
    )


def test_gitattributes_ne_declare_NI_text_NI_eol() -> None:
    """Une normalisation globale réécrirait des milliers de lignes sans rapport.

    Le dépôt tient ses fichiers Python en CRLF pur et le vérifie fichier par
    fichier ; un `* text=auto` posé « pour bien faire » casserait cette
    discipline d'un coup, et le diff serait illisible.
    """
    texte = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    corps = "\n".join(l for l in texte.splitlines() if not l.strip().startswith("#"))
    for interdit in ("text=", "eol=", "* "):
        assert interdit not in corps, f".gitattributes déclare {interdit!r}"


def test_le_caractere_NON_versionne_de_git_config_est_DIT() -> None:
    """Sans cette phrase, le prochain clone croit le garde-fou actif.

    C'est la même famille que la clé partagée du front : un garde-fou dont on
    croit qu'il protège est pire qu'un garde-fou absent.
    """
    texte = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "n'est PAS versionné" in texte or "pas versionné" in texte
    assert "git config merge.etat-chantiers.driver" in texte, "la commande doit être donnée"
    module = (ROOT / "scripts" / "resoudre_etat_chantiers.py").read_text(encoding="utf-8")
    assert "sans argument" in module, (
        "l'outil doit dire qu'il marche à la main, sans l'enregistrement"
    )


# ---------------------------------------------------------------------------
# La mesure elle-même, écrite et pas seulement appliquée
# ---------------------------------------------------------------------------


def test_le_document_dit_que_la_PRESCRIPTION_de_la_file_etait_FAUSSE() -> None:
    """« ne plus jamais empiler » ne corrige rien : la règle était déjà tenue.

    Sans cette trace, le prochain lecteur appliquera la prescription d'origine
    et croira le sujet clos, alors que le conflit reviendra à la fusion
    suivante.
    """
    # Les vérifications portent sur les DEUX affirmations, pas sur la présence
    # des mots : « chantiers.md » et « origin/main » vivent partout dans le
    # document, donc retirer la phrase qui les mesure ne cassait rien. Troisième
    # fois que ce défaut est corrigé aujourd'hui, après D290 et D288.
    doc = (ROOT / "docs" / "phase0" / "d289-pile-de-branches.md").read_text(encoding="utf-8")
    assert "fusionne tout seul" in doc, (
        "le document ne dit pas que `docs/chantiers.md` fusionne SEUL — sans cela, "
        "le prochain lecteur croira que les deux fichiers conflictent"
    )
    assert "merge-base --is-ancestor" in doc, (
        "la mesure de topologie doit être nommée : c'est elle qui réfute la "
        "prescription « ne plus jamais empiler »"
    )
    # Et la PREUVE, pas seulement son nom : une ligne par PR, avec sa base et le
    # verdict. La première version se contentait de la phrase, et le défi qui la
    # reformulait laissait le tableau en place — le test passait pour la
    # mauvaise raison, et le défi ne tombait pas.
    import re as _re

    preuves = _re.findall(r"^\| #\d+ \| `[0-9a-f]{7,10}` \| \*\*oui\*\*", doc, _re.M)
    assert len(preuves) >= 3, (
        "le document doit porter la base de CHAQUE PR ouverte et son verdict, "
        f"trouvé {len(preuves)} ligne(s) — sans elles, « la règle était déjà "
        "tenue » est une affirmation sans mesure"
    )
    assert "ne corrige donc rien" in doc or "ne corrige rien" in doc, (
        "le document doit DIRE que la prescription de la file était fausse"
    )


def test_le_resolveur_relit_DERIVED_et_ne_le_recopie_pas() -> None:
    """Deux listes de clés dérivées divergeraient sans qu'aucun test ne casse."""
    module = (ROOT / "scripts" / "resoudre_etat_chantiers.py").read_text(encoding="utf-8")
    assert "from scripts.format_etat_chantiers import DERIVED" in module
    for cle in DERIVED:
        assert f'"{cle}"' not in module.split('"""')[-1], (
            f"la clé {cle} est recopiée dans le résolveur au lieu d'être relue"
        )


def test_le_resolveur_ne_FUSIONNE_aucune_PR() -> None:
    """Le pilote fusionne ; cet outil résout un fichier, et rien d'autre."""
    # On lit les ARGUMENTS des `subprocess.run` par AST : la première version
    # cherchait la chaîne « git commit » en clair, et un
    # `["git", "commit", "-am", ...]` y échappait — les mots sont dans une liste,
    # jamais côte à côte dans le texte. Le défi ne tombait pas.
    import ast as _ast

    source = (ROOT / "scripts" / "resoudre_etat_chantiers.py").read_text(encoding="utf-8")
    interdits = {"commit", "push", "merge", "rebase", "reset", "checkout"}
    coupables: list[str] = []
    for noeud in _ast.walk(_ast.parse(source)):
        if not isinstance(noeud, _ast.Call):
            continue
        nom = getattr(noeud.func, "attr", None) or getattr(noeud.func, "id", None)
        if nom != "run":
            continue
        mots: list[str] = []
        for arg in noeud.args:
            if isinstance(arg, _ast.List):
                mots += [e.value for e in arg.elts if isinstance(e, _ast.Constant)
                         and isinstance(e.value, str)]
            elif isinstance(arg, _ast.Constant) and isinstance(arg.value, str):
                mots += arg.value.split()
        fautifs = interdits.intersection(mots)
        if fautifs:
            coupables.append(f"ligne {noeud.lineno} : {sorted(fautifs)}")
    assert not coupables, f"le résolveur lance une commande qui ÉCRIT : {coupables}"


def test_le_resolveur_tourne_sans_rien_casser_sur_le_fichier_REEL() -> None:
    """Sans conflit, il doit être un no-op qui laisse le fichier bit pour bit."""
    etat = ROOT / "docs" / "etat-chantiers.json"
    avant = etat.read_bytes()
    texte, resolus, refuses = resoudre_texte(avant.decode("utf-8"))
    assert resolus == [] and refuses == []
    assert texte.encode("utf-8") == avant, "le fichier sans conflit a été modifié"
    json.loads(texte)
