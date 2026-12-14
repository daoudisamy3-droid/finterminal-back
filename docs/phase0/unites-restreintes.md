# D179 — une colonne « Restricted Stock Units » n'est pas reconnue

Sonde : `python -m scripts.measure_unites_restreintes --fetch` (lit la SEC, fige
`unites-restreintes-brut.json`), puis sans option (relit ce gel et ceux de D172
et D175).

## 1. La cause, lue avant d'écrire les critères

Chez `CAT`, le tableau des administrateurs intitule la colonne
« RestrictedStock Units(1) ». edgartools ne connaît que `stock award` : la valeur
publiée sort à `null`. Sur les 89 circulaires déjà gelées, deux autres en-têtes
portent « RSU », chez `PG`, et aucun n'est cette colonne : « Fees taken as
RSUs($) » (des honoraires) et « Grant Date Fair Value of RSUs($) ».

## 2. Règle candidate R, écrite avant la lecture du panel neuf

Une colonne est `stock_awards` quand son en-tête est **entièrement** « Restricted
Stock Unit(s) », suivi au plus de « Award(s) », de « ($) » ou « $ » et d'appels de
note ; l'espace entre deux mots est facultative (D172). Motif ajouté en FIN de
liste, pour les deux tableaux. Un en-tête qui dit autre chose (« (#) », « held »,
« outstanding », « Fees taken as ») n'est pas reconnu.

## 3. Panel, fixé avant lecture

- **Panel vu** : les gels de D172 (50) et D175 (39). `CAT` y est le contrôle et ne
  juge pas.
- **Panel neuf** : les sociétés de rang 441 à 600 de `company_tickers.json` (SEC),
  hors celles du panel vu.

## 4. Critères

- **C0** (contrôle) : sans R, `stock_awards` est à `null` sur toutes les lignes
  d'administrateurs de `CAT`.
- **C1** (rien de perdu) : toute valeur non nulle aujourd'hui sort identique, et
  aucune ligne ne disparaît. Zéro écart toléré.
- **C2** (justesse) : sur chaque ligne qui gagne une valeur et publie un total, la
  somme des composantes égale le total à 2 $ près. Chaque ligne qui ne tient pas
  est relue dans la grille ; une seule valeur mal rangée et R est refusée.
- **C3** (portée) : compter les titres qui gagnent, sur les deux panels. Zéro gain
  sur le panel neuf est un résultat admis : il est dit.
