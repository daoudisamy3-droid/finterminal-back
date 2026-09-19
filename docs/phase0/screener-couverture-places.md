# Mesures — couverture servie, colonnes de place, et fiabilité de `delisted`

**Date des mesures** : 2026-09-19. **Base** : `universe` au snapshot du
2026-09-06, lue sur la base de **production en lecture seule**
(`SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY`, ou
`default_transaction_read_only = on` sur la connexion selon le script).
**Branche** : `fix/screener-couverture-et-places`.

**Aucune écriture en base : aucun `INSERT`, aucun `UPDATE`, aucun DDL.** Les
scripts ouvrent leur propre connexion plutôt que d'appeler `app.db.init_db`,
dont le `create_all` toucherait le schéma.

**Appels sortants émis par toutes ces mesures : 578 vers Yahoo** (deux graines
de 289) et **3 vers `raw.githubusercontent.com`**. Aucun HTTP 429.

> `CLAUDE.md` n'est pas versionné. Ce fichier porte les MESURES ; la décision
> qu'elles fondent est dans `docs/screener-couverture-et-places.md`.

---

## 0. Inventaire — les dénominateurs, revérifiés

Le brief demandait de ne reprendre aucun chiffre sans le revérifier. Deux ont
bougé, et l'un des deux est la cause d'un malentendu qui traîne depuis deux
chantiers.

| mesure | valeur |
|---|---:|
| `universe`, lignes | **112 671** |
| dont `delisted = true` | 10 403 |
| dont `delisted = false` | 102 268 |
| dont `delisted IS NULL` | **0** |
| `financial_metrics`, lignes | 6 989 |
| `discovery_metrics`, lignes | 6 989 |
| symboles de `discovery_metrics` absents de `financial_metrics` | **0** |
| valeurs distinctes d'`exchange` | **84** |
| valeurs distinctes de `mic` | **71** |
| lignes avec un `exchange` et **aucun** MIC | 347 |

Taille des trois tables, index compris (`pg_total_relation_size`) :
`universe` **187 Mo**, `discovery_metrics` 8 504 ko, `financial_metrics`
6 368 ko. Les 187 Mo sont portés par `summary` (705 caractères en moyenne) et
c'est ce qui rend un parcours séquentiel de `universe` coûteux — cf. §3.

Index présents sur `universe` : `symbol` (clé primaire), `country`, `delisted`,
`exchange`, `industry`, `market_cap`, `mic`, `sector`. **`name` n'est pas
indexé**, ce que le dépôt savait déjà ; c'est le seul filtre qui force un
parcours séquentiel, et il décide du pire cas du §3.

---

## 1. `exchange=LSE` rendait zéro — la cause, et ce n'est aucune des trois
## hypothèses du brief

Le brief proposait trois causes : la liste blanche de MIC, la confusion entre
`exchange` et `mic`, ou un défaut de filtre. **C'est une quatrième**, et les
mesures l'établissent sans ambiguïté.

### 1.1 Ce n'est pas un défaut de filtre

Le filtre compare la bonne colonne à la bonne valeur. Le SQL émis pour
`exchange=LSE` portait bien `universe.exchange = 'LSE'`, et la base porte bien
des lignes qui le satisfont :

| mesure | valeur |
|---|---:|
| lignes `exchange = 'LSE'` | **3 391** |
| dont vivantes | 2 697 |
| lignes `mic = 'XLON'` | **4 177** |
| lignes `mic = 'LSE'` | **0** |
| lignes `exchange = 'XLON'` | **0** |

### 1.2 Ce n'est pas non plus la confusion de colonnes — mais elle est réelle,
### et elle est DANS LE CONSTAT

**Le brief dit « 4 177 lignes le portent ». C'est le compte de `mic = 'XLON'`,
pas celui d'`exchange = 'LSE'`.** L'écart est de 786 lignes :

| MIC | codes `exchange` portés | lignes |
|---|---|---:|
| `OTCM` | `PNK` 11 747, `OID` 7, `OQB` 6, `NAE` 1, `OBB` 1, `OEM` 1, `OQX` 1 | 11 764 |
| `XNAS` | `NMS` 7 043, `NCM` 958, `NGM` 271 | 8 272 |
| **`XLON`** | **`LSE` 3 391, `IOB` 786** | **4 177** |
| `XNSE` | `NSE` 1 930, `NSI` 25 | 1 955 |

Et dans l'autre sens : **zéro code `exchange` ne porte plus d'un MIC.** La
relation `exchange → mic` est donc **fonctionnelle**, et c'est cette propriété
qui rend le correctif du §1.4 démontrablement sans régression.

`docs/phase0/screener-hors-us.md` §1.5 avait déjà nommé le piège — « 84 codes
`exchange` pour 71 MIC, deux colonnes » — et le constat du défaut LSE l'a
reconduit une troisième fois en attribuant à `exchange = 'LSE'` le compte de
`mic = 'XLON'`. Les deux nombres à retenir : **`exchange = 'LSE'` fait 3 391
lignes, `mic = 'XLON'` en fait 4 177.**

### 1.3 La cause : un défaut de PLACE survivait à une désignation de PLACE

Les quatre configurations, mesurées en SQL sur la production :

| requête | total avant |
|---|---:|
| `exchange=LSE` (défauts : `country=United States` **et** `mic IN` liste blanche US) | **0** |
| `exchange=LSE&country=all` (le défaut de MIC reste) | **0** |
| `exchange=LSE&mic=all` (le défaut de pays reste) | 533 |
| `exchange=LSE&mic=all&country=all` | 2 697 |
| `mic=XLON` (le défaut de pays reste) | 572 |
| `mic=XLON&country=all` | 3 461 |

**Le zéro venait du défaut de MIC à lui seul** : la liste blanche
(`XNYS, XNAS, XASE, ARCX, BATS`) est **disjointe de `XLON`**, donc la
conjonction `exchange = 'LSE' AND mic IN (liste US)` ne pouvait rien rendre,
quoi que porte la base. Ce n'est pas un zéro de données, c'est un zéro
d'arithmétique ensembliste.

La liste blanche n'est pas fautive : comme défaut de découverte sectorielle,
elle est juste, et `docs/non-us-coverage.md` l'argumente. Ce qui était fautif,
c'est qu'un paramètre nommant une PLACE ne levait pas le défaut de PLACE, là où
`mic` levait le sien.

### 1.4 Ce n'était pas le cas particulier de Londres

| mesure | valeur |
|---|---:|
| codes `exchange` vivants | 84 |
| **codes rendant ZÉRO avec `exchange=<code>` seul** | **77** |
| **lignes vivantes inatteignables par `exchange=` seul** | **92 236** |

Les 7 codes qui fonctionnaient sont exactement ceux des places américaines
(`NMS`, `NYQ`, `ASE`, `NCM`, `NGM`, et les codes d'ARCX/BATS) : pour eux, la
clause de liste blanche était **redondante**, puisque leur unique MIC y figure.

Extrait de la mesure par code, sur les lignes vivantes :

| `exchange` | lignes | dont MIC US | dont siège US | rendues par `exchange=` seul, avant |
|---|---:|---:|---:|---:|
| `PNK` | 10 868 | 0 | 4 323 | **0** |
| `FRA` | 10 503 | 0 | 2 477 | **0** |
| `STU` | 8 330 | 0 | 2 251 | **0** |
| `NMS` | 5 035 | 5 035 | 3 852 | 3 852 |
| `NYQ` | 3 057 | 3 057 | 2 361 | 2 361 |
| `JPX` | 2 888 | 0 | 12 | **0** |
| **`LSE`** | **2 697** | **0** | **533** | **0** |
| `ASX` | 1 651 | 0 | 38 | **0** |
| `SAO` | 1 394 | 0 | 492 | **0** |

**La non-régression est structurelle, pas relue.** Un code `exchange` ne portant
qu'un seul MIC, la clause de liste blanche est soit **entièrement redondante**
(code d'une place US) soit **entièrement excluante** (toute autre place). La
lever ne peut donc qu'ajouter des lignes aux codes non US, et ne peut rien
changer aux codes US. Vérifié par la route (§1.5) : `NMS` rend 3 852 avant comme
après, `NYQ` 2 361 avant comme après.

### 1.5 Après correctif — vérifié PAR LA ROUTE sur la base de production

Faute de Postgres local (ni docker ni service sur ce poste), le contrôle a été
fait en appelant la **vraie route** avec `get_db` branché sur la production en
lecture seule, donc avec le vrai SQL, les vraies 112 671 lignes et Pydantic
compris.

| requête | avant | après |
|---|---:|---:|
| `exchange=LSE` | 0 | **533** |
| `exchange=LSE&country=all` | 0 | **2 697** |
| `exchange=FRA&country=all` | 0 | **10 503** |
| `exchange=JPX&country=all` | 0 | **2 888** |
| `exchange=IOB&country=all` | 0 | **764** |
| `exchange=all` | 7 309 | **7 309** |
| `exchange=NMS` | 3 852 | **3 852** |
| `exchange=NYQ` | 2 361 | **2 361** |
| `mic=XLON` | 572 | **572** |

Contrôle de cohérence sur les deux codes de XLON : 2 697 (`LSE`) + 764 (`IOB`)
= **3 461**, exactement le `mic=XLON&country=all` du §1.3.

### 1.6 Le défaut de pays RESTE, et c'est un choix qui se lit

`exchange=LSE` rend **533** lignes et non 2 697 : des sociétés de **siège
américain** cotées à Londres. C'est exactement ce que rend déjà `mic=XLON`
(572, l'écart étant les lignes `IOB`).

Chaque paramètre explicite lève le défaut de **son** axe. Faire lever les deux
défauts par `exchange` l'aurait rendu **plus permissif que `mic`**, pour deux
paramètres qui désignent la même chose — et aurait demandé de changer aussi le
comportement de `mic`, donc un contrat déjà servi. Tout Londres s'écrit
`exchange=LSE&country=all`, et la description du paramètre le dit.

Pays de siège des 3 391 lignes `exchange = 'LSE'`, qui montrent pourquoi le
défaut de pays n'est pas anodin : Royaume-Uni 1 149, **États-Unis 652**, inconnu
382, France 111, Irlande 108, Suisse 104, Canada 96, Suède 93, Allemagne 82,
Italie 55.

---

## 2. Le chiffre qui manquait — combien la borne a écarté faute de donnée

### 2.1 Le cas du brief, revérifié

| `country=Japan`, lignes vivantes, toutes places | valeur |
|---|---:|
| total | **5 617** |
| avec une ligne dans `financial_metrics` | 31 |
| **sans aucune ligne dans `financial_metrics`** | **5 586** |
| avec une ligne dans `discovery_metrics` | 31 |
| **sans ligne dans NI l'une NI l'autre** | **5 586** |
| avec un `roe` non nul | 26 |
| avec un `piotroski` non nul | 23 |
| `+ min_roe=15` — ce que le screener rend | **9** |
| `+ min_piotroski=7` | **0** |
| `+ min_piotroski=0`, la borne la plus permissive | 23 |

**5 586 sur 5 617, soit 99,4 %**, confirmé. Et le cas nommé par le brief est
exact : `country=Japan` plus un filtre Piotroski rend **zéro**.

Les deux zéros que le champ sépare : `min_piotroski=7` rend 0 sur un périmètre
dont 99,4 % n'a pas pu être interrogé ; `min_piotroski=0` rend 23, c'est-à-dire
**toutes** les lignes japonaises qui portent un score. Le total ne distinguait
pas « le critère est rare » de « la question n'a pas pu être posée ».

### 2.2 Le champ est utile sur le périmètre par défaut aussi

| périmètre par défaut (`country=United States` + liste blanche US), vivantes | valeur |
|---|---:|
| total | **7 309** |
| **sans ligne dans NI l'une NI l'autre** | **2 032** (27,8 %) |
| avec un `roe` non nul | 3 823 |

Ce n'est donc pas un champ « hors US » : plus d'un quart du périmètre par défaut
est hors de portée de toute borne financière.

### 2.3 Ce que le champ compte, et ce qu'il ne compte pas

Les lignes qui satisfont **tous les filtres catégoriels** (recherche, pays,
place, secteur, industrie, catégorie de capitalisation, radiation, SIC) et qui
n'ont de ligne **ni dans `financial_metrics` ni dans `discovery_metrics`**.

Ce n'est **pas** le nombre de lignes écartées par la borne. Une ligne qui porte
un `roe` de 3 % et échoue à `min_roe=15` n'y est pas, et ne doit pas y être :
elle a été mesurée, puis écartée **sur sa mesure**. Propriété vérifiable, et
verrouillée par test : le chiffre ne bouge pas quand on serre le seuil
(`min_roe=0` et `min_roe=99` rendent le même comptage), et il bouge quand on
resserre le périmètre catégoriel.

Les **deux** tables, et pas seulement `financial_metrics` : cinq bornes
(`min_market_cap`, `min_piotroski`, `min_altman_z2`, `min_roic`,
`min_insider_*`) lisent `discovery_metrics`. Les deux jeux de symboles sont
identiques aujourd'hui — 6 989 lignes chacun, **zéro** symbole de découverte
absent des métriques — donc la seconde condition est gratuite en résultat comme
en coût, et elle reste juste le jour où les deux ingestions divergeront.
S'appuyer sur l'égalité mesurée serait s'appuyer sur un invariant d'ingestion,
pas sur le schéma.

---

## 3. LE COÛT DU COMPTAGE — mesuré avant livraison, pas supposé

Le brief posait deux contraintes : mesurer le coût, et ne pas doubler la latence
du screener. Les deux sont tenues, et la mesure a **changé la forme** de
l'implémentation.

### 3.1 Pourquoi le comptage n'est pas gratuit

Les deux comptes ont des **sélectivités opposées**. Le total part de la borne,
donc de l'index de `financial_metrics` (≤ 6 989 lignes) et remonte vers
`universe` ; le comptage part de `fm.symbol IS NULL`, donc du **parcours du
périmètre catégoriel dans `universe`** — 112 671 lignes dans une table de
187 Mo. Le plan mesuré sur le pire cas le montre : les anti-jointures coûtent
~3 ms, le `Seq Scan on universe` **115 ms**.

### 3.2 Trois variantes, travail SERVEUR mesuré

`EXPLAIN (ANALYZE)`, médiane de trois exécutions par variante.

| périmètre | V0 total seul | V1 deux requêtes | **V2 une requête `FILTER`** |
|---|---:|---:|---:|
| défaut US + `min_roe=15` | 4,22 ms | 13,89 ms (**+9,67**) | 9,20 ms (**+4,97**) |
| `country=Japan` + `min_roe=15` | 3,12 ms | 10,88 ms (**+7,76**) | 6,51 ms (**+3,39**) |
| `country=all&mic=all` + `min_roe=15` | 3,13 ms | 44,46 ms (**+41,33**) | 41,76 ms (**+38,63**) |
| `q=bank` + `min_roe=15` | 4,74 ms | 130,36 ms (**+125,62**) | 55,98 ms (**+51,24**) |
| `country=all` + fourchette de capitalisation | 3,04 ms | 42,59 ms (**+39,55**) | 43,93 ms (**+40,89**) |
| défaut US + `min_piotroski=7` + `min_roe=15` | 1,06 ms | 9,07 ms (**+8,00**) | 9,02 ms (**+7,96**) |

**V2 est retenue.** Une requête, un parcours, un aller-retour : jamais plus
chère, et **2,5 fois moins chère sur le pire cas** — la recherche libre, où
`name` n'est pas indexé et où deux parcours séquentiels au lieu d'un doublent le
poste dominant.

**Les totaux sont identiques dans les six périmètres**, V0 comme V2 :
`count(*) FILTER (WHERE …)` applique les mêmes prédicats avec la même logique à
trois valeurs, `NULL` compris. C'est la vérification qui autorise la réécriture
du total, et pas la relecture du diff.

Pour rapporter ces chiffres au reste de la route, le travail serveur des autres
requêtes : la requête d'items coûte 3,69 à 6,60 ms selon le périmètre, et les
trois requêtes de snapshot 1,66 ms à elles trois.

### 3.3 Le test qui répond vraiment à la contrainte : la latence de la ROUTE

`count_total_and_scope` est le seul point où le comptage entre. On l'a remplacé
par la version d'avant — un `count(*)` nu — et rejoué **les mêmes requêtes
HTTP** sur la même base : même route, même SQL d'items, même sérialisation
Pydantic. Médiane de 9 exécutions, un tour de chauffe non compté par variante.

| requête | avant | après | écart | ratio |
|---|---:|---:|---:|---:|
| défaut US + `min_roe=15` | 229,6 ms | 231,7 ms | **+2,1 ms** | 1,01x |
| `country=Japan&mic=all` + `min_roe=15` | 200,7 ms | 205,6 ms | **+4,9 ms** | 1,02x |
| `country=Japan&mic=all` + `min_piotroski=7` | 193,3 ms | 193,5 ms | **+0,3 ms** | 1,00x |
| `country=all&mic=all` + `min_roe=15` | 217,1 ms | 240,9 ms | **+23,8 ms** | 1,11x |
| `q=bank` + `min_roe=15` (pire cas) | 203,6 ms | 236,6 ms | **+32,9 ms** | **1,16x** |
| fourchette de capitalisation | 207,3 ms | 238,5 ms | **+31,2 ms** | 1,15x |
| **témoin** : défaut US SANS borne (chemin inchangé) | 241,0 ms | 248,0 ms | +7,0 ms | 1,03x |

**Les totaux sont d'accord dans les sept cas.**

Deux précautions de lecture, et la seconde a failli me faire écrire un faux
chiffre :

1. **Le NIVEAU n'est pas celui de la production.** La mesure passe par le proxy
   Railway depuis le poste, donc chaque requête SQL paie ~25 ms de RTT que la
   production, colocalisée, ne paie pas. C'est **l'écart** qui est la mesure.
   Le témoin sans borne donne le plancher de bruit : **±7 ms**. Les trois
   premières lignes sont donc dans le bruit, et seuls les +24 et +33 ms des deux
   périmètres les plus larges sont réels.
2. **Le témoin « même périmètre sans borne » ne vaut RIEN comme avant/après**,
   et c'est pourquoi il n'a pas servi à ça. Sans borne, la requête d'items porte
   sur un périmètre bien plus large, donc trie et sérialise autre chose :
   mesuré, `country=all&mic=all` **sans** borne prend 283 ms et **avec** borne
   plus comptage 241 ms. Le témoin est plus LENT que le cas mesuré — il mesure
   la requête d'items, pas le comptage. Conclure « le comptage est gratuit » de
   cette comparaison aurait été un faux vert.

**Pire cas mesuré : +16 %.** Loin du doublement que le brief interdit, et la
raison est que la route ne paie pas que son comptage : items, snapshots,
sérialisation et réseau dominent.

### 3.4 Les deux leviers si ça devenait gênant, et pourquoi aucun n'est tiré

- **Le comptage n'est calculé que si une borne est active.** C'est le levier
  proposé par le brief, et il est appliqué : sans borne, le SQL est celui
  d'avant, octet pour octet. Aucune ligne n'a été écartée faute de métrique
  puisque aucune métrique n'a été demandée, et le comptage coûterait jusqu'à
  41 ms pour répondre à une question que personne n'a posée.
- **Un index couvrant sur `universe`**, ou un index trigram sur `name`, ramènerait
  le pire cas au niveau des autres. **Non fait** : `create_all` n'ajoute pas
  d'index à une table existante, donc ça demande un DDL à la main sur la
  production, et ce chantier n'écrit rien en base. C'est le même levier, et la
  même réserve, que la note de latence déjà posée sur la recherche par `name`.
- **Un cache Redis** a été écarté : `/screener` est servi à 100 % depuis
  Postgres, sans aucune dépendance Redis, et introduire une clé de cache pour
  40 ms ajouterait une constante de version à tenir, un TTL à justifier et un
  mode dégradé à penser. Le rapport est mauvais.
- **Un comptage borné** (`LIMIT` dans une sous-requête) a été écarté : il
  rendrait un nombre tronqué sous un nom qui promet un compte, et le dépôt
  refuse de tronquer entre la mesure et sa lecture.

---

## 4. `universe.delisted` — d'où ça vient, de combien c'est faux, et pourquoi
## je n'ai PAS inventé de règle

### 4.1 L'origine est l'AMONT, pas notre script — et c'est décisif

Trois fichiers de `JerBouma/FinanceDatabase` téléchargés le 2026-09-19
(3 requêtes) et comparés ligne à ligne à notre base :

| fichier amont | lignes | `delisted` amont | `delisted` en base | symboles communs | **désaccords** |
|---|---:|---|---:|---:|---:|
| `LSE.csv` | 3 391 | `False` 2 697, `True` 694 | 694 | 3 391 | **0** |
| `NMS.csv` | 7 058 | `False` 5 050, `True` 2 008 | 2 008 | 7 043 | **0** |
| `GER.csv` | 1 189 | `False` 1 034, `True` 155 | 155 | 1 189 | **0** |

**Zéro désaccord sur 11 623 symboles communs.** `_as_bool` est fidèle et
l'ingestion ne perd rien. La valeur fausse est celle de la source.

Les témoins, fait public contre valeur amont contre valeur en base :

| symbole | fait public | amont | base | verdict |
|---|---|---|---|---|
| `RPS.L` | RPS Group, racheté par Tetra Tech, radié en 2023 | `False` | `False` | **FAUX** |
| `XLNX` | Xilinx, racheté par AMD, radié en février 2022 | `False` | `False` | **FAUX** |
| `ATVI` | Activision Blizzard, racheté par Microsoft, 2023 | `True` | `True` | juste |
| `TWTR` | Twitter, radié en octobre 2022 | **absent** | `True` | juste |
| `VOD.L`, `AAPL`, `AIXA.DE` | toujours cotées | `False` | `False` | juste |

**`XLNX` est le résultat le plus utile de ce tableau** : une ligne du NASDAQ,
radiée depuis février 2022, marquée vivante. Le défaut n'est **pas** un défaut
hors US, contrairement à ce que le cas `RPS.L` seul suggérait.

### 4.2 Un SECOND défaut, celui-là bien à nous : l'univers ne se purge jamais

`TWTR` est **absent** de `NMS.csv` amont et **présent** dans notre base. La
source **retire** des lignes ; notre upsert `ON CONFLICT (symbol) DO UPDATE`
n'en supprime aucune. Une ligne disparue de l'amont reste donc en base
**indéfiniment, figée sur sa dernière valeur connue**.

Conséquence : `universe` n'est pas un miroir du dataset, c'est son **cumul**.
Une ligne peut y être fausse sans que l'amont soit fautif, simplement parce que
l'amont ne la porte plus. Corollaire mesuré au passage : `NMS.csv` compte 7 058
lignes, notre base 7 043 sous `exchange = 'NMS'` — 15 symboles ont été réclamés
par un fichier alphabétiquement antérieur (`build_rows` garde la première
occurrence et journalise le rejet), donc leur `exchange` est celui de l'autre
place.

**Le correctif appartient à `scripts/refresh_universe.py`, hors du périmètre de
ce chantier**, et il demande un arbitrage qui n'est pas mesuré : supprimer les
absents perdrait les symboles qui ont simplement changé de fichier, et les
marquer radiés serait **inventer un verdict** à partir d'une absence. Inscrit au
backlog.

### 4.3 L'ampleur — échantillon aléatoire reproductible, deux graines

`setseed`, deux graines indépendantes (0,42 et 0,77), 30 lignes par strate et
par graine, **578 appels Yahoo au total, zéro HTTP 429**. Le seul signal
disponible est **externe** — la dernière clôture connue chez Yahoo — faute de
tout identifiant de radiation dans nos propres tables (cf. §4.4).

| strate | population | échantillon | cote encore (≤ 30 j) | aucune clôture servie |
|---|---:|---:|---:|---:|
| 1. `delisted=TRUE`, XNYS+XNAS | 3 788 | 60 | **2** (3,3 %) | 56 |
| 2. `delisted=TRUE`, XLON | 716 | 60 | **3** (5,0 %) | 54 |
| 3. `delisted=FALSE`, XNYS+XNAS | 8 647 | 60 | 48 | **11** (18,3 %) |
| 4. `delisted=FALSE`, XLON, `exchange=LSE`, symbole ≤ 6 car. hors `0*` | 1 608 | 60 | 45 | **15** (25,0 %) |

Intervalles de Wilson à 95 % : strate 1 **[0,9 % ; 11,4 %]**, strate 2
**[1,7 % ; 13,7 %]**, strate 3 **[10,6 % ; 29,9 %]**, strate 4
**[15,8 % ; 37,2 %]**.

Extrapolations, à lire comme des ordres de grandeur et non des comptes :
~**1 580 lignes** (strate 3, IC [916 ; 2 586]) et ~**402 lignes** (strate 4,
IC [254 ; 598]) marquées vivantes sans série de prix ; ~126 et ~36 lignes
marquées radiées qui cotent encore.

La strate 4 écarte volontairement les lignes internationales `0XXX.L` et les
symboles en forme d'ISIN, que `docs/phase0/screener-hors-us.md` §2.4 a mesurés
comme n'étant pas des actions : sans ce filtre, le taux mesurerait la qualité de
l'inventaire, pas celle du drapeau.

### 4.4 POURQUOI JE N'AI PAS ÉTABLI DE RÈGLE — trois raisons mesurées

**1. Le signal « cote encore » n'est PAS une preuve : c'est une réattribution de
symbole.** Les deux cas de la strate 1 sont, nommément :

| symbole | nom porté par la ligne | ce qui cote sous ce symbole aujourd'hui |
|---|---|---|
| `LB` | L Brands, Inc. | LandBridge Company — L Brands est devenue Bath & Body Works en 2021 |
| `VG` | Vonage Holdings Corp. | Venture Global — Vonage a été radiée en 2022 |

Une clôture récente sous `LB` ne dit rien de L Brands. C'est **exactement** le
défaut que le dépôt documente déjà pour FINRA (`GORO`, passé de Gold Resource à
Goldgroup Mining entre deux cycles) : un symbole est un emplacement de cotation,
pas un émetteur. La règle « cote encore ⇒ le drapeau est faux » est donc fausse,
et c'est le sens que le brief désigne comme le plus grave.

**2. Le signal « aucune clôture » est BINAIRE, donc il ne discrimine pas.** Sur
les 120 lignes marquées vivantes, **aucune** ne rend une dernière clôture de
plus de deux ans : Yahoo sert soit des points récents, soit rien du tout. L'âge
de la dernière clôture ne porte donc aucune information, et « muet » confond au
moins deux causes que l'échantillon montre côte à côte :

| muets qui sont de vraies radiations | muets qui ne sont pas des actions ordinaires |
|---|---|
| `MGGT.L` Meggitt (Parker Hannifin, 2022) | `GECCN` Great Elm Capital — obligations |
| `SNN.L` Sanne Group (Apex, 2022) | `KCAC-WT` Kensington Capital — bons de souscription |
| `LEAF` Leaf Group (Graham Holdings, 2021) | `CLNY-PI` Colony Capital — préférentielle |
| `RAVP.L` Raven Property (retrait de cote, 2022) | `PV-UN` Primavera — units de SPAC |
| `SCR` Score Media and Gaming (Penn, 2021) | `FITBM` Fifth Third — depositary shares |
| `BPC.L` Bahamas Petroleum (devenu Challenger Energy) | `KCAPL` KCAP Financial — note échue en 2022 |
| `DGOC.L` Diversified Gas & Oil (devenu `DEC.L`) | `TI63.L` — nom nul en base, `GACA.L` — préférentielle |

Les 18,3 % et 25,0 % du §4.3 sont donc un **majorant** de l'erreur dans ce sens,
pas un compte.

**3. Aucune contradiction entre nos propres champs n'est disponible.** C'est le
seul type de signal que la doctrine du dépôt autorise à signaler. Mesuré :
**zéro** des 10 403 lignes radiées a une ligne dans `discovery_metrics`, qui est
la seule table à porter un prix daté. Il n'y a donc rien à recouper en interne —
ni dans un sens, ni dans l'autre.

**Conclusion : le champ est laissé TEL QUEL.** Le corriger demanderait une
seconde source de cotation sur 102 268 lignes, c'est-à-dire exactement l'appel en
masse que `docs/phase0/screener-hors-us.md` a chiffré à 4 heures et 327 000
requêtes et refusé. Un titre radié affiché comme vivant est un défaut ; un titre
vivant marqué radié serait pire, et la règle disponible produirait précisément
celui-là — `LB` et `VG` le prouvent sur deux cas nommés.

### 4.5 Ce que la répartition par place apprend quand même

Part de lignes radiées, par MIC, sur les 25 premiers MIC par volume :

| MIC | lignes | radiées | part |
|---|---:|---:|---:|
| `XNAS` | 8 272 | 2 682 | **32,4 %** |
| `XNYS` | 4 163 | 1 106 | **26,6 %** |
| `XASE` | 1 126 | 224 | 19,9 % |
| `XASX` | 2 047 | 396 | 19,3 % |
| `XLON` | 4 177 | 716 | 17,1 % |
| `XETR` | 1 189 | 155 | 13,0 % |
| `XFRA` | 11 587 | 1 084 | 9,4 % |
| `XJPX` | 3 061 | 173 | 5,7 % |
| `XHKG` | 1 625 | 27 | 1,7 % |
| `XSHE` | 2 248 | 3 | **0,1 %** |
| `XSHG` | 1 628 | 2 | **0,1 %** |

La source **suit** les places anglo-saxonnes (un tiers du NASDAQ marqué radié,
ce qui est plausible sur vingt ans de SPAC et de warrants) et **ne suit
quasiment pas** Shanghai et Shenzhen (0,1 %, ce qui ne l'est pas). Ce n'est pas
une règle de correction, c'est une carte de la confiance à accorder au champ
selon la place — et elle explique pourquoi le taux d'échec mesuré hors US par
`docs/phase0/screener-hors-us.md` §2.4 est un majorant.

---

## 5. REPRODUIRE LES MESURES

Aucun script n'est versionné : le périmètre de ce chantier exclut `scripts/`, où
un autre chantier travaille en parallèle. Les requêtes sont donc données ici en
clair, et elles se rejouent telles quelles sur une **session en lecture seule**.

```sql
-- §0 inventaire
SELECT count(*), count(*) FILTER (WHERE delisted) FROM universe;
SELECT count(DISTINCT exchange), count(DISTINCT mic) FROM universe;
SELECT count(*) FROM universe WHERE exchange IS NOT NULL AND mic IS NULL;

-- §1.2 les deux colonnes : aucun exchange ne porte deux MIC
SELECT exchange, count(DISTINCT mic), count(*) FROM universe
WHERE exchange IS NOT NULL GROUP BY exchange HAVING count(DISTINCT mic) > 1;
SELECT mic, count(DISTINCT exchange), count(*) FROM universe
WHERE mic IS NOT NULL GROUP BY mic HAVING count(DISTINCT exchange) > 1;

-- §1.4 les 77 codes qui rendaient zéro
SELECT count(*) FROM (
  SELECT exchange FROM universe WHERE NOT delisted AND exchange IS NOT NULL
  GROUP BY exchange HAVING count(*) FILTER (
    WHERE mic IN ('XNYS','XNAS','XASE','ARCX','BATS')
      AND country = 'United States') = 0) t;

-- §2.1 le cas du brief
SELECT count(*) AS total,
       count(*) FILTER (WHERE fm.symbol IS NULL AND dm.symbol IS NULL) AS sans
FROM universe u
LEFT JOIN financial_metrics fm ON fm.symbol = u.symbol
LEFT JOIN discovery_metrics dm ON dm.symbol = u.symbol
WHERE NOT u.delisted AND u.country = 'Japan';

-- §3 le coût, avec EXPLAIN (ANALYZE) sur les trois variantes
-- §4.1 l'amont
--   GET https://raw.githubusercontent.com/JerBouma/FinanceDatabase/main/
--       database/equities/LSE.csv   (puis NMS.csv, GER.csv)
```

Trois propriétés à ne pas perdre en les rejouant :

- **la session est en lecture seule**, posée sur la connexion et pas dans un
  commentaire : une écriture doit lever, pas être évitée par vigilance ;
- **le tirage est reproductible** (`setseed`) : un échantillon qu'on ne peut pas
  refaire n'est pas une mesure ;
- **toute sortie va dans un fichier UTF-8**, jamais dans un `print`. La console
  Windows est en cp1252 et un nom d'émetteur hors cp1252 lève
  `UnicodeEncodeError` **au milieu d'un run** — c'est-à-dire entre la mesure et
  sa lecture.
