"""Les trois colonnes PAYANTES de la watchlist, servies en DIFFÉRÉ.

PER, rendement du dividende, volatilité GARCH. Mesures :
`docs/phase0/watchlist.md` §3. Décisions : `docs/watchlist-paid-columns.md`.

## Pourquoi un module et un ENDPOINT séparés, et pas un paramètre

Deux formes ont été chiffrées avant d'écrire une ligne :

| | (a) second endpoint | (b) `GET /watchlist?include=paid` |
|---|---|---|
| coût à 25 titres, à froid | **4,51 s** | 4,51 s — identique |
| coût à chaud | **~0 s** | ~0 s — identique |
| le chemin des six colonnes gratuites | **intouché, par construction** | intouché **tant que personne ne passe le paramètre** |
| forme du payload | constante | **varie avec le paramètre** |
| cache | aucune clé nouvelle | toute clé de réponse devrait porter le paramètre |

Le coût ne départage pas : il est le même. Ce qui départage, c'est que (a) fait
de « la réponse gratuite n'est jamais ralentie » une **propriété de
l'architecture**, là où (b) en fait une **règle qu'il faut se rappeler**. Un
signet, un préchauffage de cache, une faute de frappe dans un hook, et la
réponse à 0,60 s devient une réponse à 4,51 s — 7,5 fois plus lente, sans que
rien ne le signale.

Et (b) casserait l'invariant que la PR 1 a posé explicitement : une ligne porte
TOUJOURS les mêmes clés (`watchlist.empty_metrics`). Avec un paramètre, elle en
porterait 15 parfois et 12 sinon, et un front lisant `row.pe_ratio` recevrait
`undefined` ou `null` selon l'URL — c'est-à-dire exactement la confusion entre
« clé absente » et « valeur absente » que ce module refuse de créer.

**Retenu : (a).**

## Les trois colonnes, leur source, leur TTL, leur clé

Aucune clé de cache n'est posée ici : les trois délèguent à du code qui en a
déjà une, et en superposer une seconde créerait deux durées de vie pour une
seule donnée.

| colonne | source | clé | TTL |
|---|---|---|---|
| PER (`trailingPE`) | `yfinance.get_quote_snapshot` | `yfinance:QUOTE:{SYM}` | `quote`, **60 s** |
| Rendement (`dividendYield`) | le MÊME blob | la même clé | `quote`, **60 s** |
| Devise (`currency`) | le MÊME blob | la même clé | `quote`, **60 s** |
| Volatilité GARCH | `RiskService.compute_ticker_volatility` | `ticker:VOLATILITY:{VERSION}:{SYM}:{as_of}` | `risk`, **7 j** (`risk_open` en retard) |

**60 s sur le PER et le rendement, et ce n'est pas de la prudence.** Les deux se
calculent à partir du PRIX : `trailingPE` et `dividendYield` bougent à chaque
séance à bilan inchangé. Le dépôt a déjà payé cette erreur — ces mêmes champs
vivaient sous le TTL `profile` de 7 jours, et `/ticker/{s}/ratios` les en a
sortis en disant pourquoi : « un PER d'il y a une semaine sur un titre qui a
bougé de 10 % est faux, pas approximatif ».

**7 jours sur la volatilité, et ce n'est pas long.** Le TTL n'y est pas le
mécanisme d'invalidation : la clé porte `as_of`, la dernière séance close, donc
une séance nouvelle produit une clé neuve. Le TTL ne fait que récupérer la
mémoire des clés mortes.

## `null` ≠ 0, dans les deux sens, sur chacune des trois

- **Rendement à `0`** = la source rend `0.0` pour un émetteur sans versement, et
  il passe tel quel. Mesuré le 2026-12-01 (D82-0,
  `docs/phase0/rendement-zero.md`) : 9 titres à 0 sur 22, aucun détachement sur
  douze mois chez ces 9. **À `null`** = la source n'a pas porté le champ (5
  titres sur 25 le 2026-09-13) ; cela ne dit rien de la distribution.
- **PER à `null`** = résultat négatif (`non_positive_earnings` quand le BPA
  servi l'établit, D96), champ non publié, ou source muette.
- **Volatilité à `null`** = historique trop court. Mesuré sur `TTAN` :
  **436 séances exploitables contre 1 000 requises**. Servir un GARCH là-dessus
  servirait du bruit avec un intervalle de confiance implicite.

Aucune de ces absences ne fait disparaître une ligne, ni échouer la réponse.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Mapping, Sequence

from app.config_routing import ROUTING_POLICY
from app.exceptions import OutOfCoverageError
from app.routing import try_sources_chain
from app.services.ratio_currency import withhold_mixed_currency_ratios
from app.services.normalize import _epoch_to_iso
from app.services.watchlist import SERIES_CONCURRENCY, WATCHLIST_MAX_SYMBOLS

logger = logging.getLogger(__name__)

# v2 (R21-1) : `market_state` et `market_state_at`, avec leurs raisons. Clés
# AJOUTÉES, aucune retirée ni renommée : un front d'avant lit la même chose.
# v3 (D96) : `pe_ratio_unavailable_reason` gagne `non_positive_earnings`. Pas de
# clé de cache à relever : la raison se déduit du blob brut à chaque requête.
# D264 : v4 — `currency_check` entre dans la forme, et deux colonnes
# peuvent désormais sortir `null` avec `quote_and_financial_currency_differ`.
METRICS_SHAPE_VERSION = "v4"

FAMILY = "watchlist_metrics"

# --- Raisons servies, ensemble FERMÉ ----------------------------------------
#
# Une colonne absente dit POURQUOI elle l'est. Sans ça, `null` se lit « panne »
# aussi bien que « ce titre ne verse pas de dividende », et les deux appellent
# des réactions opposées.
REASON_SOURCE_SILENT = "source_unavailable"
REASON_INSUFFICIENT_HISTORY = "insufficient_history"
REASON_NOT_PUBLISHED = "not_published"
REASON_NON_POSITIVE_EARNINGS = "non_positive_earnings"
#: D264 — la source a répondu, et son chiffre mêle DEUX devises. Ni une
#: absence de publication, ni une panne : un ratio qu'on ne sait pas juste
#: n'est pas servi (arbitrage `#266`, aucune conversion). `/ticker/{s}/ratios`
#: applique cette garde depuis D13 ; ce panneau ne l'appliquait pas, et servait
#: donc brut ce que la fiche du même titre retire — mesuré faux de −26 % sur
#: SONY et de −6,5 % sur NVO (`app/services/ratio_currency.py`).
REASON_MIXED_CURRENCY = "quote_and_financial_currency_differ"


def empty_metrics() -> dict[str, Any]:
    """Les trois colonnes, toutes à `null`. La forme ne change JAMAIS.

    Même règle que `watchlist.empty_metrics`, et pour la même raison : une
    ligne muette porte les mêmes clés qu'une ligne complète, donc le front n'a
    pas deux formes à distinguer et une clé absente ne peut pas se lire comme
    une valeur absente.
    """
    return {
        "currency": None,
        # D264 : servi MÊME muet, comme les deux colonnes qu'il explique. Une
        # clé qui n'apparaît que sur les lignes complètes obligerait le lecteur
        # à tester sa présence avant sa valeur, et une absence se lirait comme
        # un accord de devises.
        "currency_check": None,
        "pe_ratio": None,
        "pe_ratio_unavailable_reason": None,
        "dividend_yield_pct": None,
        "dividend_yield_unavailable_reason": None,
        "quote_source": "none",
        "market_state": None,
        "market_state_unavailable_reason": None,
        "market_state_at": None,
        "market_state_at_unavailable_reason": None,
        "volatility_annualized_pct": None,
        "volatility_daily_pct": None,
        "volatility_as_of": None,
        "volatility_sessions_used": None,
        "volatility_unavailable_reason": None,
        "volatility_source": "none",
    }


def _number(value: Any) -> float | None:
    """Un float, ou `null`. Ne rend JAMAIS 0 par défaut.

    `bool` est écarté explicitement : `isinstance(True, int)` vaut `True` en
    Python, et un `True` glissé par une source deviendrait un PER de 1,0.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number  # NaN


def build_quote_metrics(info: Mapping[str, Any] | None, source: str) -> dict[str, Any]:
    """PER, rendement et devise, depuis le blob `.info` — un seul appel.

    **`dividendYield` arrive DÉJÀ en pourcentage** chez yfinance, mesuré le
    2026-09-13 : EOG 2,77, NVO 4,17, RIO 4,65, AIXA.DE 0,4. Le multiplier par
    100 « pour convertir » donnerait 277 % sur EOG. Le champ servi porte donc
    `_pct` dans son nom, et la valeur passe telle quelle.
    """
    metrics = empty_metrics()
    if not info:
        metrics["pe_ratio_unavailable_reason"] = REASON_SOURCE_SILENT
        metrics["dividend_yield_unavailable_reason"] = REASON_SOURCE_SILENT
        metrics["market_state_unavailable_reason"] = REASON_SOURCE_SILENT
        metrics["market_state_at_unavailable_reason"] = REASON_SOURCE_SILENT
        return metrics

    metrics["quote_source"] = source
    currency = info.get("currency")
    metrics["currency"] = currency if isinstance(currency, str) and currency else None

    # D264 : la MÊME garde de devise que `/ticker/{s}/ratios`, et par le même
    # module — deux implémentations diraient deux choses du même titre. Les
    # deux clés servies ici (`trailingPE`, `dividendYield`) sont toutes deux
    # dans `MIXED_CURRENCY_RATIOS`, donc toutes deux retirées sur une cotation
    # dont la devise diffère de celle des comptes. Latent sur la liste du jour
    # (6 titres US), faux dès qu'un NVO ou un SONY y entre.
    garde = withhold_mixed_currency_ratios(
        info, {"trailingPE": info.get("trailingPE"), "dividendYield": info.get("dividendYield")}
    )
    controle = garde["currency_check"]
    metrics["currency_check"] = controle
    # LE RETRAIT N'A LIEU QUE SUR UNE CONTRADICTION ENTRE DEUX CHAMPS SERVIS,
    # et c'est le point mesuré de ce lot. `/ratios` retire aussi sur
    # `currency_unknown` — légitime là-bas, où tout le payload est fait de
    # ratios. Ici ce serait une régression : mesuré le 2026-12-25 sur les blobs
    # de cotation gelés du dépôt, **7 servent la devise de cotation SANS
    # `financialCurrency`**, dont `info_EOG.json`, un titre américain. Retirer
    # sur une absence effacerait un PER juste au motif qu'un champ dont on n'a
    # pas besoin manque — alors que la doctrine du dépôt ne signale que les
    # contradictions VÉRIFIABLES entre champs. Une devise inconnue garde donc
    # sa valeur et ne porte aucune raison ; seules les deux devises servies ET
    # différentes retirent (SONY, NVO).
    devises_melees = controle["reason"] == "quote_and_financial_currency_differ"
    if not devises_melees:
        for cle in ("trailingPE", "dividendYield"):
            garde[cle] = info.get(cle)

    pe = _number(garde["trailingPE"])
    metrics["pe_ratio"] = pe
    # `not_published` et non `source_unavailable` : la source a RÉPONDU, elle
    # ne porte simplement pas ce champ. Les confondre ferait retenter un appel
    # qui ne rendra jamais rien.
    if pe is None:
        # D96 (`docs/phase0/suivis-pe-perte.md`) : 6 P/E absents sur 21 titres,
        # les 6 à BPA négatif, aucun P/E servi avec. Le BPA et non la marge de
        # la fiche (D95) : c'est le dénominateur du ratio, et la marge vaut 0
        # sur les 2 titres sans revenu.
        eps = _number(info.get("trailingEps"))
        metrics["pe_ratio_unavailable_reason"] = (
            REASON_MIXED_CURRENCY
            if devises_melees
            else REASON_NON_POSITIVE_EARNINGS
            if eps is not None and eps <= 0
            else REASON_NOT_PUBLISHED
        )

    yield_pct = _number(garde["dividendYield"])
    metrics["dividend_yield_pct"] = yield_pct
    metrics["dividend_yield_unavailable_reason"] = (
        None
        if yield_pct is not None
        else REASON_MIXED_CURRENCY
        if devises_melees
        else REASON_NOT_PUBLISHED
    )

    # R21-1 : l'état de séance sort du MEME blob, donc aucun appel de plus
    # (16 titres sur 16, `docs/phase0/cotation-watchlist.md` §5.5). La valeur
    # est servie BRUTE : `POST`, `POSTPOST`, `PREPRE`... Le code ne la traduit
    # pas en « ouvert / fermé », parce que ces valeurs ne disent pas la même
    # chose d'une place à l'autre et qu'une traduction serait un verdict.
    state = info.get("marketState")
    state = state if isinstance(state, str) and state else None
    metrics["market_state"] = state
    metrics["market_state_unavailable_reason"] = None if state else REASON_NOT_PUBLISHED
    # L'instant de la dernière cotation. `_epoch_to_iso` écarte 0, un négatif et
    # un booléen : 1970-01-01 servi comme heure de séance serait un chiffre faux
    # dans le champ dont le propos est de dater.
    moment = _epoch_to_iso(info.get("regularMarketTime"))
    metrics["market_state_at"] = moment
    metrics["market_state_at_unavailable_reason"] = None if moment else REASON_NOT_PUBLISHED
    return metrics


def merge_volatility(
    metrics: dict[str, Any], payload: Mapping[str, Any] | None, source: str
) -> dict[str, Any]:
    """Le bloc volatilité, aplati dans la ligne.

    Le payload de `/ticker/{s}/volatility` est riche — onze paramètres de fit,
    un bloc `coverage`, un bloc `params`. Une colonne de tableau n'en a besoin
    que de la volatilité annualisée ; le reste reste accessible sur l'endpoint
    dédié, et le recopier ici ferait grossir la réponse de 25 titres sans que
    personne ne le lise.

    `degraded_reason` est CONSERVÉ tel quel quand le fit a échoué : c'est le
    vocabulaire de `app/services/risk.py`, et le traduire ici en créerait un
    second.
    """
    if payload is None:
        metrics["volatility_unavailable_reason"] = (
            metrics["volatility_unavailable_reason"] or REASON_SOURCE_SILENT
        )
        return metrics

    garch = payload.get("garch") or {}
    volatility = garch.get("volatility") or {}
    annualized = _number(volatility.get("annualized_pct"))

    metrics["volatility_source"] = source
    metrics["volatility_annualized_pct"] = annualized
    metrics["volatility_daily_pct"] = _number(volatility.get("daily_pct"))
    metrics["volatility_as_of"] = payload.get("as_of")
    metrics["volatility_sessions_used"] = garch.get("sessions_used")
    metrics["volatility_unavailable_reason"] = (
        None if annualized is not None else garch.get("degraded_reason")
    )
    # La devise du fit est celle de cotation. Elle confirme celle du blob
    # `.info` sans la remplacer : si le blob était muet, on la prend ici.
    if metrics["currency"] is None:
        currency = payload.get("currency")
        metrics["currency"] = currency if isinstance(currency, str) and currency else None
    return metrics


def volatility_reason_for(symbol_result: tuple[str, Any]) -> str | None:
    """La raison portée par le tuple de chargement, quand il n'y a pas de payload."""
    source, payload = symbol_result
    if payload is not None:
        return None
    return REASON_INSUFFICIENT_HISTORY if source == "insufficient_history" else REASON_SOURCE_SILENT


def build_row(symbol: str, quote: Any, volatility: Any) -> dict[str, Any]:
    """Une ligne servie : le symbole, puis les trois colonnes.

    La raison de l'absence de volatilité est posée AVANT `merge_volatility`,
    depuis le tuple de chargement. C'est ce qui distingue les deux absences que
    ce module tient à ne pas confondre : un historique trop court — la source
    va très bien, elle n'a simplement pas assez de séances, et elle n'en aura
    pas avant des années — et une source muette, qui se retentera demain.
    """
    quote_source, info = quote
    volatility_source, payload = volatility
    metrics = build_quote_metrics(info, quote_source if info else "none")
    metrics["volatility_unavailable_reason"] = volatility_reason_for(volatility)
    metrics = merge_volatility(metrics, payload, volatility_source if payload else "none")
    return {"symbol": symbol, **metrics}


async def load_metrics(
    yfinance: Any, risk: Any, symbols: Sequence[str]
) -> dict[str, dict[str, Any]]:
    """`{symbole: ligne}`. Ne lève JAMAIS.

    Les deux paniers partent **en parallèle** : ce sont deux appels réseau
    indépendants, et les sérialiser doublerait l'attente pour rien. Chacun est
    borné à `SERIES_CONCURRENCY` requêtes en vol — la MÊME constante que les six
    colonnes gratuites, pour que les deux chemins ne puissent pas dériver l'un
    de l'autre. C'est une borne de CONCURRENCE et non un limiteur de débit :
    yfinance n'en a pas dans ce dépôt, seul SEC EDGAR en a un.

    Un titre dont une source est muette sort avec cette colonne à `null` et les
    autres normalement. Un titre dont l'historique est trop court sort avec sa
    volatilité à `null` et son PER servi.
    """
    ordered = list(dict.fromkeys(symbols))
    if not ordered:
        return {}

    quotes, volatilities = await asyncio.gather(
        _load_quotes(yfinance, ordered),
        _load_volatilities(risk, ordered),
    )
    return {
        symbol: build_row(
            symbol,
            quotes.get(symbol, ("none", None)),
            volatilities.get(symbol, ("none", None)),
        )
        for symbol in ordered
    }


async def _load_quotes(yfinance: Any, symbols: Sequence[str]) -> dict[str, tuple[str, Any]]:
    semaphore = asyncio.Semaphore(SERIES_CONCURRENCY)
    policy = ROUTING_POLICY["watchlist_metrics"]

    async def one(symbol: str) -> tuple[str, tuple[str, Any]]:
        async with semaphore:
            def build(name: str):
                async def fetch() -> Any:
                    if name != "yfinance" or yfinance is None:
                        return None
                    return await yfinance.get_quote_snapshot(symbol)

                return fetch

            try:
                return symbol, await try_sources_chain(
                    [(name, build(name)) for name in policy], symbol
                )
            except Exception as e:  # noqa: BLE001
                # `try_sources_chain` promet de ne pas lever sur les APPELS, pas
                # sur une doublure incomplète. Même piège que `load_split_map`.
                logger.warning("watchlist metrics : cotation %s inaccessible (%s)", symbol, e)
                return symbol, ("none", None)

    return dict(await asyncio.gather(*(one(s) for s in symbols)))


async def _load_volatilities(risk: Any, symbols: Sequence[str]) -> dict[str, tuple[str, Any]]:
    """Les volatilités. `OutOfCoverageError` devient une RAISON, pas une erreur.

    `ticker_volatility_payload` LÈVE quand l'historique est trop court, et son
    docstring dit pourquoi : sur un endpoint mono-ticker, un corps vide serait
    un 200 qui ne sert rien. Ici les AUTRES lignes ont quelque chose à dire,
    donc on rattrape et on sert `null` avec sa raison — c'est le cas que ce
    même docstring annonce comme « la réponse du payload portefeuille ».
    """
    semaphore = asyncio.Semaphore(SERIES_CONCURRENCY)

    async def one(symbol: str) -> tuple[str, tuple[str, Any]]:
        async with semaphore:
            if risk is None:
                return symbol, ("none", None)
            try:
                payload = await risk.compute_ticker_volatility(symbol)
            except OutOfCoverageError as e:
                logger.info("watchlist metrics : %s sans GARCH (%s)", symbol, e.detail)
                return symbol, ("insufficient_history", None)
            except Exception as e:  # noqa: BLE001
                logger.warning("watchlist metrics : volatilité %s indisponible (%s)", symbol, e)
                return symbol, ("none", None)
            return symbol, ("yfinance", payload)

    out = dict(await asyncio.gather(*(one(s) for s in symbols)))
    return out


def build_payload(
    rows: Sequence[Mapping[str, Any]], *, total: int | None = None
) -> dict[str, Any]:
    """L'enveloppe servie par `GET /watchlist/metrics`.

    **200 avec `items: []` quand la watchlist est vide**, jamais 404 — même
    règle que l'endpoint des six colonnes gratuites, et pour la même raison.
    """
    return {
        "shape_version": METRICS_SHAPE_VERSION,
        "max_symbols": WATCHLIST_MAX_SYMBOLS,
        "count": len(rows),
        "total": len(rows) if total is None else total,
        "items": list(rows),
        "note": (
            "Colonnes servies SÉPARÉMENT des six colonnes de "
            "`/portfolio/watchlist`, qui n'attendent jamais celles-ci. "
            "PER et rendement sortent d'un même relevé de cotation, caché "
            "60 s ; la volatilité est un GARCH(1,1) sur 5 ans, caché par "
            "séance close. `market_state` est la valeur BRUTE de `marketState` "
            "(`POST`, `POSTPOST`, `PREPRE`...) lue dans ce même relevé, et "
            "`market_state_at` l'instant UTC de la dernière cotation : aucune "
            "traduction en ouvert ou fermé. `dividend_yield_pct` est DÉJÀ en "
            "pourcentage. Une "
            "colonne à `null` porte sa raison : `non_positive_earnings` pour "
            "un PER sans bénéfice (BPA servi nul ou négatif), "
            "`not_published` pour un champ "
            "que la source ne publie pas, `insufficient_history` pour un "
            "historique trop court, `source_unavailable` pour une source "
            "muette, et `quote_and_financial_currency_differ` quand le chiffre "
            "de la source mêle la devise de COTATION et celle des COMPTES "
            "(D264 : la même garde que `/ticker/{symbole}/ratios`, mesurée à "
            "−26 % sur SONY et −6,5 % sur NVO ; aucune conversion, et le "
            "retrait n'a lieu que si les DEUX devises sont servies et "
            "diffèrent — une devise inconnue garde sa valeur). "
            "`currency_check` nomme les deux devises et les clés retirées. "
            "`null` n'est jamais 0."
        ),
    }
