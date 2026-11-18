# R59-0 — Portefeuille de titres de la Fed (SOMA) : Phase 0

Feuille : P3 · Macro › Liquidité, « Portefeuille de titres de la Fed (SOMA) »,
source NY Fed. Rejouable : `python -m scripts.measure_soma` (relit le gel) ;
`--freeze` relit l'API de la NY Fed et réécrit le gel.

**Ce document est écrit et poussé AVANT toute lecture de valeur.** Les critères
ci-dessous ne bougent plus après ce commit ; un écart se dit au §5, jamais en
réécrivant le §3.

## 1. La question

Le bilan de la Fed est déjà servi en un seul chiffre (`FED_BALANCE_SHEET`,
`WALCL`, total de l'actif). Le SOMA est la partie « titres détenus » de ce
bilan, publiée chaque semaine par la NY Fed (`markets.newyorkfed.org/api/soma/`,
sans clé) avec sa **composition** (bills, notes et obligations, TIPS, taux
variable, agences, MBS) et, ligne à ligne, chaque titre du Trésor avec sa
date d'échéance. Avant d'écrire une route, il faut savoir :

1. si l'API se lit **à la requête** (comme les primary dealers de R55, client
   caché) ou s'il faut un jeu reconstruit avec cron, seuil `/health` et
   `cron-watchdog` ;
2. si la composition **somme** au total publié — sinon on ne la présente pas
   comme une décomposition ;
3. si le détail ligne à ligne **somme** aux postes du résumé le même jour —
   c'est la condition pour servir un profil d'échéances (ce qui arrive à
   échéance dans l'année) tiré du détail ;
4. quel poids pèse le bloc servi.

## 2. Ce qui est figé avant la lecture

**Lectures** (trois appels chacune au gel pour la latence ; le gel garde la
dernière réponse) :

- **E1** `/api/soma/summary.json` — le résumé hebdomadaire, tout l'historique ;
- **E2** `/api/soma/asofdates/latest.json` — la dernière date publiée ;
- **E3** `/api/soma/tsy/get/asof/{date E2}.json` — le détail Trésor ligne à
  ligne à cette date.

**Postes du résumé** (noms de la documentation de l'API, relus au gel ; un nom
absent se dit au §5) : `bills`, `notesbonds`, `frn`, `tips`,
`tipsInflationCompensation`, `agencies`, `mbs`, `cmbs`, `total`.

**Deux hypothèses d'identité, fixées d'avance** :

- **H1** : `total` = `bills` + `notesbonds` + `frn` + `tips` + `agencies` +
  `mbs` + `cmbs` ;
- **H2** : H1 + `tipsInflationCompensation`.

**Rapprochement du détail (E3)** : la somme du nominal (`parValue`) des lignes
de E3, par type de titre (`securityType` : bills, notes et obligations, FRN,
TIPS), comparée au poste du résumé à la même date.

## 3. Les critères

- **C1 — lecture à la requête** : 200 JSON sur E1, E2 et E3 aux trois essais,
  et latence médiane ≤ 2,0 s par lecture. Échec sur la latence seule → jeu
  reconstruit, avec ses trois gardes.
- **C2 — profondeur** : ≥ 520 dates dans le résumé (dix ans hebdomadaires).
- **C3 — régularité** : ≥ 98 % des intervalles entre deux dates successives
  du résumé valent 6, 7 ou 8 jours (un mercredi férié décale la date d'un jour ;
  la dernière date lue avant ce commit est un mardi, le 2026-11-10, veille du
  11 novembre).
- **C4 — fraîcheur** : dernière date ≤ 10 jours avant la lecture.
- **C5 — identité du résumé** : H1 ou H2 tient à 0,001 % du total près sur
  ≥ 98 % des dates. Celle qui tient fixe la décomposition servie ; aucune →
  les postes sont servis comme lignes séparées, **jamais** comme une
  décomposition du total.
- **C6 — rapprochement du détail** : pour chacun des quatre types du Trésor,
  la somme de E3 égale le poste du résumé à la même date à 0,01 % près. Tient
  → R59-1 sert le profil d'échéances tiré de E3 ; tombe → le profil n'est pas
  servi, seule la composition l'est.
- **C7 — valeurs** : on compte les valeurs non numériques ou vides dans E1.
  Toute valeur non numérique est servie `null`, jamais `0` ; le critère tient
  si elles sont ≤ 2 % des valeurs des postes retenus.
- **C8 — taille** : le bloc type (dernière date, chaque poste avec sa variation
  sur une semaine et sur un an, l'historique hebdomadaire du total sur deux
  ans, et le profil d'échéances en cinq tranches — ≤ 1 an, 1-2, 2-5, 5-10,
  > 10 ans) pèse ≤ 30 Ko en JSON compact (`separators=(",", ":")`).

**Décision fixée d'avance** :

- C1 à C4, C7 et C8 tiennent → **R59-1** code une route à la requête, client
  NY Fed caché (celui de R55), et un outil MCP en lecture ; C5 et C6 décident
  seulement de ce qui est présenté comme une décomposition ;
- C1 tombe sur la latence seule → jeu reconstruit, cron, `/health`,
  `cron-watchdog` ;
- C2, C4 ou C7 tombe → R59 se bloque sur la source, avec la mesure.

Descriptif, sans critère : jours de la semaine des dates, première date du
résumé, nombre de lignes et poids brut de E3, plus haut et plus bas du total,
et la part du Trésor qui arrive à échéance dans l'année.

## 4. Lectures faites avant ce commit

Le 2026-11-18 vers 01:05 UTC, depuis le poste : `/api/soma/asofdates/latest.json`
(200 en 0,25 s, « 2026-11-10 ») et `/api/soma/asofdates/list.json` (dates
seulement). **Aucune valeur de portefeuille n'a été lue avant ce commit.**

## 5. Résultats

À remplir après le gel, sans toucher au §3.
