# D183 — chez JPM et IQVIA, des exercices manquent

Sonde : `python -m scripts.measure_exercices_manquants --fetch` (lit la SEC, fige
`exercices-manquants-brut.json`), `--avant` (fige la lecture du code d'avant),
puis sans option (compare).

## 1. La cause, lue sur les grilles déjà gelées, avant d'écrire les critères

- `JPM`, exercices 2024 et 2023 : la case du nom couvre trois lignes, edgartools
  ne la reporte pas, et l'année tombe dans la colonne du **nom**, trois cases à
  gauche de son en-tête. La ligne est écartée.
- `JPM`, exercice 2025 de Dimon, Rohrbaugh, Petno et Pinto : **tous les montants
  sortent à `null`**, total compris. L'appel de note est écrit dans sa propre
  case, sans parenthèses (`1,587,852` puis `6`) : le bloc porte deux « montants »
  et la lecture de D175 se refuse.
- `IQV` : aucune colonne de noms. Le nom et l'intitulé occupent une ligne à eux,
  dans la colonne de l'année. Aucune ligne n'est servie.

## 2. Règles candidates, écrites avant toute lecture sous elles

- **R1** : dans le bloc d'une colonne, un entier nu d'un ou deux chiffres écrit
  **après** un autre montant est un appel de note.
- **R2** : quand le bloc de l'année n'en porte aucune, et que la seule case
  écrite à sa gauche est une année seule, c'est celle de la ligne ; la case du
  nom est vidée.
- **R3** : quand aucune ligne n'écrit rien dans la colonne du nom, une ligne dont
  la seule case écrite est dans le bloc de l'année, avec au moins deux mots, et
  suivie d'une ligne à année, est une ligne de nom.

Les trois restent sous le contrôle de D175 pour tout montant : la somme des
composantes égale le total publié à 2 $ près.

## 3. Panel

- **Panel vu** : toutes les grilles gelées dans `docs/phase0/`. `JPM` et `IQV`
  sont les contrôles et ne jugent pas.
- **Panel neuf** : les sociétés de rang 1001 à 1120 de `company_tickers.json`
  (SEC), hors celles du panel vu. Leurs grilles n'ont pas été lues à l'écriture.
  (Les rangs 441 à 600 de D182 étaient presque tous des émetteurs étrangers.)

## 4. Critères

- **C0** (contrôle) : avant, `IQV` rend 0 ligne et `JPM` aucun total pour Dimon ;
  après, `IQV` rend des lignes et `JPM` ses exercices 2025, 2024 et 2023.
- **C1** (rien de perdu) : aucune ligne servie avant ne disparaît, aucune valeur
  ne devient un autre nombre ni `null`.
- **C2** (justesse) : chaque ligne gagnée ou remplie porte une somme égale à son
  total ; son année est imprimée sur sa ligne ; son nom est celui de son bloc,
  relu à la main sur la grille. **Un seul nom ou une seule année fausse refuse la
  règle qui l'a produit.**

## 5. Résultat (2026-12-14)

| | vu | neuf |
|---|---|---|
| grilles lues (dirigeants et administrateurs) | 611 | 147 |
| lignes avant / après | 5 356 / 5 400 | 1 144 / 1 144 |
| lignes remplies (vides auparavant) | 4 (`JPM` 2025) | 0 |
| lignes perdues ou valeurs changées | 0 | 0 |

- **C0 tenu** : `IQV` passe de 0 à 13 lignes ; `JPM` de 6 lignes (4 sans aucun
  montant) à 15, sur 2025, 2024 et 2023.
- **C1 tenu** : aucune ligne perdue, aucune valeur changée.
- **C2 tenu** : toutes les lignes gagnées ou remplies ont leur somme égale au
  total. Relues à la main sur les grilles (`JPM`, `IQV`, `OTIS`, `RMD`, `Q`) :
  noms et années justes.

Au-delà des deux contrôles : `OTIS` passe de 0 à 15 lignes (R3), `RMD` retrouve
quatre exercices 2024 et `Q` trois (R2).

**Limites** : le panel neuf (rangs 1001 à 1120) ne gagne ni ne perd rien, il
montre seulement que les règles ne cassent rien ; les gains ne sont jugés que sur
le panel vu, dont les règles ont été écrites avant d'être lues sous elles. Et le
suffixe après une virgule reste coupé comme avant (`IQV` « W. Richard Staub,
III » sort « W. Richard Staub »).
