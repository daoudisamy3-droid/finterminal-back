"""R8-1 — l'équivalent en euro, rejoué sur les relevés figés de la Phase 0.

Entrées : `docs/phase0/equivalent-euro-brut.json` (14 devises lues le
2026-11-16 à 09:29 UTC, spot `EUR<C>=X` en `Y2`, fixing BCE en `E`). Aucune
cotation n'est écrite à la main, sauf les cas limites nommés comme tels.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.routes.ticker import get_services, router
from app.services import eur_equivalent as eq

BRUT = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "equivalent-euro-brut.json"
RAW: dict[str, Any] = json.loads(BRUT.read_text(encoding="utf-8"))
RATES: dict[str, Any] = RAW["rates"]
READ_AT = datetime.fromisoformat(RAW["read_at"].replace("Z", "+00:00"))


def _spot(code: str) -> dict[str, Any]:
    y2 = RATES[code]["Y2"]
    return {"price": y2["price"], "time": y2["time"]}


def _ecb(code: str) -> dict[str, Any] | None:
    e = RATES[code]["E"]
    return {"value": e["value"], "date": e["date"]} if e.get("value") else None


def _compact(obj: Any) -> int:
    return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


# ---------------------------------------------------------------------------
# le module pur, sur les 14 devises de la Phase 0


def test_the_panel_is_the_phase0_one():
    assert len(RATES) == 14
    assert {"USD", "DKK", "JPY", "SAR", "TWD"} <= set(RATES)


@pytest.mark.parametrize("code", sorted(RATES))
def test_every_currency_is_served_from_the_spot_and_inverted(code: str):
    """D1 : le spot couvre les 14 ; taux = 1 / `EUR<C>=X`."""
    block, reason = eq.build_eur_equivalent(code, _spot(code), _ecb(code), READ_AT)
    assert reason is None
    assert block["source"] == "yahoo_spot"
    assert block["quoted_on"] == f"EUR{code}=X"
    assert block["rate"] == pytest.approx(1 / RATES[code]["Y2"]["price"], rel=1e-12)
    assert block["spot_unavailable_reason"] is None
    assert block["indicative"] is True
    assert _compact(block) < 512


@pytest.mark.parametrize("code", sorted(c for c in RATES if c not in {"SAR", "TWD"}))
def test_the_served_spot_stays_within_one_percent_of_the_ecb(code: str):
    """T3 : 0,76 % au pire (CNY) ; garde à 1 %."""
    block, _ = eq.build_eur_equivalent(code, _spot(code), None, READ_AT)
    fixing = 1 / RATES[code]["E"]["value"]
    assert abs(block["rate"] / fixing - 1) <= 0.01


def test_dkk_of_nvo_matches_the_phase0_table():
    block, _ = eq.build_eur_equivalent("DKK", _spot("DKK"), None, READ_AT)
    assert round(block["rate"], 6) == 0.133769
    assert block["applies_to_units"] == ["DKK", "DKK/shares"]


def test_the_wrong_direction_is_never_read():
    """`SAREUR=X` est faux de 1 % : seul `EURSAR=X` entre, même s'il manquait."""
    block, _ = eq.build_eur_equivalent("SAR", _spot("SAR"), None, READ_AT)
    assert abs(block["rate"] * 3.75 * 1.101807 - 1) < 0.002  # arrimage 3,75 USD
    assert block["rate"] != RATES["SAR"]["Y1"]["price"]


def test_euro_amounts_get_no_rate():
    assert eq.build_eur_equivalent("EUR", None, None, READ_AT) == (None, "amount_in_eur")


def test_unknown_currency_is_named_never_guessed():
    assert eq.build_eur_equivalent(None, _spot("USD"), None, READ_AT) == (
        None, "amount_currency_unknown",
    )


def test_a_minor_unit_is_brought_back_by_a_factor_not_a_rate():
    """Cas limite écrit : un montant en pence se convertit par la livre / 100."""
    block, _ = eq.build_eur_equivalent("GBp", _spot("GBP"), None, READ_AT)
    gbp, _ = eq.build_eur_equivalent("GBP", _spot("GBP"), None, READ_AT)
    assert block["rate_currency"] == "GBP"
    assert block["minor_unit_factor"] == 100
    assert block["rate"] == pytest.approx(gbp["rate"] / 100, rel=1e-12)
    assert block["quoted_on"] == "EURGBP=X"


def test_a_stale_spot_falls_back_to_a_fresh_ecb_fixing_and_says_so():
    stale = {"price": 1.1, "time": int((READ_AT - timedelta(days=5)).timestamp())}
    block, reason = eq.build_eur_equivalent("USD", stale, _ecb("USD"), READ_AT)
    assert reason is None
    assert block["source"] == "ecb_reference_rate"
    assert block["quoted_on"] == "EXR.D.USD.EUR.SP00.A"
    assert block["as_of"] == "2026-11-13"
    assert block["spot_unavailable_reason"] == "spot_stale"
    assert block["rate"] == pytest.approx(1 / RATES["USD"]["E"]["value"])


def test_a_spot_without_time_is_not_a_rate_of_the_day():
    block, _ = eq.build_eur_equivalent(
        "USD", {"price": 1.1, "time": None}, _ecb("USD"), READ_AT
    )
    assert block["source"] == "ecb_reference_rate"
    assert block["spot_unavailable_reason"] == "spot_unavailable"


def test_twd_without_spot_is_null_never_a_2020_fixing():
    """La BCE a arrêté le TWD le 30/10/2020 : trop vieux, donc `fx_unavailable`."""
    old = {"value": 33.0, "date": "2020-10-30"}
    assert eq.build_eur_equivalent("TWD", None, old, READ_AT) == (None, "fx_unavailable")


def test_sar_without_spot_is_null_never_crossed_through_the_dollar():
    assert eq.build_eur_equivalent("SAR", None, None, READ_AT) == (None, "fx_unavailable")


@pytest.mark.parametrize("price", [0, -1.0, None, "x", float("nan"), True])
def test_a_non_positive_quote_is_no_quote(price: Any):
    spot = {"price": price, "time": RATES["USD"]["Y2"]["time"]}
    assert eq.build_eur_equivalent("USD", spot, None, READ_AT) == (None, "fx_unavailable")


def test_latest_reference_rate_takes_the_last_day():
    assert eq.latest_reference_rate({"2026-11-12": 1.1, "2026-11-13": 1.2}) == {
        "value": 1.2, "date": "2026-11-13",
    }
    assert eq.latest_reference_rate({}) is None
    assert eq.latest_reference_rate(None) is None


# ---------------------------------------------------------------------------
# la lecture : la BCE n'est appelée que si le spot ne sert pas


class _Fx:
    def __init__(self, quote: dict[str, Any] | None) -> None:
        self.quote = quote
        self.calls: list[str] = []

    async def get_eur_cross_quote(self, currency: str) -> dict[str, Any] | None:
        self.calls.append(currency)
        return self.quote


class _Ecb:
    def __init__(self, rates: dict[str, float] | None) -> None:
        self.rates = rates
        self.calls: list[tuple[str, date, date]] = []

    async def get_reference_rates(self, currency: str, start: date, end: date) -> Any:
        self.calls.append((currency, start, end))
        return self.rates


def test_a_fresh_spot_costs_no_ecb_call():
    fx, ecb = _Fx(_spot("JPY")), _Ecb({"2026-11-13": 176.83})
    block, _ = asyncio.run(eq.read_eur_equivalent("JPY", fx, ecb, READ_AT))
    assert block["source"] == "yahoo_spot"
    assert fx.calls == ["JPY"] and ecb.calls == []


def test_a_silent_spot_reads_the_ecb_on_the_major_unit():
    fx, ecb = _Fx(None), _Ecb({"2026-11-12": 0.88, "2026-11-13": 0.8737})
    block, _ = asyncio.run(eq.read_eur_equivalent("GBp", fx, ecb, READ_AT))
    assert fx.calls == ["GBP"]
    assert ecb.calls[0][0] == "GBP"
    assert block["as_of"] == "2026-11-13"
    assert block["rate"] == pytest.approx(1 / 0.8737 / 100)


def test_euro_costs_no_call_at_all():
    fx, ecb = _Fx(_spot("USD")), _Ecb(None)
    assert asyncio.run(eq.read_eur_equivalent("EUR", fx, ecb, READ_AT)) == (
        None, "amount_in_eur",
    )
    assert fx.calls == [] and ecb.calls == []


# ---------------------------------------------------------------------------
# la route : le bloc est À CÔTÉ de `data`, jamais dedans


class _Edgar:
    def __init__(self, currency: str) -> None:
        self.currency = currency

    async def get_fundamentals_long(self, symbol: str) -> Any:
        return {
            "currency": self.currency,
            "concepts": {"revenues": {"unit": self.currency, "series": [
                {"year": 2025, "value": 309064000000}
            ]}},
        }


@pytest.fixture
def client() -> Any:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def test_route_serves_the_rate_beside_data_and_keeps_the_amount(client: Any):
    # La route juge la fraîcheur à l'heure réelle : le relevé figé du
    # 2026-11-16 09:29 UTC a passé SPOT_MAX_AGE (4 jours) le 2026-11-20 et la
    # CI de `#430` est sortie rouge. Même cotation, horodatée à l'appel.
    fresh = {"price": RATES["DKK"]["Y2"]["price"], "time": int(datetime.now(timezone.utc).timestamp())}
    client.app.state.fx = _Fx(fresh)
    client.app.state.ecb = _Ecb(None)
    client.app.dependency_overrides[get_services] = lambda: (None, _Edgar("DKK"), None)
    body = client.get("/api/v1/ticker/NVO/fundamentals/long").json()
    assert body["data"]["concepts"]["revenues"]["series"][0]["value"] == 309064000000
    assert "eur_equivalent" not in body["data"]
    assert body["eur_equivalent"]["amount_currency"] == "DKK"
    assert round(body["eur_equivalent"]["rate"], 6) == 0.133769
    assert body["eur_equivalent_unavailable_reason"] is None


def test_route_keeps_the_accounts_when_no_rate_is_found(client: Any):
    client.app.state.fx = _Fx(None)
    client.app.state.ecb = _Ecb(None)
    client.app.dependency_overrides[get_services] = lambda: (None, _Edgar("TWD"), None)
    response = client.get("/api/v1/ticker/TSM/fundamentals/long")
    assert response.status_code == 200
    body = response.json()
    assert body["data"]["concepts"]
    assert body["eur_equivalent"] is None
    assert body["eur_equivalent_unavailable_reason"] == "fx_unavailable"


def test_route_without_fx_service_names_the_absence(client: Any):
    client.app.dependency_overrides[get_services] = lambda: (None, _Edgar("USD"), None)
    body = client.get("/api/v1/ticker/EOG/fundamentals/long").json()
    assert body["eur_equivalent"] is None
    assert body["eur_equivalent_unavailable_reason"] == "fx_unavailable"
