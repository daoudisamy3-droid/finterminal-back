# D182 — une case vide ne recopie plus le montant d'à côté

Sonde : `python -m scripts.measure_cases_voisines --fetch` (lit la SEC, fige
`cases-voisines-brut.json`), puis sans option (relit tous les gels).

## 1. La cause, lue sur la grille gelée de `KR` avant d'écrire les critères

Quand la case d'une colonne est vide, edgartools lit la case suivante
(`_get_dollar_from_row`). Chez `KR` les colonnes se touchent : la case suivante
est celle de la colonne d'à côté. La prime vide reprend les actions, la retraite
vide reprend les autres avantages.

## 2. Règle candidate R, écrite avant toute lecture sous R

Une case vide ne lit pas la case suivante quand celle-ci est sous l'en-tête
d'une **autre** colonne. La valeur est alors absente ; la lecture par blocs de
D175, contrôlée par la somme, garde la main.

## 3. Panel

- **Panel vu** : toutes les grilles déjà gelées dans `docs/phase0/` (dirigeants
  et administrateurs). `KR` est le contrôle et ne juge pas.
- **Panel neuf** : les sociétés de rang 441 à 600 de `company_tickers.json`
  (SEC), hors celles du panel vu. Ses grilles n'ont pas été lues à l'écriture.

## 4. Critères

- **C0** (contrôle) : sans R, `KR` a des lignes à prime égale aux actions ; avec
  R, plus aucune.
- **C1** : aucune valeur ne devient un AUTRE nombre ; aucune ligne perdue ni
  ajoutée.
- **C2** (ce qui est retiré était recopié) : toute valeur passée à `null` égale
  celle d'une autre colonne de la même ligne. Zéro exception.
- **C3** (rien de juste perdu) : toute ligne dont la somme des composantes
  tombait sur le total publié y tombe encore.

Écart, avant toute lecture du panel neuf sous R : la tranche annoncée était
441 à 520 ; la première collecte n'a rien écrit (la garde de la sonde comptait
les émetteurs étrangers, sans circulaire, comme illisibles). La tranche est
élargie à 600 et la garde ne compte plus que les erreurs.

## 5. Résultat (2026-12-14)

| | vu | neuf |
|---|---|---|
| grilles lues (dirigeants et administrateurs) | 608 | 3 |
| lignes | 5 334 | 22 |
| lignes dont la somme tombe sur le total, avant / après | 4 734 / 4 757 | 17 / 17 |
| valeurs retirées | 41 | 0 |
| valeurs changées en un autre nombre | 0 | 0 |

- **C0 tenu** : 4 lignes de `KR` à prime égale aux actions sans R, 0 avec R.
- **C1 tenu** : aucune valeur changée, aucune ligne perdue ni ajoutée.
- **C2 tenu** : les 41 valeurs retirées recopiaient une autre colonne de la même
  ligne. La sonde oubliait d'abord la colonne « année » dans ce contrôle
  (12 retraits de `BRK-B` signalés à tort) ; corrigée après lecture, le critère
  écrit (« une autre colonne ») ne change pas.
- **C3 tenu** : aucune ligne juste ne cesse de l'être ; 23 lignes le deviennent.

Sociétés touchées : `KR` (prime, retraite, options, intéressement), `BRK-B`
(**le salaire servi était l'année**, « 2025 $ », constaté aussi au MCP en
production), `EWBC` et `IP` (administrateurs).

**Limite** : le panel neuf ne juge presque rien. Sur 56 sociétés de rang 441 à
600, 8 déposent une circulaire et 3 grilles en sortent (les autres sont des
émetteurs étrangers). Le jury réel est le panel vu, jamais lu sous R avant que
les critères soient écrits.

**Non corrigé (D186)** : chez `BRK-B` l'en-tête est sur deux lignes décalées et
le salaire publié (100 000 $ pour le directeur général) est servi en prime.
