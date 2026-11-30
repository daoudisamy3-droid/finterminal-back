# impots.gouv.fr — Formulaire 2047, « Revenus 2025 » (cerfa n° 11226*28)

Transcription des lignes du cadre 2 dont le lot 28 a besoin.

| | |
|---|---|
| fichier déposé | `docs/sources/impots-formulaire-2047-2026.pdf` (4 pages, 801 918 octets) |
| URL | `https://www.impots.gouv.fr/sites/default/files/formulaires/2047/2026/2047_5488.pdf` |
| téléchargé le | 2026-11-30, par `curl` depuis le poste |
| SHA-256 | `16cad61d93c00365d91f21b839b2cff714327e4ea7c2ea34aaf56b3449560f88` |
| date que le document se donne | « 2047 N°11226*28 — REVENUS 2025 » |
| date du FICHIER | 2026-02-05 (`/ModDate`), créé le 2026-02-03 |

- **Page 1** : « Indiquez uniquement des montants convertis en € ».
- **Page 2, rubrique 20** : « Lorsque la convention fiscale prévoit l'élimination
  de la double imposition par un crédit d'impôt égal à l'impôt étranger,
  indiquez le montant des revenus perçus (après déduction de l'impôt supporté à
  l'étranger), le taux applicable indiqué dans la notice et le montant de
  l'impôt supporté à l'étranger. Le crédit d'impôt à retenir est égal au montant
  de l'impôt supporté à l'étranger sauf lorsque le produit du montant net du
  revenu par le taux applicable est inférieur. »
- **Page 2, lignes 202 à 208** (dividendes) :
  - 202 « Pays d'encaissement ou d'origine des revenus »
  - 203 « Montant net encaissé »
  - 204 « Taux applicable »
  - 205 « Résultat » (203 × 204)
  - 206 « Impôt supporté à l'étranger »
  - 207 « Crédit d'impôt retenu » — « si ligne 205 < ligne 206, retenir la ligne
    205 ; si ligne 206 < ligne 205, retenir la ligne 206 »
  - 208 « Revenus crédit d'impôt inclus total lignes 203 + 207 »
- **Page 2, ligne 220** : « Revenus n'ouvrant pas droit à crédit d'impôt ».

**Le formulaire calcule donc le plafond sur le NET** (ligne 203 × ligne 204), là
où le résumé du lot 28 dit « taux conventionnel × brut ». Voir
`docs/phase0/dividendes-pays.md` §3 pour l'écart que cela fait sur le compte.
