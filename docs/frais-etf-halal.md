# Frais et rendements des fonds halal US — publiés et constatés, jamais classés

Fichiers : `app/services/halal_etf_costs.py`, `app/routes/halal_etf_costs.py`
(`GET /api/v1/portfolio/halal-etf-costs`). Mesures :
`docs/phase0/etf-halal-frais.md` (R52).

Lus sur le rapport annuel de chaque fonds, **par classe de parts** : ce que la
classe a coûté sur l'exercice clos et rendu, à côté de l'indice large déclaré.
Le frais du prospectus (contractuel) n'est pas balisé : il n'est pas servi.

L'indice ne porte pas la classe dans le dépôt : il n'est rattaché que si ses
périodes sont exactement celles de la classe, sinon `null`. Un `0` d'indice
additionnel est une absence. Aucun actif net. Aucun classement : les fonds n'ont
ni le même univers ni le même filtre charia.

Lecture à la demande, résultat en cache un jour.
