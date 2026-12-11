# Phase 0 de D147 — la séance de la veille sans cours

Le matin, la série quotidienne d'un titre européen porte la ligne de la veille
avec un volume et sans prix. La compléter par la cotation suppose que celle-ci
dise la même chose que la ligne écrite ensuite. C'est ce que cette Phase 0
mesure.

**État au 2026-12-11 : sonde et critères écrits, un tour de lecture gelé, aucune
référence encore. Aucun verdict.**

## Mesurer

Les critères, fixés avant la lecture du panel, sont dans l'en-tête de
`scripts/measure_veille_sans_cours.py`, qui les applique. La référence est une
lecture ultérieure où la ligne du 10/12 porte ses quatre prix :

    .venv/Scripts/python -m scripts.measure_veille_sans_cours collecte
    .venv/Scripts/python -m scripts.measure_veille_sans_cours

La série ne garde que les quatre dernières lignes : relire au plus tard le
mardi 15/12.

## Lu

Un tour le 2026-12-11 vers 06:15 UTC, 68 titres, 0 erreur. 32 portent la ligne
du 10/12 trouée, dont 28 hors des titres déjà lus au MCP :

| place | troués | place | troués |
|---|---|---|---|
| PAR | 5 | MCE | 3 |
| LSE | 6 | EBS | 1 |
| AMS | 5 | STO | 5 |
| MIL | 5 | GER | 2 (sur 2 lus) |

Aucun à Tokyo, Hong Kong, Sydney ni New York.

Limite du panel : à Francfort, la règle n'a tiré qu'un titre (`SAP.DE`), les
soixante premières capitalisations du screener étant surtout des cotations de
sociétés étrangères.
