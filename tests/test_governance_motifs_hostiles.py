"""D250 — quinze motifs de gouvernance gelaient l'API sur un DEF 14A piégé.

L'audit du 2026-12-19 range F14, F16, F17, F22, F23, F28, F30 à F33, F41 à F43,
F54, F55 et F172 sous ce lot. **Ses numéros de ligne portent sur le commit
`70fc5bd` et ne désignent plus rien ici** : les motifs ont été retrouvés en les
CHRONOMÉTRANT un par un, sur des entrées hostiles de longueur croissante.

Neuf motifs explosent. Le pire, `_SAID_AFTER_TITLE`, met **23 secondes sur 400
espaces** — et le `wait_for` de 18 s d'`EDGARService` n'arrête pas le fil, donc
le processus reste pris. La sonde elle-même a été bloquée : 800 espaces
dépassent 120 secondes.

**La première correction écrite était fausse, et la mesure l'a dit.** J'avais
désigné le `(?!\\n\\s*\\n)` du motif, dont le `\\s*` court sur tout le
document, et écrit `(?!\\n[^\\S\\n]*\\n)` à la place. Chronométré : **26
secondes sur 400 espaces**, soit rien de gagné. L'amplificateur est la
répétition paresseuse `{8,300}?` suivie d'un `\\s+` qui retourne en arrière sur
toute la suite d'espaces.

D'où le correctif : **borner l'ENTRÉE, et ne réécrire aucun motif** — on ne
change donc pas ce qu'ils LISENT sur les proxies réels, qu'on ne peut pas tous
essayer.

Chaque test ci-dessous est **chronométré**, et le seuil est volontairement
généreux : on ne mesure pas une performance, on vérifie qu'un ordre de grandeur
a changé. Un poste lent reste mille fois sous la barre.
"""

from __future__ import annotations

import re
import time

import pytest

from app.services import governance as G

# Un seuil qui ne dépend pas de la machine : avant correctif ces mêmes entrées
# coûtaient de 200 ms à plus de 120 SECONDES. On vérifie un ordre de grandeur,
# pas une performance — un poste lent reste cent fois sous la barre. Le pire
# cas mesuré après correctif est `_EACH_NOMINEE` à 133 ms sur mille virgules.
BUDGET_MS = 1000.0


def _chrono(fn, *a) -> tuple[object, float]:
    debut = time.perf_counter()
    valeur = fn(*a)
    return valeur, (time.perf_counter() - debut) * 1000


# --------------------------------------------------------------------------
# La borne elle-même
# --------------------------------------------------------------------------


def test_d250_cent_mille_espaces_sont_PLAFONNES_pas_ecrases() -> None:
    """**La première version écrasait, et deux tests l'ont démentie.**

    Ramener toute suite d'espaces à UN seul a fait tomber
    `test_the_advice_at_the_end_of_a_summary_line_leaves_the_title` et
    `test_a_title_beside_the_advice_of_the_board_is_read` : ce module lit
    « plusieurs espaces » comme une FRONTIÈRE DE COLONNE, c'est ainsi qu'il
    repère l'avis du conseil servi à côté d'un intitulé. « Une suite d'espaces
    ne porte aucun sens dans un proxy » était faux.
    """
    assert G.sans_suites_d_espaces(" " * 102_400) == " " * G.MAX_ESPACES_CONSECUTIFS


def test_d250_la_frontiere_de_COLONNE_survit_a_la_borne() -> None:
    """Ce que les deux tests tombés protégeaient, dit en une assertion."""
    borne = G.sans_suites_d_espaces("Proposal 3: Say on Pay        FOR")

    assert "  " in borne, (
        "deux espaces au moins doivent subsister : c'est la frontière de "
        "colonne que ce module lit pour trouver l'avis du conseil"
    )


def test_d250_les_retours_a_la_ligne_sont_PRESERVES() -> None:
    assert "\n" in G.sans_suites_d_espaces("Proposal 1\nFOR\n")
    assert G.sans_suites_d_espaces("a\n\nb") == "a\n\nb"


def test_d250_une_suite_de_retours_est_PLAFONNEE_pas_ecrasee() -> None:
    """**Même démenti, sur l'autre moitié.**

    Écraser toute suite à une seule ligne vide a fait tomber
    `test_a_condition_on_another_proposal_stays_in_the_title` : le
    remplissage de ces tests (`_FILL`) commence et finit par deux retours,
    donc deux blocs qui se suivent en produisent TROIS, et le lecteur de
    résolutions distingue cette frontière-là.
    """
    assert G.sans_suites_d_espaces("a" + "\n" * 3000 + "b") == (
        "a" + "\n" * G.MAX_RETOURS_CONSECUTIFS + "b"
    )


def test_d250_trois_retours_consecutifs_ne_sont_PAS_touches() -> None:
    """Le cas exact des trois tests tombés : deux blocs qui se suivent."""
    assert G.sans_suites_d_espaces("titre\n\n\nbloc") == "titre\n\n\nbloc"


def test_d250_un_texte_normal_n_est_PAS_modifie() -> None:
    """La borne doit être invisible sur un proxy réel.

    C'est la moitié qui compte : un correctif qui « améliore » aussi les
    entrées saines n'est pas un correctif, c'est un second lecteur.
    """
    for texte in (
        "Proposal 3: Advisory vote to approve executive compensation\nFOR\n",
        "Item 1 - Election of directors\n\nProposal 2: Ratify auditors\nFOR\n",
        "The Board recommends a vote FOR each nominee named herein.",
        "Ratify the appointment of PricewaterhouseCoopers LLP for 2026.",
    ):
        assert G.sans_suites_d_espaces(texte) == texte


def test_d250_la_borne_de_longueur_coupe_et_ne_leve_pas() -> None:
    assert len(G.borner_intitule("," * 50_000)) == G.LONGUEUR_MAX_INTITULE
    assert G.borner_intitule("") == ""
    assert G.borner_intitule("Ratify auditors") == "Ratify auditors"


# --------------------------------------------------------------------------
# Un test par motif qui explosait, avec SON entrée hostile et son chronomètre
# --------------------------------------------------------------------------

# (nom du motif, amorce hostile, coût mesuré AVANT correctif)
#
# **La liste des amorces a dû être élargie DEUX fois, et c'est la leçon de
# méthode du lot.** La première sonde essayait des espaces, des virgules, des
# chiffres et des majuscules ; elle a trouvé neuf motifs. Elle n'essayait PAS
# les retours à la ligne — et `_SAID_AT_END` met **3 345 ms sur mille
# retours**. Un dixième vecteur, invisible parce qu'il n'était pas dans la
# liste. Les amorces ci-dessous sont donc celles qui ont réellement mordu, et
# `_AMORCES_ELARGIES` rejoue le balayage complet sur chaque motif : une sonde
# qui ne cherche que ce qu'on a imaginé ne trouve que ce qu'on a imaginé.
HOSTILES = [
    ("_SAID_AFTER_TITLE", " ", "23 361 ms sur 400 caractères"),
    ("_SAID_AT_END", " ", "14 045 ms sur 1 600 caractères"),
    ("_EACH_NOMINEE", ",", "199 ms sur 1 600 caractères"),
    ("_NOTE_AFTER_NAME", "1,", "136 ms sur 1 600 caractères"),
    ("_RUNS_OVER", " ", "121 ms sur 1 600 caractères"),
    ("_OF_THE_COMPANY", " ", "98 ms sur 1 600 caractères"),
    ("_PUBLISHED_RATIO", "1", "82 ms sur 1 600 caractères"),
    ("_LISTED_ITEM", " ", "77 ms sur 1 600 caractères"),
    ("_TIMES_RATIO", "1", "69 ms sur 1 600 caractères"),
]


@pytest.mark.parametrize("nom, amorce, avant", HOSTILES)
def test_d250_le_motif_existe_toujours_sous_ce_nom(
    nom: str, amorce: str, avant: str
) -> None:
    """Si un motif est renommé, les tests suivants deviendraient muets.

    C'est le défaut même que ce lot a rencontré : le rapport désignait des
    LIGNES, le code a bougé, et plus rien ne pointait sur le bon motif.
    """
    motif = getattr(G, nom, None)

    assert isinstance(motif, re.Pattern), (
        f"{nom} a disparu ou changé de nature : relire D250 avant de supprimer "
        f"son test — il coûtait {avant} avant correctif"
    )


# Toutes les amorces qui ont été essayées, y compris celles qui ne mordaient
# pas : on rejoue le balayage COMPLET sur chaque motif, parce que l'amorce qui
# mord sur un motif n'est pas celle qui mord sur le voisin.
_AMORCES_ELARGIES = (
    " ", ",", "1,", "1", "\n", "\n ", "x ", ". ", "A ", "$ ", "( ", " \t",
    "FOR ", "page 1 ", ",\n", "a,", "-", "'", "\u00a0", " )",
)


@pytest.mark.parametrize("nom, amorce, avant", HOSTILES)
def test_d250_le_motif_borne_ne_gele_plus(nom: str, amorce: str, avant: str) -> None:
    """L'entrée hostile passée par la borne doit être instantanée."""
    motif = getattr(G, nom)
    brut = (amorce * (40_000 // len(amorce) + 1))[:40_000]
    borne = G.borner_intitule(brut)

    _, ms = _chrono(lambda: (motif.search(borne), motif.fullmatch(borne)))

    assert ms < BUDGET_MS, (
        f"{nom} met {ms:.0f} ms sur une entrée BORNÉE de {len(borne)} "
        f"caractères (coût avant correctif : {avant})"
    )


@pytest.mark.parametrize("nom, _amorce, _avant", HOSTILES)
def test_d250_AUCUNE_des_vingt_amorces_ne_gele_le_motif(
    nom: str, _amorce: str, _avant: str
) -> None:
    """Le balayage complet, et pas seulement l'amorce qui a dénoncé le motif.

    C'est ce test qui aurait trouvé le dixième vecteur du premier coup.
    """
    motif = getattr(G, nom)
    lents: list[tuple[str, float]] = []
    for amorce in _AMORCES_ELARGIES:
        brut = (amorce * (40_000 // len(amorce) + 1))[:40_000]
        borne = G.borner_intitule(brut)
        _, ms = _chrono(lambda: (motif.search(borne), motif.fullmatch(borne)))
        if ms >= BUDGET_MS:
            lents.append((amorce, ms))

    assert not lents, f"{nom} gèle sur : " + ", ".join(
        f"{a!r} ({ms:.0f} ms)" for a, ms in lents
    )


# --------------------------------------------------------------------------
# Les chemins réellement branchés
# --------------------------------------------------------------------------


def test_d250_le_ratio_publie_ne_gele_plus_sur_une_suite_d_espaces() -> None:
    _, ms = _chrono(G.published_ratios, " " * 40_000)

    assert ms < BUDGET_MS, f"published_ratios met {ms:.0f} ms"


def test_d250_le_ratio_ecrit_ne_gele_plus_sur_une_suite_d_espaces() -> None:
    _, ms = _chrono(G.written_ratios, " " * 40_000)

    assert ms < BUDGET_MS, f"written_ratios met {ms:.0f} ms"


def test_d250_le_ratio_reste_LU_sur_les_formes_reelles() -> None:
    """La borne ne doit rien retirer à la lecture. Formes mesurées au dépôt."""
    assert G.published_ratios("the ratio was 672 to 1 for fiscal 2025") == {672.0}
    assert G.published_ratios("a ratio of 1:190") == {190.0}
    assert G.published_ratios("1-to-474") == {474.0}
    # Et avec des espaces en trop — que la borne ne touche même plus sous
    # huit, mais que `\s*` du motif absorbe de toute façon :
    assert G.published_ratios("ratio was 672   to   1") == {672.0}


def test_d250_l_avis_de_colonne_ne_gele_plus_sur_un_intitule_hostile() -> None:
    _, ms = _chrono(G._without_verdict, " " * 40_000)

    assert ms < BUDGET_MS, f"_without_verdict met {ms:.0f} ms"


def test_d250_l_avis_de_colonne_est_toujours_COUPE_quand_il_doit_l_etre() -> None:
    """« SHARES AUTHORIZED FOR », lui, reste coupé : le comportement d'origine."""
    assert G._without_verdict("Say on pay FOR").strip() == "Say on pay"
    assert G._without_verdict("Ratify auditors") == "Ratify auditors"


def test_d250_la_borne_est_IDEMPOTENTE_et_ne_grandit_jamais() -> None:
    """Deux propriétés qui rendent la borne sûre à appliquer plusieurs fois.

    Elle l'est : `_without_verdict` la pose sur un titre que `_without_overflow`
    peut avoir déjà borné, et l'enveloppe 2 la pose sur le document entier.
    Sans idempotence, deux passages donneraient deux textes différents et le
    résultat dépendrait de l'ordre des appels.
    """
    cas = (
        " " * 40,
        "\n" * 40,
        "a" * 40,
        "x \n" * 40,
        "Proposal 1\n\n\nFOR\n",
        "",
        "\t" * 20 + "\n" * 20,
    )
    for texte in cas:
        assert G.sans_suites_d_espaces(G.sans_suites_d_espaces(texte)) == (
            G.sans_suites_d_espaces(texte)
        ), f"non idempotente sur {texte!r}"
        assert len(G.sans_suites_d_espaces(texte)) <= len(texte), (
            f"la borne a FAIT GROSSIR {texte!r}"
        )
        assert G.borner_intitule(G.borner_intitule(texte)) == G.borner_intitule(texte)
