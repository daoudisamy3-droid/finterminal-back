# Phase 0 — volume short quotidien FINRA (Reg SHO)

Chantier **Parallèle, lot P7**. Mesures prises depuis le poste le **11/12/2026**,
sans clé, sans compte, agent `FinTerminal-research/1.0`, une requête à la fois
avec 1,1 s d'attente. Scripts rejouables dans le bac à sable de la session ;
aucune mesure de ce document n'a été déduite d'une documentation.

Deux voies existent pour la même donnée, et **ce n'est pas la même donnée
servie de deux façons** : il a fallu les comparer avant de choisir.

---

## 1. Le CDN : six fichiers par séance, pas un

`https://cdn.finra.org/equity/regsho/daily/<PRÉFIXE>shvol<AAAAMMJJ>.txt`

Séance du **2026-12-09**, tous en 200 sauf le dernier :

| Préfixe | Octets | Lignes | Première ligne de données |
| --- | ---: | ---: | --- |
| **CNMS** (consolidé) | 545 161 | 12 326 | `20261209\|A\|306513.965665\|1546\|488754.103322\|B,Q,N` |
| FNSQ | 518 212 | 12 321 | `…\|A\|283964.910065\|1546\|455957.804612\|Q` |
| FNYX | 247 634 | 7 434 | `…\|A\|22266.055600\|0\|30904.082010\|N` |
| FNQC | 176 657 | 5 660 | `…\|A\|283\|0\|1892.216700\|B` |
| FORF (gré à gré) | 83 901 | 2 753 | `…\|AABB\|3239956\|0\|7647935\|O` |
| FNRA | 65 | 2 | une seule ligne, `0` |
| FNYC | — | — | **403** : n'existe pas |

En-tête commun : `Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market`.

**Le consolidé est la somme exacte des trois fichiers de place.** Vérifié sur
les **12 324 symboles** communs : `CNMS = FNSQ + FNYX + FNQC`, **0 écart** à
1e-5 près sur `ShortVolume` comme sur `TotalVolume`. Sur la première ligne,
283 964,910065 + 22 266,0556 + 283 = **306 513,965665**, au chiffre près.

**Et les volumes de gré à gré, eux, sont entiers** (`FORF`, 3 239 956) : la
virgule n'est donc pas une convention de format du fichier, elle naît dans les
fichiers des places de marché. La cause n'a pas été mesurée — ce document ne
l'explique pas et le code ne la corrige pas.

### Cohérence interne du consolidé (séance du 09/12)

| Contrôle | Mesure |
| --- | ---: |
| Lignes de données | 12 325 |
| Symboles distincts | 12 324 |
| Doublons de symbole | **0** |
| `ShortVolume > TotalVolume` | **0** |
| `ShortVolume == 0` | **0** |
| `TotalVolume == 0` | **0** |
| `ShortVolume` non entier | **7 617, soit 61,8 %** |

Colonne `Market` : `B,Q,N` 5 221 fois, `Q` 4 455, `Q,N` 2 206, `B,Q` 437,
`N` 5.

Aucun zéro sur 12 325 lignes : **une séance absente n'est donc jamais une
séance nulle**, et la doctrine `null ≠ 0` s'applique sans adaptation.

### Fraîcheur : publié le jour de la séance

`Last-Modified` du fichier consolidé, trois séances consécutives :

| Séance | `Last-Modified` |
| --- | --- |
| 2026-12-08 | mar. 08 déc. 2026 **22:17:52** GMT |
| 2026-12-09 | mer. 09 déc. 2026 **22:18:04** GMT |
| 2026-12-10 | jeu. 10 déc. 2026 **22:18:16** GMT |
| 2026-12-11 | **403** (séance du jour, mesure prise à 00 h 30 UTC) |

**Environ 22 h 18 UTC, soit 17 h 18 à New York, le jour même**, à douze
secondes près d'un jour sur l'autre. C'est le fait qui justifie tout le lot :
les volumes ATS déjà servis sont hebdomadaires et publiés 17 à 31 jours après
leur semaine, et le short interest est bimensuel et vieux de 11 à 25 jours.

### Un 403 ne veut pas dire « refusé »

| Date | Jour | Statut |
| --- | --- | ---: |
| 2026-12-05 | samedi | 403 |
| 2026-12-06 | dimanche | 403 |
| 2026-12-07 | lundi | 200 |
| 2026-11-25 | mercredi | 200 |
| 2026-11-26 | **Thanksgiving** | **403** |
| 2026-11-27 | vendredi, demi-séance | 200 |

Donc `403` = « ce fichier n'existe pas », jamais « accès interdit ». **Une
borne de profondeur ne se déduit jamais d'un seul code** : la première passe
de ce chantier avait daté l'archive de septembre 2018 en lisant un 403 tombé
sur un samedi.

### Profondeur du CDN

Dix jours ouvrés de juillet 2018 sondés (02, 09, 16, 18, 19, 20, 23, 25, 30,
31) : **403 partout**. L'archive commence donc en **août 2018 au plus tôt** —
la borne exacte reste à l'intérieur de ce mois, et ce document ne l'affirme
pas plus précisément que ce qu'il a mesuré.

---

## 2. L'API : le même chiffre, un filtre par titre, un an de profondeur

`POST https://api.finra.org/data/group/otcMarket/name/regShoDaily`

**Le nom du jeu a été trouvé par sondage.** Sur cinq candidats plausibles,
`regShoDaily` répond 200 ; `regShoDailyShortSale`, `regShoDailyFile` et
`dailyShortSaleVolume` rendent 404 « Unable to find the specified dataset ».

**Un seul nom de champ filtre par titre** :

| Champ essayé | Réponse |
| --- | --- |
| `securitiesInformationProcessorSymbolIdentifier` | **200** |
| `issueSymbolIdentifier` | 400 « not available in this dataset » |
| `symbolCode` | 400 « not available in this dataset » |

`symbolCode` est précisément le champ du short interest bimensuel : **deux
jeux du même groupe, deux vocabulaires de champs.**

### Le tri est refusé, exactement comme sur le short interest

Toute requête portant `sortFields` rend **400** :

> Sorting is allowed only if all partitions keys are specified in EQUAL
> CompareFilter. Partition keys missing or not using EQUAL CompareFilter:
> trade…

`tradeReportDate` est une clé de partition. « Donne-moi le dernier point »
n'est donc pas exprimable : on borne par `dateRangeFilters` et on ordonne en
Python. Le piège était déjà documenté pour `consolidatedShortInterest` ; il se
reproduit ici à l'identique.

### L'API et le CDN s'accordent au chiffre près

Séance du 2026-12-09, somme des lignes de l'API contre la ligne du consolidé :

| Titre | Places | API `short` | CDN `short` | Écart | Écart `total` |
| --- | --- | ---: | ---: | ---: | ---: |
| AAPL | NCTRF, NQTRF, NYTRF | 5 853 520,655614 | 5 853 520,655614 | **0,0** | **0,0** |
| RIO | NCTRF, NQTRF, NYTRF | 330 170,244053 | 330 170,244053 | **0,0** | **0,0** |
| EOG | NCTRF, NQTRF, NYTRF | 739 014,762153 | 739 014,762153 | **0,0** | **0,0** |

`shortExemptParQuantity` est identique lui aussi (120 054, 415 et 1). **Trois
lignes par séance pour un titre listé**, une par place de déclaration, et la
somme reconstitue le consolidé — c'est ce qui autorise à servir l'API sans
perdre ce que le fichier consolidé dit.

### Profondeur : une année glissante, et elle se cache

| Fenêtre demandée | Séances rendues | Première | Dernière |
| --- | ---: | --- | --- |
| 2025-11-01 → 2025-11-30 | **0** (204) | — | — |
| 2025-12-01 → 2025-12-15 | 4 | 2025-12-10 | 2025-12-15 |
| 2025-12-10 → 2026-12-10 | **252** | 2025-12-10 | 2026-12-10 |
| 2023-12-10 → 2026-12-10 | **252** | 2025-12-10 | 2026-12-10 |
| 2020-01-01 → 2026-12-31 | **252** | 2025-12-10 | 2026-12-10 |
| **aucune borne de date** | **252** | 2025-12-10 | 2026-12-10 |

Juillet de 2009, 2012, 2015, 2017, 2018, 2019 et 2020 : **204 partout**. Tous
les mois de 2018 : 204.

**Demander trois ans rend un an sans rien dire.** C'est exactement le défaut
de la licence ICE sur les séries de spread de FRED : la série répond, les
points existent, et un calcul sur dix ans est faux sans aucun signal. D'où
`coverage.window_truncated` et `coverage.oldest_available` dans le payload.

### Coût et taille

| Fenêtre | Secondes | Octets reçus | Lignes | Séances | **Octets servis** |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 mois | 0,62 | 15 384 | 66 | 22 | **4 152** |
| 1 an | 2,68 | 173 982 | 756 | 252 | **47 079** |
| 3 ans | 2,68 | 173 982 | 756 | 252 | 47 079 |

L'agrégation par séance divise la taille par 3,7 : **47 Ko pour l'année
entière**, donc sous le plafond MCP de 200 Ko par construction. Aucun refus de
plafond n'est possible sur cette route, quelle que soit la fenêtre.

### Couverture

Nos cinq lignes américaines, fenêtre du 10/11 au 10/12/2026 :

| Titre | Séances | Dernière | Secondes |
| --- | ---: | --- | ---: |
| RIO | 22 | 2026-12-10 | 0,52 |
| EOG | 22 | 2026-12-10 | 0,54 |
| CRWD | 22 | 2026-12-10 | 0,51 |
| NVO | 22 | 2026-12-10 | 0,51 |
| VOXR | 22 | 2026-12-10 | 0,51 |

**Cinq sur cinq, à jour de la veille.** `AIXA.DE` est absent du consolidé, ce
qui est attendu : FINRA ne couvre que les États-Unis.

### Berkshire classe B est absent, sous ses quatre formes

> **Démenti le 2026-12-12 (R72)** : FINRA le publie sous `BRK/B`, une forme non
> essayée ici (`docs/phase0/indice-achats-hors-bourse.md` § 5, dette D155).

| Essai | Réponse |
| --- | ---: |
| `BRK-B` | 204 |
| `BRK.B` | 204 |
| `BRKB` | 204 |
| `BRK B` | 204 |

Et `BRKB` est **absent du fichier consolidé** aussi. Or le short interest
bimensuel, lui, le sert bien sous `BRKB` — c'est écrit dans `CLAUDE.md`. **Deux
jeux du même régulateur, deux couvertures** : réutiliser la conversion de
symbole ne garantit donc rien, et la route dit l'absence au lieu de la deviner.

Un symbole inventé (`ZZZZQQ`) rend lui aussi **204, zéro octet**. Un titre
sans déclaration et un symbole inconnu sont donc indiscernables : la route sort
`status: "no_rows"`, jamais un zéro.

---

## 3. Ce que ces mesures tranchent

1. **À la demande, pas d'ingestion.** Le filtre centré titre existe, un mois
   coûte 0,5 s et l'année 2,7 s. C'est la situation du short interest, pas
   celle du 13F. Ingérer le CDN coûterait **545 Ko par séance, ~136 Mo par an**
   pour supprimer deux secondes.
2. **L'API, pas le CDN** — alors que le CDN est quatre fois plus profond. Les
   deux servent le même chiffre ; l'un filtre par titre, l'autre non. Le CDN
   reste la seule voie au-delà d'un an, et le payload le nomme
   (`archive_beyond_api`) : un chantier d'ingestion à part, chiffré, non fait.
3. **TTL de 3 h**, et pas les 24 h de ses deux voisines FINRA : c'est la seule
   des trois qui change chaque jour, et elle change à 22 h 18 UTC.
4. **Rien n'arrondit.** 61,8 % de volumes fractionnaires dont la cause n'est
   pas mesurée : on sert ce que FINRA publie.
5. **Aucun verdict.** Ce serait un cinquième vocabulaire, après le flux des
   initiés, la largeur 13F, la position courte bimensuelle et le positionnement
   CFTC. `short_ratio` est une division, servie comme telle.
