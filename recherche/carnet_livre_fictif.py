"""Carnet marimo : le livre fictif du fonds, en une note datée et sourcée (R124).

Ouvrir pour travailler, dans le venv de recherche (`requirements-research.txt`) :

    marimo edit recherche/carnet_livre_fictif.py

Rejouer sans interface (un carnet marimo est un script Python) :

    python recherche/carnet_livre_fictif.py -- --gel docs/phase0/r124-fund-book-2026-12-28.json --fige-le "28/12/2026 20:16 UTC" --sortie mesures/note.md
    python recherche/carnet_livre_fictif.py -- --base https://<api> --sortie mesures/note.md

En direct, la clé se lit dans `FINTERMINAL_API_KEY` ; elle n'est jamais écrite.
"""

import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium")


@app.cell
def _():
    import os
    import sys
    from datetime import datetime, timezone
    from pathlib import Path

    import marimo as mo

    # Le carnet se lance depuis `recherche/` : la racine du dépôt doit être
    # sur le chemin pour importer `recherche.note_livre`.
    racine = Path(__file__).resolve().parent.parent
    if str(racine) not in sys.path:
        sys.path.insert(0, str(racine))
    from recherche.note_livre import lire_gel, lire_route, rediger_note

    return datetime, lire_gel, lire_route, mo, os, rediger_note, timezone


@app.cell
def _(mo):
    arguments = mo.cli_args()
    gel = arguments.get("gel")
    fige_le = arguments.get("fige-le")
    base = arguments.get("base")
    sortie = arguments.get("sortie")
    return base, fige_le, gel, sortie


@app.cell
def _(base, datetime, fige_le, gel, lire_gel, lire_route, os, timezone):
    # Un gel passe avant la route : il rend la note rejouable à l'identique.
    lu_le = datetime.now(timezone.utc)
    if gel:
        if not fige_le:
            raise SystemExit("un gel se donne avec --fige-le <date de son relevé>")
        reponse = lire_gel(gel)
        provenance = f"gel `{gel}`, réponse relevée le {fige_le}"
    elif base:
        reponse = lire_route(base, os.environ.get("FINTERMINAL_API_KEY"))
        provenance = "route en direct"
    else:
        raise SystemExit("donner --gel <fichier> ou --base <url de l'API>")
    return lu_le, provenance, reponse


@app.cell
def _(lu_le, mo, provenance, rediger_note, reponse, sortie):
    note = rediger_note(reponse, lu_le, provenance)
    if sortie:
        # La note est un brouillon de travail, pas une pièce citée : ce qui doit
        # l'être entre au registre par l'API (P9-DECISION, condition 3).
        with open(sortie, "w", encoding="utf-8") as fichier:
            fichier.write(note)
    mo.md(note)
    return


if __name__ == "__main__":
    app.run()
