"""R149-3 / P25-3 — dépenses des 40 premières économies par fonction (FMI GFS
COFOG) : couverture, existence d'un total, somme des dix fonctions contre le
total, marquage, poids.

    python -m scripts.measure_r149_3_cofog            # lit le FMI, écrit le gel
    python -m scripts.measure_r149_3_cofog --replay   # rejoue depuis les réponses gardées

Critères : `docs/phase0/etats-cofog.md`, poussés avant la lecture.
Gel : `docs/phase0/etats-cofog.json` ; les réponses brutes du FMI sont gardées
dans `mesures/r149_3_*.xml`, hors du dépôt, pour `--replay`.

QUATRE requêtes : COFOG sur le panel (dix fonctions), COFOG sur la France
seule (fonction et unité laissées vides, pour lister les codes servis : C2),
le total du même flux (`TOTOUT_T`, trouvé par C2) sur le panel, et WEO
`GGX_NGDP` sur le panel (l'autre total). Aucune clé, aucun compte.

Corrigé après la première lecture : la clé « France » n'avait que cinq
dimensions sur six (`FRA.S13...A`) et le FMI a rendu un jeu vide en 200 ;
la structure du flux (`COUNTRY.SECTOR.GFS_GRP.INDICATOR.TYPE_OF_TRANSFORMATION.FREQUENCY`)
en demande six.

Codes de sortie : 0 gel écrit ; 3 le FMI n'a pas répondu, rien n'est écrit.
"""

from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import httpx

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from app.services.imf_fiscal import PANEL  # noqa: E402

GEL = RACINE / "docs" / "phase0" / "etats-cofog.json"
BRUTS = {
    "panel": RACINE / "mesures" / "r149_3_cofog_panel.xml",
    "france": RACINE / "mesures" / "r149_3_cofog_fra_tout.xml",
    "total": RACINE / "mesures" / "r149_3_cofog_total.xml",
    "weo": RACINE / "mesures" / "r149_3_weo_ggx.xml",
}

AGENT = "FinTerminal/1.0 (measurement probe)"
IMF = "https://api.imf.org/external/sdmx/2.1/data"
IMF_ACCEPT = "application/vnd.sdmx.structurespecificdata+xml;version=2.1"
FONCTIONS = [f"GF{n:02d}_T" for n in range(1, 11)]
RECENT = (2022, 2024)
URLS = {
    "panel": f"{IMF}/IMF.STA,GFS_COFOG/{'+'.join(PANEL)}.S13.G2MF.{'+'.join(FONCTIONS)}.POGDP_PT.A",
    "france": f"{IMF}/IMF.STA,GFS_COFOG/FRA.S13....A",
    "total": f"{IMF}/IMF.STA,GFS_COFOG/{'+'.join(PANEL)}.S13.G2MF.TOTOUT_T.POGDP_PT.A",
    "weo": f"{IMF}/IMF.RES,WEO/{'+'.join(PANEL)}.GGX_NGDP.A",
}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def lire(corps: bytes) -> dict[str, Any]:
    """→ séries (attributs, valeurs, attributs d'observation), groupes, jeu."""
    racine = ElementTree.fromstring(corps)
    series, groupes, jeu = [], [], {}
    for el in racine.iter():
        nom = _local(el.tag)
        if nom == "DataSet":
            jeu = dict(el.attrib)
        elif nom == "Group":
            groupes.append(dict(el.attrib))
        elif nom == "Series":
            valeurs: dict[int, float] = {}
            attrs_obs: dict[str, dict[str, int]] = {}
            nature: dict[str | None, int] = {}
            bases: dict[str | None, int] = {}
            for o in el:
                if _local(o.tag) != "Obs":
                    continue
                p, v = o.get("TIME_PERIOD") or "", o.get("OBS_VALUE")
                if v not in (None, "", "NaN") and p[:4].isdigit():
                    valeurs[int(p[:4])] = float(v)
                    nature[o.get("NATURE_OF_DATA")] = nature.get(o.get("NATURE_OF_DATA"), 0) + 1
                    base = o.get("BASES_OF_RECORDING_CASH_NON_CASH")
                    bases[base] = bases.get(base, 0) + 1
                for k, x in o.attrib.items():
                    if k in ("TIME_PERIOD", "OBS_VALUE"):
                        continue
                    attrs_obs.setdefault(k, {})
                    attrs_obs[k][x] = attrs_obs[k].get(x, 0) + 1
            series.append({"attrs": dict(el.attrib), "valeurs": valeurs, "attrs_obs": attrs_obs,
                           "nature": nature, "bases": bases})
    return {"series": series, "groupes": groupes, "jeu": jeu}


def _fusion(comptes: list[dict[str, dict[str, int]]]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for c in comptes:
        for k, d in c.items():
            for x, n in d.items():
                out.setdefault(k, {})
                out[k][x] = out[k].get(x, 0) + n
    return out


def analyser(panel: dict[str, Any], france: dict[str, Any], total: dict[str, Any],
             weo: dict[str, Any]) -> dict[str, Any]:
    par: dict[str, dict[str, dict[int, float]]] = {}
    for s in panel["series"]:
        a = s["attrs"]
        par.setdefault(a.get("INDICATOR", ""), {})[a.get("COUNTRY", "")] = s["valeurs"]

    # C1 : couverture par fonction.
    c1 = []
    for f in FONCTIONS:
        pays = par.get(f, {})
        recents = [p for p in PANEL if any(RECENT[0] <= y <= RECENT[1] for y in pays.get(p, {}))]
        c1.append({
            "fonction": f, "pays_servis": len(pays), "pays_recents": len(recents),
            "absents_recents": [p for p in PANEL if p not in recents],
            "plus_ancien": min((min(v) for v in pays.values() if v), default=None),
            "derniere_mediane": statistics.median([max(v) for v in pays.values() if v]) if pays else None,
        })
    moyenne = statistics.mean(x["pays_recents"] for x in c1)

    # C2 : les codes servis pour la France, fonction et unité laissées vides.
    codes_fra = sorted({(s["attrs"].get("INDICATOR", ""), s["attrs"].get("TYPE_OF_TRANSFORMATION", ""))
                        for s in france["series"]})
    indicateurs_fra = sorted({c[0] for c in codes_fra})
    # Un code qui n'est pas une fonction « GFnn… » est un candidat total.
    totaux = [c for c in indicateurs_fra if not c.startswith("GF")]

    # C3 : somme des dix contre le total du MÊME flux (TOTOUT_T), et contre le WEO.
    def _series_par_pays(lu: dict[str, Any]) -> dict[str, dict[int, float]]:
        return {s["attrs"].get("COUNTRY", ""): s["valeurs"] for s in lu["series"]}

    def _ecarts(totaux_pays: dict[str, dict[int, float]]) -> dict[str, Any]:
        ecarts: list[dict[str, Any]] = []
        incompletes = 0
        for p in PANEL:
            annees = set().union(*(set(par.get(f, {}).get(p, {})) for f in FONCTIONS))
            for y in sorted(annees):
                vals = [par.get(f, {}).get(p, {}).get(y) for f in FONCTIONS]
                if any(v is None for v in vals):
                    incompletes += 1
                    continue
                total = totaux_pays.get(p, {}).get(y)
                if total is None:
                    continue
                somme = sum(vals)  # type: ignore[arg-type]
                ecarts.append({"pays": p, "annee": y, "somme": round(somme, 3), "total": total,
                               "ecart": round(somme - total, 3)})
        absolus = [abs(e["ecart"]) for e in ecarts]
        e22 = [e for e in ecarts if e["annee"] == 2022]
        return {
            "couples": len(ecarts),
            "annees_incompletes_sans_somme": incompletes,
            "ecart_absolu_median": round(statistics.median(absolus), 3) if absolus else None,
            "sous_0_05_pt": sum(1 for a in absolus if a < 0.05),
            "ecart_absolu_max": max(ecarts, key=lambda e: abs(e["ecart"])) if ecarts else None,
            "ecart_absolu_median_2022": round(statistics.median(abs(e["ecart"]) for e in e22), 3) if e22 else None,
            "ecarts_2022_les_plus_grands": sorted(e22, key=lambda e: -abs(e["ecart"]))[:6],
        }

    tot = _series_par_pays(total)
    c3 = {"contre_totout": _ecarts(tot), "contre_weo": _ecarts(_series_par_pays(weo)),
          "totout_pays_recents": sum(1 for p in PANEL
                                     if any(RECENT[0] <= y <= RECENT[1] for y in tot.get(p, {})))}

    # C4 : marquage.
    c4 = {
        "dimensions_series": sorted({k for s in panel["series"] for k in s["attrs"]}),
        "attributs_groupes": sorted({k for g in panel["groupes"] for k in g}),
        "groupes": len(panel["groupes"]),
        "exemple_groupe": panel["groupes"][0] if panel["groupes"] else None,
        "attributs_jeu": panel["jeu"],
        "attributs_observations": _fusion([s["attrs_obs"] for s in panel["series"]]),
        # Sur les seules observations qui portent une valeur, par pays.
        "nature_of_data_par_pays": {
            p: _fusion([{"n": {str(k): v for k, v in s["nature"].items()}} for s in panel["series"]
                        if s["attrs"].get("COUNTRY") == p]).get("n", {}) for p in PANEL},
        "base_enregistrement_par_pays": {
            p: _fusion([{"b": {str(k): v for k, v in s["bases"].items()}} for s in panel["series"]
                        if s["attrs"].get("COUNTRY") == p]).get("b", {}) for p in PANEL},
    }

    # C5 : poids d'un pays, tout l'historique, JSON compact (forme voisine de la route).
    poids = {}
    for p in PANEL:
        charge = [{"function": f, "points": [{"year": y, "value": x}
                   for y, x in sorted(par.get(f, {}).get(p, {}).items())]} for f in FONCTIONS]
        if any(c["points"] for c in charge):
            poids[p] = len(json.dumps(charge, separators=(",", ":")).encode())
    c5 = {"octets_max": max(poids.values()) if poids else None,
          "pays_max": max(poids, key=poids.get) if poids else None}

    return {
        "series_panel": len(panel["series"]),
        "c1_couverture": c1, "c1_moyenne_pays_recents": round(moyenne, 1),
        "c2_codes_france": {"nombre_series": len(france["series"]),
                            "nombre_indicateurs": len(indicateurs_fra),
                            "transformations": sorted({c[1] for c in codes_fra}),
                            "candidats_total": totaux},
        "c3_somme_contre_weo": c3, "c4_marquage": c4, "c5_poids": c5,
    }


def main(argv: list[str]) -> int:
    corps: dict[str, bytes] = {}
    meta: dict[str, Any] = {}
    if "--replay" in argv:
        corps = {k: p.read_bytes() for k, p in BRUTS.items()}
        meta = {"rejoue": {k: str(p.relative_to(RACINE)) for k, p in BRUTS.items()}}
    else:
        with httpx.Client(headers={"User-Agent": AGENT, "Accept": IMF_ACCEPT}, timeout=180.0) as c:
            for k, url in URLS.items():
                try:
                    r = c.get(url)
                except httpx.HTTPError as exc:
                    sys.stdout.write(f"FMI injoignable ({k}) : {type(exc).__name__}\n")
                    return 3
                if r.status_code != 200 or "xml" not in r.headers.get("content-type", ""):
                    sys.stdout.write(f"FMI ({k}) : HTTP {r.status_code}\n")
                    return 3
                corps[k] = r.content
                meta[k] = {"url": url.replace("+".join(PANEL), "<panel>"), "http": r.status_code,
                           "octets": len(r.content)}
        for k, b in corps.items():
            BRUTS[k].write_bytes(b)
        meta["lu_le"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    lus = {k: lire(b) for k, b in corps.items()}
    gel = {"requetes": meta, **analyser(lus["panel"], lus["france"], lus["total"], lus["weo"])}
    GEL.write_text(json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"gel ecrit : {gel['series_panel']} series\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
