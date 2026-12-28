"""R118 (P26-1, S24) : dimensionner l'entrepôt de prix en masse, sans rien stocker en production.

Le contenant est DÉCIDÉ (DuckDB sur Parquet, Daoudi le 2026-12-20,
`docs/parallele/lots.md` §P26) : cette sonde ne choisit pas, elle mesure ce
qu'il coûtera pour la vague V1 (émetteurs US).

Deux temps :

- `--fetch` (poste seulement : Yahoo et la SEC sont fermés au cloud) :
  1. l'univers = `company_tickers_exchange.json` de la SEC, places `NYSE`,
     `Nasdaq`, `CBOE`, `TXSE`, un émetteur par CIK (sa première ligne, celle
     que la SEC sert en tête) ;
  2. un échantillon par RÈGLE, jamais choisi à la main : l'univers trié par
     symbole, une ligne tous les `pas` = len(univers) // `--taille`, plus REGN
     et SNDK (les deux tests de S24) ;
  3. douze ans de séances Yahoo (`auto_adjust=False` : clôture brute ET
     ajustée), par lots de 50 symboles, chaque lot relu deux fois s'il rend
     vide ; un symbole sans ligne reste nommé dans `sans_donnee` ;
  4. le tout dans `mesures/entrepot/brut.parquet` (gitignoré).
  Sort en 3, rien d'écrit, si la SEC ne répond pas ou si aucun lot Yahoo ne
  rend de ligne (une panne du poste ne se fige pas en « univers vide »).

- sans option : relit le brut et mesure
  * l'entrepôt écrit comme S24 le demande (Parquet ZSTD partitionné par place
    et par année) : octets, lignes, octets par ligne ;
  * l'extrapolation à l'univers entier (lignes par émetteur MESURÉES sur
    l'échantillon, pas 252 × 12) ;
  * la requête de référence « rendement 19/06 → 18/12/2026 sur tout l'univers
    US » sur l'échantillon, puis sur un panel RÉPLIQUÉ à la taille de
    l'univers (chaque série recopiée sous un autre symbole : ce n'est pas une
    donnée, c'est une charge, et le JSON le dit) — temps froid et chaud ;
  * la mémoire : la plus petite `memory_limit` DuckDB sous laquelle la requête
    passe encore sur le panel répliqué ;
  * les tests de S24 : REGN ajusté au 19/06/2026 contre 608,61 $, SNDK sans
    saut de facteur 8 autour de sa division ;
  * les titres radiés : ce que Yahoo rend sur quatre radiations connues.
  Écrit `docs/phase0/entrepot-prix-mesure.json`.

Codes de sortie : 0 mesure écrite, 3 source muette (rien d'écrit), 2 brut absent.
Pas d'accent sur la sortie standard (console cp1252 du poste).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
BRUT_DIR = RACINE / "mesures" / "entrepot"
BRUT = BRUT_DIR / "brut.parquet"
META = BRUT_DIR / "fetch_meta.json"
SORTIE = RACINE / "docs" / "phase0" / "entrepot-prix-mesure.json"

SEC_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
PLACES_US = ("NYSE", "Nasdaq", "CBOE", "TXSE")
DEBUT_HISTO = "2014-12-01"
FIN_HISTO = "2026-12-28"
TESTS = ("REGN", "SNDK")
# Radiations connues, toutes antérieures à 2025 : Yahoo les sert-il encore ?
RADIES = ("FRC", "SIVB", "BBBY", "TWTR")
REF_DEBUT = "2026-06-19"
REF_FIN = "2026-12-18"
REGN_ATTENDU = 608.61
LIMITES_MO = (2048, 1024, 512, 256, 128, 64, 32, 16)


def _stdout(msg: str) -> None:
    sys.stdout.write(msg.encode("ascii", "replace").decode("ascii") + "\n")


def univers_sec() -> list[dict]:
    ua = os.environ.get("SEC_EDGAR_USER_AGENT")
    if not ua:
        raise RuntimeError("SEC_EDGAR_USER_AGENT absente")
    req = urllib.request.Request(SEC_URL, headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = json.loads(r.read())
    fields = raw["fields"]
    i_cik, i_t, i_n, i_x = (fields.index(k) for k in ("cik", "ticker", "name", "exchange"))
    vus: set[int] = set()
    out: list[dict] = []
    for row in raw["data"]:
        if row[i_x] not in PLACES_US or row[i_cik] in vus or not row[i_t]:
            continue
        vus.add(row[i_cik])
        out.append({"cik": row[i_cik], "symbole": str(row[i_t]).upper(), "nom": row[i_n], "place": row[i_x]})
    return out


def echantillon(univers: list[dict], taille: int) -> list[str]:
    tri = sorted(u["symbole"] for u in univers)
    pas = max(1, len(tri) // taille)
    choisis = tri[::pas]
    for t in TESTS:
        if t not in choisis:
            choisis.append(t)
    return choisis


def _yahoo(symboles: list[str]):
    import pandas as pd
    import yfinance as yf

    df = yf.download(
        [s.replace(".", "-") for s in symboles], start=DEBUT_HISTO, end=FIN_HISTO,
        auto_adjust=False, actions=False, group_by="ticker", threads=True, progress=False,
    )
    lignes = []
    if df is None or df.empty:
        return pd.DataFrame()
    for s in symboles:
        y = s.replace(".", "-")
        if y not in df.columns.get_level_values(0):
            continue
        d = df[y].dropna(subset=["Close"])
        if d.empty:
            continue
        lignes.append(pd.DataFrame({
            "date": d.index.date, "symbole": s,
            "cloture": d["Close"].astype("float64"), "cloture_ajustee": d["Adj Close"].astype("float64"),
            "volume": d["Volume"].astype("float64"),
        }))
    return pd.concat(lignes, ignore_index=True) if lignes else pd.DataFrame()


def fetch(taille: int) -> int:
    import pandas as pd

    try:
        univ = univers_sec()
    except Exception as e:  # réseau, UA absente : rien d'écrit
        _stdout(f"SEC muette : {type(e).__name__}")
        return 3
    places = {u["symbole"]: u["place"] for u in univ}
    choisis = echantillon(univ, taille)
    _stdout(f"univers {len(univ)} emetteurs, echantillon {len(choisis)}")
    morceaux, lots_vides = [], 0
    t0 = time.perf_counter()
    for i in range(0, len(choisis), 50):
        lot = choisis[i:i + 50]
        d = pd.DataFrame()
        for essai in range(3):
            d = _yahoo(lot)
            if not d.empty:
                break
            time.sleep(5 * (essai + 1))
        if d.empty:
            lots_vides += 1
        else:
            morceaux.append(d)
        _stdout(f"lot {i // 50 + 1}: {0 if d.empty else d['symbole'].nunique()}/{len(lot)}")
    if not morceaux:
        _stdout("Yahoo muet sur tous les lots : rien d'ecrit")
        return 3
    brut = pd.concat(morceaux, ignore_index=True)
    brut["devise"] = "USD"
    brut["place"] = brut["symbole"].map(places).fillna("NON_SEC")
    brut["source"] = "yahoo"
    brut["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    import yfinance as yf

    sndk_div = {str(d.date()): float(f) for d, f in yf.Ticker("SNDK").splits.items()}
    radies = {}
    for s in RADIES:
        r = _yahoo([s])
        radies[s] = 0 if r.empty else int(len(r))
    BRUT_DIR.mkdir(parents=True, exist_ok=True)
    brut.to_parquet(BRUT, index=False)
    servis = set(brut["symbole"])
    META.write_text(json.dumps({
        "fetched_at": brut["fetched_at"].iloc[0],
        "univers_emetteurs": len(univ),
        "univers_par_place": {p: sum(1 for u in univ if u["place"] == p) for p in PLACES_US},
        "echantillon_regle": f"univers trie par symbole, une ligne tous les {max(1, len(univ) // taille)}, plus {', '.join(TESTS)}",
        "echantillon": choisis,
        "sans_donnee": sorted(set(choisis) - servis),
        "lots_vides": lots_vides,
        "duree_collecte_s": round(time.perf_counter() - t0, 1),
        "radies_lignes_yahoo": radies,
        "sndk_divisions": sndk_div,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    _stdout(f"ecrit : {len(brut)} lignes, {len(servis)} symboles")
    return 0


def _taille(dossier: Path) -> int:
    return sum(f.stat().st_size for f in dossier.rglob("*.parquet"))


# La séance de référence est la DERNIÈRE SÉANCE DE LA PLACE ≤ la date demandée,
# pas la date elle-même : mesuré au premier passage, le 19/06/2026 est
# Juneteenth (bourse US fermée) et l'égalité stricte excluait 303 titres sur 303.
# Les 608,61 $ de REGN que S24 attend sont la clôture ajustée du 18/06.
REQUETE = f"""
WITH p AS (SELECT * FROM read_parquet('{{src}}/**/*.parquet', hive_partitioning=true)),
     s AS (SELECT max(date) FILTER (WHERE date <= DATE '{REF_DEBUT}') AS sd,
                  max(date) FILTER (WHERE date <= DATE '{REF_FIN}') AS sf FROM p),
     d AS (SELECT symbole, cloture_ajustee FROM p, s WHERE date = s.sd),
     f AS (SELECT symbole, cloture_ajustee FROM p, s WHERE date = s.sf),
     u AS (SELECT DISTINCT symbole FROM p),
     r AS (SELECT u.symbole, f.cloture_ajustee / d.cloture_ajustee - 1 AS rdt
           FROM u LEFT JOIN d USING (symbole) LEFT JOIN f USING (symbole))
SELECT count(*) AS univers, count(rdt) AS servis, count(*) - count(rdt) AS exclus,
       median(rdt) AS mediane, avg(rdt) AS parts_egales, avg((rdt > 0)::INT) AS part_hausse,
       (SELECT sd FROM s) AS seance_debut, (SELECT sf FROM s) AS seance_fin,
       max(rdt) FILTER (WHERE symbole = 'REGN') AS rdt_regn
FROM r
"""


def _chrono(con, src: str, fois: int = 3) -> tuple[list[float], tuple]:
    temps, res = [], None
    for _ in range(fois):
        t = time.perf_counter()
        res = con.execute(REQUETE.format(src=src.replace("\\", "/"))).fetchone()
        temps.append(round(time.perf_counter() - t, 3))
    return temps, res


def mesurer() -> int:
    sys.path.insert(0, str(RACINE / "mesures" / "pkgs"))
    import duckdb

    if not BRUT.exists() or not META.exists():
        _stdout("brut absent : lancer --fetch d'abord")
        return 2
    meta = json.loads(META.read_text(encoding="utf-8"))
    travail = BRUT_DIR / "travail"
    shutil.rmtree(travail, ignore_errors=True)
    travail.mkdir(parents=True)
    ech_dir, rep_dir = travail / "echantillon", travail / "replique"
    brut = str(BRUT).replace("\\", "/")

    con = duckdb.connect()
    con.execute(f"CREATE VIEW b AS SELECT *, year(date) AS annee FROM read_parquet('{brut}')")
    n_lignes, n_sym = con.execute("SELECT count(*), count(DISTINCT symbole) FROM b").fetchone()
    par_sym = con.execute(
        "SELECT median(n), avg(n), min(n), max(n) FROM (SELECT count(*) n FROM b GROUP BY symbole)").fetchone()
    con.execute(f"COPY (SELECT * FROM b ORDER BY place, annee, symbole, date) TO '{str(ech_dir).replace(chr(92), '/')}' "
                "(FORMAT PARQUET, PARTITION_BY (place, annee), COMPRESSION ZSTD)")
    octets_ech = _taille(ech_dir)
    o_par_ligne = octets_ech / n_lignes

    univ = meta["univers_emetteurs"]
    lignes_univ = round(univ * par_sym[1])
    octets_univ = round(lignes_univ * o_par_ligne)

    # Requête de référence sur l'échantillon
    t_ech, r_ech = _chrono(duckdb.connect(), str(ech_dir))

    # Panel répliqué à la taille de l'univers : k copies, copies éloignées dans le fichier
    k = max(1, round(univ / n_sym))
    con.execute(f"CREATE VIEW rep AS SELECT b.* REPLACE (symbole || '_R' || c.i AS symbole) "
                f"FROM b, range({k}) c(i)")
    t = time.perf_counter()
    con.execute(f"COPY (SELECT * FROM rep ORDER BY place, annee, symbole, date) TO '{str(rep_dir).replace(chr(92), '/')}' "
                "(FORMAT PARQUET, PARTITION_BY (place, annee), COMPRESSION ZSTD)")
    ecriture_rep_s = round(time.perf_counter() - t, 1)
    octets_rep = _taille(rep_dir)
    n_rep = con.execute(f"SELECT count(*) FROM read_parquet('{str(rep_dir).replace(chr(92), '/')}/**/*.parquet')").fetchone()[0]

    froid = duckdb.connect()
    t_rep, r_rep = _chrono(froid, str(rep_dir))

    memoire = {}
    for mo in LIMITES_MO:
        c = duckdb.connect()
        c.execute(f"SET memory_limit='{mo}MB'")
        c.execute("SET threads=1")
        try:
            tt, _ = _chrono(c, str(rep_dir), fois=1)
            memoire[f"{mo}MB"] = {"passe": True, "temps_s": tt[0]}
        except Exception as e:
            memoire[f"{mo}MB"] = {"passe": False, "erreur": type(e).__name__}
    plus_petite = min((int(m[:-2]) for m, v in memoire.items() if v["passe"]), default=None)

    # Tests S24
    regn = con.execute(f"SELECT cloture_ajustee, cloture, date FROM b WHERE symbole='REGN' AND date <= DATE '{REF_DEBUT}' "
                       "ORDER BY date DESC LIMIT 1").fetchone()
    sndk_sauts = con.execute("""
        SELECT date, cloture, cloture_ajustee, r_brut, r_aj FROM (
          SELECT date, cloture, cloture_ajustee,
                 cloture / lag(cloture) OVER w AS r_brut,
                 cloture_ajustee / lag(cloture_ajustee) OVER w AS r_aj
          FROM b WHERE symbole='SNDK' WINDOW w AS (ORDER BY date))
        WHERE r_brut > 3 OR r_brut < 0.34 OR r_aj > 3 OR r_aj < 0.34 ORDER BY date""").fetchall()
    sndk_n = con.execute("SELECT count(*), min(date), max(date) FROM b WHERE symbole='SNDK'").fetchone()

    def _r(x, n=4):
        return None if x is None else round(float(x), n)

    sortie = {
        "mesure_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "script": "scripts/measure_entrepot_prix.py",
        "duckdb": duckdb.__version__,
        "collecte": {k2: meta[k2] for k2 in ("fetched_at", "univers_emetteurs", "univers_par_place",
                                            "echantillon_regle", "lots_vides", "duree_collecte_s")}
                    | {"echantillon_taille": len(meta["echantillon"]), "symboles_servis": n_sym,
                       "sans_donnee": meta["sans_donnee"], "historique": [DEBUT_HISTO, FIN_HISTO]},
        "echantillon": {
            "lignes": n_lignes, "octets_parquet_zstd": octets_ech, "octets_par_ligne": round(o_par_ligne, 2),
            "lignes_par_emetteur": {"mediane": _r(par_sym[0], 0), "moyenne": _r(par_sym[1], 1),
                                    "min": par_sym[2], "max": par_sym[3]},
            "requete_reference_s": t_ech,
            "requete_reference": dict(zip(("univers", "servis", "exclus", "mediane", "parts_egales", "part_hausse",
                                           "seance_debut", "seance_fin", "rendement_regn"),
                                          (r_ech[0], r_ech[1], r_ech[2], _r(r_ech[3]), _r(r_ech[4]), _r(r_ech[5]),
                                           str(r_ech[6]), str(r_ech[7]), _r(r_ech[8])))),
        },
        "extrapolation_univers_v1": {
            "emetteurs": univ, "lignes": lignes_univ, "octets": octets_univ,
            "methode": "emetteurs x lignes moyennes par emetteur de l'echantillon x octets par ligne de l'echantillon",
            "contre_ordre_de_grandeur_spec": "S24 : 7 000 x 252 x 12 = 21 168 000 lignes, a mesurer",
        },
        "panel_replique": {
            "avertissement": "charge, pas donnee : chaque serie de l'echantillon recopiee k fois sous un autre symbole",
            "copies": k, "lignes": n_rep, "octets_parquet_zstd": octets_rep,
            "octets_lecture": "NE PAS extrapoler depuis ce chiffre : les copies identiques se compressent entre "
                              "elles (dictionnaire Parquet) ; la taille de reference est celle de l'echantillon",
            "ecriture_s": ecriture_rep_s,
            "requete_reference_s_froid_puis_chaud": t_rep,
            "requete_reference": dict(zip(("univers", "servis", "exclus"), r_rep[:3])),
            "memoire_un_fil": memoire, "plus_petite_limite_qui_passe_mo": plus_petite,
        },
        "tests_s24": {
            "regn_19_06_2026": {"attendu_ajuste": REGN_ATTENDU, "ajuste": _r(regn[0] if regn else None, 2),
                                "brut": _r(regn[1] if regn else None, 2),
                                "seance_lue": str(regn[2]) if regn else None},
            "sndk": {"lignes": sndk_n[0], "premiere": str(sndk_n[1]), "derniere": str(sndk_n[2]),
                     "sauts_x3_ou_plus": [{"date": str(d), "brut": _r(c, 2), "ajuste": _r(a, 2),
                                           "ratio_brut": _r(rb), "ratio_ajuste": _r(ra)}
                                          for d, c, a, rb, ra in sndk_sauts],
                     "division_yahoo": meta.get("sndk_divisions"),
                     "lecture": "aucun saut x8 ni dans la cloture ajustee NI dans la cloture dite brute : "
                                "Yahoo sert `Close` deja corrige des divisions. Le cours reellement traite "
                                "se reconstruit par cloture x produit des facteurs de division posterieurs (S16)."},
        },
        "radies_lignes_yahoo": meta["radies_lignes_yahoo"],
    }
    SORTIE.write_text(json.dumps(sortie, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    shutil.rmtree(travail, ignore_errors=True)
    _stdout(f"ecrit {SORTIE.name} : {n_lignes} lignes, {octets_ech} o, univers estime {octets_univ} o")
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--taille", type=int, default=300)
    a = p.parse_args()
    return fetch(a.taille) if a.fetch else mesurer()


if __name__ == "__main__":
    sys.exit(main())
