"""Lot 22-0 — Phase 0 : quelles règles les opérations saisies respectent-elles déjà ?

Le lot 22 veut des garde-fous DANS Postgres sur `transactions` (UNIQUE, CHECK,
un ISIN = un ticker, brut / retenue pour les dividendes). Une contrainte posée
sur une table peuplée échoue si une seule ligne la viole, et cette table est la
seule du dépôt qui ne se reconstruit pas. Avant d'écrire le moindre DDL, ce
script rejoue chaque règle candidate sur les 46 lignes servies, figées par le
MCP dans `docs/phase0/contrat-transactions-served.json`, et nomme chaque ligne
qui la viole.

Chaque règle porte l'expression SQL qu'elle deviendrait au lot 22-1 et son
prédicat Python ; les deux disent la même chose, le second se rejoue ici.

Les dividendes reçus sont aussi confrontés au montant par action publié
(`ticker_dividends_splits`, yfinance) multiplié par la quantité détenue la
veille de la date de détachement : le rapport dit si la colonne
`dividend_amount` porte le BRUT ou le NET de retenue, et un détachement sans
dividende saisi est nommé.

Usage :

    python -m scripts.measure_contrat_transactions

Codes de sortie : 0 mesuré (les violations sont des RÉSULTATS, pas des
erreurs) ; 2 le gel est incomplet (rien d'écrit).
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from app.routes.portfolio import CASH_TICKER, CURRENCIES, TRANSACTION_TYPES

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
SERVED = PHASE0 / "contrat-transactions-served.json"
RESULTS = PHASE0 / "contrat-transactions.json"

# Lu au MCP le 2026-11-30 : 46 lignes, ids 1 à 49 sans 17, 28 et 29.
EXPECTED_ROWS = 46

ORDERS = ("BUY", "SELL")
CASH_MOVES = ("DEPOSIT", "WITHDRAWAL")
FX_SOURCES = ("auto", "auto_bce", "auto_cours", "manual")

# Un dividende versé l'est dans les semaines qui suivent le détachement. Mesuré
# sur les quatre reçus : 5 à 41 jours (AIXA 5, VOXR 15, EOG 17, RIO 41). 75
# jours couvre le plus lent sans attraper le détachement trimestriel suivant.
PAYMENT_WINDOW_DAYS = 75


@dataclass(frozen=True)
class Rule:
    name: str
    sql: str
    holds: Callable[[Mapping[str, Any]], bool]
    why: str


def _in(column: str, values: Sequence[str]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


RULES: tuple[Rule, ...] = (
    Rule(
        "type_connu",
        _in("transaction_type", TRANSACTION_TYPES),
        lambda r: r["transaction_type"] in TRANSACTION_TYPES,
        "la liste de `TRANSACTION_TYPES`, seule énumération du dépôt",
    ),
    Rule(
        "devise_connue",
        _in("currency", CURRENCIES),
        lambda r: r["currency"] in CURRENCIES,
        "EUR et USD : un taux câblé par devise",
    ),
    Rule(
        "source_change_connue",
        f"fx_rate_source IS NULL OR {_in('fx_rate_source', FX_SOURCES)}",
        lambda r: r["fx_rate_source"] is None or r["fx_rate_source"] in FX_SOURCES,
        "les quatre valeurs de la description de l'outil",
    ),
    Rule(
        "frais_positifs",
        "fees IS NOT NULL AND fees >= 0",
        lambda r: r["fees"] is not None and r["fees"] >= 0,
        "`TransactionIn.fees` : `ge=0` ; `IS NOT NULL` redit le NOT NULL du modèle, "
        "sinon le CHECK laisse passer l'inconnu",
    ),
    Rule(
        "quantite_strictement_positive",
        "quantity IS NULL OR quantity > 0",
        lambda r: r["quantity"] is None or r["quantity"] > 0,
        "`TransactionIn.quantity` : `gt=0`",
    ),
    Rule(
        "prix_positif",
        "unit_price IS NULL OR unit_price >= 0",
        lambda r: r["unit_price"] is None or r["unit_price"] >= 0,
        "`TransactionIn.unit_price` : `ge=0` (attribution gratuite à 0)",
    ),
    Rule(
        "change_strictement_positif",
        "fx_rate_to_eur IS NULL OR fx_rate_to_eur > 0",
        lambda r: r["fx_rate_to_eur"] is None or r["fx_rate_to_eur"] > 0,
        "`TransactionIn.fx_rate_to_eur` : `gt=0`",
    ),
    Rule(
        "change_euro_a_un",
        "currency <> 'EUR' OR fx_rate_to_eur = 1",
        lambda r: r["currency"] != "EUR" or r["fx_rate_to_eur"] == 1,
        "un euro vaut un euro : un autre taux sur une ligne EUR est une faute",
    ),
    Rule(
        "dividende_positif",
        "dividend_amount IS NULL OR dividend_amount >= 0",
        lambda r: r["dividend_amount"] is None or r["dividend_amount"] >= 0,
        "`TransactionIn.dividend_amount` : `ge=0`",
    ),
    Rule(
        "ordre_complet",
        "transaction_type NOT IN ('BUY', 'SELL') "
        "OR (quantity IS NOT NULL AND unit_price IS NOT NULL)",
        lambda r: r["transaction_type"] not in ORDERS
        or (r["quantity"] is not None and r["unit_price"] is not None),
        "un ordre sans quantité ou sans prix ne fait pas de position",
    ),
    Rule(
        "achat_decaisse",
        "transaction_type <> 'BUY' OR net_cash_flow IS NULL OR net_cash_flow <= 0",
        lambda r: r["transaction_type"] != "BUY"
        or r["net_cash_flow"] is None
        or r["net_cash_flow"] <= 0,
        "12e garde, signe à l'achat ; `IS NULL` laissé : une restauration rejoue l'histoire",
    ),
    Rule(
        "vente_encaisse",
        "transaction_type <> 'SELL' OR net_cash_flow IS NULL OR net_cash_flow >= 0",
        lambda r: r["transaction_type"] != "SELL"
        or r["net_cash_flow"] is None
        or r["net_cash_flow"] >= 0,
        "candidate témoin : `expected_net_cash_flow` dit la vente à net négatif réelle",
    ),
    Rule(
        "tresorerie_sur_cash",
        "transaction_type NOT IN ('DEPOSIT', 'WITHDRAWAL') OR "
        f"(ticker = '{CASH_TICKER}' AND quantity IS NULL AND unit_price IS NULL "
        "AND isin IS NULL AND dividend_amount IS NULL)",
        lambda r: r["transaction_type"] not in CASH_MOVES
        or (
            r["ticker"] == CASH_TICKER
            and r["quantity"] is None
            and r["unit_price"] is None
            and r["isin"] is None
            and r["dividend_amount"] is None
        ),
        "un versement n'est attaché à aucun titre (`CASH_TICKER`)",
    ),
    Rule(
        "tresorerie_montant_positif",
        "transaction_type NOT IN ('DEPOSIT', 'WITHDRAWAL') "
        "OR (net_cash_flow IS NOT NULL AND net_cash_flow > 0)",
        lambda r: r["transaction_type"] not in CASH_MOVES
        or (r["net_cash_flow"] is not None and r["net_cash_flow"] > 0),
        "le sens est dans le type, le montant est strictement positif",
    ),
    Rule(
        "cash_reserve_a_la_tresorerie",
        f"ticker <> '{CASH_TICKER}' OR transaction_type IN ('DEPOSIT', 'WITHDRAWAL', "
        "'FX_CONVERSION_OUT', 'FX_CONVERSION_IN')",
        lambda r: r["ticker"] != CASH_TICKER
        or r["transaction_type"] in CASH_MOVES + ("FX_CONVERSION_OUT", "FX_CONVERSION_IN"),
        "un achat de « CASH » fabriquerait une position fantôme",
    ),
    Rule(
        "dividende_complet",
        "transaction_type <> 'DIVIDEND' OR (dividend_amount IS NOT NULL "
        "AND quantity IS NULL AND unit_price IS NULL)",
        lambda r: r["transaction_type"] != "DIVIDEND"
        or (
            r["dividend_amount"] is not None
            and r["quantity"] is None
            and r["unit_price"] is None
        ),
        "un dividende porte un montant, pas une quantité",
    ),
    Rule(
        "dividende_egal_flux",
        "transaction_type <> 'DIVIDEND' OR "
        "(net_cash_flow IS NOT NULL AND dividend_amount IS NOT NULL "
        "AND net_cash_flow = dividend_amount)",
        lambda r: r["transaction_type"] != "DIVIDEND"
        or (r["net_cash_flow"] is not None and r["net_cash_flow"] == r["dividend_amount"]),
        "deux colonnes pour un seul montant : ce qui les distinguerait est la retenue",
    ),
    Rule(
        "isin_present_sur_titre",
        f"ticker = '{CASH_TICKER}' OR isin IS NOT NULL",
        lambda r: r["ticker"] == CASH_TICKER or r["isin"] is not None,
        "candidate témoin : l'ISIN est optionnel à la saisie",
    ),
)


def _key(r: Mapping[str, Any]) -> tuple:
    return (
        r["date"],
        r["transaction_type"],
        r["ticker"],
        r["currency"],
        r["quantity"],
        r["unit_price"],
        r["net_cash_flow"],
        r["dividend_amount"],
    )


NATURAL_KEY = (
    "date, transaction_type, ticker, currency, quantity, unit_price, "
    "net_cash_flow, dividend_amount"
)


def duplicates(rows: Sequence[Mapping[str, Any]]) -> list[list[int]]:
    """Groupes de lignes qui partagent la clé naturelle candidate."""
    groups: dict[tuple, list[int]] = defaultdict(list)
    for r in rows:
        groups[_key(r)].append(r["id"])
    return sorted(sorted(ids) for ids in groups.values() if len(ids) > 1)


def one_to_one(
    rows: Sequence[Mapping[str, Any]], left: str, right: str
) -> dict[str, list[str]]:
    """`left` portant plusieurs `right` distincts (lignes sans ISIN écartées)."""
    seen: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        if r["isin"] is None or r["ticker"] == CASH_TICKER:
            continue
        seen[r[left]].add(r[right])
    return {k: sorted(v) for k, v in sorted(seen.items()) if len(v) > 1}


def _held_before(rows: Sequence[Mapping[str, Any]], isin: str, ex: date) -> float:
    """Quantité détenue à la clôture de la veille du détachement, par ISIN."""
    held = 0.0
    for r in rows:
        if r["isin"] != isin or r["transaction_type"] not in ORDERS:
            continue
        if date.fromisoformat(r["date"]) >= ex:
            continue
        sign = 1 if r["transaction_type"] == "BUY" else -1
        held += sign * r["quantity"]
    return held


def dividends(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Chaque détachement où une quantité était détenue, rapproché du reçu."""
    rows = spec["transactions"]
    isin_of = {r["ticker"]: r["isin"] for r in rows if r["isin"]}
    received = [r for r in rows if r["transaction_type"] == "DIVIDEND"]
    used: set[int] = set()
    lines = []
    for ticker, per_share in sorted(spec["dividends_per_share"].items()):
        isin = isin_of[ticker]
        for ex_iso, amount in sorted(per_share.items()):
            ex = date.fromisoformat(ex_iso)
            held = _held_before(rows, isin, ex)
            if held <= 1e-9:
                continue
            gross = held * amount
            match = next(
                (
                    r
                    for r in received
                    if r["isin"] == isin
                    and r["id"] not in used
                    and 0 <= (date.fromisoformat(r["date"]) - ex).days <= PAYMENT_WINDOW_DAYS
                ),
                None,
            )
            line: dict[str, Any] = {
                "isin": isin,
                "ex_date": ex_iso,
                "per_share": amount,
                "held": round(held, 8),
                "gross_expected": round(gross, 4),
                "received_id": None,
                "received_amount": None,
                "days_after_ex": None,
                "received_over_gross": None,
            }
            if match is not None:
                used.add(match["id"])
                line.update(
                    received_id=match["id"],
                    received_ticker=match["ticker"],
                    received_amount=match["dividend_amount"],
                    days_after_ex=(date.fromisoformat(match["date"]) - ex).days,
                    received_over_gross=round(match["dividend_amount"] / gross, 4),
                )
            lines.append(line)
    return {
        "payment_window_days": PAYMENT_WINDOW_DAYS,
        "lines": lines,
        "received_unmatched": sorted(r["id"] for r in received if r["id"] not in used),
        "ex_dates_without_receipt": [
            f"{x['isin']} {x['ex_date']}" for x in lines if x["received_id"] is None
        ],
    }


def measure(spec: Mapping[str, Any]) -> dict[str, Any]:
    rows = spec["transactions"]
    rules = []
    for rule in RULES:
        bad = sorted(r["id"] for r in rows if not rule.holds(r))
        rules.append(
            {"name": rule.name, "sql": rule.sql, "why": rule.why, "violations": bad}
        )
    return {
        "read_at": spec["read_at"],
        "rows": len(rows),
        "by_type": {
            t: sum(1 for r in rows if r["transaction_type"] == t)
            for t in TRANSACTION_TYPES
        },
        "rules": rules,
        "unique": {"natural_key": NATURAL_KEY, "duplicate_groups": duplicates(rows)},
        "isin_with_several_tickers": one_to_one(rows, "isin", "ticker"),
        "ticker_with_several_isins": one_to_one(rows, "ticker", "isin"),
        "dividends": dividends(spec),
    }


def main() -> int:
    spec = json.loads(SERVED.read_text(encoding="utf-8"))
    rows = spec["transactions"]
    ids = [r["id"] for r in rows]
    if len(rows) != EXPECTED_ROWS or len(set(ids)) != len(ids):
        sys.stdout.write(
            f"gel incomplet : {len(rows)} lignes, {len(set(ids))} ids distincts "
            f"(attendu {EXPECTED_ROWS})\n"
        )
        return 2
    result = measure(spec)
    RESULTS.write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    for rule in result["rules"]:
        sys.stdout.write(f"{rule['name']}: {rule['violations'] or 'ok'}\n")
    sys.stdout.write(f"doublons: {result['unique']['duplicate_groups']}\n")
    sys.stdout.write(f"isin -> tickers: {result['isin_with_several_tickers']}\n")
    sys.stdout.write(f"ticker -> isins: {result['ticker_with_several_isins']}\n")
    for line in result["dividends"]["lines"]:
        sys.stdout.write(
            f"div {line['isin']} {line['ex_date']} brut {line['gross_expected']} "
            f"recu {line['received_amount']} ratio {line['received_over_gross']}\n"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
