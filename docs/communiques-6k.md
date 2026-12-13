# Communiqués 6-K — la liste et les documents, sans sujet

Fichier : `app/services/foreign_reports.py` (bloc `foreign_reports` de
`/ticker/{symbol}/earnings-documents`). Mesures :
`docs/phase0/communiques-6k.md` (R45).

**Décision** : pour un déposant étranger, on liste les 6-K (date, forme, lien,
pièces telles que publiées). **Aucun sujet et aucun classement** : l'index ne le
nomme pas, et la meilleure règle sur le document n'a eu que 17 justes sur 30.
`subject` vaut `null` avec `subject_not_extracted`.

- Le job `foreign_reports` (mardi 05:00 UTC, watchlist et positions ouvertes)
  lit la SEC ; la requête relit la base et n'ouvre aucun document.
- **Trois états** : des 6-K ; un zéro **lu** (`total: 0` avec le jour de
  vérification et le début de la fenêtre) ; une absence (`null` et sa raison) —
  qui n'est pas un zéro.
- 20 documents servis par défaut, 200 au plus, pour tenir la borne de taille ;
  les totaux portent sur tous.
- Ne lève jamais : une base muette ne coûte pas les documents de résultats.
