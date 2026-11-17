"""R24-1b — GDPNow servi : valeur FRED datée, erreur de sa position, blocs du classeur.

Rejoué sur le gel de la Phase 0 (`docs/phase0/gdpnow-brut.json`, lu le
2026-11-17) : FRED servait 3,4810 pour 2026T4, « Updated: Nov 9, 2026 », et la
dernière estimation du classeur était celle du 2026-11-09.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.exceptions import SourceUnavailableError
from app.routes.macro import router
from app.services import gdpnow as g
from app.services.atlantafed import AtlantaFedClient
from app.services.fred import FredClient
from tests.conftest import FakeCache
from tests.test_gdpnow import _sheets, _workbook

BRUT = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "gdpnow-brut.json"
ATL = json.loads(BRUT.read_text(encoding="utf-8"))["atlanta"]
SUMMARY = g.summarize({k: ATL[k] for k in ("track_record", "current_evolution", "archives")})

#: Forme de `series/observations` et de `/series` (documentation FRED).
OBS = {"observations": [
    {"date": "2026-07-01", "value": "4.1000"},
    {"date": "2026-10-01", "value": "3.4810"},
]}
INFO = {"id": "GDPNOW", "last_updated": "2026-11-09 11:02:10-06", "frequency": "Quarterly"}


class MemoryCache(FakeCache):
    enabled = True

    def __init__(self) -> None:
        self.store: dict = {}
        self.ttls: dict = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = json.loads(json.dumps(value))
        self.ttls[key] = ttl


# --- La valeur courante ---------------------------------------------------------


def test_la_valeur_du_9_novembre_porte_l_erreur_de_sa_position():
    cur = g.build_current(OBS, INFO, SUMMARY)

    assert cur["status"] == "ok"
    assert (cur["quarter"], cur["quarter_end"], cur["value"]) == ("2026-10-01", "2026-12-31", 3.481)
    assert cur["estimate_date"] == "2026-11-09"
    assert cur["estimate_date_basis"] == "fred_last_updated"
    # §7.4 : 52 jours avant la fin du trimestre, classe « plus de 30 jours », 1,31 pt.
    assert cur["days_before_quarter_end"] == 52
    assert cur["horizon_class"] == g.HORIZON_EARLY
    assert cur["expected_error"]["mae"] == 1.311
    assert cur["expected_error"]["n"] == 574
    assert cur["expected_error"]["excludes"] == ["2020"]
    # S1 rejoué : l'estimation du classeur égale à la valeur FRED est celle du 9.
    assert cur["workbook_estimate_date"] == "2026-11-09"


def test_sans_last_updated_la_date_est_nulle_jamais_l_heure_de_lecture():
    cur = g.build_current(OBS, {"id": "GDPNOW"}, SUMMARY)

    assert cur["value"] == 3.481
    assert cur["estimate_date"] is None and cur["estimate_date_basis"] is None
    assert cur["horizon_class"] is None and cur["expected_error"] is None
    assert cur["expected_error_unavailable_reason"] == "estimate_date_unknown"


def test_classeur_muet_la_valeur_reste_servie_sans_son_erreur():
    cur = g.build_current(OBS, INFO, None)

    assert cur["status"] == "ok" and cur["value"] == 3.481
    assert cur["horizon_class"] == g.HORIZON_EARLY
    assert cur["expected_error"] is None
    assert cur["expected_error_unavailable_reason"] == "workbook_unavailable"
    assert cur["workbook_estimate_date"] is None


def test_un_point_manquant_de_fred_est_saute_jamais_lu_comme_zero():
    obs = {"observations": [{"date": "2026-10-01", "value": "."}, {"date": "2026-07-01", "value": "4.10"}]}
    cur = g.build_current(obs, INFO, SUMMARY)
    assert (cur["quarter"], cur["value"]) == ("2026-07-01", 4.1)


def test_fred_muet_est_une_indisponibilite_nommee():
    assert g.build_current(None, None, SUMMARY, reason="fred_key_missing") == {
        "status": "unavailable", "unavailable_reason": "fred_key_missing", "series_id": "GDPNOW",
    }
    assert g.build_current({"observations": []}, INFO, SUMMARY)["unavailable_reason"] == "source_unavailable"


def test_fred_et_classeur_en_desaccord_ne_s_inventent_pas_de_date_commune():
    obs = {"observations": [{"date": "2026-10-01", "value": "2.0000"}]}
    assert g.build_current(obs, INFO, SUMMARY)["workbook_estimate_date"] is None


# --- Le payload -----------------------------------------------------------------


def _payload(summary=SUMMARY) -> dict:
    return {
        "source": "fred",
        "data": g.build_payload(g.build_current(OBS, INFO, summary), g.build_workbook_block(summary)),
    }


def test_le_payload_est_etiquete_estimation_de_modele():
    data = _payload()["data"]
    assert data["kind"] == "model_estimate"
    assert data["judged_against"] == "bea_advance_estimate"
    assert data["workbook"]["accuracy"]["mae"] == 0.611
    assert data["workbook"]["track_record"][0]["advance_release_date"] == "2026-10-29"


def test_le_payload_reste_loin_du_plafond_mcp():
    """C6 de la Phase 0 : 5 309 o mesurés sans l'erreur par position."""
    size = len(json.dumps(_payload(), separators=(",", ":"), ensure_ascii=False).encode())
    assert size < 20 * 1024


def test_aucun_seuil_ni_verdict_n_est_servi():
    text = json.dumps(_payload()).lower()
    for word in ("recession", "récession", "signal", "regime", "régime", "threshold"):
        assert word not in text


# --- Le client du classeur ------------------------------------------------------


class Download:
    def __init__(self, result) -> None:
        self.result = result
        self.calls = 0

    async def __call__(self):
        self.calls += 1
        await asyncio.sleep(0)
        return self.result


def _client(result, cache=None) -> tuple[AtlantaFedClient, Download]:
    client = AtlantaFedClient(cache=cache or MemoryCache())
    dl = Download(result)
    client._download = dl  # type: ignore[method-assign]
    return client, dl


def test_le_classeur_se_lit_une_fois_puis_sort_du_cache():
    cache = MemoryCache()
    client, dl = _client((200, _workbook(_sheets()), "Mon, 09 Nov 2026 15:51:00 GMT"), cache)

    first = asyncio.run(client.gdpnow_summary())
    second = asyncio.run(client.gdpnow_summary())

    assert dl.calls == 1
    assert first == second
    assert first["last_modified"] == "Mon, 09 Nov 2026 15:51:00 GMT"
    assert first["track_record"][0]["advance_release_date"] == "2026-10-29"
    assert set(cache.ttls.values()) == {CACHE_TTL["gdpnow_workbook"]}


def test_deux_lectures_froides_simultanees_ne_telechargent_qu_une_fois():
    client, dl = _client((200, _workbook(_sheets()), None))

    async def both():
        return await asyncio.gather(client.gdpnow_summary(), client.gdpnow_summary())

    a, b = asyncio.run(both())
    assert dl.calls == 1 and a == b


def test_une_panne_du_classeur_n_est_jamais_cachee():
    for result in (None, (403, b"<html>Forbidden</html>", None), (200, b"pas un classeur", None)):
        cache = MemoryCache()
        client, _ = _client(result, cache)
        assert asyncio.run(client.gdpnow_summary()) is None
        assert cache.store == {}


# --- FRED : la fiche de la série ------------------------------------------------


def _fred(monkeypatch, result) -> FredClient:
    fred = FredClient(api_key="k", cache=FakeCache())

    async def fake_get(endpoint, params, ns, cid, ttl):
        assert endpoint == "/series" and params == {"series_id": "GDPNOW"}
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(fred, "_get", fake_get)
    return fred


def test_la_fiche_fred_rend_last_updated(monkeypatch):
    fred = _fred(monkeypatch, {"seriess": [INFO]})
    assert asyncio.run(fred.get_series_info("GDPNOW"))["last_updated"] == "2026-11-09 11:02:10-06"


def test_la_fiche_fred_en_panne_rend_none(monkeypatch):
    fred = _fred(monkeypatch, SourceUnavailableError("fred", "HTTP 503"))
    assert asyncio.run(fred.get_series_info("GDPNOW")) is None
    assert asyncio.run(_fred(monkeypatch, {"seriess": []}).get_series_info("GDPNOW")) is None


# --- La route -------------------------------------------------------------------


class FakeFred:
    def __init__(self, obs=OBS, info=INFO, api_key="k") -> None:
        self.obs, self.info, self.api_key = obs, info, api_key
        self.calls: list[tuple] = []

    async def get_series_observations(self, series_id, limit=100, **kw):
        self.calls.append(("obs", series_id, kw.get("ttl_key")))
        return self.obs

    async def get_series_info(self, series_id, ttl_key="macro"):
        self.calls.append(("info", series_id, ttl_key))
        return self.info


class FakeAtl:
    def __init__(self, summary=SUMMARY) -> None:
        self.summary = summary

    async def gdpnow_summary(self):
        return self.summary


def _get(fred, atl) -> dict:
    app = FastAPI()
    app.include_router(router)
    app.state.fred = fred
    app.state.atlantafed = atl
    return TestClient(app).get("/api/v1/macro/us/gdpnow").json()


def test_la_route_sert_la_valeur_fred_et_le_classeur():
    fred = FakeFred()
    body = _get(fred, FakeAtl())

    assert body["source"] == "fred"
    assert set(body["data"]) == {
        "shape_version", "kind", "model", "label", "judged_against", "current", "workbook",
    }
    assert body["data"]["current"]["expected_error"]["mae"] == 1.311
    assert body["data"]["workbook"]["status"] == "ok"
    assert {c[2] for c in fred.calls} == {"gdpnow_fred"}


def test_la_route_garde_la_valeur_quand_le_classeur_est_muet():
    body = _get(FakeFred(), FakeAtl(None))

    assert body["source"] == "fred"
    assert body["data"]["current"]["value"] == 3.481
    assert body["data"]["workbook"]["status"] == "unavailable"
    assert body["data"]["workbook"]["track_record"] is None


def test_sans_cle_fred_aucun_appel_et_le_classeur_reste():
    fred = FakeFred(api_key=None)
    body = _get(fred, FakeAtl())

    assert fred.calls == []
    assert body["source"] == "atlantafed"
    assert body["data"]["current"]["unavailable_reason"] == "fred_key_missing"
    assert body["data"]["workbook"]["evolution"][-1]["date"] == "2026-11-09"


def test_sans_aucun_client_la_route_dit_none():
    body = _get(None, None)

    assert body["source"] == "none"
    assert body["data"]["current"]["unavailable_reason"] == "fred_key_missing"
    assert body["data"]["workbook"]["unavailable_reason"] == "client_missing"
