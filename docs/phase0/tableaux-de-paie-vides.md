# D203 : des tableaux de paie restent vides, PepsiCo d'abord

Causes, règles et critères écrits le 2026-12-16, **avant** la retouche et avant de lire
le panel neuf. Rejouer : `python -m scripts.measure_tableaux_vides`.

## Constat

`ticker_governance("PEP")` sert `executive_compensation.rows: []` (relu au MCP le
2026-12-16 vers 04:35 UTC). Les 27 circulaires de D203 ont été relues à la SEC avec la
chaîne de l'application : toutes rendent encore zéro ligne. Trois causes, sept titres :

| cause | titres |
|---|---|
| l'intéressement est publié en deux sous-totaux coiffés d'un « Total for … Payouts » : seul le premier sous-total était lu | `PEP` |
| la colonne de l'année ou celle du nom n'a pas d'intitulé, ou s'appelle « Fiscal » | `KEX`, `PBH`, `SRI`, `GPN` |
| le titre n'est pas reconnu : « Summary Executive Compensation Table », ou une phrase « The following summary compensation table sets forth … » | `RPAY`, `PATK` |

## Règles

Elles ne jouent qu'en **dernier**, quand toutes les lectures précédentes ne rendent
**aucune** ligne.

- **R1** : sous un même intitulé, des colonnes « Subtotal … » suivies d'un « Total for … »
  sont une seule colonne, celle du total publié. Rien n'est additionné.
- **R2** : une colonne sans intitulé (ou « Fiscal ») où la première ligne payée écrit son
  exercice est celle de l'année ; celle qui porte alors le premier texte est celle du nom.
- **R3** : les deux formes de titre ci-dessus désignent le tableau qui les suit.

Le contrôle de D191 reste entier : chaque ligne payée retombe sur son total publié, aucune
ligne payée ne manque. S'y ajoute : chaque nom a deux mots au moins et n'est pas un poste.

## Critères (fixés avant lecture)

Sans et avec les règles, sur les 27 titres, puis sur un **panel neuf** : les titres `[2::5]`
et `[3::5]` de la liste de D201 (aucun tableau de dirigeants trouvé), jamais lus.

- **C0** : les sept titres sont servis, chaque ligne payée sur son total.
- **C1** : aucun titre déjà servi ne change, ni dirigeants ni administrateurs.
- **C2** : chaque tableau gagné est relu contre sa grille : c'est le tableau de paie, chaque
  montant est sous son intitulé, chaque nom est une personne et porte sa paie.
- **C3** : le total du dirigeant principal est celui que l'émetteur balise dans
  `pay_vs_performance`, quand il le balise.
- **C4** : la lecture la plus lente ajoute moins de 3 s (plafond de 18 s de la route).
- **Refus** : un montant mal rangé, une paie donnée à un autre, ou un tableau qui n'est pas
  celui de la paie. Aucune règle n'est retouchée après lecture du panel neuf sans un panel
  de plus.

## Résultats (`scripts/measure_tableaux_vides.py`, 2026-12-16)

| | 28 titres vus | panel neuf |
|---|---|---|
| circulaires lues | 28 | 297 |
| dirigeants servis, avant → après | 1 → 7 | 78 → 79 |
| administrateurs servis | 22 → 22 | 104 → 104 |
| lignes payées hors de leur total | 0 | 0 |

- **C0 n'est tenu que pour six titres sur sept.** `GPN` était mal classé : sa circulaire
  n'écrit l'exercice dans aucune colonne, seulement dans la phrase qui précède le tableau.
  R2 ne l'invente pas, il reste vide. `PEP` 15 lignes, `KEX` 15, `PBH` 15, `SRI` 12,
  `RPAY` 15, `PATK` 12.
- **C1 tenu** : aucun titre déjà servi ne change, sur les 325 circulaires.
- **C2 tenu** : pour les 84 lignes des six titres et les 5 de `SBET`, tous les montants
  servis sont sur la ligne publiée du même exercice ; noms et intitulés relus à la main.
- **C3 tenu** chez les sept : le total balisé du dirigeant principal est retrouvé (`PEP`
  23 903 545 $, `KEX` 6 735 134 $, `PATK` 10 140 372 $).
- **C4 tenu** : sur les six circulaires les plus lentes, au plus 0,6 s de plus (`NMS`), dans
  le bruit d'une relecture à l'autre.
- **Une retouche avant le panel neuf** : « Total forAnnual » s'écrit sans espace chez `PEP`.
- **Limite** : le panel neuf ne gagne que `SBET`. Il montre surtout l'absence de casse.
- La chaîne refuse `CHE` à raison : « Vitas », une filiale, y serait servie comme une personne.

## Restent (D203-2)

- `CHE` : la colonne « Non-Qualified Deferred Compensation Earnings » n'est pas lue, et
  « Vitas President » passe pour un nom ; `GPN`, `MAGN` et `PURR` n'ont pas de colonne
  d'année ; `RLMD` écrit une date entière, « 12/31/2025 » ;
- `BW`, `CWT`, `NWL`, `GERN` : des lignes glissent de plusieurs cases sous leurs intitulés ;
- `EG` publie deux colonnes d'actions, `MARA` et `GTLB` des « Equity Awards », `NNE` des
  « RSUs » (voir D208) ;
- `ESE`, `GABC`, `PKG`, `UBSI`, `FBRT` empilent leurs exercices ; `BCAL` coupe son tableau
  en deux ;
- `LE`, `ARWR` et `ATNI` publient eux-mêmes un total qui ne tombe pas sur ses cases.
