"""R104 — les dix-neuf pages de sujets GitHub, et ce que la mesure a trouvé.

Feuille : `docs/parallele/veille/P13-sujets-github.md`.

Ces tests ne gardent pas du code : ils gardent une MESURE. La leçon de R97 est
qu'un inventaire devient faux sans que personne n'écrive rien de faux. Donc
plusieurs d'entre eux **tombent le jour où la mesure cesse d'être vraie, y
compris quand c'est NOUS qui la corrigeons** — et c'est voulu : la feuille doit
alors être relue, pas contournée.
"""

import pathlib
import re

RACINE = pathlib.Path(__file__).resolve().parents[1]
FEUILLE = RACINE / "docs" / "parallele" / "veille" / "P13-sujets-github.md"

#: Les dix-neuf étiquettes mesurées le 2026-12-27, les deux `marketing-*` comprises.
SUJETS = (
    "market-data",
    "market-data-analysis",
    "real-time-analytics",
    "sp500-real-time-data",
    "real-time-data",
    "stocks-data",
    "stockmarketanalysis",
    "realtimedatabase",
    "forex-dashboard",
    "forex-api",
    "real-time-forex-data",
    "forex-data",
    "data-analysis-sql",
    "sql-analysis",
    "sql-analytics",
    "sql-data-analysis",
    "financial-mathematics",
    "marketing-analysis",
    "marketing-analytics",
)

#: Les planchers de dépendance que `diff-diff` déclare dans son `pyproject.toml`.
PLANCHERS_DIFF_DIFF = {"numpy": (1, 23, 2), "pandas": (2, 2, 2), "scipy": (1, 10)}


def _feuille() -> str:
    return FEUILLE.read_text(encoding="utf-8")


def _epingle(paquet: str) -> tuple[int, ...]:
    texte = (RACINE / "requirements.txt").read_text(encoding="utf-8")
    trouve = re.search(rf"(?mi)^{paquet}==([0-9][0-9.]*)", texte)
    assert trouve, f"{paquet} n'est plus épinglé dans requirements.txt"
    return tuple(int(x) for x in trouve.group(1).split("."))


def test_la_feuille_existe_et_ses_fins_de_ligne_sont_homogenes() -> None:
    """Le dépôt stocke du LF (index) ; Windows (autocrlf) extrait du CRLF, la
    CI Linux extrait du LF -- mesuré sur #1411 : 0 CRLF en CI, vert au poste.
    Ce qui se garde, c'est l'absence de mélange, pas l'une des deux formes."""
    octets = FEUILLE.read_bytes()
    lignes = octets.count(b"\n")
    crlf = octets.count(b"\r\n")
    assert lignes > 150, f"{lignes} lignes seulement"
    assert crlf in (0, lignes), "fins de ligne mélangées dans la feuille"


def test_les_dix_neuf_sujets_sont_TOUS_nommes() -> None:
    texte = _feuille()
    manquants = [s for s in SUJETS if f"`{s}`" not in texte]
    assert not manquants, f"sujets non nommés dans la feuille : {manquants}"


def test_les_deux_pages_qui_ne_sont_PAS_des_pages_sont_dites() -> None:
    """`real-time-forex-data` est vide, `forex-dashboard` tient en un dépôt."""
    texte = _feuille()
    assert "aucun dépôt" in texte, "la page vide n'est pas signalée"
    assert "en contient UN" in texte, "la page à un seul dépôt n'est pas signalée"


def test_les_trois_criteres_sont_tranches_chacun_par_son_nom() -> None:
    texte = _feuille()
    for marque in ("### C1", "### C2", "### C3"):
        assert marque in texte, f"{marque} absent"
    assert "C2 — confirmé" in texte
    assert "C3 — confirmé, cinq sur cinq" in texte
    # C1 est le seul dont la prémisse et la conclusion se séparent.
    assert "la prémisse tient, la CONCLUSION est réfutée" in texte


def test_nos_epingles_SATISFONT_les_trois_planchers_de_diff_diff() -> None:
    """La mesure décisive du lot : zéro dépendance nouvelle.

    Ce test tombe si quelqu'un rétrograde numpy, pandas ou scipy sous le
    plancher — auquel cas la phrase « un seul paquet, zéro dépendance
    nouvelle » de la feuille deviendrait fausse.
    """
    trop_bas = {
        paquet: (_epingle(paquet), plancher)
        for paquet, plancher in PLANCHERS_DIFF_DIFF.items()
        if _epingle(paquet) < plancher
    }
    assert not trop_bas, f"épingles passées sous le plancher de diff-diff : {trop_bas}"


def test_le_REFUS_du_depot_qui_contourne_une_limite_est_ECRIT() -> None:
    """Et il n'est pas seulement écrit : il n'est nulle part dans nos dépendances."""
    texte = _feuille()
    assert "quotex-historical-data" in texte, "le dépôt refusé n'est pas nommé"
    assert "bypasses the 199-candle limit" in texte, "sa propre phrase n'est pas citée"
    assert "REFUS NET" in texte, "le refus n'est pas qualifié"
    for fichier in ("requirements.txt", "requirements-dev.txt"):
        chemin = RACINE / fichier
        if chemin.exists():
            assert "quotex" not in chemin.read_text(encoding="utf-8").lower()


def test_les_depots_AGPL_sont_signales_comme_idee_seulement() -> None:
    texte = _feuille()
    assert "**AGPL — idée seulement, aucun code repris**" in texte
    for depot in ("Financial-Models-Numerical-Methods", "paradedb"):
        assert depot in texte, f"{depot} (AGPL) n'est pas signalé"


def test_le_depot_ARCHIVE_est_dit_archive() -> None:
    """`xapi-python` est l'API du courtier de Daoudi, et elle est morte."""
    texte = _feuille()
    assert "xapi-python" in texte
    assert "ARCHIVÉ" in texte, "l'état archivé n'est pas signalé"


def test_notre_etude_d_evenements_N_A_TOUJOURS_PAS_de_diagnostic_d_ajustement() -> None:
    """La mesure qui date la feuille — elle tombe aussi quand on CORRIGE le manque.

    Le jour où `/event-study` sert un R² ou un test de tendance avant
    événement, ce test échoue, et c'est le bon moment pour relire la feuille au
    lieu de la laisser affirmer un manque comblé.
    """
    source = (RACINE / "app" / "services" / "event_study.py").read_text(encoding="utf-8")
    diagnostics = [
        mot
        for mot in ("r2", "r_squared", "pretrend", "pre_trend", "parallel_trends")
        if re.search(rf"\b{mot}\b", source)
    ]
    assert not diagnostics, (
        "event_study.py porte désormais "
        f"{diagnostics} : la feuille P13-sujets-github.md affirme le contraire, "
        "il faut la relire."
    )
