# D195-1 : une note collée ou un « total hors retraite » fausse la colonne

Écrit le 2026-12-15, **avant** la retouche et avant la lecture du panel neuf.

## Constat (sur les gels de `docs/phase0/`)

Deux erreurs de classement des colonnes d'edgartools, trouvées en lisant les
tableaux de D195 et D194-2 :

1. **Appel de note collé** : « Salary1($) », « Bonus1($) », « Total1 ($) » ne
   sont pas reconnus (`\bsalary\b`). La colonne sort à `null` alors qu'elle est
   publiée, et la ligne ne tombe pas sur son total (`WFC`, `WSBC`, `RL`, `RGA`,
   `FTI`, `BC`…).
2. **« Total Without Change in Pension Value »** : classée `pension_change`
   parce qu'elle cite « pension ». Le **total** est servi comme une variation de
   retraite (`CAT`, `ED`, `ALL`, `DOW`, `PPL`, `FE`, `RF`, `WEC`…) : une valeur
   fabriquée.

## Règle

1. Un nombre d'une ou deux chiffres collé à un mot d'au moins quatre lettres,
   et ses suivants après virgule, sont retirés de l'en-tête avant classement.
2. Un en-tête « total » suivi de « without » ou « excluding » n'est **aucune**
   colonne de composition : ni `pension_change`, ni `total`.

## Critères (fixés avant lecture)

Comparaison sans et avec la règle, ligne à ligne (nom, exercice), sur tous les
tableaux gelés (dirigeants et administrateurs), puis sur un panel neuf (rangs
SEC 3101 à 3300).

- **C1** : une ligne qui tombait sur son total y tombe toujours, et aucun
  montant non vide n'y change.
- **C2** : aucun tableau ne perd de ligne ; par tableau, le nombre de lignes qui
  tombent sur leur total ne baisse pas.
- **C3** : après la règle, aucune ligne ne sert en `pension_change` le montant de
  son total quand d'autres composantes sont non nulles.
- **C4** : C1 à C3 tiennent sur le panel neuf.
- **C5** : tout montant neuf sur une ligne qui ne tombe pas sur son total est
  nommé.

## Amendement après la première lecture (2026-12-15)

C1 à C3 tenaient, mais la relecture de C5 a montré que `BB`, vide avant la
règle, sortait 5 lignes incomplètes dont une paie sous le nom d'une autre
personne (`Phil Kurtz`, deux fois sur 2026). Deux critères ajoutés, et la règle
resserrée :

- **C6** : un tableau des dirigeants qui n'existait pas sans la règle est
  entièrement juste (total retrouvé, nom d'au moins deux mots) ou n'est pas
  servi.
- **C7** : aucun doublon (nom, exercice) nouveau.

La règle est posée après la lecture des noms (D174), qui repart de zéro à chaque
relecture : posée avant, une seconde lecture allongeait les intitulés (`APLE`).

## Résultats (`scripts/measure_entetes_marques.py`)

| | gelés | panel neuf |
|---|---|---|
| tableaux | 2 882 | 199 |
| tableaux changés | 31 | 0 |
| lignes qui tombent sur leur total | 24 963 → 25 307 | 1 398 → 1 398 |
| total servi en retraite | 35 → 0 | 0 → 0 |

- **C1, C2, C3, C6, C7 passent** sur les deux.
- **C4** tient **à vide** : le panel neuf (rangs 3101 à 3300, petites valeurs) ne
  porte aucun des deux en-têtes. Il prouve l'absence d'effet de bord, pas le
  gain.
- **C5**, relu à la main : les montants neufs sur une ligne qui ne tombe pas
  juste sont ceux publiés ; une autre colonne manque, qui manquait déjà
  (`FIG` actions, `CCBG` « Stock A wards », `BC` administrateurs, `PJT`
  « Other3 »).

## Hors périmètre

Les autres causes de D195 (`GS` : actions sur deux sous-colonnes ; `MRK` :
ligne de tirets ; tableaux sans aucune ligne lue) : ligne D195-2.
