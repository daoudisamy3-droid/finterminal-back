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

À remplir après la lecture.
