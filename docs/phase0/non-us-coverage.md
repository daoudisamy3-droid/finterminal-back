# Phase 0 — ce qui manque hors US, mesuré famille par famille

**Date des mesures** : 2026-09-18. **Base** : `main` à `483b295`.
**Branche** : `feat/non-us-coverage`.
**Décision qui en découle** : `docs/non-us-coverage.md`.

Ce document ne décide rien. Il mesure. Chaque chiffre a été obtenu en
interrogeant l'application **en process** par `httpx.ASGITransport`, donc en
traversant la pile complète — middlewares, plan de routing, handlers
d'exception — ou en interrogeant directement la source.

---

## 0. Les deux limites de l'environnement de mesure, à lire avant les tableaux

**Aucune clé FMP ni Finnhub n'était configurée.** Trois familles sortent donc
`200` avec `data` vide sur **tout** le panel, US compris : `analyst-grades`,
`earnings-calendar` et `news`. Ce n'est PAS un défaut de couverture hors US, et
le contrôle américain (AAPL, KO) le prouve — ils sont vides eux aussi. Ces
trois lignes sont marquées « clé absente » dans le tableau et ne comptent pas.

**`EDGAR_IDENTITY` n'était pas configurée.** `ownership-filings` et
`governance` passent par edgartools, qui l'exige : les deux sortent en `503`
sur les lignes américaines du panel, AAPL comprise. Là encore, un défaut
d'environnement, pas de couverture.

Tout le reste est mesuré dans les mêmes conditions que la production : yfinance
sans clé, SEC EDGAR avec `SEC_EDGAR_USER_AGENT` et `SEC_LIMITER`, FINRA
anonyme, `universe` et `financial_metrics` en base réelle.

---

## 1. Le panel — 48 cotations, trois types d'émetteur

| type | n | symboles |
|---|---|---|
| **cotation locale hors US** | 31 | ASML.AS, SAP.DE, AIXA.DE, MC.PA, TTE.PA, ENI.MI, IBE.MC, NESN.SW, NOVO-B.CO, EQNR.OL, ERIC-B.ST, RIO.L, BP.L, VOD.L, HSBA.L, AZN.L, SHEL.L, 7203.T, 6758.T, 8306.T, SHOP.TO, RY.TO, ENB.TO, 2330.TW, 005930.KS, 0700.HK, 9988.HK, RELIANCE.NS, BHP.AX, NPN.JO, VALE3.SA |
| **ligne américaine d'un émetteur étranger** | 15 | RIO, TM, ASML, SAP, TSM, BABA, SHEL, NVS, HSBC, MUFG, STLA, SPOT, SHOP, RY, CNQ |
| **contrôle américain** | 2 | AAPL, KO |

Douze pays de cotation, treize devises de cotation, quatre continents. Les
cotations en **sous-unité** sont représentées (GBp sur six lignes de Londres,
ZAc sur NPN.JO), et un second panel de 46 cotations a servi aux seules mesures
de devise (§5).

Les familles coûteuses (EDGAR, FINRA, edgartools) n'ont été mesurées que sur un
sous-ensemble de 21 symboles : elles sont instantanées sur une cotation locale
(la gate répond sans réseau) et lentes sur une ligne américaine.

---

## 2. L'INVENTAIRE — 33 familles × 3 types d'émetteur

`ok` = 200 avec des données. `vide` = 200 sans donnée exploitable.
`404 gate` = 404 `out_of_coverage`. `404 autre` = 404 d'une autre cause.
`503` = panne d'environnement (cf. §0).

| famille | cotation locale (n=31, ou 4 si lourde) | ligne US étrangère (n=15) | contrôle US (n=2) | cause de l'écart |
|---|---|---|---|---|
| `profile` | **ok 31** | ok 15 | ok 2 | — |
| `quote` | **ok 31** | ok 15 | ok 2 | — |
| `ohlcv` | **ok 31** | ok 15 | ok 2 | — |
| `fundamentals` | **ok 31** | ok 15 | ok 2 | — |
| `ratios` | **ok 31** | ok 15 | ok 2 | — |
| `analyst-estimates` | **ok 31** | ok 15 | ok 2 | — |
| `growth-estimates` | **ok 31** | ok 15 | ok 2 | — |
| `analyst-actions` | **ok 31** | ok 15 | ok 2 | — |
| `recommendations` | **ok 31** | ok 15 | ok 2 | — |
| `earnings-surprises` | **ok 31** | ok 15 | ok 2 | — |
| `price-target` | **ok 31** | ok 15 | ok 2 | — |
| `dividends-splits` | **ok 31** | ok 14, vide 1 | ok 2 | — |
| `volatility` | **ok 31** | ok 15 | ok 2 | — |
| `risk-metrics` | **ok 31** | ok 15 | ok 2 | — |
| `halal` | **ok 31** | ok 15 | ok 2 | saisie manuelle, univers indifférent |
| `peers` | ok 27, vide 2, **404 autre 2** | ok 12, vide 3 | ok 2 | `universe` ne porte pas TTE.PA |
| `analyst-grades` | vide 31 | vide 15 | **vide 2** | clé absente (§0) |
| `earnings-calendar` | vide 31 | vide 15 | **vide 2** | clé absente (§0) |
| `news` | vide 31 | vide 15 | **vide 2** | clé absente (§0) |
| `fundamentals/long` | **404 gate 4/4** | ok 15 | ok 2 | **gate US, par héritage** |
| `quality` | **404 gate 4/4** | ok 15 | ok 2 | **gate US, par héritage** |
| `shareholder-returns` | **404 gate 4/4** | ok 15 | ok 2 | gate US |
| `valuation-bands` | **404 gate 4/4** | ok 15 | ok 2 | gate US |
| `relative-valuation` | **404 gate 4/4** | ok 15 | ok 2 | gate US |
| `cost-of-capital` | **404 gate 4/4** | ok 15 | ok 2 | gate US |
| `dcf` | **404 gate 4/4** | ok 15 | ok 2 | gate US |
| `filings` | **404 gate 4/4** | ok 15 | ok 2 | source = index SEC |
| `filings/search` | **404 gate 4/4** | — | — | source = `efts.sec.gov` |
| `filing-alerts` | **404 gate 4/4** | ok 15 | ok 2 | source = index SEC |
| `holders` | **404 gate 4/4** | ok 15 | ok 2 | source = jeux 13F SEC |
| `insiders` | **404 gate 4/4** | ok 8, **vide 7** | ok 2 | Form 4 ; exemption des FPI |
| `short-interest` | **404 gate 4/4** | ok 15 | ok 2 | dépôt FINRA Rule 4560 |
| `ownership-filings` | **404 gate 4/4** | 503 15 | **503 2** | `EDGAR_IDENTITY` absente (§0) |
| `governance` | **404 gate 4/4** | 503 15 | **503 2** | `EDGAR_IDENTITY` absente (§0) |

### Ce que ce tableau dit, et il contredit une supposition du cadrage

**Quinze familles sur trente-trois répondent déjà parfaitement hors US** —
prix, cotation, profil, fondamentaux courts, ratios, les cinq familles
d'analystes, dividendes, volatilité, mesures de risque. Le terminal n'est pas
« vide » hors US : il l'est sur la **profondeur fondamentale** et sur la
**valorisation**, c'est-à-dire exactement ce qui sert à décider.

**Quatorze familles sont derrière la gate, et elles ne s'y trouvent pas pour la
même raison** — c'est le point que le cadrage demandait de trancher :

- **par HÉRITAGE** (2) : `fundamentals/long` et `quality`. Leur source était la
  SEC, une autre existe. → §3, elles s'ouvrent.
- **par PROFONDEUR** (5) : `shareholder-returns`, `valuation-bands`,
  `relative-valuation`, `cost-of-capital`, `dcf`. Elles lisent le payload de
  `fundamentals/long`, qui répond désormais hors US — leur obstacle n'est plus
  la couverture mais les **4 à 5 exercices** de la source de repli. → §3.
- **par SOURCE** (7) : `filings`, `filings/search`, `filing-alerts`, `holders`,
  `insiders`, `ownership-filings`, `governance`, plus `short-interest` dont la
  source est FINRA. La donnée n'existe nulle part ailleurs. → §3.

**Le cas `insiders` est le plus instructif du tableau.** Sept des quinze lignes
américaines rendent `200` avec une liste **vide** : DDL, SPOT, STLA, TSM, BABA,
NVS, MUFG. Ce ne sont pas des trous de source — les **émetteurs privés
étrangers sont exemptés des obligations de la section 16**, donc ils ne
déposent aucun Form 4. Passer la gate ne rend donc pas la donnée : sur une
ligne américaine d'émetteur étranger, `insiders` répond mais n'a rien à dire.

**`peers` a un trou mesuré qui n'est pas une gate** : `TTE.PA` et un second
symbole sortent en 404 `data_unavailable` parce qu'ils sont absents de
`universe` — alors que `TTE` (la ligne américaine) y est. Trou d'inventaire
amont, pas de couverture.

---

## 3. Chaque famille gatée, passée en revue — la source, pas l'habitude

| famille | source unique | une source non-SEC existe-t-elle ? | verdict |
|---|---|---|---|
| `fundamentals/long` | companyfacts XBRL | **OUI** — états annuels yfinance, mesurés 31/31 (§4) | **OUVERTE** |
| `quality` | le payload ci-dessus | **OUI**, par héritage de la précédente | **OUVERTE**, 8 familles de scores sur 9 |
| `shareholder-returns` | idem + prix | partiellement : dividendes, rachats et flux libre existent chez Yahoo, mais les trois rendements exigent une capitalisation, donc une devise commune | fermée, raison = profondeur + devise |
| `valuation-bands` | idem + prix | non : une bande est une DISTRIBUTION, et 4 points n'en font pas une | fermée, raison = profondeur |
| `relative-valuation` | idem + SEC `frames` | non pour le bloc sectoriel : `frames` ne connaît que `us-gaap` (mesuré : `ifrs-full/Assets` rend **404** en USD, EUR, GBP et JPY) | fermée, raison = `frames` us-gaap |
| `cost-of-capital` | idem + FRED | non : le coût des fonds propres demande un bêta et une prime, et le coût de la dette une charge d'intérêts sur dix ans | fermée, raison = profondeur |
| `dcf` | idem + WACC | non, même raison | fermée, raison = profondeur |
| `filings` | index `submissions` SEC | **non** — aucune source gratuite ne publie l'index des dépôts d'un régulateur étranger, et il y en a un par pays | fermée, définitif |
| `filings/search` | `efts.sec.gov` | **non** | fermée, définitif |
| `filing-alerts` | colonne `items` du 8-K | **non** — le formulaire n'existe qu'aux États-Unis | fermée, définitif |
| `holders` | jeux structurés 13F | **non** — un 13F déclare les positions d'un gérant AMÉRICAIN ; un titre non coté aux US n'y figure pas | fermée, définitif |
| `insiders` | Form 4 | **non**, et la gate n'est pas le seul obstacle : les FPI en sont exemptés (7/15 mesurés vides) | fermée, définitif |
| `ownership-filings` | 13D/13G/144 | **non** — visent les émetteurs enregistrés à la SEC | fermée, définitif |
| `governance` | proxy DEF 14A | **non** — un FPI dépose des 6-K, pas de proxy | fermée, définitif |
| `short-interest` | FINRA Rule 4560 | **non** — dépôt des membres FINRA sur les marchés américains | fermée, définitif |

---

## 4. Les fondamentaux hors SEC — ce que yfinance sert vraiment

Mesuré symbole par symbole sur les 48 cotations du panel.

### 4.1 Profondeur et disponibilité

| état | cotations locales servies | colonnes |
|---|---|---|
| `income_stmt` (annuel) | **31 / 31** | 4 chez 8 émetteurs, 5 chez 23 |
| `balance_sheet` (annuel) | **31 / 31** | 4 ou 5 |
| `cashflow` (annuel) | **31 / 31** | 4 ou 5 |
| `ttm_income_stmt` | **31 / 31** | 1 |
| `ttm_cashflow` | **29 / 31** | 1 (absent sur IBE.MC et RELIANCE.NS) |
| `quarterly_income_stmt` | **25 / 31** | 5 à 7 |

**Six cotations ne servent AUCUN trimestre** : MC.PA, NESN.SW, RIO.L, VOD.L,
BHP.AX, NPN.JO. Ce sont des émetteurs qui ne publient qu'en **semestriel** —
l'absence est réglementaire, pas technique. Toute fonctionnalité trimestrielle
hors US doit donc compter avec un cinquième du panel sans données.

**Le dernier exercice peut être incomplet.** Rio Tinto 2025 : chiffre
d'affaires et capex servis, **`Operating Cash Flow` absent** (la série ne
commence qu'en 2024). Un trou dans l'exercice le plus récent, pas dans les
anciens — et il coûte exactement les scores qui lisent le flux (Sloan, deux
critères de Piotroski).

### 4.2 Le vocabulaire est standardisé, et c'est ce qui rend le mapping possible

Comptage des libellés de ligne sur les 48 cotations :

| état | libellés distincts | présents sur 48/48 |
|---|---|---|
| compte de résultat | 76 | 20 |
| bilan | 136 | 16 |
| tableau de flux | 102 | 9 |

À comparer avec XBRL, où chaque concept demande une **chaîne de tags** et un
arbitrage par émetteur. Couvertures utiles mesurées :

`Total Revenue` 48/48 · `Net Income` 48/48 · `Pretax Income` 48/48 ·
`Tax Provision` 48/48 · `Interest Expense` 48/48 · `Diluted Average Shares`
48/48 · `Diluted EPS` 48/48 · `Total Assets` 48/48 ·
**`Total Liabilities Net Minority Interest` 48/48** · `Stockholders Equity`
48/48 · `Cash And Cash Equivalents` 48/48 · `Net PPE` 48/48 ·
`Ordinary Shares Number` 48/48 · `Operating Cash Flow` 48/48 ·
`Capital Expenditure` 48/48 · `Retained Earnings` 47/48 ·
`Depreciation And Amortization` 47/48 · `Selling General And Administration`
47/48 · `Cash Dividends Paid` 45/48 · `Long Term Debt` 44/48 ·
`Current Debt` 44/48 · `Operating Income` 42/48 · `Gross Profit` 42/48 ·
`Current Assets` 42/48 · `Current Liabilities` 42/48 ·
`Repurchase Of Capital Stock` 39/48 · `Inventory` 39/48 ·
`Issuance Of Capital Stock` 28/48 · `Research And Development` 25/48 ·
`Stock Based Compensation` 24/48 · `Income Tax Payable` 18/48.

**Le passif total à 48/48 est un gain net sur le chemin SEC** : le tag XBRL
`Liabilities` manque chez EOG, KO et INTC, qui n'ont donc ni Altman Z ni Z″.
Ce chemin-ci le sert.

### 4.3 Le piège de SIGNE, mesuré sur dix émetteurs

Yahoo sert les **sorties** de trésorerie en négatif ; la convention du dépôt
est positive.

| ligne | AAPL | KO | ASML.AS | RIO.L | 7203.T |
|---|---|---|---|---|---|
| `Capital Expenditure` | −12 715 | −2 112 | −1 631 | −12 335 | −5 293 348 |
| `Cash Dividends Paid` | −15 421 | −8 779 | −2 550 | −6 145 | −1 238 974 |
| `Repurchase Of Capital Stock` | −90 711 | −746 | −5 950 | **0,0** | absent |
| `Operating Cash Flow` | +111 482 | +7 408 | +12 659 | +15 599 | +5 472 920 |

Sans retournement, `flux libre = flux d'exploitation − capex` donnerait
**124 197 M$** chez Apple au lieu de **98 767** : un chiffre plausible, plus
grand que le vrai, et rien dans la réponse pour le dire. Même famille de défaut
que le facteur 100 d'`Adj Close`. Le signe est donc porté **par ligne** et pas
par état — retourner tout le tableau de flux mettrait le flux d'exploitation à
l'envers.

**Le zéro du rachat est ambigu.** `Repurchase Of Capital Stock` vaut exactement
`0.0` chez RIO.L (2021 et 2022), 2330.TW et VALE3.SA. Un émetteur qui ne
rachète pas et une ligne non publiée y sont indiscernables, là où XBRL rend
l'un absent et l'autre à zéro. Relayé tel quel, ambiguïté nommée.

### 4.4 Trois nombres d'actions chez Yahoo, et ils ne s'accordent pas

Mesuré sur Toyota, clôture du 2026-03-31 :

| grandeur | valeur |
|---|---|
| `Share Issued` (bilan) | 15 794 987 460 |
| `Treasury Shares Number` (bilan) | 2 761 602 986 |
| `Ordinary Shares Number` (bilan) | **13 033 384 474** |
| `.info["sharesOutstanding"]` | 11 841 833 660 |

Les deux premiers se soustraient exactement au troisième. Le quatrième est une
grandeur différente, et il est celui qui porte la base **ADR** (§6). Substituer
`Share Issued` à `Ordinary Shares Number` gonflerait toute capitalisation de
**+21,2 %** chez Toyota.

**Recoupement contre le chemin SEC** : `Ordinary Shares Number` au 2025-03-31
vaut 13 048 929 774, et `/fundamentals/long` sert exactement 13 048 930 000
pour le même exercice depuis `ifrs-full/NumberOfSharesOutstanding`. Les deux
sources se recoupent au millier près.

### 4.5 Yahoo retraite les splits — mesure décisive

| titre | split | exercice antérieur au split | `Ordinary Shares Number` servi | 10-K déposé |
|---|---|---|---|---|
| **NVDA** | 10:1 le 2024-06-10 | clos le 2024-01-31 | **24 640 M** | 2 464 M |
| AMZN | 20:1 le 2022-06-06 | clos le 2022-12-31 | 10 242 M | 10 242 M (post-split) |

NVDA tranche : la source a **retraité** un exercice antérieur au split dans la
base du jour. Les nombres d'actions de Yahoo sont donc dans la même base que
ses cours rétro-ajustés — ce qui rend le facteur de split **inutile** sur ce
chemin, là où il est indispensable sur le chemin XBRL (le nombre d'actions y
est dans la base de son dépôt).

Conséquence directe : le critère « n'a pas émis d'actions » du Piotroski, qui
compare deux exercices, est **calculable** hors US. Sans cette mesure il
sortait refusé au motif `foreign_private_issuer_share_basis_unknown` — une
justification **fausse** pour `ASML.AS`, qui n'est pas un certificat américain.

### 4.6 Résultat après ouverture — 31 cotations locales, mesuré

| symbole | concepts servis /37 | profondeur | devise publication / cotation | relation | bilan | compteurs de score > 0 /10 |
|---|---|---|---|---|---|---|
| ASML.AS | 34 | 4 | EUR / EUR | same | classé | 8 |
| SAP.DE | 32 | 4 | EUR / EUR | same | classé | 8 |
| AIXA.DE | 32 | 4 | EUR / EUR | same | classé | 7 |
| MC.PA | 32 | 4 | EUR / EUR | same | classé | 8 |
| TTE.PA | 30 | 4 | USD / EUR | fx_needed | classé | 6 |
| ENI.MI | 32 | 4 | EUR / EUR | same | classé | 9 |
| IBE.MC | 32 | 5 | EUR / EUR | same | classé | 8 |
| NESN.SW | 32 | 4 | CHF / CHF | same | classé | 7 |
| NOVO-B.CO | 33 | 5 | DKK / DKK | same | classé | 8 |
| EQNR.OL | 31 | 4 | USD / NOK | fx_needed | classé | 8 |
| ERIC-B.ST | 32 | 5 | SEK / SEK | same | classé | 8 |
| RIO.L | 32 | 5 | USD / GBp | fx_needed | classé | 8 |
| BP.L | 32 | 4 | USD / GBp | fx_needed | classé | 8 |
| VOD.L | 33 | 4 | EUR / GBp | fx_needed | classé | 8 |
| HSBA.L | 26 | 4 | USD / GBp | fx_needed | **non classé** | 1 |
| AZN.L | 32 | 4 | USD / GBp | fx_needed | classé | 8 |
| SHEL.L | 33 | 4 | USD / GBp | fx_needed | classé | 8 |
| 7203.T | 30 | 4 | JPY / JPY | same | classé | 9 |
| 6758.T | 32 | 4 | JPY / JPY | same | classé | 9 |
| 8306.T | 26 | 4 | JPY / JPY | same | **non classé** | 1 |
| SHOP.TO | 33 | 5 | USD / CAD | fx_needed | classé | 6 |
| RY.TO | 28 | 4 | CAD / CAD | same | **non classé** | 1 |
| ENB.TO | 32 | 5 | CAD / CAD | same | classé | 7 |
| 2330.TW | 34 | 4 | TWD / TWD | same | classé | 9 |
| 005930.KS | 32 | 4 | KRW / KRW | same | classé | 8 |
| 0700.HK | 33 | 4 | CNY / HKD | fx_needed | classé | 8 |
| 9988.HK | 35 | 5 | CNY / HKD | fx_needed | classé | 9 |
| RELIANCE.NS | 31 | 4 | INR / INR | same | classé | 8 |
| BHP.AX | 30 | 4 | USD / AUD | fx_needed | classé | 8 |
| NPN.JO | 33 | 4 | USD / ZAc | fx_needed | classé | 8 |
| VALE3.SA | 33 | 4 | BRL / BRL | same | classé | 9 |

**31 sur 31 servies.** Médiane 32 concepts sur 37, minimum 26 (les trois
banques), maximum 35. Profondeur 4 ou 5 exercices, jamais plus.

**Les trois bilans non classés sont trois banques** (HSBA.L, 8306.T, RY.TO), et
elles reçoivent exactement ce qu'une banque américaine reçoit : le seul DuPont
3 facteurs. Le critère vient de la **donnée** — aucun actif courant publié — et
pas d'un code secteur, comme sur le chemin SEC.

Concepts systématiquement vides : `long_term_debt_current` et
`short_term_borrowings` (les composantes de la dette courante, que Yahoo ne
décompose pas et que le dépôt interdit de reconstruire par somme).

---

## 5. Les devises — 46 cotations, et le piège n'est pas celui qu'on attend

`info["financialCurrency"]` est l'homologue exact de la devise de présentation
XBRL, et il est servi sur toutes les cotations mesurées.

**25 des 46 cotations divergent de leur devise de cotation.** Et la
distinction qui compte n'est pas « divergent / ne divergent pas » :

| relation | n | exemples |
|---|---|---|
| `same` | 21 | ADYEN.AS, SIE.DE, 9432.T, BNS.TO, PETR4.SA… |
| **`minor_unit`** (même devise, autre unité) | **13** | TSCO.L, LGEN.L, BATS.L, GSK.L, NG.L, BARC.L, LLOY.L, RR.L, BA.L, SSE.L, REL.L (GBp/GBP), SOL.JO (ZAc/ZAR), LUMI.TA (ILA/ILS) |
| `fx_needed` (deux devises) | 12 | ULVR.L (GBp/EUR), DGE.L, AAL.L, GLEN.L (GBp/USD), 1398.HK, 3690.HK (HKD/CNY), CSL.AX, WDS.AX (AUD/USD), INFY.NS (INR/USD), EQT.ST (SEK/EUR), TEVA.TA (ILA/USD), NPN.JO (ZAc/USD) |
| `unknown` | 1 | AMX.MX (la source ne sert aucune des deux) |

**Treize cotations divergent par la seule SOUS-UNITÉ.** Ce n'est pas un écart
de change : GBp et GBP sont la même devise, à un facteur 100. Les confondre
avec `fx_needed` coûterait deux fois — on refuserait un multiple parfaitement
calculable, et si l'on ignorait l'écart on servirait **tout multiple faux d'un
facteur 100**. C'est le piège de `docs/pence-total-return.md`, rencontré une
seconde fois sur un autre chemin.

**Les douze cas `fx_needed` demandent un taux DATÉ par exercice.** Le fixing
BCE que le dépôt sert déjà couvre l'euro contre une trentaine de devises, avec
un historique quotidien — techniquement suffisant pour convertir. Ce qui manque
n'est pas la source : c'est la décision de convertir, et
`docs/xbrl-ifrs-concepts.md` la tranche déjà dans l'autre sens (« un montant
converti ressemble trait pour trait à un montant publié »). La mesure retenue
est donc de **nommer la paire manquante** (`currency_basis.fx_pair_needed`) et
de ne rien convertir.

---

## 6. LE RATIO ADR — quatre pistes sondées, un seul verdict

C'est le verrou de la valorisation hors US : chez un déposant 20-F, les actions
des companyfacts sont des actions **ordinaires** et le prix est celui d'un
**ADR**.

### 6.1 Piste A — la page de garde du 20-F/40-F (`dei:Security12bTitle`)

Extraction du libellé exact des titres 12(b) depuis le `R1.htm` du dernier
rapport annuel, sur 40 émetteurs. Résultat :

| le titre 12(b) porte le ratio | le titre 12(b) ne dit rien |
|---|---|
| SHEL « representing two ordinary shares » = 2 · HSBC « each representing 5 Ordinary Shares » = 5 · BABA « each representing eight Ordinary Shares » = 8 · VOD « each representing ten ordinary shares » = 10 · SNY « each representing one half of one ordinary share » = 0,5 · BCS « each representing four 25p ordinary shares » = 4 · NIO, SE, SAP, NVS, UL, MUFG « one » = 1 | RIO · BP · TM · DEO · BTI · E · ING · EQNR · BHP · SONY · GSK · ABEV · PBR — titre servi : « American Depositary Shares », sans plus |

**12 sur 25 émetteurs à programme ADR, soit 48 %.** Et quand le ratio est là,
il est en **anglais littéral** (« two », « eight », « one half of one »), jamais
en fait XBRL numérique.

Pire, et c'est ce qui disqualifie la piste : **l'absence du mot « Depositary »
ne prouve pas l'absence d'ADR.** L'extraction ne rend que « Common Shares »
pour TSM et « Ordinary Shares of 25p » pour AZN, alors que les deux ont un
programme ADR. Une règle « pas de dépositaire ⇒ ratio 1 » serait donc **fausse
sur des cas mesurés**.

### 6.2 Piste B — un fait XBRL

Aucun. `companyfacts` ne sert que des faits **numériques** ; le titre 12(b) est
une chaîne et n'y figure pas. Les clés `dei` présentes ne portent que des
nombres d'actions et des dates.

### 6.3 Piste C — recoupement XBRL / Yahoo

`ratio = actions XBRL (shares_outstanding_end) / actions Yahoo(ligne US)`,
sur les couples dont le ratio publié est connu :

| couple | ratio publié | ratio calculé | verdict |
|---|---|---|---|
| TM / 7203.T | 10 | **2,65** | faux |
| BABA / 9988.HK | 8 | **0,90** | faux |
| ASML / ASML.AS | 1 | **1,12** | faux |
| NVS / NOVN.SW | 1 | **1,25** | faux |
| SHOP / SHOP.TO | 1 | **0,03** | faux |
| SONY / 6758.T | 1 | **0,22** | faux |
| STLA / STLAM.MI | 1 | **0,67** | faux |
| TSM, SHEL, HSBC, MUFG, SAP, RY, VOD, SNY… | — | **série vide** | inexploitable |

**Piste morte, et pour deux raisons cumulées.** Le tag XBRL d'actions en
circulation n'est pas publié récemment par ces émetteurs — le dernier point
date de 2008 (ASML), 2010 (TM), 2014 (BABA, SHOP), 2015 (NVS), 2016 (STLA),
2020 (SONY) — et il est absent chez huit d'entre eux. Et même à jour, il compte
les actions **émises ou en circulation à une date de dépôt**, pas la base ADR.

### 6.4 Piste D — recoupement Yahoo / Yahoo

`ratio = actions Yahoo(cotation locale) / actions Yahoo(ligne US)` :

| couple | ratio publié au 12(b) | ratio calculé (`.info`) | ratio calculé (actions diluées) |
|---|---|---|---|
| TM / 7203.T | 10 | **10,0** | **10,0** |
| TSM / 2330.TW | 5 | **5,0** | **5,0** |
| BABA / 9988.HK | 8 | **8,0** | **8,0** |
| SHEL / SHEL.L | 2 | **2,0** | **2,0** |
| HSBC / HSBA.L | 5 | **5,0** | **5,0** |
| VOD / VOD.L | 10 | **10,0** | **10,0** |
| SNY / SAN.PA | 0,5 | **0,5** | **0,5** |
| MUFG / 8306.T, SAP / SAP.DE, ASML / ASML.AS, NVS / NOVN.SW, SHOP / SHOP.TO, RY / RY.TO | 1 | **1,0** | **1,0** |
| BP / BP.L | non publié | **6,0** | **6,0** |
| BHP / BHP.AX | non publié | **2,0** | **2,0** |
| RIO / RIO.L, AZN / AZN.L, EQNR / EQNR.OL, SONY / 6758.T, STLA / STLAM.MI, CNQ / CNQ.TO | non publié | **1,0** | **1,0** |

**13 couples sur 13 dont le ratio est publié : exact, au chiffre près.** Et le
6,0 obtenu sur BP recoupe l'affirmation déjà écrite dans `CLAUDE.md` (« un ADR
de BP vaut six actions »).

**Ce que cela prouve n'est PAS qu'on a trouvé la source du ratio.** Cela prouve
que **Yahoo exprime chaque ligne de cotation dans sa propre base** : les
actions servies pour `TM` sont des ADR-équivalents, celles servies pour
`7203.T` des actions ordinaires. Le ratio n'est pas publié par la source, il
est **déduit** d'un rapport entre deux lignes.

### 6.5 Verdict

**Il n'existe aucune source gratuite et fiable du ratio ADR**, au sens d'une
donnée publiée, datée et lisible par machine :

1. la page de garde le porte **dans un cas sur deux**, en anglais littéral, et
   son silence ne veut rien dire ;
2. aucun fait XBRL ne l'expose ;
3. le recoupement XBRL/Yahoo se trompe d'un facteur 2 à 30 ;
4. le recoupement Yahoo/Yahoo est exact **mais exige de connaître la cotation
   locale du même émetteur** — un appariement que nos données ne portent pas et
   que `/discovery/search` ne fait que par une **heuristique de nom** déjà
   nommée comme telle dans son payload.

**Le refus nommé actuel reste donc en place**, et il vaut mieux qu'un facteur
deviné. Mais la mesure déplace la question : sur le chemin yfinance, le ratio
**n'est pas nécessaire**, puisque prix et actions viennent de la même ligne de
cotation. Ce n'est pas exploité dans ce chantier (la profondeur l'interdit) et
c'est le point ouvert n° 1 de la décision.

---

## 7. La découverte hors US — elle est déjà là, et personne ne le dit

### 7.1 `universe` est massivement non américaine

Requêtes en base réelle :

| mesure | valeur |
|---|---|
| lignes | **112 671** |
| lignes à suffixe de place | 87 222 (77,4 %) |
| lignes `country = United States` | 29 975 (**26,6 %**) |
| pays distincts | **117** |
| codes de place distincts | **84** |
| lignes hors US portant un secteur | **71 911** |

Places les plus peuplées : PNK/OTCM 11 747, FRA/XFRA 11 587, STU/XSTU 8 968,
BER/XBER 7 767, NMS/XNAS 7 043, MUN/XMUN 6 107, NYQ/XNYS 4 163, BSE/XBOM 3 856,
LSE/XLON 3 391, JPX/XJPX 3 061, SHZ/XSHE 2 248, ASX/XASX 2 047, NSE/XNSE 1 930,
HKG/XHKG 1 625, MIL/XMIL 1 477, SAO/BVMF 1 454. Le MIC ISO 10383 est porté par
ligne, donc **la recherche par place de cotation est déjà exprimable**.

### 7.2 Mais les bornes financières ramènent tout aux États-Unis, en silence

| requête | total | ce que contiennent les lignes |
|---|---|---|
| `country=all&mic=all` | **102 268** | 117 pays, 84 places |
| `country=all&mic=all&min_roe=15` | **1 064** | **0 symbole à suffixe de place**, MIC : BATS, XASE, XNAS, XNYS uniquement, 23 pays de SIÈGE |
| `country=Japan&mic=all` | 5 617 | Tokyo, Osaka, et les cotations allemandes des japonaises |
| `country=Japan&mic=all&min_roe=15` | **9** | DDL, HTCR, LFS, LGPS, LRE, MRM, MWC, TOYO, ZTS — **les neuf cotent à New York** |
| `country=Japan&mic=all&min_piotroski=7` | **0** | — |
| `mic=XPAR&country=all` | 849 | Paris |
| `exchange=LSE&country=all` | **0** | le défaut `mic` reste sur la liste blanche US : `exchange` seul ne le lève pas |

La cause n'est pas un trou : `financial_metrics` et `discovery_metrics` sont
bâties depuis les companyfacts SEC, donc une cotation hors US n'y a **aucune
ligne**, et un LEFT JOIN plus une borne active l'écarte toujours. Un zéro muet
se lisait « aucune société japonaise ne franchit ce seuil » — faux.

### 7.3 `/discovery/search` fait déjà le travail, et son biais est déjà nommé

La route groupe les cotations **par société** et porte `is_us_listing` par
ligne, précisément parce que l'ADR américain remonte systématiquement avant la
cotation principale chez Yahoo (RIO avant RIO.L, TM avant 7203.T, SNY avant
SAN.PA). Rien à ajouter : c'est la voie d'entrée hors US du terminal.

En revanche `/markets/sectors` reste un univers **US** — mesuré au chantier
précédent : 550 sociétés phares, 0 symbole à suffixe de place, et
`universe: "us_listings"` le dit déjà dans chaque réponse.

---

## 8. Ce que ce chantier ne crée pas

**Aucune donnée reconstruite.** Aucun script d'ingestion, aucune table, aucune
colonne. Les deux familles ouvertes composent leur payload **à la requête**,
depuis trois états yfinance déjà cachés sous leurs propres clés
(`fundamentals`, 7 jours) et `.info` (`profile`, 7 jours). Il n'y a donc ni
entrée à ajouter dans `JOBS` de `scripts/scheduled_refresh.py`, ni seuil dans
`FRESHNESS_MAX_AGE_DAYS`, ni source dans `_FRESHNESS_SOURCES` — la règle
permanente de `docs/doctrine-donnee-reconstruite.md` est vérifiée par l'absence
de son objet, et c'est dit explicitement plutôt que passé sous silence.
