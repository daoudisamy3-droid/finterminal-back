"""Outils MCP hors famille ticker : portefeuille, macro, marchés, screener.

Quinze outils qui complètent le périmètre v1 à 39. **Lecture seule**, comme
tout le reste : les quatre routes mutantes du portefeuille sont hors périmètre
et le resteront tant que `transactions` sera la seule table non
reconstructible du dépôt, sans migration ni sauvegarde automatique.

---

## Ces endpoints n'ont PAS l'enveloppe `{source, data, symbol, family}`

Mesuré (§2.4 du rapport) : le dépôt sert **cinq formes différentes**, et
l'enveloppe ticker n'en couvre qu'une. Ici :

    macro/*/dashboard, markets/*     {source, data, cached}
    macro/*/series/{key}             {source, series_id, series, data}
    portfolio/*, screener            objet métier nu, aucune enveloppe

C'est la première des trois raisons de l'outil-par-route : une description
unique devrait promettre les cinq à la fois, donc n'en promettre aucune.
Chaque description dit ici ce que SON outil rend.

## Deux énumérations gratuites, et une divergence assumée

`macro_us_series` et `macro_eu_series` figent leurs clés en `Literal` : l'agent
les voit dans le schéma, sans avoir à provoquer une erreur pour les découvrir.
C'est la seule chose que l'OpenAPI aurait pu donner et qu'elle ne donne pas —
elle ne déclare aucun code d'erreur sur ces routes.

**Le schéma est plus STRICT que l'API, et c'est le seul endroit du MCP où le
contrat d'entrée diverge de l'endpoint.** La route fait `series_key.upper()`
(`app/routes/macro.py`), donc elle accepte `cpi` aussi bien que `CPI` —
vérifié : `/macro/us/series/{CPI,cpi,Cpi}` rendent tous 200. Le `Literal`, lui,
refuse les minuscules avant l'appel.

Le choix est assumé : la divergence porte sur l'ENTRÉE, jamais sur la sortie,
et l'erreur de validation liste les clés valides, donc l'agent apprend
exactement ce qu'il apprendrait du 400. Il l'apprend même sans aller-retour.

(Le rapport de Phase 0 annonçait cette route « sensible à la casse ». C'était
une inférence fausse tirée de deux 400 qui avaient une autre cause : `CPI`
n'est pas une clé EU, et `ZZZZ` n'est une clé nulle part.)

## Le screener porte 22 paramètres, et c'est voulu

Les aplatir en un objet libre ferait perdre à l'agent les bornes, les valeurs
par défaut et les types. Un filtre financier actif exclut par construction les
émetteurs dont la métrique est inconnue — `NULL > 15` vaut `UNKNOWN`, pas
`TRUE` — et c'est la doctrine `null ≠ 0` appliquée au filtrage, pas un effet
de bord. La description le dit, parce qu'un total qui chute d'un coup se
diagnostique mal.
"""

# PAS de `from __future__ import annotations`. Troisième module concerné, même
# raison : `mcp` inspecte les signatures pour bâtir les schémas et
# `issubclass(param.annotation, Context)` lève `TypeError` sur une chaîne, à
# l'import — l'application ne démarre plus. Un test le verrouille.

from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from app.mcp_server import relay_get

# Clés servies par le back lui-même dans son 400, recopiées ici pour que
# l'agent les voie AVANT d'appeler. Un test les compare à la source de vérité
# (`FredClient.SERIES` et `EcbClient.SERIES`) : une clé ajoutée côté back sans
# l'être ici ferait mentir le schéma.
UsSeriesKey = Literal[
    "CORE_CPI", "CPI", "DXY", "FED_FUNDS_RATE", "GDP", "HIGH_YIELD_SPREAD",
    "M2", "PCE", "RETAIL_SALES", "SPREAD_10Y_2Y", "TREASURY_10Y",
    "TREASURY_2Y", "TREASURY_30Y", "UNEMPLOYMENT",
]
EuSeriesKey = Literal[
    "ECB_MAIN_RATE", "ESTR", "EURIBOR_3M", "GDP_EUR", "HICP", "UNEMPLOYMENT_EUR",
]


def register(server: FastMCP) -> None:
    """Enregistre les 17 outils portefeuille, macro, marchés et screener."""

    # --- Portefeuille -------------------------------------------------------

    @server.tool()
    async def portfolio_transactions() -> dict[str, Any]:
        """Toutes les transactions du portefeuille, la source de vérité.

        LISTE NUE, sans enveloppe. Positions, PRU, P&L et lignes clôturées ne
        sont jamais stockés : ils sont recalculés depuis ces transactions, au
        prix moyen pondéré, frais inclus dans le coût.

        Lecture seule. Créer, modifier ou supprimer une transaction est hors
        périmètre du MCP — c'est la seule table non reconstructible du dépôt,
        sans migration ni sauvegarde automatique.
        """
        return await relay_get("/api/v1/portfolio/transactions")

    @server.tool()
    async def portfolio_summary() -> dict[str, Any]:
        """Valorisation du portefeuille : positions ouvertes, clôturées, totaux.

        Objet métier nu, sans enveloppe.

        PRIX DE MARCHÉ, pas clôture : le bloc `pricing` et le `price_priced_at`
        de chaque ligne disent à quel instant chaque prix a été relevé. À NE PAS
        RÉCONCILIER avec `portfolio_risk`, qui valorise à la clôture de son
        `as_of` — les deux affichent des prix différents pour la même ligne
        pendant une séance, et chacun dit lequel il est.

        Le change est le SPOT yfinance (`fx_source`, `fx_as_of`), là où
        `portfolio_risk` prend le fixing ECB. Mesuré le même jour sur le même
        portefeuille : 1,1693 contre 1,1576, soit 1,01 % d'écart. Ce n'est pas
        une incohérence, ce sont deux questions différentes.
        """
        return await relay_get("/api/v1/portfolio/summary")

    @server.tool()
    async def portfolio_history() -> dict[str, Any]:
        """Courbe de VALEUR du portefeuille en EUR, une valeur par séance.

        Objet métier nu, sans enveloppe. Reconstruite depuis les transactions
        à chaque appel, jamais stockée.

        CE N'EST PAS UNE PERFORMANCE : la courbe monte quand on verse et
        descend quand on retire. Le rendement se lit dans `totals.xirr` de
        `portfolio_summary`.

        À NE PAS RÉCONCILIER avec `portfolio_risk` : la courbe suit un
        calendrier UNION avec report de la dernière clôture connue, là où le
        risque INTERSECTE — un rendement n'existe pas sans ses deux bornes,
        une valeur de portefeuille si. Les points reportés sont nommés ligne
        par ligne dans `stale_lines`.

        Les clôtures sont ajustées des SPLITS et PAS des dividendes, contrairement
        au défaut de la source : la série ajustée des dividendes passe sous les
        prix réellement payés (mesuré : RIO à 88,88 contre 93,37 le 2026-03-05).

        LE CHANGE EST CHERCHÉ VERS L'ARRIÈRE UNIQUEMENT (`fx_rule`) : un point
        n'est jamais converti par un taux postérieur à sa date.
        `fx_max_staleness_days` donne le pire écart en jours entre un point et
        le taux qui l'a converti — `0` sur le portefeuille actuel, et `null`
        quand aucun taux n'a servi (portefeuille intégralement en euros). `0`
        et `null` ne disent PAS la même chose.

        200 avec `points: []` et `unavailable_reason` quand il n'y a rien à
        tracer — jamais 404, jamais 503.
        """
        return await relay_get("/api/v1/portfolio/history")

    @server.tool()
    async def portfolio_benchmark() -> dict[str, Any]:
        """Le portefeuille contre un ETF halal, FLUX POUR FLUX.

        Objet métier nu, sans enveloppe. Les mêmes montants, aux mêmes dates,
        placés dans `ISDW.L` (MSCI World Islamic, USD) : c'est la seule lecture
        qui réponde à la question d'un DCA, où l'essentiel du résultat vient de
        QUAND l'argent est entré. Une courbe d'indice base 100 mesurerait
        l'indice, pas la stratégie.

        L'écart est en POINTS ANNUALISÉS (`delta_annualized_pt`), positif quand
        le portefeuille est devant.

        TROIS ASYMÉTRIES, TOUTES EN FAVEUR DU BENCHMARK, listées dans
        `caveats` : il ne paie aucun frais de courtage, ses distributions sont
        réinvesties BRUTES quand celles du portefeuille sont encaissées nettes
        de retenue à la source, et la simulation SUPPOSE que les mêmes montants
        auraient été versés aux mêmes dates. Un portefeuille qui bat ce
        benchmark le bat donc malgré elles.

        Le taux est ANNUALISÉ : sur une fenêtre courte, l'annualisation amplifie
        des deux côtés. À lire avec `portfolio.xirr_window_days`.

        LA COURBE DU BENCHMARK EST SERVIE (`points`), sur le MÊME calendrier que
        `portfolio_history` — mêmes dates, `calendar_rule: union` — pour que les
        deux se superposent sans qu'aucun consommateur ait à rejouer les flux.
        Chaque point porte `value_eur`, `units` (le compte de parts, qui dit
        qu'un bond est un VERSEMENT et pas le marché) et `carried_forward`
        (cours de Londres reporté un jour où le portefeuille cote encore).
        Le dernier point vaut exactement `benchmark.final_value_eur`.

        200 avec `unavailable_reason` quand il n'y a rien à comparer ou que le
        symbole de référence est muet — jamais 404, jamais 503.
        """
        return await relay_get("/api/v1/portfolio/benchmark")

    @server.tool()
    async def portfolio_risk() -> dict[str, Any]:
        """Mesure de risque : covariance empirique et GARCH(1,1) par ligne.

        MESURE SEULEMENT — aucune allocation n'est proposée.

        DEUX BLOCS, DEUX NIVEAUX DE CONFIANCE, jamais fusionnés. `portfolio`
        est une covariance empirique sur séances intersectées : pas de modèle,
        pas d'hypothèse de loi. `garch` est un modèle, donc il a des gardes —
        `omega > 0`, `alpha > 0`, `alpha + beta < 1` strict — et une seule qui
        tombe met TOUT le bloc du ticker à `null`. Les agréger donnerait un
        chiffre dont personne ne pourrait dire ce qu'il suppose.

        `convergence_flag == 0` NE PROUVE RIEN : mesuré, l'optimiseur annonce
        le succès en rendant une variance inconditionnelle négative. Le flag
        sert à invalider, jamais à valider.

        `as_of` est la dernière séance close, horloge New York, y compris pour
        les lignes XETRA. Les poids sont ceux de cette clôture
        (`weights_priced_at: "as_of_close"`), pas d'un prix live : c'est ce qui
        rend la réponse reproductible.

        Change au FIXING ECB, pas au spot — cf. `portfolio_summary`.
        """
        return await relay_get("/api/v1/portfolio/risk")

    @server.tool()
    async def portfolio_dca() -> dict[str, Any]:
        """Discipline DCA : cible déclarée, versé réel par mois, écart.

        CONSTAT FACTUEL — aucune projection, aucun conseil, aucun jugement. Les
        statuts sont descriptifs : `below_target` dit où se situe un mois, pas ce
        qu'il aurait fallu faire.

        SEULS LES VERSEMENTS (`DEPOSIT`) entrent. Un achat mesure ce qu'on
        investit, un versement ce qu'on apporte : ne pas confondre cette série
        avec les flux d'achat de `portfolio_transactions`.

        LA SÉRIE COMMENCE AU PREMIER DÉPÔT, jamais avant, et `coverage` dit
        pourquoi AVEC sa preuve chiffrée : `purchases_before_first_deposit`
        compte les achats antérieurs au premier versement enregistré. Quand ce
        compte n'est pas nul, le registre des versements est incomplet à son
        début — un « 0 € versé » sur les mois d'avant serait faux, et ces mois ne
        sont donc pas servis.

        CINQ STATUTS. `month_in_progress` couvre le mois COURANT : son `gap_eur`
        est servi parce qu'il est mesurable, mais un mois inachevé ne se lit pas
        comme un manquement. `no_deposit` (rien versé, mois révolu) est distinct
        de `below_target` (versé, mais sous la borne).

        L'ÉCART EST UNE DISTANCE SIGNÉE À L'INTERVALLE : négatif sous la borne
        basse, positif au-dessus de la haute, exactement 0 à l'intérieur. Quand
        `target.max_eur` est `null`, la cible n'a qu'une borne basse et
        `above_target` est inatteignable par construction.

        CHANGE : chaque versement est converti au taux de SON jour
        (`fx_rate_to_eur`), jamais au spot d'aujourd'hui. Le détail par versement
        est servi dans `deposits` pour que le total du mois soit vérifiable — un
        mois peut agréger plusieurs taux.

        200 avec `unavailable_reason` quand la cible n'a pas encore été saisie
        (`no_target_set`) ou qu'aucun versement n'est enregistré
        (`no_deposit_recorded`) : les montants restent servis, seuls les écarts
        et les statuts sortent à `null`. La cible se pose par un PUT, qui n'est
        délibérément PAS exposé en MCP — un agent ne fixe pas l'objectif
        d'épargne de l'utilisateur.
        """
        return await relay_get("/api/v1/portfolio/dca")

    @server.tool()
    async def portfolio_fx_eurusd() -> dict[str, Any]:
        """Taux EUR/USD courant utilisé pour la valorisation (spot yfinance)."""
        return await relay_get("/api/v1/portfolio/fx/eurusd")

    @server.tool()
    async def portfolio_macro_context() -> dict[str, Any]:
        """Pour chaque position, son indice de référence et ses matières premières.

        Mappings manuels, définis dans `app/config_portfolio.py`. Une position
        sans mapping sort avec des références `null` — jamais un rapprochement
        deviné.
        """
        return await relay_get("/api/v1/portfolio/macro-context")

    # --- Macro --------------------------------------------------------------

    @server.tool()
    async def macro_us_dashboard() -> dict[str, Any]:
        """Tableau de bord macro US : dernières valeurs des séries FRED clés.

        Enveloppe `{source, data, cached}` — PAS celle des endpoints ticker.
        Aucune donnée disponible -> `source: "none"`, jamais une source nommée
        sur un tableau vide.
        """
        return await relay_get("/api/v1/macro/us/dashboard")

    @server.tool()
    async def macro_us_series(series_key: UsSeriesKey) -> dict[str, Any]:
        """Historique d'une série macro US (FRED), 120 derniers points.

        Les clés valides sont dans le schéma de cet outil : inutile de
        provoquer une erreur pour les découvrir. Côté API, une clé inconnue
        rend **400** — pas 404 — avec la liste dans `detail`.

        Ce schéma est plus STRICT que l'API : la route accepte `cpi` comme
        `CPI` (elle met en majuscules elle-même), le schéma non. Seule
        divergence d'entrée du MCP, assumée — l'erreur de validation liste les
        mêmes clés, sans aller-retour.

        Enveloppe `{source, series_id, series, data}`, propre à cette famille.
        """
        return await relay_get(f"/api/v1/macro/us/series/{series_key}")

    @server.tool()
    async def macro_eu_dashboard() -> dict[str, Any]:
        """Tableau de bord macro zone euro : dernières valeurs des séries BCE.

        Enveloppe `{source, data, cached}`.
        """
        return await relay_get("/api/v1/macro/eu/dashboard")

    @server.tool()
    async def macro_eu_series(series_key: EuSeriesKey) -> dict[str, Any]:
        """Observations d'une série macro zone euro (BCE), 120 derniers points.

        Même contrat que `macro_us_series` : clés dans le schéma, 400 côté API
        sur une clé inconnue, et un schéma plus strict que la route.
        """
        return await relay_get(f"/api/v1/macro/eu/series/{series_key}")

    # --- Marchés ------------------------------------------------------------

    @server.tool()
    async def markets_indices() -> dict[str, Any]:
        """Instantané des principaux indices mondiaux.

        Enveloppe `{source, data, cached}`. Aucune source ne répond ->
        `source: "none"` et `data` vide.
        """
        return await relay_get("/api/v1/markets/indices")

    @server.tool()
    async def markets_forex() -> dict[str, Any]:
        """Instantané des principales paires de change.

        Enveloppe `{source, data, cached}`.
        """
        return await relay_get("/api/v1/markets/forex")

    @server.tool()
    async def markets_commodities() -> dict[str, Any]:
        """Instantané des principales matières premières.

        Enveloppe `{source, data, cached}`.
        """
        return await relay_get("/api/v1/markets/commodities")

    @server.tool()
    async def markets_ipo_calendar() -> dict[str, Any]:
        """Introductions en bourse des 30 prochains jours (Finnhub)."""
        return await relay_get("/api/v1/markets/ipo-calendar")

    # --- Screener -----------------------------------------------------------

    @server.tool()
    async def screener_options() -> dict[str, Any]:
        """Valeurs possibles des filtres du screener, et dates des snapshots.

        À APPELER AVANT `screener` : secteurs, industries, pays, places et
        catégories de capitalisation y sont énumérés tels que la base les
        contient. Un libellé approché ne matchera rien.

        DEUX DATES DISTINCTES, à ne pas confondre : `snapshot_date` date
        l'univers, `metrics_snapshot_date` date les ratios financiers. Les
        mélanger masquerait un bulk périmé derrière un univers frais.
        """
        return await relay_get("/api/v1/screener/options")

    @server.tool()
    async def screener(
        sector: str | None = None,
        industry: str | None = None,
        country: str | None = "United States",
        exchange: str | None = None,
        mic: str | None = None,
        market_cap: str | None = None,
        include_delisted: bool = False,
        min_roe: float | None = None,
        max_roe: float | None = None,
        min_roa: float | None = None,
        min_net_margin: float | None = None,
        min_operating_margin: float | None = None,
        max_lt_debt_to_equity: float | None = None,
        min_current_ratio: float | None = None,
        max_current_ratio: float | None = None,
        min_revenue_cagr_3y: float | None = None,
        min_revenue_cagr_5y: float | None = None,
        min_net_income_cagr_3y: float | None = None,
        sort: str | None = None,
        order: str = "desc",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Filtre l'univers d'actions sur des critères sectoriels et financiers.

        Ratios calculés en interne depuis les companyfacts XBRL de la SEC, pour
        ~6 900 émetteurs US vivants. Appeler `screener_options` d'abord pour
        connaître les valeurs acceptées des filtres catégoriels.

        UN FILTRE FINANCIER ACTIF EXCLUT LES ÉMETTEURS SANS LA MÉTRIQUE, par
        construction : en SQL, `roe > 15` ne matche jamais `NULL` — trois
        valeurs logiques, et `NULL > 15` vaut `UNKNOWN`. C'est voulu : demander
        « ROE supérieur à 15 % » ne peut pas légitimement rendre un émetteur
        dont le ROE est inconnu. Conséquence à connaître avant de s'étonner
        d'un total qui chute : la couverture plafonne à 5 445 émetteurs sur
        `roa` et descend à 2 104 sur `net_income_cagr_3y`.

        DEUX GARDES SUR LES SIGNES, qui expliquent des absences. Capitaux
        propres négatifs ou nuls -> `roe` et `lt_debt_to_equity` à `null`
        (760 émetteurs sur 6 909) : une société qui perd de l'argent avec des
        fonds propres négatifs afficherait sinon un ROE positif. Et un CAGR
        exige ses DEUX bornes strictement positives.

        Aucun écrêtage : un ROE de 649 % (HALO) est réel — rachats massifs,
        fonds propres réduits. `max_roe` est le levier offert à l'appelant, pas
        une limite imposée.

        `fiscal_period_end` date chaque ligne, et ce n'est pas décoratif :
        85,4 % des émetteurs clôturent en décembre, les autres s'étalent sur
        dix mois, et deux lignes peuvent porter des périodes distantes de
        11 mois.

        Objet métier nu, sans enveloppe. `limit` borne la réponse.
        """
        params: dict[str, Any] = {
            "include_delisted": "true" if include_delisted else "false",
            "order": order,
            "limit": limit,
            "offset": offset,
        }
        optional = {
            "sector": sector,
            "industry": industry,
            "country": country,
            "exchange": exchange,
            "mic": mic,
            "market_cap": market_cap,
            "min_roe": min_roe,
            "max_roe": max_roe,
            "min_roa": min_roa,
            "min_net_margin": min_net_margin,
            "min_operating_margin": min_operating_margin,
            "max_lt_debt_to_equity": max_lt_debt_to_equity,
            "min_current_ratio": min_current_ratio,
            "max_current_ratio": max_current_ratio,
            "min_revenue_cagr_3y": min_revenue_cagr_3y,
            "min_revenue_cagr_5y": min_revenue_cagr_5y,
            "min_net_income_cagr_3y": min_net_income_cagr_3y,
            "sort": sort,
        }
        # `None` retiré plutôt que transmis : un `sector=None` en query string
        # deviendrait la chaîne « None » et filtrerait sur un secteur qui
        # n'existe pas, en rendant zéro ligne sans rien signaler.
        params.update({k: v for k, v in optional.items() if v is not None})
        return await relay_get(
            "/api/v1/screener", params, narrow_with="un `limit` plus petit"
        )
