# Phase 0 — R61 : les valeurs telles que publiées à l'époque, et l'ampleur des révisions

Ligne **R61** de `docs/chantiers.md` (feuille « Valeurs telles que publiées à
l'époque, ampleur des révisions », P3, Macro › Exploration, source annoncée
« ALFRED » dans `docs/arborescence-sources.md`). Découpée le 2026-11-18 :
**R61-0** (cette mesure), R61-1 (back), R61-2 (front).

**Ce protocole est commité et poussé AVANT la mesure.** Les sections 1 à 4 ne
bougent plus après ce commit ; la section 5 reçoit les résultats.

## 0. D'où part la ligne

- **Rien de ce qui est servi ne la porte** : `app/` ne lit aucun millésime
  (`realtime_start` n'y sert qu'au calendrier des publications,
  `app/services/fred.py`), et aucun outil MCP ne rend une valeur « telle que
  publiée ».
- **La doctrine disait « ALFRED exige la clé »** (lot 6b-2). C'est vrai de
  l'API ; **ce n'est pas vrai de l'export public**, vérifié sur le poste le
  2026-11-18 vers 02:35 UTC, sonde d'accès seulement :
  - `alfred.stlouisfed.org/graph/alfredgraph.csv?id=<S>&vintage_date=<J>` rend
    la série telle que connue le jour `J` (GDPC1 au 2020-01-01 : 2 033,061
    pour 1947-T1, en dollars chaînés de 2012, contre 2 182,681 aujourd'hui) ;
    `fredgraph.csv` ignore `vintage_date` et rend la série actuelle ;
  - plusieurs millésimes passent en une requête (`id=S,S&vintage_date=J1,J2`,
    une colonne `S_AAAAMMJJ` par millésime, 0,6 s) ;
  - la **liste des millésimes** n'a pas de route sans clé
    (`/series/vintagedates` en 404), mais la page
    `alfred.stlouisfed.org/series/downloaddata?seid=<S>` la porte dans son
    formulaire (`form[selected_vintage_dates][]`, depuis 1955-05-06 pour
    PAYEMS).
  Seules valeurs vues avant ce commit : deux millésimes d'emplois (2026-10-01 et
  2026-11-17) sur 2025-06 → 2026-10, et l'ancien GDPC1 ci-dessus. Aucune
  révision n'a été calculée.
- **Des mesures, pas un avis.** Une révision est l'écart entre deux chiffres
  publiés par l'agence elle-même ; on ne dit jamais qu'une publication « était
  fausse », ni qu'une révision « annonce » quoi que ce soit.

## 1. Lecture

Une seule passe depuis le poste :

    .venv/Scripts/python -m scripts.measure_alfred_revisions --fetch

Pour chaque série du panel (§2) : la liste des millésimes lue sur la page de
téléchargement, puis **tous les millésimes depuis le 2016-01-01** lus par
`alfredgraph.csv`, par paquets de 40 colonnes, chaque colonne depuis le
2015-10-01 (pour la variation du premier mois de la fenêtre) ; plus la série
actuelle par `fredgraph.csv` pour le témoin C3. Chaque requête garde son statut
HTTP, sa durée et son poids. Une case vide est une absence, jamais un 0.

Le brut figé (`docs/phase0/alfred-revisions-brut.json`) garde, par date
d'observation, la seule liste des `[millésime, valeur]` où la valeur CHANGE :
c'est le triangle des révisions sans ses répétitions. Si aucune série ne rend sa
liste de millésimes, rien n'est figé et la sonde sort en **3**.

Puis, sans réseau, `.venv/Scripts/python -m scripts.measure_alfred_revisions`
relit le brut et écrit `docs/phase0/alfred-revisions.json`. Brut absent :
sortie **3**, rien d'écrit.

## 2. Ce qui est mesuré

**Panel, fixé ici** : six séries déjà servies et révisées par leur agence.

| clé servie | série | grandeur comparée | unité |
|---|---|---|---|
| `NONFARM_PAYROLLS` | `PAYEMS` | variation d'un mois | milliers d'emplois |
| `GDP` | `A191RL1Q225SBEA` | la valeur publiée (déjà une croissance annualisée) | point de % |
| `UNEMPLOYMENT` | `UNRATE` | la valeur publiée | point de % |
| `CPI` | `CPIAUCSL` | variation d'un mois | point de % |
| `RETAIL_SALES` | `RSAFS` | variation d'un mois | point de % |
| `INDUSTRIAL_PRODUCTION` | `INDPRO` | variation d'un mois | point de % |

Une variation se calcule **dans un même millésime** (le mois et le précédent
tels que connus ce jour-là). **Première publication** d'une observation = la
grandeur au premier millésime où elle existe ; **dernière** = au dernier
millésime lu. **Révision** = dernière − première.

**Fenêtre** : observations du 2016-01-01 à la dernière dont la première
publication a au moins 90 jours à l'heure de lecture (une observation plus
jeune n'a pas encore eu le temps d'être révisée).

- **S1** par série : nombre de millésimes (total, depuis 2016), premier et
  dernier ;
- **S2** observations de la fenêtre avec une première ET une dernière valeur ;
- **S3** révisions : nombre, moyenne des valeurs absolues, médiane, 90ᵉ
  centile, maximum (avec sa date), moyenne signée, part non nulle (à 10⁻⁶
  près), changements de signe (pour les variations et la croissance du PIB) ;
- **S4** échelle : moyenne des valeurs absolues de la dernière grandeur, et le
  rapport révision moyenne / échelle ;
- **S5**, informatif : S3 sans l'année 2020 ;
- **S6** coût de lecture sans clé : requêtes, secondes, octets ;
- **S7** poids des 120 dernières observations au format servi (JSON compact,
  `{date, first_release_date, first, latest, revision}`, les plus récentes
  d'abord).

## 3. Critères, fixés avant la lecture

| | critère | seuil | s'il tombe |
|---|---|---|---|
| C1 | l'export sans clé répond | liste des millésimes lue ET toutes les requêtes de la série en 200 | série non mesurée, nommée |
| C2 | la série est complète | ≥ 95 % des observations de la fenêtre avec première et dernière valeur | série non servie, trous nommés |
| C3 | on lit bien la série servie | dernier millésime ALFRED = `fredgraph.csv` actuel sur 100 % des observations communes de la fenêtre (à 10⁻⁹) | série non servie : on ne sait pas ce qu'on compare |
| C4 | le défaut tient dans le transport | 120 observations ≤ 20 Ko | à servir par fenêtre plus courte |

S3, S4 et S5 **ne décident rien** : une série dont aucune révision n'est non
nulle se sert avec ce constat, elle n'est pas écartée (`null ≠ 0`).

**Verdict par série** : C1, C2, C3 et C4 tenus → **servir**. **Verdict du
lot** : au moins une série servable → R61-1 s'ouvre sur les seules séries
servables ; aucune → R61 passe `BLOQUÉ`, le critère tombé nommé.

## 4. Ce que « servir » veut dire pour R61-1

Une route et un outil MCP en lecture, à la requête, par clé du panel
servable : par observation de la fenêtre, la première publication (valeur et
date du millésime), la dernière, la révision ; et les statistiques de S3/S4
avec leurs comptes. La production lit l'**API avec clé** (`series/vintagedates`
et `series/observations` sur `realtime_start`/`realtime_end`, `FredClient`
existant) et non l'export public : R61-1 rejoue ce gel au chiffre sur la
fenêtre commune, et sa vérification est le payload MCP de production comparé à
ce gel. Aucun « vrai chiffre » choisi, aucune prévision de révision.
