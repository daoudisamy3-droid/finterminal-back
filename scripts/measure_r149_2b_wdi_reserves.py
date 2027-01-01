"""R149-2b / P25-2b — réserves hors or et mois d'importations (Banque mondiale, WDI).

    python -m scripts.measure_r149_2b_wdi_reserves

R149 a déjà compté la couverture (39 pays sur 40 chacune,
`docs/phase0/etats-budget-dette.md`). Cette sonde ne relit que ce qu'il faut
pour servir les deux séries dans le job `worldbank_wdi` (R131) sans rien
écrire de mémoire :

- la licence, l'unité, la périodicité et le producteur d'origine, lus dans
  les métadonnées de la série (`/v2/sources/2/series/<code>/metadata`) ;
- la réponse de l'API telle que le job la lira (`parse_indicator`) : lignes,
  valeurs, première et dernière année, date de publication ;
- la couverture sur le panel de R149 (gel `etats-budget-dette.json`), relue
  par le parseur du dépôt, pour voir si elle tient.

Critères fixés d'avance (poussés avec ce script, avant la mesure) :

- C1 licence `CC BY-4.0` sur chacune, sinon la série n'entre pas ;
- C2 au moins 30 pays sur 40 avec une valeur en 2023 ou après ;
- C3 la valeur hors or est positive et inférieure ou égale aux réserves
  totales (`FI.RES.TOTL.CD`) pour chaque pays-année où les deux existent :
  sinon la série ne veut pas dire ce que son nom dit.

Gel : `docs/phase0/etats-reserves-bm.json`. Codes de sortie : 0 écrit ;
3 la source n'a pas répondu, rien n'est écrit.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import wdi  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]
GEL = RACINE / "docs" / "phase0" / "etats-reserves-bm.json"
PANEL_GEL = RACINE / "docs" / "phase0" / "etats-budget-dette.json"
AGENT = "FinTerminal/1.0 (measurement probe)"
SERIES = ("FI.RES.XGLD.CD", "FI.RES.TOTL.MO")
TOTAL = "FI.RES.TOTL.CD"
RECENT_MIN = 2023
SEUIL_PAYS = 30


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
            parsed = {c: _indicator(client, c, entities) for c in (*SERIES, TOTAL)}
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
        "series": {},
    }
    for code in SERIES:
        meta = metas[code]
        vals = valeurs[code]
        periodes = sorted({p for (_, p) in vals})
        par_pays: dict[str, list[str]] = {}
        for (ent, per) in vals:
            par_pays.setdefault(ent, []).append(per)
        recents = [p for p in panel if any(int(a) >= RECENT_MIN for a in par_pays.get(p, []))]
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
            "premiere_annee": periodes[0] if periodes else None,
            "derniere_annee": periodes[-1] if periodes else None,
            "panel_recents": len(recents),
            "panel_absents": sorted(set(panel) - set(recents)),
            "derniere_annee_par_pays": {p: max(par_pays[p]) for p in panel if p in par_pays},
            "C1_licence": meta.get("License_Type") == "CC BY-4.0",
            "C2_couverture": len(recents) >= SEUIL_PAYS,
        }
    # C3 : hors or ≤ total, et positif.
    total = valeurs[TOTAL]
    hors = valeurs["FI.RES.XGLD.CD"]
    communs = [k for k in hors if k in total]
    # Tolérance en valeur absolue : `total * (1 + 1e-9)` RÉTRÉCIT un total
    # négatif, et le Tchad 1968-69 (les deux séries égales, négatives) sortait
    # « hors or au-dessus du total » sur un écart d'arrondi (mesuré).
    au_dessus = [k for k in communs if hors[k] > total[k] + abs(total[k]) * 1e-9]
    negatifs = [k for k in hors if hors[k] < 0]
    out["C3"] = {
        "paires": len(communs),
        "hors_or_superieur_au_total": len(au_dessus),
        "exemples_au_dessus": [f"{e} {p}" for (e, p) in au_dessus[:10]],
        "negatifs": len(negatifs),
        "exemples_negatifs": [f"{e} {p} {hors[(e, p)]:.0f}" for (e, p) in sorted(negatifs)],
        "tenu": not au_dessus and not negatifs,
    }
    # Exemple lisible : la France, dernière année commune.
    fra = sorted(p for (e, p) in communs if e == "FRA")
    if fra:
        a = fra[-1]
        out["exemple_FRA"] = {
            "annee": a,
            "total_usd": total[("FRA", a)],
            "hors_or_usd": hors[("FRA", a)],
            "or_par_difference_usd": total[("FRA", a)] - hors[("FRA", a)],
            "mois_importations": valeurs["FI.RES.TOTL.MO"].get(("FRA", a)),
        }
    GEL.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for code, s in out["series"].items():
        sys.stdout.write(
            f"{code} licence={s['licence']} unite={s['unite']} panel={s['panel_recents']}/40 "
            f"{s['premiere_annee']}-{s['derniere_annee']} C1={s['C1_licence']} C2={s['C2_couverture']}\n"
        )
    sys.stdout.write(f"C3 paires={out['C3']['paires']} tenu={out['C3']['tenu']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
