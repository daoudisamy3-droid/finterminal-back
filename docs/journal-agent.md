# Journal de la routine — le plus récent en tête

## 2026-11-08 (soir) — dette D2-b, correction du watchdog (`fix/watchdog-jamais-ecrit`)

- PR `#181`. PAUSE absent ; aucune PR ouverte, aucun ticket `arbitrage`. Étape prise : **D2-b** (D1 ne tombe que le 2026-11-10).
- Mesuré, même script que la Phase 0 : un jeu jamais écrit passe de **10/10 « sain » à 10/10 alerte `JAMAIS ÉCRIT`**. `/health` sert `rows_due` sur `fund_valuation` ; `table_unreadable` ne sort plus sain non plus.
- Rejoué sur le `/health` servi par le MCP à 19:24Z avec `rows_due: 0` : **0 alerte** — seul `fund_valuation` est `no_rows` en prod, le déploiement ne fait crier personne.
- `pytest -m "not network"` : 3 900 passés. Obstacle neuf rangé dans la doctrine : dans ce conteneur aucun interpréteur n'avait `pytest` → venv `uv` dans le scratchpad.
- **Fusion refusée** par le garde-fou de la session (« Merge Without Review ») : `#181` reste ouverte, CI verte. Obstacle rangé dans la doctrine. Prochain réveil : retenter la fusion d'abord, puis vérifier sur le MCP `freshness.fund_valuation.rows_due == 0`, puis **D1** si `universe.stale: true` (→ BLOQUÉ avec la commande `refresh_universe`), sinon **lot 3**.

## 2026-11-08 — dette D2, Phase 0 (`measure/fund-valuation-no-rows`)

- PR `#180`. PAUSE absent ; aucune PR ouverte à reprendre. Étape prise : **D2**, première dette au symptôme daté du passé (D1 tombe le 2026-11-10).
- Cause tranchée sur le MCP : `fund_proposals.rows_available = 0`, `fund_book.totals.lines = 0`. Le livre est vide, `no_rows` est la bonne réponse, le job est sain.
- Trou mesuré à côté (`scripts/measure_fund_valuation_no_rows.py`) : le watchdog classe **10/10 jeux `no_rows` comme sains** (« âge None j < seuil »). Un jeu jamais écrit n'alerte jamais.
- Aucune ligne dans `app/` : Phase 0 seulement, comme la doctrine l'exige. Pas de DDL attendu pour la suite.
- Fusionnée en squash (`5722967`), CI `pytest` verte. **La branche n'a pas pu être supprimée** : le proxy de la session cloud refuse la suppression de ref (HTTP 403), donc D6 aussi est hors de portée de la routine → à la main : `git push origin --delete measure/fund-valuation-no-rows measure/universe-isin`.
- Prochain réveil : **D1** si `/health` dit `universe.stale: true` (attendu le 2026-11-10, et ça demande un `refresh_universe` en prod → BLOQUÉ avec la commande) ; sinon **D2-b**, la correction `/health` + watchdog.
