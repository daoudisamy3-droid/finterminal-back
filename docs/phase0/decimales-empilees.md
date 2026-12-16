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
5. Inchangé (D196) : chaque exercice doit retomber sur son total publié, sinon rien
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
