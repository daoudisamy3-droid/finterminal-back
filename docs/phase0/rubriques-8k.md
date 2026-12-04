# Phase 0 — chaque rubrique 8-K servie ou écartée avec son motif (D89)

Rejouable : `python -m scripts.measure_rubriques_8k` (gel
`rubriques-8k.json`, relu hors réseau ; `--fetch` le refait, SEC).

## 0. Le défaut

Mesuré au MCP le 2026-12-04 : `watchlist_filings` montre le 8-K
`2.05,7.01,9.01` d'`ARDX` accepté le 2026-12-03 ; `ticker_filing_alerts("ARDX",
months=3)` rend **0 alerte**, et `2.05` n'est ni dans `definitions` ni dans
`excluded_items`. `ITEM_TO_TYPE` porte six rubriques, `EXCLUDED_ITEMS` cinq,
sur les 33 du formulaire (`docs/sources/sec-form-8-k.md`).

## 1. Protocole — écrit avant la mesure

**La règle de tri n'est pas à nous.** C'est celle du formulaire, déjà
transcrite au lot 12-1 : une rubrique est un événement sauf si le formulaire dit
qu'elle n'en désigne pas un (7.01, 8.01, 9.01) ou qu'elle ne concerne pas une
société cotée en actions (section 6). Les deux écarts déjà décidés pour les
alertes restent (2.02 et 5.07, servis par d'autres routes). **Tout le reste est
servi**, sans choisir ce qui paraît intéressant : 22 rubriques servies, 11
écartées, aucune tue.

**Ordre de lecture** : les neuf types existants gardent leur rang ; les seize
neufs suivent, dans l'ordre des numéros du formulaire. Aucun classement neuf par
importance : ce serait un jugement de plus.

**Panel** : les émetteurs nommés par `docs/phase0/filing-alerts.md` et les
titres US du portefeuille et de la liste suivie, relevés au MCP le 2026-12-04.

**Critères, et ce qu'on fait s'ils tombent** :

| | critère | s'il tombe |
|---|---|---|
| K1 | aucune rubrique observée sur 120 mois n'est ni servie ni écartée | la nommer et la trancher avant de coder |
| K2 | le pire payload réel du panel (120 mois, `limit` 400) reste sous 200 Ko, enveloppe comprise | baisser `MAX_LIMIT` |
| K3 | le pire payload possible (400 alertes à l'étiquette la plus longue) reste sous 200 Ko | baisser `MAX_LIMIT` |

Mesuré en plus, sans seuil : le nombre d'alertes par rubrique neuve, et les
émetteurs que le plafond par défaut (200) coupe à 24 mois avant et après — la
coupe est déjà dite par `window.alerts_hidden`.
