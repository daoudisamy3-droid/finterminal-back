# Gouvernance et votes en assemblée — ce qui est publié, sans issue prononcée

Fichiers : `app/services/governance.py`, `app/services/meeting_votes.py`
(route `/ticker/{symbol}/governance`). Mesures :
`docs/phase0/circulaire-gouvernance.md`, `docs/phase0/votes-assemblee.md`.

**Proxy annuel** : module pur. Trois champs d'edgartools sont volontairement
absents, mesurés sur 20 émetteurs : la détention (le « moins de 1 % » y devient
un faux 0,50), les honoraires d'audit (unité indécidable), les dirigeants
nommés (champs vides). Les vrais pourcentages de détention sont dans
`/ownership-filings`.

**Votes (dernier 8-K, item 5.07)** : les tableaux sont lus chiffre par chiffre ;
une résolution écrite en phrases n'est pas servie et `tables_only` le dit. Aucun
« adopté » ni « rejeté », aucun seuil. Un libellé n'est repris du texte que s'il
nomme la résolution sans en donner l'issue, sinon `null`.

Voir aussi `docs/courses-aux-procurations.md` et `docs/cik-cinq-familles.md`.
