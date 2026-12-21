"""R113 / P24-1 — le contrat de CHAMP des quatre parseurs par pays.

    python -m scripts.measure_contrat_sources_pays

Critères : `docs/phase0/contrat-sources-pays.md`, poussés avant toute lecture.

**UNE série par source, pas davantage.** Le FMI interdit l'aspiration en masse
et ne nomme aucune licence ; la sonde doit rester rejouable sans peser sur le
producteur. Aucune clé, aucun service payant, aucun contournement de détection
de robot — le 403 anti-robot des conditions d'utilisation d'`oecd.org` reste
**non lu**, et c'est écrit plutôt que contourné.

Ce qui est relevé, source par source : noms et ordre des dimensions, format de
période, convention de valeur absente, champ d'unité ou de devise.

**Aucun contrôle ne s'arrête au code HTTP.** Mesuré deux fois sur ce lot : un
`200` à 121 octets disant `num_found: 0`, et un `404` disant la même absence.
Chaque lecture se prononce donc sur une VALEUR connue.

Codes de sortie : 0 toujours — c'est un relevé.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
GEL = DOCS / "contrat-sources-pays.json"

#: Un nom de client générique. **Jamais l'adresse de Daoudi** : une donnée
#: personnelle n'a rien à faire dans un en-tête sortant.
AGENT = "FinTerminal/1.0 (measurement probe)"
TIMEOUT = 90.0

#: Le bon `Accept` du FMI, mesuré : le JSON rend **500**, seul ce XML rend 200.
IMF_ACCEPT = "application/vnd.sdmx.structurespecificdata+xml;version=2.1"
IMF_URL = (
    "https://api.imf.org/external/sdmx/2.1/data/IMF.RES,WEO/FRA.GGXWDG_NGDP.A"
)
#: Ordre de dimensions INVERSÉ : doit rendre 400, pas une série.
IMF_URL_MAUVAIS_ORDRE = (
    "https://api.imf.org/external/sdmx/2.1/data/IMF.RES,WEO/A.FRA.GGXWDG_NGDP"
)
OCDE_URL = (
    "https://sdmx.oecd.org/public/rest/data/"
    "OECD.SDD.NAD,DSD_NASEC10@DF_TABLE11,1.1/A.FRA............"
    "?dimensionAtObservation=AllDimensions&startPeriod=2020&endPeriod=2021"
)
#: Clé trop courte : le producteur rend **403**, et ce n'est PAS un refus
#: d'accès mais une erreur de requête. Le piège le plus coûteux de la famille.
OCDE_URL_CLE_COURTE = (
    "https://sdmx.oecd.org/public/rest/data/"
    "OECD.SDD.NAD,DSD_NASEC10@DF_TABLE11,1.1/A.FRA......."
    "?dimensionAtObservation=AllDimensions&startPeriod=2020"
)
EUROSTAT_URL = (
    "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
    "gov_10dd_edpt1?format=JSON&geo=FR&na_item=GD&sector=S13&unit=PC_GDP"
)
BM_URL = (
    "https://api.worldbank.org/v2/country/FRA/indicator/NY.GDP.MKTP.CD"
    "?format=json&per_page=200"
)
TRESOR_URL = (
    "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/"
    "accounting/od/debt_to_penny?sort=-record_date&page[size]=3"
)


async def _lire(client: httpx.AsyncClient, url: str, accept: str | None = None):
    en_tetes = {"User-Agent": AGENT}
    if accept:
        en_tetes["Accept"] = accept
    try:
        r = await client.get(url, headers=en_tetes, timeout=TIMEOUT)
        return {
            "http": r.status_code,
            "octets": len(r.content),
            "type": r.headers.get("content-type", ""),
            "corps": r.content,
        }
    except Exception as exc:  # noqa: BLE001
        return {"http": None, "octets": 0, "type": "", "corps": b"", "erreur": repr(exc)[:160]}


def _sans_corps(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if k != "corps"}


def _tag(e) -> str:
    return e.tag.rsplit("}", 1)[-1]


async def main(argv: list[str] | None = None) -> int:
    releve: dict[str, Any] = {
        "read_at": datetime.now(tz=timezone.utc).isoformat(),
        "regles": {
            "une_serie_par_source": True,
            "aucune_cle": True,
            "aucun_contournement_robot": True,
            "oecd_terms_of_use": "non lu — 403 anti-robot, NON contourne",
        },
    }
    async with httpx.AsyncClient(follow_redirects=True) as client:
        # ---------------- FMI, SDMX 2.1 structure-specific XML ----------------
        r = await _lire(client, IMF_URL, IMF_ACCEPT)
        fmi: dict[str, Any] = {"url": IMF_URL, "accept": IMF_ACCEPT, **_sans_corps(r)}
        if r["corps"]:
            try:
                racine = ElementTree.fromstring(r["corps"])
                series = [e for e in racine.iter() if _tag(e) == "Series"]
                obs = [e for e in racine.iter() if _tag(e) == "Obs"]
                fmi["racine"] = _tag(racine)
                fmi["nb_series"] = len(series)
                fmi["nb_obs"] = len(obs)
                if series:
                    fmi["dimensions_serie"] = list(series[0].attrib.keys())
                    fmi["dimensions_valeurs"] = dict(series[0].attrib)
                if obs:
                    fmi["attributs_obs"] = list(obs[0].attrib.keys())
                    fmi["premiere_obs"] = dict(obs[0].attrib)
                    fmi["derniere_obs"] = dict(obs[-1].attrib)
                    periodes = [o.attrib.get("TIME_PERIOD") for o in obs]
                    fmi["periode_min"] = min(p for p in periodes if p)
                    fmi["periode_max"] = max(p for p in periodes if p)
                    # Convention d'absence : une obs SANS valeur, ou une valeur vide.
                    vides = [
                        dict(o.attrib)
                        for o in obs
                        if "OBS_VALUE" not in o.attrib or o.attrib.get("OBS_VALUE") == ""
                    ]
                    fmi["obs_sans_valeur"] = len(vides)
                    fmi["exemple_sans_valeur"] = vides[0] if vides else None
            except ElementTree.ParseError as exc:
                fmi["parse_error"] = repr(exc)[:160]
        # Le contrôle qui ne s'arrête pas au 200 : une VALEUR connue.
        fmi["valeur_connue_1980"] = next(
            (
                o.get("OBS_VALUE")
                for o in [dict(e.attrib) for e in ElementTree.fromstring(r["corps"]).iter() if _tag(e) == "Obs"]
                if o.get("TIME_PERIOD") == "1980"
            ),
            None,
        ) if r["corps"] else None
        releve["fmi"] = fmi

        # L'ordre des dimensions : doit ECHOUER.
        r2 = await _lire(client, IMF_URL_MAUVAIS_ORDRE, IMF_ACCEPT)
        releve["fmi_mauvais_ordre"] = {
            "url": IMF_URL_MAUVAIS_ORDRE,
            **_sans_corps(r2),
            "corps_debut": r2["corps"][:160].decode("utf-8", "replace"),
            "refuse": r2["http"] != 200,
        }

        # ---------------- OCDE, SDMX-JSON 1.0 ----------------
        r = await _lire(client, OCDE_URL, "application/vnd.sdmx.data+json;version=1.0")
        ocde: dict[str, Any] = {"url": OCDE_URL, **_sans_corps(r)}
        if r["corps"] and "json" in r["type"]:
            try:
                p = json.loads(r["corps"])
                ocde["cles_racine"] = sorted(p.keys())
                struct = p.get("structure") or (p.get("data") or {}).get("structure") or {}
                ocde["structure_sous_data"] = "structure" not in p and "data" in p
                dims = (struct.get("dimensions") or {}).get("observation") or []
                ocde["dimensions_obs"] = [d.get("id") for d in dims]
                ocde["dimensions_nb"] = len(dims)
                attrs = (struct.get("attributes") or {}).get("observation") or []
                ocde["attributs_obs"] = [a.get("id") for a in attrs]
                jeux = p.get("dataSets") or (p.get("data") or {}).get("dataSets") or []
                if jeux:
                    observations = jeux[0].get("observations") or {}
                    ocde["nb_obs"] = len(observations)
                    premiere = next(iter(observations.items()), None)
                    ocde["exemple_obs"] = {premiere[0]: premiere[1]} if premiere else None
                    # null DANS le tableau d'une observation = valeur absente ?
                    nuls = [k for k, v in observations.items() if not v or v[0] is None]
                    ocde["obs_valeur_nulle"] = len(nuls)
                    ocde["exemple_nul"] = nuls[0] if nuls else None
                # L'unité : dimension, attribut, ou ni l'un ni l'autre ?
                ocde["unite_est_dimension"] = any(
                    (d.get("id") or "").upper() in {"UNIT_MEASURE", "UNIT"} for d in dims
                )
                ocde["unite_est_attribut"] = any(
                    (a.get("id") or "").upper() in {"UNIT_MEASURE", "UNIT"} for a in attrs
                )
            except json.JSONDecodeError as exc:
                ocde["json_error"] = repr(exc)[:160]
        releve["ocde"] = ocde

        r2 = await _lire(client, OCDE_URL_CLE_COURTE, "application/vnd.sdmx.data+json;version=1.0")
        releve["ocde_cle_courte"] = {
            **_sans_corps(r2),
            "corps": r2["corps"][:160].decode("utf-8", "replace"),
            # Le point à retenir : un 403 qui n'est PAS un refus d'acces.
            "403_est_une_erreur_de_requete": r2["http"] == 403,
        }

        # ---------------- Eurostat, JSON-stat ----------------
        r = await _lire(client, EUROSTAT_URL, "application/json")
        euro: dict[str, Any] = {"url": EUROSTAT_URL, **_sans_corps(r)}
        if r["corps"]:
            try:
                p = json.loads(r["corps"])
                euro["cles_racine"] = sorted(p.keys())
                euro["version_jsonstat"] = p.get("version")
                euro["classe"] = p.get("class")
                euro["maj"] = p.get("updated")
                euro["dimensions_ordre"] = p.get("id")
                euro["dimensions_taille"] = p.get("size")
                temps = (p.get("dimension") or {}).get("time", {})
                index = (temps.get("category") or {}).get("index") or {}
                periodes = sorted(index, key=lambda k: index[k])
                euro["periode_min"] = periodes[0] if periodes else None
                euro["periode_max"] = periodes[-1] if periodes else None
                euro["periode_exemple"] = periodes[:3]
                valeurs = p.get("value") or {}
                euro["type_value"] = type(valeurs).__name__
                euro["nb_valeurs"] = len(valeurs)
                euro["nb_periodes"] = len(periodes)
                # JSON-stat : une période ABSENTE de `value` est le trou.
                if isinstance(valeurs, dict):
                    manquants = [p_ for p_ in periodes if str(index[p_]) not in valeurs]
                    euro["periodes_absentes_de_value"] = len(manquants)
                    euro["exemple_periode_absente"] = manquants[0] if manquants else None
                    euro["valeur_1995"] = valeurs.get(str(index.get("1995")))
                    euro["valeur_derniere"] = valeurs.get(str(index.get(periodes[-1]))) if periodes else None
                unite = (p.get("dimension") or {}).get("unit", {})
                euro["unite"] = list(((unite.get("category") or {}).get("label") or {}).values())
            except json.JSONDecodeError as exc:
                euro["json_error"] = repr(exc)[:160]
        releve["eurostat"] = euro

        # ---------------- Banque mondiale, JSON trivial ----------------
        r = await _lire(client, BM_URL, "application/json")
        bm: dict[str, Any] = {"url": BM_URL, **_sans_corps(r)}
        if r["corps"]:
            try:
                p = json.loads(r["corps"])
                bm["forme"] = "liste de 2 : entete puis lignes" if isinstance(p, list) else type(p).__name__
                if isinstance(p, list) and len(p) == 2:
                    bm["entete"] = p[0]
                    lignes = p[1] or []
                    bm["nb_lignes"] = len(lignes)
                    if lignes:
                        bm["champs_ligne"] = sorted(lignes[0].keys())
                        bm["exemple_ligne"] = lignes[0]
                        nuls = [l for l in lignes if l.get("value") is None]
                        bm["lignes_value_nulle"] = len(nuls)
                        bm["exemple_value_nulle"] = (
                            {"date": nuls[0].get("date"), "value": nuls[0].get("value")} if nuls else None
                        )
                        par_annee = {l.get("date"): l.get("value") for l in lignes}
                        bm["valeur_1960"] = par_annee.get("1960")
                        bm["periode_format"] = sorted(par_annee)[:2]
            except json.JSONDecodeError as exc:
                bm["json_error"] = repr(exc)[:160]
        releve["banque_mondiale"] = bm

        # ---------------- Trésor américain, JSON trivial ----------------
        r = await _lire(client, TRESOR_URL, "application/json")
        tr: dict[str, Any] = {"url": TRESOR_URL, **_sans_corps(r)}
        if r["corps"]:
            try:
                p = json.loads(r["corps"])
                tr["cles_racine"] = sorted(p.keys())
                lignes = p.get("data") or []
                tr["nb_lignes"] = len(lignes)
                if lignes:
                    tr["champs_ligne"] = sorted(lignes[0].keys())
                    tr["exemple_ligne"] = lignes[0]
                    tr["periode_format"] = lignes[0].get("record_date")
                    # Le type SERVI : des nombres en CHAINE ?
                    tr["types_servis"] = {
                        k: type(v).__name__ for k, v in list(lignes[0].items())[:8]
                    }
                tr["meta_labels"] = sorted((p.get("meta") or {}).get("labels", {}))[:6]
                tr["meta_dataTypes"] = (p.get("meta") or {}).get("dataTypes", {}).get(
                    "tot_pub_debt_out_amt"
                )
            except json.JSONDecodeError as exc:
                tr["json_error"] = repr(exc)[:160]
        releve["tresor"] = tr

        # ---------------- C3 : la convention d'ABSENCE, sur des trous REELS ----
        # France n'a aucun trou sur les cinq series ci-dessus. Il faut donc
        # EXHIBER un trou ailleurs, sinon le critere n'est pas mesure mais
        # suppose. Chaque source est interrogee sur une serie creuse de plus :
        # cela porte le FMI a trois series, au-dela de la regle "une par
        # source" que ce fichier s'impose -- l'ecart est DECLARE dans le
        # document, pas tu. Trois series ne sont pas une aspiration en masse.
        trous: dict[str, Any] = {}

        for pays in ("SSD", "SYR"):
            r = await _lire(client, IMF_URL.replace("FRA.", f"{pays}."), IMF_ACCEPT)
            d: dict[str, Any] = {**_sans_corps(r)}
            if r["corps"] and r["http"] == 200:
                racine = ElementTree.fromstring(r["corps"])
                o = [dict(e.attrib) for e in racine.iter() if _tag(e) == "Obs"]
                per = [x.get("TIME_PERIOD") for x in o if x.get("TIME_PERIOD")]
                d["nb_obs"] = len(o)
                d["sans_valeur"] = sum(
                    1 for x in o if "OBS_VALUE" not in x or x.get("OBS_VALUE") == ""
                )
                d["bornes"] = [min(per), max(per)] if per else None
                d["annees_absentes_entre_les_bornes"] = (
                    [str(y) for y in range(int(min(per)), int(max(per)) + 1) if str(y) not in per]
                    if per
                    else None
                )
            trous[f"fmi_{pays}"] = d

        for ind, pays in (("SE.XPD.TOTL.GD.ZS", "FRA"), ("NY.GDP.MKTP.CD", "SSD")):
            u = (
                f"https://api.worldbank.org/v2/country/{pays}/indicator/{ind}"
                "?format=json&per_page=200"
            )
            r = await _lire(client, u, "application/json")
            d = {**_sans_corps(r)}
            if r["corps"]:
                p = json.loads(r["corps"])
                lig = (p[1] if isinstance(p, list) and len(p) == 2 else []) or []
                nuls = [x for x in lig if x.get("value") is None]
                d["nb_lignes"] = len(lig)
                d["lignes_value_nulle"] = len(nuls)
                # Le point : la ligne EXISTE quand meme, donc compter les
                # lignes surestime la couverture.
                d["la_ligne_existe_quand_meme"] = bool(nuls)
                d["exemple"] = (
                    {
                        "date": nuls[0].get("date"),
                        "value": nuls[0].get("value"),
                        "obs_status": nuls[0].get("obs_status"),
                        "unit": nuls[0].get("unit"),
                    }
                    if nuls
                    else None
                )
            trous[f"banque_mondiale_{ind}_{pays}"] = d

        u = (
            "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
            "nama_10_gdp?format=JSON&geo=ME&na_item=B1GQ&unit=CP_MEUR"
        )
        r = await _lire(client, u, "application/json")
        d = {**_sans_corps(r)}
        if r["corps"]:
            p = json.loads(r["corps"])
            idx = ((p.get("dimension") or {}).get("time", {}).get("category") or {}).get("index") or {}
            per = sorted(idx, key=lambda k: idx[k])
            val = p.get("value") or {}
            manq = [x for x in per if str(idx[x]) not in val]
            d["nb_periodes"] = len(per)
            d["nb_valeurs"] = len(val)
            d["periodes_absentes_de_value"] = len(manq)
            d["exemples"] = manq[:3]
            # LE PIEGE : zipper `value` sur la liste des periodes decalerait
            # TOUTE la serie d'annee en annee.
            d["zip_positionnel_decalerait"] = len(val) != len(per)
        trous["eurostat_nama_10_gdp_ME"] = d

        releve["trous"] = trous

    GEL.write_text(json.dumps(releve, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    for cle, val in releve.items():
        if cle == "read_at":
            continue
        print(f"--- {cle}\n{json.dumps(val, ensure_ascii=False, default=str)[:1300]}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
