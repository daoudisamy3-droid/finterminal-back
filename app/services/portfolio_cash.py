"""Solde de liquidités : calculé, chiffré, et servi `null`.

Module stdlib pur. Il additionne ce que la base sait — versements, achats,
ventes, dividendes — et rend un solde dont la conclusion est qu'**on ne peut
pas le servir**. Le calcul n'est pas là pour être affiché : il est là pour que
l'écart soit CHIFFRÉ plutôt que soupçonné.

## Ce que la décision D3 autorise, et ce que l'item 19 demandait

D3 : « **Non, `DEPOSIT` seul**, pas de solde de liquidités. » L'item 19 demandait
un solde. Le §13.7 avait tranché le conflit : l'item 19 est une **dérivée en
lecture** — aucune table, aucun type au-delà de `DEPOSIT` — donc D3 l'autorise,
à condition qu'il serve `null` plutôt qu'un négatif.

Le §13.7 mesurait alors **−144,77 €**, faute de tout versement saisi. Cinq
versements ont été saisis depuis. Le solde reste faux, et **plus mal qu'avant**.

## Ce que ça vaut aujourd'hui, mesuré au 2026-08-22

```
  dépôts saisis      :   180,71 EUR   (5 lignes)
  - achats           :   335,92 EUR
  + ventes           :   144,99 EUR
  + dividendes       :     1,03 EUR
  = cash calculé     :    -9,18 EUR

  solde Revolut réel :   115,91 USD = 99,25 EUR (spot 1,167815)
  ECART              : -108,43 EUR
```

**Le solde calculé est négatif de 9,18 € quand le solde réel est positif de
99,25 €.** Cent huit euros d'écart sur un portefeuille de 217 € : l'erreur vaut
la moitié du portefeuille.

Et par poche de devise, sans jamais convertir — la forme la plus honnête d'un
total qui mélange USD et EUR :

```
  poche EUR :  +43,85 EUR
  poche USD :  -64,62 USD     contre 115,91 USD réels -> écart -180,53 USD
```

## Les deux mouvements que la base ne SAIT PAS représenter

**1. Le retrait.** `DEPOSIT` exige un `net_cash_flow` strictement positif, et
c'est délibéré : « un retrait n'est PAS un dépôt négatif » — le représenter
ainsi ferait dire « versé » à un décaissement, et la cadence DCA compterait un
retrait comme un apport. Deux retraits réels existent, le 2026-07-16 :
**−18,83 €** et **−38,65 $** (−33,70 € au change du jour), soit **−52,53 €**.

**Contre-intuition importante :** ajouter un type `WITHDRAWAL` ne rapprocherait
PAS le calcul de la réalité, il l'en **éloignerait**. Les retraits sont des
sorties : les compter ferait passer le solde de −9,18 € à **−61,71 €**, et
l'écart de −108,43 € à **−160,96 €**.

**2. La conversion de devise.** Revolut convertit des euros en dollars pour
acheter un titre américain ; ce mouvement déplace de l'argent d'une poche à
l'autre sans qu'aucune transaction ne l'enregistre. C'est ce qui explique la
poche USD à −64,62 $ : les dollars sont arrivés, la base ne sait pas d'où.

**C'est le terme DOMINANT.** Il manque environ **219 $ d'entrées non
enregistrées** sur la seule poche USD (180,53 de gap + 38,65 de retrait), soit
davantage que tous les versements saisis. Un type `WITHDRAWAL` seul ne
refermerait donc rien.

## Pourquoi `null` reste, et ce qui le lèvera

`UNREPRESENTABLE_MOVEMENTS` **est la porte**, et pas un `None` écrit en dur : le
solde est servi `null` tant que ce tuple n'est pas vide. Le jour où les deux
types existent, le vider suffit — un test verrouille ce lien, pour que la porte
ne se rouvre pas par mégarde et ne reste pas fermée par oubli.

Servir un solde positif « parce qu'il est positif » serait la faute exacte que
ce module évite : un solde plausible est indiscernable d'un solde juste, et
c'est bien pire qu'un `null`. Le négatif, lui, se voit — c'est le seul contrôle
interne dont on dispose, et il **prouve** que des mouvements manquent sans
jamais prouver l'inverse.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Mapping, Sequence

from app.services.portfolio_engine import _fx_for, _num

logger = logging.getLogger(__name__)

# Mouvements réels que `transactions` ne sait pas porter. **Tant que ce tuple
# n'est pas vide, `cash_eur` reste `null`.** Le vider est ce qui lèvera la
# garde, et rien d'autre — surtout pas un solde qui aurait l'air correct.
UNREPRESENTABLE_MOVEMENTS: tuple[str, ...] = ("WITHDRAWAL", "CURRENCY_CONVERSION")

REASON_UNREPRESENTABLE = "unrepresentable_movements"
REASON_NO_DEPOSIT = "no_deposit_recorded"
REASON_NEGATIVE = "negative_computed_balance"
REASON_FX_UNKNOWN = "fx_unknown"


def compute_cash(transactions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Solde calculé, ses composantes, ses poches — et pourquoi il n'est pas servi.

    `cash_eur` est **toujours `null`** tant que `UNREPRESENTABLE_MOVEMENTS` porte
    quelque chose. `diagnostics.computed_eur` porte le chiffre : il est là pour
    être comparé à un relevé de courtier, pas pour être affiché comme un solde.

    Les composantes sont converties au taux de CHAQUE transaction, celui du jour
    où l'argent a bougé. Convertir un total au spot d'aujourd'hui daterait de
    maintenant des mouvements de mars.
    """
    deposits_eur = 0.0
    purchases_eur = 0.0
    sales_eur = 0.0
    dividends_eur = 0.0
    deposits = 0
    fx_known = True
    pockets: dict[str, float] = defaultdict(float)

    for tx in transactions:
        ttype = str(tx.get("transaction_type", "")).upper()
        currency = (tx.get("currency") or "EUR").upper()
        fx = _fx_for(tx)
        gross = _num(tx.get("quantity")) * _num(tx.get("unit_price"))
        fee = _num(tx.get("fees"))

        if ttype == "DEPOSIT":
            amount = _num(tx.get("net_cash_flow"))
            deposits += 1
            pockets[currency] += amount
            if fx is None:
                fx_known = False
            else:
                deposits_eur += amount * fx
        elif ttype == "BUY":
            amount = gross + fee
            pockets[currency] -= amount
            if fx is None:
                fx_known = False
            else:
                purchases_eur += amount * fx
        elif ttype == "SELL":
            amount = gross - fee
            pockets[currency] += amount
            if fx is None:
                fx_known = False
            else:
                sales_eur += amount * fx
        elif ttype == "DIVIDEND":
            amount = tx.get("dividend_amount")
            if amount is None:
                amount = tx.get("net_cash_flow")
            amount = _num(amount)
            pockets[currency] += amount
            if fx is None:
                fx_known = False
            else:
                dividends_eur += amount * fx

    computed = deposits_eur - purchases_eur + sales_eur + dividends_eur

    # L'ordre des raisons va du plus STRUCTUREL au plus circonstanciel : tant
    # que des mouvements réels ne sont pas représentables, le reste ne fait que
    # décrire un chiffre dont on sait déjà qu'il est faux.
    if UNREPRESENTABLE_MOVEMENTS:
        reason = REASON_UNREPRESENTABLE
    elif not fx_known:
        reason = REASON_FX_UNKNOWN
    elif deposits == 0:
        reason = REASON_NO_DEPOSIT
    elif computed < 0:
        reason = REASON_NEGATIVE
    else:
        reason = None

    return {
        # `null` par construction tant que la porte est fermée. Le jour où elle
        # s'ouvre, c'est `computed` qui sort ici — et pas avant.
        "cash_eur": computed if reason is None else None,
        "cash_unavailable_reason": reason,
        "cash_diagnostics": {
            # Le chiffre. À comparer à un relevé, jamais à afficher comme un
            # solde : servir un montant faux dans un champ qui s'appelle
            # « solde » est exactement ce que ce module refuse.
            "computed_eur": computed if fx_known else None,
            "deposits_eur": deposits_eur if fx_known else None,
            "purchases_eur": purchases_eur if fx_known else None,
            "sales_eur": sales_eur if fx_known else None,
            "dividends_eur": dividends_eur if fx_known else None,
            "deposits_count": deposits,
            # Sans AUCUNE conversion : un total qui mélange USD et EUR au spot
            # du jour daterait de maintenant des mouvements de mars. Les poches
            # sont la forme honnête du même calcul.
            "pockets_native": dict(sorted(pockets.items())),
            "unrepresentable_movements": list(UNREPRESENTABLE_MOVEMENTS),
            "note": (
                "Solde CALCULÉ depuis les transactions, servi `null` tant que "
                "des mouvements réels ne sont pas représentables — retraits "
                "(DEPOSIT exige un flux positif) et conversions de devise "
                "internes au courtier. Mesuré au 2026-08-22 : calculé "
                "-9,18 EUR contre 115,91 USD (99,25 EUR) réellement en compte, "
                "soit 108,43 EUR d'écart. Un type WITHDRAWAL seul "
                "ÉLOIGNERAIT le calcul de la réalité : les deux retraits réels "
                "du 16/07 valent -52,53 EUR."
            ),
        },
    }
