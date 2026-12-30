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
