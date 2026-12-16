# D205 : trois exercices par case, en milliers avec une décimale

Cause, règle et critères écrits le 2026-12-16, **avant** la retouche et avant de
lire le panel neuf. La cause vient du tableau gelé de `WU`, déjà lu.
Rejouer : `python -m scripts.measure_decimales_empilees`.

## Constat

`ticker_governance("WU")` sert cinq dirigeants, tous leurs montants à `null`
(relu au MCP le 2026-12-16 à 02:57 UTC). Le tableau empile trois exercices par case
(« 1,000.0 1,000.0 1,000.0 »), et D196 refuse de le découper pour trois raisons :

| ce que la case porte | pourquoi D196 refuse |
|---|---|
| « 7,122.6 » | il ne connaît que des entiers |
| « 510.4 N/A N/A » (Hawksworth, arrivé en 2025) | « N/A » n'est pas une valeur |
| « 1.386.9 » (Cagwin, actions 2023) | séparateur de milliers tapé en point par l'émetteur |

Et edgartools arrondit à l'unité : 10 697,8 milliers deviendraient 10 698 000 $, quand
l'émetteur balise 10 697 800 $.

## Règles

1. **R1** : une valeur empilée peut porter une décimale, ou être « N/A ».
2. **R2** : un exercice dont **toutes** les valeurs sont « N/A » n'est pas servi : la
   personne n'était pas dans le tableau cette année-là. Un « N/A » parmi des montants
   est un montant absent (`null`).
3. **R3** : deux points dans un même nombre (« 1.386.9 ») n'ont qu'une lecture, 1 386,9.
   Elle n'est gardée, comme les autres, que si l'exercice tombe sur son total.
4. **R4** : un montant à une décimale la garde jusqu'à la conversion en dollars. Un
   tableau qui n'est pas en milliers reste servi à l'unité, comme aujourd'hui.
5. **R5** (ajoutée après le premier passage sur `WU`, avant lecture du panel neuf) : le
   contrôle de D196 lit chaque montant dans un bloc qui commence une case à gauche de
   l'en-tête. Quand deux colonnes se touchent, ce bloc tombe sur la voisine, et le
   tableau était refusé même avec des entiers. L'exercice est alors lu sous ses
   en-têtes, avec le même contrôle.
6. Inchangé (D196) : chaque exercice doit retomber sur son total publié, sinon rien
   n'est découpé. Pour un exercice à décimales, l'écart admis est **0,5** et non 2 : 2
   milliers feraient 2 000 $.

## Critères

Sans et avec la règle, sur tous les tableaux gelés, puis sur un panel neuf (rangs SEC
5001 à 5300, absents de tout gel).

- **C0** : `WU` rend 13 lignes, chacune sur son total à 0,05 près ; McGranahan 2025,
  2024 et 2023 valent 10 697,8 / 13 272,7 / 9 966,9, soit les totaux balisés
  (10 697 800, 13 272 700, 9 966 900 $). Hawksworth n'a que 2025.
- **C1** : une ligne qui tombait sur son total y tombe toujours, aucun montant ne change.
- **C2** : aucun tableau ne perd de ligne, sauf un exercice entièrement « N/A ».
- **C3** : aucun montant non vide ne change, une fois servi (arrondi à l'unité hors
  milliers).
- **C4** : C1, C2, C3, C5 et C6 tiennent sur le panel neuf.
- **C5** : aucun montant neuf sur une ligne qui ne tombe pas sur son total.
- **C6** : aucun doublon (nom, exercice) nouveau.
- **C7** : chaque tableau changé est relu à la main contre sa grille.
- **Refus** : un montant donné à la mauvaise personne ou au mauvais exercice. Aucune
  règle n'est retouchée après lecture du panel neuf.

## Résultats (`scripts/measure_decimales_empilees.py`, 2026-12-16)

| | gelés | panel neuf (rangs 5001 à 5300) |
|---|---|---|
| tableaux | 4 375 | 200 |
| tableaux changés | 12 | 2 |
| lignes qui tombent sur leur total | 35 443 → 35 543 | 1 012 → 1 024 |

- **C0 tenu** : 13 lignes, écart nul sur chacune. Lu en direct à la SEC avec la chaîne de
  l'application, McGranahan sort à 10 697 800, 13 272 700 et 9 966 900 $, les montants
  balisés.
- **C1, C2, C3, C5 et C6 tenus** sur les deux panels, donc **C4** aussi. Aucune règle
  retouchée après lecture du panel neuf.
- **C7 tenu** : les quatorze tableaux relus contre leur grille, chaque montant est à la
  bonne personne et au bon exercice.
- `WU` est le seul tableau à décimales. Les treize autres (`PVH`, `UUUU`, `QCRH`, `BELFA`,
  `SBCF`, `CZFS`, `CDZI`, `AVBC`, `TAYD`, `SOTK`, `TKNO`, `DTI`, `CIZN`) viennent de R5 :
  leurs colonnes se touchent. Chez `PVH`, R1 joue aussi (« N/A 2,225,040 2,221,317 »).
- `EOG` et `TTAN`, détenus, relus en direct : complets, sur leurs totaux.

## Hors périmètre

- `SBCF`, Shaffer : « 1,749.963 » peut se lire 1 749,963 ou 1 749 963. Ses trois
  exercices restent vides.
- `BELFA`, Bittner : l'émetteur écrit « 2005 » pour 2025 ; la ligne reste vide.
- Des noms restent mal coupés (« Lea Rytz Goldman6Global Brand », `PVH`) : D197-2.
- `WU` ne sert aucun administrateur : D210.
