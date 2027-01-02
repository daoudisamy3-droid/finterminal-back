# Prix mensuels des matières premières (Banque mondiale) — décision

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Mesures : `docs/phase0/parallele-pink-sheet.md`.

Chantier **Parallèle, lot P14**, livré le 11/12/2026. Trois routes, trois
outils MCP, **71 séries mensuelles depuis 1960M01** — la plus longue
profondeur gratuite mesurée pour les matières premières, là où le dépôt ne
servait que le contrat à terme le plus proche par FRED.

## 1. L'URL N'EST PAS UNE CONSTANTE DE CONFIGURATION

C'est la décision centrale, et elle contredit le réflexe naturel.

Mesuré le 11/12/2026 : **trois identifiants de document répondent HTTP 200**
avec un classeur valide, le bon type MIME, 89 colonnes et une profondeur
depuis 1960M01. Deux s'arrêtent à **2024M12** et **2025M12**, soit 24 et
12 mois avant le jour de la mesure. **Rien dans la réponse ne les distingue du
courant.**

Le relevé initial du chantier (`docs/parallele/P14.md`) avait enregistré
« 778 415 octets, HTTP 200, 798 lignes depuis 1960M01 » : exact sur tout ce
qu'il annonçait, et **périmé d'un an**. C'est la règle du dépôt « vérifier ce
qui est SERVI, jamais ce qui a été écrit » sur un cas neuf — ici le 200 ne
mentait pas sur le fichier, **il mentait sur son actualité**.

Donc `app/config.py` ne porte que la **page** d'atterrissage, et
`WorldBankClient._discover_url` y lit le lien courant à chaque lecture froide.
Le motif exige le **nom de fichier** (`CMO-Historical-Data-Monthly.xlsx`), pas
seulement le domaine : la page porte aussi le classeur annuel.

**Aucune URL de repli en dur**, et c'est un test qui l'interdit. Une page qui
change de forme sort en `url_not_discovered` — une panne nommée. Retomber sur
une URL figée servirait des prix d'il y a un an sans que rien ne le dise, ce
qui est précisément le défaut que ce lot corrige.

Coût : **une requête de plus** (56 Ko) par lecture froide, et `source_url` est
servi dans le payload — sans quoi rien ne permettrait de savoir lequel des
trois classeurs a répondu.

## 2. La fraîcheur est servie sous TROIS formes indépendantes

| forme | valeur mesurée | d'où elle vient |
| --- | --- | --- |
| `updated_on` | `December 02, 2026` | **ligne 4 du classeur** |
| `last_modified` | `Wed, 02 Dec 2026 20:08:47 GMT` | en-tête HTTP |
| `coverage.last_period` | `2026M11` | **la donnée elle-même** |

Une seule aurait suffi à se tromper : le `Last-Modified` d'un CDN ne dit rien
du contenu, et le millésime de janvier 2026 en est la preuve.

## 3. AUCUNE INGESTION — la source révise le passé

Même arbitrage qu'au lot P7, et pour une raison mesurée dans le classeur
lui-même. Sa première feuille, `Mismatch Details`, **livre le diff entre deux
millésimes : 152 cellules modifiées, dont 142 VIDÉES**, sur des périodes allant
de 2020M09 à 2026M07. `Barley` et `Sorghum` y perdent **71 cellules chacune**,
soit six ans de données retirées.

Une table ingérée ne serait pas seulement en retard : elle porterait des
valeurs **que la source a depuis retirées**. Lecture à la demande, cache 24 h.

**Et la liste des feuilles change entre millésimes** : la première s'appelait
`AFOSHEET` en janvier 2026 et `Mismatch Details` en décembre. Les feuilles sont
donc lues **par nom**, jamais par position — et `Mismatch Details` a la même
allure tabulaire que des prix, donc une lecture par position aurait servi un
diff pour une série.

## 4. Trois marqueurs d'absence, quatre vrais zéros

| cellule | occurrences | traitement |
| --- | ---: | --- |
| `…` (U+2026) | 6 338 | `null`, compté dans `cells_absent` |
| `...` (ASCII) | 84 | `null`, compté dans `cells_absent` |
| `#VALUE!` | 4 | `null`, **compté à part** dans `cells_formula_error` |
| exactement `0` | **4** | **conservé** |

Le relevé du chantier disait « marquées par un symbole », au singulier. Il y en
a trois, et le troisième n'est pas de la même nature : `#VALUE!` est un
classeur cassé à cet endroit, non une absence que la source assume. D'où deux
compteurs **disjoints** — une montée en nombre de `#VALUE!` est une panne de la
source, pas une donnée manquante. Même séparation que `unit_mismatched` et
`currency_mismatched` sur les faits XBRL.

Et la réciproque de `null ≠ 0` tient : quatre cellules valent zéro, ce sont des
mesures, elles sont conservées.

Un invariant le verrouille : `nombres + absences + erreurs = 71 × 803`. Rien ne
disparaît en silence.

## 5. Neuf unités, dont DEUX qui ne sont pas des prix en dollars

34 `($/mt)`, 20 `($/kg)`, 4 `($/bbl)`, 4 `($/cubic meter)`, 3 `($/mmbtu)`,
3 `($/troy oz)`, 1 `($/dmtu)`, et les deux pièges : **`(2010=100)` est un
INDICE** (`natural_gas_index`) et **`(cents/sheet)` est en CENTS**
(`plywood`), donc à un facteur 100 de ses voisines.

`unit_is_price_in_usd` le dit par série. Les mélanger dans un même graphique
est l'erreur déjà payée sur la liquidité nette, où une moyenne de semaine
côtoyait des niveaux du mercredi — 216 Md$ d'écart au pire.

## 6. LE RACCORD AVEC FRED NE TIENT PAS, et c'est un refus mesuré

La spécification S18 demandait que « l'écart sur la période commune soit mesuré
et affiché » avant tout affichage continu. Mesuré contre la moyenne mensuelle
des cotations quotidiennes que le dépôt sert déjà :

| | WTI vs `DCOILWTICO` | Brent vs `DCOILBRENTEU` |
| --- | ---: | ---: |
| mois communs | 479 | 475 |
| écart absolu médian | 0,209 % | 0,437 % |
| p95 | 1,477 % | 2,128 % |
| **maximum** | **7,095 %** | **26,779 %** |
| mois sous 0,5 % | **74,3 %** | **56,4 %** |

Les pires mois ne sont pas tous anciens : Brent **2020M04** à **+26,78 %**
(23,30 contre 18,38) et WTI **2026M10** à **−4,28 %** (97,70 contre 102,07).

**Ce ne sont pas deux résolutions d'une même série, ce sont deux séries.** La
Banque mondiale construit ses propres évaluations de prix ; elle ne moyenne pas
les cotations de FRED. Les épisser fabriquerait une marche de 4 à 27 % à la
jointure, sur les deux séries les plus regardées, et le mois le plus faux
(avril 2020) est précisément celui qu'on va chercher.

Les séries sont donc servies **sous leur propre nom, source nommée, jamais
raccordées**. Même arbitrage que `WTREGEN` laissé hors du calcul de liquidité
nette et que `Ticker.calendar` qui ne compte pas comme troisième avis : la
série reste servie, à côté, pas dedans.

## 7. Les notes de définition sont servies EN BLOC, jamais par série

Une « série de 66 ans » est souvent une **chaîne de produits différents**, et
le classeur le documente : **107 notes, dont 45 étoilées, 31 chaînant au moins
deux définitions, 15 avec une définition nouvelle depuis 2024, 3 portant un
prix à terme**.

Le cas le plus net : **`Coal (Australia)` est un prix À TERME depuis février
2022 et était un prix COMPTANT de 2015 à janvier 2022**, dans la même colonne,
sous le même nom. `Palm oil (Malaysia)` a changé quatre fois d'incoterm et de
qualité depuis janvier 2021.

**Mais les deux feuilles ne partagent aucune clé.** `Monthly Prices` dit
`Coal, Australian`, `Description` dit `Coal (Australia)` ; `Natural gas,
Europe` contre `Natural Gas (Europe)`. Mesuré avec un rapprochement déjà
généreux (racines de cinq lettres, casse et ponctuation ignorées) :
**13 séries appariées sur 71, soit 18,3 %**, 58 orphelines, 94 notes jamais
appariées.

**Donc aucune note n'est rattachée à une série.** Rattacher à 18 % de réussite
voudrait dire se tromper quatre fois sur cinq, et l'erreur ne serait pas une
absence : elle servirait **la définition du charbon sous le gaz naturel** —
pire qu'un trou, parce qu'un lecteur ne la contrôle pas.

C'est la doctrine d'`issuer_changed` sur le short interest FINRA, mot pour
mot : « rapprocher deux noms tronqués relèverait de l'impression, pas de la
contradiction vérifiable entre champs ». On nomme le signal, l'appelant décide.
`definitions_joined_to_series` vaut `false` dans les deux payloads qui
pourraient laisser croire le contraire.

**Et les notes ne sont pas les séries** : 107 pour 71, parce que la feuille
porte aussi des en-têtes de section, des renvois et des produits qui ne sont
pas des colonnes de prix (`Coal (Colombia)`). Une première rédaction du
document de mesures écrivait « 45 séries sur 71 » là où il s'agit de 45 notes
sur 107 — l'erreur de dénominateur que `CLAUDE.md` nomme déjà.

## 8. L'appelant est borné, parce que tout servir est impossible

| | mesure |
| --- | ---: |
| **les 71 séries complètes** | **1 916 404 o = 958 % du plafond** |
| une série complète (803 points) | 30 336 o |
| le catalogue, sans aucun point | < 12 000 o |
| les 71 séries sur 12 mois | 33 799 o |

D'où **trois routes** et non une :

| route | rôle |
| --- | --- |
| `/macro/commodities/pink-sheet` | catalogue : clés, unités, profondeur, **zéro point** |
| `/macro/commodities/pink-sheet/definitions` | les 107 notes, en bloc |
| `/macro/commodities/pink-sheet/series?keys=…` | les points, **8 séries au plus** |

Au-delà de huit séries : **422 avant tout appel**, avec le chiffre dans le
message. C'est le levier du dépôt — **borner l'appelant, jamais desserrer le
budget** — déjà employé par `macro_us_extended` (1 à 3 groupes).

`months` borne la profondeur (défaut 120) et s'applique **après le cache** :
le classeur est parsé une fois, la coupe se fait à la sortie, donc changer la
fenêtre ne recharge rien. Même règle que `years` sur `/fundamentals/long`.

**Une clé inconnue est NOMMÉE** dans `unknown_keys` au lieu de faire échouer
l'appel : demander huit séries dont une est mal orthographiée doit servir les
sept autres.

**R168 : la borne porte aussi sur les POINTS.** Huit clés à 1 200 mois
passaient sans refus et pesaient **313 820 octets servis, 157 % du plafond**
(mesuré au format compact sur huit prix complets). Un point servi pèse environ
54 octets (803 points du Brent : 43 251 o). D'où `MAX_POINTS_PER_CALL = 3300`,
compté sur ce qui SERAIT servi : quatre séries complètes font 176 270 o et
passent, cinq feraient 220 179 o et sortent en 422 nommé. Huit séries à la
fenêtre par défaut (960 points) passent toujours ; l'écran ne demande qu'une
clé à la fois.

## 8 bis. Les 16 indices et leurs pondérations (R168)

Mesurés par R165 (`docs/phase0/p22-pink-indices.md`). La feuille
`Monthly Indices` est lue **par son nom** et rangée dans un registre à part
(`indices`), pour que les 71 prix, leur catalogue et l'écran ne bougent pas.
Clés `index_` + la clé dérivée du libellé ; aucune ne double une clé de prix.
Elles se demandent sur la même route `series`.

- **La base est lue dans la feuille** (`base_text`, « …nominal US dollars,
  2010=100… ») et l'unité `(2010=100)` en est tirée ; sans la phrase, l'unité
  resterait vide plutôt que supposée.
- **La hiérarchie est celle de la grille** : le rang est la ligne d'en-tête où
  le nom est posé (quatre lignes), le parent est la colonne précédente la plus
  proche un rang plus haut. `Energy`, `Non-energy` et `Precious Metals` sont au
  rang 0 comme `Total Index`, donc **sans parent** : on ne les range pas sous
  le total par connaissance du domaine.
- Une colonne portant deux noms, ou une clé en double, est **écartée et
  comptée** (`columns_ambiguous`), jamais départagée.
- **Les pondérations** (`Index Weights`) sont servies en bloc par la route des
  définitions (`index_weights`), avec la date que la feuille se donne
  (« May 2, 2023 »), leurs trois colonnes de parts en pourcent et leurs notes
  (Laspeyres, 2002-04). Leurs libellés ne sont pas ceux des indices : aucun
  rattachement.
- Un classeur sans ces feuilles sert les prix comme avant, avec
  `unavailable_reason: sheet_missing` sur les deux blocs.

## 9. Budget de débit propre

`WORLDBANK_LIMITER` — **2 req/s, rafale 4**, dans
`app/services/worldbank.py`. Jamais `SEC_LIMITER`, `FRED_LIMITER`,
`FINRA_LIMITER`, `CFTC_LIMITER`, `EIA_LIMITER`, `MULTPL_LIMITER`,
`CBOE_LIMITER` ni `BUNDESBANK_LIMITER`. `thedocs.worldbank.org` ne publie
aucun plafond : même raisonnement que `MULTPL_LIMITER` et
`BUNDESBANK_LIMITER` — une sanction inconnue se traite comme une sanction
sévère. Deux requêtes par lecture froide, et le résultat est caché.

## 10. TTL 24 h, et le raisonnement n'est pas celui de la publication

Le classeur est publié **une fois par mois**, donc « un mois » semble le TTL
naturel. Il est de **24 h**, parce que le TTL se cale sur la fréquence de
**changement** et non de publication : la source **révise le passé** (§3), et
une révision peut tomber n'importe quel jour. Un TTL mensuel servirait la
version d'avant la révision pendant des semaines. Même raisonnement que les
7 jours de `governance` sur un document annuel.

Coût : une lecture par jour — deux requêtes et 0,27 s de parse.

## 11. Aucun verdict

Un prix de matière première n'est ni un signal ni une prévision. Aucun champ de
verdict dans le payload, et le test porte sur la **structure** et non sur des
sous-chaînes — leçon payée deux fois au lot P19, où « achat » était attrapé
dans « parité de pouvoir d'achat ».

## Ce qui n'est pas servi

- ~~`Monthly Indices` et `Index Weights`~~ : servies depuis R168 (§8 bis).
- **Le classeur ANNUEL**, découvert par la même page : la profondeur mensuelle
  le contient.
- **ETF sectoriels SPDR** et **portefeuilles de Kenneth French** : profondeur
  non mesurée, restent au relevé du chantier.
- **Trois séries sont arrêtées** et servies telles quelles, avec leur dernière
  période : `Barley` (2020M08), `Sorghum`, `Shrimps, Mexican` (2023M10) —
  contre **67 séries sur 71 à jour au 2026M11**. `last_period` par série est
  dans le catalogue : l'appelant voit l'arrêt, on ne le masque pas et on ne
  retire pas la série.
