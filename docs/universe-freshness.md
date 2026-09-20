# L'âge servi est celui de la donnée servie, pas celui du dossier — décision

> `CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
> la décision.** Les mesures qui la fondent vivent dans
> `docs/phase0/bresil-b3-univers-capitalisation.md` §6 ; la règle exécutable
> dans `scripts/refresh_universe.py` et `app/routes/health.py`.

**Date** : 2026-09-20. **Branche** : `fix/universe-freshness-per-file`.
**Base** : `main` à `44df9bc`.
**Périmètre** : `scripts/refresh_universe.py`, `app/routes/health.py`,
`app/models/universe.py` (`read_snapshot` seul), et les tests.
**Aucune écriture en base, aucun DDL, aucune ingestion lancée.**

---

## 1. Le défaut

`/api/v1/health` annonçait :

```json
"universe": {"snapshot_date": "2026-09-13", "age_days": 7,
             "max_age_days": 100, "stale": false}
```

`universe.snapshot_date` portait la date du dernier commit touchant le
**DOSSIER** amont `database/equities`, appliquée uniformément aux **85
fichiers** qui le composent. Or les 85 fichiers n'ont pas le même âge. Mesuré
le 2026-09-20, un par un :

| tranche amont | dernier commit | âge réel | âge annoncé |
|---|---|---:|---:|
| `NYQ.csv`, `NMS.csv` | 2026-09-13 | 7 j | 7 j |
| 58 fichiers dont **`SAO.csv`** | 2026-08-02 | **49 j** | **7 j** |
| `BTS.csv`, `NAE.csv`, `OBB.csv`, `OEM.csv`, `OQX.csv` | 2026-06-02 | **110 j** | **7 j** |

**La tranche brésilienne était datée 42 jours trop jeune**, et la plus vieille
**103 jours trop jeune**, sous un champ que l'API sert et que le front affiche.

Ce n'est pas faux au sens du contrat écrit — le contrat disait « dernier commit
du dossier ». C'est un chiffre qui **se lit comme une promesse de fraîcheur par
place et qui n'en est pas une**. C'est la faute que `metrics_snapshot_date` a
déjà été créée pour éviter un cran au-dessus, et que `ScreenerFooter.jsx`
énonce dans son propre commentaire : « Les fondre ferait passer un jeu
d'initiés vieux d'un trimestre pour aussi frais que le cours du jour. »

## 2. Ce qui change à l'ingestion

`scripts/refresh_universe.py` résout désormais, **par fichier amont ingéré**, la
date du dernier commit de CE fichier (`resolve_file_snapshots`), et `build_rows`
pose sur chaque ligne la date de **son** fichier.

**Aucun DDL.** Les colonnes `snapshot_date` et `snapshot_date_source` existent
déjà : seule change la valeur qu'on y écrit. `docs/no-nominal-ddl.md` s'applique
sans être invoqué — `create_all` n'ajoute pas de colonne à une table peuplée, et
ce chantier n'en demande aucune.

**`snapshot_date_source` ne change pas de vocabulaire**, et c'est le point qui a
dicté la forme. `github_commit` reste exact : c'est toujours la date d'un commit
GitHub, simplement celui du fichier plutôt que celui du dossier. Le front teste
`snapshotDateSource !== 'github_commit'` pour afficher « la date du dataset
amont n'a pas pu être lue » ; une troisième valeur lui aurait fait annoncer un
échec de lecture **au moment précis où la lecture devenait plus fine**. C'est la
règle `ECB_MAIN_RATE` appliquée à une colonne : corriger la donnée sous une
étiquette stable rend le consommateur juste sans le toucher.

**Le coût réseau est mesuré, pas supposé** (§6.3 des mesures). L'API GitHub
anonyme plafonne à **60 req/h** : un appel par fichier en coûterait 85, donc
au-dessus du quota. La forme retenue — marche descendante dans le journal du
dossier, puis appel nominatif pour le reliquat — coûte **21 appels**, une fois
par run trimestriel. Budget dur (`GITHUB_API_BUDGET = 50`) ; au-delà, les
fichiers non datés retombent sur la date du dossier, c'est-à-dire **exactement
le comportement d'avant**, et le compte est journalisé.

## 3. Ce qui change dans `/health`, et ce que ça déplace

### 3.1 Le champ global change de VALEUR, pas de nom

`freshness.universe` date désormais la tranche la **plus ancienne**
(`min(snapshot_date)`) et non la plus récente.

| champ | avant | après |
|---|---|---|
| `snapshot_date` | `2026-09-13` | `2026-06-02` |
| `age_days` | **7** | **110** |
| `stale` | `false` | **`true`** |
| `max_age_days` | 100 | 100 *(inchangé)* |

C'est l'arbitrage `ECB_MAIN_RATE`, assumé et lisible : **corriger la valeur sous
une clé stable rend juste le consommateur qui ne lit que cette clé.** Ajouter un
champ neuf à côté d'un faux l'aurait laissé faux — c'est exactement le
raisonnement qui a interdit de créer `ECB_DEPOSIT_RATE` en laissant
`ECB_MAIN_RATE` sur la MRR.

`min` et pas `max` parce qu'un bloc de fraîcheur répond au **pire cas** : la
question qu'on lui pose n'est pas « quelque chose est-il récent ? » mais
« puis-je me fier à la fraîcheur de ce qu'on me sert ? », et la seule réponse
qui ne rajeunisse aucune tranche est celle de la plus vieille.

### 3.2 Le sous-bloc `slices`, ADDITIF

Sans lui, le passage de `max` à `min` échangerait un mensonge contre un autre :
`age_days: 110` laisserait croire que les 112 688 lignes datent de 110 jours,
alors que **7 d'entre elles** seulement sont dans ce cas.

```json
"slices": {
  "distinct_dates": 5, "rows_total": 112688,
  "oldest": {"snapshot_date": "2026-06-02", "age_days": 110, "rows": 7},
  "newest": {"snapshot_date": "2026-09-13", "age_days": 7, "rows": 11224},
  "rows_over_threshold": 7
}
```

Les trois nombres sont mesurés le 2026-09-20 : **7 lignes** au 2026-06-02
(`BTS` 3, `NAE` 1, `OBB` 1, `OEM` 1, `OQX` 1) et **11 224** au 2026-09-13
(`NYQ.csv` 4 166 + `NMS.csv` 7 058). Ils ne seront écrits en base qu'au
prochain `refresh_universe` : **aucune ingestion n'a été lancée par cette
branche.**

**Un consommateur qui ignore ce bloc n'est pas cassé** — c'est la règle
d'additivité que le dépôt applique déjà (`ECB_MRR` à côté d'`ECB_MAIN_RATE`,
`market_cap_status` à côté de `market_cap`). `rows_over_threshold` est ce qui
rend le `stale` **lisible plutôt qu'alarmant**. `distinct_dates: 1` signale à
lui seul que l'ingestion n'a pas pu dater les fichiers un par un et a tout posé
sur la date du dossier : le repli se lit, sans qu'aucun champ ait eu à
l'affirmer.

Le bloc n'est servi que pour `universe` (`_FRESHNESS_OLDEST_SLICE_WINS`). Les
cinq autres jeux viennent chacun d'une ingestion unique, datée d'un seul tenant.

### 3.3 Pourquoi le seuil n'a PAS été retouché

`stale` passe à `true` et **le seuil reste à 100**. Le réflexe serait de le
relever pour faire verdir le voyant ; la mesure l'interdit.

**Les cinq fichiers les plus vieux n'ont qu'un seul commit dans toute leur
histoire** (2026-06-02, leur création). Leur âge croît d'un jour par jour,
indéfiniment. Donc :

- **aucun `refresh_universe` ne fera baisser cet âge** — c'est le no-op du §1.2
  des mesures, généralisé ;
- **aucune valeur de `max_age_days` ne le contient durablement** : 130 ou 200 ne
  font que déplacer la date à laquelle l'alerte repart.

Relever le seuil serait donc l'**étiquette confortable sur la mauvaise donnée**
que ce dépôt proscrit, et elle n'achèterait même pas le confort qu'elle promet.

### 3.4 Ce que ça déplace chez les consommateurs

| consommateur | effet | action requise |
|---|---|---|
| `scripts/check_schedules.py` | alerte `universe \| JEU PÉRIMÉ \| âge 110 j >= seuil 100 j`, **sortie 1** | **arbitrage product owner** (§4) |
| `/api/v1/screener` (`snapshot_date`) | `2026-09-13` → `2026-06-02` via `read_snapshot` | aucune — le front affiche la date telle quelle |
| `/api/v1/ticker/{s}/peers` (`snapshot_date`) | idem | aucune |
| `ScreenerFooter.jsx` (front) | affiche une date plus ancienne ; `snapshotDateSource` inchangé, donc **pas** de mention « date d'ingestion » | **aucune** — le front n'est pas touché |
| outil MCP `health` | `freshness.universe` change de valeur, gagne `slices` | aucune — relais transparent |
| tout lecteur de `freshness.universe.age_days` | valeur plus grande, jamais plus petite | aucune rupture de forme |

**`read_snapshot` était non déterministe** et ce chantier le corrige au passage :
son `limit(1)` n'avait pas d'`order_by`, ce qui ne se voyait pas tant que les
112 688 lignes partageaient une date. Dès qu'elles ne la partagent plus, la date
servie par le screener aurait changé d'un appel à l'autre selon le plan de
Postgres. Elle sert maintenant la ligne la plus ancienne, de façon stable.

## 4. Ce qui reste ouvert

1. **L'alerte permanente du surveillant.** `universe` sort désormais en `JEU
   PÉRIMÉ` sur 7 lignes de 112 688, venues de cinq tranches que l'amont a
   abandonnées. Trois issues, toutes des décisions produit : écarter ces
   tranches de l'ingestion ; leur donner un seuil propre ; ou assumer
   l'alerte. **Non tranché ici** — le surveillant n'a pas été touché.
2. **Dater le jeu de RÉSULTATS plutôt que l'univers entier.** `read_snapshot`
   sert la plus vieille date de toute la table ; une recherche qui ne rend que
   des lignes `NYQ` mériterait la date de `NYQ`. Cela demande de toucher la
   requête du screener, hors périmètre (chantier `feat/b3-market-cap` en cours
   sur ces fichiers).
3. **La stabilité de l'étalement dans le temps.** Une seule photo, le
   2026-09-20, cinq dates distinctes. Rien ne dit que c'est la norme.
4. **Les lignes zombies.** `refresh_universe` n'efface rien (§1.3 des mesures) :
   un symbole retiré de l'amont garde sa dernière date connue indéfiniment et
   pèsera donc sur `min(snapshot_date)`. Le cas ne se produit pas aujourd'hui
   (les deux ensembles coïncident exactement) mais la propriété est désormais
   visible dans un champ servi.

## 5. Surface à rebaser pour `feat/b3-market-cap`

Ce chantier ne touche **ni `app/routes/screener.py` ni `discovery_metrics`**.
Les trois points de contact possibles :

- `app/routes/health.py` — `_FRESHNESS_SOURCES` est inchangé ; une entrée neuve
  s'y ajoute sans conflit. `_FRESHNESS_OLDEST_SLICE_WINS` et `_slices` sont
  nouveaux et n'ont d'effet que sur `universe`. La boucle de `_freshness()` a
  été récrite : **c'est le seul endroit où un conflit est probable.**
- `app/models/universe.py` — seule `read_snapshot` change (corps et docstring).
  Un ajout de colonne servie par le screener n'y touche pas.
- `scripts/refresh_universe.py` — aucun rapport avec `discovery_metrics`.

Un jeu neuf bâti de plusieurs fichiers amont devra s'inscrire dans
`_FRESHNESS_OLDEST_SLICE_WINS` pour hériter de la même honnêteté.
