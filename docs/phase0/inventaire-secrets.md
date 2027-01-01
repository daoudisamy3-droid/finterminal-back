# Inventaire des secrets par source (R147, P16-3)

Généré par `python -m scripts.measure_inventaire_secrets` : il lit le **code** (`app/` et `scripts/`), jamais un `.env`, jamais une valeur. Ne pas éditer à la main : `tests/test_inventaire_secrets.py` le rejoue.

## Ce que la mesure tranche

- **36** variables lues ou posées dans le code, **26** par `app/` (le service), **10** par des scripts seulement.
- **14** sont des secrets au sens du catalogue ; `FINRA_CLIENT_ID`, `FINTERMINAL_API_KEY`, `OAUTH_CLIENT_ID` n'en sont pas (le code le dit : identifiant public, ou clé qui part dans le bundle du front).
- Critère C1 (aucune variable sans ligne) : **tenu**. C2 (aucune ligne sans lecteur) : **tenu**.
- **3** scripts lisent une variable dont le nom n'est pas un littéral (ils chargent un fichier d'environnement ligne par ligne) : `scripts/measure_cvm_bresil.py`, `scripts/measure_discovery_freshness_filter.py`, `scripts/measure_screener_hors_us.py`. Leurs noms de variables ne se lisent donc pas dans le code : ce sont ceux du fichier chargé.
- Chargent un fichier d'environnement : `app/config.py`, `scripts/measure_auditeur.py`, `scripts/measure_cvm_bresil.py`, `scripts/measure_dilution_atm.py`, `scripts/measure_discovery_freshness_filter.py`, `scripts/measure_dividende_rs.py`, `scripts/measure_etf_halal_frais.py`, `scripts/measure_fonds_islamiques.py`, `scripts/measure_fonds_islamiques_lecture.py`, `scripts/measure_resultats_texte.py`, `scripts/measure_screener_hors_us.py`.

## Ce que la mesure ne dit pas

- **Où chaque variable est posée** (quel service Railway, quel cron) : ce n'est écrit nulle part dans le dépôt, c'est dans le tableau de bord Railway. Le constater demande l'accès Railway, donc le poste de Daoudi ou le pilote (`railway variables`, noms seulement).
- **Les écarts avec `.env.example`** : le réveil de l'agent n'a pas le droit de lire ce fichier. `python -m scripts.measure_inventaire_secrets --avec-env-example` les rend, en noms seulement.
- **Les variables lues par les bibliothèques tierces** (httpx, edgartools, yfinance) autres que celles que le code pose lui-même : seules `EDGAR_*` et `HTTPS_PROXY` sont nommées ici.

## Le service (`app/`)

| Variable | Nature | Source | Lue dans | Si elle manque |
|---|---|---|---|---|
| `CFTC_APP_TOKEN` | secret | CFTC (Socrata) | `app/config.py` | appels anonymes, plafond de débit plus bas, jamais un démarrage cassé |
| `CORS_ALLOWED_ORIGINS` | réglage | Navigateur (CORS) | `app/config.py` | trois origines par défaut écrites dans `app/config.py` |
| `DATABASE_URL` | secret | PostgreSQL (Railway) | `app/db/database.py` | portefeuille et jeux reconstruits désactivés au démarrage (avertissement) |
| `EDGAR_IDENTITY` | contact déclaré (jamais publié) | SEC EDGAR, par la bibliothèque edgartools | `app/services/edgar.py` | les lectures edgartools lèvent `SourceUnavailableError` (« EDGAR_IDENTITY absent ») |
| `EIA_API_KEY` | secret | EIA, API v2 | `app/config.py` | le bloc saisonnier du pétrole sort `unavailable` avec `eia_key_missing`, les deux routes répondent 200 |
| `ENTREPOT_PRIX_DIR` | réglage | Entrepôt de prix (volume Railway, P26-2) | `app/services/entrepot_prix.py` | l'outil répond 503 `entrepot_absent` (R119-2) |
| `FINNHUB_API_KEY` | secret | Finnhub | `app/config.py` | source désactivée au démarrage (avertissement) |
| `FINRA_CLIENT_ID` | pas un secret | FINRA | `app/config.py` | accès anonyme, qui répond tant que FINRA ne le ferme pas |
| `FINRA_CLIENT_SECRET` | secret | FINRA | `app/config.py` | accès anonyme, qui répond tant que FINRA ne le ferme pas |
| `FINTERMINAL_API_KEY` | pas un secret | Clé partagée d'accès à l'API | `app/config.py` | contrôle d'accès désactivé, l'API répond à tout appelant (avertissement). N'est PAS un secret : elle part dans le bundle du front (doctrine n° 5) |
| `FINTERMINAL_OWNER_KEY` | secret | Identifiant propriétaire en en-tête (MCP, scripts, pilote) | `app/owner_access.py` | même effet que le mot de passe absent ; le relais MCP n'envoie alors pas l'en-tête |
| `FINTERMINAL_OWNER_PASSWORD` | secret | Connexion du propriétaire (cookie de session) | `app/owner_access.py` | la connexion par mot de passe n'existe pas ; sans aucun identifiant propriétaire, rien n'est exigé (étape 1 de la bascule, `app/owner_access.py`) |
| `FINTERMINAL_SESSION_SECRET` | secret | Signature des cookies de session | `app/owner_access.py` | un secret tiré au hasard pour la durée du processus : les sessions tombent à chaque redémarrage (avertissement) |
| `FMP_API_KEY` | secret | Financial Modeling Prep | `app/config.py` | source désactivée au démarrage (avertissement), les chaînes passent à la suivante |
| `FRED_API_KEY` | secret | FRED (Réserve fédérale de Saint-Louis) | `app/config.py` | source désactivée au démarrage ; le pilote local n'en a pas (doctrine) |
| `MACRO_PREWARM_ENABLED` | réglage | Préchauffage de la macro (FRED) | `app/config.py` | actif (valeur par défaut « 1 ») |
| `MCP_ALLOWED_HOSTS` | réglage | Serveur MCP (protection contre le rebinding DNS) | `app/config.py` | domaine Railway injecté, son littéral de secours et le poste local |
| `MCP_ALLOWED_ORIGINS` | réglage | Serveur MCP | `app/config.py` | les origines du CORS plus `https://claude.ai` |
| `OAUTH_CLIENT_ID` | pas un secret | Connecteur claude.ai (OAuth) | `app/config.py` | le flux OAuth ne s'active pas ; l'identifiant circule dans l'URL d'autorisation |
| `OAUTH_CLIENT_SECRET` | secret | Connecteur claude.ai (OAuth) | `app/config.py` | le flux OAuth ne s'active pas |
| `OAUTH_ISSUER_URL` | réglage | Connecteur claude.ai (OAuth) | `app/config.py` | aucune route OAuth n'est montée |
| `OAUTH_REDIRECT_URIS` | réglage | Connecteur claude.ai (OAuth) | `app/config.py` | liste vide : toute autorisation échoue avant l'écran de consentement |
| `RAILWAY_PUBLIC_DOMAIN` | posée par la plateforme | Railway (injectée par la plateforme) | `app/config.py` | le littéral de secours du domaine de production |
| `REDIS_URL` | secret | Redis (cache) | `app/config.py` | cache désactivé au démarrage (avertissement) : tout se relit à la source |
| `SEC_EDGAR_USER_AGENT` | contact déclaré (jamais publié) | SEC EDGAR | `app/config.py` | SEC EDGAR désactivé au démarrage (avertissement) |
| `TWELVEDATA_API_KEY` | secret | TwelveData (800 crédits par jour) | `app/config.py` | source désactivée au démarrage ; dernier de ses chaînes |

## Les scripts seulement (mesures, extraction de fixtures)

| Variable | Nature | Source | Scripts | Si elle manque |
|---|---|---|---:|---|
| `DATABASE_PUBLIC_URL` | secret | PostgreSQL (Railway), adresse publique | 2 | le script retombe sur `DATABASE_URL` |
| `EDGAR_ACCESS_MODE` | réglage | SEC EDGAR, edgartools | 1 | mode normal de la bibliothèque |
| `EDGAR_CACHE_DIR` | réglage | SEC EDGAR, edgartools | 1 | dossier de cache par défaut de la bibliothèque ; un script de mesure le détourne pour ne pas toucher au cache du poste |
| `EDGAR_LOCAL_DATA_DIR` | réglage | SEC EDGAR, edgartools | 1 | données locales par défaut de la bibliothèque |
| `FINTERMINAL_API_BASE` | réglage | Scripts clients de l'API | 4 | le script saute sa mesure en le disant, ou sort en erreur (`SystemExit`), selon le script |
| `FINTERMINAL_API_URL` | réglage | Scripts clients de l'API | 1 | adresse de production écrite dans le script (`DEFAULT_API`) |
| `FINTERMINAL_BASE_URL` | réglage | Scripts clients de l'API | 1 | le mode qui interroge la production s'arrête en le disant, sans inventer de compte |
| `HTTPS_PROXY` | réglage | Proxy sortant (posé par le système, lu par les bibliothèques HTTP) | 1 | connexion directe ; un script de mesure la pose le temps d'un test puis la rétablit |
| `OHLCV_MEASURE_CACHE` | réglage | Scripts de mesure des bougies | 2 | dossier temporaire du système (`finterminal-ohlcv-measures`) |
| `PHASE0_DL_DIR` | réglage | Scripts de mesure (dossier de téléchargement) | 3 | dossier voisin du dépôt par défaut |

