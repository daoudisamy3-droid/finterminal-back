"""Phase 0 — R62-0 : le classement Fama-French se dérive-t-il du SIC déjà stocké ?

Protocole : `docs/phase0/sic-fama-french.md`, poussé avant toute lecture de la
source. Lit les fichiers de définition des industries publiés par la
bibliothèque de Kenneth R. French, les parse, puis mesure C2 à C7 contre la
table `discovery_metrics` de la base servie — en LECTURE SEULE.

    python -m scripts.measure_sic_fama_french           # relit le gel
    python -m scripts.measure_sic_fama_french --fetch   # relit la source

`--fetch` télécharge les deux définitions, les parse et écrit
`docs/phase0/sic-fama-french-gel.json` (empreinte, date de lecture, lignes
brutes). Le calcul ne lit QUE le gel : la mesure se rejoue sans réseau.
Sortie : `docs/phase0/sic-fama-french.json`.

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit),
4 base injoignable (le gel est écrit, les critères de base restent `null`).

Aucune écriture en base, aucun DDL, aucun `refresh_*` : seuls des `SELECT`.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import time
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FROZEN = ROOT / "docs" / "phase0" / "sic-fama-french-gel.json"
OUT = ROOT / "docs" / "phase0" / "sic-fama-french.json"

BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp"
DEFINITIONS = {"ff12": "Siccodes12.zip", "ff48": "Siccodes48.zip"}
# La bibliothèque ne documente aucune limite de débit : une requête par
# fichier, espacées, et jamais de rafale. Client nommé sans donnée personnelle.
USER_AGENT = "FinTerminal/1.0 (measurement script; contact via repository)"
PAUSE_SECONDS = 2.0

# L'industrie fourre-tout des deux découpages porte le code court « Other »
# (FF12 : « Other » ; FF48 : « Almost Nothing »). Elle est EXCLUE du numérateur
# de C3 : la compter rendrait 100 % de couverture quel que soit le fichier.
CATCHALL_CODES = frozenset({"Other"})

# Division D du manuel SIC 1987 — la plus large des dix, celle que C4 regarde.
DIVISION_D = (2000, 3999)

SEUILS = {
    "C2_lignes_ignorees": 0,
    "C3_couverture_min_pct": 95.0,
    "C4_industries_peuplees_division_D_min": 5,
    "C5_duree_max_s": 0.30,
    "C7_octets_par_ligne_max": 80,
    "C7_facettes_max_octets": 4096,
}

EN_TETE = re.compile(r"^\s*(\d{1,2})\s+(\S+)\s*(.*)$")
PLAGE = re.compile(r"^\s*(\d{4})-(\d{4})(?:\s+(.*))?$")


# --------------------------------------------------------------- lecture source
def _lire(nom: str) -> tuple[str, str]:
    """Rend (texte du .txt contenu dans le zip, empreinte sha256 du zip)."""
    url = f"{BASE}/{nom}"
    requete = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(requete, timeout=60) as reponse:
        if reponse.status != 200:
            raise RuntimeError(f"{nom} : HTTP {reponse.status}")
        brut = reponse.read()
    empreinte = hashlib.sha256(brut).hexdigest()
    with zipfile.ZipFile(io.BytesIO(brut)) as archive:
        noms = [n for n in archive.namelist() if n.lower().endswith(".txt")]
        if len(noms) != 1:
            raise RuntimeError(f"{nom} : {len(noms)} fichier(s) .txt, un seul attendu")
        texte = archive.read(noms[0]).decode("latin-1")
    return texte, empreinte


def geler() -> dict[str, Any]:
    gel: dict[str, Any] = {
        "lu_le": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "base": BASE,
        "fichiers": {},
    }
    for cle, nom in DEFINITIONS.items():
        texte, empreinte = _lire(nom)
        gel["fichiers"][cle] = {
            "nom": nom,
            "url": f"{BASE}/{nom}",
            "sha256_zip": empreinte,
            "octets_txt": len(texte.encode("utf-8")),
            "lignes": texte.splitlines(),
        }
        time.sleep(PAUSE_SECONDS)
    FROZEN.write_text(json.dumps(gel, ensure_ascii=False, indent=1), encoding="utf-8")
    return gel


# ------------------------------------------------------------------- parsing C2
def parser(lignes: list[str]) -> dict[str, Any]:
    """Range chaque ligne dans une forme connue. Aucune ligne n'est ignorée.

    Trois formes, et rien d'autre : en-tête d'industrie (`48 Other  Almost
    Nothing`), plage de codes (`0100-0199 Agric production - crops`), ligne
    vide. Tout le reste est compté dans `ignorees` et NOMMÉ — c'est ce que C2
    mesure.
    """
    industries: list[dict[str, Any]] = []
    courante: dict[str, Any] | None = None
    vides = 0
    ignorees: list[str] = []
    for ligne in lignes:
        if not ligne.strip():
            vides += 1
            continue
        plage = PLAGE.match(ligne)
        if plage and courante is not None:
            debut, fin = int(plage.group(1)), int(plage.group(2))
            courante["plages"].append(
                {"debut": debut, "fin": fin, "libelle": (plage.group(3) or "").strip()}
            )
            continue
        entete = EN_TETE.match(ligne)
        # Une plage lue AVANT toute industrie n'est pas un en-tête : elle est
        # ignorée et nommée, plutôt que rattachée à une industrie inventée.
        if entete and not plage:
            courante = {
                "numero": int(entete.group(1)),
                "code": entete.group(2),
                "libelle": (entete.group(3) or "").strip(),
                "plages": [],
            }
            industries.append(courante)
            continue
        ignorees.append(ligne.rstrip())
    return {"industries": industries, "lignes_vides": vides, "ignorees": ignorees}


def indexer(industries: list[dict[str, Any]]) -> list[tuple[int, int, str, str, int]]:
    """Plages à plat : (début, fin, code, libellé, numéro), ordre du fichier."""
    plat: list[tuple[int, int, str, str, int]] = []
    for industrie in industries:
        for plage in industrie["plages"]:
            plat.append(
                (plage["debut"], plage["fin"], industrie["code"],
                 industrie["libelle"], industrie["numero"])
            )
    return plat


def industrie_de(code: int, plat: list[tuple[int, int, str, str, int]]) -> str | None:
    """Code court de l'industrie, ou `None` — jamais l'industrie voisine."""
    for debut, fin, court, _libelle, _numero in plat:
        if debut <= code <= fin:
            return court
    return None


# ----------------------------------------------------------------- base, en SELECT
#
# Le dépôt n'embarque que le pilote ASYNC (`asyncpg`) : on passe donc par
# l'engine de `app.db.database`, comme les scripts `refresh_*`, et jamais par un
# `create_engine` synchrone qui exigerait psycopg. LECTURE SEULE : trois
# `SELECT`, aucun DDL, aucune écriture.
def compter_univers() -> dict[str, Any] | None:
    """`{code SIC: nombre de lignes}` + comptes nuls. `None` si base absente."""
    try:
        import asyncio

        from sqlalchemy import text

        # `load_dotenv()` vit dans `app.config` et `app.db.database` lit
        # `os.getenv` AU CHARGEMENT : sans cet import d'abord, DATABASE_URL du
        # `.env` n'est pas vue et l'engine reste `None`.
        from app import config as _config  # noqa: F401
        from app.db.database import engine
    except Exception as erreur:  # pragma: no cover - dépend de l'environnement
        print(f"base : import impossible ({erreur})", file=sys.stderr)
        return None
    if engine is None:
        print("base : DATABASE_URL absente", file=sys.stderr)
        return None

    async def lire() -> dict[str, Any]:
        async with engine.connect() as connexion:
            lignes = (await connexion.execute(
                text("SELECT sic, COUNT(*) AS n FROM discovery_metrics "
                     "WHERE sic IS NOT NULL GROUP BY sic")
            )).all()
            sans_sic = (await connexion.execute(
                text("SELECT COUNT(*) FROM discovery_metrics WHERE sic IS NULL")
            )).scalar_one()
            total = (await connexion.execute(
                text("SELECT COUNT(*) FROM discovery_metrics")
            )).scalar_one()
        await engine.dispose()
        return {
            "par_code": {int(code): int(n) for code, n in lignes},
            "lignes_sans_sic": int(sans_sic),
            "lignes_total": int(total),
        }

    try:
        return asyncio.run(lire())
    except Exception as erreur:  # pragma: no cover
        print(f"base injoignable : {erreur}", file=sys.stderr)
        return None


def mesurer_requete(codes: list[int]) -> dict[str, Any] | None:
    """C5 : durée d'un `SELECT` filtré sur la colonne `sic` déjà indexée."""
    try:
        import asyncio

        from sqlalchemy import text

        # `load_dotenv()` vit dans `app.config` et `app.db.database` lit
        # `os.getenv` AU CHARGEMENT : sans cet import d'abord, DATABASE_URL du
        # `.env` n'est pas vue et l'engine reste `None`.
        from app import config as _config  # noqa: F401
        from app.db.database import engine
    except Exception:  # pragma: no cover
        return None
    if engine is None or not codes:
        return None
    requete = "SELECT COUNT(*) FROM discovery_metrics WHERE sic = ANY(:codes)"

    async def lire() -> dict[str, Any]:
        async with engine.connect() as connexion:
            await connexion.execute(text(requete), {"codes": codes})  # chauffe
            depart = time.perf_counter()
            compte = (await connexion.execute(
                text(requete), {"codes": codes}
            )).scalar_one()
            duree = time.perf_counter() - depart
        await engine.dispose()
        return {
            "requete": requete,
            "codes_dans_le_filtre": len(codes),
            "lignes": int(compte),
            "duree_s": round(duree, 4),
        }

    try:
        return asyncio.run(lire())
    except Exception as erreur:  # pragma: no cover
        return {"erreur": str(erreur)[:200]}


# ------------------------------------------------------------------------ mesure
def mesurer(gel: dict[str, Any]) -> dict[str, Any]:
    resultat: dict[str, Any] = {
        "protocole": "docs/phase0/sic-fama-french.md",
        "mesure_le": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "definition_lue_le": gel.get("lu_le"),
        "seuils": SEUILS,
        "decoupages": {},
        "criteres": {},
    }
    analyses: dict[str, dict[str, Any]] = {}
    for cle, bloc in gel["fichiers"].items():
        analyse = parser(bloc["lignes"])
        plat = indexer(analyse["industries"])
        codes_distincts = sum(fin - debut + 1 for debut, fin, *_ in plat)
        analyses[cle] = {"analyse": analyse, "plat": plat}
        resultat["decoupages"][cle] = {
            "fichier": bloc["nom"],
            "url": bloc["url"],
            "sha256_zip": bloc["sha256_zip"],
            "industries": len(analyse["industries"]),
            "plages": len(plat),
            "codes_sic_couverts": codes_distincts,
            "lignes_vides": analyse["lignes_vides"],
            "lignes_ignorees": len(analyse["ignorees"]),
            "exemples_ignorees": analyse["ignorees"][:5],
            "fourre_tout": [
                i["numero"] for i in analyse["industries"] if i["code"] in CATCHALL_CODES
            ],
        }

    # C2 — aucune ligne ignorée, sur les deux fichiers
    ignorees = sum(len(a["analyse"]["ignorees"]) for a in analyses.values())
    resultat["criteres"]["C2"] = {
        "mesure": ignorees,
        "seuil": SEUILS["C2_lignes_ignorees"],
        "verdict": "pass" if ignorees == SEUILS["C2_lignes_ignorees"] else "fail",
    }

    univers = compter_univers()
    if univers is None:
        for c in ("C3", "C4", "C5", "C6", "C7"):
            resultat["criteres"][c] = {"mesure": None, "verdict": "non_mesure",
                                       "raison": "base injoignable"}
        return resultat
    resultat["univers"] = {
        "lignes_total": univers["lignes_total"],
        "lignes_sans_sic": univers["lignes_sans_sic"],
        "codes_sic_distincts": len(univers["par_code"]),
        "lignes_avec_sic": sum(univers["par_code"].values()),
    }

    # C3 et C6 — couverture par découpage, fourre-tout exclu du numérateur
    couvertures: dict[str, Any] = {}
    for cle, bloc in analyses.items():
        plat = bloc["plat"]
        nommees = Counter()
        fourre_tout = 0
        non_classees = Counter()
        for code, n in univers["par_code"].items():
            court = industrie_de(code, plat)
            if court is None:
                non_classees[code] += n
            elif court in CATCHALL_CODES:
                fourre_tout += n
            else:
                nommees[court] += n
        avec_sic = sum(univers["par_code"].values()) or 1
        couvertures[cle] = {
            "lignes_industrie_nommee": sum(nommees.values()),
            "lignes_fourre_tout": fourre_tout,
            "lignes_non_classees": sum(non_classees.values()),
            "couverture_nommee_pct": round(sum(nommees.values()) / avec_sic * 100, 2),
            "industries_peuplees": len(nommees),
            "codes_non_classes": dict(sorted(non_classees.items())),
        }
    resultat["couverture"] = couvertures
    meilleur = max(couvertures, key=lambda k: couvertures[k]["couverture_nommee_pct"])
    resultat["criteres"]["C3"] = {
        "mesure": couvertures[meilleur]["couverture_nommee_pct"],
        "decoupage": meilleur,
        "seuil": SEUILS["C3_couverture_min_pct"],
        "verdict": "pass" if couvertures[meilleur]["couverture_nommee_pct"]
        >= SEUILS["C3_couverture_min_pct"] else "fail",
    }
    resultat["criteres"]["C6"] = {
        "mesure": {k: {"industries_peuplees": v["industries_peuplees"],
                       "part_fourre_tout_pct": round(
                           v["lignes_fourre_tout"] / (sum(univers["par_code"].values()) or 1) * 100, 2)}
                   for k, v in couvertures.items()},
        "verdict": "mesure",
    }

    # C4 — la division D se découpe-t-elle vraiment ?
    plat48 = analyses.get("ff48", {}).get("plat") or []
    peuplees_d = Counter()
    for code, n in univers["par_code"].items():
        if DIVISION_D[0] <= code <= DIVISION_D[1]:
            court = industrie_de(code, plat48)
            if court is not None and court not in CATCHALL_CODES:
                peuplees_d[court] += n
    resultat["criteres"]["C4"] = {
        "mesure": len(peuplees_d),
        "division": "D (SIC 2000-3999)",
        "lignes_division": sum(
            n for code, n in univers["par_code"].items()
            if DIVISION_D[0] <= code <= DIVISION_D[1]
        ),
        "industries": dict(peuplees_d.most_common()),
        "seuil": SEUILS["C4_industries_peuplees_division_D_min"],
        "verdict": "pass" if len(peuplees_d)
        >= SEUILS["C4_industries_peuplees_division_D_min"] else "fail",
    }

    # C5 — filtrable sans colonne neuve : la plus grosse industrie FF48
    if plat48 and peuplees_d:
        # Le pire cas d'un filtre `IN` n'est pas l'industrie la plus large de la
        # DÉFINITION, c'est celle qui porte le plus de codes RÉELLEMENT présents
        # dans l'univers : c'est elle qui fabrique la plus longue liste.
        presents_par_industrie: Counter = Counter()
        for code in univers["par_code"]:
            court = industrie_de(code, plat48)
            if court is not None and court not in CATCHALL_CODES:
                presents_par_industrie[court] += 1
        plus_grosse = presents_par_industrie.most_common(1)[0][0]
        codes = sorted(
            code for code in univers["par_code"]
            if industrie_de(code, plat48) == plus_grosse
        )
        plages = [(d, f) for d, f, c, *_ in plat48 if c == plus_grosse]
        requete = mesurer_requete(codes)
        duree = (requete or {}).get("duree_s")
        resultat["criteres"]["C5"] = {
            "industrie": plus_grosse,
            "choisie_sur": "le plus de codes SIC presents dans l univers",
            "codes_presents_par_industrie_top5": presents_par_industrie.most_common(5),
            "plages_dans_la_definition": len(plages),
            "codes_presents_dans_l_univers": len(codes),
            "requete": requete,
            "seuil_s": SEUILS["C5_duree_max_s"],
            "verdict": "pass" if duree is not None and duree <= SEUILS["C5_duree_max_s"]
            else ("fail" if duree is not None else "non_mesure"),
        }

    # C7 — poids servi
    for cle, bloc in analyses.items():
        nommees = [i for i in bloc["analyse"]["industries"] if i["code"] not in CATCHALL_CODES]
        facettes = json.dumps(
            [{"code": i["code"], "label": i["libelle"], "count": 0} for i in nommees],
            ensure_ascii=False, separators=(",", ":"),
        )
        plus_long = max((i for i in nommees), key=lambda i: len(i["code"]) + len(i["libelle"]),
                        default=None)
        par_ligne = json.dumps(
            {"ff_industry": plus_long["code"] if plus_long else "",
             "ff_industry_label": plus_long["libelle"] if plus_long else ""},
            ensure_ascii=False, separators=(",", ":"),
        )
        code_seul = json.dumps(
            {"ff_industry": plus_long["code"] if plus_long else "",
             "ff_industry_number": plus_long["numero"] if plus_long else 0},
            ensure_ascii=False, separators=(",", ":"),
        )
        resultat.setdefault("poids", {})[cle] = {
            "octets_par_ligne_pire_cas": len(par_ligne.encode("utf-8")),
            "octets_par_ligne_code_seul": len(code_seul.encode("utf-8")),
            "libelle_le_plus_long": plus_long["libelle"] if plus_long else None,
            "octets_facettes": len(facettes.encode("utf-8")),
        }
    pire_ligne = max(v["octets_par_ligne_pire_cas"] for v in resultat["poids"].values())
    pire_facettes = max(v["octets_facettes"] for v in resultat["poids"].values())
    pire_code_seul = max(v["octets_par_ligne_code_seul"] for v in resultat["poids"].values())
    resultat["criteres"]["C7"] = {
        "mesure": pire_ligne,
        "octets_par_ligne_code_seul_pire_cas": pire_code_seul,
        "octets_par_ligne_pire_cas": pire_ligne,
        "octets_facettes_pire_cas": pire_facettes,
        "seuils": {"par_ligne": SEUILS["C7_octets_par_ligne_max"],
                   "facettes": SEUILS["C7_facettes_max_octets"]},
        "verdict": "pass" if pire_ligne <= SEUILS["C7_octets_par_ligne_max"]
        and pire_facettes <= SEUILS["C7_facettes_max_octets"] else "fail",
    }
    return resultat


def main() -> int:
    fetch = "--fetch" in sys.argv[1:]
    if fetch:
        try:
            gel = geler()
        except Exception as erreur:
            print(f"source muette : {erreur}", file=sys.stderr)
            return 3
    else:
        if not FROZEN.exists():
            print(f"gel absent : {FROZEN} — relancer avec --fetch", file=sys.stderr)
            return 3
        gel = json.loads(FROZEN.read_text(encoding="utf-8"))
    resultat = mesurer(gel)
    OUT.write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
    for nom, bloc in resultat["criteres"].items():
        print(f"{nom} : {bloc.get('verdict')} — {bloc.get('mesure')}")
    print(f"écrit : {OUT.relative_to(ROOT)}")
    non_mesures = [n for n, b in resultat["criteres"].items() if b.get("verdict") == "non_mesure"]
    return 4 if non_mesures else 0


if __name__ == "__main__":
    raise SystemExit(main())
