# D150 — En séance, le portefeuille de ce jour est comparé à l'indice de la veille

Relevé le **vendredi 2026-12-11 à 15:11 UTC** au MCP (Londres ouverte, clôture
à 16:30), en complétant la file : D145 et D146, seules lignes `PRÊT`, étaient
hors de leur fenêtre. `portfolio_benchmark` v5 servait le portefeuille aux cours
du moment contre `ISDW.L` à **62,23** (clôture du 10/12), quand
`ticker_quote("ISDW.L")` donnait **61,07** à 14:54 (−1,86 %). D91 avait réglé le
soir (cotation prise après la cloche) sur une mesure faite un samedi : la séance
en cours n'avait pas été lue.

Rejouable : `python -m scripts.measure_benchmark_en_seance`, sur le gel
`docs/phase0/benchmark-en-seance.json` (champs recopiés du MCP).

## Critères fixés avant la lecture jugée

La lecture de 15:11 ci-dessus a fait ouvrir la ligne : elle ne juge pas. La
lecture jugée est faite après le push de ce fichier.

- **C1** pendant la séance XLON, le payload servi porte un
  `benchmark.last_price_date` antérieur à `valuation_date`.
- **C2** à la même minute, la cotation d'`ISDW.L` est un `regularMarketPrice`
  daté de `valuation_date`, horodaté à 30 minutes au plus de la plus ancienne
  cotation du jour des lignes ouvertes : les deux côtés sont au même instant.
- **C3** l'écart en euros recalculé à cette cotation diffère de l'écart servi
  d'au moins **1 €**.

Si les trois tiennent, la cotation du jour remplace la clôture de la veille, et
le payload la nomme cours de séance, jamais clôture. C2 tombe : la comparaison
reste en l'état et c'est l'écran qui doit le dire.
