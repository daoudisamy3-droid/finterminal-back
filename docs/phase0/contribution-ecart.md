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
