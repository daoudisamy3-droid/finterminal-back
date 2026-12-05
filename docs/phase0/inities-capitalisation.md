# D102 — la capitalisation qui sert de dénominateur aux ventes d'initiés

## Critères, fixés le 2026-12-05 AVANT de lire les six autres titres

Déjà lu à ce moment : `NAVN` et `RS` au MCP (signal et cotation), les cotations
du panel. Panel : les titres américains du portefeuille et de la liste suivie
(`NAVN`, `RS`, `MPWR`, `KEX`, `ARDX`, `TTAN`, `TMDX`, `EOG`).

- **C1 — changer de dénominateur** (prendre la capitalisation de la cotation) :
  seulement si au moins UN verdict du panel change avec elle. Sinon le
  dénominateur reste, et seuls sa source et sa date sont ajoutés.
- **C2 — nommer la source** : toujours (c'est le code qui la connaît).
- **C3 — dater** : une date n'est servie que si la source en porte une dans la
  même réponse que la capitalisation, et si `marketCap / cours daté` rend le
  nombre d'actions de cette réponse à 1 % près sur tout le panel qu'elle sert.
  Sinon `null` avec sa raison. La date de mise en cache n'est pas une date de
  la source.
- Aucun seuil du signal ne change.

## Mesures du 2026-12-05 (clôture du 04/12)

Rejouer : `python -m scripts.measure_inities_capitalisation` (valeurs MCP
recopiées dans le `.json`) ; `--fetch` relit `.info` de yfinance.

| titre | source servie | écart cotation / signal | points de base servis | à la cotation | verdict |
|---|---|---|---|---|---|
| NAVN | FMP | +6,15 % | 90,48 | 85,24 | DISTRIBUTION, inchangé |
| RS | FMP | +0,70 % | 4,66 | 4,62 | NEUTRE, inchangé |
| MPWR | FMP | 0,00 % | 9,90 | 9,90 | NEUTRE, inchangé |
| KEX | FMP | 0,00 % | 3,63 | 3,63 | NEUTRE, inchangé |
| ARDX | FMP | −5,93 % | 15,49 | 16,47 | DISTRIBUTION, inchangé |
| TTAN | FMP | +6,43 % | 65,34 | 61,39 | DISTRIBUTION, inchangé |
| TMDX | FMP | −0,13 % | 3,24 | 3,24 | NEUTRE, inchangé |
| EOG | FMP | +0,81 % | 1,01 | 1,01 | NEUTRE, inchangé |

- **C1 : non.** Aucun verdict ne change sur 8 : le dénominateur reste.
  `MPWR` est à 9,90 pour un seuil de 10 : une capitalisation 1,0 % plus basse
  le ferait passer.
- **D'où vient l'écart.** FMP répond sur les 8. Son profil est caché 7 jours :
  `ARDX` porte 919 269 426 à un cours de 3,657 contre 3,44 en clôture. Sur
  `NAVN` le cours est le même (29,73) et le montant vaut exactement ce cours
  fois `sharesOutstanding` de yfinance (245 330 797), contre
  260 410 493 pour `impliedSharesOutstanding` : le nombre d'actions diffère.
  Observé sur ce titre, la règle de FMP n'est pas établie.
- **C3 : FMP ne date pas.** Son profil ne porte aucun champ de date :
  `market_cap_as_of` `null`, `source_gives_no_date`.
- **C3 : yfinance date.** `marketCap / regularMarketPrice` rend
  `impliedSharesOutstanding` à 0,00 % sur 8 titres sur 8 (`sharesOutstanding`,
  une seule classe, sur 6) : `regularMarketTime` date la capitalisation. Ce
  repli ne servait aucun des 8 titres ce jour-là.

## Ce qui change

`signal.market_cap_source`, `market_cap_as_of`,
`market_cap_as_of_unavailable_reason`, cachés avec le montant (clé `v8`).
Montant, seuils et verdicts inchangés.
