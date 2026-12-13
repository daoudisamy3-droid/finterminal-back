# Phase 0 de la dette D160 — actions émises déposées comme actions en circulation

**Protocole écrit et commité le 2026-12-13, avant la lecture de l'archive.** Les
critères ne bougent plus une fois la lecture faite. Déjà connus en l'écrivant :
Boeing, Diodes et W. R. Berkley (relus à D159, 2025), et la part de 75,8 %
d'exacts de la soustraction sur tous les émetteurs (`creances-actions-bsx.md`).

    python -m scripts.measure_actions_emises --archive mesures/companyfacts.zip

## 1. Les grandeurs, toutes du MÊME rapport annuel

| sigle | grandeur | fait déposé |
|---|---|---|
| T | ce que nous servons | `CommonStockSharesOutstanding` à la clôture |
| I | actions émises | `CommonStockSharesIssued` à la même clôture |
| N | actions propres | `TreasuryStockCommonShares`, sinon `TreasuryStockShares`, sinon `TreasuryStockNumberOfSharesHeld`, même clôture ; jamais zéro supposé |
| S | la soustraction | I − N |
| C | la page de garde | `dei:EntityCommonStockSharesOutstanding`, datée de 1 à 150 jours après la clôture |
| W | le juge indépendant | `WeightedAverageNumberOfSharesOutstandingBasic` de l'exercice clos à cette date |

C **départage**, W **juge** : C entre dans la règle, W n'y entre jamais. Juger la
règle sur C serait la juger sur elle-même.

Une page de garde qui porte plusieurs nombres dans le même dépôt (plusieurs
classes), ou aucun hors dimension : non jugé. Une division d'actions entre la
clôture et la page de garde éloigne C de T et de S à la fois : non jugé aussi.

## 2. Le classement des exercices suspects

Suspect : T égale I (à 0,5 près) et N > 0. Soit a l'écart relatif |C/T − 1| et b
l'écart |C/S − 1| :

- **contredit** : a > 5 % et b ≤ 2 % → le tag porte les actions émises ;
- **confirmé** : a ≤ 2 % et b > 5 % → le tag est juste, la soustraction fausse ;
- sinon non départagé.

## 3. Critères

| id | question | condition |
|---|---|---|
| K0 | assez de cas | contredits : 30 exercices et 10 émetteurs au moins, Boeing exclu |
| K1 | la soustraction est-elle la bonne valeur ? | parmi les contredits où W est déposé (Boeing exclu), W est plus proche de S que de T dans **≥ 95 %** |
| K2 | W sait-il dire le contraire ? | parmi les confirmés où W est déposé, W plus proche de T que de S dans **≥ 95 %** |

- K0, K1 et K2 tenus : **servir S** sur un exercice contredit, la valeur écartée
  nommée.
- K0 tenu, K1 ou K2 non : **retirer** la valeur sur un exercice contredit, avec sa
  raison.
- K0 non tenu : rien de général ; seul le retrait se discute.

**Les autres exercices d'un émetteur contredit.** Un exercice où T égale I, N > 0,
et que C ne départage pas, est retiré chez un émetteur contredit par ailleurs : à
côté d'un exercice corrigé, il ferait passer un changement de définition pour une
émission ou un rachat. Compté, pas jugé.

## 4. Le tag manquant (BSX), question séparée

Là où T est absent : S confirmé par C (b ≤ 2 %) vaudrait-il T ? Mesuré là où T
**existe**, hors exercices contredits, BSX exclu :

- **K3** : parmi les exercices où S est confirmé par C, |S/T − 1| ≤ 0,5 %
  (arrondis au millier ou au million) dans **≥ 95 %**, sur 30 exercices et
  10 émetteurs au moins.

K3 tenu : un lot séparé pourra servir S chez BSX. K3 échoué : BSX reste à `null`.
