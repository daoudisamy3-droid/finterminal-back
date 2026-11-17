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

À remplir après la lecture.
