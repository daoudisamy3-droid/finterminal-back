"""Phase 0 du lot 8 — le portage d'EDGE et la lecture des frais, sans réseau.

Le code de référence d'EDGE n'est pas exécuté en session cloud (le garde-fou
refuse de lancer du code téléchargé) : le portage se juge donc sur ce que
l'estimateur doit faire, retrouver un écart CONNU sur des bougies simulées.
"""

import math

import numpy as np

from scripts.measure_fiche_ordre import (
    FEE_LIMIT,
    _simulate,
    edge,
    measure_fees,
    measure_fx,
)


def test_edge_retrouve_un_ecart_connu_sur_une_longue_serie():
    rng = np.random.default_rng(1)
    for spread in (0.005, 0.01, 0.02):
        est = edge(*_simulate(spread, 2520, 390, rng))
        assert abs(est - spread) / spread < 0.10


def test_edge_rend_nan_sous_trois_bougies_jamais_un_zero():
    assert math.isnan(edge([1.0, 1.1], [1.2, 1.2], [0.9, 1.0], [1.1, 1.1]))


def test_edge_rend_nan_sur_des_bougies_plates():
    flat = [1.0] * 10
    assert math.isnan(edge(flat, flat, flat, flat))


def test_chaque_ordre_se_rapproche_au_centime():
    fees = measure_fees()
    assert fees["rejected"] == []
    assert fees["n_orders"] == 19


def test_tout_ordre_paye_depasse_le_seuil_du_lot():
    fees = measure_fees()
    assert fees["n_paid"] == 14
    assert fees["n_over_limit"] == fees["n_paid"]
    assert fees["fee_ratio_when_paid"]["min"] > FEE_LIMIT


def test_les_jambes_de_tresorerie_ne_se_lisent_pas_comme_un_change():
    fx = measure_fx()
    assert fx["n_readable_conversions"] == 0
    assert fx["verdict"].startswith("illisible")
