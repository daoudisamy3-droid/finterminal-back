# Phase 0 — D144 : la série quotidienne est divisée avant de porter sa division

Sonde `scripts/measure_division_serie.py` ; gels `division-serie.json` (deux passages,
2026-12-08 17:24 et 17:27 UTC, puis trois jusqu'au 11/12) et `division-serie-temoins.json`.
**Règle tenue et codée le 2026-12-11** (dernière section).

## Le défaut servi

MCP, le 2026-12-08 à 17:23 UTC, jour du regroupement 1 pour 10 de `RC` :

| | servi | cotation |
|---|---|---|
| capitalisation de `ticker_valuation_bands("RC")` | **725 M$** | 80 M$ (`ticker_quote`) |
| `split_factor_since_filing` | 1 | 0,1 attendu |
| P/B courant | 0,47 | 0,05 environ |

Les bandes historiques sont dix fois trop hautes aussi (P/B médian 8,02). `APRE`,
regroupée le même jour, est juste (facteur 0,125).

`quality.load_prices` lit les clôtures ET le plan dans la même série (D136), pour qu'ils
soient à la même échelle. Avant l'ouverture du jour de la division ils ne le sont pas :
les clôtures de `RC` étaient déjà regroupées, et sans bougie du jour la colonne
`Stock Splits` ne portait rien. La réponse, calculée à ce moment-là, est gardée 24 h ;
la série relue à 17:24 est juste. Même lecture pour `/quality` (Altman Z d'origine),
`/shareholder-returns` et les pairs de `/relative-valuation` : déduit du code, non relevé.

## Premier passage : la première règle est refusée

Critères commités avant lecture (`S1` à `S3`, en tête de la sonde). La règle était :
refuser quand le plan mensuel porte une division postérieure à la dernière clôture.

| ligne | série | division au plan | la règle |
|---|---|---|---|
| `AFX.VN` (13 pour 10 le 09/12) | **nouvelle échelle** (7 430,77 pour 9 660) | **aucune**, ni mensuel ni quotidien | ne voit rien |
| `DPR.VN`, `DUB.AX`, `TMX.AX` (09/12) | ancienne | annoncée | refuse |
| `0SZ.F`, `BID.VN` et huit autres (08/12), sans clôture du jour | nouvelle, ou non jugée | portée par une ligne sans clôture | refuserait une série juste |

S2 tombe sur `AFX.VN`. S3 dit de refuser le prix et non de le corriger : les divisions
annoncées n'ont pas toutes divisé la série. **L'annonce et la division de la série sont
deux événements que Yahoo ne synchronise pas.**

## Seconde règle, jugée sur d'autres lectures

Refuser le prix si la série ne porte pas de division postérieure au dernier échange coté
et que sa clôture du jour de cet échange s'écarte du cours coté d'un rapport de 1,1 au
moins (« cotation »), ou si le plan porte une division qu'elle ne porte pas encore
(« plan »). Critères `T1` à `T3` commités avant de l'appliquer.

- **T1, fausses alertes : tenu.** 0 refus sur **103** titres américains sans division
  depuis le 01/12, dont 102 avec une clôture comparée. Le premier gel prévu n'en laissait
  que 74 (0 refus) sur les 100 exigés ; un second gel existant a complété, règle
  inchangée. Lu en séance : l'avant-séance n'est pas couverte.
- **T2, défaut vu : pas encore conclu.** Il faut deux lignes neuves dans l'état fautif.
  `AFX.VN` est refusée par « cotation » au second passage, mais la règle en est née : elle
  ne compte pas.
- **T3, retour : aucun refus** sur les lignes du 08/12 qui portent leur division, à
  rejuger sur celles des 09/12 et 10/12.

## Suite

`collecte` pendant la nuit du 08 au 09/12 : vers 22:10 UTC (`ORN.JO`), 23:10 (places
allemandes) et 05:10 (`DUBRF`), puis avant l'ouverture des places du 10/12. Si deux lignes
neuves ne passent pas dans l'état fautif, `BLNK` et `CETX` le 11/12 dès 05:00 UTC. Puis
`analyse`, et le code seulement si T1, T2 et T3 tiennent.

## Passage du 2026-12-11 à 03:48 UTC : T1, T2 et T3 tenus

`BLNK`, `CETX`, `CYPH` et `JDZG` (divisions du 11/12) ont leur série à la nouvelle échelle
sans division portée, dès avant 05:00 UTC ; la règle les refuse par « cotation ».
`4464.KL` l'avait été par « plan » aux passages précédents.

- **T2 : tenu.** 7 lectures fautives à partir du deuxième passage, 0 manquée, 5 lignes
  neuves (`AFX.VN`, dont la règle est née, ne compte pas).
- **T3 : tenu.** 128 lectures où la série porte sa division, 0 refusée.

La règle est donc à coder dans `quality.load_prices` (prix `null`, raison nommée, dix
minutes), les trois versions de cache montées, test rouge avant le code. Non couvert :
les faux positifs hors séance (T1 a été lu en séance).

## Codée (D144-1)

`app/services/split_series.py`, appelé par `quality.load_prices` ; raison
`split_not_yet_in_price_series`, la règle dans `split_check`. `tests/test_split_series.py`
rejoue chaque lecture du gel par la fonction de l'application : même verdict que la
sonde partout. Vraie chaîne, depuis le poste, 2026-12-11 vers 03:54 UTC, sans cache
(`mesures/d144_vraie_chaine.py`, non versionné) :

| titre | division | rendu | cours coté (10/12) | clôture de la série (10/12) |
|---|---|---|---|---|
| `BLNK` | 1 pour 30 | refusé, « cotation » | 0,1998 | 5,994 |
| `CETX` | 1 pour 6 | refusé, « cotation » | 0,332 | 1,992 |
| `CYPH` | 1 pour 10 | refusé, « cotation » | 1,18 | 11,80 |
| `JDZG` | 1 pour 20 | refusé, « cotation » | 0,072 | 1,44 |
| `MYSZ` | 1 pour 2 | refusé, « cotation » | 0,709 | 1,879 |
| RIO, EOG, CRWD, NVO, AAPL | aucune | servis, `consistent` | | |

`MYSZ` s'écarte de 2,65 et non de 2 : la règle ne juge que l'écart d'échelle, elle ne
cherche pas le rapport, et refuse donc aussi un titre qui aurait bougé de 10 % entre la
barre gardée et la cotation.
