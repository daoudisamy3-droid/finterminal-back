"""« Jamais de 500 » — et trois routes le violaient sur 1 251 tickers.

Mesuré en production le 2026-09-19 sur `OZK`, `SJT` et `IBN` : les familles
`/shareholder-returns`, `/valuation-bands` et `/relative-valuation` rendaient
**HTTP 500 `Internal Server Error`**, en texte brut, pendant que les quatre
autres familles adossées au même payload rendaient un 404 propre.

La cause était structurelle, pas locale : ces trois routes appellent
`relative_value` directement au lieu de passer par `_route`, qui était le SEUL
endroit où `TickerNotFoundError` était traduite en réponse HTTP.

Ces tests tournent sur `app.main.app`, **la vraie application**, et pas sur un
`FastAPI()` construit à la main comme les autres fichiers de ce domaine. C'est
volontaire : ce qui est testé ici n'est pas la logique d'une route mais le
BRANCHEMENT d'un handler global. Un test sur une application reconstruite
passerait sans rien prouver — c'est exactement ce genre d'écart qui a laissé
vivre le défaut.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.main import app
from app.services import relative_value

# Les trois routes fautives, avec la fonction de service que chacune appelle.
ROUTES = [
    ("shareholder-returns", "get_shareholder_returns"),
    ("valuation-bands", "get_valuation_bands"),
    ("relative-valuation", "get_relative_valuation"),
]


class _EmptyResult:
    """Ce que rend `session.execute` : aucune ligne, jamais une erreur."""

    def scalars(self) -> "_EmptyResult":
        return self

    def all(self) -> list[Any]:
        return []

    def scalar_one_or_none(self) -> None:
        return None

    def first(self) -> None:
        # `read_snapshot` lit la date de snapshot de l'univers par `.first()`.
        # Chaque méthode ajoutée ici l'a été parce qu'un appel réel l'exigeait,
        # jamais par précaution : une fausse session qui répond à tout masque
        # le moment où la route change de question.
        return None


class _FakeSession:
    """Une session qui répond « rien » au lieu d'exploser.

    Nécessaire pour `/relative-valuation` SEULEMENT, et la raison mérite d'être
    écrite : cette route interroge la base (pairs, puis secteur) AVANT
    d'appeler le service. Une première version de ce fichier passait `None`, et
    les trois tests de cette route sortaient en 500 — un 500 de FIXTURE, pas le
    500 de production. Il aurait été facile de conclure que le handler ne
    marchait pas sur cette route, alors qu'il n'était jamais atteint.
    """

    async def execute(self, *_args: Any, **_kwargs: Any) -> _EmptyResult:
        return _EmptyResult()


@pytest.fixture()
def client() -> Any:
    """La vraie application, sans cycle de vie : aucun service n'est instancié.

    `get_services` lit `app.state` ; on y pose `None`, ce qui suffit puisque le
    service est monkeypatché juste après.
    """
    app.state.fmp = None
    app.state.edgar = None
    app.state.yfinance = None
    app.dependency_overrides[get_db] = lambda: _FakeSession()
    try:
        yield TestClient(app, raise_server_exceptions=False)
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.parametrize("path,func", ROUTES)
def test_a_ticker_without_facts_gets_a_404_and_NEVER_a_500(
    client: Any, monkeypatch: pytest.MonkeyPatch, path: str, func: str
) -> None:
    """Le défaut mesuré en production, dans les deux sens : plus de 500, et un 404.

    `raise_server_exceptions=False` sur le client est indispensable : sans lui,
    `TestClient` relève l'exception au lieu de rendre la réponse, et le test
    passerait en croyant vérifier un statut qu'il n'a jamais lu.
    """

    async def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise TickerNotFoundError()

    monkeypatch.setattr(relative_value, func, boom)
    response = client.get(f"/api/v1/ticker/OZK/{path}")
    assert response.status_code == 404, response.text
    assert response.status_code != 500


@pytest.mark.parametrize("path,func", ROUTES)
def test_the_body_is_JSON_and_carries_NO_error_label(
    client: Any, monkeypatch: pytest.MonkeyPatch, path: str, func: str
) -> None:
    """Le contrat servi est celui de `_route`, au caractère près.

    La doctrine distingue TROIS causes de 404 sur les routes ticker, et deux
    d'entre elles portent un champ `error` : `out_of_coverage` (la SEC ne
    couvre pas ce titre) et `entity_without_xbrl_facts` (notre résolution est
    tombée sur une entité muette). « Introuvable chez toutes les sources » n'en
    porte AUCUN — c'est ce qui le rend reconnaissable.

    Ajouter une étiquette ici aurait fait répondre deux routes différemment sur
    le même ticker, ce qui est le défaut qu'on corrige et non son remède.
    """

    async def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise TickerNotFoundError()

    monkeypatch.setattr(relative_value, func, boom)
    body = client.get(f"/api/v1/ticker/OZK/{path}").json()
    assert body == {"detail": "Ticker OZK introuvable"}
    assert "error" not in body


@pytest.mark.parametrize("path,func", ROUTES)
def test_a_dead_source_gets_a_503_and_keeps_its_reason_on_the_SERVER(
    client: Any, monkeypatch: pytest.MonkeyPatch, path: str, func: str
) -> None:
    """503 et pas 404 : une source en panne est passagère, le front a raison de
    retenter. Et `reason` agrège des messages bruts de sources — noms de
    classes, conseils d'edgartools, fragments de traceback : il part au journal
    serveur et n'entre jamais dans la réponse."""
    secret = "edgartools: tip -> set EDGAR_IDENTITY, traceback at 0xdeadbeef"

    async def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise SourceUnavailableError("edgar", reason=secret)

    monkeypatch.setattr(relative_value, func, boom)
    response = client.get(f"/api/v1/ticker/OZK/{path}")
    assert response.status_code == 503, response.text
    assert secret not in response.text
    assert "edgartools" not in response.text.lower()


def test_the_handler_reads_the_symbol_from_the_PATH_and_not_from_the_exception(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`TickerNotFoundError` ne porte pas le symbole — sa signature n'accepte
    qu'un `http_status`. Le reconstruire depuis le message serait moins fiable
    que de le lire là où FastAPI l'a déjà décodé, et un symbole faux dans un
    message d'erreur envoie chercher la panne sur le mauvais titre."""

    async def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise TickerNotFoundError()

    monkeypatch.setattr(relative_value, "get_valuation_bands", boom)
    body = client.get("/api/v1/ticker/sjt/valuation-bands").json()
    # Minuscules dans l'URL, majuscules dans la réponse : la casse est
    # normalisée comme le fait `_route`.
    assert body["detail"] == "Ticker SJT introuvable"


def test_the_routed_families_do_NOT_go_through_the_new_handler(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le contrôle qui autorise un handler GLOBAL.

    `_route` lève sa propre `HTTPException`, donc les familles routées ne
    touchent pas ces handlers et ne changent pas d'un octet. Si quelqu'un
    remplaçait un jour cette `HTTPException` par l'exception nue, ce test ne
    tomberait pas — mais le corps servi ici resterait identique, ce qui est la
    propriété qu'on veut : les deux chemins rendent la MÊME réponse.
    """
    called: list[str] = []

    # `plan` : la porte SEC des classes à tiret (D19-1) le passe à `_route`.
    async def fake_try_sources(
        symbol: str, family: str, funcs: Any, plan: Any = None
    ) -> Any:
        called.append(family)
        raise TickerNotFoundError()

    import app.routes.ticker as ticker_module

    monkeypatch.setattr(ticker_module, "try_sources", fake_try_sources)
    response = client.get("/api/v1/ticker/OZK/profile")
    assert response.status_code == 404
    assert response.json() == {"detail": "Ticker OZK introuvable"}
    assert called, "la route routée doit bien être passée par try_sources"
