# D88 — le communiqué déposé avant son rapport

Sonde : `scripts/measure_communique_sans_rapport.py`. Index `submissions` de la
SEC figé le 2026-12-04 à 15:48 UTC (`communique-sans-rapport-index.json`,
361 lignes), résultats dans `communique-sans-rapport.json`. Panel : les titres
du portefeuille et de la liste suivie déposants SEC (RIO, EOG, TMDX, TTAN,
NAVN, RS, MPWR, KEX, ARDX). RIO est un déposant étranger, sans `10-Q` : rien à
mesurer. Reste huit déposants domestiques.

## 1. Le défaut

`pair_reports` bornait les 2.02 non appariés au dépôt du rapport le plus récent.
Un 2.02 postérieur n'entrait dans aucune liste. À la lecture : **un** cas ouvert,
le 8-K `2.02,9.01` de TTAN du 2026-12-03 (`0001638826-26-000122`).

## 2. Combien de temps un communiqué attend son rapport

Jours entre le dépôt du communiqué et celui de son rapport, huit rapports par
titre (quatre chez NAVN) :

| titre | médiane | max |
|---|---|---|
| EOG, TMDX, ARDX | 0 | 0 |
| NAVN | 1 | 8 |
| TTAN | 5,5 | 20 |
| MPWR | 5,5 | 25 |
| RS | 7 | 8 |
| KEX | 11 | 19 |

Le trou durait donc jusqu'à **25 jours**, juste après les résultats.

## 3. Un 2.02 d'après le dernier rapport est-il un communiqué ?

Jugé après coup, sur chaque intervalle entre deux rapports servis : **61** 2.02
déposés après un rapport, **52** devenus le communiqué du rapport suivant,
**9** non.

| titre | jamais devenu communiqué | rubriques |
|---|---|---|
| EOG | 7 (vers le 10 de chaque début de trimestre) | `2.02` seul |
| TMDX | 2026-02-27, complément au 10-K | `2.02,9.01` |
| ARDX | 2026-01-08, chiffre d'affaires non audité | `2.02,8.01,9.01` |

La pièce jointe (`9.01`) écarte les sept d'EOG et pas les deux autres. Aucune
règle d'index ne permet d'affirmer « communiqué » avant le rapport.

## 4. Ce qui en découle

- Liste à part, `item_202_after_last_report`, datée, rubriques et `has_item_901`
  tels que l'index les porte. Aucune affirmation.
- Son accession se lit par `document=release`, avec `report: null`.
  `document=mdna` sort en 422 : il n'y a pas de rapport.
- Lu sur le 8-K de TTAN par le chemin de production : pièce `EX-99.1`
  (`ttan-20261203xexx991.htm`), 71 377 caractères, 72 443 octets servis, une
  partie.

## 5. Le front

Il ne lit de `/earnings-documents` que le bloc `foreign_reports`
(`useTickerForeignReports`) : les rapports et communiqués américains ne sont
affichés nulle part. Rien à corriger côté écran ; la nouveauté se lit par l'outil
`ticker_earnings_documents`.

## 6. Limites

- Huit titres, tous du portefeuille ou de la liste suivie.
- L'index `submissions` est caché par `/filings` : un 8-K tout juste déposé
  attend l'expiration de ce cache.
