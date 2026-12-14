# D185 — quatre noms qui gardent un bout d'intitulé

Règles et critères écrits le 2026-12-14, **avant** la retouche et avant de lire le
panel F. Rejouer : `python -m scripts.measure_intitules_exec`.

## Les causes (lues dans les grilles déjà gelées)

| titre | servi | ce que porte la cellule |
|---|---|---|
| `EQT` | `J.E.B. BolenExec`, `Sarah FentonExec` | `J.E.B. BolenExec VP Operations` : « Exec » n'est coupé qu'à « VP » |
| `AR` | `Michael N. Kennedy (Chief`… | intitulé entre parenthèses après le nom |
| `COO` | `Gerard H. Warner IIIPresident` | chiffre romain en capitales, puis « President, » : la règle des capitales exigeait une lettre ou une espace après le mot |

## Les règles (R8)

- « Exec » suivi de « VP » ou « Vice » coupe un nom collé.
- Une parenthèse qui ouvre sur `Chief`, `Chair`, `President`, `Former`,
  `Interim`, `CEO` ou `CFO` coupe le nom à la parenthèse.
- La règle des deux capitales accepte aussi une virgule ou la fin de la cellule
  après `Chair`, `Chief`, `President`.

## Les panels

- **Vus** : les gels de gouvernance déjà commités.
- **F** (neuf) : réponse du screener (États-Unis, 6 à 10 Md$), les 90 premiers
  titres absents de tout gel (`intitules-exec-panel-f.json`). Sa lecture
  « avant » est prise avant la retouche, sans être lue.

## Les critères

« Avant » = la chaîne de lecture en production.

- **C0** contrôle : les trois titres du tableau montrent le défaut avant, plus après.
- **C2** : aucune ligne ni aucun montant perdu, ajouté ou changé.
- **C3** : aucun couple (nom, exercice) en double que la retouche aurait créé.
- **C4** : chaque nom servi après est écrit dans le tableau.
- **C5** : **chaque** nom changé, relu à la main.
- **Refus** : une seule personne qui disparaît, ou une seule ligne donnée à la
  mauvaise personne, sur n'importe quel panel : la règle fautive n'est pas
  appliquée.
- Les intitulés restants sur F sont nommés ; aucune règle n'est retouchée après
  lecture de F.

## Résultats (2026-12-14)

| | vus | F (neuf) |
|---|---|---|
| tableaux lus | 400 | 54 |
| lignes | 4 084 | 538 |
| noms servis, avant → après | 2 104 → 2 104 | 279 → 279 |
| montants ou lignes changés (C2) | 0 | 0 |
| (nom, exercice) créés en double (C3) | 0 | 0 |
| noms non écrits dans le tableau (C4) | 0 | 0 |

- **C0** passe : `EQT`, `AR`, `COO` sont propres.
- **C5** passe : chaque nom changé est relu dans sa cellule ; aucune personne ne
  disparaît. Vus : `AR`, `COO`, `EQT`, et `IQV` (« W. Richard Staub, III », le
  suffixe est publié et était perdu). F : `AM`, `SCI` (« Sumner J. Waring, III »,
  même cas).
- **Une correction après la première passe** : la première écriture du code
  refusait « (Chairman », que la règle écrite (« ouvre sur `Chair` ») couvre.
  `AR` (vu) et `AM` (F) la montraient. Le code est aligné sur la règle ; la règle
  n'a pas changé.
- **Restent sur F**, non corrigés : `AM` (`Schultz (Sr.`, `Krueger (Sr.`), `AAON`
  (`Gary D. FieldsSpecial Advisor to the`), `FHN` (`D.T. Popwell SEVP—Senior
  Strategic`), `FLR` (`Alvin C. Collins Business`), `PACS` (`…Director` collé),
  `TFX` (`…Corporate` collé), `CVLT` (`CCO` servi comme un nom), `LOAR` (`Charles`,
  `Glenn`, `D’Alessandro`).
- Vu aussi sur `AM`, antérieur à D185 : une ligne datée de l'exercice 2000.
