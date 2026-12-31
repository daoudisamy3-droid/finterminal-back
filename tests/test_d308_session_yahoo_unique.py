"""D308 — yfinance n'a qu'UNE session pour tout le processus.

`YfData` est un singleton, et chaque `yf.Ticker(..., session=X)` (comme
`yf.Sector`, `yf.Search`, `yf.Lookup`, `yf.screen`) REMPLACE sa session. Mesuré
le 2026-12-31 par D304-3b (m7) : après un `Ticker` de `fx.py`, yfinance émet
par une `Session` ordinaire, y compris pour un `Ticker` du service créé AVANT —
donc hors du budget Yahoo (D252) et sans le drapeau d'abandon (D304-3b).

La garde : les trois modules qui parlent à yfinance hors du service lui
passent eux aussi une `_SessionMesuree` sur `YAHOO_LIMITER`. Aucune requête
n'est émise par ces tests.
"""

import threading

import pytest
import yfinance as yf
from yfinance.data import YfData

from app.services import yfinance_service as yfs
from app.services.fx import FXService
from app.services.yahoo_discovery import YahooDiscoveryService
from app.services.yahoo_global_screener import YahooGlobalScreener


class _NullCache:
    async def get(self, *a, **k):
        return None

    async def set(self, *a, **k):
        return None


def _sessions():
    """La session que chaque module passe à yfinance, et son empreinte d'avant."""
    return {
        "fx": (FXService(cache=_NullCache()).session, "chrome124"),
        "discovery": (YahooDiscoveryService(cache=_NullCache())._get_session(), "chrome"),
        "screener": (YahooGlobalScreener(cache=_NullCache())._get_session(), "chrome"),
    }


@pytest.mark.parametrize("module", ["fx", "discovery", "screener"])
def test_chaque_module_passe_une_session_mesuree_sur_le_budget_commun(module):
    session, empreinte = _sessions()[module]
    assert isinstance(session, yfs._SessionMesuree)
    assert session._fin_limiter is yfs.YAHOO_LIMITER
    # L'empreinte navigateur de chaque module est gardée telle qu'avant D308.
    assert session.impersonate == empreinte


@pytest.mark.parametrize("module", ["fx", "discovery", "screener"])
def test_la_session_vue_par_yfinance_reste_mesuree_quel_que_soit_l_ordre(module):
    """m7 rejoué : un Ticker du service, puis celui d'un autre module."""
    service = yfs.YFinanceService.__new__(yfs.YFinanceService)
    service.session = yfs._SessionMesuree(
        impersonate="chrome124", limiter=yfs.YAHOO_LIMITER
    )
    avant = yf.Ticker("^GSPC", session=service.session)
    autre, _ = _sessions()[module]
    yf.Ticker("EURUSD=X", session=autre)
    assert isinstance(YfData()._session, yfs._SessionMesuree)
    assert isinstance(avant._data._session, yfs._SessionMesuree)


@pytest.mark.parametrize("module", ["fx", "discovery", "screener"])
def test_un_appel_abandonne_ne_part_pas_par_la_session_d_un_autre_module(module):
    """Le drapeau D304-3b est lu AVANT toute requête : rien n'est émis."""
    session, _ = _sessions()[module]
    drapeau = threading.Event()
    drapeau.set()
    jeton = yfs._ABANDON.set(drapeau)
    try:
        with pytest.raises(yfs.AppelAbandonne):
            session.get("https://query2.finance.yahoo.com/v1/test/getcrumb")
    finally:
        yfs._ABANDON.reset(jeton)
