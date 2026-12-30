# D294 — la suite sous SQLAlchemy 2.0.59 et 2.1.10

Mesuré le 2026-12-30 sur le poste (pilote local), `python -m scripts.measure_sqlalchemy_deux_versions`.

## La question

`requirements.txt` demande `sqlalchemy[asyncio]>=2.0`, sans borne haute. D294
craignait un écart entre le poste (2.0.52 au 2026-12-26) et la CI (2.1.10), la CI
étant la plus tolérante. Trois options : (a) épingler le poste, (b) borner
`>=2.1`, (c) lancer la suite sur les deux versions en CI. Ce qu'il fallait
mesurer d'abord : combien de comportements diffèrent entre 2.0 et 2.1 sur ce dépôt.

## Ce qui a changé depuis le constat

Le poste n'est plus sur 2.0.52 : le `.venv` du pilote porte **2.1.8**. La
production et la CI, qui installent la dernière version publiée, prennent **2.1.10**
(PyPI au 2026-12-30 : 2.1.10 la plus haute, 2.0.59 la plus haute des 2.0). L'écart
poste/CI n'est plus que de deux correctifs dans la même série 2.1.

## Mesure

Suite complète, `pytest tests -m "not network" -n 4`, sans `FINTERMINAL_API_KEY`,
chaque version installée par `pip --target` (le `.venv` reste intact ; la version
chargée est imprimée par le script).

| SQLAlchemy | résultat | durée |
|---|---|---|
| 2.1.10 (CI, production) | **14 134 réussis, 238 ignorés, 0 échec**, 51 avertissements | 24 min 03 |
| 2.0.59 (plancher de la borne) | **14 134 réussis, 238 ignorés, 0 échec**, 50 avertissements | 22 min 15 |

Les deux totaux sont identiques au test près. Les avertissements sont de même
nature (fils `aiosqlite` qui écrivent après la fermeture d'une boucle de test).

## Ce que ça tranche, et ce que ça ne tranche pas

- **Tranché** : sur ce dépôt, aucun comportement testé ne diffère entre la plus
  haute 2.0 et la plus haute 2.1. Le défaut de D293 (ordre de fermeture), qui ne
  se voyait que sous 2.0, est corrigé à la source et ne revient sous aucune des deux.
- **Donc** : ni borne (b), ni épinglage du poste (a), ni double CI (c) ne se
  justifient par une mesure. Aucune dépendance de production n'est touchée.
- **Pas tranché** : la 2.2 ou 3.0, quand elles sortiront, ne sont pas mesurées ;
  `>=2.0` laisse la production les prendre. À rouvrir si un build futur échoue sous
  une version que la CI n'a pas vue — rejouer ce script suffit à localiser la version.
- **Limite** : la suite tourne sur SQLite (`aiosqlite`) ; le comportement sur le
  Postgres de production n'est pas mesuré ici.
