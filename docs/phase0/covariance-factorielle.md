# Lot 14-0 — La covariance factorielle B·F·Bᵀ + D contre la VaR du lot 5

Le lot 14 (`docs/lots-14-29.md`) demande deux choses : les expositions de style
du portefeuille (« est-il en fait un pari momentum ? ») et une seconde
covariance, **B·F·Bᵀ + D**, à confronter à la VaR historique du lot 5. La file
exige de trancher d'abord : **fusion ou non avec R49**, et ne rien coder qui
contourne le refus de R49. Cette Phase 0 tranche les deux.

    python -m scripts.measure_covariance_factorielle --fetch   # relit les sources, écrit le gel
    python -m scripts.measure_covariance_factorielle           # rejoue sur le gel, sans réseau

Gel : `docs/phase0/covariance-factorielle-gel.json`. Sortie :
`docs/phase0/covariance-factorielle.json`. Codes : 0 mesure faite, 3 gel absent
ou source muette (rien d'écrit). Les fonctions de lecture et d'alignement sont
celles de R49 (`scripts/measure_fama_french_expositions.py`), importées.

## 1. Fusion avec R49 : oui pour les expositions, non pour la covariance

Tranché sur les textes, sans mesure :

- **Les expositions du lot 14 SONT R49.** Même régression (six facteurs French,
  marché, taille, valeur, rentabilité, investissement, momentum), mêmes
  données, même question. Daoudi a fixé à `#416` (option **B**) ce qui s'en
  sert : les expositions seules, jamais d'alpha, les deux familles côte à côte.
  R49-0 a refusé de les servir (famille Développés à 0,353 pour 0,30). Les
  servir sous le nom « lot 14 », par titre ou par portefeuille, serait
  contourner ce refus. **Cette moitié du lot 14 fusionne dans R49** et se
  livre le jour où `fenetre_retenue` de R49 n'est plus `null`.
- **La covariance B·F·Bᵀ + D n'est pas dans R49**, qui ne sert aucune
  covariance. C'est le seul objet propre au lot 14, et le seul que mesure la
  suite de ce document.
- **linearmodels n'entre pas.** `TradedFactorModel` estime des primes de
  risque par GMM, que rien ici ne sert ; les pentes et les résidus d'une
  régression par titre sont des moindres carrés, que R49 calcule déjà en
  numpy. Le texte d'origine le subordonnait à la Phase 0 : elle n'en a pas
  besoin.

## 2. Protocole de la covariance, fixé AVANT la lecture des résultats

**Entrées.**

- Poids : `portfolio_risk` (MCP, `as_of` 2026-11-30, bloc USD, clôture), AIXA
  et AIXA.DE réunies (même sous-jacent) : TMDX 28,18 %, TTAN 24,81 %,
  AIXA.DE 17,79 %, EOG 16,90 %, RIO 12,32 %. Poids du jour appliqués en
  arrière, comme la VaR du lot 5.
- Rendements par titre : clôtures ajustées en USD, séances communes aux cinq
  titres, AIXA.DE au cours EUR/USD de la même source — la règle de R49.
- Facteurs : les quatre fichiers quotidiens de R49 (familles **US** et
  **Développés**), cumulés sur la période de chaque rendement.

**Modèle, à chaque date.** Sur une fenêtre de rendements excédentaires
(rendement − `RF`) : par titre, moindres carrés sur les six facteurs + une
constante → ligne de **B** (5 × 6) et variance résiduelle (ddl n − 7) sur la
diagonale de **D**. **F** = covariance empirique des six facteurs sur la même
fenêtre. Σ_F = B·F·Bᵀ + D, σ_F = √(wᵀ Σ_F w), VaR 95 % = 1,645 σ_F (loi
normale de moyenne nulle, la convention de `parametric_var_pct` du lot 5).

**Comparateurs, mêmes séances.** (a) covariance empirique des cinq titres,
même formule normale — c'est le `parametric_var_pct` du lot 5 ; (b) VaR
historique (statistique d'ordre), la VaR servie du lot 5.

**Contrôle après coup.** Fenêtre glissante de **189** séances (celle du
contrôle du lot 5), VaR du lendemain, exception = perte strictement au-dessus.
Tous les jours couverts par les facteurs après les 189 premiers. Kupiec sur
le taux d'exceptions.

**Critères, écrits d'avance :**

- **K1 — elle tient au contrôle** : Kupiec p ≥ 0,05 pour la VaR factorielle,
  **dans les deux familles**.
- **K2 — les familles s'accordent** : à la dernière date, sur toutes les
  séances communes, |VaR_US − VaR_Dév| / VaR_empirique ≤ **10 %**. Au-delà,
  servir l'une serait choisir la famille, ce que `#416` exclut.
- **K3 — elle dit autre chose que le lot 5** : à la dernière date,
  |σ_F / σ_empirique − 1| ≥ **10 %** dans au moins une famille. En dessous, la
  « seconde covariance » redonne le chiffre que `portfolio_risk` sert déjà
  (`parametric_var_pct`) : rien à ajouter. Ce qu'elle apporterait d'autre — la
  part du risque par facteur — est une exposition, donc R49.

**Règle de décision** : 14-1 (une route qui sert la covariance factorielle)
ne s'ouvre que si K1, K2 et K3 passent. K3 seul en échec → le lot 14 est clos
sans code, sa moitié « expositions » vit dans R49. K1 ou K2 en échec → `BLOQUÉ`
avec la mesure.

**Annexes, sans critère** : la part de la variance du portefeuille portée par
les covariances résiduelles hors diagonale, que D jette (c'est l'écart exact
entre Σ_F et la covariance empirique en échantillon) ; R² par titre ;
dernière date des facteurs et retard à la lecture.

## 3. Résultats — lecture du 2026-12-01 à 02:06 UTC

**Sources.** La bibliothèque French a publié **octobre pour la famille
Développés** (dernière séance 2026-10-30, 32 jours de retard), **pas encore
pour la famille US** (2026-09-30, 62 jours). Séances couvertes : 439 (US),
461 (Développés), depuis le 2024-12-13.

| | US | Développés |
|---|---|---|
| σ factoriel / σ empirique | **0,998** | **0,990** |
| VaR 95 % factorielle | 2,99 % | 2,92 % |
| VaR 95 % empirique normale (méthode du `parametric_var_pct` du lot 5) | 2,99 % | 2,95 % |
| VaR 95 % historique (méthode servie du lot 5) | 2,50 % | 2,44 % |
| part de variance des résidus croisés, que D jette | 1,3 % | 2,9 % |
| R² par titre | 0,14 à 0,27 | 0,12 à 0,40 |
| contrôle : jours testés | 250 | 272 |
| exceptions factorielle / empirique normale / historique (attendu) | 7 / 7 / 12 (12,5) | 7 / 7 / 12 (13,6) |
| Kupiec p, VaR factorielle | 0,083 | **0,044** |

Recoupement : `portfolio_risk` du 2026-11-30 sert une VaR historique de
2,54 % et une paramétrique de 3,06 % (481 séances), et 15 exceptions sur 292
jours à son propre contrôle — mêmes ordres de grandeur que la colonne
« historique » ci-dessus.

| critère | mesure | seuil | passe |
|---|---|---|---|
| K1 — contrôle, deux familles | p = 0,083 (US), 0,044 (Dév.) | ≥ 0,05 | **non** (Dév.) |
| K2 — accord des familles | 2,2 % | ≤ 10 % | oui |
| K3 — autre chose que le lot 5 | 1,0 % | ≥ 10 % | **non** |

**Décision, par la règle écrite d'avance : `BLOQUÉ` (K1)**, rien n'est codé.
K1 échoue par **trop peu** d'exceptions (7 pour 13,6 attendues) : la VaR
normale est trop prudente sur ce portefeuille, la factorielle comme
l'empirique, qui ont les **mêmes sept exceptions**. La VaR historique servie
par le lot 5 passe (12, p = 0,65).

**Ce qui ne bougera pas d'une publication à l'autre : K3.** La covariance
factorielle redonne la covariance empirique à 1 % près, parce que les
résidus croisés ne portent que 1,3 à 2,9 % de la variance et que D est la seule
chose qui les sépare. Les styles de marché n'expliquent que 12 à 40 % de la
variance de chaque titre : le risque de ce portefeuille est surtout propre à
chaque ligne (TMDX à 0,12-0,14). Même si K1 passait à une prochaine
publication, la règle donnerait « clos sans code » : la seconde covariance ne
dit rien que `parametric_var_pct` ne dise déjà, et ce qu'elle dirait de plus
(la part du risque par facteur) est une exposition, donc R49.

**Débloquer** : relancer
`python -m scripts.measure_covariance_factorielle --fetch` puis
`python -m scripts.measure_covariance_factorielle` à la même cadence que R49
(après chaque publication mensuelle French). K1 et K2 passant et K3 toujours
en échec : clore le lot 14 sans code. K3 passant : ouvrir 14-1.
