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

## Résultat : les trois tiennent (lu à 15:12 UTC)

| | mesure |
|---|---|
| C1 | cloche XLON à 16:30 ; cours servi du **10/12** pour le 11/12 |
| C2 | cotation 61,07 à 14:54:36, plus ancienne ligne du portefeuille à 14:57:08 : **2,5 min** |
| C3 | écart servi **7,78 €**, au cours du jour **13,32 €** (indice 297,32 € → 291,78 €) |

## Décision

La cotation du jour de l'indice remplace le report dès qu'elle existe, séance en
cours comprise, sous le nom `session_quote` avec son heure ; après la clôture
publiée elle reste `official_quote` (D91, inchangé). Une clôture que la série a
écrite n'est jamais remplacée. Sans cotation du jour (avant le premier échange,
source muette, férié), rien ne change. Forme v6.

## Ce que ça ne fait pas

- L'écran écrit pour l'instant « Cours de l'indice du jj/mm » sans l'heure ni
  « séance en cours » : ligne F111 de la file.
- Une seule séance et une seule heure lues.
- `portfolio_performance` compare des clôtures : non concerné.
