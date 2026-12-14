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
