# Phase 0 du lot 10 — le régime macro : le registre ne porte pas le nowcast, et le lissage réétiquette l'histoire

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence des
mesures** du lot 10. Trace brute et rejouable :
`docs/phase0/regime-macro-mesure.md`, par `python -m scripts.measure_regime_macro`
(lecture seule ; l'export public de FRED, sans clé, la clé n'existant pas sur le
poste). Mesures du **2026-11-09**.

La cellule du lot annonce quatre axes, un nowcast `DynamicFactorMQ` « sur les
séries FRED mensuelles et le PIB trimestriel », un Markov à deux régimes qui
**confirme seulement** l'axe stress, et un piège : « les probabilités LISSÉES
utilisent toute la série et voient donc le futur ». Voici ce que la mesure en
dit — et **le premier point bloque le nowcast tel qu'il est écrit**.

## 1. Les dépendances sont là, et c'est le seul point qui ne coûte rien

`statsmodels 0.14.6` est en production (tiré par `arch 8.0.0`), et les deux
classes nécessaires s'importent : `DynamicFactorMQ` et `MarkovRegression`.
**Aucune dépendance nouvelle**, comme la cellule l'annonçait.

## 2. IL N'Y A AUCUN PIB TRIMESTRIEL DANS LE REGISTRE

Mesuré sur `EXTENDED_SERIES` : **60 séries**, dont **34 quotidiennes, 9
hebdomadaires, 13 mensuelles et 4 trimestrielles**.

> **Deux registres, deux comptes, et j'ai failli les confondre.**
> `EXTENDED_SERIES` en porte **60** ; `FredClient.SERIES` en porte **74** — les
> 60 plus les **14** de `CORE_SERIES`, l'intersection valant exactement 60. La
> doctrine locale annonce « 72 séries FRED » : périmée de deux, et c'est un
> compteur dérivé de plus, relu ici dans le code plutôt que recopié. Le nowcast
> ne peut de toute façon lire que ce qui est mensuel ou trimestriel, et les 14
> clés de `CORE_SERIES` n'ajoutent aucune série trimestrielle.

Les quatre trimestrielles sont le SLOOS (`DRTSCILM`, `DRTSCIS`) et les profits
des sociétés (`CP`, `CPATAX`). **Aucune série de PIB.** Le nowcast de la cellule
demande donc une série que le dépôt ne porte pas, et l'ajouter n'est pas gratuit :
une clé de plus dans `EXTENDED_SERIES` doit entrer dans le `Literal` de
`macro_us_series`, qu'un test compare au registre — « une clé ajoutée au
registre sans son `Literal` serait un outil qui refuse une série que la route
sert ». C'est donc **une étape à part, nommée avant de coder**.

## 3. Deux des treize mensuelles sont des SORTIES, pas des entrées

| clé | identifiant | ce que c'est vraiment |
|---|---|---|
| `RECESSION_PROBABILITY` | `RECPROUSM156N` | **une probabilité LISSÉE** (Chauvet-Piger) — exactement l'objet que le piège de la cellule interdit |
| `NBER_RECESSION` | `USREC` | **une étiquette ex-post**, datée des décisions du NBER, publiées avec des mois de retard |

Les nourrir à un nowcast de croissance ou les comparer à son résultat ferait
entrer dans l'axe la connaissance du futur par la porte des données, et pas par
celle de l'estimateur. **Elles servent de TÉMOIN, jamais d'entrée.**

Restent **huit** entrées mensuelles défendables pour l'axe croissance :
`PAYEMS`, `JTSJOL`, `JTSQUR`, `INDPRO`, `TCU`, `NEWORDER`, `UMCSENT`,
`USALOLITOAASTSAM`. Les deux dernières mensuelles du registre sont des prix de
matières (`PCOPPUSDM`, `PIORECRUSDM`), qui appartiennent à un autre axe.

## 4. LE PRIX DU LISSAGE, CHIFFRÉ : il réétiquette jusqu'à 6,8 % de l'histoire

Le piège était écrit dans la cellule ; il n'était pas mesuré. Même estimation,
deux lectures — filtrées (information jusqu'à `t`) contre lissées (tout
l'échantillon) — et le régime étiqueté au seuil de 0,5 :

| série | observations | dates qui CHANGENT de régime | écart max de probabilité | écart moyen | écarts > 0,25 |
|---|---:|---:|---:|---:|---:|
| `INDPRO` (variation log) | 1 292 | **88, soit 6,81 %** | **0,7119** (1937-08) | 0,0754 | 146 |
| `NFCI` (niveau) | 2 913 | **68, soit 2,33 %** | **0,8694** (1973-01) | 0,0242 | 105 |

**Une date sur quinze change de camp sur la croissance.** Et l'écart maximal de
0,87 sur `NFCI` veut dire qu'une même date peut être « calme » à 90 % en lisant
les lissées et « tendue » en lisant les filtrées. Un backtest bâti sur les
lissées ne mesure donc pas une stratégie : il mesure une stratégie qui connaît
la suite, et l'écart ne se voit sur aucun graphique — les deux courbes se
ressemblent, seules 68 à 88 dates basculent.

**Conséquence pour le service** : toute étiquette historique et tout backtest
lisent les **filtrées**, et le payload doit nommer laquelle il sert
(`probability_basis: "filtered"`). Servir les lissées pour la date la PLUS
RÉCENTE serait défendable — à la dernière observation les deux coïncident par
construction — mais servir deux bases dans la même série ferait une courbe dont
le passé et le présent ne se mesurent pas pareil. **Une seule base, nommée.**

## 5. Le coût d'un ajustement, et pourquoi il ne se fait pas à la requête

L'ajustement du Markov à deux régimes prend **0,33 s** sur 1 292 points et
**0,62 s** sur 2 913. C'est rapide — mais il faut y ajouter la récupération des
séries, et surtout **le résultat ne change qu'à chaque publication amont** :
mensuelle pour l'axe croissance, hebdomadaire pour `NFCI`. Ajuster à la requête
paierait une seconde par appel pour un résultat identique toute la semaine.
L'axe se calcule donc **au rafraîchissement**, pas à la requête — et il repart
alors avec sa planification, son seuil d'âge dans `/health` et son
`cron-watchdog`, comme la règle du dépôt l'exige pour tout jeu reconstruit.

## 6. Ce qui reste un ARBITRAGE, et ne se mesure pas

**Les seuils des quatre axes.** La cellule dit « leurs seuils dans une
configuration versionnée », ce qui dit où ils vivent, pas ce qu'ils valent. Un
seuil de régime n'est pas une mesure : c'est un choix, et le dépôt a déjà écrit
qu'un seuil transversal se calibre (la médiane trimestrielle de la breadth 13F)
ou se cite (les seuils publiés d'Altman). Deux voies, aucune gratuite :

- **calibrer** sur l'histoire des séries, ce qui demande de fixer d'avance un
  critère de calibration — et le dépôt a déjà mesuré qu'un critère emprunté
  peut être inatteignable (le CV ≤ 20 % des cônes de volatilité) ;
- **citer** une convention publiée, ce qui n'existe pas pour un découpage en
  quatre axes maison.

**À poser par un ticket `arbitrage`** avec la mesure en main, et non à trancher
dans le code. En attendant, les trois autres points de cette Phase 0 sont
suffisants pour écrire l'axe stress — celui que le Markov confirme, sur une
série que le registre porte déjà (`NFCI`) et sans PIB.

## 7. Le découpage qui en sort

- **10a** — l'axe **stress** seul : `NFCI` depuis le registre, Markov à deux
  régimes, probabilités **filtrées** nommées dans le payload, calcul au
  rafraîchissement avec planification, seuil d'âge et watchdog. Aucun seuil
  arbitraire : l'axe sert la probabilité et son régime au seuil de 0,5, qui est
  la convention de l'estimateur lui-même, pas un choix maison.
- **10b** — l'axe **croissance** : exige d'ajouter une série de PIB trimestriel
  au registre **et** son `Literal`, puis le nowcast `DynamicFactorMQ` sur les
  huit entrées mensuelles défendables.
- **10c** — les axes **inflation** et **liquidité**, et les seuils, après
  l'arbitrage du §6.
