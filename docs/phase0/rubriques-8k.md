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

## 2. Mesure (gel du 2026-12-04)

34 émetteurs, 2 413 8-K sur 120 mois, 687 sur 24.

**Avant** (6 rubriques servies, 5 écartées) : **15 rubriques observées et tues**
— 1.02, 1.03, 2.03, 2.04, 2.05, 2.06, 3.01, 3.02, 3.03, 5.01, 5.03, 5.04, 5.05,
5.06, 5.08. `ARDX` sur 3 mois : aucune alerte. 269 alertes à 24 mois au défaut.

**Après** (22 servies, 11 écartées) :

| | mesure | tenu |
|---|---|---|
| K1 | 0 rubrique observée et tue | oui |
| K2 | pire payload réel, 120 mois et `limit` 400 : 72 370 o (`MARA`) | oui |
| K3 | pire payload possible : 152 653 o | oui |

`ARDX` sur 3 mois : le 2.05 du 2026-12-03. 422 alertes à 24 mois au défaut,
aucun émetteur coupé à 200. Pire payload réel aux paramètres par défaut :
**33 225 o** (`SPWR`).

| rubrique neuve | 8-K sur 24 mois | émetteurs |
|---|---:|---:|
| 2.03 obligation financière créée | 41 | 14 |
| 5.03 statuts ou exercice modifiés | 36 | 19 |
| 3.02 titres non enregistrés vendus | 32 | 6 |
| 1.02 fin d'un accord | 13 | 7 |
| 3.01 cotation | 12 | 4 |
| 3.03 droits des porteurs | 9 | 9 |
| 5.08 candidatures d'administrateurs | 6 | 3 |
| 2.05 retrait ou abandon d'activité | 3 | 3 |
| 5.05 code d'éthique | 1 | 1 |
| 1.03, 2.04, 2.06, 5.01, 5.04, 5.06 | 0 (15 en tout sur 120 mois) | — |

**Prix.** `tickers_batch("ticker_filing_alerts", …)` passe de 10 à **6 titres**
(pire cas 33 Ko par titre). Le front compte encore « neuf » types dans deux
phrases et n'a pas de titre court pour les seize neufs (il retombe sur
l'étiquette complète) : ligne F60.
