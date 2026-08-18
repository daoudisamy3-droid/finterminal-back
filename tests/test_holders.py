"""Tests Holders v1 — pure logic + intégration TestClient.

Couvre :
- compute_holders_signal : ACCUMULATION/DISTRIBUTION/NEUTRE/null + seuils
- Gate non-US → 503 (AIXA.DE)
- Endpoint 200 US avec mock FMP + yfinance
- Dégradation yfinance-only quand FMP indispo
- Discipline null vs 0 (0 = NEUTRE, None = verdict null)
- Cache cached:false puis cached:true
"""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.services.holders import (
    HOLDERS_MIN_ABS_CHANGE,
    HOLDERS_REL_CHANGE,
    _previous_quarter,
    _quarter_end_date,
    _resolve_quarter_candidates,
    compute_holders_signal,
)


# ---------------------------------------------------------------------------
# Pure logic — signal
# ---------------------------------------------------------------------------


def test_signal_accumulation():
    s = compute_holders_signal(investors_change=50, last_investors_holding=2000)
    assert s["verdict"] == "ACCUMULATION"
    # threshold = max(10, 1% * 2000) = max(10, 20) = 20
    assert s["materiality_threshold"] == 20
    assert s["value"] == 50
    assert s["source"] == "fmp"
    assert "breadth" in s["basis"]
    assert "net flow" in s["basis"]  # le basis dit explicitement que ce n'EST PAS un net flow


def test_signal_distribution():
    s = compute_holders_signal(investors_change=-50, last_investors_holding=2000)
    assert s["verdict"] == "DISTRIBUTION"
    assert s["materiality_threshold"] == 20


def test_signal_neutre_zero_is_neutre_not_null():
    """0 = donnée présente, variation nulle → NEUTRE (PAS null)."""
    s = compute_holders_signal(investors_change=0, last_investors_holding=2000)
    assert s["verdict"] == "NEUTRE"
    assert s["value"] == 0
    assert s["materiality_threshold"] == 20


def test_signal_neutre_below_threshold():
    """Variation présente mais sous le seuil → NEUTRE."""
    s = compute_holders_signal(investors_change=5, last_investors_holding=2000)
    assert s["verdict"] == "NEUTRE"


def test_signal_null_when_change_missing():
    s = compute_holders_signal(investors_change=None, last_investors_holding=2000)
    assert s["verdict"] is None
    assert s["materiality_threshold"] is None
    assert s["value"] is None
    assert s["basis"] == "données QoQ 13F indisponibles"


def test_signal_null_when_last_missing():
    s = compute_holders_signal(investors_change=10, last_investors_holding=None)
    assert s["verdict"] is None
    assert s["materiality_threshold"] is None


def test_signal_null_when_last_zero():
    """last == 0 → impossible de calculer un seuil relatif → null (zéro-défaut interdit)."""
    s = compute_holders_signal(investors_change=10, last_investors_holding=0)
    assert s["verdict"] is None


def test_signal_threshold_floor_for_small_caps():
    """Petite cap (last=200) : 1% = 2, plancher absolu = 10 doit s'appliquer."""
    s = compute_holders_signal(investors_change=8, last_investors_holding=200)
    assert s["materiality_threshold"] == HOLDERS_MIN_ABS_CHANGE
    # change=8 < threshold=10 → NEUTRE
    assert s["verdict"] == "NEUTRE"


def test_signal_threshold_relative_for_megacaps():
    """Megacap (last=5000) : 1% = 50, doit l'emporter sur le plancher 10."""
    s = compute_holders_signal(investors_change=30, last_investors_holding=5000)
    assert s["materiality_threshold"] == round(HOLDERS_REL_CHANGE * 5000)
    # change=30 < threshold=50 → NEUTRE (anti-bruit megacap)
    assert s["verdict"] == "NEUTRE"


# ---------------------------------------------------------------------------
# Pure logic — résolution trimestre 13F
# ---------------------------------------------------------------------------


def test_quarter_end_date():
    assert _quarter_end_date(2026, 1) == date(2026, 3, 31)
    assert _quarter_end_date(2026, 4) == date(2026, 12, 31)


def test_previous_quarter():
    assert _previous_quarter(2026, 2) == (2026, 1)
    assert _previous_quarter(2026, 1) == (2025, 4)


def test_resolve_quarter_candidates_after_lag():
    """Mi-juin 2026 : Q1 2026 (fin 31/03) est filed (≥ 45j). Candidats = Q1 2026, Q4 2025, Q3 2025."""
    candidates = _resolve_quarter_candidates(date(2026, 6, 15), max_attempts=3)
    assert candidates == [(2026, 1), (2025, 4), (2025, 3)]


def test_resolve_quarter_candidates_before_lag():
    """Mi-avril 2026 : Q1 2026 pas encore filed (< 45j). On part de Q4 2025."""
    candidates = _resolve_quarter_candidates(date(2026, 4, 15), max_attempts=3)
    assert candidates == [(2025, 4), (2025, 3), (2025, 2)]


# ---------------------------------------------------------------------------
# Intégration TestClient
# ---------------------------------------------------------------------------


@pytest.fixture
def client_with_mocks(monkeypatch):
    """TestClient avec FMP/yfinance mockés sur app.state.

    Renvoie (client, fmp_mock, yf_mock) — modifier leurs attributs change la réponse.
    """
    import app.main as main_module

    class _FmpMock:
        positions_summary_calls: list[tuple] = []

        def __init__(self):
            self.positions_summary_calls = []
            # Default: success on first quarter tried
            self._response: list | None = [
                {
                    "symbol": "EOG",
                    "investorsHolding": 2410,
                    "lastInvestorsHolding": 2372,
                    "investorsHoldingChange": 38,
                    "numberOf13Fshares": 500_000_000,
                    "totalInvested": 1_234_567_890,
                    "ownershipPercent": 91.23,
                    "putCallRatio": 0.91,
                }
            ]

        async def get_institutional_positions_summary(self, symbol, year, quarter):
            self.positions_summary_calls.append((symbol, year, quarter))
            if self._response is None:
                from app.exceptions import SourceUnavailableError

                raise SourceUnavailableError("fmp", "premium-lock simulé")
            return self._response

        async def close(self):
            pass

    class _YfMock:
        async def get_info(self, symbol):
            return {"heldPercentInstitutions": 0.9123}

        async def get_institutional_holders(self, symbol):
            return [
                {
                    "Holder": "Vanguard Group Inc",
                    "Shares": 50_123_456,
                    "pctHeld": 8.12,
                    "Value": 7_123_456_789,
                    "Date Reported": "2026-03-31",
                },
                {
                    "Holder": "BlackRock Inc.",
                    "Shares": 30_000_000,
                    "pctHeld": 4.87,
                    "Value": 4_200_000_000,
                    "Date Reported": "2026-03-31",
                },
            ]

        async def get_mutualfund_holders(self, symbol):
            return [
                {
                    "Holder": "Vanguard Total Stock Market Index Fund",
                    "Shares": 12_000_000,
                    "pctHeld": 1.95,
                    "Value": 1_700_000_000,
                    "Date Reported": "2026-03-31",
                }
            ]

        async def close(self):
            pass

    with TestClient(main_module.app) as client:
        fmp_mock = _FmpMock()
        yf_mock = _YfMock()
        # Override les services attachés à app.state.
        main_module.app.state.fmp = fmp_mock
        main_module.app.state.yfinance = yf_mock
        yield client, fmp_mock, yf_mock


def test_holders_non_us_returns_404_out_of_coverage(client_with_mocks):
    """Non-US → 404 `out_of_coverage` (était 503 avant l'unification des gates).

    503 annonçait une panne passagère pour une ressource qui n'existera jamais,
    et poussait le front à retenter trois fois.
    """
    client, _, _ = client_with_mocks
    r = client.get("/api/v1/ticker/AIXA.DE/holders")
    assert r.status_code == 404
    body = r.json()
    assert body["error"] == "out_of_coverage"
    assert body["symbol"] == "AIXA.DE"
    assert "13F" in body["detail"]


def test_holders_us_ticker_200_full_payload(client_with_mocks):
    client, _, _ = client_with_mocks
    r = client.get("/api/v1/ticker/EOG/holders")
    assert r.status_code == 200
    body = r.json()
    # Enveloppe
    assert body["source"] in ("fmp", "yfinance")
    assert body["symbol"] == "EOG"
    assert body["family"] == "holders"
    assert body["cached"] is False
    # Agrégat FMP
    agg = body["data"]["aggregate"]
    assert 0 <= agg["institutional_ownership_pct"] <= 100
    assert agg["investors_holding"] == 2410
    assert agg["investors_holding_change_qoq"] == 38
    assert agg["source"] == "fmp"
    # Signal
    sig = body["data"]["signal"]
    assert sig["verdict"] in {"ACCUMULATION", "DISTRIBUTION", "NEUTRE", None}
    assert sig["verdict"] == "ACCUMULATION"  # +38 > seuil ≈ 24
    assert "breadth" in sig["basis"]
    # Top holders
    top = body["data"]["top_holders"]
    assert isinstance(top, list) and len(top) >= 1
    assert top[0]["source"] == "yfinance"
    assert top[0]["holder"] == "Vanguard Group Inc"


def test_holders_cache_flips_to_true_on_second_call(client_with_mocks):
    client, _, _ = client_with_mocks
    # Pré-condition : on a besoin que le cache Redis soit actif. En l'absence de
    # Redis dans le TestClient, le cache est désactivé → le 2e appel reste cached:False.
    # Test conditionnel : skip si cache désactivé.
    import app.main as main_module

    if not getattr(main_module.app.state.cache, "enabled", False):
        pytest.skip("Cache Redis désactivé dans cet env de test")
    r1 = client.get("/api/v1/ticker/EOG/holders")
    r2 = client.get("/api/v1/ticker/EOG/holders")
    assert r1.json()["cached"] is False
    assert r2.json()["cached"] is True


def test_fallback_yfinance_only_when_fmp_premium_locked(client_with_mocks):
    client, fmp_mock, _ = client_with_mocks
    fmp_mock._response = None  # → SourceUnavailableError("fmp", "premium-lock simulé")
    r = client.get("/api/v1/ticker/EOG/holders")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "yfinance"
    agg = body["data"]["aggregate"]
    # Agrégat partiel yfinance
    assert agg["institutional_ownership_pct"] == pytest.approx(91.23, abs=0.01)
    # Champs FMP-only → null (PAS 0)
    assert agg["investors_holding"] is None
    assert agg["investors_holding_change_qoq"] is None
    assert agg["total_invested_usd"] is None
    assert agg["put_call_ratio"] is None
    assert agg["source"] == "yfinance"
    # Signal null car données QoQ absentes
    sig = body["data"]["signal"]
    assert sig["verdict"] is None
    assert sig["basis"] == "données QoQ 13F indisponibles"
    # Top holders restent peuplés via yfinance
    assert len(body["data"]["top_holders"]) >= 1


def test_fallback_yfinance_signal_is_null_not_zero(client_with_mocks):
    """Discipline null vs 0 : agrégat yfinance-only → signal.verdict == None, PAS 'NEUTRE'."""
    client, fmp_mock, _ = client_with_mocks
    fmp_mock._response = None
    body = client.get("/api/v1/ticker/EOG/holders").json()
    assert body["data"]["signal"]["verdict"] is None
    assert body["data"]["signal"]["materiality_threshold"] is None


def test_signal_source_is_yfinance_in_degradation(client_with_mocks):
    """En dégradation, `signal.source` dit yfinance — plus jamais "fmp" en dur.

    C'est le cas observé sur 100 % des tickers en prod : FMP ne répond pas sur
    le 13F, et le payload affirmait quand même une source FMP.
    """
    client, fmp_mock, _ = client_with_mocks
    fmp_mock._response = None
    body = client.get("/api/v1/ticker/EOG/holders").json()

    assert body["source"] == "yfinance"
    assert body["data"]["signal"]["source"] == "yfinance"
    assert body["data"]["aggregate"]["source"] == "yfinance"


def test_signal_source_is_fmp_when_fmp_actually_answered(client_with_mocks):
    client, _, _ = client_with_mocks
    body = client.get("/api/v1/ticker/EOG/holders").json()

    assert body["source"] == "fmp"
    assert body["data"]["signal"]["source"] == "fmp"
    assert body["data"]["signal"]["verdict"] == "ACCUMULATION"


def test_compute_signal_source_defaults_and_overrides():
    """La source est portée par le signal des deux côtés du if."""
    assert compute_holders_signal(38, 2372)["source"] == "fmp"
    assert compute_holders_signal(None, None, source="yfinance")["source"] == "yfinance"
    # Verdict présent ou null : la source suit l'appelant dans les deux cas.
    assert (
        compute_holders_signal(38, 2372, source="yfinance")["source"] == "yfinance"
    )
