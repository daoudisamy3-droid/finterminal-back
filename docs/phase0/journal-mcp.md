# Lot 23-0 — Phase 0 : garder chaque réponse du MCP, à quel prix et sous quelle forme

Lot 23 (texte de Daoudi, `docs/lots-14-29.md`) : « Journal des appels MCP (à
nommer D4-MCP) : table `mcp_call_log` en ajout seul dans `relay_get`, sha256 +
corps jsonb. » Découpé le 2026-11-30 : **23-0** (cette mesure), **23-1** (la
table, l'écriture dans `relay_get`, les triggers d'ajout seul). Rien dans
`app/` ici.

Rejouer : `python -m scripts.measure_journal_mcp` (relit le gel, réécrit
`docs/phase0/journal-mcp.json`) ; `--freeze` refait le gel depuis les sessions
du poste. Le gel ne recopie **aucun corps** : jour, outil, octets, octets après
zlib, statut — une ligne par appel.

**Ordre de lecture, dit franchement** : un premier comptage brut (sans
dédoublonnage) a été lu avant que ce protocole soit écrit. Aucune décision
ci-dessous n'est un seuil posé sur ces nombres : ils chiffrent le PRIX des
décisions (§3), qui se tranchent sur le contrat de Postgres et le code de la
piste d'audit (§2).

## 1. Ce qui a été mesuré

**Panel** : tous les appels d'outils FinTerminal laissés par les sessions
Claude Code du poste (`~/.claude/projects/*/*.jsonl`, 1 322 transcriptions),
dédoublonnés par identifiant d'appel — un sous-agent recopie les appels de sa
session parente, d'où 3 125 lignes brutes pour **2 058 appels**. Du 2026-10-25
au 2026-11-30, **21 jours actifs**.

**Borne BASSE** : les appels faits depuis claude.ai (navigateur, téléphone) ne
laissent rien sur ce poste. Le volume réel est au-dessus.

| grandeur | valeur |
|---|---|
| appels par jour actif (`relay_get`, un `tickers_batch` compté par symbole) | médiane **37**, maximum **476** (2026-11-27) |
| taille SERVIE d'une réponse (JSON compact, `ensure_ascii=False`, 2 037 mesurées) | médiane **6 461 o**, p90 22 802, p99 156 971, max **194 066** ; moyenne 13 610 |
| rapport zlib niveau 6 | **4,79** |
| réponses au-dessus du plafond de 200 Ko transportées | **0** ; refus `payload_too_large` : **1** |
| corps portant un `\u0000` | **0** sur 2 037 |
| statuts | 200 : 1 959 · 404 : 33 · 422 : 5 · 503 : 4 · sans statut : 56 |

Les 56 « sans statut » sont 36 `tickers_batch` (leur statut est par symbole,
dans `results`) et 20 erreurs du client MCP lui-même (non JSON : délai, refus
de validation) — ces 20 n'ont jamais atteint `relay_get` et n'entreraient pas
au journal. Un fichier de réponse disparu du disque (1 sur 108) est compté à
part, jamais deviné.

La taille reçue par le client et la taille servie coïncident (rapport 1,00) :
le client reçoit déjà le JSON compact.

## 2. Les décisions, et ce qui les tranche

### 2.1 L'empreinte se prend sur les OCTETS SERVIS

`sha256(response.content)`, avant toute désérialisation — la règle même du
plafond (`too_large` mesure `len(response.content)`). Une empreinte prise sur
un JSON réencodé dépendrait de l'encodeur, pas de la réponse.

### 2.2 Le corps se garde en `text`, pas en `jsonb` — écart au texte du lot

La documentation de Postgres (§8.14, « JSON Types ») : `jsonb` **ne garde ni
les espaces, ni l'ordre des clés, ni les clés en double**, et **refuse
`\u0000`**. Conséquences :

- l'empreinte de §2.1 ne se **revérifie plus** depuis la ligne : `body::text`
  rend les clés dans l'ordre de `jsonb`, pas dans celui de la réponse. Une
  trace dont l'empreinte ne se recalcule pas ne prouve rien ;
- une réponse valide portant `\u0000` ferait échouer l'écriture. Jamais vu sur
  le panel (0 / 2 037) : risque latent, pas mesuré — il ne pèse pas seul.

`text` garde les octets exacts (`sha256(convert_to(body, 'UTF8'))` en SQL doit
redonner la colonne `sha256`), et se lit en JSON à la demande (`body::jsonb`).
Prix : pas d'index GIN sur le corps — inutile pour un journal lu par
identifiant, chemin et date. Le texte du lot dit « jsonb » : c'est un résumé
(`docs/lots-14-29.md`, en tête) ; l'écart est nommé ici et dans la PR.

### 2.3 Ajout seul, SANS la chaîne de `audit_chain`

Les triggers d'ajout seul du lot 16 (`audit_append_only`, UPDATE, DELETE et
TRUNCATE refusés) s'appliquent tels quels. **Mais la table n'entre pas dans
`CHAINED_TABLES`** : lu dans `app/services/audit_trail.py`, la fonction
`audit_chain_append`

- recopie `row_to_json(NEW)` — donc le corps entier — dans
  `audit_chain.row_json` : **le stockage doublerait** ;
- prend `LOCK TABLE audit_chain IN SHARE ROW EXCLUSIVE MODE` à chaque
  insertion : **chaque appel MCP se sérialiserait** avec les autres et avec les
  écritures du fonds (propositions, comité, dérogations).

La ligne porte sa propre empreinte ; l'ajout seul garantit qu'elle ne bouge
pas. Rendu par `python -m scripts.audit_trail_ddl` comme les autres registres :
**deux triggers de plus** (43 attendus), DDL à passer par Daoudi.

### 2.4 Une écriture qui échoue ne retient pas la réponse

Le journal n'est pas une porte : si l'insertion échoue (base absente, coupure),
la réponse part quand même et l'échec s'écrit au journal applicatif
(`logger.error`, chemin et empreinte) — jamais un `except` muet. Sans
`DATABASE_URL` (tests, poste), aucun journal, et c'est dit une fois au
démarrage. Refuser de répondre faute de journal ferait tomber les 124 outils (compte `list_tools()` du 2026-11-30)
avec la base, pour un registre de lecture.

### 2.5 Ce qu'une ligne porte

`id`, `called_at` (horloge de la base), `path`, `params` (texte JSON, les
paramètres tels qu'envoyés), `http_status`, `bytes`, `sha256`, `body` (`text`,
`NULL` quand la réponse est refusée au-dessus du plafond — on garde alors la
taille et l'empreinte, pas les 200 Ko+ qu'on n'a pas transportés). Un
`tickers_batch` écrit une ligne par symbole : chaque symbole passe par son
propre `relay_get`.

**Hors 23-1** : rendre l'identifiant de l'appel dans la réponse MCP. Ça
changerait le contrat des 124 outils ; c'est le lot 24 (dossier figé) qui en
aura l'usage, il le tranchera.

## 3. Le prix

Table neuve : `create_all` la crée au démarrage, **aucun `ALTER TABLE`**. Les
deux triggers, eux, se passent à la main.

Au rythme mesuré (moyenne 13 610 o par réponse servie) :

| rythme | brut par an | après compression (zlib, borne optimiste) |
|---|---|---|
| jour médian du relevé (37 appels), tous les jours | **184 Mo** | **38 Mo** |
| jour le plus chargé (476 appels), tous les jours | **2,4 Go** | **494 Mo** |

Postgres compresse lui-même (TOAST, `pglz` par défaut) les valeurs au-dessus
d'environ 2 Ko — la médiane en est à 6,5 Ko. `pglz` compresse moins que zlib :
le rapport réel se mesurera en 23-1, `pg_column_size` sur le Postgres 16 de la
CI. **Ajout seul veut dire aucune purge** : effacer exige que Daoudi retire le
trigger. La taille du volume Postgres de Railway n'est pas lisible d'ici.

**Mesuré en 23-1** (CI de `#748`, Postgres 16, 2026-11-30 18:07 UTC,
`tests/test_mcp_call_log_pg.py`), sur deux vraies réponses `ticker_quality`
relues au MCP et un extrait de la taille médiane :

| corps | octets | stocké (`pg_column_size`) | pglz | zlib sur les mêmes octets |
|---|---|---|---|---|
| extrait médian (EOG) | 6 461 | 2 756 | ×2,34 | ×3,10 |
| EOG | 88 435 | 22 328 | ×3,96 | ×7,45 |
| AAPL | 99 829 | 35 052 | ×2,85 | ×6,16 |

`pglz` garde **1,3 à 2,2 fois plus** que zlib : la borne optimiste du tableau
ci-dessus est à relire. Avec le rapport zlib de 23-0 (×4,79) multiplié par
celui observé ici (0,46 à 0,75), le stockage réel se situe vers **50 à 85 Mo
par an** au rythme médian, et **0,7 à 1,1 Go** au pic chaque jour. Ordre de
grandeur, pas une mesure sur le panel entier.

## 4. Ce que 23-1 vérifie

- `sha256(convert_to(body, 'UTF8'))` = `sha256` sur chaque ligne écrite ;
- UPDATE, DELETE, TRUNCATE refusés une fois le DDL passé (Postgres de la CI) ;
- une base absente ou en panne ne change PAS la réponse rendue par
  `relay_get` (les tests de transport existants passent inchangés) ;
- le rapport de compression réel (`pg_column_size`) sur des corps de la taille
  du p50 et du p99.
