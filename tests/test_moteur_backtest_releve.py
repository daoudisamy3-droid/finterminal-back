"""R112 / S8-1 — le relevé `bt`/`ffn` face à `backtest_family.py`, épinglé.

**Aucun réseau, aucune installation.** Relevé et arbitrages :
`docs/phase0/moteur-backtest-bt.md`.

Ces tests ne mesurent pas les dépôts extérieurs — ils ne sont pas installés, et
un test qui dépendrait d'eux serait faux le jour où ils bougent. Ils épinglent
**notre** moitié du relevé : ce que le module a, et surtout ce qu'il n'a PAS.

La raison d'être du second : le relevé dit « le PBO et le Sharpe dégonflé nous
manquent ». Le jour où quelqu'un les ajoute, ces tests doivent **casser**, pour
que le relevé soit relu au lieu de rester faux en silence.
"""

from __future__ import annotations

from pathlib import Path

from app.services import backtest_family as bf

RELEVE = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "moteur-backtest-bt.md"
MODULE = Path(bf.__file__)


def test_le_releve_est_commite():
    assert RELEVE.is_file()
    texte = RELEVE.read_text(encoding="utf-8")
    # Les deux fonctions nommées, et la correction de la ligne de file.
    assert "calc_prob_backtest_overfitting" in texte
    assert "calc_deflated_sharpe_ratio" in texte
    assert "LA LIGNE DE FILE SE TROMPE" in texte


def test_le_releve_avoue_que_ses_criteres_sont_venus_APRES_la_lecture():
    """L'aveu de méthode doit rester dans le document, pas disparaître à la
    relecture suivante : c'est le seul lot de la série où l'ordre n'a pas été
    tenu, et le lecteur doit pouvoir pondérer la garantie."""
    texte = RELEVE.read_text(encoding="utf-8")
    assert "UN AVEU DE MÉTHODE" in texte
    assert "n'ont PAS été écrits avant la lecture" in texte


def test_ce_que_le_module_a_DEJA_contre_le_surajustement():
    """Question 1 des quatre : le SPA de Hansen, avec le prix du test multiple."""
    assert callable(bf.spa_test)
    assert bf.SPA_REPS == 1000
    assert bf.SPA_SEED == 20261115
    assert bf.SPA_PVALUE == "consistent"
    # `k`, le nombre de candidats DISTINCTS, est ce qui fait payer la recherche.
    assert bf.DUPLICATE_TOLERANCE == 1e-12


def test_le_module_n_a_NI_PBO_NI_SHARPE_DEGONFLE():
    """Questions 2 et 3 : absentes. Ce test casse le jour où elles arrivent, et
    c'est voulu — le relevé devra être relu."""
    noms = dir(bf)
    for absent in ("calc_prob_backtest_overfitting", "prob_backtest_overfitting", "pbo"):
        assert absent not in noms
    for absent in ("calc_deflated_sharpe_ratio", "deflated_sharpe_ratio"):
        assert absent not in noms
    source = MODULE.read_text(encoding="utf-8")
    assert "CSCV" not in source
    assert "deflated" not in source.lower()


def test_les_deux_axes_de_ponderation_sont_bien_les_deux_SEULS():
    """ERC et moyenne-variance sont nommés comme absents dans le relevé : la
    famille doit rester à huit membres tant que c'est vrai."""
    assert bf.SIZING == ("equal", "inverse_vol")
    assert "erc" not in [s.lower() for s in bf.SIZING]
    assert len(bf.MEMBERS) == 8
    assert bf.BENCHMARK == "equal/none/none"


def test_le_moteur_sert_des_rendements_BRUTS_et_aucun_modele_de_cout():
    """Le relevé écarte explicitement les modèles d'impact de `bt` : un coût
    inventé serait une hypothèse, et elle demande son propre arbitrage."""
    source = MODULE.read_text(encoding="utf-8")
    assert "BRUTS" in source, "la doctrine doit rester ecrite dans le module"
    for interdit in ("SqrtCostModel", "AlmgrenChriss", "cost_model"):
        assert interdit not in source


def test_aucune_dependance_a_bt_ni_ffn_n_a_ete_ajoutee():
    """Le lot est un relevé : la décision d'emprunter est le lot suivant."""
    exigences = Path(__file__).resolve().parents[1] / "requirements.txt"
    texte = exigences.read_text(encoding="utf-8").lower()
    for paquet in ("\nbt==", "\nbt>=", "\nffn", "\npyprind"):
        assert paquet not in texte, paquet
