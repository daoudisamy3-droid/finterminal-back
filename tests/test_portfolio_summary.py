"""Tests de `/portfolio/summary` — fraîcheur du prix et honnêteté du payload.

Le bug corrigé ici n'était pas un mauvais calcul : c'était un bon prix lu par
la mauvaise clé de cache. `.info` mêle un profil hebdomadaire et un instantané
de marché ; `/summary` prenait le prix sous le TTL du profil (7 jours) et a
servi les quatre lignes du portefeuille aux clôtures du 14/08 jusqu'au 20/08 —
AIXA à 41,27 contre 37,30 en clôture, soit +10,6 % sur la ligne.

Ces tests verrouillent donc deux choses distinctes : la CLÉ empruntée (un test
de fraîcheur qui ne regarde pas les chiffres mais la porte par laquelle ils
entrent), et ce que le payload DIT du prix qu'il sert.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import pytest

from app.config import CACHE_TTL
from app.services.portfolio_service import (
    SUMMARY_SHAPE_VERSION,
    PortfolioService,
    _epoch_to_iso,
)


def run(coro: Any) -> Any:
    """Même pattern que le reste de la suite : pas de pytest-asyncio."""
    return asyncio.run(coro)


# 2026-08-19 20:00:03 UTC — le `regularMarketTime` réellement servi par
# yfinance pour EOG à la clôture NYSE du jour de l'incident.
_MARKET_TIME = 1787169603
_MARKET_TIME_ISO = "2026-08-19T20:00:03Z"


class _FakeYFinance:
    """Compte les appels par méthode : c'est la clé lue qui est testée ici."""

    def __init__(
        self,
        info: dict[str, Any] | None = None,
        splits: dict[str, dict[str, Any]] | None = None,
        dividends: dict[str, dict[str, Any]] | None = None,
        **quotes: dict[str, Any],
    ):
        self._quotes = quotes
        self._info = info or {}
        self._splits = splits or {}
        self._dividends = dividends or {}
        self.info_calls: list[str] = []
        self.quote_calls: list[str] = []
        self.splits_calls: list[str] = []
        self.dividend_calls: list[str] = []

    async def get_info(self, symbol: str) -> dict[str, Any]:
        self.info_calls.append(symbol)
        return dict(self._info)

    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        return []  # aucune division autour de l'instant lu (D140)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        """`/summary` remet les quantités dans la base du prix qu'il sert.

        La doublure implémente donc ce contrat-là aussi : un fake qui n'a pas
        les méthodes du service qu'il remplace fait passer les tests pour une
        raison qui n'a rien à voir avec ce qu'ils vérifient. Par défaut, aucun
        split — le cas des quatre lignes réelles.
        """
        self.splits_calls.append(symbol)
        return dict(self._splits.get(symbol, {}))

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        """`/summary` rapproche désormais les dividendes détachés.

        Le double implémente ce contrat-là aussi, et le défaut — aucun
        détachement — n'est pas neutre : il autorise `dividends_native: 0.0`
        comme un FAIT mesuré. Un double sans cette méthode ferait servir `null`
        partout et les tests de total EUR tomberaient pour une raison qui n'a
        rien à voir avec ce qu'ils vérifient. C'est la leçon déjà écrite dans
        `load_split_map`, sur la méthode suivante.
        """
        self.dividend_calls.append(symbol)
        return dict(self._dividends.get(symbol, {}))

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        self.quote_calls.append(symbol)
        key = symbol.replace(".", "_")
        if key not in self._quotes:
            raise RuntimeError(f"pas de cotation pour {symbol}")
        return dict(self._quotes[key])


class _FakeFX:
    """`as_of` par défaut renseigné : c'est le régime nominal en prod.

    `as_of=None` reste possible et sert le cas de repli — `.info` indisponible,
    taux servi depuis le close quotidien, provenance sans horodatage.
    """

    def __init__(
        self,
        eurusd: float | None = 1.1698642969,
        as_of: str | None = "2026-08-20T20:03:53+00:00",
    ) -> None:
        self._eurusd = eurusd
        self._as_of = as_of

    async def get_eurusd_rate_current(self) -> float | None:
        return self._eurusd

    async def get_eurusd_snapshot(self) -> dict:
        return {"rate": self._eurusd, "as_of": self._as_of}

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return 1.0 / eurusd if eurusd else None


class _FakeDB:
    """Assez de SQLAlchemy pour que `_load_transactions` tourne, pas plus."""

    def __init__(self, transactions: list[dict[str, Any]]) -> None:
        self._transactions = transactions

    async def execute(self, _stmt: Any) -> "_FakeDB":
        return self

    def scalars(self) -> "_FakeDB":
        return self

    def mappings(self) -> "_NoUniverseRows":
        """`/summary` lit aussi `universe.sector`, en UNE requête de plus.

        Le double implémente donc les deux chemins de résultat : `.scalars()`
        pour les transactions, `.mappings()` pour les secteurs. Un double qui
        n'a pas les méthodes de ce qu'il remplace ferait passer les tests pour
        une raison sans rapport avec ce qu'ils vérifient — la leçon déjà écrite
        ici même sur `get_dividends`.
        """
        return _NoUniverseRows()

    def all(self) -> list[Any]:
        return [_FakeRow(tx) for tx in self._transactions]


class _NoUniverseRows:
    """Aucune ligne d'univers servie : le résumé sort 100 % « inconnu ».

    C'est un état RÉEL et servi, pas une panne du double : un portefeuille dont
    aucune ligne n'est classée obtient `by_sector: {}` et `unknown.pct: 1.0`.
    Le bloc sectoriel lui-même est exercé sur des secteurs réels dans
    `tests/test_sector_exposure.py` ; ici, il doit seulement ne rien casser.
    """

    def all(self) -> list[dict[str, Any]]:
        return []


class _FakeRow:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


def _buy(ticker: str, currency: str, qty: float, price: float, fx: float) -> dict[str, Any]:
    return {
        "id": 1,
        "date": "2024-01-15",
        "transaction_type": "BUY",
        "ticker": ticker,
        "company": ticker,
        "isin": None,
        "quantity": qty,
        "unit_price": price,
        "currency": currency,
        "fees": 0.0,
        "net_cash_flow": -qty * price,
        "fx_rate_to_eur": fx,
        "fx_rate_source": "test",
        "dividend_amount": None,
        "notes": None,
        "created_at": None,
    }


def _quote(price: float, **overrides: Any) -> dict[str, Any]:
    base = {
        "symbol": "X",
        "shortName": "X",
        "regularMarketPrice": price,
        "currentPrice": price,
        "regularMarketPreviousClose": price,
        "previousClose": price,
        "regularMarketTime": _MARKET_TIME,
        "marketState": "REGULAR",
        "currency": "USD",
    }
    base.update(overrides)
    return base


def _service(yfinance: _FakeYFinance, eurusd: float | None = 1.1698642969) -> PortfolioService:
    return PortfolioService(cache=None, fx=_FakeFX(eurusd), yfinance=yfinance)


# --- Fraîcheur : la clé empruntée, pas le chiffre servi ----------------------


def test_summary_reads_the_quote_key_and_never_the_profile_key():
    """Le test de non-régression du bug de fraîcheur.

    Il n'assert pas un prix : un prix juste servi par la clé `profile` serait
    juste aujourd'hui et vieux d'une semaine demain. Ce qui est verrouillé,
    c'est que `/summary` n'emprunte JAMAIS `get_info` pour valoriser.
    """
    yfinance = _FakeYFinance(EOG=_quote(149.48), AIXA_DE=_quote(37.30, currency="EUR"))
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9), _buy("AIXA", "EUR", 1.0, 40.0, 1.0)])

    run(_service(yfinance).get_portfolio_summary(db))

    assert yfinance.quote_calls == ["EOG", "AIXA.DE"]
    assert yfinance.info_calls == []


def test_the_quote_ttl_is_short_enough_for_a_price_that_moves_each_tick():
    """Le TTL sous lequel `/summary` valorise se compte en minutes, pas en jours.

    7 jours = 604 800 s était la valeur du bug. Le plafond ci-dessous est
    volontairement lâche (une heure) : il ne prescrit pas 60 s, il interdit de
    revenir à la cadence d'un profil.
    """
    assert CACHE_TTL["quote"] <= 3600
    assert CACHE_TTL["profile"] > CACHE_TTL["quote"] * 24


# --- Ce que le payload dit du prix -------------------------------------------


def test_each_line_carries_the_timestamp_of_its_own_price():
    yfinance = _FakeYFinance(EOG=_quote(149.48))
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    payload = run(_service(yfinance).get_portfolio_summary(db))
    line = payload["open_positions"][0]

    assert line["current_price_native"] == 149.48
    assert line["price_priced_at"] == _MARKET_TIME_ISO
    assert line["price_source"] == "regularMarketPrice"
    assert line["market_state"] == "REGULAR"


def test_summary_declares_what_it_prices_and_names_risk_as_the_other_answer():
    """La condition de cohérence : deux prix pour une ligne, chacun étiqueté.

    `/summary` valorise au marché, `/risk` à la clôture `as_of`. Les deux
    chiffres peuvent différer pendant une séance — ce qui n'est plus permis,
    c'est de différer en silence.
    """
    yfinance = _FakeYFinance(EOG=_quote(149.48))
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    payload = run(_service(yfinance).get_portfolio_summary(db))

    assert payload["shape_version"] == SUMMARY_SHAPE_VERSION
    pricing = payload["pricing"]
    assert pricing["mode"] == "live"
    assert pricing["cache_ttl_seconds"] == CACHE_TTL["quote"]
    # Le payload pointe le champ qui date chaque ligne, et il existe.
    assert pricing["priced_at_field"] in payload["open_positions"][0]
    assert "/portfolio/risk" in pricing["note"]


def test_a_previous_close_fallback_is_not_dated_by_the_running_session():
    """Repli sur la clôture de la veille : `priced_at` est `null`, pas approximé.

    `regularMarketTime` horodate la séance en cours. L'accrocher à une clôture
    de la veille daterait le prix du mauvais jour — c'est-à-dire referait le
    bug en plus discret. `price_source` dit d'où sort le chiffre.
    """
    stale = _quote(0.0, regularMarketPrice=None, currentPrice=None, previousClose=148.70)
    stale["regularMarketPreviousClose"] = None
    yfinance = _FakeYFinance(EOG=stale)
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    line = run(_service(yfinance).get_portfolio_summary(db))["open_positions"][0]

    assert line["current_price_native"] == 148.70
    assert line["price_source"] == "previousClose"
    assert line["price_priced_at"] is None


# --- Dégradation : une source muette ne casse pas le portefeuille ------------


def test_an_unpriced_line_stays_null_and_leaves_the_others_valued():
    yfinance = _FakeYFinance(EOG=_quote(149.48))  # RIO absent -> lève
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9), _buy("RIO", "USD", 1.0, 90.0, 0.9)])

    payload = run(_service(yfinance).get_portfolio_summary(db))
    lines = {p["ticker"]: p for p in payload["open_positions"]}

    assert lines["EOG"]["current_price_native"] == 149.48
    assert lines["RIO"]["current_price_native"] is None
    assert lines["RIO"]["price_priced_at"] is None
    assert lines["RIO"]["price_source"] is None
    # Le total reste servi : il agrège ce qui est valorisable, pas `None`.
    assert payload["totals"]["current_value_eur"] is not None


# --- Horodatage --------------------------------------------------------------


def test_epoch_to_iso_is_utc_and_refuses_to_invent_a_date():
    assert _epoch_to_iso(_MARKET_TIME) == _MARKET_TIME_ISO
    assert (
        datetime.fromisoformat(_epoch_to_iso(_MARKET_TIME).replace("Z", "+00:00")).tzinfo
        == timezone.utc
    )
    for absent in (None, 0, "", "pas une date", float("nan")):
        assert _epoch_to_iso(absent) is None


# --- Provenance du change : deux sources assumées, toutes deux nommées -------


def test_summary_names_its_fx_source_and_dates_it():
    """`/summary` valorise au marché du jour : sa source de change se dit.

    Décision actée : deux taux coexistent, `/summary` en spot yfinance et
    `/risk` au fixing ECB. Ce n'est pas un défaut à corriger, c'est deux
    questions différentes — mais l'écart doit être lisible dans les payloads
    plutôt que déductible. Mesuré le 20/08 : ECB 1,1576 (fixing du 18/08)
    contre spot 1,1693, soit 1,01 %.
    """
    yfinance = _FakeYFinance(EOG=_quote(149.48))
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    payload = run(_service(yfinance).get_portfolio_summary(db))

    assert payload["fx_source"] == "yfinance"
    assert payload["fx_as_of"] == "2026-08-20T20:03:53+00:00"
    # Additif : le champ historique ne bouge pas.
    assert payload["fx_rate_eurusd"] == 1.1698642969


def test_an_undated_fx_rate_is_served_as_null_never_as_now():
    """Repli sans horodatage : `fx_as_of` est `null`, le taux reste servi.

    Même contrat que `priced_at` ligne par ligne — on préfère une provenance
    incomplète à une provenance inventée. `now()` ferait passer un taux tiré
    d'un close quotidien pour une cotation de l'instant.
    """
    service = PortfolioService(
        cache=None, fx=_FakeFX(as_of=None), yfinance=_FakeYFinance(EOG=_quote(149.48))
    )
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    payload = run(service.get_portfolio_summary(db))

    assert payload["fx_as_of"] is None
    assert payload["fx_source"] == "yfinance"
    assert payload["fx_rate_eurusd"] == 1.1698642969


def test_the_fx_provenance_is_additive_and_costs_no_shape_bump():
    """`/summary` n'est PAS caché : sa version de forme n'entre dans aucune clé.

    C'est ce qui distingue son traitement de celui de `/risk`, dont le payload
    est caché 7 jours avec `PORTFOLIO_SHAPE_VERSION` dans la clé et qui a donc
    dû être bumpé. Deux endpoints, deux régimes, une seule règle : bumper
    quand — et seulement quand — la version protège un cache.
    """
    import inspect
    import re

    from app.services import portfolio_service as module

    source = inspect.getsource(module)
    assert "SUMMARY_SHAPE_VERSION" in source
    assert "build_key" not in source
    # La valeur exacte n'est PLUS épinglée, et c'est le sujet du test qui le
    # commande. Elle l'était à « v2 » ; le chantier splits l'a portée à « v3 »
    # en ajoutant `split_adjusted`, un bump parfaitement légitime que l'épingle
    # faisait échouer. Un test qui casse à chaque changement de forme correct ne
    # verrouille pas la règle : il taxe ceux qui la respectent, et finit par
    # être mis à jour sans qu'on relise ce qu'il affirmait. Ce qui compte ici,
    # c'est que la version EXISTE et qu'elle n'entre dans aucune clé de cache.
    assert re.fullmatch(r"v\d+", SUMMARY_SHAPE_VERSION)


# --- Splits : le prix servi et la quantité doivent être dans la même base ----


def test_summary_reads_the_splits_on_the_QUOTE_symbol_not_the_portfolio_one():
    """`AIXA` en base, `AIXA.DE` en cotation — c'est la seconde qui est ajustée.

    La série rétro-ajustée est celle du symbole de cotation, donc c'est SON
    calendrier de splits qui fait foi. Interroger `AIXA` rendrait un plan vide
    et laisserait la ligne divisée par son ratio, sans que rien ne le signale.
    """
    yfinance = _FakeYFinance(
        splits={"AIXA.DE": {"2026-07-02 00:00:00+02:00": 2.0}},
        AIXA_DE=_quote(20.0, currency="EUR"),
    )
    db = _FakeDB([_buy("AIXA", "EUR", 3.0, 30.0, 1.0)])

    payload = run(_service(yfinance).get_portfolio_summary(db))
    line = payload["open_positions"][0]

    assert yfinance.splits_calls == ["AIXA.DE"]
    assert line["quantity"] == 6.0
    assert line["pru_native"] == 15.0
    assert line["invested_native"] == 90.0
    assert line["current_value_native"] == 120.0
    assert line["split_adjusted"] is True


def test_a_line_without_split_says_so_and_keeps_its_numbers():
    yfinance = _FakeYFinance(EOG=_quote(149.48))
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    payload = run(_service(yfinance).get_portfolio_summary(db))
    line = payload["open_positions"][0]

    assert yfinance.splits_calls == ["EOG"]
    assert line["quantity"] == 1.0
    assert line["split_adjusted"] is False


def test_a_mute_splits_source_leaves_the_line_unvalued_never_an_error():
    """Une source muette laisse les quantités dans leur base d'origine.

    Décision changée par D137 : ces quantités ne sont plus multipliées par un
    cours d'une autre échelle (-73 % servis pour +169 %). Une exception, elle,
    emporterait tout le portefeuille pour une ligne dont le plan manque.
    """

    class _Muet(_FakeYFinance):
        async def get_splits(self, symbol: str) -> dict[str, Any]:
            raise RuntimeError("yfinance indisponible")

    yfinance = _Muet(EOG=_quote(149.48))
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    payload = run(_service(yfinance).get_portfolio_summary(db))

    assert payload["open_positions"][0]["quantity"] == 1.0
    assert payload["open_positions"][0]["split_adjusted"] is None
    assert payload["open_positions"][0]["current_value_native"] is None


def test_a_service_without_get_splits_at_all_does_not_take_the_page_down():
    """`return_exceptions=True` n'attrape pas ce que lève la CONSTRUCTION.

    `get_splits` est résolu au dépliage du générateur, donc avant `gather` : un
    service qui n'expose pas la méthode remontait un `AttributeError` nu.
    Constaté sur une doublure incomplète en écrivant ces tests. En prod le
    service est toujours un `YFinanceService` — mais une promesse de « ne lève
    jamais » qui dépend du type de l'appelant n'est pas une promesse.
    """

    class _Amputé:
        async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
            return _quote(149.48)

    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    payload = run(_service(_Amputé()).get_portfolio_summary(db))

    assert payload["open_positions"][0]["quantity"] == 1.0
    assert payload["open_positions"][0]["split_adjusted"] is None
    assert payload["open_positions"][0]["current_value_native"] is None


# --- Totaux EUR et poids par ligne (items 1, 7, 8) ---------------------------


def _summary_one_usd_line(price: float = 120.0, eurusd: float = 1.25):
    """Une ligne USD achetée à un change différent de celui du jour.

    C'est la seule configuration où l'effet de change n'est pas nul, donc la
    seule où les deux pourcentages divergent.
    """
    yfinance = _FakeYFinance(EOG=_quote(price))
    db = _FakeDB([_buy("EOG", "USD", 2.0, 100.0, 0.9)])
    return run(_service(yfinance, eurusd).get_portfolio_summary(db))


def test_a_line_now_carries_its_own_total_in_euros():
    """Les trois termes, additionnés par le back et plus par l'écran."""
    line = _summary_one_usd_line()["open_positions"][0]

    assert line["total_pnl_eur"] == pytest.approx(
        line["capital_pnl_eur"] + line["dividends_eur"] + line["fx_effect_eur"]
    )


def test_the_two_percentages_differ_by_EXACTLY_the_currency_effect():
    """L'identité qui explique l'écart au lieu de l'épingler.

        total_pnl_pct_eur = total_return_pct + fx_effect_eur / invested_eur

    `total_return_pct` est un rendement en devise NATIVE, hors change ;
    `total_pnl_pct_eur` porte les trois termes en euros. Vérifiée sur les
    chiffres RIO réels du 2026-08-21, l'identité tient à 1,4e-17 et l'écart
    vaut +0,59 point — ce qui se serait affiché dans deux cellules voisines de
    la même ligne si l'item 1 avait été fait tel qu'écrit.
    """
    line = _summary_one_usd_line()["open_positions"][0]

    assert line["total_pnl_pct_eur"] == pytest.approx(
        line["total_return_pct"] + line["fx_effect_eur"] / line["invested_eur"]
    )
    assert line["total_pnl_pct_eur"] != pytest.approx(line["total_return_pct"])


def test_on_a_EUR_line_the_two_percentages_coincide():
    """Le contrôle qui prouve que l'écart est le change, et rien d'autre.

    Effet de change nul par construction sur une ligne en euros : les deux
    mesures doivent alors tomber exactement l'une sur l'autre. C'est ce que
    fait AIXA sur le portefeuille réel, à 0,00 point.
    """
    yfinance = _FakeYFinance(AIXA_DE=_quote(45.0, currency="EUR"))
    db = _FakeDB([_buy("AIXA", "EUR", 1.0, 40.0, 1.0)])

    line = run(_service(yfinance).get_portfolio_summary(db))["open_positions"][0]

    assert line["fx_effect_eur"] == 0
    assert line["total_pnl_pct_eur"] == pytest.approx(line["total_return_pct"])


def test_the_per_line_totals_add_up_to_the_portfolio_total():
    """Deux chemins vers le même nombre : ils doivent tomber juste au centime.

    Sans cette garde, la somme des lignes et le total du portefeuille peuvent
    diverger sans que rien ne le signale — et c'est exactement le genre d'écart
    qu'un lecteur attribue à un arrondi au lieu d'y voir un défaut.
    """
    yfinance = _FakeYFinance(EOG=_quote(120.0), AIXA_DE=_quote(45.0, currency="EUR"))
    db = _FakeDB(
        [_buy("EOG", "USD", 2.0, 100.0, 0.9), _buy("AIXA", "EUR", 1.0, 40.0, 1.0)]
    )

    payload = run(_service(yfinance, 1.25).get_portfolio_summary(db))

    assert sum(p["total_pnl_eur"] for p in payload["open_positions"]) == pytest.approx(
        payload["totals"]["total_pnl_eur"]
    )


# --- les poids ---------------------------------------------------------------


def test_weights_are_computed_on_the_prices_summary_itself_serves():
    """Et somment à 1 quand toutes les lignes sont valorisées.

    `/portfolio/risk` sert ses poids à la clôture `as_of` ; mesuré le
    2026-08-21 sur le même portefeuille, l'écart va jusqu'à 0,90 point sur
    AIXA. Servir ceux de `/risk` dans un tableau valorisé au marché
    mélangerait les deux valorisations que le dépôt sépare partout ailleurs.
    """
    yfinance = _FakeYFinance(EOG=_quote(120.0), AIXA_DE=_quote(45.0, currency="EUR"))
    db = _FakeDB(
        [_buy("EOG", "USD", 2.0, 100.0, 0.9), _buy("AIXA", "EUR", 1.0, 40.0, 1.0)]
    )

    payload = run(_service(yfinance, 1.25).get_portfolio_summary(db))
    lines = payload["open_positions"]

    assert sum(p["weight"] for p in lines) == pytest.approx(1.0)
    for line in lines:
        assert line["weight"] == pytest.approx(
            line["current_value_eur"] / payload["totals"]["current_value_eur"]
        )
    assert payload["totals"]["unpriced_lines"] == 0


def test_an_unpriced_line_gets_null_everywhere_it_should_and_is_counted():
    """`null` et non `0`, et le compteur qui rend la somme des poids lisible.

    Une ligne non valorisée sort du dénominateur : les poids restants somment
    toujours à 1, mais sur un SOUS-ENSEMBLE, donc chacun est surévalué. Sans
    `unpriced_lines`, une somme à 100 % sur une ligne de deux se lit comme un
    portefeuille complet.
    """
    yfinance = _FakeYFinance(EOG=_quote(120.0))  # AIXA.DE absent -> non valorisée
    db = _FakeDB(
        [_buy("EOG", "USD", 2.0, 100.0, 0.9), _buy("AIXA", "EUR", 1.0, 40.0, 1.0)]
    )

    payload = run(_service(yfinance, 1.25).get_portfolio_summary(db))
    par_ticker = {p["ticker"]: p for p in payload["open_positions"]}

    muette = par_ticker["AIXA"]
    assert muette["current_value_eur"] is None
    assert muette["total_pnl_eur"] is None, "un terme manquant ne vaut pas zéro"
    assert muette["total_pnl_pct_eur"] is None
    assert muette["weight"] is None

    assert par_ticker["EOG"]["weight"] == pytest.approx(1.0)
    assert payload["totals"]["unpriced_lines"] == 1


# --- D80 : le taux du dollar ne sert qu'au dollar ----------------------------


def _round_trip(ticker: str, currency: str, buy: float, sell: float) -> list[dict[str, Any]]:
    """Une ligne achetée puis revendue en entier : seule la clôture reste."""
    achat = _buy(ticker, currency, 1.0, buy, 1.15)
    vente = dict(achat, id=2, date="2024-02-15", transaction_type="SELL",
                 unit_price=sell, net_cash_flow=sell)
    return [achat, vente]


@pytest.mark.parametrize("currency", ["GBP", "DKK"])
def test_a_closed_line_in_another_currency_is_not_converted_at_the_dollar_rate(currency):
    """Elle valait `null` faute de cours du jour. Depuis D132 elle prend le change
    enregistré sur ses propres ordres (1,15 ici) : celui du dollar (0,80) ne sert plus."""
    db = _FakeDB(
        _round_trip("EOG", "USD", 100.0, 110.0) + _round_trip("AUTRE", currency, 100.0, 130.0)
    )

    payload = run(_service(_FakeYFinance(), 1.25).get_portfolio_summary(db))
    par_ticker = {p["ticker"]: p for p in payload["closed_positions"]}

    assert par_ticker["EOG"]["realized_pnl_eur"] == pytest.approx(11.5)
    assert par_ticker["AUTRE"]["realized_pnl_native"] == pytest.approx(30.0)
    assert par_ticker["AUTRE"]["realized_pnl_eur"] == pytest.approx(34.5)
    assert payload["totals"]["realized_pnl_eur"] == pytest.approx(46.0)


def test_an_open_line_in_another_currency_is_not_valued_at_the_dollar_rate():
    yfinance = _FakeYFinance(AUTRE=_quote(120.0, currency="GBP"))
    db = _FakeDB([_buy("AUTRE", "GBP", 1.0, 100.0, 1.15)])

    payload = run(_service(yfinance, 1.25).get_portfolio_summary(db))

    assert payload["open_positions"][0]["current_value_eur"] is None
    assert payload["totals"]["unpriced_lines"] == 1
    # La poche en livres n'a pas de taux : pas de solde plutôt qu'un solde faux.
    assert payload["totals"]["cash_eur"] is None
    assert payload["totals"]["cash_unavailable_reason"] == "fx_unknown"
