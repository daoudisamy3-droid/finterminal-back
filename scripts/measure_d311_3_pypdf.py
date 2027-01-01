"""D311-3 : relever le plancher de pypdf change-t-il ce que le dépôt lit dans ses PDF ?

Rejouable, en trois temps :

    .venv/Scripts/python -m pip install --no-deps --target mesures/pypdf-7.1.0 pypdf==7.1.0
    .venv/Scripts/python -m pip install --no-deps --target mesures/pypdf-7.2.0 pypdf==7.2.0
    .venv/Scripts/python -m pip install --no-deps --target mesures/pypdf-7.4.2 pypdf==7.4.2
    .venv/Scripts/python -m scripts.measure_d311_3_pypdf --fetch   # une fois : le rapport ONU
    .venv/Scripts/python -m scripts.measure_d311_3_pypdf

Sans `--pypdf-dir`, le script se relance lui-même sous chaque dossier
`mesures/pypdf-*`, du plus ancien au plus récent (le premier sert de
référence), et écrit
`docs/phase0/d311-3-pypdf.json`. Avec `--pypdf-dir`, il mesure sous ce seul
dossier et rend le résultat sur la sortie standard (JSON, ASCII).

Ce qui est comparé, fixé avant la lecture :
- le chemin de production : `parse_ohchr` sur le rapport A/HRC/63/20 (cron
  `cron-exclusions`) — nombre de sociétés, numérotation, écarts, et une
  empreinte de la liste servie ;
- les PDF déposés dans `docs/sources/` : le texte extrait page par page,
  empreinte par fichier (les tests de `test_shariah_activities.py` en lisent).
Passe si la liste servie par `parse_ohchr` est identique sous toutes les
versions. Un texte de `docs/sources/` qui change se nomme, sans trancher.

`--fetch` sort en 3 sans rien écrire si l'OHCHR ne répond pas. Sortie ASCII.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import subprocess
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
SORTIE = RACINE / "docs/phase0/d311-3-pypdf.json"
RAPPORT_ONU = RACINE / "mesures/ohchr-a-hrc-63-20.pdf"


def _sha(octets: bytes) -> str:
    return hashlib.sha256(octets).hexdigest()


def _fetch() -> int:
    import httpx

    from app.services.exclusion_ingest import USER_AGENT
    from app.services.exclusion_sources import SOURCES

    url = next(s.url for s in SOURCES if s.key == "ohchr")
    try:
        r = httpx.get(url, headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=60)
    except httpx.HTTPError as e:
        print("ohchr injoignable:", type(e).__name__)
        return 3
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        print("ohchr refuse:", r.status_code)
        return 3
    RAPPORT_ONU.write_bytes(r.content)
    print("ohchr", len(r.content), "octets", _sha(r.content))
    return 0


def _mesure_une_version() -> dict:
    import pypdf

    from app.services.exclusion_sources import parse_ohchr

    sortie: dict = {"pypdf": pypdf.__version__, "pypdf_charge_depuis": pathlib.Path(pypdf.__file__).parent.parent.name}

    if RAPPORT_ONU.exists():
        data = RAPPORT_ONU.read_bytes()
        res = parse_ohchr(data)
        liste = [[e.company_name, e.country, e.reason] for e in res.entries]
        sortie["ohchr"] = {
            "rapport_sha256": _sha(data),
            "societes": len(liste),
            "numerotation": res.announced_count,
            "ecarts": dict(res.discarded),
            "liste_sha256": _sha(json.dumps(liste, ensure_ascii=False, separators=(",", ":")).encode()),
        }
    else:
        sortie["ohchr"] = None

    textes = {}
    for pdf in sorted((RACINE / "docs/sources").glob("*.pdf")):
        lecteur = pypdf.PdfReader(str(pdf))
        pages = [p.extract_text() or "" for p in lecteur.pages]
        textes[pdf.name] = {
            "pages": len(pages),
            "caracteres": sum(len(t) for t in pages),
            "texte_sha256": _sha("\f".join(pages).encode("utf-8")),
        }
    sortie["docs_sources"] = textes
    return sortie


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pypdf-dir")
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args()

    if args.fetch:
        return _fetch()

    if args.pypdf_dir is not None:
        if args.pypdf_dir:
            sys.path.insert(0, str(RACINE / args.pypdf_dir))
        sys.stdout.write(json.dumps(_mesure_une_version(), ensure_ascii=True) + "\n")
        return 0

    # La référence est la plus basse version installée à part (7.1.0, celle du
    # poste avant D311-3) ; sans dossier, celle du venv seule.
    dossiers = sorted(
        (p.relative_to(RACINE).as_posix() for p in (RACINE / "mesures").glob("pypdf-*") if p.is_dir()),
        key=lambda d: tuple(int(x) for x in d.split("-")[-1].split(".")),
    ) or [""]
    versions = []
    for d in dossiers:
        r = subprocess.run(
            [sys.executable, "-m", "scripts.measure_d311_3_pypdf", "--pypdf-dir", d],
            cwd=RACINE, capture_output=True, text=True, check=True,
        )
        versions.append(json.loads(r.stdout.strip().splitlines()[-1]))

    ref = versions[0]
    listes = {v["pypdf"]: (v["ohchr"] or {}).get("liste_sha256") for v in versions}
    textes_changes = sorted(
        {
            nom
            for v in versions[1:]
            for nom, t in v["docs_sources"].items()
            if ref["docs_sources"].get(nom, {}).get("texte_sha256") != t["texte_sha256"]
        }
    )
    resultat = {
        "mesure_le": dt.date.today().isoformat(),
        "ohchr_present": ref["ohchr"] is not None,
        # null, pas false : sans le rapport il n'y a rien à comparer (l'OHCHR
        # répond 403 au poste comme à la production, mesuré le 2027-01-01).
        "ohchr_liste_identique": (len(set(listes.values())) == 1) if ref["ohchr"] is not None else None,
        "docs_sources_textes_changes": textes_changes,
        "versions": versions,
    }
    SORTIE.write_text(json.dumps(resultat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for v in versions:
        o = v["ohchr"] or {}
        print(v["pypdf"], "ohchr", o.get("societes"), "/", o.get("numerotation"), (o.get("liste_sha256") or "-")[:12])
    print("liste identique:", resultat["ohchr_liste_identique"], "textes changes:", textes_changes)
    return 1 if resultat["ohchr_liste_identique"] is False else 0


if __name__ == "__main__":
    sys.exit(main())
