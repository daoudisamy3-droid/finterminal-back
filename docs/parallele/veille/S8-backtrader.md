# S8 — mementum/backtrader

## Fiche d'identité (`gh api`, mesuré le 2026-12-15)

| Champ | Valeur mesurée |
|---|---|
| Dépôt | `mementum/backtrader` |
| Licence (`.license.spdx_id`) | **GPL-3.0** (en-tête de `setup.py` : « either version 3 of the License, or (at your option) any later version ») |
| Archivé | non |
| Étoiles | 23 920 |
| Taille | 22 460 Ko |
| Langage | Python |
| Issues ouvertes | 66 |
| **Dernier commit `master`** | **2023-04-19T14:13:08Z** — soit **2 ans et 8 mois** avant la mesure |
| CI | **0 exécution GitHub Actions** (`actions/runs` → `total_count: 0`) |
| Versions de Python déclarées | `setup.py` : 3.2, 3.3, 3.4, 3.5 |

Gitingest ciblé : `-i "setup.py" -i "README.rst" -i "backtrader/comminfo.py" -i "backtrader/feed.py" -i "backtrader/cerebro.py" -i "backtrader/analyzers/*.py"` → 21 fichiers, 28,3k tokens.

## Ce qu'il fait vraiment

Moteur événementiel à « lignes » (séries temporelles indexées) piloté par un orchestrateur, `Cerebro`. Il est très complet côté **mesures** — 15 analyseurs lus dans `backtrader/analyzers/` : `annualreturn`, `drawdown`, `timereturn`, `sharpe`, `tradeanalyzer`, `sqn`, `leverage`, `positions`, `transactions`, `pyfolio`, `returns`, `vwr`, `logreturnsrolling`, `calmar`, `periodstats`. L'analyseur `drawdown` donne la longueur de l'épisode, donc la durée de récupération.

Côté frais, `backtrader/comminfo.py` : `CommInfoBase` a les paramètres `commission`, `mult`, `margin`, `commtype` (`COMM_PERC` ou `COMM_FIXED`), `stocklike`, `percabs`, `automargin`. Donc **soit** un pourcentage, **soit** un montant fixe — un barème par paliers exige de sous-classer `_getcommission`. C'est possible, mais ce n'est pas offert.

Il n'a **ni** base d'actifs avec dates de vie, **ni** actions d'entreprise (dividendes, divisions), **ni** registre multi-devises : on lui passe des flux de données (`backtrader/feed.py`) sur une liste de titres décidée à l'avance.

## Schéma (GitDiagram, `https://gitdiagram.com/mementum/backtrader`)

Obtenu. Cinq groupes : *Run orchestration* (`cerebro.py`) — *Market data* (`feed.py`, `feeds/`, `resamplerfilter.py`, `tradingcal.py`, `stores/`) — *Strategy and signals* (`linebuffer.py`, `indicators/`, `strategy.py`) — *Trading execution* (`sizers/`, `order.py`, `brokers/bbroker.py`, **`comminfo.py`**) — *Results and presentation* (`analyzers/`, `observers/`, `writer.py`, `plot/plot.py`).
Recoupé avec le code : conforme, et confirme l'absence de tout composant « univers » ou « actions d'entreprise ».
*Mesure HTTP non disponible.*

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune clé, aucun fournisseur imposé (les `feeds/` et `stores/` vers courtiers sont optionnels).
- **Porte B — Utilité : OUVERTE mais partielle.** Il mesure bien ce que S8 demande (drawdown, durée, rendement, transactions), mais ne gère ni l'univers point-in-time, ni les dividendes, ni le change.
- **Porte C — Licence : FERMÉE au sens de la grille.** **GPL-3.0** : règle du projet, « GPL = les données jamais le code → au mieux *s'inspirer* ». Lier `backtrader` dans le back obligerait à placer le back sous GPL. Refus.

## Note sur 20

**Non totalisée** : porte C fermée, et la grille interdit de noter ce qu'une porte a fermé.

Pour mémoire, deux chiffres qui auraient compté de toute façon : **0 exécution de CI** et dernier commit le **2023-04-19**, soit 2 ans 8 mois d'arrêt sur un dépôt de 23 920 étoiles.

## Décision

**S'INSPIRER** (porte C fermée). Ce qu'on lui emprunte : la **liste de ses 15 analyseurs** comme cahier des charges des mesures à produire — elle couvre exactement les mesures exigées par S8 et quelques-unes de plus (`vwr`, `sqn`, `periodstats`). On lit les noms et les définitions ; on n'importe pas une ligne de code.

## Ce que la fiche ne prouve pas

- Non installé, non exécuté.
- Je n'ai pas lu `backtrader/brokers/bbroker.py` ni `backtrader/strategy.py` : l'absence d'actions d'entreprise est établie sur `comminfo.py`, `feed.py`, `cerebro.py`, la liste des analyseurs et le schéma.
- « 0 exécution de CI » signifie 0 exécution **GitHub Actions**. Le dépôt a pu utiliser Travis CI à son époque ; je n'ai pas vérifié.
- Les classifieurs `setup.py` s'arrêtent à Python 3.5, mais je n'ai pas vérifié si le code tourne malgré tout sur 3.13 : non mesuré, et sans objet puisque la porte C est fermée.
