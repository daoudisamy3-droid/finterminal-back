"""R149-5b / P25-5b — réserves de charbon des États (EIA, fichier complet `INTL`).

    python -m scripts.measure_r149_5b_charbon_eia

R149 a lu le fichier complet de l'EIA (`etats-budget-dette.md`, §5 et §6) :
une seule famille de réserves, le charbon (`INTL.7-6-…`, 230 entités), et des
valeurs RECONDUITES d'année en année (médiane de la dernière valeur distincte :
2014). Cette sonde relit ce qu'il faut pour servir ces réserves dans un job
sans rien écrire de mémoire :

- la réponse du serveur telle qu'un job la recevra (httpx, en-tête du dépôt),
  sa taille, et la date que l'EIA donne au fichier dans son manifeste ;
- la forme d'une ligne de réserve (champs, unité, `last_updated`, codes
  d'entité : pays ISO3 ou agrégats) ;
- les marqueurs non numériques (`NA`, `--`…) et les zéros, séparés ;
- l'année où la valeur a cessé de bouger, pays par pays, recoupée avec le
  relevé de R149 ;
- la licence, lue sur la page de l'EIA qui la publie.

Critères fixés d'avance (poussés avec ce script, avant la mesure) :

- C1 licence : une page de l'EIA lue ce jour dit que ses données sont
  réutilisables librement ; la phrase est recopiée dans le gel avec l'URL.
  Page illisible : C1 « non lu », le lot ne se code pas ;
- C2 couverture : au moins 30 pays du panel de R149 sur 40 avec AU MOINS UNE
  valeur numérique (la récence n'est pas une condition : elle est servie) ;
- C3 forme : UNE seule unité sur toutes les séries de réserves de charbon, et
  un `last_updated` sur chacune ; sinon le lecteur ne peut pas les empiler ;
- C4 reproductibilité : l'année « constante depuis » recalculée ici égale
  celle du relevé de R149 (`charbon_constant_depuis`) pour au moins 38 pays
  sur 40 ; un écart se nomme pays par pays ;
- C5 zéro et absence : un marqueur non numérique n'est JAMAIS une valeur ; un
  `0` en est une (« aucune réserve publiée », pas « inconnu »). Compter les
  deux, séparément ; aucun seuil, la règle de lecture en découle ;
- C6 réseau : le fichier arrive en `200` par httpx avec l'en-tête du dépôt, et
  pèse moins de 50 Mo. Un refus (le `403` d'Akamai vu par `curl` à R149) fait
  sortir en 3 sans rien écrire.

Règle servie, fixée d'avance elle aussi : `unchanged_since` = la première
année de la dernière suite de valeurs identiques (les années sans valeur
numérique sont sautées, pas comptées comme un changement), et
`repeated_years` = dernière année − `unchanged_since`.

Gel : `docs/phase0/etats-charbon-eia.json`. Codes de sortie : 0 écrit ;
3 la source n'a pas répondu, rien n'est écrit.
"""

from __future__ import annotations

import io
import json
import re
import statistics
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

RACINE = Path(__file__).resolve().parents[1]
GEL = RACINE / "docs" / "phase0" / "etats-charbon-eia.json"
PANEL_GEL = RACINE / "docs" / "phase0" / "etats-budget-dette.json"
AGENT = "FinTerminal/1.0 (measurement probe)"
BULK = "https://www.eia.gov/opendata/bulk/INTL.zip"
MANIFESTE = "https://www.eia.gov/opendata/bulk/manifest.txt"
LICENCE = "https://www.eia.gov/about/copyrights_reuse.php"
PLAFOND = 50 * 1024 * 1024
SEUIL_PAYS = 30
SEUIL_REPRO = 38
# Une ligne de réserve de charbon : `INTL.7-6-<entité>-<unité>.A`.
SERIE = re.compile(r"^INTL\.7-6-([A-Z0-9]+)-([A-Z]+)\.A$")


def _panel() -> list[str]:
    gel = json.loads(PANEL_GEL.read_text(encoding="utf-8"))
    return [p["iso3"] if isinstance(p, dict) else p for p in gel["panel"]["pays"]]


def _r149_constant_depuis() -> dict[str, int]:
    gel = json.loads(PANEL_GEL.read_text(encoding="utf-8"))
    return gel["reserves_prouvees"]["charbon_constant_depuis"]


def unchanged_since(values: dict[int, float]) -> int | None:
    """Première année de la dernière suite de valeurs identiques."""
    years = sorted(values)
    if not years:
        return None
    last = values[years[-1]]
    since = years[-1]
    for y in reversed(years[:-1]):
        if values[y] != last:
            break
        since = y
    return since


def lire(texte: io.TextIOBase) -> dict[str, Any]:
    """Les séries de réserves de charbon du fichier, telles que publiées."""
    series: dict[str, Any] = {}
    champs: set[str] = set()
    for ligne in texte:
        if '"INTL.7-6-' not in ligne:
            continue
        d = json.loads(ligne)
        m = SERIE.match(d.get("series_id", ""))
        if not m:
            continue
        champs.update(d)
        valeurs: dict[int, float] = {}
        marqueurs: dict[str, int] = {}
        for periode, valeur in d.get("data") or []:
            if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
                valeurs[int(str(periode)[:4])] = float(valeur)
            else:
                marqueurs[str(valeur)] = marqueurs.get(str(valeur), 0) + 1
        series[m.group(1)] = {
            "series_id": d["series_id"],
            "unite_code": m.group(2),
            "name": d.get("name"),
            "units": d.get("units"),
            "last_updated": d.get("last_updated"),
            "geography": d.get("geography"),
            "copyright": d.get("copyright"),
            "source": d.get("source"),
            "valeurs": valeurs,
            "marqueurs": marqueurs,
        }
    return {"champs": sorted(champs), "series": series}


def main() -> int:
    panel = _panel()
    r149 = _r149_constant_depuis()
    lu_le = datetime.now(timezone.utc)
    try:
        with httpx.Client(headers={"User-Agent": AGENT}, timeout=180.0, follow_redirects=True) as client:
            manifeste = client.get(MANIFESTE)
            licence = client.get(LICENCE)
            t0 = time.monotonic()
            r = client.get(BULK)
            duree = round(time.monotonic() - t0, 1)
    except httpx.HTTPError as exc:
        sys.stdout.write(f"source muette : {type(exc).__name__}\n")
        return 3
    if r.status_code != 200:
        sys.stdout.write(f"fichier refuse : HTTP {r.status_code} ({r.headers.get('server')})\n")
        return 3
    if len(r.content) > PLAFOND:
        sys.stdout.write(f"fichier au-dela du plafond : {len(r.content)} octets\n")
        return 3

    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        nom = z.namelist()[0]
        with z.open(nom) as brut:
            lu = lire(io.TextIOWrapper(brut, encoding="utf-8"))
    series = lu["series"]

    # Manifeste : l'entrée du jeu INTL (JSON), sa date et son URL.
    intl_manifeste = None
    if manifeste.status_code == 200:
        try:
            ds = manifeste.json().get("dataset", {})
            intl_manifeste = ds.get("INTL")
        except ValueError:
            intl_manifeste = {"illisible": manifeste.text[:200]}

    # C1 : la phrase de licence, recopiée.
    phrases = []
    if licence.status_code == 200:
        texte = re.sub(r"<[^>]+>", " ", licence.text)
        texte = re.sub(r"\s+", " ", texte)
        phrases = [p.strip() for p in re.split(r"(?<=[.])\s", texte) if "public domain" in p.lower()][:3]

    pays = {code: s for code, s in series.items() if len(code) == 3}
    autres = sorted(code for code in series if len(code) != 3)
    unites = sorted({(s["unite_code"], s["units"]) for s in series.values()}, key=str)
    sans_maj = sorted(code for code, s in series.items() if not s["last_updated"])
    marqueurs: dict[str, int] = {}
    for s in series.values():
        for k, n in s["marqueurs"].items():
            marqueurs[k] = marqueurs.get(k, 0) + n

    par_pays = {}
    for p in panel:
        s = pays.get(p)
        if s is None or not s["valeurs"]:
            par_pays[p] = None
            continue
        v = s["valeurs"]
        since = unchanged_since(v)
        last = max(v)
        par_pays[p] = {
            "premiere_annee": min(v),
            "derniere_annee": last,
            "derniere_valeur": v[last],
            "unchanged_since": since,
            "repeated_years": last - since,
            "last_updated": s["last_updated"],
            "marqueurs": s["marqueurs"],
        }
    avec_valeur = [p for p, x in par_pays.items() if x]
    zeros = sorted(p for p, x in par_pays.items() if x and x["derniere_valeur"] == 0)
    zeros_tous = sorted(c for c, s in series.items() if s["valeurs"] and s["valeurs"][max(s["valeurs"])] == 0)
    ecarts = {p: {"ici": x["unchanged_since"], "r149": r149.get(p)} for p, x in par_pays.items()
              if x and x["unchanged_since"] != r149.get(p)}
    depuis = [x["unchanged_since"] for x in par_pays.values() if x]
    depuis_non_nuls = [x["unchanged_since"] for p, x in par_pays.items() if x and p not in zeros]

    criteres = {
        "C1_licence": "rempli" if phrases else "non lu",
        "C2_couverture": f"{len(avec_valeur)}/40 : " + ("rempli" if len(avec_valeur) >= SEUIL_PAYS else "non rempli"),
        "C3_forme": (f"{len(unites)} unite(s), {len(sans_maj)} serie(s) sans last_updated : "
                     + ("rempli" if len(unites) == 1 and not sans_maj else "non rempli")),
        "C4_reproductibilite": (f"{40 - len(ecarts)}/40 identiques a R149 : "
                                + ("rempli" if 40 - len(ecarts) >= SEUIL_REPRO else "non rempli")),
        "C5_zero_absence": f"{len(zeros)} pays du panel a 0 en derniere valeur ; marqueurs {marqueurs}",
        "C6_reseau": f"HTTP {r.status_code}, {len(r.content)} octets en {duree} s : rempli",
    }
    gel = {
        "lu_le": lu_le.isoformat(timespec="seconds"),
        "criteres": criteres,
        "requetes": {
            "fichier": {"url": BULK, "http": r.status_code, "octets": len(r.content), "duree_s": duree,
                        "serveur": r.headers.get("server"), "last_modified": r.headers.get("last-modified"),
                        "decompresse": nom},
            "manifeste": {"url": MANIFESTE, "http": manifeste.status_code, "intl": intl_manifeste},
            "licence": {"url": LICENCE, "http": licence.status_code, "phrases": phrases},
        },
        "forme": {"champs": lu["champs"], "unites": unites, "series": len(series),
                  "entites_iso3": len(pays), "entites_autres": autres, "series_sans_last_updated": sans_maj,
                  "marqueurs_non_numeriques": marqueurs,
                  # Le manifeste renvoie la licence au champ `copyright` de
                  # chaque série : ses valeurs, et celles de `source`, telles quelles.
                  "copyright": sorted({str(s["copyright"]) for s in series.values()}),
                  "source": sorted({str(s["source"]) for s in series.values()}),
                  "agregats": {c: series[c]["geography"] for c in autres}},
        "zeros_derniere_valeur": {"panel": zeros, "toutes_entites": len(zeros_tous)},
        "unchanged_since_median_panel": statistics.median(depuis) if depuis else None,
        "unchanged_since_median_panel_hors_zeros": statistics.median(depuis_non_nuls) if depuis_non_nuls else None,
        "ecarts_a_r149": ecarts,
        "panel": par_pays,
    }
    GEL.write_text(json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for k, v in criteres.items():
        sys.stdout.write(f"{k}: {v}\n".encode("ascii", "replace").decode("ascii"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
