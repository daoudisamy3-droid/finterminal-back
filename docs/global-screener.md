# Screener mondial — la décision

Lot du **2026-10-04**. Mesure : `docs/phase0/global-screener.md`, produite par
`scripts/measure_global_screener.py`. Rien ici n'est servi qui ne soit mesuré
là-bas.

Ce document dit ce que `/api/v1/screener/global` SERT, ce qu'il REFUSE, et
pourquoi. Il n'ouvre aucune route de conseil : un screener PRÉSÉLECTIONNE.

---

## 1. Une route NEUVE, et pas un paramètre de `/api/v1/screener`

Quatre raisons, dans l'ordre de leur poids.

**1. Deux référentiels.** `/api/v1/screener` part de la table `universe` et
range une ligne par PAYS DU SIÈGE. `yf.screen` range une ligne par RÉGION DE
COTATION. Les deux ne comptent pas la même chose : notre base met 4 474 lignes
sous « Germany », Yahoo en met 72 587 sous `region=de` parce qu'il y range
Francfort, Stuttgart, Munich et Xetra, cross-cotations américaines comprises.
Mélanger les deux dans une même liste est exactement ce que `metrics_source`
existe pour empêcher depuis back #136.

**2. Deux vocabulaires de filtre.** Notre route filtre sur neuf ratios que NOUS
calculons, par `mic` et par `country`. Celle-ci filtre sur des noms de champs
Yahoo, par `region` et par code de place Yahoo (`PAR`, `JPX`, `SAO`). Fondre
les deux voudrait dire traduire `mic=XPAR` en `exchange=PAR` — une table de
correspondance non mesurée, donc une invention.

**3. Un invariant écrit, qui serait cassé.** La docstring de
`app/routes/screener.py` ouvre sur « Servis 100 % depuis Postgres : zéro appel
réseau externe au runtime ». Ajouter un chemin réseau sous le même préfixe
rendrait cette phrase fausse pour un appelant sur deux, sans qu'il puisse
savoir lequel il est.

**4. Un défaut connu qu'on ne doit pas propager.** `/api/v1/screener` borne à
`country=United States` par défaut, et seul un `country` explicite lève ce
défaut. Ce comportement est volontaire et hors de ce lot ; le porter dans une
route dont la raison d'être est le HORS-US serait absurde.

La route neuve ne touche donc à rien d'existant : nouveau module
(`app/routes/screener_global.py`), nouveau service
(`app/services/yahoo_global_screener.py`), nouveau modèle
(`app/models/global_screener.py`). Les trois seules lignes ajoutées à des
fichiers partagés sont un TTL en FIN de `CACHE_TTL` et l'import + montage du
routeur en FIN du bloc de `app/main.py`.

## 2. Ce qui est SERVI

### 2.1 Le périmètre, obligatoire

Au moins un de `region` ou `exchange`. **Sans périmètre, la route refuse en
422** au lieu d'appeler Yahoo : mesuré, une requête sans filtre rend
**234 066** lignes, l'univers actions entier. Servir ça serait servir un
annuaire sous le nom d'une présélection.

- `region` : un des **50** codes qui RÉPONDENT. La bibliothèque en déclare 59 ;
  9 rendent 0 (`co`, `lk`, `pe`, `ph`, `pk`, `ru`, `sr`, `sw`, `vn`) et sont
  refusés par nom.
- `exchange` : un des **74** codes qui RÉPONDENT. La bibliothèque en déclare
  82 ; 8 rendent 0 (`BER`, `CXI`, `FKA`, `OEM`, `PHP`, `PHS`, `SAP`, `YHD`).
- `sector` : les **11** valeurs Yahoo, toutes vivantes.
- `industry` : un des **89** libellés qui répondent. La bibliothèque en déclare
  145 ; **56** ont perdu leur ponctuation dans sa table (`Oil Gas Integrated`
  au lieu de `Oil & Gas Integrated`) et rendent 0 en 200. Refusés par nom.

### 2.2 Les 23 bornes, toutes SANS DIMENSION

Chaque borne porte son unité dans `filters_applied`, et l'unité est MESURÉE
(cf. §5.3 de la mesure), jamais supposée.

| paramètre | champ Yahoo | unité |
| --- | --- | --- |
| `net_debt_to_ebitda_min` / `_max` | `netdebtebitda.lasttwelvemonths` | rapport |
| `total_debt_to_ebitda_max` | `totaldebtebitda.lasttwelvemonths` | rapport |
| `total_debt_to_equity_max` | `totaldebtequity.lasttwelvemonths` | pourcentage |
| `lt_debt_to_equity_max` | `ltdebtequity.lasttwelvemonths` | pourcentage |
| `ebit_interest_coverage_min` | `ebitinterestexpense.lasttwelvemonths` | rapport |
| `ebitda_interest_coverage_min` | `ebitdainterestexpense.lasttwelvemonths` | rapport |
| `roe_min` / `roe_max` | `returnonequity.lasttwelvemonths` | pourcentage |
| `roa_min` | `returnonassets.lasttwelvemonths` | pourcentage |
| `roic_min` | `returnontotalcapital.lasttwelvemonths` | pourcentage |
| `gross_margin_min` | `grossprofitmargin.lasttwelvemonths` | pourcentage |
| `net_margin_min` | `netincomemargin.lasttwelvemonths` | pourcentage |
| `ebitda_margin_min` | `ebitdamargin.lasttwelvemonths` | pourcentage |
| `current_ratio_min` / `_max` | `currentratio.lasttwelvemonths` | rapport |
| `quick_ratio_min` | `quickratio.lasttwelvemonths` | rapport |
| `pe_min` / `pe_max` | `peratio.lasttwelvemonths` | rapport |
| `price_to_book_max` | `pricebookratio.quarterly` | rapport |
| `ev_to_ebitda_max` | `lastclosetevebitda.lasttwelvemonths` | rapport |
| `ev_to_sales_max` | `lastclosetevtotalrevenue.lasttwelvemonths` | rapport |
| `dividend_yield_min` / `_max` | `forward_dividend_yield` | pourcentage |
| `revenue_growth_1y_min` | `totalrevenues1yrgrowth.lasttwelvemonths` | pourcentage |
| `eps_growth_1y_min` | `dilutedeps1yrgrowth.lasttwelvemonths` | pourcentage |
| `ebitda_growth_1y_min` | `ebitda1yrgrowth.lasttwelvemonths` | pourcentage |

`total_debt_to_equity_max` et `lt_debt_to_equity_max` sont en POURCENTAGE, et
c'est un piège qu'il faut nommer : le `max_lt_debt_to_equity` de
`/api/v1/screener` est un RAPPORT. Les deux routes n'attendent donc pas le même
nombre pour la même idée — d'où deux noms différents et une unité servie dans
chaque réponse. Mesure qui tranche : sur 2222.SR, le critère Yahoo vaut
**19,7825** et `.info["debtToEquity"]`, que yfinance sert en pourcentage, vaut
**19,783**.

### 2.3 Les colonnes de chaque ligne

L'endpoint rend une forme de cotation FIXE de **82 clés**, et **aucune n'est le
critère filtré** (mesure §6). On sert donc ce que la réponse porte réellement,
rien de plus :

```
symbol, name, exchange, exchange_name, region, quote_type,
price, price_currency, price_unit,
market_cap, market_cap_unit,
reporting_currency,
pe_trailing, forward_pe, price_to_book, eps_trailing_12m, book_value_per_share,
dividend_yield_pct, volume, average_volume_3m,
fifty_two_week_low, fifty_two_week_high,
metrics_source
```

Chaque valeur numérique a un refus NOMMÉ possible plutôt qu'un `0.0` : le champ
reste `null` et `unavailable_reasons` porte le nom de la raison, par champ.

### 2.4 Les unités de la ligne, et le piège de la sous-unité

Deux champs d'unité, et PAS un seul, parce que la mesure dit qu'ils diffèrent :

- `price_unit` = `currency` tel que Yahoo le rend. Il peut être une
  **SOUS-UNITÉ** : `GBp` (LSE), `ZAc` (JNB), `ILA` (TLV) mesurées sur ce panel.
- `market_cap_unit` = l'unité **MAJEURE** de cette même devise : `GBP`, `ZAR`,
  `ILS`, `KWD`. Mesuré par l'identité `marketCap / (prix × actions)` sur 40
  lignes de 11 places : **0,0100** sur les sous-unités à facteur cent,
  **0,00100** sur le fils koweïtien (`KWF`), **1,0000** partout ailleurs. Le
  facteur est DÉJÀ appliqué par Yahoo à la capitalisation ; l'appliquer une
  seconde fois serait l'erreur.
- `market_cap_unit_rule` dit LAQUELLE des deux règles a servi :
  `unite_majeure_mesuree` pour les cinq sous-unités mesurées,
  `devise_de_cotation` pour tout le reste. Aucune heuristique de casse : `KWF`
  est tout en capitales et EST une sous-unité, ce qui disqualifie l'idée de
  lire la casse de `GBp` comme une marque.

`KWF` vaut un **millième** de KWD, et le `MINOR_UNIT_FACTOR` du dépôt vaut
**100**. L'entrée `KWF` vit donc dans ce module et PAS dans
`app/services/total_return.py` : l'y ajouter casserait la reconstruction du
rendement total en silence. Ce module ne s'en sert que pour NOMMER l'unité ; il
ne convertit rien.

`reporting_currency` (= `financialCurrency`) est servi SÉPARÉMENT et n'est
l'unité de rien dans ce payload : `NVD.DE` a `reporting_currency: USD` et une
capitalisation en EUR. C'est la devise des COMPTES, et « une place de cotation
n'est pas une source comptable » marche dans les deux sens.

**Ce lot ne règle donc PAS le point ouvert du dépôt** (« la capitalisation
servie à côté d'une cotation en sous-unité n'a pas encore son unité hors
Brésil») pour les routes existantes — il le règle pour CETTE route, et il
NOMME la règle mesurée que les autres pourront reprendre.

### 2.5 Pourquoi un zéro n'est jamais muet

Toute réponse à **0 ligne** porte un `zero_reason` nommé, et les raisons sont
DISJOINTES. Elles couvrent les quatre familles mesurées au §7 de la mesure :

| code | quand |
| --- | --- |
| `region_sans_ligne_chez_yahoo` | une des 9 régions déclarées qui rendent 0 |
| `place_sans_ligne_chez_yahoo` | un des 8 codes de place qui rendent 0 |
| `industrie_sans_ligne_chez_yahoo` | un des 56 libellés d'industrie sans ponctuation |
| `aucune_ligne_du_perimetre_ne_porte_le_critere` | le périmètre a des lignes, mais aucune ne porte un critère appliqué |
| `bornes_trop_etroites` | le périmètre a des lignes, elles portent les critères, aucune ne passe les bornes |
| `page_au_dela_du_total` | `offset >= total` |

Et le compte qui empêche de lire « le critère est rare » là où il faut lire
« la question n'a pas pu être posée » — la leçon de back #132 — est servi
TOUJOURS, pas seulement à zéro :

```
scope_total                       lignes du périmètre, sans aucune borne
criteria_coverage[<paramètre>]    { rows_with_criterion, rows_without_criterion }
```

Une borne de levier posée sur un périmètre bancaire écarte presque tout sans
qu'aucune valeur ne soit fausse : sur `JPX`, l'émetteur isolé 8306.T
(Mitsubishi UFJ) rend `None` sur 13 des 21 critères mesurés, dont les quatre
de levier. `criteria_coverage` est ce qui rend ce fait LISIBLE.

## 3. Ce qui est REFUSÉ, et la mesure qui le disqualifie

| refus | code servi | mesure |
| --- | --- | --- |
| toute valeur de critère en colonne | `valeur_de_critere_non_rendue_par_yahoo` | le corps POST accepte une clé `fields`, Yahoo l'ignore : 3 champs demandés, 1 présent, et ce 1 est `symbol`, toujours là |
| les 2 champs `neteps` | `champ_concatene_dans_la_bibliotheque` | le nom annoncé est une concaténation : refusé comme champ de tri, **IGNORÉ en silence** comme filtre (7 549 au lieu de 515) |
| `consecutive_years_of_dividend_growth_count` | `critere_en_erreur_chez_yahoo` | HTTP **500 — OpenSearch error**, sur `fr` comme sur `us`, avec toute borne |
| les 5 critères de short interest | `couverture_americaine_seulement` | **0** ligne sur `region=fr`, 6 249 à 7 584 sur `region=us` |
| toute borne MONÉTAIRE (dette, EBITDA, CA, capitalisation, BPA) | `borne_monetaire_non_comparable_entre_places` | les montants sont dans la devise de l'émetteur : `7203.T` rend 33 826 197 733 376 en JPY. Un seuil unique ne compare rien |
| les 5 scores ESG et `highest_controversy` | `score_de_jugement_tiers` | hors doctrine : le terminal mesure, il ne classe pas. Et la couverture est de 126 lignes sur 7 549 en France |
| `peer_group` | `notion_de_fonds_hors_perimetre_actions` | 21 des 103 valeurs déclarées rendent 0 et la notion appartient aux fonds, pas à `quoteType: EQUITY` |
| les 15 écrans prédéfinis | `ecran_predefini_hors_perimetre` | ils passent par un AUTRE endpoint (`scrIds`) et sont déjà servis par `/api/v1/markets/movers` |
| un classement par « qualité », un score composite | — | règle du dépôt. `sort` n'accepte que les champs listés, et aucun n'est un score |

Deux refus méritent leur paragraphe.

**Les bornes monétaires.** C'est le refus qui coûte le plus, parce que
« capitalisation minimale » est la première chose qu'on veut dans un screener
mondial. Il n'est pas tenable ici : `intradaymarketcap` est dans la devise de
cotation, et une conversion exigerait un taux par ligne et par date. Le dépôt a
déjà tranché que la conversion se refuse sur mesure plutôt que de s'improviser
(`docs/devise-dcf.md`). Le périmètre par place étant obligatoire, un appelant
qui veut un plancher de capitalisation le pose place par place, dans la devise
de la place — et c'est un chantier à part, qui commence par une mesure de taux.

**Le P/E.** Il est accepté comme BORNE et jamais servi comme mesure. Mesure
qui l'impose : sur `exchange=SAU`, le maximum de `peratio.lasttwelvemonths`
vaut **1 411,96** quand `.info["trailingPE"]` de la ligne de tête vaut
**58,75**. Sur l'émetteur isolé 2222.SR les deux concordent (14,9703 contre
15,0414). L'écart n'est donc pas systématique, mais il existe — et comme aucune
valeur de critère n'est servie, il ne peut tromper personne.

Un dernier piège nommé plutôt que corrigé :
`totalrevenues1yrgrowth.lasttwelvemonths` vaut **5,40540** sur 2222.SR là où
`.info["revenueGrowth"]` vaut **0,282**. Ce ne sont pas deux unités, ce sont
deux grandeurs : douze mois glissants contre dernier trimestre en glissement
annuel. Le paramètre s'appelle donc `revenue_growth_1y_min` et sa description
dit laquelle des deux il borne.

## 4. Pagination, débit, cache

- `limit` ∈ [1, **250**]. Au-delà, Yahoo refuse net en **400 — size is too
  large** ; la route borne donc en 422 avant d'appeler.
- `offset` ≥ 0, sans plafond côté Yahoo : `offset = 100 000` sur un périmètre
  de 7 549 rend 0 ligne, un `total` juste et un statut 200. La route sert
  `page_au_dela_du_total` dans ce cas plutôt qu'une liste vide sans raison.
- `size = 0` est le seul faux vert de forme B3 mesuré ici : 0 ligne avec un
  `total` JUSTE. La route n'expose pas `limit=0`.
- **Débit** : 400 requêtes consécutives en **19,3 s**, zéro 429. Le mode de
  panne « dépassement » n'est pas observé et la route ne prétend pas le
  connaître : elle relaie le statut qu'elle lit, via le `_http_status` du
  dépôt, et ne rend jamais de 500.
- Cache : `CACHE_TTL["yahoo_global_screener"]` = **3 600 s**. Le payload ne
  porte aucun prix de séance qu'on prétende frais — il porte une
  PRÉSÉLECTION, qui bouge à la publication des comptes, pas à la minute. Une
  heure borne le coût d'un balayage de places (une requête de comptage par
  critère appliqué, plus une de page) sans servir une liste de la veille.

## 5. Les deux outils MCP, et pourquoi DEUX

Ajoutés dans `app/mcp_tools_data.py`, à côté de `screener` et
`screener_options` dont ils sont les jumeaux mondiaux — **pas** dans
`app/mcp_tools_ticker.py` : le compteur PAR MODULE du dépôt existe pour
attraper une répartition fausse derrière un total juste, et un outil de
screener rangé dans la famille ticker en serait une.

- **`screener_global`** — la présélection. Son `limit` s'arrête à **150** là
  où la route HTTP va à **250**, parce qu'une page de 250 lignes pèse jusqu'à
  **254 436** octets et que le relais refuse au-dessus de **204 800**. Les
  deux bornes diffèrent donc, et la description le dit : un agent qui lirait
  250 sur la route et recevrait un refus à 250 par l'outil n'aurait aucun
  moyen de comprendre.
- **`screener_global_options`** — le vocabulaire, et surtout les **valeurs
  MORTES**. C'est ce second outil qui justifie d'en faire deux : sans lui, un
  agent n'a aucun moyen de distinguer « cette place n'existe pas » de « cette
  place rend zéro en silence », puisque la route refuse les valeurs mortes en
  422 **en renvoyant vers `/options`** — une adresse qu'il ne peut pas
  atteindre sans outil.

**Ni l'un ni l'autre n'est un paramètre de l'outil `screener` existant.** Un
commutateur `source=` ferait lire à l'agent une description qui promet à la
fois le pays du siège et le niveau de cotation, donc aucun des deux : c'est la
règle « un outil par route » de ce module, et c'est ce que `metrics_source`
empêche côté payload. Un test vérifie que l'outil `screener` n'a gagné ni
commutateur de source ni vocabulaire Yahoo.

Les trois refus du §3 sont **dans la description**, pas seulement dans le
payload : un agent décide d'appeler sur sa seule lecture. Un test les y
épingle, lus depuis `list_tools()` et non depuis la docstring.

## 6. Ce que ce lot ne livre PAS

1. **Aucune correspondance `mic` ↔ code de place Yahoo.** Elle n'est pas
   mesurée, donc elle n'existe pas.
3. **Aucune borne monétaire**, cf. §3.
4. **Aucune conversion de devise.**
5. **Aucun recoupement de lignes entre les deux screeners.** Savoir que
   `OR.PA` chez Yahoo et une ligne de notre `universe` sont le même émetteur
   demanderait une clé d'identité qu'aucune des deux sources ne porte.
