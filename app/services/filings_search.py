"""R19-1 — la recherche de dépôts bornée par formulaire, item et dates.

Mesure qui a tranché (`docs/phase0/recherche-filtree.md` §5, EOG, CRWD, MSTR,
JPM sur 2023-11-23 → 2026-11-23) :

- `forms`, `dateRange=custom`, `startdt`, `enddt` et `from` rendent un compte
  complet chez `efts.sec.gov` (`relation` = `eq`), **y compris sans phrase** :
  284 8-K de l'index sur 284. `q` devient donc facultatif dès qu'une borne est
  posée ;
- **`items=5.02` est ignoré par la SEC** : la requête rend exactement la même
  liste qu'sans lui, totaux identiques. Le filtre par item se fait donc ICI,
  sur `_source.items` de chaque résultat, ce qui exige d'avoir lu toutes les
  pages de la fenêtre. Prix mesuré : 2 pages sur trois ans chez MSTR (191
  8-K), 1 ailleurs. Les items d'EFTS sont ceux de l'index `submissions`, 284
  dépôts sur 284 ;
- une page de 100 8-K pèse 64 072 octets au plus : sous le plafond MCP sans
  réduction.

Le plafond de pages est nommé dans la réponse : au-delà, `complete` est faux,
`relation` vaut `gte` et la raison est écrite — jamais une coupe muette.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

PAGE = 100
# 5 pages = 500 résultats lus dans la fenêtre : MSTR, le plus prolifique du
# panel, en demande 2 sur trois ans. Au-delà, on resserre les dates.
MAX_PAGES = 5

REASON_PAGE_CAP = "page_cap_reached"
REASON_COUNT_NOT_EXACT = "source_count_not_exact"
REASON_FEWER_HITS = "source_returned_fewer_hits"

_ITEM = re.compile(r"^\d{1,2}\.\d{2}$")
_FORM = re.compile(r"^[A-Z0-9][A-Z0-9 /\-]{0,19}$")


class InvalidSearch(ValueError):
    """Paramètres refusés avant tout appel à la SEC ; `error` est l'étiquette servie."""

    def __init__(self, error: str, detail: str) -> None:
        super().__init__(detail)
        self.error = error
        self.detail = detail


def _split(raw: str | None) -> list[str]:
    return [p.strip() for p in (raw or "").split(",") if p.strip()]


def parse_bounds(
    q: str | None, forms: str | None, items: str | None, start: str | None, end: str | None
) -> dict[str, Any]:
    """Valide et normalise ; lève `InvalidSearch` sans rien appeler.

    Une borne = `forms`, ou la paire `start`/`end`. Sans borne, `q` est exigé
    comme avant. `items` exige la fenêtre de dates : c'est elle qui borne le
    nombre de pages à lire.
    """
    query = (q or "").strip() or None
    form_list = [f.upper() for f in _split(forms)]
    bad_forms = [f for f in form_list if not _FORM.match(f)]
    if bad_forms:
        raise InvalidSearch("invalid_forms", f"formulaire illisible : {', '.join(bad_forms)}")
    item_list = sorted(set(_split(items)))
    bad_items = [i for i in item_list if not _ITEM.match(i)]
    if bad_items:
        raise InvalidSearch("invalid_items", f"item illisible (forme attendue 5.02) : {', '.join(bad_items)}")

    if (start is None) != (end is None):
        raise InvalidSearch("incomplete_date_range", "start et end se donnent ensemble")
    window: tuple[str, str] | None = None
    if start is not None and end is not None:
        try:
            d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
        except ValueError:
            raise InvalidSearch("invalid_date", "dates attendues au format AAAA-MM-JJ") from None
        if d0 > d1:
            raise InvalidSearch("invalid_date_range", "start est postérieure à end")
        window = (d0.isoformat(), d1.isoformat())

    if item_list and window is None:
        raise InvalidSearch(
            "items_need_date_range",
            "le filtre par item lit toutes les pages de la fenêtre : start et end sont exigés",
        )
    bounded = bool(form_list) or window is not None
    if query is None and not bounded:
        raise InvalidSearch("missing_query", "q est exigé sans borne (forms, ou start et end)")
    return {
        "q": query,
        "forms": form_list,
        "items": item_list,
        "start": window[0] if window else None,
        "end": window[1] if window else None,
        "bounded": bounded,
    }


def _items_of(hit: dict[str, Any]) -> set[str]:
    raw = (hit.get("_source") or {}).get("items") or []
    parts = raw if isinstance(raw, list) else str(raw).split(",")
    return {str(p).strip() for p in parts if p and str(p).strip()}


def _total(page: Any) -> int:
    hits = (page.get("hits") or {}) if isinstance(page, dict) else {}
    return int((hits.get("total") or {}).get("value") or 0)


async def search(edgar: Any, symbol: str, bounds: dict[str, Any], offset: int = 0) -> Any:
    """La réponse servie par `/filings/search`.

    Sans borne : la page brute d'EFTS, inchangée (même appel, même cache).
    Bornée sans item : la page `offset` brute, plus le bloc `filter`.
    Avec items : toutes les pages de la fenêtre, filtrées ici, plus `filter`.
    """
    if not bounds["bounded"]:
        return await edgar.search_filings(symbol, bounds["q"])

    forms = ",".join(bounds["forms"]) or None
    block: dict[str, Any] = {
        "q": bounds["q"],
        "forms": bounds["forms"],
        "items": bounds["items"],
        "start": bounds["start"],
        "end": bounds["end"],
        "items_filtered_by": None,
    }
    if not bounds["items"]:
        page = await edgar.search_filings_bounded(
            symbol, bounds["q"], forms, bounds["start"], bounds["end"], offset)
        body = dict(page) if isinstance(page, dict) else {"hits": page}
        body["filter"] = {**block, "offset": offset, "page_size": PAGE}
        return body

    pages: list[Any] = []
    for n in range(MAX_PAGES):
        page = await edgar.search_filings_bounded(
            symbol, bounds["q"], forms, bounds["start"], bounds["end"], n * PAGE)
        pages.append(page)
        hits = (page.get("hits") or {}) if isinstance(page, dict) else {}
        if (n + 1) * PAGE >= _total(page) or not hits.get("hits"):
            break

    first = pages[0] if isinstance(pages[0], dict) else {}
    total_hits = first.get("hits") or {}
    total = _total(first)
    relation = (total_hits.get("total") or {}).get("relation")
    scanned = [h for p in pages if isinstance(p, dict) for h in ((p.get("hits") or {}).get("hits") or [])]
    complete = relation == "eq" and len(scanned) >= total
    reason = None
    if not complete:
        reason = (REASON_COUNT_NOT_EXACT if relation != "eq"
                  else REASON_PAGE_CAP if len(pages) == MAX_PAGES else REASON_FEWER_HITS)
    wanted = set(bounds["items"])
    kept = [h for h in scanned if _items_of(h) & wanted]

    return {
        "hits": {
            "total": {"value": len(kept), "relation": "eq" if complete else "gte"},
            "hits": kept,
        },
        "filter": {
            **block,
            # La SEC ignore `items` (C3 de R19-0) : le tri est fait ici.
            "items_filtered_by": "finterminal",
            "items_match": "any",
            "source_total": {"value": total, "relation": relation},
            "scanned": len(scanned),
            "pages_read": len(pages),
            "page_size": PAGE,
            "page_cap": MAX_PAGES,
            "complete": complete,
            "incomplete_reason": reason,
        },
    }
