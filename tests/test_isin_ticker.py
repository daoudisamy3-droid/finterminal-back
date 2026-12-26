"""Lot 22-2b-1 — le ticker déjà saisi sous un ISIN, jamais deviné.

La règle vient de `docs/phase0/isin-ticker.md` §4 : l'univers PROPOSE des
cotations et n'en choisit aucune (RIO, ADR, n'y est pas sous son ISIN), seules
les saisies précédentes répondent.
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.models import Base, Transaction, Universe
from app.routes.portfolio import (
    TransactionIn,
    TransactionRestoreIn,
    create_transaction,
    get_isin_ticker,
    update_transaction,
)

RIO = "US7672041008"
AIXTRON = "DE000A0WMPJ6"
EOG = "US26875P1012"


class _FX:
    async def get_eurusd_rate_at_date(self, _d: date) -> tuple[float, str]:
        return 1.25, "auto_bce"


def _line(ticker: str, isin: str, day: int = 1, **over: Any) -> Transaction:
    return Transaction(
        **{
            "date": date(2026, 3, day),
            "transaction_type": "BUY",
            "ticker": ticker,
            "isin": isin,
            "quantity": 1.0,
            "unit_price": 10.0,
            "currency": "EUR",
            "fees": 0.0,
            "net_cash_flow": -10.0,
            "fx_rate_to_eur": 1.0,
            "fx_rate_source": "auto",
            **over,
        }
    )


def _body(ticker: str | None, isin: str | None, **over: Any) -> dict[str, Any]:
    return {
        "date": "2026-04-02",
        "transaction_type": "BUY",
        "ticker": ticker,
        "isin": isin,
        "quantity": 2.0,
        "unit_price": 10.0,
        "currency": "EUR",
        "net_cash_flow": -20.0,
        **over,
    }


def _with_db(rows: list[Any], action) -> Any:
    async def _go() -> Any:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        # D293 : le `finally` est ICI, AUTOUR du bloc de session, et non
        # dedans. Dedans, `engine.dispose()` fermait la connexion aiosqlite
        # pendant que la session la tenait encore, et c'est `Session.close`,
        # au sortir du `async with`, qui levait
        # `sqlite3.OperationalError: no active connection`. Mesuré :
        # 13 échecs sur 17 sous SQLAlchemy 2.0.52, 0 sous 2.1.10.
        try:
            async with engine.begin() as conn:
                await conn.run_sync(
                    Base.metadata.create_all,
                    tables=[Transaction.__table__, Universe.__table__],
                )
            async with async_sessionmaker(engine, class_=AsyncSession)() as db:
                db.add_all(rows)
                await db.commit()
                return await action(db)
        finally:
            await engine.dispose()

    return asyncio.run(_go())


def _create(rows: list[Any], body: dict[str, Any]) -> dict[str, Any]:
    return _with_db(
        rows, lambda db: create_transaction(TransactionIn(**body), db, _FX())
    )


def _listing(symbol: str, isin: str, exchange: str, delisted: bool = False) -> Universe:
    return Universe(
        symbol=symbol,
        name=symbol,
        isin=isin,
        exchange=exchange,
        delisted=delisted,
        snapshot_date=date(2026, 11, 1),
        snapshot_date_source="ingestion",
        provenance="financedatabase",
    )


# --- la route de lecture ---------------------------------------------------


def _ask(rows: list[Any], isin: str) -> dict[str, Any]:
    return _with_db(rows, lambda db: get_isin_ticker(isin, db))


def test_un_isin_deja_saisi_rend_son_ticker_et_le_dit() -> None:
    out = _ask([_line("RIO", RIO)], RIO.lower())

    assert (out["isin"], out["ticker"], out["source"]) == (RIO, "RIO", "transactions")
    assert out["ticker_unavailable_reason"] is None


def test_un_isin_jamais_saisi_ne_choisit_rien_parmi_les_cotations() -> None:
    out = _ask(
        [
            _listing("AIXA.DE", AIXTRON, "GER"),
            _listing("AIXT.VI", AIXTRON, "VIE"),
            _listing("AIXG", AIXTRON, "NMS", delisted=True),
        ],
        AIXTRON,
    )

    assert (out["ticker"], out["source"]) == (None, None)
    assert out["ticker_unavailable_reason"] == "never_entered"
    assert [(p["symbol"], p["exchange"], p["chosen"]) for p in out["proposals"]] == [
        ("AIXA.DE", "GER", False),
        ("AIXT.VI", "VIE", False),
    ]
    assert "ADR" in out["proposals_note"]


def test_une_seule_cotation_reste_une_proposition() -> None:
    out = _ask([_listing("EOG", EOG, "NYQ")], EOG)

    assert out["ticker"] is None
    assert out["proposals"][0]["chosen"] is False


def test_deux_tickers_deja_saisis_ne_sont_pas_departages() -> None:
    out = _ask([_line("AIXA", AIXTRON), _line("AIXA.DE", AIXTRON, day=2)], AIXTRON)

    assert (out["ticker"], out["source"]) == (None, None)
    assert out["ticker_unavailable_reason"] == "several_tickers"
    assert out["entered_tickers"] == ["AIXA", "AIXA.DE"]


def test_un_isin_de_cle_fausse_est_refuse() -> None:
    with pytest.raises(HTTPException) as caught:
        _ask([], "US7672041009")

    assert caught.value.status_code == 422


# --- la saisie --------------------------------------------------------------


def test_un_isin_connu_sans_ticker_recoit_le_sien() -> None:
    assert _create([_line("RIO", RIO)], _body(None, RIO))["ticker"] == "RIO"


def test_un_isin_connu_sous_un_autre_ticker_est_refuse_et_le_nomme() -> None:
    with pytest.raises(HTTPException) as caught:
        _create([_line("RIO", RIO)], _body("RIO.L", RIO))

    assert caught.value.status_code == 422
    assert "RIO.L" in caught.value.detail and "« RIO »" in caught.value.detail


def test_un_isin_neuf_sans_ticker_reste_refuse() -> None:
    with pytest.raises(HTTPException) as caught:
        _create([_line("RIO", RIO)], _body(None, EOG))

    assert caught.value.status_code == 422
    assert "exige un ticker" in caught.value.detail


def test_un_isin_neuf_avec_ticker_passe() -> None:
    assert _create([_line("RIO", RIO)], _body("EOG", EOG))["ticker"] == "EOG"


def test_sous_deux_tickers_l_un_des_deux_passe_et_l_absence_est_refusee() -> None:
    rows = lambda: [_line("AIXA", AIXTRON), _line("AIXA.DE", AIXTRON, day=2)]

    assert _create(rows(), _body("AIXA.DE", AIXTRON))["ticker"] == "AIXA.DE"
    with pytest.raises(HTTPException) as caught:
        _create(rows(), _body(None, AIXTRON))
    assert "« AIXA » et « AIXA.DE »" in caught.value.detail


def test_un_versement_n_est_pas_concerne() -> None:
    """Un versement avec un ISIN reste refusé par SA règle de la base."""
    body = _body(
        None,
        RIO,
        transaction_type="DEPOSIT",
        quantity=None,
        unit_price=None,
        net_cash_flow=20.0,
    )

    with pytest.raises(HTTPException) as caught:
        _create([_line("RIO", RIO)], body)

    assert "ck_transactions_tresorerie_sur_cash" in caught.value.detail


def test_sans_isin_le_ticker_reste_exige_des_le_corps() -> None:
    with pytest.raises(ValidationError, match="exige un ticker"):
        TransactionIn(**_body(None, None))


def test_la_restauration_ne_deduit_rien() -> None:
    with pytest.raises(ValidationError, match="exige un ticker"):
        TransactionRestoreIn(**_body(None, RIO))


# --- la modification --------------------------------------------------------


def _update(rows: list[Any], body: dict[str, Any], tx_id: int = 1) -> dict[str, Any]:
    return _with_db(
        rows,
        lambda db: update_transaction(tx_id, TransactionIn(**body), db, _FX()),
    )


def test_la_seule_ligne_d_un_isin_peut_changer_de_ticker() -> None:
    assert _update([_line("RIO.L", RIO)], _body("RIO", RIO))["ticker"] == "RIO"


def test_modifier_vers_un_ticker_etranger_a_l_isin_est_refuse() -> None:
    rows = [_line("RIO", RIO), _line("RIO", RIO, day=2)]

    with pytest.raises(HTTPException) as caught:
        _update(rows, _body("RIO.L", RIO))

    assert caught.value.status_code == 422


def test_une_ligne_deja_divergente_se_modifie_si_ni_ticker_ni_isin_ne_bougent() -> None:
    rows = [_line("AIXA", AIXTRON), _line("AIXA.DE", AIXTRON, day=2)]
    rows.append(_line("AIXA.DE", AIXTRON, day=3))

    out = _update(rows, _body("AIXA", AIXTRON, notes="relu"))

    assert (out["ticker"], out["notes"]) == ("AIXA", "relu")


def test_modifier_sans_ticker_recoit_celui_des_autres_lignes() -> None:
    rows = [_line("XXX", RIO), _line("RIO", RIO, day=2)]

    assert _update(rows, _body(None, RIO))["ticker"] == "RIO"
