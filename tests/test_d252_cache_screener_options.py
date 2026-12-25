"""D252 (F37) — `/screener/options` n'avait aucun cache.

Six balayages `DISTINCT` sur `universe` (112 611 lignes) plus neuf agrégats,
mesurés à ~0,7 s dans le commentaire de la route, **à chaque appel**, pour
alimenter des menus déroulants dont les valeurs ne changent qu'au passage d'un
`refresh_universe` — c'est-à-dire manuellement, à cadence trimestrielle.

**CE QUI GARANTIT LA FRAÎCHEUR EST LA DATE DE SNAPSHOT DANS LA CLÉ, PAS LE
TTL.** Un refresh invalide l'entrée *par construction*. C'est la leçon que ce
dépôt a déjà tirée sur les séries BCE : l'ancienne clé ne portait que le nom de
la série, et le jour où `ECB_MAIN_RATE` a changé de série sous-jacente, la MRR
cachée aurait continué d'être servie sous l'étiquette DFR jusqu'à expiration.

Les tests de bout en bout du screener exigent un Postgres jetable (16 sautés
dans `tests/test_screener*.py`). Ceux-ci portent donc sur la clé et sur le
câblage, qui sont précisément ce qu'un oubli casserait en silence.
"""

from __future__ import annotations

import inspect
from datetime import date

from app import config
from app.cache import Cache
from app.routes import screener


def _cle(snapshot: date | None, delisted: bool) -> str:
    return Cache.build_key(
        "screener",
        f"options_v1_{delisted}",
        str(snapshot) if snapshot else "sans_snapshot",
    )


def test_d252_un_refresh_INVALIDE_la_cle_par_construction() -> None:
    """Deux snapshots, deux clés — personne n'a besoin de s'en souvenir."""
    assert _cle(date(2026, 9, 14), False) != _cle(date(2026, 12, 25), False)


def test_d252_include_delisted_ne_PARTAGE_PAS_son_entree() -> None:
    """Les deux appels ne servent pas le même univers.

    Sans ce fragment, le premier appelant figerait le périmètre de l'autre —
    et le défaut serait invisible, les deux réponses ayant la même FORME.
    """
    jour = date(2026, 12, 25)

    assert _cle(jour, True) != _cle(jour, False)


def test_d252_un_univers_SANS_snapshot_ne_se_confond_avec_aucune_date() -> None:
    """Base vide : on ne veut ni planter, ni recycler l'entrée d'un vrai jour."""
    sans = _cle(None, False)

    assert "SANS_SNAPSHOT" in sans
    assert sans != _cle(date(2026, 12, 25), False)


def test_d252_la_route_LIT_le_cache_avant_les_balayages() -> None:
    """L'ordre est tout : lire après coup ne ferait rien gagner.

    La lecture du snapshot a dû remonter d'une centaine de lignes pour ça —
    elle se faisait APRÈS les six balayages, donc bâtir la clé là-bas aurait
    voulu dire payer ce qu'on cherche à éviter avant de pouvoir décider de ne
    pas le payer.
    """
    src = inspect.getsource(screener.options)
    i_cache = src.index("en_cache = await cache.get")
    i_scope = src.index("scope = [] if include_delisted")
    i_distinct = src.index("await distinct(")

    assert i_cache < i_scope < i_distinct, (
        "la lecture du cache doit précéder la construction du périmètre ET "
        "les balayages DISTINCT"
    )


def test_d252_la_route_ECRIT_le_cache() -> None:
    src = inspect.getsource(screener.options)

    assert "await cache.set(" in src
    assert 'config.CACHE_TTL["screener_options"]' in src


def test_d252_le_TTL_existe_et_porte_sa_justification() -> None:
    """Un TTL en dur dans la route serait la faute que ce dépôt proscrit."""
    assert config.CACHE_TTL["screener_options"] == 6 * 3600


def test_d252_un_cache_absent_NE_CASSE_PAS_la_route() -> None:
    """Dégradation gracieuse : `REDIS_URL` absente met `Cache` en no-op.

    La route doit donc fonctionner avec `app.state.cache` à `None` — c'est le
    cas du poste de développement, et c'est la règle transverse du dépôt.
    """
    src = inspect.getsource(screener.options)

    assert 'getattr(request.app.state, "cache", None)' in src
    assert src.count("if cache is not None:") == 2, (
        "lecture ET écriture doivent toutes deux être gardées"
    )
