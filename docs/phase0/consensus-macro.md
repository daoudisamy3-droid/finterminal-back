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

*À remplir par le réveil qui suit la lecture `--fetch`.*
