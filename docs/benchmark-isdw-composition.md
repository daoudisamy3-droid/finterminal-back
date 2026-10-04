# Composition d'ISDW et écarts sectoriels — les décisions

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
la décision.** Les mesures qui la fondent sont dans
`docs/phase0/benchmark-isdw-composition.md` (2026-10-04), et celles de l'unité
du taux de rotation dans `docs/phase0/benchmark-turnover-unit.md` (2026-10-04,
§3 bis).

**`composition` est en `shape_version` `v2`** depuis le 2026-10-04 :
`holdings_turnover` est passé du nombre nu au bloc qui porte son unité (§3
bis). `sector-gaps` est inchangé, en `v1`.

**Périmètre : BACK UNIQUEMENT.** Le sous-onglet front « Portefeuille ›
Benchmark » est un autre lot. Ce fichier existe donc d'abord pour que le front
s'y branche sans deviner — §1 est son contrat.

**Ce que ce chantier NE fait pas** : aucun DDL, aucune migration, aucune
ingestion, aucun outil MCP nouveau, aucune route hors du préfixe
`/portfolio/benchmark` existant, et aucune modification du plafond
`yfinance<0.3` (décision mesurée, verrouillée par un test).

---

## 1. LE CONTRAT D'API

Deux routes, sous le préfixe du benchmark **déjà existant** — ISDW est déjà le
benchmark du dépôt (`PORTFOLIO_BENCHMARK`, `app/config_portfolio.py`), et
ouvrir un second chemin finirait par déclarer un second benchmark.

| route | lit la base ? | objet |
|---|---|---|
| `GET /api/v1/portfolio/benchmark/composition` | **non** | le FONDS seul |
| `GET /api/v1/portfolio/benchmark/sector-gaps` | oui | le fonds CONTRE le portefeuille |

**Objet métier nu, sans enveloppe** — pas de `{source, data, symbol, family}` :
c'est la forme des endpoints *ticker*, et tous les endpoints `/portfolio/*`
servent à plat. Un test le verrouille.

**200 TOUJOURS.** Jamais 404, jamais 503, même contrat que `/portfolio/benchmark` :
« un symbole de benchmark muet est un défaut de source, pas une ressource
absente ». Deux panneaux du même sous-onglet ne peuvent pas avoir deux
sémantiques d'erreur. Le front ne gère donc qu'un seul chemin : lire
`unavailable_reason`.

### 1.1 `GET /api/v1/portfolio/benchmark/composition`

```json
{
  "shape_version": "v2",
  "source": "yfinance",
  "benchmark_symbol": "ISDW.L",
  "benchmark_currency": "USD",
  "benchmark_name": "iShares MSCI World Islamic UCITS ETF USD",
  "benchmark_rationale": "MSCI World Islamic, USD, 4 708 séances depuis 2008 …",
  "as_of": "2026-10-04T12:00:00+00:00",
  "unavailable_reason": null,

  "fund_overview": {
    "family": "BlackRock Asset Management Ireland - ETF",
    "legal_type": "Exchange Traded Fund",
    "category_name": null,
    "description": null
  },

  "top_holdings": {
    "holdings": [
      {"symbol": "MSFT", "name": "Microsoft Corp",
       "weight": 0.1376309, "weight_pct": 13.76309}
    ],
    "count": 10,
    "weight_covered": 0.364319801,
    "weight_not_covered": 0.635680199,
    "is_complete_portfolio": false,
    "note": "Les 10 PREMIÈRES lignes du fonds, pas sa composition. …"
  },

  "sector_weightings": {
    "taxonomy": "yahoo_fund_sector",
    "weights": {"technology": 0.4351, "financial_services": 0.0, "…": 0.0},
    "count": 11,
    "sum": 1.000000004,
    "sums_to_one": true,
    "sum_tolerance": 1e-06,
    "zero_weight_sectors": ["financial_services"],
    "note": "Référentiel Yahoo, DISTINCT du gics_sector_level_1 du portefeuille. …"
  },

  "fees": {
    "expense_ratio": 0.006,
    "expense_ratio_pct": 0.6,
    "unit": "fraction",
    "source": "yfinance.funds_data.fund_operations:Annual Report Expense Ratio",
    "note": "FRACTION : 0,006 = 0,60 %. …"
  },

  "asset_classes": {
    "weights": {"cash_position": 0.0032, "stock_position": 0.9968,
                "bond_position": 0.0, "preferred_position": 0.0,
                "convertible_position": 0.0, "other_position": 0.0},
    "sum": 1.0
  },

  "holdings_turnover": {
    "turnover": 0.32950002,
    "turnover_pct": 32.950002,
    "unit": "fraction",
    "source": "yfinance.funds_data.fund_operations:Annual Holdings Turnover",
    "note": "FRACTION : 0,3295 = 32,95 % … et elle n'est PAS bornée par 1 …"
  },
  "refused_fields": {"net_assets": "…", "price_earnings": "…", "…": "…"},
  "caveats": ["…", "…"]
}
```

### 1.2 `GET /api/v1/portfolio/benchmark/sector-gaps`

```json
{
  "shape_version": "v1",
  "source": "yfinance",
  "benchmark_symbol": "ISDW.L",
  "basis": "current_value_eur",
  "portfolio_taxonomy": "gics_sector_level_1",
  "benchmark_taxonomy": "yahoo_fund_sector",
  "sector_mapping_rule": "explicit_table_yahoo_fund_sector_to_gics_sector_level_1",
  "valuation_date": "2026-10-02",
  "as_of": "2026-10-04T12:00:00+00:00",
  "unavailable_reason": null,

  "gaps": [
    {"sector": "Information Technology",
     "benchmark_sector_key": "technology",
     "portfolio_pct": 0.47517896696002004,
     "benchmark_pct": 0.4351,
     "gap_pct": 0.040078966960020035,
     "portfolio_value_eur": 148.16271043894304,
     "portfolio_lines": 3}
  ],

  "portfolio_unknown_sector": {
    "value_eur": 0.0, "pct": 0.0, "lines": 0, "tickers": [],
    "benchmark_counterpart": null
  },

  "unmapped": {
    "benchmark_sector_keys": [], "benchmark_weight_unmapped": 0.0,
    "portfolio_sectors": [], "portfolio_weight_unmapped": 0.0
  },

  "totals": {
    "portfolio_mapped_pct": 1.0,
    "portfolio_unknown_pct": 0.0,
    "benchmark_pct": 1.000000004,
    "gap_sum_pct": -4.000000108916879e-09,
    "gap_sum_closes": true,
    "tolerance": 1e-06
  },
  "note": "Écart de poids sectoriel, en parts de 1. Positif = le portefeuille pèse PLUS …",
  "caveats": ["…"]
}
```

`gaps` porte **toujours les 11 secteurs GICS**, triés par libellé — ordre
stable d'un appel à l'autre.

### 1.3 Les champs NULLABLES, et POURQUOI

Le front n'a pas à deviner ce qui peut manquer ni ce que `null` y signifie.

| champ | `null` quand | ce que `null` dit — et ce qu'il ne dit PAS |
|---|---|---|
| `fund_overview.description` | **toujours, aujourd'hui** | L'amont rend la chaîne VIDE. Normalisée en `null` (règle `clean_sector`) : une chaîne vide s'afficherait comme un libellé blanc et se concaténerait sans bruit. **Ne pas remplir avec `longName`.** |
| `fund_overview.category_name` | **toujours, aujourd'hui** | `categoryName` est `null` à la source, et `.info.category` aussi. Deux témoins concordants : le fonds n'est pas catégorisé chez Yahoo. |
| `fund_overview.family`, `legal_type` | source muette | Renseignés sur ISDW. |
| `fees.expense_ratio` / `_pct` | ratio non publié | **Un fonds sans ratio publié n'a pas des frais nuls.** Jamais `0.0` par défaut. `unit` et `source` restent remplis : ils décrivent le CHAMP, pas la valeur. |
| `top_holdings.weight_covered` / `_not_covered` | aucune ligne servie | `holdings: []` et `count: 0` en même temps. |
| `holdings.name` | nom absent | `symbol` est, lui, toujours présent. |
| `holdings_turnover.turnover` / `_pct` | rotation non publiée | **Un fonds sans rotation publiée n'a pas une rotation nulle.** Jamais `0.0` par défaut. `unit` et `source` restent remplis : ils décrivent le CHAMP, pas la valeur — exactement comme `fees`. Mesuré : les 9 fonds communs du relevé rendent `null` sur cette ligne de `fund_operations`. |
| `sector_weightings.sum` / `sums_to_one` | `weights` vide | `{}` + `sum: null` ≠ « tous les poids à zéro ». |
| `asset_classes.sum` | `weights` vide | idem. |
| `gaps[].benchmark_pct` et `gap_pct` | le secteur GICS n'a pas de poids amont | Ne peut arriver que si la source cesse de servir une des 11 clés. **`gap_pct: null` n'est jamais 0** : l'un des deux termes manque. |
| `gaps[].portfolio_pct` | **jamais** | `0.0` est un zéro MESURÉ (§4). |
| `portfolio_unknown_sector.pct` | aucune ligne valorisée | Alors `unavailable_reason` vaut `no_portfolio_sector_exposure` et `gaps` est `[]`. |
| `totals.gap_sum_pct` / `gap_sum_closes` | `unavailable_reason` non nul | Les deux ensemble, jamais l'un sans l'autre. |
| `valuation_date` | pas de date de prix lisible | Vient de `/summary` (`priced_valuation_date`). |

**Deux champs ne sont JAMAIS `null`** et le front peut s'y appuyer :
`benchmark_symbol`, et les champs de STRUCTURE (`gaps`, `holdings`, `weights`,
`totals`, `caveats`, `refused_fields`) qui existent même vides. C'est la
discipline de `points`/`sessions` dans `portfolio_benchmark` : un champ qui
apparaît et disparaît force à tester sa présence avant sa valeur, et c'est là
que naissent les `?? 0`.

### 1.4 Les `unavailable_reason`, et ce que le front en fait

| valeur | cause mesurée | ce que l'écran dit |
|---|---|---|
| `null` | tout va bien | — |
| `not_a_fund` | le symbole répond, ce n'est pas un fonds | défaut de CONFIGURATION, pas de donnée |
| `symbol_not_found` | HTTP 404 chez la source | le symbole n'existe pas |
| `source_unavailable` | 429, 5xx, panne réseau | passager ; un réessai a du sens |
| `no_benchmark_sector_weightings` | fonds servi, poids sectoriels absents | seul l'écart sectoriel est touché |
| `no_portfolio_sector_exposure` | aucune ligne de portefeuille valorisée | `sector-gaps` seulement |

`not_a_fund` et `source_unavailable` sont distincts **exprès** : seul le second
mérite un réessai. Les confondre ferait retenter trois fois (React Query) une
réponse figée.

---

## 2. ARBITRAGE — la correspondance des deux nomenclatures sectorielles

**C'est l'arbitrage central de ce chantier.**

Le fonds est classé par Yahoo : **11 clés snake_case anglaises**. Le
portefeuille est classé par `universe.sector`, c'est-à-dire **GICS niveau 1**,
11 libellés capitalisés (`SECTOR_TAXONOMY = "gics_sector_level_1"`). Les deux
font 11, et aucune clé n'est égale à sa valeur.

**Décision : une table EXPLICITE, `YAHOO_TO_GICS`, bijective 11↔11**, écrite à
la main dans `app/services/benchmark_composition.py`, vérifiée dans les deux
sens par test, et confrontée par un test `network` aux clés que la source sert
réellement.

**Pourquoi pas un rapprochement de chaînes.** Mesuré : la règle « minuscules,
souligné → espace » ne rapproche correctement que **4 paires sur 11**. Elle en
rate 7, de trois façons — un mot de plus (`technology` → Information
Technology), un mot de moins (`basic_materials` → Materials,
`financial_services` → Financials), un synonyme (`consumer_cyclical` → Consumer
Discretionary, `consumer_defensive` → Consumer Staples), une césure absente
(`realestate` → Real Estate, `healthcare` → Health Care).

**Quatre sur onze est pire qu'aucune correspondance.** Les sept poids ratés
tombent hors du total, l'écart sectoriel somme quand même presque à zéro, et il
se lit donc comme juste. `test_string_matching_would_get_SEVEN_of_eleven_pairs_WRONG`
rejoue l'heuristique et épingle les sept.

**La limite de la table, servie dans `caveats`.** Elle rapproche des
**libellés**, pas des **constituants**. Yahoo et GICS ne classent pas chaque
société identiquement, et **aucune mesure du dépôt ne quantifie ce désaccord** :
il faudrait la liste complète des constituants d'ISDW classés dans les deux
référentiels, quand `top_holdings` n'en expose que 10 — 36,43 % du fonds.
L'écart servi est donc un écart entre deux classifications. C'est une limite
nommée, pas un défaut caché, et elle ne se referme pas par un effort de code :
elle demanderait une source de constituants que le dépôt n'a pas.

**Un secteur non rapproché ne s'additionne pas : il se nomme.** Une clé amont
inconnue va dans `unmapped.benchmark_sector_keys` **avec son poids**, et
`gap_sum_closes` tombe à `false`. Symétriquement pour un libellé de
portefeuille hors taxonomie (`unmapped.portfolio_sectors`) — vide aujourd'hui,
le poste existe pour le jour où un rafraîchissement d'univers en produira un.

---

## 3. ARBITRAGE — les frais : une source, une unité, un test

**Les frais ne sont pas là où l'arborescence les croyait.** `fund_overview` ne
porte que trois clés et **`feesExpensesInvestment` est ABSENTE**.

Ils existent à **deux endroits, dans deux unités différentes** :

| source | champ | valeur | unité |
|---|---|---|---|
| `funds_data.fund_operations` | `Annual Report Expense Ratio` | **0.006** | **fraction** |
| `Ticker.info` | `netExpenseRatio` | **0.6** | **pourcentage** |

`0.006 * 100 == 0.6` exactement. Les deux disent **0,60 %** : deux témoins qui
concordent, à condition de ne jamais les additionner ni les confondre.

**Décision : la source servie est `fund_operations`, en FRACTION.** Trois
raisons, par ordre de force :

1. **C'est le même appel réseau** que les poids sectoriels et les positions.
   Le second témoin coûterait un appel de plus pour la même valeur dans une
   unité de plus — donc une occasion de les confondre, gratuitement.
2. **`.info` a le mode de panne dégradé**, mesuré : sur un symbole inconnu il
   lève `AttributeError: 'NoneType' object has no attribute 'text'` et le 404
   ne survit que dans `__context__`. `funds_data` lève l'`HTTPError`
   directement (§5).
3. **`.info` ne porte qu'UN témoin de frais**, et c'est celui en pourcentage :
   `.info["annualReportExpenseRatio"]` vaut `null` sur ISDW.

**L'unité est épinglée de quatre façons**, parce que c'est exactement la classe
de défaut que le dépôt a déjà payée sur `GBp` ×100 et sur la capitalisation sans
unité :

- `fees.unit: "fraction"` est servi ;
- `fees.expense_ratio_pct` est servi À CÔTÉ, pour que le front n'ait pas à
  multiplier par 100 en espérant avoir deviné ;
- `fees.source` NOMME la ligne exacte dont la valeur vient — c'est elle qui
  fixe l'unité ;
- `test_the_expense_ratio_is_served_as_a_FRACTION_and_the_unit_is_pinned`
  verrouille les quatre, et rejoue `0.006 * 100 == 0.6`.

**`expense_ratio: null` n'est jamais `0.0`.** Un fonds sans ratio publié n'a pas
des frais nuls.

---

## 3 bis. ARBITRAGE — le taux de rotation : l'unité, mesurée sur 24 fonds

**Ajouté le 2026-10-04.** Mesures :
`docs/phase0/benchmark-turnover-unit.md`.

**Le défaut corrigé.** `holdings_turnover` était servi en **nombre nu**, sans
`unit`, à côté d'un bloc `fees` qui en portait un. Rien ne disait si
`0.32950002` valait **32,95 %** ou **0,33 %**. Le front a dû le rendre en
nombre nu avec la mention « servie sans unité déclarée ». **Même classe de
défaut que la capitalisation servie sans unité, déjà payée dans ce dépôt.**

**Décision : `unit: "fraction"`.** `0.32950002` = **32,95 %**. Le même mot
d'unité que `fees`, délibérément : une seconde convention pour la même échelle
serait un piège de plus.

### 3 bis.1 Ce qui tranche n'est PAS un second témoin — il n'y en a pas

Pour les frais, le même fait existe en **deux unités sur le même symbole**
(`0.006` contre `0.6`). **Mesuré : ce n'est pas le cas de la rotation.**

```
ISDW.L .info["annualHoldingsTurnover"]  ->  <ABSENT>
```

Et le partage est systématique sur les 24 fonds relevés : les **15 ETF**
servent la ligne `fund_operations` et n'ont pas la clé `.info` ; les **9 fonds
communs** ont la clé `.info` et rendent `<NA>` sur la ligne `fund_operations`.
**Aucun symbole ne porte les deux**, donc aucune confrontation à facteur 100
n'est possible sur un même fonds.

### 3 bis.2 C'est la comparaison INTER-FONDS qui tranche, et elle est sans appel

Sur la **même ligne**, `fund_operations:Annual Holdings Turnover` :

| fonds | servi | lu en fraction | lu en pourcentage |
|---|---:|---|---|
| VOO (S&P 500) | 0.02 | 2 %/an — ce que Vanguard publie | 0,02 %/an — titres gardés **5 000 ans** |
| ISDW.L | 0.32950002 | 32,95 % | 0,33 % |
| KMLM | **2.51** | 251 % | 2,51 % |
| BOND (PIMCO) | **4.35** | 435 % | 4,35 % |
| BIL (T-Bill 1-3 mois) | **6.35** | 635 % | 6,35 % — **impossible** : la maturité impose ≥ 4 renouvellements/an |

**Trois fonds dépassent 1.** La grandeur n'est donc **pas une part de 1**, et
la colonne `Category Average` de `Intermediate Core-Plus Bond` le confirme sans
passer par un seul fonds : elle vaut **1.6444**. Une *moyenne* de catégorie à
1,64 interdit une échelle plafonnée à 1.

**Et la lecture en pourcentage meurt aux deux bouts** : impossible sur BIL,
absurde sur VOO. Reste la fraction.

**Témoin interne, même DataFrame** : la ligne voisine
`Annual Report Expense Ratio` vaut `0.000945` sur SPY — dont les frais publiés
sont `0,0945 %`. La DataFrame entière est en fractions, une seule convention.

### 3 bis.3 Ce que le payload sert, sur le modèle EXACT de `fees`

- `holdings_turnover.turnover` — la valeur, telle que mesurée ;
- `holdings_turnover.turnover_pct` — **à côté**, comme `expense_ratio_pct` ;
- `holdings_turnover.unit: "fraction"` ;
- `holdings_turnover.source` — **la ligne exacte** nommée, c'est elle qui fixe
  l'unité ;
- `holdings_turnover.note` — dit les deux choses qu'on ne peut pas deviner.

**`unit` et `source` restent remplis quand `turnover` est `null`**, y compris
dans le squelette d'`unavailable()` : ils décrivent le CHAMP, pas la valeur.
Et **`turnover: null` n'est jamais `0.0`** — un fonds sans rotation publiée n'a
pas une rotation nulle.

### 3 bis.4 La fraction n'est PAS bornée par 1, et la `note` le dit

Mesuré jusqu'à **6,35**. **Aucun invariant ne peut exiger `<= 1`** sur ce
champ, ni côté back, ni côté front. C'est la même discipline que la somme
sectorielle à `1.000000004` : une borne qui a l'air évidente et que la vraie
donnée franchit. La `note` servie porte le 6,35 pour que le prochain lecteur
n'ait pas à le redécouvrir.

### 3 bis.5 `shape_version` passe à `v2` — et c'est une RUPTURE pour le front

`holdings_turnover` était un `float`, il devient un objet. **Un scalaire et un
objet ne se lisent pas de la même façon**, et `shape_version` existe
exactement pour signaler cela. Le front doit lire
`holdings_turnover.turnover_pct` (ou `.turnover` avec `.unit`) au lieu du
scalaire, et peut retirer la mention « servie sans unité déclarée ».

C'est le seul champ de `composition` dont la forme change ; `sector-gaps` est
intact et reste en `v1`.

### 3 bis.6 Pourquoi pas `unit: null` avec une raison nommée

Parce que la mesure tranche. Servir un refus quand la donnée répond serait se
couvrir, pas être prudent — et le dépôt distingue les deux. La règle « un champ
qu'on ne sait pas remplir reste `null` avec sa raison » reste entière : elle ne
s'applique pas ici.

---

## 4. ARBITRAGE — l'écart sectoriel énumère les ONZE secteurs

**Décision : `gaps` porte toujours les 11 secteurs GICS**, y compris les sept
que le portefeuille ne détient pas (`portfolio_pct: 0.0`) et celui où le
benchmark est à zéro (`financial_services`).

**C'est un écart assumé avec `by_sector` de `/summary`**, qui n'énumère que les
secteurs présents, et dont `docs/sector-exposure.md` §4 dit « un secteur absent
n'est jamais un secteur vide ». Les deux règles sont justes dans leur contexte :

- `by_sector` décrit **une** répartition. Un secteur absent n'y a pas de poids
  à montrer ;
- `gaps` compare **deux** répartitions. Le dénominateur du portefeuille est
  connu (311,80 € mesuré), et aucun euro n'est placé en Industrials : c'est un
  **zéro mesuré**, et l'écart contre les 13,02 % du fonds est parfaitement
  défini. C'est aussi la seule lecture qui fait fermer la somme.

Le cas où ce n'est PAS un zéro mesuré est traité à part : si `total_eur` est
`null` (aucune ligne valorisée), la route refuse avec
`no_portfolio_sector_exposure` et `gaps: []`. Servir onze écarts égaux au
benchmark affirmerait que le portefeuille ne détient rien, quand on ignore
seulement ce qu'il vaut.

### 4.1 Une ligne sans secteur connu ne disparaît pas

Elle va dans `portfolio_unknown_sector` — **hors des onze**, jamais un douzième
secteur. Même règle qu'au §4 de `docs/sector-exposure.md`, et les deux fautes
symétriques restent interdites : la répartir au prorata inventerait une
exposition que personne n'a mesurée, la retirer du total gonflerait toutes les
autres parts.

Conséquence assumée : **l'écart ne ferme pas à zéro dès que l'inconnu est non
nul.** C'est volontaire, et c'est dit — un écart qui fermerait quand même aurait
jeté une ligne en silence. `benchmark_counterpart: null` dit en prime qu'aucun
poids du fonds ne répond à ce poste : « inconnu » n'est pas un secteur du
référentiel Yahoo.

Mesuré sur le portefeuille réel au 2026-10-04 : l'inconnu vaut **0 €** (6/6
lignes classées), donc l'écart ferme. Le poste est vide là où on le regarderait
en premier — raison de plus pour le câbler maintenant.

### 4.2 L'identité de clôture est VÉRIFIABLE, pas affirmée

`totals` sert les trois termes plutôt qu'un booléen seul :

```
gap_sum_pct = portfolio_mapped_pct − benchmark_pct
```

avec `benchmark_pct = 1.000000004` et non 1 (§6). Mesuré au 2026-10-04 :
`1.0 − 1.000000004 = −4.0e-9`, et `gap_sum_closes: true`.

`gap_sum_closes` est `false` dès que l'une des trois causes nommées est
présente : une clé amont non rapprochée, un libellé de portefeuille hors
taxonomie, ou un inconnu non nul. Le front n'a donc jamais à deviner pourquoi
une somme ne tombe pas juste.

---

## 5. ARBITRAGE — la garde, et le faux vert ORDRE-DÉPENDANT

`funds_data` sur un non-fonds ne se devine pas. Trois comportements mesurés,
tous différents :

| cas | signature | classification |
|---|---|---|
| fonds | les 9 attributs répondent | — |
| action ordinaire | `YFDataException "No Fund data found."` ← `KeyError('topHoldings')`, **aucun statut HTTP** | `NotAFundError` |
| symbole inconnu | `curl_cffi HTTPError "HTTP Error 404: "` **au premier maillon** | `TickerNotFoundError`, via `_http_status` |

**`_http_status` est RÉUTILISÉ, pas réécrit** : `funds_data` n'a pas le
gestionnaire d'erreur cassé de `.info` et de `.calendar`, et lève une vraie
`HTTPError`. Le 404 est donc trouvé au premier tour de boucle, et
`_classify_error` en fait un `TickerNotFoundError` sans un caractère de code
nouveau.

**`NotAFundError` est une classe nouvelle, et il en fallait une.** Déroulé à la
lettre, `_classify_error` sur la chaîne de MSFT rend
`SourceUnavailableError` → **503** : `_http_status` rend `None`, et « no fund
data found » ne contient ni `"not found"` ni `"no data found"`. Un 503 serait
faux — Yahoo a répondu, correctement, « ce n'est pas un fonds » — et pousserait
le front à retenter trois fois une réponse figée. C'est le raisonnement qui a
déjà fixé le 404 de `_require_us_coverage`. La classification a donc lieu
**avant** de déléguer, dans `_classify_funds_error`, sur le couple mesuré
(`YFDataException` + `KeyError('topHoldings')`), et tout le reste part dans
`_classify_error` inchangé.

### 5.1 LE FAUX VERT, et c'est le plus vicieux du chantier

**`funds_data.description` lève au PREMIER accès et rend le
`longBusinessSummary` de l'ACTION à tout accès ultérieur**, dès qu'un autre
attribut a été touché entre-temps. Mesuré sur MSFT, trois séquences :

```
description seule, en premier          -> LÈVE
sector_weightings PUIS description     -> description REND le résumé Microsoft
description, sector_weightings, desc.  -> LÈVE, LÈVE, puis REND
```

C'est la pire forme possible : **un réessai réussit avec la mauvaise donnée.**
Un `try/except` qui retenterait une fois — le réflexe le plus banal sur une
source réseau — déclarerait MSFT « fonds valide avec description », servirait un
texte d'entreprise dans un panneau de composition d'ETF, et le ferait de façon
**intermittente**, donc imputable au réseau. Même famille que `?mic=BVMF` seul
(492 BDR rendues sans que rien ne dise qu'elles n'étaient pas des actions
brésiliennes) et que B3 qui ne disait jamais « inconnu ».

**Décision : la sonde est `FUND_PROBE_ATTRIBUTE = "sector_weightings"`**, qui
lève à TOUS les accès, et qui est aussi le champ dont l'écart sectoriel a
réellement besoin — la sonde et la donnée sont la même lecture, donc elles ne
peuvent pas diverger. `description` est listée dans
`PROBE_REJECTED_ATTRIBUTES`, un test unitaire interdit qu'elle devienne la
sonde, et un test `network` rejoue les trois séquences.

**`t.funds_data` ne lève jamais à la construction**, ce qui interdit de garder
sur l'accès à l'attribut lui-même.

**Discriminant alternatif mesuré mais NON retenu** : `info["quoteType"]` est
fiable (`"ETF"` sur ISDW, `"EQUITY"` sur MSFT). Il coûte un second appel réseau,
au mode de panne dégradé, pour une information que `funds_data` donne déjà.

---

## 6. Ce que le payload REFUSE de servir, et la mesure qui le justifie

`refused_fields` nomme chaque refus **avec sa mesure** : un refus muet est
indiscernable d'un oubli. Un test exige que chaque raison cite un nombre.

| champ refusé | la mesure |
|---|---|
| `net_assets` | `fund_operations` rend **220 805,7** et sa colonne `Category Average` **RÉPÈTE cette valeur à l'identique**, alors qu'elle est `null` sur les deux autres lignes : un « average de catégorie » exactement égal au fonds n'est pas une moyenne. `.info.netAssets` rend **1 621 580 930,0** pour la même grandeur, soit un facteur ~7 345 qui n'est ni 1 000 ni un change. **Et `.info` se contredit** : `totalAssets` = 1 621 580 928, 2 unités de moins. Aucun des deux témoins n'est servi. |
| `price_earnings` | **0,03911**. Un P/E de 0,039 n'existe pas pour un fonds actions ; `1/0,03911 = 25,6` serait plausible, donc la valeur est *vraisemblablement* inversée ou mal mise à l'échelle en amont. *Vraisemblablement*, sans mesure qui le démontre. La servir inversée serait inventer ; la servir sous son nom serait servir un faux. |
| `price_book`, `price_sales`, `price_cashflow` | 0,25421 · 0,35337 · 0,06201 — même forme, mêmes inverses plausibles (3,93 · 2,83 · 16,1). |
| `median_market_cap`, `earnings_growth_3y` | `null` sur les deux colonnes. |
| `category_average` | `null` sur 9 des 10 lignes mesurées, et répète la valeur du fonds sur la 10e. |

**Pas dans `refused_fields`, parce que ce n'est pas un refus** : `bond_holdings`
(Duration/Maturity/Credit Quality tous `null`) et `bond_ratings`
(`{us_government: 0.0}`). `asset_classes` mesure `bondPosition 0.0` — un fonds
99,68 % actions n'a pas de duration. Absents du payload, et **non comptés comme
manquants**.

**`financial_services: 0.0` est servi, et c'est un ZÉRO MESURÉ**, cohérent avec
le filtre AAOIFI du fonds. Il est nommé dans `zero_weight_sectors` : omettre la
clé laisserait lire « pas mesuré » là où la mesure dit « zéro ».

---

## 7. Deux mesures qui CONTREDISENT le brief d'instruction

Servies, pas tues.

1. **Les poids sectoriels ne somment pas exactement à 1,0000** mais à
   **1,000000004** : `healthcare` vaut `0.122600004`, signature d'un `float32`
   élargi en amont. Un invariant écrit sur l'égalité exacte aurait échoué sur la
   vraie donnée. D'où `WEIGHT_SUM_TOLERANCE = 1e-6` — 250 fois l'écart mesuré
   (4e-9), et très en dessous du moindre poids réel (`communication_services`,
   0,0022). `sum` est servi tel quel plutôt qu'arrondi en silence, et
   `sums_to_one` dit si la tolérance tient.

2. **La colonne `Category Average` de `fund_operations` n'est pas « suspecte sur
   `Annual Holdings Turnover` »** : elle y vaut **`null`**. Elle ne répète la
   valeur du fonds que sur `Total Net Assets`. Cela **renforce** le diagnostic
   d'artefact sur cette ligne précise au lieu de le diluer sur trois.

   **CORRECTION du 2026-10-04**, et elle porte sur ce que ce point avait
   généralisé. Le `null` ci-dessus est vrai d'**ISDW.L**, pas de la colonne :
   remesurée sur 15 ETF, `Category Average` est **renseignée sur la ligne
   `Annual Holdings Turnover` de 12 d'entre eux** (`0.9461` pour les trois
   `Large Blend` SPY/VOO/VTI, `1.6444` pour `Intermediate Core-Plus Bond`).
   **Ce qui la vide sur ISDW.L, c'est que ce fonds n'a AUCUNE catégorie chez
   Yahoo** — déjà mesuré par ailleurs (`categoryName` nul, `.info.category`
   absent, §1.3). Sans catégorie, pas de moyenne de catégorie.

   **La décision ne change pas** : la colonne reste non lue, et le diagnostic
   d'artefact sur `Total Net Assets` est même **renforcé** — la colonne se
   révèle capable de servir de vraies moyennes, ce qui rend d'autant plus
   anormal qu'elle recopie le fonds à l'identique sur cette seule ligne. Seul
   le **motif servi** dans `refused_fields["category_average"]` a été corrigé,
   pour ne plus imputer à la colonne un vide qui vient du fonds. Mesures :
   `docs/phase0/benchmark-turnover-unit.md` §4.

Et un point qui l'étend : **`.info` se contredit sur l'encours** (§6), ce qui
achève d'écarter l'encours des deux côtés. Le brief suggérait « si tu veux
servir un encours, sers celui de `.info` » : la mesure dit que `.info` n'en a
pas un, il en a deux.

Enfin, une mesure plus dure que le brief : le faux vert de `description` est
**ordre-dépendant** (§5.1), pas simplement présent.

---

## 8. Coût, cache et dégradation

**Un seul appel réseau par panneau**, et c'est le même : `funds_data`. Le TTL est
`CACHE_TTL["fund_composition"] = 86400` (24 h) — le TTL se cale sur la
fréquence de CHANGEMENT, BlackRock publiant le portefeuille d'ISDW
mensuellement et le ratio de frais changeant au mieux une fois l'an. **Pas les
7 jours de `fundamentals`** : un rééquilibrage mensuel resterait invisible un
quart du mois.

`/benchmark/composition` **ne touche pas la base** : il ne décrit que le fonds,
donc il répond `DATABASE_URL` absente. `/benchmark/sector-gaps` lit
`/portfolio/summary` — donc une requête SQL de plus, celle de `load_sector_map`
déjà émise, et **aucun appel réseau de plus** que `/summary`.

**L'exposition sectorielle du portefeuille est LUE, jamais recalculée.**
`compute_sector_exposure` la produit déjà avec sa base `current_value_eur`, sa
part `unknown` et son compte de lignes. Deux calculs de la même règle finissent
par diverger, et deux panneaux du même sous-onglet afficheraient alors deux
poids pour le même secteur — la leçon des chaînes de sources
d'`earnings_routes` et de `/peers` appelée plutôt que réimplémentée. Un test le
vérifie en construisant l'exposition par la fonction du dépôt et en la passant
telle quelle à l'écart.

---

## 9. AUCUN CONSEIL — et c'est verrouillé

Un écart sectoriel **se mesure, il ne se recommande pas.** Le signe porte toute
l'information (positif = le portefeuille pèse plus que le fonds) et il est
expliqué dans `note` plutôt que requalifié par un libellé que le front
afficherait tel quel.

**Il n'y a volontairement aucun champ `direction`, `verdict`, `status`,
`severity`, `alert`, `threshold` ni `rating`** — un `direction: "under"` serait
une pure reformulation du signe qui introduirait dans le payload le vocabulaire
qu'on refuse. Un test paramétré sur 18 mots (`sous-exposé`, `à renforcer`,
`overweight`, `underweight`, `opportunité`, `attractif`…) verrouille leur
absence des **deux** payloads, `caveats` et `notes` compris.

La classification du portefeuille vient de `universe.sector` (FinanceDatabase),
**approximée par la communauté** — la ligne que le docstring de `Universe` trace
déjà : elle peut pondérer un camembert, elle n'alimente aucun signal, aucun
calcul de risque, aucun verdict.

---

## 10. Ce qui n'est PAS fait

- **Aucun outil MCP nouveau.** Les deux panneaux sont du HTTP ; un outil MCP
  serait un autre arbitrage (plafond de payload, description-garantie).
- **Aucune composition complète du fonds.** `top_holdings` sert 10 lignes sur
  36,43 % ; la liste complète demanderait le fichier de constituants de
  BlackRock, hors source actuelle.
- **Aucun écart de POSITION** (ligne à ligne contre les 10 premières du fonds).
  Comparer 6 lignes de portefeuille à 10 lignes couvrant 36 % d'un fonds
  produirait un écart dont le dénominateur n'est pas le fonds. Non instruit.
- **Aucune réconciliation des constituants entre Yahoo et GICS** (§2) : elle
  demanderait une source que le dépôt n'a pas.
- **Aucun encours, aucun multiple de valorisation** (§6).
- **Aucun historique** : `funds_data` ne sert qu'un instantané, et Yahoo n'en
  publie pas la série. Un écart sectoriel daté d'hier n'existe pas.
