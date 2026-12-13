# Sections du 10-K — leur volume, et rien d'autre

Fichiers : `app/routes/tenk_sections.py`, `app/services/tenk_sections.py`
(`GET /api/v1/ticker/{symbol}/tenk-sections`, outil MCP
`ticker_tenk_sections`). Mesures : `docs/phase0/sections-10k.md` (R47).

**Décision** : on sert la **longueur** des items 1, 1A, 1C, 7 et 7A des deux
derniers 10-K, comparés N contre N−1. Aucun texte, aucun « nouveau
paragraphe » : à la relecture à la main, un seul sur neuf en était un (critère
P3), les autres des retouches. Aucun intitulé de risque, aucune couleur.

- La route ne lit jamais la SEC pour les sections (6 à 7 s par rapport) : le job
  `tenk_sections` (samedi 05:00 UTC, watchlist et positions ouvertes) les écrit.
- Une section refusée sert `null` et sa cause, jamais une longueur ; un écart ne
  se calcule qu'entre deux longueurs servies.
- Sans dépôt SEC → 404 ; titre absent du jeu → `not_in_dataset` ; base
  injoignable → `store_unreachable` ; 10-K illisible → `status: "unreadable"`,
  relu au passage suivant.
- Un émetteur **lu** sans 10-K (20-F, 40-F) sert `tenk_count: 0` : un zéro lu,
  pas une absence.
- Jeu périmé servi avec `stale: true`.
