# D186 — le salaire de Berkshire était servi en prime

Sonde : `python -m scripts.measure_salaire_decale --fetch` (lit la SEC, fige
`salaire-decale-brut.json`), puis sans option (relit tous les gels).

## 1. La cause, lue sur la grille gelée de `BRK-B` avant d'écrire les critères

Le tableau a deux lignes d'en-tête. La seconde (« Salary », « Bonus ») suit des
cellules « Name » et « Year » fusionnées sur les deux lignes : la grille ne les
répète pas, et les deux sous-titres glissent à gauche. « Salary » tombe sous le
nom, « Bonus » sous la colonne des salaires. Le total, écrit
« TotalCompensation » sans espace, n'est pas reconnu.

## 2. Règle candidate R, écrite avant toute lecture sous R

1. Déclencheur : la première ligne sous l'en-tête ne porte que des intitulés de
   colonnes de montants (au moins deux, aucun montant), et le premier est à
   gauche de la colonne « Year » — impossible sans cellules fusionnées.
2. Elle est alors replacée : son premier intitulé vient sous le premier intitulé
   de groupe à droite de « Year ».
3. La lecture replacée n'est retenue que si **chaque** ligne datée qui porte des
   montants tombe sur son total publié (contrôle de D175). Sinon rien ne change.
4. Un en-tête entier « TotalCompensation » est la colonne du total.

## 3. Panel

- **Panel vu** : toutes les grilles déjà gelées dans `docs/phase0/`. `BRK-B` est
  le contrôle et ne juge pas.
- **Panel neuf** : les sociétés de rang 1201 à 1400 de `company_tickers.json`,
  hors celles du panel vu. Ses grilles n'ont pas été lues à l'écriture.

## 4. Critères

- **C0** (contrôle) : sans R, `BRK-B` n'a aucun salaire ; avec R, le directeur
  général sort avec 100 000 $ de salaire, sans prime.
- **C1** : toute ligne dont une valeur change tombe sur son total publié avec R.
- **C2** : aucune ligne perdue ni ajoutée.
- **C3** : toute ligne qui tombait sur son total publié y tombe encore, avec les
  mêmes montants.
