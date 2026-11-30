# Lot 19-0 — la contribution de chaque ligne à l'écart avec ISDW

Rejouer : `python -m scripts.measure_contribution_ecart` (relit les gels) ;
`python -m scripts.measure_contribution_ecart --freeze` (refige ISDW.L depuis
yfinance, sur le poste). Résultats complets : `contribution-ecart.json`.

## 0. Protocole, poussé avant la lecture

**La grandeur.** L'écart servi est arithmétique : `TWR portefeuille − TWR ISDW`
de `/portfolio/performance`, sur la même fenêtre et le même calendrier. Le jour
`t`, une ligne `i` contribue au rendement du portefeuille pour

    c_i,t = (V_i,t + S_i,t − V_i,t−1 − B_i,t) / (V_t−1 + B_t)

(la formule servie, ligne par ligne : achats en début de séance, ventes et
dividendes en fin, en euros au taux de la transaction, frais compris), et à
l'écart pour `a_i,t = c_i,t − w_i,t · r_b,t`, où `w_i,t = (V_i,t−1 + B_i,t) /
(V_t−1 + B_t)` est son poids dans le capital exposé du jour. `Σ_i w_i,t = 1`,
donc `Σ_i a_i,t = r_p,t − r_b,t`. Les jours sont liés par **Carino** (le lien
de `performance_bridge.carino_lines`) ; Brinson par secteur est refusé par le
texte du lot.

**Les gels.** Les ordres, dividendes, clôtures et change sont ceux du gel
18-0 (`pont-performance-served.json`, `pont-performance-series.json`), même
`as_of` (2026-11-29) que la réponse servie relue au MCP le 2026-11-30 à
03:11 UTC. Seule la série ISDW.L est figée en plus.

**Critères, fixés avant de lire un seul chiffre.**

- **C1 — les gels redonnent le servi.** TWR portefeuille 31,0074 % et TWR
  ISDW 12,2335 % redonnés à 1e-3 point chacun, même calendrier de 193
  séances. Sinon la sonde sort en 2 sans rien écrire.
- **C2 — les lignes redonnent le jour.** `Σ_i c_i,t = r_p,t` de la chaîne
  servie, chaque jour, à 1e-12 près. Sinon la décomposition explique un autre
  rendement que celui affiché.
- **C3 — le lien ferme.** La somme des contributions liées par Carino redonne
  l'écart servi à 1e-9 point.
- **C4 — le choix du lien compte-t-il ?** Même calcul lié par Menchero. Si
  aucune ligne ne bouge de plus de **0,10 point** entre Carino et Menchero,
  19-1 sert Carino seul, méthode nommée. Au-delà, 19-1 sert l'écart entre les
  deux avec la contribution, comme l'étendue selon l'ordre au lot 18.
- **C5 — rendu, sans seuil.** La somme NON liée (Σ_t a_i,t) et son résidu
  contre l'écart servi, pour dire ce que le lien corrige ; la contribution du
  premier jour (rendement depuis le prix d'achat, contre ISDW depuis la clôture
  de la veille).

## 1. Les gels redonnent le servi (C1 tenu)

Mesuré le 2026-11-30 vers 03:40 UTC, depuis le pilote local. ISDW.L figé par
`get_history` + `parse_closes` (le chemin du service), converti par
`benchmark_eur_levels` au change du gel 18-0 : **12,233540 %** pour
12,233547 % servis (écart **7,1e-6 point**), référence 2026-03-02 et 4 séances
reportées, comme servi. Portefeuille : 31,0074 %, écart 0 (gel 18-0).

**Écart servi : 31,0074 − 12,2335 = +18,7739 points** (écart géométrique
`(1+Rp)/(1+Rb) − 1` : +16,73 %, rendu pour mémoire, non servi aujourd'hui).

## 2. Les lignes redonnent chaque jour et le lien ferme (C2, C3 tenus)

- C2 : `Σ_i c_i,t − r_p,t` au pire **3,7e-16** sur 193 jours ; les poids
  somment à 1 à 2,2e-16. Les flux de chaque ligne sont ceux de
  `typed_portfolio_cash_flows` appliqué à ses seules transactions : la somme
  des lignes est exactement le flux servi.
- C3 : la somme liée par Carino redonne l'écart à **2,1e-14 point**.
- Les contributions ABSOLUES (même lien, contre une chaîne nulle) redonnent le
  TWR du portefeuille, 31,0074.

## 3. Ligne par ligne

| ligne | écart, Carino | écart, Menchero | Carino − Menchero | non lié | contribution au TWR | poids exposé moyen | séances |
|---|---|---|---|---|---|---|---|
| TTAN | **+11,81** | +11,52 | +0,29 | +9,69 | +9,72 | 7,3 % | 58 |
| TMDX | **+10,25** | +10,22 | +0,03 | +8,92 | +9,83 | 11,6 % | 83 |
| NVO | +3,35 | +3,26 | +0,09 | +2,83 | +2,00 | 3,2 % | 10 |
| EOG | +2,88 | +2,17 | **+0,71** | +1,92 | +5,70 | 18,4 % | 160 |
| CRWD | +2,18 | +2,17 | +0,01 | +1,81 | +1,74 | 0,4 % | 3 |
| AIXA | +0,83 | +1,84 | **−1,01** | +2,66 | +6,63 | 23,0 % | 188 |
| AIXA.DE | −3,29 | −3,06 | −0,24 | −2,45 | −3,46 | 3,7 % | 64 |
| RIO | −3,39 | −3,54 | +0,14 | −2,67 | +2,72 | 25,7 % | 191 |
| VOXR | **−5,84** | −5,81 | −0,02 | −4,71 | −3,87 | 6,7 % | 67 |
| **somme** | **+18,77** | **+18,77** | 0 | +18,02 | **+31,01** | | |

Lecture : RIO a rapporté +2,72 points au portefeuille, mais **moins que
l'indice** sur l'argent qu'elle immobilisait (−3,39 points d'écart) — c'est la
différence entre « a gagné » et « a fait mieux que la référence ». AIXTRON est
détenu en deux lignes (`AIXA` et `AIXA.DE`, cf. F23) : regroupé, −2,47 points
(Carino). Poids moyen pris sur les 193 séances, zéro les jours non détenus.

Premier jour (2026-03-03) : portefeuille +0,11 % depuis les prix d'achat,
ISDW −1,44 % depuis la clôture du 2 mars ; il porte +1,55 point d'écart
quotidien (CRWD +1,02, NVO +0,52), avant lien.

## 4. Le choix du lien déplace une ligne d'un point (C4 tombe)

Pire écart Carino − Menchero : **1,01 point, sur AIXA** (EOG 0,71, TTAN
0,29). Ce n'est pas un jour isolé : le facteur de Carino va de 1,152
(2026-04-08, portefeuille +7,16 %, ISDW +3,54 %) à 1,272 (2026-11-20) autour
du facteur commun de Menchero (1,213) ; le plus gros jour d'AIXA pèse
−0,13 point, et 188 séances de contributions fortes dans les deux sens
cumulent −1,01 point. Les deux liens sont publiés, aucun n'est faux, et les
deux ferment exactement.

Non lié, la somme laisse **0,76 point** de résidu (18,02 pour 18,77) : c'est
ce que le lien répartit.

## 5. Ce que la mesure tranche pour 19-1

1. **Servi dans `/portfolio/performance`**, sur la chaîne même du TWR servi et
   la chaîne ISDW servie : la décomposition se refuse si elle ne redonne pas
   l'écart servi (1e-6 point), comme le pont du lot 18.
2. **Carino est la contribution servie** (le texte du lot), **et l'écart
   Carino − Menchero est servi avec chaque ligne**, le pire nommé (C4) : sans
   lui, « AIXA +0,83 point » se lirait comme un fait alors que c'est 0,83 à
   1,84 selon le lien.
3. **Deux colonnes, jamais additionnées entre elles** : la contribution à
   l'écart (contre l'indice) et la contribution au TWR (ce que la ligne a
   rapporté). Avec le poids exposé moyen et les séances détenues.
4. Lignes servies telles que saisies (`AIXA` et `AIXA.DE` séparées), le
   regroupement par sous-jacent dit à côté, jamais en silence.
5. Brinson par secteur : refusé par le lot, non mesuré.

## 6. Ce que la sonde ne mesure pas

- La trésorerie : comme le TWR servi, l'écart porte sur les TITRES ; ISDW est
  investi à 100 %, le portefeuille l'est par construction.
- L'écart au fixing BCE : le lot 18 a mesuré −0,34 point sur le TWR ; ISDW
  serait converti au même taux, non mesuré ici.
- La stabilité dans le temps : une seule fenêtre (193 séances).
