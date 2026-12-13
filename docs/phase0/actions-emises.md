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

## 5. Résultats

Lu le **2026-12-13** depuis le pilote local sur `mesures/companyfacts.zip`
(téléchargée le 2026-11-23, 20 609 membres), après le commit `85b8894d` du protocole.
Mesure dans `actions-emises.json`. 23 301 exercices portent I et N > 0 :

| classe | exercices |
|---|---|
| non suspects (T absent ou différent de I) | 21 163 |
| non départagés | 1 368 |
| confirmés : le tag est juste | 419 |
| **contredits : le tag porte les actions émises** | **243, chez 76 émetteurs** |
| sans page de garde à un seul nombre | 108 |

| critère | mesuré | requis | tenu |
|---|---|---|---|
| K0 (sans Boeing) | 228 exercices, 75 émetteurs | 30 et 10 | oui |
| K1 : W donne raison à la soustraction | **95,6 %** (195 sur 204, 65 émetteurs) | 95 % | oui |
| K2 : W reconnaît un tag juste | **87,3 %** (329 sur 377, 102 émetteurs) | 95 % | **non** |
| K3 : S confirmé par C vaut T | **94,5 %** (11 999 sur 12 703, 2 184 émetteurs) | 95 % | **non** |

**Verdict : `remove`.** La valeur contredite est retirée et nommée, la
soustraction n'est pas servie. Et K3 échoué ferme la question de BSX : ses
actions de fin d'exercice restent arrêtées à 2019.

Ce que disent les écarts (relu sur le gel, hors critère, aucun seuil retouché) :
une partie des échecs de K2 sont des moyennes déposées en milliers (W. R.
Berkley, Wilhelmina), une partie de vraies contradictions (ModivCare 2021 : page
de garde 19,4 M, moyenne 14,0 M). Une partie des échecs de K3 sont des tags
arrondis à la centaine de millions (U.S. Bancorp) ou dans une autre unité
(HollyFrontier). Les trier maintenant pour passer la barre serait ajuster le
critère au résultat.

## 6. Ce qui est codé, et ce qui dépasse le protocole

`xbrl_facts._check_issued_shares`, après la garde d'échelle. Rejoué sur les 76
émetteurs par la fonction servie : **511 exercices retirés** (219 contredits, 292
à côté), 173 gardés, 39 séries vides. Les 24 autres exercices contredits ne sont
plus servis : l'émetteur a corrigé son tag dans un rapport suivant, dont la
valeur est gardée.

**Écart au §3, écrit après la lecture.** Le protocole retirait, chez un émetteur
contredit, les seuls exercices où T égale I avec N > 0. Boeing gardait alors 2008
et 2009 au même 1 012 261 159, et International Paper 2008 à 2023 (448,9 M servis
fin 2023, 346,4 M en page de garde), faute d'actions émises déposées sous leur
tag dans ces rapports. La règle codée retire donc tout exercice d'un émetteur
contredit, **sauf** ceux que la page de garde confirme et ceux dont la valeur
diffère des actions émises déposées pour la même clôture. Elle ne peut que
retirer davantage, jamais servir un chiffre de plus.

**Ce que les lecteurs servent à la place** :

- `/fundamentals/long` : `coverage.issued_shares_check.withheld`, par exercice, la
  valeur déposée, la page de garde et sa date ;
- `/quality` : Altman Z et critère « pas d'émission d'actions » à `null`, raison
  `share_count_filed_is_issued_shares` ; le Z″ ne lit pas les actions ;
- `/valuation-bands`, `/shareholder-returns`, les pairs : la capitalisation passe
  sur la moyenne diluée quand le **dernier** exercice est retiré (30 émetteurs),
  raison `period_end_share_count_is_issued_shares`.

## 7. Ce que ça ne corrige pas

- **Un émetteur qui ne dépose jamais `CommonStockSharesIssued`** sort du panel :
  International Paper n'y entre que par son rapport 2025. La page de garde et les
  actions propres suffiraient à soupçonner le tag (fin 2019 : 448,9 − 56,8 =
  392,1 M, page de garde 392,1 M). Critères à fixer avant lecture : dette **D161**.
- Les médianes de secteur (`relative_value`, cadres SEC) lisent le tag pour tous
  les émetteurs d'un coup, sans page de garde : un émetteur contredit y reste.
- Plusieurs classes d'actions : non jugé.
