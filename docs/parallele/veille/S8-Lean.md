# S8 — QuantConnect/Lean

## Fiche d'identité (`gh api`, mesuré le 2026-12-15)

| Champ | Valeur mesurée |
|---|---|
| Dépôt | `QuantConnect/Lean` |
| Licence | **Apache-2.0** (vérifié dans `LICENSE` ingéré : « Apache License Version 2.0, January 2004 ») |
| Archivé | non |
| Étoiles | 23 035 |
| Taille | **590 227 Ko** (≈ 577 Mo) |
| Langage | C# |
| Issues ouvertes | 386 |
| **Dernier commit `master`** | **2026-12-14T17:17:23Z** (la veille) |
| CI | 2 500 exécutions ; dernière = `Report Generator Tests` / **success** / 2026-12-14T17:17:28Z |
| Cible .NET | `QuantConnect.Lean.sln` → **`net10.0`** |

Gitingest (deux passes ciblées, le dépôt est trop gros pour une passe entière) :
`-i "README.md" -i "LICENSE" -i "Common/Brokerages/*.cs" -i "Common/Securities/SecurityPortfolioManager.cs" -i "Algorithm.Python/*.py"` → 457 fichiers, 418,5k tokens ;
puis `-i "Readme.md" -i "*.sln" -i "requirements.txt" -i "DockerfileLeanFoundation"` → 2 fichiers, 11,4k tokens.

## Ce qu'il fait vraiment

Moteur de backtest et d'exécution **événementiel, écrit en C#**, qui exécute des stratégies Python via Python.NET à l'intérieur du processus .NET. C'est le moteur le plus complet des neuf sur le fond financier. Occurrences comptées dans les 418,5k tokens d'`Algorithm.Python/` :

| Fonction | Occurrences |
|---|---|
| `DataNormalizationMode` (brut / ajusté / rendement total) | 38 |
| `Split` | 29 |
| `CoarseFundamental` (sélection d'univers sur fondamentaux) | 18 |
| `SetAccountCurrency` | 15 |
| `Dividend` | 12 |
| `AddUniverse` | 8 |
| `SetBrokerageModel` | 1 |

La sélection d'univers est un composant de premier plan (`Engine/DataFeeds/UniverseSelection.cs`), les modèles de frais sont remplaçables par courtier (`Brokerages/`), le registre de trésorerie est multi-devises (`SetAccountCurrency`, `CashBook`).

## Schéma (GitDiagram, `https://gitdiagram.com/QuantConnect/Lean`)

Obtenu. Cinq groupes : *Engine runtime* (`Engine/Engine.cs`, `LeanEngineAlgorithmHandlers.cs`) — *Market data* (`UniverseSelection.cs`, `DataManager.cs`, `SubscriptionManager.cs`, `Engine/DataFeeds`, `BaseData.cs`, `Engine/HistoricalData`) — *Strategy and state* (`IAlgorithm.cs`, `Security.cs`, `Symbol.cs`, `SecurityPortfolioManager.cs`) — *Trading execution* (`BrokerageTransactionHandler.cs`, `BrokerageSetupHandler.cs`, `Brokerages/`) — *Platform services* (**`Api/Api.cs` → QuantConnect API**, `Config.cs`, `Engine/Results`, `NotificationManager.cs`).
Recoupé : le nœud `Api/Api.cs` est la porte vers le service QuantConnect, ce qui confirme le modèle open-core.
*Mesure HTTP non disponible* (l'outil ne rend ni code, ni octets, ni `content-type`).

## Les trois portes

- **Porte A — Accès : OUVERTE, avec la part payante écrite.** Le moteur est gratuit et complet sous Apache-2.0. Ce qui est vendu : (1) la **QuantConnect Data Library** (les données de marché au format LEAN), (2) le **cloud QuantConnect** (backtests hébergés, `Api/Api.cs`). La partie libre **suffit seule** à condition de produire nous-mêmes les données au format LEAN — un fichier zip par titre et par jour, plus les fichiers de facteurs (`factor_files`) et la carte des symboles (`map_files`) qui sont précisément ce qui porte dividendes, divisions et changements de ticker. Aucune carte bancaire n'est exigée pour utiliser le moteur local.
- **Porte B — Utilité : OUVERTE.** Il répond à toutes les cases de fond de S8.
- **Porte C — Licence : OUVERTE.** Apache-2.0.

## Note sur 20

| Critère | Note | Mesure |
|---|---|---|
| Utilité | **5**/5 | Univers point-in-time (`AddUniverse` + `CoarseFundamental`, 26 occurrences cumulées), dividendes et divisions (41 occurrences), multi-devises (`SetAccountCurrency`, 15), frais par courtier (`Brokerages/`, `SetBrokerageModel`), rééquilibrage, mesures de performance (`Engine/Results`, générateur de rapport testé en CI). |
| Licence | **3**/3 | Apache-2.0. |
| Poids des dépendances | **0**/3 | **Critère décisif, mesuré dans `DockerfileLeanFoundation`** : `dotnet-sdk-10.0` (l. 418), `Miniconda3-py311_24.9.2`, **Oracle JDK 17**, et **288 paquets pip épinglés** — dont `tensorflow==2.19.1`, `torch==2.8.0`, `keras==3.13.0`, `jupyterlab==4.6.6`, `ipywidgets==8.1.9`, `transformers==5.25.0`, `stable-baselines3==2.9.2`, `numba-cuda[cu12]==0.14.1`, `plotly==7.2.0`, `fastai==2.8.12`, `pymc==5.25.1`. C'est exactement ce que le critère met à zéro : « une pile de tracé, de notebook ou **un runtime .NET** dans l'image qui sert les requêtes ». Et le back ne peut pas l'importer : LEAN n'est pas une bibliothèque Python, c'est un processus .NET qui héberge Python. |
| Maintenance | **2**/2 | Commit 2026-12-14T17:17:23Z. |
| Tests et CI | **2**/2 | 2 500 exécutions, dernière success 2026-12-14. |
| Provenance | **2**/2 | QuantConnect (société), 23 035 étoiles, pas un fork. |
| Doublon avec l'existant | **2**/2 | Rien d'équivalent dans `requirements.txt`. |
| Coût réseau | **0**/1 | Dépôt de 577 Mo, et la bibliothèque de données doit être téléchargée ou fabriquée en entier au format LEAN avant le premier backtest. |
| **Total** | **16**/20 | |

## Décision

**Retenu au barème (16 ≥ 14, utilité 5) — mais écarté à l'arbitrage de S8**, voir `S8-DECISION.md`. La raison tient en un chiffre : 0/3 sur le poids des dépendances, le critère que la grille déclare décisif pour ce lot, parce que le back tourne sur Railway et sert des requêtes HTTP. Faire tourner LEAN voudrait dire un second service, un runtime .NET 10, une Miniconda, un JDK 17 et 288 paquets pip — pour backtester vingt lignes rééquilibrées une fois par trimestre.

## Ce que la fiche ne prouve pas

- Je n'ai ni installé ni exécuté LEAN, ni mesuré la taille réelle de l'image construite à partir de `DockerfileLeanFoundation`. Les 288 paquets sont **comptés dans le Dockerfile**, pas pesés en octets.
- Je n'ai pas mesuré le prix de la QuantConnect Data Library ni vérifié qu'aucun palier ne demande une carte : j'écris seulement que la partie moteur est gratuite et que la partie données est vendue.
- Le fichier `Readme.md` n'a pas été capturé par Gitingest (motif non trouvé) : la description fonctionnelle vient du code `Algorithm.Python/` et de GitDiagram, pas du README.
- Les occurrences comptées (`Dividend`, `Split`, …) prouvent que les notions existent dans les exemples Python ; elles ne prouvent pas l'exactitude des calculs.
- Je n'ai pas évalué l'effort de fabrication des `factor_files` / `map_files` à partir de nos sources.
