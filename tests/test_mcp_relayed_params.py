"""D156 : chaque paramètre qu'un outil MCP relaie doit exister sur sa route.

FastAPI ignore un paramètre de requête inconnu, sans erreur : `ticker_short_volume`
envoyait `days` à une route qui lit `sessions`, et servait 30 séances à qui en
demandait 5. Ici chaque outil est appelé avec tous ses arguments, le relais est
remplacé par un enregistreur, et les clés envoyées sont confrontées à la route.
"""
import asyncio
import re
from urllib.parse import parse_qs

import pytest
from fastapi.dependencies.utils import get_flat_dependant
from fastapi.routing import APIRoute

from app import mcp_server, mcp_tools_data, mcp_tools_ticker
from app.main import app

_SAMPLES = {"string": "AAPL", "integer": 7, "number": 1.5, "boolean": True, "object": {}}


def _sample(schema: dict):
    if "enum" in schema:
        return schema["enum"][0]
    if "anyOf" in schema:
        return _sample(next(s for s in schema["anyOf"] if s.get("type") != "null"))
    if schema.get("type") == "array":
        return [_sample(schema.get("items", {}))]
    if pattern := schema.get("pattern"):
        # Deux corrections du MEME defaut se sont croisees : #1451 (main) lisait
        # l'ORTHOGRAPHE du motif (`"A-Za-z0-9" in pattern`), #1459 (ici) confronte
        # l'echantillon au motif lui-meme. On garde la seconde : elle couvre le cas
        # de #1451 sans le nommer, et un motif neuf n'aura pas besoin d'une branche.
        # Mesure du 2026-12-28 : `macro_world_bank_country.code` (motif de 2 a 3
        # caracteres) recevait « 2026-01-02 » et la CI de #1453 sortait rouge.
        # `re.search` et non `fullmatch` : JSON Schema et Pydantic valident `pattern`
        # en recherche partielle, le test doit donc juger comme la route juge.
        # « FRA » : code pays ISO3 de `macro_states_fiscal` (R149-1), en dernier
        # pour ne changer l'echantillon d'aucun motif plus ancien. « 2026-01 » :
        # le mois `AAAA-MM` de `commodities_fao_food_prices.since` (R152), que
        # « 2026-01-02 » ne passe pas (motif ancre par `$`), en dernier pour la
        # meme raison.
        for echantillon in ("port1", "2026-01-02", "US", "FRA", "2026-01"):
            if re.search(pattern, echantillon):
                return echantillon
        raise AssertionError(
            f"aucun echantillon du test n'est accepte par le motif {pattern!r} : "
            "en ajouter un plutot que laisser le test echouer sur un StopIteration"
        )
    if (minimum := schema.get("minimum")) is not None:
        return minimum
    sample = _SAMPLES[schema.get("type", "string")]
    if length := schema.get("maxLength"):
        return sample[:length]
    return sample


def _query_params(path: str) -> set[str]:
    for route in app.routes:
        if isinstance(route, APIRoute) and "GET" in route.methods and route.path_regex.match(path):
            return {p.alias for p in get_flat_dependant(route.dependant).query_params}
    raise AssertionError(f"aucune route GET pour {path}")


@pytest.fixture
def relayed(monkeypatch):
    calls: list[tuple[str, dict]] = []

    async def record(path, params=None, narrow_with=None, app=None):
        calls.append((path, params or {}))
        return {"http_status": 200, "body": {}}

    for module in (mcp_server, mcp_tools_data, mcp_tools_ticker):
        monkeypatch.setattr(module, "relay_get", record)
    return calls


def test_chaque_parametre_relaye_existe_sur_sa_route(relayed):
    server = mcp_server.build_server()
    tools = asyncio.run(server.list_tools())
    unknown, silent = [], []
    for tool in tools:
        properties = tool.inputSchema.get("properties", {})
        required = tool.inputSchema.get("required", [])
        before = len(relayed)
        # Les seuls obligatoires d'abord (les défauts relayés), puis tout.
        for names in (required, list(properties)):
            start = len(relayed)
            asyncio.run(server.call_tool(tool.name, {n: _sample(properties[n]) for n in names}))
            for path, params in relayed[start:]:
                path, _, query = path.partition("?")  # certains outils l'écrivent à la main
                extra = (set(params) | set(parse_qs(query))) - _query_params(path)
                if extra:
                    unknown.append((tool.name, path, sorted(extra)))
        if len(relayed) == before:
            silent.append(tool.name)
    assert not unknown, unknown
    # Un outil qui ne relaie rien échappe à ce contrôle : il se nomme ici.
    # `tickers_batch` ne relaie rien lui-même : il rappelle les outils ci-dessus
    # avec le seul `symbol`, et refuse l'outil factice qu'on lui passe ici.
    assert silent == ["tickers_batch"], silent
