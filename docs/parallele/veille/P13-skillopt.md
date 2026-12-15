# `microsoft/SkillOpt` — grille P0, lot P13 (ligne R110)

Mesuré le 2026-12-15. **Rendu : s'inspirer, 14/20 mais utilité 2** — le seuil de
14 exige **au moins 3 en utilité** ; il n'est pas atteint.

## Les trois lectures

1. **Gitingest (ligne de commande)** —
   `-i "*.md,*.toml,*.txt,*.yml,*.yaml,*.cfg" -e "skillopt/envs/*,data/*,results/*"` :
   **91 fichiers, 91,1 k tokens**, commit `588fa9c`. Au-delà de 100 k une fois
   les exclusions levées, donc lu par ciblage : arbre, `pyproject.toml`,
   `requirements.txt`, `docs/guide/skill-document.md`.
   **Le `README.md` est rendu `[Binary file]` par gitingest** (caractères hors
   plage) : récupéré séparément par `gh api repos/microsoft/skillopt/contents/README.md`
   → 12 011 octets, lu.
   **Non ingéré, donc non lu** : tout le code Python (`skillopt/`, `skillopt_sleep/`,
   `skillopt_webui/`), les six environnements de benchmark, les `tests/`.
2. **GitDiagram** — `https://gitdiagram.com/microsoft/skillopt` : HTTP **200**,
   **256 782 octets**, `text/html; charset=utf-8`, `grep -c flowchart` = **1**.
   Diagramme présent. Il montre la boucle
   `trainer.py → base.py → router.py → aggregate.py → rewrite.py → scheduler → gate.py`,
   le **retour de `gate.py` vers le trainer** (« accepts/rejects »), et un second
   cycle hors ligne `skillopt_sleep` (`harvest → memory → mine → gate → cycle`).
   **Recoupé avec les textes** : `docs/guide/skill-document.md` décrit la même
   boucle (« Selected edits are applied together to produce a candidate skill…
   that candidate replaces the current skill only when its score on the selection
   split strictly improves »), et le `README.md` la nomme
   « rollout → reflect → aggregate → select → update → evaluate ». **Le diagramme
   dit vrai.** Il omet en revanche que les deux `gate.py` sont deux fichiers
   distincts (`skillopt/evaluation/gate.py` et `skillopt_sleep/gate.py`), ce que
   seuls les liens `click` révèlent.
3. **Fiche d'identité `gh api`** :
   | champ | valeur |
   | --- | --- |
   | licence | **MIT** |
   | dernier commit de `main` | **2026-12-15T02:10:32Z** (aujourd'hui) |
   | archivé | **non** |
   | étoiles / taille | 19 956 / 25 962 Ko |
   | version | 0.2.0, PyPI `skillopt` |
   | publication | NeurIPS 2026 **Spotlight**, arXiv 2605.23904 |

## Les trois portes

- **Porte A — fermée pour le CODE, ouverte pour la MÉTHODE.** Les dépendances
  **de base** (pas des extras) sont `openai>=1.30.0`, `azure-identity>=1.15.0`,
  `azure-core>=1.30.0`. Faire tourner la boucle, c'est appeler un modèle hébergé
  payant à chaque déploiement de rollout ; il n'existe aucun chemin hors ligne.
  Les textes de méthode (`docs/guide/*.md`, MIT) sont, eux, lisibles sans rien.
- **Porte B — ouverte mais étroite.** La case servie est la spécification
  **S13** (« les garde-fous des seize postes… les mesures : taux d'hallucination,
  précision et rappel, respect des vetos ») et, en amont, **P8** (la consigne de
  poste en fichier séparé du code). Ce que SkillOpt apporte à cette case est une
  **discipline de promotion**, pas un calcul. Son objet propre — une consigne qui
  se réécrit toute seule — est au contraire quelque chose que la charte doit
  refuser (voir « ce qu'on refuse »). La porte reste ouverte parce que la
  discipline, elle, sert ; elle est étroite parce que c'est tout.
- **Porte C — ouverte.** MIT.

## La note sur 20

| critère | note | mesure |
| ---: | ---: | --- |
| Utilité | **2**/5 | sert S13 comme **patron de méthode** seulement. Aucune donnée, aucun calcul, aucun code reprenable ; et son livrable propre est refusé par la doctrine |
| Licence | **3**/3 | MIT |
| Poids des dépendances | **1**/3 | mesuré à sec : `pip install --dry-run -c <épingles du back> skillopt` → **aucun conflit**, **12 paquets** dont `openai-3.69.1`, `azure-identity-1.27.1`, `msal-1.40.0`, `msal-extensions-1.3.1`, `cryptography-51.0.1`, `PyJWT-2.15.1`, `httpx2-2.18.1`. Une pile d'authentification Azure dans l'image qui sert les requêtes |
| Maintenance | **2**/2 | non archivé, commit du **2026-12-15** |
| Tests et CI | **2**/2 | `tests/` porte plus de 40 fichiers nommés par défaut couvert (`test_cli_slow_update_gate_flag.py`, `test_consolidation_edit_bookkeeping.py`, `test_azure_usage_accounting.py`…) et `.github/workflows/ci.yml` les lance publiquement |
| Provenance | **2**/2 | Microsoft Research, article arXiv, NeurIPS 2026 Spotlight, `SECURITY.md`, `CHANGELOG.md` |
| Doublon | **2**/2 | rien de tel chez nous : aucune boucle d'optimisation de consigne, aucun jeu de validation retenu |
| Coût réseau | **0**/1 | par construction : chaque rollout appelle un modèle hébergé, et `openai` + `azure-identity` sont des dépendances **de base** |
| **total** | **14**/20 | **mais utilité 2 < 3** |

**Un trou de la grille, nommé plutôt que comblé** : P0 écrit « 14 et plus, **avec
au moins 3 en utilité** : retenu. De 8 à 13, ou porte C fermée : s'inspirer ».
Un 14 avec 2 en utilité n'appartient littéralement à aucune des deux cases. Je le
range en **« s'inspirer »**, parce que l'utilité est le critère qui commande le
seuil et non un critère parmi huit — mais **la grille devrait le dire**.
C'est le deuxième enseignement de ce lot sur P0, après le 14 pile de gs-quant.

## Ce qu'on reprend — deux choses, avec le fichier où elles ont été lues

1. **La porte de validation avant promotion, et le jeu retenu qui ne sert
   qu'à ça.** Lu dans `docs/guide/skill-document.md` : « that candidate replaces
   the current skill **only when its score on the selection split strictly
   improves** », et dans le `README.md` : « a candidate edit is accepted only
   when it strictly improves a held-out validation score ».
   **Porté sur nous** : une consigne de poste (P8) ou un garde-fou (S13) ne
   change qu'après avoir été mesuré sur un jeu **retenu**, jamais sur le jeu qui
   a motivé le changement — et le jeu d'injection d'instructions de R109 est
   exactement ce jeu-là. L'amélioration doit être **stricte**, pas « pas pire ».
   C'est l'application à des consignes de la règle que le dépôt applique déjà au
   code : rien ne passe sans mesure.
2. **Les régions protégées du document de consigne, que l'éditeur automatique
   n'a pas le droit de toucher.** Lu dans `docs/guide/skill-document.md` :
   ```
   <!-- SLOW_UPDATE_START --> … <!-- SLOW_UPDATE_END -->
   <!-- APPENDIX_START --> … <!-- APPENDIX_END -->
   ```
   « Normal edit patches **cannot modify either region**. »
   **Porté sur nous** : si une consigne de poste doit un jour être amendée par un
   agent, les **règles dures** (les deux vetos, l'interdiction du verdict
   d'achat, le droit de s'abstenir) vivent dans une région que rien d'automatique
   ne peut réécrire. Un garde-fou qu'un optimiseur peut effacer n'est pas un
   garde-fou. C'est le complément exact de la règle de R105 (« la consigne de
   poste en fichier séparé du code, avec un bloc de règles dures ») : **le bloc
   de règles dures doit en plus être inviolable par écrit.**

Troisième point, plus faible mais vrai : **le livrable est un fichier court**
(`best_skill.md`, « typically 300–2,000 tokens ») qui **n'ajoute aucun appel de
modèle au déploiement** (« zero inference-time model calls at deployment »).
C'est l'argument qui justifie, chez nous, que les consignes de poste soient du
texte figé et non un agent qui réfléchit à ses propres règles à chaque tour.

## Ce qu'on refuse, et pourquoi

- **La boucle elle-même.** Une consigne de poste qui se réécrit à partir de ses
  résultats est **inauditable** : on ne peut plus dire, après coup, pourquoi
  l'agent a répondu ce qu'il a répondu, ni quelle version de la règle était en
  vigueur. Dans un terminal financier, c'est exactement l'inverse de ce que P11
  demande (une charte écrite, validée par Daoudi). Les consignes restent
  **écrites à la main et versionnées en Git**.
- **Les six environnements de benchmark** (`alfworld`, `docvqa`, `livemath`,
  `officeqa`, `searchqa`, `spreadsheetbench`) : aucun n'est financier, aucun ne
  mesure le respect d'un veto. Le jeu que S13 demande est à écrire, pas à
  importer.
- **Le paquet.** Rien à installer : ce qu'on reprend tient en deux règles écrites.
- **Le mot « training » appliqué à nos consignes.** Chez SkillOpt il désigne une
  optimisation mesurée sur un jeu retenu. Repris sans son jeu retenu, il ne
  désignerait qu'une réécriture non contrôlée — c'est précisément ce que le
  dépôt dit de la pratique courante qu'il remplace (« evolved through loosely
  controlled self-revision »).

## Produit commercial glissé dans le libre — ce qui a été cherché

- **`gh api` rend `MIT`**, pas `NOASSERTION`.
- **Pas de lien d'affiliation** dans le `README.md` : les badges pointent vers
  arXiv, PyPI, la page projet GitHub Pages, Credly et Trendshift (un badge de
  classement, avec `utm_source=repository-badge` — du marquage de provenance, pas
  une vente).
- **Dépendance à un service payant : oui, et elle est de base.** `openai` et
  `azure-identity` dans `[project] dependencies`, pas dans un extra. Le
  `README.md` annonce « multi-backend support (OpenAI / Azure / Claude / Qwen /
  MiniMax) » — le seul chemin sans facture serait `qwen` en local via vLLM,
  déclaré en extra et hors de portée de ce poste.
- **Un détail à signaler**, vu dans `pyproject.toml` : l'extra `parallel`
  (« OfficeQA `search_mode: parallel` **web search over Parallel's hosted Search
  MCP** ») câble un service tiers hébergé comme mode d'un benchmark. Ce n'est pas
  un défaut du projet, mais c'est la forme que prend le « partenaire » dans un
  dépôt d'agents : un extra qui porte le nom d'un fournisseur.
- **Aucune clé par défaut, aucun moissonnage de cookies.**
