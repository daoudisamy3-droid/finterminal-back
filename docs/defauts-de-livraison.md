# Défauts de livraison (fails-to-deliver) de la SEC

Fichiers : `app/services/fails_to_deliver.py` (lecture d'un fichier, module pur),
`app/routes/fails_to_deliver.py` (lecture du jeu). Job hebdomadaire :
`scripts/refresh_fails_to_deliver.py`. Mesures :
`docs/phase0/fails-to-deliver.md`.

Ce qui est décidé :

- un **jeu reconstruit** chaque mercredi, limité aux titres suivis ; la route ne
  lit jamais la SEC ;
- un fichier dont l'en-tête ou le compte de fin ne tient pas est **refusé
  entier** ; le prix « . » est une absence (`null`) ;
- trois états distincts : le nombre publié, le `0` cité (titre dans le jeu et
  date couverte, sans ligne), et « pas cherché » — hors de ces listes, une
  absence n'est pas un zéro ;
- deux CUSIP le même jour : jamais sommés, `quantity` sort `null` ;
- les symboles hors forme US sans séparateur sont refusés : leur écriture dans
  les fichiers n'a pas été mesurée ;
- **aucun signal** n'est tiré du chiffre : les deux phrases de la page de la SEC
  accompagnent chaque réponse.
