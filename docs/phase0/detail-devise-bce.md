# R89-2b — la devise en détail : le taux de référence BCE contre Yahoo (Phase 0)

Sonde : `python -m scripts.measure_detail_devise_bce` (`--fetch` relit la BCE
et Yahoo ; sans option, rejoue le gel `detail-devise-bce-gel.json`).

R89-2 (`#1490`, `docs/phase0/detail-devise.md`) a validé le gabarit et refusé
la source : depuis 2011 la « clôture » Yahoo d'une paire est son cours
d'ouverture, et douze séances de 2008-2009 sont des allers-retours (août 2008
rangé jour et mois inversés). Cette Phase 0 mesure l'autre source déjà lue par
le dépôt : le **taux de référence de la Banque centrale européenne**, publié
chaque jour ouvré TARGET vers 14 h 15 (heure de Francfort),
`EXR.D.{devise}.EUR.SP00.A` (`app/services/ecb.py`), la devise cotée pour
1 EUR.

Panel : les dix paires de `YAHOO_FOREX`, aucune écartée d'avance. Sept séries
BCE (USD, JPY, GBP, CHF, CAD, AUD, NZD). Quatre paires se lisent directement
(EUR/USD, EUR/GBP, EUR/JPY, EUR/CHF) ; les six autres par croisement le même
jour : X/Y = (Y pour 1 EUR) / (X pour 1 EUR), par exemple
GBP/USD = USD/EUR ÷ GBP/EUR. Un croisement n'existe qu'aux dates où les deux
séries ont une valeur ; il n'est jamais comblé.

## Critères, posés le 2026-12-29 AVANT toute lecture

- **B0 — couverture.** Les sept séries répondent, et la première observation
  de chacune est au plus tard le **1999-01-04**.
- **B1 — trous.** Un jour ouvré (lundi à vendredi) sans valeur est un trou,
  sauf s'il est une fermeture TARGET (1er janvier, Vendredi saint, lundi de
  Pâques, 1er mai, 25 et 26 décembre). **Au plus 0,5 % des jours ouvrés** par
  série, chaque trou nommé. Par paire croisée : nombre de dates où une seule
  des deux séries a une valeur (le croisement y manque).
- **B2 — chocs datés au bon jour.** Pour chaque événement, le plus grand
  mouvement absolu d'une séance dans la fenêtre de cinq séances avant et après
  doit tomber **le jour même** :
  - 2011-09-06 (BNS, plancher à 1,20, annoncé vers 10 h) : EUR/CHF et USD/CHF ;
  - 2015-01-15 (BNS, fin du plancher, 10 h 30) : EUR/CHF et USD/CHF ;
  - 2016-06-24 (résultat du vote britannique, connu avant l'ouverture) :
    EUR/GBP et GBP/USD.
  Six cas sur six. Yahoo en mettait deux événements sur trois le lendemain
  (R89-2, diagnostic).
- **B3 — points aberrants BCE.** Mêmes règles que R89-2 (C3) : saut d'une
  séance au-delà de **5 %**, aller-retour si la séance suivante efface au moins
  **80 %** du saut. **Zéro aller-retour** sur les dix paires ; chaque saut
  listé et rapproché d'un événement daté.
- **B4 — accord de niveau avec Yahoo depuis 2011-01-01** (information, ne
  décide pas). Pour chaque date BCE J : écart relatif à la « clôture » Yahoo
  datée J, puis à celle de la séance Yahoo suivante. Médiane de l'écart absolu
  par alignement et par paire : **au plus 0,3 %** sur les dix (sinon un défaut
  d'unité ou de sens). Prédiction écrite d'avance : l'alignement « séance
  suivante » a la plus petite médiane sur au moins huit paires sur dix
  (14 h 15 à Francfort est plus près de la fin de journée J que de celle de
  J-1). Écarts de plus de 3 % listés, avec le côté qui porte l'aller-retour.
- **B5 — les douze allers-retours Yahoo de R89-2 vus par la BCE.** Mouvement
  BCE de la paire à ces dates. Prédiction : aucun au-delà de 5 %.
- **B6 — la règle des séances figées.** Suites d'au moins **5** fixings
  identiques, par paire. Règle tranchée d'avance selon le résultat :
  - toutes dans un régime daté (plancher EUR/CHF du 2011-09-06 au 2015-01-15)
    ou aucune : **on nomme la suite dans la réponse, on ne coupe jamais
    l'historique** ; la coupure de R89-1 reste une règle d'action et d'indice ;
  - une suite hors d'un régime daté : défaut de source, l'historique servi de
    la paire commence après elle (règle de R89-1), coupure écrite.
- **B7 — le point aberrant.** Si B3 donne zéro aller-retour : **servi tel
  quel**, et la route nommera tout saut de plus de 5 % avec sa date (on ne
  retire jamais un point d'une source officielle). Sinon : points nommés, la
  route reste fermée, comme pour Yahoo.
- **B8 — le coût.** Lecture à froid de chaque série complète : **au plus 5 s**.
  Réponse du moteur commun (`market_detail.compute`, découpage de R89-1b,
  baisses dans les deux sens comme l'exige C4 de R89-2) en JSON compact :
  **au plus 102 400 octets** pour la paire la plus lourde.
- **B9 — saisonnalité** (rejouée, note seulement) : même test que R89-2 (C5),
  2 000 mélanges, graine 89, sur les mois tirés des fixings BCE.

**Décision, fixée d'avance.** La BCE sert la vue détaillée d'une devise si B0,
B1, B2, B3 tiennent sur les dix paires et que B8 tient en taille. Base servie
alors : « taux de référence BCE (14 h 15, Francfort), sans portage de taux »,
mention obligatoire — un fixing indicatif n'est pas un cours négociable. Si
l'un manque, la route reste fermée et la cause est écrite.

## Mesures du 2026-12-29 (14:17 et 14:18 UTC, depuis le poste, sans clé)

Protocole poussé au commit `7fe69426` avant la lecture. Deux lectures : celle
de 14:17, puis celle de 14:18 qui ajoute le diagnostic de l'aller-retour et
**qui est le gel commité**. Tous les chiffres sont identiques, sauf la lecture
la plus longue (2,85 s puis 2,15 s).

| paire | fixings | B3 sauts > 5 % (allers-retours) | B4 médiane écart à Yahoo, J / séance suivante | B4 écarts > 3 % | C4 baisse max cours / inverse (écart) | B8 deux sens / au mois (octets) | B9 p |
|---|---|---|---|---|---|---|---|
| EUR/USD | 7 166 | 0 | 0,188 % / 0,195 % | 0 | -40,18 / -48,39 (8,2) | **91 119** / 37 719 | 0,362 |
| GBP/USD | 7 166 | 1 (0) | 0,207 % / 0,195 % | 1 | -49,70 / -34,63 (15,1) | 90 668 / 37 588 | 0,393 |
| USD/JPY | 7 166 | 0 | 0,198 % / 0,193 % | 4 | -43,80 / -53,77 (10,0) | 90 746 / 37 616 | 0,607 |
| USD/CHF | 7 166 | 4 (**1**) | 0,197 % / 0,202 % | 3 | -60,22 / -29,46 (30,8) | 90 905 / 37 624 | 0,274 |
| USD/CAD | 7 166 | 0 | 0,144 % / 0,203 % | 1 | -43,91 / -38,08 (5,8) | 90 629 / 37 503 | 0,500 |
| AUD/USD | 7 166 | 4 (0) | 0,277 % / 0,241 % | 1 | -47,56 / -56,31 (8,7) | 91 046 / 37 824 | 0,537 |
| NZD/USD | 7 166 | 2 (0) | 0,279 % / 0,257 % | 1 | -39,73 / -55,54 (15,8) | 91 078 / 37 818 | 0,529 |
| EUR/GBP | 7 166 | 1 (0) | 0,180 % / 0,151 % | 3 | -28,84 / -41,64 (12,8) | 90 972 / 37 761 | 0,359 |
| EUR/JPY | 7 166 | 3 (0) | 0,240 % / 0,199 % | 4 | -44,25 / -52,43 (8,2) | 90 894 / 37 628 | 0,179 |
| EUR/CHF | 7 166 | 2 (0) | 0,116 % / 0,111 % | 4 | -46,39 / -18,10 (28,3) | 89 943 / 37 383 | 0,898 |

- **B0 tenu** : les sept séries répondent, toutes du **1999-01-04** au
  2026-12-28, 7 166 fixings chacune, aux mêmes dates (aucune date où une seule
  jambe d'un croisement existe).
- **B1 tenu** : **2 trous** sur 7 166 jours ouvrés (0,028 %), les mêmes sur
  les sept séries, **1999-12-31 et 2001-12-31** — deux fermetures TARGET
  exceptionnelles (passage à l'an 2000, puis à l'euro fiduciaire) que la liste
  du protocole ne portait pas. 62 valeurs vides par série, toutes des jours de
  fermeture (sinon elles compteraient comme trous).
- **B2 tenu, six sur six** : chaque choc tombe le jour même, et c'est le plus
  grand mouvement de sa fenêtre. EUR/CHF -14,41 % le **2015-01-15** (Yahoo :
  le 16), +8,33 % le 2011-09-06 ; GBP/USD -7,84 % le **2016-06-24** (Yahoo :
  à la séance suivante, R89-2). Le fixing de 14 h 15 tombe après les deux annonces
  de la BNS et après le résultat du vote.
- **B3 manqué, d'un seul cas** : USD/CHF -5,48 % le **2008-12-18**, +5,40 % le
  2008-12-19. Tous les autres sauts sont datés : les deux décisions de la BNS,
  le vote britannique, octobre 2008 (AUD/USD quatre fois, NZD/USD, EUR/JPY le
  24), le 2007-08-16 (NZD/USD, débouclage des carry trades), le 2000-09-22
  (EUR/JPY, intervention concertée de soutien à l'euro).
- **B4 tenu en niveau, prédiction manquée** : médianes de 0,11 % à 0,28 %,
  sous 0,3 % sur les dix ; l'alignement « séance Yahoo suivante » est le plus
  proche sur **7 paires sur 10**, pas les huit prédites. Ce que les écarts de
  plus de 3 % montrent : la BCE a raison contre Yahoo à chaque fois qu'on peut
  trancher — EUR/GBP 2022-10-10 (Yahoo 0,9790, -10,4 % d'écart, le point
  isolé déjà nommé par R89-2), les chocs datés (Yahoo un jour en retard).
- **B5 : 11 des 12 allers-retours Yahoo sont absents de la BCE** (mouvement de
  0,1 % à 1,5 %) : ce sont des défauts de Yahoo. Le douzième, **AUD/USD
  2008-10-10, la BCE le voit aussi (-5,75 %)** : c'était un vrai mouvement de
  marché, que R89-2 laissait « sans moyen de trancher ».
- **B6 : la règle est tranchée** — deux suites figées, toutes deux sur
  EUR/CHF et **dans le plancher** (2012-07-23 au 2012-07-30, 6 fixings ;
  2015-01-08 au 2015-01-14, 5 fixings), aucune ailleurs. Donc : **on nomme la
  suite, on ne coupe jamais l'historique d'une devise.** La suite Yahoo de
  mai 2012 (R89-2) n'existe pas à la BCE.
- **B8 tenu** : lecture à froid de 1,0 à 2,85 s par série ; la paire la plus
  lourde, EUR/USD, pèse **91 119 octets** avec les deux blocs de baisses, sous
  les 102 400 (marge 11 %). La BCE commence plus tard que Yahoo pour USD/JPY
  (1999 contre 1996), d'où une réponse plus légère qu'en R89-2. La taille est
  prise avec l'enveloppe de R89-2 (`"source": "yfinance"`) : servie sous
  `"ecb"`, elle pèserait cinq octets de moins.
- **B9 : zéro paire sur dix sous 5 %.** EUR/GBP passe de p = 0,047 sur Yahoo à
  0,359 sur la BCE : la seule « saisonnalité » vue en R89-2 tenait à la
  source. La note dira que les écarts mensuels ne se distinguent pas du hasard.
- C4 rejoué : les dix paires sont maintenant au-delà de 5 points d'écart
  entre les deux sens (USD/CAD 5,8) ; les deux blocs de baisses restent requis.

## Diagnostic, hors critères : l'aller-retour du 18 décembre 2008

Rejoué par la sonde (fonction `trip_context`, clé `trip_context` du gel).

| date | USD/CHF BCE | USD pour 1 EUR | CHF pour 1 EUR | USD/CHF Yahoo |
|---|---|---|---|---|
| 2008-12-16 | 1,1552 | 1,3690 | 1,5814 | 1,1199 |
| 2008-12-17 | 1,1125 | 1,4059 | 1,5640 | 1,0733 |
| **2008-12-18** | **1,0515** | **1,4616** | 1,5368 | 1,0786 |
| 2008-12-19 | 1,1082 | 1,3940 | 1,5448 | 1,1009 |

C'est un **mouvement de marché, pas un point de source** : la Fed a ramené
ses taux à 0-0,25 % le 16 décembre 2008, l'euro est monté à 1,4616 dollar au
fixing du 18 puis a rendu 4,6 % le 19. Les deux jambes BCE bougent dans le
sens attendu, et Yahoo porte la même baisse un jour plus tôt (-4,2 % le 17,
sa clôture de l'époque étant une vraie fin de journée), moins profonde parce
qu'elle ne tombe pas à la même heure. Le seuil de 80 % de R89-2 a été écrit
pour attraper les dates inversées de Yahoo ; un fixing pris à l'heure du pic
d'un aller-retour réel le déclenche aussi.

## Ce que ça tranche

**La BCE est la bonne source, mais la route ne s'ouvre pas encore** : la
décision fixée d'avance demandait zéro aller-retour (B3), il y en a un, et
B7 renvoie alors à une règle de traitement. Le diagnostic dit laquelle
manque : distinguer un aller-retour **confirmé par une seconde source** (un
marché) d'un aller-retour **isolé** (un défaut). Sur ce qui a été lu ici, la
règle rendrait : USD/CHF 2008-12-18 et AUD/USD 2008-10-10 confirmés, les onze
autres allers-retours Yahoo isolés. Cette règle a été pensée **après** avoir vu
le cas ; elle ne s'adopte pas sur ce seul panel. Suite : **R89-2c**, la règle
écrite avec ses critères avant une lecture neuve, puis **R89-2d**, la route
sur la BCE (base « taux de référence BCE, 14 h 15 à Francfort, sans portage »,
suites figées nommées sans coupure, deux blocs de baisses, note de
saisonnalité « zéro paire sur dix »).

## Relecture à la livraison de R89-2d (2026-12-29, 16:50 à 17:15 UTC)

**B8 avait été pris sur l'adresse sans borne, et c'est elle seule qui est
rapide.** La route, écrite d'abord avec des bornes (1999 à la veille), a vu la
série JPY dépasser trois fois les 30 s du client. Sondé depuis le poste, sept
devises chacune :

| adresse | première demande | répétée |
|---|---|---|
| sans borne, JSON | 0,95 à 1,66 s (1,09 Mo) | 0,47 à 0,52 s |
| sans borne, CSV | — | 0,64 à 0,83 s |
| bornée (1999 à J-1 ou J-2), JSON | 16 à 41 s | 0,59 s |
| bornée, CSV | 26 à 36 s | — |

Une borne de fin qui change chaque jour rend donc chaque lecture froide : la
route lit la série entière sans borne (`EcbClient.get_reference_history`, une
heure de cache). Relue ainsi sur les dix paires, coupée au 2026-12-28 :
**0 écart** au gel (fixings, premier et dernier jour, sauts et leur variation,
suites figées, baisses et leurs dates dans les deux sens, dates des fins de
mois) ; 92 268 octets au plus lourd (AUD/USD) sous l'enveloppe servie
`"ecb"`, chaque série portant sa source. Le saut EUR/CHF du 2015-01-15 vaut
-14,4047 % : le « -14,41 » du tableau B2 est l'arrondi à deux décimales d'un
-14,405 déjà arrondi.

## Ce que cette Phase 0 ne fait pas

Rien dans `app/`. Elle ne mesure pas le portage, ne compare pas la BCE à une
troisième source (WM/Reuters n'est pas libre), et ne relit pas les paires
hors du panel de `YAHOO_FOREX`.
