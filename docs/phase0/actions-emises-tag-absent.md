# Phase 0 de la dette D170 — émises moins propres, là où le nombre de clôture manque

**Protocole écrit et poussé le 2026-12-14, avant la lecture de l'archive.** Les
critères ne bougent plus une fois la lecture faite.

    python -m scripts.measure_actions_emises_tag_absent --archive mesures/companyfacts.zip

## 1. La question, et ce qui en est déjà connu

`EOG` (détenu) ne dépose plus `CommonStockSharesOutstanding` depuis 2012, mais
dépose ses actions émises et ses actions propres. La différence peut-elle être
servie comme nombre d'actions à la clôture ?

**La question a déjà été posée deux fois, et refusée deux fois** ; la ligne D170
ne le disait qu'à moitié :

- D159 (`creances-actions-bsx.md`) : 75,8 % d'exacts sans témoin ;
- D160, critère K3 (`actions-emises.md`) : avec la page de garde pour témoin,
  94,5 % à 0,5 % près, pour 95 % requis. Verdict lu : `BSX` reste à `null`.

Les deux l'ont jugée là où le tag **existe**, donc chez d'autres exercices que
ceux où l'on servirait la différence. Ce qui n'a jamais été lu : les exercices
où le tag **manque**, jugés par un nombre d'actions déposé à la même clôture sous
un autre nom. C'est cette lecture, et la dernière sur ce sujet : refusée, la
question est close pour `EOG` comme pour `BSX`.

Connus en écrivant, donc **hors de tous les comptes** : `EOG` (2025 : différence à
0,22 % de la page de garde) et `BSX`. Le seuil de 95 % n'est pas abaissé.

## 2. Les grandeurs

I, N, S = I − N, C et W comme dans `actions-emises.md` §1, du même rapport annuel.
Règle jugée : **T absent de ce rapport à cette clôture**, N > 0, S > 0, et
|C/S − 1| ≤ 2 % (page de garde à un seul nombre, 1 à 150 jours après la clôture).

Un exercice compte une fois, à son premier rapport. L'unité est l'**émetteur** :
sa part est la moyenne de ses exercices.

Juge **J**, à la même clôture, dans cet ordre :

1. `us-gaap/SharesOutstanding` (tableau des capitaux propres), même rapport ;
2. sinon `CommonStockSharesOutstanding` d'un **autre** dépôt (10-Q compris), le
   premier déposé.

J à plus de 5 % de la page de garde est écarté et compté : c'est le défaut de D160
(actions émises sous un nom d'actions en circulation) ou une autre unité. La part
avec ces cas est publiée à côté, sans effet sur la décision.

## 3. Critères

| id | question | condition |
|---|---|---|
| K0 | assez de cas | J utilisable chez **30** émetteurs au moins |
| K1 | S est-elle le nombre de clôture ? | \|S/J − 1\| ≤ 0,5 % : part moyenne par émetteur **≥ 95 %**, et part des exercices **≥ 95 %** |
| K2 | le critère Piotroski sort-il pareil ? | là où T existe, deux exercices de suite confirmés par C et T différent de I : « S n'a pas augmenté » égale « T n'a pas augmenté », **≥ 95 %** par émetteur, 30 émetteurs au moins |
| K3 | la moyenne de l'exercice est-elle d'accord ? | \|W/S − 1\| ≤ 10 % sur la population visée : part par émetteur pas plus de **2 points** sous celle de T, là où T existe et que C le confirme à 2 % |

W ne juge que s'il vaut entre 0,5 et 2 fois le nombre jugé (milliers).

- **Les quatre tenus** : S est servie là où le tag manque et où la page de garde
  la confirme, avec sa base nommée, jamais ailleurs.
- **Un seul échoue** : rien ne change dans `app/`, la question est close.

## 4. Résultats

Lu le **2026-12-14** depuis le pilote local sur `mesures/companyfacts.zip`
(téléchargée le 2026-11-23, 20 609 membres, 0 illisible), après le commit
`09ad49aa` du protocole. Mesure dans `actions-emises-tag-absent.json`. La
population visée compte 6 476 exercices chez 969 émetteurs ; un juge existe et
reste utilisable sur 454 (5 926 sans juge, 96 écartés).

| critère | mesuré | requis | tenu |
|---|---|---|---|
| K0 : assez de cas | 261 émetteurs | 30 | oui |
| K1 : S est le nombre de clôture | **85,9 %** par émetteur, **88,1 %** des exercices (400 sur 454) | 95 % et 95 % | **non** |
| K2 : même réponse au critère Piotroski | 99,1 % (1 518 émetteurs, 8 867 couples) | 95 % | oui |
| K3 : moyenne de l'exercice à 10 % près | 96,1 % pour S, 91,7 % pour T | écart de 2 points au plus | oui |

Avec les 96 cas écartés : 70,3 % par émetteur, 72,7 % des exercices.

**Verdict : refusé. Rien ne change dans `app/`.** `EOG` garde son nombre de
clôture arrêté à 2012 et son Piotroski sur 7 critères ; ses multiples restent sur
la moyenne diluée. `BSX` de même.

## 5. Ce que disent les 54 écarts (relu après lecture, aucun seuil retouché)

- Dans **43 sur 54**, le juge vaut exactement les actions **émises** : c'est le
  défaut de D160, dans un 10-Q le plus souvent. Le protocole ne l'écartait qu'à
  plus de 5 % de la page de garde, et ces émetteurs ont peu d'actions propres
  (Koppers, RBC Bearings, American Water Works). Dans 48 cas sur 54 la page de
  garde est plus proche de S que du juge, mais elle est dans la règle : elle ne
  peut pas l'innocenter.
- Les onze autres sont des arrondis (U.S. Bancorp) ou de vrais désaccords
  (Staples, +1,9 % ; United Bancorp, +4,6 % ; Trans-Lux, +0,8 %).

Le refus vient donc surtout d'un mauvais juge, et n'établit pas que la différence
est fausse. Il n'établit pas non plus qu'elle est juste. Écarter ces 43 cas
maintenant ferait passer la barre (400 sur 411) : ce serait choisir le juge après
avoir lu sa réponse.

**Rouvrir seulement sur des rapports annuels absents de cette archive** (déposés
après le 2026-11-23, donc au printemps 2027), avec un protocole qui écarte
d'avance tout juge égal aux actions émises ; ou si `EOG` dépose de nouveau
`CommonStockSharesOutstanding`. Une quatrième lecture de la même archive ne
vaudrait rien.
