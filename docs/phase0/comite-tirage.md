# Phase 0 du lot 11c-3d — l'inversion des rôles : quel tirage, combien de parties ?

Mesuré le 2026-11-12, `python -m scripts.measure_comite_tirage`, graine
`20261112`, 2 000 simulations par case. Entrées lues dans
`docs/phase0/comite-partie.json` (lot 11c-3c-0), case `3m_pm10` : le côté
haussier gagne **72 %** des parties décisives (logit **0,944**, le terme de
côté), et **37,5 %** des parties sont nulles. Sortie :
`docs/phase0/comite-tirage.json`. Aucun réseau, aucune base.

Modèle simulé — celui que 11c-3c a retenu : P(le haussier gagne | décisive) =
σ(s + θ_haussier − θ_baissier), nul compté ½. Deux agents A et B, δ = θ_A − θ_B.

## 1. Tirer par agent ou par paire

| tirage | part des tirages qui forment une partie |
|---|---|
| chaque agent tire son côté | **49,8 %** (100 000 tirages) |
| une pièce désigne le haussier de la paire | **100 %** |

Deux tirages indépendants donnent deux haussiers ou deux baissiers une fois sur
deux : la moitié des affirmations ne joueraient contre personne.

## 2. Rôles fixes : le classement mesure le marché

À rôles fixes (A toujours haussier), la matrice d'information est singulière
dans **2 000 cas sur 2 000**, à toutes les tailles : s et δ ne se séparent pas.
Et le taux brut ment : **à forces égales (δ = 0), A marque 63,8 % des points**
— c'est la direction du marché sur la période, servie sous le nom de A. Avec le
tirage à ½, le même taux brut rend **50,0 %**.

## 3. Quelle probabilité d'inversion

Écart-type de δ̂ (δ vrai = 0,4 logit) selon la probabilité que A soit haussier :

| tirages | p = 0,9 | p = 0,75 | **p = 0,5** |
|---|---|---|---|
| 25 | 0,440 (527 non identifiés) | 0,396 | **0,346** |
| 50 | 0,402 (122) | 0,285 | **0,237** |
| 100 | 0,304 | 0,195 | **0,166** |
| 200 | 0,203 | 0,131 | **0,116** |
| 400 | 0,134 | 0,094 | **0,081** |

Le tirage équilibré est le plus précis à **chaque** taille, pour δ = 0 comme
pour δ = 0,4. Critère fixé d'avance : **tenu** (code de sortie 0).

## 4. Combien de tirages

Part des simulations où le signe de δ̂ est juste, δ vrai = 0,4 (≈ 60/40 à côté
neutre), p = ½ : **74,7 %** à 25 tirages, **81,9 % à 50**, 91,5 % à 100,
96,8 % à 200. Le seuil de quatre fois sur cinq est franchi à **50 tirages par
paire d'agents** — deux fois les 25 soldes de 11c-3a, parce qu'un tiers des
parties sont nulles et que le terme de côté se paie.

## 5. Trouvé en mesurant : le nul compté ½ écrase l'écart

δ̂ vaut en moyenne **0,22 pour un δ vrai de 0,40**, à toutes les tailles et à
toutes les probabilités : un biais, pas du bruit. Il vient du nul compté ½ dans
une vraisemblance logistique : la part des points du haussier est
0,375 × ½ + 0,625 × σ(s + δx), que σ(s′ + δ′x) ne peut rendre qu'en aplatissant
δ. **Le signe et l'ordre restent justes, l'amplitude non.** C'est une question
pour 11c-3c-1, pas pour le tirage : un modèle qui porte le nul explicitement
(Davidson, 1970) ou un ajustement sur les seules parties décisives, avec les
nuls comptés à part. À trancher là, mesure en main.

## Ce que ça tranche

1. **Un tirage par PAIRE** : une pièce désigne qui, des deux agents, est
   haussier sur ce titre ; l'autre est baissier. **p = ½**, `secrets`, jamais
   `random`.
2. **Le tirage s'inscrit AVANT l'argument**, à l'horloge de la base, dans une
   table à lui en ajout seul : un agent qui connaît son côté avant le tirage
   peut choisir le titre.
3. **Aucun `ALTER`** : le lien affirmation → tirage vit dans une table de
   liaison neuve, que `create_all` crée. Poser une colonne sur
   `committee_claim` exigerait un `ALTER TABLE` à la main en production, sur
   une table dont on ne peut pas mesurer d'ici si elle est peuplée (aucun outil
   MCP ne la sert encore, `#222` non fusionnée).
4. **50 tirages par paire** est l'ordre de grandeur qu'un classement servi doit
   afficher avant tout chiffre, à confirmer en 11c-3c-1 avec le modèle du nul.

## Ce que la mesure ne dit pas

- La force réelle des agents : δ = 0,4 est une grille, pas une prévision.
- La dépendance entre parties sur des fenêtres qui se chevauchent : les
  simulations tirent des parties indépendantes, donc 50 est un plancher.
- Le terme de côté vient de quatre titres sur 24 mois haussiers : sur une
  période baissière il changerait de signe, et le tirage reste juste — c'est
  précisément ce qu'il protège.
