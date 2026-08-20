# Phase 0 — Short interest FINRA

**Chantier 6.** Étude de faisabilité, lecture seule. Aucun code écrit, aucune
branche, aucune table créée. Toutes les mesures ci-dessous sont réelles :
le réseau du conteneur atteint `api.finra.org`, `cdn.finra.org` et
`www.finra.org` sans restriction — rien n'est « décrit d'après la doc » sauf
mention explicite.

Mesures du **2026-08-19**. Snapshot FINRA le plus récent alors publié :
**settlement 2026-07-31** (paru le 2026-08-11).

---

## Verdict

**FAISABLE — et nettement plus simple que prévu.**

Trois surprises structurantes, dans l'ordre d'importance :

1. **L'API FINRA répond sans aucune clé**, et le dataset
   `consolidatedShortInterest` porte déjà `daysToCoverQuantity` et
   `averageDailyVolumeQuantity`. Il n'y a rien à calculer côté volume.
2. **L'ingestion Postgres type 13F n'est pas justifiée ici.** Un seul appel
   HTTP rend **l'historique complet d'un ticker** (207 points, 2017→2026) en
   **1,89 s**, ou 2 ans en **0,87 s / 20 Ko**. Le pattern 13F existe parce que
   la SEC n'a **aucune** API centrée titre ; FINRA en a une. La prémisse qui
   forçait l'ingestion ne tient pas. → **à la demande + cache Redis.**
3. **`daysToCoverQuantity` est un `clamp(SI/ADV, 1.0, 999.99)`**, pas un
   quotient. **40,1 %** des lignes de marchés listés sont écrasées au plancher
   de 1, alors que leur vrai ratio médian est **0,33**. Servir la valeur FINRA
   telle quelle, c'est afficher « 1 jour » pour AMC dont la vraie valeur est
   0,79. Il faut recalculer — avec l'ADV de FINRA, jamais un autre.

Les réserves portent sur la **périphérie**, pas sur la source : le mapping de
symboles (1 collision mesurée), le `% du flottant` (non fourni par FINRA, et
la source de substitution est piégée), et un cas de **réattribution de ticker
entre deux émetteurs** observé sur le dernier cycle.

---

## 1. Mécanisme d'accès — mesuré, pas supposé

### 1.1 L'API répond sans clé

```
POST https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest
Content-Type: application/json
```

Aucun header `Authorization`. Aucun cookie. **HTTP 200.**

| test | résultat |
|---|---|
| `GET` nu, sans header | 200, CSV |
| `POST` + `Accept: application/json` | 200, JSON |
| 40 requêtes, 10 en parallèle | **40 × 200**, 4,1 s au total, 0 × 429, aucun `Retry-After` |
| Latence médiane sous charge | 0,88 s (max 1,34 s) |

### 1.2 …mais la documentation dit le contraire, et c'est le vrai risque

`developer.finra.org/docs` affirme : *« An API Credential is required to make
API requests on the FINRA API platform »*, avec OAuth 2.0, et **pas de palier
anonyme documenté**.

**Écart doc / réalité mesurée.** Les datasets du groupe `otcMarket` sont servis
en clair aujourd'hui ; rien ne garantit que ça dure. C'est le seul risque
sérieux de l'étude.

Mitigation, alignée sur la doctrine de dégradation gracieuse du projet :
écrire le client avec un porteur de token **optionnel** dès le départ
(`FINRA_CLIENT_ID` / `FINRA_CLIENT_SECRET` absents ⇒ appel anonyme, présents ⇒
flux OAuth). L'ajout d'une clé ne doit pas être un refactor. Le credential
« Public / Individual » est **gratuit** et auto-enregistrable (FINRA Gateway →
API Console) — à obtenir en amont, pas dans l'urgence.

### 1.3 Limites de service, lues dans les headers de réponse

```
record-max-limit: 5000
response-payload-max-size: 3mb
```

Confirmé par la doc : **1 200 req/min par IP** en synchrone, 5 000
enregistrements par requête (défaut 1 000). Ces bornes sont **identiques
authentifié ou non** — la clé n'achète pas de quota, elle n'ouvre que des
datasets non publics.

1 200 req/min est très large, mais la doctrine du projet
(`SEC_LIMITER`, `app/services/rate_limiter.py`) veut qu'aucune source externe
ne soit appelée hors budget. Un `RateLimiter` dédié, distinct de `SEC_LIMITER`
— autre régulateur, autre politique — est le bon geste, même si le plafond ne
sera jamais approché avec un cache.

### 1.4 Les fichiers plats : deux choses différentes, souvent confondues

| | short interest (ce qu'on veut) | short sale volume (autre chose) |
|---|---|---|
| Nature | **stock** : positions courtes ouvertes | **flux** : volume vendu à découvert dans la journée |
| Source testée | API `consolidatedShortInterest` | `cdn.finra.org/equity/regsho/daily/CNMSshvol{YYYYMMDD}.txt` |
| Auth | aucune (200) | aucune (200) |
| Cadence | bimensuelle | quotidienne, `Last-Modified` **le soir même** (21:18 GMT) |
| Taille | 9,45 Mo JSON / snapshot | **541 Ko**, 12 260 lignes |

Le fichier quotidien CNMS existe et fonctionne :

```
Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market
20260818|AAPL|6144002.868859|40278|18663568.100303|B,Q,N
```

**Piège à documenter si on l'ajoute un jour** : son `TotalVolume` (18,7 M sur
AAPL) n'est **pas** le volume consolidé (~58 M). Il ne couvre que les
installations FINRA — hors-bourse, TRF, dark pools, soit ~32 % du marché. Le
ratio `ShortVolume/TotalVolume` n'est donc **pas** « le pourcentage du marché
vendu à découvert », et c'est l'erreur d'interprétation la plus répandue sur
cette donnée. Hors périmètre de ce chantier ; bon candidat v2 avec un libellé
explicite.

**Fichiers plats de short interest sur le CDN : introuvables en accès direct.**
Toutes les URL testées (`/equity/shortinterest/…`, `/equity/otcshortinterest/…`)
rendent **403**. Le téléchargement passe par l'UI `otce.finra.org`, avec
session. → **L'API est la seule voie propre. Elle suffit.**

### 1.5 Le bon dataset, et les deux faux amis

Trois datasets répondent sur le groupe `otcMarket` :

| dataset | verdict |
|---|---|
| **`consolidatedShortInterest`** | **le bon.** Tous marchés, 22 341 lignes/snapshot |
| `equityShortInterest` | **HTTP 204** sur AAPL *et* sur le snapshot 2026-07-31 complet. OTC seul, et vide sur les dates récentes. À ignorer |
| `thresholdList` | Reg SHO threshold securities — autre sujet |

Attention : la métadonnée de `consolidatedShortInterest` décrit un périmètre
**OTC** et *« one rolling year »*. **Les deux affirmations sont fausses** ;
mesuré : tous les marchés, et 8,6 ans d'historique. La page publique FINRA
annonce de son côté « 5 ans ». Ne pas se fier à ces trois chiffres — j'ai
mesuré le vrai.

---

## 2. La donnée

### 2.1 Champs réellement fournis

14 champs. Ce qui compte :

| champ | type | ce que c'est |
|---|---|---|
| `settlementDate` | date | date de position (clé de partition) |
| `symbolCode` | str | ticker, **sans séparateur** — `BRKB`, pas `BRK.B` |
| `issueName` | str | nom de l'émetteur — **à surveiller, cf. §4.4** |
| `currentShortPositionQuantity` | int | **short interest en actions** |
| `previousShortPositionQuantity` | int | SI du cycle précédent |
| `averageDailyVolumeQuantity` | int | **ADV fourni** |
| `daysToCoverQuantity` | float | **DTC fourni — mais borné, cf. §4.1** |
| `changePercent` | float | variation % vs cycle précédent |
| `changePreviousNumber` | int | variation en actions |
| `marketClassCode` | str | `NYSE`, `NNM`, `SC`, `ARCA`, `BZX`, `AMEX`, `OTC` |
| `stockSplitFlag` | str/null | `'S'` si split dans le cycle (56 lignes) |
| `revisionFlag` | str/null | `'R'` si le cycle précédent a été révisé (9 lignes) |

**Absent : le `% du flottant`.** Aucun champ de flottant ni d'actions en
circulation. C'est le seul chiffre à produire nous-mêmes, et c'est le plus
piégeux — §4.3.

### 2.2 Cadence et fraîcheur — chiffrées

**Exactement 24 snapshots par an depuis 2018.** Aucun trou.

| année | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| snapshots | 24 | 24 | 24 | 24 | 24 | 24 | 24 | 24 | 14 |

Règle de publication (FINRA Rule 4560) : dépôt dû à **J+2 ouvrés** après la
date de settlement, diffusion au **7ᵉ~8ᵉ jour ouvré**. Extrait du calendrier
officiel 2026 :

| settlement | dû | **publié** | délai |
|---|---|---|---|
| 2026-07-15 | 07-17 | 07-24 | 9 j |
| **2026-07-31** | 08-04 | **08-11** | **11 j** |
| 2026-08-14 | 08-18 | 08-25 | 11 j |
| 2026-08-31 | 09-02 | 09-10 | 10 j |

**Vérification croisée** : au 2026-08-19, le dernier snapshot servi par l'API
est bien `2026-07-31`, et pas `2026-08-14` — conforme au calendrier au jour près.

**Conséquence pour l'UI, non négociable :** la donnée affichée a entre **11 et
25 jours**. Au 2026-08-24, veille de la publication suivante, on affichera une
position datée du 31 juillet — **24 jours d'âge**. Le `settlement_date` doit
être **affiché**, pas seulement transporté. C'est la même discipline que
`snapshot_date` / `metrics_snapshot_date` sur le screener.

### 2.3 Profondeur historique

**207 points, du 2017-12-29 au 2026-07-31.** Mesuré sur AAPL, en **une seule
requête** de 87 Ko.

C'est bien au-delà des « 1 an » de la métadonnée et des « 5 ans » de la page
publique. Aucun besoin d'archiver quoi que ce soit pour servir une série
longue.

### 2.4 Couverture

**22 341 lignes** sur le snapshot 2026-07-31, **22 341 symboles distincts**
(aucun doublon).

| marché | lignes |
|---|---|
| OTC | 9 431 |
| NNM (Nasdaq Global/GS) | 3 835 |
| NYSE | 2 906 |
| ARCA | 2 679 |
| SC (Nasdaq Capital Market) | 1 653 |
| BZX (Cboe) | 1 533 |
| AMEX | 304 |

Les **OTC sont inclus** (42 % des lignes), contrairement à ce que le nom du
dataset frère laisse croire.

**Contrôle sur 43 tickers majeurs : 43/43 présents**, ETF compris
(SPY, QQQ, IWM, ARKK). Aucun trou sur les valeurs qui comptent.

### 2.5 Format de symbole — et le recouvrement réel avec notre univers

**FINRA n'utilise aucun séparateur.** Sur 22 341 symboles : **0** contiennent
`.`, **0** contiennent `-`. Les classes d'actions sont concaténées :
`BRKA`, `BRKB`, `LENB`, `HEIA`.

Notre `universe` (FinanceDatabase) utilise le **tiret** façon Yahoo :
`BRK-B`, `BF-A`, `COF-PG`. 593 symboles US concernés.

Mesuré sur les **9 497** symboles US vivants (MIC `XNYS/XNAS/XASE/ARCX/BATS`) :

| | |
|---|---|
| match direct (tel quel) | 6 911 / 9 497 = **72,8 %** |
| match après `strip('.-')` | 6 934 / 9 497 = **73,0 %** |
| **gagnés par la normalisation** | **+23** |
| **collisions introduites** | **1** |

Et restreint aux tickers qui **passent réellement la gate du projet**
(`app.routing.is_us_ticker`, `^[A-Z]{1,5}$`) : **8 377** candidats, dont
**6 911 présents chez FINRA = 82,5 %**.

Les **1 466 absents** ne sont pas des trous FINRA : ce sont des warrants,
units, rights et des entrées périmées de FinanceDatabase — `CONE` et `CSOD`
(rachetés), `KSMTU`, `EVGOW`, `IMTXW`, `FWACR`… Décomposition des 2 563
absents toutes formes confondues : 153 `-WT`, 109 `-UN`, ~230 préférentielles
`-P*`, le reste en obsolètes. **La couverture FINRA n'est pas le facteur
limitant — la fraîcheur de notre univers l'est.**

---

## 3. Architecture recommandée

### 3.1 À la demande + cache — et pourquoi PAS l'ingestion 13F

L'hypothèse de départ (« fichiers bimensuels → ingestion Postgres type 13F »)
est **la bonne intuition appliquée au mauvais cas**. Quatre raisons mesurées :

**a. Le coût à la demande est déjà négligeable.**

| requête | latence | payload |
|---|---|---|
| Historique complet 1 ticker (207 pts) | **1,89 s** méd. (max 1,97 s) | 87 Ko |
| **2 ans (48 pts), `dateRangeFilters`** | **0,87 s** | **20,3 Ko** |
| idem + projection `fields` | 0,9 s | ~6 Ko |

Mesuré sur 10 tickers, écart-type très faible. Le timeout front est de 20 s :
on est à 4 % du budget, **sans cache**.

**b. Le pattern 13F répond à un problème que FINRA n'a pas.** `CLAUDE.md` est
explicite : *« Aucune API — ni SEC, ni edgartools — ne répond "qui détient ce
titre". Inverser l'index coûterait ~8 900 requêtes par trimestre. »*
Ici, `compareFilters` sur `symbolCode` fait exactement ça, en **une** requête.
Le pré-calcul en base n'achète rien.

**c. Le coût de stockage est réel et pour rien.** Mesuré depuis les lignes
effectives :

| profondeur | lignes | heap + index estimé |
|---|---|---|
| 1 an (24 snapshots) | 536 184 | ~67 Mo |
| 2 ans (48) | 1 072 368 | ~134 Mo |
| **complet (207)** | **4 624 587** | **~577 Mo** |

À comparer à `financial_metrics` : **6,2 Mo**, et à l'option « séries
stockées » que le chantier 5 a **rejetée à 133 Mo** pour cause de « +65 % de la
base ». 577 Mo triplerait la base pour supprimer une latence de 0,87 s.
L'arbitrage est le même qu'au chantier 5, et il tombe du même côté.

**d. Les révisions mutent le passé.** `revisionFlag` existe, et FINRA
**réécrit** des cycles antérieurs (§4.5). Une table ingérée se périme en
silence ; l'appel à la demande sert toujours l'état courant. Ingérer
imposerait un re-refresh complet à chaque cycle — soit exactement le coût
qu'on cherchait à éviter.

**Ingestion : coût mesuré si jamais elle devenait nécessaire** — 5 requêtes
paginées, 9,45 Mo JSON, **8,7 s** par snapshot. Reproductible, pas cher.
À garder en réserve pour un futur filtre screener transversal
(« tous les tickers à DTC > 5 »), qui lui **exigerait** la base : c'est le
seul cas où l'API à la demande ne suffit pas. Pour `/ticker/{symbol}`, non.

### 3.2 TTL — 24 h, et le raisonnement compte

La donnée change **24 fois par an, à dates connues d'avance**. La tentation
est un TTL long (« bimensuel → 14 jours »). C'est exactement le contre-exemple
`governance` de `CLAUDE.md` : *« un TTL se cale sur la fréquence de
CHANGEMENT, pas sur celle de publication »*.

Avec 14 jours, une entrée écrite la veille d'une publication sert la position
périmée **pendant les 13 jours suivants** — c'est-à-dire précisément la fenêtre
où la donnée vient de changer. Avec **86 400 s (24 h)**, le retard maximal
au-delà d'une publication est d'un jour, pour un coût d'**une requête de 0,9 s
par ticker consulté et par jour**. Aligné sur `filings` et `ownership`.

```python
# app/config.py — CACHE_TTL
"short_interest": 86400,
```

Et une constante de version de forme dès l'écriture, comme l'exige la doctrine :

```python
_SHORT_INTEREST_CACHE_VERSION = "v1"
```

### 3.3 Routage et gate

Nouveau endpoint ⇒ **`try_sources_chain` + `ROUTING_POLICY`** (dégradation en
200 avec `data: []`, jamais de 500).

**Sur `_require_us_coverage` : à ne PAS appliquer tel quel.** La gate existante
sert les 7 endpoints EDGAR/13F, où le 404 `out_of_coverage` est
sémantiquement juste — la SEC ne couvrira jamais un émetteur étranger. FINRA
n'a pas la même frontière : `BRKB`, `BF-A`, `AKO-B` **sont couverts**, alors que
`^[A-Z]{1,5}$` les classe non-US et les rejetterait.

Deux options, l'arbitrage t'appartient :

- **(A) réutiliser `_require_us_coverage`** — cohérent avec les 7 autres
  endpoints, coût : on perd ~593 symboles à séparateur dont BRK-B ;
- **(B) gate propre à FINRA** — accepter `^[A-Z]{1,5}([.-][A-Z])?$`, normaliser
  vers FINRA, laisser le 204 de l'API décider. Coût : une deuxième notion de
  couverture, et `CLAUDE.md` en compte déjà trois.

**Je recommande (A) pour la v1** : la cohérence des sept endpoints vaut plus
que BRK-B, et le passage à (B) reste possible sans casser le payload.

### 3.4 Forme du payload

Famille sans équivalent FMP ⇒ elle définit sa propre forme, comme
`fundamentals_long` / `ownership_filings` / `governance`. Enveloppe standard
`{source, data, symbol, family}`.

```
GET /api/v1/ticker/{symbol}/short-interest?years=2
```

```json
{
  "source": "finra",
  "symbol": "AAPL",
  "family": "short_interest",
  "cached": false,
  "data": {
    "latest": {
      "settlement_date": "2026-07-31",
      "published_date": "2026-08-11",
      "data_age_days": 19,
      "short_interest": 141606163,
      "previous_short_interest": 146552341,
      "change_shares": -4946178,
      "change_percent": -3.37,
      "average_daily_volume": 58400983,
      "days_to_cover": 2.42,
      "days_to_cover_finra": 2.42,
      "days_to_cover_is_clamped": false,
      "percent_of_float": 0.97,
      "float_shares": 14569223952,
      "float_source": "yfinance",
      "market_class": "NNM",
      "issue_name": "Apple Inc.",
      "split_in_cycle": false,
      "previous_cycle_revised": false
    },
    "series": [
      {
        "settlement_date": "2024-08-15",
        "short_interest": 118342011,
        "average_daily_volume": 51203118,
        "days_to_cover": 2.31,
        "days_to_cover_is_clamped": false,
        "change_percent": 1.84,
        "series_break": false
      }
    ],
    "coverage": {
      "points": 48,
      "range": ["2024-08-15", "2026-07-31"],
      "finra_symbol": "AAPL",
      "gaps": [],
      "series_breaks": []
    }
  }
}
```

Choix de forme, chacun motivé :

- **`days_to_cover` recalculé, `days_to_cover_finra` conservé.** Le seuil doit
  rester auditable, jamais magique (doctrine screener). On sert la vraie
  valeur **et** celle de FINRA, plus le drapeau qui explique l'écart.
- **`days_to_cover_is_clamped`** : sur 40 % des lignes listées le front doit
  pouvoir dire « < 1 jour » plutôt qu'un « 1,00 » faux.
- **`published_date` et `data_age_days` calculés**, pas devinés — le calendrier
  FINRA est déterministe et publié ; c'est une table de 24 lignes par an.
- **`float_source` exposé** : le flottant ne vient pas de FINRA, l'utilisateur
  doit pouvoir le savoir.
- **`series_break`** : porte la réattribution de ticker (§4.4).
- **`gaps`** : dates de settlement où le ticker est absent — `null`, jamais `0`.

### 3.5 Où l'afficher

**Bloc « Smart Money »**, avec les autres « qui détient / qui vend ». « Qui
parie contre » complète la même question. Mais avec une réserve de vocabulaire.

`CLAUDE.md` pose une règle explicite : **deux vocabulaires, jamais croisés** —
`ACCUMULATION`/`DISTRIBUTION` pour les insiders, `BREADTH_UP`/`BREADTH_DOWN`
pour le 13F, parce qu'ils ne mesurent pas la même chose. Le short interest est
un **troisième** objet : ni des actions échangées, ni des détenteurs comptés,
mais une position ouverte à une date.

**Recommandation : pas de verdict en v1.** On affiche la série, le dernier
point, le DTC et sa variation. Inventer `SHORT_SQUEEZE_RISK` demanderait
d'abord de calibrer un seuil transversal comme l'a fait la breadth 13F avec sa
médiane trimestrielle — c'est un chantier en soi, pas un effet de bord.

---

## 4. Les pièges — tous vérifiés

### 4.1 `daysToCoverQuantity` est borné, pas calculé

**Règle exacte, reconstituée sur 22 341 lignes :**

```
daysToCoverQuantity = round( clamp(SI / ADV, 1.0, 999.99), 2 )
```

Vérifications :

- 7 807 lignes ont `SI/ADV < 1`. **7 807 sur 7 807** affichent exactement `1`.
- `daysToCoverQuantity == 0` : **0 ligne**, alors que la métadonnée annonce
  « Default value is 0 ». Le plancher est 1, pas 0.
- Sur les 10 692 lignes non bornées : écart max au quotient **0,005**
  (arrondi seul), médiane 0,0024. Le calcul est bien `SI/ADV`.
- 3 842 lignes à `999.99` : 3 038 parce que `ADV == 0`, 804 parce que le vrai
  ratio dépasse 999,99 (`AAVXF` : 69 685).

**Ampleur du problème par marché :**

| marché | lignes | plancher = 1 | plafond | exploitable |
|---|---|---|---|---|
| NYSE | 2 906 | 23,6 % | 0,1 % | 76,2 % |
| NNM | 3 835 | 35,3 % | 0,3 % | 64,5 % |
| SC | 1 653 | 36,7 % | 1,0 % | 62,4 % |
| AMEX | 304 | 33,6 % | 0,7 % | 65,8 % |
| BZX | 1 533 | 55,3 % | 0,0 % | 44,7 % |
| ARCA | 2 679 | 59,2 % | 0,0 % | 40,8 % |
| **listés (total)** | **12 910** | **40,1 %** | 0,3 % | 59,6 % |
| OTC | 9 431 | 28,1 % | 40,4 % | 31,5 % |

Parmi les 5 180 lignes listées écrasées au plancher, le **vrai** ratio :
min 0,0000 · **médiane 0,327** · max 1,005. **66 % ont un vrai ratio < 0,5.**

Exemple lisible, snapshot 2026-07-31 :

| ticker | SI | ADV | DTC FINRA | DTC réel |
|---|---|---|---|---|
| AMC | 46 522 596 | 58 703 088 | **1** | **0,79** |
| INTC | 125 100 834 | 124 852 102 | **1** | **1,002** |
| BRKA | 161 | 161 | 1 | 1,00 |

**Décision : recalculer `SI / ADV` nous-mêmes**, garder la valeur FINRA en
champ d'audit, et exposer `days_to_cover_is_clamped`.

### 4.2 Quel volume moyen — la question a une réponse, et elle est bonne

La métadonnée ne définit pas la fenêtre d'`averageDailyVolumeQuantity`
(« Average Daily Volume Quantity. Excludes non-media trades »). **Mesuré
contre les volumes quotidiens réels** (yfinance), pour le settlement
2026-07-31 :

| fenêtre testée | AAPL | MSFT | JPM | KO | XOM |
|---|---|---|---|---|---|
| **16/07 → 31/07 (le cycle, inclus)** | 101,8 % | 101,4 % | **100,0 %** | **100,0 %** | **100,0 %** |
| 15/07 → 31/07 | 102,0 % | 100,5 % | 102,3 % | 99,8 % | 99,5 % |
| 16/07 → 30/07 | 90,4 % | 96,7 % | 101,8 % | 102,0 % | 99,2 % |
| mois calendaire de juillet | 93,3 % | 92,6 % | 116,5 % | 93,7 % | 100,4 % |
| 30 dernières séances | 110,4 % | 112,8 % | 121,7 % | 105,4 % | 113,1 % |

(en % de l'ADV FINRA ; 100 % = correspondance exacte)

**La fenêtre est le cycle lui-même** : du lendemain du settlement précédent
jusqu'au settlement courant inclus, soit ~11-12 séances. Les 1-2 % de dérive
sur AAPL/MSFT s'expliquent par l'exclusion des *non-media trades*.

**Conséquence directe : ne jamais substituer un ADV externe.** Un « volume
moyen 3 mois » façon Bloomberg produirait un DTC incohérent avec le SI, mesuré
sur une autre période. SI et ADV de FINRA sont mesurés sur **la même fenêtre** —
c'est ce qui rend le ratio honnête. On recalcule le quotient pour échapper au
`clamp`, **avec les deux champs de FINRA**, jamais avec les nôtres.

### 4.3 `% du flottant` — le piège le plus dangereux du lot

FINRA ne fournit **ni** flottant **ni** actions en circulation. La source
naturelle est `yfinance` (`floatShares`), déjà dans le projet. Mesuré :

| ticker | floatShares | sharesOutstanding | SI | **% flottant** |
|---|---|---|---|---|
| AAPL | 14 569 223 952 | 14 594 180 000 | 141 606 163 | 0,97 % |
| GME | 408 811 578 | 448 691 257 | 53 736 062 | 13,14 % |
| RIVN | 945 510 906 | 1 443 948 130 | 152 494 676 | 16,13 % |
| **BRK-B** | **1 233 781** | **1 408 035 161** | **12 455 328** | **1 009,53 %** |
| ARKK | — | — | 24 945 865 | n/a |
| SPY | — | 917 782 016 | 94 367 939 | n/a |

**`BRK-B` afficherait « 1 009 % du flottant vendu à découvert ».** C'est le
titre de presse à squeeze parfait, et c'est entièrement un artefact : yfinance
rend un flottant de classe A (1,23 M) contre 1,41 Md d'actions en circulation
— **0,09 %**, incohérence structurelle.

Sur un échantillon aléatoire de **70 tickers listés** :

- `floatShares` **absent : 18 (26 %)** — massivement des ETF et closed-end
  funds (`SPBC`, `ETV`, `EAD`, `BIB`, `NDMO`, `OPP`) ;
- flottant < 5 % des actions en circulation : **0** ;
- `% flottant` calculé > 100 % : **0** ; médiane **3,58 %**.

La pathologie est donc **rare mais concentrée sur les multi-classes** —
exactement les tickers à séparateur, exactement `BRK-B`.

**Garde-fous recommandés**, dans l'esprit des « deux règles de garde sur les
signes » du screener :

1. `float_shares` absent ⇒ `percent_of_float: null`. Jamais un repli silencieux
   sur `sharesOutstanding` : ce n'est pas la même métrique.
2. `float_shares / shares_outstanding < 0.05` ⇒ **`null`**. Incohérence
   vérifiable **entre deux champs** — c'est le seul type de contradiction que
   la doctrine autorise à flagger. Attrape `BRK-B`.
3. **Ne pas plafonner à 100 %.** Un SI supérieur au flottant est rare mais
   **réel** (rehypothécation ; VW 2008, GME 2021). Écrêter supprimerait le seul
   cas vraiment intéressant. Même logique que `max_roe` : une borne est un
   levier offert à l'appelant, pas un écrêtage imposé.
4. **ETF : pas de `% du flottant`.** Le concept ne s'applique pas — création
   et rachat de parts à la demande. SPY est à 10,3 % des actions en
   circulation sans que ce soit un signal.

**Alternative à considérer** : ne pas livrer `percent_of_float` en v1.
`short_interest` en actions + `days_to_cover` + la variation suffisent à
répondre « qui parie contre, et est-ce que ça monte ». Le `% du flottant`
ajoute une dépendance externe, un mode de défaillance, et un chiffre faux
sur les titres les plus visibles.

### 4.4 Réattribution de ticker — ce que je n'avais pas anticipé

Sur les trois derniers snapshots, **`GORO` change d'émetteur** :

| settlement | `issueName` | SI courant | SI précédent |
|---|---|---|---|
| 2026-06-30 | Gold Resource Corporation | 7 735 370 | 1 731 544 |
| 2026-07-15 | Gold Resource Corporation | 6 593 395 | 7 735 370 |
| **2026-07-31** | **Goldgroup Mining Inc.** | 1 427 363 | **126 189** ⚠ |

Le `previousShortPositionQuantity` du 31/07 (126 189) ne correspond **pas** au
`currentShortPositionQuantity` du 15/07 (6 593 395). Ni `revisionFlag`, ni
`stockSplitFlag`. Le `changePercent` affiché est **+1 031 %**.

Tracer la série de `GORO` en continu superposerait **deux sociétés
différentes** sur un même graphique, avec un pic de +1 031 % parfaitement
faux. C'est un piège de la même famille que le `null ≠ 0` : rien n'échoue,
la donnée est simplement fausse.

**Détection, sans source externe :** rompre la série quand `issueName` change
matériellement d'un snapshot au suivant, **ou** quand
`previousShortPositionQuantity(T) ≠ currentShortPositionQuantity(T-1)` sans
`revisionFlag` ni `stockSplitFlag`. Les deux signaux sont dans le payload
FINRA. → champ `series_break` par point, et `coverage.series_breaks`.

### 4.5 Révisions — FINRA réécrit le passé

Chaînage `previous(2026-07-31)` vs `current(2026-07-15)`, sur les 21 793
symboles présents aux deux dates :

- **concordants : 21 783 (99,95 %)**
- discordants : **10 (0,05 %)**, dont **8 portent `revisionFlag = 'R'`**
  (`AYURF`, `DBA`, `GNR`, `KORU`, `METU`, `MSFU`…), 1 est `GORO` (§4.4).

Écarts réels : `EMHLF` 221 148 → 21 148 (facteur 10, faute de saisie
corrigée), `DBA` 612 445 → 612 345.

C'est le cinquième argument contre l'ingestion : **une valeur stockée devient
fausse a posteriori**, sans notification. En appel à la demande, la révision
est servie automatiquement. Si on ingérait un jour, la règle serait :
`previousShortPositionQuantity` du snapshot le plus récent **fait autorité**
sur le `current` stocké du précédent — exactement la déduplication
« par `filed` le plus récent » de `xbrl_facts`.

### 4.6 Tickers absents d'un snapshot — `null`, jamais `0`

Entre 2026-07-15 et 2026-07-31 :

| | |
|---|---|
| sorties | **582** |
| entrées | **548** |
| présents aux 3 dates (06-30, 07-15, 07-31) | 21 233 (95,0 %) |
| **trou au milieu** (présents 06-30 et 07-31, absents 07-15) | **161** |

Ces 161 cas règlent la question : **une absence n'est pas une radiation.** Le
titre est toujours coté ; aucune position courte n'a simplement été déclarée
ce cycle-là.

Par ailleurs `currentShortPositionQuantity == 0` : **0 ligne sur 22 341.**
FINRA ne publie **jamais** de zéro. Donc :

- absence de ligne ⇒ **`null`**, jamais `0` ;
- la série se troue, elle ne se comble pas — pas d'interpolation, pas de
  report de la valeur précédente ;
- `coverage.gaps` liste les dates concernées, pour que le front puisse
  interrompre la courbe plutôt que tracer une droite entre deux points
  distants d'un mois.

500 lignes portent `previousShortPositionQuantity == 0` — le cycle précédent
était absent, et FINRA met alors `changePercent = 100` par convention.
**`changePercent = 100` n'est donc pas toujours une vraie hausse de 100 %** :
515 lignes sont dans ce cas sur le snapshot. À ne pas afficher tel quel.

### 4.7 Splits

56 lignes portent `stockSplitFlag = 'S'` sur le snapshot. FINRA documente que
`changePercent` est calculé contre le « previous **unadjusted** ». Sur un
cycle avec split, la variation est donc mécaniquement fausse, et la série en
actions présente une marche d'escalier.

**Recommandation minimale v1** : propager le drapeau (`split_in_cycle`) et
neutraliser la variation affichée sur ce point. Ne pas tenter de rétro-ajuster
la série — FINRA ne fournit pas le ratio du split.

### 4.8 Sémantique HTTP de l'API

**Un résultat vide rend `HTTP 204`, sans corps** — pas `200` avec `[]`.
Un `json.loads` sur un corps vide lève. À traiter comme « pas de données »,
c'est-à-dire `data: []` côté enveloppe, jamais comme une panne de source.

Autre particularité : **le tri est refusé** si les clés de partition ne sont
pas fixées par un filtre `EQUAL`.

```json
{"statusCode":400,"message":"Sorting is allowed only if all partitions keys
 are specified in EQUAL CompareFilter. Partition keys missing...: settlementDate"}
```

On ne peut donc **pas** demander « le dernier snapshot » par un tri
décroissant. Deux contournements, tous deux mesurés bons : récupérer la
série entière et prendre le max côté Python (1,89 s), ou borner par
`dateRangeFilters` (0,87 s) et prendre le max. **La seconde.**

### 4.9 Licence et conditions d'usage

FINRA publie sur sa page catalogue : *« FINRA Data provides **non-commercial
use** of data »*. Pied de page : *« © 2026 FINRA. All Rights Reserved. FINRA
is a Registered Trademark… »*.

**Pour un outil personnel : conforme, sans réserve.** Ce sont des données
publiques diffusées sous mandat réglementaire (Rule 4560).

**Deux limites à connaître avant tout changement de statut :**

1. Un usage **commercial** — revente, produit payant, redistribution en masse
   — sort du cadre et exige un accord FINRA. Ce n'est pas une zone grise.
2. Attribution : afficher « Source : FINRA » et la `settlement_date` est la
   bonne pratique, et c'est de toute façon nécessaire pour l'honnêteté de
   l'affichage (§2.2).

Aucun `robots.txt` ni condition d'accès technique ne s'oppose à l'usage
programmatique de l'API — elle est publiée pour ça.

---

## 5. Ce que je n'avais pas anticipé — récapitulatif

Par ordre d'impact, les points qui ne figuraient pas dans le brief :

1. **Le `days to cover` de FINRA est borné à [1 ; 999.99]**, et 40 % des lignes
   listées sont écrasées au plancher. La question du brief était « calculé par
   FINRA ou par nous ? » — la vraie réponse est « par FINRA, mais mal, et il
   faut refaire le quotient à partir de ses propres champs ». (§4.1)
2. **L'ingestion Postgres n'est pas le bon pattern ici**, alors que
   l'intuition était raisonnable. L'API est centrée titre, ce que la SEC
   n'est jamais. (§3.1)
3. **La réattribution de ticker entre émetteurs** (`GORO`), qui produit une
   variation de +1 031 % parfaitement fausse et détectable uniquement en
   surveillant `issueName`. Ce n'est ni une radiation, ni une révision, ni un
   split. (§4.4)
4. **Le `% du flottant` rend 1 009 % sur BRK-B.** Le champ le plus demandé par
   les utilisateurs est celui qui n'existe pas chez FINRA et dont la source de
   substitution casse précisément sur les titres les plus consultés. (§4.3)
5. **La documentation FINRA est fausse sur trois points vérifiés** :
   profondeur historique (« 1 an » / « 5 ans » vs 8,6 ans mesurés), périmètre
   du dataset (« OTC » vs tous marchés), et valeur par défaut du DTC (« 0 » vs
   plancher à 1). Aucun de ces trois chiffres ne doit être repris sans mesure.
6. **La doc annonce une clé obligatoire, l'API répond sans.** Écart à traiter
   comme un risque de rupture, pas comme un acquis. (§1.2)
7. **Le tri est interdit sans filtre de partition** — donc « donne-moi le
   dernier point » n'est pas exprimable directement. (§4.8)
8. **`changePercent = 100` est une convention pour « pas de cycle précédent »**,
   pas une hausse de 100 %. 515 lignes concernées. (§4.6)
9. **Une collision de normalisation existe déjà** : `BCPC` (Balchem) et
   `BC-PC` (préférentielle Brunswick) se réduisent au même symbole FINRA.
   Une seule sur 9 497, mais elle afficherait silencieusement le short
   interest d'un titre sur la page d'un autre. Le mapping doit être
   **unidirectionnel** — de notre univers vers FINRA, jamais l'inverse :
   `BRKB` ne se re-décompose pas en `BRK-B` sans table. (§2.5)
10. **Le fichier quotidien CNMS n'est pas du short interest**, et son
    `TotalVolume` n'est pas le volume consolidé (18,7 M vs ~58 M sur AAPL).
    Utile en v2, dangereux si mal libellé. (§1.4)

---

## 6. Récapitulatif des coûts mesurés

| | mesuré |
|---|---|
| Clé API requise | **non** (mais documentée comme requise) |
| Coût | **0 €** |
| Requête 1 ticker, historique complet (207 pts) | **1,89 s** · 87 Ko |
| Requête 1 ticker, 2 ans (48 pts) | **0,87 s** · 20,3 Ko |
| Requête 1 ticker, 2 ans + projection de champs | ~0,9 s · ~6 Ko |
| Snapshot complet (22 341 lignes) | **8,7 s** · 5 requêtes · 9,45 Mo |
| Limites de service | 5 000 lignes/req · 3 Mo/réponse · 1 200 req/min/IP |
| Throttling observé (40 req, 10 //) | **aucun** |
| Couverture | 22 341 symboles · tous marchés US + OTC |
| Univers projet couvert (gate `^[A-Z]{1,5}$`) | **82,5 %** (6 911 / 8 377) |
| Majors et ETF testés | **43 / 43** |
| Profondeur | **207 snapshots**, 2017-12-29 → 2026-07-31 |
| Cadence | 24/an, sans trou depuis 2018 |
| Âge de la donnée servie | **11 à 25 jours** |
| Stockage si ingestion 2 ans / complète | ~134 Mo / ~577 Mo (**non recommandé**) |
| TTL recommandé | 86 400 s |

---

## 7. Ordre de marche proposé

1. `app/services/finra.py` — client httpx, `RateLimiter` dédié, porteur OAuth
   **optionnel**, `None` + `logger.warning` en cas d'échec (jamais de `raise`,
   pour que `try_sources_chain` dégrade).
2. `app/services/short_interest.py` — **logique pure stdlib**, testable
   offline sur fixtures issues des snapshots mesurés ici : déclampage du DTC,
   détection des ruptures de série, trous, `% du flottant` gardé. Même
   découpage que `edgar_smart_money.py` / `thirteenf.py`.
3. Normalisation de symbole univers → FINRA, **unidirectionnelle**, avec la
   collision `BC-PC`/`BCPC` en test de non-régression.
4. Calendrier de publication FINRA en table statique (24 lignes/an) pour
   `published_date` et `data_age_days`.
5. `CACHE_TTL["short_interest"] = 86400` + `_SHORT_INTEREST_CACHE_VERSION`.
6. Endpoint `GET /ticker/{symbol}/short-interest` via `try_sources_chain`,
   `ROUTING_POLICY`, gate option (A).
7. Front : bloc Smart Money, **sans verdict**, avec `settlement_date` visible
   et courbe interrompue sur les trous.

**Décisions qui t'appartiennent avant d'écrire la première ligne :**

- gate **(A)** cohérente à 7 endpoints, ou **(B)** propre à FINRA qui récupère
  BRK-B (§3.3) ;
- `percent_of_float` livré avec garde-fous, ou **reporté en v2** (§4.3).

---

*Rapport non commité. Mesures reproductibles : scripts de sondage en
scratchpad de session, aucun fichier ajouté au dépôt.*
