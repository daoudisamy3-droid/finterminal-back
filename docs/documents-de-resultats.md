# Quel communiqué va avec quel rapport

Fichier : `app/services/earnings_documents.py` (route
`/ticker/{symbol}/earnings-documents`). Mesures :
`docs/phase0/resultats-documents.md`, `resultats-texte.md`,
`communique-sans-rapport.md`.

- Un 10-Q ou 10-K d'origine est apparié au 8-K à item 2.02 le plus tardif entre
  la fin de période et le dépôt du rapport (56 sur 56).
- Un 2.02 n'est pas toujours le communiqué : les non appariés sont servis à
  part (`other_item_202`), avec `has_item_901` tel que l'index le porte.
- Ceux déposés après le dernier rapport sont servis à part et lisibles, sans
  affirmer qu'ils sont le communiqué du suivant (9 sur 61 ne l'étaient pas).
- Déposant étranger : rien dans l'index ne désigne le communiqué, donc
  `reports: []` avec sa raison, jamais un 6-K pris au hasard. La liste des 6-K
  est dans `docs/communiques-6k.md`.
