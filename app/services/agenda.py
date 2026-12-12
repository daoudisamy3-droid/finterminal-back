"""L'agenda unifié — assemblage PUR des six calendriers déjà servis (R71).

Décision : `docs/agenda.md`, mesures : `docs/phase0/agenda.md`.

Ce module ne connaît aucune source : il reçoit les réponses des panneaux et en
fait une seule liste datée. Quatre règles en sont toute la valeur.

1. **Une date servie n'est pas une date à venir.** Deux tiers des détachements
   servis sont passés (jusqu'à 1989). Le filtre est refait ICI, contre un seul
   jour de référence : les panneaux lisent chacun leur horloge (locale, UTC,
   New York).
2. **Rien ne disparaît sans être compté** : pour chaque famille,
   `rows_read = in_window + past + beyond + undated + out_of_scope`.
3. **Un silence après la dernière date n'est pas une absence d'événement.**
   Mesuré le 2026-12-12 : sur 90 jours demandés, le calendrier FRED ne date
   rien après le 2026-12-31. `last_date` et `covered_until` le disent.
4. **Deux dates candidates restent UN événement** : un résultat `estimated` est
   rangé à la plus proche, les deux voyagent dans `candidate_dates`.

Aucune heure : FRED n'en sert pas, et on n'en fabrique pas pour les autres.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable, Mapping

SHAPE_VERSION = "v1"

# Ordre des familles à date égale, et le seul départage avec le libellé : un
# tri par importance serait un avis.
FAMILIES: dict[str, dict[str, str]] = {
    "macro": {
        "libelle": "Publications économiques américaines",
        "panel": "/api/v1/macro/us/calendar",
    },
    "fomc": {
        "libelle": "Réunions de la banque centrale américaine",
        "panel": "/api/v1/macro/fomc/meetings",
    },
    "resultats": {
        "libelle": "Résultats des titres détenus ou suivis",
        "panel": "/api/v1/portfolio/watchlist/calendar",
    },
    "dividendes": {
        "libelle": "Dividendes des titres détenus",
        "panel": "/api/v1/portfolio/dividends/calendar",
    },
    "introductions": {
        "libelle": "Introductions en bourse",
        "panel": "/api/v1/markets/ipo-calendar",
    },
    "divisions": {
        "libelle": "Divisions et regroupements d'actions des titres détenus ou suivis",
        "panel": "/api/v1/markets/splits-calendar",
    },
}

EMPTY_NOTHING = "nothing_in_window"
EMPTY_UNAVAILABLE = "source_unavailable"

NOTE = (
    "Les dates sont celles des panneaux d'origine, aucune n'est recalculée et "
    "aucune heure n'est servie. `days_until` se compte depuis `as_of`. Une "
    "famille vide porte sa cause : `nothing_in_window` (la source a répondu) ou "
    "`source_unavailable` (elle est muette). Après `last_date`, la source n'a "
    "encore rien daté : ce n'est pas la preuve qu'il n'y aura rien. "
    "`covered_until` est le dernier jour que la famille sait couvrir. Un "
    "résultat `estimated` a deux dates dans `candidate_dates`, aucune n'est la "
    "bonne : il est rangé à la plus proche. `status` n'existe que pour les "
    "résultats, seule famille recoupée entre deux sources."
)


def parse_day(value: Any) -> date | None:
    """Le jour d'une date servie, ou `None` — jamais une date devinée."""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def event(
    family: str,
    kind: str,
    day: Any,
    label: str,
    *,
    symbol: str | None = None,
    status: str | None = None,
    candidate_dates: list[str] | None = None,
    details: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Un événement candidat. Les clés sont TOUJOURS les mêmes."""
    parsed = parse_day(day)
    return {
        "date": parsed.isoformat() if parsed else None,
        "days_until": None,  # rempli par `build`, qui seul connaît `as_of`
        "family": family,
        "kind": kind,
        "label": label,
        "symbol": symbol,
        "held": None,
        "watched": None,
        "status": status,
        "candidate_dates": candidate_dates or [],
        "details": dict(details or {}),
    }


# --- Un lecteur par panneau : la réponse servie devient des événements --------


def macro_events(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        event(
            "macro", "macro_release", r.get("date"), r.get("label") or r.get("key"),
            details={"key": r.get("key"), "fred_name": r.get("fred_name")},
        )
        for r in data.get("releases") or []
    ]


def fomc_events(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        event(
            "fomc", "fomc_meeting", m.get("meeting_date"),
            "Réunion de la Réserve fédérale (dernier jour)",
            details={k: m.get(k) for k in ("month", "days", "projections", "scheduled")},
        )
        for m in data.get("meetings") or []
    ]


def earnings_events(items: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Un titre = un événement, même quand les deux routes donnent deux dates."""
    out = []
    for i in items:
        dates = [d["date"] for d in i.get("dates") or []]
        out.append(
            event(
                "resultats", "earnings", min(dates) if dates else None,
                "Publication de résultats",
                symbol=i.get("symbol"),
                status=i.get("status"),
                candidate_dates=sorted(dates),
                details={
                    "spread_days": i.get("spread_days"),
                    "single_source_cause": i.get("single_source_cause"),
                    "unavailable_reason": i.get("unavailable_reason"),
                },
            )
        )
    return out


def dividend_events(items: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Détachement et paiement sont DEUX événements, une cotation n'en est qu'une.

    Le paiement se lit pour lui-même : une ligne `past` (détachée) peut avoir
    son paiement encore à venir — RIO, détaché le 14/08 et payé le 24/09. Et
    `AIXA` et `AIXA.DE` partagent leur cotation : un seul dividende, deux
    lignes nommées dans `lines`.
    """
    par_cotation: dict[str, dict[str, Any]] = {}
    for i in items:
        groupe = par_cotation.setdefault(i["quote_symbol"], {"item": i, "lines": []})
        groupe["lines"].append(i["ticker"])
    out = []
    for symbol, groupe in par_cotation.items():
        for kind, label in (
            ("ex_dividend", "Détachement du dividende"),
            ("dividend_payment", "Paiement du dividende"),
        ):
            bloc = groupe["item"].get(kind) or {}
            out.append(
                event(
                    "dividendes", kind, bloc.get("date"), label,
                    symbol=symbol, details={"lines": groupe["lines"]},
                )
            )
    return out


def ipo_events(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        event(
            "introductions", "ipo", r.get("date"), r.get("name") or "Introduction en bourse",
            symbol=r.get("symbol") or None,
            details={
                k: r.get(k)
                for k in ("exchange", "price", "numberOfShares", "totalSharesValue", "status")
            },
        )
        for r in rows
    ]


SPLIT_LABELS = {
    "split": "Division d'actions",
    "reverse_split": "Regroupement d'actions",
    None: "Opération sur le nombre d'actions, rapport non lisible",
}


def split_events(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        event(
            "divisions", s.get("direction") or "split_unreadable", s.get("payable_on"),
            SPLIT_LABELS.get(s.get("direction"), SPLIT_LABELS[None]),
            symbol=s.get("symbol"),
            details={
                k: s.get(k)
                for k in ("name", "old_shares", "new_shares", "ratio", "ratio_unavailable_reason")
            },
        )
        for s in data.get("splits") or []
    ]


# --- L'assemblage -------------------------------------------------------------


def family(
    family_id: str,
    events: Iterable[Mapping[str, Any]] = (),
    *,
    served: bool = True,
    unavailable_reason: str | None = None,
    source: str | None = None,
    covered_until: date | None = None,
    partial: Iterable[str] = (),
    silent_symbols: Iterable[str] = (),
    scoped: bool = False,
) -> dict[str, Any]:
    """Une famille récoltée. `covered_until=None` : la source n'a pas de borne.

    `scoped` : ne garder que les titres détenus ou suivis, le reste est compté
    dans `rows_out_of_scope`.
    """
    return {
        "id": family_id,
        "events": list(events),
        "served": served,
        "unavailable_reason": unavailable_reason,
        "source": source,
        "covered_until": covered_until,
        "partial": list(partial),
        "silent_symbols": list(silent_symbols),
        "scoped": scoped,
    }


def build(
    families: Iterable[Mapping[str, Any]],
    *,
    as_of: date,
    days: int,
    held: set[str] | None,
    watched: set[str] | None,
    generated_at: str,
) -> dict[str, Any]:
    """L'agenda. `held` / `watched` à `None` : la liste n'a pas pu être lue."""
    end = as_of + timedelta(days=days)
    scope = (held or set()) | (watched or set())
    rang = {fid: i for i, fid in enumerate(FAMILIES)}
    entries: list[dict[str, Any]] = []
    servies: list[dict[str, Any]] = []

    for f in sorted(families, key=lambda x: rang[x["id"]]):
        compte = {"in_window": 0, "past": 0, "beyond": 0, "undated": 0, "out_of_scope": 0}
        a_venir: list[str] = []
        for brut in f["events"] if f["served"] else []:
            e = dict(brut)
            if f["scoped"] and e["symbol"] not in scope:
                compte["out_of_scope"] += 1
                continue
            jour = parse_day(e["date"])
            if jour is None:
                compte["undated"] += 1
                continue
            e["days_until"] = (jour - as_of).days
            if jour < as_of:
                compte["past"] += 1
                continue
            a_venir.append(e["date"])
            if jour > end:
                compte["beyond"] += 1
                continue
            compte["in_window"] += 1
            if e["symbol"] is not None:
                e["held"] = None if held is None else e["symbol"] in held
                e["watched"] = None if watched is None else e["symbol"] in watched
            entries.append(e)
        borne = min(f["covered_until"] or end, end)
        servies.append(
            {
                "id": f["id"],
                **FAMILIES[f["id"]],
                "served": f["served"],
                "unavailable_reason": f["unavailable_reason"] if not f["served"] else None,
                "empty_reason": (
                    EMPTY_UNAVAILABLE if not f["served"]
                    else EMPTY_NOTHING if not compte["in_window"]
                    else None
                ),
                "source": f["source"],
                "rows_read": sum(compte.values()) if f["served"] else None,
                **{f"rows_{k}": v if f["served"] else None for k, v in compte.items()},
                "last_date": max(a_venir) if a_venir else None,
                "covered_until": borne.isoformat() if f["served"] else None,
                "covers_window": borne >= end if f["served"] else None,
                "partial": f["partial"],
                "silent_symbols": f["silent_symbols"],
            }
        )

    entries.sort(
        key=lambda e: (e["date"], rang[e["family"]], e["symbol"] or "", e["label"], e["kind"])
    )
    return {
        "shape_version": SHAPE_VERSION,
        "generated_at": generated_at,
        "as_of": as_of.isoformat(),
        "window": {"start": as_of.isoformat(), "end": end.isoformat(), "days": days},
        "count": len(entries),
        "entries": entries,
        "families_served": sum(1 for f in servies if f["served"]),
        "families_total": len(servies),
        "families": servies,
        "note": NOTE,
    }
