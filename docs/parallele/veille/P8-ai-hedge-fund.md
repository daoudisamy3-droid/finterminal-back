# virattt/ai-hedge-fund — retenu (18/20)

Évaluation du 15/12/2026, grille P0, pour le lot P8 du Parallèle (structure des personas + matrice poste × outil × filtre).

## Fiche d'identité

| Fait | Valeur mesurée | Commande qui l'a lue |
|---|---|---|
| Licence | `MIT` | `gh api repos/virattt/ai-hedge-fund --jq '.license.spdx_id'` → `MIT` ; recoupé dans `pyproject.toml` (`license = "MIT"`) et par la présence du fichier `LICENSE` (1 071 octets dans l'ingest) |
| Archivé | `false` | `gh api repos/virattt/ai-hedge-fund --jq '.archived'` |
| Dernier commit (branche `main`) | **2026-12-08T18:12:37Z**, soit 7 jours avant l'évaluation | `gh api 'repos/virattt/ai-hedge-fund/commits?per_page=1' --jq '.[0].commit.committer.date'` (et **pas** `pushed_at`) |
| Étoiles | 65 121 | `gh api repos/virattt/ai-hedge-fund --jq '.stargazers_count'` |
| Taille | 4 529 Kio déclarés par l'API ; l'ingest réel pèse 1 014 706 octets pour 148 fichiers, 249,3 k tokens estimés | `gh api … --jq '.size'` ; `python -m gitingest … -o ai-hedge-fund.txt` (sortie : « Files analyzed: 148 », « Estimated tokens: 249.3k »), `ls -la` sur le fichier produit |
| Tests | **44 fichiers `test_*.py`, 500 fonctions `def test_`**, posés à côté du code qu'ils couvrent (pas de dossier `tests/`) ; cible `make test` = `poetry run pytest hedge_fund/` | comptage sur la carte de fichiers extraite de l'ingest : `len([k for k in files if re.search(r'/test_.*\.py$', k)])` = 44 et somme des occurrences de `def test_` = 500 ; `Makefile` lu dans l'ingest |
| CI | **aucune.** `.github/` ne contient que `ISSUE_TEMPLATE/` (2 fichiers). Les 32 exécutions d'Actions visibles sont des jobs gérés par GitHub (« Graph Update: pip in /. », « Running Copilot Code Review »), pas un pipeline défini par le dépôt — donc **les 500 tests ne tournent nulle part automatiquement** | `gh api repos/virattt/ai-hedge-fund/contents/.github/workflows` → **HTTP 404** `{"message":"Not Found"}` ; `gh api repos/virattt/ai-hedge-fund/contents/.github --jq '.[].name'` → `ISSUE_TEMPLATE` ; `gh api 'repos/virattt/ai-hedge-fund/actions/runs?per_page=5'` → `total_count` 32, noms ci-dessus |
| Commit ingéré | `4b9a91e472baa05fe7c6fed0804fee8370b2fdb0` | ligne de log de gitingest |

Auteur identifiable : `authors = ["Virat Singh <virat.dot@gmail.com>"]` dans `pyproject.toml`, paquet publié sous le nom `aihf` version 2.7.2.

## Ce que le dépôt fait vraiment

Lu dans le code, pas dans le README. Le dépôt a été **restructuré** depuis sa forme connue (plus de `src/agents/` : tout vit sous `hedge_fund/`, en 19 dossiers).

C'est un terminal de fonds simulé, en Textual (TUI), qui enchaîne : construire un mandat (`fund/spec.py`, `fund/example.yaml`) → récolter des vues d'analystes (`signals/`) → les mélanger en poids de portefeuille (`portfolio/construction.py`) → appliquer des limites de risque (`risk/limits.py`) → exécuter en simulé (`brokers/sim.py`, `brokers/paper.py`) → noter après coup (`scorecard/`). Le README dit lui-même « the system does not actually make any trades » et « educational purposes only ».

**Le point qui nous intéresse, et qui est réel dans le code :**

1. **Un persona = un nom + une consigne système, point.** `signals/llm_agent.py` le dit en tête de fichier et le prouve : `LLMAgent` porte toute la mécanique (appel, cache, parse, abstention), et `buffett.py` (2 431 octets), `munger.py` (2 626), `graham.py`, `lynch.py`, `druckenmiller.py` ne contiennent **que** `name` + `get_system_prompt()` + deux attributs de classe. Un persona pèse une page.

2. **La consigne système a une ossature fixe, identique d'un poste à l'autre** — vérifié en comparant `buffett.py` et `munger.py` ligne à ligne. Cinq blocs, toujours dans cet ordre :
   - *qui tu es, et sous quel angle tu regardes* (« as a long-term business owner, not a trader » / « with your usual severity ») — **le biais assumé** ;
   - *ta checklist numérotée* (6 points chez Buffett, 5 « mental models » chez Munger) — **les questions qu'il pose toujours**, dont une propre à chaque poste (Buffett : « would you hold this ten years ? » ; Munger : « invert, always invert — what would make this fail ? ») ;
   - *les règles de signal* : ce qui mérite bullish / bearish / neutral, avec un cas de sortie nommé (Munger : « the too-hard pile. Most things do. ») ;
   - *l'échelle de confiance en 4 paliers chiffrés* (90-100 / 70-89 / 40-69 / 10-39), **la même pour tous les postes**, ce qui rend deux avis comparables ;
   - *les « Hard rules »* — **ce qu'il n'a pas le droit de dire** : « Reason ONLY from the data provided », « Treat the most recent filing date shown as the present day; do not use any knowledge of anything that happened after it », « Do not invent numbers », « If the data is insufficient to judge, say so and go neutral ». Plus un schéma JSON de sortie imposé.

3. **Les axes déclaratifs du poste, lus sans instancier le modèle.** `signals/base.py` pose deux attributs de classe sur `AlphaModel` :
   - `investment_approach: "long_only" | "long_short"` — commenté en toutes lettres « **permission metadata**, independent of its signed opinion or LLM prompt » ;
   - `horizon_days: int` — l'horizon auquel le poste accepte d'être noté (252 pour Buffett et Munger, « a year: the shortest honest grade of a business-owner's view » ; quelques semaines pour le modèle d'earnings drift).
   
   `signals/__init__.py` les lit via `vars(CLASSE).get(...)` et **refuse l'héritage** : « Profiles must be declared on the registered class, not inherited », avec un `ValueError` si l'attribut manque ou sort de l'énumération. C'est la colonne « droits » de la matrice, et elle est contrainte, pas seulement documentée.

4. **Le filtre sur ce que le poste a le droit de savoir.** Deux mécanismes distincts :
   - `build_snapshot()` est un point d'extension documenté — « What this persona is allowed to know. Default: the shared point-in-time fundamentals snapshot — right for value/quality personas. Override for personas that reason over different data (macro, news) ». Mais **aucun persona du dépôt ne le surcharge aujourd'hui** : les 5 personas LLM lisent tous le même `FundamentalsSnapshot`. L'axe « outil » de la matrice est donc une porte ouverte, pas une matrice remplie.
   - le mode `blind` : `FundamentalsSnapshot.render(blind=True)` retire le ticker, le secteur, les dates calendaires et les montants en dollars, et ne laisse la taille que sous forme de percentile de capitalisation par pas de 5. Motif donné dans le code : empêcher le backtest de s'appuyer sur ce que le LLM se souvient de l'entreprise. C'est un vrai filtre de contexte, codé et testé.

5. **Deux garde-fous de rigueur, orthogonaux au persona** (`llm_agent.py`, bloc « Failure contract (locked decisions) ») : une erreur de la couche données **remonte** (« a broken snapshot must never silently become a neutral view »), alors qu'un échec d'appel ou de parse **fait abstention** (`Signal(value=0.0, metadata.abstained=True)`). Et chaque décision persiste son prompt exact et sa réponse exacte ; la clé de cache est le hash du snapshot, excluant la date, « so identical data must produce an identical prompt (a cache hit), not two paid LLM calls ».

6. **La notation du poste** (`scorecard/analysts.py`) : chaque avis est jugé à l'horizon que le poste a lui-même déclaré, en excès du benchmark (« a long-only analyst in a bull market must not score for free »), avec hit rate + slugging côté discrétionnaire et IC de Spearman + t-stat côté quant. Un avis dont l'horizon n'est pas atteint est *pending* : compté, pas noté.

**Ce que le dépôt fait et qu'on ne veut pas :** la sortie d'un persona est un verdict directionnel (`bullish` / `bearish` / `neutral` × confiance 0-100, replié en un scalaire dans `[-1, +1]`), qui devient une position. C'est exactement le conseil d'achat que la doctrine FinTerminal interdit. Et la couche données est `financialdatasets.ai` (`data/client.py`, 16 855 octets) : `FINANCIAL_DATASETS_API_KEY`, ou un paiement à l'appel via x402 depuis un portefeuille Base chargé en USDC (`X402_WALLET_PRIVATE_KEY`), lu dans `.env.example`.

## Le schéma

**Obtenu.** WebFetch sur `https://gitdiagram.com/virattt/ai-hedge-fund` a rendu un Mermaid complet (pas un écran de chargement) : 5 sous-graphes — « User experience », « Fund and signals », « Market data », « Session engine », « Research and paper » — avec liens cliquables vers les fichiers.

Recoupement avec le code, puisque le schéma est généré par IA :
- **Juste** : le nœud « LLM agents [llm_agent.py] » est bien distinct du nœud « Alpha models [base.py] », et la flèche `node_llm -->|"uses snapshots"| node_features` correspond à l'appel réel `build_snapshot` → `features/snapshot.py`. Le contrat de données (`data/protocol.py`) est bien un point de passage.
- **Imprécis** : le schéma fait pointer `node_llm -.->|"requests completions"| node_llm_service` vers un nœud « Model providers » sans fichier, alors que la couche réelle est `llm/client.py` + `llm/registry.py` + `llm/cache.py` ; et il rattache le scorecard à `pipeline/session.py` (« grades outcomes ») alors que `scorecard/analysts.py` consomme une **liste** de `SessionRecord` après coup, pas la session en direct.
- **Absent du schéma** : le mode `blind` et le `PromptCache`, c'est-à-dire précisément les deux pièces qui nous intéressent. La page le dit elle-même : « some subsystem links rely on the source index or README because their implementation was not excerpted ».

## Les trois portes

**Porte A — Accès : OUVERTE pour ce qu'on reprend, FERMÉE pour leur couche données.** La distinction est le cœur de la fiche, elle s'écrit.
- Ce qu'on reprend (l'ossature de consigne système et les attributs de poste) est du texte statique dans un dépôt public sous MIT, lu intégralement par un `git clone` anonyme : 148 fichiers, 1 014 706 octets, aucun compte, aucune clé, aucune détection de robot rencontrée. Aucune condition d'usage n'interdit la reprise (MIT l'autorise explicitement, avec l'avis de licence).
- **La porte se fermerait net** sur toute reprise de `hedge_fund/data/` : `financialdatasets.ai` exige une clé d'API payante, ou un paiement à l'appel x402 depuis un portefeuille crypto chargé en USDC — donc de l'argent dans les deux branches. Et le x402 « serves the last 365 days of data, for non-professional use ». Le projet exclut déjà leurs sources ; cette exclusion n'est pas un confort, c'est la seule raison pour laquelle la porte A reste ouverte.
- Les clés LLM (`ANTHROPIC_API_KEY` et 6 autres fournisseurs) ne sont pas un verrou : FinTerminal fait déjà tourner ses postes sans eux.

**Porte B — Utilité : OUVERTE.** La case est nommée (structure de persona + matrice poste × outil × filtre) et ce que le dépôt calcule à cet endroit est bien ce que la case demande : une ossature de prompt réutilisable et des axes de poste déclarés. Nuance mesurée : l'axe « outil » n'est pas rempli (les 5 personas lisent le même snapshot, `build_snapshot` n'est surchargé nulle part) ; c'est un gabarit d'axe, pas une matrice. La porte reste ouverte sur l'ossature, qui est l'essentiel de la demande.

**Porte C — Licence : OUVERTE.** `MIT`, permissive, lue par `gh api … --jq '.license.spdx_id'` et confirmée dans `pyproject.toml`. Ni absente, ni AGPL, ni GPL : on peut reprendre le code **et** le texte, à charge de conserver l'avis de licence.

Aucune porte fermée → on note.

## La note sur 20

| Critère | Note | Mesure |
|---|---|---|
| Utilité pour une case précise | **4** / 5 | L'ossature de consigne système est servie en plein (5 blocs identiques vérifiés sur 2 personas comparés, 2 431 et 2 626 octets) et les axes de poste sont contraints en code (`get_investment_approach` / `get_horizon_days` lèvent `ValueError`, héritage refusé). Mais la **matrice poste × outil est vide** : les 5 personas LLM lisent tous le même `FundamentalsSnapshot`, `build_snapshot()` n'est surchargé dans aucun fichier du dépôt. La moitié « outil » de la case n'est pas servie, seulement préparée. |
| Licence | **3** / 3 | MIT, permissive = plein. |
| Poids des dépendances | **3** / 3 | Pour la reprise visée : **zéro paquet à installer** — on transpose une ossature de prompt et deux attributs de classe, pas une bibliothèque. À dire franchement : si on installait `aihf`, `pyproject.toml` ferait entrer `matplotlib ^3.9.2` (pile de tracé), `textual ^8.2.8` (TUI), `scipy ^1.11`, `pandas`, `numpy` et **cinq** paquets `langchain-*` dans l'image qui sert les requêtes — ce cas vaudrait **0**. On ne l'installe pas, donc 3. |
| Maintenance | **2** / 2 | Non archivé (`.archived` = `false`) **et** dernier commit du `2026-12-08T18:12:37Z`, soit 7 jours avant l'évaluation — très en deçà des 6 mois = plein. |
| Tests et CI | **1** / 2 | 44 fichiers de test et 500 fonctions `def test_`, co-localisés, avec un `Makefile` qui les lance — c'est sérieux. Mais **aucune CI** : `contents/.github/workflows` renvoie HTTP 404, `.github/` ne contient que `ISSUE_TEMPLATE/`. Les 500 tests ne sont vérifiés par personne automatiquement. Demi-case. |
| Provenance | **2** / 2 | Auteur nommé et joignable (`Virat Singh <virat.dot@gmail.com>`, `pyproject.toml`), source des données dite explicitement et sourcée (`financialdatasets.ai`, avec son URL de docs, dans `.env.example` et le README). |
| Doublon avec l'existant | **2** / 2 | Sur la case visée, rien de tel chez nous : FinTerminal a 16 postes, un organigramme, deux vetos et un comité noté, mais pas d'ossature écrite de consigne de poste. À signaler cependant : leur `scorecard/` (hit rate, slugging, IC) **recoupe** ce que font déjà `fund_committee_scores` et `fund_scorecard` — ce n'est pas ce qu'on reprend. |
| Coût réseau | **1** / 1 | Un seul `git clone` superficiel, 1 014 706 octets, 148 fichiers, lu une fois ; aucun appel récurrent, aucune clé, rien à rafraîchir ensuite. |
| **Total** | **18 / 20** | |

Seuil : ≥ 14 **et** utilité ≥ 3 → **retenu** (18/20, utilité 4).

## Décision

**Retenu.** Ce qu'on en reprend, fichier par fichier :

1. **`hedge_fund/signals/buffett.py` et `hedge_fund/signals/munger.py` → l'ossature en 5 blocs d'une consigne de poste.** On ne reprend pas les deux personas (FinTerminal n'a ni « Buffett » ni « Munger » dans ses 16 postes, et ne veut pas de personnalités réelles). On reprend le **gabarit** : (a) qui tu es et sous quel angle — le biais assumé ; (b) la checklist numérotée, dont au moins une question propre au poste qu'il pose toujours ; (c) les règles de verdict avec un cas de sortie nommé (« the too-hard pile ») ; (d) **la même échelle de confiance en 4 paliers chiffrés pour tous les postes**, ce qui est la condition pour que deux avis soient comparables ; (e) un bloc « Hard rules » de ce qu'il n'a pas le droit de dire, et un schéma de sortie imposé. À appliquer aux 16 postes existants (analyste, gérant, risk manager, conformité, quant, data officer, contrôleur de performance, stratégiste macro…).

2. **`hedge_fund/signals/base.py` → les deux attributs déclaratifs du poste.** `investment_approach` devient chez nous le droit du poste (ce qu'il a le droit de conclure), `horizon_days` devient l'horizon auquel son avis sera relu. Le commentaire « permission metadata, independent of its signed opinion or LLM prompt » est la bonne séparation : les droits d'un poste ne vivent pas dans son prompt.

3. **`hedge_fund/signals/__init__.py` → le registre qui refuse l'implicite.** Lire les attributs par `vars(CLASSE).get(...)` plutôt que par héritage, et lever une erreur quand un poste ne déclare pas ses droits. Un poste qui hérite silencieusement des droits d'un autre est exactement le genre de bug qu'on ne verrait jamais. 20 lignes, à copier dans l'esprit.

4. **`hedge_fund/signals/llm_agent.py` → trois décisions de contrat, pas le code.** (a) la mécanique est dans la classe de base, un poste ne pèse qu'une page ; (b) **erreur de données = on remonte, erreur de modèle = on s'abstient** — un snapshot cassé ne doit jamais devenir un avis neutre silencieux ; (c) chaque avis persiste son prompt exact et sa réponse exacte, avec le hash de ses entrées comme clé, pour que la même donnée ne soit jamais payée deux fois.

5. **`hedge_fund/features/snapshot.py` → le mode `blind` et la règle du hash.** Deux idées à garder : un poste reçoit un objet de données nommé, construit une fois et haché, pas un assemblage libre ; et le rendu peut masquer sélectivement (ticker, dates, montants) pour qu'on puisse relire un avis sans que le modèle s'appuie sur sa mémoire de l'entreprise. Utile le jour où on rejouera l'historique du comité.

6. **`hedge_fund/scorecard/analysts.py` → une seule règle**, le reste fait doublon : un avis se note **à l'horizon que le poste a lui-même déclaré**, en excès d'un repère, et reste *pending* tant que l'horizon n'est pas atteint. Compté, pas noté. C'est la correction propre du « un long-only ne marque pas gratuitement en marché haussier ».

**Ce qu'on ne reprend pas, et pourquoi, explicitement :**
- La sortie `bullish/bearish/neutral × confiance` et sa conversion en position : c'est un conseil d'achat. Chez nous un poste mesure et argumente ; le verdict directionnel est hors doctrine. **Le schéma JSON imposé se reprend, pas son énumération.**
- Toute la couche `hedge_fund/data/` (`client.py`, `cached.py`, `screener.py`, `wallet.py`) : `financialdatasets.ai`, clé payante ou portefeuille USDC. Porte A fermée pour cette partie. FinTerminal a déjà plus de 100 outils MCP de données.
- Les cinq personnalités réelles nommées (Buffett, Munger, Graham, Lynch, Druckenmiller), même si leur `VISION.md` prend la précaution de dire que ce sont des approximations stylisées et non des endossements.
- `tui/` (8 fichiers, plus de 180 Kio) : FinTerminal a son front.
- `scorecard/` au-delà de la règle d'horizon : doublon avec `fund_committee_scores` et `fund_scorecard` déjà en production.

## Ce que cette fiche ne prouve pas

- **Je n'ai exécuté aucune ligne du dépôt** — règle du projet. Je n'ai donc pas vérifié que les 500 tests passent, ni que `get_investment_approach` lève réellement son `ValueError` : je l'ai lu dans le code, pas constaté à l'exécution. Et comme il n'y a **aucune CI**, personne ne l'a constaté non plus.
- Je n'ai pas lu les 148 fichiers. J'ai lu intégralement 11 fichiers (les 3 personas comparés, `base.py`, `llm_agent.py`, `signals/__init__.py`, `scorecard/analysts.py`, `pyproject.toml`, `Makefile`, `.env.example`, 2 YAML de stratégie) et l'en-tête de `features/snapshot.py` (3 000 premiers octets sur 13 110). Les 137 autres sont connus par leur nom, leur taille et l'arbre.
- L'affirmation « `build_snapshot` n'est surchargé nulle part » repose sur la lecture des 5 fichiers de persona et de `llm_agent.py`, pas sur une recherche exhaustive dans les 148 fichiers. Elle est très probable, pas prouvée.
- `VISION.md` est rendu « [Binary file] » par gitingest : je le cite d'après les renvois que font `buffett.py` et `munger.py` dans leurs docstrings, je ne l'ai pas lu.
- Je n'ai mesuré **aucun coût de jeton ni aucune latence** de leurs personas, et aucune qualité de sortie : rien ici ne dit que ces prompts produisent de bons avis, seulement qu'ils sont bien structurés.
- Les 65 121 étoiles ne sont pas un critère de la grille et ne mesurent rien sur la qualité du code ; je les note parce que la fiche d'identité les demande.
- Le schéma GitDiagram est généré par IA. Les trois écarts relevés plus haut sont ceux que j'ai pu recouper ; il peut en rester.
- Rien n'a été modifié, branché ou commité dans `finterminal-back`.

---

## Relecture du 2026-12-27 (R98) — deux défauts d'ingestion, et aucune note révisée

**Cette fiche existait déjà quand R98 a été ouvert**, et la ligne de la file
disait « deux dépôts nommés par le lot P8 et **jamais mesurés** ». C'était faux :
la mesure du 15/12 est ci-dessus, complète. **Exactement le défaut que R93 avait
trouvé six jours plus tôt sur les quatre fiches de P13** — et R98 l'a répété au
lot suivant. La leçon n'est donc pas « vérifier avant d'ouvrir un lot de veille »,
qui était déjà écrite : c'est qu'**une leçon écrite ne protège de rien tant
qu'elle n'est pas un contrôle**. Ce qui manque est une garde qui refuse d'ouvrir
un lot de veille sans avoir listé `docs/parallele/veille/`.

**Aucune note n'est révisée ici.** Le 18/20 ci-dessus tient. Rejouer la grille
une seconde fois pour faire sortir un autre chiffre serait pire que de ne pas la
rejouer — c'est la règle que R93 s'était posée, et elle s'applique à son auteur.

### Le `[Binary file]` de `VISION.md` : la fiche du 15/12 avait raison

La relecture a vérifié ce point précis, parce qu'il ressemblait à un défaut
d'encodage. **Ce n'en est pas un** : `VISION.md` sort en `[Binary file]` avec
`PYTHONUTF8=1` **comme sans**, à l'identique. Les deux marqueurs de gitingest
sont distincts et n'ont pas la même cause ; le drapeau ne corrige que le second.

### Le second défaut, lui, se corrige — et il coûtait six fichiers

Mesuré au même commit `4b9a91e472ba`, deux ingestions côte à côte :

| | sans `PYTHONUTF8=1` | avec |
|---|---:|---:|
| fichiers annoncés | 136 | **136** |
| erreurs `Error reading file with 'cp1252'` | **6** | **0** |
| octets | 990 080 | **1 070 944** |

**Le compte annoncé est le même.** Les six fichiers dont le contenu était
remplacé par un message d'erreur, à l'intérieur de la sortie :

```
hedge_fund/README.md
hedge_fund/tui/home.py
hedge_fund/tui/paper_view.py
hedge_fund/tui/shared.py
hedge_fund/tui/test_paper.py
hedge_fund/tui/test_paper_view.py
```

**Un README, une fois de plus.** R93 avait mesuré le même défaut sur
`claude-equity-research`, où les deux fichiers perdus étaient le README et
`docs/installation.md`. La commande de la doctrine, corrigée :

```
PYTHONUTF8=1 PYTHONIOENCODING=utf-8 python -m gitingest <url> -o <repo>.txt
grep -c "Error reading file with" <repo>.txt   # doit rendre 0
```

Le `grep` n'est pas décoratif : sans lui, rien ne distingue une ingestion
complète d'une ingestion amputée.

### Ce que la relecture confirme sans le changer

Le schéma GitDiagram de ce dépôt est produit depuis `4b9a91e` — **le commit même
qu'ingèrent les deux lectures** — et ses 28 arêtes sont justes sur ce qu'elles
montrent. C'est le cas favorable : un schéma daté du commit lu.
