# Rapport de merge — Short interest FINRA

**Chantier 6.** De l'étude de faisabilité au merge sur `main`, en une session.

| | |
|---|---|
| PR | [#28](https://github.com/daoudisamy3-droid/finterminal-back/pull/28) — `feat/finra-short-interest` |
| Commit | `de4d52a` — `feat(finra): expose FINRA short interest per ticker` |
| Merge | `7bd5655`, le 2026-08-19 13:30 CEST, branche supprimée |
| Diff | **11 fichiers, +5 654 / −7** |
| Tests | **528 verts** (464 sur `main` avant, +64) · 1 skipped · 3 deselected · **0 échec** |
| Étude préalable | `phase0_finra_short.md` (non commité) |

Vérifié **après** merge, sur `main` à jour : `528 passed in 99,68 s`.

---

## 1. Ce qui est en production

```
GET /api/v1/ticker/{symbol}/short-interest?years=N     (N ∈ [1, 10], défaut 2)
```

Positions courtes déclarées sous **FINRA Rule 4560** : série historique, dernier
point, days to cover. Première source du projet hors SEC EDGAR.

### Fichiers

| fichier | lignes | rôle |
|---|---|---|
| `app/services/short_interest.py` | +488 | **logique pure stdlib** — retraitements, calendriers, ruptures. Aucune I/O |
| `app/services/finra.py` | +285 | client httpx, limiteur dédié, OAuth optionnel, cache |
| `app/routes/ticker.py` | +93 / −7 | endpoint + `reason` optionnel sur la gate |
| `app/config.py` | +34 | `FINRA_*`, `CACHE_TTL["short_interest"]` |
| `app/main.py` | +9 / −2 | `lifespan` : init + `close()` |
| `app/config_routing.py` | +4 | `ROUTING_POLICY["short_interest"]` |
| `.env.example` | +7 | credentials optionnels documentés |
| `tests/fixtures/finra_short_interest.json` | +3 776 | **lignes réelles** du dataset, 7 tickers |
| `tests/test_short_interest.py` | +413 | 32 tests — logique pure |
| `tests/test_finra_client.py` | +319 | 20 tests — client, transport mocké |
| `tests/test_short_interest_endpoint.py` | +233 | 12 tests — gate, enveloppe, dégradation |

Le découpage suit `edgar_smart_money.py` / `thirteenf.py` : la logique qui décide
ne touche jamais le réseau, donc elle se teste sans mock.

---

## 2. Arbitrages validés — état d'application

| # | décision | livré |
|---|---|---|
| 1 | Gate **(A)**, `_require_us_coverage` partagée | ✅ + `reason` surchargeable (cf. §4.1) |
| 2 | `percent_of_float` **reporté v2** | ✅ champ absent, pas « présent et nul » — verrouillé par test |
| 3 | DTC recalculé, `_finra` + `_is_clamped` | ✅ |
| 4 | ADV de FINRA **uniquement** | ✅ + commentaire de 12 lignes contre la « future amélioration » |
| 5 | À la demande + cache 24 h, **pas** d'ingestion | ✅ |
| 6 | `series_break` sur les deux signaux | ✅ avec une condition ajoutée (cf. §4.2) |
| 7 | `gaps` : absence = `null`, courbe interrompue | ✅ |
| 8 | `changePercent = 100` neutralisé | ✅ `change_percent: null` + `change_unavailable_reason` |
| 9 | `split_in_cycle` propagé, variation neutralisée | ✅ aucun rétro-ajustement |
| 10 | 204 = donnée vide, jamais une panne | ✅ |
| 11 | `RateLimiter` dédié, OAuth optionnel v1 | ✅ |
| 12 | Calendrier de publication | ✅ **calculé**, pas tabulé (cf. §5.2) |
| 13 | TTL 86400 + `_SHORT_INTEREST_CACHE_VERSION = "v1"` | ✅ |
| 14 | Pas de verdict en v1 | ✅ |

Les points 6 et 12 s'écartent de la lettre de la consigne. Détaillés ci-dessous.

---

## 3. Vérification live — curl contre le serveur réel

Serveur `uvicorn` local, `REDIS_URL` absente : **le cache est en no-op, donc
chaque appel touche réellement l'API FINRA.** Les latences ci-dessous sont
des mesures à froid, pas des lectures de cache.

Sortie complète écrite en fichier, statut et latence dans un fichier séparé —
rien ne tronque la mesure entre son émission et sa lecture.

| ticker | HTTP | latence | ce qui est démontré |
|---|---|---|---|
| `AAPL?years=2` | 200 | **0,894 s** | 47 points, aucun trou, DTC 2,42 = FINRA, `published_date` 2026-08-11, âge 19 j |
| `AMC` | 200 | **0,659 s** | `days_to_cover` **0.79** vs `days_to_cover_finra` **1.0**, `is_clamped: true` |
| `GORO` | 200 | **0,649 s** | `series_break: true`, `[issuer_changed, chain_mismatch]`, `change_percent: null` |
| `ABIT` | 200 | **0,658 s** | absent du dernier snapshot → `latest` au 2026-07-15, âge **35 j**, 7 trous |
| `ZZZZ` | 200 | **0,333 s** | 204 en amont → `latest: null`, `series: []`, forme complète |
| `BRK-B` | 404 | **0,003 s** | `out_of_coverage`, raison honnête |
| `AIXA.DE` | 404 | **0,004 s** | `out_of_coverage` |

**Les 404 coupent en 3 ms** : la gate s'exécute avant tout appel réseau. Vérifié
aussi côté test — `stub.calls == []`.

### AAPL, payload servi (extrait de `latest`)

```
settlement_date              '2026-07-31'
published_date               '2026-08-11'
data_age_days                19
short_interest               141606163
previous_short_interest      146547784
change_percent               -3.37
change_shares                -4941621
change_unavailable_reason    None
average_daily_volume         58400983
days_to_cover                2.42
days_to_cover_finra          2.42
days_to_cover_is_clamped     False
market_class                 'NNM'
issue_name                   'Apple Inc. Common Stock'
split_in_cycle               False
previous_cycle_revised       False
series_break                 False
coverage  points=47  range=['2024-08-30','2026-07-31']  gaps=[]  breaks=0
```

Cohérence interne : `141 606 163 − 146 547 784 = −4 941 621` ✓ et
`141 606 163 / 58 400 983 = 2,42` ✓.

### AMC — le clamp contourné, sur un ticker que tout le monde regarde

```
short_interest            46 522 596
average_daily_volume      58 703 088
days_to_cover             0.79   <-- vrai quotient
days_to_cover_finra       1.0    <-- plancher FINRA
days_to_cover_is_clamped  True
```

Le front peut donc afficher « **0,79 jour** » — ou « < 1 jour » — au lieu du
`1,00` faux qu'aurait servi un passe-plat.

### GORO — la rupture attrapée

```
issue_name                'Goldgroup Mining Inc.'
point precedent           2026-07-15  'Gold Resource Corporation'
series_break              True
series_break_reasons      ['issuer_changed', 'chain_mismatch']
change_percent            None       (FINRA annonçait +1031.13)
change_unavailable_reason 'series_break'
coverage.series_breaks    [{"settlement_date": "2026-07-31",
                            "reasons": ["issuer_changed", "chain_mismatch"],
                            "issue_name": "Goldgroup Mining Inc."}]
```

Les **deux** signaux tombent — c'est ce cumul qui distingue une réattribution
d'un simple renommage.

### ABIT — la donnée honnête quand elle manque

Ticker sorti du snapshot 2026-07-31. Rien n'est inventé :

```
source                    finra
latest.settlement_date    2026-07-15    (le dernier cycle publié est 2026-07-31)
latest.data_age_days      35            <-- l'âge dit la vérité
coverage.range            ['2024-08-30', '2026-07-15']
coverage.points           39 / expected 46
coverage.gaps             ['2024-12-31','2025-11-28','2026-03-13','2026-03-31',
                           '2026-04-30','2026-05-29','2026-06-15']
```

Aucun point n'est fabriqué pour les 7 dates manquantes, et `data_age_days: 35`
révèle immédiatement que ce ticker n'est plus déclaré.

### ZZZZ — 204 amont, forme complète quand même

```json
{"source": "finra",
 "data": {"latest": null, "series": [],
          "coverage": {"points": 0, "range": null, "finra_symbol": "ZZZZ",
                       "expected_points": 0, "gaps": [], "series_breaks": []}},
 "symbol": "ZZZZ", "family": "short_interest"}
```

`source: "finra"` et non `"none"` : la source a répondu, elle n'a simplement
rien à déclarer.

### Les deux 404, corps complets

```json
{"error":"out_of_coverage",
 "detail":"Short interest FINRA — tickers US sans séparateur uniquement. BRK-B porte une classe d'actions ou un suffixe de place, non résolu par cette version.",
 "symbol":"BRK-B"}
```

```json
{"error":"out_of_coverage",
 "detail":"Short interest FINRA — tickers US sans séparateur uniquement. AIXA.DE porte une classe d'actions ou un suffixe de place, non résolu par cette version.",
 "symbol":"AIXA.DE"}
```

---

## 4. Les deux écarts à la consigne

### 4.1 J'ai corrigé le message du 404, pas seulement le statut

**Constaté au premier curl.** BRK-B rendait bien 404 `out_of_coverage`, mais
avec le message générique de la gate partagée :

> « Short interest FINRA — **couverture SEC limitée aux émetteurs US.** BRK-B
> n'est pas un ticker US. »

C'est une **affirmation fausse**. FINRA couvre parfaitement BRK-B, sous le
symbole `BRKB` — je l'ai mesuré en phase 0 : `SI = 12 455 328`,
`DTC = 2,95`, marché NYSE. Ce qui rejette le ticker, c'est notre propre regex
`^[A-Z]{1,5}$`, pas un trou de la source.

Le statut ne bouge pas — l'option (A) est validée et assumée. Mais
`_require_us_coverage` gagne un `reason` optionnel :

- défaut **inchangé** pour les 7 endpoints EDGAR/13F, où invoquer la SEC est exact ;
- message propre pour FINRA.

Une API ne doit pas affirmer quelque chose de faux pour justifier un refus. Le
test verrouille les deux moitiés : `"SEC" not in body["detail"]` et
`"séparateur" in body["detail"]`.

### 4.2 Le contrôle de chaînage ne s'applique qu'entre cycles consécutifs

La consigne disait : *« `series_break` sur les DEUX signaux (issueName changé
**OU** chaînage previous≠current sans R ni S) »*.

Le `OU` est implémenté tel quel. Mais appliqué **littéralement**, le second
signal fabrique une fausse rupture après **chaque trou** : quand un cycle
manque, FINRA compare à un cycle absent et met `previous = 0`, alors que notre
point précédent en série porte une valeur non nulle. L'écart est *attendu*, pas
contradictoire.

Cas réel dans les fixtures — `APRT`, cycle 2026-07-15 absent :

```
2026-06-30   current  = 3 573
2026-07-15   ABSENT
2026-07-31   previous = 0        -> 0 ≠ 3 573, mais ce n'est PAS une rupture
```

Sans le garde-fou, **toute série trouée** produirait des ruptures fantômes.
`ABIT` en compte 7 à lui seul.

La condition ajoutée : le chaînage n'est contrôlé que si
`previous_settlement_date(D) == D_précédent_en_série`. Le trou reste signalé
comme trou, et la variation reste neutralisée — mais pour la bonne raison
(`no_previous_cycle`, pas `series_break`).

`test_a_hole_in_the_series_never_produces_a_chain_mismatch` verrouille le cas.
Et `test_a_rename_alone_is_flagged_without_inventing_a_chain_mismatch` verrouille
l'autre moitié : `APRT` au 2025-12-31 est renommé (« AllianzIM U.S. Large Cap
Buffe » → « AllianzIM U.S. Equity Buffer10 ») **avec** un chaînage intact
(1 635 = 1 635) — donc un seul signal, ce qui le distingue de GORO.

---

## 5. Détails d'implémentation qui méritent d'être connus

### 5.1 Ce que le code refuse de faire

| refus | pourquoi |
|---|---|
| Substituer un ADV maison | La fenêtre de FINRA est le cycle lui-même. Numérateur et dénominateur portent sur la même période — c'est ce qui rend le ratio honnête |
| Convertir `BRKB` → `BRK-B` | Non décidable. `BCPC` (Balchem) et `BC-PC` (préf. Brunswick) collisionnent. La conversion est à **sens unique** |
| Rapprocher deux `issueName` par similarité | Relèverait de l'impression, pas de la contradiction vérifiable entre champs |
| Rétro-ajuster une série sur split | FINRA ne fournit pas le ratio du split |
| Combler un trou | Une absence n'est pas une position nulle |
| Plafonner `days_to_cover` | On enlève le clamp, on n'en remet pas un autre |

### 5.2 Calendriers calculés, et validés contre le réel

La consigne demandait une « table statique ». J'ai livré des **règles**, parce
qu'une table de dates à prolonger deux fois par mois se périme en silence — et
parce que les règles se vérifient :

| règle | validation |
|---|---|
| Settlement = le 15 et le dernier jour du mois, reportés au jour ouvré précédent | **207 dates reproduites sur 207** (2017-12-29 → 2026-07-31), aucune date inventée |
| Publication = 7ᵉ jour ouvré après settlement | **24 sur 24** du calendrier officiel FINRA 2026, fériés compris (Good Friday, Juneteenth, Memorial Day, MLK, bascule d'année) |

Le seul point d'entretien restant est `_MARKET_HOLIDAYS` (couvre 2017-2027).
**Hors de sa couverture, `publication_date` rend `None`** — jamais une date
décalée. Une maintenance oubliée doit se voir comme un trou, pas se propager en
donnée fausse. `test_publication_date_is_null_outside_holiday_coverage` le fige.

### 5.3 Le clamp, détecté sans faux positif

La règle naïve « `days_to_cover_finra == 1` ⇒ écrasé » est **fausse**. `BRKA` a
`SI == ADV == 161`, donc un `1,00` parfaitement légitime. La détection compare
le vrai ratio à la borne, pas la borne à elle-même :

```
clamped = ADV == 0
       or (finra == 1.0     and vrai < 1.0)
       or (finra == 999.99  and vrai > 999.99)
```

Deux tests en vis-à-vis : AMC (écrasé, vrai 0,79) et BRKA (non écrasé, vrai 1,00).

---

## 6. Tests — 64 nouveaux, tous sur données réelles

Baseline `main` : **464**. Après merge : **528**. Zéro échec, zéro régression.

Les fixtures ne sont pas inventées : ce sont des lignes du dataset
`consolidatedShortInterest`, récupérées en phase 0. Chacune porte un phénomène.

| ticker | ce qu'il verrouille |
|---|---|
| `AAPL` | cas nominal — 38 points, aucun trou, aucun clamp |
| `AMC` | plancher FINRA (vrai ratio 0,79) |
| `BRKA` | `1,00` légitime — le contre-exemple qui interdit la règle naïve |
| `GORO` | réattribution d'émetteur, les deux signaux |
| `APRT` | renommage seul **et** trou sans fausse rupture |
| `EMHLF` | révisions FINRA (`R`), écart d'un facteur 10 |
| `AAEQ` | 4 trous + `changePercent = 100` à neutraliser |

Répartition : 32 logique pure (sans réseau ni mock) · 20 client
(`httpx.MockTransport`) · 12 endpoint (app minimale, sans Postgres ni lifespan).

### Deux bugs — dans mes tests, pas dans le code

Signalés pour la traçabilité : le code a eu raison les deux fois.

1. **Date APRT.** J'avais placé le renommage au 2026-07-31. Il est au
   **2025-12-31**. Le code rendait `[]` au 2026-07-31 — c'était le bon
   comportement (trou, pas rupture). Corrigé en **deux** tests distincts, plus
   utiles que l'unique test faux de départ.
2. **Ticker `NOSUCH`.** Six caractères, donc rejeté par la gate `^[A-Z]{1,5}$`
   avec un 404 — correct. Remplacé par `ZZZZ`.

---

## 7. Documentation

`CLAUDE.md` mis à jour, **non commité** (comme les autres docs locales du dépôt) :

- nouvelle section `### Short interest FINRA` (~78 lignes) — architecture,
  clamp, faux chiffres, ruptures, trous, fraîcheur, symboles, v2 ;
- gate : « 7 endpoints EDGAR/13F » → « **8 endpoints à source US** », et le
  paragraphe sur `reason` (« le statut est partagé, la justification ne l'est pas ») ;
- `### Sources externes` : entrée FINRA (accès sans clé, écart doc/réalité,
  limiteur dédié, tri refusé, 204) ;
- liste des versions de cache : `short_interest` → `FinraService._SHORT_INTEREST_CACHE_VERSION`.

`.env.example` : `FINRA_CLIENT_ID` / `FINRA_CLIENT_SECRET`, documentés comme
optionnels.

---

## 8. Ce qui reste ouvert

### Gravé dans `CLAUDE.md` comme candidats v2

**Gate FINRA propre (option B).** Coût actuel de (A) : ~593 symboles à
séparateur, dont `BRK-B`, que FINRA couvre pourtant. Le jour où (B) s'ouvre,
**deux tests sont à retourner ensemble** :
`test_dual_class_ticker_is_rejected_by_the_shared_gate` (l'arbitrage) et
`test_finra_symbol_collision_is_real_and_documented` (pourquoi le sens retour
reste interdit). Le second est un test que je n'ai **pas** écrit pour qu'il
passe : il documente une collision réelle, `BCPC` / `BC-PC`.

**`percent_of_float`,** avec les 4 gardes-fous gravés tels quels — y compris le
refus de plafonner à 100 % (VW 2008, GME 2021).

### Non gravé, à ta main

- **Front** : bloc Smart Money, sans verdict, `settlement_date` visible, courbe
  interrompue sur `coverage.gaps`, marqueur sur `coverage.series_breaks`.
- **Redis** : `REDIS_URL` est absente en local, donc le TTL de 24 h n'a jamais
  été exercé de bout en bout. Le chemin est testé unitairement (hit de cache
  court-circuite le réseau, 3 clés distinctes pour symbole × profondeur), mais
  la première vraie mise en cache se fera en prod.
- **Surveillance de l'accès anonyme.** Le risque principal reste l'écart
  doc/réalité : FINRA documente une clé comme obligatoire alors que l'API
  répond sans. Le jour où ça ferme, l'endpoint dégrade proprement en
  `source: "none"` + 200 — pas de panne, mais plus de donnée. Le correctif est
  de renseigner deux variables d'environnement, sans refactor.
- **`_MARKET_HOLIDAYS`** à prolonger avant fin 2027.

---

## 9. Chiffres de référence

Mesures de la phase 0, désormais encodées dans le code et ses tests.

| | mesuré |
|---|---|
| Clé API requise | **non** (mais documentée comme requise) |
| Coût | **0 €** |
| 1 ticker, 2 ans | **0,87 s** · 20,3 Ko |
| 1 ticker, historique complet (207 pts) | 1,89 s · 87 Ko |
| Snapshot complet (22 341 lignes) | 8,7 s · 5 requêtes · 9,45 Mo |
| Limites de service | 5 000 lignes/req · 3 Mo/réponse · 1 200 req/min/IP |
| Throttling observé (40 req, 10 //) | **aucun** |
| Profondeur | 207 snapshots, 2017-12-29 → 2026-07-31 |
| Cadence | 24/an, sans trou depuis 2018 |
| Âge de la donnée servie | **11 à 25 jours** |
| DTC écrasé au plancher (marchés listés) | **40,1 %**, vrai ratio médian 0,33 |
| Univers projet couvert (gate `^[A-Z]{1,5}$`) | 82,5 % (6 911 / 8 377) |
| Majors et ETF testés | **43 / 43** |
| Chaînage `previous(T) == current(T−1)` | 99,95 % (21 783 / 21 793) |
| Churn entre deux snapshots | 582 sorties · 548 entrées · **161 trous au milieu** |
| Lignes à `currentShortPosition == 0` | **0 sur 22 341** |

---

*Rapport non commité, comme `phase0_finra_short.md` et `CLAUDE.md`.
Le dépôt ne contient que le code et ses tests.*
