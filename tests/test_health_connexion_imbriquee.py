"""D249 — `/api/v1/health`, sans clé, pouvait bloquer toute la base.

Deux failles de l'audit du 2026-12-19, un seul lot.

**F10 — la connexion imbriquée.** `_freshness` tenait une connexion du pool
pendant toute sa boucle, et demandait à l'intérieur une SECONDE connexion pour
`_withdrawn_slices` et `_expected_rows`. Mesuré avant correctif : **2
connexions simultanées par appel**, 4 au total. Le pool par défaut tient 5
connexions plus 10 de débord ; au-delà de quinze appels concurrents, chacun
garde la sienne et attend la suivante, donc plus aucun n'avance et tout ce qui
touche Postgres s'arrête — le portefeuille compris.

La seconde connexion n'est pas un zèle : sur asyncpg, une requête qui échoue
avorte la transaction implicite, et la colonne lue par `_withdrawn_slices` peut
ne pas exister. Le correctif ne la supprime donc pas, **il la déplace après la
fermeture de la première**.

**F20 — une trentaine de requêtes SQL par appel anonyme**, dont des parcours
complets d'`universe`. L'endpoint est exempté de la clé partagée, par décision
documentée : n'importe qui peut les déclencher en boucle. Le correctif borne le
calcul à un par minute, avec un verrou pour que la RAFALE se résolve aussi —
un TTL seul ne protège que l'appel qui suit un calcul terminé.

**Pas de `pytest-asyncio` dans ce dépôt** : les coroutines se lancent par
`asyncio.run`, comme dans `test_scheduled_refresh.py` et ses voisins.
"""

from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from app.routes import health as H


class _Resultat:
    """Un résultat vide : le lot mesure le POOL, pas le contenu des lignes."""

    def scalar(self) -> None:
        return None

    def scalar_one_or_none(self) -> None:
        return None

    def first(self) -> None:
        return None

    def fetchall(self) -> list[Any]:
        return []

    def mappings(self) -> "_Resultat":
        return self

    def all(self) -> list[Any]:
        return []

    def __iter__(self):
        return iter([])


class _Conn:
    async def execute(self, *a: Any, **k: Any) -> _Resultat:
        return _Resultat()


class _MoteurCompteur:
    """Compte les connexions, et surtout combien sont ouvertes EN MÊME TEMPS."""

    def __init__(self) -> None:
        self.ouvertes = 0
        self.maximum = 0
        self.total = 0

    @contextlib.asynccontextmanager
    async def connect(self):
        self.ouvertes += 1
        self.total += 1
        self.maximum = max(self.maximum, self.ouvertes)
        try:
            # Rendre la main à la boucle : sans ce point de suspension, une
            # imbrication purement synchrone passerait inaperçue.
            await asyncio.sleep(0)
            yield _Conn()
        finally:
            self.ouvertes -= 1


def _compter(monkeypatch: pytest.MonkeyPatch, tours: int = 1) -> _MoteurCompteur:
    moteur = _MoteurCompteur()
    monkeypatch.setattr(H, "engine", moteur)

    async def _go() -> None:
        for _ in range(tours):
            await H._freshness()

    asyncio.run(_go())
    return moteur


def test_d249_un_appel_ne_tient_JAMAIS_deux_connexions_a_la_fois(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """LE test du lot. Avant correctif : maximum = 2. Après : 1."""
    moteur = _compter(monkeypatch)

    assert moteur.total > 1, (
        "le test ne prouverait rien si une seule connexion était ouverte en "
        "tout : c'est le CHEVAUCHEMENT qu'on mesure, pas le nombre"
    )
    assert moteur.maximum == 1, (
        f"{moteur.maximum} connexions simultanées : une connexion du pool en "
        "demande une autre, et quinze appels concurrents suffisent à "
        "interbloquer le pool par défaut (5 + 10)"
    )


def test_d249_le_travail_est_le_MEME_seul_le_chevauchement_disparait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le correctif ne supprime aucune connexion, il les désempile.

    Si ce compte tombait, le correctif aurait supprimé un bloc
    d'observabilité au lieu de le déplacer.
    """
    moteur = _compter(monkeypatch)

    assert moteur.total >= 3, (
        f"{moteur.total} connexions : les blocs `withdrawn_slices` et "
        "`rows_expected` doivent toujours être calculés, chacun dans la sienne"
    )


def test_d249_toutes_les_lignes_du_registre_sortent_quand_meme(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La complétion est HORS du `try` de la boucle, délibérément.

    Les deux fonctions rendent `None` sur erreur, donc le cas n'est pas
    atteignable aujourd'hui — c'est précisément pourquoi il est verrouillé ici
    plutôt que laissé à la bonne volonté du producteur suivant.
    """
    moteur = _MoteurCompteur()
    monkeypatch.setattr(H, "engine", moteur)

    payload = asyncio.run(H._freshness())

    assert payload, "la fraîcheur doit être servie"
    assert len(payload) == len(H._FRESHNESS_SOURCES), (
        "toutes les lignes du registre doivent sortir, même sans leur "
        "sous-bloc d'observabilité"
    )


def test_d249_le_cache_est_dans_la_ROUTE_pas_dans_la_fonction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Onze fichiers de test appellent `_freshness` avec leur propre moteur.

    Un cache posé DANS la fonction les ferait se contaminer entre eux — et un
    test qui lit le payload d'un autre ne mesure plus rien tout en restant
    vert. C'est la forme de faux vert que ce dépôt proscrit partout.
    """
    un = _compter(monkeypatch, tours=1).total
    deux = _compter(monkeypatch, tours=2).total

    assert deux == 2 * un, (
        "`_freshness` doit recalculer à chaque appel : le plafond vit dans "
        "`_freshness_borne`, que seule la route emprunte"
    )


# ---------------------------------------------------------------------------
# F20 — le plafond de coût
# ---------------------------------------------------------------------------

_T0 = datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc)


def _compteur_de_calculs(monkeypatch: pytest.MonkeyPatch, duree: float = 0.0):
    appels: list[int] = [0]

    async def _faux(*, now: datetime | None = None) -> dict[str, Any]:
        appels[0] += 1
        if duree:
            # Un calcul qui DURE : sans attente, les coroutines s'exécuteraient
            # l'une après l'autre et le test serait vert sans verrou.
            await asyncio.sleep(duree)
        return {"x": appels[0]}

    monkeypatch.setattr(H, "_freshness", _faux)
    H.vider_cache_freshness()
    return appels


def test_d249_un_second_appel_dans_la_minute_ne_RECALCULE_pas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    appels = _compteur_de_calculs(monkeypatch)

    async def _go() -> tuple[dict[str, Any], dict[str, Any]]:
        premier = await H._freshness_borne(_T0)
        second = await H._freshness_borne(_T0 + timedelta(seconds=59))
        return premier, second

    premier, second = asyncio.run(_go())

    assert appels[0] == 1, "le second appel dans la minute doit lire le cache"
    assert second is premier


def test_d249_passee_la_minute_le_calcul_REPART(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un plafond de coût, pas une mise en cache de donnée."""
    appels = _compteur_de_calculs(monkeypatch)

    async def _go() -> None:
        await H._freshness_borne(_T0)
        await H._freshness_borne(_T0 + timedelta(seconds=61))

    asyncio.run(_go())

    assert appels[0] == 2


def test_d249_une_RAFALE_sur_un_cache_froid_ne_calcule_QU_UNE_fois(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ce que le TTL seul ne protège pas, et la raison du verrou.

    Quinze appels arrivant ensemble sur un cache vide calculeraient quinze
    fois : le TTL ne protège que l'appel QUI SUIT un calcul terminé. Quinze,
    parce que c'est la taille du pool par défaut — la rafale qui interbloquait.
    """
    appels = _compteur_de_calculs(monkeypatch, duree=0.02)

    async def _go() -> list[dict[str, Any]]:
        return await asyncio.gather(
            *(H._freshness_borne(_T0) for _ in range(15))
        )

    resultats = asyncio.run(_go())

    assert appels[0] == 1, f"{appels[0]} calculs pour une rafale de 15 appels"
    assert all(r is resultats[0] for r in resultats)


def test_d249_vider_le_cache_est_exporte_pour_conftest() -> None:
    """La purge est appelée par une fixture autouse ; sans elle, 36 appels de
    route répartis dans 22 fichiers partageraient un payload bâti sur le faux
    moteur du PREMIER."""
    H.vider_cache_freshness()

    assert H._freshness_encore_frais(datetime.now(timezone.utc)) is None
