# Phase 0 — R10 : la croissance durable g = ROE × taux de rétention

Ligne **R10** de `docs/chantiers.md` (feuille « Croissance durable g = ROE ×
taux de rétention », P2, Fiche ticker › Valorisation › Valeur intrinsèque ;
« borne réaliste de la croissance saisie dans le DCF », méthode AnalystPrep).

**Ce protocole est commité et poussé AVANT toute lecture des séries.** Les
sections 1 à 4 ne bougent plus après ce commit ; la section 5 reçoit les
résultats.

## 0. D'où part la ligne

Les deux facteurs existent déjà dans le dépôt, chacun pour un autre usage :

- le **ROE** est servi par `/quality` (décomposition DuPont) et par le
  screener (`financial_metrics.roe`), sur les fonds propres de **CLÔTURE**,
  `null` sur des fonds propres ≤ 0 ;
- le **taux de distribution** est servi par `/shareholder-returns`
  (`relative_valuation.shareholder_year`) : dividendes versés / résultat net,
  `undefined` sur un résultat ≤ 0.

Le DCF (`app/services/dcf.py`, `scenario_assumptions`) prend comme croissance
centrale le **CAGR du chiffre d'affaires sur 5 ans**, sans aucun écrêtage ; il
ne la confronte à rien d'autre que l'histoire du chiffre d'affaires et du flux
libre.

La formule (CFA / AnalystPrep, *sustainable growth rate*) : g = b × ROE, avec
b = 1 − dividendes / résultat net. Elle se DÉRIVE de
E(t) = E(t−1) + b × NI(t) : la croissance des fonds propres par le seul
résultat mis en réserve vaut b × NI(t) / E(t−1). **Le ROE de la dérivation est
donc sur les fonds propres d'OUVERTURE**, pas sur ceux de clôture que le dépôt
sert ailleurs. Ce n'est pas un choix : c'est l'arithmétique. Ce qui se mesure,
c'est l'écart entre les deux bases.

## 1. Panel

Le panel de R3-0 (portefeuille et watchlist au 2026-11-16, une cotation par
société) : `RIO`, `AIXA.DE`, `EOG`, `TMDX`, `TTAN`, `RS`, `MPWR`, `KEX`,
`ARDX`, `6525.T` (10).

Lus par l'outil MCP `ticker_fundamentals_long` (séries annuelles, sans
`period`), figés dans `docs/phase0/croissance-durable-brut.json` par
`python -m scripts.measure_croissance_durable --freeze <réponses> [--extra <f>]`
— seuls les postes du §2 sont gardés, sur tous les exercices servis.

## 2. Définitions, fixées avant la lecture

Postes : `net_income`, `stockholders_equity`, `dividends_paid`,
`share_repurchases`, `share_issuance_proceeds`, `revenues`.

Exercice de référence : le **dernier exercice où `net_income` est servi**.

- **ROE d'ouverture** = NI(t) / E(t−1) ; **ROE de clôture** = NI(t) / E(t).
- **Taux de distribution** = `dividends_paid`(t) / NI(t) ; **b** = 1 − taux.
- **g d'ouverture** = b × ROE d'ouverture (la valeur candidate) ;
  **g de clôture** = b × ROE de clôture (mesurée pour l'écart seulement).

Statuts, vocabulaire de `quality_scores` :

- `missing_inputs` : un poste manque, il est nommé. **`dividends_paid` absent
  n'est PAS un dividende nul** : `null`, jamais b = 1. Le cas « aucun point de
  dividende sur toute la série » est compté à part (§3.3), sans être comblé.
- `undefined` : NI(t) ≤ 0 (`non_positive_net_income`, la règle du taux de
  distribution servi) ; E(t−1) ≤ 0 (`non_positive_opening_equity`, la règle
  du ROE servi).
- `computed` sinon. Un b NÉGATIF (dividende supérieur au résultat) donne un g
  négatif : c'est l'arithmétique de la formule, servi et compté (§3.4).

## 3. Ce qui est mesuré

1. Par titre : la source (`sec` ou `yfinance`), l'exercice de référence, la
   présence de chaque poste à cet exercice et à l'exercice précédent, le
   `tag_used`.
2. Par titre, à l'exercice de référence : ROE d'ouverture et de clôture, taux
   de distribution, b, g d'ouverture, g de clôture, statut.
3. Les titres sans AUCUN point `dividends_paid` sur toute la série.
4. Les titres à b < 0.
5. **Contrôle de l'identité** : croissance réelle des fonds propres
   E(t)/E(t−1) − 1 contre g d'ouverture ; l'écart, et à côté
   (rachats − émissions) / E(t−1) quand les deux postes sont servis — le
   reste est l'autre résultat global, le change, les acquisitions payées en
   actions, non décomposés ici.
6. **Stabilité** : g d'ouverture sur les 5 derniers exercices où il est
   `computed` ; étendue (max − min) en points par titre.
7. **Le DCF à côté** : CAGR du chiffre d'affaires sur 5 ans (la règle de
   `scenario_assumptions` : 5 ans si l'exercice t−5 est servi, sinon la plus
   longue période), et l'écart g d'ouverture − CAGR en points. Descriptif :
   aucun des deux n'est « le bon ».
8. Le poids du bloc d'un exercice au format servi (JSON compact).

## 4. Règle de décision, écrite d'avance

- **C1** — la croissance durable passe au code si elle est `computed` ou
  `undefined` (raison nommée) sur **au moins 6 titres sur 10**. En dessous,
  la ligne passe `BLOQUÉ` avec les postes manquants nommés.
- **C2** — la base servie est l'OUVERTURE (§0). Si l'écart médian
  |g d'ouverture − g de clôture| dépasse **1 point**, le bloc ne réutilise pas
  le ROE de `/quality` sous le même nom : il sert son propre ROE avec
  `equity_basis: "opening"`.
- **C3** — si l'étendue médiane du §3.6 dépasse **5 points**, le bloc sert à
  côté de l'exercice de référence la MÉDIANE des 5 derniers g `computed`
  (avec leur nombre) ; sinon l'exercice de référence seul.
- **C4** — un titre sans aucun point `dividends_paid` sort `missing_inputs`.
  Si c'est le cas d'au moins la moitié des titres où NI et E sont servis, la
  limite est écrite dans la ligne de la file et la question « un dividende
  jamais déclaré vaut-il zéro ? » devient une étape à part, mesurée sur les
  dépôts, jamais tranchée dans ce lot.
- **C5** — où vit le bloc : si au moins un titre servi par `yfinance` est
  `computed`, dans `/quality` par exercice (qui couvre les deux chemins, à
  côté de `solvency`) ; sinon dans `/dcf` (US seulement), à côté de
  `history_comparison`.
- **C6** — l'identité (§3.5) n'est pas un critère de rejet : un écart est
  attendu dès qu'il y a rachats ou autre résultat global. Elle est servie
  dans le résultat pour qu'un g ne se lise jamais comme « la croissance des
  fonds propres ».

Ce lot n'écrit rien dans `app/`, aucune route, aucun outil.

## 5. Résultats

Lu le 2026-11-16 vers 11:08 UTC, protocole poussé avant (`f014a46`). Six
réponses arrivées en fichier (RIO, EOG, RS, MPWR, KEX, ARDX), quatre EN LIGNE
(AIXA.DE, TMDX, TTAN, 6525.T), recopiées poste par poste dans
`croissance-durable-transcrit.json`. Rejouer :
`python -m scripts.measure_croissance_durable` → `croissance-durable.json`.

### 5.1 Par titre, à l'exercice de référence

| Titre | Source | Ex. | ROE ouv. | ROE clôt. | Distrib. | g ouv. | g clôt. | Statut |
|---|---|---|---|---|---|---|---|---|
| RIO | edgar | 2025 | 18,04 % | 16,02 % | 64,3 % | **6,44 %** | 5,72 % | `computed` |
| AIXA.DE | yfinance | 2025 | 10,05 % | 9,36 % | 19,8 % | **8,06 %** | 7,50 % | `computed` |
| EOG | edgar | 2025 | 16,97 % | 16,69 % | 43,4 % | **9,60 %** | 9,45 % | `computed` |
| MPWR | edgar | 2025 | 21,06 % | 20,22 % | 45,8 % | **11,41 %** | 10,95 % | `computed` |
| 6525.T | yfinance | 2026 | 15,34 % | 13,73 % | 28,6 % | **10,95 %** | 9,80 % | `computed` |
| RS | edgar | 2025 | 10,24 % | 10,31 % | — | — | — | `missing_inputs` `dividends_paid[2025]` |
| KEX | edgar | 2025 | 10,58 % | 10,49 % | — | — | — | `missing_inputs` `dividends_paid[2025]` |
| TMDX | edgar | 2025 | 83,24 % | 40,22 % | — | — | — | `missing_inputs` `dividends_paid[2025]` |
| TTAN | edgar | 2026 | −10,99 % | −10,48 % | — | — | — | `missing_inputs` `dividends_paid[2026]` |
| ARDX | edgar | 2025 | −35,55 % | −36,90 % | — | — | — | `missing_inputs` `dividends_paid[2025]` |

### 5.2 Les critères

- **C1 — TOMBE : 5 titres sur 10** (il en fallait 6). Les cinq non servables
  le sont tous pour la MÊME raison : aucun dividende servi à l'exercice. Deux
  causes distinctes derrière :
  - **quatre émetteurs sans AUCUN point `dividends_paid`** sur toute leur
    série (TMDX, TTAN, KEX, ARDX). Ce sont, à l'évidence de leurs comptes, des
    sociétés qui ne versent rien — mais l'absence d'une ligne n'est pas un
    zéro publié (règle 1 de la doctrine), et c'est précisément le cas où la
    formule vaut g = ROE ;
  - **un trou de chaîne : RS** (Reliance) porte `dividends_paid` jusqu'en
    **2014** seulement, alors qu'il publie résultat, fonds propres et rachats
    jusqu'en 2025. Hypothèse, non vérifiée : l'émetteur a changé de tag vers
    un concept que la liste de `xbrl_facts` ne porte pas. Le même trou rend
    déjà `payout_ratio` `missing_inputs` dans `/shareholder-returns` sur RS
    depuis 2015 — un défaut existant, trouvé ici, et non créé.
  - Précédence écrite et appliquée : la donnée absente passe devant la perte
    (convention de `/shareholder-returns` et de `/dcf`). TTAN et ARDX sont en
    perte : sous la précédence inverse ils seraient `undefined` et C1
    passerait à 7 sur 10. **Ce n'est pas la règle écrite, et la changer après
    lecture serait ajuster le critère au résultat** : c'est noté, pas appliqué.
- **C2 — ne déclenche pas** : écart médian |g ouv. − g clôt.| **0,55 point**
  (5 titres). L'ouverture reste la base servie (§0), nommée `equity_basis`.
  Écart le plus fort : RIO 0,72 point, 6525.T 1,15 point. TMDX montre ce que
  la base change quand les fonds propres doublent dans l'année : ROE 83 %
  à l'ouverture, 40 % à la clôture.
- **C3 — déclenche** : étendue médiane du g sur les 5 derniers exercices
  calculés **8,07 points** (6 titres). MPWR va de 11,4 % à **65,9 %** (54,5
  points sur un seul exercice, non expliqué ici), RIO de 0,5 % à 9,8 %, AIXA.DE
  de 7,9 % à 16,6 %. Un g d'un seul exercice est un événement : la médiane
  des 5 derniers se servira à côté, avec son nombre.
- **C4 — ne déclenche pas à la lettre** : 4 titres sur 10 sans aucun point de
  dividende (seuil : la moitié). Mais c'est la cause de l'échec de C1, donc la
  question « un dividende jamais déclaré vaut-il zéro ? » devient bien
  l'étape suivante.
- **C5** : deux titres `yfinance` calculés (AIXA.DE, 6525.T) → le bloc vivra
  dans `/quality`, par exercice, à côté de `solvency` — pas dans `/dcf`, qui
  est US seulement.
- **b < 0** : aucun titre du panel.
- **Poids** : **192 octets** par exercice au plus, JSON compact.

### 5.3 Ce que la mesure apprend en plus

- **L'identité ne tient nulle part, et c'est attendu** (C6) : la croissance
  réelle des fonds propres s'écarte du g de **−8,0 points** (EOG, rachats) à
  **+6,2 points** (RIO). Aucun écart n'est décomposable ici :
  `share_issuance_proceeds` manque sur tous les titres SEC à l'exercice, donc
  les rachats NETS ne sont servis nulle part. Un g ne se lira jamais comme
  « la croissance des fonds propres ».
- **Le DCF à côté** : g − CAGR du chiffre d'affaires sur 5 ans va de
  **−15,6 points** (MPWR, CAGR 27,0 %) à **+12,4 points** (6525.T, CAGR −1,5 %
  sur 3 ans). Sur EOG, la règle du DCF, rejouée sur les séries figées,
  part d'un CAGR de 15,5 % quand le g est à 9,6 %. Descriptif seulement : la croissance du chiffre d'affaires et celle
  des fonds propres ne sont pas la même grandeur.

### 5.4 Décision

**R10 ne passe pas au code.** La ligne R10-1 (le bloc dans `/quality`) est
`BLOQUÉE` par C1, postes manquants nommés. Deux étapes la débloquent, à
mesurer, pas à arbitrer :

1. **le trou de RS** : lire dans les companyfacts quel tag porte le dividende
   de Reliance après 2014, et s'il entre dans la liste de `xbrl_facts`
   (correction qui profite aussi à `/shareholder-returns`) ;
2. **le dividende jamais déclaré** : établir, sur une source publiée (la
   phrase « n'a jamais versé de dividende » du 10-K, rubrique 5), si une
   absence de tag peut se servir comme un zéro CITÉ — sans quoi g reste
   `null` sur les non-distributeurs, et ce sont eux que la feuille vise.
   `www.sec.gov` refuse le poste (12-1, 13-1) : l'étape dépend du même accès.
