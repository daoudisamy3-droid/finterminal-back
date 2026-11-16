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

*(rempli après la lecture)*
