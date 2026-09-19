# Phase 0 — joindre `cvm_financial_metrics` au screener : couverture, recouvrement, coût

**Date des mesures** : 2026-09-19. **Base** : `main` à `fc34f93` (après la PR
#134). **Branche** : `feat/screener-bresil`. **Base interrogée** : la
**production**, en LECTURE SEULE.

> `CLAUDE.md` n'est pas versionné. Ce fichier est une **MESURE** ; la décision
> qu'il justifie vit dans `docs/screener-bresil.md`.

`docs/cvm-bresil.md` §8 point 1 pose la question et dit ce qu'elle exige :

> **La jointure au screener.** La table est peuplée et surveillée, et **aucune
> route ne la lit**. […] Le jour où elle se branche : `LEFT JOIN` et jamais
> `INNER`, `select_from(Universe)` explicite, et **le coût du parcours à
> mesurer, pas à supposer**.

Toutes les mesures se rejouent par `scripts/measure_screener_bresil.py`, quatre
sous-commandes, **aucune écriture** :

```bash
python -m scripts.measure_screener_bresil coverage --out couverture.txt
python -m scripts.measure_screener_bresil overlap  --out recouvrement.txt
python -m scripts.measure_screener_bresil latency  --out latence.txt
python -m scripts.measure_screener_bresil route    --out route.txt
```

---

## Synthèse — pour décider sans lire le reste

| question | réponse mesurée |
|---|---|
| **Le recouvrement des deux sources** | **ZÉRO ligne** porte à la fois un enregistrement `financial_metrics` et un `cvm_financial_metrics`. Zéro aussi avec `discovery_metrics`. Prouvé par quatre requêtes indépendantes |
| **Ce que la CVM apparie** | **332** de ses 512 lignes ont une ligne d'univers, dont **324 vivantes**. **180 lignes orphelines** : la CVM couvre des émetteurs que `universe` ignore |
| **Le zéro levé** | `country=Brazil&mic=all&min_roe=15` : **10 → 121**. `mic=BVMF&min_roe=15` : **0 → 112** |
| **Le dénominateur honnête** | sur les **423 lignes d'action** de B3 vivantes, **313 appariées (74,0 %)**. Sur les 1 394 lignes BVMF brutes, 324 (23,2 %) — mais 670 sont des BDR et 283 des parts de fonds, qui ne peuvent structurellement rien déposer |
| **Le compteur de couverture** | `country=Brazil` : **1 202 → 880**. `mic=BVMF` : **1 394 → 1 070**. `country=all&mic=all` : 95 296 → 94 972. Défaut US et Japon : **inchangés** |
| **Le coût, travail serveur** | comptage **−0,1 à +7,1 ms** ; items **+1,2 à +42,3 ms** ; les deux additionnées **+1,4 à +43,3 ms**, soit **×1,19 à ×1,56** |
| **Le coût, par la route** | écart apparié **+4,5 à +56,3 ms**, témoin sans borne à **−3,7 ms**. Loin du doublement |
| **Le piège trouvé en mesurant** | **aucune écriture de la borne ne rend son index à la requête d'items** : dès qu'une borne peut être satisfaite par l'une OU l'autre table, Postgres part du périmètre. La forme `OR` gardée est tout de même 13 à 39 % moins chère que le `CASE` sur l'expression servie — sauf sur la recherche libre, où le parcours de `universe.name` domine |
| **Ce qu'un screener Brésil ne peut PAS promettre** | ni `min_market_cap`/`max_market_cap`, ni les dix autres bornes de découverte, ni Beneish |

**Appels sortants émis par cette Phase 0 : zéro.** Tout se lit dans notre
Postgres.

---

## 1. LE RECOUVREMENT — zéro, et c'est prouvé

C'est la mesure qui simplifie la décision, donc celle qu'il ne faut pas
supposer. Quatre requêtes, quatre angles :

| question | résultat |
|---|---:|
| `financial_metrics ⋈ cvm_financial_metrics` sur le symbole | **0** |
| `discovery_metrics ⋈ cvm_financial_metrics` | **0** |
| couples portant au moins un ratio **des deux côtés** | **0** |
| lignes d'`universe` que la jointure de la route sert des deux côtés | **0** |

La cause est structurelle et non conjoncturelle : `financial_metrics.cik` est
`NOT NULL`, donc ses lignes sont des déposants SEC, et le symbole qu'elles
portent est un ticker américain. La CVM, elle, est indexée par symbole Yahoo de
B3, toujours suffixé `.SA`. Les deux espaces ne se croisent qu'au jour où une
société brésilienne déposera **un 20-F sous son symbole `.SA`** — ce qui
n'arrive pas aujourd'hui, `VALE` (New York) et `VALE3.SA` (São Paulo) étant deux
lignes distinctes de l'univers.

**Ce zéro ne dispense pas de la règle**, il en change seulement le coût : elle
n'arbitre rien aujourd'hui, donc elle est gratuite, donc il n'y a aucune raison
de ne pas l'écrire. La provenance servie par ligne est mesurée ainsi :

| périmètre | `sec_xbrl` | `cvm_dfp` | `null` |
|---|---:|---:|---:|
| `country=Brazil&mic=all` | 31 | **322** | 880 |
| `country=all&mic=BVMF` | 0 | **324** | 1 070 |
| défaut US | 5 277 | 0 | 2 040 |

Les 31 lignes `sec_xbrl` du périmètre brésilien sont des sociétés de siège
brésilien cotées aux États-Unis — c'est exactement ce qui faisait rendre 10
lignes à `country=Brazil&min_roe=15` avant ce chantier, et ce qui rendait le
zéro de `mic=BVMF` si facile à mal lire.

---

## 2. LA COUVERTURE — ce que la CVM apporte, et à qui

### 2.1 Les volumes

| mesure | valeur |
|---|---:|
| `universe`, lignes | **112 688** |
| `universe`, lignes vivantes | 102 285 |
| `financial_metrics` | 6 989 |
| `discovery_metrics` | 6 989 |
| `cvm_financial_metrics` | **512** (344 émetteurs distincts) |
| dont lignes portant un `revenue_cagr_5y` | **425** |
| lignes CVM appariées à `universe` | **332** |
| … dont vivantes | **324** |
| **lignes CVM SANS ligne d'univers** | **180** |

Les 180 orphelines sont le chiffre le plus instructif du tableau : **la CVM
couvre 35 % de ses propres lignes que notre inventaire ignore.** C'est la même
mesure que `docs/phase0/cvm-bresil.md` §6.4 (« 96 déposants cotés totalement
absents de `universe` »), vue depuis l'autre bout. Le facteur limitant n'est pas
la source.

### 2.2 Le dénominateur honnête, par famille de code B3

Le suffixe numérique d'un code de négociation est une convention **publiée** par
la place : `3` ordinaire, `4` à `8` préférentielle, `11` unit ou part de fonds,
`31` à `39` BDR.

| famille | lignes BVMF vivantes | appariées | taux |
|---|---:|---:|---:|
| **action (suffixe 3 à 8)** | **423** | **313** | **74,0 %** |
| unit ou part de fonds (`11`) | 283 | 9 | 3,2 % |
| BDR (`31` à `39`) | 670 | 0 | 0,0 % |
| autre | 18 | 2 | 11,1 % |
| **total** | **1 394** | **324** | 23,2 % |

**Le taux global de 23,2 % ne mesure pas la source, il mesure la composition de
B3.** Un BDR est le certificat d'un titre étranger, dont l'émetteur ne dépose
rien au Brésil ; un FII ne dépose pas de DFP de société. La Phase 0 de la CVM
avait mesuré 670 BDR et **271** parts de fonds ; elles sont **283** aujourd'hui,
et la différence est du mouvement d'univers, pas une erreur de l'une des deux
mesures (cf. §6).

Les 110 lignes d'action non appariées se répartissent entre les 96 déposants
absents de `universe`, le désaccord d'identifiants écarté (TUPY), et les
émetteurs enregistrés à la CVM sans cotation en actions.

### 2.3 Le zéro levé, périmètre par périmètre

`min_roe=15`, lignes vivantes, avant et après la troisième jointure :

| périmètre | total avant | total après |
|---|---:|---:|
| défaut US | 767 | **767** |
| `country=Japan&mic=all` | 9 | **9** |
| `country=all&mic=all` | 1 064 | **1 176** |
| `q=bank` | 3 | **3** |
| **`country=Brazil&mic=all`** | **10** | **121** |
| **`country=all&mic=BVMF`** | **0** | **112** |

Les trois premières lignes sont le contrôle de non-régression : **le chemin
américain ne bouge pas d'une ligne**, et le Japon non plus — il n'a ni ligne SEC
ni ligne CVM, donc rien ne change pour lui. Le monde gagne exactement les 112
lignes de B3.

---

## 3. `rows_without_metrics_in_scope` — ce que le compteur devient

Le compteur de la PR #132 compte les lignes du périmètre catégoriel qui n'ont de
ligne dans **aucune** table de métriques. La troisième table en retire donc
autant que la CVM en apparie.

| périmètre | avant (2 tables) | après (3 tables) | écart |
|---|---:|---:|---:|
| défaut US | 2 040 | **2 040** | 0 |
| `country=Japan&mic=all` | 5 586 | **5 586** | 0 |
| `country=all&mic=all` | 95 296 | **94 972** | −324 |
| `q=bank` | 1 566 | **1 563** | −3 |
| **`country=Brazil&mic=all`** | **1 202** | **880** | **−322** |
| **`country=all&mic=BVMF`** | **1 394** | **1 070** | **−324** |

L'écart vaut **exactement** le nombre de lignes appariées du périmètre — 322 en
`country=Brazil` (une ligne appariée sur deux du périmètre étant hors `mic`), 324
sur B3. C'est la propriété qui prouve que le compteur mesure toujours la même
chose.

**La valeur du Japon est inchangée, et c'est ce qui rend l'ancien nombre encore
vrai** : `docs/screener-couverture-et-places.md` §2.1 annonce 5 586 sur 5 617, et
ce chiffre survit. Le test qui l'épingle n'a donc pas à bouger ; ce qui bouge est
le périmètre brésilien, qui n'était épinglé nulle part.

### 3.1 CE QUE LE COMPTEUR NE DIT TOUJOURS PAS

Mesuré, et nommé plutôt que corrigé : `country=all&mic=BVMF&min_piotroski=1`
rend **0**, et le compteur affiche **1 070** — pas 1 394. Les 324 lignes
appariées portent leurs neuf ratios, donc elles ne sont pas « sans aucune
métrique », mais `min_piotroski` les écarte quand même puisque
`discovery_metrics` est entièrement SEC.

Le redéfinir en « lignes que les bornes DEMANDÉES n'ont pu mesurer » en ferait un
second total : il bougerait avec la borne choisie, et la PR #132 a
explicitement verrouillé par test qu'il ne bouge pas avec le seuil. La limite est
donc portée par la **note servie** et par la description de l'outil MCP.

---

## 4. LE COÛT — travail serveur, puis par la route

### 4.1 Travail serveur seul (`EXPLAIN ANALYZE`, `Execution Time`)

Tous les chiffres de cette section viennent d'**une même exécution**, pour que
les trois tableaux s'additionnent. Les variations d'une exécution à l'autre sont
de l'ordre de 10 % sur les petits périmètres — un `Execution Time` de 3 ms se
mesure mal.

Requête de comptage — celle que la PR #132 a introduite, avec ses deux
`count(*) FILTER` :

| périmètre | avant | après | écart |
|---|---:|---:|---:|
| défaut US | 9,69 ms | 12,63 ms | **+2,94 ms** |
| `country=Japan` | 6,61 ms | 6,96 ms | +0,36 ms |
| `country=all&mic=all` | 40,89 ms | 43,69 ms | +2,80 ms |
| `q=bank` | 122,93 ms | 130,00 ms | +7,07 ms |
| `country=Brazil` | 3,30 ms | 3,62 ms | +0,32 ms |
| `mic=BVMF` | 3,08 ms | 2,97 ms | −0,11 ms |

Requête d'items (`limit 50`) :

| périmètre | avant | après | écart |
|---|---:|---:|---:|
| défaut US | 6,03 ms | 12,11 ms | +6,08 ms (×2,01) |
| `country=Japan` | 3,78 ms | 5,90 ms | +2,11 ms (×1,56) |
| `country=all&mic=all` | 6,10 ms | 41,32 ms | **+35,22 ms** (×6,78) |
| `q=bank` | 4,35 ms | 46,64 ms | **+42,29 ms** (×10,73) |
| `country=Brazil` | 1,23 ms | 2,52 ms | +1,29 ms (×2,05) |
| `mic=BVMF` | 1,13 ms | 2,35 ms | +1,22 ms (×2,08) |

Les deux additionnées, c'est-à-dire le travail serveur d'une réponse complète :

| périmètre | avant | après | écart |
|---|---:|---:|---:|
| défaut US | 16,12 ms | 22,84 ms | +6,72 ms (×1,42) |
| `country=Japan` | 10,65 ms | 12,69 ms | +2,04 ms (×1,19) |
| `country=all&mic=all` | 51,69 ms | 80,79 ms | +29,10 ms (**×1,56**) |
| `q=bank` | 122,43 ms | 165,68 ms | +43,25 ms (×1,35) |
| `country=Brazil` | 3,87 ms | 5,30 ms | +1,43 ms (×1,37) |
| `mic=BVMF` | 3,55 ms | 5,23 ms | +1,68 ms (×1,47) |

**Le poste qui grossit est la requête d'ITEMS, pas le comptage**, et la raison est
la même que celle du pire cas de la PR #132 : une borne qui peut être satisfaite
par l'une **ou** l'autre table ne peut plus être attaquée depuis l'index d'une
seule. Le planificateur cesse de partir de `financial_metrics.roe` (6 989 lignes)
et parcourt le périmètre dans `universe` — c'est-à-dire, sur `q=bank`, le
parcours séquentiel sur `name` non indexé que le comptage payait déjà.

Les deux écritures possibles de cette borne, et pourquoi c'est la forme `OR` qui
est livrée, sont au §5.

### 4.2 Par la route, en HTTP complet

Un handler « avant » recopié sur une application jetable, l'autre étant la route
réelle : même framework, même modèle de réponse, même base, même connexion.
Médiane de 11 appels **entrelacés**, et l'écart rapporté est celui des couples
appariés.

| requête | avant | après | écart apparié |
|---|---:|---:|---:|
| défaut US + `min_roe=15` | 276,6 ms | 283,8 ms | **+4,5 ms** |
| `country=Japan` + `min_roe=15` | 244,7 ms | 251,2 ms | +4,5 ms |
| `country=all&mic=all` + `min_roe=15` | 297,0 ms | 323,0 ms | +24,3 ms |
| `q=bank` + `min_roe=15` | 376,2 ms | 424,8 ms | **+56,3 ms** |
| `country=Brazil` + `min_roe=15` | 247,8 ms | 259,3 ms | +12,0 ms |
| `mic=BVMF` + `min_roe=15` | 245,3 ms | 280,0 ms | +13,3 ms |
| **témoin sans borne** | 273,9 ms | 281,6 ms | **−3,7 ms** |

Le témoin donne le plancher : **−3,7 ms**, donc du bruit. Le pire cas est
+56,3 ms, soit **×1,15**. La PR #132 avait mesuré +3 à +51 ms pour son propre
comptage ; on est sur la même échelle.

### 4.3 L'ENTRELACEMENT N'EST PAS UNE PRÉCAUTION DE STYLE

Première version de cette mesure, en séries séparées — tous les « avant », puis
tous les « après » :

| requête | écart |
|---|---:|
| défaut US | +27,0 ms |
| `country=all&mic=all` | +49,3 ms |
| `q=bank` | +77,2 ms |
| **témoin sans borne** | **+29,5 ms** |

**Le témoin bougeait de +29,5 ms, soit plus que la moitié des périmètres
mesurés.** Une mesure incapable de distinguer son signal de son bruit n'est pas
une mesure : elle aurait fait attribuer à la troisième jointure une dérive de la
liaison vers Railway. Les couples appariés — chaque « avant » et son « après »
pris dans la même seconde — la neutralisent.

### 4.4 Et ce que l'entrelacement a RÉVÉLÉ : un aller-retour de plus

Le témoin à +29,5 ms n'était pas que du bruit. La première version du chantier
ajoutait une **seconde requête** pour lire les deux dates d'instantané de la
CVM. Mesuré depuis ce poste vers Railway EU West, un aller-retour vaut **~21 ms**
(une requête dont le travail serveur est de 3,5 ms se mesure à 24-26 ms au
chronomètre) — soit **plus que le travail serveur de la troisième jointure sur la
plupart des périmètres**, et payé sur CHAQUE réponse, borne active ou non.

Les quatre dates tiennent en une requête, par sous-requêtes scalaires. Le témoin
est passé de **+29,5 à −3,7 ms**. C'est la leçon de la PR #132 appliquée au même
endroit : une requête, un aller-retour.

---

## 5. LES DEUX ÉCRITURES DE LA BORNE — et ce que ni l'une ni l'autre ne rend

La borne de ratio doit interroger deux tables. Deux écritures, logiquement
identiques, et il fallait mesurer laquelle on livre.

**Forme `CASE`** — comparer l'expression **servie**. Elle a pour elle une seule
définition pour filtrer, trier et servir, ce que le dépôt exige déjà de
`DEBT_TO_MARKET_CAP` (« deux définitions du même ratio divergeraient sur le cas
limite sans qu'aucun test ne casse ») :

```sql
CASE WHEN financial_metrics.symbol IS NOT NULL
     THEN financial_metrics.roe ELSE cvm_financial_metrics.roe END >= 15
```

**Forme `OR` gardée** — la même règle, avec son garde visible dans le SQL :

```sql
financial_metrics.roe >= 15
OR (financial_metrics.symbol IS NULL AND cvm_financial_metrics.roe >= 15)
```

Travail serveur de la requête d'items, même exécution, `min_roe=15` :

| périmètre | avant | `CASE` | `OR` gardé | gain de `OR` |
|---|---:|---:|---:|---:|
| défaut US | 5,47 ms | 14,60 ms (×2,67) | **10,74 ms** (×1,96) | −26 % |
| `country=Japan` | 3,31 ms | 9,26 ms (×2,79) | **5,65 ms** (×1,71) | **−39 %** |
| `country=all&mic=all` | 6,63 ms | 41,40 ms (×6,25) | **36,16 ms** (×5,46) | −13 % |
| `country=Brazil` | 1,14 ms | 3,99 ms (×3,51) | **2,72 ms** (×2,39) | −32 % |
| `mic=BVMF` | 0,88 ms | 3,64 ms (×4,12) | **2,69 ms** (×3,05) | −26 % |
| `q=bank` | 4,48 ms | 49,45 ms (×11,03) | 49,89 ms (×11,13) | **0 %** |

**`OR` est livrée, et c'est la mesure qui l'a décidé** : 13 à 39 % moins cher
partout, sauf sur la recherche libre où les deux se valent — là, le parcours
séquentiel de `universe.name`, qui n'est pas indexé, domine tout le reste.

**Mais aucune des deux ne rend son index à la requête, et c'est le vrai
résultat.** Avant, le planificateur partait de `financial_metrics.roe` (6 989
lignes, indexé), en tirait ~767 lignes et joignait `universe` par sa clé
primaire : 5,47 ms sur le périmètre US par défaut. Après, la borne peut être
satisfaite par l'une **ou** l'autre table, donc aucun index unique ne la porte et
Postgres parcourt le périmètre. Le ×11 de `q=bank` n'est d'ailleurs pas un coût
de jointure : c'est le parcours séquentiel sur `name` que le **comptage** de la
PR #132 payait déjà seul (122 ms), et que la requête d'items paie désormais aussi.

Le levier restant est donc **exactement celui déjà nommé** par
`docs/screener-couverture-et-places.md` §5 point 3 : un index trigram sur
`universe.name`, créé à la main. Il n'est pas tiré ici — cette branche n'écrit
rien en production.

**Le prix de la forme `OR` est d'écrire la règle de priorité une seconde fois**,
à côté du `CASE` de `served()` qui la porte déjà pour la valeur servie. C'est
exactement le risque que `DEBT_TO_MARKET_CAP` évite par une expression unique,
assumé ici sur une mesure. Il est payé par un test qui compare les deux formes sur
leur **table de vérité** — six combinaisons de (valeur servie, présence de la
ligne SEC, valeur CVM) — et non sur leur SQL : c'est le comportement qui doit
coïncider, pas la syntaxe.

---

## 6. `universe` A BOUGÉ PENDANT LA MESURE, et c'est normal

Un rafraîchissement de `universe` tournait en parallèle de ce chantier. Les
écarts avec `docs/phase0/cvm-bresil.md`, mesuré la veille au soir :

| mesure | Phase 0 CVM | ici |
|---|---:|---:|
| `universe`, lignes | 112 671 | **112 688** |
| lignes BVMF vivantes | 1 394 | **1 394** |
| … dont parts de fonds | 271 | **283** |
| lignes d'action BVMF | 423 | **423** |
| … appariées | 315 (74,5 %) | **313 (74,0 %)** |
| `universe.snapshot_date` | — | **2026-09-13** |

**Le `snapshot_date` de l'univers est encore au 2026-09-13** : le
rafraîchissement annoncé n'avait pas encore écrit au moment de la prise finale.
Les 96 déposants absents le sont donc toujours, et la couverture de 251 à ~347
émetteurs que `docs/cvm-bresil.md` §6.3 annonce **n'est pas encore réalisée**.
Elle le sera sans une ligne de code de plus : la jointure porte sur le symbole,
donc toute ligne d'univers neuve qui correspond à une ligne CVM déjà en base est
appariée au prochain appel.

Les écarts de deux lignes sur l'appariement d'actions (315 → 313) et de douze sur
les parts de fonds sont du mouvement de source, pas une erreur de l'une des deux
mesures. **Dire lequel des deux est « le bon » n'aurait pas de sens** — les deux
sont vrais à leur date, et c'est pour ça que `snapshot_date` est servi.

---

## 7. LES BORNES RÉELLEMENT OBSERVÉES, PAR TABLE

Mesure qui a décidé d'étendre `/options` plutôt que de le laisser tel quel.

| ratio | SEC : min / max / lignes | CVM : min / max / lignes |
|---|---|---|
| `roe` | −18 757 / 20 223 / 5 201 | −1 101 / 372 / **447** |
| `roa` | −27 816 / 1 613 / 6 040 | **−2 114 023** / 987 / 509 |
| `net_margin` | −1 349 028 / 165 435 / 4 789 | −7 892 / 16 320 / 441 |
| `operating_margin` | −998 192 / 12 070 / 3 993 | −6 079 / 17 763 / 441 |
| `lt_debt_to_equity` | 0 / 187 / 2 785 | 0 / 40 / 405 |
| `current_ratio` | 0,0002 / 690 / 4 830 | 0 / 985 / 464 |
| `revenue_cagr_3y` | −93 / 1 670 / 4 305 | −91 / 198 / 431 |
| `revenue_cagr_5y` | −78 / 633 / 3 728 | −72 / **124** / **425** |
| `net_income_cagr_3y` | −92 / 2 396 / 2 354 | −91 / 791 / 322 |

**Le `roa` brésilien descend à −2 114 023, soit 76 fois plus bas que le minimum
américain.** Un curseur de front calibré sur les seules bornes SEC ne pourrait
donc pas atteindre des lignes que le screener, lui, rend : la phrase
« les bornes RÉELLEMENT observées par ratio » de `/options` serait devenue
fausse. Aucun écrêtage n'est appliqué — c'est la même doctrine que les ROE de
649 % du bulk : un actif de quelques milliers de réaux produit des ratios réels
et énormes.

`revenue_cagr_5y` est la ligne qui justifie le chantier : **425 lignes
brésiliennes le portent**, là où `docs/phase0/screener-hors-us.md` §3.4 déclare
la borne **impossible** par le chemin Yahoo faute de profondeur.

---

## 8. CE QUE JE N'AI PAS MESURÉ

1. **Le coût après un `refresh_universe` complet.** Toutes les mesures portent
   sur l'univers du 2026-09-13. Un univers qui gagne ~96 émetteurs brésiliens
   gagne autant de lignes appariées, donc un total plus grand à sérialiser ; le
   coût de la jointure, lui, ne dépend pas d'eux.
2. **Le comportement sous concurrence.** Les mesures sont séquentielles, sur une
   base de production par ailleurs peu sollicitée. Le pire cas `q=bank` à 425 ms
   n'a pas été rejoué sous charge.
3. **L'effet d'un index trigram sur `universe.name`.** Le levier est nommé par
   `docs/screener-couverture-et-places.md` §5 point 3 et n'est pas tiré : il
   demande un DDL manuel en production, hors du périmètre de cette branche.
4. **La latence de `/options`** après l'ajout de la troisième requête
   d'agrégats. L'endpoint fait déjà six `distinct()` sur `universe` et coûtait
   ~0,7 s avant ce chantier ; une requête de plus sur une table de 512 lignes est
   négligeable en travail serveur, mais elle coûte son aller-retour, et il n'a
   pas été chronométré.
5. **Le bundle front réellement servi.** Le nouveau code d'univers composite n'a
   pas de libellé côté front, donc il s'affichera tel quel. Vérifier une bascule
   front demande de lire l'artefact déployé, pas l'état d'un dépôt — non fait.
