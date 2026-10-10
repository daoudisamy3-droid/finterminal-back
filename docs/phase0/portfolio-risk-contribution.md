# Phase 0 — la contribution de chaque ligne au risque : ce qui est mesuré

**Date : 2026-10-10.** Sonde commitée : `scripts/measure_risk_contribution.py`.

```
python -m scripts.measure_risk_contribution fixtures --out <f>
python -m scripts.measure_risk_contribution servi    --out <f> --payload <f>
python -m scripts.measure_risk_contribution prod     --out <f> [--json <f>]
python -m scripts.measure_risk_contribution all      --out <f> --payload <f>
```

Sous-mesure en **positionnel**, sans `--mesure` : c'est la convention des deux
plus gros `measure_*` du dépôt (`measure_roic_wacc_spread`,
`measure_working_capital_universe`). `fixtures` et `servi` ne touchent pas au
réseau ; `prod` émet **un seul `GET`** sur `/api/v1/portfolio/risk`, clé dans
`$FINTERMINAL_API_KEY`, jamais écrite dans la trace. Les trois sont en
**LECTURE SEULE**. Le payload de `/portfolio/risk` est **nominatif** : `--json`
l'écrit où l'appelant le demande, et ce fichier n'entre pas dans le dépôt.

La décision que ces mesures justifient est dans
`docs/portfolio-risk-contribution.md`.

**Toutes les grandeurs que le dépôt SERT sortent d'ici** — la note
`risk.RISK_CONTRIBUTION_NOTE`, le paragraphe du module `risk`, la description
de la route `/portfolio/risk` et celle de l'outil MCP `portfolio_risk` ne
portent aucun autre chiffre, et
`tests/test_risk_contribution.py::test_every_risk_contribution_figure_SERVED_has_its_MEASUREMENT`
les extrait par regex pour vérifier qu'elles sont littéralement dans ce
fichier.

---

## 0. La prémisse du document de suivi était INEXACTE, et elle est corrigée

`docs/arborescence-sources.md` donnait la source de cette case comme
« covariance /risk existante ». **`/portfolio/risk` ne sert AUCUNE matrice de
covariance.** Relevé en production le 2026-10-10 (`shape_version: "v6"`), il
sert, par bloc : `volatility.daily_pct`, `weights`, `volatility_daily_pct_by_ticker`
et `correlation`. La covariance se **reconstruit** — `cov_ij = ρ_ij × σ_i × σ_j`
— et l'aller-retour a été mesuré exact :

| bloc mesuré | écart max de `ρ × σ × σ` contre `np.cov` |
|---|---|
| fixtures, 2 lignes USD | 1,08e-19 |
| fixtures, 3 lignes USD | 1,08e-19 |
| fixtures, 3 lignes EUR | 2,17e-19 |
| production, 6 lignes USD | 0 (σ_p reconstruit identique au bit) |
| production, 6 lignes EUR | 0 |

Donc **zéro appel réseau** pour cette case, et le libellé de l'arborescence est
corrigé en « corrélations + volatilités /risk, covariance reconstruite ».

**Mais la reconstruction n'est PAS toujours possible, et c'est la seconde
raison de servir le bloc.** La diagonale de `correlation` reste `null` sur une
ligne de variance nulle (sa corrélation à elle-même est indéfinie, pas 1 — c'est
la doctrine du module depuis la v2). Le produit `ρ × σ × σ` sort alors en `nan`,
et `np.linalg.matrix_rank` lève `LinAlgError: SVD did not converge`. Un
consommateur de l'API ne peut donc pas refaire ce calcul dans tous les cas. Le
module, lui, part de la matrice `np.cov` elle-même.

---

## 1. Ce qui est servi — production, 6 lignes, 2026-10-10

`as_of: 2026-10-09`, `n_sessions: 445` (2024-12-13 → 2026-10-08),
`min_sessions_portfolio: 250`.

### Bloc `portfolio` (base USD), σ_p quotidien **1,7728496683850192 %**

| ligne | poids | σ_i quotidien | MCTR | contribution | part du risque | part / poids |
|---|---:|---:|---:|---:|---:|---:|
| RIO | 14,27 % | 1,775710 % | 0,564227 % | 0,080489 % | **4,5401 %** | 0,3183 |
| AIXA | **11,95 %** | 3,993864 % | 2,442406 % | 0,291753 % | **16,4567 %** | 1,3777 |
| EOG | 15,88 % | 1,875392 % | 0,331820 % | 0,052697 % | **2,9725 %** | 0,1872 |
| TMDX | 22,24 % | 3,739170 % | 2,440509 % | 0,542650 % | **30,6089 %** | 1,3766 |
| AIXA.DE | **11,93 %** | 3,993864 % | 2,442406 % | 0,291357 % | **16,4344 %** | 1,3777 |
| TTAN | 23,74 % | 3,650303 % | 2,164367 % | 0,513903 % | **28,9874 %** | 1,2208 |

### Bloc `portfolio_eur`, σ_p quotidien **1,7746570306778657 %**

| ligne | poids | σ_i quotidien | MCTR | part du risque |
|---|---:|---:|---:|---:|
| RIO | 14,27 % | 1,718403 % | 0,505438 % | **4,0647 %** |
| AIXA | 11,93 % | 3,936042 % | 2,312452 % | **15,5441 %** |
| EOG | 15,89 % | 1,973028 % | 0,444924 % | **3,9833 %** |
| TMDX | 22,24 % | 3,768960 % | 2,467247 % | **30,9259 %** |
| AIXA.DE | 11,91 % | 3,936042 % | 2,312452 % | **15,5230 %** |
| TTAN | 23,75 % | 3,702707 % | 2,238244 % | **29,9590 %** |

---

## 2. LE CONTRÔLE QUI COMPTE — la recomposition, et pourquoi c'est un CHAMP

`Σ_i w_i·MCTR_i` vaut `(wᵀΣw)/σ_p`, donc `σ_p` — **en arithmétique réelle.** En
flottant, l'ordre de sommation diffère de celui de `w @ cov @ w`, et l'écart
est celui du dernier bit. Six blocs mesurés :

| bloc | écart de recomposition (pt de % quotidien) | écart relatif | `Σ part` exactement 100,0 ? |
|---|---:|---:|---|
| production, USD | −4,440892e-16 | **−2,504946e-16** | non — 99,99999999999999 |
| production, EUR | −2,220446e-16 | −1,251197e-16 | **oui** |
| fixtures, 2 lignes USD | −2,220446e-16 | −1,201995e-16 | non — 99,99999999999999 |
| fixtures, 2 lignes EUR | 0 | 0 | **oui** |
| fixtures, 3 lignes USD | 0 | 0 | **oui** |
| fixtures, 3 lignes EUR | 0 | 0 | non — 99,99999999999999 |

**Relevé sur le poste (Windows 11, Python 3.13.15, `numpy==2.5.2`). Trois de
ces valeurs ne sont PAS reproductibles sur un autre LAPACK — voir §8.**

**Et un défaut de notre propre code, trouvé par le test qui vérifiait ce
champ** : `gap_daily_pct` était calculé en fractions puis multiplié par 100, ce
qui rendait **−3,469447e-16** là où la différence des deux champs servis à côté
vaut **−2,220446e-16**. Un lecteur qui refaisait la soustraction à la
calculette ne retombait pas sur le chiffre servi. Le calcul est désormais fait
en points de pourcentage, et un test exige l'égalité LITTÉRALE
`gap_daily_pct == sum_contribution_daily_pct − served_volatility_daily_pct`.
Un champ de contrôle qui a besoin d'être contrôlé ne contrôle rien.

**Trois blocs sur six ferment exactement, trois à un dernier bit. Et
`Σ_i part_i = 1` n'est exact que trois fois sur six, sans régularité** : même
code, même composition, deux bases de devise, et deux résultats différents.
L'exactitude n'est donc pas une propriété de la décomposition, c'est une
chance d'ordre de sommation. **Épingler l'égalité exacte dans un test aurait
rougi une fois sur deux.** D'où deux champs servis et aucun affirmé :
`recomposition.gap_relative` et `recomposition.sum_percent_of_total_gap`.

**Tolérance : `RECOMPOSITION_TOLERANCE_RELATIVE = 1e-12`**, mesurée et non
choisie. Le pire écart relatif observé vaut 2,50e-16, soit ~4 000 fois moins ;
la marge absorbe un changement de version de numpy ou de BLAS. Et elle reste
treize ordres de grandeur **sous** la seule erreur de méthode que ce contrôle
doit attraper (§3).

---

## 3. PIÈGE MESURÉ — `volatility_daily_pct_by_ticker` n'est PAS la volatilité
de la position

Les deux grandeurs sont sur **deux fenêtres différentes** : le bloc
`portfolio` est calculé sur les séances **intersectées** (445 en production),
`positions[].volatility_annualized_pct` sur l'historique propre à chaque
ligne. Mesuré en production, en annualisé :

| ligne | `diag(cov)` du bloc, annualisé | fenêtre propre de la ligne | écart | séances de la ligne |
|---|---:|---:|---:|---:|
| RIO | 28,188522 % | 29,056766 % | −0,8682 | 1 253 |
| AIXA | 63,400632 % | 52,354091 % | **+11,05 points** | 1 274 |
| EOG | 29,770923 % | 32,257703 % | −2,4868 | 1 253 |
| TMDX | 59,357478 % | 71,422969 % | **−12,07 points** | 1 253 |
| AIXA.DE | 63,400632 % | 52,354091 % | +11,05 points | 1 274 |
| TTAN | 57,946768 % | 57,461008 % | +0,4858 | 455 |

**L'écart va de −12,07 points à +11,05 points annualisés**, dans les deux
sens. La ligne citée dans le brief du chantier (RIO, 28,19 contre 29,06) est
la **plus petite** des six : s'en tenir à elle aurait sous-estimé le piège d'un
facteur 14.

C'est TTAN qui creuse l'écart : première séance au 2024-12-12, donc 456
séances, donc une intersection de 445 là où les autres lignes en ont 1 253 à
1 275. La fenêtre du bloc est celle de sa ligne la plus courte.

**Ce que coûte le mélange des deux fenêtres**, en refaisant la décomposition
avec les σ des lignes à la place de ceux du bloc :

| jeu de données | σ_p avec les σ de ligne | σ_p servi | écart | écart relatif |
|---|---:|---:|---:|---:|
| production, 6 lignes | 1,7983549478 % | 1,7728496684 % | +0,025505 pt | **+1,439 %** |
| fixtures, 2 lignes | 1,8344656882 % | 1,8473009565 % | −0,012835 pt | **−0,6948 %** |

La recomposition manque alors d'exactement le même montant — et dans les deux
sens, donc ce n'est pas un biais qu'on pourrait corriger. **+1,439 % contre une
tolérance de 1e-12 : treize ordres de grandeur.** C'est bien une erreur de
méthode que le contrôle attrape, pas du flottant.

---

## 4. PIÈGE MESURÉ — la matrice est SINGULIÈRE, et Euler y survit

`AIXA` et `AIXA.DE` sont le même sous-jacent : `resolve_quote_ticker` rend
`AIXA.DE` pour les deux, donc les deux lignes lisent la **même série**. Ce
n'est pas une ressemblance de nom, c'est une donnée du module.

| bloc | corr(AIXA, AIXA.DE) servie | `== 1.0` ? | σ identiques ? | rang | plus petite valeur propre |
|---|---:|---|---|---:|---:|
| production, USD | 1.0 | **oui** | oui | 5 / 6 | −8,402896e-22 |
| production, EUR | 0.9999999999999999 | **non** | oui | 5 / 6 | −2,506623e-20 |
| fixtures, 3 lignes USD | 1.0 | **oui** | oui | 2 / 3 | +1,957482e-19 |
| fixtures, 3 lignes EUR | 0.9999999999999998 | **non** | oui | 2 / 3 | −1,839900e-20 |

**Deux corrections au brief du chantier.** (1) La corrélation ne vaut 1
*exactement* qu'en base dollar : en base euro elle sort à
0,9999999999999999 (production) et 0,9999999999999998 (fixtures), sur des
séries pourtant **identiques au dernier chiffre**. Ce « 1 » est un hasard de
flottant, pas une valeur posée — contrairement à la diagonale, que le module
fixe à `1.0` exprès depuis la v2. (2) La plus petite valeur propre est
**négative** dans trois cas sur quatre : une covariance empirique de rang
incomplet n'est pas semi-définie positive en flottant. Le payload la sert
telle quelle ; la borner à zéro masquerait la dégénérescence qu'on mesure.

La décomposition d'Euler **n'inverse rien**, donc elle reste entièrement
définie : aucune contribution n'est `null` dans ces quatre blocs, et la
recomposition ferme.

### `np.linalg.inv` n'est PAS un détecteur fiable de ce défaut

C'est la mesure qui justifie de servir le **rang** plutôt qu'un `try/except` :

| bloc | `np.linalg.inv` | `max |inv @ cov − I|` |
|---|---|---:|
| production, 6 lignes USD | **ne lève pas** | **1,183392** |
| production, 6 lignes EUR | **ne lève pas** | 0,1410673 |
| fixtures, 3 lignes USD | lève `Singular matrix` | — |
| fixtures, 3 lignes EUR | **ne lève pas** | 0,06149527 |
| fixtures, 2 lignes USD (rang plein) | ne lève pas | 2,842687e-19 |

Même dégénérescence, **même taille de matrice** (3×3 sur les fixtures), deux
bases de devise : il lève dans un cas et pas dans l'autre. Une variante qui
inverserait la matrice — bêta d'une ligne contre le portefeuille, risk parity —
échouerait donc **bruyamment une fois sur deux et silencieusement l'autre**. Le
rang, lui, tombe dans tous les cas.

---

## 5. Le doublon ne FAUSSE pas le risque, il le MASQUE

Mesuré sur les fixtures, trois lignes (AIXA 0,3 + AIXA.DE 0,2, même série)
contre deux lignes (AIXA 0,5) :

| grandeur | 3 lignes | 2 lignes fusionnées | écart |
|---|---:|---:|---:|
| σ_p quotidien | 1,9942103388850128 % | 1,9942103388850128 % | **0 (identique au bit)** |
| MCTR du sous-jacent | 2,899767174980492 % | 2,899767174980492 % | **0** |
| part du sous-jacent | 72,70464700834383 % | 72,70464700834384 % | 1 dernier bit |

**Il n'y a donc aucun double comptage à corriger** — c'est la linéarité d'une
somme pondérée, et la crainte initiale du chantier était infondée. Une
contre-épreuve indépendante, menée en parallèle par un autre chemin (rendements
en devises natives, 446 séances, colonnes fusionnées), mesure le même fait :
écart point à point de **1,39e-17** entre la série à 6 colonnes et celle à 5.

**Mais le découpage par ligne masque la concentration.** En production, base
USD :

| lecture | poids | part du risque |
|---|---:|---:|
| ligne AIXA | **11,95 %** | 16,4567 % |
| ligne AIXA.DE | **11,93 %** | 16,4344 % |
| **sous-jacent AIXA.DE (les deux)** | **23,87 %** | **32,89 %** |
| ligne TTAN (la plus lourde) | 23,74 % | 28,9874 % |
| ligne TMDX | 22,24 % | 30,6089 % |

Le sous-jacent AIXA est le **premier contributeur de risque du portefeuille**
alors qu'aucune de ses deux lignes n'atteint la moitié de cette part. Un
lecteur qui trie par poids ou par ligne ne le voit pas. En base EUR, le même
regroupement donne 23,84 % de poids pour **31,07 %** du risque, et TMDX repasse
devant à 30,93 % — l'ordre des deux premiers dépend de la base, l'effet de
masquage non.

D'où **deux axes servis, étiquetés, jamais additionnés entre eux** :
`by_ticker` (par ligne, mêmes clés que `weights`) et `by_quote_ticker` (par
symbole de cotation, donc par sous-jacent). Chacun somme à 100 % du même
risque. Même règle que les trois axes de `/portfolio/summary`, qui découpent le
même euro.

**Contre-épreuve de l'ordre.** La mesure indépendante en devises natives donne
AIXA 0,323 · TMDX 0,309 · TTAN 0,292 · RIO 0,045 · EOG 0,031. Nos deux blocs
l'**encadrent sur les cinq sous-jacents** :

| sous-jacent | bloc USD | natif (témoin) | bloc EUR | encadré ? |
|---|---:|---:|---:|---|
| AIXA (2 lignes) | 32,89 % | 32,3 % | 31,07 % | oui |
| TMDX | 30,61 % | 30,9 % | 30,93 % | oui |
| TTAN | 28,99 % | 29,2 % | 29,96 % | oui |
| RIO | 4,54 % | 4,5 % | 4,06 % | oui |
| EOG | 2,97 % | 3,1 % | 3,98 % | oui |

Le classement est identique dans les trois lectures. La volatilité, en
revanche, ne s'encadre pas : 27,993660 % en natif contre 28,143116 % (USD) et
28,171807 % (EUR) — une série en devises mélangées n'a pas de devise, donc ce
n'est pas une troisième vue de la même grandeur.

---

## 6. Les refus, tous atteignables, tous nommés

| situation | ce qui est servi |
|---|---|
| `portfolio.degraded_reason` non nul (`insufficient_positions`, `insufficient_intersection`, `no_market_value`, `degenerate_covariance`) | `risk_contribution` entièrement `null`, **ligne par ligne**, chaque entrée portant la raison du bloc. `tolerance_relative` reste servie : c'est un paramètre, pas une mesure. |
| ligne sans rendement exploitable (source muette, change absent) | `by_ticker[t].degraded_reason = "absent_from_covariance"`. Sa cause est dans le `degraded_reason` de sa propre ligne de `positions`. |
| groupe de ≥ 2 lignes dont une manque | `by_quote_ticker[q].degraded_reason = "incomplete_group"`. **Distinct** du précédent : servir une somme partielle sous le nom du sous-jacent serait un chiffre plausible et faux. |
| contribution non finie | `"not_measurable"` — et le payload ne porte aucun `NaN`, qui n'est pas du JSON valide. |
| SVD non convergente | `conditioning.degraded_reason = "conditioning_unavailable"`, le reste du bloc vit. |

**Un `0.0` de contribution est une MESURE, jamais une absence.** Mesuré sur une
ligne de variance nulle, poids 0,3 : `marginal_daily_pct = 0.0`,
`contribution_daily_pct = 0.0`, `percent_of_total = 0.0`,
`degraded_reason = null`, et la recomposition ferme. C'est la moitié de la
doctrine `null ≠ 0` qu'on oublie — celle qui interdit de rendre `null` une
mesure qui vaut zéro.

---

## 7. Versionnement

`PORTFOLIO_SHAPE_VERSION` passe **v6 → v7**. Le bump n'est pas documentaire :
cette constante entre dans `build_cache_key` et le payload est caché 7 jours.
Sans lui, tout portefeuille déjà chaud servirait un payload **sans** le bloc
`risk_contribution` jusqu'à expiration, et un front le lirait comme une
absence de mesure — exactement le défaut des PR #18/#19.

`TICKER_VOLATILITY_SHAPE_VERSION` et `TICKER_RISK_METRICS_SHAPE_VERSION` ne
sont **pas** touchées : leurs payloads n'ont pas changé, et bumper l'une
prétendrait que les autres ont changé aussi.

---

## 8. LE DERNIER BIT N'EST PAS PORTABLE — mesuré par la CI, contre ce fichier

**C'est la mesure la plus réutilisable du chantier, et elle a été payée par
cinq tests rouges.** La première version de `tests/test_risk_contribution.py`
épinglait des flottants EXACTS, relevés sur le poste. La CI
(`ubuntu-latest`, Python 3.13, **`numpy==2.5.2` — la même épingle**) en a fait
rougir cinq, et aucun autre test du dépôt :
[run 38062578874](https://github.com/daoudisamy3-droid/finterminal-back/actions/runs/38062578874)
— 5 échecs, 3 374 passés, 1 skippé, 17 désélectionnés.

| grandeur | poste (Windows) | CI (Linux) | écart |
|---|---:|---:|---|
| `Σ part`, fixtures 3 lignes EUR | 99,99999999999999 | **100,0** | 1 ulp |
| `corr(AIXA, AIXA.DE)`, fixtures 3 lignes USD | 1.0 **exactement** | **0,9999999999999998** | 1 ulp |
| plus petite valeur propre, fixtures 3 lignes USD | **+1,9574820459263198e-19** | **−2,578775925769956e-35** | signe ET 16 ordres de grandeur |
| `np.linalg.inv`, fixtures 3 lignes USD | **lève `Singular matrix`** | **ne lève pas** | comportement |
| MCTR groupe vs ligne fusionnée, 3 lignes USD | égaux au bit | 2,899767174980491 vs 2,8997671749804916 | 1 ulp |

Même code, mêmes données, même version de numpy : c'est le **LAPACK du wheel**
qui diffère, et sur une matrice de rang incomplet le dernier bit de toute
décomposition est du bruit dont la valeur dépend de la machine.

**Ce que ça change pour les conclusions du chantier : rien ne s'affaiblit, deux
choses se renforcent.**

- §4 disait « `inv` lève en dollar et pas en euro ». C'est **plus fort** : il
  lève ou non **pour le MÊME bloc selon la machine**. Une variante qui
  inverserait échouerait bruyamment sur un poste et silencieusement sur un
  autre, pour le même portefeuille. **Un `try/except LinAlgError` est donc un
  faux vert**, et c'est le RANG qu'il faut lire — il vaut 2 sur 3 et 5 sur 6
  partout.
- §4 disait aussi « la plus petite valeur propre est négative trois fois sur
  quatre ». C'est **plus juste de dire que son signe est arbitraire** : du
  bruit autour de zéro. Elle est servie telle quelle, et c'est le RAPPORT à la
  plus grande qui dit la dégénérescence — mesuré de 1e-32 à 8,5e-17, là où la
  plus petite valeur propre d'un bloc de **rang plein** vaut **0,374** fois la
  plus grande. Douze ordres de grandeur séparent les deux régimes.

**Ce que le dépôt savait déjà, et que ce chantier a dû réapprendre.**
`docs/benchmark-isdw-composition.md` §6 a mesuré le 2026-10-04 des poids
sectoriels qui somment à `1.000000004` et conclut : « un invariant écrit sur
l'égalité exacte aurait échoué sur la vraie donnée ». La leçon vaut une fois de
plus, et sous une forme plus vicieuse : là-bas l'égalité exacte échouait sur
**toutes** les machines, donc tout de suite ; ici elle passait sur celle du
développeur. **Une épingle de dernier bit est verte jusqu'à ce qu'elle change
de machine.**

### Les bornes posées, toutes mesurées des DEUX côtés

Aucune n'a été élargie jusqu'à ce que ça passe. Chacune a un majorant
STRUCTUREL (l'erreur d'arrondi que l'opération peut produire) et un pire écart
RÉELLEMENT mesuré, qui lui est inférieur.

| borne | sur quoi | majorant structurel | pire écart mesuré | marge |
|---|---|---|---:|---:|
| `8 · eps` (1,78e-15) | `recomposition.gap_relative` | somme de `n ≤ 6` flottants ⇒ ~6 eps | 1,13 eps (−2,504946e-16, production USD) | ×7 |
| `100 · 8 · eps` (1,78e-13) | `sum_percent_of_total_gap` | la même, portée à l'échelle du champ (points de %) | 0,64 eps (−1,421085e-14) | ×12,5 |
| `4 · eps` (8,88e-16) | `│corr − 1│` hors diagonale | `cov/(√cov·√cov)` ⇒ 3 arrondis | 1,00 eps (0,9999999999999998, CI) | ×4 |
| `4 · eps` (8,88e-16) | fusion de deux colonnes identiques | ratio de sommes ⇒ ~3 eps | 0,88 eps (1,955e-16, part du groupe, USD) | ×4,5 |
| `1e-12` | `λ_min / λ_max` | — | 8,5e-17 (fixtures USD), 2,6e-19 (production USD) | ×10⁴, et ×10¹² sous le rang plein (0,374) |
| `1e-6` | `max│inv@cov − I│` au-dessus duquel l'inverse est du bruit | — | inverse CORRECT 2,84e-19 et 2,22e-16 ; inverse de matrice singulière 0,0615 et 1,18 | 10 ordres au-dessus du correct, 5 sous le faux |
| `1e-12` (SERVI) | `RECOMPOSITION_TOLERANCE_RELATIVE` | — | 2,504946e-16 | ×4 000 |

### Ce qui n'a PAS été épinglé, et pourquoi

Trois faits de ce document sont des **mesures datées**, pas des invariants, et
aucun test ne les épingle : lesquels des six blocs ferment exactement, quelle
valeur prend la plus petite valeur propre, et si `inv` lève. Les épingler, à
quelque tolérance que ce soit, reviendrait à épingler une propriété du LAPACK
installé. Ils sont ici, datés, avec la plateforme qui les a produits.

**Les cinq tests ont tous été GARDÉS.** Ce qu'ils prouvent est vrai ; c'est
leur manière de l'épingler qui était fausse. Un test supprimé pour faire verdir
une CI coûte plus cher que le flottant qu'il poursuivait.
