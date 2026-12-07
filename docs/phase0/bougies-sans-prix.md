# D127 — La bougie de la semaine en cours, sans prix ou absente

Mesuré le **lundi 2026-12-07**, depuis le pilote local, en deux passages : 06:18 UTC
(Tokyo ouverte, 112 titres) et 06:52 UTC (Tokyo fermée, 142 titres). Rejouable :

    python -m scripts.measure_bougies_sans_prix --fetch 1   # relit Yahoo, fige le passage
    python -m scripts.measure_bougies_sans_prix             # relit les deux gels

Gels : `bougies-sans-prix-1.json` et `-2.json`. Critères dans l'en-tête du script,
poussés avant chaque passage ; `6525.T`, lu avant de les écrire, n'y compte pas.

## La cause

Le lundi, Yahoo envoie **deux lignes hebdomadaires au même horodatage** : la première
sans `Close` ni `Adj Close`, la seconde complète. `yfinance` ne les fusionne pas
(horodatages égaux) et garde la première. Ensuite :

- volume non nul : l'ajustement multiplie par un facteur absent, les **quatre prix**
  disparaissent (`6525.T`) ;
- volume nul (indices) : la ligne passe pour vide et **la bougie entière est retirée**
  (`^N225`, `^HSI`, `^AXJO`), sans rien dire.

Au second passage, les **55 titres et indices sur 55** qui avaient une séance ce lundi
sont touchés : 44 sans prix, 11 sans bougie. Ouverte ou fermée, la place n'y change rien.
Devises, contrats à terme et cryptomonnaies (19 lus) ne sont pas touchés.

## Ce qui est mesuré, titres et indices

| critère | résultat | verdict |
|---|---|---|
| N1 titres touchés, fuseaux | **43**, 5 fuseaux | répandu |
| N2 la ligne écartée par yfinance est complète | **83 / 83** | passe (95 %) |
| N3 séances = bougie close, à 0,01 % : ouverture, haut, bas, clôture | 5 767, 5 764, 5 767, **5 758** sur 5 767 | passe (99 %) |
| N3 avec dividende dans le seau | **276 / 276** sur les quatre | passe |
| N4 reprise = ligne écartée | **83 / 83** | passe (95 %) |
| N5 reprise cohérente | **83 / 83** | passe |
| N6, N7 bougies disparues : cause, reprise | **8 / 8**, **8 / 8** | passe |

Les deux passages relisent les mêmes bougies closes : N3 compte donc la plupart d'entre
elles deux fois.

**Devises** (`=X`) : N3 échoue sur les quatre prix (clôture 35 sur 240). **Contrats à
terme** (`=F`) : N3 échoue sur la clôture (205 sur 216). Aucun cas fautif dans ces
familles. **Cryptomonnaies** : N3 passe, 90 sur 90, sans cas fautif.

## Règle appliquée

- prix absent ou à 0 dans une bougie `1wk` ou `1mo` : repris des séances cotées du seau, au
  facteur de la dernière séance (D124), nommé `daily_sessions` ;
- bougie en cours retirée : rendue, ses quatre prix nommés de la même façon ;
- division dans le seau, séance sans prix ou illisible, `=X`, `=F` : `null`, `unavailable` ;
- aucune requête de plus : le quotidien était déjà lu (D123).

La règle de D121 (prix à 0) est fondue dans celle-ci. Elle refusait l'ouverture, la
clôture et les seaux à dividende faute de mesure ; N3 les mesure. En retour, un prix à 0
sur un contrat à terme sort désormais `null` au lieu d'être repris.

## Trouvé en vérifiant par le vrai service

En `max`, Yahoo peut ancrer ses semaines ailleurs que le lundi : le **dimanche** sur
`^GSPC`, le **mercredi** sur `^DJI` (le lundi sur `^IXIC`, `^FTSE`, `AAPL`, et sur les
cinq en `1y`, `10y`, `20y`). La première écriture ajoutait à `^GSPC` une bougie en double, et
la règle de D123 y « corrigeait » deux semaines (1932-07-10, 1942-03-01) avec les
séances de la semaine d'à côté. Une bougie n'est plus rapprochée que des séances du seau
qui commence à SA date ; après correction, aucune bougie marquée sur ces deux séries.

## Limites

- un seul lundi, aucune ouverture d'Europe ni de New York, aucun premier jour de mois : la
  règle y est la même, le défaut n'y a pas été vu ;
- en `max` ancré hors lundi, un prix absent sort `null` nommé, une bougie retirée le
  reste ;
- `Adj Close` reste absent de la bougie reprise en prix cotés ; aucun appelant du dépôt
  ne demande cette série en `1wk` ou `1mo` ;
- une série déjà en cache garde son trou jusqu'à la rotation de sa clé (un jour au plus).
