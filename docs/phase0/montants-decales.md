# D175 — des montants publiés restent vides quand ils sont décalés de leur en-tête

Sonde : `python -m scripts.measure_montants_decales --fetch` (lit la SEC, fige
`montants-decales-brut.json`), puis sans option (relit ce gel et celui de D172).

## 1. La cause, lue sur `JNJ`, `GE`, `AVGO` et `PM` avant d'écrire les critères

edgartools (`proxy/html_extractor.py`, `_get_dollar_from_row`) lit la cellule
placée sous l'en-tête, ou la suivante. Les circulaires décalent le montant :

- `GE`, `JNJ` (administrateurs) : en-tête à `h`, montant à `h+3` ou `h+4`, après
  un « $ » ou une cellule vide ;
- `AVGO` (administrateurs) : montant à `h+2`, la ligne entière est perdue ;
- `AVGO` (dirigeants) : montant à `h-1` (prime), sans appel de note à côté ;
- `PM` : appel de note en lettre, « 44,541(d) », que le lecteur ne sait pas lire.

## 2. Règle candidate R, écrite avant la lecture du panel neuf

Une cellule est un **montant** si, « $ », appels de note et astérisques ôtés, il
reste un tiret ou un nombre (une année seule, `20xx`, n'en est pas un). Le bloc
d'une colonne reconnue va d'une cellule à GAUCHE de son en-tête à une cellule à
gauche de l'en-tête reconnu suivant. La valeur d'une colonne est le seul montant
de son bloc.

La lecture d'une ligne n'est retenue qu'à **trois conditions** :

1. aucun bloc ne porte deux montants ;
2. la somme des composantes égale le total publié à 2 $ près — la somme
   **contrôle**, elle ne remplit rien ;
3. tout ce qu'edgartools lit déjà sur la ligne sort identique.

La règle ne sert qu'à remplir un `null`. Aucune valeur déduite d'une
soustraction, aucun motif d'en-tête neuf.

### 2 bis. Ajout écrit après le premier test, AVANT la lecture du panel neuf

Le test sur `GE` est resté rouge : sa colonne d'honoraires s'intitule « CASH
FEES », qu'edgartools ne reconnaît pas. La somme ne tombe alors que sur les
lignes à zéro honoraire, et R refuse les autres, comme elle doit. R ajoute donc
`cash fees` aux en-têtes d'honoraires des administrateurs. C'est le seul motif
ajouté ; il n'est pas couvert par la somme quand edgartools lit la cellule
directement, C1 et C2 le jugent.

## 3. Panel, fixé avant lecture

- **Panel vu** : le gel de D172 (50 circulaires). `JNJ`, `GE`, `AVGO`, `PM` y
  ont été lus pour trouver la cause : ils sont le contrôle et ne jugent pas.
- **Panel neuf** : les sociétés de rang 41 à 80 de `company_tickers.json` (SEC),
  hors celles du panel vu.

## 4. Critères

- **C0** (contrôle) : sans R, les administrateurs de `GE` sortent sans
  `stock_awards`, et ceux d'`AVGO` ne sortent pas.
- **C1** (rien de perdu) : toute valeur non nulle aujourd'hui sort identique, et
  aucune ligne ne disparaît. Zéro écart toléré.
- **C2** (justesse) : la somme ne peut pas juger, R l'exige. Dans chaque tableau
  qui gagne une valeur, au moins une ligne est relue à la main contre la grille,
  en-tête par en-tête ; toute ligne d'un tableau dont une colonne gagne sur une
  partie des lignes seulement est relue aussi. **Une seule valeur au mauvais
  rang et R est refusée.**
- **C3** (portée) : compter, avant et après, les titres dont une ligne a un total
  inexpliqué (total au-delà de la première colonne, aucune autre composante). Ce
  qui reste est nommé.

## 5. Résultat (2026-12-14, 50 circulaires vues et 39 neuves)

| | vu (administrateurs / dirigeants) | neuf (administrateurs / dirigeants) |
|---|---|---|
| lignes retrouvées | 71 / 0 | 54 / 0 |
| valeurs retrouvées dans des lignes déjà servies | 82 / 16 | 41 / 30 |
| titres qui gagnent | 11 / 2 | 8 / 1 |
| lignes perdues ou valeurs changées | 0 / 0 | 0 / 0 |

- **C0 tenu** : sans R, `GE` sort sans `stock_awards` et `AVGO` sans
  administrateur.
- **C1 tenu** sur les deux panels.
- **C2 tenu** : les tableaux relus contre la grille portent chaque montant sous
  sa colonne. Contrôle de plus, écrit après la lecture, sans bloc ni position :
  sur 206 lignes changées, le n-ième montant de la ligne est la n-ième colonne
  pour 205. La 206e (`ABT`, O'Grady, honoraires « — » et 126 000 $ en options)
  a été relue : le contrôle l'avait appariée à la ligne d'un autre
  administrateur de même total, la valeur est au bon rang.
- **C3** : `JNJ`, `GE` (vus) et `ABT` (neuf) sortent des titres inexpliqués. Il
  reste `CAT` : sa colonne « Restricted Stock Units » n'est pas un en-tête
  qu'edgartools reconnaît (D179).

**Limite.** Une colonne reconnue laissée vide SANS tiret, à côté d'une colonne
non reconnue dont le montant tomberait dans son bloc, serait mal nommée : la
somme ne le verrait pas. Aucun cas sur les 89 circulaires.

**Vu au passage, hors de cette règle (D178).** `TMDX` : l'exercice 2025 des
quatre dirigeants n'est pas servi. La case de l'ANNÉE est à deux cellules de son
en-tête sur la première ligne de chaque personne, et edgartools écarte la ligne
entière.
