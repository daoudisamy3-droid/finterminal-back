# Phase 0 — R26 : consensus, réel et précédent des publications macro, tous pays

Ligne **R26** de `docs/chantiers.md` (P2, Macro › Calendrier macro, source
annoncée « Yahoo visualization »). Découpée le 2026-11-17 : **R26-0** (cette
mesure), R26-1 (route et outil, si la mesure le permet), R26-2 (front).

**Ce protocole est commité et poussé AVANT le script et avant toute lecture.**
Les sections 1 à 4 ne bougent plus après ce commit ; la section 5 reçoit les
résultats.

## 0. D'où part la ligne

- **Le terminal sert déjà les DATES**, jamais les chiffres : `macro_calendar`
  (FRED `releases/dates`) rend onze publications US suivies, `date`,
  `days_ahead`, `key`, sans heure, sans consensus, sans réel, sans précédent,
  et aucun autre pays.
- **La source annoncée n'est pas documentée** : `query1.finance.yahoo.com/v1/finance/visualization`,
  en `POST`, entité `economic_event`, derrière le couple cookie + `crumb` de
  Yahoo. C'est l'adresse que lit `yfinance` (`Calendars`, versions 0.2.6x) ;
  aucune page de Yahoo ne la décrit. Le prix est nommé : **une source non
  officielle**, comme le CDN Cboe de R23.
- **Le consensus est une prévision d'économistes**, pas une statistique
  publiée. La doctrine écarte les prévisions (`docs/macro-extended.md`,
  `docs/eia-energy.md`), et l'exception de Daoudi du 2026-11-17 (`#309`)
  **ne s'étend à aucune autre prévision** (`docs/macro-extended.md`, « Les
  bornes de l'exception »). Le RÉEL et le PRÉCÉDENT, eux, sont des
  statistiques publiées. La question « servir aussi le consensus ? » est
  donc posée à Daoudi dans un ticket `arbitrage` ouvert avec ce protocole ;
  **par défaut, R26-1 ne sert que le réel et le précédent**. La mesure couvre
  les trois colonnes, pour que la réponse, quelle qu'elle soit, n'attende pas
  une seconde lecture.
- **Pourquoi pas mesuré depuis le cloud** : mesuré le 2026-11-17 à 01:10 UTC,
  `query1.finance.yahoo.com`, `finance.yahoo.com`, `fred.stlouisfed.org` et
  `api.stlouisfed.org` sortent tous en refus du proxy (code `000`), et aucun
  outil MCP ne sert cette grandeur. Doctrine : la sonde se livre avec ses
  critères, sort en `3` quand Yahoo ne répond pas, et la ligne passe
  `BLOQUÉ` avec sa commande.

## 1. Panel et lecture

Une seule passe, `python -m scripts.measure_consensus_macro --fetch`, depuis le
poste de Daoudi. Elle fige dans `docs/phase0/consensus-macro-brut.json` les
lignes BRUTES (colonnes telles que Yahoo les déclare, valeurs telles qu'il les
écrit), pour **deux fenêtres fixes** :

- `past` : du **2026-11-02 au 2026-11-16** (deux semaines publiées : le réel
  doit y être rempli) ;
- `future` : du **2026-11-17 au 2026-12-17**, la fenêtre exacte du témoin FRED.

Champs demandés : `econ_release`, `country_code`, `startDateTime`, `period`,
`after_release_actual`, `consensus_estimate`, `prior_release_actual`,
`originally_reported_actual`. Pages de 100 lignes, **20 pages au plus** par
fenêtre ; le total déclaré par Yahoo est figé à côté du nombre lu.

**Le témoin FRED est déjà figé** : `docs/phase0/consensus-macro-fred.json`,
transcrit du MCP `macro_calendar(days=30)` le 2026-11-17 à 01:14 UTC — dix-neuf
publications suivies (onze clés) du 17/11 au 17/12, 897 lignes FRED lues, non
tronqué. Il ne se relit pas : la sonde le compare tel quel.

**Rapprochement d'une publication FRED** (écrit avant toute lecture) : une
ligne Yahoo de `country_code` `US`, dont la date de `startDateTime` **à
l'heure de New York** est la date FRED, et dont `econ_release` contient le
motif de sa clé (insensible à la casse) :

| clé | motif |
|---|---|
| `CPI` | `\bcpi\b` |
| `PPI` | `\bppi\b` |
| `EMPLOYMENT` | `non-?farm payrolls\|unemployment rate` |
| `GDP` | `\bgdp\b` |
| `PCE` | `\bpce\b\|personal (income\|consumption\|spending)` |
| `RETAIL_SALES` | `retail sales` |
| `JOLTS` | `jolts` |
| `JOBLESS_CLAIMS` | `jobless\|initial claims\|continuing claims` |
| `INDUSTRIAL_PRODUCTION` | `industrial production\|capacity util` |
| `CONSUMER_SENTIMENT` | `mich\|consumer sentiment` |
| `HOUSING_STARTS` | `housing starts\|building permits` |

Une publication non rapprochée garde la liste des intitulés US de sa date :
un motif mal choisi doit se voir, pas se lire « Yahoo ne l'a pas ».

## 2. Ce qui n'est PAS mesuré

- la justesse du consensus (aucune source témoin du consensus n'est joignable) ;
- le réel contre la statistique officielle (FRED lui-même n'est pas joignable
  sans clé depuis le poste) — R26-1, si elle se fait, le recoupera au MCP sur
  deux ou trois séries ;
- l'heure exacte de publication contre le communiqué officiel.

## 3. Critères, fixés d'avance

| | critère | seuil |
|---|---|---|
| C1 | Yahoo répond et déclare les huit colonnes demandées, dans les deux fenêtres | oui / non |
| C2 | « tous pays » : pays distincts sur les deux fenêtres | ≥ 10 |
| C3 | publications FRED rapprochées (§1) | ≥ 80 % des 19 |
| C4 | consensus non vide sur les lignes rapprochées | ≥ 70 % |
| C5 | réel ET précédent non vides sur les lignes `past` | ≥ 90 % chacun |
| C6 | réel, consensus, précédent : nombres ou `null`, jamais du texte | 100 % |
| C7 | taille de la fenêtre `future`, JSON compact (`separators=(",", ":")`) | ≤ 204 800 o |
| C8 | lecture complète : lignes lues = total déclaré, dans chaque fenêtre | oui / non |

`null ≠ 0` partout : une cellule vide compte vide, un `0` compte rempli.

## 4. Décision, écrite avant la mesure

- **C1, C3 et C5 passent** → R26-1 `PRÊT` : route à la requête (pas de
  jeu reconstruit), source et heure de lecture servies, la date de FRED reste
  la référence des publications US. Le consensus n'y entre que si Daoudi l'a
  accepté dans le ticket `arbitrage` **et** que C4 passe, dans un bloc à part
  étiqueté « consensus d'économistes publié par Yahoo », jamais mêlé au réel.
- **C2 échoue** → R26-1 sert les États-Unis seuls, et le titre de la ligne le
  dit (« tous pays » tombe).
- **C6 échoue** → R26-1 lit les unités explicitement (une table écrite des
  suffixes vus, jamais une conversion devinée), les cas non lus en `null`.
- **C7 ou C8 échoue** → la route borne la fenêtre en jours ; la borne vient de
  la mesure.
- **C1, C3 ou C5 échoue** → R26 close sans code, la raison chiffrée dans
  la file. C4 seul en échec ferme le consensus, pas la ligne.

## 5. Résultats

Lecture `--fetch` depuis le poste (pilote local), gel lu le **2026-11-17 à
21:28:58 UTC** : `docs/phase0/consensus-macro-brut.json` (299 lignes `past`,
1 240 lignes `future`, 233 Ko indenté), mesure dans `consensus-macro.json`.
Rejouer sans réseau : `python -m scripts.measure_consensus_macro`.

### 5.0 Deux corrections de la REQUÊTE, aucune des critères

Les sections 1 à 4 n'ont pas bougé. Le premier `--fetch` est sorti en 3
(« Yahoo en 400 : rien n'est écrit ») ; un diagnostic hors dépôt a lu le corps :

- `sort field is not a field: startDateTime`, puis, la clé de tri corrigée,
  `include field is not a field: startDateTime`. Yahoo n'admet que
  **`startdatetime`**, en minuscules, comme clé de tri, de filtre et de colonne ;
  il rend la colonne sous ce nom. Les sept autres champs passent tels quels.
- Une date nue dans le filtre vaut **minuit à New York** : `lte 2026-11-16`
  arrête la fenêtre au DÉBUT du 16 (total 260), `lt 2026-11-17` la prend en
  entier (total 299), comme `lte 2026-11-16T23:59:59`. Les fenêtres du §1 sont
  « du … au … » jours inclus : la sonde envoie `lt` le lendemain.
- Le total déclaré est porté par le **résultat**, à côté de `documents`, et non
  par le document : la sonde le lisait au mauvais niveau (C8 serait sorti faux
  sur une lecture complète).

Les trois sont épinglées par `tests/test_measure_consensus_macro.py`.

### 5.1 Les huit critères

| | mesuré | seuil | |
|---|---|---|---|
| C1 | les huit colonnes déclarées, lignes dans les deux fenêtres | oui | **tient** |
| C2 | **71 pays** distincts | ≥ 10 | **tient** |
| C3 | **8 publications FRED sur 19** rapprochées (42,1 %) | ≥ 80 % | **tombe** |
| C4 | consensus rempli sur **0** des 28 lignes rapprochées — et sur 0 des 1 539 lignes lues | ≥ 70 % | **tombe** |
| C5 | réel rempli sur **87,3 %** des lignes `past`, précédent sur 100 % | ≥ 90 % chacun | **tombe** |
| C6 | réel et précédent servis **en texte** (`"5.7"`, `"24"`), 1 831 cellules sur 1 831 remplies | 100 % nombres | **tombe** |
| C7 | fenêtre `future` : **101 836 o** compacts | ≤ 204 800 o | **tient** |
| C8 | 299 lus pour 299 déclarés, 1 240 pour 1 240 | oui | **tient** |

### 5.2 Pourquoi C3 tombe, et pourquoi ce n'est pas la sonde

- **L'horizon américain de Yahoo s'arrête au 2026-12-08** : 136 lignes US dans
  la fenêtre `future`, la dernière le 8 décembre, alors que la fenêtre court au
  17 (le volume tombe de 81 lignes le 7 à 21 le 9, puis 1 à 19 par jour,
aucune américaine). Sept
  des dix-neuf publications FRED (CPI du 10/12, PPI du 15/12, ventes au détail
  et production industrielle du 16/12, mises en chantier et inscriptions au
  chômage du 17/12, inscriptions du 10/12) tombent après : **aucun intitulé US**
  ces jours-là, la liste vide est servie par publication.
- **Dans l'horizon, il en manque encore** : sur les douze publications FRED
  d'avant le 9 décembre, huit rapprochées. Les quatre autres : inscriptions au
  chômage des 25/11 (semaine de Thanksgiving) et 03/12, JOLTS du 01/12 —
  **absentes** des intitulés US de ces jours, gardés dans le JSON — et les
  permis de construire du 25/11, servis sous `Build Permits R Numb*`, que le
  motif `building permits` écrit d'avance n'attrape pas. Ce motif rattrapé, on
  serait à **9 sur 12 (75 %) dans l'horizon** et 9 sur 19 sur la fenêtre :
  sous le seuil dans les deux cas. La conclusion ne dépend pas du motif.

### 5.3 Pourquoi C5 tombe — et ce que la mesure n'en conclut pas

Les 38 lignes `past` sans réel sont des **répétitions** : dix publications
(Koweït, Oman, Brésil, Pérou, Émirats, Slovaquie, Chine, Angola) reviennent
jour après jour avec le même intitulé et la même période (`CPI MM*` d'Oman,
`Oct`, du 12 au 16), 36 lignes pour 10 publications. Ramenées à une ligne par
publication, **261 sur 273 portent un réel (95,6 %)**. C5 tombe donc sur une
propriété de la forme servie (des lignes en double sans réel), pas sur un
réel manquant en masse. Le critère était écrit sur les lignes, il tombe sur
les lignes : la décision du §4 s'applique, et cette lecture ne la renverse
pas — C3 suffit à elle seule.

### 5.4 Décision (celle du §4, appliquée)

**C3 et C5 tombent → R26 est close sans code.** R26-1 et R26-2 ne se font
pas. Ce que la mesure établit au passage, pour qui rouvrirait :

- **Yahoo ne sert AUCUN consensus** sur cette entité (C4 : 0 sur 1 539) :
  l'arbitrage `#316` (réel et précédent seuls) n'a rien coûté ;
- les valeurs sont du **texte** (C6) : une route devrait écrire sa table de
  lecture des unités ;
- le calendrier américain de Yahoo couvre **trois semaines**, celui de FRED
  (déjà servi par `macro_calendar`) en couvre davantage, et c'est FRED qui
  reste la référence des dates US.

**Rouvrir seulement si** une source servait réel et précédent des
publications hors US avec un horizon d'au moins un mois ; la sonde se rejoue
telle quelle sur un autre gel.

**Pour R57 (splits à venir, même point d'accès)** : le cookie, le `crumb` et
la session `curl_cffi` (`impersonate="chrome124"`) passent depuis le poste ;
les noms de champs se vérifient au premier appel (ici, la casse), et une borne
de date nue vaut minuit à New York.
