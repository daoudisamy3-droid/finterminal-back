# Phase 0 — R36 : DDM (Gordon, deux étapes) et residual income

Ligne **R36** de `docs/chantiers.md` (feuille « DDM (Gordon, 2 étapes) et
residual income », P3, Fiche ticker › Valorisation › Valeur intrinsèque ;
« utile pour les titres de rendement et les financières », méthode
AnalystPrep, calcul interne).

**Ce protocole est commité et poussé AVANT toute lecture des données.** Les
sections 1 à 4 ne bougent plus après ce commit ; la section 5 reçoit les
résultats.

## 0. D'où part la ligne

- Le dépôt sert déjà un **DCF FCFF** (`/dcf`, `app/services/dcf.py`) qui lit
  le **DCF inversé en premier** : il ne pose aucune croissance, il rend celle
  que le cours suppose. Le même ordre est candidat ici.
- Le **coût des fonds propres** (MEDAF, `ke = rf + β × prime`) est servi par
  `/cost-of-capital`, sur les seuls déposants SEC (`out_of_coverage` sinon).
- La **croissance durable** (R10) n'est servie nulle part : sa Phase 0 a
  rendu `computed` sur 5 titres sur 10 seulement (`docs/phase0/croissance-durable.md`).
- Aucun DDM ni residual income n'existe dans `app/`.

Formules (CFA / AnalystPrep, *equity valuation*) :

- **Gordon** : V₀ = D₀ (1 + g) / (r − g), défini si g < r.
- **Gordon inversé** (aucune croissance posée) : à V₀ = P,
  g* = (r·P − D₀) / (P + D₀).
- **Deux étapes** : V₀ = Σₜ₌₁ⁿ D₀(1+g₁)ᵗ/(1+r)ᵗ + [D₀(1+g₁)ⁿ(1+g₂)/(r−g₂)]/(1+r)ⁿ.
- **Residual income à une étape** : V₀ = B₀ + (BPA₁ − r·B₀) / (r − g) ;
  mesuré ici à g = 0 (le résultat résiduel reste constant), la forme qui ne
  pose aucune croissance.

## 1. Panel

Le panel de R3-0 et R10 (portefeuille et watchlist au 2026-11-16, une
cotation par société) : `RIO`, `AIXA.DE`, `EOG`, `TMDX`, `TTAN`, `RS`,
`MPWR`, `KEX`, `ARDX`, `6525.T` (10), plus trois témoins nommés d'avance :
`KO` (distributeur régulier), `JPM` (banque : la feuille vise les
financières), `XOM` (distributeur régulier, autre secteur). **13 titres.**

Lus au MCP FinTerminal le jour de lecture L, figés dans
`docs/phase0/ddm-residual-income-brut.json` (seuls les champs du §2 sont
gardés), rejoués par `python -m scripts.measure_ddm_residual_income`.

Outils : `ticker_quote`, `ticker_dividends_splits`, `ticker_cost_of_capital`
(défauts), `ticker_ratios`, `ticker_analyst_estimates`,
`ticker_growth_estimates`, `ticker_fundamentals_long`.

## 2. Définitions, fixées avant la lecture

- **P** : le cours de `ticker_quote`, et sa devise.
- **Versements** : les lignes de `ticker_dividends_splits` (date de
  détachement, montant). **D₀ (TTM)** = somme des montants détachés dans
  ]L − 365 j ; L]. **n** = leur nombre. **f** (fréquence) = nombre de
  versements dans ]L − 730 j ; L] / 2, arrondi. **D₀ (régulier)** = dernier
  montant × f. Une histoire vide n'est PAS un dividende nul : `null` nommé
  `no_dividend_rows`, compté à part.
- **Croissance du dividende sur 5 ans** : sommes par année civile, 2025
  contre 2020 : (S₂₀₂₅ / S₂₀₂₀)^(1/5) − 1 ; `null` si l'une manque ou est ≤ 0.
- **r** : `cost_of_equity` de `ticker_cost_of_capital` aux défauts, avec son
  statut ; absent → `null` et sa raison relayée.
- **Contrôle de devise du dividende** : rendement calculé D₀(TTM) / P contre
  le rendement sur douze mois servi par `ticker_ratios`
  (`trailingAnnualDividendYield`, ou son équivalent de la source servie). Un
  écart relatif > 20 % rend le titre `yield_check_failed` (devise ou base en
  cause, nommé, jamais corrigé).
- **g\*** (Gordon inversé) = (r·P − D₀) / (P + D₀), sur D₀ (TTM).
- **Sensibilité de Gordon** : V(g) = D₀(1+g)/(r−g) à g = 1 %, 2 %, 3 % ;
  **S** = (V(3 %) − V(1 %)) / V(2 %). Non calculée si r ≤ 3 %.
- **Residual income** : t = dernier exercice où `stockholders_equity` est
  servi par `ticker_fundamentals_long`. **B₀** = fonds propres(t) /
  `shares_outstanding_end`(t), sinon / `shares_outstanding_diluted`(t), la
  base nommée. **BPA₁** = `epsAvg` de la première ligne de
  `ticker_analyst_estimates` dont l'année de `date` est > t. **Devises** :
  celle des comptes, `reportedCurrency` de la prévision (absente chez FMP :
  `currency_unverified`, nommé) et celle de P doivent être égales, sinon
  `null` nommé `currency_mismatch`. Déposant 20-F/40-F : `null` nommé
  `foreign_private_issuer_adr_ratio_unknown` (règle de `/dcf`). B₀ ≤ 0 :
  `undefined`. **V_RI** = B₀ + (BPA₁ − r·B₀) / r ; **poids du bilan** =
  B₀ / V_RI.
- **Croissance de première étape, candidates** (deux étapes) : croissance du
  dividende sur 5 ans (ci-dessus), croissance durable de R10
  (`docs/phase0/croissance-durable.json`, `g_opening` à l'exercice de
  référence), `LTG` du titre dans `ticker_growth_estimates`. Disponibilité
  comptée, aucune n'est « la bonne ».

## 3. Ce qui est mesuré

1. Par titre : P et devise, n, f, D₀ (TTM), D₀ (régulier), l'écart relatif
   des deux, la croissance du dividende sur 5 ans, r et son statut, le
   contrôle de rendement.
2. Par distributeur (D₀ TTM > 0) : g\*, g\* − r, V(1 %), V(2 %), V(3 %), S.
3. Par titre : B₀ et sa base, BPA₁ et son exercice, les trois devises,
   V_RI, poids du bilan, statut.
4. Par distributeur : la disponibilité des trois croissances candidates.
5. Le poids au format servi (JSON compact) d'un bloc DDM + RI par titre.

## 4. Règle de décision, écrite d'avance

- **C1 — couverture du DDM** : un distributeur est servable si P, r et
  D₀ (TTM) sont servis et que le contrôle de rendement passe (ou qu'aucun
  rendement n'est servi pour le contrôler, compté à part). Le DDM passe au
  code si **au moins deux tiers des distributeurs** sont servables ; sinon il
  passe `BLOQUÉ`, termes manquants nommés.
- **C2 — l'ordre de lecture** : si la médiane de S dépasse **25 %**, le
  Gordon inversé (g\*) est servi EN PREMIER et le Gordon direct seulement
  avec sa grille de sensibilité, jamais comme un chiffre seul (l'ordre de
  `/dcf`). Sinon la valeur centrale peut se servir seule, sa grille à côté.
- **C3 — la base de D₀** : si un distributeur au moins a
  |D₀(TTM) / D₀(régulier) − 1| > **15 %**, les deux bases sont servies et
  `d0_basis` est nommé ; sinon le TTM seul.
- **C4 — la croissance de première étape** : la candidate disponible sur le
  plus de distributeurs devient le défaut de l'étape 1 si elle l'est sur
  **au moins deux tiers** d'entre eux ; sinon le modèle à deux étapes n'est
  servi qu'avec une croissance d'étape 1 FOURNIE par l'appelant, sans défaut.
- **C5 — couverture du residual income** : servable = B₀ > 0, BPA₁ et r
  servis, devises égales. Le RI passe au code avec le DDM si **au moins 9
  titres sur 13** sont servables ; sinon il devient une étape à part, ses
  termes manquants nommés, et le DDM avance seul.
- **C6 — taille** : un bloc de plus de **20 000 octets** compacts se découpe.
- Descriptif, sans seuil : g\* contre la croissance du dividende sur 5 ans
  et contre la croissance durable ; le poids du bilan dans V_RI. Aucun des
  chiffres n'est « le bon », aucun n'est un prix à atteindre.

Ce lot n'écrit rien dans `app/`, aucune route, aucun outil.

## 5. Résultats

Lu le 2026-11-17 entre 10:30 et 10:50 UTC, protocole poussé avant
(`4e44401`). Les réponses `ticker_cost_of_capital` (10 titres),
`ticker_dividends_splits` (KO, JPM, XOM) et `ticker_fundamentals_long` (13)
sont arrivées en fichier ; les autres EN LIGNE, recopiées champ par champ
dans `ddm-residual-income-transcrit.json`. Rejouer :
`python -m scripts.measure_ddm_residual_income` → `ddm-residual-income.json`.

**Une lecture a été complétée après le premier passage, et c'est écrit** :
`ticker_quote` ne sert PAS la devise de cotation (le §2 la lui prêtait). Elle
est lue dans `currency_check.quote_currency` de `ticker_ratios`, que le
premier gel n'avait que pour les distributeurs et KEX : TMDX, TTAN et ARDX
sortaient `currency_mismatch` à tort. Leurs ratios ont été lus ensuite ;
aucune autre valeur n'a bougé.

### 5.1 Le DDM, par distributeur

| Titre | P | r | D₀ TTM | n | D₀ régulier | Rend. calc. / servi | g\* | V(2 %)/P | S | Croiss. div. 5 ans |
|---|---|---|---|---|---|---|---|---|---|---|
| RIO | 80,05 $ | 9,10 % | 4,65 | 2 | 4,22 | 5,81 % / 5,81 % | **3,11 %** | 0,83 | 30,7 % | −0,7 % |
| EOG | 155,47 $ | 7,94 % | 4,08 | 4 | 4,08 | 2,62 % / 2,83 % | **5,18 %** | 0,45 | 36,7 % | 22,8 % |
| RS | 421,07 $ | 8,72 % | 4,95 | 4 | 5,00 | 1,18 % / 1,19 % | **7,46 %** | 0,18 | 32,4 % | 13,9 % |
| MPWR | 1 314 $ | 12,59 % | 7,56 | 4 | 8,00 | 0,58 % / 0,61 % | **11,95 %** | 0,06 | 21,0 % | 25,6 % |
| KO | 99,48 $ | 7,16 % | 2,10 | 4 | 2,12 | 2,11 % / 2,13 % | **4,94 %** | 0,42 | 42,3 % | 4,5 % |
| XOM | 166,87 $ | 7,50 % | 4,16 | 4 | 4,28 | 2,49 % / 2,56 % | **4,89 %** | 0,46 | 39,6 % | 2,8 % |
| AIXA.DE | 30,78 € | — `out_of_coverage` | 0,15 | 1 | 0,15 | 0,49 % / 0,47 % | — | — | — | — |
| 6525.T | 5 294 ¥ | — `out_of_coverage` | 51 | 2 | 64 | 0,96 % / 1,21 % ✗ | — | — | — | — |
| JPM | 338,21 $ | — `not_applicable` | 6,15 | 4 | 6,60 | 1,82 % / 1,95 % | — | — | — | 9,0 % |

Non-distributeurs : TMDX, TTAN, ARDX (histoire VIDE, `no_dividend_rows`,
jamais un zéro) ; KEX (deux versements en 1988-1989, aucun dans la fenêtre :
`no_payment_in_window`).

### 5.2 Les critères

- **C1 — PASSE : 6 distributeurs servables sur 9** (deux tiers tout juste).
  Les trois autres manquent du SEUL r : AIXA.DE et 6525.T sont hors SEC
  (`out_of_coverage`), et **JPM — la banque, précisément le cas que la
  feuille vise — n'a pas de coût des fonds propres** : `/cost-of-capital`
  rend tout le bloc `not_applicable_to_unclassified_balance_sheet`, MEDAF
  compris. Or le MEDAF (taux sans risque, bêta, prime) ne lit pas le bilan :
  seul le WACC a besoin d'un bilan classé. Le texte servi le dit lui-même
  (« la valorisation de ces émetteurs passe par des modèles de fonds propres
  que ce module ne sert pas »). **R36-1 doit servir r sur un bilan non
  classé** ; ce n'est pas une décision à arbitrer, c'est l'objet de la ligne.
- **C2 — DÉCLENCHE : S médiane 34,6 %** (6 titres, de 21,0 % MPWR à 42,3 %
  KO). Un point de croissance en plus ou en moins déplace la valeur d'un
  tiers : **le Gordon inversé se sert en premier**, le direct seulement avec
  sa grille. Et la grille à 1-3 % rend une valeur de **0,06 à 0,83 fois le
  cours** sur les six : le cours de chacun suppose une croissance du
  dividende de 3,1 % (RIO) à 12,0 % (MPWR), au-dessus de toute la grille.
- **C3 — DÉCLENCHE : 6525.T** à −20,3 % (dividende de 19 ¥ puis 32 ¥ : le
  TTM vaut 51, le dernier × 2 vaut 64). RIO est à +10,2 % (semestriels
  inégaux, 2,54 puis 2,11). Les deux bases se servent, `d0_basis` nommé.
- **Le contrôle de rendement apprend la base du champ servi** : le
  `dividendYield` de Yahoo est le **dernier versement annualisé**, pas le
  TTM — 6525.T sert 1,21 % = 64 / 5 294, alors que le TTM donne 0,96 %. Le
  contrôle sort `yield_check_failed` sur ce titre pour une question de BASE,
  pas de devise. Sur les huit autres, l'écart est sous 8 %.
- **C4 — défaut de l'étape 1 : la croissance du dividende sur 5 ans**,
  servie sur 7 distributeurs sur 9 (AIXA.DE : pas de versement en 2020 ;
  6525.T : coté depuis 2023). La croissance durable de R10 l'est sur 5, le
  LTG du titre sur **0** (`null` partout). Prix nommé : cette croissance
  inclut les extraordinaires d'EOG (2,00 $ en décembre 2021, 1,80 $ en juin
  2022…) et vaut **22,8 % chez EOG, 25,6 % chez MPWR** — au-dessus de r,
  ce que le modèle à deux étapes admet sur n années finies, jamais au-delà.
- **C5 — PASSE : 9 titres sur 13** pour le residual income (EOG, KEX, KO,
  MPWR, RS, XOM, et TMDX, TTAN, ARDX qui ne versent rien : c'est le modèle
  qui leur convient). Non servis : RIO (20-F,
  `foreign_private_issuer_adr_ratio_unknown`), AIXA.DE, 6525.T et JPM (r).
  **Poids du bilan médian 34 %** : les deux tiers de la valeur viennent du
  résultat résiduel supposé constant.
- **C6 — 849 octets** au plus par titre : aucun découpage.

### 5.3 Ce que la mesure apprend en plus

- **Un résultat résiduel négatif rend une valeur négative** : ARDX
  (BPA₁ −0,20 $) sort V_RI = −2,01 $ pour un cours de 3,07 $, et TTAN a un
  poids du bilan de 106 % (ROE prévu 8,2 % sous r à 8,7 %). C'est
  l'arithmétique de la forme à g = 0 ; R36-1 la sert avec son signe, sans
  plancher, ou la refuse nommée — jamais bornée en silence.
- **Le BPA₁ « prochain exercice » est presque clos** : au 17 novembre, la
  ligne 2026 d'EOG (18,73 $) porte déjà trois trimestres publiés, et c'est
  elle qui fait V_RI/P = 1,52. La base de l'exercice se sert avec la valeur.
- **FMP sert un dividende ANNONCÉ et non détaché** (KO, 0,53 $ au
  2026-12-01) : exclu par la fenêtre ]L − 365 j ; L], compté
  (`future_rows_excluded`).
- **Les prévisions FMP ne portent pas de devise** (KO, JPM, XOM) :
  `currency_unverified`, nommé, admis ici parce que comptes et cours sont en
  USD.
- **JPM** : `stockholders_equity` comprend les actions de préférence ; un B₀
  par action ordinaire les retrancherait, et aucun des 37 concepts ne les
  porte. Limite à nommer en R36-1 dès que r y sera servi.
- **La prime de risque servie a 77 jours** (`stale: true`, publication du
  2026-09-01) : chaque r en hérite, et g\* aussi.

### 5.4 Décision

**R36 passe au code**, découpé : **R36-1** (back) — un module pur DDM + RI et
sa route, qui sert r aussi sur un bilan non classé, le Gordon inversé en
premier, la grille de sensibilité, les deux bases de D₀, l'étape 1 par
défaut sur la croissance du dividende à 5 ans (surchargeable), le RI à
g = 0 avec son poids du bilan, et chaque `null` nommé ; **R36-2** (front) —
l'affichage dans Valorisation › Valeur intrinsèque. Aucun chiffre n'est un
prix à atteindre.
