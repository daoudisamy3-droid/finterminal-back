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

*(à remplir après la lecture)*
