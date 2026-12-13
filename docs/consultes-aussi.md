# « Consultés aussi par les lecteurs de Yahoo »

Fichiers : `app/services/also_viewed.py` (logique pure) ; lecture :
`app/services/yahoo_discovery.py`. Mesures : `docs/phase0/pairs-alternatifs.md`.

Ce qui est décidé :

- c'est un comportement de lecteurs, **pas une liste de pairs** : le libellé est
  imposé, jamais « concurrents », et la liste ne se mêle pas à `/peers` ;
- le **rang** est servi, pas le score, dont la signification n'est pas
  documentée ;
- la nature d'un symbole se lit dans l'univers ; hors univers, champs `null` et
  `in_universe: false` ;
- symbole inconnu de Yahoo : 404, jamais une liste vide ; titre connu sans
  recommandation : liste vide **nommée** ; panne ou forme inattendue : 503 ;
- l'adresse lue n'est pas documentée par Yahoo et peut changer sans préavis.
