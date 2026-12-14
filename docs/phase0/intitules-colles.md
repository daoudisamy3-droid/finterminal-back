# D181 — les intitulés restés mêlés aux noms

Critères et règles écrits le 2026-12-14, **avant** la retouche et avant de lire le
panel E. Rejouer : `python -m scripts.measure_intitules_colles`.

## Les causes (lues dans les grilles déjà gelées)

| titre | servi | ce que porte la circulaire |
|---|---|---|
| `EXPD`, `TER`, `ODFL` | `Geographies`, `Test`, `Strategic Development` | troisième ligne du bloc : la fin de l'intitulé, sans mot de fonction |
| `GEHC` | `VP and` | « VP and CFO » sous la ligne du nom |
| `NTRS` | `MICHAEL G. O’GRADYChairman and` | intitulé collé à un nom en capitales |
| `PCG` | `Stephanie N. WilliamsVP and Controller…` | « VP » absent de la coupe |
| `ALAB` | `Jitendra Mohan,Co-Founder` | « Co- » collé à la virgule |
| `AMZN` | `Jeffrey P. Bezos Founder and` | « Founder » absent de la coupe |
| `NEE`, `MLM` | `Ketchum(2)`, `Kohn10` | appel de note suivi d'une virgule |

## Les règles

- **R5** (étend R4 de D177) : à partir de la **troisième** ligne d'un bloc (la
  ligne d'avant n'est déjà plus l'exercice le plus récent), une cellule neuve sur
  l'exercice qui suit complète l'intitulé, même sans mot de fonction. Une
  personne nouvelle commence par le dernier exercice (§ 229.402).
- **R6** : « VP » ouvre une ligne d'intitulé et coupe un nom collé ; « Founder »
  coupe ; « Co- » coupe après une virgule ; « Chair », « Chief », « President »
  coupent après deux capitales.
- **R7** : l'appel de note se retire avec la virgule qui le suit ou le sépare.

## Les panels

- **Vus** : les gels de gouvernance déjà commités. Ils servent à voir une casse.
- **E** (neuf) : réponse du screener (États-Unis, 10 à 18 Md$), les 90 premiers
  titres absents de tout gel (`intitules-colles-panel-e.json`). Sa lecture
  « avant » est prise avant la retouche, sans être lue. Un premier tirage (rangs
  441 à 520 de `company_tickers.json`) n'a rien écrit : trop de sociétés
  étrangères sans circulaire ; aucune de ses grilles n'a été lue.

## Les critères

« Avant » = la chaîne de lecture en production (D172, D174, D175, D178, D179).

- **C0** contrôle : les titres du tableau ci-dessus montrent le défaut avant, plus
  après.
- **C2** : aucune ligne ni aucun montant perdu, ajouté ou changé.
- **C3** : aucun couple (nom, exercice) en double que la retouche aurait créé.
- **C4** : chaque nom servi après est écrit dans le tableau.
- **C5** : **chaque** nom changé, relu à la main.
- **Refus** : une seule personne qui disparaît, ou une seule ligne donnée à la
  mauvaise personne, sur n'importe quel panel : la règle fautive n'est pas
  appliquée.
- Les intitulés restants sur E sont nommés ; aucune règle n'est retouchée après
  lecture de E.

## Résultats (2026-12-14)

| | vus | E (neuf) |
|---|---|---|
| tableaux lus | 257 | 51 |
| lignes | 2 622 | 505 |
| noms servis, avant → après | 1 371 → 1 368 | 270 → 266 |
| montants ou lignes changés (C2) | 0 | 0 |
| (nom, exercice) créés en double (C3) | 0 | 0 |
| noms non écrits dans le tableau (C4) | 0 | 0 |

- **C0** passe sur tous les titres du tableau des causes.
- **C5** passe : chaque nom changé est relu dans sa grille ; aucune personne ne
  disparaît. Sur E : `CLH` (`Sustainability Solutions` → `Brian P. Weber`), `COO`,
  `CSGP` (`Founder` coupé), `DINO`, `ENSG`, `IVZ`.
- **Trouvé au passage** : `NTRS` portait la rémunération 2025 de Peter Cherecwich
  au nom de David Fox, et celle de Thomas South au nom de Jason Tyler
  (« CHERECWICHChief … Officer » passait pour une suite d'intitulé). Rendues à
  leurs dirigeants.
- **Restent**, non corrigés (aucune règle retouchée après lecture de E) : `EQT`
  (`J.E.B. BolenExec`, `Sarah FentonExec` : « Exec VP » n'est coupé qu'à « VP »),
  `AR` (`Michael N. Kennedy (Chief`…), `COO` (`Gerard H. Warner IIIPresident`),
  `AKAM` (`Dr. Leighton`, tel que publié).

