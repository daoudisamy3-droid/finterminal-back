# Révisions du consensus — notre propre historique, servi en lecture

Fichier : `app/routes/estimate_revisions.py`
(`GET /api/v1/ticker/{symbol}/estimate-revisions`, outil MCP
`ticker_estimate_revisions`). Mesures : `docs/phase0/estimates_snapshot_phase0.md`.

**Décision** : un consensus d'un jour passé ne se redemande à personne, donc il
se **capture** chaque jour (`scripts/snapshot_estimates.py`, 22:00 UTC) et la
route ne fait que relire la base.

- **Aucun appel réseau, aucun cache Redis** : lecture de notre table ; un cache
  cacherait la capture du jour.
- **La source est dans la clé** (yfinance, FMP) : jamais deux sources dans une
  même série, aucune ne comble l'autre.
- **Les refus sont gardés** : `captures` liste chaque tentative, sinon « refusé »
  et « jamais regardé » se confondent.
- **200 dans tous les cas** : rien capturé → `series: []` et
  `unavailable_reason` ; base injoignable → `source: "none"`,
  `store_unreachable`. « Table vide » et « table illisible » restent distincts.
- **Pas de garde US** : la capture yfinance couvre les lignes hors US. Le
  périmètre est celui du job ; un titre hors périmètre répond vide, avec sa
  raison.
- La fenêtre se compte depuis le jour **local** du serveur (`today_local`) ; le
  passage à l'UTC n'est pas tranché.
