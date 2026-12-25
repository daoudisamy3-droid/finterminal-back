"""D252 (F12) — le budget de débit accordait des créneaux sans fin.

`RateLimiter._reserve` accordait TOUJOURS, en repoussant sa date théorique
d'arrivée aussi loin qu'il le fallait. Mesuré le 2026-12-25 sur le limiteur SEC
réel (6 req/s), horloge figée :

    demandeur n°  100 :   15,7 s d'attente
    demandeur n°  500 :   82,3 s
    demandeur n° 2000 :  332,3 s   (`_tat` repoussé de 333,3 s)

**ET C'EST CE QUI RELIE F12 AUX CONSTATS D'ÉPUISEMENT DE LA RÉSERVE DE FILS**
(F19, F93, F94, F159), que l'audit range comme des points distincts. Le plafond
dur d'`EDGARService` est à 18 s : sur 2 000 demandeurs, **114 obtenaient leur
créneau avant ce plafond, et 1 886 dormaient pour un appel qu'`asyncio.wait_for`
avait déjà abandonné** — chacun en gardant une place de la réserve. Un seul
défaut vu deux fois, pas deux chantiers.

Après correctif, au même plafond de 18 s : **114 accordés, 1 886 refusés**. Le
nombre d'acceptations ne bouge pas d'une unité — la borne ne retire de créneau
à personne, elle refuse exactement ceux qui allaient dormir pour rien.
"""

from __future__ import annotations

import pytest

from app.exceptions import RateLimiterSaturatedError, SourceUnavailableError
from app.services.rate_limiter import DEFAULT_MAX_WAIT_SECONDS, RateLimiter

INTERVALLE = 1 / 6


def _limiteur(max_wait: float | None, depart: float = 0.0) -> tuple[RateLimiter, list]:
    """Un limiteur au débit SEC, horloge injectée — rien ne dort."""
    horloge = [depart]
    lim = RateLimiter(
        6,
        clock=lambda: horloge[0],
        async_sleep=None,
        sync_sleep=lambda s: None,
        max_wait=max_wait,
        name="sec",
    )
    return lim, horloge


# --- 1. Le défaut, figé tel qu'il a été mesuré ------------------------------


def test_d252_sans_borne_le_limiteur_accorde_cinq_MINUTES_d_attente() -> None:
    """Le comportement d'avant, reproduit : `max_wait=None` le restaure."""
    lim, _ = _limiteur(None)

    attentes = [lim._reserve() for _ in range(2000)]

    assert attentes[99] == pytest.approx(15.7, abs=0.1)
    assert attentes[1999] == pytest.approx(332.3, abs=0.1)


def test_d252_et_la_plupart_dormaient_pour_un_appel_DEJA_ABANDONNE() -> None:
    """La mesure qui relie F12 à l'épuisement de la réserve de fils."""
    lim, _ = _limiteur(None)

    attentes = [lim._reserve() for _ in range(2000)]
    avant_le_plafond = sum(1 for a in attentes if a <= 18.0)

    assert avant_le_plafond == 114, (
        "114 demandeurs sur 2 000 obtenaient leur créneau avant les 18 s du "
        "plafond dur ; les 1 886 autres gardaient une place de la réserve de "
        "fils pour un appel que `wait_for` avait abandonné"
    )


# --- 2. Le correctif --------------------------------------------------------


def test_d252_la_borne_refuse_EXACTEMENT_ceux_qui_dormaient_pour_rien() -> None:
    """Le nombre d'acceptations ne bouge pas d'une unité.

    C'est le contrôle qui autorise ce correctif : la borne ne retire de créneau
    à personne. Elle transforme 1 886 attentes inutiles en 1 886 refus nets.
    """
    lim, _ = _limiteur(18.0)

    accordes = refuses = 0
    for _ in range(2000):
        try:
            lim._reserve()
            accordes += 1
        except RateLimiterSaturatedError:
            refuses += 1

    assert (accordes, refuses) == (114, 1886)


def test_d252_UN_REFUS_NE_CONSOMME_AUCUN_CRENEAU() -> None:
    """La propriété délicate, et l'ordre des deux lignes est tout le correctif.

    Repousser `_tat` puis refuser ferait payer au demandeur suivant une place
    que personne n'occupe : une rafale de refus saturerait le budget aussi
    sûrement qu'une rafale d'acceptations, alors même que plus aucun appel
    n'est en vol.

    Mesuré par SOUSTRACTION, et pas par lecture directe de `_tat` : ma première
    mesure voyait la date avancer de 0,667 s sur cinquante demandes et j'ai
    failli en conclure que les refus coûtaient quelque chose. En comptant, ces
    0,667 s sont exactement 4 acceptations × l'intervalle, et les 46 refus
    coûtent 0,000000 s.
    """
    lim, _ = _limiteur(1.0)
    for _ in range(7):
        try:
            lim._reserve()
        except RateLimiterSaturatedError:
            pass

    avant = lim._tat
    accordes = refuses = 0
    for _ in range(50):
        try:
            lim._reserve()
            accordes += 1
        except RateLimiterSaturatedError:
            refuses += 1

    assert refuses == 46 and accordes == 4
    assert lim._tat - avant == pytest.approx(accordes * INTERVALLE, abs=1e-9), (
        "l'écart doit s'expliquer ENTIÈREMENT par les acceptations"
    )


def test_d252_un_appelant_SEQUENTIEL_n_est_jamais_refuse() -> None:
    """Ce qui autorise à poser la borne PAR DÉFAUT, et non limiteur par limiteur.

    L'attente ne grandit qu'avec la concurrence : l'horloge avance entre deux
    demandes d'un appelant en série, donc `_tat` ne prend jamais d'avance. Les
    scripts de mesure et d'ingestion du dépôt, qui partagent `SEC_LIMITER`,
    appellent ainsi — la borne ne peut pas les atteindre.
    """
    lim, horloge = _limiteur(18.0)

    pire = 0.0
    for _ in range(5000):
        pire = max(pire, lim._reserve())
        horloge[0] += INTERVALLE

    assert pire == 0.0


# --- 3. Le câblage ----------------------------------------------------------


def test_d252_le_refus_DEGRADE_au_lieu_de_casser() -> None:
    """Sous-classe de `SourceUnavailableError`, donc aucun routage à toucher.

    Même raison qu'`HistoryTruncatedError` : l'état est passager. `try_sources`
    rend 503, `try_sources_chain` rend 200 avec `data: []` — les deux
    sémantiques d'erreur du dépôt s'appliquent sans qu'on écrive une ligne.
    """
    assert issubclass(RateLimiterSaturatedError, SourceUnavailableError)

    lim, _ = _limiteur(1.0)
    with pytest.raises(SourceUnavailableError) as capture:
        for _ in range(100):
            lim._reserve()

    assert capture.value.source == "sec"
    assert "18" not in str(capture.value)  # le plafond annoncé est bien le sien
    assert "saturé" in str(capture.value)


def test_d252_le_plafond_SEC_suit_son_plafond_DUR() -> None:
    """Les deux ne doivent pas diverger, et la valeur est écrite en clair.

    `SEC_LIMITER` est construit treize lignes AVANT
    `OWNERSHIP_HARD_TIMEOUT_SECONDS` : lire la constante là-haut serait un
    `NameError` à l'import. D'où le 18.0 littéral, et d'où ce test.
    """
    from app.services.edgar import OWNERSHIP_HARD_TIMEOUT_SECONDS, SEC_LIMITER

    assert SEC_LIMITER.max_wait == OWNERSHIP_HARD_TIMEOUT_SECONDS
    assert SEC_LIMITER.name == "sec"


def test_d252_AUCUN_limiteur_du_depot_n_est_sans_borne() -> None:
    """La garde structurelle : un limiteur neuf est borné sans qu'on y pense.

    C'est pour cela que la borne est un DÉFAUT du constructeur et non un
    réglage par limiteur. Le dépôt en compte dix-huit, répartis dans autant de
    modules ; une liste à tenir à jour se serait périmée au limiteur suivant —
    le dépôt documente déjà ce travers sur ses compteurs d'outils MCP.
    """
    import importlib
    import pkgutil

    import app.services

    sans_borne: list[str] = []
    for mod in pkgutil.iter_modules(app.services.__path__):
        module = importlib.import_module(f"app.services.{mod.name}")
        for nom in dir(module):
            objet = getattr(module, nom)
            if isinstance(objet, RateLimiter) and objet.max_wait is None:
                sans_borne.append(f"{mod.name}.{nom}")

    assert not sans_borne, f"limiteurs sans borne : {sans_borne}"


def test_d252_le_defaut_est_LARGE_et_la_raison_est_mesuree() -> None:
    """60 s au débit SEC = 360 demandes déjà en file.

    Très au-delà de tout usage légitime, et très en deçà des 332 s mesurées.
    """
    assert DEFAULT_MAX_WAIT_SECONDS == 60.0
    assert DEFAULT_MAX_WAIT_SECONDS * 6 == 360
