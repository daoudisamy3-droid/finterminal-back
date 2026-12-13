# Chiffre d'affaires par segment et par zone — tel que publié

Fichiers : `app/services/revenue_segments.py`,
`app/routes/revenue_segments.py`. Mesures : `docs/phase0/segments-revenus.md`
(R35).

- Le job `revenue_segments` (lundi 05:00 UTC, watchlist et positions ouvertes)
  lit le dernier dépôt annuel ; la route relit la base, le 20-F de NVO prenant
  41 s à lire.
- **Jamais de somme ni de part** : des zones sont imbriquées (NVO) et des lignes
  de rapprochement existent. Chaque dimension garde son axe et son membre
  techniques, le libellé du dépôt pouvant être faux.
- Un exercice par appel, le dernier par défaut ; les faits à deux dimensions au
  plus sont listés, les autres comptés et servis sur demande.
- Trois absences nommées (sans dépôt SEC, non lu, base injoignable) ; un dépôt
  lu sans découpage sert `covered: false`, un zéro lu.
