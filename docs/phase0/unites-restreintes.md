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

## 5. Premier panel neuf (rangs 441 à 600, 160 sociétés) : C1 échoue tel qu'écrit

- **C0 tenu**. `CAT` gagne 8 valeurs ; `RMD`, `LH`, `UTHR` gagnent aussi.
- **C1 échoué** sur `RMD`. Relu dans la grille : sans R, la valeur publiée sous
  « Restricted stock units » est servie comme des **options** (la colonne
  « Option awards » est vide sur la ligne et le lecteur par blocs de D175 prend le
  montant voisin). R la rend aux actions, et deux lignes écartées reviennent, ce
  qui décale l'appariement par position. Aucune valeur publiée n'est perdue.
- **C2** : cinq lignes d'`UTHR` ne tombent pas sur le total, l'écart est
  exactement la colonne « Stock Options », que le lecteur ne connaît pas (D184).

## 6. Critère réécrit APRÈS cette lecture, et jugé sur un second panel neuf

- **C1 bis** : lignes appariées par NOM (et par exercice chez les dirigeants). Aucune ligne ne disparaît ; chaque valeur
  non nulle sans R sort identique, **ou** passe à `stock_awards` au même montant
  depuis une autre colonne, et la grille le montre sous l'en-tête « Restricted
  Stock Units ». Tout autre écart refuse R.
- **Panel** : rangs 601 à 760 de `company_tickers.json`, gel
  `unites-restreintes-2-brut.json`. C2 inchangé.

## 7. Résultat (2026-12-14)

| panel | sociétés | gagnent | C1 bis | lignes hors somme (C2) |
|---|---|---|---|---|
| vu, D172 | 50 | — | tenu | 0 |
| vu, D175 | 39 | `CAT` | tenu | 0 |
| neuf 1 (441-600) | 160 | `RMD`, `LH`, `UTHR` | tenu | 5 (`UTHR`, colonne non lue) |
| neuf 2 (601-760) | 159 | `MAS` | tenu | 0 |

- **R retenue** : `governance.read_restricted_units`, la sonde la rejoue depuis ce
  même code. L'appariement de C1 bis a été corrigé deux fois après lecture (les
  dirigeants reviennent sous un même nom, parfois un intitulé lu comme un nom) :
  défaut de la sonde, pas de la règle.
- `LH` gagne aussi honoraires et autres avantages : sans la colonne d'actions, la
  somme de D175 ne tombait pas et rien n'était rempli.
- **Limite** : aucune circulaire détenue ou suivie ne change sur les panels lus.
- **Reste** (D184) : « Stock Options » n'est pas un en-tête d'options (`UTHR`).
