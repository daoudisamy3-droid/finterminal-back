# R152 — l'indice FAO des prix alimentaires : ce que porte le fichier, compté

Lot P22, deuxième source retenue par R108 (`docs/phase0/r108-offre-demande-physique.md`,
§ 2). Mesuré le 2027-01-01 (23:10 UTC), rejouable sans réseau :
`python -m scripts.measure_r152_fao` (sortie 0 : les trois critères tiennent).

## D'où vient le fichier

- **Repartie de la page**, pas d'une adresse mémorisée :
  `https://www.fao.org/worldfoodsituation/foodpricesindex/en/` (200, 65 178
  octets). Elle lie trois fichiers : `ffpi-data-2026-12.xlsx`,
  `food_price_indices_data.csv` et `food_price_index_nominal_real.xlsx`, tous
  sous `wfs-library/` — le chemin que R108 avait trouvé.
- **Le CSV** : 200, `text/csv`, **48 318 octets**, empreinte SHA-256
  `9e18f4614b8fc917264809c0a2f697b7758d96de78105d8642d1faf0964fcd81`. Le même
  octet pour octet sans le paramètre `sfvrsn` : ce paramètre est une version
  de cache, pas une adresse. Le lecteur relève quand même le lien sur la page
  à chaque passage : le chemin a déjà changé une fois (R108, § 1).
- Figé tel quel : `tests/fixtures/fao_food_prices/food_price_indices_data.csv`.
- La page dit d'elle-même : « Release date: 04/12/2026 », et le calendrier
  2027 (8 janvier, 4 février, 5 mars, 2 avril, 7 mai, 4 juin, 2 juillet,
  6 août, 3 septembre, 8 octobre, 5 novembre, 3 décembre). Un mois par mois :
  une lecture quotidienne coûte deux requêtes de moins de 70 Ko et ne réécrit
  rien quand rien n'a changé.
- La définition, lue sur la même page : moyenne des cinq indices de groupe
  pondérés par la part moyenne de chaque groupe dans les exportations sur
  2014-2016 ; base révisée et couverture élargie depuis juillet 2020.
- **Licence** : la page lue ne l'écrit pas. Elle n'est donc pas affirmée ;
  la source est citée (`attribution`).

## Ce que porte le fichier

| | mesuré |
|---|---|
| lignes CSV | 447, toutes de 66 colonnes |
| forme | titre, base `2014-2016=100`, en-tête en ligne 3, ligne 4 vide, puis un mois par ligne — **exactement ce que R108 avait décrit** |
| séries nommées | 6 : `Food Price Index`, `Meat`, `Dairy`, `Cereals`, `Oils`, `Sugar` |
| bornes | **1990-01 → 2026-11** pour les six, **443 mois** chacune, 2 658 valeurs |
| cellules vides dans les colonnes nommées | 0 |
| décimales | une partout, sauf les huiles : **deux décimales sur 376 mois** (ex. 1990-01 : 44,59) — gardées telles quelles |
| dernier mois | indice général 132,0 ; viande 124,8 ; laitiers 119,7 ; céréales 113,6 ; huiles 198,3 ; sucre 109,5 |

## Ce que R108 n'avait pas vu : des valeurs SANS en-tête

R108 décrivait « une cinquantaine de colonnes vides en queue de chaque ligne ».
Elles ne sont pas toutes vides : **298 cellules portent une valeur** hors des
sept colonnes nommées —

- colonne 66 : **297 valeurs**, de 1999-11 à 2024-07 (ex. 65,45251348 en 1999-11) ;
- colonne 37 : **une valeur**, 18,2225 en 2021-11.

Aucune n'a d'en-tête, sur aucune des quatre premières lignes : ce sont des
restes du classeur d'origine, pas une série. **Le lecteur ne lit que les sept
colonnes nommées** ; C2 le vérifie par le compte (2 658 valeurs lues = 2 658
cellules nommées non vides), et un test garde qu'aucune de ces valeurs n'est
servie. Un `csv.DictReader` naïf les aurait rangées sous une clé vide.

## Les critères, fixés avant la mesure

| critère | résultat |
|---|---|
| C1 — six séries, ≥ 430 mois chacune, mêmes bornes | **tient** (443 × 6, 1990-01 → 2026-11) |
| C2 — aucune cellule sans en-tête lue | **tient** (2 658 = 2 658) |
| C3 — réponse complète sous le plafond MCP (200 Ko, JSON compact) | **tient** : 46 985 octets, 23 % du plafond |

## Ce qui en découle pour le code

- Le plancher du job est **430 mois par série** : au-dessous, le fichier est
  tenu pour tronqué et rien n'est écrit.
- Les révisions de la FAO sont rétroactives : chaque valeur changée entre
  comme un **millésime** daté du jour du chargement, l'ancienne reste. La
  route relit la série « telle que connue » à une date (`as_of`). Le premier
  chargement est le premier millésime : rien n'est connu avant lui.
- Un mois qui disparaîtrait du fichier resterait servi sous son dernier
  millésime : ce cas n'a pas été vu, il n'est pas traité, il est écrit ici.
- Prix **nominaux** : l'indice réel (`food_price_index_nominal_real.xlsx`)
  n'est pas lu dans ce lot.
