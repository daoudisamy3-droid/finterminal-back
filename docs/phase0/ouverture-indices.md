# D126-0 — la variation d'un indice entre l'ouverture de sa place et le premier cours

Sonde : `scripts/measure_ouverture_indices.py`, critères écrits et poussés
**avant** toute lecture du panel (`ee806f47`). Gel :
`docs/phase0/ouverture-indices.json`. Verdict rejouable hors réseau :

    python -m scripts.measure_ouverture_indices

## Ce qui était connu avant

Le lundi 2026-12-07 de 00:10 à 00:12 UTC, `^N225` seul : veille = cours =
59 944,73, `regularMarketChangePercent` 0, cours daté du vendredi, séance du
lundi ouverte depuis 00:00 UTC. `markets_indices` servait « Nikkei 0 % »
(`change_basis: yahoo_change_percent`) quand sa propre courbe portait −2,70 %.

## Ce qui a été lu

Lundi 2026-12-07, de **00:26:49 à 02:24:52 UTC**, toutes les deux minutes :
**432 lectures, 0 erreur**. Panel : les sept indices d'Asie qui ouvrent entre
01:00 et 02:00 UTC (`^TWII`, `^STI`, `^KLSE`, `^HSI`, `000001.SS`,
`399001.SZ`, `^JKSE`), plus les treize indices de `markets_indices` lus au
début comme témoins.

| indice | état E (veille = cours, pourcentage 0) | lectures | ouverture déclarée | ligne précédente | veille officielle |
|---|---|---|---|---|---|
| `^STI` (Singapour) | 01:12:51 → 01:14:51 | 2 | 01:00 UTC | 5 014,84 | 5 014,84 |
| `^HSI` (Hong Kong) | 01:16:51 → 01:34:51 | 10 | 01:30 UTC | 22 536,62 | 22 536,60 |

Les cinq autres indices du panel n'ont jamais été lus en état E.

## Critères

- **C1** (le défaut est général) : 2 indices en état E, seuil 2 → **passe**.
- **C2** (la ligne précédente dit la vraie variation) : 2 / 2 à moins de
  0,02 % de la veille officielle lue juste avant → **passe**.
- **C3** (elle la dit aussi hors du défaut) : 19 / 19 indices, à leur
  première lecture non confondue, ligne précédente à moins de 0,02 % de
  `previousClose` → **passe**.
- **C4** (le défaut se reconnaît sans regarder le zéro) : 12 / 12 lectures en
  état E portent un cours d'avant séance (`regularMarketTime` antérieur à
  `currentTradingPeriod.regular.start`) → **passe**.

**Retenu** (C1 à C4) : la variation d'un indice qui attend le premier cours de
sa séance se recalcule sur la ligne quotidienne précédente,
`change_basis: "previous_daily_row"`, `null` nommé sans elle.

## Ce que ça ne dit pas

- La durée de l'état E varie : 2 min à Singapour, 18 min à Hong Kong, au moins
  2 min au Nikkei. Elle n'est pas bornée par cette mesure, et la règle n'en
  dépend pas : elle lit l'heure du cours, pas la durée.
- Seuls des **indices** ont été lus. Les contrats à terme (D120, matières
  premières le dimanche) et le change ne passent pas par cette règle : leur
  pourcentage publié a été mesuré juste (9 / 9), on n'y touche pas.
- Les ouvertures d'Europe (08:00) et de New York (14:30) ne sont pas dans la
  fenêtre lue ; elles sont couvertes par la même règle, non par une mesure.
