# D263 — les notices MCP taisent ou contredisent l'unité servie

Mesuré le 2026-12-25. Aucun calcul n'est faux : ce lot ne change que des
notices. Mais dans ce dépôt une description d'outil est une **garantie**, pas
de la documentation — un agent qui lit « un secteur à 43,90 % » et reçoit
`0.439` se trompe d'un facteur 100 sans qu'aucun test ne casse.

## Ce qui a été mesuré, point par point

### (1) `portfolio_summary` — les `_pct` sont des FRACTIONS

| mesure | résultat |
|---|---|
| `PortfolioService._pct` | `return numerator / denominator` — **aucun ×100** |
| `compute_sector_exposure` | `"pct": (value / total) if total > 0 else None` |
| la notice disait | « Un secteur à 43,90 % est un constat » |
| ce qui est servi pour 43,90 % | **`0.439`** |

La notice ne mentait pas sur le fond (le secteur vaut bien 43,90 %), elle
mentait sur la **forme du champ**. Corrigé en deux endroits : une règle
générale en tête de notice, et l'exemple qui porte désormais la valeur servie.

### (2) `ticker_ratios` — les unités sont MÊLÉES dans le même dictionnaire

Les champs sont relayés tels quels depuis `.info`, sans conversion
(`app/routes/ticker.py`, liste `keys` puis `withhold_mixed_currency_ratios`).
Leur unité est donc celle de Yahoo. Mesuré sur **deux** titres :

| champ | KO | EOG | unité |
|---|---:|---:|---|
| `profitMargins` | 0,28654 | 0,28059 | fraction |
| `operatingMargins` | 0,32172 | 0,3547 | fraction |
| `grossMargins` | 0,62318 | 0,62984 | fraction |
| `returnOnAssets` | 0,09594 | 0,11903 | fraction |
| `returnOnEquity` | 0,40593 | 0,25829 | fraction |
| `payoutRatio` | 0,6195 | 0,2634 | fraction |
| **`dividendYield`** | **2,25** | **2,98** | **POUR CENT** |
| **`debtToEquity`** | **107,449** | **24,96** | **POUR CENT** |
| `currentRatio` | 1,377 | 1,899 | sans unité |
| `quickRatio` | 0,833 | 1,638 | sans unité |
| `beta` | 0,262 | 0,299 | sans unité |
| `trailingPE` | 27,587 | 9,355 | sans unité |
| `priceToBook` | 10,829 | 2,320 | sans unité |

Les deux lectures se recoupent avec la réalité : KO rend bien ~2,25 % et porte
bien ~107 % de dette sur fonds propres. **Le suffixe ne dit rien** —
`payoutRatio` est une fraction et `debtToEquity` un pourcentage, sans qu'aucun
nom ne les distingue.

### (3) `goal_simulator` — la formule omettait sa division

La notice écrivait « converti en taux mensuel équivalent `(1+a)^(1/12) − 1` »
sans dire ce qu'est `a`. Le code fait `a = annual_pct / 100.0`
(`goal_simulator.monthly_rate`). Lu sans la division, `(1+10)^(1/12)` vaut
**22,1 % par MOIS**.

**Et une première rédaction de ce lot a failli affirmer l'inverse de la
mesure.** Elle disait que les taux rendus sont « des fractions comme partout
ailleurs ». Vérification faite avant de livrer : les **trois** `*_pct` rendus
portent tous un `× 100` —

```
gap_pct          = (gap / effective * 100.0)
monthly_rate_pct = monthly_rate(annual_rate_pct, "exceljet") * 100.0
monthly_rate_pct = monthly_rate(annual_rate_pct, "effective") * 100.0
```

Donc **cet outil est en pour cent des deux côtés**, et c'est l'exception dans
sa famille. L'incohérence est ENTRE les outils, pas dans celui-ci. La notice le
dit maintenant, et c'est l'inverse de ce qui allait être écrit.

### (4) `spread_estimate` — une fraction citée en pour cent

`spread_edge.py` sert `round(math.sqrt(square), 6)` sur des rendements
logarithmiques : une **fraction** du cours moyen. La notice citait « 0,14 % » et
« 1,01 % », qui sont servis `0.0014` et `0.0101`.

### (5) paramètres DCF — « en fraction » était dans la ROUTE, pas dans la notice

Les descriptions de `Query` le disaient déjà (« Prime de risque actions
imposée, en fraction ») et les bornes le confirment : `cost_of_debt`
`ge=0.0, le=0.5`, `capex_pct_of_revenue` `ge=0.0, le=1.0`. La notice MCP, elle,
ne le disait nulle part. Le piège nommé : **saisir `5` pour 5 % est refusé en
422, mais saisir `0.5` en croyant écrire 0,5 % passe et vaut 50 %.**

### (6) `gross_expected` — l'étiquette et le montant ne viennent pas du même endroit

`currency` est la devise des ORDRES ; le montant servi est
`row["gross_due_native"]`, dans la devise de COTATION du dividende. Les deux
coïncident sur le portefeuille d'aujourd'hui. La notice le dit au lieu de le
taire, et renvoie à **D269** pour le contrôle de devise manquant.

### (7) le relais du tear-sheet — FAUX POSITIF de l'audit, rien corrigé

La ligne de file annonçait que le relais « annonce ROE et marges qu'il ne sert
pas ». Mesuré :

- les 26 concepts du tear-sheet (`tear_sheet.RUBRICS`) **ne contiennent ni ROE
  ni marges** — `quality` porte `roic`, `interest_coverage`,
  `net_debt_to_ebitda`, `piotroski`, `altman_z` ;
- la seule mention de `profitMargins` dans cette notice est la **raison** pour
  laquelle un P/E est absent (`non_positive_earnings`), ce qui est exact ;
- `ticker_ratios` annonce bien « PER, P/B, ROE, marges » et **les sert** —
  `returnOnEquity` et `profitMargins` sont mesurés ci-dessus.

Rien n'a donc été « corrigé » ici : **on ne répare pas ce qui n'est pas cassé.**
C'est le deuxième point de file de la journée dont la mesure dément l'énoncé.
