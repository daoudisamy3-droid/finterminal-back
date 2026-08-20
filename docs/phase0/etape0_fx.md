# Étape 0 — mesure FX (chantier 8, module risque v2)

Mesure bloquante demandée avant toute ligne de code : la Phase 0 n'avait pas couvert
le change. Mesures du **2026-08-19** (dernière séance close), fenêtre 5 ans
`2021-08-19 → 2026-08-19`, contre les sources réelles. Lecture seule.

---

## Verdict

# GO — aucune position ne tombe sur le critère FX

Les quatre positions ouvertes du Portfolio Tracker ont **au moins 1 252 séances
convertibles en USD**, contre les 1 000 exigées pour le bloc GARCH. La série ECB ne
crée **aucun trou** : zéro séance XETRA d'AIXA.DE sans taux de référence publié.

La conversion USD ne coûte donc **aucune** séance. Ce qui coûte des séances, ce sont
les calendriers boursiers (US contre XETRA), déjà mesuré en Phase 0 §4.6.

---

## 1. Source

**Taux de référence ECB, série `EXR.D.USD.EUR.SP00.A`** (quotidien, USD par EUR).

```
https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A
  ?startPeriod=2021-08-19&endPeriod=2026-08-19
```

Gratuit, sans clé, SDMX-JSON — même protocole que les six séries macro déjà servies
par `EcbClient`. Le parseur de périodes existant (`parse_ecb_period`) gère déjà
l'étiquette quotidienne `YYYY-MM-DD`.

| | |
|---|---|
| Observations | **1 281** |
| Première / dernière | 2021-08-19 / 2026-08-19 |
| Observations de week-end | **0** |
| Taux min / max | 0,9565 / 1,1974 |

Le choix de l'ECB contre le spot `EURUSD=X` de yfinance est un choix de
**déterminisme** : le fixing est figé une fois publié, alors que la barre yfinance du
jour bouge entre deux requêtes (Phase 0 §4.3). Un chiffre de risque doit être
reproductible. Le prix de ce choix est mesuré au §4.

## 2. Trous — la série ECB n'en crée aucun

| | séances |
|---|---|
| Séances XETRA d'AIXA.DE sur la fenêtre | 1 273 |
| **Séances XETRA sans taux ECB** | **0** |
| Jours ECB sans séance XETRA | 8 |

Les 8 jours ECB sans cotation AIXA sont **24 et 31 décembre** (2021, 2024, 2025 —
jours ouvrés TARGET, XETRA fermé), plus `2026-07-31` et `2026-08-19`, qui sont des
trous de la **série de prix**, pas du change. Aucune conséquence : on convertit des
séances boursières, pas des jours de fixing.

Le résultat n'est pas un hasard de fenêtre : XETRA suit le calendrier TARGET, sur
lequel l'ECB publie. L'inclusion est structurelle, pas conjoncturelle — mais elle est
mesurée, pas supposée, et la règle « jour sans taux → rendement `null` → séance
exclue » reste câblée pour le jour où elle servira.

## 3. Sessions convertibles et intersections

Positions lues sur la prod (`GET /api/v1/portfolio/summary`), aucun ticker en dur.

| position | cotation | devise | séances brutes | **convertibles** | rendements |
|---|---|---|---|---|---|
| RIO | RIO | USD | 1 254 | **1 254** | 1 253 |
| AIXA | AIXA.DE | EUR | 1 274 | **1 274** | 1 273 |
| EOG | EOG | USD | 1 254 | **1 254** | 1 253 |
| VOXR | VOXR | USD | 1 253 | **1 253** | 1 252 |

Seuil GARCH `min_sessions = 1000` : **les quatre passent**, avec 25 % de marge.
Aucune position ne sort en `null` sur ce critère aujourd'hui.

Sessions intersectées **par paire**, après conversion USD :

| | RIO | AIXA | EOG | VOXR |
|---|---|---|---|---|
| **RIO** | — | 1 235 | 1 253 | 1 252 |
| **AIXA** | 1 235 | — | 1 235 | 1 234 |
| **EOG** | 1 253 | 1 235 | — | 1 252 |
| **VOXR** | 1 252 | 1 234 | 1 252 | — |

Intersection des quatre : **1 234 séances** (union 1 291, soit 57 dates perdues à
l'alignement, 4,4 %). Le clivage est US/XETRA : toute paire contenant AIXA perd ~18
séances de plus.

**Seuil du bloc portefeuille : `n_sessions < 250` → bloc entier `null`.** La valeur
mesurée est 1 234, soit **4,9×** le seuil. 250 séances ≈ un an de cotation : en
dessous, une matrice de covariance 4×4 estimée sur moins d'un an de données ne porte
plus d'information de régime. Le seuil est confirmé tel que proposé — il n'est pas
atteint aujourd'hui et sert de garde-fou pour une position récemment ouverte.

## 4. L'écart de fixing — approximation assumée, mesurée

Le taux de référence ECB est arrêté à la **concertation de 14:15 CET** et publié vers
16:00 CET. La clôture XETRA est à 17:30 CET, la clôture US à 22:00 CET (heure d'été).
Le rendement USD d'AIXA associe donc une clôture de 17:30 à un change de 14:15 du
**même jour** — le décalage est constant d'un jour sur l'autre, mais il est réel.

Magnitude mesurée sur les 1 271 rendements communs, conversion ECB contre conversion
par la clôture du spot `EURUSD=X` (~23:00 CET, alignée sur les US) :

| écart sur le rendement quotidien | valeur |
|---|---|
| moyenne absolue | **32,4 bp** |
| médiane absolue | 25,2 bp |
| p95 absolu | 87,6 bp |
| maximum absolu | 272,6 bp |
| écart-type | 44,4 bp |

| | vol annualisée AIXA (USD) |
|---|---|
| conversion ECB | **53,50 %** |
| conversion spot US-alignée | **52,87 %** |
| écart | **+0,64 point** (+1,2 % relatif) |

Corrélation entre les deux séries de rendements : **0,9913**.

Lecture honnête : sur **un jour donné**, l'écart peut atteindre 2,7 % — ce n'est pas
du bruit. Sur la **statistique de risque**, qui est ce que l'endpoint sert, il vaut
+0,64 point de volatilité annualisée sur la seule ligne EUR du portefeuille. C'est le
prix du déterminisme, il est payé en connaissance de cause et il est écrit dans le
rapport comme dans `CLAUDE.md`. Il n'est pas masqué et il n'est pas corrigé : une
correction demanderait un change intraday aligné sur chaque bourse, c'est-à-dire une
source payante et un chantier à part.

## 5. Conséquences pour l'implémentation

1. Conversion **avant** calcul du rendement : `close_USD = close_EUR × taux_ECB(jour)`.
   Jamais de conversion d'un rendement déjà calculé.
2. Jour sans taux → `null` → séance exclue de l'intersection. **Aucune
   interpolation, aucun report du taux de la veille.** Zéro cas sur la fenêtre
   mesurée ; la règle existe pour le jour où il y en aura un.
3. Une clôture `NaN` de la source de prix est traitée comme une séance absente — le
   cas s'est produit sur AIXA.DE au cours de cette mesure même (`2026-08-19` présent
   au premier appel, `NaN` au second, à quelques minutes d'écart). Même famille que
   la barre partielle de la Phase 0 §4.3.
4. `min_sessions = 1000` sur le bloc GARCH et `250` sur le bloc portefeuille sont
   tous deux confirmés par la mesure, avec 25 % et 390 % de marge.

---

*Mesures reproductibles : scripts de mesure et sorties JSON brutes conservés hors
dépôt (`etape0_fx_measure.py`, `etape0_fixing_gap.py`). Aucune donnée synthétique.*
