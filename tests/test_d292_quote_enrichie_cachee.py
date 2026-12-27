"""D292 : la quote enrichie est cachée PAR SYMBOLE, et les deux pages la partagent.

Mesuré le 2026-12-27 : `/macro-context` émettait **48 requêtes HTTP pour 9
symboles** (5,3 par symbole), et sous le budget propre de Yahoo — 2 req/s,
rafale 8 — l'attente théorique `(48 - 8) / 2` vaut **20,00 s** pour **20,84 s**
mesurées. La passerelle abandonne vers 24 s : d'où le 502 sur cache froid.

La cause n'est **ni** la session partagée **ni** Yahoo : c'est notre propre
budget, qui fait ce pour quoi il a été posé. C'est pourquoi le correctif ne
touche pas au budget — « on borne l'appelant, on ne desserre pas le budget » —
mais supprime les requêtes, les mêmes neuf symboles étant déjà lus par la page
Marchés **via cette même fonction**.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.config import CACHE_TTL, YAHOO_RATE_BURST, YAHOO_RATE_LIMIT_PER_SEC
from app.services.yfinance_service import YFinanceService

# Les neuf symboles que `/macro-context` lit pour les six lignes ouvertes.
NEUF = ["BZ=F", "CL=F", "GC=F", "HG=F", "NG=F", "SI=F", "^FTSE", "^GDAXI", "^GSPC"]


class _CacheFaux:
    """Un cache en mémoire qui COMPTE, pour que le partage se prouve."""

    def __init__(self) -> None:
        self.entrees: dict[str, Any] = {}
        self.lectures = 0
        self.ecritures: list[tuple[str, int]] = []

    async def get(self, cle: str) -> Any:
        self.lectures += 1
        return self.entrees.get(cle)

    async def set(self, cle: str, valeur: Any, ttl: int) -> None:
        self.entrees[cle] = valeur
        self.ecritures.append((cle, ttl))


def test_le_second_appel_du_MEME_symbole_n_emet_RIEN(monkeypatch) -> None:
    cache = _CacheFaux()
    appels: list[str] = []

    def _fetch(symbole: str) -> dict[str, Any]:
        appels.append(symbole)
        return {"closes": [1.0] * 40, "currency": "USD", "quote": {}}

    y = YFinanceService.__new__(YFinanceService)
    y.cache = cache
    monkeypatch.setattr(y, "_sync_fetch_market_history", _fetch, raising=False)
    monkeypatch.setattr(
        "app.services.markets_enrichment.build_enriched_quote",
        lambda *a, **k: {"symbol": a[0], "price": 1.0},
    )

    async def _scenario():
        return (
            await y.get_yahoo_quote_enriched("^GSPC"),
            await y.get_yahoo_quote_enriched("^GSPC"),
        )

    premier, second = asyncio.run(_scenario())

    assert premier == second
    assert appels == ["^GSPC"], (
        "le second appel doit être servi par le cache, pas par le réseau"
    )


def test_les_NEUF_symboles_sont_payes_UNE_SEULE_FOIS_pour_DEUX_pages(
    monkeypatch,
) -> None:
    """Le cœur de D292 : la page Marchés et `/macro-context` partagent l'unité."""
    cache = _CacheFaux()
    appels: list[str] = []

    def _fetch(symbole: str) -> dict[str, Any]:
        appels.append(symbole)
        return {"closes": [1.0] * 40, "currency": "USD", "quote": {}}

    y = YFinanceService.__new__(YFinanceService)
    y.cache = cache
    monkeypatch.setattr(y, "_sync_fetch_market_history", _fetch, raising=False)
    monkeypatch.setattr(
        "app.services.markets_enrichment.build_enriched_quote",
        lambda *a, **k: {"symbol": a[0], "price": 1.0},
    )

    async def _deux_pages():
        # Première page : les neuf symboles sont lus.
        await asyncio.gather(*(y.get_yahoo_quote_enriched(s) for s in NEUF))
        apres = len(appels)
        # Seconde page, les MÊMES symboles : plus rien ne doit sortir.
        await asyncio.gather(*(y.get_yahoo_quote_enriched(s) for s in NEUF))
        return apres

    apres_page_1 = asyncio.run(_deux_pages())

    assert apres_page_1 == 9, f"la première page lit les neuf, pas {apres_page_1}"
    assert len(appels) == 9, (
        f"la seconde page a émis {len(appels) - 9} lecture(s) de trop : "
        "les deux pages doivent partager l'unité cachée"
    )


def test_un_ECHEC_n_est_JAMAIS_cache(monkeypatch) -> None:
    """Un échec caché 300 s est indiscernable d'un symbole qui n'existe pas."""
    cache = _CacheFaux()

    def _fetch(symbole: str) -> None:
        return None

    y = YFinanceService.__new__(YFinanceService)
    y.cache = cache
    monkeypatch.setattr(y, "_sync_fetch_market_history", _fetch, raising=False)

    assert asyncio.run(y.get_yahoo_quote_enriched("ZZZZ")) is None
    assert cache.ecritures == [], "aucun échec ne doit être écrit au cache"


def test_une_EXCEPTION_n_est_JAMAIS_cachee(monkeypatch) -> None:
    cache = _CacheFaux()

    def _fetch(symbole: str) -> None:
        raise RuntimeError("Yahoo muet")

    y = YFinanceService.__new__(YFinanceService)
    y.cache = cache
    monkeypatch.setattr(y, "_sync_fetch_market_history", _fetch, raising=False)

    assert asyncio.run(y.get_yahoo_quote_enriched("^GSPC")) is None
    assert cache.ecritures == []


def test_le_TTL_est_markets_et_PAS_quote(monkeypatch) -> None:
    """À 60 s, l'entrée expirerait quatre fois par TTL externe.

    Le correctif ne corrigerait alors presque rien tout en ajoutant un étage de
    retard — c'est l'arbitrage C4 du lot, et il est verrouillé ici.
    """
    cache = _CacheFaux()
    monkeypatch.setattr(
        "app.services.markets_enrichment.build_enriched_quote",
        lambda *a, **k: {"symbol": a[0]},
    )
    y = YFinanceService.__new__(YFinanceService)
    y.cache = cache
    monkeypatch.setattr(
        y,
        "_sync_fetch_market_history",
        lambda s: {"closes": [1.0] * 40, "currency": "USD", "quote": {}},
        raising=False,
    )

    asyncio.run(y.get_yahoo_quote_enriched("^GSPC"))

    assert len(cache.ecritures) == 1
    _, ttl = cache.ecritures[0]
    assert ttl == CACHE_TTL["markets"] == 300
    assert ttl != CACHE_TTL["quote"], (
        "le TTL `quote` (60 s) ferait revenir les 48 requêtes quatre fois "
        "par TTL externe"
    )


def test_la_cle_porte_une_version_DE_FORME() -> None:
    """Invariant du dépôt : un payload caché porte sa version dans sa clé."""
    assert YFinanceService._ENRICHED_QUOTE_CACHE_VERSION == "v1"
    from app.cache import Cache

    cle = Cache.build_key(
        "yfinance",
        f"enriched_quote_{YFinanceService._ENRICHED_QUOTE_CACHE_VERSION}",
        "^GSPC",
    )
    assert "ENRICHED_QUOTE_V1" in cle.upper(), cle


def test_le_budget_Yahoo_N_A_PAS_ETE_DESSERRE() -> None:
    """Le correctif supprime des requêtes ; il ne relâche pas la contrainte.

    « On borne l'appelant, on ne desserre pas le budget. » Si un jour quelqu'un
    remonte ce débit pour « régler » un 502, ce test doit l'arrêter : la mesure
    de D292 dit que 48 requêtes à 2 req/s coûtent 20 s, et la bonne réponse est
    d'en émettre moins, pas d'aller plus vite chez un fournisseur sans contrat.
    """
    assert YAHOO_RATE_LIMIT_PER_SEC == 2.0
    assert YAHOO_RATE_BURST == 8
    attente_theorique = (48 - YAHOO_RATE_BURST) / YAHOO_RATE_LIMIT_PER_SEC
    assert attente_theorique == 20.0, (
        "la mesure du lot repose sur ce budget : 48 requêtes, 20,00 s théoriques "
        f"contre 20,84 s mesurées — ici {attente_theorique}"
    )


def test_la_fonction_est_bien_le_chemin_COMMUN_des_deux_pages() -> None:
    """Si `_market_snapshot` cessait d'appeler cette fonction, le partage tombe."""
    import inspect

    source = inspect.getsource(YFinanceService._market_snapshot)
    assert "get_yahoo_quote_enriched" in source, (
        "la page Marchés doit lire par la MÊME fonction, sinon le cache par "
        "symbole ne sert plus qu'une page et D292 revient"
    )


def test_les_NEUF_symboles_sont_TOUS_dans_les_snapshots_de_la_page_Marches() -> None:
    """9 sur 9, mesuré — c'est ce qui rend le partage total et non partiel."""
    indices = set(YFinanceService.YAHOO_INDICES.values())
    commodities = set(YFinanceService.YAHOO_COMMODITIES.values())
    manquants = sorted(set(NEUF) - (indices | commodities))
    assert manquants == [], (
        f"{manquants} ne sont plus servis par la page Marchés : le partage "
        "mesuré à 9 sur 9 a été rompu"
    )


def test_le_document_porte_la_CAUSE_REELLE_et_mon_erreur() -> None:
    from pathlib import Path

    texte = (
        Path(__file__).resolve().parent.parent
        / "docs"
        / "phase0"
        / "d292-macro-context-502.md"
    ).read_text(encoding="utf-8")
    for attendu in (
        "48",  # les requêtes réellement émises
        "5,3",  # par symbole
        "20,00 s",  # la théorie
        "20,84 s",  # la mesure
        "ma phrase ci-dessus était fausse",  # l'aveu, pas une correction muette
        "D296",  # ce qui n'est pas réparé
        "600 s",  # l'empilement, nommé
    ):
        assert attendu in texte, f"{attendu!r} absent du document de mesures"
