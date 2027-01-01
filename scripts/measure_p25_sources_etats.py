"""R149 / P25-0 — budgets, dette, réserves et ressources des États : quelles
sources gratuites répondent, et sur combien des 40 premières économies.

    python -m scripts.measure_p25_sources_etats

Critères : `docs/phase0/etats-budget-dette.md`, poussés avant toute lecture.
Gel : `docs/phase0/etats-budget-dette.json`.

**Une requête par flux, le panel entier dans la clé**, jamais une requête par
pays : le FMI interdit l'aspiration en masse (`docs/parallele/sources-pays.md`).
Aucune clé, aucun compte, aucun contournement d'un refus.

**Aucun contrôle ne s'arrête au code HTTP** (R113 : un `200` à 3 273 octets
sans une observation). Une grandeur se juge sur le nombre de pays qui ont une
VALEUR, et chaque source a un contrôle sur une valeur connue.

Codes de sortie : 0 relevé écrit ; 3 un contrôle à valeur connue n'a pas
répondu (réseau), rien n'est écrit.
"""

from __future__ import annotations

import io
import json
import statistics
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.bis import _quarter_cols, _quarter_points, _rows  # noqa: E402

GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "etats-budget-dette.json"

#: Un nom de client générique, jamais l'adresse de Daoudi.
AGENT = "FinTerminal/1.0 (measurement probe)"
TIMEOUT = 180.0
IMF = "https://api.imf.org/external/sdmx/2.1/data"
#: Mesuré à R113 : le JSON du FMI rend 500, seul ce XML rend 200.
IMF_ACCEPT = "application/vnd.sdmx.structurespecificdata+xml;version=2.1"
WB = "https://api.worldbank.org/v2"
BIS_TC = "https://data.bis.org/static/bulk/WS_TC_csv_col.zip"
EIA_BULK = "https://www.eia.gov/opendata/bulk/INTL.zip"
#: Plafond écrit d'avance pour un fichier complet (critères, « 50 Mo »).
PLAFOND_OCTETS = 50 * 1024 * 1024

PANEL_TAILLE = 40
PANEL_MIN_PAYS = 150
RECENT_MIN, RECENT_MAX = 2023, 2026
SEUIL_UTILISABLE, SEUIL_PARTIEL = 30, 15

#: (famille, clé, libellé, flux FMI, clé SDMX avec `{pays}`, filtre d'indicateur)
GRANDEURS_FMI: list[tuple[str, str, str]] = [
    ("F1", "GGR_NGDP", "recettes des administrations, % du PIB (WEO)"),
    ("F1", "GGX_NGDP", "dépenses des administrations, % du PIB (WEO)"),
    ("F1", "GGXCNL_NGDP", "solde total, % du PIB (WEO)"),
    ("F1", "GGXONLB_NGDP", "solde primaire, % du PIB (WEO)"),
    ("F1", "GGXWDG_NGDP", "dette brute, % du PIB (WEO)"),
    ("F1", "GGXWDN_NGDP", "dette nette, % du PIB (WEO)"),
]
COFOG = [f"GF{n:02d}_T" for n in range(1, 11)]
COFOG_NOMS = {
    "GF01_T": "services généraux", "GF02_T": "défense", "GF03_T": "ordre public",
    "GF04_T": "affaires économiques", "GF05_T": "environnement", "GF06_T": "logement",
    "GF07_T": "santé", "GF08_T": "loisirs, culture, culte", "GF09_T": "éducation",
    "GF10_T": "protection sociale",
}
GDD = {
    "FL_S13_POGDP_PT": "dette des administrations publiques, % du PIB (GDD)",
    "FL_S1311MIXED_POGDP_PT": "dette de l'administration centrale, % du PIB (GDD)",
}
IL = {
    "RGV_REVS": "or des réserves, volume en millions d'onces fines (IL)",
    "RGOLDMV_REVS": "or des réserves, valeur de marché en DTS (IL)",
    "TRGMV_REVS": "réserves totales or compris, valeur de marché (IL)",
}

#: (famille, code, libellé, source Banque mondiale ou None pour WDI)
GRANDEURS_BM: list[tuple[str, str, str, int | None]] = [
    ("F4", "GC.DOD.TOTL.GD.ZS", "dette de l'administration centrale, % du PIB (WDI)", None),
    ("F4", "GC.XPN.INTP.ZS", "charge d'intérêts, % des dépenses (WDI)", None),
    ("F4", "DT.DOD.DECT.CD", "dette extérieure, pays à revenu faible et moyen (IDS)", None),
    ("F4", "DP.DOD.DECT.CR.GG.Z1", "dette brute des administrations, % du PIB (QPSD)", 20),
    ("F4", "DP.DOD.DECX.CR.GG.Z1", "dette détenue par des non-résidents, % du PIB (QPSD)", 20),
    ("F4", "DP.DOD.DECF.CR.GG.Z1", "dette en devises étrangères, % du PIB (QPSD)", 20),
    ("F4", "DP.DOD.DSTC.CR.GG.Z1", "dette à court terme, % du PIB (QPSD)", 20),
    ("F4", "DT.DOD.DECT.CD.GG.AR.US", "dette extérieure des administrations, USD (QEDS)", 22),
    ("F5", "FI.RES.TOTL.CD", "réserves totales or compris, USD (WDI)", None),
    ("F5", "FI.RES.XGLD.CD", "réserves hors or, USD (WDI)", None),
    ("F5", "FI.RES.TOTL.MO", "réserves en mois d'importations (WDI)", None),
    ("F6", "NY.GDP.TOTL.RT.ZS", "rentes des ressources naturelles, % du PIB (WDI)", None),
    ("F6", "NY.GDP.PETR.RT.ZS", "rentes pétrolières, % du PIB (WDI)", None),
    ("F6", "ER.H2O.INTR.PC", "eau douce renouvelable par habitant, m³ (WDI)", None),
    ("F6", "ER.H2O.FWST.ZS", "stress hydrique, % des ressources (WDI)", None),
    ("F6", "AG.LND.ARBL.ZS", "terres arables, % de la surface (WDI)", None),
]

#: Valeurs connues, relues avant de juger (C2). Sources : R113 et la grille
#: d'accès (`docs/parallele/sources-pays.md`).
CONNU_WEO_FRA_1980 = 21.300088
CONNU_BM_FRA_PIB_1960 = 61959085885.34

#: Une once fine en tonnes. Mesuré : `RGV_REVS` est servi EN ONCES malgré
#: `SCALE=6` (États-Unis 261 498 900 onces fin 2025) ; `SCALE` ne règle que
#: l'affichage. Le lire comme des millions donnait 8 milliards de tonnes.
TONNES_PAR_ONCE = 31.1034768e-6


class ControleMuet(RuntimeError):
    """Un contrôle à valeur connue n'a pas répondu : sortie 3, rien d'écrit."""


# ---------------------------------------------------------------- calcul pur


def annee(periode: str) -> int | None:
    """`"2024"`, `"2024Q3"`, `"2024-Q3"`, `"2024-03"` → 2024 ; sinon `None`."""
    tete = (periode or "")[:4]
    return int(tete) if tete.isdigit() else None


def couverture(par_pays: dict[str, dict[int, float]], panel: list[str]) -> dict[str, Any]:
    """Par grandeur : combien de pays du panel ont une valeur récente, et depuis quand.

    Les années au-delà de `RECENT_MAX` (prévisions) ne comptent ni pour la
    récence ni pour la dernière année : elles sont comptées à part.
    """
    recents, absents, anciens, debuts, dernieres = [], [], [], [], {}
    avec_prevision = 0
    for pays in panel:
        annees = sorted(a for a in par_pays.get(pays, {}) if a <= RECENT_MAX)
        if any(a > RECENT_MAX for a in par_pays.get(pays, {})):
            avec_prevision += 1
        if not annees:
            absents.append(pays)
            continue
        debuts.append(annees[0])
        dernieres[pays] = annees[-1]
        (recents if annees[-1] >= RECENT_MIN else anciens).append(pays)
    n = len(recents)
    return {
        "pays_recents": n,
        "pays_avec_valeur": len(dernieres),
        "classement": classer(n),
        "plus_ancienne_annee": min(debuts) if debuts else None,
        "annee_debut_mediane": int(statistics.median(debuts)) if debuts else None,
        "derniere_annee_max": max(dernieres.values()) if dernieres else None,
        "derniere_annee_mediane": int(statistics.median(dernieres.values())) if dernieres else None,
        "pays_sans_valeur": absents,
        "pays_valeur_ancienne": {p: dernieres[p] for p in anciens},
        "pays_avec_annees_au_dela_de_2026": avec_prevision,
    }


def classer(pays_recents: int) -> str:
    if pays_recents >= SEUIL_UTILISABLE:
        return "utilisable"
    if pays_recents >= SEUIL_PARTIEL:
        return "partielle"
    return "insuffisante"


def choisir_panel(pib: list[dict[str, Any]], pays_reels: set[str]) -> tuple[int, list[dict[str, Any]]]:
    """Les `PANEL_TAILLE` plus gros PIB, sur la dernière année où au moins
    `PANEL_MIN_PAYS` pays sont remplis. Agrégats exclus par `pays_reels`."""
    par_annee: dict[int, list[dict[str, Any]]] = {}
    for ligne in pib:
        code = ligne.get("countryiso3code")
        a = annee(ligne.get("date") or "")
        if code in pays_reels and a is not None and ligne.get("value") is not None:
            par_annee.setdefault(a, []).append(ligne)
    for a in sorted(par_annee, reverse=True):
        if len(par_annee[a]) >= PANEL_MIN_PAYS:
            tri = sorted(par_annee[a], key=lambda l: l["value"], reverse=True)[:PANEL_TAILLE]
            return a, [
                {"iso3": l["countryiso3code"], "nom": l["country"]["value"], "pib_usd": l["value"]}
                for l in tri
            ]
    raise ControleMuet("aucune année de PIB assez remplie")


def lire_sdmx(corps: bytes) -> list[tuple[dict[str, str], dict[int, float]]]:
    """XML structure-specific → [(attributs de la série, {année: valeur})].

    Une observation sans `OBS_VALUE` n'est pas une valeur (R113 : le FMI n'en
    sert pas, mais on ne le suppose pas)."""
    racine = ElementTree.fromstring(corps)
    out = []
    for s in racine.iter():
        if s.tag.rsplit("}", 1)[-1] != "Series":
            continue
        valeurs: dict[int, float] = {}
        for o in s:
            if o.tag.rsplit("}", 1)[-1] != "Obs":
                continue
            v, a = o.get("OBS_VALUE"), annee(o.get("TIME_PERIOD") or "")
            if v not in (None, "", "NaN") and a is not None:
                valeurs[a] = float(v)
        out.append((dict(s.attrib), valeurs))
    return out


def lire_bm(lignes: list[dict[str, Any]]) -> dict[str, dict[int, float]]:
    """Lignes Banque mondiale → {pays: {année: valeur}}.

    Une ligne `value: null` EXISTE sans être une valeur (R113) : elle ne compte
    pas. Une série trimestrielle garde la dernière valeur de chaque année.

    Mesuré le 2027-01-01 sur la source 22 (dette extérieure trimestrielle) :
    `countryiso3code` y est VIDE sur chaque ligne, le code est dans
    `country.id`. Lu sur le seul premier champ, la source sortait à 0 pays sur
    40 alors qu'elle en sert des centaines de lignes."""
    out: dict[str, dict[int, float]] = {}
    for l in sorted(lignes, key=lambda x: x.get("date") or ""):
        a = annee(l.get("date") or "")
        if l.get("value") is None or a is None:
            continue
        pays = l.get("countryiso3code") or (l.get("country") or {}).get("id") or ""
        out.setdefault(pays, {})[a] = float(l["value"])
    return out


def lire_eia_reserves(texte: io.TextIOBase, panel: list[str]) -> tuple[dict[str, Any], dict[str, dict[int, float]]]:
    """Fichier complet `INTL` de l'EIA : les produits qui ont une série de
    réserves (activité 6), et le charbon du panel. Une case non numérique
    (`NA`, `--`) n'est pas une valeur."""
    produits: dict[str, int] = {}
    charbon: dict[str, dict[int, float]] = {}
    for ligne in texte:
        d = json.loads(ligne)
        sid = d.get("series_id", "")
        morceaux = sid.split("-")
        if not sid.startswith("INTL.") or len(morceaux) < 4 or morceaux[1] != "6":
            continue
        nom = (d.get("name") or "").split(",")[0]
        produits[nom] = produits.get(nom, 0) + 1
        if morceaux[0] == "INTL.7" and morceaux[2] in panel and sid.endswith(".A"):
            for periode, valeur in d.get("data") or []:
                a = annee(str(periode))
                if a is not None and isinstance(valeur, (int, float)):
                    charbon.setdefault(morceaux[2], {})[a] = float(valeur)
    return {"series_de_reserves_par_produit": produits}, charbon


def constante_depuis(valeurs: dict[int, float]) -> int | None:
    """La première année de la dernière suite de valeurs identiques."""
    annees = sorted(valeurs)
    if not annees:
        return None
    debut = annees[-1]
    for a in reversed(annees[:-1]):
        if valeurs[a] != valeurs[annees[-1]]:
            break
        debut = a
    return debut


def valeurs_repetees(par_pays: dict[str, dict[int, float]], n: int = 3) -> list[str]:
    """Les pays dont les `n` dernières valeurs sont identiques : une série
    reconduite, pas une mesure neuve. À dire avant de la croire récente."""
    out = []
    for pays, valeurs in sorted(par_pays.items()):
        dernieres = [valeurs[a] for a in sorted(valeurs)[-n:]]
        if len(dernieres) == n and len(set(dernieres)) == 1:
            out.append(pays)
    return out


def ecart_sources(a: dict[str, dict[int, float]], b: dict[str, dict[int, float]], annee_cible: int) -> dict[str, Any]:
    """C6 : l'écart entre deux producteurs sur les pays communs, sans trancher."""
    ecarts = {
        p: round(a[p][annee_cible] - b[p][annee_cible], 2)
        for p in sorted(set(a) & set(b))
        if annee_cible in a[p] and annee_cible in b[p]
    }
    absolus = [abs(v) for v in ecarts.values()]
    return {
        "annee": annee_cible,
        "pays_communs": len(ecarts),
        "ecart_absolu_median_pts": round(statistics.median(absolus), 2) if absolus else None,
        "ecart_absolu_max_pts": max(absolus) if absolus else None,
        "pays_ecart_max": max(ecarts, key=lambda p: abs(ecarts[p])) if ecarts else None,
        "ecarts_pts": ecarts,
    }


# ---------------------------------------------------------------- lectures


def _get(client: httpx.Client, url: str, accept: str | None = None) -> httpx.Response:
    en_tetes = {"User-Agent": AGENT}
    if accept:
        en_tetes["Accept"] = accept
    return client.get(url, headers=en_tetes, timeout=TIMEOUT)


def _bm(client: httpx.Client, pays: str, code: str, source: int | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    url = f"{WB}/country/{pays}/indicator/{code}?format=json&per_page=20000&date=1800:2030"
    if source is not None:
        url += f"&source={source}"
    r = _get(client, url, "application/json")
    meta: dict[str, Any] = {"url": url.replace(pays, "<panel>"), "http": r.status_code, "octets": len(r.content)}
    try:
        p = r.json()
    except ValueError:
        meta["erreur"] = r.text[:160]
        return meta, []
    if not (isinstance(p, list) and len(p) == 2):
        meta["erreur"] = json.dumps(p, ensure_ascii=False)[:200]
        return meta, []
    meta["lastupdated"] = p[0].get("lastupdated")
    meta["lignes"] = len(p[1] or [])
    meta["lignes_value_nulle"] = sum(1 for l in p[1] or [] if l.get("value") is None)
    return meta, p[1] or []


def _fmi(client: httpx.Client, flux: str, cle: str) -> tuple[dict[str, Any], list]:
    url = f"{IMF}/{flux}/{cle}"
    r = _get(client, url, IMF_ACCEPT)
    meta: dict[str, Any] = {
        "url": f"{IMF}/{flux}/" + ".".join(["<panel>"] + cle.split(".")[1:]),
        "http": r.status_code,
        "octets": len(r.content),
        "type": r.headers.get("content-type", ""),
    }
    if r.status_code != 200:
        meta["erreur"] = r.text[:200]
        return meta, []
    series = lire_sdmx(r.content)
    meta["series"] = len(series)
    meta["observations"] = sum(len(v) for _, v in series)
    return meta, series


def _par_pays(series: list, indicateur: str, **filtre: str) -> dict[str, dict[int, float]]:
    out: dict[str, dict[int, float]] = {}
    for attrs, valeurs in series:
        if attrs.get("INDICATOR") != indicateur:
            continue
        if any(attrs.get(k) != v for k, v in filtre.items()):
            continue
        out.setdefault(attrs.get("COUNTRY", ""), {}).update(valeurs)
    return out


def _fichier_plafonne(client: httpx.Client, url: str) -> dict[str, Any]:
    """Télécharge sous le plafond ; au-delà, s'arrête et le dit."""
    meta: dict[str, Any] = {"url": url, "plafond_octets": PLAFOND_OCTETS}
    with client.stream("GET", url, headers={"User-Agent": AGENT}, timeout=TIMEOUT) as r:
        meta["http"] = r.status_code
        meta["type"] = r.headers.get("content-type", "")
        meta["taille_annoncee"] = int(r.headers["content-length"]) if "content-length" in r.headers else None
        tampon = bytearray()
        for morceau in r.iter_bytes():
            tampon.extend(morceau)
            if len(tampon) > PLAFOND_OCTETS:
                meta["arrete_au_plafond"] = True
                break
        meta["octets_lus"] = len(tampon)
        meta["corps"] = bytes(tampon)
    return meta


def main(argv: list[str] | None = None) -> int:
    releve: dict[str, Any] = {
        "read_at": datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),
        "regles": {
            "une_requete_par_flux_panel_dans_la_cle": True,
            "aucune_cle_aucun_compte": True,
            "recent": f"{RECENT_MIN} a {RECENT_MAX}",
            "classement": f"utilisable >= {SEUIL_UTILISABLE}/40, partielle {SEUIL_PARTIEL}-{SEUIL_UTILISABLE - 1}, insuffisante < {SEUIL_PARTIEL}",
        },
        "requetes": [],
    }
    grandeurs: list[dict[str, Any]] = []
    try:
        with httpx.Client(follow_redirects=True) as client:
            # ----------------------------------------------- le panel
            r = _get(client, f"{WB}/country?format=json&per_page=400", "application/json")
            pays_bm = r.json()[1]
            reels = {p["id"] for p in pays_bm if (p.get("region") or {}).get("id") != "NA"}
            iso2 = {p["id"]: p["iso2Code"] for p in pays_bm}
            releve["requetes"].append({"quoi": "liste des pays BM", "http": r.status_code, "pays_reels": len(reels)})
            meta, pib = _bm(client, "all", "NY.GDP.MKTP.CD", None)
            releve["requetes"].append({"quoi": "PIB de tous les pays", **meta})
            fra = lire_bm([l for l in pib if l.get("countryiso3code") == "FRA"])
            if fra.get("FRA", {}).get(1960) is None:
                # `date=1800:2030` sur `all` : on relit la France seule pour le contrôle.
                _, lf = _bm(client, "FRA", "NY.GDP.MKTP.CD", None)
                fra = lire_bm(lf)
            controle_bm = fra.get("FRA", {}).get(1960)
            if controle_bm is None:
                raise ControleMuet("Banque mondiale : PIB France 1960 illisible")
            annee_panel, panel_lignes = choisir_panel(pib, reels)
            panel = [p["iso3"] for p in panel_lignes]
            releve["panel"] = {"annee_pib": annee_panel, "pays": panel_lignes}
            releve["controles"] = {
                "bm_pib_france_1960": {"attendu": CONNU_BM_FRA_PIB_1960, "lu": controle_bm},
            }
            cle_bm = ";".join(panel)
            cle_fmi = "+".join(panel)

            # ----------------------------------------------- FMI WEO (F1)
            codes = "+".join(c for _, c, _ in GRANDEURS_FMI)
            meta, weo = _fmi(client, "IMF.RES,WEO", f"{cle_fmi}.{codes}.A")
            releve["requetes"].append({"quoi": "FMI WEO, six grandeurs", **meta})
            # Contrôle : la France 1980 (R113). Le panel la contient toujours.
            lu = _par_pays(weo, "GGXWDG_NGDP").get("FRA", {}).get(1980)
            if lu is None:
                raise ControleMuet("FMI WEO : dette France 1980 illisible")
            releve["controles"]["fmi_weo_dette_france_1980"] = {"attendu": CONNU_WEO_FRA_1980, "lu": lu}
            releve["weo_attributs_serie"] = sorted({k for a, _ in weo for k in a})
            weo_dette = _par_pays(weo, "GGXWDG_NGDP")
            weo_depenses = _par_pays(weo, "GGX_NGDP")
            for fam, code, lib in GRANDEURS_FMI:
                grandeurs.append({"famille": fam, "code": code, "libelle": lib, "source": "FMI WEO",
                                  "format": "XML SDMX 2.1", **couverture(_par_pays(weo, code), panel)})

            # ----------------------------------------------- FMI COFOG (F2)
            meta, cofog = _fmi(client, "IMF.STA,GFS_COFOG", f"{cle_fmi}.S13.G2MF.{'+'.join(COFOG)}.POGDP_PT.A")
            releve["requetes"].append({"quoi": "FMI GFS COFOG, dix fonctions", **meta})
            par_fonction = {c: _par_pays(cofog, c) for c in COFOG}
            for c in COFOG:
                grandeurs.append({"famille": "F2", "code": c, "libelle": f"dépenses : {COFOG_NOMS[c]}, % du PIB (GFS COFOG)",
                                  "source": "FMI GFS", "format": "XML SDMX 2.1", **couverture(par_fonction[c], panel)})
            # S23 : « la somme des dépenses par fonction recompose le total publié ».
            # Le flux COFOG ne sert pas de total : on compare au total du WEO,
            # autre millésime et autre flux, l'écart est relevé, pas tranché.
            somme: dict[str, dict[int, float]] = {}
            for p in panel:
                annees = set.intersection(*(set(par_fonction[c].get(p, {})) for c in COFOG))
                if annees:
                    somme[p] = {a: sum(par_fonction[c][p][a] for c in COFOG) for a in annees}
            releve["cofog_somme_contre_weo"] = ecart_sources(somme, weo_depenses, 2022)

            # ----------------------------------------------- FMI HPD et GDD (F3, F4)
            meta, hpd = _fmi(client, "IMF.FAD,HPD", f"{cle_fmi}.G63G_S13_POFYGDP.A")
            releve["requetes"].append({"quoi": "FMI dette historique (HPD)", **meta})
            grandeurs.append({"famille": "F3", "code": "G63G_S13_POFYGDP", "libelle": "dette brute, % du PIB (HPD)",
                              "source": "FMI HPD", "format": "XML SDMX 2.1",
                              **couverture(_par_pays(hpd, "G63G_S13_POFYGDP"), panel)})
            meta, gdd = _fmi(client, "IMF.FAD,GDD", f"{cle_fmi}.{'+'.join(GDD)}.A")
            releve["requetes"].append({"quoi": "FMI Global Debt Database", **meta})
            gdd_dette = _par_pays(gdd, "FL_S13_POGDP_PT")
            for code, lib in GDD.items():
                grandeurs.append({"famille": "F3", "code": code, "libelle": lib, "source": "FMI GDD",
                                  "format": "XML SDMX 2.1", **couverture(_par_pays(gdd, code), panel)})

            # ----------------------------------------------- FMI IL (F5)
            meta, il = _fmi(client, "IMF.STA,IL", f"{cle_fmi}.{'+'.join(IL)}..A")
            releve["requetes"].append({"quoi": "FMI liquidité internationale", **meta})
            unites = {"RGV_REVS": "FTO", "RGOLDMV_REVS": "XDR", "TRGMV_REVS": "XDR"}
            il_pp = {c: _par_pays(il, c, UNIT=unites[c]) for c in IL}
            for code, lib in IL.items():
                grandeurs.append({"famille": "F5", "code": code, "libelle": lib, "source": "FMI IL",
                                  "format": "XML SDMX 2.1", **couverture(il_pp[code], panel)})
            # S23 : l'or en tonnes et en valeur concordent-ils ? Le prix implicite
            # (valeur / volume) : s'il est le même partout, la valeur est
            # calculée par le FMI à un seul cours, la concordance est alors
            # construite et non vérifiée.
            prix = {}
            for p in panel:
                vol = il_pp["RGV_REVS"].get(p, {}).get(2025)
                val = il_pp["RGOLDMV_REVS"].get(p, {}).get(2025)
                if vol and val:
                    prix[p] = round(val / vol, 2)
            tonnes = {p: {"annee": max(v), "tonnes": round(v[max(v)] * TONNES_PAR_ONCE, 1)}
                      for p, v in il_pp["RGV_REVS"].items() if v}
            releve["or"] = {
                "echelle_note": "valeurs servies en unites (onces, DTS) malgre SCALE=6",
                "prix_implicite_dts_par_once_2025": prix,
                "prix_median": statistics.median(prix.values()) if prix else None,
                "prix_min_max": [min(prix.values()), max(prix.values())] if prix else None,
                "tonnes_derniere_annee": tonnes,
            }

            # ----------------------------------------------- Banque mondiale (F4, F5, F6)
            bm_series: dict[str, dict[str, dict[int, float]]] = {}
            for fam, code, lib, source in GRANDEURS_BM:
                meta, lignes = _bm(client, cle_bm, code, source)
                releve["requetes"].append({"quoi": f"BM {code}", **meta})
                bm_series[code] = lire_bm(lignes)
                grandeurs.append({"famille": fam, "code": code, "libelle": lib,
                                  "source": f"Banque mondiale{'' if source is None else f' (source {source})'}",
                                  "format": "JSON", **couverture(bm_series[code], panel)})

            # ----------------------------------------------- BRI, crédit aux administrations (F4)
            bri = _fichier_plafonne(client, BIS_TC)
            corps = bri.pop("corps")
            releve["requetes"].append({"quoi": "BRI WS_TC (fichier complet)", **bri})
            bri_pp: dict[str, dict[int, float]] = {}
            valorisations: set[str] = set()
            if bri["http"] == 200 and not bri.get("arrete_au_plafond"):
                lignes = _rows(corps)
                entete = list(next(lignes))
                idx = {n: i for i, n in enumerate(entete)}
                cols = _quarter_cols(entete)
                inverse = {v: k for k, v in iso2.items()}
                for row in lignes:
                    if not row or row[idx["TC_BORROWERS"]] != "G" or row[idx["UNIT_TYPE"]] != "770":
                        continue
                    if row[idx["TC_LENDERS"]] != "A":
                        continue
                    valorisations.add(row[idx["VALUATION"]] if "VALUATION" in idx else "?")
                    # Une série par valeur nominale (N) ; la valeur de marché (M) à part.
                    if "VALUATION" in idx and row[idx["VALUATION"]] != "N":
                        continue
                    p3 = inverse.get(row[idx["BORROWERS_CTY"]])
                    for periode, _, v in _quarter_points(row, cols):
                        bri_pp.setdefault(p3 or row[idx["BORROWERS_CTY"]], {})[annee(periode)] = v
            releve["bri_valorisations_vues"] = sorted(valorisations)
            grandeurs.append({"famille": "F4", "code": "WS_TC:G:A:770:N",
                              "libelle": "crédit aux administrations publiques, valeur nominale, % du PIB (BRI)",
                              "source": "BRI", "format": "CSV en zip (fichier complet)",
                              **couverture(bri_pp, panel)})

            # ----------------------------------------------- C6 : deux producteurs
            releve["ecarts_dette_brute"] = {
                "weo_contre_gdd": ecart_sources(weo_dette, gdd_dette, 2023),
                "weo_contre_qpsd": ecart_sources(weo_dette, bm_series["DP.DOD.DECT.CR.GG.Z1"], 2023),
                "weo_contre_bri": ecart_sources(weo_dette, bri_pp, 2023),
            }

            # ----------------------------------------------- F6 : réserves prouvées
            eia = _fichier_plafonne(client, EIA_BULK)
            corps = eia.pop("corps")
            releve["requetes"].append({"quoi": "EIA INTL (fichier complet)", **eia})
            reserves: dict[str, Any] = {
                "eia_api": "cle obligatoire (403 API_KEY_MISSING sans cle, app/config.py) : compte par e-mail, non cree",
            }
            charbon: dict[str, dict[int, float]] = {}
            if eia["http"] == 200 and not eia.get("arrete_au_plafond"):
                with zipfile.ZipFile(io.BytesIO(corps)) as archive:
                    membre = archive.infolist()[0]
                    reserves["fichier_decompresse"] = {"nom": membre.filename, "octets": membre.file_size}
                    with archive.open(membre) as brut:
                        infos, charbon = lire_eia_reserves(io.TextIOWrapper(brut, encoding="utf-8"), panel)
                reserves.update(infos)
                reserves["charbon_valeurs_repetees_3_ans"] = valeurs_repetees(charbon)
                depuis = {p: constante_depuis(v) for p, v in charbon.items()}
                reserves["charbon_constant_depuis"] = depuis
                reserves["charbon_constant_depuis_median"] = (
                    int(statistics.median(depuis.values())) if depuis else None
                )
            releve["reserves_prouvees"] = reserves
            grandeurs.append({"famille": "F6", "code": "INTL.7-6-MST", "libelle": "réserves de charbon, millions de tonnes courtes (EIA)",
                              "source": "EIA", "format": "JSON par ligne en zip (fichier complet)",
                              **couverture(charbon, panel)})
            releve["valeurs_repetees_3_ans"] = {
                code: valeurs_repetees(bm_series[code])
                for code in ("NY.GDP.TOTL.RT.ZS", "ER.H2O.INTR.PC", "AG.LND.ARBL.ZS")
            }
    except (httpx.HTTPError, ControleMuet) as exc:
        sys.stdout.write(f"controle sans reponse, rien d'ecrit : {exc!r}\n")
        return 3

    releve["grandeurs"] = grandeurs
    GEL.write_text(json.dumps(releve, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for g in grandeurs:
        sys.stdout.write(
            f"{g['famille']} {g['code']:<26} {g['pays_recents']:>2}/40 {g['classement']:<12} "
            f"depuis {g['plus_ancienne_annee']} (mediane {g['annee_debut_mediane']}) "
            f"derniere {g['derniere_annee_mediane']}\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
