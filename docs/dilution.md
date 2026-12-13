# Dilution — une capacité et des mentions déposées, jamais une émission

Fichiers : `app/services/shelf_registration.py`, `app/services/atm_program.py`
(blocs `shelf_registration` et `atm_program` de `/quality`). Mesures :
`docs/phase0/dilution.md`, `docs/phase0/dilution-atm.md` (R13).

**Étagère d'émission** : la capacité d'émettre sans nouvel enregistrement. Lue
sur l'index, sans ouvrir un document. La limite de trois ans court de la date
d'effet ; sans avis `EFFECT` dans l'index elle est `null` avec sa raison. Une
étagère passée n'est pas servie ; un retrait avant la limite n'est pas lu, la
limite est donc une borne haute.

**Programme de vente au fil du marché** : les dépôts qui en parlent, en deux
lignes jamais additionnées (suppléments de prospectus, enregistrements),
décision `#502`. Le compte n'est servi que si chaque requête au plein texte de
la SEC est complète, sinon `null` avec sa raison et les dépôts lus restent
listés. Aucun appel si l'index ne porte aucune des formes visées.

Aucun verdict de dilution, aucun nombre d'actions.
