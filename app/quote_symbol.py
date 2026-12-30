"""La fiche d'une ligne détenue sous sa forme portefeuille (D51).

Mesuré le 2026-11-27 : `/ticker/AIXA/profile` rendait 404 sur une position
détenue pendant que `AIXA.DE` répondait, et le rail « POSITIONS » du front mène
à `AIXA`. Les lectures de marché suivent ici la table de `ticker_mapping`, en un
seul endroit et sans aucune règle de suffixe devinée. La réponse nomme le
symbole lu (`symbol`).

Ce qui est RANGÉ sous la forme détenue n'est pas traduit, ni les documents
SEC/FINRA, qui ne sont pas des lectures de marché.

Toute route `/ticker/{symbol}/…` figure dans UNE des deux listes : un test
l'exige, pour qu'une route neuve choisisse au lieu d'hériter.
"""

from __future__ import annotations

from typing import Any

from app.services.ticker_mapping import resolve_quote_ticker

_PREFIX = "/api/v1/ticker/"

MARKET_FAMILIES = frozenset({
    "also-viewed", "analyst-actions", "analyst-estimates",
    "analyst-grades", "calendar-dates", "cost-of-capital", "dcf",
    "dividends-splits", "earnings-calendar", "earnings-surprises",
    "equity-valuation", "event-study", "fundamentals", "fundamentals/long",
    "fundamentals/quarters", "fundamentals/ttm", "growth-estimates", "holders",
    "implied-volatility", "industry-reference", "intraday-volatility", "news", "ohlcv", "peers",
    "price-target", "profile", "quality", "quote", "ratios", "recommendations",
    "relative-valuation", "risk-metrics", "shareholder-returns", "tear-sheet",
    "technicals", "valuation-bands", "volatility", "volatility-cones",
    # `shariah-ratios` (3-1b) : états, clôtures et nombres d'actions Yahoo, une
    # lecture de marché comme `fundamentals` ; `AIXA` n'y a aucune ligne.
    "shariah-ratios",
    # `fundamentals/as-of` (R121-1) : les companyfacts de `fundamentals/long`
    # et `fundamentals/quarters`, filtrés à une date ; même classement qu'eux.
    "fundamentals/as-of",
})

HELD_FORM_FAMILIES = frozenset({
    # Rangé en base sous le symbole saisi ou suivi.
    "estimate-revisions", "fails-to-deliver", "halal", "islamic-funds",
    "presented-statements", "revenue-segments", "tenk-sections",
    # `esef-filings` (R91) : un rapport annuel DÉPOSÉ par l'émetteur, donc
    # une forme détenue, au même titre que `filings` et `governance`. Et le
    # choix se fait sur la DONNÉE : la route part du symbole SAISI pour aller
    # chercher son ISIN dans `universe`, donc traduire `AIXA` en `AIXA.DE`
    # ferait chercher une ligne qui n'existe pas sous ce nom.
    "esef-filings",
    # Documents SEC / FINRA, certains avec un bloc rangé en base.
    "comment-letters", "earnings-documents", "filing-alerts", "filings",
    "filings/search", "governance", "insiders", "off-exchange",
    "ownership-filings", "short-interest",
    # `short-volume` (Parallèle P7) rejoint ses deux voisines FINRA, et le
    # choix se fait sur la DONNÉE, pas sur le fournisseur : traduire
    # `AIXA` en `AIXA.DE` amènerait un suffixe de place à une gate qui
    # n'accepte que `^[A-Z]{1,5}$`, donc un 404 au lieu d'un 404 — mais
    # sous un symbole que l'appelant n'a pas demandé. FINRA ne couvre de
    # toute façon que les États-Unis : il n'y a aucune cotation étrangère
    # à aller chercher.
    "short-volume",
})


def rewrite_path(path: str) -> str:
    """Le chemin à servir : le symbole de cotation sur les lectures de marché."""
    if not path.startswith(_PREFIX):
        return path
    symbol, _, family = path[len(_PREFIX):].partition("/")
    if family not in MARKET_FAMILIES:
        return path
    quoted = resolve_quote_ticker(symbol)
    if quoted == symbol:
        return path
    return f"{_PREFIX}{quoted}/{family}"


class QuoteSymbolMiddleware:
    """ASGI : réécrit le chemin avant le routage, rien d'autre."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            path = rewrite_path(scope["path"])
            if path != scope["path"]:
                scope = dict(scope, path=path, raw_path=path.encode())
        await self.app(scope, receive, send)
