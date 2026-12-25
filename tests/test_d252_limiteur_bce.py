"""D252 (F64) — la BCE a son propre budget de débit, et il est vérifiable.

Ce que ces tests verrouillent, et pourquoi chacun existe :

- **un seul point de sortie** dans le client. C'est la garantie la plus utile :
  un second `self.client.get` serait un appel hors budget, et **aucun test
  fonctionnel ne le dirait**. C'est la même forme de garde que le dépôt a dû
  écrire pour `SEC_LIMITER`, dont la sanction est un bannissement par IP.
- **le budget est CELUI DE LA BCE**, jamais celui d'un autre hôte. « Un limiteur
  par fournisseur, aucune exception de commodité » — et une exception de
  commodité ne casse rien de visible, ce qui est précisément le problème.
- **la rafale MESURÉE passe sans attendre.** 22 appels, c'est la courbe euro
  servie dans ses deux variantes de notation, mesurée par
  `scripts/measure_d252_limiteurs_yahoo_bce.py`. Un limiteur qui ferait
  attendre une page réellement servie protégerait de rien en gênant tout.
- **et au-delà, il MORD.** Un limiteur qui n'attend jamais n'est pas un
  limiteur ; ce test est ce qui empêche la rafale de monter jusqu'à l'inutilité.
"""

from __future__ import annotations

import ast
import asyncio
import pathlib
from datetime import date
from typing import Any

import pytest

from app.cache import Cache
from app.config import ECB_RATE_BURST, ECB_RATE_LIMIT_PER_SEC
from app.services.ecb import ECB_LIMITER, EcbClient
from app.services.rate_limiter import RateLimiter

MODULE = pathlib.Path("app/services/ecb.py")

# La rafale la plus lourde que le code émette, MESURÉE (sans réseau) :
# la courbe euro dans ses deux variantes de notation.
RAFALE_MESUREE_LA_PLUS_LOURDE = 22


def run(coro: Any) -> Any:
    return asyncio.run(coro)


class _Reponse:
    status_code = 200

    def json(self) -> dict[str, Any]:
        return {"dataSets": [], "structure": {}}

    def raise_for_status(self) -> None:
        return None


class _Sortie:
    """Compte les sorties HTTP du client."""

    def __init__(self) -> None:
        self.appels = 0

    async def get(self, _url: str, params: Any = None, **_: Any) -> _Reponse:
        self.appels += 1
        return _Reponse()


# --- 1. un seul point de sortie ---------------------------------------------


def test_le_client_bce_n_a_QU_UN_point_de_sortie_HTTP():
    """Un second serait un appel hors budget, invisible à tout test fonctionnel."""
    arbre = ast.parse(MODULE.read_text(encoding="utf-8"))
    sorties = [
        noeud
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.Call)
        and isinstance(noeud.func, ast.Attribute)
        and noeud.func.attr == "get"
        and isinstance(noeud.func.value, ast.Attribute)
        and noeud.func.value.attr == "client"
    ]
    assert len(sorties) == 1, [n.lineno for n in sorties]


def test_chaque_sortie_HTTP_est_precedee_d_un_acquire():
    """Et le `acquire` est bien celui du limiteur porté par le client."""
    texte = MODULE.read_text(encoding="utf-8")
    assert texte.count("await self.limiter.acquire()") == 1
    avant = texte.index("await self.limiter.acquire()")
    apres = texte.index("resp = await self.client.get(")
    assert avant < apres, "le créneau se prend AVANT la requête, jamais après"


# --- 2. le budget est celui de la BCE ----------------------------------------


def test_le_limiteur_est_CELUI_DE_LA_BCE_et_pas_celui_d_un_autre_hote():
    from app.services.bundesbank import BUNDESBANK_LIMITER
    from app.services.edgar import SEC_LIMITER
    from app.services.fred import FRED_LIMITER

    for autre in (SEC_LIMITER, BUNDESBANK_LIMITER, FRED_LIMITER):
        assert ECB_LIMITER is not autre
    assert ECB_LIMITER.rate_per_sec == ECB_RATE_LIMIT_PER_SEC
    assert ECB_LIMITER.capacity == ECB_RATE_BURST


def test_le_client_partage_le_limiteur_du_module_par_defaut():
    """Injectable pour les tests seulement, comme `SEC_LIMITER`."""
    assert EcbClient(Cache()).limiter is ECB_LIMITER
    propre = RateLimiter(10.0, capacity=3)
    assert EcbClient(Cache(), limiter=propre).limiter is propre


# --- 3. la rafale mesurée passe, et au-delà le limiteur mord -----------------


def test_la_rafale_MESUREE_la_plus_lourde_passe_sans_aucune_attente():
    """22 appels : la courbe euro dans ses deux variantes.

    Une horloge figée : si un créneau devait attendre, le sommeil serait appelé.
    """
    sommeils: list[float] = []

    async def _dormir(duree: float) -> None:
        sommeils.append(duree)

    limiteur = RateLimiter(
        ECB_RATE_LIMIT_PER_SEC,
        capacity=ECB_RATE_BURST,
        clock=lambda: 1000.0,
        async_sleep=_dormir,
    )

    async def _rafale() -> None:
        for _ in range(RAFALE_MESUREE_LA_PLUS_LOURDE):
            await limiteur.acquire()

    run(_rafale())
    assert sommeils == [], (
        "la page la plus lourde réellement servie attend : le budget gênerait "
        f"le trafic légitime sans rien protéger — attentes {sommeils[:3]}"
    )
    assert ECB_RATE_BURST >= RAFALE_MESUREE_LA_PLUS_LOURDE


def test_au_dela_de_la_rafale_le_limiteur_MORD():
    """Un limiteur qui n'attend jamais n'est pas un limiteur."""
    sommeils: list[float] = []

    async def _dormir(duree: float) -> None:
        sommeils.append(duree)

    limiteur = RateLimiter(
        ECB_RATE_LIMIT_PER_SEC,
        capacity=ECB_RATE_BURST,
        clock=lambda: 1000.0,
        async_sleep=_dormir,
    )

    async def _trop() -> None:
        for _ in range(ECB_RATE_BURST + 3):
            await limiteur.acquire()

    run(_trop())
    assert len(sommeils) == 3, sommeils
    assert all(d > 0 for d in sommeils), sommeils


# --- 4. le chemin réel passe bien par le budget ------------------------------


def test_un_appel_reel_du_client_consomme_un_creneau():
    """Le compte des créneaux suit le compte des requêtes, pas l'inverse."""
    creneaux: list[int] = []

    class _Compteur(RateLimiter):
        async def acquire(self) -> None:  # type: ignore[override]
            creneaux.append(1)

    client = EcbClient(Cache(), limiter=_Compteur(100.0, capacity=100))
    sortie = _Sortie()
    client.client = sortie  # type: ignore[assignment]

    run(
        client.get_curve_series_history(
            "G_N_A.SR_10Y", date(2024, 1, 1), date(2026, 12, 1)
        )
    )

    assert sortie.appels == 1
    assert len(creneaux) == sortie.appels


def test_le_tableau_de_bord_consomme_un_creneau_par_requete():
    """Sept séries, sept requêtes, sept créneaux — aucun appel hors budget."""
    creneaux: list[int] = []

    class _Compteur(RateLimiter):
        async def acquire(self) -> None:  # type: ignore[override]
            creneaux.append(1)

    client = EcbClient(Cache(), limiter=_Compteur(100.0, capacity=100))
    sortie = _Sortie()
    client.client = sortie  # type: ignore[assignment]

    run(client.get_macro_dashboard_eu())

    assert sortie.appels == 7, sortie.appels
    assert len(creneaux) == sortie.appels
