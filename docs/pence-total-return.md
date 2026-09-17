# Rendement total des lignes cotées en sous-unité — décision

Mesures : `docs/phase0/pence-total-return.md` (2026-09-17). Code :
`app/services/total_return.py` (pur), point d'application unique
`YFinanceService.get_history`.

## Le défaut

L'`Adj Close` de Yahoo applique le coupon d'une ligne cotée en **sous-unité**
(GBp, ZAc, ILA) comme s'il était dans l'unité principale : facteur de
détachement `1 − d/(100·P)`. RIO.L sert +52,0 % « dividendes réinvestis » sur
5 ans contre +113,8 % réels. `Close` et `Dividends` sont justes et dans la
même unité (le pence) ; les splits ne sont pas en cause.

## Décisions

1. **Corriger à la source du back, pas route par route.** Toutes les
   consommations d'une série ajustée passent par
   `YFinanceService.get_history(auto_adjust=True)` : `/ticker/{s}/ohlcv`,
   `/ticker/{s}/volatility`, `/portfolio/risk`, `/portfolio/benchmark`,
   `/portfolio/performance`. Corriger là couvre les cinq, et tout
   consommateur futur, sans que personne ait à s'en souvenir.

2. **Règle explicite sur la devise servie, jamais sur le suffixe.**
   `MINOR_UNIT_CURRENCIES = {GBp, GBX, ZAc, ILA}`. La devise est lue dans
   `history_metadata` de LA MÊME réponse — aucun appel en plus, aucun
   désaccord possible avec la série. Le suffixe `.L` porte aussi des lignes en
   GBP (VUSA.L) et en USD (ISDW.L), que Yahoo ajuste juste. ZAc et ILA sont
   inclus parce qu'ils ont été **mesurés** fautifs à l'identique (NPN.JO,
   LUMI.TA), pas par analogie. `GBX` n'est pas servi par Yahoo mais désigne
   le même penny chez d'autres fournisseurs. Devise inconnue → série de la
   source.

3. **Hors sous-unité, la réponse est celle de yfinance au bit près.** Un seul
   appel `auto_adjust=True`, comme avant ; un test compare l'empreinte exacte
   (`repr` de chaque float) sur VUSA.L, ISDW.L, AAPL et AIXA.DE. Sur une ligne
   en sous-unité, un second appel `auto_adjust=False` fournit `Close` et
   `Dividends`.

4. **`/ohlcv` sert la série CORRIGÉE, même forme.** `Close` devient le niveau
   de rendement total reconstruit, `Open`/`High`/`Low` sont multipliés par le
   même facteur, `Adj Close` n'apparaît pas — exactement ce que fait
   `yfinance.utils.auto_adjust`. Pas de drapeau : la série brute + drapeau
   aurait laissé au client le soin de corriger, et une série ajustée fausse
   n'a aucun usage. Le contenu change pour les lignes en sous-unité, d'où le
   bump du namespace (point 7).

5. **Un seul chemin de reconstruction.** `total_return_factors` porte la
   règle (chaque détachement multiplie les séances antérieures par
   `1 − d / clôture de la veille`, coupon d'un jour sans clôture reporté sur
   la séance suivante). `total_return_levels` (#102) et
   `rebuild_adjusted_records` (ce correctif) en dérivent ; `risk_metrics`
   RÉEXPORTE au lieu de recopier. `risk_metrics` continue de reconstruire
   **toutes** les lignes (décision #102 : il ne lit jamais `Adj Close`) :
   ses chiffres sont inchangés au bit près.

6. **Intervalle `1d` seulement.** Un facteur reconstruit sur des clôtures
   hebdomadaires ne serait pas celui de la veille. Aucun appelant du dépôt ne
   demande autre chose que `1d` ; un autre intervalle sort tel que la source
   le sert.

7. **Caches bumpés — tout ce dont le contenu change sur une ligne en
   sous-unité :**

   | clé | avant | après | TTL |
   |---|---|---|---|
   | `yfinance:history_{period}_{interval}:{s}` (série ajustée) | sans version | **`history_v2_…`** (`YFinanceService._ADJUSTED_HISTORY_CACHE_VERSION`) | `ohlcv_daily` 24 h |
   | `/portfolio/risk` | `PORTFOLIO_SHAPE_VERSION` v5 | **v6** | `risk` 7 j |
   | `/ticker/{s}/volatility` | `TICKER_VOLATILITY_SHAPE_VERSION` v1 | **v2** | `risk` 7 j |

   Non bumpés, et pourquoi : `history_…_raw` (contenu inchangé),
   `ticker:risk_metrics:v1` (déjà reconstruit, bit à bit identique),
   `/portfolio/benchmark` et `/performance` (non cachés au niveau payload ;
   leur série vient du namespace bumpé). Le bump du namespace ajusté invalide
   aussi les lignes justes : un rechargement unique par symbole, 24 h de TTL.

8. **La règle est dans le payload.** `params.dividend_adjustment` sur
   `/volatility` (avec `applied`, la règle effectivement appliquée à la
   devise du titre) et sur `/portfolio/risk` (la règle générale).

## Ce qui reste ouvert

- **Ticket amont non envoyé** : texte prêt, `docs/phase0/pence-total-return.md` §9.
- **`/portfolio/risk` ne dit pas, par ligne, quelle règle a été appliquée** :
  il ne charge pas la devise de cotation de ses lignes (le libellé général
  suffit tant qu'aucune ligne n'est en pence ; une ligne en pence est de toute
  façon mal portée par `CURRENCIES = (EUR, USD)`).
- **FMP** sert `/ohlcv` avant yfinance pour les symboles US ; son ajustement
  n'est pas mesuré ici (aucun symbole en sous-unité ne passe la regex US).
- **`repair=True`** plante sous pandas 3 ; le jour où yfinance le corrige, il
  ne remplacera pas cette règle sans nouvelle mesure (il réécrit aussi les
  prix).
