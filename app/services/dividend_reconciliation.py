"""Rapprochement des dividendes : ce qui a été détaché contre ce qui a été saisi.

Module stdlib pur, sans réseau : il prend les transactions et un calendrier de
détachements `{date: montant par action}`, et rend par ligne ce qui a été
touché, ce qui manque, et ce qui n'est pas encore échu. L'appelant fournit le
calendrier — c'est `portfolio_service` qui va le chercher chez yfinance.

## À quoi ça sert, et pourquoi ça conditionne le `null`

`/summary` servait `dividends_native: 0.0` sur toute ligne sans transaction
`DIVIDEND`, et le front affichait « — ». Les deux moitiés étaient fautives dans
le même sens, ce qui rendait le défaut invisible : le back n'envoyait jamais
`null`, donc le `null` que le front devait distinguer n'arrivait jamais.

Corriger le seul `null` ne suffit pas, et c'est le point de ce module. `null`
veut dire **« on ne sait pas »**. Or, une fois le calendrier de détachements
connu, on sait souvent : TMDX n'a détaché **aucun** dividende depuis son achat,
et `0` est alors un **fait mesuré**, pas une ignorance. Servir `null` là serait
la même faute, dans l'autre sens.

D'où des états nommés, et non un chiffre seul :

| `dividends_status` | `dividends_native` | ce que ça dit |
|---|---|---|
| `recorded` | le montant saisi | au moins une transaction `DIVIDEND` existe |
| `none_detached` | `0.0` | le calendrier prouve qu'il n'y avait rien à toucher |
| `unrecorded_detachment` | `null` | un dividende est tombé sur une position détenue, rien n'est saisi |
| `pending_detachment` | `null` | détaché, rien de saisi, la fenêtre court encore |
| `unknown` | `null` | le calendrier n'a pas répondu : ni fait, ni absence de fait |

## Quatre pièges, tous mesurés sur le portefeuille réel

**1. La transaction est datée du PAIEMENT, la source du DÉTACHEMENT.** Un
rapprochement à date exacte ne rapproche rien. Décalages réels observés :

```
AIXA  ex 2026-05-14 -> saisi 2026-05-19   +5 j
VOXR  ex 2026-06-30 -> saisi 2026-07-15  +15 j
EOG   ex 2026-07-17 -> saisi 2026-08-16  +30 j
RIO   ex 2026-03-06 -> saisi 2026-04-16  +41 j
```

Une fenêtre de ±10 jours — le réflexe naturel — déclarerait **RIO et EOG
manquants**. D'où `PAYMENT_WINDOW_DAYS = 60`, **en avant seulement** : un
paiement ne précède jamais son détachement.

**2. La quantité est celle de la VEILLE du détachement**, pas celle
d'aujourd'hui. Deux cas réels que ce filtre écarte, et qu'un rapprochement
naïf par ticker déclarerait manquants :

```
EOG  ex 2026-04-16, position ouverte le 2026-04-20  -> rien n'était dû
NVO  ex 2026-03-30, position soldée le 2026-03-16   -> rien n'était dû
```

**3. Les montants saisis sont NETS de retenue à la source.** Taux réels :

```
RIO   97,8 % du brut
EOG   82,8 %
AIXA  73,2 %   = 1 - 26,375 % exactement (impôt allemand + Soli)
VOXR  72,4 %
```

Le rapprochement **ne conclut jamais « écart = erreur »**. Il sert le brut dû,
le net saisi et leur rapport ; l'interprétation revient à qui lit.

**4. Les dividendes yfinance sont RÉTRO-AJUSTÉS des splits**, exactement comme
les prix. Il faut donc les multiplier par une quantité elle aussi ramenée dans
la base d'aujourd'hui — sinon le produit est divisé par le ratio du split, la
même erreur que celle mesurée à 29,5 % sur la courbe de valeur. Les deux
ajustements se compensent : 1 action pré-split × 4 $/action devient 4 actions
post-split × 1 $/action, et le montant dû est le même.

## Le prix de l'honnêteté : « non échu » dure 60 jours

Un détachement de moins de 60 jours sans transaction correspondante est
`pending`, pas `missing`. C'est délibéré et ça coûte : ce rapprochement ne
nomme un oubli réel qu'au bout de deux mois. L'alternative — crier « manquant »
au bout d'une semaine — produirait une alerte fausse sur chaque dividende en
cours de règlement, et une alerte qui crie faux n'est plus lue.
`unrecorded_payments` (lot 26-3) répond plus tôt, à `PAID_WITHIN_DAYS`.
"""

from __future__ import annotations

import logging
from bisect import bisect_right
from datetime import date, datetime, timedelta
from typing import Any

from app.services import currency_compare
from app.services.portfolio_engine import _as_date, _num, split_factor

logger = logging.getLogger(__name__)

# Fenêtre de rapprochement détachement -> paiement, EN AVANT seulement. 60
# jours couvre le pire décalage réel (RIO, 41 j) avec de la marge, et reste
# sous la cadence trimestrielle (~92 j) qui ferait rapprocher un paiement du
# détachement SUIVANT.
PAYMENT_WINDOW_DAYS = 60

# Lot 26-3 : plus long délai de versement observé sur les quatre dividendes reçus
# (5, 15, 17, 41 j — `docs/phase0/saisie-fraicheur.md` §1). Au-delà, le versement
# est tenu pour fait. Plus court que `PAYMENT_WINDOW_DAYS`, qui reste la fenêtre
# de RAPPROCHEMENT : une saisie datée à +45 j répond encore à son détachement.
PAID_WITHIN_DAYS = 41

# Une position est « détenue » au sens du dividende si sa quantité la veille du
# détachement dépasse ce seuil. Le portefeuille porte des fractions à huit
# décimales ; le seuil borne le résidu flottant d'une ligne soldée, pas une
# quantité réelle.
_EPS_QUANTITY = 1e-9

STATUS_RECORDED = "recorded"
STATUS_NONE_DETACHED = "none_detached"
STATUS_UNRECORDED = "unrecorded_detachment"
STATUS_UNKNOWN = "unknown"
# D84 : sans cet état, la ligne sortait `none_detached` et 0.0.
STATUS_PENDING = "pending_detachment"

DETACHMENT_MATCHED = "matched"
DETACHMENT_MISSING = "missing"
# `pending` et non `not_due` : « pas encore dû » décrivait le point de vue de
# l'émetteur, alors que le champ répond à la question du lecteur — « dois-je
# saisir quelque chose ? ». La réponse est « en attente », et le montant dû est
# servi à côté pour qu'elle soit actionnable.
DETACHMENT_PENDING = "pending"

# Les états de `dividends_native`, ÉNUMÉRÉS et non déduits. Servis dans
# le payload : un consommateur qui devrait inférer l'état depuis la valeur
# (`null` ? `0.0` ?) referait exactement le raisonnement que ce chantier
# supprime — et le referait faux, puisque `null` couvre DEUX cas très
# différents (un dividende non saisi, et une source qui n'a pas répondu).
DIVIDENDS_STATUS_VALUES: dict[str, str] = {
    STATUS_RECORDED: (
        "Au moins une transaction DIVIDEND existe sur la ligne. "
        "`dividends_native` porte la somme des montants saisis, NETS de "
        "retenue à la source."
    ),
    STATUS_NONE_DETACHED: (
        "Aucune transaction DIVIDEND, et le calendrier de l'émetteur ne porte "
        "aucun détachement sur la période de détention. `dividends_native` "
        "vaut 0.0 : c'est un FAIT mesuré, pas une absence de mesure."
    ),
    STATUS_UNRECORDED: (
        "Un dividende a été détaché sur une position détenue et aucune "
        "transaction ne lui répond, au-delà de la fenêtre de règlement. "
        "`dividends_native` vaut null : le montant touché est inconnu, il "
        "n'est pas nul."
    ),
    STATUS_PENDING: (
        "Un dividende a été détaché sur une position détenue, aucune "
        "transaction DIVIDEND n'est saisie sur la ligne, et la fenêtre de "
        "rapprochement (`payment_window_days`) court encore. "
        "`dividends_native` vaut null : rien ne dit s'il a été touché."
    ),
    STATUS_UNKNOWN: (
        "Le calendrier de détachements n'a pas répondu. `dividends_native` "
        "vaut null : ni fait, ni absence de fait. À ne pas confondre avec "
        "`none_detached`, qui affirme quelque chose sur l'émetteur."
    ),
}

# Les trois états d'un détachement, mêmes raisons.
DETACHMENT_STATUS_VALUES: dict[str, str] = {
    DETACHMENT_MATCHED: (
        "Une transaction DIVIDEND a été rapprochée de ce détachement, dans la "
        "fenêtre de règlement. `recorded_pct_of_gross` donne le rapport net/brut."
    ),
    # D83 : « Ce n'est PAS un manque » contredisait `portfolio_missing_dividends`
    # entre le 42e et le 60e jour (EOG, 46 j). Ce statut ne juge pas l'oubli.
    DETACHMENT_PENDING: (
        "Pas encore rapproché, et la fenêtre de rapprochement "
        "(`payment_window_days`) court encore. Ne dit pas si le versement est "
        "en retard : `portfolio_missing_dividends` tient un dividende non saisi "
        f"pour oublié au-delà de {PAID_WITHIN_DAYS} jours (`paid_within_days`). "
        "`gross_due_native` dit le brut dû."
    ),
    DETACHMENT_MISSING: (
        "Détaché au-delà de la fenêtre de règlement, sur une position détenue, "
        "et toujours aucune saisie. `gross_due_native` dit combien manque."
    ),
}


def reconcile_by_isin(
    txs: list[dict[str, Any]],
    dividend_plan: dict[str, list[tuple[date, float]] | None],
    *,
    as_of: date,
    splits: dict[str, list[tuple[date, float]]] | None = None,
    quote_currencies: dict[str, str | None] | None = None,
) -> list[dict[str, Any]]:
    """Le rapprochement de tout le carnet, une entrée par ISIN.

    Rapproché par ISIN et non par ticker : Aixtron vit sous `AIXA` et `AIXA.DE`,
    et un dividende saisi sous l'un répond au détachement de l'autre.
    `result` vaut `None` quand la source n'a répondu pour aucun des tickers.
    """
    rows = [
        t
        for t in txs
        if str(t.get("transaction_type", "")).upper() in ("BUY", "SELL", "DIVIDEND")
    ]
    isin_of = {t["ticker"]: t["isin"] for t in rows if t.get("isin")}
    groups: dict[str, list[dict[str, Any]]] = {}
    for tx in rows:
        key = tx.get("isin") or isin_of.get(tx["ticker"]) or tx["ticker"]
        groups.setdefault(key, []).append(tx)

    out: list[dict[str, Any]] = []
    for group in groups.values():
        tickers = sorted({t["ticker"] for t in group})
        isin = next((isin_of[t] for t in tickers if t in isin_of), None)
        answered = [t for t in tickers if dividend_plan.get(t) is not None]
        entry: dict[str, Any] = {
            "tickers": tickers,
            "isin": isin,
            "ticker": None,
            "currency": None,
            # D273 — la devise de COTATION, d'où vient le montant par action,
            # et le statut du couple (cotation, ordre). `unknown` tant que la
            # source n'a pas répondu : ce n'est PAS un accord.
            "quote_currency": None,
            "currency_status": currency_compare.UNKNOWN,
            "transactions": group,
            "result": None,
        }
        out.append(entry)
        if not answered:
            continue
        ticker = next((t for t in answered if dividend_plan[t]), answered[0])
        # D273 — LES LIGNES `DIVIDEND` ENTRENT DANS LE JEU DE DEVISES.
        #
        # Elles en étaient exclues, et c'était le défaut : une ligne dont tous
        # les ORDRES sont en dollars mais dont le dividende a été crédité en
        # euros sortait étiquetée `USD`, sans rien pour le dire. Or c'est
        # précisément le montant du dividende que le rapprochement divise.
        # Deux devises sur la ligne ⇒ on ne choisit pas, `currency: None`.
        currencies = {
            devise
            for devise in (_lire_devise(t) for t in group)
            if devise is not None
        }
        entry["ticker"] = ticker
        # Celle des ordres de la ligne ; deux devises = on ne choisit pas.
        entry["currency"] = (
            next(iter(currencies)) if len(currencies) == 1 else None
        )
        entry["quote_currency"] = (quote_currencies or {}).get(ticker)
        entry["currency_status"] = currency_compare.compare(
            entry["quote_currency"], entry["currency"]
        )
        entry["result"] = reconcile_ticker(
            group,
            dividend_plan[ticker],
            as_of=as_of,
            splits=(splits or {}).get(ticker),
        )
    return out


def unrecorded_payments(
    txs: list[dict[str, Any]],
    dividend_plan: dict[str, list[tuple[date, float]] | None],
    *,
    as_of: date,
    splits: dict[str, list[tuple[date, float]]] | None = None,
    quote_currencies: dict[str, str | None] | None = None,
) -> dict[str, Any]:
    """Les dividendes sûrement versés et jamais saisis, tout le carnet."""
    missing: list[dict[str, Any]] = []
    awaiting: list[dict[str, Any]] = []
    unavailable: list[dict[str, Any]] = []
    for group in reconcile_by_isin(
        txs,
        dividend_plan,
        as_of=as_of,
        splits=splits,
        quote_currencies=quote_currencies,
    ):
        isin, ticker, result = group["isin"], group["ticker"], group["result"]
        if result is None:
            unavailable.append({"tickers": group["tickers"], "isin": isin})
            continue
        for row in result["detachments"]:
            if row["status"] == DETACHMENT_MATCHED:
                continue
            paid_by = date.fromisoformat(row["ex_date"]) + timedelta(
                days=PAID_WITHIN_DAYS
            )
            line = {
                "ticker": ticker,
                "isin": isin,
                "ex_date": row["ex_date"],
                "paid_by": paid_by.isoformat(),
                "amount_per_share": row["amount_per_share"],
                "quantity_held": row["quantity_held"],
                "gross_expected": row["gross_due_native"],
                "currency": group["currency"],
                # D273 : `gross_expected` est calculé depuis un montant par
                # action dans la devise de COTATION, et étiqueté ici avec
                # celle de l'ORDRE. Les deux sont servies, plus le statut de
                # leur couple, parce qu'elles peuvent différer.
                "quote_currency": group["quote_currency"],
                "currency_status": group["currency_status"],
            }
            (missing if as_of > paid_by else awaiting).append(line)

    for lines in (missing, awaiting):
        lines.sort(key=lambda r: (r["ex_date"], r["ticker"]))
    return {
        "as_of": as_of.isoformat(),
        "source": "yfinance",
        "paid_within_days": PAID_WITHIN_DAYS,
        "missing": missing,
        "missing_count": len(missing),
        "awaiting": awaiting,
        "unavailable": unavailable,
    }


def parse_dividends(raw: dict[str, Any] | None) -> list[tuple[date, float]]:
    """`{"2026-07-17 00:00:00-04:00": 1.02}` -> `[(date(2026,7,17), 1.02)]`.

    Même forme et mêmes précautions que `parse_splits` : seul le JOUR compte,
    et une entrée ininterprétable est écartée en silence plutôt que remontée en
    erreur. Un calendrier partiel rapproche moins ; un calendrier refusé ferait
    tomber la page.

    Un montant **nul ou négatif** est écarté : un « dividende de 0 » n'est pas
    un détachement, et le garder créerait une ligne « manquant 0,00 » sur
    laquelle personne ne peut agir.
    """
    if not raw:
        return []
    out: list[tuple[date, float]] = []
    for key, value in raw.items():
        try:
            amount = float(value)
            if amount <= 0:
                continue
            out.append((datetime.fromisoformat(str(key)).date(), amount))
        except (TypeError, ValueError):
            logger.debug("Dividende ininterprétable, ignoré : %r -> %r", key, value)
    return sorted(out)


def _quantity_held_on(
    txs: list[dict[str, Any]],
    when: date,
    splits: list[tuple[date, float]] | None,
) -> float:
    """Quantité détenue à la clôture de `when`, dans la base d'AUJOURD'HUI.

    Le facteur de split est appliqué PAR TRANSACTION, comme dans
    `compute_positions` : deux lots de part et d'autre d'un split n'ont pas le
    même, et c'est le cas normal d'un DCA. La base d'aujourd'hui est imposée
    par la source : les montants par action de yfinance sont eux-mêmes
    rétro-ajustés.
    """
    held = 0.0
    for tx in txs:
        when_tx = _as_date(tx["date"])
        if when_tx > when:
            continue
        ttype = str(tx.get("transaction_type", "")).upper()
        if ttype not in ("BUY", "SELL"):
            continue
        quantity = _num(tx.get("quantity")) * split_factor(splits, when_tx)
        held += quantity if ttype == "BUY" else -quantity
    return held


def quantites_cumulees(
    txs: list[dict[str, Any]],
    splits: list[tuple[date, float]] | None,
) -> tuple[list[date], list[float]]:
    """Les pas de quantité détenue, triés par date, en cumul.

    D253 (F48) : `_quantity_held_on` reparcourt toutes les transactions du
    ticker POUR CHAQUE détachement, et le produit `détachements × transactions`
    est ce que la mesure a vu exploser. Les pas se préparent une fois.

    **Le facteur de split dépend de la date de la TRANSACTION, jamais de celle
    où l'on regarde** — c'est ce qui autorise un cumul : la quantité ajustée de
    chaque ordre est une constante. Si le facteur dépendait du jour d'examen,
    aucun cumul ne serait possible et il faudrait garder le balayage.

    Ce que ça change, et qui est dit plutôt que tu : la somme se fait
    dans l'ordre des DATES, là où le balayage la faisait dans l'ordre de la
    liste. Deux ordres de sommation flottante peuvent différer sur les derniers
    bits. L'écart est mesuré (`scripts/measure_d253_calculs_sans_plafond.py`)
    au lieu d'être supposé nul.
    """
    pas: list[tuple[date, float]] = []
    for tx in txs:
        ttype = str(tx.get("transaction_type", "")).upper()
        if ttype not in ("BUY", "SELL"):
            continue
        when_tx = _as_date(tx["date"])
        quantity = _num(tx.get("quantity")) * split_factor(splits, when_tx)
        pas.append((when_tx, quantity if ttype == "BUY" else -quantity))
    # Tri STABLE : à date égale, l'ordre de la liste est conservé, donc deux
    # ordres du même jour s'additionnent comme avant.
    pas.sort(key=lambda item: item[0])
    dates: list[date] = []
    cumuls: list[float] = []
    total = 0.0
    for when_tx, quantity in pas:
        total += quantity
        if dates and dates[-1] == when_tx:
            cumuls[-1] = total
        else:
            dates.append(when_tx)
            cumuls.append(total)
    return dates, cumuls


def _detenu_au(dates: list[date], cumuls: list[float], when: date) -> float:
    """Quantité détenue à la clôture de `when`, par dichotomie sur les cumuls."""
    index = bisect_right(dates, when)
    if index == 0:
        return 0.0
    return cumuls[index - 1]


def _lire_devise(tx: dict[str, Any]) -> str | None:
    """La devise d'une transaction, ou `None`. JAMAIS la chaîne vide.

    Une chaîne vide dans le jeu de devises ferait croire à une seconde devise,
    donc à une ligne ambiguë, et mettrait `currency` à `None` sur une ligne
    parfaitement homogène — un refus pour une colonne non remplie.
    """
    brute = tx.get("currency")
    if brute is None:
        return None
    texte = str(brute).strip()
    return texte or None


def reconcile_ticker(
    txs: list[dict[str, Any]],
    detachments: list[tuple[date, float]] | None,
    *,
    as_of: date,
    splits: list[tuple[date, float]] | None = None,
) -> dict[str, Any]:
    """Rapprochement d'une ligne. `detachments=None` = source muette.

    Ne lève jamais et ne suppose rien : sans calendrier, le statut est
    `unknown` et aucune affirmation n'est produite. C'est la différence entre
    « aucun dividende n'a été détaché » et « on n'a pas pu regarder », et le
    payload doit pouvoir dire laquelle des deux.
    """
    recorded: list[dict[str, Any]] = []
    for tx in txs:
        if str(tx.get("transaction_type", "")).upper() != "DIVIDEND":
            continue
        amount = tx.get("dividend_amount")
        if amount is None:
            amount = tx.get("net_cash_flow")
        recorded.append(
            {
                "id": tx.get("id"),
                "date": _as_date(tx["date"]),
                "amount": _num(amount),
                "consumed": False,
            }
        )
    recorded.sort(key=lambda item: item["date"])
    recorded_total = sum(item["amount"] for item in recorded)

    if detachments is None:
        return {
            "source": None,
            "status": STATUS_RECORDED if recorded else STATUS_UNKNOWN,
            "dividends_native": recorded_total if recorded else None,
            "detachments": None,
            "detachments_count": None,
            "matched_count": None,
            "missing_count": None,
            "pending_count": None,
            "gross_due_native": None,
            "recorded_native": recorded_total if recorded else None,
            "missing_gross_native": None,
        }

    rows: list[dict[str, Any]] = []
    gross_due = 0.0
    missing_gross = 0.0
    # D253 (F48) : les pas de quantité, UNE FOIS, avant la boucle.
    pas_dates, pas_cumuls = quantites_cumulees(txs, splits)
    for ex_date, per_share in detachments:
        # La VEILLE : détenir l'action le jour du détachement ne suffit pas,
        # c'est la clôture précédente qui fait foi.
        held = _detenu_au(pas_dates, pas_cumuls, ex_date - timedelta(days=1))
        if held <= _EPS_QUANTITY:
            continue
        due = per_share * held
        gross_due += due

        match = None
        for item in recorded:
            if item["consumed"]:
                continue
            lag = (item["date"] - ex_date).days
            if 0 <= lag <= PAYMENT_WINDOW_DAYS:
                item["consumed"] = True
                match = item
                break

        if match is not None:
            status = DETACHMENT_MATCHED
        elif (as_of - ex_date).days <= PAYMENT_WINDOW_DAYS:
            status = DETACHMENT_PENDING
        else:
            status = DETACHMENT_MISSING
            missing_gross += due

        rows.append(
            {
                "ex_date": ex_date.isoformat(),
                "amount_per_share": per_share,
                "quantity_held": held,
                "gross_due_native": due,
                "status": status,
                "age_days": (as_of - ex_date).days,
                "matched_transaction_id": match["id"] if match else None,
                "matched_date": match["date"].isoformat() if match else None,
                "recorded_native": match["amount"] if match else None,
                # Le NET sur le BRUT. AIXA sort à 0,732, soit exactement
                # 1 - 26,375 % : impôt allemand + Soli. Ce n'est PAS un écart à
                # corriger, et le champ ne s'appelle donc pas « erreur ».
                #
                # D273 — LE NOM MENT SUR L'UNITÉ, et le nouveau le dit.
                # `_pct` annonce un pourcentage là où 0,732 est une FRACTION :
                # c'est exactement la confusion que D269 a refusée en entrée,
                # trouvée ici en sortie. `recorded_fraction_of_gross` porte le
                # même nombre sous son vrai nom ; l'ancien reste, parce qu'un
                # champ servi se déprécie, il ne se supprime pas sous un
                # consommateur. Même arbitrage que les alias `_pct` de D270,
                # dans l'autre sens.
                "recorded_pct_of_gross": (
                    match["amount"] / due if match and due > 0 else None
                ),
                "recorded_fraction_of_gross": (
                    match["amount"] / due if match and due > 0 else None
                ),
                "payment_lag_days": (
                    (match["date"] - ex_date).days if match else None
                ),
            }
        )

    unmatched = [item for item in recorded if not item["consumed"]]
    if recorded:
        status = STATUS_RECORDED
    elif any(row["status"] == DETACHMENT_MISSING for row in rows):
        status = STATUS_UNRECORDED
    elif rows:
        # Sans saisie ni manque échu, une ligne restante est forcément `pending`.
        status = STATUS_PENDING
    else:
        # Aucune transaction saisie ET aucun détachement sur la détention :
        # zéro est un FAIT, mesuré contre le calendrier de l'émetteur.
        status = STATUS_NONE_DETACHED

    return {
        "source": "yfinance",
        "status": status,
        "dividends_native": (
            recorded_total if recorded else (0.0 if status == STATUS_NONE_DETACHED else None)
        ),
        "detachments": rows,
        "detachments_count": len(rows),
        "matched_count": sum(1 for r in rows if r["status"] == DETACHMENT_MATCHED),
        "missing_count": sum(1 for r in rows if r["status"] == DETACHMENT_MISSING),
        "pending_count": sum(1 for r in rows if r["status"] == DETACHMENT_PENDING),
        "gross_due_native": gross_due,
        "recorded_native": recorded_total,
        "missing_gross_native": missing_gross,
        # Un paiement qu'aucun détachement ne réclame : erreur de saisie,
        # dividende exceptionnel absent de la source, ou ticker changé
        # d'émetteur. Nommé plutôt qu'ignoré — c'est le symptôme, pas le
        # diagnostic.
        "unmatched_transaction_ids": [item["id"] for item in unmatched],
    }
