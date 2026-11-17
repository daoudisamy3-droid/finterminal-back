"""Titres « consultés aussi par les lecteurs de Yahoo » (R37-1).

Source : `query2.finance.yahoo.com/v6/finance/recommendationsbysymbol/<s>`,
API INTERNE de Yahoo, non documentée, que ni yfinance 0.2.66 ni aucun autre
module du dépôt ne lit. Mesures : `docs/phase0/pairs-alternatifs.md` §5
(18 titres, lus depuis le poste le 2026-11-17).

CE N'EST PAS UNE LISTE DE PAIRS
-------------------------------
C'est un comportement de lecteurs, pas une classification : `TMDX` → `OSCR,
CELH, FOUR, DLO, CLPT` (assurance santé, boisson, paiement), `XOM` → `CVX, JNJ,
WMT, PG, PFE`. Le libellé servi est donc imposé — « consultés aussi par les
lecteurs de Yahoo » — jamais « concurrents » ni « pairs de même industrie ».
`/peers` reste la seule liste de même industrie ; les deux ne se mêlent pas
(90 % en médiane des recommandations sont absentes de `/peers`, C4).

Ce que la mesure a tranché, et que ce module applique
-----------------------------------------------------
- **Le score n'est pas relayé, seul le rang** (protocole §2, même règle que
  `symbol_search`) : sa signification n'est pas documentée.
- **La nature se lit dans `universe` seulement** : 90 symboles distincts,
  90 `EQUITY` (C3). Un symbole hors de `universe` est servi avec
  `in_universe: false` et des champs `null`, jamais une nature devinée.
- **`result: []` est un symbole INCONNU de Yahoo** (C7 : HTTP 200 pour
  `ZZQXJWV.XX`, un titre connu rend `result[0]`) ; la route le traduit en 404,
  jamais en liste vide.
- **Une liste vide d'un titre CONNU n'a pas été observée** (18 titres sur 18
  servent exactement 5 symboles) : elle est nommée à part
  (`no_recommendation`), distincte du symbole inconnu.
- 275 octets au plus, 0,136 s en médiane, même ensemble aux deux lectures
  (C5, C6) : lecture à la requête, cache d'une heure.

Contrat d'erreur : comme le reste de `yahoo_discovery`, la lecture **ne lève
jamais** — `None` sur panne réseau ou forme inattendue, avec un
`logger.warning`, et la route sort en 503.
"""

from __future__ import annotations

from typing import Any

URL = "https://query2.finance.yahoo.com/v6/finance/recommendationsbysymbol/{}"
LABEL = "consultés aussi par les lecteurs de Yahoo"

KIND_OK = "ok"
KIND_UNKNOWN = "unknown_symbol"


def parse(symbol: str, body: Any) -> dict[str, Any] | None:
    """Réponse brute → `{"kind", "symbols"}` ; `None` si la forme n'est pas celle mesurée.

    `symbols` garde l'ordre servi par Yahoo (c'est le rang) et laisse tomber
    le `score`. Une ligne sans `symbol` texte rend toute la réponse illisible
    plutôt que d'être sautée : un rang troué serait faux.
    """
    try:
        result = body["finance"]["result"]
    except (KeyError, TypeError):
        return None
    if not isinstance(result, list):
        return None
    if not result:
        return {"kind": KIND_UNKNOWN, "symbols": []}
    first = result[0]
    if not isinstance(first, dict):
        return None
    # Mesuré : `result[0].symbol` égal au symbole demandé sur les 18 (C1). Un
    # autre symbole dirait que Yahoo a résolu vers une autre cotation : la
    # réponse n'est pas celle demandée, elle n'est pas servie.
    if str(first.get("symbol", "")).upper() != symbol.upper():
        return None
    rows = first.get("recommendedSymbols")
    if not isinstance(rows, list):
        return None
    symbols: list[str] = []
    for row in rows:
        s = row.get("symbol") if isinstance(row, dict) else None
        if not isinstance(s, str) or not s:
            return None
        symbols.append(s)
    return {"kind": KIND_OK, "symbols": symbols}


def shape(symbols: list[str], universe_rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Une ligne par symbole, au rang servi, rapprochée de `universe`.

    `universe_rows` : symbole → `{name, sector, industry, country}` pour les
    seuls symboles trouvés. Hors de `universe`, les quatre champs sont `null`
    et `in_universe` vaut `false` : l'absence est nommée, rien n'est deviné.
    """
    out = []
    for rank, s in enumerate(symbols, start=1):
        row = universe_rows.get(s)
        out.append({
            "rank": rank,
            "symbol": s,
            "name": row.get("name") if row else None,
            "sector": row.get("sector") if row else None,
            "industry": row.get("industry") if row else None,
            "country": row.get("country") if row else None,
            "in_universe": row is not None,
        })
    return out
