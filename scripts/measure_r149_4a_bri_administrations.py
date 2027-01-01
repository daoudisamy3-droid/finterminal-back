"""R149-4a / P25-4a — le crédit aux administrations publiques dans le fichier
complet `WS_TC` de la BRI : combinaisons servies, couverture du panel en
valeur nominale et de marché, écart entre les deux, contrôle sur la dette
brute du WEO, effet sur le job `bis`, poids de la route.

    python -m scripts.measure_r149_4a_bri_administrations            # lit, écrit le gel
    python -m scripts.measure_r149_4a_bri_administrations --replay   # rejoue depuis les réponses gardées

Critères : `docs/phase0/etats-credit-administrations.md`, poussés avant la
lecture. Gel : `docs/phase0/etats-credit-administrations.json` ; les réponses
brutes sont gardées dans `mesures/r149_4a_*`, hors du dépôt, pour `--replay`.

TROIS requêtes : l'archive `WS_TC` (celle que le job `bis` lit chaque jour),
la liste des pays de la Banque mondiale (le panel est en ISO3, la BRI en ISO2)
et le WEO `GGXWDG_NGDP` sur le panel (le contrôle C4). Aucune clé, aucun
compte.

Codes de sortie : 0 gel écrit ; 3 une source n'a pas répondu, rien n'est écrit.
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from app.services import bis  # noqa: E402
from app.services.imf_fiscal import DATASET_WEO, PANEL, parse  # noqa: E402

GEL = RACINE / "docs" / "phase0" / "etats-credit-administrations.json"
BRUTS = {
    "bri": RACINE / "mesures" / "r149_4a_ws_tc.zip",
    "pays": RACINE / "mesures" / "r149_4a_pays_bm.json",
    "weo": RACINE / "mesures" / "r149_4a_weo_ggxwdg.xml",
}
AGENT = "FinTerminal/1.0 (measurement probe)"
IMF_ACCEPT = "application/vnd.sdmx.structurespecificdata+xml;version=2.1"
URLS = {
    "bri": bis.BULK_URL.format(dataset=bis.DATASET_CREDIT),
    "pays": "https://api.worldbank.org/v2/country?format=json&per_page=400",
    "weo": f"https://api.imf.org/external/sdmx/2.1/data/IMF.RES,WEO/{'+'.join(PANEL)}.GGXWDG_NGDP.A",
}
PLAFOND_OCTETS = 50 * 1024 * 1024
RECENT_DEPUIS = date(2024, 3, 31)  # C2 : une valeur depuis 2024-Q1
SEUIL_SERVI = 20  # C2
SEUIL_C4_PTS = 5.0
PLAFOND_MCP = 204_800
RETENUES = {("A", "N", "770"): "nominal", ("A", "M", "770"): "market"}


def _lire(client: httpx.Client, quoi: str) -> bytes | None:
    en_tetes = {"User-Agent": AGENT}
    if quoi == "weo":
        en_tetes["Accept"] = IMF_ACCEPT
    try:
        r = client.get(URLS[quoi], headers=en_tetes, timeout=180.0)
    except httpx.HTTPError as exc:
        sys.stdout.write(f"{quoi} : {type(exc).__name__}\n")
        return None
    if r.status_code != 200 or len(r.content) > PLAFOND_OCTETS:
        sys.stdout.write(f"{quoi} : HTTP {r.status_code}, {len(r.content)} octets\n")
        return None
    return r.content


def _iso2(pays_bm: bytes) -> dict[str, str]:
    page = json.loads(pays_bm)
    return {p["id"]: p["iso2Code"] for p in page[1] if p.get("iso2Code")}


def lignes_g(contenu: bytes) -> tuple[list[str], list[list[str]]]:
    rows = bis._rows(contenu)
    entete = list(next(rows))
    idx = {n: i for i, n in enumerate(entete)}
    return entete, [r for r in rows if r and r[idx["TC_BORROWERS"]] == "G"]


def mesurer(bruts: dict[str, bytes]) -> dict[str, Any]:
    iso2 = _iso2(bruts["pays"])
    panel2 = {iso2[p]: p for p in PANEL}
    entete, lignes = lignes_g(bruts["bri"])
    idx = {n: i for i, n in enumerate(entete)}
    cols = bis._quarter_cols(entete)

    # C1 — les combinaisons servies pour l'emprunteur G
    combos = Counter(
        (r[idx["TC_LENDERS"]], r[idx["VALUATION"]], r[idx["UNIT_TYPE"]], r[idx["TC_ADJUST"]])
        for r in lignes
    )
    # séries retenues : {valorisation: {zone: [(période, fin, valeur)]}}
    series: dict[str, dict[str, list[tuple[str, date, float]]]] = {"nominal": {}, "market": {}}
    cles: dict[str, list[str]] = {"nominal": [], "market": []}
    for r in lignes:
        v = RETENUES.get((r[idx["TC_LENDERS"]], r[idx["VALUATION"]], r[idx["UNIT_TYPE"]]))
        if v is None:
            continue
        points = bis._quarter_points(r, cols)
        if points:
            series[v][r[idx["BORROWERS_CTY"]]] = points
            cles[v].append(r[idx["Series"]])

    # C2 — couverture du panel
    couverture: dict[str, Any] = {}
    for v, par_zone in series.items():
        recents = sorted(panel2[z] for z, pts in par_zone.items() if z in panel2 and pts[-1][1] >= RECENT_DEPUIS)
        anciens = {panel2[z]: pts[-1][0] for z, pts in par_zone.items() if z in panel2 and pts[-1][1] < RECENT_DEPUIS}
        couverture[v] = {
            "series_toutes_zones": len(par_zone),
            "zones_agregats": sorted(z for z in par_zone if z in bis.AGGREGATES),
            "pays_panel_recents": len(recents),
            "servi": len(recents) >= SEUIL_SERVI,
            "pays_panel_valeur_ancienne": anciens,
            "pays_panel_absents": sorted(p for z, p in panel2.items() if z not in par_zone),
            "plus_ancien": min(pts[0][0] for pts in par_zone.values()),
            "dernier_median": sorted(pts[-1][0] for pts in par_zone.values())[len(par_zone) // 2],
            "ajustement": sorted({k.rsplit(":", 1)[-1] for k in cles[v]}),
        }

    # C3 — marché − nominal au dernier trimestre commun
    ecarts: dict[str, dict[str, Any]] = {}
    for z in sorted(set(series["nominal"]) & set(series["market"])):
        n = {p: x for p, _, x in series["nominal"][z]}
        m = {p: x for p, _, x in series["market"][z]}
        communs = sorted(set(n) & set(m))
        if communs:
            q = communs[-1]
            ecarts[z] = {"periode": q, "nominal": n[q], "market": m[q], "ecart_pts": round(m[q] - n[q], 2)}
    absolus = [abs(e["ecart_pts"]) for e in ecarts.values()]
    zmax = max(ecarts, key=lambda z: abs(ecarts[z]["ecart_pts"])) if ecarts else None
    c3 = {
        "zones_avec_les_deux": len(ecarts),
        "ecart_absolu_median_pts": round(statistics.median(absolus), 2) if absolus else None,
        "ecart_absolu_max_pts": round(max(absolus), 2) if absolus else None,
        "zone_ecart_max": zmax,
        "pays_panel_avec_les_deux": sorted(panel2[z] for z in ecarts if z in panel2),
        "ecarts": ecarts,
    }

    # C4 — France nominale contre la dette brute du WEO, au dernier T4 servi
    _, weo = parse(bruts["weo"], DATASET_WEO)
    weo_par_pays = {s.country: s.values for s in weo}
    c4_pays: dict[str, Any] = {}
    for z, pts in series["nominal"].items():
        if z not in panel2:
            continue
        t4 = [(int(p[:4]), x) for p, _, x in pts if p.endswith("-Q4")]
        if not t4:
            continue
        annee, valeur = t4[-1]
        w = weo_par_pays.get(panel2[z], {}).get(annee)
        c4_pays[panel2[z]] = {"annee": annee, "bri_nominal_t4": valeur, "weo": w,
                             "ecart_pts": None if w is None else round(valeur - w, 2)}
    fr = c4_pays.get("FRA")
    c4_abs = [abs(e["ecart_pts"]) for e in c4_pays.values() if e["ecart_pts"] is not None]
    c4 = {
        "france": fr,
        "france_sous_seuil": None if not fr or fr["ecart_pts"] is None else abs(fr["ecart_pts"]) < SEUIL_C4_PTS,
        "panel_ecart_absolu_median_pts": round(statistics.median(c4_abs), 2) if c4_abs else None,
        "panel_au_dela_du_seuil": {p: e for p, e in c4_pays.items()
                                   if e["ecart_pts"] is not None and abs(e["ecart_pts"]) >= SEUIL_C4_PTS},
        "seuil_pts": SEUIL_C4_PTS,
    }

    # C5 — le job : séries retenues aujourd'hui, et après l'ajout
    prives = bis.parse_credit(bruts["bri"])
    prives = [s for s in prives if s.measure.startswith("credit_private")]
    c5 = {
        "series_privees_retenues": len(prives),
        "series_administrations_ajoutees": sum(len(s) for s in series.values()),
        "total_apres": len(prives) + sum(len(s) for s in series.values()),
        "plancher_min_series": 80,
    }

    # C6 — poids : les deux mesures neuves d'une zone, historique entier, en JSON compact
    def bloc(v: str, z: str) -> dict[str, Any]:
        pts = series[v][z]
        return {"series_key": "Q:" + z + ":G:A:" + ("N" if v == "nominal" else "M") + ":770:A",
                "measure": f"credit_government_{v}", "unit": "percent_of_gdp", "frequency": "quarterly",
                "source": "bis", "method_note": "Adjusted for breaks", "compacted": False,
                "first_period": pts[0][0], "last_period": pts[-1][0],
                "points_format": ["period", "value"], "points": [[p, x] for p, _, x in pts]}

    compact = (",", ":")
    poids_zone = {z: len(json.dumps([bloc(v, z) for v in series if z in series[v]], separators=compact))
                  for z in set(series["nominal"]) | set(series["market"])}
    dernier = {"value": 100.0, "period": "2025-Q2", "value_date": "2025-06-30", "unit": "percent_of_gdp",
               "frequency": "quarterly", "source": "bis", "published_at": "2026-12-22T16:12:41+00:00"}
    ajout_sans_zone = sum(len(series[v]) for v in series) * len(json.dumps({"credit_government_nominal": dernier},
                                                                           separators=compact))
    zmax_poids = max(poids_zone, key=poids_zone.get)
    c6 = {
        "ajout_zone_us_octets": poids_zone.get("US"),
        "ajout_zone_la_plus_lourde": {"zone": zmax_poids, "octets": poids_zone[zmax_poids]},
        "route_credit_us_r129_octets": 32_592,
        "estimation_credit_us_apres": 32_592 + poids_zone.get("US", 0),
        "ajout_sans_zone_octets_estime": ajout_sans_zone,
        "route_credit_sans_zone_r129_octets": 51_158,
        "estimation_sans_zone_apres": 51_158 + ajout_sans_zone,
        "plafond_mcp": PLAFOND_MCP,
    }
    return {
        "c1_combinaisons_G": {":".join(k): n for k, n in sorted(combos.items())},
        "c1_retenues": {":".join(k): v for k, v in RETENUES.items()},
        "c2_couverture": couverture,
        "c3_marche_contre_nominal": c3,
        "c4_contre_weo": c4,
        "c5_job": c5,
        "c6_poids": c6,
    }


def main(argv: list[str]) -> int:
    bruts: dict[str, bytes] = {}
    if "--replay" in argv:
        for quoi, chemin in BRUTS.items():
            if not chemin.exists():
                sys.stdout.write(f"{quoi} : reponse gardee absente ({chemin.name})\n")
                return 3
            bruts[quoi] = chemin.read_bytes()
    else:
        with httpx.Client(follow_redirects=True) as client:
            for quoi in URLS:
                contenu = _lire(client, quoi)
                if contenu is None:
                    return 3
                bruts[quoi] = contenu
        for quoi, chemin in BRUTS.items():
            chemin.write_bytes(bruts[quoi])
    lu_le = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
    if "--replay" in argv and GEL.exists():
        # Rejouer ne relit rien : l'heure est celle de la lecture réelle.
        lu_le = json.loads(GEL.read_text(encoding="utf-8")).get("read_at", lu_le)
    releve = {
        "read_at": lu_le,
        "requetes": {q: {"url": URLS[q], "octets": len(b)} for q, b in bruts.items()},
        **mesurer(bruts),
    }
    GEL.write_text(json.dumps(releve, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"gel ecrit : {GEL.name}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
