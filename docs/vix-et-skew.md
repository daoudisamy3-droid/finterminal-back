# La courbe des futures VIX, le SKEW et les indices Cboe

Fichiers : `app/services/cboe.py` (lecture), `app/services/vix_structure.py`
(forme servie, fonctions pures). Mesures : `docs/phase0/vix-structure.md`,
`docs/phase0/vix-clotures.md`.

**La source** : des fichiers publics de la Cboe, sans clé, qu'aucune
documentation ne décrit. Le client ne lève jamais : un bloc en panne sort
`unavailable` avec sa raison, sans retirer les deux autres.

**La courbe** vient du fichier de règlement, mensuelles seules : les
hebdomadaires recopient le prix d'une mensuelle et fabriqueraient des points.

**La date** : le fichier ne la porte pas, elle vient du calendrier `XCBF`
(dernière séance close). Deux fichiers identiques veulent dire « pas encore
réglé » : la séance précédente est servie, avec `settlement_pending`.

**Les indices** sont des clôtures quotidiennes (D53) : les cotations différées
refusent (403) et un refus ne se contourne pas. Une ligne datée d'un jour sans
séance close n'est pas une clôture.

**Aucune pente qualifiée** : ni contango, ni backwardation. La courbe se sert,
elle ne se juge pas.
