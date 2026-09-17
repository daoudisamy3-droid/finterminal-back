# Phase 0 — Rendement total des lignes cotées en sous-unité (pence)

Mesures du **2026-09-17**, yfinance 0.2.66, pandas 3.0.5, Python 3.13.14, venv
du projet, réseau réel, sans cache. Décision : `docs/pence-total-return.md`.
Découverte et premier contournement : PR #102 (`docs/phase0/risk-performance.md`
§2).

Fixtures des tests : `python -m scripts.extract_pence_fixtures` (2 ans, huit
symboles, réponses `auto_adjust=True` et `False` de `Ticker.history`).

---

## 1. D'où vient `Adj Close`

yfinance ne le calcule pas. `utils.parse_quotes` recopie le champ
`indicators.adjclose` de l'API chart de Yahoo ; `auto_adjust=True`
(`utils.auto_adjust`) remplace ensuite `Close` par `Adj Close` et multiplie
`Open`/`High`/`Low` par `Adj Close / Close`. Le seul code de yfinance qui
corrige un ajustement de dividende faux (`_fix_bad_div_adjust`) ne tourne que
sous `repair=True`, qui plante sous pandas 3 (§6).

## 2. Le défaut : facteur de détachement 100 fois trop faible

Pour chaque détachement, facteur servi `(A/C)[veille] / (A/C)[jour]` comparé
au facteur attendu `1 − d / C[veille]` ; `k = (1 − servi) / (d / C[veille])`
vaut **1** si la source est juste, **0,01** si elle lit le coupon dans l'unité
principale. Historique 10 ans, 1d.

| symbole | devise | coupons | k médian (min – max) | écart max / rendement quotidien | 5 ans `Adj Close` | 5 ans reconstruit | 5 ans prix |
|---|---|---|---|---|---|---|---|
| RIO.L | GBp | 20 | **0,0100** (0,00999 – 0,01001) | 7,0e-2 | +52,00 % | **+113,84 %** | +51,49 % |
| BP.L | GBp | 40 | **0,0100** (0,00997 – 0,01003) | 2,7e-2 | +84,67 % | **+136,10 %** | +84,21 % |
| VOD.L | GBp | 20 | **0,0100** (0,00999 – 0,01163) | 5,1e-2 | +14,97 % | **+62,66 %** | +14,57 % |
| GSK.L | GBp | 40 | **0,0100** | 2,2e-2 | +34,62 % | **+66,09 %** | +34,34 % |
| TSCO.L | GBp | 19 | **0,0100** | 2,1e-1 | +90,23 % | **+131,19 %** | +89,86 % |
| NG.L | GBp | 21 | **0,0100** | 6,6e-2 | +20,38 % | **+52,31 %** | +20,10 % |
| ULVR.L | GBp | 40 | **0,0100** | 1,0e-2 | +9,47 % | **+31,34 %** | +9,27 % |
| ISF.L (ETF) | GBp | 39 | **0,0100** | 1,4e-2 | +52,90 % | **+81,18 %** | +52,64 % |
| NPN.JO | **ZAc** | 9 | **0,0100** | 4,7e-3 | +38,56 % | **+40,73 %** | +38,53 % |
| LUMI.TA | **ILA** | 32 | **0,0100** (un coupon à ~0) | 3,0e-2 | +331,55 % | **+448,96 %** | +330,94 % |
| OCDO.L | GBp | 0 | — | **0** | −86,41 % | −86,41 % | −86,41 % |
| VUSA.L | **GBP** | 40 | 1,0000 | 8,7e-7 | +87,35 % | +87,35 % | +76,57 % |
| ISDW.L | USD | 20 | 1,0000 | 4,0e-7 | +73,14 % | +73,14 % | +60,77 % |
| AAPL | USD | 40 | 1,0000 | 9,1e-7 | +121,94 % | +121,94 % | +116,47 % |
| RIO | USD | 20 | 1,0000 | 4,5e-7 | +92,55 % | +92,55 % | +36,20 % |
| AIXA.DE | EUR | 6 | 1,0000 | 4,3e-6 | +72,92 % | +72,92 % | +63,75 % |

« 5 ans » = 1 261 dernières lignes. Les chiffres RIO.L diffèrent de ceux de
#102 (+112,20 %) d'une séance de fenêtre.

**Conclusions.**

- Toutes les lignes en **sous-unité** sont fautives, pas seulement le penny :
  les cents sud-africains (ZAc) et les agorot (ILA) le sont exactement de la
  même façon. C'est la liste que yfinance traite lui-même comme sous-unités
  (`["GBp", "ZAc", "ILA"]`, `history.py`).
- Le suffixe `.L` ne suffit pas : VUSA.L (GBP) et ISDW.L (USD) sont justes.
- Une ligne en pence sans coupon (OCDO.L) n'est pas touchée : le défaut ne
  porte que sur les coupons.
- Les 20 à 60 points perdus sur 5 ans sont, à 0,5 point près, le rendement
  des coupons : la série « dividendes réinvestis » de la source est
  quasiment le rendement de PRIX.

Exemple minimal (RIO.L, détachement du 2026-08-13) :

| date | `Close` | `Adj Close` | `Dividends` |
|---|---|---|---|
| 2026-08-12 | 7 525,0 | 7 523,433105 | 0 |
| 2026-08-13 | 7 166,0 | 7 166,000000 | 156,6618 |

Facteur servi `7 523,433105 / 7 525 = 0,999792` = `1 − 156,6618 / (100 × 7 525)`.
Attendu : `1 − 156,6618 / 7 525 = 0,979181`.

## 3. Les splits ne sont pas en cause

Un split est un rapport sans unité. Saut du rapport `Adj Close / Close` le
jour du split :

| symbole | date | ratio | saut | coupon le même jour |
|---|---|---|---|---|
| AAPL | 2020-08-31 | 4 | **1,000000** | — |
| GSK.L | 2022-07-19 | 0,8 | **1,000000** | — |
| ULVR.L | 2025-12-09 | 0,889 | **1,000000** | — |
| NPN.JO | 2023-09-13 / 2025-10-01 | 5 000 / 5 | **1,000000** | — |
| TSCO.L | 2021-02-15 | 0,789 | 0,997883 | 64,5113 (spécial) |
| NG.L | 2017-05-22 | 0,917 | 0,999326 | 77,5503 (spécial) |

Les deux sauts non nuls sont le coupon spécial du même jour, avec le même
défaut : TSCO.L `1 − 0,01 × 64,5113 / 304,76 = 0,997883`. `Close` est
correctement rétro-ajusté des splits ; les montants de `Dividends` le sont
aussi, dans la même base (TSCO : 50,93 p par action ancienne × 19/15 =
64,51).

## 4. `Dividends` est dans l'unité de COTATION (pence)

Tesco déclare ses dividendes en pence. Servi par Yahoo sur TSCO.L :

| détachement | servi | publié par Tesco |
|---|---|---|
| 2025-05-15 | **9,45** | dividende final 2024/25 : **9,45 p**, détaché le 15/05/2025 |
| 2024-10-10 | 4,25 | dividende intérimaire 2024/25 : 4,25 p (même communiqué) |

Source du publié : communiqué de résultats 2024/25 relayé par
[dividendmax](https://www.dividendmax.com/dividend-investor-news/8198/tesco-plc-announce-a-final-dividend-of-945-pence-per-ordinary)
(« final dividend of 9.45 pence … interim dividend of 4.25 pence … full year
13.70 pence »). Les deux montants sont en pence et coïncident à la décimale ;
le site de l'émetteur (`tescoplc.com`) n'a rendu aucune donnée exploitable à
la lecture automatique.

RIO.L n'est pas un étalon : Rio Tinto déclare en cents US, le montant en pence
dépend du change retenu. Ses montants servis (156,66 sur 7 525, soit 2,1 %
pour un semestre) ne sont plausibles qu'en pence.

**Donc** : `Close` et `Dividends` sont cohérents entre eux (pence) ; c'est
l'ajustement calculé par Yahoo qui divise le coupon par 100.

## 5. Inventaire des appels `history(...)` du dépôt

| appel | `auto_adjust` | calcul | `.L` possible | touché avant correctif |
|---|---|---|---|---|
| `YFinanceService.get_history` ← `/ticker/{s}/ohlcv` (repli, et seule source hors US) | True | OHLCV servi au client | **oui** (`_INTL_ROUTING` : yfinance seul) | **oui** |
| ← `RiskService._load_closes` : `/ticker/{s}/volatility` | True | rendements → GARCH | **oui** | **oui** |
| ← `RiskService._load_closes` : `/portfolio/risk` | True | covariance, GARCH par ligne | oui si une ligne est en pence (aucune aujourd'hui) | **oui** |
| ← `PortfolioService.get_portfolio_benchmark` / `get_portfolio_performance` | True | rejeu des flux / TWR du benchmark | non : ISDW.L, **USD** (constante) | non (mais couvert si le benchmark change) |
| ← `RiskService.compute_ticker_risk_metrics` | **False** | rendement total reconstruit (#102) | oui | non (déjà corrigé) |
| ← `portfolio_service` (`/portfolio/history`) | False | valeur de la ligne | oui | non : prix seul, pas de coupon |
| ← `watchlist.py`, `watchlist_chart.py` | False | performances de PRIX, courbe | oui | non : aucune lecture de `Dividends` ni d'`Adj Close` |
| ← `quality.py` | False | prix pour les ratios de marché | oui | non : `Close` seul |
| `_sync_fetch_market_quote` / `_market_history` (`/markets/*`, `/portfolio/macro-context`) | True (défaut) | dernier cours, perfs, sparkline | **non** : listes fixes d'indices, changes et futures, sans coupon | non |
| `fx.py` (3 appels) | défaut / False | EUR/USD | non (`EURUSD=X`) | non |
| `scripts/extract_*` | False, et True sur ISDW.L | fixtures | — | non |

Effet mesuré sur la volatilité (5 ans, `ticker_volatility_payload`) :

| symbole | GARCH source | GARCH reconstruit | vol. historique source | reconstruite |
|---|---|---|---|---|
| RIO.L | 26,61 % | **25,17 %** | 26,78 % | 26,29 % |
| BP.L | 27,52 % | 27,49 % | 28,89 % | 28,79 % |
| VOD.L | 25,25 % | **24,52 %** | 26,30 % | 25,76 % |

« Minime » dans #102 était optimiste sur le GARCH : −1,4 point sur RIO.L, parce
qu'un détachement non ajusté est un choc de −2 % que le modèle garde en
mémoire.

## 6. `repair=True` ne peut pas servir de correctif

```
File ".../yfinance/scrapers/history.py", line 2600, in _fix_prices_sudden_change
    price_data[:,j] *= adj
ValueError: output array is read-only
```

`Ticker("RIO.L").history(period="2y", auto_adjust=False, repair=True,
raise_errors=True)`, yfinance 0.2.66, pandas 3.0.5 (copy-on-write : le
tableau numpy extrait d'un DataFrame est en lecture seule). Même sans ce
plantage, `repair` coûte des appels supplémentaires et réécrit aussi les
prix : il n'est pas sélectif.

## 7. Vérification bout en bout (réseau réel, après correctif)

`YFinanceService.get_history(s, period="5y")` contre `Ticker.history(auto_adjust=True)` :

| symbole | servi par le back | yfinance | lignes |
|---|---|---|---|
| RIO.L | **+113,96 %** | +52,08 % | 1 261 / 1 261 |
| BP.L | **+136,36 %** | +84,86 % | 1 261 / 1 261 |
| VOD.L | **+62,87 %** | +15,12 % | 1 261 / 1 261 |
| VUSA.L | +87,07 % | +87,07 % | 1 259 / 1 259 |
| AAPL | +133,51 % | +133,51 % | 1 255 / 1 255 |

`RiskService.compute_ticker_volatility` : RIO.L `v2`,
`dividend_adjustment.applied = rebuilt_from_close_and_dividends`, 25,15 % ;
AAPL `v2`, `source_adj_close`.

## 8. Tests

`python -m pytest -m "not network" -q -p no:cacheprovider` — base `main`
(19249d3) : 1 837 passed. Branche : **1 889 passed, 151 skipped, 10
deselected** (+52 : 51 dans `test_pence_total_return.py`, 1 dans
`test_ticker_volatility.py` ; `test_risk.py` épingle `v6`).

## 9. Ticket amont (non envoyé)

À déposer chez yfinance (`ranaroussi/yfinance`, « Bug report »). Le défaut est
dans la donnée Yahoo, mais c'est `repair=True` qui est censé le corriger.

> **Title:** `Adj Close` applies dividends 100× too weakly on GBp/ZAc/ILA
> tickers, and `repair=True` crashes under pandas 3
>
> **Describe bug**
> For tickers quoted in a minor currency unit (`GBp`, `ZAc`, `ILA`), the
> `Adj Close` returned by Yahoo applies each dividend as if it were in the
> major unit. `Close` and `Dividends` are both in pence, but the ex-date
> adjustment factor equals `1 - d/(100*P)` instead of `1 - d/P`. The
> dividend-adjusted series is therefore almost identical to the price series.
> `repair=True` (which has `_fix_bad_div_adjust` for exactly this) raises
> under pandas 3.0.
>
> **Simple code that reproduces your problem**
> ```python
> import yfinance as yf
> t = yf.Ticker("RIO.L")
> h = t.history(start="2026-08-10", end="2026-08-15", auto_adjust=False)
> print(t.history_metadata["currency"])          # GBp
> print(h[["Close", "Adj Close", "Dividends"]])
> prev, ex = h.index[2], h.index[3]
> served = (h.loc[prev, "Adj Close"] / h.loc[prev, "Close"]) / (h.loc[ex, "Adj Close"] / h.loc[ex, "Close"])
> expected = 1 - h.loc[ex, "Dividends"] / h.loc[prev, "Close"]
> print(served, expected)                        # 0.999792  0.979181
>
> t.history(period="2y", auto_adjust=False, repair=True, raise_errors=True)
> # ValueError: output array is read-only  (history.py:2600, _fix_prices_sudden_change)
> ```
>
> **Debug log**: to attach (`yf.enable_debug_mode()`).
>
> **Bad data proof**
> | ticker | currency | served / expected (1 − factor) | 5y `Adj Close` | 5y rebuilt from Close + Dividends |
> |---|---|---|---|---|
> | RIO.L | GBp | 0.0100 | +52.0 % | +113.8 % |
> | BP.L | GBp | 0.0100 | +84.7 % | +136.1 % |
> | VOD.L | GBp | 0.0100 | +15.0 % | +62.7 % |
> | NPN.JO | ZAc | 0.0100 | +38.6 % | +40.7 % |
> | LUMI.TA | ILA | 0.0100 | +331.6 % | +449.0 % |
> | VUSA.L | GBP | 1.0000 | +87.4 % | +87.4 % |
> | AAPL | USD | 1.0000 | +121.9 % | +121.9 % |
>
> `Dividends` is in pence (TSCO.L: 9.45 on 2025-05-15, Tesco's declared final
> dividend is 9.45p). Splits are not involved (the `Adj Close / Close` ratio
> does not move on split days without a dividend: AAPL 2020-08-31, GSK.L
> 2022-07-19).
>
> **Environment**: yfinance 0.2.66, pandas 3.0.5, Python 3.13.14, Windows 11.
>
> **Expected**: `Adj Close` factor `1 - d/P` with `d` and `P` in the same
> unit, or `repair=True` fixing it without crashing.
