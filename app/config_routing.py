"""Politiques de routing par famille de données. Ordre = priorité décroissante.

Sert au routeur multi-source (`try_sources_chain`). Chaque famille liste les
sources à essayer dans l'ordre ; on retourne dès qu'une source répond.
"""

from __future__ import annotations

ROUTING_POLICY: dict[str, list[str]] = {
    # News : Finnhub d'abord (qualité supérieure), FMP en backup, TwelveData en dernier.
    "news": ["finnhub", "fmp", "twelvedata"],
    # Quote : FMP prioritaire (format historique attendu par le front), backups en plus.
    "quote": ["fmp", "yfinance", "twelvedata"],
    # OHLCV daily : FMP prioritaire (déjà câblé), yfinance et TwelveData en backup.
    "ohlcv_daily": ["fmp", "yfinance", "twelvedata"],
    # Earnings calendar : Finnhub meilleur que FMP (couverture mondiale).
    "earnings_calendar": ["finnhub", "fmp"],
    # Macro US : FRED uniquement (illimité).
    "macro_us": ["fred"],
    # Marchés globaux (indices, forex, commodities) : yfinance prioritaire
    # (TwelveData free ne couvre pas les indices), TwelveData en backup.
    "markets_global": ["yfinance", "twelvedata"],
    # IPO calendar : Finnhub uniquement (gratuit).
    "ipo_calendar": ["finnhub"],
    # Holders 13F : FMP agrégat primaire (positions-summary), yfinance fallback
    # pour l'agrégat ET source unique du top détenteurs. US-only (couverture SEC).
    # Politique consommée directement par app.services.holders (pas via try_sources_chain).
    "holders": ["fmp", "yfinance"],
    # Séries 1 an de la watchlist : **yfinance SEUL**, et l'exclusion de FMP est
    # une décision mesurée, pas un oubli.
    #
    # Trois raisons, toutes vérifiables :
    #
    # 1. **Le budget.** `FMPService._get` documente un budget partagé de
    #    250 appels/jour. Une watchlist de 25 titres consommerait 10 % de ce
    #    budget à CHAQUE chargement de page, au détriment des 20 endpoints qui
    #    le partagent déjà.
    # 2. **La fenêtre.** `get_historical_prices` appelle
    #    `/stable/historical-price-eod/full`, qui rend l'historique ENTIER. On
    #    paierait une série de plusieurs décennies pour en exploiter un an —
    #    `portfolio_history` évite déjà exactement ça en choisissant la plus
    #    courte période yfinance qui couvre sa fenêtre.
    # 3. **La mesure.** Le chiffrage de Phase 0 (0,44 s pour 25 titres) a été
    #    fait sur `yfinance.history(period="1y")`. Router ailleurs rendrait le
    #    coût annoncé faux.
    #
    # Conséquence assumée : si yfinance est muet sur un symbole, la ligne sort
    # avec `unavailable_reason` et toutes ses colonnes à `null`. Elle ne
    # DISPARAÎT pas, et aucune autre source ne vient la sauver.
    "watchlist_series": ["yfinance"],
    # Colonnes PAYANTES de la watchlist (PER, rendement, volatilité). **yfinance
    # seul**, pour les trois mêmes raisons que `watchlist_series` — budget FMP
    # de 250 appels/jour, fenêtre inadaptée, chiffrage de Phase 0 fait sur
    # yfinance — plus une quatrième qui n'appartient qu'à cette famille :
    #
    # 4. **le PER et le rendement sortent du MÊME blob `.info` que la devise.**
    #    Router le PER vers FMP paierait un second appel pour une donnée que le
    #    premier a déjà rendue, et les deux pourraient diverger d'une seconde à
    #    l'autre — deux nombres, un seul titre, aucune façon de dire lequel est
    #    le bon.
    "watchlist_metrics": ["yfinance"],
    # Short interest : FINRA est la source unique et le restera. Aucune autre
    # source publique ne publie les positions courtes déclarées sous Rule 4560 ;
    # les agrégateurs commerciaux ne font que republier ce même dépôt.
    "short_interest": ["finra"],
    # Familles analystes du chantier analysts-yfinance (2026-09-16).
    #
    # `analyst_actions` : historique DATÉ des notes de courtiers. yfinance
    # seul — FMP publie un équivalent (`/stable/grades`) mais il n'a pas été
    # mesuré, et son plan refuse déjà `analyst-estimates` sur les lignes du
    # portefeuille. Hors US, Yahoo refuse aussi (RIO.L, AIXA.DE mesurés) : la
    # famille rend alors 200 avec une liste vide et `source: "none"`.
    "analyst_actions": ["yfinance"],
    # `growth_estimates` : croissance attendue du titre contre sa référence.
    # Aucun équivalent FMP.
    "growth_estimates": ["yfinance"],
    # `estimate_revisions` : NOTRE table de snapshot, pas un fournisseur. Une
    # chaîne à une source quand même, pour dégrader en 200 comme `/halal`.
    "estimate_revisions": ["estimates_snapshot"],
}
