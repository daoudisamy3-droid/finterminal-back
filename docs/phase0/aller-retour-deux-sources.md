# R89-2c — la règle de l'aller-retour à deux sources (Phase 0)

Sonde : `python -m scripts.measure_aller_retour_deux_sources` (`--fetch` relit
la BCE, Yahoo et FRED ; sans option, rejoue le gel
`aller-retour-deux-sources-gel.json`).

R89-2b (`#1494`, `docs/phase0/detail-devise-bce.md`) a trouvé un aller-retour
BCE réel (USD/CHF 2008-12-18, la Fed du 16/12) que la règle de R89-2 prend pour
un défaut, et a proposé une règle pensée **après** avoir vu ce cas. Cette
Phase 0 la met à l'épreuve sur un panel **neuf**, avec un **arbitre** que la
règle ne lit pas.

## La règle candidate (écrite le 2026-12-29, avant lecture)

Un **aller-retour** est un saut d'une séance au-delà du seuil, dont la séance
suivante efface au moins **80 %** en niveau (définition de R89-2, inchangée).
Il est vu sur une source A à la date J, de signe s et d'ampleur m.

Il est **confirmé** si la seconde source B porte, à l'une de ses séances
datées **J-1, J ou J+1** (calendrier de B), un mouvement d'une séance **de même
signe s** et d'ampleur **au moins m / 2**. Confirmé : un marché, servi tel quel
et nommé. Sinon **isolé** : un point de source, nommé, servi tel quel aussi
(B7 de R89-2b : on ne retire jamais un point d'une source officielle). La règle
ne change donc que le **libellé**, jamais la série.

Dans la route de R89-2d, A est la BCE et B est Yahoo. Ici la règle est jouée
**dans les deux sens** (BCE contre Yahoo, Yahoo contre BCE) : les allers-retours
BCE sont rares et sans doute presque tous réels, ceux de Yahoo sont pour
beaucoup des défauts (R89-2). Sans eux, la règle ne serait jamais éprouvée sur
un défaut.

## L'arbitre

**FRED, série H.10 de la Réserve fédérale** (cours acheteur de midi à New
York, une source que ni la BCE ni Yahoo ne recopient), lue par l'export public
`fredgraph.csv` sans clé. Verdict de l'arbitre pour un aller-retour (paire, J,
s, m) : **marché** si H.10 porte, à J-1, J ou J+1, un mouvement d'une séance de
signe s et d'ampleur au moins m / 2 ; **défaut** sinon ; **non jugé** si H.10
n'a aucune valeur entre J-3 et J+3 (série pas encore commencée ou trou).
L'arbitre applique la même tolérance que la règle : on ne compare pas deux
règles différentes.

## Panel, fixé avant lecture

Huit paires contre le dollar, **hors de `YAHOO_FOREX`** (le panel qui a fait
naître la règle), choisies parce que la BCE, Yahoo et H.10 servent les trois :

| paire | BCE (pour 1 EUR) | Yahoo | FRED H.10 |
|---|---|---|---|
| USD/SEK | SEK, USD | `USDSEK=X` | `DEXSDUS` |
| USD/NOK | NOK, USD | `USDNOK=X` | `DEXNOUS` |
| USD/MXN | MXN, USD | `USDMXN=X` | `DEXMXUS` |
| USD/ZAR | ZAR, USD | `USDZAR=X` | `DEXSFUS` |
| USD/BRL | BRL, USD | `USDBRL=X` | `DEXBZUS` |
| USD/KRW | KRW, USD | `USDKRW=X` | `DEXKOUS` |
| USD/SGD | SGD, USD | `USDSGD=X` | `DEXSIUS` |
| USD/INR | INR, USD | `USDINR=X` | `DEXINUS` |

Côté BCE, USD/X = (X pour 1 EUR) ÷ (USD pour 1 EUR), le même jour, jamais
comblé (`cross` de R89-2b). Seuil abaissé à **3 %** pour avoir des cas ; les
résultats au seuil de **5 %** (celui de la route) sont rendus à côté. Période :
toute la profondeur commune aux trois sources.

## Critères, posés AVANT toute lecture

- **E0 — les trois sources répondent** pour les huit paires. Sinon sortie 3,
  rien d'écrit.
- **E1 — assez de cas.** Au moins **10 allers-retours jugés par l'arbitre** au
  seuil de 3 %, dont au moins **3 « marché » et 3 « défaut »**. Sinon la règle
  n'est pas éprouvée : **non tranché**, la règle n'est pas adoptée.
- **E2 — accord global.** Le verdict de la règle (confirmé / isolé) est celui
  de l'arbitre (marché / défaut) sur **au moins 90 %** des allers-retours
  jugés, les deux sens confondus.
- **E3 — accord sur ce que la route servira.** Sur les seuls allers-retours
  **BCE** jugés : au moins **90 %** d'accord, et **aucun** cas « confirmé » que
  l'arbitre dit « défaut » (nommer un défaut comme un marché est l'erreur qui
  trompe ; l'inverse se lit encore comme une alerte).
- **E4 — information, ne décide pas.** Les deux cas de R89-2b rejoués avec la
  règle : USD/CHF 2008-12-18 et AUD/USD 2008-10-10 (prédits confirmés), les
  onze autres allers-retours Yahoo de R89-2 (prédits isolés), depuis les gels
  existants, sans relire le réseau. Limite : pour les allers-retours Yahoo, le
  gel de R89-2b ne garde le mouvement BCE qu'à la date J (pas J-1 ni J+1) ;
  la règle y est donc jouée sur une fenêtre plus étroite, et c'est dit.

**Décision, fixée d'avance.**

- E1, E2 et E3 tiennent : **la règle est adoptée** pour R89-2d. Chaque saut BCE
  au-delà de 5 % est servi tel quel, avec sa date ; un aller-retour y porte
  « confirmé par une seconde source » ou « isolé ».
- L'un manque : **la règle n'est pas adoptée**, et R89-2d sert chaque saut
  au-delà de 5 % nommé avec sa date, **sans qualifier** l'aller-retour (ni
  marché ni défaut). La route n'attend pas une autre règle : B7 de R89-2b
  sert déjà le point tel quel.

## Mesures du 2026-12-29 (16:02 UTC, depuis le poste, sans clé)

Protocole poussé au commit `77a2dc58` avant la lecture. Une seule lecture,
qui est le gel commité (19 Ko). Profondeur commune aux trois sources : de
2001-07-16 (SEK, NOK) ou 2003-12-01 (les six autres, début de Yahoo) au
2026-12-24.

| paire | allers-retours BCE (3 %) | allers-retours Yahoo (3 %) | désaccords |
|---|---|---|---|
| USD/SEK | 2 | 0 | 0 |
| USD/NOK | 0 | 8 | 0 |
| USD/MXN | 3 | 1 | 0 |
| USD/ZAR | 2 | 5 | 1 |
| USD/BRL | 9 | 22 | 4 |
| USD/KRW | 3 | 19 | 0 |
| USD/SGD | 0 | 0 | 0 |
| USD/INR | 0 | 4 | 0 |
| **total** | **19** | **59** | **5** |

- **E0 tenu** : les trois sources répondent pour les huit paires.
- **E1 tenu** : **78 allers-retours jugés**, aucun « non jugé » ; l'arbitre en
  dit 25 « marché » et 53 « défaut ».
- **E2 tenu** : la règle rend le verdict de l'arbitre sur **73 sur 78
  (93,6 %)**.
- **E3 manqué** : côté BCE, **16 sur 19 (84,2 %)**, et **trois cas
  « confirmés » que l'arbitre dit « défaut »**, tous sur le real brésilien :
  - 2008-11-27, -4,07 % : H.10 n'a **pas de valeur ce jour-là**
    (Thanksgiving) ; l'arbitre ne voit que le 26 et le 28 ;
  - 2015-09-24, +4,75 % : Yahoo porte +3,15 % ce jour-là, H.10 (midi à New
    York) +1,33 % seulement, puis les trois sources rendent 5 à 7,5 % le
    lendemain ;
  - 2025-04-09, +3,25 % : jour de la pause des droits de douane américains ;
    Yahoo +1,69 %, H.10 +1,11 %, puis -3,2 % et -1,8 % le lendemain.
  Les trois ressemblent plus à des limites de l'arbitre (jour férié, cours de
  midi qui ne voit pas un pic du matin européen) qu'à des défauts de la BCE —
  hypothèse que cette lecture ne prouve pas. **Ce n'est pas
  une raison d'adopter la règle** : le critère était fixé avant lecture, et le
  réécrire après coup serait ajuster le critère au résultat.
- Les deux autres désaccords sont côté Yahoo : USD/BRL 2015-09-24 (le même
  jour, vu de Yahoo, confirmé par la BCE, « défaut » pour l'arbitre) et
  USD/ZAR 2020-04-06, +4,21 %, « isolé » pour la règle et « marché » pour
  l'arbitre.
- **Au seuil de la route (5 %)**, information seulement : 18 allers-retours,
  **18 sur 18 d'accord**, 4 marchés et 14 défauts. Un seul est côté BCE
  (USD/BRL 2020-03-12, +5,06 %, confirmé et marché).
- **E4, comme prédit** : USD/CHF 2008-12-18 et AUD/USD 2008-10-10 confirmés,
  les onze autres allers-retours Yahoo de R89-2 isolés (fenêtre étroite côté
  Yahoo, voir la limite d'E4).
- Ce que la lecture montre de Yahoo, hors critères : des sauts de 10 % à 18 %
  effacés le lendemain au 1er janvier (USD/NOK 2019, 2020, 2021) et en série
  (USD/ZAR du 15 au 17 janvier 2025, USD/INR du 27 au 31 janvier 2012),
  qu'aucune des deux autres sources ne porte.

## Ce que ça tranche

**La règle n'est pas adoptée** (E3 manqué). Décision fixée d'avance,
appliquée : **R89-2d sert chaque saut BCE au-delà de 5 % avec sa date, tel
quel, sans dire s'il s'agit d'un marché ou d'un défaut.** La route n'attend
plus aucune règle : B7 de R89-2b sert déjà le point tel quel, et la
qualification de l'aller-retour reste hors de la réponse.

Pour rouvrir la qualification un jour, il faudrait un arbitre qui voie les pics
du matin européen (un cours de fin de journée de Francfort ou de Londres
libre), pas un nouveau seuil sur ce panel.

## Ce que cette Phase 0 ne fait pas

Rien dans `app/`. Elle ne choisit pas la seconde source servie par la route
(Yahoo, déjà lue par le dépôt, est celle que nomme la file), et ne juge pas
les sauts qui ne sont pas des allers-retours.
