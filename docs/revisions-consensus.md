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

## La capture — `app/services/estimates_snapshot.py`

Module pur ; la lecture des sources et l'écriture sont dans le script. Périmètre :
les positions **ouvertes** (un titre soldé reste dans les transactions mais n'est
plus capturé) et les titres suivis que leur cotation ne couvre pas déjà ; chez
FMP, un univers **retenu** au fil des tentatives, un refus n'étant re-sondé
qu'après un délai.

- `null ≠ 0` se juge sur le **compte d'analystes**, jamais sur la valeur.
- Les périodes relatives de yfinance s'ancrent sur la fin d'exercice déclarée,
  jamais sur décembre ; au-delà de la garde, rien n'est écrit et la raison est
  gardée. Les trimestres ne sont pas ingérés : leur ancrage n'est pas mesuré.
- Source qui refuse et source qui ne rend rien sont deux statuts distincts.

## La mise en forme — `app/services/estimate_revisions.py`

Une série se lit à source constante, avec les seules colonnes que la source
sert. Les deux formes d'un même titre (portefeuille et cotation) sont trouvées,
mais restent deux séries. La forme est colonnaire et la fenêtre par défaut
courte pour tenir sous le plafond du relais MCP.
