# R50-0 — la fourchette autour du simulateur : quelle loi, quelle volatilité

Arbitrage `#418`, réponse de Daoudi le 2026-11-20 : **option B**. Une fourchette
autour de `goal_simulator`, le rendement et le versement SAISIS par lui, la
volatilité du portefeuille mesurée et datée, **jamais le rendement passé**
(écarté sur mesure dans `#418` : ±42 points par an d'incertitude).

Deux questions restaient ouvertes avant toute ligne dans `app/` :

1. **la loi** : une loi normale (log-normale mensuelle, un seul paramètre σ, déjà
   servi par `portfolio_risk`) suffit-elle, ou faut-il rejouer les vraies séances
   du portefeuille (queues épaisses, dépendance à l'intérieur du mois) ?
2. **la volatilité** : la σ servie bouge-t-elle assez, dans le temps ou avec les
   poids, pour que la fourchette ne veuille rien dire à une seule σ ?

Rejouer : `python -m scripts.measure_projection_versements` (relit
`docs/phase0/projection-versements-brut.json`, aucun réseau, aucune base).

## Protocole — fixé et poussé AVANT tout calcul

### §1 Les données

- Clôtures `1day` sur 3 ans de RIO, AIXA.DE, EOG, TMDX, TTAN et EURUSD=X, lues
  par l'outil MCP `ticker_ohlcv` le 2026-11-20 vers 08:05 UTC, figées par
  `--freeze` (date, clôture).
- Poids : `portfolio_eur.weights` de `portfolio_risk` (`as_of` 2026-11-19),
  **regroupés par sous-jacent** (AIXA et AIXA.DE ensemble : leur corrélation est
  1 au douzième chiffre). Valeur de départ : 319 €, celle de `#418`.
- Série du portefeuille : dates communes aux cinq titres ET au change ; clôtures
  USD converties en euros au change EURUSD=X de la même date ; rendements simples
  quotidiens ; rendement du portefeuille = Σ wᵢ·rᵢ, poids fixes.
- Fenêtre principale : celle de `portfolio_risk`, du 2024-12-13 au 2026-11-18.

**C0 (contrôle, sinon la mesure ne vaut rien)** : la σ annualisée (écart-type
d'échantillon × √252) de cette série tombe à **±1 point** de la σ servie,
**29,58 %**. L'écart attendu vient du change : EURUSD=X est un spot, la route
prend le fixing BCE.

### §2 Les deux lois, mêmes paramètres

36 mois, 150 € versés en fin de mois, départ 319 €, taux annuels saisis 0 %, 7 %
et 20 %, **100 000 tirages, graine 20261120**.

- **N (normale)** : rendement mensuel log-normal d'écart-type s = σ/√12,
  centré pour que l'espérance du facteur mensuel vaille (1+a)^(1/12) — la
  convention « effective » de `goal_simulator`.
- **R (rejeu)** : les blocs de **21 séances consécutives** glissants de la série
  du portefeuille ; chaque bloc donne un facteur mensuel g = Π(1+r) ; les
  facteurs sont multipliés par une constante qui ramène leur moyenne à
  (1+a)^(1/12) (le rendement passé est RETIRÉ, la forme gardée) ; chaque mois
  tire un bloc au hasard, avec remise.

Sorties par loi et par taux : 10ᵉ centile, médiane, 90ᵉ centile de la valeur à
36 mois, et la probabilité de finir sous le versé (319 + 36 × 150 = 5 719 €).

**C1** : N et R sont **équivalentes** si, aux trois taux, le 10ᵉ centile, la
médiane et le 90ᵉ centile de R tombent à ±5 % de ceux de N, et la probabilité de
finir sous le versé à ±3 points. Équivalentes → **la loi normale est retenue**
(un seul paramètre, la σ déjà servie). Sinon → **le rejeu est retenu**, et la
route devra lire la série du portefeuille.

### §3 La stabilité de σ

- **S1, dans le temps** : σ annualisée sur des fenêtres glissantes de 126
  séances (≈ 6 mois) de la série principale ; min, max, dernière ; et les deux
  moitiés de la fenêtre.
- **S1b, témoin plus long** (hors critère) : la même chose sur 3 ans sans TTAN
  (introduite le 2024-12-12), poids des quatre autres renormalisés.
- **S2, avec les poids** : σ sur la fenêtre principale à poids égaux, en
  retirant chaque sous-jacent tour à tour, et sur 10 000 poids tirés uniformément
  dans le simplexe (Dirichlet(1), graine 20261120) : 5ᵉ, 50ᵉ, 95ᵉ centiles.
- **S3, ce que ça coûte** : la fourchette N à 7 % recalculée aux σ min et max de
  S1.

**C2** : σ est **stable dans le temps** si toutes les σ glissantes de S1 tombent
à ±20 % (relatif) de la σ de la fenêtre principale. Stable → la fourchette se
sert à une σ, datée, sa fenêtre nommée. Instable → la fourchette se sert à la σ
du jour ET sa sensibilité (S3) est servie à côté ; jamais une σ choisie au
jugé.

S2 n'a pas de critère : les poids changeront avec chaque versement, et c'est ce
que la route doit DIRE (« volatilité de la composition du jour »), pas
corriger.

## Résultats

*(écrits après le calcul, sous ce protocole)*
