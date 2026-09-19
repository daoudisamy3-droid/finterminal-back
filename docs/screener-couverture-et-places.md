# Le screener dit COMBIEN il n'a pas pu mesurer, et `exchange` désigne enfin une place

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la décision. Les mesures qui la fondent sont dans
> `docs/phase0/screener-couverture-places.md`.

**Date** : 2026-09-19. **Branche** : `fix/screener-couverture-et-places`.
**Périmètre** : `app/routes/screener.py`, la description de l'outil MCP
`screener`, et les tests. **Aucune écriture en base, aucune ingestion touchée** —
`scripts/` est le périmètre d'un autre chantier.

Trois constats, deux corrigés, un mesuré et laissé en place à dessein.

---

## 1. Ce qui change, en une page

| | avant | après |
|---|---|---|
| `financial_filters` | `applied`, `universe`, `note` | **+ `rows_without_metrics_in_scope`** (additif) |
| `country=Japan&min_piotroski=7` | `total: 0`, rien d'autre | `total: 0` **et 5 586 lignes sur 5 617 n'avaient aucune métrique** |
| `exchange=LSE` | **0** | **533** ; `&country=all` → **2 697** |
| 77 codes `exchange` sur 84 | rendaient 0 | rendent leur place |
| `universe.delisted` | faux sur `RPS.L` | **inchangé**, ampleur mesurée, backlog |
| code HTTP | 200 | **200**, dans tous les cas |

**Aucune version de clé de cache n'est bumpée, et c'est délibéré.** `/screener`
est servi à 100 % depuis Postgres : aucun de ses payloads n'est caché, et le
module ne porte aucune `*_SHAPE_VERSION`. La règle du dépôt est de bumper les
payloads dont le contenu change **et seulement ceux-là** ; inventer une constante
ici prétendrait protéger un cache qui n'existe pas.

---

## 2. Le chiffre qui manquait : `rows_without_metrics_in_scope`

### 2.1 Le défaut

La note de `financial_filters` disait déjà que les bornes financières ne
couvrent que les déposants SEC. **Elle disait que ça arrive, pas à quel point.**
Mesuré : au Japon, **5 586 lignes sur 5 617 (99,4 %)** n'ont aucune métrique.
`country=Japan` plus un filtre Piotroski rend donc **zéro**, et le zéro se lit
« aucune société japonaise ne franchit ce seuil » — ce qui est faux.

Le même `total: 0` porte deux faits opposés, et rien ne les séparait :

- **zéro de couverture** — `country=Germany&min_roe=0` rend 0 sur un périmètre
  dont 100 % n'a aucune métrique : la question n'a pas pu être posée ;
- **zéro de critère** — `min_roe=99` sur le périmètre US rend 0 sur 33 lignes
  dont 22 ont été **mesurées** puis écartées sur leur mesure.

### 2.2 La décision

Un champ **additif** dans `financial_filters`, nommé pour ce qu'il mesure :

```json
"financial_filters": {
  "applied": ["min_piotroski"],
  "universe": "sec_xbrl_filers_us",
  "rows_without_metrics_in_scope": 5586,
  "note": "…"
}
```

Le nom de la Phase 0 est **gardé**, parce qu'il est exact : ce sont bien les
lignes *du périmètre* qui sont *sans métriques*. Les trois clés existantes gardent
leur nom et leur sens ; un consommateur qui ne lit pas la nouvelle ne voit aucune
différence.

**Ce qu'il compte** : les lignes qui satisfont **tous les filtres catégoriels**
(recherche, pays, place, secteur, industrie, catégorie de capitalisation,
radiation, SIC) et qui n'ont de ligne **ni dans `financial_metrics` ni dans
`discovery_metrics`** — donc celles auxquelles **aucune** borne financière ne
pouvait s'appliquer.

**Ce qu'il ne compte pas** : les lignes écartées *par* la borne. Une ligne à
`roe = 3 %` qui échoue à `min_roe=15` n'y est pas, et ne doit pas y être — elle a
été mesurée. C'est une propriété vérifiable et elle est verrouillée par test : le
chiffre **ne bouge pas** quand on serre le seuil (`min_roe=0` et `min_roe=99`
rendent le même comptage) et il **bouge** quand on resserre le périmètre
catégoriel (`sector=Energy` le fait passer de 11 à 7 sur la fixture). Un compteur
qui suivrait le total serait un second total, pas une mesure de couverture.

> **Mise à jour du 2026-09-19** : elles sont **TROIS** depuis
> `feat/screener-bresil`, qui a joint `cvm_financial_metrics`
> (`docs/screener-bresil.md` §5). Le compteur change de valeur sur les périmètres
> brésiliens — `country=Brazil` passe de 1 202 à **880** — et **pas d'un iota au
> Japon ni sur le défaut US** : les 5 586 de ce document restent exacts. Sa
> définition, elle, n'a pas bougé.

**Les DEUX tables, pas seulement `financial_metrics`.** Cinq bornes
(`min_market_cap`, `min_piotroski`, `min_altman_z2`, `min_roic`,
`min_insider_*`) lisent `discovery_metrics`. Les deux jeux de symboles sont
identiques aujourd'hui — 6 989 lignes chacun, **zéro** symbole de découverte
absent des métriques — donc la seconde condition est gratuite en résultat comme en
coût, et elle reste juste le jour où les deux ingestions divergeront. S'appuyer
sur l'égalité mesurée serait s'appuyer sur un **invariant d'ingestion**, pas sur
le schéma.

### 2.3 `null` et pas `0`, et seulement quand une borne est active

Le champ vaut `null` sans borne active, comme la note. Zéro se lirait « aucune
ligne du périmètre n'est sans métrique », c'est-à-dire **l'inverse de la vérité**
sur le périmètre par défaut, où 2 032 lignes sur 7 309 (27,8 %) n'en ont aucune.
Ce n'est donc pas un champ « hors US » : plus d'un quart du périmètre par défaut
est hors de portée de toute borne financière.

La seconde raison est le coût : sans borne, le comptage répondrait à une question
que personne n'a posée, pour jusqu'à 41 ms de travail serveur.

### 2.4 LE 200 EST GARDÉ — ce n'était pas un candidat au refus

Un 409 ou un 422 aurait jeté des résultats justes. `country=Japan&min_roe=15`
rend **9 lignes réelles**, correctement filtrées, et `country=Japan&min_piotroski=7`
en rend 0 : **c'est la même requête**. On ne peut pas refuser l'une sans refuser
l'autre. Et la requête est bien formée : 422 est pour un corps invalide, 404 pour
une ressource qui n'existe pas, 200 pour une réponse partielle **qui se nomme** —
la même famille que `history_sampling: "weekly_last"` et `coverage.gaps`.

### 2.5 Le coût, mesuré avant de livrer — et la mesure a changé la forme du code

Le brief interdisait de livrer un champ qui double la latence. Les deux comptes
ont des **sélectivités opposées** : le total part de l'index de la borne
(≤ 6 989 lignes de `financial_metrics`), le comptage part du **parcours du
périmètre dans `universe`** — 112 671 lignes, table de 187 Mo, et `name` non
indexé. Deux requêtes séparées parcourent donc deux fois ce périmètre.

D'où **une seule requête portant deux `count(*) FILTER (WHERE …)`**. Travail
serveur ajouté au seul total, mesuré par `EXPLAIN (ANALYZE)` :

| périmètre | deux requêtes | **une requête** |
|---|---:|---:|
| défaut US + `min_roe=15` | +9,67 ms | **+4,97 ms** |
| `country=Japan` + `min_roe=15` | +7,76 ms | **+3,39 ms** |
| `country=all&mic=all` + `min_roe=15` | +41,33 ms | **+38,63 ms** |
| `q=bank` + `min_roe=15` | +125,62 ms | **+51,24 ms** |

Une requête, un parcours, un aller-retour : **jamais plus chère, et 2,5 fois
moins chère sur le pire cas** — la recherche libre, où deux parcours séquentiels
au lieu d'un doublent le poste dominant.

**Le total est identique**, et c'est vérifié et non relu : `count(*) FILTER`
applique les mêmes prédicats avec la même logique à trois valeurs, `NULL` compris,
et les six périmètres mesurés rendent le même total dans les deux formes.

Et la mesure qui répond vraiment à la contrainte, **par la route**, en remplaçant
le seul point d'entrée du comptage par la version d'avant et en rejouant les
mêmes requêtes HTTP :

| requête | avant | après | écart |
|---|---:|---:|---:|
| défaut US + `min_roe=15` | 229,6 ms | 231,7 ms | +2,1 ms |
| `country=Japan` + `min_roe=15` | 200,7 ms | 205,6 ms | +4,9 ms |
| `country=Japan` + `min_piotroski=7` | 193,3 ms | 193,5 ms | +0,3 ms |
| `country=all&mic=all` + `min_roe=15` | 217,1 ms | 240,9 ms | +23,8 ms |
| `q=bank` + `min_roe=15` | 203,6 ms | 236,6 ms | **+32,9 ms (1,16x)** |
| témoin sans borne (chemin inchangé) | 241,0 ms | 248,0 ms | +7,0 ms |

**Pire cas +16 %**, et le témoin donne le plancher de bruit : **±7 ms**. Les trois
premières lignes sont donc dans le bruit. Loin du doublement interdit — la route
ne paie pas que son comptage.

**Un piège de méthode, nommé parce qu'il a failli produire un faux vert** : le
témoin « même périmètre **sans** borne » ne vaut rien comme avant/après. Sans
borne, la requête d'items porte sur un périmètre plus large, donc trie et
sérialise autre chose — mesuré, `country=all&mic=all` sans borne prend 283 ms
contre 241 ms avec borne **et** comptage. Le témoin est plus LENT que le cas
mesuré. En conclure « le comptage est gratuit » aurait été faux. Le seul
avant/après honnête remplace l'implémentation et garde tout le reste constant.

Deux leviers restent disponibles et **non tirés** : un index couvrant ou trigram
sur `universe` ramènerait le pire cas au niveau des autres, mais `create_all`
n'ajoute pas d'index à une table existante — donc DDL à la main sur la
production, et ce chantier n'écrit rien. Un cache Redis a été écarté :
`/screener` n'a aucune dépendance Redis, et introduire une clé pour 40 ms
ajouterait une constante de version, un TTL à justifier et un mode dégradé à
penser.

---

## 3. `exchange` désigne une place, donc il lève le défaut de place

### 3.1 La cause réelle — aucune des trois hypothèses du brief

Le brief proposait la liste blanche de MIC, la confusion `exchange`/`mic`, ou un
défaut de filtre. **C'est une quatrième, et les mesures la désignent sans
ambiguïté : un défaut de PLACE survivait à une désignation de PLACE.**

- **Pas un défaut de filtre** : le SQL portait bien `universe.exchange = 'LSE'`,
  et 3 391 lignes le satisfont.
- **Pas la liste blanche** : comme défaut de découverte sectorielle elle est
  juste, et `docs/non-us-coverage.md` l'argumente. Elle est simplement
  **disjointe de `XLON`**, donc la conjonction ne pouvait rien rendre quoi que
  porte la base. Un zéro d'arithmétique ensembliste, pas un zéro de données.
- **Pas la confusion de colonnes** — mais elle est bien là, et **dans le constat
  lui-même** : cf. §3.2.

Preuve par les configurations mesurées : `exchange=LSE&country=all` rend **0**
(le défaut de MIC suffit au zéro) ; `exchange=LSE&mic=all` rend **533**.

**Ce n'était pas le cas de Londres** : **77 des 84 codes `exchange` rendaient
zéro** avec `exchange=` seul, soit **92 236 lignes vivantes inatteignables**. Les
7 qui fonctionnaient sont exactement les codes des places américaines, pour
lesquels la clause était **redondante**.

### 3.2 Les deux nombres qu'on lit l'un pour l'autre

`exchange = 'LSE'` fait **3 391** lignes. `mic = 'XLON'` en fait **4 177** — soit
`LSE` (3 391) **plus `IOB`** (786). Le brief annonce « 4 177 lignes portent
`exchange=LSE` » : c'est le compte de la colonne voisine, et c'est la troisième
fois que ces deux colonnes se confondent dans ce dépôt. `docs/non-us-coverage.md`
disait « 84 places avec leur MIC », ce qui en fait **84 codes pour 71 MIC**, plus
347 lignes qui portent un code sans MIC.

La cardinalité, mesurée : **aucun code `exchange` ne porte deux MIC** ; quatre MIC
portent plusieurs codes (`OTCM` 7, `XNAS` 3, `XLON` 2, `XNSE` 2). La relation
`exchange → mic` est donc **fonctionnelle**, et un code `exchange` est une
désignation de place **strictement plus fine** qu'un MIC.

### 3.3 La décision

**Un `exchange` explicite lève le défaut de liste blanche US, exactement comme un
`mic` explicite lève le sien.** Trois conséquences, toutes assumées et nommées :

1. **La non-régression est structurelle, pas relue.** Un code ne portant qu'un
   seul MIC, la clause de liste blanche est soit entièrement redondante (code
   d'une place US) soit entièrement excluante. La lever ne peut qu'**ajouter** des
   lignes aux codes non US, jamais en retirer ni en changer un seul aux codes US.
   Vérifié par la route sur la production : `NMS` rend 3 852 avant comme après,
   `NYQ` 2 361 avant comme après.
2. **`exchange=all` ne lève rien.** Le sentinel neutralise **son** filtre, il ne
   DÉSIGNE aucune place. S'il levait le défaut, écrire « toutes les places » ferait
   passer le screener de 7 309 lignes américaines à 102 268 lignes mondiales sans
   qu'aucun paramètre n'ait nommé une place. Vérifié : `exchange=all` rend 7 309,
   comme le défaut.
3. **Le défaut `country=United States` RESTE**, et c'est le point à connaître
   avant de s'en étonner. `exchange=LSE` rend **533** lignes — des sociétés de
   siège américain cotées à Londres — et pas 2 697. C'est exactement ce que rend
   déjà `mic=XLON` (572). Chaque paramètre explicite lève le défaut de **son**
   axe ; le pays du siège est un autre axe que la place. Faire lever les deux par
   `exchange` l'aurait rendu **plus permissif que `mic`**, pour deux paramètres
   qui désignent la même chose. **Tout Londres s'écrit
   `exchange=LSE&country=all`**, et la description du paramètre le dit.

Vérifié par la route, sur la production :

| requête | avant | après |
|---|---:|---:|
| `exchange=LSE` | 0 | **533** |
| `exchange=LSE&country=all` | 0 | **2 697** |
| `exchange=FRA&country=all` | 0 | **10 503** |
| `exchange=JPX&country=all` | 0 | **2 888** |
| `exchange=IOB&country=all` | 0 | **764** |
| `exchange=NMS` / `exchange=NYQ` / `exchange=all` / `mic=XLON` | 3 852 / 2 361 / 7 309 / 572 | **identiques** |

Contrôle de cohérence : 2 697 (`LSE`) + 764 (`IOB`) = **3 461**, exactement le
`mic=XLON&country=all` mesuré indépendamment.

Cela ferme le **point ouvert n° 6** de `docs/non-us-coverage.md` et l'**entrée 4**
du backlog.

---

## 4. `universe.delisted` est faux — et je n'ai PAS inventé de règle

C'est le constat que le brief désignait comme le plus piégeux. Il l'est, et pour
une raison que la mesure a révélée et que je n'attendais pas.

### 4.1 L'origine est l'AMONT, et c'est décisif

Trois fichiers de `JerBouma/FinanceDatabase` comparés ligne à ligne à notre
base : **zéro désaccord sur 11 623 symboles communs** (`LSE.csv` 3 391,
`NMS.csv` 7 043, `GER.csv` 1 189). `_as_bool` est fidèle, l'ingestion ne perd
rien, et `RPS.L` est `delisted = False` **chez FinanceDatabase**.

Et `XLNX` aussi — Xilinx, racheté par AMD, radié en février 2022, une ligne du
NASDAQ. **Le défaut n'est donc pas un défaut hors US**, contrairement à ce que le
seul cas `RPS.L` suggérait.

### 4.2 Un SECOND défaut, celui-là bien à nous

`TWTR` est **absent** de `NMS.csv` amont et **présent** dans notre base. La
source **retire** des lignes ; notre upsert n'en supprime aucune. `universe`
n'est donc pas un miroir du dataset, c'est son **cumul** : une ligne disparue de
l'amont y reste indéfiniment, figée sur sa dernière valeur connue.

Le correctif appartient à `scripts/refresh_universe.py`, **hors du périmètre de
ce chantier**, et il demande un arbitrage non mesuré : supprimer les absents
perdrait les symboles qui ont simplement changé de fichier ; les marquer radiés
serait **inventer un verdict** à partir d'une absence. Inscrit au backlog.

### 4.3 L'ampleur, sur échantillon reproductible

Deux graines (`setseed` 0,42 et 0,77), 30 lignes par strate et par graine,
**578 appels Yahoo, zéro HTTP 429**.

| strate | population | échantillon | résultat | IC 95 % |
|---|---:|---:|---|---|
| `delisted=TRUE`, XNYS+XNAS | 3 788 | 60 | **2 cotent encore** (3,3 %) | [0,9 % ; 11,4 %] |
| `delisted=TRUE`, XLON | 716 | 60 | **3 cotent encore** (5,0 %) | [1,7 % ; 13,7 %] |
| `delisted=FALSE`, XNYS+XNAS | 8 647 | 60 | **11 sans aucune clôture** (18,3 %) | [10,6 % ; 29,9 %] |
| `delisted=FALSE`, XLON hors lignes internationales | 1 608 | 60 | **15 sans aucune clôture** (25,0 %) | [15,8 % ; 37,2 %] |

Ordres de grandeur, pas comptes : ~1 580 et ~402 lignes marquées vivantes sans
série de prix ; ~126 et ~36 marquées radiées qui cotent encore.

### 4.4 Pourquoi aucune règle n'est défendable — trois raisons mesurées

**1. « Cote encore » n'est pas une preuve : c'est une réattribution de symbole.**
Les deux cas de la strate 1, nommément : `LB` porte « L Brands, Inc. » et ce qui
cote sous `LB` aujourd'hui est **LandBridge Company** ; `VG` porte « Vonage
Holdings Corp. » et ce qui cote est **Venture Global**. Un symbole est un
emplacement de cotation, pas un émetteur. C'est **exactement** le défaut que le
dépôt documente déjà pour FINRA (`GORO`, passé de Gold Resource à Goldgroup
Mining entre deux cycles). La règle « cote encore ⇒ le drapeau est faux »
produirait donc des **titres vivants marqués radiés** — le sens que le brief
désigne comme le pire.

**2. « Aucune clôture » est binaire, donc ne discrimine pas.** Sur les 120 lignes
marquées vivantes, **aucune** ne rend une dernière clôture de plus de deux ans :
Yahoo sert des points récents, ou rien. L'âge de la dernière clôture ne porte
aucune information, et « muet » confond deux causes que l'échantillon montre côte
à côte — de vraies radiations (Meggitt `MGGT.L`, Sanne `SNN.L`, Leaf Group
`LEAF`, Raven Property `RAVP.L`, Score Media `SCR`) et des instruments qui ne
sont pas des actions ordinaires (obligations `GECCN`, bons `KCAC-WT`,
préférentielle `CLNY-PI`, units de SPAC `PV-UN`, depositary shares `FITBM`). Les
18,3 % et 25,0 % sont donc un **majorant**.

**3. Aucune contradiction entre nos propres champs n'est disponible** — le seul
type de signal que la doctrine autorise à signaler. Mesuré : **zéro** des 10 403
lignes radiées a une ligne dans `discovery_metrics`, la seule table à porter un
prix daté. Il n'y a rien à recouper en interne, dans aucun sens.

### 4.5 La décision : le champ est laissé TEL QUEL

Le corriger demanderait une seconde source de cotation sur 102 268 lignes,
c'est-à-dire exactement l'appel en masse que `docs/phase0/screener-hors-us.md` a
chiffré à 4 heures et 327 000 requêtes, et refusé. Un titre radié affiché comme
vivant est un défaut ; un titre vivant marqué radié serait pire, et la seule
règle disponible produirait précisément celui-là.

Ce que ce chantier livre à la place : **l'ampleur, l'origine et la carte de la
confiance**. La part de lignes radiées va de **32,4 % sur `XNAS`** et 26,6 % sur
`XNYS` à **0,1 % sur `XSHE` et `XSHG`** : la source suit les places
anglo-saxonnes et ne suit quasiment pas la Chine continentale. Ce n'est pas une
règle de correction, c'est ce qu'il faut savoir avant de lire le champ — et ça
explique pourquoi le taux d'échec hors US mesuré par
`docs/phase0/screener-hors-us.md` §2.4 est un majorant.

L'entrée 3 du backlog est **précisée** — origine tranchée, ampleur chiffrée,
second défaut nommé — et reste **ouverte**.

---

## 5. Ce qui reste ouvert

1. **`universe.delisted`**, backlog entrée 3. Ce qui manque n'est plus le volume
   (mesuré) mais une **source de radiation** qui ne soit pas un prix, puisque le
   prix est confondu par la réattribution de symbole.
2. **L'univers ne se purge jamais** (§4.2), backlog. Dans
   `scripts/refresh_universe.py`, hors périmètre.
3. **Le pire cas de latence du comptage** (+51 ms serveur sur la recherche
   libre) tient à l'absence d'index sur `name`. Le levier est un index créé à la
   main ; c'est la même réserve que celle déjà posée sur la recherche par nom.
4. **Le défaut `country=United States` sur une place étrangère** (§3.3, point 3).
   `exchange=LSE` rendant 533 lignes de siège américain est cohérent avec `mic`,
   mais un utilisateur qui cherche Londres veut probablement les 2 697. Le
   trancher demanderait de changer aussi le comportement de `mic`, donc un
   contrat déjà servi : pas dans ce chantier.
5. **Le front** affiche `financial_filters` depuis sa PR #61 ; le nouveau champ
   est additif et un consommateur qui l'ignore ne voit aucune différence. **Non
   vérifié sur le bundle réellement servi** — et la leçon de la clé partagée
   s'applique : vérifier une bascule front, c'est lire l'artefact déployé, pas
   l'état d'un dépôt.
