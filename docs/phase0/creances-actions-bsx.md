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

## 5. Résultats

Lu le **2026-12-13** depuis le pilote local, sur `mesures/companyfacts.zip`
(membre BSX daté du 2026-11-02) : 20 609 membres, 15 919 émetteurs lus, 4 690
sans devise de présentation, 0 illisible. Mesure dans `creances-actions-bsx.json`
(au plus 400 couples non exacts par candidat).

| id | émetteurs avec la valeur | recouvrement (émetteurs / couples) | exacts | gain invérifiable | stabilité | verdict |
|---|---|---|---|---|---|---|
| A1 `AccountsNotesAndLoansReceivableNetCurrent` | 331 | 179 / 575 | **18,8 %** | 75,7 % | 57 % sur 21 | `reject` |
| B actions émises − actions propres | 3 585 | 2 952 / 20 300 | **75,8 %** | 72,5 % | **68 % sur 1 962** | `reject` |

| condition de A2 | recouvrement | exacts | seuil | tenue |
|---|---|---|---|---|
| I1 : net = brut − provision | 1 274 / 7 379 | **76,1 %** | 95 % | non |
| I2 : A2 = net | 14 / 52 | **55,8 %** | 95 % | non |

**A2 refusé, A1 et B refusés : rien n'est codé.** BSX garde ses créances à
`null` et ses actions de fin d'exercice arrêtées à 2019.

Le sens des écarts (relu sur le gel, hors critère) :

- **Créances.** Le tag de BSX n'est pas les créances clients chez les autres :
  Corpay dépose les deux, 3 969 M$ contre 2 146 M$ fin 2025, en tenant pourtant
  l'égalité brut moins provision (il dépose aussi des créances titrisées, cause
  probable, non relue dans le rapport). La preuve que l'on croyait lire dans le
  dépôt (3 058 − 132 = 2 926 M$) ne dit donc pas de quelles créances il s'agit.
- **Actions.** Trois causes mêlées, relues sur les déposants
  (exercice 2025, en millions) :

| titre | tag servi | actions émises | émises − propres | page de garde | qui a raison |
|---|---|---|---|---|---|
| Diodes | 45,9 | 45,9 | 35,9 | 45,9 | le tag servi |
| W. R. Berkley | 377,2 | 377,2 | −39,2 | 374,5 | le tag servi |
| **Boeing** | **1 012,3** | 1 012,3 | 784,7 | **785,3** | **la soustraction** |

  S'y ajoutent des arrondis (Caterpillar 2023 : 499,4 contre 499 377 269). La part
  de 75,8 % mesure donc un désaccord, pas la part d'erreurs de la soustraction :
  elle suffit à refuser B tel quel, elle n'innocente pas le tag servi.

**Défaut servi trouvé en relisant** : Boeing dépose ses actions ÉMISES sous
`CommonStockSharesOutstanding`, la même valeur de 2014 à 2025. Le MCP
`ticker_quality("BA")`, lu le 2026-12-13, sert une capitalisation 2025 de
219,8 Md$ (1 012 261 159 × 217,12 $) quand la page de garde en donne 170,5, et le
critère « pas d'émission d'actions » passe, quand la page de garde va de 750,1 à
785,3 M d'actions en un an. C'est la dette **D160**.

**Ce qui reste vrai pour BSX, et que la règle n'autorise pas à servir** : ses dix
exercices de recouvrement (2010 à 2019) sont exacts à l'action près. C'est le
pont de §4, refusé parce qu'un tiers des émetteurs dans ce cas décrochent
ensuite. Écrire maintenant une règle plus étroite qui laisserait passer BSX
serait ajuster le critère au résultat.

**Rouvrir seulement si** D160 établit que la page de garde départage (un témoin
que cette mesure n'a pas utilisé ; BSX : 1 483,0 M par soustraction, 1 483,9 M en
page de garde un mois après), ou si BSX dépose de nouveau `AccountsReceivableNetCurrent`
ou `CommonStockSharesOutstanding`.
