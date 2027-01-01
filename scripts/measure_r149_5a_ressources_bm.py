"""R149-5a / P25-5a — terres arables, rentes des ressources et eau (Banque mondiale, WDI).

    python -m scripts.measure_r149_5a_ressources_bm

R149 a déjà compté la couverture récente (`docs/phase0/etats-budget-dette.md`) :
terres arables 40/40 (2024), rentes des ressources et rentes pétrolières 0/40
(la Banque mondiale s'arrête en 2021), eau renouvelable par habitant et stress
hydrique 0/40 (arrêtés en 2022). Cette sonde ne relit que ce qu'il faut pour
servir ces cinq séries dans le job `worldbank_wdi` (R131) sans rien écrire de
mémoire, et pour fonder la règle d'ÂGE qui doit empêcher de les montrer comme
récentes :

- licence, unité, périodicité, producteur d'origine, lus dans les métadonnées
  de chaque série (`/v2/sources/2/series/<code>/metadata`) ;
- la réponse de l'API telle que le job la lira (`parse_indicator`) ;
- la couverture sur le panel de R149 (gel `etats-budget-dette.json`) ;
- le RETARD de chaque pays du panel : année de publication de la base
  (`lastupdated`) moins la dernière année avec une valeur. Calibré sur les
  séries que le job sert déjà (croissance, inflation, population, réserves),
  réputées à jour.

Critères fixés d'avance (poussés avec ce script, avant la mesure) :

- C1 licence `CC BY-4.0` sur chacune, sinon la série n'entre pas ;
- C2 au moins 30 pays sur 40 avec AU MOINS UNE valeur (quelle qu'en soit
  l'année) : ces séries entrent pour être servies avec leur âge, la
  récence n'est pas une condition d'entrée, elle est servie ;
- C3 sens : rentes pétrolières ≤ rentes totales pour chaque pays-année où les
  deux existent (le pétrole est une part des rentes totales) ; terres arables
  entre 0 et 100 % ; eau par habitant ≥ 0 ; stress hydrique ≥ 0 (il PEUT
  dépasser 100 % : prélèvements au-delà de la ressource renouvelable) ;
- C4 la règle d'âge : un retard de `SEUIL_RETARD` ans ou plus marque la série
  « figée à la source ». Elle tient si AUCUNE série de calibrage ne dépasse
  ce seuil sur plus de 2 pays du panel sur 40 (des pays réellement en
  retard existent : ce sont eux que la règle doit nommer) ET si les rentes
  et l'eau le dépassent sur au moins 30 pays sur 40. Sinon la règle est
  fausse, et elle n'est pas codée.

Gel : `docs/phase0/etats-ressources-bm.json`. Codes de sortie : 0 écrit ;
3 la source n'a pas répondu, rien n'est écrit.
"""

from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import wdi  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]
GEL = RACINE / "docs" / "phase0" / "etats-ressources-bm.json"
PANEL_GEL = RACINE / "docs" / "phase0" / "etats-budget-dette.json"
AGENT = "FinTerminal/1.0 (measurement probe)"
SERIES = (
    "AG.LND.ARBL.ZS",
    "NY.GDP.TOTL.RT.ZS",
    "NY.GDP.PETR.RT.ZS",
    "ER.H2O.INTR.PC",
    "ER.H2O.FWST.ZS",
)
#: Séries que le job sert déjà, annuelles, réputées à jour : le calibrage.
CALIBRAGE = ("NY.GDP.MKTP.KD.ZG", "FP.CPI.TOTL.ZG", "SP.POP.TOTL", "FI.RES.XGLD.CD", "FI.RES.TOTL.MO")
FIGEES = ("NY.GDP.TOTL.RT.ZS", "NY.GDP.PETR.RT.ZS", "ER.H2O.INTR.PC", "ER.H2O.FWST.ZS")
RECENT_MIN = 2023
SEUIL_PAYS = 30
SEUIL_RETARD = 3
TOLERANCE_CALIBRAGE = 2


def _panel() -> list[str]:
    gel = json.loads(PANEL_GEL.read_text(encoding="utf-8"))
    panel = gel.get("panel")
    if isinstance(panel, dict):
        panel = panel.get("pays") or panel.get("codes")
    if not isinstance(panel, list) or not panel:
        raise SystemExit("panel introuvable dans le gel R149")
    return [p["iso3"] if isinstance(p, dict) else p for p in panel]


def _metadata(client: httpx.Client, code: str) -> dict[str, str]:
    r = client.get(f"{wdi.API_BASE}/sources/2/series/{code}/metadata", params={"format": "json"})
    r.raise_for_status()
    src = r.json()["source"][0]["concept"][0]["variable"][0]["metatype"]
    return {m["id"]: m["value"] for m in src}


def _indicator(client: httpx.Client, code: str, entities: dict[str, Any]) -> dict[str, Any]:
    r = client.get(
        f"{wdi.API_BASE}/country/all/indicator/{code}",
        params={"format": "json", "per_page": wdi.PER_PAGE},
    )
    r.raise_for_status()
    # Le parseur du dépôt refuse un code hors périmètre : on l'ouvre le temps
    # de la mesure, sans toucher au module.
    saved = dict(wdi.INDICATORS)
    wdi.INDICATORS.setdefault(code, {"key": code, "unit": "?", "label": code})
    try:
        parsed, reason = wdi.parse_indicator(r.json(), code, entities)
    finally:
        wdi.INDICATORS.clear()
        wdi.INDICATORS.update(saved)
    if parsed is None:
        raise SystemExit(f"{code} illisible : {reason}")
    return parsed


def retards(parsed: dict[str, Any], panel: list[str]) -> dict[str, int | None]:
    """Par pays du panel : année de publication − dernière année avec valeur."""
    published = parsed["last_updated"]
    last: dict[str, int] = {}
    for row in parsed["rows"]:
        if row["value"] is not None:
            year = int(row["period"][:4])
            last[row["entity_code"]] = max(last.get(row["entity_code"], year), year)
    return {p: (published.year - last[p]) if (published and p in last) else None for p in panel}


def main() -> int:
    panel = _panel()
    try:
        with httpx.Client(headers={"User-Agent": AGENT}, timeout=120.0) as client:
            r = client.get(f"{wdi.API_BASE}/country", params={"format": "json", "per_page": 400})
            r.raise_for_status()
            entities, reason = wdi.parse_countries(r.json())
            if entities is None:
                raise SystemExit(f"liste des entités illisible : {reason}")
            metas = {c: _metadata(client, c) for c in SERIES}
            parsed = {c: _indicator(client, c, entities) for c in (*SERIES, *CALIBRAGE)}
    except httpx.HTTPError as exc:
        sys.stdout.write(f"source muette : {type(exc).__name__}\n")
        return 3

    valeurs: dict[str, dict[tuple[str, str], float]] = {
        c: {(row["entity_code"], row["period"]): row["value"] for row in p["rows"] if row["value"] is not None}
        for c, p in parsed.items()
    }
    out: dict[str, Any] = {
        "mesure_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "panel": panel,
        "seuil_retard": SEUIL_RETARD,
        "series": {},
        "calibrage": {},
    }
    for code in SERIES:
        meta = metas[code]
        vals = valeurs[code]
        periodes = sorted({p for (_, p) in vals})
        par_pays: dict[str, list[str]] = {}
        for (ent, per) in vals:
            par_pays.setdefault(ent, []).append(per)
        presents = [p for p in panel if p in par_pays]
        recents = [p for p in panel if any(int(a) >= RECENT_MIN for a in par_pays.get(p, []))]
        ret = retards(parsed[code], panel)
        connus = [v for v in ret.values() if v is not None]
        agregats = [r for r in parsed[code]["rows"] if r["entity_kind"] == "aggregate" and r["value"] is not None]
        out["series"][code] = {
            "nom_source": meta.get("IndicatorName"),
            "licence": meta.get("License_Type"),
            "unite": meta.get("Unitofmeasure"),
            "periodicite": meta.get("Periodicity"),
            "producteur": meta.get("Source"),
            "definition": meta.get("Longdefinition"),
            "publie_le": parsed[code]["last_updated"].isoformat() if parsed[code]["last_updated"] else None,
            "lignes": len(parsed[code]["rows"]),
            "lignes_avec_valeur": len(vals),
            "agregats_avec_valeur": len(agregats),
            "premiere_annee": periodes[0] if periodes else None,
            "derniere_annee": periodes[-1] if periodes else None,
            "panel_presents": len(presents),
            "panel_recents": len(recents),
            "panel_absents": sorted(set(panel) - set(presents)),
            "derniere_annee_par_pays": {p: max(par_pays[p]) for p in presents},
            "retard_median": statistics.median(connus) if connus else None,
            "panel_au_dela_du_seuil": sorted(p for p, v in ret.items() if v is not None and v >= SEUIL_RETARD),
            "C1_licence": meta.get("License_Type") == "CC BY-4.0",
            "C2_couverture": len(presents) >= SEUIL_PAYS,
        }
    for code in CALIBRAGE:
        ret = retards(parsed[code], panel)
        connus = [v for v in ret.values() if v is not None]
        out["calibrage"][code] = {
            "publie_le": parsed[code]["last_updated"].isoformat() if parsed[code]["last_updated"] else None,
            "retard_median": statistics.median(connus) if connus else None,
            "retard_max": max(connus) if connus else None,
            "distribution": {str(k): connus.count(k) for k in sorted(set(connus))},
            "panel_au_dela_du_seuil": sorted(p for p, v in ret.items() if v is not None and v >= SEUIL_RETARD),
        }

    # C3 : le sens des valeurs.
    tot, petr = valeurs["NY.GDP.TOTL.RT.ZS"], valeurs["NY.GDP.PETR.RT.ZS"]
    communs = [k for k in petr if k in tot]
    petr_au_dessus = sorted(k for k in communs if petr[k] > tot[k] + 1e-9)
    arable_hors = sorted(k for k, v in valeurs["AG.LND.ARBL.ZS"].items() if not 0 <= v <= 100)
    eau_neg = sorted(k for k, v in valeurs["ER.H2O.INTR.PC"].items() if v < 0)
    stress_neg = sorted(k for k, v in valeurs["ER.H2O.FWST.ZS"].items() if v < 0)
    stress_100 = sorted(
        (k for k, v in valeurs["ER.H2O.FWST.ZS"].items() if v > 100 and k[0] in panel),
        key=lambda k: -valeurs["ER.H2O.FWST.ZS"][k],
    )
    out["C3"] = {
        "paires_rentes": len(communs),
        "petrole_au_dessus_du_total": len(petr_au_dessus),
        "exemples_petrole_au_dessus": [f"{e} {p}" for (e, p) in petr_au_dessus[:10]],
        "arable_hors_0_100": len(arable_hors),
        "eau_par_habitant_negative": len(eau_neg),
        "stress_negatif": len(stress_neg),
        "stress_au_dessus_de_100_panel": [
            f"{e} {p} {valeurs['ER.H2O.FWST.ZS'][(e, p)]:.1f}" for (e, p) in stress_100[:10]
        ],
        "tenu": not petr_au_dessus and not arable_hors and not eau_neg and not stress_neg,
    }
    # C4 : la règle d'âge.
    calibrage_ok = all(len(c["panel_au_dela_du_seuil"]) <= TOLERANCE_CALIBRAGE for c in out["calibrage"].values())
    figees_ok = all(
        len(out["series"][c]["panel_au_dela_du_seuil"]) >= SEUIL_PAYS for c in FIGEES
    )
    out["C4"] = {"calibrage_sous_le_seuil": calibrage_ok, "figees_au_dessus": figees_ok, "tenu": calibrage_ok and figees_ok}

    # Exemple lisible : l'Arabie saoudite, dernière année de chaque série.
    out["exemple_SAU"] = {
        c: (
            lambda ans: {"annee": ans[-1], "valeur": valeurs[c][("SAU", ans[-1])]} if ans else None
        )(sorted(p for (e, p) in valeurs[c] if e == "SAU"))
        for c in SERIES
    }
    GEL.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for code, s in out["series"].items():
        sys.stdout.write(
            f"{code} licence={s['licence']} unite={s['unite']} panel={s['panel_presents']}/40 "
            f"recents={s['panel_recents']} {s['premiere_annee']}-{s['derniere_annee']} "
            f"retard_median={s['retard_median']} C1={s['C1_licence']} C2={s['C2_couverture']}\n"
        )
    for code, c in out["calibrage"].items():
        sys.stdout.write(f"calibrage {code} distribution={c['distribution']} au_dela={c['panel_au_dela_du_seuil']}\n")
    sys.stdout.write(f"C3 tenu={out['C3']['tenu']} C4 tenu={out['C4']['tenu']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
