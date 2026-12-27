# AI4Finance-Foundation/FinRobot — retenu (17/20)

Évaluation du 15/12/2026, grille P0, pour le lot P8 du Parallèle (structure des personas + matrice poste × outil × filtre).

## Fiche d'identité

| Fait | Valeur mesurée | Commande qui l'a lue |
|---|---|---|
| Licence | `Apache-2.0` pour le dépôt. **Mais pas pour tout** : le dossier `finrobot_desktop/skills/` (56 compétences) est dérivé de `anthropics/financial-services-plugins` et déclaré **MIT** dans son propre `ATTRIBUTION.md`. Un `TRADEMARK_POLICY.md` et un `NOTICE` s'ajoutent (le NOTICE doit être conservé en cas de redistribution) | `gh api repos/AI4Finance-Foundation/FinRobot --jq '.license.spdx_id'` → `Apache-2.0` ; `finrobot_desktop/skills/ATTRIBUTION.md` lu dans l'ingest (499 octets) ; `NOTICE` lu dans l'ingest |
| Archivé | `false` | `gh api repos/AI4Finance-Foundation/FinRobot --jq '.archived'` |
| Dernier commit (branche `master`) | **2026-12-12T22:20:58Z**, soit 3 jours avant l'évaluation | `gh api 'repos/AI4Finance-Foundation/FinRobot/commits?per_page=1' --jq '.[0].commit.committer.date'` (et **pas** `pushed_at`) |
| Étoiles | 8 582 | `gh api … --jq '.stargazers_count'` |
| Taille | **38 339 Kio** déclarés par l'API. L'ingest, pourtant amputé de `figs/`, des notebooks et des images, pèse encore 8 983 107 octets pour **996 fichiers** et **2,7 M tokens** estimés | `gh api … --jq '.size'` ; `python -m gitingest … -e "figs/*" -e "*.ipynb" -e "*.png" -e "*.jpg"` (sortie : « Files analyzed: 996 », « Estimated tokens: 2.7M »), `ls -la` sur le fichier produit |
| Tests | **374 fichiers de test** dans l'ingest filtré, dont **257 fichiers de test Python** ; côté front, `pytest.ini_options` écarte par défaut les tests réseau (`addopts = "-m 'not integration'"`). Asymétrie à dire : V0 (`finrobot_autogen/`) n'a **qu'un seul** fichier de test (`tests/test_fmp_utils_stable.py`) | comptage sur la carte de fichiers extraite de l'ingest (regex sur `test_*.py`, `tests/`, `*.test.ts(x)`) ; `finrobot_desktop/pyproject.toml` lu dans l'ingest ; arbre gitingest |
| CI | **Un seul workflow, et il est rouge sur `master`.** `.github/workflows/desktop-ci.yml` : matrice Python 3.11/3.12, `ruff check`, `ruff format --check`, **`mypy --strict`**, `pytest tests/unit/` + un job front. **Mais ses `paths` sont limités à `finrobot_desktop/**`** : V0 et V1 ne sont testés par aucune CI. Dernière exécution sur `master` : **`failure`, 2026-12-12T22:21:01Z** — le jour même du dernier commit. Sur les 10 dernières exécutions : **6 succès, 4 échecs** | `gh api repos/AI4Finance-Foundation/FinRobot/contents/.github/workflows --jq '.[].name'` → `desktop-ci.yml` ; contenu lu dans l'ingest ; `gh api 'repos/AI4Finance-Foundation/FinRobot/actions/workflows/desktop-ci.yml/runs?per_page=10' --jq '.workflow_runs[] \| [.conclusion,.created_at,.head_branch] \| @tsv'` |
| Commit ingéré | `02a18989fc45e7ee8dfed140cb6250a5a685a89a` | ligne de log de gitingest |

Auteur : AI4Finance Foundation, organisation identifiable, contact `contact@ai4finance.org` dans `setup.py`, copyright 2024-2026 dans `NOTICE`.

## Ce que le dépôt fait vraiment

Lu dans le code. Le dépôt n'est plus le framework AutoGen de 2024 : c'est un **monorepo à trois générations** qui cohabitent, confirmé par l'arbre et par `setup.py` (« le paquet V0 a été déplacé dans `finrobot_autogen/`, mais le nom d'import reste `finrobot` ») :

- **V0 — `finrobot_autogen/`** : le framework AutoGen d'origine (agents en groupchat, RAG sur les filings SEC, toolkits).
- **V1 — `finrobot_equity/`** : un générateur de rapports web, 9 agents mono-tâche (`company_overview_agent.py`, `risks_agent.py`, `valuation_overview_agent.py`…).
- **V2 — `finrobot_desktop/`** : l'essentiel du dépôt aujourd'hui. Une application de bureau Tauri (React + Rust) devant un backend FastAPI, avec un orchestrateur `pydantic-ai`, une couche de données normalisée, un moteur de valorisation déterministe (DCF, comps, DDM, LBO, SOTP, Monte-Carlo, résidu de revenu) et un store d'artefacts de recherche.

**Les pièces qui servent la case P8, et ce qu'elles valent :**

1. **Huit consignes de poste, en fichiers Markdown séparés du code** — `finrobot_desktop/finrobot/engine/agents/instructions/` : `data_agent.md` (1 729 o), `analysis_agent.md` (1 203 o), `modeling_agent.md` (1 908 o), `synthesis_agent.md` (2 628 o), `report_agent.md` (3 576 o), `bull_agent.md` (2 275 o), `bear_agent.md` (2 109 o), `judge_agent.md` (2 535 o). Un poste = un fichier `.md` chargé par son nom (`instructions/{role}_agent.md`), jamais une chaîne en dur dans le Python. C'est la bonne séparation : la consigne d'un poste se relit et se diffe sans toucher au code.

2. **Le biais est assumé dans la première ligne.** `bear_agent.md` : « You are the short-side PM on the investment committee. » `judge_agent.md` : « You are the chair of the investment committee, responsible for the final verdict after the bull/bear debate. » Pas de neutralité feinte : le poste sait de quel côté il plaide, et c'est le dispositif (débat + juge) qui fait l'équilibre, pas le prompt.

3. **Un bloc « Iron rules » = exactement « ce qu'il n'a pas le droit de dire ».** Dans `bear_agent.md`, textuellement :
   - « Every argument must attach at least one evidence_id, and that evidence_id must come from the given evidence set — do not fabricate one. »
   - « **You may not write any number yourself** — to cite a number, cite its evidence_id and the render layer fills in the real value. »
   - « Do not twist bullish evidence into a bearish reason to pad the count. Better to have only 1 solid argument than to manufacture a second, strained one — intellectual dishonesty will be bounced by the verification layer and the judge. »
   - et une règle anti-tautologie : traduire « le nombre est sous le prix » en « le marché le survalorise » est circulaire et sera rejeté ; la thèse doit nommer l'hypothèse porteuse (WACC, vitesse de décroissance de la croissance, bêta).
   
   Le poste a aussi **le droit explicite de ne rien dire** : « If the evidence supports only 1 point, raise only 1; if nothing is supportable, return an empty arguments list. » Il n'y a pas de quota d'arguments.

4. **La discipline de chiffre, avec des exemples de ce qui est interdit.** `analysis_agent.md` : « "EV 800B" is forbidden; "EV USD 800B" is correct » ; « "EV/EBITDA 18x" is forbidden; "EV/LTM EBITDA 18x" is correct ». `data_agent.md` impose trois étiquettes sur chaque figure (devise, base de période TTM/LTM/FY/Q, unité B/M/%/x) et, à défaut, oblige à marquer « currency/period unknown » **plutôt que de sortir un nombre nu**. Et : « Do not claim a source, timestamp, or retrieval action unless it appears in the prompt or tool result. »

5. **La matrice poste × outil, en vrai mais minuscule.** `engine/agents/factory.py` crée un agent par rôle à partir de la liste `SUB_AGENT_ROLES = ("data", "analysis", "modeling", "synthesis", "report")`, tous sur **un seul modèle** (« there are no per-role overrides »), puis : « **Only the 'data' agent gets the query_financial_data tool** ». Un poste, un outil, et un seul poste y a droit. La matrice fait une case, mais elle est appliquée, pas documentée.

6. **La matrice poste × outil × filtre, déclarée et… pas appliquée.** `engine/skills/spec.py` donne à chaque compétence des champs `requires_data`, `requires_tools`, `requires_skills` — suivis chacun du commentaire « **parsed but not enforced** until P1b / P2c / P3a ». C'est une matrice annoncée dans un modèle Pydantic dont rien ne vérifie les entrées. À reprendre comme intention, pas comme mise en œuvre : chez nous, un droit déclaré et non contraint est un droit qui n'existe pas.

7. **Les filtres de méthode, par sujet.** `engine/skills/pipeline_methodology.py` (10 168 o) tient un dictionnaire `_PIPELINE_SAFE_METHODOLOGY` : pour chaque méthodologie, un cadre et surtout une liste d'interdits de conclusion. Exemple sur `competitive-analysis` : « Do not say the subject trades at a premium/discount to peers unless the subject company's own comparable multiple is explicitly supplied. Peer multiples alone support peer positioning, not the subject's relative multiple. » Et sur `initiating-coverage` : « Do not fill the gap from model memory. » C'est, poste par poste, la liste de ce qu'on ne peut pas affirmer sans la preuve en main.

8. **Une bibliothèque de 56 compétences de méthode, rangées par métier** — `finrobot_desktop/skills/` : `equity-research/` (9), `financial-analysis/` (11), `investment-banking/` (9), `private-equity/` (10), `wealth-management/` (6), `partner-lseg/` (8), `partner-spglobal/` (3). Chaque `SKILL.md` a un frontmatter (`id`, `name`, `version`, `author`, `domain`, `triggers`, `requires_*`) et un corps Markdown. **Elles ne sont pas de FinRobot** : `ATTRIBUTION.md` dit qu'elles viennent de `anthropics/financial-services-plugins`, sous MIT, converties automatiquement le 2026-03-31, « Content unchanged ».

9. **Les ancêtres, pour mémoire.** V0 `finrobot_autogen/finrobot/agents/agent_library.py` (6 003 o) est la forme la plus littérale de la matrice : une liste de dictionnaires `{"name", "profile", "toolkits": [FinnHubUtils.get_company_profile, YFinanceUtils.get_stock_data, …]}`, repliée en `library = {d["name"]: d for d in library}`. Mais sur 10 postes, **2 seulement portent des `toolkits`** (`Market_Analyst`, `Expert_Investor`) ; les 8 autres sont des profils génériques de 2024 (« Software_Developer », « IT_Specialist ») sans outil ni biais. Et le fichier commence par `from finrobot.data_source import *` — un import étoile, dans le fichier qui définit les postes.

**Ce que le dépôt fait et qu'on ne veut surtout pas.** `judge_agent.md` impose un verdict directionnel et **interdit l'abstention**, textuellement : « call: one of BUY / HOLD / SELL — **you must always place a definite directional bet. There is no "review" / "abstain" option** » et « **Never refuse to call.** When evidence is weak or the sides are evenly matched, still issue BUY/HOLD/SELL and signal the uncertainty through a low conviction […] the system widens the margin of safety for you; it never withholds the call. » C'est l'exact contraire de la doctrine FinTerminal — et c'est d'autant plus notable que le même dépôt autorise ses postes *plaidants* à rendre une liste vide : le droit de se taire existe en bas de la chaîne et disparaît au sommet. C'est précisément la décision qu'on inverse chez nous.

## Le schéma

**Obtenu.** WebFetch sur `https://gitdiagram.com/AI4Finance-Foundation/FinRobot` a rendu un Mermaid complet (pas un écran de chargement) : « Desktop research », « Research engine », « Data and compute », « Research state » et « Earlier generations ».

Recoupement avec le code :
- **Juste, et utile** : le schéma est le seul endroit qui dit d'emblée que le dépôt a trois générations superposées, avec V0 et V1 rangés dans un sous-graphe « Earlier generations ». L'arbre et `setup.py` le confirment. Les chemins cliquables pointent vers des fichiers qui existent réellement (vérifié sur `engine/orchestrator.py`, `engine/skills/pipeline_methodology.py`, `agents/workflow.py`).
- **Imprécis** : le nœud « Methodology skills » renvoie à `pipeline_methodology.py` seul, alors que la vraie mécanique de compétences est le trio `skills/loader.py` + `skills/registry.py` + `skills/spec.py` lisant une arborescence de 56 `SKILL.md` — le schéma confond le dictionnaire de garde-fous en dur et le registre de fichiers.
- **Absent du schéma** : **les 8 consignes de poste** (`engine/agents/instructions/*.md`) et `engine/agents/factory.py` n'apparaissent nulle part. Le sous-agent par rôle, la règle « seul le data agent a l'outil », le trio bull/bear/judge — c'est-à-dire toute la case P8 — sont invisibles sur le diagramme. La page le reconnaît à demi : « Older-generation connections are drawn only from README descriptions, because their full runtime wiring was not sampled », et « it is an AI-generated overview and should be checked against the source ».

## Les trois portes

**Porte A — Accès : OUVERTE pour ce qu'on reprend ; FERMÉE sur 11 des 56 compétences et sur leur couche données.**
- Ce qu'on reprend (8 fichiers Markdown de consigne, un patron de fabrique de 20 lignes, un dictionnaire de garde-fous) a été lu par un `git clone` anonyme : 996 fichiers, 8 983 107 octets, aucun compte, aucune clé, aucune détection de robot rencontrée. Apache-2.0 autorise la reprise, avec conservation du `NOTICE`.
- **Fermée** sur `skills/partner-lseg/` (8) et `skills/partner-spglobal/` (3) : lu dans `partner-lseg/equity-research/SKILL.md`, ces compétences sont écrites autour d'outils MCP de **LSEG** (`qa_ibes_consensus` — consensus IBES, `qa_company_f…`), données sous licence commerciale. Ces 11 compétences-là sont écartées par la porte A et ne sont pas notées. Les 45 autres (`equity-research`, `financial-analysis`, `investment-banking`, `private-equity`, `wealth-management`) ne supposent aucun fournisseur payant.
- **Fermée aussi** sur leur couche données si on voulait la reprendre : le `NOTICE` liste « Financial Modeling Prep API (**Commercial**) » parmi les tiers, et `engine/data/providers/` contient `fmp_provider.py`, `finnhub_provider.py`, `adanos_provider.py` à côté de `yfinance_provider.py` et `edgar_provider.py`. On ne la reprend pas.
- Le `TRADEMARK_POLICY.md` restreint l'usage du **nom et du logo** « FinRobot » / « AI4Finance » dans un produit dérivé ; il ne restreint pas la réutilisation du code. On ne nomme rien « FinRobot », donc sans effet.

**Porte B — Utilité : OUVERTE.** La case est servie, et par du code lu, pas par le README : 8 consignes de poste avec biais assumé, question récurrente et bloc d'interdits (point 3 et 4 ci-dessus) ; une matrice poste × outil appliquée en une case (point 5) ; une matrice poste × outil × filtre déclarée (point 6) ; des filtres de conclusion par méthode (point 7). Ce que le dépôt calcule à cet endroit est bien ce que la case demande. Le verdict du juge, lui, ne sert pas la case — mais il ne la ferme pas : il sert de contre-exemple nommé.

**Porte C — Licence : OUVERTE.** `Apache-2.0` pour le dépôt (lu par `gh api … --jq '.license.spdx_id'`, confirmé par `LICENSE`, `NOTICE`, `setup.py` et les deux `pyproject.toml`), `MIT` pour `skills/` (lu dans `ATTRIBUTION.md`). Deux licences permissives : ni absente, ni AGPL, ni GPL. On peut reprendre le code et le texte, à charge de conserver les avis de licence et le `NOTICE`.

Aucune porte fermée sur le périmètre retenu → on note. Les 11 compétences partenaires sont écartées par la porte A et ne sont pas notées, conformément à la règle.

## La note sur 20

| Critère | Note | Mesure |
|---|---|---|
| Utilité pour une case précise | **4** / 5 | Les deux moitiés de la case sont touchées, aucune n'est pleine. Côté personas : 8 fichiers de consigne séparés du code, biais assumé en première ligne, bloc « Iron rules » avec exemples d'énoncés **interdits** — le meilleur matériau des deux dépôts sur « ce qu'il n'a pas le droit de dire ». Côté matrice : elle est **appliquée sur une seule case** (`factory.py` : seul le data agent a l'outil) et **déclarée sans être contrainte** pour le reste (`spec.py` : `requires_tools` « parsed but not enforced »). Et une pièce centrale du dépôt (le juge) est à l'opposé de la doctrine. |
| Licence | **3** / 3 | Apache-2.0 (dépôt) + MIT (`skills/`), deux permissives = plein. |
| Poids des dépendances | **3** / 3 | Pour la reprise visée : **zéro paquet à installer** — ce sont 8 fichiers Markdown, un patron de 20 lignes et un dictionnaire de texte. À dire franchement : installer `finrobot_desktop` ferait entrer `matplotlib>=3.8` (pile de tracé), `pydantic-ai`, `edgartools`, `keyring`, `rank-bm25`, `ddgs`, plus en option `backtrader` et `pyinstaller`, et le front est une application Tauri (Rust + React + Playwright + lingui) — ce cas vaudrait **0**. On ne l'installe pas, donc 3. |
| Maintenance | **2** / 2 | Non archivé (`.archived` = `false`) **et** dernier commit du `2026-12-12T22:20:58Z`, soit 3 jours avant l'évaluation — très en deçà des 6 mois = plein. |
| Tests et CI | **1** / 2 | 257 fichiers de test Python, `mypy --strict` dans la CI, des tests par propriété (`hypothesis`), un marqueur `integration` qui isole les appels réseau : la discipline existe. Mais **la dernière exécution de CI sur `master` est en échec** (`failure`, 2026-12-12T22:21:01Z, le jour du dernier commit), **4 des 10 dernières exécutions ont échoué**, et les `paths` du workflow excluent V0 et V1 — dont le `agent_library.py` qu'on vient lire. Demi-case. |
| Provenance | **2** / 2 | Organisation identifiable et joignable (AI4Finance Foundation, `contact@ai4finance.org`, `NOTICE` daté), sources de données nommées une par une (`fmp_provider`, `finnhub_provider`, `yfinance_provider`, `edgar_provider`, `adanos_provider`) **et** le caractère commercial de FMP déclaré dans le `NOTICE`. Les compétences reprises à autrui sont attribuées avec leur auteur, leur licence, leur date de conversion et un `UPSTREAM_VERSION.txt`. C'est de la provenance exemplaire. |
| Doublon avec l'existant | **2** / 2 | Sur la case visée, rien de tel chez nous : FinTerminal n'a pas d'ossature écrite de consigne de poste ni de bloc d'interdits par poste. À signaler cependant : leur trio bull/bear/juge **fait doublon** avec notre comité noté et nos deux vetos, et il est plus pauvre (3 postes contre 16, un juge qui ne peut pas s'abstenir) — ce n'est pas ce qu'on reprend. |
| Coût réseau | **0** / 1 | **38 339 Kio** annoncés par l'API ; l'ingest, déjà amputé des figures, des notebooks et des images, pèse encore 8 983 107 octets pour 996 fichiers et **2,7 M tokens** — soit onze fois le poids de l'autre dépôt évalué, pour en extraire **8 fichiers Markdown et deux fichiers Python**. Une seconde passe ciblée (`-i`) aurait été nécessaire si la carte de fichiers n'avait pas suffi. Le critère existe pour mesurer ça : 0. |
| **Total** | **17 / 20** | |

Seuil : ≥ 14 **et** utilité ≥ 3 → **retenu** (17/20, utilité 4).

## Décision

**Retenu.** Ce qu'on en reprend, fichier par fichier :

1. **`finrobot_desktop/finrobot/engine/agents/instructions/*.md` → la consigne de poste vit dans un fichier, pas dans le code.** Huit fichiers, un par poste, chargés par leur nom (`instructions/{role}_agent.md`). À transposer tel quel pour nos 16 postes : une consigne de poste se relit, se diffe et se fait relire sans ouvrir le Python. C'est la décision d'architecture la plus directement applicable des deux dépôts.

2. **`bear_agent.md` → le bloc « Iron rules », et surtout trois de ses règles.**
   - **« You may not write any number yourself — to cite a number, cite its evidence_id and the render layer fills in the real value. »** C'est la réponse structurelle au problème que FinTerminal connaît déjà : un poste qui écrit un chiffre peut l'inventer ; un poste qui cite un identifiant de preuve ne le peut pas, et la couche de rendu met la vraie valeur. À croiser avec notre règle « aucun chiffre sans sa mesure » : c'est la même règle, rendue impossible à enfreindre.
   - **Le droit de ne rien dire, sans quota** : « if nothing is supportable, return an empty arguments list », et « Better to have only 1 solid argument than to manufacture a second, strained one ». Avec son corollaire côté juge : un poste qui apporte un seul argument n'est pas un poste faible, c'est un poste honnête — « do not mechanically tilt to the other side ».
   - **La règle anti-tautologie** : une thèse de valorisation doit nommer l'hypothèse porteuse (WACC, vitesse de décroissance de la croissance, bêta), pas seulement constater que le prix est au-dessus ou en dessous. « Merely translating "number is below the current price" into "the market overvalues it" is tautological and adds nothing. »

3. **`data_agent.md` et `analysis_agent.md` → le bloc « labeling discipline », avec ses exemples d'énoncés interdits.** Trois étiquettes obligatoires sur chaque figure (devise, base de période, unité), et à défaut l'obligation de marquer « currency/period unknown » plutôt que de sortir un nombre nu. La forme « X is forbidden; Y is correct » est bien plus efficace qu'une consigne abstraite, et s'adapte directement à notre format FR et à la règle zéro donnée fictive. Également à garder : « Do not claim a source, timestamp, or retrieval action unless it appears in the prompt or tool result » — un poste n'a pas le droit de prétendre avoir consulté une source.

4. **`finrobot_desktop/finrobot/engine/agents/factory.py` → le patron de la matrice poste × outil.** Une liste de rôles, une consigne lue par nom de rôle, et les outils **accordés nommément à un poste et à un seul**. Vingt lignes. À reprendre dans l'esprit, en élargissant à nos 16 postes et à nos plus de 100 outils MCP : chaque poste ne voit que les outils qu'on lui accorde, et cette liste est une donnée, pas une phrase dans son prompt.
   À reprendre aussi, c'est dans le même fichier : la distinction **erreur que le modèle peut corriger / erreur qu'il ne peut pas**. Un `data_type` hors énumération lève un `ModelRetry` (le modèle peut se reprendre) ; un ticker invalide revient en chaîne d'erreur (symbole halluciné, le modèle ne se corrigera pas). Et le commentaire qui dit pourquoi : une `ValueError` nue à cet endroit faisait brûler l'étape entière du pipeline.

5. **`finrobot_desktop/finrobot/engine/skills/pipeline_methodology.py` → les interdits de conclusion, par sujet.** Un dictionnaire sujet → cadre + liste de ce qu'on ne peut pas conclure sans la preuve en main. La règle modèle, à transposer presque mot pour mot : « ne dis pas que le sujet se traite avec une prime ou une décote face à ses pairs tant que son propre multiple comparable n'est pas fourni ; les multiples des pairs justifient le positionnement des pairs, pas le multiple relatif du sujet ». Et « Do not fill the gap from model memory ».

6. **`finrobot_desktop/finrobot/engine/skills/spec.py` → l'intention, et la leçon de son échec.** Les champs `requires_data` / `requires_tools` / `requires_skills` sont la bonne forme de la matrice poste × outil × filtre. Mais ils sont « parsed but not enforced » depuis le 31/03/2026. **La leçon se reprend avec le patron** : chez nous, ces listes seront contraintes à la construction du poste (à la manière du registre de l'autre dépôt, qui lève une erreur quand un poste ne déclare pas ses droits), ou elles ne seront pas écrites du tout. Un droit déclaré que rien ne vérifie est pire qu'un droit absent : il rassure à tort.

7. **`finrobot_desktop/skills/ATTRIBUTION.md` → une piste, pas une reprise.** Les 45 compétences de méthode non-partenaires sont intéressantes pour la matrice poste × méthode, mais elles ne sont **pas** de FinRobot : elles viennent de `anthropics/financial-services-plugins`, sous MIT. **À aller chercher en amont, pas ici** : le passage par FinRobot ajoute une conversion automatique et une couche de confiance sans rien apporter. À évaluer séparément si le besoin se confirme.

**Ce qu'on ne reprend pas, et pourquoi, explicitement :**
- **`judge_agent.md` en entier.** « You must always place a definite directional bet. There is no "review" / "abstain" option » et « Never refuse to call » : le poste le plus haut de leur chaîne a l'interdiction de s'abstenir. La doctrine FinTerminal est l'inverse — le terminal mesure, il ne conseille jamais un achat. **À garder comme contre-exemple nommé dans notre propre consigne de poste de comité** : si leurs plaideurs ont le droit de rendre une liste vide, leur juge doit avoir le droit de rendre « pas de conclusion ».
- `skills/partner-lseg/` (8) et `skills/partner-spglobal/` (3) : écrites autour d'outils MCP LSEG / S&P Global sous licence commerciale. Porte A fermée, non notées.
- Toute la couche `engine/data/providers/` : FMP est déclaré commercial dans leur propre `NOTICE`. FinTerminal a déjà ses sources.
- `engine/compute/` (DCF, comps, LBO, SOTP, Monte-Carlo, WACC, résidu de revenu) et `engine/pipelines/` : doublon franc avec `ticker_dcf`, `ticker_cost_of_capital`, `ticker_equity_valuation`, `ticker_relative_valuation` déjà en production.
- V0 `finrobot_autogen/finrobot/agents/agent_library.py` : la forme littérale de la matrice, mais 8 postes sur 10 sont des profils génériques de 2024 sans outil ni biais, et le fichier s'ouvre sur un `from finrobot.data_source import *`. L'idée du dictionnaire `{nom: {profil, toolkits}}` est déjà mieux rendue par `factory.py`.
- V1 `finrobot_equity/` et tout `finrobot_desktop/desktop/` (Tauri, React, Playwright, lingui) : hors sujet pour P8, et FinTerminal a son front.

## Ce que cette fiche ne prouve pas

- **Je n'ai exécuté aucune ligne du dépôt** — règle du projet. Je n'ai donc pas vérifié que leurs tests passent ; je sais seulement, par l'API Actions, que **la CI est rouge sur `master`**. Je n'ai **pas** ouvert les logs de cette exécution : je ne sais pas quel job a échoué (backend ou frontend), ni si l'échec touche la partie qu'on reprend. Il porte sur `finrobot_desktop/**`, qui contient bien les 8 consignes de poste — mais celles-ci sont du Markdown, qu'aucune étape de la CI ne teste.
- Je n'ai pas lu les 996 fichiers, et je n'aurais pas pu : 2,7 M tokens. J'ai lu intégralement 11 fichiers (4 des 8 consignes de poste — `data`, `analysis`, `bear`, `judge` —, `factory.py`, `skills/spec.py`, `skills/registry.py`, `ATTRIBUTION.md`, `UPSTREAM_VERSION.txt`, `NOTICE`, `desktop-ci.yml`), les 2 600 premiers octets de `pipeline_methodology.py` sur 10 168, les 1 500 premiers d'un `SKILL.md`, et `agent_library.py`. **Les 4 autres consignes de poste** (`modeling`, `synthesis`, `report`, **`bull`**) sont connues par leur nom et leur taille seulement : je décris le bloc « Iron rules » d'après `bear_agent.md`, et je n'ai pas vérifié que `bull_agent.md` porte bien le bloc symétrique.
- Le comptage « 374 fichiers de test, 257 en Python » et « 56 compétences » porte sur **l'ingest filtré** (figures, notebooks et images exclus), pas sur l'état réel du dépôt. Le chiffre de 56 compétences vient de leur propre `UPSTREAM_VERSION.txt`, pas de mon comptage de l'arbre.
- L'affirmation « seul le data agent a l'outil » est vraie de `create_sub_agents` dans `factory.py`. Je n'ai **pas** lu `engine/orchestrator.py` : le commentaire du code mentionne « the lead orchestrator's same-named tool », donc l'agent chef dispose vraisemblablement du même outil par un autre chemin. La matrice est peut-être moins stricte que ce que `factory.py` laisse croire.
- Je n'ai pas vérifié que `requires_tools` est toujours non contraint aujourd'hui : je cite les commentaires de `spec.py` (« not enforced until P2c »), pas une recherche d'usage dans les 996 fichiers.
- `README.md` n'a pas pu être lu : la console a refusé son décodage (`'cp1252' codec can't decode byte 0x90`). Ce n'est pas gênant ici — la consigne était de lire le code, pas le README — mais aucune affirmation de cette fiche ne s'appuie dessus.
- Les 8 582 étoiles ne mesurent rien sur la qualité du code ; je les note parce que la fiche d'identité les demande.
- Le schéma GitDiagram est généré par IA. Les deux écarts relevés sont ceux que j'ai pu recouper ; il peut en rester.
- **Aucune qualité de sortie mesurée** : rien ici ne dit que ces consignes produisent de bonnes analyses, seulement qu'elles sont bien structurées et explicites sur leurs interdits.
- Rien n'a été modifié, branché ou commité dans `finterminal-back`.

---

## Relecture du 2026-12-27 (R98) — la porte B rouverte, et 111 fichiers perdus

**Cette fiche existait déjà quand R98 a été ouvert**, et la ligne de la file
disait « jamais mesurés ». Faux : la mesure du 15/12 est ci-dessus. Le même
défaut qu'en R93, répété au lot suivant — le détail est dans le post-scriptum
jumeau de `P8-ai-hedge-fund.md`.

### LA PORTE B : LA RELECTURE S'EST TROMPÉE, ET LA FICHE DU 15/12 AVAIT RAISON

C'est le point à retenir de cette relecture, et il est contre elle. R98 a conclu
**« ÉCARTÉ, porte B fermée »**, au motif que le livrable obligatoire du juge est
un `BUY` / `HOLD` / `SELL` dont l'abstention est explicitement interdite. Le
raisonnement a l'air solide, et il est faux pour une raison simple : **la porte B
juge l'adéquation du dépôt à LA CASE QU'ON SERT, pas la nature de son produit
fini.** La case P8 demande *la structure des personas* ; ce qu'on en reprend,
ce sont huit fichiers de consigne et un patron de fabrique. Le juge n'est pas
repris — la fiche du 15/12 l'écrit déjà noir sur blanc :

> « Le verdict du juge, lui, ne sert pas la case — mais il ne la ferme pas : il
> sert de contre-exemple nommé. »

Le précédent invoqué par R98 ne s'applique pas : `claude-equity-research` a été
écarté parce que **le verdict ÉTAIT la chose à reprendre**. Ici il est la pièce
qu'on laisse. **Le 17/20 et le « retenu » tiennent donc, et ne sont pas
révisés.**

Ce que la relecture apporte sur ce point est une **formulation**, pas un
verdict : la contradiction est **interne au dépôt**, et elle mérite d'être dite
comme telle. Son agent taureau a le droit de rendre une liste d'arguments vide
(« there is no lower bound… if nothing is supportable, return an empty arguments
list »), quand son juge n'a pas le droit de ne pas trancher (« There is no
"review" / "abstain" option », « **Never refuse to call** »). **La couche qui
rassemble la preuve peut s'abstenir ; celle qui conclut ne peut pas.** C'est
exactement la ligne de partage entre ce qu'on reprend et ce qu'on laisse.

### Le défaut d'ingestion, et c'est ici qu'il est le plus lourd du dépôt

La lecture du 15/12 s'est faite par `git clone` anonyme (996 fichiers,
8 983 107 octets) ; celle du 27/12 par gitingest, deux fois, au commit
`6b1a4f7588b9` :

| | sans `PYTHONUTF8=1` | avec |
|---|---:|---:|
| fichiers annoncés | 649 | **649** |
| erreurs `Error reading file with 'cp1252'` | **111** | **0** |
| octets | 5 001 028 | **8 186 700** |
| jetons annoncés | 1,2 M | **1,9 M** |

La commande, et son contrôle — sans lequel rien ne distingue les deux colonnes :

```
PYTHONUTF8=1 PYTHONIOENCODING=utf-8 python -m gitingest <url> -o <repo>.txt
grep -c "Error reading file with" <repo>.txt   # doit rendre 0
```

**Cent onze fichiers remplacés en silence par un message d'erreur, pour le même
compte annoncé, et 58 % de contenu en moins.** C'est le pire des quatre dépôts
mesurés (R93 : `pyvar` et `claude-equity-research` ; R98 : celui-ci et
`ai-hedge-fund`) — **quatre sur quatre**, donc le comportement par défaut de
l'outil sur cette machine, et non un cas particulier.

Conséquence pour la fiche ci-dessus : **elle n'est pas concernée**, ayant lu par
`git clone`. C'est même l'enseignement utile — un `git clone` ne perd rien, et
c'est gitingest qui introduit le défaut.

### Le schéma, recoupé une seconde fois

La fiche du 15/12 relevait déjà que **les huit consignes de poste sont absentes
du schéma**. La relecture le chiffre : le mot `judge` apparaît **47 fois dans le
code et zéro fois dans le schéma**, lequel est daté du **2026-11-03** pour un
dernier commit du **2026-12-24** — sept semaines de retard. S'en tenir au schéma
aurait fait manquer toute la case P8, et c'est précisément ce que la doctrine
prévoit quand elle dit de recouper le schéma contre le code.
