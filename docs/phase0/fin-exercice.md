# D73 — un bilan servi à une date qui n'est pas une clôture

Mesuré le 2026-11-28 vers 21:00 UTC depuis le poste, sur l'archive
`companyfacts.zip` de la SEC (hors dépôt), par `extract_fundamentals`
lui-même. Rejouable : `scripts/measure_fin_exercice.py` (écrit
`fin-exercice.json` à côté, sort en 3 si le contrôle `MPWR` 2025 n'est pas
retrouvé).

## La cause, lue dans les faits bruts de `MPWR`

Le 10-K déposé le **2026-02-27** porte quatre instants de 2025 sous le même
dépôt, pour chaque poste de bilan (bilans trimestriels retraités) :

| poste | 31/03 | 30/06 | 30/09 | **31/12** |
|---|---|---|---|---|
| `CommonStockSharesOutstanding` | 47 877 000 | 47 892 000 | 47 905 000 | **48 709 000** |
| `Assets` (M$) | 3 705 | 3 872 | 4 107 | **4 194** |

L'année d'un instant se lit sur `end` (le champ `fy` porte l'exercice du
dépôt), la déduplication garde le dépôt le plus récent, et **à dépôt égal le
premier rencontré gagnait** : le 31/03. Tout le bilan 2025 de `MPWR` était donc
celui du premier trimestre, et `relative_valuation._period_end` en tirait la
date de l'exercice, donc le cours du 31/03/2025 (579,98 $). La clôture déclarée
(`dei:CurrentFiscalYearEndDate`) n'est pas dans les companyfacts de `MPWR` ;
les faits de durée annuelle du même 10-K finissent, eux, au 2025-12-31.

## La règle

Écrite avant la lecture de l'archive : les clôtures d'un émetteur sont les
`end` de ses faits de DURÉE annuelle (350-400 j) déposés dans un rapport
annuel. Un instant n'est retenu que daté de l'une d'elles ; une année civile
sans clôture connue garde l'ancien choix (exercice transitoire, comparatif
ancien).

## Panel (portefeuille, watchlist, premier pair de chacun : 17 titres SEC)

| titre | points changés | ce qui change |
|---|---|---|
| `MPWR` | 13 | tout le bilan 2025 passe du 31/03 au 31/12 (actif 3 705 → 4 194 M$, trésorerie 637 → 1 099 M$, actions 47,88 → 48,71 M) |
| `OXY` | 1 | actions 2025 : 31/03 → 31/12 (942,0 → 986,0 M) |
| `RGLD` | 1 | actions 2025 : 2025-10-20 → 31/12 |
| `ADI` | 1 | emprunts courts 2014 au 2014-07-22 : retiré (aucun instant à la clôture) |
| les 13 autres | 0 | — |

Fixtures du dépôt (`tests/fixtures`) : `TM` 2019 prenait le bilan d'ouverture
du 2019-04-01 (20-F plus récent) pour la clôture du 2019-03-31, sur quinze
postes ; deux postes sans instant au 31/03 sortent de la série. `SAP` 2024 :
un emprunt court daté du 2024-09-30 retiré.

## Archive SEC

**15 912** émetteurs servent au moins un instant, **1 365 742** points
d'instant servis avant la règle. **44 843** sont datés hors d'une clôture
connue :

| cas | points | ce que fait la règle |
|---|---|---|
| année sans clôture connue | 34 290 | **rien** : ce sont surtout les clôtures VRAIES de l'exercice le plus ancien (solde d'ouverture du tableau des capitaux propres, sans flux annuel de cette année dans l'archive : `EOG` 2006, `MPWR` 2008, `TTAN` 2022…) |
| à 7 jours ou moins d'une clôture | 1 746 | écarté : bilans d'OUVERTURE au 1er janvier après une clôture au 31 décembre (changement de norme), `TM` 2019 |
| ailleurs, la clôture de la même année existe sous le même tag | 7 452 | remplacé par la clôture |
| ailleurs, aucune clôture sous ce tag | 1 355 | écarté : le tag suivant de la chaîne prend l'année, sinon elle sort de la série |

Les deux derniers cas touchent **2 919 émetteurs**, de 418 à 785 points par
année de 2015 à 2025 (445 en 2025) — ce n'est pas un défaut ancien. Les
concepts les plus touchés : actions à la clôture (1 233), capitaux propres
(1 082), trésorerie (935), actif (689).

Le panel retrouve exactement les seize points changés du tableau plus haut
(et ses 22 « année sans clôture connue », intacts).

## Coût

`fiscal_year_ends` relit tous les faits : 9,5 ms sur `AAPL` pour 28,3 ms
d'extraction, soit environ +1 min sur un passage de 7 000 émetteurs. Payé une
fois par émetteur et par TTL de 7 jours sur la route.

## Ce que ça ne mesure pas, et ce qui reste

- Une année sans clôture connue garde l'ancien choix : un instant trimestriel
  y passerait encore. Non compté séparément des vraies clôtures anciennes.
- Les tables `financial_metrics` et la découverte, construites depuis cette
  extraction, ne changent qu'à leur prochain passage.
- Une durée de 350-400 j qui ne serait pas un exercice (pro forma) ajouterait
  une fausse clôture : au pire l'ancien choix, jamais une valeur inventée.
