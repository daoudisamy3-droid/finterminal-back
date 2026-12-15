# `goldmansachs/gs-quant` — grille P0, lot P13 (ligne R110)

Mesuré le 2026-12-15. **Rendu : retenu, 14/20** — comme source de patrons et de
formules, **jamais comme dépendance**.

## Les trois lectures

1. **Gitingest (ligne de commande)** — deux passes, le dépôt faisant 27,4 Mo :
   - `-i "*.md,*.toml,*.cfg,*.txt,*.yml,*.yaml"` → **172 fichiers, 67,2 k tokens**,
     commit `e3d98c6` (`gs-quant-meta.txt`, 289 838 octets).
   - `-i "gs_quant/timeseries/*.py"` → **28 fichiers, 267,0 k tokens**
     (`gs-quant-timeseries.txt`). Au-delà du plafond de lecture : dépouillé par
     script (imports et `def` par fichier), puis trois fonctions lues au texte.
   - **Non ingéré, donc non lu** : `gs_quant/{instrument,markets,risk,backtests,
     analytics,api,models}`, soit l'essentiel du dépôt. Voir « ce que ça ne
     prouve pas ».
2. **GitDiagram** — `https://gitdiagram.com/goldmansachs/gs-quant` : HTTP **200**,
   **230 713 octets**, `text/html; charset=utf-8`, `grep -c flowchart` = **1**.
   Le diagramme EST dans la page (ce n'est pas la coquille). Il range tout en
   cinq groupes et fait partir **chaque** flèche de données vers
   `node_session[session.py]` → `node_gs_platform(("GS platform"))`.
   **Recoupé avec le code, il dit vrai** : `helper.py` porte un décorateur
   `requires_session`, et les 14 modules `measures_*.py` importent tous
   `GsDataApi` / `QueryType`.
3. **Fiche d'identité `gh api`** :
   | champ | valeur |
   | --- | --- |
   | licence | **Apache-2.0** (`.license.spdx_id`) |
   | dernier commit de `master` | **2026-12-09T13:44:47Z** (`commits?per_page=1`) |
   | archivé | **non** |
   | étoiles / taille | 14 733 / 27 365 Ko |
   | `pushed_at` (non retenu) | 2026-12-09T13:47:45Z |
   PyPI : `gs-quant` **2.5.1**, `Apache-2.0`.

## Les trois portes

**La porte se juge sur ce qu'on reprend** (règle P0 écrite pour la licence,
appliquée ici à l'accès). Le dépôt se coupe en deux moitiés nettes :

| moitié | porte A | décision |
| --- | --- | --- |
| **Pricing, instruments, datasets, risque, backtests** (`instrument`, `markets`, `risk`, `backtests`, `api`, les 14 `measures_*.py`) | **FERMÉE** | **écarté, non noté** |
| **Calcul pur** (`timeseries/{algebra,analysis,statistics,technicals,econometrics,datetime}`) | ouverte | noté ci-dessous |

Porte A fermée sur la première moitié, et c'est écrit dans le `README.md` du
dépôt, pas déduit :

> « In order to access the APIs you will need a client id and secret. These are
> available to **institutional clients of Goldman Sachs**. Please speak to your
> sales coverage or Marquee Sales for further information. »

Et dans `gs_quant/skills/gs-quant-overview/SKILL.md` : « **All** API
communication in `gs_quant` flows through an authenticated `GsSession` ».
`swap.resolve()` envoie l'instrument au service de tarification de GS. Sans
compte institutionnel, cette moitié ne rend rien.

**Porte B ouverte** sur la moitié calcul pur : elle sert des cases nommées du
lot **P14** (« drawdowns, rendements glissants, saisonnalité, statistiques »)
et du lot **P23**. Aucun verdict d'achat nulle part : gs-quant est une
bibliothèque de tarification et de risque, elle ne dit ni d'acheter ni de
vendre, et ne produit aucun objectif de cours. **Elle ne heurte pas la
doctrine.**

**Porte C ouverte** : Apache-2.0, permissive. `NOTICE.txt` signale du code tiers
(Scott Weinstein) lui aussi sous Apache-2.0.

## La note sur 20 — moitié calcul pur, prise comme source de formules

| critère | note | mesure |
| ---: | ---: | --- |
| Utilité | **3**/5 | sert P14 (saisonnalité, drawdown, percentiles, tendance) et P23, mais **aucune donnée** et rien d'utilisable tel quel : on recopie des formules |
| Licence | **3**/3 | Apache-2.0 |
| Poids des dépendances | **1**/3 | mesuré à sec : `pip install --dry-run -c <épingles du back> gs-quant` → **aucun conflit**, mais **20 paquets** ajoutés dont `opentelemetry-api 1.46.1`, `opentelemetry-sdk 1.46.1`, `lmfit`, `dill`, `aenum`, `pydash`, `dataclasses-json`. Pas de pile de tracé (jupyter/matplotlib sont dans l'extra `notebook`), donc pas zéro |
| Maintenance | **2**/2 | non archivé, commit du 2026-12-09 |
| Tests et CI | **1**/2 | les tests **existent** (`gs_quant/test` : `conftest.py`, `fixtures/`, un sous-dossier par module, `test_class_contracts.py`, `test_session.py`…), mais **la CI qui les lance est interne à GS** : `.gitlab-ci.yml` tourne sur `registry.aws.site.gs.com` et `pypi.site.gs.com`, et le **seul** workflow GitHub est `python-publish.yml` (publication PyPI). **Aucun run de tests vérifiable de l'extérieur** |
| Provenance | **2**/2 | Goldman Sachs, auteurs nommés avec courriel (`developer@gs.com`), `NOTICE.txt`, page éditeur |
| Doublon | **1**/2 | volatilité, bêta, Sharpe, corrélation, max drawdown, VaR : **déjà chez nous**. Restent la saisonnalité STL, la winsorisation, le percentile-de-score, la tendance linéaire et le découpage en seaux |
| Coût réseau | **1**/1 | le sous-ensemble repris n'importe que numpy, pandas, scipy, statsmodels — **zéro appel sortant**. Et **aucune télémétrie par défaut** : `gs_quant/tracing` n'utilise OpenTelemetry qu'en processus (`SimpleSpanProcessor` + un `SpanConsumer` maison) ; **aucun exportateur OTLP, aucun point de collecte en dur** n'a été trouvé |
| **total** | **14**/20 | |

**Seuil franchi : 14 et utilité 3 → retenu.** C'est exactement le cas que P0
annonçait comme jamais éprouvé (« le premier candidat qui tombe entre 12 et 15
est celui qui mettra le seuil à l'épreuve »). **Il y tombe pile**, et le
basculement tient à un seul point : la CI publique absente coûte 1, le doublon
coûte 1.

## Ce qu'on reprend — trois choses, avec le fichier où elles ont été lues

1. **Le patron de docstring d'une formule financière** — chaque fonction porte
   sa formule en LaTeX, un bloc `**Usage**`, un bloc `**Examples**` exécutable
   et un `**See also**` qui renvoie aux fonctions voisines. Lu dans
   `gs_quant/timeseries/statistics.py::winsorize` (la formule
   `upper = μ + σ × limit`, la restriction `R_t = max(min(X_t, upper), lower)`,
   et jusqu'au lien Wikipedia sur la winsorisation). **C'est la forme exacte que
   R107 demande** pour les huit modèles de détresse : chaque modèle avec sa
   publication d'origine citée dans le code.
2. **La séparation « fonction pure » / « fonction qui a besoin d'une session »,
   portée par un marqueur dans le code et non par une convention de nommage.**
   Lu dans `gs_quant/timeseries/helper.py::requires_session` (trois lignes :
   `fn.requires_session = True; return fn`) et dans le couple
   `econometrics.excess_returns_pure` / `econometrics.excess_returns` — la même
   mesure en deux fonctions, l'une qui prend la série de référence en argument,
   l'autre qui va la chercher au réseau. **C'est notre règle « logique pure dans
   un module, réseau dans le service » rendue visible à la lecture d'une
   signature**, et c'est le test qu'on peut écrire : aucune fonction marquée
   pure ne doit importer un client.
3. **Trois calculs que nous n'avons pas, formules à recopier** :
   `technicals.seasonally_adjusted` et `technicals.trend` (décomposition
   saisonnière via `statsmodels.tsa.seasonal`, avec `_freq_to_period` qui
   déduit la période de l'index), `statistics.winsorize` et `statistics.percentiles`
   (`scipy.stats.percentileofscore`), `statistics.linear_trend`. Tous dans
   `gs_quant/timeseries/{technicals,statistics}.py`. Ils servent les cases
   « saisonnalité » et « statistiques » nommées dans P14.

## Ce qu'on refuse, et pourquoi

- **Le paquet `gs-quant` comme dépendance.** 20 paquets pour des formules qu'on
  recopie en une page, dont un SDK de télémétrie dans l'image qui sert les
  requêtes. Même arbitrage que `FinanceToolkit` (R107) et
  `FinanceDatabase` (R106), à une nuance mesurée près : ici il n'y a **aucun
  conflit d'épingles**, le refus porte sur le poids seul.
- **Toute la moitié tarification / instruments / datasets.** Porte A fermée
  (compte institutionnel GS). Le reprendre produirait des endpoints qui
  répondent 503 pour toujours.
- **L'extra `mcp` du dépôt.** Il exige `fastmcp>=3.0` ; `CLAUDE.md` a déjà mesuré
  que tout `fastmcp>=2.3` est `ResolutionImpossible` sous nos épingles
  (`pydantic==2.9.2`). Notre `/mcp` reste sur `mcp==1.12.4`.
- **L'authentification `--auth passthrough` de leur serveur MCP.** Lu dans
  `gs_quant/mcp/README.md` : le serveur lit les **cookies** `GSSSO` et
  `MarqueeLogin` de la requête entrante pour fabriquer une session par
  utilisateur. Un serveur qui se nourrit des cookies du navigateur est un
  patron qu'on ne copie pas, même chez son propre éditeur. Notre clé partagée,
  avec ses défauts écrits, reste préférable.
- **`analysis.smooth_spikes`, `analysis.smooth_outliers`, `analysis.fill_missing`,
  `analysis.repeat`, `datetime.interpolate`** — à garder comme **contre-exemples
  nommés**. Ce sont exactement l'interpolation et le report de la valeur
  précédente que la doctrine des trous interdit partout chez nous (liquidité
  nette, short interest FINRA, courbe BCE : un trou est un trou, jamais un
  report). Le dépôt les offre comme des commodités ; nous les refusons.

## Produit commercial glissé dans le libre — ce qui a été cherché

- **`gh api` rend `Apache-2.0`, pas `NOASSERTION`** : pas de clause ajoutée à la
  licence.
- **Dépendance payante, oui, et elle est dans le `pyproject.toml`** : l'extra
  `internal` exige `gs-quant-internal>=2.0.183`. Mesuré : ce paquet **n'existe
  pas sur PyPI public** (`https://pypi.org/pypi/gs-quant-internal/json` → HTTP
  **404**, `application/json`, corps `{"message": "Not Found"}`). Il vit sur
  `pypi.site.gs.com`, l'index interne nommé dans `.gitlab-ci.yml`. **Un extra
  déclaré dans un dépôt public et installable seulement chez l'éditeur** : ce
  n'est pas un lien d'affiliation, mais c'est la même mécanique — la bibliothèque
  libre est la vitrine d'un service dont l'accès se vend.
- **Aucun lien d'affiliation, aucune clé par défaut, aucun « partenaire » payant**
  dans les fichiers lus.
- **Aucune télémétrie par défaut** : vérifié en lisant `gs_quant/tracing` (aucun
  `OTLP`, aucun `http://` ni `https://` d'exportateur).
