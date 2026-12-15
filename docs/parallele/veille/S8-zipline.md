# S8 — quantopian/zipline (l'original)

## Fiche d'identité (`gh api`, mesuré le 2026-12-15)

| Champ | Valeur mesurée |
|---|---|
| Dépôt | `quantopian/zipline` |
| Licence | **Apache-2.0** |
| Archivé | **non** (le drapeau GitHub n'est pas posé) |
| Étoiles | 20 324 |
| Taille | 170 757 Ko |
| Issues ouvertes | 367 |
| **Dernier commit `master`** | **2020-10-14T16:36:49Z** — soit **6 ans et 2 mois** avant la mesure |

Gitingest ciblé : `-i "setup.py" -i "etc/requirements.in"` → 2 fichiers, 2,8k tokens.

## Ce qu'il fait vraiment

Le moteur d'origine de Quantopian, dont `stefan-jansen/zipline-reloaded` est le fork vivant. Même architecture (base d'actifs, Pipeline, modèles de frais, base d'ajustements). Quantopian a fermé en novembre 2020, le dépôt s'est arrêté un mois avant.

## Schéma (GitDiagram)

**Non demandé séparément.** Le schéma de `stefan-jansen/zipline-reloaded` (voir `S8-zipline-reloaded.md`) décrit la même architecture, puisque c'en est le fork direct. Je n'ai pas appelé `https://gitdiagram.com/quantopian/zipline` : **non mesuré**.

## Les trois portes

- **Porte A — Accès : FERMÉE de fait.** `etc/requirements.in` l. 338-340 : `numpy>=1.11.3`, **`pandas>=0.18.1,<=0.22`**, `pandas-datareader>=0.2.1,<0.9.0`. Le plafond `pandas<=0.22` date de 2018. Le back tourne sous **Python 3.13** (`.python-version`) avec **`pandas==3.0.5`**. Ce code ne s'installe pas sur l'environnement du projet — ce n'est pas une question de préférence, c'est une incompatibilité d'une décennie.
- **Porte B — Utilité :** le fond répond aux cases, mais un moteur qui ne s'installe pas ne calcule rien.
- **Porte C — Licence : OUVERTE.** Apache-2.0.

## Note sur 20

**Non totalisée.** Porte A fermée : la pile exigée (`pandas<=0.22`) est incompatible avec l'environnement du projet, donc le moteur est inaccessible, et la grille interdit de noter ce qu'une porte a fermé.

## Décision

**ÉCARTÉ.** Raison écrite : dernier commit `master` le **2020-10-14T16:36:49Z** (6 ans 2 mois), et `pandas>=0.18.1,<=0.22` contre `pandas==3.0.5` dans l'image du back. Sa descendance vivante, `stefan-jansen/zipline-reloaded`, est mesurée séparément et c'est elle qu'il faut regarder — l'original n'apporte rien de plus.

## Ce que la fiche ne prouve pas

- Le dépôt n'est **pas** marqué archivé sur GitHub : je ne peux pas écrire « archivé », seulement « dernier commit il y a 6 ans 2 mois ».
- Je n'ai pas lu `setup.py` en entier ni vérifié `python_requires` : la conclusion d'incompatibilité repose sur `etc/requirements.in`.
- Je n'ai pas mesuré la CI de ce dépôt.
- Je n'ai pas tenté l'installation (règle de mission : ne jamais installer un dépôt ingéré).
