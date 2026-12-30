"""La piste d'audit des registres du fonds (lot 16-1b) : le DDL exact, et sa vérification.

Deux garanties, posées DANS POSTGRES et non dans le code qui écrit :

1. **Les registres refusent UPDATE, DELETE et TRUNCATE.** Mesuré en Phase 0
   (`docs/phase0/piste-audit.md` §2) : 8 tables sur 11 ne sont jamais
   modifiées par le code, donc un trigger qui refuse ne casse aucun chemin.
   `halal_status_history` (16-1a) s'y ajoute, les deux registres de la
   dérogation (16-2a, `compliance_override` et son approbation), sa
   consommation (16-2b, `compliance_override_use`), et `audit_chain`
   elle-même. Le journal des appels MCP (23-1, `mcp_call_log`) aussi, mais
   sans entrer dans la chaîne (`APPEND_ONLY_TABLES`), comme le journal des
   verdicts (R121-2, `decision_log`).
   `fund_position` est écrite UNE FOIS PAR COLONNE : chaque UPDATE du code
   porte `entry_price IS NULL`, `exit_price IS NULL` ou `exit_proposal_id IS
   NULL` dans son `WHERE` ; son trigger refuse qu'une colonne déjà posée
   change, et laisse `pending_reason` bouger tant que l'entrée n'est pas
   posée — exactement ce que fait `_set_pending` — et `exit_pending_reason`
   tant que la sortie ne l'est pas (D285 ; colonne posée à la main par
   `scripts.fund_position_ddl`, absente, elle n'apparaît jamais dans la boucle).
2. **Chaque ligne insérée dans un registre chaîné entre dans `audit_chain`**
   avec `sha256(maillon précédent, table, ligne)`, calculé par Postgres : un
   processus qui calculerait sa propre chaîne pourrait la recalculer.

`transactions` n'est PAS couverte : éditée et purgée par le front, hors lot
(16-0 §2), et la doctrine interdit d'y toucher. `halal_status` non plus : elle
est écrasée par conception, c'est son historique qui est chaîné.

**Ce module n'exécute rien.** Le DDL se passe à la main, par Daoudi
(`python -m scripts.audit_trail_ddl` le rend et sort en 2) : un trigger est
une décision du product owner, pas un effet de bord du démarrage
(`docs/no-nominal-ddl.md`). Il est idempotent : `CREATE OR REPLACE FUNCTION`
et `DROP TRIGGER IF EXISTS` avant chaque `CREATE TRIGGER` (`CREATE OR REPLACE
TRIGGER` n'existe qu'à partir de Postgres 14).

Les fonctions trouvent `audit_chain` dans le schéma de la table qui déclenche
(`TG_TABLE_SCHEMA`), jamais par le `search_path` de la session : c'est ce qui
permet aux tests de tout poser dans un schéma jetable.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping

# Les huit registres en ajout seul de la Phase 0 (§2), plus l'historique halal
# de 16-1a et la dérogation de 16-2a et 16-2b (`#716` : « inscrite dans le
# registre infalsifiable »). L'ordre est celui du DDL rendu, rien d'autre.
CHAINED_TABLES: tuple[str, ...] = (
    "fund_proposal",
    "fund_valuation",
    "committee_claim",
    "committee_draw",
    "committee_claim_draw",
    "committee_verdict",
    "committee_risk",
    "committee_claim_risk",
    "halal_status_history",
    "compliance_override",
    "compliance_override_approval",
    "compliance_override_use",
)
CHAIN_TABLE = "audit_chain"
WRITE_ONCE_TABLE = "fund_position"

# En ajout seul SANS entrer dans la chaîne (lot 23-1, `docs/phase0/journal-mcp.md`
# §2.3) : `audit_chain_append` recopierait chaque corps de réponse dans
# `audit_chain.row_json` (stockage doublé) et prendrait le verrou de la chaîne
# à chaque appel MCP (appels sérialisés avec les écritures du fonds). La ligne
# porte sa propre empreinte ; le refus d'UPDATE, DELETE et TRUNCATE suffit.
#
# Le journal des verdicts (R121-2, `decision_log`) aussi, hors de la chaîne pour
# la raison de `fund_refusal` : une ligne écrite avant que ce DDL soit passé
# resterait hors chaîne pour toujours, et `audit_trail_verify` en échec.
APPEND_ONLY_TABLES: tuple[str, ...] = ("mcp_call_log", "decision_log")

# `sha256()` est native depuis Postgres 11 ; `EXECUTE FUNCTION` dans
# `CREATE TRIGGER` aussi. En dessous, le script refuse au lieu de rendre un
# DDL qui échouerait à moitié.
MIN_SERVER_VERSION_NUM = 110000

# Le maillon d'avant le premier. Production vide au 2026-11-29 (16-0 §3) :
# la chaîne part de lui, sans rattrapage.
GENESIS_HASH = "0" * 64

FN_APPEND_ONLY = "audit_append_only"
FN_CHAIN_APPEND = "audit_chain_append"
FN_WRITE_ONCE = "audit_fund_position_write_once"

TRG_APPEND_ONLY = "audit_append_only"
TRG_APPEND_ONLY_TRUNCATE = "audit_append_only_truncate"
TRG_CHAIN_APPEND = "audit_chain_append"
TRG_WRITE_ONCE = "audit_write_once"

# Les corps tels que Postgres les garde dans `pg_proc.prosrc` : le script
# compare ce texte, octet pour octet, pour dire si une fonction est périmée.
FUNCTION_BODIES: dict[str, str] = {
    FN_APPEND_ONLY: """
BEGIN
  RAISE EXCEPTION 'audit_append_only: % refusé sur %.%',
    TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME;
END;
""",
    FN_CHAIN_APPEND: """
DECLARE
  prev text;
  payload text := row_to_json(NEW)::text;
BEGIN
  -- Un seul écrivain à la fois : sans ce verrou, deux transactions liraient
  -- le même dernier maillon (et `prev_hash` UNIQUE refuserait la seconde).
  EXECUTE format('LOCK TABLE %I.audit_chain IN SHARE ROW EXCLUSIVE MODE', TG_TABLE_SCHEMA);
  EXECUTE format('SELECT hash FROM %I.audit_chain ORDER BY id DESC LIMIT 1', TG_TABLE_SCHEMA)
    INTO prev;
  prev := coalesce(prev, repeat('0', 64));
  EXECUTE format('INSERT INTO %I.audit_chain (table_name, row_id, row_json, prev_hash, hash) VALUES ($1, $2, $3, $4, $5)', TG_TABLE_SCHEMA)
    USING TG_TABLE_NAME::text, NEW.id, payload, prev,
      encode(sha256(convert_to(prev || chr(10) || TG_TABLE_NAME || chr(10) || payload, 'UTF8')), 'hex');
  RETURN NULL;
END;
""",
    FN_WRITE_ONCE: """
DECLARE
  old_row jsonb := to_jsonb(OLD);
  new_row jsonb := to_jsonb(NEW);
  col text;
BEGIN
  FOR col IN SELECT jsonb_object_keys(old_row) LOOP
    IF (new_row -> col) IS NOT DISTINCT FROM (old_row -> col) THEN
      CONTINUE;
    END IF;
    -- La raison d'attente bouge tant que l'entrée n'est pas posée, et
    -- seulement jusque-là (`fund_book._set_pending`).
    IF col = 'pending_reason' THEN
      IF old_row ->> 'entry_price' IS NULL THEN
        CONTINUE;
      END IF;
    -- Même règle pour la sortie (D285) : son motif bouge tant que la sortie
    -- n'est pas posée, et l'UPDATE qui la pose l'efface.
    ELSIF col = 'exit_pending_reason' THEN
      IF old_row ->> 'exit_price' IS NULL THEN
        CONTINUE;
      END IF;
    ELSIF jsonb_typeof(old_row -> col) = 'null' THEN
      CONTINUE;
    END IF;
    RAISE EXCEPTION 'audit_write_once: colonne % déjà posée sur %.% id=%',
      col, TG_TABLE_SCHEMA, TG_TABLE_NAME, OLD.id;
  END LOOP;
  RETURN NEW;
END;
""",
}


def _function_ddl(name: str) -> str:
    return (
        f"CREATE OR REPLACE FUNCTION {name}() RETURNS trigger\n"
        f"LANGUAGE plpgsql AS $audit${FUNCTION_BODIES[name]}$audit$"
    )


def _trigger_ddl(table: str, trigger: str, timing: str, level: str, function: str) -> tuple[str, str]:
    return (
        f"DROP TRIGGER IF EXISTS {trigger} ON {table}",
        f"CREATE TRIGGER {trigger} {timing} ON {table}\n"
        f"  FOR EACH {level} EXECUTE FUNCTION {function}()",
    )


def expected_triggers() -> dict[tuple[str, str], str]:
    """(table, trigger) → la fonction qu'il doit appeler. Quarante-cinq triggers."""
    expected: dict[tuple[str, str], str] = {}
    for table in (*CHAINED_TABLES, CHAIN_TABLE, *APPEND_ONLY_TABLES):
        expected[(table, TRG_APPEND_ONLY)] = FN_APPEND_ONLY
        expected[(table, TRG_APPEND_ONLY_TRUNCATE)] = FN_APPEND_ONLY
    for table in CHAINED_TABLES:
        expected[(table, TRG_CHAIN_APPEND)] = FN_CHAIN_APPEND
    expected[(WRITE_ONCE_TABLE, TRG_WRITE_ONCE)] = FN_WRITE_ONCE
    expected[(WRITE_ONCE_TABLE, TRG_APPEND_ONLY)] = FN_APPEND_ONLY
    expected[(WRITE_ONCE_TABLE, TRG_APPEND_ONLY_TRUNCATE)] = FN_APPEND_ONLY
    return expected


def ddl_statements() -> tuple[str, ...]:
    """Les instructions, une par élément, sans `;` : exécutables une à une."""
    statements: list[str] = [_function_ddl(name) for name in FUNCTION_BODIES]
    for table in (*CHAINED_TABLES, CHAIN_TABLE, *APPEND_ONLY_TABLES):
        statements += _trigger_ddl(
            table, TRG_APPEND_ONLY, "BEFORE UPDATE OR DELETE", "ROW", FN_APPEND_ONLY
        )
        statements += _trigger_ddl(
            table, TRG_APPEND_ONLY_TRUNCATE, "BEFORE TRUNCATE", "STATEMENT", FN_APPEND_ONLY
        )
    for table in CHAINED_TABLES:
        statements += _trigger_ddl(
            table, TRG_CHAIN_APPEND, "AFTER INSERT", "ROW", FN_CHAIN_APPEND
        )
    statements += _trigger_ddl(
        WRITE_ONCE_TABLE, TRG_WRITE_ONCE, "BEFORE UPDATE", "ROW", FN_WRITE_ONCE
    )
    statements += _trigger_ddl(
        WRITE_ONCE_TABLE, TRG_APPEND_ONLY, "BEFORE DELETE", "ROW", FN_APPEND_ONLY
    )
    statements += _trigger_ddl(
        WRITE_ONCE_TABLE, TRG_APPEND_ONLY_TRUNCATE, "BEFORE TRUNCATE", "STATEMENT", FN_APPEND_ONLY
    )
    return tuple(statements)


def required_ddl() -> str:
    """Le DDL à coller dans `psql`, en une transaction : tout ou rien."""
    return "BEGIN;\n\n" + ";\n\n".join(ddl_statements()) + ";\n\nCOMMIT;"


def chain_hash(prev_hash: str, table_name: str, row_json: str) -> str:
    """L'empreinte d'un maillon, la même formule que `audit_chain_append`.

    Sert au vérificateur (16-1c), et aux tests qui comparent ce calcul à celui
    de Postgres sur des lignes réelles.
    """
    payload = f"{prev_hash}\n{table_name}\n{row_json}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def first_broken_link(links: Iterable[tuple]) -> dict | None:
    """Le premier maillon rompu de la chaîne, ou `None`. Pur, testé sans base.

    `links` : (id, table, row_id, row_json, prev_hash, hash), dans l'ordre des
    `id`. Les trous de numérotation ne comptent pas (une transaction annulée
    consomme un numéro) : seul le chaînage des empreintes fait foi.

    - `prev_hash_mismatch` : le maillon ne suit pas le précédent — un maillon
      a été retiré, ajouté ou réécrit avant lui ;
    - `unknown_table` : le trigger n'écrit que les registres chaînés ;
    - `hash_mismatch` : son contenu n'a plus l'empreinte inscrite.

    Ne voit PAS le retrait des derniers maillons : rien ne les suit.
    """
    previous = GENESIS_HASH
    for link_id, table, row_id, row_json, prev_hash, digest in links:
        if prev_hash != previous:
            reason = "prev_hash_mismatch"
        elif table not in CHAINED_TABLES:
            reason = "unknown_table"
        elif chain_hash(prev_hash, table, row_json) != digest:
            reason = "hash_mismatch"
        else:
            previous = digest
            continue
        return {"link_id": link_id, "table": table, "row_id": row_id, "reason": reason}
    return None


def check_state(
    *,
    server_version_num: int,
    chain_table_exists: bool,
    triggers: Iterable[tuple[str, str, str]],
    function_sources: Mapping[str, str],
    missing_tables: Iterable[str] = (),
) -> tuple[str, list[str]]:
    """Ce qu'il manque à la base pour porter la piste. Pur, testé sans base.

    `triggers` : (table, trigger, fonction appelée) des triggers ACTIFS du
    schéma ; `function_sources` : nom → `prosrc` ; `missing_tables` : les
    tables de `APPEND_ONLY_TABLES` absentes. Rend `(état, raisons)` :

    - `refused` : Postgres trop ancien, ou `audit_chain` ou un registre en
      ajout seul absent (ils naissent du `create_all` du démarrage : déployer
      d'abord). Aucun DDL ne s'y passe ;
    - `ddl_required` : une fonction absente ou périmée, un trigger absent ou
      branché sur une autre fonction — le DDL entier se repasse, il est
      idempotent ;
    - `ok` : rien à faire.
    """
    if server_version_num < MIN_SERVER_VERSION_NUM:
        return "refused", [
            f"Postgres {server_version_num} : sha256() et EXECUTE FUNCTION exigent "
            f"au moins {MIN_SERVER_VERSION_NUM}"
        ]
    if not chain_table_exists:
        return "refused", [
            f"table {CHAIN_TABLE} absente : elle naît du create_all du démarrage, "
            "déployer la version qui la porte avant de passer le DDL"
        ]
    # Un registre absent ferait échouer son `CREATE TRIGGER`, donc le DDL
    # entier (une transaction). Cas réel : le script de 23-1 lancé contre une
    # base où la version qui crée `mcp_call_log` n'est pas encore déployée.
    missing = sorted(missing_tables)
    if missing:
        return "refused", [
            f"table {table} absente : elle naît du create_all du démarrage, "
            "déployer la version qui la porte avant de passer le DDL"
            for table in missing
        ]

    reasons: list[str] = []
    for name, body in FUNCTION_BODIES.items():
        present = function_sources.get(name)
        if present is None:
            reasons.append(f"fonction {name} absente")
        # Un DDL collé depuis un fichier Windows arrive en CRLF : même corps.
        elif present.replace("\r\n", "\n") != body:
            reasons.append(f"fonction {name} périmée")
    present_triggers = {(table, trigger): function for table, trigger, function in triggers}
    for (table, trigger), function in expected_triggers().items():
        actual = present_triggers.get((table, trigger))
        if actual is None:
            reasons.append(f"trigger {trigger} absent de {table}")
        elif actual != function:
            reasons.append(f"trigger {trigger} de {table} appelle {actual}, pas {function}")
    return ("ddl_required", reasons) if reasons else ("ok", [])
