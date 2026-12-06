# D118 — Matières premières : la série continue de Yahoo contre le contrat coté

Mesuré le **dimanche 2026-12-06 à 20:33 UTC**, depuis le pilote local, sur les
neuf symboles de `YAHOO_COMMODITIES`. Rejouable :

    python -m scripts.measure_matieres_echeances --fetch   # relit Yahoo, fige le JSON
    python -m scripts.measure_matieres_echeances           # relit le gel

Gel : `docs/phase0/matieres-echeances.json`. Critères dans l'en-tête du script,
poussés (`9ce80390`) avant la lecture des neuf ; aucun amendement. Lu avant de
les écrire, et dit dans le script : les champs de `ZW=F`, et l'écart du blé et du
maïs sur cinq séances.

## Ce qui est mesuré

| critère | résultat | verdict |
|---|---|---|
| C1 `.info.underlyingExchangeSymbol` nomme le contrat de la cotation officielle (ligne du jour à 0,02 %) | **9 / 9** | passe |
| C2 performance de la série à 0,5 point ou plus de celle du contrat, sur un horizon au moins | **9 / 9** (seuil 3) | passe |
| C3 le contrat couvre l'année de la série | **9 / 9**, 100 % des séances, 0 jour de retard | passe |
| C4 clôtures répétées du contrat, au plus celles de la série + 5 points | **9 / 9**, 0 à 1,61 % | passe |

Performances en %, série continue → contrat coté :

| symbole | contrat | rejoint le | 5 séances | 1 mois | depuis janvier |
|---|---|---|---|---|---|
| `GC=F` | `GCG27.CMX` | 30/11 | 3,95 → 3,13 | −3,99 → −4,76 | −12,62 → −16,17 |
| `SI=F` | `SIH27.CMX` | 04/12 | 6,85 → 5,54 | −6,99 → −8,43 | −34,63 → −37,42 |
| `CL=F` | `CLF27.NYM` | 23/11 | 0,08 → 0,08 | −13,47 → −12,26 | 45,06 → 45,83 |
| `BZ=F` | `BZG27.NYM` | 01/12 | **−3,99 → 0,87** | −11,55 → −9,22 | 50,83 → 51,71 |
| `NG=F` | `NGF27.NYM` | 27/11 | 2,66 → 2,66 | **23,80 → 5,66** | −0,94 → **−22,86** |
| `HG=F` | `HGH27.CMX` | 04/12 | 2,51 → 0,98 | −11,33 → −13,05 | **0,27 → −5,47** |
| `ZW=F` | `ZWH27.CBT` | 04/12 | **3,18 → −1,10** | −2,54 → −4,30 | 15,40 → 0,60 |
| `ZC=F` | `ZCH27.CBT` | 04/12 | **3,02 → −0,59** | 4,01 → 0,88 | **5,20 → −2,44** |
| `PL=F` | `PLF27.NYM` | 04/12 | 2,72 → 2,83 | −5,78 → −5,62 | −36,51 → −38,10 |

« Rejoint le » : première séance à partir de laquelle la série est le contrat
coté à 0,02 %. L'hypothèse de la file sur le cuivre et l'argent est confirmée :
changement le 04/12.

## Règle appliquée

- `instrumentType: FUTURE` : performances, plage d'un an et courbe se lisent sur
  le contrat nommé par `underlyingExchangeSymbol` ; `closes_basis:
  "listed_contract"`, contrat et échéance dans `futures_contract` ;
- contrat non nommé, illisible, vide, ou commençant plus de 7 jours après la
  série (C3) : ces champs sont `null`, courbe vide, `closes_basis:
  "futures_contract_unavailable"`. Jamais de repli sur la série continue ;
- cours et variation du jour inchangés (cotation officielle) ;
- cache `markets` `v7`. `portfolio/macro-context` passe par la même lecture mais
  n'en sert que le cours et la variation : pas de changement de version.

Vérifié par le vrai service, sans cache, vers 20:50 UTC : les neuf symboles
rendent les valeurs de la colonne de droite, en 1,39 s ; `^GSPC` et `EURUSD=X`
gardent leur base.

## Le prix et les limites

- deux requêtes Yahoo de plus par symbole (0,17 à 0,29 s), aussi pour
  `macro-context` qui n'en lit pas le résultat ;
- le sens change : « depuis janvier » est la performance du contrat coté
  aujourd'hui, pas celle du prix au comptant ni d'un placement qui aurait roulé
  ses contrats. Quand Yahoo passe au contrat suivant, toute la courbe change
  d'un coup, et `futures_contract` le dit ;
- un seul relevé, un dimanche : le jour même d'un changement d'échéance n'a pas
  été observé en séance ;
- `ticker_ohlcv("ZW=F")` sert toujours la série continue : non visé ;
- le repli TwelveData n'est pas visé.

## Vu au même relevé, non traité ici

- **La variation du jour est fausse ce dimanche** : `previousClose` vaut le cours
  du vendredi sur les neuf symboles, donc `markets_commodities` sert **0 %**
  partout, quand `regularMarketChangePercent`, dans les mêmes métadonnées, dit
  −2,05 % (`NG=F`) à +0,33 % (`GC=F`), en accord avec la ligne du 03/12 du
  contrat. Ligne D120.
- `WTI` sorti `null` vers 19:30 UTC répond à 20:33 : panne passagère, cause non
  cherchée.
