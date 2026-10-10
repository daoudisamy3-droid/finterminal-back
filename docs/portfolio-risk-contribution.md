# La contribution de chaque ligne au risque — la décision

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
la décision.**

**2026-10-10.** Mesures : `docs/phase0/portfolio-risk-contribution.md`.
Sonde : `scripts/measure_risk_contribution.py`.

Cette note dit **ce qui est servi**, **les deux axes étiquetés**, **le contrôle
de recomposition**, **les refus** et **pourquoi la matrice singulière ne casse
rien**. Elle ne dit rien d'un portefeuille : un écart de risque n'est ni bon ni
mauvais, et une contribution élevée n'est pas une « surexposition ».

---

## D0. Où ça vit, et pourquoi pas ailleurs

Dans `app/services/risk.py`, **dans `covariance_block`**, donc servi par les
DEUX blocs de covariance (`portfolio` et `portfolio_eur`) sans une ligne de
code en double. Route inchangée : `GET /api/v1/portfolio/risk`
(`app/routes/portfolio.py`), outil MCP inchangé : `portfolio_risk`. **Aucun
endpoint nouveau, aucun outil MCP nouveau, aucun appel réseau de plus.**

Mettre la décomposition dans le bloc plutôt qu'à côté est ce qui garantit la
symétrie des deux bases : un test vérifie que les deux `risk_contribution` ont
exactement la même forme, et il n'y a pas d'endroit où l'une pourrait avancer
sans l'autre.

## D1. Ce qui est servi

Par bloc de covariance, `risk_contribution` :

```
method          "euler"
measured_on     "empirical_covariance"   ← jamais `garch`
note            la phrase qui dit tout ce que le bloc suppose
by_ticker       { ticker: { weight, volatility_daily_pct, marginal_daily_pct,
                            contribution_daily_pct, percent_of_total,
                            degraded_reason } }
by_quote_ticker { quote:  { tickers, lines, weight, marginal_daily_pct,
                            contribution_daily_pct, percent_of_total,
                            degraded_reason } }
recomposition   { sum_contribution_daily_pct, served_volatility_daily_pct,
                  gap_daily_pct, gap_relative, tolerance_relative,
                  within_tolerance, sum_percent_of_total,
                  sum_percent_of_total_gap }
conditioning    { lines, rank, full_rank, smallest_eigenvalue,
                  largest_eigenvalue, degraded_reason }
degraded_reason
```

Et au **premier niveau** du payload, parce qu'il ne concerne pas un bloc mais
la composition : `lines_sharing_a_quote_ticker`, `{}` quand aucune ligne n'en
partage.

`MCTR_i = (Σ_j w_j·cov_ij)/σ_p`, `contribution_i = w_i·MCTR_i`,
`part_i = contribution_i/σ_p`. Les trois sont en **points de pourcentage
quotidiens**, la même unité que `volatility.daily_pct` — un écart servi dans
une autre unité que les grandeurs qu'il sépare ne se vérifie pas à la
calculette.

## D2. La prémisse du suivi était inexacte, et elle est corrigée

`docs/arborescence-sources.md` annonçait « covariance /risk existante ».
**`/portfolio/risk` ne sert aucune covariance** : il sert des corrélations et
des volatilités, et la covariance se reconstruit par
`cov_ij = ρ_ij × σ_i × σ_j`. Mesuré exact (§0 des mesures). Le libellé de la
case est corrigé en « corrélations + volatilités /risk, covariance
reconstruite ». Zéro appel réseau pour cette case, dans les deux lectures.

**La reconstruction n'est pourtant pas toujours praticable pour un
consommateur**, et c'est la seconde raison de servir le bloc : la diagonale de
`correlation` reste `null` sur une ligne de variance nulle (sa corrélation à
elle-même est indéfinie, pas 1), donc le produit sort en `nan`. Le module part
de la matrice elle-même, pas de son propre aller-retour.

## D3. DEUX AXES, étiquetés, jamais additionnés entre eux

C'est l'arbitrage de fond de la case, et il est tranché dans les deux sens.

- **`by_ticker`** découpe par LIGNE, sur les **mêmes clés que `weights`**. Sans
  lui, la correspondance avec tous les autres payloads du dépôt est perdue.
- **`by_quote_ticker`** découpe par SYMBOLE DE COTATION, donc par
  sous-jacent, en additionnant les lignes qui partagent le même symbole. Sans
  lui, la case ne tient pas sa promesse — « repère les concentrations
  cachées » — parce que le premier axe **masque** la plus grosse.

Les deux somment chacun à 100 % du **même** risque. On ne les additionne jamais
entre eux : même règle que les trois axes de `/portfolio/summary` (devise,
ligne, secteur), qui découpent le même euro.

**Le fait qui a décidé, mesuré en production :** deux lignes de 11,95 % et
11,93 % de poids portent ensemble 32,89 % du risque du bloc, soit la première
contribution du portefeuille — davantage que la ligne la plus lourde (23,74 %
de poids, 28,99 % du risque). Et la fusion **ne déplace aucun chiffre** : la
volatilité du bloc est identique au bit, la part du sous-jacent à un dernier
bit près. **Le doublon ne fausse pas le risque, il le masque.** Le second axe
ne corrige donc rien ; il rend visible.

**Rien n'est fusionné en silence** : les deux axes sont servis côte à côte,
`lines_sharing_a_quote_ticker` nomme les lignes concernées, et le groupement
repose sur le symbole de cotation que le module a **réellement utilisé** pour
charger la série — jamais sur une heuristique de suffixe ni sur un
rapprochement de noms.

## D4. Le contrôle de recomposition est un CHAMP, jamais une promesse

`Σ_i w_i·MCTR_i` doit rendre la volatilité **servie** du bloc. C'est le même
contrôle que le DuPont qui recompose le ROE servi, et il est servi de la même
façon : comme un écart, pas comme une phrase.

Il n'est **pas** exactement nul, et ce n'est pas un défaut : en flottant,
l'ordre de sommation diffère de celui de `w @ cov @ w`. Mesuré sur six blocs
réels, trois ferment exactement et trois à un dernier bit, sans régularité —
et `Σ part_i = 100 %` n'est exact que trois fois sur six. **Épingler l'égalité
exacte aurait rougi une fois sur deux.** D'où `gap_daily_pct`, `gap_relative`,
`sum_percent_of_total_gap`, et une tolérance servie avec son verdict booléen.

**Et pas seulement une fois sur deux : une fois sur deux MACHINES.** La CI a
mesuré que le dernier bit n'est pas portable — même code, mêmes données,
`numpy==2.5.2` épinglé des deux côtés, et cinq valeurs qui changent entre
Windows et Linux (§8 des mesures). La demande initiale du chantier
(« `Σ_i PCTR_i = 1` exactement ») est donc fausse comme propriété, et aucune
tolérance ne la rendrait vraie : c'est la tolérance qu'il faut servir.

`RECOMPOSITION_TOLERANCE_RELATIVE = 1e-12`, **mesurée** : le pire écart observé
vaut 2,50e-16 (~4 000 fois moins, de quoi absorber un changement de numpy ou de
BLAS), et la tolérance reste treize ordres de grandeur sous la seule erreur de
méthode qu'elle doit attraper — le mélange des fenêtres, qui déplace la
recomposition de 1,439 %.

**L'écart servi est la différence LITTÉRALE des deux champs voisins**, et ce
point a été corrigé en cours de route parce qu'il était faux : calculé en
fractions puis multiplié par 100, `gap_daily_pct` rendait −3,47e-16 là où la
soustraction des deux champs servis donne −2,22e-16. Un champ de contrôle qui
ne se refait pas à la calculette a besoin d'être contrôlé à son tour.

## D5. Les σ viennent de la DIAGONALE DU BLOC, jamais des lignes

Décision la plus facile à rater. `volatility_daily_pct_by_ticker` est
`sqrt(diag(cov))` sur les séances **intersectées** ;
`positions[].volatility_annualized_pct` est mesurée sur l'historique **propre**
à chaque ligne. Seule la première est cohérente avec `correlation` et avec
`volatility.daily_pct` — c'est la même matrice.

Mesuré en production, l'écart entre les deux va de **−12,07 points à
+11,05 points** annualisés selon la ligne, et prendre les secondes fait manquer
la recomposition de **1,439 %** (−0,6948 % sur les fixtures : l'erreur n'a même
pas de signe stable). La cause est connue et nommée : une ligne entrée au
portefeuille en décembre 2024 ramène l'intersection à 445 séances là où les
autres en ont 1 253 à 1 275.

Conséquence de forme : `by_ticker[t].volatility_daily_pct` **recopie** le σ du
bloc à côté de la contribution qu'il explique. Même arbitrage que
`capex_coherence`, recopié dans le bloc du DCF direct : un avertissement deux
blocs plus haut ne serait pas vu, et c'est précisément ici qu'un lecteur
irait chercher le σ de `positions[]`.

## D6. La matrice est singulière, et `conditioning` le dit

Deux lignes du portefeuille réel partagent un symbole de cotation, donc une
série : la matrice est de **rang 5 sur 6**. La décomposition d'Euler
**n'inverse rien**, donc elle reste entièrement définie, et c'est mesuré —
aucune contribution `null`, recomposition qui ferme.

Le payload sert quand même `rank`, `full_rank` et les deux valeurs propres
extrêmes, parce que **toute variante qui inverserait la matrice exploserait, et
pas toujours bruyamment** : mesuré, `np.linalg.inv` lève `Singular matrix` sur
la matrice 3×3 des fixtures en base dollar et **ne lève pas** sur la même
dégénérescence en base euro, où il rend un inverse dont `inv @ cov − I` dépasse
0,06 ; sur les six lignes de production il ne lève pas non plus et l'erreur
atteint 1,18.

**Et la CI a mesuré plus fort : il lève ou non pour le MÊME bloc selon la
machine** (§8 des mesures). Une variante qui inverserait échouerait donc
bruyamment sur un poste et silencieusement sur un autre, pour le même
portefeuille. Un `try/except LinAlgError` est un faux vert ; le rang, lui,
tombe dans tous les cas et sur toutes les machines.

La plus petite valeur propre est du **bruit autour de zéro, de signe
arbitraire** — mesurée à +1,96e-19 sur un poste et −2,58e-35 sur l'autre pour
le même bloc. Elle est servie telle quelle : la borner à zéro masquerait
exactement ce qu'on mesure. Ce qui dit la dégénérescence est le **rapport** à
la plus grande, mesuré de 1e-32 à 8,5e-17, là où un bloc de rang plein rend
0,374.

**Ce que ça ouvre et ce que ça ferme.** Un bêta de ligne contre le
portefeuille et un risk parity sont hors de portée tant que la matrice est de
rang incomplet — et l'optimisation moyenne-variance et le risk parity sont de
toute façon **refusés par la doctrine** (`docs/arborescence-sources.md`,
« Écartés »). La case ne les ouvre pas.

## D7. Le bloc GARCH n'entre JAMAIS dans la décomposition

`garch` est **univarié** : il n'existe aucune covariance GARCH dans ce module,
donc aucune décomposition n'y est définie. Le payload le dit plutôt que de le
supposer (`measured_on: "empirical_covariance"`), et un test vérifie qu'aucun
bloc `garch` ne porte de champ de contribution.

Ce n'est pas une précaution théorique : mesuré en production le 2026-10-10, le
bloc `garch` de la ligne la plus récente est **entièrement `null`**
(`insufficient_history`, 455 séances contre les 1 000 du seuil). Une ligne
absente du modèle ne peut pas porter une part d'un total qui, lui, l'inclut.
Et la règle est déjà écrite dans le docstring du module : deux blocs, deux
niveaux de confiance, jamais mélangés.

## D8. Les refus — jamais un zéro muet, jamais un champ absent

Quatre refus, **disjoints** et tous atteignables (un test les parcourt) :
raison du bloc quand `portfolio.degraded_reason` est non nul ou que
l'intersection est sous les 250 séances ; `absent_from_covariance` pour une
ligne sans rendement exploitable ; `incomplete_group` pour un groupe de
plusieurs lignes dont une manque ; `conditioning_unavailable` si la SVD ne
converge pas.

Un bloc refusé nomme **chaque ligne** plutôt que de rendre `null` en bloc : une
absence qui porte le nom de la ligne concernée coûte moins cher à lire qu'un
trou muet, et aucun champ ne disparaît — sinon le consommateur teste la
présence avant la valeur, et c'est là que naissent les `?? 0`.

`incomplete_group` est distinct de `absent_from_covariance` pour la même raison
que le `reason` de FINRA : servir la somme d'un sous-jacent alors qu'elle n'en
couvre qu'une moitié donnerait un chiffre plausible et faux.

**Et un `0.0` de contribution est une MESURE.** Une ligne décorrélée de
variance nulle contribue zéro, `degraded_reason` reste `null`, et la
recomposition ferme. C'est la moitié de la doctrine `null ≠ 0` qu'on oublie :
celle qui interdit de rendre `null` une mesure qui vaut zéro.

## D9. Versionnement et cache

`PORTFOLIO_SHAPE_VERSION` **v6 → v7**. Le bump n'est pas documentaire : la
constante entre dans `build_cache_key` et le payload est caché 7 jours. Sans
lui, tout portefeuille déjà chaud servirait un payload sans le nouveau bloc
jusqu'à expiration, et un front le lirait comme une absence de mesure —
exactement le défaut des PR #18/#19. Aucune autre `*_SHAPE_VERSION` n'est
touchée : leurs payloads n'ont pas changé.

## D10. Ce que la case NE sert pas

- **Aucune allocation, aucun arbitrage, aucun verdict.** Un test grep 35 mots
  et radicaux de jugement — les 18 mots et 4 radicaux de
  `scripts/check-benchmark.mjs` côté front, plus 13 propres au risque dont
  « surexpos- », « déséquilibr- », « diversifi- » et « optimal ». Le mot
  « surexposition » est précisément celui qu'un lecteur attend ici, donc c'est
  celui qu'il faut interdire.
- **Aucune VaR, aucun stress test, aucun bêta de ligne.** Ce sont d'autres
  cases de l'arborescence, et la dernière est bloquée par le rang (D6).
- **Aucun seuil de concentration.** Le payload sert des parts ; il ne dit pas
  à partir de quand une part est « élevée ». Il n'existe aucune mesure qui
  fonderait un tel seuil dans ce dépôt.
