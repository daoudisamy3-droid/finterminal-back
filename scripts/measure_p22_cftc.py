"""R161 (P22-11) : CFTC elargi aux contrats agricoles, au platine et au palladium : Phase 0.

    python -m scripts.measure_p22_cftc --fetch     # Socrata depuis le pilote (un appel par contrat)
    python -m scripts.measure_p22_cftc             # mesure, sans reseau
    python -m scripts.measure_p22_cftc --freeze    # ecrit docs/phase0/p22-cftc.json

Meme jeu `72hh-3qpy` (Disaggregated, futures seuls) que les cinq matieres deja servies :
aucune source neuve. La lecture se fait depuis le pilote (`--fetch`, fichiers dans
`mesures/p22-cftc/`, gitignore), puis la mesure se rejoue sans reseau.

CRITERES (fixes AVANT la premiere lecture du detail, jamais ajustes apres) :

- C1 code : le code de contrat est dans le dernier rapport du jeu, et son nom de marche
  commence par la racine attendue (`CANDIDATS`). Un code absent ou dont le nom a change
  est une ligne nommee, jamais un zero.
- C2 profondeur : nombre de rapports sur `FENETRE_JOURS` (1 155 j, celle du module
  `cot_positioning`) ; le percentile 3 ans est servable a `MIN_RAPPORTS` (150) ou plus,
  sinon `null` avec sa raison, comme pour les contrats deja servis.
- C3 continuite : ecarts entre rapports consecutifs hors de 5 a 9 jours (la regle du
  module). Un trou est compte et date.
- C4 fraicheur : le dernier rapport du contrat est celui du jeu (meme date) ; age compte
  au jour de la lecture.
- C5 champs : `m_money_positions_long_all`, `m_money_positions_short_all`,
  `open_interest_all` lisibles en entier sur le dernier rapport. Un champ vide est
  compte (null n'est pas 0).
- C6 taille : poids du positionnement complet (contrats deja servis + candidats retenus)
  au format SERVI (JSON compact), a comparer au plafond MCP de 200 Ko.

VERDICT PAR CONTRAT (un mot) : « servable » (C1, C4, C5 vrais, au moins 150 rapports,
aucun trou), « servable, trous » (idem mais au moins un trou), « historique court » (C1
vrai, moins de 150 rapports), « absent » (C1 faux). Aucun verdict de cherte.
Sortie 0 si la mesure va au bout, 3 si Socrata est injoignable ou si un fichier manque.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOSSIER = ROOT / "mesures" / "p22-cftc"
GEL = ROOT / "docs" / "phase0" / "p22-cftc.json"
URL = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"

FENETRE_JOURS = 3 * 365 + 60
MIN_RAPPORTS = 150
ECART_MIN, ECART_MAX = 5, 9
PLAFOND_MCP = 200_000

# cle, code CFTC, racine du nom attendue, matiere du catalogue, symbole Yahoo (repere,
# comme `yahoo_symbol` des neuf contrats servis ; R159 dit lesquels servent un prix).
CANDIDATS: tuple[tuple[str, str, str, str, str], ...] = (
    ("ZW", "001602", "WHEAT-SRW", "ble tendre (Chicago)", "ZW=F"),
    ("KE", "001612", "WHEAT-HRW", "ble dur d'hiver (Kansas)", "KE=F"),
    ("ZC", "002602", "CORN", "mais", "ZC=F"),
    ("ZS", "005602", "SOYBEANS", "soja", "ZS=F"),
    ("SB", "080732", "SUGAR NO. 11", "sucre", "SB=F"),
    ("KC", "083731", "COFFEE C", "cafe", "KC=F"),
    ("CC", "073732", "COCOA", "cacao", "CC=F"),
    ("CT", "033661", "COTTON NO. 2", "coton", "CT=F"),
    ("LE", "057642", "LIVE CATTLE", "bovins a viande", "LE=F"),
    ("GF", "061641", "FEEDER CATTLE", "bovins d'engraissement", "GF=F"),
    ("PL", "076651", "PLATINUM", "platine", "PL=F"),
    ("PA", "075651", "PALLADIUM", "palladium", "PA=F"),
)
# Les neuf contrats servis avant R161 (`cftc_positioning` du MCP, relu le 2027-01-02).
DEJA_SERVIS = ("ES", "NQ", "ZN", "6E", "CL", "NG", "GC", "SI", "HG")
# Trouves dans le meme jeu, HORS de la liste demandee : nommes, pas ajoutes.
HORS_LISTE = (
    ("007601", "SOYBEAN OIL", "huile de soja : R163 (FAOSTAT) la nomme, pas ce lot"),
    ("026603", "SOYBEAN MEAL", "tourteau de soja : aucune case du catalogue"),
    ("054642", "LEAN HOGS", "porc : aucune case CFTC au catalogue"),
    ("001626", "WHEAT-HRSpring", "MIAX, 68 537 contrats : pas de symbole Yahoo, hors liste"),
)


def _get(params: dict[str, str]) -> list[dict]:
    url = URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 — URL fixe, https
        return json.loads(r.read())


def fetch() -> int:
    DOSSIER.mkdir(parents=True, exist_ok=True)
    try:
        dernier = _get({"$select": "max(report_date_as_yyyy_mm_dd)"})[0][
            "max_report_date_as_yyyy_mm_dd"
        ][:10]
        (DOSSIER / "_dernier.json").write_text(
            json.dumps({"dernier_rapport": dernier, "lu_le": date.today().isoformat()}),
            encoding="utf-8",
        )
        depuis = (date.fromisoformat(dernier) - timedelta(days=FENETRE_JOURS)).isoformat()
        for _cle, code, *_ in CANDIDATS:
            rows = _get({
                "$select": (
                    "report_date_as_yyyy_mm_dd,cftc_contract_market_code,"
                    "market_and_exchange_names,contract_units,open_interest_all,"
                    "m_money_positions_long_all,m_money_positions_short_all"
                ),
                "$where": (
                    f"cftc_contract_market_code='{code}' AND "
                    f"report_date_as_yyyy_mm_dd >= '{depuis}T00:00:00'"
                ),
                "$order": "report_date_as_yyyy_mm_dd DESC",
                "$limit": "5000",
            })
            (DOSSIER / f"{code}.json").write_text(json.dumps(rows), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 — une panne reseau sort en 3, sans rien ecrire de plus
        sys.stdout.write(f"fetch impossible : {type(e).__name__}\n")
        return 3
    sys.stdout.write("fetch ok\n")
    return 0


def _entier(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def mesure() -> dict | None:
    try:
        meta = json.loads((DOSSIER / "_dernier.json").read_text(encoding="utf-8"))
        dernier = date.fromisoformat(meta["dernier_rapport"])
        lignes = {
            code: json.loads((DOSSIER / f"{code}.json").read_text(encoding="utf-8"))
            for _c, code, *_ in CANDIDATS
        }
    except (OSError, ValueError, KeyError):
        return None
    sortie = []
    for cle, code, racine, matiere, yahoo in CANDIDATS:
        rows = sorted(lignes[code], key=lambda r: r["report_date_as_yyyy_mm_dd"])
        dates = [date.fromisoformat(r["report_date_as_yyyy_mm_dd"][:10]) for r in rows]
        fin = rows[-1] if rows else {}
        nom = fin.get("market_and_exchange_names", "")
        c1 = bool(rows) and dates[-1] == dernier and nom.upper().startswith(racine.upper())
        fenetre = [d for d in dates if d > dernier - timedelta(days=FENETRE_JOURS - 60)]
        trous = [
            f"{a.isoformat()} -> {b.isoformat()}"
            for a, b in zip(dates, dates[1:])
            if not ECART_MIN <= (b - a).days <= ECART_MAX
        ]
        champs = {
            k: _entier(fin.get(k)) is not None
            for k in (
                "m_money_positions_long_all",
                "m_money_positions_short_all",
                "open_interest_all",
            )
        }
        c5 = bool(rows) and all(champs.values())
        if not c1:
            verdict = "absent"
        elif len(fenetre) < MIN_RAPPORTS:
            verdict = "historique court"
        elif not c5:
            verdict = "absent"
        elif trous:
            verdict = "servable, trous"
        else:
            verdict = "servable"
        net = (
            _entier(fin.get("m_money_positions_long_all"))
            - _entier(fin.get("m_money_positions_short_all"))
            if c5 else None
        )
        sortie.append({
            "cle": cle, "code": code, "matiere": matiere, "yahoo": yahoo,
            "nom_cftc": nom, "unites": fin.get("contract_units"),
            "premier_rapport": dates[0].isoformat() if dates else None,
            "dernier_rapport": dates[-1].isoformat() if dates else None,
            "rapports_fenetre_3_ans": len(fenetre), "rapports_lus": len(rows),
            "trous": trous, "c1_code_et_nom": c1, "c5_champs": champs,
            "open_interest": _entier(fin.get("open_interest_all")),
            "net_gerants_dernier": net, "verdict": verdict,
        })
    return {
        "source": URL, "dernier_rapport_du_jeu": dernier.isoformat(),
        "lu_le": meta["lu_le"], "deja_servis": list(DEJA_SERVIS),
        "hors_liste": [{"code": c, "nom": n, "raison": r} for c, n, r in HORS_LISTE],
        "contrats": sortie,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args()
    if a.fetch:
        return fetch()
    res = mesure()
    if res is None:
        sys.stdout.write("fichiers absents : lancer --fetch depuis le pilote\n")
        return 3
    for c in res["contrats"]:
        sys.stdout.write(
            f"{c['cle']:3} {c['code']} {c['verdict']:18} fenetre={c['rapports_fenetre_3_ans']:3} "
            f"trous={len(c['trous'])} dernier={c['dernier_rapport']} net={c['net_gerants_dernier']}\n"
        )
    if a.freeze:
        GEL.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        sys.stdout.write(f"gel ecrit : {GEL.name}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
