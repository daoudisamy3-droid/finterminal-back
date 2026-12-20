"""Outil MCP multi-tickers — un outil ticker appliqué à plusieurs symboles.

Lot 4 du bloc « équipe du fonds ». La Phase 0 (`docs/phase0/equipe-fonds.md`
§2) a tranché la forme : ce n'est pas « un outil multi-tickers » mais **un
plafond de titres PAR OUTIL, dérivé de la mesure**. Le plafond MCP borne une
RÉPONSE, pas un endpoint : dix titres pèsent dix fois un titre.

Un seul outil paramétré par le nom de l'outil ticker, et pas un jumeau
`*_batch` par famille. L'argument de `mcp_tools_ticker` contre l'outil
paramétré (« il ne peut pas décrire honnêtement sa sortie ») ne mord pas ici :
chaque élément de `results` est la réponse INCHANGÉE de l'outil nommé, et sa
description reste celle qu'il faut lire. Doubler 33 outils doublerait 34
descriptions, et la recopie diverge.
"""

# PAS de `from __future__ import annotations` : `mcp` inspecte la signature de
# l'outil et ferait `issubclass` sur une chaîne. Même raison qu'en tête
# d'`app/mcp_server.py`.

import json
from typing import Any, Awaitable, Callable

import httpx
from mcp.server.fastmcp import FastMCP

from app.mcp_server import PAYLOAD_LIMIT_BYTES

# Pire réponse servie pour UN titre, en octets, outil par outil. Mesuré le
# 2026-10-25 sur l'API de production, panel de dix titres dont deux hors US
# (`docs/phase0/equipe-fonds-mesures.json`, `batch.detail`). Recopié ici et
# confronté au JSON par un test : un plafond dérivé d'un chiffre qui a dérivé
# laisserait passer ce qu'il devait arrêter. `ticker_filings_search` n'a pas
# été mesuré : il exige un terme de recherche.
WORST_BYTES_ONE_SYMBOL: dict[str, int] = {
    "ticker_ohlcv": 2054933,
    "ticker_filings": 166834,
    "ticker_insiders": 111102,
    "ticker_fundamentals_long": 81008,
    "ticker_quality": 74518,
    "ticker_implied_volatility": 62674,
    "ticker_fundamentals": 34521,
    "ticker_dcf": 37562,
    "ticker_estimate_revisions": 34624,
    "ticker_analyst_actions": 40347,
    "ticker_shareholder_returns": 31712,
    "ticker_valuation_bands": 28649,
    "ticker_risk_metrics": 25632,
    "ticker_short_interest": 21946,
    "ticker_ownership_filings": 17289,
    "ticker_news": 13826,
    "ticker_cost_of_capital": 9804,
    "ticker_peers": 10199,
    "ticker_governance": 8110,
    "ticker_filing_alerts": 7386,
    "ticker_volatility_cones": 7211,
    "ticker_profile": 6808,
    "ticker_dividends_splits": 5483,
    "ticker_relative_valuation": 4124,
    "ticker_holders": 4171,
    "ticker_earnings_surprises": 2769,
    "ticker_calendar_dates": 2000,
    "ticker_volatility": 1290,
    "ticker_analyst_estimates": 1222,
    "ticker_growth_estimates": 809,
    "ticker_earnings_calendar": 567,
    "ticker_ratios": 495,
    "ticker_quote": 453,
    "ticker_recommendations": 372,
    "ticker_halal_status": 300,
    "ticker_price_target": 212,
    "ticker_analyst_grades": 72,
}

# Pire cas AUX PARAMÈTRES PAR DÉFAUT écrit dans la description de l'outil
# lui-même, en Ko, quand il dépasse celui du panel. Le panel de dix titres n'a
# pas vu les plus longs historiques : sur ces trois outils, prendre le seul
# chiffre de la Phase 0 aurait annoncé 2, 6 et 7 titres là où le dépôt sait
# déjà que 1, 3 et 5 tiennent. Un test vérifie que chaque chiffre est encore
# écrit dans la description d'où il vient.
WORST_KB_DOCUMENTED: dict[str, int] = {
    "ticker_quality": 169,  # « jusqu'à 169 Ko sur les plus longs historiques »
    "ticker_shareholder_returns": 54,  # « maximum mesuré 54 Ko sur 34 exercices »
    # D228 ajoute le multiple sur douze mois : +1 572 octets mesurés sur GOOGL,
    # aux 39 Ko du maximum. Plafond de lot ramené de 5 à 4 titres.
    "ticker_valuation_bands": 41,  # « jusqu'à 41 Ko »
    # R16-1b ajoute `block_changes` : borne haute calculée, 20 lignes à leurs
    # champs les plus longs, +8 581 octets au format servi → 25 870 contre les
    # 17 289 du panel. Plafond de lot ramené de 10 à 7 titres.
    "ticker_ownership_filings": 26,  # « jusqu'à 26 Ko »
    # D89 sert 22 rubriques 8-K au lieu de 6 : 33 225 octets au défaut sur 34
    # émetteurs (`docs/phase0/rubriques-8k.md`) contre les 7 386 du panel.
    "ticker_filing_alerts": 33,  # « 33 Ko aux paramètres par défaut »
    # R42-1a ajoute la politique de trading, le calendrier 402(x) et la
    # composition des pairs : 2 023 octets au pire du panel R42-0 (TMDX), mais
    # borne haute calculée à 18 120 (20 lignes aux champs les plus longs, pairs
    # à 2 000 caractères de 3 octets) → 26 230 contre les 8 110 du panel.
    # R43-1 ajoute `meeting_votes` : 3 023 octets au pire du panel R43-0 (DIS),
    # borne calculée 24 526 (25 résultats et 3 fréquences aux libellés les plus
    # longs, caractères de 3 octets, `test_the_block_upper_bound`). Et les
    # ≈ 5 Ko de `proxy_contests` (R42-1c), annoncés dans la description mais
    # jamais ajoutés ici : 26 + 5 + 24 = 55. Plafond de lot ramené de 7 à 3.
    "ticker_governance": 55,  # « jusqu'à 55 Ko »
}

# Le pire cas est celui d'un panel de DIX titres. Au-delà, le plafond serait
# une extrapolation : `ticker_analyst_grades` « tiendrait » 2 844 titres sur
# un pire cas vu dix fois. Dix est ce que la mesure garantit, pas plus.
MEASURED_PANEL_SIZE = 10


def worst_bytes(tool: str) -> int:
    """Le plus lourd des pires cas connus pour un titre : panel ou description."""
    return max(WORST_BYTES_ONE_SYMBOL[tool], WORST_KB_DOCUMENTED.get(tool, 0) * 1024)


def max_symbols(tool: str) -> int:
    """Titres qui tiennent sous le plafond MCP au pire cas connu, borné à 10."""
    return min(PAYLOAD_LIMIT_BYTES // worst_bytes(tool), MEASURED_PANEL_SIZE)


# Un outil qui ne tient pas DEUX titres n'a rien à faire dans un lot : l'appeler
# directement coûte autant et ne mélange pas son refus à celui des autres.
BATCHABLE: dict[str, int] = {
    tool: max_symbols(tool)
    for tool in WORST_BYTES_ONE_SYMBOL
    if max_symbols(tool) >= 2
}

ToolFn = Callable[..., Awaitable[dict[str, Any]]]


def _parse_symbols(symbols: str) -> list[str]:
    """Liste ordonnée, sans doublon ni vide. La casse n'est pas touchée :
    c'est l'API qui résout un symbole, pas le transport."""
    seen: list[str] = []
    for raw in symbols.split(","):
        symbol = raw.strip()
        if symbol and symbol not in seen:
            seen.append(symbol)
    return seen


async def run_batch(tool: str, symbols: str, tools: dict[str, ToolFn]) -> dict[str, Any]:
    """Appelle `tool` sur chaque symbole, l'un après l'autre, et rend tout.

    Trois refus, tous AVANT le premier appel et tous nommés : outil hors de la
    liste mesurée, aucun symbole, trop de symboles. On ne tronque jamais la
    liste à son plafond — l'agent croirait tenir les dix titres demandés.
    """
    if tool not in BATCHABLE:
        reason = (
            f"`{tool}` ne tient que {max_symbols(tool)} titre(s) sous le "
            "plafond au pire cas connu : l'appeler directement, un titre à la "
            "fois."
            if tool in WORST_BYTES_ONE_SYMBOL
            else f"`{tool}` n'est pas un outil ticker dont le poids par titre "
            "est mesuré."
        )
        return {
            "http_status": 422,
            "error": "tool_not_batchable",
            "tool": tool,
            "detail": reason,
            "batchable": BATCHABLE,
        }

    wanted = _parse_symbols(symbols)
    if not wanted:
        return {
            "http_status": 422,
            "error": "no_symbols",
            "detail": "`symbols` attend une liste séparée par des virgules.",
        }
    limit = BATCHABLE[tool]
    if len(wanted) > limit:
        return {
            "http_status": 422,
            "error": "too_many_symbols",
            "tool": tool,
            "requested": len(wanted),
            "max_symbols": limit,
            "detail": (
                f"`{tool}` tient {limit} titre(s) sous le plafond de "
                f"{PAYLOAD_LIMIT_BYTES} octets au pire cas mesuré. Découper la "
                "liste : rien n'a été appelé."
            ),
        }

    fn = tools[tool]
    results: list[dict[str, Any]] = []
    statuses: dict[str, int] = {}
    # SÉQUENTIEL, comme la mesure : le comité de la Phase 0 a été chronométré
    # appel après appel (46,7 s à chaud pour 370 appels). Un parallélisme
    # changerait la pression sur les quotas amont, et elle n'est pas mesurée.
    for symbol in wanted:
        try:
            response = await fn(symbol=symbol)
        except httpx.HTTPError as exc:
            # Un titre qui expire ne doit pas effacer les neuf autres. L'échec
            # est DIT, avec son type : ce n'est ni un 200 vide ni un silence.
            response = {
                "error": "relay_failed",
                "detail": f"{type(exc).__name__}: {exc}",
            }
        key = str(response.get("http_status", "relay_failed"))
        statuses[key] = statuses.get(key, 0) + 1
        results.append({"symbol": symbol, "response": response})

    payload = {
        "tool": tool,
        "count": len(results),
        "max_symbols": limit,
        "http_statuses": statuses,
        "results": results,
    }
    size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    if size > PAYLOAD_LIMIT_BYTES:
        # Le pire cas mesuré n'est pas une borne absolue : un titre plus lourd
        # que les dix du panel peut passer au-dessus. Refus entier, comme
        # `too_large` — un sous-ensemble ressemblerait à la réponse complète.
        return {
            "error": "payload_too_large",
            "tool": tool,
            "bytes": size,
            "limit": PAYLOAD_LIMIT_BYTES,
            "http_statuses": statuses,
            "detail": (
                f"Les {len(results)} réponses pèsent {size} octets ensemble, "
                f"au-dessus du plafond de {PAYLOAD_LIMIT_BYTES}. Rien n'est "
                "transporté ni tronqué. Réduire avec moins de symboles."
            ),
        }
    return payload


def register(server: FastMCP, ticker_tools: dict[str, ToolFn]) -> None:
    """Enregistre `tickers_batch` sur les outils ticker déjà enregistrés."""

    @server.tool()
    async def tickers_batch(tool: str, symbols: str) -> dict[str, Any]:
        """Un outil ticker sur plusieurs symboles, en un appel — plafond PAR OUTIL.

        `tool` : le nom d'un outil `ticker_*` (ex. `ticker_quote`). `symbols` :
        symboles séparés par des virgules (`"MPWR,KEX,AIXA.DE"`), doublons
        retirés. Chaque élément de `results` est la réponse INCHANGÉE de cet
        outil pour ce symbole, `http_status` compris : lire SA description
        pour le contrat (forme selon la source, 404 hors US, `data` vide sur
        un symbole inexistant). `http_statuses` compte les statuts, pour voir
        d'un coup d'œil combien de titres ont réellement répondu.

        PARAMÈTRES PAR DÉFAUT de l'outil, toujours : pour une période, un
        horizon ou une échéance, appeler l'outil titre par titre.

        PLAFOND DE TITRES, dérivé du pire poids d'UN titre — mesuré le
        2026-10-25 en production sur 10 titres, ou écrit dans la description
        de l'outil s'il est plus lourd — et borné à 10 :
        10 pour 20 outils (quote, ratios, profile, peers, news, holders…) ;
        9 `ticker_short_interest` ; 7 `ticker_risk_metrics`,
        `ticker_ownership_filings` ; 6 `ticker_filing_alerts` ; 5
        `ticker_valuation_bands`, `ticker_fundamentals`, `ticker_dcf`,
        `ticker_estimate_revisions`, `ticker_analyst_actions` ; 3
        `ticker_shareholder_returns`, `ticker_implied_volatility`,
        `ticker_governance` ; 2
        `ticker_fundamentals_long`. Au-delà -> 422 `too_many_symbols`, rien
        n'est appelé : la liste n'est jamais coupée en silence.

        REFUSÉS -> 422 `tool_not_batchable` : `ticker_ohlcv` (aucun titre ne
        tient au défaut), `ticker_filings`, `ticker_insiders` et
        `ticker_quality` (un seul — jusqu'à 169 Ko au défaut),
        `ticker_filings_search` (exige un terme). Le refus liste les outils
        acceptés et leur plafond.

        Les titres sont appelés L'UN APRÈS L'AUTRE : le temps est la somme des
        appels, et à froid `ticker_relative_valuation` ou
        `ticker_implied_volatility` coûtent plusieurs secondes par titre. Un
        ensemble qui dépasserait malgré tout le plafond est refusé en entier
        (`payload_too_large`), jamais tronqué.
        """
        return await run_batch(tool, symbols, ticker_tools)
