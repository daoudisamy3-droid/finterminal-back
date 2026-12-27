# R104 — GH-11 à GH-31, les sujets GitHub : au plus cinq dépôts par page

Lot **P13-5**, libéré par la fermeture de R103 (`#1403`).

**Dix-sept pages de sujets GitHub**, plus deux à confirmer. La règle posée par
l'artefact : **au plus les CINQ dépôts les plus utiles de chaque page, quel que
soit leur nombre d'étoiles** — « étoiles ≠ utilité ».

## Ce que le protocole V2 de la veille impose, et que ce lot suit

1. **Tri rapide d'abord**, vu le volume : pour chaque dépôt, **légende et
   description seulement**, puis une étiquette parmi **dépôt ou outil**, **notion
   ou cours**, **doublon** ou **sans intérêt**. **Seuls les deux premiers passent
   à l'analyse complète.**
2. L'analyse complète, elle, suit la doctrine des trois outils : **Gitingest en
   CLI** (hors de l'environnement du back, avec `PYTHONUTF8=1`), **GitDiagram**,
   **fiche d'identité `gh api`** — licence, dernier commit de la branche
   principale, archivé ou non.

**Et les trois signalements obligatoires** : licence absente (= tous droits
réservés, idée seulement), AGPL (idée seulement), dépendance à une clé ou un
service payant, données ou API imposées par défaut.

## Critères, posés le 2026-12-27 AVANT toute lecture

### C1 — les deux sujets `marketing-*` portent sur le marketing

**Prédiction réfutable : `marketing-analysis` et `marketing-analytics` ne portent
pas sur les marchés financiers et sont à écarter.** C'est l'hypothèse que la
veille a écrite ; je la vérifie au lieu de la recopier. Réfutable : il suffit
qu'un dépôt de ces pages serve une donnée de marché.

### C2 — la MAJORITÉ des dix-sept pages ne rendra AUCUN dépôt retenu

**Prédiction réfutable : plus de la moitié des pages rendront zéro dépôt digne
d'une analyse complète.** Raison posée d'avance : ce sont des étiquettes
génériques de génie logiciel (`real-time-analytics`, `realtimedatabase`,
`sql-analytics`), pas des étiquettes de finance. Réfutable en comptant les pages
qui rendent au moins un dépôt retenu.

### C3 — la famille « temps réel » rend ZÉRO, pour une raison de FOND

**Prédiction réfutable : les cinq sujets de temps réel** —
`real-time-analytics`, `sp500-real-time-data`, `real-time-data`,
`real-time-forex-data`, `realtimedatabase` — **ne rendent aucun dépôt retenu**,
parce que l'horizon du terminal est de **3 à 10 ans**. C'est la même raison qui a
fait écarter Quincy Data et le temps réel de Databento dans cette même feuille.
Réfutable : un dépôt de ces pages peut servir un **historique** profond sous une
étiquette de temps réel.

## La règle de méthode, écrite avant de mesurer

**UNE ÉTIQUETTE DE SUJET N'EST PAS UNE MESURE DE CONTENU.**

C'est la forme que prend ici le défaut que ce dépôt a payé cinq fois en un mois :
*une ressemblance de surface tenue pour une mesure*. Un dépôt étiqueté
`market-data` peut ne servir aucune donnée de marché, et un dépôt étiqueté
`realtimedatabase` peut porter vingt ans d'historique. Donc **le tri rapide se
fait sur la description et la fiche d'identité, jamais sur le nom du sujet**, et
**un dépôt n'est retenu qu'après lecture**.

Et les limites posées d'avance :

- **Aucun code d'un dépôt ingéré n'est exécuté**, jamais.
- **Aucune installation dans l'environnement du back.**
- **Rien n'est repris d'un dépôt sans licence ou sous AGPL** : idée seulement, et
  le signalement est écrit.

---

## Résultats, mesurés le 2026-12-27

### Les dix-neuf pages, comptées

`gh api search/repositories` sur chaque étiquette, **6 696 dépôts au total** :

| Sujet | Dépôts | Retenus | Sujet | Dépôts | Retenus |
| --- | ---: | ---: | --- | ---: | ---: |
| `market-data` | 4 090 | **4** | `forex-api` | 275 | **2** |
| `market-data-analysis` | 16 | 0 | `real-time-forex-data` | **0** | 0 |
| `real-time-analytics` | 679 | 0 | `forex-data` | 104 | **1** |
| `sp500-real-time-data` | 15 | 0 | `data-analysis-sql` | 133 | 0 |
| `real-time-data` | 872 | 0 | `sql-analysis` | 145 | 0 |
| `stocks-data` | 41 | **1** | `sql-analytics` | 96 | 0 |
| `stockmarketanalysis` | 21 | 0 | `sql-data-analysis` | 67 | 0 |
| `realtimedatabase` | 28 | 0 | `financial-mathematics` | 92 | **2** |
| `forex-dashboard` | **1** | 0 | `marketing-analysis` | 47 | 0 |
| | | | `marketing-analytics` | 3 284 | **1** |

Deux pages ne sont pas des pages : **`real-time-forex-data` ne contient aucun
dépôt** — l'étiquette est vide, la coquille corrigée menait à du vide — et
**`forex-dashboard` en contient UN**, à trois étoiles, marqué « BETA · WIP ».

### C2 — confirmé

**Treize des dix-neuf pages rendent zéro dépôt retenu, soit 68 %.** La prédiction
« plus de la moitié » tient.

### C3 — confirmé, cinq sur cinq

Les cinq sujets de temps réel rendent **zéro**. Et la mesure dit *pourquoi*, ce
que la prédiction ne faisait que supposer :

- `real-time-analytics` (679) est peuplé de **moteurs OLAP de serveur** —
  QuestDB, StarRocks, ParadeDB (**AGPL**), Apache Pinot, Paimon, Fluss — plus du
  hors-sujet franc (suivi d'objets par caméra, traçage de contrats
  intelligents). Rien qui serve une donnée de marché.
- `realtimedatabase` (28) est **entièrement du Firebase** : un tableau de tâches,
  une application de café, un carnet de contacts, un jumeau numérique de robot
  suiveur de ligne. **Zéro finance.**
- `sp500-real-time-data` (15) et `real-time-data` : de la prévision par
  apprentissage automatique, sans licence, arrêtée en 2020-2022.

`realtimedatabase` est la démonstration la plus nette de la règle du lot : c'est
une étiquette **Firebase**, et le mot « database » ne dit rien du contenu.

### C1 — la prémisse tient, la CONCLUSION est réfutée

Les deux sujets `marketing-*` portent bien sur le marketing : CRM, bibliothèques
de publicités, données clients, modélisation d'uplift. Une recherche par mot-clé
y annonçait 2 et 186 dépôts contenant « stock », « equity », « portfolio » ou
« trading » — **vérification faite, ce sont des « portfolio » au sens de
portfolio de CV**, pas de portefeuille. La prémisse est donc exacte.

**Mais la conclusion que la veille en tirait — « probablement écartés » — aurait
coûté la meilleure trouvaille des dix-neuf pages.**

### La trouvaille : `igerber/diff-diff`

| Fiche d'identité | |
| --- | --- |
| Licence | **MIT** |
| Archivé | non |
| Étoiles | 420 |
| Dernier commit | **2026-12-27** (le jour même de la mesure) |
| État déclaré | `Development Status :: 5 - Production/Stable` |
| DOI | Zenodo `10.5281/zenodo.19646175` |
| Étiquettes | `event-study`, `econometrics`, `synthetic-control`, `parallel-trends`, `staggered-adoption`, `sensitivity-analysis`, `honest-did`, `callaway-santanna` |

**Dépendances d'exécution : trois.** `numpy>=1.23.2`, `pandas>=2.2.2`,
`scipy>=1.10`. Nos épingles : **numpy 2.5.2, pandas 3.0.5, scipy 1.18.0** — les
trois planchers sont franchis. Résolution à sec sous nos épingles exactes :

```
Requirement already satisfied: numpy>=1.23.2 ... (2.5.2)
Requirement already satisfied: pandas>=2.2.2 ... (3.0.5)
Requirement already satisfied: scipy>=1.10 ... (1.18.0)
Would install diff-diff-4.3.0
```

**Un seul paquet, zéro dépendance nouvelle.** C'est le meilleur résultat jamais
mesuré pour une bibliothèque candidate de ce dépôt : `empyrical` doublait le
moteur de risque, `Riskfolio-Lib` demandait 15 dépendances, `alphalens` 24
paquets, et LEAN 288. Celle-ci en demande **zéro**.

### Et pourtant : ce qu'elle ne remplace PAS

**La différence des différences exige un groupe traité ET un groupe témoin.**
Notre `app/services/event_study.py` mesure un titre autour de **ses propres**
dates de résultats : il n'y a pas de témoin non traité, puisque toute société
publie ses résultats. Notre méthode est le **modèle de marché** — alpha et bêta
estimés par moindres carrés sur 120 séances finissant à -11, rendement anormal
de -1 à +1, écart-type pris sur les résidus.

Les deux répondent à la même question par des **stratégies d'identification
différentes**, et la nôtre n'est pas remplaçable par la sienne telle quelle.

**Deux de ses composants, en revanche, portent sur un vrai manque du nôtre :**

1. **Le contrôle de tendance parallèle.** `diff_diff.pretrends` implémente le
   test de puissance de Roth (2022). Notre module **ne sert aucun diagnostic
   d'ajustement** : la charge utile porte `beta` et `residual_sd_pct`, et
   **ni R², ni test de tendance avant événement** — `grep -nE "r2|pretrend|
   parallel"` sur `event_study.py` ne rend que les lignes de `beta` et de
   `sigma`. Un titre peu corrélé à l'indice reçoit donc un bêta dénué de sens et
   un sigma énorme, **et rien ne le signale**.
2. **Le contrôle synthétique.** Construire le contrefactuel à partir des pairs
   pondérés plutôt que de l'indice. Nous avons déjà `ticker_peers`.

**Je le mesure, je ne le décide pas.** Ajouter un diagnostic d'ajustement à
`/event-study` serait un lot, pas une conclusion de celui-ci.

### Les autres retenus, et leur état

| Dépôt | Licence | Dernier commit | Pourquoi retenu |
| --- | --- | --- | --- |
| `atilaahmettaner/tradingmcp` | MIT | 2026-12-06 | **Un serveur MCP d'analyse de marché** : à comparer au nôtre, 5 434 étoiles |
| `tickerdb/tickerdb-mcp` | MIT | 2026-12-23 | Fondamentaux **datés au dépôt** (« point-in-time ») — exactement l'objet de **D7** |
| `fawazahmed0/exchange-api` | **CC0-1.0** | 2026-12-26 | Taux de change, 200+ devises — **couvrirait le GBp de `RIO.L`**, que `BOOK_CURRENCIES` laisse dehors (R100) |
| `OpenByteInc/QuantDinger` | Apache-2.0 | 2026-12-26 | 14 694 étoiles, auto-hébergé, à passer à la grille P0 |
| `Mathieu2301/TickWire` | ISC | 2026-12-22 | Boîte à outils de données de marché — **TypeScript**, donc matière pour le front |
| `pawelkn/xapi-python` | MIT | 2025-08-26 | L'API xStation5 de **XTB**, le courtier de Daoudi — **mais ARCHIVÉ** |

### Les signalements obligatoires

- **AGPL — idée seulement, aucun code repris** : `cantaro86/Financial-Models-Numerical-Methods`
  (7 789 étoiles, la plus grosse prise de `financial-mathematics`),
  `patrick-t98/quantitative-finance-notebooks`, et `paradedb/paradedb`.
- **Licence absente = tous droits réservés, idée seulement** : la majorité des
  dépôts des pages SQL et de `sp500-real-time-data`, dont
  `oxylabs/how-to-scrape-google-finance` (1 387 étoiles) — qui **moissonne**
  Google Finance par-dessus le marché.
- **Licence non déclarée au sens SPDX (`NOASSERTION`)** : `mplfinance`
  (arrêté en 2024-08), `dukascopy-node`, `slowql`, `xapi-node`.
- **Clé ou abonnement payant** : AllTick, Infoway, Polygon, Oanda, Databento.
- **REFUS NET, et c'est la règle qui le dit** : `usmanch96/quotex-historical-data`
  annonce lui-même **« bypasses the 199-candle limit »**. Contourner la limite
  d'un fournisseur est interdit dans ce dépôt, quelle que soit l'utilité du
  résultat. **Non retenu, et la raison est écrite pour qu'on ne le repropose
  pas.**
- **Hors périmètre par le marché couvert** : les dépôts d'actions A chinoises
  (`a-stock-data`, `adata`, `free-stockdb`) et indiennes (`Indistocks`,
  `Indian-Stock-Market-API`).
- **Crypto** : `ccxt` (45 387 étoiles, la plus grosse prise de `market-data`) est
  écarté sur le fond, pas sur la qualité.

### Ce que ce lot a appris, et qu'il faut garder

**Une étiquette de sujet n'est pas une mesure de contenu — et le coût de la
confondre se compte dans les deux sens.**

- Dans un sens : `realtimedatabase` promet une base de données temps réel et
  livre des tutoriels Firebase ; `market-data` promet de la donnée de marché et
  livre d'abord du crypto.
- **Dans l'autre, plus grave : `marketing-analytics` promettait du marketing et
  cachait la seule bibliothèque d'économétrie MIT, à trois dépendances déjà
  satisfaites, mise à jour le jour même.** Elle n'a été trouvée que parce que la
  page a été ouverte au lieu d'être écartée sur son nom.

La veille avait écrit la bonne prémisse et en avait tiré la mauvaise
conclusion. **Vérifier la prémisse ne suffit pas : il faut vérifier ce qu'on en
déduit.**
