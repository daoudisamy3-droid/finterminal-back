# Vérification prod — le solde de liquidités servi (PR #86)

**Date de la sonde** : 2026-09-13.
**Commit vérifié** : `115ec6f` — *fix(portfolio): le solde de liquidités est
servi, et les retraits sortent des poches (#86)*.
**Sonde** : `GET /portfolio/summary` via le connecteur MCP FinTerminal, HTTP
200. Lecture seule, aucune écriture.

**Verdict : conforme aux attendus de la PR, aux décimales servies.**

---

## 1. La forme a bougé

| champ | avant (#85) | mesuré | attendu |
|---|---|---|---|
| `shape_version` | `v9` | **`v10`** | `v10` ✅ |

Le bump est arrivé en production. Rappel de ce qu'il ne fait pas : il n'entre
dans **aucune clé de cache** (`portfolio_service.py:79-83`), le payload est
reconstruit à chaque appel, et le bump est **documentaire** — il existe pour que
deux payloads de formes différentes ne portent pas le même numéro.

## 2. Le solde est servi

| champ | mesuré | attendu |
|---|---|---|
| `cash_eur` | **130.00981930218367** | 130.00981930218367 ✅ |
| `cash_unavailable_reason` | **`null`** | `null` ✅ |

C'est le changement de contrat du v10 : le champ passait de **toujours `null`**
à une valeur. Il porte désormais un nombre, et sa raison est `null` — les deux
ensemble, comme le contrat l'a toujours prévu.

## 3. Les poches

| champ | mesuré | attendu |
|---|---|---|
| `pockets_native.EUR` | **130.0000007787** | 130.0000007787 ✅ |
| `pockets_native.USD` | **0.011390398400024537** | 0.011390398400024537 ✅ |

**La poche EUR est au chiffre rond**, comme mesuré hors code avant l'écriture
des tests — la signature du rapprochement ligne à ligne avec le relevé.

**La poche USD vaut onze millièmes de dollar, et elle est SERVIE.** C'est le
point de doctrine de la PR : un zéro mesuré n'est pas une absence. Le payload ne
rend ni `null` ni `0`, il rend la mesure. Le centime vient de l'arrondi du
produit des quatre ventes fractionnaires par le courtier, attribué ligne par
ligne dans `docs/cash-served.md` §4.

## 4. Les retraits sont consommés

| champ | mesuré | attendu |
|---|---|---|
| `withdrawals_eur` | **270.23788907393134** | 270.23788907393134 ✅ |
| `withdrawals_count` | **8** | 8 ✅ |

Les deux champs sont **nouveaux** dans le payload. Leur présence prouve que la
branche `WITHDRAWAL` de `compute_cash` tourne en production : avant la PR, les
huit retraits étaient enregistrés et **inertes**, et retirer les lignes de
l'entrée ne changeait rien à la sortie.

## 5. Le change employé

| champ | mesuré | attendu |
|---|---|---|
| `spot_usd_to_eur` | **0.8620000055168001** | 0.8620000055168001 ✅ |

Et il est bien **le même que celui du payload**, pas un second appel :

```
fx_rate_eurusd   = 1.1600928
1 / 1.1600928    = 0.86200000551…      = spot_usd_to_eur  ✅
fx_source        = "yfinance"
fx_as_of         = "2026-09-11T21:29:58+00:00"
```

`fx_as_of` date du **2026-09-11**, soit la dernière séance close : la sonde est
passée un week-end, et les prix des lignes portent le même horodatage
(`market_state: "CLOSED"`, `price_priced_at` du 11/09). C'est la doctrine « data
age always visible » qui fonctionne — le taux n'est pas périmé en silence, il
est **daté**.

## 6. Contrôles additionnels, non demandés mais faits

### 6.1 L'arithmétique du solde se refait à la main

```
130.0000007787 + 0.011390398400024537 × 0.8620000055168001
= 130.0000007787 + 0.0098185234…
= 130.0098193021…                     = cash_eur  ✅
```

### 6.2 Les deux nombres EUR, et l'écart annoncé

| champ | mesuré |
|---|---|
| `cash_eur` (un SOLDE, poche non-EUR au spot) | 130.00981930218367 |
| `computed_eur` (un FLUX, chaque mouvement au taux de son jour) | 131.40814838826654 |
| **écart** | **1.39832908608287** → **1,40 €** |

L'écart annoncé par la PR est retrouvé : **1,40 € de dérive de change
réalisée** sur les mouvements en dollars — entrés à un taux, sortis à un autre.
La poche USD étant vide, c'est tout ce qu'il en reste.

`computed_eur` vaut ici **131.40814838826654** contre **131.408148388267**
mesuré hors code avant le merge : identiques à la précision d'affichage près.

### 6.3 La clé supprimée est bien absente

`cash_diagnostics` ne porte **plus** `unrepresentable_movements`. La suppression
de `UNREPRESENTABLE_MOVEMENTS` — supprimé et non vidé — a atteint la
production. Le front le lisait en `?? []`, donc l'absence ne casse rien
(`CashLine.jsx:52`), et de toute façon la branche dégradée ne se prend plus.

### 6.4 Les composantes, complètes

```
deposits_eur     = 684.9733195586434    deposits_count     = 15
withdrawals_eur  = 270.23788907393134   withdrawals_count  =  8
purchases_eur    = 429.35534666312077
sales_eur        = 144.99444653731416
dividends_eur    =   1.0336180293610595
```

Le total se refait depuis ses cinq composantes :

```
684.9733195586434 - 270.23788907393134 - 429.35534666312077
  + 144.99444653731416 + 1.0336180293610595
= 131.4081483882665…                  = computed_eur  ✅
```

## 7. Ce que cette vérification ne dit pas

- **Elle ne valide pas le solde contre un relevé courant.** Elle prouve que le
  calcul servi est celui que la PR décrit, pas qu'il vaut ce que le courtier
  affiche aujourd'hui. Le dernier relevé confronté date du rapprochement.
- **Elle ne vérifie pas l'écran.** Le front est censé afficher « Liquidités
  130,01 € » par la branche `CashLine.jsx:40`, qui existait déjà — constaté par
  lecture du contrat, pas par capture d'écran.
- **Les deux dettes front restent ouvertes** : `CASH_UNAVAILABLE_REASONS` ne
  mappe que la raison disparue, et `UNREPRESENTABLE_MOVEMENTS` y est devenu du
  code mort. Aucune des deux ne se manifeste sur le livre réel, puisque la
  branche dégradée ne se prend plus.
