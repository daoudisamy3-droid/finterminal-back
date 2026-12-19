# D203-28 : l'exercice écrit « Fiscal Year 2025 » ou « FY25 » (Mirion)

Constat, règle et critères écrits le 2026-12-19, **avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_exercice_en_lettres`.

## Constat

La ligne demandait `ABVC`, `PGY` et `FORM` d'abord, causes inconnues. Circulaires relues à la SEC :

| Titre | Cause |
|---|---|
| `FORM` | déjà juste : 7 lignes de dirigeants, 7 administrateurs, aucun écart |
| `ABVC` | l'émetteur imprime « - » pour total 2025 sous un salaire de 200 000 $ (Tsung-Shann et Eugene Jiang). Rien à lire ; `rows_not_read: 4` le dit |
| `PGY` | aucun tableau : la circulaire renvoie au 10-K/A du 30 avril 2026. Recherche plein texte 2025 et 2026 : une seule autre (`LOGC`, 2025) sur 109 circulaires lues |
| `MIR` | tableau propre, cinq dirigeants, **rien de servi et rien ne le dit** : la colonne s'appelle « Period » et chaque case « Fiscal Year 2025 » |

`BBLG` (4 lignes), `BTLN` (7) et `WVVI` (5) sont justes aussi sur leur dernière circulaire.

Formes de l'exercice dans les tableaux de paie qui ne portent aucune année nue, 1 835 pages sur disque et les grilles
gelées : « FY 2025 » ou « Fiscal Year 2025 » (`MIR`, `HTB`, `CZWI`), « FY25 » (`AGYS`, `CHWY`), une date de clôture (`RLMD`, `TULP`,
`PBFS`…), « 2025-26 » (un dépôt).

## Règle

- **R1** : « FY 2025 », « FY25 » et « Fiscal Year 2025 », seuls dans leur case, sont l'exercice 2025 ; « Period »
  au-dessus est la colonne de l'exercice. Seulement dans un tableau de salaires où **aucune** ligne payée ne porte d'année
  nue. La grille est convertie avant toutes les lectures : chacune garde ses preuves, et le compte des lignes non lues voit
  le même tableau.
- Une **date de clôture** n'est pas convertie : « 1/31/2026 » est l'exercice 2025 chez un distributeur, et `PBFS` publie
  deux clôtures différentes.

## Première passe : R1 refusée telle qu'écrite

Le premier panel (376 circulaires) ne perd aucun montant, mais deux des neuf sociétés gagnées l'étaient mal :

- `HTB`, circulaire de 2023 : « Former Chairman of the » puis « Company and the Bank(1) », deux lignes du même poste. La
  seconde sortait comme une personne, avec la paie 2022 et 2021 de Stonestreet.
- `MIR`, circulaire de 2023 : « Partial Fiscal Year 2021 » et « Fiscal Year 2021 », avant et après son rachat. Deux lignes
  2021 par personne, sans rien pour les distinguer.

D'où deux corrections : R1 ne convertit rien quand le tableau porte une année partielle ; **R2**, un poste coupé après
« the » continue sur la ligne suivante, comme déjà après « of », « and » ou une virgule (D187, D197). R2 vaut pour tous les
tableaux. Le premier panel ne compte plus pour juger : un second, circulaires de 2018 à 2021, d'autres sociétés, est lu après.

## Critères (fixés avant lecture)

- **C0** : `MIR` sert ses cinq dirigeants, 13 lignes, montants et totaux tels qu'imprimés, aucune non lue. Une
  ligne est mal additionnée par l'émetteur (Schopfer 2024 : 2 122 457 imprimé, 2 372 457 en sommant).
- **C1** : grilles gelées de dirigeants et pages sur disque : aucun montant déjà servi ne change, aucune ligne ne disparaît.
- **C2** : panel neuf, circulaires de 2022 à 2026 trouvées par leur écriture de l'exercice, aucune déjà sur disque. Même
  exigence. Chaque société gagnée est relue contre son tableau : personne, colonne, exercice.
- **C3** : `rows_not_read` ne change que sur un tableau de cette forme.
- **Refus** : un seul montant servi faux, sous un autre nom ou un autre exercice. Aucune règle retouchée après lecture sans
  un panel de plus.

## Résultat (règles finales, « avant » = les deux règles retirées)

| Lot | Lues | Rejouées | Gagnées | Perdu ou changé |
|---|---|---|---|---|
| grilles gelées | 2 836 | 8 | 4 (`CZWI`, `HTB`, `CHWY`, `AGYS`) | rien |
| pages sur disque | 1 835 | 61 | 9 (`MIR`, les trois derniers ci-dessus, cinq dépôts plus anciens) | rien |
| premier panel, 2022-2026 | 376 | 17 | 8 (`RGLD`, `VSTO`, `AGYS`, `LOGI`, `CZWI`, `HTBI`, `CHWY`, `STRZ`) | rien |
| second panel, 2018-2021 | 203 | 10 | 1 (FGL Holdings) | 9 lignes complétées, voir plus bas |

« Rejouée » : la circulaire porte l'une des formes visées ; les autres ne peuvent pas changer. Les lots se recoupent.

- **C0 tenu** : `MIR`, 13 lignes, cinq dirigeants, aucune non lue, montants tels qu'imprimés. Schopfer 2024 reste hors de
  son total de 250 000 $, comme dans le document.
- **C1 tenu**. **C2 tenu** : toutes les lignes gagnées des trois lots de pages ont été comparées au tableau imprimé
  (personne, exercice, montants), aucun écart. **C3 tenu** : `rows_not_read` ne bouge que chez les sociétés gagnées, de
  `null` à 0.
- **FGL Holdings** : neuf lignes étaient servies **sans salaire** (`null`). Elles le retrouvent (Littlefield 2017 :
  800 000 $). Le script les range dans `lost_or_changed` parce qu'il compare des lignes entières ; aucun montant servi ne
  change ni ne disparaît. Seize lignes, toutes sur leur total.

L'application ne sert que la dernière circulaire : le gain s'y voit chez `MIR`, `CHWY`, `AGYS`, `HTB`, `CZWI` et `STRZ`.
`RGLD`, `VSTO` et `LOGI` ne gagnent que sur leur circulaire de 2022.

## Limites

- **Le second panel, le seul qui juge les règles finales, ne montre qu'un cas.** La forme est rare avant 2022. Les deux
  corrections ont en outre été relues sur le premier panel, qui les a inspirées : ce n'est pas une preuve neuve.
- Un tableau qui porte une année partielle n'est pas converti (`MIR`, circulaire de 2023) : il reste vide.
- `STRZ` : seul le tableau de l'ancienne société est lu, pas celui de l'exercice de transition « TF25 ».
- Encore vides : `FOCL`, `PBFS`, `TVRD`, 0001133228-23-004069 et 0001558370-25-004969.

## Décision

Livré, cache `v114`. Le reste de la ligne (`PW`, `FKWL`, `PBFS`, `AIRT`, `POCI`, `NCRA`, `DYNR`) : **D203-29**.
