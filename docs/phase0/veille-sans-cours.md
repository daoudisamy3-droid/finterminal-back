# Phase 0 de D147 — la séance de la veille sans cours

Le matin, la série quotidienne d'un titre européen porte la ligne de la veille
avec un volume et sans prix. La compléter par la cotation suppose que celle-ci
dise la même chose que la ligne écrite ensuite. C'est ce que cette Phase 0
mesure.

**Verdict, le 2026-12-11 à 08:55 UTC : C0, C1 et C2 tenus.** La séance close
trouée se complète par la cotation qui clôt cette séance, les quatre prix
compris, et se nomme. Onze tours gelés de 06:08 à 08:54 UTC, 748 lectures,
0 erreur.

| critère | seuil | lu | verdict |
|---|---|---|---|
| C0 couverture | 15 cas, 3 places | 28 cas, 8 places | tenu |
| C1 clôture | 100 % | 23 / 23 | tenu |
| C2 ouverture, plus haut, plus bas | 100 % chacun | 23 / 23, 23 / 23, 23 / 23 | tenu |

Les 5 cas sans comparaison sont à Stockholm (`ATCO-A`, `ATCO-B`, `INVE-A`,
`INVE-B`, `VOLV-A`) : la cotation est horodatée quelques secondes **avant** la
cloche publiée, la règle de D91 ne la tient donc pas pour la clôture. Lu pour
information sur trois d'entre eux, ses quatre prix égalent la référence ; la règle
n'est pas élargie sur cette lecture.

## La journée d'une ligne trouée

| UTC | état de la ligne du 10/12 sur les 32 titres |
|---|---|
| 06:08 à 07:54 | présente, un prix au moins absent |
| 08:08 à 08:24 (après l'ouverture de 08:00) | **absente de la série** |
| 08:39 et 08:54 | complète, sauf `ISDW.L`, encore absente à 08:54 |

La ligne absente n'est pas couverte par les critères : à 08:24 la cotation
d'`AIXA.DE` porte déjà la séance du 11 et ne peut plus rien dire du 10.

## Ce que D147-1 doit faire

- compléter la ligne trouée de la dernière séance close avec la cotation qui la
  clôt (règle de D91), et nommer dans la réponse ce qui a été complété ;
- laisser `null`, nommé avec sa raison, quand la cotation ne clôt pas la séance ;
- traiter le chemin partagé (`YFinanceService.get_history`) : une quinzaine
  d'appelants, deux séries (ajustée et cotée), lignes en sous-unité
  reconstruites, et le cache qui garderait la ligne trouée ;
- ne rien inventer pour la fenêtre où la ligne est absente.

## Ce que D147-1 a fait, et ce qu'il a mesuré de plus

`app/services/closing_quote.py`, appelé par `YFinanceService.get_history` en
quotidien. Trois lectures du gel faites après les critères, sans les élargir,
pour écrire les gardes et vérifier le résultat :

| lecture | résultat |
|---|---|
| volume de la cotation = volume de la ligne trouée | 158 lectures sur 158 |
| ouverture, plus haut, plus bas de la cotation = ceux de la ligne cotée du même instant | 182 sur 182, chacun |
| la règle de l'application rejouée sur tout le gel, `deja_lu` compris | 26 cas complétés, clôture juste 26 sur 26 |

Le seul écart du rejeu est `MC.PA` : plus bas 386,75 servi, 386,50 écrit
ensuite. La ligne cotée de la source portait 386,75 au même instant : c'est
une révision de la source, que sa propre série subit aussi. Le volume devient
une garde (une autre séance, ou une division que la série porte avant la
cotation, le ferait différer). Rejouer : `tests/test_closing_quote.py`.

## Mesurer

Les critères, fixés avant la lecture du panel, sont dans l'en-tête de
`scripts/measure_veille_sans_cours.py`, qui les applique. La référence est une
lecture ultérieure où la ligne du 10/12 porte ses quatre prix :

    .venv/Scripts/python -m scripts.measure_veille_sans_cours collecte
    .venv/Scripts/python -m scripts.measure_veille_sans_cours

La série ne garde que les quatre dernières lignes : relire au plus tard le
mardi 15/12.

## Premier tour

Un tour le 2026-12-11 à 06:08 UTC, 68 titres, 0 erreur. 32 portent la ligne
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
