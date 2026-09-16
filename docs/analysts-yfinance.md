# Données analystes par yfinance — décisions

Chantier `feat/analysts-yfinance` (2026-09-16). Mesures :
`docs/phase0/analysts-yfinance.md`. Contexte : FMP est quasi mort sur le plan
souscrit (`/analyst-estimates` refusé sur les lignes du portefeuille,
`grades-consensus` vide), et la table de snapshot d'estimations n'était servie
par aucune route (AUDIT_DATA §5, n° 10).

## Ce qui change

| route | avant | après | famille | cache |
|---|---|---|---|---|
| `GET /ticker/{s}/estimate-revisions` | — | **nouvelle**, lecture de notre Postgres | `estimate_revisions` | aucun |
| `GET /ticker/{s}/analyst-estimates` | FMP seul (404 hors couverture) | FMP **puis yfinance**, forme FMP | `analyst_estimates` | yfinance : `analyst_estimates_v1`, TTL `analyst_estimates` 12 h |
| `GET /ticker/{s}/growth-estimates` | — | **nouvelle**, yfinance | `growth_estimates` | `growth_estimates_v1`, 12 h |
| `GET /ticker/{s}/analyst-actions` | — | **nouvelle**, yfinance | `analyst_actions` | `upgrades_downgrades_v1`, 6 h |
| `GET /ticker/{s}/price-target` | repli yfinance `.info`, sans médiane | repli `analyst_price_targets`, **médiane servie** | `price_target` | `price_target_v2`, TTL `price_target` 12 h (était `fundamentals`, 7 j) |
| `GET /ticker/{s}/analyst-grades` | FMP `grades-consensus` | **inchangé** | — | — |

Outils MCP : `ticker_estimate_revisions`, `ticker_growth_estimates`,
`ticker_analyst_actions` — **46 → 49** (1 + 27 + 21). Descriptions de
`ticker_analyst_estimates`, `ticker_price_target` et `ticker_analyst_grades`
réécrites.

## 1. `/estimate-revisions` — servir ce qu'on capture

- **Lecture seule, sans Redis** : même arbitrage que `/halal`. La capture du
  jour est écrite à 22:00 UTC ; un cache la rendrait invisible.
- **Une série par `(symbole stocké, source, type de période, fin de
  période)`** : jamais deux sources dans une courbe (Phase 0 estimations
  §7.8), jamais deux symboles stockés fusionnés (AIXA/AIXA.DE, mesuré).
- **Colonnes par source** : l'EBITDA n'est pas une colonne yfinance, la
  révision à 7/30/60/90 j n'est pas une colonne FMP.
- **Forme colonnaire** (`snapshot_dates` + `values[champ][]`) et
  **`days=30` par défaut** : ~390 octets par point mesurés, un titre FMP
  dépasse le plafond MCP vers 50 jours. L'outil MCP passe un `narrow_with`.
- **`captures` servies avec les séries**, refus compris.
- **200 toujours** ; `unavailable_reason` : `no_capture_in_window`,
  `nothing_written_in_window`, `store_unreachable` (`source: "none"`).
- **Recherche dans les deux sens du mapping** (`AIXA` ⇄ `AIXA.DE`).
- `change` : première et dernière valeur connues de la fenêtre et écart
  relatif rapporté à `|first|` — arithmétique, pas un verdict.

## 2. `/analyst-estimates` — normaliser vers FMP, et pourquoi

**Décision : forme FMP, périodes annuelles `0y`/`+1y` seulement, dates
d'exercice résolues.**

La doctrine qui a **retiré** le repli `.recommendations` (un comptage d'avis
n'est pas une prévision) est celle qui **autorise** celui-ci : `earnings_estimate`
et `revenue_estimate` sont la même donnée que FMP — fourchettes low/avg/high
d'EPS et de CA par exercice, un compte d'analystes par métrique. C'est le cas
du price target, pas celui des recommandations. Une forme propre aurait
obligé le front à renifler la source, exactement ce que l'invariant interdit.

Conséquences, toutes dites dans la description MCP :

- **deux exercices contre dix** ; EBITDA/EBIT/résultat net/SG&A à `null`
  (absence de concept) ;
- **cinq clés additives** : `periodLabel`, `sourcePeriodEnd`, `yearAgoEps`,
  `yearAgoRevenue`, `reportedCurrency` (RIO.L cote en GBp, prévoit en USD) ;
- **`null ≠ 0` par le compte d'analystes**, règle importée du snapshot ;
- **ancrage** : `nextFiscalYearEnd` (règle du snapshot, importée, garde de
  400 jours) **recoupé** par l'`endDate` que la source attache à `0y`
  (tolérance 7 jours, arrondi au mois mesuré à 3 jours sur AAPL). Désaccord
  ⇒ la source est écartée (log WARNING), jamais une date fausse. `+1y` =
  anniversaire, approximation de quelques jours sur un exercice 52/53
  semaines — **la même que la table d'historique**, pour qu'une révision se
  retrouve des deux côtés (test `test_the_api_and_the_snapshot_date_the_same_label_identically`) ;
- **codes** : aucune source ne couvre ⇒ 404 `data_unavailable` (sources
  essayées nommées) ; au moins une source en panne et aucune réponse ⇒ 503.

Le plan de routage devient `["fmp", "yfinance"]` aux États-Unis et
`["yfinance"]` ailleurs (le commentaire « yfinance n'en publie pas » était
faux de la source, vrai de l'accesseur alors branché).

## 3. `/analyst-actions` — une famille neuve, `/analyst-grades` intact

`upgrades_downgrades` est un **historique d'événements datés** ; `grades-
consensus` un **comptage sans date**. Deux données, deux familles — même
raison que la séparation `analyst-estimates` / `recommendations`.
`/analyst-grades` n'est pas touché : `extractAnalystGrades` le lit.

- **Forme propre** (`{items, window}`, snake_case) : FMP `/stable/grades`
  n'a pas été mesuré (pas de clé), on n'imite pas un vocabulaire non vu. Le
  jour où FMP entre, il vient avec son normalizer vers ce contrat.
- **Borné et le disant** : `months` (24, 1-180) puis `limit` (200, 1-500) ;
  `window` porte `rows_in_window`, `rows_served`, `truncated`,
  `rows_available`, `oldest_available`. 500 lignes ≈ 115 Ko, sous le plafond
  MCP par construction.
- `action` traduit sans perte (`up`→`upgrade`, `main`→`maintain`…), code
  inconnu relayé tel quel ; objectifs à 0 ⇒ `null` ; note antérieure vide ⇒
  `null`.
- Brut complet caché, fenêtre appliquée après le cache (les paramètres
  n'entrent pas dans la clé).
- Hors US (RIO.L, AIXA.DE) : refus Yahoo ⇒ 200, `source: "none"`, forme
  complète. Historique vide chez Yahoo ⇒ 200, `source: "yfinance"`, 0 ligne.

## 4. `/price-target` — la médiane

Le repli lit `analyst_price_targets` : `targetMedian` est servi (la v1
affirmait à tort que yfinance ne la publiait pas). `numberOfAnalystOpinions`
vient de `.info` dans le même thread (l'accesseur public le jette) ; son
échec rend `null` sans perdre les cibles. **Le cours (`current`) n'est pas
servi** : caché 12 h, ce serait un prix périmé. Payload caché changé ⇒
namespace `price_target_v2`, et TTL dédié (7 j → 12 h).

## 5. `/growth-estimates` — famille dédiée

Pas dans `/analyst-estimates` : des croissances relatives du titre ET d'une
référence n'ont pas de place dans la forme FMP. Forme propre :
`periods[]` (`period`, `source_period_end`, `stock_trend`, `index_trend`,
`industry_trend`, `sector_trend`, en fraction), `index_symbol`,
`comparisons_available`. **La référence est le S&P 500 (`SP5`) même pour
AIXA.DE et RIO.L** ; le symbole est lu par un second appel (l'accesseur le
jette). Aucune date au jour, aucun recalcul.

## Changements front nécessaires (`finterminal-front`, non faits ici)

Rien ne casse sans eux : `/analyst-grades` est intact, `/price-target` et
`/analyst-estimates` gardent leur forme. Ce qui devient faux ou inexploité :

1. **`src/pages/ticker-tabs/AnalystsTab.jsx`** — `estimatesUnavailableReason`
   parle de « FMP » seul ; le 404 couvre désormais FMP et yfinance, le 503 « une
   source n'a pas répondu ». Afficher `estimates.source`.
2. **`src/lib/api.js`** — commentaires de `fetchTickerAnalystEstimates` (« ne
   sert plus QUE des prévisions FMP ») ; ajouter `ESTIMATE_REVISIONS:
   'estimate-revisions'`, `ANALYST_ACTIONS: 'analyst-actions'`,
   `GROWTH_ESTIMATES: 'growth-estimates'` à `TICKER_FAMILIES`.
3. **`src/utils/tickerData.js` — `extractAnalystEstimatesV2`** : conserver
   `periodLabel`, `reportedCurrency`, `yearAgoEps`, `sourcePeriodEnd`, et la
   `source` de la réponse.
4. **`src/components/analysts/ForwardEstimatesTable.jsx`** — formater les
   montants avec `row.reportedCurrency` (clé yfinance) plutôt qu'avec la devise
   du profil (faux sur RIO.L : GBp contre USD) ; la colonne « Année » lit
   `date.slice(0,4)` — juste, mais AAPL « 2026 » est l'exercice clos en
   septembre 2026 ; les colonnes EBITDA / Résultat net sont vides en
   yfinance (déjà rendues « — »).
5. **`src/hooks/useTickerPriceTarget.js`** — commentaire « `targetMedian` est
   `null` quand yfinance répond » devenu faux ; `PriceTargetCard.jsx` affiche
   déjà `priceTargetMedian`.
6. **Nouveaux composants à créer** (optionnels) : historique des notes
   (`data.items`, avertir si `data.window.truncated`), courbe de révision
   (`data.series[].snapshot_dates` / `values.eps_avg`, une courbe par
   `source` et `stored_symbol`), croissance titre contre `index_symbol`.
7. `RecommendationsGauge.jsx` / `RecommendationsTrend.jsx` : aucun changement
   (ils lisent `/recommendations` et `/analyst-grades`, intacts).

## Points ouverts

- **AIXA capturé deux fois par jour** (`AIXA` et `AIXA.DE`) depuis le
  2026-09-09 par `scripts/snapshot_estimates.py` : le périmètre « positions
  ouvertes » contient les deux formes. À corriger dans le job (hors
  périmètre de ce chantier) ; la route les montre côte à côte.
- **Passage d'exercice d'AAPL** (clôture 27/09, publication ~30/10) : re-sonder
  `nextFiscalYearEnd` et `endDate` de `0y` dans la fenêtre.
- **Le snapshot n'a pas le recoupement `endDate`** : il ancre sur
  `nextFiscalYearEnd` seul. Le lui ajouter demande de toucher le job et son
  payload (`period_end_dates`) — proposé, pas fait.
- **FMP `/stable/grades`** non mesuré : à sonder avec la clé avant de
  l'ajouter à `analyst_actions`.
- **Attribut privé** `Ticker._analysis._earnings_trend` (et `_fetch` pour
  l'indice) : à revérifier à chaque montée de yfinance ; l'absence dégrade
  sans casser.
