# Statut halal — saisi par un humain, relayé tel quel

Fichiers : `app/services/halal_status.py`, `app/routes/halal.py`
(`GET /api/v1/ticker/{symbol}/halal`), saisie par
`scripts/set_halal_status.py`. Mesures : `docs/phase0/halal_status_manuel.md`.

**Aucun verdict maison** : ni les ratios ni la méthodologie complète du
certificateur ne sont chez nous. Le verdict est celui qu'un humain a lu, avec
sa source et sa date. Trois valeurs, celles du certificateur, pas de valeur
« inconnu » : l'absence est l'absence de ligne.

**Trois états** : `never_verified`, `verified`, `expired`. Un verdict périmé est
conservé et daté, jamais effacé. L'état se calcule à la lecture, jamais stocké.

**Péremption** : 90 jours par défaut, surchargeable ligne par ligne (le
dénominateur du ratio de dette est la capitalisation, donc le seuil se
franchit sur le seul cours).

**Écriture** : un script, depuis le poste. Aucune route ni outil MCP d'écriture :
la clé de l'application part dans le navigateur.

Base injoignable : `store_unreachable`, jamais « jamais vérifié ».
