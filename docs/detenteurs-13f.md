# Détenteurs institutionnels (13F) : le nombre de fonds qui détiennent

Fichier : `app/services/thirteenf.py` (logique pure). Ingestion :
`scripts/refresh_13f.py` ; service : `app/services/holders.py`.

Ce qui est décidé :

- les 13F sont déposés par les gérants, aucune API ne répond « qui détient ce
  titre » : on **pré-calcule** depuis les jeux trimestriels de la SEC, une
  requête par trimestre ;
- le signal compte les **institutions**, pas les actions : ce n'est pas un flux
  d'argent ;
- il est corrigé de la dérive médiane du trimestre ;
- sous 50 institutions au trimestre précédent : `null`, jamais « stable » ;
- le vocabulaire est distinct de celui du signal des initiés ;
- le jeu paraît environ deux mois après la fin du trimestre : ce délai est
  attendu.

Les seuils et leur calibrage sont écrits dans le module.
