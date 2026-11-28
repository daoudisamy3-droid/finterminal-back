"""Tests de validation de la saisie — les onze absurdités qui passaient.

Mesuré avant écriture (`docs/phase0/phase0_portefeuille.md` §2.2), sur le
modèle réel : `TransactionIn` acceptait **onze corps absurdes** — quantité,
prix et frais négatifs, devise inventée, ticker vide ou de 200 caractères,
ISIN bidon, taux de change nul ou négatif, dates en 1900 et en 2999. Deux
seulement étaient refusés, et par la coercition de type de pydantic, pas par
une règle : une date illisible et une quantité texte.

Ces tests reprennent la liste **une par une**. Un test par absurdité, nommé
d'après elle : c'est la seule forme qui rende visible, à la lecture du rapport
de suite, laquelle est retombée.

Le module couvre aussi N5 — le change silencieux. `_resolve_fx_rate` rendait
`(None, "auto")` quand yfinance ne répondait pas, la transaction partait en
base avec `fx_rate_to_eur: null`, et la ligne sortait des totaux EUR sans que
rien ne le dise.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.routes.portfolio import (
    CURRENCIES,
    TRANSACTION_TYPES,
    TransactionIn,
    _resolved_fields,
)
from app.services.portfolio_engine import compute_positions


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def _base(**overrides: Any) -> dict[str, Any]:
    """Une ligne RIO réelle du portefeuille, à laquelle on injecte l'absurdité."""
    payload = {
        "date": "2026-03-05",
        "transaction_type": "BUY",
        "ticker": "RIO",
        "company": "Rio Tinto",
        "isin": "US7672041008",
        "quantity": 0.265625,
        "unit_price": 93.44,
        "currency": "USD",
        "fees": 1.16,
        "net_cash_flow": -25.98,
        "fx_rate_to_eur": 0.8594300551683779,
    }
    payload.update(overrides)
    return payload


def _refuse(**overrides: Any) -> str:
    """Construit le modèle et exige un rejet. Rend le message, pour le lire."""
    with pytest.raises(ValidationError) as caught:
        TransactionIn(**_base(**overrides))
    return str(caught.value)


# --- les onze, une par une ---------------------------------------------------


def test_negative_quantity_is_refused() -> None:
    assert "greater_than" in _refuse(quantity=-10.0)


def test_zero_quantity_is_refused_too() -> None:
    """`gt=0`, pas `ge=0` : une ligne à zéro action n'a aucun effet et se
    cherche longtemps."""
    assert "greater_than" in _refuse(quantity=0.0)


def test_negative_unit_price_is_refused() -> None:
    assert "greater_than_equal" in _refuse(unit_price=-93.44)


def test_a_zero_unit_price_is_ACCEPTED() -> None:
    """Attribution gratuite, scission : un prix nul existe. Seul le négatif
    n'a pas de sens — la garde ne doit pas déborder sur le cas réel.

    Le `net_cash_flow` suit le prix depuis la 12e garde : à prix nul, une ligne
    qui décaisserait encore 25,98 $ ne serait plus une attribution gratuite.
    Les trois champs sont désormais liés, et c'est le point de cette garde.
    """
    assert TransactionIn(**_base(unit_price=0.0, net_cash_flow=-1.16)).unit_price == 0.0


def test_negative_fees_are_refused() -> None:
    assert "greater_than_equal" in _refuse(fees=-5.0)


def test_an_invented_currency_is_refused() -> None:
    """Le cas le plus coûteux des onze : `XYZ` prenait le taux du DOLLAR.

    `_resolve_fx_rate` n'a que deux chemins — EUR vaut 1,0, tout le reste passe
    par EUR/USD. La ligne entrait donc dans les totaux EUR avec un change faux
    que rien ne signalait.
    """
    message = _refuse(currency="XYZ")
    assert "devise non gérée" in message
    assert "taux de change câblé" in message


def test_an_empty_ticker_is_refused() -> None:
    assert _refuse(ticker="")


def test_a_200_character_ticker_is_refused() -> None:
    assert _refuse(ticker="A" * 200)


def test_a_bogus_isin_is_refused() -> None:
    assert "ISIN invalide" in _refuse(isin="PAS-UN-ISIN")


def test_an_isin_with_two_digits_swapped_is_refused() -> None:
    """La faute de frappe que seule la clé de contrôle attrape.

    `US7672041080` a la bonne longueur, deux lettres puis dix alphanumériques :
    toutes les gardes de forme passent.
    """
    assert "ISIN invalide" in _refuse(isin="US7672041080")


def test_a_zero_fx_rate_is_refused() -> None:
    """Mesuré : `fx = 0` traversait tout, puis `fx_cost > _EPS` tombait et
    `weighted_fx_rate` passait à `None` — la ligne disparaissait des totaux."""
    assert "greater_than" in _refuse(fx_rate_to_eur=0.0)


def test_a_negative_fx_rate_is_refused() -> None:
    assert "greater_than" in _refuse(fx_rate_to_eur=-1.5)


def test_a_date_in_1900_is_refused() -> None:
    assert "hors bornes" in _refuse(date="1900-01-01")


def test_a_date_in_2999_is_refused() -> None:
    assert "hors bornes" in _refuse(date="2999-12-31")


# --- les bornes de date, sans figer le calendrier ---------------------------


def test_today_is_accepted_and_the_day_after_tomorrow_is_not() -> None:
    """La borne haute est relative, donc le test l'est aussi.

    Un test qui épinglerait une date en dur commencerait à mentir le lendemain.
    La tolérance d'un jour absorbe le décalage de fuseau d'un appelant à
    Auckland ; deux jours ne s'expliquent par aucun fuseau.
    """
    today = date.today()
    assert TransactionIn(**_base(date=today.isoformat())).date == today
    assert TransactionIn(**_base(date=(today + timedelta(days=1)).isoformat()))
    assert "hors bornes" in _refuse(date=(today + timedelta(days=2)).isoformat())


# --- le type et la casse -----------------------------------------------------


def test_an_unknown_type_is_now_a_422_not_a_400() -> None:
    """Changement de contrat assumé, et c'est une UNIFICATION.

    Avant : `transaction_type` invalide sortait en 400 par un `raise` dupliqué
    dans deux handlers, tandis qu'une date illisible sortait en 422 par
    pydantic. Même classe d'erreur, deux codes, selon le champ touché.
    """
    message = _refuse(transaction_type="DEPOT")
    assert "type inconnu" in message
    assert "BUY, SELL, DIVIDEND" in message


def test_lowercase_is_still_accepted_on_type_and_currency() -> None:
    """C'est la CASSE qui est indifférente, pas le vocabulaire. Restreindre
    les valeurs ne doit pas casser les appelants qui envoient en minuscules."""
    tx = TransactionIn(**_base(transaction_type="buy", currency="usd", ticker="rio"))
    assert (tx.transaction_type, tx.currency, tx.ticker) == ("BUY", "USD", "RIO")


def test_every_declared_type_is_actually_handled_by_the_engine() -> None:
    """Garde-fou de cohérence, et il ne pin PLUS le vocabulaire.

    Il l'épinglait — `== ("BUY", "SELL", "DIVIDEND")` — et il a fait son
    travail : l'ajout de `DEPOSIT` l'a fait tomber, ce qui est exactement le
    signal voulu. Mais une épingle littérale ne vérifie que la liste, pas ce
    qui compte : que le MOTEUR sache traiter chaque type déclaré.

    `portfolio_engine` journalise « type inconnu » et l'ignore — sauf que
    `by_ticker` a déjà créé la clé, donc une position fantôme sort quand même.
    C'est CE défaut que le test doit attraper, pas un désaccord de tuple.
    """
    import logging

    for ttype in TRANSACTION_TYPES:
        ligne = {
            "date": "2026-03-05",
            "transaction_type": ttype,
            "ticker": "TEST",
            "currency": "EUR",
            "fees": 0.0,
            "quantity": 1.0 if ttype in ("BUY", "SELL") else None,
            "unit_price": 100.0 if ttype in ("BUY", "SELL") else None,
            "net_cash_flow": 100.0,
            "fx_rate_to_eur": 1.0,
            "dividend_amount": 100.0 if ttype == "DIVIDEND" else None,
        }
        logger = logging.getLogger("app.services.portfolio_engine")
        records: list[logging.LogRecord] = []
        handler = logging.Handler()
        handler.emit = records.append  # type: ignore[method-assign]
        logger.addHandler(handler)
        try:
            compute_positions([ligne])
        finally:
            logger.removeHandler(handler)

        inconnus = [r for r in records if "inconnu" in r.getMessage()]
        assert not inconnus, f"{ttype} est déclaré mais le moteur ne le connaît pas"


def test_the_declared_currencies_are_the_ones_the_fx_path_knows() -> None:
    """`_resolve_fx_rate` n'a que deux chemins : EUR vaut 1,0, tout le reste
    prend le taux EUR/USD. Une devise de plus déclarée ici sans taux câblé
    ferait appliquer le dollar à autre chose que le dollar."""
    assert CURRENCIES == ("EUR", "USD")


# --- cohérence entre le type et les champs -----------------------------------


def test_a_buy_without_quantity_or_price_is_refused() -> None:
    """`_num(None)` rend `0.0` : le moteur aurait avalé la ligne en silence,
    produisant une position de zéro action pour un coût de zéro."""
    assert "BUY exige quantity et unit_price" in _refuse(
        quantity=None, unit_price=None
    )


def test_a_sell_without_price_is_refused() -> None:
    assert "SELL exige unit_price" in _refuse(
        transaction_type="SELL", unit_price=None
    )


def test_a_dividend_without_any_amount_is_refused() -> None:
    assert "DIVIDEND exige" in _refuse(
        transaction_type="DIVIDEND",
        quantity=None,
        unit_price=None,
        net_cash_flow=None,
        dividend_amount=None,
    )


def test_a_dividend_falls_back_from_dividend_amount_to_net_cash_flow() -> None:
    """Le repli historique, préservé : les 15 lignes en base l'utilisent."""
    payload = TransactionIn(
        **_base(
            transaction_type="DIVIDEND",
            quantity=None,
            unit_price=None,
            net_cash_flow=0.66,
            dividend_amount=None,
        )
    )
    fields = run(_resolved_fields(payload, _FakeFX()))
    assert fields["dividend_amount"] == 0.66


# --- N5 : le change silencieux ----------------------------------------------


class _FakeFX:
    """Rend un taux, ou `None` pour jouer la source muette."""

    def __init__(self, eurusd: float | None = 1.1636) -> None:
        self._eurusd = eurusd

    async def get_eurusd_rate_at_date(self, _d: date) -> tuple[float, str] | None:
        return (self._eurusd, "auto_bce") if self._eurusd else None

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return 1.0 / eurusd if eurusd else None


def test_a_mute_fx_source_refuses_the_write_instead_of_storing_a_null() -> None:
    """N5. Avant : `fx_rate_to_eur: null` enregistré sans le moindre signal.

    Conséquence en aval, mesurée : `weighted_fx_rate` tombe à `None`, donc
    `invested_eur` aussi, donc la ligne sort des totaux EUR — indiscernable
    d'une transaction jamais saisie.
    """
    payload = TransactionIn(**_base(fx_rate_to_eur=None))

    with pytest.raises(HTTPException) as caught:
        run(_resolved_fields(payload, _FakeFX(eurusd=None)))

    assert caught.value.status_code == 503
    assert "fx_rate_to_eur" in caught.value.detail
    assert "Réessayer" in caught.value.detail


def test_a_resolved_rate_keeps_the_provenance_the_source_gave() -> None:
    """D62-2 : fixing BCE ou cours courant, la ligne écrite le dit."""
    payload = TransactionIn(**_base(fx_rate_to_eur=None))

    fields = run(_resolved_fields(payload, _FakeFX(eurusd=1.25)))

    assert fields["fx_rate_to_eur"] == 0.8
    assert fields["fx_rate_source"] == "auto_bce"


def test_a_manual_rate_lets_the_write_through_despite_a_mute_source() -> None:
    """L'échappatoire que le message de 503 annonce doit exister pour de vrai."""
    payload = TransactionIn(**_base(fx_rate_to_eur=0.8594300551683779))

    fields = run(_resolved_fields(payload, _FakeFX(eurusd=None)))

    assert fields["fx_rate_to_eur"] == 0.8594300551683779
    assert fields["fx_rate_source"] == "manual"


def test_a_eur_transaction_never_touches_the_fx_source() -> None:
    class _Explosive:
        async def get_eurusd_rate_at_date(self, _d: date) -> float | None:
            raise AssertionError("une ligne EUR n'a aucun change à résoudre")

    payload = TransactionIn(**_base(currency="EUR", fx_rate_to_eur=None))

    fields = run(_resolved_fields(payload, _Explosive()))

    assert fields["fx_rate_to_eur"] == 1.0
    assert fields["fx_rate_source"] == "auto"


def test_the_resolver_returns_exactly_the_columns_the_model_carries() -> None:
    """POST et PUT écrivent tous deux ce dict ; un champ oublié serait un
    champ silencieusement laissé à sa valeur précédente sur le PUT."""
    from app.db.models import Transaction

    fields = run(_resolved_fields(TransactionIn(**_base()), _FakeFX()))
    columns = {c.name for c in Transaction.__table__.columns} - {"id", "created_at"}

    assert set(fields) == columns


# --- la clé de contrôle ISIN, sur les six ISIN réellement en base ------------


def test_the_six_real_isins_all_validate() -> None:
    """Le contrôle qui prouve que l'algorithme n'est pas juste « strict ».

    Une implémentation qui double depuis la GAUCHE au lieu de la droite rejette
    environ un code sur deux : elle passerait un test à un seul ISIN, et
    échouerait ici. C'est le seul piège de Luhn, d'où six cas et non un.
    """
    from app.utils.isin import is_valid_isin

    for code in (
        "US7672041008",  # Rio Tinto
        "DE000A0WMPJ6",  # Aixtron
        "US22788C1053",  # CrowdStrike
        "US6701002056",  # Novo Nordisk
        "US26875P1012",  # EOG Resources
        "CA92919F1036",  # Vox Royalty
    ):
        assert is_valid_isin(code), code


def test_isin_shape_failures_are_rejected_before_the_checksum() -> None:
    from app.utils.isin import is_valid_isin

    for code in ("", "US767204100", "US76720410088", "1S7672041008", "US7672041 08"):
        assert not is_valid_isin(code), code


def test_isin_tolerates_case_and_edge_whitespace_but_nothing_else() -> None:
    """Un ISIN copié d'un relevé traîne des espaces ; un séparateur interne est
    une faute de saisie, pas une variante de présentation."""
    from app.utils.isin import is_valid_isin

    assert is_valid_isin("us7672041008")
    assert is_valid_isin("  US7672041008  ")
    assert not is_valid_isin("US-7672041008")


# --- compatibilité : l'existant doit continuer à passer ---------------------


# Les 15 lignes RÉELLEMENT en base, relevées via le MCP le 2026-08-21, dans la
# forme exacte que `GET /transactions` sert.
_LIGNES_REELLES = [
    ("2026-03-03", "BUY", "CRWD", "US22788C1053", 0.06466465, 386.61, "USD", 0, -25, 0.8549000064714134, None),
    ("2026-03-03", "BUY", "NVO", "US6701002056", 1.58420186, 36.46, "USD", 1.16, -58.92, 0.8549000064714134, None),
    ("2026-03-05", "SELL", "CRWD", "US22788C1053", 0.06466465, 419.86, "USD", 1.17, 25.98, 0.8594300551683779, None),
    ("2026-03-05", "BUY", "NVO", "US6701002056", 1.02335129, 38.97, "USD", 1.16, -41.04, 0.8594300551683779, None),
    ("2026-03-05", "BUY", "RIO", "US7672041008", 0.265625, 93.44, "USD", 1.16, -25.98, 0.8594300551683779, None),
    ("2026-03-06", "BUY", "RIO", "US7672041008", 0.27606007, 90.56, "USD", 0, -25, 0.8614699938413674, None),
    ("2026-03-10", "BUY", "AIXA", "DE000A0WMPJ6", 0.52875082, 30.26, "EUR", 1, -17, 1, None),
    ("2026-03-12", "BUY", "AIXA", "DE000A0WMPJ6", 0.33516315, 32.79, "EUR", 1, -11.99, 1, None),
    ("2026-03-12", "BUY", "AIXA", "DE000A0WMPJ6", 0.13744654, 32.74, "EUR", 1, -5.5, 1, None),
    ("2026-03-16", "SELL", "NVO", "US6701002056", 2.60755315, 38.06, "USD", 1.16, 98.08, 0.874499998019278, None),
    ("2026-04-16", "DIVIDEND", "RIO", "US7672041008", None, None, "USD", 0, 0.66, 0.8468000586296885, 0.66),
    ("2026-04-20", "BUY", "EOG", "US26875P1012", 0.19409938, 128.8, "USD", 0, -25, 0.8517000072695876, None),
    ("2026-04-20", "BUY", "EOG", "US26875P1012", 0.18491768, 128.76, "USD", 1.17, -24.98, 0.8517000072695876, None),
    ("2026-05-06", "BUY", "VOXR", "CA92919F1036", 5.27240773, 5.69, "USD", 0, -30, 0.8535500550269925, None),
    ("2026-05-19", "DIVIDEND", "AIXA", "DE000A0WMPJ6", None, None, "EUR", 0, 0.11, 1, 0.11),
]


@pytest.mark.parametrize("ligne", _LIGNES_REELLES, ids=lambda l: f"{l[0]}-{l[1]}-{l[2]}")
def test_every_real_transaction_still_passes_the_new_model(ligne: tuple) -> None:
    """Onze gardes ajoutées d'un coup : la première question est ce qu'elles
    cassent, pas ce qu'elles attrapent.

    Une seule de ces lignes rejetée rendrait la restauration en masse
    impossible et casserait le PUT sur l'existant — c'est-à-dire qu'on aurait
    verrouillé la saisie en verrouillant aussi le portefeuille dedans.
    """
    d, ttype, ticker, isin, qty, price, cur, fees, ncf, fx, div = ligne
    tx = TransactionIn(
        date=d, transaction_type=ttype, ticker=ticker, isin=isin, quantity=qty,
        unit_price=price, currency=cur, fees=fees, net_cash_flow=ncf,
        fx_rate_to_eur=fx, dividend_amount=div,
    )
    assert tx.ticker == ticker
    assert tx.transaction_type == ttype
