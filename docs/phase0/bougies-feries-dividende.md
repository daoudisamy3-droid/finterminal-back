# D124 — La même ouverture fictive quand le seau porte un dividende

Mesuré le **dimanche 2026-12-06 vers 23:30 UTC**, depuis le pilote local.
Suite de [D123](bougies-feries.md), qui laissait ces seaux de côté. Rejouable :

    python -m scripts.measure_bougies_feries_dividende --fetch E   # relit Yahoo, fige
    python -m scripts.measure_bougies_feries_dividende --fetch D
    python -m scripts.measure_bougies_feries_dividende             # relit les deux gels

| panel | ce qu'il est | rôle |
|---|---|---|
| E | les 37 titres des gels de D123 qui ont un tel seau, un an | a fait naître la règle, ne juge rien |
| D | 88 titres neufs, 22 régions, cinq ans | juge, non lu quand les critères ont été poussés (`787e4894`) |

## Pourquoi D123 ne pouvait pas juger

En série ajustée, la veille d'un détachement porte un facteur que la bougie n'a pas :
les deux prix ne sont jamais égaux, même quand la bougie ouvre à la veille. En prix
**cotés** (`auto_adjust=False`), l'égalité revient.

## Ce qui est mesuré, seaux à dividende sans division

| critère | E | D |
|---|---|---|
| K1 bougies fausses à férié initial (20, sur 10 titres) | 19 sur 13 titres | **90 sur 42 titres** |
| K2 ouvertes à la clôture cotée de la veille (95 %) | 19 / 19 | 90 / 90 |
| K3 sans férié initial, redonnées par leurs séances (99 %) | 170 / 170 | 1 293 / 1 293 |
| K4 facteur de la bougie = celui de sa dernière séance (99 %) | 217 / 217 | 1 452 / 1 452 |
| K5 à volume égal, l'extrême qui s'écarte vaut l'ouverture fictive (100 %) | 19 / 19 | 89 / 89 |
| K6 bougies rendues incohérentes par la réparation (0) | 0 | 0 |

159 seaux de D commencent par un férié ; les 69 autres sont justes. Le plus haut ou
le plus bas est faux, en plus de l'ouverture, sur 17 bougies, jusqu'à **7,96 %**
(`MSF.DE`, mai 2025 : plus bas 344,50 servi, 374,30 en séance). Un cas a un volume
différent de ses séances (`TCS.NS`, mai 2024) : `null`.

## Règle appliquée

Celle de D123, sans changement, mais jugée en prix cotés. Les séances sont lues en
`auto_adjust=False` ; ce qui en est repris est multiplié par `Adj Close / Close` de la
**dernière séance du seau**. C'est le même appel qu'avant, pas un de plus. Une
dernière séance sans clôture ajustée : rien n'est jugé. La correction des prix à 0
(D121) lit les mêmes séances et prend le même facteur.

Vérifié par le vrai service, sans cache, en série ajustée :

| série | corrigées | dont à dividende | exemple |
|---|---|---|---|
| `AIXA.DE` `1mo` tout | 36 / 350 | 7 | mai 2026 : ouverture 46,98 → **48,00** ; mai 2025 : plus bas 11,78 → **11,89** |
| `AAPL34.SA` `1mo` un an | 3 / 12 | 2 | mai 2026 : plus bas 66,64 → 68,03 |
| `MC.PA` `1wk` dix ans | 17 / 522 | 3 | D123 en corrigeait 14 |
| `7203.T` `1wk` tout | 103 / 1 440 | 3 | 23/09/2019 : ouverture 1 204,54 → 1 210,56 |
| `BHP.AX` `1wk` tout | 75 / 2 029 | 0 | comme D123 |
| `RIO`, `EOG`, `RS`, `KO`, `^KS11`, `EURUSD=X` | 0 | 0 | |

## Limites

- **un seau à division reste servi tel quel** : 55 dans D, aucun ne commence par un
  férié, rien n'a donc pu être jugé ;
- un prix à 0 dans un seau à dividende sort toujours `null` : K3 et K4 disent que les
  séances le redonneraient, mais aucun cas n'a été vu ;
- neuf titres (bourse de Bombay, certificats canadiens) sont illisibles par yfinance et
  ont cédé leur place au suivant, nommés dans `skipped` ;
- les cotations en sous-unité (Londres, Johannesburg, Tel-Aviv) ne passent pas par ici
  en série ajustée : leurs bougies sont agrégées du quotidien ;
- les autres limites de D123 demeurent.
