"""Lot 26-0 — Phase 0 : savoir si la saisie est à jour, et qui surveille le surveillant.

Deux questions, une sonde, hors réseau, sur deux gels MCP :

1. **La saisie.** `transactions` est écrite à la main par Daoudi, depuis ses
   relevés XTB. Aucun jeu de `/health` ne dit depuis quand rien n'y est entré.
   Ce script rejoue, jour par jour depuis la première saisie, si la saisie
   était RÉELLEMENT en retard ce jour-là, et ce qu'auraient dit plusieurs
   seuils candidats sur deux âges mesurables par la base seule : celui de la
   dernière écriture (`created_at`) et celui de la dernière opération (`date`).

   « En retard au jour D » est fixé avant de compter : une opération datée au
   plus tard D − 7 jours et pas encore écrite au jour D, ou un dividende
   détaché sur une ligne détenue, sûrement versé (détachement + le plus long
   délai de versement observé), au plus tard D − 7 jours, et jamais saisi.
   Sept jours de grâce : une semaine pour recopier un relevé.

2. **Le surveillant.** `scripts.check_schedules` (service `cron-watchdog`)
   n'écrit rien dans `scheduler_runs`. Le script rejoue son verdict sur le
   bloc `freshness` figé, par la fonction servie elle-même (`_verdict`), pour
   savoir ce que son service Railway affiche aujourd'hui.

Gels : `docs/phase0/contrat-transactions-served.json` (lot 22-0 : les 46
lignes et les dividendes par action) et `docs/phase0/saisie-fraicheur-gel.json`
(ce lot : `created_at` par id et le bloc `freshness` de `/health`).

Usage :

    python -m scripts.measure_saisie_fraicheur

Codes de sortie : 0 mesuré ; 2 gels incohérents (rien d'écrit).
"""

from __future__ import annotations

import json
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

from scripts.check_schedules import EXIT_ALERT, EXIT_OK, _verdict
from scripts.measure_contrat_transactions import SERVED, dividends

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
GEL = PHASE0 / "saisie-fraicheur-gel.json"
RESULTS = PHASE0 / "saisie-fraicheur.json"

# Fixés avant de compter (cf. docstring).
GRACE_DAYS = 7
THRESHOLDS = (7, 14, 21, 30, 35, 45, 60, 90)
# Critère de choix, fixé avant de compter : le plus petit seuil dont les
# fausses alertes restent sous 10 % des jours où la saisie était à jour.
MAX_FALSE_ALARM_SHARE = 0.10

# Un nom de jeu qui serait la trace du surveillant dans `/health`.
WATCHDOG_MARKERS = ("watchdog", "check_schedules", "surveillant")


def _day(iso: str) -> date:
    return datetime.fromisoformat(iso).date() if "T" in iso else date.fromisoformat(iso)


def entry_lags(rows: Sequence[Mapping[str, Any]], created: Mapping[int, date]) -> dict[str, Any]:
    """Délai entre la date d'une opération et le jour où elle a été écrite."""
    lags = sorted((created[r["id"]] - date.fromisoformat(r["date"])).days for r in rows)
    return {
        "rows": len(lags),
        "median_days": statistics.median(lags),
        "p90_days": lags[int(0.9 * (len(lags) - 1))],
        "max_days": lags[-1],
        "min_days": lags[0],
        "over_30_days": sum(1 for x in lags if x > 30),
    }


def entry_sessions(created: Mapping[int, date]) -> list[dict[str, Any]]:
    """Les jours où quelque chose a été écrit, et l'écart avec le précédent."""
    days = sorted(set(created.values()))
    out = []
    for i, d in enumerate(days):
        out.append(
            {
                "day": d.isoformat(),
                "rows": sum(1 for v in created.values() if v == d),
                "gap_days": (d - days[i - 1]).days if i else None,
            }
        )
    return out


def missing_dividends(spec: Mapping[str, Any], read: date) -> list[dict[str, Any]]:
    """Détachements sur une ligne détenue sans dividende saisi, et leur échéance.

    L'échéance est le détachement plus le plus long délai de versement OBSERVÉ
    sur les dividendes reçus : au-delà, le versement est sûr. Un détachement
    dont l'échéance n'est pas passée au jour du gel n'est pas compté.
    """
    div = dividends(spec)
    observed = [x["days_after_ex"] for x in div["lines"] if x["days_after_ex"] is not None]
    worst = max(observed)
    out = []
    for x in div["lines"]:
        if x["received_id"] is not None:
            continue
        due = date.fromisoformat(x["ex_date"]) + timedelta(days=worst)
        out.append(
            {
                "isin": x["isin"],
                "ex_date": x["ex_date"],
                "gross_expected": x["gross_expected"],
                "surely_paid_by": due.isoformat(),
                "due_at_read": due <= read,
            }
        )
    return [{"longest_observed_payment_lag_days": worst, "observed_lags": sorted(observed)}, *out]


def late_on(
    d: date,
    rows: Sequence[Mapping[str, Any]],
    created: Mapping[int, date],
    missing: Sequence[Mapping[str, Any]],
) -> bool:
    """La vérité du jour D (cf. docstring du module)."""
    limit = d - timedelta(days=GRACE_DAYS)
    for r in rows:
        if date.fromisoformat(r["date"]) <= limit and created[r["id"]] > d:
            return True
    return any(date.fromisoformat(m["surely_paid_by"]) <= limit for m in missing)


def ages_on(
    d: date, rows: Sequence[Mapping[str, Any]], created: Mapping[int, date]
) -> tuple[int | None, int | None]:
    """Âge de la dernière écriture et de la dernière opération, vus au jour D."""
    known = [r for r in rows if created[r["id"]] <= d]
    if not known:
        return None, None
    last_written = max(created[r["id"]] for r in known)
    last_op = max(date.fromisoformat(r["date"]) for r in known)
    return (d - last_written).days, (d - last_op).days


def replay(
    rows: Sequence[Mapping[str, Any]],
    created: Mapping[int, date],
    missing: Sequence[Mapping[str, Any]],
    start: date,
    end: date,
) -> dict[str, Any]:
    """Chaque jour de `start` à `end` : vérité, puis verdict de chaque seuil."""
    days = []
    d = start
    while d <= end:
        written, op = ages_on(d, rows, created)
        days.append((d, late_on(d, rows, created, missing), written, op))
        d += timedelta(days=1)

    late_days = sum(1 for _, late, _, _ in days if late)
    on_time = len(days) - late_days

    def score(index: int, t: int) -> dict[str, Any]:
        alert = [(dd, late, (w, o)[index]) for dd, late, w, o in days]
        fa = sum(1 for _, late, age in alert if not late and age is not None and age >= t)
        miss = sum(1 for _, late, age in alert if late and (age is None or age < t))
        return {
            "threshold_days": t,
            "false_alarm_days": fa,
            "false_alarm_share": round(fa / on_time, 3) if on_time else None,
            "missed_late_days": miss,
            "missed_share": round(miss / late_days, 3) if late_days else None,
        }

    candidates = {
        "last_written": [score(0, t) for t in THRESHOLDS],
        "last_operation": [score(1, t) for t in THRESHOLDS],
    }
    retained = {}
    for name, scores in candidates.items():
        ok = [s for s in scores if s["false_alarm_share"] is not None
              and s["false_alarm_share"] <= MAX_FALSE_ALARM_SHARE]
        retained[name] = ok[0] if ok else None

    episodes = []
    for i, (d, late, _, _) in enumerate(days):
        prev = days[i - 1][1] if i else False
        if late and not prev:
            episodes.append({"start": d.isoformat(), "end": None})
        if not late and prev:
            episodes[-1]["end"] = days[i - 1][0].isoformat()
    if episodes and episodes[-1]["end"] is None and days[-1][1]:
        episodes[-1]["end"] = f"{days[-1][0].isoformat()} (toujours en cours)"

    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": len(days),
        "late_days": late_days,
        "on_time_days": on_time,
        "late_episodes": episodes,
        "candidates": candidates,
        "criterion": f"plus petit seuil à fausses alertes <= {MAX_FALSE_ALARM_SHARE:.0%} des jours à jour",
        "retained": retained,
    }


def watchdog(freshness: Mapping[str, Any]) -> dict[str, Any]:
    """Le verdict du surveillant sur le bloc servi, et sa trace dans `/health`."""
    alerts, undecided, healthy, arriere = _verdict(dict(freshness))
    traced = sorted(
        name for name in freshness
        if any(m in name.lower() for m in WATCHDOG_MARKERS)
    )
    return {
        "datasets_served": len(freshness),
        "watchdog_trace_in_health": traced,
        "exit_code": EXIT_ALERT if alerts else EXIT_OK,
        "alerts": alerts,
        "upstream_backlog": arriere,
        "undecided": undecided,
        "healthy": len(healthy),
    }


def measure(spec: Mapping[str, Any], gel: Mapping[str, Any]) -> dict[str, Any]:
    rows = spec["transactions"]
    created = {int(k): _day(v) for k, v in gel["created_at"].items()}
    read = _day(gel["read_at"])
    head, *missing = missing_dividends(spec, read)
    due = [m for m in missing if m["due_at_read"]]
    last_written = max(created.values())
    last_op = max(date.fromisoformat(r["date"]) for r in rows)
    return {
        "read_at": gel["read_at"],
        "grace_days": GRACE_DAYS,
        "entry": {
            "last_written_on": last_written.isoformat(),
            "last_written_age_days": (read - last_written).days,
            "last_operation_on": last_op.isoformat(),
            "last_operation_age_days": (read - last_op).days,
            "sessions": entry_sessions(created),
            "lags": entry_lags(rows, created),
        },
        "dividends": {**head, "missing": missing},
        "replay": replay(rows, created, due, min(created.values()), read),
        "watchdog": watchdog(gel["health_freshness"]),
    }


def main() -> int:
    spec = json.loads(SERVED.read_text(encoding="utf-8"))
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    ids = {r["id"] for r in spec["transactions"]}
    if ids != {int(k) for k in gel["created_at"]}:
        sys.stdout.write("gels incoherents : les ids des deux gels different\n")
        return 2
    result = measure(spec, gel)
    RESULTS.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    e = result["entry"]
    sys.stdout.write(
        f"derniere ecriture {e['last_written_on']} ({e['last_written_age_days']} j), "
        f"derniere operation {e['last_operation_on']} ({e['last_operation_age_days']} j)\n"
    )
    r = result["replay"]
    sys.stdout.write(f"jours {r['days']}, en retard {r['late_days']}\n")
    for name, scores in r["candidates"].items():
        for s in scores:
            sys.stdout.write(
                f"{name} {s['threshold_days']} j : fausses {s['false_alarm_days']} "
                f"({s['false_alarm_share']}), manques {s['missed_late_days']} ({s['missed_share']})\n"
            )
    w = result["watchdog"]
    sys.stdout.write(
        f"surveillant : code {w['exit_code']}, {len(w['alerts'])} alerte(s), "
        f"trace dans health {w['watchdog_trace_in_health']}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
