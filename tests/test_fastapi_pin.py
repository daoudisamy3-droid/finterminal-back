"""Le plancher `fastapi>=0.115.3` est une CORRECTION de sécurité, pas une montée de routine.

**D245.** `fastapi==0.115.0` déclarait `starlette<0.39.0`, donc tirait
`starlette 0.38.6` — dont `MultiPartParser` **n'a aucune borne** : ni
`max_part_size`, ni `max_files`, ni `max_fields` (CVE-2024-47874). Une seule
route du back consomme du multipart, `oauth_consent.consent_submit` par ses
deux `Form(...)`, et elle est accessible **sans authentification** : un POST
multipart y épuisait la mémoire du serveur.

`0.115.3` est la PREMIÈRE version de FastAPI à exiger `starlette>=0.40.0`,
mesuré sur les métadonnées PyPI le 2026-12-25 :

    0.115.0  ->  starlette<0.39.0,>=0.37.2     (vulnérable)
    0.115.2  ->  starlette<0.41.0,>=0.37.2     (vulnérable : 0.38.6 reste admis)
    0.115.3  ->  starlette<0.42.0,>=0.40.0     <- le plancher

Pourquoi un test et pas seulement un commentaire, et c'est la leçon de
`test_yfinance_pin.py` prise dans l'autre sens : **une épingle qui protège
d'une faille ressemble trait pour trait à une épingle de confort.** Rien
n'empêche une rétrogradation « pour revenir à la version connue » — sauf un
test qui dit ce qu'elle coûterait.

Le premier test ne touche ni le réseau ni le paquet installé : il lit
`requirements.txt`. Le second lit la version RÉELLEMENT installée, parce que
c'est elle qui sert les requêtes, et que `requirements.txt` ne prouve pas
l'environnement.
"""

from __future__ import annotations

import re
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

# D245 : en deçà de 0.115.3, starlette reste sans borne sur le multipart.
# D311-2 : en deçà de 0.133.0, FastAPI plafonne starlette<1.0, donc sous
# l'avis GHSA-86qp (Host piégé, <=1.0.0). Le plancher retenu est le plus haut.
PREMIERE_SURE = (0, 133, 0)
# D245 : 0.40.0 a introduit les bornes du multipart. D311-2 : 1.3.1 est la
# première Starlette sans avis publié (GHSA-82w8, le dernier, <1.3.1).
STARLETTE_SURE = (1, 3, 1)


def test_starlette_est_epinglee_avec_fastapi_au_plancher_sans_avis() -> None:
    """D311-2 : « monte FastAPI et Starlette ensemble » — la paire se lit dans le fichier."""
    lignes = (RACINE / "requirements.txt").read_bytes().decode("utf-8").splitlines()
    epingles = [l for l in lignes if re.match(r"\s*starlette\s*==", l)]
    assert len(epingles) == 1, f"une seule épingle starlette attendue, vu {epingles}"
    version = _version(epingles[0].split("==")[1].strip())
    assert version >= STARLETTE_SURE, (
        f"starlette=={'.'.join(map(str, version))} porte un avis publié "
        "(GHSA-82w8 et antérieurs). Plancher : 1.3.1 — cf. D311-2."
    )


def _version(texte: str) -> tuple[int, ...]:
    return tuple(int(x) for x in texte.split(".")[:3])


def test_l_epingle_fastapi_ne_peut_pas_redescendre_sous_le_plancher_de_la_CVE() -> None:
    lignes = (RACINE / "requirements.txt").read_bytes().decode("utf-8").splitlines()
    epingles = [l for l in lignes if re.match(r"\s*fastapi\s*==", l)]
    assert len(epingles) == 1, f"une seule épingle fastapi attendue, vu {epingles}"
    version = _version(epingles[0].split("==")[1].strip())
    assert version >= PREMIERE_SURE, (
        f"fastapi=={'.'.join(map(str, version))} plafonne starlette sous 1.0, "
        "donc sous l'avis GHSA-86qp (et, sous 0.115.3, sans borne multipart, "
        "CVE-2024-47874). Plancher : 0.133.0 — cf. D311-2 et D245."
    )


def test_l_epingle_porte_sa_raison_a_portee_de_lecture() -> None:
    """Une contrainte sans sa raison est levée par qui ne connaît pas la mesure."""
    texte = (RACINE / "requirements.txt").read_bytes().decode("utf-8")
    avant = texte.split("fastapi==")[0].splitlines()[-10:]
    justification = "\n".join(avant)
    assert "D245" in justification, "le commentaire doit nommer la dette"
    assert "CVE-2024-47874" in justification, "le commentaire doit nommer la CVE"
    assert "D311-2" in justification and "GHSA-86qp" in justification, (
        "le commentaire doit nommer la montée D311-2 et l'avis qui l'a imposée"
    )


def test_la_starlette_REELLEMENT_installee_borne_le_multipart() -> None:
    """requirements.txt ne prouve pas l'environnement : c'est l'installé qui sert."""
    import importlib.metadata as metadata

    version = _version(metadata.version("starlette"))
    assert version >= STARLETTE_SURE, (
        f"starlette {'.'.join(map(str, version))} installée : sans borne sur le "
        "multipart. Réinstaller depuis requirements.txt."
    )


def test_les_bornes_existent_VRAIMENT_dans_le_parseur_servi() -> None:
    """Le numéro de version est une promesse ; la borne, elle, se lit.

    On vérifie le code réellement chargé, pas la version déclarée — un paquet
    rapiécé à la main porterait le bon numéro sans le correctif.
    """
    import inspect

    from starlette.formparsers import MultiPartParser

    source = inspect.getsource(MultiPartParser)
    for borne in ("max_part_size", "max_files", "max_fields"):
        assert borne in source, f"{borne} absente du MultiPartParser chargé"
    assert "MultiPartException" in source


def test_une_seule_route_du_back_consomme_du_multipart() -> None:
    """La surface d'attaque mesurée, verrouillée.

    Si une deuxième route gagne un `Form(...)`, ce test tombe : non pas parce
    que c'est interdit, mais pour que quelqu'un relise D245 avant d'élargir la
    surface d'un parseur qui a déjà porté une CVE.
    """
    routes = sorted(
        chemin.relative_to(RACINE).as_posix()
        for chemin in (RACINE / "app").rglob("*.py")
        if re.search(r"=\s*Form\(", chemin.read_bytes().decode("utf-8"))
    )
    assert routes == ["app/routes/oauth_consent.py"], (
        f"surface multipart attendue sur oauth_consent seul, vue sur {routes}"
    )
