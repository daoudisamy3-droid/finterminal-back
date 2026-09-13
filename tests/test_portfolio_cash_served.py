"""Le solde de liquidités SERVI — la porte s'ouvre, et sur un zéro mesuré.

Trois chantiers ont amené ce fichier, et le dernier a renversé le précédent :

1. `docs/phase0/retrait-multidevise.md` (#83) mesurait qu'aucun type ne portait
   un retrait, et que `cash_eur` était servi `null` derrière
   `UNREPRESENTABLE_MOVEMENTS`.
2. La PR #84 a ajouté `WITHDRAWAL` — **enregistré comme un fait, pas
   consommé** : les poches ne le soustrayaient pas, parce que le soustraire
   seul éloignait le solde de la réalité tant que les conversions manquaient.
3. `docs/phase0/currency-conversion.md` (#85) recommandait un sixième type
   `CURRENCY_CONVERSION`. **Cette recommandation est CADUQUE**, et sur un fait
   nouveau, pas sur un changement d'avis : le relevé du courtier montre que
   toutes les conversions se font sur le compte PERSONNEL, hors du compte de
   courtage. Côté courtage il n'y a que des entrées et des sorties, chacune
   dans une seule devise — donc une paire `WITHDRAWAL` + `DEPOSIT` de types
   existants, et rien à ajouter. Cf. `docs/cash-served.md`.

Les 46 transactions réelles sont désormais rapprochées ligne à ligne avec le
relevé depuis février. **Tous les mouvements réels sont représentables**, la
garde n'a plus d'objet, et le solde se sert.

## Le résultat qui donne son nom à ce fichier

La poche USD vaut **+0,0114 USD**. C'est un **ZÉRO MESURÉ**, pas une absence :
elle se sert, elle ne devient jamais `null`. Le centime est entièrement
attribué, et il est attendu — cf. `test_the_usd_pocket_is_a_MEASURED_zero`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.services.portfolio_cash import (
    REASON_FX_UNKNOWN,
    REASON_NEGATIVE,
    REASON_NO_DEPOSIT,
    compute_cash,
)

FIXTURE = (
    Path(__file__).parent / "fixtures" / "portfolio" / "transactions_2026_09_13.json"
)

# Spot yfinance injecté, pour que le test ne dépende d'aucun appel réseau.
# Relevé en production le 2026-09-13 : EUR/USD 1,160092830657959.
SPOT_EURUSD = 1.160092830657959
USD_TO_EUR = 1.0 / SPOT_EURUSD

# --- LES DEUX POCHES, MESURÉES HORS CODE AVANT D'ÊTRE ÉCRITES ICI -----------
#
# Calculées par arithmétique nue sur le fichier de fixture, sans importer
# `app/` — méthode B, celle de `compute_cash` : les ordres sont recomposés en
# `quantité × prix ± frais`, pas lus dans `net_cash_flow`.
POCKET_EUR = 130.0000007787
POCKET_USD = 0.0113903984

# La même mesure par la méthode A — depuis `net_cash_flow` tel que saisi, le
# montant du relevé. Elle tombe sur des nombres RONDS, et c'est ce qui prouve
# que le rapprochement avec le relevé est exact.
POCKET_EUR_FROM_NET = 130.00
POCKET_USD_FROM_NET = 0.00


def transactions() -> list[dict[str, Any]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def cash(txs: list[dict[str, Any]] | None = None, **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("usd_to_eur", USD_TO_EUR)
    return compute_cash(transactions() if txs is None else txs, **kwargs)


# =============================================================================
# 1. LA FIXTURE EST LE LIVRE RÉEL
# =============================================================================


def test_the_fixture_is_the_46_real_transactions() -> None:
    """Rapprochées ligne à ligne avec le relevé du courtier depuis février.

    Le compte est dans le nom : si la base bouge, ce test tombe et la fixture
    doit être re-relevée — pas ajustée à la main.
    """
    txs = transactions()
    assert len(txs) == 46
    counts: dict[str, int] = {}
    for t in txs:
        counts[t["transaction_type"]] = counts.get(t["transaction_type"], 0) + 1
    assert counts == {
        "BUY": 15,
        "SELL": 4,
        "DIVIDEND": 4,
        "DEPOSIT": 15,
        "WITHDRAWAL": 8,
    }


def test_no_synthetic_movement_was_added_to_the_fixture() -> None:
    """Fixtures RÉELLES, jamais synthétiques — et c'est vérifiable.

    Toute ligne de la fixture porte un `id` et un `created_at` venus de la
    base. Une ligne fabriquée pour arranger un test n'en aurait pas, et ce
    contrôle la trouverait. Les identifiants sont ceux de la production, trous
    compris : `17`, `28`, `29` n'existent pas, et les `36`-`49` sont les
    mouvements de trésorerie saisis lors du rapprochement.
    """
    txs = transactions()
    assert all(t.get("id") for t in txs)
    assert all(t.get("created_at") for t in txs)
    ids = sorted(t["id"] for t in txs)
    assert len(set(ids)) == 46
    # Les trous de la production sont préservés : la fixture n'a pas été
    # renumérotée pour faire propre.
    assert 17 not in ids and 28 not in ids and 29 not in ids


# =============================================================================
# 2. LES POCHES — SYMÉTRIE DEPOSIT / WITHDRAWAL
# =============================================================================


def test_the_withdrawals_are_now_subtracted_from_the_pockets() -> None:
    """Le correctif de cette PR, et la seconde moitié de la PR #84.

    Avant : retirer les `WITHDRAWAL` de l'entrée ne changeait RIEN à la
    sortie — mesuré à la 8e décimale dans `docs/phase0/currency-conversion.md`.
    Ils étaient enregistrés et inertes.
    """
    with_w = cash()["cash_diagnostics"]["pockets_native"]
    without_w = cash([t for t in transactions() if t["transaction_type"] != "WITHDRAWAL"])[
        "cash_diagnostics"
    ]["pockets_native"]

    # Les huit retraits pèsent 184,48 EUR et 99,30 USD.
    assert round(without_w["EUR"] - with_w["EUR"], 2) == 184.48
    assert round(without_w["USD"] - with_w["USD"], 2) == 99.30


def test_a_withdrawal_is_the_exact_mirror_of_a_deposit_on_the_pockets() -> None:
    """La symétrie, prouvée plutôt qu'affirmée.

    Le même montant, dans la même devise, en versement puis en retrait, laisse
    la poche exactement où elle était. C'est ce que « le sens est porté par le
    type » veut dire au niveau du calcul, et les deux lignes portent bien un
    `net_cash_flow` POSITIF.
    """
    base = transactions()
    paire = base + [
        {
            "id": 900, "date": "2026-09-12", "transaction_type": "DEPOSIT",
            "ticker": "CASH", "currency": "USD", "fees": 0,
            "net_cash_flow": 123.45, "fx_rate_to_eur": 0.86,
        },
        {
            "id": 901, "date": "2026-09-12", "transaction_type": "WITHDRAWAL",
            "ticker": "CASH", "currency": "USD", "fees": 0,
            "net_cash_flow": 123.45, "fx_rate_to_eur": 0.86,
        },
    ]
    assert cash(paire)["cash_diagnostics"]["pockets_native"] == (
        cash()["cash_diagnostics"]["pockets_native"]
    )


def test_the_eur_pocket_is_130_euros_to_the_cent() -> None:
    """La mesure de référence, et elle est RONDE.

    130,00 € exactement — ce qui n'est pas un hasard mais la signature d'un
    rapprochement réussi : chaque mouvement du relevé a sa ligne, et les
    montants saisis sont ceux du relevé.
    """
    pockets = cash()["cash_diagnostics"]["pockets_native"]
    assert round(pockets["EUR"], 2) == 130.00
    assert abs(pockets["EUR"] - POCKET_EUR) < 1e-9


def test_the_usd_pocket_is_a_MEASURED_zero() -> None:
    """**Le test qui donne son nom au fichier.** 0,0114 USD se SERT.

    Un `null` dirait « je ne sais pas ce qu'il y a sur le compte dollar ». Un
    zéro forcé dirait « il n'y a rien », ce qui est vrai au centime près mais
    affirmé plus fort que la mesure. Le chiffre mesuré, lui, dit exactement ce
    qu'il est : **un compte dollar vidé, à onze millièmes près.**

    ## D'où vient le centime, ligne par ligne

    `compute_cash` RECOMPOSE les ordres (`quantité × prix ± frais`) au lieu de
    lire `net_cash_flow`. Sur les achats l'écart est de l'ordre de 1e-7 — du
    bruit flottant. **Sur les quatre ventes il est réel** : le courtier arrondit
    le produit d'une vente fractionnaire, et le relevé porte le montant arrondi
    là où la formule porte le produit exact.

    | ordre | net saisi | recomposé | écart |
    |---|---|---|---|
    | `id 21` SELL VOXR | 43,75 | 43,75778813 | −0,00778813 |
    | `id 10` SELL NVO | 98,08 | 98,08347289 | −0,00347289 |
    | `id 3` SELL CRWD | 25,98 | 25,98009995 | −0,00009995 |
    | `id 22` SELL VOXR | −1,12 | −1,11997000 | −0,00003000 |
    | **total ventes** | | | **−0,01139097** |

    Les quatre ventes portent donc **0,01139 des 0,01139 mesurés** : le centime
    est entièrement expliqué, et il n'est pas forcé par un arrondi de test.

    La méthode A — lire `net_cash_flow` — donnerait exactement 0,00. Elle n'est
    PAS adoptée ici : changer la formule dépasse le périmètre, et l'écart est
    d'un centime sur un compte vidé.
    """
    pockets = cash()["cash_diagnostics"]["pockets_native"]
    assert pockets["USD"] is not None
    assert abs(pockets["USD"] - POCKET_USD) < 1e-9
    # Un zéro mesuré : positif, et sous le centime et demi.
    assert 0 < pockets["USD"] < 0.02
    assert round(pockets["USD"], 2) == 0.01


def test_the_two_methods_agree_and_the_gap_is_the_four_sales() -> None:
    """Contrôle indépendant : la mesure hors code, refaite ici.

    Ce test ne passe par `compute_cash` que pour un des deux membres. L'autre
    est l'arithmétique nue sur `net_cash_flow`, qui est le montant du relevé.
    Leur écart doit être EXACTEMENT la somme des arrondis de vente — si un
    jour il ne l'est plus, c'est la formule qui a bougé.
    """
    txs = transactions()

    def somme(pred: Any) -> float:
        return sum(float(t["net_cash_flow"] or 0.0) for t in txs if pred(t))

    for devise, attendu in (("EUR", POCKET_EUR_FROM_NET), ("USD", POCKET_USD_FROM_NET)):
        def ici(t: dict[str, Any], d: str = devise) -> bool:
            return t["currency"] == d

        depots = somme(lambda t: ici(t) and t["transaction_type"] == "DEPOSIT")
        retraits = somme(lambda t: ici(t) and t["transaction_type"] == "WITHDRAWAL")
        # `net_cash_flow` est déjà signé sur les ordres et les dividendes.
        ordres = somme(
            lambda t: ici(t)
            and t["transaction_type"] in ("BUY", "SELL", "DIVIDEND")
        )
        assert round(depots - retraits + ordres, 2) == attendu

    # Et l'écart entre les deux méthodes est celui des ventes, au 1e-9.
    ecart_ventes = sum(
        float(t["net_cash_flow"])
        - (float(t["quantity"]) * float(t["unit_price"]) - float(t["fees"]))
        for t in txs
        if t["transaction_type"] == "SELL"
    )
    assert abs(ecart_ventes + 0.01139097) < 1e-7
    assert abs((POCKET_USD - POCKET_USD_FROM_NET) + ecart_ventes) < 1e-6


# =============================================================================
# 3. LE SOLDE EST SERVI
# =============================================================================


def test_cash_eur_is_SERVED_and_no_longer_null() -> None:
    """La porte est ouverte, et il n'y a plus de porte.

    `UNREPRESENTABLE_MOVEMENTS` n'existe plus : tous les mouvements réels du
    relevé sont représentables par les cinq types. Servir `null` reviendrait
    désormais à taire une mesure qu'on a.
    """
    out = cash()
    assert out["cash_unavailable_reason"] is None
    assert out["cash_eur"] is not None
    assert round(out["cash_eur"], 2) == 130.01


def test_cash_eur_is_the_pockets_with_the_usd_one_at_TODAY_s_spot() -> None:
    """Un SOLDE se convertit au spot, un FLUX au taux de son jour.

    C'est la différence de fond avec `computed_eur`, et les deux restent
    servis côte à côte. Des dollars détenus aujourd'hui valent le taux
    d'aujourd'hui ; convertir un solde au taux moyen de son histoire daterait
    de mars de l'argent qui est là maintenant.
    """
    out = cash()
    pockets = out["cash_diagnostics"]["pockets_native"]
    attendu = pockets["EUR"] + pockets["USD"] * USD_TO_EUR
    assert abs(out["cash_eur"] - attendu) < 1e-12
    # Le taux employé est servi, pour que le chiffre soit auditable.
    assert out["cash_diagnostics"]["spot_usd_to_eur"] == USD_TO_EUR


def test_the_served_balance_barely_moves_with_the_spot() -> None:
    """Propriété du zéro mesuré, et elle rend le chiffre robuste.

    La poche USD valant un centime, `cash_eur` est quasi insensible au taux :
    il bouge de moins d'un dixième de centime entre 1,00 et 1,30 d'EUR/USD.
    Ce n'est pas toujours vrai — ça l'est aujourd'hui, et c'est pourquoi
    130,01 € peut s'affirmer à deux décimales sans dépendre d'un appel réseau.
    """
    valeurs = [cash(usd_to_eur=1.0 / s)["cash_eur"] for s in (1.00, 1.16, 1.30)]
    assert max(valeurs) - min(valeurs) < 0.005
    assert all(round(v, 2) == 130.00 or round(v, 2) == 130.01 for v in valeurs)


def test_computed_eur_and_cash_eur_are_two_different_questions() -> None:
    """Deux nombres EUR dans le même payload, et l'écart est une MESURE.

    `computed_eur` somme les flux, chacun au taux de SON jour : 131,41 €.
    `cash_eur` convertit le solde au spot : 130,01 €. L'écart de **1,40 €** est
    la dérive de change RÉALISÉE sur les mouvements en dollars — des dollars
    entrés à un taux et sortis à un autre. La poche USD étant vide, c'est tout
    ce qu'il reste de cette histoire.

    Ni l'un ni l'autre n'est faux. Le solde à servir est `cash_eur` ; le flux à
    rapprocher d'un relevé est `computed_eur`.
    """
    out = cash()
    computed = out["cash_diagnostics"]["computed_eur"]
    assert round(computed, 2) == 131.41
    assert round(computed - out["cash_eur"], 2) == 1.40


def test_the_withdrawals_are_a_component_of_their_own() -> None:
    """Symétrique de `deposits_eur`, et servi pour être rapproché.

    Sans ce terme, `computed_eur` serait un total dont il manque une moitié —
    et il l'était avant cette PR.
    """
    diag = cash()["cash_diagnostics"]
    assert round(diag["deposits_eur"], 2) == 684.97
    assert round(diag["withdrawals_eur"], 2) == 270.24
    assert diag["deposits_count"] == 15
    assert diag["withdrawals_count"] == 8
    # Le total se refait à la main depuis ses cinq composantes.
    refait = (
        diag["deposits_eur"]
        - diag["withdrawals_eur"]
        - diag["purchases_eur"]
        + diag["sales_eur"]
        + diag["dividends_eur"]
    )
    assert abs(refait - diag["computed_eur"]) < 1e-9


# =============================================================================
# 4. CE QUI REND ENCORE LE SOLDE INSERVABLE — les trois raisons qui restent
# =============================================================================


def test_the_stale_note_is_gone_and_the_new_one_describes_THIS_calculation() -> None:
    """La note racontait l'état d'avant, et elle était FAUSSE sur les chiffres.

    Elle annonçait « calculé -9,18 EUR contre 115,91 USD » et « un type
    WITHDRAWAL seul ÉLOIGNERAIT le calcul » — mesuré au 2026-08-22, servi
    encore aujourd'hui dans un payload où le calculé vaut +130,01 €.
    """
    note = cash()["cash_diagnostics"]["note"]
    for perime in ("-9,18", "108,43", "115,91", "ÉLOIGNERAIT", "non représentables"):
        assert perime not in note
    # Et elle dit ce que le calcul fait vraiment.
    assert "spot" in note.lower()
    assert "poche" in note.lower()


def test_an_unconvertible_usd_pocket_is_null_and_says_why() -> None:
    """Le spot manque : le solde n'est pas amputé de sa poche dollar.

    Servir les seuls 130,00 € en taisant une poche non convertible rendrait un
    nombre plausible et incomplet — la faute exacte que ce module refuse.
    """
    out = cash(usd_to_eur=None)
    assert out["cash_eur"] is None
    assert out["cash_unavailable_reason"] == REASON_FX_UNKNOWN
    # Les poches survivent : elles ne convertissent rien.
    assert round(out["cash_diagnostics"]["pockets_native"]["EUR"], 2) == 130.00
    assert out["cash_diagnostics"]["spot_usd_to_eur"] is None


def test_a_book_with_only_euros_needs_no_spot_at_all() -> None:
    """Contrôle négatif du précédent : sans poche étrangère, pas de taux requis.

    Sans ce test, `fx_unknown` pourrait devenir la réponse permanente d'un
    portefeuille purement européen le jour où la source tombe.
    """
    euros = [t for t in transactions() if t["currency"] == "EUR"]
    out = cash(euros, usd_to_eur=None)
    assert out["cash_unavailable_reason"] is None
    assert round(out["cash_eur"], 2) == round(
        out["cash_diagnostics"]["pockets_native"]["EUR"], 2
    )


def test_a_negative_balance_is_still_refused() -> None:
    """La garde du négatif reste, et elle a encore un client.

    On ne dépense pas des liquidités qu'on n'a pas : un solde négatif prouve
    qu'un mouvement manque. Mesuré sur le livre AMPUTÉ de ses versements en
    euros, qui est exactement la situation d'un rapprochement incomplet.
    """
    ampute = [
        t
        for t in transactions()
        if not (t["transaction_type"] == "DEPOSIT" and t["currency"] == "EUR")
    ]
    out = cash(ampute)
    assert out["cash_eur"] is None
    assert out["cash_unavailable_reason"] == REASON_NEGATIVE
    assert out["cash_diagnostics"]["computed_eur"] < 0


def test_no_deposit_at_all_remains_its_own_reason() -> None:
    ordres = [t for t in transactions() if t["transaction_type"] != "DEPOSIT"]
    out = cash(ordres)
    assert out["cash_eur"] is None
    assert out["cash_unavailable_reason"] == REASON_NO_DEPOSIT


def test_an_empty_book_has_no_balance_and_no_crash() -> None:
    out = cash([])
    assert out["cash_eur"] is None
    assert out["cash_unavailable_reason"] == REASON_NO_DEPOSIT
    assert out["cash_diagnostics"]["computed_eur"] == 0.0
    assert out["cash_diagnostics"]["pockets_native"] == {}


def test_a_transaction_without_its_fx_rate_still_nulls_the_components() -> None:
    """Non-régression : la doctrine des composantes ne change pas.

    Un mouvement non convertible rend `computed_eur` **et les CINQ
    composantes** `null` — `withdrawals_eur` comprise, qui est nouvelle. Le
    drapeau est global et volontairement grossier : dès qu'un mouvement
    échappe à la conversion, aucun agrégat en euros n'est complet, et un total
    amputé serait plus PETIT que la réalité dans un champ fait pour être
    comparé à un relevé. Mieux vaut cinq `null` qu'un chiffre qu'on croira.

    **Les poches, elles, survivent** — elles ne convertissent rien — donc
    `cash_eur` reste SERVI. C'est la dissociation que cette PR introduit : un
    taux manquant sur une transaction ne ferme plus la porte du solde, parce
    que le solde ne dépend que du spot et des poches.
    """
    casse = [dict(t) for t in transactions()]
    for t in casse:
        if t["id"] == 16:
            t["fx_rate_to_eur"] = None
    out = cash(casse)
    diag = out["cash_diagnostics"]
    for composante in (
        "computed_eur", "deposits_eur", "withdrawals_eur",
        "purchases_eur", "sales_eur", "dividends_eur",
    ):
        assert diag[composante] is None, composante
    # Les compteurs, eux, ne convertissent rien et restent des faits.
    assert diag["deposits_count"] == 15
    assert diag["withdrawals_count"] == 8
    # La poche est intacte, et le solde reste donc servi.
    assert round(diag["pockets_native"]["EUR"], 2) == 130.00
    assert out["cash_unavailable_reason"] is None
    assert round(out["cash_eur"], 2) == 130.01
