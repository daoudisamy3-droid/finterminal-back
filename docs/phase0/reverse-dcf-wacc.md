# Phase 0 — coût du capital et DCF inversé (mesures du 2026-09-18)

Mesures qui justifient `app/services/dcf.py`, `app/services/valuation.py` et
les routes `/ticker/{symbol}/cost-of-capital` et `/ticker/{symbol}/dcf`. La
décision est dans `docs/reverse-dcf-wacc.md`. Ce document ne se réécrit pas :
une mesure se date.

## 0. Méthode

- **Companyfacts** : lues à la SEC via `EDGARService.get_company_facts`, donc
  via `SEC_LIMITER`, une requête par émetteur. Panel de couverture : **30
  émetteurs** dont les tickers passent `^[A-Z]{1,5}$` (§3). Aucune archive
  bulk n'a été utilisée — ce chantier ne modifie aucun concept d'`xbrl_facts`
  et n'avait donc pas à mesurer une non-régression sur les 7 007.
- **Cours, splits, bêtas** : yfinance, séance du 2026-09-17, figés dans
  `tests/fixtures/dcf/inputs.json` par
  `python -m scripts.extract_dcf_fixtures`. Le bêta vient de
  `RiskService.compute_ticker_risk_metrics`, jamais d'une régression refaite
  ici.
- **Taux** : **export public FRED**
  (`https://fred.stlouisfed.org/graph/fredgraph.csv?id=…`), qui ne demande
  aucune clé — `FRED_API_KEY` est absente en local. C'est la même règle que
  l'extraction XBRL sans réseau : une mesure qui exige un secret se périme le
  jour où le secret manque.
- **Prime de risque** : classeur officiel de Damodaran, téléchargé et parsé
  (§1).

---

## 1. La prime de risque actions — ce qui est réellement récupérable

### 1.1 Le fichier officiel EXISTE, il répond, et il se parse

Trois URL sondées le 2026-09-18 :

| URL | HTTP | octets | type |
|---|---:|---:|---|
| `pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx` | **200** | 47 357 | `application/vnd.openxmlformats` |
| `www.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx` | **200** | 47 357 | idem (même fichier) |
| `pages.stern.nyu.edu/~adamodar/pc/datasets/histimpl.xls` | **200** | 113 152 | `application/vnd.ms-excel` |

Le classeur mensuel porte trois feuilles. Deux sont exploitables :

- **`Last 12 months data`** — en-têtes `Date | S&P 500 | 10-year US Treasury |
  ERP`, douze lignes ;
- **`Historical ERP`** — 218 lignes depuis 2008-09, colonnes `Start of month |
  S&P 500 | T.Bond Rate | $ Riskfree Rate | …`.

Dernière ligne exploitable, recoupée sur les deux feuilles :

| mois | S&P 500 | Trésor US 10 ans | **prime implicite** |
|---|---:|---:|---:|
| **2026-09-01** | 7 686 | 4,75 % | **4,09 %** |

`openpyxl>=3.1` est **déjà dans `requirements.txt`** (import `/import` Excel du
portefeuille) : le parse ne coûterait aucune dépendance nouvelle. **Il faut le
dire franchement : rien n'empêchait techniquement d'aller chercher cette
valeur en séance.** Le choix de la figer est argumenté au §1.3 et dans la
décision, pas subi.

### 1.2 Le parse est reproductible et il se défend

`scripts/measure_equity_risk_premium.py` relit le fichier officiel et imprime
le bloc à recopier. Sortie du 2026-09-18 :

```
Source   : https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx
Mois     : 2026-09-01
Prime    : 0.0409  (4.09%)
S&P 500  : 7686.0
UST 10 a : 4.75%
```

Trois refus, tous préférés à un nombre plausible :

1. **feuille absente** — la mise en page a changé, on ne devine pas ;
2. **désaccord entre les deux feuilles** sur le mois ou sur le niveau de
   l'indice (tolérance 1 point d'indice) ;
3. **prime hors [0,5 % ; 20 %]** — c'est la signature d'une colonne décalée
   ou d'une prime lue en points (4,09 au lieu de 0,0409), qui donnerait un
   coût des fonds propres de 470 %.

### 1.3 Pourquoi une constante malgré tout

Quatre raisons, par ordre de force, et la première est décisive :

1. **La mise en page d'un classeur binaire n'est pas un contrat.** Une colonne
   déplacée ferait servir un nombre faux sans rien casser. Les trois refus du
   §1.2 sont précisément ce qui manquerait à un parse fait en séance sur le
   chemin d'une requête : ils transformeraient une valorisation en 503.
2. **Une quatrième autorité extérieure à joindre en séance** — après la SEC,
   FINRA, la CFTC, FRED, la BCE et l'EIA — pour un nombre qui bouge de
   quelques points de base **par mois**. Le dépôt exige un limiteur de débit et
   une politique de panne par autorité ; en poser un pour un fichier mensuel
   serait un coût permanent pour un bénéfice nul.
3. **Une panne de `stern.nyu.edu` rendrait le WACC indisponible**, donc il
   faudrait de toute façon une constante de repli. Autant n'en avoir qu'une, et
   qu'elle soit lisible dans le code plutôt que cachée dans un `except`.
4. **Le vieillissement est SERVI**, donc le risque de la constante est visible :
   `age_days`, `stale_after_days: 45` et `stale: true/false` sont dans chaque
   réponse. Une prime périmée se voit ; une prime grattée sur une colonne
   déplacée ne se voit pas.

Ce qui n'a PAS été retenu et pourquoi : **gratter la page HTML de Damodaran**
(fragile, et le fichier existe), **une prime historique moyenne calculée
maison** (ce serait une mesure fabriquée, pas une source tierce), **un repli
silencieux sur une valeur « raisonnable »** (une prime sans provenance est
exactement ce que la règle 1 interdit).

---

## 2. Taux sans risque, par devise de comptes

### 2.1 Ce qui a été mesuré

Export public FRED, 2026-09-18 :

| série | libellé | dernière observation | valeur | fréquence |
|---|---|---|---:|---|
| `DGS10` | Trésor US 10 ans, maturité constante | 2026-09-16 | **5,01 %** | quotidienne |
| `IRLTLT01DEM156N` | taux long allemand 10 ans (Bund, OCDE) | **2026-08-01** | **3,18 %** | mensuelle |
| `IRLTLT01EZM156N` | taux long **zone euro** (OCDE) | **2026-01-01** | 3,22 % | mensuelle |
| `DBAA` | rendement Moody's Baa | 2026-09-16 | 6,44 % | quotidienne |
| `DAAA` | rendement Moody's Aaa | 2026-09-16 | 6,00 % | quotidienne |

### 2.2 Pourquoi le Bund et pas l'agrégat zone euro

Deux raisons, dans cet ordre :

1. **Doctrinale.** L'agrégat `IRLTLT01EZM156N` est une **moyenne d'émetteurs
   de qualités de crédit différentes** : il porte le spread italien et le
   spread grec. Ce n'est pas un taux sans risque, c'est un mélange. Un DCF qui
   l'utiliserait facturerait à une société allemande le risque souverain d'un
   autre État.
2. **Mesurée.** L'agrégat s'arrête à **2026-01**, la série allemande va
   jusqu'à **2026-08** — sept mois de retard. La série doctrinalement juste est
   aussi la plus fraîche.

### 2.3 Pourquoi pas le €STR, déjà servi par le dépôt

C'est une question de **maturité**, pas de qualité.
`/portfolio/performance` s'en sert pour un excès de rendement **quotidien**,
où un taux au jour le jour est exactement le bon instrument. Un DCF actualise
des flux sur dix ans **et une perpétuité** : y mettre un taux overnight est un
contresens de maturité. Mesuré au 2026-09-16 pour l'ordre de grandeur : DFR à
2,50 % contre 3,18 % au Bund 10 ans, soit **68 points de base** d'écart, sur un
terme qui entre directement dans le WACC et dans le plafond de croissance
perpétuelle.

### 2.4 Toute autre devise : `null`

Mesuré sur le panel : **TM publie en JPY**. Aucun taux n'est servi, le coût des
fonds propres est `null` et la raison est
`risk_free_rate_unavailable_for_currency`. Aucun repli sur le dollar : un taux
emprunté à une autre devise est un chiffre faux qui ne se voit pas.

---

## 3. Couverture des termes du WACC — panel de 30 émetteurs

Panel : AAPL, MSFT, GOOGL, NVDA, XOM, EOG, CVX, CAT, DE, JNJ, PFE, KO, PEP,
WMT, HD, NEE, T, VZ, INTC, MU, JPM, BAC, MS, MET, RIO, SAP, ASML, TM, SHEL,
BHP. Companyfacts du 2026-09-18, cours du 2026-09-17.

### 3.1 Résultat global

| étape | servis | sur | commentaire |
|---|---:|---:|---|
| bilan **classé** (le modèle a un objet) | 24 | 30 | 6 `not_applicable` : JPM, BAC, MS, MET, **DE**, **XOM** |
| taux sans risque | 23 | 24 | TM en JPY |
| **bêta** (régression, ≥ 378 séances) | 24 | 24 | **aucun refus** — 1 228 à 1 254 séances partout |
| coût des fonds propres | 23 | 24 | suit le taux sans risque |
| coût de la dette **mesuré** | 18 | 24 | 6 sans charge d'intérêts taguée |
| dette au bilan | 22 | 24 | WMT (composantes sans total), BHP (rien) |
| capitalisation | 18 | 24 | 6 bloqués : ADR 20-F ou devise ≠ |
| **WACC** | **15** | 30 | **50 % du panel, 62,5 % des bilans classés** |
| **DCF inversé** (exige aussi un FCFF) | **8** | 30 | 27 % |

### 3.2 Les six `not_applicable`, et deux d'entre eux surprennent

JPM, BAC, MS, MET : banques et assureur, bilan non classé, attendu.

- **DE (Deere)** : bilan non classé **et** pas de `OperatingIncomeLoss`. C'est
  exact — Deere consolide une captive de financement et présente un bilan non
  classé, comme une banque. Le critère est dans la DONNÉE, pas dans un code
  SIC, et c'est ce qui le rend juste ici.
- **XOM** : le payload `/fundamentals/long` est **entièrement vide** —
  `currency: null`, aucun exercice, aucun concept. **Ce n'est pas un défaut de
  ce chantier** : c'est déjà le motif pour lequel la Phase 0 de `/quality`
  écarte XOM de son panel (« XOM exclu, même raison »). Signalé ici parce que le
  symptôme servi (`not_applicable_to_unclassified_balance_sheet`) est
  **inexact** dans ce cas — la cause est en amont. Point ouvert §7.

### 3.3 Les six sans coût de la dette mesuré

CVX, CAT, NEE, WMT, BHP, RIO : `interest_expense` n'est tagué ni à l'exercice
de référence, ni dans les trois précédents.

- **RIO** est le cas nommé du chantier : `xbrl_facts` écarte délibérément
  l'IFRS `FinanceCosts` (plus large que la charge d'intérêts — SAP 2025 :
  1 377 contre 492 M€), et aucun autre tag ne la porte. Le coût de la dette
  est `null`, le WACC aussi, et les deux le disent.
- **Aucun repli sur un rendement Moody's.** Une référence de signature n'est
  pas le coût de CETTE dette. Les deux rendements restent servis à côté, y
  compris quand le taux mesuré est `null` — une référence n'est pas un repli.

### 3.4 Le repli d'exercice, et la mesure qui l'a imposé

**AAPL a cessé de taguer sa charge d'intérêts.** La chaîne `interest_expense`
s'arrête à **FY2023** (3 933 M$) alors que l'exercice de référence est FY2025
et que la dette long terme dépasse 85 Md$ : Apple l'a fondue dans « Other
income/(expense), net ».

Servir `null` reviendrait à dire « Apple n'a pas de coût de la dette », ce qui
est faux. Le taux est donc pris sur **l'exercice le plus récent qui en porte
un**, et son âge est servi (`fiscal_year_used`, `years_before_reference`).

**Plafond : trois exercices**, et la raison est mesurable — entre 2021 et 2023
le taux directeur américain est passé de 0 à plus de 5 %, donc un taux emprunté
au-delà a traversé un cycle de taux entier et ne décrit plus le même
instrument. Au-delà : `interest_expense_not_reported_within_lookback`.

Distribution de `years_before_reference` sur les 18 taux mesurés du panel :
**17 à 0** (exercice de référence), **1 à 2** (AAPL).

### 3.5 Les six sans capitalisation

| émetteur | motif servi |
|---|---|
| RIO, SHEL, BHP | `foreign_private_issuer_adr_ratio_unknown` (déposants 20-F) |
| SAP, ASML, TM | `quote_currency_differs_from_presentation_currency` |

Ce sont **les deux mêmes conditions que l'Altman Z d'origine**, pour les deux
mêmes raisons. Conséquence mesurée et assumée : **la valeur par action n'est
servie qu'en dollars.** La branche euro du taux sans risque n'est donc pas
morte pour autant — elle sert le coût des fonds propres de SAP (7,14 %) et
d'ASML (9,40 %), et surtout elle empêche la faute qui compte : appliquer un
taux américain à des flux en euros (5,01 % contre 3,18 %, **183 points de
base**).

### 3.6 Les six sans FCFF, alors que le WACC est servi

MSFT, GOOGL, INTC : pas de `depreciation_amortization` à l'exercice de
référence. JNJ, PFE : pas de `OperatingIncomeLoss` — `xbrl_facts` refuse
délibérément le repli sur le résultat avant impôt (Apple 2012 : 55 241 contre
55 763 M$). VZ : pas de `capex`.

Ce sont des limites de couverture **amont**, héritées et nommées, pas des
refus de ce module. Elles sortent en `missing_inputs` avec le nom du poste et
de l'exercice.

---

## 4. Ce que l'absence d'`accounts_payable` empêche — mesuré

`accounts_payable` n'est pas dans les **35 concepts** d'`xbrl_facts`. Sont
présents `accounts_receivable` et `inventory`, c'est-à-dire **les deux emplois
du besoin en fonds de roulement sans la ressource qui les finance**.

Conséquence : `ΔBFR` n'est pas calculé, et **il n'est pas approximé sur les
deux postes disponibles**. Un ΔBFR à sens unique ressemblerait trait pour trait
à un ΔBFR complet — c'est la famille de faute que le dépôt refuse partout
(« un montant converti ressemble trait pour trait à un montant publié »).

**Le sens du biais est servi**, parce qu'un trou nommé sans son sens laisse
croire que l'erreur est symétrique :

- société en croissance dont le BFR augmente (ΔBFR > 0) : exclure le ΔBFR
  **SURESTIME** le flux libre, donc **surestime** la valeur du DCF direct et
  **sous-estime** la croissance implicite du DCF inversé ;
- société financée par son poste fournisseurs (ΔBFR < 0) : biais inverse.

**Ordre de grandeur, mesuré sur les postes qu'on a.** AAPL, FY2024 → FY2025 :
créances 33 410 → 39 777 M$, stocks 7 286 → 5 718 M$, soit **+4 799 M$**
d'emplois supplémentaires — **4,3 %** d'un FCFF de 111 264 M$. Et ce chiffre
est le MAJORANT du terme manquant, pas le terme : la part financée par les
fournisseurs viendrait s'en retrancher, et c'est elle qu'on n'a pas.

Deux conclusions, et la seconde est celle qui tranche :

- l'ordre de grandeur est de quelques points de pourcentage sur le flux, donc
  bien moins d'un point sur la croissance implicite. **Ce n'est pas le terme
  qui décide** ;
- il n'en reste pas moins à SENS INCONNU tant que le poste fournisseurs
  manque. Servir 4 799 M$ comme « le ΔBFR » serait servir un majorant sous le
  nom d'une mesure — exactement ce que l'exclusion évite.

Ce qu'il faudrait pour rouvrir : ajouter `accounts_payable` à `CONCEPTS`
(us-gaap `AccountsPayableCurrent`, IFRS `TradeAndOtherCurrentPayables`), ce qui
impose une mesure de couverture sur le bulk et un bump de
`_FUNDAMENTALS_LONG_CACHE_VERSION` — hors périmètre de ce chantier. Point
ouvert §7.

---

## 5. Un défaut de tag mesuré sur le capex — EOG

C'est la mesure la plus importante de cette Phase 0, et elle ne corrige rien.

| tag | valeur FY2025 | dans la chaîne `capex` ? |
|---|---:|---|
| `PaymentsToAcquireOilAndGasProperty` | **269 M$** | **oui** (servi) |
| `PaymentsToAcquireOilAndGasPropertyAndEquipment` | **6 115 M$** | **non** |
| `PaymentsToAcquireBusinessesNetOfCashAcquired` | 4 451 M$ | non (acquisitions) |
| `NetCashProvidedByUsedInInvestingActivities` | −10 936 M$ | — |

La chaîne retient les **acquisitions de gisements** (269 M$, 1,2 % du chiffre
d'affaires) et rate **l'investissement de développement** (6 115 M$, 27,0 %).
Pendant ce temps, les amortissements d'EOG valent 4 461 M$ : le capex servi
vaut **6,0 %** de la dotation.

Effet direct, recalculé à la main avec le tag manquant : le FCFF d'EOG sort à
**9 190 M$** là où `6 385 × (1 − 21,72 %) + 4 461 − 6 115` donne **3 344 M$**,
soit **2,7 fois trop**. La croissance implicite sort à **−7,32 %** et la valeur
par action du scénario central à **901 $** contre un cours de 145,47 $.

**Rien n'est corrigé ici, et c'est délibéré.** Une chaîne de concepts est une
hiérarchie de sens mesurée ; la changer déplace `/fundamentals/long`,
`/quality` et les 7 007 lignes du bulk, et impose un bump de
`_FUNDAMENTALS_LONG_CACHE_VERSION`. Le faire sur **un** émetteur mesuré serait
exactement ce que la doctrine du dépôt interdit.

**Mais l'écart est SERVI**, parce qu'un écart silencieux est une omission
silencieuse. `free_cash_flow.capex_coherence` porte le ratio capex /
amortissements et sa position en vocabulaire descriptif
(`capex_below_depreciation` / `capex_at_or_above_depreciation`), recopiée dans
`dcf_fcff` où la valeur par action se lit. Le critère n'est pas une heuristique
d'absurdité : **une entreprise en activité ne peut pas durablement investir
moins que ses amortissements.**

Distribution sur les 8 émetteurs à DCF inversé servi :

| émetteur | capex / D&A | position |
|---|---:|---|
| NVDA | 2,13 | au-dessus |
| KO | 2,01 | au-dessus |
| MU | 1,90 | au-dessus |
| PEP | 1,28 | au-dessus |
| AAPL | 1,09 | au-dessus |
| HD | 1,05 | au-dessus |
| T | 0,998 | **en dessous** (limite) |
| EOG | **0,06** | **en dessous** |

Un seul cas franc sur huit, et c'est celui dont le tag est en cause.

---

## 6. Exemples chiffrés, bout en bout (2026-09-18, cours du 2026-09-17)

Horizon 10 ans, croissance perpétuelle 2 %, prime 4,09 % (Damodaran
2026-09-01), taux sans risque 5,01 % (`DGS10`, 2026-09-16).

### 6.1 Les termes du WACC

| | AAPL | KO | HD | EOG |
|---|---:|---:|---:|---:|
| bêta brut | 1,183 | 0,258 | 0,840 | 0,557 |
| **bêta de Blume (retenu)** | **1,122** | **0,503** | **0,893** | **0,703** |
| R² | 0,516 | **0,069** | 0,337 | **0,085** |
| séances | 1 254 | 1 254 | 1 254 | 1 254 |
| indice | ^GSPC | ^GSPC | ^GSPC | ^GSPC |
| coût des fonds propres | 9,60 % | 7,07 % | 8,66 % | 7,89 % |
| coût de la dette (exercice) | 3,66 % (FY2023) | 3,80 % (FY2025) | 4,37 % (FY2026) | 3,70 % (FY2025) |
| position vs Moody's | sous Aaa | sous Aaa | sous Aaa | sous Aaa |
| taux d'impôt appliqué | 15,61 % | 17,88 % | 23,90 % | 21,72 % |
| poids des fonds propres | 98,24 % | 89,63 % | 84,70 % | 90,92 % |
| **WACC** | **9,49 %** | **6,66 %** | **7,84 %** | **7,43 %** |

Deux choses à lire dans ce tableau, et elles sont dans le payload :

- **les quatre taux effectifs sont sous le rendement Aaa** (6,00 %). Ce n'est
  pas une anomalie : ce sont des dettes contractées avant le cycle de hausse,
  et un rendement de marché est le coût d'une dette qu'on émettrait
  aujourd'hui. C'est exactement pourquoi les deux sont servis, et pourquoi
  c'est le taux mesuré qui est retenu.
- **le R² de KO (0,069) et d'EOG (0,085)** dit que l'indice n'explique presque
  rien. Un bêta à ce R² est une coordonnée, pas une mesure de sensibilité — et
  c'est l'ajustement de Blume qui empêche le coût des fonds propres de KO de
  tomber à 6,07 % sur un bêta brut de 0,258.

### 6.2 Croissance implicite, valeur par action, sensibilité

| | AAPL | KO | HD | EOG |
|---|---:|---:|---:|---:|
| cours | 337,00 $ | 88,06 $ | 302,51 $ | 145,47 $ |
| FCFF de référence | 111,26 Md$ | 10,24 Md$ | 15,73 Md$ | 9,19 Md$ |
| **croissance implicite (10 ans)** | **18,51 %** | **9,59 %** | **5,28 %** | **−7,32 %** |
| … à ±1 pt de prime et de croissance perpétuelle | 14,25 → 21,99 % | 5,71 → 12,54 % | 1,62 → 8,14 % | −10,22 → −5,09 % |
| croissance réelle du CA, 5 ans | 8,68 % | 7,75 % | 4,51 % | 15,46 % |
| croissance réelle du flux libre, 5 ans | 13,26 % | 5,74 % | 2,41 % | `null` |
| **valeur par action, scénario central** | **162,86 $** | **76,56 $** | **288,51 $** | **901,04 $** |
| … bas / haut | 116,51 / 224,93 | 50,42 / 112,47 | 147,58 / 489,67 | 667,26 / 1 207,51 |
| … à ±1 pt (grille) | 130,62 → 219,39 | 59,75 → 108,31 | 224,05 → 406,43 | 707,20 → 1 259,77 |
| marge de sécurité, central | −51,7 % | −13,1 % | −4,6 % | +519,4 % |

**HD est l'exemple qui justifie la règle 2 à lui seul.** Sa valeur centrale
(288,51 $) est à 4,6 % sous le cours : lue seule, elle ressemble à une
conclusion. La grille dit que **le même modèle, à ±1 point de prime de risque
et de croissance perpétuelle, donne de 224 $ à 406 $**, soit de −26 % à +34 %
autour du cours. Il n'y a pas de conclusion à tirer, et la grille est ce qui le
montre.

**AAPL illustre la règle 3.** « La valeur est 163 $ contre un cours de 337 $ »
est une affirmation fragile qui dépend de six hypothèses. « Le cours suppose
18,5 % de croissance du flux libre par an pendant dix ans, contre 13,3 %
réalisés sur les cinq dernières années » est un fait sur le cours, pas une
opinion sur la société — et il est lisible sans connaître aucune des
hypothèses du modèle direct.

**EOG est le contre-exemple, et il est servi comme tel** : sa valeur par action
de 901 $ contre un cours de 145 $ est l'effet du tag de capex du §5, signalé
par `capex_coherence` à 0,06.

### 6.3 Deux cas extrêmes du panel, servis sans écrêtage

- **NVDA** : croissance implicite **23,52 %** contre une croissance réelle du
  chiffre d'affaires de **66,90 %** sur cinq ans. Le cours suppose donc
  nettement **moins** que l'histoire — la lecture inverse de celle qu'on
  attendait, et c'est le genre de chose que seul le DCF inversé rend visible.
- **MU** : croissance implicite **70,94 %** sur un FCFF de référence de
  1,13 Md$, c'est-à-dire un creux de cycle. Aucun écrêtage : c'est la grille de
  sensibilité et le FCFF servi qui rendent le chiffre lisible, pas un plafond
  arbitraire qui le cacherait. Même doctrine que les Z″ à −5 000 000 de
  `/quality`.

### 6.4 AIXA.DE

**404 `out_of_coverage`, avant tout appel réseau.** `AIXA.DE` ne passe pas la
regex `^[A-Z]{1,5}$` de `_require_us_coverage`, exactement comme sur
`/fundamentals/long` et `/quality`. Corps plat :
`{"error": "out_of_coverage", "detail": "…", "symbol": "AIXA.DE"}`. Aucun DCF
n'est calculable pour un émetteur qui ne dépose pas à la SEC : il n'y a pas de
séries comptables à lire. Verrouillé par
`test_a_non_us_ticker_is_404_out_of_coverage_before_any_call`.

---

## 7. Points ouverts, avec ce qu'il faudrait pour les fermer

1. **`PaymentsToAcquireOilAndGasPropertyAndEquipment` absent de la chaîne
   `capex`** (§5). Fermeture : mesurer sur `companyfacts.zip` combien
   d'émetteurs portent ce tag et ce que l'insertion déplace sur les CAGR de
   capex du bulk, puis l'ajouter **avant**
   `PaymentsToAcquireOilAndGasProperty` (le plus large devant sa composante) et
   bumper `_FUNDAMENTALS_LONG_CACHE_VERSION` v5 → v6. PR dédiée : elle touche
   `/fundamentals/long`, `/quality` et le screener.
2. **`accounts_payable` absent de `CONCEPTS`** (§4) : même forme de fermeture,
   même bump.
3. **XOM sert un payload `/fundamentals/long` vide** (§3.2), et la raison
   servie par ce module (`bilan non classé`) est alors inexacte. À diagnostiquer
   dans `xbrl_facts` / `EDGARService`, pas ici.
4. **La valeur par action n'existe qu'en dollars** (§3.5). La rouvrir pour un
   déposant 20-F demanderait le ratio ADR, qui n'est pas dans les companyfacts
   ; pour un émetteur en euros coté en dollars, un taux de change daté et nommé
   — faisable (le dépôt en sert un, référence BCE) mais c'est une décision de
   change, à prendre pour elle-même.
5. **Croissance CONSTANTE sur la période explicite**, pas de profil dégressif.
   C'est la convention qui rend la croissance implicite nommable (« X % par an
   pendant N ans »). Un profil qui s'estompe donnerait un nombre qu'on ne
   saurait pas nommer ; s'il est voulu un jour, il lui faudra sa propre
   grandeur servie.
6. **Le bêta est régressé contre l'indice de `/risk-metrics`**, qui pour RIO
   est `^FTSE` avec `currency_mismatch` et `close_time_mismatch` — bêta
   quotidien 0,951, hebdomadaire 1,083. Le payload sert les drapeaux ; le
   chantier n'a pas changé le mapping.
