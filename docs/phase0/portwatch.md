# R60-0 — Trafic des détroits et des ports (FMI PortWatch) : Phase 0

Feuille : P3 · Macro › Énergie & commerce mondial, « Trafic des détroits et
des ports », source FMI PortWatch. Rejouable : `python -m scripts.measure_portwatch`
(relit le gel) ; `--freeze` relit les services de PortWatch et réécrit le gel.

**Ce document est écrit et poussé AVANT toute lecture de valeur.** Les critères
ci-dessous ne bougent plus après ce commit ; un écart se dit au §5, jamais en
réécrivant le §3.

## 1. La question

PortWatch (FMI, avec la plateforme mondiale de l'ONU) publie, à partir des
signaux AIS des navires, le **nombre de passages par jour** dans 28 détroits et
canaux et le **nombre d'escales par jour** dans environ deux mille ports, par
catégorie de navire (porte-conteneurs, vrac sec, marchandises diverses, roulier,
pétrolier), avec une **estimation** des tonnages transportés. Rien de cela n'est
servi aujourd'hui. Avant d'écrire une route, il faut savoir :

1. si les données se lisent **à la requête** (client caché, comme R55) ou s'il
   faut un jeu reconstruit avec cron, seuil `/health` et `cron-watchdog` ;
2. si un jour sans ligne est rare — sinon une moyenne sur 7 jours mélange des
   absences et des zéros ;
3. si les totaux publiés **somment** leurs catégories — c'est la condition pour
   les présenter comme une décomposition ;
4. si un port se lit seul en un appel court ;
5. quel poids pèse le bloc servi.

## 2. Ce qui est figé avant la lecture

**Services** (ArcGIS, propriétaire `IMF-portwatch_imf_dataviz`, publics, sans
clé) — base
`https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/` :

- `Daily_Chokepoints_Data/FeatureServer/0` (élément `3da2b9ca97684916b75c4013f95d18ab`) ;
- `Daily_Ports_Data/FeatureServer/0` (élément `83b1bbc7b3354c5fb1f40673bb8f852e`).

Conditions d'utilisation déclarées par les deux éléments :
`https://www.imf.org/external/terms.htm` ; citation demandée : « Sources: UN
Global Platform; IMF PortWatch (portwatch.imf.org) ». Le tonnage est décrit par
la source comme une **estimation** (charge estimée × port en lourd) : il ne se
sert qu'étiqueté ainsi.

**Lectures** (trois essais chacune pour la latence ; le gel garde le dernier) :

- **E1** — les 28 détroits, toutes les lignes dont `date` ≥ J − 400 (J = jour de
  la lecture, UTC), paginées par `resultOffset` (plafond de 10 000 lignes par
  page déclaré par le service), triées par `date` puis `portid`. La latence
  d'E1 est celle de la lecture **entière** (toutes les pages).
- **E2** — par détroit, la première et la dernière `date` (`outStatistics` min
  et max groupés par `portid`), une page.
- **E3** — pour chacun des huit ports du panel, ses lignes dont `date` ≥ J − 400,
  un port par lecture.

**Panel de ports, figé ici** (identifiants relus avant ce commit, aucune valeur
de trafic) : Rotterdam `port1114`, Shanghai `port1188`, Singapour `port1201`,
Los Angeles-Long Beach `port664`, Dampier `port276` (minerai de fer de Rio
Tinto), Corpus Christi `port264` et Houston `port481` (brut du golfe, EOG), Ras
Tanura `port1091`.

**Identités, fixées d'avance** (entiers, égalité exacte), d'après la
description des deux services :

- détroits — **I1** `n_cargo` = `n_container` + `n_dry_bulk` +
  `n_general_cargo` + `n_roro` ; **I2** `n_total` = `n_cargo` + `n_tanker` ;
  **I3** `capacity_cargo` = somme des quatre `capacity_*` hors pétroliers ;
  **I4** `capacity` = `capacity_cargo` + `capacity_tanker` ;
- ports — **I5** `portcalls` = somme des cinq `portcalls_*` ; **I6** `import`
  = somme des cinq `import_*` ; **I7** `export` = somme des cinq `export_*`.

## 3. Les critères

- **C1 — lecture à la requête** : 200 sans `error` sur chaque page de E1, E2 et
  E3 aux trois essais ; latence médiane ≤ 4,0 s pour E1 entière et ≤ 2,0 s pour
  E2 et pour chaque port de E3. Échec sur la latence seule → jeu reconstruit,
  avec ses trois gardes.
- **C2 — couverture** : les 28 détroits sont présents dans E2, et au moins 26
  ont leur première date au plus tard le 2019-12-31 (une comparaison sur un an
  doit avoir plusieurs années de recul).
- **C3 — jours présents** : dans la fenêtre d'E1 (de J − 400 à la dernière date
  du détroit), au moins 26 détroits sur 28 ont une ligne pour ≥ 98 % des jours
  calendaires. Un jour sans ligne sera servi `null`, jamais `0` ; un jour à
  `n_total` = 0 est une mesure et se compte à part (descriptif).
- **C4 — fraîcheur** : dernière date d'E1 ≤ 14 jours avant la lecture. Le seuil
  est large parce que PortWatch met à jour par lots hebdomadaires (dernière
  édition déclarée des deux services : 2026-11-17) ; une route qui le sert dira
  la date des données, jamais « aujourd'hui ».
- **C5 — identités** : I1 à I4 tiennent sur ≥ 99 % des lignes d'E1, I5 à I7 sur
  ≥ 99 % des lignes d'E3. Une identité qui tient autorise à présenter les
  catégories comme une décomposition de leur total ; sinon chaque grandeur est
  servie seule.
- **C6 — valeurs** : valeurs vides ou non numériques dans les champs de comptage
  et de tonnage d'E1 ≤ 1 %. Une valeur vide reste `null`.
- **C7 — ports** : pour au moins 7 des 8 ports du panel, E3 rend des lignes
  dont la dernière date est ≤ 14 jours avant la lecture, et une ligne pour
  ≥ 90 % des jours de la fenêtre (un port peut n'avoir aucune escale un jour ;
  la source ne dit pas si elle écrit alors une ligne à zéro — compté au §5).
- **C8 — taille** : le bloc type des détroits (pour chacun des 28 : dernière
  date, passages et tonnage estimé sur les 7 derniers jours, les mêmes 7 jours
  un an plus tôt — 364 jours —, la variation, et l'historique hebdomadaire des
  passages sur 52 semaines) pèse ≤ 60 Ko en JSON compact
  (`separators=(",", ":")`) ; le bloc type d'un port (mêmes champs avec escales,
  import et export) ≤ 10 Ko.

**Décision fixée d'avance** :

- C1 à C4, C6 et C8 tiennent → **R60-1** code une route à la requête pour les
  détroits, client PortWatch caché (données hebdomadaires : cache de quelques
  heures), et un outil MCP en lecture ; C5 décide seulement de ce qui est
  présenté comme une décomposition ;
- en plus, C7 tient → R60-1 sert aussi un port à la demande (identifiant
  PortWatch) ; C7 tombe → les ports sortent de R60-1 et restent une ligne à part,
  avec la mesure ;
- C1 tombe sur la latence seule → jeu reconstruit, cron, `/health`,
  `cron-watchdog` ;
- C2, C3, C4 ou C6 tombe → R60 se bloque sur la source, avec la mesure.

Descriptif, sans critère : nombre de pages et poids brut d'E1, première date
globale, jours à zéro passage par détroit, jours de la semaine manquants, et les
cinq détroits les plus fréquentés sur les 7 derniers jours avec leur variation
sur un an.

## 4. Lectures faites avant ce commit

Le 2026-11-18 entre 01:25 et 01:35 UTC, depuis le poste : les métadonnées des
deux services (`?f=json` : noms et types des champs, plafond de pagination,
date de dernière édition), les deux fiches d'élément ArcGIS (conditions
d'utilisation, définitions, citation), le **nombre** de lignes de chaque
service (80 528 et 5 952 054), la liste distincte `portid` / `portname` des
détroits (28), et les identifiants des ports du panel (une requête sur les
noms, au 2026-11-01, champs `portid`, `portname`, `country`, `ISO3` seulement).
**Aucune valeur de trafic ni de tonnage n'a été lue avant ce commit.**

## 5. Résultats

Gel lu le 2026-11-18 à **01:18:18 UTC** depuis le poste, une minute après le
commit du protocole (`72ef971`, 01:16:59 UTC) (`portwatch-gel.json` : 11 144
lignes de détroits depuis le 2025-10-14, 28 détroits dans E2, 3 168 lignes de
ports, trois essais par lecture). Sortie : `portwatch.json`. **Correction du
§4** : les lectures de structure ont eu lieu entre 01:14 et 01:16 UTC, et non
« entre 01:25 et 01:35 » (heure de Paris mal convertie) ; leur contenu est
inchangé.

| critère | mesuré | seuil | |
|---|---|---|---|
| C1 lecture à la requête | tout en 200 sans `error` ; E1 entière (2 pages, 4,0 Mo bruts) **0,257 s** en médiane, E2 0,013 s, chaque port 0,018 à 0,044 s | ≤ 4,0 s / ≤ 2,0 s | tient |
| C2 couverture | 28 détroits sur 28 ; **28** commencent le 2019-01-01 | 28 et ≥ 26 | tient |
| C3 jours présents | **28 sur 28** à 100 % des jours de la fenêtre | ≥ 26 à ≥ 98 % | tient |
| C4 fraîcheur | dernière date **2026-11-15**, 3 jours | ≤ 14 j | tient |
| C5 identités | comptages exacts (I1, I2, I5 : 100 %) ; tonnages **non** : I3 26,46 %, I4 55,29 %, I6 44,54 %, I7 40,37 % | ≥ 99 % | **tombe** (tonnages) |
| C6 valeurs | **0** vide sur 156 016 | ≤ 1 % | tient |
| C7 ports | **8 sur 8** : 396 lignes chacun, dernière date 2026-11-13 (5 jours), 100 % des jours | ≥ 7 | tient |
| C8 taille | bloc des 28 détroits **37 309 o** ; bloc d'un port au plus **1 414 o** | ≤ 60 Ko / ≤ 10 Ko | tient |

**Décision du §3, appliquée telle qu'écrite : R60-1 code une route à la
requête pour les détroits ET un port à la demande** (C7 tient), client
PortWatch caché, outil MCP en lecture. C5 ne décide que de la présentation : les
**nombres de navires** se servent comme une décomposition de leur total ; les
**tonnages estimés** se servent chacun seul, jamais additionnés en un total.

### 5.1 Pourquoi les tonnages tombent : des arrondis (hors protocole)

L'écart absolu entre un total de tonnage et la somme de ses catégories ne
dépasse jamais **3 t** (I3), **1 t** (I4), **4 t** (I6, I7), sur des totaux de
l'ordre du million de tonnes : chaque catégorie est arrondie à la tonne avant
d'être publiée. Ce n'est pas un défaut de la source, mais l'égalité exacte
écrite au §2 ne tient pas, et le §3 ne bouge pas : servir chaque tonnage seul
ne coûte rien (le total est publié par la source).

### 5.2 Les zéros sont des mesures, pas des trous

Aucun jour ne manque ; des jours à zéro passage existent et se comptent :
Bering 227 (glaces), Kerch 103, **Ormuz 14**, Magellan 8, Windward et Balabac
1 chacun. Côté ports, Ras Tanura a 119 jours sans escale sur 396. Un zéro
servi est un zéro publié, jamais un jour absent.

### 5.3 Ce que montrent les 7 derniers jours (au 2026-11-15)

Passages, et variation sur les mêmes 7 jours un an plus tôt (364 jours) :
Malacca 1 609 (−6,83 %), Taïwan 1 546 (+2,25 %), Corée 1 415 (−2,48 %),
Douvres 1 113 (−9,88 %), Bohai 1 053 (−10,23 %) ; Suez 323 (+2,54 %),
Bab el-Mandeb 179 (−24,47 %), **Ormuz 16 contre 559 (−97,14 %)**, Panama 197
(−5,29 %), cap de Bonne-Espérance 525 (−7,89 %). Ports au 2026-11-13 : Dampier
24 escales (−27,27 %), exportations estimées −37,63 % ; Corpus Christi 36
escales (+28,57 %), exportations estimées +33,26 %. Ce sont des mesures, pas des
signaux, et les tonnages sont des estimations de la source.

### 5.4 Prix et suite

- **R60-1** : client PortWatch (ArcGIS, sans clé), route à la requête pour les
  28 détroits (2 pages, ~0,3 s à froid) et pour un port par identifiant
  PortWatch (1 page, < 0,1 s) ; cache de quelques heures (mise à jour
  hebdomadaire) ; outil MCP en lecture. Servis : date des données, citation
  demandée par la source, tonnage étiqueté « estimation », un jour absent
  `null`. Le choix d'un port suppose une liste de ports à proposer — la
  recherche par nom passe par la même source (lue ici en 0,2 s).
- **R60-2** : l'affichage dans Macro › Énergie & commerce mondial, fixture
  produite par la vraie route.
- Le gel pèse 1,5 Mo (le plus lourd de `docs/phase0/`) : c'est le prix d'une
  sonde rejouable sur 400 jours.

Rejouable hors réseau : `tests/test_measure_portwatch.py` relit le gel et
retrouve chaque nombre de ce paragraphe.
