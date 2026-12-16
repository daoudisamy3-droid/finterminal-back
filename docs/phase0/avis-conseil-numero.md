# D212-2 — l'avis du conseil servi « contre » ses propres auditeurs, chez Coca-Cola

Sonde : `python -m scripts.measure_avis_conseil_numero --fetch dev|neuf` (lit la
SEC, garde les textes dans `mesures/`, hors dépôt), puis sans option (rejoue la
règle). Sections 1 à 4 écrites le 2026-12-16 vers 11:00 UTC, **avant** la lecture
des panels ; seul le texte de `KO` avait été lu.

## 1. Ce qui est relevé

`ticker_governance("KO")`, relu au MCP le 2026-12-16 à 10:52 UTC : sept
résolutions, une seule porte un avis, et c'est `AGAINST` sur la ratification des
auditeurs. La circulaire (`0001104659-26-028215`) dit trois fois le contraire :
« ITEM 3 […] Our Board recommends a vote FOR this item ».

La cause : edgartools cherche l'avis dans les 5 000 caractères qui suivent
« Proposal N » **ou les trente premiers caractères du titre**. Chez `KO`, qui écrit
« Item N », la seule fenêtre retrouvée est celle de la carte de vote, où le titre de
la résolution 3 est suivi de « The Board of Directors recommends a vote AGAINST
Proposals 4 through 8 ». La garde de D207 (« la phrase nomme d'autres
résolutions ») ne joue que si la fenêtre commence par un numéro : ici elle
commence par « Ratify the appointment ». C'est aussi la cause du « contre » faux
laissé connu par D207 (`POWER INTEGRATIONS` n4).

## 2. Panels, fixés avant lecture

- **dev** : les 121 dépôts gelés par D207 (T2, T3 et T4 2026), plus `KO`, témoin ;
- **neuf** : 60 dépôts `DEF 14A` du **premier trimestre 2026**, tirés par le même
  tirage (triés par numéro de dépôt, répartis sur tout l'index), jamais lus par
  D207. Ouvert une fois, quand la règle ne bouge plus.

## 3. Règle candidate, écrite avant lecture

Chaque phrase du conseil du document est attribuée à des **numéros** :

1. si elle nomme des résolutions (« FOR Proposals 2 and 3 and AGAINST Proposals 4
   through 8 »), chaque numéro reçoit le mot qui le précède, et elle ne vaut pour
   aucune autre ;
2. sinon, au dernier titre numéroté (« ITEM 3 », « Proposal No. 3 », en début de
   ligne) qui la précède à moins de 5 000 caractères ;
3. sinon, à personne. Une phrase sur « les propositions d'actionnaires » au
   pluriel, sans numéro, n'est jamais prêtée à un titre seul.

Deux avis contraires pour un même numéro : `null`.

## 4. Critères

- **C0** : le code d'aujourd'hui sert `AGAINST` sur `KO` n3 ; la règle sert `FOR`.
- **C1** : chaque `AGAINST` servi par la règle est relu dans le texte ; aucun ne
  doit être faux. Pareil pour chaque valeur qui change de sens.
- **C2** : une valeur servie aujourd'hui et devenue `null` est comptée et lue ; au
  plus 5 % des résolutions du panel.
- **C3** : sur le panel neuf, 30 valeurs gagnées tirées à intervalle régulier sont
  relues (toutes s'il y en a moins) ; aucune fausse.
- Un critère manqué est écrit ici, pas contourné.

## 5. Amendements, écrits après la première lecture du dev, avant d'ouvrir le panel neuf

Première lecture du dev (122 dépôts, 325 résolutions) : 87 avis gagnés, les deux
« contre » faux corrigés, mais **26 avis perdus, 8,0 %** : C2 manqué. Relus un à un :

1. la limite des 5 000 caractères coupait des sections longues (`REDDIT` n2,
   `CASTLE` n1, `COSMOS` n3 à 26 000 caractères, `ORAMED` n3 à 38 000). Au-delà,
   la phrase va au titre qui la précède **si elle en dit le sujet** (un mot commun
   avec l'intitulé) ;
2. la dernière ligne d'un sommaire servait de titre (`ALIGN` : l'avis sur les
   administrateurs allait à la résolution 4). Un titre à moins de
   250 caractères du précédent, sans avis du conseil entre eux, est une ligne de
   sommaire : la phrase qui suit ne va à personne ;
3. « PROPOSAL NO. 1 » était lu comme une fin de phrase (`BONK` n1) ;
4. « Proposal Two », « VOTING PROPOSAL NO. 2 » et « / Proposal 2 » sont des titres
   (`OSR`, `uniQure`, `BXP`).
5. la phrase s'arrête à sa condition (`IPOWER` : « FOR the adjournment […] in the
   event that […] Proposals No. 1, 2, and 3 » ne vise que l'ajournement, la 4) ;
6. « ONE YEAR for Proposal 11 » répond au vote de fréquence : ni pour ni contre.

Non lu, volontairement : « FOR all five current proposals », sans numéro.

## 6. Panel neuf, ouvert une fois, et ce qu'il a fait changer

60 dépôts, 183 résolutions : 59 avis gagnés, aucun faux à la lecture, et
**`DOMINION ENERGY` servait `AGAINST` sur ses administrateurs, sa paie et ses
auditeurs** (trois « contre » faux ; les n° 4, 5 et 6, vrais, étaient vides). Mais
12 avis perdus, **6,6 % : C2 manqué**. Deux défauts de la règle, corrigés :

7. l'en-tête « For Against Abstain » d'une carte de vote, pris au milieu de la
   phrase, donnait le mot servi (`WHIRLPOOL` n2 et n3) ;
8. une phrase sans numéro qui porte plusieurs avis (« FOR each nominee, FOR the
   auditor ») est un résumé et ne va à aucun titre (`PRUDENTIAL FINANCIAL` n4,
   « contre » juste perdu par contradiction).

Et un risque vu sur `DOMINION`, fermé avant qu'il ne morde : loin d'un titre,
« this item » ne suffit plus, il faut le sujet.

Ce panel n'est donc plus vierge. Un **second panel neuf** est tiré du même
trimestre, décalé d'un demi-pas (aucun dépôt commun), avec les mêmes critères,
fixés avant de l'ouvrir.

## 7. Second panel neuf, puis les titres détenus et suivis

Second panel (60 dépôts, 162 résolutions) : 59 avis gagnés, aucun faux ; 10 valeurs
devenues vides (6,2 %), dont **quatre « contre » faux de `SYNOPSYS`**
(administrateurs, plan d'actions, paie, auditeurs).

Relu ensuite sur dix titres du portefeuille et de la liste suivie, hors de tout
panel : la règle **y perdait six avis justes et en inventait un**. Les panels ne
l'avaient pas montré.

9. `TTAN` (détenu) n3 : « FOR the following: 1. To elect … », sur la carte de vote,
   allait au vote de fréquence, dernier titre lu. Une liste de carte ne va plus à
   personne ;
10. `TTAN` n1 et n2 : « PRO POSAL NO. 2 », coupé dans le document, est un titre ;
11. `BSX` n2 : « pursuant to Item 402 of Regulation S-K » passait pour un numéro de
    résolution, et l'avis ne valait plus pour aucune ;
12. `ADBE` n2 et n4 : « this proposal » suffit jusqu'à 10 000 caractères du titre ;
    `ADBE` n1 : un titre qui suit un sommaire redevient utilisable si la phrase en
    dit le sujet ;
13. l'intitulé comparé au sujet s'arrête à sa ligne (sommaire) ou à la première
    ligne vide, et « Board of Directors » n'y dit rien (`ALIGN` n4, `DOMINION` n6).

## 8. Troisième panel, vierge, pour la règle ainsi changée

60 dépôts `DEF 14A` du **deuxième trimestre 2025**, même tirage. Critères écrits le
2026-12-16 à 11:27 UTC, avant de l'ouvrir : C1 et C3 inchangés ; C2 compte à part
les valeurs fausses devenues vides, et vaut 5 % sur les avis **justes** perdus.

Lu une fois : 71 avis gagnés, 8 devenus vides (4,0 %, C2 tenu), deux « pour » faux
passés au « contre » que dit la circulaire (`MERITAGE` n5, `NORTHROP GRUMMAN` n4).
**C3 manqué : un gain faux sur 71.** `INTELLIA` n4, vote de fréquence, recevait un
« pour » parce que « 2, 3 and 5 and 1 year on proposal 4 » se lisait « 5 and 1 ».
Corrigé (une durée n'est pas un numéro) : seules `INTELLIA` n1 et n4 bougent sur les
quatre panels. Ce dernier point n'a pas été contrôlé sur un panel vierge.

## 9. Résultats de la règle livrée

| | dev (122) | neuf (60) | neuf 2 (60) | neuf 3 (60) | total |
|---|---|---|---|---|---|
| résolutions lues | 325 | 183 | 162 | 199 | 869 |
| avis servis avant → après | 132 → 238 | 87 → 136 | 72 → 121 | 86 → 147 | 377 → 642 |
| « contre » avant → après | 5 → 7 | 5 → 5 | 10 → 9 | 0 → 3 | 20 → 24 |
| avis gagnés | 119 | 58 | 58 | 69 | 304 |
| avis devenus vides | 13 (4,0 %) | 9 (4,9 %) | 9 (5,6 %) | 8 (4,0 %) | 39 (4,5 %) |
| avis inversés | 2 | 2 | 1 | 2 | 7 |

- **C0** tenu : `KO` n3 passe de `AGAINST` à `FOR` ; ses résolutions 1, 2, 4, 5, 6
  et 8, vides, reçoivent leur avis.
- **C1** : les 24 « contre » servis portent tous sur une proposition d'actionnaire,
  phrase à l'appui. **Dix « contre » faux ne sont plus servis** : `KO` n3, `POWER
  INTEGRATIONS` n4, `PPG` n4, `DOMINION ENERGY` n1 à n3, `SYNOPSYS` n1 à n4. Trois
  « pour » faux deviennent « contre » : `ALBEMARLE` n6, `MERITAGE` n5, `NORTHROP` n4.
- **C2** : dépassé de peu sur le deuxième panel neuf (5,6 %), où quatre des neuf
  valeurs vidées sont les « contre » faux de `SYNOPSYS`.
- **Titres détenus et suivis** (dix circulaires lues) : `EOG`, `CRWD`, `PODD`
  identiques ; `TMDX` gagne trois avis, `ARDX` quatre, `ADBE` quatre « contre » sur
  des propositions d'actionnaires, `BSX` un. Seul `ARDX` n3 perd un « pour » : c'est
  un vote de fréquence. `KEX` et `MPWR` restent sans avis lu.

Ce que ça ne fait pas : lire « FOR all five current proposals » (aucun numéro), un
numéro romain (`NORWOOD`), ou un document sans titre numéroté (`BUTLER NATIONAL`).
L'intitulé de la résolution 8 de `KO` (des tirets), l'absence de la 7 et celle de
ses dirigeants restent ouverts (D212-3).
