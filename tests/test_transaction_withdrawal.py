"""Tests du cinquième type de transaction — le RETRAIT d'espèces.

La Phase 0 (`docs/phase0/retrait-multidevise.md`) a mesuré le manque : le
modèle ne proposait que `BUY` / `SELL` / `DIVIDEND` / `DEPOSIT`, et des retraits
réels existaient, **en EUR et en USD**. `type="RETRAIT"` sortait en 422 sur les
deux routes, et le contournement naturel — un dépôt négatif — était fermé
explicitement (« un retrait n'est pas un versement négatif »).

## La règle de signe, et pourquoi elle est celle-là

**Le montant saisi est POSITIF ; c'est le TYPE qui porte le sens sortant.**
Strictement symétrique de `DEPOSIT`. L'alternative — un `net_cash_flow` négatif
comme sur un achat — ferait dépendre le sens d'un caractère au lieu d'un mot,
et une faute de signe deviendrait indiscernable d'un versement.

## Les sept consommateurs, et ce que chacun doit faire d'un retrait

| # | consommateur | attendu | le test qui le prouve |
|---|---|---|---|
| 1 | `compute_positions` | **aucune position**, écarté AVANT le groupement | `test_a_withdrawal_creates_NO_position_at_all` |
| 2 | `portfolio_cash_flows` / XIRR | **exclu**, comme `DEPOSIT` | `test_the_xirr_is_byte_identical_with_and_without_the_withdrawals` + `test_counting_the_withdrawal_in_the_xirr_would_move_the_rate` |
| 3 | `compute_fee_summary` | **aucun ordre, aucun brut** | `test_a_withdrawal_is_not_an_order_and_carries_no_gross` |
| 4 | `compute_cash` | **non soustrait**, et `cash_eur` reste `null` | `test_the_cash_components_are_untouched_by_a_withdrawal` + `test_subtracting_the_withdrawals_would_move_the_balance_AWAY_from_reality` |
| 5 | `compute_dca` | **inchangé** : un retrait n'est pas un versement | `test_the_dca_cadence_is_unchanged_by_a_withdrawal` |
| 6 | `build_history` | **aucun effet** sur la courbe | `test_a_withdrawal_adds_no_line_to_the_value_curve` |
| 7 | splits / dividendes | **jamais envoyé à yfinance** | `test_the_withdrawal_ticker_never_reaches_a_market_data_source` |

Les deux qui ignorent « en silence » sont le **2** et le **4**. Pour eux, un
test qui constate qu'ils n'explosent pas ne prouverait rien : chacun porte donc
**deux** tests — l'un montrant que le chiffre servi est inchangé, l'autre
chiffrant ce que compter le retrait ferait, pour que l'exclusion soit un choix
mesuré et non un accident de formulation.

## Ce qui n'est PAS ici

La **conversion de devise** (EUR↔USD interne au courtier) reste hors périmètre
— c'est le terme DOMINANT de l'écart de cash (~219 $ contre 52,53 € pour les
retraits), et un chantier à lui seul. `CURRENCY_CONVERSION` reste donc dans
`UNREPRESENTABLE_MOVEMENTS`, et `cash_eur` reste `null`.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.routes.portfolio import (
    CASH_TICKER,
    TRANSACTION_TYPES,
    TransactionIn,
    TransactionRestoreIn,
)
from app.services.portfolio_cash import (
    REASON_UNREPRESENTABLE,
    UNREPRESENTABLE_MOVEMENTS,
    compute_cash,
)
from app.services.portfolio_dca import compute_dca
from app.services.portfolio_engine import (
    compute_fee_summary,
    compute_positions,
    portfolio_cash_flows,
)
from app.services.portfolio_history import REASON_NO_TRANSACTION, build_history
from app.services.xirr import xirr

_FIXTURES = Path(__file__).parent / "fixtures" / "portfolio"
# L'état réel de la table : les quatre `net_cash_flow` du relevé sont posés.
FIXTURE = _FIXTURES / "transactions_2026_08_23.json"

# Valorisation de production du 2026-08-21, celle des tests XIRR.
VALUATION_DATE = date(2026, 8, 21)
CURRENT_VALUE_EUR = 217.21106417798978

# --- LES DEUX RETRAITS RÉELS, relevés le 2026-07-16 --------------------------
# Mesurés en Phase 0 et déjà présents dans `tests/test_portfolio_cash.py` sous
# leur équivalent euro : −18,83 € et −33,70 €, soit −52,53 €.
#
# Ils sont écrits ici avec la règle de signe du type : **montants POSITIFS**.
# Le second est en dollars, au change du jour (1,14666 EUR/USD).
WITHDRAWAL_EUR_AMOUNT = 18.83
WITHDRAWAL_USD_AMOUNT = 38.65
WITHDRAWAL_USD_FX = 1 / 1.14666

REAL_WITHDRAWALS: list[dict[str, Any]] = [
    {
        "id": 101,
        "date": "2026-07-16",
        "transaction_type": "WITHDRAWAL",
        "ticker": CASH_TICKER,
        "currency": "EUR",
        "quantity": None,
        "unit_price": None,
        "fees": 0.0,
        "net_cash_flow": WITHDRAWAL_EUR_AMOUNT,
        "fx_rate_to_eur": 1.0,
        "fx_rate_source": "auto",
        "dividend_amount": None,
    },
    {
        "id": 102,
        "date": "2026-07-16",
        "transaction_type": "WITHDRAWAL",
        "ticker": CASH_TICKER,
        "currency": "USD",
        "quantity": None,
        "unit_price": None,
        "fees": 0.0,
        "net_cash_flow": WITHDRAWAL_USD_AMOUNT,
        "fx_rate_to_eur": WITHDRAWAL_USD_FX,
        "fx_rate_source": "auto",
        "dividend_amount": None,
    },
]


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def transactions() -> list[dict[str, Any]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def book_with_withdrawals() -> list[dict[str, Any]]:
    """Le livre réel, plus les deux retraits réels, triés par date."""
    rows = transactions() + [dict(w) for w in REAL_WITHDRAWALS]
    return sorted(rows, key=lambda r: r["date"])


def _withdrawal(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "date": "2026-07-16",
        "transaction_type": "WITHDRAWAL",
        "currency": "EUR",
        "net_cash_flow": WITHDRAWAL_EUR_AMOUNT,
    }
    payload.update(overrides)
    return payload


# =============================================================================
# 1. LE TYPE EXISTE ET SE SAISIT
# =============================================================================


def test_withdrawal_is_a_known_type() -> None:
    assert "WITHDRAWAL" in TRANSACTION_TYPES


def test_a_withdrawal_in_euros_is_accepted() -> None:
    """Le premier des deux retraits réels du 2026-07-16."""
    tx = TransactionIn(**_withdrawal())
    assert tx.transaction_type == "WITHDRAWAL"
    assert tx.currency == "EUR"
    assert tx.net_cash_flow == WITHDRAWAL_EUR_AMOUNT


def test_a_withdrawal_in_dollars_keeps_its_own_currency_and_its_own_rate() -> None:
    """Le second retrait réel du même jour, en dollars.

    C'est le cas que l'option (a) de la Phase 0 — « retrait en EUR seulement »
    — aurait laissé non saisissable, alors que le versement en USD, lui, était
    déjà stocké et servi. La devise n'a demandé AUCUN travail : `currency` et
    `fx_rate_to_eur` sont sur la ligne depuis l'origine.
    """
    tx = TransactionIn(
        **_withdrawal(
            currency="USD",
            net_cash_flow=WITHDRAWAL_USD_AMOUNT,
            fx_rate_to_eur=WITHDRAWAL_USD_FX,
        )
    )
    assert tx.currency == "USD"
    assert tx.net_cash_flow == WITHDRAWAL_USD_AMOUNT
    # La ligne porte le taux de SON jour, pas un spot global.
    assert tx.fx_rate_to_eur == WITHDRAWAL_USD_FX
    assert round(tx.net_cash_flow * tx.fx_rate_to_eur, 2) == 33.71


def test_a_withdrawal_needs_no_ticker_and_gets_the_conventional_one() -> None:
    """Un retrait ne vend aucun titre. Même convention que le versement, pour
    la même raison : `transactions.ticker` est NOT NULL et la table peuplée
    n'est pas altérable sans Alembic."""
    assert TransactionIn(**_withdrawal()).ticker == CASH_TICKER


def test_the_case_of_the_type_is_normalised_like_the_others() -> None:
    """C'est la casse qui est indifférente, pas le vocabulaire."""
    assert TransactionIn(**_withdrawal(transaction_type="withdrawal")).ticker == (
        CASH_TICKER
    )
    assert (
        TransactionIn(**_withdrawal(transaction_type="  Withdrawal  ")).transaction_type
        == "WITHDRAWAL"
    )


def test_the_bulk_restore_model_accepts_a_withdrawal_too() -> None:
    """Une seule porte d'écriture : `TransactionRestoreIn` HÉRITE de
    `TransactionIn`, donc POST, PUT et bulk acceptent le type ensemble ou pas
    du tout. Un dump contenant un retrait doit se restaurer."""
    tx = TransactionRestoreIn(**REAL_WITHDRAWALS[1])
    assert tx.transaction_type == "WITHDRAWAL"
    assert tx.currency == "USD"


def test_a_withdrawal_in_a_third_currency_is_still_refused() -> None:
    """La conversion de devises reste hors périmètre, et la borne des deux
    devises câblées ne bouge pas : `_resolve_fx_rate` ne connaît que EUR=1,0 et
    « tout le reste au taux du dollar »."""
    with pytest.raises(ValidationError, match="devise non gérée"):
        TransactionIn(**_withdrawal(currency="GBP"))


# =============================================================================
# 2. LA RÈGLE DE SIGNE ET LES GARDES
# =============================================================================


def test_a_withdrawal_amount_is_POSITIVE_the_type_carries_the_direction() -> None:
    """Symétrique de `DEPOSIT`, et c'est la garde qui le dit.

    Le sens sortant est porté par le mot `WITHDRAWAL`, pas par un signe moins.
    Accepter un montant négatif ferait cohabiter deux conventions dans la même
    colonne — un retrait de 18,83 € s'écrirait `+18.83` ou `-18.83` selon
    l'humeur de l'appelant, et aucune somme en aval ne saurait laquelle lire.
    """
    with pytest.raises(ValidationError, match="strictement positif"):
        TransactionIn(**_withdrawal(net_cash_flow=-WITHDRAWAL_EUR_AMOUNT))


def test_a_zero_withdrawal_is_refused_too() -> None:
    """Un retrait de zéro ne retire rien : c'est une ligne sans effet qu'on ira
    chercher longtemps. Même raisonnement que `quantity` en `gt=0`."""
    with pytest.raises(ValidationError, match="strictement positif"):
        TransactionIn(**_withdrawal(net_cash_flow=0.0))


def test_a_withdrawal_needs_its_amount() -> None:
    with pytest.raises(ValidationError, match="exige net_cash_flow"):
        TransactionIn(**_withdrawal(net_cash_flow=None))


def test_a_withdrawal_carries_no_quantity_and_no_price() -> None:
    """Les accepter ferait entrer une ligne à mi-chemin entre un retrait et une
    vente, que rien en aval ne saurait interpréter."""
    with pytest.raises(ValidationError, match="ne vend rien"):
        TransactionIn(**_withdrawal(quantity=1.0))
    with pytest.raises(ValidationError, match="ne vend rien"):
        TransactionIn(**_withdrawal(unit_price=100.0))


def test_a_deposit_is_still_NOT_a_negative_withdrawal_either() -> None:
    """Non-régression sur la garde symétrique : le type retrait existe
    désormais, ce qui rend le dépôt négatif encore moins excusable."""
    with pytest.raises(ValidationError, match="pas un versement négatif"):
        TransactionIn(
            date="2026-07-16",
            transaction_type="DEPOSIT",
            currency="EUR",
            net_cash_flow=-WITHDRAWAL_EUR_AMOUNT,
        )


def test_an_unknown_type_is_STILL_rejected_and_the_message_names_the_five() -> None:
    """`RETRAIT` n'est pas devenu valide au passage : le vocabulaire reste
    fermé, et le message d'erreur énumère ce qui est accepté pour qu'une saisie
    se corrige en le lisant."""
    with pytest.raises(ValidationError) as caught:
        TransactionIn(**_withdrawal(transaction_type="RETRAIT"))
    message = str(caught.value)
    assert "type inconnu" in message
    assert "BUY, SELL, DIVIDEND, DEPOSIT, WITHDRAWAL" in message


# =============================================================================
# 3. CONSOMMATEUR 1 — compute_positions : AUCUNE position fantôme
# =============================================================================


def test_a_withdrawal_creates_NO_position_at_all() -> None:
    """Écarté AVANT le groupement, donc aucune clé, donc aucune position.

    C'était le défaut le plus grave recensé en Phase 0 : le filtre était une
    liste NOIRE (`== "DEPOSIT"`), si bien qu'un cinquième type entrait dans
    `by_ticker` et sortait une ligne « CASH / +0,00 € » dans le bloc des
    positions clôturées de la page.
    """
    computed = compute_positions(
        REAL_WITHDRAWALS
        + [
            {
                "date": "2026-07-17",
                "transaction_type": "BUY",
                "ticker": "EOG",
                "quantity": 1.0,
                "unit_price": 100.0,
                "currency": "USD",
                "fees": 1.0,
                "fx_rate_to_eur": 0.85,
            }
        ]
    )
    assert [p["ticker"] for p in computed["open_positions"]] == ["EOG"]
    assert computed["closed_positions"] == []


def test_withdrawals_alone_produce_an_empty_portfolio_not_a_ghost_one() -> None:
    assert compute_positions(REAL_WITHDRAWALS) == {
        "open_positions": [],
        "closed_positions": [],
    }


def test_the_real_positions_are_byte_identical_with_the_withdrawals_added() -> None:
    """Non-régression sur le livre RÉEL : les 26 transactions réelles, avec et
    sans les deux retraits réels, rendent exactement les mêmes positions."""
    assert compute_positions(book_with_withdrawals()) == compute_positions(
        transactions()
    )


def test_the_filter_is_a_WHITELIST_and_not_a_blacklist_of_two() -> None:
    """Le point de conception, et la raison d'être de cette PR.

    `and ttype != "WITHDRAWAL"` aurait suffi à faire passer les tests
    ci-dessus, et aurait reproduit le défaut au type suivant. Ce test le
    prouve : un sixième type INCONNU du moteur ne doit pas davantage fabriquer
    de position. Il échoue sur une liste noire, il passe sur une liste blanche.
    """
    computed = compute_positions(
        [
            {
                "date": "2026-07-16",
                "transaction_type": "CURRENCY_CONVERSION",
                "ticker": CASH_TICKER,
                "currency": "USD",
                "net_cash_flow": 100.0,
                "fx_rate_to_eur": WITHDRAWAL_USD_FX,
            }
        ]
    )
    assert computed == {"open_positions": [], "closed_positions": []}


# =============================================================================
# 4. CONSOMMATEUR 2 — XIRR : exclu EN SILENCE, et c'est CORRECT
# =============================================================================


def test_the_xirr_is_byte_identical_with_and_without_the_withdrawals() -> None:
    """Le retrait n'entre pas dans les flux, et le taux servi ne bouge pas.

    `portfolio_cash_flows` filtrait déjà en liste BLANCHE
    (`BUY`/`SELL`/`DIVIDEND`), donc l'exclusion était acquise. Ce test la
    verrouille : elle devient un contrat testé, plus un effet de bord de
    formulation.
    """
    base_flows, base_reason, base_rebuilt = portfolio_cash_flows(transactions())
    with_flows, with_reason, with_rebuilt = portfolio_cash_flows(
        book_with_withdrawals()
    )

    assert base_reason is None and with_reason is None
    assert base_rebuilt == with_rebuilt == 0
    assert sorted(with_flows) == sorted(base_flows)
    assert len(with_flows) == 21

    good, _ = xirr(base_flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)])
    same, _ = xirr(with_flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)])
    assert good == same
    assert round(good * 100, 2) == 47.68


def test_counting_the_withdrawal_in_the_xirr_would_DESTROY_the_rate() -> None:
    """Pourquoi l'exclusion est CORRECTE, et pas seulement inoffensive.

    Le rendement mesuré ici est celui des TITRES, pas celui du compte : c'est
    déjà la raison pour laquelle les cinq versements sont écartés. Un retrait
    est **le symétrique exact d'un versement** — de l'argent qui entre ou sort
    du compte sans qu'aucune décision de placement soit en cause.

    Le compter tout en continuant d'exclure les versements serait la pire des
    trois options : le XIRR compterait les SORTIES de liquidités sans compter
    les ENTRÉES. Ce test le CHIFFRE, et le chiffre est sans appel — **le taux
    réel est 47,68 %** :

    | variante | taux |
    |---|---|
    | retrait exclu (ce qui est servi) | **+47,68 %** |
    | retrait compté en flux SORTANT (négatif) | **−32,24 %** |
    | retrait compté en flux ENTRANT (positif) | **+187,87 %** |

    Aucun des deux signes n'est défendable : 52,54 € de trésorerie déplacent le
    rendement de 80 à 140 points sur un portefeuille de 217 €, sans qu'un seul
    titre ait été acheté ni vendu. Ce n'est pas une imprécision, c'est un autre
    nombre. Le débat sur le signe du retrait dans le XIRR n'a donc pas de bonne
    réponse — la bonne réponse est de ne pas l'y mettre.
    """
    flows, _, _ = portfolio_cash_flows(transactions())
    terminal = [(VALUATION_DATE, CURRENT_VALUE_EUR)]
    when = [date.fromisoformat(w["date"]) for w in REAL_WITHDRAWALS]
    eur = [w["net_cash_flow"] * w["fx_rate_to_eur"] for w in REAL_WITHDRAWALS]

    # Les deux variantes fautives, calculées ici pour être comparées et
    # JAMAIS servies.
    as_outflow = list(flows) + [(d, -a) for d, a in zip(when, eur)]
    as_inflow = list(flows) + [(d, +a) for d, a in zip(when, eur)]
    assert len(as_outflow) == len(as_inflow) == len(flows) + 2

    good, _ = xirr(flows + terminal)
    bad_out, _ = xirr(as_outflow + terminal)
    bad_in, _ = xirr(as_inflow + terminal)
    assert good is not None and bad_out is not None and bad_in is not None

    assert round(good * 100, 2) == 47.68
    assert round(bad_out * 100, 2) == -32.24
    assert round(bad_in * 100, 2) == 187.87
    # Les deux dérives dépassent 80 points. Le signe ne rachète rien.
    assert abs(bad_out - good) > 0.79
    assert abs(bad_in - good) > 1.40


def test_a_withdrawal_without_a_known_fx_rate_does_not_kill_the_xirr() -> None:
    """Symétrique du test déjà écrit pour le versement.

    Un flux non convertible tue tout le bloc — mais seulement s'il en fait
    partie. Un retrait n'en fait pas partie : son taux manquant ne doit donc
    pas rendre `null` un XIRR par ailleurs calculable.
    """
    mute = dict(REAL_WITHDRAWALS[1])
    mute["fx_rate_to_eur"] = None
    flows, reason, _ = portfolio_cash_flows(transactions() + [mute])
    assert reason is None
    assert len(flows) == 21


# =============================================================================
# 5. CONSOMMATEUR 3 — frais et brut : aucun ordre, aucun brut
# =============================================================================


def test_a_withdrawal_is_not_an_order_and_carries_no_gross() -> None:
    """Un retrait n'a pas de frais d'ordre parce qu'il n'est pas un ordre.

    Le compter dans `orders` diluerait le ratio « ordres avec frais / ordres »,
    qui est le premier levier de performance d'un DCA à 150-250 €/mois.
    """
    base = compute_fee_summary(transactions())
    with_w = compute_fee_summary(book_with_withdrawals())
    assert with_w == base


# =============================================================================
# 6. CONSOMMATEUR 4 — cash : non soustrait EN SILENCE, et c'est CORRECT
# =============================================================================


def test_the_cash_components_are_untouched_by_a_withdrawal() -> None:
    """Aucune composante ne bouge, aucune poche ne bouge.

    C'est la garantie qui compte : un retrait saisi ne peut pas modifier en
    catimini un chiffre servi. Il est ENREGISTRÉ comme un fait ; il n'est pas
    encore consommé par le solde.
    """
    base = compute_cash(transactions())
    with_w = compute_cash(book_with_withdrawals())
    assert with_w == base
    # Et les composantes restent celles mesurées en Phase 0.
    diag = with_w["cash_diagnostics"]
    assert diag["deposits_count"] == 5
    assert round(diag["computed_eur"], 2) == -9.18


def test_the_balance_is_still_null_because_the_CONVERSION_is_still_missing() -> None:
    """Le retrait existe maintenant ; la conversion de devise, non.

    `UNREPRESENTABLE_MOVEMENTS` **est la porte**. Ajouter le type retrait ne
    l'ouvre pas : `CURRENCY_CONVERSION` y reste, et c'est le terme DOMINANT.
    Ce test verrouille l'entrelacement pour que la porte ne s'ouvre pas par
    mégarde le jour où quelqu'un retirera `WITHDRAWAL` de ce tuple sans avoir
    câblé la soustraction dans `compute_cash`.
    """
    out = compute_cash(book_with_withdrawals())
    assert out["cash_eur"] is None
    assert out["cash_unavailable_reason"] == REASON_UNREPRESENTABLE
    assert "CURRENCY_CONVERSION" in UNREPRESENTABLE_MOVEMENTS
    assert out["cash_diagnostics"]["unrepresentable_movements"] == list(
        UNREPRESENTABLE_MOVEMENTS
    )


def test_subtracting_the_withdrawals_would_move_the_balance_AWAY_from_reality() -> None:
    """Pourquoi ne pas soustraire est CORRECT aujourd'hui, et chiffré.

    C'est la contre-intuition mesurée en Phase 0 : les retraits sont des
    sorties, donc les compter fait passer le solde calculé de −9,18 € à
    −61,71 €, et l'écart avec le relevé réel (+99,25 €) de −108,43 € à
    −160,96 €. Le solde s'ÉLOIGNE.

    La raison est que le terme dominant manque encore : ~219 $ d'entrées non
    enregistrées sur la seule poche USD, contre 52,53 € de retraits. Soustraire
    la petite moitié d'un écart en laissant la grande produirait un chiffre
    PLUS faux dans un champ qui s'appelle « solde ».
    """
    computed = compute_cash(book_with_withdrawals())["cash_diagnostics"][
        "computed_eur"
    ]
    real_eur = 115.91 / 1.167815  # relevé Revolut du 2026-08-22, spot du jour

    withdrawn_eur = sum(
        w["net_cash_flow"] * w["fx_rate_to_eur"] for w in REAL_WITHDRAWALS
    )
    assert round(withdrawn_eur, 2) == 52.54  # 18,83 + 33,71

    if_subtracted = computed - withdrawn_eur
    # Les chiffres de la Phase 0, retrouvés. L'écart part de −108,43 € et
    # s'aggrave à −160,97 €.
    #
    # Le rapport écrit −160,96 : il sommait les deux équivalents euro DÉJÀ
    # arrondis (−18,83 et −33,70), là où ce test convertit le montant natif
    # par son taux (38,65 × 1/1,14666 = 33,7066). Un centime, et il est du bon
    # côté — c'est le calcul de la ligne, pas celui du tableau.
    assert round(if_subtracted, 2) == -61.71
    assert round(computed - real_eur, 2) == -108.43
    assert round(if_subtracted - real_eur, 2) == -160.97
    assert abs(if_subtracted - real_eur) > abs(computed - real_eur)


# =============================================================================
# 7. CONSOMMATEUR 5 — DCA : un retrait n'est pas un versement
# =============================================================================


def test_the_dca_cadence_is_unchanged_by_a_withdrawal() -> None:
    """Le mois du retrait est aussi un mois de versement — le pire des cas.

    Le 2026-07-16 porte à la fois le versement #24 (+18,72 €) et les deux
    retraits. Si le retrait entrait dans la cadence, juillet basculerait de
    « versé 18,72 € » à « versé −33,81 € » et le statut du mois changerait,
    sur un mois où l'apport a bien eu lieu.
    """
    target = {"min_eur": 150.0, "max_eur": 250.0}
    today = date(2026, 8, 21)

    base = compute_dca(transactions(), target, today)
    with_w = compute_dca(book_with_withdrawals(), target, today)
    assert with_w == base

    july = next(m for m in with_w["months"] if m["month"] == "2026-07")
    assert round(july["deposited_eur"], 2) == 18.72


def test_a_withdrawal_is_not_a_first_deposit_and_opens_no_month() -> None:
    """`first_deposit` borne la fenêtre de la cadence. Un retrait antérieur au
    premier versement ne doit pas avancer cette borne — il n'y a pas de mois de
    DCA avant le premier apport."""
    only_withdrawals = compute_dca(REAL_WITHDRAWALS, {"min_eur": 150.0}, date(2026, 8, 21))
    assert only_withdrawals["months"] == []


# =============================================================================
# 8. CONSOMMATEUR 6 — historique de valeur : aucun effet
# =============================================================================


def test_a_withdrawal_adds_no_line_to_the_value_curve() -> None:
    """La courbe vaut des TITRES détenus. Un retrait n'en détient aucun, et
    `CASH` ne cote nulle part : le laisser entrer demanderait une série de prix
    pour un ticker conventionnel, et rendrait le point incomplet."""
    closes = {"EOG": {date(2026, 7, 17): 150.0, date(2026, 7, 20): 155.0}}
    fx_series = {date(2026, 7, 17): 1.16, date(2026, 7, 20): 1.16}
    order = {
        "date": "2026-07-17",
        "transaction_type": "BUY",
        "ticker": "EOG",
        "quantity": 1.0,
        "unit_price": 150.0,
        "currency": "USD",
        "fees": 0.0,
        "fx_rate_to_eur": WITHDRAWAL_USD_FX,
    }

    base = build_history([order], closes, fx_series, until=date(2026, 7, 20))
    with_w = build_history(
        REAL_WITHDRAWALS + [order], closes, fx_series, until=date(2026, 7, 20)
    )
    assert with_w == base
    assert [p["date"] for p in with_w["points"]] == ["2026-07-17", "2026-07-20"]


def test_a_book_of_withdrawals_only_has_no_curve_and_says_why() -> None:
    """Pas « une courbe à zéro » : un zéro serait une affirmation."""
    out = build_history(REAL_WITHDRAWALS, {}, {}, until=date(2026, 7, 20))
    assert out == {"points": [], "unavailable_reason": REASON_NO_TRANSACTION}


# =============================================================================
# 9. CONSOMMATEUR 7 — splits et dividendes : jamais chez yfinance
# =============================================================================


def test_the_withdrawal_ticker_never_reaches_a_market_data_source() -> None:
    """Le second défaut de liste noire, et il coûtait deux appels réseau.

    `portfolio_service` collectait les tickers avec `!= "DEPOSIT"`, puis
    groupait le rapprochement avec `== "DEPOSIT": continue`. Un retrait portant
    le ticker conventionnel `CASH` partait donc demander ses splits ET son
    calendrier de dividendes à yfinance — un aller-retour garanti sans réponse,
    à chaque appel de la page, et une entrée de rapprochement pour un titre qui
    n'existe pas.
    """
    from tests.test_portfolio_dividends import (
        _FakeDB,
        _FakeFX,
        _FakeYFinance,
        _PROD_PRICES,
    )
    from app.services.portfolio_service import PortfolioService

    asked: list[str] = []

    class _Spy(_FakeYFinance):
        async def get_splits(self, symbol: str) -> dict[str, Any]:
            asked.append(symbol)
            return await super().get_splits(symbol)

        async def get_dividends(self, symbol: str) -> dict[str, Any]:
            asked.append(symbol)
            return await super().get_dividends(symbol)

    service = PortfolioService(cache=None, fx=_FakeFX(), yfinance=_Spy(_PROD_PRICES))
    payload = run(
        service.get_portfolio_summary(
            _FakeDB(book_with_withdrawals()), valuation_date=VALUATION_DATE
        )
    )

    assert CASH_TICKER not in asked
    assert sorted(set(asked)) == [
        "AIXA.DE", "CRWD", "EOG", "NVO", "RIO", "TMDX", "VOXR",
    ]
    # Et aucun rapprochement de dividendes n'est ouvert pour le retrait.
    reconciliation = payload["totals"]["dividends_reconciliation"]
    assert CASH_TICKER not in reconciliation["lines_unresolved"]


# =============================================================================
# 10. LE BENCHMARK — flux pour flux, donc inchangé
# =============================================================================


def test_the_benchmark_replays_the_same_flows_and_the_withdrawal_is_not_one() -> None:
    """Le benchmark simule ce qui a été PLACÉ, flux pour flux et date pour
    date, en réutilisant `portfolio_cash_flows`. Un retrait de liquidités n'a
    jamais été placé : le rejouer vendrait des parts d'indice à sa date, et
    ferait porter à la comparaison un mouvement qui n'est pas un arbitrage.
    """
    base_flows, _, _ = portfolio_cash_flows(transactions())
    with_flows, _, _ = portfolio_cash_flows(book_with_withdrawals())
    assert sorted(with_flows) == sorted(base_flows)
    # Le compteur servi dans le payload (`cash_flows`) est celui-là même.
    assert len(with_flows) == len(base_flows) == 21
    # Aucun flux ne tombe le jour des retraits sans qu'un ordre l'explique.
    assert date(2026, 7, 16) not in [when for when, _ in with_flows]
