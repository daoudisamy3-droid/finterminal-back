"""Le plafond `yfinance<0.3` est une DÉCISION mesurée, pas un héritage.

Ce fichier verrouille les deux moitiés de l'arbitrage rendu le 04/10/2026
(`docs/yfinance-1x-arbitrage.md`, mesures dans
`docs/phase0/yfinance-pandas3-bascule.md`) :

1. le plafond existe ET dit pourquoi — sans quoi une montée de version de
   routine supprimerait la seule chose qui distingue « ce symbole n'existe
   pas » de « ce symbole n'a pas de données » ;
2. `repair=True` n'est passé nulle part — il plante sur la pile de production.

Pourquoi un test et pas seulement un commentaire : la leçon de la PR #139.
Une dépendance satisfaite sans être déclarée cesse de l'être sans qu'une ligne
de code change. Ici le risque est symétrique — une contrainte posée sans sa
raison est levée par la première personne qui ne connaît pas la mesure.

Aucun de ces deux tests ne touche le réseau : ils lisent les fichiers
d'épingles et les sources, jamais le paquet installé.
"""

from __future__ import annotations

import re
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

# Le document qui porte la mesure. Le test exige que le plafond le cite : une
# raison qui n'est pas joignable depuis `requirements.txt` n'est pas une raison.
DOC_ARBITRAGE = "docs/yfinance-1x-arbitrage.md"


def _requirements() -> str:
    return (RACINE / "requirements.txt").read_text(encoding="utf-8")


def test_le_plafond_yfinance_est_declare_avec_sa_raison():
    """`yfinance<0.3` doit être épinglé ET renvoyer à la mesure qui l'exige.

    Ce que la mesure dit, et qui ne se devine pas en lisant le numéro de
    version : en 0.2.66 un symbole inconnu LÈVE, et le code HTTP 404 survit
    dans `__context__` — c'est tout ce sur quoi `_http_status` s'appuie pour
    rendre un 404 propre plutôt qu'un 503. En 1.7.0 le même symbole ne lève
    PLUS : `.info` rend un dict d'une clé, `.history` un DataFrame vide,
    `.calendar` un dict vide. La bascule ne casse donc rien bruyamment : elle
    remplace une exception par un vide plausible, et nos routes rendraient 200
    avec un payload creux là où elles rendent 404 aujourd'hui.

    C'est exactement la classe de défaut que ce dépôt traque ailleurs (B3 qui
    ne dit jamais « inconnu », le pied de page du screener qui criait à la
    panne). Le plafond est donc la garde, et sa raison voyage avec lui.
    """
    contenu = _requirements()

    ligne_yfinance = next(
        (
            ligne
            for ligne in contenu.splitlines()
            if re.match(r"^\s*yfinance\s*[<>=!]", ligne)
        ),
        None,
    )
    assert ligne_yfinance is not None, "`yfinance` n'est plus épinglé dans requirements.txt"
    assert "<0.3" in ligne_yfinance.replace(" ", ""), (
        "le plafond `<0.3` a disparu : la détection « symbole introuvable » "
        f"ne repose plus sur rien. Lire {DOC_ARBITRAGE} avant de le lever. "
        f"Ligne servie : {ligne_yfinance!r}"
    )

    # La raison doit être LISIBLE depuis le fichier d'épingles. On cherche le
    # document, pas une formule : une phrase se réécrit, un chemin se suit.
    assert DOC_ARBITRAGE in contenu, (
        f"le plafond `yfinance<0.3` n'indique pas sa raison : {DOC_ARBITRAGE} "
        "doit être cité en commentaire dans requirements.txt, pour que la "
        "mesure soit joignable depuis l'endroit où la contrainte se lève."
    )


def test_repair_true_nest_passe_nulle_part():
    """`repair=True` plante sur la pile de production, et c'est mesuré.

    `ValueError: output array is read-only`, levé par
    `yfinance/scrapers/history.py:2600` (`price_data[:, j] *= adj`) : pandas 3
    rend le tableau numpy sous-jacent non inscriptible, et yfinance 0.2.x
    écrit dedans en place. **10 échecs sur 10** le 04/10/2026 — 5 cotations
    (AAPL, RIO.L, PETR4.SA, ISDW.L, AIXA.DE) × 2 intervalles (1 jour, 1 heure).

    Le défaut est donc réel, mais il ne sert aujourd'hui AUCUNE donnée : le
    dépôt ne passe `repair` nulle part. Ce test fige cette propriété mesurée,
    pour que l'ajouter redevienne un acte délibéré au lieu d'une option qui
    semble gratuite. Et il y a pire que le plantage : en appel groupé,
    `yf.download(..., repair=True)` rend un DataFrame **vide sans lever**
    (0 ligne contre 131 attendues) — un faux vert, pas une panne.

    On cherche l'argument, pas le mot : `app/services/total_return.py` et
    `CLAUDE.md` parlent de `repair` pour expliquer pourquoi il est écarté, et
    un test qui interdirait d'en parler interdirait d'en documenter le refus.
    """
    motif = re.compile(r"repair\s*=\s*True")
    coupables = [
        f"{chemin.relative_to(RACINE).as_posix()}:{numero}"
        for dossier in ("app", "scripts")
        for chemin in (RACINE / dossier).rglob("*.py")
        for numero, ligne in enumerate(
            chemin.read_text(encoding="utf-8").splitlines(), start=1
        )
        if motif.search(ligne)
    ]
    assert coupables == [], (
        "`repair=True` passé à yfinance : il lève `ValueError: output array is "
        "read-only` sur pandas 3.0.5 (10 mesures sur 10). "
        f"Lire {DOC_ARBITRAGE}. Sites : {coupables}"
    )
