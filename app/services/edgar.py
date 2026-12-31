"""Service SEC EDGAR.

Nécessite SEC_EDGAR_USER_AGENT (politique SEC : User-Agent obligatoire).
Mapping ticker → CIK chargé en lazy depuis company_tickers.json et caché.
"""

from __future__ import annotations

import json
import asyncio
import logging
import os
import time
from datetime import date, timedelta
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    SEC_EDGAR_DATA_URL,
    SEC_EDGAR_SEARCH_URL,
    SEC_RATE_LIMIT_PER_SEC,
    SEC_TICKERS_URL,
)
from app.exceptions import (
    CIKWithoutXBRLFactsError,
    DataIncompleteError,
    EntityWithoutXBRLFactsError,
    OutOfCoverageError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services.edgar_smart_money import (
    compute_smart_money_signal,
    extract_market_transactions,
    form4_declarations,
    mark_purchases_beside_plan,
    split_duplicate_transactions,
    split_plan_purchases,
    split_zero_share_transactions,
)
from app.services import (
    auditor,
    cik_resolution,
    earnings_documents,
    filing_alerts,
    governance,
    meeting_votes,
    ownership,
    sec_exchange,
    xbrl_facts,
    xbrl_pit,
    xbrl_quarters,
    xbrl_ttm,
)
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

# Budget SEC unique du process, partagé par le client httpx ci-dessous ET par
# les appels edgartools exécutés en thread. Une seule instance : c'est ce qui
# garantit que les deux chemins ne consomment pas deux budgets indépendants.
SEC_LIMITER = RateLimiter(
    SEC_RATE_LIMIT_PER_SEC,
    # D252 (F12) : le plafond d'attente est calé sur le plafond DUR de ce
    # service, et pas sur le défaut de 60 s. Au-delà, le créneau est refusé
    # plutôt qu'accordé pour plus tard : attendre 82 s un créneau que
    # `wait_for` abandonnera à 18 s immobilise une place de la réserve de
    # fils pour un appel déjà perdu. Mesuré : sur 2 000 demandeurs, 114
    # seulement obtenaient leur créneau avant ce plafond.
    # 18.0 en clair et non la constante : `OWNERSHIP_HARD_TIMEOUT_SECONDS`
    # est définie treize lignes PLUS BAS, et la lire ici serait un
    # `NameError` à l'import. Un test interdit aux deux de diverger.
    max_wait=18.0,
    name="sec",
)

# Plafond mural de l'endpoint ownership, sous les 20 s de timeout du front.
OWNERSHIP_HARD_TIMEOUT_SECONDS = 18.0

# Même plafond pour la gouvernance, et pour la même raison : edgartools n'est
# pas bornable de l'extérieur. Mesuré sur 20 émetteurs, le parse d'un proxy
# tient en 0,9 à 12,6 s (médiane 4,7 s) — 18 s laisse la marge sans jamais
# dépasser le budget de 20 s du front.
GOVERNANCE_HARD_TIMEOUT_SECONDS = 18.0
# D203-26 : en plus du plafond ci-dessus. Un document se lit en 0,9 s (médiane), 4,4 s au pire,
# quatre au plus ; au-delà on garde le choix de l'index.
CIRCULAR_KINDS_TIMEOUT_SECONDS = 6.0

# Même plafond pour un document de résultats (13-2b). Mesuré en 13-1 : 122
# documents lus en 13 minutes depuis le poste, soit 6,4 s en moyenne par
# document sous le débit SEC partagé. Au-delà : 503, rien de caché.
EARNINGS_DOCUMENT_HARD_TIMEOUT_SECONDS = 18.0

# D92 : une lecture dont la soumission `.txt` n'est pas venue se refait une
# fois sur un `Filing` neuf, sous le même plafond ; deux fois sans elle, c'est
# un 503 et rien ne se cache (`docs/phase0/mdna-relecture.md`).
SUBMISSION_READS = 2


class SubmissionNotServedError(Exception):
    """La SEC n'a pas servi la soumission `.txt` d'un dépôt (D92) : passager."""


# Ce qui est une PANNE et non un document illisible : `httpx` (refus SEC,
# délai) et `OSError` (DNS du poste, connexion coupée — mesuré en 13-1, où
# `getaddrinfo failed` avait été figé en 120 documents illisibles).
EARNINGS_NETWORK_ERRORS = (httpx.HTTPError, OSError)

# Plafond de la lecture de l'auditeur (R12-1), servi DANS `/quality` : il
# s'ajoute aux scores, donc plus bas que les 18 s des routes à elles seules.
# Mesuré en R12-0 : `filing.xbrl()` médiane 0,64 s, maximum 2,5 s sur 32
# rapports ; 10 s est le seuil de médiane de C5. Au-delà : bloc `null`, rien
# de caché, les scores restent servis.
AUDITOR_HARD_TIMEOUT_SECONDS = 10.0

# Plafond de la lecture des votes en assemblée (R43-1), servie DANS
# `/governance` et lue EN MÊME TEMPS que la circulaire, donc sous ses 18 s.
# Mesuré en R43-0 : lecture d'un 8-K 5.07 en 0,25 s au pire sur 11 dépôts ;
# 10 s est le seuil de médiane de C5. Au-delà : bloc `null`, rien de caché,
# la gouvernance reste servie.
MEETING_VOTES_HARD_TIMEOUT_SECONDS = 10.0


class EDGARService:
    """Wrapper async pour les endpoints SEC EDGAR."""

    def __init__(
        self,
        user_agent: str | None,
        cache: Cache,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.user_agent = user_agent
        self.cache = cache
        self.ticker_to_cik: dict[str, str] | None = None
        # Injectable pour les tests ; en prod tout le monde partage SEC_LIMITER.
        self.limiter = limiter or SEC_LIMITER
        if user_agent:
            self.client: httpx.AsyncClient | None = count_calls(httpx.AsyncClient(
                timeout=15.0,
                headers={
                    "User-Agent": user_agent,
                    "Accept-Encoding": "gzip, deflate",
                },
            ), "edgar")
        else:
            self.client = None

    async def close(self) -> None:
        """Ferme le client httpx si présent."""
        if self.client is not None:
            await self.client.aclose()

    def _ensure_enabled(self) -> None:
        if self.user_agent is None or self.client is None:
            raise SourceUnavailableError("edgar", "User-Agent absent")

    async def _load_cik_mapping(self) -> None:
        cache_key = Cache.build_key("edgar", "cik_mapping")
        cached = await self.cache.get(cache_key)
        if cached is not None and isinstance(cached, dict):
            self.ticker_to_cik = cached
            return

        self._ensure_enabled()
        assert self.client is not None
        try:
            await self.limiter.acquire()
            resp = await self.client.get(SEC_TICKERS_URL)
        except httpx.RequestError as e:
            raise SourceUnavailableError("edgar", f"erreur réseau : {e}")

        if resp.status_code == 429:
            raise RateLimitError("edgar")
        if resp.status_code >= 500:
            raise SourceUnavailableError("edgar", f"HTTP {resp.status_code}")

        try:
            raw = resp.json()
        except Exception:
            raise SourceUnavailableError("edgar", "réponse non JSON")

        mapping: dict[str, str] = {}
        for _, entry in raw.items():
            ticker = str(entry.get("ticker", "")).upper()
            cik_str = str(entry.get("cik_str", "")).zfill(10)
            if ticker and cik_str:
                mapping[ticker] = cik_str

        self.ticker_to_cik = mapping
        await self.cache.set(cache_key, mapping, CACHE_TTL["cik_mapping"])

    async def get_ticker_exchanges(self) -> dict[str, str | None]:
        """`{ticker: place SEC ou None}`, lu dans `company_tickers_exchange.json`.

        Un fichier de 522 Ko pour toutes les recherches (R30-1a), caché un
        jour. Lève `SourceUnavailableError` / `RateLimitError` : l'appelant
        nomme l'absence, il ne la comble pas.
        """
        cached = await self.cache.get(sec_exchange.CACHE_KEY)
        if cached is not None and isinstance(cached, dict):
            return cached

        self._ensure_enabled()
        assert self.client is not None
        try:
            await self.limiter.acquire()
            resp = await self.client.get(sec_exchange.URL)
        except httpx.RequestError as e:
            raise SourceUnavailableError("edgar", f"erreur réseau : {e}")
        if resp.status_code == 429:
            raise RateLimitError("edgar")
        if resp.status_code != 200:
            raise SourceUnavailableError("edgar", f"HTTP {resp.status_code}")
        try:
            table = sec_exchange.parse_table(resp.json())
        except ValueError as e:
            raise SourceUnavailableError("edgar", f"table des places illisible : {e}")

        await self.cache.set(
            sec_exchange.CACHE_KEY, table, CACHE_TTL["sec_ticker_exchange"]
        )
        return table

    @staticmethod
    def _cache_id(*champs: Any) -> str:
        """Identifiant de cache SANS AMBIGUÏTÉ pour des champs facultatifs.

        D251 (F59). L'ancienne forme interpolait les champs dans une f-string
        jointe par deux-points, et `Cache.build_key` met les parts en
        MAJUSCULES. Un champ absent y devenait `NONE`, exactement comme la
        valeur `"none"` tapée par un appelant. **Mesuré : deux couples de
        requêtes sur trois produisaient une clé octet pour octet identique** —
        chercher le mot « none » dans les dépôts d'Apple servait, et
        empoisonnait pour 24 heures, l'entrée de la recherche SANS phrase.

        Le troisième couple, lui, ne collisionnait PAS, et la raison mérite
        d'être dite : écrire `8-K:None:None:0:1` dans la phrase décale le
        NOMBRE de champs, et deux identifiants de longueurs différentes ne se
        confondent pas. La faille n'était donc pas une injection de séparateur
        — c'était la confusion entre l'absence et le mot qui la nomme.

        `json.dumps` tranche les deux d'un coup : un champ absent sérialise en
        `null` sans guillemets, la chaîne `"none"` AVEC. Les guillemets
        survivent au passage en majuscules, et la longueur du tableau est
        portée par sa propre syntaxe.
        """
        return json.dumps(list(champs), ensure_ascii=False, separators=(",", ":"))

    async def get_cik(self, symbol: str) -> str:
        """Résout le ticker en CIK (10 chiffres, zéros à gauche)."""
        self._ensure_enabled()
        if self.ticker_to_cik is None:
            await self._load_cik_mapping()
        assert self.ticker_to_cik is not None
        cik = self.ticker_to_cik.get(symbol.upper())
        if cik is None:
            raise TickerNotFoundError()
        return cik

    async def _get(
        self,
        url: str,
        cache_namespace: str,
        cache_id: str,
        ttl_key: str,
        params: dict[str, Any] | None = None,
        skip_cache: bool = False,
    ) -> Any:
        """GET SEC avec cache, budget de débit et mapping d'erreurs.

        `params` est passé à httpx qui se charge de l'encodage. Ne JAMAIS
        interpoler une valeur contrôlée par l'utilisateur dans `url` : un `&`
        dans une requête plein-texte y injecterait un paramètre arbitraire.

        `skip_cache` n'existe que pour les cadres `frames` : un cadre annuel
        pèse jusqu'à 1 Mo, il en faut six pour une distribution sectorielle, et
        c'est le RÉSULTAT RÉDUIT (quelques Ko) qui est caché par
        `app/services/relative_value.py`. Cacher les deux ferait entrer 6 Mo dans
        Redis pour une donnée dont la forme utile en pèse trois mille fois
        moins. Le budget de débit, lui, s'applique comme partout.
        """
        self._ensure_enabled()
        assert self.client is not None

        cache_key = Cache.build_key("edgar", cache_namespace, cache_id)
        if not skip_cache:
            cached = await self.cache.get(cache_key)
            if cached is not None:
                return cached

        try:
            await self.limiter.acquire()
            resp = await self.client.get(url, params=params)
        except httpx.RequestError as e:
            raise SourceUnavailableError("edgar", f"erreur réseau : {e}")

        if resp.status_code == 429:
            raise RateLimitError("edgar")
        if resp.status_code == 404:
            raise TickerNotFoundError()
        if resp.status_code >= 500:
            raise SourceUnavailableError("edgar", f"HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise SourceUnavailableError("edgar", f"HTTP {resp.status_code}")

        try:
            data = resp.json()
        except Exception:
            raise SourceUnavailableError("edgar", "réponse non JSON")

        if not data:
            raise DataIncompleteError()

        if not skip_cache:
            await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
        return data

    async def get_company_facts(self, symbol: str) -> Any:
        """Les companyfacts BRUTS, et ils ne vont PAS en cache (D251, F66).

        Mesuré sur un panel de huit émetteurs : le brut pèse **28 fois** la
        somme de ses deux payloads parsés (médiane 24, JPM à 8,71 Mio contre
        152 Kio). Chauffer les 7 007 émetteurs du bulk mettrait **30,4 Gio**
        dans Redis pour une donnée dont la forme utile en pèse un trentième.

        Ce que le cache du brut rapportait, mesuré lui aussi plutôt que
        supposé : les trois payloads parsés qui le lisent ont **le même TTL de
        sept jours**, donc son unique bénéfice est le cas « un deuxième parsé
        devient froid dans la semaine ». Séquence froide complète sur EOG
        (`fundamentals_long` puis `quarters_10q`) : **2 appels réseau avec le
        cache du brut, 3 sans — +1 appel, contre 4,16 Mio ramenés à 0,40 Mio,
        soit 90,4 % de moins.** Un appel SEC de plus par symbole et par
        semaine, sur un budget de six par seconde, contre près de quatre
        mégaoctets gardés une semaine : l'arbitrage n'est pas serré.

        Le premier chiffrage de ce coût disait « +0 appel », et il était faux :
        il comptait les invocations de `_get`, dont l'une était un hit de
        cache. **C'est le client httpx qu'il faut instrumenter pour compter du
        réseau**, jamais la fonction qui le précède.
        """
        cik = await self.get_cik(symbol)
        url = f"{SEC_EDGAR_DATA_URL}/api/xbrl/companyfacts/CIK{cik}.json"
        try:
            return await self._get(
                url, "companyfacts", symbol, "fundamentals", skip_cache=True
            )
        except TickerNotFoundError as e:
            # D309 : le ticker EST dans la table, c'est le CIK qui n'a aucun
            # fait. Aucun appel de plus ici : l'index des dépôts ne se lit
            # qu'au moment de répondre (handler de `app.main`).
            raise CIKWithoutXBRLFactsError(symbol.upper(), cik) from e

    async def get_company_facts_by_cik(self, cik: str) -> Any:
        """Companyfacts d'un CIK qu'AUCUN ticker ne désigne dans la table SEC.

        Namespace de cache distinct (`companyfacts_cik`) : la même archive est
        cachée par symbole pour le chemin normal, et un CIK n'a pas de symbole
        ici — c'est précisément le cas où la table n'en cite plus.
        """
        padded = str(cik).zfill(10)
        url = f"{SEC_EDGAR_DATA_URL}/api/xbrl/companyfacts/CIK{padded}.json"
        return await self._get(
            url, "companyfacts_cik", padded, "fundamentals", skip_cache=True
        )

    # Version de la DÉCISION de résolution mise en cache (pas du payload).
    # v1 : première version, cf. `app/services/cik_resolution.py`.
    _CIK_RESOLUTION_CACHE_VERSION = "v1"

    async def _annual_filers_named_by_sec(self, symbol: str) -> list[dict[str, Any]]:
        """Agrégat `entity_filter` de l'index full-text, borné aux rapports annuels.

        Un seul appel, sous `SEC_LIMITER` comme tout ce qui touche
        `efts.sec.gov`. L'agrégat est calculé sur l'ENSEMBLE du résultat, pas
        sur la page de dix documents : aucune pagination à faire.

        Ne lève jamais. Une panne de l'index ne doit pas transformer un refus
        nommé en 503 : le défaut de départ est un CIK vide, pas une source
        indisponible.
        """
        self._ensure_enabled()
        assert self.client is not None
        try:
            await self.limiter.acquire()
            resp = await self.client.get(
                SEC_EDGAR_SEARCH_URL,
                params={
                    "entityName": symbol.upper(),
                    "forms": ",".join(cik_resolution.ANNUAL_SEARCH_FORMS),
                },
            )
        except httpx.RequestError as e:
            logger.warning("edgar entity search %s injoignable : %s", symbol, e)
            return []
        if resp.status_code != 200:
            logger.warning(
                "edgar entity search %s : HTTP %s", symbol, resp.status_code
            )
            return []
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            logger.warning("edgar entity search %s : réponse non JSON", symbol)
            return []
        if not isinstance(data, dict):
            return []
        aggregations = data.get("aggregations") or {}
        entity_filter = aggregations.get("entity_filter") or {}
        return list(entity_filter.get("buckets") or [])

    def _cik_resolution_cache_key(self, symbol: str, mapped_cik: str) -> str:
        """Clé de la DÉCISION de résolution. Le CIK de la table y entre.

        C'est le point à ne pas simplifier : la décision est prise CONTRE ce
        CIK-là, et c'est précisément lui qui bouge dans ce défaut. Une clé par
        symbole seul servirait pendant 7 jours une substitution justifiée
        contre un CIK qui n'est plus celui du ticker.
        """
        return Cache.build_key(
            "edgar",
            "cik_resolution",
            symbol.upper(),
            str(mapped_cik or "").zfill(10),
            self._CIK_RESOLUTION_CACHE_VERSION,
        )

    async def resolve_reporting_cik(
        self, symbol: str, mapped_facts: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        """Le CIK qui publie réellement les comptes de ce ticker, ou `None`.

        Appelée UNIQUEMENT quand le CIK de `company_tickers.json` ne rend
        aucune série annuelle. Règle, mesures et refus : `cik_resolution`.

        La décision est cachée, **positive comme négative** : sans le cache du
        négatif, chaque appel sur l'un des 531 tickers qui restent en 404
        repaierait l'appel à l'index full-text. `None` n'étant pas stockable
        (il se confond avec l'absence d'entrée), c'est un dict portant
        `substituted` qui est écrit.

        **Le CIK de la table entre dans la clé**, et c'est le point à ne pas
        simplifier : la décision est prise CONTRE ce CIK-là, et c'est
        précisément lui qui bouge dans ce défaut — `XOM` a changé d'entité en
        2025. Une clé par symbole seul servirait pendant 7 jours une
        substitution justifiée contre un CIK qui n'est plus celui du ticker.
        Même raison que l'identifiant SDMX complet dans les clés BCE :
        l'invalidation est portée par la clé, pas par le TTL.
        """
        cache_key = self._cik_resolution_cache_key(
            symbol, str((mapped_facts or {}).get("cik") or "")
        )
        cached = await self.cache.get(cache_key)
        if isinstance(cached, dict):
            return cached if cached.get("substituted") else None

        decision = await self._resolve_reporting_cik_uncached(symbol, mapped_facts)
        await self.cache.set(
            cache_key,
            decision if decision is not None else {"substituted": False},
            CACHE_TTL["fundamentals"],
        )
        return decision

    async def _resolve_reporting_cik_uncached(
        self, symbol: str, mapped_facts: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        mapped_cik = str((mapped_facts or {}).get("cik") or "").zfill(10)
        buckets = await self._annual_filers_named_by_sec(symbol)
        candidates = cik_resolution.candidates_from_entity_filter(
            buckets, symbol, mapped_cik
        )
        if not candidates:
            return None

        mapped_index = cik_resolution.latest_fact_index(mapped_facts)
        accepted: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for candidate in candidates[: cik_resolution.MAX_CANDIDATES]:
            try:
                facts = await self.get_company_facts_by_cik(candidate["cik"])
            except (TickerNotFoundError, DataIncompleteError):
                continue
            except SourceUnavailableError as e:
                logger.warning(
                    "edgar companyfacts CIK%s indisponible : %s", candidate["cik"], e
                )
                continue
            evidence = cik_resolution.crosscheck(
                mapped_index, cik_resolution.latest_fact_index(facts)
            )
            if not evidence["passes"]:
                continue
            parsed = xbrl_facts.extract_fundamentals(facts)
            if parsed["coverage"]["concepts_with_data"] == 0:
                continue
            candidate = {**candidate, "entity_name": parsed.get("entity_name")}
            accepted.append((candidate, evidence))

        # Deux candidats défendables, c'est une ambiguïté, pas un choix : on ne
        # départage pas deux jeux de comptes qui se valent.
        if len(accepted) != 1:
            if len(accepted) > 1:
                logger.warning(
                    "edgar résolution %s ambiguë : %s CIK défendables",
                    symbol,
                    len(accepted),
                )
            return None

        candidate, evidence = accepted[0]
        return cik_resolution.provenance_substituted(
            candidate,
            mapped_cik,
            (mapped_facts or {}).get("entityName"),
            xbrl_facts.forms_present(mapped_facts),
            evidence,
            len(candidates),
        )

    # Version de FORME du payload fundamentals_long. v1 = passage du XBRL brut
    # (3,5 Mo servis tels quels) aux séries annuelles parsées.
    #
    # v2 : `assets_current` et `liabilities_current` entrent dans `CONCEPTS`
    # pour le `current_ratio` du screener bulk. La forme change deux fois —
    # deux blocs de plus dans `concepts`, et `coverage.concepts_requested`
    # passe de 12 à 14. Sans bump, tout ticker déjà chaud servirait l'ancienne
    # couverture pendant 7 jours.
    #
    # v3 : les faits ne sont plus retenus que s'ils viennent d'un RAPPORT
    # ANNUEL (`xbrl_facts.ANNUAL_REPORT_FORMS`). Le contenu servi change sans
    # que le schéma bouge — un DEF 14A pouvait écraser le 10-K et faire sortir
    # un résultat net 1000× trop grand. Même leçon que PR #22-23 : le bump ne
    # se limite pas aux changements de forme.
    #
    # v4 : taxonomie `ifrs-full`, devise de présentation servie (`currency`,
    # `unit` par concept, `coverage.currency_mismatched` et
    # `other_currencies`), `taxonomy` par point, et 16 postes de plus (30
    # concepts). La forme ET le contenu changent : un émetteur us-gaap qui
    # publie en yuans servait des traductions de commodité en dollars.
    #
    # v5 : cinq postes de plus pour les scores de qualité (`retained_earnings`,
    # `ppe_net`, `sga`, `income_taxes_payable`, `shares_outstanding_end`), 35
    # concepts. La forme change (`coverage.concepts_requested`) ; aucun point
    # des 30 concepts existants ne bouge. `/quality` lit ce payload : sans
    # bump, il verrait pendant 7 jours un payload sans ces postes et
    # servirait Altman et Beneish à null sur tout ticker déjà chaud.
    # v6 : un poste de plus, `share_issuance_proceeds`, pour le rachat NET de
    # `/shareholder-returns` (36 concepts). La forme change
    # (`coverage.concepts_requested`) ; aucun point des 35 concepts existants
    # ne bouge. Même raison de bumper que la v5 : `/shareholder-returns` et
    # `/valuation-bands` LISENT ce payload, et sans bump tout ticker déjà
    # chaud aurait servi pendant 7 jours un rachat net égal au rachat brut —
    # un chiffre plausible, plus grand que le vrai, et rien pour le dire.
    #
    # v7 : deux postes comptables qui manquaient (37 concepts). La forme change
    # (`coverage.concepts_requested`, un bloc `accounts_payable` de plus) ET le
    # contenu de `capex` change pour une partie des émetteurs, ce qui suffirait
    # seul à bumper :
    #
    # - `capex` gagne `PaymentsToAcquireOilAndGasPropertyAndEquipment` devant
    #   `PaymentsToAcquireOilAndGasProperty`. Sans bump, EOG aurait servi
    #   pendant 7 jours un capex de 269 M$ au lieu de 6 115 M$ — et
    #   `/dcf`, `/quality` et `/valuation-bands` lisent ce payload ;
    # - `accounts_payable` entre dans `CONCEPTS` : la ressource du besoin en
    #   fonds de roulement, en face des deux emplois déjà servis.
    #
    # v8 : le CIK servi peut ne plus être celui de `company_tickers.json`, et le
    # payload porte désormais `cik_source` — d'où vient le CIK et comment il a
    # été retenu. La forme change pour TOUS les émetteurs (un bloc de plus) et
    # le contenu change pour ceux que la table faisait pointer sur une entité
    # vide : `XOM` passait d'un 404 à vingt exercices. Sans bump, un ticker
    # déjà chaud aurait servi pendant 7 jours un payload sans provenance — un
    # chiffre qui ne dit pas de quelle entité il vient. Règle et mesures :
    # `app/services/cik_resolution.py` et `docs/cik-entite-vide.md`.
    #
    # v9 : dette D12. Un BPA déposé en CENTS sous l'unité `USD/shares` sort de
    # la série et est nommé dans `coverage.per_share_scale_check` (RIO
    # 2015-2017 servis à 486,919 « $ » pour 4,87 $). Le contenu change pour
    # RIO, la forme pour tous (un bloc de couverture de plus). Sans bump, un
    # titre déjà chaud aurait servi les cents pendant 7 jours.
    # `docs/phase0/bpa-echelle.md`.
    #
    # v10 : dette D72. Un nombre d'actions qu'un 10-K plus récent redépose en
    # milliers sous l'unité `shares` (rapport 0,001 au témoin résultat net / BPA
    # dilué) cède la place au dernier dépôt antérieur à l'échelle, nommé dans
    # `coverage.share_scale_check`. Le contenu change pour `MPWR`, `KEX` et
    # `AXGN` (cinq exercices), la forme pour tous. Sans bump, `/quality`,
    # `/valuation-bands` et `/shareholder-returns` auraient servi pendant
    # 7 jours une capitalisation de 794 794 $ et une dilution de +99 905 %.
    # `docs/phase0/actions-echelle.md`.
    #
    # v11 : dette D73. Un instant n'est retenu que daté d'une clôture : le 10-K
    # 2025 de `MPWR` porte ses bilans trimestriels sous le même dépôt, et le
    # 31/03/2025 devenait le bilan de l'exercice (actions, actif, capitaux
    # propres), valorisé au cours de ce jour. Nouveau compteur
    # `coverage.instants_off_fiscal_year_end`. Sans bump, le bilan de mars
    # restait servi 7 jours. `docs/phase0/fin-exercice.md`.
    #
    # v12 (R65) : bloc `debt_maturities`, l'échéancier de la dette d'un seul
    # exercice. Sans bump, le payload sans le bloc restait servi 7 jours.
    #
    # v13 (R66) : un échéancier d'un exercice passé n'est plus servi quand le
    # dernier bilan porte 0 de dette à long terme. Sans bump, TTAN le gardait
    # 7 jours.
    #
    # v14 (D160) : un nombre d'actions de clôture qui est celui des actions ÉMISES
    # sort de la série, nommé dans `coverage.issued_shares_check`. Sans bump,
    # Boeing gardait 7 jours 1 012 M d'actions pour 785 M.
    # `docs/phase0/actions-emises.md`.
    #
    # v15 (D166) : `coverage.stopped_shares_check` entre. Sans bump, BSX restait
    # sans multiple 7 jours de plus.
    #
    # v16 (D224) : `LongTermDebt` cède la place à la ligne de bilan avec
    # locations quand elle le couvre, nommé dans `coverage.long_term_debt_check`.
    # Sans bump, Marriott gardait 7 jours 23 M$ de dette pour 14 995.
    # `docs/phase0/dette-postes.md`.
    #
    # v17 (D226) : une clôture du 1er au 7 janvier appartient à l'exercice qui
    # vient de finir. Sans bump, Snap-on gardait 7 jours un 2025 vide et un 2026
    # qui n'est pas fini. `docs/phase0/exercice-53-semaines.md`.
    #
    # v18 (D224-2) : la part courante sort de `LongTermDebt` quand l'exercice
    # prouve qu'elle y est. Sans bump, Wolfspeed gardait 7 jours sa dette comptée
    # deux fois. Le résultat net de Booking (D226-2) arrive avec.
    #
    # v19 (D228) : bloc `trailing_twelve_months`. Sans bump, `/valuation-bands`
    # restait 7 jours sans multiple sur douze mois.
    #
    # v20 (D234) : les cumuls de 12 à 36 semaines sont lus. Sans bump, PepsiCo
    # gardait 7 jours ses douze mois arrêtés en mars.
    #
    # v22 (D33) : bloc `liabilities_reconstructed`, le passif reconstruit des
    # exercices où le total n'est pas publié. Sans bump, EOG gardait 7 jours
    # son Z″ vide.
    _FUNDAMENTALS_LONG_CACHE_VERSION = "v22"

    async def get_fundamentals_long(self, symbol: str) -> dict[str, Any]:
        """Séries annuelles de fondamentaux, ~20 ans, depuis les companyfacts.

        **Trois gates, trois critères, et DEUX étiquettes d'erreur.**

        1. En amont, la regex `is_us_ticker` écarte les tickers non-US avant
           tout appel réseau (`_require_us_coverage` côté route) →
           `out_of_coverage`.
        2. Ici, après le fetch : un émetteur peut passer la regex et ne
           déposer dans AUCUNE des deux taxonomies extraites (`us-gaap`,
           `ifrs-full`) — fonds (`ffd`, `cef`), SPAC, ou aucun fait. Le fetch
           est le seul moyen de le savoir ; il est caché 7 jours, donc le coût
           n'est payé qu'une fois. Depuis la v4, RIO (`ifrs-full`) passe. →
           `out_of_coverage`.
        3. Après le parse : la taxonomie est là mais AUCUN concept n'a de
           série, parce que le CIK résolu n'est pas celui qui publie les
           comptes (`XOM` → CIK 2115436, vingt exercices sous le 34088). On
           cherche alors le CIK déclarant (`resolve_reporting_cik`) ; sans
           candidat défendable, `entity_without_xbrl_facts`, une étiquette
           distincte parce que la SEC couvre parfaitement ce titre.

        Le payload parsé est caché à part : ~30 Ko contre 3,5 Mo pour le brut.
        **Il porte toujours `cik_source`** : d'où vient le CIK servi, et, quand
        il n'est pas celui de la table, ce qui a permis de le retenir.
        """
        # Le cache parsé est consulté AVANT le brut. L'inverse obligeait à
        # désérialiser les companyfacts complets — jusqu'à 7,5 Mo sur JPM —
        # depuis Redis à chaque appel, même quand le résultat parsé de 20 Ko
        # était déjà là. Un hit ne coûte plus que sa propre lecture.
        #
        # La gate de taxonomie ne perd rien à ce déplacement : une entrée en
        # cache n'existe que pour un émetteur us-gaap ou ifrs-full, puisque
        # c'est la seule branche qui écrit.
        cache_key = Cache.build_key(
            "edgar",
            "fundamentals_long",
            symbol.upper(),
            self._FUNDAMENTALS_LONG_CACHE_VERSION,
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        facts = await self.get_company_facts(symbol)

        available = ((facts or {}).get("facts") or {}) if isinstance(facts, dict) else {}
        if not any(available.get(t) for t in xbrl_facts.SUPPORTED_TAXONOMIES):
            taxonomy = xbrl_facts.detect_taxonomy(facts)
            raise OutOfCoverageError(
                symbol.upper(),
                "Fondamentaux longs limités aux taxonomies us-gaap et "
                "ifrs-full ; cet émetteur dépose en "
                f"{taxonomy or 'aucune taxonomie exploitable'}.",
            )

        parsed = xbrl_facts.extract_fundamentals(facts)

        # Troisième gate, et elle ne dit PAS la même chose que la deuxième.
        # Celle du dessus écarte les émetteurs qui ne déposent dans aucune des
        # deux taxonomies (fonds, SPAC) : la SEC ne porte rien d'exploitable
        # pour eux, `out_of_coverage` est exact. Celle-ci attrape le cas
        # inverse : l'émetteur DÉPOSE bien en us-gaap ou en ifrs-full, mais le
        # CIK sur lequel le ticker se résout ne porte aucun fait de rapport
        # annuel — parce que ce n'est pas le CIK qui publie les comptes.
        #
        # `XOM` en est l'exemple : CIK 2115436, us-gaap présent, 10-Q et
        # POSASR seulement, 0 concept servi ; les exercices 2006-2025 vivent
        # sous le CIK 34088, absent de `company_tickers.json`. Sans cette
        # gate, `/fundamentals/long`, `/quality`, `/valuation-bands` et `/dcf`
        # servaient un payload vide, `currency: null`, qui se lit comme
        # « société sans données » — l'affirmation la plus fausse des trois.
        #
        # 534 tickers de la table sur 10 438 étaient dans ce cas au 2026-09-19,
        # dont 474 passent la regex US. Le critère est le PAYLOAD, pas une
        # liste : aucune série, donc rien à servir.
        #
        # Depuis, la gate ne refuse plus AVANT d'avoir cherché le CIK qui
        # publie réellement les comptes. La règle est dans
        # `app/services/cik_resolution.py` : l'index full-text de la SEC nomme
        # les CIK qu'elle attache au ticker exact ET qui déposent un rapport
        # annuel, puis les faits XBRL des deux entités doivent s'accorder sans
        # AUCUNE contradiction. Mesuré sur les 987 tickers des cas B et C :
        # 23 candidats nommés, **3 retenus** (`XOM`, `CLBK`, `DMRC`), 20
        # refusés — dont sept où le candidat est démontrablement une autre
        # société (`GORO`, `OP`, `HYAC`, `BRKH`, `SHOT`…). Le refus nommé reste
        # donc la sortie de 531 tickers sur 534.
        if parsed["coverage"]["concepts_with_data"] == 0:
            resolution = await self.resolve_reporting_cik(symbol, facts)
            if resolution is None:
                raise EntityWithoutXBRLFactsError(
                    symbol.upper(),
                    parsed.get("cik") or await self.get_cik(symbol),
                    parsed.get("entity_name"),
                    parsed.get("taxonomy"),
                    xbrl_facts.forms_present(facts),
                )
            facts = await self.get_company_facts_by_cik(resolution["cik"])
            parsed = xbrl_facts.extract_fundamentals(facts)
            parsed["cik_source"] = resolution
        else:
            parsed["cik_source"] = cik_resolution.provenance_from_table(
                parsed.get("cik"), parsed.get("entity_name")
            )

        # Après la résolution du CIK : les 10-Q lus sont ceux de l'entité servie.
        parsed["trailing_twelve_months"] = xbrl_ttm.extract_trailing(
            facts, parsed["taxonomy"], parsed["currency"], parsed["concepts"]
        )
        await self.cache.set(cache_key, parsed, CACHE_TTL["fundamentals"])
        return parsed

    async def get_fundamentals_as_of(
        self, symbol: str, as_of: str, years: int = xbrl_pit.DEFAULT_YEARS
    ) -> dict[str, Any]:
        """Les fondamentaux tels que connus à `as_of` (R121-1), sans table.

        Les companyfacts bruts portent chaque dépôt avec sa date : on les
        filtre `filed ≤ as_of` (`xbrl_pit`). Mêmes gates et même résolution du
        CIK que `get_fundamentals_long`, lues sur le payload d'AUJOURD'HUI —
        l'entité qui publie les comptes ne dépend pas de la date demandée.

        **Pas de cache** : la réponse dépend de la date, et le brut n'est pas
        caché (D251). Un appel = un companyfacts, plus l'index des dépôts
        quand rien n'est connu à la date (il est caché, lui).
        """
        facts = await self.get_company_facts(symbol)
        available = ((facts or {}).get("facts") or {}) if isinstance(facts, dict) else {}
        if not any(available.get(t) for t in xbrl_facts.SUPPORTED_TAXONOMIES):
            taxonomy = xbrl_facts.detect_taxonomy(facts)
            raise OutOfCoverageError(
                symbol.upper(),
                "Fondamentaux à une date limités aux taxonomies us-gaap et "
                "ifrs-full ; cet émetteur dépose en "
                f"{taxonomy or 'aucune taxonomie exploitable'}.",
            )
        today = xbrl_facts.extract_fundamentals(facts)
        resolution = None
        if today["coverage"]["concepts_with_data"] == 0:
            resolution = await self.resolve_reporting_cik(symbol, facts)
            if resolution is None:
                raise EntityWithoutXBRLFactsError(
                    symbol.upper(),
                    today.get("cik") or await self.get_cik(symbol),
                    today.get("entity_name"),
                    today.get("taxonomy"),
                    xbrl_facts.forms_present(facts),
                )
            facts = await self.get_company_facts_by_cik(resolution["cik"])
            today = xbrl_facts.extract_fundamentals(facts)
            cik_source = resolution
        else:
            cik_source = cik_resolution.provenance_from_table(
                today.get("cik"), today.get("entity_name")
            )

        body = xbrl_pit.build(facts, as_of, years, today=today)
        body["cik_source"] = cik_source
        if body["annual_reports_known"] == 0:
            try:
                index = (
                    await self.get_submissions_by_cik(resolution["cik"])
                    if resolution is not None
                    else await self.get_submissions(symbol)
                )
            except (
                SourceUnavailableError, RateLimitError, DataIncompleteError, TickerNotFoundError
            ) as e:
                logger.warning("edgar index des dépôts %s indisponible : %s", symbol, e)
                index = None
            body["reason"] = xbrl_pit.reason_without_report(index, as_of)
        return body

    # Version de FORME du témoin trimestriel 10-Q (R2-2). v1 : première forme.
    # v2 : trimestres de 16 semaines, `days` et `long_quarter` (D235).
    _QUARTERS_10Q_CACHE_VERSION = "v2"

    async def get_quarters_10q(self, symbol: str) -> dict[str, Any]:
        """Témoin trimestriel 10-Q, historique ENTIER, depuis les companyfacts.

        On FUSIONNE, on ne substitue pas — comme l'index des dépôts. Le CIK de
        la table reste la base : pour `XOM`, c'est la holding (2115436), qui
        dépose les 10-Q depuis juin 2026. Quand ce CIK ne porte aucun rapport
        annuel, la décision de `resolve_reporting_cik` (cachée, partagée avec
        `/fundamentals/long`) nomme l'entité qui dépose les comptes (34088), et
        ses trimestres comblent l'historique. Règle et refus :
        `xbrl_quarters.merge_reporting_entity`.

        Le jeu parsé est caché entier (100 Ko au pire du panel, MSFT) ; la
        profondeur se coupe à la route, après le cache.
        """
        cache_key = Cache.build_key(
            "edgar", "quarters_10q", symbol.upper(), self._QUARTERS_10Q_CACHE_VERSION
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        facts = await self.get_company_facts(symbol)
        parsed = xbrl_quarters.extract_quarters(facts)
        resolution = None
        if (
            parsed["taxonomy"] is not None
            and not xbrl_facts.extract_fundamentals(facts)["coverage"]["concepts_with_data"]
        ):
            resolution = await self.resolve_reporting_cik(symbol, facts)
        if resolution is None:
            parsed = xbrl_quarters.not_merged(parsed)
        else:
            try:
                other = await self.get_company_facts_by_cik(resolution["cik"])
            except (TickerNotFoundError, DataIncompleteError, SourceUnavailableError) as e:
                # Pas en cache : la fusion se retentera au prochain appel.
                logger.warning(
                    "edgar companyfacts CIK%s indisponible : %s", resolution["cik"], e
                )
                return xbrl_quarters.not_merged(parsed)
            parsed = xbrl_quarters.merge_reporting_entity(
                parsed, xbrl_quarters.extract_quarters(other), resolution
            )
        await self.cache.set(cache_key, parsed, CACHE_TTL["fundamentals"])
        return parsed

    async def get_submissions(self, symbol: str) -> Any:
        """Index `submissions` BRUT du CIK de `company_tickers.json`.

        Inchangé, et volontairement : son entrée de cache reste l'objet de la
        SEC, octet pour octet. C'est `get_submissions_resolved` qui compose,
        à la requête, l'index servi — donc **aucun bump de cette clé**, la règle
        du dépôt étant qu'on ne bumpe pas un cache dont le contenu ne change
        pas, même quand le code qui le consomme change.
        """
        cik = await self.get_cik(symbol)
        url = f"{SEC_EDGAR_DATA_URL}/submissions/CIK{cik}.json"
        return await self._get(url, "submissions", symbol, "filings")

    async def get_submissions_fresh(self, symbol: str) -> Any:
        """Le même index brut, sous une clé à lui de 15 minutes (`filings_fresh`).

        Pour la seule question « qu'est-ce qui vient d'arriver » : la SEC publie
        l'index à jour en moins d'une seconde, et le cache de 24 h de
        `get_submissions` faisait apparaître un dépôt du matin le lendemain
        (`docs/phase0/depots-watchlist.md` §5). Cette clé n'écrit pas dans
        celle de `/filings`, dont la durée ne bouge pas.
        """
        cik = await self.get_cik(symbol)
        url = f"{SEC_EDGAR_DATA_URL}/submissions/CIK{cik}.json"
        return await self._get(url, "submissions_fresh", symbol, "filings_fresh")

    async def get_submissions_by_cik(self, cik: str) -> Any:
        """Index `submissions` d'un CIK qu'aucun ticker ne désigne dans la table.

        Namespace de cache distinct (`submissions_cik`), même raison que
        `get_company_facts_by_cik` : le chemin normal est caché par symbole, et
        ici il n'y a pas de symbole — c'est justement le cas où la table n'en
        cite plus.
        """
        padded = str(cik).zfill(10)
        url = f"{SEC_EDGAR_DATA_URL}/submissions/CIK{padded}.json"
        return await self._get(url, "submissions_cik", padded, "filings")

    async def get_raw(self, url: str) -> bytes:
        """Corps BRUT d'un document SEC (XML, Atom), sans cache.

        Pour les lectures dont seul le résultat RÉDUIT se cache (R14-1 : les
        N-PORT des fonds islamiques pèsent 734 Ko à sept, leur réduction aux
        ISIN détenus quelques dizaines de Ko). Même budget de débit que `_get` ;
        tout ce qui n'est pas un 200 est une panne de la source, jamais un
        document vide — un N-PORT illisible ne doit pas se lire « non détenu ».
        """
        self._ensure_enabled()
        assert self.client is not None
        try:
            await self.limiter.acquire()
            resp = await self.client.get(url)
        except httpx.RequestError as e:
            raise SourceUnavailableError("edgar", f"erreur réseau : {e}")
        if resp.status_code == 429:
            raise RateLimitError("edgar")
        if resp.status_code != 200:
            raise SourceUnavailableError("edgar", f"HTTP {resp.status_code}")
        return resp.content

    async def reporting_cik_for_index(
        self, symbol: str, submissions: Any
    ) -> dict[str, Any] | None:
        """Décision de résolution pour une famille qui ne lit AUCUN fait XBRL.

        Ces familles n'ont rien à recouper : elles **héritent** de la décision
        du chemin XBRL, prise par `cik_resolution` et inchangée ici. Aucune
        nouvelle règle de substitution n'est introduite — les quatre conditions
        de la règle sont vérifiées telles quelles, condition (1) comprise.

        **Trois portes, dans cet ordre, et l'ordre est le budget réseau :**

        1. **Pré-filtre gratuit.** L'index que l'appelant tient déjà porte-t-il
           un rapport annuel ? Si oui, on ne cherche rien. Mesuré sur 82
           émetteurs normaux — `JPM`, `BAC`, `GS` et les 20-F compris — il ne se
           déclenche **jamais** : c'est ce qui rend le coût réseau **nul** sur
           le chemin nominal.
        2. **Décision déjà en cache.** Elle est écrite par le chemin XBRL comme
           par celui-ci, sous la même clé (symbole + CIK de la table), positive
           comme négative. Un hit coûte zéro appel.
        3. **Sinon, le pipeline de la PR #124 à l'identique** : companyfacts du
           CIK de la table, gate de taxonomie, condition (1) sur le parse, puis
           `resolve_reporting_cik`. Mesuré à froid : 3 appels, 3,1 à 3,7 Mo,
           0,85 à 1,95 s, une fois par semaine et par ticker.

        Ne lève jamais : une source indisponible laisse l'index de la table tel
        quel. Le défaut de départ est un CIK incomplet, pas une panne.
        """
        # Porte 1 — gratuite. Ce n'est PAS la condition (1) de la règle, et
        # elle ne la remplace pas : cf. `cik_resolution.index_carries_annual_report`.
        if cik_resolution.index_carries_annual_report(submissions):
            return None

        mapped_cik = str(
            (submissions or {}).get("cik") or await self.get_cik(symbol)
        ).zfill(10)

        # Porte 2 — la décision est partagée avec `/fundamentals/long`. Le
        # négatif y est caché comme le positif : sans cela, chacun des 531 refus
        # de la PR #124 repaierait son appel à l'index full-text.
        cached = await self.cache.get(
            self._cik_resolution_cache_key(symbol, mapped_cik)
        )
        if isinstance(cached, dict):
            return cached if cached.get("substituted") else None

        # Porte 3 — le pipeline complet, dans l'ordre exact de
        # `get_fundamentals_long`.
        try:
            facts = await self.get_company_facts(symbol)
        except (TickerNotFoundError, DataIncompleteError, SourceUnavailableError) as e:
            logger.warning(
                "edgar résolution %s : companyfacts indisponible (%s)", symbol, e
            )
            return None

        available = ((facts or {}).get("facts") or {}) if isinstance(facts, dict) else {}
        if not any(available.get(t) for t in xbrl_facts.SUPPORTED_TAXONOMIES):
            # Cas B de la PR #124 : aucune taxonomie exploitable, donc aucun
            # fait à recouper. La règle est inapplicable par construction, et
            # interroger l'index full-text serait un appel pour rien.
            return None

        if xbrl_facts.extract_fundamentals(facts)["coverage"]["concepts_with_data"]:
            # Condition (1) ne tient pas : le CIK de la table publie bien des
            # séries annuelles. Aucune substitution, donc aucune fusion.
            return None

        return await self.resolve_reporting_cik(symbol, facts)

    async def get_submissions_resolved(
        self, symbol: str
    ) -> tuple[Any, dict[str, Any]]:
        """`(index servi, provenance)` — l'index FUSIONNÉ quand il y a lieu.

        On fusionne, on ne substitue pas, et la mesure l'impose : les deux index
        sont réels et aucun ne répond seul. Le CIK de la table porte le `8-K12B`
        qui documente la réorganisation elle-même — et, sur `CLBK`, le dépôt le
        plus récent des deux côtés (2026-09-09 contre 2026-07-21) ; le candidat
        porte trente ans de rapports annuels (`XOM` : 3 554 dépôts contre 29).
        Servir l'un cacherait l'histoire, servir l'autre cacherait l'entité qui
        dépose aujourd'hui.

        **Rien n'est mis en cache ici.** Les deux index le sont déjà sous leurs
        propres clés (24 h), et la composition coûte 3,8 à 6,8 ms de CPU mesurés.
        Un troisième cache par-dessus deux caches ne ferait que multiplier les
        retards, ce que `CLAUDE.md` proscrit explicitement.
        """
        submissions = await self.get_submissions(symbol)
        resolution = await self.reporting_cik_for_index(symbol, submissions)

        mapped_cik = str((submissions or {}).get("cik") or "").zfill(10) or None
        mapped_name = (submissions or {}).get("name")

        if resolution is None:
            return submissions, cik_resolution.provenance_not_merged(
                mapped_cik, mapped_name
            )

        try:
            other = await self.get_submissions_by_cik(resolution["cik"])
        except (TickerNotFoundError, DataIncompleteError, SourceUnavailableError) as e:
            logger.warning(
                "edgar submissions CIK%s indisponible : %s", resolution["cik"], e
            )
            return submissions, cik_resolution.provenance_not_merged(
                mapped_cik, mapped_name
            )

        merged, stats = cik_resolution.merge_submissions(submissions, other)
        return merged, cik_resolution.provenance_merged(
            mapped_cik, mapped_name, resolution, stats
        )

    async def get_filings_payload(self, symbol: str) -> dict[str, Any]:
        """Ce que `/filings` sert : l'index résolu, plus sa provenance.

        `cik_source` est servi sur **tous** les émetteurs, fusionnés ou non :
        « pas de fusion » est une information, pas une absence. Sans ce bloc, un
        dépôt servi sous un CIK que l'appelant n'a pas demandé serait
        indiscernable d'un dépôt de l'entité qu'il croit interroger.
        """
        index, source = await self.get_submissions_resolved(symbol)
        payload = dict(index) if isinstance(index, dict) else {"filings": index}
        payload["cik_source"] = source
        return payload

    # Version de la clé `filings_search`. La clé n'en portait pas : elle est
    # ajoutée avec ce chantier, ce qui invalide par construction les entrées
    # écrites avant. Le CONTENU change — `ciks` peut désormais porter les DEUX
    # CIK, et l'union est mesurée additive (`CLBK` : 43 + 248 = 291 documents).
    # Sans bump, un ticker déjà chaud aurait servi pendant 24 h une recherche
    # bornée à l'entité vide (`XOM` : 79 documents au lieu de 1 120).
    _FILINGS_SEARCH_CACHE_VERSION = "v2"

    async def search_filings(self, symbol: str, query: str) -> Any:
        """Recherche plein texte, sur les DEUX CIK quand il y a lieu.

        `efts.sec.gov` accepte plusieurs CIK séparés par une virgule dans
        `ciks` : l'union tient donc dans **le même appel qu'avant**, et c'est le
        seul endroit du chantier où elle est gratuite. Mesuré sur
        `q=annual report` : `XOM` 79 documents sous le seul CIK de la table,
        1 049 sous le CIK déclarant, **1 120 sur les deux**, pour 58 577 octets.

        Le prix, nommé : cette famille est la seule des quatre à ne pas lire
        l'index `submissions`, dont le pré-filtre a besoin. Elle paie donc **un
        appel de plus sur un cache `submissions` froid, et zéro sinon** — c'est
        la même clé, le même TTL de 24 h et le même objet que `/filings`.
        """
        ciks = await self._search_ciks(symbol)
        return await self._get(
            SEC_EDGAR_SEARCH_URL,
            "filings_search",
            self._cache_id(
                symbol, query, ciks, self._FILINGS_SEARCH_CACHE_VERSION
            ),
            "filings",
            params={"q": query, "ciks": ciks},
        )

    async def _search_ciks(self, symbol: str) -> str:
        """Le ou les CIK à passer à `efts.sec.gov` (le déclarant en plus si fusion)."""
        index, source = await self.get_submissions_resolved(symbol)
        ciks = str((index or {}).get("cik") or await self.get_cik(symbol)).zfill(10)
        if source.get("merged") and source.get("reporting_cik"):
            ciks = f"{ciks},{source['reporting_cik']}"
        return ciks

    async def search_filings_bounded(
        self, symbol: str, query: str | None, forms: str | None, start: str | None,
        end: str | None, offset: int = 0
    ) -> Any:
        """Une page du plein texte borné par formes et dates (R13-1b).

        Borne mesurée depuis le poste (`docs/phase0/dilution-atm.md` §7-§8) :
        chez MSTR, `forms=424B5` sur trois ans rend 31 suppléments sur les 31 de
        l'index, `relation` = `eq`, là où le plein texte sans borne n'en voyait
        que 9 ; et un seul `forms` à cinq valeurs rend ce que rendaient les
        requêtes séparées. Pages de 100 par `offset`.

        R19-1 : phrase, formes et dates deviennent facultatives — une valeur
        absente n'est PAS envoyée (Q0 de `dilution-atm.md` §7 et R19-0 lisent
        sans `q` : compte complet). Les clés de cache d'`atm_program`, qui passe
        tout, ne changent pas.
        """
        ciks = await self._search_ciks(symbol)
        params: dict[str, Any] = {"ciks": ciks, "from": offset}
        if query:
            params["q"] = query
        if forms:
            params["forms"] = forms
        if start and end:
            params.update({"dateRange": "custom", "startdt": start, "enddt": end})
        return await self._get(
            SEC_EDGAR_SEARCH_URL,
            "filings_search_bounded",
            self._cache_id(symbol, query, forms, start, end, offset, ciks, "v2"),
            "filings",
            params=params,
        )

    # ------------------------------------------------------------------
    # Smart Money (Form 4) — 1er usage edgartools en prod.
    # N'altère PAS le pipeline httpx ci-dessus.
    # ------------------------------------------------------------------

    # Garde-fou perf/rate-limit : nombre max de Form 4 effectivement .obj()-parsés
    # (les plus récents d'abord). Cap appliqué APRÈS le filtre date.
    _SMART_MONEY_MAX_FILINGS = 50

    # Bornes du paramètre `window_days` (validé côté route, ici en défense en profondeur).
    _WINDOW_DAYS_MIN = 1
    _WINDOW_DAYS_MAX = 730

    # Version de FORME du payload caché, à incrémenter à chaque changement de
    # structure du signal. v2 = window_days_requested/effective ; v3 = signal
    # asymétrique (selling_intensity_bps, abnormal_selling_reasons, thresholds) ;
    # v4 = drapeau 10b5-1 (`filing_10b5_1_plan` sur chaque transaction, bloc
    # `rule_10b5_1` sur le signal). La FORME change des deux côtés : sans bump,
    # tout ticker déjà chaud servirait un payload sans le drapeau pendant 6 h.
    # v5 = lignes de zéro titre écartées et comptées (`n_zero_share_excluded`),
    # quantité absente à `null` (D42-1).
    # v6 = transaction déclarée par deux dépôts comptée une fois
    # (`n_duplicate_excluded`, D43-1).
    # v7 = deux prix vides se rapprochent comme deux prix égaux (D45).
    # v8 = le signal porte la source et la date de sa capitalisation (D102).
    # v9 = achats par un plan écartés et comptés (`n_plan_purchase_excluded`, D117).
    # v10 = achat sans note voisin d'un achat de plan, nommé (`beside_plan_purchase`
    # par transaction, `n_purchase_beside_plan` sur le signal, D164).
    #
    # `market_cap` n'entre PAS dans la clé : il bougerait à chaque requête et
    # ferait exploser le cache pour une normalisation dont la sensibilité est
    # très inférieure au TTL de 6 h. Sa provenance est cachée AVEC lui, sinon
    # elle décrirait un autre montant que celui du signal.
    _SMART_MONEY_CACHE_VERSION = "v10"

    async def get_smart_money(
        self,
        symbol: str,
        window_days: int = 180,
        market_cap: float | None = None,
        market_cap_provenance: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        """Form 4 dans la fenêtre `window_days` (par défaut 180j) → signal Smart Money.

        Sélection métadonnées via `filing_date="YYYY-MM-DD:"` (cheap, aucun `.obj()`),
        tri DESC, cap dur `_SMART_MONEY_MAX_FILINGS` sur les plus récents. Cache 6h
        par (symbol, window_days). edgartools sync → asyncio.to_thread.

        `market_cap` sert uniquement à normaliser les ventes du signal
        asymétrique. Absent, le critère de montant est inopérant — jamais
        faussé, cf. `edgar_smart_money.compute_smart_money_signal`.
        """
        if not os.environ.get("EDGAR_IDENTITY"):
            raise SourceUnavailableError("edgar", "EDGAR_IDENTITY absent")

        window_days = max(
            self._WINDOW_DAYS_MIN, min(int(window_days), self._WINDOW_DAYS_MAX)
        )
        cache_key = Cache.build_key(
            "edgar",
            "smart_money",
            f"{symbol.upper()}:w{window_days}",
            self._SMART_MONEY_CACHE_VERSION,
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            result = await self._run_metered(
                _fetch_smart_money_sync,
                symbol.upper(),
                window_days,
                self._SMART_MONEY_MAX_FILINGS,
                market_cap,
            )
        except TickerNotFoundError:
            raise
        except SourceUnavailableError:
            raise
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "edgar smart_money %s failed: %s: %s",
                symbol,
                type(e).__name__,
                e,
                exc_info=True,
            )
            # `reason` reste descriptif : il alimente les logs serveur via
            # `try_sources`. C'est la route qui garantit qu'il ne fuite pas au
            # client (cf. app/routes/ticker.py::_route).
            raise SourceUnavailableError(
                "edgar", f"smart_money failed: {type(e).__name__}"
            )

        result["signal"].update(market_cap_provenance or {})
        await self.cache.set(cache_key, result, CACHE_TTL["smart_money"])
        return result

    # Version de FORME du payload ownership caché.
    #
    # La forme du payload ne bouge pas, mais le CONTENU servi change à chaque
    # révision de l'ordre de parsing — d'où un bump (même raisonnement qu'en
    # PR #19), sinon les tickers déjà chauds serviraient l'ancien arbitrage
    # pendant 24 h.
    #
    # v2 : préavis parsés avant les blocs.
    # v3 : blocs structurés parsés avant les blocs legacy.
    # v4 : `holder_cik` des blocs structurés lu dans l'en-tête (R16-1a).
    # v5 : `block_changes` à côté des blocs (R16-1b) ; sans ce saut, une réponse
    # v4 en cache servirait 24 h sans la comparaison.
    # v6 : blocs qui ne portent pas sur l'émetteur écartés et comptés (D16).
    # v7 : préavis, `percent_of_holdings` renommé `percent_of_outstanding` (D70).
    _OWNERSHIP_CACHE_VERSION = "v7"

    async def get_ownership_filings(self, symbol: str) -> dict[str, Any]:
        """Blocs >5 % (13D/13G) et préavis de vente (Form 144) d'un émetteur.

        La recherche inverse — quels dépôts VISENT cet émetteur — est gratuite :
        `submissions/CIK….json`, que `/filings` télécharge déjà, indexe les
        13D/13G déposés par des tiers sur le titre.

        Cache 24 h : un 13D se dépose dans les 5 jours ouvrés suivant le
        franchissement du seuil, et les 13G sont trimestriels. Un jour de
        décalage est sans conséquence à l'horizon du produit, et borne la
        charge SEC.
        """
        if not os.environ.get("EDGAR_IDENTITY"):
            raise SourceUnavailableError("edgar", "EDGAR_IDENTITY absent")

        cache_key = Cache.build_key(
            "edgar",
            "ownership",
            symbol.upper(),
            self._OWNERSHIP_CACHE_VERSION,
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            # Plafond mural DUR, en plus du budget de parse interne.
            #
            # Le budget de `_fetch_ownership_sync` borne le moment où l'on
            # arrête de LANCER du travail, pas la fin d'un appel déjà parti.
            # Or edgartools laisse filer jusqu'à 30 s sur une lecture bloquée
            # puis retente cinq fois : mesuré sur KO, un seul ReadTimeout a
            # porté la réponse à 34 s. Ni son `TIMEOUT` (défini mais jamais
            # utilisé dans le chemin de requête) ni ses tentatives (figées
            # dans des décorateurs à l'import) ne sont réglables de l'extérieur.
            #
            # 18 s garantit une réponse dans le budget de 20 s du front, quoi
            # qu'il arrive. Le thread orphelin se termine seul ; on perd son
            # travail plutôt que de faire attendre l'appelant sans borne.
            result = await asyncio.wait_for(
                self._run_metered(_fetch_ownership_sync, symbol.upper()),
                timeout=OWNERSHIP_HARD_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "edgar ownership %s : plafond de %.0f s atteint",
                symbol,
                OWNERSHIP_HARD_TIMEOUT_SECONDS,
            )
            raise SourceUnavailableError("edgar", "ownership timeout")
        except TickerNotFoundError:
            raise
        except SourceUnavailableError:
            raise
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "edgar ownership %s failed: %s: %s",
                symbol,
                type(e).__name__,
                e,
                exc_info=True,
            )
            raise SourceUnavailableError(
                "edgar", f"ownership failed: {type(e).__name__}"
            )

        await self.cache.set(cache_key, result, CACHE_TTL["ownership"])
        return result

    # Version de FORME du payload gouvernance.
    #
    # v2 : l'accession du proxy est cherchée dans l'index RÉSOLU, et le payload
    # porte `cik_source`. La forme change (un bloc de plus, sur tous les
    # émetteurs) ET le contenu change là où la table pointe une entité vide :
    # `XOM`, `CLBK` et `DMRC` passaient tous trois par un
    # `unavailable_reason: "no_proxy_filed"` **faux** — le proxy existe sous le
    # CIK déclarant (mesuré : pay ratio 181, 1 et 7, `parse_failed: 0`). Sans
    # bump, un ticker déjà chaud aurait servi cette affirmation fausse pendant
    # les 7 jours du TTL, et une affirmation fausse sur une société est
    # exactement ce que ce dépôt refuse de laisser vivre dans un cache.
    #
    # v3 (R42-1a) : trois blocs de plus, lus dans la même instance —
    # `insider_trading_policy`, `award_timing`, `peer_group_composition`. Sans
    # bump, un ticker chaud les servirait absents (donc lus comme « non
    # balisé ») pendant les 7 jours du TTL.
    #
    # v4 (D171) : la rémunération du dirigeant est lue personne par personne
    # (`peos`, `peo_unavailable_reason`). Un payload v3 de PODD garde cinq `0`
    # fabriqués et la médiane des salariés comme salaire du CEO.
    #
    # v5 (D172) : les colonnes à en-tête collé sont lues. Un payload v4 de TTAN
    # garde `stock_awards` à `null` sur ses cinq administrateurs.
    #
    # v6 (D173) : une médiane contredite sort à `null`. Un payload v5 d'ABBV
    # sert encore 100 $.
    #
    # v7 (D174) : les intitulés ne sont plus servis comme des noms. Un payload
    # v6 d'AMD ne nomme aucun dirigeant.
    #
    # v8 (D175) : les montants décalés de leur en-tête sont lus. Un payload v7
    # d'AVGO ne porte aucun administrateur.
    #
    # v9 (D176) : un ratio mal lu est relu dans le texte. Un payload v8 de C
    # sert 17 au lieu de 1 309.
    #
    # v10 (D177) : la fin d'un intitulé n'est plus servie comme une personne.
    # Un payload v9 de PGR nomme un dirigeant « Claims ».
    #
    # v11 (D178) : une année décalée ne fait plus perdre la ligne. Un payload
    # v10 de TMDX n'a aucune rémunération 2025.
    #
    # v12 (D179) : « Restricted Stock Units » est lue. Un payload v11 de CAT ne
    # porte aucune action d'administrateur.
    #
    # v13 (D180) : un ratio tronqué est relu entier. Un payload v12 de HOOD
    # sert 5 au lieu de 15,5.
    #
    # v14 (D181) : les intitulés collés aux noms sont coupés. Un payload v13 de
    # NTRS porte une paie au nom d'un collègue.
    #
    # v15 (D182) : une case vide ne recopie plus sa voisine. Un payload v14 de KR
    # sert en prime le montant des actions.
    #
    # v16 (D183) : les exercices antérieurs de JPM et le tableau d'IQV sont lus.
    # Un payload v15 de JPM sert le directeur général sans aucun montant.
    #
    # v17 (D184) : « Stock Options » est lue. Un payload v16 d'UTHR ne porte
    # aucune option d'administrateur.
    #
    # v18 (D185) : « Exec VP », les parenthèses et « III » collés. Un payload v17
    # d'AR sert « Michael N. Kennedy (Chief » comme un nom.
    #
    # v19 (D186) : la seconde ligne d'en-tête de BRK-B est replacée. Un payload
    # v18 sert les 100 000 $ de salaire en prime.
    #
    # v20 (D187) : « SEVP », « Corporate », « CCO »… ne sont plus des noms. Un
    # payload v19 de FHN sert quatre paies sous le nom du directeur général.
    #
    # v21 (D188) : un tableau de paie loin de sa première mention est lu. Un
    # payload v20 d'UTHR ou d'EOG le sert vide.
    #
    # v22 (D189) : les exercices antérieurs sans case de nom sont lus, et un
    # salaire n'est plus lu comme une année. Un payload v21 d'AM sert 2000.
    #
    # v23 (D190) : des intitulés ne sont plus servis comme des personnes (WSBC,
    # PARR, RNST…). Un payload v22 de WSBC sert « Sr. ».
    #
    # v25 (D192) : un en-tête « FiscalYear » est l'année. Un payload v24 de TTAN
    # ne sert aucun dirigeant.
    #
    # v26 (D193) : la paie d'un dirigeant n'est plus servie sous le nom d'un
    # autre (FELE), ni une période de transition comme un exercice (SPHR).
    #
    # v27 (D196) : des exercices empilés dans une case ne font plus un seul
    # montant. Un payload v26 de DNOW sert un salaire à 999 millions de milliards.
    #
    # v28 (D194) : une fonction n'est plus servie comme une personne ni collée
    # au nom. Un payload v27 de DNOW sert « Raymond Chang VP ».
    #
    # v29 (D195-1) : « Salary1 » est le salaire, et « Total Without Change in
    # Pension Value » n'est plus servi en retraite. Un payload v28 de CAT le sert.
    #
    # v30 (D195-2) : « SARs Awards » et « Stock-based Awards » sont lus, « Total
    # as Adjusted » n'est plus le total. Un payload v29 de CSCO n'a aucune ligne.
    #
    # v31 (D194-2) : le nom écrit sous le dernier exercice tient sa ligne. Un
    # payload v30 de TIPT donne à chaque dirigeant la paie 2025 du suivant.
    #
    # v32 (D197-1) : le poste écrit dans sa colonne, ou « SEVP », n'est plus une
    # personne. Un payload v31 de APLE donne quatre paies à « Investments ».
    #
    # v33 (D198) : « Share Awards », « RSU Awards »… sont les actions. Un payload
    # v32 de APLE ou de WTW les sert à `null`.
    #
    # v34 (D195-3) : des actions publiées sur plusieurs colonnes sont lues
    # entières. Un payload v33 de GS ou de MRK n'a aucun dirigeant.
    #
    # v35 (D202) : une médiane égale au total d'un dirigeant sort à `null`.
    # Un payload v34 de TIPT sert la paie de Barnes comme salaire médian.
    #
    # v36 (D201) : le tableau de paie est servi quand un autre était lu à sa
    # place. Un payload v35 de CRUS ou de NRG n'a aucun dirigeant.
    #
    # v37 (D200) : une paie publiée en milliers est servie en dollars. Un payload
    # v36 d'ENTX ou d'EPRT la sert mille fois trop petite.
    #
    # v38 (D204) : de deux colonnes « Total … », la paie est celle qui vaut la
    # somme. Un payload v37 de HGV sert un nombre d'actions, celui d'ES un ajusté.
    #
    # v39 (D206) : une répétition, ou la moyenne des autres dirigeants, n'est
    # plus un second directeur général. Un payload v38 d'ENTX ou de ZBRA en
    # compte deux ou trois, et laisse l'année sans montant.
    #
    # v40 (D207) : une recommandation du conseil est une phrase du conseil. Un
    # payload v39 de GME sert « AGAINST » sur ses cinq résolutions.
    #
    # v41 (D199) : une colonne intitulée sur deux lignes d'en-tête est lue. Un
    # payload v40 de ZBRA sert les actions de ses administrateurs à `null`.
    #
    # v42 (D205) : des exercices empilés à une décimale, ou « N/A », sont lus. Un
    # payload v41 de WU sert cinq dirigeants sans aucun montant.
    #
    # v43 (D197-2) : un nom mal coupé ne porte plus la paie d'un autre. Un payload
    # v42 de SSB sert celle du directeur financier sous le nom du directeur général.
    #
    # v44 (D203) : un tableau de paie mal intitulé est lu. Un payload v43 de PEP
    # ne sert aucun dirigeant.
    #
    # v45 (D211) : un poste ou la moitié d'un nom ne porte plus une paie. Un payload
    # v44 d'UG sert « Production Manager » à la place de Peter A. Hiltunen.
    #
    # v46 (D208) : les actions intitulées « RSUs » ou « Fees Paid in Stock » sont lues.
    # Un payload v45 d'ULH sert des honoraires payés en actions comme du numéraire.
    #
    # v47 (D210) : le tableau des administrateurs est reconnu à son en-tête. Un payload
    # v46 de WU ou de KO n'en sert aucun.
    #
    # v48 (D208-2) : « Equity Awards » sort dans `equity_awards`. Un payload v47 n'a pas
    # ce champ, et laisse ORI ou BRKR sous leur total sans le dire.
    #
    # v49 (D212-2) : l'avis du conseil est attribué au numéro qu'il vise. Un payload v48
    # de KO sert « AGAINST » sur la ratification de ses propres auditeurs.
    #
    # v50 (D213) : la médiane publiée est lue, ou son absence est nommée. Un payload
    # v49 de TMDX sert un ratio de 86 sans médiane ni raison.
    #
    # v51 (D215) : « 1:12 » n'est plus lu « 1: 1 ». Un payload v50 de DASH sert un
    # ratio de 1 et retire la médiane juste.
    #
    # v52 (D210-2) : les administrateurs de PG, PPG, FDX ou TKO sortent. Un payload v51
    # n'en sert aucun.
    #
    # v53 (D212-3) : la liste des résolutions suit leur numérotation. Un payload v52 de
    # NEM n'en sert aucune, et KO saute la n° 7.
    #
    # v54 (D212-4) : une phrase du mode d'emploi n'est plus un intitulé. Un payload v53 de
    # MPWR sert « A broker non-vote occurs… » pour l'élection des administrateurs.
    #
    # v55 (D212-6) : « ELECTION OF DIRECTORS (Proposal 1) » est un titre. Un payload v54 de
    # CHDN ne sert qu'une résolution sur trois.
    #
    # v56 (D203-2) : « BaseSalary » est un salaire, une ligne glissée est lue. Un payload
    # v55 de CHDN sert quinze paies sans salaire, NWL ou HQY aucune paie.
    #
    # v57 (D203-4) : une ligne payée omise fait relire le tableau. Un payload v56 de EL
    # ne sert que le dernier exercice de chaque dirigeant.
    #
    # v58 (D203-3) : l'exercice écrit dans la colonne du nom est lu. Un payload v57 de
    # HD, IBM ou LMT ne sert aucun dirigeant.
    #
    # v59 (D210-5) : un nombre de titres n'est plus un montant. Un payload v58 de ATOS ou
    # VTVT sert les options détenues par ses administrateurs comme des dollars.
    #
    # v60 (D216) : un montant n'est plus servi sous l'intitulé d'à côté. Un payload v59 de
    # CINF sert 40 027 $ de paie totale pour 5 943 492 $.
    #
    # v61 (D212-7) : « ELECTION OF DIRECTORS (ITEM 1 ON THE PROXY CARD) » est un titre. Un
    # payload v60 de HD sert trois résolutions sur douze.
    #
    # v62 (D212-8) : un vote de fréquence n'a ni « pour » ni « contre ». Un payload v61 de
    # PBF sert « pour » à qui demande tous les combien d'années voter.
    #
    # v63 (D212-9) : « recommends that the stockholders vote FOR » est un avis. Un payload
    # v62 de CHDN ou de HD sert `null` là où le conseil dit « pour ».
    #
    # v64 (D203-5) : les lignes de paie non lues sont comptées. Un payload v63 de HWM en
    # sert quinze sur seize sans le dire.
    #
    # v65 (D203-6) : une ligne est prouvée par ce que l'émetteur imprime. Un payload v64
    # d'ABT sert six lignes de paie sur seize, sans total ; celui de PHM, aucune.
    #
    # v66 (D203-7) : des actions ne sont plus servies en prime. Un payload v65 de CERT sert
    # 1 799 603 $ de prime pour une case vide ; celui de PWP, 3 636 553 $ pour 1 000 000 $.
    #
    # v67 (D203-8) : deux colonnes d'actions sont réunies. Un payload v66 d'UEIC sert
    # 66 085 $ d'actions pour 185 505 $ ; celui de PTRN, un total sous « actions ».
    #
    # v68 (D203-9) : les sous-colonnes d'un intitulé commun sont réunies. Un payload v67 de FANG
    # ne sert aucun dirigeant ; celui de WS, 1 805 347 $ d'intéressement pour 3 005 347 $.
    #
    # v70 (D208-5) : deux colonnes de jetons sont réunies. Un payload v69 de JBHT sert 201 465 $
    # d'actions comme du numéraire ; celui de Citigroup, aucun jeton.
    #
    # v71 (D210-6) : un tableau sous ses totaux est relu par groupes de colonnes. Un payload
    # v70 de SCHW ne sert les jetons d'aucun de ses quatorze administrateurs.
    #
    # v72 (D210-7) : chaque tableau de paie porte `rows_off_total`. Un payload v71 de PODD ne dit
    # pas que les cases de Huffines (14 443 + 149 306) dépassent son total publié (149 306).
    #
    # v73 (D203-10) : un en-tête de paie peut tenir onze lignes. Un payload v72 de LHX ne sert
    # aucun dirigeant (Kubasik 2025 : 25 617 590 publiés).
    #
    # v74 (D203-11) : un tableau lointain ouvert par l'exercice, ou mal additionné sur une ligne
    # par l'émetteur, est servi. Un payload v73 de VAC ou d'OFIX ne sert aucun dirigeant.
    #
    # v75 (D203-12) : un tableau de cibles sans exercice ni total ne cache plus le tableau de
    # paie. Un payload v74 d'ALNT ne sert aucun dirigeant.
    #
    # v76 (D203-13) : un en-tête dont « Name / Year » est sous la ligne des intitulés, et la
    # colonne « Stock » nue, sont lus. Un payload v75 de NUTX ne sert aucun dirigeant.
    #
    # v77 (D203-14) : un prénom collé au nom n'est plus la suite du poste de la personne d'avant.
    # Un payload v76 de BB ne sert aucun dirigeant.
    #
    # v78 (D203-15) : une ligne que l'émetteur totalise trop haut, « RSUs » et une note devant un
    # montant ne vident plus le tableau. Un payload v77 de HCAT ou de SMR ne sert aucun dirigeant.
    #
    # v79 (D203-16) : « Salary Paid » est le salaire, les jetons d'un dirigeant ne vident plus le
    # tableau. Un payload v78 de VUZI ou d'ESCA ne sert aucun dirigeant ; CMTL y perd deux lignes inventées.
    #
    # v80 (D217) : une paie ou un rendement balisé à la mauvaise échelle sort à `null`, nommé par
    # `scale_errors`. Un payload v79 de SMR sert 33 milliards de dollars de paie.
    #
    # v81 (D218) : un rendement négatif retire les deux colonnes de rendement de la circulaire.
    # Un payload v80 de WLDN sert -15,59 comme la valeur de 100 $ investis.
    #
    # v82 (D203-17) : une colonne « Severance » rejoint « All Other Compensation ». Un payload
    # v81 d'IP ne sert aucun dirigeant.
    #
    # v83 (D203-18) : une convocation extraordinaire ne cache plus la circulaire annuelle ; elle
    # est nommée par `proxy.later_filing`. Un payload v82 de MOD est vide.
    #
    # v84 (D203-19) : un tableau titré sans le mot « Table » est lu. Un payload v83 de PCAR ou de
    # RBC ne sert aucun dirigeant.
    #
    # v85 (D219) : une ligne d'ajustement ou la ligne des autres dirigeants n'est plus un patron.
    # Un payload v84 de SOUN sert -10 054 500 $ de paie pour un dirigeant qui n'existe pas.
    #
    # v86 (D219-2) : la somme de plusieurs patrons sort de `peos` et passe dans `peos_combined`.
    # Un payload v85 de PHUN sert trois patrons en 2025, dont le total des deux autres.
    #
    # v87 (D219-3) : une personne balisée sous deux noms n'en fait plus qu'une, et un versé balisé
    # en paie publiée revient dans sa colonne. Un payload v86 de GPOR sert Reinhart deux fois.
    #
    # v88 (D219-4) : un patron balisé sous deux écritures de son nom n'est compté qu'une fois, et
    # la moyenne des autres n'en est plus un. Un payload v87 de FIS ou de RUN en sert deux.
    #
    # v89 (D219-5) : une paie balisée sous deux noms, un par tableau, n'a plus qu'un patron. Un
    # payload v88 de MQ donne à Milotich les 224 387 431 $ de Gardner.
    #
    # v90 (D219-6) : une paie balisée au jour d'un départ revient à son exercice. Un payload v89
    # de CAT sert une année « 2025-04-30 », et celui de CACC oublie Booth en 2025.
    #
    # v91 (D203-20) : un tableau de paie annoncé par une phrase, sans titre, est lu, et un tableau
    # rangé par exercice garde ses noms. Un payload v90 de PANL est vide, celui de REBN donne à
    # Stephan Kim la paie 2023 de Jay Kim.
    #
    # v92 (D203-21) : un tableau où chacun n'a que son salaire est lu, et « Other Annual
    # Compensation » aussi. Un payload v91 de CAPS, RMCO ou ZEO n'a aucun dirigeant.
    #
    # v93 (D203-23) : un montant imprimé avec un point pour virgule n'est plus divisé par mille.
    # Un payload v92 de SYBT sert 71 $ de jetons à Arvin, pour 71 400 publiés.
    #
    # v94 (D203-24) : « Retention », « Option/ Warrant Awards » et un exercice coiffé d'un titre de
    # groupe sont lus. Un payload v93 de EVFM, SURG ou BTCY n'a aucun dirigeant.
    #
    # v95 (D208-4) : un montant qu'on ne range pas est servi sous son intitulé, dans
    # `unclassified`. Un payload v94 de WOR ou PRK n'a pas le champ.
    #
    # v96 (D208-4b) : il l'est vraiment. Un payload v95 de WOR ou PRK porte le champ à `null`.
    #
    # v97 (D208-6) : sous un intitulé du règlement, il va dans sa case. Un payload v96 de NVTS
    # sert `stock_awards` à `null` et le montant dans `unclassified`.
    #
    # v98 (D203-25) : un montant négatif coupé en deux cases, « Option and Warrant Awards » et
    # « Options » seul sont lus. Un payload v97 de JAKK, VENU ou EDVA n'a aucun dirigeant.
    #
    # v99 (D220) : un bénéfice net que le rapport annuel contredit d'une puissance de dix sort
    # à `null`. Un payload v98 de JAKK en sert 38 milliards, celui d'ANET 3 511 $.
    #
    # v100 (D220-2) : une circulaire qui date tous ses exercices un an à côté reprend les dates
    # des rapports annuels. Un payload v99 d'ESTC date d'avril 2025 la paie de l'exercice 2026.
    #
    # v101 (D220-3) : la mesure choisie par la société est vérifiée aussi. Un payload v100
    # d'AMSC sert 299 milliards de chiffre d'affaires, celui de FDX 6 611 $ de résultat.
    #
    # v102 (D212-5) : une résolution numérotée « PROPOSAL IV », « ITEM II » ou « PROPOSAL NUMBER
    # TWO » est lue. Un payload v101 de KMT, THG ou LSTR n'a aucune résolution.
    #
    # v103 (D212-10) : les avis donnés en liste, et le nom du plan après « Inc. ». Un payload v102
    # de TMDX sert « Amendment to the TransMedics Group, Inc. », sans avis.
    #
    # v104 (D212-11) : les intitulés coupés ou qui débordent. Un payload v103 de RS sert
    # « Stockholder Proposal Requiring ».
    #
    # v105 (D210-8) : les administrateurs portent `unclassified`, et leur nom n'a plus d'appel de
    # note. Un payload v104 d'ARCT ne sert que les totaux, et SCHW « Brian M. Levitt6 ».
    #
    # v106 (D203-26) : l'annuelle cachée par une convocation se trouve en lisant le document quand
    # l'index ne suffit pas. Un payload v105 de BENF, PYXS ou UPXI n'a aucune paie.
    #
    # v107 (D220-4) : des exercices mille ou un million de fois à côté des autres de la même
    # circulaire sortent à `null`. Un payload v106 de HAE sert 1 317 100 $ de chiffre d'affaires.
    #
    # v108 (D212-12) : « recommends a vote in favor », « a vote to approve » sont des avis. Un
    # payload v107 de PEN sert ses résolutions 2 et 3 sans avis.
    #
    # v109 (D210-9) : des administrateurs retrouvés (MRVL, DAR, PTC) et un total faux corrigé. Un
    # payload v108 de TTI sert 135 426 $ pour la paie de Thomas Bates, qui est de 240 426 $.
    #
    # v110 (D203-27) : une lettre (FLNT) ou une convocation balisée (GOSS) ne cache plus l'annuelle.
    # Un payload v109 de FLNT n'a ni paie ni résolution.
    #
    # v111 (D220-5) : une mesure que l'en-tête de sa colonne dément sort à `null`. Un payload v110
    # de VC sert 492 $ d'EBITDA, imprimés en millions.
    #
    # v112 (D210-10) : une fonction n'est plus servie pour un administrateur. Un payload v111 de
    # GRUSF sert « Independent Director », 157 234 $ : la paie 2024 de Stephen Gledhill.
    #
    # v113 (D212-13) : un intitulé ne déborde plus sur la colonne d'à côté. Un payload v112 de TTI
    # sert « Advisory Vote to Approve Executive AUDIT COMMITTEE REPORT ».
    #
    # v114 (D203-28) : « Fiscal Year 2025 » est un exercice. Un payload v113 de MIR n'a aucun
    # dirigeant, et rien n'y dit que le tableau existe.
    #
    # v115 (D210-11) : le nom écrit au-dessus de la fonction est servi. Un payload v114 de QTI sert
    # « Director (Class II) », 129 188 $, pour Ross Taylor.
    #
    # v116 (D212-14) : un titre collé à l'avis du conseil est lu. Un payload v115 de MA sert la
    # résolution n° 2 sans intitulé, et pas la n° 4.
    _GOVERNANCE_CACHE_VERSION = "v116"

    async def get_governance(self, symbol: str) -> dict[str, Any]:
        """Gouvernance : pay ratio, pay-vs-performance, rémunérations, votes.

        Extrait du dernier proxy annuel (DEF 14A). Deux temps :

        1. **Sélection de l'accession, async et déjà cachée.** On lit
           `submissions` — que `/filings` télécharge de toute façon — et on y
           choisit le dépôt nous-mêmes. `Company.get_filings(form="DEF 14A")`
           coûterait 10,8 à 39,6 s sur JPM ; la sélection coûte 0,10 s.
        2. **Parse du seul dépôt retenu**, en thread, sous le budget SEC
           partagé et sous plafond mural.

        Cache 7 jours, et non 90 comme le suggérerait un document annuel : le
        TTL doit se caler sur la fréquence de CHANGEMENT, pas sur celle de
        publication. Les proxies se déposent en saison, de janvier à mai. Un
        JPM mis en cache le 1er mars pour 90 jours servirait son proxy 2025
        jusqu'au 30 mai alors que le 2026 paraît le 6 avril — deux mois de
        retard précisément dans la fenêtre où la donnée change. À 4,7 s de
        parse médian, un rafraîchissement hebdomadaire par ticker consulté ne
        coûte rien et ramène le retard maximal à une semaine.

        Non-US → 404 `out_of_coverage` (gate côté route, avant tout réseau).
        """
        if not os.environ.get("EDGAR_IDENTITY"):
            raise SourceUnavailableError("edgar", "EDGAR_IDENTITY absent")

        cache_key = Cache.build_key(
            "edgar",
            "governance",
            symbol.upper(),
            self._GOVERNANCE_CACHE_VERSION,
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            # Copie : le dict rendu par le cache ne se modifie pas.
            return {**cached, **await self._meeting_votes_fields(symbol, None)}

        # L'index RÉSOLU, pas celui du seul CIK de la table. C'est ce qui
        # supprime le `no_proxy_filed` faux : mesuré, les trois tickers
        # substitués n'ont aucun DEF 14A sous le CIK de la table et en ont 6, 4
        # et 16 sous le CIK déclarant. `select_proxy` lit le CIK de la LIGNE.
        submissions, cik_source = await self.get_submissions_resolved(symbol)
        # R43-1 : les votes se lisent PENDANT le parse de la circulaire, pas
        # après — 0,25 s au pire, mais rien ne doit s'ajouter aux 18 s du parse.
        votes = asyncio.ensure_future(self._meeting_votes_fields(symbol, submissions))
        try:
            result = await self._governance_from_index(
                symbol, submissions, cik_source, cache_key
            )
        except BaseException:
            votes.cancel()
            raise
        return {**result, **await votes}

    async def _governance_from_index(
        self,
        symbol: str,
        submissions: Any,
        cik_source: Any,
        cache_key: str,
    ) -> dict[str, Any]:
        """La circulaire, de l'index résolu au payload caché 7 jours."""
        kinds, all_read = await self._circular_kinds(symbol, submissions)
        selection = governance.select_proxy(submissions, kinds)

        if selection is None and not governance.has_extra_pages(submissions):
            # Aucun proxy, et rien au-delà de `recent` : l'émetteur n'en a pas
            # déposé. C'est un fait, pas une panne — 200 avec blocs vides.
            result = governance.build_payload(
                symbol, proxy=None, unavailable_reason="no_proxy_filed"
            )
            result["cik_source"] = cik_source
            await self.cache.set(cache_key, result, CACHE_TTL["governance"])
            return result

        try:
            # Plafond mural DUR : même raison que pour ownership. Ni le
            # `TIMEOUT` d'edgartools (défini mais inutilisé dans le chemin de
            # requête) ni ses tentatives (figées dans des décorateurs à
            # l'import) ne sont réglables de l'extérieur.
            result = await asyncio.wait_for(
                self._run_metered(_fetch_governance_sync, symbol.upper(), selection),
                timeout=GOVERNANCE_HARD_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "edgar governance %s : plafond de %.0f s atteint",
                symbol,
                GOVERNANCE_HARD_TIMEOUT_SECONDS,
            )
            raise SourceUnavailableError("edgar", "governance timeout")
        except TickerNotFoundError:
            raise
        except SourceUnavailableError:
            raise
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "edgar governance %s failed: %s: %s",
                symbol,
                type(e).__name__,
                e,
                exc_info=True,
            )
            raise SourceUnavailableError(
                "edgar", f"governance failed: {type(e).__name__}"
            )

        result["cik_source"] = cik_source
        checked = await self._check_against_reports(
            symbol, result, (selection or {}).get("cik") or (cik_source or {}).get("cik")
        )
        if checked and all_read:
            await self.cache.set(cache_key, result, CACHE_TTL["governance"])
        return result

    async def _circular_kinds(
        self, symbol: str, submissions: Any
    ) -> tuple[dict[str, str | None], bool]:
        """D203-26 : ce que sont les circulaires, quand l'index seul ne le dit pas.

        Rien n'est lu chez la plupart des titres. Sinon la dernière, puis les autres seulement
        si elle n'est pas une annuelle, jusqu'à la première annuelle. SEC muette :
        le choix de l'index reste, et False dit de ne pas cacher cette réponse sept jours.
        """
        rows = governance.circulars_to_read(submissions)
        if not rows:
            return {}, True
        chosen = governance.select_proxy(submissions)["accession_number"]
        kinds: dict[str, str | None] = {}
        try:
            self._ensure_enabled()
            assert self.client is not None
            async with asyncio.timeout(CIRCULAR_KINDS_TIMEOUT_SECONDS):
                for position, row in enumerate(rows):
                    await self.limiter.acquire()
                    resp = await self.client.get(row["document_url"])
                    if resp.status_code != 200:
                        raise SourceUnavailableError("edgar", f"HTTP {resp.status_code}")
                    text = await asyncio.to_thread(governance.document_text, resp.text)
                    kind = kinds[row["accession_number"]] = governance.circular_kind(text)
                    if position and kind == "annual":
                        break
                    if not position and kind not in governance.NOT_ANNUAL and (
                        kind is None or row["accession_number"] == chosen
                    ):
                        break
        except (SourceUnavailableError, httpx.HTTPError, OSError) as e:  # TimeoutError compris
            logger.warning(
                "edgar governance %s : circulaires non lues : %s: %s", symbol, type(e).__name__, e,
            )
            return {}, False
        return kinds, True

    async def _check_against_reports(self, symbol: str, result: dict[str, Any], cik: Any) -> bool:
        """D220, D220-3 : bénéfice net et mesure choisie, contre les rapports annuels.

        De petites lectures (`companyconcept`) plutôt que l'archive entière du titre,
        jusqu'à 7,5 Mo. SEC muette : 6 % des sociétés publient une échelle fausse, donc
        les montants non vérifiés sortent à `null`, `degraded_fields` les nomme, et False
        dit de ne pas cacher cette réponse sept jours.
        """
        block = result.get("pay_vs_performance") or {}
        years = block.get("years") or []
        checked = [
            column for column in ("net_income", "company_selected_measure_value")
            if any(year.get(column) for year in years)
        ]
        if not checked:
            return True
        concepts = governance.NET_INCOME_CONCEPTS
        if "company_selected_measure_value" in checked:
            concepts += governance.MEASURE_CONCEPTS

        async def read(concept: str) -> list[dict[str, Any]]:
            url = (
                f"{SEC_EDGAR_DATA_URL}/api/xbrl/companyconcept/"
                f"CIK{str(cik).zfill(10)}/us-gaap/{concept}.json"
            )
            try:
                body = await self._get(
                    url, "companyconcept", f"{cik}:{concept}", "governance", skip_cache=True
                )
            except TickerNotFoundError:
                return []  # concept jamais balisé par cette société
            return (body.get("units") or {}).get("USD") or []

        try:
            found = await asyncio.gather(*map(read, concepts))
        except (SourceUnavailableError, RateLimitError, DataIncompleteError) as e:
            logger.warning(
                "edgar governance %s : %s non vérifiés : %s: %s",
                symbol, ", ".join(checked), type(e).__name__, e,
            )
            block["years"] = [{**year, **dict.fromkeys(checked)} for year in years]
            result["counters"]["degraded_fields"] += checked
            return False
        reports = {c: governance.reported_by_year(facts) for c, facts in zip(concepts, found)}
        block["years"] = governance.withhold_against_reports(years, reports)
        return True

    # Version de FORME du bloc de votes caché. v1 = R43-1.
    # v2 (D212) : un bloc v1 peut porter un pourcentage comme nombre de voix (KO).
    # v3 (D214) : un bloc v2 peut manquer des tableaux entiers (C, SHOP, SBUX).
    _MEETING_VOTES_CACHE_VERSION = "v3"

    async def _meeting_votes_fields(
        self, symbol: str, submissions: Any
    ) -> dict[str, Any]:
        """`meeting_votes` et sa raison d'absence ; ne lève jamais (R43-1).

        Les votes ne vivent PAS dans le payload de la circulaire caché 7 jours :
        un 8-K 5.07 paraît quelques jours APRÈS l'assemblée, donc après la
        circulaire, et le cacher avec elle le ferait attendre une semaine. Ils
        se cachent à part, par numéro d'accès, 30 jours — un dépôt publié ne
        change plus. Une panne de la SEC coûte le bloc (`source_unavailable`),
        jamais la gouvernance, et ne se cache pas.
        """
        try:
            block, reason = await asyncio.wait_for(
                self._read_meeting_votes(symbol, submissions),
                timeout=MEETING_VOTES_HARD_TIMEOUT_SECONDS,
            )
        except asyncio.CancelledError:
            raise
        except (
            asyncio.TimeoutError,
            SourceUnavailableError,
            RateLimitError,
            TickerNotFoundError,
            DataIncompleteError,
            httpx.HTTPError,
            OSError,
        ) as e:
            logger.warning(
                "edgar meeting_votes %s : SEC indisponible : %s: %s",
                symbol, type(e).__name__, e,
            )
            block, reason = None, meeting_votes.REASON_SOURCE
        except Exception as e:  # noqa: BLE001 - nommée, jamais avalée
            logger.warning(
                "edgar meeting_votes %s : document illisible : %s: %s",
                symbol, type(e).__name__, e, exc_info=True,
            )
            block, reason = None, meeting_votes.REASON_UNREADABLE
        return {"meeting_votes": block, "meeting_votes_unavailable_reason": reason}

    async def _read_meeting_votes(
        self, symbol: str, submissions: Any
    ) -> tuple[dict[str, Any] | None, str | None]:
        if submissions is None:
            submissions, _ = await self.get_submissions_resolved(symbol)
        selection, reason = meeting_votes.select_filing(submissions)
        if selection is None:
            return None, reason
        cache_key = Cache.build_key(
            "edgar",
            "meeting_votes",
            selection["accession_number"],
            self._MEETING_VOTES_CACHE_VERSION,
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached["block"], cached["reason"]

        self._ensure_enabled()
        assert self.client is not None
        await self.limiter.acquire()
        resp = await self.client.get(selection["document_url"])
        if resp.status_code != 200:
            raise SourceUnavailableError("edgar", f"HTTP {resp.status_code}")
        parsed = await asyncio.to_thread(meeting_votes.parse_document, resp.text)
        block, reason = meeting_votes.build_block(selection, parsed)
        if reason in meeting_votes.CACHEABLE_REASONS:
            await self.cache.set(
                cache_key, {"block": block, "reason": reason},
                CACHE_TTL["earnings_document"],
            )
        return block, reason

    # Version de FORME du document de résultats caché. v1 = le payload servi
    # (13-2b). v2 = la LECTURE (texte entier et source), d'où chaque partie
    # se découpe à la requête (13-2c) : le payload v1 d'un communiqué d'EOG
    # n'avait plus de texte à couper.
    _EARNINGS_DOCUMENT_CACHE_VERSION = "v2"

    async def get_earnings_document(
        self,
        symbol: str,
        report: dict[str, Any],
        document: str,
        fallback_cik: Any,
        part: int = 1,
    ) -> dict[str, Any]:
        """Une partie d'UN document de résultats d'un rapport apparié (13-2b, 13-2c).

        `report` est une ligne de `earnings_documents.pair_reports`, déjà
        choisie par la route sur l'index RÉSOLU : aucune recherche d'accession
        ici. `document` vaut `release` (la pièce du 8-K apparié) ou `mdna`.

        Cache 30 jours par accession et document : un dépôt EDGAR ne change
        plus une fois publié. C'est le texte ENTIER qui se cache — 370 014
        octets au plus mesurés (le 10-K d'EOG), sous la borne de 1 Mo par
        entrée du lot 10c-1b — pour que chaque partie se serve sans relire la
        SEC. Seules les lectures qui tiennent au document se cachent
        (`CACHEABLE_REASONS`) ; une exception d'`edgartools` non.
        """
        if not os.environ.get("EDGAR_IDENTITY"):
            raise SourceUnavailableError("edgar", "EDGAR_IDENTITY absent")

        cache_key = Cache.build_key(
            "edgar",
            "earnings_document",
            f"{report['accession_number']}:{document}",
            self._EARNINGS_DOCUMENT_CACHE_VERSION,
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return earnings_documents.document_payload(report, document, part=part, **cached)

        try:
            read = await asyncio.wait_for(
                self._run_metered(
                    _fetch_earnings_document_sync,
                    symbol.upper(),
                    report,
                    document,
                    fallback_cik,
                ),
                timeout=EARNINGS_DOCUMENT_HARD_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "edgar earnings_document %s %s : plafond de %.0f s atteint",
                symbol,
                report["accession_number"],
                EARNINGS_DOCUMENT_HARD_TIMEOUT_SECONDS,
            )
            raise SourceUnavailableError("edgar", "earnings_document timeout")
        except EARNINGS_NETWORK_ERRORS as e:
            # Panne réseau ou refus de la SEC : un 503, jamais un document
            # « illisible » — c'est la leçon de la première lecture de 13-1,
            # qui avait figé une panne DNS en 120 documents illisibles.
            raise SourceUnavailableError(
                "edgar", f"earnings_document failed: {type(e).__name__}"
            )
        except SubmissionNotServedError:
            # D92 : même famille — la SEC n'a pas servi la soumission, rien
            # n'est caché, la relecture suivante la retrouve.
            raise SourceUnavailableError(
                "edgar", "earnings_document: submission not served"
            )

        if read.get("unavailable_reason") in earnings_documents.CACHEABLE_REASONS:
            await self.cache.set(cache_key, read, CACHE_TTL["earnings_document"])
        return earnings_documents.document_payload(report, document, part=part, **read)

    # Version de FORME de la lecture de l'auditeur cachée. v1 = R12-1.
    _AUDITOR_FACTS_CACHE_VERSION = "v1"

    async def get_auditor_facts(
        self, symbol: str, report: dict[str, Any]
    ) -> dict[str, Any]:
        """Les faits `dei` de l'auditeur d'UN rapport annuel, tels que déposés (R12-1).

        `report` vient de `auditor.select_annual_report`, sur l'index RÉSOLU :
        aucune recherche d'accession ici, et le CIK est celui de la ligne.
        Rend `{"facts": [...]}`, ou `{"unavailable_reason": ...}` quand le
        rapport n'a pas de XBRL ou ne se lit pas.

        Cache 30 jours par accession : un dépôt publié ne change plus. Seule la
        lecture faite (`facts`) et l'absence de XBRL se cachent ; une
        exception d'`edgartools` sur le rapport non, une panne réseau sort en
        `SourceUnavailableError`.
        """
        if not os.environ.get("EDGAR_IDENTITY"):
            raise SourceUnavailableError("edgar", "EDGAR_IDENTITY absent")

        cache_key = Cache.build_key(
            "edgar",
            "auditor_facts",
            report["accession_number"],
            self._AUDITOR_FACTS_CACHE_VERSION,
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            read = await asyncio.wait_for(
                self._run_metered(_fetch_auditor_facts_sync, symbol.upper(), report),
                timeout=AUDITOR_HARD_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "edgar auditor %s %s : plafond de %.0f s atteint",
                symbol,
                report["accession_number"],
                AUDITOR_HARD_TIMEOUT_SECONDS,
            )
            raise SourceUnavailableError("edgar", "auditor timeout")
        except EARNINGS_NETWORK_ERRORS as e:
            raise SourceUnavailableError("edgar", f"auditor failed: {type(e).__name__}")

        if read.get("unavailable_reason") in (None, auditor.REASON_NO_XBRL):
            await self.cache.set(cache_key, read, CACHE_TTL["auditor_facts"])
        return read

    # Version de FORME du jeu d'alertes caché. v1 = première version.
    #
    # À bumper dès qu'un TYPE entre ou sort de `filing_alerts.ALERT_TYPES`, ou
    # qu'une étiquette change : ce sont exactement les changements que le
    # schéma ne trahit pas. Sans bump, un type ajouté resterait invisible sur
    # tout ticker déjà chaud, et l'appelant lirait « aucune alerte de ce type »
    # là où il faut lire « ce type n'existait pas quand l'entrée a été écrite ».
    #
    # v2 : les alertes sont extraites de l'index RÉSOLU, et le jeu caché porte
    # `cik_source`. Le contenu change là où la table pointe une entité vide —
    # mesuré : `XOM` passe de 3 à **30** alertes, `CLBK` de 6 à 19, `DMRC` de 6
    # à **58**. Sans bump, ces 55 alertes réelles seraient restées invisibles
    # pendant les 6 h du TTL, et l'appelant aurait lu « aucune alerte » là où il
    # faut lire « aucune alerte sous la holding ».
    #
    # v3 (D89) : seize types 8-K de plus (2.05 chez `ARDX` donnait 0 alerte).
    _FILING_ALERTS_CACHE_VERSION = "v3"

    async def get_filing_alerts(self, symbol: str) -> dict[str, Any]:
        """Jeu COMPLET d'alertes de dépôt, sans fenêtre. Zéro appel de plus.

        L'index `submissions` est déjà téléchargé et caché 24 h par `/filings`
        et par `/ownership-filings` : dans le cas nominal cette méthode ne
        coûte **aucun appel réseau supplémentaire**, seulement une lecture de
        cache et un parcours pur.

        **La fenêtre n'est PAS appliquée ici, et ce n'est pas un oubli.** Le
        jeu complet est caché, la fenêtre est appliquée à la sortie par
        `filing_alerts.build_payload` — même arbitrage que `/analyst-actions` :
        `months` et `limit` n'entrent pas dans la clé, donc élargir la fenêtre
        ne relit rien et ne recalcule rien.

        Cache dédié 6 h, sous sa propre version de forme. Le TTL est
        volontairement plus court que les 24 h de l'index qui l'alimente : deux
        caches superposés multiplient leurs retards, et un avis de dépôt tardif
        est précisément la donnée qu'on ne veut pas voir avec deux jours de
        décalage (cf. le commentaire de `CACHE_TTL["filing_alerts"]`).

        Non-US → 404 `out_of_coverage` (gate côté route, avant tout réseau).
        """
        cache_key = Cache.build_key(
            "edgar",
            "filing_alerts",
            symbol.upper(),
            self._FILING_ALERTS_CACHE_VERSION,
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        submissions, cik_source = await self.get_submissions_resolved(symbol)
        extracted = filing_alerts.extract_alerts(submissions)
        # `cik_source` voyage AVEC le jeu caché : la fenêtre est appliquée après
        # le cache, donc la provenance doit survivre au cache pour arriver dans
        # le payload. Mesuré à 0,6-0,7 ms de CPU sur l'index fusionné.
        extracted["cik_source"] = cik_source
        await self.cache.set(cache_key, extracted, CACHE_TTL["filing_alerts"])
        return extracted

    async def _run_metered(self, fn: Any, *args: Any) -> Any:
        """Exécute un bloc edgartools en thread, sous le budget SEC partagé.

        edgartools est synchrone et émet ses requêtes lui-même ; on ne peut pas
        les intercepter sans monkey-patcher ses internes. `fn` reçoit donc le
        limiteur en dernier argument et réclame une autorisation avant chaque
        appel réseau qu'il déclenche — même budget que le client httpx.
        """
        return await asyncio.to_thread(fn, *args, self.limiter)


def _fetch_auditor_facts_sync(
    symbol: str, report: dict[str, Any], limiter: RateLimiter
) -> dict[str, Any]:
    """Bloc synchrone : les faits des quatre éléments `dei` de l'auditeur.

    Même lecture que la sonde de R12-0 (`scripts/measure_auditeur.py`) : tous
    les faits de l'instance, jamais `AuditorInfo`. Une erreur réseau remonte ;
    une autre exception d'`edgartools` est nommée (`report_unreadable`).
    """
    from edgar import Filing  # import local : pas d'edgartools au boot.

    try:
        limiter.acquire_sync()
        filing = Filing(
            cik=int(str(report["cik"])),
            company=symbol,
            form=report["form"],
            filing_date=report["filing_date"],
            accession_no=report["accession_number"],
        )
        limiter.acquire_sync()
        xbrl = filing.xbrl()
        if xbrl is None:
            return {"unavailable_reason": auditor.REASON_NO_XBRL}
        facts = []
        for f in xbrl.parser.facts.values():
            prefix, _, local = str(f.element_id).replace("_", ":", 1).partition(":")
            if prefix == "dei" and local in auditor.ELEMENTS:
                facts.append({"element": local, "value": f.value, "context": f.context_ref})
        return {"facts": facts}
    except EARNINGS_NETWORK_ERRORS:
        raise
    except Exception as e:  # noqa: BLE001 — nommée dans le bloc, jamais avalée
        logger.warning(
            "edgar auditor %s %s illisible : %s: %s",
            symbol,
            report["accession_number"],
            type(e).__name__,
            e,
        )
        return {"unavailable_reason": auditor.REASON_UNREADABLE, "error_class": type(e).__name__}


def _fetch_earnings_document_sync(
    symbol: str,
    report: dict[str, Any],
    document: str,
    fallback_cik: Any,
    limiter: RateLimiter,
) -> dict[str, Any]:
    """Bloc synchrone : lit le communiqué ou le MD&A d'un rapport apparié.

    Rend les arguments de `earnings_documents.document_payload` (hors
    `report` et `document`) ; c'est elle qui décide de ce qui est servi.

    Ce qui a été tranché par la Phase 0 de 13-1 (`resultats-texte.md`) :

    - le communiqué est la pièce que retient **`edgartools` lui-même**
      (`press_releases`) dans le 8-K apparié : 57 des 66 8-K 2.02 du panel en
      portent une, **une seule chacun**. Un 2.02 sans pièce n'est jamais servi
      comme communiqué ;
    - le MD&A est `Part I, Item 2` d'un 10-Q — jamais « Item 2 », qui rend la
      Partie II sur TTAN et MPWR — ou `management_discussion` d'un 10-K.

    `Filing` est construit sur la ligne d'index, sans recherche d'accession
    (même chemin que la gouvernance). Une exception d'`edgartools` sur le
    document est NOMMÉE (`document_unreadable` et sa classe) ; une erreur
    réseau (`EARNINGS_NETWORK_ERRORS`) remonte, pour finir en 503.
    """
    from edgar import Filing  # import local : pas d'edgartools au boot.

    if document == "release":
        source = report.get("release")
        if source is None:
            return {
                "source_document": None,
                "text": None,
                "unavailable_reason": report.get("release_unavailable_reason")
                or earnings_documents.REASON_NO_RELEASE_IN_WINDOW,
            }
    else:
        source = report
    cik = source.get("cik") or fallback_cik
    source_document: dict[str, Any] = {
        "form": source["form"],
        "filing_date": source["filing_date"],
        "accession_number": source["accession_number"],
        "exhibit": None,
        "document_type": None,
        "edgar_url": governance.edgar_index_url(cik, source["accession_number"]),
    }
    try:
        filing = None
        for _ in range(SUBMISSION_READS):
            limiter.acquire_sync()
            candidate = Filing(
                cik=int(str(cik)),
                company=symbol,
                form=source["form"],
                filing_date=source["filing_date"],
                accession_no=source["accession_number"],
            )
            # D92 : un en-tête SGML vide dit que la soumission `.txt` n'est
            # pas venue et qu'edgartools 5.49 s'est rabattu sur la page
            # d'index (`FilingSGML.from_homepage`) ; ce qui s'y découpe ou
            # non ne dit rien du document.
            if candidate.sgml().header.text:
                filing = candidate
                break
        if filing is None:
            raise SubmissionNotServedError(source["accession_number"])
        limiter.acquire_sync()
        obj = filing.obj()
        if document == "mdna":
            if source["form"] == "10-Q":
                try:
                    text = obj["Part I, Item 2"]
                except KeyError:
                    text = None
            else:
                text = obj.management_discussion
            return {"source_document": source_document, "text": text}
        releases = obj.press_releases
        if releases is None or len(releases) == 0:
            return {
                "source_document": source_document,
                "text": None,
                "unavailable_reason": earnings_documents.REASON_NO_RELEASE_EXHIBIT,
            }
        exhibit = releases[0]
        limiter.acquire_sync()
        text = exhibit.text()
        source_document["exhibit"] = exhibit.document
        source_document["document_type"] = exhibit.attachment.document_type
        return {"source_document": source_document, "text": text}
    except (*EARNINGS_NETWORK_ERRORS, SubmissionNotServedError):
        raise
    except Exception as e:  # noqa: BLE001 — nommée dans le payload, jamais avalée
        logger.warning(
            "edgar earnings_document %s %s illisible : %s: %s",
            symbol,
            source["accession_number"],
            type(e).__name__,
            e,
        )
        return {
            "source_document": source_document,
            "text": None,
            "unavailable_reason": earnings_documents.REASON_DOCUMENT_UNREADABLE,
            "error_class": type(e).__name__,
        }


def _is_company_not_found(exc: BaseException) -> bool:
    """Vrai si l'exception edgartools signifie « ce ticker n'existe pas ».

    Test par nom de classe sur la MRO plutôt que par import : le chemin
    d'import de `CompanyNotFoundError` a bougé entre versions d'edgartools, et
    `requirements.txt` n'épingle qu'un `~=5.36`.
    """
    return any(
        klass.__name__ in ("CompanyNotFoundError", "NoCompanyFactsFound")
        for klass in type(exc).__mro__
    )


def _filing_date(filing: Any) -> date | None:
    """Date de dépôt d'un filing edgartools, None si illisible."""
    raw = getattr(filing, "filing_date", None)
    if raw is None:
        return None
    if isinstance(raw, date):
        return raw
    try:
        return date.fromisoformat(str(raw)[:10])
    except (ValueError, TypeError):
        return None


def _fetch_smart_money_sync(
    symbol: str,
    window_days: int,
    max_filings: int,
    market_cap: float | None,
    limiter: RateLimiter,
) -> dict[str, Any]:
    """Bloc synchrone exécuté en thread : filtre date métadonnées + cap + extraction.

    Chaque appel edgartools susceptible de taper le réseau est précédé d'un
    `limiter.acquire_sync()` : c'est ce qui fait entrer ce chemin dans le même
    budget que le client httpx.
    """
    from edgar import Company  # import local : ne charge pas edgartools au boot.

    today = date.today()

    limiter.acquire_sync()
    try:
        company = Company(symbol)
    except Exception as e:  # noqa: BLE001
        if _is_company_not_found(e):
            # Aligne le comportement sur le chemin httpx (mapping CIK) : ticker
            # inconnu => 404, pas 503.
            raise TickerNotFoundError()
        raise

    cutoff = (today - timedelta(days=window_days)).isoformat()
    # Filtre date AU NIVEAU MÉTADONNÉES (pyarrow), pas de .obj() ici. Format
    # documenté dans edgar/dates.py : "YYYY-MM-DD:" = range ouvert à droite.
    limiter.acquire_sync()
    filings = company.get_filings(form="4", filing_date=f"{cutoff}:")
    if filings is None:
        raise SourceUnavailableError("edgar", "get_filings returned None")

    # Tri DESC, et il est fait ICI parce qu'il ne l'était PAS.
    #
    # Le code appelait `filings.sort_by([("filing_date", "descending")])` dans
    # un try/except. Mesuré sur edgartools 5.49 : `EntityFilings` **n'expose
    # aucune méthode de tri** (`hasattr(f, "sort_by")` est False), donc cet
    # appel levait `AttributeError` à CHAQUE requête et était avalé en
    # `logger.debug`. Le cap gardait quand même les dépôts les plus récents,
    # parce que l'ordre natif de la sélection est déjà décroissant (vérifié
    # sur CRWD : 138 dépôts, dates strictement décroissantes) — par chance, et
    # non par garantie. Si cet ordre natif changeait, le cap aurait gardé les
    # plus ANCIENS sans que rien ne le dise.
    #
    # On trie donc la liste nous-mêmes, sur des métadonnées déjà en main :
    # aucun appel réseau, et la garantie devient réelle. Le tri précède le cap,
    # sinon il ne sert à rien.
    filings_all = list(filings)
    filings_all.sort(key=lambda f: (_filing_date(f) or date.min), reverse=True)

    total_in_window = len(filings_all)
    window_truncated = total_in_window > max_filings
    filings_list = filings_all[:max_filings]

    if not filings_list:
        empty_signal = compute_smart_money_signal(
            [],
            filings_count=0,
            filings_failed=0,
            window_truncated=False,
            window_days_requested=window_days,
            window_days_effective=window_days,
            market_cap=market_cap,
        )
        return {"transactions": [], "signal": empty_signal}

    # Fenêtre RÉELLEMENT couverte : quand le cap tronque, on n'a regardé que les
    # `max_filings` dépôts les plus récents, donc la fenêtre s'arrête au plus
    # ancien d'entre eux — pas à `window_days`. Le payload doit dire cette
    # fenêtre-là, sans quoi il laisse croire que la demande a été honorée.
    filing_dates = [d for d in (_filing_date(f) for f in filings_list) if d]
    if window_truncated and filing_dates:
        window_days_effective = max(0, (today - min(filing_dates)).days)
    else:
        window_days_effective = window_days

    transactions: list[dict] = []
    failed = 0
    for filing in filings_list:
        try:
            limiter.acquire_sync()
            form4 = filing.obj()
            if form4 is None:
                failed += 1
                continue
            insider = getattr(form4, "insider_name", None) or None
            rows = extract_market_transactions(form4, insider)
            if rows:
                # `filing.xml()` relit le dépôt que `.obj()` vient de charger.
                try:
                    rows = form4_declarations(rows, filing.xml(), _accession(filing))
                except Exception as e:  # noqa: BLE001 — les lignes restent servies
                    logger.warning(
                        "edgar form4.xml() failed for %s: %s: %s",
                        symbol,
                        type(e).__name__,
                        e,
                    )
            transactions.extend(rows)
        except Exception as e:  # noqa: BLE001
            failed += 1
            logger.warning(
                "edgar form4.obj() failed for %s: %s: %s",
                symbol,
                type(e).__name__,
                e,
            )

    if failed == len(filings_list):
        logger.warning(
            "edgar smart_money %s : %d/%d Form 4 illisibles",
            symbol,
            failed,
            len(filings_list),
        )
        raise SourceUnavailableError(
            "edgar", f"All {failed} Form 4 filings failed to parse for {symbol}"
        )

    transactions, zero_share_excluded = split_zero_share_transactions(transactions)
    transactions = mark_purchases_beside_plan(transactions)
    transactions, plan_excluded = split_plan_purchases(transactions)
    transactions, duplicates_excluded = split_duplicate_transactions(transactions)
    signal = compute_smart_money_signal(
        transactions,
        zero_share_excluded=zero_share_excluded,
        duplicates_excluded=duplicates_excluded,
        plan_purchases_excluded=plan_excluded,
        filings_count=len(filings_list),
        filings_failed=failed,
        window_truncated=window_truncated,
        window_days_requested=window_days,
        window_days_effective=window_days_effective,
        market_cap=market_cap,
    )
    return {"transactions": transactions, "signal": signal}


# ---------------------------------------------------------------------------
# Dépôts de propriété (13D/13G + Form 144) — bloc synchrone edgartools
# ---------------------------------------------------------------------------


def _filing_url(filing: Any) -> str | None:
    """Lien EDGAR d'un dépôt. Doit TOUJOURS aboutir : c'est le dernier recours
    du lecteur quand tout le reste du parsing a échoué."""
    for attr in ("url", "homepage_url", "filing_url"):
        value = getattr(filing, attr, None)
        if value:
            return str(value)
    return None


def _accession(filing: Any) -> str | None:
    value = getattr(filing, "accession_no", None) or getattr(
        filing, "accession_number", None
    )
    return str(value) if value else None


def _fetch_ownership_sync(symbol: str, limiter: RateLimiter) -> dict[str, Any]:
    """Bloc synchrone : liste puis parse les dépôts de propriété.

    Stratégie à deux vitesses, dictée par les mesures (cf. `app/services/
    ownership.py`) :

    - dépôt **structuré** (`SCHEDULE 13*`) → `.obj()`, médiane 0,18 s, chiffres
      complets ;
    - dépôt **legacy** (`SC 13*`) → en-tête seul, 0,02 s. Jamais `.obj()` : il
      coûte jusqu'à 13 s et ne rend aucun chiffre.

    Un budget de temps mural plafonne la boucle. Passé ce budget, les dépôts
    restants sortent en lignes dégradées : la réponse est bornée par
    construction, ce qui est la seule garantie tenable sur des milliers
    d'émetteurs qu'on ne peut pas tester un par un.

    Les préavis (Form 144) sont parsés AVANT les blocs : quand le budget mord,
    c'est de la donnée ancienne et déjà dégradée qui doit céder, pas de la
    donnée fraîche et actionnable. Voir le commentaire au point d'inversion.
    """
    from edgar import Company  # import local : ne charge pas edgartools au boot.

    limiter.acquire_sync()
    try:
        company = Company(symbol)
    except Exception as e:  # noqa: BLE001
        if _is_company_not_found(e):
            raise TickerNotFoundError()
        raise

    issuer_cik = getattr(company, "cik", None)

    def _list(forms: Any, limit: int) -> list[Any]:
        limiter.acquire_sync()
        try:
            found = company.get_filings(form=forms)
            return list(found.head(limit)) if found is not None else []
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "edgar ownership %s : listing %s échoué : %s: %s",
                symbol, forms, type(e).__name__, e,
            )
            return []

    block_filings = _list(list(ownership.BLOCK_FORMS), ownership.MAX_BLOCKS)
    sale_filings = _list(ownership.FORM_144, ownership.MAX_PLANNED_SALES)

    deadline = time.monotonic() + ownership.PARSE_BUDGET_SECONDS
    parse_failed = 0
    parse_skipped = 0

    # Les préavis sont parsés EN PREMIER, volontairement.
    #
    # Quand le budget mord, il faut choisir ce qu'on sacrifie. Un Form 144
    # est de la donnée fraîche et actionnable — une vente à venir. Un bloc
    # legacy est ancien ET déjà dégradé par construction (nom seul, chiffres
    # à null). Perdre les vieux blocs pour garantir les préavis complets est
    # le bon arbitrage : mesuré, MSFT sacrifiait 13 lignes et EOG 9, toutes
    # côté préavis, alors que ce sont elles qui portent l'information.
    #
    # Les SCHEDULE 13D/G récents (structurés, 0,18 s de médiane) passent de
    # toute façon avant épuisement du budget.

    planned_sales: list[dict[str, Any]] = []
    for filing in sale_filings:
        common = {
            "notice_date": getattr(filing, "filing_date", None),
            "accession_number": _accession(filing),
            "edgar_url": _filing_url(filing),
        }
        if time.monotonic() > deadline:
            parse_skipped += 1
            planned_sales.append(
                ownership.build_planned_sale_row(
                    **common, degraded_reason="parse_budget_exhausted"
                )
            )
            continue
        try:
            limiter.acquire_sync()
            planned_sales.append(
                ownership.build_planned_sale_row(**common, notice=filing.obj())
            )
        except Exception as e:  # noqa: BLE001
            parse_failed += 1
            logger.warning(
                "edgar ownership %s : Form 144 %s illisible : %s: %s",
                symbol, common["accession_number"], type(e).__name__, e,
            )
            planned_sales.append(
                ownership.build_planned_sale_row(**common, degraded_reason="parse_failed")
            )

    # Les blocs sont traités en DEUX passes, structurés d'abord.
    #
    # Un SCHEDULE 13D/G coûte 0,18 s de médiane et porte les chiffres
    # (pourcentage du capital, pouvoirs de vote). Un SC 13* legacy coûte
    # jusqu'à 13 s et ne porte qu'un nom. Les traiter dans l'ordre de dépôt
    # laissait le budget partir dans les legacy et sacrifier précisément la
    # donnée la plus riche : mesuré à froid sur MSFT, aucun bloc sur 20 ne
    # gardait son pourcentage alors que les 2 structurés coûtaient 0,36 s en
    # tout.
    #
    # Les lignes sont réordonnées avant d'être servies : l'ordre de TRAITEMENT
    # est une optimisation interne, il ne doit pas transparaître dans le
    # payload, qui reste dans l'ordre de dépôt renvoyé par la SEC.
    # Chaque bloc sort avec les CIK des sociétés qu'il VISE, lus dans le dépôt
    # (D16) : vides quand on ne les a pas lus, ce qui ne décide rien.
    def _parse_block(filing: Any) -> tuple[dict[str, Any], list[str]]:
        nonlocal parse_failed, parse_skipped
        form = str(getattr(filing, "form", ""))
        meta = ownership.classify_form(form)
        common = {
            "form": form,
            "filed_date": getattr(filing, "filing_date", None),
            "accession_number": _accession(filing),
            "edgar_url": _filing_url(filing),
        }
        if time.monotonic() > deadline:
            parse_skipped += 1
            return ownership.build_block_row(
                **common, degraded_reason="parse_budget_exhausted"
            ), []
        try:
            if meta["era"] == ownership.ERA_STRUCTURED:
                limiter.acquire_sync()
                parsed = filing.obj()
                persons = getattr(parsed, "reporting_persons", None) or []
                subject = ownership.coerce_text(
                    getattr(getattr(parsed, "issuer_info", None), "cik", None)
                )
                if persons:
                    header_cik = None
                    if not ownership.coerce_text(getattr(persons[0], "cik", None)):
                        # Mesuré (docs/phase0/blocs-13dg.md §5.1) : 2 lignes sur
                        # 64 portaient un CIK, parce qu'edgartools le rend vide
                        # sur le déclarant d'un dépôt structuré. L'en-tête le
                        # porte, comme sur le chemin legacy. Un en-tête illisible
                        # laisse `null` : la ligne chiffrée n'est pas perdue.
                        try:
                            limiter.acquire_sync()
                            _, header_cik = ownership.pick_holder(
                                getattr(filing.header, "filers", None), issuer_cik
                            )
                        except Exception:  # noqa: BLE001
                            header_cik = None
                    return ownership.build_block_row(
                        **common, person=persons[0], holder_cik=header_cik
                    ), [subject] if subject else []
                # Structuré mais sans personne déclarante : on retombe sur
                # l'en-tête plutôt que de perdre la ligne.
            limiter.acquire_sync()
            header = filing.header
            name, cik = ownership.pick_holder(
                getattr(header, "filers", None), issuer_cik
            )
            return ownership.build_block_row(
                **common, holder=name, holder_cik=cik
            ), ownership.subject_ciks_from_header(header)
        except Exception as e:  # noqa: BLE001
            parse_failed += 1
            logger.warning(
                "edgar ownership %s : dépôt %s illisible : %s: %s",
                symbol,
                common["accession_number"],
                type(e).__name__,
                e,
            )
            return ownership.build_block_row(
                **common, degraded_reason="parse_failed"
            ), []

    def _is_structured(filing: Any) -> bool:
        era = ownership.classify_form(str(getattr(filing, "form", "")))["era"]
        return era == ownership.ERA_STRUCTURED

    structured_first = sorted(
        range(len(block_filings)),
        key=lambda i: 0 if _is_structured(block_filings[i]) else 1,
    )
    by_index = {i: _parse_block(block_filings[i]) for i in structured_first}

    # D16 : un bloc qui ne porte pas sur l'émetteur sort de `blocks` et se
    # compte. Il n'est pas « dégradé » : il est d'une autre société.
    blocks: list[dict[str, Any]] = []
    excluded: list[str] = []
    for i in range(len(block_filings)):
        row, subjects = by_index[i]
        if ownership.exclusion_reason(subjects, row.get("holder_cik"), issuer_cik):
            excluded.append(str(row.get("accession_number")))
            continue
        blocks.append(row)

    counts = {
        "blocks_returned": len(blocks),
        "blocks_available": len(block_filings),
        "blocks_excluded_not_about_issuer": len(excluded),
        "planned_sales_returned": len(planned_sales),
        "planned_sales_available": len(sale_filings),
        "parse_failed": parse_failed,
        "parse_skipped_budget": parse_skipped,
    }
    logger.info(
        "edgar ownership %s : %d blocs, %d préavis, %d illisibles, %d hors budget, "
        "%d écartés (autre société visée) %s",
        symbol, len(blocks), len(planned_sales), parse_failed, parse_skipped,
        len(excluded), excluded,
    )
    return ownership.build_payload(blocks, planned_sales, counts)


def _records(frame: Any) -> list[dict[str, Any]] | None:
    """DataFrame edgartools → liste de dicts, ou None.

    `to_dict("records")` laisse passer des `numpy.int64` / `numpy.float64` :
    la conversion monétaire de `governance.coerce_money` les absorbe, c'est
    elle qui garantit la sérialisation JSON.
    """
    if frame is None:
        return None
    try:
        if getattr(frame, "shape", (0,))[0] == 0:
            return None
        return list(frame.to_dict("records"))
    except Exception:  # noqa: BLE001
        return None


def _fetch_governance_sync(
    symbol: str, selection: dict[str, Any] | None, limiter: RateLimiter
) -> dict[str, Any]:
    """Bloc synchrone : parse le proxy retenu et met sa donnée en forme.

    `selection` vient de `governance.select_proxy`, donc de `submissions` :
    le dépôt est déjà identifié, on construit le `Filing` directement depuis
    (cik, accession) sans repasser par `Company.get_filings`. Cela évite en
    prime le détour par `efts.sec.gov`, un hôte distinct avec ses propres
    quotas, que `find(accession)` emprunte.

    `selection` à None signifie « proxy hors de la fenêtre de 12 mois de
    `recent` alors que l'émetteur déborde sur des pages supplémentaires » :
    seul cas où l'on paie le listing complet.

    Robustesse : chaque champ est lu isolément. Un champ illisible sort à
    `null`, est compté, et nommé dans `degraded_fields` — jamais une
    exception, jamais un bloc entier perdu pour une colonne. Le lien EDGAR
    survit à tout et reste le recours du lecteur.
    """
    from edgar import Company, Filing  # import local : pas d'edgartools au boot.
    from edgar.proxy import html_extractor

    governance.read_lettered_years(html_extractor)  # D203-28, sous toutes les autres
    governance.read_typed_commas(html_extractor)  # D203-23, avant toutes les autres
    governance.relax_proxy_headers(html_extractor)  # D172
    governance.read_people_names(html_extractor)  # D174
    # D195-1, après D174 (qui repart de zéro à chaque relecture) et avant D192.
    governance.read_marked_headers(html_extractor)
    governance.read_own_cells(html_extractor)  # D182, avant D175
    governance.read_offset_amounts(html_extractor)  # D175
    governance.read_rowspan_headers(html_extractor)  # D186, avant D178
    governance.read_stacked_cells(html_extractor)  # D196, avant D178
    governance.read_shifted_years(html_extractor)  # D178
    governance.read_names_below(html_extractor)  # D194-2, après D178
    governance.read_position_column(html_extractor)  # D197, après D178
    governance.read_restricted_units(html_extractor)  # D179
    governance.read_option_headers(html_extractor)  # D184
    governance.read_named_headers(html_extractor)  # D195-2
    governance.read_award_synonyms(html_extractor)  # D198
    governance.read_two_totals(html_extractor)  # D204, après D198
    governance.read_unread_titles(html_extractor)  # D203-7, après D204
    governance.read_far_table(html_extractor)  # D188, après les autres
    governance.read_stacked_headers(html_extractor)  # D191
    governance.read_glued_year(html_extractor)  # D192
    governance.read_split_awards(html_extractor)  # D195-3
    governance.read_header_lines(html_extractor)  # D199, après D195-3
    governance.read_stock_titles(html_extractor)  # D208, après D199
    governance.read_untitled_tables(html_extractor)  # D203, après D199
    governance.read_rows_under_year(html_extractor)  # D203-2, après D203
    governance.read_by_rank(html_extractor)  # D216, après D203-2
    governance.read_whole_awards(html_extractor)  # D203-8, après D216
    governance.read_grouped_columns(html_extractor)  # D203-9, après D203-8
    governance.read_plain_titles(html_extractor)  # D208-3, après D203-9
    governance.read_director_tables(html_extractor)  # D210, après toutes les autres
    governance.read_security_counts(html_extractor)  # D210-5, après D210
    governance.read_whole_fees(html_extractor)  # D208-5, après D210-5
    governance.read_boards_under_total(html_extractor)  # D210-6, après D208-5
    governance.read_last_directors(html_extractor)  # D210-9, après D210-6
    governance.read_latest_year_directors(html_extractor)  # D210-10, après D210-9
    governance.read_unsettled_awards(html_extractor)  # D208-2, relit avec toute la chaîne
    governance.read_every_proposal(html_extractor)  # D212-3, avant les avis
    governance.read_board_sentence(html_extractor)  # D207, D212-2, indépendant des tableaux

    if selection is None:
        limiter.acquire_sync()
        try:
            company = Company(symbol)
        except Exception as e:  # noqa: BLE001
            if _is_company_not_found(e):
                raise TickerNotFoundError()
            raise
        limiter.acquire_sync()
        found = company.get_filings(form=governance.PROXY_FORM)
        filing = found.latest(1) if found is not None and len(found) else None
        if filing is None:
            return governance.build_payload(
                symbol, proxy=None, unavailable_reason="no_proxy_filed"
            )
        selection = {
            "form": governance.PROXY_FORM,
            "filed_date": str(getattr(filing, "filing_date", "") or ""),
            "accession_number": _accession(filing),
            "cik": getattr(filing, "cik", None),
            "entity_name": governance.clean_text(getattr(filing, "company", None)),
        }
    else:
        limiter.acquire_sync()
        filing = Filing(
            cik=selection["cik"],
            company=selection.get("entity_name") or symbol,
            form=selection["form"],
            filing_date=selection["filed_date"],
            accession_no=selection["accession_number"],
        )

    proxy = {
        "form": selection["form"],
        "filed_date": selection["filed_date"] or None,
        "accession_number": selection["accession_number"],
        "entity_name": selection.get("entity_name"),
        "edgar_url": governance.edgar_index_url(
            selection["cik"], selection["accession_number"]
        ),
        "later_filing": selection.get("later_filing"),  # D203-18
    }

    limiter.acquire_sync()
    statement = filing.obj()

    parse_failed = 0
    degraded: list[str] = []

    def read(field: str, default: Any = None) -> Any:
        """Lit un attribut du proxy sans jamais laisser filer d'exception.

        Indispensable ici : ces accès déclenchent des téléchargements SEC
        paresseux (le document, puis les pièces XBRL `xsd`/`lab`/`pre`/`def`).
        Une pièce en 503 remonte en `httpx.HTTPStatusError` NUE depuis
        `.obj()` — constaté en mesure. Un seul champ ne doit pas emporter la
        réponse entière.
        """
        nonlocal parse_failed
        try:
            return getattr(statement, field)
        except Exception as e:  # noqa: BLE001
            parse_failed += 1
            degraded.append(field)
            logger.warning(
                "edgar governance %s : champ %s illisible : %s: %s",
                symbol, field, type(e).__name__, e,
            )
            return default

    # R42-1a et D171 : les faits `ecd:` de l'instance, dont `_facts_dataframe`
    # est mis en cache par edgartools : aucune lecture SEC de plus. Pas
    # d'instance (proxy sans XBRL) = liste vide ; instance illisible = None.
    try:
        frame = statement._facts_dataframe
        fact_records = [] if frame is None else frame.to_dict("records")
    except Exception as e:  # noqa: BLE001
        parse_failed += 1
        degraded.append("circular_facts")
        fact_records = None
        logger.warning(
            "edgar governance %s : faits de la circulaire illisibles : %s: %s",
            symbol, type(e).__name__, e,
        )
    peo_total = read("peo_total_comp")
    raw_ratio = read("ceo_pay_ratio")
    # D173 : le passage qu'edgartools a lu (texte déjà en cache, aucune lecture
    # SEC de plus). Introuvable = None, et la médiane reste telle que lue.
    ratio_section = median_section = None
    try:
        filing_text = getattr(statement, "_filing_text", None)
        if filing_text:
            from edgar.proxy.html_extractor import _find_pay_ratio_section

            plain = filing_text.replace("\xa0", " ")
            ratio_section = _find_pay_ratio_section(plain)
            if ratio_section:
                # D213 : HD et PODD publient la médiane au-delà des 3 000 caractères.
                start = plain.index(ratio_section)
                median_section = plain[start:start + governance.MEDIAN_SECTION_CHARS]
    except Exception as e:  # noqa: BLE001
        parse_failed += 1
        degraded.append("pay_ratio_section")
        logger.warning(
            "edgar governance %s : passage du pay ratio illisible : %s: %s",
            symbol, type(e).__name__, e,
        )
    comp_rows, comp_empty = governance.build_compensation_rows(
        _records(read("summary_compensation_table"))
    )
    dir_rows, dir_empty = governance.build_director_rows(
        _records(read("director_compensation_table"))
    )
    # D200, avant le pay ratio qui lit ces totaux. L'arbre est déjà en cache.
    text = spaced = tree = None
    try:
        tree = getattr(statement, "_html_tree", None)
        if tree is not None:
            text = tree.text_content()
            # D210 : sans espace entre deux cases, « 105.0200.0305.0 » cache le total.
            spaced = " ".join(tree.itertext())
    except Exception as e:  # noqa: BLE001
        parse_failed += 1
        degraded.append("amounts_unit")
        logger.warning(
            "edgar governance %s : texte de la circulaire illisible : %s: %s",
            symbol, type(e).__name__, e,
        )
    # D219-6 : une paie balisée au jour d'un départ revient d'abord à son exercice.
    peo_facts, emptied = fact_records, set()
    try:
        peo_facts, emptied = governance.settle_departures(fact_records, tree)
    except Exception as e:  # noqa: BLE001
        parse_failed += 1
        degraded.append("peos")
        logger.warning(
            "edgar governance %s : dates de départ illisibles : %s: %s",
            symbol, type(e).__name__, e,
        )
    peo_years = governance.build_peo_years(peo_facts)
    # D203-5, dans l'unité publiée elle aussi.
    not_read = None
    try:
        not_read = governance.unread_pay_rows(comp_rows, html_extractor, tree)
    except Exception as e:  # noqa: BLE001
        parse_failed += 1
        degraded.append("rows_not_read")
        logger.warning(
            "edgar governance %s : lignes de paie non comptées : %s: %s",
            symbol, type(e).__name__, e,
        )
    # D208-2, avant la conversion en dollars : l'attribution est lue dans l'unité publiée.
    unsettled: dict[bool, list[str]] = {}
    for directors, rows in ((False, comp_rows), (True, dir_rows)):
        try:
            found, titles = governance.add_unsettled_awards(
                rows, html_extractor, tree, directors)
        except Exception as e:  # noqa: BLE001
            parse_failed += 1
            degraded.append("equity_awards")
            found, titles = governance.add_unsettled_awards(
                rows, html_extractor, None, directors)
            logger.warning(
                "edgar governance %s : attributions non précisées illisibles : %s: %s",
                symbol, type(e).__name__, e,
            )
        rows[:], unsettled[directors] = found, titles
    # D208-4, dans l'unité publiée aussi, après `equity_awards` : il explique une partie des écarts.
    try:
        comp_rows = governance.add_unclassified(comp_rows, html_extractor, tree)
    except Exception as e:  # noqa: BLE001
        parse_failed += 1
        degraded.append("unclassified")
        comp_rows = governance.add_unclassified(comp_rows, html_extractor, None)
        logger.warning(
            "edgar governance %s : montants sans case illisibles : %s: %s",
            symbol, type(e).__name__, e,
        )
    try:  # D210-8 : les administrateurs aussi
        dir_rows = governance.add_unclassified(dir_rows, html_extractor, tree, directors=True)
    except Exception as e:  # noqa: BLE001
        parse_failed += 1
        degraded.append("unclassified")
        dir_rows = governance.add_unclassified(dir_rows, html_extractor, None, directors=True)
        logger.warning(
            "edgar governance %s : montants d'administrateurs sans case illisibles : %s: %s",
            symbol, type(e).__name__, e,
        )
    comp_thousands = governance.published_in_thousands(
        comp_rows, text, governance.tagged_peo_totals(peo_years)
    )
    comp_rows = governance.in_dollars(
        comp_rows, (*governance._COMPENSATION_COLUMNS, "equity_awards"),
        1000 if comp_thousands else 1,
    )
    dir_thousands = any(
        governance.published_in_thousands(dir_rows, t) for t in (text, spaced)
    )
    if dir_thousands:
        dir_rows = governance.in_dollars(
            dir_rows, (*governance._DIRECTOR_COLUMNS, "equity_awards"))
    dir_rows = governance.without_name_notes(dir_rows)
    # D219-5 : avant les témoins du pay ratio, après la conversion en dollars.
    try:
        peo_years = governance.drop_borrowed_names(peo_years, tree, comp_rows)
    except Exception as e:  # noqa: BLE001
        parse_failed += 1
        degraded.append("peos")
        logger.warning(
            "edgar governance %s : place des balises illisible : %s: %s",
            symbol, type(e).__name__, e,
        )
    # D217 : balisée mille fois trop haut, la paie témoigne au montant imprimé. Sans
    # témoin, OSW servirait son salaire médian comme la paie du dirigeant.
    by_thousand = governance.pay_tagged_by_thousand(peo_years, comp_rows)
    witnesses = governance.latest_peo_totals(peo_years)
    if by_thousand:
        witnesses = [total / 1000 for total in witnesses]
    pay_ratio = governance.build_pay_ratio(
        ratio=getattr(raw_ratio, "ratio", None),
        ceo_compensation=getattr(raw_ratio, "ceo_compensation", None),
        median_employee_compensation=getattr(
            raw_ratio, "median_employee_compensation", None
        ),
        peo_total_comp=None if by_thousand else peo_total,
        peo_totals=witnesses,
        ratio_section=ratio_section,
        executive_totals=[r["total"] for r in comp_rows if r.get("total")]
        + witnesses,
        median_section=median_section,
    )

    # Les deux tableaux se complètent : `pay_vs_performance` porte les
    # rémunérations versées et la performance, `executive_compensation` les
    # totaux. Ils sont joints sur `fiscal_year_end`.
    pvp_years = governance.build_pvp_years(
        _records(read("pay_vs_performance")),
        _records(read("executive_compensation")),
        peo_years,
        emptied,
    )
    scales: dict[str, dict[float, int]] = {}
    off_unit: set[float] = set()
    try:
        scales = governance.tagged_scales(tree)
        off_unit = governance.measures_off_printed_unit(tree)  # D220-5
    except Exception as e:  # noqa: BLE001
        parse_failed += 1
        degraded.append("scale_errors")
        logger.warning(
            "edgar governance %s : échelles des balises illisibles : %s: %s",
            symbol, type(e).__name__, e,
        )
    pvp_years = governance.withhold_misscaled(pvp_years, scales, comp_rows, by_thousand, off_unit)
    pay_vs_performance = {
        "peo_name": governance.clean_text(read("peo_name")),
        "company_selected_measure": governance.clean_text(
            read("company_selected_measure")
        ),
        "performance_measures": [
            m
            for m in (
                governance.clean_text(x) for x in (read("performance_measures") or [])
            )
            if m
        ],
        "years": pvp_years,
    }

    proposals, with_reco = governance.build_proposals(read("voting_proposals"))

    # Rien de balisé = liste vide ; instance illisible = bloc à null, nommé.
    try:
        circular = governance.build_circular_fields(governance.circular_facts(fact_records))
    except Exception as e:  # noqa: BLE001
        parse_failed += 1
        degraded.append("circular_facts")
        circular = None
        logger.warning(
            "edgar governance %s : faits de la circulaire illisibles : %s: %s",
            symbol, type(e).__name__, e,
        )

    if pay_ratio.get("degraded_reason"):
        degraded.append("ceo_compensation")
    if pay_ratio.get("median_unavailable_reason"):
        degraded.append("median_employee_compensation")
    if pay_ratio.get("ratio_unavailable_reason"):
        degraded.append("pay_ratio")

    logger.info(
        "edgar governance %s : proxy %s, %d exercices PvP, %d dirigeants, "
        "%d administrateurs, %d résolutions, %d champs illisibles",
        symbol, proxy["filed_date"], len(pvp_years), len(comp_rows),
        len(dir_rows), len(proposals), parse_failed,
    )
    return governance.build_payload(
        symbol,
        proxy=proxy,
        pay_ratio=pay_ratio,
        pay_vs_performance=pay_vs_performance,
        compensation_rows=comp_rows,
        compensation_empty=comp_empty,
        director_rows=dir_rows,
        director_empty=dir_empty,
        proposals=proposals,
        proposals_with_recommendation=with_reco,
        parse_failed=parse_failed,
        degraded_fields=degraded,
        circular=circular,
        compensation_in_thousands=comp_thousands,
        directors_in_thousands=dir_thousands,
        compensation_equity_titles=unsettled[False],
        directors_equity_titles=unsettled[True],
        compensation_not_read=not_read,
    )
