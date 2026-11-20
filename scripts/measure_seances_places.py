"""Phase 0 de F11 — séances des places : le calendrier contre l'opérateur.

    python -m scripts.measure_seances_places [--out <f>]

Hors réseau : relit la transcription `docs/phase0/seances-places-temoins.json`
(pages officielles gelées le 2026-11-18, complétées place par place en F11-0b,
champ `complement`) et la compare au calendrier
`exchange_calendars` installé, selon les quatre critères du protocole
`docs/phase0/seances-places.md` §3, fixés avant la lecture (`4537cd7`).
Code de sortie : 0 si au moins une place par région tient, 1 sinon.

La fenêtre s'arrête au 2027-11-18, `last_session` du calendrier le jour de la
lecture : le calendrier est construit sur des bornes EXPLICITES, sinon il
glisserait d'un jour à chaque relecture et la mesure ne se rejouerait pas.

La trace complète va dans `--out` (UTF-8) ; la sortie standard reste en ASCII
(console cp1252 du poste).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import exchange_calendars as xcals
import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
TEMOINS = RACINE / "docs" / "phase0" / "seances-places-temoins.json"
SORTIE = RACINE / "docs" / "phase0" / "seances-places.json"

DEBUT = date(2026, 1, 1)
FIN_CALENDRIER = date(2027, 11, 18)  # last_session lu le 2026-11-18
# Séance ordinaire de référence pour les horaires (C3) : un mardi sans fête.
SEANCE_REFERENCE = date(2026, 11, 17)

REGIONS = {
    "Amériques": ("XNYS", "XNAS", "XTSE"),
    "Europe": ("XLON", "XPAR", "XETR"),
    "Asie-Pacifique": ("XTKS", "XHKG", "XKRX", "XASX"),
}


def _jours_ouvres(debut: date, fin: date) -> list[date]:
    n = (fin - debut).days + 1
    return [d for d in (debut + timedelta(i) for i in range(n)) if d.weekday() < 5]


def _hhmm(ts: pd.Timestamp, tz: Any) -> str:
    local = ts.tz_convert(tz)
    s = local.strftime("%H:%M")
    return s if local.second == 0 else local.strftime("%H:%M:%S")


def calendrier(mic: str) -> Any:
    return xcals.get_calendar(mic, start="2025-12-01", end=FIN_CALENDRIER.isoformat())


def comparer(mic: str, temoin: dict[str, Any]) -> dict[str, Any]:
    """Les quatre critères pour une place. Un critère non jugeable vaut None."""
    cal = calendrier(mic)
    out: dict[str, Any] = {"mic": mic, "timezone": str(cal.tz)}

    if temoin.get("closed") is None:
        out.update(C1=None, C2=None, C3=None, C4=False,
                   raison=temoin.get("unreadable"), sert=False)
        out["hours_witness"] = temoin.get("hours")
        return out

    c_debut = max(DEBUT, date.fromisoformat(temoin["coverage"][0]))
    c_fin = min(FIN_CALENDRIER, date.fromisoformat(temoin["coverage"][1]))
    out["fenetre"] = [c_debut.isoformat(), c_fin.isoformat()]
    jours = _jours_ouvres(c_debut, c_fin)
    dans = {d.isoformat() for d in jours}

    # C1 — fermetures complètes.
    fermes_cal = {d.isoformat() for d in jours if not cal.is_session(pd.Timestamp(d))}
    fermes_op = {d for d in temoin["closed"] if d in dans}
    out["C1_detail"] = {
        "fermes_operateur": len(fermes_op),
        "fermes_calendrier": len(fermes_cal),
        "fermes_seulement_operateur": sorted(fermes_op - fermes_cal),
        "fermes_seulement_calendrier": sorted(fermes_cal - fermes_op),
    }
    out["C1"] = fermes_op == fermes_cal

    # C2 — séances spéciales (clôture anticipée, ouverture retardée).
    seances = [d for d in jours if cal.is_session(pd.Timestamp(d))]
    spec_cal: dict[str, dict[str, str]] = {}
    ec = {pd.Timestamp(x).date() for x in cal.early_closes}
    lo = {pd.Timestamp(x).date() for x in cal.late_opens}
    for d in seances:
        ts = pd.Timestamp(d)
        if d in ec:
            spec_cal[d.isoformat()] = {"kind": "early_close", "time": _hhmm(cal.session_close(ts), cal.tz)}
        if d in lo:
            spec_cal[d.isoformat()] = {"kind": "late_open", "time": _hhmm(cal.session_open(ts), cal.tz)}
    spec_op = {s["date"]: {"kind": s["kind"], "time": s["time"]}
               for s in temoin["special"] if s["date"] in dans}
    heures_absentes = sorted(d for d, s in spec_op.items() if s["time"] is None)
    ecarts = []
    for d in sorted(set(spec_cal) | set(spec_op)):
        a, b = spec_op.get(d), spec_cal.get(d)
        if a is None or b is None or a["kind"] != b["kind"]:
            ecarts.append({"date": d, "operateur": a, "calendrier": b})
        elif a["time"] is not None and a["time"] != b["time"]:
            ecarts.append({"date": d, "operateur": a, "calendrier": b})
    out["C2_detail"] = {"speciales_operateur": len(spec_op), "speciales_calendrier": len(spec_cal),
                        "ecarts": ecarts, "heures_non_publiees": heures_absentes,
                        "calendrier": spec_cal}
    if ecarts:
        out["C2"] = False
    elif heures_absentes:
        out["C2"] = None  # dates d'accord, heure non jugeable
    else:
        out["C2"] = True

    # C3 — horaires d'une séance ordinaire.
    ref = pd.Timestamp(SEANCE_REFERENCE)
    cal_h = {"open": _hhmm(cal.session_open(ref), cal.tz),
             "close": _hhmm(cal.session_close(ref), cal.tz),
             "break": None}
    if cal.sessions_has_break(ref, ref).any():
        cal_h["break"] = [_hhmm(cal.session_break_start(ref), cal.tz),
                          _hhmm(cal.session_break_end(ref), cal.tz)]
    out["C3_detail"] = {"seance_reference": SEANCE_REFERENCE.isoformat(),
                        "operateur": temoin.get("hours"), "calendrier": cal_h}
    h = temoin.get("hours")
    if h is None:
        out["C3"] = None
    else:
        # §7, règle R1 (F11-0b-2) : une ouverture publiée comme fenêtre tirée
        # au sort se juge à la FIN de la fenêtre, l'instant où elle est certaine.
        fenetre = h.get("open_window")
        ouverture = _hhmm(pd.Timestamp(f"2026-01-01 {fenetre['end']}", tz="UTC"), "UTC") if fenetre else h["open"]
        out["C3_detail"]["ouverture_jugee"] = ouverture
        out["C3"] = (ouverture == cal_h["open"] and h["close"] == cal_h["close"]
                     and h["break"] == cal_h["break"])

    out["C4"] = True
    out["sert"] = bool(out["C1"] and out["C2"] and out["C3"] and out["C4"])
    return out


def mesurer(temoins: dict[str, Any]) -> dict[str, Any]:
    places = {mic: comparer(mic, t) for mic, t in temoins["places"].items()}
    par_region = {r: [m for m in mics if places[m]["sert"]] for r, mics in REGIONS.items()}
    decision = ("F11-1_route_a_la_requete" if all(par_region.values())
                else "F11_bloque_region_sans_place")
    return {"version_calendrier": xcals.__version__,
            "fenetre": [DEBUT.isoformat(), FIN_CALENDRIER.isoformat()],
            "places": places, "servies_par_region": par_region, "decision": decision}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=SORTIE)
    args = ap.parse_args(argv)
    temoins = json.loads(TEMOINS.read_text(encoding="utf-8"))
    res = mesurer(temoins)
    args.out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for mic, p in res["places"].items():
        sys.stdout.write(f"{mic}: C1={p['C1']} C2={p['C2']} C3={p['C3']} C4={p['C4']} sert={p['sert']}\n")
    sys.stdout.write(f"decision: {res['decision']}\n")
    return 0 if res["decision"] == "F11-1_route_a_la_requete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
