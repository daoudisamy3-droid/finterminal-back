"""R166 (P22-16) : l'agenda des rapports hebdomadaires de l'EIA sur les badges petrole et gaz : Phase 0.

    python -m scripts.measure_p22_eia_agenda           # mesure, sans reseau
    python -m scripts.measure_p22_eia_agenda --freeze  # ecrit docs/phase0/p22-eia-agenda.json

Deux pages de calendrier publiees par l'EIA sont lues depuis le pilote (curl, une par une,
copies dans `mesures/`, gitignore) :

- gaz : `https://ir.eia.gov/ngs/schedule.html` (200 direct) ->
  `mesures/eia_ngs_schedule.html` ;
- petrole : `https://www.eia.gov/petroleum/supply/weekly/schedule.php` sort en **403**
  (Akamai) depuis le pilote comme depuis `ir.eia.gov/wpsr/`. Seule la copie de la Wayback
  Machine du 2026-12-19 se lit (`web.archive.org/web/2026id_/...`, gzip) ->
  `mesures/eia_wpsr_wayback.html`. Une copie n'est pas la page vivante : dit dans le rapport.

Les trois lectures MCP du 2027-01-02 (`energy_gas_storage`, `energy_petroleum_status`,
`macro_calendar` sur 90 jours) sont figees plus bas, recopiees champ par champ.

CRITERES (fixes AVANT de regarder si une regle colle aux calendriers) :

- A1 servi : pour chacun des trois outils, quels champs de date de PUBLICATION portent une
  date ecrite (pas une regle) et jusqu'ou.
- A2 lu ou deduit : une date de sortie est « lue » si la source la porte pour cette semaine ;
  « deduite » si seule une regle (jour et heure habituels) la donne.
- A3 regle contre calendrier : une regle de jours feries federaux US (Lundi a mercredi pour le
  petrole ; jeudi, puis mardi et mercredi pour le gaz) est comparee, semaine par semaine, aux
  exceptions PUBLIEES. Mesure : exceptions publiees retrouvees, exceptions que la regle
  invente, exceptions publiees que la regle ne prevoit pas. Une seule ligne fausse suffit pour
  dire « une regle n'est pas un calendrier ».
- A4 horizon : derniere date d'exception publiee par chaque page, et ce que la page dit d'elle
  meme (« Updated »).

Sortie 0 si la mesure va au bout, 3 si une des deux copies manque.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GAZ_HTML = ROOT / "mesures" / "eia_ngs_schedule.html"
PETROLE_HTML = ROOT / "mesures" / "eia_wpsr_wayback.html"
GEL = ROOT / "docs" / "phase0" / "p22-eia-agenda.json"

# --- lectures MCP du 2027-01-02, recopiees (jamais ecrites de memoire) -----------------------
MCP = {
    "lu_le": "2027-01-02",
    "energy_gas_storage": {
        "period_end": "2026-12-25", "released_date": "2026-12-31",
        "released_time_et": "10:30 a.m.", "next_release_date": "2027-01-07",
        "published_at": "2026-12-31T14:34:13Z", "data_age_days": 8,
        "release": {"weekday": "thursday", "time_et": "10:30", "frequency": "weekly",
                    "source": "ir.eia.gov/ngs/ngs.html"},
    },
    "energy_petroleum_status": {
        "period_end": "2026-12-25", "origin": "eia_api_v2", "published_at": None,
        "published_at_unavailable_reason": "api_v2_serves_no_release_time",
        "data_age_days": 8,
        "release": {"weekday": "wednesday", "time_et": "10:30", "frequency": "weekly",
                    "source": "eia.gov/petroleum/supply/weekly"},
        "released_date": "absent du payload", "next_release_date": "absent du payload",
    },
    "macro_calendar_90j": {
        "source": "fred", "fenetre": ["2027-01-02", "2027-04-02"],
        "suivis": ["CPI", "PPI", "EMPLOYMENT", "GDP", "PCE", "RETAIL_SALES", "JOLTS",
                   "JOBLESS_CLAIMS", "INDUSTRIAL_PRODUCTION", "CONSUMER_SENTIMENT",
                   "HOUSING_STARTS"],
        "cles_rendues": {"JOBLESS_CLAIMS": 13, "CONSUMER_SENTIMENT": 3},
        "lignes_rendues": 16, "truncated": False, "fred_rows_read": 2507,
        "eia_parmi_les_suivis": False,
    },
}


def _texte(chemin: Path) -> str:
    brut = chemin.read_bytes()
    try:
        brut = gzip.decompress(brut)
    except OSError:
        pass
    t = brut.decode("utf-8", "replace")
    t = re.sub(r"<(script|style).*?</\1>", " ", t, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t.replace("&rsquo;", "'").replace("\u2019", "'"))


_MOIS = ("(?:January|February|March|April|May|June|July|August|September|October|"
         "November|December)")
_D = rf"{_MOIS} \d{{1,2}}, \d{{4}}"


def _date(s: str) -> date:
    return datetime.strptime(s, "%B %d, %Y").date()


def lire_gaz(t: str) -> list[dict]:
    rows = re.findall(
        rf"({_D})( - \(Updated\))? (Monday|Tuesday|Wednesday|Thursday|Friday) "
        rf"(\d{{1,2}}:\d{{2}} [ap]\.m\.) ([A-Z][^.]*?)(?= {_MOIS} \d|\s*$| EIA - )", t)
    return [{"date": _date(d).isoformat(), "maj": bool(u), "jour": j, "heure": h,
             "motif": m.strip()} for d, u, j, h, m in rows]


def lire_petrole(t: str) -> list[dict]:
    rows = re.findall(
        rf"({_D}) ({_D}) (Monday|Tuesday|Wednesday|Thursday|Friday) "
        rf"(\d{{1,2}}:\d{{2}} [ap]\.m\.) ([A-Z][A-Za-z' .]*?)(?= {_MOIS} \d|\s+Top )", t)
    return [{"semaine_au": _date(a).isoformat(), "date": _date(b).isoformat(),
             "jour": j, "heure": h, "motif": m.strip()} for a, b, j, h, m in rows]


# --- jours feries federaux US (statut : 5 U.S.C. 6103), avec report du week-end ---------------
def _nieme(annee: int, mois: int, jour_sem: int, n: int) -> date:
    d = date(annee, mois, 1)
    d += timedelta(days=(jour_sem - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _dernier(annee: int, mois: int, jour_sem: int) -> date:
    d = date(annee + (mois == 12), mois % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - jour_sem) % 7)


def feries(annee: int) -> dict[date, str]:
    fixes = {date(annee, 1, 1): "Jour de l'An", date(annee, 6, 19): "Juneteenth",
             date(annee, 7, 4): "Fete nationale", date(annee, 11, 11): "Veterans Day",
             date(annee, 12, 25): "Noel"}
    out = {}
    for d, nom in fixes.items():
        if d.weekday() == 5:
            d -= timedelta(days=1)
        elif d.weekday() == 6:
            d += timedelta(days=1)
        out[d] = nom
    out[_nieme(annee, 1, 0, 3)] = "Martin Luther King"
    out[_nieme(annee, 2, 0, 3)] = "Presidents Day"
    out[_dernier(annee, 5, 0)] = "Memorial Day"
    out[_nieme(annee, 9, 0, 1)] = "Labor Day"
    out[_nieme(annee, 10, 0, 2)] = "Columbus Day"
    out[_nieme(annee, 11, 3, 4)] = "Thanksgiving"
    return out


def tous_feries(a0: int, a1: int) -> dict[date, str]:
    out: dict[date, str] = {}
    for a in range(a0 - 1, a1 + 2):
        out.update(feries(a))
    return out


def jours(debut: date, fin: date, jour_sem: int):
    d = debut + timedelta(days=(jour_sem - debut.weekday()) % 7)
    while d <= fin:
        yield d
        d += timedelta(weeks=1)


def regle_petrole(fer: dict[date, str], mercredi: date) -> date | None:
    """Mercredi normal ; un ferie du lundi au mercredi de la semaine -> jeudi."""
    lundi = mercredi - timedelta(days=2)
    if any(lundi + timedelta(days=i) in fer for i in range(3)):
        return mercredi + timedelta(days=1)
    return None


def regle_gaz(fer: dict[date, str], jeudi: date) -> date | None:
    """Jeudi normal ; ferie le jeudi -> mercredi ; ferie le mardi ou le mercredi -> vendredi."""
    if jeudi in fer:
        return jeudi - timedelta(days=1)
    if (jeudi - timedelta(days=1)) in fer or (jeudi - timedelta(days=2)) in fer:
        return jeudi + timedelta(days=1)
    return None


def comparer(publiees: set[date], predites: set[date], nom_norm: str) -> dict:
    return {
        "publiees": len(publiees), "predites_par_la_regle": len(predites),
        "retrouvees": sorted(d.isoformat() for d in publiees & predites),
        "inventees_par_la_regle": sorted(d.isoformat() for d in predites - publiees),
        "non_prevues_par_la_regle": sorted(d.isoformat() for d in publiees - predites),
        "note": nom_norm,
    }


def mesure() -> dict | None:
    if not (GAZ_HTML.exists() and PETROLE_HTML.exists()):
        return None
    tg, tp = _texte(GAZ_HTML), _texte(PETROLE_HTML)
    gaz, pet = lire_gaz(tg), lire_petrole(tp)
    fer = tous_feries(2025, 2027)

    # Gaz : fenetre 2025-01-01 -> 2027-12-31, exceptions publiees = date de remplacement.
    pub_gaz = {date.fromisoformat(r["date"]) for r in gaz}
    pred_gaz = {r for j in jours(date(2025, 1, 1), date(2027, 12, 31), 3)
                if (r := regle_gaz(fer, j)) is not None}
    # Petrole : la page couvre 2026-01 -> 2028-01 ; comparer sur 2026-01-01 -> 2027-12-31.
    pub_pet = {date.fromisoformat(r["date"]) for r in pet
               if date.fromisoformat(r["date"]) <= date(2027, 12, 31)}
    pred_pet = {r for j in jours(date(2026, 1, 1), date(2027, 12, 31), 2)
                if (r := regle_petrole(fer, j)) is not None}

    return {
        "lu_le": MCP["lu_le"],
        "a1_servi": MCP,
        "pages": {
            "gaz": {"url": "https://ir.eia.gov/ngs/schedule.html", "http": 200,
                    "sha256": hashlib.sha256(GAZ_HTML.read_bytes()).hexdigest(),
                    "titre": "Weekly Natural Gas Storage Report Schedule",
                    "lignes": gaz},
            "petrole": {"url": "https://www.eia.gov/petroleum/supply/weekly/schedule.php",
                        "http_direct": 403, "lue_via": "web.archive.org/web/2026id_/ (copie du 2026-12-19)",
                        "sha256_copie": hashlib.sha256(PETROLE_HTML.read_bytes()).hexdigest(),
                        "titre": "Weekly Petroleum Status Report Schedule",
                        "lignes": pet},
        },
        "a3_gaz": comparer(pub_gaz, pred_gaz,
                           "regle : jeudi 10h30 ET ; ferie le jeudi -> mercredi ; "
                           "ferie mardi ou mercredi -> vendredi ; fenetre 2025-2027"),
        "a3_petrole": comparer(pub_pet, pred_pet,
                               "regle : mercredi 10h30 ET ; ferie lundi a mercredi -> jeudi ; "
                               "fenetre 2026-2027"),
        "a4_horizon": {
            "gaz_derniere_exception": max(r["date"] for r in gaz),
            "gaz_lignes_mises_a_jour": [r["date"] for r in gaz if r["maj"]],
            "petrole_derniere_exception": max(r["date"] for r in pet),
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args()
    res = mesure()
    if res is None:
        sys.stdout.write("copies absentes dans mesures/ : relire les deux pages (voir l'en-tete)\n")
        return 3
    for cle in ("a3_gaz", "a3_petrole"):
        r = res[cle]
        sys.stdout.write(
            f"{cle}: publiees={r['publiees']} retrouvees={len(r['retrouvees'])} "
            f"inventees={r['inventees_par_la_regle']} non_prevues={r['non_prevues_par_la_regle']}\n"
        )
    sys.stdout.write(f"a4: {json.dumps(res['a4_horizon'])}\n")
    if a.freeze:
        GEL.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        sys.stdout.write(f"gel ecrit : {GEL.name}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
