"""Exceptions custom de FinTerminal."""

from __future__ import annotations

from datetime import date


# `http_status` : le statut rendu par LA SOURCE, quand il y en a un.
#
# Il est optionnel et vaut `None` par défaut — une panne réseau ou une clé
# absente n'ont pas de statut HTTP, et en inventer un serait le défaut qu'on
# corrige ici. Ajouté parce que le premier run du snapshot d'estimations a
# enregistré `503` sur 50 refus FMP réellement servis en **402** : le job
# écrivait en dur le code que NOTRE API aurait rendu, et la table promettait le
# statut de la source. Mesure et analyse : `estimates_snapshot_phase0.md` §11.2.
#
# À lire avec `getattr(exc, "http_status", None)` : les exceptions levées hors
# d'un appel HTTP n'en portent pas.


class TickerNotFoundError(Exception):
    """Aucune source n'a trouvé le ticker."""

    def __init__(self, http_status: int | None = None) -> None:
        self.http_status = http_status
        super().__init__("Ticker introuvable")


class CIKWithoutXBRLFactsError(TickerNotFoundError):
    """Le ticker est dans la table SEC, mais la SEC ne publie AUCUN fait XBRL sous son CIK.

    D309. `companyfacts` rend 404 sur un CIK que `company_tickers.json` nous a
    donné : ce n'est ni un symbole inconnu, ni une panne. Mesuré le 2026-09-19
    sur 1 265 tickers (`docs/phase0/tickers-sans-donnee.md`) : ADR d'émetteurs
    non déclarants, fonds, fiducies de redevances, banques sans holding (`OZK`)
    — et 0 sur 295 tirés au hasard récupérable en direct. Le 404 nu de
    « introuvable » disait l'inverse de ce que `/filings` servait à côté.

    **Sous-classe de `TickerNotFoundError`, exprès** : une quarantaine de
    lecteurs l'attrapent déjà (pairs, stress, risque, gouvernance) et doivent
    se comporter à l'identique. Seule la traduction HTTP change, dans
    `_route`, `_valuation_envelope` et le handler de `app.main`, qui lit
    l'index des dépôts au moment de répondre — jamais ici, où les pairs de
    `relative_value` passent en boucle.
    """

    def __init__(self, symbol: str, cik: str, http_status: int | None = 404) -> None:
        super().__init__(http_status)
        self.symbol = symbol
        self.cik = cik


class RateLimitError(Exception):
    """Rate limit atteint sur une source de données."""

    def __init__(self, source: str, http_status: int | None = None) -> None:
        self.source = source
        self.http_status = http_status
        super().__init__(f"Rate limit atteint sur {source}")


class SourceUnavailableError(Exception):
    """Source de données indisponible (clé manquante, réseau, HTTP 5xx, etc.)."""

    def __init__(
        self, source: str, reason: str, http_status: int | None = None
    ) -> None:
        self.source = source
        self.reason = reason
        self.http_status = http_status
        super().__init__(f"Source {source} indisponible : {reason}")


class RateLimiterSaturatedError(SourceUnavailableError):
    """Le budget de débit d'un régulateur est saturé : le créneau est REFUSÉ.

    **D252 (F12).** `RateLimiter._reserve` accordait toujours, en repoussant sa
    date théorique sans fin. Mesuré le 2026-12-25 sur le limiteur SEC réel
    (6 req/s), horloge figée :

        demandeur n°  100 :   15,7 s d'attente
        demandeur n°  500 :   82,3 s
        demandeur n° 2000 :  332,3 s

    Et le plafond dur d'`EDGARService` est à 18 s : sur 2 000 demandeurs,
    **114 obtiennent leur créneau avant ce plafond, et 1 886 dorment pour un
    appel que `wait_for` a déjà abandonné** — en gardant chacun une place de la
    réserve de fils. C'est pour cela que F12 et les constats d'épuisement de la
    réserve (F19, F93, F94, F159) sont **un seul défaut vu deux fois**, et non
    deux chantiers.

    Sous-classe de `SourceUnavailableError` pour la même raison
    qu'`HistoryTruncatedError` : l'état est passager, et tout lecteur qui
    dégrade déjà sur une panne dégrade ici **sans qu'on touche au routage** —
    `try_sources` rend 503, `try_sources_chain` rend 200 avec `data: []`.
    """

    def __init__(self, source: str, attente: float, plafond: float) -> None:
        self.attente = attente
        self.plafond = plafond
        super().__init__(
            source,
            f"budget de débit saturé : le créneau libre est dans "
            f"{attente:.1f} s, au-delà du plafond de {plafond:.1f} s",
        )


class HistoryTruncatedError(SourceUnavailableError):
    """La source répond, mais son historique du titre est amputé (D134).

    Mesuré le 2026-12-07 : la veille et le jour d'une division d'actions, Yahoo
    rend une ligne pour un an. Sous-classe de `SourceUnavailableError` parce que
    l'état est passager : chaque lecteur qui dégrade déjà sur une panne dégrade
    ici de la même façon (la ligne sort sans série). Seules les routes d'un
    titre la laissent passer, jusqu'au handler qui la nomme.
    """

    def __init__(self, symbol: str, received: int, expected_from: date) -> None:
        self.symbol = symbol
        self.received = received
        self.expected_from = expected_from
        super().__init__(
            "yfinance",
            f"historique de {symbol} amputé : {received} bougie(s) depuis le {expected_from}",
        )


class NotAFundError(Exception):
    """L'instrument existe, il répond, mais ce n'est pas un fonds.

    **Ni un 404 ni un 503, et c'est tout l'intérêt de cette classe.** Mesuré
    sur `MSFT` (`docs/phase0/benchmark-isdw-composition.md` §6.2),
    `funds_data.sector_weightings` lève
    `YFDataException("No Fund data found.")` depuis un
    `KeyError('topHoldings')`, **sans aucune `HTTPError` dans la chaîne**.

    Déroulée dans `YFinanceService._classify_error`, cette chaîne sort en
    `SourceUnavailableError` : `_http_status` rend `None`, et « no fund data
    found » ne contient ni `"not found"`, ni `"no data found"`. Un 503 serait
    faux — Yahoo a répondu, correctement — et pousserait le front à retenter
    trois fois (React Query) une réponse qui ne changera jamais. C'est le même
    raisonnement qui a fixé le 404 de `_require_us_coverage`.

    Les consommateurs (les deux panneaux du sous-onglet Benchmark) la rendent
    en **200 avec `unavailable_reason: "not_a_fund"`**, comme
    `/portfolio/benchmark` rend déjà ses refus : un symbole de référence qui
    n'est pas un fonds est un défaut de configuration, pas une ressource
    absente.

    `symbol` est optionnel : la classification a lieu dans une fonction de
    classe qui lit une chaîne d'exceptions, pas un symbole.
    """

    def __init__(self, symbol: str | None = None) -> None:
        self.symbol = symbol
        named = f" ({symbol})" if symbol else ""
        super().__init__(
            f"L'instrument{named} répond mais n'est pas un fonds : "
            "`funds_data` n'a aucune donnée de portefeuille à servir. Ce n'est "
            "ni une panne de source, ni un symbole introuvable."
        )


class DataIncompleteError(Exception):
    """Données partielles mais utilisables, ou réponse vide.

    Porte `http_status` comme les autres, et il vaut typiquement **200** : une
    liste vide est une réponse RÉUSSIE sans donnée. C'est ce qui la distingue
    d'un refus, et confondre les deux ferait re-sonder tous les jours un
    symbole que la source ne couvrira jamais.
    """

    def __init__(self, http_status: int | None = None) -> None:
        self.http_status = http_status
        super().__init__("Données incomplètes")


class ImportAbortedError(Exception):
    """`replace=true` n'aurait pas rendu la table qu'il purge — purge annulée.

    Trois cas : rien d'importé, au moins une ligne sans taux de change (D63),
    ou au moins une en devise non gérée (D64).

    Levée APRÈS le `rollback`, jamais avant : la purge et les insertions
    partagent une seule session, donc tant que rien n'est committé la table est
    récupérable. Mesuré (`docs/phase0/phase0_portefeuille.md` §11.1) : un
    fichier dont la feuille s'appelle bien `Transactions` mais dont les
    en-têtes ne correspondent pas faisait sauter chaque ligne en silence, et le
    `commit` final validait une table vide en rendant `200 {"imported": 0,
    "skipped": 0, "errors": []}`.

    C'est une requête bien formée dont le CONTENU est inexploitable, d'où 400
    et non 422 (pydantic a validé le multipart) ni 500 (rien n'a échoué).
    """

    def __init__(
        self,
        existing: int,
        unreadable_rows: int,
        errors: list[str],
        missing_rates: int = 0,
        unsupported_currencies: int = 0,
    ) -> None:
        self.existing = existing
        self.unreadable_rows = unreadable_rows
        self.errors = errors
        # Chaque cause porte son remède : réessayer ne change rien à une devise.
        causes = []
        if missing_rates:
            causes.append(
                f"{missing_rates} sans taux de change : réessayer plus tard"
            )
        if unsupported_currencies:
            causes.append(
                f"{unsupported_currencies} en devise non gérée : corriger le classeur"
            )
        cause = (
            f"{unreadable_rows} lignes illisibles dont {' ; '.join(causes)}"
            if causes
            else f"0 importée ({unreadable_rows} lignes illisibles)"
        )
        super().__init__(
            f"Import annulé : {existing} transactions présentes, {cause}. "
            "La table n'a pas été modifiée."
        )


class OutOfCoverageError(Exception):
    """Le ticker existe, mais la donnée demandée n'est pas couverte pour lui.

    Cas type : filings SEC ou 13F pour un émetteur non-US. Ce n'est ni une
    panne (la source va très bien) ni une requête malformée : la ressource
    n'existe simplement pas pour ce symbole, et n'existera jamais. D'où un 404,
    aligné sur la convention posée par `/peers` (404 + `ErrorResponse`).
    """

    def __init__(self, symbol: str, detail: str) -> None:
        self.symbol = symbol
        self.detail = detail
        super().__init__(f"{symbol} hors couverture : {detail}")


class EntityWithoutXBRLFactsError(OutOfCoverageError):
    """Le CIK sur lequel le ticker se résout ne porte AUCUN fait exploitable.

    Ce n'est PAS « la SEC ne couvre pas ce titre », et c'est toute la raison
    d'être de cette sous-classe. `company_tickers.json` fait correspondre un
    ticker à UN CIK, et une société peut en avoir plusieurs — holding,
    véhicule de financement, entité successeur. `XOM` se résout ainsi vers le
    CIK 2115436, créé en 2025, qui ne porte que des faits de 10-Q et de
    POSASR ; les vingt exercices d'ExxonMobil vivent sous le CIK 34088, que
    la table de correspondance ne cite plus.

    Servir un payload vide dans ce cas se lit comme « société sans données » —
    une affirmation fausse, et la pire des trois sorties possibles (la bonne
    donnée, un refus nommé, un vide muet). Mesuré sur l'univers au 2026-09-19 :
    **534 des 10 438 tickers** de la table sortaient ainsi, dont 474 passent la
    regex US et atteignaient donc réellement les endpoints.

    **Ce refus n'est plus la première réponse, il est la dernière.** Depuis
    `app/services/cik_resolution.py`, le service cherche d'abord le CIK qui
    publie réellement les comptes, et ne lève qu'à défaut de candidat
    défendable : mesuré, 3 tickers sur 534 sont servis (`XOM`, `CLBK`, `DMRC`)
    et **531 sortent toujours ici**. Le message le dit — un refus qui tairait
    la recherche laisserait croire qu'elle n'a pas été faite.

    Sous-classe d'`OutOfCoverageError` pour une raison précise : toutes les
    routes adossées à EDGAR laissent DÉJÀ passer cette famille sans l'attraper
    (`except OutOfCoverageError: raise`), donc le refus traverse la pile sans
    qu'aucune route ne change. Seul le handler diffère — Starlette choisit le
    plus spécifique en remontant la MRO — et sert `entity_without_xbrl_facts`
    au lieu d'`out_of_coverage`.
    """

    def __init__(
        self,
        symbol: str,
        cik: str,
        entity_name: str | None = None,
        taxonomy: str | None = None,
        forms_present: list[str] | None = None,
    ) -> None:
        self.cik = cik
        self.entity_name = entity_name
        self.taxonomy = taxonomy
        self.forms_present = forms_present or []
        named = f" « {entity_name} »" if entity_name else ""
        # Les formes réellement déposées sont DANS le message, parce que les
        # trois causes mesurées ne se distinguent que par elles : `XOM` porte
        # 10-Q et POSASR (mauvais CIK), `CNI` 7 028 faits tous en 6-K (déposant
        # MJDS dont l'annuel vit ailleurs), `TY` des N-CSRS (fonds fermé). Sans
        # cette ligne, les trois recevraient le même refus opaque.
        seen = (
            f" Formes réellement déposées sous ce CIK : "
            f"{', '.join(self.forms_present)}."
            if self.forms_present
            else " Aucun fait XBRL sous ce CIK."
        )
        super().__init__(
            symbol,
            f"Le CIK {cik}{named}, sur lequel {symbol} se résout via "
            "company_tickers.json, ne porte aucun fait XBRL de RAPPORT ANNUEL "
            f"(10-K, 20-F, 40-F et leurs /A).{seen} Aucune série ne peut en "
            "être bâtie. Une même société peut déposer sous plusieurs CIK "
            "(holding, entité de financement, entité successeur) et la table "
            "de correspondance de la SEC n'en cite qu'un. Ce n'est PAS une "
            "absence de couverture SEC : les exercices existent peut-être sous "
            "un autre CIK, que rien dans les companyfacts ne désigne. Cet "
            "autre CIK a été CHERCHÉ — index d'entités du full-text SEC borné "
            "aux rapports annuels, puis recoupement chiffré des faits XBRL des "
            "deux entités — et aucun candidat ne s'accorde avec les comptes de "
            "ce CIK sans contradiction. Un candidat rapproché par ressemblance "
            "de nom servirait les comptes d'une autre société sous ce ticker : "
            "on refuse à la place (docs/cik-entite-vide.md).",
        )
