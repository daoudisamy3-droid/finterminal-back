# Trimestres lus dans les 10-Q — un témoin à côté de Yahoo

Fichier : `app/services/xbrl_quarters.py`. Mesures :
`docs/phase0/trimestriels-10q.md`, `trimestriels-10q-apparies.md` (R2).

- Ne remplace jamais une valeur Yahoo ; cinq concepts, pas les investissements
  (périmètres différents, accord jamais mesuré).
- Déclaré seulement : un trimestre déduit par soustraction de cumuls vaut `null`
  avec sa raison. Pas de quatrième trimestre, donc aucun total sur douze mois.
- Un premier trimestre de 16 semaines (`KR`, `ACI`, `CAVA`) est servi avec
  `long_quarter: true` : 111 jours exactement, au lendemain d'un exercice déposé
  sous la même balise. Toute autre période longue est refusée : c'est une société
  née en cours d'année ou une transition. Un trimestre de 16 semaines placé
  ailleurs dans l'année (`ESCA`, `CRAI`) reste absent. Mesure :
  `docs/phase0/premier-trimestre-seize-semaines.md` (D235).
- Un triplet à une échelle de mille du neuf-mois est retiré et nommé, jamais
  divisé ; un triplet seulement divergent reste servi, marqué.
- Le premier tag de la chaîne qui porte une fin de trimestre la garde ; le tag
  est servi point par point (le chiffre d'affaires 10-Q n'a pas toujours le
  périmètre de Yahoo).
