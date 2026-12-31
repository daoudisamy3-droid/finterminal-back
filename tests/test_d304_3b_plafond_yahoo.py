"""D304-3b — le plafond qui rend vraiment le fil d'un appel Yahoo.

Mesuré par D304-3 (`docs/phase0/d304-3-plafond-yahoo.md`) : un `wait_for`
expiré rend la RÉPONSE et garde le FIL (4 fonctions sur 4 encore en cours), et
sous le verrou global de yfinance les appels abandonnés restent en file — six
appels d'une seconde sortent en série jusqu'à 12,21 s. Le correctif : un
drapeau d'abandon, porté par une `ContextVar` que `to_thread` recopie, levé à
l'expiration du plafond et lu par la session AVANT le jeton de débit et AVANT
la requête.

Tout ici est hors réseau : les requêtes visent un port local fermé, et un test
qui les verrait partir sortirait sur une erreur de connexion, pas sur
l'abandon.
"""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any

import pytest

from app.exceptions import SourceUnavailableError
from app.services import yfinance_service as yfs
from app.services.rate_limiter import RateLimiter

# Port 9 de la boucle locale : rien n'y écoute, une requête émise lèverait une
# erreur de connexion — c'est ce qui prouve qu'aucune n'est partie.
_URL_FERMEE = "http://127.0.0.1:9/"


class _NoCache:
    async def get(self, key: str) -> Any:
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        return None


class _LimiteurCompteur:
    """Compte les jetons pris ; `pendant` s'exécute pendant la prise."""

    def __init__(self, pendant: Any = None) -> None:
        self.pris = 0
        self.pendant = pendant

    def acquire_sync(self) -> None:
        self.pris += 1
        if self.pendant is not None:
            self.pendant()


def _service(plafond: float) -> yfs.YFinanceService:
    svc = yfs.YFinanceService(_NoCache(), limiter=RateLimiter(1000.0, 1000, max_wait=None))
    svc.call_ceiling_s = plafond
    return svc


# ---------------------------------------------------------------------------
# La session lit le drapeau
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("verbe", ["get", "post", "request"])
def test_un_drapeau_leve_arrete_la_requete_AVANT_le_jeton_de_debit(verbe: str) -> None:
    """Le jeton peut coûter 60 s (m5) et se prend sous le verrou de yfinance.

    Un appel abandonné qui obtient le verrou doit en sortir en un instant :
    ni jeton consommé, ni requête émise.
    """
    limiteur = _LimiteurCompteur()
    session = yfs._SessionMesuree(impersonate="chrome124", limiter=limiteur)  # type: ignore[arg-type]
    drapeau = threading.Event()
    drapeau.set()
    jeton = yfs._ABANDON.set(drapeau)
    try:
        with pytest.raises(yfs.AppelAbandonne):
            if verbe == "request":
                session.request("GET", _URL_FERMEE, timeout=1)
            else:
                getattr(session, verbe)(_URL_FERMEE, timeout=1)
    finally:
        yfs._ABANDON.reset(jeton)
    assert limiteur.pris == 0


def test_un_drapeau_leve_PENDANT_l_attente_du_jeton_arrete_la_requete() -> None:
    """L'attente du jeton est la plus longue étape (jusqu'à 60 s) : relire après."""
    drapeau = threading.Event()
    limiteur = _LimiteurCompteur(pendant=drapeau.set)
    session = yfs._SessionMesuree(impersonate="chrome124", limiter=limiteur)  # type: ignore[arg-type]
    jeton = yfs._ABANDON.set(drapeau)
    try:
        with pytest.raises(yfs.AppelAbandonne):
            session.get(_URL_FERMEE, timeout=1)
    finally:
        yfs._ABANDON.reset(jeton)
    assert limiteur.pris == 1


def test_sans_drapeau_la_session_se_comporte_comme_avant() -> None:
    """Hors d'un appel plafonné (scripts, autres modules), rien ne change."""
    limiteur = _LimiteurCompteur()
    session = yfs._SessionMesuree(impersonate="chrome124", limiter=limiteur)  # type: ignore[arg-type]
    assert yfs._ABANDON.get() is None
    with pytest.raises(Exception) as e:
        session.get(_URL_FERMEE, timeout=1)
    assert not isinstance(e.value, yfs.AppelAbandonne), "la requête devait partir"
    assert limiteur.pris == 1


# ---------------------------------------------------------------------------
# Les deux portes vers un fil
# ---------------------------------------------------------------------------


def _bloquante(vu: dict[str, Any]) -> Any:
    """Tient le fil jusqu'à ce que SON drapeau se lève (au plus 5 s)."""

    def _f() -> None:
        drapeau = yfs._ABANDON.get()
        vu["drapeau_dans_le_fil"] = drapeau is not None
        t0 = time.monotonic()
        if drapeau is not None:
            vu["leve"] = drapeau.wait(5)
        vu["fil_tenu_s"] = time.monotonic() - t0

    return _f


def test_safe_call_plafonne_rend_SourceUnavailable_ET_rend_le_fil() -> None:
    vu: dict[str, Any] = {}
    svc = _service(0.2)

    async def main() -> float:
        t0 = time.monotonic()
        with pytest.raises(SourceUnavailableError) as e:
            await svc._safe_call(_bloquante(vu))
        rendu = time.monotonic() - t0
        assert "délai" in e.value.reason
        assert e.value.source == "yfinance"
        await asyncio.sleep(0.3)
        return rendu

    rendu = asyncio.run(main())
    assert rendu < 1.0
    assert vu["drapeau_dans_le_fil"] is True
    assert vu["leve"] is True, "le fil n'a pas vu le drapeau : il reste tenu"
    assert vu["fil_tenu_s"] < 1.0


def test_safe_call_sous_le_plafond_rend_la_valeur_et_ne_laisse_aucun_drapeau() -> None:
    svc = _service(5.0)

    async def main() -> Any:
        valeur = await svc._safe_call(lambda: 42)
        return valeur, yfs._ABANDON.get()

    valeur, apres = asyncio.run(main())
    assert valeur == 42
    assert apres is None, "le drapeau d'un appel ne doit pas survivre à l'appel"


def test_safe_call_une_erreur_du_fil_n_est_PAS_un_depassement() -> None:
    """Un `TimeoutError` levé PAR la source reste classé comme avant."""
    svc = _service(5.0)

    def _leve() -> None:
        raise TimeoutError("lecture interne")

    async def main() -> None:
        with pytest.raises(SourceUnavailableError) as e:
            await svc._safe_call(_leve)
        assert "délai" not in e.value.reason

    asyncio.run(main())


def test_deux_appels_simultanes_ont_chacun_LEUR_drapeau() -> None:
    """Le plafond de l'un ne doit pas abandonner l'autre."""
    svc = _service(0.3)
    vu_lent: dict[str, Any] = {}

    def _rapide() -> bool:
        time.sleep(0.5)
        drapeau = yfs._ABANDON.get()
        return drapeau is not None and not drapeau.is_set()

    async def main() -> Any:
        svc_rapide = _service(5.0)
        return await asyncio.gather(
            svc._safe_call(_bloquante(vu_lent)),
            svc_rapide._safe_call(_rapide),
            return_exceptions=True,
        )

    lent, rapide = asyncio.run(main())
    assert isinstance(lent, SourceUnavailableError)
    assert rapide is True, "l'appel sous son plafond a vu un drapeau levé"


def test_la_quote_enrichie_est_plafonnee_et_rend_le_fil(monkeypatch) -> None:
    """La seconde porte, celle des pages Marchés : elle ne passe pas par `_safe_call`.

    Son contrat reste `None` sur un échec (ses deux appelants rendent `None`
    pour toute exception), mais le fil est rendu.
    """
    vu: dict[str, Any] = {}
    svc = _service(0.2)
    bloque = _bloquante(vu)
    monkeypatch.setattr(svc, "_sync_fetch_market_history", lambda sym: bloque())

    async def main() -> Any:
        t0 = time.monotonic()
        res = await svc.get_yahoo_quote_enriched("^GSPC")
        rendu = time.monotonic() - t0
        await asyncio.sleep(0.3)
        return res, rendu

    res, rendu = asyncio.run(main())
    assert res is None
    assert rendu < 1.0
    assert vu["leve"] is True
    assert vu["fil_tenu_s"] < 1.0


def test_le_plafond_par_defaut_couvre_le_jeton_ET_une_requete() -> None:
    """90 s = 60 s d'attente de jeton (m5) + 30 s de délai d'une requête yfinance (m2).

    Sous ce plafond, aucun appel que le limiteur accepte et qu'une source qui
    répond termine n'est coupé ; `/macro-context` à froid (20,84 s, D296)
    passe largement.
    """
    from app.config import YAHOO_CALL_CEILING_SECONDS
    from app.services.rate_limiter import DEFAULT_MAX_WAIT_SECONDS

    assert YAHOO_CALL_CEILING_SECONDS == DEFAULT_MAX_WAIT_SECONDS + 30.0
    assert yfs.YFinanceService(_NoCache()).call_ceiling_s == YAHOO_CALL_CEILING_SECONDS
