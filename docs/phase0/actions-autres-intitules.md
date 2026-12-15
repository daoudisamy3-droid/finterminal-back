# D198 : les actions reçues manquent quand la colonne ne s'appelle pas « Stock Awards »

Causes, règles et critères écrits le 2026-12-15, **avant** la retouche et avant de
lire le panel neuf. L'inventaire des intitulés, lui, vient des tableaux gelés.
Rejouer : `python -m scripts.measure_actions_autres_intitules`.

## Constat

edgartools ne reconnaît une colonne d'actions que par « stock award ».
`ticker_governance("APLE")` sert `stock_awards: null` sur ses 15 lignes de dirigeants
et ses 7 administrateurs, alors que le total publié les comprend (écart de
3 800 578 $ pour son directeur général en 2025).

L'inventaire des tableaux gelés sans aucune action servie et dont le total dépasse la
somme des parts montre que « Share Awards » n'est pas seul :

| intitulé | exemples |
|---|---|
| « Share Awards », « Restricted Share Awards », « LTIP Share Awards » | `APLE`, `AGO`, `WTW`, `IVZ`, `THO`, `EPR`, `SPNT`, `CSR`, `EG`, `PHM`, `ACGL` |
| « Share-Based Awards » (Canada, avec « Option-Based Awards ») | `SSRM`, `LAC`, `UUUU` |
| « RSU Awards », « DSU Awards », « Stock Unit Awards » | `SAM`, `PTON`, `NMIH`, `BF-B`, `FBIZ`, `PZZA` |
| « Stock/RSU Awards », « Stock/Unit Awards », « Share/Unit Awards » | `MFA`, `CBRL`, `ORRF`, `WING`, `PEB` |

## Règles

- **R1** : un en-tête ENTIER de cette liste est une colonne d'actions ; « Option-Based
  Awards », une colonne d'options. « Share Awards (#) », un nombre, ne l'est pas.
- **R2** : la règle ne joue que si le tableau n'a pas déjà une colonne reconnue pour
  ce champ, et si un seul intitulé de la liste y figure. Deux colonnes d'actions
  (`FTAI` : « Share Awards » et « RSU Awards ») : rien n'est lu, plutôt qu'un morceau
  servi comme le tout.

**Resserrées après lecture des tableaux gelés, avant celle du panel neuf** (la
première version y tombait sous le refus ci-dessous, deux fois) :

- **R2 bis** : la règle ne joue pas non plus quand une autre colonne d'attribution
  reste non lue. `FOXF` publie « RSU Award », « PSU Award » et « Revenue Growth
  Outperformance Award » : les seules RSU (2 700 001 $) passaient pour toutes les
  actions (5 400 002 $).
- **R3** : une colonne sous-titrée « # » compte des actions. `GDRZF` servait 36 000
  actions comme 36 000 $ (43 920 $ publiés).
- **C3 réécrit** : tel qu'écrit ci-dessous, il était faux. Une fois les actions lues,
  la ligne retombe sur son total, et les contrôles déjà en place (D175, D178)
  rendent alors d'autres montants du même tableau. C3 devient : aucun montant non
  vide ne change, sur aucune ligne ; tout autre champ rempli est nommé et sa ligne
  retombe sur son total.

## Critères

Comparaison sans et avec les règles, ligne à ligne, sur tous les tableaux gelés, puis
sur un panel neuf (rangs SEC 4001 à 4400, absents de tout gel).

- **C1** : une ligne qui tombait sur son total y tombe toujours, aucun montant non
  vide n'y change.
- **C2** : aucun tableau ne perd de ligne ni de ligne qui tombe sur son total.
- **C3** : seuls les champs actions et options gagnent un montant ; aucun autre champ
  ne bouge.
- **C5** : tout montant neuf sur une ligne qui ne tombe pas sur son total est nommé et
  relu contre sa grille.
- **C6, C7** : aucun tableau neuf partiel, aucun doublon (nom, exercice) nouveau.
- **Refus** : un montant neuf qui n'est pas celui de la colonne publiée. Aucune règle
  n'est retouchée après lecture du panel neuf.

## Résultats (`scripts/measure_actions_autres_intitules.py`)

| | gelés | panel neuf (rangs 4001 à 4400) |
|---|---|---|
| tableaux | 3 608 | 293 |
| tableaux changés | 51 | 3 (`DGXX` deux fois, `CYPH`) |
| lignes qui tombent sur leur total | 30 035 → 30 497 | 1 792 → 1 811 |

- **C1, C2, C6, C7 passent** sur les deux ; **C3** réécrit aussi : aucune valeur
  changée, et seul `SKT` gagne d'autres champs (14 lignes, toutes à leur total).
- **C5** : 9 lignes sur les gels, aucune sur le panel neuf. `BLZE` (Cessna 2025) et
  `BDN` (2023, deux lignes) : le montant est celui de la case publiée, et les parts
  publiées ne font pas leur propre total. `CSR` (6 lignes) : la prime « STIP Incentive Cash
  Compensation » n'est pas lue.
- Trois tableaux vides sont servis en entier : `WCN` (13 lignes), `RLJ` (17), `NXT` (14).
- Le panel neuf porte trois cas réels : la règle gagne 19 lignes, toutes justes.

## Hors périmètre

- « Stock » et « Awards » sur deux lignes d'en-tête (`ZBRA`, vérifié en production le
  2026-12-15 : 10 administrateurs sans actions) et « Equity Awards » (`USNA`, `AHRT`),
  qui peut mêler actions et options : D199.
- `ENTX` publie en milliers et la paie est servie en dollars (total 1 482) : D200.
