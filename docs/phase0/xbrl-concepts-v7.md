# Phase 0 — deux postes manquants et l'entité vide (mesures du 2026-09-18)

Mesures qui justifient la v7 de `app/services/xbrl_facts.py`. La décision est
dans `docs/xbrl-concepts-v7.md`. **Ce document ne se réécrit pas : une mesure
se date.**

Point de départ : `docs/reverse-dcf-wacc.md` §9 (capex d'EOG sous-tagué, servi
et non corrigé), §8 (`accounts_payable` absent, donc ΔBFR nul) et §13.4 (`XOM`
sert un payload vide, « à diagnostiquer en amont »).

---

## 0. Méthode — on mesure sur l'UNIVERS, pas sur un portefeuille

Les décisions de ce chantier servent des titres que personne ne détient : les
panels sont donc tirés du bulk entier, jamais d'une liste de lignes. `EOG`,
`RIO` et `AIXA` n'apparaissent ici que comme **contrôles de non-régression**.

- **Bulk** : `companyfacts.zip` du 2026-09-16 déjà présent dans le scratchpad
  de session (1 408 993 016 octets, 20 370 entrées). **Aucune requête réseau
  n'a été émise pour ce chantier** — ni vers `sec.gov`, ni ailleurs. Le budget
  `SEC_LIMITER` n'a donc pas été entamé.
- **Périmètre « bulk »** : les CIK de `company_tickers.json` dont un ticker
  passe la regex `^[A-Z]{1,5}$` et qui sont présents dans l'archive —
  **7 007 émetteurs**, le même périmètre que les mesures de la v4 et de la v5,
  ce qui rend les chiffres comparables d'une version à l'autre.
- **Périmètre « univers de tickers »** (§4 seulement) : les **10 422** entrées
  de `company_tickers.json`, sans filtre, parce que la question posée porte sur
  la résolution ticker → CIK elle-même.
- **Taxonomie principale du périmètre bulk** : us-gaap 6 053, ifrs-full 587,
  et 367 émetteurs dont la taxonomie principale n'est ni l'une ni l'autre
  (`ffd` 182, aucune 121, `cef` 62, `spac` 1, `srt` 1).
- **Scripts** : `pass1_census.py` (recensement des tags), `pass1b_pairs.py`
  (sens de l'inclusion entre tags), `pass1c_payables.py` (couverture et
  rapports des dettes fournisseurs), `pass2_entities.py` (croisement
  tickers × bulk), `pass3_effect.py` (v6 contre v7, concept par concept).
  Tous hors réseau, tous dans le scratchpad de session.

---

## 1. Le défaut de capex, reproduit

| tag | EOG, exercices couverts | 2025 |
|---|---|---|
| `PaymentsToAcquirePropertyPlantAndEquipment` | — | — |
| `PaymentsToAcquireProductiveAssets` | — | — |
| `PaymentsToAcquireOilAndGasProperty` (dans la chaîne v6) | **6** | **269 M$** |
| `PaymentsToAcquireOilAndGasPropertyAndEquipment` (absent) | **19** | **6 115 M$** |

Six exercices contre dix-neuf, et un facteur 22,7 sur le dernier. Pour
4 461 M$ d'amortissements, le capex servi valait **6 %** de la dotation — d'où
l'indicateur `capex_coherence`, qui disait l'écart sans le corriger. Le FCFF
sortait à 9 190 M$ au lieu de 3 344 M$, **2,7 fois trop haut**.

---

## 2. Recensement des tags d'investissement sur le bulk

Tous les tags `Payments*` (us-gaap) et `Purchase*` / `Acquisition*` /
`Payments*` (ifrs-full) portant **au moins un fait annuel dans la devise de
présentation** de l'émetteur. **263 tags** sont recensés, dont **50**
relèvent de la famille « actifs productifs ». Les voici, avec le nombre d'émetteurs, le nombre d'exercices
couverts, et le nombre d'émetteurs qui portent ce tag **sans aucun tag de la
chaîne v6**.

| tag | émetteurs | exercices | dont SEULS | classement |
|---|---|---|---|---|
| `PaymentsToAcquirePropertyPlantAndEquipment` | 4 337 | 44 368 | — | **chaîne, rang 1** |
| `PaymentsToAcquireProductiveAssets` | 988 | 8 565 | — | **chaîne, rang 2** |
| ifrs `PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities` | 534 | 3 525 | — | **chaîne IFRS, rang 1** |
| `PaymentsToAcquireOtherProductiveAssets` | 344 | 1 615 | 26 | composante (« other ») |
| `PaymentsToDevelopSoftware` | 289 | 1 732 | 25 | incorporel |
| `PaymentsToAcquireOtherPropertyPlantAndEquipment` | 242 | 1 416 | 49 | composante (« other ») |
| `PaymentsForSoftware` | 228 | 1 300 | 7 | incorporel |
| `PaymentsForCapitalImprovements` | 226 | 1 782 | 80 | immobilier — entretien |
| `PaymentsToAcquireMachineryAndEquipment` | 174 | 745 | 40 | composante |
| `PaymentsToAcquireRealEstate` | 169 | 1 303 | 81 | immobilier — acquisition |
| `PaymentsToAcquireSoftware` | 123 | 567 | 7 | incorporel |
| `PaymentsToDevelopRealEstateAssets` | 92 | 889 | 48 | immobilier — développement |
| `PaymentsToAcquireEquipmentOnLease` | 92 | 553 | 3 | flotte louée à des tiers |
| `PaymentsForConstructionInProcess` | 76 | 429 | 15 | composante |
| ifrs `PurchaseOf…IntangibleAssets…OtherNoncurrentAssets` | 73 | 508 | — | **chaîne IFRS, rang 2** |
| **`PaymentsToAcquireOilAndGasPropertyAndEquipment`** | **59** | **375** | **16** | **ENTRE — rang 3** |
| `PaymentsToAcquireOilAndGasProperty` | 58 | 357 | — | **chaîne, rang 4** |
| `PaymentsToAcquireMineralRights` | 47 | 219 | 13 | minier — droits seuls |
| `PaymentsToExploreAndDevelopOilAndGasProperties` | 45 | 361 | 9 | énergie — flux DISJOINT |
| `PaymentsToAcquireMiningAssets` | 35 | 132 | 8 | minier |
| `PaymentsToAcquireOilAndGasEquipment` | 12 | 66 | 1 | énergie — équipement seul |
| ifrs `PurchaseOfMiningAssets` | 12 | 59 | 2 | minier |
| `PaymentsForFlightEquipment` | 8 | 86 | 0 | transport |
| ifrs `PurchaseOfOilAndGasAssets` | 7 | 35 | 2 | énergie |
| `PaymentsToAcquireTimberlands` | 5 | 54 | 0 | forestier |
| `PaymentsToAcquireWaterAndWasteWaterSystems` | 4 | 58 | 1 | services publics |

Le reste de la famille `PaymentsToAcquire*` recense des placements financiers
(`…Investments`, `…MarketableSecurities`, `…AvailableForSaleSecurities`,
`…EquityMethodInvestments`…) et des acquisitions d'entreprises
(`…BusinessesNetOfCashAcquired`, 2 671 émetteurs) : hors sujet, ce ne sont pas
des dépenses d'investissement industriel.

### 2.1 Le SENS de l'inclusion, mesuré et pas supposé

Pour chaque couple (tag de la chaîne, tag candidat) et chaque exercice déclaré
dans les deux par le même émetteur : combien de fois le candidat est-il plus
grand, et de combien ?

| couple (base → candidat) | base > | candidat > | égal | émetteurs | médiane candidat/base |
|---|---|---|---|---|---|
| `…OilAndGasProperty` → **`…OilAndGasPropertyAndEquipment`** | 17 | **29** | 10 | 15 | **1,00** |
| `…OilAndGasProperty` → `…ExploreAndDevelop…` | 29 | 102 | 4 | 22 | **3,56** |
| `…PropertyPlantAndEquipment` → `…ExploreAndDevelop…` | 21 | 34 | 4 | 19 | 5,41 |
| `…ProductiveAssets` → `…OilAndGasPropertyAndEquipment` | **62** | 8 | 1 | 12 | 0,78 |
| `…OilAndGasProperty` → `…OilAndGasEquipment` | 27 | 12 | 1 | 6 | 0,21 |
| `…PropertyPlantAndEquipment` → `…MiningAssets` | 40 | 18 | 2 | 17 | 0,25 |
| `…PropertyPlantAndEquipment` → `…MineralRights` | 53 | 36 | 7 | 21 | 0,56 |
| `…PropertyPlantAndEquipment` → `…OtherProductiveAssets` | 793 | 184 | 34 | 263 | 0,07 |
| `…PropertyPlantAndEquipment` → `…OtherPropertyPlantAndEquipment` | 227 | 99 | 149 | 163 | 1,00 |
| `…PropertyPlantAndEquipment` → `…WaterAndWasteWaterSystems` | 10 | 6 | 2 | 3 | 0,13 |
| `…PropertyPlantAndEquipment` → `PaymentsForFlightEquipment` | 22 | 10 | 1 | 6 | 0,78 |
| `…PropertyPlantAndEquipment` → `PaymentsForCapitalImprovements` | 168 | 87 | 82 | 103 | 0,99 |
| `…ProductiveAssets` → `PaymentsToAcquireRealEstate` | 81 | 72 | 6 | 36 | 0,92 |

**Une seule ligne autorise une insertion** : `…OilAndGasPropertyAndEquipment`
est plus grand que `…OilAndGasProperty` 29 fois contre 17, et égal 10 fois —
un total et sa composante, confondus quand l'émetteur n'achète pas de gisement.
Il passe **devant** `…OilAndGasProperty` et **derrière**
`…ProductiveAssets`, mesuré plus large (62 contre 8).

`…ExploreAndDevelop…` est le piège de ce tableau : il est **plus grand**, et
3,56 fois. Il n'entre pas, parce qu'il mesure autre chose — l'exploration et le
développement, pas l'acquisition. Le prendre ferait une série dont la ligne
2019 ne mesure pas la même chose que la ligne 2020. Un tag n'entre dans une
chaîne que s'il est **englobant par rapport à un tag déjà présent**, jamais
parce qu'il est plus grand ou mieux couvert.

### 2.2 Ce que l'insertion déplace — v6 contre v7, émetteur par émetteur

Deux extractions complètes par émetteur sur les 7 007, comparées concept par
concept.

| | |
|---|---|
| **émetteurs dont la série `capex` change** | **46** (sur les 59 porteurs du tag) |
| points **déplacés** (même année, autre valeur) | **18** |
| points **ajoutés** (année non couverte en v6) | **217** |
| points **perdus** | **0** (contrôlé par assertion) |
| amplitude médiane des points déplacés | **×1,001** |
| amplitude maximale | **×54,1** (EOG 2017 : 73,0 → 3 950,9 M$) |

Les quinze plus gros écarts :

| émetteur | exercice | v6 | v7 | rapport |
|---|---|---|---|---|
| EOG | 2017 | 73,0 M$ | 3 950,9 M$ | ×54,1 |
| EOG | 2023 | 144,0 | 5 385,0 | ×37,4 |
| EOG | 2024 | 146,0 | 5 353,0 | ×36,7 |
| EOG | 2025 | 269,0 | 6 115,0 | ×22,7 |
| EOG | 2019 | 328,0 | 6 152,0 | ×18,8 |
| EOG | 2022 | 393,0 | 4 619,0 | ×11,8 |
| NOG | 2021 | 37,9 | 410,4 | ×10,8 |
| PED | 2013 | 5,3 | 10,0 | ×1,9 |
| HPK | 2022 | 262,4 | **23,0** | **×0,1** |
| BSM | 2018 | 124,1 | **6,3** | **×0,1** |

**Deux points baissent, et c'est attendu** : chez HPK et BSM, l'englobant est
plus petit que la composante sur cet exercice — les 17 cas de la §2.1. Le
chiffre servi reste celui du tag le plus englobant, et `tag_used` dit lequel
c'est. Trancher au cas par cas sur la taille redonnerait à un `max` le rôle que
la déduplication INTRA-tag lui a retiré en v1.

Les 59 porteurs du tag couvrent tout le spectre de taille — `CVX`, `D`, `VLO`,
`RRC`, `SM`, `KOS`, `MGY`, `NRP` d'un côté, une quarantaine de micro-caps de
l'autre.

---

## 3. `accounts_payable` — couverture et rapports mesurés

Sur les émetteurs du bulk portant une devise de présentation : **5 739**
us-gaap et **585** ifrs-full.

### 3.1 Couverture par tag

| taxonomie | tag | émetteurs | exercices |
|---|---|---|---|
| us-gaap | **`AccountsPayableCurrent`** | **3 929** | 38 752 |
| us-gaap | `AccountsPayableAndAccruedLiabilitiesCurrent` | 1 359 | 9 913 |
| us-gaap | `AccountsPayableAndOtherAccruedLiabilitiesCurrent` | 604 | 2 798 |
| us-gaap | **`AccountsPayableTradeCurrent`** | **525** | 4 314 |
| us-gaap | `AccountsPayableCurrentAndNoncurrent` | 390 | 1 872 |
| ifrs-full | `TradeAndOtherCurrentPayables` | 422 | 2 940 |
| ifrs-full | **`TradeAndOtherCurrentPayablesToTradeSuppliers`** | **312** | 2 044 |
| ifrs-full | `TradeAndOtherPayables` | 193 | 1 052 |
| ifrs-full | **`TradeAndOtherPayablesToTradeSuppliers`** | **161** | 917 |

En gras, la chaîne retenue. Contrôle sur les créances, servies depuis la v4 :
`AccountsReceivableNetCurrent` 3 555, `ReceivablesNetCurrent` 675 (écarté),
`CurrentTradeReceivables` 354, `TradeReceivables` 228,
`TradeAndOtherCurrentReceivables` 349 (écarté).

### 3.2 Rapports entre candidats — qui est plus large que qui

Exercices déclarés dans les deux tags par le même émetteur.

| couple (a → b) | a > | b > | égal | médiane b/a | lecture |
|---|---|---|---|---|---|
| `…AndAccruedLiabilitiesCurrent` → `AccountsPayableCurrent` | 2 690 | 459 | 193 | **0,463** | le tag agrégé vaut **2,2×** les fournisseurs seuls |
| `…AndAccruedLiabilitiesCurrent` → `AccountsPayableTradeCurrent` | 1 269 | 26 | 12 | 0,439 | idem |
| `…AndOtherAccruedLiabilitiesCurrent` → `AccountsPayableCurrent` | 981 | 750 | 28 | 0,803 | plus large aussi |
| `AccountsPayableCurrent` → `AccountsPayableTradeCurrent` | 526 | 85 | 143 | **0,790** | la variante « trade » est la composante → rang 2 |
| ifrs `TradeAndOtherCurrentPayables` → `…ToTradeSuppliers` | 1 158 | 76 | 79 | **0,543** | le tag large vaut **1,84×** la variante fournisseurs |
| ifrs `…CurrentPayablesToTradeSuppliers` → `…PayablesToTradeSuppliers` | 96 | 54 | 112 | **1,000** | même grandeur → repli légitime |
| **contrôle** ifrs `CurrentTradeReceivables` → `TradeAndOtherCurrentReceivables` | 105 | 958 | 113 | **1,262** | écarté en v4 pour cette raison exacte |
| **contrôle** `AccountsReceivableNetCurrent` → `ReceivablesNetCurrent` | 222 | 614 | 318 | 1,016 | écarté en v4 (GE : 42,3 contre 24,1 Md$) |

**La ligne qui décide de la chaîne IFRS est le contrôle sur les créances.**
`TradeAndOtherCurrentPayables` couvre 422 émetteurs contre 312 : c'est le
meilleur tag disponible en couverture, et il est écarté parce que son jumeau
côté créances l'est déjà. Un ΔBFR dont la ressource est 1,84 fois plus large
que ses emplois serait biaisé dans un seul sens, sur tous les émetteurs IFRS,
sans rien pour le dire.

**388 émetteurs us-gaap n'ont QUE
`AccountsPayableAndAccruedLiabilitiesCurrent`** (plus 37 avec la variante
« other accrued »). Ils sortent à null. Servir leur tag agrégé leur donnerait
un poste fournisseurs deux fois trop grand, donc un ΔBFR faux, et rien dans le
payload ne le distinguerait d'un poste juste.

### 3.3 Couverture obtenue, et ce qu'elle débloque

| | us-gaap | ifrs-full |
|---|---|---|
| émetteurs servis en `accounts_payable` | **4 193 / 6 053 (69,3 %)** | **405 / 587 (69,0 %)** |
| dont par le tag de rang 1 | 3 846 | 303 |
| dont par le tag de repli | 344 | 105 |
| émetteurs avec les **trois** jambes du BFR sur ≥ 2 exercices communs | **2 183** | **255** |

**2 438 émetteurs** ont donc, dans un seul payload `/fundamentals/long`, de
quoi calculer une variation de besoin en fonds de roulement complète, dans une
devise unique, sur des exercices alignés. C'est ce que la présence du concept
débloque — la §2 de `docs/xbrl-concepts-v7.md` dit pourquoi le calcul n'entre
pas pour autant dans le flux de `/dcf`.

Le repli IFRS n'est pas décoratif : **105 émetteurs sur 405** sont servis par
lui seul, dont SAP et BHP, qui ne taguent pas la variante explicitement
courante.

---

## 4. L'entité vide — ampleur sur l'univers des tickers

Croisement des **10 422** entrées de `company_tickers.json` avec les 20 370
entrées de l'archive. Pour chaque ticker : le CIK est-il dans le bulk, porte-t-il
une taxonomie extraite, et l'extraction rend-elle au moins une série ?

| cas | tickers | dont regex US | part |
|---|---|---|---|
| **OK** — au moins une série | 8 188 | — | 78,6 % |
| **A** — CIK absent de l'archive | 1 262 | 1 248 | 12,1 % |
| **B** — CIK présent, aucune taxonomie extraite | 443 | 424 | 4,3 % |
| **C** — CIK présent, taxonomie extraite, **0 série** | **529** | **469** | **5,1 %** |

Le cas **C** est le défaut : la gate de la v4 ne l'attrape pas (l'émetteur
dépose bien en us-gaap ou ifrs-full), et l'endpoint sert 200 avec
`currency: null` et 37 séries vides. **469 tickers passent la regex US** et
atteignaient donc réellement `/fundamentals/long`, `/quality`,
`/valuation-bands`, `/shareholder-returns`, `/dcf` et `/cost-of-capital`.

Au niveau CIK (périmètre bulk, 7 007), **683 émetteurs** rendent un payload
sans aucune série : 367 relèvent du cas B (taxonomie `ffd`, `cef`, aucune) et
**316 du cas C**. L'écart avec les 529 tickers vient des unités et bons de
souscription, qui partagent le CIK de leur SPAC (`ACGC`, `ACGCU`, `ACGCW`).

### 4.1 Composition des 469

| profil | nombre |
|---|---|
| SPAC / société d'acquisition (nom portant « Acquisition ») | 192 |
| entité récente, CIK > 2 000 000, hors SPAC | 143 |
| fonds fermés et trusts | 72 |
| autres | 62 |

345 ont un CIK supérieur à 2 000 000 (donc créé récemment) ; **54 ont un CIK
inférieur à 1 500 000**, c'est-à-dire des sociétés anciennes. C'est là que se
trouvent les cas qui comptent :

| ticker | CIK | entité | faits sous ce CIK |
|---|---|---|---|
| `XOM` | 2115436 | Exxon Mobil Corporation | 10-Q, POSASR |
| `CNI` | 16868 | Canadian National Railway | **7 028 faits us-gaap, tous en 6-K** |
| `EAI` | 7323 | Entergy Corporation | 466 faits, tous en 10-Q |
| `TY` | 99614 | Tri-Continental Corporation | N-CSRS (fonds fermé) |
| `SOR` | 91847 | Source Capital | N-CSRS |
| `NRT` | 72633 | North European Oil Royalty Trust | — |
| `CSDX` | 1106861 | CS Diagnostics Corp | — |
| `SPCX` | 1181412 | Space Exploration Technologies | — |

**Trois causes différentes, et seule la liste des formes les distingue.** `XOM`
pointe sur la mauvaise entité. `CNI` pointe sur la bonne, mais tout son XBRL
est en 6-K, forme délibérément exclue depuis la v3 (conventions d'échelle).
`TY` est un fonds fermé qui ne dépose que des N-CSRS. C'est pour cela que le
refus servi **nomme les formes réellement déposées** : un message identique
pour les trois n'apprendrait rien.

### 4.2 Y a-t-il un « bon CIK » à préférer ?

Index de l'`entityName` des 20 370 entrées de l'archive (lecture des 400
premiers octets de chaque entrée : le champ est le deuxième du JSON).
Normalisation : minuscules, ponctuation retirée, suffixes juridiques retirés
(`inc`, `corp`, `ltd`, `plc`, `holdings`, `group`…). Pour chaque ticker des cas
B et C, on cherche un autre CIK de même nom normalisé portant, lui, des séries.

**Résultat : 5 tickers sur 972 (0,5 %).**

| ticker | CIK résolu | CIK frère | concepts servis par le frère | profondeur | le frère est-il dans `company_tickers.json` ? |
|---|---|---|---|---|---|
| `XOM` | 2115436 | **34088** | 30 | 2006-2025 | **non** |
| `NVRI` | 2104052 | **45876** | 33 | 2007-2025 | non |
| `DMRC` | 2119322 | **1438231** | 29 | 2008-2025 | non |
| `CLBK` | 2115119 | **1723596** | 22 | 2015-2025 | non |
| `CBAT` (cas B) | 2086841 | **1117171** | 34 | 2008-2025 | non |

**4 cas C sur 529.** Une résolution qui préfère le CIK porteur de faits
règlerait 0,8 % du défaut, au prix :

- d'une **heuristique de nom** — chaque règle de normalisation est un pari, et
  deux homonymes fusionneraient leurs comptes en silence ;
- d'un **index de toute l'archive** que le service n'a pas (il télécharge un
  CIK par requête), ou d'appels SEC supplémentaires sous `SEC_LIMITER` pour
  469 tickers, au service de ce rapprochement par nom ;
- d'un chiffre servi dont la provenance ne serait plus celle que le ticker
  désigne.

Le refus nommé, lui, couvre **529 tickers sur 529**. C'est l'arbitrage retenu.
Les quatre CIK frères sont nommés ici et dans les limites connues de la
décision : la donnée existe, l'API dit qu'elle existe peut-être ailleurs, elle
ne la sert pas.

> **Post-scriptum du 2026-09-19 — rouvert et tranché autrement.** L'ouverture
> laissée en §7.3 (« c'est l'heuristique de nom qui est refusée, pas la
> résolution ») a été instruite : `docs/phase0/cik-entite-vide.md`. La SEC
> publie bien un lien ticker → CIK indépendant de `company_tickers.json` —
> l'agrégat `entity_filter` du full-text, où le ticker est écrit à côté du CIK —
> et il nomme un candidat pour **23** tickers, dont les quatre CIK frères de
> cette section. **Mais douze de ces 23 candidats sont une autre société** :
> `GORO` pointerait sur Gold Resource Corp, `SHOT` sur une société dont l'actif
> vaut 31 M$ contre 218 M$. Ce qui tranche n'est donc ni le nom, ni le numéro de
> dossier Exchange Act, ni le `8-K12B`, ni la continuité des dépôts (les trois
> ont été mesurés et rejetés, §4 du nouveau rapport) : c'est le **recoupement
> chiffré des faits XBRL des deux entités**, zéro contradiction tolérée.
> Résultat : **3 substitutions** (`XOM`, `CLBK`, `DMRC`) et **531 refus
> conservés** sur les 534 du cas C au 2026-09-19. Et la mesure qui achève le
> débat sur le nom : les deux CIK de `XOM` **et** ceux de `NVRI` portent un
> `entityName` identique au caractère près, or `NVRI` se contredit 116 fois.

---

## 5. Non-régression — sur 7 007 émetteurs, pas sur trois titres

Deux extractions complètes par émetteur (v6 et v7), comparaison **concept par
concept, point par point**, sur `value`, `tag_used`, `taxonomy`, `form`,
`filed`, `end` et `year`, plus `unit` et `period_type` par bloc. Tous les
concepts sauf les deux touchés (`capex`, `accounts_payable`).

**0 écart sur 7 007 émetteurs.**

Contrôle de couverture, côté v7 moins v6 :

| variation de `concepts_with_data` | émetteurs |
|---|---|
| +0 | 2 407 |
| +1 | 4 586 |
| +2 | 14 |

+1 = `accounts_payable` gagné. +2 = `accounts_payable` **et** `capex`, chez
14 émetteurs énergie qui ne taguaient aucun tag de la chaîne v6. Aucune
variation négative : **aucun émetteur ne perd un concept**.

---

## 6. Effet sur `financial_metrics` (le bulk du screener)

| | |
|---|---|
| émetteurs dont **au moins un ratio** change | **0** |
| émetteurs dont une **entrée brute** change | **0** |
| temps de parse, v6 | 55,0 s |
| temps de parse, v7 | **52,2 s** |

**Zéro, et ce n'est pas une déception : c'est la vérification que la table du
screener ne lit pas ces deux postes.** `METRIC_COLUMNS` porte `roe`, `roa`,
`net_margin`, `operating_margin`, `lt_debt_to_equity`, `current_ratio` et les
trois CAGR ; `RAW_INPUTS` porte `revenues`, `net_income`,
`stockholders_equity`, `assets`. Ni le capex ni les dettes fournisseurs n'y
entrent. Un chiffre non nul aurait signalé un effet de bord — l'absence d'effet
de bord se mesure, elle ne se suppose pas.

L'écart de temps de parse (−2,8 s, soit −5 %) est **du bruit** : la v7 est
extraite en second, sur un objet déjà chaud en cache CPU. Le coût réel d'un tag
de plus dans une chaîne et d'un concept de plus sur 37 est sous le bruit de
mesure. Rapporté à l'ingestion documentée (~280 s au total, dont ~55 s de
parse pur), **le surcoût est nul à la seconde près**.

Parcours complet des mesures de cette section : 282,9 s de mur pour 7 007
émetteurs × 2 extractions × 1 calcul de ratios.

---

## 7. Ce qui reste ouvert

1. **Le ΔBFR n'entre pas dans le FCFF.** Les trois jambes sont là (2 438
   émetteurs les ont toutes les trois sur ≥ 2 exercices), la mesure de l'effet
   sur la valeur par action et la croissance implicite de **tous** les
   émetteurs n'est pas faite. Procédure de fermeture : reprendre le panel de la
   §3.3, calculer FCFF avec et sans ΔBFR sur l'exercice de référence, mesurer
   la distribution du déplacement, puis décider — avec son propre bump de
   contrat côté `/dcf`.
2. **Le 6-K reste hors `ANNUAL_REPORT_FORMS`.** `CNI` et les déposants MJDS du
   même profil sont refusés alors que leurs faits existent sous le bon CIK.
   Mesurer combien d'émetteurs sont exactement dans ce cas, et si les
   conventions d'échelle du 6-K posent le problème mesuré en v3, est un
   chantier à part.
3. ~~**Les 4 CIK frères** (§4.2) restent refusés.~~ **Fermé le 2026-09-19** —
   trois d'entre eux (`XOM`, `CLBK`, `DMRC`) sont servis, le quatrième
   (`NVRI`) reste refusé sur une contradiction chiffrée, et `CBAT` n'a aucun
   point commun. Cf. le post-scriptum de la §4.2 et
   `docs/phase0/cik-entite-vide.md`.
4. **Aucun tag sectoriel de la §2 n'est réexaminé.** Si un émetteur suivi sort
   un jour avec `capex_coherence` en `capex_below_depreciation` et un seul tag
   de la §2 pour tout investissement, la question se reposera — avec, comme
   ici, la mesure d'abord.
