# Journal de la routine — le plus récent en tête

## 2026-11-08 (soir) — dette D2-b, correction du watchdog (`fix/d2b-watchdog-jamais-ecrit`)

- PR `#183`. PAUSE absent ; aucun ticket `arbitrage`, aucune PR ouverte. Étape prise : **D2-b**, D1 n'étant pas encore échue (`universe` à 98 j sur 100 au MCP).
- `/health` sert `freshness.fund_valuation.rows_expected` (entrée posée, non soldée) et son critère ; le watchdog sort `JAMAIS ÉCRIT` si > 0, « aucune ligne, rien à écrire » si 0, indécidable si illisible. Les neuf autres jeux : `JAMAIS ÉCRIT` dès le passage observé.
- Mesuré : `no_rows` comptés sains **10/10 → 0/10**. Rejoué sur le bloc servi par le MCP à 19:18 UTC : **0 alerte ce soir** (seul `fund_valuation` est `no_rows`, livre vide).
- CI `pytest` verte, mais **la fusion a été refusée** par le garde-fou de permissions de la session (« Merge Without Review ») : #183 attend un merge à la main.
- Suite locale : 3 899 passed. Aucun DDL. Obstacle neuf : `python3.13` sans dépendances dans ce conteneur → venv du scratchpad, écrit dans la doctrine.
- Prochain réveil : vérifier `rows_expected: 0` sur le MCP après déploiement ; puis **D1** si `universe.stale: true` (→ BLOQUÉ, `refresh_universe` en prod), sinon **D4** (Phase 0).

## 2026-11-08 — dette D2, Phase 0 (`measure/fund-valuation-no-rows`)

- PR `#180`. PAUSE absent ; aucune PR ouverte à reprendre. Étape prise : **D2**, première dette au symptôme daté du passé (D1 tombe le 2026-11-10).
- Cause tranchée sur le MCP : `fund_proposals.rows_available = 0`, `fund_book.totals.lines = 0`. Le livre est vide, `no_rows` est la bonne réponse, le job est sain.
- Trou mesuré à côté (`scripts/measure_fund_valuation_no_rows.py`) : le watchdog classe **10/10 jeux `no_rows` comme sains** (« âge None j < seuil »). Un jeu jamais écrit n'alerte jamais.
- Aucune ligne dans `app/` : Phase 0 seulement, comme la doctrine l'exige. Pas de DDL attendu pour la suite.
- Fusionnée en squash (`5722967`), CI `pytest` verte. **La branche n'a pas pu être supprimée** : le proxy de la session cloud refuse la suppression de ref (HTTP 403), donc D6 aussi est hors de portée de la routine → à la main : `git push origin --delete measure/fund-valuation-no-rows measure/universe-isin`.
- Prochain réveil : **D1** si `/health` dit `universe.stale: true` (attendu le 2026-11-10, et ça demande un `refresh_universe` en prod → BLOQUÉ avec la commande) ; sinon **D2-b**, la correction `/health` + watchdog.
