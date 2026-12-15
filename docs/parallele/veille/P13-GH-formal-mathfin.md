# P13 · `formal-applied-math/formal-mathfin` — S'INSPIRER (13/20)

Analysé le 2026-12-15, ligne R103, lot P13. **Le seul des cinq qui passe les trois portes, et
le premier candidat du Parallèle à tomber dans la fourchette que `P0.md` annonçait comme son
épreuve.**

## Fiche d'identité (`gh api`, 2026-12-15)

| | |
| --- | --- |
| Licence | **Apache-2.0** — texte vérifié : 11 344 octets, en-tête standard, **aucune clause additionnelle** (le seul mot « commercial » du fichier est la clause de non-garantie type) |
| Dernier commit de `main` | **2026-12-15T05:28:56Z** — **aujourd'hui**. « Merge pull request #819 from formal-applied-math/integration/dec14-hypertranscendence » |
| Archivé | non — `fork` : non |
| Taille, étoiles | 50 760 Ko, **64 étoiles** |
| Créé | 2026-05-08 |
| Fichiers | **1 593**, dont **1 357 `.lean`**, 70 `.py`, 61 `.md`, 46 `.json` |
| Provenance | Raphael Coelho (auteur du dernier merge), `CITATION.cff`, **arXiv 2606.01356**, **DOI Zenodo 10.5281/zenodo.20477781**, jeu de données Hugging Face |

## Les trois lectures

1. **Gitingest** (CLI) : **au-dessus du seuil, donc ciblé**, comme la règle l'impose. Un
   ingest complet n'a pas été tenté ; l'ingest filtré `-i '*.md' -i '*.toml' -i '*.json' -i
   'LICENSE'` rend déjà **113 fichiers et 794,9 k tokens** (2,6 Mo de texte). Lus : `AGENTS.md`
   entier, `README.md` (via `gh api` — gitingest échoue dessus en `cp1252`), `LICENSE`, et
   quatre corpus de `benchmarks/` ouverts et comptés un par un.
   **Piège d'environnement rencontré et noté** : `python -I` (imposé sur les fichiers
   téléchargés) **ignore `PYTHONIOENCODING`** — mode isolé — donc la console retombe en cp1252
   et casse sur le premier `μ`. Corrigé par `sys.stdout.reconfigure(encoding='utf-8')` **dans**
   le script, pas par l'environnement.
2. **GitDiagram** : `https://gitdiagram.com/formal-applied-math/formal-mathfin` rend
   **HTTP 200, 52 200 octets, `text/html`**, `grep -c flowchart` = **0**.
   **Le diagramme n'est PAS obtenu** — c'est la coquille, cinq fois sur cinq dans cette
   campagne. L'architecture a été recoupée autrement : l'arbre `MathFin/` par l'API, et
   l'« arbre du programme » décrit dans le README.
3. **`gh api`** : ci-dessus.

Aucun code du dépôt n'a été lancé : pas de `lake`, pas de `lean`, pas un seul des 70 `.py`.

## Ce que c'est, mesuré

Une **bibliothèque Lean 4 de mathématiques financières formellement vérifiées**, bâtie sur
Mathlib et sur le paquet BrownianMotion. Le README annonce **1 148 résultats de la littérature**
dans `benchmarks/`, dont **1 100 prouvés en entier**, 19 réénoncés depuis Mathlib
(`library_wrapper`) et **29 « noyaux réduits »** qui prouvent moins que le théorème dont ils
portent le nom — et qui le disent.

**Ce dépôt est tenu comme le nôtre, et plus sévèrement.** Relevé :

- **17 workflows CI** (`build`, `lean-build`, `kernel-replay`, `import-shake`, `ratchet`,
  `comparator`, `ledger-sweep`, `lint`, `downstream`, `hf-publish`…) et **30 fichiers de test
  Python** (`test_router.py`, `test_ledger.py`, `test_values.py`, `test_ratchet.py`,
  `test_readme_claims.py`, `test_doc_standard.py`…).
- Un **registre de vérification** (`verification_ledger.json`) qui enregistre sous quoi chaque
  entrée a été vérifiée pour la dernière fois.
- Une **épingle d'axiomes** à la construction : tout théorème cité par le corpus ne dépend que
  de `propext`, `Classical.choice` et `Quot.sound` ; BrownianMotion ayant ses propres `sorry`,
  l'épingle montre qu'aucun théorème cité n'en dépend.
- Une règle écrite qui est la nôtre, mot pour mot : *« Claims never outrun the Lean: every
  docstring, corpus description and doc paragraph says no more than the statement proves. »*
  C'est « aucun chiffre sans sa mesure », appliqué à des énoncés.
- **`test_readme_claims.py` existe** : le README est testé contre le dépôt. C'est exactement le
  défaut que `CLAUDE.md` documente chez nous sur ses compteurs d'outils MCP, résolu par un test.

**Contrôle fait, et non repris sur parole** : les quatre corpus les plus proches de nos
familles ont été téléchargés et leurs statuts comptés —
`portfolio_and_performance.json` **78/78 `full`**, `risk_measures.json` **64/64 `full`**,
`quantitative_risk_management.json` **84/84 `full`**, `dcf.json` **9 `full` + 2 `reduced_core`**.
La discipline annoncée est donc vérifiée sur **237 entrées**, pas sur les 1 148.

## Les trois portes

| porte | état | mesure |
| --- | --- | --- |
| **A. Accès** | **ouverte** | aucune clé, aucun abonnement, aucun service payant. Balayage des 2,6 Mo de fichiers de contrat : `api_key` 0, `API key` 0, `ANTHROPIC_API` 0, `subscription` 0, `credit card` 0. Les 4 occurrences de « billing » sont **« Billingsley »** (la référence bibliographique), et l'unique « OpenAI » est une **note de métadonnée** créditant le modèle qui a produit une preuve — pas une dépendance d'exécution. |
| **B. Utilité** | ouverte, mais **étroite** | voir la note ci-dessous |
| **C. Licence** | **ouverte** | Apache-2.0, texte standard vérifié |

## La note

| critère | note | mesure |
| ---: | ---: | --- |
| Utilité pour une case précise | **2/5** | Aucune case du terminal ne demande un énoncé vérifié par noyau. Ce qui est réellement utilisable est une **liste de propriétés à éprouver** sur ce que nous calculons déjà. Et le recoupement est partiel : `risk_measures` porte la VaR et la CVaR **gaussiennes** (invariance affine, homogénéité positive, agrégation temporelle), alors que **notre VaR est historique** (`historical_var`, 189 séances, `risk_metrics.py`) — les théorèmes ne portent donc pas sur notre estimateur. |
| Licence | **3/3** | Apache-2.0, permissive, texte non altéré |
| Poids des dépendances | **0/3** | Chaîne Lean 4 + Mathlib + BrownianMotion. `AGENTS.md` écrit lui-même : « Lean runs are memory-heavy: one Lean-loaded process at a time, and Docker images are built by CI, not locally ». **Rien de cela ne peut entrer dans l'image qui sert nos requêtes**, et il n'existe aucun pont Lean → Python. C'est la définition du zéro de `P0.md`. |
| Maintenance | **2/2** | non archivé, dernier commit **le jour même** |
| Tests et CI | **2/2** | 17 workflows, 30 fichiers de test, replay de noyau mensuel, cliquet (`ratchet.json`) |
| Provenance | **2/2** | auteur identifiable, arXiv, DOI Zenodo, `CITATION.cff`, sources nommées entrée par entrée (`metadata.reference`, `citations`) |
| Doublon avec l'existant | **1/2** | voir le compte ci-dessous |
| Coût réseau | **1/1** | aucun appel sortant imposé à l'usage |
| | **13/20** | |

### Le doublon, compté

| ce que porte le corpus | chez nous | état |
| --- | --- | --- |
| `risk_measures` (64) — VaR/CVaR gaussiennes, sous-additivité de l'ES | `historical_var` + `cvar_pct` (`risk_metrics.py`), **et le contrôle hors échantillon** (`var_backtest.py` : Kupiec, Christoffersen, feu de Bâle) | **servi** — et notre estimateur est historique, pas gaussien |
| `quantitative_risk_management` (84) — quantiles, Rockafellar–Uryasev | idem | **servi** |
| `portfolio_and_performance` (78) — Markowitz deux actifs, bêta CAPM, variance à N actifs | `portfolio_risk`, `portfolio_benchmark`, `portfolio_performance`, `beta` (`risk.py`) | **servi** |
| `dcf` (11) — Gordon–Shapiro, valeur de la firme, FTAP escompté | `ticker_dcf`, `ticker_cost_of_capital`, `equity_models.py` (Gordon) | **servi** |
| tout le reste (≈ 900 entrées) — Black–Scholes, américaines, exotiques, sauts, swaptions, DeFi, SVI, Dupire | **rien** | **hors périmètre** : instruments que le terminal n'évalue pas, et que P15 range en « observation seulement » |

Donc : **sur les quatre corpus qui touchent nos familles, 4 sur 4 sont déjà servis** ; et le
reste du dépôt ne correspond à aucune case. Le 1/2 plutôt que 0/2 tient à une chose, et une
seule : **la PREUVE des propriétés n'est pas chez nous** — mais nous ne l'avons jamais
revendiquée, donc ce n'est pas un trou que ce dépôt comblerait.

## Décision

**S'INSPIRER — 13/20.** La barre de `P0.md` est 14 avec au moins 3 en utilité : **les deux
conditions manquent**, et il ne suffirait pas de relever le total, puisque l'utilité à 2
interdit « retenu » à elle seule.

Ce qu'il vaut, dit sans l'enjoliver : **une source d'énoncés et d'hypothèses, pas une
dépendance.** Son apport réel au terminal serait d'armer des tests de propriété sur des
fonctions que nous servons déjà — et il faudrait d'abord que nos estimateurs soient ceux que
les théorèmes visent, ce qui n'est pas le cas pour la VaR.

### Ce que ce dépôt mérite malgré tout qu'on lui prenne

Pas du code — sa **méthode de tenue**, qui recoupe la nôtre et la dépasse sur deux points :

1. **`test_readme_claims.py`** : le README est vérifié contre le dépôt par un test. C'est le
   remède au défaut que `CLAUDE.md` décrit cinq fois sur ses propres compteurs (« ne jamais
   croire la liste »). Le nôtre épingle des compteurs dans les tests ; le leur teste la prose.
2. **Le statut par entrée** (`full` / `library_wrapper` / `reduced_core`), avec la règle « seuls
   `full` et `library_wrapper` peuvent être cités sous le nom du théorème », et un
   `docs/coverage.md` qui liste ce qui manque à chacun des 29 noyaux réduits. C'est notre
   « null honnête » et nos cinq `status` de `/quality`, appliqués à une bibliographie.

## Ce que cette fiche ne prouve pas

- **Les 1 148 entrées n'ont pas été vérifiées** : 237 l'ont été, par lecture de quatre fichiers
  `benchmarks/*.json`. Les chiffres 1 148 / 1 100 / 19 / 29 sont **ceux du README**, non
  recoupés.
- **Aucun `.lean` n'a été lu ni compilé.** L'absence de `sorry` dans `MathFin/`, l'épingle
  d'axiomes et le replay de noyau sont des **affirmations du dépôt**, pas des mesures d'ici.
  Les vérifier demanderait une chaîne Lean, ce que la porte « poids des dépendances » note
  précisément à zéro.
- Le diagramme GitDiagram n'a pas été obtenu.
