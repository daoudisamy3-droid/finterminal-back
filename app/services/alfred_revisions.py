"""Valeurs telles que publiées à l'époque, et ampleur des révisions (R61-1).

Module pur. Il reçoit les lignes « temps réel » de FRED (`series/observations`
avec `realtime_start`/`realtime_end`, un intervalle de validité par valeur) et
rend, par observation de la fenêtre, la première publication, la dernière et
la révision, avec les statistiques de la Phase 0 (`docs/phase0/alfred-revisions.md`
§2, S3/S4/S5). Le calcul est celui de `scripts.measure_alfred_revisions`, ligne
pour ligne : le gel de R61-0 est rejoué au chiffre par les tests.

Des mesures, jamais « le vrai chiffre » : une révision est l'écart entre deux
chiffres publiés par l'agence elle-même.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from app.services import unit_labels


@dataclass(frozen=True)
class RevisionSpec:
    series_id: str
    #: `diff` variation d'un mois en unités, `pct` en %, `level` la valeur publiée.
    kind: str
    label: str
    #: Unité de la grandeur comparée ET de sa révision.
    unit: str
    #: Une grandeur toujours positive n'a pas de changement de signe (§2).
    signed: bool


#: Le panel de R61-0 §2, servable sur les six (§5.2, C1 à C4 tenus).
PANEL: dict[str, RevisionSpec] = {
    "NONFARM_PAYROLLS": RevisionSpec(
        "PAYEMS", "diff", "Emplois salariés non agricoles, variation d'un mois", "thousands_persons", True
    ),
    "GDP": RevisionSpec(
        "A191RL1Q225SBEA", "level", "Croissance du PIB réel US, taux trimestriel annualisé", "percent", True
    ),
    "UNEMPLOYMENT": RevisionSpec("UNRATE", "level", "Taux de chômage US", "percent", False),
    "CPI": RevisionSpec("CPIAUCSL", "pct", "Indice des prix (CPI-U), variation d'un mois", "percent", True),
    "RETAIL_SALES": RevisionSpec("RSAFS", "pct", "Ventes au détail US, variation d'un mois", "percent", True),
    "INDUSTRIAL_PRODUCTION": RevisionSpec(
        "INDPRO", "pct", "Production industrielle US, variation d'un mois", "percent", True
    ),
}

QUANTITY = {"diff": "monthly_change", "pct": "monthly_change_pct", "level": "published_value"}

# Bornes de R61-0 §1-§2, recopiées telles quelles.
#: Premier millésime lu : la valeur connue ce jour-là ouvre l'historique.
REALTIME_FROM = date(2016, 1, 1)
#: Première observation lue, pour la variation du premier mois de la fenêtre.
OBSERVATIONS_FROM = date(2015, 10, 1)
WINDOW_FROM = "2016-01-01"
#: Une observation publiée depuis moins de 90 jours n'a pas eu le temps d'être révisée.
MIN_AGE_DAYS = 90
EPS_NONZERO = 1e-6

NOTE = (
    "Écart entre la première valeur publiée par l'agence et la dernière, dans la même "
    "série (millésimes ALFRED de la Fed de Saint-Louis). Des mesures, pas le « vrai » "
    "chiffre ni une prévision de révision."
)


def history_from_rows(rows: list[dict[str, Any]]) -> dict[str, list[list[Any]]]:
    """Par date d'observation, les seuls `[millésime, valeur]` où la valeur change.

    Une ligne FRED vaut de `realtime_start` à `realtime_end` ; son début est le
    millésime qui l'a publiée. `'.'` est une absence, jamais un 0 : la valeur
    précédente reste celle connue, comme une case vide du CSV de la Phase 0.
    """
    by_date: dict[str, list[tuple[str, float]]] = {}
    for r in rows:
        raw = r.get("value")
        d, v = r.get("date"), r.get("realtime_start")
        if not d or not v or raw in (None, "", "."):
            continue
        try:
            x = float(raw)
        except (TypeError, ValueError):
            continue
        by_date.setdefault(d, []).append((v, x))
    hist: dict[str, list[list[Any]]] = {}
    for d in sorted(by_date):
        h: list[list[Any]] = []
        for v, x in sorted(by_date[d]):
            if not h or h[-1][1] != x:
                h.append([v, x])
        hist[d] = h
    return hist


def value_at(history: list[list[Any]], vintage: str) -> float | None:
    """Valeur connue au millésime `vintage` : la dernière entrée qui ne le dépasse pas."""
    val = None
    for v, x in history:
        if v > vintage:
            break
        val = x
    return val


def quantity(hist: dict[str, list[list[Any]]], dates: list[str], i: int, vintage: str, kind: str) -> float | None:
    """La grandeur de `dates[i]`, toute entière lue dans le même millésime."""
    x = value_at(hist[dates[i]], vintage)
    if kind == "level" or x is None:
        return x
    if i == 0:
        return None
    prev = value_at(hist[dates[i - 1]], vintage)
    if prev is None:
        return None
    if kind == "diff":
        return round(x - prev, 6)
    return round(100 * (x / prev - 1), 6) if prev else None


def revision_stats(revs: list[tuple[str, float, float, float]], signed: bool) -> dict[str, Any]:
    """S3/S4 de la Phase 0 ; `revs` : (date, première, dernière, révision)."""
    if not revs:
        return {"n": 0}
    absr = sorted(abs(r) for *_, r in revs)
    top = max(revs, key=lambda t: abs(t[3]))
    scale = statistics.fmean(abs(t[2]) for t in revs)
    mean_abs = statistics.fmean(absr)
    return {
        "n": len(revs),
        "mean_abs": round(mean_abs, 4),
        "median_abs": round(statistics.median(absr), 4),
        "p90_abs": round(absr[min(len(absr) - 1, int(0.9 * len(absr)))], 4),
        "max_abs": round(abs(top[3]), 4),
        "max_date": top[0],
        "mean_signed": round(statistics.fmean(t[3] for t in revs), 4),
        "share_nonzero": round(sum(a > EPS_NONZERO for a in absr) / len(absr), 4),
        "scale_mean_abs_latest": round(scale, 4),
        "ratio_to_scale": round(mean_abs / scale, 4) if scale else None,
        "sign_flips": sum(1 for _, f, l, _ in revs if f * l < 0) if signed else None,
    }


def build_revisions(key: str, hist: dict[str, list[list[Any]]], today: date) -> dict[str, Any] | None:
    """Payload d'une clé du panel ; `None` si aucun millésime n'a été lu."""
    spec = PANEL[key]
    dates = sorted(hist)
    vintages = [v for h in hist.values() for v, _ in h]
    if not vintages:
        return None
    # Le dernier millésime vu suffit : `value_at` ne lit que les entrées qui
    # ne le dépassent pas, donc un millésime plus récent qui n'aurait rien
    # changé rendrait les mêmes valeurs.
    latest_v = max(vintages)
    cutoff = (today - timedelta(days=MIN_AGE_DAYS)).isoformat()
    rows: list[tuple[str, str, float, float]] = []
    missing: list[str] = []
    for i, d in enumerate(dates):
        if d < WINDOW_FROM:
            continue
        v0 = hist[d][0][0]
        if v0 > cutoff:
            continue
        first = quantity(hist, dates, i, v0, spec.kind)
        last = quantity(hist, dates, i, latest_v, spec.kind)
        if first is None or last is None:
            missing.append(d)
            continue
        rows.append((d, v0, first, last))
    revs = [(d, f, l, round(l - f, 6)) for d, _, f, l in rows]
    return {
        "series": key,
        "series_id": spec.series_id,
        "label": spec.label,
        "quantity": QUANTITY[spec.kind],
        "unit": spec.unit,
        # D268 : `revision` vaut `latest - first`, donc une DIFFÉRENCE, et son
        # unité n'est pas celle de la série. Une révision de 0,2 sur un taux de
        # chômage est 0,2 POINT, pas 0,2 %. Le champ `unit` reste celui de la
        # série — ce sont `first` et `latest` qui le portent.
        "revision_unit": unit_labels.difference_unit(spec.unit),
        "note": NOTE,
        "latest_vintage": latest_v,
        "window": {
            "from": rows[0][0] if rows else None,
            "to": rows[-1][0] if rows else None,
            "first_release_cutoff": cutoff,
            "min_age_days": MIN_AGE_DAYS,
            "observations": len(rows) + len(missing),
            "complete": len(rows),
            "missing": missing,
        },
        "stats": revision_stats(revs, spec.signed),
        "stats_without_2020": revision_stats([t for t in revs if not t[0].startswith("2020")], spec.signed),
        "observations": [
            {"date": d, "first_release_date": v0, "first": f, "latest": l, "revision": round(l - f, 6)}
            for d, v0, f, l in reversed(rows)
        ],
    }
