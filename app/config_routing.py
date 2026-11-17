"""Politiques de routing par famille de données. Ordre = priorité décroissante.

Sert au routeur multi-source (`try_sources_chain`). Chaque famille liste les
sources à essayer dans l'ordre ; on retourne dès qu'une source répond.
"""

from __future__ import annotations

ROUTING_POLICY: dict[str, list[str]] = {
    # News : Finnhub d'abord (couverture US, 30 jours), FMP ensuite.
    #
    # **TwelveData est SORTI, sur une mesure.** `get_news` interrogeait
    # `/quote`, brûlait un crédit du budget de 800/jour et rendait `[]` quoi
    # qu'il arrive. Relevé le 2026-09-18 en production :
    # `GET /ticker/AIXA.DE/news` -> `{"source":"twelvedata","data":[],...}`, et
    # `GET /ticker/RIO.L/news` à l'identique. Deux défauts dans une seule
    # ligne : un crédit payé pour rien, et un NOM DE SOURCE posé sur une liste
    # vide, ce que `tests/test_source_never_lies.py` interdit ailleurs.
    # La même requête rend maintenant `source: "none"` — c'est la vérité, et
    # elle ne coûte rien.
    #
    # Rien n'est ajouté à la place. `yfinance.get_news` existe mais n'est pas
    # câblé dans cette route, et l'écrire ici sans l'y brancher reproduirait
    # exactement le défaut qu'on referme : une politique que la route ne suit
    # pas (`AUDIT_DATA.md` §4.6).
    #
    # Hors US, quand cette chaîne n'a rien rendu, la route tente la recherche
    # Yahoo par NOM (R46-1, `source: "yahoo_search"`). Elle n'est pas dans
    # cette liste parce qu'elle n'est pas une source de plus pour un titre US :
    # elle n'est tentée que hors US, et `yfinance .news` reste mort (R46-0).
    "news": ["finnhub", "fmp"],
    # Quote : **yfinance en tête depuis le 2026-09-18**. FMP a servi 0 des 7
    # symboles froids mesurés ce jour-là, et `health?deep` — qui pingue
    # exactement `fmp.get_quote("AAPL")` — rendait `ok: false`. FMP reste
    # deuxième : le format servi est le sien, et il ne coûte plus rien tant que
    # yfinance répond. TwelveData ferme la marche (budget 800/jour).
    "quote": ["yfinance", "fmp", "twelvedata"],
    # OHLCV daily : même ordre, et **cette chaîne est enfin SUIVIE**.
    # `AUDIT_DATA.md` §1.4 constatait depuis le 2026-09-14 que la route
    # déclarait TwelveData ici sans jamais l'appeler. `twelvedata.get_time_series`
    # était écrit et mort ; il est branché.
    #
    # FMP recule aussi pour une raison propre à cette famille : quand il
    # répond, il ignore `period` et rend l'historique entier — mesuré le
    # 2026-09-18, `/ohlcv?period=1y` sur AAPL sort à **206 Ko** par FMP contre
    # **48 Ko** par yfinance.
    "ohlcv_daily": ["yfinance", "fmp", "twelvedata"],
    # Earnings calendar : Finnhub meilleur que FMP (couverture mondiale).
    "earnings_calendar": ["finnhub", "fmp"],
    # Macro US : FRED uniquement (illimité).
    "macro_us": ["fred"],
    # Marchés globaux (indices, forex, commodities) : yfinance prioritaire
    # (TwelveData free ne couvre pas les indices), TwelveData en backup.
    "markets_global": ["yfinance", "twelvedata"],
    # IPO calendar : Finnhub uniquement (gratuit).
    "ipo_calendar": ["finnhub"],
    # Holders 13F : breadth pré-calculée depuis les jeux structurés SEC (table
    # `thirteenf_breadth`), yfinance pour le top détenteurs et le pourcentage
    # institutionnel. US-only (couverture SEC).
    #
    # **FMP est retiré de cette ligne, et il n'y a rien à recâbler** :
    # `app/services/holders.py` ne l'appelle plus depuis sa v2 — son endpoint
    # `institutional-ownership` est « Restricted Endpoint » et n'a jamais
    # répondu en production. Cette entrée décrivait donc une chaîne que
    # personne ne parcourt, ce que `AUDIT_DATA.md` §4.6 compte parmi les trois
    # familles où `ROUTING_POLICY` n'est pas suivi. Deux des trois se referment
    # ici (`holders`, `ohlcv_daily`) ; la troisième (`quote` et son client
    # Finnhub jamais utilisé) reste ouverte, cf. le rapport.
    #
    # Ligne DOCUMENTAIRE : `holders.py` ne lit pas ce dictionnaire. Elle vaut
    # pour ce qu'elle dit, pas pour ce qu'elle pilote.
    "holders": ["sec_bulk", "yfinance"],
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
    # Volumes hors bourse (R41-1) : FINRA OTC Transparency, source unique —
    # c'est le régulateur qui collecte ces déclarations (règles 4552 et 6110).
    "off_exchange": ["finra"],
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
