# Phase 0 — R38 : multiples justifiés (P/E, P/B)

Ligne **R38** de `docs/chantiers.md` (feuille « Multiples justifiés (P/E,
P/B) », P3, Fiche ticker › Valorisation › Valorisation relative ; méthode
AnalystPrep, calcul interne).

**Ce protocole est commité et poussé AVANT la lecture du panel.** Une seule
lecture l'a précédé, et elle est dite : `ticker_equity_valuation("EOG")` et
`ticker_relative_valuation("EOG")` le 2026-11-17 à 12:53 UTC, pour vérifier
que `#342` est déployé et relever les noms de champs. Les sections 1 à 4 ne
bougent plus après ce commit ; la section 5 reçoit les résultats.

## 0. D'où part la ligne

- `/relative-valuation` sert les multiples **observés** de la cible (P/E
  courant, P/B, P/FCF, VE/EBITDA) contre la médiane de ses pairs, et le taux
  de distribution du dernier exercice SEC (`sector.metrics.payout_ratio`).
- `/equity-valuation` (R36-1, `#342`) sert déjà chaque terme d'un multiple
  justifié : r (MEDAF, banques comprises), D₀ (deux bases), BPA₁ daté, B₀,
  ROE₁ = BPA₁ / B₀, la croissance du dividende sur 5 ans, et le Gordon
  inversé en premier (sa médiane de sensibilité : 34,6 %).
- Aucun multiple **justifié** n'est servi nulle part.

Formules (CFA / AnalystPrep, *equity valuation*, multiples fondés sur les
fondamentaux) :

- **P/E justifié, en avant** : P₀/E₁ = (D₁/E₁) / (r − g), avec
  D₁ = D₀ (1 + g). C'est la valeur de Gordon divisée par BPA₁.
- **P/B justifié** : P₀/B₀ = (ROE − g) / (r − g), défini si g < r. À g = 0,
  il vaut ROE₁ / r, c'est-à-dire V_RI / B₀ du residual income déjà servi.
- **Croissance durable** : g = b × ROE, b = 1 − taux de distribution.
- **Croissances implicites** (aucune croissance posée, l'ordre de `/dcf` et
  de R36) : celle du P/E en avant est le Gordon inversé lui-même,
  g\* = (r·P − D₀) / (P + D₀) ; celle du P/B est
  g_PB = (r·PB − ROE₁) / (PB − 1), définie si PB ≠ 1.

## 1. Panel

Le panel de R36-0, pour que les deux mesures se recoupent : `RIO`,
`AIXA.DE`, `EOG`, `TMDX`, `TTAN`, `RS`, `MPWR`, `KEX`, `ARDX`, `6525.T`,
plus `KO`, `JPM`, `XOM`. **13 titres.**

Lus au MCP FinTerminal le jour L, deux outils aux défauts :
`ticker_equity_valuation` et `ticker_relative_valuation`. Seuls les champs du
§2 sont figés, dans `docs/phase0/multiples-justifies-brut.json`, et rejoués
par `python -m scripts.measure_multiples_justifies` →
`docs/phase0/multiples-justifies.json`.

## 2. Définitions, fixées avant la lecture

De `ticker_equity_valuation` : **P** (`price`), **r**
(`cost_of_equity.value`), **D₀** (`dividends.d0_ttm`) et le statut des
dividendes, **dps5** (`dividends.dps_growth_5y`), **g\*** servi
(`ddm.reverse_gordon.value`), la grille de Gordon servie
(`ddm.gordon_grid.values`), **B₀** (`residual_income.book_value_per_share`),
**BPA₁** (`residual_income.eps_next`), **V_RI** et le statut du residual
income (`residual_income.value`, `.status`, `.reason`). De
`ticker_relative_valuation` : **P/E observé** et **P/B observé**
(`peers.multiples.pe.target`, `.pb.target`), **taux de distribution SEC**
(`sector.metrics.payout_ratio.value`). Un 404 `out_of_coverage` est compté,
jamais rempli.

Calculé par le script :

- **ROE₁** = BPA₁ / B₀ ; **p₁** (distribution en avant) = D₀ / BPA₁, défini
  si BPA₁ > 0.
- **Croissance durable** g_s = ROE₁ × (1 − p₁).
- **P/E justifié en avant** à g ∈ {1 %, 2 %, 3 %} : D₀(1+g) / BPA₁ / (r − g) ;
  **S_PE** = (PE(3 %) − PE(1 %)) / PE(2 %).
- **P/B justifié** à g ∈ {0, 1 %, 2 %, 3 %} : (ROE₁ − g) / (r − g) ;
  **S_PB** = (PB(3 %) − PB(1 %)) / PB(2 %).
- **Multiples observés sur la même base** : P/BPA₁ (en avant) et P / B₀.
- **g_PB** = (r·(P/B₀) − ROE₁) / (P/B₀ − 1).
- **Identités** : PE(g) × BPA₁ contre la grille de Gordon servie, et
  PB(0) × B₀ contre V_RI servi, écart relatif.
- **Contrôle de base du P/B** : (P/B₀) / (P/B observé) − 1.

**Servable** — P/B justifié : P, r, B₀ > 0, BPA₁ servis et residual income
`computed` (même garde de devise et de 20-F que R36). P/E justifié : le P/B
servable, plus un distributeur (`payer`) dont le DDM est `computed`, et
BPA₁ > 0.

## 3. Ce qui est mesuré

1. Par titre : les champs du §2 et leur statut.
2. Par titre servable : ROE₁, p₁, g_s, les deux grilles et leur S, les
   multiples observés sur la même base, g\* et g_PB.
3. Les deux identités, et le contrôle de base du P/B.
4. Le poids au format servi (JSON compact) d'un bloc `justified_multiples`
   par titre.

## 4. Règle de décision, écrite d'avance

- **C1 — couverture** : le P/B justifié passe au code s'il est servable sur
  **au moins 9 titres sur 13** (le seuil de C5 de R36) ; le P/E justifié s'il
  est servable sur **au moins deux tiers des distributeurs** du panel. Sinon
  la forme concernée passe `BLOQUÉ`, termes manquants nommés.
- **C2 — l'ordre de lecture** : si la médiane de S_PB **ou** de S_PE dépasse
  **25 %**, la croissance implicite (g\*, g_PB) se sert EN PREMIER et le
  multiple justifié seulement avec sa grille, jamais seul.
- **C3 — la croissance durable comme défaut** : g_s devient la croissance
  par défaut d'un multiple justifié si elle est calculable ET strictement
  sous r sur **au moins deux tiers** des titres servables ; sinon aucune
  croissance par défaut, la grille seule.
- **C4 — la place du code** : si les deux identités tiennent à **10⁻⁴**
  près en relatif sur chaque titre servable, R38-1 est un bloc
  `justified_multiples` de `/equity-valuation` (mêmes entrées, aucune
  lecture neuve, aucun outil MCP neuf) ; sinon le désaccord est nommé et
  la place se rediscute dans la ligne.
- **C5 — la base du P/B** : si |(P/B₀) / (P/B observé) − 1| ≤ **10 %** sur
  au moins deux tiers des titres où les deux sont servis, le multiple
  observé de comparaison est P / B₀, sur la base même du justifié ; sinon
  les deux bases se servent, nommées.
- **C6 — taille** : un bloc de plus de **2 000 octets** compacts se découpe.
- Descriptif, sans seuil : g\* contre g_PB contre g_s contre dps5. Aucun
  multiple justifié n'est « le bon », aucun n'est un prix à atteindre.

Ce lot n'écrit rien dans `app/`, aucune route, aucun outil.

## 5. Résultats

Lu le 2026-11-17 entre 12:53 et 12:56 UTC, protocole poussé avant
(`7475d51`). Toutes les réponses sont arrivées EN LIGNE, recopiées champ par
champ dans `multiples-justifies-brut.json`. `ticker_equity_valuation` n'est
pas accepté par `tickers_batch` (422 `tool_not_batchable`) : lu titre par
titre. Rejouer : `python -m scripts.measure_multiples_justifies` →
`multiples-justifies.json`.

### 5.1 Par titre servable

| Titre | r | ROE₁ | P/B₀ | P/B justifié 0 / 1 / 2 / 3 % | S_PB | g_PB | P/BPA₁ (P/E SEC) | P/E justifié 1 / 2 / 3 % | g\* | g_s |
|---|---|---|---|---|---|---|---|---|---|---|
| EOG | 7,94 % | 34,3 % | 2,85 | 4,31 / 4,79 / 5,43 / 6,32 | 28,3 % | **−6,3 %** | 8,3 (17,0) | 3,2 / 3,7 / 4,5 | 5,2 % | 26,8 % |
| RS | 8,72 % | 19,5 % | 3,04 | 2,24 / 2,40 / 2,60 / 2,89 | 18,8 % | 3,4 % | 15,6 (29,5) | 2,4 / 2,8 / 3,3 | 7,5 % | 15,9 % |
| MPWR | 12,59 % | 45,5 % | 20,47 | 3,62 / 3,84 / 4,11 / 4,44 | 14,4 % | 10,9 % | 44,9 (101,2) | 2,3 / 2,5 / 2,8 | 11,9 % | 33,8 % |
| KO | 7,16 % | 44,8 % | 13,34 | 6,26 / 7,11 / 8,29 / 10,05 | 35,4 % | 4,1 % | 29,8 (32,7) | 10,3 / 12,4 / 15,6 | 4,9 % | 16,6 % |
| JPM | 8,92 % | 18,4 % | 2,52 | 2,06 / 2,19 / 2,36 / 2,59 | 17,0 % | 2,7 % | 13,7 (16,0) | 3,2 / 3,7 / 4,3 | 7,0 % | 13,8 % |
| XOM | 7,50 % | 22,1 % | 2,69 | 2,94 / 3,24 / 3,64 / 4,23 | 27,3 % | **−1,1 %** | 12,2 (24,2) | 4,7 / 5,6 / 6,9 | 4,9 % | 15,4 % |
| TMDX | 10,85 % | 12,1 % | 6,68 | 1,12 / 1,13 / 1,14 / 1,16 | 2,8 % | 10,6 % | — non distributeur | — | — | — |
| TTAN | 8,73 % | 8,2 % | 5,00 | 0,94 / 0,94 / 0,93 / 0,91 | −2,4 % | 8,8 % | — non distributeur | — | — | — |
| KEX | 9,13 % | 12,0 % | 2,12 | 1,31 / 1,35 / 1,40 / 1,47 | 8,2 % | 6,6 % | — non distributeur | — | — | — |
| ARDX | 9,80 % | −28,9 % | 4,49 | −2,95 / −3,40 / −3,96 / −4,69 | 32,6 % | 20,9 % | — non distributeur | — | — | — |

Non servables : RIO (20-F, `foreign_private_issuer_adr_ratio_unknown`, la
garde du residual income), AIXA.DE et 6525.T (404 `out_of_coverage` sur les
deux outils).

### 5.2 Les critères

- **C1 — PASSE, les deux formes.** P/B justifié servable sur **10 titres sur
  13** (seuil 9). P/E justifié sur **6 distributeurs sur 9** (deux tiers tout
  juste, le même compte que le DDM de R36) : RIO tombe sur la garde 20-F,
  AIXA.DE et 6525.T sur la couverture SEC.
- **C2 — DÉCLENCHE par le P/E** : S_PE médiane **34,6 %** (par construction
  celle du Gordon de R36 : le P/E justifié en avant EST la valeur de Gordon
  divisée par BPA₁), S_PB médiane **17,9 %** seulement. Les croissances
  implicites se servent en premier, les multiples justifiés avec leur grille,
  jamais seuls.
- **C3 — ÉCHOUE : aucune croissance par défaut.** La croissance durable
  g_s = ROE₁ × (1 − p₁) dépasse r sur **les six distributeurs sur six**, de
  13,8 % (JPM) à 33,8 % (MPWR). Les ROE prévus sont hauts parce que les
  fonds propres sont réduits par les rachats (KO : ROE₁ 44,8 % sur un B₀ de
  7,46 $) ; mise dans Gordon, g_s rend la formule non définie. Elle se sert
  comme un constat (« au-dessus de r »), jamais comme l'hypothèse d'un
  multiple. La grille 0-3 % reste la seule entrée.
- **C4 — PASSE : écart maximal 4,3 × 10⁻⁶** (ARDX ; les autres sous
  1,3 × 10⁻⁶, l'arrondi à quatre décimales des valeurs servies). PB(0) × B₀
  rend V_RI, PE(g) × BPA₁ rend la grille de Gordon, et la croissance
  implicite du P/E en avant rend g\* à 10⁻⁸. **R38-1 est un bloc de
  `/equity-valuation`** : aucune lecture neuve, aucun outil MCP neuf.
- **C5 — PASSE : 10 sur 10 à moins de 10⁻⁴.** Le P/B de
  `/relative-valuation` est exactement P / B₀ (même capitalisation, mêmes
  fonds propres, mêmes actions) : une seule base, nommée.
- **C6 — 468 octets** au plus par titre : aucun découpage.

### 5.3 Ce que la mesure apprend en plus

- **g_PB est la seule croissance implicite neuve** ; celle du P/E en avant
  est g\*, déjà servie. Elle est **négative** sur EOG (−6,3 %) et XOM
  (−1,1 %) : leur P/B observé est SOUS le P/B justifié à croissance nulle
  (2,85 contre 4,31 ; 2,69 contre 2,94). Le cours suppose alors un résultat
  résiduel qui décroît. Descriptif : aucun des deux n'est « sous-évalué ».
- **g\* et g_PB ne disent pas la même chose** : EOG 5,2 % contre −6,3 %,
  RS 7,5 % contre 3,4 %, MPWR 11,9 % contre 10,9 %. La première lit le
  dividende, la seconde le résultat ; un écart large nomme un taux de
  distribution que le cours ne suppose pas constant.
- **Le P/E en avant vaut la MOITIÉ du P/E courant sur EOG et XOM** (8,3
  contre 17,0 ; 12,2 contre 24,2) : BPA₁ (18,73 $ et 13,69 $) est près du
  double du résultat 2025 par action. Le multiple justifié se compare à
  P/BPA₁, sa propre base ; le P/E courant se sert à côté, jamais à sa
  place. La prévision FMP de XOM porte `currency_unverified` (R36).
- **Un ROE prévu négatif rend un P/B justifié négatif** (ARDX : −2,95 à
  g = 0), la même arithmétique que son V_RI de −2,01 $ : servi avec son
  signe, jamais borné. TTAN (ROE₁ 8,2 % sous r à 8,7 %) a un P/B justifié
  qui BAISSE avec g (S_PB −2,4 %) : la croissance détruit de la valeur quand
  ROE < r, et c'est la formule qui le dit.
- **Le taux de distribution en avant n'est pas celui de la SEC** :
  EOG 21,8 % (D₀ / BPA₁) contre 43,4 % (dividendes versés / résultat 2025),
  XOM 30,4 % contre 59,7 %. Même cause que le point précédent ; R38-1 sert
  le taux en avant, celui de la formule, et nomme sa base.

### 5.4 Décision

**R38 passe au code**, découpé : **R38-1** (back) — un bloc
`justified_multiples` dans `/equity-valuation` (forme v2) : g_PB et le
renvoi à g\* d'abord, puis la grille du P/B justifié (0, 1, 2, 3 %) et celle
du P/E justifié en avant (1, 2, 3 %) avec leur sensibilité, P / B₀ et
P / BPA₁ sur la même base, le taux de distribution en avant, la croissance
durable servie comme constat avec `above_cost_of_equity`, aucune croissance
par défaut, chaque `null` nommé ; **R38-2** (front) — l'affichage dans
Valorisation › Valorisation relative. Comme R36-2, sa fixture exige la
route SEC : elle attend l'adresse de `#339`. Aucun chiffre n'est un prix à
atteindre.
