# D36-0 — un GARCH collé à sa borne : quelle garde, et la prévision reste-t-elle servable ?

Protocole écrit et poussé **avant** la lecture des résultats (`5ba10b8`, 2026-11-27
à 03:30:44 UTC ; gel lu à 03:31:49 UTC). Les §1 à §4 n'ont pas changé depuis ; le
§5 est écrit après la lecture.
Mesure : `python -m scripts.measure_garch_persistance --fetch` (lit Yahoo et la
BCE depuis le pilote, fige les clôtures dans `docs/phase0/garch-persistance-brut.json`),
puis `python -m scripts.measure_garch_persistance` (relit le gel, écrit
`docs/phase0/garch-persistance-mesure.md`). Aucune ligne dans `app/`.

## 1. Le symptôme

`portfolio_risk` (`as_of` 2026-11-25) sert sur `AIXA` / `AIXA.DE` (série en USD,
1 273 rendements) `alpha` 0,006739, `beta` 0,993261, **`persistence`
0,9999999999043**, `unconditional_annualized_pct` **160 412,13**, une prévision
H+1 de **75,50 %** contre **54,21 %** d'empirique, et `degraded_reason: null`.
La garde `alpha + beta < 1` strict (`passes_parameter_guards`) laisse passer un
ajustement à 1e-10 de la borne, où `omega / (1 − alpha − beta)` n'a plus de sens.
EOG, au même appel : `persistence` 0,98918, inconditionnelle 32,35 % pour 32,11 %
d'empirique — une persistance **réelle** (`phase0_risque_v2.md` §5.3 : ne pas
écrêter à 1).

## 2. La règle candidate, fixée d'avance (règle H, « demi-vie »)

Un choc sur la variance s'amortit de moitié en `h = ln 0,5 / ln(alpha + beta)`
séances. **Un ajustement est dégénéré quand `h` dépasse le nombre de rendements
`n` sur lequel il a été estimé** — soit `alpha + beta > 0,5^(1/n)`
(0,999447 à `n` = 1 254 ; 0,999307 à `n` = 1 000, le plancher
`MIN_SESSIONS_GARCH`).

Pourquoi cette borne et pas une autre : la variance de long terme n'est
identifiée que si l'échantillon a vu la variance y revenir. Une demi-vie plus
longue que la fenêtre veut dire que l'échantillon n'a jamais observé ce retour :
le niveau inconditionnel est alors extrapolé, pas estimé. La borne dépend de `n`
et de rien d'autre ; elle n'est pas lue sur les données du panel.

Règle comparée (information seulement, elle ne décide rien) : le rapport
inconditionnelle / empirique hors de `[0,5 ; 2]`.

## 3. Le panel, choisi par une règle

- les lignes du portefeuille par leur symbole de cotation : `RIO`, `AIXA.DE`,
  `EOG`, `TMDX`, `TTAN` ;
- la watchlist (`watchlist`, 2026-11-27) : `NAVN`, `6525.T`, `RS`, `MPWR`, `KEX`, `ARDX` ;
- les **deux premiers** pairs servis par `ticker_peers` pour chaque ligne :
  `BGL`, `GMTL` (RIO) ; `ELG.DE`, `WAF.DE` (AIXA.DE) ; `OXY`, `FANG` (EOG) ;
  `AXGN`, `ITGR` (TMDX) ; `ACIW`, `AGYS` (TTAN).

Deux vues : la **devise de cotation** (celle de `ticker_volatility`) pour tous,
et **l'USD au fixing BCE** (celle de `portfolio_risk`) pour les cotations en
euros. Le yen de `6525.T` n'a pas de vue USD (le bloc portefeuille ne convertit
que l'euro).

Cinq origines par série, pour voir plus d'un ajustement par titre : la fenêtre
entière, puis amputée de ses 63, 126, 189 et 252 derniers rendements. Une
fenêtre sous 1 000 rendements n'est pas ajustée (`insufficient_history`, comme
l'application).

L'ajustement est **celui de `fit_garch`** (même `arch_model`, mêmes options,
rendements simples ×100), lu SANS les gardes pour voir les paramètres bruts, et
la décision actuelle de `fit_garch` est relevée à côté.

## 4. Les critères, fixés d'avance

- **C1 — la cible.** `AIXA.DE` en USD, fenêtre entière, est marquée par la règle H.
- **C2 — les persistances réelles restent.** Aucun ajustement avec
  `alpha + beta ≤ 0,995` n'est marqué (EOG et ses pairs passent).
- **C3 — la règle sépare.** Parmi les ajustements servis aujourd'hui et NON
  marqués par H, au moins **95 %** ont une inconditionnelle entre 0,5 et 2 fois
  l'empirique de la même fenêtre ; et parmi les ajustements marqués, **aucun**
  n'a une inconditionnelle dans cette bande. Chaque exception est nommée.
- **C4 — la prévision H+1 d'un ajustement marqué.** Elle n'est servable que si,
  pour **chaque** ajustement marqué, elle reste à ±25 % de la prévision
  RiskMetrics (moyenne mobile exponentielle, λ = 0,94, J.P. Morgan/Reuters,
  *RiskMetrics — Technical Document*, 4e éd., 1996) sur la même série. Sinon le
  bloc entier part en `null` avec `degenerate_fit`, comme aujourd'hui pour une
  garde qui tombe. La même comparaison est rendue pour les ajustements non
  marqués, à titre de repère.

**Décision écrite d'avance.** C1, C2 et C3 passent → D36-1 code la règle H dans
`passes_parameter_guards` (avec `n`). C4 passe → seule l'inconditionnelle part
en `null` ; C4 tombe → tout le bloc du titre part en `degenerate_fit`. Une
règle qui tombe sur C1, C2 ou C3 n'est pas réécrite après lecture : D36 passe
en `BLOQUÉ` avec ce qui a été vu.

## 5. Résultats (après lecture) — `docs/phase0/garch-persistance-mesure.md`

Gel : 21 séries sur 21 lues, clôtures jusqu'au 2026-11-26. 120 fenêtres, **90
ajustées**, 30 sous 1 000 rendements (`TTAN`, `NAVN`, `6525.T`, `BGL`, `GMTL`,
`ITGR` — ce dernier ne rend que 85 séances chez Yahoo). Aucun fit en échec.

| critère | résultat |
|---|---|
| C1 — la cible | **passe** : `AIXA.DE` en USD, `alpha + beta` 0,999999999959 pour une borne H de 0,999456 ; inconditionnelle 245 175 % pour 55,47 % d'empirique |
| C2 — persistances réelles | **passe** : aucune fenêtre ≤ 0,995 marquée ; EOG (0,9876 à 0,9893), OXY (0,9939 à 0,9947), WAF.DE (0,9851 à 0,9908) gardés |
| C3 — séparation | **passe** : 85 sur 85 non marquées servies dans la bande `[0,5 ; 2]` (rapport 0,906 à 1,162) ; 0 marquée dans la bande |
| C4 — H+1 d'une marquée | **tombe** : 2 sur 2 hors ±25 % de RiskMetrics (75,50 % contre 101,36 % en USD, rapport 0,745 ; 75,30 % contre 102,42 % en cotation, 0,735) |

**Décision, telle qu'écrite au §4** : la règle H est retenue ; C4 tombe, donc un
ajustement marqué met **tout** le bloc du titre en `null` avec `degenerate_fit` —
pas seulement l'inconditionnelle. C'est déjà ce que sert `ticker_volatility` sur
la vue en euros du même titre (`alpha + beta` arrondi à 1, garde stricte tombée),
donc les deux vues disent enfin la même chose.

Ce que la mesure dit aussi, sans rien décider :

- **Le panel est mince là où ça compte** : 2 fenêtres marquées, toutes deux
  `AIXA.DE` à la fenêtre entière. C3 est vrai, mais la séparation n'est vue
  que sur un titre. Aucune fenêtre ne tombe entre 0,995 et la borne H sauf
  `AXGN` −126 (0,99858, demi-vie 486 séances, déjà refusée par `fit_garch` sur
  une autre garde) : la zone grise est presque vide, ce qui rend la règle
  facile à appliquer mais peu éprouvée près de sa borne.
- **L'ajustement d'AIXA est instable, pas seulement collé** : 0,9843 à 63
  séances près, 0,6730 à 189 séances près. Le passage à la borne vient des
  trois derniers mois (clôture de 39,67 € au plus haut à 25,51 € le
  2026-11-25) : un changement de régime que le GARCH(1,1) lit comme une
  persistance infinie.
- **C4 est un test faible** : 15 des 88 fenêtres non marquées sont elles aussi
  hors ±25 % de RiskMetrics. Le refus de la prévision H+1 repose donc sur la
  règle écrite d'avance (« une garde tombe, tout le bloc part »), pas sur une
  preuve que la prévision est fausse. Elle n'est pas fabriquée pour autant :
  servir 75,50 % sous un modèle dont la variance de long terme est infinie
  serait servir un chiffre dont personne ne peut dire ce qu'il suppose.

## 6. Ce que D36-1 code

`passes_parameter_guards(omega, alpha, beta, n)` : ajouter
`alpha + beta <= 0,5 ** (1 / n)` (demi-vie d'un choc au plus égale à la fenêtre),
`n` = le nombre de rendements ajustés. Rien d'autre ne bouge : la raison reste
`degenerate_fit`, la forme du payload est inchangée, le bloc du titre part en
`null` entier. Tests : `AIXA.DE` USD tiré du gel (marquée), `EOG` (gardée).
Le cache `risk` (`PORTFOLIO_SHAPE_VERSION` et clé de `ticker_volatility`) se
relit pour qu'un ancien ajustement ne reste pas servi.
