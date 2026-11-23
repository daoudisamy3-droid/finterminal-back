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

À remplir après la lecture.
