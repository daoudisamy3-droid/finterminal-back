# Découverte par le haut — secteurs, industries, marché, résolution de symbole

**Périmètre livré** : pondérations sectorielles et industrielles du marché
actions américain ; sociétés phares, ETF et fonds par secteur ; sociétés les
plus performantes et à plus forte croissance attendue par industrie ;
distribution sectorielle complète des fondamentaux SEC ; CAPE de Shiller, P/E
et rendements du S&P 500 depuis 1871 ; profits des sociétés (BEA) ; résolution
de symbole par nom et par préfixe ; écrans de séance.
**Six routes, sept outils MCP, deux séries FRED, un huitième groupe macro.**
**Branche** : `feat/sectors-and-discovery`. **Base** : `main` (03e5930).
**Rapport de mesures** : `docs/phase0/sectors-discovery.md` (2026-09-18).

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence
> de la décision.

---

## 0. L'intention, et l'inversion qu'elle impose

« Je veux que tu prennes des décisions pour les marchés et les actions dans
lesquels nous n'avons pas encore investi. »

Tout le dépôt part d'un **symbole**. `/quality`, `/valuation-bands`,
`/relative-valuation`, `/risk-metrics` : on donne un titre, on reçoit sa
mesure. C'est la bonne forme pour une ligne qu'on détient déjà, et c'est la
mauvaise pour une ligne qu'on n'a pas — on ne peut pas demander un titre dont
on ignore le nom.

Ce chantier parcourt la chaîne dans l'autre sens : d'un **secteur**, d'une
**industrie**, d'un **indicateur** ou d'un **nom**, vers des titres. Toutes les
mesures portent donc sur l'univers, jamais sur les lignes du portefeuille —
RIO, EOG et AIXA n'ont servi que de contrôles.

Et la frontière est la même que partout ailleurs : **aucun verdict**. Une
pondération sectorielle, un CAPE, un percentile sont des coordonnées. Aucun mot
de jugement n'entre dans ces payloads, et un test le verrouille sur les quatre
familles — même doctrine que les scores de qualité, le positionnement CFTC et
le short interest.

---

## 1. La ligne de partage : deux sources non officielles, une officielle

| famille | source | contrat | ce qu'on en fait |
|---|---|---|---|
| secteurs, industries, recherche, écrans | **API INTERNE Yahoo** | aucun | cache agressif, dégradation en 200, avertissement dans CHAQUE payload |
| valorisation historique du marché | **HTML scrapé** (multpl) | aucun | limiteur propre, parseur qui REFUSE plutôt que de deviner |
| distributions sectorielles | SEC `frames` | officiel | aucun recalcul : on réutilise `sec_frames` |

**Ce n'est pas un détail de documentation, c'est un champ servi.**
`source_kind` vaut `unofficial_yahoo_internal_api` ou
`unofficial_html_scrape`, et `disclaimer` porte la phrase en toutes lettres.
Un consommateur de l'API n'a pas à ouvrir le dépôt pour apprendre que sa
source n'a pas de contrat — même règle que `fx.approximation` du bloc risque
et `assumptions` de `/performance`.

**Toujours 200, jamais 500.** Une source muette rend `source: "none"` et un
`unavailable_reason` machine-lisible. Un 503 pousserait le front à retenter
trois fois (React Query) une API interne déjà en train de refuser — et
« Too Many Requests » a été **constaté en séance**. Les seuls codes non-200
sont des **422 émis avant tout appel**, sur une clé ou une borne invalide :
une faute de frappe ne doit pas se lire « Yahoo indisponible ».

---

## 2. L'univers est US, et c'est vérifié plutôt qu'annoncé

Sur les **550** sociétés phares des onze secteurs : **0 symbole à suffixe de
place**. Le contrôle qui tranche est celui qui aurait pu prouver le contraire :
`SKHY` (SK hynix, société **coréenne**) figure au 5ᵉ rang de la technologie —
et son `fullExchangeName` mesuré est **NasdaqGS**, sa devise l'**USD**. C'est
une cotation américaine d'un émetteur étranger. À l'inverse `TSM`, `ASML`,
`SAP`, `SHEL`, `TM` et `BABA`, tous cotés aux États-Unis, ne sont dans **aucun**
top 50 : les ADR ne sont pas systématiquement inclus.

`universe: "us_listings"` est donc servi partout. **Un poids de 32,75 % pour la
technologie est celui du marché actions américain, jamais celui du monde.**

---

## 3. Trois poids homonymes — le piège central de la source Yahoo

Yahoo appelle `market weight` **trois grandeurs différentes**. Elles sont
renommées à la sortie, parce que les confondre revient à multiplier deux
pourcentages qui ne se multiplient pas :

| champ servi | ce que c'est | somme mesurée |
|---|---|---|
| `overview.market_weight` (secteur) | part du **MARCHÉ** | **1,000000013** sur les 11 |
| `industries[].weight_in_sector` | part du **SECTEUR** | **1,0000001** (technologie) |
| `top_companies[].weight_in_sector` | part du **SECTEUR** | **0,761 à 0,992** |
| `top_companies[].weight_in_market` | produit des deux, **calculé** | — |

Trois conséquences portées dans le payload :

- **`weights_sum` est servi partout.** C'est un contrôle d'intégrité gratuit :
  une somme sectorielle qui s'éloigne de 1 dit qu'un secteur manque, et
  `missing_sectors` le nomme. **Une vue incomplète n'est jamais cachée** — la
  somme serait fausse pendant tout le TTL, or c'est précisément le contrôle qui
  doit rester juste. Le cas s'est produit en essai : Yahoo a limité le débit sur
  un secteur, la réponse est sortie en 200 non cachée.
- **La somme des 50 sociétés ne vaut PAS 1**, et c'est normal : ce sont les
  cinquante premières d'un secteur qui en compte 861. Lire cette liste comme le
  secteur entier surestimerait sa concentration de 8 à 24 points.
- **`weight_in_market` est calculé, donc nommé comme tel**
  (`weight_in_market_basis`). Il est exact par construction et répond à la
  seule question qui traverse les secteurs, mais il n'est pas publié par la
  source.

---

## 4. Deux champs de Yahoo écartés — et ce sont les deux seuls

- **`rating`** (`Strong Buy`, `Buy`…, `NaN` sur **11 des 550** lignes). Un
  VERDICT, sans date, sans méthode, sans nombre d'analystes. Le dépôt sert déjà
  du consensus là où il a du sens — `/recommendations` et `/analyst-grades`
  rendent des **comptes datés**. Posé à côté d'une pondération sectorielle,
  « Strong Buy » se lirait comme un avis du terminal.
- **`research_reports`** : texte Morningstar sous copyright, avec
  `investmentRating` (« Bearish ») et `targetPrice`. Même raison, aggravée d'un
  doute de licence.

Tout le reste est relayé. L'objectif de cours de
`top_performing_companies` est **relayé tel quel** à côté du dernier cours, et
jamais transformé en « potentiel de +26 % » : cet écart serait un verdict
fabriqué ici à partir d'un chiffre de tiers.

**`ytd_return_ratio` et `growth_estimate_ratio` sont des RATIOS, pas des
pourcentages.** Mesuré : Micron sort à `5.846`, soit **+584,6 %**. Ils ne sont
pas multipliés par 100 — choisir une unité à la place de la source est
exactement ce qui produit un chiffre cent fois faux — et le **nom du champ**
porte l'unité.

---

## 5. La vue secteur des cadres SEC — servir la distribution, pas un percentile

`/ticker/{s}/relative-valuation` calcule déjà les distributions sectorielles
et n'en rend **qu'un percentile**, celui du titre demandé ; le reste — les
quartiles des dix autres secteurs, les effectifs, la dispersion — est calculé,
caché sept jours, puis jeté à la sortie.

`/markets/sector-fundamentals` sert la distribution elle-même, pour tous les
secteurs à la fois. **Rien n'est recalculé** : c'est le même
`relative_value._sector_distributions`, la même clé de cache sans symbole, et
les quartiles viennent de `relative_valuation._quantile` **importé, jamais
recopié**. Deux définitions de quartile dans le dépôt donneraient deux médianes
pour la même distribution sans qu'aucun test ne casse — c'est la leçon de
`/peers` appelée plutôt que réimplémentée.

Trois limites héritées des cadres, toutes **servies** dans `limitations` :

1. **`us-gaap` seulement** — `ifrs-full` n'existe pas dans l'index `frames`
   (404 en USD, EUR, GBP, JPY). Ce n'est pas un trou de couverture, c'est
   l'absence de la taxonomie.
2. **Aucun cours** — donc aucun multiple sectoriel. Un P/E médian par secteur
   demanderait ~6 000 séries de prix : **mesuré hors budget, pas jugé inutile**.
   Ce bloc dit ce que les sociétés FONT de leur trésorerie, pas ce qu'elles
   coûtent ; `/markets/valuation-history` répond à la question du prix, mais au
   niveau du marché entier.
3. **Le secteur vient d'`universe`**, par CIK → ticker : **4 874 CIK sur 6 265
   (77,8 %)**. Les 22 % restants sont ABSENTS, jamais répartis au prorata.

Et une quatrième, propre à cette vue : **un exercice en cours n'est pas
comparable à un exercice clos.** Un cadre annuel se remplit pendant un an
(CY2025 : 5 655 sociétés contre 6 056 pour CY2024), et les manquants sont ceux
qui déposent **tard**, pas un échantillon au hasard. D'où
`frame_completeness.ratio_vs_previous_year` et le `n` par secteur. Un secteur
de moins de 20 sociétés garde son `n` et ses bornes mais perd ses quartiles :
même seuil que `/relative-valuation`, et refuser en silence laisserait croire
que le secteur n'existe pas.

---

## 6. La valorisation du marché dans son histoire

`/valuation-bands` situe un titre dans SON histoire. Rien ne situait le
**marché** dans la sienne — et un P/E de 26 n'a pas le même sens en 1982 et en
1999. C'est le contexte qui manque pour juger un point d'entrée.

Quatre séries mensuelles **depuis 1871** (1 869 points) : CAPE de Shiller, P/E
du S&P 500, rendement du dividende, rendement des bénéfices. Chacune avec son
point courant, sa distribution complète et le percentile du point courant.

**Le percentile est une coordonnée.** Un CAPE au 98,98ᵉ percentile de son
histoire est au 98,98ᵉ percentile de son histoire — ce n'est ni « cher », ni un
signal, ni une recommandation.

### 6.1 Cinq pièges du parseur, tous mesurés avant d'écrire une ligne

1. **`&#x2002;` contient le nombre `2002`.** Une cellule non estimée s'écrit
   `<td>\n&#x2002;\n40.99\n</td>` ; retirer les balises puis chercher un nombre
   lit **2002**. Mesuré : les quatre séries sortaient à `2002.0`. `html.unescape`
   **avant** toute lecture de nombre, jamais après.
2. **La première ligne n'est pas un point de la série** : elle porte la date du
   jour et duplique le mois courant. Sortie sous `current`.
3. **Deux conventions de date sur la même page « by-month »** : le rendement du
   dividende date en **fin** de mois (`Sep 30`), les trois autres au **premier**
   (`Sep 1`). D'où `month` (`YYYY-MM`) servi à côté de `date` : **c'est `month`
   qui se joint.**
4. **Les estimations sont marquées** (`<abbr title="Estimate">`) : **0** sur le
   CAPE, **4** sur chacune des trois autres. `is_estimate` par point, et les
   estimations sont **exclues de la distribution** — une histoire faite de
   valeurs provisoires ne décrit pas l'histoire. Ce n'est pas la PRÉVISION que
   la doctrine écarte (cf. `GDPNOW`), c'est une valeur courante provisoire.
5. **L'unité est dans la cellule**, pas dans un en-tête : lue par point, puis
   vérifiée **homogène**. Une table mixte est **refusée**.

**Le parseur refuse plutôt que de deviner** : unité inattendue, aucune ligne,
unités mixtes → `None` et un warning. Servir un nombre lu au mauvais endroit
serait pire que ne rien servir.

Les tests épinglent les **mois des extrêmes** plutôt que des valeurs : CAPE
maximal en **décembre 1999**, minimal en **décembre 1920**. Un parseur qui
lirait la mauvaise colonne passerait un test de format et échouerait là.

### 6.2 Le dénominateur : deux séries FRED, et il en faut deux

`CP` et `CPATAX` entrent dans le registre (`EXTENDED_SERIES` 58 → **60**,
`FredClient.SERIES` 72 → **74**) sous un **huitième groupe**, `profits`.

Mesuré : **318 points trimestriels, de 1947-01-01 à 2026-04-01**, aux seuls
mois 01/04/07/10 — la fréquence est déduite des **dates**, pas lue sur une
fiche. Au 2026-04-01, `CP` vaut 4 302,416 et `CPATAX` 3 921,445 : **380,971 Md$
d'écart, soit 8,9 %**, selon qu'on applique ou non les ajustements IVA et
CCAdj. Deux chiffres plausibles, tous deux appelés « profits des entreprises ».
Servir l'un seul choisirait à la place de l'appelant ; les servir côte à côte
sous des libellés qui **nomment** l'ajustement rend l'écart lisible.

**Un huitième groupe de deux séries seulement, et c'est délibéré** : un groupe
est l'unité de **chargement** de `/macro/us/extended`, pas une catégorie de
rangement. Les glisser dans `cycle` (13 séries) ferait payer onze appels FRED à
qui ne veut que le dénominateur du P/E. Le chargement complet passe de 63 à
**65 appels**, ce qui est la raison même du chargement groupe par groupe.

---

## 7. Résolution de symbole — trouver, et surtout CHOISIR la place

L'autocomplétion passe par `/screener?q=`, qui lit `universe`. **`universe` est
un inventaire, pas une autorité d'existence** : `AIXA` en est absent alors
qu'AIXTRON cote bel et bien. Yahoo, lui, rend `AIXA.DE` au premier rang.

Qualité mesurée sur un panel de 20 noms (US, Europe, Asie, micro-capitalisation,
accent, contrôle négatif) : **19 sur 20 rendent la bonne société au premier
rang**, en 0,16 à 0,38 s. Le seul « échec » est le contrôle négatif, qui rend
0 résultat sans lever. `Nestle` et `Nestlé` donnent exactement le même
classement.

### 7.1 Le vrai échec n'est pas de trouver — l'ADR passe devant

**Sept requêtes sur vingt placent l'ADR américain AVANT la cotation
principale** : Rio Tinto (`RIO` avant `RIO.L`), Toyota (`TM` avant `7203.T`),
Taiwan Semiconductor (`TSM` avant `2330.TW`), Banco Santander (`SAN` avant
`SAN.MC`), ASML (`ASML` avant `ASML.AS`), Sanofi (`SNY` avant `SAN.PA`) — et
Apple, dont les rangs 2 et 3 sont des **contrats à terme** CME.

Ce n'est pas une erreur de Yahoo, c'est son classement, orienté audience
américaine. Mais **un appelant qui prend le premier résultat prend l'ADR sans
le savoir**, et un ADR n'a ni la même devise, ni la même liquidité, ni le même
ratio que l'action sous-jacente.

D'où le **groupement par société** avec `is_us_listing` par ligne : les places
apparaissent côte à côte, et le choix reste à l'appelant, qui le fait en voyant
les options. Le groupement se fait sur (nom, secteur, industrie) — Yahoo ne
donne aucun identifiant d'émetteur — donc c'est une **heuristique, nommée**
dans `grouping`. Le cas qui aurait pu la casser est rassurant : `Banco
Santander` rend `SAN` (Espagne), `BSBR` (Brésil) et `BSAC` (Chili), trois
entités du même secteur qui portent trois **noms** différents et restent
séparées.

Deux collisions à connaître : `SAN` est Santander à New York mais `SAN.PA` est
**Sanofi** à Paris ; `SNY.TO` et `AAPL.TO` sont des **CDR** canadiens, typés
`ETF`.

`yf.Lookup` est servi **à part** (`by_symbol`) : c'est une recherche par
**préfixe de symbole**, pas par pertinence — `RIO` y rend `RIOT` (Riot
Platforms) au 2ᵉ rang, `005930` une **cryptomonnaie**. Les deux voies ne sont
jamais fusionnées : un tri commun devrait inventer un rang entre deux scores
incomparables.

**Le `score` de Yahoo n'est pas relayé** : 430 464 pour « Apple », **36 168 000**
pour « ASML ». Trois ordres de grandeur d'écart entre deux requêtes — ce n'est
pas une pertinence normalisée.

### 7.2 Aucun ISIN — la décision la mieux mesurée du chantier

`yfinance.Ticker.isin` est annoté `*** experimental ***` et **n'interroge pas
Yahoo** : il scrape `markets.businessinsider.com`, cherche par `shortName`, et
**quand il ne trouve pas le ticker exact il retombe sur la PREMIÈRE ligne de la
page de résultats.**

| symbole | ISIN rendu | ISIN réel |
|---|---|---|
| `AAPL`, `RIO`, `EOG` | justes | — |
| `ASML.AS` | **`AR0725224551`** (argentin) | `NL0010273215` |
| `MC.PA` (LVMH) | **`CA50244Q1037`** (canadien) | `FR0000121014` |
| `AIXA.DE`, `RIO.L` | `-` | existent |

**La validation par clé de contrôle n'est aucune défense** : `AR0725224551` et
`CA50244Q1037` passent tous deux `app.utils.isin.is_valid_isin`. Ce sont de
vrais ISIN — d'autres sociétés.

Un identifiant faux qui passe son propre contrôle d'intégrité est le pire cas
que ce dépôt connaisse, et il est **systématique hors États-Unis**,
c'est-à-dire exactement là où on voudrait un ISIN. Ce serait en prime un
**troisième fournisseur** sans limiteur ni contrat.

**Décision : aucun ISIN n'est servi.** Pas « servi avec un avertissement » — le
lecteur retient l'identifiant, pas l'astérisque, et un ISIN sert à faire une
jointure, pas à être lu. Chaque cotation porte `isin: null` et
`isin_unavailable_reason: "yfinance_isin_is_unreliable"` : l'absence est
**nommée**, pour que personne ne recâble cette source en croyant combler un
trou.

### 7.3 Aucun prix non plus, et c'est le TTL qui l'impose

`yf.Lookup` sert cinq champs de prix (`fulldayPrice`, `regularMarketPrice`…).
Ils sont **retirés**. Cette réponse est cachée **7 jours** ; un prix de la
semaine dernière sous un nom qui n'en promet pas est exactement le défaut que
`/summary` a payé (clôtures du 14/08 servies le 20/08, AIXA à +10,6 %). Les
garder imposerait un TTL de 60 s à une donnée qui change tous les dix ans.

---

## 8. Mouvements du jour — servis parce que leur filtre l'est aussi

Un écran prédéfini est **filtré**, et son nom ne le dit pas. Mesuré en lisant la
requête que yfinance envoie : `day_gainers` impose `region=us`, capitalisation
intraday ≥ **2 Md$**, cours ≥ **5 $**, volume > **15 000**. « Les plus fortes
hausses du jour » est donc « les plus fortes hausses **parmi les sociétés de
plus de 2 Md$ cotées au-dessus de 5 $** ».

`most_shorted_stocks` n'a **pas de plancher de capitalisation** et abaisse
celui du prix à **1 $** (il garde `avgdailyvol3m > 200 000`) — d'où `AEMD` à
**+374,13 %** en tête d'un écran de **3 962** lignes.

La première version de cette table annonçait « aucun plancher » : c'était
**faux**, et l'erreur venait de l'avoir inféré de la tête du classement plutôt
que d'avoir lu la requête. Les quatre requêtes sont désormais recopiées depuis
`PREDEFINED_SCREENER_QUERIES` et **comparées par test** à ce qui est servi.
C'est la deuxième fois du chantier qu'une inférence passe pour une mesure.

**Les critères sont servis (`filters`), et c'est la seule raison pour laquelle
ces écrans sont servis** : un classement dont on connaît le filtre est une
mesure, un classement dont on l'ignore est une impression. Le bruit spéculatif
est **nommé** (`no_market_cap_floor`) plutôt qu'écarté : c'est la seule vue
transversale du short interest, là où `/short-interest` ne répond que titre par
titre — et ce dernier reste la mesure (positions Rule 4560, datées, avec leur
âge), celui-ci n'étant qu'un classement Yahoo.

**Les onze autres écrans ne sont pas exposés** : `undervalued_growth_stocks`,
`undervalued_large_caps`, `portfolio_anchors`, `aggressive_small_caps` portent
un **jugement dans leur nom même**, et ce dépôt ne sert pas de verdict, fût-il
celui d'un tiers.

77 à 94 champs par ligne sont réduits à **dix** : le brut approcherait le
plafond MCP de 200 Ko pour rien.

---

## 9. Caches et TTL — quatre clés, quatre raisons

| payload | clé | TTL | pourquoi |
|---|---|---|---|
| secteurs et industries Yahoo | `yahoo_sector(s|s_all)`, `yahoo_industry` | **24 h** | le coût d'un appel de trop n'est pas un chiffre périmé, c'est un blocage par IP (« Too Many Requests » constaté) ; les poids bougent de centièmes de point par séance |
| résolution de symbole | `yahoo_search` | **7 j** | une société change de nom ou de place quelques fois par décennie — et c'est ce TTL qui a imposé de retirer les prix |
| écrans de séance | `yahoo_movers` | **15 min** | le seul payload du chantier qui porte des PRIX : son TTL se cale sur le marché, pas sur la source |
| valorisation historique | `market_valuation` | **24 h** | séries **mensuelles depuis 1871** ; seule la ligne courante bouge, et elle est servie à part sous `current` |

Les distributions sectorielles réutilisent `sector_frames` (7 jours) **sans clé
nouvelle** : c'est le même objet, et en créer une seconde ferait diverger les
deux vues.

Deux versions de forme neuves — `MARKET_VALUATION_CACHE_VERSION` (`multpl.py`)
et `DISCOVERY_CACHE_VERSION` (`yahoo_discovery.py`), toutes deux `v1` —
conformément à l'invariant : une nouvelle famille cachée expose sa constante
dès l'écriture.

**Deux payloads ne sont jamais cachés** : une vue sectorielle incomplète
(`missing_sectors` non vide — la somme des poids serait fausse pendant tout le
TTL) et un résultat multpl entièrement vide (une panne passagère serait
resservie 24 h). Même règle que les groupes `unavailable` de
`/macro/us/extended`.

---

## 10. Budget de débit — un limiteur de plus, jamais un partagé

`MULTPL_LIMITER` (0,5 req/s, rafale 2) est propre à multpl : **jamais**
`SEC_LIMITER`, `FRED_LIMITER`, `FINRA_LIMITER`, `CFTC_LIMITER` ni
`EIA_LIMITER`. La règle « un limiteur par fournisseur » n'a pas d'exception de
commodité, et elle vaut d'autant plus ici : multpl ne publie **aucun** plafond
(son `robots.txt` ne contient qu'une ligne `Sitemap:`), donc la sanction est
inconnue. Le pire cas — quatre pages à froid, une fois par jour — coûte 8 s
d'attente imposée, invisible derrière un cache de 24 h. Un test vérifie que le
limiteur n'est aucun des cinq autres.

Yahoo passe par yfinance, qui n'expose pas de point d'injection de limiteur.
La protection est donc le **cache**, et c'est pourquoi il est long.

---

## 11. Routes, outils MCP, structure

Six routes dans un routeur neuf, `app/routes/discovery.py`. Pas dans
`markets.py` : celui-ci sert des instantanés par `try_sources_chain` sous une
enveloppe unique, alors que ces routes ont chacune **une seule source**, aucune
chaîne de repli à arbitrer, et trois formes de payload. Même arbitrage que
`/risk-metrics` et `/short-interest`, qui n'utilisent pas `_route` non plus.

```
GET /api/v1/markets/sectors
GET /api/v1/markets/sectors/{key}
GET /api/v1/markets/industries/{key}
GET /api/v1/markets/sector-fundamentals
GET /api/v1/markets/valuation-history
GET /api/v1/search
GET /api/v1/markets/movers
```

Quatre modules de service : `yahoo_discovery.py` (logique de mise en forme
PURE + accès réseau), `multpl.py` (parseur pur + client), `sector_distribution.py`
(pure, au-dessus de `sec_frames`), plus deux séries dans `macro_extended.py`.

**Sept outils MCP**, descriptions écrites à la main, portant les avertissements
que l'agent ne peut pas inférer : source non officielle, univers US, unités en
ratios, biais ADR, ISIN refusé et pourquoi, filtres des écrans, limites des
cadres. `register_discovery` est une **seconde fonction du même module**
(`mcp_tools_data.py`) plutôt qu'un quatrième fichier : le compteur PAR MODULE
de `test_mcp_data_tools.py` continue de les couvrir, et c'est lui qui attrape
ce qu'un total global laisse passer — la fixture du test enregistre donc les
**deux** fonctions, sans quoi il serait vert avec sept outils manquants.

Compteur : **65 → 72** (1 + 35 + 36), épinglé dans les quatre fichiers de test
habituels. **Ce compteur est vrai à la date de ce document et faux dès qu'une
autre branche merge** : le relire par `grep -c "@server.tool()"`, jamais le
recopier.

Trois énumérations MCP sont comparées **par test** à leur source de vérité —
les 11 clés de secteur à `SECTOR_KEYS`, les 4 écrans à `MOVER_SCREENS`, les 4
séries à `multpl.SERIES_KEYS`. Une clé ajoutée au service sans son `Literal`
serait un outil qui refuse ce que la route sert : l'écart le plus invisible
qu'un serveur MCP puisse porter.

---

## 12. Tests — hors réseau, fixtures réelles

`tests/test_sectors_discovery.py`, **68 tests**, **zéro appel sortant**.
Fixtures figées par `python -m scripts.extract_discovery_fixtures`
(dixième script de la famille) dans `tests/fixtures/discovery/` : réponses
Yahoo telles quelles et **HTML brut** de multpl — pas un extrait, parce qu'un
extrait ne contiendrait plus le `&#x2002;`, la ligne courante ni le `<abbr>`,
c'est-à-dire exactement ce que le parseur doit savoir traiter.

Chaque fixture protège une décision nommée : `sector_technology.json` les trois
poids homonymes et les deux champs retirés ; `industry_semiconductors.json` les
colonnes à espace initiale et les ratios ; `search_rio_tinto.json` et
`search_sanofi.json` le biais ADR ; `search_santander.json` le contre-exemple
du groupement ; `search_aixtron.json` le titre absent d'`universe` ;
`lookup_rio.json` les prix retirés ; les trois `multpl_*.html` les cinq pièges
du parseur.

Suite complète : **2 294 passed, 151 skipped, 11 deselected**
(`pytest -m "not network"`), contre 2 226 sur la base.

---

## 13. Une mesure fausse, corrigée par un test — la leçon de méthode

Le premier relevé annonçait « les nombres d'`overview` arrivent en chaînes ».
C'était **faux** : le script de relevé les avait lui-même passés à `str()`
avant de les afficher. Le code de production a porté cette phrase en
commentaire jusqu'à ce que `test_overview_numbers_arrive_already_typed…`
échoue sur la fixture réelle.

**Une mesure faite à travers une conversion ne mesure que la conversion** —
même famille que le `head -c 400` qui coupait le code HTTP d'un `curl -w`,
déjà en doctrine. La conversion reste dans le code, mais pour d'autres
raisons : neutraliser `NaN` (qui n'est pas du JSON valide) et nommer l'unité de
`market_cap`.

---

## 14. Points ouverts

1. **Aucun multiple sectoriel.** `frames` ne porte pas de cours ; ~6 000 séries
   de prix seraient hors budget. Reporté, pas abandonné — le jour où un panel
   de prix existe en base (cf. `AUDIT_DATA.md` §2.3), le P/E médian par secteur
   devient calculable sans appel nouveau.
2. **`ifrs-full` reste hors des distributions sectorielles.** Les secteurs à
   forte présence IFRS sont décrits par leurs seuls déposants us-gaap, et rien
   ne dit de combien cela les déplace : l'ampleur du biais n'a pas été mesurée.
3. **La stabilité des poids Yahoo dans le temps n'a pas été mesurée.** Une
   seule journée d'observation ; le TTL de 24 h est justifié par les ordres de
   grandeur, pas par une série temporelle.
4. **Aucune source fiable et gratuite d'ISIN n'a été trouvée.** Le trou est
   nommé dans chaque payload plutôt que comblé. L'ISIN de `transactions` reste
   saisi à la main (doctrine `/halal`).
5. **Le groupement par société est une heuristique.** Deux homonymes du même
   secteur seraient fusionnés. Aucun identifiant d'émetteur n'existe dans la
   réponse Yahoo pour faire mieux.
6. **`unavailable_reason` ne distingue pas un blocage de débit d'une panne.**
   yfinance rend `None` dans les deux cas ; « Too Many Requests » n'apparaît
   que dans ses logs. Un blocage se lit donc comme une indisponibilité.
7. **Les métadonnées FRED de `CP`/`CPATAX` sont déduites, pas lues.** Aucune
   clé FRED n'était disponible : unité et fréquence viennent des dates et des
   ordres de grandeur. À revérifier sur la fiche le jour où une clé est posée.
8. **`/markets/sector-fundamentals` peut coûter cher à froid** : jusqu'à douze
   cadres SEC pour l'année demandée **et** la précédente (la comparaison
   d'effectifs). Les deux sont cachés 7 jours et partagés avec
   `/relative-valuation`, mais le premier appelant après expiration paie tout.
