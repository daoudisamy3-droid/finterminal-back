# Phase 0 de la dette D14-b-1 — les arrêts de queue se chaînent-ils dans le rapport annuel ?

**Protocole écrit et commité le 2026-11-23, avant toute lecture d'instance.** La
sonde est `python -m scripts.measure_instances_trous` ; ses critères sont fixés
ici et ne bougent plus une fois la lecture faite.

## 1. La question

D14-b-0 (`docs/phase0/trous-de-queue.md`) a compté **35 arrêts de queue sur 18
titres** : une série servie au moins trois exercices, puis muette sur au moins
les deux derniers. Les companyfacts ne portent que les taxonomies standard ; un
arrêt peut donc être (a) un poste passé sous un tag maison, comme le dividende
de RS (`dividende-rs.md` §7), (b) un poste passé sous un autre tag standard que
la chaîne du concept ne porte pas, ou (c) un poste qui n'existe plus. **D14-b-1
lit le rapport annuel lui-même** et dit, arrêt par arrêt, si un tag y prolonge
la série servie, et lequel.

## 2. Ce que la sonde lit

Pour chacun des 35 arrêts (liste : `trous-de-queue.json`, clé `stops`), avec
`Y` = dernier exercice servi et `L` = dernier exercice de l'entité :

1. **La série servie**, recalculée sur les companyfacts du jour par
   `xbrl_facts.extract_fundamentals` (la fonction de la route) : valeur et date
   de fin par exercice. Si `Y` a bougé depuis D14-b-0 (un dépôt neuf), l'arrêt
   est mesuré avec le `Y` du jour et l'écart est nommé.
2. **L'instance A** : le premier rapport annuel original (`10-K`, `10-KT`,
   `20-F`, `40-F` ; jamais un `/A`) dont la date de période
   (`reportDate` de `submissions`) est postérieure à la fin servie de `Y`. Il
   porte `Y` en comparatif et l'exercice qui suit.
3. **L'instance B** : le dernier rapport annuel original déposé. Si A = B, une
   seule lecture.

L'instance est le fichier XBRL du dépôt (`*_htm.xml` extrait d'un inline XBRL,
sinon le `.xml` qui n'est ni `_cal`, `_def`, `_lab`, `_pre`, ni
`FilingSummary`). Un dépôt sans instance sort `not_read`, nommé — jamais
`no_candidate`.

**Faits retenus**, la même règle que `series_for_tag` : **sans dimension**
(contexte sans `segment` ni `scenario`), période du concept (durée de 350 à 400
jours, ou instantané), unité du concept (`iso4217:<devise de l'entité>` pour un
montant, `shares` pour un nombre d'actions). L'exercice d'un fait est l'année
de sa date de fin, comme dans l'application. Tous les préfixes comptent : un tag
maison (préfixe propre à l'émetteur) et un tag standard (`us-gaap`,
`ifrs-full`, `dei`, `srt`) sont tous deux candidats, et classés `custom` ou
`standard_off_chain`. Un tag qui porte deux valeurs différentes pour un même
exercice dans la même instance est écarté et nommé (`inconsistent`).

## 3. Ce qui est figé

Le fichier complet d'une instance pèse jusqu'à plusieurs Mo : le figé
(`docs/phase0/instances-trous-brut.json`) ne porte, par arrêt, que la série
servie, l'identité de A et de B (numéro de dépôt, formulaire, date de période,
nom du fichier), et **les tags de A dont une valeur tombe à 5 % ou moins d'une
valeur servie du même exercice**, avec toutes leurs valeurs dans A et dans B.
La mesure se rejoue donc sur le figé à toute tolérance ≤ 5 % ; au-delà, il faut
relire.

## 4. Les critères, fixés avant la lecture

- **Chaînage (K2 de `dividende-rs.md` §4)** : un tag de A se chaîne si, sur
  chaque exercice où A et la série servie ont tous deux une valeur, l'écart
  relatif est **≤ 0,5 %**, avec **au moins un** exercice commun, **et** s'il
  porte une valeur sur un exercice postérieur à `Y` — sinon il ne prolonge rien.
  Les tags de la chaîne du concept sont exclus : ce sont eux qui se sont tus.
- **Accord** : plusieurs tags qui se chaînent et dont les valeurs du premier
  exercice après `Y` sont à 0,5 % l'une de l'autre comptent comme un seul
  prolongement (un sous-total égal au total, par exemple). Sinon : `ambiguous`.
- **Tenue dans B** : un tag chaîné dans A et présent dans B sur l'exercice de B
  est `through` ; absent de B, `lost` (le poste a encore changé de tag depuis).

Classe par arrêt, exclusive :

| classe | condition |
|---|---|
| `chained_through` | un prolongement unique dans A, présent dans B |
| `chained_lost` | un prolongement unique dans A, absent de B |
| `ambiguous` | plusieurs prolongements qui divergent |
| `no_candidate` | aucun tag de A ne se chaîne |
| `not_read` | A introuvable ou sans instance |

**Témoin, fixé d'avance** : l'arrêt RS `dividends_paid` doit sortir
`chained_through` par `rs:PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents`
(lu au §7 de `dividende-rs.md`, écart nul sur 2013-2014). S'il ne sort pas
ainsi, la sonde est fausse : **aucune conclusion n'est tirée**, on la corrige.

Verdict, exclusif :

| verdict | condition | suite |
|---|---|---|
| `none_chain` | aucun arrêt chaîné hors du témoin RS | D14-b se clôt sans code ; la limite est nommée (seul RS, un tag maison n'est jamais servi) |
| `chain_found` | au moins un arrêt chaîné hors du témoin | D14-b-2 code la lecture de ces arrêts **seuls**, liste figée ici ; un tag `standard_off_chain` se discute en ajout à la chaîne, un `custom` exige la lecture de l'instance |

Un `dividends_paid` n'est jamais prolongé par un dividende DÉCLARÉ : le tag
chaîné doit être un flux de trésorerie, comme au §4 de `dividende-rs.md`. Ce
contrôle se fait à la lecture du résultat, tag par tag, et il est écrit.

La sonde sort en **3 sans rien écrire** si `SEC_EDGAR_USER_AGENT` manque, si
une lecture échoue sur le réseau après cinq essais, ou si la SEC répond autre
chose que 200 sur un fichier qu'elle a elle-même listé.

## 5. Lancer

```
.venv/Scripts/python -m scripts.measure_instances_trous --fetch
```

fige `docs/phase0/instances-trous-brut.json` et écrit
`docs/phase0/instances-trous.json`. Sans `--fetch`, la mesure se rejoue sur le
figé.

## 6. Résultats

Lu le **2026-11-23 vers 02:10 UTC** depuis le pilote local (`--fetch`, figé
dans `instances-trous-brut.json`, mesure dans `instances-trous.json`) : 18
titres, 47 rapports annuels lus, aucun arrêt `not_read`. Le DNS du poste est tombé une
fois, absorbé par les essais.

**Un défaut de lecture corrigé avant de conclure, pas un critère.** Le premier
lancer prenait « le premier `.xml` qui n'est ni `_cal` ni `_def`… » : sur le
10-K 2010 de GE, c'était `defnref.xml`, une page de définitions sans un fait,
et l'arrêt GE `share_issuance_proceeds` sortait `no_candidate` sans avoir rien
lu. L'instance est désormais le `_htm.xml`, sinon le `.xml` qui porte le nom
du `.xsd` (`pick_instance`, test sur l'index réel de GE) ; une instance sans
contexte sort `not_read`. Relu : les 47 fichiers sont des instances, et les
classes n'ont pas bougé (GE `share_issuance_proceeds` reste `no_candidate`,
lu cette fois : GE n'a émis qu'en 2008, 12,0 Md$, et 0 en 2007 et 2009).

**Témoin tenu** : RS `dividends_paid` sort `chained_through` par
`rs:PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents`, écart nul
sur 2013 et 2014, présent dans le 10-K 2025 (254,7 M$).

**Verdict : `chain_found`** (règle du §4).

| classe | arrêts |
|---|---|
| `chained_through` | 8 (dont le témoin) |
| `chained_lost` | 4 |
| `ambiguous` | 1 |
| `no_candidate` | 22 |
| `not_read` | 0 |

**Lu tag par tag** — le §4 le prévoyait pour le dividende ; il a fallu le
faire partout, parce que **quatre chaînages sont des coïncidences** :

| arrêt | tag de A | écart sur l'exercice commun | lecture |
|---|---|---|---|
| EOG `shares_outstanding_end` | `us-gaap:CommonStockSharesIssued` | 0,12 % | actions ÉMISES, pas en circulation (l'écart est l'autocontrôle) |
| RIO `debt_current` | `ifrs-full:NotionalAmount` | 0,29 % | montant notionnel de dérivés, pas une dette |
| GE `accounts_receivable` | `ge:PropertyPlantAndEquipmentAndOperatingLeaseRightOfUse…` | 0,05 % | des immobilisations ; le vrai prolongement est à côté |
| EQNR `ppe_net` | `ifrs-full:NoncurrentLiabilities` | 0,12 % | des dettes ; c'est lui seul qui rend l'arrêt `ambiguous` |

**Chaque prolongement vrai est EXACT, chaque coïncidence ne l'est pas** :
les dix tags retenus ci-dessous ont un écart de 0 sur tous leurs exercices
communs, les quatre coïncidences 0,05 à 0,29 %. Le critère de 0,5 % sur un
seul exercice laisse donc passer des postes sans rapport — observé, pas
corrigé ici (le critère était fixé) : **une règle d'égalité exacte se
fixerait en D14-b-2 et s'éprouverait sur un panel neuf**.

Restent **dix arrêts prolongés sur huit titres**, hors témoin :

| arrêt | tag | origine | dans le dernier rapport |
|---|---|---|---|
| BHP `interest_expense` (2018) | `ifrs-full:InterestExpenseOnBankLoansAndOverdrafts` | standard, 2 exercices à 0 | oui (2026 : 1,40 Md$) |
| EQNR `assets_current` (2023) | `ifrs-full:CurrentAssetsOtherThanAssetsOrDisposalGroupsClassifiedAsHeldForSale…` | standard | oui |
| EQNR `liabilities_current` (2023) | `ifrs-full:CurrentLiabilitiesOtherThanLiabilitiesIncludedInDisposalGroups…` | standard | oui |
| EQNR `ppe_net` (2023) | `ifrs-full:PropertyPlantAndEquipmentIncludingRightofuseAssets` | standard | oui |
| NVO `ppe_net` (2023) | idem | standard | oui |
| SAP `ppe_net` (2022) | idem | standard | oui |
| GE `accounts_receivable` (2020) | `us-gaap:ReceivablesNetCurrent` | standard | oui |
| TMDX `long_term_debt` (2022) | `us-gaap:OtherLongTermDebtNoncurrent` | standard | oui (2025 : 49,6 M$) |
| MPWR `share_issuance_proceeds` (2013) | `us-gaap:ProceedsFromStockOptionsExercised` | standard, 2 exercices à 0 | non |
| RS `debt_current` (2018) | `rs:LongTermDebtCurrentAndShortTermDebt` | **maison** | non |

**Ce que la lecture établit.** Le tag maison, la cause de D14, est **rare** :
hors du témoin, un seul (RS `debt_current`), et il a encore changé depuis. Le
gros des arrêts prolongés (huit sur dix) passe par un **autre tag standard**,
que les companyfacts servent déjà : ce n'est pas une lecture d'instance qu'il
faut, c'est **une chaîne plus longue**. Mais aucun de ces tags n'est le même
poste au mot près : `…IncludingRightofuseAssets` ajoute les droits
d'utilisation, `ReceivablesNetCurrent` toutes les créances et pas les seules
créances clients, `…OtherThan…HeldForSale` est un sous-total,
`…OnBankLoansAndOverdrafts` une partie des intérêts. Chez ces émetteurs, à
l'exercice de bascule, ils valent exactement le poste servi ; chez un autre,
ils peuvent diverger. **Ajouter un tag à une chaîne se mesure sur tout le
bulk** (conflits inter-tags, méthode de `docs/phase0/xbrl-ifrs-concepts.md`),
pas sur un cas.

Les 22 `no_candidate` n'ont aucun tag de l'instance, standard ou maison, à
0,5 % de la valeur servie : le poste a quitté le rapport (le goodwill
d'Apple n'a plus de ligne propre après 2017, aucun fait voisin) ou il a été
redéfini au point de ne plus se chaîner. La sonde ne tranche pas entre les
deux, et `null` reste servi dans les deux cas.

**Recoupé au MCP** (`ticker_fundamentals_long("TMDX")`, 2026-11-23 vers 02:15
UTC) : `long_term_debt` 2018-2022, **5 valeurs sur 5 identiques** à la série
servie figée, `tag_used` `LongTermDebtNoncurrent` ; 2023-2025 absents, l'arrêt
est bien servi.

**Ce que ça décide** (règle du §4, `chain_found`) : D14-b-2 porte sur ces dix
arrêts seuls. Pour les huit `standard_off_chain` tenus dans le dernier
rapport, c'est un **ajout aux chaînes**, tag par tag, mesuré d'abord sur le
bulk ; le RS `dividends_paid` (tag maison vivant) et le RS `debt_current`
(tag maison perdu) ne justifient pas à eux seuls un lecteur d'instances :
leur limite reste nommée.
