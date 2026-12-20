# D225-0 — la devise du consensus des analystes contre celle des comptes

Mesuré le 2026-12-20 par `python -m scripts.measure_estimate_currency --fetch`
(rejouable sans réseau : `python -m scripts.measure_estimate_currency` relit
`docs/phase0/estimate-currency.json`). Source : le brut `_earnings_trend` de
yfinance, celui que `get_analyst_estimates` relit déjà pour les dates.

Critère écrit avant la lecture : un titre est « en écart » quand
`earningsEstimate.earningsCurrency` ou `revenueEstimate.revenueCurrency`
diffère de `info.financialCurrency`. Contrôle : AAPL, trois fois USD.

| titre | comptes (`financialCurrency`) | BPA prévu | chiffre d'affaires prévu |
|---|---|---|---|
| VALE3.SA | BRL | USD | USD |
| INFY.NS | USD | INR | INR |
| TSM | TWD | USD | TWD |

16 titres lus, **3 en écart**, 0 sans devise de consensus chez Yahoo, contrôle
AAPL sans écart. Avant la correction, `normalize.yfinance_estimates_to_fmp`
servait `reportedCurrency = financialCurrency` : VALE3.SA 40,6 Md dits BRL qui
sont des USD, INFY.NS 1 947 Md dits USD qui sont des INR.

Décision : servir `earningsCurrency` et `revenueCurrency` tels que Yahoo les
donne, `null` quand il se tait (jamais la devise des comptes en repli) ;
`reportedCurrency` reste, égale à `earningsCurrency`, pour les lecteurs
existants (`valuation.load_estimates`). Le cache `analyst_estimates` passe de
`v1` à `v2` : sans cela, une entrée chaude servirait jusqu'à 12 h un consensus
sans devise.
