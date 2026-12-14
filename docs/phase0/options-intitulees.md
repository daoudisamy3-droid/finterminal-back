# D184 — une colonne « Stock Options » n'est pas reconnue

Sonde : `python -m scripts.measure_options_intitulees --fetch` (lit la SEC, fige
`options-intitulees-brut.json`), puis sans option (relit ce gel et les
précédents).

## 1. La cause, lue avant d'écrire les critères

Chez `UTHR`, le tableau des administrateurs intitule la colonne
« StockOptions(2) ». edgartools ne connaît que `option award` : la valeur publiée
sort à `null` (cinq lignes hors somme à D179). Sur les grilles déjà gelées,
d'autres en-têtes disent la même chose sans ces deux mots dans cet ordre :
« Option/SAR Awards » (`L`, `YUMC`, `MAS`, `HCA`), « OptionsAwards » (`INVH`),
« StockOptions » (`GEHC`), « Non-QualifiedStockOptions » (`LH`).

## 2. Règle candidate R, écrite avant la lecture du panel neuf

Une colonne est `option_awards` quand son en-tête est **entièrement** « Stock
Options » (précédé au plus de « Non-qualified », suivi au plus de « Award(s) »),
« Option(s) Award(s) » ou « Option/SAR Award(s) », puis au plus de « ($) » ou
« $ » et d'appels de note ; l'espace entre deux mots est facultative. Motif
ajouté en FIN de liste, pour les deux tableaux. « RSUs/Options », « (#) »,
« Options outstanding » ne sont pas reconnus.

## 3. Panel, fixé avant lecture

- **Panel vu** : toutes les grilles déjà gelées dans `docs/phase0/`. `UTHR` y est
  le contrôle et ne juge pas.
- **Panel neuf** : les sociétés de rang 761 à 920 de `company_tickers.json`
  (SEC), hors celles du panel vu.

## 4. Critères

- **C0** (contrôle) : sans R, `option_awards` est à `null` sur toutes les lignes
  d'administrateurs d'`UTHR`.
- **C1** (rien de perdu) : lignes appariées par nom et exercice. Aucune ligne ne
  disparaît ; chaque valeur non nulle sans R sort identique, **ou** passe à
  `option_awards` au même montant depuis une autre colonne, et la grille le
  montre sous l'en-tête d'options. Tout autre écart refuse R.
- **C2** (justesse) : sur chaque ligne qui gagne une valeur et publie un total, la
  somme des composantes égale le total à 2 $ près. Chaque ligne qui ne tient pas
  est relue dans la grille ; une seule valeur mal rangée et R est refusée.
- **C3** (portée) : compter les sociétés qui gagnent, sur les deux panels. Zéro
  gain sur le panel neuf est un résultat admis : il est dit.

## 5. Résultat (2026-12-14)

| panel | grilles | sociétés | gagnent | C1 | lignes hors somme (C2) |
|---|---|---|---|---|---|
| vu | 758 | 508 | `UTHR`, `HCA`, `LH`, `L`, `MAS`, `GEHC` | tenu | 0 |
| neuf (761-920) | 105 | 68 | — | tenu | 0 |

- **C0 tenu**. **R retenue** : `governance.read_option_headers`, cache `v17`.
- **Limite** : le panel neuf porte peu de circulaires (beaucoup d'émetteurs
  étrangers à ce rang) et aucun gain ; la justesse repose sur les 65 lignes
  retrouvées du panel vu, qui tombent toutes sur leur total publié. Aucune des
  six sociétés n'est détenue ni suivie, d'après la file et les panels.
