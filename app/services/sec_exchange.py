"""La place de cotation déclarée à la SEC, sur chaque cotation US de `/search` (R30-1b).

`/search` ne lit que Yahoo. La Phase 0 (`docs/phase0/place-cotation-sec.md`)
a comparé ses cotations US à la table de la SEC : **23 places sur 23 en
accord** (C1), mais **4 lignes que la SEC ne porte pas** (C2 : `AIXXF`,
`AIIXY`, `KOKSF`, l'ETF `ASMG`). Ces lignes existent : la table de la SEC
n'est pas une autorité d'existence, elle dit « cet émetteur dépose à la SEC ».
Une ligne absente garde donc sa place dans la réponse, `sec_exchange: null` et
`not_in_sec_ticker_table`.

UN SEUL FICHIER pour toutes les recherches : `company_tickers_exchange.json`,
**522 Ko, 10 400 lignes, un ticker par ligne** (R30-1a, §5), contre jusqu'à
4 appels `submissions` par recherche (C4). Caché un jour, comme
`company_tickers.json`.

Le libellé se sert TEL QUE LA SEC L'ÉCRIT (`NYSE`, `Nasdaq`, `OTC`, `CBOE`,
`TXSE`) : aucune correspondance n'est appliquée, donc aucune n'est à
compléter pour `CBOE` (44 lignes) et `TXSE` (14). La table porte une place par
ticker, celle que l'émetteur déclare : une société cotée sur deux places n'en
montre qu'une (Energy Transfer, `ET`, y est `TXSE`). **157 lignes portent
`exchange: null`** : `null` et `exchange_not_reported`, jamais un défaut.
"""

from __future__ import annotations

from typing import Any

from app.cache import Cache

SOURCE = "sec_company_tickers_exchange"
URL = "https://www.sec.gov/files/company_tickers_exchange.json"
CACHE_KEY = Cache.build_key("edgar", "ticker_exchange")

_FIELDS = ("ticker", "exchange")


def parse_table(raw: Any) -> dict[str, str | None]:
    """`{"fields": [...], "data": [[...], ...]}` → `{ticker: place ou None}`.

    Les colonnes se lisent par leur NOM dans `fields`, jamais par leur rang.
    Une forme inattendue lève `ValueError` : une table devinée servirait des
    places fausses avec l'autorité de la SEC.
    """
    if not isinstance(raw, dict):
        raise ValueError("company_tickers_exchange : objet attendu")
    fields = raw.get("fields")
    rows = raw.get("data")
    if not isinstance(fields, list) or not isinstance(rows, list):
        raise ValueError("company_tickers_exchange : `fields` et `data` attendus")
    missing = [f for f in _FIELDS if f not in fields]
    if missing:
        raise ValueError(f"company_tickers_exchange : colonnes absentes {missing}")
    i_ticker = fields.index("ticker")
    i_exchange = fields.index("exchange")
    table: dict[str, str | None] = {}
    for row in rows:
        ticker = row[i_ticker]
        if not ticker:
            continue
        exchange = row[i_exchange]
        table[str(ticker).upper()] = str(exchange) if exchange else None
    return table


def _mark(row: dict[str, Any], table: dict[str, str | None] | None, reason: str | None) -> None:
    if not row.get("is_us_listing"):
        exchange, why = None, "not_a_us_listing"
    elif table is None:
        exchange, why = None, reason
    elif str(row.get("symbol", "")).upper() not in table:
        exchange, why = None, "not_in_sec_ticker_table"
    else:
        exchange = table[str(row["symbol"]).upper()]
        why = None if exchange is not None else "exchange_not_reported"
    row["sec_exchange"] = exchange
    row["sec_exchange_unavailable_reason"] = why


def annotate(
    payload: dict[str, Any],
    table: dict[str, str | None] | None,
    unavailable_reason: str | None = None,
) -> dict[str, Any]:
    """Pose `sec_exchange` sur chaque ligne des deux voies, et rend le bloc source.

    `table` à `None` : la table n'a pas été lue, chaque ligne US porte
    `unavailable_reason` — la recherche Yahoo reste servie.
    """
    by_name = payload.get("by_name") or {}
    for match in by_name.get("matches") or []:
        for row in match.get("listings") or []:
            _mark(row, table, unavailable_reason)
    for row in payload.get("by_symbol") or []:
        _mark(row, table, unavailable_reason)
    return {
        "source": SOURCE,
        "url": URL,
        "n_tickers": len(table) if table is not None else None,
        "unavailable_reason": None if table is not None else unavailable_reason,
        "note": (
            "Place déclarée à la SEC, servie telle qu'écrite. Une ligne absente "
            "de la table existe peut-être (ETF, émetteur non enregistré) : elle "
            "n'est jamais retirée. Une place par ticker."
        ),
    }
