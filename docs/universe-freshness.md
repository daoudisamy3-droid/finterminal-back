# L'âge servi est celui de la donnée servie, pas celui du dossier — décision

> `CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
> la décision.** Les mesures qui la fondent vivent dans
> `docs/phase0/bresil-b3-univers-capitalisation.md` §6 ; la règle exécutable
> dans `scripts/refresh_universe.py` et `app/routes/health.py`.

**Date** : 2026-09-20. **Branche** : `fix/universe-freshness-per-file`.
**Base** : `main` à `44df9bc`.
**Périmètre** : `scripts/refresh_universe.py`, `app/routes/health.py`,
`app/models/universe.py` (`read_snapshot` seul), et les tests.
**Aucune écriture en base, aucun DDL, aucune ingestion lancée.**

---

## 1. Le défaut

`/api/v1/health` annonçait :

```json
"universe": {"snapshot_date": "2026-09-13", "age_days": 7,
             "max_age_days": 100, "stale": false}
```

`universe.snapshot_date` portait la date du dernier commit touchant le
**DOSSIER** amont `database/equities`, appliquée uniformément aux **85
fichiers** qui le composent. Or les 85 fichiers n'ont pas le même âge. Mesuré
le 2026-09-20, un par un :

| tranche amont | dernier commit | âge réel | âge annoncé |
|---|---|---:|---:|
| `NYQ.csv`, `NMS.csv` | 2026-09-13 | 7 j | 7 j |
| 58 fichiers dont **`SAO.csv`** | 2026-08-02 | **49 j** | **7 j** |
| `BTS.csv`, `NAE.csv`, `OBB.csv`, `OEM.csv`, `OQX.csv` | 2026-06-02 | **110 j** | **7 j** |

**La tranche brésilienne était datée 42 jours trop jeune**, et la plus vieille
**103 jours trop jeune**, sous un champ que l'API sert et que le front affiche.

Ce n'est pas faux au sens du contrat écrit — le contrat disait « dernier commit
du dossier ». C'est un chiffre qui **se lit comme une promesse de fraîcheur par
place et qui n'en est pas une**. C'est la faute que `metrics_snapshot_date` a
déjà été créée pour éviter un cran au-dessus, et que `ScreenerFooter.jsx`
énonce dans son propre commentaire : « Les fondre ferait passer un jeu
d'initiés vieux d'un trimestre pour aussi frais que le cours du jour. »

## 2. Ce qui change à l'ingestion

`scripts/refresh_universe.py` résout désormais, **par fichier amont ingéré**, la
date du dernier commit de CE fichier (`resolve_file_snapshots`), et `build_rows`
pose sur chaque ligne la date de **son** fichier.

**Aucun DDL.** Les colonnes `snapshot_date` et `snapshot_date_source` existent
déjà : seule change la valeur qu'on y écrit. `docs/no-nominal-ddl.md` s'applique
sans être invoqué — `create_all` n'ajoute pas de colonne à une table peuplée, et
ce chantier n'en demande aucune.

**`snapshot_date_source` garde `github_commit` pour tout ce qui est
entretenu**, et c'est le point qui a dicté la forme. Le front teste
`snapshotDateSource !== 'github_commit'` pour afficher « la date du dataset
amont n'a pas pu être lue » ; servir une autre valeur sur une tranche normale
lui aurait fait annoncer un échec de lecture **au moment précis où la lecture
devenait plus fine**. C'est la règle `ECB_MAIN_RATE` appliquée à une colonne.

La seule autre valeur écrite, `github_commit_never_updated`, porte un fait
mesuré sur **5 fichiers de 85** — l'amont ne les a jamais mis à jour — et sert
de première moitié au critère d'abandon (§3.3). Elle n'atteint pas le front :
`read_snapshot` écarte les tranches abandonnées.

Le constat **ne coûte aucun appel de plus** : la phase 2 vise déjà exactement
les fichiers candidats — les plus vieux, ceux que la marche n'atteint pas — et
`per_page=2` au lieu de `per_page=1` suffit à distinguer « un seul commit dans
tout l'historique » de « au moins deux ».

**Le coût réseau est mesuré, pas supposé** (§6.3 des mesures). L'API GitHub
anonyme plafonne à **60 req/h** : un appel par fichier en coûterait 85, donc
au-dessus du quota. La forme retenue — marche descendante dans le journal du
dossier, puis appel nominatif pour le reliquat — coûte **21 appels**, une fois
par run trimestriel. Budget dur (`GITHUB_API_BUDGET = 50`) ; au-delà, les
fichiers non datés retombent sur la date du dossier, c'est-à-dire **exactement
le comportement d'avant**, et le compte est journalisé.

## 3. Ce qui change dans `/health`, et ce que ça déplace

### 3.1 Le champ global change de VALEUR, pas de nom

`freshness.universe` date désormais la tranche la **plus ancienne**
(`min(snapshot_date)`) et non la plus récente — **parmi les tranches
ENTRETENUES** (§3.3).

| champ | avant | après |
|---|---|---|
| `snapshot_date` | `2026-09-13` | `2026-08-02` |
| `age_days` | **7** | **49** |
| `stale` | `false` | `false` |
| `max_age_days` | 100 | 100 *(inchangé)* |

C'est l'arbitrage `ECB_MAIN_RATE`, assumé et lisible : **corriger la valeur sous
une clé stable rend juste le consommateur qui ne lit que cette clé.** Ajouter un
champ neuf à côté d'un faux l'aurait laissé faux — c'est exactement le
raisonnement qui a interdit de créer `ECB_DEPOSIT_RATE` en laissant
`ECB_MAIN_RATE` sur la MRR.

`min` et pas `max` parce qu'un bloc de fraîcheur répond au **pire cas** : la
question qu'on lui pose n'est pas « quelque chose est-il récent ? » mais
« puis-je me fier à la fraîcheur de ce qu'on me sert ? », et la seule réponse
qui ne rajeunisse aucune tranche est celle de la plus vieille.

**49 et non 110** parce que les cinq tranches de 110 jours sont abandonnées par
l'amont et sortent du calcul de `stale` : c'est le partage du §3.3, et il ne les
cache pas, il les nomme ailleurs.

### 3.2 Le sous-bloc `slices`, ADDITIF

Sans lui, le passage de `max` à `min` échangerait un mensonge contre un autre :
`age_days: 49` laisserait croire que les 112 681 lignes entretenues datent
toutes de 49 jours, alors que 11 224 d'entre elles datent de 7 jours.

```json
"slices": {
  "distinct_dates": 4, "rows_total": 112681,
  "oldest": {"snapshot_date": "2026-08-02", "age_days": 49, "rows": 62000},
  "newest": {"snapshot_date": "2026-09-13", "age_days": 7, "rows": 11224},
  "rows_over_threshold": 0
}
```

**Un consommateur qui ignore ce bloc n'est pas cassé** — c'est la règle
d'additivité que le dépôt applique déjà (`ECB_MRR` à côté d'`ECB_MAIN_RATE`,
`market_cap_status` à côté de `market_cap`). `rows_over_threshold` est ce qui
rend un futur `stale` **lisible plutôt qu'alarmant**. `distinct_dates: 1`
signale à lui seul que l'ingestion n'a pas pu dater les fichiers un par un et a
tout posé sur la date du dossier : le repli se lit, sans qu'aucun champ ait eu à
l'affirmer.

Le bloc n'est servi que pour `universe` (`_FRESHNESS_OLDEST_SLICE_WINS`). Les
cinq autres jeux viennent chacun d'une ingestion unique, datée d'un seul tenant.

### 3.3 « En retard » et « abandonné par l'amont » sont DEUX faits

**C'est l'arbitrage rendu par le product owner après une première version de
cette branche**, qui faisait passer `stale` à `true` en permanence. Il est
motivé, et le motif est une mesure.

`stale` veut dire **« notre rafraîchissement est en retard »**. C'est ce que
`scripts/check_schedules.py` lit, c'est ce sur quoi on agit, et c'est un signal
qui marche — un cron au rouge a déjà été repéré grâce à lui. Une alerte
perpétuelle le détruirait.

Or les cinq tranches de 110 jours ne disent pas un retard. **Elles n'ont qu'un
seul commit dans tout leur historique amont** (2026-06-02, leur création) :
FinanceDatabase les a écrites une fois et n'y est jamais revenu. Aucun
`refresh_universe` ne fera baisser cet âge, et **aucune valeur de
`max_age_days` ne le contient durablement** — 130 ou 200 ne font que repousser
la même alerte, tout en émoussant le seuil pour les tranches qui méritent qu'on
crie. Deux faits différents sous un seul mot, c'est ce que ce dépôt refuse
ailleurs ; ils méritent deux champs.

**Le critère se mesure, il ne se devine pas.** Une tranche est déclarée
abandonnée quand les **deux** conditions tiennent :

1. l'historique amont du fichier tient en **un seul commit** — constaté à
   l'ingestion, enregistré dans `snapshot_date_source` sous
   `github_commit_never_updated` ;
2. son âge dépasse **`max_age_days`, le même seuil de 100 jours** — pas un
   second seuil de complaisance — appliqué à la LECTURE.

Les deux sont nécessaires : un fichier jamais mis à jour mais récent n'est pas
abandonné, il vient d'être créé.

**Le critère a été vérifié avant d'être écrit**, et il ne capture aucune petite
place légitimement stable :

| fichier | taille | commits amont | âge | verdict |
|---|---:|---:|---:|---|
| `OBB.csv` | 233 o | **1** | 110 j | **abandonné** |
| `SAT.csv` | **258 o** | **2** | 49 j | entretenu |
| `NAE.csv` | 260 o | **1** | 110 j | **abandonné** |
| `OEM.csv` | 321 o | **1** | 110 j | **abandonné** |
| `OQX.csv` | 901 o | **1** | 110 j | **abandonné** |
| `ENX.csv` | 969 o | **2** | 49 j | entretenu |
| `PCX.csv` | 2 280 o | 5 | 44 j | entretenu |
| `BTS.csv` | 2 710 o | **1** | 110 j | **abandonné** |
| `SAP.csv` | 13 545 o | **2** | 70 j | entretenu |

**C'est l'historique amont qui sépare, pas la taille** : `SAT.csv` pèse 258
octets — moins que `NAE.csv` — et reste entretenu. Et surtout, **`SAP.csv` est
né dans le même lot du 2026-06-02 que les cinq abandonnés** : l'amont y est
revenu le 2026-07-12, aux autres jamais. Le critère retient exactement 5
fichiers sur 85, et le contrôle négatif tient.

Deux des cinq ne portent d'ailleurs qu'une ligne de **test de l'amont** —
`YTESTQFTACHYON` (« TACHYON HEARBEAT ») dans `NAE.csv`, `TESTM` dans `OBB.csv`.

**Rien n'est masqué.** Le bloc `abandoned_slices` est servi, toujours :

```json
"abandoned_slices": {
  "count": 5, "rows": 7,
  "exchanges": ["BTS", "NAE", "OBB", "OEM", "OQX"],
  "oldest_snapshot_date": "2026-06-02", "oldest_age_days": 110,
  "criterion": "upstream history is a single commit AND age exceeds max_age_days"
}
```

**Le poids en lignes est servi à côté du compte** pour qu'on ne puisse jamais
confondre « 5 tranches » et « 7 lignes sur 112 688 ». Le critère lui-même est
servi, comme `max_age_days` l'est à côté de `age_days` : un lecteur qui ne
partage pas notre définition doit pouvoir la juger. Et `slices` et
`abandoned_slices` **partitionnent la table** — la somme de leurs lignes se
vérifie de l'extérieur.

> **FAUX, et corrigé en §8.1 (2026-10-10).** La somme rend la **PROVENANCE** que
> les deux blocs nomment, et pas la table : mesuré, `127 011 + 4 = 127 015` pour
> `count(*) = 127 143`, les 128 lignes `b3_listed` n'étant dans aucun des deux.
> Ne pas lire le paragraphe ci-dessus sans §8.1.

**Le partage ne met rien en sourdine**, et c'est le second test qui le prouve :
une tranche ENTRETENUE au-delà du seuil rougit toujours `stale` et le
surveillant crie toujours `JEU PÉRIMÉ`. Vérifié sur la production
reconstituée :

| scénario | `age_days` | `stale` | surveillant |
|---|---:|---|---|
| 5 tranches abandonnées (7 lignes) + 800 entretenues | **49** | **`false`** | **pas d'alerte de péremption** |
| 1 tranche entretenue à 150 j + 500 à 7 j | **150** | **`true`** | **`JEU PÉRIMÉ / âge 150 j >= seuil 100 j`** |

### 3.4 Ce que ça déplace chez les consommateurs

| consommateur | effet | action requise |
|---|---|---|
| `scripts/check_schedules.py` | **reste vert sur `universe`** — et crie toujours sur une tranche entretenue en retard | **aucune** |
| `/api/v1/screener` (`snapshot_date`) | `2026-09-13` → `2026-08-02` via `read_snapshot` | aucune — le front affiche la date telle quelle |
| `/api/v1/ticker/{s}/peers` (`snapshot_date`) | idem | aucune |
| `ScreenerFooter.jsx` (front) | affiche une date plus ancienne ; `snapshotDateSource` reste `github_commit`, donc **pas** de mention « date d'ingestion » | **aucune** — le front n'est pas touché |
| outil MCP `health` | `freshness.universe` change de valeur, gagne `slices` et `abandoned_slices` | aucune — relais transparent |
| tout lecteur de `freshness.universe.age_days` | valeur plus grande, jamais plus petite | aucune rupture de forme |

**Pourquoi le front ne bouge pas, alors qu'une troisième valeur de
`snapshot_date_source` existe désormais.** `github_commit_never_updated` n'est
écrite que sur les lignes des tranches abandonnées, et `read_snapshot` les
écarte : la source rendue au screener est donc toujours `github_commit`. Le
test `!== 'github_commit'` du front continue de ne s'allumer que sur un vrai
repli d'ingestion, ce pour quoi il a été écrit.

**`read_snapshot` était non déterministe** et ce chantier le corrige au passage :
son `limit(1)` n'avait pas d'`order_by`, ce qui ne se voyait pas tant que les
112 688 lignes partageaient une date. Dès qu'elles ne la partagent plus, la date
servie par le screener aurait changé d'un appel à l'autre selon le plan de
Postgres. Elle sert maintenant la plus vieille ligne ENTRETENUE, de façon
stable.

## 4. Ce qui reste ouvert

1. **Dater le jeu de RÉSULTATS plutôt que l'univers entier.** `read_snapshot`
   sert la plus vieille date entretenue de toute la table ; une recherche qui ne
   rend que des lignes `NYQ` mériterait la date de `NYQ`. Cela demande de
   toucher la requête du screener, hors périmètre (chantier
   `feat/b3-market-cap` en cours sur ces fichiers).
2. **Les lignes zombies, et le partage les rend plus importantes.**
   `refresh_universe` n'efface rien (§1.3 des mesures) : un symbole retiré de
   l'amont garde sa dernière date connue indéfiniment et pèserait sur
   `min(snapshot_date)` — **du côté ENTRETENU**, puisque sa source resterait
   `github_commit`. Il rougirait donc `stale` sans qu'aucun rafraîchissement
   n'y puisse rien : exactement le défaut que le §3.3 vient de fermer, par une
   autre porte. Le cas ne se produit pas aujourd'hui (les deux ensembles
   coïncident exactement, §1.4 des mesures) et **n'est pas traité ici**, mais
   il est désormais visible dans un champ servi.
3. **La stabilité de l'étalement dans le temps.** Une seule photo, le
   2026-09-20, cinq dates distinctes. Rien ne dit que c'est la norme.
4. **Le critère d'abandon repose sur une seule observation par fichier.** Cinq
   fichiers à un commit aujourd'hui ; je n'ai pas mesuré combien des 85 sont à
   un commit tout en restant sous le seuil, donc combien pourraient basculer
   au prochain trimestre. Le contrôle négatif (`SAP.csv`, `SAT.csv`) tient,
   mais il porte sur quelques fichiers, pas sur les 85.
5. **Une place réellement retirée par l'amont** (fichier supprimé, pas
   abandonné) n'est couverte par rien : elle n'apparaîtrait plus dans le
   listing, ses lignes resteraient en base avec leur dernière date et leur
   dernière source. C'est le cas zombie du point 2, à l'échelle d'une place.

## 5. Surface à rebaser pour `feat/b3-market-cap`

Ce chantier ne touche **ni `app/routes/screener.py` ni `discovery_metrics`**.
Les trois points de contact possibles :

- `app/routes/health.py` — `_FRESHNESS_SOURCES` est inchangé ; une entrée neuve
  s'y ajoute sans conflit. `_FRESHNESS_OLDEST_SLICE_WINS` et `_slices` sont
  nouveaux et n'ont d'effet que sur `universe`. La boucle de `_freshness()` a
  été récrite : **c'est le seul endroit où un conflit est probable.**
- `app/models/universe.py` — seule `read_snapshot` change (corps et docstring).
  Un ajout de colonne servie par le screener n'y touche pas.
- `scripts/refresh_universe.py` — aucun rapport avec `discovery_metrics`.

Un jeu neuf bâti de plusieurs fichiers amont devra s'inscrire dans
`_FRESHNESS_OLDEST_SLICE_WINS` pour hériter de la même honnêteté.

## 6. L'horloge du verdict d'abandon — UTC des deux côtés, et injectable

**Correctif du 2026-10-04.** `abandoned_slice_clause(today)` prend son `today`
en paramètre parce que le verdict d'abandon est DÉRIVÉ à la lecture, jamais
stocké (§2). Mais ses deux appelants ne lui donnaient pas la même horloge :

| appelant | horloge passée | ce qu'il sert |
|---|---|---|
| `app/routes/health.py` `_freshness()` | `datetime.now(timezone.utc).date()` | `age_days`, `stale`, `slices`, `abandoned_slices` |
| `app/models/universe.py` `read_snapshot()` | **`date.today()` — la date LOCALE** | « Univers arrêté au… » du screener |

**Conséquence, et elle est servie** : pendant les heures où les deux dates
civiles diffèrent — toute la plage entre minuit local et minuit UTC, soit une à
deux heures selon la saison pour un serveur en Europe — une tranche pile sur le
seuil d'abandon pouvait être **écartée pour `/health` et retenue par le
screener**, ou l'inverse. Deux réponses pour une même ligne, et aucune des deux
ne se contredisant à l'écran : il fallait comparer les deux routes au même
instant pour le voir.

**Ce qui change** : `read_snapshot(session, *, today=None)` compte en UTC par
défaut, et accepte une date injectée. `_freshness(*, now=None)` fait de même.
Les deux rejoignent l'idiome déjà en place dans
`calendar_dates.build_dates(today=…)` et `halal_status.build_payload(today=…)` :
**l'horloge se lit une fois, chez l'appelant.**

### Comment le défaut a été trouvé, et pourquoi il faut le raconter

Pas par une revue de code : par **sept tests qui ne pouvaient rougir qu'entre
minuit et 02h00 heure locale**. Ils bâtissaient leurs lignes avec
`date.today()` quand `_freshness()` comptait en UTC, d'où un âge d'un jour trop
court (`assert 199 == 200`) mesuré à 00h22 locale, et verts les vingt-deux
autres heures. La CI, en UTC, ne les a jamais vus rougir.

**Un test qui dépend de l'heure est plus dangereux qu'un test rouge : il
apprend à ne pas croire le rouge.** Et celui-ci cachait un vrai défaut de
production, qu'aucune lecture du code n'avait relevé en trois semaines.

### Ce qui garde le correctif

Dans `tests/test_source_resilience.py` :

- **`MAINTENANT = datetime(2026, 3, 1, 23, 30, tzinfo=timezone.utc)`**, instant
  fixe de tous les scénarios de fraîcheur. Choisi exprès : à cette heure UTC,
  la date LOCALE d'un poste européen est **déjà le lendemain**. Les deux dates
  diffèrent donc à n'importe quelle heure de passage — une lecture d'horloge
  locale réintroduite décale l'âge d'un jour et rougit **tout de suite**, au
  lieu d'attendre la fenêtre qui avait caché le défaut.
- un test qui appelle `_freshness(now=…)` **deux fois à un jour d'écart sur la
  même ligne** et exige 200 puis 201 : si la fonction lisait l'horloge
  elle-même, les deux appels rendraient le même âge ;
- un test qui exige que `read_snapshot` suive le `today` qu'on lui donne, en
  faisant basculer une tranche de part et d'autre du seuil d'abandon ;
- une garde qui bannit tout appel `.today()` du fichier **en lisant l'arbre
  syntaxique, pas le texte**. Sa première version, écrite en recherche de
  chaîne, échouait sur sa propre documentation — et aurait raté un
  `from datetime import date as d; d.today()`. Chercher un nœud d'appel, c'est
  chercher ce qui s'exécute.

Instant fixe plutôt que « l'heure UTC lue une fois » : deux lectures d'horloge,
même toutes deux en UTC, gardent une fenêtre de course de quelques
millisecondes à minuit.

---

## 7. Les DEUX agrégats, face à face — la section qui manquait

**Ce document décrivait le `min` et le `max` séparément, et aucun document ne
les réconciliait.** Vérifié le 2026-10-10 : le mot `max` n'apparaissait ici que
pour désigner l'ancien comportement de `/health` et la constante
`max_age_days` ; `read_snapshot_date`, `scripts/scheduled_refresh.py` et
`min_interval_days` n'y étaient **jamais nommés**. Deux agrégats tournent sur la
même colonne de la même table, dans deux sens opposés, et rien ne disait
pourquoi.

| | **l'AFFICHAGE** | **le PLANIFICATEUR** |
|---|---|---|
| la question | « quelle est la plus vieille donnée que je SERS ? » | « ai-je du TRAVAIL ? » |
| qui lit | `app/routes/health.py` `_freshness()` | `scripts/scheduled_refresh.py` `read_snapshot_date()` |
| l'agrégat | **`min(snapshot_date)`** | **`max(snapshot_date)`** |
| le filtre | `_FRESHNESS_FILTERS` (provenance amont) + tranches abandonnées écartées | `_SNAPSHOT_FILTERS` (provenance amont) |
| le seuil comparé | `FRESHNESS_MAX_AGE_DAYS` (100 j) | `min_interval_days` du job (60 j) |
| ce qu'il déclenche | `stale`, et le surveillant `check_schedules` | `run` ou `skip`, avant tout travail |

**Ce ne sont pas deux versions d'un chiffre, ce sont deux questions**, et c'est
l'idiome du dépôt partout ailleurs : `twr` contre `value_change`,
`/portfolio/risk` à la clôture contre `/summary` au prix de marché, le fixing
BCE contre le spot yfinance. Chacun est juste pour sa question et faux pour
l'autre :

- **le `min` est juste pour l'affichage et serait absurde pour le
  planificateur.** Une seule tranche ancienne — par exemple les 2 785 lignes du
  2026-08-02 que l'amont ne publie plus — rendrait l'univers perpétuellement
  « périmé » aux yeux du planificateur, qui retravaillerait à chaque passage
  sans jamais faire baisser ce `min` : 93 Mo relus tous les trimestres pour rien.
- **le `max` est juste pour le planificateur et serait un mensonge à
  l'affichage.** C'est exactement le défaut de §1 : il annonçait 7 jours pour
  une tranche brésilienne de 49. Et depuis que l'amont publie quotidiennement,
  le `max` vaut **0 jour** quand la plus vieille tranche servie en vaut **69** —
  l'écart n'a jamais été aussi large.

**Mesuré le 2026-10-10, sur la même colonne, au même instant : `min` servi =
2026-08-02 (69 jours), `max` lu par le planificateur = 2026-10-10 (0 jour).**
Les deux sont justes.

Les deux filtres sont tenus dans **deux registres distincts** (`_FRESHNESS_FILTERS`
côté route, `_SNAPSHOT_FILTERS` côté script) et un test compare leurs clés : le
jour où un jeu gagne un filtre d'un seul côté, l'autre lit l'âge des lignes de
son voisin, et la panne est **muette** — le job devient inerte, ou l'alerte
devient bruyante, sans que rien ne casse.

## 8. Relecture du 2026-10-10 — NEUF relevés de ce document étaient devenus faux

Ils ne sont pas effacés, ils sont **datés** : supprimer un relevé priverait le
dépôt de la trace du raisonnement, et c'est ce que le dépôt fait partout
(`docs/phase0/currency-conversion.md`, le post-scriptum de
`docs/source-resilience.md` §7).

**Et la leçon est plus large que ces neuf lignes** : un âge, un compte de lignes
et une date sont des relevés qui se périment. On les écrit **le moins possible**,
et **jamais dans un texte SERVI** — c'est l'arbitrage rendu le même jour sur la
note de `/api/v1/screener`, où « 112 688 lignes, 117 pays, 84 codes de place
pour 71 MIC » était servi en dur et où les **quatre** chiffres étaient faux.

| § | ce qui était écrit | mesuré le 2026-10-10 |
|---|---|---|
| 3.1 | `age_days` **49** | **69** (tranche du 2026-08-02) |
| 3.2 | « les 112 681 lignes entretenues » | **127 011** |
| 3.2 | `oldest` 49 j / **62 000** lignes | 69 j / **2 785** lignes |
| 3.2 | « les cinq autres jeux » | **sept** autres (`cvm_financial_metrics`, `discovery_metrics_market_bvmf` et `universe_b3_listed` ont rejoint le bloc) |
| 3.3 | `SAP.csv` à **70 j**, entretenu | l'amont publie **quotidiennement** depuis le 2026-10-04 : âge amont maximal **4 jours**, et **zéro** fichier sur 88 est « entretenu mais gelé » |
| 3.3 | `abandoned_slices` : count **5**, rows **7**, `oldest_age_days` **110** | count **3** (`BTS`, `NAE`, `OBB`), rows **4**, `oldest_age_days` **130** — `OEM` et `OQX` sont **revenues le 2026-10-06** après 126 jours de silence |
| 3.3 | « 7 lignes sur 112 688 » | **4 lignes sur 127 143** |
| 3.3 | « `slices` et `abandoned_slices` **partitionnent la table**, et c'est vérifiable de l'extérieur » | **FAUX, et ce n'était pas un relevé périmé mais une erreur** : voir ci-dessous |
| 3.4 | « `check_schedules` **reste vert** sur `universe` » | vrai aujourd'hui, et **il passera au ROUGE le 2026-11-11** sans qu'aucune cadence ne l'éteigne |

### 8.1 L'invariant de partition était FAUX en production, pas périmé

`slices.rows_total + abandoned_slices.rows` **n'est pas** le nombre de lignes
d'`universe`. Mesuré sur la production servie : **127 011 + 4 = 127 015**, pour
`count(*) = 127 143`. Les **128 lignes `provenance='b3_listed'`
n'appartenaient à AUCUN des deux blocs** — `_slices` applique le filtre de
provenance, `_abandoned_slices` n'en appliquait aucun.

**Et le test qui gardait l'invariant ne pouvait pas le voir** :
`tests/test_source_resilience.py::test_slices_et_abandoned_slices_PARTITIONNENT_la_table`
passe parce que sa fixture **n'écrit jamais la colonne `provenance`** — toutes
ses lignes retombent sur le défaut `financedatabase`. Le cas de production, une
table à **deux** provenances, n'était exercé par aucun test de ce bloc.

L'énoncé est donc **corrigé, pas seulement redaté** :

> `slices.rows_total + abandoned_slices.rows` est le nombre de lignes
> d'`universe` **de la provenance que les deux blocs NOMMENT** (champ
> `provenance`). Les autres lignes de la table appartiennent à une autre
> provenance et sont datées par **leur propre ligne de `freshness`**, qui sert
> désormais son poids (`universe_b3_listed.rows`). La somme des deux périmètres
> rend `count(*)`, et c'est cette somme qui est vérifiable de l'extérieur.

Mesuré : **127 011 + 4 + 128 = 127 143.**

Pourquoi la provenance et non la table : les deux tranches d'`universe` n'ont ni
la même source, ni la même cadence, ni le même seuil (100 jours contre 45), ni
les mêmes pannes. Un invariant qui mélangerait les deux redemanderait à
`_abandoned_slices` de nommer des places B3 sous le critère d'un amont GitHub
que B3 n'a jamais eu à publier. **Le partage par provenance est déjà celui de
`_FRESHNESS_FILTERS` et de `_SNAPSHOT_FILTERS` ; l'invariant le rejoint au lieu
de le contredire.**

### 8.2 Le point 2 de §4 s'est réalisé, mot pour mot

Le §4.2 prédisait : « une ligne retirée par l'amont reste chez nous du côté
entretenu : elle rougira le voyant de péremption sans recours, par la porte que
le partage *en retard / abandonné* vient justement de fermer. Nommé, non
traité. »

**C'est arrivé.** 4 229 lignes de `universe` ne figurent dans aucun des 88
fichiers amont, et 4 225 d'entre elles sont du côté **entretenu**. La décision
qui les traite est `docs/universe-withdrawn-upstream.md`. Les points 3, 4 et 5
de §4 restent ouverts ; le point 1 aussi.
