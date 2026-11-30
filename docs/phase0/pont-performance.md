# Lot 18-0 — le pont de performance : du rendement des cours au TWR servi

Mesuré le 2026-11-30 entre 02:20 et 02:45 UTC, depuis le pilote local.
Rejouer : `python -m scripts.measure_pont_performance` (relit le gel) ;
`python -m scripts.measure_pont_performance --freeze` (refige depuis yfinance et
la BCE, sur le poste). Résultats complets : `pont-performance.json`.

## 1. Le gel est la chaîne servie

`pont-performance-served.json` recopie du MCP (lu à 02:20 UTC) les 23 ordres et
dividendes de `portfolio_transactions` — versements et retraits omis, ils
n'entrent pas dans le TWR — et le TWR de `portfolio_performance` : **31,0074 %**
sur 193 séances (2026-03-03 → 2026-11-27, `as_of` 2026-11-29). La sonde refait
la courbe et la chaîne par les fonctions servies (`build_history`,
`typed_portfolio_cash_flows`, `flows_on_calendar`, `twr_chain`) et **refuse
d'écrire** si elle ne redonne pas ce TWR à 1e-3 point près (code 2).

Redonné : **écart 0,00e+00 point**, 193 séances. La courbe refaite ligne par
ligne par la sonde redonne celle de `build_history` à 5,7e-14 € près.

## 2. Le pont, marche par marche (change yfinance, celui du TWR servi)

| marche | état | TWR cumulé | marche |
|---|---|---|---|
| A | cours seuls, devise locale, brut de frais | 35,01 % | **35,01 pp** |
| B | + dividendes | 36,26 % | **+1,26 pp** |
| C | + change | 43,26 % | **+7,00 pp** |
| D | − frais observés = **TWR servi** | 31,01 % | **−12,25 pp** |

- **Frais** : 13,99 € sur **14 ordres sur 19** (`transactions.fees`, convertis au
  taux de la transaction) — jamais le barème. Sur un portefeuille de 70 à 360 €
  d'encours, ~1 € par ordre coûte **12 points** de TWR : c'est la plus grosse
  marche du pont, devant le change.
- **Dividendes** : 1,03 € encaissés (RIO, AIXA, VOXR, EOG), comptés à leur date
  de paiement saisie comme dans le TWR servi.
- **Change** : la séance `t` valorisée aux cours de `t` mais au change de la
  séance précédente donne le rendement « en devise locale » ; l'écart avec la
  valorisation au change de `t` est l'effet de change du jour.

### Le change, ligne par ligne (marche C, liée par Carino)

| ligne | pp |
|---|---|
| TTAN | +1,98 |
| TMDX | +1,71 |
| EOG | +1,67 |
| NVO | +1,15 |
| RIO | +0,31 |
| VOXR | +0,27 |
| CRWD | −0,09 |
| AIXA, AIXA.DE | 0,00 (lignes en euros : 0 mesuré, pas absent) |
| **somme** | **+7,00 = la marche C** |

La contribution du jour est `(valeur au change du jour − valeur au change de la
veille) / capital exposé du jour`, puis liée par Carino sur les deux chaînes
avec et sans change. La somme des lignes redonne la marche C à 1e-9 près.

## 3. L'ordre des marches change leur taille — de 0,7 point

Un pont composé n'est pas additif : chaque effet dépend de l'état des deux
autres. Chaque effet mesuré dans les quatre états des deux autres facteurs :

| effet | plus petit | plus grand | étendue |
|---|---|---|---|
| frais | −11,55 pp (devise locale, sans dividendes) | −12,25 pp (EUR, dividendes) | **0,70** |
| change | +6,34 pp (net, sans dividendes) | +7,00 pp (brut, dividendes) | **0,65** |
| dividendes | +1,15 pp (local, net) | +1,32 pp (EUR, brut) | 0,17 |

Deuxième lecture, sans ordre entre les jours : les mêmes marches prises CHAQUE
JOUR (elles s'additionnent exactement au rendement du jour) puis liées par
Carino sur le TWR net. Somme exacte (31,0074), 193 jours sur 193 :

| marche | composé (§ 2) | Carino quotidien |
|---|---|---|
| cours | 35,01 | 34,53 |
| dividendes | +1,26 | +1,06 |
| change | +7,00 | +5,71 |
| frais | −12,25 | −10,29 |

Les deux somment au même TWR et ne disent pas la même chose : le composé répond
« que vaudrait le TWR sans cette marche, les précédentes posées », Carino « quelle
part du rendement composé revient à cette marche ». **L'écart entre les deux
(jusqu'à 2 points sur les frais) est de la composition, pas une erreur.**

## 4. Au fixing BCE au lieu du change yfinance : −0,34 point

Le lot demande le change « au fixing BCE ». Le TWR servi convertit au change
yfinance de FIN de journée (`docs/phase0/change-historique.md` : la barre
suivante, 0,046 % d'écart médian à la clôture de New York). Le fixing BCE est
publié à 14 h 15 à Francfort, **avant** la clôture américaine.

| | yfinance (servi) | fixing BCE | écart |
|---|---|---|---|
| TWR net | 31,0074 % | 30,6707 % | **−0,337 pp** |
| marche change | +6,997 pp | +6,659 pp | **−0,338 pp** |
| marches cours, dividendes, frais | — | — | < 0,03 pp chacune |

Sur 201 jours communs, les deux taux s'écartent de **0,15 % en médiane, 1,15 %
au pire** (2026-04-07 ; puis 06-05 à 0,99 %, 07-29 à 0,77 %). Trois jours de la
fenêtre n'ont pas de fixing (fériés TARGET) : reportés, comme partout.

Par ligne, l'ordre change peu (EOG +1,90 au lieu de +1,67, NVO +0,89 au lieu de
+1,15) : le fixing déplace l'effet d'un jour sur l'autre, il n'en change pas le
signe.

## 5. Ce que la mesure tranche pour 18-1

1. **Le pont se ferme sur le TWR servi** : marches calculées au change yfinance
   de fin de journée, celui de la chaîne servie. Un pont au fixing BCE tomberait
   0,34 point à côté du TWR affiché juste au-dessus, sans que rien ne le dise.
2. **Le change au fixing BCE est servi À CÔTÉ, ligne par ligne**, comme le lot le
   demande, avec son écart au change de la chaîne (−0,34 pp ici). Le fixing est
   le taux de référence officiel ; il n'est pas l'instant des clôtures
   américaines. Les deux lectures se servent nommées, aucune ne remplace l'autre.
3. **Ordre servi et nommé : cours → dividendes → change → frais**, chaque marche
   étant la différence de deux TWR réels (chacun lisible seul : « brut de frais :
   43,26 % »). L'étendue de chaque effet selon l'ordre est servie avec lui :
   sans elle, « les frais coûtent 12,25 points » se lit comme un fait alors que
   c'est 11,55 à 12,25 selon l'ordre.
4. **Carino quotidien non servi au lot 18** : c'est l'outil du lot 19
   (contribution par ligne contre ISDW). Il sert ici seulement à lier le change
   ligne par ligne à l'intérieur de la marche C.
5. **Les frais sont ceux de la colonne `fees`**, jamais `fee_schedule` ; un ordre
   sans frais saisis compte 0 (5 ordres sur 19, tous à 0 dans le relevé).

## 6. Ce que la sonde ne mesure pas

- La retenue à la source des dividendes : `dividend_amount` est le montant
  saisi, sans brut ni retenue séparés (c'est le lot 22).
- La courbe hors flux de la trésorerie : comme le TWR servi, le pont mesure les
  TITRES, pas le compte.
- Le premier jour : son rendement part du prix d'achat, converti au taux de la
  transaction ; sa marche « change » vaut 0 par construction (pas de veille).
