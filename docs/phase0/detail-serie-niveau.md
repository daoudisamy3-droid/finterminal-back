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
