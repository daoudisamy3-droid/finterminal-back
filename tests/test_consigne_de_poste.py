"""L'ossature d'une consigne de poste est un CONTRÔLE, pas un gabarit.

POURQUOI. La fiche `docs/parallele/veille/P8-FinRobot.md` tire de ce depot une
lecon que ce fichier applique : ses champs `requires_data` / `requires_tools` /
`requires_skills` sont la bonne forme de la matrice poste x outil, mais ils sont
« parsed but not enforced » depuis le 31/03/2026. UN DROIT DECLARE QUE RIEN NE
VERIFIE EST PIRE QU'UN DROIT ABSENT : il rassure a tort.

Donc l'ossature n'est pas livree comme un modele a recopier librement. Chaque
fichier de `docs/postes/` doit porter ses cinq blocs, l'echelle du depot et les
quatre regles dures communes, et ne doit porter AUCUN mot de verdict. Ce qui
n'est pas verifiable ici n'est pas ecrit dans l'ossature -- mieux vaut quatre
blocs tenus que cinq dont un decoratif.
"""

import re
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
POSTES = RACINE / "docs" / "postes"
OSSATURE = POSTES / "_ossature.md"
JOURNAL = RACINE / "app" / "services" / "fund_journal.py"

#: Les cinq blocs, dans l'ordre. Le titre est reconnu par son numero, pas par sa
#: formulation : une consigne doit pouvoir reecrire son intitule sans casser le
#: controle, mais pas en sauter un.
BLOCS = ("Bloc 1", "Bloc 2", "Bloc 3", "Bloc 4", "Bloc 5")

#: Les quatre regles dures communes, reconnues par leur noyau et non par leur
#: phrase entiere : la prose est coupee a 80 colonnes.
REGLES_COMMUNES = (
    "n'écris aucun chiffre toi-même",
    "aucun verdict d'achat ou de vente",
    "nommes l'hypothèse porteuse",
    "prétends pas avoir consulté une source",
)

#: Le vocabulaire que la doctrine refuse dans une sortie de poste. Il est ICI, en
#: un seul endroit, et pas recopie dans chaque consigne.
#:
#: MESURE DU 2026-12-27 : **dix-sept** fichiers de `tests/` portent deja leur
#: propre liste de vocabulaire proscrit, de 4 a 54 termes, sous **cinq** noms de
#: constante (`_FORBIDDEN`, `FORBIDDEN_WORDS`, `FORBIDDEN_PATTERNS`,
#: `FORBIDDEN_COMPARISONS`, `FORBIDDEN`), sans source commune. Les migrer n'est
#: PAS de ce lot : chacune est taillee pour son payload (`contango` n'a de sens
#: que pour le VIX, `overbought` que pour les cones). Mais aucune n'est recopiee
#: ici non plus -- cette liste ne couvre que les consignes de poste.
VERDICTS_PROSCRITS = (
    "bullish", "bearish", "overbought", "oversold",
    "strong buy", "acheter", "à acheter", "vendre ce",
    "nous recommandons", "je recommande",
)

#: Les consignes, sans le gabarit.
def _consignes() -> list[Path]:
    return sorted(p for p in POSTES.glob("*.md") if p.name != "_ossature.md")


def _plat(chemin: Path) -> str:
    return " ".join(chemin.read_text(encoding="utf-8").split())


def test_l_ossature_existe_et_porte_ses_cinq_blocs():
    assert OSSATURE.exists(), "le gabarit de référence est absent"
    plat = _plat(OSSATURE)
    for bloc in BLOCS:
        assert bloc in plat, f"{bloc} absent du gabarit"


def test_il_existe_au_moins_deux_consignes():
    """Un controle sur zero fichier serait vert et creux."""
    consignes = _consignes()
    assert len(consignes) >= 2, (
        f"seulement {len(consignes)} consigne(s) : le contrôle ne mesure presque rien"
    )


@pytest.mark.parametrize("consigne", _consignes(), ids=lambda p: p.name)
def test_chaque_consigne_porte_les_cinq_blocs_DANS_L_ORDRE(consigne):
    texte = consigne.read_text(encoding="utf-8")
    positions = []
    for bloc in BLOCS:
        i = texte.find(bloc)
        assert i >= 0, f"{consigne.name} : {bloc} absent"
        positions.append(i)
    assert positions == sorted(positions), (
        f"{consigne.name} : les blocs ne sont pas dans l'ordre — un poste qui "
        "conclut avant d'avoir dit son droit de s'abstenir n'a pas ce droit"
    )


@pytest.mark.parametrize("consigne", _consignes(), ids=lambda p: p.name)
def test_chaque_consigne_nomme_son_cas_de_sortie(consigne):
    """Le bloc 3 sans cas de sortie fabrique un avis quand la preuve manque."""
    plat = _plat(consigne)
    assert "ABSTENTION" in plat, (
        f"{consigne.name} : aucun cas de sortie nommé. C'est exactement ce que "
        "le judge_agent de FinRobot interdit, et ce que nous refusons de lui "
        "reprendre"
    )


@pytest.mark.parametrize("consigne", _consignes(), ids=lambda p: p.name)
def test_chaque_consigne_porte_les_quatre_regles_dures_communes(consigne):
    plat = _plat(consigne)
    manquantes = [r for r in REGLES_COMMUNES if r not in plat]
    assert not manquantes, f"{consigne.name} : règles dures absentes {manquantes}"


@pytest.mark.parametrize("consigne", _consignes(), ids=lambda p: p.name)
def test_chaque_consigne_porte_une_regle_PROPRE_a_son_poste(consigne):
    """Un poste sans regle propre ne se distingue d'aucun autre."""
    plat = _plat(consigne)
    # Le repli `or "propre à ce poste" in plat` captait « (Question propre à ce poste.) »
    # du BLOC 2, donc une consigne pouvait perdre toutes ses règles propres du bloc 5 et
    # passer quand même. Un défi l'a montré. Seul le marqueur CAPITALISÉ du bloc 5 compte,
    # et il en faut DEUX : une seule règle propre se confond avec une reformulation des
    # règles communes.
    assert plat.count("Propre à ce poste") >= 2, (
        f"{consigne.name} : moins de deux règles propres à ce poste dans le bloc 5 "
        f"(trouvé {plat.count('Propre à ce poste')}) — un poste sans règle propre ne "
        "se distingue d'aucun autre"
    )


@pytest.mark.parametrize("consigne", _consignes(), ids=lambda p: p.name)
def test_aucune_consigne_ne_porte_un_mot_de_verdict(consigne):
    """La doctrine ne conseille pas. Une consigne non plus.

    Les citations des dépôts d'origine emploient ces mots pour dire qu'on les
    ÉCARTE : elles vivent donc dans le gabarit et dans les fiches de veille, pas
    dans une consigne. Ce test porte sur les consignes seules.
    """
    bas = consigne.read_text(encoding="utf-8").lower()
    trouves = [m for m in VERDICTS_PROSCRITS if m in bas]
    # « aucun verdict d'achat ou de vente » est la règle elle-même, pas un verdict.
    trouves = [m for m in trouves if m not in ("vendre ce",)] or []
    assert not trouves, f"{consigne.name} : vocabulaire de verdict présent {trouves}"


@pytest.mark.parametrize("consigne", _consignes(), ids=lambda p: p.name)
def test_chaque_consigne_emploie_l_echelle_DU_DEPOT_et_pas_celle_des_depots_lus(consigne):
    """LE CONTRÔLE QUI JUSTIFIE LE LOT.

    Les deux depots d'origine notent la conviction de 0 a 100. La transcrire
    aurait pose une SECONDE echelle a cote de MIN_CONVICTION / MAX_CONVICTION,
    dont le commentaire du depot dit pourquoi elle est bornee et commune : « le
    SIGNAL dont le coefficient d'information mesure le pouvoir de classement ».
    Deux echelles auraient fausse ce coefficient sans qu'un seul test tombe.
    """
    plat = _plat(consigne)
    assert "1 à 5" in plat, f"{consigne.name} : l'échelle du dépôt n'est pas nommée"
    # UNE CLAUSE D'ÉCHAPPEMENT REND UNE GARDE CREUSE : la première version écrivait
    # `interdite not in plat or "pas 0 à 100" in plat`, et comme CHAQUE consigne porte
    # « 1 à 5 et pas 0 à 100 » par construction, l'échappatoire était toujours vraie —
    # la garde ne mordait sur rien. Un défi l'a montré en introduisant l'échelle 0-100
    # sans la faire tomber. On RETIRE d'abord les mentions autorisées, puis on interdit.
    reste = plat
    for autorisee in ("1 à 5 et pas 0 à 100", "pas 0 à 100"):
        reste = reste.replace(autorisee, " ")
    for interdite in ("0 à 100", "0-100", "sur 100"):
        assert interdite not in reste, (
            f"{consigne.name} : une seconde échelle de conviction ({interdite}) "
            "est introduite — elle fausserait le coefficient d'information, et "
            "aucun test ne compare aujourd'hui les deux échelles"
        )


def test_l_echelle_annoncee_est_CELLE_DU_CODE():
    """Si le code change ses bornes, l'ossature doit cesser de passer.

    Sans ce test, l'ossature dirait « 1 à 5 » pour l'éternité, y compris le jour
    où `fund_journal` passerait à autre chose : un gabarit périmé en silence.
    """
    src = JOURNAL.read_text(encoding="utf-8")
    mn = re.search(r"^MIN_CONVICTION\s*=\s*([\d.]+)", src, re.M)
    mx = re.search(r"^MAX_CONVICTION\s*=\s*([\d.]+)", src, re.M)
    assert mn and mx, "les bornes de conviction ne se lisent plus dans fund_journal"
    assert (float(mn.group(1)), float(mx.group(1))) == (1.0, 5.0), (
        f"le code borne la conviction à {mn.group(1)}–{mx.group(1)} alors que "
        "l'ossature et les consignes annoncent « 1 à 5 » : mettre les deux "
        "d'accord, en commençant par le code"
    )


@pytest.mark.parametrize("consigne", _consignes(), ids=lambda p: p.name)
def test_chaque_consigne_declare_son_horizon_et_son_droit(consigne):
    """Les deux axes sont declaratifs, et ils ne s'heritent pas."""
    plat = _plat(consigne)
    assert "Horizon déclaré" in plat, f"{consigne.name} : aucun horizon déclaré"
    assert "Droit :" in plat, f"{consigne.name} : aucun droit déclaré"
    m = re.search(r"Horizon déclaré\s*:\s*(\d+)\s*jours", plat)
    assert m, f"{consigne.name} : l'horizon n'est pas un nombre de jours"
    jours = int(m.group(1))
    src = JOURNAL.read_text(encoding="utf-8")
    bmin = int(re.search(r"^MIN_HORIZON_DAYS\s*=\s*(\d+)", src, re.M).group(1))
    bmax = int(re.search(r"^MAX_HORIZON_DAYS\s*=\s*(\d+)", src, re.M).group(1))
    assert bmin <= jours <= bmax, (
        f"{consigne.name} : horizon {jours} hors des bornes du dépôt "
        f"({bmin}–{bmax})"
    )


def test_l_ossature_dit_ce_qu_elle_ne_contraint_PAS():
    """La limite de FinRobot, nommee pour ne pas etre repetee."""
    plat = _plat(OSSATURE)
    assert "parsed but not enforced" in plat
    assert "pire qu'un droit absent" in plat
    assert "ne nomme pas les seize postes" in plat, (
        "le gabarit doit dire qu'il n'invente pas la liste des postes"
    )
