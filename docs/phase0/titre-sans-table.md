# D203-19 : un tableau de paie titré sans le mot « Table » n'est pas lu (Paccar, RBC Bearings)

Cause, règle et critères écrits le 2026-12-18, **avant** de lire le panel.
Rejouer : `python -m scripts.measure_titre_sans_table`.

## Constat

Cinq circulaires relues avec la chaîne de `main` (`bdad95bb`) : aucune ligne servie, aucun tableau reconnu.

| Titre | Ce que l'émetteur écrit au-dessus du tableau |
|---|---|
| `PCAR` | « 2025 Summary Compensation » |
| `RBC` | « Summary Compensation » |
| `COFS` | « Summary of Executive Compensation », puis « Summary Compensation » en première ligne du tableau |
| `DOMH` | « Summary of Compensation Table » |
| `CVGI` | « 2025 Summary Compensation Table ("SCT") » |

`CVGI` a une seconde cause : « DiscretionaryBonus($) » est collé, la prime de Cheung 2025 (90 833 $) n'est pas lue,
sa ligne tombe à côté de son total et le tableau entier est refusé.

## Règle

- **R1** : `_LOOSE_TITLE`, lu seulement par les relectures de secours et le compte des lignes non lues, admet comme
  titre ENTIER « Summary [of] [Executive] Compensation [Table] [("SCT")] », précédé ou non d'exercices. Une phrase qui
  cite le tableau n'en est toujours pas un.
- **R2** : à la relecture seulement (`_NEAR_TITLES`), « Discretionary Bonus », même collé, est une prime.
- Les gardes ne bougent pas : le tableau est servi entier ou pas du tout, chaque ligne sur son total publié.

## Critères (fixés avant lecture)

- **C0** : `PCAR` et `RBC` 15 lignes, `COFS` 7, `DOMH` 5, `CVGI` 12 dont Cheung 2025 avec 90 833 de prime ; aucune ligne
  hors total, aucune non lue.
- **C1** : R1 ne touche pas les grilles gelées (elles n'ont pas de titre). Celles où paraît « discretionary bonus » sont
  rejouées avant et après : aucun montant servi ne change, aucune ligne ne disparaît.
- **C2** : panel neuf, les circulaires de 2025 et 2026 que la recherche plein texte de la SEC rend pour « Summary
  Compensation » sans « Summary Compensation Table », « Summary of Executive Compensation », « Summary of Compensation
  Table » et « Discretionary Bonus ». Seules sont lues en entier celles où R1 ou R2 peut jouer (un passage que le titre
  neuf reconnaît, ou l'intitulé) ; les autres sont identiques par construction et comptées. Aucun montant déjà servi ne
  change ; toute ligne gagnée tombe sur son total.
- **C3** : chaque société gagnée est relue à la main contre sa circulaire.
- **C4** : le compte des lignes non lues ne change que là où il dit vrai, relu à la main.
- **C5** : la lecture d'aucune société du panel ne prend plus d'une seconde de plus qu'avant.
- **Refus** : un seul montant servi faux. Aucune règle retouchée après lecture sans un panel de plus.
