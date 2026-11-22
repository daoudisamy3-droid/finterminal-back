# La frontière efficiente est écartée — et ce n'est pas une préférence de doctrine

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision.

**Arbitrage rendu le 2026-11-22, validé par Daoudi le même jour.** F18 a livré
sa moitié mesurable le 2026-11-20 (`front#118`, la fourchette d'un plan de
versements, arbitrage `#418`). La seconde moitié — la **frontière efficiente** —
n'était couverte par aucun ticket et la file portait « sans décision de
Daoudi ». Elle est désormais **écartée**, et l'écran qui la remplace est en file
sous **F23**.

## Pourquoi : la matrice de covariance du portefeuille est SINGULIÈRE

C'est l'argument décisif, et il est mesuré, pas invoqué. Un optimiseur
moyenne-variance doit **inverser** la matrice de covariance des lignes. Relevé
le 2026-11-22 sur `/api/v1/portfolio/risk` (`as_of` 2026-11-20,
`shape_version` v9), bloc `portfolio_eur` :

| grandeur | valeur |
|---|---|
| lignes | **6** |
| rang de la matrice | **5** |
| `full_rank` | **false** |
| plus petite valeur propre | **−2,945 × 10⁻²⁰** |
| plus grande valeur propre | 3,318 × 10⁻³ |

La cause est dans les données du portefeuille, pas dans le calcul :
**AIXTRON est détenu en DEUX lignes** — `AIXA` et `AIXA.DE` — qui partagent le
même symbole de cotation (`lines_sharing_a_quote_ticker`) et dont la
corrélation mesurée vaut **1,0000000000000002**, c'est-à-dire 1.

Un optimiseur devant deux actifs parfaitement substituables n'a pas de solution
unique : la direction « acheter l'un, vendre l'autre » est de risque nul et de
rendement nul, donc toute solution admet une infinité de voisines de même
score. En pratique il rend des poids arbitrairement grands et de signe opposé
sur la paire, déterminés par le bruit d'arrondi de l'inversion. **Ce n'est pas
un résultat imprécis, c'est un résultat indéfini.**

Fusionner les deux lignes lèverait la singularité, mais ne rend pas la frontière
défendable pour autant : voir ci-dessous.

## Pourquoi, deuxième raison : l'échantillon ne porte pas une optimisation

Les six lignes n'ont que **476 séances en commun** (du 2024-12-13 au
2026-11-20), bornées par TTAN qui n'a que 486 séances d'existence. C'est le
régime de petit échantillon où les poids de Markowitz sont dominés par l'erreur
d'estimation — le défaut classique, et déjà la raison pour laquelle
`debrief_roadmap.md` écarte Riskfolio-Lib et PyPortfolioOpt.

Deux témoins indépendants le confirment sur ce même payload :

- la **VaR à 99 %** sort `null` avec `unavailable_reason: "insufficient_history"`
  — 476 observations pour 504 requises. On n'a pas de quoi mesurer une queue à
  1 %, donc encore moins de quoi optimiser sur toute la distribution ;
- le GARCH de **TTAN** sort `null` avec `insufficient_history` (486 séances pour
  1 000 requises) — la ligne qui pèse le plus lourd du portefeuille est celle
  dont on sait le moins.

## Pourquoi, troisième raison : la charte du module

`CLAUDE.md`, section Risque v2, première ligne : « Mesure seulement —
**aucune allocation n'est proposée** ». La frontière efficiente n'existe que
pour proposer une allocation. Cette raison vient **en dernier** et à dessein :
l'arbitrage ne tient pas à une préférence de doctrine, il tient à deux
mesures. Si la doctrine était seule, elle serait discutable ; adossée au rang 5
sur 6, elle n'a pas à l'être.

## Ce qui est livré à la place — F23

La question à laquelle une frontière prétend répondre est « mon portefeuille
est-il bien construit ». Elle est **déjà mesurée**, sans rien conseiller, par la
décomposition d'Euler de `/portfolio/risk`
(`docs/portfolio-risk-contribution.md`, bloc `risk_contribution`). Relevé du
2026-11-22, bloc `portfolio_eur`, `as_of` 2026-11-20 :

| ligne | poids | part du risque |
|---|---:|---:|
| TMDX | 25,51 % | **39,53 %** |
| TTAN | 26,38 % | **32,70 %** |
| AIXA | 9,71 % | 10,26 % |
| AIXA.DE | 9,70 % | 10,24 % |
| EOG | 16,89 % | 4,34 % |
| RIO | 11,82 % | **2,94 %** |

Par **symbole de cotation**, c'est-à-dire par sous-jacent — le second axe, celui
qui rend la double détention visible :

| sous-jacent | lignes | poids | part du risque |
|---|---:|---:|---:|
| TMDX | 1 | 25,51 % | 39,53 % |
| TTAN | 1 | 26,38 % | 32,70 % |
| **AIXA.DE** | **2** | **19,41 %** | **20,50 %** |
| EOG | 1 | 16,89 % | 4,34 % |
| RIO | 1 | 11,82 % | 2,94 % |

Lecture : **TMDX et TTAN font 51,9 % du capital et 72,2 % du risque** ; RIO et
EOG font 28,7 % du capital pour **7,3 %** du risque. Volatilité d'ensemble
**29,42 % annualisée**, VaR à 95 % sur une séance **2,43 %**, CVaR **3,95 %**.
La recomposition est exacte : Σ wᵢ·MCTRᵢ égale la volatilité servie, écart
**0** en devise de compte, `within_tolerance: true`.

C'est une mesure, elle se recompose, et elle ne dit à personne quoi acheter.

## Trois règles pour l'écran F23

1. **Les deux axes sont servis et ÉTIQUETÉS, jamais additionnés entre eux** —
   `by_ticker` et `by_quote_ticker`. C'est la règle du payload, et elle existe
   parce que le premier axe peut masquer une concentration sans la fausser : ici
   AIXTRON est 3ᵉ et 4ᵉ par ligne, et **3ᵉ par sous-jacent avec 20,5 %**.
2. **La double détention d'AIXTRON est MONTRÉE, jamais corrigée en silence.**
   Elle est un fait du portefeuille, elle explique le rang 5, et c'est la seule
   chose de cet écran sur laquelle Daoudi peut agir immédiatement.
3. **Aucun verdict, aucun mot comme « surexposé » ou « déséquilibré ».** Les
   σ de la décomposition ne se lisent pas dans `positions[]` : ils sont mesurés
   sur les séances intersectées, et les deux fenêtres s'écartent jusqu'à 12,07
   points annualisés. `recomposition` est affiché comme un champ, avec sa
   tolérance.

## Si la décision est rouverte

Daoudi peut demander la frontière malgré tout : c'est son outil. Dans ce cas,
trois conditions **non négociables**, faute de quoi l'écran ne rend rien :

1. les deux lignes AIXTRON sont **fusionnées d'office** avant l'optimisation,
   sinon la matrice reste singulière et les poids sont du bruit d'arrondi ;
2. l'incertitude des poids est **affichée à côté des poids** — sur 476 séances
   et 5 actifs indépendants, elle est du même ordre que les poids eux-mêmes ;
3. l'écran porte, avant tout chiffre, que c'est un **calcul théorique** et non
   une recommandation.

Mesures brutes : relevé `portfolio_risk` du 2026-11-22 à 14:09 UTC,
`as_of` 2026-11-20, `shape_version` v9, change au fixing BCE
(`EXR.D.USD.EUR.SP00.A`, `fx_as_of` 2026-11-20).
