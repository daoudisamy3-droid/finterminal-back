# Les documents du FOMC (réunions de la Fed)

Fichier : `app/services/fomc.py`. Mesures : `docs/phase0/fomc-documents.md`.
Conditions du site : `docs/sources/federalreserve-conditions-2026-11-18.md`.

- **Lecture à la requête**, sans table : donc ni travail planifié ni seuil
  `/health`.
- La page du calendrier fait la liste, réunions à venir comprises. Elle est
  cachée quelques heures : le **flux** des communiqués sert de témoin de
  fraîcheur, et un communiqué de décision absent de la page est servi depuis le
  flux, marqué `statement_source: "feed"`. Seul ce titre est pris : la forme du
  lien est la même pour tout communiqué monétaire.
- Le texte est celui du bloc d'article, **en-tête compris** : le couper
  supposerait une forme que la mesure n'a pas fixée.
- **Aucune lecture du ton** : des documents datés, avec leur lien et la
  citation du Board.
- Une panne rend sa raison et n'est jamais cachée.
