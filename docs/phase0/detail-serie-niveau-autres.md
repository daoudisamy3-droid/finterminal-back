# R89-5 — la vue détaillée des autres séries macro et de la courbe zone euro (Phase 0)

Sonde : `python -m scripts.measure_detail_serie_niveau_autres` (`--fetch`
relit l'export public de FRED, ALFRED et la BCE, sans clé ; sans option,
rejoue le gel `detail-serie-niveau-autres-gel.json`).

R89-4 a tranché le gabarit des **taux** (`docs/phase0/detail-serie-niveau.md`) :
variations en points, plus haut et plus bas datés, deux rangs, épisodes sous
zéro fusionnés, et R89-4b l'a servi pour 37 séries. Il reste deux familles que
R89-4 a sorties de son périmètre :

- **les autres séries macro** du registre (emploi, liquidité de la Fed,
  stress, incertitude, profits) : des niveaux en personnes, en dollars ou en
  indice, où une variation en % peut avoir un sens, et dont certaines sont
  **révisées** après leur première publication ;
- **la courbe zone euro** de la BCE (`macro_eu_curve`), servie aujourd'hui à
  trois dates seulement (le jour, un mois, un an), dont l'historique remonte
  au 2004-09-06.

Cette Phase 0 mesure si le gabarit de R89-4 vaut pour elles, et ce qu'il faut
y changer. Rien dans `app/`.

## Panel, fixé avant lecture

**FRED : les 41 clés des groupes `liquidity` (5), `cycle` (13), `stress` (4),
`profits` (2), `uncertainty` (6) et `uncertainty_topics` (11)** de
`app/services/macro_extended.py` (`GROUPS`), toutes lues, aucune écartée
d'avance.

**Écarté d'avance, et pourquoi : le groupe `commodities`** (WTI, Brent, Henry
Hub, cuivre, minerai de fer). Ce sont des **prix**, pas des niveaux ; leur vue
détaillée existe déjà sur le moteur des prix (R89-3b, `markets_commodity_detail`,
avec la référence mensuelle Banque mondiale). Les remesurer ici reviendrait à
leur appliquer le mauvais gabarit.

**BCE : les 22 séries de la courbe servie**, onze maturités (3 mois à 30 ans,
famille `SR_`, taux zéro-coupon au comptant) dans les deux variantes de
notation servies (`aaa` = `G_N_A`, `all_ratings` = `G_N_C`),
`app/services/euro_curve.py`.

## Critères, posés le 2026-12-30 AVANT toute lecture

- **C0 — profondeur et fréquence.** Pour chaque série : première et dernière
  date, nombre de valeurs, dates sans valeur. Fréquence lue **sur les dates**
  (écart médian, mêmes bornes que R89-4 : 1 à 3 jours quotidienne, 4 à 8
  hebdomadaire, 28 à 31 mensuelle, 89 à 92 trimestrielle) et comparée au
  registre ; chaque désaccord est nommé. L'incertitude quotidienne est servie
  « sept jours sur sept » (`EPU_DAILY_NOTE`) : son écart médian doit valoir 1
  et ses dates sans valeur 0, sinon la note est fausse.
- **C1 — l'unité d'une variation.** Une série `rate_like` du registre (taux,
  solde, indice de stress centré sur zéro, indicateur 0/1) se sert **en
  points**, comme R89-4. Pour les autres (`rate_like = False`) : nombre de
  séries dont le minimum historique est **≤ 0**. Règle fixée d'avance : une
  série non `rate_like` reçoit sa variation **en % seulement si toute son
  histoire est strictement positive** ; sinon sa variation se sert dans son
  unité propre (personnes, dollars, points d'indice) et jamais en %, la raison
  nommée. La variation dans l'unité propre est servie dans tous les cas.
  Courbe zone euro : des taux, donc en points, et on compte les maturités
  passées sous zéro.
- **C2 — le rang du jour, et les séries de tendance.** Deux mesures.
  **C2a**, la règle de R89-4 reprise telle quelle : pour chaque série d'au moins
  20 ans, rang centile de la dernière valeur sur tout l'historique et sur dix
  ans ; si l'écart dépasse **25 points** pour au moins **un tiers** de ces
  séries, deux rangs, fenêtre nommée ; sinon le rang sur tout l'historique
  seul. **C2b**, propre aux niveaux : une série qui croît avec l'économie
  (emplois, bilan de la Fed, profits en dollars courants) est presque toujours
  à son plus haut, et son rang ne dit alors que « l'économie a grandi ». Pour
  chaque série non `rate_like`, à chacune des dix dernières fins d'année, rang
  de la valeur dans son historique **jusqu'à cette date**. **Au moins 8 fins
  d'année sur 10 au 90ᵉ centile ou plus** : série « de tendance », et la vue
  ne lui sert **aucun rang** (les variations et le plus haut daté restent).
  La liste est nommée.
- **C3 — les révisions, lues dans ALFRED.** Séries publiées puis révisées :
  `PAYEMS`, `ICSA`, `CCSA`, `JTSJOL`, `JTSQUR`, `INDPRO`, `TCU`, `NEWORDER`,
  `UMCSENT`, `CP`, `CPATAX`. Deux millésimes : celui en vigueur le
  **2025-12-30** et le dernier. Sur les observations **datées de 2025**
  présentes dans les deux : part des valeurs changées, et rapport entre la
  révision médiane (en valeur absolue) et la variation médiane d'une période à
  la suivante (en valeur absolue, sur le millésime récent, 2015 à 2025). Règle
  fixée d'avance : **rapport ≥ 0,25** pour une série, et sa vue doit servir la
  date de publication de la dernière valeur (`realtime_start`) et dire que les
  valeurs récentes sont révisables, chiffre mesuré à l'appui ; **sous 0,25**,
  une note générique suffit. ALFRED muet ou incomplet (une colonne demandée
  absente : le plafond de 12 colonnes rend 200 sans erreur, doctrine) : C3
  **non mesuré**, dit tel quel, et la route ne promet rien sur les révisions.
- **C4 — les inversions de la courbe zone euro.** Écarts 10 ans - 2 ans et
  10 ans - 3 mois recalculés sur les séries BCE, par variante, comme le fait
  `euro_curve._spreads`. Compte naïf et compte fusionné à **20 séances**
  (règle de R89-4) ; la fusion est retenue si le naïf dépasse **deux fois** le
  fusionné sur l'un des quatre écarts. **Aucune récession n'est datée** à la
  suite d'un épisode européen : aucune série de datation des récessions de la
  zone euro n'est lue ici, et l'indicateur NBER est américain. Les épisodes se
  servent avec leurs dates et leur nombre de séances, c'est tout.
- **C5 — la taille.** Réponse candidate en JSON compact, au gabarit de R89-4
  (historique à la semaine pour une quotidienne, fréquence native sinon,
  variations, extrêmes datés, rang(s), épisodes). Au plus **102 400 octets**
  pour la plus lourde ; au-delà, historique au mois et taille remesurée.
- **C6 — la source servie, en premier.** Lu au MCP le 2026-12-30 vers 04:25
  UTC et transcrit dans la sonde : `NONFARM_PAYROLLS` (12 dernières valeurs,
  millésime 2026-12-04), `VIX` (20 dernières), et `macro_eu_curve` (les onze
  maturités des deux variantes au 2026-12-28, et le 10 ans aux dates
  `1m_ago` 2026-11-27 et `1y_ago` 2025-12-24). Contre l'export public, aux
  mêmes dates : **0 écart** attendu (à 1e-9 près pour la BCE, dont le MCP sert
  dix décimales). Un seul écart, et la source lue ne vaut pas pour la
  production sur cette famille : ses mesures s'arrêtent là.

## Mesures du 2026-12-30 (04:20 UTC, depuis le poste, sans clé)

Protocole poussé au commit `4dee6116` avant la lecture. Une seule lecture,
celle du gel commité : 41 séries FRED, 11 paires de millésimes ALFRED, 22
séries BCE, 0,06 à 4,6 s chacune.

| famille | séries | depuis | plus lourde à la semaine ou au natif |
|---|---|---|---|
| liquidité de la Fed | 5 | 2002-12-18 (ON RRP : 2003-02-07) | 31 658 o (bilan) |
| cycle et emploi | 13 | 1854-12 (NBER) ; emplois 1939-01 ; production 1919-01 | 78 833 o (demandeurs en cours, hebdomadaire depuis 1967) |
| stress | 4 | 1971-01-08 (NFCI) ; VIX 1990-01-02 | 63 537 o (NFCI) |
| profits | 2 | 1947-01-01 | 7 896 o |
| incertitude, ensemble et sujets | 17 | 1900-01 (presse) ; quotidienne 1985-01-01 | 47 879 o (quotidienne) |
| courbe zone euro | 22 | 2004-09-06, 5 704 séances | 39 443 o (AAA 3 mois) |

- **C6 tenu, en premier** : 0 écart sur 12 valeurs des emplois, 20 du VIX, et
  13 points de courbe par variante (onze maturités au 2026-12-28, le 10 ans au
  2026-11-27 et au 2025-12-24), à 1e-9 près. Les sources lues valent pour la
  production : la suite se lit.
- **C0 tenu** : les 41 fréquences lues sur les dates sont celles du registre.
  L'incertitude quotidienne a bien 0 date sans valeur et un écart médian d'un
  jour : la note « sept jours sur sept » est juste. Deux séries ont des dates
  sans valeur à nommer et à ne pas combler : l'ON RRP (2 836, la facilité était
  fermée ou inutilisée sur de longues périodes) et la confiance du Michigan
  (210, publiée par trimestre avant 1978).
- **C1 : 3 séries sur les 32 non `rate_like` touchent zéro** — l'ON RRP (0,0 le
  2019-11-25), et les incertitudes « dette souveraine » et « réglementation
  financière » (les zéros réels de `EPU_REAL_ZERO_NOTE`). **Elles n'ont pas de
  variation en %**, seulement dans leur unité, raison nommée. Les 29 autres
  reçoivent les deux. Côté `rate_like`, six passent à zéro ou dessous (Sahm,
  probabilité de récession, NBER, NFCI, ANFCI, STLFSI) : en points, comme
  prévu. **Courbe zone euro : 19 maturités sur 22 sont passées sous zéro**
  (toutes sauf 15, 20 et 30 ans « toutes notations ») ; le 3 ans AAA est
  descendu à -1,0021 le 2020-03-09. Variations en points.
- **C2a : un seul rang.** 4 séries sur 41 de vingt ans et plus (seuil 13,7)
  changent de plus de 25 points de centile selon la fenêtre (bilan de la Fed,
  réserves, NBER, taux de démissions) ; côté zone euro 3 sur 22 (15, 20 et
  30 ans AAA). **Contrairement aux taux de R89-4, la vue sert le rang sur tout
  l'historique seul.** Un cas au bord, nommé : le 10 ans AAA est au 72,7ᵉ
  centile depuis 2004 et au 97,6ᵉ sur dix ans, 24,9 points d'écart, juste sous
  le seuil. La règle s'applique telle qu'écrite.
- **C2b : 7 séries de tendance**, sans rang servi : emplois salariés (au
  100ᵉ centile 8 fins d'année sur 10), production industrielle, les deux
  profits, l'incertitude « presse depuis 1900 » et les deux incertitudes
  mondiales. Les quatre dernières ne « croissent » pas avec l'économie, et
  c'est un résultat : leur niveau est au-dessus de 90 % de leur passé presque
  chaque année depuis 2016, et un rang « 97ᵉ centile » ne distinguerait pas
  2026 de 2018. Le bilan de la Fed (8 fins d'année sur 10 sous 90, sauf 2020
  à 2022) n'en est pas.
- **C3 : 7 séries sur 11 sont révisées au-delà du seuil**, et ALFRED a rendu
  les deux colonnes demandées pour chacune. Révision médiane des valeurs
  datées de 2025, rapportée à la variation médiane d'un mois au suivant :

  | série | valeurs changées | révision médiane | variation médiane | rapport |
  |---|---|---|---|---|
  | emplois salariés (`PAYEMS`) | 11 / 11 | 961 000 emplois | 218 000 | **4,41** |
  | taux d'utilisation des capacités (`TCU`) | 11 / 11 | 0,93 pt | 0,33 pt | **2,81** |
  | offres d'emploi (`JTSJOL`) | 10 / 10 | 302 500 | 250 000 | **1,21** |
  | production industrielle (`INDPRO`) | 11 / 11 | 0,44 pt d'indice | 0,39 | **1,12** |
  | taux de démissions (`JTSQUR`) | 6 / 10 | 0,1 pt | 0,1 pt | **1,00** |
  | profits avec ajustements (`CPATAX`) | 3 / 3 | 22,1 Md$ | 55,6 Md$ | **0,40** |
  | profits sans ajustements (`CP`) | 3 / 3 | 23,9 Md$ | 75,5 Md$ | **0,32** |
  | demandeurs en cours (`CCSA`) | 40 / 50 | 2 500 | 18 000 | 0,14 |
  | inscriptions au chômage (`ICSA`) | 39 / 51 | 1 000 | 7 000 | 0,14 |
  | commandes d'équipement (`NEWORDER`) | 2 / 10 | 0 | 641 M$ | 0,00 |
  | confiance du Michigan (`UMCSENT`) | 0 / 12 | 0 | 2,5 | 0,00 |

  Les emplois : **une révision d'un an vaut quatre mois de variation**, et la
  plus forte est de 1,1 million sur novembre 2025. Une variation sur un mois
  lue sans le dire tromperait. Deux limites nommées : la confiance du Michigan
  a une valeur préliminaire puis finale **dans le même mois**, que deux
  millésimes distants d'un an ne voient pas ; et les commandes d'équipement
  n'ont pas encore reçu leur révision annuelle sur 2025 dans le millésime du
  jour (2 valeurs changées sur 10) — leur 0 est un instantané, pas une
  stabilité prouvée.
- **C4 : la fusion est retenue** sur les quatre écarts (naïf contre
  fusionné : AAA 10a-2a 5 et 2, AAA 10a-3m 12 et 3, toutes notations 10a-2a 13
  et 4, 10a-3m 6 et 1). Épisodes fusionnés d'au moins 20 séances, un par
  écart, tous depuis 2022 :

  | variante | écart | épisode | séances sous zéro |
  |---|---|---|---|
  | AAA | 10a-2a | 2022-11-23 → 2024-09-04 | 447 |
  | AAA | 10a-3m | 2023-01-13 → 2025-01-09 | 489 |
  | toutes notations | 10a-2a | 2023-06-16 → 2023-07-31 | 30 |
  | toutes notations | 10a-3m | 2023-05-04 → 2024-12-10 | 376 |

  Aucune récession n'est datée à leur suite, comme fixé.
- **C5 tenu** : la plus lourde est celle des demandeurs d'allocations en
  cours, **78 833 octets** (hebdomadaire depuis 1967, au natif), sous les
  102 400 (marge 23 %) ; chaque maturité de la courbe zone euro pèse 38 à
  39 Ko à la semaine. Lecture la plus longue 4,6 s (BCE).

Une remarque hors critère, vue en lisant : l'indicateur NBER est un 0/1 ; son
« rang centile » (72ᵉ) et sa « variation en points » ne disent rien. Il se
sert comme une **liste de récessions datées**, ce que R89-4b fait déjà dans ses
épisodes, et pas dans le gabarit de niveau.

## Ce que ça tranche

**Le gabarit de niveau s'étend aux 40 séries (hors NBER) et à la courbe zone
euro, avec trois changements** :

1. une variation en % à côté de la variation dans l'unité, pour les 29 séries
   non `rate_like` strictement positives ; jamais pour l'ON RRP et les deux
   incertitudes à zéros réels (C1) ;
2. **un seul rang**, sur tout l'historique (C2a), et **aucun rang** pour les
   sept séries de tendance (C2b) ;
3. pour les sept séries révisées (C3), la date de publication de la dernière
   valeur et la révision mesurée servies avec la vue, sans rien corriger.

La courbe zone euro reçoit une vue par maturité et par variante : points,
plus haut et plus bas datés, un rang, épisodes d'inversion fusionnés à 20
séances sans récession datée (C4). Suite : **R89-5b** (les séries FRED) et
**R89-5c** (la courbe zone euro), deux PR.

## Relecture à la livraison de R89-5b (2026-12-30, vers 05:30 UTC)

`GET /api/v1/macro/us/series/{clé}/detail` et l'outil `macro_us_series_detail`
servent désormais 77 clés : les 37 taux de R89-4b et les 40 niveaux d'ici
(NBER hors panel, 422). Le module servi, rejoué sur l'export public des 40
séries (`mesures/verif_r89_5b.py`, hors dépôt) : **0 écart au gel** — début,
nombre de valeurs, dates sans valeur, plus haut et plus bas datés, rang sur
tout l'historique, règle du % (C1), variations à 1 mois, 1 an et 10 ans dans
l'unité et en %. Plus lourde : les demandeurs en cours, **79 928 octets** sous
l'enveloppe servie (78 833 au gel, sans les champs de règle et de dates sans
valeur), sous les 102 400.

Ce que la route ajoute et que le gel ne pouvait pas porter : pour les sept
séries révisées (C3), la **première publication de la dernière valeur** se
lit dans ALFRED après la série (`realtime_start` = `observation_start` = sa
dernière date), avec le nombre de valeurs publiées pour elle (1 = jamais
révisée). Lecture muette : bloc nommé, payload non caché. La révision mesurée
sur 2025 est servie telle que mesurée ici, avec ses deux millésimes.

**Pas mesuré, à relire au MCP après déploiement** :
`macro_us_series_detail("NONFARM_PAYROLLS")` — pas de rang, `change_pct` à
côté de `change` en milliers de personnes, `revisions.last_value` daté de la
publication de début décembre 2026 ; et `macro_us_series_detail("RRP_ON")` —
2 836 dates sans valeur, aucun `change_pct`.

## Relecture à la livraison de R89-5c (2026-12-30, vers 07:00 UTC)

`GET /api/v1/macro/eu/curve/{variante}/{clé}/detail` et l'outil
`macro_eu_curve_detail` servent 26 vues : onze maturités et les deux écarts
(10a-2a, 10a-3m, recalculés aux séances communes, six décimales), dans chacune
des deux variantes. Le module servi (`app/services/euro_curve_detail.py`),
rejoué sur l'export public BCE des 22 séries (`mesures/verif_r89_5c.py`, hors
dépôt) : **0 écart au gel sur les 26 vues** — début, fin, nombre de séances,
plus haut et plus bas datés, rang sur tout l'historique, variations en points
aux cinq horizons, et pour les quatre écarts les épisodes fusionnés et le
compte naïf. Plus lourde : AAA 3 mois, **40 944 octets** sous l'enveloppe
servie (39 443 au gel), sous les 102 400.

Ce que la route tient sans que le gel le porte : aucun champ de récession sur
un épisode européen (`recessions_dated: false`, ni « récession suivante » ni
délai) ; la méthode (`CURVE_METHOD`, Svensson, zéro-coupon au comptant) servie
dans chaque vue. Payload calculé caché six heures ; une borne d'écart muette
rend `source: "none"` et ne se cache pas.

**Pas mesuré, à relire au MCP après déploiement** :
`macro_eu_curve_detail("aaa", "10Y")` — rang 72,69 au 2026-12-28 (5 704 séances), temps à
froid (la lecture BCE sans borne a pris jusqu'à 4,6 s) ; et
`macro_eu_curve_detail("aaa", "10Y_3M")` — un épisode, 2023-01-13 → 2025-01-09,
489 séances sous zéro.

## Ce que cette Phase 0 ne fait pas

Elle ne touche pas `app/`, ne mesure pas les matières premières FRED (prix,
déjà servis par R89-3b), ne date aucune récession européenne, ne mesure pas la
révision préliminaire-finale du Michigan, et ne dit rien de ce qu'un niveau
annonce.
