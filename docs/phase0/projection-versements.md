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

## Résultats — 2026-11-20, sous ce protocole

Sortie complète : `docs/phase0/projection-versements.json`. Les clôtures figées
pèsent 6 séries (753, 486, 753, 753, 761 et 780 séances).

### C0 — passe

474 rendements, du 2024-12-13 au 2026-11-18 : exactement la fenêtre et le compte
de `portfolio_risk`. σ reconstruite **29,89 %** contre **29,58 %** servie, écart
**+0,32 point** (borne 1 point) : le spot EURUSD=X à la place du fixing BCE.

### C1 — les deux lois ne sont PAS équivalentes : le rejeu est retenu

| taux saisi | simulateur actuel | loi | 1 cas sur 10 sous | médiane | 1 cas sur 10 au-dessus | sous le versé |
|---|---|---|---|---|---|---|
| 0 % | 5 719 € | normale | 3 759 € | 5 419 € | 8 038 € | 57,3 % |
| | | rejeu | 3 985 € (+6,0 %) | 5 471 € (+1,0 %) | 7 769 € (−3,4 %) | 56,7 % (−0,6 pt) |
| 7 % | 6 361 € | normale | 4 126 € | 6 014 € | 9 010 € | 43,5 % |
| | | rejeu | 4 382 € (+6,2 %) | 6 074 € (+1,0 %) | 8 703 € (−3,4 %) | 41,1 % (−2,4 pt) |
| 20 % | 7 684 € | normale | 4 872 € | 7 231 € | 11 024 € | 22,7 % |
| | | rejeu | 5 191 € (+6,6 %) | 7 314 € (+1,1 %) | 10 640 € (−3,5 %) | 18,3 % (**−4,3 pt**) |

Le 10ᵉ centile sort de la borne de 5 % aux trois taux, et la probabilité de
finir sous le versé de la borne de 3 points à 20 %. **Règle du protocole : le
rejeu est retenu.**

**Ce qui fait l'écart n'est PAS la queue épaisse.** Les séances en ont une
(kurtosis en excès **2,84**, asymétrie 0,09), mais à l'échelle du mois c'est la
**largeur** qui diffère : l'écart-type du logarithme d'un bloc de 21 séances vaut
**7,59 %**, quand la normale prend σ/√12 = **8,63 %**. Les séances d'un même
mois se compensent un peu (dépendance négative), et la normale, qui suppose des
séances indépendantes, l'ignore. D'où une fourchette du rejeu plus ÉTROITE des
deux côtés, et un 10ᵉ centile plus haut.

**Réserve, écrite et non tranchée ici** : les 454 blocs glissants ne contiennent
qu'environ **22 mois indépendants**. L'erreur-type d'un écart-type estimé sur
22 observations est de l'ordre de 15 % ; l'écart mesuré (−12 %) est donc dans
le bruit de sa propre estimation. Le protocole ne prévoyait pas de test du
rapport de variance, et il n'en est pas ajouté après coup. Conséquence pour le
code : **le rejeu est la fourchette servie, la normale est servie à côté comme
TÉMOIN**, avec son écart — l'idiome de `goal_simulator` et de son témoin Exceljet.
Le rejeu ne coûte presque rien : `portfolio_risk` construit déjà cette série
(poids du jour, séances intersectées, euros) pour sa VaR historique.

### C2 — σ n'est PAS stable dans le temps

Sur 349 fenêtres glissantes de 126 séances : de **23,21 %** (fenêtre finissant le
2025-11-11) à **33,87 %** (finissant le 2025-06-27), la dernière à 28,95 %. Le
bas sort de la borne : **−22,4 %** contre ±20 %. Les deux moitiés de la fenêtre,
elles, se ressemblent (30,09 % et 29,76 %). Témoin sur 3 ans sans TTAN
(738 séances depuis le 2023-11-21) : σ 31,40 %, glissante de 25,51 % à 36,46 %.

**Règle du protocole : la fourchette se sert avec sa sensibilité.** Ce qu'elle
coûte (S3, normale à 7 %) :

| σ | 1 cas sur 10 sous | médiane | 1 cas sur 10 au-dessus | sous le versé |
|---|---|---|---|---|
| 23,21 % (la plus basse) | 4 566 € | 6 149 € | 8 413 € | 38,1 % |
| 29,89 % (la fenêtre) | 4 126 € | 6 014 € | 9 010 € | 43,5 % |
| 33,87 % (la plus haute) | 3 881 € | 5 919 € | 9 363 € | 46,1 % |

Le 10ᵉ centile bouge de −6 % à +11 %, la probabilité de finir sous le versé de
38 % à 46 %. C'est du même ordre que l'écart entre les deux lois : ni l'un ni
l'autre ne se cache.

### S2 — la composition pèse plus que le temps

Même fenêtre, poids différents : poids égaux **26,14 %** ; sans TMDX 28,29 %,
sans RIO 32,92 %, sans AIXA.DE 32,81 %, sans TTAN 32,16 %, **sans EOG 34,82 %** ;
10 000 poids tirés au hasard : **22,38 %** (5ᵉ centile), 30,05 % (médiane),
**43,05 %** (95ᵉ). σ de chaque ligne seule : RIO 28,84 %, EOG 30,95 %, TTAN
58,04 %, TMDX 63,59 %, AIXA.DE 64,45 %.

Chaque versement déplace les poids : la fourchette est celle de **la composition
du jour**, et doit le dire. Elle ne prévoit pas ce que deviendra le portefeuille.

## Ce que R50-1 en reprend

1. **La fourchette se calcule par rejeu** des blocs de 21 séances de la série
   que `portfolio_risk` construit déjà (poids du jour, séances intersectées,
   euros), recentrés sur le taux SAISI : le rendement passé n'entre jamais.
2. **La normale à la σ servie est le témoin**, avec l'écart au rejeu.
3. **La sensibilité est servie** : la fourchette aux σ glissantes (126 séances)
   la plus basse et la plus haute, avec les dates de leurs fenêtres.
4. **Les libellés disent** : composition du jour, fenêtre de séances datée,
   hypothèse de rendement saisie — jamais une prévision.
5. Le versement reste une saisie (cible ou rythme réel), le départ la valeur du
   portefeuille ; 10ᵉ centile, médiane, 90ᵉ, probabilité de finir sous le versé.
