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
