"""Tests OFFLINE du drapeau 10b5-1 sur le signal insiders (Form 4).

Ce que ces tests verrouillent, et pourquoi
------------------------------------------
Le drapeau de plan de cession programmé **vit sur le Form 4 lui-même** : la
case `<aff10b5One>` du schéma XML, parsée par edgartools en
`Ownership.aff10b5_one`. Il n'y a donc **aucune jointure** à faire avec les
Form 144 de `/ownership-filings`, et **aucun appel réseau de plus** : l'objet
est déjà construit par `_fetch_smart_money_sync`.

Mesuré le 2026-10-24 (`docs/phase0/smart-money-10b5-1.md`) :

- case renseignée sur **276 dépôts sur 276** (8 émetteurs, 180 j) ;
- sur le périmètre du signal (dépôts à transactions open-market) : **138/138** ;
- lecture du drapeau : **0,0003 s cumulées sur 276 dépôts** ;
- **aucun dépôt ne mélange achats et ventes** (0/138) et quand la case est
  cochée le code est **toujours `S`** (93/93).

Les deux invariants que ces tests défendent
-------------------------------------------
1. **Le niveau du drapeau est celui du DÉPÔT, pas de la transaction.** Le champ
   servi s'appelle donc `filing_10b5_1_plan` : il dit ce qu'il sait. Une case
   absente reste `None` — jamais `False`, qui affirmerait « vente
   discrétionnaire » sur une absence de donnée.
2. **Le VERDICT ne bouge pas.** Mesuré : retirer les ventes programmées du test
   de vente anormale déplacerait **8 verdicts sur 16**, dont 6 `DISTRIBUTION`
   → `NEUTRE`, sous des seuils calibrés sur une population qui les incluait ;
   et 3 émetteurs sortiraient en `no_market_trades` alors que leurs initiés ont
   vendu. Le lot sert la RÉPARTITION, pas un verdict neuf.
"""

from __future__ import annotations

import pytest

from app.services.edgar_smart_money import (
    compute_smart_money_signal,
    extract_market_transactions,
)


# ---------------------------------------------------------------------------
# Form 4 minimal, à l'image de celui d'edgartools
# ---------------------------------------------------------------------------


class _FakeForm4:
    """Form 4 edgartools minimal : `market_trades` + la case `aff10b5_one`."""

    def __init__(self, rows, aff10b5_one=None, with_attr=True):
        import pandas as pd

        self.market_trades = pd.DataFrame(rows)
        if with_attr:
            self.aff10b5_one = aff10b5_one


def _row(ad="D", shares=100, price=10.0, date="2026-05-01"):
    return {
        "AcquiredDisposed": ad,
        "Shares": shares,
        "Price": price,
        "Date": date,
        "Security": "Common Stock",
    }


def _tx(ttype, shares, price, insider, plan=None):
    return {
        "date": "2026-05-01",
        "insider": insider,
        "type": ttype,
        "shares": shares,
        "price": price,
        "value": shares * price if price is not None else None,
        "security_title": "Common Stock",
        "filing_10b5_1_plan": plan,
    }


# ---------------------------------------------------------------------------
# Extraction : le drapeau du dépôt arrive sur chaque transaction
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("flag", [True, False, None])
def test_the_filing_checkbox_reaches_every_transaction(flag):
    """La case est au niveau du DÉPÔT : elle se lit une fois, elle vaut pour
    toutes les transactions de ce dépôt.

    Mesuré : 96 dépôts sur 138 portent PLUSIEURS transactions open-market, donc
    cette propagation n'est pas un cas d'école.
    """
    form4 = _FakeForm4([_row(), _row(shares=200)], aff10b5_one=flag)

    out = extract_market_transactions(form4, "Alice Example")

    assert len(out) == 2
    assert [t["filing_10b5_1_plan"] for t in out] == [flag, flag]


def test_a_missing_checkbox_is_none_and_never_false():
    """`None` dit « on ne sait pas ». `False` dirait « vente discrétionnaire ».

    Doctrine `null ≠ 0` du dépôt, appliquée à un booléen : l'absence de case ne
    doit jamais se lire comme une case décochée.
    """
    form4 = _FakeForm4([_row()], with_attr=False)

    out = extract_market_transactions(form4, "Alice Example")

    assert out[0]["filing_10b5_1_plan"] is None


def test_the_flag_is_read_once_per_filing_not_once_per_transaction():
    """Le coût mesuré (0,0003 s pour 276 dépôts) suppose UNE lecture par dépôt.

    Une lecture par transaction serait invisible en temps mais fausse en
    intention : la case n'existe qu'au niveau du document.
    """
    reads = []

    class _Counting(_FakeForm4):
        @property
        def aff10b5_one(self):
            reads.append(1)
            return True

    form4 = _Counting([_row(), _row(), _row()], with_attr=False)

    extract_market_transactions(form4, "Alice Example")

    assert len(reads) == 1


# ---------------------------------------------------------------------------
# Répartition des cessions : programmé / discrétionnaire / inconnu
# ---------------------------------------------------------------------------


def test_disposals_are_split_between_programmed_and_discretionary():
    """La feuille livrée : combien de la cession est programmée.

    Mesuré sur 16 émetteurs : 90,4 % des transactions de vente sont
    programmées, mais seulement 50,4 % de la VALEUR — les deux comptes ne se
    déduisent pas l'un de l'autre, donc les deux sont servis.
    """
    txs = [
        _tx("sale", 100, 10.0, "A", plan=True),
        _tx("sale", 50, 10.0, "B", plan=False),
    ]

    s = compute_smart_money_signal(txs, filings_count=2, filings_failed=0)
    split = s["rule_10b5_1"]

    assert split["shares_disposed_planned"] == 100
    assert split["shares_disposed_discretionary"] == 50
    assert split["value_disposed_planned"] == 1000.0
    assert split["value_disposed_discretionary"] == 500.0
    assert split["n_disposals_planned"] == 1
    assert split["n_disposals_discretionary"] == 1
    assert split["n_disposals_plan_unknown"] == 0


def test_an_unknown_flag_lands_in_neither_bucket_and_is_counted():
    """Un dépôt sans case ne peut pas être rangé d'un côté ou de l'autre.

    Le ranger en « discrétionnaire » par défaut inventerait la donnée. Les deux
    seaux ne somment donc PAS au total des ventes, et c'est le compteur
    `n_disposals_plan_unknown` qui rend l'écart lisible.
    """
    txs = [
        _tx("sale", 100, 10.0, "A", plan=True),
        _tx("sale", 70, 10.0, "B", plan=None),
    ]

    s = compute_smart_money_signal(txs, filings_count=2, filings_failed=0)
    split = s["rule_10b5_1"]

    assert split["shares_disposed_planned"] == 100
    assert split["shares_disposed_discretionary"] == 0
    assert split["shares_disposed_plan_unknown"] == 70
    assert split["n_disposals_plan_unknown"] == 1
    # L'écart est explicite : 100 + 0 != 170, et le compteur le dit.
    assert s["shares_disposed"] == 170


def test_a_missing_price_makes_its_own_bucket_null_not_a_partial_sum():
    """Même règle que `_aggregate_value` : un prix manquant annule la SOMME.

    Et il n'annule QUE son seau — l'autre reste chiffré. Une somme partielle
    servie comme un total serait un chiffre faux.
    """
    txs = [
        _tx("sale", 100, None, "A", plan=True),
        _tx("sale", 50, 10.0, "B", plan=False),
    ]

    s = compute_smart_money_signal(txs, filings_count=2, filings_failed=0)
    split = s["rule_10b5_1"]

    assert split["value_disposed_planned"] is None
    assert split["value_disposed_discretionary"] == 500.0


def test_an_empty_side_is_a_true_zero_not_null():
    """Aucune vente programmée est un vrai 0, pas une absence de donnée.

    Symétrique de `_aggregate_value` : liste vide -> 0.0, prix manquant -> None.
    """
    txs = [_tx("sale", 50, 10.0, "B", plan=False)]

    split = compute_smart_money_signal(txs, 1, 0)["rule_10b5_1"]

    assert split["value_disposed_planned"] == 0.0
    assert split["shares_disposed_planned"] == 0


def test_purchases_never_enter_the_disposal_split():
    """La feuille porte sur les plans de CESSION.

    Mesuré : sur 1 741 ventes et 1 panel de 16 émetteurs, la case n'est jamais
    cochée sur un achat (0 sur 93 dépôts cochés, tous en code `S`). Le drapeau
    reste porté par chaque transaction, mais l'agrégat ne concerne que les
    cessions.
    """
    txs = [
        _tx("purchase", 500, 10.0, "A", plan=True),
        _tx("sale", 100, 10.0, "B", plan=True),
    ]

    split = compute_smart_money_signal(txs, 2, 0)["rule_10b5_1"]

    assert split["shares_disposed_planned"] == 100
    assert split["value_disposed_planned"] == 1000.0


# ---------------------------------------------------------------------------
# Le verdict NE bouge PAS — l'arbitrage mesuré du lot
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("plan", [True, False, None])
def test_the_verdict_is_identical_whatever_the_flag_says(plan):
    """Le drapeau RENSEIGNE, il ne JUGE pas.

    Mesuré sur 16 émetteurs : le faire entrer dans le test de vente anormale
    déplacerait 8 verdicts sur 16. Les seuils (10 bps, 9 vendeurs) sont
    calibrés sur 61 tickers dont les ventes programmées étaient comptées :
    changer le numérateur sans recalibrer le seuil, c'est changer le verdict
    en silence. Recalibrer est un chantier séparé.
    """
    txs = [_tx("sale", 10_000, 100.0, f"S{i}", plan=plan) for i in range(10)]

    s = compute_smart_money_signal(txs, 10, 0, market_cap=1_000_000_000.0)

    assert s["verdict"] == "DISTRIBUTION"
    assert s["verdict_reason"] == "abnormal_selling"


def test_programmed_sales_still_count_as_market_trades():
    """Le piège mesuré, et la raison principale du refus.

    Sur MSFT, NET et AMZN, 100 % des ventes sont programmées. Les retirer de la
    liste des transactions ferait sortir `no_market_trades` — soit « aucun
    initié n'a échangé » — alors que leurs initiés ont vendu 68,1 M$, 245,1 M$
    et 403,7 M$. Une absence fabriquée est pire qu'un verdict discutable.
    """
    txs = [_tx("sale", 1_000, 10.0, f"S{i}", plan=True) for i in range(4)]

    s = compute_smart_money_signal(txs, 4, 0)

    assert s["verdict_reason"] != "no_market_trades"
    assert s["shares_disposed"] == 4_000
    assert s["n_sellers"] == 4


def test_the_split_is_present_even_with_no_transaction_at_all():
    """Un payload dont la forme dépend du contenu force l'appelant à renifler.

    Le bloc est toujours là ; ses compteurs valent 0 et ses valeurs 0.0, qui
    sont ici de vrais zéros.
    """
    s = compute_smart_money_signal([], 0, 0)

    assert "rule_10b5_1" in s
    assert s["rule_10b5_1"]["n_disposals_planned"] == 0
    assert s["rule_10b5_1"]["value_disposed_planned"] == 0.0


def test_the_flag_never_introduces_a_fifth_verdict_word():
    """Le dépôt porte QUATRE vocabulaires de signal, jamais croisés.

    « Vente programmée » est un FAIT déclaré par l'émetteur, pas un cinquième
    verdict. Ce test balaie les quatre combinaisons du drapeau et vérifie que
    ni `verdict` ni `verdict_reason` ne gagnent de valeur neuve — un balayage
    plutôt qu'une liste de mots interdits, parce qu'un mot qu'on pense à
    interdire est précisément celui que personne n'écrira.
    """
    verdicts = {"ACCUMULATION", "DISTRIBUTION", "NEUTRE"}
    reasons = {
        "no_market_trades",
        "material_buying",
        "abnormal_selling",
        "routine_selling",
        "insufficient_breadth",
        "balanced",
    }

    seen = set()
    for plan in (True, False, None):
        for txs in (
            [],
            [_tx("sale", 100, 10.0, "A", plan=plan)],
            [_tx("sale", 10_000, 100.0, f"S{i}", plan=plan) for i in range(10)],
            [_tx("purchase", 100, 10.0, f"B{i}", plan=plan) for i in range(2)],
            [
                _tx("purchase", 100, 10.0, "A", plan=plan),
                _tx("sale", 100, 10.0, "B", plan=plan),
            ],
        ):
            s = compute_smart_money_signal(
                txs, len(txs), 0, market_cap=1_000_000_000.0
            )
            assert s["verdict"] in verdicts
            assert s["verdict_reason"] in reasons
            seen.add(s["verdict_reason"])

    # Le balayage doit réellement traverser plusieurs branches, sinon il ne
    # prouve rien sur la stabilité du vocabulaire.
    assert len(seen) >= 4
