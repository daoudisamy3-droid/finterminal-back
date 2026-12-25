"""D271 - la devise d'une position n'etait comparee a rien.

Deux defauts distincts, et ils ne sont pas du meme ordre :

(A) ATTEIGNABLE AUJOURD'HUI. Un titre achete dans DEUX devises voyait ses
    totaux natifs additionnes sans conversion, sous l'etiquette du DERNIER
    ordre. `TRANSACTION_CURRENCIES` accepte EUR et USD : les deux sont
    saisissables.

(B) LATENT. La devise de la position n'etait jamais comparee a celle de la
    COTATION, d'ou vient le prix.

Mesure : `docs/phase0/d271-devise-position.md`.
"""

from __future__ import annotations

import asyncio

from typing import Any

import pytest

from app.services import currency_compare as cc
from app.services.portfolio_engine import compute_positions
from app.services.portfolio_service import (
    PortfolioService,
    REASON_CURRENCY,
    REASON_CURRENCY_MIXED,
    REASON_PRICE,
    _devise_cotee,
)
from app.services.risk_metrics import normalize_currency


def tx(
    tx_id: int,
    kind: str,
    jour: str,
    quantity: float | None,
    unit_price: float | None,
    currency: str,
    *,
    ticker: str = "X",
    fx: float | None = 1.0,
    fees: float = 0.0,
) -> dict[str, Any]:
    return {
        "id": tx_id,
        "ticker": ticker,
        "isin": "GB0000000000",
        "transaction_type": kind,
        "date": jour,
        "quantity": quantity,
        "unit_price": unit_price,
        "currency": currency,
        "fees": fees,
        "company": "X plc",
        "fx_rate_to_eur": fx,
    }


def _ligne(txs: list[dict[str, Any]]) -> dict[str, Any]:
    out = compute_positions(txs)["open_positions"]
    assert len(out) == 1, out
    return out[0]


# ---------------------------------------------------------------------------
# (A) Deux devises d'ordre sur la meme ligne
# ---------------------------------------------------------------------------


MELANGE = [
    tx(1, "BUY", "2026-01-05", 100.0, 10.0, "USD"),
    tx(2, "BUY", "2026-06-05", 50.0, 11.0, "EUR"),
]


def test_le_PREMIER_ordre_nomme_la_ligne_pas_le_dernier() -> None:
    """`currency = tx.get("currency") or currency` laissait gagner le DERNIER.

    Le premier plutot que le dernier parce qu'une ligne se nomme par son
    ouverture : le dernier ordre peut etre une vente partielle, qui ne
    redefinit pas la devise d'une position constituee.
    """
    assert _ligne(MELANGE)["currency"] == "USD"
    # Et dans l'autre sens, pour que le test ne passe pas par hasard.
    inverse = [
        tx(1, "BUY", "2026-01-05", 100.0, 10.0, "EUR"),
        tx(2, "BUY", "2026-06-05", 50.0, 11.0, "USD"),
    ]
    assert _ligne(inverse)["currency"] == "EUR"


def test_les_totaux_NATIFS_sortent_null_sur_un_melange() -> None:
    """Le defaut mesure : 100 x 10 USD + 50 x 11 EUR = 1 550,0 sous `EUR`.

    Et un PRU de 10,33, moyenne ponderee de dollars et d'euros. Les deux
    nombres etaient servis, et rien ne disait qu'il y avait eu deux devises.
    """
    ligne = _ligne(MELANGE)
    assert ligne["currency_mixed"] is True
    assert ligne["order_currencies"] == ["EUR", "USD"]
    for champ in (
        "pru",
        "total_invested_native",
        "realized_pnl_native",
        "dividends_received_native",
        "fees_native",
        "gross_invested_native",
    ):
        assert ligne[champ] is None, (
            f"{champ} = {ligne[champ]} : une somme de deux devises n'a pas "
            "d'unite, et la servir sous l'etiquette de l'une des deux est "
            "exactement le chiffre plausible et faux que ce depot refuse."
        )


def test_les_totaux_en_EUROS_restent_SERVIS_sur_un_melange() -> None:
    """Le contre-test, et il est la moitie de la decision.

    Chaque montant a ete converti au change de SON jour d'ordre, un par un :
    les totaux en euros sont JUSTES. Les annuler aussi aurait fait disparaitre
    une ligne qui existe, et c'est la difference entre nommer un defaut et
    effacer une donnee.
    """
    ligne = _ligne(MELANGE)
    assert ligne["gross_invested_eur"] == 1_550.0
    assert ligne["quantity_held"] == 150.0
    assert ligne["status"] == "OPEN"


def test_UNE_seule_devise_ne_change_RIEN() -> None:
    """La garde ne doit pas mordre sur le cas normal.

    Sans ce test, annuler les natifs de TOUTES les lignes passerait les deux
    precedents sans rien prouver — et casserait le portefeuille reel, dont les
    six lignes de titres portent une devise chacune.
    """
    propre = [
        tx(1, "BUY", "2026-01-05", 100.0, 10.0, "USD"),
        tx(2, "BUY", "2026-06-05", 50.0, 11.0, "USD"),
    ]
    ligne = _ligne(propre)
    assert ligne["currency_mixed"] is False
    assert ligne["order_currencies"] == ["USD"]
    assert ligne["total_invested_native"] == 1_550.0
    assert round(ligne["pru"], 4) == 10.3333


def test_une_devise_VIDE_ne_fabrique_pas_un_melange() -> None:
    """Une colonne non remplie n'est pas une seconde devise.

    Le revers de la garde, et il mord dans l'autre sens : un refus pour une
    donnee manquante au lieu d'un refus pour un desaccord.
    """
    ligne = _ligne([
        tx(1, "BUY", "2026-01-05", 100.0, 10.0, "USD"),
        tx(2, "BUY", "2026-06-05", 50.0, 11.0, "   "),
    ])
    assert ligne["currency_mixed"] is False
    assert ligne["order_currencies"] == ["USD"]
    assert ligne["total_invested_native"] == 1_550.0


def test_la_CASSE_n_est_pas_normalisee_a_la_lecture() -> None:
    """`GBp` doit rester `GBp` dans `order_currencies`.

    Un `.upper()` a la lecture effacerait la seule chose qui permette de
    reconnaitre une sous-unite. Le portefeuille ne peut pas saisir `GBp`
    aujourd'hui (`TRANSACTION_CURRENCIES` n'a que EUR et USD), et c'est
    precisement pourquoi la garde doit etre posee AVANT que ce soit possible.
    """
    ligne = _ligne([tx(1, "BUY", "2026-01-05", 100.0, 10.0, "GBp")])
    assert ligne["currency"] == "GBp"
    assert ligne["order_currencies"] == ["GBp"]


def test_GBp_et_GBP_sur_la_meme_ligne_sont_un_MELANGE() -> None:
    """Et c'est le cas le plus vicieux : un facteur 100, pas un taux.

    Les deux codes ne different que par une minuscule, et un `.upper()` les
    aurait confondus — donc additionnes, donc un total faux d'un facteur 100
    sur la part en pence, sans aucun signal.
    """
    ligne = _ligne([
        tx(1, "BUY", "2026-01-05", 100.0, 1_000.0, "GBp"),
        tx(2, "BUY", "2026-06-05", 50.0, 10.0, "GBP"),
    ])
    assert ligne["currency_mixed"] is True
    assert ligne["order_currencies"] == ["GBP", "GBp"]
    assert ligne["total_invested_native"] is None


# ---------------------------------------------------------------------------
# (B) La devise de la COTATION contre celle de la POSITION
# ---------------------------------------------------------------------------


def test_la_devise_de_cotation_se_lit_SANS_upper_et_jamais_vide() -> None:
    assert _devise_cotee({"currency": "GBp"}) == "GBp"
    assert _devise_cotee({"currency": "  GBp "}) == "GBp"
    assert _devise_cotee({"currency": "  "}) is None
    assert _devise_cotee({"currency": None}) is None
    assert _devise_cotee({}) is None
    assert _devise_cotee(None) is None


def test_les_deux_raisons_de_devise_sont_DISTINCTES() -> None:
    """Deux defauts differents, deux etiquettes differentes.

    Les confondre ferait chercher un melange d'ordres la ou c'est la place qui
    cote dans une autre unite, et inversement.
    """
    assert REASON_CURRENCY != REASON_CURRENCY_MIXED
    assert REASON_CURRENCY == "quote_currency_differs_from_position_currency"
    assert REASON_CURRENCY_MIXED == "order_currencies_mixed"


# ---------------------------------------------------------------------------
# UNE table, pas deux
# ---------------------------------------------------------------------------


def test_la_table_des_sous_unites_n_existe_QU_UNE_FOIS() -> None:
    """Elle etait recopiee dans deux modules, a l'identique.

    `risk_metrics.normalize_currency` la portait depuis le chantier du
    rendement total ; D273 en a ecrit une seconde dans `currency_compare` sans
    voir la premiere. Deux tables des memes quatre sous-unites, qui auraient
    diverge a la cinquieme. C'est la regle que le depot applique deja a
    `total_return` — une seule implementation, reexportee, jamais recopiee —
    et elle a failli etre enfreinte sur une table de QUATRE LIGNES, c'est-a-dire
    la ou recopier ne coute rien sur le moment.
    """
    for code, majeure in cc.MAJOR_OF.items():
        assert normalize_currency(code) == majeure, code
    # Et le comportement hors table est inchange : `.upper()`.
    assert normalize_currency("usd") == "USD"
    assert normalize_currency("JPY") == "JPY"
    assert normalize_currency(None) is None
    assert normalize_currency("") is None


def test_un_rendement_n_a_PAS_de_probleme_de_sous_unite() -> None:
    """Pourquoi `normalize_currency` existe, et pourquoi elle aplatit.

    Un rendement est un RAPPORT : le facteur 100 se simplifie, donc `GBp` et
    `GBP` sont la meme devise de mesure et le signaler serait une fausse
    alerte. `currency_compare`, lui, sert des MONTANTS, ou le facteur 100 ne
    se simplifie pas. Les deux fonctions partagent la table et PAS la
    conclusion — c'est tout l'interet de les garder distinctes.
    """
    assert normalize_currency("GBp") == normalize_currency("GBP")
    assert cc.compare("GBp", "GBP") != cc.MATCH


# ---------------------------------------------------------------------------
# (B bis) LE CHEMIN REEL DE /summary, parce que le defi 6 est tombe a ZERO
# ---------------------------------------------------------------------------
#
# La premiere version de ce bloc RECALCULAIT la regle dans le test
# (`refuse = statut not in (MATCH, UNKNOWN)`) au lieu de la lire dans le code.
# Elle passait donc inchangee quand on retirait `UNKNOWN` de la garde : le defi
# n'a fait tomber AUCUN test. Un test qui recopie la regle teste la copie.
# Ceux-ci appellent `/summary`.


class _DB:
    def __init__(self, *txs: dict[str, Any]) -> None:
        self.txs = txs

    async def execute(self, _: Any) -> "_DB":
        return self

    def scalars(self) -> "_DB":
        return self

    def mappings(self) -> "_DB":
        return _DB()

    def all(self) -> list[Any]:
        return [_Row(tx) for tx in self.txs]


class _Row:
    def __init__(self, tx: dict[str, Any]) -> None:
        self.tx = tx

    def to_dict(self) -> dict[str, Any]:
        return dict(self.tx)


class _FX:
    async def get_eurusd_snapshot(self) -> dict[str, Any]:
        return {"rate": 1.1, "as_of": None}

    async def get_eurusd_daily_series(self, period: str) -> dict[str, float]:
        return {}


class _Yf:
    """Une source qui sert un prix ET une devise de cotation choisie."""

    def __init__(self, devise: str | None, prix: float | None = 12.0) -> None:
        self.devise = devise
        self.prix = prix

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        out: dict[str, Any] = {"regularMarketTime": 1_787_169_603}
        if self.prix is not None:
            out["regularMarketPrice"] = self.prix
        if self.devise is not None:
            out["currency"] = self.devise
        return out

    async def get_info(self, symbol: str) -> dict[str, Any]:
        return await self.get_quote_snapshot(symbol)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        return {}

    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        return []

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        return {}

    async def get_history(self, symbol: str, **_: Any) -> list[dict[str, Any]]:
        return []


def _ligne_servie(
    devise_cotation: str | None, *txs: dict[str, Any], prix: float | None = 12.0
) -> dict[str, Any]:
    payload = asyncio.run(
        PortfolioService(None, _FX(), _Yf(devise_cotation, prix)).get_portfolio_summary(
            _DB(*txs)
        )
    )
    lignes = payload["open_positions"]
    assert len(lignes) == 1, lignes
    return lignes[0]


ACHAT_USD = [tx(1, "BUY", "2026-01-05", 100.0, 10.0, "USD")]


def test_summary_VALORISE_quand_les_deux_devises_coincident() -> None:
    ligne = _ligne_servie("USD", *ACHAT_USD)
    assert ligne["currency_status"] == cc.MATCH
    assert ligne["quote_currency"] == "USD"
    assert ligne["valuation_unavailable_reason"] is None
    assert ligne["current_value_native"] == 1_200.0


def test_summary_VALORISE_quand_la_cotation_est_INCONNUE() -> None:
    """`unknown` ne bloque PAS, et c'est un arbitrage assume.

    La devise de cotation est un CONFORT de controle, pas une condition de
    service : une source muette sur ce seul champ ne doit pas vider le
    portefeuille. C'est ce test que le defi n°6 fait tomber.
    """
    ligne = _ligne_servie(None, *ACHAT_USD)
    assert ligne["quote_currency"] is None
    assert ligne["currency_status"] == cc.UNKNOWN
    assert ligne["valuation_unavailable_reason"] is None
    assert ligne["current_value_native"] == 1_200.0


def test_summary_REFUSE_une_cotation_en_SOUS_UNITE() -> None:
    """Le defaut : 100 x 12 PENCE servis comme 1 200 DOLLARS."""
    ligne = _ligne_servie("GBp", *ACHAT_USD)
    assert ligne["quote_currency"] == "GBp"
    assert ligne["currency_status"] == cc.MISMATCH
    assert ligne["valuation_unavailable_reason"] == REASON_CURRENCY
    assert ligne["current_value_native"] is None
    assert ligne["current_value_eur"] is None


def test_summary_REFUSE_une_cotation_dans_une_AUTRE_devise() -> None:
    ligne = _ligne_servie("EUR", *ACHAT_USD)
    assert ligne["currency_status"] == cc.MISMATCH
    assert ligne["valuation_unavailable_reason"] == REASON_CURRENCY
    assert ligne["current_value_native"] is None


def test_summary_NOMME_un_melange_d_ordres_sans_le_confondre() -> None:
    """Deux devises d'ordre : la raison est `order_currencies_mixed`.

    Et PAS `quote_currency_differs...` — la cotation est pourtant d'accord avec
    la devise servie. Deux defauts, deux etiquettes.
    """
    ligne = _ligne_servie("USD", *MELANGE)
    assert ligne["currency_status"] == cc.MATCH
    assert ligne["currency_mixed"] is True
    assert ligne["order_currencies"] == ["EUR", "USD"]
    assert ligne["valuation_unavailable_reason"] == REASON_CURRENCY_MIXED
    assert ligne["invested_native"] is None
    assert ligne["current_value_native"] is None
    # ET le coût en EUROS reste servi : 100 x 10 x 1,0 + 50 x 11 x 1,0.
    # `/summary` le reconstruisait par `natif x taux_pondéré`, c'est-à-dire
    # `cost_basis x (fx_cost / cost_basis)` — un aller-retour algébrique par un
    # rapport, qui LÈVE dès que le numérateur est `null`. Le moteur sert
    # maintenant `cost_basis_eur` directement.
    assert ligne["invested_eur"] == 1_550.0


def test_le_cout_en_EUROS_est_converti_ACHAT_PAR_ACHAT() -> None:
    """Et deux taux différents le prouvent, là où un seul ne prouverait rien.

    Avec `fx = 1,0` partout, une somme convertie au change du jour et une somme
    convertie au taux moyen donnent le MÊME nombre : le test ci-dessus passerait
    même si le mélange était converti d'un bloc. Ici 0,9 puis 1,0.
    """
    melange_deux_taux = [
        tx(1, "BUY", "2026-01-05", 100.0, 10.0, "USD", fx=0.9),
        tx(2, "BUY", "2026-06-05", 50.0, 11.0, "EUR", fx=1.0),
    ]
    ligne = _ligne_servie("USD", *melange_deux_taux)
    assert ligne["invested_native"] is None
    assert ligne["invested_eur"] == 100 * 10 * 0.9 + 50 * 11 * 1.0 == 1_450.0


def test_une_ligne_a_devise_UNIQUE_garde_son_arithmetique_AU_BIT_PRES() -> None:
    """Le contre-test, et la premiere version ne pouvait pas tomber.

    Elle pinnait une ligne a UN SEUL achat, ou `cost_basis x (fx_cost /
    cost_basis)` vaut `fx_cost` au bit pres : mesure sur **400 000 tirages a un
    ordre, ZERO ecart**. Faire lire `cost_basis_eur` a toutes les lignes ne
    faisait donc tomber aucun test.

    Les deux chemins divergent sur une **VENTE PARTIELLE** : la vente reduit
    `fx_cost` et `cost_basis` par deux operations distinctes, qui ne perdent pas
    le meme bit. Mesure sur 15 679 lignes tirees au sort : **659 desaccords,
    soit 4,2 %**, de l'ordre de 1e-12 sur 1e4. Le cas ci-dessous est l'un
    d'eux, recopie tel quel.

    C'est pour cela que le chemin d'origine est GARDE la ou il s'applique :
    les quatre lignes du portefeuille reel ont plusieurs ordres, et ce correctif
    ne doit deplacer aucun chiffre servi.
    """
    vente_partielle = [
        tx(1, "BUY", "2026-08-15", 40.666883, 31.4, "USD", fx=1.02002308, fees=1.2),
        tx(2, "BUY", "2026-07-15", 46.577538, 64.81, "USD", fx=1.02002308, fees=0.94),
        tx(3, "BUY", "2026-08-15", 27.555731, 239.03, "USD", fx=1.02002308, fees=0.86),
        tx(4, "SELL", "2026-07-15", 14.937358, 160.03, "USD", fx=1.02002308, fees=0.62),
    ]
    ligne = _ligne(vente_partielle)
    aller_retour = ligne["total_invested_native"] * ligne["weighted_fx_rate"]
    assert aller_retour != ligne["cost_basis_eur"], (
        "ce cas a ete choisi PARCE QUE les deux chemins divergent ; s'ils "
        "coincident, le contre-test ci-dessous ne prouve plus rien"
    )
    servi = _ligne_servie("USD", *vente_partielle)
    assert repr(servi["invested_eur"]) == repr(aller_retour)


def test_le_PRIX_absent_l_emporte_sur_le_melange_de_devises() -> None:
    """L'ordre des raisons, et la premiere version ne le testait pas.

    Mettre `order_currencies_mixed` avant `price_unavailable` dans la chaine ne
    faisait tomber aucun test : le seul cas de melange avait un prix. Un prix
    absent est la cause la plus en amont — sans prix il n'y a rien a valoriser,
    quelles que soient les devises — donc il doit etre nomme en premier.
    """
    ligne = _ligne_servie(None, *MELANGE, prix=None)
    assert ligne["current_price_native"] is None
    assert ligne["currency_mixed"] is True
    assert ligne["valuation_unavailable_reason"] == REASON_PRICE
