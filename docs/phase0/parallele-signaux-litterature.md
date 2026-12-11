# Catalogue des signaux de la littérature — mesures (Parallèle P18)

Mesures du 11/12/2026. Lectures HTTP réelles, `User-Agent` générique, **aucune
clé, aucun compte**. Jeu lu : `OpenSourceAP/CrossSection` sur Hugging Face,
dernière modification déclarée **2026-10-28**.

---

## 0. La licence : P18 s'était trompé, et dans le bon sens

La Phase 0 du lot P18 écrivait : « Le code du dépôt est en **GPL-2.0** : on
reprend les données, on écrit le calcul chez nous. »

**Mesuré sur la fiche du jeu : `license: cc-by-4.0`.**

Le code et les données **ne portent pas la même licence**, et c'est le piège :
lire la licence du dépôt GitHub et la supposer valable pour les données aurait
imposé une contrainte qui n'existe pas. CC BY-4.0 n'interdit ni l'usage
commercial ni la redistribution — **elle exige l'attribution**, et rien d'autre.

Conséquence d'architecture, et elle est servie : `license`, `attribution` et
`source_page` partent dans **chaque réponse**, liste et fiche. Une licence
d'attribution reléguée dans un fichier de documentation que personne ne sert ne
serait pas honorée.

C'est le même enseignement que TimescaleDB, mesuré le même jour : **la licence
se lit là où vit ce qu'on prend**, pas là où vit le projet.

---

## 1. Ce que le catalogue contient

`SignalDoc.csv`, **183 100 octets**, **331 lignes, 29 colonnes**.

| Colonne servie | Ce qu'elle porte |
| --- | --- |
| `Acronym`, `LongDescription` | le signal |
| `Authors`, `Year`, `Journal` | **l'article d'origine** |
| `SampleStartYear`, `SampleEndYear` | la période sur laquelle il a été établi |
| `Return`, `T-Stat`, `Sign` | **le résultat que cet article annonce** |
| `Stock Weight`, `LS Quantile`, `Portfolio Period` | comment le portefeuille test était bâti |
| `Cat.Signal` | prédicteur, placebo, ou écarté |
| `Predictability in OP`, `Signal Rep Quality` | ce que l'étude de réplication a trouvé |
| `GScholarCites202509` | citations |
| `Detailed Definition`, `Evidence Summary`, `Notes` | les textes longs |

---

## 2. Le fait central : la preuve s'arrête en 2014

| | mesure |
| --- | --- |
| années de publication | **1973 → 2016** |
| périodes d'échantillon | 1926 → **2014** |

**Un t-stat publié en 2016 sur un échantillon clos en 2014 n'est pas une
performance d'aujourd'hui.** Rien dans le fichier ne le dit : c'est une colonne
`T-Stat` à côté d'une colonne `Return`, exactement comme le serait un tableau de
performance courante. D'où le champ `meaning`, servi dans chaque réponse :

```
published_in_sample_evidence_at_publication_date_not_a_forecast
```

---

## 3. Les placebos sont la moitié de l'intérêt du jeu

| `Cat.Signal` | nombre |
| --- | ---: |
| `Predictor` | **212** |
| `Placebo` | **114** |
| `Drop` | 5 |

Et le détail de la réplication :

| `Predictability in OP` | nombre |
| --- | ---: |
| `1_clear` | 165 |
| `indirect` | 100 |
| `2_likely` | 47 |
| **`4_not`** | **14** |
| `9_drop` | 5 |

**Quatorze signaux ont été testés sans que la prédictibilité soit retenue.** Ne
servir que les prédicteurs « clairs » reproduirait précisément le biais de
publication que ce jeu existe pour documenter. Les trois catégories sont
servies, et `kind=Placebo` comme `replication_in_op=4_not` les isolent.

Les cinq entrées `Drop` sont servies aussi, sous leur étiquette : les écarter en
silence serait décider à la place de l'appelant.

---

## 4. Le seuil de 3 : une coordonnée citée, jamais un verdict

Sur les **208** entrées qui publient un t-stat :

| | mesure |
| --- | ---: |
| médiane | **3,67** |
| minimum / maximum | 0,29 / 16,19 |
| **\|t\| ≥ 1,96** | **183 sur 208** |
| **\|t\| ≥ 3,00** | **133 sur 208** |

**Soit 75 résultats publiés sur 208 sous la barre de 3** que Harvey, Liu et Zhu
(2016) réclamaient pour tenir compte des centaines de signaux testés sur les
mêmes données.

`t_stat_at_least_3` est de l'arithmétique sur ce seuil, et l'article qui le
propose est **nommé** dans `multiple_testing_note` — sans quoi le booléen
passerait pour une invention du dépôt. Même arbitrage qu'`Altman` et `Beneish`
dans `/quality` : la position face à un seuil publié est servie, le mot qui
jugerait ne l'est pas.

---

## 5. `null ≠ 0`, et les deux absences sont INDÉPENDANTES

| | nombre d'entrées |
| --- | ---: |
| avec un t-stat | **208** |
| avec un rendement | **159** |
| **les deux** | **139** |
| **t-stat sans rendement** | **69** (`AM`, t = 5,69) |
| **rendement sans t-stat** | **20** (`rd_sale`, 0,08 %/mois) |

C'est le piège qu'un test a attrapé en premier, parce que j'avais supposé
l'inverse : **un signal sans t-stat n'est pas un signal sans rendement.** Les
deux colonnes se vident séparément, et déduire l'une de l'autre inventerait un
chiffre dans les deux sens.

`t_stat_at_least_3` vaut donc `null` — **jamais `false`** — quand il n'y a pas
de t-stat : un article qui n'en publie pas n'est pas un article sous le seuil.

Et `min_t_stat` **exclut** les entrées sans t-stat, par la même règle qu'un
filtre financier du screener : `null > 3` ne vaut pas `true`.

---

## 6. Pourquoi à la demande, et pas d'ingestion

Même arbitrage que `short_interest` :

- **un seul appel, 183 100 octets** ;
- le jeu est republié **une fois l'an** (`Release Notes 2026.10`) ;
- une table ingérée coûterait une migration, un script `refresh_*` et un cron
  pour supprimer une requête de 183 Ko.

TTL **7 jours**, et la date que l'hôte déclare (`dataset_last_modified`) est
**servie** : un catalogue sans sa date se lirait comme à jour.

---

## 7. Le plafond MCP a dessiné la forme

331 entrées **complètes** pèsent ~180 Ko, soit le plafond de 200 Ko frôlé par
construction. D'où la coupe, qui est de toute façon la bonne :

- **la liste** sert la preuve (article, période, rendement, t-stat, catégories) :
  les 331 entrées compactes pèsent **189 690 octets, soit 92,6 % du plafond**,
  mesuré sur la réponse réelle. **Cette ligne annonçait « ~95 Ko »** sur une
  estimation à la main fausse d'un facteur deux — d'où la borne de `limit` à
  **250** (~145 Ko, 71 %), `offset` parcourant le reste, et
  `narrow_with: "limit"` sur l'outil MCP pour qu'un refus de plafond dise **par
  quoi** réduire ;
- **la fiche d'un signal** sert les textes longs : définition opératoire, résumé
  de la preuve, filtre d'échantillon, notes, renvois vers le tableau et le test
  de l'étude de réplication.

---

## 8. Ce qui n'est PAS pris dans ce lot

Le jeu porte aussi **61 autres fichiers** : les séries de signaux par titre
(`Firm Level Characteristics/*.parquet`), les portefeuilles long-short mensuels
et quotidiens (`Portfolios/`, `DailyPortfolios/`), et 25 figures de résultats.

Ils ne sont pas servis, et la raison est mesurable : ce sont des parquets de
plusieurs centaines de méga-octets, qui demanderaient `pyarrow`, une ingestion
et une table. **Le catalogue, lui, tient en un CSV de 183 Ko** et répond déjà à
la question qui compte : *qu'est-ce que la littérature a réellement montré, sur
quelle période, et avec quelle force.*
