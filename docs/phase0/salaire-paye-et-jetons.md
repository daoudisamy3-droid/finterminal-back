# D203-16 : « Salary Paid », des jetons chez un dirigeant, et un compte inventé (Vuzix, Escalade, Comtech)

Causes, règles et critères écrits le 2026-12-18, **avant** de lire le gel et le panel neuf.
Rejouer : `python -m scripts.measure_salaire_paye`.

## Constat

Circulaires lues avec la chaîne de `main` (`31bb5bcf`).

- **`VUZI`** (7 lignes payées, aucune servie) : la file accusait « OptionAward » et les noms sur deux
  lignes, les deux sont déjà lus. Seul « SalaryPaid ($) » ne l'est pas : chaque ligne manque de son salaire.
- **`ESCA`** (7 lignes payées, aucune servie) : six lignes sont justes ; Glazer 2025 est publié 118 000 $
  au-dessus de ce qui est lu, et ces 118 000 $ sont imprimés sous « Director Fees Earned or Paid in Cash ».
- **`CMTL`** : la file disait deux lignes manquantes sur dix. **Aucune ne manque** : le tableau a huit lignes,
  toutes servies. Traub 2024 n'a que des tirets ; cette ligne servie vide « s'apparie » à un tableau de
  dilution (2023 à 2025) placé avant, et les deux autres exercices de ce tableau passent pour de la paie.

## Règles

- **R1** : « Salary Paid » est le salaire, à la relecture de D203-2 seulement (`_NEAR_TITLES`).
- **R2** : quand rien n'est servi, une ligne sous son total est admise si son manque est, au dollar près, le
  montant imprimé sous « Director Fees ». Le montant n'est rangé nulle part : aucune colonne servie ne le
  porte, et l'émetteur lui en donne une à lui. La ligne est servie telle que publiée et `rows_off_total` la
  compte. Toutes les autres lignes doivent tomber juste. Un intitulé INCONNU fait toujours refuser (D203-15).
- **R3** : une ligne servie sans aucun montant n'apparie plus rien dans `rows_not_read`.
- **R4** : une ligne dont le salaire est aussi le total est une ligne payée (`BB` disait 14 pour 15).

## Critères (fixés avant lecture)

- **C0** : `VUZI` 7 lignes (Travers 2025 : 471 064 de salaire, 1 449 855), Russell 2024 seule hors total
  (100 $ chez l'émetteur) ; `ESCA` 7 (Glazer 2025 : 550 573), une seule hors total ; `CMTL` 8, inchangées ;
  lignes non lues 0 chez les trois.
- **C1** : sur les grilles de dirigeants gelées, aucun montant servi ne change, aucune ligne ne disparaît.
- **C2** : sur les grilles d'administrateurs gelées, aucun changement.
- **C3** : chaque société changée est relue à la main.
- **C4** : panel neuf `cible`, les circulaires de 2025 et 2026 que la recherche plein texte de la SEC rend pour
  « Salary Paid Bonus » et « Director Fees Salary Bonus » (titres jamais relus) : aucun montant juste ne change.
- **C5** : aucune lecture ne dépasse 12 s du fait des règles.
- **C6** : sur les pages des panels, un compte `rows_not_read` qui change est relu contre la page.
- **Second panel, fixé le même jour avant de le lire** : `cible` est vide, les 5 959 titres des lots passés
  couvrent toutes les réponses de la recherche. `relu` : les 24 premiers titres que rendent « Salary Paid Bonus »,
  « Principal Position Year Salary Paid » puis « Salary Paid », **déjà relus ou non**, lus en direct avec les deux
  chaînes. Ce n'est pas un panel neuf ; c'est celui où R1 a le plus de chances de se tromper. Mêmes C3 à C6.
- **Refus** : un seul montant servi faux. Aucune règle retouchée après lecture sans un panel de plus.
