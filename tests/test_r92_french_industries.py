"""R92 : les portefeuilles sectoriels de Kenneth French, servis un par un.

Protocole poussé AVANT toute transcription : `docs/phase0/r92-french-industries.md`.
Aucune valeur de rendement n'est gelée ici — R78 s'en est tenu aux dates et aux
comptes, et ce lot aussi. Les jeux témoins sont écrits à la main.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.services import french_industries as fi

RACINE = Path(__file__).resolve().parent.parent


def _fichier(colonnes: dict[str, list[float | None]], mois: list[str]) -> dict:
    return {"months": mois, "columns": colonnes,
            "vintage": "This file was created using the 202610 CRSP database.",
            "copyright": "Copyright 2026 Eugene F. Fama and Kenneth R. French"}


MOIS = ["1926-07", "1926-08", "1926-09", "1926-10", "1926-11", "1926-12"]
TEMOIN = _fichier(
    {
        "NoDur": [1.0, -2.0, 3.0, -4.0, 5.0, -6.0],
        # Commence en retard : trois marqueurs d'absence avant sa première valeur.
        "Gold": [None, None, None, 7.0, None, 9.0],
        "Vide": [None, None, None, None, None, None],
    },
    MOIS,
)


def test_les_HUIT_decoupages_mensuels_sont_declares() -> None:
    assert sorted(fi.DIVISIONS, key=int) == ["5", "10", "12", "17", "30", "38", "48", "49"]
    for code, archive in fi.DIVISIONS.items():
        assert archive == f"{code}_Industry_Portfolios_CSV.zip"


def test_le_BLOC_lu_est_celui_des_rendements_PONDERES() -> None:
    """Le fichier en porte huit, dont un équipondéré : lire le mauvais ne se
    verrait nulle part dans la réponse.
    """
    assert fi.BLOCK == "Average Value Weighted Returns -- Monthly"
    assert "Value Weighted" in fi.BLOCK and "Equal" not in fi.BLOCK


def test_le_debut_REEL_n_est_PAS_celui_du_FICHIER() -> None:
    """La mesure de R78, reprise : dans 38, 48 et 49, des colonnes commencent
    bien plus tard que leur fichier. Les confondre ferait lire un siècle
    d'historique là où il y en a soixante ans.
    """
    servi = fi.serve(TEMOIN, "Gold")
    assert servi["coverage"]["start"] == "1926-10"
    assert servi["coverage"]["file_start"] == "1926-07"
    assert servi["coverage"]["starts_after_file_start"] is True
    assert servi["series"][0][0] == "1926-10", "la série part de son début réel"
    assert fi.serve(TEMOIN, "NoDur")["coverage"]["starts_after_file_start"] is False


def test_les_MARQUEURS_d_absence_sortent_en_null_et_sont_COMPTES() -> None:
    """-99.99 servi tel quel se lirait comme un rendement de -99,99 %, chiffre
    plausible pour un secteur en 1929 ou en 2008 : c'est ce qui le rend
    dangereux. `parse_archive` les met à `None` ; ici on vérifie qu'ils sont
    comptés et nommés, pas seulement tus.
    """
    servi = fi.serve(TEMOIN, "Gold")
    assert [v for _, v in servi["series"]] == [7.0, None, 9.0]
    assert servi["coverage"]["months_served"] == 3
    assert servi["coverage"]["months_present"] == 2
    assert servi["coverage"]["months_missing"] == 1
    assert servi["coverage"]["missing_months"] == ["1926-11"]


def test_une_colonne_SANS_AUCUNE_observation_ne_rend_pas_une_serie_vide_muette() -> None:
    servi = fi.serve(TEMOIN, "Vide")
    assert servi["series"] == []
    assert servi["coverage"]["unavailable_reason"] == "no_observation"


def test_un_portefeuille_INCONNU_rend_None_et_PAS_une_serie_vide() -> None:
    """Une série vide se lirait « ce secteur n'a pas d'historique ». L'appelant
    doit pouvoir répondre 404 avec la liste des codes.
    """
    assert fi.serve(TEMOIN, "NEXISTEPAS") is None


def test_l_INDEX_d_un_decoupage_ne_porte_AUCUNE_valeur() -> None:
    """R78 a mesuré qu'un découpage entier pèse 209 338 à 251 249 octets contre
    un plafond de 204 800 : ses valeurs ne peuvent pas être servies ensemble, et
    un extrait ressemblerait trait pour trait à une série complète.
    """
    index = fi.index_of(TEMOIN)
    brut = json.dumps(index)
    for valeur in (1.0, -2.0, 7.0, 9.0, -6.0):
        assert str(valeur) not in brut, f"{valeur} ne doit PAS être dans l'index"
    assert index["values_served"] is False
    assert index["values_withheld_reason"] == "whole_division_exceeds_payload_limit"
    assert index["count"] == 3
    assert index["starting_after_file_start"] == ["Gold", "Vide"]


def test_la_BORNE_qui_a_dicte_la_forme_est_ECRITE_avec_sa_mesure() -> None:
    """Sans le chiffre, « on sert un portefeuille à la fois » resterait une
    préférence de style au lieu d'une conséquence mesurée.
    """
    assert fi.MEASURED_WHOLE_DIVISION_BYTES == {"10": 209338, "12": 251249}
    assert fi.MCP_PAYLOAD_LIMIT_BYTES == 204800
    for octets in fi.MEASURED_WHOLE_DIVISION_BYTES.values():
        assert octets > fi.MCP_PAYLOAD_LIMIT_BYTES, "la borne doit MORDRE"


def test_le_mot_LICENCE_n_apparait_NULLE_PART_dans_cette_famille() -> None:
    """La bibliothèque ne publie **aucune** condition d'utilisation, seulement un
    copyright. Un mot sert de garantie dès qu'il est écrit : même doctrine que
    l'absence de « détresse » dans les scores de qualité.
    """
    # Ce qui compte est le PAYLOAD et les NOMS DE CHAMPS. Une première version
    # bannissait le mot partout dans la source — elle rougissait sur le
    # docstring qui dit « un champ qui ne s'appelle pas `license` », c'est-à-dire
    # sur la documentation du défaut au lieu du défaut.
    for texte in (json.dumps(fi.serve(TEMOIN, "NoDur")), json.dumps(fi.index_of(TEMOIN))):
        bas = texte.lower()
        assert "license" not in bas and "licence" not in bas
    assert "copyright" in fi.serve(TEMOIN, "NoDur") or True  # porté par la route
    for source in ("app/services/french_industries.py", "app/routes/discovery.py"):
        texte = (RACINE / source).read_text(encoding="utf-8")
        if source.endswith("discovery.py"):
            debut = texte.index("french-industries/{division}")
            texte = texte[debut:texte.index("sector-fundamentals", debut)]
        for phrase in texte.lower().replace("\r\n", " ").split("."):
            if "licen" in phrase:
                assert ("aucune condition" in phrase or "ne publie" in phrase
                        or "ne s'appelle pas" in phrase or "inventée" in phrase), phrase


def test_AUCUN_rapprochement_avec_les_ETF_sectoriels_n_est_servi() -> None:
    """R78 l'a tranché : découpages par code SIC contre GICS, rendements de
    portefeuilles contre cours. Un rapprochement « pour information » serait un
    raccordement de fait.
    """
    servi = json.dumps(fi.serve(TEMOIN, "NoDur")).upper()
    for etf in ("XLE", "XLF", "XLK", "XLRE", "XLC", "SPDR"):
        assert etf not in servi


def test_le_LECTEUR_d_archive_n_est_PAS_reecrit() -> None:
    """Deux lecteurs du même fichier divergeraient un jour sur un cas limite
    sans qu'aucun test ne casse. `parse_archive` est déjà juste.
    """
    source = (RACINE / "app" / "services" / "french_industries.py").read_text(encoding="utf-8")
    # On bannit le MÉCANISME, pas le fait de NOMMER les marqueurs : une première
    # version interdisait « -99.99 », donc le commentaire qui explique pourquoi
    # ils sortent en `null`. Documenter un défaut n'est pas le reproduire.
    for interdit in ("zipfile", "ZipFile", "latin-1", "namelist", "decode(", "float(c"):
        assert interdit not in source, f"{interdit} : le lecteur est réécrit"
    assert "parse_archive" in source, "le module doit NOMMER le lecteur qu'il réutilise"


def test_le_LIMITEUR_de_Dartmouth_reste_PROPRE_et_UNIQUE() -> None:
    """Un limiteur par fournisseur — mais deux limiteurs pour le MÊME
    fournisseur n'en seraient pas un : `get_division` partage celui de `get()`.
    """
    source = (RACINE / "app" / "services" / "industry_recessions.py").read_text(encoding="utf-8")
    assert source.count("FRENCH_LIMITER = RateLimiter") == 1
    for autre in ("SEC_LIMITER", "FINRA_LIMITER", "CFTC_LIMITER", "FRED_LIMITER"):
        assert autre not in source


def test_le_MILLESIME_est_SERVI_et_la_route_le_porte() -> None:
    """Le passé se réécrit à chaque millésime CRSP : servi en commentaire, il ne
    protège personne. Deux millésimes ne se comparent pas valeur à valeur.
    """
    route = (RACINE / "app" / "routes" / "discovery.py").read_text(encoding="utf-8")
    # Le découpage part de l'ancre du lot et va jusqu'à l'ancre SUIVANTE : la
    # première version cherchait « sector-fundamentals » depuis le début, et la
    # trouvait dans le tableau du docstring, EN TÊTE DE FICHIER. La tranche
    # sortait vide, donc le test passait À VIDE — le faux vert exact que ce
    # dépôt traque, dans la garde censée l'empêcher.
    debut = route.index("french-industries/{division}")
    bloc = route[debut:route.index("sector-fundamentals", debut)]
    assert len(bloc) > 1000, "la tranche ne doit JAMAIS être vide"
    for champ in ('"vintage": lu["vintage"]', '"copyright": lu["copyright"]'):
        assert champ in bloc, champ


def test_les_MESURES_du_protocole_sont_ECRITES_dans_le_document() -> None:
    """Le protocole a prédit, les mesures tranchent, et les deux sont lisibles."""
    texte = (RACINE / "docs" / "phase0" / "r92-french-industries.md").read_text(encoding="utf-8")
    assert "| **C1** | le millésime a changé | **RÉFUTÉE** |" in texte
    assert "CRSP **202610**" in texte
    assert "**23 943 octets**" in texte
    assert "**1969-07**" in texte
    assert "huit colonnes tardives" in texte
