"""Solde de liquidités : calculé, servi, et converti au spot.

Module stdlib pur. Il additionne ce que la base sait — versements, retraits,
achats, ventes, dividendes — et rend un solde par POCHE de devise, plus un
total en euros.

## Trois chantiers, et le dernier a renversé le précédent

**1.** Le §13.7 mesurait −144,77 €, faute de tout versement saisi. Le solde
était servi `null` derrière `UNREPRESENTABLE_MOVEMENTS`, et c'était juste : des
mouvements réels — retraits, conversions — n'avaient aucun type pour les
porter.

**2.** La PR #84 a ajouté `WITHDRAWAL`, **enregistré comme un fait et non
consommé** : les poches ne le soustrayaient pas. Délibérément — le soustraire
seul faisait passer le solde de −9,18 € à −61,71 € contre +99,25 € réels, donc
l'ÉLOIGNAIT de la réalité tant que les conversions manquaient.

**3.** `docs/phase0/currency-conversion.md` recommandait un sixième type
`CURRENCY_CONVERSION`. **Cette recommandation est caduque, et sur un fait
nouveau** : le relevé du courtier montre que toutes les conversions se font sur
le compte PERSONNEL, hors du compte de courtage. Côté courtage il n'existe que
des entrées et des sorties, chacune dans UNE SEULE devise. Une conversion s'y
lit donc comme une paire `WITHDRAWAL` (devise sortante) + `DEPOSIT` (devise
entrante), avec les types qui existent déjà. Il n'y a rien à ajouter, et c'est
pourquoi `UNREPRESENTABLE_MOVEMENTS` a disparu plutôt que d'être vidé : le
tuple nommait un manque de MODÈLE, et le manque était un manque de DONNÉE.

Cf. `docs/cash-served.md` pour la décision et sa trace.

**4.** D65-2a (2026-11-28, Daoudi au ticket `#654`) : la paire reste deux lignes
d'une devise chacune, mais elle reçoit ses propres types, `FX_CONVERSION_OUT` et
`FX_CONVERSION_IN`, pour qu'un change ne compte plus comme un versement. Ici rien
ne change de valeur : une jambe bouge sa poche comme le retrait ou le versement
qu'elle était (`docs/phase0/type-change.md`).

## Ce que ça vaut, mesuré sur les 46 transactions réelles au 2026-09-13

Rapprochées ligne à ligne avec le relevé depuis février :

```
  poche EUR :   +130,0000 EUR
  poche USD :     +0,0114 USD      <- un ZERO MESURE
  cash_eur  :   +130,0098 EUR      (poche USD convertie au spot)
```

**La poche EUR tombe sur 130,00 € RONDS**, et ce n'est pas une coïncidence :
c'est la signature d'un rapprochement réussi. La poche USD vaut onze
millièmes de dollar — le compte dollar est vidé, à l'arrondi près.

## Le centime de la poche USD, et pourquoi il ne se force pas

Les ordres sont RECOMPOSÉS ici (`quantité × prix ± frais`), pas lus dans
`net_cash_flow`. Sur les achats l'écart est du bruit flottant, ~1e-7. **Sur les
quatre ventes il est réel** : le courtier arrondit le produit d'une vente
fractionnaire, et le relevé porte l'arrondi là où la formule porte le produit.

```
  id 21  SELL VOXR   net 43,75   recomposé 43,75778813   ecart -0,00778813
  id 10  SELL NVO    net 98,08   recomposé 98,08347289   ecart -0,00347289
  id 3   SELL CRWD   net 25,98   recomposé 25,98009995   ecart -0,00009995
  id 22  SELL VOXR   net -1,12   recomposé -1,11997000   ecart -0,00003000
                                             total       -0,01139097
```

Les quatre ventes expliquent **la totalité** des 0,01139 mesurés. Lire
`net_cash_flow` donnerait exactement 0,00 — ce n'est pas fait ici : changer la
formule dépasse le périmètre, et l'écart vaut un centime sur un compte vidé.
Le test l'énonce et l'attribue plutôt que de l'arrondir.

## `cash_eur` et `computed_eur` répondent à DEUX questions

- **`cash_eur`** est un SOLDE : les poches, la non-EUR convertie au **spot du
  jour**. Des dollars détenus maintenant valent le taux de maintenant.
- **`computed_eur`** est un FLUX : chaque mouvement converti au taux de SON
  jour. C'est le chiffre à rapprocher d'un relevé, pas à afficher comme solde.

Mesuré : 130,01 € contre 131,41 €. **L'écart de 1,40 € est la dérive de change
RÉALISÉE** sur les mouvements en dollars — entrés à un taux, sortis à un autre.
La poche USD étant vide, c'est tout ce qu'il reste de cette histoire. Ni l'un
ni l'autre n'est faux ; ils ne mesurent pas la même chose.

## Un zéro mesuré se sert, un inconnu se dit `null`

Trois raisons peuvent encore rendre le solde inservable, et aucune n'est un
zéro :

- **`fx_unknown`** — une poche étrangère est non nulle et le spot manque.
  Servir les seuls euros en taisant la poche dollar rendrait un nombre
  plausible et incomplet.
- **`no_deposit_recorded`** — aucun versement, donc rien qui ressemble à un
  compte alimenté. La raison du §13.7, conservée : elle redeviendra la bonne
  sur un portefeuille neuf.
- **`negative_computed_balance`** — on ne dépense pas des liquidités qu'on n'a
  pas. Un solde négatif PROUVE qu'un mouvement manque, sans jamais prouver
  l'inverse.

Un taux manquant sur UNE transaction ne ferme pas la porte : il rend `null` les
composantes en euros, qui convertissent, mais **pas les poches**, qui ne
convertissent rien. Le solde reste donc servi.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Mapping, Sequence

from app.services.portfolio_engine import _fx_for, _num

logger = logging.getLogger(__name__)

# `UNREPRESENTABLE_MOVEMENTS` a été SUPPRIMÉ, pas vidé, et la nuance est le
# coeur de ce chantier. Le tuple nommait des mouvements que le MODÈLE ne savait
# pas porter. Le relevé du courtier a montré que le modèle les portait déjà :
# ce qui manquait était la DONNÉE. Un tuple vide aurait laissé croire qu'une
# porte existe encore et qu'elle est ouverte ; il n'y a plus de porte.
#
# Ce qui reste est un seuil de nullité flottante, pour décider si une poche
# étrangère a besoin d'un taux. Une poche à zéro exact n'en demande aucun.
_POCKET_EPS = 1e-12

REASON_NO_DEPOSIT = "no_deposit_recorded"
REASON_NEGATIVE = "negative_computed_balance"
REASON_FX_UNKNOWN = "fx_unknown"

# Devise de référence. Sa poche ne se convertit pas : un euro vaut un euro.
BASE_CURRENCY = "EUR"


def compute_cash(
    transactions: Sequence[Mapping[str, Any]],
    *,
    usd_to_eur: float | None = None,
) -> dict[str, Any]:
    """Solde par poche, total en euros, composantes — et pourquoi le cas échéant.

    `usd_to_eur` est le **spot du jour**, celui que `/summary` sert déjà dans
    `fx_rate_eurusd` avec sa provenance et son `fx_as_of`. Il est INJECTÉ et
    jamais lu ici : ce module reste stdlib pur et testable sans réseau, comme
    `compute_positions`. Passé à `None`, une poche étrangère non nulle rend le
    solde `null` avec sa raison — jamais un total amputé de cette poche.

    Deux grandeurs sortent, et elles ne répondent pas à la même question :

    - **`cash_eur`** — un SOLDE. Les poches, la non-EUR convertie au spot.
    - **`cash_diagnostics.computed_eur`** — un FLUX. Chaque mouvement converti
      au taux de SON jour. À rapprocher d'un relevé, pas à afficher.

    Leur écart est la dérive de change réalisée sur les mouvements en devise.
    Mesuré sur les 46 lignes réelles : 130,01 € contre 131,41 €, soit 1,40 €.
    """
    deposits_eur = 0.0
    withdrawals_eur = 0.0
    purchases_eur = 0.0
    sales_eur = 0.0
    dividends_eur = 0.0
    fx_out_eur = 0.0
    fx_in_eur = 0.0
    deposits = 0
    withdrawals = 0
    fx_out = 0
    fx_in = 0
    fx_known = True
    pockets: dict[str, float] = defaultdict(float)

    for tx in transactions:
        ttype = str(tx.get("transaction_type", "")).upper()
        currency = (tx.get("currency") or BASE_CURRENCY).upper()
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
        elif ttype == "WITHDRAWAL":
            # STRICTEMENT SYMÉTRIQUE DU VERSEMENT, et c'est tout le correctif.
            # `net_cash_flow` est positif sur les deux — le sens est porté par
            # le type, pas par le signe (`CASH_MOVEMENTS`, routes/portfolio.py)
            # — donc la seule différence est ce `-=`.
            #
            # Le retrait était enregistré et INERTE depuis la PR #84 : les
            # poches ne le voyaient pas. C'était délibéré, parce que le
            # soustraire seul éloignait le solde de la réalité tant que les
            # conversions manquaient. Le relevé a levé cette condition.
            amount = _num(tx.get("net_cash_flow"))
            withdrawals += 1
            pockets[currency] -= amount
            if fx is None:
                fx_known = False
            else:
                withdrawals_eur += amount * fx
        elif ttype in ("FX_CONVERSION_OUT", "FX_CONVERSION_IN"):
            # Les jambes d'un change (D65-2a) bougent leur poche EXACTEMENT
            # comme le retrait et le versement qu'elles étaient : ce sont de
            # vrais mouvements du compte. Sans cette branche, requalifier la
            # paire du 3 mars faisait disparaître 72,74 € de sortie et 83,93 $
            # d'entrée du solde (`docs/phase0/type-change.md` §2). Comptées à
            # part, et pas comme un versement : `no_deposit_recorded` reste une
            # affaire d'argent APPORTÉ.
            amount = _num(tx.get("net_cash_flow"))
            outgoing = ttype == "FX_CONVERSION_OUT"
            pockets[currency] += -amount if outgoing else amount
            if outgoing:
                fx_out += 1
            else:
                fx_in += 1
            if fx is None:
                fx_known = False
            elif outgoing:
                fx_out_eur += amount * fx
            else:
                fx_in_eur += amount * fx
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

    computed = (
        deposits_eur
        - withdrawals_eur
        + fx_in_eur
        - fx_out_eur
        - purchases_eur
        + sales_eur
        + dividends_eur
    )

    # LE SOLDE SERVI : les poches, la devise étrangère au spot du jour.
    #
    # Ce n'est pas `computed`, et le choix est de fond. `computed` somme des
    # FLUX, chacun au taux de son jour ; il porte donc la dérive de change de
    # toute l'histoire du compte. Un SOLDE, lui, est ce qu'on a maintenant : des
    # dollars détenus aujourd'hui valent le taux d'aujourd'hui, et pas la
    # moyenne pondérée des taux auxquels ils sont arrivés.
    total = 0.0
    convertible = True
    for currency, value in pockets.items():
        if currency == BASE_CURRENCY:
            total += value
        elif abs(value) <= _POCKET_EPS:
            # Une poche à zéro EXACT ne demande aucun taux. Sans cette porte,
            # un portefeuille purement européen tomberait en `fx_unknown` le
            # jour où la source se tait, pour une poche qui ne pèse rien.
            continue
        elif currency != "USD" or usd_to_eur is None:
            convertible = False
            break
        else:
            total += value * usd_to_eur
    balance_eur = total if convertible else None

    # Du plus STRUCTUREL au plus circonstanciel. `fx_unknown` d'abord : sans le
    # taux, il n'y a pas de nombre à qualifier. Puis l'absence de versement,
    # qui décrit un compte jamais alimenté. Puis le négatif, qui est une
    # PREUVE qu'un mouvement manque.
    #
    # Un taux manquant sur UNE transaction ne ferme PAS la porte : il rend
    # `null` les composantes, qui convertissent, mais pas les poches, qui ne
    # convertissent rien. Le solde reste donc servi, et c'est voulu.
    if balance_eur is None:
        reason = REASON_FX_UNKNOWN
    elif deposits == 0:
        reason = REASON_NO_DEPOSIT
    elif balance_eur < 0:
        reason = REASON_NEGATIVE
    else:
        reason = None

    return {
        # Un ZÉRO MESURÉ SE SERT. La poche USD vaut +0,0114 sur le livre réel :
        # un compte vidé à l'arrondi près, pas une absence. Le rendre `null`
        # dirait « je ne sais pas », ce qui serait faux.
        "cash_eur": balance_eur if reason is None else None,
        "cash_unavailable_reason": reason,
        "cash_diagnostics": {
            # Le FLUX, à comparer à un relevé. Servi même quand `cash_eur` ne
            # l'est pas : c'est lui qui permet de chercher ce qui manque.
            "computed_eur": computed if fx_known else None,
            "deposits_eur": deposits_eur if fx_known else None,
            "withdrawals_eur": withdrawals_eur if fx_known else None,
            "purchases_eur": purchases_eur if fx_known else None,
            "sales_eur": sales_eur if fx_known else None,
            "dividends_eur": dividends_eur if fx_known else None,
            "fx_conversions_out_eur": fx_out_eur if fx_known else None,
            "fx_conversions_in_eur": fx_in_eur if fx_known else None,
            "deposits_count": deposits,
            "withdrawals_count": withdrawals,
            "fx_conversions_out_count": fx_out,
            "fx_conversions_in_count": fx_in,
            # Sans AUCUNE conversion : chacune dans sa devise. C'est la forme
            # qui ne peut pas mentir, et celle qui se pointe du doigt sur un
            # relevé ligne par ligne.
            "pockets_native": dict(sorted(pockets.items())),
            # Le taux employé pour `cash_eur`, servi pour que le nombre soit
            # AUDITABLE. Sa provenance et sa date sont `fx_source` et
            # `fx_as_of`, à la racine du payload `/summary` — un seul taux pour
            # tout l'endpoint, jamais deux.
            "spot_usd_to_eur": usd_to_eur,
            "note": (
                "Solde par POCHE de devise, sans conversion, plus `cash_eur` "
                "qui convertit la poche non-EUR au SPOT du jour "
                "(`fx_source`/`fx_as_of` à la racine du payload). "
                "`computed_eur` est autre chose et reste servi à côté : la "
                "somme des FLUX, chacun au taux de SON jour. L'écart entre les "
                "deux est la dérive de change réalisée sur les mouvements en "
                "devise. Mesuré sur les 46 transactions rapprochées avec le "
                "relevé au 2026-09-13 : poche EUR 130,00, poche USD +0,0114 — "
                "un ZÉRO MESURÉ qui se sert et ne devient jamais null, dont le "
                "centime vient de l'arrondi du produit des quatre ventes "
                "fractionnaires. cash_eur 130,01 EUR contre computed_eur "
                "131,41 EUR, soit 1,40 EUR de dérive."
            ),
        },
    }
