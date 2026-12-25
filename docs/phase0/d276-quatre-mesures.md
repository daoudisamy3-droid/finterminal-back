# D276 — quatre points à mesurer, et un seul était un défaut

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures du 2026-12-25.

La dette demandait quatre **mesures** avant toute correction, et c'était la
bonne consigne : **un seul des quatre points est un défaut.** Deux sont des
arbitrages déjà déclarés dans le payload, et un est tout simplement faux.

| point | verdict | suite |
|---|---|---|
| 1. pence contre livres sur `/ratios` | **JUSTE** | rien |
| 2. √252 sur des observations fusionnées | **CONFIRMÉ**, +1,95 % | inscrit **D281** |
| 3. `market_weight` d'une industrie | **CONFIRMÉ**, jusqu'à ×50 | **corrigé ici** |
| 4. fenêtre de l'indice contre celle du titre | **PAS UN DÉFAUT** | rien |

## Point 1 — une cotation en pence avec des comptes en livres : JUSTE

La crainte : Yahoo publie un prix en pence (`GBp`) et des comptes en livres
(`financialCurrency: GBP`) ; un PER formé d'un prix en pence et d'un BPA en
livres serait **100 fois trop grand**.

Recoupement **interne au payload**, sans source tierce : chaque ratio est
reconstruit depuis d'AUTRES champs du même payload servi.

### TSCO.L — prix 537 GBp, capitalisation 33,09 Md GBP

Actions déduites = 33 093 722 112 / 5,37 = **6,163 Md** (flottant servi :
5,992 Md — cohérent). Chiffre d'affaires = capitalisation / `priceToSales` =
75,0 Md. Résultat net = × `profitMargins` = 1 897 M. Fonds propres =
`totalDebt` / `debtToEquity` = 11 594 M.

| | reconstruit | **servi** |
|---|---:|---:|
| BPA | 30,78 pence | — |
| actif net par action | 188,13 pence | — |
| **PER** pence / pence | **17,45** | **17,90** |
| PER pence / LIVRES | 1 744,77 | — |
| **P/B** pence / pence | **2,854** | **2,887** |
| P/B pence / LIVRES | 285,437 | — |

### BARC.L — prix 409,75 GBp, capitalisation 54,16 Md GBP

| | pence / pence | pence / LIVRES | **servi** |
|---|---:|---:|---:|
| PER | 6,744 | 674,365 | **8,034** |
| P/B | 0,705 | 70,478 | **0,862** |

**Verdict : juste.** Les valeurs servies sont dans la famille pence/pence, à
2,6 % près sur Tesco (actions diluées, fenêtre TTM) et 19 % sur Barclays (le
rapport `profitMargins` × « revenus » est lâche sur une banque, et le ROE porte
sur des fonds propres moyens). L'hypothèse « comptes en livres » donne des
nombres 100 fois plus grands, et aucun ne ressemble à ce qui est servi. Yahoo
sert les grandeurs PAR ACTION dans l'unité de la COTATION.

Le payload le dit déjà : `currency_check` sert `quote_currency: "GBp"`,
`quote_unit: "GBP"`, `financial_currency: "GBP"`, `withheld: []`. Le contrôle
existait, il n'avait simplement pas été confronté aux chiffres.

## Point 2 — √252 sur des observations fusionnées : CONFIRMÉ, inscrit D281

`merge_stale` compose le rendement d'une séance reportée avec la séance fraîche
suivante : la chaîne compte alors **moins d'observations que de séances**, et
chacune couvre plus d'une séance. `own_block` les annualise toutes par **√252**.

Compteurs servis en production, période `1y` :

| chaîne | observations | séances couvertes | séances/obs | sur-annualisation | servi | juste | écart |
|---|---:|---:|---:|---:|---:|---:|---:|
| portefeuille | 203 | 211 | 1,0394 | **+1,95 %** | 31,984 % | 31,372 % | **0,612 pt** |
| écart de suivi | 199 | 211 | 1,0603 | **+2,97 %** | 26,772 % | 25,999 % | **0,772 pt** |

La volatilité du **benchmark** n'a pas ce défaut : 205 observations pour 205
séances, aucune fusion.

**L'approximation est DÉJÀ déclarée dans le payload** —
`assumptions` porte textuellement « Annualisation par √252 par observation, y
compris pour une observation fusionnée sur deux séances », et
`method.annualization_factor: 252`. Ce n'est donc pas un chiffre faux caché,
c'est une approximation nommée dont personne n'avait mesuré la taille.

Elle est maintenant mesurée, et c'est ce qui la rend corrigeable : le facteur
juste est `√(252 × observations / séances couvertes)`. La correction déplace une
métrique publiée de 0,6 à 0,8 point, ce qui demande son propre lot — **D281**.
On ne corrige pas une métrique servie dans le lot qui la mesure.

## Point 3 — `market_weight` d'une industrie : CONFIRMÉ, jusqu'à ×50

**C'est le seul vrai défaut des quatre, et il était servi en production.**

Yahoo appelle `market weight` trois grandeurs — c'est documenté dans le module
depuis le chantier de découverte. Ce qui ne l'était pas : **`overview["market_weight"]`
est une QUATRIÈME lecture, et son sens dépend de l'objet qui la porte.**

Mesuré sur trois industries de la technologie :

| industrie | sa ligne dans la table `industries` du secteur | `yf.Industry(...).overview["market_weight"]` | écart |
|---|---:|---:|---:|
| semiconductors | 0,312600670 | 0,31260067 | **0,00e+00** |
| software-infrastructure | 0,215451420 | 0,21545142 | **0,00e+00** |
| consumer-electronics | 0,176415670 | 0,17641567 | **0,00e+00** |

La table des industries d'un secteur somme à **0,999999967** : ce sont des parts
du SECTEUR. Donc `Industry.overview["market_weight"]` est une part de son
**secteur**, là où `Sector.overview["market_weight"]` est une part du **marché**.
Même clé, deux grandeurs.

Elle était passée à `shape_top_companies` sous le nom `sector_weight`, et le
produit servi sous `weight_in_market`.

### Ce qui était servi

`/markets/industry/semiconductors`, production, 2026-12-25 :

| symbole | `weight_in_sector` *(en fait : dans l'industrie)* | `weight_in_market` **SERVI** | juste | facteur |
|---|---:|---:|---:|---:|
| NVDA | 0,36296633 | **0,11346352** | 0,03635194 | **3,12** |
| AVGO | 0,20322332 | 0,06352775 | 0,02035330 | 3,12 |
| SKHY | 0,09356382 | 0,02924811 | 0,00937064 | 3,12 |

**NVIDIA était servie à 11,35 % du marché actions US quand le produit complet
vaut 3,64 %.** Et 11 % pour NVIDIA est parfaitement plausible : c'est ce qui rend
le défaut dangereux.

Quatre choses étaient fausses à la fois, et trois sont des NOMS :

1. `weight_in_sector` portait une part de l'**industrie** (`top_companies` somme
   à 1,0 par industrie : 1,000000014 sur les 45 lignes) ;
2. `weight_basis: "share_of_sector_market_cap"` — faux sur cet endpoint ;
3. `weight_in_market_basis` annonçait « x **sector** market_weight » alors que le
   facteur était un poids d'industrie ;
4. `weight_in_market` valait une part du **secteur**.

### Le facteur d'erreur est l'INVERSE du poids du secteur

Donc il est d'autant plus grand que le secteur est petit — l'inverse de
l'intuition, qui chercherait l'erreur sur les gros secteurs :

| secteur | poids de marché | surestimation |
|---|---:|---:|
| technology | 0,320384 | ×3,1 |
| financial-services | 0,131339 | ×7,6 |
| industrials | 0,105911 | ×9,4 |
| healthcare | 0,101274 | ×9,9 |
| consumer-cyclical | 0,095362 | ×10,5 |
| communication-services | 0,087468 | ×11,4 |
| consumer-defensive | 0,047290 | ×21,1 |
| energy | 0,046309 | ×21,6 |
| basic-materials | 0,023800 | ×42,0 |
| real-estate | 0,020971 | ×47,7 |
| **utilities** | **0,019893** | **×50,3** |

### Le correctif

`shape_top_companies` prend une **portée** (`scope`) qui dit dans quoi le poids
publié est une part, et un **`market_multiplier` qui mène jusqu'au MARCHÉ**, pas
jusqu'au parent. Sur une industrie il en faut deux, et l'appelant les multiplie.

`yf.Industry` ne publie qu'un des deux facteurs : le second est lu chez le
secteur, **par `get_sector`, donc par son cache** (TTL `yahoo_sectors`, le même
que celui de l'industrie) — sur un secteur déjà consulté, aucun appel sortant de
plus. Un test le verrouille, et un défi qui lit le secteur hors cache fait
tomber deux tests.

Secteur muet ⇒ `weight_in_market` reste `null` avec sa raison, et le reste de la
page vit. **Un poids de marché faux est pire qu'absent** quand il l'est 50 fois.

### Le contrôle d'intégrité qui prouve que la chaîne est fermée

Vérifié en réel sur les 45 lignes de `semiconductors` : la somme des parts de
marché des sociétés vaut **0,10015236**, exactement la part de marché de
l'industrie entière — à l'excès de 1,4e-8 près que Yahoo publie lui-même sur
ses poids d'industrie. Avant le correctif, cette somme valait 0,31260067, soit
un tiers du marché actions américain pour 45 fabricants de puces.

### `DISCOVERY_CACHE_VERSION` v1 → v2

Obligatoire : sans le bump, une industrie déjà en cache servirait l'ancien nom
ET l'ancien poids de marché pendant tout le TTL. Le test qui épingle cette
constante existe pour interdire les bumps **gratuits** ; celui-ci est justifié,
et sa docstring le dit maintenant.

## Point 4 — la fenêtre de l'indice contre celle du titre : PAS UN DÉFAUT

`_benchmark_trailing` lit l'indice par `close_on_or_before`, donc chaque borne
peut **reculer** jusqu'à `MAX_CARRY_FORWARD_DAYS` (10). Mesuré sur un décalage
de 3 jours au début et 1 à la fin d'une fenêtre de 365 jours :

| | |
|---|---:|
| fenêtre du titre | 2025-12-24 → 2026-12-24 (365 j) |
| fenêtre de l'indice | 2025-12-21 → 2026-12-23 (367 j) |
| cumul servi (sur la fenêtre de l'INDICE) | 11,637127 % |
| annualisé avec le dénominateur du TITRE | 11,637127 % |
| annualisé avec son propre dénominateur | 11,570175 % |
| **écart** | **0,067 point** |

Trois raisons de ne pas en faire un défaut :

1. **la fenêtre de l'indice EST servie** (`start_date`, `end_date`), donc le
   décalage est lisible dans le payload ;
2. **le dénominateur du titre est un choix délibéré**, écrit en commentaire
   depuis l'origine : les deux taux doivent partager leur dénominateur pour se
   comparer. Le CUMUL, lui, porte bien sur la fenêtre réelle ;
3. **sur un même calendrier il n'y a aucun décalage** — EOG contre `^GSPC`,
   production du 2026-12-25 : les trois horizons (1 an, 3 ans, 5 ans) servent
   des bornes identiques des deux côtés, 0 jour d'écart.

Le mécanisme ne mord donc que sur un couple à calendriers différents, et
`benchmark.close_time_mismatch` signale déjà ce cas pour le bêta.

## Défis — six, tous tombés

| défi | tests tombés |
|---|---:|
| le second facteur n'est plus appliqué (le défaut reposé) | 1 |
| le champ reprend le nom qui mentait | 5 |
| un secteur muet sert quand même un poids de marché | 1 |
| le poids du secteur lu HORS cache | 2 |
| la version de cache revient à `v1` | 2 |
| **contre-test** : le poids de marché toujours `null` | 1 |

Et un **test de doctrine du dépôt est tombé pendant le chantier**, à raison :
`test_the_three_homonymous_weights_get_three_distinct_names` exige qu'un produit
soit NOMMÉ comme calculé. La première version du correctif mettait ce nom à la
charge de l'appelant — et au premier essai, l'appelant l'a oublié. Le nom
**découle** désormais de la portée. Mettre une garantie à la charge de
l'appelant, c'est accepter qu'il l'oublie.

## Un test qui testait une COÏNCIDENCE, et qui est tombé sans défaut

`test_the_movers_cache_changes_shape_without_emptying_the_sectors_cache`
affirmait `MOVERS_CACHE_VERSION != DISCOVERY_CACHE_VERSION`. Les deux compteurs
sont **indépendants** : ils ont simplement atteint `v2` en même temps, et le
test est tombé **alors que rien n'était cassé**.

Une égalité de valeurs ne dit rien d'un partage de constante. La garde vérifie
désormais ce que sa docstring affirme : que chaque famille de clé porte SA
constante, et que bouger l'une ne bouge pas l'autre.

## Fichiers

| fichier | rôle |
|---|---|
| `app/services/yahoo_discovery.py` | `scope`, `market_multiplier`, `_poser_le_poids_de_marche`, cache `v2` |
| `tests/test_d276_quatre_mesures.py` | 11 tests |
| `tests/test_sectors_discovery.py` | la garde de coïncidence devient une garde d'indépendance |

**87 tests verts** sur `test_d276` + `test_sectors_discovery`, **544** sur le
périmètre découverte / secteurs / industries / marchés.
