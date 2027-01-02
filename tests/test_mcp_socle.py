"""Socle du serveur MCP : la plomberie, avant les 38 outils.

Cette PR ne livre qu'un outil, `health`. Ce que ces tests verrouillent, c'est
le CHEMIN — montage, transport, contrôle d'accès, contrat d'erreur — parce
que c'est lui qui portera les 38 suivants, et qu'une erreur de chemin se
répercuterait sur tous.

Quatre choses valent d'être fixées ici plutôt que découvertes plus tard :

1. **`/mcp` n'est pas exempté du contrôle de clé.** Décision explicite : même
   clé, même contrôle que le reste de l'API. Un chemin d'appel qui échappe au
   contrôle est un chemin dont le contrat d'erreur n'est plus le même.
2. **L'appel de boucle retraverse la pile complète**, middleware compris, via
   `httpx.ASGITransport`. C'est ce qui garantit qu'un agent voit exactement ce
   que le front voit. Appeler la fonction de route court-circuiterait les
   handlers d'exception applicatifs — `OutOfCoverageError` est enregistrée sur
   l'application, pas dans la route.
3. **Le statut HTTP et l'étiquette `error` sont relayés bruts.** Un agent qui
   reçoit « pas de données » ne doit jamais pouvoir confondre une absence de
   couverture définitive avec une panne passagère.
4. **Une route exacte, pas un montage.** Mesuré : `Mount("/mcp", …)` fait
   répondre 307 à `POST /mcp`. Le client suit, tout marche, mais c'est un
   aller-retour de plus à chaque appel JSON-RPC.
"""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import config
from app.mcp_server import MCP_PATH, relay_get

# En-têtes d'un client MCP : le transport Streamable HTTP annonce accepter les
# deux formes de réponse, et le serveur choisit. Ici `json_response=True`, donc
# il rend du JSON simple.
MCP_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}


@pytest.fixture(autouse=True)
def _no_postgres(monkeypatch: pytest.MonkeyPatch):
    """Neutralise Postgres : l'outil `health` le sonde, ces tests parlent MCP.

    Même garde que `tests/test_shared_key.py`, pour la même raison mesurée —
    une connexion asyncpg ouverte sur la boucle du `TestClient` survit dans le
    pool du moteur global et fait tomber d'autres fichiers au SETUP.
    """
    import app.routes.health as health_module

    monkeypatch.setattr(health_module, "engine", None)


def _auth(headers: dict[str, str]) -> dict[str, str]:
    """Ajoute la clé partagée si l'environnement en configure une."""
    if config.API_SHARED_KEY is None:
        return dict(headers)
    return {**headers, config.API_KEY_HEADER: config.API_SHARED_KEY}


def _rpc(client: TestClient, method: str, params: dict | None = None, rpc_id: int = 1):
    return client.post(
        MCP_PATH,
        headers=_auth(MCP_HEADERS),
        json={"jsonrpc": "2.0", "id": rpc_id, "method": method, "params": params or {}},
    )


@pytest.fixture(scope="module")
def client():
    """Un client pour tout le fichier : démarrer l'application coûte cher.

    Il peut y en avoir plusieurs, et c'est une propriété qu'il a fallu aller
    chercher. `StreamableHTTPSessionManager.run()` refuse d'être appelé deux
    fois sur la même instance — « can only be called once per instance ». Un
    serveur MCP construit à l'import aurait donc rendu l'application
    démarrable UNE SEULE FOIS par processus : mesuré, **66 tests d'autres
    fichiers tombaient au SETUP** dès que celui-ci avait tourné, et aucun dans
    le fichier fautif.

    D'où un serveur neuf par cycle de vie (`mcp_server.running()`). Le test
    ci-dessous, `test_the_app_can_be_started_more_than_once`, verrouille la
    propriété.
    """
    from app.main import app

    with TestClient(app) as test_client:
        _rpc(
            test_client,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "tests", "version": "0"},
            },
        )
        yield test_client


def _relay(client: TestClient, path: str, params: dict | None = None) -> dict[str, Any]:
    """Exécute `relay_get` SUR LA BOUCLE du client, jamais sur une autre.

    `asyncio.run` en créerait une nouvelle. Or les clients httpx des services
    ont été construits pendant le `lifespan`, sur celle du `TestClient` :
    l'appel tomberait en `RuntimeError: Event loop is closed`, une erreur qui
    ne dit rien de ce qu'on teste.
    """
    return client.portal.call(lambda: relay_get(path, params))


def _tool_payload(response) -> Any:
    """Extrait le dict rendu par l'outil du contenu texte JSON-RPC."""
    result = response.json()["result"]
    return json.loads(result["content"][0]["text"])


# --- Le montage --------------------------------------------------------------


def test_the_mcp_route_is_registered_exactly_once():
    from app.main import app

    paths = [getattr(r, "path", None) for r in app.routes]

    assert paths.count(MCP_PATH) == 1


def test_the_route_answers_without_a_redirect(client: TestClient):
    """Un `Mount` aurait fait 307 sur `POST /mcp`, à chaque appel JSON-RPC."""
    response = _rpc(client, "tools/list")

    assert response.status_code == 200
    assert response.history == []


def test_the_server_is_rebuilt_at_each_lifespan(client: TestClient):
    """Le montage MCP ne doit pas rendre l'application démarrable une seule fois.

    C'est le piège que ce socle a réellement posé avant correction : un
    serveur construit à l'import garde un gestionnaire de session qui refuse
    d'être relancé — « can only be called once per instance ». Résultat
    mesuré : **66 tests d'autres fichiers tombaient au SETUP**, pas un seul
    dans le fichier fautif. En production uvicorn ne démarre l'application
    qu'une fois, donc rien n'aurait échoué là où on regarde.

    On vérifie la propriété là où elle est décidée — deux entrées successives
    dans `running()` rendent deux instances distinctes, sans lever — plutôt
    qu'en redémarrant l'application entière, ce qui buterait sur les clients
    httpx et le moteur Postgres construits pour le client de ce fichier.
    """
    from app.mcp_server import running

    async def _twice():
        seen = []
        for _ in range(2):
            async with running() as server:
                seen.append(id(server))
        return seen

    first, second = client.portal.call(_twice)

    assert first != second


# --- Le contrôle d'accès -----------------------------------------------------


def test_the_mcp_path_is_not_exempt_from_the_shared_key():
    """La décision qui compte le plus de ce fichier.

    `/health` et `/api/v1/health` sont exemptés parce qu'ils DOIVENT l'être —
    healthcheck Railway, et observabilité de la fermeture. `/mcp` n'a aucune
    de ces raisons : il sert de la donnée, il se protège comme le reste.
    """
    from app.middleware import EXEMPT_PATHS

    assert MCP_PATH not in EXEMPT_PATHS


def test_a_call_without_the_key_is_rejected_before_reaching_the_protocol():
    """401 du middleware, pas une erreur JSON-RPC : le contrôle est en amont.

    Le corps est celui de l'API, pas celui du protocole — un client MCP mal
    configuré doit lire la même chose qu'un `curl` mal configuré.

    L'application réelle n'est pas touchée : on monte une application jetable
    portant le même middleware. Reconfigurer le singleton global le laisserait
    modifié pour les fichiers suivants, et le diagnostic accuserait l'innocent.
    """
    from fastapi import FastAPI

    from app.middleware import SharedKeyMiddleware

    throwaway = FastAPI()

    @throwaway.post(MCP_PATH)
    async def _fake_mcp() -> dict:
        return {"jsonrpc": "2.0"}

    throwaway.add_middleware(
        SharedKeyMiddleware,
        expected_key="cle-de-test-du-socle",
        header_name=config.API_KEY_HEADER,
    )

    with TestClient(throwaway) as bare:
        response = bare.post(MCP_PATH, headers=MCP_HEADERS, json={})

    assert response.status_code == 401
    assert response.json()["error"] == "unauthorized"


# --- Le protocole ------------------------------------------------------------


def test_initialize_answers_with_a_protocol_version(client: TestClient):
    response = _rpc(
        client,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "tests", "version": "0"},
        },
    )

    assert response.status_code == 200
    assert "protocolVersion" in response.json()["result"]


def test_tools_list_exposes_health_and_the_ticker_family(client: TestClient):
    """Le compte est rigide à dessein, et il vient d'être mis à jour.

    Le socle l'avait fixé à un seul outil ; la PR des 20 familles ticker l'a
    fait tomber, ce qui est exactement le but — la liste ne grossit pas sans
    que quelqu'un la regarde. Elle passe donc de 1 à 21 en connaissance de
    cause. Elle a bougé sept fois : 1, puis 21, 24, 39 au périmètre complet,
    40 avec `/portfolio/history`, 41 avec `/portfolio/benchmark`, 42 avec
    `/portfolio/dca`, 43 avec `/ticker/{symbol}/halal`, 45 avec les deux
    outils watchlist, 46 avec `watchlist_calendar` et 49 avec les trois outils
    analystes (`ticker_estimate_revisions`, `ticker_growth_estimates`,
    `ticker_analyst_actions`), puis 51 avec `ticker_risk_metrics` et
    `portfolio_performance`, 52 avec `ticker_quality`, 57 avec les cinq
    outils de la macro étendue, 59 avec les deux outils énergie (EIA), et 60 avec `ticker_filing_alerts`. Le PUT qui pose la
    cible n'y est PAS, et le statut halal n'a même pas de PUT à exclure : sa
    saisie est un script local. Le périmètre reste en lecture seule, et c'est
    le test suivant qui le vérifie sur les noms.
    """
    tools = _rpc(client, "tools/list").json()["result"]["tools"]
    names = [t["name"] for t in tools]

    assert len(names) == 175  # + `markets_commodity_curve` (R171, lecture : relit la table de la courbe des echeances, n'ecrit rien), puis + `commodities_usgs_minerals` (R162, lecture : relit les tables des metaux de l'USGS, n'ecrit rien), puis + `commodities_faostat_production` (R154, lecture : relit le panel FAOSTAT de production, n'ecrit rien), puis + `commodities_fao_food_prices` (R152, lecture : relit les tables de l'indice FAO des prix alimentaires, n'ecrit rien), puis + `macro_climate_oni` (R151, lecture : relit les tables des indices El Nino de la NOAA, n'ecrit rien), puis + `macro_states_petroleum_gas` (R149-5d, lecture : relit un fichier versionne, la photo de 2021 du Factbook de la CIA, n'ecrit rien), puis + `macro_states_coal` (R149-5b, lecture : relit les tables des reserves de charbon de l'EIA, n'ecrit rien), puis + `macro_states_spending` (R149-3, lecture : relit les tables FMI des dépenses par fonction des États, n'écrit rien), puis + `macro_states_reserves` (R149-2, lecture : relit les tables FMI des réserves et de l'or des États, n'écrit rien), puis + `macro_states_fiscal` (R149-1, lecture : relit les tables FMI du budget et de la dette des États, n'écrit rien), puis `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `universe_returns` (R119-2, lecture : relit l'entrepôt de prix, n'écrit rien), puis `macro_eu_curve_detail` (R89-5c, lecture : calcule sur les séries BCE, n'écrit rien), puis `macro_us_series_detail` (R89-4b, lecture : calcule sur les séries FRED, n'écrit rien), puis `markets_offexchange_short_share` (R72-2b, lecture : relit le jeu du soir, n'écrit rien), puis `markets_commodity_detail` (R89-3b, lecture : calcule sur les contrats Yahoo et le classeur de la Banque mondiale, n'écrit rien), puis `markets_forex_detail` (R89-2d, lecture : calcule sur les fixings BCE, n'écrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `markets_industry_recessions` (R82-3, lecture : calcule sur les fichiers de French et USREC, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `markets_sector_detail` (R79), `portfolio_capital_gains` (29-1, lecture : calcule sur le carnet et les fixings BCE, n'écrit rien), puis `portfolio_dividends_by_country` (28-1, lecture : relit le carnet et les profils, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1, lecture), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `macro_primary_dealers` (R55-1, lecture : relaie la NY Fed, n'écrit rien), puis `markets_splits_calendar` (R57-1, lecture : relaie le calendrier de Yahoo, n'écrit rien), puis `macro_chokepoints` et `macro_port_traffic` (R60-1, lecture : relaient le FMI PortWatch, n'écrivent rien), puis `macro_us_revisions` (R61-1, lecture : relaie les millésimes FRED, n'écrit rien), puis `macro_fed_holdings` (R59-1, lecture : relaie la NY Fed, n'écrit rien), puis `macro_fomc_meetings` et `macro_fomc_documents` (R63-1, lecture : relaient le site de la Fed, n'écrivent rien), puis `goal_simulator` (R64-1, lecture : calcul pur sur des montants saisis, n'écrit rien), puis `markets_sessions` (F11-1, lecture : calcul local sur un calendrier publié, n'écrit rien), puis `markets_sector_performance` (F12-1, lecture : relaie les séries Yahoo déjà servies, n'écrit rien), puis `portfolio_dca_projection` (R50-2, lecture : calcule sur la série déjà servie par portfolio_risk, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `portfolio_halal_etf_costs` (R52-1, lecture : relaie les N-CSR de la SEC, n'écrit rien), puis `portfolio_missing_dividends` (26-3, lecture : relit le carnet et Yahoo, n'écrit rien), puis `portfolio_tax_sheet` (27-1, lecture : cite des textes et date des échéances, n'écrit rien), puis `macro_us_search` (R27-1, lecture : relaie la recherche FRED, n'écrit rien), puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien), puis `commodities_pink_sheet`, `commodities_pink_sheet_definitions` et `commodities_pink_sheet_series` (Parallele P14, lecture : relaient le classeur public de la Banque mondiale, n'ecrivent rien), puis `research_signals` et `research_signal` (Parallele P18, lecture : relaient le catalogue CC BY-4.0 des signaux de la litterature, n'ecrivent rien) -- **DIX-NEUVIEME compteur, et il passe par l'appel JSON-RPC `tools/list`, pas par `list_tools()`** : le croisement que CLAUDE.md recommande le PERD, la ou le balayage par valeur seul le trouve., puis `short_positions_intl` (Parallele, veille des positions vendeuses hors US, lecture : relaie les registres de la FCA et du Finanstilsynet, n'ecrit rien), puis `macro_geopolitical_risk` (R69-1, lecture : relaie les fichiers publics des auteurs, n'ecrit rien), puis `agenda` (R71, lecture : compose six calendriers déjà servis, n'écrit rien), puis `markets_french_industries` (R92, lecture : relaie une archive mensuelle de la bibliotheque de Kenneth French, n'ecrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien), puis `portfolio_close_check` (20-2, lecture : confronte les clôtures servies à TwelveData, n'écrit rien)
    assert "health" in names
    assert len([n for n in names if n.startswith("ticker_")]) == 57  # + `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien) — **NEUVIÈME compteur du dépôt, et `CLAUDE.md` en annonce huit** : celui-ci compte par PRÉFIXE de nom, donc ni le grep par valeur du total global ni le relevé par module ne le trouvent. Il est tombé après les cinq globaux ET après le compteur par module. + `ticker_equity_valuation` (R36-1, lecture), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien)
    assert all(t["description"] for t in tools), "un outil sans description est inutilisable"


# --- L'outil, et le contrat de relais ----------------------------------------


def test_the_health_tool_returns_the_same_body_as_the_rest_endpoint(
    client: TestClient,
):
    """La preuve que le transport ne transforme rien.

    Les deux corps sont comparés champ à champ, `timestamp` excepté — il
    change entre les deux appels, et c'est la seule différence tolérée.
    """
    through_mcp = _tool_payload(
        _rpc(client, "tools/call", {"name": "health", "arguments": {}})
    )
    through_rest = client.get("/api/v1/health", headers=_auth({})).json()

    assert through_mcp["http_status"] == 200
    body = dict(through_mcp["body"])
    body.pop("timestamp", None)
    expected = dict(through_rest)
    expected.pop("timestamp", None)
    assert body == expected


def test_the_relay_wraps_a_success_under_http_status_and_body(client: TestClient):
    """Contrat de sortie du §7.2 du rapport : le corps servi, intact."""
    payload = _relay(client, "/api/v1/health")

    assert payload["http_status"] == 200
    assert "sources" in payload["body"]
    assert "access_control" in payload["body"]


def test_the_relay_keeps_the_status_and_the_machine_label_of_an_error(
    client: TestClient,
):
    """L'interdit central : ne jamais traduire un code en prose.

    404 `out_of_coverage` est permanent — la SEC ne couvrira jamais un
    émetteur non-US. Un 503 est passager. Les aplatir en « pas de données »
    ferait retenter l'un et abandonner l'autre, exactement à l'envers.
    """
    payload = _relay(client, "/api/v1/ticker/AIXA.DE/filings")

    assert payload["http_status"] == 404
    assert payload["error"] == "out_of_coverage"
    assert payload["symbol"] == "AIXA.DE"
    assert payload["detail"]


def test_the_relay_distinguishes_the_second_404_label(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    """Deux étiquettes de 404 coexistent, et le relais ne les confond pas.

    `analyst-estimates` sur un titre qu'aucune source ne couvre rend
    `data_unavailable`, là où `filings` rend `out_of_coverage`. Même code,
    deux causes, deux étiquettes : c'est exactement ce qu'un agent doit
    pouvoir lire sans deviner.

    HORS RÉSEAU : hors US le plan ne nomme plus que yfinance (chantier
    analysts-yfinance), dont le fetch est remplacé ici par un refus de
    couverture. Le chemin FMP n'est pas appelé — le plan ne le nomme pas.
    """
    from app.exceptions import TickerNotFoundError

    async def _not_covered(symbol: str):
        raise TickerNotFoundError()

    monkeypatch.setattr(
        client.app.state.yfinance, "get_analyst_estimates", _not_covered
    )
    payload = _relay(client, "/api/v1/ticker/AIXA.DE/analyst-estimates")

    assert payload["http_status"] == 404
    assert payload["error"] == "data_unavailable"
    assert set(payload) == {"http_status", "error", "detail", "symbol"}


def test_the_internal_call_presents_the_shared_key(client: TestClient):
    """L'appel de boucle s'authentifie comme n'importe quel appelant.

    Il retraverse `SharedKeyMiddleware` — c'est le prix, et l'intérêt, de
    passer par la pile complète plutôt que par la fonction de route.

    **Ce test lit la source, et il faut savoir pourquoi.** En local aucune clé
    n'est configurée, donc le middleware est inerte : un appel qui réussit ne
    prouverait rien. Configurer une clé sur l'application réelle la laisserait
    modifiée pour les fichiers suivants. La preuve de bout en bout appartient
    donc à la vérification prod, par `curl`, où une clé est bel et bien posée.
    """
    import inspect

    import app.mcp_server as module

    source = inspect.getsource(module.relay_get)
    assert "config.API_KEY_HEADER" in source
    assert "config.API_SHARED_KEY" in source


def test_the_loop_reaches_the_route_and_not_the_middleware_wall(
    client: TestClient,
):
    """Le corps rendu vient bien de la ROUTE, pas d'un rejet en amont.

    Un 404 étiqueté ne peut sortir que du handler applicatif ; un 401 sortirait
    du middleware. C'est ce qui distingue « la boucle traverse la pile » de
    « la boucle se cogne à la porte ».
    """
    payload = _relay(client, "/api/v1/ticker/AIXA.DE/governance")

    assert payload["http_status"] == 404
    assert payload["error"] == "out_of_coverage"
