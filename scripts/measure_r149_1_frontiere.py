"""R149-1 — la frontière observé / estimation du WEO, et la forme du GDD, sur le panel de R149.

    python -m scripts.measure_r149_1_frontiere            # lit le FMI, écrit le gel
    python -m scripts.measure_r149_1_frontiere --offline  # relit le gel, rejuge

Critères : `docs/phase0/etats-frontiere-estimation.md`, écrits avant la mesure.
Deux requêtes au FMI (une par flux, le panel dans la clé : le FMI interdit
l'aspiration en masse). Gel : `docs/phase0/etats-frontiere-estimation.json`.

Codes de sortie : 0 mesuré, 3 contrôle à valeur connue muet (rien d'écrit).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import httpx

RACINE = Path(__file__).resolve().parents[1]
GEL_R149 = RACINE / "docs" / "phase0" / "etats-budget-dette.json"
GEL = RACINE / "docs" / "phase0" / "etats-frontiere-estimation.json"

AGENT = "FinTerminal/1.0 (measurement probe)"
IMF = "https://api.imf.org/external/sdmx/2.1/data"
IMF_ACCEPT = "application/vnd.sdmx.structurespecificdata+xml;version=2.1"
TIMEOUT = 180.0

WEO = ["GGR_NGDP", "GGX_NGDP", "GGXCNL_NGDP", "GGXONLB_NGDP", "GGXWDG_NGDP", "GGXWDN_NGDP"]
GDD = ["FL_S13_POGDP_PT", "FL_S1311MIXED_POGDP_PT"]
FLUX = {"weo": ("IMF.RES,WEO", WEO), "gdd": ("IMF.FAD,GDD", GDD)}

#: R113 et R149 : dette brute de la France en 1980 au WEO.
CONNU_WEO_FRA_1980 = 21.300088
SEUIL_C1 = 0.95
PLAFOND_OCTETS = 200 * 1024


class ControleMuet(RuntimeError):
    pass


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def lire(corps: bytes) -> dict[str, Any]:
    """Séries ET groupes : (pays, indicateur) → attributs, valeurs {année: v}."""
    racine = ElementTree.fromstring(corps)
    series: dict[tuple[str, str], dict[str, Any]] = {}
    groupes: dict[tuple[str, str], dict[str, str]] = {}
    for el in racine.iter():
        nom = _local(el.tag)
        if nom == "Group":
            a = dict(el.attrib)
            if "COUNTRY" in a and "INDICATOR" in a:
                a.pop("{http://www.w3.org/2001/XMLSchema-instance}type", None)
                groupes[(a["COUNTRY"], a["INDICATOR"])] = a
        elif nom == "Series":
            valeurs: dict[int, float] = {}
            for o in el:
                if _local(o.tag) != "Obs":
                    continue
                v, p = o.get("OBS_VALUE"), (o.get("TIME_PERIOD") or "")[:4]
                if v not in (None, "", "NaN") and p.isdigit():
                    valeurs[int(p)] = float(v)
            cle = (el.get("COUNTRY", ""), el.get("INDICATOR", ""))
            series[cle] = {"attributs": dict(el.attrib), "valeurs": valeurs}
    return {"series": series, "groupes": groupes}


def juger(flux: str, lu: dict[str, Any], panel: list[str], codes: list[str]) -> dict[str, Any]:
    series, groupes = lu["series"], lu["groupes"]
    couples = [(p, c) for c in codes for p in panel if series.get((p, c), {}).get("valeurs")]
    attributs_groupe = Counter(k for g in groupes.values() for k in g)
    attributs_serie = Counter(k for s in series.values() for k in s["attributs"])
    avec, sans, mal_places, frontieres = [], [], [], {}
    ecart_derniere: list[int] = []
    for p, c in couples:
        brut = groupes.get((p, c), {}).get("LATEST_ACTUAL_ANNUAL_DATA")
        annees = sorted(series[(p, c)]["valeurs"])
        if brut is None or not (len(brut) == 4 and brut.isdigit()):
            sans.append(f"{p}.{c}" + (f" ({brut!r})" if brut is not None else ""))
            continue
        f = int(brut)
        avec.append(f"{p}.{c}")
        frontieres.setdefault(c, {})[p] = f
        ecart_derniere.append(annees[-1] - f)
        if not (annees[0] <= f < annees[-1]):
            mal_places.append({"couple": f"{p}.{c}", "frontiere": f, "premiere": annees[0], "derniere": annees[-1]})
    total = len(couples)
    taux = len(avec) / total if total else 0.0
    par_code = {}
    for c in codes:
        fr = frontieres.get(c, {})
        par_code[c] = {
            "pays_avec_valeur": sum(1 for p in panel if series.get((p, c), {}).get("valeurs")),
            "pays_avec_frontiere": len(fr),
            "frontieres": dict(sorted(Counter(fr.values()).items())),
            "pays_frontiere_avant_2024": sorted(p for p, a in fr.items() if a < 2024),
        }
    return {
        "flux": flux,
        "couples_avec_valeur": total,
        "couples_avec_frontiere": len(avec),
        "taux_frontiere": round(taux, 4),
        "couples_sans_frontiere": sans,
        "couples_frontiere_hors_des_valeurs": mal_places,
        "annees_d_estimation_mediane": statistics.median(ecart_derniere) if ecart_derniere else None,
        "annees_d_estimation_max": max(ecart_derniere) if ecart_derniere else None,
        "attributs_groupe": dict(sorted(attributs_groupe.items())),
        "attributs_serie": dict(sorted(attributs_serie.items())),
        "par_grandeur": par_code,
    }


def tailles(lus: dict[str, dict[str, Any]], panel: list[str]) -> dict[str, Any]:
    """C4 : la forme que la route servira, en JSON compact."""
    compact = {"separators": (",", ":"), "ensure_ascii": False}
    par_pays = {}
    for p in panel:
        corps = {"country": p, "series": []}
        for flux, lu in lus.items():
            for c in FLUX[flux][1]:
                s = lu["series"].get((p, c))
                if not s:
                    continue
                g = lu["groupes"].get((p, c), {})
                corps["series"].append({
                    "indicator": c, "dataset": flux, "unit": "percent_of_gdp",
                    "latest_actual_year": g.get("LATEST_ACTUAL_ANNUAL_DATA"),
                    "methodology_notes": g.get("METHODOLOGY_NOTES"),
                    "basis_of_projections": g.get("BASIS_OF_PROJECTIONS"),
                    "points": [{"year": a, "value": v, "estimate": False} for a, v in sorted(s["valeurs"].items())],
                })
        par_pays[p] = len(json.dumps(corps, **compact).encode("utf-8"))
    plus_lourd = max(par_pays, key=par_pays.get)
    comparaison = {
        "indicator": "GGXWDG_NGDP", "year": 2025,
        "countries": [
            {"country": p, "value": 100.0, "estimate": False, "latest_actual_year": 2025} for p in panel
        ],
    }
    octets_comparaison = len(json.dumps(comparaison, **compact).encode("utf-8"))
    return {
        "pays_plus_lourd": plus_lourd,
        "octets_pays_plus_lourd": par_pays[plus_lourd],
        "octets_pays_median": statistics.median(par_pays.values()),
        "octets_comparaison": octets_comparaison,
        "plafond_octets": PLAFOND_OCTETS,
        "passe": max(par_pays[plus_lourd], octets_comparaison) < PLAFOND_OCTETS,
    }


def mesurer() -> dict[str, Any]:
    gel_r149 = json.loads(GEL_R149.read_text(encoding="utf-8"))
    panel = [p["iso3"] for p in gel_r149["panel"]["pays"]]
    lus, requetes = {}, []
    with httpx.Client(timeout=TIMEOUT, headers={"User-Agent": AGENT, "Accept": IMF_ACCEPT}) as client:
        for flux, (ref, codes) in FLUX.items():
            url = f"{IMF}/{ref}/{'+'.join(panel)}.{'+'.join(codes)}.A"
            r = client.get(url)
            requetes.append({"flux": flux, "url": f"{IMF}/{ref}/<panel>.{'+'.join(codes)}.A",
                             "http": r.status_code, "octets": len(r.content)})
            if r.status_code != 200:
                raise ControleMuet(f"{flux} : HTTP {r.status_code}")
            lus[flux] = lire(r.content)
    fra = lus["weo"]["series"].get(("FRA", "GGXWDG_NGDP"), {}).get("valeurs", {}).get(1980)
    if fra != CONNU_WEO_FRA_1980:
        raise ControleMuet(f"WEO dette France 1980 : {fra!r}")
    return {
        "read_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "panel": panel,
        "requetes": requetes,
        "controle": {"weo_dette_france_1980": fra},
        "brut": {
            flux: {
                "series": {f"{p}.{c}": s["valeurs"] for (p, c), s in lu["series"].items()},
                "groupes": {f"{p}.{c}": g for (p, c), g in lu["groupes"].items()},
            }
            for flux, lu in lus.items()
        },
    }


def _depuis_gel(gel: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out = {}
    for flux, b in gel["brut"].items():
        out[flux] = {
            "series": {tuple(k.split(".", 1)): {"attributs": {}, "valeurs": {int(a): v for a, v in vals.items()}}
                       for k, vals in b["series"].items()},
            "groupes": {tuple(k.split(".", 1)): g for k, g in b["groupes"].items()},
        }
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args(argv)
    if args.offline:
        gel = json.loads(GEL.read_text(encoding="utf-8"))
    else:
        try:
            gel = mesurer()
        except (ControleMuet, httpx.HTTPError) as exc:
            sys.stderr.write(f"controle muet : {exc}\n")
            return 3
    lus = _depuis_gel(gel) if args.offline else _depuis_gel(json.loads(json.dumps(gel)))
    panel = gel["panel"]
    gel["verdicts"] = {
        "weo": juger("weo", lus["weo"], panel, WEO),
        "gdd": juger("gdd", lus["gdd"], panel, GDD),
        "tailles": tailles(lus, panel),
    }
    gel["verdicts"]["c1_passe"] = gel["verdicts"]["weo"]["taux_frontiere"] >= SEUIL_C1
    # Compact : le gel porte ~16 000 valeurs brutes, l'indentation le triplait.
    GEL.write_text(json.dumps(gel, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    v = gel["verdicts"]
    sys.stdout.write(
        f"WEO frontiere {v['weo']['couples_avec_frontiere']}/{v['weo']['couples_avec_valeur']} "
        f"C1={v['c1_passe']} hors={len(v['weo']['couples_frontiere_hors_des_valeurs'])} | "
        f"GDD frontiere {v['gdd']['couples_avec_frontiere']}/{v['gdd']['couples_avec_valeur']} | "
        f"taille max {v['tailles']['octets_pays_plus_lourd']} ({v['tailles']['pays_plus_lourd']})\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
