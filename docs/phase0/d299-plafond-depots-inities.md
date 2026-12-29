# D299-0 — le plafond de 50 dépôts du signal d'initiés : ce qu'il cache, ce que le lever coûte

Rejouable : `python -m scripts.measure_d299_plafond_depots` (lecture seule de
SEC EDGAR, `EDGAR_IDENTITY` requise ; sortie 3, rien d'écrit, si un titre reste
illisible). Gel : `docs/phase0/d299-plafond-depots-inities.json`.

## 1. La question

`_SMART_MONEY_MAX_FILINGS = 50` (`app/services/edgar.py`) borne le nombre de
Form 4 que `/insiders` lit (`.obj()`), les plus récents d'abord. R96 a mesuré
le 2026-12-27 sur EOG qu'à `window_days=730` il ramène la fenêtre à 237 jours
et laisse hors de portée le seul achat de deux ans. D299 demande : combien coûte
un plafond plus haut, contre ce qu'il récupère, et plafonner sur les dépôts
UTILES (ceux qui portent une ligne de marché P/S) réduit-il le coût ou le
déplace-t-il ?

## 2. Protocole, écrit et poussé AVANT la lecture

**Panel, par règle** : les lignes ouvertes du portefeuille qui déposent des
Form 4 et la watchlist, relues au MCP le 2026-12-29 (`portfolio_summary`,
`watchlist`) : `EOG`, `TMDX`, `TTAN` (détenus), `BSX`, `ADBE`, `PODD`, `NAVN`,
`RS`, `MPWR` (suivis). `RIO` est gardé dans le panel : émetteur étranger, il
doit sortir à 0 dépôt, et c'est un contrôle. `AIXA.DE` est hors couverture
(`/insiders` est US seulement).

**Lecture** : une seule passe par titre, sur 730 jours (le maximum de la
route), avec le limiteur SEC de production (`SEC_LIMITER`) et la même
extraction que la route (`extract_market_transactions`, `form4_declarations`,
puis les quatre filtres et `compute_smart_money_signal`). Chaque dépôt est
chronométré. Garde de la sonde : au plus 600 dépôts lus par titre, la coupure
est écrite dans le gel. Les plafonds `K` ∈ {50, 75, 100, 150, 200, tout} sont
ensuite **rejoués sur les dépôts déjà lus**, sans nouvel appel ; la fenêtre de
180 jours (le défaut) aussi.

**Critères, fixés avant de lire** :

- **C1 — portée.** Par titre, à 730 jours et `K = 50` : fenêtre effective,
  transactions de marché et achats hors de portée.
- **C2 — coût.** Un plafond `K` est **tenable** si, sur les titres du panel,
  le temps de lecture à froid (somme des temps mesurés des `K` premiers dépôts
  plus la sélection) reste **≤ 20 s** — la passerelle abandonne vers 24 s
  (mesure D296), quatre secondes de marge — **et** si le payload
  `{transactions, signal}` en JSON compact reste **≤ 200 Ko** (plafond du
  client MCP). Le plafond **retenu** est le plus grand `K` tenable sur **tous**
  les titres. S'il vaut 50, le plafond actuel est le bon et le levier est
  ailleurs.
- **C3 — dépôts utiles.** Par titre, combien de dépôts il faut lire pour
  réunir 50 dépôts portant au moins une ligne P/S. Si ce nombre dépasse le
  plafond retenu sur un seul titre, plafonner sur les dépôts utiles **déplace**
  le coût au lieu de le réduire, et l'option est écartée.
- **C4 — effet sur le verdict.** Par titre, à 730 jours : `verdict` et
  `n_buyers` à `K = 50` contre la fenêtre entière.

La fenêtre glisse : rejouée un autre jour, la sonde rend d'autres comptes.

## 3. Mesure

À remplir après la lecture.
