# D177 — les intitulés encore servis comme des noms

Critères écrits le 2026-12-14, **avant** d'écrire la retouche et de lire le panel D.
Rejouer : `python -m scripts.measure_intitules_restants`.

## La cause (lue dans les grilles gelées de D174)

- `PGR`, `FAST`, `HCA` : la suite d'un intitulé est publiée sur la ligne d'un
  exercice **antérieur** (« Claims President », « Accounting Officer and
  Treasurer », « – Chief Legal and »). Elle ne commence par aucun mot de
  fonction : R1 de D174 ne la voit pas.
- `APD`, `CSX` : intitulé collé au nom par un mot absent de la liste (« Group
  President », « Retired »).

## La règle

- **R4** : un nom neuf n'est pas une personne nouvelle quand **toutes** ces
  conditions tiennent : le tableau est rangé de l'exercice le plus récent au
  plus ancien ; la ligne porte l'exercice qui suit immédiatement celui de la
  ligne d'avant, et pas le plus récent ; la cellule est sur cette même ligne et
  porte un mot de fonction. La ligne reste à la personne en cours et la cellule
  complète son intitulé. La règle SEC (§ 229.402) veut qu'un dirigeant nommé
  ait servi le dernier exercice : son bloc commence par lui.
- **R2 étendue** : `Group President` et `Retired` coupent un nom collé.

## Les panels

- **A, B, C** : ceux de D174. Vus : ils ne servent qu'à chercher une casse.
- **D** (neuf) : réponse du screener (États-Unis, 25 à 55 Md$), titres absents
  de tout gel de gouvernance, les 80 premiers
  (`intitules-restants-panel-d.json`). Gelé et lu **après** l'écriture de la
  règle.

## Les critères

« Avant » = la lecture en production (D174).

- **C0** contrôle : avant, les cinq titres montrent le défaut ; après, non.
- **C2** : aucune ligne ni aucun montant perdu, ajouté ou changé.
- **C3** : aucun couple (nom, exercice) en double que la retouche aurait créé.
- **C4** : chaque nom servi après est écrit dans le tableau.
- **C5** : **chaque** nom changé, relu à la main : le nom retiré est un intitulé,
  et la ligne va à la personne dont le bloc le porte.
- **Refus** : une seule personne qui disparaît, ou une seule ligne donnée à la
  mauvaise personne, sur n'importe quel panel : R4 n'est pas appliquée.
- Les intitulés restants sur D sont nommés ; la règle n'est pas retouchée après
  lecture de D.

## Résultats (2026-12-14)

| | A | B | C | D (neuf) |
|---|---|---|---|---|
| tableaux lus | 22 | 25 | 26 | 48 |
| lignes | 190 | 229 | 221 | 436 |
| noms servis, avant → après | 110 → 110 | 137 → 134 | 139 → 137 | 259 → 257 |
| montants ou lignes changés (C2) | 0 | 0 | 0 | 0 |
| (nom, exercice) créés en double (C3) | 0 | 0 | 0 | 0 |
| noms non écrits dans le tableau (C4) | 0 | 0 | 0 | 0 |

- **C0** passe sur les cinq titres.
- **C5** passe : sur D, `AEE` (`Michael L. Moehn Group` → `Michael L. Moehn`),
  `ODFL` (`Affairs` → `Ross H. Parr`) et `TER` (`Counsel and Secretary` →
  `Ryan Driscoll`), relus dans les grilles. Aucune personne ne disparaît.
- **Restent sur D**, non corrigés (la règle n'est pas retouchée après lecture) :
  `EXPD` (`Geographies`), `GEHC` (`VP and`), `ODFL` (`Strategic Development`),
  `TER` (`Test`), des fins d'intitulé sans mot de fonction ; `NTRS`
  (`MICHAEL G. O’GRADYChairman and`), `PCG` (`Stephanie N. WilliamsVP and
  Controller…`), `ALAB` (`Jitendra Mohan,Co-Founder`), des intitulés collés
  (ligne D181).
