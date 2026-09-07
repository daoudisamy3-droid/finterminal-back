# Phase 0 — Statut halal saisi à la main

**Date des mesures** : 2026-09-07, 13:24 → 13:52 UTC.
**Base de code** : `main` à `cc405af` (PR #81, cible DCA).
**Périmètre** : lecture seule. Aucune écriture en base, aucun POST/PUT sur la
prod, aucune ligne de code produite. Les sondes prod sont exclusivement des
outils MCP FinTerminal (donc des GET traversant la pile complète).

**Objet** : un statut halal SAISI À LA MAIN par le product owner, avec date de
vérification et péremption. Motif retenu en amont : la vérification AAOIFI est
manuelle par doctrine (Musaffa), et AIXA n'a aucune couverture XBRL SEC là où
RIO/EOG/TMDX en ont une.

---

## 0. Résumé exécutif

| Question | Réponse mesurée |
|---|---|
| Trace existante côté back | **Aucune occurrence** de statut/verdict halal. 5 occurrences de vocabulaire *islamique*, toutes rattachées à l'ETF de référence `ISDW.L` — jamais à un statut de titre. |
| Trace existante côté front | **Aucune occurrence.** Aucun emplacement visuel réservé, aucun placeholder vide. |
| Clé d'identité stable | **Le symbole**, pas l'ISIN. L'ISIN n'est pas servi par la couche d'identité pour les 4 titres : `ticker_profile("AIXA")` rend **404**, et `AIXA.DE` (yfinance) ne porte **aucune** clé `isin`. |
| Verdict — valeurs | 3 valeurs : `COMPLIANT`, `NON_COMPLIANT`, `QUESTIONABLE`. **Pas de 4ᵉ valeur d'absence.** |
| Trois états | absence de ligne / ligne fraîche / ligne périmée — distingués par un discriminant `state` à 3 valeurs, jamais par un `null` à réinterpréter. |
| Péremption | **90 jours** par défaut, **surchargeable par ligne**. Justification mesurée au §5 : le dénominateur du ratio de dette AAOIFI est la capitalisation, donc il bouge chaque séance — TMDX est aujourd'hui à **7,7 %** de prix sous le seuil de 30 %. |
| Risque schéma | **Nul pour une table neuve.** `_RECREATED_WHEN_EMPTY` ne contient que 3 tables, et une table absente de ce tuple n'est jamais inspectée. Le risque réel est différé : `create_all` n'ajoute pas de colonne après coup. |
| Écriture | **Endpoint protégé (option a)**, hors MCP, avec une synthèse recommandée au §7.3. |
| Périmètre chiffré | back 6 fichiers + 3 fichiers de test épinglés, front 5 fichiers, MCP **42 → 43**. |
| Abandon ? | **Non recommandé** — mais la valeur livrée n'est pas le verdict, c'est sa **date**. Argumenté au §9, y compris le cas où l'abandon serait le bon appel. |

---

## 1. BACK — inventaire des traces existantes

### 1.1 Statut halal, verdict de conformité, champ équivalent

**Aucune occurrence.** Recherche sur les 186 fichiers versionnés
(`git grep -n -i -E "halal|shariah|sharia|charia|islamic|musaffa|aaoifi|screening|ethic|ethique|éthique|compliance|conformit|zoya|purification|riba|haram"`),
`.venv/` et `docs/` exclus du décompte de code :

- aucun modèle SQLAlchemy portant un statut de conformité ;
- aucune route ;
- aucun service ;
- aucun outil MCP ;
- aucune colonne, aucun champ de payload.

Les 9 tables déclarées sur `Base.metadata` sont listées au §6.2. Aucune ne
porte de colonne de conformité.

### 1.2 Ce que la recherche a réellement trouvé — et pourquoi ce n'est pas ça

Cinq occurrences de vocabulaire *islamique*, toutes rattachées au **benchmark**,
jamais à un statut de titre :

| fichier:ligne | contenu | nature |
|---|---|---|
| `app/config_portfolio.py:93-94` | `ISDW.L 2008-01-02 4708 USD iShares MSCI World Islamic UCITS` / `SPUS 2019-12-18 1677 USD SP Funds S&P 500 Sharia` | commentaire : les deux candidats ETF mesurés |
| `app/config_portfolio.py:99` | « le comparer au S&P 500 Sharia mesurerait surtout un écart » | justification du choix `ISDW.L` |
| `app/config_portfolio.py:113` | « *Sustainability screened* — de l'ESG, pas du Sharia » | garde explicite contre une confusion ESG / Shariah |
| `app/config_portfolio.py:122-126` | `"name": "iShares MSCI World Islamic UCITS ETF USD"` | la constante `PORTFOLIO_BENCHMARK` |
| `app/mcp_tools_data.py:152-155` | « Le portefeuille contre un ETF halal, FLUX POUR FLUX » | description de l'outil `portfolio_benchmark` |
| `tests/test_portfolio_benchmark.py:4,90,452` | verrouille le nom du benchmark | test |

`app/routes/screener.py:153,315` emploie le mot « screening » au sens du
**screener financier** (ROE, dette, marges) — homonymie, aucun rapport.

**Conclusion du §1** : le dépôt sait déjà comparer le portefeuille à un indice
*halal*, mais ne sait rien dire de la conformité d'une seule de ses lignes.
C'est l'asymétrie que ce chantier corrige, et c'est son argument principal
(cf. §9).

### 1.3 Le précédent qui existe déjà — `docs/phase0/brief_shariah_musaffa.md`

**Ce document doit être lu avant toute décision.** C'est une Phase 0 complète
du 20/08/2026 (448 lignes) qui a conçu une table `shariah_status` alimentée par
scraping Musaffa. Elle **n'a jamais été implémentée** : `git grep` rend zéro
occurrence de `shariah_status`, `refresh_shariah` ou `app/services/shariah.py`.

Pourquoi elle est restée lettre morte est écrit noir sur blanc à son §9 : les
conditions d'utilisation Musaffa interdisent explicitement l'accès automatisé
(« *any automated system … scraper …* »), et le brief conclut : « **Un agent ne
tranche pas ce point.** Il implémente une fois l'arbitrage rendu. »

Le chantier présent **n'est pas redondant avec ce brief : il en est la sortie
non bloquée**. Un product owner abonné qui lit son propre écran Musaffa et
recopie le verdict n'exécute aucun accès automatisé. Le blocage juridique du
brief ne s'applique pas.

Ce que le brief apporte encore, et qu'il ne faut pas réinventer :

- **les trois valeurs observées, aucune inventée** : `COMPLIANT`,
  `NON_COMPLIANT`, `QUESTIONABLE` (§1.2 du brief) ;
- **la doctrine des absences** (§3.2 du brief) : ne jamais fusionner « non
  noté », « non couvert » et « non conforme » dans une valeur `UNKNOWN` rangée
  à côté des vrais statuts ;
- **le refus du verdict maison** (§8 du brief) : ni ratios, ni méthodologie
  complète en notre possession — le rapport détaillé Musaffa est payant.

Adopter le même vocabulaire de verdict est une décision de conception à part
entière : le jour où l'arbitrage juridique s'ouvre, la saisie manuelle et
l'ingestion automatique parlent la même langue et **aucune couche de traduction
n'est à écrire**.

---

## 2. FRONT — inventaire (lecture seule, aucune modification)

Dépôt `finterminal-front` à `4deca5a`, 197 fichiers versionnés.

### 2.1 Trace existante

**Aucune occurrence** de statut halal / shariah / conformité dans `src/`.
Les seules occurrences du dépôt sont le nom du benchmark
(`scripts/check-portfolio-series.mjs:87`) et son ancien rapport
(`docs/pr19_phase0.md:127,338,371-373`).

### 2.2 Emplacements visuels — existe-t-il un slot déjà prévu et vide ?

**Non.** Il n'existe aucun placeholder, aucun onglet réservé, aucune colonne
masquée en attente. Tout ce qui suit est un emplacement **naturel**, pas un
emplacement **existant**.

#### Fiche action (`/ticker/:symbol`)

| fichier:ligne | emplacement | remarque |
|---|---|---|
| `src/components/ticker/TickerHeader.jsx:78-95` | Zone 1 « Identité » — 3 lignes : nom, `symbole · place · drapeau pays`, `secteur · industrie` | l'endroit le plus juste : le statut est une propriété d'**identité** de l'émetteur, pas une métrique |
| `src/components/ticker/TickerHeader.jsx:91-94` | la 3ᵉ ligne (`text-xxs text-text-tertiary`) a de la place à droite | un chip s'y insère sans changer la hauteur fixe `h-[120px]` du header |
| `src/components/ticker/TickerTabs.jsx:14-24` | 9 onglets, aucun 10ᵉ réservé | **déconseillé** : un onglet entier pour un champ unique |
| `src/pages/ticker-tabs/OverviewTab.jsx:22-23` | grille 2 colonnes (`AnalystTargetCard` / `UpcomingEventsCard`) | possible, mais enterre l'information sous le pli |

#### Écran portefeuille (`/portfolio`)

| fichier:ligne | emplacement | remarque |
|---|---|---|
| `src/pages/PortfolioPage.jsx:119-181` | tableau `positionColumns`, rendu par `DataTable` (ligne 419) | une colonne de plus s'ajoute au tableau du dict |
| `src/pages/PortfolioPage.jsx:133-142` | la colonne `currency` est **déjà un chip** (`px-1.5 py-0.5 rounded-badge bg-bg-hover text-xxs`) | forme exacte à réutiliser, à la couleur près |
| `src/components/dashboard/PositionCard.jsx:40-42` | même chip devise sur la carte du dashboard | second emplacement, même composant visuel |
| `src/pages/PortfolioPage.jsx:452-454` | bloc « Positions clôturées » | à trancher : un statut sur une ligne vendue est de l'archive |

#### Primitives réutilisables déjà présentes

`src/components/ui/index.js` exporte 12 primitives. Trois servent directement :

- `TrendBadge` — le seul badge coloré existant, **mais** sa sémantique est
  hausse/baisse ; l'employer pour un verdict religieux ferait passer
  « conforme » pour « en hausse ». À ne pas réutiliser, à imiter.
- `ExpandableNote` (`src/components/ui/ExpandableNote.jsx:1-30`) — conçu pour
  rendre **verbatim** les réserves servies par le back. C'est le composant
  exact pour afficher la source de vérification en texte libre sans la
  reformuler ; son docstring dit précisément pourquoi la reformulation est
  interdite.
- `DataUnavailable` (`src/components/ui/DataUnavailable.jsx:3-11`) — rend
  « Données indisponibles » + une raison. **À ne pas employer ici** : « jamais
  vérifié » n'est pas une indisponibilité de source, c'est un fait sur notre
  propre travail. Le confondre reproduirait exactement l'erreur que le §3.2 du
  brief Musaffa interdit.

#### Précédent d'affichage de l'âge d'une donnée

`src/components/portfolio/RiskSection.jsx:119` affiche « Poids calculés sur la
{clôture} ({date}) » — le front sait déjà dire l'âge d'une donnée sans que ça
devienne un avertissement permanent. Même patron attendu ici.

---

## 3. PROD — clé d'identité, mesures brutes

Sondes du 2026-09-07, outils MCP FinTerminal, valeurs collées telles quelles.

### 3.1 `portfolio_summary` — ce que le portefeuille sait de ses lignes

Les quatre positions ouvertes, champs d'identité seuls :

```
RIO   company "Rio Tinto"                        isin "US7672041008"  currency "USD"
AIXA  company "Aixtron SE"                       isin "DE000A0WMPJ6"  currency "EUR"
EOG   company "EOG Resources, Inc."              isin "US26875P1012"  currency "USD"
TMDX  company "TransMedics Group, Inc."          isin "US89377M1099"  currency "USD"
```

Positions closes, pour mémoire :

```
CRWD  "CrowdStrike"                     isin "US22788C1053"  USD
NVO   "Novo Nordisk"                    isin "US6701002056"  USD
VOXR  "Vox Royalty Corp. Common Stock"  isin "CA92919F1036"  USD
```

**Origine de ces ISIN** : la colonne `transactions.isin`
(`app/db/models.py:47`), `nullable=True`, **saisie à la main** par le product
owner et validée par `is_valid_isin` (`app/routes/portfolio.py:253-268`,
`app/utils/isin.py`). Ce ne sont pas des ISIN découverts par le système : ce
sont des ISIN **déjà saisis manuellement**. Le fait est important pour le §7.

### 3.2 `ticker_profile` — la couche d'identité de l'émetteur

**RIO** — `http_status 200`, `source: "fmp"` :

```
"symbol":"RIO", "companyName":"Rio Tinto Group", "currency":"USD",
"cik":"0000863064", "isin":"US7672041008", "cusip":"767204100",
"exchangeFullName":"New York Stock Exchange", "exchange":"NYSE",
"country":"GB", "isAdr":true, "isActivelyTrading":true
```

**EOG** — `http_status 200`, `source: "fmp"` :

```
"symbol":"EOG", "companyName":"EOG Resources, Inc.", "currency":"USD",
"cik":"0000821189", "isin":"US26875P1012", "cusip":"26875P101",
"exchangeFullName":"New York Stock Exchange", "exchange":"NYSE",
"country":"US", "isAdr":false
```

**TMDX** — `http_status 200`, `source: "fmp"` :

```
"symbol":"TMDX", "companyName":"TransMedics Group, Inc.", "currency":"USD",
"cik":"0001756262", "isin":"US89377M1099", "cusip":"89377M109",
"exchangeFullName":"NASDAQ Global Market", "exchange":"NASDAQ",
"country":"US", "isAdr":false
```

**AIXA** — `http_status 404` :

```json
{"http_status":404,"detail":"Ticker AIXA introuvable"}
```

**AIXA.DE** — `http_status 200`, `source: "yfinance"`, extrait des champs
d'identité (le payload rend les ~170 clés brutes de `.info`) :

```
"symbol":"AIXA.DE", "longName":"AIXTRON SE",
"shortName":"AIXTRON SE                    N",
"currency":"EUR", "financialCurrency":"EUR",
"exchange":"GER", "fullExchangeName":"XETRA",
"exchangeTimezoneName":"Europe/Berlin", "country":"Germany",
"quoteType":"EQUITY", "sharesOutstanding":112785858
```

**Aucune clé `isin` dans ce payload.** Ni `cusip`, ni `cik`. C'est une absence
mesurée, pas une valeur nulle : la clé n'existe pas dans l'objet.

### 3.3 Verdict sur la clé

| | RIO | AIXA | EOG | TMDX |
|---|---|---|---|---|
| symbole portefeuille | `RIO` | `AIXA` | `EOG` | `TMDX` |
| symbole de cotation | `RIO` | **`AIXA.DE`** | `EOG` | `TMDX` |
| `ticker_profile(symbole portefeuille)` | 200 | **404** | 200 | 200 |
| ISIN servi par la couche d'identité | ✅ `US7672041008` | ❌ **absent** | ✅ `US26875P1012` | ✅ `US89377M1099` |
| ISIN servi par `transactions` (saisi main) | ✅ | ✅ `DE000A0WMPJ6` | ✅ | ✅ |

**L'ISIN est disponible pour les quatre — mais pas de la même source.**
Trois sur quatre viennent de FMP. Le quatrième ne vient **que** d'une saisie
manuelle antérieure dans `transactions`.

**Conséquence : l'ISIN ne peut pas être la clé primaire.**

1. Fonder `halal_status` sur l'ISIN ferait dépendre le statut d'AIXA d'une
   ligne de `transactions` — c'est-à-dire lier la conformité d'un émetteur à la
   détention d'une position. Le jour où le product owner veut vérifier un titre
   **avant** de l'acheter, la clé n'existe pas.
2. `universe` n'a pas de colonne `isin` (`app/db/models.py:93-104`), et le
   brief Musaffa le note déjà : « `universe` n'en a pas aujourd'hui » (§3.1).
   Une table halal clefée sur l'ISIN ne se joindrait donc **à rien**.
3. Les quatre tables de données déjà en place sont toutes clefées sur le
   symbole : `universe.symbol`, `thirteenf_breadth.symbol`,
   `financial_metrics.symbol`, `analyst_estimates_snapshot.symbol`. Une
   cinquième convention serait une exception à justifier, et rien ne la
   justifie.

**Décision proposée : clé primaire = `symbol`, le symbole de l'univers /
portefeuille. `isin` est une colonne d'audit `nullable`, validée par
`is_valid_isin`, jamais une clé.**

### 3.4 Le coût de ce choix, nommé et non masqué

Le symbole n'identifie pas un émetteur, il identifie une **ligne de cotation**.
Trois défauts réels en découlent, et il faut les écrire plutôt que les
découvrir :

1. **`AIXA` ≠ `AIXA.DE`.** Une ligne de statut posée sur `AIXA` (le ticker
   portefeuille, que `ticker_mapping.py:3-4` interdit d'altérer) ne sera pas
   trouvée par un consommateur qui interroge `AIXA.DE`. La table doit être
   clefée sur le symbole **portefeuille/univers**, et le payload doit dire
   lequel.
2. **AIXTRON occupe 17 lignes de l'univers** (`app/routes/screener.py:206-208`,
   mesuré). Une saisie sur `AIXA` laisse 16 lignes du même émetteur en état
   « jamais vérifié ». Ce n'est pas un bug : c'est l'honnêteté du modèle. Un
   statut propagé par heuristique de ticker serait exactement l'impression que
   la doctrine interdit.

> **CORRECTION DU 07/09/2026 — `AIXA` n'est AUCUNE de ces lignes.** Le point 2
> ci-dessus est faux, et l'erreur est celle de ce document.
>
> Mesuré : `SELECT COUNT(*) FROM universe WHERE symbol = 'AIXA'` rend **0**.
> `AIXA` est **préfixe** de 10 symboles de l'univers (`AIXA.DE`, `AIXA.F`,
> `AIXA.BE`…) et n'en est aucun. AIXTRON en occupe **19** aujourd'hui, pas 17 —
> ce second écart-là n'est pas une erreur mais une mesure qui a vieilli,
> `universe` étant régénérée par `refresh_universe`.
>
> Ce n'est donc pas « 16 des 17 lignes restent non vérifiées », c'est : **la
> forme `AIXA` n'existe dans aucun référentiel de titres du système.** Elle
> n'existe que dans `transactions`, où le product owner l'a saisie, et c'est le
> seul des 8 tickers de cette table à ne pas joindre `universe`.
>
> D'où venait l'erreur : d'une lecture d'`app/routes/portfolio.py:73`, dont la
> liste « Tickers réels de l'univers : `AIXA`, `BRK-B`… » énumère des **formes
> possibles** pour justifier une regex, et non des lignes de la table.
> L'Annexe B de ce document avait porté l'affirmation au passif en écrivant
> « à vérifier au moment de la PR » — la vérification est arrivée une PR trop
> tard. Une Phase 0 antérieure, elle, avait mesuré juste :
> `docs/phase0/phase0_portefeuille.md:848-852`.
>
> **Ce que la correction ne change pas** : la décision de clé. Elle est même
> renforcée — `AIXA` ne pouvant être clefé sur `universe`, la forme
> portefeuille reste la seule qui couvre les quatre positions. Ce qui change
> est la justification : ce n'est plus « une ligne parmi dix-sept », c'est
> « une forme que rien ne définit ».
>
> Mesures complètes : `docs/phase0/identite_symbole.md`.
3. La propagation d'un statut d'une cotation primaire vers ses secondaires
   **exigerait l'ISIN côté `universe`**, qui n'y est pas. Le brief Musaffa a
   déjà tranché : « **Ne pas écrire ce rapprochement maintenant** » (§3.1).
   Cette Phase 0 ne le rouvre pas.

Ce coût est acceptable au périmètre réel du chantier : **4 lignes ouvertes,
7 en comptant les closes.** Il ne le serait plus à l'échelle d'un filtre
screener sur 54 421 symboles — et c'est précisément la frontière entre ce
chantier et le brief Musaffa.

---

## 4. MODÈLE proposé — sur papier

### 4.1 La table

```
halal_status
────────────────────────────────────────────────────────────────────────────
symbol            String   PK      symbole portefeuille/univers, jamais celui
                                   d'une source tierce
verdict           String   NOT NULL   COMPLIANT | NON_COMPLIANT | QUESTIONABLE
verified_source   Text     NOT NULL   texte libre : qui a vérifié, où, comment
verified_at       Date     NOT NULL   jour de la vérification MANUELLE
valid_for_days    Integer  NOT NULL   durée de péremption, défaut 90
isin              String   NULL       audit, validé par is_valid_isin
company           String   NULL       audit : le nom au moment de la saisie
notes             Text     NULL       réserves du vérificateur, verbatim
created_at        DateTime NOT NULL
updated_at        DateTime NOT NULL
```

Quatre points de conception, chacun avec sa raison :

- **`verdict` est `NOT NULL`.** Une ligne existe **parce qu'**une vérification a
  eu lieu. Une ligne à verdict nul serait une quatrième chose, indiscernable
  d'une absence de ligne, et rouvrirait exactement la confusion que le §4.3
  ferme. Si la vérification n'a pas abouti, on n'écrit pas de ligne.
- **`verified_source` est `NOT NULL` et en texte libre.** La doctrine « aucune
  source ne ment sur son nom » impose de dire d'où vient le verdict ; une
  énumération de sources figerait aujourd'hui un choix (Musaffa) que le product
  owner doit pouvoir changer sans déploiement. Exemple attendu :
  `"Musaffa, abonnement personnel, écran stock-overview, lu le 2026-09-07"`.
- **`valid_for_days` est une COLONNE, pas une constante.** Justification
  mesurée au §5.3 : les quatre lignes n'ont pas la même distance à leurs
  seuils, et une durée unique servirait mal les deux extrêmes.
- **`notes` est prévu dès la v1 même s'il reste vide.** Raison de schéma, pas de
  produit : `create_all` **n'ajoute pas de colonne à une table existante**
  (`app/db/database.py:70-74`). Une colonne texte libre est l'assurance qui
  évite la première migration à la main.

**Ce que la table ne porte PAS, et ne doit pas porter** : aucun ratio, aucun
pourcentage de revenus non conformes, aucun montant de purification. Nous ne
disposons ni des ratios ni de la méthodologie — le rapport détaillé Musaffa est
derrière l'abonnement (brief §1.2). Stocker un ratio recopié à la main
transformerait une saisie en donnée financière, et un chiffre saisi ressemble
à un chiffre mesuré.

### 4.2 Le verdict — valeurs et justification de chacune

| valeur | ce qu'elle affirme | pourquoi elle existe |
|---|---|---|
| `COMPLIANT` | le certificateur déclare le titre conforme aux critères AAOIFI à la date de vérification | la valeur utile ; sans elle il n'y a pas de chantier |
| `NON_COMPLIANT` | le certificateur déclare le titre non conforme | **distincte de l'absence**, et c'est tout le point : « je sais que non » n'est pas « je ne sais pas ». Confondre les deux transformerait une ignorance en accusation, et inversement |
| `QUESTIONABLE` | le certificateur ne tranche pas — cas limite, seuil frôlé, activité mixte | valeur **observée**, pas inventée : elle figure telle quelle dans le payload Musaffa (brief §1.2). L'écraser en `NON_COMPLIANT` ferait dire au système quelque chose que la source ne dit pas ; l'écraser en `COMPLIANT` serait pire |

**Trois valeurs, et pas quatre.** Une valeur `UNKNOWN` / `NOT_RATED` /
`PENDING` est **explicitement refusée** :

- elle rangerait une absence à côté de trois faits, et un lecteur qui écrit
  `verdict != 'COMPLIANT'` ramasserait alors des titres dont on ne sait rien ;
- c'est la faute nommée au §3.2 du brief Musaffa (« ne jamais les fusionner en
  un `UNKNOWN` rangé à côté des vrais statuts ») ;
- et elle rendrait les trois états du §4.3 indistinguables en base.

Le vocabulaire est celui de Musaffa **délibérément**, pas par paresse : il rend
le futur chantier d'ingestion automatique compatible sans traduction, et il
garantit qu'on relaie sans réinterpréter.

### 4.3 Les TROIS ÉTATS — en base et dans la réponse API

C'est le point central du modèle. Trois états, jamais deux, jamais quatre.

| état | en base | discriminant API | `verdict` servi |
|---|---|---|---|
| **A — jamais vérifié** | **aucune ligne** pour ce `symbol` | `state: "never_verified"` | `null` |
| **B — vérifié et frais** | ligne, et `verified_at + valid_for_days ≥ aujourd'hui` | `state: "verified"` | la valeur saisie |
| **C — vérifié mais périmé** | ligne, et `verified_at + valid_for_days < aujourd'hui` | `state: "expired"` | **la valeur saisie, conservée** |

#### En base : A se distingue de B et C par l'EXISTENCE de la ligne

Pas par une colonne, pas par un booléen, pas par un `verdict = NULL`.
`verdict` étant `NOT NULL`, l'état A **ne peut pas** être représenté par une
ligne — la contrainte de schéma est ce qui rend la confusion impossible, et
c'est pour ça qu'elle vaut mieux qu'un commentaire.

#### En base : B se distingue de C par un CALCUL, jamais par une colonne stockée

**`expired` n'est pas une colonne.** Un booléen de péremption stocké en base
serait faux dès le lendemain de son écriture, et il faudrait un cron pour le
retourner — un mécanisme de plus qui peut tomber en panne silencieusement, sur
une donnée dont tout l'intérêt est de ne pas mentir sur son âge. L'état se
dérive à la lecture depuis `verified_at + valid_for_days`, deux valeurs qui,
elles, ne changent jamais toutes seules.

#### Dans la réponse API — forme proposée

`GET /api/v1/ticker/{symbol}/halal` rend **200 dans les trois cas.**

État A, jamais vérifié :

```json
{
  "symbol": "AIXA",
  "state": "never_verified",
  "verdict": null,
  "verified_source": null,
  "verified_at": null,
  "valid_for_days": null,
  "expires_at": null,
  "age_days": null,
  "notes": null
}
```

État B, vérifié et frais :

```json
{
  "symbol": "AIXA",
  "state": "verified",
  "verdict": "COMPLIANT",
  "verified_source": "Musaffa, abonnement personnel, écran stock-overview",
  "verified_at": "2026-09-07",
  "valid_for_days": 90,
  "expires_at": "2026-12-06",
  "age_days": 0,
  "notes": null
}
```

État C, vérifié mais périmé :

```json
{
  "symbol": "AIXA",
  "state": "expired",
  "verdict": "COMPLIANT",
  "verified_source": "Musaffa, abonnement personnel, écran stock-overview",
  "verified_at": "2026-01-15",
  "valid_for_days": 90,
  "expires_at": "2026-04-15",
  "age_days": 235,
  "expired_since_days": 145,
  "notes": null
}
```

#### Les quatre règles qui empêchent de confondre absence et valeur

1. **`state` est le discriminant, et il est TOUJOURS présent.** Un consommateur
   n'a jamais à reconstruire l'état depuis un test de nullité plus un booléen.
   Trois valeurs, une lecture, aucune inférence.
2. **`verdict: null` n'apparaît QUE dans l'état A.** Dans l'état C il est
   conservé. Le nuller en péremption détruirait une information que le product
   owner a réellement produite et rendrait C indiscernable de A.
3. **200 et jamais 404.** Ne pas avoir vérifié un titre n'est pas une ressource
   absente : c'est un fait sur notre propre travail. Précédent du dépôt :
   `no_proxy_filed` en gouvernance rend 200 avec des blocs vides — « ne pas
   avoir déposé est un fait, pas une panne ». **Pas de `_require_us_coverage`
   non plus** : la conformité AAOIFI n'a rien à voir avec la couverture SEC, et
   opposer une gate US servirait une justification fausse dans une réponse
   d'API — c'est exactement l'arbitrage FINRA sur le `reason`.
4. **`age_days` est toujours servi quand la ligne existe**, périmée ou non.
   L'âge de la donnée est visible par construction, pas seulement quand il
   devient gênant.

---

## 5. PÉREMPTION — durée, et exposition sans mensonge

### 5.1 Ce qu'un statut AAOIFI mesure, et à quelle cadence ça bouge

Les filtres AAOIFI portent sur deux familles de critères :

- **activité** — le secteur et la nature des revenus (alcool, tabac, jeu,
  finance à intérêt, armement…) ;
- **financiers** — trois ratios, dont le plus contraignant est
  `dette portant intérêt / capitalisation < 30 %`, plus le plafond de revenus
  non conformes (~5 %).

Le critère d'**activité** change quasiment jamais : une entreprise minière ne
devient pas brasseur. Il change lors d'une acquisition, d'une scission ou d'un
changement de modèle — évènements annuels au mieux.

Les critères **financiers** sont ceux qui font franchir un seuil. Et c'est là
que le raisonnement intuitif se trompe.

### 5.2 La mesure qui décide — le dénominateur bouge tous les jours

La réponse instinctive est « trimestrielle, calée sur les publications de
résultats » — c'est d'ailleurs celle que donne le brief Musaffa à son §7. Elle
est **mesurablement incomplète**, et c'est la doctrine du `CLAUDE.md` qui le
dit : « un TTL se cale sur la fréquence de CHANGEMENT, pas sur celle de
publication ».

Le numérateur du ratio de dette est bilanciel, donc trimestriel. **Le
dénominateur est la capitalisation boursière, donc quotidien.** Un titre peut
franchir le seuil de 30 % sans qu'aucune ligne de son bilan n'ait bougé.

Mesuré le 2026-09-07 sur les quatre positions, à partir des ratios réellement
servis par `ticker_ratios` (`source: "yfinance"`) et des bornes 52 semaines de
`ticker_profile` :

| symbole | `debtToEquity` | `priceToBook` | prix | plus bas 52S | plus haut 52S |
|---|---:|---:|---:|---:|---:|
| RIO | 31,872 | 2,5648222 | 103,27 | 61,72 | 112,58 |
| AIXA | 35,431 | 4,036999 | 35,57 | 11,675 | 62,66 |
| EOG | 25,891 | 2,394452 | 145,19 | 101,59 | 153,67 |
| TMDX | 167,496 | 6,014706 | 89,98 | 60,105 | 156,00 |

`dette / capitalisation = (D/E) ÷ (P/B)`, les deux ratios partageant les mêmes
capitaux propres comptables. Résultat, et la même grandeur recalculée aux deux
extrêmes de prix des 52 dernières semaines, bilan inchangé :

```
sym     D/MC now  @52w low  @52w high  prix seuil 30%  marge vs prix
RIO       12.43%    20.79%     11.40%          42.78         141.4%
AIXA       8.78%    26.74%      4.98%          10.41         241.8%
EOG       10.81%    15.45%     10.22%          52.33         177.4%
TMDX      27.85%    41.69%     16.06%          83.52           7.7%
```

Contrôle de cohérence sur AIXA, la seule ligne où yfinance sert aussi les
montants bruts : `totalDebt` 351 723 008 / `marketCap` 4 011 792 896 = **8,767 %**,
contre **8,777 %** par le quotient de ratios. Les deux chemins concordent.

**Trois lectures de ce tableau :**

1. **TMDX est aujourd'hui à 27,85 %, pour un seuil AAOIFI à 30 %.** Une baisse
   de **7,7 %** du cours l'y amène. Sur les 52 dernières semaines, la même
   grandeur a parcouru **16,06 % → 41,69 %** — de part et d'autre du seuil —
   sans qu'aucun chiffre de bilan n'ait besoin de changer.
2. **AIXA a parcouru 4,98 % → 26,74 %** sur la même fenêtre. Elle n'a pas
   franchi, mais elle est passée à 12 % du prix qui l'y aurait amenée.
3. RIO et EOG sont à 141 % et 177 % de marge de prix. Pour eux, une péremption
   longue est sans conséquence.

**Précaution d'honnêteté, à ne pas omettre du rapport** : ces chiffres mesurent
le **mouvement de l'intrant**, pas un verdict. Je ne sais pas quelle convention
de dénominateur Musaffa applique — plusieurs implémentations AAOIFI lissent la
capitalisation sur 36 mois glissants, précisément pour amortir cet effet, et
d'autres emploient le total du bilan. Ce que la mesure établit n'est donc pas
« TMDX va basculer », c'est : **la composante prix existe, elle est grande, et
une péremption calée sur le seul calendrier des publications l'ignore.**

### 5.3 Durée proposée

**90 jours par défaut, surchargeable ligne par ligne via `valid_for_days`.**

Pourquoi 90 :

- c'est la cadence à laquelle le **numérateur** est réellement rafraîchi
  (publications trimestrielles) — en dessous, la moitié des re-vérifications
  liraient le même bilan ;
- c'est assez court pour qu'un franchissement d'origine boursière soit rattrapé
  dans le trimestre ;
- c'est la valeur qu'emploie déjà le brief Musaffa (`--max-age-days 90`) :
  garder le même nombre évite que la saisie manuelle et une future ingestion
  divergent sur la définition de « frais » ;
- et c'est un coût de **16 vérifications par an** pour 4 lignes, contre 48 à
  30 jours. Sur une tâche entièrement manuelle, ce chiffre-là compte autant que
  le raisonnement financier : une cadence que le product owner ne tient pas
  produit un portefeuille intégralement périmé, ce qui est pire que 90 jours
  tenus.

**Pourquoi la colonne plutôt que la constante** : le tableau du §5.2 montre que
les quatre lignes ne sont pas dans la même situation. Une ligne à 7,7 % de
marge et une ligne à 177 % ne méritent pas la même durée. `valid_for_days = 30`
sur TMDX et `90` ailleurs est une décision que le product owner doit pouvoir
prendre sans déploiement — même argument que pour la cible DCA
(`app/db/models.py`, `PortfolioSettings` : « la cible est une donnée SAISIE, pas
une constante de code »).

### 5.4 Comment l'API expose « périmé » sans mentir

Trois options ont été pesées.

| option | forme | verdict |
|---|---|---|
| **A** — nuller le verdict quand il périme | `verdict: null`, `stale: true` | **rejetée.** Détruit une information réelle et rend l'état C indiscernable de l'état A pour tout consommateur qui teste `verdict === null` en premier. C'est la doctrine `null ≠ 0` prise à revers |
| **B** — verdict conservé + état + âge | `state: "expired"`, `verdict` intact, `verified_at`, `age_days`, `expires_at`, `expired_since_days` | **retenue** |
| **C** — code HTTP distinct (410, 404) | — | **rejetée.** Un statut périmé n'est ni une ressource disparue ni une panne. Précédents du dépôt : `no_proxy_filed` et le short interest servent 200 avec l'âge dans le corps |

**Argument pour B, en une phrase** : un verdict périmé reste le meilleur fait
disponible, et le seul mensonge possible est de le présenter comme frais — donc
on garde le fait et on date le fait.

Le précédent exact existe déjà dans le dépôt : le short interest FINRA sert une
donnée qui a « entre 11 et 25 jours », et le `CLAUDE.md` écrit que
`settlement_date`, `published_date` et `data_age_days` sont dans le payload
parce que « l'âge de la donnée affichée doit être visible, jamais masqué ».
`halal_status` applique la même règle avec `verified_at`, `expires_at` et
`age_days`.

Côté front, la conséquence est une règle d'affichage, pas un choix de
couleurs : **le chip d'un verdict périmé doit être visuellement distinct d'un
chip frais ET d'un « jamais vérifié »** — trois états, trois rendus. Les fondre
en deux (« vert / pas vert ») reproduirait la faute que le brief Musaffa nomme
au §6.3 : « le "non couvert" doit être visuellement distinct du "non
conforme" ».

---

## 6. RISQUE SCHÉMA — comportement exact au prochain déploiement Railway

### 6.1 Le code, cité

`app/db/database.py:87-91` — le tuple des tables recréables :

```python
_RECREATED_WHEN_EMPTY: tuple[str, ...] = (
    "transactions",
    "oauth_authorization_codes",
    "oauth_tokens",
)
```

`app/db/database.py:107-121` — tout `init_db` :

```python
    def _migrate_empty(sync_conn: Any) -> None:
        from sqlalchemy import inspect, text

        inspector = inspect(sync_conn)
        for name in _RECREATED_WHEN_EMPTY:
            if not inspector.has_table(name):
                continue
            count = sync_conn.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar()
            if count == 0:
                logger.info("Table %s vide : recréation pour MAJ schéma", name)
                Base.metadata.tables[name].drop(sync_conn)

    async with engine.begin() as conn:
        await conn.run_sync(_migrate_empty)
        await conn.run_sync(Base.metadata.create_all)
```

### 6.2 Les tables existantes en prod

Neuf tables déclarées sur `Base.metadata`, avec pour chacune la preuve de son
existence en production obtenue par une sonde en lecture seule du 2026-09-07 :

| # | table | `app/db/models.py` | preuve prod (lecture seule) |
|---|---|---|---|
| 1 | `transactions` | `:40` | `portfolio_summary` sert 4 lignes ouvertes + 3 closes ; `portfolio_dca` sert des dépôts d'`id` 23 à 27 → **table peuplée** |
| 2 | `universe` | `:91` | `screener` répond ; `app/routes/screener.py` la lit à chaque appel |
| 3 | `thirteenf_breadth` | `:140` | outil `ticker_holders` enregistré et servi |
| 4 | `financial_metrics` | `:205` | filtres financiers du `screener` exposés |
| 5 | `oauth_authorization_codes` | `:311` | la session MCP courante existe → le flux OAuth a abouti |
| 6 | `oauth_tokens` | `:349` | idem |
| 7 | `analyst_estimates_snapshot` | `:392` | PR #78 en prod, `docs/phase0/estimates_snapshot_phase0.md` |
| 8 | `analyst_estimates_capture` | `:494` | idem |
| 9 | `portfolio_settings` | `:543` | `portfolio_dca` sert `target.set_at: "2026-09-07T12:56:28.501236+00:00"` → **ligne écrite ce jour** |

`health` du 2026-09-07 13:41:33 UTC : `{"db":{"postgres_connected":true}}`.

Je n'ai **pas** énuméré `information_schema.tables` : la consigne borne les
sondes aux GET et aux outils MCP, et aucun des 42 outils n'expose la liste des
tables. La liste ci-dessus est donc celle du code, chaque entrée adossée à une
preuve d'usage en production — pas un `SELECT` sur le catalogue.

### 6.3 Comportement exact pour une table neuve `halal_status`

Au prochain déploiement Railway, dans l'ordre :

1. `_migrate_empty` itère sur `_RECREATED_WHEN_EMPTY`, soit exactement trois
   noms. **`halal_status` n'y figure pas, donc la boucle ne l'atteint jamais** —
   ni `has_table`, ni `COUNT(*)`, ni `drop`.
2. Pour chacun des trois noms, `if not inspector.has_table(name): continue`.
3. Pour ceux qui existent, `SELECT COUNT(*)`. `transactions` est peuplée
   (§6.2) → **pas de drop**. Les deux tables OAuth peuvent être vides et être
   recréées ; conséquence documentée en commentaire (`database.py:81-82`) : des
   codes qui expirent en 5 minutes, et au pire une reconnexion depuis
   claude.ai.
4. `Base.metadata.create_all` s'exécute avec son `checkfirst=True` par défaut :
   il émet `CREATE TABLE` pour les seules tables **absentes**. `halal_status`
   est créée. Les neuf autres ne reçoivent aucun DDL.

**Confirmation demandée : aucune table peuplée n'est modifiée par l'ajout d'une
table neuve.** Les deux mécanismes qui touchent le schéma sont `_migrate_empty`
et `create_all`. Le premier ne connaît que trois noms en dur et exige
`COUNT(*) == 0` pour agir ; le second ne fait que du `CREATE TABLE` conditionnel
et n'émet jamais de `ALTER`. Il n'existe aucun troisième chemin : `git grep`
sur `drop_all`, `ALTER TABLE` et `metadata.drop` ne rend rien dans `app/`.

### 6.4 Mécanisme de recréation conditionnelle — condition exacte de déclenchement

Un seul, `_migrate_empty`. Il supprime une table **si et seulement si** les
trois conditions suivantes sont simultanément vraies :

1. son nom figure dans `_RECREATED_WHEN_EMPTY` — soit `transactions`,
   `oauth_authorization_codes`, `oauth_tokens`, et rien d'autre ;
2. `inspector.has_table(name)` est vrai ;
3. `SELECT COUNT(*) FROM {name}` rend exactement `0`.

Le `drop` est ensuite immédiatement suivi du `create_all` dans la **même**
transaction `engine.begin()` : un échec entre les deux fait un rollback, la
table reste.

**Le vrai risque de ce chantier n'est pas la création, il est différé.** Le
commentaire `database.py:70-74` le dit exactement : « ajouter une colonne à une
table déjà créée ne l'atteint donc pas, et le défaut ne se voit qu'à la
première écriture, en production, sous la forme d'une colonne inconnue. C'est le
risque exact que porte toute PR qui ajoute une colonne ici. »

Traduit pour `halal_status` : **le jeu de colonnes doit être juste du premier
coup.** Une fois la table peuplée de 4 à 7 lignes saisies à la main, ajouter une
colonne demandera un `ALTER TABLE` manuel. C'est la raison d'être de la colonne
`notes` du §4.1, et c'est un argument pour ne PAS multiplier les colonnes
spéculatives : ce qui n'est pas prévu doit tenir dans du texte libre.

---

## 7. ÉCRITURE — endpoint protégé contre saisie SQL manuelle

### 7.1 Option (a) — endpoint d'écriture protégé

Forme : `PUT /api/v1/ticker/{symbol}/halal`, corps validé par un modèle
Pydantic, derrière `SharedKeyMiddleware`, **non exposé en MCP**.

**Le précédent existe déjà et il est exactement celui-là.**
`PUT /api/v1/portfolio/dca/target` (`app/routes/portfolio.py:768-792`) écrit
une valeur saisie par l'utilisateur, et son docstring dit :

> « Hors MCP, à dessein. Les outils MCP sont en lecture seule par
> construction : un agent ne fixe pas l'objectif d'épargne de l'utilisateur. La
> lecture, elle, est exposée. »

C'est mot pour mot la propriété qu'exige la doctrine « les corrections de
données sont faites à la main par le product owner, jamais par un agent ni par
script ». **La garantie « aucun agent » est obtenue par l'absence d'outil MCP,
pas par la clé.** C'est le point qui décide.

Risques, sans les adoucir :

- **La clé partagée n'est pas un secret.** `app/middleware.py:9-14` :
  « le front est un SPA statique, donc la clé part dans le bundle — vérifié sur
  le bundle réellement servi en production, où elle apparaît en clair. C'est une
  gêne, pas un secret. Ne jamais la présenter comme une authentification. »
  Quiconque ouvre les devtools peut donc écrire un verdict halal.
- **La conséquence de cette exposition change de nature.** Écrire une cible DCA
  fausse produit un `gap_eur` faux ; écrire `COMPLIANT` sur un titre qui ne
  l'est pas produit un préjudice religieux. Le niveau d'exposition est le même,
  l'enjeu ne l'est pas — et il faut le dire plutôt que d'invoquer le précédent
  comme s'il réglait la question.
- La surface HTTP d'écriture du dépôt passe de 5 routes à 6.

### 7.2 Option (b) — saisie SQL manuelle, sans endpoint

Forme : le product owner ouvre une console Postgres Railway et fait
`INSERT`/`UPDATE` à la main.

Risques :

- **Aucune validation.** `COMPLAINT` au lieu de `COMPLIANT` est un verdict
  accepté par la base et servi par l'API comme un fait. Un ISIN sans clé de
  contrôle passe, alors que `is_valid_isin` existe précisément pour ça
  (`app/utils/isin.py:7-10` : « `US7672041008` avec deux chiffres intervertis
  passe toutes les autres gardes »).
- **`verified_at` devient une donnée saisie de plus.** Un `verified_at` tapé à
  la main peut être daté d'hier par confort — et toute la valeur du chantier
  repose sur la sincérité de cette date. Un horodatage serveur est le seul qui
  ne puisse pas être arrangé sans intention.
- **Aucun test possible.** Un chemin d'écriture qui n'est pas du code n'a pas de
  test ; l'invariant « trois états jamais confondus » ne serait vérifié que du
  côté lecture, en supposant que l'écriture est correcte.
- **Accès console requis à chaque saisie**, y compris depuis un téléphone un
  jour où le product owner veut vérifier un titre avant d'acheter. Le friction
  réel produit des saisies remises à plus tard, donc des lignes périmées.
- Le dépôt le déconseille déjà pour ce qui n'est pas une urgence : la seule
  écriture manuelle documentée est la migration d'une table peuplée, présentée
  comme un pis-aller de l'absence d'Alembic, pas comme un mode de saisie.

### 7.3 Recommandation

**Option (a), avec deux conditions non négociables — et une synthèse préférable
si le product owner l'accepte.**

L'argument de fond est une clarification de la doctrine : « les corrections de
données sont faites à la main » signifie **décidées par un humain**, pas
**tapées en SQL**. Les deux lectures divergent, et c'est le dépôt lui-même qui a
déjà tranché — la cible DCA est une donnée « SAISIE, pas une constante de
code », et elle se saisit par un PUT validé, hors MCP. Choisir (b) ici
reviendrait à traiter le statut halal comme moins digne de validation que la
cible d'épargne, ce qui est l'inverse de leurs importances respectives.

Les deux conditions sur (a) :

1. **Aucun outil MCP d'écriture.** Le compteur ne monte que d'un outil de
   **lecture**. C'est ce qui rend l'écriture inaccessible à un agent.
2. **Validation Pydantic stricte** : `verdict` dans un `Literal` à trois
   valeurs, `verified_source` non vide, `isin` passé par `is_valid_isin`,
   `verified_at` posé **par le serveur** et non accepté du client — un
   horodatage qu'on peut choisir n'est plus une preuve de fraîcheur.

**La synthèse, si elle est acceptable pour l'usage** : une option (c), un script
`python -m scripts.set_halal_status --symbol TMDX --verdict COMPLIANT
--source "..."`, obtient les mêmes validations que (a) avec **zéro surface HTTP
d'écriture**, et suit le patron `refresh_*` déjà en place dans le dépôt. Elle
est strictement supérieure à (a) sur la sécurité et strictement inférieure sur
l'ergonomie — elle exige un poste avec le dépôt et la `DATABASE_URL`. Le
critère de choix est donc uniquement : le product owner accepte-t-il de ne
saisir que depuis son poste ? Si oui, (c). Sinon, (a) avec ses deux conditions.

---

## 8. PÉRIMÈTRE CHIFFRÉ d'une éventuelle PR

### 8.1 Back — 6 fichiers de code + 3 fichiers de test épinglés

| fichier | nature | volume estimé |
|---|---|---|
| `app/db/models.py` | +1 classe `HalalStatus` + `to_dict` | ~55 lignes |
| `app/routes/halal.py` | **nouveau** — `GET /{symbol}` + `PUT /{symbol}` + modèle Pydantic + calcul des 3 états | ~140 lignes |
| `app/main.py` | +1 `include_router` | 1 ligne |
| `app/mcp_tools_ticker.py` | +1 outil de **lecture** `ticker_halal_status` + sa description | ~25 lignes |
| `tests/test_halal_status.py` | **nouveau** — les 3 états, l'enum, la péremption dérivée, la validation | ~150 lignes |
| `docs/phase0/halal_status_manuel.md` | ce document | — |

Fichiers de test à mettre à jour **obligatoirement** — le `CLAUDE.md` le
signale : « le compteur épinglé à mettre à jour dans trois fichiers de test ».
Vérifié :

```
tests/test_mcp_socle.py:248        assert len(names) == 42
tests/test_mcp_ticker_tools.py:119 assert len(names) == 42
tests/test_mcp_data_tools.py:61    assert len(names) == 42
tests/test_mcp_data_tools.py:62    assert len(set(names)) == 42
tests/test_mcp_data_tools.py:3,51  le chiffre 42 dans les docstrings
```

**Total back : 6 fichiers touchés + 3 fichiers de test épinglés = 9.**

### 8.2 Impact MCP — 42 → 43

Compte réel mesuré le 2026-09-07 par `grep -c "@server.tool()"` :

```
app/mcp_tools_data.py    18 outils
app/mcp_tools_ticker.py  23 outils
app/mcp_server.py         1 outil (health)
                        ────────
                         42
```

(Le `CLAUDE.md` dit « 39 outils … 23 ticker, 15 data » — chiffre périmé, le
code fait foi.)

**Faut-il un nouvel outil ? Oui, un seul, en lecture.**
`ticker_halal_status(symbol)` → **43**.

Pourquoi un outil dédié plutôt qu'un champ dans un outil existant :

- l'ajouter à `ticker_profile` ferait porter à une famille « forme dépendante de
  la source » un champ qui ne vient d'aucune source externe ;
- **l'ajouter à `portfolio_summary` coûterait un bump de `shape_version`** —
  le payload mesuré sert `"shape_version":"v9"`, et ajouter un champ à chaque
  ligne change le contrat. Ce serait 42 outils au lieu de 43, mais au prix d'un
  changement de forme sur l'endpoint le plus lu du dépôt.

Recommandation : **43 outils**, et le statut servi **aussi** dans
`portfolio_summary` seulement si le product owner veut la colonne au
portefeuille — auquel cas `SUMMARY_SHAPE_VERSION` passe v9 → v10, et c'est une
ligne de coût à assumer explicitement, pas un effet de bord.

### 8.3 Front — 5 fichiers (dépôt en lecture seule ici ; aucun n'a été touché)

| fichier | nature |
|---|---|
| `src/hooks/useTickerHalal.js` | **nouveau** — patron de `useTickerGovernance.js` |
| `src/components/ui/HalalBadge.jsx` | **nouveau** — 3 états visuellement distincts, imite le chip de `PortfolioPage.jsx:138` sans réutiliser `TrendBadge` |
| `src/components/ui/index.js` | +1 export |
| `src/components/ticker/TickerHeader.jsx` | insertion du chip en Zone 1, lignes 91-94 |
| `src/pages/PortfolioPage.jsx` | +1 entrée dans `positionColumns` (ligne 119) |

Optionnel, +1 : `src/components/dashboard/PositionCard.jsx:40-42` pour le
dashboard.

`src/lib/api.js` n'est pas comptabilisé séparément : à vérifier au moment de la
PR front, selon qu'il expose un client générique ou une fonction par endpoint.

**Total front : 5 fichiers, 6 avec le dashboard.**

### 8.4 Récapitulatif

| | fichiers |
|---|---:|
| back — code | 4 |
| back — tests neufs | 1 |
| back — tests épinglés à corriger | 3 |
| back — doc | 1 (ce fichier, déjà livré) |
| front | 5 à 6 |
| **total** | **14 à 15** |

Outils MCP : **42 → 43**. Endpoints de lecture nécessaires : **un seul**,
`GET /api/v1/ticker/{symbol}/halal`.

---

## 9. Faut-il faire ce chantier ? — l'abandon est un livrable valide

### 9.1 Les trois raisons d'abandonner, prises au sérieux

1. **Le rapport lignes-livrées / fichiers-touchés est mauvais.** 4 lignes
   ouvertes, 7 avec les closes, pour 14 à 15 fichiers. Aucun autre chantier du
   dépôt n'a ce ratio.
2. **Le verdict est déjà accessible au product owner.** Il a l'abonnement
   Musaffa. Le système n'apporte pas la réponse — il la recopie.
3. **Une redondance existe sur le papier** : `docs/phase0/brief_shariah_musaffa.md`
   décrit déjà une table `shariah_status` couvrant 54 421 symboles.

### 9.2 Pourquoi je ne recommande quand même pas l'abandon

Contre (3) — **la redondance est apparente, pas réelle.** Le brief est bloqué
sur un point juridique explicitement laissé au product owner (§9 : « Un agent ne
tranche pas ce point »), et il n'a produit aucune ligne de code en 18 jours.
Ce chantier-ci est la partie du même besoin qui ne dépend d'aucun arbitrage
juridique, et il a été conçu (§4.2) pour parler le même vocabulaire de verdict —
le jour où l'ingestion s'ouvre, elle remplit la même table, sans traduction et
sans migration.

Contre (2) — **la valeur livrée n'est pas le verdict, c'est sa date.** Musaffa
affiche un statut ; il n'affiche pas « tu as vérifié ça il y a 8 mois ». La
seule chose que ce chantier produit et qu'aucune source externe ne peut
produire, c'est la **mémoire datée de la vérification** du product owner, et le
signal de péremption qui va avec. Le §5.2 montre que cette mémoire n'est pas
décorative : TMDX est à 7,7 % de prix d'un seuil, et rien dans l'application ne
le dirait aujourd'hui.

Contre (1) — **le ratio se lit à l'envers.** Le dépôt compare déjà, à chaque
appel de `portfolio_benchmark`, la performance du portefeuille à celle d'un ETF
*MSCI World Islamic*. Il affirme donc une intention de conformité au niveau de
l'indice, tout en étant **entièrement muet** sur la conformité de ses propres
lignes. Cette asymétrie est le vrai défaut, et 15 fichiers pour la corriger est
un prix ordinaire.

### 9.3 Ce qui ferait basculer vers l'abandon

Pour être utile, ce rapport doit dire à quelle condition il se contredit. Deux :

- **si le product owner ne compte pas tenir la cadence de saisie.** Une table de
  statuts dont chaque ligne est périmée depuis 8 mois est pire qu'une absence de
  table : elle a l'air d'une réponse. Le test est simple et honnête — si la
  question « accepterais-tu de refaire 16 vérifications par an ? » reçoit un
  non, le chantier n'a pas de sens, et c'est un non parfaitement légitime.
- **si l'arbitrage juridique Musaffa se débloque à court terme.** Dans ce cas
  l'ingestion automatique couvre les 4 lignes en même temps que 54 417 autres,
  et la saisie manuelle devient une roue de secours plutôt qu'un mécanisme.
  Le modèle du §4 reste bon dans les deux mondes, mais l'ordre des chantiers
  change.

**Recommandation finale : faire le chantier, au périmètre du §8, à la condition
que le product owner confirme la cadence du §5.3.** C'est une question, et elle
lui revient — pas à un agent.

---

---

## 10. DÉCISIONS CLOSES — arrêtées après cette Phase 0, implémentées dans `feat/halal-status`

Ce qui précède est une **étude**, avec ses recommandations et ses options. Ce
qui suit est **tranché**, et ne se rediscute pas sans une nouvelle mesure.

Cette section vit ici parce que `.gitignore` le dit : « Décision actée :
`CLAUDE.md` reste à la racine et NON versionné. **La doctrine mesurée, elle,
vit dans `docs/phase0/`.** » Le `CLAUDE.md` local porte la même chose, mais il
ne part pas dans une PR — donc c'est ce fichier qui fait foi pour un relecteur.

### 10.1 La clé canonique est le symbole sous sa FORME PORTEFEUILLE

`AIXA`, jamais `AIXA.DE`. Celle que porte `transactions.ticker`. **Jamais
l'ISIN comme clé** — mesuré au §3.2 : `ticker_profile("AIXA")` rend 404 et le
profil yfinance d'`AIXA.DE` ne porte aucune clé `isin`. L'ISIN reste une
colonne d'audit, validée par `is_valid_isin`. Le coût — 16 des 17 lignes
AIXTRON de l'univers restent en « jamais vérifié » — est assumé et écrit au
§3.4 ; propager par heuristique de ticker reste interdit.

> **CORRECTION DU 07/09/2026.** La phrase « 16 des 17 lignes AIXTRON restent en
> jamais vérifié » suppose que `AIXA` soit l'une d'elles. Elle ne l'est pas :
> mesuré, `universe` ne porte aucune ligne de symbole `AIXA`. Le coût réel de
> la décision n'est pas 16 lignes non vérifiées sur 17, c'est que **la clé
> retenue n'est adossée à aucun référentiel de titres** — elle ne vit que dans
> `transactions`. La décision tient, sa justification change. Voir
> `docs/phase0/identite_symbole.md` §4, et la correction du §3.4 ci-dessus.

### 10.2 Péremption : 90 jours par défaut, SURCHARGEABLE PAR LIGNE

`valid_for_days` est une colonne, pas une constante. Justification mesurée au
§5.2 : le dénominateur du ratio de dette AAOIFI est la capitalisation, donc le
ratio bouge avec le prix à bilan inchangé — TMDX est à 7,7 % de baisse de cours
du seuil de 30 %, RIO et EOG à 141 % et 177 %. La durée réellement appliquée
est toujours servie dans le payload.

### 10.3 Écriture par SCRIPT LOCAL uniquement

`python -m scripts.set_halal_status`, à la main, par le product owner.
**Aucun endpoint d'écriture, aucun outil MCP d'écriture.** L'option (a) du §7.3
(un PUT hors MCP) a été écartée au profit de l'option (c) : la clé partagée
n'est pas un secret (`app/middleware.py`), et l'enjeu d'un verdict de
conformité religieuse ne se compare pas à celui d'une cible d'épargne. La
garantie « aucun agent » vient de l'absence d'outil MCP, pas d'un contrôle
d'accès.

### 10.4 Trois états, et le verdict est CONSERVÉ en péremption

Absence de ligne (`never_verified`) ≠ verdict frais (`verified`) ≠ verdict
périmé (`expired`). **Le verdict n'est jamais effacé ni remplacé par `null`
quand il périme** : `verdict is None` est équivalent à
`state == "never_verified"`, et un test verrouille cette équivalence. L'état
est dérivé à la lecture, jamais stocké.

### 10.5 Ce que la PR a ajouté au modèle du §4

- **`state: null` + `unavailable_reason: "store_unreachable"`** quand la base
  est injoignable. Ce n'est pas un quatrième état : les trois disent ce qu'on
  **sait**, celui-là dit qu'on n'a pas pu **regarder**. Le §4.3 ne le prévoyait
  pas, et sans lui une base tombée aurait servi « jamais vérifié » sur des
  titres dont la ligne existe.
- **La borne de fraîcheur est INCLUSE** : vérifié le 2026-09-07 avec 90 jours,
  le 2026-12-05 est encore frais, le 2026-12-06 ne l'est plus. Le §4.3 laissait
  le décalage d'un jour indéterminé.
- **`company`** est saisi en même temps que le verdict : la raison sociale au
  moment de la vérification est ce qui permet de repérer un symbole réattribué
  — le piège `GORO` déjà documenté côté FINRA.

### 10.6 Compteur MCP

42 → **43**. Un seul outil ajouté, `ticker_halal_status`, en **lecture**.
Compteur épinglé mis à jour dans les trois fichiers de test, et le compte
`ticker_` passe de 23 à 24.

## Annexe A — reproduire les mesures du §5.2

```python
rows = [
 ('RIO',   31.872, 2.5648222, 103.27,  61.72, 112.58),
 ('AIXA',  35.431, 4.036999,   35.57,  11.675, 62.66),
 ('EOG',   25.891, 2.394452,  145.19, 101.59, 153.67),
 ('TMDX', 167.496, 6.014706,   89.98,  60.105, 156.0),
]
for s, de, pb, p, lo, hi in rows:
    r = de / pb                      # dette / capitalisation, en %
    print(s, f'{r:.2f}%', f'{r*p/lo:.2f}%', f'{r*p/hi:.2f}%',
          f'seuil 30% au prix {p*r/30:.2f}')
```

Les six colonnes viennent de `ticker_ratios` (`debtToEquity`, `priceToBook`) et
de `ticker_profile` (`price`, `range`), sondés le 2026-09-07. Les re-sonder fera
bouger les nombres — c'est voulu, une mesure se date.

## Annexe B — outils MCP sondés, et ceux qui ne l'ont pas été

Sondés en lecture : `health`, `portfolio_summary`, `portfolio_dca`,
`ticker_profile` (RIO, AIXA, AIXA.DE, EOG, TMDX), `ticker_ratios` (RIO, EOG,
TMDX).

**Non sondés, et pourquoi** : `portfolio_transactions` — la table n'est pas
reconstructible et le rapport n'avait besoin d'aucun champ que
`portfolio_summary` ne serve déjà. `screener` — l'outil MCP n'expose pas le
paramètre `q`, donc il ne permet pas de vérifier qu'une ligne `AIXA` existe dans
`universe` ; l'affirmation du §3.4 s'appuie sur le commentaire
`app/routes/portfolio.py:73` (« Tickers réels de l'univers : `AIXA`, `BRK-B`,
`AIXA.DE` … ») et non sur une mesure. À vérifier au moment de la PR.
