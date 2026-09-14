# Le panneau calendrier de la watchlist — deux routes, et ce que leur accord établit

**Chantier** : la PR 4 du découpage watchlist, abandonnée le 2026-09-14
(`docs/watchlist-bilan.md` §2) puis rouverte le même jour sur mesure.
Périmètre fermé.
**Mesures** : `docs/phase0/watchlist-secteurs-calendrier.md` partie B, et son
annexe `docs/phase0/watchlist-calendrier-arbitrage-sources.md`, qui porte la
règle. Ce document porte les **décisions** ; les mesures vivent là-bas et ne se
réécrivent pas.

---

## 1. Ce qui a rouvert le chantier, et ce qui ne l'a pas rouvert

**Ni le coût ni la couverture n'étaient le motif réel de l'abandon.** Mesurés
en Phase 0, les deux tombent :

| | mesure | source |
|---|---|---|
| coût | **0,61 s** à froid pour 8 titres en parallèle sur la route Finnhub | partie B §B1 |
| couverture | **8/8** en union des deux routes sur la watchlist réelle | partie B §B1 |
| — `/earnings-calendar` | **11/11** titres US, **0/5** hors US : binaire, prévisible par le suffixe | partie B §B1 |
| — `/earnings-surprises` | 15/16, dont tous les hors US | partie B §B1 |

**Le motif était la CONTRADICTION.** Sur 63 paires comparables, **29 accords et
34 désaccords**. L'accord vaut 72-80 % sous 30 jours de la date et tombe à
**8,3 %** dans la bande 31-60 jours — celle où se trouvaient les quatre titres
divergents de la watchlist (annexe §3).

Les trois conditions de `docs/watchlist-bilan.md` §3, reprises :

| condition | état | pourquoi |
|---|---|---|
| 1 — coût indépendant de N | **littéralement non remplie**, protégée | toujours un appel par titre et par route ; hors chemin critique et caché, la dépense se paie à l'ouverture délibérée d'un panneau (partie B §B1) |
| 2 — couverture mesurée sur les titres suivis | **remplie**, deux fois | 8/8 en union, et le vocabulaire de raisons de la PR 2 pour ce qui manque |
| 3 — un panneau à la demande, jamais une colonne | **remplie par construction** | `GET /watchlist/calendar`, route à part ; §3 ci-dessous le vérifie en comptant |

## 2. La règle — un statut, pas une source élue

> **Le désaccord des deux routes EST le drapeau confirmé/estimé.**

Aucune des deux sources ne publie de marqueur de confirmation (partie B §B3).
Les deux routes réunies le synthétisent, sans champ nouveau ni appel
supplémentaire : les deux appels étaient déjà au périmètre chiffré.

| ce que rendent les deux routes | `status` | `dates` |
|---|---|---|
| la même date, par deux fournisseurs **distincts** | `confirmed` | une date, les deux routes |
| deux dates différentes | `estimated` | **les deux dates**, chacune avec sa route, et `spread_days` |
| une seule route a une date | `single_source` | une date, une route, et `single_source_cause` |
| aucune | `null` | `[]`, et `unavailable_reason` |

**Jamais d'arbitrage muet entre deux dates, jamais une date unique choisie en
silence.** L'item ne porte aucun champ `date` ou `next_date` de premier niveau :
il n'y a pas de place où ranger une date élue.

### La limite `n = 2`, assumée et écrite dans le code

La vérification contre l'émetteur n'a pu être faite que sur **deux** désaccords
(`NKE`, `CAG` — annexe §2). Elle établit la **direction** du désaccord, pas la
**fréquence** de l'erreur de chaque route. D'où deux conséquences :

1. **le payload ne présente jamais une route comme plus fiable que l'autre.**
   `dates` est trié par ordre chronologique, les routes d'une même date par
   ordre alphabétique, et la note du payload le dit ;
2. **`confirmed` se nomme pour ce qu'il est** — une concordance entre deux
   sources — et non une confirmation de l'émetteur. L'accord n'a été vérifié
   contre un communiqué que sur un titre (`MU`).

L'annexe (§4.2, réserve 3) propose, si un écran ne peut afficher qu'une date sur
un désaccord, de retenir la plus tardive. **Ce panneau ne l'implémente pas** :
c'est une contrainte d'écran à trancher côté front, pas une donnée à servir, et
la servir hiérarchiserait les routes.

### `confirmed` exige deux fournisseurs DISTINCTS

`/earnings-calendar` se replie sur FMP quand Finnhub est muet, et
`/earnings-surprises` interroge FMP en premier aux États-Unis. Les deux routes
peuvent donc lire **le même appel, sous la même clé de cache**. Leur accord
serait alors une tautologie : l'item sort `single_source`, cause
`same_underlying_source`. Aucune fixture réelle ne porte ce cas aujourd'hui ; le
test le construit avec le payload FMP réel de `NKE` servi sur les deux routes.

### Deux vocabulaires, jamais mélangés

| champ | décrit | valeurs |
|---|---|---|
| `unavailable_reason` | une **ABSENCE** — vocabulaire de la PR 2 | `not_published`, `source_unavailable` |
| `status` | une date **PRÉSENTE** et ce que le recoupement en dit | `confirmed`, `estimated`, `single_source` |
| `single_source_cause` | pourquoi rien n'est recoupé, et si ça peut changer | quatre valeurs, §2.1 |

`status is None` ⟺ `dates == []` ⟺ `unavailable_reason is not None`. Un test
vérifie l'équivalence sur toutes les fixtures.

- `not_published` — toutes les routes jointes ont répondu, aucune publication à
  venir. Rappeler ne changera rien avant une annonce.
- `source_unavailable` — au moins une route muette. Une nouvelle tentative peut
  servir.

### 2.1 Un titre hors US n'est PAS un échec

Finnhub gratuit ne couvre que les États-Unis, et `/earnings-calendar` le saute
**avant tout appel** sur un suffixe non US. Le panneau sait donc, avant
d'appeler, qu'une seule route répondra — et le dit :

| `single_source_cause` | ce qu'elle dit | revenir voir ? |
|---|---|---|
| `other_route_does_not_cover_listing` | titre hors US, Finnhub sauté (`skipped_sources`) | **non** — structurel, aucune confirmation n'est possible par ce panneau |
| `other_route_not_published` | l'autre route a répondu sans date à venir | après une annonce |
| `other_route_unavailable` | l'autre route est muette | **oui**, la seule qui vaille une relance |
| `same_underlying_source` | les deux routes ont lu le même fournisseur | non |

Une route structurellement absente **ne vote pas** sur `unavailable_reason` :
sans cette règle, `EUNL.DE` — un ETF, qui ne publie pas de résultats — sortirait
`source_unavailable` et appellerait une relance qui ne rendra jamais rien. Il
sort `not_published`.

### 2.2 Une date yfinance se lit dans le décalage que la source a écrit

`2026-11-09T01:00:00-05:00` (`6525.T`, Tokyo, publication à 15:00 JST) se lit
`2026-11-09`. Aucune reconversion de fuseau : elle ferait d'une publication à
20:00 à New York une publication le lendemain à Paris, et deux routes d'accord
sortiraient en désaccord. **Limite nommée** : une publication asiatique avant
13:00 locale tomberait, dans le décalage de New York, la veille. Elle ne peut
jamais fabriquer un faux `confirmed` — hors US il n'y a qu'une route — mais la
date servie peut avoir un jour d'avance. `routes.*.source_value` porte la
valeur brute pour le vérifier.

## 3. Un panneau, pas une colonne — et ça se compte

`GET /api/v1/portfolio/watchlist/calendar`, quatrième route de lecture. **Pas
une ligne de ce code ne s'exécute quand `GET /watchlist` ou
`GET /watchlist/metrics` se chargent**, et les tests le vérifient en comptant
les appels, jamais en chronométrant :

| test | ce qu'il compte |
|---|---|
| `test_the_table_calls_no_calendar_source` | `GET /watchlist` : zéro appel Finnhub, FMP `earnings`, yfinance `earnings_dates` |
| `test_the_paid_columns_call_no_calendar_source` | `GET /watchlist/metrics` : idem |
| `test_the_calendar_calls_nothing_of_the_table` | `GET /watchlist/calendar` : zéro série d'un an, zéro relevé de cotation, zéro GARCH |

**Les chaînes sont celles des routes d'origine, pas des copies.**
`app/services/earnings_routes.py` construit les sources de `/earnings-calendar`
et de `/earnings-surprises`, et les deux routes de fiche titre comme le panneau
les y prennent. Recopiées, elles dériveraient au premier changement d'ordre, et
le panneau qualifierait « confirmée » une date que la fiche titre ne sert plus.

Aucun limiteur de débit : ni Finnhub, ni FMP, ni yfinance n'en ont dans ce
dépôt (seuls SEC EDGAR et FINRA). Chaque appel passe par la méthode de SON
service, et la fan-out est bornée à `SERIES_CONCURRENCY = 8` chaînes en vol — la
même constante que les colonnes gratuites et payantes.

## 4. Le coût, mesuré

Mesuré le 2026-09-14 **en composant les deux routes de production** comme
l'endpoint le fera — deux chaînes par titre, 8 requêtes en vol —, sur des
panels tirés hors watchlist, hors portefeuille et hors panels de Phase 0 pour
que le cache Redis soit froid. Le « à chaud » rejoue le même panel aussitôt.
Deux panels indépendants par taille :

| titres | panel | **à froid** | **à chaud** |
|---:|---|---:|---:|
| 3 | `POWL`, `UFPT`, `IPAR` | **1,90 s** | 0,16 s |
| 3 | `NSSC`, `CRVL`, `ESE` | **1,57 s** | 0,24 s |
| 8 | `CSWI`, `AAON`, `HLNE`, `LANC`, `MLAB`, `WDFC`, `KWS.DE`, `6857.T` | **1,74 s** | 0,45 s |
| 8 | `FELE`, `HWKN`, `MGRC`, `SXI`, `NHC`, `ROG`, `DUE.DE`, `6146.T` | **1,81 s** | 0,46 s |

**Le froid ne croît pas de 3 à 8 titres** : sous 8 requêtes en vol, il suit
l'appel le plus lent — un `earnings_dates` yfinance à froid —, pas le nombre de
titres. Au-delà de 8 titres, les chaînes font la queue et le coût recommence à
croître ; il n'a pas été mesuré, et ne l'est pas ici par extrapolation.

**Ce que la mesure n'est pas.** Elle traverse l'API de production depuis un
poste, donc elle compte un aller-retour client → Railway par appel, que
l'endpoint ne paiera pas. L'endpoint lui-même n'est mesurable qu'une fois
déployé : **à remesurer après merge**, sur la watchlist réelle.

## 5. Un outil MCP : oui, `watchlist_calendar`

La Phase 0 (§B4) avait répondu non : « une liste de huit dates est exactement ce
qu'un agent reconstruit avec `ticker_earnings_calendar` ». **La règle d'accord
retourne ce motif.** Ce qu'il y a de précieux dans ce payload n'est plus la
date, c'est le **statut**, et un agent ne le reconstruit pas seul :

| | reconstruire avec les outils ticker | `watchlist_calendar` |
|---|---|---|
| appels | **2 × N** (`ticker_earnings_calendar` + `ticker_earnings_surprises`) | 1 |
| vocabulaires de clé de date | deux (`date`, `Earnings Date`), dont un seul sur l'outil calendrier | aucun |
| règle | à connaître : 63 paires, le repli FMP qui rend un accord tautologique, la route qui ne vote pas | appliquée |
| taille | 2 × N payloads bruts (NKE : 165 lignes FMP) | une ou deux dates par titre |

C'est l'inverse exact du graphe, refusé parce que son payload de 2 838 nombres
n'était ni court ni lisible par un agent. Une date de publication est courte,
actionnable, et le statut dit précisément ce qu'un agent risquerait d'affirmer à
tort (« la publication est le 27 »).

Compteur épinglé **45 → 46**, dans ses quatre fichiers
(`grep -rn "== 4[0-9]" tests/`) — `test_mcp_socle.py`,
`test_mcp_ticker_tools.py`, `test_mcp_data_tools.py` (et le compteur du module,
**20 → 21**), `test_portfolio_dca.py`. `test_they_are_two_and_not_one` devient
`test_they_are_three_and_never_fused` : rouvert sciemment, pas contourné.

**Après déploiement, la liste d'outils d'un client MCP est figée à sa
connexion** (`docs/mcp-watchlist.md` §6) : fermer et relancer le terminal, puis
`/mcp` doit compter 46.

## 6. TTL — la date se CONFIRME, et le passage doit se voir

| route | cache | avant | après |
|---|---|---|---|
| `/earnings-calendar` (Finnhub) | `earnings_calendar` | 1 h | 1 h, inchangé |
| `/earnings-surprises` (FMP `/stable/earnings`) | `fundamentals` → **`earnings_dates`** | 7 j | **24 h** |
| `/earnings-surprises` (yfinance `earnings_dates`) | `fundamentals` → **`earnings_dates`** | 7 j | **24 h** |

Une date de publication change rarement, mais elle se **confirme**, et un
émetteur l'annonce **14 à 30 jours** avant (annexe §1). Le passage
`estimated` → `confirmed` se lit dans l'accord des deux routes, donc son délai
d'apparition est le TTL de la plus lente. Sous 7 jours, une annonce restait
invisible jusqu'à la moitié de son propre préavis ; sous 24 h, un jour au plus.

**La clé change avec le TTL** (`earnings` → `earnings_v2`, `earnings_dates` →
`earnings_dates_v2`). Sans ce changement, les entrées déjà écrites garderaient
leurs 7 jours, et le correctif ne s'appliquerait qu'une semaine après le
déploiement — la leçon des PR #18/#19.

**Coût** : un appel par titre consulté et par jour sur `/earnings-surprises`, au
lieu d'un par semaine. Aux États-Unis FMP est essayé d'abord, sur un budget
partagé de 250 appels/jour : 8 titres suivis en consomment 8. Le même TTL
s'applique à `/ticker/{s}/earnings-surprises` et à l'onglet « Calendrier » d'une
fiche titre, qui lisent la même clé.

Le panneau ne pose **aucune clé de cache** : une troisième durée de vie
superposée serait celle qui déciderait du moment où un passage devient visible.

## 7. Ce que le front devra implémenter

1. **Un panneau chargé À LA DEMANDE**, jamais dans le chemin du tableau : un
   hook propre sur `GET /portfolio/watchlist/calendar`, déclenché à l'ouverture
   du panneau, pas au montage de l'onglet.
2. **`estimated` affiche les DEUX dates**, chacune avec le nom de sa route,
   jamais une seule. Formulation suggérée : « pas encore annoncée — entre le 27
   et le 29 octobre ». Aucune des deux ne se met en avant ; si l'écran impose un
   jour une date unique, c'est une décision d'affichage à trancher et à écrire
   côté front, pas une lecture du payload.
3. **`confirmed` ne se libelle pas « confirmée par l'émetteur »** : « les deux
   sources concordent ».
4. **`single_source`** affiche la date **et** le fait qu'elle n'est pas
   recoupée ; `other_route_does_not_cover_listing` se dit « une seule source
   couvre ce titre », jamais comme une erreur.
5. **Sans date**, `unavailable_reason` : `not_published` → « aucune
   publication annoncée » ; `source_unavailable` → « source indisponible,
   réessayer plus tard ». Jamais un « — » muet, jamais une date vide.
6. **Aucun verdict de couleur** sur les statuts : `estimated` n'est pas un
   défaut de la donnée, c'est l'état normal à plus de 30 jours d'une
   publication.
7. **`source_value`** reste un détail d'audit, repliable.

## 8. Jalon : rouvrir la mesure `n = 2` → `n = 6`

Les quatre titres divergents de la watchlist — `ARDX`, `KEX`, `MPWR`, `TMDX` —
entreront dans leur fenêtre d'annonce **entre le 27 septembre et le 14 octobre
2026** (annexe §5 : `KEX` vers le 27/09 sur un préavis de 30 jours, `MPWR` et
`TMDX` vers le 13/10, `ARDX` vers le 14/10).

**À faire dans cette fenêtre** : rejouer les deux routes sur les quatre titres
(quatre appels chacune, `GET` uniquement), relever le communiqué de chaque
émetteur, et consigner l'arbitrage en post-scriptum de l'annexe. Cela porte
`n = 2` à **`n = 6`**.

**Ce que ce jalon peut changer, et ce qu'il ne change pas.** Il peut établir
une fréquence là où il n'y a qu'une direction. Il **ne change pas la règle** :
elle est construite pour ne pas dépendre de la réponse. Si une route se
révélait juste six fois sur six, la décision de la faire apparaître comme plus
fiable se prendrait à ce moment-là, dans un document, sur six cas — pas en
anticipant sur deux.

## 9. Ce que cette PR ne fait pas

- **Aucune colonne** sur `GET /watchlist`, aucun champ nouveau sur ses lignes.
- **Aucun champ d'estimation** (`estimatedEarning`, `revenueEstimate`), aucune
  période fiscale, aucun historique de surprises : périmètre fermé à la date et
  son statut.
- **Le champ `hour`** de Finnhub (avant/après séance) : toujours non mappé.
- **La déclinaison portefeuille** : même donnée, autre écran, non planifiée.
- **Aucune écriture en production**, fixtures comprises : les dix fixtures de
  `tests/fixtures/watchlist_calendar/` viennent de `GET` sur les deux routes
  servies (`scripts/extract_watchlist_calendar_fixtures.py`).
