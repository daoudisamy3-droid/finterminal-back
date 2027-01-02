"""Configuration centrale de FinTerminal Backend.

Charge les variables d'environnement et expose des constantes globales.
L'application doit pouvoir démarrer même si certaines variables sont absentes ;
les sources concernées sont alors simplement désactivées.
"""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

FMP_API_KEY: str | None = os.getenv("FMP_API_KEY") or None
FMP_BASE_URL: str = "https://financialmodelingprep.com"

SEC_EDGAR_USER_AGENT: str | None = os.getenv("SEC_EDGAR_USER_AGENT") or None
SEC_EDGAR_DATA_URL: str = "https://data.sec.gov"
SEC_EDGAR_SEARCH_URL: str = "https://efts.sec.gov/LATEST/search-index"
SEC_TICKERS_URL: str = "https://www.sec.gov/files/company_tickers.json"

REDIS_URL: str | None = os.getenv("REDIS_URL") or None

# --- Clé partagée d'accès à l'API -------------------------------------------
#
# L'API n'avait AUCUNE authentification : mesuré le 20/08, un `curl` sans
# aucun en-tête servait `/api/v1/portfolio/transactions`, c'est-à-dire le
# portefeuille nominatif, depuis n'importe où.
#
# CE QUE CETTE CLÉ PROTÈGE, ET CE QU'ELLE NE PROTÈGE PAS. Le front est un SPA
# statique : la clé part dans le bundle JavaScript servi au navigateur. La
# barre passe donc de « connaître l'URL » à « ouvrir les devtools » — c'est
# une gêne, pas un secret. Elle arrête le balayage opportuniste et
# l'indexation ; elle n'arrête pas quelqu'un qui veut entrer. Fermer
# réellement le portefeuille demande une authentification côté front, qui est
# un autre chantier. Ne jamais présenter cette clé comme davantage.
#
# Le même en-tête sert au serveur MCP (`claude mcp add --header`), ce qui est
# la seconde raison de le câbler ici plutôt que dans un proxy.
#
# Absente ⇒ contrôle désactivé, l'app démarre normalement : même règle de
# dégradation gracieuse que toutes les autres clés du fichier.
API_SHARED_KEY: str | None = os.getenv("FINTERMINAL_API_KEY") or None

# Nom de l'en-tête porteur. `X-` plutôt qu'`Authorization` : ce n'est pas un
# jeton d'identité, personne ne s'authentifie, et emprunter le vocabulaire
# d'OAuth ferait croire à un mécanisme qui n'existe pas ici.
API_KEY_HEADER: str = "X-FinTerminal-Key"

# Origines autorisées par CORS. Les valeurs par défaut sont MESURÉES : le
# front de prod répond 200 sur `finterminal-front-production.up.railway.app`,
# et `vite.config.js` sert le dev sur le port 5173.
#
# Surchargeables par variable d'environnement (liste séparée par des virgules)
# pour qu'un changement de domaine n'exige pas un déploiement de code.
_DEFAULT_CORS_ORIGINS = [
    "https://finterminal-front-production.up.railway.app",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
CORS_ALLOWED_ORIGINS: list[str] = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
] or _DEFAULT_CORS_ORIGINS

# --- D254 (F52) : le serveur MCP et le rebinding DNS ------------------------
#
# `FastMCP` était construit sans `transport_security`, donc sans contrôle de
# l'en-tête `Host`. L'attaque visée n'est PAS la production : un attaquant ne
# peut pas faire pointer le domaine Railway sur autre chose. Elle vise
# l'INSTANCE LOCALE — une page web que la victime ouvre fait résoudre son
# propre domaine vers 127.0.0.1, puis appelle `/mcp` ; le navigateur envoie
# alors `Host: attaquant.example`. Et sur un poste de développement, aucune
# clé n'étant configurée, `SharedKeyMiddleware` est inerte : le portefeuille
# est lisible. C'est la dégradation gracieuse du dépôt, retournée contre lui.
#
# Mesuré dans la bibliothèque (`mcp.server.transport_security`) avant de
# choisir ces valeurs, parce qu'une erreur ici coupe le connecteur :
#
#   `_validate_host` : un `Host` ABSENT est REFUSÉ ; le motif `hôte:*`
#       accepte n'importe quel port.
#   `_validate_origin` : un `Origin` ABSENT est ACCEPTÉ — c'est le cas d'un
#       appel serveur à serveur, donc le connecteur claude.ai passe.
#
# `RAILWAY_PUBLIC_DOMAIN` est lu EN PREMIER : Railway l'injecte, donc le vrai
# domaine entre tout seul et un changement de domaine ne casse rien. Le
# littéral reste en secours, pour le cas où la variable ne serait pas injectée.
# Et `MCP_ALLOWED_HOSTS` surcharge tout : si l'hôte servi diffère, la panne se
# répare par une variable, sans déploiement de code.
_DOMAINE_RAILWAY = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip()
MCP_ALLOWED_HOSTS: list[str] = [
    hote.strip()
    for hote in os.getenv("MCP_ALLOWED_HOSTS", "").split(",")
    if hote.strip()
] or (
    ([_DOMAINE_RAILWAY, f"{_DOMAINE_RAILWAY}:*"] if _DOMAINE_RAILWAY else [])
    + [
        "finterminal-back-production.up.railway.app",
        "finterminal-back-production.up.railway.app:*",
        "localhost",
        "localhost:*",
        "127.0.0.1",
        "127.0.0.1:*",
        "testserver",  # le `TestClient` de Starlette
    ]
)

# Les origines du front, plus celle du connecteur. Un `Origin` absent passe
# déjà (cf. ci-dessus) : cette liste ne sert qu'aux appels de navigateur.
MCP_ALLOWED_ORIGINS: list[str] = [
    origine.strip()
    for origine in os.getenv("MCP_ALLOWED_ORIGINS", "").split(",")
    if origine.strip()
] or [*CORS_ALLOWED_ORIGINS, "https://claude.ai"]


# --- OAuth du connecteur claude.ai ------------------------------------------
#
# Le formulaire « Ajouter un connecteur personnalisé » de claude.ai n'accepte
# qu'un `client_id` et un `client_secret` OAuth : aucun champ d'en-tête, aucun
# jeton statique. Ces deux variables sont donc l'unique moyen de brancher le
# connecteur web — le CLI, lui, continue par `X-FinTerminal-Key`.
#
# Absentes ⇒ le flux OAuth ne s'active pas et l'API se comporte exactement
# comme avant. Même règle de dégradation gracieuse que partout ailleurs.
#
# `client_id` N'EST PAS UN SECRET : il circule dans l'URL d'autorisation. Ce
# qui protège, c'est l'écran de consentement, qui exige `FINTERMINAL_API_KEY`.
# Un flux qui auto-approuverait ouvrirait l'API à quiconque connaît cet
# identifiant public.
OAUTH_CLIENT_ID: str | None = os.getenv("OAUTH_CLIENT_ID") or None
OAUTH_CLIENT_SECRET: str | None = os.getenv("OAUTH_CLIENT_SECRET") or None

# URIs de redirection autorisées, séparées par des virgules. Le SDK les compare
# EXACTEMENT à celle demandée : une URI non listée fait échouer l'autorisation
# avant tout écran. C'est la défense contre la redirection ouverte, et elle ne
# tolère pas l'à-peu-près — pas de joker, pas de préfixe.
OAUTH_REDIRECT_URIS: list[str] = [
    uri.strip()
    for uri in os.getenv("OAUTH_REDIRECT_URIS", "").split(",")
    if uri.strip()
]

# Un seul scope, et il dit ce que le périmètre v1 est : la lecture. Les 39
# outils sont identiques à ceux du CLI — deux surfaces aux périmètres
# différents recréeraient la divergence qu'on avait refusée sur l'ancienne `/all`.
OAUTH_SCOPES: list[str] = ["finterminal:read"]

# URL publique sous laquelle cette API est joignable, SANS chemin ni barre
# finale. Elle devient l'`issuer` du serveur d'autorisation.
#
# Configurée et non déduite de la requête, contrairement au `WWW-Authenticate`
# du 401. Les deux cas sont différents : ce défi-là désigne une URL de
# métadonnées à lire tout de suite, sur la connexion en cours, alors que
# l'`issuer` est GRAVÉ dans les métadonnées servies et dans l'audience des
# jetons émis. Le déduire ferait dépendre l'identité du serveur
# d'autorisation de l'en-tête `Host` de l'appelant — c'est-à-dire d'une valeur
# que l'appelant choisit. RFC 8414 exige en outre HTTPS, ce que le SDK
# vérifie (`validate_issuer_url`).
#
# Absente ⇒ aucune route OAuth n'est montée. Le flux ne s'active pas à moitié :
# monter `/authorize` sans savoir sous quelle URL on est joignable servirait
# des métadonnées fausses, donc un connecteur qui échoue au dernier moment
# plutôt qu'un flux visiblement absent.
OAUTH_ISSUER_URL: str | None = (os.getenv("OAUTH_ISSUER_URL") or "").rstrip("/") or None

FINNHUB_API_KEY: str | None = os.getenv("FINNHUB_API_KEY") or None
FINNHUB_BASE_URL: str = "https://finnhub.io/api/v1"

FRED_API_KEY: str | None = os.getenv("FRED_API_KEY") or None
FRED_BASE_URL: str = "https://api.stlouisfed.org/fred"

TWELVEDATA_API_KEY: str | None = os.getenv("TWELVEDATA_API_KEY") or None

# CFTC Commitments of Traders — API Socrata publique, SANS clé (mesuré le
# 2026-09-17 : 200 sans en-tête). Le jeton d'application est OPTIONNEL : il
# relève seulement le plafond de débit que Socrata applique aux appels
# anonymes, sans ouvrir aucune donnée. Absent ⇒ appels anonymes, jamais un
# boot cassé. Il n'est jamais journalisé.
CFTC_APP_TOKEN: str | None = os.getenv("CFTC_APP_TOKEN") or None
CFTC_BASE_URL: str = "https://publicreporting.cftc.gov/resource"
# Budget propre, `CFTC_LIMITER` : autre régulateur, autre politique, autre
# sanction (doctrine FINRA). Socrata ne publie pas de plafond chiffré pour
# l'anonyme ; un positionnement complet coûte 2 requêtes, cachées 6 h. 1 req/s
# et une rafale de 4 n'approchent aucun plafond raisonnable.
CFTC_RATE_LIMIT_PER_SEC: float = 1.0
CFTC_RATE_BURST: int = 4

# --- NY Fed (positions des primary dealers, FR 2004) ------------------------
#
# `markets.newyorkfed.org/api/pd/` répond sans clé (R55-0, 57 appels sur 57 en
# 200, pire latence médiane 0,087 s). Budget PROPRE, `NYFED_LIMITER` : la NY
# Fed ne publie pas de plafond, une réponse complète coûte 19 appels, cachés
# 6 h. La rafale de 20 les couvre à froid sans attente, 4 req/s ensuite.
NYFED_BASE_URL: str = "https://markets.newyorkfed.org/api"
NYFED_RATE_LIMIT_PER_SEC: float = 4.0
NYFED_RATE_BURST: int = 20

# --- Trésor américain, Fiscal Data (dette et charge d'intérêts, P25/R127) ----
#
# Sans clé, aucun quota publié ; une rafale de 20 appels a rendu 20 × 200
# (mesure du 2026-12-28). Budget PROPRE, `TREASURY_FISCAL_LIMITER` : le job
# quotidien coûte 2 appels (une page de 10 000 lignes par jeu).
TREASURY_FISCAL_BASE_URL: str = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service"
TREASURY_FISCAL_RATE_LIMIT_PER_SEC: float = 2.0
TREASURY_FISCAL_RATE_BURST: int = 5

# --- FMI, API SDMX (budget et dette des États : WEO et GDD, P25/R149-1) -------
#
# Sans clé ni compte (R113, R149). XML SDMX 2.1 seulement : le JSON rend 500.
# Le FMI interdit l'aspiration en masse : UNE requête par flux, les 40 pays du
# panel dans la clé ; le job hebdomadaire coûte 2 appels. Budget PROPRE,
# `IMF_SDMX_LIMITER`, au plus 1 req/s.
IMF_SDMX_BASE_URL: str = "https://api.imf.org/external/sdmx/2.1"
IMF_SDMX_RATE_LIMIT_PER_SEC: float = 1.0
IMF_SDMX_RATE_BURST: int = 2

# --- OFR (Office of Financial Research, R128) -------------------------------
#
# Sans clé ni inscription (mesure du 2026-12-28, `mesure-ofr.md`). Aucun quota
# documenté, aucun en-tête de limite : l'API passe par AWS API Gateway, qui peut
# brider sans prévenir. Un passage du job coûte 3 appels ; 1 req/s suffit.
OFR_FSI_URL: str = "https://www.financialresearch.gov/financial-stress-index/data/fsi.csv"
OFR_API_BASE_URL: str = "https://data.financialresearch.gov"
OFR_RATE_LIMIT_PER_SEC: float = 1.0
OFR_RATE_BURST: int = 3

# --- FMI PortWatch (trafic des détroits et des ports) -----------------------
#
# Services ArcGIS publics, sans clé (R60-0 : 28 détroits sur 400 jours en
# 0,257 s, 2 pages ; un port en moins de 0,05 s). Budget PROPRE,
# `PORTWATCH_LIMITER` : ArcGIS ne publie pas de plafond pour ces services, une
# réponse coûte 1 à 2 appels, cachés 6 h.
PORTWATCH_BASE_URL: str = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services"
PORTWATCH_RATE_LIMIT_PER_SEC: float = 4.0
PORTWATCH_RATE_BURST: int = 10

# --- Federal Reserve Board (documents du FOMC) ------------------------------
#
# `www.federalreserve.gov` répond sans clé (R63-0 : la page du calendrier en
# 0,052 s, le flux en 0,034 s, 94 documents en 0,145 s de médiane, tout en
# 200). Budget PROPRE, `FED_LIMITER` : le Board ne publie pas de plafond ; une
# liste coûte 2 appels à froid, une réunion 2 de plus, tous cachés.
FED_BASE_URL: str = "https://www.federalreserve.gov"
FED_RATE_LIMIT_PER_SEC: float = 2.0
FED_RATE_BURST: int = 6

# --- EIA (U.S. Energy Information Administration) ---------------------------
#
# DEUX SURFACES, ET UNE SEULE DEMANDE UNE CLÉ.
#
# 1. `ir.eia.gov` — les rapports hebdomadaires en CSV, SANS CLÉ. Mesuré le
#    2026-09-17, sans aucun en-tête : `wpsr/table{n}.csv` et `ngs/wngsr.csv`
#    rendent 200 en 0,33 à 0,40 s. C'est le chemin par défaut, et il porte
#    l'essentiel de ce que sert `/macro/energy/*` — y compris l'écart à la
#    moyenne 5 ans côté GAZ, que l'EIA publie elle-même dans le fichier.
#
# 2. `api.eia.gov/v2` — l'API, CLÉ OBLIGATOIRE. Mesuré : sans clé, 403
#    `API_KEY_MISSING` ; avec une clé fausse, 403 `API_KEY_INVALID`. Elle
#    n'apporte qu'une chose que les CSV n'ont pas : l'HISTORIQUE, donc l'écart
#    à la moyenne 5 ans côté PÉTROLE, que le rapport pétrole ne publie pas.
#
# Absente ⇒ bloc `seasonal` en `unavailable` avec `eia_key_missing`, l'app
# démarre et les deux routes répondent 200. Même règle de dégradation
# gracieuse que toutes les autres clés de ce fichier.
#
# La clé est GRATUITE, auto-enregistrable par e-mail en une page :
# https://www.eia.gov/opendata/register.php — c'est cette URL exacte que
# l'API renvoie dans son message d'erreur.
EIA_API_KEY: str | None = os.getenv("EIA_API_KEY") or None
EIA_API_BASE_URL: str = "https://api.eia.gov/v2"
EIA_IR_BASE_URL: str = "https://ir.eia.gov"
# Budget propre, `EIA_LIMITER` — jamais celui d'un autre fournisseur. L'EIA ne
# publie AUCUN plafond chiffré : sa documentation dit seulement que les
# programmes « must throttle the number of the requests they make per second
# and per hour ». Faute de chiffre, on se cale bas. La rafale de 10 couvre
# l'appel pétrole complet à froid (3 CSV + 7 séries v2) sans attente — même
# dimensionnement que `FRED_RATE_BURST` pour les 14 séries du tableau de bord.
EIA_RATE_LIMIT_PER_SEC: float = 2.0
EIA_RATE_BURST: int = 10
TWELVEDATA_BASE_URL: str = "https://api.twelvedata.com"

# multpl.com — CAPE de Shiller, P/E et rendements du S&P 500 depuis 1871.
#
# AUCUNE clé, aucune API : du HTML scrapé. `robots.txt` mesuré le 2026-09-18
# ne porte qu'une ligne `Sitemap:` — ni `Disallow`, ni `Crawl-delay`. Le site
# ne publie donc AUCUN plafond, et c'est exactement pourquoi on se cale très
# bas : c'est un site personnel qui rend un service gratuit, pas un
# fournisseur avec un contrat. Le pire cas — 4 pages à froid, une fois par
# jour — passe en 8 secondes d'attente imposée, ce que personne ne remarque
# derrière un cache de 24 h.
#
# Budget PROPRE, `MULTPL_LIMITER` (dans `app/services/multpl.py`) : jamais
# `SEC_LIMITER`, `FRED_LIMITER`, `FINRA_LIMITER`, `CFTC_LIMITER` ni
# `EIA_LIMITER`. La règle « un limiteur par fournisseur » n'a pas d'exception
# de commodité, et elle vaut d'autant plus quand la sanction est inconnue.
# Yahoo Finance — AUCUN plafond publié, et la mesure interdit de borner nos
# appels (D252, F36).
#
# Mesuré le 2026-12-26 : **UN de nos appels émet de UNE à QUATRE requêtes
# HTTP**, sur deux hôtes (`query1` et `query2`), avec un échange de jeton
# (`/v1/test/getcrumb`) que `yfinance` déclenche seul.
#
# | notre appel | requêtes réellement émises |
# |---|---:|
# | `get_quote_snapshot` | **4** |
# | `get_history` | 2 (la même adresse deux fois) |
# | `get_financials` | 1 |
#
# Un budget posé sur nos méthodes aurait donc rassuré sans borner : à un
# compteur de un, le trafic réel vaut quatre. **Le budget est posé sur la
# SESSION** — chaque `get`/`post`/`request` émis par `yfinance` passe par lui,
# quelle que soit la méthode qui l'a déclenché, et les requêtes internes de
# `yfinance` comme son échange de jeton sont comptées.
#
# 2 req/s rafale 8 : prudence de fournisseur sans contrat, même raisonnement
# que `MULTPL_LIMITER`. La rafale couvre les quatre requêtes de `.info` plus
# une marge ; le débit soutenu tient les onze lignes du panel à froid en six
# secondes, sous le timeout du front.
#
# Budget PROPRE, `YAHOO_LIMITER` : jamais `SEC_LIMITER`, `FRED_LIMITER`,
# `FINRA_LIMITER`, `CFTC_LIMITER`, `EIA_LIMITER` ni `MULTPL_LIMITER`.
YAHOO_RATE_LIMIT_PER_SEC: float = 2.0
YAHOO_RATE_BURST: int = 8

# D304-3b — durée maximale d'UN appel yfinance (un fil), au-delà de laquelle
# la réponse sort en 503 et le fil est abandonné. 90 s = les 60 s d'attente de
# jeton que le limiteur accorde au plus (D304-3, m5) + les 30 s qu'yfinance
# donne à une requête (m2 : `curl_cffi` borne la durée TOTALE). Un appel plus
# long n'est donc pas une source lente : c'est une file derrière le verrou de
# yfinance (m3, six appels d'1 s sortis en 12,21 s). `/macro-context` à froid
# (20,84 s, D296) passe sous ce plafond.
YAHOO_CALL_CEILING_SECONDS: float = 90.0

MULTPL_BASE_URL: str = "https://www.multpl.com"
MULTPL_RATE_LIMIT_PER_SEC: float = 0.5
MULTPL_RATE_BURST: int = 2

# Cboe — courbe des futures VIX, SKEW et indices de volatilité (R23-1).
#
# AUCUNE clé, aucune API documentée : l'adresse `term_structure` que la feuille
# annonçait n'existe plus (403 S3, `docs/phase0/vix-structure.md` §0). Des
# fichiers publics, lus par une session `curl_cffi` (Chrome 124) : le règlement
# du jour sur `www.cboe.com` et les clôtures quotidiennes des sept indices sur
# `cdn.cboe.com`. Les cotations différées refusent en 403 depuis le 2026-11-27
# et ne sont plus lues (`docs/phase0/vix-clotures.md`). Une réponse complète
# coûte 9 requêtes à froid (2 règlements, 7 fichiers).
#
# Budget PROPRE, `CBOE_LIMITER` (dans `app/services/cboe.py`), aucun plafond
# publié : même raisonnement que `MULTPL_LIMITER`.
CBOE_SETTLEMENT_URL: str = (
    "https://www.cboe.com/us/futures/market_statistics/settlement/csv?dt={d}"
)
CBOE_HISTORY_URL: str = (
    "https://cdn.cboe.com/api/global/us_indices/daily_prices/{s}_History.csv"
)
CBOE_RATE_LIMIT_PER_SEC: float = 2.0
CBOE_RATE_BURST: int = 10

# Atlanta Fed — classeur du modèle GDPNow (R24-1b), sans clé.
#
# Palmarès, évolution du trimestre et erreur selon la position de l'estimation
# (`docs/phase0/gdpnow.md` §6) : FRED ne les a pas, ou les a faux (§5.3).
# 10 987 247 octets, 2,8 s de téléchargement et 0,85 s de lecture mesurés le
# 2026-11-17 depuis le poste, par `curl_cffi` (Chrome 124) ; la joignabilité
# depuis Railway n'est pas mesurée : un refus s'y lit en `unavailable_reason`.
# --- Banque mondiale, « Pink Sheet » des matières premières (Parallèle P14) --
#
# C'est une PAGE, pas le classeur, et c'est la décision du lot. Mesuré le
# 11/12/2026 : trois identifiants de document répondent HTTP 200 avec un
# classeur valide ; deux s'arrêtent à 2024M12 et 2025M12, soit 24 et 12 mois
# avant le jour de la mesure, et rien dans la réponse ne les distingue du
# courant. Écrire une URL de classeur en dur, c'est servir des prix d'il y a un
# an sans que rien ne le dise. Mesures : `docs/phase0/parallele-pink-sheet.md`.
WORLDBANK_CMO_PAGE_URL: str = "https://www.worldbank.org/en/research/commodity-markets"

# Budget PROPRE, `WORLDBANK_LIMITER` (dans `app/services/worldbank.py`) :
# jamais `SEC_LIMITER`, `FRED_LIMITER`, `FINRA_LIMITER`, `CFTC_LIMITER`,
# `EIA_LIMITER`, `MULTPL_LIMITER`, `CBOE_LIMITER` ni `BUNDESBANK_LIMITER`.
# `thedocs.worldbank.org` ne publie aucun plafond : même raisonnement que
# `MULTPL_LIMITER` et `BUNDESBANK_LIMITER`, une sanction inconnue se traite
# comme une sanction sévère. Deux requêtes par lecture froide seulement (la
# page puis le classeur), et le résultat est caché.
WORLDBANK_RATE_LIMIT_PER_SEC: float = 2.0
WORLDBANK_RATE_LIMIT_BURST: int = 4

# Risque géopolitique (GPR, Caldara et Iacoviello), licence CC BY. Adresses lues
# en `href` sur la page des auteurs, jamais devinées ; les noms ne portent pas de
# millésime. Sans clé. `docs/phase0/risque-geopolitique.md`.
GPR_PAGE_URL: str = "https://www.matteoiacoviello.com/gpr.htm"
GPR_DAILY_URL: str = "https://www.matteoiacoviello.com/gpr_files/data_gpr_daily_recent.dta"
GPR_MONTHLY_URL: str = "https://www.matteoiacoviello.com/gpr_files/data_gpr_export.dta"
# Budget propre, aucun plafond publié.
GPR_RATE_LIMIT_PER_SEC: float = 1.0
GPR_RATE_LIMIT_BURST: int = 2

# Bibliothèque de données de Kenneth French, sans clé ; copyright publié, aucune
# condition d'utilisation (reprise décidée par Daoudi, `#385`). Deux archives par
# lecture froide, 1,8 s mesuré. `docs/phase0/recessions-par-industrie.md`.
FRENCH_PAGE_URL: str = (
    "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html"
)
FRENCH_FTP_URL: str = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp"
# Budget propre, aucun plafond publié.
FRENCH_RATE_LIMIT_PER_SEC: float = 1.0
FRENCH_RATE_LIMIT_BURST: int = 2

# R91 — ESEF : filings.xbrl.org et GLEIF sont DEUX fournisseurs, donc DEUX
# budgets. Aucun des deux ne chiffre de plafond — filings.xbrl.org se réserve
# seulement d'en poser — donc on reste prudent. Jamais le limiteur de la SEC,
# de FINRA, de la CFTC ni de Dartmouth : un limiteur par fournisseur.
ESEF_FILINGS_URL: str = "https://filings.xbrl.org/api"
ESEF_ABOUT_URL: str = "https://filings.xbrl.org/docs/about"
ESEF_RATE_LIMIT_PER_SEC: float = 1.0
ESEF_RATE_LIMIT_BURST: int = 2
GLEIF_RECORDS_URL: str = "https://api.gleif.org/api/v1/lei-records"
GLEIF_RATE_LIMIT_PER_SEC: float = 1.0
GLEIF_RATE_LIMIT_BURST: int = 2

ATLANTAFED_GDPNOW_XLSX_URL: str = (
    "https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/"
    "research-and-data/data/gdpnow/GDPTrackingModelDataAndForecasts.xlsx"
)

# Bundesbank — rendement quotidien du Bund 10 ans (`BBSIS`), sans clé.
#
# Second objet de la feuille « Courbe des taux zone euro, Bund 10 ans » : le
# flux `YC` de la BCE est un composite zone euro dont le `REF_AREA` est figé à
# `U2`, sans aucune dimension d'émetteur. Le Bund vient donc forcément
# d'ailleurs. Mesures : `docs/phase0/euro-yield-curve.md` §6.
#
# **Aucune limite n'est documentée**, et c'est précisément la raison d'être
# conservateur : la courbe n'a besoin que d'UN appel par séance, donc un débit
# large n'achèterait rien et une sanction inconnue se paierait cher. Même
# raisonnement que `MULTPL_LIMITER`, dont la sanction est elle aussi inconnue.
#
# Budget PROPRE, `BUNDESBANK_LIMITER` (dans `app/services/bundesbank.py`) :
# jamais `SEC_LIMITER`, `FRED_LIMITER`, `FINRA_LIMITER`, `CFTC_LIMITER`,
# `EIA_LIMITER` ni `MULTPL_LIMITER`. **La BCE en a un depuis D252 (F64)** —
# cette ligne disait « pas de limiteur du tout (gratuite, illimitée, sans clé) »,
# et c'est le mot « illimitée » qui n'avait jamais été établi : voir
# `ECB_RATE_LIMIT_PER_SEC`. Ce n'est de toute façon pas une raison pour qu'un
# hôte emprunte le budget d'un autre fournisseur.
BUNDESBANK_BASE_URL: str = "https://api.statistiken.bundesbank.de/rest/data"
BUNDESBANK_RATE_LIMIT_PER_SEC: float = 2.0
BUNDESBANK_RATE_BURST: int = 5

# Eurostat (lot P24, R130) : budget PROPRE, `EUROSTAT_LIMITER`
# (`app/services/eurostat.py`). Aucune limite écrite dans le guide de l'API
# (lu le 2026-12-28) ; le job fait quatre appels par passage.
EUROSTAT_BASE_URL: str = (
    "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
)
EUROSTAT_RATE_LIMIT_PER_SEC: float = 2.0
EUROSTAT_RATE_BURST: int = 4

# Budget PROPRE de la BCE, `ECB_LIMITER` (dans `app/services/ecb.py`) — D252
# (F64). Jamais celui de la Bundesbank, même si c'est d'elle que le débit est
# repris : deux hôtes, deux sanctions possibles.
#
# **CE QUI A CHANGÉ N'EST PAS UNE MESURE NEUVE, C'EST UNE PHRASE RELUE.** Le
# dépôt écrivait que la BCE est « gratuite, illimitée, sans clé ». Gratuite et
# sans clé sont vérifiables ; **« illimitée » ne l'a jamais été**. Relevé le
# 2026-12-25 : **la BCE ne publie aucune limite**. « Aucune limite publiée » et
# « aucune limite » ne sont pas la même phrase — et le dépôt le savait déjà,
# puisqu'il a tranché l'INVERSE pour la Bundesbank sur la MÊME preuve :
# « aucune limite n'est documentée, d'où la prudence ». Deux sources de même
# nature (l'API SDMX d'une banque centrale, sans clé), deux décisions opposées,
# une seule preuve. C'est cette incohérence que ce lot referme, et non un
# risque nouvellement découvert.
#
# **Le débit est celui de la Bundesbank**, parce que c'est le précédent du dépôt
# pour exactement cette classe de source. Deux clients tiers publics pacent à
# 1 et à 4 req/s : cela ENCADRE le choix sans l'autoriser — ce sont des choix
# d'auteurs, pas une politique de la BCE, et on ne cite pas un tiers comme une
# autorité.
#
# **La rafale vient de la MESURE, pas du voisin**, et c'est le seul des deux
# nombres qui ait été mesuré ici
# (`python -m scripts.measure_d252_limiteurs_yahoo_bce`, sans réseau) :
#
#   tableau de bord zone euro ........  7 appels
#   courbe euro, une variante ........ 11 appels
#   courbe euro, LES DEUX variantes .. 22 appels  <- la rafale la plus lourde
#   taux de référence EUR/USD ........  1 appel
#
# D'où 22 : **aucune page réellement servie n'attend**, et c'est voulu. Le rôle
# de ce limiteur n'est pas de ralentir le trafic légitime, dont la rafale est
# bornée par le code, mais de borner la boucle pathologique — un appelant qui
# en demanderait des milliers. Reprendre la rafale de 5 de la Bundesbank aurait
# fait attendre la courbe **8,5 s**, pour protéger de rien.
ECB_RATE_LIMIT_PER_SEC: float = 2.0
ECB_RATE_BURST: int = 22
# Open Source Asset Pricing — catalogue des signaux de la litterature (P18).
#
# Budget PROPRE, et aucune limite n'est documentee par l'hote : meme prudence
# que `BUNDESBANK_*`, et surtout jamais le limiteur d'un regulateur. Deux
# appels tous les sept jours derriere le cache : le bridage ne coute rien.
RESEARCH_SIGNALS_DOC_URL: str = (
    "https://huggingface.co/datasets/OpenSourceAP/CrossSection/resolve/main/SignalDoc.csv"
)
RESEARCH_SIGNALS_CARD_URL: str = (
    "https://huggingface.co/api/datasets/OpenSourceAP/CrossSection"
)
HUGGINGFACE_RATE_LIMIT_PER_SEC: float = 2.0
HUGGINGFACE_RATE_BURST: int = 4
# Positions vendeuses nettes AGRÉGÉES par émetteur, hors États-Unis.
# Deux autorités, deux budgets PROPRES — jamais `SEC_LIMITER`, `FINRA_LIMITER`,
# `CFTC_LIMITER`, `FRED_LIMITER` ni celui d'un autre fournisseur : la règle
# « un limiteur par fournisseur » n'a pas d'exception de commodité. Aucune des
# deux ne publie de plafond, d'où la même prudence que `BUNDESBANK_LIMITER`.
# Un appel par heure derrière le cache : le bridage ne coûte rien.
#
# Le fichier agrégé de la FCA vit sous `/publication/documents/`, PAS sous
# `/publication/data/` (mesuré : 404). Et surtout, le fichier dont le NOM
# promet le quotidien — `short-positions-daily-update.xlsx` — portait encore le
# 2026-12-12 un `Last-Modified` du **11 juillet 2026** : le nom d'une URL n'est
# pas une affirmation de fraîcheur.
FCA_SHORT_POSITIONS_URL: str = (
    "https://www.fca.org.uk/publication/documents/"
    "aggregated-current-net-short-positions.csv"
)
FCA_RATE_LIMIT_PER_SEC: float = 2.0
FCA_RATE_BURST: int = 4
FINANSTILSYNET_SHORT_POSITIONS_URL: str = (
    "https://www.finanstilsynet.dk/finansielle-temaer/kapitalmarked/"
    "selskabsmeddelelser/aggregerede-korte-nettopositioner"
)
FINANSTILSYNET_RATE_LIMIT_PER_SEC: float = 2.0
FINANSTILSYNET_RATE_BURST: int = 4

# FINRA Query API — short interest bimensuel (Rule 4560).
#
# Les credentials sont OPTIONNELS et le resteront tant que l'accès anonyme
# fonctionne : mesuré, le groupe `otcMarket` répond 200 sans aucun header
# d'authentification. Mais `developer.finra.org` documente une clé comme
# obligatoire — l'écart est un risque de rupture, pas un acquis. Les deux
# variables sont donc câblées dès la v1 : le jour où l'accès anonyme ferme,
# il suffit de les renseigner.
#
# Le credential « Public / Individual » est gratuit et auto-enregistrable via
# FINRA Gateway → API Console. La clé n'ouvre AUCUN quota supplémentaire
# (mêmes 5 000 lignes/requête, mêmes 1 200 req/min/IP) — uniquement des
# datasets non publics.
FINRA_CLIENT_ID: str | None = os.getenv("FINRA_CLIENT_ID") or None
FINRA_CLIENT_SECRET: str | None = os.getenv("FINRA_CLIENT_SECRET") or None
FINRA_API_BASE_URL: str = "https://api.finra.org"
FINRA_TOKEN_URL: str = "https://ews.fip.finra.org/fip/rest/ews/oauth2/access_token"

# FINRA plafonne à 1 200 req/min par IP, soit 20 req/s. On se cale à 5 :
# avec un cache de 24 h sur une donnée qui change 24 fois par an, le débit
# réel est d'une requête par ticker consulté et par jour. Aucune raison de
# s'approcher du plafond d'un régulateur.
FINRA_RATE_LIMIT_PER_SEC: int = 5

FMP_RATE_LIMIT_PER_SEC: int = 5

# FRED plafonne à 120 requêtes/minute PAR CLÉ (429 au-delà) — et non « ~10
# req/s », chiffre que portait la docstring du client. Avec un limiteur GCRA,
# le pire cas sur 60 s vaut `rafale + débit × 60` : 20 + 1,5 × 60 = 110, sous
# le plafond. Le débit brut de 2 req/s autoriserait 20 + 120 = 140. La rafale
# de 20 couvre les 14 séries du tableau de bord à froid sans attente.
FRED_RATE_LIMIT_PER_SEC: float = 1.5
FRED_RATE_BURST: int = 20

# Budget de requêtes SEC, en req/s, PARTAGÉ entre le client httpx d'EDGARService
# et les appels edgartools (cf. app/services/rate_limiter.py).
#
# Pourquoi 6 et pas 10 (le plafond annoncé par la SEC) :
#
# 1. Le budget ne couvre que les requêtes que NOUS émettons. edgartools ajoute
#    par-dessus ses propres retries (jusqu'à 6 tentatives avec backoff sur
#    erreur réseau) et ses redirections, que nous ne comptabilisons pas.
# 2. Le limiteur est process-wide, pas cluster-wide. Passer à deux workers
#    uvicorn doublerait le débit réel ; 6 laisse cette marge sans replonger
#    au-dessus de 10.
# 3. Le coût d'un dépassement est asymétrique : la SEC bannit par IP et le
#    déblocage est manuel. 40 % de marge est bon marché face à ça.
SEC_RATE_LIMIT_PER_SEC: int = 6

# D251 (F45) — plafond d'ÉCRITURE en cache, jamais de réponse.
#
# Les énumérations de cette famille sont fermées (9 unités, 16 fréquences, 3
# agrégations), mais `observation_start`, `observation_end` et `limit` ne le
# sont PAS. Mesuré sur DGS10, qui commence au 1962-01-02 : 23 734 jours
# admissibles, donc **281 663 245 couples (début, fin) légaux**, fois 100 000
# valeurs de `limit`, fois 9 unités — **2,5 × 10^14 identifiants de cache
# distincts pour UNE série**, et le registre en compte 78.
#
# Une observation FRED pèse 101 octets sérialisés : 120 points font 12 Kio,
# 100 000 en font **9,63 Mio**. Un appelant qui fait varier les dates écrit
# donc des historiques complets dans Redis sans aucune borne.
#
# Le plafond est à 1 Mio, et le chiffre n'est pas tiré au sort : le plafond
# MCP est de 200 Ko par réponse, donc **rien de ce qu'un agent peut recevoir
# n'est jamais refusé au cache** ; le tableau de bord écrit des entrées de
# 12 Kio, soit 85 fois moins ; et 1 Mio couvre ~10 400 observations, c'est-à-
# dire quarante ans de série quotidienne.
#
# CE QUE LE PLAFOND NE FAIT PAS, et il faut le dire : il borne le VOLUME d'une
# entrée, pas leur NOMBRE. La cardinalité reste infinie par construction et ne
# se borne que par la politique d'éviction de Redis — réglage d'infrastructure,
# pas de code.
MAX_CACHED_PAYLOAD_BYTES = 1_048_576
# D252 — LA RÉSERVE DE CONNEXIONS POSTGRES, réglée explicitement.
#
# Mesuré le 2026-12-26 : rien n'était réglé, donc SQLAlchemy appliquait ses
# défauts — `pool_size=5`, `max_overflow=10`, `pool_timeout=30`. **Quinze
# connexions simultanées au maximum, et la seizième attend trente secondes
# avant d'échouer.**
#
# Pris isolément ce n'est pas un défaut : le poste est mono-utilisateur. Il le
# devient parce qu'un second constat s'y compose — **treize routes tiennent
# leur connexion pendant un appel réseau** (mesure C2), dont
# `/dca/projection`, qui la tient en plus pendant **913 ms de calcul** en
# thread. Et la réserve est partagée par les crons Railway, le serveur MCP et
# le front, qui ne s'attendent pas les uns les autres.
#
# Les deux valeurs ne sont pas tirées au sort :
#
# - **`pool_timeout` à 10 s et non 30.** Le front abandonne à 20 s. Attendre
#   trente secondes une connexion pour une requête que personne n'écoute plus
#   occupe un worker pour rien ; dix secondes laissent la place à l'appel
#   réseau qui suit dans le même budget.
# - **`max_overflow` à 20 et non 10.** C'est le levier qui coûte le moins :
#   une connexion de débordement n'est ouverte que sous charge et refermée
#   ensuite. Vingt-cinq simultanées couvrent les treize routes mesurées plus
#   les crons, sans toucher à `pool_size`, qui dimensionne les connexions
#   GARDÉES ouvertes — et Railway facture au service, pas à la connexion
#   oisive, mais Postgres les compte dans `max_connections`.
#
# Ce que ce réglage NE fait PAS : il ne raccourcit aucune tenue de connexion.
# Il déplace le point de saturation de 15 à 25 ; les treize routes tiennent
# toujours. Seule `/dca/projection` est corrigée ici, les douze autres sont
# inscrites (D290).
DB_POOL_SIZE: int = 5
DB_MAX_OVERFLOW: int = 20
DB_POOL_TIMEOUT: float = 10.0

CACHE_TTL: dict[str, int] = {
    # D252 (F37) — les menus déroulants du screener. 6 h.
    #
    # `/screener/options` fait six balayages DISTINCT sur `universe`
    # (112 611 lignes) plus neuf agrégats, mesurés à ~0,7 s dans le
    # commentaire de la route. Et il n'avait aucun cache.
    #
    # **Le TTL se cale sur la fréquence de CHANGEMENT, et elle est nulle entre
    # deux refresh.** Ces valeurs ne bougent QUE quand `refresh_universe` ou
    # `refresh_bulk_facts` tournent — manuellement, à cadence trimestrielle.
    # Six heures seraient donc très en deçà de ce qu'on pourrait se permettre ;
    # ce n'est pas le TTL qui protège la fraîcheur ici, c'est la DATE DE
    # SNAPSHOT dans la clé, qui invalide par construction. Le TTL ne sert
    # qu'à ne pas garder indéfiniment une entrée devenue inatteignable.
    "screener_options": 6 * 3600,
    # Prix de marché. 60 s, et c'est le TTL que doit prendre TOUT prix servi,
    # d'où qu'il vienne. `yfinance.get_quote_snapshot` s'y range : il relit le
    # même `.info` que `get_info`, mais sous sa propre clé — le blob mêle un
    # profil hebdomadaire et un instantané de marché, et un TTL partagé fige le
    # second sur la cadence du premier.
    "quote": 60,
    "ohlcv_daily": 86400,
    # Série quotidienne yfinance dont la DERNIÈRE ligne n'est pas une séance
    # close à l'horloge de la clé : clôture en `NaN`, ou séance du jour encore
    # ouverte (D54-1, `docs/phase0/courbe-derniere-seance.md` §6). Mesuré le
    # 2026-12-01 pendant XETRA : Yahoo sert la séance en cours en VALEUR
    # PARTIELLE, jamais en `NaN`. Gardée 24 h, la série lue juste après la
    # rotation sans la clôture européenne du 26/11 a arrêté la courbe au 25 ;
    # 600 s borne l'âge d'une bougie ouverte ou d'un trou de Yahoo à dix
    # minutes. Une série close garde `ohlcv_daily` : aucun fetch de plus.
    "ohlcv_daily_open": 600,
    # Chemin FMP de `/ohlcv?timeframe=1hour|4hour` (`fmp.get_historical_chart`).
    # Sa clé ne porte NI date NI heure (`fmp:INTRADAY_1HOUR:MPWR`), donc ces
    # 300 s sont tout ce qui borne le figeage d'une barre : jusqu'à 8,3 % de la
    # durée d'un seau horaire, et à la frontière d'une heure l'entrée survit
    # dans le seau suivant, où c'est l'AVANT-DERNIÈRE barre qui est servie
    # comme dernière. Exposition réelle dans le code, DORMANTE en production
    # (FMP est muet sur les deux granularités intraday, vérifié le 2026-10-17).
    # Inchangé par le lot horaire : la jambe yfinance a ses deux clés à elle,
    # juste en dessous.
    "ohlcv_intraday": 300,
    # Bougies INTRADAY yfinance (`/ohlcv?timeframe=1hour|4hour`), **3 600 s =
    # LA PÉRIODE DE ROTATION DE LA CLÉ**. Mesures :
    # `docs/phase0/ohlcv-intraday-hourly.md` §M5.
    #
    # **UNE SEULE CLÉ POUR LES DEUX INTERVALLES, et la raison n'est pas une
    # simplification.** La première écriture de ce lot en posait deux —
    # 3 600 s pour `1h`, 14 400 s pour `4h`, « la durée du seau » — et le second
    # était un RÉGLAGE MORT : `history_namespace` porte `_bucket_<AAAA-MM-JJTHH>`,
    # donc la clé tourne toutes les HEURES pour les deux intervalles, et une
    # entrée `4h` devient inatteignable au bout de 60 minutes au plus. Un TTL de
    # 14 400 s n'était donc jamais atteint : un nombre qui se lit comme une
    # garantie et qui ne fait rien, exactement la classe de défaut que ce dépôt
    # démonte ailleurs (la phrase en dur devenue fausse, la politique que
    # personne ne parcourt).
    #
    # **Pourquoi le seau de `4h` ne peut PAS être sa propre clé** : il est ancré
    # sur l'OUVERTURE DE SÉANCE (09:30 et 13:30 à New York, mesuré), pas sur une
    # grille UTC de quatre heures — une grille UTC tournerait au MILIEU d'un
    # seau — et l'heure d'ouverture d'une place n'est connue que par
    # `exchangeTimezoneName`, donc par un appel réseau AVANT de regarder le
    # cache. L'HEURE est la granularité la plus FINE que la clé puisse porter
    # sans ce raccourci, et c'est elle qui plafonne le réglage.
    #
    # Conséquence assumée et chiffrée : une série `4h` est re-téléchargée
    # jusqu'à **quatre fois plus souvent que son seau ne l'exige** — au pire
    # 7 fetchs par séance au lieu de 2 sur une place américaine. C'est le prix
    # de ne pas appeler le réseau avant le cache.
    #
    # **Et la distinction à garder, qui est #163 transposé d'une granularité :
    # ce n'est plus le TTL qui protège la justesse, c'est la CLÉ.** Le TTL ne
    # borne que la durée de vie d'une entrée déjà devenue inatteignable. Un TTL
    # plus LONG ne redeviendrait donc pas faux, il deviendrait inutile — et un
    # TTL plus COURT ne suffisait pas : mesuré, 300 s avec la clé à la SÉANCE
    # laisse toujours **6 barres périmées** pour **288 fetchs/jour**, la clé
    # restant plus GROSSIÈRE que le défaut. C'est pourquoi un seul suffit.
    #
    # Ce que la clé à la séance coûtait, chiffré sur la séance MPWR du
    # 2026-10-16 : 1 seule rotation de clé en 36 h (à 16:00 New York), jusqu'à
    # 6 barres manquantes, et une dernière barre servie qui diverge de +1,17 %
    # à +2,26 % de la vraie — borne INFÉRIEURE, le mouvement intra-barre
    # n'étant pas mesurable un samedi.
    "ohlcv_intraday_bucket": 3600,
    "fundamentals": 604800,
    # Splits. 6 h, et PAS les 7 jours de `fundamentals` sous lesquels ils
    # vivaient — même raisonnement que `governance` et `short_interest` : le TTL
    # se cale sur la fréquence de CHANGEMENT, et le prix de l'écart se paie
    # exactement au pire moment. Un split est un événement rare, mais le jour
    # où il tombe, yfinance rétro-ajuste toute la série d'un coup : un plan de
    # splits périmé laisse la position valorisée à `1/ratio` — ÷4 sur le cas
    # mesuré — jusqu'à expiration. 7 jours, c'était une semaine de faux, et 24 h
    # encore un jour (D140). Une division entre au plan à minuit à la place, 7 h 56
    # au moins avant de valoir : lu toutes les 6 h, le plan la connaît toujours à
    # temps (`docs/phase0/division-echelle.md`). Lecture : 0,07 s en médiane.
    "splits": 21600,
    "filings": 86400,
    # Index `submissions` relu pour les NOUVEAUX dépôts de la watchlist (R22-1).
    # La SEC le publie à jour en moins d'une seconde ; 15 min coûtent au pire
    # 0,7 Mo et une requête par titre par quart d'heure d'ouverture du panneau
    # (`docs/phase0/depots-watchlist.md` §5). Clé distincte de `filings`.
    "filings_fresh": 900,
    # Profil : identité, devise, place, fuseau. Stable d'une semaine à l'autre,
    # d'où 7 jours. Ce TTL ne couvre QUE ces champs-là : `/portfolio/summary` a
    # lu son prix sous cette clé et servi les clôtures du 14/08 jusqu'au 20/08
    # (AIXA 41,27 contre 37,30, +10,6 % sur la ligne ; les 4 lignes gelées le
    # même jour). Un prix ne se cache pas sous `profile`.
    "profile": 604800,
    "news": 3600,
    "cik_mapping": 86400,
    # Places déclarées à la SEC (`company_tickers_exchange.json`, R30-1b) :
    # même table que `cik_mapping`, autre forme, même rythme.
    "sec_ticker_exchange": 86400,
    # Positions des fonds islamiques US réduites aux ISIN détenus (R14-1). Le
    # N-PORT ne change qu'au trimestre : sept rapports au 2026-08-31, déposés
    # du 21 au 26/10 (`docs/phase0/fonds-islamiques.md` §4) ; un jour suffit.
    "islamic_funds": 86400,
    # Catalogue des 331 signaux de la litterature academique (P18). Le jeu est
    # republie une fois l'an (`Release Notes 2026.10`) : sept jours, et la date
    # que l'hote declare est SERVIE pour que l'age reste visible.
    "research_signals": 604800,
    # Positions vendeuses agrégées hors US (FCA, Finanstilsynet). Le TTL se cale
    # sur la fréquence de CHANGEMENT, pas de publication : le registre danois a
    # bougé QUATRE fois dans la journée du 2026-12-11 (09:16, 10:24, 12:48,
    # 18:31). Un TTL quotidien servirait la position de la veille.
    "short_positions_intl": 3600,
    # Frais et rendements des fonds halal US réduits par classe (R52-1). Le
    # N-CSR ne change qu'à l'exercice (rapports à 177 et 359 jours le
    # 2026-11-24, `docs/phase0/etf-halal-frais.md` §4) ; un jour suffit.
    "halal_etf_costs": 86400,
    "analyst_grades": 43200,
    # Familles analystes servies par yfinance (chantier analysts-yfinance,
    # 2026-09-16). Aucune sous `fundamentals` : ses 7 jours sont précisément ce
    # que la Phase 0 des estimations a montré trop long pour ce genre de donnée
    # (§8.6). Le TTL se cale sur la fréquence de CHANGEMENT :
    #
    # - `analyst_estimates` / `growth_estimates` : 12 h. `eps_trend` montre un
    #   consensus qui bouge d'un jour à l'autre (EOG `0y` : 16,57 -> 16,93 en
    #   7 jours) ; au-delà d'une demi-journée, la révision du jour est invisible.
    # - `price_target` : 12 h. Un objectif bouge à chaque note de courtier —
    #   EOG en a reçu 8 entre le 6 août et le 14 septembre 2026. Il vivait
    #   sous `fundamentals`, 7 jours.
    # - `analyst_actions` : 6 h. Une note est un ÉVÉNEMENT daté, publié en
    #   séance (UBS sur EOG le 2026-09-14 à 14:27 UTC) ; un historique qui
    #   manque la note du matin est faux sur sa première ligne, la plus lue.
    "analyst_estimates": 43200,
    "growth_estimates": 43200,
    "price_target": 43200,
    "analyst_actions": 21600,
    "smart_money": 21600,
    "holders": 604800,
    # 13D/13G et Form 144 : dépôts événementiels. 24 h aligne le TTL sur
    # `filings`, qui sert le même `submissions`.
    "ownership": 86400,
    # Alertes de dépôt (NT, /A, 8-K 4.02/4.01/5.02/1.05/2.01/1.01). 6 h, et
    # PAS les 24 h de `filings` sous lequel vit l'index qui les produit —
    # c'est la règle de `/quality` : DEUX CACHES QUI SE SUPERPOSENT MULTIPLIENT
    # LEURS RETARDS. `submissions` est déjà caché 24 h ; 24 h de plus feraient
    # 48 h au pire, soit un NT 10-K déposé lundi matin invisible jusqu'à
    # mercredi matin, sur la famille dont tout l'intérêt est la fraîcheur — un
    # dépôt peut tomber n'importe quel jour ouvré, et la SEC le publie dans
    # l'heure. 6 h plafonnent le retard ajouté à un quart de journée.
    #
    # 6 h et pas zéro cache : le payload parsé est consulté AVANT le brut (la
    # leçon de PR #25), et sans lui chaque appel redéscendrait les 4,5 Mo de
    # `submissions` de JPM depuis Redis pour 24,5 ms de `json.loads` et 14,8 ms
    # de parcours. 6 h bornent cela à quatre fois par jour et par ticker.
    "filing_alerts": 21600,
    # Proxy annuel (DEF 14A). 7 jours, PAS 90 : le TTL se cale sur la
    # fréquence de CHANGEMENT, pas sur celle de publication. Le document est
    # annuel mais sa transition est saisonnière — les proxies paraissent de
    # janvier à mai. 90 jours serviraient le proxy de l'an dernier pendant
    # deux mois précisément dans la fenêtre où il est remplacé.
    "governance": 604800,
    # Un document de résultats (communiqué ou MD&A, 13-2b), par accession.
    # 30 jours : un dépôt EDGAR publié ne change plus — un correctif est un
    # AUTRE dépôt (`/A`), donc une autre clé. Le TTL ne borne que la place
    # en cache (jusqu'à 200 Ko par document).
    "earnings_document": 2592000,
    # Faits `dei` de l'auditeur d'un rapport annuel (R12-1), par accession.
    # 30 jours, même raison : un rapport publié ne change plus, un nouvel
    # exercice est une autre accession, choisie sur l'index de 24 h.
    "auditor_facts": 2592000,
    # Composition d'un fonds (`funds_data`). 24 h, et le TTL se cale comme
    # partout sur la fréquence de CHANGEMENT : BlackRock publie le portefeuille
    # d'ISDW mensuellement, et le ratio de frais change au mieux une fois l'an.
    # 24 h sont donc largement plus courtes que la donnée, ce qui est le bon
    # sens de l'erreur — et PAS les 7 jours de `fundamentals`, qui feraient
    # qu'un rééquilibrage mensuel resterait invisible un quart du mois.
    "fund_composition": 86400,
    # Séries macro. Le TTL se cale sur la fréquence de CHANGEMENT MESURÉE de
    # chaque série (fiche FRED, `docs/phase0/macro-extended.md`) :
    # - `macro` (6 h) : séries quotidiennes, et tout ce qui était déjà sous
    #   cette clé (tableaux de bord historiques, `/series`) ;
    # - `macro_weekly` (12 h) : H.4.1 (jeudi 16:30 ET), inscriptions au chômage
    #   (jeudi), NFCI et STLFSI (hebdomadaires) ;
    # - `macro_monthly` (24 h) : mensuelles et trimestrielles. Une publication
    #   mensuelle vue avec un jour de retard au pire.
    # - `macro_calendar` (12 h) : dates de publication. Une date change
    #   rarement ; 12 h suffisent à voir un report annoncé dans la journée.
    "macro": 21600,
    "macro_weekly": 43200,
    "macro_monthly": 86400,
    "macro_calendar": 43200,
    # Recherche libre de séries FRED (R27-1) : 5 min. Médiane mesurée 0,403 s
    # par appel (C7, R27-0), donc rien à protéger longtemps ; court pour qu'une
    # série neuve chez FRED se trouve dans la séance.
    "macro_search": 300,
    # Positionnement CFTC : publié le vendredi 15:30 ET (données du mardi).
    # 6 h et pas 7 jours : même raisonnement que `short_interest`, un TTL
    # hebdomadaire écrit le jeudi servirait la semaine périmée jusqu'au jeudi
    # suivant. Coût : 2 requêtes toutes les 6 h au plus.
    "cftc_cot": 21600,
    # Primary dealers (NY Fed) : le mercredi est publié le jeudi suivant
    # (R55-0 §5.4). 6 h pour la raison de `cftc_cot` ; 19 appels de moins de
    # 0,1 s toutes les 6 h au plus.
    "nyfed_pd": 21600,
    # SOMA (R59-0) : résumé et détail Trésor publiés le jeudi pour le mercredi ;
    # deux appels de moins de 0,06 s toutes les 6 h au plus.
    "nyfed_soma": 21600,
    # Fiscal Data (P25) : lu par le job quotidien seulement, jamais à la
    # requête. 6 h évitent de repayer une relance manuelle le même matin.
    "treasury_fiscal": 21600,
    # PortWatch : lots hebdomadaires (dernière édition déclarée des deux
    # services le 2026-11-17, R60-0 §3 C4). 6 h pour la raison de `cftc_cot`.
    "portwatch": 21600,
    # Documents du FOMC (R63-0). La page du calendrier change à chaque
    # communiqué et chaque minutes : 3 h. Le flux est le témoin de fraîcheur
    # d'un jour de décision (communiqué à 14 h, heure de New York) : 15 min,
    # un appel de 0,03 s. Un document publié ne change plus : 24 h.
    "fomc_calendar": 10800,
    "fomc_feed": 900,
    "fomc_document": 86400,
    # Rapports hebdomadaires EIA. Le TTL se cale sur la fréquence de
    # CHANGEMENT, qui est ici celle de publication : le WPSR paraît le
    # mercredi 10:30 ET, le WNGSR le jeudi 10:30 ET, et entre deux
    # publications le chiffre ne bouge pas (l'EIA révise dans le rapport
    # suivant, pas dans celui-ci).
    #
    # 6 h et PAS 7 jours, pour la raison de `short_interest` et de
    # `cftc_cot` : un TTL hebdomadaire écrit le mardi servirait la semaine
    # périmée pendant tout le mercredi de publication, c'est-à-dire
    # précisément le jour où elle vient de changer. À 6 h, le retard maximal
    # au-delà d'une publication est de 6 h, pour 3 requêtes de 0,35 s.
    "eia_petroleum": 21600,
    "eia_gas_storage": 21600,
    # Historique 5 ans de l'API v2 (moyenne saisonnière pétrole). Même
    # cadence : la fenêtre ne bouge qu'à l'arrivée d'un rapport. Clé propre et
    # non celle du rapport : une nouvelle famille de données a sa clé dans
    # cette table, et deux payloads de formes différentes ne partagent pas un
    # TTL par commodité.
    "eia_seasonal": 21600,
    # Cboe (R23-1, D53). Clôtures et règlement écrits une à deux fois par jour :
    # 30 min bornent le retard sans relire 1,5 Mo à chaque page.
    "cboe_closes": 1800,
    "cboe_settlement": 1800,
    # GDPNow (R24-1b). L'Atlanta Fed publie 6 à 8 estimations par mois, le
    # jour même des statistiques qui les nourrissent (Phase 0 §5.4 : 6
    # estimations du 29/10 au 09/11) : la valeur FRED à 1 h. Le classeur (11 Mo,
    # ~3,6 s à froid) à 6 h et non aux 24 h de la file : à 24 h, son évolution
    # manquerait la dernière estimation jusqu'au lendemain de chaque mise à
    # jour, et `workbook_estimate_date` sortirait `null` ce jour-là ; quatre
    # lectures par jour au plus.
    "gdpnow_fred": 3600,
    "gdpnow_workbook": 21600,
    # Pink Sheet de la Banque mondiale : publié une fois par mois (« Updated on
    # December 02, 2026 » lu dans le classeur), donc 24 h. Le TTL se cale sur la
    # fréquence de CHANGEMENT et non de publication, et ici les deux coïncident
    # presque — mais pas tout à fait : la source RÉVISE le passé (152 cellules
    # modifiées entre deux millésimes, dont 142 vidées), et une révision peut
    # tomber n'importe quel jour. Un TTL mensuel servirait la version d'avant la
    # révision pendant des semaines. 24 h coûte une lecture par jour : deux
    # requêtes et 0,3 s de parse.
    "worldbank_pink_sheet": 86400,
    # GPR : quotidien mis à jour le lundi, mensuel en début de mois ; 6 h pour
    # ne pas servir la semaine d'avant toute la journée de la mise à jour.
    "gpr": 21600,
    # Industries de French : fichiers refaits une fois par mois.
    "french_industries": 86400,
    # R91 : un dépôt ESEF indexé ne bouge plus, et le délai médian entre la
    # clôture et l'indexation est de 119 à 137 jours (R80). 24 h est déjà
    # généreux pour une donnée dont la fraîcheur se compte en mois.
    "esef_filings": 86400,
    "markets": 300,
    # D149 : instantané dont un contrat à terme manque par une lecture ratée.
    "markets_partial": 60,
    "ipo_calendar": 3600,
    # Splits à venir (Yahoo, R57-1) : comme les IPO ; trois appels pour un mois.
    "yahoo_splits": 3600,
    "earnings_calendar": 3600,
    # Dates de publication de `/earnings-surprises` (FMP `/stable/earnings`,
    # yfinance `earnings_dates`). 24 h, PAS les 7 jours de `fundamentals` sous
    # lesquels elles vivaient — même raisonnement que `governance` et
    # `short_interest` : le TTL se cale sur la fréquence de CHANGEMENT.
    #
    # Une date de publication change rarement, mais elle se CONFIRME : un
    # émetteur l'annonce 14 à 30 jours avant (mesuré sur ARDX, KEX, MPWR, TMDX,
    # `docs/phase0/watchlist-calendrier-arbitrage-sources.md` §1). Le panneau
    # calendrier de la watchlist lit ce passage dans l'ACCORD de cette route
    # avec `/earnings-calendar`, cachée 1 h. Sous 7 jours, une annonce restait
    # invisible jusqu'à la moitié de son propre préavis.
    #
    # Coût : un appel par titre consulté et par jour. Aux États-Unis FMP est
    # essayé d'abord, sur un budget partagé de 250 appels/jour — 8 titres
    # suivis en consomment 8.
    "earnings_dates": 86400,
    # `Ticker.calendar` : dates ex-dividende, de paiement, et de résultats.
    # 24 h, et SURTOUT PAS les 7 jours de `fundamentals`. Même raisonnement que
    # `earnings_dates` et `splits` : le TTL se cale sur la fréquence de
    # CHANGEMENT, et ici le prix de l'écart se paie au pire moment.
    #
    # Une déclaration de dividende est un ÉVÉNEMENT : le conseil annonce, et la
    # date de détachement tombe deux à six semaines plus tard. Sous 7 jours de
    # cache, un dividende déclaré lundi restait invisible jusqu'au lundi
    # suivant sur l'écran « dividendes à venir » — soit jusqu'à un sixième du
    # préavis, sur la famille dont tout l'intérêt est l'anticipation. Et ce
    # champ est celui qui BASCULE : un détachement passe d'« à venir » à
    # « passé » du jour au lendemain, et la bascule doit être visible le jour
    # où elle a lieu, pas une semaine après.
    #
    # Pas de superposition de caches : `/portfolio/dividends/calendar` ne pose
    # aucune clé à lui, il relit celle-ci. Deux caches qui se superposent
    # MULTIPLIENT leurs retards (la règle de `/quality`), et un panneau qui
    # cacherait 24 h par-dessus 24 h ferait vivre une date périmée deux jours.
    #
    # Coût : un appel par symbole de COTATION et par jour — 5 pour les 6 lignes
    # du portefeuille, AIXA et AIXA.DE partageant leur cotation.
    "calendar_dates": 86400,
    # Short interest FINRA : 24 h, PAS « bimensuel ». Même raisonnement que
    # `governance` — le TTL se cale sur la fréquence de CHANGEMENT, pas sur
    # celle de publication. La donnée change 24 fois par an à dates connues
    # d'avance ; un TTL de 14 jours servirait la position périmée pendant les
    # 13 jours suivant une écriture faite la veille d'une publication, soit
    # précisément la fenêtre où elle vient de changer.
    #
    # Coût du choix : une requête de 0,9 s par ticker consulté et par jour.
    # Bénéfice : le retard maximal au-delà d'une publication est d'un jour.
    "short_interest": 86400,
    # Volumes hors bourse FINRA (R41-1) : 24 h et pas « jusqu'au lundi », parce
    # que FINRA RÉVISE — 29 lignes totales sur 700 (4,1 %) mises à jour après
    # leur publication (R41-0, C6). `updated_on` est servi.
    "off_exchange": 86400,
    # Volume short QUOTIDIEN Reg SHO (chantier Parallèle, P7) : **3 h, et pas
    # les 24 h de ses deux voisines FINRA**, parce que c'est la seule des trois
    # qui change tous les jours. Mesuré : le fichier de la séance est publié le
    # jour MÊME à 22:18 UTC (22:17:52, 22:18:04, 22:18:16 sur trois séances
    # consécutives), soit ~17 h 18 à New York. Un TTL de 24 h écrit à 20:00
    # servirait la veille pendant les vingt heures qui suivent la publication —
    # exactement le défaut que `governance` et `short_interest` documentent, sur
    # une donnée vingt-quatre fois plus rapide.
    #
    # 3 h borne le retard à 3 h. Coût : au pire 8 requêtes de 0,5 s par titre
    # consulté et par jour, contre les 1 200 requêtes/minute que FINRA autorise.
    # La fenêtre demandée entre dans la clé, et sa borne basse est relative à
    # aujourd'hui : la clé change donc de toute façon à chaque jour civil.
    "reg_sho_daily": 10800,
    # Taux de référence ECB : une publication par jour ouvré TARGET, jamais
    # révisée une fois publiée. 24 h.
    "fx_reference": 86400,
    # Risque portefeuille : le TTL n'est PAS le mécanisme d'invalidation. La
    # clé porte `as_of` (dernière séance close) et le hash des positions —
    # une nouvelle séance ou un mouvement de portefeuille produit une clé
    # neuve. Le TTL ne fait que récupérer la mémoire des clés mortes, d'où
    # 7 jours : long à dessein, aucune fenêtre de péremption silencieuse.
    "risk": 604800,
    # D90 : le même payload quand une ligne s'arrête avant la séance de sa clé
    # alors que sa place a coté (`risk.session_check_block`). Mesuré le
    # 2026-12-05 : Yahoo servait la séance du 04/12 sans clôture sur cinq
    # lignes, plus de cinq heures après la cloche, et le payload rangé sous la
    # clé du 04 l'aurait gardé jusqu'à 24 h. 600 s, la valeur d'une série
    # ouverte (`ohlcv_daily_open`) : le payload ne vit pas plus que la série
    # qu'il lit.
    "risk_open": 600,
    # D252 (F25) — la projection de versements. Mesuré : **913 ms de calcul
    # pur** (médiane sur cinq tirages, 100 000 chemins, horizon maximal de 120
    # mois), et le calcul est **DÉTERMINISTE** : deux appels de mêmes entrées
    # rendent le même payload au bit près, une graine différente en rend un
    # autre, et la graine est servie. C'est ce qui autorise à le cacher sans
    # changer ce qui est rendu.
    #
    # 900 s et non sept jours : la clé est CONTENT-ADRESSÉE (empreinte des
    # rendements servis plus les trois paramètres saisis), donc aucune entrée
    # ne peut être périmée — toute entrée correspond exactement à ses entrées.
    # Le TTL ne protège donc pas de l'obsolescence, il borne l'ACCUMULATION :
    # le taux et le versement sont des flottants libres, donc la cardinalité
    # est ouverte (même famille que D287), et un quart d'heure couvre une
    # session de réglage au curseur sans laisser un historique de curseurs
    # s'empiler une semaine.
    "dca_projection": 900,
    # 20-2 — le contrôle des clôtures du portefeuille par TwelveData. La clé
    # porte `as_of` et les lignes ouvertes ; six heures parce qu'un refus de
    # symbole (HTTP 404) n'est pas mis en cache par le client et coûterait un
    # crédit sur 800 à chaque appel. Une réponse où une source s'est tue n'est
    # jamais mise en cache.
    "portfolio_close_check": 21600,
    # Stress tests historiques (`/portfolio/stress/historical`). Même mécanique
    # d'invalidation que `risk` — la clé porte `as_of` et l'empreinte des
    # positions — donc le même 7 jours, et une clé PROPRE : une nouvelle
    # famille de données a sa clé dans cette table (doctrine Cache). La
    # partager avec `risk` ferait vivre deux payloads de formes différentes
    # sous un même budget, et bumper l'un prétendrait que l'autre a changé.
    #
    # Ce que le TTL récupère ici est particulièrement cher à reconstruire :
    # une série `period="max"` par ligne (9 137 séances sur RIO) plus la série
    # de référence (24 811 séances), et trois appels ECB bornés.
    "portfolio_stress": 604800,
    # Scores de qualité (`/ticker/{s}/quality`). 24 h et PAS les 7 jours de
    # `fundamentals` qu'il lit : les deux caches se superposent, et un TTL de
    # 7 jours sur un payload bâti depuis un autre payload de 7 jours ferait
    # vivre un 10-K périmé jusqu'à 14 jours. Recalculer coûte une lecture de
    # cache et un parcours pur, plus les prix yfinance (cachés 24 h).
    "quality": 86400,
    # Les trois réponses d'un jour qui croisent un cours (`quality`,
    # `relative_valuation`, `relative_valuation_peers`), quand une entrée a
    # MANQUÉ : panne, ou historique amputé par une division (D136). Gardées
    # 24 h, elles restaient vides la source revenue. 600 s, la durée d'une série
    # ouverte (`ohlcv_daily_open`) : ne rien écrire ferait repayer à chaque route
    # d'une même page un recalcul mesuré jusqu'à 5,8 s pour dix pairs.
    # Renommée de `price_unavailable` par D138 : elle sert aussi les comptes d'un
    # pair et le code SIC de `/quality` quand la SEC n'a pas répondu.
    "input_unavailable": 600,
    # Mesures de risque et de performance d'un titre
    # (`/ticker/{symbol}/risk-metrics`). Même raisonnement que `risk` : la clé
    # porte la dernière séance close et l'indice de référence, le TTL ne fait
    # que récupérer la mémoire. Clé propre et non celle de `risk` : une
    # nouvelle famille de données a sa clé dans cette table (doctrine Cache).
    "risk_metrics": 604800,
    # --- CACHE NÉGATIF FMP -------------------------------------------------
    #
    # TROIS clés et non une, parce qu'un refus, une absence et un vide ne sont
    # PAS la même chose — et parce qu'une panne n'entre dans aucune des trois.
    # Cf. `FMPService._NEGATIVE_KINDS` pour la table complète.
    #
    # Le chiffre qui les justifie, mesuré le 2026-09-18 en production sur sept
    # symboles JAMAIS consultés par l'application (PG, ADBE, JNJ, XOM, CVX,
    # WMT, LLY), donc à cache froid par construction : FMP a servi **2 appels
    # sur 56** (`analyst-estimates` sur ADBE et XOM). Les 54 autres ont
    # consommé le budget de 250 appels/jour pour rien, et le reconsomment à
    # CHAQUE requête puisque `_get` n'écrit dans le cache qu'après tous ses
    # garde-fous. Un seul balayage de sept titres brûle 22 % du budget
    # quotidien sans servir une ligne.
    #
    # `fmp_refusal` — 6 h. Un refus de plan (402, 403, « Legacy Endpoint »,
    # `Error Message`) est une propriété de l'ABONNEMENT, pas du marché : il ne
    # change qu'au changement de plan. 6 h borne la perte à 4 appels par couple
    # (endpoint, symbole) et par jour au lieu d'un par requête, et laisse une
    # souscription élargie devenir visible LE JOUR MÊME. 7 jours auraient été
    # défendables sur la fréquence de changement, et inacceptables sur le
    # risque : un cache négatif trop long transforme une panne de plan
    # passagère en source morte dont plus rien ne dit qu'elle pourrait revenir.
    "fmp_refusal": 21600,
    # `fmp_not_found` — 6 h. FMP ne connaît pas ce symbole. Ce n'est ni un
    # refus (le plan n'y est pour rien) ni un vide (la ressource n'existe pas).
    # Même durée que le refus mais clé DISTINCTE : les deux se retunent
    # séparément, et surtout ils ne se relisent jamais l'un pour l'autre.
    "fmp_not_found": 21600,
    # `fmp_empty` — 1 h, et c'est le plus court des trois DÉLIBÉRÉMENT. Un
    # corps vide sur un symbole valide est une absence de DONNÉE, pas un refus :
    # elle peut se remplir le jour même (un split annoncé, un dividende
    # déclaré). C'est exactement l'ambiguïté que `AUDIT_DATA.md` §4.2 nomme
    # (« pas de split » indiscernable d'« appel échoué ») : on ne la résout pas
    # ici, on refuse juste de la figer six heures.
    "fmp_empty": 3600,
    # Coût du capital et DCF (`/ticker/{s}/cost-of-capital`, `/ticker/{s}/dcf`).
    # 15 minutes, le TTL le plus court de cette table après `quote` — et c'est
    # le PAYLOAD qui l'impose, pas la source : il dépend du COURS, donc il
    # vieillit à la vitesse du marché, pas à celle des comptes.
    #
    # La date de séance est dans la clé, mais elle ne suffit pas : elle ne
    # bouge pas de la journée, et une valorisation calculée à l'ouverture
    # serait resservie à la clôture sur le cours de l'ouverture — une valeur
    # par action et une marge de sécurité fausses de l'amplitude de la séance,
    # sans rien pour le dire. Les deux jouent ensemble : la clé empêche de
    # traverser la nuit, le TTL empêche de traverser la séance.
    #
    # 15 minutes et pas 60 secondes comme `quote` : ce payload agrège quatre
    # sources (XBRL 7 j, bêta à la séance, cours 60 s, taux 6 h) et sa lecture
    # est une lecture d'analyse, pas un ticker de prix. À 60 s le cache ne
    # servirait à rien ; à 15 min il absorbe les rechargements de page.
    "valuation": 900,
    # Rendement pour l'actionnaire et bandes de multiples
    # (`/ticker/{s}/shareholder-returns`, `/valuation-bands`). 24 h, et la
    # raison est celle de `quality` — deux caches qui se superposent
    # MULTIPLIENT leurs retards, et celui-ci se pose sur les 7 jours de
    # `fundamentals`. Elle est même plus forte ici : le payload porte un COURS,
    # et un « percentile courant » calculé sur une clôture d'il y a une semaine
    # répondrait à « cher la semaine dernière ». Le payload sert `price_date`
    # pour que la fraîcheur ne se devine pas.
    "relative_valuation": 86400,
    # Médiane des pairs. Même cadence que le bloc qu'elle compare : ses
    # chiffres bougent avec les cours, pas avec les dépôts. Clé propre parce
    # que le coût est propre — 15,1 s à froid pour dix pairs, mesurées.
    "relative_valuation_peers": 86400,
    # Distributions sectorielles tirées des cadres SEC `frames`. 7 jours, et
    # le TTL se cale ici sur la fréquence de CHANGEMENT comme partout : un
    # cadre annuel ne bouge que quand de nouveaux 10-K arrivent, et un quartile
    # calculé sur 200 à 700 sociétés ne se déplace pas d'une poignée de dépôts.
    # Le coût évité est concret : six cadres, ~4 Mo et ~2 s à froid. Le `n` du
    # secteur est servi dans la réponse — un cadre se remplit pendant un an
    # (CY2025 comptait 5 655 sociétés contre 6 056 pour CY2024 au 2026-09-18),
    # et un percentile sur un cadre encore creux doit se voir.
    "sector_frames": 604800,
    # --- Découverte par le haut (chantier `sectors-and-discovery`) ----------
    #
    # Secteurs et industries Yahoo (`yf.Sector`, `yf.Industry`). 24 h, et ce
    # TTL est le plus AGRESSIF de la table rapporté à ce qu'il protège : la
    # source est une API INTERNE de Yahoo, sans contrat ni quota publié, et le
    # coût d'un appel de trop n'est pas un chiffre périmé mais un blocage par
    # IP. La fréquence de changement le permet : une pondération sectorielle
    # de marché bouge de quelques centièmes de point par séance — mesuré, la
    # technologie pèse 32,75 % et le dernier des onze secteurs 1,86 %, des
    # ordres de grandeur qu'une journée ne déplace pas.
    #
    # Le contre-argument (« les poids bougent avec les cours ») est vrai et ne
    # suffit pas : ces listes servent à CHOISIR un secteur à regarder, pas à
    # valoriser une position. Un poids au centième près se lit dans
    # `/screener`, sur nos propres données.
    "yahoo_sectors": 86400,
    # Résolution de symbole. 7 jours : une société change de nom ou de place
    # de cotation quelques fois par décennie. C'est ce TTL long qui a imposé
    # de RETIRER les cinq champs de prix que `yf.Lookup` sert au passage —
    # « un prix ne se cache pas sous `profile` », et encore moins sous une
    # recherche cachée une semaine.
    "symbol_search": 604800,
    # Écrans prédéfinis Yahoo (hausses, baisses, plus actifs, plus shortés).
    # 15 minutes : c'est le seul payload de ce chantier qui porte des PRIX de
    # séance, donc son TTL se cale sur le marché et non sur la source. Plus
    # court serait inutile (ces classements ne se relisent pas à la seconde),
    # plus long servirait un classement du matin comme celui de l'instant.
    "yahoo_movers": 900,
    # « Consultés aussi par les lecteurs de Yahoo » (R37-1). Une heure : même
    # ensemble aux deux lectures sur 18 titres sur 18 (Phase 0, C6), mais la
    # stabilité n'a été mesurée que sur la durée d'une passe — l'heure de
    # lecture (`read_at`) est servie pour que l'âge se voie.
    "yahoo_also_viewed": 3600,
    # Valorisation historique du marché (multpl : CAPE, P/E, rendements).
    # 24 h, et le point de mesure le justifie seul : les séries sont
    # MENSUELLES depuis 1871. La seule chose qui bouge d'un jour à l'autre est
    # la ligne « courante », servie à part sous `current` et datée. Un TTL plus
    # court ferait re-télécharger 600 Ko de HTML pour quatre chiffres
    # identiques ; c'est un site personnel, pas une API.
    "market_valuation": 86400,
    # Fil d'actualités générales de marché (`/markets/news`, Finnhub
    # `/news?category=general`). 900 s, et la cadence du fil le fixe seule :
    # mesuré le 2026-10-04, l'écart MÉDIAN entre deux publications est de
    # 19,4 minutes (moyenne 56,1 min, trou maximal 23,1 h). Un quart d'heure
    # reste donc sous la médiane — au pire un article de retard dans le cas
    # typique — et c'est la valeur que `yahoo_movers` a déjà retenue pour la
    # même raison.
    #
    # Et PAS les 3 600 s de `news` : ce TTL-là sert les actualités d'un
    # ÉMETTEUR, consultées à la demande, où une heure de retard ne change
    # rien. Ici le panneau est la page elle-même ; une heure de cache sur un
    # fil qui publie toutes les 19,4 minutes cacherait jusqu'à trois articles,
    # dont celui du haut — le seul que l'on lise.
    #
    # Coût du choix : au plus 4 appels par heure sur un plafond mesuré de
    # 60 appels par minute, propre à cet endpoint. Le refus, lui, n'est JAMAIS
    # caché (cf. `market_news.refusal`) : un quota se vide en moins d'une
    # minute, le cacher 900 s en ferait un quart d'heure de page vide.
    "market_news": 900,
    # Screener MONDIAL (`yf.screen`, cf. `docs/global-screener.md`). 1 h, et
    # le TTL se cale sur la fréquence de CHANGEMENT comme partout ailleurs
    # dans cette table : ce payload ne porte pas un classement de séance mais
    # une PRÉSÉLECTION, qui bouge à la publication des comptes. Plus court
    # serait du gaspillage — une réponse coûte une page, un comptage de
    # périmètre et un comptage par CHAMP borné, donc jusqu'à vingt-quatre
    # allers-retours pour une seule réponse. Plus long servirait la liste de
    # la veille à quelqu'un qui vient de voir un résultat trimestriel.
    "yahoo_global_screener": 3600,
    # Bougies HEBDOMADAIRES et MENSUELLES (`/ohlcv?timeframe=1week|1month`).
    # 24 h, pas une semaine ni un mois — et la raison est exactement celle que
    # ce bloc applique partout : le TTL se cale sur la fréquence de CHANGEMENT
    # de la donnée, et la donnée qui change ici est la DERNIÈRE bougie, celle
    # du seau en cours. Mesuré le 2026-10-04 sur AAPL : la bougie `1month` du
    # `2026-10-01` ne portait que 2 séances sur 21, et elle en gagne une par
    # jour ouvré. Un TTL d'un mois servirait donc un mois d'octobre figé au 2
    # octobre pendant 29 jours, sous une forme indiscernable d'un mois plein.
    # Clé distincte d'`ohlcv_daily` bien que de même valeur : l'axe est réel
    # (le jour où l'on voudra détacher les bougies closes de la bougie en
    # cours, c'est ici que ça se règle), et une clé partagée ferait croire que
    # les deux séries ont la même nature.
    "ohlcv_periodic": 86400,
    # Cadres TTM de Yahoo (`ttm_income_stmt`, `ttm_cashflow`).
    #
    # 24 h, et PAS les 7 jours de `fundamentals` sous lesquels vivent les états
    # annuels : le TTL se cale sur la fréquence de CHANGEMENT, et un agrégat
    # glissant change à chaque publication intermédiaire, pas une fois l'an.
    # Mesuré le 2026-10-04 : 40 cotations sur 43 du panel portent un arrêté au
    # 2026-06-30 — autrement dit la colonne entière se décale d'un coup quand le
    # trimestre tombe. Sous 7 jours, la publication du jour resterait invisible
    # une semaine sur la grandeur dont la fraîcheur est la raison d'être.
    #
    # Les quatre états qui PROUVENT la fenêtre (trimestriels et annuels) gardent
    # leur propre TTL `fundamentals` : ils ne sont pas re-téléchargés ici.
    "fundamentals_ttm": 86400,
    # Chaîne d'options et volatilité implicite
    # (`/ticker/{s}/implied-volatility`). **15 minutes**, et c'est le PAYLOAD
    # qui l'impose : il est fait de PRIX. Une volatilité implicite est extraite
    # du prix auquel un contrat se négocie, et la moneyness de chaque strike
    # est rapportée au cours du sous-jacent lu dans la même réponse. Les deux
    # bougent en séance.
    #
    # Pas de date de séance dans la clé, contrairement à `risk` et à
    # `risk_metrics` — et c'est la différence de fond. Là-bas, la réponse est
    # fonction de la dernière séance CLOSE, donc une clé datée suffit à
    # invalider. Ici la réponse est fonction de l'INSTANT : une clé datée du
    # jour laisserait servir à la clôture la chaîne lue à l'ouverture, soit une
    # structure par terme et un skew faux de toute l'amplitude de la séance,
    # sans rien pour le dire. C'est exactement l'arbitrage de `valuation`.
    #
    # 15 minutes et pas les 60 s de `quote` : une réponse à froid coûte 1 + N
    # lectures sortantes, une par échéance — mesuré le 2026-10-10, 0,239 s pour
    # la première et 0,077 s en médiane pour les suivantes, soit ~1,9 s pour
    # les 21 échéances d'AAPL. À 60 s le cache ne servirait à rien ; à 15 min il
    # absorbe les rechargements de l'onglet Risque. Et pas plus : au-delà d'un
    # quart d'heure, l'IV servie n'est plus celle que le marché cote.
    #
    # La fraîcheur de la DONNÉE est un problème distinct de celle du cache, et
    # elle est portée par le payload : 43,73 % des 4 907 lignes mesurées
    # n'avaient pas traité depuis plus de 7 jours. Un TTL court ne rajeunit pas
    # un strike qui n'a pas traité — d'où `age_days` et `stale` par point.
    "option_chain": 900,
    # Banque mondiale, API Indicators v2 (R131, lot P24) : SEULE la liste des
    # entités `/v2/country` est cachée (114 Ko, 296 entités, change quelques
    # fois par an). Les indicateurs ne passent PAS par le cache : 3,5 à 4 Mo
    # bruts par appel, lus par le job hebdomadaire et écrits en base.
    "worldbank_wdi_countries": 86400,
    # OFR (R128) : lu par le job quotidien seulement ; 6 h, la source publie
    # une fois par jour ouvré.
    "ofr": 21600,
}

# --- Budget de débit TwelveData ---------------------------------------------
#
# Plan gratuit : **800 crédits/jour et 8 requêtes/minute**. Le dépôt n'avait
# aucun limiteur pour cette source alors qu'il en a un par régulateur (SEC,
# FINRA, CFTC, FRED, EIA) — c'était le seul fournisseur à quota publié sans
# budget câblé, et `get_time_series` allait le faire sortir du seul usage
# unitaire qu'il avait.
#
# Le dimensionnement suit exactement le raisonnement de `FRED_LIMITER` : avec
# un GCRA, le pire cas sur une fenêtre de 60 s vaut `rafale + débit × 60`.
# 4 + (4/60) × 60 = **8**, soit le plafond à la requête près. Un débit plus
# large aurait autorisé 12 ou 16 départs dans la même minute.
#
# Ce limiteur borne la MINUTE, pas le JOUR : les 800 crédits sont tenus par
# autre chose — TwelveData est DERNIER dans chacune de ses chaînes et son
# OHLCV quotidien est caché 24 h. Un limiteur ne remplace pas une position
# dans une chaîne.
TWELVEDATA_RATE_LIMIT_PER_SEC: float = 4.0 / 60.0
TWELVEDATA_RATE_BURST: int = 4

# --- Préchauffage de la macro étendue ---------------------------------------
#
# Mesuré (`docs/macro-extended.md`) : les 7 groupes de `/macro/us/extended` à
# froid coûtent **63 appels FRED et 28,7 s** d'attente imposée par
# `FRED_LIMITER`. Le premier visiteur après expiration paie la totalité.
#
# La tâche de fond réchauffe UN groupe à la fois. Quand tout est chaud elle ne
# coûte AUCUN appel sortant — `get_extended_group` lit le cache de chaque série
# avant d'appeler FRED — donc un balayage fréquent est gratuit et seul le
# groupe réellement expiré est repayé.
#
# `MACRO_PREWARM_FIRST_DELAY_SECONDS` : le démarrage n'attend rien, et la tâche
# non plus ne démarre rien pendant que l'application se met en ligne. 30 s.
# `MACRO_PREWARM_GROUP_SPACING_SECONDS` : 20 s entre deux groupes, soit ~2 min
# pour un balayage complet. À froid, un groupe coûte 4 à 18 appels ; espacer
# garantit qu'un balayage ne heurte jamais la rafale de 20 de `FRED_LIMITER`.
# `MACRO_PREWARM_CYCLE_SECONDS` : 900 s. Le TTL le plus court d'un groupe est
# `macro` (6 h) ; un balayage tous les quarts d'heure laisse au pire 15 min
# d'entrée expirée, et coûte 63 lectures Redis quand rien n'a expiré.
MACRO_PREWARM_ENABLED: bool = (
    os.getenv("MACRO_PREWARM_ENABLED", "1").strip().lower()
    not in ("0", "false", "no", "off")
)
MACRO_PREWARM_FIRST_DELAY_SECONDS: float = 30.0
MACRO_PREWARM_GROUP_SPACING_SECONDS: float = 20.0
MACRO_PREWARM_CYCLE_SECONDS: float = 900.0

# --- Seuils de péremption des jeux RECONSTRUITS -----------------------------
#
# Un seuil PAR JEU, jamais un seuil global : les cinq jeux ne sont pas
# rafraîchis à la même cadence — de la séance quotidienne au trimestre — et un
# seuil commun serait faux quatre fois sur cinq. Servis dans `/api/v1/health` à
# côté de l'âge mesuré, pour que le lecteur puisse juger lui-même plutôt que de
# croire une étiquette.
#
# **Un seuil doit être PLUS LONG que la cadence qui l'alimente**, et c'est la
# règle que le chantier « refresh planifiés » a ajoutée en la mesurant sur son
# premier cas. Sinon il crie entre deux exécutions parfaitement normales, et une
# alerte qui se déclenche quatre fois par an sans qu'il y ait rien à faire
# apprend à ne plus la lire. L'ordre à tenir, pour chaque jeu :
#
#     min_interval_days (planificateur) < cadence du cron < max_age_days (alerte)
#
# `tests/test_scheduled_refresh.py` le verrouille pour tous les jobs planifiés.
#
# - `universe` — instantané FinanceDatabase. La liste des sociétés cotées bouge
#   lentement ; au-delà d'un trimestre, radiations et introductions se sont
#   accumulées assez pour que `/peers` et le screener servent un univers qui
#   n'existe plus. **90 → 100 jours.** Le seuil de 90 datait d'un refresh
#   manuel sans cadence ; il est devenu faux le jour où un cron trimestriel l'a
#   alimenté, parce qu'un trimestre calendaire dure jusqu'à **92 jours**
#   (1er juillet → 1er octobre) : le jeu aurait été annoncé périmé la veille de
#   chaque exécution normale, quatre fois par an. 92 + 8 jours pour rattraper
#   une exécution manquée = **100**.
# - `thirteenf_breadth` — trimestriel par construction, et les jeux structurés
#   SEC paraissent ~65 jours après la clôture du trimestre. Le seuil doit donc
#   couvrir un trimestre PLUS ce délai de publication, sinon il crie à chaque
#   trimestre pendant deux mois. 92 + 65 = 157, arrondi à **165 jours** ;
#   au-delà, c'est un trimestre entier qui a été sauté.
# - `financial_metrics` — même cadence trimestrielle, calée sur la saison des
#   10-K, mais sans délai de publication propre (le bulk est republié tous les
#   jours). **120 jours.**
# - `analyst_estimates_capture` — job quotidien à 22:00 UTC. Un consensus bouge
#   d'un jour à l'autre (EOG `0y` : 16,57 → 16,93 en 7 jours) ; **3 jours**
#   couvrent un week-end plus une exécution manquée. C'est le seul des quatre
#   dont le cron était câblé avant ce chantier — sur un service Railway dédié,
#   hors dépôt, ce qui est précisément pourquoi il n'avait jamais été
#   « confirmé » par lecture du code.
# - `discovery_metrics_market` — cours, capitalisations et rendements du
#   dividende, l'étape `market` de `refresh_discovery_metrics`. **Le jeu le
#   plus périssable du dépôt** : il change à chaque séance. Cron du lundi au
#   vendredi 23:00 UTC, donc le plus grand intervalle normal est le pont du
#   week-end — vendredi soir à lundi soir, **3 jours**. **4 jours** laissent la
#   place à une exécution manquée rattrapée le lendemain, et pas une de plus :
#   servir un jour de bourse un cours vieux de cinq jours, c'est servir un faux
#   chiffre plausible, exactement ce que le dépôt refuse ailleurs.
# BRI (R129) : fichiers complets `data.bis.org/static/bulk/*_csv_col.zip`, trois
# téléchargements par jour au plus (< 1,2 Mo). Aucun quota publié ni mesuré :
# même prudence que `BUNDESBANK_LIMITER`, un appel par seconde.
BIS_RATE_LIMIT_PER_SEC: float = 1.0
BIS_RATE_BURST: int = 3
# NOAA, CPC (R151) : deux fichiers texte par jour (< 25 Ko chacun), seconde
# étape du job `bis`. Aucun quota publié ni mesuré : même prudence que la BRI,
# un appel par seconde ; limiteur PROPRE, exigé par la garde de R108.
NOAA_RATE_LIMIT_PER_SEC: float = 1.0
NOAA_RATE_BURST: int = 2
# FAO (R152) : la page de l'indice puis le CSV qu'elle lie, deux requêtes par
# jour (< 70 Ko chacune), troisième étape du job `bis`. Aucun quota publié :
# même prudence que la NOAA ; limiteur PROPRE, exigé par la garde de R108.
FAO_RATE_LIMIT_PER_SEC: float = 1.0
FAO_RATE_BURST: int = 2
# FAOSTAT (R154) : un `HEAD` par jour sur l'archive, et le téléchargement
# (34,5 Mo) seulement quand son `ETag` a changé ; quatrième étape de `bis`.
# Autre hôte que la FAO de R152 (CloudFront), donc limiteur PROPRE.
FAOSTAT_RATE_LIMIT_PER_SEC: float = 1.0
FAOSTAT_RATE_BURST: int = 2

FRESHNESS_MAX_AGE_DAYS: dict[str, int] = {
    # La saisie à la main (lot 26-1), sur la date de la dernière OPÉRATION.
    # Rejoué sur 187 jours (`docs/phase0/saisie-fraicheur.md` §2) : 21 est le
    # plus petit seuil sous 10 % de fausses alertes. Avec `âge > seuil`, comme
    # les autres lignes, l'alerte part au 22e jour : aucune fausse alerte sur
    # les 18 jours à jour, 23 jours de retard non vus (21 au 21e jour).
    "transactions_entry": 21,
    "universe": 100,
    "thirteenf_breadth": 165,
    "financial_metrics": 120,
    "analyst_estimates_capture": 3,
    # D236-5 : SECONDE ÉTAPE du même job quotidien, donc le même seuil que
    # sa première — un seuil plus large dirait que la surveillance peut
    # dormir plus longtemps que la capture qu'elle accompagne, ce qui est
    # faux : les deux tombent avec `cron-estimates`.
    "yahoo_line_watch": 3,
    "discovery_metrics_market": 4,
    # Part hors bourse vendue à découvert, S&P 500 (R72-2a) : SECONDE étape
    # de `discovery_market`, datée par la SÉANCE calculée. Même seuil que sa
    # première étape : un vendredi férié (dernier fichier FINRA le jeudi, lu
    # lundi soir) donne 4 jours, sans alerte ; une étape morte pendant que les
    # cours tournent se voit au cinquième.
    "offexchange_short_share": 4,
    # Achats groupés d'initiés (D57) : job hebdomadaire (`0 5 * * 0`), daté par
    # `insider_snapshot_date`, qui avance à chaque passage même quand la SEC
    # n'a rien publié. Même invariant que les autres hebdomadaires :
    # `min_interval_days` 5 < cadence 7 < `max_age_days` 10.
    "discovery_metrics_insiders": 10,
    # Lignes d'initiés de tout le marché (D299-2a) : job hebdomadaire
    # (`30 5 * * 0`), daté par `insider_form345_lines.snapshot_date`, réécrit à
    # chaque passage sur chaque jeu publié. Même invariant : 5 < 7 < 10.
    "insider_form345_lines": 10,
    # Capitalisation BVMF : job à chaque séance B3 (`30 21 * * 1-5`), donc au
    # plus 3 jours entre deux passages (vendredi → lundi). 4 laisse exactement
    # un jour de marge, comme son homologue américaine — assez pour qu'un
    # vendredi férié à São Paulo ne fasse pas crier l'alerte, pas assez pour
    # qu'un cron mort passe une semaine inaperçu. L'ordre invariant tient :
    # `min_interval_days` 1 < cadence 1 à 3 < `max_age_days` 4.
    "discovery_metrics_market_bvmf": 4,
    # CVM Brésil : job SEMESTRIEL (`0 3 1 6,12 *`), soit 182 ou 183 jours entre
    # deux passages. Le seuil doit être PLUS LONG que la cadence, sinon l'alerte
    # crie entre deux exécutions normales — deux fois par an, jusqu'à ce qu'on
    # apprenne à ne plus la lire. 200 laisse 17 jours de marge pour un run raté
    # rattrapé au tour suivant. L'ordre invariant tient :
    # `min_interval_days` 150 < cadence 183 < `max_age_days` 200.
    "cvm_financial_metrics": 200,
    # Tranche B3 d'`universe` : job MENSUEL (`0 2 1 * *`), soit 28 à 31 jours
    # entre deux passages. 45 laisse 14 jours de marge pour un run raté
    # rattrapé au tour suivant, sans qu'un cron mort passe deux mois inaperçu.
    # L'ordre invariant tient : `min_interval_days` 25 < cadence 28-31 <
    # `max_age_days` 45.
    #
    # **Un seuil PROPRE, et pas les 100 jours d'`universe`.** Les deux tranches
    # vivent dans la même table mais n'ont ni la même source, ni la même
    # cadence, ni les mêmes pannes : l'amont est 85 CSV GitHub rafraîchis
    # trimestriellement, la tranche B3 est un annuaire interrogé tous les mois.
    # Leur donner le même seuil laisserait une tranche mensuelle morte depuis
    # trois mois se lire comme fraîche.
    "universe_b3_listed": 45,
    # Livre fictif de l'équipe du fonds : job à chaque séance US
    # (`30 23 * * 1-5`), donc au plus 3 jours entre deux passages
    # (vendredi → lundi). 4 laisse un jour de marge, exactement comme les deux
    # jeux de découverte, et pas plus : la série de valorisations est la SEULE
    # donnée du lot qu'on ne peut pas reconstruire — la clôture servie
    # aujourd'hui pour hier n'est plus celle qu'on aurait lue hier. Un cron mort
    # ici ne se rattrape pas, il laisse un trou définitif dans la série qui
    # porte l'alpha. L'ordre invariant tient : `min_interval_days` 1 < cadence
    # 1 à 3 < `max_age_days` 4.
    #
    # À savoir avant de diagnostiquer une alerte : un jour férié américain ne
    # produit AUCUNE valorisation (aucune ligne n'a de clôture à cette date, et
    # le dépôt ne reporte jamais la veille). L'âge monte donc légitimement à 2
    # ou 3 jours autour d'un férié, et c'est la marge du seuil qui l'absorbe.
    "fund_valuation": 4,
    # Le SECOND avis sur ces mêmes clôtures (S10-1). Même seuil que la
    # valorisation qu'il contrôle, et c'est voulu : les deux âges doivent
    # se suivre. S'ils divergent, c'est que l'étape de contrôle est morte
    # pendant que la valorisation tourne — le cas précis qu'un contrôle
    # silencieux rend invisible.
    "fund_close_check": 4,
    # Listes d'exclusion éthique : le seuil porte sur la date de VÉRIFICATION
    # (`exclusion_source_state.last_checked_on`), pas sur l'instantané écrit.
    # La raison est mesurée : on n'écrit un instantané que si le fichier a
    # changé, et le fichier public d'AFSC n'a pas bougé depuis 16 mois — un
    # seuil sur l'instantané crierait en permanence sur une source en parfait
    # état. Ce qu'on surveille ici est donc « a-t-on regardé récemment », et
    # l'âge de chaque LISTE est servi à part par `/api/v1/exclusions/sources`.
    #
    # `/health` date le bloc par la source la MOINS récemment vérifiée (D101).
    # Ordre invariant : `min_interval_days` 5 < cadence 7 (samedi) < 10.
    "exclusions": 10,
    # Régime macro, axe stress (lot 10a-2) : job HEBDOMADAIRE (`0 5 * * 5`),
    # calé sur la livraison de `NFCI` par FRED, datée du jeudi. Le seuil porte sur le JOUR
    # DU CALCUL (`macro_regime_stress.computed_on`), pas sur la dernière
    # observation, qui a 7 jours le jour du calcul et jusqu'à 13 ensuite — même
    # décision que pour les listes d'exclusion, et même invariant :
    # `min_interval_days` 5 < cadence 7 < 10.
    "macro_regime_stress": 10,
    # États tels que présentés (R34-1a) : job HEBDOMADAIRE (`0 4 * * 0`). Le
    # seuil porte sur le jour de la VÉRIFICATION
    # (`presented_statements.checked_on`), pas sur le dépôt, qui a jusqu'à
    # douze mois quand tout va bien. Même invariant que les deux précédents :
    # `min_interval_days` 5 < cadence 7 < 10.
    "presented_statements": 10,
    # Défauts de livraison (R40-1a) : job HEBDOMADAIRE (`0 5 * * 3`). Le seuil
    # porte sur le jour de la VÉRIFICATION (`fails_to_deliver_files.checked_on`),
    # pas sur la dernière date de règlement, qui a 9 à 40 jours quand tout va
    # bien (la SEC publie deux fois par mois, sans date garantie ; 24 jours
    # mesurés à R40-0, C9). Même invariant : `min_interval_days` 5 < 7 < 10.
    "fails_to_deliver": 10,
    # Courses aux procurations (R42-1b) : job HEBDOMADAIRE (`0 5 * * 4`). Le
    # seuil porte sur le jour de la VÉRIFICATION
    # (`proxy_contest_checks.checked_on`), jamais sur un dépôt : aucun titre
    # suivi n'en a reçu en trois ans (R42-0, C4). Même invariant : 5 < 7 < 10.
    "proxy_contests": 10,
    # Communiqués 6-K (R45-1a) : job HEBDOMADAIRE (`0 5 * * 2`). Le seuil porte
    # sur le jour de la VÉRIFICATION (`foreign_report_checks.checked_on`) : un
    # titre américain ne dépose aucun 6-K. Même invariant : 5 < 7 < 10.
    "foreign_reports": 10,
    # Chiffre d'affaires par segment et par zone (R35-1a) : job HEBDOMADAIRE
    # (`0 5 * * 1`). Le seuil porte sur le jour de la VÉRIFICATION
    # (`revenue_segments.checked_on`), jamais sur le dépôt annuel, qui a
    # jusqu'à douze mois quand tout va bien. Même invariant : 5 < 7 < 10.
    "revenue_segments": 10,
    # Sections du 10-K (R47-1a) : job HEBDOMADAIRE (`0 5 * * 6`). Le seuil
    # porte sur le jour de la VÉRIFICATION (`tenk_section_checks.checked_on`) :
    # un 10-K a jusqu'à douze mois, un émetteur à 20-F n'en dépose aucun.
    # Même invariant : 5 < 7 < 10.
    "tenk_sections": 10,
    # Multiples et volatilité implicite (P26, R132) : job de SÉANCE
    # (`40 22 * * 1-5`). Le seuil porte sur le jour de CAPTURE
    # (`valuation_multiples_capture.capture_date`). Cadence 1 à 3 jours
    # (week-end) ; 5 absorbe un lundi férié. Invariant : 1 < 3 < 5.
    "valuation_multiples_capture": 5,
    # Eurostat par pays (P24, R130) : job QUOTIDIEN (`30 10 * * *`). Le seuil
    # porte sur le jour de la LECTURE (`eurostat_observations.captured_on`) ;
    # l'âge de la dernière PÉRIODE de chaque indicateur est servi à part par
    # la route, et le job sort en 1 s'il dépasse son seuil (jeu figé).
    # Invariant : `min_interval_days` 1 <= cadence 1 < 4.
    "eurostat_observations": 4,
    # Trésor américain, Fiscal Data (P25/R127) : job QUOTIDIEN (`30 10 * * *`).
    # Le seuil porte sur `treasury_fiscal_values.captured_on`, qui n'avance
    # que si une valeur NEUVE ou CHANGÉE arrive : il mesure donc la source,
    # pas seulement notre cron. La dette paraît chaque jour ouvré ; le plus
    # long trou attendu est un pont de quatre jours (5 jours mesurés au
    # 2026-12-28, Noël compris). Invariant : `min_interval_days` 0 < 1 < 7.
    "treasury_fiscal": 7,
    # BRI (R129) : job QUOTIDIEN (`20 7 * * *`). Le seuil porte sur le jour de
    # la VÉRIFICATION (`bis_series.checked_on`), jamais sur la dernière valeur :
    # le fichier avait 6 jours au 2026-12-28, le crédit ~6 mois. Invariant :
    # `min_interval_days` 1 <= cadence 1 < 3.
    "bis": 3,
    # Banque mondiale, WDI (R131, lot P24) : job HEBDOMADAIRE (`30 4 * * 3`).
    # Le seuil porte sur le jour de CAPTURE (`worldbank_indicator_values.
    # captured_on`, réécrit sur chaque ligne relue), jamais sur l'année de la
    # valeur, qui a un an quand tout va bien (année N publiée en décembre N+1).
    # Même invariant : `min_interval_days` 5 < cadence 7 < 10.
    "worldbank_wdi": 10,
    # FMI, budget et dette des États (R149-1, lot P25) : job HEBDOMADAIRE
    # (`30 4 * * 2`) pour une source SEMESTRIELLE (WEO en avril et octobre) :
    # un cron semestriel imposerait un seuil de plus de six mois, et un passage
    # manqué resterait invisible un semestre. Le seuil porte sur le jour de la
    # VÉRIFICATION (`imf_fiscal_series.checked_on`), jamais sur l'année servie.
    # Même invariant que la Banque mondiale : `min_interval_days` 5 < 7 < 10.
    "imf_fiscal": 10,
    # EIA, réserves de charbon des États (R149-5b) : SECONDE étape de
    # `worldbank_wdi`, datée par le jour de la VÉRIFICATION
    # (`eia_coal_series.checked_on`), jamais par l'année servie — l'EIA
    # reconduit la même valeur des années durant (médiane 2014 sur le panel).
    # Même seuil que sa première étape : une étape morte pendant que la
    # Banque mondiale tourne se voit dès que son âge diverge.
    "eia_coal": 10,
    # USGS, production et réserves des métaux par pays (R162) : TROISIÈME
    # étape de `worldbank_wdi`, datée par le jour de la VÉRIFICATION
    # (`usgs_mcs_editions.checked_on`), jamais par l'édition — annuelle, la
    # dernière publiée le 2026-02-06. Même seuil que les deux étapes d'avant.
    "usgs_minerals": 10,
    # La courbe des échéances (R171) : SECONDE étape de `valuation_multiples`
    # (22:40 UTC du lundi au vendredi), datée par le jour de la LECTURE
    # (`futures_curve_closes.captured_on`). Même seuil que sa première étape :
    # le plus long écart entre deux passages est de trois jours (vendredi → lundi).
    "futures_curve": 5,
    # NOAA, indices El Niño RONI et ONI (R151) : SECONDE étape du job QUOTIDIEN
    # `bis`, datée par le jour de la VÉRIFICATION (`climat_oni_series.checked_on`),
    # jamais par la dernière saison (une par mois, « by the 5th »). Même seuil
    # que sa première étape : invariant `min_interval_days` 1 <= cadence 1 < 3.
    "climat_oni": 3,
    # FAO, indice des prix alimentaires (R152) : TROISIÈME étape du job
    # QUOTIDIEN `bis`, datée par le jour de la VÉRIFICATION
    # (`fao_food_price_series.checked_on`), jamais par le dernier mois (un par
    # mois, publié le premier vendredi environ). Invariant 1 <= 1 < 3.
    "fao_food_prices": 3,
    # FAOSTAT, production des huit cultures (R154) : QUATRIÈME étape du job
    # QUOTIDIEN `bis`, datée par le jour de la VÉRIFICATION de l'archive
    # (`faostat_production_file.checked_on`, un `HEAD` par jour), jamais par
    # la dernière année (une par an). Invariant 1 <= 1 < 3.
    "faostat_production": 3,
    # OFR (R128) : job QUOTIDIEN des jours ouvrés (`0 16 * * 1-5`). Le seuil
    # porte sur le jour de la LECTURE (`ofr_observations.checked_on`), pas sur
    # la donnée (FSI à deux jours ouvrés, Form PF à ~70 jours). Invariant :
    # `min_interval_days` 1 <= écart min 1 ; écart max 3 (vendredi -> lundi)
    # < 4, même seuil que `discovery_metrics_market`, l'autre job des jours ouvrés.
    "ofr_observations": 4,
    # Secteurs France (P30 étape 2) : job de SÉANCE (`15 18 * * 0-5` depuis
    # Tadawul, qui cote le dimanche). Le seuil
    # porte sur la SÉANCE capturée (`sector_constituent_snapshot.session_date`),
    # qui n'avance qu'un jour de séance XPAR. Écart normal 1 à 3 jours
    # (week-end) ; le plus long attendu est Pâques, jeudi -> mardi = 5 jours,
    # d'où 5 (vieux si > 5). Invariant : `min_interval_days` 1 < 3 < 5.
    "sector_constituent_snapshot": 5,
    # Compteurs des sources (D310-2a) : écrits par le service API LUI-MÊME à
    # chaque heure pleine, 24 lignes par fenêtre, appelés ou non — aucun cron.
    # Le seuil porte sur le jour UTC de fin de fenêtre
    # (`source_call_hours.recorded_on`). 1 : vieux si ni hier ni aujourd'hui
    # n'ont de ligne, donc un service qui n'écrit plus se voit au passage de
    # 06:00 UTC du surlendemain au plus tard. Un seuil en heures demanderait
    # un second mécanisme d'âge à côté de celui-ci.
    "source_call_hours": 1,
}

if FMP_API_KEY is None:
    logger.warning("FMP désactivé : FMP_API_KEY absente")
if SEC_EDGAR_USER_AGENT is None:
    logger.warning("SEC EDGAR désactivé : SEC_EDGAR_USER_AGENT absent")
if REDIS_URL is None:
    logger.warning("Cache désactivé : REDIS_URL absente")
if FINNHUB_API_KEY is None:
    logger.warning("Finnhub désactivé : clé API absente")
if FRED_API_KEY is None:
    logger.warning("FRED désactivé : clé API absente")
if TWELVEDATA_API_KEY is None:
    logger.warning("TwelveData désactivé : clé API absente")
if EIA_API_KEY is None:
    logger.warning(
        "EIA API v2 désactivée : EIA_API_KEY absente — le rapport gaz reste "
        "servi (ir.eia.gov, sans clé) ; le rapport PÉTROLE ne tient plus qu'aux "
        "CSV de ir.eia.gov, refusés en 403 depuis le 2026-12-20 (D302), et "
        "l'écart à la moyenne 5 ans côté PÉTROLE est indisponible. Clé "
        "gratuite : https://www.eia.gov/opendata/register.php"
    )
if API_SHARED_KEY is None:
    logger.warning(
        "Contrôle d'accès désactivé : FINTERMINAL_API_KEY absente — "
        "l'API répond à tout appelant"
    )
logger.info("CORS restreint à : %s", ", ".join(CORS_ALLOWED_ORIGINS))
# D254 : la liste effective est JOURNALISÉE, comme celle du CORS. Un refus de
# `Host` se diagnostique en lisant le démarrage, pas en devinant.
logger.info("MCP, hôtes permis : %s", ", ".join(MCP_ALLOWED_HOSTS))
