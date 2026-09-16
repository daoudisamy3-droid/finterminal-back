# Phase 0 — Données analystes par yfinance (sonde du 2026-09-16)

**Branche** `feat/analysts-yfinance`. Décisions : `docs/analysts-yfinance.md`.

Sonde réelle, yfinance 0.2.66 / pandas 3.0.5, depuis un poste local, le
2026-09-16 à 13:28 UTC, puis extraction des fixtures par le chemin réel du
service à 13:38 UTC (`python -m scripts.extract_analyst_fixtures`). Sortie
complète écrite dans un fichier avant d'être lue. Titres : AAPL, RIO.L,
AIXA.DE, EOG, et l'ADR RIO en contrôle.

Aucune clé FMP dans l'environnement de mesure : FMP n'a **pas** été appelé ici.
Les faits FMP cités viennent de la lecture seule de la table de snapshot de
production (§6) et des mesures antérieures.

---

## 1. Les sept accesseurs répondent, y compris hors US

| accesseur | AAPL | RIO.L | AIXA.DE | EOG | RIO |
|---|---|---|---|---|---|
| `earnings_estimate` | 4×6 | 4×6 (trimestres `NaN`) | 4×6 | 4×6 | 4×6 (trimestres `NaN`) |
| `revenue_estimate` | 4×6 | 4×6 (trimestres **à 0**) | 4×6 | 4×6 | 4×6 (trimestres **à 0**) |
| `eps_trend` | 4×5 | 4×5 | 4×5 | 4×5 | 4×5 |
| `eps_revisions` | 4×4 | 4×4 | 4×4 | 4×4 | 4×4 |
| `growth_estimates` | 5×2 | 5×2 | 5×2 | 5×2 | 5×2 |
| `analyst_price_targets` | 5 clés | 5 clés | 5 clés | 5 clés | 5 clés |
| `upgrades_downgrades` | **969** lignes | **refus** | **refus** | **616** | **115** |

Latence : 0,16 à 0,91 s par premier accès (le premier accès à
`earnings_estimate` porte le téléchargement de `earningsTrend`, les trois
suivants sont servis de la mémoire en 0,00 s).

Le piège `null ≠ 0` de la Phase 0 des estimations (§7.3.b) est **toujours là** :
RIO et RIO.L rendent `revenue_estimate` à `0` sur `0q`/`+1q` avec
`numberOfAnalysts = 0`, et `earnings_estimate` en `NaN` sur les mêmes lignes.
Les `dtypes` changent avec : `numberOfAnalysts` est `int64` chez AAPL, `float64`
chez RIO (à cause des `NaN`).

## 2. Les valeurs, exercice en cours (`0y`) et suivant (`+1y`)

```
titre     période  epsAvg    epsLow   epsHigh  nEPS  revenueAvg        nREV  yearAgoEps
AAPL      0y       8.81483   8.28     8.94      39   477 657 817 030    40   7.46
AAPL      +1y      9.57579   8.69    10.67      40   527 596 929 389    40   8.81483
RIO.L     0y       8.43497   7.465    9.20835   19    62 669 041 990    19   6.692
RIO.L     +1y      8.27822   4.83068 10.44089   21    64 226 142 010    20   8.43497
AIXA.DE   0y       0.73555   0.64169  0.81933   15       576 034 280    14   0.76
AIXA.DE   +1y      1.35620   0.98192  1.63000   15       802 465 090    14   0.73555
EOG       0y      16.93215  14.21378 20.13      28    29 839 714 780     9  10.16
EOG       +1y     14.73138   7.47369 19.26      29    27 243 496 320     9  16.93215
RIO       0y       8.65370   8.39     9.10       6    62 669 041 990    19   6.692
RIO       +1y      8.65013   7.45    10.44089    7    64 226 142 010    20   8.6537
```

**RIO.L et l'ADR RIO ne sont pas le même panel sur l'EPS** (19 contre 6
analystes) mais partagent le même panel sur le chiffre d'affaires (19/20).
Même famille de défaut que le `RIO.L` de Finnhub (Phase 0 estimations §7.6) :
deux lignes de cotation, deux consensus. Aucune résolution de symbole n'est
faite par nos routes — on sert le symbole demandé.

## 3. L'ancrage des exercices — le cas décalé enfin mesuré

La Phase 0 des estimations n'avait vérifié la règle `0y = nextFiscalYearEnd`
que sur quatre émetteurs clos au 31 décembre (§8.2.a, « un AAPL reste à
vérifier »). AAPL est mesuré ici, **à 11 jours de sa clôture** :

| champ | AAPL | RIO.L / AIXA.DE / EOG / RIO |
|---|---|---|
| `info.nextFiscalYearEnd` | **2026-09-27** | 2026-12-31 |
| `info.lastFiscalYearEnd` | 2025-09-27 | 2025-12-31 |
| `info.mostRecentQuarter` | 2026-06-27 | 2026-06-30 |
| `earningsTrend[0y].endDate` (brut, non exposé par yfinance) | **2026-09-30** | 2026-12-31 |
| `earningsTrend[+1y].endDate` | 2027-09-30 | 2027-12-31 |
| `earningsTrend[0q].endDate` | 2026-09-30 | 2026-09-30 (RIO/RIO.L : `None`) |

**Recoupement qui prouve que `0y` = FY2026 chez AAPL** : `yearAgoEps` de `0y`
vaut **7,46**, et le BPA dilué FY2025 du compte de résultat
(`income_stmt`, colonne 2025-09-30) vaut **7,46**. Chez les autres, le
`yearAgoEps` de `0y` ne recoupe pas toujours le BPA dilué publié (RIO 6,692
contre 6,084 ; EOG 10,16 contre 9,12) : Yahoo y met un BPA ajusté. Ce
recoupement n'est donc **pas** généralisable en garde automatique.

**`endDate` est arrondi au mois** (27 → 30 septembre chez AAPL) : il désigne
l'exercice, pas le jour. `nextFiscalYearEnd` donne le jour exact. Les deux
sont complémentaires, d'où la règle retenue (tolérance de 7 jours entre les
deux) dans `normalize.yfinance_estimates_anchor`.

`endDate` n'est lisible que par un attribut **privé**
(`Ticker._analysis._earnings_trend`) : `_get_periodic_df` le jette. Aucun
appel réseau supplémentaire (le brut est en mémoire).

**Ce que la sonde ne tranche pas** : le comportement de Yahoo **pendant** le
passage d'exercice d'AAPL — entre le 27/09/2026 (clôture) et la publication
(~30/10/2026). `nextFiscalYearEnd` peut avancer avant que `0y` ne change
d'exercice, ou l'inverse. La tolérance de 7 jours transforme une
désynchronisation en refus (404 ou repli), jamais en date fausse. **À
re-sonder entre le 28/09 et le 30/10/2026.**

## 4. Devises

| titre | `currency` (cotation) | `financialCurrency` | objectif moyen | BPA `0y` |
|---|---|---|---|---|
| RIO.L | **GBp** | **USD** | 7 575,6 (pence) | 8,43 (dollars) |
| RIO | USD | USD | 104,09 | 8,65 |
| AIXA.DE | EUR | EUR | 48,94 | 0,74 |

Les **prévisions** sont dans la devise de reporting, les **objectifs de cours**
dans la devise de cotation. Afficher le BPA de RIO.L « en GBp » serait faux
d'une devise et d'un facteur 100.

## 5. Croissance, objectifs, notes

### `growth_estimates`

```
          stockTrend (AAPL)  (RIO.L)  (AIXA.DE)  (EOG)    (RIO)    indexTrend (tous)
0q        0.0709             NaN      1.8358     0.4982   NaN      0.4987
+1q       0.0137             NaN      0.0597     0.8151   NaN      0.2404
0y        0.1831             0.2605  -0.0322     0.6666   0.2931   0.3193
+1y       0.0857            -0.0186   0.8438    -0.1300  -0.0004   0.1536
LTG       NaN                NaN      NaN        NaN      NaN      0.1220
```

- **`indexTrend.symbol` vaut `SP5` sur les cinq**, AIXA.DE et RIO.L compris :
  une allemande est comparée au S&P 500. yfinance jette ce symbole ; il se lit
  par un second appel `quoteSummary` (`indexTrend`, ~0,16 s).
- `industryTrend` et `sectorTrend` : `symbol: null`, `estimates: []` sur les
  cinq.
- `LTG` du titre : `NaN` partout.
- **Deux croissances pour un même chiffre** : AAPL `0y`, `growth_estimates`
  publie 18,31 %, `earnings_estimate.growth` 18,16 % (= 8,81483 / 7,46 − 1).
  On relaie la première telle quelle.

### `analyst_price_targets`

```
          current   high      low        mean       median
AAPL      331.34    405.0     215.0      327.1964   335.0
RIO.L     7255.0    9292.451  6021.6357  7575.5903  7443.4546
AIXA.DE   34.21     74.0      40.0       48.94      44.0
EOG       153.74    193.0     134.0      161.39285  157.0
RIO       97.26     125.0     88.0       104.09222  102.0
```

**La médiane existe** — `.info` la porte aussi (`targetMedianPrice`). Le
fetcher v1 ne la lisait pas, et le normalizer en concluait que yfinance ne la
publiait pas. `numberOfAnalystOpinions` est dans le module `financialData`
brut mais **jeté** par `analyst_price_targets` (39 / 21 / 15 / 28 / 9).
AIXA.DE : objectif bas (40,0) **au-dessus** du cours (34,21), comme en
septembre (Phase 0 estimations §7.2).

### `upgrades_downgrades`

| | AAPL | EOG | RIO | RIO.L / AIXA.DE |
|---|---|---|---|---|
| lignes | 969 | 616 | 115 | **refus** |
| profondeur | 2012-09-12 → 2026-09-10 | 2012-02-21 → 2026-09-14 | 2012-07-30 → 2026-09-09 | — |
| 24 derniers mois | **250** | 131 | 12 | — |
| 12 derniers mois | 113 | 59 | 9 | — |
| JSON brut | 192 398 o | 120 993 o | 21 767 o | — |

- Colonnes : `Firm`, `ToGrade`, `FromGrade`, `Action`, `priceTargetAction`,
  `currentPriceTarget`, `priorPriceTarget` ; index `GradeDate`
  `datetime64[s]` naïf issu d'un epoch (donc UTC), trié décroissant.
- `Action` : `{main, reit, up, down, init}`, rien d'autre sur 1 700 lignes.
- `priceTargetAction` : `{Raises, Lowers, Maintains, Announces, Adjusts, ''}`.
- **Objectifs à 0,0 = absence** : RIO 89 lignes sur 115 à `currentPriceTarget
  = 0`, dont 87 à `priceTargetAction` vide et 2 `Announces` sans montant ;
  94 `priorPriceTarget` à 0, tous sur une note sans objectif ou une annonce.
- **Refus hors US** : `HTTP Error 404` masqué par l'`AttributeError` de
  yfinance (`'NoneType' object has no attribute 'text'`) ; le service le
  classe `TickerNotFoundError` grâce à `_http_status`. Historique vide chez
  Yahoo = `YFDataException("No upgrade/downgrade history found")`, un cas
  distinct.

## 6. La table de snapshot, lue en production (lecture seule)

Routeur `estimate-revisions` monté seul, **sans lifespan** (donc sans
`init_db`), `DATABASE_URL` de production, `SELECT` uniquement.

| requête | réponse | séries | points | captures |
|---|---|---|---|---|
| `EOG` | 8 290 o | 2 (yfinance) | 20 | 10 `yfinance/ok/200`, **1 `fmp/refused/402`** |
| `AIXA` | 7 630 o | 2 | 20 | 10 ok |
| `AIXA.DE` | 13 386 o | **4** (`AIXA` ×2, `AIXA.DE` ×2) | 34 | 17 ok |
| `TMDX` | 7 558 o | 2 | 20 | 10 ok |
| `RIO?days=30` | 7 709 o | 2 | 20 | 10 ok |
| `AAPL` | 39 940 o | **10 (fmp)** | 100 | 10 `fmp/ok/200` |
| `MSFT` | 39 970 o | 10 (fmp) | 100 | 10 ok |
| `BAC` | 38 792 o | 10 (fmp, 2020 → 2029) | 100 | 10 ok |
| `RIO.L` | 376 o | 0 | 0 | 0 → `no_capture_in_window` |

- Captures du **2026-09-06 au 2026-09-15**, une par jour, aucun trou.
- **AIXA est capturé sous deux symboles** : `AIXA` depuis le 06/09, `AIXA.DE`
  en plus depuis le 09/09 — même instrument, mêmes valeurs. Le périmètre du
  job (positions ouvertes) contient donc les deux formes. Point ouvert.
- EOG `0y` : 16,57013 → 16,93215 en dix captures (+2,18 %) ; TMDX `0y`
  1,559 → 1,54233 (−1,07 %) ; AIXA inchangé.
- **Poids : ~390 octets par point**, colonnaire compris (100 points FMP =
  39-40 Ko). Un titre FMP (10 exercices) dépasse les 200 Ko du relais MCP vers
  50 jours ; d'où un défaut à 30 jours.
- Harnais : `TestClient` sans contexte crée une boucle par requête, et le pool
  asyncpg casse (`Event loop is closed`) — la route l'a correctement servi en
  `store_unreachable`. Avec une boucle unique, toutes les requêtes répondent.
  Artefact de mesure, pas de production (uvicorn = une boucle).

## 7. Bout en bout, application complète (sans clé FMP, sans base)

```
titre    route                HTTP  octets  source
AAPL     analyst-estimates    200    1 202  yfinance   (2027-09-27, 2026-09-27)
AAPL     analyst-actions      200   40 562  yfinance   (250 dans la fenêtre, 200 servies, truncated)
AAPL     price-target         200      202  yfinance   (médiane 335,0)
RIO.L    analyst-estimates    200    1 208  yfinance   (reportedCurrency USD)
RIO.L    analyst-actions      200      236  none
AIXA.DE  analyst-estimates    200    1 194  yfinance   (EUR)
AIXA.DE  growth-estimates     200      819  yfinance   (index_symbol SP5)
EOG      analyst-actions      200   26 934  yfinance   (131 lignes, non tronqué)
RIO      analyst-actions      200    2 624  yfinance   (12 lignes)
ZZZZ     analyst-estimates    503       99  —          (FMP sans clé = panne)
ZZZZ     growth-estimates     200      130  none
ZZZZ     analyst-actions      200      235  none
ZZZZ     price-target         404       36  —
```

`ZZZZ` sur `/analyst-estimates` rend 503 **ici** parce que FMP, sans clé,
lève `SourceUnavailableError` : c'est la règle « une source en panne et
personne ne répond ⇒ 503 ». En production, avec la clé, la réponse dépendra
de ce que FMP oppose au symbole (404 ⇒ 404 ; 402 ⇒ 503).

## 8. Ce que cette sonde ne prouve pas

- Le passage d'exercice d'AAPL (§3) : pas encore survenu.
- Le vocabulaire de FMP `/stable/grades` : jamais appelé (pas de clé).
- La stabilité de l'attribut privé `_earnings_trend` au-delà de 0.2.66 : la
  lecture est défensive (attribut absent ⇒ règle du snapshot seule).
- Le taux de changement réel des notes : 250 lignes en 24 mois sur AAPL, soit
  ~10 par mois ; le TTL de 6 h est calé sur la publication en séance, pas sur
  une mesure de fréquence.
