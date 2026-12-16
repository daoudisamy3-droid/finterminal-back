# D203-2 : des tableaux de paie restent vides ou à trous, lignes glissées d'abord

Causes, règles et critères écrits le 2026-12-16, **avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_lignes_glissees`.

## Constat

Les 2 653 grilles de paie gelées, rejouées par la chaîne entière de l'application : 87 ne
rendent rien, 217 servent au moins une ligne qui ne retombe pas sur son total publié. La
dette parlait de 22 titres ; le défaut est dix fois plus large. Relu au MCP ce jour :
`CHDN` sert `salary: null` sur quinze lignes alors que le salaire est publié.

| cause | exemples |
|---|---|
| la ligne entière glisse de deux à six cases, exercice compris | `CWT`, `NWL`, `GERN`, `BW` |
| « BaseSalary » en un mot n'est pas reconnu | `CHDN`, `IT`, `DSP`, `KYNB` |
| « Years », « FiscalYear », « Years Ended … » ne sont pas la colonne de l'année | `DLTH`, `HQY`, `ROG`, `EXP` |
| « Non-Qualified Deferred Compensation Earnings » n'est pas reconnu | `BRBR`, `TFX`, `CMCO`, `CHE` |

## Règles

Une seule relecture, en **dernier** : quand rien n'est servi, ou quand une ligne servie ne
tombe pas sur son total.

- **R1** : chaque ligne payée est glissée d'un bloc pour que son exercice tombe sous
  « Year ». Le nom ne bouge pas, aucune case n'est prise d'une autre ligne.
- **R2** : les trois familles d'intitulés ci-dessus sont reconnues.
- **R3** : un montant écrit une case à gauche de son intitulé est lu par blocs (D175) quand
  la somme de la ligne est son total publié (`NWL`).
- **Garde** : tableau déjà servi, aucun montant et aucune ligne ne change, ce qui s'ajoute
  tombe sur son total (`_only_gains`). Tableau vide, il est servi entier ou pas du tout :
  chaque nom est une personne, chaque ligne payée est lue et tombe sur son total. Une ligne
  sur quatre au plus peut le **dépasser** quand huit autres prouvent les colonnes (règle de
  D211, erreur d'addition de l'émetteur : `BARK`, `PCVX`).

## Critères (fixés avant lecture)

Panel neuf : le tiers (`[::3]`) des titres gelés sans tableau de dirigeants et jamais relus,
et un neuvième (`[::9]`) des 5 000 premiers rangs de la SEC jamais lus du tout.

- **C0** : `CWT`, `NWL`, `CHDN`, `IT` sont servis, chaque ligne payée sur son total.
- **C1** : aucun montant ni aucune ligne déjà servis ne change ; administrateurs identiques.
- **C2** : chaque montant ajouté est écrit sur la ligne publiée du même exercice ; noms et
  intitulés relus à la main.
- **C3** : le total du dirigeant principal est celui balisé dans `pay_vs_performance`, quand
  il l'est.
- **C4** : moins de 3 s de plus sur les circulaires les plus lentes (plafond de 18 s).
- **Refus** : un montant sous un autre intitulé, une paie donnée à un autre, un tableau qui
  n'est pas celui de la paie. Aucune règle retouchée après lecture sans un panel de plus.

## Résultats (`scripts/measure_lignes_glissees.py`, 2026-12-16)

| | 24 titres vus | panel neuf |
|---|---|---|
| circulaires lues | 24 | 271 (156 titres n'en déposent pas) |
| dirigeants servis, avant → après | 9 → 21 | 112 → 113 |
| administrateurs servis | 24 → 24 | 150 → 150 |
| montants déjà servis qui changent | 0 | 0 |

Sur les 491 grilles gelées vides, hors de leur total ou à lignes vides, **44 titres
gagnent** : 28 tableaux vides sont servis
(`HQY`, `ROG`, `EXP`, `PCOR`, `INVH`), les autres retrouvent une colonne ou des exercices.

- **C0 tenu** : `CWT` 13 lignes, `NWL` 14, `CHDN` 15 avec leur salaire, `IT` 13 au lieu de 5.
- **C1 tenu** : ni montant, ni ligne, ni administrateur ne change.
- **C2 tenu** : sur les 44 titres, chaque montant ajouté est sur la ligne publiée du même
  exercice ; `HQY`, `FNWB`, `APPS`, `ROG` et `APOG` relus case par case.
- **C3** : 17 titres gagnés sur 18 retrouvent ce total. `CCOI` ne le retrouve ni avant ni
  après le lot (cause non cherchée) ; `KRMN` n'en balise aucun.
- **C4 tenu** : au plus 2,3 s de plus (`BE`), hors réseau, sur les sept plus lentes.
- `EOG`, `CRWD`, `TMDX`, `TTAN`, `ARDX`, `BSX`, `ADBE`, `PODD`, `NAVN`, `RS`, `MPWR` identiques.
- **Limite** : le panel neuf ne gagne que `APOG` (17 lignes, justes). Il montre surtout
  l'absence de casse ; la portée vient des grilles qui ont servi à écrire les règles.

## Restent

- **D203-3** : `HD`, `IBM`, `LMT`, `MAT`, `COLM`, `HVT`, `NGS` écrivent le nom et l'exercice
  dans la **même colonne** ; aucun dirigeant n'est servi (relu en direct à la SEC, `HD` au MCP).
- **D203-4** : 89 tableaux où tout ce qui est servi tombe juste **omettent des lignes payées**
  (`EL` 6, `NCLH` 10, `SPGI` 7, `PINS` 9, `APH` 9). Rien ne le dit : la relecture ne joue que
  sur un tableau vide ou faux. Le plus trompeur des trois.
- `GERN` : deux totaux publiés dépassent leurs cases (7 762 848 pour 7 206 598) ; refusé.
  `BW` : 60 $ d'écart chez l'émetteur (2024, Dziewisz), encore vide, refus non expliqué.
- `CHE` (« Vitas »), `GPN`, `MAGN`, `PURR`, `RLMD`, `EG`, `MARA`, `GTLB`, `NNE`, `ESE`, `GABC`,
  `PKG`, `UBSI`, `FBRT`, `BCAL`, `LE`, `ARWR`, `ATNI` : inchangés. `PRK` intitule sa colonne
  « Annual Incentive Compensation », ni prime ni intéressement au sens du règlement.
