# D203-17 : une colonne « Severance » vide le tableau de paie (International Paper)

Cause, règle et critères écrits le 2026-12-18, **avant** de lire le gel et le panel.
Rejouer : `python -m scripts.measure_indemnite_depart`.

## Constat

Circulaire d'`IP` du 2026-03-27 (`0001628280-26-021729`), lue avec la chaîne de `main` (`460a0925`) : le tableau
est trouvé, ses dix intitulés aussi, sauf « Severance ($) ». Une seule ligne y porte un montant : Joy N. Roman 2025,
1 635 000 $. Elle sort 1 635 000 $ sous son total, et le tableau étant servi entier ou pas du tout, rien n'est servi.

## Règle

- **R1** : quand rien n'est servi (relecture de D203), une colonne « Severance », « Severance Pay », « Severance Payments »
  ou « Severance Benefits », et elle seule dans son intitulé, est réunie à « All Other Compensation ». Ce n'est pas un
  rangement à nous : le règlement S-K, article 402(c)(2)(ix)(D), met les montants liés à un départ dans cette colonne.
- **R2** : il faut une colonne « Severance » et une colonne « All Other Compensation », une de chaque. Sinon, rien ne change.
- Chaque ligne doit toujours tomber sur son total (D203), sinon le tableau est refusé comme avant.

## Critères (fixés avant lecture)

- **C0** : `IP` sert ses douze lignes payées ; Roman 2025 a 1 841 167 d'« autres » (1 635 000 + 206 167) pour un total de
  6 016 552 ; Silvernail 2025, 345 006 et 14 838 324 ; aucune ligne hors total, aucune non lue.
- **C1** : la règle ne peut toucher qu'une grille de dirigeants où paraît le mot « severance ». Toutes celles du gel sont
  rejouées avant et après : aucun montant servi ne change, aucune ligne ne disparaît.
- **C2** : les administrateurs ne passent pas par cette lecture ; ceux du panel sont identiques avant et après.
- **C3** : chaque société changée est relue à la main contre sa circulaire.
- **C4** : panel `cible`, les 20 premiers titres que la recherche plein texte de la SEC rend pour « Severance All Other
  Compensation », « Severance Payments All Other Compensation » et « All Other Compensation Severance » (circulaires de
  2025 et 2026), déjà relus ou non : aucun montant juste ne change.
- **C5** : la règle n'ajoute pas plus d'une seconde à la lecture d'`IP` (10 s avant, plafond de 18 s).
- **Refus** : un seul montant servi faux. Aucune règle retouchée après lecture sans un panel de plus.
