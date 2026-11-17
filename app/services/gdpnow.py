"""GDPNow (Atlanta Fed) — le classeur du modèle transcrit, l'erreur selon la position (R24-1a).

Fonctions PURES : aucune requête, aucune horloge implicite. Le client (R24-1b)
lira le classeur et la valeur FRED ; ce module transcrit le classeur et
assemble les blocs. Chaque décision vient de `docs/phase0/gdpnow.md`.

**1. C'est une estimation de modèle, et elle le dit.** L'exception à la
doctrine est écrite dans `docs/macro-extended.md` (« GDPNow : l'exception du
2026-11-17 ») : `kind: "model_estimate"`, aucun seuil, aucun régime, jamais une
ligne de `EXTENDED_SERIES`.

**2. Le palmarès vient du classeur, jamais de FRED.** FRED fige parfois une
estimation antérieure à la finale (2025T4 : 4,2373 contre 2,9990, §5.3). Et la
date de publication du palmarès est fausse deux fois (2026T3 et 2024T3, datées
du dernier jour du trimestre) : c'est la date des ARCHIVES du même classeur qui
est servie, et `release_date_basis` dit laquelle.

**3. L'erreur se sert selon la position de l'estimation dans le trimestre.**
Le palmarès juge la DERNIÈRE estimation avant la publication ; une estimation
faite deux mois plus tôt se trompe deux fois plus (§5.4). La date de
publication à venir n'est pas connue au moment de l'estimation (§7.1), donc
la classe se lit sur les jours qui séparent l'estimation de la FIN DU
TRIMESTRE, connue d'avance (§7, classes fixées avant la mesure).

**4. 2020 est hors de la précision servie.** Les quatre trimestres du Covid
portent les trois pires écarts (−3,89 ; −3,81 ; −3,15) : la précision servie
les écarte et le dit (`excludes`), le palmarès les garde.
"""

from __future__ import annotations

import io
import statistics
from datetime import date, datetime
from typing import Any

SHAPE_VERSION = "v1"

#: Onglets lus, et rien d'autre (§1 de la Phase 0).
SHEET_TRACK = "TrackRecord"
SHEET_EVOLUTION = "CurrentQtrEvolution"
SHEET_ARCHIVES = "TrackingArchives"
ARCHIVES_GDP_COLUMN = "GDP Nowcast"
ARCHIVES_PUBLICATION_COLUMN = "Publication Date of Advance Estimate"

#: Classes de position, fixées au §7.2 AVANT la mesure : `d` = fin du trimestre
#: − date de l'estimation, en jours calendaires.
HORIZON_EARLY = "more_than_30_days_before_quarter_end"
HORIZON_LATE = "0_to_30_days_before_quarter_end"
HORIZON_AFTER = "after_quarter_end"
HORIZON_CLASSES: tuple[str, ...] = (HORIZON_EARLY, HORIZON_LATE, HORIZON_AFTER)

#: Trimestres écartés de la précision servie (§5.1).
EXCLUDED_YEAR = "2020"

RELEASE_FROM_ARCHIVES = "tracking_archives"
RELEASE_FROM_TRACK_RECORD = "track_record"


def _iso(value: Any) -> str | None:
    return value.date().isoformat() if isinstance(value, datetime) else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def parse_workbook(body: bytes) -> dict[str, Any] | None:
    """Les trois onglets du classeur, transcrits ; `None` si l'un manque.

    Même lecture que la sonde de la Phase 0 (`scripts/measure_gdpnow.py`,
    `fetch`), qui l'a rejouée sur le classeur du 2026-11-09 : 61 lignes de
    palmarès, 6 estimations du trimestre en cours, 1 909 archivées.
    """
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(body), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001 - un classeur illisible est une absence
        return None
    try:
        if not all(s in wb.sheetnames for s in (SHEET_TRACK, SHEET_EVOLUTION, SHEET_ARCHIVES)):
            return None

        track: list[dict[str, Any]] = []
        for row in list(wb[SHEET_TRACK].iter_rows(values_only=True))[1:]:
            model, advance = _number(row[1]), _number(row[2])
            if not isinstance(row[0], datetime) or model is None or advance is None:
                continue
            track.append(
                {"quarter_end": _iso(row[0]), "model": model, "advance": advance, "release": _iso(row[3])}
            )

        evolution: list[dict[str, Any]] = []
        for row in list(wb[SHEET_EVOLUTION].iter_rows(values_only=True))[1:]:
            value = _number(row[2])
            if isinstance(row[0], datetime) and value is not None:
                releases = row[1] if isinstance(row[1], str) else None
                evolution.append({"date": _iso(row[0]), "releases": releases, "gdp": value})

        rows = list(wb[SHEET_ARCHIVES].iter_rows(values_only=True))
        head = list(rows[0]) if rows else []
        if ARCHIVES_GDP_COLUMN not in head or ARCHIVES_PUBLICATION_COLUMN not in head:
            return None
        i_gdp = head.index(ARCHIVES_GDP_COLUMN)
        i_pub = head.index(ARCHIVES_PUBLICATION_COLUMN)
        archives = [
            [_iso(r[0]), _iso(r[1]), _number(r[i_gdp]), _iso(r[i_pub])]
            for r in rows[1:]
            if isinstance(r[0], datetime) and isinstance(r[1], datetime) and _number(r[i_gdp]) is not None
        ]
    finally:
        wb.close()
    if not track or not evolution:
        return None
    return {"track_record": track, "current_evolution": evolution, "archives": archives}


def quarter_start(quarter_end: str) -> str:
    """`2026-12-31` → `2026-10-01` : la date sous laquelle FRED range le trimestre."""
    d = date.fromisoformat(quarter_end)
    return date(d.year, d.month - 2, 1).isoformat()


def quarter_end_of(quarter_start_iso: str) -> str:
    """`2026-10-01` → `2026-12-31`."""
    d = date.fromisoformat(quarter_start_iso)
    month = d.month + 2
    nxt = date(d.year + (month == 12), 1 if month == 12 else month + 1, 1)
    return date.fromordinal(nxt.toordinal() - 1).isoformat()


def horizon_class(estimate_date: str, quarter_end: str) -> str:
    """Classe de position de l'estimation (§7.2) : connue au moment de l'estimation."""
    d = (date.fromisoformat(quarter_end) - date.fromisoformat(estimate_date)).days
    if d > 30:
        return HORIZON_EARLY
    if d >= 0:
        return HORIZON_LATE
    return HORIZON_AFTER


def _errors_summary(errors: list[float]) -> dict[str, Any]:
    n = len(errors)
    if n == 0:
        return {"n": 0, "mae": None, "share_within_1pt": None}
    return {
        "n": n,
        "mae": round(statistics.fmean(abs(e) for e in errors), 3),
        "share_within_1pt": round(sum(abs(e) < 1 for e in errors) / n, 3),
    }


def error_by_horizon(parsed: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """S10 : erreur des estimations archivées par classe de position, hors 2020.

    Erreur = estimation avancée du BEA (palmarès) − estimation du jour. Seuls
    les trimestres du palmarès comptent : sans estimation avancée, rien à juger.
    """
    advance = {r["quarter_end"]: r["advance"] for r in parsed["track_record"]}
    buckets: dict[str, list[float]] = {k: [] for k in HORIZON_CLASSES}
    for d, q, v, _ in parsed["archives"]:
        if q not in advance or q.startswith(EXCLUDED_YEAR + "-"):
            continue
        buckets[horizon_class(d, q)].append(advance[q] - v)
    return {k: _errors_summary(v) for k, v in buckets.items()}


def _archive_publications(parsed: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for _, q, _, pub in parsed["archives"]:
        if q and pub:
            out[q] = pub
    return out


def track_record(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    """Le palmarès, du plus récent au plus ancien, date de publication des archives d'abord."""
    pubs = _archive_publications(parsed)
    rows = []
    for r in sorted(parsed["track_record"], key=lambda x: x["quarter_end"], reverse=True):
        release = pubs.get(r["quarter_end"])
        basis = RELEASE_FROM_ARCHIVES
        if release is None:
            release, basis = r["release"], RELEASE_FROM_TRACK_RECORD
        rows.append(
            {
                "quarter": quarter_start(r["quarter_end"]),
                "quarter_end": r["quarter_end"],
                "model_final": round(r["model"], 4),
                "bea_advance": round(r["advance"], 4),
                "error": round(r["advance"] - r["model"], 4),
                "advance_release_date": release,
                "release_date_basis": basis if release else None,
            }
        )
    return rows


def accuracy(parsed: dict[str, Any]) -> dict[str, Any]:
    """Précision de la dernière estimation avant publication, hors 2020 (§5.1)."""
    rows = [r for r in parsed["track_record"] if not r["quarter_end"].startswith(EXCLUDED_YEAR + "-")]
    errors = [r["advance"] - r["model"] for r in rows]
    n = len(errors)
    if n == 0:
        return {"n": 0, "mae": None, "rmse": None, "bias": None, "share_within_1pt": None, "share_sign_right": None, "excludes": [EXCLUDED_YEAR]}
    return {
        "n": n,
        "mae": round(statistics.fmean(abs(e) for e in errors), 3),
        "rmse": round(statistics.fmean(e * e for e in errors) ** 0.5, 3),
        "bias": round(statistics.fmean(errors), 3),
        "share_within_1pt": round(sum(abs(e) < 1 for e in errors) / n, 3),
        "share_sign_right": round(sum((r["model"] > 0) == (r["advance"] > 0) for r in rows) / n, 3),
        "excludes": [EXCLUDED_YEAR],
        "judged_against": "bea_advance_estimate",
    }


def evolution(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    """Les estimations du trimestre en cours, datées par le classeur, dans l'ordre."""
    return [
        {"date": e["date"], "value": round(e["gdp"], 4), "releases": e["releases"]}
        for e in parsed["current_evolution"]
    ]


def summarize(parsed: dict[str, Any]) -> dict[str, Any]:
    """Ce que le client cachera : quelques Ko au lieu des 11 Mo du classeur."""
    return {
        "evolution": evolution(parsed),
        "track_record": track_record(parsed),
        "accuracy": accuracy(parsed),
        "error_by_horizon": error_by_horizon(parsed),
    }
