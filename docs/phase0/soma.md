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

Gel lu le 2026-11-18 à 01:00:11 UTC depuis le poste (`soma-gel.json` : 1 219
dates du résumé, 434 lignes Trésor au 2026-11-10, trois appels par lecture).
Sortie : `soma.json`. Tous les noms de postes du §2 sont présents.

| critère | mesuré | seuil | |
|---|---|---|---|
| C1 lecture à la requête | 9 appels sur 9 en 200 ; latence médiane **0,050 s** (E1, 322 Ko bruts), 0,033 s (E2), 0,054 s (E3, 137 Ko) | ≤ 2,0 s | tient |
| C2 profondeur | **1 219** dates (2003-07-09 → 2026-11-10) | ≥ 520 | tient |
| C3 régularité | 100 % d'intervalles à 6-8 jours (1 204 mercredis, 13 mardis, 2 jeudis) | ≥ 98 % | tient |
| C4 fraîcheur | dernière date 2026-11-10, **8 jours** avant la lecture | ≤ 10 j | tient |
| C5 identité du résumé | H1 : 652 dates sur 652 contrôlables à 5·10⁻¹³ près, mais **53,49 %** des 1 219 dates (567 sautées : poste vide) ; H2 : 0 | ≥ 98 % des dates | **tombe** |
| C6 rapprochement du détail | bills, notes et obligations, FRN, TIPS : sommes de E3 **égales au dollar** au résumé du 2026-11-10 | ≤ 0,01 % | tient |
| C7 valeurs | **815** vides sur 10 971 valeurs (**7,43 %**) : `frn` 567, `agencies` 248 | ≤ 2 % | **tombe** |
| C8 taille | bloc type **4 341 o** en JSON compact | ≤ 30 Ko | tient |

**Décision du §3, appliquée telle qu'écrite : C7 tombe, donc R59 se bloque
sur la source.** C5 tombant aussi, aucune décomposition du total n'aurait été
servie.

### 5.1 Pourquoi C5 et C7 tombent : des vides AVANT la première détention

Vérifié hors protocole, et c'est ce qui rend le blocage discutable sans le
lever :

- les 815 vides sont **tous antérieurs** à la première détention du poste :
  `frn` est vide jusqu'au 2014-05-14 (les FRN du Trésor existent depuis
  janvier 2014, la première valeur est au 2014-05-21) ; `agencies` vaut « 0 »
  au 2003-12-17, est vide du 2003-12-24 au 2008-09-17, puis 10 Md$ au
  2008-09-24 (début des achats de dette d'agence) ;
- **depuis le 2014-05-21, 652 dates, aucun vide** (0 sur 5 868 valeurs), et
  H1 y tient 652 fois sur 652 ;
- lu « vide = aucune détention » pour ce seul contrôle, H1 tient **1 219 dates
  sur 1 219**. Ce n'est pas une règle de service : un vide resterait `null`.

Le défaut est donc dans le §3, qui comptait un vide de « titre pas encore
détenu » comme une valeur manquante. Le corriger maintenant serait choisir un
critère après avoir vu les données ; le §3 ne bouge pas, et la levée du blocage
est demandée (ticket `arbitrage`) avec l'option par défaut : **servir depuis le
2014-05-21**, fenêtre où chaque poste a une valeur, et l'écrire dans le
payload comme une fenêtre choisie après la mesure. Le bloc type (deux ans
d'historique) tombe entièrement dans cette fenêtre.

### 5.2 Ce que la dernière date montre (2026-11-10, en dollars)

| poste | détenu | sur 1 sem. | sur 1 an (2025-11-05) |
|---|---|---|---|
| total | 6 364 922 126 861 | +7 305 000 000 | +212 374 691 501 |
| bills | 580 659 926 700 | +7 305 000 000 | +385 167 000 000 |
| notes et obligations | 3 597 864 734 500 | 0 | +37 134 589 500 |
| TIPS (nominal) | 277 655 585 900 | 0 | −32 060 567 500 |
| MBS d'agence | 1 876 203 782 907 | 0 | −185 889 274 508 |

`tipsInflationCompensation` (107,6 Md$) **n'entre pas** dans le total (H2 ne
tient jamais, écart jusqu'à 1,86 %) : il se sert à part, jamais additionné.
Plus haut du total : 8 423 Md$ (2022-04-13) ; plus bas : 473 Md$ (2008-06-18).

**Profil d'échéances du Trésor** (nominal, 4 479 Md$) : ≤ 1 an **22,81 %**,
1-2 ans 10,98 %, 2-5 ans 20,06 %, 5-10 ans 10,80 %, > 10 ans 35,36 %. Ce sont
des mesures, pas des signaux.

### 5.3 Prix et suite

- **R59-1** (si le blocage est levé) : client NY Fed de R55 étendu, route à la
  requête, cache de quelques heures, outil MCP en lecture ; trois appels à
  froid (E1, E2, E3), < 0,1 s chacun. Profil d'échéances servi (C6 tient), la
  compensation d'inflation des TIPS servie à part.
- **R59-2** : l'affichage dans Macro › Liquidité, fixture produite par la
  vraie route.
