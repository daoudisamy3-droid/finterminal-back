# Courbe des taux zone euro et Bund 10 ans — décision

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Les mesures qui la justifient vivent dans
`docs/phase0/euro-yield-curve.md` et se rejouent par
`python -m scripts.measure_euro_yield_curve`.

Feuille P2 de `docs/arborescence-sources.md`, section Macro › Courbe & taux
réels : **« Courbe des taux zone euro, Bund 10 ans »**. Aucune courbe euro
n'existait dans le terminal.

Livré : `GET /api/v1/macro/eu/curve`, un outil MCP `macro_eu_curve`
(compteur **80 → 81**, répartition 1 + 38 + 42, relue par `list_tools()`).

---

## 1. La décision de fond : la courbe euro est un MODÈLE, et le payload le dit

La dimension `PROVIDER_FM_ID` du flux `YC` de la BCE ne prend qu'une valeur, et
elle est signée : `SV_C_YM`, « Svensson model - continuous compounding - yield
error minimisation ». La BCE publie même les six paramètres du modèle
(`BETA0` à `BETA3`, `TAU1`, `TAU2`) comme séries de plein droit.

`CLAUDE.md` écrit pour `/macro/us/curve` : « Aucune interpolation (GSW/Svensson
restent écartés) : des points cotés, rien d'autre. »

**Ce module ne contredit pas cette règle, il relève d'une autre famille.** La
règle américaine dit : quand des points cotés existent, ne pas leur substituer
un ajustement. Ici **aucune courbe euro cotée n'existe** — un composite
multi-émetteurs est un ajustement par construction, et il n'y avait donc aucune
alternative à mesurer.

D'où la seule obligation qui en découle, et elle est tenue : **le modèle est
nommé dans le payload**, pas seulement en commentaire.

```json
"method": {
  "model": "Svensson (ajustement par minimisation de l'erreur de rendement)",
  "provider_model": "SV_C_YM",
  "rate_type": "zero_coupon_spot",
  "compounding": "continuous",
  "decimals": 6,
  "quoted_points": false,
  "not_directly_comparable_to": "les rendements au pair cotés servis par /macro/us/curve …"
}
```

Même règle que `fx.approximation` du bloc risque et `history_sampling` de la
macro étendue : un lecteur de l'API n'a pas à ouvrir le dépôt pour savoir sur
quoi il lit. Une courbe ajustée servie sans le dire se lirait comme une courbe
cotée — règle #172, « un nom servi est une affirmation ».

---

## 2. Les DEUX variantes de notation sont servies, et aucune n'est un défaut

Le flux porte **trois** variantes, pas deux. Écart mesuré à la même séance
(2026-10-22), toutes notations moins AAA :

| maturité | 3M | 2Y | **10Y** | **20Y** | 30Y |
|---|---:|---:|---:|---:|---:|
| écart | +15,90 pb | +28,60 pb | **+71,93 pb** | **+81,88 pb** | +79,57 pb |

Servir « la courbe des taux zone euro » sans dire de quelle notation il s'agit,
c'est se tromper de **72 pb au 10 ans**, le point que tout le monde lit. Les
deux sont donc servies côte à côte, sous `variants.aaa` et
`variants.all_ratings`, chacune avec son `label` (qui nomme son périmètre de
notation) et son code d'instrument.

**Ce que ça coûte a été mesuré avant d'être payé : rien.** Une courbe à une
séance pèse **773 octets**, donc les deux variantes plus leurs dates de
comparaison et le Bund tiennent dans ~2,5 Ko, très loin du plafond MCP de
204 800 octets. Il n'y avait aucun arbitrage de budget à rendre, donc aucune
raison d'en choisir une et d'appeler l'autre « plus tard ».

C'est la décision d'`ECB_MAIN_RATE` / `ECB_MRR` appliquée deux fois : deux
grandeurs qui portent chacune un nom légitime sont servies ensemble avec leur
libellé exact, plutôt qu'une seule sous un nom qui en promet deux. Et c'est le
contraire du cas `DXY`, où une seule série existait et où seul le libellé
mentait.

### `G_N_W` est écarté, sur trois mesures

La troisième variante (AAA à AA) ne porte que `SR_3M` et `SR_6M` — **404 sur
les neuf autres maturités**. Elle vit en plus sur son propre calendrier
(dernière séance 2026-10-23 contre 2026-10-22, 16 jours ouvrés manquants sur
deux ans contre 13) et sa fenêtre commence ailleurs. Deux points ne font pas
une courbe, et une troisième date dans un payload dont tout l'objet est d'en
porter une seule serait exactement le mélange que ce chantier interdit.
`excluded_rating_variant` le nomme dans la réponse, avec sa raison.

---

## 3. Famille `SR_`, et la convention est nommée plutôt que tue

Le flux publie trois familles de 358 séries chacune pour les mêmes maturités :
`SR_` (taux zéro-coupon au comptant), `PY_` (rendement au pair), `IF_` (forward
instantané).

**`/macro/us/curve` sert les `DGS*` de FRED, qui sont des rendements AU PAIR.**
Le comparable serait donc `PY_`. Le coût du choix inverse est mesuré et borné :

| | 3M | 10Y | 20Y |
|---|---:|---:|---:|
| `PY − SR` | −0,02 pb | **−2,81 pb** | **−6,51 pb** |

**`SR_` est retenu**, pour trois raisons dans cet ordre :

1. c'est ce que la BCE titre (`TITLE` = « AAA yield curve - 10-year spot rate »)
   et ce sur quoi ses écarts officiels `SRS_*` sont bâtis — servir `PY_` sous ce
   nom afficherait un chiffre que la source ne met pas en avant ;
2. l'écart est d'un **ordre de grandeur inférieur** à celui qui compte
   vraiment : 2,81 pb de convention contre 71,93 pb de notation au même point.
   Trancher la convention avant la notation serait arbitrer le second ordre ;
3. un écart nommé est inoffensif. `rate_type`, `compounding` et
   `not_directly_comparable_to` sont dans le payload, avec le chiffre.

**`IF_` est écarté sans hésitation** : 3,8585 contre 3,3844 au 10 ans, soit
**47 pb**, sous le même nom de maturité. C'est la classe de confusion que
`tag_used` et `price_series` nomment ailleurs dans le dépôt.

---

## 4. Une courbe est UNE séance — et le garde-fou reste même quand il est vide

Une seule `as_of` pour tout le payload, lue sur la maturité de référence
(10 ans). Une maturité sans valeur ce jour-là sort à `null` et est nommée dans
`missing_tenors`, **jamais complétée par la valeur d'un autre jour**.

**L'alignement mesuré est parfait** : 40 séances × 11 maturités, 0 trou, 0 date
présente sur une maturité et absente du 10 ans, dans les deux variantes. Le
garde-fou est donc servi **vide en pratique**, et c'est précisément sa raison
d'être : une courbe muette sur ses trous est indiscernable d'une courbe sans
trou. C'est la leçon déjà payée côté américain, où les trous sont réels.

**`as_of` est la dernière séance publiée dans LES DEUX variantes**, pas dans
l'une d'elles. Mesuré : 0 date propre à une variante sur 520 observations — les
deux sont rigoureusement synchrones. La règle existe pour le jour où elles
divergeront : prendre la date de l'une servirait l'autre vide sans le dire, et
choisir laquelle serait une préférence silencieuse. `as_of_rule` la dit dans le
payload.

### Les trous sont des fêtes TARGET, pas des pannes

13 jours ouvrés manquants sur deux ans, **aux mêmes dates dans les deux
variantes** : 25 et 26 décembre, 31 décembre, 1er janvier, Vendredi saint,
lundi de Pâques, 1er mai. Aucune interpolation, aucun report de la veille —
même contrat que les trous du short interest FINRA et des taux ECB manquants du
bloc risque. Une date demandée qui tombe un jour férié se résout à la dernière
séance antérieure.

### Aucune maturité sous 3 mois, et on n'en fabrique pas

`SR_3M` est la plus courte des 358 séries de taux au comptant. La courbe
américaine sert un 1 mois ; la courbe euro n'en a pas. Le pendant du
`10Y_3M` existe, celui du 1 mois non.

---

## 5. Les écarts sont RECALCULÉS, et la source le confirme 38 fois sur 38

La BCE publie `SRS_10Y_3M`, `SRS_10Y_2Y` et `SRS_10Y_1Y`. Doctrine du dépôt :
les écarts sont recalculés sur la courbe servie, « sinon le spread affiché
pourrait ne pas être la différence des deux taux affichés ».

Recoupement sur 38 séances, série publiée contre recalcul : **38 couples sur
38, 0 désaccord au-delà de 0,01 pb**. Au 2026-10-22 : publié 0,796822,
recalculé 0,796822.

Deux conséquences, et la seconde est décisive :

1. le recalcul **est** la série officielle : la doctrine ne coûte rien ;
2. **`SRS_*` n'existe pas en `G_N_C`** — mesuré, la requête ne rend aucune
   série. Lire les écarts publiés les rendrait disponibles sur une variante et
   absents sur l'autre, pour une raison de catalogue. **Le recalcul est le seul
   choix uniforme**, en plus d'être le seul cohérent.

Arrondi à **six décimales** et non quatre comme la courbe américaine : c'est la
précision que la source déclare (`DECIMALS` = « Six »), et c'est à cette
précision que la concordance 38/38 est exprimable.

---

## 6. Le Bund 10 ans — un second objet, un second hôte, et trois pièges

Le libellé de la feuille porte deux objets. Le flux `YC` a son `REF_AREA` figé
à `U2` et **aucune dimension d'émetteur** : le Bund vient forcément d'ailleurs.

**Ce n'est pas un doublon du composite AAA**, mesuré sur 38 séances : moyenne
**+3,71 pb**, minimum **−3,52**, maximum **+9,25**, le signe changeant en cours
de mois. Vingt fois moins que les ~70 pb qui séparent les deux variantes de
notation, mais pas zéro — le libellé est donc justifié de porter deux objets.

### Bundesbank quotidienne, et pourquoi pas la BCE mensuelle

| | **Bundesbank `BBSIS`** (retenue) | BCE `IRS.M.DE` (repli) |
|---|---|---|
| fréquence | **quotidienne** | mensuelle |
| profondeur | 1997-08-07, 7 416 obs | 1990-01 |
| fraîcheur au 24/10 | 2026-10-23 | 2026-09 (~1 mois) |
| hôte | nouveau | déjà servi |
| décimales | 2 | 3 |

La série mensuelle de la BCE ne peut pas s'asseoir sur l'`as_of` d'une courbe
quotidienne : elle aurait un mois de retard sur chaque autre point du payload,
et un point mensuel posé dans une courbe journalière est exactement le mélange
de deux dates que le §4 interdit. Elle reste le repli si le nouvel hôte pose
problème, **et serait alors servie comme ce qu'elle est** : un bloc mensuel
séparé, jamais un point de la courbe.

### Le Bund est lu à l'`as_of` de la COURBE

Mesuré : le Bund porte le 2026-10-23 quand la courbe s'arrête au 2026-10-22.
Prendre « la dernière valeur » de chaque série mettrait un Bund du vendredi à
côté d'une courbe du jeudi. Sa propre dernière date est servie à côté
(`source_last_date`), comme `fx_as_of` face à `as_of` dans le bloc risque, pour
que l'écart soit **lisible au lieu d'être déduit**. Absent à l'`as_of` :
`null` + `unavailable_reason`, jamais reporté.

Et il n'est **jamais une maturité de la courbe** : un émetteur n'entre pas dans
un agrégat. Un test le verrouille.

**Lui aussi est un ajustement de Svensson** (« Zinsstrukturkurve,
Svensson-Methode »), à **2 décimales** contre 6 côté BCE. Son bloc porte son
propre `method` : les deux ne sont pas présentés comme également précis.

### Les trois pièges du nouvel hôte, chacun verrouillé par un test

1. **`format=jsondata` fait rendre 406.** C'est un paramètre propre à la BCE.
   La première mesure de la phase 0 en avait conclu « la Bundesbank ne sert pas
   de JSON » — **c'était faux**, elle en sert avec `Accept: application/json`
   seul. Le client n'envoie donc aucun paramètre de format.
2. **La « même forme SDMX » est FAUSSE pour cet hôte.** SDMX-JSON **1.0** :
   `dataSets` et `structure` vivent sous `data`. `EcbClient._parse_history` rend
   `None` sur le payload brut et les 7 416 observations sur `payload["data"]`.
   Le pont est **un déballage** — mesuré, pas un parseur neuf — mais il devait
   être écrit, et un test vérifie que le parseur échoue bien sur le brut :
   c'est ce qui empêche qu'on réécrive « même forme » un jour par analogie.
3. **`lastNObservations` est ININTERPRÉTABLE ici.** `=5000` rend **3 472**
   observations depuis 2013 quand `startPeriod=1990-01-01` en rend **7 416**
   depuis 1997 : le paramètre **cache 3 944 observations sans rien dire**, et
   `firstNObservations=1` rend une liste vide. **On borne par dates, jamais par
   compte** — même classe de piège que `limit` + `observation_start` côté FRED,
   en pire, puisque ici c'est la profondeur qui disparaît. Le client ECB de
   courbe borne par dates lui aussi, par cohérence de méthode.

### Un limiteur propre, et un Bund muet n'emporte pas la courbe

`BUNDESBANK_LIMITER` (2 req/s, rafale 5) — jamais `SEC_LIMITER`,
`FRED_LIMITER`, `FINRA_LIMITER`, `CFTC_LIMITER`, `EIA_LIMITER` ni
`MULTPL_LIMITER`. « Un limiteur par fournisseur » n'admet pas d'exception de
commodité, et **aucune limite n'est documentée côté Bundesbank** : c'est
justement la raison d'être conservateur, la courbe n'ayant besoin que d'un
appel par séance. La BCE, elle, n'a pas de limiteur du tout (gratuite,
illimitée, sans clé) — ce n'est pas une raison pour que le nouvel hôte emprunte
celui d'un autre.

Le Bund est un objet de plus dans le payload, **pas une dépendance du
composite** : une Bundesbank en panne laisse la courbe intacte et sort
`series_unavailable`.

---

## 7. Le registre : la courbe n'entre PAS dans `EcbClient.SERIES`

C'est l'arbitrage de structure du lot, et il a été rendu avant la première
ligne de code.

`get_macro_dashboard_eu` **itère sur `SERIES`**. Y ranger les 11 maturités × 2
variantes aurait fait passer le tableau de bord zone euro de **7 à 29 appels
sortants** pour une page qui n'en affiche que sept — exactement l'écart
`SERIES` / `CORE_SERIES` que `fred.py` a dû creuser, rencontré une seconde fois.

Le registre de courbe vit donc dans `app/services/euro_curve.py`
(`CURVE_TENORS`, `RATING_VARIANTS`, `series_key`, `curve_series_keys`), et
`EcbClient.get_curve_series_history` charge une série **par sa clé SDMX
complète**, sans passer par `SERIES`. Deux tests verrouillent l'invariant :
`SERIES` porte toujours exactement 7 entrées, aucune clé `YC.` n'y figure, et
le tableau de bord fait toujours 7 appels.

### Cache

`CURVE_CACHE_VERSION = "v1"` — famille neuve, donc constante propre dès
l'écriture. La clé porte **l'identifiant SDMX complet** comme les clés par
série depuis la PR #99, donc un futur changement de série l'invalide par
construction, **plus** les deux bornes de dates.

**`_SERIES_CACHE_VERSION` n'est PAS bumpé** : aucune des sept séries existantes
ne change de contenu, et on ne bumpe pas un cache dont le contenu ne change
pas, même quand le code autour change. TTL : `CACHE_TTL["macro"]` (6 h), comme
`/macro/us/curve` — même famille, même cadence de publication quotidienne, donc
pas de clé de TTL nouvelle.

---

## 8. Ce qui n'est PAS servi

- **aucun verdict, aucune qualification de pente.** Pas d'« inversion », pas de
  « courbe inversée » : `spreads` est de l'arithmétique, et son signe se lit.
  C'est la même retenue que `/macro/cftc/positioning`, qui n'emploie jamais le
  mot « extrême » ;
- **aucune interpolation** entre maturités publiées, et aucune maturité
  fabriquée sous 3 mois ;
- **pas de bloc d'historique quotidien.** Mesuré : il mord le plafond MCP entre
  390 séances (201 309 octets, 3 491 de marge seulement) et 520 (268 360,
  refusé) — à peine un an et demi, à 46,9 octets l'observation. Le jour où il
  sera demandé, il sera borné par paramètre **et échantillonné**, façon
  `history_sampling: "weekly_last"` ;
- **pas de taux réels euro** : ils ne sont pas dans ce flux et n'ont pas été
  mesurés. La section de l'arbre les porte dans son titre (« Courbe & taux
  réels ») mais pas dans cette feuille.

---

## 9. Fichiers

| | |
|---|---|
| logique pure | `app/services/euro_curve.py` |
| assemblage (deux fournisseurs) | `app/services/euro_curve_service.py` |
| client du nouvel hôte | `app/services/bundesbank.py` |
| chargement par clé SDMX | `EcbClient.get_curve_series_history` |
| route | `GET /api/v1/macro/eu/curve` (`app/routes/macro.py`) |
| outil MCP | `macro_eu_curve` (`app/mcp_tools_data.py`) |
| mesures | `docs/phase0/euro-yield-curve.md`, `scripts/measure_euro_yield_curve.py` |
| fixtures réelles | `tests/fixtures/euro_curve/`, `scripts/extract_euro_curve_fixtures.py` |
| tests | `tests/test_euro_curve.py`, `test_euro_curve_sources.py`, `test_euro_curve_route.py` |
