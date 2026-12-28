"""Les garde-fous de `transactions` dans la base (lots 22-1, 22-1b, 22-2, 22-3a) : la règle, pure.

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

# Lot 22-1b : un ticker = un ISIN. Règle ENTRE lignes, qu'un CHECK ne sait pas
# dire. Tenue à 22-0 (`ticker_with_several_isins` vide sur les 46 lignes).
# Contrainte d'exclusion plutôt que trigger : déclarative, exacte sous écritures
# concurrentes, listée dans `pg_constraint` comme les dix-sept autres, donc lue
# et rendue par le même script. Son prix : l'extension `btree_gist` (`=` et `<>`
# sur du texte en GiST), « trusted » depuis Postgres 13 — le propriétaire de la
# base la crée sans être superutilisateur. Mesurée disponible sur le Postgres 16
# de la CI ; en production, le script la lit avant de rendre le DDL. Une ligne
# sans ISIN n'entre pas en conflit (`NULL <> x` est inconnu), exactement la
# règle de la sonde 22-0 : l'ISIN reste optionnel à la saisie.
EXCLUDE_NAME = "ex_transactions_un_isin_par_ticker"
EXCLUDE_ELEMENTS: tuple[tuple[str, str], ...] = (("ticker", "="), ("isin", "<>"))
# Lot 22-2 : un ISIN = un ticker, la même forme, colonnes inversées. NE TENAIT
# PAS à 22-0 (`DE000A0WMPJ6` sous AIXA #7-9, #15 et AIXA.DE #30) ; Daoudi a
# tranché `#736` le 2026-11-30 : renommer les quatre lignes AIXA en AIXA.DE,
# puis poser la règle. Le renommage est une écriture dans `transactions`, donc
# le sien : tant qu'il n'est pas passé, le script nomme ces lignes et ne rend
# aucun DDL. Une ligne sans ISIN n'entre pas en conflit (`NULL = x` inconnu).
EXCLUDE_TICKER_NAME = "ex_transactions_un_ticker_par_isin"
EXCLUDE_TICKER_ELEMENTS: tuple[tuple[str, str], ...] = (("isin", "="), ("ticker", "<>"))
EXCLUDES: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (EXCLUDE_NAME, EXCLUDE_ELEMENTS),
    (EXCLUDE_TICKER_NAME, EXCLUDE_TICKER_ELEMENTS),
)
EXCLUDE_NAMES: tuple[str, ...] = tuple(name for name, _ in EXCLUDES)
_EXCLUDE_ELEMENTS_BY_NAME = dict(EXCLUDES)
EXTENSION = "btree_gist"
EXTENSION_DDL = f"CREATE EXTENSION IF NOT EXISTS {EXTENSION};"


def check_name(rule: str) -> str:
    return f"ck_{TABLE}_{rule}"


CHECK_NAMES: tuple[str, ...] = tuple(check_name(name) for name, _ in CHECKS)
# Les dix-neuf de 22-1 à 22-2 (le modèle déclare aussi les six de 22-3a).
CONSTRAINT_NAMES: tuple[str, ...] = (*CHECK_NAMES, UNIQUE_NAME, *EXCLUDE_NAMES)

# Lot 22-3a : le brut et la retenue à la source d'un dividende. Mesuré à 22-0
# (`docs/phase0/contrat-transactions.md` §4) : `dividend_amount` porte le NET
# reçu (reçu / brut 0,73 DE, 0,83 US, 0,72 CA, 0,98 RIO) et le brut n'est
# stocké nulle part, alors que la 2047 (lot 28) part du brut et de la retenue.
# Deux colonnes NULLABLES, en devise native comme `dividend_amount`, qui reste
# le net reçu. `NULL` = pas encore saisi depuis le relevé ; une retenue de 0
# est une mesure (RIO, ADR britannique).
#
# Elles n'étaient PAS dans le modèle à 22-3a : `select(Transaction)` nomme
# chaque colonne mappée, donc les mapper avant l'`ADD COLUMN` aurait fait sortir
# toute lecture du portefeuille en « column does not exist ». Ce script est
# sorti en 0 sur la production le 2026-12-27 ; elles y sont entrées à 22-3b.
DIVIDEND_COLUMNS: tuple[tuple[str, str], ...] = (
    ("dividend_gross_amount", "double precision"),
    ("dividend_withholding_tax", "double precision"),
)
DIVIDEND_COLUMN_NAMES: tuple[str, ...] = tuple(name for name, _ in DIVIDEND_COLUMNS)

# Leurs six règles. Le reçu n'est PAS contraint à brut − retenue : mesuré à
# 22-0, EOG reçoit 0,32 $ pour 0,3286 $ attendus (centime tronqué) et RIO
# 0,66 $ pour 0,6747 $ sans retenue (frais de dépositaire) ; et une égalité
# entre flottants refuserait des saisies justes au dix-septième chiffre. Seuls
# des ordres entre valeurs SAISIES, sans arithmétique.
DIVIDEND_CHECKS: tuple[tuple[str, str], ...] = (
    ("brut_positif", "dividend_gross_amount IS NULL OR dividend_gross_amount >= 0"),
    ("retenue_positive", "dividend_withholding_tax IS NULL OR dividend_withholding_tax >= 0"),
    # Les deux se lisent sur la même ligne du relevé, et la 2047 a besoin des
    # deux : l'un sans l'autre est une saisie à moitié faite.
    (
        "brut_et_retenue_ensemble",
        "(dividend_gross_amount IS NULL) = (dividend_withholding_tax IS NULL)",
    ),
    ("brut_reserve_au_dividende", "transaction_type = 'DIVIDEND' OR dividend_gross_amount IS NULL"),
    (
        "retenue_sous_brut",
        "dividend_withholding_tax IS NULL OR dividend_withholding_tax <= dividend_gross_amount",
    ),
    ("net_sous_brut", "dividend_gross_amount IS NULL OR dividend_amount <= dividend_gross_amount"),
)
DIVIDEND_CHECK_NAMES: tuple[str, ...] = tuple(check_name(name) for name, _ in DIVIDEND_CHECKS)

# L'ordre du DDL rendu : les colonnes avant les règles qui les lisent.
GUARD_ORDER: tuple[str, ...] = (*DIVIDEND_COLUMN_NAMES, *CONSTRAINT_NAMES, *DIVIDEND_CHECK_NAMES)
_KNOWN_CONSTRAINTS: tuple[str, ...] = (*CONSTRAINT_NAMES, *DIVIDEND_CHECK_NAMES)
_COLUMN_TYPES = dict(DIVIDEND_COLUMNS)

_BY_NAME = {check_name(name): sql for name, sql in (*CHECKS, *DIVIDEND_CHECKS)}

# Le nom de la contrainte refusée, tel que Postgres (« violates check
# constraint "ck_…" », « violates exclusion constraint "ex_…" ») et SQLite
# (« CHECK constraint failed: ck_… ») le citent.
_CITED = re.compile(rf"\b((?:ck|uq|ex)_{TABLE}_[a-z_]+)\b")


def violated_constraint(message: str) -> str | None:
    """La contrainte de ce module que cite un refus de la base, sinon `None`.

    Un refus qui ne cite aucune d'elles (clé primaire, NOT NULL) n'est pas
    traduit : il reste l'erreur qu'il est.
    """
    for name in _CITED.findall(message):
        if name in _KNOWN_CONSTRAINTS:
            return name
    return None


def column_ddl(name: str) -> str:
    return f"ALTER TABLE {TABLE} ADD COLUMN {name} {_COLUMN_TYPES[name]};"


def unique_ddl() -> str:
    cols = ", ".join(NATURAL_KEY)
    return (
        f"ALTER TABLE {TABLE} ADD CONSTRAINT {UNIQUE_NAME} "
        f"UNIQUE NULLS NOT DISTINCT ({cols});"
    )


def check_ddl(name: str) -> str:
    return f"ALTER TABLE {TABLE} ADD CONSTRAINT {name} CHECK ({_BY_NAME[name]});"


def exclude_ddl(name: str = EXCLUDE_NAME) -> str:
    elements = ", ".join(f"{col} WITH {op}" for col, op in _EXCLUDE_ELEMENTS_BY_NAME[name])
    return f"ALTER TABLE {TABLE} ADD CONSTRAINT {name} EXCLUDE USING gist ({elements});"


def required_ddl(missing: tuple[str, ...] | list[str] = GUARD_ORDER) -> str:
    """Le DDL des colonnes et contraintes `missing`, dans une seule transaction.

    Postgres n'a pas d'`ADD CONSTRAINT IF NOT EXISTS` : le DDL ne porte donc
    que ce qui manque, et c'est le script qui lit la base pour le savoir. Une
    contrainte posée valide toute la table sous verrou exclusif — 46 lignes,
    rien à attendre. Un `ADD COLUMN` nullable sans défaut ne réécrit pas la
    table (Postgres ≥ 11). L'extension de l'exclusion n'est créée que si
    l'exclusion est à poser, une seule fois pour les deux ; `CREATE EXTENSION`
    est transactionnel, un échec ne laisse rien.
    """
    lines = ["BEGIN;"]
    for name in GUARD_ORDER:
        if name not in missing:
            continue
        if name in DIVIDEND_COLUMN_NAMES:
            lines.append(column_ddl(name))
        elif name == UNIQUE_NAME:
            lines.append(unique_ddl())
        elif name in EXCLUDE_NAMES:
            if EXTENSION_DDL not in lines:
                lines.append(EXTENSION_DDL)
            lines.append(exclude_ddl(name))
        else:
            lines.append(check_ddl(name))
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

# Les titres qui portent plusieurs ISIN, et leurs lignes. Les lignes sans ISIN
# sont écartées : elles ne contredisent pas l'exclusion (même règle qu'à 22-0).
SEVERAL_ISINS_SQL = (
    f"SELECT ticker, array_agg(id ORDER BY id) FROM {TABLE} WHERE isin IS NOT NULL "
    "GROUP BY ticker HAVING count(DISTINCT isin) > 1 ORDER BY ticker"
)

# Lot 22-2, l'inverse : les ISIN qui portent plusieurs tickers, et leurs lignes.
# Sur la base de 22-0 : `DE000A0WMPJ6`, lignes 7, 8, 9, 15 (AIXA) et 30 (AIXA.DE).
SEVERAL_TICKERS_SQL = (
    f"SELECT isin, array_agg(id ORDER BY id) FROM {TABLE} WHERE isin IS NOT NULL "
    "GROUP BY isin HAVING count(DISTINCT ticker) > 1 ORDER BY isin"
)


def check_state(
    server_version_num: int,
    table_exists: bool,
    present: set[str] | list[str],
    columns_present: set[str] | list[str],
    violations: dict[str, list[int]],
    duplicates: list[list[int]],
    extension_available: bool,
    several_isins: list[tuple[str, list[int]]],
    several_tickers: list[tuple[str, list[int]]],
) -> tuple[str, list[str], list[str]]:
    """Verdict sur la base lue : (`ok` | `ddl` | `refused`, raisons, à poser).

    `to_add` suit `GUARD_ORDER` : une colonne de 22-3a manquante passe avant
    les règles qui la lisent. Ces règles ne peuvent pas être violées tant que
    leurs colonnes n'existent pas (elles naissent vides).

    - `refused` quand rien ne peut être posé sans faute : table absente, ou une
      ligne qui viole une règle manquante — le DDL échouerait en entier, et la
      ligne se corrige d'abord, par Daoudi, jamais par ce dépôt ;
    - `ddl` quand il manque des contraintes posables ;
    - `ok` quand tout est posé.

    Sous Postgres 15, l'`UNIQUE` ne peut pas se poser utilement, et sans
    `btree_gist` sur le serveur l'exclusion non plus : chacune est NOMMÉE comme
    non posable, le reste est rendu.
    """
    if not table_exists:
        return "refused", [f"la table {TABLE} n'existe pas dans ce schéma"], []
    present = set(present)
    reasons: list[str] = []
    to_add: list[str] = []
    blocked = False
    for column in DIVIDEND_COLUMN_NAMES:
        if column not in set(columns_present):
            reasons.append(f"colonne {column} : absente")
            to_add.append(column)
    for name in (*CHECK_NAMES, *DIVIDEND_CHECK_NAMES):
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
    conflicts = {
        EXCLUDE_NAME: (several_isins, "plusieurs ISIN"),
        EXCLUDE_TICKER_NAME: (several_tickers, "plusieurs tickers"),
    }
    for name in EXCLUDE_NAMES:
        if name in present:
            continue
        groups, what = conflicts[name]
        if not extension_available:
            reasons.append(f"{name} : non posable, extension {EXTENSION} absente du serveur")
        elif groups:
            blocked = True
            for key, ids in groups:
                reasons.append(f"{name} : {key} porte {what}, lignes {', '.join(map(str, ids))}")
        else:
            reasons.append(f"{name} : absente")
            to_add.append(name)
    if blocked:
        return "refused", reasons, []
    if to_add:
        return "ddl", reasons, [name for name in GUARD_ORDER if name in to_add]
    if reasons:
        # Ne manquent que des contraintes non posables sur ce serveur.
        return "refused", reasons, []
    return "ok", [], []
