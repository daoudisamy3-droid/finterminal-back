# D203-12 : un tableau de cibles de prime cache le tableau de paie (Allient)

Cause, règle et critères écrits le 2026-12-18, **avant** de lire les panels neufs.
Rejouer : `python -m scripts.measure_cibles_avant_paie`.

## Constat

Lu en direct à la SEC le 2026-12-18 (circulaire 2026 d'`ALNT`), avec la chaîne de `main`
(`85ebea9b`). Aucune ligne servie, 13 lignes payées non lues.

edgartools part de la première phrase qui cite « Summary Compensation Table » et retient, parmi
les dix tableaux qui la suivent, celui que son score préfère. Chez `ALNT`, c'est le tableau des
**cibles de prime** (« Name », « Percentage of Base Salary », « Service-Based Awards (#) ») :
ni exercice ni total, donc aucune ligne lisible (edgartools saute toute ligne sans exercice).
Comme un tableau a été trouvé, la recherche par titre de D188 (`_titled_sct_table`), qui trouve le
vrai tableau sous son titre, n'est jamais essayée.

Les autres titres vides de la ligne ont chacun une autre cause (`VUZI`, `PED`, `FTK` : aucun
tableau trouvé ; `NUTX`, `BB` : tableau trouvé, colonnes mal lues) : hors de ce lot.

## Règle

- **R1** : un tableau trouvé par edgartools dont le texte entier ne contient ni « year » ni
  « total » est tenu pour non trouvé ; la recherche par titre de D188 est alors essayée, avec
  toutes ses gardes (titre exact, en-tête « year », « salary », « total », et, le tableau étant
  lointain, chaque ligne sur son total ou prouvée seule).

Un tableau sans ces deux mots ne rendait déjà rien : la règle ne peut changer que des sociétés
servies vides.

## Critères (fixés avant lecture)

Deux panels neufs, sans aucun titre gelé ni relu par un lot de paie : `neuf`, le tirage des lots
précédents (60 au plus) ; `cible`, les circulaires 2026 que la recherche plein texte de la SEC rend
pour « Percentage of Base Salary » (le libellé des tableaux de cibles).

- **C0** : en direct, `ALNT` sert 13 lignes (Warzala 2025 : 3 530 820 ; Michaud 2025 : 926 819) ;
  le compte des lignes non lues vaut 0.
- **C1** : sur les grilles de dirigeants gelées, aucune ligne juste ne change, aucune ne disparaît.
- **C2** : sur les grilles d'administrateurs gelées, aucun montant servi ne change.
- **C3** : chaque société changée du gel est relue à la main, trois lignes au plus.
- **C4** : sur les deux panels, aucun montant juste ne change ; chaque tableau gagné est dit et relu.
- **C5** : aucune lecture au-delà de 12 s (plafond de la route : 18 s).
- **Refus** : un seul montant servi faux. Aucune règle retouchée après lecture sans un panel de plus.
