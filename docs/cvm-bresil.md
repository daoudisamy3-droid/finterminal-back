# Ratios financiers brésiliens depuis la CVM — décision

> `CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
> la décision.** Les mesures qui la justifient vivent dans
> `docs/phase0/cvm-bresil.md` ; la règle exécutable et ses constantes dans
> `app/services/cvm_facts.py`.

## La question, et la réponse

`docs/phase0/screener-hors-us.md` a rendu un **non chiffré** au screener
financier hors US par le chemin Yahoo (326 940 appels, 4 h, un risque de
bannissement qui casserait quinze familles de production), et a désigné **une**
alternative à instruire en premier : l'open data de la CVM brésilienne. Sa
recommandation de séquence était sans ambiguïté :

> **Tant que cette question n'est pas tranchée, tout le reste est prématuré.**

La question était : **les CSV de la CVM se mappent-ils sur nos 37 concepts, et
avec quelle couverture réelle ?**

**Réponse : oui, pour 21 concepts sur 37, et les neuf colonnes de ratio du
screener sont toutes calculables sur 95 à 99 % des déposants.** L'appariement au
symbole Yahoo tient, prouvé par deux identifiants écrits par deux autorités.
**Feu vert**, sur un périmètre nommé.

---

## 1. Ce qui est LIVRÉ

| | |
|---|---|
| table | **`cvm_financial_metrics`**, NEUVE |
| logique pure | `app/services/cvm_facts.py` |
| ingestion | `scripts/refresh_cvm_bresil.py`, manuelle **et** planifiée |
| mesure | `scripts/measure_cvm_bresil.py`, lecture seule, cinq sous-commandes |
| fixtures | `tests/fixtures/cvm/`, figées par `scripts/extract_cvm_fixtures.py` |
| planification | `JOBS["cvm_bresil"]`, semestriel, sur Railway |
| fraîcheur | `FRESHNESS_MAX_AGE_DAYS["cvm_financial_metrics"] = 200` |

**Ce qui n'était PAS livré ici, et c'était délibéré** : la jointure au screener.
`app/routes/screener.py` appartenait à un autre chantier, qui tournait en
parallèle. **Elle l'a été le 2026-09-19 par `feat/screener-bresil`** — décision :
`docs/screener-bresil.md`, mesures : `docs/phase0/screener-bresil.md`. Les trois
exigences posées au §8 point 1 sont tenues : `LEFT JOIN`, `select_from(Universe)`
explicite, et le coût mesuré (travail serveur ×1,19 à ×1,56 sur une réponse
complète, +4,5 à +56,3 ms par la route). `country=Brazil&mic=all&min_roe=15` passe
de 10 à **121** lignes, `mic=BVMF&min_roe=15` de **0** à **112**.

### 1.1 CE QUI A ÉTÉ ÉCRIT EN PRODUCTION

L'ingestion a tourné pour de vrai, le **2026-09-19**, après que les trois portes
du chantier (couverture, échelle, appariement) aient été franchies.

| mesure | valeur |
|---|---:|
| **lignes insérées dans `cvm_financial_metrics`** | **512** |
| émetteurs distincts (CNPJ) | **344** |
| lignes portant au moins un ratio | 509 |
| lignes portant un `roe` | 447 |
| lignes portant un `current_ratio` | 464 |
| lignes portant un `revenue_cagr_5y` | **425** |
| **profondeur médiane par ligne** | **17 exercices** |
| exercice le plus ancien servi | **2009** |
| clôtures hors décembre | 6 |
| devises distinctes | **1** (`BRL`) |
| taille en base | **624 ko** |
| durée | 635 s |

**Aucune autre table n'a été touchée**, vérifié après coup :
`financial_metrics` 6 989 lignes, `discovery_metrics` 6 989, `universe`
112 671, `transactions` 46 — tous inchangés.

**Idempotence vérifiée, pas affirmée** : une seconde exécution rend
**« 0 insérées, 30 mises à jour »** et laisse le total à 512.

Les trois banques du panel sont la meilleure preuve que les gardes tiennent :
`ITUB4.SA`, `BBDC4.SA` et `BBAS3.SA` sortent avec **7 concepts sur 21**, un
`current_ratio` à **`null`** (bilan non classé) et des `revenues` à **`null`**
(le produit d'intermédiation financière n'est pas le chiffre d'affaires) — mais
un ROE calculé et plausible (21,3 %, 13,4 %, 8,7 %). Un mapping par code seul
leur aurait donné un `current_ratio` et un chiffre d'affaires, tous deux faux.

---

## 2. LA DÉCISION STRUCTURANTE — une table NEUVE, et pas `financial_metrics`

C'est l'arbitrage qui commande tous les autres, et il a été pris sur le schéma
de **production**, vérifié, pas déduit du modèle :

```
financial_metrics.cik  ->  integer, NOT NULL, 6 989 lignes peuplées
```

Un émetteur brésilien n'a pas de CIK. Trois issues, deux refusées.

### Refusé — y écrire le code CVM

Ce serait « un chiffre faux sous un nom qui promet », exactement ce que le dépôt
refuse pour `discovery_metrics.market_cap` dont la clé de tri s'appelle
`market_cap_usd`. Et ce n'est pas qu'une question de nom : **les deux espaces
d'identifiants se recouvrent NUMÉRIQUEMENT.** Les codes CVM font 3 à 6 chiffres
(Petrobras : 9512, Vale : 4170, Bradesco : 906) et **1 471 des 6 989 lignes
existantes portent un CIK ≤ 999 999**. Une collision sur une colonne indexée
rapprocherait deux sociétés sans rapport.

### Refusé — `ALTER TABLE` sur une table peuplée

`ALTER TABLE financial_metrics ALTER COLUMN cik DROP NOT NULL` est possible,
mais c'est un DDL manuel sur une table de 6 989 lignes : une décision du product
owner, pas un effet de bord de `create_all` (`docs/no-nominal-ddl.md`). Il en
faudrait **un second** pour la devise, faute de quoi les quatre entrées brutes
resteraient nulles (`RAW_INPUTS_CURRENCY`).

### Retenu — une table NEUVE

`create_all` crée une table absente **sans toucher aux autres** : c'est
exactement le chemin qu'a pris `halal_status`, et il ne coûte **aucune
migration**. Elle porte sa propre colonne `currency`, donc **les montants
peuvent y entrer honnêtement** — ce que `financial_metrics` ne permet pas.

**Aucun `ALTER TABLE` n'est nécessaire pour déployer ce chantier.** La
modification de `app/db/models.py` est purement additive : une classe de plus,
zéro ligne retirée, aucune colonne ajoutée à une table existante.

La table n'est **pas** dans `_RECREATED_WHEN_EMPTY` et ne doit pas y entrer :
son état de régime est d'être peuplée, et une ingestion oubliée doit se voir
comme un **âge** dans `/health`, pas comme une table neuve.

**Le piège différé, le même que pour `halal_status`** : une fois la table
peuplée, `create_all` n'ajoutera **jamais** une colonne ajoutée après coup, et
le défaut n'apparaîtra qu'à la première écriture, en production, en colonne
inconnue. D'où `years_min`, `years_max`, `concepts_with_data` et `consolidation`
dès la v1 — de quoi absorber les questions prévisibles sans rouvrir le schéma.

---

## 3. LA CLÉ EST LE COUPLE `(CD_CONTA, DS_CONTA)`, JAMAIS LE CODE SEUL

C'est la décision technique de fond, et elle est contre-intuitive.

La CVM publie **quatre plans de comptes standardisés sous la même
numérotation** — industriel/commercial, deux plans bancaires, un plan
d'assurance. Le même code y désigne des postes sans rapport :

| code | plan industriel | autre plan | émetteurs |
|---|---|---|---|
| `3.08` | **impôt sur le résultat** | résultat des activités abandonnées | 677 / 25 |
| `2.03` | **capitaux propres** | **provisions** | 450 / 17 |
| `1.01` | **actif courant** | **trésorerie** | 684 / 25 |
| `3.05` | **EBIT** | **résultat avant impôt** | 677 / 25 |

Un mapping par code seul aurait servi les **provisions** d'Itaú sous le nom
« capitaux propres ». Le ROE calculé dessus ne lève pas : il rend un nombre
plausible.

**Ce n'est pas le rapprochement par proximité de nom que
`docs/cik-entite-vide.md` refuse.** Les libellés `ST_CONTA_FIXA = 'S'` sont ceux
du plan standardisé de la CVM, pas des intitulés rédigés par l'émetteur :
l'égalité est **exacte**, sur un **vocabulaire contrôlé**. C'est la même nature
de clé que `(taxonomie, tag)` côté XBRL, où le tag seul ne suffit pas non plus.

**Liste BLANCHE : tout couple non énuméré est refusé.** Une variante apparue
dans un millésime futur fait baisser la **couverture** ; elle ne fabrique pas un
chiffre faux. Le dépôt a déjà tranché cette opposition (`SECURITY_TYPES`) :
« une liste noire devient fausse toute seule ; une liste blanche exige qu'on
vienne l'ouvrir. »

---

## 4. LES RATIOS SONT CALCULÉS PAR LE CODE DU DÉPÔT, PAS PAR UNE COPIE

`cvm_facts.Collector.fundamentals()` rend **la forme exacte de
`xbrl_facts.extract_fundamentals`**. Ce n'est pas une coquetterie de symétrie :
c'est ce qui permet de passer le payload à `financial_metrics.compute_metrics`
**sans le modifier**.

Conséquence, et c'est la propriété qu'on achète : le ROE d'un brésilien est
calculé par le **même code**, avec les **mêmes gardes de signe** (capitaux
propres ≤ 0 → `null`) et le **même CAGR à deux bornes strictement positives**,
que celui d'un déposant SEC. Un second calculateur aurait divergé sur le cas
limite sans qu'aucun test ne casse.

**Une seule frontière est franchie en connaissance de cause** : `compute_metrics`
nulle les quatre entrées brutes hors USD (`RAW_INPUTS_CURRENCY`). Cette garde
existe parce que `financial_metrics` **n'a pas de colonne de devise**. Notre
table en a une, donc l'ingestion remplit ces quatre colonnes elle-même, depuis
les mêmes séries, **avec la devise sur la ligne**. Deux tests fixent la
frontière, pour qu'elle ne soit jamais franchie par accident.

---

## 5. CE QUI N'EST PAS SERVI, ET POURQUOI

### 5.1 Seize concepts absents, chacun nommé

`cvm_facts.NO_STANDARD_ACCOUNT` porte une raison MESURÉE par concept, et un test
vérifie qu'aucun concept non mappé n'y manque. Les trois qui coûtent le plus :

- **`liabilities`** — la CVM ne publie aucune ligne « total du passif ». `2` est
  « Passivo Total », c'est-à-dire le total du **bilan** : le mapper servirait
  `assets` sous le nom `liabilities`. La somme `2.01 + 2.02` serait une
  reconstruction, et `xbrl_facts` refuse déjà de reconstruire le passif par
  actif − fonds propres.
- **`sga`** — le plan brésilien **sépare** commercial (`3.04.01`) et
  administratif (`3.04.02`). Les additionner reconstruirait le poste us-gaap ;
  servir l'un des deux serait un chiffre voisin et faux. **Conséquence directe :
  Beneish reste incalculable sur ce périmètre.**
- **`capex`, `depreciation_amortization`, `dividends_paid`** — le tableau de
  flux n'a que **21 comptes standardisés** ; ces postes vivent en lignes
  **LIBRES**, dont l'émetteur choisit le libellé. « depreciação e amortização »
  (261 émetteurs) et « depreciações e amortizações » (64) sont deux graphies du
  même poste : les rapprocher serait une heuristique de libellé.

### 5.2 Le nombre d'actions — écarté sur mesure, et c'est le contre-résultat

`composicao_capital` le porte pour **709 émetteurs sur 709**. Il avait été
retenu comme le vingt-deuxième concept, et comme le seul poste « sans question
d'unité ».

**C'est le seul des dix-neuf CSV sans colonne d'échelle, et le seul dont les
valeurs ne sont pas homogènes.** Contrôlé contre le BPA que la CVM publie
elle-même — donc sans aucune source externe à suspecter : **183 émetteurs sur
611 déclarent leur capital en MILLIERS**, 404 à l'unité, sans rien qui les
distingue. Vale y figure à 4 268 720 pour **4,27 milliards** d'actions.

Le rattraper demanderait une règle d'ordre de grandeur — l'**heuristique
d'absurdité** que le dépôt proscrit de `/governance` au screener. Le rattraper
par le BPA serait pire : dériver l'unité d'un poste depuis un autre dont l'unité
n'est pas garantie non plus, sur une ligne LIBRE.

**21 concepts, donc, et pas 22.** Un facteur 1 000 sur un nombre d'actions est
un facteur 1 000 sur tout BPA et toute capitalisation qui en dériverait — et un
capital de 4,3 millions d'actions ne choque personne.

### 5.3 `discovery_metrics.market_cap` n'est pas touché

C'est un `Float` **sans devise** dont la clé de tri s'appelle `market_cap_usd`.
Y écrire des réaux serait un chiffre faux sous un nom qui promet des dollars.
`screener-hors-us.md` §3.3 le nomme comme point ouvert ; **il le reste**, et il
le resterait même si le nombre d'actions était exploitable.

---

## 6. L'APPARIEMENT — deux identifiants, deux autorités, un désaccord écarté

La CVM indexe par **CNPJ**, `universe` par symbole Yahoo. Le pont est
l'annuaire des sociétés cotées de **B3**, sans clé ni compte : une réponse
`GetDetail` porte, **côte à côte**, les codes de négociation, le `cnpj` et le
`codeCVM`. La CVM écrit les deux derniers dans son propre index.

Le contrôle est donc que **les deux autorités désignent la même société par
leurs deux identifiants** — un champ écrit par la place **à côté** de
l'identifiant, jamais une comparaison de libellés.

| mesure | valeur |
|---|---:|
| déposants CVM interrogés | 1 218 |
| couples concordants | **557** |
| **désaccords, ÉCARTÉS** | **1** |
| lignes d'action BVMF vivantes appariées | **315 / 423 = 74,5 %** |

**Un désaccord n'est pas tranché, il est écarté.** Une table peuplée de ratios
attribués au mauvais titre serait le pire résultat possible de ce chantier —
pire que pas de chantier.

### 6.1 Deux voies courtes, mesurées fausses

**La racine du symbole n'est PAS une clé.** Dériver l'émetteur de `PETR4.SA` →
`PETR` et le chercher dans `issuingCompany` donne, pour `EMBR`, **« EMBRAST
INDÚSTRIA E COMÉRCIO »** — pas Embraer. 1 604 des 3 525 entrées de l'annuaire
portent une racine sans être cotées. `EMBR3.SA` aurait reçu les comptes d'une
autre société.

**Le CNPJ doit être zéro-rempli à 14 chiffres.** B3 sert celui de Banco do
Brasil comme `191`, la CVM comme `00.000.000/0001-91`. Sans remplissage,
`BBAS3` sortait de l'appariement par le CNPJ — retenu par le seul code CVM, donc
**sans son second témoin**.

### 6.2 Le dénominateur honnête

Un taux de 327/1 394 (23 %) se lirait comme un échec. Il ne mesure pas la
source : **670 des 1 394 lignes BVMF vivantes sont des BDR** (certificats de
titres étrangers, dont l'émetteur ne dépose rien au Brésil) et **271 des parts
de fonds** (un FII ne dépose pas de DFP de société). Sur les **423 lignes
d'action**, le taux est de **74,5 %**.

### 6.3 Ce que le trou restant dit de NOUS

**96 déposants CVM cotés sont totalement absents de `universe`** : Azul,
Americanas, Grupo Casas Bahia, Allos, Auren, Azzas 2154, Brava Energia… Ce sont
des sociétés bien cotées et bien déposantes. C'est un trou de **notre**
inventaire, pas de la CVM — symétrique du `universe.delisted` non fiable que
`screener-hors-us.md` §2.4 a mesuré.

**Un `refresh_universe` à jour ferait passer la couverture de 251 à ~347
émetteurs, sans une seule requête de plus côté CVM.** C'est le levier le moins
cher de ce chantier, et il est hors de son périmètre.

---

## 7. LA CADENCE FAIT PARTIE DE LA LIVRAISON

`docs/doctrine-donnee-reconstruite.md` l'exige, et les trois obligations sont
remplies :

| obligation | ce qui a été fait |
|---|---|
| une entrée dans `JOBS` | `cvm_bresil`, semestriel, `0 3 1 6,12 *`, sur **Railway** |
| un seuil dans `FRESHNESS_MAX_AGE_DAYS` + `_FRESHNESS_SOURCES` | **200 jours**, lu sur `CvmFinancialMetrics.snapshot_date` |
| une cadence calée sur la fréquence de CHANGEMENT | **mesurée**, cf. ci-dessous |

**La cadence est mesurée, pas lue dans une doc.** Réceptions du millésime 2024 :
**86,1 % fin mars, 93,4 % fin avril, 95,3 % fin mai**. Un passage au **1er juin**
capte donc la saison entière. Le second, au **1er décembre**, existe pour deux
raisons distinctes : la queue d'amendements court **jusqu'à deux ans** (dernier
dépôt du millésime 2024 reçu le **2026-04-17**), et **9 émetteurs sur 709
clôturent en février, mars ou juin** — leur exercice n'existe pas encore au
1er juin.

L'ordre invariant tient : `min_interval_days` **150** < cadence **183** <
`max_age_days` **200**.

**Sur Railway, contrairement à `quarterly_bulk`, et la raison est le disque.**
Les dix-sept millésimes pèsent ~198 Mo, mais ils sont téléchargés **en mémoire**
un à un et libérés : l'empreinte est celle d'un millésime (13,6 Mo au pire) et
**rien n'est écrit sur le disque du conteneur**. La question qui maintient
`quarterly_bulk` en manuel — la taille d'un disque éphémère, non mesurable
depuis le dépôt — ne se pose donc pas, plutôt que d'être tranchée à l'estime.

Le troisième registre a été mis à jour aussi : `_SNAPSHOT_COLUMNS` dans
`scripts/scheduled_refresh.py`. **Un test l'a attrapé** — il existe précisément
parce que trois tables de correspondance décrivent la même chose et que rien ne
garantit qu'elles restent en phase.

---

## 8. CE QUI RESTE OUVERT

1. ~~**La jointure au screener.**~~ **TRANCHÉ le 2026-09-19** par
   `feat/screener-bresil` (`docs/screener-bresil.md`). Les trois exigences posées
   ici sont tenues, et la mesure a ajouté un résultat que ce point n'attendait
   pas : **aucune écriture de la borne ne rend son index à la requête d'items**,
   parce qu'une borne satisfiable par l'une OU l'autre table ne peut plus être
   attaquée depuis l'index d'une seule. Le levier restant est bien celui que ce
   point désignait — l'absence d'index sur `name`.
2. ~~**Ce que le screener promettrait.**~~ **TRANCHÉ le 2026-09-19.** Les onze
   bornes qui restent américaines sont nommées une par une dans la note servie et
   dans la description de l'outil MCP : `min_market_cap`, `max_market_cap`,
   `min_dividend_yield`, `max_dividend_yield`, `max_debt_to_market_cap`,
   `min_piotroski`, `min_altman_z2`, `min_roic`, `max_roic`,
   `min_insider_buyers`, `min_insider_buy_value` — plus Beneish, impossible faute
   de `sga` publié. Un test vérifie que la note les porte, parce que
   `screener-hors-us.md` existe précisément parce que ce zéro-là avait été mal
   nommé une première fois.
3. **`universe` est le facteur limitant, pas la CVM.** 96 déposants cotés
   absents, 1 marqué radié à tort. Se corrige dans `scripts/refresh_universe.py`
   et pas dans un consommateur, sinon chacun réinvente sa garde.
4. **Les dividendes et les rachats de la DMPL.** `5.04.06`, `5.04.07` et
   `5.04.04` sont standardisés sur 467 émetteurs. C'est un mouvement de capitaux
   propres et non un flux de trésorerie, et les deux formes brésiliennes de
   distribution (dividendes et *juros sobre capital próprio*) devraient être
   additionnées. **Arbitrage ouvert, pas une absence de donnée.**
5. **L'ITR trimestriel**, au même endroit (`.../ITR/DADOS/`), non sondé. Il
   donnerait une fraîcheur trimestrielle là où le DFP est annuel.
6. **La stabilité de l'API B3.** Non documentée publiquement, sans quota
   annoncé, et son `GetDetail` rend du JSON **doublement encodé** — trois signes
   d'une interface interne. Si elle disparaît, l'appariement disparaît avec
   elle : les comptes resteraient lisibles, mais plus attribuables à un symbole.
   C'est la dépendance la plus fragile de ce chantier, et elle n'a pas de repli.
7. **La Corée (OpenDART)**, que `screener-hors-us.md` §6.3 place en quatrième
   position. Elle reste à instruire, et elle coûte plus cher : un compte gratuit
   et un parseur de TXT coréen.

---

## 9. LE PIÈGE QU'UNE SESSION FUTURE RENCONTRERA

**Le millésime de l'année courante EXISTE dès le premier dépôt reçu, et il est
presque vide.** Lancé en septembre 2026, le script trouve un
`dfp_cia_aberta_2026.zip` bien formé qui ne porte que **8 déposants**.

La première version de l'ingestion prenait « le millésime le plus récent » comme
référence d'appariement. Elle réduisait le périmètre de 1 218 déposants à **8**,
**sans lever et sans qu'aucun compteur ne crie** — les 1 210 autres sortaient en
`unmatched_issuers`, ce qui ressemble trait pour trait à un problème
d'appariement.

**« Le plus récent » et « le plus complet » ne sont pas le même millésime.**
L'ingestion prend l'**union** des index, et `source_snapshot` porte la date de
**réception** la plus récente — la seule des trois candidates qui ne puisse pas
être dans le futur (un émetteur à exercice décalé sert légitimement une clôture
en juin 2026, et `{exercice}-12-31` aurait daté l'instantané du 31 décembre
2026, postérieur au jour où il est pris).
