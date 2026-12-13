# États financiers tels que présentés — un jeu reconstruit, relu à la demande

Fichiers : `app/routes/presented_statements.py`,
`app/services/presented_statements.py`
(`GET /api/v1/ticker/{symbol}/presented-statements`, outil MCP
`ticker_presented_statements`). Mesures : `docs/phase0/etats-presentes.md`,
`etats-presentes-devise.md`, `etats-presentes-faits.md`,
`etats-presentes-signe.md`, `etats-presentes-somme.md` (R34, D77 à D79).

**Décision** : lire cinq rapports annuels à la SEC prend plus de deux minutes
(R34-0), donc aucune requête ne la lit. Le job `presented_statements` (dimanche
04:00 UTC, watchlist et positions ouvertes) écrit le jeu, la route le relit.

- **Servi tel que stocké** : valeur, signe présenté à côté, dépôt d'origine,
  retraitements et lignes recodées nommés. Rien n'est converti ni retourné ;
  seul `sign_flip` est posé à la lecture.
- La valeur servie est celle du dépôt **le plus récent** qui porte l'exercice ;
  une somme faite par la bibliothèque est marquée `computed` et ne fonde jamais
  un retraitement.
- **Trois absences, trois étiquettes** : sans dépôt SEC → 404
  `out_of_coverage` ; titre absent du jeu → `not_in_dataset` ; base
  injoignable → `store_unreachable`.
- **Un jeu périmé est servi**, avec `stale: true` : le seuil porte sur le jour
  de la dernière vérification (celui de `/health`), pas sur la date du dépôt,
  qui suit le calendrier de l'émetteur.
- Pas de cache Redis.
