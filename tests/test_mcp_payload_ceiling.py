"""Plafond d'octets du transport MCP : on REFUSE, on ne tronque pas.

Aucun outil n'est ajouté par cette PR. Elle pose le garde-fou avant les
familles lourdes, pour que celles-ci arrivent déjà bornées.

Le fait qui l'impose, mesuré le 2026-08-20 sur les 24 familles ticker :

    ohlcv           EOG   1 766 445 octets   (~500 000 tokens estimés)
    filings         AAPL    164 361 octets   (~47 000)
    filings/search  RIO      67 437 octets   (~19 000)
    …les 21 autres tiennent ENSEMBLE sous 250 Ko

La conclusion ne dépend pas du ratio d'estimation retenu : même au plus
optimiste — 5 caractères par token — `ohlcv` sur EOG pèse plus de 350 000
tokens, au-delà de tout contexte utile.

**Le plafond borne une RÉPONSE, pas un endpoint**, et c'est la mesure du
2026-08-21 qui l'impose. `/filings` varie de trois ordres de grandeur selon
le déposant :

    filings  XOM       6 049 octets      (holding neuve, 28 dépôts)
    filings  AAPL    164 361
    filings  WFC     187 471
    filings  BAC   1 780 938
    filings  JPM   4 568 807             <- pire cas du dépôt, 2,6x l'ohlcv d'EOG

À 200 Ko, AAPL et WFC passent, JPM et BAC sont refusés. Interdire l'endpoint
aurait privé l'agent des 80 % de déposants où il tient largement.

**Pourquoi refuser plutôt que tronquer.** `CLAUDE.md` pose la règle : « ce qui
tronque ne doit jamais se trouver entre la mesure et sa lecture ». Une série
OHLCV coupée ressemble trait pour trait à une série complète — l'agent la
lirait comme telle, calculerait dessus, et rien dans le payload ne le
détromperait. C'est le faux vert que le dépôt proscrit partout ailleurs.

**Pourquoi `http_status` reste 200 dans le refus.** L'API a bel et bien
répondu, et bien répondu. Le masquer laisserait croire à une panne. Ce n'est
pas l'API qui échoue, c'est nous qui refusons de transporter — les deux
méritent d'être dits.
"""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.mcp_server import PAYLOAD_LIMIT_BYTES, relay_get, too_large


# --- Le seuil ----------------------------------------------------------------


def test_the_ceiling_is_two_hundred_kilobytes():
    """Arbitrage rendu, et le nombre exact vaut d'être verrouillé.

    Ce qu'il laisse VRAIMENT passer, mesuré : `filings` sur AAPL (164 Ko,
    ~47 000 tokens estimés) et sur WFC (187 Ko). Le rapport de Phase 0
    annonçait que 200 Ko bloquerait `filings` et `filings/search` — c'était
    faux, les deux sont sous le seuil sur la plupart des déposants. Ce que le
    plafond arrête réellement : `ohlcv` en `period=max`, et `filings` chez les
    gros déposants (JPM 4,5 Mo, BAC 1,8 Mo).
    """
    assert PAYLOAD_LIMIT_BYTES == 204_800


@pytest.mark.parametrize("size", [0, 1, PAYLOAD_LIMIT_BYTES - 1, PAYLOAD_LIMIT_BYTES])
def test_anything_up_to_the_limit_passes(size: int):
    """La borne est INCLUSIVE : pile au plafond, ça passe.

    Un `<` au lieu d'un `<=` refuserait une réponse d'exactement 200 Ko, ce
    que personne n'attend en lisant « plafond de 200 Ko ».
    """
    assert too_large("/api/v1/ticker/AAPL/quote", size) is None


def test_one_byte_over_the_limit_is_refused():
    refusal = too_large("/api/v1/ticker/EOG/ohlcv", PAYLOAD_LIMIT_BYTES + 1)

    assert refusal is not None
    assert refusal["error"] == "payload_too_large"


# --- La forme du refus -------------------------------------------------------


def test_the_refusal_names_the_real_size_and_the_limit():
    """Un agent doit pouvoir décider quoi faire, donc connaître l'écart.

    « Trop gros » sans chiffre ne dit pas s'il faut viser un mois ou un jour.
    """
    refusal = too_large("/api/v1/ticker/EOG/ohlcv", 1_766_445, "period=1y")

    assert refusal["bytes"] == 1_766_445
    assert refusal["limit"] == 204_800
    assert refusal["path"] == "/api/v1/ticker/EOG/ohlcv"


def test_the_refusal_keeps_the_http_status_the_api_actually_returned():
    """200, parce que l'API a répondu — le refus est le nôtre, pas le sien.

    Rendre 413 ou 500 ferait chercher une panne côté serveur là où il n'y en
    a aucune.
    """
    refusal = too_large("/api/v1/ticker/EOG/ohlcv", 1_766_445)

    assert refusal["http_status"] == 200


def test_the_refusal_carries_no_fragment_of_the_body():
    """L'interdit central : aucun extrait, aucun échantillon, aucun aperçu.

    Un extrait serait indiscernable d'une réponse complète une fois lu par un
    agent. Le refus ne transporte donc QUE des métadonnées.
    """
    refusal = too_large("/api/v1/ticker/EOG/ohlcv", 1_766_445)

    assert "body" not in refusal
    assert "data" not in refusal
    assert set(refusal) == {"http_status", "error", "bytes", "limit", "path", "detail"}


def test_the_hint_names_the_parameter_that_narrows_the_answer():
    refusal = too_large("/api/v1/ticker/EOG/ohlcv", 1_766_445, "period=1y")

    assert "period=1y" in refusal["detail"]


def test_without_a_narrowing_parameter_the_hint_says_so():
    """`/filings` n'a AUCUN paramètre de bornage, et c'est un arbitrage v1.

    Il sert l'index `submissions` brut, sans `form` ni `limit` : côté back,
    rien n'est ajouté en v1, `filings/search` fait le travail. Suggérer un
    paramètre inexistant enverrait l'agent dans le mur.

    Taille réelle sur JPM, mesurée le 2026-08-21 : **4 568 807 octets**.
    """
    refusal = too_large("/api/v1/ticker/JPM/filings", 4_568_807)

    assert "n'a pas de paramètre de bornage" in refusal["detail"]
    assert "period" not in refusal["detail"]


def test_the_ceiling_bounds_a_response_and_not_an_endpoint():
    """Mesuré : `/filings` va de 6 Ko (XOM) à 4,5 Mo (JPM).

    Le même endpoint passe ou ne passe pas selon le déposant. Un plafond qui
    raisonnerait par endpoint priverait l'agent des déposants où la réponse
    tient largement.
    """
    assert too_large("/api/v1/ticker/XOM/filings", 6_049) is None
    assert too_large("/api/v1/ticker/AAPL/filings", 164_361) is None
    assert too_large("/api/v1/ticker/WFC/filings", 187_471) is None
    assert too_large("/api/v1/ticker/BAC/filings", 1_780_938) is not None
    assert too_large("/api/v1/ticker/JPM/filings", 4_568_807) is not None


def test_the_detail_says_the_answer_was_not_truncated():
    """Le mot doit être dans le payload, pas seulement dans le code.

    Un agent qui reçoit un refus doit savoir qu'il n'a rien reçu du tout —
    pas un début de réponse.
    """
    refusal = too_large("/api/v1/ticker/EOG/ohlcv", 1_766_445)

    assert "NON tronquée" in refusal["detail"]


# --- De bout en bout, hors réseau --------------------------------------------


def _app_serving(size: int) -> FastAPI:
    """Application jetable qui sert exactement `size` octets sur /gros."""
    app = FastAPI()
    filler = "x" * max(0, size - len('{"d":""}'))

    @app.get("/gros")
    async def gros() -> Any:
        from starlette.responses import Response

        return Response(
            content='{"d":"' + filler + '"}', media_type="application/json"
        )

    return app


def test_a_small_answer_goes_through_untouched():
    """Non-régression : le plafond ne doit rien changer au cas nominal."""
    import asyncio

    app = _app_serving(1_000)
    payload = asyncio.run(relay_get("/gros", app=app))

    assert payload["http_status"] == 200
    assert payload["body"]["d"].startswith("xxx")


def test_a_large_answer_is_refused_by_the_relay():
    """Le chemin réel : mesuré sur les octets SERVIS, avant désérialisation.

    Compter après coup — lignes, longueur du JSON réencodé — mesurerait autre
    chose que ce qui traverse réellement.
    """
    import asyncio

    size = PAYLOAD_LIMIT_BYTES + 5_000
    app = _app_serving(size)
    payload = asyncio.run(relay_get("/gros", app=app, narrow_with="period=1y"))

    assert payload["error"] == "payload_too_large"
    assert payload["bytes"] == size
    assert "body" not in payload


def test_the_relay_measures_the_bytes_served_not_a_re_encoding():
    """L'octet compté est celui qui est sorti du serveur.

    Un JSON réencodé par `json.dumps` change de taille — espaces, ordre des
    clés, échappement Unicode — et le plafond mordrait à un endroit qui ne
    correspond à rien de mesurable de l'extérieur.
    """
    import asyncio

    size = PAYLOAD_LIMIT_BYTES + 1
    payload = asyncio.run(relay_get("/gros", app=_app_serving(size)))

    assert payload["bytes"] == size


# --- Le piège du module ------------------------------------------------------


def test_the_mcp_module_still_has_no_future_annotations_import():
    """Une documentation s'ignore ; un test qui tombe, non.

    `from __future__ import annotations` transforme les annotations en
    chaînes, et `mcp` fait `issubclass(param.annotation, Context)` pour
    construire le schéma d'un outil : `TypeError` **à l'import du module**,
    donc l'application ne démarre plus du tout. Le piège est silencieux à
    l'écriture et fatal au boot — et la ligne est exactement ce qu'on ajoute
    « pour la cohérence » avec le reste du dépôt.
    """
    import inspect

    import app.mcp_server as module

    source = inspect.getsource(module)
    statements = [line.strip() for line in source.splitlines()]

    # Sur les LIGNES, pas sur le texte : le commentaire qui explique le piège
    # cite la phrase, et un `in source` nu se déclencherait sur lui.
    assert "from __future__ import annotations" not in statements
    # Et la raison est écrite SUR PLACE, pas seulement dans une PR.
    assert "issubclass" in source
