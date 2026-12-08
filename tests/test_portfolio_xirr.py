"""XIRR — le solveur, les flux qu'on lui donne, et ce qu'il refuse de dire.

Trois familles de tests, et la deuxième est la plus importante :

1. **Le solveur** (`app/services/xirr.py`) sur des cas dont la réponse se
   calcule à la main — un an, un doublement, une VAN nulle.
2. **Le CHOIX des flux** (`portfolio_cash_flows`). C'est là que le chiffre se
   gagne ou se perd : exclure les versements, LIRE `net_cash_flow` — ce que le
   courtier a réellement débité — et ne reconstruire depuis
   `quantity × unit_price ± frais` qu'à défaut de colonne, inclure les frais.
   Une erreur de solveur se voit ; une erreur de périmètre donne un nombre
   plausible et faux.
3. **Les refus.** Un XIRR indéterminé se dit `null` avec sa raison. Le zéro
   serait une affirmation.

Les chiffres de référence viennent des 26 transactions réelles, valorisées au
2026-08-21 par la production. **Deux fixtures datées, et les deux servent** :
celle du 2026-08-22 porte les quatre `net_cash_flow: null` d'avant la
correction et reste le seul jeu qui exerce le REPLI ; celle du 2026-08-23 porte
les quatre montants du relevé et est l'état réel de la table. Elles ne
diffèrent que par ces quatre valeurs, et ces quatre valeurs déplacent le taux
de **47,7033 % à 47,6827 %**, soit −0,0206 point.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.services.portfolio_engine import portfolio_cash_flows
from app.services.portfolio_service import PortfolioService, priced_valuation_date
from app.services.xirr import (
    DAY_COUNT_CONVENTION,
    REASON_NO_CASH_FLOW,
    REASON_NO_SIGN_CHANGE,
    REASON_NO_VALUATION,
    REASON_SINGLE_DATE,
    build_payload,
    npv,
    xirr,
)

_FIXTURES = Path(__file__).parent / "fixtures" / "portfolio"
# L'ÉTAT RÉEL DE LA TABLE : les quatre montants du relevé sont posés.
FIXTURE = _FIXTURES / "transactions_2026_08_23.json"
# L'ÉTAT D'AVANT LA CORRECTION, gardé exprès : c'est le seul jeu où quatre
# ordres n'ont pas de `net_cash_flow`, donc le seul qui puisse prouver que le
# repli fonctionne encore. Le supprimer laisserait un chemin de code non
# couvert le jour où une donnée ancienne réapparaîtrait.
FIXTURE_BEFORE = _FIXTURES / "transactions_2026_08_22.json"

# Valorisation de production du 2026-08-21 : `totals.current_value_eur`.
VALUATION_DATE = date(2026, 8, 21)
CURRENT_VALUE_EUR = 217.21106417798978


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def transactions() -> list[dict[str, Any]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def transactions_before_correction() -> list[dict[str, Any]]:
    return json.loads(FIXTURE_BEFORE.read_text(encoding="utf-8"))


def _flows_with_terminal() -> list[tuple[date, float]]:
    """Les 21 flux réels, plus la valorisation du 2026-08-21."""
    flows, reason, _ = portfolio_cash_flows(transactions())
    assert reason is None
    return flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)]


# --- Le solveur, sur des cas calculables à la main ---------------------------


def test_a_ten_percent_year_is_ten_percent():
    """100 € placés, 110 € un an plus tard, jour pour jour."""
    rate, reason = xirr([(date(2025, 1, 1), -100.0), (date(2026, 1, 1), 110.0)])
    assert reason is None
    # 365 jours exactement entre les deux : la convention ACT/365F rend 10 %.
    assert abs(rate - 0.10) < 1e-9


def test_a_doubling_over_half_a_year_annualises_above_one_hundred_percent():
    """×2 en 182 jours -> ~303 %, et c'est le piège de l'annualisation.

    Le taux n'est pas 100 % : annualiser un doublement semestriel donne
    `2^(365/182) - 1`. Le test existe pour que « le chiffre paraît énorme » ne
    soit jamais pris pour un bug.
    """
    rate, reason = xirr([(date(2026, 1, 1), -100.0), (date(2026, 7, 2), 200.0)])
    assert reason is None
    expected = 2.0 ** (365.0 / 182.0) - 1.0
    assert abs(rate - expected) < 1e-6
    assert rate > 3.0


def test_the_npv_at_the_solved_rate_is_zero():
    """La définition même, vérifiée sur les flux réels.

    C'est le seul contrôle qui ne dépend d'aucune valeur attendue : si la VAN
    au taux trouvé n'est pas nulle, le taux n'est pas une racine, quel que soit
    le nombre affiché.
    """
    flows, reason, _ = portfolio_cash_flows(transactions())
    assert reason is None
    flows = flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)]
    rate, reason = xirr(flows)
    assert reason is None
    residual = npv(rate, sorted(flows, key=lambda f: f[0]))
    assert abs(residual) < 1e-9


def test_the_real_book_yields_forty_seven_point_six_eight_percent():
    """47,68 % sur 171 jours — et non les 30,83 % de la Phase 0.

    L'écart avec la Phase 0 n'est pas une correction de méthode : ce sont onze
    transactions de plus, dont l'achat de TMDX à +26,1 % en seize jours. Le
    47,70 % qu'affichait ce test jusqu'ici était le taux des montants
    RECONSTRUITS ; celui-ci est le taux des montants du RELEVÉ.
    """
    flows, _, _ = portfolio_cash_flows(transactions())
    payload = build_payload(
        flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)],
        valuation_date=VALUATION_DATE,
    )
    assert round(payload["xirr"] * 100, 2) == 47.68
    assert payload["xirr_window_days"] == 171
    assert payload["xirr_first_cash_flow"] == "2026-03-03"
    assert payload["xirr_cash_flows"] == 22
    assert payload["xirr_day_count"] == DAY_COUNT_CONVENTION
    assert payload["xirr_unavailable_reason"] is None


def test_xirr_and_total_pnl_pct_are_not_the_same_question():
    """47,68 % contre 17,33 % : un facteur 2,75, et les deux sont justes.

    `total_pnl_pct` traite un euro de mars comme un euro d'août. C'est
    exactement ce que XIRR refuse de faire. Servir l'un À LA PLACE de l'autre
    serait le vrai défaut ; le test verrouille qu'ils diffèrent, pas qu'ils se
    rejoignent.
    """
    flows, _, _ = portfolio_cash_flows(transactions())
    rate, _ = xirr(flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)])
    total_pnl_pct = 32.22212045153779 / 185.93937180426474
    assert round(total_pnl_pct * 100, 2) == 17.33
    assert round(rate / total_pnl_pct, 2) == 2.75


# --- Le périmètre des flux : là où le chiffre se gagne ou se perd ------------


def test_deposits_are_excluded_and_it_changes_the_answer():
    """5 versements, 180,71 € écartés — et le XIRR n'est pas le même.

    Un versement alimente le compte ; il n'achète rien. Le compter comme flux
    sortant ferait porter au rendement des TITRES l'argent qui n'a pas encore
    été placé. Le test mesure l'écart plutôt que d'affirmer la règle : compter
    les versements ferait tomber le taux de 47,68 % à un chiffre bien plus bas,
    pour une raison qui n'est pas une décision d'investissement.
    """
    txs = transactions()
    flows, _, _ = portfolio_cash_flows(txs)
    assert len(flows) == 21
    assert len([t for t in txs if t["transaction_type"] == "DEPOSIT"]) == 5

    # La variante fautive, calculée ici pour être comparée et jamais servie.
    with_deposits = list(flows)
    for t in txs:
        if t["transaction_type"] == "DEPOSIT":
            with_deposits.append(
                (
                    date.fromisoformat(t["date"]),
                    -t["net_cash_flow"] * (t["fx_rate_to_eur"] or 1.0),
                )
            )
    good, _ = xirr(flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)])
    bad, _ = xirr(with_deposits + [(VALUATION_DATE, CURRENT_VALUE_EUR)])
    assert round(good * 100, 2) == 47.68
    # Nettement plus bas, sans qu'aucune décision de placement n'ait changé.
    assert bad < good - 0.20


def test_the_amount_is_read_from_net_cash_flow_and_not_rebuilt():
    """Le montant servi est celui du RELEVÉ, pas celui de la formule.

    Le contrôle porte sur la #21, l'ordre où les deux diffèrent le plus :
    9,2024156 x 4,88 - 1,15 = **43,757788 USD** calculés, contre **43,75**
    débités. Un test qui ne regarderait qu'un ordre où les deux coïncident ne
    prouverait rien — il passerait dans les deux régimes.
    """
    txs = transactions()
    assert [t["id"] for t in txs if t.get("net_cash_flow") is None] == []

    flows, _, without_ncf = portfolio_cash_flows(txs)
    assert without_ncf == 0

    fx = 0.8652499723827028
    ventes = sorted(a for when, a in flows if when == date(2026, 8, 6))
    # Deux ventes VOXR le même jour : la #22 à net négatif, la #21 positive.
    assert len(ventes) == 2
    assert ventes[1] / fx == pytest.approx(43.75, abs=1e-12)
    # Ce que la reconstruction aurait donné, calculé ici pour être comparé et
    # jamais servi : l'écart est réel, il n'est pas de l'arrondi flottant.
    assert 9.2024156 * 4.88 - 1.15 == pytest.approx(43.757788, abs=1e-6)
    # La #22 aussi : -1,12 débité contre -1,119970 calculé.
    assert ventes[0] / fx == pytest.approx(-1.12, abs=1e-12)


def test_reading_the_column_moves_the_rate_by_two_hundredths_of_a_point():
    """47,7033 % -> 47,6827 %, et QUATRE ordres expliquent tout l'écart.

    Mesuré : #21 (-0,0078 USD), #10 (-0,0035), #22 (-0,0000300) et #3
    (-0,0001). Les douze autres ordres tombent au bruit flottant. Le test
    reconstruit la variante à la main plutôt que d'affirmer la règle : c'est
    l'écart qui est la mesure, pas le taux servi tout seul.
    """
    txs = transactions()
    terminal = [(VALUATION_DATE, CURRENT_VALUE_EUR)]

    lu, _, _ = portfolio_cash_flows(txs)
    apres, _ = xirr(lu + terminal)
    assert apres == pytest.approx(0.4768267696002889, abs=1e-12)

    # La variante RECONSTRUITE, montée ici pour être comparée et jamais servie.
    rebati = [dict(t) for t in txs]
    for t in rebati:
        if t["transaction_type"] in ("BUY", "SELL"):
            t["net_cash_flow"] = None
    flux_rebati, _, sans = portfolio_cash_flows(rebati)
    assert sans == 17  # tous les ordres, donc le repli couvre bien BUY et SELL
    avant, _ = xirr(flux_rebati + terminal)
    assert avant == pytest.approx(0.4770327117617491, abs=1e-12)

    assert round((apres - avant) * 100, 4) == -0.0206

    # Les quatre contributeurs, remis un par un : ils expliquent l'écart à
    # 99,998 %. Le reste est le dernier bit des douze autres ordres.
    partiel = [dict(t) for t in txs]
    for t in partiel:
        if t["transaction_type"] in ("BUY", "SELL") and t["id"] not in (21, 10, 22, 3):
            t["net_cash_flow"] = None
    flux_partiel, _, _ = portfolio_cash_flows(partiel)
    quatre, _ = xirr(flux_partiel + terminal)
    assert (quatre - avant) / (apres - avant) > 0.9999


def test_a_row_without_the_column_still_falls_back_and_is_counted():
    """La fixture d'AVANT la correction : quatre ordres sans `net_cash_flow`.

    #16 (TMDX), #18 (VOXR), #21 et #22. Le repli les reconstruit — les perdre
    retirerait du calcul l'achat de la plus grosse ligne du portefeuille, et le
    XIRR resterait un nombre d'apparence normale. Le compteur les nomme.
    """
    txs = transactions_before_correction()
    assert sorted(t["id"] for t in txs if t.get("net_cash_flow") is None) == [
        16,
        18,
        21,
        22,
    ]

    flows, _, without_ncf = portfolio_cash_flows(txs)
    # Le compteur servi dans le payload : c'est lui qui rend la décision
    # visible depuis l'extérieur, sans lire le code.
    assert without_ncf == 4
    assert len(flows) == 21
    by_date: dict[date, list[float]] = {}
    for when, amount in flows:
        by_date.setdefault(when, []).append(amount)
    # L'achat TMDX du 2026-08-05 : 0,9975679 x 74,01 + 1,15 = 74,98 USD.
    tmdx = [a for a in by_date[date(2026, 8, 5)] if a < 0]
    assert len(tmdx) == 1
    assert round(-tmdx[0] / 0.8671200696457407, 2) == 74.98

    # Et le taux du jeu MIXTE — 13 ordres lus, 4 reconstruits — n'est ni l'un
    # ni l'autre des deux taux purs. C'est ce qui rend le compteur utile.
    mixte, _ = xirr(flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)])
    assert mixte == pytest.approx(0.476960657812333, abs=1e-12)


def test_fees_are_inside_the_flows():
    """Les frais ont quitté la poche : un XIRR hors frais mesure un placement
    que personne n'a fait.

    Contrôle direct sur l'achat AIXA du 2026-03-10 : 16,00 € de brut, 1,00 € de
    frais, donc un flux de -17,00 € et pas de -16,00 €.
    """
    flows, _, _ = portfolio_cash_flows(transactions())
    aixa = [a for when, a in flows if when == date(2026, 3, 10)]
    assert len(aixa) == 1
    assert round(aixa[0], 2) == -17.00


def test_an_unknown_fx_rate_kills_the_block_instead_of_dropping_a_flow():
    """Un flux non convertible ne s'omet pas : tout le bloc devient `null`.

    L'omettre rendrait un XIRR calculé sur un portefeuille amputé — plus haut
    ou plus bas que le vrai selon le signe du flux manquant, et rien ne le
    dirait. C'est la doctrine `null ≠ 0` appliquée à un périmètre.
    """
    broken = [dict(t) for t in transactions()]
    for t in broken:
        if t["id"] == 16:
            t["fx_rate_to_eur"] = None
    flows, reason, _ = portfolio_cash_flows(broken)
    assert flows == []
    assert reason == "fx_unknown"


def test_a_deposit_without_fx_does_not_kill_the_block():
    """Un versement est écarté AVANT le contrôle de change.

    Sinon un `DEPOSIT` mal renseigné annulerait un XIRR auquel il ne participe
    même pas — une panne qui vient d'une ligne hors périmètre est la plus
    difficile à diagnostiquer.
    """
    broken = [dict(t) for t in transactions()]
    for t in broken:
        if t["transaction_type"] == "DEPOSIT":
            t["fx_rate_to_eur"] = None
    flows, reason, _ = portfolio_cash_flows(broken)
    assert reason is None
    assert len(flows) == 21


# --- Ce que le module REFUSE de dire ----------------------------------------


def test_no_cash_flow_is_a_reason_and_not_a_zero():
    rate, reason = xirr([])
    assert rate is None
    assert reason == REASON_NO_CASH_FLOW


def test_only_purchases_has_no_root_and_says_so():
    """Acheter sans jamais rien récupérer : pas de changement de signe.

    Sans le test `npv(bas) * npv(haut) > 0`, la bissection convergerait vers
    une borne et la servirait comme une solution — un -99,99 % d'apparence
    sérieuse.
    """
    rate, reason = xirr(
        [(date(2026, 1, 1), -100.0), (date(2026, 3, 1), -50.0)]
    )
    assert rate is None
    assert reason == REASON_NO_SIGN_CHANGE


def test_everything_on_one_day_has_no_annualised_rate():
    """Durée d'exposition nulle : le taux annualisé n'existe pas.

    Ce n'est pas 0 %, c'est indéfini — et la distinction est la raison d'être
    du champ `xirr_unavailable_reason`.
    """
    rate, reason = xirr(
        [(date(2026, 5, 5), -100.0), (date(2026, 5, 5), 120.0)]
    )
    assert rate is None
    assert reason == REASON_SINGLE_DATE


def test_a_total_loss_is_a_negative_rate_and_not_a_refusal():
    """Contrôle positif du refus précédent : une perte se CALCULE.

    100 € placés, 1 € récupéré un an plus tard -> -99 %. Le module ne refuse
    pas les mauvaises nouvelles, il refuse les questions sans réponse.
    """
    rate, reason = xirr([(date(2025, 1, 1), -100.0), (date(2026, 1, 1), 1.0)])
    assert reason is None
    assert round(rate, 4) == -0.99


# --- L'oracle externe : pyxirr contre la bissection maison -------------------


def test_the_bisection_matches_pyxirr_on_the_26_real_flows():
    """Le juge externe, sur les flux réels. `rel=1e-6`, obtenu à ~1e-16.

    Une implémentation maison a besoin d'un juge qui ne partage pas ses bugs.
    pyxirr est celui du marché — même convention `ACT/365F` qu'Excel — et
    **c'est une dépendance de TEST**, déclarée dans `requirements-dev.txt` et
    absente de `requirements.txt`. C'est tout l'objet de la décision D5 :
    l'image de production ne porte pas d'extension Rust pour vingt lignes de
    bissection.

    `importorskip` plutôt qu'un import nu : sur un venv qui n'a pas rejoué
    `requirements-dev.txt`, un skip se voit dans le récapitulatif alors qu'une
    erreur d'import ferait tomber tout le fichier — y compris les tests qui
    n'ont rien à voir avec l'oracle. La DÉCLARATION, elle, est verrouillée par
    le test suivant, qui ne skippe jamais.
    """
    pyxirr = pytest.importorskip(
        "pyxirr",
        reason="oracle de test — `pip install -r requirements-dev.txt`",
    )
    flows = _flows_with_terminal()
    ours, reason = xirr(flows)
    assert reason is None

    theirs = pyxirr.xirr([when for when, _ in flows], [amount for _, amount in flows])
    assert theirs == pytest.approx(ours, rel=1e-6)
    # Mesuré : 2,6e-11 d'écart absolu sur un taux de 0,477, soit 5,5e-11 en
    # relatif — quatre ordres de grandeur sous la tolérance demandée. Le
    # plancher est posé à 1e-9 et pas plus bas : pyxirr s'arrête sur sa propre
    # tolérance de Newton, et exiger l'égalité au bit ferait échouer ce test
    # sur un changement de version de l'oracle, pas sur une régression de notre
    # solveur.
    assert abs(theirs - ours) < 1e-9


def test_the_bisection_matches_pyxirr_on_the_edge_cases_too():
    """Un oracle qui ne juge qu'un cas ne juge rien.

    Trois formes que le portefeuille réel ne porte pas : une perte quasi
    totale (le solveur s'approche de sa borne basse), un rendement à trois
    chiffres (fenêtre courte, annualisation violente), et une série longue de
    flux mensuels — le cas d'un DCA de plusieurs années, que le portefeuille
    n'a pas encore.
    """
    pyxirr = pytest.importorskip(
        "pyxirr",
        reason="oracle de test — `pip install -r requirements-dev.txt`",
    )
    cases = {
        "perte quasi totale": [
            (date(2025, 1, 1), -1000.0),
            (date(2026, 1, 1), 3.0),
        ],
        "fenetre courte": [
            (date(2026, 6, 1), -100.0),
            (date(2026, 7, 15), 130.0),
        ],
        "DCA de trois ans": [
            (date(2023, 1, 5 + (i % 20)), -150.0) for i in range(36)
        ]
        + [(date(2026, 1, 5), 7000.0)],
    }
    for label, flows in cases.items():
        ours, reason = xirr(flows)
        assert reason is None, label
        theirs = pyxirr.xirr(
            [when for when, _ in flows], [amount for _, amount in flows]
        )
        assert theirs == pytest.approx(ours, rel=1e-6), label


def test_pyxirr_is_declared_for_tests_only_and_never_for_production():
    """La séparation qui donne son sens à D5, verrouillée.

    Ce test ne skippe jamais : il lit les fichiers d'épingles, pas le paquet.
    Le jour où `pyxirr` entre dans `requirements.txt` ou dans un module
    `app/`, l'image de production se met à exiger un binaire compilé pour un
    chemin de code qui n'existe pas.
    """
    root = Path(__file__).resolve().parent.parent
    prod = (root / "requirements.txt").read_text(encoding="utf-8")
    dev = (root / "requirements-dev.txt").read_text(encoding="utf-8")

    assert "pyxirr" in dev
    assert "pyxirr" not in prod

    # On cherche un IMPORT, pas la chaîne : `app/services/xirr.py` nomme pyxirr
    # dans son docstring pour expliquer pourquoi il ne l'utilise pas, et un
    # test qui interdirait d'en parler interdirait d'en documenter le refus.
    offenders = [
        str(path.relative_to(root)).replace("\\", "/")
        for path in (root / "app").rglob("*.py")
        if re.search(r"^\s*(import\s+pyxirr|from\s+pyxirr\b)", path.read_text(encoding="utf-8"), re.M)
    ]
    assert offenders == [], f"pyxirr importé côté production : {offenders}"

    # Contrôle du contrôle : la mention en docstring existe bel et bien, donc
    # la regex ci-dessus fait la différence entre parler et importer.
    assert "pyxirr" in (root / "app" / "services" / "xirr.py").read_text(
        encoding="utf-8"
    )


# --- Les champs demandés en revue -------------------------------------------


def test_the_payload_says_the_rate_is_annualized_and_warns_under_a_year():
    """`xirr: 0.477` se lit « 47,7 % PAR AN », pas « 47,7 % sur la période ».

    Sur 171 jours, la seconde lecture serait fausse d'un facteur 2,8. Le
    payload le dit au lieu de compter sur le nom du champ.
    """
    totals = _summary()["totals"]
    assert totals["xirr_annualized"] is True
    assert totals["xirr_horizon_warning"] is True
    assert totals["xirr_horizon_warning_below_days"] == 365
    assert totals["xirr_window_days"] == 171


def test_the_horizon_warning_falls_once_the_window_covers_a_year():
    """Contrôle positif : au-delà d'un an, l'annualisation cesse d'extrapoler.

    Sans ce test, `horizon_warning: true` serait indiscernable d'une constante.
    """
    payload = build_payload(
        [(date(2024, 1, 1), -100.0), (date(2026, 1, 1), 150.0)],
        valuation_date=date(2026, 1, 1),
    )
    assert payload["xirr_window_days"] == 731
    assert payload["xirr_horizon_warning"] is False
    assert payload["xirr_annualized"] is True


def test_the_payload_counts_the_amounts_it_had_to_rebuild():
    """Un seul compteur, et il dit maintenant l'inverse de ce qu'il disait.

    `xirr_amounts_reconstructed` a été RETIRÉ (§8) : il valait toujours le
    nombre d'ordres, la reconstruction étant systématique par politique, donc
    il ne pouvait prendre qu'une valeur. Celui qui reste porte exactement ce
    sens depuis §10.13 — **combien de montants ont dû être reconstruits faute
    de colonne** — et il peut, lui, prendre toutes ses valeurs.

    Il vaut `0` : les 21 flux viennent du relevé. Le tenir à `0` est ce qui
    donne son sens au taux servi, et c'est la garde de `#75` qui l'y tient.
    """
    totals = _summary()["totals"]
    assert "xirr_amounts_reconstructed" not in totals
    assert totals["xirr_amounts_without_net_cash_flow"] == 0
    assert totals["xirr_cash_flows"] == 22  # + la valorisation finale

    # Le même payload sur le jeu d'AVANT la correction : le compteur remonte
    # à 4. Un compteur qui ne peut plus bouger ne prouverait rien.
    avant = _summary(txs=transactions_before_correction())["totals"]
    assert avant["xirr_amounts_without_net_cash_flow"] == 4


def test_there_is_exactly_one_field_for_the_number_of_days():
    """Pas de `days` à côté de `xirr_window_days`.

    Deux noms pour un même nombre divergent le jour où l'un des deux change de
    règle — et un XIRR n'expose que son taux, donc rien ne signalerait l'écart.
    La revue demandait `days` ; le champ existait déjà sous son nom complet.
    """
    totals = _summary()["totals"]
    day_fields = [
        key
        for key in totals
        if key.endswith("_days") and "horizon" not in key and key.startswith("xirr")
    ]
    assert day_fields == ["xirr_window_days"]
    assert "days" not in totals


# --- Le payload de `/summary`, bout en bout ---------------------------------


class _FakeYFinance:
    def __init__(self, prices: dict[str, float]) -> None:
        self._prices = prices

    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        return []  # aucune division autour de l'instant lu (D140)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        if symbol == "CRWD":
            return {"2026-07-02 00:00:00-04:00": 4.0}
        return {}

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        """Détachements RÉELS servis par yfinance sur la fenêtre du
        portefeuille. Un double sans cette méthode ferait servir
        `dividends_native: null` partout, et les totaux EUR tomberaient pour
        une raison sans rapport avec ce que ces tests vérifient."""
        return dict(_REAL_DIVIDENDS.get(symbol, {}))

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        if symbol not in self._prices:
            raise RuntimeError(f"pas de cotation pour {symbol}")
        return {
            "regularMarketPrice": self._prices[symbol],
            # 2026-08-21T20:00:02Z — le `regularMarketTime` RÉELLEMENT servi par la
            # production pour la clôture qui porte ces prix. La valeur
            # précédente (1787515202) datait du 2026-08-23, soit deux jours
            # APRÈS la valorisation que ces fixtures annoncent : invisible
            # tant que le XIRR se datait du calendrier, contradictoire dès
            # qu'il se date des prix (§8).
            "regularMarketTime": 1787342402,
            "marketState": "CLOSED",
        }


# Calendrier de détachements réellement servi par yfinance pour ces symboles.
# Seules les dates postérieures au 2026-01-01 sont conservées : les tests ne
# regardent que la fenêtre du portefeuille, et un historique complet (154
# lignes sur EOG) noierait la fixture.
_REAL_DIVIDENDS: dict[str, dict[str, float]] = {
    "RIO": {"2026-03-06 00:00:00-05:00": 2.54, "2026-08-14 00:00:00-04:00": 2.11},
    "EOG": {
        "2026-01-16 00:00:00-05:00": 1.02,
        "2026-04-16 00:00:00-04:00": 1.02,
        "2026-07-17 00:00:00-04:00": 1.02,
    },
    "AIXA.DE": {"2026-05-14 00:00:00+02:00": 0.15},
    "VOXR": {"2026-03-31 00:00:00-04:00": 0.015, "2026-06-30 00:00:00-04:00": 0.015},
    "NVO": {"2026-03-30 00:00:00-04:00": 1.275, "2026-08-17 00:00:00-04:00": 0.579},
    # CRWD et TMDX n'ont JAMAIS versé de dividende : le dict vide est une
    # information, pas une lacune de la fixture.
    "CRWD": {},
    "TMDX": {},
}


class _FakeFX:
    async def get_eurusd_snapshot(self) -> dict[str, Any]:
        return {"rate": 1.167815, "as_of": "2026-08-21T21:29:29+00:00"}

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return 1.0 / eurusd if eurusd else None


class _FakeDB:
    def __init__(self, txs: list[dict[str, Any]]) -> None:
        self._txs = txs

    async def execute(self, _stmt: Any) -> "_FakeDB":
        return self

    def scalars(self) -> "_FakeDB":
        return self

    def mappings(self) -> "_NoUniverseRows":
        """`/summary` lit aussi `universe.sector`, en UNE requête de plus.

        Le double implémente donc les deux chemins de résultat : `.scalars()`
        pour les transactions, `.mappings()` pour les secteurs. Un double qui
        n'a pas les méthodes de ce qu'il remplace ferait passer les tests pour
        une raison sans rapport avec ce qu'ils vérifient — la leçon déjà écrite
        ici même sur `get_dividends`.
        """
        return _NoUniverseRows()

    def all(self) -> list[Any]:
        return [_Row(tx) for tx in self._txs]


class _NoUniverseRows:
    """Aucune ligne d'univers servie : le résumé sort 100 % « inconnu ».

    C'est un état RÉEL et servi, pas une panne du double : un portefeuille dont
    aucune ligne n'est classée obtient `by_sector: {}` et `unknown.pct: 1.0`.
    Le bloc sectoriel lui-même est exercé sur des secteurs réels dans
    `tests/test_sector_exposure.py` ; ici, il doit seulement ne rien casser.
    """

    def all(self) -> list[dict[str, Any]]:
        return []


class _Row:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


_PROD_PRICES = {"RIO": 105.30, "AIXA.DE": 37.69, "EOG": 153.05, "TMDX": 94.77}


def _summary(
    txs: list[dict[str, Any]] | None = None,
    prices=None,
    *,
    valuation_date: date | None = None,
) -> dict[str, Any]:
    service = PortfolioService(
        cache=None,
        fx=_FakeFX(),
        yfinance=_FakeYFinance(_PROD_PRICES if prices is None else prices),
    )
    return run(
        service.get_portfolio_summary(
            _FakeDB(transactions() if txs is None else txs),
            valuation_date=valuation_date or VALUATION_DATE,
        )
    )


def test_the_summary_serves_the_xirr_with_its_window():
    """Le taux ne part jamais seul : la fenêtre voyage avec lui.

    Sur 171 jours, l'annualisation extrapole un demi-exercice sur douze mois.
    Un 47,68 % servi sans `xirr_window_days` serait spectaculaire et fragile.
    """
    totals = _summary()["totals"]
    assert round(totals["xirr"] * 100, 2) == 47.68
    assert totals["xirr_window_days"] == 171
    assert totals["xirr_valuation_date"] == "2026-08-21"
    assert totals["xirr_cash_flows"] == 22
    assert "171 jours" in totals["xirr_annualisation_caveat"]
    # `total_pnl_pct` RESTE : deux questions, deux champs.
    assert round(totals["total_pnl_pct"] * 100, 2) == 17.33


def test_the_terminal_flow_is_the_total_the_payload_already_serves():
    """La valeur finale du XIRR est `totals.current_value_eur`, pas un total
    recalculé à côté.

    Deux totaux calculés séparément divergeraient le jour où l'un change de
    règle de valorisation — et le XIRR le masquerait, puisqu'il n'expose que
    son taux.
    """
    payload = _summary()
    flows, _, _ = portfolio_cash_flows(transactions())
    rate, _ = xirr(flows + [(VALUATION_DATE, payload["totals"]["current_value_eur"])])
    assert abs(rate - payload["totals"]["xirr"]) < 1e-12


def test_an_empty_portfolio_serves_null_with_a_reason():
    """Portefeuille vide : `xirr: null`, `reason: no_cash_flow`. Jamais 0 %."""
    totals = _summary(txs=[])["totals"]
    assert totals["xirr"] is None
    assert totals["xirr_unavailable_reason"] == REASON_NO_CASH_FLOW


def test_open_lines_with_no_price_refuse_rather_than_ignore_them():
    """Des positions ouvertes mais aucune valorisée : `no_valuation`.

    Calculer sans le flux terminal rendrait le XIRR des seuls ordres bouclés —
    un chiffre plausible qui traite les lignes encore détenues comme si elles
    ne valaient rien. C'est le refus le plus important du bloc.
    """
    totals = _summary(prices={})["totals"]
    assert totals["current_value_eur"] is None
    assert totals["xirr"] is None
    assert totals["xirr_unavailable_reason"] == REASON_NO_VALUATION


def test_a_fully_closed_portfolio_still_has_a_rate():
    """Contrôle positif du refus ci-dessus : plus aucune ligne ouverte, mais un
    XIRR calculable.

    `current_value_eur` vaut `null` dans les deux cas ; ce qui les distingue
    est la présence de positions ouvertes, pas le total. Sans cette distinction
    un portefeuille intégralement soldé — le cas normal après une sortie —
    perdrait son rendement.
    """
    txs = [
        {
            "id": 1,
            "date": "2026-01-05",
            "transaction_type": "BUY",
            "ticker": "EOG",
            "quantity": 1.0,
            "unit_price": 100.0,
            "currency": "EUR",
            "fees": 0.0,
            "fx_rate_to_eur": 1.0,
        },
        {
            "id": 2,
            "date": "2026-07-05",
            "transaction_type": "SELL",
            "ticker": "EOG",
            "quantity": 1.0,
            "unit_price": 120.0,
            "currency": "EUR",
            "fees": 0.0,
            "fx_rate_to_eur": 1.0,
        },
    ]
    totals = _summary(txs=txs, prices={})["totals"]
    assert totals["current_value_eur"] is None
    assert totals["xirr_unavailable_reason"] is None
    assert totals["xirr"] > 0.4


def test_the_shape_version_keeps_moving_with_the_shape():
    # Le nom dit le contrat : ce test SUIT le numéro. v13 depuis que
    # `cash_diagnostics` porte les jambes de change (D65-2a).
    assert _summary()["shape_version"] == "v19"


# --- §8 : le XIRR se date des PRIX, jamais du calendrier ---------------------


def test_the_valuation_date_is_the_price_date_and_not_the_calendar_day():
    """Appelé un dimanche, le payload se date du vendredi qui porte ses prix.

    C'est le défaut corrigé au §8 : `xirr_valuation_date` valait la date UTC du
    jour, alors que la valeur terminale — `current_value_eur` — vient de la
    dernière séance close. Le numérateur était figé, le dénominateur avançait.
    """
    totals = _summary(valuation_date=date(2026, 8, 23))["totals"]
    assert totals["xirr_valuation_date"] == "2026-08-21"
    assert totals["xirr_window_days"] == 171
    assert round(totals["xirr"] * 100, 2) == 47.68


def test_the_rate_does_not_move_when_only_the_calendar_moves():
    """Le test que la revue demandait : mêmes prix, trois jours calendaires.

    Avant correctif, ces trois appels rendaient 47,70 %, 46,82 % et 44,73 % —
    un portefeuille strictement immobile perdait **2,97 points** en une semaine
    de marché fermé. Le taux doit être fonction des prix servis et d'eux seuls,
    sans quoi deux lectures d'un même écran donnent deux chiffres.
    """
    seen = [
        _summary(valuation_date=day)["totals"]
        for day in (date(2026, 8, 21), date(2026, 8, 23), date(2026, 8, 28))
    ]
    assert {t["xirr"] for t in seen} == {seen[0]["xirr"]}
    assert {t["xirr_window_days"] for t in seen} == {171}
    assert {t["xirr_valuation_date"] for t in seen} == {"2026-08-21"}
    # Le caveat porte le même nombre : il est construit depuis la fenêtre, pas
    # recopié — un texte qui divergerait du champ serait le pire des deux.
    assert all("171 jours" in t["xirr_annualisation_caveat"] for t in seen)


def test_the_priced_date_is_the_LATEST_stamp_and_falls_back_when_there_is_none():
    """`max`, pas `min` — et un repli explicite plutôt qu'une date inventée.

    `min` serait tiré en arrière par la ligne la plus en retard, donc
    raccourcirait la fenêtre, donc **gonflerait** le taux annualisé. Entre deux
    approximations on prend celle qui ne flatte pas.
    """
    fallback = date(2026, 8, 23)
    lines = [
        {"price_priced_at": "2026-08-19T20:00:02Z"},
        {"price_priced_at": "2026-08-21T15:35:43Z"},
        {"price_priced_at": None},
    ]
    assert priced_valuation_date(lines, fallback=fallback) == date(2026, 8, 21)
    # Aucune ligne datée : le repli, jamais un `min` sur un ensemble vide.
    assert priced_valuation_date([{"price_priced_at": None}], fallback=fallback) == fallback
    assert priced_valuation_date([], fallback=fallback) == fallback
    # Un horodatage illisible n'entre pas dans le maximum et ne lève pas.
    assert (
        priced_valuation_date(
            [{"price_priced_at": "pas une date"}, {"price_priced_at": "2026-08-20T20:00:00Z"}],
            fallback=fallback,
        )
        == date(2026, 8, 20)
    )
