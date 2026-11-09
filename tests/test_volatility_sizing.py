"""Lot 9 — la taille 1/σ, ses deux plafonds et son plancher.

Tout est hors réseau : `allocate` et `whole_shares` sont pures. Les nombres sont
ceux MESURÉS sur le portefeuille réel le 2026-11-09
(`docs/phase0/taille-volatilite.md`), et non des valeurs de confort : un test qui
rejoue la mesure attrape une régression que des valeurs inventées laisseraient
passer.
"""

import pytest

from app.services.volatility_sizing import (
    LINE_CAP,
    SECTOR_CAP,
    SIGMA_SOURCE,
    allocate,
    whole_shares,
)

# σ annualisés PROPRES à chaque ligne, bloc risque `as_of` 2026-11-06.
SIGMA = {
    "RIO": 29.015560479166858,
    "AIXA": 53.34512397482898,
    "EOG": 32.356696916193705,
    "TMDX": 72.53289499229693,
    "AIXA.DE": 53.34512397482898,
    "TTAN": 57.084182774426075,
}
# Secteurs résolus PAR SYMBOLE DE COTATION (décision 2).
SECTORS = {
    "RIO": "Materials",
    "AIXA": "Information Technology",
    "EOG": "Energy",
    "TMDX": "Health Care",
    "AIXA.DE": "Information Technology",
    "TTAN": "Information Technology",
}
UNDERLYING = {
    "RIO": "RIO",
    "AIXA": "AIXA.DE",
    "EOG": "EOG",
    "TMDX": "TMDX",
    "AIXA.DE": "AIXA.DE",
    "TTAN": "TTAN",
}
# Clôtures de l'`as_of`, converties en euros.
PRICES = {
    "RIO": 83.73,
    "AIXA": 30.41,
    "EOG": 147.13,
    "TMDX": 88.24,
    "AIXA.DE": 30.41,
    "TTAN": 81.77,
}


def test_the_raw_weights_are_INVERSE_to_volatility():
    """Le cœur de la règle : plus volatile, moins pondérée."""
    out = allocate(SIGMA, SECTORS, UNDERLYING)
    raw = out["weights_before_caps"]
    classement = sorted(raw, key=lambda n: raw[n], reverse=True)
    par_sigma = sorted(SIGMA, key=lambda n: SIGMA[n])
    # Deux lignes partagent exactement le même σ : on compare les σ, pas les noms.
    assert [round(SIGMA[n], 6) for n in classement] == [
        round(SIGMA[n], 6) for n in par_sigma
    ]
    assert out["sigma_source"] == SIGMA_SOURCE


def test_the_measured_allocation_is_reproduced_to_the_centipoint():
    """La mesure du 2026-11-09, rejouée. Si ce test tombe, la règle a changé."""
    out = allocate(SIGMA, SECTORS, UNDERLYING)
    # Cinq sous-jacents, un plafond de 20 % : 5 x 20 % = 100 %, donc les
    # plafonds déterminent TOUT et le 1/σ ne partage que les deux lignes
    # d'AIXTRON. Mesuré, et c'est de l'arithmétique, pas un choix.
    attendu = {
        "RIO": 0.20,
        "EOG": 0.20,
        "TMDX": 0.20,
        "TTAN": 0.20,
        "AIXA": 0.10,
        "AIXA.DE": 0.10,
    }
    for name, valeur in attendu.items():
        assert out["weights"][name] == pytest.approx(valeur, abs=5e-5), name
    assert sum(out["weights"].values()) == pytest.approx(1.0, abs=1e-9)


def test_the_two_caps_PUSH_the_most_volatile_line_to_its_ceiling():
    """Le résultat contre-intuitif que la Phase 0 a mesuré, et qui doit se voir.

    `TMDX` est la ligne la plus volatile (72,53 %) : le 1/σ brut lui donne
    10,28 %, et les deux plafonds la poussent à 20,00 %. Ce n'est pas un défaut,
    c'est l'arithmétique d'un portefeuille à six lignes dont trois dans un
    secteur — et le payload doit le NOMMER plutôt que le laisser deviner.
    """
    out = allocate(SIGMA, SECTORS, UNDERLYING)
    assert out["weights_before_caps"]["TMDX"] == pytest.approx(0.1028, abs=5e-5)
    assert out["weights"]["TMDX"] == pytest.approx(LINE_CAP, abs=5e-5)
    # QUATRE plafonds de LIGNE mordent ; le plafond de secteur, lui, n'a pas eu
    # besoin de mordre : les plafonds de ligne ont amené l'IT exactement à 40 %
    # (10 + 10 + 20). Les deux faits doivent être lisibles séparément.
    for attendu in ("line:RIO", "line:EOG", "line:TTAN", "line:AIXA.DE"):
        assert attendu in out["binding"], attendu
    assert out["by_sector"]["Information Technology"] == pytest.approx(
        SECTOR_CAP, abs=5e-5
    )
    assert not any(b.startswith("sector:") for b in out["binding"])


def test_a_cap_read_PER_LINE_would_let_a_sector_pass_48_percent():
    """Pourquoi les plafonds se lisent par sous-jacent : le contrôle négatif.

    `AIXA` est absente d'`universe`, donc sans secteur par son ticker de
    portefeuille. Mesuré : le secteur IT atteint alors 47,98 %, au-dessus de son
    plafond de 40 %, sans que rien ne le signale.
    """
    par_ligne = dict(SECTORS, AIXA=None)
    out = allocate(SIGMA, par_ligne, underlying={n: n for n in SIGMA})
    it = out["by_sector"]["Information Technology"]
    # Et la ligne sans secteur est NOMMÉE, avec son poids, jamais laissée muette.
    assert out["lines_without_sector"] == ["AIXA"]
    assert out["uncapped_sector_weight"] == pytest.approx(out["weights"]["AIXA"])
    # Le vrai poids du secteur, AIXA comprise, dépasse le plafond de 40 %...
    assert it + out["weights"]["AIXA"] == pytest.approx(0.4797, abs=5e-4)
    # ...et UNE SEULE SOCIÉTÉ dépasse le plafond de ligne de 20 %.
    assert out["weights"]["AIXA"] + out["weights"]["AIXA.DE"] == pytest.approx(
        0.3268, abs=5e-4
    )


def test_two_lines_of_the_SAME_underlying_share_ONE_line_cap():
    """Sans ça, un plafond de 20 % par ligne autoriserait 40 % sur une société."""
    out = allocate(SIGMA, SECTORS, UNDERLYING)
    assert out["by_underlying"]["AIXA.DE"] == pytest.approx(
        out["weights"]["AIXA"] + out["weights"]["AIXA.DE"]
    )
    assert out["by_underlying"]["AIXA.DE"] <= LINE_CAP + 1e-9


def test_a_line_without_volatility_is_REFUSED_not_weighted_at_zero():
    """Un σ absent n'est pas un σ nul : la ligne sort de l'allocation et sa
    raison est nommée, comme partout ailleurs dans le dépôt."""
    out = allocate(dict(SIGMA, VOXR=None), SECTORS, UNDERLYING)
    assert "VOXR" not in out["weights"]
    assert out["lines_refused"]["VOXR"] == "no_volatility"
    assert sum(out["weights"].values()) == pytest.approx(1.0, abs=1e-9)


def test_whole_shares_at_500_EUR_do_NOT_express_the_target():
    """La mesure qui a changé le livrable : à 500 €, trois lignes sur six
    reçoivent zéro action et 59 % du montant reste de côté."""
    cible = allocate(SIGMA, SECTORS, UNDERLYING)["weights"]
    out = whole_shares(cible, PRICES, 500.0)
    # `EOG` coûte 147,13 € l'action pour une cible de 100 € : zéro action.
    assert out["zero_share_lines"] == ["EOG"]
    assert out["invested_eur"] == pytest.approx(314.56, abs=0.02)
    assert out["uninvested_eur"] == pytest.approx(185.44, abs=0.02)
    # Un cinquième du portefeuille visé, obtenu à près de 28 % : la dérive est
    # du même ordre que le poids cible lui-même.
    assert out["max_weight_drift"] > 0.07


def test_the_FLOOR_says_from_how_much_the_target_becomes_expressible():
    """Le pendant de `break_even_amount_eur` : dire à partir de combien, pas
    seulement que ce n'est pas possible."""
    cible = allocate(SIGMA, SECTORS, UNDERLYING)["weights"]
    out = whole_shares(cible, PRICES, 500.0)
    assert out["min_amount_eur"] == pytest.approx(735.7, abs=1.0)
    assert out["min_amount_per_line_eur"]["EOG"] == pytest.approx(735.7, abs=1.0)
    # Et au plancher, plus aucune ligne n'est à zéro action.
    au_plancher = whole_shares(cible, PRICES, out["min_amount_eur"])
    assert au_plancher["zero_share_lines"] == []


def test_a_line_without_price_is_named_and_never_counted_as_bought():
    out = whole_shares({"A": 0.5, "B": 0.5}, {"A": 10.0}, 100.0)
    b = next(r for r in out["lines"] if r["line"] == "B")
    assert b["shares"] is None and b["unavailable_reason"] == "no_price"
    assert out["invested_eur"] == pytest.approx(50.0)


def test_nothing_in_the_payload_recommends_anything():
    """Arithmétique, jamais conseil : aucun mot de verdict, aucun classement."""
    out = allocate(SIGMA, SECTORS, UNDERLYING)
    blob = repr(out).lower()
    for mot in ("buy", "sell", "acheter", "vendre", "recommand", "conseil", "optimal"):
        assert mot not in blob
