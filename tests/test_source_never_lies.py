"""Le champ `source` ne peut nommer qu'une source qui a RÉELLEMENT répondu.

L'enveloppe `{source, data, symbol, family}` est le seul endroit où un
appelant apprend d'où vient un chiffre. Trois routes la remplissaient avant
de savoir si la source avait répondu, et gardaient le nom de la source après
l'avoir vue échouer.

Mesuré en production le 2026-08-20, pendant que `/api/v1/health?deep=true`
rendait `fmp {"ok": false}` :

    /ticker/ZZZZ/dividends-splits       {"source":"fmp","data":{"dividends":null,"splits":null}}
    /ticker/ZZZZ/analyst-grades         {"source":"fmp","data":[]}
    /ticker/AAPL/ohlcv?timeframe=1hour  {"source":"fmp","data":[]}
    /ticker/ZZZZ/ohlcv?timeframe=4hour  {"source":"fmp","data":[]}

`ZZZZ` n'existe pas et FMP était en panne : les trois réponses affirment
qu'une source a répondu là où aucune n'a rendu de donnée. Le premier cas est
le plus toxique — `{"dividends": null}` sous `source: "fmp"` se lit « FMP a
répondu que ce titre ne verse pas de dividende ».

Deux mécanismes distincts, un seul défaut :

1. `dividends-splits` — `asyncio.gather(..., return_exceptions=True)` suivi
   d'un `_ok()` qui transformait chaque exception en `None`. La coroutine ne
   levait jamais, donc `try_sources` couronnait `fmp` au premier tour.
2. `analyst-grades` et `ohlcv` intraday — un `base_response` portant
   `"source": "fmp"` construit AVANT le `try`, et survivant à tous les
   `except`.

**Le chemin `ohlcv` intraday a changé de forme le 2026-10-17** : il ne va plus
chez FMP en direct, il descend une chaîne `[yfinance, fmp]` par `_route_chain`.
Le défaut que ce fichier verrouille ne disparaît pas pour autant, il change de
PORTE : `try_sources_chain` tient `result is not None` pour un succès, donc une
liste VIDE serait servie sous un nom de source. Chaque jambe lève
`DataIncompleteError` sur une liste vide, et les tests de la section 3 épinglent
l'INTENTION — « une source n'est jamais nommée sans données » — plutôt que le
nom du fournisseur, qui a déjà changé une fois.

Ce fichier verrouille l'invariant dans les deux sens : `source: "fmp"` quand
FMP rend de la donnée, jamais quand il échoue. Le vocabulaire d'échec est
`"none"`, déjà celui de `_route_chain`, de `markets` et de `macro` — aucun
mot nouveau n'est introduit.

Hors périmètre, et volontairement non traité ici : `FMPService._get` lève
`DataIncompleteError` sur une liste vide, donc « FMP a répondu, il n'y a
rien » et « FMP a échoué » sont indiscernables en amont de ces routes. Les
tests ci-dessous traitent donc les deux pareil — comme le fait déjà
`try_sources` pour toutes les autres familles.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)


# --- Doublures ---------------------------------------------------------------


class _FMP:
    """FMP factice. Une valeur est rendue ; une exception est levée."""

    def __init__(
        self,
        dividends: Any = None,
        splits: Any = None,
        grades: Any = None,
        intraday: Any = None,
    ) -> None:
        self.dividends = dividends
        self.splits = splits
        self.grades = grades
        self.intraday = intraday
        self.calls: list[str] = []

    @staticmethod
    def _serve(value: Any) -> Any:
        if isinstance(value, Exception):
            raise value
        return value

    async def get_dividends_history(self, symbol: str) -> Any:
        self.calls.append(f"dividends:{symbol}")
        return self._serve(self.dividends)

    async def get_splits_history(self, symbol: str) -> Any:
        self.calls.append(f"splits:{symbol}")
        return self._serve(self.splits)

    async def get_grades_consensus(self, symbol: str) -> Any:
        self.calls.append(f"grades:{symbol}")
        return self._serve(self.grades)

    async def get_historical_chart(self, symbol: str, interval: str) -> Any:
        self.calls.append(f"intraday_{interval}:{symbol}")
        return self._serve(self.intraday)


class _YF:
    """yfinance factice. `history` porte la jambe INTRADAY cablee le 2026-10-17.

    Elle n'existait pas : la doublure n'avait aucun `get_history`, donc la jambe
    yfinance de `/ohlcv` intraday levait un `AttributeError` que
    `try_sources_chain` avalait. Les tests intraday de ce fichier auraient donc
    passe **pour la mauvaise raison** - ils auraient constate une absence de
    jambe, pas une source qui ne mente pas. Une doublure incomplete est un faux
    vert, et c'est le plus discret de tous.
    """

    def __init__(
        self, dividends: Any = None, splits: Any = None, history: Any = None
    ) -> None:
        self.dividends = dividends
        self.splits = splits
        self.history = history
        self.calls: list[str] = []

    @staticmethod
    def _serve(value: Any) -> Any:
        if isinstance(value, Exception):
            raise value
        return value

    async def get_dividends(self, symbol: str) -> Any:
        self.calls.append(f"dividends:{symbol}")
        return self._serve(self.dividends)

    async def get_splits(self, symbol: str) -> Any:
        self.calls.append(f"splits:{symbol}")
        return self._serve(self.splits)

    async def get_history(self, symbol, period="max", interval="1d", **kwargs):
        self.calls.append(f"history_{interval}:{symbol}")
        return self._serve(self.history)


def _make_client(fmp: Any = None, yfsvc: Any = None):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler
    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = fmp if fmp is not None else _FMP()
    app.state.edgar = None
    app.state.yfinance = yfsvc if yfsvc is not None else _YF()
    app.state.twelvedata = None
    return TestClient(app)


# Les quatre façons dont une source FMP peut échouer. Elles se rangent en deux
# familles pour `try_sources` (404 d'un côté, 503 de l'autre) mais aucune n'est
# une réponse : le champ `source` doit les traiter toutes pareil.
FMP_FAILURES = [
    pytest.param(TickerNotFoundError(), id="ticker-introuvable"),
    pytest.param(DataIncompleteError(), id="donnees-incompletes"),
    pytest.param(SourceUnavailableError("fmp", "HTTP 503"), id="source-indisponible"),
    pytest.param(RateLimitError("fmp"), id="rate-limit"),
]


# --- 1. dividends-splits -----------------------------------------------------


@pytest.mark.parametrize("failure", FMP_FAILURES)
def test_dividends_splits_never_claims_fmp_when_both_legs_failed(failure: Exception):
    """Le défaut principal, dans sa forme mesurée.

    Deux appels FMP, deux échecs, et pourtant `source: "fmp"` avec deux
    `null`. La règle : deux échecs sur deux, c'est une source en échec.
    """
    body = _make_client(
        _FMP(dividends=failure, splits=failure),
        _YF(dividends=[{"date": "2026-05-12", "amount": 0.26}], splits=[]),
    ).get("/api/v1/ticker/AAPL/dividends-splits").json()

    assert body["source"] != "fmp"
    assert body["source"] == "yfinance"
    assert body["data"]["dividends"] == [{"date": "2026-05-12", "amount": 0.26}]


@pytest.mark.parametrize("failure", FMP_FAILURES)
def test_dividends_splits_never_serves_a_null_under_a_source_that_failed(
    failure: Exception,
):
    """Le cas ZZZZ mesuré : FMP échoue, yfinance aussi, plus rien à servir.

    Ce qui compte n'est pas le code HTTP — c'est qu'aucun corps de réponse ne
    puisse porter `source: "fmp"` avec des `null`. Un `null` sous un nom de
    source se lit « cette source a répondu qu'il n'y a rien ».
    """
    response = _make_client(
        _FMP(dividends=failure, splits=failure),
        _YF(
            dividends=SourceUnavailableError("yfinance", "HTTP 503"),
            splits=SourceUnavailableError("yfinance", "HTTP 503"),
        ),
    ).get("/api/v1/ticker/ZZZZ/dividends-splits")

    assert response.status_code in (404, 503)
    assert response.json().get("source") != "fmp"


def test_dividends_splits_keeps_fmp_when_fmp_really_answered():
    """Non-régression : le chemin nominal n'est pas touché."""
    dividends = [{"date": "2026-05-12", "adjDividend": 0.26}]
    splits = [{"date": "2020-08-31", "numerator": 4, "denominator": 1}]
    body = _make_client(
        _FMP(dividends=dividends, splits=splits), _YF()
    ).get("/api/v1/ticker/AAPL/dividends-splits").json()

    assert body["source"] == "fmp"
    assert body["data"]["dividends"] == dividends
    assert body["data"]["splits"] == splits


def test_dividends_splits_still_serves_fmp_when_only_one_leg_failed():
    """Une jambe sur deux : FMP a bel et bien répondu, on ne le renie pas.

    Traiter un échec partiel comme un échec total jetterait de la vraie
    donnée. La limite connue est nommée dans le docstring du module : en
    amont, `_get` lève `DataIncompleteError` sur une liste vide, donc « pas
    de split » et « l'appel splits a échoué » arrivent ici sous la même
    forme. Les distinguer demande de changer `_get`, pas cette route.
    """
    dividends = [{"date": "2026-05-12", "adjDividend": 0.26}]
    body = _make_client(
        _FMP(dividends=dividends, splits=SourceUnavailableError("fmp", "HTTP 503")),
        _YF(),
    ).get("/api/v1/ticker/AAPL/dividends-splits").json()

    assert body["source"] == "fmp"
    assert body["data"]["dividends"] == dividends
    assert body["data"]["splits"] is None


def test_dividends_splits_reports_a_missing_ticker_as_a_404():
    """`TickerNotFoundError` doit survivre au gather et rester un 404.

    C'est la raison pour laquelle on ne relève pas n'importe laquelle des
    deux exceptions : `try_sources` ne rend 404 que s'il en a vu une.
    """
    response = _make_client(
        _FMP(dividends=TickerNotFoundError(), splits=TickerNotFoundError()),
        _YF(dividends=TickerNotFoundError(), splits=TickerNotFoundError()),
    ).get("/api/v1/ticker/ZZZZ/dividends-splits")

    assert response.status_code == 404


# --- 2. analyst-grades -------------------------------------------------------


@pytest.mark.parametrize("failure", FMP_FAILURES)
def test_analyst_grades_never_claims_fmp_when_fmp_failed(failure: Exception):
    """`base_response` posait `source: "fmp"` avant le `try`.

    Le contrat 200 + `data: []` est conservé — il est documenté et le front
    s'en sert. Seule l'étiquette change.
    """
    response = _make_client(_FMP(grades=failure)).get(
        "/api/v1/ticker/AAPL/analyst-grades"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source"] != "fmp"
    assert body["source"] == "none"
    assert body["data"] == []
    assert body["family"] == "analyst_grades"
    assert body["symbol"] == "AAPL"


def test_analyst_grades_keeps_fmp_when_fmp_really_answered():
    grades = [{"symbol": "AAPL", "strongBuy": 6, "buy": 21, "consensus": "Buy"}]
    body = _make_client(_FMP(grades=grades)).get(
        "/api/v1/ticker/AAPL/analyst-grades"
    ).json()

    assert body["source"] == "fmp"
    assert body["data"] == grades


def test_analyst_grades_serving_an_empty_list_is_not_the_same_as_failing():
    """FMP qui rend `[]` EST une réponse — la source reste nommée.

    La distinction que ce fichier défend n'est pas « données vides » contre
    « données pleines », c'est « a répondu » contre « a échoué ».
    """
    body = _make_client(_FMP(grades=[])).get(
        "/api/v1/ticker/AAPL/analyst-grades"
    ).json()

    assert body["source"] == "fmp"
    assert body["data"] == []


# --- 3. ohlcv intraday : REECRIT SUR SON INTENTION ---------------------------
#
# Ces quatre tests etaient batis sur « FMP est la seule source de l'intraday ».
# C'etait vrai le 2026-08-20 et c'est devenu faux le 2026-10-17, quand une jambe
# yfinance est passee EN TETE de la chaine. Ils ne sont ni supprimes ni
# renumerotes : leur INTENTION - **une source n'est jamais nommee sans
# donnees** - ne depend pas du nom du fournisseur, et c'est elle qu'on epingle.
#
# Ce fichier est le gardien NATUREL de ce lot : ses deux cas d'origine
# documentes en tete sont precisement `/ohlcv?timeframe=1hour` et `4hour`.


@pytest.mark.parametrize("timeframe", ["1hour", "4hour"])
@pytest.mark.parametrize("failure", FMP_FAILURES)
def test_intraday_ohlcv_names_NO_source_when_BOTH_legs_failed(
    failure: Exception, timeframe: str
):
    """Troisieme occurrence du meme motif, invisible depuis `timeframe=1day`.

    C'est pour ca qu'elle avait echappe au releve initial : la matrice de mesure
    n'interrogeait que le defaut, qui passe par `_route`.
    """
    response = _make_client(
        _FMP(intraday=failure),
        _YF(history=SourceUnavailableError("yfinance", "HTTP 503")),
    ).get(f"/api/v1/ticker/AAPL/ohlcv?timeframe={timeframe}")

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "none"
    assert body["data"] == []
    assert body["family"] == "ohlcv"
    assert body["symbol"] == "AAPL"


@pytest.mark.parametrize("timeframe,interval", [("1hour", "1h"), ("4hour", "4h")])
def test_intraday_ohlcv_names_YFINANCE_when_yfinance_really_answered(
    timeframe: str, interval: str
):
    """La jambe neuve est nommee a son succes, et FMP n'est meme pas appele."""
    bars = [{"Datetime": "2026-10-16T14:30:00-04:00", "Close": 1.5, "Volume": 10}]
    fmp = _FMP(intraday=TickerNotFoundError())
    yfsvc = _YF(history=bars)
    body = _make_client(fmp, yfsvc).get(
        f"/api/v1/ticker/AAPL/ohlcv?timeframe={timeframe}"
    ).json()

    assert body["source"] == "yfinance"
    assert body["data"] == bars
    assert yfsvc.calls == [f"history_{interval}:AAPL"]
    assert fmp.calls == []


@pytest.mark.parametrize("timeframe", ["1hour", "4hour"])
def test_intraday_ohlcv_still_names_FMP_when_FMP_really_answered(timeframe: str):
    """Non-regression du cas d'origine : FMP garde son nom quand il repond.

    Il reste en SECOND de la chaine parce qu'il est le seul 4 h **cote** du
    depot, et il recoit le vocabulaire de la ROUTE (`1hour`/`4hour`) : lui
    passer celui de yfinance casserait la jambe en silence.
    """
    candles = [{"date": "2026-08-20 15:30:00", "open": 310.1, "close": 316.8}]
    fmp = _FMP(intraday=candles)
    body = _make_client(
        fmp, _YF(history=SourceUnavailableError("yfinance", "HTTP 503"))
    ).get(f"/api/v1/ticker/AAPL/ohlcv?timeframe={timeframe}").json()

    assert body["source"] == "fmp"
    assert body["data"] == candles
    assert fmp.calls == [f"intraday_{timeframe}:AAPL"]


@pytest.mark.parametrize("timeframe", ["1hour", "4hour"])
def test_an_EMPTY_list_is_never_served_under_a_source_name(timeframe: str):
    """LE DEFAUT QUE LA CHAINE POUVAIT REINTRODUIRE, et par une autre porte.

    `try_sources_chain` tient `result is not None` pour un succes : une liste
    VIDE rendue par une jambe serait donc servie sous le nom de cette jambe.
    C'est exactement le defaut mesure en production le 2026-08-20, atteint par
    un autre mecanisme. Chaque jambe leve `DataIncompleteError` sur une liste
    vide, sur le modele de `_td_series` du chemin `1day`.
    """
    body = _make_client(_FMP(intraday=[]), _YF(history=[])).get(
        f"/api/v1/ticker/AAPL/ohlcv?timeframe={timeframe}"
    ).json()

    assert body["source"] == "none"
    assert body["data"] == []


@pytest.mark.parametrize("timeframe", ["1hour", "4hour"])
def test_an_empty_yfinance_leg_lets_the_chain_reach_FMP(timeframe: str):
    """Et la liste vide ne doit pas non plus ARRETER la chaine en silence.

    Une jambe qui rend `[]` n'a pas repondu : la chaine doit continuer. Sans la
    levee elle s'arreterait la en nommant yfinance sur du vide, et avec une
    levee mal choisie - un `TickerNotFoundError` que `_route` traduirait en
    404 - elle s'arreterait la sans nommer personne.
    """
    candles = [{"date": "2026-08-20 15:30:00", "close": 316.8}]
    fmp = _FMP(intraday=candles)
    body = _make_client(fmp, _YF(history=[])).get(
        f"/api/v1/ticker/AAPL/ohlcv?timeframe={timeframe}"
    ).json()

    assert body["source"] == "fmp"
    assert body["data"] == candles


def test_an_unsupported_timeframe_is_still_a_400():
    """Non-regression : la validation d'entree precede toute notion de source."""
    assert (
        _make_client().get("/api/v1/ticker/AAPL/ohlcv?timeframe=5min").status_code
        == 400
    )


# --- 4. L'invariant, énoncé une fois pour les trois --------------------------


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/ticker/AAPL/dividends-splits",
        "/api/v1/ticker/AAPL/analyst-grades",
        "/api/v1/ticker/AAPL/ohlcv?timeframe=1hour",
    ],
)
@pytest.mark.parametrize("failure", FMP_FAILURES)
def test_no_route_names_fmp_after_fmp_failed(path: str, failure: Exception):
    """L'énoncé du chantier, vérifié sur les trois routes d'un coup.

    Une route ajoutée demain qui reproduirait le motif — un nom de source
    écrit avant le `try` — tombera ici dès qu'elle sera ajoutée à la liste.
    """
    fmp = _FMP(
        dividends=failure, splits=failure, grades=failure, intraday=failure
    )
    yfsvc = _YF(
        dividends=SourceUnavailableError("yfinance", "HTTP 503"),
        splits=SourceUnavailableError("yfinance", "HTTP 503"),
        # La jambe intraday de `/ohlcv` doit tomber ELLE AUSSI, sinon le
        # dernier chemin de cette liste serait servi par yfinance et
        # l'assertion « personne ne nomme fmp » passerait sans rien tester.
        history=SourceUnavailableError("yfinance", "HTTP 503"),
    )
    response = _make_client(fmp, yfsvc).get(path)

    body = response.json() if response.status_code == 200 else {}
    assert body.get("source") != "fmp", f"{path} annonce fmp après un échec fmp"
