# P9 · marimo (`marimo-team/marimo`) — fiche d'évaluation

Mesuré le 2026-12-15. Grille : [`docs/parallele/P0.md`](../../../../../dev/finterminal-back/docs/parallele/P0.md).

Nom vérifié avant ingestion : `gh api repos/marimo-team/marimo` répond 200. **Nom exact.**

## Fiche d'identité (`gh api`, 2026-12-15)

| | valeur mesurée |
| --- | --- |
| licence déclarée | **Apache-2.0** |
| licence lue DANS le dépôt | `LICENSE`, **11 358 octets**, Apache-2.0 **canonique** |
| archivé | non |
| dernier commit de `main` | **2026-12-15T07:47:43Z** (`7e8382b0`) — le jour même |
| créé le | 2023-08-14 |
| étoiles / forks | 23 975 / 1 470 |
| taille | 280 161 Ko |
| langage | Python |
| issues ouvertes | 626 |

## La licence

**Apache-2.0, vérifiée dans le dépôt.** C'est même la copie qui a servi de **référence canonique**
pour contrôler celle de Grist : le `LICENSE` de marimo porte encore le gabarit
`Copyright [yyyy] [name of copyright owner]` dans son annexe, donc le texte n'a pas été touché du
tout. Le balayage de l'arbre complet ne trouve **qu'un seul** fichier de licence — pas de clause
greffée ailleurs, pas de `COMMONS-CLAUSE`, pas de second fichier pour un palier payant.

**Porte C : OUVERTE** — permissive, reprise en code autorisée.
**Porte A : OUVERTE** — `pip install marimo`, aucune clé, aucun compte, aucune carte, aucune
détection de robot.
**Porte B : OUVERTE** — la case « carnets de recherche du quant » est servie telle quelle, et
**avec nos données**, puisque c'est du Python qui importe nos propres modules et appelle nos
propres routes.

## Les trois lectures

**1. Gitingest (ligne de commande).**

```
cd .../ingest/p9 && PYTHONIOENCODING=utf-8 python -m gitingest \
  https://github.com/marimo-team/marimo -i "*.md" -i "pyproject.toml" -o ../marimo.txt
```

Commit `7e8382b02104b1ea5cbf3b0a27588d5ebaf0cf41`, **322 fichiers analysés**, **224,8 k jetons**,
947 454 octets. **Ingestion ciblée, pas le dépôt entier** (280 Mo ; `pnpm-lock.yaml` seul fait
694 513 octets). Même filtrée, c'est l'ingestion la plus lourde des quatre : le dépôt porte cinq
README (anglais, chinois simplifié et traditionnel, japonais, espagnol) et une documentation
MkDocs complète.

**2. GitDiagram.** `https://gitdiagram.com/marimo-team/marimo` → HTTP **200**, **225 615 octets**,
`text/html`, `grep -c flowchart` = **1**. Diagramme **obtenu** : `flowchart TD` — *Notebook editor*
(`app-container.tsx`, `useRunCells.ts`, `chat-panel.tsx`), *Notebook execution* (`app.py`,
`cell_manager.py`, `commands.py`, `session_manager.py`, kernel), *Data and integrations* (éléments
interactifs, `table_manager.py`, **`get_engines.py` pour les moteurs SQL**, backends de stockage
externes), *Configuration and sharing* (gestion de paquets, `manager.py`, stockage de fichiers
virtuels, déploiement en script ou en app, **runtime WASM navigateur** `pyodide_session.py`),
*AI and tooling* (service d'appairage d'agents `main.py`, linting `rule_engine.py`). Généré par
IA, recoupé avec les chemins cités et avec l'arbre du dépôt.

Le diagramme nomme un point qui compte pour P9 : **« External AI agent »** est un acteur de
premier rang, relié à un « Agent pairing service ». Un carnet marimo est conçu pour qu'un agent y
travaille.

**3. `gh api`** : dans la table ci-dessus.

## Le poids — mesuré À SEC, et c'est le chiffre qui porte la fiche

`pyproject.toml` (22 607 octets), `requires-python = ">=3.11"` :

| groupe | compte |
| --- | ---: |
| **`dependencies` (exécution, obligatoires)** | **19** |
| `optional-dependencies` | `sql` 4 · `recommended` 8 · `lsp` 2 · `mcp` 2 · `otel` 4 · `sandbox` 1 |
| `dependency-groups` (dev) | `dev` 11 · `test` 21 · `test-optional` 47 · `typecheck` 32 · `docs` 22 |

Les 19 obligatoires : `click`, `jedi`, `markdown`, `pymdown-extensions`, `pygments`, `tomlkit`,
`pyyaml`, `uvicorn`, `starlette`, `python-multipart`, `websockets`, `typing_extensions`,
`docutils`, `psutil`, `itsdangerous`, `narwhals`, `packaging`, `msgspec`, `pyzmq`.
**Ni pandas, ni numpy, ni matplotlib, ni plotly** — ils sont dans `recommended`, optionnels.

### La résolution réelle contre les épingles du dépôt

C'est la mesure décisive, et elle reprend la méthode déjà écrite dans `CLAUDE.md`
(`pip install --dry-run -c <épingles>`). **Rien n'a été installé.**

Le `.venv` du back porte `fastapi 0.115.0`, `starlette 0.38.6`, `uvicorn 0.32.0`, `pydantic 2.9.2`.

**Sans contrainte** (`pip install --dry-run marimo`) :

> `Would install Markdown-3.11.4 docutils-0.23.1 itsdangerous-2.2.0 jedi-0.20.2 **marimo-0.26.1**
> msgspec-0.23.0 narwhals-2.31.0 parso-0.8.8 psutil-7.2.2 pymdown-extensions-11.0.2 pyzmq-27.3.0
> tomlkit-0.15.3 **uvicorn-0.57.0**`

→ **13 paquets, et une épingle déplacée** : `uvicorn` passerait de 0.32.0 à 0.57.0, parce que
marimo 0.26.1 exige `uvicorn>=0.50.0`.

**Sous les épingles du dépôt** (`requirements.txt` sans les extras, 26 lignes) :

> `Would install Markdown-3.11.4 docutils-0.23.1 itsdangerous-2.2.0 jedi-0.20.2 **marimo-0.26.0**
> msgspec-0.23.0 narwhals-2.31.0 parso-0.8.8 psutil-7.2.2 pymdown-extensions-11.0.2 pyzmq-27.3.0
> tomlkit-0.15.3`

→ **12 paquets, ZÉRO épingle déplacée.** Le résolveur recule d'une version (0.26.0, qui exige
`uvicorn>=0.23.0`) et **`starlette 0.38.6`, `uvicorn 0.32.0`, `fastapi 0.115.0` et `pydantic 2.9.2`
restent intacts** — « Requirement already satisfied » sur les quatre.

**C'est le contraire exact du précédent `gitingest`**, qui avait tiré `starlette 1.10.0` dans
l'interpréteur global et cassé **toute** la suite de tests. marimo déclare `starlette>=0.37.2`
**sans plafond** : sa borne basse est satisfaite par le 0.38.6 déjà installé, donc aucun conflit —
mais **il faut l'épingler**, sans quoi une montée de version reprendra `uvicorn` et le défaut
reviendra par la porte de derrière, sans erreur, comme en octobre.

À comparer au précédent du chantier : **288 paquets plus .NET plus Java** pour un candidat écarté,
contre **12 paquets et zéro épingle déplacée** ici.

## Coût réseau

Mesuré dans les manifestes et la documentation ingérée :

- **aucune télémétrie dans les 19 dépendances d'exécution.** `opentelemetry-*` (4 paquets)
  n'existe que dans l'extra `otel`, à activer explicitement ;
- **molab** (`molab.marimo.io`) est un service hébergé de carnets, gratuit et **promu** dans les
  cinq README — mais c'est un site à visiter, pas un appel que le paquet émet ;
- une seule réserve mesurée, et elle ne concerne qu'un mode précis : l'export WASM **sans
  `--offline`** fait que « the browser uses the default hosted Python runtime » — un runtime servi
  par eux. Avec `--offline`, tout est embarqué (au prix de Playwright et d'un Chromium). Ce mode
  n'est pas celui d'un carnet servi localement.

**Aucun appel sortant imposé par défaut** dans l'usage visé (`marimo edit`, `marimo run`).

## Note sur 20

Portes A, B et C **ouvertes** : la note se fait.

| critère | note | ce qui la fixe |
| ---: | ---: | --- |
| Utilité pour une case précise | **4**/5 | Sert la case « carnets de recherche du quant » **telle quelle, données comprises** : c'est du Python, il importe nos modules, appelle nos routes et nos outils MCP, et les carnets sont **stockés en Python pur donc versionnés dans git** — ce qu'un `.ipynb` ne permet pas. Pas 5 : un carnet n'est **pas** l'espace partagé que le lot demande (ni notes de poste, ni registre, ni relevé, ni les seize postes). Il en couvre une surface, pas l'ensemble. |
| Licence | **3**/3 | Apache-2.0 **canonique**, un seul fichier de licence dans tout l'arbre. |
| Poids des dépendances | **2**/3 | **12 paquets, 0 épingle déplacée** sous les épingles du dépôt — mesuré, pas supposé. Pas 3, et la retenue est volontaire : ce n'est pas « aucune à installer », et surtout l'ancrage « zéro » de la grille vise littéralement « pile de notebook dans l'image qui sert les requêtes ». **La note de 2 vaut sous condition écrite : jamais dans `requirements.txt`, jamais dans l'image du back, et une version épinglée** (0.26.0, celle que les épingles résolvent), faute de quoi `uvicorn` monte en 0.57.0. |
| Maintenance | **2**/2 | Non archivé, dernier commit **le jour de la mesure**, dépôt vivant depuis 2023. |
| Tests et CI | **2**/2 | **35 workflows** (`playwright.yml`, `docs.yml`, `link-check.yml`, `react-doctor.yml`, cinq `release-*`…), **2 005 chemins de test sur 6 725** — le plus gros volume de test des quatre. |
| Provenance | **2**/2 | `marimo-team`, plus `CITATION.cff`, `GOVERNANCE.md` (9 097 octets), `CODEOWNERS`, `CODE_OF_CONDUCT.md`, `SECURITY.md`. C'est la provenance la mieux documentée des quatre. |
| Doublon avec l'existant | **2**/2 | **Rien de tel chez nous.** Le terminal n'a aucune surface de carnet : les mesures de Phase 0 sont des scripts `python -m scripts.*` et des fichiers `docs/phase0/*.md` écrits à la main. Aucun chevauchement. |
| Coût réseau | **1**/1 | Aucun appel sortant imposé ; télémétrie optionnelle ; molab facultatif. |
| **total** | **18/20** | |

**Seuil franchi : 18 ≥ 14 avec 4 en utilité ⇒ RETENU.**

## Rendu

**RETENU — 18/20.** La meilleure note des quatre, et la seule à passer sans réserve de licence.

**Condition écrite, qui fait partie du rendu** : marimo entre dans un fichier d'exigences **à
part** (`requirements-research.txt`, non lu par l'image qui sert les requêtes), **épinglé à
0.26.0**, installé dans un `.venv` de recherche. Le jour où l'épingle monte, refaire le
`pip install --dry-run -c` : c'est la seule mesure qui dit si `uvicorn` bouge, et un `uvicorn`
qui bouge, c'est la suite de tests entière qui tombe à la collecte — le défaut d'octobre, à
l'identique.
