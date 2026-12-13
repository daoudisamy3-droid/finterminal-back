# R80 (P5-1) — filings.xbrl.org, couverture sur nos lignes

Relevé le 2026-12-13 à 18:50 UTC. Rejouer : `python -m scripts.measure_filings_xbrl`
(`--fetch` pour relire le réseau). Gel : `filings-xbrl.json`.

## Verdict

**Utile pour le Royaume-Uni et les Nordiques, inutilisable pour une ligne
allemande.** C1 manqué : une ligne détenue européenne sur deux (RIO oui, AIXA
non). C2, C3, C4 tenus. Rien dans `app/`.

## La source

| | |
|---|---|
| API | `https://filings.xbrl.org/api` (JSON:API), sans clé ; aucun plafond chiffré, le site se réserve d'en poser |
| Index complets | `/indexes/filings-{année}.json`, 2020 à 2026 (2019 : 404), 0,6 à 7,8 Mo, `application/json` |
| Volume | 27 839 dépôts, Ukraine comprise |
| Licence (`/docs/about`, SHA-256 `8e90d567…3006`) | « At present, there are no restrictions on the ways that the data can be used. » |
| Exhaustivité, même page | « the repository is not complete » ; **Germany** et **Ireland** ne sont pas collectés |
| En-tête | le site demande un contact aux usagers réguliers : à décider avant tout passage en production |

## Nos lignes

Portefeuille et watchlist lus au MCP le jour même ; la watchlist ne porte aucune
valeur européenne. LEI résolu par GLEIF depuis l'ISIN, jamais tapé.

| ligne | dépôts | exercices | dernier dépôt indexé |
|---|---|---|---|
| RIO (Rio Tinto plc, détenue) | 5, annuels | 2021 à 2025 | 2025 indexé le 2026-03-04 |
| AIXA (AIXTRON SE, détenue) | **0** (émetteur inconnu, 404) | — | — |
| NVO (vendue, pour référence) | 24, trimestres compris | 2020 à T3 2026 | T3 2026 indexé le 2026-11-11 |

Le xBRL-JSON de RIO 2025 pèse 5,4 Mo et porte chiffre d'affaires, résultat net,
actif, capitaux propres, dette et charges d'intérêts. Celui-là passe le plafond
de 200 Ko : une route ne pourrait servir que des postes choisis, pas le document.

## Ce qu'un pays couvre, et ce qu'il cesse de couvrir

Couples (émetteur, période) distincts par année de clôture :

| année | GB | FR | NL | DK | SE | ES | IT | PL | DE |
|---|---|---|---|---|---|---|---|---|---|
| 2022 | 647 | 237 | 132 | 390 | 362 | 125 | 151 | 297 | 0 |
| 2023 | 633 | 215 | 124 | 446 | 355 | 123 | 142 | 158 | 0 |
| 2024 | 582 | 219 | 126 | 432 | 349 | 119 | 165 | 6 | 0 |
| 2025 | 548 | 181 | 111 | 478 | 348 | 121 | 110 | 0 | 0 |

**La couverture d'un pays peut s'arrêter sans préavis** : la Pologne passe de 297
à 0, le Luxembourg de 62 à 3. Un lecteur devra servir la date du dernier dépôt,
jamais supposer qu'un exercice absent n'a pas été publié.

Délai médian entre la clôture et l'indexation : 137 jours (2022), 129, 128,
119 (2025). Les 1 043 jours de 2020 sont un rattrapage, pas une cadence.

## Ce que ce lot ne dit pas

- La part des sociétés cotées d'un pays réellement couverte : aucun dénominateur
  n'est lu, les effectifs ci-dessus ne sont pas un taux.
- L'exactitude des montants : présence des concepts seulement, aucun recoupement.
- L'Allemagne : une autre source (registre des entreprises) n'est pas mesurée.
