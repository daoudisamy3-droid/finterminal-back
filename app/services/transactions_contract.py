"""Les garde-fous de `transactions` dans la base (lot 22-1) : la règle, pure.

`transactions` est la seule table du dépôt qui ne se reconstruit pas. Ses règles
vivaient jusqu'ici dans `TransactionIn` seul : l'import Excel, une restauration
ou un `psql` les contournaient. Ce module porte ce que la BASE doit refuser,
sous une forme que trois lecteurs partagent sans en faire trois vérités :

- le modèle (`app.db.models.Transaction`), qui les déclare pour une base neuve ;
- `scripts/transactions_contract_ddl.py`, qui rend le DDL exact pour la base
  peuplée et nomme chaque ligne qui l'empêcherait de passer ;
- la route, qui traduit un refus de la base en 422 ou 409 au lieu d'un 500.

Les seize règles sont celles qui ont TENU sur les 46 opérations réelles à la
Phase 0 (`docs/phase0/contrat-transactions.md` §2) ; les deux candidates témoins
n'y sont pas : `vente_encaisse` refuse une vente réelle (#22), et l'ISIN reste
optionnel à la saisie. `tests/test_transactions_contract.py` les rapproche une à
une du JSON mesuré : une règle changée ici sans être remesurée casse ce test.

Aucun import de `app.routes` : le modèle importe ce module, et la route importe
le modèle. Les énumérations recopiées ici sont rapprochées de leur source par
le même test — et une énumération qui grandit exige un DDL à la main, le prix
d'une règle tenue par la base.
"""

from __future__ import annotations

import re

TABLE = "transactions"

_TYPES = (
    "BUY",
    "SELL",
    "DIVIDEND",
    "DEPOSIT",
    "WITHDRAWAL",
    "FX_CONVERSION_OUT",
    "FX_CONVERSION_IN",
)
_CURRENCIES = ("EUR", "USD")
_FX_SOURCES = ("auto", "auto_bce", "auto_cours", "manual")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


# (nom, expression) dans l'ordre de la Phase 0. L'expression est celle d'un
# CHECK : la ligne passe quand elle vaut vrai OU inconnu, d'où les `IS NOT NULL`
# explicites là où l'inconnu doit être refusé (mesuré à 22-0 : `fees >= 0`
# laissait passer `NULL`).
CHECKS: tuple[tuple[str, str], ...] = (
    ("type_connu", _in("transaction_type", _TYPES)),
    ("devise_connue", _in("currency", _CURRENCIES)),
    ("source_change_connue", f"fx_rate_source IS NULL OR {_in('fx_rate_source', _FX_SOURCES)}"),
    ("frais_positifs", "fees IS NOT NULL AND fees >= 0"),
    ("quantite_strictement_positive", "quantity IS NULL OR quantity > 0"),
    ("prix_positif", "unit_price IS NULL OR unit_price >= 0"),
    ("change_strictement_positif", "fx_rate_to_eur IS NULL OR fx_rate_to_eur > 0"),
    ("change_euro_a_un", "currency <> 'EUR' OR fx_rate_to_eur = 1"),
    ("dividende_positif", "dividend_amount IS NULL OR dividend_amount >= 0"),
    (
        "ordre_complet",
        "transaction_type NOT IN ('BUY', 'SELL') "
        "OR (quantity IS NOT NULL AND unit_price IS NOT NULL)",
    ),
    (
        "achat_decaisse",
        "transaction_type <> 'BUY' OR net_cash_flow IS NULL OR net_cash_flow <= 0",
    ),
    (
        "tresorerie_sur_cash",
        "transaction_type NOT IN ('DEPOSIT', 'WITHDRAWAL') OR (ticker = 'CASH' "
        "AND quantity IS NULL AND unit_price IS NULL AND isin IS NULL "
        "AND dividend_amount IS NULL)",
    ),
    (
        "tresorerie_montant_positif",
        "transaction_type NOT IN ('DEPOSIT', 'WITHDRAWAL') "
        "OR (net_cash_flow IS NOT NULL AND net_cash_flow > 0)",
    ),
    (
        "cash_reserve_a_la_tresorerie",
        "ticker <> 'CASH' OR transaction_type IN "
        "('DEPOSIT', 'WITHDRAWAL', 'FX_CONVERSION_OUT', 'FX_CONVERSION_IN')",
    ),
    (
        "dividende_complet",
        "transaction_type <> 'DIVIDEND' "
        "OR (dividend_amount IS NOT NULL AND quantity IS NULL AND unit_price IS NULL)",
    ),
    (
        "dividende_egal_flux",
        "transaction_type <> 'DIVIDEND' OR (net_cash_flow IS NOT NULL "
        "AND dividend_amount IS NOT NULL AND net_cash_flow = dividend_amount)",
    ),
)

# La clé naturelle de 22-0 §3. Chacune des 46 lignes réelles y porte au moins
# un NULL (27 sans quantité, 42 sans `dividend_amount`) : sous la règle par
# défaut de SQL, deux NULL sont DISTINCTS et un `UNIQUE` nu n'attraperait aucun
# doublon, pas même un versement saisi deux fois. D'où `NULLS NOT DISTINCT`, qui
# exige Postgres 15.
NATURAL_KEY: tuple[str, ...] = (
    "date",
    "transaction_type",
    "ticker",
    "currency",
    "quantity",
    "unit_price",
    "net_cash_flow",
    "dividend_amount",
)
UNIQUE_NAME = "uq_transactions_natural_key"
UNIQUE_MIN_SERVER_VERSION = 150000


def check_name(rule: str) -> str:
    return f"ck_{TABLE}_{rule}"


CHECK_NAMES: tuple[str, ...] = tuple(check_name(name) for name, _ in CHECKS)
CONSTRAINT_NAMES: tuple[str, ...] = (*CHECK_NAMES, UNIQUE_NAME)

_BY_NAME = {check_name(name): sql for name, sql in CHECKS}

# Le nom de la contrainte refusée, tel que Postgres (« violates check
# constraint "ck_…" ») et SQLite (« CHECK constraint failed: ck_… ») le citent.
_CITED = re.compile(rf"\b((?:ck|uq)_{TABLE}_[a-z_]+)\b")


def violated_constraint(message: str) -> str | None:
    """La contrainte de ce module que cite un refus de la base, sinon `None`.

    Un refus qui ne cite aucune d'elles (clé primaire, NOT NULL) n'est pas
    traduit : il reste l'erreur qu'il est.
    """
    for name in _CITED.findall(message):
        if name in CONSTRAINT_NAMES:
            return name
    return None


def unique_ddl() -> str:
    cols = ", ".join(NATURAL_KEY)
    return (
        f"ALTER TABLE {TABLE} ADD CONSTRAINT {UNIQUE_NAME} "
        f"UNIQUE NULLS NOT DISTINCT ({cols});"
    )


def check_ddl(name: str) -> str:
    return f"ALTER TABLE {TABLE} ADD CONSTRAINT {name} CHECK ({_BY_NAME[name]});"


def required_ddl(missing: tuple[str, ...] | list[str] = CONSTRAINT_NAMES) -> str:
    """Le DDL des contraintes `missing`, dans une seule transaction.

    Postgres n'a pas d'`ADD CONSTRAINT IF NOT EXISTS` : le DDL ne porte donc
    que ce qui manque, et c'est le script qui lit la base pour le savoir. Une
    contrainte posée valide toute la table sous verrou exclusif — 46 lignes,
    rien à attendre.
    """
    lines = ["BEGIN;"]
    for name in CONSTRAINT_NAMES:
        if name not in missing:
            continue
        lines.append(unique_ddl() if name == UNIQUE_NAME else check_ddl(name))
    lines.append("COMMIT;")
    return "\n".join(lines)


def violations_sql(name: str) -> str:
    """Les `id` des lignes que la contrainte `name` refuserait.

    `WHERE NOT (expr)` rend exactement les lignes où l'expression vaut FAUX et
    laisse l'inconnu passer : la sémantique d'un CHECK, prouvée sur SQLite à
    22-0.
    """
    return f"SELECT id FROM {TABLE} WHERE NOT ({_BY_NAME[name]}) ORDER BY id"


# `GROUP BY` réunit les NULL entre eux : c'est la règle `NULLS NOT DISTINCT`.
DUPLICATES_SQL = (
    f"SELECT array_agg(id ORDER BY id) FROM {TABLE} "
    f"GROUP BY {', '.join(NATURAL_KEY)} HAVING count(*) > 1 ORDER BY min(id)"
)


def check_state(
    server_version_num: int,
    table_exists: bool,
    present: set[str] | list[str],
    violations: dict[str, list[int]],
    duplicates: list[list[int]],
) -> tuple[str, list[str], list[str]]:
    """Verdict sur la base lue : (`ok` | `ddl` | `refused`, raisons, à poser).

    - `refused` quand rien ne peut être posé sans faute : table absente, ou une
      ligne qui viole une règle manquante — le DDL échouerait en entier, et la
      ligne se corrige d'abord, par Daoudi, jamais par ce dépôt ;
    - `ddl` quand il manque des contraintes posables ;
    - `ok` quand tout est posé.

    Sous Postgres 15, l'`UNIQUE` ne peut pas se poser utilement : il est NOMMÉ
    comme non posable, les CHECK restent rendus.
    """
    if not table_exists:
        return "refused", [f"la table {TABLE} n'existe pas dans ce schéma"], []
    present = set(present)
    reasons: list[str] = []
    to_add: list[str] = []
    blocked = False
    for name in CHECK_NAMES:
        if name in present:
            continue
        ids = violations.get(name, [])
        if ids:
            blocked = True
            reasons.append(f"{name} : refusée par les lignes {', '.join(map(str, ids))}")
        else:
            reasons.append(f"{name} : absente")
            to_add.append(name)
    if UNIQUE_NAME not in present:
        if server_version_num < UNIQUE_MIN_SERVER_VERSION:
            reasons.append(
                f"{UNIQUE_NAME} : non posable, Postgres {server_version_num} "
                "antérieur à 15 (NULLS NOT DISTINCT)"
            )
        elif duplicates:
            blocked = True
            groups = " ; ".join(", ".join(map(str, g)) for g in duplicates)
            reasons.append(f"{UNIQUE_NAME} : doublons, lignes {groups}")
        else:
            reasons.append(f"{UNIQUE_NAME} : absente")
            to_add.append(UNIQUE_NAME)
    if blocked:
        return "refused", reasons, []
    if to_add:
        return "ddl", reasons, to_add
    if reasons:
        # Seul l'UNIQUE manque, et il n'est pas posable sur ce serveur.
        return "refused", reasons, []
    return "ok", [], []
