"""R167 (P22-17) : les stocks de gaz europeens, quelle source gratuite repond : Phase 0.

    python -m scripts.measure_p22_gaz_europe --fetch    # reseau : ecrit mesures/gaz_europe/*.json
    python -m scripts.measure_p22_gaz_europe            # mesure, sans reseau
    python -m scripts.measure_p22_gaz_europe --freeze   # ecrit docs/phase0/p22-gaz-europe.json

Phase 0 seulement : rien dans `app/`. Trois candidates, fixees ICI avant toute mesure :
AGSI+ de GIE (le remplissage journalier), Eurostat `nrg_stk_gasm` (stocks mensuels),
ENTSOG (flux physiques aux points de stockage).

CRITERES (jamais ajustes apres) :

- C1 acces : « joignable sans cle » = l'hote repond 200 ET rend des donnees. Une
  reponse « cle manquante » = « cle exigee » : AUCUNE cle n'est creee, la source
  part en ticket `arbitrage`.
- C2 licence et date : la date que le jeu se donne lui-meme (`updated`) et le DOI ;
  la licence se cite depuis la PAGE officielle recuperee (phrase recopiee), sinon
  « licence non etablie ».
- C3 couverture : par pays, la serie `STKCL_NAT` (stock de cloture, territoire
  national, millions de m3). Un pays est « avec stockage » s'il a au moins une valeur
  non nulle ; un 0 constant est un 0 publie (pas de stockage), JAMAIS confondu avec
  une case absente (null).
- C4 profondeur : premiere et derniere periode par pays ; « serie » = 10 ans ou plus
  de mois numeriques.
- C5 rythme : ecart entre `updated` et la derniere periode de l'UE27 (mensuel,
  retard attendu).
- C6 recoupement (ne rien melanger avec `energy_gas_storage`, EIA, Etats-Unis, en Bcf) :
  la variation mensuelle du stock Eurostat contre le flux net ENTSOG aux points de
  stockage du pays (injection = sortie du reseau, retrait = entree), converti a
  11,0 kWh/m3 (ordre de grandeur, pas une mesure). « concorde » = meme signe ET
  rapport entre 0,5 et 2 ; sinon « ne concorde pas ».
- C7 taille : toutes les series des pays avec stockage, format SERVI compact, sous
  200 Ko.

VERDICT : « servable » = C1 sans cle ET C3/C4 series de dix ans pour au moins dix
pays de l'UE ET C6 concorde pour la majorite des pays testes ; « cle exigee » ;
« ecarte ».

Sortie 0 si la mesure va au bout, 3 si un hote ou un fichier manque.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOSSIER = ROOT / "mesures" / "gaz_europe"
FREEZE = ROOT / "docs" / "phase0" / "p22-gaz-europe.json"
UA = {"User-Agent": "FinTerminal-research/1.0"}
EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/nrg_stk_gasm"
EUROSTAT_Q = "?format=JSON&lang=EN&stk_flow=STKCL_NAT&unit=MIO_M3"
AGSI = "https://agsi.gie.eu/api?country=DE&size=1"
ENTSOG = "https://transparency.entsog.eu/api/v1/"
COPYRIGHT = "https://ec.europa.eu/eurostat/web/main/help/copyright-notice"
COPYRIGHT_UE = "https://commission.europa.eu/legal-notice_en"
KWH_PAR_M3 = 11.0
PLAFOND_MCP = 200 * 1024
MOIS_TEST = ("2026-10", "2026-11")  # le stock de cloture d'octobre, puis de novembre
PAYS_TEST = ["FR", "IT", "AT", "HU", "PL", "CZ", "ES", "NL", "DE", "SK", "RO", "BG"]
UE27 = set("AT BE BG HR CY CZ DK EE FI FR DE EL HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split())


def _get(url: str) -> tuple[object, bytes]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:  # reseau : on le dit, on ne le masque pas
        return "ERR", str(e).encode()


def fetch() -> int:
    DOSSIER.mkdir(parents=True, exist_ok=True)
    s, b = _get(EUROSTAT + EUROSTAT_Q)
    if s != 200:
        sys.stdout.write(f"Eurostat : {s}\n")
        return 3
    (DOSSIER / "eurostat.json").write_bytes(b)
    sa, ba = _get(AGSI)
    (DOSSIER / "agsi.json").write_text(json.dumps({"status": sa, "body": ba[:400].decode("utf8", "replace")}), encoding="utf-8")
    lic = {}
    for nom, url in (("eurostat", COPYRIGHT), ("commission", COPYRIGHT_UE)):
        sc, bc = _get(url)
        txt = re.sub(r"<[^>]+>", " ", bc.decode("utf8", "replace")) if sc == 200 else ""
        txt = re.sub(r"\s+", " ", txt.replace("&nbsp;", " "))
        lic[nom] = {"url": url, "status": sc, "phrases": [txt[max(0, m.start() - 260) : m.end() + 200] for m in re.finditer(r"CC BY 4\.0", txt)][:2]}
    (DOSSIER / "licence.json").write_text(json.dumps(lic), encoding="utf-8")
    so, bo = _get(ENTSOG + "operatorpointdirections?limit=-1")
    if so != 200:
        sys.stdout.write(f"ENTSOG points : {so}\n")
        return 3
    pts = [r for r in json.loads(bo)["operatorpointdirections"] if "stor" in json.dumps(r.get("pointType", "")).lower() or "stor" in str(r.get("idPointType", "")).lower() or "Storage" in str(r.get("pointLabel", ""))]
    flux = {}
    for pays in PAYS_TEST:
        rows = [r for r in pts if r.get("tSOCountry") == pays and r.get("directionKey") in ("entry", "exit") and r.get("hasData")]
        trip = []
        for r in rows:
            trip.append(r["operatorKey"] + r["pointKey"] + r["directionKey"])  # format ENTSOG : clefs collees
        if not trip:
            flux[pays] = {"points": 0}
            continue
        q = urllib.parse.urlencode({"indicator": "Physical Flow", "periodType": "day", "from": f"{MOIS_TEST[1]}-01", "to": f"{MOIS_TEST[1]}-30", "pointDirection": ",".join(trip), "limit": -1, "timezone": "CET"})
        for _ in range(6):  # l'hote repond 503 « too many exports » : on reessaie, on ne conclut pas
            sf, bf = _get(ENTSOG + "operationaldatas?" + q)
            if sf != 503:
                break
            time.sleep(20)
        if sf != 200:
            flux[pays] = {"points": len(rows), "status": sf}
            continue
        ops = json.loads(bf).get("operationaldatas", [])
        net = 0.0
        n = 0
        for o in ops:
            try:
                v = float(o["value"])
            except (TypeError, ValueError):  # absent ou texte : une case absente n'est pas un 0
                continue
            n += 1
            net += v if o["directionKey"] == "exit" else -v
        flux[pays] = {"points": len(rows), "valeurs": n, "net_kwh_30j": net}
    (DOSSIER / "entsog.json").write_text(json.dumps({"storage_rows": len(pts), "flux": flux}), encoding="utf-8")
    return 0


def _cube(d: dict) -> dict[str, dict[str, float | None]]:
    ids, size = d["id"], d["size"]
    cats = {k: list(d["dimension"][k]["category"]["index"]) for k in ids}
    out: dict[str, dict[str, float | None]] = {}
    gi, ti = ids.index("geo"), ids.index("time")
    for pos, v in d["value"].items():
        p, idx = int(pos), []
        for n in reversed(size):
            idx.append(p % n)
            p //= n
        idx.reverse()
        out.setdefault(cats["geo"][idx[gi]], {})[cats["time"][idx[ti]]] = v
    return out


def mesure() -> dict | None:
    need = [DOSSIER / n for n in ("eurostat.json", "agsi.json", "licence.json", "entsog.json")]
    if not all(p.exists() for p in need):
        sys.stdout.write("fichiers absents : lancer --fetch\n")
        return None
    d = json.loads(need[0].read_text(encoding="utf-8"))
    serie = _cube(d)
    geo = d["dimension"]["geo"]["category"]["label"]
    pays = {}
    for g, ser in sorted(serie.items()):
        nn = sorted(t for t, v in ser.items() if v is not None)
        pays[g] = {
            "nom": geo[g],
            "mois_numeriques": len(nn),
            "premier": nn[0] if nn else None,
            "dernier": nn[-1] if nn else None,
            "avec_stockage": any(ser[t] != 0 for t in nn),
            "derniere_valeur_mm3": ser[nn[-1]] if nn else None,
        }
    ue = {g: p for g, p in pays.items() if g in UE27}
    avec = {g: p for g, p in ue.items() if p["avec_stockage"]}
    dix = [g for g, p in avec.items() if p["mois_numeriques"] >= 120]
    tout = {g: {t: v for t, v in sorted(serie[g].items())} for g in avec}
    taille = len(json.dumps(tout, separators=(",", ":")).encode())
    agsi = json.loads(need[1].read_text(encoding="utf-8"))
    licence = json.loads(need[2].read_text(encoding="utf-8"))
    ent = json.loads(need[3].read_text(encoding="utf-8"))
    dernier_ue = max(p["dernier"] for p in ue.values() if p["dernier"])
    recoupe = {}
    for g, f in ent["flux"].items():
        s = serie.get(g, {})
        a, b = s.get(MOIS_TEST[0]), s.get(MOIS_TEST[1])
        if a is None or b is None or "net_kwh_30j" not in f:
            recoupe[g] = {"verdict": "non mesurable", "flux": f}
            continue
        var = b - a
        net_mm3 = f["net_kwh_30j"] / KWH_PAR_M3 / 1e6
        ratio = net_mm3 / var if var else None
        ok = ratio is not None and 0.5 <= ratio <= 2
        recoupe[g] = {"variation_eurostat_mm3": round(var, 1), "flux_net_entsog_mm3": round(net_mm3, 1), "rapport": None if ratio is None else round(ratio, 2), "verdict": "concorde" if ok else "ne concorde pas"}
    mesurables = [r for r in recoupe.values() if r["verdict"] != "non mesurable"]
    concordent = [g for g, r in recoupe.items() if r["verdict"] == "concorde"]
    return {
        "eurostat": {"updated": d["updated"], "derniere_periode_ue": dernier_ue, "pays": pays, "ue27_avec_stockage": sorted(avec), "ue27_sans_stockage_publie": sorted(set(ue) - set(avec)), "ue27_series_10_ans": sorted(dix), "taille_octets_compact": taille, "sous_plafond_mcp": taille < PLAFOND_MCP},
        "agsi": agsi,
        "licence_eurostat": licence,
        "recoupement_entsog": recoupe,
        "recoupement_bilan": f"{len(concordent)} concordent sur {len(mesurables)} mesurables",
        "verdict_eurostat": "servable" if len(dix) >= 10 and mesurables and len(concordent) * 2 > len(mesurables) else "ecarte",
        "verdict_agsi": "cle exigee" if "API key" in agsi.get("body", "") else "a relire",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args()
    if a.fetch:
        return fetch()
    m = mesure()
    if m is None:
        return 3
    if a.freeze:
        FREEZE.write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    e = m["eurostat"]
    sys.stdout.write(
        f"Eurostat mis a jour {e['updated']}, derniere periode UE {e['derniere_periode_ue']}; "
        f"UE27 avec stockage {len(e['ue27_avec_stockage'])}, series de 10 ans {len(e['ue27_series_10_ans'])}, "
        f"taille {e['taille_octets_compact']} o; recoupement {m['recoupement_bilan']}; "
        f"verdicts Eurostat={m['verdict_eurostat']} AGSI={m['verdict_agsi']}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
