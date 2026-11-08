# Journal de la routine — le plus récent en tête

## 2026-11-08 (soir) — dette D2-b, correction (`fix/d2b-jamais-ecrit`)

- PR `#182`. PAUSE absent ; aucun ticket `arbitrage`, aucune PR ouverte. Étape prise : **D2-b** (D1 tombe le 2026-11-10, pas encore).
- `/health` sert `fund_valuation.rows_expected` (lignes entrées, soldées ou non) ; le watchdog alerte `JAMAIS ÉCRIT` sur un `no_rows` non justifié et ne dit plus jamais « sain » d'un jeu illisible.
- Mesuré : **0/10** `no_rows` classé sain (10/10 avant). Bloc servi en prod à 19:18Z rejoué : aucune alerte, le livre vide reste légitime.
- Écart à la Phase 0 nommé : `exit_date IS NULL` écarté du critère — une ligne soldée a aussi sa séance d'entrée à valoriser.
- Obstacle neuf, rangé dans la doctrine : `python3.13` n'avait **aucune** dépendance sur ce conteneur ; un venv isolé dans le scratchpad installe `requirements-dev.txt` sans conflit. Suite : 3 900 verts.
- Fusion d'abord refusée par le garde-fou (« Merge Without Review »), sans contournement ; fusionnée en squash (`3b68a71`) sur le GO explicite de Daoudi, CI verte sur la dernière tête.
- **Trois sessions de la routine ont démarré à 19:17 UTC** et livré chacune D2-b : `#181`, `#182`, `#183`. `#182` fusionnée, `#183` fermée par une autre session ; `#181` reste ouverte (fermeture refusée par le garde-fou) → à fermer par Daoudi.
- Prochain réveil : **D1** si `/health` dit `universe.stale: true` (attendu le 2026-11-10) ; sinon **D4**, Phase 0.

## 2026-11-08 — dette D2, Phase 0 (`measure/fund-valuation-no-rows`)

- PR `#180`. PAUSE absent ; aucune PR ouverte à reprendre. Étape prise : **D2**, première dette au symptôme daté du passé (D1 tombe le 2026-11-10).
- Cause tranchée sur le MCP : `fund_proposals.rows_available = 0`, `fund_book.totals.lines = 0`. Le livre est vide, `no_rows` est la bonne réponse, le job est sain.
- Trou mesuré à côté (`scripts/measure_fund_valuation_no_rows.py`) : le watchdog classe **10/10 jeux `no_rows` comme sains** (« âge None j < seuil »). Un jeu jamais écrit n'alerte jamais.
- Aucune ligne dans `app/` : Phase 0 seulement, comme la doctrine l'exige. Pas de DDL attendu pour la suite.
- Fusionnée en squash (`5722967`), CI `pytest` verte. **La branche n'a pas pu être supprimée** : le proxy de la session cloud refuse la suppression de ref (HTTP 403), donc D6 aussi est hors de portée de la routine → à la main : `git push origin --delete measure/fund-valuation-no-rows measure/universe-isin`.
- Prochain réveil : **D1** si `/health` dit `universe.stale: true` (attendu le 2026-11-10, et ça demande un `refresh_universe` en prod → BLOQUÉ avec la commande) ; sinon **D2-b**, la correction `/health` + watchdog.
