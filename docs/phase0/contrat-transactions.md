# Lot 22-0 — Phase 0 : quelles règles les opérations saisies respectent-elles déjà ?

Rejouable : `python -m scripts.measure_contrat_transactions` (relit le gel,
écrit `contrat-transactions.json`, sort en 0 ; en 2 sans rien écrire si le gel
n'a pas ses 46 lignes). Gel : `contrat-transactions-served.json`, lu au MCP le
2026-11-30 vers 07:25 UTC (`portfolio_transactions`, 46 lignes ; montants par
action de `ticker_dividends_splits` pour EOG, AIXA.DE, RIO, VOXR).

**Honnêteté de protocole** : les règles candidates ont été écrites APRÈS une
première lecture des 46 lignes (la lecture servait à les choisir). Ce qui les
protège du sur-ajustement est ailleurs : chacune recopie une garde déjà en
place dans `TransactionIn` ou une convention déjà écrite dans le code, avec sa
raison dans la colonne `why` du JSON ; aucune n'a été assouplie pour laisser
passer une ligne. Les deux candidates « témoins » sont là pour prouver que la
sonde refuse quand il faut.

## 1. Pourquoi mesurer avant le DDL

`ALTER TABLE … ADD CONSTRAINT … CHECK` échoue si **une** ligne viole la règle,
et `transactions` est la seule table qui ne se reconstruit pas. Un CHECK
s'applique aussi à `POST /transactions/bulk` (la restauration) : une règle que
l'histoire réelle viole rendrait la sauvegarde hebdomadaire non restaurable —
exactement ce que `_REPLAYS_HISTORY` évite côté API.

## 2. Les règles par ligne (CHECK)

18 candidates. **16 tiennent sur les 46 lignes**, et une 17ᵉ aussi
(`isin_present_sur_titre`) mais reste un témoin : l'ISIN est optionnel à la
saisie et le restera.

| règle | violations |
|---|---|
| `type_connu`, `devise_connue`, `source_change_connue` | 0 |
| `frais_positifs`, `quantite_strictement_positive`, `prix_positif` | 0 |
| `change_strictement_positif`, `change_euro_a_un`, `dividende_positif` | 0 |
| `ordre_complet`, `achat_decaisse` | 0 |
| `tresorerie_sur_cash`, `tresorerie_montant_positif`, `cash_reserve_a_la_tresorerie` | 0 |
| `dividende_complet`, `dividende_egal_flux` | 0 |
| `isin_present_sur_titre` (témoin) | 0 |
| `vente_encaisse` (témoin) | **#22** — la vente VOXR de 0,007 action rend −1,12 $ : ligne réelle, la règle est REFUSÉE |

**Le SQL et le Python disent la même chose, prouvé sur un moteur SQL** :
`tests/test_measure_contrat_transactions.py` crée la table dans SQLite, y
insère les 46 lignes et 1 012 lignes abîmées champ par champ, et compare
`WHERE NOT (<expr>)` — la sémantique exacte d'un CHECK, qui laisse passer
l'inconnu — au prédicat Python. Deux écarts y ont été trouvés et corrigés
avant d'écrire ce document : `fees >= 0` laissait passer `NULL` (d'où
`fees IS NOT NULL AND …`, qui redit le NOT NULL du modèle), et
`net_cash_flow = dividend_amount` laissait passer un dividende sans montant.

## 3. Unicité

- **Clé naturelle** (`date, transaction_type, ticker, currency, quantity,
  unit_price, net_cash_flow, dividend_amount`) : **aucun doublon** sur 46
  lignes. Les cas proches sont légitimes : deux achats AIXA le 2026-03-12 (#8
  et #9, quantités différentes), un versement et un retrait de 50 € le
  2026-03-03 (#40, #41, types différents).
- **Un ticker = un ISIN** : tient (aucun ticker ne porte deux ISIN).
- **Un ISIN = un ticker : NE TIENT PAS.** `DE000A0WMPJ6` (Aixtron) porte
  `AIXA` (#7, #8, #9 et le dividende #15) et `AIXA.DE` (#30). C'est connu
  depuis le lot 5a, qui les regroupe par ISIN pour la concentration ; mais
  une contrainte ISIN → ticker échouerait à la pose. La lever demande soit
  de réécrire quatre lignes de `transactions` (opération de Daoudi), soit de
  renoncer à cette règle dans la base. **Décision demandée par ticket
  `arbitrage`.** Note de faisabilité : ce n'est pas un CHECK (règle entre
  lignes) ; en Postgres, une contrainte d'exclusion
  `EXCLUDE USING gist (isin WITH =, ticker WITH <>)` (extension `btree_gist`)
  ou un trigger.

## 4. Dividendes : la colonne porte le NET, le brut n'est stocké nulle part

Montant reçu (`dividend_amount`) rapporté au brut attendu = montant par action
publié × quantité détenue la veille du détachement :

| titre | détachement | brut attendu | reçu | reçu / brut | lecture |
|---|---|---|---|---|---|
| AIXA (DE) | 2026-05-14 | 0,1502 € | 0,11 € | 0,732 | retenue allemande 26,375 % → 0,1106 |
| EOG (US) | 2026-07-17 | 0,3866 $ | 0,32 $ | 0,828 | retenue US 15 % → 0,3286, centime tronqué |
| VOXR (CA) | 2026-06-30 | 0,1381 $ | 0,10 $ | 0,724 | retenue canadienne 25 % → 0,1036 |
| RIO (ADR, UK) | 2026-03-06 | 0,6747 $ | 0,66 $ | 0,978 | pas de retenue britannique ; l'écart est compatible avec des frais de dépositaire |

**Trois sur quatre sont nets de retenue à la source** ; la colonne ne dit pas
le brut, et rien ne le stocke. Or la déclaration 2047 (lot 28) part du BRUT et
de la retenue. Les taux ci-dessus sont des lectures, pas des sources : ils se
citeront avec leur convention au lot 28 ; ce que la mesure établit est le
rapport, pas le taux.

**Deux détachements sans dividende saisi**, dans une fenêtre de 75 jours (les
quatre reçus sont arrivés 5 à 41 jours après le détachement) :

- **EOG, détaché le 2026-10-16** : 0,379 action détenue, ≈ 0,39 $ brut ;
- **RIO, détaché le 2026-08-14** : 0,542 action détenue, ≈ 1,14 $ brut.

Ce sont des absences dans la saisie, pas des erreurs prouvées : le relevé XTB
tranche (lot 21). Elles faussent déjà de quelques centimes le TWR et le pont
de performance (marche « dividendes »).

## 5. Ce que 22-1 et la suite feront

- **22-1** — les 16 CHECK qui tiennent, plus `UNIQUE` sur la clé naturelle et
  « un ticker = un ISIN » : déclarés dans le modèle (bases neuves), et un
  script qui **rend le DDL exact sans l'exécuter**, relit la table et refuse
  (sortie 2) si une ligne viole une règle, en la nommant. Daoudi le passe.
- **22-1b** (2026-11-30) — « un ticker = un ISIN », sorti de 22-1 parce que
  ce n'est pas un CHECK. Voir §6.
- **22-2** — « un ISIN = un ticker », après la réponse au ticket. Voir §7.
- **22-3** — brut et retenue : deux colonnes NULLABLES (`ALTER TABLE … ADD
  COLUMN`, à la main), `dividend_amount` restant le net reçu ; les quatre
  dividendes passés se complètent depuis le relevé, jamais depuis le rapport
  ci-dessus. **pandera refusé** (texte du lot) : la règle vit dans la base.
  **Découpé le 2026-11-30** : 22-3a rend les colonnes et six règles par le
  script de 22-1 sans les mapper (les mapper avant le DDL casserait toute
  lecture de la table) ; 22-3b les mappe une fois le script sorti en 0. Le
  reçu n'est pas contraint à brut − retenue : le tableau ci-dessus le dément
  pour EOG (centime tronqué) et RIO (frais de dépositaire).

## 6. Lot 22-1b — une règle entre lignes : contrainte d'exclusion ou trigger ?

Tranché une fois pour 22-1b et 22-2 (même forme, colonnes inversées).

| critère | `EXCLUDE USING gist (ticker WITH =, isin WITH <>)` | trigger `BEFORE INSERT OR UPDATE` |
|---|---|---|
| exactitude sous deux écritures simultanées | exacte (l'index arbitre) | deux transactions peuvent passer chacune sans voir l'autre |
| lisible par le script de 22-1 | oui, `pg_constraint.contype = 'x'`, à côté des dix-sept | non, il faudrait lire `pg_trigger` et le corps de la fonction |
| message de refus | `violates exclusion constraint "ex_transactions_…"`, le nom suffit | à écrire à la main (`RAISE … USING CONSTRAINT`) |
| prix | l'extension `btree_gist` | une fonction PL/pgSQL à maintenir |

**Retenu : l'exclusion**, `ex_transactions_un_isin_par_ticker`. Son prix,
l'extension, est mesuré :

- `btree_gist` est **« trusted » depuis Postgres 13** : le propriétaire de la
  base la crée sans être superutilisateur ;
- **disponible sur le Postgres 16 de la CI** :
  `test_btree_gist_est_disponible_sur_le_postgres_de_la_ci`, et la contrainte
  posée par `create_all` puis par le DDL rendu, refusant un second ISIN sous
  AIXA ;
- **en production, non mesurable d'ici** (aucun accès à la base, voulu) : le
  script lit `pg_available_extensions` avant de rendre le DDL, et nomme
  l'exclusion « non posable » si l'extension manque, en rendant le reste ;
- **SQLite** (tests) ne connaît pas `EXCLUDE` : la contrainte est déclarée
  `ddl_if(dialect="postgresql")`, mesuré par compilation — rendue en
  Postgres, absente du `CREATE TABLE` SQLite, qui se crée sans erreur ;
- **base neuve** : `create_all` exige l'extension AVANT la table ; un
  `before_create` sur `transactions` lance `CREATE EXTENSION IF NOT EXISTS
  btree_gist`, jamais sur la base peuplée (la table existe, l'événement ne part
  pas).

**Les lignes sans ISIN n'entrent pas en conflit** (`NULL <> x` est inconnu) :
c'est la règle de la sonde 22-0 (`one_to_one` écarte les lignes sans ISIN), et
l'ISIN reste optionnel à la saisie. Sur les 46 lignes, aucun titre ne porte
deux ISIN : le DDL passe tel quel.

## 7. Lot 22-2 — un ISIN = un ticker, après le ticket `#736`

**Tranché par Daoudi le 2026-11-30 à 08:38 UTC** (option 1) : renommer les
quatre lignes AIXA (#7, #8, #9, #15) en AIXA.DE, puis poser la règle. La
normalisation à la saisie qu'il demande aussi (le ticker résolu depuis l'ISIN)
est sortie en **22-2b** : aucune source servie ne résout un ISIN en ticker
(`symbol_search` ne sert aucun ISIN, mesuré faux sur `ASML.AS` et `MC.PA`),
c'est une Phase 0 à part.

- **La règle** : `ex_transactions_un_ticker_par_isin`,
  `EXCLUDE USING gist (isin WITH =, ticker WITH <>)` — la forme de §6, colonnes
  inversées, même extension (créée une seule fois dans le DDL rendu). Une ligne
  sans ISIN n'entre pas en conflit.
- **Le renommage est une écriture dans `transactions`** : il revient à Daoudi,
  jamais au dépôt. Tant qu'il n'est pas passé, le script nomme
  `DE000A0WMPJ6 porte plusieurs tickers, lignes 7, 8, 9, 15, 30` et ne rend
  **aucun** DDL (sortie 2) — y compris les dix-huit autres contraintes, puisque
  le DDL passe en une transaction.
- **Ce que le renommage change à l'écran, mesuré au MCP (`portfolio_summary`,
  2026-11-30 09:06 UTC)** : deux lignes Aixtron aujourd'hui, AIXA (1,0014
  action, PRU 34,44 €) et AIXA.DE (1 action, PRU 36,60 €), chacune ~8,9 % du
  portefeuille ; après, une seule ligne de 2,0014 actions (71,09 € investis,
  PRU ≈ 35,52 €), ~17,8 % — le poids que `concentration.by_isin` calculait déjà.
  Aucune clé du code ne dépend de la forme `AIXA` pour les prix ou l'indice :
  `PORTFOLIO_TICKER_TO_QUOTE` ramène déjà AIXA.DE à la clé AIXA du DAX. Reste
  `halal_status`, clé par la forme portefeuille (0 ligne mesurée au 2026-09-13,
  non relisible d'ici) : la vérifier avant.
- **Le chemin, rejoué sur le Postgres 16 de la CI** avec les 46 lignes
  (`test_la_base_peuplee_nomme_aixa_puis_recoit_le_ddl_apres_le_renommage`) :
  refus nommé → renommage (4 lignes) → DDL des dix-neuf → sortie 0.

Les commandes, dans l'ordre, pour Daoudi :

```sql
SELECT symbol FROM halal_status WHERE symbol IN ('AIXA', 'AIXA.DE');  -- à renommer aussi s'il sort AIXA
BEGIN;
UPDATE transactions SET ticker = 'AIXA.DE' WHERE ticker = 'AIXA' AND isin = 'DE000A0WMPJ6';
-- doit afficher UPDATE 4 ; sinon ROLLBACK;
COMMIT;
```

puis `python -m scripts.transactions_contract_ddl`, coller le DDL rendu dans
`psql`, relancer → 0.
