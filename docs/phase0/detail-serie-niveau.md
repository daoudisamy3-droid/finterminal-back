# R89-4 — la vue détaillée d'un taux, d'un taux réel ou d'un écart de crédit (Phase 0)

Sonde : `python -m scripts.measure_detail_serie_niveau` (`--fetch` relit
l'export public de FRED, sans clé ; sans option, rejoue le gel
`detail-serie-niveau-gel.json`).

R79, R89-1, R89-2 et R89-3 ont servi des **prix** : rendement mensuel, baisse
depuis le plus haut, saisonnalité. Un taux, un taux réel ou un écart de crédit
est un **niveau** : 5 % → 5,5 % n'est pas « +10 % », c'est « +0,5 point », et
une « baisse depuis le plus haut » d'un taux ne décrit la perte de personne. Le
moteur commun `market_detail.compute` n'est donc **pas** porté ici ; cette
Phase 0 mesure ce qu'un gabarit de niveau doit servir à la place : variations
en points, plus haut et plus bas datés, rang de la valeur du jour dans son
histoire, épisodes sous zéro des écarts de courbe, fréquence native, et ce que
pèse le tout.

**Découpage.** La ligne de la file couvrait « taux, taux réels, crédit et
autres séries macro ». Les « autres séries macro » (emploi, liquidité, stress,
incertitude, profits) sont des niveaux d'une autre nature (unités en personnes
ou en dollars, révisions à lire dans ALFRED) et la courbe zone euro vit chez la
BCE : elles passent à **R89-5**. R89-4 ne mesure que les trois groupes ci-dessous.

## Critères, posés le 2026-12-30 AVANT toute lecture

Panel : **les 37 clés des groupes `rates`, `real_rates` et `credit`** de
`app/services/macro_extended.py` (`GROUPS`), toutes lues, aucune écartée
d'avance. Séries d'appoint, lues seulement pour C3 à C5 : `USREC` (récessions
NBER), `GS10`, `AAA`, `BAA` (moyennes mensuelles longues), `CPIAUCSL` (prix à la
consommation).

- **C0 — profondeur et fréquence.** Pour chaque série : première et dernière
  date, nombre de valeurs, nombre de dates sans valeur (jours fériés marqués
  vides par FRED : une absence, jamais un zéro). Fréquence native lue **sur les
  dates** (écart médian entre deux valeurs : 1 à 3 jours = quotidienne, 7 =
  hebdomadaire, 28 à 31 = mensuelle, 89 à 92 = trimestrielle) et comparée à la
  fréquence du registre ; chaque désaccord est nommé. Les séries ICE BofA : leur
  première date est relevée et comparée à la note servie (« Premier point
  mesuré : 2023-09-18 ») ; un écart rend la note fausse, et c'est une dette.
- **C1 — points, jamais pourcentages.** Nombre de séries dont le minimum
  historique est **≤ 0**, et dont il est **< 0,5**. Une seule série à ≤ 0, et
  toute variation de la famille se sert **en points** (une variation en % d'une
  valeur qui passe par zéro n'existe pas) ; la règle vaut pour les 37, même
  celles qui n'y passent pas, pour qu'un écran ne mélange pas deux unités.
- **C2 — le rang du jour.** Pour chaque série d'au moins 20 ans : rang
  centile de la dernière valeur sur tout l'historique, et sur les dix dernières
  années. Si l'écart dépasse **25 points de centile** pour au moins **un tiers**
  de ces séries, la vue sert les deux rangs, fenêtre nommée ; sinon le rang
  sur tout l'historique seul.
- **C3 — les épisodes sous zéro des écarts de courbe** (`SPREAD_10Y_2Y`,
  `SPREAD_10Y_3M`, et toute autre série du panel qui passe sous zéro et dont
  l'unité est un écart). Deux comptes : **naïf** (chaque suite de séances sous
  zéro est un épisode) et **fusionné** (deux suites séparées par au plus
  **20 séances** au-dessus de zéro n'en font qu'une). Si le compte naïf dépasse
  **deux fois** le compte fusionné sur l'un des deux écarts de courbe, la règle de
  fusion est retenue et écrite ; sinon les épisodes se servent tels quels. Puis,
  pour chaque épisode fusionné d'au moins 20 séances : le premier mois de
  récession NBER (`USREC` passe de 0 à 1) qui commence **après** le début de
  l'épisode, et le délai en mois. C'est un fait daté du passé, pas une
  prévision : aucun délai moyen n'est extrapolé au présent.
- **C4 — l'historique long en mensuel.** FRED publie des moyennes mensuelles
  plus anciennes que les quotidiennes : `AAA` et `BAA` depuis 1919 (quotidiennes
  `DAAA`, `DBAA`), `GS10` depuis 1953 (quotidienne `DGS10`). Sur les mois
  communs, la moyenne des séances quotidiennes est comparée à la série
  mensuelle. À **0,02 point près sur au moins 99 % des mois**, la série mensuelle
  peut prolonger l'historique AVANT le premier jour quotidien, dans un **bloc
  séparé** nommé « moyenne mensuelle », jamais recousue au quotidien. En deçà,
  elle n'est pas servie.
- **C5 — le taux réel « approché » avant 2003.** `GS10` moins le glissement
  annuel de `CPIAUCSL`, comparé à la moyenne mensuelle de `DFII10` sur les mois
  communs. Écart absolu médian **≤ 0,5 point** : l'approximation peut figurer
  sur le même graphique, nommée « calcul » ; **entre 0,5 et 1 point** : bloc à
  part, jamais appelé « taux réel » ; **au-delà de 1 point** : pas servie.
- **C6 — la taille.** Réponse candidate, en JSON compact : historique complet
  à la semaine (dernière valeur de chaque semaine) pour une série quotidienne,
  à la fréquence native sinon ; variations en points sur 1 mois, 3 mois, 1, 5
  et 10 ans ; plus haut et plus bas datés ; rang(s) de C2 ; épisodes de C3 ;
  bloc mensuel de C4 s'il passe ; métadonnées (source, date de début,
  fréquence). Au plus **102 400 octets** pour la série la plus lourde ; au-delà,
  l'historique passe au mois et la taille est remesurée.
- **C7 — la source servie.** Les 20 dernières valeurs de `TREASURY_10Y` et de
  `BAA_SPREAD_10Y` lues au MCP (`macro_us_series`, 2026-12-30 vers 02:20 UTC,
  transcrites dans la sonde) contre l'export public, aux mêmes dates : **0
  écart** attendu. Un seul écart, et l'export public ne vaut pas pour la
  production : la mesure s'arrête là.

## Mesures du 2026-12-30 (02:16 UTC, depuis le poste, sans clé)

Protocole poussé au commit `ac33cac3` avant la lecture. Une seule lecture,
celle du gel commité. 42 séries lues, 0,05 à 0,40 s chacune.

| groupe | séries | depuis | valeurs (max) | min ≤ 0 | taille à la semaine, la plus lourde |
|---|---|---|---|---|---|
| courbe et taux directeurs (`rates`) | 19 | 1962-01-02 (1, 3, 5, 10, 20 ans) | 16 231 | 6 | 70 074 o (10 ans, bloc mensuel compris) |
| taux réels et points morts (`real_rates`) | 6 | 2003-01-02 (30 ans : 2010-02-22) | 6 001 | 4 | 25 768 o |
| crédit (`credit`) | 12 | 1983-01-03 (Aaa) ; ICE 2023-12-31 | 11 040 | 3 | 59 355 o (Aaa) |

- **C7 tenu, en premier** : 0 écart sur 19 valeurs du 10 ans et 20 de l'écart
  Baa ; le 25/12 est servi « . » par le MCP et absent de l'export, une absence
  des deux côtés. L'export public vaut pour la production : la suite se lit.
- **C0 tenu pour la fréquence** : les 37 fréquences lues sur les dates sont
  celles du registre (35 quotidiennes, écart médian 1 jour ; deux SLOOS
  trimestrielles, 91,5 jours). Les jours fériés sont des dates sans valeur
  (724 sur le 10 ans, 2 413 sur le 20 ans). Le 20 ans a en plus **un trou de
  2 466 jours, du 1986-12-31 au 1993-10-01** (relu hors gel) : la vue le
  nomme, ne le comble pas, et son graphique ne le relie pas. **Mais la note ICE servie est fausse** : les six séries ICE commencent
  au **2023-12-31**, pas au 2023-09-18 que `ICE_LICENSE_NOTE` annonce. La
  fenêtre de trois ans glisse avec le temps ; une date écrite en dur se périme
  donc d'elle-même. Dette **D307**, rien corrigé ici.
- **C1 : 13 séries sur 37 passent à zéro ou dessous** (bons à 1 et 3 mois en
  2008, borne basse des Fed funds, les trois taux réels, le point mort à 5 ans
  à -2,24 le 2008-11-28, la prime de terme, l'écart Aaa à -0,44 en 1984, les
  deux SLOOS), 25 sous 0,5. **Toute variation de la famille se sert en points.**
- **C2 : 13 séries sur 26 de vingt ans et plus** (seuil 8,7) ont un rang du
  jour qui change de plus de 25 points selon la fenêtre. Le 10 ans est au
  **46,7ᵉ centile depuis 1962 et au 98,8ᵉ sur dix ans** : les deux disent vrai,
  et un seul tromperait. **La vue sert les deux rangs, fenêtre nommée.**
- **C3 : la fusion est retenue.** 10 ans - 2 ans : **44 épisodes naïfs, 14
  fusionnés** ; 10 ans - 3 mois : **53 et 16**. Épisodes fusionnés d'au moins
  20 séances, et le premier début de récession NBER qui suit :

  | écart | épisode | séances sous zéro | récession suivante (délai) |
  |---|---|---|---|
  | 10a-2a | 1978-08-18 → 1980-05-01 | 423 | 1980-02 (18 mois) |
  | 10a-2a | 1980-09-12 → 1981-11-05 | 281 | 1981-08 (11) |
  | 10a-2a | 1981-12-28 → 1982-07-16 | 119 | 1990-08 (**104**) |
  | 10a-2a | 1988-12-13 → 1989-06-29 | 132 | 1990-08 (20) |
  | 10a-2a | 1989-08-11 → 1989-11-06 | 42 | 1990-08 (12) |
  | 10a-2a | 1998-05-26 → 1998-07-27 | 27 | 2001-04 (35) |
  | 10a-2a | 2000-02-02 → 2000-12-28 | 227 | 2001-04 (14) |
  | 10a-2a | 2005-12-27 → 2006-03-29 | 35 | 2008-01 (25) |
  | 10a-2a | 2006-06-08 → 2007-03-20 | 185 | 2008-01 (19) |
  | 10a-2a | 2022-07-06 → 2024-09-05 | 539 | aucune à ce jour |
  | 10a-3m | 1989-05-22 → 1989-08-25 | 60 | 1990-08 (15) |
  | 10a-3m | 1989-10-27 → 1989-12-28 | 38 | 1990-08 (10) |
  | 10a-3m | 2000-07-07 → 2001-02-09 | 134 | 2001-04 (9) |
  | 10a-3m | 2006-07-17 → 2007-05-29 | 218 | 2008-01 (18) |
  | 10a-3m | 2019-05-13 → 2019-10-10 | 99 | 2020-03 (10) |
  | 10a-3m | 2022-10-18 → 2024-12-12 | 535 | aucune à ce jour |
  | 10a-3m | 2025-02-26 → 2025-09-15 | 85 | aucune à ce jour |

  Deux limites de la règle écrite, nommées et non tranchées ici : **le délai de
  104 mois** (l'épisode de fin 1981 commence pendant la récession de 1981-82,
  et la « suivante » est celle de 1990) n'a pas le sens des autres ; et la
  règle s'applique aussi à la prime de terme (9 épisodes) et à l'écart Aaa
  (2), qui ne sont pas des inversions de courbe. La route servira les dates
  et les délais tels quels pour les deux écarts de courbe seulement, sans
  moyenne ni extrapolation au présent.
- **C4 tenu sur les trois** : 100 % des mois communs à 0,02 point (pire écart
  0,005 pour le 10 ans, 0,0095 pour Aaa, 0,0129 pour Baa). Le bloc « moyenne
  mensuelle » ajoute **105 mois avant 1962** au 10 ans (depuis 1953-04), **768
  mois** à Aaa et **804** à Baa (depuis 1919-01). Il reste séparé du quotidien.
- **C5 : 0,65 point d'écart médian** entre le 10 ans moins l'inflation sur un an
  et le taux réel des TIPS, sur 285 mois depuis 2003 (9 mois sur 10 sous 2,68
  points ; écart signé médian -0,24). Entre 0,5 et 1 point : **bloc à part,
  jamais appelé « taux réel »**, nommé « 10 ans moins inflation sur un an,
  calcul », depuis 1953-04.
- **C6 tenu** : la plus lourde est le 10 ans, **70 074 octets** à la semaine avec
  son bloc mensuel, sous les 102 400 (marge 31,6 %) ; 17 856 au mois. Le
  quotidien entier ne passe pas (326 658). Les ICE pèsent 3 600 octets.

## Ce que ça tranche

**Le gabarit de niveau passe, et la route peut s'ouvrir (R89-4b)**, sur le
client FRED déjà en place (C7) : historique à la semaine pour les quotidiennes,
fréquence native sinon ; variations en points sur 1 et 3 mois, 1, 5 et 10 ans
(C1) ; plus haut et plus bas datés ; deux rangs, depuis l'origine et sur dix
ans (C2) ; épisodes sous zéro des deux écarts de courbe avec la fusion à 20
séances et la récession suivante datée (C3) ; bloc « moyenne mensuelle » pour
le 10 ans, Aaa et Baa (C4) ; bloc « 10 ans moins inflation, calcul » sur la vue
du taux réel à 10 ans (C5). Chaque série sert sa source, sa date de début et sa
fréquence (P14). La note ICE se corrige à part (D307).

## Relecture à la livraison de R89-4b (2026-12-30, vers 03:00 UTC)

`GET /api/v1/macro/us/series/{clé}/detail` et l'outil `macro_us_series_detail`
(`app/services/macro_level_detail.py`). Le module servi, rejoué sur l'export
public des 37 séries (`mesures/verif_r89_4b.py`, hors dépôt) : **0 écart au
gel** — début, nombre de valeurs, plus haut et plus bas datés, les deux rangs,
les cinq variations en points, épisodes fusionnés et récession suivante, comptes
naïf et fusionné. Bloc mensuel : 10 ans depuis 1953-04 (105 mois), Aaa depuis
1919-01 (768), Baa (804). « 10 ans moins inflation, calcul » : 882 mois depuis
1953-04. Plus lourd : le 10 ans, **70 946 octets** sous l'enveloppe servie
(43 350 pour le taux réel à 10 ans avec son calcul).

Deux choses vues en livrant :

- **Le seul épisode commencé pendant une récession est celui du 1981-12-28** :
  la limite « 104 mois » de C3 se lit donc dans le payload
  (`starts_during_recession: true`) au lieu d'être tue ou recalculée.
- **Le 30 ans n'a pas de trou chez FRED** : 12 461 valeurs depuis 1977, 1 250
  entre 2002 et 2006, plus grand écart 5 jours. Le commentaire de
  `CURVE_REFERENCE_KEY` (« le 30 ans 2002-2006 ») est donc inexact ; seul le
  20 ans a un trou nommé (1986-12-31 → 1993-10-01). Rien corrigé ici.

**Pas mesuré, à relire au MCP après déploiement** : la lecture à froid par
l'API FRED (le gel a lu l'export CSV, 0,05 à 0,40 s par série). Le 10 ans
entier dépasse le plafond d'écriture du cache, donc c'est le payload calculé
qui se cache (6 h pour une quotidienne). Relecture attendue :
`macro_us_series_detail("TREASURY_10Y")`, rangs 46,7 et 98,8 au 2026-12-28 si
aucune séance n'a été publiée depuis, bloc mensuel depuis 1953-04.

## Ce que cette Phase 0 ne fait pas

Elle ne touche pas `app/`, ne mesure ni les « autres séries macro » ni la
courbe zone euro (R89-5), ne lit pas les révisions (ALFRED), et ne dit rien de
ce qu'une inversion annonce : les délais sont des faits passés, datés.
