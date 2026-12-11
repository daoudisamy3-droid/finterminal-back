# P14 — Prix mensuels des matières premières (Banque mondiale) : les mesures

Chantier **Parallèle, lot P14**. Mesures prises le **11/12/2026** depuis le
poste, sans clé et sans compte, en-tête `FinTerminal-research/1.0`.

Ce document complète [`docs/parallele/P14.md`](../parallele/P14.md), qui a
établi que la source répond. Il dit ce qu'elle contient — et **cinq de ses
constats corrigent ce relevé-là**.

## 1. L'URL FIGE LE MILLÉSIME, et trois URL répondent 200

C'est le constat central du lot, et il invalide la façon la plus naturelle de
câbler cette source.

| identifiant de document | octets | `Last-Modified` | dernière période | retard au 11/12/2026 |
| --- | ---: | --- | --- | ---: |
| `5d903e84…-0350012021` | 765 246 | 2025-01-03 | **2024M12** | **24 mois** |
| `18675f1d…-0050012025` | 778 415 | 2026-01-14 | **2025M12** | **12 mois** |
| `74e8be41…-0050012026` | 588 632 | 2026-12-02 | **2026M11** | à jour |

**Les trois répondent HTTP 200**, avec le bon type MIME, un classeur valide,
89 colonnes et une profondeur depuis 1960M01. Rien dans la réponse ne distingue
le millésime figé du courant : il faut ouvrir le classeur et lire sa dernière
période.

`docs/parallele/P14.md` a enregistré **778 415 octets**, soit le millésime de
janvier 2026 — celui dont les prix s'arrêtent **un an avant** le jour de la
mesure. Le relevé était exact sur tout ce qu'il annonçait (200, taille, 798
lignes, 1960M01) et **la donnée était néanmoins périmée d'un an**. C'est la
règle du dépôt « vérifier ce qui est SERVI » appliquée à un cas neuf : ici le
200 ne mentait pas sur le fichier, il mentait sur son actualité.

**Décision : l'URL est DÉCOUVERTE, jamais écrite en dur.** La page
`worldbank.org/en/research/commodity-markets` (56 195 o, HTTP 200) porte le
lien courant, et elle n'en porte qu'un par classeur :

```
https://thedocs.worldbank.org/en/doc/<id>/related/CMO-Historical-Data-Monthly.xlsx
https://thedocs.worldbank.org/en/doc/<id>/related/CMO-Historical-Data-Annual.xlsx
```

Coût : une requête de plus (56 Ko) par lecture froide. C'est le prix de ne pas
servir des prix d'il y a un an.

## 2. La fraîcheur se lit DANS le classeur, pas dans l'en-tête

La ligne 4 de `Monthly Prices` porte `Updated on December 02, 2026`, en accord
avec le `Last-Modified`. Deux marqueurs indépendants, plus la dernière période
réelle : les trois sont servis. Un seul aurait suffi à se tromper — le
`Last-Modified` d'un CDN ne dit rien du contenu, et le millésime 2025 le
prouve.

## 3. 71 SÉRIES, et non 89

89 colonnes, mais **17 sont entièrement vides** (indices 72 à 88, aucune valeur
sur les 803 périodes) et une porte les périodes. Le relevé du chantier annonce
« 89 séries » dans sa feuille proposée : il a compté des colonnes.

## 4. NEUF unités, dont une qui n'est pas un prix

| unité | séries |
| --- | ---: |
| `($/mt)` | 34 |
| `($/kg)` | 20 |
| `($/bbl)` | 4 |
| `($/cubic meter)` | 4 |
| `($/mmbtu)` | 3 |
| `($/troy oz)` | 3 |
| `(2010=100)` | **1** |
| `(cents/sheet)` | 1 |
| `($/dmtu)` | 1 |

Le relevé nommait « `$/bbl`, `$/mt`, … ». Les deux que la liste complète
ajoute sont les plus piégeux : **`(2010=100)` est un INDICE, pas un prix** —
le mélanger à des prix est l'erreur déjà payée sur la liquidité nette
(une moyenne de semaine avec des niveaux du mercredi) — et `(cents/sheet)` est
en **cents**, pas en dollars, donc d'un facteur 100 par rapport à ses voisines.

## 5. TROIS marqueurs d'absence, et quatre vrais zéros

| cellule | occurrences | ce que c'est |
| --- | ---: | --- |
| `…` (U+2026) | **6 338** | absence déclarée |
| `...` (trois points ASCII) | **84** | absence déclarée, autre graphie |
| `#VALUE!` | **4** | **erreur de formule Excel**, pas une absence déclarée |
| vide (`None`) | 0 | — |
| nombres | 50 587 | — |
| **exactement `0`** | **4** | une MESURE, à conserver |

Le relevé disait « marquées par un symbole », au singulier. Il y en a trois, et
le troisième n'est pas de la même nature : `#VALUE!` est un classeur cassé à cet
endroit, non une donnée manquante assumée. Les trois sortent en `null` — mais
`#VALUE!` est **compté à part**, parce qu'un classeur qui se met à en produire
par centaines est une panne de la source, pas une absence.

Et la réciproque de `null ≠ 0` tient : **4 cellules valent exactement zéro** et
sont conservées.

## 6. LE RACCORD AVEC FRED NE TIENT PAS — mesuré, et c'est un refus

La spécification S18 demande que « l'écart sur la période commune soit mesuré
et affiché » avant tout affichage continu. Mesuré contre la moyenne mensuelle
des séries quotidiennes que le dépôt sert déjà :

| | WTI vs `DCOILWTICO` | Brent vs `DCOILBRENTEU` |
| --- | ---: | ---: |
| mois communs | 479 (1987M01→2026M11) | 475 (1987M05→2026M11) |
| écart relatif médian | −0,024 % | +0,092 % |
| écart **absolu** médian | 0,209 % | 0,437 % |
| p95 | 1,477 % | 2,128 % |
| **maximum** | **7,095 %** | **26,779 %** |
| mois sous 0,5 % d'écart | 356 / 479 = **74,3 %** | 268 / 475 = **56,4 %** |

Les trois pires mois, et le plus récent n'est pas ancien :

| mois | Banque mondiale | FRED (moyenne des jours) | écart |
| --- | ---: | ---: | ---: |
| Brent 2020M04 | 23,30 | 18,38 | **+26,78 %** |
| WTI 1993M12 | 15,60 | 14,57 | +7,10 % |
| **WTI 2026M10** | **97,70** | **102,07** | **−4,28 %** |

**Conclusion : ce ne sont pas deux résolutions d'une même série, ce sont deux
séries.** La Banque mondiale construit ses propres évaluations de prix ; elle
ne moyenne pas les cotations quotidiennes de FRED. Raccorder les deux bout à
bout fabriquerait une marche de 4 à 27 % à la jointure, sur les deux séries
les plus regardées du lot, et le mois le plus faux (avril 2020) est précisément
celui qu'on va chercher.

Les séries sont donc servies **sous leur propre nom, avec leur source nommée**,
et **jamais** épissées sur les séries FRED. C'est le même arbitrage que
`WTREGEN` laissé hors du calcul de liquidité nette : la série reste servie, à
côté, pas dedans.

## 7. LES SÉRIES CHANGENT DE DÉFINITION EN COURS DE ROUTE

La feuille `Description` documente la composition des prix. Elle révèle qu'une
« série de 66 ans » est souvent une **chaîne de produits différents** :

- **107 notes** porteuses de texte, dont **45 étoilées** (`*`) ;
- **31 notes décrivent au moins deux définitions successives** ;
- **15 notes annoncent une définition NOUVELLE depuis 2024**, dont `Fish meal`
  depuis **juillet 2026** et `Palm oil (Malaysia)` depuis **janvier 2026** ;
- les plus chaînées en portent **cinq** : `Peanut (Groundnut) oil`,
  `Coconut oil`.

**Les notes ne sont PAS les séries, et une première rédaction de ce document
écrivait « 45 séries sur 71 » là où il s'agit de 45 notes sur 107.** C'est une
erreur de dénominateur, celle que `CLAUDE.md` nomme déjà deux fois (« ne jamais
mélanger les trois dénominateurs ») : 107 notes pour 71 séries, parce que la
feuille porte aussi des en-têtes de section, des renvois, et des produits qui
ne sont pas des colonnes de prix — `Coal (Colombia)` par exemple.

Le cas le plus net : **`Coal (Australia)` est un prix À TERME depuis février
2022 et était un prix COMPTANT de 2015 à janvier 2022** — dans la même colonne,
sous le même nom. Deux autres séries sont à terme de bout en bout
(`Sugar (U.S.)`, `Rubber (Asia)`).

`Palm oil (Malaysia)` en quatre définitions : RBD prix d'export moyen FOB
depuis janvier 2026 ; brut DAP de février à décembre 2025 ; 5 % en vrac CIF
Europe du Nord-Ouest de novembre 2024 à janvier 2025 ; RBD FOB de janvier 2021
à octobre 2024. Quatre incoterms, trois qualités, quatre ans.

### Et les deux feuilles NE PARTAGENT AUCUNE CLÉ

C'est ce qui décide du service. `Monthly Prices` dit `Coal, Australian`,
`Description` dit `Coal (Australia)` ; `Natural gas, Europe` contre
`Natural Gas (Europe)` ; `Crude oil, WTI` contre
`Crude oil, US, West Texas Intermediate (WTI) 40° API`.

Mesuré, avec un rapprochement déjà généreux — ensembles de **racines de cinq
lettres**, casse et ponctuation ignorées, `**` retiré :

| | mesure |
| --- | ---: |
| séries appariées sans ambiguïté | **13 / 71 = 18,3 %** |
| appariements ambigus (2 notes ou plus) | 0 |
| séries orphelines | **58** |
| notes jamais appariées | 94 |

**Donc aucune note n'est rattachée à une série.** Rattacher à 18 % de réussite
voudrait dire se tromper quatre fois sur cinq, et une erreur ici n'est pas une
absence : elle servirait **la définition du charbon sous le gaz naturel**. Pire
qu'un trou, parce qu'un lecteur ne la contrôle pas.

C'est exactement la doctrine de `issuer_changed` sur le short interest FINRA —
« rapprocher deux noms tronqués relèverait de l'impression, pas de la
contradiction vérifiable entre champs » — et celle du « null honnête plutôt que
chiffre voisin » des fondamentaux longs. Les notes sont servies **en bloc**,
avec les cinq faits d'ensemble ci-dessus et un drapeau explicite
`definitions_joined_to_series: false`, et l'appelant lit celle qui le concerne.

## 8. LA SOURCE RÉVISE LE PASSÉ, ET LIVRE SON PROPRE DIFF

La première feuille du classeur s'appelle `Mismatch Details` — **et elle
s'appelait `AFOSHEET` dans le millésime de janvier 2026**. La liste des
feuilles change entre millésimes : jamais d'accès par position.

Elle contient la comparaison cellule par cellule entre deux millésimes :
**152 cellules ont changé, dont 142 ont été VIDÉES**, sur des périodes allant
de **2020M09 à 2026M07**.

| série | cellules modifiées |
| --- | ---: |
| `Barley` | **71** |
| `Sorghum` | **71** |
| `Fish meal`, `Groundnut oil **`, `Liquefied natural gas, Japan`, `Natural gas index` | 1 chacune |

`Barley` et `Sorghum` ont vu **six ans de données retirées** d'un millésime à
l'autre. Trois séries s'arrêtent d'ailleurs avant 2024 : `Barley` (2020M08),
`Sorghum`, `Shrimps, Mexican` (2023M10) — contre **67 séries sur 71 à jour au
2026M11**.

**Conséquence sur l'architecture, et elle est la même qu'au lot P7 :
AUCUNE INGESTION.** Une table ingérée se périmerait en silence, et pas
seulement en retard — en portant des valeurs que la source a depuis retirées.
Lecture à la demande, cache court.

## 9. Coût de service, et le plafond est franchi d'un facteur dix

| | mesure |
| --- | ---: |
| page d'atterrissage | 56 195 o |
| classeur | 588 632 o, 0,11 à 0,30 s |
| lecture `openpyxl` (lecture seule) | **0,27 s** |
| **une** série complète (803 points) | 30 336 o |
| **les 71** séries complètes | **1 916 404 o = 958 % du plafond MCP** |
| les 71 séries sur 12 mois | 33 799 o |

Donc **l'appelant doit être borné**, exactement comme `macro_us_extended`
exige 1 à 3 groupes : servir les 71 séries complètes est impossible par
construction, et une troncature silencieuse est proscrite.

`openpyxl` est **déjà une dépendance de production** (`requirements.txt`), déjà
employée par `atlantafed`, `eia_energy`, `exclusion_sources` et `gdpnow` : rien
à ajouter.

## 10. Ce qui reste hors de ce lot

- **ETF sectoriels SPDR depuis 1998** et **portefeuilles sectoriels de Kenneth
  French** : profondeur non mesurée, restent au relevé du chantier.
- **`Monthly Indices`** (1 362 lignes × 81 colonnes) et **`Index Weights`**
  (92 × 251) sont présentes et lues, non servies dans ce lot : ce sont des
  indices et des pondérations, donc une troisième et une quatrième forme, et le
  lot ne les mesure pas encore une par une.
- **Le classeur ANNUEL** (`CMO-Historical-Data-Annual.xlsx`) est découvert par
  la même page et non servi : la profondeur mensuelle le contient.
