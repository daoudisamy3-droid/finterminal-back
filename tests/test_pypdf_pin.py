"""Le plancher `pypdf>=7.2.0` est une CORRECTION de sécurité, pas une montée de routine.

**D311-3** (décision de Daoudi, ticket `#1551`, point 3). pypdf lit le rapport
de l'ONU (annexe I de A/HRC/63/20) dans le cron `cron-exclusions`
(`app/services/exclusion_sources.parse_ohchr`). L'avis GHSA-vxwm-8m4v-3m2w
(CVE-2026-150312) vise toute version `< 7.2.0` : une CMap piégée fait gonfler
la mémoire du lecteur. Le plancher était `>=6.0` ; le venv du poste tenait
7.1.0 au 2027-01-01, donc vulnérable.

Même leçon que `test_fastapi_pin.py` : une épingle qui protège d'une faille
ressemble à une épingle de confort, et seul un test dit ce que coûterait de la
redescendre. Le premier test lit `requirements.txt` ; le second la version
RÉELLEMENT installée, parce que c'est elle qui lit le PDF.
"""

from __future__ import annotations

import re
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

# D311-3 : première version hors de GHSA-vxwm-8m4v-3m2w (« < 7.2.0 »), et plus
# haut plancher de tous les avis pypdf publiés au 2027-01-01.
PREMIERE_SURE = (7, 2, 0)


def _version(texte: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", texte)[:3])


def _lignes_pypdf() -> list[str]:
    lignes = (RACINE / "requirements.txt").read_bytes().decode("utf-8").splitlines()
    return [l for l in lignes if re.match(r"\s*pypdf\s*[<>=!~]", l)]


def test_le_plancher_pypdf_ne_peut_pas_redescendre_sous_l_avis() -> None:
    epingles = _lignes_pypdf()
    assert len(epingles) == 1, f"une seule contrainte pypdf attendue, vu {epingles}"
    m = re.match(r"\s*pypdf\s*(>=|==)\s*([\d.]+)", epingles[0])
    assert m, f"plancher (>=) ou épingle (==) attendu, vu {epingles[0]!r}"
    assert _version(m.group(2)) >= PREMIERE_SURE, (
        f"{epingles[0].strip()} admet une version sous l'avis GHSA-vxwm-8m4v-3m2w "
        "(CMap piégée, < 7.2.0). Plancher : 7.2.0 — cf. D311-3."
    )


def test_le_plancher_porte_sa_raison_a_portee_de_lecture() -> None:
    """Une contrainte sans sa raison est levée par qui ne connaît pas la mesure."""
    texte = (RACINE / "requirements.txt").read_bytes().decode("utf-8")
    avant = "\n".join(texte.split("\npypdf")[0].splitlines()[-10:])
    assert "D311-3" in avant, "le commentaire doit nommer la dette"
    assert "GHSA-vxwm-8m4v-3m2w" in avant, "le commentaire doit nommer l'avis"


def test_le_pypdf_REELLEMENT_installe_est_hors_de_l_avis() -> None:
    """requirements.txt ne prouve pas l'environnement : c'est l'installé qui lit le PDF."""
    import importlib.metadata as metadata

    version = _version(metadata.version("pypdf"))
    assert version >= PREMIERE_SURE, (
        f"pypdf {'.'.join(map(str, version))} installé : sous l'avis "
        "GHSA-vxwm-8m4v-3m2w. Réinstaller depuis requirements.txt."
    )
