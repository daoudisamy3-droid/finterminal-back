# Phase 0 de R31 — une fiche synthèse d'une page : ce qui est déjà servi, ce qu'elle coûte

Feuille : « Fiche synthèse d'une page (profil, valorisation, qualité, risques) »,
Fiche ticker › Vue d'ensemble, P3, calcul interne, source « méthode Forage ».
Rejouable par `python -m scripts.measure_fiche_synthese`.

**Ce document est d'abord un protocole.** Les §1 à §4 sont commités et poussés
avant la moindre lecture d'un payload ; les résultats vont au §5, la décision
au §6.

## 0. La question

Une fiche synthèse (« tear sheet ») ne calcule rien : elle **choisit** des
chiffres déjà servis et les met sur une page. Elle n'a donc de sens que si
(a) les rubriques qu'elle promet sont réellement servies sur les titres de
Daoudi, hors US compris, et (b) la sélection est beaucoup plus légère que les
réponses entières qu'un agent MCP devrait lire pour la composer lui-même —
`ticker_quality` seul pèse jusqu'à 169 Ko (`app/mcp_tools_batch.py`).

La source de la feuille, « méthode Forage », n'est pas un document publié : les
simulations J.P. Morgan sur Forage demandent un profil de société en
graphiques portant **les chiffres financiers clés, la valorisation et les
actionnaires** (description publique de la simulation, theforage.com, et
comptes rendus de participants ; aucune page citable). On ne transcrit donc
aucune méthode : les rubriques sont celles du titre de la feuille, plus les
« actionnaires » et la « valorisation indicative » de Forage.

## 1. Le panel

Six cotations, mêlant US, ADR et hors US : **RIO, AIXA.DE, EOG, NVO, CRWD, TTAN**.
Lues par le MCP FinTerminal de production (`tickers_batch`, ou l'outil par
titre quand le lot n'est pas permis), à une date unique écrite au §5.

## 2. Les rubriques et leurs concepts — fixés avant la lecture

| Rubrique | Concepts |
|---|---|
| identité | nom, secteur, pays, devise de cotation, place |
| cours | dernier cours, capitalisation, plus haut 52 semaines, plus bas 52 semaines |
| valorisation | P/E historique, P/E prévisionnel, P/B, EV/EBITDA, rendement du dividende |
| qualité | ROIC, couverture des intérêts, dette nette / EBITDA, score de Piotroski, Z d'Altman |
| risque | volatilité annualisée 1 an, bêta, perte maximale depuis un sommet |
| consensus et actionnaires | objectif de cours moyen, nombre d'analystes, part des institutions, part des initiés |

26 concepts. Pour chacun, le §5 nomme l'outil MCP et le chemin du champ qui le
porte (relevés sur les payloads : ce sont des noms, pas des choix qui touchent
un critère). Un concept que **aucun** outil ne sert est noté `non_servi` — il
ne sera jamais recalculé par la fiche.

## 3. Les critères — fixés avant la lecture

- **C1 — couverture.** Une rubrique est *servie* sur un titre si au moins la
  moitié de ses concepts y sont non nuls (`null`, `""`, absent = nul ; `0`
  est une valeur). C1 passe si **chaque** rubrique est servie sur au moins
  **5 titres sur 6**. Une rubrique servie sur **2 titres ou moins** sort de la
  fiche ; entre les deux, elle reste avec ses `null` nommés.
- **C2 — poids.** La sélection d'un titre (valeurs, plus pour chaque concept
  l'outil et le chemin d'origine), au format servi (JSON compact), pèse au plus
  **10 240 octets** sur chaque titre. Rapporté à la somme des réponses entières
  des outils lus pour la composer, quand le client MCP les a enregistrées.
- **C3 — une seule source par concept.** Un concept servi par deux outils
  (la capitalisation, le P/E…) est comparé : un écart relatif au-dessus de
  **1 %** sur un titre oblige R31-1 à nommer UNE source pour ce concept, écrite
  ici. Ce n'est pas un critère d'échec, c'est une règle à poser.
- **C4 — nombre d'outils.** Le nombre d'outils distincts qu'il faut lire pour
  composer une fiche. Au-dessus de **8**, le coût à froid de la composition se
  mesure en R31-1 avant toute route.

## 4. La décision, écrite d'avance

- **A** — C1 et C2 passent : R31-1 sert la fiche par une route et un outil MCP
  qui **composent dans le processus** les fonctions déjà servies, sans
  recalcul, chaque valeur avec son outil d'origine ; R31-2 l'affiche.
- **B** — C2 passe et C1 tombe sur une ou deux rubriques : comme A, les
  rubriques sous le seuil retirées ou servies avec leurs `null` nommés selon
  la règle de C1.
- **C** — moins de trois rubriques survivent, ou C2 tombe : la feuille est
  écartée, le motif écrit ; l'agent garde `tickers_batch` et les outils par
  titre.

Aucun verdict : la fiche n'additionne pas les rubriques en une note, ne colore
rien en « bon » ou « mauvais », et ne dit rien d'un achat.

## 5. Résultats

Lu le **2026-11-17 entre 05:15 et 05:20 UTC** par le MCP de production, après
le commit du protocole (`954b724`). Valeurs figées dans
`docs/phase0/fiche-synthese-gel.json` : `ticker_risk_metrics` relu dans la
réponse enregistrée par le client, les sept autres outils recopiés des
réponses arrivées en ligne (`mesures/gel_r31.py`, brouillon hors dépôt). Le
script rend `docs/phase0/fiche-synthese.json`.

### 5.1 Où vit chaque concept

| Rubrique | Outil | Champs |
|---|---|---|
| identité | `ticker_profile` | `companyName` / `longName`, `sector`, `country`, `currency`, `exchange` / `fullExchangeName` — **la forme dépend de la source** (FMP sur 5 titres, `.info` sur AIXA.DE) |
| cours | `ticker_quote` | `price`, `marketCap`, `yearHigh`, `yearLow` |
| valorisation | `ticker_ratios` | `trailingPE`, `forwardPE`, `priceToBook`, `enterpriseToEbitda`, `dividendYield` |
| qualité | `ticker_quality(years=1)` | `roic`, `solvency.interest_coverage`, `solvency.net_debt_to_ebitda`, `piotroski.score` (avec `criteria_evaluated`), `altman.z_double_prime` (le Z d'origine n'est servi sur aucun des six) |
| risque | `ticker_volatility`, `ticker_risk_metrics` | `garch.volatility.annualized_pct` ; bêta `regression.daily` ou `weekly` (hebdomadaire quand `close_time_mismatch`, règle de l'outil) ; `drawdown.max_drawdown_pct` |
| consensus et actionnaires | `ticker_price_target`, `ticker_holders`, `ticker_profile` | `targetConsensus`, `numberOfAnalystOpinions` ; `aggregate.institutional_ownership_pct` ; `heldPercentInsiders` (chemin `.info` seulement) |

### 5.2 C1 — couverture : **passe**, six rubriques sur six

| Rubrique | Servie sur | Concepts nuls |
|---|---|---|
| identité | 6/6 | aucun |
| cours | 6/6 | aucun |
| valorisation | **5/6** | NVO : les cinq, retenus par `currency_check` (cotation USD, comptes DKK — dette D13, voulu) ; TTAN : P/E historique absent (pertes) |
| qualité | 6/6 | ROIC nul sur 4 titres (`current_debt_not_reported`, `current_debt_components_without_total`, `tax_rate_undefined…`) ; EOG : Z′′ nul (`liabilities[2025]` manquant) ; RIO : couverture des intérêts nulle |
| risque | 6/6 | TTAN : volatilité GARCH en 404 (482 séances pour 1 000) |
| consensus et actionnaires | 6/6 | **part des initiés nulle sur 5 titres sur 6** : seul le chemin `.info` (AIXA.DE, 1,6 %) la porte, le profil FMP ne la sert pas |

Trois concepts ne sont nuls nulle part par hasard : ils ont chacun une raison
servie par leur outil, que la fiche devra relayer, jamais remplacer.

### 5.3 C2 — poids : **passe**

La sélection pèse **2 424 à 2 470 octets** par titre, outil et chemin de
chaque concept compris (plafond du protocole : 10 240). La seule réponse
entière relevée au format servi, `ticker_risk_metrics`, pèse à elle seule
**10 729 à 25 708 octets** — dix fois la fiche — pour trois concepts sur
26. `ticker_quality(years=1)` est arrivée en ligne : taille non relevée
(`definitions` et `input_tags` y sont servis entiers quel que soit `years`).

### 5.4 C3 — une seule source par concept : **trois règles à poser**

- **Cours et capitalisation** : le profil FMP sert un cours d'une autre
  séance que `ticker_quote` — **EOG +1,83 %** (158,32 contre 155,47), **TTAN
  +3,36 %** (85,41 contre 82,63) ; RIO 0,84 %. Règle : cours et
  capitalisation se lisent sur `ticker_quote` seul, avec son `priced_at`.
- **Bêta** : trois bêtas servis ne mesurent pas la même chose. Celui de
  `ticker_risk_metrics` est régressé sur un indice NOMMÉ (^FTSE pour RIO en
  hebdomadaire, ^GDAXI, ^GSPC) ; celui de `ticker_ratios` et du profil est
  celui de Yahoo ou de FMP, indice et fenêtre non dits. Écarts de **30 à
  49 %** sur cinq titres, **97 %** sur TTAN (FMP 0,025 contre 0,813). Règle :
  seul le bêta de `ticker_risk_metrics`, avec son indice et sa fréquence.
- **Volatilité** : le seul chiffre servi est une volatilité **GARCH à un
  jour, annualisée** — pas une volatilité réalisée sur un an. La fiche la
  sert sous ce nom (`nature`), jamais sous « volatilité 1 an ».

### 5.5 C4 — nombre d'outils : **8**, au seuil

`ticker_profile`, `ticker_quote`, `ticker_ratios`, `ticker_quality`,
`ticker_volatility`, `ticker_risk_metrics`, `ticker_price_target`,
`ticker_holders`. Pas au-dessus de 8 : le coût à froid n'est pas une
condition préalable, mais R31-1 le relève (les huit lectures sont
indépendantes et peuvent partir en parallèle).

### 5.6 Trouvé au passage

- **TTAN : 106,6 % d'institutions** (`institutional_ownership_pct`, Yahoo) —
  au-dessus de 100 %, comme le flottant de RIO à 114 % au lot R9. Servi tel
  quel, jamais borné ; la fiche le relaie avec sa source.
- `ticker_quality(years=1)` sert `definitions` et `input_tags` entiers : un
  exercice coûte presque autant qu'un historique court en en-tête.

## 6. Décision

**A**, appliquée telle qu'écrite au §4 : C1 et C2 passent.

- **R31-1 (back)** : `GET /api/v1/ticker/{symbol}/tear-sheet` et l'outil MCP
  `ticker_tear_sheet`, qui **appellent dans le processus** les huit fonctions
  de service déjà servies, sans aucun recalcul, et rendent par concept
  `value`, `tool`, `path`, plus la raison servie quand la valeur est nulle.
  Les trois règles du §5.4 s'y appliquent. Un outil indisponible ne fait
  tomber que ses concepts, nommés. Coût à froid relevé avant le merge.
- **R31-2 (front)** : la fiche dans la Vue d'ensemble, sans note globale ni
  couleur de jugement.

## 7. R31-1 — le coût à froid, protocole écrit avant le passage

`python -m scripts.measure_fiche_synthese_cout` : l'application tourne dans le
processus du script (`TestClient`), **sans Redis** — chaque lecture est froide
par construction —, et `GET /tear-sheet` est appelé une fois par titre du
panel du §1. **Critère fixé d'avance, celui du lot 10c-1b : froid ≤ 10 s par
titre.** Le poste n'a ni clé FMP ni contact SEC : la mesure borne
l'enchaînement réel (huit routes rappelées par le transport ASGI, en
parallèle), pas le coût des sources de production. Résultats au §8.

## 8. R31-1 — résultats

Passé le 2026-11-17 à 05:37 UTC, après le commit du protocole (`04e7032`) ;
`docs/phase0/fiche-synthese-cout.json`.

- **Critère tenu : 7,47 s au pire** (RIO, premier appel du processus : imports
  et sessions à froid compris), puis **0,45 à 0,82 s** par titre. Les six
  répondent 200.
- **Un outil muet ne fait tomber que ses concepts, vérifié sur le réel** : sans
  contact SEC, `/quality` échoue sur les cinq titres US (5 concepts nuls,
  `tool_unavailable`, statut relayé dans `tools`) et TTAN perd en plus sa
  volatilité (404 `out_of_coverage`, 482 séances) — le reste de la fiche est
  servi. AIXA.DE, qui passe par le chemin yfinance de `/quality`, sert 25
  concepts sur 26 (ROIC nul, `current_debt_not_reported`).
- **Poids servi : 5,3 à 5,8 Ko** par fiche, contre 2,4 Ko pour la seule
  sélection du §5.3 : l'enveloppe ajoute les règles, l'avertissement, le
  statut des huit outils et, par concept, la source, la raison et l'unité. Sous
  le plafond de 10 240 octets du protocole.
- **Unité de `insiders_pct`** : la route sert `heldPercentInsiders` tel que
  Yahoo le donne, en **fraction** (AIXA.DE 0,01598). Le gel du §5 l'avait
  recopié multiplié par 100 (1,598) ; la fiche ne convertit rien et le dit
  (`unit: fraction`).

## 9. D40 — les refus nommés que la fiche reçoit (protocole écrit avant la lecture)

La fiche range tout non-200 sous `tool_unavailable`, y compris un refus que
l'outil a nommé (§8 : TTAN, `out_of_coverage`). Avant de relayer l'étiquette :
quelles réponses autres que 200 les huit routes rendent-elles réellement ?

- **Panel**, par une règle : les lignes détenues (`portfolio_summary`) et la
  watchlist (`watchlist`), toutes.
- **Lecture** : `ticker_tear_sheet` au MCP de production ; son bloc `tools`
  relaie `http_status`, `error` et `detail` de chacun des huit outils.
- **Règle candidate** : un **404 portant une étiquette** devient la raison de
  ses concepts et sort de `tools_unavailable` ; tout le reste (sans étiquette,
  autre statut, délai) reste `tool_unavailable`.
- **Critère** : chaque 404 étiqueté du panel dit un manque durable (historique
  ou couverture) dans son `detail`, et aucune étiquette n'accompagne un 5xx.
  Un seul 404 étiqueté passager, et la règle tombe.

### 9.1 Résultat et décision

Lu le **2026-11-27 à 05:59 UTC**, après le commit du protocole. Figé dans
`fiche-synthese-refus.json`, rejoué par
`python -m scripts.measure_fiche_synthese_refus`.

- 6 lignes détenues et 7 titres suivis, soit 12 symboles distincts : **11
  fiches, 88 réponses d'outils**. `AIXA` (détenue sous cette forme) n'a pas de
  fiche du tout : 404 nu du profil, hors de D40.
- **3 non-200**, tous `ticker_volatility` en 404 `out_of_coverage` : TTAN (489
  séances pour 1 000), 6525.T (751), NAVN (269). Aucun 5xx étiqueté, aucun 404
  étiqueté passager. **Critère tenu.**
- **La décision du §6-§8 change.** `tool_unavailable` couvrait ce refus parce
  que la fiche ne connaissait que « 200 ou pas ». Le front le lit « l'outil qui
  sert ce chiffre n'a pas répondu » : un manque qui durera des années se lisait
  comme une panne passagère, et invitait à recharger. La règle candidate est
  appliquée telle qu'écrite ; `shape_version` passe à 2.
- **Non mesuré** : `entity_without_xbrl_facts`, l'autre 404 étiqueté du dépôt,
  n'est pas sorti sur ce panel. Il suit la même règle : le manque est durable
  par construction (`app/main.py`).
