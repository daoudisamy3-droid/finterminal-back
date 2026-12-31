"""D298 — ce qu'une fusion fait au compteur de la barre, mesuré sur le VRAI fichier.

    python -m scripts.measure_d298_barre_fusion
    python -m scripts.measure_d298_barre_fusion --base 56b5f222

Le constat de D298 (2026-12-27) était juste et sa cause est de structure : la
barre est ÉCRITE quand la branche part, la CI teste la FUSION. Ce script
rejoue les deux fusions possibles sur les octets réels de
`docs/etat-chantiers.json`, et c'est ce qui permet de trancher les trois voies
que la file laissait ouvertes.

**Le cas monté est le pire, et il ne conflicte pas.** Les deux côtés ferment
une dette DIFFÉRENTE et écrivent donc le MÊME compteur (25 → 24 chacun) :
Git fusionne sans rien signaler sur un 24 quand le tableau fusionné en porte
23. Un conflit se verrait ; celui-là, non.

**Les blobs sont en LF, les fichiers que Git donne au pilote sont en CRLF.**
`core.autocrlf` vaut `true` au niveau système sur ce poste : le dépôt stocke du
LF et extrait du CRLF. Un relevé fait sur `git show` mesurerait donc des fins
de ligne que le pilote ne voit jamais — les trois côtés sont reconvertis ici
avant d'être fusionnés, et la forme du résultat est mesurée.

Ce script n'écrit rien dans le dépôt : tout se passe dans un dossier temporaire.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import tempfile

RACINE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from scripts.format_etat_chantiers import LIVRE, derive_rows  # noqa: E402
from scripts import resoudre_etat_chantiers as pilote  # noqa: E402

FICHIER = "docs/etat-chantiers.json"


def _blob(ref: str) -> str:
    """Le fichier tel que le dépôt le STOCKE (donc en LF sur ce poste)."""
    r = subprocess.run(["git", "show", f"{ref}:{FICHIER}"], cwd=RACINE,
                       capture_output=True, check=True)
    return r.stdout.decode("utf-8")


def _en_crlf(texte: str) -> str:
    """La forme que Git EXTRAIT, et donc celle qu'il donne au pilote de fusion."""
    return texte.replace("\r\n", "\n").replace("\n", "\r\n")


def _fermer(brut: str, rang: int) -> tuple[str, str, int]:
    """Ferme la `rang`-ième dette ouverte et décrémente le compteur, LIGNE PAR LIGNE.

    Jamais un motif multi-ligne : chaque ligne garde sa propre fin, parce que
    c'est la seule méthode qui ne se trompe pas sur un fichier dont on ne
    contrôle pas la forme (`CLAUDE.md`, section des fins de ligne).
    """
    data = json.loads(brut)
    avant = derive_rows(data)["dettes_ouvertes"]
    ouvertes = [c for c in data["chantiers"]
                if c["type"] == "dette" and c["etat"] != LIVRE]
    if rang >= len(ouvertes):
        raise SystemExit(f"il n'y a que {len(ouvertes)} dette(s) ouverte(s)")
    dette = ouvertes[rang]
    vise = json.dumps(dette["etat"], ensure_ascii=False)
    neuf = json.dumps(LIVRE, ensure_ascii=False)
    ref = json.dumps(dette["ref"], ensure_ascii=False)

    lignes = brut.splitlines(keepends=True)
    fait_etat = fait_compteur = 0
    for i, ligne in enumerate(lignes):
        if f'"ref": {ref},' in ligne and f'"etat": {vise}' in ligne:
            lignes[i] = ligne.replace(f'"etat": {vise}', f'"etat": {neuf}', 1)
            fait_etat += 1
            continue
        try:
            entree = json.loads(ligne.strip().rstrip(","))
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(entree, dict) and entree.get("cle") == "dettes_ouvertes":
            lignes[i] = ligne.replace(f'"valeur": {entree["valeur"]}',
                                      f'"valeur": {avant - 1}', 1)
            fait_compteur += 1
    assert fait_etat == 1, f"état remplacé {fait_etat} fois"
    assert fait_compteur == 1, f"compteur remplacé {fait_compteur} fois"
    return "".join(lignes), dette["ref"], avant - 1


def _relever(texte: str, quoi: str) -> None:
    data = json.loads(texte)
    ecrit = next(b["valeur"] for b in data["barre"] if b["cle"] == "dettes_ouvertes")
    verite = derive_rows(data)["dettes_ouvertes"]
    marqueurs = texte.count("<" * 7)
    forme = f'CRLF {texte.count("\r\n")} / LF {texte.count(chr(10))}'
    verdict = "JUSTE" if ecrit == verite else "FAUX"
    print(f"  {quoi:<28} compteur {ecrit}, tableau {verite} -> {verdict}"
          f" | marqueurs {marqueurs} | {forme}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default="HEAD", help="la base commune (défaut : HEAD)")
    args = ap.parse_args(argv)

    base = _en_crlf(_blob(args.base))
    depart = derive_rows(json.loads(base))["dettes_ouvertes"]
    nous, ref_n, ecrit_n = _fermer(base, 0)
    eux, ref_e, ecrit_e = _fermer(base, 1)
    print(f"base {args.base} : dettes_ouvertes = {depart}")
    print(f"  nous fermons {ref_n}, nous écrivons {ecrit_n}")
    print(f"  eux  ferment {ref_e}, ils  écrivent {ecrit_e}")
    print(f"  vérité de la fusion : {depart - 2}")
    print()

    with tempfile.TemporaryDirectory() as dossier:
        d = pathlib.Path(dossier)
        (d / "base").write_bytes(base.encode("utf-8"))
        (d / "eux").write_bytes(eux.encode("utf-8"))
        (d / "sans").write_bytes(nous.encode("utf-8"))
        code = subprocess.run(["git", "merge-file", str(d / "sans"),
                               str(d / "base"), str(d / "eux")],
                              capture_output=True).returncode
        print(f"fusion SANS le pilote — ce que GitHub calcule pour refs/pull/N/merge")
        print(f"  git merge-file rend {code} (0 = aucun conflit signalé)")
        _relever((d / "sans").read_bytes().decode("utf-8"), "sans pilote")

        (d / "nous").write_bytes(nous.encode("utf-8"))
        texte = pilote.fusionner(d / "base", d / "nous", d / "eux")
        avec, resolus, refuses = pilote.resoudre_texte(texte)
        avec, recales = pilote.recalculer_texte(avec)
        print()
        print("fusion AVEC le pilote de D289/D306 — ce que fait une fusion LOCALE")
        print(f"  résolus {resolus or '—'} | refusés {refuses or '—'} | recalés {recales or '—'}")
        _relever(avec, "avec pilote")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
