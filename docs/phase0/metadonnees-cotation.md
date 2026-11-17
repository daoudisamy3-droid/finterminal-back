# Phase 0 de R33 — première cotation, place, fuseau

Rejouable : `python -m scripts.measure_metadonnees_cotation` (relit
`metadonnees-cotation-gel.json`, recopie de `ticker_profile` au MCP le
2026-11-17 ; aucun réseau).

## Question

La feuille dit « vient avec `history_metadata`, sans appel de plus ». Que sert
déjà la fiche, et que manque-t-il vraiment ?

## Mesure (5 titres : 3 US, 2 hors US)

| titre | source | place | fuseau | première séance |
|---|---|---|---|---|
| RIO, EOG, NVO | `fmp` | oui (`NYSE`) | **non** | **non** (`ipoDate` seul : 1990-06-28, 1989-10-04, 1981-04-30) |
| AIXA.DE | `yfinance` | oui (XETRA) | `Europe/Berlin` | 1997-11-11 |
| 6525.T | `yfinance` | oui (Tokyo) | `Asia/Tokyo` | 2023-10-25 |

**Hors US : 2 titres sur 2 portent déjà les trois champs, sans appel de plus.
US : 0 sur 3** — la route de profil prend FMP en tête, qui ne sert ni fuseau ni
première séance, seulement `ipoDate`.

## Ce que ça tranche

- Le manque est **américain seulement**, et c'est exactement là qu'un fuseau se
  déduit à tort du symbole (règle `history_metadata` du dépôt).
- `ipoDate` (FMP) n'est pas la première séance : une date d'introduction et une
  première cotation sont deux dates, ne jamais l'une pour l'autre. Non mesuré
  ici faute de première séance US à comparer.
- Limite de l'échantillon : 5 titres, une seule place hors US par pays.

## Suite (R33-1)

Sonde de `yf.Ticker(s).history_metadata` sur les titres US du panel, au MCP si un
outil la sert, sinon `BLOQUÉ` avec la commande ; puis ajout au profil des trois
champs, `null` nommé quand la source est muette. Aucun fuseau déduit du suffixe.

## R33-1 — protocole (écrit avant la lecture du 2026-11-17)

`python -m scripts.measure_metadonnees_cotation_us --fetch`, depuis le poste
(Yahoo y répond ; aucun outil MCP ne sert `.info` d'un titre US, la route de
profil prenant FMP en tête). Panel : 10 titres US (RIO, EOG, NVO, CRWD, VOXR,
TMDX, ARDX, RS, AAPL, BRK-B) et 3 hors US (AIXA.DE, 6525.T, et BHP.AX, où
minuit local tombe la veille en UTC). Par titre : `.info`, `history_metadata`,
date de la première bougie quotidienne de `history(period="max")`.

Critères fixés d'avance :

- **C1** — `.info` porte `exchangeTimezoneName` ET `firstTradeDateMilliseconds`
  sur au moins 9 titres US sur 10 : sinon on ne sert pas, on nomme le manque.
- **C2** — la première séance convertie **dans le fuseau de la place** égale la
  date de la première bougie servie sur au moins 12 titres sur 13 ; chaque écart
  est nommé, et le champ se sert sous le nom de la source, jamais comme « la
  première bougie ».
- **C3** — si la conversion en UTC donne un autre jour que la conversion locale
  sur au moins un titre, la date se convertit dans le fuseau de la place
  (et un test l'épingle).
