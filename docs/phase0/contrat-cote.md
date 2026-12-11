# D148 — le contrat nommé par la source n'est pas toujours celui qu'elle cote

Rejouable : `python -m scripts.measure_contrat_cote` (gel
`docs/phase0/contrat-cote.json`, lu le **2026-12-11 à 11:49 UTC**). Les critères
sont en tête du script ; ils ont été écrits après avoir vu les neuf matières au
MCP (panel P1) et avant de lire P2.

## Le symptôme

Au MCP `markets_commodities`, vers 11:47 UTC, sur le Brent :

| | cours | veille |
| --- | ---: | ---: |
| `BZ=F` (cours et variation servis) | 83,48 | 88,17 |
| `BZG27.NYM` (contrat nommé, ses clôtures servies) | 85,09 | 90,18 |
| `BZH27.NYM` | 83,48 | 88,17 |

La courbe prenait les clôtures de l'échéance de février et, en dernier point, le
cours de celle de mars : **cinq séances à −8,89 %** servies, quand l'échéance de
février en faisait environ −7,1 %.

## La mesure

30 symboles lus (9 de P1, 21 de P2 ; `CT=F` illisible, nommé dans le gel).

- Le contrat nommé diffère par sa veille sur **7** : `BZ=F` (P1), `RB=F`,
  `KC=F`, `CC=F`, `LE=F`, `HE=F`, `GF=F` (P2).
- **C1 passe** : les 7 ont aussi un autre cours que leur contrat nommé.
- **C2 passe** : aucun des 23 autres n'a un cours différent de plus de 0,1 %.
- **C3 échoue** : une échéance suivante unique n'est trouvée que sur 5 des 7
  (`LE=F` et `HE=F` : aucune des six).

Verdict : la règle écarte le contrat, **elle ne le remplace pas**.

## Ce qui est codé, et l'écart avec la règle mesurée

Le contrat est gardé si sa cotation s'accorde à celle du symbole `=F` sur la
**veille ou le cours**, à 0,02 %. La règle écrite d'avance ne regardait que la
veille ; le « ou le cours » a été ajouté **après** la lecture, pour le week-end
où une veille fondue avec le cours (D120) peut n'exister que d'un côté. Sur le
gel les deux règles donnent les mêmes 7 écartés.

Vraie chaîne relue depuis le poste le 2026-12-11 vers 11:55 UTC, sans cache :
Brent `futures_contract_unavailable`, les huit autres matières
`listed_contract`.

## Non couvert

- Le Brent n'a ni courbe, ni performance, ni plage d'un an tant que la source
  nomme le mauvais contrat. Durée non mesurée.
- Le week-end n'est pas mesuré.
- `ticker_ohlcv("BZ=F")` sert toujours la série continue de la source.
