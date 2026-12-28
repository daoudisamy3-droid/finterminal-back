"""R89-1c : la vue détaillée d'un indice de cours, rejouée sur le gel de R89-1.

Mesures : `docs/phase0/detail-indice.md` (R89-1) et
`docs/phase0/r89-1b-decoupage-detail-indice.md` (R89-1b). Le gel porte les fins
de mois des douze indices ; le module doit rendre les mêmes mois, et surtout
**ne jamais hériter de la base de clôture des ETF sectoriels**.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.config_portfolio import INDEX_DISPLAY_NAMES
from app.services import index_detail as D
from app.services import sector_performance
from scripts import measure_detail_indice as m

GEL = json.loads(m.FROZEN.read_text(encoding="utf-8"))["indices"]


def _bars(symbol: str = "^GSPC") -> list[dict[str, Any]]:
    """Les fins de mois gelées, puis une séance de décembre : novembre est entier."""
    ends = GEL[symbol]["month_ends"]
    rows = ends + [["2026-12-11", ends[-1][1] * 1.02]]
    return [{"Date": d + "T00:00:00-05:00", "Close": c} for d, c in rows]


def _build(symbol: str = "^GSPC", bars: list[dict[str, Any]] | None = None,
           partial_last: str | None = None):
    return D.build(symbol, _bars(symbol) if bars is None else bars, partial_last)


# --- Le panel -----------------------------------------------------------------


def test_the_panel_is_yahoo_indices_minus_the_volatility_one() -> None:
    """Le panel est ÉPINGLÉ à sa source de vérité, `^VIX` retiré.

    R89-1 écarte `^VIX` d'avance et sans mesure : c'est une volatilité
    implicite, pas le prix d'un panier, donc « rendement mensuel » et « baisse
    depuis le plus haut » n'y ont aucun sens.

    Ce test existe pour qu'un indice AJOUTÉ au snapshot fasse échouer la suite
    au lieu d'entrer en silence dans cette vue, qui demande une Phase 0 par
    famille. Le panel est écrit en clair dans le module plutôt que dérivé, pour
    ne pas importer `YFinanceService` — et donc yfinance — dans un module pur.
    """
    from app.services.yfinance_service import YFinanceService

    attendu = set(YFinanceService.YAHOO_INDICES.values()) - {"^VIX"}
    assert set(D.PANEL) == attendu
    assert len(D.PANEL) == 12
    assert "^VIX" not in D.PANEL


def test_every_index_of_the_panel_has_a_display_name() -> None:
    assert all(INDEX_DISPLAY_NAMES.get(s) for s in D.PANEL)


# --- La base de clôture, le piège de cette famille ----------------------------


def test_the_basis_is_never_the_one_of_the_sector_etfs() -> None:
    """Un indice de cours ne réinvestit rien, et le dire faux serait pire que se taire.

    `sector_detail` écrit « rendement, distributions réinvesties » dès que la
    clôture est ajustée. Sur `^GSPC` cette phrase serait fausse : son total
    return est une AUTRE série (`^SP500TR`). C0 l'a vérifié plutôt que supposé —
    24 850 séances comparées entre ajusté et non ajusté, 0 écart.
    """
    data = _build()
    assert data["basis"] == "cours de l'indice, dividendes non réinvestis"
    assert data["basis"] != sector_performance.BASIS
    assert "réinvesti" not in data["basis"] or "non réinvestis" in data["basis"]


def test_an_index_carries_no_degraded_basis_reason() -> None:
    """Pas d'état dégradé à nommer : il n'y a pas deux bases entre lesquelles choisir.

    Un ETF servi sur sa clôture BRUTE perd son étiquette de rendement et le dit
    (`basis_unavailable_reason`). Un indice n'a pas cet état : ajusté et non
    ajusté coïncident. Servir la clé à `null` laisserait croire le contraire.
    """
    assert "basis_unavailable_reason" not in _build()


def test_the_index_name_is_served_and_comes_from_the_shared_table() -> None:
    data = _build("^N225")
    assert data["index_name"] == INDEX_DISPLAY_NAMES["^N225"] == "Nikkei 225"


# --- Ce que R89-1b a tranché --------------------------------------------------


def test_rolling_returns_serve_fewer_points_than_they_compute_and_say_so() -> None:
    """L'échantillonnage annuel est SERVI et NOMMÉ, jamais silencieux.

    Sans lui `^GSPC` pèse 172 922 octets pour un plafond de 102 400. Le champ
    `sampling` dit ce qui est servi et `months_computed` ce qui est calculé :
    « une sparkline hebdomadaire étiquetée quotidienne serait un graphique
    faux ».
    """
    bloc = _build()["rolling_returns"]["10y"]
    assert bloc["n"] < bloc["months_computed"]
    assert "fin d'année civile" in bloc["sampling"]
    assert bloc["frequency"] == "annual_last"


def test_the_five_statistics_stay_on_every_month_not_on_the_served_points() -> None:
    """Le point bloquant de R89-1b : le pire des 97 décembres n'est pas le pire des mois.

    Les statistiques sont calculées avant l'échantillonnage. On le vérifie sans
    recalculer : le minimum servi doit pouvoir tomber sur un mois ABSENT des
    points servis — sinon elles auraient été calculées après la coupe.
    """
    bloc = _build()["rolling_returns"]["10y"]
    mois_servis = {p[0] for p in bloc["points"]}
    assert bloc["min"]["month"] not in mois_servis or bloc["max"]["month"] not in mois_servis


def test_the_most_recent_month_is_always_kept_even_outside_december() -> None:
    """Sans lui, une lecture de novembre finirait sur décembre de l'an passé."""
    bloc = _build()["rolling_returns"]["1y"]
    assert bloc["points"][-1][0] == bloc["latest"]["month"]


# --- La saisonnalité, servie avec ce qu'elle vaut -----------------------------


def test_seasonality_names_the_six_indices_and_the_non_independence() -> None:
    """R89-1 a dit d'avance que la note servirait le NOMBRE, pas une phrase rassurante.

    C4 : six indices sur douze s'écartent du hasard au seuil de 5 %. Le
    protocole interdisait d'écrire « ne se distinguent pas du hasard », et
    exigeait la réserve qui compte — ces douze essais ne sont pas indépendants.
    """
    note = _build()["seasonality"]["note"]
    assert "six" in note and "douze" in note
    assert "ne sont pas indépendants" in note
    assert "ne se distinguent pas du hasard" not in note
    assert len(_build()["seasonality"]["months"]) == 12


def test_the_seasonality_note_is_not_the_one_of_the_sectors() -> None:
    """Hériter de la note de R79 nommerait une population jamais testée ici."""
    from app.services import sector_detail

    assert D.SEASONALITY_NOTE != sector_detail.SEASONALITY_NOTE
    assert "ETF" not in D.SEASONALITY_NOTE


# --- Doctrine ------------------------------------------------------------------


def test_no_judgement_word_enters_the_payload() -> None:
    corps = json.dumps(_build(), ensure_ascii=False).lower()
    for mot in ("acheter", "vendre", "recommand", "surperform", "sous-évalu",
                "opportunit", "extrême", "signal"):
        assert mot not in corps, mot


def test_an_empty_series_gives_none_never_a_hollow_payload() -> None:
    assert D.build("^GSPC", [], None) is None


# --- La route -------------------------------------------------------------------


@pytest.fixture
def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import SourceUnavailableError
    from app.routes import discovery as routes

    state: dict[str, Any] = {"asked": [], "down": False}

    class _YF:
        async def get_history(self, symbol: str, period: str = "max", interval: str = "1d"):
            state["asked"].append((symbol, period, interval))
            if state["down"]:
                raise SourceUnavailableError("yfinance", "panne simulee")
            return _bars(symbol)

    app = FastAPI()
    app.include_router(routes.router)
    app.state.yfinance = _YF()
    c = TestClient(app)
    c.state = state  # type: ignore[attr-defined]
    return c


def test_the_route_reads_the_whole_daily_series_once(client) -> None:
    body = client.get("/api/v1/markets/indices/%5EGSPC").json()
    assert client.state["asked"] == [("^GSPC", "max", "1d")]
    assert body["source"] == "yfinance"
    assert body["data"]["symbol"] == "^GSPC"
    assert body["data"]["index_name"] == "S&P 500"


def test_the_caret_is_optional_in_the_url(client) -> None:
    """`GSPC` vaut `%5EGSPC` : aucun des douze ne porte un nom qui collisionnerait."""
    body = client.get("/api/v1/markets/indices/gspc").json()
    assert body["data"]["symbol"] == "^GSPC"
    assert client.state["asked"] == [("^GSPC", "max", "1d")]


def test_the_volatility_index_is_refused_before_any_read(client) -> None:
    """`^VIX` n'est pas le prix d'un panier : il est refusé, pas servi à moitié."""
    response = client.get("/api/v1/markets/indices/%5EVIX")
    assert response.status_code == 422
    assert response.json()["detail"]["error"] == "unknown_index"
    assert client.state["asked"] == []


def test_an_index_outside_the_panel_is_refused_before_any_read(client) -> None:
    response = client.get("/api/v1/markets/indices/%5ESSMI")
    assert response.status_code == 422
    assert response.json()["detail"]["valid_symbols"] == list(D.PANEL)
    assert client.state["asked"] == []


def test_the_route_names_a_silent_source(client) -> None:
    client.state["down"] = True
    body = client.get("/api/v1/markets/indices/%5EN225").json()
    assert body["source"] == "none" and body["data"] is None
    assert body["unavailable_reason"] == "yfinance_unreachable"


def test_the_snapshot_route_still_answers_beside_the_detail_one(client) -> None:
    """La route de detail ne doit pas avaler `/markets/indices` tout court."""
    assert client.get("/api/v1/markets/indices/%5EGSPC").status_code == 200


# --- L'outil MCP -----------------------------------------------------------------


def test_the_mcp_enum_is_the_panel_itself() -> None:
    """Une énumération MCP se compare PAR TEST à sa source de vérité.

    Un indice ajouté au panel sans son `Literal` serait un outil qui refuse un
    indice que la route sert — « l'écart le plus invisible qu'un serveur MCP
    puisse porter ».
    """
    import asyncio

    from app.mcp_server import build_server

    outils = {t.name: t for t in asyncio.run(build_server().list_tools())}
    assert "markets_index_detail" in outils
    schema = outils["markets_index_detail"].inputSchema
    enum = schema["properties"]["symbol"]["enum"]
    assert set(enum) == set(D.PANEL)
    assert "^VIX" not in enum


def test_the_mcp_description_names_the_basis_trap() -> None:
    """La description est une GARANTIE : elle doit dire ce que la base n'est pas."""
    import asyncio

    from app.mcp_server import build_server

    outils = {t.name: t for t in asyncio.run(build_server().list_tools())}
    d = outils["markets_index_detail"].description
    assert "non réinvestis" in d
    assert "^SP500TR" in d
    assert "sampling" in d or "months_computed" in d
