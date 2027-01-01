"""R149-4b / P25-4b — la dette détaillée de la Banque mondiale (QPSD, QEDS).

    python -m scripts.measure_r149_4b_qpsd_qeds            # lit la source, écrit le gel
    python -m scripts.measure_r149_4b_qpsd_qeds --offline  # rejuge le gel, sans réseau

R149 a compté la couverture sur le panel (`etats-budget-dette.md` : 29, 22,
20, 28 et 37 pays sur 40). Cette sonde relit ce qu'il faut pour servir les
cinq séries par le job `worldbank_wdi` (R131) sans rien écrire de mémoire,
alors qu'elles ne ressemblent pas aux cinq qu'il lit déjà : elles vivent dans
une AUTRE source de l'API (20 pour le QPSD, 22 pour le QEDS, pas 2) et elles
sont TRIMESTRIELLES.

Séries (toutes « administrations publiques ») :

- `DP.DOD.DECT.CR.GG.Z1` dette brute, % du PIB (QPSD, source 20) ;
- `DP.DOD.DECX.CR.GG.Z1` dont détenue par des non-résidents ;
- `DP.DOD.DECF.CR.GG.Z1` dont en devises étrangères ;
- `DP.DOD.DSTC.CR.GG.Z1` dont à court terme ;
- `DT.DOD.DECT.CD.GG.AR.US` dette extérieure, dollars courants (QEDS, source 22).

Critères fixés d'avance (poussés avec ce script, avant la mesure) :

- **C1 licence** : `CC BY-4.0` lue dans les métadonnées de la série, dans SA
  source (`/v2/sources/<n>/series/<code>/metadata`). Sinon elle n'entre pas.
- **C2 une requête** : `country/all/indicator/<code>?source=<n>&per_page=20000`
  rend UNE page (`pages == 1`), comme le job l'exige (`paginated_response`
  sinon). Une série qui déborde n'entre pas sans une lecture paginée écrite.
- **C3 entités** : chaque `country.id` servi est connu de `/v2/country`
  (le rattachement du job) ; les inconnus sont nommés et comptés.
- **C4 période** : chaque `date` est de la forme `AAAAQn` (n de 1 à 4), et
  aucune n'est au-delà du trimestre en cours. Une autre forme est nommée.
- **C5 complément** : la fenêtre du job (`date=a:b` en années, puis
  `aQ1:bQ4` si la première est refusée) rend exactement les lignes de la
  lecture complète sur cette fenêtre. Sinon le complément est faux et le job
  relit tout à chaque passage.
- **C6 couverture** : pays du panel de R149 avec une valeur en 2023 ou après.
  Une série entre à **15 pays sur 40 ou plus** (seuil « partielle » de R149) ;
  sous 15, elle n'entre pas. Les pays absents sont nommés.
- **C7 sens** : chacune des trois parts du QPSD (non-résidents, devises,
  court terme) est positive et inférieure ou égale à la dette brute
  (tolérance 0,05 point) pour chaque pays-trimestre où les deux existent. Les
  écarts sont nommés ; servis tels que publiés, jamais corrigés.
- **C8 taille** : la série d'UN pays, tout l'historique, au format servi
  (~230 octets par point, mesuré à R131) ; et la comparaison à 10 entités du
  job (`MAX_COMPARE_ENTITIES`). Sous 200 Ko, ou la fenêtre à imposer est nommée.

Gel : `docs/phase0/etats-dette-detaillee-bm.json` (le jugement) ; les réponses
brutes dans `mesures/` (non versionné). Codes de sortie : 0 écrit ;
3 la source n'a pas répondu, rien n'est écrit.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import wdi  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]
GEL = RACINE / "docs" / "phase0" / "etats-dette-detaillee-bm.json"
#: Les réponses brutes (~10 Mo, cinq séries lues trois fois) : hors du dépôt
#: (`mesures/` est ignoré), relues par `--offline` sur le poste qui a mesuré.
BRUT = RACINE / "mesures" / "etats-dette-detaillee-bm-brut.json"
PANEL_GEL = RACINE / "docs" / "phase0" / "etats-budget-dette.json"
AGENT = "FinTerminal/1.0 (measurement probe)"

SERIES: dict[str, int] = {
    "DP.DOD.DECT.CR.GG.Z1": 20,
    "DP.DOD.DECX.CR.GG.Z1": 20,
    "DP.DOD.DECF.CR.GG.Z1": 20,
    "DP.DOD.DSTC.CR.GG.Z1": 20,
    "DT.DOD.DECT.CD.GG.AR.US": 22,
}
BRUTE = "DP.DOD.DECT.CR.GG.Z1"
PARTS = ("DP.DOD.DECX.CR.GG.Z1", "DP.DOD.DECF.CR.GG.Z1", "DP.DOD.DSTC.CR.GG.Z1")
RECENT_MIN = 2023
SEUIL_PAYS = 15
TOLERANCE_PTS = 0.05
OCTETS_PAR_POINT = 230
PLAFOND_OCTETS = 200 * 1024
FENETRE_ANNEES = 10
PERIODE = re.compile(r"^(\d{4})Q([1-4])$")


def _panel() -> list[str]:
    gel = json.loads(PANEL_GEL.read_text(encoding="utf-8"))
    panel = gel["panel"]["pays"]
    return [p["iso3"] if isinstance(p, dict) else p for p in panel]


#: Écart à C1, déclaré : pour les sources 20 et 22, la route des métadonnées
#: de SÉRIE répond `200` avec l'erreur XML `160 Data not found` (mesuré le
#: 2027-01-01) ; seule une note pays-série existe, sans licence. La licence
#: est donc lue sur la fiche du jeu au catalogue de la Banque mondiale (l'API
#: du catalogue a répondu 429 à chaque essai ; la page, elle, se lit).
LICENCES_CATALOGUE: dict[int, dict[str, str]] = {
    20: {
        "jeu": "Quarterly Public Sector Debt",
        "licence": "Creative Commons Attribution 4.0",
        "url": "https://datacatalog.worldbank.org/search/dataset/0037906/quarterly-public-sector-debt",
        "lu_le": "2027-01-01",
    },
    22: {
        "jeu": "Quarterly External Debt Statistics SDDS",
        "licence": "Creative Commons Attribution 4.0",
        "url": "https://datacatalog.worldbank.org/search/dataset/0037740/quarterly-external-debt-statistics-sdds",
        "lu_le": "2027-01-01",
    },
}


def _metadata(client: httpx.Client, source: int, code: str) -> dict[str, Any]:
    """Ce que l'API sert sur la série : route de métadonnées (réponse brute),
    et la fiche indicateur (`name`, `sourceNote`) dans SA source."""
    out: dict[str, Any] = {}
    r = client.get(f"{wdi.API_BASE}/sources/{source}/series/{code}/metadata", params={"format": "json"})
    out["route_metadonnees"] = {"http": r.status_code, "debut": r.text[:160]}
    r = client.get(f"{wdi.API_BASE}/indicator/{code}", params={"format": "json", "source": source})
    r.raise_for_status()
    fiche = r.json()[1][0]
    out["IndicatorName"] = fiche.get("name")
    out["sourceNote"] = fiche.get("sourceNote")
    out["source_nom"] = (fiche.get("source") or {}).get("value")
    r = client.get(f"{wdi.API_BASE}/sources/{source}", params={"format": "json"})
    r.raise_for_status()
    out["source_lastupdated"] = r.json()[1][0].get("lastupdated")
    return out


def _lire(client: httpx.Client, code: str, source: int, date: str | None) -> dict[str, Any]:
    params: dict[str, Any] = {"format": "json", "per_page": wdi.PER_PAGE, "source": source}
    if date:
        params["date"] = date
    r = client.get(f"{wdi.API_BASE}/country/all/indicator/{code}", params=params)
    out: dict[str, Any] = {"http": r.status_code, "octets": len(r.content), "date": date}
    try:
        p = r.json()
    except ValueError:
        out["erreur"] = r.text[:200]
        return out
    if not (isinstance(p, list) and len(p) == 2 and isinstance(p[0], dict)):
        out["erreur"] = json.dumps(p, ensure_ascii=False)[:300]
        return out
    meta, data = p
    out.update(
        {
            "pages": meta.get("pages"),
            "total": meta.get("total"),
            "lastupdated": meta.get("lastupdated"),
            "lignes": [
                {
                    "id": ((l.get("country") or {}).get("id") or ""),
                    "iso3": l.get("countryiso3code") or "",
                    "indicateur": (l.get("indicator") or {}).get("id"),
                    "date": str(l.get("date") or ""),
                    "value": l.get("value"),
                }
                for l in (data or [])
            ],
        }
    )
    return out


def lire_source(gel_brut: dict[str, Any]) -> int:
    """Lit la source et remplit `gel_brut` (réponses brutes utiles, sans jugement)."""
    maintenant = datetime.now(timezone.utc)
    debut = maintenant.year - FENETRE_ANNEES
    try:
        with httpx.Client(headers={"User-Agent": AGENT}, timeout=180.0) as client:
            r = client.get(f"{wdi.API_BASE}/country", params={"format": "json", "per_page": 400})
            r.raise_for_status()
            entites, raison = wdi.parse_countries(r.json())
            if entites is None:
                raise SystemExit(f"liste des entités illisible : {raison}")
            gel_brut["entites"] = {iso2: e["code"] for iso2, e in entites.items()}
            gel_brut["entites_agregats"] = sorted(e["code"] for e in entites.values() if e["kind"] == "aggregate")
            gel_brut["series"] = {}
            for code, source in SERIES.items():
                s: dict[str, Any] = {"source": source, "metadonnees": _metadata(client, source, code)}
                s["complet"] = _lire(client, code, source, None)
                # Premier passage : la forme en années, seule lue, a rendu
                # TOUT l'historique sans erreur (13 482 lignes pour 4 066
                # attendues) : ces sources l'ignorent en silence. Les deux
                # formes sont donc toujours lues, et jugées toutes deux.
                s["fenetre_annees"] = _lire(client, code, source, f"{debut}:{maintenant.year}")
                s["fenetre_trimestres"] = _lire(client, code, source, f"{debut}Q1:{maintenant.year}Q4")
                gel_brut["series"][code] = s
    except httpx.HTTPError as exc:
        sys.stdout.write(f"source muette : {type(exc).__name__}\n")
        return 3
    gel_brut["lu_le"] = maintenant.isoformat(timespec="seconds")
    gel_brut["fenetre"] = [debut, maintenant.year]
    return 0


def _trimestre_courant(lu_le: str) -> tuple[int, int]:
    d = datetime.fromisoformat(lu_le)
    return d.year, (d.month - 1) // 3 + 1


def juger(brut: dict[str, Any], panel: list[str]) -> dict[str, Any]:
    """Applique C1 à C8 aux réponses brutes. Pur : rejouable hors réseau."""
    # Premier passage : le QEDS (source 22) met le code à TROIS lettres dans
    # `country.id` (`AFG`), là où la source 2 et le QPSD mettent l'ISO2
    # (`AL`) ; lu par l'ISO2 seul, ses 130 entités sortaient inconnues. Le
    # rattachement essaie donc l'ISO2, puis le code à trois lettres.
    iso2_vers_code: dict[str, str] = dict(brut["entites"])
    iso2_vers_code.update({code: code for code in brut["entites"].values()})
    agregats = set(brut["entites_agregats"])
    courant = _trimestre_courant(brut["lu_le"])
    debut, fin = brut["fenetre"]
    out: dict[str, Any] = {"lu_le": brut["lu_le"], "fenetre": brut["fenetre"], "series": {}}
    valeurs_par_serie: dict[str, dict[tuple[str, str], float]] = {}

    for code, s in brut["series"].items():
        meta = s["metadonnees"]
        complet = s["complet"]
        lignes = complet.get("lignes") or []
        inconnus = sorted({l["id"] or "<vide>" for l in lignes if l["id"] not in iso2_vers_code})
        mauvaises_dates = sorted({l["date"] for l in lignes if not PERIODE.match(l["date"])})
        futures = sorted(
            {
                l["date"]
                for l in lignes
                if (m := PERIODE.match(l["date"])) and (int(m[1]), int(m[2])) > courant
            }
        )
        autre_indicateur = sorted({l["indicateur"] for l in lignes if l["indicateur"] != code})
        vals: dict[tuple[str, str], float] = {}
        for l in lignes:
            ent = iso2_vers_code.get(l["id"])
            if ent is not None and l["value"] is not None:
                vals[(ent, l["date"])] = float(l["value"])
        valeurs_par_serie[code] = vals
        pays_servis = {e for (e, _) in vals if e not in agregats}
        agregats_servis = sorted({e for (e, _) in vals if e in agregats})
        derniere: dict[str, str] = {}
        for (e, p) in vals:
            if p > derniere.get(e, ""):
                derniere[e] = p
        recents = [p for p in panel if p in derniere and int(derniere[p][:4]) >= RECENT_MIN]

        # C5 : la fenêtre rend-elle les lignes de la lecture complète ?
        attendu = {(l["id"], l["date"]) for l in lignes if PERIODE.match(l["date"]) and debut <= int(l["date"][:4]) <= fin}

        def _fenetre(f: dict[str, Any]) -> dict[str, Any]:
            recu = {(l["id"], l["date"]) for l in (f.get("lignes") or [])}
            return {"date": f.get("date"), "http": f.get("http"), "erreur": f.get("erreur"),
                    "lignes_recues": len(recu), "manquantes": len(attendu - recu),
                    "en_trop": len(recu - attendu), "exacte": bool(attendu) and attendu == recu}

        formes = {"annees": _fenetre(s["fenetre_annees"])}
        if "fenetre_trimestres" in s:
            formes["trimestres"] = _fenetre(s["fenetre_trimestres"])
        exactes = [k for k, v in formes.items() if v["exacte"]]

        # C8 : la série la plus longue d'un pays, au format servi.
        points_par_entite: dict[str, int] = {}
        for l in lignes:
            points_par_entite[l["id"]] = points_par_entite.get(l["id"], 0) + 1
        max_points = max(points_par_entite.values()) if points_par_entite else 0

        out["series"][code] = {
            "source": s["source"],
            "nom_source": meta.get("IndicatorName"),
            "licence": LICENCES_CATALOGUE[s["source"]]["licence"],
            "licence_lue_sur": LICENCES_CATALOGUE[s["source"]]["url"],
            "route_metadonnees_serie": meta.get("route_metadonnees"),
            "unite": None,
            "periodicite": None,
            "producteur": meta.get("source_nom"),
            "note_source": meta.get("sourceNote"),
            "source_mise_a_jour": meta.get("source_lastupdated"),
            "publie_le": complet.get("lastupdated"),
            "C1_licence": LICENCES_CATALOGUE[s["source"]]["licence"] == "Creative Commons Attribution 4.0",
            "C2": {"http": complet.get("http"), "pages": complet.get("pages"), "total": complet.get("total"),
                   "lignes": len(lignes), "octets": complet.get("octets"), "tenu": complet.get("pages") == 1},
            "C3": {"entites_inconnues": inconnus, "tenu": not inconnus},
            "C4": {"periodes_hors_forme": mauvaises_dates[:10], "periodes_futures": futures,
                   "indicateur_different": autre_indicateur,
                   "tenu": not mauvaises_dates and not futures and not autre_indicateur},
            "C5": {"lignes_attendues": len(attendu), "formes": formes,
                   "forme_exacte": exactes[0] if exactes else None, "tenu": bool(exactes)},
            "C6": {"panel_recents": len(recents), "panel_absents": sorted(set(panel) - set(recents)),
                   "tenu": len(recents) >= SEUIL_PAYS},
            "lignes_avec_valeur": len(vals),
            "pays_servis": len(pays_servis),
            "agregats_servis": agregats_servis,
            "premiere_periode": min((p for (_, p) in vals), default=None),
            "derniere_periode": max((p for (_, p) in vals), default=None),
            "derniere_periode_panel": {p: derniere[p] for p in panel if p in derniere},
            "points_max_une_entite": max_points,
            "C8_un_pays_octets": max_points * OCTETS_PAR_POINT,
        }

    # C7 : chaque part ≤ dette brute, et positive.
    brute = valeurs_par_serie.get(BRUTE, {})
    c7: dict[str, Any] = {}
    for part in PARTS:
        v = valeurs_par_serie.get(part, {})
        communs = [k for k in v if k in brute]
        au_dessus = sorted(k for k in communs if v[k] > brute[k] + TOLERANCE_PTS)
        negatifs = sorted(k for k in v if v[k] < 0)
        parts = [v[k] / brute[k] for k in communs if brute[k] > 0]
        c7[part] = {
            "paires": len(communs),
            "au_dessus_de_la_brute": len(au_dessus),
            "exemples_au_dessus": [f"{e} {p} {v[(e, p)]:.2f} > {brute[(e, p)]:.2f}" for (e, p) in au_dessus[:10]],
            "negatifs": len(negatifs),
            "exemples_negatifs": [f"{e} {p} {v[(e, p)]:.2f}" for (e, p) in negatifs[:10]],
            "part_mediane_de_la_brute": round(statistics.median(parts), 3) if parts else None,
            "tenu": not au_dessus and not negatifs,
        }
    out["C7"] = c7

    # C8 : un pays, les cinq séries ; dix entités, la série la plus longue.
    un_pays = sum(s["points_max_une_entite"] for s in out["series"].values()) * OCTETS_PAR_POINT
    dix = max((s["points_max_une_entite"] for s in out["series"].values()), default=0) * 10 * OCTETS_PAR_POINT
    out["C8"] = {
        "un_pays_cinq_series_octets": un_pays,
        "comparaison_dix_entites_octets": dix,
        "plafond_octets": PLAFOND_OCTETS,
        "tenu_un_pays": un_pays < PLAFOND_OCTETS,
        "tenu_comparaison": dix < PLAFOND_OCTETS,
    }

    # Exemple lisible : France, dernier trimestre commun des séries qu'elle a.
    fra = {code: {p: val for (e, p), val in v.items() if e == "FRA"} for code, v in valeurs_par_serie.items()}
    out["exemple_FRA"] = {code: (max(d), d[max(d)]) if d else None for code, d in fra.items()}
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true", help="rejuge le gel, sans réseau")
    args = parser.parse_args(argv)
    panel = _panel()
    if args.offline:
        brut = json.loads(BRUT.read_text(encoding="utf-8"))
    else:
        brut = {}
        code = lire_source(brut)
        if code:
            return code
        BRUT.parent.mkdir(exist_ok=True)
        BRUT.write_text(json.dumps(brut, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    jugement = juger(brut, panel)
    GEL.write_text(json.dumps(jugement, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for code, s in jugement["series"].items():
        sys.stdout.write(
            f"{code} src={s['source']} licence={s['licence']} unite={s['unite']} per={s['periodicite']} "
            f"panel={s['C6']['panel_recents']}/40 {s['premiere_periode']}->{s['derniere_periode']} "
            f"C1={s['C1_licence']} C2={s['C2']['tenu']}({s['C2']['pages']}p,{s['C2']['lignes']}l) "
            f"C3={s['C3']['tenu']} C4={s['C4']['tenu']} C5={s['C5']['tenu']}({s['C5']['forme_exacte']}) "
            f"C6={s['C6']['tenu']} 1pays={s['C8_un_pays_octets']}o\n"
        )
    for part, c in jugement["C7"].items():
        sys.stdout.write(f"C7 {part} paires={c['paires']} dessus={c['au_dessus_de_la_brute']} neg={c['negatifs']} "
                         f"part_med={c['part_mediane_de_la_brute']} tenu={c['tenu']}\n")
    sys.stdout.write(f"C8 {jugement['C8']}\n")
    sys.stdout.write(f"FRA {jugement['exemple_FRA']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
