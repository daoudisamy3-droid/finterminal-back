# Phase 0 — D32 : quand la capitalisation repose sur la moyenne diluée, peut-on repérer les bases fausses ?

Rejouable :

    python -m scripts.measure_base_moyenne_diluee --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/base-moyenne-diluee.json`.

## Le défaut

Constaté par D31-0 (`capitalisation-sans-actions.md` §Q3) et relu au MCP le
2026-11-27 à 00:13 UTC : `ticker_relative_valuation("NAVN")` sert un P/B de
2,19 (−62,3 % sous la médiane des pairs) et un P/FCF de 80,9 (+107,8 %). La
base d'actions est la moyenne pondérée diluée de l'exercice clos le
2026-01-31, celui de l'introduction en bourse : 97 795 703, contre 260 410 509
actions implicites chez Yahoo (rapport 0,376). Une moyenne pondérée ne compte
les actions émises en cours d'année qu'au prorata des jours.

## Ce que le code dit, AVANT toute lecture de donnée

- `share_count_concept` (`app/services/relative_valuation.py`) choisit UNE
  fois par émetteur : le nombre de clôture (`CommonStockSharesOutstanding`)
  s'il couvre au moins la moitié des exercices de la moyenne diluée, sinon
  la moyenne diluée (`WeightedAverageNumberOfDilutedSharesOutstanding`, puis
  `WeightedAverageNumberOfShareOutstandingBasicAndDiluted`).
- `current_multiples` (la cible ET chaque pair de `/relative-valuation`)
  multiplie la valeur de ce concept au DERNIER exercice par la dernière
  clôture, corrigée des fractionnements postérieurs au dépôt.
- Aucun contrôle ne compare cette base à une autre grandeur.

## Le protocole, fixé AVANT la lecture

**Population** : le périmètre approché de D31-0 (symboles de
`company_tickers.json` qui passent `is_us_ticker`, symbole principal de chaque
CIK, CIK présent dans l'archive du 2026-11-23), réduit aux émetteurs dont
`share_count_concept` rend la **moyenne diluée** et dont le point servi
(dernier exercice de `net_income` / `stockholders_equity`, comme
`current_multiples`) existe et vient d'un formulaire domestique
(`DOMESTIC_ANNUAL_FORMS`). Approximation nommée : la production lit la base,
pas l'archive.

**Le juge** (témoin, jamais source) : actions implicites de Yahoo,
`marketCap / prix` lus le même jour. Base servie effective = valeur du point
× facteur des fractionnements postérieurs à son dépôt (`fetch_prices`,
`split_factor_since`), exactement ce que `capitalisation` multiplie.
`rapport = base effective / actions implicites`. Une base est **juste** si le
rapport tombe dans **[0,9 ; 1,1]** (bande de D20-2 et de D31-0), **fausse**
sinon. Une ligne sans `marketCap` ou sans prix Yahoo est **illisible**,
comptée et écartée.

**Les gardes mises à l'épreuve** — des grandeurs déjà dans les comptes, rien
d'emprunté :

- **G1 — le trimestre suivant.** Dans l'archive, le dernier point 10-Q du même
  concept que le point servi, de durée 80 à 100 jours, dont la fin est
  postérieure à celle de l'exercice servi. `q = valeur annuelle / valeur
  trimestrielle`. **Refus** si `q` sort de [0,9 ; 1,1]. Aucun trimestre
  postérieur : **pas de refus** (le cas est compté à part).
- **G2 — le saut d'une année sur l'autre.** `s = moyenne diluée de l'exercice
  servi / celle de l'exercice précédent`. **Refus** si `s > 1,25`. Le seuil
  n'est pas réglé sur les données : une émission de `x` au milieu de l'année
  donne une moyenne de `1 + x/2` pour une clôture de `1 + x`, et leur rapport
  passe sous 0,9 dès que `x > 0,25`. Aucun exercice précédent : **pas de
  refus** (compté à part).
- **G3 — G1 ou G2.**

**Panels**, tirés par une règle :

- **P** — la population triée par symbole, une ligne sur `max(1, n // 120)`,
  120 au plus, plus `NAVN` (base fausse connue) et `TTAN` (base juste connue,
  0,958 dans D31-0) s'ils sont dans la population et pas déjà tirés.
- **R** — les lignes de la population refusées par G3 et absentes de P,
  triées par symbole, une sur `max(1, m // 150)`, 150 au plus.

### Critères, écrits avant la lecture

- **K0 — jugeable** : P compte au moins **5** bases fausses lisibles. Sinon,
  la conclusion est « fausses bases trop rares pour juger une garde », leur
  part est donnée, et aucune garde n'est retenue.
- **K1 — elle attrape les fausses** : la garde refuse au moins **80 %** des
  bases fausses lisibles de P, **et** refuse `NAVN`.
- **K2 — elle épargne les justes** : la garde refuse au plus **10 %** des
  bases justes lisibles de P, **et** ne refuse pas `TTAN`.
- **K3 — ses refus sont fondés** : sur P ∪ R, parmi les lignes refusées et
  lisibles, au moins **les deux tiers** sont des bases fausses. Le seuil est
  plus bas que K1 parce qu'un refus coûte un `null` dit, et une base fausse
  un chiffre faux servi comme juste.

**Décision** : la première garde, dans l'ordre G1, G2, G3, qui tient K1, K2 et
K3 devient D32-1 — la capitalisation passe à `null` avec sa raison quand la
garde refuse, **jamais** un nombre d'actions emprunté (ni à Yahoo, ni au
trimestre). Aucune ne tient : D32 passe `BLOQUÉ`, rien dans `app/`, et les
écarts sont nommés ligne par ligne.

Réseau : SEC (`company_tickers.json`) sous le User-Agent du poste, lu dans
l'environnement et jamais imprimé ; Yahoo pour les cours, les
fractionnements et les `marketCap`. Erreur réseau persistante sur la SEC
après deux reprises : sortie 3, rien d'écrit.
