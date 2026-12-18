# D203-11 : deux tableaux de paie lointains refusés (Marriott Vacations, Orthofix)

Causes, règles et critères écrits le 2026-12-18, **avant** de lire les panels neufs.
Rejouer : `python -m scripts.measure_tableau_sans_nom`.

## Constat

Lu en direct à la SEC le 2026-12-18 (circulaires 2026), avec la chaîne de `main` (`8b087459`).
Les deux tableaux sont **loin** de la première phrase qui cite « Summary Compensation Table » :
edgartools ne les trouve pas, et seule la recherche par titre de D188 (`_titled_sct_table`) peut
les rendre. Elle ne rend rien chez l'un, et chez l'autre la règle du tableau lointain refuse tout.

| Titre | Ce qui est publié | Pourquoi rien n'est servi |
|---|---|---|
| `VAC` | Première colonne « Fiscal Year » ; le nom et le poste seuls sur leur ligne, dans cette même colonne ; puis une ligne par exercice | L'en-tête ne dit ni « Name » ni « Principal » : `_titled_sct_table` écarte le tableau. Ce n'est pas l'exercice sous le nom, que la chaîne lit déjà |
| `OFIX` | Huit lignes ; Orthofix imprime pour Aviva McPherron (2025) un total de **1 811 906** sous des cases qui font **1 811 918** (12 $ d'écart) | Lu ligne à ligne, les sept autres tombent sur leur total. Un tableau lointain n'est servi que si TOUTES ses lignes y tombent (D188) : refusé en bloc. Le poste coupé sur la ligne suivante, que D203-10 soupçonnait, est déjà lu |

Mesuré, chaque règle seule appliquée à la chaîne : `VAC` sert 15 lignes, toutes sur leur total
publié (Avril 2025 : 3 994 416) ; `OFIX` 8 lignes, dont celle de McPherron telle que publiée.

## Règles

- **R1** (`VAC`) : la recherche par titre admet un tableau dont l'en-tête ne dit ni « Name » ni
  « Principal » **si sa première case d'en-tête est l'exercice** (« Year », « Fiscal Year »). Tout le
  reste est exigé comme avant : le titre exact, le score, « year », « salary » et « total », et, le
  tableau étant lointain, chaque ligne sur son total.
- **R2** (`OFIX`) : quand rien n'est servi, la relecture de D203-2 n'est plus refusée en bloc par la
  règle du tableau lointain ; c'est `_proven_table` qui la juge, comme pour un tableau proche
  (chaque nom une personne, chaque ligne payée lue, en-tête empilé valide).
- **R3** (`OFIX`) : dans `_proven_table`, une ligne hors de son total est admise sans le seuil de
  huit lignes justes **si `_read_as_published` la prouve** (D203-4, EAF : mêmes cases qu'une ligne
  juste, chaque montant publié servi). Gardé : une ligne sur quatre au plus, et ses cases doivent
  DÉPASSER son total (une somme inférieure dit une colonne non lue : refus). La ligne est servie
  telle que publiée et comptée dans `rows_off_total` (D210-7).

## Critères (fixés avant lecture)

Deux panels neufs, sans aucun titre gelé ni relu par un lot de paie : `neuf`, le tirage des lots
précédents (60 au plus) ; `cible`, les circulaires 2026 que la recherche plein texte de la SEC rend
pour « Fiscal Year Salary » (60 au plus).

- **C0** : en direct, `VAC` sert 15 lignes (Avril 2025 : 3 994 416) et `OFIX` 8 (Calafiore 2025 :
  7 310 039 ; McPherron 2025 : 1 811 906 tel que publié) ; le compte des lignes non lues vaut 0 chez
  les deux.
- **C1** : sur les grilles de dirigeants gelées, aucune ligne juste ne change, aucune ne disparaît.
- **C2** : sur les grilles d'administrateurs gelées, aucun montant servi ne change.
- **C3** : chaque société changée du gel est relue à la main, trois lignes au plus.
- **C4** : sur les deux panels, aucun montant juste ne change ; chaque tableau gagné est dit et relu,
  et chaque ligne gagnée hors de son total est relue contre la circulaire.
- **C5** : aucune lecture au-delà de 12 s (plafond de la route : 18 s).
- **Refus** : un seul montant servi faux. Aucune règle retouchée après lecture sans un panel de plus.
