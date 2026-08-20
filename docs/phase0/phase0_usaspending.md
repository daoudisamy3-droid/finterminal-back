# Phase 0 — Contrats d'État USAspending

**Chantier 7.** Étude de faisabilité, lecture seule. Aucun code, aucune branche.

Mesures du **2026-08-19**, contre `api.usaspending.gov`. Le réseau du conteneur
atteint l'API sans restriction — tout ce qui suit est mesuré, rien n'est décrit
d'après la documentation sauf mention explicite.

---

## Verdict

# DÉCONSEILLÉ

**Le matching entité ne peut pas être rendu déterministe, et l'échec n'est pas
détectable depuis la donnée.**

Trois mesures suffisent à trancher :

1. **Le même ticker rend 5 montants différents selon la chaîne cherchée.** RTX :
   `2 704 523 $`, `21 390 521 415 $`, `891 661 517 $`, `0 $`, ou `6 571 691 $`.
   Un facteur **7 910** entre deux libellés également légitimes — et c'est le
   nom légal exact du déposant SEC (« RTX Corporation ») qui donne le pire.

2. **La vérification par adresse SEC, qui semblait sauver le matching, produit
   un faux positif silencieux.** L'UEI `PPLZG8J3N9D4` correspond au nom *et* à
   la rue *et* au code postal du siège RTX déclaré à la SEC, et affiche
   **204,3 Md$ sur toute la période** — tous les signaux au vert. Son total
   **FY2025 est de 13,6 M$**, contre **23,5 Md$** pour l'agrégat « RAYTHEON ».
   Une sous-estimation de **~1 700×**, présentée avec un badge « vérifié ».

3. **Le ratio contrats/CA est faux dans les deux sens, structurellement.** LMT
   sort à **101,2 % du chiffre d'affaires** (les obligations sont
   pluriannuelles, le CA est annuel), MSFT à **0,16 %** (Microsoft vend par
   revendeurs, qui sont les titulaires de rang 1). Aucun de ces deux écarts ne
   se corrige par un meilleur matching.

La source elle-même est excellente : ouverte, gratuite, fraîche à ~2 jours,
rapide, riche. **Le problème n'est pas USAspending, c'est le pont entre un
ticker et une entité fédérale — pont qui n'existe pas.**

Une version étroite reste envisageable au prix d'une curation manuelle
(§8), et il existe une alternative qui répond mieux à la question métier (§9).

---

## 1. Accès — mesuré

### 1.1 API ouverte, sans clé

| test | résultat |
|---|---|
| `GET /api/v2/references/toptier_agencies/` sans header | **HTTP 200**, 52 817 o |
| `POST /api/v2/recipient/` sans header | **HTTP 200** |
| En-têtes de quota (`X-RateLimit-*`, `Retry-After`) | **aucun exposé** |
| Aucun 429 rencontré sur ~250 requêtes de l'étude | — |

Aucune clé, aucune inscription, aucun jeton. C'est la source la plus ouverte
rencontrée jusqu'ici — plus encore que FINRA, dont la documentation annonce une
clé obligatoire.

### 1.2 Latences

| appel | latence | payload |
|---|---|---|
| `POST /recipient/` (recherche, 100 résultats) | 2,9 s | 8,6 Ko |
| `GET /recipient/{id}/` (fiche) | 0,78 s | ~2 Ko |
| `POST /search/spending_by_category/awarding_agency/` | **1,16 s** | 1,5 Ko |
| `POST /search/spending_by_award/` | 0,90 s | variable |

**L'agrégation par agence est excellente** : une requête, 1,16 s, 1,5 Ko, et le
résultat est directement affichable. Rien à télécharger en masse.

### 1.3 Profondeur et fraîcheur

| | |
|---|---|
| Profondeur via API | **2007-10-01** (message explicite de l'API) |
| Profondeur via bulk download | 2000-10-01 |
| Dernier award modifié (LMT, au 2026-08-19) | **2026-08-17 07:51:32** |
| **Décalage de publication** | **~2 jours** |

C'est **dix fois plus frais que FINRA** (11 à 25 jours). Sur ce critère, la
source est irréprochable.

### 1.4 Filtrage par UEI — déterministe et bon marché

```
POST /api/v2/search/spending_by_category/awarding_agency/
{"filters":{"recipient_search_text":["ZFN2JJXBLZT3"],
            "time_period":[{"start_date":"2024-10-01","end_date":"2025-09-30"}],
            "award_type_codes":["A","B","C","D"]}}
```

→ LMT, FY2025, en 1,16 s :

| agence | montant |
|---|---|
| Department of Defense | 63 941 564 050 |
| NASA | 682 909 341 |
| Department of Homeland Security | 64 994 362 |
| Department of Transportation | 28 292 992 |
| Department of Justice | 11 348 557 |
| General Services Administration | 2 826 000 |

**Une fois l'UEI connu, tout le reste est déterministe, rapide et propre.**
C'est le seul maillon manquant — mais il est manquant.

---

## 2. Le matching entité — la mesure qui décide

### 2.1 Aucun identifiant croisable avec la SEC

Fiche récipiendaire complète du parent Lockheed
(`GET /api/v2/recipient/b97d19b0-…-P/`), **toutes les clés servies** :

```
name · alternate_names · duns · uei · recipient_id
parent_id · parent_duns · parent_uei · parent_name · parents
business_types · location
total_transaction_amount · total_transactions
total_face_value_loan_amount · total_face_value_loan_transactions
```

**Ni CIK, ni EIN, ni ticker, ni LEI, ni CUSIP.** Idem sur les awards détaillés :
`spending_by_award` rend `recipient_id`, `Recipient Name`, `Awarding Agency` —
aucun identifiant de marché.

Côté SEC en revanche, `data.sec.gov/submissions/CIK…json` porte **l'EIN pour
les 10 tickers testés** (LMT `521893632`, RTX `060570975`, AAPL `942404110`…).
Le pont existerait si USAspending exposait l'EIN. **Il ne l'expose pas.**

Il reste donc **le nom** et **l'adresse**. Les deux ont été mesurés.

### 2.2 Le nom : un même ticker, cinq montants

Recherche `POST /recipient/`, tri par montant décroissant, entité de niveau
parent la plus élevée :

| ticker | chaîne cherchée | entités | **montant du top parent** | nom retenu |
|---|---|---|---|---|
| **RTX** | `RTX Corporation` | 10 | **2 704 523** | RTX CORPORATION |
| **RTX** | `RTX` | 351 | **21 390 521 415** | RTX CORP |
| **RTX** | `Raytheon` | 218 | **891 661 517** | RAYTHEON/**LOCKHEED MARTIN** JAVELIN JV |
| **RTX** | `Raytheon Technologies` | 0 | **0** | — |
| **RTX** | `Raytheon Company` | 136 | **6 571 691** | RAYTHEON COMPANY |

**Écart de 7 910× entre deux libellés également défendables.** « RTX
Corporation » est le nom exact du déposant SEC ; c'est celui qui donne le pire
résultat. Et « Raytheon » remonte une **coentreprise avec Lockheed**, c'est-à-dire
le concurrent.

### 2.3 Le nom, sur dix tickers

| ticker | chaîne | entités | top parent | verdict |
|---|---|---|---|---|
| LMT | `Lockheed Martin` | 272 | 64 103 291 958 · LOCKHEED MARTIN CORP | plausible |
| RTX | `RTX Corporation` | 10 | 2 704 523 · RTX CORPORATION | **faux** |
| BA | `Boeing` | 162 | 26 840 211 883 · THE BOEING COMPANY | plausible |
| EOG | `EOG Resources` | 0 | — | aucun |
| EOG | `EOG` | 1 979 | 8 152 296 · **GÉOGRAPHIC INFORMATION SERVICES** | **faux** |
| XOM | `Exxon Mobil` | 17 | 11 332 719 · EXXON MOBIL CORP | douteux |
| AAPL | `Apple` | 9 155 | 29 664 371 · **CITY OF APPLETON** | **faux** |
| MSFT | `Microsoft` | 13 | 384 297 015 · MICROSOFT CORPORATION | plausible |
| JNJ | `Johnson & Johnson` | 149 | 22 685 · JOHNSON & JOHNSON HEALTHCARE | **faux** |
| AXON | `Axon Enterprise` | 22 | 121 240 351 · AXON ENTERPRISE, INC. | plausible |
| LULU | `Lululemon` | 0 | — | aucun (légitime) |

**Deux échecs sont irrattrapables par principe** :

- **`Apple` matche « CITY OF APPLETON »** — une ville du Wisconsin. Le mot
  « Apple » est un préfixe d'« Appleton ».
- **`EOG` matche « G**EOG**RAPHIC INFORMATION SERVICES »** — la recherche est
  en sous-chaîne, `EOG` vit à l'intérieur de `gEOGraphic`.

Un ticker court est structurellement inutilisable comme clé de recherche.

### 2.4 L'adresse : meilleure, et c'est le piège

Idée : chercher par nom, puis **vérifier** l'entité contre l'adresse du siège
déclarée à la SEC (`submissions.addresses.business`). Cela transforme un
rapprochement flou en rapprochement corroboré.

| ticker | adresse SEC | vérification | montant retenu |
|---|---|---|---|
| LMT | 6801 ROCKLEDGE DR, BETHESDA MD 20817 | **code postal + rue** | 64 103 291 958 |
| RTX | 1000 WILSON BLVD, ARLINGTON VA 22209 | **code postal + rue** | 21 390 521 415 |
| BA | 929 LONG BRIDGE DR, ARLINGTON VA 22202 | code postal | 26 840 211 883 |
| XOM | 22777 SPRINGWOODS VILLAGE PKWY, SPRING TX | code postal | 11 332 719 |
| AAPL | ONE APPLE PARK WAY, CUPERTINO CA 95014 | code postal | 30 520 |
| MSFT | ONE MICROSOFT WAY, REDMOND WA 98052 | code postal | 384 297 015 |
| AXON | 17800 N. 85TH ST, SCOTTSDALE AZ 85255 | code postal | 121 240 351 |
| EOG | 1111 BAGBY, HOUSTON TX 77002 | **aucune** | — |
| JNJ | ONE J&J PLZ, NEW BRUNSWICK NJ 08933 | **aucune** | — |
| LULU | 1818 CORNWALL AVE, VANCOUVER (Canada) | **aucune** | — |

**7 vérifiés sur 10.** Et le résultat semble spectaculaire : RTX passe de
2,7 M$ (nom) à 21,4 Md$ (adresse), corrigé d'un facteur 7 900. `AAPL` cesse de
pointer sur une ville du Wisconsin. On tient une méthode.

**C'est faux, et la section suivante le démontre.**

Deux réserves déjà visibles : `JNJ` est un **faux négatif** (Johnson & Johnson
a bel et bien des contrats fédéraux), et 5 des 7 vérifications ne tiennent que
sur le **code postal**, qui couvre des centaines d'immeubles.

### 2.5 Le faux positif RTX — la mesure qui condamne la feature

L'UEI `PPLZG8J3N9D4` coche **tous** les critères de confiance :

| signal | valeur |
|---|---|
| nom | `RTX CORP` |
| adresse USAspending | 1000 WILSON BLVD, ARLINGTON VA 22209 |
| adresse SEC de RTX | 1000 WILSON BLVD, ARLINGTON VA 22209 |
| rapprochement | **code postal ET rue** |
| `recipient_level` | `P` (parent) |
| `total_transaction_amount` | **204 308 516 702 $** · 346 678 transactions |

Une entité parente, au nom exact, à l'adresse exacte, avec 204 Md$ d'historique.
N'importe quel algorithme de confiance la retient, et n'importe quel relecteur
la valide.

Or, **le même UEI, par année fiscale fédérale** :

| période | montant | transactions |
|---|---|---|
| toutes années | 204 308 516 702 | 346 678 |
| FY2024 | 1 292 880 351 | 6 069 |
| **FY2025** | **13 567 111** | **481** |

Et l'agrégat par nom sur la même période :

| filtre, FY2025, contrats A/B/C/D | montant |
|---|---|
| UEI `PPLZG8J3N9D4` (vérifié) | **12 101 785** |
| chaîne `RTX` | 7 394 487 111 |
| chaîne `RAYTHEON` | **23 508 660 503** |

**Le rapprochement le plus rigoureux qu'on puisse construire rend 12,1 M$ là
où la réalité approche 23,5 Md$ — un facteur 1 943.**

Explication : RTX s'est réorganisé, et l'activité fédérale a migré vers des UEI
de filiales (Raytheon Company, Collins Aerospace, Pratt & Whitney). L'UEI du
parent est **vidé**, mais conserve son historique de 204 Md$ qui le fait
paraître vivant. **Rien dans la donnée ne signale la bascule.**

C'est exactement le mode de défaillance que la doctrine du projet interdit :
un chiffre faux, très en dessous du vrai, servi avec assurance, et
indétectable sans une vérité terrain qu'on n'a pas.

### 2.6 Le rollup parent est partiel, et l'écart varie sans règle

Comparaison, FY2025, contrats A/B/C/D, entre le filtre par UEI vérifié et le
filtre par nom :

| ticker | filtre UEI | filtre nom | **écart** |
|---|---|---|---|
| **MSFT** | 531 371 633 | 534 058 742 | −0,5 % |
| **BA** | 22 582 759 664 | 24 057 893 610 | −6,2 % |
| **LMT** | 64 734 245 175 | 75 954 132 796 | **−14,8 %** |
| **RTX** | 12 101 785 | 23 508 660 503 | **−99,95 %** |

**Aucune relation stable.** L'écart va de 0,5 % à 99,95 %, et rien dans la
donnée ne dit dans quel cas on se trouve.

Structure sous-jacente, mesurée sur « lockheed » : **287 entités**, dont
**155 portent exactement le nom « LOCKHEED MARTIN CORPORATION »**. Les niveaux
`P` (71), `C` (197) et `R` (19) ne sont pas disjoints — **le même UEI apparaît
comme parent ET comme enfant**. Et le DUNS `834951691` porte **deux UEI
distincts** (`ZFN2JJXBLZT3` et `JSQTW5L2SSM1`), séquelle de la migration
DUNS → UEI de 2022.

À la décharge de la source, le parent **agrège réellement** : ses
`alternate_names` listent 27 raisons sociales, dont `SIKORSKY AIRCRAFT
CORPORATION` (acquis en 2015), `DERCO AEROSPACE`, `ZETA ASSOCIATES`,
`LOCKHEED MARTIN CANADA`. Le mécanisme existe. Il est simplement incomplet, et
son taux de complétude n'est ni publié ni inférable.

---

## 3. La donnée elle-même

### 3.1 Obligations, pas décaissements

| champ demandé | servi |
|---|---|
| `Award Amount` | ✅ montant **engagé** (obligation) |
| `Total Outlays` | **`None`** sur tous les awards testés |
| `Total Obligations` | **`None`** |

Les décaissements (*outlays*) existent au niveau des comptes budgétaires
(fichier C du DATA Act), **pas de façon fiable par award**. Ce qu'on afficherait
serait donc **l'engagement**, jamais l'argent versé.

Libellé honnête obligatoire : « montants **engagés** par l'État », pas
« reçus », pas « versés », et surtout pas « chiffre d'affaires public ».

### 3.2 Année fiscale fédérale ≠ exercice de la société

L'exercice fédéral court **d'octobre à septembre**. Les sociétés testées :

| ticker | clôture (mesurée en base) | recouvrement avec la FY fédérale |
|---|---|---|
| LMT, RTX, BA, AXON | 31 décembre | **9 mois sur 12** — 25 % hors période |
| MSFT | 30 juin | décalage de 3 mois, autre sens |

Tout ratio croisant les deux compare des fenêtres qui ne se superposent qu'aux
trois quarts, et le décalage **change d'une société à l'autre**.

### 3.3 Couverture par type

`award_type_codes` sépare contrats (`A`,`B`,`C`,`D`), IDV, subventions, prêts,
aides directes. La séparation est propre et le filtre fonctionne. Pour une
société cotée, seuls les contrats et IDV ont du sens — les subventions visent
essentiellement collectivités et universités.

---

## 4. Le ratio contrats / CA — seconde défaillance, indépendante

En croisant avec `financial_metrics.revenues` de notre propre base :

| ticker | CA (base) | contrats FY2025 (UEI) | **ratio** | contrats (nom) | **ratio** |
|---|---|---|---|---|---|
| **LMT** | 75,048 Md | 64,73 Md | 86,3 % | 75,95 Md | **101,2 %** |
| **RTX** | 88,603 Md | 12,1 M | **0,014 %** | 23,51 Md | 26,5 % |
| **BA** | 89,463 Md | 22,58 Md | 25,2 % | 24,06 Md | 26,9 % |
| **MSFT** | 331,839 Md | 531 M | **0,16 %** | 534 M | 0,16 % |
| **AXON** | 2,780 Md | 121 M | 4,4 % | — | — |

Deux absurdités, de natures différentes :

**LMT à 101,2 % du chiffre d'affaires.** Une obligation est un engagement
**pluriannuel** enregistré à la signature ; le CA est reconnu à la livraison.
Les deux ne sont pas commensurables. Corollaire mesuré : LMT passe de
**32,2 Md$ en FY2024 à 65,4 Md$ en FY2025** — un doublement — alors que la part
réellement publiée par l'entreprise (≈ 73 % du CA) bouge à peine. Le ratio
mesurerait le **calendrier des signatures**, pas la dépendance.

**MSFT à 0,16 %.** Microsoft vend au fédéral par revendeurs et intégrateurs :
le titulaire de rang 1 est le revendeur, pas Microsoft. USAspending ne voit que
le rang 1. La dépendance réelle est invisible **par construction**, et cela vaut
pour tout éditeur de logiciel, tout industriel qui livre en sous-traitance,
toute société vendant sur véhicule GSA.

Ces deux écarts **ne se corrigent par aucun matching**. Ils tiennent à ce que
la donnée mesure.

---

## 5. Licence

Données publiées sous obligation légale — **FFATA (2006)** puis **DATA Act
(2014)** — sur le site officiel de transparence budgétaire fédérale. Œuvre du
gouvernement fédéral américain, donc **domaine public** (17 U.S.C. § 105).

Aucune clause de licence restrictive, aucune exigence d'attribution, aucune
limite d'usage commercial n'a été trouvée sur le site ni dans les en-têtes de
l'API. **Aucun frein juridique** — contrairement à FINRA dont l'usage non
commercial est explicitement cadré.

C'est le seul volet du dossier qui est plus favorable que FINRA.

---

## 6. Ce qu'on aurait construit, et pourquoi il ne faut pas

Pour être complet, l'architecture était prête et tenait debout :

- **table `government_contractors`** : `symbol` → `uei`, construite une fois,
  vérifiée à l'adresse SEC, avec un `match_confidence` ;
- **à la demande + cache 24 h** ensuite : `spending_by_category/awarding_agency`
  répond en 1,16 s, aucun besoin d'ingestion ;
- endpoint `GET /ticker/{symbol}/government-contracts`, payload avec agrégats
  annuels, top agences, et `null` sur le ratio si le matching est incertain.

**Ce qui la condamne n'est pas l'architecture, c'est que `match_confidence` ne
peut pas être calculé.** RTX obtient le score maximal — nom exact, rue exacte,
code postal exact, niveau parent, 204 Md$ d'historique — et se trompe d'un
facteur 1 700. Un indicateur de confiance qui donne 100 % à une réponse fausse
est pire qu'aucun indicateur : il transforme une erreur en promesse.

Et le repli « `null` si incertain » ne sauve rien, puisque **le cas dangereux
ne se présente pas comme incertain**.

---

## 7. Ce que je n'avais pas anticipé

1. **Un rapprochement parfait peut être un faux positif total.** Je pensais que
   l'adresse rendrait le matching déterministe — c'était l'objet du §2.4, et
   j'y ai cru dix minutes. RTX montre qu'un UEI vérifié sur le nom *et* la rue
   *et* le code postal peut être une coquille vide. La vérification portait sur
   l'**identité**, pas sur l'**activité courante**.
2. **`total_transaction_amount` est un piège d'ergonomie.** C'est le champ le
   plus visible de la fiche, et il est cumulé depuis 2000. Un UEI mort affiche
   204 Md$. Rien ne signale qu'il ne reçoit plus rien.
3. **La recherche est en sous-chaîne, sans limite de mot.** `EOG` matche
   `gEOGraphic`, `Apple` matche `Appleton`. Les tickers courts sont
   inutilisables, et rien dans l'API ne permet d'exiger un mot entier.
4. **Le même DUNS porte deux UEI.** Séquelle de la migration DUNS → UEI de
   2022 ; les montants se répartissent entre les deux sans champ de liaison.
5. **`recipient_level` P et C ne sont pas des ensembles disjoints** : le même
   UEI apparaît dans les deux, ce qui rend toute somme sur les résultats de
   recherche fausse par double comptage.
6. **Les décaissements n'existent pas par award.** Je m'attendais à un choix
   obligations/outlays ; il n'y en a pas, seules les obligations sont servies.
7. **Le ratio dépasse 100 % du CA sur le cas le plus favorable.** LMT est le
   ticker où le matching fonctionne le mieux, et c'est celui qui produit le
   chiffre le plus absurde.
8. **La sous-traitance est invisible et non signalée.** MSFT à 0,16 % n'est pas
   une erreur de matching mais une propriété de la donnée : USAspending ne voit
   que le rang 1. Aucun champ n'avertit que l'entité vend par revendeurs.

---

## 8. La seule version défendable, si tu y tiens

Une feature honnête est possible, mais elle change de nature : **ce n'est plus
une source automatisée, c'est un jeu de données curé à la main.**

Conditions, toutes nécessaires :

1. **Liste blanche explicite**, 20 à 40 tickers maximum, uniquement des
   contractants de rang 1 assumés (défense, services gouvernementaux,
   aérospatial). Hors liste, l'endpoint ne répond pas — il ne devine pas.
2. **UEI vérifié à la main contre le 10-K**, en recoupant le montant
   USAspending avec la part de CA gouvernemental que la société **publie
   elle-même**. Un écart supérieur à ~20 % disqualifie l'entrée.
3. **Re-validation à chaque exercice.** RTX prouve qu'une entrée juste devient
   fausse sans préavis lors d'une réorganisation. Une entrée non revalidée
   depuis un an se désactive automatiquement.
4. **Libellé « montants engagés par l'État (obligations) »**, jamais « chiffre
   d'affaires public », jamais « reçu ».
5. **Aucun ratio contrats/CA.** Ni en pourcentage, ni en jauge, ni en
   comparaison sectorielle. Les §3.2 et §4 l'interdisent.
6. **Année fiscale fédérale affichée comme telle** (« FY2025 fédéral,
   oct. 2024 – sept. 2025 »), jamais alignée sur l'exercice de la société.

Coût : quelques heures de curation initiale, plus une revalidation annuelle
par ticker. Bénéfice : un bloc « répartition par agence » exact sur ~30 valeurs
de défense. **À mettre en balance avec le fait que ces sociétés publient
elles-mêmes le chiffre, mieux et audité** — cf. §9.

---

## 9. Contre-proposition : la société le dit mieux que l'État

La question métier — « quelle est la dépendance de cette société à la commande
publique ? » — a une réponse **déjà audité et déjà déterministe** : les
émetteurs concernés la publient dans leur 10-K, au titre de la concentration
clients (ASC 280).

Lockheed Martin écrit sa part de ventes au gouvernement américain. Boeing
sépare son segment défense. RTX ventile par segment et par client. C'est :

- **rattaché au bon exercice** — celui de la société, pas l'année fédérale ;
- **du chiffre d'affaires**, pas des obligations pluriannuelles ;
- **inclusif de la sous-traitance**, donc juste sur MSFT comme sur LMT ;
- **rattaché au CIK**, donc déterministe — le problème du §2 disparaît.

Et surtout : **le pipeline existe déjà**. `xbrl_facts` et
`scripts/refresh_bulk_facts.py` lisent déjà `companyfacts.zip`, et
`/fundamentals/long` sert déjà des séries annuelles par concept.

Réserve honnête à vérifier avant de s'y engager : la concentration client est
souvent en **texte narratif** plutôt qu'en fait XBRL balisé, et la couverture
par tag (`ConcentrationRiskPercentage1` et voisins) reste à mesurer. C'est une
phase 0 à part entière — mais elle part d'un identifiant déterministe, ce qui
est exactement ce qui manque ici.

**Recommandation : abandonner USAspending, ouvrir une phase 0 sur la
concentration client XBRL.**

---

## 10. Récapitulatif des coûts mesurés

| | mesuré |
|---|---|
| Clé API requise | **non** |
| Coût | **0 €** |
| Quota / throttling observé | **aucun** sur ~250 requêtes |
| Agrégat annuel par agence, 1 société | **1,16 s** · 1,5 Ko |
| Fiche récipiendaire | 0,78 s |
| Recherche de récipiendaires (100 résultats) | 2,9 s · 8,6 Ko |
| Profondeur | API 2007-10-01 · bulk 2000-10-01 |
| **Fraîcheur** | **~2 jours** |
| Licence | domaine public fédéral, aucune restriction trouvée |
| Identifiant croisable SEC | **aucun** |
| Entités pour « lockheed » | **287**, dont 155 au nom strictement identique |
| Écart max entre deux libellés d'un même ticker | **7 910×** (RTX) |
| Écart du meilleur rapprochement vs réalité | **1 943×** (RTX, FY2025) |
| Tickers correctement rapprochés par nom | **4 / 10** |
| Tickers vérifiés par adresse | 7 / 10, **dont 1 faussement** |
| Ratio contrats/CA sur le meilleur cas | **101,2 %** (LMT) |

---

*Rapport non commité. Mesures reproductibles : sondages en scratchpad de
session, aucun fichier ajouté au dépôt.*
