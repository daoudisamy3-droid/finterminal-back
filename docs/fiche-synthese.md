# Fiche synthèse d'une page

`app/services/tear_sheet.py` (pur), servi par
`GET /api/v1/ticker/{symbol}/tear-sheet` et l'outil MCP `ticker_tear_sheet`.
Protocole, mesures et décision A : `docs/phase0/fiche-synthese.md` ; la part des
initiés : `docs/phase0/part-dirigeants.md`. Rien n'est recopié ici.

## Décidé

- **La fiche choisit et cite, elle ne recalcule rien** : 26 chiffres, chacun
  avec l'outil, la source et le chemin qui le servent. Aucune note, aucune
  couleur, aucun avis.
- **Elle rappelle les huit routes, pas leurs services** : chaque route garde ses
  chaînes de sources, ses gardes de devise et son cache.
- **Une seule source par concept** : cours et capitalisation sur `ticker_quote` ;
  bêta sur `ticker_risk_metrics`, avec son indice et sa fréquence ; la
  volatilité est un GARCH à un jour annualisé, et le dit.
- **`null` porte sa raison, `0` est une valeur.** La raison de l'outil est
  relayée telle quelle.
- **Un outil muet ne fait tomber que ses concepts.** Un 404 étiqueté est une
  réponse : l'étiquette devient la raison (`phase0` §9).
- **Multiples sur une base négative retenus ou expliqués** (EV/EBITDA, P/E).
- **`insiders_pct` vient de `ticker_holders`, en pourcentage**, et compte aussi
  les gros actionnaires. Le relevé de R31-1 le donnait encore en fraction.
- **Toute évolution de forme monte `TEAR_SHEET_SHAPE_VERSION`.**
