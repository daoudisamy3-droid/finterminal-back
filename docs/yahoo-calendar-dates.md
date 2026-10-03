# Dates ex-dividende et de paiement — et le « 3e témoin » qu'on a refusé de servir

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures : `docs/phase0/yahoo-calendar-dates.md`.

Deux éléments livrés, une seule source : `yfinance.Ticker.calendar`.

| | route | outil MCP |
|---|---|---|
| Fiche › Résultats & Calendrier | `GET /api/v1/ticker/{symbol}/calendar-dates` | `ticker_calendar_dates` |
| Portefeuille › dividendes à venir | `GET /api/v1/portfolio/dividends/calendar` | `portfolio_dividends_calendar` |

Le dépôt n'utilisait `Ticker.calendar` **nulle part** avant ce chantier.

---

## 1. L'arbitrage principal : la date de résultats N'EST PAS servie comme une 3e source

**C'est une décision contre l'intention annoncée du chantier, et elle repose sur
une mesure.**

L'élément 1 était cadré comme « 3e source pour les dates de résultats », pour
aider à trancher les **34 désaccords sur 63** entre `/earnings-calendar` et
`/earnings-surprises`.

Le désaccord, remesuré, se confirme : **11 paires comparables, 6 désaccords, soit
54,5 %** contre 54,0 % pour le « 34 sur 63 ». Même ordre de grandeur, aucune
contradiction.

Mais sur ces 6 désaccords, `calendar["Earnings Date"]` se range **6 fois sur 6**
avec la route 2. Un taux de 100 % n'est pas une performance, c'est un symptôme —
d'où la mesure suivante, sur 32 titres, de `calendar["Earnings Date"]` contre
`earnings_dates` (l'attribut que `/earnings-surprises` sert déjà par sa jambe
yfinance) :

> **26 dates IDENTIQUES sur 26 comparables. ZÉRO différente.**

Ce sont **deux lectures du même fournisseur** (Yahoo) par deux points d'entrée.
Un troisième témoin qui ne contredit jamais le deuxième *est* le deuxième.

### Ce que ça interdit

Compter cette date comme un avis distinct produirait un `confirmed` sur les 4
désaccords où la route 2 répond par yfinance (MPWR, TTAN, EOG, TMDX). C'est
exactement le faux vert que `watchlist_calendar` interdit déjà, sous le nom
`same_underlying_source` :

> « Les deux routes tombent sur le MÊME fournisseur. C'est un seul appel, sous
> une seule clé de cache, lu deux fois : rien n'a été recoupé, et `confirmed`
> serait un faux vert. »

**`watchlist_calendar` n'est donc pas touché par ce chantier.** Aucune ligne de
`app/services/watchlist_calendar.py` ni de `app/services/earnings_routes.py` n'a
changé : le recoupement des dates de publication reste à deux routes, et c'est
la bonne réponse.

### Ce qu'on sert à la place

La date est servie sur la fiche — elle a une valeur d'affichage — **avec son
défaut d'indépendance écrit dans le payload** :

```json
"earnings_date_independence": {
  "provider": "yahoo",
  "shares_provider_with": "earnings_surprises:yfinance",
  "counts_as_third_source": false,
  "measured_identical": 26,
  "measured_different": 0,
  "measured_on": "2026-10-04"
}
```

Servi, pas documenté : un avertissement qui ne vit que dans `docs/` ne protège
pas un consommateur de l'API. Les chiffres sont épinglés par des tests, parce que
c'est sur eux que repose le refus.

**Ce qui reste ouvert, honnêtement :** les 2 désaccords où la route 2 répond par
**FMP** (MSFT, XOM) sont les seuls où Yahoo corrobore une source réellement
indépendante — et il va contre Finnhub dans les deux cas. `n = 2` établit une
direction, pas une fréquence. Trancher demanderait de vérifier contre l'émetteur,
ce que ce chantier n'a pas fait. Même prudence et même `n` que la Phase 0 du
panneau calendrier, qui n'a pu vérifier que deux désaccords.

### Le gain de couverture est NÉGATIF

4 titres où `earnings_dates` répond et `calendar` non (RIO, RIO.L, NESN.SW,
CSWI), contre 1 dans l'autre sens (LUMI.TA). **−3 titres sur 32.** Il n'y avait
donc même pas d'argument de couverture pour en faire une source de dates de
résultats.

---

## 2. Élément 2 : « à venir » exige un filtre, et c'est la mesure qui le dit

**Deux tiers des `Ex-Dividend Date` mesurées sont dans le PASSÉ**, et le pire cas
est `KEX` à **`1989-08-08`** — une date vieille de 37 ans, dans un champ dont le
nom ne dit rien de sa fraîcheur. La source sert la dernière date qu'elle
connaît, pas la prochaine.

Un écran « dividendes à venir » qui aurait recopié ce champ aurait donc annoncé
un dividende versé en 1989 comme à venir. **C'est le défaut que ce chantier
existe pour ne pas livrer.**

La règle : **on sert la date telle qu'elle est, avec son caractère passé ou à
venir CALCULÉ.** Chaque date sort avec `is_upcoming` (booléen) et `days_until`
(entier **signé**, négatif dans le passé) ; chaque ligne porte un `status`
(`upcoming` / `past` / `null`) ; et `upcoming_count` est servi à côté de `count`.

`upcoming_count` est la seule façon de voir qu'un portefeuille de 6 lignes n'a
**qu'un** dividende à venir. Sans lui, un lecteur compte 6 lignes et suppose 6
dividendes.

`days_until` n'est pas borné à zéro, délibérément : c'est l'écart qui rend
visible une valeur aberrante. KEX à −13 571 jours se voit ; « 0 » se serait lu
« aujourd'hui ».

**Aujourd'hui compte comme à venir**, seuil repris de
`watchlist_calendar.next_publication` : deux définitions de « à venir » sur deux
écrans de dates feraient diverger le vocabulaire du terminal.

---

## 3. La date de paiement reste `null`, et n'est JAMAIS dérivée

Mesurée **absente sur 13 titres de 21** — c'est le cas majoritaire, pas
l'exception. Les 8 présentes sont cotées aux États-Unis, sauf NESN.SW, qui est
précisément celle qui est fausse (§4). C'est en pratique un champ de cotation
américaine.

**Interdiction de la dériver**, et ce n'est pas un principe abstrait : les
décalages réellement mesurés par `dividend_reconciliation` sur ce portefeuille
vont de **+5 jours (AIXA) à +41 jours (RIO)**, soit un facteur 8. Une règle
unique du type « ex-date + N jours » produirait une date fausse de plusieurs
semaines — et **une date fausse ne se remarque pas, contrairement à une date
absente.**

Le champ reste donc `null`, avec `unavailable_reason: not_served_by_source`.

---

## 4. Un sixième piège, non annoncé : le couple peut être INCOHÉRENT

**NESN.SW** : `Ex-Dividend Date = 2026-04-20`, `Dividend Date = 2025-04-24`. **Le
paiement précède le détachement de 361 jours.** Les deux champs ne décrivent pas
le même cycle : l'un a été rafraîchi, l'autre non.

D'où `pair_consistent`, servi à côté : `true`, `false`, ou **`null` quand une des
deux dates manque** — on n'affirme rien sur un couple qu'on n'a pas. Un
consommateur qui calculerait un délai de règlement obtiendrait −361 jours sur ce
titre ; le booléen est là pour qu'il puisse le voir au lieu de le subir.

---

## 5. Deux absences, jamais confondues

| état | `status` | `unavailable_reason` | ce que ça affirme |
|---|---|---|---|
| détachement à venir | `upcoming` | `null` | une date, et elle est devant |
| détachement passé | `past` | `null` | une date, et elle est derrière |
| source a répondu, pas de dividende | `null` | `not_served_by_source` | un **FAIT** sur l'émetteur |
| source muette | `null` | `source_unavailable` | rien sur l'émetteur ; rappeler peut servir |

Même distinction que `none_detached` contre `unknown` dans
`dividend_reconciliation`, et pour la même raison : affirmer « ne verse pas de
dividende » parce qu'une source a échoué serait une donnée inventée. Les 4 titres
mesurés qui **lèvent** tombent dans la dernière ligne, jamais dans la troisième.

**Aucune ligne ne disparaît jamais du calendrier** — une ligne qu'on ne voit plus
est indiscernable d'une ligne perdue.

---

## 6. Ce chantier ne remplace PAS `dividend_reconciliation`

La ligne de partage est nette, et aucun des deux ne doit lire la source de
l'autre :

| | `dividend_reconciliation` | `dividend_calendar` (ici) |
|---|---|---|
| question | qu'ai-je **touché**, et qu'est-ce qui manque ? | qu'est-ce qui **arrive** ? |
| source | `Ticker.dividends` — détachements passés, **avec montant** | `Ticker.calendar` — prochaine date annoncée |
| date de paiement | **inférée** de la transaction `DIVIDEND` rapprochée | **lue** chez la source, ou `null` |
| sert | `/portfolio/summary` | `/portfolio/dividends/calendar` |

Le rapprochement a besoin d'un montant, que `calendar` ne donne pas ; le
calendrier a besoin d'une date future, que `dividends` ne donne pas. **Aucun
montant n'est servi par le calendrier** : la source n'en fournit aucun, et en
inventer un serait une projection de revenu.

---

## 7. Les deux lignes du même émetteur

Le portefeuille réel porte **`AIXA` et `AIXA.DE` comme deux lignes ouvertes du
même émetteur** (ISIN `DE000A0WMPJ6`), et `resolve_quote_ticker` les envoie sur
la même cotation.

Décision : **les deux lignes sont servies**, chacune sous son ticker de
portefeuille, avec `quote_symbol` à côté.

- Les fusionner masquerait une ligne du portefeuille.
- Les servir sans dire qu'elles partagent une cotation laisserait croire à deux
  dividendes — d'où `quote_symbol` dans chaque ligne, et l'avertissement dans la
  description MCP.
- **La cotation partagée n'est interrogée qu'une fois** : sans déduplication, le
  portefeuille coûterait 6 appels pour 5 symboles, et les deux lignes pourraient
  servir deux réponses différentes du même symbole si le cache expirait entre
  les deux.

Lignes **ouvertes** seulement : un dividende à venir sur une ligne vendue ne sera
pas touché.

---

## 8. Une seule source, et aucune chaîne de repli

Ni FMP ni Finnhub ne servent de date de paiement de dividende dans ce dépôt : il
n'y a rien à mettre derrière yfinance. **Pas de `try_sources` pour une source
unique** — il donnerait l'illusion d'un repli qui n'existe pas.

Conséquence assumée : quand Yahoo tombe, ces deux écrans tombent. La fiche sort
en **503** (« reviens »), le calendrier de portefeuille en **200** avec
`source_unavailable` par ligne. Les deux codes sont différents à dessein : une
fiche sans donnée n'a rien à afficher, un calendrier garde ses lignes.

### Classification d'erreur : rien n'est réécrit

Sur 4 titres mesurés (ISDW.L, VOXR.DE, VUSA.L, CSWI), `calendar` lève
`AttributeError: 'NoneType' object has no attribute 'text'` — le gestionnaire
d'erreur de yfinance qui fait `e.response.text` sans `response`. Le vrai motif
(`HTTP Error 404`) est dans `__context__`.

`YFinanceService._http_status` sait déjà remonter cette chaîne, et
`_classify_error` la traduit. **`get_calendar` ne rattrape rien** : rattraper
écraserait cette classification et transformerait une panne Yahoo (5xx) en « ce
titre n'a pas de calendrier ». Un test verrouille les deux sens (404 → 404,
503 → 503).

---

## 9. Cache : 24 h, une seule clé, aucune superposition

`CACHE_TTL["calendar_dates"] = 86400`, namespace porteur de
`YFinanceService._CALENDAR_CACHE_VERSION = "v1"`.

**Pas les 7 jours de `fundamentals`**, et le raisonnement est celui du dépôt — le
TTL se cale sur la fréquence de **changement** :

- une déclaration de dividende est un **événement** : le conseil annonce, le
  détachement tombe 2 à 6 semaines plus tard. Sous 7 jours de cache, un
  dividende déclaré lundi restait invisible jusqu'au lundi suivant, soit jusqu'à
  un sixième du préavis, sur la famille dont tout l'intérêt est l'anticipation ;
- ce champ **bascule** : un détachement passe d'« à venir » à « passé » du jour au
  lendemain, et la bascule doit être visible le jour où elle a lieu.

**`/portfolio/dividends/calendar` ne pose AUCUNE clé à lui** et relit celle de
`get_calendar`. Deux caches qui se superposent **multiplient** leurs retards (la
règle de `/quality`) : 24 h par-dessus 24 h feraient vivre une date périmée deux
jours.

Coût : un appel par symbole de **cotation** et par jour — 5 pour les 6 lignes du
portefeuille.

### Pas de cadence planifiée, et c'est délibéré

La règle maison veut qu'un jeu **reconstruit** reparte avec sa planification, son
seuil d'âge dans `/health` et un lecteur qui réveille. Elle ne s'applique pas
ici : `calendar` est **lu à la demande** et caché, il ne reconstruit aucun jeu en
base. Il n'y a ni table, ni `refresh_*`, ni fraîcheur à surveiller — donc aucun
service Railway, aucun DDL, aucune ingestion.

---

## 10. Forme de réponse

La fiche suit l'enveloppe ticker (`{source, data, symbol, family}`),
`family: "calendar_dates"`. Le calendrier de portefeuille sert un objet métier
nu, comme ses voisins portefeuille, avec `shape_version`, `as_of`, `count`,
`upcoming_count`, `statuses`, `items`, `note`.

**La forme ne dépend jamais du contenu** : les mêmes clés sortent sur les six
captures mesurées, `null` comprises, et un test le verrouille. Un consommateur
qui lirait trois clés sur un titre et cinq sur un autre réinventerait la
distinction entre « absent » et « zéro ».

Pas de normalizer vers FMP : aucune source FMP n'a jamais été mesurée sur cette
famille, et **on n'imite pas un vocabulaire qu'on n'a pas vu** — la règle posée
par `/analyst-actions`.

---

## 11. Outils MCP : 73 → 75

`ticker_calendar_dates` (ticker : 35 → 36) et `portfolio_dividends_calendar`
(data : 37 → 38), total **75** = 1 + 36 + 38, relu par
`grep -c "@server.tool()"` sur les trois modules et non de mémoire.

**Ce compteur est périmé dès qu'une autre branche merge** — un autre lot ajoute
des outils en parallèle, le conflit au merge est attendu, et il se règle par un
rebase. Ne pas recopier ce chiffre : le relire dans le code.

Quatre fichiers portent le compteur épinglé, et le quatrième ne s'est vu qu'en
faisant tourner la suite complète — exactement ce que `CLAUDE.md` annonce :
`tests/test_mcp_socle.py`, `tests/test_mcp_ticker_tools.py`,
`tests/test_mcp_data_tools.py`, `tests/test_portfolio_dca.py`.

Les descriptions des deux outils portent les avertissements que l'agent ne peut
pas inférer : le défaut d'indépendance de la date de résultats, le fait que les
dates sont souvent passées, l'absence majoritaire de la date de paiement, la
cotation partagée d'AIXA, et le renvoi vers `dividends_reconciliation` pour les
dividendes déjà touchés. Ce sont des **garanties**, pas de la documentation.

---

## 12. Zéro conseil

Ce sont des **dates annoncées par une source**, pas un revenu promis : un
dividende peut être révisé ou annulé après son annonce. Aucun montant, aucun
rendement projeté, aucune somme de dividendes à venir — le terminal mesure.
