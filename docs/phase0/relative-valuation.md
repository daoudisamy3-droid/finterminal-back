# Phase 0 — « cher ou pas cher » (mesures du 2026-09-18)

Mesures qui justifient `app/services/relative_valuation.py`,
`app/services/relative_value.py`, `app/services/sec_frames.py`, le concept
`share_issuance_proceeds` ajouté à `xbrl_facts` (v6) et les trois routes
`/shareholder-returns`, `/valuation-bands`, `/relative-valuation`. La décision
est dans `docs/relative-valuation.md`. **Ce document ne se réécrit pas : une
mesure se date.**

## 0. Méthode

- **Panel de 50 émetteurs**, 30 déposants domestiques (10-K) et 20 déposants
  privés étrangers (20-F), choisis pour couvrir les deux taxonomies, les six
  devises de présentation rencontrées et les quatre secteurs les plus
  atypiques (banques, REIT, énergie, pharmacie) :

  ```
  AAPL MSFT XOM KO JNJ PG CVX WMT HD PEP MRK ABBV T VZ IBM CAT MMM LMT UNP MCD
  EOG GE JPM BAC NEE O PLD INTC CSCO ORCL
  RIO BHP SHEL BP TM SNY AZN NVS UL DEO ASML SAP TTE EQNR VOD BTI HSBC ING E MUFG
  ```

  Chaque émetteur : `EDGARService.get_fundamentals_long` (companyfacts SEC,
  `SEC_LIMITER` + User-Agent) et `YFinanceService.get_info` pour la devise de
  cotation. Cache désactivé (`REDIS_URL` absente) : tous les chiffres sont des
  appels réels.
- **Cadres `frames`** : `https://data.sec.gov/api/xbrl/frames/...`, mêmes
  en-têtes, une requête toutes les 250 ms.
- **Tailles de payload** : `len(json.dumps(payload).encode())` sur 20
  émetteurs à historique long.

---

## 1. Le nombre d'actions — quatre candidats, deux retenus

C'est l'arbitrage le plus lourd du chantier : tout le bloc 2 en dépend.

| concept | type XBRL | ce qu'il mesure | émetteurs du panel avec ≥ 1 point |
|---|---|---|---|
| `shares_outstanding_end` (`CommonStockSharesOutstanding`) | instantané | actions en circulation à la clôture | **25 / 50** |
| `shares_outstanding_diluted` | durée | moyenne pondérée diluée de l'exercice | 47 / 50 |
| `shares_outstanding_basic` | durée | moyenne pondérée de base | 48 / 50 |
| page de garde `dei` | instantané | actions à la **date du dépôt** | non mesuré, écarté d'emblée |

**Les 25 émetteurs sans aucun point `shares_outstanding_end`** incluent dix
grandes capitalisations américaines parfaitement ordinaires : KO, JNJ, PG, CVX,
PEP, MRK, ABBV, T, VZ, MCD. Ce sont les mêmes que `docs/quality-scores.md`
nomme comme privés de l'Altman Z d'origine — le trou n'est pas nouveau, c'est
son coût qui change : un émetteur sans Altman Z garde huit autres scores, un
émetteur sans capitalisation n'a **aucun** multiple.

**Décision : deux concepts, deux emplois, tous deux nommés dans la réponse.**

- **Dilution → `shares_outstanding_diluted`** (repli sur `…_basic` au niveau de
  la série entière). C'est le dénominateur du BPA, donc la grandeur qui dilue
  réellement l'actionnaire.
- **Capitalisation → `shares_outstanding_end`**, sauf quand il couvre **moins
  de la moitié** des exercices couverts par la moyenne diluée. Sur les 30
  émetteurs US du panel, le repli ne se déclenche que deux fois :

  | émetteur | `…_end` | `…_diluted` | base servie |
  |---|---|---|---|
  | WMT | 4 | 19 | diluée |
  | EOG | 6 | 19 | diluée |
  | LMT | 14 | 18 | clôture |
  | NEE | 16 | 19 | clôture |
  | AAPL | 18 | 19 | clôture |
  | KO, JNJ, PG, CVX, PEP, MRK, ABBV, T, VZ, MCD | 0 | 18-19 | diluée |

  Sans le seuil, Walmart aurait servi une bande de **4 points** au lieu de 19 —
  et des quartiles sur 4 points décrivent une autre période que les séries
  affichées à côté. Avec lui, AAPL, LMT et NEE restent sur exactement la même
  base que l'Altman Z de `/quality`.

**L'écart entre les deux bases** est celui des rachats de l'exercice : 1,57 %
sur AAPL FY2025 (15 004 697 milliers de moyenne diluée contre 14 773 260
milliers à la clôture), 0,16 % sur KO FY2025. Ce n'est pas la même grandeur,
d'où `market_value_share_basis` servi en tête de payload **et** `shares_basis`
dans chaque bloc de capitalisation.

**La page de garde `dei` reste écartée** pour la raison déjà écrite dans
`quality-scores.md` : elle est datée du dépôt, pas de la clôture, et ne se
marie donc avec aucun des deux prix qu'on sait dater.

---

## 2. Le type de déposant — un détecteur mesuré, 50/50

`quality.py` lit la forme du seul point `shares_outstanding_end`. C'est
correct pour son usage (ce point est justement ce dont l'Altman Z a besoin),
mais **inutilisable ici** : les 25 émetteurs sans ce concept sortiraient tous
« forme inconnue », donc traités comme des déposants étrangers.

Détecteur retenu : **la forme la plus fréquente sur l'exercice le plus récent,
tous concepts confondus**. Mesuré sur les 50 émetteurs : **50 exacts**, dont
les dix grandes capitalisations ci-dessus (30 → `10-K`, 20 → `20-F`), et aucun
cas indécidable.

---

## 3. Les devises — combien d'émetteurs dans chaque cas

Un multiple croise un **prix** (devise de cotation) et un **montant** (devise
de présentation). Sur le panel de 50 :

| cas | émetteurs | conséquence |
|---|---|---|
| devise de cotation = devise de présentation **et** déposant 10-K | **30** | multiples servis |
| déposant 20-F/40-F, devise **concordante** | **10** | refusés — `foreign_private_issuer_adr_ratio_unknown` |
| déposant 20-F/40-F, devise **divergente** | **10** | refusés — même raison, la première qui mord |

Les dix à devise divergente : TM (JPY), SNY (EUR), UL (EUR), ASML (EUR), SAP
(EUR), VOD (EUR), BTI (GBP), ING (EUR), E (EUR), MUFG (JPY). Soit **20 % du
panel**, tous cotés en USD à New York.

Les dix à devise **concordante mais refusés quand même** : RIO, BHP, SHEL, BP,
AZN, NVS, DEO, TTE, EQNR, HSBC — tous publient en USD et cotent en USD.
**C'est la mesure qui tranche la question posée** : servir le multiple « quand
les deux devises concordent » ne suffit pas, parce que le ratio d'ADR reste
inconnu. Un ADR de BP vaut six actions ordinaires ; les companyfacts ne
portent pas ce ratio.

Conséquence chiffrée : sur 50 émetteurs, **30 ont des multiples, 20 n'en ont
aucun**, et la raison est toujours servie dans `price_basis.reason`.

**Aucune conversion n'a été envisagée sérieusement** : il faudrait un taux par
exercice, d'une source de change que ce module n'a pas, et le résultat
ressemblerait trait pour trait à un multiple publié. C'est la règle déjà écrite
dans `xbrl-ifrs-concepts.md` — *un montant converti ressemble trait pour trait
à un montant publié*.

Le cas `RIO.L` (cote en GBp, publie en USD) évoqué au cadrage **ne se présente
jamais** sur ces routes : la regex `is_us_ticker` (`^[A-Z]{1,5}$`) écarte
`RIO.L` avant tout réseau. C'est `RIO`, l'ADR new-yorkais, qui arrive — et il
est refusé pour l'ADR, pas pour la devise.

---

## 4. Le produit d'émission d'actions — 38 % de couverture, trois voisins écartés

Le rachat « net » demande le produit d'émission. Quatre tags candidats,
comptés sur le panel :

| tag | émetteurs | verdict |
|---|---|---|
| `ProceedsFromStockOptionsExercised` | **17 / 50** | **écarté** — composante (levées d'options seules) |
| `ProceedsFromIssuanceOfCommonStock` | **16 / 50** | **retenu** (us-gaap) |
| `StockIssuedDuringPeriodValueNewIssues` | **11 / 50** | **écarté** — valeur de l'état de variation des capitaux propres, pas un flux |
| `ProceedsFromIssuingShares` (ifrs-full) | **3 / 50** | **retenu** (ifrs-full) |

Le plus répandu n'est donc **pas** le bon : `…StockOptionsExercised` couvre une
société de plus que le total et n'en est qu'une fraction. Même famille de
piège que `CommercialPaper` sous la dette courante et `InterestExpenseDebt`
sous la charge d'intérêts.

`StockIssuedDuringPeriodValueNewIssues` est écarté sur une raison de **base de
mesure**, pas de couverture : une action remise en paiement d'une acquisition y
figure pour sa valeur et n'encaisse rien. Soustraire cette valeur d'un
décaissement mélangerait deux grandeurs.

Couverture du total retenu : **19 / 50 (38 %)**. Les 31 autres reçoivent le
rachat **brut**, et `net_buybacks.basis` vaut `gross_repurchases_only`.
**Absence de tag ≠ émission nulle** — le rendement actionnaire est alors
surestimé, et c'est dit.

Coût : `CONCEPTS` passe de 35 à **36**, `_FUNDAMENTALS_LONG_CACHE_VERSION` de
**v5 à v6**. Le bump est obligatoire : sans lui, tout ticker déjà chaud aurait
servi pendant 7 jours un rachat net égal au rachat brut — un chiffre plausible,
plus grand que le vrai, et rien pour le dire.

---

## 5. L'API SEC `frames` — coût, fraîcheur, volume

### 5.1 Coût par cadre (2026-09-18, cache froid)

| cadre | HTTP | temps | poids (fil) | sociétés |
|---|---|---|---|---|
| `us-gaap/Assets/USD/CY2024Q4I` | 200 | 0,29 s | 815 Ko | 6 265 |
| `us-gaap/Assets/USD/CY2025Q4I` | 200 | 0,27 s | 801 Ko | 6 146 |
| `us-gaap/Assets/USD/CY2015Q4I` | 200 | 0,32 s | 909 Ko | 7 018 |
| `us-gaap/NetIncomeLoss/USD/CY2024` | 200 | 0,25 s | 902 Ko | 6 056 |
| `us-gaap/NetIncomeLoss/USD/CY2025` | 200 | 0,31 s | 843 Ko | 5 655 |
| `us-gaap/StockholdersEquity/USD/CY2024Q4I` | 200 | 0,42 s | 780 Ko | 6 006 |
| `us-gaap/CommonStockSharesOutstanding/shares/CY2024Q4I` | 200 | 0,29 s | 615 Ko | 4 761 |
| `us-gaap/NetCashProvidedByUsedInOperatingActivities/USD/CY2024` | 200 | 0,34 s | 927 Ko | 6 184 |
| `us-gaap/PaymentsOfDividends/USD/CY2024` | 200 | 0,16 s | 142 Ko | **944** |

C'est **bon marché à l'appel et cher au volume** : 0,15 à 0,42 s, mais jusqu'à
1 Mo de JSON pièce.

### 5.2 `ifrs-full` n'existe pas dans `frames`

| cadre | HTTP |
|---|---|
| `ifrs-full/Assets/USD/CY2024Q4I` | **404** |
| `ifrs-full/Assets/EUR/CY2024Q4I` | **404** |
| `ifrs-full/Assets/GBP/CY2024Q4I` | **404** |
| `ifrs-full/Assets/JPY/CY2024Q4I` | **404** |
| `ifrs-full/ProfitLoss/USD/CY2024` | **404** |

Ce n'est pas un trou de couverture, c'est l'**absence de la taxonomie dans
l'index**. Conséquence directe : les percentiles sectoriels sont **us-gaap
uniquement**, un émetteur `ifrs-full` (RIO, SAP, TM, BHP, ASML…) sort en
`sector.status: not_applicable` avec `sector_frames_cover_us_gaap_only`. Écrit
dans la description MCP, verrouillé par un test.

### 5.3 Un concept instantané n'a pas de cadre annuel

`us-gaap/Assets/USD/CY2025` rend **404** : `Assets` est un concept de bilan, il
lui faut `CY2025Q4I`. Les deux formes de période sont donc explicites dans
l'appelant (`sec_frames.annual_period` / `instant_period`), jamais devinées.

### 5.4 Fraîcheur : un cadre se remplit pendant un an

| cadre | sociétés au 2026-09-18 |
|---|---|
| `Assets/CY2024Q4I` | 6 265 |
| `Assets/CY2025Q4I` | 6 146 |
| `Assets/CY2026Q1I` | 5 549 |
| `Assets/CY2026Q2I` | 5 359 |
| `NetIncomeLoss/CY2024` | 6 056 |
| `NetIncomeLoss/CY2025` | **5 655** |

L'exercice le plus récent compte systématiquement moins de sociétés que le
précédent : le cadre grossit au fil des dépôts. Un percentile sectoriel lu sur
un cadre encore creux n'est pas faux, il est calculé sur moins de monde —
d'où `issuers_in_frames` et `n` par métrique **servis dans la réponse**.

Aucun en-tête `Last-Modified` n'est renvoyé : la fraîcheur ne se lit que dans
le comptage.

### 5.5 Le secteur ne vient PAS de `frames`

`frames` ne porte ni cours, ni code SIC, ni secteur. Le rattachement se fait
par CIK → ticker (`company_tickers.json`, **déjà caché** pour le mapping CIK
d'`EDGARService`, donc zéro appel de plus) → `universe.sector`.

| étape | volume |
|---|---|
| CIK distincts dans `Assets/CY2024Q4I` | 6 265 |
| ↳ portant un ticker dans `company_tickers.json` | **5 288** (84,4 %) |
| ↳ présents dans `universe` | 4 898 |
| ↳ avec un secteur non nul | **4 874** (77,8 %) |

### 5.6 Coalescer les chaînes, ou compter sur un dixième du secteur

`PaymentsOfDividends` seul ne couvre que **944** sociétés sur CY2024, contre
6 056 pour `NetIncomeLoss` : la majorité des émetteurs tague
`PaymentsOfDividendsCommonStock`. Un percentile de taux de distribution bâti
sur le seul premier tag aurait été calculé sur un dixième du secteur **sans que
rien ne le dise**.

Les cadres sont donc tirés **chaîne par chaîne** depuis `xbrl_facts.CONCEPTS`
et coalescés dans le même ordre de priorité sémantique (le premier tag qui
couvre un CIK gagne). Effet mesuré sur CY2025 :

| secteur | taux de distribution, 1 tag | taux de distribution, chaîne complète |
|---|---|---|
| Information Technology | 58 | **116** |
| Consumer Staples | 30 | **68** |

### 5.7 Coût réel du bloc sectoriel, et ce qui entre en cache

Mesuré sur `CY2025`, cache froid :

- **12 requêtes SEC** (5 concepts × leur chaîne, plus le cadre d'actions de
  l'exercice précédent pour la variation) ;
- **1,6 s** au total, `SEC_LIMITER` compris ;
- **6 563 émetteurs** rencontrés, **4 083 rattachés à un secteur** ;
- **payload réduit : 120,2 Ko**, contre ~8 Mo de cadres bruts.

D'où la règle : **le cadre brut n'entre jamais dans Redis**
(`EDGARService._get(skip_cache=True)`), c'est la distribution réduite qui est
cachée, **7 jours**, sous une clé **sans symbole** — un cadre sert tous les
émetteurs de tous les secteurs. Un test verrouille le `skip_cache`.

Distribution des effectifs par secteur sur CY2025 (métrique / nombre de
sociétés) :

| secteur | taux de distribution | couverture du dividende | variation d'actions |
|---|---|---|---|
| Financials | 452 | 355 | 590 |
| Industrials | 252 | 252 | 450 |
| Consumer Discretionary | 157 | 168 | 312 |
| Real Estate | 132 | 34 | 209 |
| Information Technology | 116 | 120 | 527 |
| Energy | 76 | 59 | 125 |
| Consumer Staples | 68 | 76 | 142 |
| Utilities | 61 | 49 | 64 |
| Health Care | 60 | 61 | 874 |
| Materials | 54 | 74 | 159 |
| Communication Services | 33 | 48 | 117 |

Seuil retenu : **20 sociétés** minimum pour servir un percentile. Aucun secteur
n'y échoue sur CY2025, mais le seuil protège les exercices récents encore
creux.

---

## 6. Les pairs — coût et qualité

### 6.1 Coût

Dix pairs d'AAPL chargés séquentiellement, cache froid : **15,1 s**, dont
**2,6 s** de SEC (10 × `companyfacts`, 0,17 à 0,46 s) et **12,4 s** de
yfinance (`get_info` + 1 mois de clôtures + splits, 0,50 à 6,66 s — le premier
appel paie l'ouverture de session `curl_cffi`).

C'est sous les 20 s de timeout du front mais sans marge confortable : les
pairs sont donc chargés **en parallèle** (le budget SEC reste tenu par
`SEC_LIMITER`, qui sérialise de toute façon) et le bloc est caché 24 h sous sa
propre clé. Mesuré bout en bout après parallélisation, bloc 3 complet (pairs +
secteur) : **6,1 s** sur AAPL, **5,7 s** sur KO, cache froid.

Seul le **mois** de clôtures est chargé pour un pair, pas l'historique complet :
un pair ne sert qu'à sa médiane courante.

### 6.2 Qualité — la limite à dire, pas à corriger ici

`/peers` est une **découverte par industrie et pays**, pas une sélection par
taille. Mesuré sur AAPL : `AMOT, APH, ARW, ATER, AVT, BCHT, BELFA, BHE, BKSY,
BNC` — Apple est « Mega Cap » et aucun pair de même catégorie n'existe dans son
industrie, donc la liste retombe sur l'ordre alphabétique parmi des
micro-capitalisations. Résultat servi : **P/B en prime de +3 306 %**.

Le chiffre n'est pas faux — c'est bien le rapport entre le P/B d'Apple et la
médiane de ces dix sociétés. Il est **inutilisable sans savoir sur quoi il
porte**, d'où `peers_used` servi sur chaque multiple et l'avertissement en
toutes lettres dans la description MCP. Corriger la sélection des pairs est un
autre chantier, qui touche `/peers` et la table `universe`.

Sur KO, à l'inverse, la liste contient PEP, COKE, FIZZ, CELH : prime de
**+30,1 %** sur le P/E, lisible.

---

## 7. Tailles de payload — le plafond MCP de 200 Ko

20 émetteurs à historique long, payload complet (`years` absent) :

| route | médiane | maximum | émetteur du maximum |
|---|---|---|---|
| `/shareholder-returns` | **33,1 Ko** | **54,0 Ko** | MNKD (34 exercices) |
| `/valuation-bands` | **28,3 Ko** | **39,1 Ko** | MNKD |
| `/relative-valuation` | **3,0 Ko** | 3,0 Ko | — |

Le plafond de 200 Ko n'est atteint par aucun émetteur mesuré. `years` est
néanmoins exposé et passé en `narrow_with` sur les deux premières : un émetteur
à historique plus long n'a pas encore été rencontré, et un refus qui ne nomme
pas l'alternative laisse l'agent renoncer.

Temps de calcul, cache froid, par émetteur : **2,4 à 4,2 s** pour les deux
premiers blocs ensemble (dominés par la série `period="max"` de yfinance). Une
seule anomalie mesurée, IBM à 18,9 s, imputable à un appel yfinance lent isolé.

---

## 8. Ce qui n'a pas pu être mesuré, et le trou trouvé en passant

- **XOM ne sert plus aucune série.** `XOM` résout vers le CIK **2115436**, une
  entité Exxon Mobil dont les companyfacts ne portent que `ffd`, `dei` et 94
  tags `us-gaap` — aucun des 36 concepts n'y trouve de point, `currency` sort à
  `null`. Le défaut est **en amont** de ce chantier (il touche aussi
  `/fundamentals/long` et `/quality`) et n'y est pas corrigé : il est nommé ici
  pour qu'il soit trouvé.
- **Le percentile sectoriel d'un multiple** (P/E sectoriel, P/B sectoriel) n'a
  pas été tenté : il demanderait une capitalisation pour ~6 000 sociétés, donc
  ~6 000 séries de prix. Mesuré comme impossible dans le budget, pas comme
  inutile.
- **La qualité de la sélection des pairs** n'a été mesurée que sur deux cibles
  (AAPL, KO). Le défaut est structurel (`/peers` ignore la taille) et se corrige
  dans `/peers`, pas ici.
