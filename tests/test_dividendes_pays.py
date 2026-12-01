"""Lot 28-1 — les dividendes par pays servis (`docs/phase0/dividendes-pays.md` §5).

Rejoué sur les quatre dividendes réels figés au lot 22-0 et les profils figés à
28-0. Les cours BCE d'ici sont des valeurs de test, pas des fixings.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.exceptions import SourceUnavailableError
from app.routes import portfolio as routes
from app.services.dividends_by_country import NET_RATES, dividends_by_country
from tests.test_dividendes_non_saisis import _DB, TXS

PROFILES = {
    p["symbol"]: p
    for p in json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "docs"
            / "phase0"
            / "dividendes-pays-profils.json"
        ).read_text(encoding="utf-8")
    )["profiles"]
}
ADR = {
    s: {"is_adr": PROFILES[s]["is_adr"], "country": PROFILES[s]["country"]}
    for s in ("RIO", "EOG")
}
SEC = {"RIO": "X0"}
FX = {"USD": {"2026-04-16": 1.25, "2026-07-15": 1.25, "2026-07-31": 1.25}}
AS_OF = date(2026, 12, 1)


def _run(txs=TXS, adr=ADR, sec=SEC, fx=FX, as_of=AS_OF):
    return dividends_by_country(txs, adr=adr, sec_states=sec, fx=fx, as_of=as_of)


def _line(ticker, **kw):
    return next(x for x in _run(**kw)["lines"] if x["ticker"] == ticker)


def _div(**kw):
    return {
        "id": 1,
        "date": "2026-04-16",
        "ticker": "XYZ",
        "isin": "CA0000000001",
        "transaction_type": "DIVIDEND",
        "dividend_amount": 8.5,
        "currency": "EUR",
        **kw,
    }


def test_le_pays_vient_de_l_isin_sauf_pour_un_adr() -> None:
    found = {x["ticker"]: (x["country"], x["country_basis"]) for x in _run()["lines"]}

    assert found == {
        "RIO": ("GB", "adr_profile"),
        "AIXA": ("DE", "isin"),
        "VOXR": ("CA", "isin"),
        "EOG": ("US", "isin"),
    }


def test_chaque_dividende_porte_le_taux_de_la_notice_et_la_ligne_205() -> None:
    rio = _line("RIO")

    assert rio["line_204_net_rate"] == 0.176
    assert "page 6" in rio["rate_source"]
    assert (rio["fx_per_eur"], rio["fx_date"]) == (1.25, "2026-04-16")
    assert rio["line_203_net_eur"] == 0.528
    assert rio["line_205_eur"] == round(0.66 / 1.25 * 0.176, 4)
    assert _line("AIXA")["line_203_net_eur"] == 0.11


def test_sans_retenue_saisie_aucun_credit_n_est_deduit_du_brut_moins_net() -> None:
    for line in _run()["lines"]:
        assert line["line_206_withholding_eur"] is None
        assert line["line_207_credit_eur"] is None
        assert line["excess_eur"] is None
        assert line["withholding_unavailable_reason"] == "withholding_not_entered"


def test_la_retenue_saisie_donne_206_207_et_l_excedent() -> None:
    line = _run(
        txs=[_div(dividend_gross_amount=12.0, dividend_withholding_tax=3.5)]
    )["lines"][0]

    assert line["line_205_eur"] == round(8.5 * 0.176, 4)
    assert line["line_206_withholding_eur"] == 3.5
    assert line["line_207_credit_eur"] == line["line_205_eur"]
    assert line["excess_eur"] == round(3.5 - 8.5 * 0.176, 4)
    assert line["withholding_unavailable_reason"] is None
    assert "withholding_above_15pct_of_gross" in line["to_verify"]


def test_une_retenue_nulle_saisie_est_une_mesure() -> None:
    line = _run(
        txs=[_div(dividend_gross_amount=8.5, dividend_withholding_tax=0.0)]
    )["lines"][0]

    assert line["line_207_credit_eur"] == 0.0
    assert line["excess_eur"] == 0.0
    assert "withholding_above_15pct_of_gross" not in line["to_verify"]


def test_un_adr_sans_temoin_sec_est_a_verifier() -> None:
    assert "adr_country_without_sec_witness" not in _line("RIO")["to_verify"]
    assert "adr_country_without_sec_witness" in _line("RIO", sec={})["to_verify"]


def test_un_isin_us_dont_le_statut_adr_est_inconnu_n_a_pas_de_pays() -> None:
    rio = _line("RIO", adr={"EOG": ADR["EOG"]})

    assert rio["country"] is None
    assert rio["country_unavailable_reason"] == "adr_status_unknown"
    assert rio["line_204_net_rate"] is None and rio["line_205_eur"] is None
    assert rio["rate_unavailable_reason"] == "country_unknown"
    assert rio["line_203_net_eur"] == 0.528


def test_un_pays_hors_des_lignes_transcrites_n_a_pas_de_taux() -> None:
    line = _run(txs=[_div(isin="CH0000000001")])["lines"][0]

    assert line["country"] == "CH"
    assert line["line_204_net_rate"] is None
    assert line["rate_unavailable_reason"] == "rate_not_deposited"


def test_sans_isin_pas_de_pays() -> None:
    line = _run(txs=[_div(isin=None)])["lines"][0]

    assert line["country_unavailable_reason"] == "no_isin"


def test_sans_fixing_les_montants_en_euros_sont_nuls_et_nommes() -> None:
    rio = _line("RIO", fx={"USD": None})

    assert rio["line_203_net_eur"] is None and rio["line_205_eur"] is None
    assert rio["fx_unavailable_reason"] == "no_ecb_fixing"
    assert rio["net_native"] == 0.66


def test_un_jour_sans_fixing_prend_le_dernier_d_avant() -> None:
    eog = _line("EOG")

    assert (eog["paid_on"], eog["fx_date"]) == ("2026-08-03", "2026-07-31")


def test_le_jour_meme_avant_publication_ne_prend_pas_la_veille() -> None:
    line = _run(
        txs=[_div(currency="USD", date="2026-04-17")], as_of=date(2026, 4, 17)
    )["lines"][0]

    assert line["fx_unavailable_reason"] == "fixing_not_published_yet"
    assert line["line_203_net_eur"] is None


def test_le_taux_d_une_notice_d_une_autre_annee_est_signale() -> None:
    assert "rate_from_2025_notice" in _line("RIO")["to_verify"]


def test_aucun_impot_du_et_les_points_ouverts_sont_dits() -> None:
    payload = _run()

    assert {i["item"] for i in payload["to_verify"]} == {
        "received_outside_france",
        "gross_basis_vs_form_net_basis",
    }
    assert payload["fx_set"] == "ecb_reference"
    assert "tax_due" not in json.dumps(payload)


def test_les_taux_sont_ceux_de_la_notice() -> None:
    assert {c: r["net_rate"] for c, r in NET_RATES.items()} == dict.fromkeys(
        ("DE", "CA", "DK", "US", "GB"), 0.176
    )


class _Fmp:
    def __init__(self, down=False):
        self.calls: list[str] = []
        self.down = down

    async def get_profile(self, symbol):
        self.calls.append(symbol)
        if self.down:
            raise SourceUnavailableError("fmp", "clé absente")
        p = PROFILES[symbol]
        return [{"isAdr": p["is_adr"], "country": p["country"]}]


class _Edgar:
    async def get_submissions(self, symbol):
        return {"cik": "1", "stateOfIncorporation": "X0"}


class _Ecb:
    async def get_eurusd_reference_rates(self, start, end, *, ttl=None):
        return FX["USD"]


def _client(fmp):
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_db] = lambda: _DB()
    app.state.fmp = fmp
    app.state.edgar = _Edgar()
    app.state.ecb = _Ecb()
    return TestClient(app)


def test_la_route_ne_lit_le_profil_que_des_isin_us() -> None:
    fmp = _Fmp()

    r = _client(fmp).get("/api/v1/portfolio/dividends/by-country")

    assert r.status_code == 200
    assert sorted(fmp.calls) == ["EOG", "RIO"]
    rio = next(x for x in r.json()["lines"] if x["ticker"] == "RIO")
    assert rio["country"] == "GB"
    assert "adr_country_without_sec_witness" not in rio["to_verify"]


def test_la_route_repond_quand_le_profil_est_muet() -> None:
    r = _client(_Fmp(down=True)).get("/api/v1/portfolio/dividends/by-country")

    assert r.status_code == 200
    countries = {x["ticker"]: x["country"] for x in r.json()["lines"]}
    assert countries == {"RIO": None, "EOG": None, "AIXA": "DE", "VOXR": "CA"}
