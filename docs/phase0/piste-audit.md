# Lot 16-0 — la piste d'audit : quelles tables verrouiller, et sur quoi chaîner

Mesuré le 2026-11-29 vers 23:15 UTC, depuis le pilote local. Rejouable hors
réseau : `python -m scripts.measure_piste_audit` relit le code et
`docs/phase0/piste-audit.json` (comptes de production figés par le MCP).

## 1. Le texte et ce qu'il ne dit pas

Résumé du lot 16 (`docs/lots-14-29.md`) : « triggers Postgres anti
UPDATE/DELETE + chaîne sha256, table `compliance_override` (demandeur ≠
approbateur), historique des statuts charia (`halal_status` est écrasé
aujourd'hui). DDL à la main. »

Il ne nomme **pas les tables** que les triggers couvrent, ni **ce qu'un
`compliance_override` lève**. La première se tranche par la mesure (§2), la
seconde non (§5).

## 2. Les sites d'écriture du code

| table | écritures dans `app/` et `scripts/` | trigger anti UPDATE/DELETE |
|---|---|---|
| `fund_proposal` | INSERT (`record_proposal`) | **posable tel quel** |
| `fund_valuation` | INSERT (`fund_book._append_valuation`) | **posable tel quel** |
| `committee_claim`, `committee_claim_draw`, `committee_claim_risk` | INSERT (`record_claim`) | **posable tel quel** |
| `committee_draw` | INSERT (`record_draw`) | **posable tel quel** |
| `committee_verdict` | INSERT (`committee_pass`) | **posable tel quel** |
| `committee_risk` | INSERT (`record_claim`, `record_risk`) | **posable tel quel** |
| `fund_position` | INSERT + **4 UPDATE** (entrée, sortie, raison d'attente, `exit_proposal_id`) | **non** : règle par colonne |
| `halal_status` | INSERT + **UPDATE ORM** (`set_halal_status`, ligne écrasée) | **non** : historique à côté |
| `transactions` | INSERT + UPDATE (`PUT`) + **3 DELETE** (`DELETE`, import et restauration `replace=true`) | **hors lot** |

**8 tables sur 11 sont en ajout seul dans le code** : un trigger qui refuse
UPDATE et DELETE ne casse aucun chemin.

`fund_position` est **écrite une seule fois par colonne**, pas en ajout seul :
chaque UPDATE du code porte déjà `entry_price IS NULL`, `exit_price IS NULL`
ou `exit_proposal_id IS NULL` dans son `WHERE`. Le trigger qui lui convient
refuse qu'une colonne déjà posée change (`OLD.x IS NOT NULL AND NEW.x IS
DISTINCT FROM OLD.x`), et laisse `pending_reason` bouger tant que
`entry_price` est nul — exactement ce que fait `_set_pending`.

`halal_status` est écrasée par conception (une ligne par symbole, clé
primaire). L'historique demandé ne se fait pas en verrouillant la table, il
se fait par une table `halal_status_history` en ajout seul, écrite **dans la
même transaction** que la saisie (ou par un trigger `AFTER INSERT OR UPDATE`).

`transactions` est éditée et purgée **par le front** (modification, suppression,
import « remplacer »). Un trigger anti UPDATE/DELETE y casserait ces quatre
chemins, et la doctrine interdit de toucher cette table : **elle sort du lot
16** ; son contrat de données est le lot 22.

## 3. La production : tout est vide

| table | lignes (MCP, 2026-11-29) |
|---|---|
| `fund_proposal` | **0** (`fund_proposals`, `rows_available`) |
| `committee_claim` | **0** (`fund_committee`) |
| `fund_position` | **0** (`fund_book`, lot 15-0) |
| `halal_status` | **0 sur les 6 lignes détenues** (`never_verified` partout) |

Conséquence : **la chaîne sha256 démarre au bloc zéro sans rattrapage**, et
l'historique halal ne perd rien de ce qui a déjà été écrasé — rien ne l'a été.
C'est le moment le moins cher pour poser la piste.

## 4. Ce que le code devra respecter (16-1)

- **Une table de chaîne à part** (`audit_chain` : table, id de ligne, ligne en
  JSON, hachage précédent, hachage), remplie par un trigger `AFTER INSERT` sur
  les 8 tables : aucune colonne ajoutée à une table existante, donc aucun
  `ALTER TABLE` (`docs/no-nominal-ddl.md`) ; `audit_chain` naît de
  `create_all`, verrouillée elle aussi.
- Hachage **dans Postgres** (`sha256(convert_to(prev || row_json, 'UTF8'))`,
  fonction native depuis Postgres 11), pas en Python : un processus qui
  calculerait sa propre chaîne pourrait la recalculer. Le script de DDL lit
  `server_version_num` et **refuse** sous 110000.
- **Triggers = DDL à la main, par Daoudi** : un script qui rend le DDL exact
  (`REQUIRED_DDL`), refuse d'écrire et sort en 2 ; un vérificateur en lecture
  qui recalcule la chaîne et nomme le premier maillon rompu.
- Les tests de triggers tournent sur le **Postgres 16 de la CI**
  (`TEST_DATABASE_URL`) ; SQLite ne les voit pas, et aucun test ne prétendra le
  contraire.
- Un trigger qui refuse lève une erreur **nommée** (`audit_append_only`), jamais
  un échec muet.

## 5. Ce qui ne se tranche pas ici : `compliance_override`

« Demandeur ≠ approbateur » suppose deux personnes ; le dépôt n'en connaît
qu'une (Daoudi), plus des **postes** d'agents en texte libre (`role`,
`agent`). Le résumé ne dit ni ce qu'une dérogation lève (un BLOCK de la porte
du lot 15 ? un titre d'une liste d'exclusion du lot 2 ? un statut halal
périmé ?) ni qui approuve. Question posée en arbitrage ; la partie
`compliance_override` devient 16-2 et attend la réponse. 16-1 n'en dépend pas.
