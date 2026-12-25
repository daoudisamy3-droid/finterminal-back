"""D273 - trois devises se rencontrent dans le rapport recu / brut.

Le recu est saisi dans la devise du PAIEMENT, la ligne est etiquetee dans celle
des ORDRES, et le brut vient d'un montant par action dans celle de la COTATION.
`tax_sheet` comparait deja les deux premieres ; le troisieme cote du triangle
manquait, et c'est celui qui porte un facteur exactement 100.

Mesure : `docs/phase0/d273-devises-dividendes.md`.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from app.services import currency_compare as cc
from app.services import tax_sheet as ts
from app.services.close_verification import (
    DISAGREE,
    REASON_SCALE_MISMATCH,
    SCALE_MISMATCH_BPS,
    check_one,
)
from app.services.dividend_reconciliation import (
    reconcile_by_isin,
    unrecorded_payments,
)
from app.services.total_return import MINOR_UNIT_CURRENCIES

# ---------------------------------------------------------------------------
# Le module de comparaison
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "cote, ordre, attendu",
    [
        ("USD", "USD", cc.MATCH),
        ("usd", "USD", cc.MATCH),
        ("EUR", "eur", cc.MATCH),
        ("GBp", "GBP", cc.MINOR_UNIT),
        ("GBX", "GBP", cc.MINOR_UNIT),
        ("ZAc", "ZAR", cc.MINOR_UNIT),
        ("ILA", "ILS", cc.MINOR_UNIT),
        ("GBP", "GBp", cc.MAJOR_UNIT),
        ("ZAR", "ZAc", cc.MAJOR_UNIT),
        ("USD", "EUR", cc.MISMATCH),
        ("GBp", "EUR", cc.MISMATCH),
        ("GBp", "ZAR", cc.MISMATCH),
        (None, "USD", cc.UNKNOWN),
        ("USD", None, cc.UNKNOWN),
        (None, None, cc.UNKNOWN),
        ("", "USD", cc.UNKNOWN),
        ("   ", "USD", cc.UNKNOWN),
        ("USD", "  ", cc.UNKNOWN),
    ],
)
def test_le_couple_de_devises_est_classe(cote, ordre, attendu) -> None:
    assert cc.compare(cote, ordre) == attendu


def test_une_chaine_vide_n_est_JAMAIS_un_accord() -> None:
    """Deux sources muettes ne se confirment pas l'une l'autre.

    C'est le piege exact que `null != 0` nomme ailleurs dans ce depot : une
    colonne non remplie comparee a une autre colonne non remplie rendrait
    `MATCH`, donc autoriserait le rapport, sur zero information.
    """
    assert cc.compare("", "") == cc.UNKNOWN
    assert cc.compare("  ", "  ") == cc.UNKNOWN
    assert not cc.comparable(cc.compare("", ""))


def test_SEUL_le_MATCH_autorise_le_rapport() -> None:
    """Les quatre autres statuts le refusent, y compris `unknown`."""
    assert cc.comparable(cc.MATCH)
    for statut in (cc.UNKNOWN, cc.MISMATCH, cc.MINOR_UNIT, cc.MAJOR_UNIT):
        assert not cc.comparable(statut), statut


def test_la_sous_unite_est_reconnue_a_sa_CASSE_exacte() -> None:
    """`GBp` et `GBP` ne different que par une minuscule.

    Et c'est tout ce qui separe un penny d'une livre. L'ordre des tests dans
    `compare` porte la correction : si l'egalite insensible a la casse etait
    testee AVANT les sous-unites, `GBp` contre `GBP` sortirait `MATCH` et le
    facteur 100 passerait en silence.
    """
    assert cc.compare("GBp", "GBP") == cc.MINOR_UNIT
    assert cc.compare("GBp", "GBp") == cc.MATCH
    # Et la casse reste tolerée là où elle n'est PAS porteuse d'echelle.
    assert cc.compare("usd", "USD") == cc.MATCH


def test_chaque_sous_unite_mesuree_a_son_unite_MAJEURE() -> None:
    """Les deux ensembles doivent rester egaux.

    Une sous-unite ajoutee a `total_return.MINOR_UNIT_CURRENCIES` sans son
    unite majeure ici sortirait `MISMATCH` : le bon defaut (refus), mais la
    mauvaise raison — on dirait « deux devises sans rapport » la ou on sait
    qu'il y a un facteur 100.
    """
    assert set(cc.MAJOR_OF) == set(MINOR_UNIT_CURRENCIES)
    assert cc.MINOR_UNIT_FACTOR == 100
    # Une table, pas une regle de chaine : `ILA` est l'agorot de `ILS`.
    assert cc.MAJOR_OF["ILA"] == "ILS"
    assert cc.MAJOR_OF["ZAc"] == "ZAR"


# ---------------------------------------------------------------------------
# Le carnet de test : une ligne cotee en PENCE, des ordres en LIVRES
# ---------------------------------------------------------------------------


def _tx(
    kind: str,
    jour: str,
    *,
    ticker: str = "NXT.L",
    isin: str = "GB0032089863",
    quantity: float | None = None,
    unit_price: float | None = None,
    dividend_amount: float | None = None,
    currency: str = "GBP",
    tx_id: int = 1,
) -> dict[str, Any]:
    return {
        "id": tx_id,
        "ticker": ticker,
        "isin": isin,
        "transaction_type": kind,
        "date": jour,
        "quantity": quantity,
        "unit_price": unit_price,
        "dividend_amount": dividend_amount,
        "net_cash_flow": dividend_amount,
        "currency": currency,
        "fees": 0.0,
    }


BOOK = [
    _tx("BUY", "2026-01-05", quantity=100.0, unit_price=149.80, tx_id=1),
    _tx("DIVIDEND", "2026-04-20", dividend_amount=66.0, tx_id=2),
]
#: 0,66 GBP par action le 2026-03-06, servi par la source en PENCE : 66.
PLAN = {"NXT.L": [(date(2026, 3, 6), 0.66)]}
AS_OF = date(2026, 12, 25)


def test_sans_devise_de_cotation_le_statut_est_UNKNOWN() -> None:
    """Et le defaut de l'argument est l'absence, pas un accord."""
    groups = reconcile_by_isin(BOOK, PLAN, as_of=AS_OF)
    assert len(groups) == 1
    assert groups[0]["currency"] == "GBP"
    assert groups[0]["quote_currency"] is None
    assert groups[0]["currency_status"] == cc.UNKNOWN


def test_la_cotation_en_PENCE_contre_des_ordres_en_LIVRES_est_NOMMEE() -> None:
    groups = reconcile_by_isin(
        BOOK, PLAN, as_of=AS_OF, quote_currencies={"NXT.L": "GBp"}
    )
    assert groups[0]["quote_currency"] == "GBp"
    assert groups[0]["currency_status"] == cc.MINOR_UNIT


def test_deux_devises_qui_coincident_donnent_MATCH() -> None:
    groups = reconcile_by_isin(
        BOOK, PLAN, as_of=AS_OF, quote_currencies={"NXT.L": "GBP"}
    )
    assert groups[0]["currency_status"] == cc.MATCH


def test_le_DIVIDENDE_entre_dans_le_jeu_de_devises() -> None:
    """Le defaut : il en etait EXCLU, et c'est lui que le rapport divise.

    Une ligne dont tous les ORDRES sont en livres mais dont le dividende a ete
    credite en euros sortait etiquetee `GBP`, sans rien pour le dire.
    """
    livre = [
        BOOK[0],
        _tx("DIVIDEND", "2026-04-20", dividend_amount=66.0, currency="EUR", tx_id=2),
    ]
    groups = reconcile_by_isin(livre, PLAN, as_of=AS_OF)
    assert groups[0]["currency"] is None, (
        "deux devises sur la ligne : on ne choisit pas"
    )


def test_une_devise_VIDE_ne_fabrique_pas_une_seconde_devise() -> None:
    """Le revers du test precedent, et il mord dans l'autre sens.

    Une colonne non remplie dans le jeu ferait croire a une ligne ambigue et
    mettrait `currency` a `null` sur une ligne parfaitement homogene : un refus
    pour une donnee manquante, pas pour un desaccord.
    """
    livre = [
        BOOK[0],
        _tx("DIVIDEND", "2026-04-20", dividend_amount=66.0, currency="  ", tx_id=2),
    ]
    groups = reconcile_by_isin(livre, PLAN, as_of=AS_OF)
    assert groups[0]["currency"] == "GBP"


def test_le_champ__pct_est_une_FRACTION_et_le_nouveau_nom_le_dit() -> None:
    """`recorded_pct_of_gross` vaut 0,732 chez AIXA : une fraction.

    C'est la confusion que D269 a refusee EN ENTREE, trouvee ici EN SORTIE.
    L'ancien nom reste servi — un champ se deprecie, il ne se supprime pas sous
    un consommateur — et les deux portent le meme nombre.
    """
    groups = reconcile_by_isin(
        BOOK, PLAN, as_of=AS_OF, quote_currencies={"NXT.L": "GBP"}
    )
    lignes = groups[0]["result"]["detachments"]
    assert lignes, "le detachement doit etre rapproche"
    for ligne in lignes:
        assert (
            ligne["recorded_fraction_of_gross"] == ligne["recorded_pct_of_gross"]
        )
        if ligne["recorded_fraction_of_gross"] is not None:
            assert 0.0 < ligne["recorded_fraction_of_gross"] < 2.0, (
                "une FRACTION, pas un pourcentage : au-dessus de 2 le nom "
                "`_pct` serait le bon et celui-ci le mauvais"
            )


def test_la_ligne_SERVIE_porte_les_deux_devises() -> None:
    """`unrecorded_payments` sert le statut, pas seulement la devise d'ordre."""
    seul_achat = [BOOK[0]]
    out = unrecorded_payments(
        seul_achat,
        PLAN,
        as_of=AS_OF,
        quote_currencies={"NXT.L": "GBp"},
    )
    lignes = out["missing"] + out["awaiting"]
    assert lignes, "un detachement non saisi doit remonter"
    for ligne in lignes:
        assert ligne["currency"] == "GBP"
        assert ligne["quote_currency"] == "GBp"
        assert ligne["currency_status"] == cc.MINOR_UNIT


# ---------------------------------------------------------------------------
# La fiche fiscale : le rapport n'est pas juge quand une devise manque
# ---------------------------------------------------------------------------


def test_la_fiche_REFUSE_de_juger_une_cotation_en_sous_unite() -> None:
    """Le defaut : les ordres et le paiement s'accordent, donc l'ancien test
    PASSAIT, et le rapport sortait faux d'un facteur exactement 100."""
    fiche = ts.tax_sheet(
        BOOK, PLAN, as_of=AS_OF, quote_currencies={"NXT.L": "GBp"}
    )
    juges = fiche["french_levy"]["judged"]
    assert juges, "le dividende saisi doit etre juge"
    for ligne in juges:
        assert ligne["received_over_gross"] is None, (
            f"rapport servi a {ligne['received_over_gross']} sur une cotation "
            "en pence et des ordres en livres : faux d'un facteur 100."
        )
        assert ligne["proves_no_french_levy"] is None
        assert ligne["reason"] == cc.MINOR_UNIT


def test_la_fiche_REFUSE_de_juger_sans_devise_de_cotation() -> None:
    """`unknown` n'est pas un accord, et il ne laisse pas passer le rapport."""
    fiche = ts.tax_sheet(BOOK, PLAN, as_of=AS_OF)
    for ligne in fiche["french_levy"]["judged"]:
        assert ligne["received_over_gross"] is None
        assert ligne["reason"] == cc.UNKNOWN


def test_la_fiche_JUGE_quand_les_trois_devises_coincident() -> None:
    """Le contre-test : la garde ne bloque pas tout.

    Sans lui, refuser partout passerait les deux tests precedents sans rien
    prouver — et casserait la fiche sur le portefeuille reel.
    """
    fiche = ts.tax_sheet(
        BOOK, PLAN, as_of=AS_OF, quote_currencies={"NXT.L": "GBP"}
    )
    juges = fiche["french_levy"]["judged"]
    assert juges
    for ligne in juges:
        assert ligne["received_over_gross"] is not None, ligne
        assert ligne["reason"] != cc.UNKNOWN


# ---------------------------------------------------------------------------
# Le controle de cloture : un facteur 100 se NOMME
# ---------------------------------------------------------------------------


JOUR = date(2026, 12, 24)


@pytest.mark.parametrize(
    "reference, second",
    [
        (149.80, 14_980.0),   # livres contre pence
        (14_980.0, 149.80),   # pence contre livres
        (274.31, 27_431.0),   # un prix sans rapport, meme signature
        (27_431.0, 274.31),
    ],
)
def test_un_facteur_100_exact_est_dit_unit_mismatch(reference, second) -> None:
    """La signature est INDEPENDANTE du prix, et c'est tout son interet.

        second = 100 x reference  ->  +990 000 bps
        second = reference / 100  ->   -9 900 bps
    """
    check = check_one("NXT.L", JOUR, reference, second)
    assert check.verdict == DISAGREE, "deux nombres differents restent un desaccord"
    assert check.unavailable_reason == REASON_SCALE_MISMATCH
    assert round(check.ecart_bps, 2) in [round(v, 2) for v in SCALE_MISMATCH_BPS]


@pytest.mark.parametrize(
    "reference, second",
    [
        (149.80, 157.29),     # un vrai desaccord de 5 %
        (149.80, 14_981.5),   # 100,01x : ce n'est PLUS la signature
        (149.80, 1_498.0),    # un facteur 10, pas 100
        (149.80, 149.80),     # un accord
    ],
)
def test_ce_qui_n_est_PAS_un_facteur_100_ne_le_dit_pas(reference, second) -> None:
    """La tolerance est la MEME que celle du verdict : 1 bp.

    Au-dela, ce n'est plus un facteur 100 exact, donc on n'a pas le droit de le
    dire. Un `unit_mismatch` pose sur un vrai desaccord de prix enverrait
    chercher la panne au mauvais endroit — exactement le defaut qu'il corrige.
    """
    check = check_one("NXT.L", JOUR, reference, second)
    assert check.unavailable_reason != REASON_SCALE_MISMATCH


def test_le_verdict_n_est_PAS_change_par_la_raison() -> None:
    """On ne declare pas un accord sur deux nombres differents.

    Seule la CAUSE du desaccord est nommee. Et rien n'est corrige : laquelle
    des deux unites est la bonne ne se deduit pas de l'ecart.
    """
    check = check_one("NXT.L", JOUR, 149.80, 14_980.0)
    assert check.verdict == DISAGREE
    assert check.reference_close == 149.80
    assert check.second_close == 14_980.0
