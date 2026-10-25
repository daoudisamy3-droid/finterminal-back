# Phase 0 — équipe du fonds (lots 1 à 7)

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence des
mesures** qui conditionnent le bloc « Priorité absolue — équipe du fonds ». Il
ne décide rien ; il chiffre ce que les sept lots supposent, et nomme ce qu'ils
supposent **à tort**.

- Mesures rejouables : `python -m scripts.measure_equipe_fonds` (sous-mesures
  positionnelles : `identifiers write freshness var industry committee batch`, et
  `exclusion` qui télécharge 84 Mo, à demander explicitement).
- Chiffres bruts : `docs/phase0/equipe-fonds-mesures.json`. **Les 164 nombres de
  ce document ont été confrontés un à un au JSON, 0 désaccord** — un document de
  mesure qui recopie ses chiffres à la main en invente tôt ou tard un. Les
  reconfronter après une nouvelle passe, et ne pas supposer qu'ils ont suivi.
- Variables lues, jamais écrites dans le dépôt : `FINTERMINAL_API_BASE`,
  `FINTERMINAL_API_KEY`, `DATABASE_URL`.
- Mesuré le **2026-10-25**, sur `main` à `1a5ed75`, **API de production** pour
  tout ce qui concerne un payload servi. Une mesure faite en local aurait porté
  sur une pile où FMP, FRED, Finnhub et Redis sont éteints faute de clés : les
  poids et les sources auraient été ceux d'une autre application.

**Ce que la Phase 0 ne couvre pas, et le dit plutôt que de le laisser déduire :**
le lot 6 (backtest `bt`, test SPA d'`arch`) et le lot 7 (initiés hors US) ne
dépendent d'aucune grandeur mesurable avant d'écrire du code — aucun des deux
n'a de mesure ici, et aucune des mesures ci-dessous ne les débloque ni ne les
bloque. La conversion de change n'entre pas dans le bloc VaR : la faisabilité
numérique s'y mesure en devise de cotation, et la conversion est le chantier du
lot, pas de sa Phase 0.

---

## 1. Un comité sur 10 titres coûte 370 appels et 5,2 Mo — ou 14,9 Mo si on le laisse aux arguments par défaut

Périmètre mesuré : les **37 outils MCP à portée d'un seul titre**
(`ticker_filings_search` exclu — il exige un terme de recherche, donc il n'a pas
de lecture par défaut sur un titre ; le compter aurait gonflé le comité d'un
appel que personne ne passe). Panel de 10 titres : le banc réel (`MPWR`, `ARDX`,
`KEX`, `RS`, `TTAN`, `6525.T`) plus quatre lignes du portefeuille (`RIO`, `EOG`,
`CRWD`, `AIXA.DE`). **Deux titres hors US à dessein** : un panel tout-US aurait
mesuré un comité qui n'existe pas, le portefeuille portant déjà deux lignes
étrangères.

| grandeur | mesure |
|---|---|
| appels | **370** (37 × 10) |
| réponses 200 | **344** |
| refus | **26** |
| octets servis | **15 620 589** (14,9 Mo) |
| plus grosse réponse | **2 054 933** octets (`KEX` / `ticker_ohlcv`) |
| plafond MCP (`PAYLOAD_LIMIT_BYTES`) | **204 800** octets |
| durée, cache froid | **203,6 s** |
| durée, cache chaud | **46,7 s** |

**Le poids est déterministe, le temps non** : deux passages complets rendent
**exactement** 15 620 589 octets et les mêmes 26 refus, pour 203,6 s puis 46,7 s.
Un comité se chiffre donc en octets, et son temps se dit toujours avec l'état du
cache — un chiffre unique aurait été faux dans un sens ou dans l'autre.

Le JSON de mesures porte **le dernier passage, donc les temps à chaud** ; les
203,6 s viennent du premier, le même jour, sur la même production. Les
reproduire exigerait de vider le cache Redis de prod, ce que cette Phase 0 ne
fait pas : on mesure la production, on ne la dégrade pas pour mesurer.

### `ticker_ohlcv` pèse 68,5 % du comité, et ce n'est PAS un défaut à signaler

10 692 987 octets sur 15 620 589, et **8 réponses sur 10 au-dessus du plafond**,
jusqu'à dix fois. Vérifié sur le MCP lui-même et pas seulement sur la route :
`ticker_ohlcv(symbol="KEX")` rend
`{"error":"payload_too_large","bytes":2054933,"limit":204800}` — **le même octet
que la mesure HTTP**, ce qui valide la méthode au passage.

**Et le dépôt le documente déjà comme assumé.** La description de l'outil écrit
« LE DÉFAUT `max` DÉPASSE LE PLAFOND SUR LA PLUPART DES TITRES, et c'est
assumé », donne le barème (`1y` ~48 Ko, `5y` ~240 Ko refusé, `max` 1,7 à 2,2 Mo
refusé) et un test épingle ce défaut (`test_the_ohlcv_default_stays_the_one_the_api_uses`).
`HEAVY_TOOLS` y est déjà pointé comme concentrant 89 % des octets d'un balayage.
**Mesurer un comité aux arguments par défaut mesure donc un comité que personne
ne passerait.**

Le comité réel appelle `ohlcv` avec la fenêtre que le refus recommande :

| | aux arguments par défaut | avec `ohlcv?period=1y` |
|---|---:|---:|
| octets servis | 15 620 589 | **5 406 554** |
| plus grosse réponse | 2 054 933 (**10× le plafond**) | **166 834** (`ticker_filings`) |
| réponses refusées par le plafond | 8 | **0** |
| `ohlcv` : total / pire cas | 10 692 987 / 2 054 933 | 478 952 / **49 063** |

**Le vrai chiffre du lot 4 est donc 5,2 Mo et 370 appels, pas 14,9 Mo** — et
aucune réponse ne dépasse le plafond. Il n'y avait pas un problème de poids, il y
avait un argument par défaut, documenté, qu'un comité doit poser explicitement.

### Les deux outils coûteux d'un comité ne sont pas ceux que la doctrine nomme

`CLAUDE.md` nomme **deux** outils lents, `insiders` (10,6 s) et
`ownership-filings` (5,9 s). Mesuré sur ce panel, cumulé sur 10 titres, aux deux
états du cache :

| outil | froid | **chaud** |
|---|---:|---:|
| `ticker_insiders` | 49,5 s | **0,3 s** |
| `ticker_ownership_filings` | 34,0 s | **0,3 s** |
| `ticker_governance` | 10,4 s | **0,3 s** |
| `ticker_relative_valuation` | 30,7 s | **14,4 s** |
| `ticker_implied_volatility` | 13,0 s | **14,2 s** |

**Les deux outils documentés comme lents sont les moins chers d'un comité
répété** : leur cache (6 h, 24 h, 7 j) les ramène à 0,04 s par titre au pire. Les
deux qui restent chers sont `relative_valuation` et `implied_volatility`, **et
aucun des deux n'est documenté comme lent** — ils pèsent à eux seuls **28,6 s des
46,7 s** du comité à chaud, soit **61 %**. Pour `implied_volatility` la cause est
nommable : son TTL est de 15 minutes, donc il refait l'appel.

Ce que le lot 4 doit retenir n'est donc pas « éviter insiders », c'est que la
liste des outils lents du dépôt classe sur le **premier** appel quand un comité
vit sur les **suivants**.

### 12 outils refusent un titre hors US — et c'est le CODE qui a raison, pas la doctrine

Mesuré, **12** outils du panier rendent `out_of_coverage` sur `AIXA.DE` :
`shareholder_returns`, `dcf`, `cost_of_capital`, `valuation_bands`,
`relative_valuation`, `filings`, `filing_alerts`, `governance`, `insiders`,
`holders`, `ownership_filings`, `short_interest`.

**Le premier réflexe est d'y voir un écart, et il serait faux.**
`tests/test_mcp_ticker_tools.py` épingle `US_ONLY_TOOLS` à **13** — les 12
ci-dessus plus `ticker_filings_search`, que ce panier exclut — et le commentaire
du test écrit déjà la raison de chacun : DCF, coût du capital et les trois
familles de valorisation relative **restent fermés sur une MESURE**, parce qu'une
bande ou un percentile demandent dix exercices et un nombre d'actions daté de son
dépôt, là où la source hors SEC sert 4 à 5 exercices et ne date aucune
publication. **13 épinglés − 1 hors panier = 12 mesurés : accord exact.**

Ce qui est périmé est la **doctrine locale** : `CLAUDE.md` énumère encore
**neuf** endpoints derrière `_require_us_coverage`, et deux de ces neuf —
`fundamentals/long` et `quality` — servent désormais un titre hors US en **200**,
par une jambe yfinance (`taxonomy: "yfinance-normalised"`,
`source_kind: "yahoo_normalised_statements"`), vérifié sur `AIXA.DE` (EUR) et
`6525.T` (JPY).

C'est exactement le défaut que `CLAUDE.md` décrit sur ses propres compteurs
d'outils — « la leçon est moins *tenir la liste à jour* que **ne jamais croire la
liste** » — rencontré sur une autre de ses listes. **Les lots 2 à 7 doivent lire
`US_ONLY_TOOLS` dans les tests, jamais le chiffre neuf dans la doctrine.**

### `ticker_volatility` refuse sur l'HISTORIQUE, pas sur la géographie

Seul refus du panel sur un titre **américain** : `TTAN`. Et `6525.T` refuse pour
la même raison, pas parce qu'il est japonais —
`404 out_of_coverage : « 729 séances exploitables, 1000 requises pour un
GARCH(1,1) dont la persistance soit estimée et non bruitée »`.

**`TTAN` est la PREMIÈRE ligne du portefeuille, à 29,4 % du poids.** Le quant
n'a aucune volatilité GARCH sur sa plus grosse position. Ce n'est pas un trou de
couverture, c'est le même plancher d'historique que le §2 chiffre.

---

## 2. « Un appel pour plusieurs titres » n'est vrai que de la moitié légère (lot 4)

Le plafond ne borne pas un endpoint, il borne une **réponse** : un outil qui rend
dix titres rend dix fois le poids. Dérivé du détail du comité, outil par outil,
en **pire cas** (on ne dimensionne pas un plafond sur une moyenne) :

| titres tenant sous le plafond | outils |
|---|---|
| **0** — refusé même à UN titre | `ticker_ohlcv` |
| **1** | `ticker_filings`, `ticker_insiders` |
| **2** | `ticker_fundamentals_long`, `ticker_quality` |
| **3** | `ticker_implied_volatility` |
| **5** | `ticker_fundamentals`, `ticker_dcf`, `ticker_estimate_revisions`, `ticker_analyst_actions` |
| **6-9** | `ticker_shareholder_returns`, `ticker_valuation_bands`, `ticker_risk_metrics`, `ticker_short_interest` |
| **≥ 10** | les **23** autres, jusqu'à 2 844 titres (`ticker_analyst_grades`) |

**23 outils sur 37 batchent dix titres, 14 non**, et les 14 sont exactement les
lectures lourdes du comité. Ce que le lot 4 reçoit n'est donc pas « un outil
multi-tickers », c'est **un plafond de titres PAR OUTIL, dérivé de la mesure**,
et le constat qu'un `ohlcv` multi-tickers est impossible par construction.

---

## 3. La VaR sur les poids actuels est faisable à 95 %, et PAS à 99 % (lot 5)

Six lignes ouvertes. L'historique long de chacune, et l'intersection :

| ligne | symbole de cotation | poids | séances | depuis |
|---|---|---:|---:|---|
| EOG | EOG | 18,08 % | **9 332** | 1989-10-04 |
| RIO | RIO | 13,22 % | 9 147 | 1990-06-28 |
| AIXA | AIXA.DE | 9,34 % | 7 411 | 1997-11-11 |
| AIXA.DE | AIXA.DE | 9,33 % | 7 411 | 1997-11-11 |
| TMDX | TMDX | 20,65 % | 1 881 | 2019-05-02 |
| **TTAN** | TTAN | **29,39 %** | **467** | **2024-12-12** |

**Intersection : 457 séances, soit 456 rendements** (2024-12-12 → 2026-10-23).
À comparer aux **168 séances** de `/portfolio/history` (l'artefact annonce encore
134 : le chiffre date du 16/09). L'historique long des lignes fait donc passer de
168 à 456 observations — et c'est bien l'argument du lot.

Confrontés aux seuils **du dépôt** (importés de `risk_metrics` et `risk`, jamais
réécrits ici) :

| famille | seuil | 456 obs. |
|---|---:|---|
| VaR / CVaR 95 % (`MIN_SESSIONS_DISPERSION`) | 189 | **oui** |
| covariance portefeuille (`MIN_SESSIONS_PORTFOLIO`) | 250 | **oui** |
| régression / bêta (`MIN_SESSIONS_REGRESSION`) | 378 | **oui** |
| **VaR / CVaR 99 % (`MIN_SESSIONS_TAIL_99`)** | **504** | **non** |
| ratios de moyenne (`MIN_SESSIONS_MEAN`) | 756 | non |
| GARCH (`MIN_SESSIONS_GARCH`) | 1 000 | non |

**La contrainte est portée par la ligne la plus LOURDE, pas la plus légère** :
`TTAN`, 29,4 % du portefeuille, introduite en bourse le 2024-12-12. Il manque
**47 séances** pour le 99 %, soit début janvier 2027. Le lot 5 promet « VaR
historique, paramétrique et Monte Carlo et CVaR » : les quatre sont calculables
**à 95 %**, aucune à 99 %, et c'est à dire dans le payload plutôt qu'à découvrir
après coup.

Valeurs effectivement calculées sur les 456 rendements, en devise de cotation
(faisabilité numérique, **pas** des chiffres à servir) :

| mesure | poids servis | lignes fusionnées par ISIN |
|---|---:|---:|
| VaR 95 % historique | 2,4037 % | 2,4037 % |
| CVaR 95 % historique | 3,6748 % | 3,6748 % |
| VaR 95 % paramétrique | 2,8596 % | 2,8596 % |
| VaR 95 % Monte Carlo (10⁵ tirages) | 2,7636 % | 2,7612 % |

### Le doublon AIXA / AIXA.DE : l'hypothèse évidente est MESURÉE FAUSSE

Deux lignes ouvertes portent le même titre, **même ISIN `DE000A0WMPJ6`, même
symbole de cotation**, donc deux colonnes de rendements **identiques** — soit
**18,66 %** du portefeuille. La matrice de covariance 6 × 6 est bien dégénérée :
**rang 5**, plus petite valeur propre **6,09 × 10⁻¹⁹**, corrélation hors
diagonale **exactement 1,0**.

**Et la conclusion qu'on en tire d'instinct est fausse.** « Donc Cholesky
échoue, donc la Monte Carlo est impossible » : non. `numpy.linalg.cholesky`
**réussit** — la valeur propre est positive, même de 19 ordres de grandeur sous
les autres — et les quatre VaR sont identiques aux deux premières décimales
(l'écart Monte Carlo, 0,24 pb, est celui du tirage). C'est de l'arithmétique
exacte : un actif traité comme deux moitiés parfaitement corrélées donne le même
`w'Σw` que le même actif entier. **Le doublon ne déplace pas la VaR.**

**Il déplace la CONCENTRATION, qui compte des lignes :**

| | servi par `/summary` | fusionné par ISIN | écart |
|---|---:|---:|---|
| lignes | **6** | 5 | −1 |
| HHI | 0,196586 | **0,214005** | **−8,1 %** en relatif |
| lignes effectives | 5,0868 | **4,6728** | **+0,41 ligne de trop** |
| poids max | 0,293911 | 0,293911 | — |

Le risk manager lit la concentration pour tenir les limites du mandat, et elle
est **optimiste de 8 %** — un portefeuille annoncé plus diversifié qu'il n'est.
C'est là qu'est le coût du doublon, pas dans la VaR.

---

## 4. Le rapprochement par identifiant du lot 2 n'a rien sur quoi joindre

Mesuré dans le schéma de production, pas dans les modèles : les **14 colonnes**
de `universe` sont `symbol, name, sector, industry, country, market_cap,
exchange, mic, summary, delisted, snapshot_date, snapshot_date_source,
provenance, upstream_confirmed_at`. **Aucun ISIN. Aucun LEI. Aucun CUSIP. Aucun
FIGI.** Les seules colonnes identifiantes de tout le schéma sont
`transactions.isin` (**8 valeurs distinctes**, saisies à la main) et
`halal_status.isin`.

| | |
|---|---:|
| lignes de `universe` | 127 143 |
| dont vivantes | 105 794 |
| avec un nom | 126 222 |
| noms distincts après normalisation | 71 370 |
| lignes de `halal_status` | **0** |

**`halal_status` est vide.** Le seul outil que l'artefact attribue au
*compliance officer* (`ticker_halal_status`) sert donc `never_verified` sur tout
l'univers — ce qui est le comportement correct, et qui veut dire que le poste
n'a aujourd'hui **aucune** donnée propre.

Le plan du lot 2 est « identifiant d'abord (ISIN, puis LEI via GLEIF), nom
ensuite ». **La première moitié n'est pas applicable** : il n'existe aucune
colonne où poser l'ISIN d'AFSC. Le seul identifiant partagé entre une liste
d'exclusion et l'univers est le **ticker**.

**Un chemin existe, et il a un prix mesuré** : `/profile` sert l'ISIN — **11 fois
sur 11** quand FMP répond, **0 fois sur 2** quand c'est yfinance. Donc un ISIN
par titre, au prix d'**un appel par titre**, et seulement sur le périmètre FMP.
Sur 127 143 lignes d'univers, ce n'est pas un rapprochement, c'est une
ingestion : si le lot 2 veut joindre par ISIN, il doit d'abord **ajouter la
colonne**, et c'est un `ALTER TABLE` à la main sur une table régénérable par son
`refresh_*` — donc la bonne porte est `scripts/refresh_universe.py`, pas la
route.

### AFSC est bien le pivot, et le fichier public a 15 mois

Le seul fichier en libre-service est
`investigate-dataset-july-2025.xlsx` — **47 592 octets, daté de juillet 2025**,
soit **15 mois** au 25/10/2026. La page de téléchargement réserve le reste à une
demande nominative, gratuite pour les usages non lucratifs.

| | mesure |
|---|---:|
| sociétés | **255** |
| avec `Primary ISIN` | **255 (100 %)** |
| avec `Primary Symbol` | **255 (100 %)** |
| Divestment Shortlist | 103 |
| Occupations | 187 |
| Prisons | 56 |
| Borders | 61 |
| places principales | NYSE 72, **TASE 70**, NASDAQ 38, Tokyo 11, Paris 8 |

L'affirmation « ISIN et ticker dans le fichier » est **confirmée au taux de
100 %**. Rapprochement avec l'univers :

- **par ISIN : nul par construction** (pas de colonne) ;
- **par ticker exact : 144 / 255 = 56,47 %** ;
- par nom exact : 66 / 255 = 25,88 %.

### GLEIF : 9 351 997 lignes, deux colonnes, aucun nom

Le fichier quotidien (`mapping.gleif.org/api/v2/isin-lei/…/download`) fait
**32 859 831 octets** zippés, contient un seul CSV
(`lei-isin-20261025T081510.csv`) et **9 351 997 lignes** — le « 9,35 M » de
l'artefact, au millier près. Son en-tête est **`LEI,ISIN`** et rien d'autre.

Deux conséquences, et la seconde contredit le plan :

1. il résout **133 des 255 ISIN d'AFSC, soit 52,16 %** ;
2. **il ne porte aucun nom.** Rapprocher une liste à noms seuls « via le fichier
   GLEIF ISIN↔LEI » est impossible : il faudrait en plus la **Golden Copy** des
   LEI (LEI → raison sociale), qui est un autre fichier, d'un autre ordre de
   taille, que le plan ne nomme pas.

### Les listes de sanctions ne rapprochent presque rien d'un univers d'actions

Noms d'**entités** seulement — les personnes physiques sont écartées, les
compter aurait gonflé un dénominateur dont on sait d'avance qu'il ne peut rien
rapprocher d'un titre coté.

| source | octets | personnes | entités | nom exact | + après nettoyage |
|---|---:|---:|---:|---:|---:|
| OFAC `CONS_PRIM.CSV` | 268 508 | 118 | 368 | **24 (6,52 %)** | 10,60 % |
| ONU, Conseil de sécurité | 2 175 904 | 733 | 274 | **0 (0,00 %)** | 0,73 % |
| UE, liste consolidée (FSF) | 25 899 600 | 4 490 | 1 779 | **5 (0,28 %)** | 0,90 % |
| Royaume-Uni, FCDO | 22 051 514 | 4 058 | 2 350 | **9 (0,38 %)** | 2,17 % |

**Le programme NS-CMIC est confirmé au chiffre près** : `CMIC-EO13959` compte
**68 lignes**, dont **53 portent un ISIN** dans leur champ de remarques —
exactement les « 68 entrées dont 53 avec ISIN » de l'artefact.

Et le constat d'ensemble : **48 Mo de XML pour 14 noms rapprochés exactement**,
sur deux listes (UE et Royaume-Uni) dont l'objet n'est pas l'actionnariat coté.
À la cadence de rechargement **quotidienne que le plan prévoit** — cadence
annoncée par le plan, pas mesurée ici — c'est 48 Mo par jour. La priorité du lot
2 est AFSC et l'OHCHR ; le coût d'exploitation des listes de sanctions pour leur
apport n'est pas une opinion, c'est 0,28 % et 0,38 %.

### `moov-io/watchman` contre parseurs maison : l'arbitrage est devenu sans objet

Le plan posait ce choix comme à trancher en Phase 0. **La mesure le rend
inutile** : les quatre listes sont parsées ici par un lecteur stdlib de quelques
lignes par source — `csv` pour OFAC, `lxml` pour les trois XML — et la séparation
personne / entité tient à **un attribut par source** (`type` chez OFAC,
`INDIVIDUALS`/`ENTITIES` à l'ONU, `subjectType/@classificationCode` à l'UE,
`IndividualEntityShip` au Royaume-Uni). Le coût total du parsing est de l'ordre
de la seconde.

Ce qu'apporterait watchman — un service de criblage, son index, son déploiement —
se paierait pour rapprocher **14 noms**. Ajouter un service à l'infrastructure
pour cela serait disproportionné, et surtout : **le problème du lot 2 n'est pas
le criblage, c'est l'absence d'identifiant joignable** (§4). Un moteur de
criblage ne crée pas la colonne ISIN qui manque. Décision proposée au lot 2 :
**parseurs maison**, et le débat n'est pas rouvert par la taille des fichiers
mais par la seule chose qui le rouvrirait — une liste qui servirait des
identifiants plutôt que des noms.

### Les deux fonds publics ne publient aucune liste structurée

| | octets HTML | tableaux | candidats extraits | nom exact |
|---|---:|---:|---:|---:|
| NBIM | ≈ 126 Ko | 1 | 287 | 25 (8,71 %) |
| NZ Super Fund | ≈ 175 Ko | 1 | **27** | 0 |

Les deux tailles sont approchées **parce qu'elles bougent entre deux
chargements** — le NZ Super Fund a rendu 175 347 puis 175 179 octets à vingt
minutes d'écart. C'est le fait qui compte, plus que l'octet : une page dont le
corps change n'a **aucune date de publication à épingler**, là où un fichier en a
une. Le seuil d'âge dans `/health` qu'exige la règle du dépôt (« tout jeu
reconstruit part avec sa planification, son seuil d'âge et son watchdog ») n'a
donc rien à mesurer sur ces deux sources, et c'est une raison de plus de les
traiter en appoint.

NBIM porte bien sa liste dans la page, et c'est le meilleur taux de la famille à
noms seuls. **Le NZ Super Fund, non** : les 27 candidats extraits sont de la
navigation (`Artboard`, `Beliefs`, `- Derivatives`). Les deux exigeraient un
**scraper**, donc une source fragile à côté de sources qui servent un fichier —
l'artefact classe déjà NBIM « en appoint », et la mesure dit que le NZ Super Fund
mérite le même traitement ou l'abandon.

### L'OHCHR : 212 sur 214, et deux pièges d'extraction

`A/HRC/63/20` (version avancée) — **563 498 octets, 18 pages, 0 page sans
texte**. Le compte de **214 sociétés au 25/09/2026** est confirmé par la source.
La liste est dans l'**annexe I**, en tableau : `No. | Business enterprise |
Listed activity | Home State | Type of involvement`.

**Premier piège, et il produit un faux positif silencieux** : le rapport
numérote ses **paragraphes** (« 18. OHCHR continued… »). Un motif « numéro +
point » en extrait **48** et les compte comme des sociétés — c'est l'erreur que
cette mesure a d'abord commise. Les lignes du tableau **n'ont pas de point**
après le numéro.

**Second piège** : **46 lignes sur 212 débordent** sur la ligne suivante
(« 9 Airbnb Inc. (e) United States of » / « America … »). Un motif par ligne en
rend **166** et ne le dit pas. Avec recollage : **212 sur 214**, les deux
manquants portant un libellé d'activité hors de la classe `(a)`-`(i)` mesurée.
Un extracteur doit donc se vérifier **contre le compte annoncé par le rapport**,
jamais contre le nombre de lignes qu'il réussit à lire.

Ce que le tableau apporte au-delà des noms, et que le lot 2 veut dans
`exclusion_source.motif` : **199 « Contribution » et 13 « Direct linkage »**, et
**189 sièges en Israël** sur 212. Le degré d'implication est publié par ligne
depuis cette mise à jour.

Rapprochement avec l'univers : **24 / 212 = 11,32 %** exact, **21,70 %** après
nettoyage des formes juridiques. C'est normal et il faut le dire : l'essentiel
des 212 sont des sociétés israéliennes non cotées.

### Le scoreur approché change la charge humaine d'un facteur 10 à 150

Le plan prévoit « cleanco + RapidFuzz pour PROPOSER des candidats, validés une
fois par Daoudi ». Mesuré à seuil 90, trois scoreurs, sur le même échantillon :

| source | `WRatio` | `WRatio` + garde de longueur | `token_sort_ratio` |
|---|---:|---:|---:|
| OHCHR (166 noms) | **131** | 18 | **9** |
| OFAC | 118 | 9 | 6 |
| ONU | **151** | 5 | 1 |
| UE | 113 | 1 | 0 |
| Royaume-Uni | 113 | 0 | 0 |

**`WRatio` est le mauvais scoreur, et son défaut est structurel** : il porte une
composante de sous-chaîne qui rend 90 dès qu'un nom **court** de l'univers est
contenu dans le nom long de la liste. Mesuré : « Agrifood Marketing Ltd. » → `d m`,
« Africa Israel Investment Ltd. » → `stm`, « Ackerstein Industries Ltd. » → `ies`.
Proposer 131 candidats de cette qualité ne fait pas gagner du temps à un humain,
il lui en coûte.

`token_sort_ratio` rend **9 candidats au lieu de 131**, et ils sont bons :
« Bezeq, the Israeli Telecommunications Corp. Ltd. » → `bezeq the israel
telecommunication` (97,1), « Bank Leumi Le-Israel Ltd. » → `bank leumi le israel
bm` (93,0), « Alony-Hetz Properties and Investments Ltd. » → `alony hetz
properties investments` (94,3). **Une garde de longueur** (le candidat retenu
fait au moins 60 % de la longueur de l'interrogation) rattrape `WRatio` de 131 à
18, mais ne le rend pas meilleur que `token_sort_ratio`.

**Et même `token_sort_ratio` à 90 produit un faux positif visible** : « Altice
International Ltd. » → `atlantic international` (90,5). La validation humaine
de l'artefact n'est donc pas une précaution de principe, elle est nécessaire —
la mesure la justifie plutôt que de la supposer.

---

## 5. Il y a TROIS taxonomies d'industrie servies, pas deux (lot 3)

Le lot 3 annonce couvrir « les DEUX taxonomies servies : FMP et Yahoo ». Mesuré,
l'API en sert **trois**, et la troisième est celle où la recherche commence.

| vocabulaire | libellés | servi par |
|---|---:|---|
| FinanceDatabase (`universe.industry`) | **69** industries, 11 secteurs GICS | `/screener`, `/peers`, items d'univers |
| Yahoo (`/screener/global`) | **89** utilisables **+ 56** déclarées mais vides | screener mondial |
| FMP + Yahoo (`/profile`) | libellés propres | fiche de chaque société |

Couverture du champ : **110 222 / 127 143 = 86,69 %** des lignes d'univers
portent une industrie.

**Les deux listes du screener mondial sont DISJOINTES**, et c'est un piège de
lecture : leur intersection est **vide**, donc soustraire les comptes
(`89 − 56 = 33`) donnerait un nombre qui ne désigne rien. 89 utilisables,
56 autres libellés qui ne rendent aucune ligne.

**Et les vocabulaires ne se recouvrent presque pas** : seulement **7 libellés sur
89** sont communs au screener mondial et aux 69 de FinanceDatabase (`Airlines`,
`Biotechnology`, `Capital Markets`, `Chemicals`, `Entertainment`,
`Specialty Retail`, `Tobacco`). Une table écrite contre FMP et Yahoo **ne mordrait
pas** sur `/screener`, où le sourcing commence.

Sur les 12 libellés que `/profile` a réellement servis :

| | compte | exemple |
|---|---:|---|
| égalité exacte avec les utilisables Yahoo | **4** | `Semiconductors`, `Steel` |
| rapprochés après normalisation naïve | 1 | `Medical - Devices` → `Medical Devices` |
| retrouvés dans les industries **VIDES** | 3 | `Software - Application` → `Software Application` |
| retrouvés dans les vides **seulement en SUPPRIMANT le `&`** | 1 | `Semiconductor Equipment & Materials` |
| introuvables partout | 3 | `Industrial Materials`, `Other Precious Metals` |

La normalisation naïve est donc **juste 5 fois sur 12**, et le choix sur `&` —
le transformer en « and » ou le supprimer — déplace le résultat d'un libellé.
C'est exactement le défaut mesuré sur `YAHOO_TO_GICS` (4 paires justes sur 11) :
une table **explicite** par vocabulaire, pas une règle de chaînes.

### L'argument de séquencement du lot 3 est vrai d'UN screener et faux de l'autre

« Le screener mondial ne sait pas filtrer banques, assurances, alcool ni
défense (ces industries y rendent zéro ligne) » — **confirmé**. Les 56
industries vides contiennent précisément `Aerospace Defense`,
`Banks Diversified`, `Banks Regional`, `Beverages - Brewers`,
`Beverages - Non-Alcoholic`, `Beverages - Wineries & Distilleries`,
`Insurance Diversified`, `Insurance Life`, `Insurance Property Casualty`,
`Insurance Reinsurance`, `Insurance Specialty`,
`Financial Data Stock Exchanges`. Nuance utile : le screener mondial **sait**
filtrer `Gambling`, `Resorts & Casinos` et `Tobacco`, qui sont dans les 89.

**Mais le screener US, lui, les filtre tous**, et l'artefact ne le dit pas :

| industrie | lignes rendues par `/screener` |
|---|---:|
| Capital Markets | 576 |
| Banks | 495 |
| Insurance | 159 |
| Hotels, Restaurants & Leisure | 131 |
| Consumer Finance | 86 |
| Aerospace & Defense | 62 |
| Beverages | 26 |
| Thrifts & Mortgage Finance | 11 |
| Tobacco | 4 |

Ces comptes portent sur le **périmètre par défaut** de `/screener`
(`country=United States` et la liste blanche de MIC américains), ce qui est
exactement le point : les deux screeners ne couvrent pas la même géographie, et
celui qui sait filtrer est celui qui ne voit que les États-Unis.

Donc « appliqué APRÈS la recherche, sur la fiche de chaque société » est le bon
choix **pour le screener mondial seulement**. Côté US, le filtre peut mordre
**pendant** la recherche, en une clause, sur un vocabulaire de 69 libellés — et
s'en priver ferait remonter 495 banques dans une présélection qui n'en veut
aucune. Le lot 3 a donc **deux points d'application à écrire, pas un** : une
clause sur `universe.industry` côté US, et une vérification sur la fiche pour le
reste du monde, où le screener ne peut rien écarter.

### Un titre du portefeuille n'a aucune fiche

Sur 14 symboles suivis interrogés, **13 répondent 200** (11 par FMP, 2 par
yfinance) et **13 portent une industrie**. **`AIXA` ne rend rien** —
`source: null`, pas d'industrie, pas d'ISIN — alors que `AIXA.DE` répond. Le
filtre sectoriel « sur la fiche de chaque société » n'aurait donc **aucune
industrie** pour une ligne ouverte du portefeuille, et c'est la même ligne que le
§3 trouve en doublon : **18,66 % du portefeuille** une fois fusionnée.

---

## 6. Écrire : le MCP est en lecture seule, et le gabarit de fraîcheur existe déjà (lot 1)

| | mesure |
|---|---:|
| outils MCP (`list_tools()`) | **81** |
| noms en doublon | **0** |
| `relay_get` dans les trois modules | **86** |
| `relay_post` / `put` / `patch` / `delete` | **0 / 0 / 0 / 0** |
| outils dont le nom évoque une écriture | **0** |

Le point à trancher du lot 1 est donc réel et il est **structurel, pas un
réglage** : écrire des propositions demande soit un relais en écriture (qui
n'existe pas, dans aucun verbe), soit un script local sur le modèle de
`scripts/set_halal_status.py`. Le dépôt a déjà rendu cet arbitrage une fois, et
sa raison s'applique mot pour mot ici : **c'est l'absence d'outil MCP, et non un
contrôle d'accès, qui empêche un modèle de poser le verdict** — la clé partagée
partant en clair dans le bundle du SPA, un POST derrière elle serait ouvert à
quiconque ouvre les devtools.

### Décision proposée au lot 1, et pourquoi le cas de `halal_status` ne se recopie PAS

Le réflexe est de conclure « donc un script local, comme `set_halal_status` ».
**C'est insuffisant, et la raison est dans la nature de la donnée.** Un statut
halal est un verdict **humain** recopié d'un certificateur : le faire saisir par
un humain est exactement juste. Une proposition est une sortie **de machine**
dont toute la valeur tient à l'instant où elle a été produite — le lot 1 promet
un prix d'entrée pris à la première clôture **APRÈS** la proposition. Si seul un
humain écrit, l'horodatage devient celui de sa **transcription**, pas celui de la
proposition, et la garantie de non-connaissance du futur tombe avec. On aurait un
journal inattaquable d'une date fausse.

Trois chemins, et le défaut de chacun :

| chemin | ce qui cloche |
|---|---|
| route d'écriture derrière la clé partagée | la clé part dans le bundle : un journal servant à **juger** l'équipe serait falsifiable par quiconque ouvre les devtools, et l'horodatage serait auto-déclaré |
| saisie humaine (modèle `set_halal_status`) | l'horodatage devient celui de la transcription → le prix d'entrée n'est plus « la clôture d'après », et la cadence quotidienne demande un travail manuel que le cadrage exclut |
| **script local lancé par la session qui propose** | aucune surface publique, aucune clé nouvelle, et l'horodatage est celui de la **base** |

**Retenu : le troisième**, avec trois contraintes qui en font la valeur et qui
sont à écrire dans le lot, pas supposées :

1. **La table est en AJOUT SEUL, et le script n'expose aucun chemin de
   modification ni de suppression.** Un journal qu'on peut réécrire ne mesure
   rien.
2. **L'horodatage vient du serveur de base, jamais de l'appelant.** C'est la
   seule valeur qu'un processus qui se juge lui-même ne peut pas choisir.
3. **Aucun outil MCP d'écriture n'est ajouté** : la surface de lecture reste en
   lecture seule, donc un modèle qui consulte le portefeuille fictif ne peut pas
   récrire son propre historique. C'est la moitié de la garantie du dépôt qui,
   elle, se recopie telle quelle.

Coût assumé et nommé : les propositions ne peuvent être enregistrées que depuis
une session qui a `DATABASE_URL`, donc depuis le poste. C'est déjà la condition
de toutes les ingestions du dépôt (`refresh_*`), et c'est le prix de n'ouvrir
aucune route d'écriture sur une API dont la clé est publique.

### Où les jeux neufs se brancheront : `/health` suit 8 jeux, avec un seuil chacun

La règle du bloc veut que « tout jeu reconstruit part avec sa planification, son
seuil d'âge dans `/health` et le cron-watchdog qui le lit ». Le gabarit existe
déjà et il est mesuré — il n'y a rien à inventer, seulement des entrées à
ajouter :

| jeu | âge au 25/10 | seuil |
|---|---:|---:|
| `universe` | 84 j | 100 j |
| `thirteenf_breadth` | 68 j | 165 j |
| `financial_metrics` | 37 j | 120 j |
| `cvm_financial_metrics` | 36 j | 200 j |
| `universe_b3_listed` | 22 j | 45 j |
| `discovery_metrics_market` | 2 j | 4 j |
| `discovery_metrics_market_bvmf` | 2 j | 4 j |
| `analyst_estimates_capture` | 1 j | 3 j |

Les seuils en place vont de **3 à 200 jours**, calés sur la cadence de
changement de chaque source — pas sur une valeur commune. Les lots 2 et 3
ajoutent des sources rechargées (chaque liste d'exclusion, la table industrie) :
autant d'entrées ici, chacune avec **son** seuil. Et les deux pages HTML du §4
n'ont **aucune date à comparer** à un seuil, ce qui est la seconde raison de les
traiter en appoint.

À savoir avant d'ouvrir le schéma : `transactions` est la **seule** table non
reconstructible, il n'y a **pas d'Alembic**, et `create_all` n'émet que du
`CREATE` conditionnel — une colonne ajoutée à une table peuplée n'est **jamais**
créée, et le défaut ne se voit qu'à la première écriture, en production. Les
tables de propositions du lot 1 sont neuves, donc gratuites ; la colonne ISIN de
`universe` du §4, non.

---

## 7. Quatre erreurs de cette Phase 0, trouvées et corrigées dans la passe

Elles sont ici parce que chacune est un faux vert reproductible, et qu'une
mesure qui ne dit pas comment elle s'est trompée ne se relit pas.

1. **Le harnais écrasait ses propres mesures.** Chaque sous-mesure chargeait le
   JSON **au démarrage** et le réécrivait à la fin. Deux sous-mesures lancées en
   parallèle repartaient donc du même état, et la seconde à finir effaçait le
   bloc de la première — en annonçant « Écrit : … » comme si tout allait bien.
   La fusion se fait désormais **à l'écriture**. Le bloc `exclusion` a été perdu
   une fois de cette façon.
2. **Un sondage d'étiquettes d'erreur qui ne lisait pas le statut HTTP.** Il
   affichait « pas de champ `error` » pour des réponses **200** parfaitement
   normales, d'où une conclusion fausse sur la gate hors US, corrigée en
   recalculant depuis le détail du comité. C'est la règle du dépôt sur les
   vérifications qui tronquent leur propre entrée, dans une autre forme : **ce
   qui filtre ne doit pas se trouver entre la mesure et sa lecture.**
3. **Le filtre « personne physique » de la liste UE testait le mauvais mot.**
   `subjectType/@classificationCode` vaut **`P` et `E`**, pas « person » et
   « enterprise ». Le filtre écrit sur les mots longs ne reconnaissait **aucune**
   personne : les 4 490 personnes entraient dans le dénominateur des entités et
   écrasaient le taux de rapprochement **par trois** (0,08 % annoncé contre
   0,28 % réel).
4. **Les variables de cette Phase 0 cassent la suite de tests**, et il faut le
   savoir avant de diagnostiquer. `FINTERMINAL_API_KEY` exportée **active**
   `SharedKeyMiddleware` pendant `pytest`, et `tests/conftest.py` ne la
   neutralise pas — contrairement à `DATABASE_URL`, qu'il réécrit explicitement
   (`docs/test-db-guard.md`). Chaque appel `TestClient` sans en-tête sort en
   401. Un run a été abandonné à 74 % sur des dizaines d'échecs qui n'avaient
   rien à voir avec le code ; la consigne est dans l'en-tête du script :
   `env -u FINTERMINAL_API_KEY -u FINTERMINAL_API_BASE -u DATABASE_URL pytest -q`.
   Et le garde-fou de la base vaut d'être relu dans l'autre sens : il protège de
   l'écriture en production, **pas** des variables qu'une mesure ajoute à côté.

Et deux conclusions hâtives, dans l'autre sens, que la mesure a renversées :

- j'ai d'abord déduit du rang déficient de la matrice de covariance que la Monte
  Carlo du lot 5 était impossible. **Faux** (§3) — Cholesky réussit et les VaR
  sont identiques. Le doublon coûte sur la concentration, pas sur la VaR ;
- j'ai présenté le dépassement de plafond de `ticker_ohlcv` et les 12 refus hors
  US comme des trouvailles. **Les deux sont déjà écrits dans le dépôt** — l'un
  dans la description de l'outil avec son barème et son test, l'autre dans
  `US_ONLY_TOOLS` avec la raison de chaque entrée. Ce qui est périmé est
  `CLAUDE.md`, pas le code.

Une hypothèse plausible qui tombe sur une mesure vaut mieux qu'une garde écrite
contre un défaut qui n'existe pas — et une trouvaille qui se révèle déjà
documentée vaut d'être dite comme telle, sinon le prochain lot croira avoir
découvert la même chose une troisième fois.

---

## 8. Ce que chaque lot reçoit de cette Phase 0

| lot | ce qui est tranché par la mesure |
|---|---|
| **1** portefeuille fictif | Aucun relais en écriture dans les 81 outils. **Voie retenue : script local lancé par la session qui propose**, table en ajout seul, horodatage pris sur la base — pas une saisie humaine, qui daterait la transcription et non la proposition. Tables neuves, donc aucun `ALTER TABLE` à risque. Le bloc de fraîcheur de `/health` suit 8 jeux avec un seuil chacun (3 à 200 j) : gabarit à remplir, pas à concevoir. |
| **2** exclusion éthique | Le rapprochement par ISIN **n'a pas de colonne** : ticker (56,47 %) ou rien, sauf à ingérer l'ISIN dans `universe`. GLEIF ne porte **aucun nom** et résout 52,16 % des ISIN d'AFSC. AFSC et OHCHR portent le signal ; UE et Royaume-Uni coûtent 48 Mo pour 14 noms. Scoreur : `token_sort_ratio`, jamais `WRatio` nu. Extracteur OHCHR : se vérifier contre 214, pas contre ce qu'il lit. |
| **3** filtre sectoriel | **Trois** vocabulaires, 7 libellés communs sur 89 : une colonne par taxonomie, pas une normalisation. Le filtre mord **pendant** la recherche côté US (69 libellés) et **après** côté mondial. `AIXA` n'a aucune fiche. |
| **4** multi-tickers | Un comité coûte **370 appels et 5,2 Mo** (`ohlcv` à `1y`), pas 14,9 Mo. Un plafond de titres **par outil** : 23 sur 37 tiennent dix titres, `ohlcv` n'en tient **pas un** au défaut. Et 61 % du temps à chaud vient de deux outils que la doctrine ne dit pas lents. |
| **5** risque sur poids actuels | **95 % oui, 99 % non** (456 obs. contre 504 requises), contrainte portée par `TTAN`, la ligne la plus lourde. Le doublon ne fausse pas la VaR, il fausse la concentration de 8 %. |
| **6** backtest | Rien mesuré, rien bloqué. |
| **7** initiés hors US | Rien mesuré, rien bloqué. |

Un seul fait de cette passe est un vrai manque du dépôt : **la liste des outils
lents classe sur le PREMIER appel quand un comité vit sur les suivants.** À
chaud, les deux outils qu'elle nomme tombent à 0,3 s cumulées, et les deux qui
restent chers — `relative_valuation` et `implied_volatility`, 61 % du temps d'un
comité — n'y figurent pas.

Les deux autres écarts relevés plus haut ne sont PAS des manques du code : le
refus de `ticker_ohlcv` est documenté et assumé dans sa propre description, avec
son barème et son test ; et les 12 refus hors US sont l'épinglage exact des
tests. Dans les deux cas, c'est la doctrine locale non versionnée qui est en
retard sur le dépôt, et l'ordre de lecture à retenir est celui-là : **le code et
ses tests d'abord, `CLAUDE.md` ensuite.**
