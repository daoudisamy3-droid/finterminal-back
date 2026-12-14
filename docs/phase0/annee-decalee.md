# D178 — une année décalée de son en-tête fait perdre la ligne entière

Sonde : `python -m scripts.measure_annee_decalee --fetch` (lit la SEC, fige
`annee-decalee-brut.json`), puis sans option (relit les trois gels).

## 1. La cause, lue sur la grille gelée de `TMDX` avant d'écrire les critères

edgartools (`proxy/html_extractor.py`, `extract_summary_compensation`) lit
l'année sous son en-tête, ou la case suivante. Chez `TMDX` l'en-tête est à la
case 2, l'année à la case 3 sur les lignes 2024 et 2023, et à la case **4** sur
la ligne 2025 de chaque personne : la ligne entière est écartée, montants
compris.

## 2. Règle candidate R, écrite avant la lecture du panel neuf

Quand edgartools ne lit aucune année, l'année de la ligne est la seule année
écrite SEULE (`20xx`, appels de note ôtés) dans le bloc de sa colonne : d'une
case à gauche de l'en-tête « Year » à une case à gauche de l'en-tête reconnu
suivant. Elle n'est retenue que si la ligne se **contrôle** par la lecture de
D175 : la somme des composantes égale le total publié à 2 $ près.

Aucune année déduite d'une ligne voisine, aucune ligne que la somme ne tient pas.

## 3. Panel, fixé avant lecture

- **Panel vu** : les gels de D172 et de D175 (89 circulaires). `TMDX` y a été lu
  pour trouver la cause : il est le contrôle et ne juge pas.
- **Panel neuf** : les sociétés de rang 361 à 440 de `company_tickers.json`
  (SEC), hors celles du panel vu.

## 4. Critères

- **C0** (contrôle) : sans R, `TMDX` sort sans exercice 2025 ; avec R, les quatre
  dirigeants l'ont, et le directeur général à 10 915 533 $.
- **C1** (rien de perdu) : toute ligne servie aujourd'hui sort identique (mêmes
  nom, année, montants), sauf son intitulé, que la ligne retrouvée peut
  compléter. Zéro écart toléré.
- **C2** (justesse) : chaque tableau qui gagne une ligne est relu à la main contre
  la grille : l'année est celle imprimée sur la ligne, le nom celui du bloc.
  **Une seule ligne au mauvais nom ou à la mauvaise année et R est refusée.**
- **C3** (portée) : compter les tableaux dont une ligne portant un total
  contrôlé est encore écartée faute d'année, et les nommer.

## 5. Deux défauts trouvés à la relecture, corrigés avant le résultat

La première R ne faisait que replacer l'année. Lue sur les tableaux gagnants :

- `AAPL` 2024 : la ligne est décalée d'une case à gauche, et edgartools rangeait
  alors les actions (58 088 946) dans le salaire. **Les montants d'une ligne
  retrouvée sont donc remis eux aussi sous leur en-tête**, tels que la somme les
  a contrôlés ;
- `KR` : une colonne vide recopiait le montant de la case voisine (prime =
  actions). La colonne vide reçoit « — ».

## 6. Résultat (2026-12-14, 89 circulaires vues et 40 neuves lues)

| | vu | neuf |
|---|---|---|
| tableaux de dirigeants servis | 46 | 27 |
| lignes avant / après | 357 / 501 | 192 / 265 |
| sociétés qui gagnent | 18 | 9 |
| lignes perdues ou changées | 0 | 0 |

- **C0 tenu** : `TMDX` passe de 0 à **5** lignes 2025 (CEO 10 915 533 $). Le
  critère disait « quatre dirigeants » : le cinquième est le directeur juridique
  parti, que le tableau porte aussi.
- **C1 tenu** : aucune ligne perdue, aucune valeur changée. `CRWD` (détenu)
  gagne son exercice **2026** (George Kurtz, 247 579 143 $).
- **C2 tenu** sur les 217 lignes gagnées : somme des composantes égale au total
  pour 217, année imprimée sur la ligne du total pour 217, montants dans l'ordre
  imprimé pour 217. Noms : un contrôle automatique sur les deux premières cases
  en signalait 21 (`C`, `APH`, `EL`, `QSR`), tous justes à la relecture (nom en
  troisième case, ou fonction sur la case de tête).
- **C3** : deux tableaux gardent des lignes contrôlées non servies. `JPM` (9
  lignes : l'année des exercices antérieurs est trois cases à GAUCHE de son
  en-tête) et `IQV` (13 lignes : le nom est sur une ligne à part, hors de la
  colonne des noms — ce n'est pas l'année).

**Ce que R rend visible sans le corriger** : des intitulés ou appels de note
collés à des noms sur des lignes jusqu'ici absentes (`NEE` « John W.
Ketchum(2) », `MLM` « Bradley D. Kohn10 », `AMZN` « Jeffrey P. Bezos Founder
and »), rangés avec D181.

**Ancien défaut relevé, hors de cette règle (D182)** : sur des lignes servies
AVANT D178, edgartools recopie le montant voisin dans une colonne vide — 7
lignes sur 549, toutes chez `KR` (ni détenu ni suivi).
