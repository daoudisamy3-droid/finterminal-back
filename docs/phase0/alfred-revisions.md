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

## 5. Résultats

Lecture faite **sur le poste** le 2026-11-18 à 02:37 UTC
(`.venv/Scripts/python -m scripts.measure_alfred_revisions --fetch`, code 0,
2 min), brut figé dans `docs/phase0/alfred-revisions-brut.json` (249 Ko),
synthèse dans `docs/phase0/alfred-revisions.json`.

### 5.1 Un premier passage faux, jeté

Le premier passage (02:34 UTC, paquets de 40) est sorti « servir » sur trois
séries et C3 tombé sur trois autres. **Il était faux sur les six** :
`alfredgraph.csv` ne rend que les **12 premières colonnes** demandées, en
HTTP 200 et sans erreur (18 demandées, 12 rendues, relu à 02:37 UTC). 28
millésimes sur 40 manquaient à chaque paquet ; C3 n'a vu le défaut que là où
le dernier paquet comptait plus de 12 colonnes. La lecture du §1 a été corrigée
— paquets de **10**, et une requête qui rend moins de colonnes que demandé fait
tomber C1 (`requests_short`, épinglé par un test) — **sans toucher à un seuil
ni au panel** ; le brut du premier passage n'est pas gardé.

### 5.2 Les critères

| série | millésimes (depuis 2016) | C1 | C2 | C3 | C4 | verdict |
|---|---|---|---|---|---|---|
| emplois (`PAYEMS`) | 861 (131) | 14/14, 0 tronquée | 127/127 | 130 dates, 0 écart | 12 210 o | servir |
| PIB (`A191RL1Q225SBEA`) | 128 depuis 2014-09-26 (113) | 12/12 | 42/42 | 43, 0 | 4 059 o (42 points) | servir |
| chômage (`UNRATE`) | 801 (131) | 14/14 | 126/126 | 129, 0 | 11 556 o | servir |
| CPI (`CPIAUCSL`) | 671 (137) | 14/14 | 126/126 | 129, 0 | 13 335 o | servir |
| ventes au détail (`RSAFS`) | 327 (138) | 14/14 | 127/127 | 130, 0 | 13 417 o | servir |
| production industrielle (`INDPRO`) | 1 225 (139) | 14/14 | 127/127 | 130, 0 | 13 437 o | servir |

**Verdict du lot : servir, les six séries.** R61-1 s'ouvre. Fenêtre : du
2016-01 au 2026-07 (2026-04 pour le PIB), coupure à 90 jours au 2026-08-20.
Coût sans clé (S6) : 14 à 16 requêtes et 15 à 31 s par série — une raison de
plus pour que la production lise l'API.

### 5.3 L'ampleur des révisions (S3, S4), dernière − première

| série | n | moyenne abs. | médiane | 90ᵉ c. | max (date) | moy. signée | non nulles | signe changé | rapport à l'échelle |
|---|---|---|---|---|---|---|---|---|---|
| emplois, variation (milliers) | 127 | 88,7 | 63 | 186 | 697 (2020-03) | −11,7 | 100 % | 5 | 0,19 |
| PIB, croissance annualisée (pt) | 42 | 0,92 | 0,6 | 2,0 | 4,9 (2020-T2) | +0,47 | 97,6 % | 2 | 0,21 |
| chômage, taux (pt) | 126 | 0,042 | 0 | 0,1 | 0,1 | −0,002 | 42,1 % | — | 0,009 |
| CPI, variation (pt de %) | 126 | 0,057 | 0,042 | 0,123 | 0,241 (2017-03) | +0,001 | 94,4 % | 8 | 0,19 |
| ventes au détail, variation (pt de %) | 127 | 0,44 | 0,35 | 0,92 | 2,26 (2020-04) | +0,06 | 100 % | 24 | 0,36 |
| production industrielle, variation (pt de %) | 127 | 0,34 | 0,23 | 0,77 | 1,94 (2020-04) | −0,11 | 100 % | 21 | 0,49 |

Sans 2020 (S5) : emplois 82,2 de moyenne (max 448 en 2021-11), PIB 0,81
(max 2,9 en 2019-T3), ventes 0,41, production 0,31 ; chômage et CPI
inchangés. Ces nombres ne décident rien (§3) : le chômage, presque jamais
révisé, se sert avec ce constat.

### 5.4 Vérifications hors protocole

- **Lecture indépendante** (un millésime, une colonne, `mesures/`) de trois
  premières publications : emplois de 2026-07 publiés le 2026-08-07 à
  **−23** milliers (158 858 − 158 881), **−10** aujourd'hui ; PIB 2026-T2
  publié le 2026-07-30 à **1,5 %**, **2,2 %** aujourd'hui ; ventes de 2025-09
  publiées le 2025-11-25 à +0,16 %, +0,03 % aujourd'hui. Chaque fois absente
  du millésime précédent : c'est bien la première.
- **Témoin MCP** (`macro_us_series('NONFARM_PAYROLLS')`, depuis 2016, lu vers
  02:45 UTC) : 130 points servis, autant que les dates communes de C3 ; 8
  valeurs sur 8 relevées (2016 à 2026, dont 2020-03 et 2020-04) identiques au
  millésime 2026-11-06 figé.
