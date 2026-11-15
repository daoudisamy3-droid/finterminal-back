# Phase 0 du lot 11c-3c-1 — le nul : comment le compter dans le classement ?

Mesuré le 2026-11-15, `python -m scripts.measure_comite_nul`, graine
`20261115`, 2 000 simulations par case, 2 min 15 sur le poste. Entrées lues
dans `docs/phase0/comite-partie.json`, case `3m_pm10` : terme de côté
s = logit(0,72) = **0,944**, part de nuls **37,5 %**. Tirage par paire à p = ½
(décidé en 11c-3d), deux agents, δ = θ_A − θ_B. Sortie :
`docs/phase0/comite-nul.json`. Aucun réseau, aucune base.

## La question

`docs/phase0/comite-tirage.md` §5 a trouvé qu'un nul compté ½ dans une
vraisemblance logistique rend δ̂ ≈ 0,22 pour un δ vrai de 0,40. Trois
manières de compter le nul sont comparées :

| comptage | ce qu'il fait | paramètres |
|---|---|---|
| **½** | logistique, y ∈ {1, ½, 0} — celui de 11c-3d-0 | s, δ |
| **décisives seules** | logistique sur les parties où exactement une affirmation tient ; les nuls comptés À PART | s, δ |
| **Davidson (1970)** | le nul est une issue du modèle : P(haussier) ∝ e^a, P(nul) ∝ ν·e^(a/2), P(baissier) ∝ 1 | s, δ, ν |

Le registre est neuf (0 partie figée) : on ne sait pas comment la production
fera ses nuls. Chaque comptage est donc jugé dans **deux mondes** :

- **nul indépendant** — la part de nuls est fixe, la force ne joue que sur les
  décisives (le monde de 11c-3d-0) ;
- **nul de Davidson** — un agent plus fort fait aussi moins de nuls ;
  ν = **1,3363**, calé pour rendre 37,5 % de nuls à forces égales.

**Critère fixé d'avance** : est retenu le comptage dont le biais
|E[δ̂] − δ| reste **sous 0,04** (10 % de l'écart) à 200 tirages, δ = 0,4,
**dans les deux mondes** ; entre deux qui le tiennent, la plus faible erreur
quadratique (RMSE) à 50 tirages, et à 5 % près le plus simple.

## 1. Le biais : ½ aplatit, partout

δ vrai = 0,4. E[δ̂] (biais) :

| tirages | ½ indép. | ½ Davidson | décisives indép. | décisives Davidson | Davidson indép. | Davidson Davidson |
|---|---|---|---|---|---|---|
| 50 | 0,225 (−0,175) | 0,245 (−0,155) | 0,417 (+0,017) | 0,418 (+0,018) | 0,396 (−0,004) | 0,428 (+0,028) |
| 100 | 0,224 (−0,176) | 0,239 (−0,161) | 0,433 (+0,033) | 0,419 (+0,019) | 0,383 (−0,017) | 0,409 (+0,009) |
| **200** | 0,218 (**−0,182**) | 0,240 (**−0,160**) | 0,409 (**+0,009**) | 0,409 (**+0,009**) | 0,370 (**−0,030**) | 0,407 (**+0,007**) |
| 400 | 0,216 (−0,184) | 0,237 (−0,163) | 0,404 (+0,004) | 0,402 (+0,002) | 0,367 (−0,033) | 0,401 (+0,001) |

- **½ est rejeté** : un biais de −0,16 à −0,18 qui ne diminue pas avec la
  taille, dans les deux mondes. Sa dispersion plus faible (0,115 à 200 contre
  0,211) est celle d'un estimateur qui vise à côté : sa RMSE reste plus haute
  dès 200 tirages (0,215 contre 0,211) et ne descend plus sous 0,18.
- **Décisives seules** : biais qui s'éteint dans les deux mondes (+0,004 et
  +0,002 à 400). C'est attendu : dans les deux mondes, P(le haussier gagne |
  décisive) = σ(s + δx) exactement, donc la logistique sur les décisives est le
  bon modèle quel que soit le mécanisme du nul.
- **Davidson** tient le critère (−0,030 à 200) mais **son biais ne s'éteint
  pas dans le monde où il se trompe** : −0,033 à 400. Il estime la force à
  partir des nuls aussi, et quand les nuls ne dépendent pas de la force, il lit
  du bruit comme un signal.

## 2. La précision : un coude à coude, le plus simple l'emporte

RMSE de δ̂ à 50 tirages, δ = 0,4 : **décisives 0,441 / 0,430**, Davidson
0,433 / 0,425 (indépendant / Davidson). Le pire cas de Davidson (0,433) ne bat
celui des décisives (0,441) que de **1,8 %**, sous la marge de 5 % : le
comptage à deux paramètres l'emporte. **Retenu : décisives seules** (code 0).

## 3. Le prix : des tirages non identifiables, et 100 tirages au lieu de 50

Jeter les nuls réduit l'échantillon d'un gros tiers. Deux conséquences
mesurées :

- **Non identifiable** (séparation complète, ou un seul côté joué parmi les
  décisives) : **22 %** des cas à 25 tirages (447 sur 2 000), **4,2 %** à 50
  (84), 0,15 % à 100, 0 à 200. Le classement doit donc rendre `null` nommé,
  jamais une force extrapolée, quand l'ajustement ne converge pas.
- **Signe juste quatre fois sur cinq** (δ = 0,4, un tirage non identifié
  compté faux) : à 50 tirages, **79,0 %** dans le monde indépendant et 81,5 %
  dans l'autre. **Le seuil de 50 tirages par paire annoncé en 11c-3d-0 n'est
  pas confirmé** : il faut **100** pour tenir quatre sur cinq dans les deux
  mondes (91,4 % et 92,1 %). Le ½ franchissait 80 % à 50 — parce qu'il garde
  l'ordre en se trompant d'amplitude, ce que 11c-3d-0 avait dit.

À δ = 0, les trois comptages sont sans biais (|biais| ≤ 0,016 partout).

## Ce que ça tranche

1. **Le nul ne compte pas dans la force.** Bradley-Terry ajusté sur les
   seules parties décisives, avec le terme de côté ; les nuls sont **comptés
   et servis à part**, par agent. Un agent aux seuils prudents fait beaucoup de
   nuls : ça se voit dans son compte de nuls, pas dans sa force.
2. **Pas de Davidson** : un paramètre de plus, un gain de précision de 1,8 %,
   et un biais qui ne s'éteint pas si le nul ne dépend pas de la force.
3. **Ajustement non identifiable → `null` nommé.** Jamais une force bornée à
   la main ni un repli sur le taux brut.
4. **100 parties décisives ou non, par paire, avant tout chiffre** : c'est la
   taille mesurée pour un signe juste quatre fois sur cinq à δ = 0,4. Avec
   plusieurs agents, le seuil se lira par agent ; le fixer exactement
   appartient au module (11c-3c-1b), mesure en main.

## Ce que la mesure ne dit pas

- **Le vrai mécanisme du nul en production** : deux mondes sont simulés, pas
  davantage. Un monde où la force jouerait sur les nuls autrement que Davidson
  n'est pas couvert ; l'ajustement sur décisives y reste juste tant que
  P(victoire | décisive) suit la logistique.
- **Plus de deux agents** : la mesure porte sur une paire. Avec K agents la
  force se fixe à une référence (somme nulle) et le graphe des parties doit
  être connexe ; c'est l'objet de 11c-3c-1b.
- **La dépendance entre parties** qui se chevauchent : 100 est un plancher.
