# Les lignes que l'amont ne publie plus — décision

> `CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
> la décision.** La règle exécutable vit dans `scripts/refresh_universe.py`
> (écriture), `app/models/universe.py` (la clause dérivée) et
> `app/routes/health.py` (le bloc servi) ; les gardes dans
> `tests/test_universe_withdrawn.py`.

**Date** : 2026-10-10. **Branche** : `feat/universe-withdrawn-upstream`.
**Base** : `main` à `0752c6d`.
**Périmètre** : `app/db/models.py`, `app/models/universe.py`,
`app/routes/health.py`, `app/routes/screener.py`, `app/mcp_tools_data.py`,
`app/services/b3_universe.py`, `app/services/scheduled_refresh.py`,
`scripts/refresh_universe.py`, `scripts/refresh_b3_universe.py`, les tests et
les documents.
**Un `ALTER TABLE` est REQUIS, il est rendu en §2, et il n'a PAS été lancé.**
Aucune écriture en base, aucune ingestion lancée par ce lot.

---

## 1. Le fait mesuré

`refresh_universe` upserte (`ON CONFLICT (symbol) DO UPDATE`) et **n'efface
jamais rien**. Une ligne que l'amont retire n'est donc pas upsertée : elle garde
sa `snapshot_date`, et comme sa `snapshot_date_source` reste `github_commit`
elle **n'est pas « abandonnée »** au sens d'`abandoned_slice_clause`. Elle tient
donc le `min(snapshot_date)` servi par `/health` **indéfiniment**, et aucun
rafraîchissement futur ne la redatera.

`docs/universe-freshness.md` §4.2 l'avait prédit mot pour mot — « une ligne
retirée par l'amont reste chez nous du côté entretenu : elle rougira le voyant
de péremption sans recours, par la porte que le partage *en retard / abandonné*
vient justement de fermer. Nommé, non traité. »

### 1.1 L'arithmétique, et le recoupement qui en fait une preuve

Une ingestion `refresh_universe --force` a été lancée en production le
2026-10-10 avec l'accord du product owner (code 0, 117 s, journalisée dans
`scheduler_runs`). Elle a écrit **122 786 lignes** — 14 279 insérées + 108 507
mises à jour, et **1 rejetée** (`EMBR3.SA`, premier tir réel de la quarantaine
de back #140).

| mesure | valeur |
|---|---|
| `count(*)` de `universe` | **127 143** |
| lignes de provenance `financedatabase` | **127 015** |
| lignes de provenance `b3_listed` | **128** |
| lignes écrites par le run du 2026-10-10 | **122 786** |
| **lignes que le run n'a PAS touchées** | **4 229** |

4 229 = 2 785 (2026-08-02) + 263 (2026-08-07) + 1 177 (2026-09-13) + 4
(2026-06-02).

L'arithmétique seule ne prouve pas l'absence : une ligne pourrait n'avoir pas
bougé pour une autre raison. **Le recoupement qui tranche, et il est entièrement
interne** : sur les **62 places** qui portent ces 4 229 lignes, **60 portent
AUSSI des lignes datées de la fenêtre du run** — `NMS` 1 121 vieilles contre
5 967 fraîches, `VIE` 459 contre 906, `LSE` 224 contre 3 774. Leur fichier amont
a donc bien été lu et réécrit ; ces symboles n'y étaient plus. Les 2 places
restantes (`OBB`, `NAE`, une ligne chacune) sont les lignes de test de l'amont,
déjà nommées par `abandoned_slices`.

Un croisement externe le confirme : les 88 CSV amont (110 Mo,
FinanceDatabase `database/equities`) portent **122 787 symboles**, et **4 229
lignes de `universe` ne figurent dans aucun d'eux**.

### 1.2 Le chantier initialement envisagé portait sur un ENSEMBLE VIDE

La piste « une tranche entretenue mais GELÉE par l'amont » n'existe plus :
l'amont est passé en publication **quotidienne le 2026-10-04**, donc **zéro
fichier sur 88** est dans ce cas (âge amont maximal mesuré : **4 jours**). La
troisième catégorie qui manque n'est pas « gelée », c'est **« RETIRÉE DE
L'AMONT »**.

### 1.3 La difficulté de conception, et c'est elle qui fait de ce lot une décision

L'abandon d'un **FICHIER** se lit à la LECTURE : `snapshot_date_source` le
porte. Le retrait d'une **LIGNE** ne s'observe qu'à l'**INGESTION** — c'est une
absence dans les données amont, et à la lecture il n'en reste **aucune trace**.
Il faut donc que `refresh_universe` **écrive ce qu'il n'a pas vu**.

---

## 2. A1 — une COLONNE dédiée, et le DDL qui va avec

`universe.upstream_confirmed_at`, **date, NULLABLE, sans aucun défaut**. Elle
porte un fait POSITIF et mesuré : *la date de la dernière ingestion qui a
réellement trouvé ce symbole dans les données amont*.

### 2.1 Le DDL exact, à passer À LA MAIN, une fois

```sql
ALTER TABLE universe
  ADD COLUMN upstream_confirmed_at date;
CREATE INDEX ix_universe_upstream_confirmed_at
  ON universe (upstream_confirmed_at);
```

`scripts/refresh_universe.py` **REFUSE d'écrire** tant que la colonne manque et
rend ce texte dans son message d'erreur (`REQUIRED_COLUMNS`, `REQUIRED_DDL`,
`check_columns`), sur le modèle de `scripts/refresh_b3_universe.py` qui a déjà
servi deux fois. `create_all` n'émet que du `CREATE` conditionnel : il
n'ajouterait **jamais** la colonne, et le défaut ne se verrait qu'à l'`INSERT`,
en production, au milieu d'un lot de 1 000 lignes.

### 2.2 Pourquoi AUCUN défaut, contrairement à `provenance`

`provenance` est arrivée en `NOT NULL DEFAULT 'financedatabase'`, et c'est le
défaut serveur qui a porté la migration : toutes les lignes existantes ont reçu
une valeur **juste**. Ici **il n'existe aucune valeur juste** : personne n'a
observé l'amont pour ces 127 015 lignes, et un défaut daterait une observation
qui n'a pas eu lieu. **`null` n'est JAMAIS `0` et n'est jamais un verdict.**

Deux populations resteront `null`, et elles sont NOMMÉES :

1. **les lignes écrites avant l'existence de la colonne** — toutes, au premier
   jour ;
2. **les 128 lignes `provenance='b3_listed'`**, que FinanceDatabase ne porte pas
   du tout. `refresh_b3_universe` est un autre ingesteur : il écrit désormais la
   colonne **explicitement à `null`** (`app/services/b3_universe.build_row`),
   parce qu'un test du dépôt compare déjà les clés produites à celles de la
   table, « sans quoi une colonne oubliée sortirait à sa valeur par défaut sans
   que personne l'ait décidé ». **Il ne mesure rien en amont et ne le prétend
   pas.**

### 2.3 Pourquoi une colonne et pas une valeur de `snapshot_date_source`

Le dépôt a déjà tranché deux fois que ces questions ne se mélangent pas.
`snapshot_date_source` répond à « **comment** connaît-on la DATE » — et
réutiliser `ingestion_run` aurait menti, cette valeur signifiant « l'API GitHub
était indisponible », un incident. `provenance` répond à « **qui** a fourni la
ligne ». « Cette ligne est-elle **encore publiée** en amont » est un
**troisième fait**, et par la règle du dépôt il mérite son propre champ.

### 2.4 Et surtout : ce n'est PAS `snapshot_date`

`snapshot_date` date le **FICHIER amont** ; `upstream_confirmed_at` date **notre
OBSERVATION**. Aujourd'hui les deux se recoupent **par accident** : l'amont
publiant quotidiennement, tout fichier encore présent porte un commit récent et
toutes ses lignes reçoivent une date récente, donc « vieille `snapshot_date` »
équivaut à « absente de l'amont ». **Le jour où l'amont ralentit, la coïncidence
tombe** — une ligne parfaitement présente portera de nouveau une vieille
`snapshot_date`, et un verdict bâti sur elle accuserait à tort. C'est la raison
de fond pour laquelle la colonne est nécessaire et pas seulement commode.

### 2.5 L'index : MESURÉ, et c'est pour ça qu'il est demandé

`EXPLAIN (ANALYZE)` sur la production du 2026-10-10, sur la forme exacte des
deux lectures du bloc (table de 180 Mo de tas, 209 Mo au total) :

| lecture | plan sans index | coût serveur |
|---|---|---|
| `max(...)` filtré par provenance | Seq Scan, 127 015 lignes | **93,3 ms** |
| les groupes sous la référence (4 229 lignes sur 127 143) | Seq Scan + HashAggregate | **67,5 ms** |
| **les trois requêtes `universe` que `/health` sert DÉJÀ** | Seq Scan | **110,4 ms** |

Sans index, le bloc ajouterait donc **+146 %** à ce que `universe` coûte déjà à
`/health` — un endpoint que Railway interroge en boucle et qui est exempté de la
clé partagée. Avec un index btree, `max()` devient un parcours ordonné et le
filtre `< référence` sélectionne **3,3 %** de la table, sous le seuil où
Postgres préfère un index.

**Un index sur la seule colonne, et pas un composite `(provenance,
upstream_confirmed_at)`** : `ix_universe_provenance` existe déjà et le
planificateur l'**ignore à raison** (`provenance = 'financedatabase'` matche
99,9 % des lignes, mesuré : 127 015 sur 127 143). La colonne discriminante est
donc `upstream_confirmed_at` seule. Un composite serait peut-être meilleur ; je
ne peux pas le mesurer sans le créer, et je ne lance aucun DDL.

### 2.6 La limite connue, et elle est VIDE aujourd'hui

Un symbole présent en amont mais **REFUSÉ** par `QUARANTINED_SYMBOLS` n'est pas
upserté, donc pas confirmé, donc compté comme retiré. Mesuré le 2026-10-10 :
**aucune ligne dans ce cas** — `EMBR3.SA`, seul symbole en quarantaine, n'a
**aucune ligne** dans `universe` (la quarantaine a précédé toute insertion).
Le cas ne mordrait que sur un symbole **déjà présent** qu'on mettrait en
quarantaine ensuite. Nommé, non traité : le fermer demanderait d'écrire la
confirmation sur des lignes qu'on refuse par ailleurs, ou de déplacer le
registre de quarantaine de `scripts/` vers `app/`.

Les **doublons**, eux, ne posent aucun problème : `build_rows` garde la première
occurrence, donc le symbole est confirmé.

---

## 3. A2 — le verdict est DÉRIVÉ à la lecture, jamais stocké

`app/models/universe.withdrawn_from_upstream_clause(reference)`. Exactement
comme `abandoned_slice_clause(today)` et comme la péremption de `halal_status`,
et pour la même raison : **un booléen écrit en base serait faux dès le
lendemain** — une ligne peut REVENIR. Mesuré : `BTS`, `OEM` et `OQX` ont porté
**126 jours de silence** puis sont revenues le **2026-10-06**.

La référence est `max(upstream_confirmed_at)` **sur la provenance amont**
(`upstream_reference_select`). Le filtrage par provenance n'est pas une
précaution : c'est la leçon exacte que `_FRESHNESS_FILTERS` et
`_SNAPSHOT_FILTERS` portent déjà pour `universe`.

### 3.1 L'arbitrage A2 du brief a été REFUTÉ sur un point, et par la mesure

Le brief écrivait : « une ligne est retirée si son `upstream_confirmed_at` est
**strictement antérieur** au plus récent observé », et A1 ajoutait « NULL =
jamais mesuré, **pas** retirée ».

**Pris ensemble, ces deux règles font que le bloc ne nommerait JAMAIS les 4 229
lignes de ce chantier.** Elles ne seront jamais upsertées — elles ne sont plus en
amont — donc leur `upstream_confirmed_at` restera `null` **pour toujours**, donc
l'inégalité stricte ne les atteindra jamais. Le lot livrerait un bloc vide sur
l'ensemble même qu'il existe pour mesurer.

La clause retenue est donc `upstream_confirmed_at IS NULL **OR** < référence`,
et ce n'est pas une entorse à « `null` = jamais mesuré » parce que **les deux ne
se contredisent pas ici**, et c'est mesurable : `build_rows` bâtit une ligne pour
**chaque enregistrement de chaque fichier amont**, quelle que soit la date de
commit du fichier. Donc après une ingestion aboutie, **tout** symbole présent en
amont porte la date du run. Recoupement : le run du 2026-10-10 a écrit
**122 786** lignes (journalisées) pour **127 015** lignes de la provenance.

Deux garde-fous conservent malgré tout la distinction :

- **tant qu'aucune confirmation n'existe sur le périmètre, il n'y a AUCUN
  verdict** : `reference_date: null`, tous les dérivés à `null`, et
  `unavailable_reason: "never_measured"`. C'est l'état de la production entre
  l'`ALTER TABLE` et le premier `refresh_universe`, et servir « 0 ligne
  retirée » y serait un faux vert sur la mesure même que le bloc produit ;
- **`rows_never_confirmed` est servi à côté de `rows`** : « jamais confirmée »
  et « confirmée puis perdue » sont deux histoires d'observation, et seule la
  seconde a été VUE disparaître. Les fondre enverrait chercher la panne au
  mauvais endroit — la leçon du `degraded_reason` d'`/ownership-filings`.

---

## 4. A3 — le `min` NE CHANGE PAS. Les lignes retirées RESTENT dedans.

**C'est le cœur de l'arbitrage, et il va à l'encontre du réflexe.** Ces lignes
ne sont **pas** écartées du `min`, contrairement aux tranches abandonnées.
Trois raisons :

1. **Elles sont SERVIES.** Le screener part d'`universe` : une ligne retirée
   sort dans les résultats. Si `/health` cessait de la compter dans l'âge servi,
   il mentirait sur de la donnée qu'on distribue — exactement le « cacher le
   trou » que la barre de couverture du Benchmark existe pour empêcher, et que
   la non-renormalisation des poids du stress test réaffirme.
2. **Une tranche abandonnée n'est pas actionnable, une ligne retirée l'est.**
   `abandoned_slices` est écartée parce qu'« aucun `refresh_universe` n'y
   changera jamais rien ». Ici une action existe : **cesser de servir la ligne**.
   Le rouge est donc **VRAI** et il désigne une décision.
3. **Une absence n'est pas une disparition** : `BTS`, `OEM` et `OQX`, 126 jours
   de silence puis retour le 2026-10-06. Un lot qui supprimerait ou masquerait
   sur une seule absence observée répéterait l'erreur qu'« élargir le critère
   d'abandon » aurait commise.

### 4.1 CE LOT NE SUPPRIME PAS LE ROUGE DU 2026-11-11

`/health` sert `universe` : snapshot **2026-08-02**, âge **69**, seuil **100**,
`stale: false`. La tranche franchit le seuil le **2026-11-11**, et comme ses
2 785 lignes ne sont plus en amont, **aucune cadence ne l'éteindra**.

**Ce lot rend ce rouge VRAI, EXPLIQUÉ et ACTIONNABLE. Il ne le verdit pas.**
`max_age_days` reste à **100** — le dépôt a déjà refusé de le relever
(`docs/universe-freshness.md` §3.3 : « aucune valeur de `max_age_days` ne le
contient durablement — 130 ou 200 ne font que repousser la même alerte, tout en
émoussant le seuil pour les tranches qui méritent qu'on crie ») et un test
l'épingle. Le jour du basculement, `withdrawn_slices.rows_over_threshold`
dira **2 785** et `exchanges` nommera `VIE`, `MIL`, `LSE`, `CPH`, `PNK`, `NYQ`…

C'est la seconde moitié de la piste (d) du brief d'origine, prise au mot : *« s'il
doit crier quand on SERT de la donnée vieille, le `min` est juste et c'est
l'AFFICHAGE qui doit porter la troisième catégorie. »*

---

## 5. A4 — le troisième bloc servi, et ce qu'il NE reproduit PAS

`freshness.universe.withdrawn_slices`, sur la forme d'`abandoned_slices` champ
pour champ : un **compte** de places ET un **poids** en lignes, les places
**NOMMÉES**, des dates et des âges **dérivés**, le **critère SERVI** à côté du
verdict, `null` plutôt que `0` quand la grandeur n'existe pas, et **jamais
levé** (illisible ⇒ bloc absent, jamais faux).

Deux choses de ce précédent ne sont **pas** reproduites, et c'était mesuré :

- **il n'avait AUCUN filtre de provenance** — d'où la violation d'invariant du
  §6. Le bloc neuf le porte, et `_abandoned_slices` l'a reçu au passage ;
- **il n'a PAS de `rows_over_threshold`** — or c'est exactement le champ qui
  répond à « combien de ces lignes dépassent le seuil », donc celui qui rend le
  rouge actionnable.

### 5.1 Et il N'EST PAS une troisième classe de partition

`subset_of: "slices"` le dit **dans le payload** : ce bloc est un
**sous-ensemble** de `slices`. Les lignes retirées sont des
tranches **entretenues** (A3) : elles sont déjà comptées dans
`slices.rows_total`. Les additionner aux deux autres blocs **compterait deux
fois**.

Corollaire mesuré : les 4 lignes du lot abandonné sont elles aussi absentes de
l'amont, mais `abandoned_slices` les nomme déjà et `slices` les exclut — le bloc
les écarte donc, et sert **4 225** plutôt que 4 229. `withdrawn.rows +
abandoned.rows = 4 229` est le total des lignes que le dernier run n'a pas
écrites, et les deux blocs sont **disjoints**.

### 5.2 Sa propre connexion, et ce n'est pas du zèle

Sur asyncpg, une requête qui échoue — la colonne peut ne pas exister tant que
l'`ALTER TABLE` n'a pas été passé — **avorte la transaction implicite de la
connexion**. `universe` est la **PREMIÈRE** clé de `_FRESHNESS_SOURCES` :
partager la connexion de la boucle ferait tomber les **sept** lignes suivantes
en `table_unreadable` à cause d'un bloc d'observabilité. C'est exactement la
raison pour laquelle `_last_scheduler_runs` a déjà sa connexion à part, et le
docstring de `_freshness` le documentait déjà. Un test **compte** les
connexions ouvertes plutôt que de relire l'intention.

### 5.3 L'invariant A6, et ce qui reste invérifiable

Le seuil d'affichage et la cadence du cron sont **couplés**, et rien ne le
vérifiait. Entre deux tirs de `0 1 1 1,4,7,10 *` il y a jusqu'à **92 jours**
(écarts mesurés : 90, 91, 92, 92). Donc le seuil de 100 ne tient que si
**S ≤ 8 jours**, où **S = l'âge de la tranche amont la plus vieille le jour de
l'ingestion**.

| ingestion | tranche la plus vieille retenue | S | + 92 j | verdict |
|---|---|---:|---:|---|
| 2026-09-20 (réelle) | `SAP.csv` | **70 j** | 162 j | ROUGE, marge **−62 j** |
| 2026-10-10 (réelle) | `BTS.csv` | **4 j** | 96 j | vert, marge **+4 j** |

Sous l'ancien régime amont, le seuil de 100 était **mathématiquement
intenable** ; il ne tient aujourd'hui qu'avec **4 jours de marge**, sur une
propriété de l'amont vieille de six jours que rien ne nous garantit.

L'invariant est livré en **deux moitiés**, toutes deux dérivées des registres,
**sans aucun nombre en dur** :

1. `app/services/scheduled_refresh.max_interval_between_runs(cron)` chiffre
   l'écart maximal, et un test exige `FRESHNESS_MAX_AGE_DAYS[dataset] > écart`
   pour **CHAQUE** job planifié — pas seulement `universe`. Budgets mesurés pour
   S : `estimates` 2, `discovery_market` 1, `b3_market_cap` 1, **`universe` 8**,
   `thirteenf` 73, `cvm_bresil` 17, `b3_universe` 14. Le test rougit tout seul
   le jour où quelqu'un allonge une cadence ou abaisse un seuil ;
2. **S devient DÉRIVABLE du payload servi**, et c'est la colonne de ce lot qui le
   rend possible : `withdrawn_slices.oldest_confirmed_snapshot_date` est la plus
   vieille tranche amont que la dernière ingestion a confirmée, et
   `reference_date` est la date de cette ingestion. **Les deux termes sont
   servis** — la soustraction se vérifie sans refaire la mesure, comme les trois
   composantes de la liquidité nette — et `oldest_confirmed_lag_days` la rend.
   Elle **ne dérive pas** avec le temps, les deux dates étant stockées, là où
   `slices.oldest.age_days` grandit chaque jour. Un test rejoue les deux régimes
   amont réels (S = 4 et S = 70) et exige que l'inégalité tienne dans un cas et
   casse dans l'autre.

**Ce que je n'ai PAS pu rendre vérifiable par la suite de tests** : la valeur de
S en PRODUCTION. La suite ne touche jamais la base de production — c'est une
règle du dépôt (PR #91) — donc l'invariant y est exercé sur des fixtures. La
mesure de production est dans ce document (§5.3) et le payload la sert ; aucun
test ne peut la lire.

---

## 6. A5 — l'invariant de partition était VIOLÉ en production

Détail, mesure et énoncé corrigé : `docs/universe-freshness.md` §8.1. En
résumé :

- mesuré sur la production **servie** : `127 011 + 4 = 127 015` pour
  `count(*) = 127 143` — les **128** lignes `b3_listed` n'étaient dans aucun des
  deux blocs ;
- le test qui gardait l'invariant **ne pouvait pas le voir** : sa fixture n'écrit
  jamais `provenance`, donc toutes ses lignes retombent sur le défaut
  `financedatabase`. Le cas de production — une table à **deux** provenances —
  n'était exercé par aucun test de ce bloc ;
- **décision : l'invariant porte sur la PROVENANCE**, que les deux blocs
  NOMMENT désormais (champ `provenance`), et la ligne `universe_b3_listed` sert
  son poids (`rows`) pour que la somme des deux périmètres se ferme de
  l'extérieur sur `count(*)`. Vérifié : **127 011 + 4 + 128 = 127 143**.

Pourquoi la provenance et pas la table : les deux tranches n'ont ni la même
source, ni la même cadence, ni le même seuil (100 contre 45), ni les mêmes
pannes — c'est déjà le partage de `_FRESHNESS_FILTERS` et de
`_SNAPSHOT_FILTERS`. Un invariant sur la table entière redemanderait à
`_abandoned_slices` de juger des lignes B3 sous le critère d'un amont GitHub que
B3 n'a jamais eu à publier.

La fixture à **deux provenances** qui l'exerce vraiment vit dans
`tests/test_universe_withdrawn.py`, et elle rejoue la production du 2026-10-10
tranche par tranche. Le test d'origine n'a **pas** été modifié : il reste vrai
sur son univers mono-provenance, et le lot est **additif** — c'est aussi ce qui
le garde hors du chemin de la PR sœur #160.

---

## 7. A8 — un chiffre SERVI faux, même classe que back #158

`app/routes/screener.financial_filters_note()` affirmait, **dans un texte
servi** : « tout l'univers (**112 688 lignes, 117 pays, 84 codes de place pour
71 MIC**) ». Mesuré le 2026-10-10 :

| relevé servi | mesuré |
|---|---|
| 112 688 lignes | **127 143** |
| 117 pays | **118** |
| 84 codes de place | **89** |
| 71 MIC | **77** |

**Les QUATRE étaient faux, pas seulement le compte de lignes** : l'ingestion de
ce soir a appliqué un renommage amont des places (« Use current names for
exchanges »), donc les places distinctes passent de 85 à 89 et
`exchange IS NULL` de 484 à 117.

**Arbitrage : les relevés sont RETIRÉS, pas mis à jour.** Un relevé qui bouge à
chaque ingestion n'a rien à faire en dur dans un texte servi ; le corriger le
remettrait à rôtir au prochain run. L'affirmation qualitative reste, et renvoie
vers `/api/v1/screener/options`, qui **compte** ces valeurs à chaque réponse.

### 7.1 Le brief nommait UN endroit ; il y en avait TROIS

Le même relevé était servi dans :

1. `app/routes/screener.py` `_NOTE_SUFFIX` — la note du payload ;
2. `app/mcp_tools_data.py` — la description de l'outil MCP `screener`, que
   l'agent lit ;
3. `app/routes/screener.py` — la description du paramètre `exchange`
   (« 84 valeurs pour 71 MIC »), servie dans l'OpenAPI.

**Un chiffre corrigé à un endroit sur trois est pire qu'avant : on ne sait plus
lequel croire.** Les trois sont traités.

Le long docstring de la route `/screener` porte lui aussi ces chiffres (« 84
codes `exchange` pour 71 MIC », « 77 des 84 codes rendaient 0 ») mais **il n'est
PAS servi** : vérifié, la description OpenAPI de l'opération fait 445 caractères,
le docstring étant coupé. Ils y restent comme mesures datées du 2026-09-19.

### 7.2 Aucun bump n'était requis, ni possible

Vérifié plutôt que supposé, et un test le verrouille : ni `app/routes/screener.py`
ni `app/routes/health.py` ne contiennent `build_key` ou `*_SHAPE_VERSION`. **Ces
payloads ne sont pas cachés**, donc aucune version de forme ne les protège et
aucun bump n'aurait réparé ce chiffre. Le seul screener caché est
`/screener/global`, qui ne sert pas cette note. C'est la moitié de la leçon du
2026-10-10 que ce lot ferme : **un bump protège un CONTENU, pas une forme** — et
ici il n'y avait même pas de cache à protéger.

### 7.3 DEUX tests existants EXIGEAIENT le chiffre faux

`tests/test_screener_discovery.py::test_the_note_names_the_field_that_carries_the_number`
et
`tests/test_mcp_data_tools.py::test_the_screener_description_stops_confusing_the_two_venue_columns`
assertaient `"84 codes de place pour 71 MIC" in <texte servi>`. **Ils rendaient
le relevé faux irretirable.** Les deux portent maintenant sur l'INTENTION qu'ils
voulaient garder — les deux colonnes de place sont distinguées, et l'effectif se
lit là où il est COMPTÉ — et le relevé est interdit de retour.

### 7.4 Le verrou, sur la forme de celui du ΔBFR

`tests/test_universe_withdrawn.py` balaie les textes **RÉELLEMENT servis** de la
famille screener — l'OpenAPI réelle (51 textes) et `list_tools()`, jamais une
relecture du source — par **regex** et non par liste de nombres, et exige que
tout compte de lignes trouvé figure dans une table de **dérogations justifiées**,
chacune étant le résultat **DATÉ** d'une mesure nommée dans le texte qui la
porte.

**Et cette table est honnête sur sa propre faiblesse** : ces neuf relevés datés
se périmeront aussi. Le verrou ne les rend pas vrais — il rend leur retour un
geste **délibéré** au lieu d'un accident.

---

## 8. Ce que ce lot ne fait PAS

- **Aucun outil MCP ajouté**, aucun compteur épinglé d'outils touché.
- **Aucune version de forme bumpée** : aucun payload caché ne change.
- **`max_age_days` n'est pas relevé** (§4.1).
- **`refresh_b3_universe` n'apprend pas à mesurer l'amont** : il écrit `null`
  explicitement, et c'est tout. FinanceDatabase ne porte pas ces symboles.
- **Aucun DDL lancé, aucune ingestion lancée, aucune écriture en base.**
- **Le point 1 de `docs/universe-freshness.md` §4 reste ouvert** : dater le jeu
  de RÉSULTATS plutôt que l'univers entier.
- **La stabilité du régime amont quotidien n'est pas garantie** : il a six jours
  au 2026-10-10, et c'est sur lui que repose la marge de 4 jours du §5.3.
- **Les 128 lignes `b3_listed` n'auront jamais de confirmation amont** tant que
  FinanceDatabase ne les porte pas. Elles sont hors du périmètre du bloc, par
  filtre, et leur ligne de `freshness` les date avec son propre seuil.

---

## 9. Le rouge annoncé est arrivé, et il ne rougit pas le surveillant

Le §4.1 refusait de relever `max_age_days` et assumait le rouge à venir : « ce
bloc ne supprime donc pas le rouge à venir : il le rend VRAI, EXPLIQUÉ et
ACTIONNABLE ». Il est arrivé. Mesuré le **2026-11-09**
(`docs/phase0/universe-min-tranche-retiree.md`, rejouable par
`python -m scripts.measure_universe_min_tranche`) :

| | |
|---|---|
| tranche entretenue la plus vieille | **2026-08-02**, 99 jours, **2 785 lignes**, 46 places |
| dont jamais confirmées par une ingestion | **2 785 sur 2 785** |
| lignes jamais confirmées, toutes tranches | **4 225** sur 3 tranches (2026-08-02, 08-07, 09-13) |
| `min` sur les seules lignes confirmées | **2026-10-06**, soit **34 jours** (121 600 lignes) |
| `stale: true` à partir de | **2026-11-11** — `stale` est `age > seuil`, donc 101 j, pas 100 |

**La file d'attente annonçait le 2026-11-10 : c'est un jour trop tôt**, la
comparaison étant stricte (`app/routes/health.py`, `"stale": age > threshold`).

### Ce que la mesure change, et ce qu'elle ne change pas

Elle ne change **rien** au §4.1 : le seuil reste à 100, les lignes retirées
restent dans le `min`, et `/health` continue de servir `stale: true` dès le
2026-11-11. L'arbitrage de fond — cesser ou non de servir ces 4 225 lignes —
reste ouvert, et c'est un choix de périmètre produit : le screener part
d'`universe`, et une absence en amont n'est pas une disparition (§3).

Ce qu'elle change est **le verdict du lecteur**. `scripts/check_schedules.py`
distingue désormais trois états au lieu de deux, et le troisième — `ARRIÉRÉ
AMONT` — sort en **code 0** : les lignes au-delà du seuil sont toutes des lignes
que l'amont ne publie plus, donc aucun rafraîchissement ne les rajeunit, donc un
service cron au rouge chaque jour n'apprendrait qu'une chose, à ignorer le
surveillant. C'est le raisonnement du §4.1 appliqué à son consommateur, et non
une exception de commodité : l'état reste servi, compté, et nommé en WARNING.

**Deux garde-fous le tiennent, tous deux testés** :

1. **une seule ligne encore publiée au-delà du seuil et l'alerte reste.** Le
   critère compare `slices.rows_over_threshold` à
   `withdrawn_slices.rows_over_threshold` — deux champs déjà servis, aucun
   recalcul.
2. **la plus vieille ligne encore publiée doit être SOUS le seuil.** Le jour où
   l'ingestion s'arrête, les lignes confirmées vieillissent à leur tour, la
   condition tombe, et le verdict redevient `JEU PÉRIMÉ`. Sans ce second
   garde-fou, un `universe` réellement mort serait devenu muet.

Vérifié sur le payload de production, pas seulement par les tests : au seuil
réel de 100 le surveillant imprime `universe | ok | âge 99 j < seuil 100 j` ;
au seuil abaissé à 90, il imprime `universe | ARRIÉRÉ AMONT | 3048 ligne(s)
au-delà du seuil, toutes retirées de l'amont | la plus vieille ligne encore
publiée a 34 j < seuil 90 j`.

## 9 bis. L'arbitrage de périmètre : on garde les lignes (2026-11-15)

Posé par le ticket `#203`, tranché par délégation de Daoudi le 2026-11-15
(« je te laisse arbitrer et prendre la meilleure des décisions ») : **option A,
les 4 225 lignes que l'amont ne publie plus restent servies, rien ne change
dans le code.**

- **B (cesser de les servir) n'est pas refusée, elle est prématurée.** Une
  absence en amont n'est pas une disparition : `BTS`, `OEM` et `OQX` ont été
  silencieuses 126 jours puis sont revenues le 2026-10-06 (§3). Ce qui
  autoriserait B est une mesure que le dépôt n'a pas encore : depuis combien
  d'**ingestions** chaque ligne manque, lisible par `upstream_confirmed_at`
  (en production depuis le 2026-10-11). Un filtre à la lecture resterait
  réversible en une ligne le jour où elle tranchera.
- **C (supprimer en base) est refusée** : irréversible, et la mesure dit que
  ce serait prématuré.
- **Le prix assumé** : `/health` sert `stale: true` sur `universe` tant que ces
  lignes portent le `min` (§4.1), et le surveillant le classe `ARRIÉRÉ AMONT`
  en code 0 (§9). Rien n'est masqué : `withdrawn_slices` compte ces lignes dans
  le payload.
