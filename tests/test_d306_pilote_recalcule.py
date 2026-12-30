"""D306 — après une fusion, les compteurs de la file disent ce que la file porte.

Mesuré le 2026-12-28 : le pilote de fusion de D289 résolvait la LIGNE d'un
compteur en gardant un côté, mais jamais sa VALEUR, parce que le recalcul ne
tournait que sur le vrai fichier (« en pilote de fusion, Git nous donne un
temporaire et le tableau n'est pas encore en place »). #1453 et #1460 en sont
sorties rouges, chacune réparée à la main.

**Le tableau dont ces trois compteurs dérivent est DANS le fichier fusionné** :
`lots_livres`, `lots_total` et `dettes_ouvertes` se comptent sur
`data["chantiers"]` du JSON, pas sur `docs/chantiers.md`. Le temporaire que
Git passe au pilote suffit donc. Seuls les deux compteurs de feuilles lisent
aussi `docs/feuilles.json`, dont le pilote ne voit que NOTRE version pendant la
fusion : il ne les touche pas, et `--check` en CI les garde.

Ces tests rejouent de VRAIES fusions Git dans un dépôt jetable, pilote
enregistré, sur les deux formes du défaut :

- les deux côtés écrivent la MÊME valeur (chacun ajoute un lot : 2 → 3), Git
  fusionne sans conflit, et la vérité est 4 — le cas que rien ne signalait ;
- les deux côtés écrivent des valeurs différentes (3 et 2 dettes), conflit sur
  la ligne, D289 garde la nôtre, et la vérité est 3.
"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.format_etat_chantiers import derive_rows, render  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git absent")

ETAT = "docs/etat-chantiers.json"


def _ligne(ref: str, type_: str, etat: str) -> dict:
    return {"ref": ref, "type": type_, "titre": f"titre {ref}", "etat": etat, "pr": "", "note": ""}


def _document(lignes: list[dict], feuilles_livrees: int = 7) -> str:
    """Le fichier tel que le formateur l'écrit, compteurs JUSTES pour ce côté."""
    data = {
        "routine": [{"statut": "AU REPOS", "chantier": "—"}],
        "barre": [
            {"cle": "feuilles_livrees", "libelle": "Feuilles livrées", "valeur": feuilles_livrees},
            {"cle": "feuilles_total", "libelle": "Feuilles au total", "valeur": 9},
            {"cle": "lots_livres", "libelle": "Lots livrés", "valeur": 0},
            {"cle": "lots_total", "libelle": "Lots au total", "valeur": 0},
            {"cle": "dettes_ouvertes", "libelle": "Dettes ouvertes", "valeur": 0},
            {"cle": "pr_ouvertes", "libelle": "PR ouvertes au 30/12/2026 19:00 UTC", "valeur": 0},
        ],
        "chantiers": lignes,
        "journal": [],
    }
    for bar in data["barre"]:
        compte = derive_rows(data)
        if bar["cle"] in compte:
            bar["valeur"] = compte[bar["cle"]]
    return render(data)


def _git(depot: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=depot, capture_output=True, text=True, encoding="utf-8"
    )


def _commit(depot: pathlib.Path, texte: str, message: str) -> None:
    (depot / ETAT).write_bytes(texte.encode("utf-8"))
    _git(depot, "add", "-A")
    assert _git(depot, "commit", "-q", "-m", message).returncode == 0


def _depot(tmp_path: pathlib.Path, base: str, pilote: bool = True) -> pathlib.Path:
    depot = tmp_path / "depot"
    (depot / "docs").mkdir(parents=True)
    _git(depot, "init", "-q", "-b", "main")
    _git(depot, "config", "user.name", "test")
    _git(depot, "config", "user.email", "test@example.invalid")
    _git(depot, "config", "core.autocrlf", "false")
    (depot / ".gitattributes").write_text(f"{ETAT} merge=etat-chantiers\n", encoding="utf-8")
    if pilote:
        # Le script appelé par son CHEMIN : le dépôt jetable n'a pas `scripts/`.
        exe = sys.executable.replace("\\", "/")
        script = (ROOT / "scripts" / "resoudre_etat_chantiers.py").as_posix()
        _git(depot, "config", "merge.etat-chantiers.driver", f'"{exe}" "{script}" %O %A %B')
    _commit(depot, base, "base")
    return depot


def _fusion(depot: pathlib.Path, nous: str, eux: str) -> subprocess.CompletedProcess:
    _git(depot, "checkout", "-q", "-b", "eux")
    _commit(depot, eux, "eux")
    _git(depot, "checkout", "-q", "main")
    _commit(depot, nous, "nous")
    return _git(depot, "merge", "--no-edit", "eux")


def _compteurs(texte: str) -> dict[str, int]:
    return {b["cle"]: b["valeur"] for b in json.loads(texte)["barre"]}


# Deux lignes inchangées entre les insertions des deux côtés : la fusion du
# TABLEAU est propre, seul le compteur est en jeu.
L1, D1, D2, L2, D3 = (
    _ligne("1", "lot", "LIVRÉ"),
    _ligne("D1", "dette", "OUVERTE"),
    _ligne("D2", "dette", "OUVERTE"),
    _ligne("2", "lot", "PRÊT"),
    _ligne("D3", "dette", "OUVERTE"),
)


def test_MEME_valeur_des_deux_cotes_la_fusion_est_propre_et_le_compteur_FAUX_sans_recalcul(
    tmp_path: pathlib.Path,
) -> None:
    """Le témoin : sans pilote, Git rend 3 lots quand le tableau en porte 4.

    C'est la forme que rien ne signale avant la CI : aucun conflit, aucun
    marqueur, une branche que personne n'a touchée à la main.
    """
    base = _document([L1, D1, D2, L2, D3])
    nous = _document([L1, _ligne("3", "lot", "PRÊT"), D1, D2, L2, D3])
    eux = _document([L1, D1, D2, _ligne("4", "lot", "PRÊT"), L2, D3])
    depot = _depot(tmp_path, base, pilote=False)
    assert _fusion(depot, nous, eux).returncode == 0
    fusionne = (depot / ETAT).read_text(encoding="utf-8")
    assert _compteurs(fusionne)["lots_total"] == 3
    assert derive_rows(json.loads(fusionne))["lots_total"] == 4


def test_MEME_valeur_des_deux_cotes_le_pilote_RECALCULE(tmp_path: pathlib.Path) -> None:
    base = _document([L1, D1, D2, L2, D3])
    nous = _document([L1, _ligne("3", "lot", "PRÊT"), D1, D2, L2, D3])
    eux = _document([L1, D1, D2, _ligne("4", "lot", "LIVRÉ"), L2, D3])
    depot = _depot(tmp_path, base)
    r = _fusion(depot, nous, eux)
    assert r.returncode == 0, r.stdout + r.stderr
    fusionne = (depot / ETAT).read_text(encoding="utf-8")
    data = json.loads(fusionne)
    assert len(data["chantiers"]) == 7, "le tableau doit porter les deux lots"
    compteurs = _compteurs(fusionne)
    assert compteurs["lots_total"] == 4
    assert compteurs["lots_livres"] == 2
    assert compteurs["dettes_ouvertes"] == 3


def test_valeurs_DIFFERENTES_conflit_resolu_PUIS_recalcule(tmp_path: pathlib.Path) -> None:
    """D289 gardait notre côté (4 dettes) ; le tableau fusionné en porte 3."""
    base = _document([L1, D1, D2, L2, D3])
    nous = _document([L1, _ligne("D4", "dette", "OUVERTE"), D1, D2, L2, D3])
    eux = _document([L1, D1, D2, L2, _ligne("D3", "dette", "LIVRÉ")])
    assert _compteurs(nous)["dettes_ouvertes"] == 4
    assert _compteurs(eux)["dettes_ouvertes"] == 2
    depot = _depot(tmp_path, base)
    r = _fusion(depot, nous, eux)
    assert r.returncode == 0, r.stdout + r.stderr
    fusionne = (depot / ETAT).read_text(encoding="utf-8")
    assert "<<<<<<<" not in fusionne
    assert _compteurs(fusionne)["dettes_ouvertes"] == 3


def test_les_compteurs_de_FEUILLES_ne_sont_pas_touches(tmp_path: pathlib.Path) -> None:
    """Ils lisent `docs/feuilles.json`, que le pilote ne voit que de notre côté.

    Les recalculer avec cette version-là serait trancher « au mieux » : on
    laisse la valeur fusionnée, et `--check` en CI la juge sur le vrai registre.
    """
    base = _document([L1, D1, D2, L2, D3], feuilles_livrees=7)
    nous = _document([L1, _ligne("3", "lot", "PRÊT"), D1, D2, L2, D3], feuilles_livrees=7)
    eux = _document([L1, D1, D2, _ligne("4", "lot", "PRÊT"), L2, D3], feuilles_livrees=8)
    depot = _depot(tmp_path, base)
    assert _fusion(depot, nous, eux).returncode == 0
    fusionne = (depot / ETAT).read_text(encoding="utf-8")
    assert _compteurs(fusionne)["feuilles_livrees"] == 8, "la valeur fusionnée par Git reste"
    assert _compteurs(fusionne)["lots_total"] == 4


def test_sur_le_fichier_REEL_le_recalcul_ne_change_RIEN() -> None:
    """`main` est juste (`--check` en CI) : le recalcul doit y être un no-op."""
    from scripts.resoudre_etat_chantiers import recalculer_texte

    brut = (ROOT / ETAT).read_bytes().decode("utf-8")
    texte, recales = recalculer_texte(brut)
    assert recales == [] and texte == brut


def test_une_fusion_ILLISIBLE_est_rendue_en_conflit(tmp_path: pathlib.Path) -> None:
    """Pas un JSON de la file : on ne recalcule rien et Git voit un conflit."""
    from scripts.resoudre_etat_chantiers import main

    chemins = []
    for nom in ("base", "nous", "eux"):
        p = tmp_path / nom
        p.write_bytes(b"ceci n'est pas du json\n")
        chemins.append(str(p))
    assert main(chemins) == 1
    assert (tmp_path / "nous").read_bytes() == b"ceci n'est pas du json\n"


def test_le_recalcul_ne_change_QUE_la_valeur_des_compteurs(tmp_path: pathlib.Path) -> None:
    """Fins de ligne et forme gardées : seule la ligne du compteur bouge."""
    base = _document([L1, D1, D2, L2, D3])
    nous = _document([L1, _ligne("3", "lot", "PRÊT"), D1, D2, L2, D3]).replace("\n", "\r\n")
    eux = _document([L1, D1, D2, _ligne("4", "lot", "PRÊT"), L2, D3]).replace("\n", "\r\n")
    depot = _depot(tmp_path, base.replace("\n", "\r\n"))
    assert _fusion(depot, nous, eux).returncode == 0
    fusionne = (depot / ETAT).read_bytes().decode("utf-8")
    assert fusionne.count("\r\n") == fusionne.count("\n"), "une fin de ligne a changé"
    data = json.loads(fusionne)
    assert render(data).replace("\n", "\r\n") == fusionne, "la forme du dépôt a changé"
