# Phase 0 — D139 : où lire un calendrier de dividendes entier, qui lève sur une panne

Sonde `scripts/measure_calendrier_dividendes.py`, critères commités avant lecture ;
gel `calendrier-dividendes.json`, lundi 2026-12-07 à 20:19 UTC, 281 titres, 272 lus
(9 disparus, en 404), 8 878 détachements. Le défaut de départ est mesuré en D137
(`plan-divisions.md`, S4) : réseau coupé, `{}` gardé 7 jours, puis
`dividends_native: 0.0` et `none_detached` servis comme un fait.

## Ce qui a été lu

- **V1, échoue : le mensuel est refusé.** Égal au quotidien sur 247 titres entiers
  sur 258. Il ne garde qu'UN détachement par mois : 33 perdus sur 257 pour `MAIN`,
  370 sur cinq fonds à versement hebdomadaire. Cinq autres titres (`KO`, `PG`,
  `JNJ`, `XOM`, `F`) perdent leur tout premier versement, en 1962 ou 1972.
- **V3, échoue : le quotidien seul est refusé.** 14 titres amputés par une division,
  trois versent :

| titre | division | quotidien brut | mensuel brut | servi jusqu'ici |
|---|---|---|---|---|
| `RC` | 08/12 | 1 | 57 | **0** |
| `ACP` | 07/12 | 7 | 188 | **0** |
| `MYND` | 07/12 | 1 | 1 | **0** |

  Sans aucune panne, la veille et le jour d'une division, FinTerminal servait donc
  « aucun dividende », et le gardait 7 jours. `RLYB`, qui ne verse rien, sortait
  avec un montant `NaN`.
- **L'union des deux** égale le quotidien sur **258 titres entiers sur 258**, sans
  doublon, et porte les 57, 188 et 1 détachements des trois amputés.
- **V2.** Quotidien brut contre calendrier servi : 247 sur 258, les onze écarts lus.

| titres | écart | cause |
|---|---|---|
| `KO` et `PGR` 2001, `2236.TW`, `LUMI.TA`, `ICL.TA` | un à deux jours | yfinance range un détachement tombé hors de sa série à la séance d'avant ; la réponse brute porte le vrai jour |
| `VOD.L`, `AGL.JO`, `EQNR.OL`, `0005.HK`, `GRTUF` | moins de 0,004 % du montant | le montant bouge entre deux lectures, sur des sociétés qui déclarent dans une autre devise : conversion au change du moment, déduite et non prouvée |
| `5606.KL` | en plus, daté du 08/12 | pas encore détaché à la lecture |

- **V4.** Aucun événement ne porte de devise, aucun montant n'est servi en texte.
- **V5.** Un titre porte un détachement à venir (`5606.KL`).
- **V6, tenu.** Réseau coupé → `Timeout` ; symbole inconnu → 404 ; `TTAN`, qui ne
  verse rien → des bougies et un calendrier vide.

## Décision

- `get_dividends` lit les **deux** séries brutes et en sert l'union. Une panne, un
  refus ou une réponse sans bougie sur l'UNE des deux **lève**, et rien n'est gardé.
  `{}` veut dire « aucun dividende détaché ». Un détachement à venir est écarté.
- Durée de garde : **24 h, celle du plan de divisions**, au lieu de 7 jours. Le
  montant par action est rétro-ajusté des divisions et se multiplie par une quantité
  remise à l'échelle par leur plan ; gardé plus longtemps que lui, le brut dû serait
  faux du rapport de la division. Déduit du code, non mesuré. Effet de bord voulu :
  un détachement neuf paraît en un jour au plus, au lieu de sept.
- Aucun lecteur à changer : `load_dividend_map` séparait déjà `None` (pas lu) de
  `[]` (rien détaché), la source ne lui donnait jamais le premier.

## Le code livré, sur le vrai réseau

34 titres relus, 34 égaux au gel, lignes détenues et suivies comprises ; `RC` 57,
`ACP` 188. 0,24 s en médiane, 0,57 s au plus, pour les deux lectures. Livre factice
de D137 : réseau coupé, la lecture lève et rien n'est écrit ; la source revenue, la
ligne sort `unrecorded_detachment` et `null`, plus `none_detached` et 0.

## Non traité

- La veille et le jour d'une division, un titre qui détache plusieurs fois par mois
  n'a que le mensuel : un détachement par mois. Aucun cas dans le panel.
- Un calendrier lu juste AVANT une division reste gardé jusqu'à 24 h après, comme le
  plan lui-même : ligne D140.
