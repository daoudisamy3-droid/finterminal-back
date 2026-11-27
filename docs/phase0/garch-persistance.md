# D36-0 — un GARCH collé à sa borne : quelle garde, et la prévision reste-t-elle servable ?

Protocole écrit et poussé **avant** la lecture des résultats (2026-11-27, ~03:45 UTC).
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
