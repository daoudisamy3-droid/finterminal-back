# D123 — Une semaine qui commence par un férié ouvre au cours de la veille

Mesuré le **dimanche 2026-12-06 vers 23:05 UTC**, depuis le pilote local.
Rejouable :

    python -m scripts.measure_bougies_feries --fetch B   # relit Yahoo, fige le panel
    python -m scripts.measure_bougies_feries --fetch C
    python -m scripts.measure_bougies_feries             # relit les trois gels

| panel | ce qu'il est | rôle |
|---|---|---|
| A | gel de D121-0 (portefeuille, liste suivie, indices) | a fait naître la règle, ne juge rien |
| B | 44 titres, les plus grosses capitalisations de onze régions | juge la première règle |
| C | 44 autres titres, onze régions | juge la seconde règle, non lu quand elle a été écrite |

Critères dans l'en-tête du script, poussés avant chaque lecture (`b4738b69` pour
B, `1ad3f6ef` pour C).

## Ce qui est mesuré

Un « cas » : le premier jour ouvré du seau n'a pas de séance, la bougie ouvre à la
dernière clôture d'avant (à 0,001 %), et s'écarte de ses séances de plus de 0,01 %.

| critère | B | C |
|---|---|---|
| C1 titres touchés (au moins 3) | **29** / 44 | **39** / 44 |
| C2 bougies fausses à férié initial qui ouvrent à la veille (95 %) | 56 / 56 | 91 / 91 |
| C3 volume de la bougie = somme des séances (95 %) | 54 / 56 | 87 / 91 |
| C4 bougies sans férié initial redonnées par leurs séances (99 %) | 1 907 / 1 913 | 2 349 / 2 360 |
| C5 l'extrême qui s'écarte vaut l'ouverture fictive (100 %) | **55 / 56, échoue** | — |
| C5 bis même chose, à volume égal (100 %, 20 cas au moins) | — | **87 / 87** |

Le plus haut ou le plus bas est faux, en plus de l'ouverture, sur 17 cas de B et
27 de C, jusqu'à **7,14 %** (`NVDA80.BK`, semaine du 13/04). Aucun cas sur les
quatre titres américains de B.

## La cause, et pourquoi la première règle est tombée

La bougie se comporte comme si le férié était une ligne plate au cours de la
veille : l'ouverture est toujours cette clôture, et elle ne devient un extrême que
si la première séance s'en est écartée. Un férié en milieu de semaine ne change
rien, la veille étant déjà dans la bougie.

Le cas qui fait tomber C5 est `RELIANCE.NS`, semaine du 26/01 : la bourse indienne
a ouvert le **dimanche 01/02**, la bougie compte cette séance et la série
quotidienne ne l'a pas. La bougie a donc raison sur ses extrêmes. Son volume le
dit : 14 % de plus que ses séances. `^STOXX50E`, laissé inexpliqué par D121-0, a la
même forme : volume supérieur de 13 % à 104 % aux séances sur ses quatre bougies.

## Règle appliquée

Sur un cas, en `1wk` et en `1mo` :

- champs fictifs : `Open`, et l'extrême qui sort des séances **en valant** cette
  ouverture ; tout autre extrême reste servi ;
- volume égal à la somme des séances (0,1 %) : repris des séances,
  `corrected_fields: {"Open": "daily_sessions", …}` ;
- volume différent : `null`, `"unavailable"`.

Les séances sont lues **à chaque** requête `1wk` / `1mo` non servie par le cache,
depuis un mois avant la première bougie. D121 ne les lisait que sur un zéro. Un
déclencheur plus étroit (la bougie ouvre à la clôture de la précédente) a été écrit
puis retiré : il partait sur 64 séries sur 88 du panel C, et il ne voyait pas la
première bougie, dont janvier 2026 de `6525.T`. Prix : 0,1 à 0,5 s de plus sur un à
dix ans, 1,3 s au plus sur toute la profondeur.

Vérifié par le vrai service, sans cache :

| série | corrigées | exemple |
|---|---|---|
| `6525.T` `1wk` un an | 2 / 53 | 04/05 : plus bas 6 477,31 → **6 727,44**, ouverture → 6 975,57 |
| `6525.T` `1mo` un an | 1 / 12 | janvier : plus bas 5 456,46 → **5 711,66** |
| `AIXA.DE` `1wk` un an | 1 / 53 | 06/04 : ouverture 33,18 → 32,90 |
| `BHP.AX` `1wk` tout | 75 / 2 028 | 06/04 : plus bas 50,14 → 51,22 |
| `MC.PA` `1wk` dix ans | 14 / 522 | 06/04 : ouverture 457,05 → 460,88 |
| `^STOXX50E` `1wk` tout | 7 / 1 028 | dont 2 à `null` |
| `KO`, `GE`, `^GSPC`, `RIO`, `EURUSD=X`, `CL=F`, `^N225`, `BTC-USD` | 0 | |

Rejouée sur les trois gels, la fonction corrige chaque cas de la sonde ; ce qu'elle
corrige en plus est la première bougie mensuelle, que la sonde écartait.

## Limites

- **un seau à dividende ou division n'est pas jugé** : la bougie et la veille n'y
  portent pas le même facteur. 22 bougies à férié initial dans B, 25 dans C ; sur
  huit d'entre elles l'ouverture est aussi un extrême, la signature du défaut.
  **Levé pour le dividende par D124** (`bougies-feries-dividende.md`) ; la division
  reste non jugée ;
- une semaine **sans aucune séance** (Nouvel An lunaire, sept bougies dans B) reste
  servie plate au cours de la veille, volume 0 ;
- sur un titre ou un indice sans volume, l'égalité des volumes ne prouve rien ;
- sur la bougie **en cours**, Yahoo sert parfois un volume qui dépasse déjà ses
  séances (`NVDA80.BK`, semaine du 30/11 : 52,2 M contre 39,5 M). Une semaine en
  cours qui commence par un férié peut donc ouvrir à `null`, jusqu'à ce que les deux
  volumes s'accordent ;
- séances illisibles : l'ouverture reste servie telle quelle, sans marque ;
- une série déjà en cache garde ses bougies jusqu'à la rotation de sa clé (un jour
  au plus).
