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

## 3. Mesure — lue le 2026-12-29 entre 04:12 et 04:20 UTC, depuis le poste

Protocole poussé avant la lecture (`854baf4e`). 1 013 Form 4 lus sur 10 titres,
**0 illisible**, aucune coupure de la sonde (le plus gros titre en compte 163).
`RIO` sort à 0 dépôt comme prévu. Temps = sélection + somme des temps mesurés
des `K` premiers dépôts, sous `SEC_LIMITER`.

| titre | dépôts 730 j / 180 j | utiles | `K = 50` : fenêtre, temps | fenêtre entière : temps, payload | verdict `K = 50` → entier | acheteurs |
|---|---|---|---|---|---|---|
| EOG | 163 / 36 | 17 | 239 j, 16,5 s | 49,1 s, 5,9 Ko | NEUTRE → NEUTRE | 0 → **1** |
| TMDX | 47 / 8 | 21 | 730 j, **25,5 s** | 25,5 s, 6,3 Ko | ACCUMULATION | 2 → 2 |
| TTAN | 140 / 34 | 108 | 202 j, 20,0 s | 61,1 s, 90,0 Ko | NEUTRE → **DISTRIBUTION** | 0 → 0 |
| BSX | 135 / 13 | 49 | 315 j, **26,1 s** | 52,0 s, 14,9 Ko | ACCUMULATION | 5 → **6** |
| ADBE | 142 / 27 | 14 | 256 j, 14,0 s | 40,1 s, 8,8 Ko | NEUTRE → **ACCUMULATION** | 1 → **2** |
| PODD | 112 / 13 | 20 | 378 j, 13,8 s | 29,5 s, 5,1 Ko | ACCUMULATION | 4 → 4 |
| NAVN | 99 / 35 | 59 | 197 j, **31,0 s** | 76,5 s, 28,0 Ko | NEUTRE → **ACCUMULATION** | 0 → **2** |
| RS | 41 / 8 | 13 | 730 j, 13,7 s | 13,7 s, 7,1 Ko | NEUTRE | 0 → 0 |
| MPWR | 134 / 21 | 89 | 322 j, 12,8 s | 33,2 s, 80,1 Ko | DISTRIBUTION | 0 → 0 |

Temps médian par dépôt : 0,23 à 0,41 s ; pires : 10,7 s (TMDX), 10,5 s (BSX).
Les verdicts sont calculés sans capitalisation (`market_cap=None`), des deux
côtés : la comparaison tient, les verdicts absolus ne sont pas ceux de la route.

**C1 — portée.** À 730 jours, `K = 50` tronque **7 titres sur 9** ; la fenêtre
effective tombe à 197-378 jours. Au défaut de 180 jours, **aucun titre n'est
tronqué** (36 dépôts au plus, EOG) : le plafond ne touche que la fenêtre longue.
L'achat d'EOG que R96 nommait est bien là, hors de portée : deux lignes
(3 actions à 107,64 $ le 2025-04-14, 4 à 107,97 $ le 2025-05-07) d'un seul
dépôt du 2025-10-27, entre le 76ᵉ et le 100ᵉ en partant du plus récent
(absent à `K = 75`, présent à `K = 100`).

**C2 — coût : aucun plafond n'est tenable, pas même 50.**

| `K` | 50 | 75 | 100 | 150 | 200 | tout |
|---|---|---|---|---|---|---|
| pire temps | 31,0 s | 48,2 s | 76,5 s | 76,5 s | 76,5 s | 76,5 s |
| pire payload | 32,7 Ko | 48,9 Ko | 72,3 Ko | 90,0 Ko | 90,0 Ko | 90,0 Ko |

Le payload n'est jamais la contrainte (90 Ko au pire, sous 200). Le temps l'est,
et **ce n'est pas seulement le réseau du poste** : le limiteur seul impose
`K / 6` secondes, donc 20 s ne laissent lire que **120 dépôts** même à latence
nulle — et 5 titres sur 9 en comptent plus (EOG 163, ADBE 142, TTAN 140, BSX
135, MPWR 134). Lever le plafond ne peut donc pas couvrir 730 jours à la
requête. Mesuré du poste : la production (10,6 s à froid sur EOG, `AUDIT_DATA.md`)
est plus rapide, mais le plancher du limiteur reste le même.

**C3 — dépôts utiles : écartée.** Réunir 50 dépôts utiles demande 67 lectures
(TTAN), 70 (MPWR), 79 (NAVN), et n'arrive **jamais** en 730 jours sur les six
autres (EOG : 17 utiles sur 163). Il faut lire un dépôt pour savoir s'il est
utile : le plafond « utile » relit toute la fenêtre, il déplace le coût.

**C4 — le plafond change le verdict servi à 730 jours sur 3 titres sur 9**
(TTAN, ADBE, NAVN) et le nombre d'acheteurs sur 4 (EOG, BSX, ADBE, NAVN).
`window_truncated` le dit déjà ; le défaut est la portée, pas le silence.

## 4. Ce que la mesure tranche

1. **Le plafond reste à 50.** Aucun `K` plus haut ne tient sous la passerelle,
   et le limiteur l'interdit par construction au-delà de 120 dépôts.
2. **Le plafond « utile » est écarté** (C3).
3. **Le levier est une source qui connaît les codes de transaction sans lire
   chaque dépôt** : les jeux trimestriels SEC « Insider Transactions Data Sets »
   (Form 3/4/5), que le dépôt lit déjà la nuit pour les achats groupés
   (`scripts/refresh_discovery_metrics.py`, `FORM345_URLS`, deux adresses depuis
`2026q2` ;
   `form345_declaration`). Ils servent la partie ancienne de la fenêtre sans
   coût à la requête, au prix d'un retard d'au plus un trimestre ; la partie
   récente resterait lue en direct. À mesurer avant tout code (D299-1) :
   l'achat EOG du 2025-10-27 et les achats hors portée d'ADBE, BSX et NAVN
   sont-ils dans les jeux 2025q1 à 2026q3, avec les mêmes quantités et prix ?
