# S8 — kernc/backtesting.py

## Fiche d'identité (`gh api`, mesuré le 2026-12-15)

| Champ | Valeur mesurée |
|---|---|
| Dépôt | `kernc/backtesting.py` (candidat ajouté par recherche, pas dans la liste de départ) |
| Licence (`.license.spdx_id`) | **AGPL-3.0** — vérifié dans `LICENSE.md` ingéré : « GNU AFFERO GENERAL PUBLIC LICENSE Version 3, 19 November 2007 » |
| Archivé | non |
| Étoiles | 9 407 |
| Taille | 17 483 Ko |
| Langage | Python |
| **Dernier commit** | **2026-08-05T12:39:16Z** (4 mois 10 jours) |
| CI | 50 exécutions ; dernière = `CI` / **failure** / 2026-12-01T02:23:15Z |

Gitingest, deux passes : `-i "pyproject.toml" -i "README.md" -i "LICENSE" -i "backtesting/backtesting.py"` → 4 fichiers, 18,2k tokens ; puis `-i "setup.py" -i "LICENSE.txt" -i "LICENSE.md" -i "COPYING"` → 2 fichiers, 8,0k tokens.

## Ce qu'il fait vraiment

Backtest **mono-actif** : `Backtest(data, Strategy, …)` prend **une** série OHLC et une stratégie, et simule des positions longues/courtes avec `commission`, `spread`, `margin` (`backtesting/backtesting.py` l. 922 : `def __init__(self, *, data, cash, spread, commission, margin, …)`). Sortie : un tableau de statistiques et un graphique Bokeh interactif. C'est un outil d'étude de signal sur un titre, pas un moteur de portefeuille.

## Schéma (GitDiagram)

**Non demandé.** La porte C était déjà fermée au moment de l'arbitrage et la grille interdit de noter ce qu'une porte a fermé ; je n'ai pas appelé `https://gitdiagram.com/kernc/backtesting.py`. **Non mesuré.**

## Les trois portes

- **Porte A — Accès : OUVERTE.** Rien de payant.
- **Porte B — Utilité : FERMÉE.** S8 demande « une vingtaine de lignes » avec rééquilibrage. Le moteur prend **un seul** jeu de données OHLC. Aucune case de portefeuille — ni univers, ni pondération, ni rééquilibrage, ni dividendes, ni devises.
- **Porte C — Licence : FERMÉE. C'est le refus, et c'est le plus net du lot.** L'**AGPL-3.0** dit, dans le préambule lu dans `LICENSE.md` l. 53-59 : « It requires the operator of a network server to provide the source code of the modified version running there to the users of that server. Therefore, **public use of a modified version, on a publicly accessible server, gives the public access to the source code** ». FinTerminal est servi en ligne (FastAPI sur Railway, domaine public). Lier ce code obligerait à publier **tout le code du terminal** à quiconque l'utilise. Règle du projet : **AGPL = idée seulement.** Ce n'est pas un détail de forme, c'est la perte du contrôle sur le code du projet.

## Note sur 20

**Non totalisée** : deux portes fermées (B et C). La grille interdit de noter ce qu'une porte a fermé.

Deux chiffres pour mémoire, qui n'entrent pas au barème : dépendances dures `numpy>=1.17.0`, `pandas>=0.25.0`, **`bokeh>=3.0.0`** (une pile de tracé obligatoire, donc 0 au critère de poids de toute façon) ; et dernière exécution de CI en **échec** le 2026-12-01.

## Décision

**IDÉE SEULEMENT** — porte C, AGPL-3.0. Et porte B fermée en plus : mono-actif. Rien à en tirer qui ne soit déjà ailleurs ; même son idée forte (le graphique interactif de backtest) relève du front, pas de S8.

## Ce que la fiche ne prouve pas

- Non installé, non exécuté. Aucune ligne de ce dépôt ne doit entrer dans FinTerminal, ni être recopiée.
- `LICENSE` et `pyproject.toml` ont été lus ; je n'ai pas vérifié s'il existe une offre de double licence commerciale auprès de l'auteur. Même s'il en existait une, elle serait payante, donc exclue par les règles du projet.
- L'échec de CI du 2026-12-01 n'a pas été analysé : je note le résultat, pas sa cause.
