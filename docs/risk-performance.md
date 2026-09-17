# Mesures de risque et de performance — décision

Mesures : `docs/phase0/risk-performance.md` (2026-09-17). Code :
`app/services/risk_metrics.py` (pur), `app/services/portfolio_performance.py`
(pur), orchestration dans `RiskService.compute_ticker_risk_metrics` et
`PortfolioService.get_portfolio_performance`.

## Ce qui est livré

| route | outil MCP | cache |
|---|---|---|
| `GET /api/v1/ticker/{symbol}/risk-metrics[?benchmark=]` | `ticker_risk_metrics` | `ticker:risk_metrics:v1:{symbole}:{indice}:{séance}`, TTL `risk_metrics` 7 j |
| `GET /api/v1/portfolio/performance` | `portfolio_performance` | aucun (comme `/history` et `/benchmark`) |

Compteur MCP : 49 → **51** (ticker 27 → 28, données 21 → 22).

## Décisions, chacune adossée à une mesure

1. **Une route portefeuille NOUVELLE, pas une extension de `/benchmark`.**
   `/benchmark` rejoue les mêmes flux dans l'ETF : c'est un rendement pondéré
   par l'ARGENT. `/performance` pondère par le TEMPS. Deux questions, deux
   payloads — même principe que `portfolio` / `garch` dans `/risk`. Le XIRR
   n'est pas recalculé : `money_weighted` recopie celui de `/summary`.

2. **TWR quotidien, achats en début de séance, ventes et dividendes en fin.**
   La courbe de valeur fait +314 % quand le TWR fait +23,30 % ; lue naïvement
   elle rend 139 % de volatilité. Des trois conventions mesurées, seule
   celle-ci est exacte sur un jour d'achat pur ET sur un jour de vente pure
   (§8.2 : la convention « tout au début » surestime la vente NVO du 16/03 de
   1,42 point ; « tout à la fin » n'a pas de premier jour). Flux en euros au
   taux de la transaction, frais compris, versements et retraits exclus —
   exactement les flux du XIRR (`typed_portfolio_cash_flows`, dont
   `portfolio_cash_flows` est désormais la projection non typée).

3. **Séances reportées : fusionnées avec la séance fraîche suivante.** Ni
   gardées (des zéros qui ne sont pas des observations), ni écartées (−2,6
   points de rendement perdus sur ISDW). Règle de `/risk` : un rendement
   n'existe qu'entre deux bornes cotées. Le TWR cumulé compose toute la
   chaîne et n'en dépend pas. Le premier jour (prix d'achat → clôture)
   n'entre que dans le TWR.

4. **Taux sans risque : €STR.** Le portefeuille est en euros, le benchmark est
   converti en euros : un taux américain n'aurait pas de sens. ACT/360 par
   jour calendaire, dernier taux publié à la date ou avant ; aucun taux
   antérieur → `risk_free_unavailable`, jamais un taux inventé.

5. **Seuils d'observations mesurés, un par famille** (bootstrap par blocs, pire
   titre d'un panel de cinq) : 189 (volatilité, TE, VaR/CVaR 95 %), 504
   (VaR/CVaR 99 %), 378 (bêta, corrélation, R²), 756 (Sharpe, Sortino, Calmar,
   IR, alphas, Treynor — convention 36 mois, écart-type du Sharpe 0,53-0,61).
   Sous le seuil : `value: null`, `insufficient_history`, `observations`,
   `observations_required`. **Conséquence assumée : au 2026-09-16, le
   portefeuille (134 observations) ne sert que son TWR et ses drawdowns.** La
   volatilité arrive vers décembre 2026, le bêta vers septembre 2027, les
   ratios vers mars 2029. Un Sharpe à 134 observations a un écart-type de
   ~1,4 : ce n'est pas un chiffre.

6. **Pas de VaR 10 jours.** `√10` se trompe de −10 % à +32 % à 99 % ; la
   version chevauchante repose sur ~125 observations indépendantes.

7. **Rendement total RECONSTRUIT, `Adj Close` jamais lu.** yfinance ajuste les
   lignes en pence avec un facteur 100 fois trop petit (RIO.L, BP.L, VOD.L
   mesurés) : +50,8 % servis contre +112,2 % réels sur 5 ans. La
   reconstruction depuis `Close` + `Dividends` recoupe `Adj Close` à 4e-6 là
   où la source a juste. Un seul appel `auto_adjust=False` par symbole.

8. **Indice du titre : règle à trois étages, toujours servie.** Appelant →
   `PORTFOLIO_INDEX_MAPPING` (y compris via le symbole de cotation) →
   `MARKET_INDEX_RULE` sur le champ `market` de yfinance (14 marchés sondés).
   Un marché absent : `no_benchmark_rule`, régression `null`, le reste vit.
   Un indice régressé sur lui-même : `benchmark_is_symbol`.

9. **Régression sur le PRIX seul des deux côtés**, l'indice étant un indice
   de prix (sinon la force relative d'AAPL est flattée de 5,7 points sur 5
   ans). Drawdown, VaR et rendements réalisés en rendement total. L'alpha est
   une ordonnée à l'origine sur rendements BRUTS (pas un Jensen), servie avec
   son erreur-type — aucun alpha du panel n'est significatif.

10. **Bêta quotidien ET hebdomadaire**, drapeaux `currency_mismatch` et
    `close_time_mismatch`. RIO (NYSE) contre ^FTSE (mapping du portefeuille) :
    0,927 en quotidien, 1,083 en hebdomadaire. Le mapping n'est pas modifié
    ici ; le payload dit que les horloges diffèrent.

11. **10 ans chargés** : `period=5y` démarre exactement cinq ans plus tôt, donc
    le rendement 5 ans serait `null` tant que la séance du jour n'est pas
    close. Estimateurs (VaR, régression) sur les 5 dernières années ; drawdown
    sur les 10.

12. **Tout est dans le payload** : `assumptions`, `method`, `params`,
    `min_observations`, `risk_free`, `benchmark.selection`,
    `total_return_rule`, `history_source`.

## Contrats d'erreur

- `/ticker/{s}/risk-metrics` : symbole introuvable → 404 nu ; moins de deux
  séances → 404 `out_of_coverage` ; source de prix en panne → 503 ; indice
  muet → 200, régression `null` (`benchmark_unavailable`), et ce payload
  dégradé n'est PAS mis en cache — la clé porte l'indice, une panne passagère
  serait sinon resservie toute la séance.
- `/portfolio/performance` : toujours 200 ; `unavailable_reason` parmi
  `no_valuation`, `incomplete_valuation` (+ `incomplete_dates`),
  `undefined_return`, `fx_unknown`, `no_transaction` ; benchmark muet →
  `relative` et `benchmark` à `benchmark_unavailable`, le TWR vit.

## Ce qui reste ouvert

- ~~Le défaut « pence » de yfinance touche tout consommateur de
  `auto_adjust=True` sur une ligne `.L`.~~ **Corrigé** dans
  `YFinanceService.get_history` pour toute ligne cotée en sous-unité (GBp,
  GBX, ZAc, ILA) : `docs/pence-total-return.md`. La watchlist n'était pas
  touchée (série brute, prix seul).
- `PORTFOLIO_INDEX_MAPPING` associe RIO (New York, USD) à ^FTSE (Londres,
  GBP) : deux décalages que le payload signale. Le remplacer par ^GSPC ou
  garder la place d'origine du groupe est un choix produit.
- Une clôture de la séance close précédente a été révisée chez la source
  entre deux lectures (−0,44 % sur la valeur du portefeuille du 16/09) :
  `/performance` n'étant pas caché, il la suit ; `/ticker/.../risk-metrics`
  garde la première lecture jusqu'à la séance suivante.
