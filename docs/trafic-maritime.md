# Le trafic des détroits et des ports (FMI PortWatch)

Fichier : `app/services/portwatch.py`. Mesures : `docs/phase0/portwatch.md`.

- Service public sans clé, **lu à la requête** et caché 6 h : la source met à
  jour par lots hebdomadaires. La citation qu'elle demande est servie.
- Les **nombres** de navires se servent comme une décomposition de leur total.
- Les **tonnages** sont des estimations de la source, dont les catégories ne
  somment pas : chacun est servi seul, jamais additionné.
- Un jour sans ligne rend la somme sur 7 jours `null` ; un zéro publié reste
  `0`.
- La comparaison à un an prend le même jour de semaine (364 jours plus tôt).
- Une panne ou une réponse vide n'est jamais mise en cache.
