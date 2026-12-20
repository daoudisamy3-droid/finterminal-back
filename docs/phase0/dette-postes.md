# Phase 0 — D224 : quel poste est la dette à long terme, et quand la part courante est comptée deux fois

Rejouable, archive SEC hors réseau, Yahoo pour le seul témoin :

    python -m scripts.extract_dette_postes --archive mesures/companyfacts.zip
    python -m scripts.measure_dette_postes

Résultats figés : `docs/phase0/dette-postes.json`.

## Le défaut

La chaîne `long_term_debt` (`app/services/xbrl_facts.py`) lit, dans l'ordre,
`LongTermDebtNoncurrent` (NC), `LongTermDebt` (T),
`LongTermDebtAndCapitalLeaseObligations` (CL), `LongTermBorrowings`. T est, selon
le déposant, le total part courante comprise, la part non courante, ou une ligne
résiduelle de l'annexe. Domino's : dette nette servie à −0,1 fois l'EBITDA pour
4,5 déposé ; Boeing : +15 % de dette brute.

## Lu AVANT ce protocole, sur les CIK PAIRS seulement

2 220 déposants à exercice 2024 ou suivant, 1 802 à bilan classé.

- **T et CL publiés, NC absent (58 déposants)** : CL est la part non courante
  (Home Depot 46 341 + 4 967 pour un T de 49 397, AbbVie, Enbridge, MercadoLibre
  4 570 + 4 623 = 9 193) ; T est une ligne résiduelle chez Marriott (23 M$ contre
  14 995), Plains GP (1 099 contre 10 696) et Phreesia (3 contre 92).
- **NC et CL publiés, différents (17)** : Yahoo suit NC chez 8, CL chez 3
  (Delta, Amphastar, Kyndryl). NC reste en tête.
- **T seul avec une part courante (34)** : **aucune règle ne tient.** T est le
  total chez Corpay (10 002 = 6 656 + 3 346), Diodes, Seneca, Fatpipe ; il est la
  part non courante chez Xerox, CarMax, Pennant, Quest, Myomo. Retrancher la part
  courante de T, ce que proposait l'audit, réparerait les uns en cassant les
  autres. **Non codé ici**, ouvert en D224-2.
- **Coût de la dette** (723 calculés) : médiane 6,1 %, 95e centile 31 %. Au-dessus
  de 50 %, 24 cas : la dette a été convertie ou remboursée (Rocket Lab), les
  intérêts portent sur autre chose (Elbit 144 %), ou la dette lue est partielle
  (CPI Aerostructures 5 920 %). Aucun n'est un taux d'emprunt.

## La règle candidate

1. CL passe devant T ; NC reste en tête.
2. Un coût de la dette calculé au-dessus de **50 %** est refusé, avec sa raison ;
   le quotient écarté reste lisible.

## Le protocole, fixé AVANT la lecture des CIK IMPAIRS

**Population** : CIK impairs du relevé, dernier exercice ≥ 2024. Les titres nommés
par l'audit (BA, URI, CCI, TMO, GE, HD, LOW, T, UNP, OXY, DPZ, MAR, MU, VLO) sont
hors critère, relevés à part. **Témoin** : bilan annuel de Yahoo à la même clôture
(`Long Term Debt`, `Current Debt`) ; jamais une source.

- **K1 — CL est la part non courante.** NC absent, T et CL publiés, écart de plus
  de 1 % : CL est plus proche que T du `Long Term Debt` de Yahoo chez **au moins
  90 %**, sur au moins 15 jugés.
- **K2 — la dette totale ne se dégrade pas.** Même population, long terme + part
  courante résolue contre long terme + court terme de Yahoo : la nouvelle erreur
  dépasse l'ancienne de plus de 5 points chez **au plus 5 %** des jugés.
- **K3 — NC reste en tête.** NC et CL publiés, écart de plus de 1 % : NC est au
  moins aussi souvent que CL le plus proche de Yahoo.
- **K4 — le plafond coûte peu.** Au plus **5 %** des coûts de la dette calculés
  (bilan classé) dépassent 50 %.

K1, K2 et K3 passent → l'ordre est changé. K4 passe → le plafond est posé.
Donnés sans seuil : le nombre de déposants dont la dette servie change et de
combien, les titres de l'audit, les T seuls avec une part courante.

## Premier verdict, CIK impairs : la règle simple est REFUSÉE

Lu le 2026-12-20, 1,4 minute de lecture Yahoo comprise, après le protocole.

| critère | mesuré | verdict |
|---|---|---|
| K1 | CL plus proche chez 24 sur 29, **82,8 %** pour 90 % requis | **tombe** |
| K2 | 4 totaux dégradés sur 29 (`CRD-A`, `AQST`, `VST`, `SEAT`) | **tombe** |
| K3 | NC 13, CL 3 | passe |
| K4 | 23 coûts de la dette sur 781 au-dessus de 50 %, **2,9 %** | passe |

Les ratés se lisent un par un. CL inclut des locations chez American Airlines,
CVR et Weatherford (+2 à 3 %). `SEAT` : CL n'est qu'une ligne de 16,5 M$ pour un T
de 383,4. Et surtout `CRD-A`, `VST`, `AQST` : la part courante n'est pas résolue
(deux composantes sans total, ou rien), donc passer de T à CL **retire** de la
dette que T contenait.

## La seconde règle, et ses critères, écrits AVANT de lire le témoin des pairs

Une propriété les départage sans témoin extérieur : T (total, non courant ou
reste) ne dépasse jamais le total. CL est donc la bonne lecture quand, ajoutée à
la part courante, elle **couvre** T.

**Règle** : NC absent, T et CL publiés à la même clôture ; CL remplace T si
`CL + part courante résolue (0 si elle ne l'est pas) ≥ 95 % de T`. Sinon T reste.

**Panel** : CIK pairs, mêmes exclusions. Leurs montants déposés ont été vus à
l'exploration, **leur témoin Yahoo jamais** sur ce groupe ; la règle vient des impairs.

- **K1 bis** — là où CL remplace T et où l'écart passe 1 % : CL plus proche que T
  du `Long Term Debt` de Yahoo chez **au moins 90 %**, sur au moins 15 jugés.
- **K2 bis** — sur tout le groupe T et CL : dette totale dégradée de plus de
  5 points chez **au plus 5 %** des jugés.

Les deux passent → la règle est codée. Sinon `BLOQUÉ`, rien dans `app/` que le plafond.
