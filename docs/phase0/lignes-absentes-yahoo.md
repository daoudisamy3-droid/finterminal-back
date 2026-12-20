# D236-3 (a) — `/fundamentals` nomme les lignes que Yahoo ne sert plus

## La question

`/fundamentals` (`ticker_fundamentals`) relaie les trois états de Yahoo tels
quels. Depuis décembre 2026, Yahoo y répond une liste VIDE pour six lignes du
compte de résultat. La réponse ne le dit pas : la ligne manque, simplement, et
l'écran (`tickerData.js`, `quarters10qLabels.js`, qui lisent `Total Revenue`)
affiche une ligne « Chiffre d'affaires » vide, sans raison.

## Ce qui est déjà mesuré (rien n'est remesuré ici)

| mesure | où | résultat |
|---|---|---|
| D236, 2026-12-20 20:17 UTC | `docs/phase0/actions-sans-temoin.md` | les six lignes vides sur `EOG`, `RIO`, `AIXA.DE`, en annuel, trimestriel et glissant ; 0 moyenne diluée sur 33 cotations et 8 autres titres |
| D236-2, 2026-12-20 | `docs/phase0/chiffre-affaires-operating-revenue.md` | `Total Revenue` servi sur 0 titre sur 60 ; `Operating Revenue` concorde avec la SEC sur 84,75 % des exercices seulement (189/223) |
| gel du 2026-11-23 | `docs/phase0/trimestriels-10q-apparies-brut.json` | `Total Revenue` présent chez 12 titres sur 12 (dont `JPM`, `NEE`, `PLD`) |

## Relu au MCP pour cette étape (2026-12-20, vers 21:30 UTC)

- `ticker_fundamentals("EOG")` (annuel, détenue) : `source: "yfinance"`, aucune
  des six lignes ; `Operating Revenue` 22 582 M$ et `Normalized EBITDA`
  11 923 M$ en 2025 sont servis.
- `ticker_fundamentals("AIXA.DE", "quarter")` (détenue) : aucune des six ;
  `Operating Revenue` 183,6 M€ au 2026-09-30.

## Décision

- Les six lignes sont SURVEILLÉES : `Total Revenue`, `EBITDA`, `Basic EPS`,
  `Diluted EPS`, `Basic Average Shares`, `Diluted Average Shares`.
- Quand Yahoo répond, la route sert `absent_lines.income` : celles des six
  qui n'ont aucune valeur (absentes, ou nulles sur toutes les périodes ; un `0`
  est une valeur). Raison `not_in_source_response` : c'est tout ce que la
  réponse prouve. Elle ne dit pas « Yahoo a cessé » pour un titre donné — une
  banque peut ne jamais avoir eu d'EBITDA.
- RIEN n'est mis à la place : ni `Operating Revenue` sous le nom du chiffre
  d'affaires, ni `Normalized EBITDA` sous celui de l'EBITDA (D236-2).
- Servi par FMP : libellés différents, non jugés (`absent_lines: null`,
  `source_is_not_yahoo`).

## Ce que ça ne fait pas

- Pas de surveillance qui dirait qu'une ligne disparaît chez tous les titres à
  la fois : c'est D236-4, avec seuil et témoins écrits avant lecture.
- Rien à l'écran : la phrase « Yahoo ne publie plus cette ligne » sous la
  ligne vide est la ligne front F160.
