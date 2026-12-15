# `google-research/timesfm` — grille P0, lot P13 (ligne R110)

Mesuré le 2026-12-15. **Rendu : écarté par la porte B. Non noté** — P0 :
« on ne note pas ce qu'une porte a fermé ».

## Les trois lectures

1. **Gitingest (ligne de commande)** — `-i "*.md,*.toml,*.txt,*.yml,*.yaml,*.cfg"` :
   **23 fichiers, 19,9 k tokens**, commit `918df02`. Dépôt de 4,3 Mo, lu en une
   passe pour les fichiers de contrat. **Non ingéré, donc non lu** : `src/timesfm`
   (le modèle lui-même), `v1/` (les versions archivées) et `tests/`.
2. **GitDiagram** — `https://gitdiagram.com/google-research/timesfm` : HTTP
   **200**, **200 482 octets**, `text/html; charset=utf-8`,
   `grep -c flowchart` = **1**. Le diagramme est bien dans la page. Il montre
   **un seul acteur** — `node_user(("Forecast caller"))` — qui entre par
   `node_v3api["Forecast API"]` ou `node_mlxapi`, et **aucun nœud de source de
   données, aucun nœud de courtier, aucun nœud de décision**. Recoupé avec le
   code : les dépendances du `pyproject.toml` sont `numpy`, `huggingface_hub`,
   `safetensors` — rien qui sache lire un prix. **Le diagramme dit vrai : TimesFM
   ne connaît pas la notion de titre, il prend des tableaux de nombres.**
3. **Fiche d'identité `gh api`** :
   | champ | valeur |
   | --- | --- |
   | licence du **code** | **Apache-2.0** (`.license.spdx_id`) |
   | dernier commit de `master` | **2026-11-13T04:53:10Z** |
   | archivé | **non** |
   | étoiles / taille | 36 385 / 4 283 Ko |
   | `pushed_at` (non retenu) | 2026-11-13T04:53:12Z |

## Porte B — FERMÉE, et c'est la seule chose à retenir de ce candidat

La doctrine du terminal est déjà écrite, mesurée, et appliquée à un cas
identique. `CLAUDE.md`, section « Séries écartées », au sujet de `GDPNOW` :

> « vivante, mais c'est l'**estimation d'un modèle** pour un trimestre non
> publié : une prévision, et **la doctrine écarte les prévisions** »

TimesFM ne produit **rien d'autre** que des prévisions. Il n'y a pas de
sous-ensemble à sauver comme chez gs-quant : son unique sortie est un horizon
futur, assorti de quantiles. Ce que la case demanderait (un fait daté, avec sa
source et sa fraîcheur) et ce que le dépôt calcule (une extrapolation) ne sont
pas la même chose. **Porte B fermée. Pas de note.**

### La frontière entre « prévoir une série » et « conseiller un achat »

C'est la question que le lot pose, et elle se tranche par **trois critères
cumulatifs**, pas par l'intention de celui qui publie.

**1. Si la grandeur prévue est négociable, la prévision EST un conseil.**
Un prix prévu à 12 mois, avec sa médiane et ses quantiles, se lit exactement
comme un objectif de cours — même sans le mot « acheter », même avec un
avertissement. Le dépôt le prouve de lui-même : `/price-target` chez nous relaie
l'objectif des courtiers **comme donnée tierce datée** et n'en fabrique jamais ;
produire le nôtre avec TimesFM contournerait cette règle par la porte de service.
Et le terminal a déjà écarté deux dépôts pour avoir rendu un
`bullish/bearish` (R105, lots.md §36). Un quantile à 90 % sur un cours est le
même objet sous une autre notation.

**2. Si la grandeur prévue n'est pas négociable, la prévision reste un fait
fabriqué, et le terminal ne sert pas de faits fabriqués.**
C'est le cas `GDPNOW` : personne n'achète le PIB, et la série a quand même été
écartée. La raison n'est pas le risque de conseil, c'est que **rien dans un
nombre servi ne distingue une mesure d'une estimation** une fois qu'il est dans
un tableau. Le terminal sert des observations publiées, avec `data_age_days` et
`source` ; une prévision n'a ni l'une ni l'autre.

**3. Le seul usage admissible d'un modèle de prévision ici serait un usage
qui n'est JAMAIS servi.**
Une prévision peut légitimement servir de **repère contrefactuel interne** : une
ligne de base saisonnière contre laquelle dater une rupture, un test de
« cette observation est-elle hors du régime habituel ». Dans cet emploi la
prévision n'est pas le livrable, elle est le témoin, et ce qui sort est une
observation accompagnée d'un écart. **Mais** : (a) rien de tel n'est demandé par
une case du Parallèle, (b) la spécification **S5** exigerait une réplication sur
un jeu témoin avant qu'un tel chiffre soit servi, et (c) le coût d'entrée (voir
ci-dessous) est hors de proportion avec le bénéfice. L'usage reste donc
théorique, et **la frontière doit être écrite dans la charte P11, pas
re-plaidée modèle par modèle.**

**Formulation à porter dans la charte** : *le terminal ne sert aucune valeur
future. Une valeur future ne peut exister qu'à l'intérieur d'un calcul, comme
témoin, et ce qui sort du calcul est une observation publiée accompagnée de son
écart au témoin, jamais le témoin lui-même.*

## Porte C — le produit commercial, et il est explicite

**`gh api` rend `Apache-2.0` sur le dépôt. C'est vrai pour le code et faux pour
les poids du modèle courant.** Mesuré sur l'API Hugging Face :

| dépôt de poids | `cardData.license` | téléchargements | dernière modif. |
| --- | --- | ---: | --- |
| `google/timesfm-2.5-200m-pytorch` | **apache-2.0** | 2 102 709 | 2025-10-02 |
| `google/timesfm-3.0-pytorch` | **other** | 356 787 | 2026-11-27 |

Le « other » est la `timesfm-non-commercial-license-v1.0`, lue sur
`https://huggingface.co/google/timesfm-3.0-pytorch/raw/main/LICENSE` :

- « You may only access, use, or create Derivatives of the TimesFM Model for
  **Non-Commercial Purposes** » ;
- non-commercial = « use for testing, evaluation, or research **not tied to**
  commercial gain, **production deployment**, or revenue generation » ;
- l'usage « in whole or in part for any commercial or **production** purposes »
  est interdit ;
- la redistribution du modèle ou d'un dérivé est restreinte.

Et le `README.md` du dépôt le double d'une porte de sortie payante, mot pour mot :

> « **Commercial & Production Use:** Commercial and production use of TimesFM 3.0
> is **fully permitted** through authorized Google Cloud services, including
> BigQuery ML »

**C'est le patron à nommer** : code libre en vitrine, poids courants sous licence
restrictive, et le seul chemin de production autorisé passe par le nuage payant
de l'éditeur. **FinTerminal est déployé en production** (Railway) ; que le
service ne génère aucun revenu ne suffit pas, la licence interdit le
« production deployment » lui-même. **Les poids 3.0 sont donc fermés pour nous.**
Les poids **2.5 restent Apache-2.0** et seraient, eux, reprenables — mais la
porte B les écarte de toute façon.

## Le coût d'entrée, mesuré à sec (pour mémoire, la porte ayant déjà tranché)

`pip install --dry-run -c <épingles du back> "timesfm[torch]"` : **aucun conflit**,
et **12 paquets** installés —
`torch-2.15.0`, `sympy-1.14.0`, `networkx-3.7`, `mpmath-1.3.0`,
`huggingface_hub-2.7.0`, `hf-xet-1.8.2`, `httpx2-2.18.1`, `httpcore2-2.18.1`,
`safetensors-0.8.0`, `fsspec-2026.9.0`, `setuptools-84.2.1`, `timesfm-3.0.2`.
PyTorch dans l'image qui sert les requêtes, plus un `huggingface_hub` qui
télécharge les poids au premier appel : coût réseau imposé et hôte tiers (HF) sur
le chemin de démarrage.

## Ce qui est tout de même à retenir du dépôt

- **Tests et CI publics, exemplaires** : `tests/` porte 20 fichiers
  (`test_forecast_inputs.py`, `test_input_normalization.py`,
  `test_optional_backend_errors.py`, `test_model_loading.py`…) et
  `.github/workflows/` porte `main.yml` **en plus** de `manual_publish.yml` — la
  différence exacte avec gs-quant, dont la CI de tests est interne.
- **`timesfm-forecasting/SKILL.md`** : le dépôt livre sa propre compétence
  d'agent, avec `references/{api_reference,data_preparation,system_requirements}.md`.
  Même patron que `gs_quant/skills/` et qu'`anthropics/financial-services` : la
  documentation d'usage pour un agent, séparée du code, en fichiers courts.
  **Trois éditeurs sur trois font la même chose** — c'est le signal qu'il faut
  écrire les consignes de poste de P8 sous cette forme, et non dans le code.
