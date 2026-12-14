# D190 — des paies servies sous un intitulé

Règles et critères écrits le 2026-12-14, **avant** la retouche et avant de lire le
panel H. Rejouer : `python -m scripts.measure_intitules_reste`.

## Les causes (lues dans les grilles déjà gelées)

| titre | servi | ce que porte la cellule |
|---|---|---|
| `WSBC` | « Sr. » comme une personne, huit lignes 2024 et 2023 de quatre dirigeants | « Sr. Executive Vice » ouvre la ligne |
| `PARR` | « – Senior Vice », « –President and », « Refining and Logistics » | l'intitulé commence par un tiret |
| `ARQT` | « M.D., Ph.D. » | les diplômes seuls sur une ligne |
| `RNST` | « Waycaster(1) Principal », « Chapman(1) Principal » | « Principal Executive Officer » collé ; la paie de Mabry part avec |
| `APPN` | « Robert Kramer(5)General Manager » | « General Manager » collé |
| `MMS` | « Ilene R. BaylinsonGM U.S. Services » | « GM U.S. » collé |
| `CWK` | « ANDREW MCDONALD,Global » | « ,Global President » |
| `HAL`, `QLYS` | « … Director » | « Director, President » après le nom |
| `CATY` | « Heng W. Chen 5/ » | appel de note « 5/ » |
| `IRT` | « Michele Weisbaum ( » | « (General Counsel) » |

## Les règles (R10)

1. Une ligne qui commence par « Sr. », par un tiret, ou qui n'est que des diplômes
   (`M.D.`, `Ph.D.`, `J.D.`) est un intitulé ; le tiret n'est pas servi.
2. Coupent un nom collé, en plus de D185 et D187 : « Principal » devant
   « Executive / Financial / Accounting », « General Manager », « GM U.S. », une
   virgule suivie de « Global President », « Director, » devant une fonction.
3. La parenthèse coupe aussi sur « General Counsel ».
4. L'appel de note « 5/ » est ôté d'un nom.

## Les panels

- **Vus** : les gels de gouvernance déjà commités.
- **H** (neuf) : sociétés de rang 1801 à 2400 de `company_tickers.json`, absentes
  de tout gel. Sa lecture « avant » est prise avant la retouche, sans être lue.

## Les critères

« Avant » = la chaîne de lecture en production (cache `v22`).

- **C0** contrôle : les onze titres du tableau montrent le défaut avant, plus après.
- **C2** : aucune ligne ni aucun montant perdu ou changé. Une ligne **ajoutée** est
  admise seulement si elle retombe sur son total et est relue à la main.
- **C3** : aucun couple (nom, exercice) en double que la retouche aurait créé.
- **C4** : chaque nom servi après est écrit dans le tableau.
- **C5** : **chaque** nom changé, relu à la main dans sa cellule.
- **Refus** : une seule personne qui disparaît, ou une seule ligne donnée à la
  mauvaise personne, sur n'importe quel panel : la règle fautive n'est pas
  appliquée.
- Les intitulés restants sur H sont nommés ; aucune règle n'est retouchée après
  lecture de H.

## Résultats (2026-12-14)

| | vus | H (neuf) |
|---|---|---|
| tableaux lus | 963 | 199 |
| lignes, après | 12 111 | 2 279 |
| noms servis, avant → après | 4 941 → 4 937 | 962 → 962 |
| montants perdus ou changés (C2) | 0 | 0 |
| lignes ajoutées | 8 (`RNST`) | 0 |
| (nom, exercice) créés en double (C3) | 0 | 0 |
| noms non écrits dans le tableau (C4) | 0 | 0 |

- **C0 passe sur dix titres sur onze.** `PARR` garde **une** ligne 2023 sous
  « Refining and Logistics », suite de « – Executive Vice President, » (la paie est
  celle de Richard Creamer). La règle qui la prendrait n'est pas écrite : elle
  l'aurait été après lecture de H.
- **C2** passe : les 8 lignes ajoutées sont les exercices 2024 et 2023 de quatre
  dirigeants de `RNST`, retrouvés parce que leurs noms sont enfin reconnus (la
  garde de D189 ne se déclenche plus). Chacune retombe sur son total publié, et
  chaque salaire est relu sur sa ligne de la grille. Le compteur de
  `measure_intitules_reste` en affiche 13 : il compare rang à rang, et les lignes
  ajoutées décalent la suite. Le test de D189 qui attendait leur absence est
  remplacé ; la garde reste testée sur `SPHR`.
- **C5** passe : chaque nom changé est relu. Sur H, `DBD` est corrigé ;
  `TRMK` passe d'un nom suivi de tout l'intitulé à « Thomas C. Owens Treasurer
  and » : toujours faux, même personne.
- **Restent sur H**, non corrigés (D194) : « Advisor to the » (`KALU`) et « Founder
  & former » (`BL`) servis comme des personnes ; intitulés collés chez `ONDS`,
  `DXPE`, `DNOW`, `TRMK`, `NWN`, `TBBK`, `WEN`, `RDW`, `QCRH`, `CBL`, `RXRX`,
  `VIR` ; noms vides chez `EFOR`.
- Vu aussi, sans rapport avec la retouche : chez `PARR` la paie 2025 de William
  Monteleone n'est pas lue (le nom est sur la deuxième ligne du bloc), et `WSBC`
  sert **aucun salaire** (colonne `null` sur toutes ses lignes).
