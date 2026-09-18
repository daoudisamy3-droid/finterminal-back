# Phase 0 — découverte par le haut : ce que les sources exposent VRAIMENT

**Date des mesures** : 2026-09-18. **Branche** : `feat/sectors-and-discovery`.
**Base** : `main` (03e5930). **Environnement** : yfinance 0.2.66, pandas 3,
Python 3.13, Windows.

Ce document porte les mesures. La décision est dans `docs/sectors-discovery.md`.

> Rien ici n'est supposé. Chaque ligne a été obtenue en appelant la source, et
> les scripts de mesure vivent dans le scratchpad de la session ; ce qui devait
> survivre a été figé en fixtures par
> `python -m scripts.extract_discovery_fixtures`.

---

## 0. La leçon de méthode du chantier : une mesure fausse, attrapée par un test

Le premier relevé de `yf.Sector(...).overview` annonçait « **les nombres
arrivent en chaînes** » — `market_weight` valant `"0.32751805"` et
`companies_count` `"861"`. C'était **faux**, et le code de production a porté
cette phrase en commentaire pendant une heure.

La cause : le script de relevé affichait `{k: str(v)[:300] for ...}`. Il avait
lui-même converti ce qu'il prétendait mesurer. Les types réels sont `float`,
`int` et `str` selon le champ.

C'est `test_overview_numbers_arrive_already_typed_and_the_unit_is_named` qui l'a
attrapé, en échouant sur la fixture réelle. **Une mesure faite à travers une
conversion ne mesure que la conversion** — au même titre que le `head -c 400`
qui coupait le code HTTP d'un `curl -w`, déjà en doctrine.

La conversion reste dans le code, pour deux raisons qui n'ont rien à voir avec
le type d'origine : elle neutralise `NaN` (qui n'est pas du JSON valide) et
elle renomme `market_cap` en `market_cap_usd`, l'unité n'étant écrite nulle
part chez Yahoo.

---

## 1. `yf.Sector` — l'API exposée par la version INSTALLÉE

`dir()` sur la classe de yfinance 0.2.66, pas sur la documentation en ligne :

| propriété | type rendu | mesuré sur `technology` |
|---|---|---|
| `overview` | `dict`, **7 clés** | cf. §1.1 |
| `top_companies` | `DataFrame`, index `symbol` | **50 lignes**, colonnes `name`, `rating`, `market weight` |
| `industries` | `DataFrame`, index `key` | **12 lignes**, colonnes `name`, `symbol`, `market weight` |
| `top_etfs` | `dict` symbole → nom | **10** |
| `top_mutual_funds` | `dict` symbole → nom | **10** |
| `research_reports` | `list[dict]` | **4** |
| `symbol` | `str` | `^YH311` |
| `name`, `key`, `ticker` | `str`, `str`, `Ticker` | — |

### 1.1 Les 7 clés d'`overview`

`companies_count`, `market_cap`, `market_weight`, `industries_count`,
`employee_count`, `description`, `message_board_id`. Aucune date, **aucun
horodatage** : la fraîcheur d'un poids sectoriel n'est lisible nulle part dans
la réponse.

### 1.2 Les onze secteurs, mesurés un par un

| clé | poids de marché | industries | sociétés | temps | somme des 50 poids |
|---|---:|---:|---:|---:|---:|
| `technology` | 0,32752 | 12 | 861 | 0,385 s | 0,899 |
| `financial-services` | 0,13371 | 15 | 1 520 | 0,176 s | 0,773 |
| `industrials` | 0,10456 | 25 | 799 | 0,162 s | 0,761 |
| `healthcare` | 0,09365 | 11 | 1 128 | 0,173 s | 0,800 |
| `communication-services` | 0,09263 | 7 | 249 | 0,150 s | 0,992 |
| `consumer-cyclical` | 0,09052 | 23 | 573 | 0,150 s | 0,875 |
| `energy` | 0,04953 | 8 | 249 | 0,153 s | 0,923 |
| `consumer-defensive` | 0,04257 | 12 | 260 | 0,165 s | 0,965 |
| `basic-materials` | 0,02684 | 14 | 291 | 0,160 s | 0,931 |
| `real-estate` | 0,01985 | 12 | 257 | 0,170 s | 0,833 |
| `utilities` | 0,01862 | 6 | 109 | 0,150 s | 0,974 |

**Somme des onze poids : 1,000000013.** L'univers est donc une partition, et
la somme est un contrôle d'intégrité gratuit — d'où `weights_sum` servi.

**La somme des 50 poids n'est PAS 1** (0,761 à 0,992) : ce sont les cinquante
premières sociétés d'un secteur qui en compte des centaines. Lire cette liste
comme le secteur entier surestimerait sa concentration de 8 à 24 points.

**La somme des poids d'industries d'un secteur vaut 1,0000001** (technologie,
12 industries).

Ces trois poids portent le MÊME nom chez Yahoo — `market weight` — et
mesurent trois choses différentes. C'est le piège principal de cette source.

### 1.3 L'univers est US — vérifié, pas supposé

Sur les **550** sociétés phares des onze secteurs : **0 symbole à suffixe de
place**. Le contrôle qui tranche, parce qu'il aurait pu prouver le contraire :

- `SKHY` (SK hynix, société **coréenne**) est au 5ᵉ rang de la technologie à
  4,33 %. Son `fullExchangeName` mesuré est **NasdaqGS**, sa devise **USD**,
  son `market` `us_market`. C'est une cotation américaine d'un émetteur
  étranger, pas une ligne de Séoul.
- À l'inverse, `TSM`, `ASML`, `SAP`, `SHEL`, `TM` et `BABA` — tous cotés aux
  États-Unis — ne sont dans **aucun** top 50. Les ADR ne sont donc pas
  systématiquement inclus.

Conclusion servie dans chaque payload : `universe: "us_listings"`. **Une
pondération de 32,75 % pour la technologie est celle du marché actions
américain, jamais celle du monde.**

### 1.4 Clé inconnue : 404 × 8, puis `None`, sans lever

`yf.Sector("not-a-sector").overview` rend `None` et `name` rend `None`.
yfinance journalise **huit** `Failed to get sector data … HTTP Error 404`
(sa propre boucle de réessai) et ne lève pas. Idem pour `yf.Industry`.

C'est ce qui rend la dégradation gracieuse possible sans `try/except` par
champ — mais les huit réessais coûtent, d'où la validation des clés de secteur
**avant** l'appel (422).

### 1.5 Rate limiting mesuré en séance

Après une quarantaine d'appels sectoriels en quelques minutes :

```
Failed to get sector data for 'technology' reason: Too Many Requests. Rate limited. Try after a while.
```

Yahoo limite, sans en-tête `Retry-After` ni quota publié. Constaté aussi en
plein essai de routes : un secteur sur onze est tombé, la vue est sortie en
200 avec `missing_sectors` et **n'a pas été cachée** — le comportement voulu.

C'est la justification chiffrable du cache de 24 h : le coût d'un appel de
trop n'est pas un chiffre périmé, c'est un blocage.

---

## 2. `yf.Industry` — ce qu'elle ajoute, et ses deux pièges

| propriété | mesuré sur `semiconductors` |
|---|---|
| `overview` | mêmes 7 clés, `industries_count` à `None` |
| `top_companies` | **49** lignes (50 sur `software-infrastructure`, **10** sur `banks-diversified`, **11** sur `drug-manufacturers-general`, **12** sur `gold`) |
| `top_performing_companies` | **5** lignes, colonnes `name`, `ytd return`, `' last price'`, `'target price'` |
| `top_growth_companies` | **5** lignes, colonnes `name`, `ytd return`, `' growth estimate'` |
| `sector_key` / `sector_name` | `technology` / `Technology` |

Huit industries sondées, huit réponses ; `bad-key-xyz` → 404 × 8 puis `None`.

### 2.1 Deux noms de colonnes commencent par une ESPACE

`' last price'` et `' growth estimate'`, espace initiale comprise. Un accès par
nom littéral marche aujourd'hui et casse le jour où l'espace disparaît — et
inversement. D'où un lecteur de colonne insensible aux espaces de bord.

### 2.2 `ytd return` et `growth estimate` sont des RATIOS, pas des pourcentages

Mesuré sur `semiconductors` :

| symbole | `ytd return` | `growth estimate` |
|---|---:|---:|
| MU | 2,4249 | **5,846** |
| SMTC | 1,4181 | 3,857 |
| MXL | 3,3024 | — |

`5.846` est **+584,6 %**, pas 5,8 %. Multiplier par 100 en silence, ou ne pas
le faire sans le dire, produit un chiffre cent fois faux. Décision : servis
tels quels sous des noms qui portent l'unité (`ytd_return_ratio`,
`growth_estimate_ratio`).

### 2.3 `top_performing_companies` porte un objectif d'analyste

Colonne `target price` (MXL : cours 74,99, objectif 94,55). Relayée telle
quelle à côté du cours, **jamais** transformée en « potentiel de +26 % » : cet
écart serait un verdict fabriqué par nous à partir d'un chiffre de tiers.

---

## 3. Deux champs de Yahoo écartés, et ce sont les deux seuls

### 3.1 `rating` — un verdict sans date, sans méthode, sans compte

Valeurs mesurées dans `top_companies` : `Strong Buy`, `Buy`, et `NaN` sur
**11 des 550** lignes. Aucune date, aucun nombre d'analystes, aucune
méthodologie.

Le dépôt sert déjà du consensus d'analystes là où il a du sens —
`/recommendations` et `/analyst-grades` rendent des **comptes datés**. Une
étiquette « Strong Buy » posée à côté d'une pondération sectorielle se lirait
comme un avis du terminal sur les sociétés phares du secteur.

### 3.2 `research_reports` — texte Morningstar sous copyright

Structure mesurée : `id`, `headHtml`, `provider` (`Morningstar`),
`targetPrice` (490,0), `targetPriceStatus`, **`investmentRating`**
(`Bearish`), `reportDate`, `reportTitle`, `reportType`. Même raison que
`rating`, aggravée d'un doute de licence sur du texte éditorial de tiers.

**C'est tout ce qui est retiré.** Le reste est relayé, nommé et daté par la
fraîcheur du cache.

---

## 4. `yf.Search` et `yf.Lookup` — qualité mesurée sur un panel de 20 noms

Panel construit pour couvrir US, Europe, Asie, micro-capitalisations, un titre
**absent de notre table `universe`**, un accent, et un contrôle négatif.

### 4.1 Champs rendus par `yf.Search(...).quotes`

`symbol`, `shortname`, `longname`, `exchange`, `exchDisp`, `quoteType`,
`typeDisp`, `score`, `isYahooFinance`, `sector`, `sectorDisp`, `industry`,
`industryDisp`, `dispSecIndFlag`, `index`. **Aucun ISIN.**

### 4.2 Le panel, premier rang et temps

| requête | 1ᵉʳ rang | place | n | temps | verdict |
|---|---|---|---:|---:|---|
| `AIXTRON` | `AIXA.DE` | XETRA | 7 | 0,18 s | ✅ **absent d'`universe`, trouvé** |
| `Aixtron SE` | `AIXA.DE` | XETRA | 7 | 0,16 s | ✅ identique |
| `Apple` | `AAPL` | NASDAQ | 5 | 0,17 s | ✅ |
| `Rio Tinto` | `RIO` | NYSE | 5 | 0,21 s | ⚠️ ADR devant `RIO.L` |
| `Nestle` | `NESN.SW` | Swiss | 5 | 0,17 s | ✅ |
| `Nestlé` | `NESN.SW` | Swiss | 5 | 0,18 s | ✅ **accent indifférent** |
| `Toyota` | `TM` | NYSE | 5 | 0,17 s | ⚠️ ADR devant `7203.T` |
| `Samsung Electronics` | `005930.KS` | Korea | 7 | 0,18 s | ✅ |
| `LVMH` | `MC.PA` | Paris | 6 | 0,16 s | ✅ |
| `Air Liquide` | `AI.PA` | Paris | 5 | 0,18 s | ✅ |
| `Taiwan Semiconductor` | `TSM` | NYSE | 7 | 0,16 s | ⚠️ ADR devant `2330.TW` |
| `Tencent` | `0700.HK` | Hong Kong | 5 | 0,16 s | ✅ |
| `Vox Royalty` | `VOXR` | NASDAQ | 3 | 0,16 s | ✅ |
| `TransMedics` | `TMDX` | NASDAQ | 7 | 0,17 s | ✅ |
| `EOG Resources` | `EOG` | NYSE | 7 | 0,19 s | ✅ |
| `Banco Santander` | `SAN` | NYSE | 5 | 0,38 s | ⚠️ ADR devant `SAN.MC` |
| `ASML` | `ASML` | NASDAQ | 7 | 0,19 s | ⚠️ ADR devant `ASML.AS` |
| `Infineon` | `IFX.DE` | XETRA | 5 | 0,17 s | ✅ |
| `Sanofi` | `SNY` | NASDAQ | 5 | 0,18 s | ⚠️ ADR devant `SAN.PA` |
| `zzzzzz-not-a-company` | — | — | **0** | 0,20 s | ✅ vide, sans erreur |

**19 sur 20 rendent la bonne société au premier rang.** Le seul « échec » est
le contrôle négatif, et il échoue correctement.

### 4.3 L'échec réel n'est pas de trouver, c'est de choisir la place

Sept requêtes sur vingt placent l'**ADR américain devant la cotation
principale** : Rio Tinto, Toyota, Taiwan Semiconductor, Banco Santander, ASML,
Sanofi (et Apple, dont les rangs 2-3 sont des **contrats à terme** CME).

Ce n'est pas une erreur de Yahoo — c'est son classement, orienté audience
américaine. Mais **un appelant qui prend le premier résultat prend l'ADR sans
le savoir**, et un ADR n'a ni la même devise, ni la même liquidité, ni le même
régime fiscal, ni le même ratio que l'action sous-jacente (un ADR de BP vaut
six actions).

C'est ce qui a décidé le **groupement par société** avec `is_us_listing` par
ligne, plutôt qu'une liste à plat.

Deux pièges de collision mesurés au passage : `SAN` est le Santander à New
York mais `SAN.PA` est **Sanofi** à Paris ; `SNY.TO` et `AAPL.TO` sont des
**CDR** canadiens, typés `ETF`.

### 4.4 Le groupement est une heuristique, et son contre-exemple est rassurant

Yahoo ne rend **aucun identifiant d'émetteur**. Le groupement se fait sur
(nom normalisé, secteur, industrie). Deux sociétés homonymes du même secteur
seraient fusionnées à tort.

Le cas qui aurait pu casser : `Banco Santander` rend `SAN` (Espagne), `BSBR`
(Brésil) et `BSAC` (Chili) — trois entités distinctes du même secteur. Elles
portent trois **noms** différents, donc elles restent séparées. Vérifié par
test.

### 4.5 `score` n'est pas comparable d'une requête à l'autre

| requête | `score` du 1ᵉʳ rang |
|---|---:|
| `Apple` | 430 464 |
| `ASML` | **36 168 000** |
| `Rio Tinto` | 26 148 |
| `Vox Royalty` | 20 314 |

Trois ordres de grandeur d'écart. Ce n'est pas une pertinence normalisée :
**non servi**.

### 4.6 `yf.Lookup` — par PRÉFIXE de symbole, et il sert des PRIX

Colonnes mesurées : `exchange`, `fulldayChange`, `fulldayChangePercent`,
`fulldayPrice`, `industryLink`, `industryName`, `quoteType`, `rank`,
`regularMarketChange`, `regularMarketPercentChange`, `regularMarketPrice`,
`shortName`.

Deux constats :

- **C'est un classement par préfixe, pas par pertinence.** `RIO` rend `RIOT`
  (Riot Platforms, sans rapport) au 2ᵉ rang. `005930` rend une
  **cryptomonnaie** (`005930-USD`) au 2ᵉ rang.
- **Cinq champs de prix** traversent la réponse. Un payload de résolution de
  symbole se cache des jours ; un prix vit soixante secondes. Les garder
  imposerait un TTL de 60 s à une donnée qui change tous les dix ans.

`AIXA` → `AIXA.DE`, `AIXA.F`, `AIXA.DU`, `AIXAD.XD`, `AIXA.SW`, `AIXA.MU` :
la recherche par préfixe est le bon outil pour énumérer les places d'un même
symbole.

---

## 5. L'ISIN de yfinance est FAUX hors États-Unis — la mesure décisive

`yfinance.Ticker.isin` est annoté `*** experimental ***` dans `base.py:654` et
**n'interroge pas Yahoo** : il appelle
`markets.businessinsider.com/ajax/SearchController_Suggest`, cherche par
`shortName`, et — c'est la ligne qui coûte — **quand il ne trouve pas le
ticker exact, il retombe sur `'"|'`, c'est-à-dire la PREMIÈRE ligne de la page
de résultats.**

| symbole | ISIN rendu | ISIN réel | ce que c'est |
|---|---|---|---|
| `AAPL` | `US0378331005` | idem | juste |
| `RIO` | `US7672041008` | idem | juste |
| `EOG` | `US26875P1012` | idem | juste |
| `ASML.AS` | **`AR0725224551`** | `NL0010273215` | ISIN **argentin** |
| `MC.PA` (LVMH) | **`CA50244Q1037`** | `FR0000121014` | ISIN **canadien** |
| `AIXA.DE` | `-` | `DE000A0WMPJ6` | absent |
| `RIO.L` | `-` | `GB0007188757` | absent |

**Et la validation par clé de contrôle n'est aucune défense** : passés à
`app.utils.isin.is_valid_isin`, `AR0725224551` et `CA50244Q1037` rendent tous
deux `True`. Ce sont de **vrais** ISIN — d'autres sociétés.

Un identifiant faux qui passe son propre contrôle d'intégrité est le pire cas
que ce dépôt connaisse, et il est ici **systématique sur les cotations hors
États-Unis**, c'est-à-dire exactement celles pour lesquelles on voudrait un
ISIN. S'y ajoute que ce serait un **troisième fournisseur**
(`businessinsider.com`) sans limiteur ni contrat.

Coût mesuré au passage : 0,77 à 0,87 s par appel.

**Décision : aucun ISIN n'est servi.** Pas « servi avec un avertissement » —
le lecteur retient l'identifiant, pas l'astérisque, et un ISIN sert à faire une
jointure, pas à être lu.

---

## 6. multpl.com — la page mesurée AVANT le parseur

### 6.1 Ce que les pages rendent

| page (`/table/by-month`) | HTTP | poids | temps | lignes | départ |
|---|---|---|---|---|---|
| `shiller-pe` | 200 | 149 319 o | 0,23 s | 1 869 | 1871-02 |
| `s-p-500-pe-ratio` | 200 | 149 486 o | 0,06 s | 1 870 | 1871-01 |
| `s-p-500-dividend-yield` | 200 | 151 720 o | 0,06 s | 1 870 | 1871-01 |
| `s-p-500-earnings-yield` | 200 | 149 846 o | 0,07 s | 1 870 | 1871-01 |

Structure : **une seule** `<table id="datatable">`, en-tête
`<th>Date</th><th>Value</th>`, un `<caption>` qui explique le marqueur
d'estimation. `robots.txt` ne contient qu'une ligne `Sitemap:` — ni
`Disallow`, ni `Crawl-delay`. **Aucun en-tête `Last-Modified`** : la fraîcheur
n'est lisible que dans la dernière date de la série.

### 6.2 Le piège qui a fait échouer le premier parseur : `&#x2002;`

Une cellule non estimée s'écrit :

```html
<td>
&#x2002;
40.99
</td>
```

Une expression régulière qui retire les balises puis cherche un nombre lit
**2002** — le `x2002` de l'entité EN SPACE. Mesuré : les quatre séries
sortaient à `2002.0`. Un P/E de 2002 est absurde, mais il fallait le regarder ;
et sur une série de ratios, la valeur est simplement *plausible*.

**`html.unescape` AVANT toute lecture de nombre**, jamais après. Verrouillé par
`test_the_entity_x2002_is_not_read_as_the_number_2002`.

### 6.3 La première ligne n'est pas un point de la série

Elle porte la date du **jour** (`Sep 17, 2026`) et duplique le mois courant,
présent à la ligne suivante. La garder donne deux points de septembre, dont un
daté d'un jour quelconque qui ne se joint sur rien. Sortie sous `current`.

### 6.4 Deux conventions de date sur la MÊME page « by-month »

| série | 1ᵉʳ point de série | dernier point |
|---|---|---|
| `shiller-pe` | `Sep 1, 2026` | `Feb 1, 1871` |
| `s-p-500-pe-ratio` | `Sep 1, 2026` | `Jan 1, 1871` |
| `s-p-500-earnings-yield` | `Sep 1, 2026` | `Jan 1, 1871` |
| `s-p-500-dividend-yield` | **`Sep 30, 2026`** | **`Jan 31, 1871`** |

Le rendement du dividende date en **fin** de mois, les trois autres au
**premier**. Comparer deux séries sur l'égalité de `date` échouerait sur un
mois entier, sans erreur. D'où `month` (`YYYY-MM`) servi à côté de `date` :
**c'est `month` qui se joint.**

### 6.5 Les estimations sont marquées, et leur nombre varie par série

Marqueur : `<abbr title="Estimate">`. Mesuré : **0** sur le CAPE, **4** sur
chacune des trois autres — les mois dont les bénéfices trimestriels ne sont pas
tous publiés. Ce n'est pas la PRÉVISION que la doctrine écarte (cf. `GDPNOW`) :
c'est une valeur courante provisoire, servie avec son étiquette et **exclue de
la distribution historique**.

### 6.6 L'unité est dans la CELLULE

Les rendements portent `%` après le nombre, les ratios non — rien dans
l'en-tête ne le dit. L'unité est donc lue par point puis vérifiée **homogène** ;
une table mixte est refusée plutôt que servie sous une unité choisie au hasard.

### 6.7 Contrôles de plausibilité — ce qui valide vraiment le parseur

| série | min | max |
|---|---|---|
| CAPE | **4,78** (déc. 1920) | **44,19** (déc. 1999, bulle internet) |
| P/E | 5,31 (déc. 1917) | **123,73** (mai 2009, bénéfices effondrés) |
| rendement du dividende | 1,06 % (sept. 2026) | **13,84 %** (juin 1932) |
| rendement des bénéfices | 0,81 % (juin 2009) | 18,82 % (déc. 1917) |

Ces quatre extrêmes tombent aux dates que l'histoire financière attend. Un
parseur qui lirait la mauvaise colonne passerait un test de format et
échouerait ici — c'est pourquoi les tests épinglent les **mois** des extrêmes
plutôt que des valeurs.

### 6.8 Fragilité, nommée

Aucun contrat, aucun schéma, aucun versionnage, aucun en-tête de fraîcheur,
site personnel. Trois changements suffiraient à casser : l'`id` de la table,
la structure `<td>date</td><td>valeur</td>`, le marqueur `<abbr>`. Le parseur
**refuse de servir** (unité inattendue, aucune ligne, unités mixtes) plutôt que
de servir un nombre lu au mauvais endroit.

---

## 7. FRED `CP` et `CPATAX` — le dénominateur qui manquait

Mesuré par `fredgraph.csv` (sans clé, aucune clé FRED n'étant disponible dans
cet environnement) :

| série | points | départ | dernier point | valeur |
|---|---:|---|---|---:|
| `CP` | **318** | 1947-01-01 | 2026-04-01 | **4 302,416** |
| `CPATAX` | **318** | 1947-01-01 | 2026-04-01 | **3 921,445** |

Mois distincts : `{01, 04, 07, 10}` → **trimestrielles**, vérifié sur les dates
plutôt que lu sur une fiche. Les ordres de grandeur situent l'unité en
**milliards de dollars** au taux annuel désaisonnalisé.

**L'écart entre les deux vaut 380,971 Md$, soit 8,9 %.** `CP` est le profit
après impôt **sans** les ajustements IVA et CCAdj, `CPATAX` **avec**. Deux
chiffres plausibles, tous deux appelés « profits des entreprises ». Servir
l'un seul choisirait à la place de l'appelant ; les servir côte à côte sous des
libellés qui **nomment** l'ajustement rend l'écart lisible.

---

## 8. Écrans prédéfinis Yahoo — le filtre est invisible dans le nom

`yf.screen(...)`, 15 écrans disponibles. Quatre retenus, mesurés :

| écran | temps | total | 1ᵉʳ rang | champs/ligne |
|---|---:|---:|---|---:|
| `day_gainers` | 0,35 s | 175 | SDGR +26,37 % | 88 |
| `day_losers` | 0,16 s | 59 | AN −10,49 % | 89 |
| `most_actives` | 0,18 s | 210 | NOK, 136,6 M titres | 94 |
| `most_shorted_stocks` | 0,16 s | **3 962** | **AEMD +374,13 %** | 77 |

La requête que yfinance envoie a été lue :

```
day_gainers = AND(percentchange > 3, region == 'us',
                  intradaymarketcap >= 2 000 000 000,
                  intradayprice >= 5, dayvolume > 15 000)
```

**« Les plus fortes hausses du jour » est donc « les plus fortes hausses parmi
les sociétés de plus de 2 Md$ cotées au-dessus de 5 $ ».** Le nom ne le dit pas.

Les quatre requêtes, LUES et non inférées :

| écran | capitalisation | prix | volume | variation |
|---|---|---|---|---|
| `day_gainers` | >= 2 Md$ | >= 5 $ | jour > 15 000 | > +3 % |
| `day_losers` | >= 2 Md$ | >= 5 $ | jour > 20 000 | < −2,5 % |
| `most_actives` | >= 2 Md$ | — | jour > 5 000 000 | — |
| `most_shorted_stocks` | **aucune** | > 1 $ | moyen 3 mois > 200 000 | — |

**Correction d'une inférence prise pour une mesure.** La première version de ce
document et de `SCREEN_FILTERS` annonçait que `most_shorted_stocks` n'avait
« aucun plancher ». Faux : il en a deux. Ce qui lui manque, et qui explique
`AEMD` à +374 % en tête de 3 962 lignes, c'est le plancher de
**capitalisation**, plus un prix plancher cinq fois plus bas (1 $ contre 5 $).
L'erreur venait de l'avoir déduit de la tête du classement au lieu de lire la
requête — **deuxième inférence du chantier prise pour une mesure**, après les
types d'`overview` (§0). Un test compare désormais chaque plancher servi au
`EquityQuery` que yfinance construit.

Décision : les critères sont **servis** (`filters`). Un classement dont on
connaît le filtre est une mesure ; un classement dont on l'ignore est une
impression.

Les onze autres écrans ne sont pas exposés : `undervalued_growth_stocks`,
`undervalued_large_caps`, `portfolio_anchors`, `aggressive_small_caps` portent
un **jugement dans leur nom même**.

77 à 94 champs par ligne : le brut est réduit à **dix**, sinon 50 lignes
approcheraient le plafond MCP de 200 Ko pour rien.

---

## 9. Ce qui n'a pas été mesuré, et pourquoi

- **La stabilité dans le temps des poids sectoriels.** Une seule journée
  d'observation. Le TTL de 24 h est justifié par les ordres de grandeur
  (32,75 % contre 1,86 %), pas par une série temporelle.
- **`yf.Market`, `funds_data`, `get_shares_full`, `ttm_*`** : hors périmètre
  de ce chantier, toujours non appelés (cf. `AUDIT_DATA.md` §2.2).
- **Les métadonnées FRED de `CP`/`CPATAX` par l'API** : aucune clé FRED n'est
  disponible dans cet environnement. Unité et fréquence sont déduites des
  **dates** et des **ordres de grandeur**, ce qui est dit plutôt que masqué.
  À revérifier sur la fiche FRED le jour où une clé est posée.
- **Le taux d'échec réel de multpl et de l'API interne Yahoo** dans la durée.
  Un `Too Many Requests` a été constaté en séance ; aucune fréquence n'a été
  établie.
