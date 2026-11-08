# Journal de la routine — le plus récent en tête

## 2026-11-08 — dette D2, Phase 0 (`measure/fund-valuation-no-rows`)

- PR `#180`. PAUSE absent ; aucune PR ouverte à reprendre. Étape prise : **D2**, première dette au symptôme daté du passé (D1 tombe le 2026-11-10).
- Cause tranchée sur le MCP : `fund_proposals.rows_available = 0`, `fund_book.totals.lines = 0`. Le livre est vide, `no_rows` est la bonne réponse, le job est sain.
- Trou mesuré à côté (`scripts/measure_fund_valuation_no_rows.py`) : le watchdog classe **10/10 jeux `no_rows` comme sains** (« âge None j < seuil »). Un jeu jamais écrit n'alerte jamais.
- Aucune ligne dans `app/` : Phase 0 seulement, comme la doctrine l'exige. Pas de DDL attendu pour la suite.
- Prochain réveil : **D1** si `/health` dit `universe.stale: true` (attendu le 2026-11-10, et ça demande un `refresh_universe` en prod → BLOQUÉ avec la commande) ; sinon **D2-b**, la correction `/health` + watchdog.
