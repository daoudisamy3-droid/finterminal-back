# R51-0 — Attribution de performance (Brinson) : Phase 0

Feuille : P3 · Portefeuille › Benchmark, « Attribution de performance
(Brinson) », méthode AnalystPrep niveau III, note de l'arbre « Poids de l'indice
approximés ». Rejouable : `python -m scripts.measure_attribution_brinson`
(relit le gel) ; `--freeze` relit Yahoo et réécrit le gel.

**Ce document est écrit et poussé AVANT toute lecture de rendement.** Les
critères ci-dessous ne bougent plus après ce commit ; un écart se dit au §5,
jamais en réécrivant le §3.

## 1. La question

Brinson-Fachler découpe l'écart de rendement entre le portefeuille et son
benchmark, secteur par secteur, en trois termes :

- allocation : `(w_p,i − w_b,i) × (R_b,i − R_b)` ;
- sélection : `w_b,i × (R_p,i − R_b,i)` ;
- interaction : `(w_p,i − w_b,i) × (R_p,i − R_b,i)`.

Le côté portefeuille est connu (poids et rendements par ligne, secteur GICS de
`universe`). **Le côté benchmark ne l'est pas** : ISDW.L (MSCI World Islamic)
ne publie par Yahoo qu'un **instantané** de ses onze poids sectoriels
(`funds_data.sector_weightings`, déjà servi par `/portfolio/benchmark/composition`)
et **aucun rendement par secteur**. Il faut donc :

1. tenir les poids sectoriels d'ISDW pour constants sur la fenêtre (aucun
   historique n'est servi) ;
2. emprunter `R_b,i` à un indice sectoriel public, qui n'applique pas le filtre
   charia.

Chaque approximation tombe dans les termes de Brinson **sans y être nommée** :
une erreur sur `R_b,i` se lit comme de la sélection. La seule façon de la
chiffrer est de recomposer ISDW à partir de ses poids et des rendements
empruntés, et de comparer à son rendement réel :

    R̂_b,t = Σ_i w_b,i × R_proxy,i,t        e_t = R_b,t − R̂_b,t

Si `e_t` est grand, les effets servis seraient du bruit de reconstruction.

## 2. Ce qui est figé avant la lecture

**Deux familles de substituts, fixées maintenant** (onze secteurs chacune, même
table `YAHOO_TO_GICS` que `app/services/benchmark_composition.py`) :

| secteur Yahoo | P1 — MSCI World secteur (Xtrackers, Londres) | P2 — S&P 500 secteur (Select Sector SPDR) |
|---|---|---|
| basic_materials | XDWM.L | XLB |
| communication_services | XWTS.L | XLC |
| consumer_cyclical | XDWC.L | XLY |
| consumer_defensive | XDWS.L | XLP |
| energy | XDWE.L (GBp, converti par GBPUSD=X) | XLE |
| financial_services | XDWF.L | XLF |
| healthcare | XDWH.L | XLV |
| industrials | XDWI.L | XLI |
| realestate | IWDP.L (GBp, converti ; pas de Xtrackers World immobilier) | XLRE |
| technology | XDWT.L | XLK |
| utilities | XDWU.L | XLU |

- **Prix** : clôtures ajustées Yahoo (`auto_adjust=True`, distributions
  réinvesties), en USD ; une cotation en GBp est ramenée en GBP (÷ 100) puis
  convertie au `GBPUSD=X` du même jour.
- **Pas hebdomadaire**, vendredi à vendredi, dernière clôture de la semaine :
  Londres et New York ne ferment pas à la même heure, un pas quotidien mêlerait
  ce décalage au résidu. Une semaine où une série manque est retirée pour la
  famille et comptée.
- **Fenêtre** : 104 semaines se terminant à la dernière semaine complète
  commune ; sous-fenêtres : les deux moitiés de 52 semaines, et la fenêtre du
  portefeuille (premier flux le 2026-03-03, `portfolio_summary`).
- **Poids** : l'instantané `sector_weightings` d'ISDW.L lu au gel, constant sur
  toute la fenêtre, rééquilibré chaque semaine. Il somme à ~1 ; il n'est **pas**
  renormalisé (un poids manquant doit se voir dans le résidu).

## 3. Les critères

Pour chaque famille :

- **C1 — couverture** : chacun des onze substituts a une clôture sur ≥ 95 %
  des 104 semaines.
- **C2 — erreur de suivi** : écart-type annualisé (× √52) du résidu hebdo
  `e_t` sur les 104 semaines **≤ 3,0 %**. Seuil choisi ici, avant lecture : à
  3 % l'an, le bruit de reconstruction sur la fenêtre du portefeuille (~37
  semaines) est d'environ 1,8 point, un ordre de grandeur sous les écarts de
  ligne mesurés sur ce portefeuille (−15 % à +42 % de rendement, `portfolio_summary`).
- **C3 — stabilité** : C2 tenu sur **chacune** des deux moitiés de 52 semaines
  (pas une fenêtre chanceuse).
- **C4 — dérive** : |Σ e_t| (somme des résidus, en points) sur les 52 dernières
  semaines **≤ 2,0 points**. Un résidu peu volatil mais de moyenne non nulle
  (le filtre charia écarte des sociétés endettées dans chaque secteur) se lirait
  tout entier comme de la sélection.

**Décision fixée d'avance** :

- une famille qui tient C1 à C4 peut fournir `R_b,i` ; si les deux tiennent,
  celle à l'erreur de suivi la plus basse ;
- aucune ne tient → **aucun effet de Brinson n'est servi**. Le lot se clôt sur
  la mesure, ou ne se rouvre que sur une source de rendements sectoriels de
  l'indice islamique lui-même ;
- dans tous les cas, le résidu de reconstruction de la fenêtre servie serait
  servi **à côté** des trois effets, jamais fondu dans la sélection.

Mesures descriptives, sans critère : la corrélation des rendements hebdo
`R_b` / `R̂_b`, le bêta de `R_b` sur `R̂_b`, et le résidu cumulé sur la fenêtre
du portefeuille.

## 4. Lectures faites avant ce commit

Une sonde de disponibilité a lu, le 2026-11-17 vers 18:40 UTC, le **nombre** de
séances et la devise de chaque symbole candidat (pas leurs rendements), et
l'instantané des poids d'ISDW.L. C'est elle qui a fait écarter `XDWR.L`
(inconnu de Yahoo) et `XDWE.DE` (muet) et convertir XDWE.L et IWDP.L, cotés en
GBp. Aucun rendement, aucun résidu n'a été calculé avant ce commit.

## 5. Résultats

*(rempli après la lecture)*
