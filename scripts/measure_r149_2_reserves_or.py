"""R149-2 / P25-2 — réserves et or des 40 premières économies au FMI (flux IL) :
unités servies, couverture, concordance de l'or avec un cours servi.

    python -m scripts.measure_r149_2_reserves_or            # lit le FMI, écrit le gel
    python -m scripts.measure_r149_2_reserves_or --replay   # rejoue depuis la réponse gardée

Critères : `docs/phase0/etats-reserves-or.md`, poussés avant la lecture.
Gel : `docs/phase0/etats-reserves-or.json` ; la réponse brute du FMI (825 Ko)
est gardée dans `mesures/r149_2_il_panel.xml`, hors du dépôt, pour `--replay`.

UNE requête, le panel dans la clé, toutes les unités (dimension laissée vide).
Aucune clé, aucun compte.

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

GEL = RACINE / "docs" / "phase0" / "etats-reserves-or.json"
BRUT = RACINE / "mesures" / "r149_2_il_panel.xml"

AGENT = "FinTerminal/1.0 (measurement probe)"
IMF = "https://api.imf.org/external/sdmx/2.1/data"
IMF_ACCEPT = "application/vnd.sdmx.structurespecificdata+xml;version=2.1"
CODES = ("RGV_REVS", "RGOLDMV_REVS", "TRGMV_REVS")

#: Relu au MCP avant la mesure (`commodities_pink_sheet_series`, classeur du
#: 2026-12-02) : moyenne de décembre 2025, dollars l'once.
COURS_REFERENCE = {"source": "Banque mondiale, Pink Sheet (commodities_pink_sheet_series)",
                   "periode": "2025M12", "usd_par_once": 4309.0}
TOLERANCE_C3 = 0.05
TONNES_PAR_ONCE = 31.1034768e-6
RECENT = (2023, 2025)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def lire(corps: bytes) -> dict[str, Any]:
    """→ séries [(attributs, {année: valeur})], groupes, attributs du jeu."""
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
            periodes, statuts, derivations = set(), {}, {}
            for o in el:
                if _local(o.tag) != "Obs":
                    continue
                p, v = o.get("TIME_PERIOD") or "", o.get("OBS_VALUE")
                periodes.add(p)
                if v not in (None, "", "NaN") and p[:4].isdigit():
                    valeurs[int(p[:4])] = float(v)
                if o.get("STATUS"):
                    statuts[p] = o.get("STATUS")
                d = o.get("DERIVATION_TYPE") or ""
                derivations[d] = derivations.get(d, 0) + 1
            series.append({"attrs": dict(el.attrib), "valeurs": valeurs, "statuts": statuts,
                           "derivations": derivations, "periodes_exemple": sorted(periodes)[-2:]})
    return {"series": series, "groupes": groupes, "jeu": jeu}


def _somme(comptes: list[dict[str, int]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for c in comptes:
        for k, n in c.items():
            out[k] = out.get(k, 0) + n
    return out


def analyser(lu: dict[str, Any]) -> dict[str, Any]:
    series = lu["series"]
    # C2 : unités par grandeur, et la clé de chaque dimension vue.
    dims = sorted({k for s in series for k in s["attrs"]})
    par: dict[tuple[str, str], dict[str, dict[int, float]]] = {}
    for s in series:
        a = s["attrs"]
        par.setdefault((a.get("INDICATOR", ""), a.get("UNIT", "")), {})[a.get("COUNTRY", "")] = s["valeurs"]
    couverture = []
    for (code, unite), pays in sorted(par.items()):
        recents = [p for p in PANEL if any(RECENT[0] <= y <= RECENT[1] for y in pays.get(p, {}))]
        derniers = [max(v) for v in pays.values() if v]
        couverture.append({
            "indicateur": code, "unite": unite, "pays_servis": len(pays),
            "pays_recents": len(recents),
            "absents_recents": [p for p in PANEL if p not in recents],
            "plus_ancien": min((min(v) for v in pays.values() if v), default=None),
            "derniere_mediane": statistics.median(derniers) if derniers else None,
        })
    unites = {code: sorted({u for (c, u) in par if c == code}) for code in CODES}

    # C3 : cours implicite par unité monétaire servie pour la valeur de l'or.
    vol = par.get(("RGV_REVS", "FTO"), {})
    c3: dict[str, Any] = {}
    for unite in unites.get("RGOLDMV_REVS", []):
        val = par[("RGOLDMV_REVS", unite)]
        prix = {p: val[p][2025] / vol[p][2025] for p in PANEL
                if vol.get(p, {}).get(2025) and val.get(p, {}).get(2025)}
        c3[unite] = {
            "pays": len(prix),
            "cours_implicite_median_2025": round(statistics.median(prix.values()), 2) if prix else None,
            "min_max": [round(min(prix.values()), 2), round(max(prix.values()), 2)] if prix else None,
        }
        if unite == "USD" and prix:
            med = statistics.median(prix.values())
            ecart = med / COURS_REFERENCE["usd_par_once"] - 1
            c3[unite]["ecart_au_cours_reference"] = round(ecart, 4)
            c3[unite]["concorde"] = abs(ecart) <= TOLERANCE_C3
    # Critère C2 : sans dollar pour l'or, le change est celui du FMI lui-même,
    # réserves totales en USD / les mêmes en DTS, même pays, même année.
    if "USD" not in c3 and "XDR" in c3 and c3["XDR"]["cours_implicite_median_2025"]:
        usd, xdr = par.get(("TRGMV_REVS", "USD"), {}), par.get(("TRGMV_REVS", "XDR"), {})
        change = {p: usd[p][2025] / xdr[p][2025] for p in PANEL
                  if usd.get(p, {}).get(2025) and xdr.get(p, {}).get(2025)}
        if change:
            taux = statistics.median(change.values())
            cours = c3["XDR"]["cours_implicite_median_2025"] * taux
            ecart = cours / COURS_REFERENCE["usd_par_once"] - 1
            c3["via_change_du_fmi"] = {
                "usd_par_dts_median_2025": round(taux, 6),
                "usd_par_dts_min_max": [round(min(change.values()), 6), round(max(change.values()), 6)],
                "pays": len(change),
                "cours_implicite_usd_2025": round(cours, 2),
                "ecart_au_cours_reference": round(ecart, 4),
                "concorde": abs(ecart) <= TOLERANCE_C3,
            }

    # C4 : part de l'or, même unité, même année, chaque ratio dans [0, 1].
    c4: dict[str, Any] = {}
    for unite in unites.get("RGOLDMV_REVS", []):
        val, tot = par[("RGOLDMV_REVS", unite)], par.get(("TRGMV_REVS", unite), {})
        hors, indefinis, n, exemple = [], [], 0, {}
        for p in PANEL:
            for y, v in val.get(p, {}).items():
                t = tot.get(p, {}).get(y)
                if t is None:
                    continue
                n += 1
                if not t:  # réserves totales nulles : part indéfinie, pas hors intervalle
                    indefinis.append([p, y, v, t])
                    continue
                r = v / t
                if not 0 <= r <= 1:
                    hors.append([p, y, v, t])
                if y == 2025:
                    exemple[p] = round(r, 4)
        c4[unite] = {"couples": n, "hors_intervalle": len(hors), "hors_exemples": hors[:10],
                     "indefinis": indefinis, "part_2025": exemple}

    # C5 : attributs servis (séries et groupes).
    c5 = {
        "attributs_series": sorted({k for s in series for k in s["attrs"]}),
        "attributs_groupes": sorted({k for g in lu["groupes"] for k in g}),
        "groupes": len(lu["groupes"]),
        "attributs_jeu": lu["jeu"],
        "periodes_exemple": series[0]["periodes_exemple"] if series else None,
        "derivation_type_des_observations": _somme([s["derivations"] for s in series]),
        "status_des_observations": _somme([{v: 1 for v in s["statuts"].values()} for s in series]),
        "ruptures_par_serie": {
            f"{s['attrs'].get('COUNTRY')} {s['attrs'].get('INDICATOR')} {s['attrs'].get('UNIT')}":
                sorted(s["statuts"]) for s in series if s["statuts"]},
    }
    tonnes = {p: {"annee": max(v), "tonnes": round(v[max(v)] * TONNES_PAR_ONCE, 1)}
              for p, v in vol.items() if v}
    # C6 : poids d'un pays, tout l'historique, en JSON compact (forme voisine de R149-1).
    poids = {}
    for p in ("USA", "DEU", "CHN", "SAU"):
        charge = [{"indicator": c, "unit": u, "points": [{"year": y, "value": x}
                   for y, x in sorted(par[(c, u)].get(p, {}).items())]}
                  for (c, u) in par]
        poids[p] = len(json.dumps(charge, separators=(",", ":")).encode())
    return {"dimensions_series": dims, "unites": unites, "couverture": couverture,
            "c3_cours": c3, "c4_part_or": c4, "c5_marquage": c5,
            "tonnes_derniere_annee": tonnes, "c6_octets_par_pays": poids}


def main(argv: list[str]) -> int:
    url = f"{IMF}/IMF.STA,IL/{'+'.join(PANEL)}.{'+'.join(CODES)}..A"
    if "--replay" in argv:
        corps, meta = BRUT.read_bytes(), {"rejoue": str(BRUT.relative_to(RACINE))}
    else:
        try:
            r = httpx.get(url, headers={"User-Agent": AGENT, "Accept": IMF_ACCEPT}, timeout=180.0)
        except httpx.HTTPError as exc:
            sys.stdout.write(f"FMI injoignable : {type(exc).__name__}\n")
            return 3
        if r.status_code != 200 or "xml" not in r.headers.get("content-type", ""):
            sys.stdout.write(f"FMI : HTTP {r.status_code}\n")
            return 3
        corps = r.content
        BRUT.write_bytes(corps)
        meta = {"url": url.replace("+".join(PANEL), "<panel>"), "http": r.status_code,
                "octets": len(corps), "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    lu = lire(corps)
    gel = {"requete": meta, "cours_reference": COURS_REFERENCE, "series": len(lu["series"]),
           **analyser(lu)}
    GEL.write_text(json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"gel ecrit : {len(lu['series'])} series\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
