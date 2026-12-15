# Parallèle — les go/no-go du 2026-12-15

Campagne de mesure lancée le 2026-12-15 sur les dépôts et bibliothèques candidats des lots
du [Parallèle](lots.md). Méthode : les trois lectures (**Gitingest en ligne de commande**,
**GitDiagram**, **fiche d'identité `gh api`**) puis la grille [P0](P0.md) — trois portes,
huit critères, seuils 14 et 8.

**Une fiche par candidat dans [`veille/`](veille/).** Ce fichier est la synthèse ; les mesures
vivent dans les fiches.

## Le tableau

| Candidat | Lot | Licence | Dernier commit | Note | Décision |
| --- | --- | --- | --- | ---: | --- |
| `JerBouma/FinanceDatabase` | P15 | MIT | 2026-12-13 | **19/20** | **retenu** — en données, **pas en paquet** |
| `virattt/ai-hedge-fund` | P8 | MIT | 2026-12-08 | **18/20** | **retenu** — le patron des personas |
| `pmorissette/bt` | S8 | MIT | 2026-12-15 | **17/20** | **retenu** — le moteur de backtest |
| `tradermonty/claude-trading-skills` | P13 | MIT | 2026-12-14 | **17/20** | **retenu** |
| `AI4Finance-Foundation/FinRobot` | P8 | Apache-2.0 | 2026-12-12 | **17/20** | **retenu** — le patron, pas le juge |
| `himself65/finance-skills` | P13 | MIT | 2026-10-25 | **16/20** | **retenu**, périmètre restreint à 23 skills sur 26 |
| `QuantConnect/Lean` | P10-C / S8 | Apache-2.0 | 2026-12-14 | 16/20 | **écarté à l'arbitrage** — pas la licence, le poids |
| `pmorissette/ffn` | S8 | MIT | 2026-12-15 | **15/20** | **retenu** — dépendance dure de `bt` |
| `JerBouma/FinanceToolkit` | P23 | MIT | 2026-12-09 | **15/20** | **retenu comme source de formules**, écarté comme dépendance |
| `stefan-jansen/zipline-reloaded` | S8 | Apache-2.0 | 2026-12-01 | 15/20 | écarté à l'arbitrage |
| `fibtecltd/pyvar` | P13 | Apache-2.0 | 2026-12-14 | **14/20** pile au seuil | retenu, **formules seulement** |
| `polakowo/vectorbt` | S8 | **`NOASSERTION`** | 2026-11-28 | 12/20 | **s'inspirer** — clause commerciale |
| `mementum/backtrader` | S8 | **GPL-3.0** | **2023-04-19** | porte C | s'inspirer |
| `kernc/backtesting.py` | S8 | **AGPL-3.0** | 2026-08-05 | portes B + C | **idée seulement** |
| `nautechsystems/nautilus_trader` | S8 | LGPL-3.0 | 2026-12-15 | porte B | écarté |
| `quantopian/zipline` | S8 | Apache-2.0 | **2020-10-14** | porte A | écarté |
| `quant-sentiment-ai/claude-equity-research` | P13 | MIT | 2026-12-14 | porte B | **écarté** |

## Les cinq produits commerciaux trouvés glissés dans du libre

C'est la demande explicite : **repérer ce qui est payant sous une apparence gratuite.**

1. **`polakowo/vectorbt` — Apache-2.0 *plus* une clause Commons.** GitHub ne sait pas la classer
   et rend **`NOASSERTION`** : vérifié à la main le 15/12. **C'est la signature d'une restriction
   commerciale greffée sur une licence libre.** Une version « PRO » payante existe à côté. On ne
   reprend pas son code.
2. **`himself65/finance-skills` — porte A fermée sur 3 skills sur 26.** Deux d'entre eux
   **moissonnent les cookies de session d'une plateforme de graphiques** par le protocole de
   débogage du navigateur, **expressément pour contourner un contrôle du navigateur** — le code
   le dit lui-même. Un troisième exige la clé d'une plateforme payante. **Les trois sont
   écartés ; les 23 autres sont notés et retenus.**
3. **`JerBouma/FinanceToolkit` — un fournisseur payant par défaut.** Sa source par défaut est
   Financial Modeling Prep, avec un lien d'affiliation et un plan gratuit bridé (250 requêtes par
   jour, 5 ans d'historique, États-Unis seulement). **La clé reste facultative** — le secours
   fonctionne sans — donc la porte A n'est pas fermée, mais **le défaut est commercial** et doit
   être désactivé explicitement.
4. **`virattt/ai-hedge-fund` — une couche de données payante.** Le code du dépôt est MIT, mais son
   dossier de données appelle un fournisseur à clé payante. **Porte A fermée sur cette partie
   seulement** : on prend l'ossature des personas, jamais la couche de données.
5. **`AI4Finance-Foundation/FinRobot` — onze compétences « partenaires ».** Elles branchent les
   outils payants de deux grands fournisseurs de données financières. **Non notées, écartées.**

Et deux services déjà écartés, rappelés ici : **Databento** (125 $ de crédits, mais **carte
bancaire exigée à l'inscription** — hors règle) et **Quincy Data** (aucun prix public).

## La décision de fond : le moteur de backtest (S8)

**`bt` + `ffn`, tous deux MIT. LEAN est écarté, et pas pour sa licence.**

Le chiffre qui décide est le **poids des dépendances**, critère que la grille P0 déclare décisif
parce que le back sert les requêtes depuis une image Railway :

| | dépendances |
| --- | --- |
| **`bt`** | **3** — `ffn`, `pyprind`, `tqdm` (lues dans son `pyproject.toml` le 15/12) |
| **LEAN** | **288 paquets pip épinglés + `dotnet-sdk-10.0` + Miniconda + JDK 17** (son `DockerfileLeanFoundation`) |

Et LEAN n'est **pas une bibliothèque Python** : c'est un processus .NET. Il ne s'importe pas, il
se lance. C'était la seule porte d'entrée de C# dans le projet (arbitrage 5 de l'artefact) :
**elle reste fermée.**

**`bt` EST le « maison en pandas » que l'artefact proposait**, déjà écrit et testé. Il n'y a pas
de troisième voie à inventer. Deux atouts mesurés dans son code :
- il applique **dividendes et divisions sur des prix NON ajustés**, ce qu'exige S3 ;
- ses frais se posent comme **une fonction de la quantité et du prix** — donc le **barème XTB
  réellement observé**, et non le barème publié. C'est exactement ce que demande le ticket `#209`
  (0 % annoncé, **1 € payé sur 14 ordres sur 19**).

**Une tache, mesurée et dite** : `ffn` importe matplotlib et trois sous-modules de scikit-learn
**au niveau du module**, donc dans l'image qui sert les requêtes. D'où **1/3** et non 3/3 sur ce
critère. Trois issues, dans l'ordre : des dépendances séparées pour un service de backtest,
sinon peser l'ajout, sinon reprendre les algorithmes utiles sans `ffn`.

**Quatre choses restent à écrire nous-mêmes, quel que soit le moteur** — aucun des neuf
candidats ne les couvre :
1. le **journal des essais de paramètres** et leur nombre publié avec le résultat (S8 l'exige
   pour rendre le surajustement visible) ;
2. les **fenêtres glissantes** ;
3. le **change EUR/USD** dans le registre ;
4. l'**univers point-in-time** sans biais du survivant — le schéma de `zipline-reloaded` sert
   de **spécification**, pas de code.

## Les refus qui comptent autant que les retenus

- **`quant-sentiment-ai/claude-equity-research` — porte B.** Son livrable obligatoire est un
  **achat / vente / conserver avec objectif de cours et fourchette d'allocation**, exigé deux
  fois dans ses éléments requis. **C'est un verdict d'achat : la doctrine du dépôt l'interdit.**
  Ce n'est pas une question de note. Pour que l'arbitrage reste rouvrable, la fiche consigne le
  total qu'il aurait eu si la porte était ouverte (~9-10/20, tranche « s'inspirer »).
- **Le `judge_agent` de FinRobot.** Il écrit « il n'y a pas d'option "examiner" ou "s'abstenir" »
  et « ne jamais refuser d'appeler ». **L'inverse exact de nos deux vetos.** Gardé comme
  **contre-exemple nommé**, pas comme modèle.
- **`FinanceToolkit` comme dépendance.** `pip install --dry-run` contre nos épingles rend
  `ResolutionImpossible` : il exige `yfinance>=1.6`, nous épinglons `yfinance<0.3`. Et
  **13 capacités sur 13 de la case sont déjà construites chez nous.** Il ne reste que
  **huit modèles de détresse** absents (Ohlson, Zmijewski, CHS, Shumway, Springate, Taffler,
  Fulmer, Grover) : **formules et coefficients recopiés, jamais le code**, et S5 exige une
  réplication sur un jeu témoin avant qu'un seul soit servi.
- **`pyvar` : 24 fonctions sur 50 sont mortes** — 11 optimiseurs que la doctrine refuse et
  13 doublons exacts. Il **s'auto-dénonce six fois** dans sa propre documentation : sa
  « détection de régime par modèle de Markov » **n'en est pas un** (c'est un mélange gaussien
  stationnaire), et l'artefact parlait justement de « modèles de Markov » — **il n'y en a pas**.
  Il se contredit aussi sur son propre quota (20 appels par jour dans un fichier, 10 dans
  l'autre). **Retenu pour deux choses seulement** : l'attribution de Brinson-Hood-Beebower et les
  facteurs Fama-French 3/5 et Carhart, repris de ses formules publiées, **jamais par son API**.

## Deux corrections apportées à l'artefact par ces mesures

1. **La page dit que la recherche du terminal « n'affiche aucune classe d'actifs ». C'est
   inexact** : le type d'instrument est **déjà servi**. Le vrai trou que `FinanceDatabase`
   comble est l'**ISIN**, que le back refuse aujourd'hui de servir en disant lui-même que sa
   source n'est pas fiable.
2. **`FinanceDatabase` n'a ni contrats à terme ni obligations en direct** : **deux des six
   classes** de la section R12 restent ouvertes après ce lot, et ça doit être écrit.

## Ce que cette campagne ne prouve pas

- **Aucun code d'aucun dépôt n'a été exécuté, ni installé.** Les tests sont **comptés en chemins
  de fichiers**, pas lancés : « CI nombreuse et active » n'est pas « CI verte ».
- Les collections de skills sont jugées en partie **sur les index maintenus par leurs auteurs** :
  4 fiches de skill lues sur 83 pour la plus grosse, 9 sur 26, 1 sur 13.
- **GitDiagram n'a pas été obtenu pour tous.** Deux pages ont rendu **HTTP 200** avec ~52 000
  octets **sans aucun diagramme dedans** : c'est la coquille de l'application, pas un schéma.
  **Encore un 200 qui ne prouve rien** — ce sont la taille et l'absence du mot-clé qui tranchent,
  pas le code de retour.
- Aucune mesure de durée d'exécution ni de justesse de calcul n'a été faite sur aucun candidat.
