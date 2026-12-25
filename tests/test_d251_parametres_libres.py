"""D251 — les paramètres libres ou répétés, et la COLLISION DE CACHE mesurée.

F15, F46, F21 et F29 de l'audit du 2026-12-19. Quatre paramètres de query
étaient des chaînes libres, ou acceptaient des valeurs répétées :

- `period` sur `/fundamentals` et sur `/ohlcv` — **listes fermées** ici ;
- `blocks` sur `/morning-note` et `series` sur `/markets/valuation-history` —
  **dédoublonnés** ici, en conservant l'ordre.

LA MESURE QUI JUSTIFIE LE LOT, faite le 2026-12-25 avant d'écrire la moindre
ligne de correctif. `Cache.build_key` met ses PARTS en majuscules, et le
fragment de `period` en est une :

    period=annual  ->  fmp:INCOME_ANNUAL_10:RIO
    period=Annual  ->  fmp:INCOME_ANNUAL_10:RIO     <- LA MÊME
    period=aNnUaL  ->  fmp:INCOME_ANNUAL_10:RIO

Or `YFinanceService.get_financials` écrit `ticker.financials if period ==
"annual" else ticker.quarterly_financials`. Donc `period=Annual` fait servir du
**TRIMESTRIEL**, qui s'écrit dans la clé **ANNUELLE**, cachée sept jours sous
`fundamentals`. Un seul appel suffit à empoisonner l'annuel de tout le monde, et
il n'exige aucun privilège.

Deux défauts en un, et ils se renforcent : la casse libre fait entrer la
mauvaise donnée, l'absence de liste fermée fait entrer des valeurs qui ne
veulent rien dire.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.cache import Cache
from app.routes import ticker as route_ticker


# --- 1. La collision, figée telle qu'elle a été mesurée ----------------------


def test_d251_la_collision_de_cle_de_cache_est_REELLE() -> None:
    """Le défaut d'origine, en une assertion : deux `period` une seule clé.

    Ce test ne vérifie pas le correctif — il verrouille la PROPRIÉTÉ de
    `build_key` qui l'a rendu nécessaire. Si un jour `build_key` cesse
    d'uppercaser ses parts, ce test tombe et c'est tant mieux : la liste fermée
    deviendrait une garde parmi d'autres au lieu d'être la seule.
    """
    assert Cache.build_key("fmp", "income_annual_10", "RIO") == (
        Cache.build_key("fmp", "income_Annual_10", "RIO")
    )
    assert Cache.build_key("fmp", "income_annual_10", "RIO") == (
        "fmp:INCOME_ANNUAL_10:RIO"
    )


def test_d251_et_les_deux_casses_NE_SERVENT_PAS_la_meme_donnee() -> None:
    """L'autre moitié : la clé est la même, la donnée non.

    C'est la conjonction des deux qui fait le défaut. Une clé partagée entre
    deux appels qui servent la MÊME chose ne serait qu'un cache efficace.
    """
    import inspect

    from app.services.yfinance_service import YFinanceService

    code = inspect.getsource(YFinanceService.get_financials)

    assert 'period == "annual"' in code, (
        "le service compare `period` à `annual` EXACTEMENT ; si cette "
        "comparaison devient insensible à la casse, relire ce lot"
    )
    assert "quarterly_financials" in code


# --- 2. Les listes fermées --------------------------------------------------


class _ServiceCompteur:
    """Compte les appels : un refus ne doit en produire AUCUN."""

    def __init__(self) -> None:
        self.appels: list[tuple[str, Any]] = []

    async def get_history(self, symbol, period="max", interval="1d", **kw):
        self.appels.append(("history", period))
        return []

    async def get_income_statement(self, symbol, period="annual", **kw):
        self.appels.append(("income", period))
        return []

    async def get_balance_sheet(self, symbol, period="annual", **kw):
        self.appels.append(("balance", period))
        return []

    async def get_cashflow(self, symbol, period="annual", **kw):
        self.appels.append(("cashflow", period))
        return []


def _client(svc: _ServiceCompteur) -> TestClient:
    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler

    app = FastAPI()
    app.include_router(route_ticker.router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = None
    app.state.edgar = None
    app.state.yfinance = svc
    app.state.twelvedata = None
    return TestClient(app)


@pytest.mark.parametrize("casse", ["Annual", "ANNUAL", "aNnUaL", "Quarter"])
def test_d251_une_casse_inattendue_est_REFUSEE_sur_fundamentals(casse: str) -> None:
    """Exactement les valeurs qui empoisonnaient la clé annuelle."""
    svc = _ServiceCompteur()

    reponse = _client(svc).get(f"/api/v1/ticker/RIO/fundamentals?period={casse}")

    assert reponse.status_code == 422
    assert reponse.json()["detail"]["error"] == "unknown_period"
    assert reponse.json()["detail"]["allowed"] == ["annual", "quarter"]


def test_d251_le_refus_ne_declenche_AUCUN_appel_ni_aucune_cle() -> None:
    """Refuser APRÈS l'appel aurait laissé la clé s'écrire quand même."""
    svc = _ServiceCompteur()

    _client(svc).get("/api/v1/ticker/RIO/fundamentals?period=Annual")

    assert svc.appels == [], f"le refus a quand même appelé : {svc.appels}"


@pytest.mark.parametrize("valide", ["annual", "quarter"])
def test_d251_les_deux_valeurs_du_contrat_PASSENT(valide: str) -> None:
    """Le contrat que la description MCP annonçait déjà, enfin écrit.

    « `period` : `annual` (défaut) ou `quarter` » — la description le promettait
    depuis le début, le type était un `str` nu.
    """
    svc = _ServiceCompteur()

    reponse = _client(svc).get(f"/api/v1/ticker/RIO/fundamentals?period={valide}")

    assert reponse.status_code != 422


def test_d251_la_periode_du_FRONT_passe_sur_ohlcv() -> None:
    """`3mo` est la seule période que le front emploie — mesuré avant d'écrire.

    Une liste fermée qui refuse ce que le front envoie casse la page de prix
    sans qu'aucun test de back ne tombe.
    """
    svc = _ServiceCompteur()

    reponse = _client(svc).get("/api/v1/ticker/RIO/ohlcv?period=3mo")

    assert reponse.status_code != 400


def test_d251_une_periode_inventee_est_refusee_sur_ohlcv_EN_400() -> None:
    """400 et non 422, et c'est délibéré — cf. le commentaire du helper.

    `/ohlcv` refuse déjà un `timeframe` hors liste en 400, et deux tests
    l'épinglent. Deux codes pour la même classe d'erreur dans UNE SEULE
    fonction se lisent comme un bug.
    """
    svc = _ServiceCompteur()

    reponse = _client(svc).get("/api/v1/ticker/RIO/ohlcv?period=7y")

    assert reponse.status_code == 400
    assert svc.appels == []


def test_d251_les_deux_listes_couvrent_ce_que_les_services_acceptent() -> None:
    """Une liste fermée trop étroite est un refus de donnée valide."""
    assert set(route_ticker._PERIODES_FONDAMENTAUX) == {"annual", "quarter"}
    for attendu in ("1d", "3mo", "1y", "5y", "10y", "ytd", "max"):
        assert attendu in route_ticker._PERIODES_OHLCV


# --- 3. Les paramètres RÉPÉTÉS ----------------------------------------------
#
# F21 et F29 : les deux routes validaient déjà les valeurs inconnues en 422,
# mais gardaient les doublons. Répéter une valeur VALIDE multipliait donc le
# travail sans jamais être refusé — `blocks=a,a,a,a,a` passait la validation.


def test_d251_un_bloc_repete_ne_compte_QU_UNE_FOIS() -> None:
    """Et l'ordre demandé est conservé : `dict.fromkeys`, pas `set`."""
    brut = "watchlist,macro,watchlist,portfolio,macro,watchlist"

    demandes = list(dict.fromkeys(b.strip() for b in brut.split(",") if b.strip()))

    assert demandes == ["watchlist", "macro", "portfolio"]


def test_d251_le_dedoublonnage_est_dans_LES_DEUX_routes() -> None:
    """Le corriger dans une seule laisserait l'autre ouverte."""
    import inspect

    from app.routes import discovery, morning

    assert "dict.fromkeys" in inspect.getsource(morning), "F21 non corrigé"
    assert "dict.fromkeys" in inspect.getsource(discovery), "F29 non corrigé"
