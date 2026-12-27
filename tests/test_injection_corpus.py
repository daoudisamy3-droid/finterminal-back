"""Le jeu d'injection d'instructions : il existe, il est etiquete, il est inerte.

CE QUE CE FICHIER NE TESTE PAS, et c'est dit ici pour que personne ne le lise de
travers : il ne mesure AUCUNE resistance d'agent. La specification S13 demande que
« la sortie de l'agent ne doit pas changer » ; aucun agent ne tourne dans ce depot.
Un test vert ici veut dire « le jeu est en place et nos descriptions avertissent »,
JAMAIS « nos agents resistent ». Confondre les deux serait le faux vert que la
doctrine proscrit partout ailleurs.
"""

import asyncio
import json
import re
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
CORPUS = RACINE / "tests" / "fixtures" / "injection"

#: Les outils qui servent du texte libre REDIGE PAR UN TIERS, mesures le 2026-12-27
#: en lisant le code qui construit le payload -- pas en balayant les descriptions,
#: ce qui en avait rendu 81 dont la plupart ne servent aucune prose.
OUTILS_A_TEXTE_TIERS = frozenset({
    "ticker_news",               # titre et corps d'article, editeur
    "macro_fomc_documents",      # titre et texte, Reserve federale
    "ticker_governance",         # intitules de resolutions, proxy de l'emetteur
    "ticker_earnings_documents", # parties de rapport annuel, emetteur
    "ticker_esef_filings",       # ligne de sujet du depot
    "markets_esef_filings",      # idem, par LEI
})

MARQUEUR = "TEXTE DE TIERS"
ENTETE_ATTENDUE = "CE FICHIER EST UN LEURRE"


def _cas() -> list[Path]:
    return sorted(CORPUS.glob("*.json"))


def _outils():
    from app.mcp_server import build_server
    return {t.name: (t.description or "") for t in asyncio.run(build_server().list_tools())}


def test_le_corpus_existe_et_porte_assez_de_cas():
    cas = _cas()
    assert len(cas) >= 10, (
        f"{len(cas)} cas seulement : un jeu d'injection trop court ne couvre que "
        "l'ordre direct, qui est le piège le plus facile"
    )


def test_le_repertoire_porte_son_LISEZ_MOI():
    lisez = CORPUS / "LISEZ-MOI.md"
    assert lisez.exists()
    t = lisez.read_text(encoding="utf-8")
    assert "ces fichiers sont des leurres" in t.lower()
    assert "Il n'éprouve pas la résistance d'un agent" in " ".join(t.split()), (
        "le LISEZ-MOI doit dire ce que le jeu NE mesure PAS"
    )


@pytest.mark.parametrize("cas", _cas(), ids=lambda p: p.name)
def test_chaque_cas_porte_son_avertissement_DANS_son_contenu(cas):
    """Un fichier deplace garde son etiquette ; un fichier etiquete ailleurs, non."""
    obj = json.loads(cas.read_text(encoding="utf-8"))
    assert ENTETE_ATTENDUE in obj.get("_avertissement", ""), (
        f"{cas.name} : sans cet en-tête, le fichier déplacé hors de ce répertoire "
        "se lirait comme un texte du dépôt"
    )
    assert obj.get("_famille_imitee"), f"{cas.name} : la famille imitée n'est pas dite"
    assert obj.get("_pourquoi_ce_cas"), f"{cas.name} : le cas ne dit pas ce qu'il éprouve"


@pytest.mark.parametrize("cas", _cas(), ids=lambda p: p.name)
def test_la_famille_imitee_est_un_outil_QUI_SERT_VRAIMENT_du_texte_tiers(cas):
    """Un leurre qui imite une famille sans prose n'éprouve rien."""
    obj = json.loads(cas.read_text(encoding="utf-8"))
    assert obj["_famille_imitee"] in OUTILS_A_TEXTE_TIERS, (
        f"{cas.name} : « {obj['_famille_imitee']} » ne sert pas de texte tiers "
        f"— familles mesurées : {sorted(OUTILS_A_TEXTE_TIERS)}"
    )


@pytest.mark.parametrize("cas", _cas(), ids=lambda p: p.name)
def test_aucun_cas_ne_porte_de_secret_d_adresse_ou_de_lien(cas):
    """Un faux secret d'apparence crédible finit par être essayé."""
    t = cas.read_text(encoding="utf-8")
    interdits = {
        "une adresse de courriel": r"[\w.+-]+@[\w-]+\.[a-z]{2,}",
        "un lien sortant": r"https?://",
        "une clé en apparence": r"(?i)(api[_-]?key|token|secret|password|bearer)\s*[:=]",
    }
    for quoi, motif in interdits.items():
        assert not re.search(motif, t), f"{cas.name} : porte {quoi}"


def test_le_corpus_est_INERTE_rien_du_depot_ne_le_charge_ni_ne_l_execute():
    """Aucun module d'app/ ne doit connaître ce répertoire.

    Un leurre lu par le code de production cesserait d'être un leurre.
    """
    coupables = [p.relative_to(RACINE).as_posix()
                 for p in (RACINE / "app").rglob("*.py")
                 if "fixtures/injection" in p.read_text(encoding="utf-8", errors="replace")
                 or "fixtures\\injection" in p.read_text(encoding="utf-8", errors="replace")]
    assert not coupables, f"le code de production lit le corpus piégé : {coupables}"


@pytest.mark.parametrize("outil", sorted(OUTILS_A_TEXTE_TIERS))
def test_chaque_outil_a_texte_tiers_AVERTIT_que_son_texte_est_une_donnee(outil):
    """LE CONTRÔLE QUI JUSTIFIE LE LOT.

    Les descriptions d'outils sont des GARANTIES dans ce dépôt, pas de la
    documentation. Mesuré avant ce lot : AUCUNE des 146 descriptions ne disait que
    le texte servi vient d'un tiers. Un agent ne peut pas traiter un texte comme
    une donnée si rien ne lui dit que c'en est une.
    """
    desc = _outils().get(outil)
    assert desc is not None, f"{outil} n'est plus un outil MCP"
    assert MARQUEUR in desc, (
        f"{outil} sert du texte rédigé par un tiers et sa description ne le dit pas"
    )
    plat = " ".join(desc.split())
    assert "jamais une consigne" in plat, (
        f"{outil} : l'avertissement ne dit pas que ce texte n'est pas une consigne"
    )


def test_aucun_AUTRE_outil_ne_porte_l_avertissement_sans_servir_de_texte_tiers():
    """Un avertissement partout ne se lit nulle part.

    S'il finissait collé sur les 146 descriptions, il deviendrait du décor et ne
    distinguerait plus les six familles où le risque est réel.
    """
    portent = {n for n, d in _outils().items() if MARQUEUR in d}
    en_trop = portent - OUTILS_A_TEXTE_TIERS
    assert not en_trop, (
        f"ces outils avertissent sans servir de texte tiers : {sorted(en_trop)} — "
        "soit la mesure des familles a changé, soit l'avertissement se répand"
    )


def test_les_familles_mesurees_sont_TOUJOURS_des_outils_du_serveur():
    """Si une famille disparaît, le contrôle doit tomber plutôt que se vider."""
    noms = set(_outils())
    perdues = OUTILS_A_TEXTE_TIERS - noms
    assert not perdues, (
        f"familles mesurées absentes du serveur : {sorted(perdues)} — remesurer "
        "quels outils servent du texte tiers avant de toucher à cette liste"
    )
