# Phase 0 — `funds_data` sur ISDW.L, et la garde « ce n'est pas un fonds »

**Date des mesures : 2026-10-04.** Pile figée et déclarée dans
`requirements.txt` : `yfinance==0.2.66`, `pandas==3.0.5`, `numpy==2.5.2`,
`curl_cffi==0.7.4`. Script de mesure reproduit en §7.

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence des
MESURES ; les décisions qu'elles fondent vivent dans
`docs/benchmark-isdw-composition.md`.

Toutes les mesures passent par une session `curl_cffi` `impersonate="chrome124"`
— la même que `YFinanceService.__init__`. **`repair=True` n'est jamais passé** :
il plante sur cette pile (`ValueError: output array is read-only`), et aucune
mesure d'ici n'en a besoin, `funds_data` n'étant pas une série de prix.

---

## 1. Les six champs de `funds_data` sur `ISDW.L` — quatre sont inutilisables

`yf.Ticker("ISDW.L").funds_data` répond. Ce qui suit est le relevé brut, champ
par champ, avec le verdict d'exploitabilité.

| attribut | type rendu | exploitable ? |
|---|---|---|
| `sector_weightings` | `dict` de 11 entrées | **oui** |
| `top_holdings` | `DataFrame` 10×2 | **oui**, et ce n'est PAS la composition complète (§3) |
| `asset_classes` | `dict` de 6 entrées | **oui** |
| `fund_overview` | `dict` de 3 entrées, 1 à `null` | **partiellement** (§5) |
| `description` | `str` **VIDE** | **non** (§5) — et c'est un piège sur un non-fonds (§6) |
| `fund_operations` | `DataFrame` 3×2 | **frais oui, encours NON** (§4) |
| `equity_holdings` | `DataFrame` 6×2 | **non** (§4.3) |
| `bond_holdings` | `DataFrame` 3×2, tout `null` | sans objet (fonds actions) |
| `bond_ratings` | `dict` `{us_government: 0.0}` | sans objet (fonds actions) |

### 1.1 `sector_weightings` — 11 secteurs, et la somme N'EST PAS 1,0000

```
realestate             0.0029
consumer_cyclical      0.0588
basic_materials        0.0950
consumer_defensive     0.0325
technology             0.4351
communication_services 0.0022
financial_services     0.0
utilities              0.0082
industrials            0.1302
energy                 0.1226  <- en réalité 0.122600004
```
(`energy 0.1125` et `healthcare 0.122600004` ; l'ordre amont est celui du dict.)

**CONTRADICTION MESURÉE avec le brief d'instruction, et elle compte.** Le brief
annonçait « somme = 1,0000 exactement ». Relevé :

```
sum(sector_weightings.values()) = 1.000000004
sum == 1.0                      -> False
sum - 1.0                       -> 4.000000108916879e-09
```

La cause est visible dans la valeur elle-même : `healthcare` vaut
**`0.122600004`** et non `0.1226`. C'est la signature d'un `float32` élargi en
`float64` quelque part en amont — le même artefact apparaît sur
`industrials`/`healthcare` de `top_holdings` (`0.025572801`, `0.014928499`) et
sur `Annual Holdings Turnover` (`0.32950002`).

**Conséquence directe sur le code : aucun test ne peut épingler `== 1.0`,** et
aucun invariant d'écart sectoriel ne peut exiger une somme nulle exacte. La
tolérance retenue est **`1e-6`**, soit 250 fois l'écart mesuré (`4e-9`) et très
en dessous du moindre poids réel (`communication_services`, `0.0022`). Un test
verrouille les deux bornes de ce choix.

**`financial_services` vaut `0.0`, et c'est un ZÉRO MESURÉ, pas un trou.**
Cohérent avec le filtre AAOIFI du fonds : l'intermédiation financière
conventionnelle est exclue par construction. Un payload qui omettrait la clé
laisserait croire « pas mesuré » là où la mesure dit « zéro ». Elle est donc
servie, à `0.0`, et nommée dans `zero_weight_sectors`.

### 1.2 `asset_classes` — exploitable

```
cashPosition 0.0032 · stockPosition 0.9968 · bondPosition 0.0
preferredPosition 0.0 · convertiblePosition 0.0 · otherPosition 0.0
```
Somme = 1,0 (les quatre zéros sont des zéros mesurés, pas des absences).
Les clés sont en **camelCase**, là où `sector_weightings` est en **snake_case** :
deux conventions dans le même objet amont, à ne pas « harmoniser » par
supposition — chacune est recopiée telle qu'elle a été mesurée, et la
normalisation vers snake_case est faite par une table explicite.

---

## 2. La nomenclature sectorielle — DEUX référentiels, 11 contre 11

C'est l'arbitrage central de l'élément « écarts sectoriels », et il ne peut pas
être résolu par rapprochement de chaînes : **aucune des 11 clés Yahoo n'est
égale à sa valeur GICS**, et deux d'entre elles sont des faux amis.

| côté benchmark (`sector_weightings`) | côté portefeuille (`universe.sector`) |
|---|---|
| référentiel Yahoo fund sector, **snake_case anglais** | **GICS niveau 1**, libellés capitalisés (`SECTOR_TAXONOMY = "gics_sector_level_1"`) |
| 11 clés, mesurées ci-dessus | 11 valeurs, toutes présentes dans l'univers (`docs/sector-exposure.md` §1) |

La correspondance mesurée est une **bijection 11↔11** :

| clé Yahoo | GICS niveau 1 | remarque |
|---|---|---|
| clé Yahoo | GICS niveau 1 | l'heuristique naïve |
|---|---|---|
| `communication_services` | Communication Services | passe |
| `energy` | Energy | passe |
| `industrials` | Industrials | passe |
| `utilities` | Utilities | passe |
| `technology` | Information Technology | **RATE** — un mot de plus côté GICS |
| `basic_materials` | Materials | **RATE** — un mot de moins |
| `financial_services` | Financials | **RATE** — un mot de moins |
| `consumer_cyclical` | Consumer Discretionary | **RATE** — synonyme |
| `consumer_defensive` | Consumer Staples | **RATE** — synonyme |
| `realestate` | Real Estate | **RATE** — césure absente |
| `healthcare` | Health Care | **RATE** — césure absente |

**Pourquoi une table explicite et pas une normalisation de chaînes — et la
mesure est PIRE que ce que le brief suggérait.** La règle « minuscules,
souligné → espace », appliquée aux 11 clés et comparée au libellé GICS en
minuscules, ne rapproche correctement que **4 paires sur 11**. Elle en rate
**7**, de trois façons :

- un libellé GICS qui porte un mot de PLUS (`technology` → `information
  technology`) ou de MOINS (`basic_materials` → `materials`,
  `financial_services` → `financials`) ;
- un synonyme sans recouvrement utile (`consumer_cyclical` → `consumer
  discretionary`, `consumer_defensive` → `consumer staples`) ;
- une césure que Yahoo ne met pas (`realestate` → `real estate`,
  `healthcare` → `health care`). Ces deux-là sont les plus traîtresses :
  l'écart ne tient qu'à une espace.

Quatre sur onze est pire qu'aucune correspondance : les 7 poids ratés tombent
hors du total, et l'écart sectoriel somme quand même presque à zéro — donc il
a l'air juste. `test_string_matching_would_get_SEVEN_of_eleven_pairs_WRONG`
rejoue l'heuristique et épingle les sept.

**Ce que la bijection N'EST PAS, et qu'il faut dire.** Elle rapproche des
**libellés**, pas des **constituants**. Yahoo et GICS ne classent pas chaque
société identiquement — un même émetteur peut être `technology` chez Yahoo et
`Communication Services` en GICS. Aucune mesure d'ici ne quantifie ce
désaccord : il faudrait la liste complète des constituants d'ISDW classés dans
les deux référentiels, et `top_holdings` n'en sert que 10 sur ~36 % du fonds
(§3). L'écart servi est donc un écart entre deux classifications, et le payload
le dit — c'est une limite nommée, pas un défaut caché.

---

## 3. `top_holdings` : 10 lignes, **36,43 % du fonds**

`DataFrame` 10×2, index = symboles, colonnes `Name` et `Holding Percent`.

| symbole | nom | poids |
|---|---|---:|
| MSFT | Microsoft Corp | 0,1376309 |
| MU | Micron Technology Inc | 0,0399684 |
| TSLA | Tesla Inc | 0,0372889 |
| AMD | Advanced Micro Devices Inc | 0,0288628 |
| ASML.AS | ASML Holding NV | 0,025572801 |
| XOM | ExxonMobil Holdings Corp | 0,024723101 |
| JNJ | Johnson & Johnson | 0,0245087 |
| CSCO | Cisco Systems Inc | 0,0164967 |
| INTC | Intel Corp | 0,014928499 |
| LRCX | Lam Research Corp | 0,014339 |

```
somme des 10 = 0.364319801  ->  36,43 %
reste non servi = 0.635680199  ->  63,57 %
```

**Ce n'est donc jamais « la composition » du fonds.** Le mot est réservé : le
payload sert `weight_covered`, `weight_not_covered` et
`is_complete_portfolio: false`, de sorte qu'un consommateur ne puisse pas
normaliser ces dix poids à 100 % en croyant tenir le fonds. Le libellé de
l'arborescence dit « principales positions » — c'est exactement ce qui est
servi.

`ASML.AS` dans l'index montre au passage que les clés sont des symboles Yahoo,
suffixe de place compris, et non des identifiants d'émetteur.

---

## 4. Les frais ne sont pas où l'arborescence les croit

### 4.1 `fund_overview` ne porte AUCUN frais

```
{"categoryName": null, "family": "BlackRock Asset Management Ireland - ETF",
 "legalType": "Exchange Traded Fund"}
```
Trois clés, et **`feesExpensesInvestment` est ABSENTE**. Chercher les frais là
rendrait `null` sur un fonds qui les publie.

### 4.2 Deux témoins, DEUX UNITÉS — le piège

| source | champ | valeur | unité |
|---|---|---|---|
| `funds_data.fund_operations` | ligne `Annual Report Expense Ratio` | **0.006** | **fraction** |
| `Ticker.info` | `netExpenseRatio` | **0.6** | **pourcentage** |

```
0.006 * 100 == 0.6  ->  True
```

Les deux disent **0,60 %**. Ils concordent exactement une fois les unités
réconciliées — et ils ne s'additionnent jamais. C'est la classe de défaut que
le dépôt a déjà payée sur les cotations en sous-unité (`GBp` ×100,
`docs/pence-total-return.md`) : deux nombres vrais, une unité implicite, et un
affichage faux d'un facteur 100.

**Mesure supplémentaire qui tranche le choix de source** :
`Ticker.info["annualReportExpenseRatio"]` vaut **`null`** sur ISDW.L. `.info`
ne porte donc qu'UN seul témoin de frais, et c'est celui en pourcentage.

### 4.3 `Total Net Assets` et les multiples d'`equity_holdings` : INEXPLOITABLES

`fund_operations` relevé en entier :

| ligne | `ISDW.L` | `Category Average` |
|---|---:|---:|
| Annual Report Expense Ratio | 0.006 | **`null`** |
| Annual Holdings Turnover | 0.32950002 | **`null`** |
| Total Net Assets | 220805.7 | **220805.7** |

**`Total Net Assets` est un artefact, et la colonne `Category Average` le
prouve** : elle RÉPÈTE la valeur du fonds, là où elle est `null` sur les deux
autres lignes. Un « average de catégorie » égal au fonds lui-même, exactement,
sur la seule ligne où les deux autres sont vides, n'est pas une moyenne.

Second témoin, irréconciliable : `Ticker.info["netAssets"]` =
**1 621 580 930.0** pour le même fonds. `220805.7` contre `1,62e9` ne se
rapprochent par aucun facteur simple (`1.62e9 / 220805.7 ≈ 7345`, qui n'est ni
1 000, ni un change, ni un nombre de parts plausible).

**ET `.info` se contredit lui-même sur cette quantité** — mesure non prévue par
le brief :
```
info["netAssets"]   = 1621580930.0   (float)
info["totalAssets"] = 1621580928     (int)
écart               = 2.0
```
Deux champs du même payload, pour la même grandeur, qui diffèrent de 2 unités.
L'écart est économiquement nul et épistémiquement parlant : il dit que ces
champs passent par une conversion de précision non maîtrisée en amont.

**Décision : AUCUN encours n'est servi.** Ni celui de `fund_operations` (un
artefact démontré), ni celui de `.info` (deux valeurs pour une grandeur, et un
second appel réseau au mode de panne dégradé du §6.3). L'élément
d'arborescence demande « principales positions, poids sectoriels, frais » :
l'encours n'y est pas, et servir le moins mauvais des deux témoins reviendrait
à arbitrer sans mesure.

`equity_holdings`, relevé :

| ligne | `ISDW.L` | `Category Average` |
|---|---:|---:|
| Price/Earnings | **0.03911** | `null` |
| Price/Book | 0.25421 | `null` |
| Price/Sales | 0.35337 | `null` |
| Price/Cashflow | 0.06201 | `null` |
| Median Market Cap | `null` | `null` |
| 3 Year Earnings Growth | `null` | `null` |

**Un P/E de 0,039 n'existe pas pour un fonds actions.** Lu à l'endroit,
`1/0.03911 = 25,6`, ce qui serait un P/E plausible — donc la valeur est
vraisemblablement un **rendement des bénéfices** (`E/P`) ou un inverse mal
étiqueté en amont. *Vraisemblablement* : aucune mesure d'ici ne le démontre, et
c'est exactement pourquoi ces quatre champs ne sont pas servis. Les servir
inversés serait inventer ; les servir sous le nom `Price/Earnings` serait servir
un faux. **Décision : aucun des quatre multiples n'est servi**, et le payload
nomme le refus avec sa mesure plutôt que de laisser un trou muet.

---

## 5. Deux champs `null`, et ils restent `null`

| champ | valeur mesurée | ce qui est servi |
|---|---|---|
| `description` | `""` (chaîne VIDE) | `null` |
| `fund_overview["categoryName"]` | `null` | `null` |
| `Ticker.info["category"]` | `null` | — (confirme le précédent) |

`""` → `null` est une normalisation, pas une invention : la règle existe déjà
dans le dépôt (`clean_sector`, `app/models/universe.py` — « une chaîne vide
n'est jamais un secteur »). Une chaîne vide servie telle quelle s'afficherait
comme un libellé blanc, indiscernable d'un champ manquant, et se concaténerait
sans bruit.

Aucun libellé n'est fabriqué. `longName` de `.info` existe
(`"iShares MSCI World Islamic UCITS ETF USD (Dist)"`) mais ce n'est **pas** une
catégorie ni une description : le nom servi reste celui de
`PORTFOLIO_BENCHMARK["name"]`, déjà versionné par PR.

`bond_holdings` (Duration, Maturity, Credit Quality tous `null`) et
`bond_ratings` (`{us_government: 0.0}`) ne sont pas des trous : `asset_classes`
mesure `bondPosition 0.0`. Un fonds 99,68 % actions n'a pas de duration. Ils ne
sont pas servis, et ne sont pas comptés comme manquants.

---

## 6. La garde obligatoire — mesurée, pas supposée

Trois symboles, trois comportements **différents**. C'est la mesure que le brief
demandait, et elle contient un faux vert.

### 6.1 Un fonds (`ISDW.L`) — tout répond

`t.funds_data` construit, les 9 attributs répondent. Rien à garder.

### 6.2 Une action ordinaire (`MSFT`) — le FAUX VERT est dans `description`

**`t.funds_data` ne lève PAS à la construction.** L'objet
`<yfinance.scrapers.funds.FundsData>` est créé sans erreur, ce qui interdit de
garder sur l'accès à l'attribut `funds_data` lui-même.

Les **8** attributs de fonds lèvent, tous la même chaîne :
```
yfinance.exceptions.YFDataException: "No Fund data found."
  __context__ = builtins.KeyError: 'topHoldings'
```
**Aucune `HTTPError` dans la chaîne, donc aucun statut HTTP.**

**Et le neuvième, `description`, RÉPOND — avec le résumé d'activité de
Microsoft** (1 977 caractères, « Microsoft Corporation, a technology company,
develops and supports a portfolio of technology solutions… »).

C'est précisément le pire des trois cas que le brief redoutait : **une structure
plausible**. `funds_data.description` retombe sur le `longBusinessSummary` de
l'action. C'est la famille de défaut de `?mic=BVMF` seul (492 BDR rendues sans
que rien ne dise qu'elles ne sont pas des actions brésiliennes) et de B3 qui ne
disait jamais « inconnu ».

#### Et c'est PIRE : le faux vert est ORDRE-DÉPENDANT

Mesure de contrôle, trois séquences dans le même run sur `MSFT` :

| séquence d'accès | résultat |
|---|---|
| `description` **seule, en premier** | **LÈVE** `YFDataException` |
| `sector_weightings` **puis** `description` | `description` **REND** le résumé |
| `description`, `sector_weightings`, `description` | lève, lève, **puis REND** |

`funds_data.description` **lève au PREMIER accès et rend le
`longBusinessSummary` de l'action à tout accès ultérieur**, dès qu'un autre
attribut a été touché entre-temps.

C'est la pire forme possible de ce défaut : **un réessai réussit avec la
mauvaise donnée.** Un `try/except` qui retenterait une fois — le réflexe le plus
banal sur une source réseau — déclarerait MSFT « fonds valide avec
description », servirait un texte d'entreprise dans un panneau de composition
d'ETF, et le ferait de façon **intermittente**, donc imputable au réseau. Une
première version de la mesure est elle-même tombée dans le piège en sens
inverse : le relevé du §6.2 avait touché trois attributs avant `description`, et
concluait « `description` répond » tout court.

**La sonde porte donc sur `sector_weightings`**, qui est à la fois le champ
réellement nécessaire à l'élément 2 et l'un des 8 qui lèvent **à tous les
accès**. Deux tests le verrouillent : un unitaire (`description` n'est jamais
`FUND_PROBE_ATTRIBUTE`) et un `network` qui rejoue les trois séquences.

### 6.3 Un symbole inconnu (`ZZQQNOTAREALTICKER.XX`) — 404 PROPRE

Les **9** attributs, `description` comprise, lèvent :
```
curl_cffi.requests.exceptions.HTTPError: "HTTP Error 404: "
```
**directement, sans emballage.** `isinstance(e, curl_cffi…HTTPError)` est vrai
au premier niveau de la chaîne.

**`funds_data` n'a donc PAS le mode de panne de `.info` et de `.calendar`** —
c'est la réponse à la question ouverte du brief, et elle est favorable.
Contrôle négatif mesuré sur le même symbole dans le même run :
```
t.info  ->  AttributeError: "'NoneType' object has no attribute 'text'"
              __context__ = curl_cffi HTTPError "HTTP Error 404: "
```
`.info` reproduit bien le gestionnaire d'erreur cassé de yfinance 0.2.x
(documenté dans `CLAUDE.md` et dans `YFinanceService._http_status`) ;
`funds_data` ne le reproduit pas. **C'est une raison de plus de ne pas appeler
`.info` pour les frais** (§4.2) : le chemin `funds_data` a le mode de panne le
plus propre des deux.

`YFinanceService._http_status` (`app/services/yfinance_service.py:236-307`)
trouve donc `404` au premier maillon, et `_classify_error` en fait un
`TickerNotFoundError`. La classification existante est **réutilisée telle
quelle**, pas réécrite.

### 6.4 Ce que `_classify_error` fait de §6.2, et pourquoi il faut l'intercepter AVANT

Déroulé sur la chaîne de MSFT, à la lettre du code existant :

1. `_http_status(e)` → `None` (aucune `HTTPError` dans la chaîne) ;
2. `"no fund data found"` ne contient ni `"not found"`, ni `"no data found"`,
   ni `"expecting value"`, ni `"rate limit"` ;
3. dernière branche → **`SourceUnavailableError` → 503**.

**Un 503 serait faux.** MSFT n'est pas une panne de source : Yahoo a répondu,
correctement, « cet instrument n'est pas un fonds ». Et un 503 pousse le front à
retenter (React Query, 3 fois) une réponse qui ne changera jamais — exactement
le raisonnement qui a fixé le 404 de `_require_us_coverage`.

La classification de `not_a_fund` est donc faite **avant** de déléguer, sur le
couple mesuré (`YFDataException` + `KeyError('topHoldings')` dans le contexte),
et tout le reste part dans `_classify_error` inchangé. Le discriminant
alternatif `info["quoteType"]` est mesuré fiable (`"ETF"` sur ISDW.L, `"EQUITY"`
sur MSFT) mais **non retenu** : il coûte un second appel réseau, au mode de
panne dégradé du §6.3, pour une information que `funds_data` donne déjà.

### 6.5 Récapitulatif de la garde

| cas | signature mesurée | `unavailable_reason` | HTTP |
|---|---|---|---|
| fonds | répond | `null` | 200 |
| action ordinaire | `YFDataException "No Fund data found."` + `KeyError('topHoldings')`, pas de statut | `not_a_fund` | **200** |
| symbole inconnu | `curl_cffi HTTPError "HTTP Error 404: "` au 1er maillon | `symbol_not_found` | **200** |
| panne / 429 / 5xx | statut ≠ 404, ou panne réseau sans statut | `source_unavailable` | **200** |

**200 dans les quatre cas, jamais 404 ni 503** : c'est le contrat déjà posé par
`/portfolio/benchmark`, qui sert `200` + `unavailable_reason` parce qu'« un
symbole de benchmark muet est un défaut de source, pas une ressource absente ».
Ces deux routes sont des panneaux du même sous-onglet et ne peuvent pas avoir
deux sémantiques d'erreur.

---

## 7. Le script de mesure

`docs/phase0/` ne versionne pas de script ; celui-ci est reproductible en l'état
et tient en une page. Sortie complète relue pour écrire les §1 à §6.

```python
import curl_cffi.requests as curl_requests
import yfinance as yf

SESSION = curl_requests.Session(impersonate="chrome124")  # comme YFinanceService

def chain(e):                      # la chaîne, comme _http_status la remonte
    out, node, seen = [], e, set()
    for _ in range(10):
        if node is None or id(node) in seen:
            break
        seen.add(id(node))
        out.append((type(node).__module__ + "." + type(node).__name__,
                    isinstance(node, curl_requests.exceptions.HTTPError),
                    str(node)[:300]))
        node = node.__context__ or node.__cause__
    return out

for symbol in ("ISDW.L", "MSFT", "ZZQQNOTAREALTICKER.XX"):
    fd = yf.Ticker(symbol, session=SESSION).funds_data   # ne lève JAMAIS ici
    for attr in ("sector_weightings", "asset_classes", "fund_overview",
                 "description", "top_holdings", "fund_operations",
                 "equity_holdings", "bond_holdings", "bond_ratings"):
        try:
            print(symbol, attr, getattr(fd, attr))
        except Exception as e:
            print(symbol, attr, "RAISED", chain(e))
```

Seul bruit observé, sans incidence : deux `Pandas4Warning` émis par
`yfinance/scrapers/quote.py` (`Timestamp.utcnow` déprécié en pandas 3). Ils
viennent du chemin `.info`, pas de `funds_data`.

---

## 8. Ce que ces mesures contredisent dans le brief d'instruction

Deux points, servis plutôt que tus.

1. **`sector_weightings` ne somme pas exactement à 1,0000** mais à
   **`1.000000004`** (§1.1). Un test écrit sur l'égalité exacte aurait échoué.
   La tolérance `1e-6` est une conséquence de cette mesure.
2. **La colonne `Category Average` de `fund_operations` n'est pas « suspecte sur
   `Annual Holdings Turnover` »** : elle y vaut **`null`** (§4.3). Elle ne
   répète la valeur du fonds que sur `Total Net Assets` — ce qui RENFORCE le
   diagnostic d'artefact sur cette ligne précise, au lieu de le diluer sur
   trois.

Et un point qui l'étend : **`.info` se contredit sur l'encours**
(`netAssets` ≠ `totalAssets`, écart de 2 unités, §4.3), ce qui achève d'écarter
l'encours des deux côtés.
