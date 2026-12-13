# Phase 0 de la dette D159 — créances et actions de fin d'exercice de BSX

**Protocole écrit et commité le 2026-12-13, avant toute lecture d'un autre
émetteur que BSX.** La sonde est `python -m scripts.measure_creances_actions` ;
ses critères ne bougent plus une fois la lecture faite. Même méthode que
`chaines-bulk.md` (D14-b-2), dont elle reprend les seuils.

## 1. Ce que BSX dépose (inventaire, archive du 2026-11-02)

| poste servi | ce qu'on lit | ce que BSX dépose |
|---|---|---|
| `accounts_receivable` | `AccountsReceivableNetCurrent` : jamais déposé | `AccountsNotesAndLoansReceivableNetCurrent`, 18 clôtures (2 926 M$ fin 2025) ; à côté, `AccountsReceivableGrossCurrent` 3 058 M$ et `AllowanceForDoubtfulAccountsReceivableCurrent` 132 M$, dont la différence vaut 2 926 M$ |
| `shares_outstanding_end` | `CommonStockSharesOutstanding` : 10 clôtures, arrêté à 2019 | `CommonStockSharesIssued`, 18 clôtures (1 746 290 165 fin 2025), et les actions propres sous trois tags successifs (263 289 848) |

`EntityCommonStockSharesOutstanding` (page de garde) n'est pas candidat : il est
daté d'un mois après la clôture, c'est une autre grandeur.

## 2. Les candidats

| id | poste | valeur candidate |
|---|---|---|
| A1 | créances | `AccountsNotesAndLoansReceivableNetCurrent`, sans condition |
| A2 | créances | le même, **seulement** quand il égale, à la même clôture et dans le même dépôt, créances brutes moins provision (`AccountsReceivableGrossCurrent` − `AllowanceForDoubtfulAccountsReceivableCurrent`) |
| B | actions | `CommonStockSharesIssued` − actions propres, les deux du même dépôt et de la même clôture ; actions propres : `TreasuryStockCommonShares`, sinon `TreasuryStockShares`, sinon `TreasuryStockNumberOfSharesHeld`. Sans actions propres déposées : pas de valeur, jamais zéro supposé |

## 3. Panel et lecture

Tous les membres de `companyfacts.zip` **sauf BSX** (qui motive la dette). Série
servie : `build_concept` avec les clôtures de `fiscal_year_ends`, la fonction
même de la route. Pour chaque candidat, les points viennent de rapports annuels,
à une clôture d'exercice, dépôt le plus récent portant toutes les jambes.
Exact : écart de moins de 0,5 dans l'unité déposée.

## 4. Critères, fixés avant la lecture

Pour A1 et B, ceux de `chaines-bulk.md` §5, dans l'ordre : `insufficient` (moins
de 30 couples ou de 10 émetteurs) ; `append` (exacts ≥ 95 % et gain invérifiable
≤ 50 %) ; `bridge` (stabilité ≥ 90 % sur 10 émetteurs au moins : servi seulement
chez un émetteur dont tous les exercices de recouvrement, un au moins, sont
exacts) ; sinon `reject`.

Pour A2, deux conditions :

- **I1** : là où `AccountsReceivableNetCurrent`, le brut et la provision sont
  tous trois déposés, le net égale brut moins provision dans **≥ 95 %** des
  couples (30 couples et 10 émetteurs au moins). C'est ce qui rend la condition
  de A2 équivalente au poste servi ;
- **I2** : là où A2 et `AccountsReceivableNetCurrent` coexistent, exacts
  **≥ 95 %** ; jugée seulement s'il y a 10 couples au moins, sinon dite non jugée.

I1 échouée, ou I2 jugée et échouée : A2 refusé, les créances de BSX restent
`null`. Le seuil de prolongement n'est jamais appliqué à A2 (aucun recouvrement
n'est requis : la preuve est dans le dépôt même).

Le total du passif de BSX relève de D33 (refusé sur mesure) : l'Altman Z peut
rester `null`, ce n'est pas un critère.
