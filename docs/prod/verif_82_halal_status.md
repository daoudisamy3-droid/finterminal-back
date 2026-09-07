# Vérification en production — PR #82, statut halal saisi à la main

**Date des sondes** : 2026-09-07, 15:20 → 15:30 UTC.
**Commit attendu** : `d7c2a13` (squash de la PR #82, mergée à 15:10:10 UTC).
**Périmètre** : lecture seule. Aucun POST ni PUT applicatif, aucune écriture en
base. Les sondes base sont exclusivement des `SELECT` et des lectures
d'`information_schema` / `pg_catalog`.

**Deux exceptions au « aucun POST », toutes deux nommées plutôt que
silencieuses** : `tools/list` du serveur MCP et `railway api` sont des LECTURES
que leurs protocoles transportent en POST — JSON-RPC et GraphQL n'ont pas
d'autre verbe. Aucune des deux n'écrit quoi que ce soit. Le point 5 exige
explicitement l'appel `tools/list`, et le point 7 demande de lire l'API avant
de déclarer forfait.

**`/health` n'a pas été utilisé comme détecteur**, conformément à la consigne.
Les trois détecteurs employés sont indépendants : la métadonnée de déploiement
Railway, la table neuve en base, et le compteur d'outils MCP.

---

## Résumé

| # | Point | Résultat |
|---|---|---|
| 1 | Déploiement | ✅ conteneur actif sur `d7c2a133...`, RUNNING depuis 15:10:11.827Z |
| 2 | Table | ✅ `halal_status` créée, 10 colonnes, 0 ligne. **10 tables** en base. `transactions` **26 lignes, inchangée** |
| 3 | Endpoint | ✅ 200 et `never_verified` sur RIO, AIXA, EOG, TMDX. Aucun 404 |
| 4 | État négatif | ❌ **DÉFAUT** — un symbole inexistant rend une réponse **strictement identique** à un symbole connu jamais vérifié |
| 5 | MCP | ✅ **43** outils, `ticker_halal_status`, description servie identique au dépôt octet pour octet |
| 6 | Écriture | ✅ `allow: GET` seul sur le chemin halal. Aucune opération d'écriture halal dans l'OpenAPI servi |
| 7 | Cron | ❌ **DÉFAUT** — `restartPolicyType` vaut **`ON_FAILURE`**, pas `NEVER` comme la doctrine l'exige |

**Défaut supplémentaire trouvé en chemin** (§4bis) : la Phase 0 et le
`CLAUDE.md` affirment qu'`AIXA` occupe une des 17 lignes AIXTRON de l'univers.
Mesuré : `universe.symbol = 'AIXA'` rend **0 ligne**.

---

## 1. DÉPLOIEMENT — le conteneur actif porte `d7c2a13`

**Signal employé** : la métadonnée du déploiement actif du service, lue par
`railway status --json`. C'est le seul signal qui nomme un commit ; l'OpenAPI et
le compteur MCP disent « le nouveau code tourne » sans dire lequel.

Les cinq services du projet `imaginative-connection`, environnement
`production`, et le commit de leur déploiement actif :

```
SERVICES du projet :
   finterminal-front   07468cf9-0db9-471a-96a1-3f51fdbc2e5b
   finterminal-back    0748b3f2-30de-4d66-94de-be4d00f5a043
   Redis               41f0d08e-b311-47e0-baa2-e041f306f394
   Postgres            7c7a4919-a27c-4d2b-b970-4ed6e764879f
   soothing-beauty     f4c98616-e2cf-4d74-971d-68d7c6eb43ae

finterminal-front    createdAt=2026-09-07T13:02:57.495Z  status=['RUNNING']
                     commit=e78c381ae6191e23bcbeb2d1f61d762e293b3991
                     msg=['fix(risk): the volatility a euro holder actually lives (#46)']
finterminal-back     createdAt=2026-09-07T15:10:11.827Z  status=['RUNNING']
                     commit=d7c2a1336fb8a6bcf748118ffc02c6f79688f05f
                     msg=['feat(halal): a manually entered halal status, with its date and its expiry (#82)']
soothing-beauty      createdAt=2026-09-07T15:10:11.827Z  status=['CREATED']
                     commit=d7c2a1336fb8a6bcf748118ffc02c6f79688f05f
                     msg=['feat(halal): a manually entered halal status, with its date and its expiry (#82)']
Redis                createdAt=2026-09-05T12:59:51.635Z  status=['RUNNING']
Postgres             createdAt=2026-08-23T08:04:43.780Z  status=['RUNNING']
```

`d7c2a1336fb8a6bcf748118ffc02c6f79688f05f` est bien le commit de `main`. Le
déploiement est daté **1,8 seconde** après le merge (15:10:10 → 15:10:11.827).

**Deux corroborations indépendantes**, qui ne nomment pas le commit mais
prouvent que c'est le nouveau code qui répond :

```
GET /openapi.json                          HTTP 200  0.263929s  71451 octets
  chemins totaux : 50
  /api/v1/ticker/{symbol}/halal -> ['GET']
```

Ce chemin n'existe dans aucun commit antérieur à `d7c2a13`. Et le compteur MCP
est passé de 42 à 43 (§5).

**Le front n'a PAS été redéployé** — il reste sur `e78c381` de 13:02, ce qui est
attendu : la PR #82 ne touche pas le dépôt front.

---

## 2. TABLE — `halal_status` créée, les neuf autres intactes

### 2.1 Existence et colonnes réelles

```
to_regclass('public.halal_status') is not null -> True

#  colonne           type                        null?   defaut
1  symbol            character varying           NO      -
2  verdict           character varying           NO      -
3  verified_source   text                        NO      -
4  verified_at       date                        NO      -
5  valid_for_days    integer                     NO      -
6  isin              character varying           YES     -
7  company           character varying           YES     -
8  notes             text                        YES     -
9  created_at        timestamp with time zone    NO      -
10 updated_at        timestamp with time zone    NO      -

colonnes : 10
```

Les cinq `NOT NULL` du modèle sont bien en base — `verdict` compris, qui est la
contrainte de schéma sur laquelle repose l'impossibilité de confondre « aucune
ligne » et « verdict nul ».

**`column_default` est vide sur `valid_for_days`, `created_at` et
`updated_at`**, et ce n'est pas une anomalie : ces défauts sont déclarés côté
SQLAlchemy (`default=`, `onupdate=`), pas en `DEFAULT` SQL. Conséquence à
connaître : **un `INSERT` fait à la main en SQL pur devrait fournir ces trois
colonnes explicitement**, sinon il échouerait sur les `NOT NULL`. Le chemin
prévu, `scripts/set_halal_status.py`, passe par l'ORM et les remplit.

Contraintes et index réels :

```
halal_status_pkey                     : PRIMARY KEY (symbol)
halal_status_symbol_not_null          : NOT NULL symbol
halal_status_verdict_not_null         : NOT NULL verdict
halal_status_verified_source_not_null : NOT NULL verified_source
halal_status_verified_at_not_null     : NOT NULL verified_at
halal_status_valid_for_days_not_null  : NOT NULL valid_for_days
halal_status_created_at_not_null      : NOT NULL created_at
halal_status_updated_at_not_null      : NOT NULL updated_at
halal_status_pkey        : CREATE UNIQUE INDEX ... USING btree (symbol)
ix_halal_status_verdict  : CREATE INDEX ... USING btree (verdict)
```

**Aucune contrainte `CHECK` sur `verdict`.** L'énumération à trois valeurs est
tenue par Python (`validate_entry`), pas par Postgres. C'est cohérent avec la
décision « écriture par script seul » — mais il faut le savoir : un `UPDATE`
manuel en SQL pur pourrait y écrire `COMPLAINT`. Ce n'est pas un défaut de cette
PR, c'est le prix assumé de ne pas figer l'énumération en base ; je le note
parce qu'il n'est écrit nulle part.

### 2.2 Toutes les tables, et leur compte

`SELECT COUNT(*)` seul sur chaque table, aucune `LIMIT`, aucune troncature
entre la mesure et sa lecture :

```
table                           lignes
analyst_estimates_capture       69
analyst_estimates_snapshot      134
financial_metrics               6985
halal_status                    0
oauth_authorization_codes       0
oauth_tokens                    3
portfolio_settings              1
thirteenf_breadth               14812
transactions                    26
universe                        112671

NOMBRE DE TABLES : 10
```

**9 tables avant, 10 après.** `halal_status` est la seule nouvelle, et elle est
**vide** — aucune saisie n'a encore eu lieu, ce qui est l'attendu.

Schémas présents : `public`, `universe_test`. Le second est le résidu de la
suite de tests d'univers déjà documenté dans le `CLAUDE.md` ; il est antérieur à
cette PR et n'est pas touché ici.

### 2.3 `transactions` intacte

```
SELECT COUNT(*) FROM transactions -> 26
  min_id = 1
  max_id = 27
  min_d  = 2026-03-03
  max_d  = 2026-08-16
  min_c  = 2026-05-28 15:49:19.511421+00:00
  max_c  = 2026-08-22 12:17:54.749010+00:00
  par type : BUY=13, DEPOSIT=5, DIVIDEND=4, SELL=4
```

**26 lignes**, le chiffre du bloc C (`CLAUDE.md`, « remesure sur 26
transactions »). L'écart entre `max_id = 27` et 26 lignes est antérieur — une
ligne supprimée à un moment donné — et n'a rien à voir avec ce déploiement :
`max(created_at)` est du **2026-08-22**, soit seize jours avant. Aucune écriture
n'a eu lieu depuis, et certainement pas au boot de ce jour.

Nombre de colonnes par table, pour établir qu'aucun schéma préexistant n'a bougé :

```
analyst_estimates_capture       9 colonnes
analyst_estimates_snapshot      42 colonnes
financial_metrics               20 colonnes
halal_status                    10 colonnes   <- la neuve
oauth_authorization_codes       10 colonnes
oauth_tokens                    7 colonnes
portfolio_settings              4 colonnes
thirteenf_breadth               11 colonnes
transactions                    16 colonnes
universe                        12 colonnes
```

`transactions` a ses 16 colonnes, `analyst_estimates_snapshot` ses 42
(`estimates_snapshot_phase0.md` §…, « 42 colonnes »). Conforme à ce que le
modèle déclare, et au comportement annoncé : `create_all` n'a émis qu'un
`CREATE TABLE` pour la table manquante, et aucun `ALTER` nulle part.

`oauth_authorization_codes` est à 0 ligne : elle est dans
`_RECREATED_WHEN_EMPTY` et a donc pu être recréée au boot. C'est le
comportement documenté et sans conséquence (des codes qui expirent en 5
minutes). `oauth_tokens` porte 3 lignes et n'a donc **pas** été recréée — la
garde sur le comptage a joué.

---

## 3. ENDPOINT — les quatre positions ouvertes

`GET /api/v1/ticker/{symbol}/halal`, corps entiers, non tronqués :

```
### GET /api/v1/ticker/RIO/halal
HTTP 200  0.205538s  292 octets
{"source":"manual_entry","data":{"symbol":"RIO","state":"never_verified","verdict":null,"verified_source":null,"verified_at":null,"valid_for_days":null,"expires_at":null,"age_days":null,"expired_since_days":null,"isin":null,"company":null,"notes":null},"symbol":"RIO","family":"halal_status"}

### GET /api/v1/ticker/AIXA/halal
HTTP 200  0.154110s  294 octets
{"source":"manual_entry","data":{"symbol":"AIXA","state":"never_verified","verdict":null,"verified_source":null,"verified_at":null,"valid_for_days":null,"expires_at":null,"age_days":null,"expired_since_days":null,"isin":null,"company":null,"notes":null},"symbol":"AIXA","family":"halal_status"}

### GET /api/v1/ticker/EOG/halal
HTTP 200  0.135891s  292 octets
{"source":"manual_entry","data":{"symbol":"EOG","state":"never_verified","verdict":null,"verified_source":null,"verified_at":null,"valid_for_days":null,"expires_at":null,"age_days":null,"expired_since_days":null,"isin":null,"company":null,"notes":null},"symbol":"EOG","family":"halal_status"}

### GET /api/v1/ticker/TMDX/halal
HTTP 200  0.110590s  294 octets
{"source":"manual_entry","data":{"symbol":"TMDX","state":"never_verified","verdict":null,"verified_source":null,"verified_at":null,"valid_for_days":null,"expires_at":null,"age_days":null,"expired_since_days":null,"isin":null,"company":null,"notes":null},"symbol":"TMDX","family":"halal_status"}
```

Les quatre attendus sont tenus :

- **200, jamais 404**, sur les quatre ;
- `state: "never_verified"` sur les quatre, aucune saisie n'ayant eu lieu ;
- `verdict: null`, et c'est bien le seul état où il l'est ;
- `source: "manual_entry"` — pas un nom de fournisseur ;
- l'enveloppe `{source, data, symbol, family}` est celle du dépôt ;
- latence 0,11 à 0,21 s, une lecture Postgres sans appel sortant.

---

## 4. ÉTAT NÉGATIF — **défaut confirmé**

`ZZZZ` n'existe nulle part : `SELECT COUNT(*) FROM universe WHERE symbol='ZZZZ'`
rend **0**, et `/peers` le refuse franchement.

```
### GET /api/v1/ticker/ZZZZ/halal
HTTP 200  0.204369s  294 octets
{"source":"manual_entry","data":{"symbol":"ZZZZ","state":"never_verified","verdict":null,"verified_source":null,"verified_at":null,"valid_for_days":null,"expires_at":null,"age_days":null,"expired_since_days":null,"isin":null,"company":null,"notes":null},"symbol":"ZZZZ","family":"halal_status"}
```

Le contrôle qui tranche, sur le même symbole, avec un endpoint qui sait le faire :

```
GET /api/v1/ticker/ZZZZ/peers   HTTP 404
{"error":"data_unavailable","detail":"Symbole ZZZZ absent de l'univers FinanceDatabase (source financedatabase)","symbol":"ZZZZ"}

GET /api/v1/ticker/RIO/peers    HTTP 200
```

### Le défaut, nommé

**Les deux réponses sont indiscernables.** Mis à côté, `RIO` (position réelle,
jamais vérifiée) et `ZZZZ` (symbole qui n'existe pas) rendent le **même corps**
au symbole près : même `state`, même `verdict: null`, même `source`, même
famille, et 292 contre 294 octets — l'écart est la longueur du symbole, rien
d'autre.

Un consommateur ne peut donc pas distinguer :

- « ce titre existe, tu ne l'as jamais vérifié » — une **tâche à faire** ;
- « ce symbole n'existe pas » — une **faute de frappe**.

C'est exactement la classe de confusion que le reste du chantier a passé son
temps à fermer. La doctrine du dépôt sépare déjà trois causes de 404 par trois
étiquettes machine distinctes (`out_of_coverage`, `data_unavailable`, 404 nu) ;
ici les deux causes retombent sur une seule réponse.

**Ce n'est pas une régression, c'est un angle mort de conception**, et la
Phase 0 ne l'avait pas vu : son §4.3 justifie longuement le « 200 et jamais
404 » — argument qui reste juste pour un symbole connu — sans traiter le cas du
symbole inconnu. La correction n'est pas de rendre un 404 (ce serait rouvrir la
confusion inverse), mais d'ajouter au payload un champ qui dit si le symbole est
connu du dépôt. Deux sources possibles pour ce champ, et aucune n'est gratuite
(cf. §4bis).

**Hors périmètre de cette vérification** : je ne corrige rien ici, je le
signale.

### 4bis. Défaut de documentation trouvé en chemin — `AIXA` n'est PAS dans l'univers

En cherchant sur quoi fonder la distinction du §4, j'ai mesuré :

```
universe.symbol = 'ZZZZ'    -> 0 ligne(s)
universe.symbol = 'AIXA'    -> 0 ligne(s)      <-- 
universe.symbol = 'AIXA.DE' -> 1 ligne(s)
universe.symbol = 'RIO'     -> 1 ligne(s)
universe.symbol = 'EOG'     -> 1 ligne(s)
universe.symbol = 'TMDX'    -> 1 ligne(s)
universe.name ILIKE '%AIXTRON%' -> 19 lignes
```

`docs/phase0/halal_status_manuel.md` §3.4 et le `CLAUDE.md` affirment tous deux
qu'« AIXTRON occupe 17 lignes de l'univers, et une saisie sur `AIXA` en laisse
16 en jamais vérifié ». **Les deux moitiés sont fausses** : AIXTRON occupe 19
lignes aujourd'hui, et surtout `AIXA` n'en est aucune — c'est un symbole de
**portefeuille pur**, présent dans `transactions.ticker` et absent d'`universe`.

L'Annexe B de la Phase 0 avait explicitement porté cette affirmation au passif :
elle s'appuyait sur un commentaire de code (`app/routes/portfolio.py:73`,
« Tickers réels de l'univers : `AIXA`, … ») faute de pouvoir la mesurer, et
disait « à vérifier au moment de la PR ». C'est fait, et le commentaire de code
est faux.

**Ce que ça change, et ce que ça ne change pas.** La décision de clé n'est pas
remise en cause — elle est même renforcée : `AIXA` ne pouvant pas être clefé sur
`universe`, la seule clé qui couvre les quatre positions est bien la forme
portefeuille. En revanche :

- l'espace de clés de `halal_status` est `transactions.ticker`, qui n'est **pas
  un sous-ensemble** d'`universe.symbol` — ce n'est écrit nulle part ;
- **cela renchérit le §4** : un contrôle d'existence fondé sur le seul
  `universe` classerait `AIXA`, une position réelle, comme « symbole inconnu ».
  La distinction juste demanderait `universe ∪ transactions`.

---

## 5. MCP — 43 outils exposés en production

Appel `tools/list` sur `POST /mcp`, en-tête `X-FinTerminal-Key`, réponse
`HTTP 200`, **40 901 octets** :

```
TOTAL OUTILS EXPOSES EN PROD : 43
  uniques                    : 43
  ticker_*                   : 24
  autres (data + health)     : 19

outils dont le nom porte un verbe d'écriture : AUCUN
   (verbes cherchés : create, update, delete, import, post, put, remove, set, write)

halal dans la liste : ['ticker_halal_status']
```

Le décompte demandé était 43. **Précision sur le contexte de la consigne** : le
« 18 data + 24 ticker » de l'énoncé ne tombe pas juste sur l'état d'avant. Avant
#82 la prod servait 42 outils = **18 data + 23 ticker + 1 health**. Après #82 :
**18 data + 24 ticker + 1 health = 43**. Les 19 non-`ticker_` ci-dessus sont
donc les 18 data plus `health`.

Les 43 noms, dans l'ordre servi :

```
health                        ticker_profile                ticker_quote                  ticker_ratios
ticker_volatility             ticker_fundamentals           ticker_fundamentals_long      ticker_dividends_splits
ticker_analyst_estimates      ticker_recommendations        ticker_analyst_grades         ticker_price_target
ticker_earnings_surprises     ticker_earnings_calendar      ticker_insiders               ticker_holders
ticker_ownership_filings      ticker_governance             ticker_short_interest         ticker_news
ticker_ohlcv                  ticker_filings                ticker_filings_search         ticker_peers
ticker_halal_status           portfolio_transactions        portfolio_summary             portfolio_history
portfolio_benchmark           portfolio_risk                portfolio_dca                 portfolio_fx_eurusd
portfolio_macro_context       macro_us_dashboard            macro_us_series               macro_eu_dashboard
macro_eu_series               markets_indices               markets_forex                 markets_commodities
markets_ipo_calendar          screener_options              screener
```

**Nom exact du nouvel outil : `ticker_halal_status`.** Son schéma d'entrée :

```json
{"properties": {"symbol": {"title": "Symbol", "type": "string"}},
 "required": ["symbol"], "title": "ticker_halal_statusArguments", "type": "object"}
```

### La description est bien celle écrite à la main

```
description prod == description du dépôt (octet pour octet) : True
longueur prod : 2255 | longueur dépôt : 2255
```

Ce n'est donc pas une description dérivée de l'OpenAPI (le `summary` FastAPI de
la route ferait quelques dizaines d'octets), et elle n'a pas dérivé entre le
dépôt et le conteneur.

Les phrases-garanties, cherchées dans la description **telle que la prod la
sert** :

```
'NE SAIT QUE LIRE'          -> True
"aucun outil d'écriture"    -> True
'SAISIE MANUELLE'           -> True
'PAS une source de marché'  -> True
'never_verified'            -> True
'verified'                  -> True
'expired'                   -> True
'CONSERVÉ'                  -> True
'jamais 404'                -> True
'manual_entry'              -> True
```

Les deux premières phrases servies, verbatim :

> Statut de conformité halal — SAISIE MANUELLE, PAS une source de marché.
>
> CET OUTIL NE SAIT QUE LIRE, et il n'existe aucun outil d'écriture pour cette
> donnée, ni ici ni ailleurs dans ce serveur MCP.

L'outil dit donc bien qu'il ne sait pas écrire, et les trois états y sont nommés
avec leur sens.

---

## 6. ABSENCE D'ÉCRITURE — `GET` seul

**Preuve la plus directe, et non mutante** : une requête `HEAD` sur le chemin
fait répondre le routeur lui-même avec l'en-tête `allow`.

```
HEAD /api/v1/ticker/RIO/halal
HTTP/1.1 405 Method Not Allowed
allow: GET
```

`allow: GET` est la liste que Starlette construit depuis les méthodes réellement
enregistrées sur la route. C'est **GET seul** — `HEAD` lui-même n'est pas
accepté, ce qui est le comportement normal de FastAPI (il n'ajoute pas de
handler `HEAD` implicite).

**Corroboration par l'OpenAPI servi par le conteneur actif** :

```
/api/v1/ticker/{symbol}/halal -> méthodes déclarées : ['GET']
operationId : get_halal_status_api_v1_ticker__symbol__halal_get

TOUTES les opérations d'écriture de l'API en prod :
   DELETE  /api/v1/portfolio/transactions/{tx_id}
   POST    /api/v1/portfolio/import
   POST    /api/v1/portfolio/transactions
   POST    /api/v1/portfolio/transactions/bulk
   PUT     /api/v1/portfolio/dca/target
   PUT     /api/v1/portfolio/transactions/{tx_id}

dont sur un chemin halal : AUCUNE
```

Les six opérations d'écriture de l'API sont exactement celles qui préexistaient
à #82. Aucune n'a été ajoutée.

**Je n'ai volontairement PAS envoyé de `POST` ni de `PUT` de sondage sur ce
chemin**, alors que ç'aurait été la démonstration la plus frappante. La consigne
les interdit, et l'en-tête `allow` du routeur répond à la même question sans
émettre la requête qu'on cherche à prouver impossible.

### Observation mineure, pas un défaut

Le préflight CORS annonce plus large que la route :

```
OPTIONS /api/v1/ticker/RIO/halal   HTTP 200
access-control-allow-methods: GET, POST, PUT, DELETE, OPTIONS
```

C'est la configuration globale de `CORSMiddleware`, pas une propriété de la
route : le navigateur est autorisé à *tenter* un PUT, et le routeur le
refuserait en 405. Aucune écriture n'est possible. Je le note parce qu'un
lecteur qui sonderait le chemin par un préflight en conclurait le contraire —
la bonne sonde est `allow`, pas `access-control-allow-methods`.

---

## 7. CRON `soothing-beauty` — **la Restart Policy n'est PAS `NEVER`**

Le réglage **est** lisible par l'API publique Railway (`railway api`, requête
GraphQL en lecture). Je n'ai donc pas eu à m'en remettre à une vérification
d'écran, et voici la valeur réelle :

```
query { serviceInstance(serviceId: "f4c98616-...", environmentId: "6228e00f-...") {
  serviceName cronSchedule nextCronRunAt restartPolicyType restartPolicyMaxRetries
  startCommand numReplicas } }

{
  "data": {
    "serviceInstance": {
      "cronSchedule": "0 22 * * *",
      "nextCronRunAt": "2026-09-07T22:00:00.000Z",
      "numReplicas": null,
      "restartPolicyMaxRetries": 10,
      "restartPolicyType": "ON_FAILURE",
      "serviceName": "soothing-beauty",
      "startCommand": "python -m scripts.snapshot_estimates"
    }
  }
}
```

**`restartPolicyType` vaut `ON_FAILURE`, avec 10 tentatives.** La doctrine
écrite exige `NEVER` : `docs/phase0/estimates_snapshot_phase0.md:1491` liste les
réglages attendus, dont `Restart Policy    NEVER`, et sa ligne 1494 dit
« **`Restart Policy: NEVER` n'est pas un détail — c'est le piège.** »

Le cron schedule (`0 22 * * *`), la commande et la prochaine exécution
(2026-09-07T22:00:00Z) sont, eux, conformes.

### Ce que ça change réellement — ni plus, ni moins

Le piège décrit au §10.3 de la Phase 0 était : *un job qui se termine en code 0
relu comme un crash et relancé en boucle*. Ce piège-là est celui de la politique
`ALWAYS`. **`ON_FAILURE` ne relance pas sur une sortie 0**, donc une exécution
réussie ne boucle pas.

Le risque qui reste est réel et différent : **une exécution en ÉCHEC est
retentée jusqu'à 10 fois.** `scripts/snapshot_estimates` sort en code non nul
sur échec, et son budget FMP est de 250 appels par mois pour 12 par nuit. Dix
relances d'une nuit qui échoue tard dans son parcours consomment jusqu'à dix
fois les appels de cette nuit-là. Le job est idempotent, donc **la base ne serait
pas corrompue** — c'est le budget, pas les données, qui est exposé.

### Deux choses que je ne peux PAS établir, et que je ne suppose pas

1. **Si ce redéploiement a changé le réglage.** L'API Railway sert l'état
   *courant*, pas l'historique des réglages. Je ne peux donc pas dire si
   `ON_FAILURE` date de 15:10 ou d'avant.
2. **Si `NEVER` a jamais été posé dans cet environnement.** La preuve invoquée
   au §12 de la Phase 0 — « un seul agrégat de 14,6 s, dans une seule minute »
   — établit qu'**il n'y a pas eu de boucle cette nuit-là**, ce qui est
   compatible avec `NEVER` **comme avec `ON_FAILURE` sur un run réussi**. Elle
   ne distingue donc pas les deux. Le §12 concluait « `Restart Policy: NEVER`
   l'a évité » ; la mesure ne portait pas cette conclusion.

Indice de contexte, sans valeur de preuve : `finterminal-back`, le service web,
est lui aussi à `ON_FAILURE` / 10 tentatives — ce qui y est le réglage juste et
vraisemblablement le défaut de la plateforme. Un cron ramené au défaut
ressemblerait à ça.

### Ce qu'il reste à faire, et par qui

**C'est une action d'écran pour le product owner**, hors de mon périmètre
(modifier ce réglage serait une écriture) : service `soothing-beauty` →
Settings → Deploy → Restart Policy → `Never`. La prochaine exécution est prévue
ce soir à 22:00 UTC ; le réglage vaut d'être corrigé avant.

---

## Annexe — sondes employées, et ce qu'elles ont écrit

| sonde | nature | écrit ? |
|---|---|---|
| `railway status --json`, `railway api` (query) | lecture GraphQL | non |
| `GET /openapi.json` | HTTP GET | non |
| `GET /api/v1/ticker/{4 symboles + ZZZZ + AIXA.DE}/halal` | HTTP GET | non |
| `GET /api/v1/ticker/{ZZZZ,RIO}/peers` | HTTP GET | non |
| `HEAD`, `OPTIONS` sur le chemin halal | HTTP | non |
| `POST /mcp` `tools/list` | JSON-RPC, lecture | non |
| `SELECT` sur `information_schema`, `pg_catalog`, et `COUNT(*)` par table | SQL lecture | non |

Aucun `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `ALTER` ni `DROP` n'a été émis.
Aucun `POST` ni `PUT` applicatif. `halal_status` est restée à 0 ligne pendant
toute la vérification.

Sorties brutes conservées hors dépôt, dans le répertoire de travail de la
session : `openapi.json`, `halal_get.txt`, `mcp_tools.txt`, `halal_tool.txt`,
`methods.txt`, `db_out.txt`, `rw_status.json`, `cron.json`.
