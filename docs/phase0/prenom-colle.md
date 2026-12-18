# D203-14 : un prénom collé au nom vide tout le tableau (BlackBerry)

Cause, règle et critères écrits le 2026-12-18, **avant** de lire les panels neufs.
Rejouer : `python -m scripts.measure_prenom_colle`.

## Constat

Circulaire 2026 de `BB` (`0001070235-26-000054`), chaîne de `main` (`6078a49f`) : aucune ligne
servie, 14 lignes payées non lues.

La file accusait les appels de note collés aux montants (« 304,0868 » pour 304 086 et la note 8) et
l'intitulé « Equity Awards6 ». **Ce n'est pas la cause** : relu ligne par ligne, D210-3 sait ôter ces
notes, D208-2 sait lire cette colonne, et D189 remet chaque exercice antérieur (trois cases trop à
gauche) sous son intitulé.

La cause est un seul nom. La case de la cinquième dirigeante imprime « Jennifer », « Armstrong-Owen »
et « Chief People Officer » sur trois lignes ; le texte arrive collé, « JenniferArmstrong-OwenChief
People Officer ». Une fois le poste coupé il reste **un seul mot**, que D174 refuse de prendre pour une
personne : la case est lue comme la suite du poste de Phil Kurtz, qui a alors deux exercices 2026. D189
voit le doublon et relit **tout le tableau** sans recaler les exercices antérieurs : il n'en reste que
cinq lignes sur quatorze, et D208-2 refuse l'ensemble.

## Règle

Dans `read_people_names`, quand ce qui précède le poste n'est qu'un mot :

- **R1** : ce mot est un prénom d'au moins quatre lettres puis un nom, collés (« JenniferArmstrong-Owen ») ;
  ni chiffre ni apostrophe (`KLRS` « AlloVir's Former Chief… » est une société).
- **R2** : et sa ligne **ouvre un bloc** : son exercice n'est pas antérieur à celui de la ligne payée
  du dessus. Une suite de poste (« BlackRock President ») est sur un exercice plus ancien de la même
  personne.

L'espace est alors remise, là où l'émetteur va à la ligne. Les montants ne sont pas touchés, et les
gardes de D208-2 (chaque ligne sur son total, aucune ligne payée oubliée) restent telles quelles.

## Critères (fixés avant lecture)

Deux panels neufs, sans titre gelé ni relu par un lot de paie : `neuf`, le tirage des lots précédents
(60 au plus) ; `cible`, les circulaires 2026 que la recherche plein texte de la SEC rend pour
« Bonus Equity Awards » et « Salary Equity Awards » (la colonne de `BB`).

- **C0** : en direct, `BB` sert 14 lignes, lignes non lues 0 ; Giamatteo 2024 : 8 417 333 ;
  Armstrong-Owen 2025 : 1 975 876 ; « Jennifer Armstrong-Owen » en deux mots ; l'intéressement de
  Giamatteo 2024 vaut 304 086, sans la note ; aucune ligne hors total.
- **C1** : sur les grilles de dirigeants gelées, aucun montant ne change, aucune ligne ne disparaît,
  `BB` seule excepté.
- **C2** : sur les grilles d'administrateurs gelées, aucun montant servi ne change.
- **C3** : chaque société changée est relue à la main, trois lignes au plus.
- **C4** : sur les deux panels, aucun montant juste ne change ; chaque nom coupé est dit et relu.
- **C5** : aucune lecture ne devient plus lente que 12 s du fait de la règle (`SMR` y était déjà).
- **Refus** : un seul montant ou un seul nom servi faux. Aucune règle retouchée après lecture sans un
  panel de plus.
