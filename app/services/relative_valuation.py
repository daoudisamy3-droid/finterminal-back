"""« Cher ou pas cher », sans aucune hypothèse — logique PURE.

Trois blocs, tous calculés sur des chiffres PUBLIÉS : rendement pour
l'actionnaire et dilution, bandes historiques de multiples, comparaison aux
pairs et au secteur. **Aucune prime de risque, aucun taux d'actualisation,
aucune prévision** — c'est la même frontière que `/quality` trace en refusant
un WACC.

Aucun réseau ici : le fetch, le cache et l'appel `frames` vivent dans
`app/services/relative_value.py` et `app/services/sec_frames.py`. Décision :
`docs/relative-valuation.md`, mesures : `docs/phase0/relative-valuation.md`.

Rien n'est recalculé
--------------------
Les séries viennent du payload de `EDGARService.get_fundamentals_long` : même
gate de couverture, même devise de présentation, mêmes déduplications, même
null honnête. Le vocabulaire de statut, la capitalisation et la dette courante
sont IMPORTÉS de `quality_scores` — jamais recopiés. Deux implémentations de
la même capitalisation divergeraient sur le plan de splits sans qu'aucun test
ne casse, exactement comme les deux reconstructions de rendement total que
`total_return.py` interdit.

Le nombre d'actions : DEUX concepts, deux emplois, et le dire
-------------------------------------------------------------
Quatre candidats existent dans les données ; trois sont servis, et l'arbitrage
est mesuré sur un panel de 50 émetteurs :

| concept | période | mesure | panel |
|---|---|---|---|
| `shares_outstanding_end` (`CommonStockSharesOutstanding`) | instantané | actions en circulation à la clôture | **25/50 vides** |
| `shares_outstanding_diluted` | durée | moyenne pondérée DILUÉE de l'exercice | 47/50 |
| `shares_outstanding_basic` | durée | moyenne pondérée de base | 48/50 |
| page de garde (`dei`) | instantané | actions à la DATE DU DÉPÔT | non retenu |

- **La DILUTION est servie sur `shares_outstanding_diluted`.** C'est le
  dénominateur du BPA, donc exactement la grandeur qui dilue l'actionnaire, et
  c'est le seul des deux instantanés à couvrir le panel (KO, JNJ, PG, CVX,
  PEP, MRK, ABBV, T, VZ et MCD ne taguent AUCUN `CommonStockSharesOutstanding`
  non dimensionnel). Repli sur `shares_outstanding_basic` **au niveau de la
  SÉRIE ENTIÈRE**, jamais année par année : mélanger les deux bases ferait
  apparaître une « relution » le jour du changement de base.
- **La CAPITALISATION est servie sur `shares_outstanding_end`** quand
  l'émetteur le publie — les actions réellement en circulation à la clôture,
  le choix de l'Altman Z d'origine. **Sinon, et seulement sinon**, elle
  retombe sur `shares_outstanding_diluted`, et `market_value_share_basis` le
  DIT dans la réponse ainsi que dans chaque bloc de capitalisation
  (`shares_basis`). S'arrêter au refus aurait coûté le P/E de Coca-Cola et de
  neuf autres émetteurs du panel sans rien rendre de plus vrai ; substituer
  en silence aurait été le chiffre voisin que le dépôt proscrit. L'écart entre
  les deux bases est celui des rachats de l'exercice, mesuré à 0,4 % (KO) et
  2,3 % (AAPL). Le choix est fait UNE FOIS par émetteur, jamais année par
  année : une bande dont la base d'actions change en cours de route montrerait
  une marche qui n'existe pas.
- **La page de garde `dei` reste écartée**, comme dans `quality_scores` : son
  nombre est daté du DÉPÔT et non de la clôture, donc il ne se marie avec
  aucun des deux.

Le piège des splits, rencontré une troisième fois
-------------------------------------------------
Dès qu'un nombre d'actions daté rencontre un prix rétro-ajusté, le produit est
faux du ratio de split. La clôture yfinance (`auto_adjust=False`) est ajustée
des splits jusqu'à AUJOURD'HUI ; le nombre d'actions est dans la base de son
DÉPÔT. On remet donc le prix dans la base du dépôt —
`prix = clôture × Π(splits postérieurs au dépôt)` — avec le `_split_factor` de
`quality_scores`, et le facteur est servi. `capitalisation` généralise
`quality_scores.market_value_of_equity` sur deux axes seulement (le concept
d'actions, la date du cours) et un test vérifie qu'elle rend le MÊME flottant
au bit près sur le cas commun : c'est ce qui garantit qu'il n'y a qu'une
capitalisation dans le dépôt.

Devises : on ne convertit pas, on refuse et on le dit
-----------------------------------------------------
Un multiple croise un PRIX (devise de cotation) et un MONTANT (devise de
présentation). Quand les deux diffèrent — ASML cote en USD et publie en EUR,
RIO.L cote en GBp et publie en USD — il faudrait un taux par exercice qu'aucun
chiffre publié ne donne. **Le multiple n'est alors pas servi** : `null`, le
statut `undefined` et la raison `quote_currency_differs_from_presentation_currency`,
les deux devises étant toujours dans le payload. Mesuré sur 50 émetteurs :
10 divergent (20 %).

Le second refus est l'ADR, et il mord PLUS FORT que la devise : chez un
déposant 20-F/40-F, les actions des companyfacts sont des actions ORDINAIRES
et le prix est celui d'un ADR, dont le ratio n'est pas dans les companyfacts
(un ADR de BP vaut six actions). 20 émetteurs du panel sur 50 sont dans ce
cas, dont dix dont la devise CONCORDE pourtant (RIO, BHP, SHEL, BP, AZN, NVS,
DEO, TTE, EQNR, HSBC) : la concordance de devise ne suffit pas.

Jamais un ratio sur base négative
----------------------------------
Même règle que le ROE sur fonds propres négatifs : un P/E sur un résultat
négatif, un P/B sur des fonds propres négatifs, un EV/EBITDA sur un EBITDA
négatif ou un taux de distribution sur une perte ne sont pas « très bas », ils
n'ont pas de sens. `null`, statut `undefined`, et la raison nommée.
"""

from __future__ import annotations

import copy
import logging
from bisect import bisect_right
from collections.abc import Iterable
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

# `NOT_APPLICABLE` est importé pour être RÉEXPORTÉ : `relative_value` le lit
# sous `relative_valuation.NOT_APPLICABLE`, pour que le vocabulaire de statut
# ait une seule porte d'entrée dans ce chantier comme il en a une seule dans
# `quality_scores`.
from app.services.quality_scores import (
    COMPUTED,
    DOMESTIC_ANNUAL_FORMS,
    MISSING_INPUTS,
    NOT_APPLICABLE,
    PARTIAL,
    PRICE_MAX_GAP_DAYS,
    UNDEFINED,
    _block,
    _div,
    _Inputs,
    _parse_splits,
    _Series,
    _split_factor,
    resolve_current_debt,
)

# L'HORLOGE, et rien d'autre. `last_closed_session_date` est une fonction
# PURE — ni cache, ni réseau, ni base — et `app/services/valuation.py` a posé
# le précédent de cet import exact, pour exactement cette question (cf.
# `price_cutoff` ci-dessous). Le sens de la dépendance est tenu : un module de
# logique pure lit une horloge, il n'appelle aucun orchestrateur.
from app.services.risk import last_closed_session_date
from app.services.xbrl_ttm import FISCAL_YEAR

logger = logging.getLogger(__name__)

FORMULA_DOC = "docs/relative-valuation.md"

# Raisons de refus, toutes machine-lisibles et toutes servies telles quelles.
CURRENCY_MISMATCH = "quote_currency_differs_from_presentation_currency"
ADR_BASIS_UNKNOWN = "foreign_private_issuer_adr_ratio_unknown"
SPLITS_ONLY = "splits_only"
NO_SHARE_COUNT = "no_period_end_share_count"
NO_PRICE = "no_close_near_fiscal_year_end"
MARKET_NOT_LOADED = "market_data_not_loaded"
NO_CLOSED_SESSION = "no_close_at_or_before_the_last_closed_session"
ISSUER_DATA_UNAVAILABLE = "issuer_data_unavailable"

# --- LA BORDURE DU PRIX COURANT, servie dans `price_basis` -------------------
#
# Nommée à côté de `price_series` et `price_source`, parce qu'un prix choisi
# par une règle doit dire laquelle. L'étiquette est DESCRIPTIVE et ne porte
# aucun jugement, comme tout le vocabulaire de ce module.
SESSION_BOUNDARY = "exclude_closes_dated_after_the_last_closed_new_york_session"

# --- NOTRE CAPITALISATION CONTRE CELLE DE LA COTATION (D163) -----------------
#
# `EG` servait 28,9 Md$ ici et 14,4 Md$ dans `/quote`, à la même clôture, sans un
# mot. AUCUN SEUIL D'ALERTE : des quatre mesurés, de 10 à 100 %, aucun n'est fondé
# neuf fois sur dix (au mieux 85 %, `docs/phase0/ecart-capitalisation.md`).
MARKET_CAP_COMPARED = "compared"
MARKET_CAP_UNAVAILABLE = "unavailable"

# Bases de rachat net, servies dans `net_buybacks.basis`.
NET_OF_ISSUANCE = "repurchases_minus_issuance_proceeds"
GROSS_ONLY = "gross_repurchases_only"

# Bases du nombre d'actions servi pour la dilution.
SHARES_DILUTED = "shares_outstanding_diluted"
SHARES_BASIC = "shares_outstanding_basic"
SHARES_END = "shares_outstanding_end"

# Les quatre multiples servis. La clé est celle du payload, la valeur son
# libellé de formule — servi, jamais seulement commenté.
MULTIPLE_DEFINITIONS: dict[str, str] = {
    "pe": "capitalisation / résultat net (part du groupe)",
    "pfcf": "capitalisation / (flux d'exploitation − capex)",
    "pb": "capitalisation / fonds propres",
    "ev_ebitda": (
        "(capitalisation + dette financière − trésorerie) / "
        "(résultat opérationnel + dotations aux amortissements)"
    ),
}

# Les deux bases du point courant (D228) : l'exercice clos, et douze mois
# glissants. Chacune porte SON percentile, nommé.
LAST_FISCAL_YEAR = "last_fiscal_year"
TTM_INPUTS: dict[str, tuple[str, ...]] = {
    "pe": ("net_income",),
    "pfcf": ("operating_cash_flow", "capex"),
    "ev_ebitda": ("operating_income", "depreciation_amortization"),
}
TTM_NOT_LOADED = "trailing_window_not_available"
TTM_TOO_OLD = "trailing_window_too_old"
TTM_BALANCE_SHEET = "balance_sheet_multiple_has_no_trailing_window"
# Au-delà, un rapport plus récent aurait dû paraître : 136 jours d'une clôture au
# premier 10-Q (91 + 45), 182 du troisième trimestre au 10-K (92 + 90), plus les
# quinze jours de retard que la SEC accorde.
TTM_MAX_AGE_FISCAL_YEAR = 150
TTM_MAX_AGE_ROLLED = 200

# Seuil d'un historique « long » au sens du chantier. En dessous, la
# distribution est servie quand même mais `long_history` est faux : dix points
# annuels sont déjà peu pour lire un quartile, cinq ne veulent rien dire.
LONG_HISTORY_YEARS = 10


# ---------------------------------------------------------------------------
# Type de déposant — mesuré sur la forme des faits, pas sur le suffixe
# ---------------------------------------------------------------------------


def filer_form(fundamentals: dict[str, Any]) -> str | None:
    """Forme du dernier rapport annuel : `10-K`, `20-F`, `40-F`…

    `quality.py` lisait la forme du seul point `shares_outstanding_end`, ce qui
    suffit à son usage mais **classe 20-F dix émetteurs domestiques** qui ne
    taguent pas ce concept (KO, JNJ, PG, CVX, PEP, MRK, ABBV, T, VZ, MCD). On
    prend donc la forme la plus fréquente sur l'exercice le plus récent, TOUS
    concepts confondus : 50/50 exacts sur le panel, dont les dix ci-dessus.
    """
    concepts = (fundamentals or {}).get("concepts") or {}
    years: list[int] = []
    for block in concepts.values():
        years.extend(
            p["year"] for p in (block or {}).get("series") or []
            if isinstance(p.get("year"), int)
        )
    if not years:
        return None
    latest = max(years)
    counts: dict[str, int] = {}
    for block in concepts.values():
        for p in (block or {}).get("series") or []:
            if p.get("year") == latest and p.get("form"):
                counts[str(p["form"])] = counts.get(str(p["form"]), 0) + 1
    if not counts:
        return None
    return max(sorted(counts), key=lambda f: counts[f])


def is_domestic_filer(fundamentals: dict[str, Any]) -> bool:
    return filer_form(fundamentals) in DOMESTIC_ANNUAL_FORMS


def price_basis(
    fundamentals: dict[str, Any],
    market: dict[str, Any] | None,
    until: date | None = None,
) -> dict[str, Any]:
    """Ce qui autorise — ou interdit — de croiser un prix et un montant publié.

    Servi tel quel dans les deux payloads : un consommateur doit pouvoir lire
    POURQUOI un multiple est nul sans deviner. Depuis ce lot il porte aussi la
    règle qui choisit QUELLE clôture est éligible (`session_boundary`) et la
    date qu'elle produit (`price_cutoff`) — sans quoi `price_date` serait un
    résultat sans règle lisible.
    """
    bound = price_cutoff() if until is None else until
    currency = (fundamentals or {}).get("currency")
    form = filer_form(fundamentals)
    quote = (market or {}).get("quote_currency")
    usable, reason = True, None
    if not market or market.get("status") != "loaded":
        usable, reason = False, (market or {}).get("reason") or MARKET_NOT_LOADED
    elif form not in DOMESTIC_ANNUAL_FORMS:
        usable, reason = False, ADR_BASIS_UNKNOWN
    elif quote != currency:
        usable, reason = False, CURRENCY_MISMATCH
    return {
        "usable": usable,
        "reason": reason,
        "presentation_currency": currency,
        "quote_currency": quote,
        "annual_report_form": form,
        "price_source": (market or {}).get("source"),
        "price_series": (market or {}).get("price_series"),
        "session_boundary": SESSION_BOUNDARY,
        "price_cutoff": bound.isoformat(),
    }


# ---------------------------------------------------------------------------
# Capitalisation : par exercice (clôture d'exercice) et au comptant
# ---------------------------------------------------------------------------


def price_cutoff(now: datetime | None = None) -> date:
    """Dernière date pouvant porter une clôture, **horloge de New York**.

    ## Pourquoi une bordure, alors que #163 a mis la séance dans la clé

    #163 a refermé la contamination INTER-séance : une bougie partielle d'hier
    ne traverse plus la nuit. Elle dit elle-même ce qu'elle ne ferme pas —
    « une bougie partielle servie PENDANT sa propre séance ». Or ces trois
    routes cachent leur payload **24 h sous une clé qui ne porte aucune date
    de séance** : un défaut de cache en séance y figeait donc le prix d'une
    barre non close pour toute la durée du TTL. La clé protège la SÉRIE, pas
    le multiple qui en dérive.

    ## Pourquoi l'horloge de New York, et pas la règle calendaire de #162

    `watchlist.session_cutoff` retire toute séance datée du jour UTC parce que
    la watchlist sert des lignes de quatre fuseaux et n'a pas le droit à un
    second appel réseau par titre. **Ici la question ne se pose pas** : les
    trois routes passent par `_require_us_coverage`, donc leurs symboles
    vérifient `^[A-Z]{1,5}$`, et la devise de cotation doit déjà égaler la
    devise de présentation pour qu'un multiple soit servi. New York est dans
    `_MARKET_CLOSE_LOCAL`, donc la bordure n'y approxime rien.

    C'est le raccourci — et la justification — que
    `valuation.current_session` prend sous la même gate pour New York. On ne
    crée pas une quatrième règle de bordure : on réemploie la troisième. Depuis
    D50, `current_session` lit le calendrier XNYS parce qu'elle SERT sa date ;
    ici la borne ne fait que couper une série, qui n'a pas de barre un férié.

    Appliquée ici la règle calendaire coûterait **4 h de retard de plus** en
    heure d'été (3 h en hiver) sur chaque séance US, entre 16:00 et 20:00 ET.
    Mesure : `docs/phase0/multiple-courant-cloture.md`.

    ## Ce que la règle coûte, et il est nommé

    Le seuil de New York est à **16:00 PILE**, quand le dépôt mesure lui-même
    un dernier print régulier à **16:00:03** (`risk.py:272-276`). Trois
    secondes par séance où la barre peut encore bouger d'un print. Cette
    asymétrie est celle de `_MARKET_CLOSE_LOCAL`, elle est NOMMÉE et non
    réparée ici : élargir la table est un autre lot.
    """
    return last_closed_session_date(now)


def _period_end(series: _Series, year: int) -> str | None:
    """Fin d'exercice, prise sur le premier concept qui la porte."""
    for name in (SHARES_END, "assets", "stockholders_equity", "net_income"):
        point = series.point(name, year)
        if point and point.get("end"):
            return str(point["end"])
    for name in series.points:
        point = series.point(name, year)
        if point and point.get("end"):
            return str(point["end"])
    return None


def normalise_market(market: dict[str, Any] | None) -> dict[str, Any]:
    """Clôtures en `(date, Decimal)` et splits parsés — la normalisation de `/quality`.

    `quality.load_market` rend des dates ISO et des `float` ; `compute_quality`
    les convertit avant d'appeler les scores. On fait exactement la même
    conversion, avec le même `_parse_splits`, pour que les deux chemins voient
    la même série au bit près.
    """
    out = dict(market or {"status": "not_requested", "reason": None})
    if out.get("status") == SPLITS_ONLY:
        # D277 : un bloc sans base de prix porte quand même son plan, et
        # il se parse de la MÊME façon — `_parse_splits`, pas une seconde
        # écriture. Aucune clôture : `closes` reste absent, donc tout ce
        # qui en lit une trouve `None` et refuse comme avant.
        out["splits"] = _parse_splits(out.get("splits"))
        return out
    if out.get("status") != "loaded":
        return out
    out["closes"] = sorted(
        (d if isinstance(d, date) else date.fromisoformat(str(d)[:10]), Decimal(str(c)))
        for d, c in out.get("closes") or []
    )
    out["splits"] = _parse_splits(out.get("splits"))
    return out


def public_market(market: dict[str, Any]) -> dict[str, Any]:
    """Le bloc de marché SANS les séries — elles pèsent des centaines de Ko."""
    return {k: v for k, v in (market or {}).items() if k not in ("closes", "splits", "quote")}


def share_count_concept(series: _Series) -> tuple[str, str | None]:
    """Concept d'actions servi pour la CAPITALISATION, et sa raison de repli.

    `shares_outstanding_end` d'abord — les actions réellement en circulation à
    la clôture, la base de l'Altman Z d'origine. Mais **25 émetteurs du panel
    de 50 n'en ont aucun point** : KO, JNJ, PG, CVX, PEP, MRK, ABBV, T, VZ,
    MCD et la quasi-totalité des déposants étrangers ne taguent pas
    `CommonStockSharesOutstanding` hors dimension. Refuser là s'arrêterait
    coûterait le P/E de Coca-Cola, et le refus ne serait pas plus honnête —
    juste plus pauvre.

    Repli sur `shares_outstanding_diluted`, la moyenne pondérée DILUÉE de
    l'exercice, **et la base est SERVIE dans chaque capitalisation**
    (`shares_basis`). L'écart avec le nombre de clôture est celui des rachats
    de l'année, mesuré à 0,4 % (KO) à 2,3 % (AAPL) sur le panel — ce n'est pas
    la même grandeur, et c'est pourquoi elle est nommée plutôt que substituée
    en silence.

    Le choix se fait UNE FOIS pour l'émetteur, jamais année par année : une
    bande de multiples dont la base d'actions change en cours de route
    montrerait une marche qui n'existe pas.

    **Le repli se déclenche aussi sur une série TROP COURTE**, pas seulement
    sur une série vide : Walmart tague `CommonStockSharesOutstanding` sur 4
    exercices contre 19 pour la moyenne diluée, et une bande de 4 points
    n'a pas de quartile lisible — elle décrirait en plus une autre période que
    les séries affichées à côté. Seuil : **la moitié** des exercices couverts
    par la moyenne diluée. Sur les 30 émetteurs US du panel, il ne fait basculer
    que WMT (4/19) et EOG (6/19) ; AAPL (18/19), NEE (16/19) et LMT (14/18)
    restent sur le nombre de clôture, donc sur exactement la même base que
    l'Altman Z de `/quality`.

    **Et quand le DERNIER exercice a été retiré** parce que l'émetteur y
    déposait ses actions émises (D160) : ce qui reste de la série peut couvrir
    la moitié des années, et le multiple courant sortirait `null`.

    **Et quand la série de clôture s'est ARRÊTÉE avant le dernier exercice**
    (D166 : `BSX`, rien depuis 2019), seulement si la page de garde du dernier
    rapport annuel et les exercices communs confirment la moyenne diluée à 10 %
    (`xbrl_facts._check_stopped_shares`). Sinon la capitalisation reste `null`.
    """
    end_years = len(series.values.get(SHARES_END) or {})
    diluted_years = len(series.values.get(SHARES_DILUTED) or {})
    if diluted_years and max(series.values[SHARES_DILUTED]) in series.issued_share_years:
        return SHARES_DILUTED, "period_end_share_count_is_issued_shares"
    if end_years and end_years * 2 >= diluted_years:
        if series.diluted_count_confirmed:
            return SHARES_DILUTED, "period_end_share_count_stopped_and_diluted_count_confirmed"
        return SHARES_END, None
    if diluted_years:
        return SHARES_DILUTED, (
            "no_period_end_share_count" if not end_years
            else "period_end_share_count_covers_fewer_than_half_the_years"
        )
    return SHARES_END, NO_SHARE_COUNT


def capitalisation(
    series: _Series,
    year: int,
    concept: str,
    market: dict[str, Any] | None,
    currency: str | None,
    at: str = "fiscal_year_end",
    period_end: str | None = None,
    until: date | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Capitalisation d'un exercice, ou (None, raison).

    Généralise `quality_scores.market_value_of_equity` sur deux axes, et sur
    deux seulement — le reste est identique, un test vérifie l'égalité **au bit
    près** sur le cas commun plutôt qu'un nombre écrit à la main :

    1. **le concept d'actions** (`shares_outstanding_end` ou son repli), parce
       que la moitié des émetteurs ne publie pas le premier ;
    2. **la date du cours** — `fiscal_year_end` reconstitue la capitalisation
       HISTORIQUE d'un exercice, `latest` répond à « cher AUJOURD'HUI ».

    Les trois exigences ne bougent pas : devise de cotation = devise de
    présentation (aucune conversion), rapport domestique (un 20-F cote en ADR),
    et **les deux nombres dans la même base** — la clôture yfinance est
    rétro-ajustée jusqu'à aujourd'hui, le nombre d'actions est dans la base de
    son dépôt, d'où `prix = clôture × Π(splits postérieurs au dépôt)`.

    **`until` est la BORDURE, et son défaut EST la garde** — jamais « pas de
    borne ». Un appelant qui ne passe rien obtient `price_cutoff()`, comme
    `watchlist.parse_closes` depuis #162. Elle s'applique aux DEUX branches,
    et c'est ce qui rend l'invariant total : aucune clôture postérieure à la
    dernière séance close ne peut entrer dans une capitalisation, quel que
    soit le `at`. Sur la branche `fiscal_year_end` c'est, par construction, un
    no-op — une fin d'exercice est toujours antérieure — et un test le vérifie
    plutôt que de l'affirmer.

    Ce que la bordure ferme sur `latest` : `closes[-1]` servait la DERNIÈRE
    LIGNE de la série, c'est-à-dire la barre EN COURS pendant une séance. Le
    payload l'étiquetait pourtant `price_series:
    "close_split_adjusted_only"`, `price_close_split_adjusted` et
    `price_date` — trois noms qui promettent une clôture.
    """
    if not market or market.get("status") != "loaded":
        return None, (market or {}).get("reason") or MARKET_NOT_LOADED
    if market.get("quote_currency") != currency:
        return None, CURRENCY_MISMATCH
    point = series.point(concept, year)
    if point is None:
        return None, NO_SHARE_COUNT
    if str(point.get("form") or "") not in DOMESTIC_ANNUAL_FORMS:
        return None, ADR_BASIS_UNKNOWN
    closes: list[tuple[date, Decimal]] = market.get("closes") or []
    if not closes:
        return None, "no_price_history"

    # LA BORDURE. Elle coupe la série une seule fois, avant les deux branches.
    bound = price_cutoff() if until is None else until
    closes = closes[: bisect_right([d for d, _ in closes], bound)]
    if not closes:
        return None, NO_CLOSED_SESSION

    if at == "latest":
        close_date, close = closes[-1]
    else:
        if not period_end:
            return None, "fiscal_period_end_unknown"
        end = date.fromisoformat(period_end[:10])
        index = bisect_right([d for d, _ in closes], end) - 1
        if index < 0 or (end - closes[index][0]).days > PRICE_MAX_GAP_DAYS:
            return None, NO_PRICE
        close_date, close = closes[index]

    factor = _split_factor(market.get("splits") or [], point["filed"], None)
    price = close * factor
    shares = Decimal(str(point["value"]))
    return {
        "value": float(price * shares),
        "price": float(price),
        "price_close_split_adjusted": float(close),
        "price_date": close_date.isoformat(),
        "split_factor_since_filing": float(factor),
        "shares": float(shares),
        "shares_basis": concept,
        "shares_filed": point["filed"],
        "price_source": market.get("source"),
        "price_series": market.get("price_series"),
    }, None


def quoted_market_cap(quote: dict[str, Any] | None) -> dict[str, Any]:
    """La capitalisation de la cotation, avec son cours, son heure et sa source.

    Son nombre d'actions n'est PAS repris : il ne remplace jamais le nôtre (D163).
    """
    q = quote or {}
    at = q.get("regularMarketTime")
    reason = None
    if not q.get("regularMarketPrice"):
        reason = "quote_unreadable"
    elif not q.get("marketCap"):
        reason = "quote_without_market_cap"
    return {
        "value": q.get("marketCap") or None,
        "price": q.get("regularMarketPrice") or None,
        "currency": q.get("currency"),
        "priced_at": datetime.fromtimestamp(at, timezone.utc).isoformat() if at else None,
        "source": "yfinance",
        "reason": reason,
    }


def market_cap_check(
    served: dict[str, Any] | None, quoted: dict[str, Any], currency: str | None
) -> dict[str, Any]:
    """Les deux capitalisations côte à côte, et leur rapport AU MÊME COURS.

    Au même cours : en séance la cotation vit à un autre prix que notre clôture,
    et ce mouvement n'est pas un désaccord sur la société. Rien n'est retiré ni
    corrigé, et un côté illisible sort `unavailable`, sans rapport. Le rapport ne
    dit pas LEQUEL des deux se trompe : la page de garde donne raison à la
    cotation sur `EG`, à notre nombre sur `FOXA`.
    """
    reason = "no_served_market_value" if served is None else quoted["reason"]
    if reason is None and quoted["currency"] != currency:
        reason = "quote_currency_differs"
    ratio = None
    if reason is None:
        ratio = (served["value"] / served["price_close_split_adjusted"]) / (
            quoted["value"] / quoted["price"]
        )
    return {
        "status": MARKET_CAP_UNAVAILABLE if ratio is None else MARKET_CAP_COMPARED,
        "reason": reason,
        "ratio": ratio,
        "served_value": served["value"] if served else None,
        "quoted": {k: v for k, v in quoted.items() if k != "reason"},
    }


# ---------------------------------------------------------------------------
# Bloc 1 — rendement pour l'actionnaire et dilution
# ---------------------------------------------------------------------------


def shares_concept_served(series: _Series) -> tuple[str, str | None]:
    """Concept d'actions servi pour la DILUTION, et sa raison de repli.

    Le choix se fait UNE FOIS pour toute la série, jamais année par année :
    un repli ponctuel ferait apparaître une relution artificielle l'année du
    changement de base — la moyenne diluée dépasse toujours la base.
    """
    if series.has_any(SHARES_DILUTED):
        return SHARES_DILUTED, None
    if series.has_any(SHARES_BASIC):
        return SHARES_BASIC, "diluted_share_count_unavailable"
    return SHARES_DILUTED, "no_share_count"


def _previous_in_one_split_basis(
    series: _Series,
    shares_concept: str,
    year: int,
    previous: Decimal | None,
    splits: list[tuple[date, Decimal]] | None,
) -> tuple[Decimal | None, Decimal | None, str | None]:
    """Remet l'exercice précédent dans la base de split de l'exercice courant — D260.

    **Le défaut qu'elle referme était SERVI en production.** Mesuré au MCP le
    2026-12-25 : AAPL exercice 2018 rendait `change_pct` **+280,84 %** et
    `direction: dilution` — c'est la division 4:1 du 2020-08-31, pas une
    émission. Apple rachetait ses actions.

    La cause est que **les deux nombres viennent de DEUX dépôts différents** :
    l'exercice t−1 est repris en comparatif du rapport de t, l'exercice t dans
    celui de t+1. Mesuré sur la série réelle :

        2017 : 5 251 692 000, déposé 2019-10-31  (AVANT le split)
        2018 : 20 000 435 000, déposé 2020-10-30 (APRÈS)

    Un split entre les deux dépôts change donc la base **d'un seul des deux
    nombres**, et le quotient est faux du rapport du split. C'est la règle que
    `CLAUDE.md` écrit déjà pour l'Altman Z — « dès qu'un nombre d'actions daté
    rencontre un prix rétro-ajusté, le produit est faux du ratio » — rencontrée
    ici sur deux nombres d'actions plutôt que sur un prix.

    **Rien n'est réécrit : `_split_factor` est le helper partagé**, déjà importé
    par ce module et déjà employé plus haut pour la base de la capitalisation.
    `quality_scores.c_shares` corrigeait exactement ce piège depuis toujours ;
    ce site l'avait simplement omis. Une seconde écriture de l'ajustement serait
    la divergence que le dépôt proscrit.

    **Sans plan de splits, PAS de variation** — jamais la variation non
    redressée. Un `null` nommé est honnête ; un chiffre faux de 280 points ne
    l'est pas. Même choix que `c_shares`, pour la même raison.
    """
    if previous is None:
        return None, None, None
    point_now = series.point(shares_concept, year)
    point_before = series.point(shares_concept, year - 1)
    filed_now = (point_now or {}).get("filed")
    filed_before = (point_before or {}).get("filed")
    if not filed_now or not filed_before:
        # Chemin yfinance : `filed` est `null` partout, donc aucun split n'est
        # datable. La source y sert en revanche UNE SEULE base, la courante —
        # il n'y a pas deux dépôts à raccorder. On compare tel quel.
        return previous, None, None
    if splits is None:
        return None, None, "split_plan_unavailable"
    if filed_now >= filed_before:
        factor = _split_factor(splits, filed_before, filed_now)
    else:
        # Un comparatif déposé APRÈS le point courant : l'ajustement s'inverse,
        # comme dans `c_shares`.
        factor = 1 / _split_factor(splits, filed_now, filed_before)
    return previous * Decimal(factor), Decimal(factor), None


def shareholder_year(
    series: _Series,
    year: int,
    shares_concept: str,
    market_value: dict[str, Any] | None,
    market_value_reason: str | None,
    splits: list[tuple[date, Decimal]] | None = None,
) -> dict[str, Any]:
    """Un exercice du bloc « rendement pour l'actionnaire »."""
    dividends = series.value("dividends_paid", year)
    repurchases = series.value("share_repurchases", year)
    issuance = series.value("share_issuance_proceeds", year)

    if repurchases is None:
        net_buybacks, basis = None, None
    elif issuance is None:
        net_buybacks, basis = repurchases, GROSS_ONLY
    else:
        net_buybacks, basis = repurchases - issuance, NET_OF_ISSUANCE

    cash_returned = None
    if dividends is not None and net_buybacks is not None:
        cash_returned = dividends + net_buybacks
    elif dividends is not None and not series.has_any("share_repurchases"):
        # L'émetteur ne rachète pas d'actions du tout : le dividende EST le
        # montant rendu. Distinct d'un rachat non tagué sur une seule année.
        cash_returned = dividends

    mv = Decimal(str(market_value["value"])) if market_value else None

    def yield_block(name: str, numerator: Decimal | None, definition: str) -> dict[str, Any]:
        local = _Inputs(series, year)
        if numerator is None:
            local.mark_missing(f"{name}[{year}]")
            return _block(None, local, definition, status=MISSING_INPUTS)
        if mv is None:
            return _block(None, None, definition, status=UNDEFINED,
                          reason=market_value_reason or MARKET_NOT_LOADED)
        if mv <= 0:
            return _block(None, None, definition, status=UNDEFINED,
                          reason="non_positive_market_value")
        return _block(_div(numerator, mv), None, definition, status=COMPUTED)

    # Taux de distribution : jamais sur une perte. Un taux de 1 200 % sur un
    # résultat de 1 M$ et un taux négatif sur une perte sont tous deux du bruit.
    # Un lecteur par ratio : partagé, `TTAN` nommait les rachats comme manquants
    # sous un quotient qui ne les lit pas (D168).
    inputs = _Inputs(series, year)
    inputs("dividends_paid")
    net_income = inputs("net_income")
    if dividends is None or net_income is None:
        payout = _block(None, inputs, "dividendes versés / résultat net",
                        status=MISSING_INPUTS)
    elif net_income <= 0:
        payout = _block(None, None, "dividendes versés / résultat net",
                        status=UNDEFINED, reason="non_positive_net_income")
    else:
        payout = _block(_div(dividends, net_income), None,
                        "dividendes versés / résultat net", status=COMPUTED)

    # Couverture du dividende par le flux de trésorerie libre. La BASE est le
    # dividende : un dividende nul n'a pas de couverture (division par zéro,
    # pas « couverture infinie »). Le flux libre, LUI, peut être négatif — une
    # couverture de −0,3× est une information, pas une absurdité.
    inputs = _Inputs(series, year)
    inputs("dividends_paid")
    ocf = inputs("operating_cash_flow")
    capex = inputs("capex")
    fcf = ocf - capex if ocf is not None and capex is not None else None
    if dividends is None or fcf is None:
        coverage = _block(None, inputs, "(flux d'exploitation − capex) / dividendes versés",
                          status=MISSING_INPUTS, free_cash_flow=None)
    elif dividends <= 0:
        coverage = _block(None, None, "(flux d'exploitation − capex) / dividendes versés",
                          status=UNDEFINED, reason="no_dividend_paid",
                          free_cash_flow=float(fcf))
    else:
        coverage = _block(_div(fcf, dividends), None,
                          "(flux d'exploitation − capex) / dividendes versés",
                          status=COMPUTED, free_cash_flow=float(fcf))

    shares = series.value(shares_concept, year)
    previous = series.value(shares_concept, year - 1)
    previous_adjusted, split_factor, change_reason = _previous_in_one_split_basis(
        series, shares_concept, year, previous, splits
    )
    change = None
    if (
        shares is not None
        and previous_adjusted is not None
        and previous_adjusted > 0
    ):
        change = _div(shares - previous_adjusted, previous_adjusted)
    direction = None
    if change is not None:
        direction = "dilution" if change > 0 else ("accretion" if change < 0 else "stable")

    return {
        "year": year,
        "period_end": _period_end(series, year),
        "dividends_paid": float(dividends) if dividends is not None else None,
        "share_repurchases_gross": float(repurchases) if repurchases is not None else None,
        "share_issuance_proceeds": float(issuance) if issuance is not None else None,
        "net_buybacks": {
            "value": float(net_buybacks) if net_buybacks is not None else None,
            "basis": basis,
        },
        "cash_returned_to_shareholders": (
            float(cash_returned) if cash_returned is not None else None
        ),
        "market_value_of_equity": market_value,
        "shareholder_yield": yield_block(
            "cash_returned", cash_returned,
            "(dividendes versés + rachats nets) / capitalisation",
        ),
        "dividend_yield": yield_block(
            "dividends_paid", dividends, "dividendes versés / capitalisation",
        ),
        "buyback_yield": yield_block(
            "net_buybacks", net_buybacks, "rachats nets / capitalisation",
        ),
        "payout_ratio": payout,
        "fcf_dividend_coverage": coverage,
        "shares": {
            "concept": shares_concept,
            "value": float(shares) if shares is not None else None,
            # `previous` reste le nombre TEL QUE DÉPOSÉ, et `previous_adjusted`
            # celui qui a servi au calcul. Remplacer le premier cacherait le
            # redressement ; ne servir que lui laisserait le lecteur refaire la
            # division à la main et retomber sur le défaut.
            "previous": float(previous) if previous is not None else None,
            "previous_adjusted": (
                float(previous_adjusted) if previous_adjusted is not None else None
            ),
            "split_factor_between_filings": (
                float(split_factor) if split_factor is not None else None
            ),
            "change_pct": float(change * 100) if change is not None else None,
            "change_unavailable_reason": change_reason,
            "direction": direction,
        },
    }


def compute_shareholder_returns(
    fundamentals: dict[str, Any],
    market: dict[str, Any] | None,
    until: date | None = None,
) -> dict[str, Any]:
    """Payload `/shareholder-returns` : un bloc par exercice, du plus récent.

    **Cette route ne croise AUCUN prix courant** : ses capitalisations sont
    toutes `at="fiscal_year_end"`. `until` n'y change donc rien, et il est
    passé pour que `price_basis` nomme la même règle que les deux autres
    routes — un test verrouille l'identité du payload avec et sans borne.
    """
    series = _Series(fundamentals or {})
    currency = (fundamentals or {}).get("currency")
    market = normalise_market(market)
    bound = price_cutoff() if until is None else until
    basis = price_basis(fundamentals, market, bound)
    concept, fallback_reason = shares_concept_served(series)
    cap_concept, cap_reason = share_count_concept(series)

    years = sorted(
        {
            y
            for name in ("dividends_paid", "share_repurchases", "net_income",
                         "operating_cash_flow", concept)
            for y in (series.values.get(name) or {})
        },
        reverse=True,
    )

    rows: list[dict[str, Any]] = []
    for year in years:
        mv, reason = capitalisation(
            series, year, cap_concept, market, currency,
            at="fiscal_year_end", period_end=_period_end(series, year),
            until=bound,
        )
        rows.append(
            shareholder_year(
                series, year, concept, mv, reason,
                splits=market.get("splits"),
            )
        )

    computed = sum(1 for r in rows if r["shareholder_yield"]["status"] == COMPUTED)
    if not rows:
        status = MISSING_INPUTS
    elif computed == len(rows):
        status = COMPUTED
    elif computed:
        status = PARTIAL
    else:
        status = UNDEFINED if not basis["usable"] else MISSING_INPUTS

    used = [
        "dividends_paid", "share_repurchases", "share_issuance_proceeds",
        "net_income", "operating_cash_flow", "capex", concept, cap_concept,
    ]
    return {
        "currency": currency,
        "shares_concept": concept,
        "shares_concept_reason": fallback_reason,
        "market_value_share_basis": cap_concept,
        "market_value_share_basis_reason": cap_reason,
        "price_basis": basis,
        "market_data": public_market(market),
        "status": status,
        "years": rows,
        "coverage": {
            "years_served": len(rows),
            "years_min": min(years) if years else None,
            "years_max": max(years) if years else None,
            "years_with_shareholder_yield": computed,
            "inputs_used": sorted(set(used)),
            "inputs_missing": sorted(
                {name for name in used if not series.has_any(name)}
            ),
        },
        "definitions": {
            "shareholder_yield": "(dividendes versés + rachats nets) / capitalisation",
            "net_buybacks": (
                "rachats bruts − produit d'émission d'actions quand l'émetteur "
                "le tague, sinon rachats bruts (`basis` le dit)"
            ),
            "payout_ratio": "dividendes versés / résultat net",
            "fcf_dividend_coverage": "(flux d'exploitation − capex) / dividendes versés",
            "shares_change_pct": (
                f"variation du nombre d'actions ({concept}) d'un exercice à "
                "l'autre, en pourcentage"
            ),
            "source": FORMULA_DOC,
        },
    }


# ---------------------------------------------------------------------------
# Bloc 2 — bandes historiques de multiples
# ---------------------------------------------------------------------------


def _multiples_for(
    series: _Series,
    year: int,
    market_value: Decimal | None,
    market_reason: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Les quatre multiples d'un exercice, chacun avec son statut.

    **L'absence de capitalisation et la base négative sont deux refus
    distincts, et le second ne doit jamais masquer le premier.** Un P/E nul
    parce que la devise de cotation diffère de la devise de présentation ne dit
    PAS que le résultat est négatif — c'était le défaut de la première version,
    et il aurait fait lire « JPMorgan perd de l'argent » à qui n'a pas de prix.
    """
    out: dict[str, dict[str, Any]] = {}

    def emit(name: str, base: Decimal | None, missing: list[str],
             negative_reason: str) -> None:
        definition = MULTIPLE_DEFINITIONS[name]
        if market_value is None:
            out[name] = _block(None, None, definition, status=UNDEFINED,
                               reason=market_reason or MARKET_NOT_LOADED)
            return
        if base is None:
            local = _Inputs(series, year)
            for label in missing:
                local.mark_missing(label)
            out[name] = _block(None, local, definition, status=MISSING_INPUTS)
            return
        if base <= 0:
            out[name] = _block(None, None, definition, status=UNDEFINED,
                               reason=negative_reason)
            return
        out[name] = _block(_div(market_value, base), None, definition, status=COMPUTED)

    net_income = series.value("net_income", year)
    emit("pe", net_income, [f"net_income[{year}]"], "non_positive_earnings")

    ocf = series.value("operating_cash_flow", year)
    capex = series.value("capex", year)
    fcf = ocf - capex if ocf is not None and capex is not None else None
    missing = [f"{n}[{year}]" for n, v in (("operating_cash_flow", ocf), ("capex", capex))
               if v is None]
    emit("pfcf", fcf, missing, "non_positive_free_cash_flow")

    equity = series.value("stockholders_equity", year)
    emit("pb", equity, [f"stockholders_equity[{year}]"], "non_positive_equity")

    # EV/EBITDA. La dette courante passe par `resolve_current_debt` : le total
    # s'il existe, sinon la composante publiée SEULE — jamais une somme, les
    # trois concepts se recouvrant chez 22,5 % des émetteurs qui les portent.
    operating = series.value("operating_income", year)
    da = series.value("depreciation_amortization", year)
    ebitda = operating + da if operating is not None and da is not None else None
    current_debt, debt_basis, debt_reason = resolve_current_debt(series, year)
    lt_debt = series.value("long_term_debt", year)
    cash = series.value("cash_and_equivalents", year)
    missing = [f"{n}[{year}]" for n, v in (
        ("operating_income", operating), ("depreciation_amortization", da),
        ("long_term_debt", lt_debt), ("cash_and_equivalents", cash),
    ) if v is None]
    definition = MULTIPLE_DEFINITIONS["ev_ebitda"]
    if market_value is None:
        out["ev_ebitda"] = _block(None, None, definition, status=UNDEFINED,
                                  reason=market_reason or MARKET_NOT_LOADED)
    elif missing:
        local = _Inputs(series, year)
        for label in missing:
            local.mark_missing(label)
        out["ev_ebitda"] = _block(None, local, definition, status=MISSING_INPUTS)
    elif ebitda is None or ebitda <= 0:
        out["ev_ebitda"] = _block(None, None, definition, status=UNDEFINED,
                                  reason="non_positive_ebitda")
    else:
        # `current_debt` peut être None sans faute : 57 % des émetteurs à
        # bilan classé ne taguent AUCUN des trois concepts de dette courante.
        # On ne le compte pas comme manquant — on le dit dans `current_debt_basis`.
        ev = market_value + lt_debt + (current_debt or Decimal(0)) - cash
        if ev <= 0:
            out["ev_ebitda"] = _block(None, None, definition, status=UNDEFINED,
                                      reason="non_positive_enterprise_value")
        else:
            out["ev_ebitda"] = _block(
                _div(ev, ebitda), None, definition, status=COMPUTED,
                enterprise_value=float(ev), ebitda=float(ebitda),
                current_debt=float(current_debt) if current_debt is not None else None,
                current_debt_basis=debt_basis, current_debt_reason=debt_reason,
            )
    return out


def earnings_check(
    net: Any, operating: Any, reason: str | None = None
) -> dict[str, Any]:
    """Le bénéfice que divise le P/E dépasse-t-il le résultat d'exploitation (D228-3) ?

    L'impôt et les intérêts se retranchent entre les deux lignes : au-dessus, le
    bénéfice contient autre chose (titres, cession, crédit d'impôt). Aucun seuil,
    aucun publié n'ayant été lu. Sur 11 218 exercices, un bénéfice signalé perd au
    moins 25 % l'année suivante 56 fois sur 100, contre 24 pour les autres.
    `None` n'est pas « rien à signaler » : `reason` dit pourquoi on ne sait pas.
    """
    if net is None or operating is None:
        reason = reason or MISSING_INPUTS
    elif net <= 0:
        reason = "non_positive_earnings"
    return {
        "net_income": None if net is None else float(net),
        "operating_income": None if operating is None else float(operating),
        "net_exceeds_operating": None if reason else bool(net > operating),
        "reason": reason,
    }


def trailing_reason(trailing: dict[str, Any] | None, until: date) -> str | None:
    """Pourquoi la fenêtre de douze mois n'est pas servie ; `None` si elle l'est."""
    cells = (trailing or {}).get("concepts") or {}
    if not cells:
        return (trailing or {}).get("reason") or TTM_NOT_LOADED
    at_close = any(c["basis"] == FISCAL_YEAR for c in cells.values())
    limit = TTM_MAX_AGE_FISCAL_YEAR if at_close else TTM_MAX_AGE_ROLLED
    if (until - date.fromisoformat(trailing["end"])).days > limit:
        return TTM_TOO_OLD
    return None


def trailing_multiples(
    series: _Series,
    year: int,
    trailing: dict[str, Any] | None,
    market_value: Decimal | None,
    market_reason: str | None,
    until: date,
) -> dict[str, Any]:
    """P/E, P/FCF et EV/EBITDA sur douze mois PROUVÉS (`xbrl_ttm`), même formules.

    Seuls les flux changent : la capitalisation, la dette et la trésorerie restent
    celles du point courant (`balance_sheet_year`). Le P/B n'a pas de flux, donc
    pas de version sur douze mois.
    """
    cells = (trailing or {}).get("concepts") or {}
    end = (trailing or {}).get("end")
    reason = trailing_reason(trailing, until)
    out: dict[str, Any] = {
        "window_end": end, "reason": reason, "balance_sheet_year": year,
        "inputs": {name: cell["value"] for name, cell in cells.items()},
    }
    if reason is not None:
        out["multiples"] = {
            name: _block(None, None, MULTIPLE_DEFINITIONS[name], status=MISSING_INPUTS,
                         reason=reason)
            for name in TTM_INPUTS
        }
        out["earnings_check"] = earnings_check(None, None, reason)
        return out
    net, operating = cells["net_income"], cells["operating_income"]
    out["earnings_check"] = earnings_check(
        net["value"], operating["value"], net["reason"] or operating["reason"]
    )
    rolled = copy.copy(series)
    rolled.values = {**series.values, **{
        name: {} if cell["value"] is None else {year: Decimal(str(cell["value"]))}
        for name, cell in cells.items()
    }}
    blocks = _multiples_for(rolled, year, market_value, market_reason)
    for name, inputs in TTM_INPUTS.items():
        if blocks[name]["status"] == MISSING_INPUTS:
            blocks[name]["reason"] = next(
                (cells[i]["reason"] for i in inputs if cells[i]["reason"]), None
            )
    out["multiples"] = {name: blocks[name] for name in TTM_INPUTS}
    return out


def _quantile(sorted_values: list[float], q: float) -> float | None:
    """Quantile par interpolation linéaire — la définition de `numpy.percentile`.

    Écrite ici plutôt qu'importée : le module doit rester stdlib pur, et
    `statistics.quantiles` n'expose pas la même méthode d'interpolation (elle
    utilise `n+1`, ce qui décale les quartiles sur de petits échantillons —
    exactement notre cas, dix à vingt points).
    """
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = q * (len(sorted_values) - 1)
    low = int(position)
    high = min(low + 1, len(sorted_values) - 1)
    weight = position - low
    return sorted_values[low] * (1 - weight) + sorted_values[high] * weight


def percentile_of(sorted_values: list[float], value: float | None) -> float | None:
    """Rang du point courant dans sa propre distribution, en pourcentage.

    Définition servie, parce qu'il en existe plusieurs : **part des valeurs
    historiques inférieures ou égales**, bornes comprises. Un multiple courant
    au-dessus de tout son historique sort à 100, au-dessous à 0. La
    distribution n'inclut PAS le point courant : il est calculé au dernier
    cours connu, elle est faite de clôtures d'exercice.
    """
    if value is None or not sorted_values:
        return None
    below = sum(1 for v in sorted_values if v <= value)
    return round(100.0 * below / len(sorted_values), 1)


def _distribution(history: list[dict[str, Any]], name: str,
                  current: float | None, ttm: float | None) -> dict[str, Any]:
    values = sorted(
        row["multiples"][name]["value"]
        for row in history
        if row["multiples"][name]["value"] is not None
    )
    return {
        "n": len(values),
        "long_history": len(values) >= LONG_HISTORY_YEARS,
        "min": values[0] if values else None,
        "q1": _quantile(values, 0.25),
        "median": _quantile(values, 0.5),
        "q3": _quantile(values, 0.75),
        "max": values[-1] if values else None,
        "current_percentile": percentile_of(values, current),
        "ttm_percentile": percentile_of(values, ttm),
    }


def compute_valuation_bands(
    fundamentals: dict[str, Any],
    market: dict[str, Any] | None,
    until: date | None = None,
) -> dict[str, Any]:
    """Payload `/valuation-bands` : un multiple par exercice, plus sa distribution.

    `until` borne le prix du point COURANT à la dernière séance close
    (cf. `price_cutoff`). L'historique n'en dépend pas : il ne lit que des
    clôtures d'exercice, toutes antérieures.
    """
    series = _Series(fundamentals or {})
    currency = (fundamentals or {}).get("currency")
    market = normalise_market(market)
    bound = price_cutoff() if until is None else until
    basis = price_basis(fundamentals, market, bound)
    cap_concept, cap_reason = share_count_concept(series)

    years = sorted(
        {
            y
            for name in ("net_income", "stockholders_equity", "operating_cash_flow",
                         "operating_income")
            for y in (series.values.get(name) or {})
        },
        reverse=True,
    )

    history: list[dict[str, Any]] = []
    for year in years:
        mv, reason = capitalisation(
            series, year, cap_concept, market, currency,
            at="fiscal_year_end", period_end=_period_end(series, year),
            until=bound,
        )
        value = Decimal(str(mv["value"])) if mv else None
        history.append({
            "year": year,
            "period_end": _period_end(series, year),
            "market_value_of_equity": mv,
            "market_value_reason": reason,
            "multiples": _multiples_for(series, year, value, reason),
        })

    # Le point COURANT : les fondamentaux du dernier exercice disponible, à la
    # clôture de la DERNIÈRE SÉANCE CLOSE. C'est la seule façon de répondre
    # « cher aujourd'hui » sans prévision — on ne projette rien, on reprend le
    # dernier chiffre publié. Et pas « la dernière ligne de la série » : une
    # barre en cours de séance n'est pas une clôture, alors que les trois noms
    # servis en annoncent une (cf. `capitalisation`).
    current: dict[str, Any] = {"year": None, "market_value_of_equity": None,
                               "reason": MARKET_NOT_LOADED, "multiples": {}}
    if years:
        spot, reason = capitalisation(
            series, years[0], cap_concept, market, currency, at="latest",
            until=bound,
        )
        value = Decimal(str(spot["value"])) if spot else None
        current = {
            "year": years[0],
            "market_value_of_equity": spot,
            "reason": reason,
            "multiples": _multiples_for(series, years[0], value, reason),
        }
    current["earnings_check"] = earnings_check(
        *(series.value(name, years[0]) if years else None
          for name in ("net_income", "operating_income"))
    )
    current["market_cap_check"] = market_cap_check(
        current["market_value_of_equity"], quoted_market_cap(market.get("quote")), currency
    )

    current_ttm: dict[str, Any] = {
        "window_end": None, "reason": MISSING_INPUTS, "balance_sheet_year": None,
        "inputs": {}, "multiples": {}, "earnings_check": earnings_check(None, None),
    }
    if years:
        spot = current["market_value_of_equity"]
        current_ttm = trailing_multiples(
            series, years[0], fundamentals.get("trailing_twelve_months"),
            Decimal(str(spot["value"])) if spot else None, current["reason"], bound,
        )

    bands = {}
    for name in MULTIPLE_DEFINITIONS:
        value = (current["multiples"].get(name) or {}).get("value")
        rolled = current_ttm["multiples"].get(name) or {}
        ttm, ttm_reason = rolled.get("value"), None
        if name not in TTM_INPUTS:
            ttm_reason = TTM_BALANCE_SHEET
        elif ttm is None:
            ttm_reason = rolled.get("reason") or rolled.get("status") or current_ttm["reason"]
        bands[name] = {
            "definition": MULTIPLE_DEFINITIONS[name],
            "current": value,
            "current_basis": LAST_FISCAL_YEAR,
            "ttm": ttm,
            "ttm_reason": ttm_reason,
            "distribution": _distribution(history, name, value, ttm),
        }

    served = sum(1 for b in bands.values() if b["distribution"]["n"])
    if not basis["usable"]:
        status = UNDEFINED
    elif served == len(bands):
        status = COMPUTED
    elif served:
        status = PARTIAL
    else:
        status = MISSING_INPUTS

    return {
        "currency": currency,
        "market_value_share_basis": cap_concept,
        "market_value_share_basis_reason": cap_reason,
        "price_basis": basis,
        "market_data": public_market(market),
        "status": status,
        "as_of": (current.get("market_value_of_equity") or {}).get("price_date"),
        "bands": bands,
        "current": current,
        "current_ttm": current_ttm,
        "history": history,
        "coverage": {
            "years_served": len(history),
            "years_min": min(years) if years else None,
            "years_max": max(years) if years else None,
            "inputs_used": [
                "net_income", "stockholders_equity", "operating_cash_flow", "capex",
                "operating_income", "depreciation_amortization", "long_term_debt",
                "debt_current", "long_term_debt_current", "short_term_borrowings",
                "cash_and_equivalents", SHARES_END,
            ],
            "inputs_missing": sorted(
                name for name in (
                    "net_income", "stockholders_equity", "operating_cash_flow", "capex",
                    "operating_income", "depreciation_amortization", "long_term_debt",
                    "cash_and_equivalents", SHARES_END,
                ) if not series.has_any(name)
            ),
        },
        "definitions": {
            **MULTIPLE_DEFINITIONS,
            "current_percentile": (
                "part des clôtures d'exercice dont le multiple est inférieur ou "
                "égal au multiple courant, en pourcentage ; le multiple courant "
                "divise le dernier cours par les comptes du dernier exercice clos"
            ),
            "ttm": (
                "même formule, les flux étant ceux des douze derniers mois déposés "
                "(exercice + cumul de l'année en cours − même cumul un an plus tôt)"
            ),
            "ttm_percentile": "même rang, pour le multiple sur douze mois",
            "net_exceeds_operating": (
                "bénéfice net supérieur au résultat d'exploitation : une part vient "
                "d'ailleurs que de l'exploitation ; le multiple n'en est pas corrigé"
            ),
            "source": FORMULA_DOC,
        },
    }


# ---------------------------------------------------------------------------
# Bloc 3 — pairs et secteur
# ---------------------------------------------------------------------------


def current_multiples(
    fundamentals: dict[str, Any],
    market: dict[str, Any] | None,
    until: date | None = None,
) -> dict[str, float | None]:
    """Les quatre multiples COURANTS d'un émetteur, ou `null` chacun."""
    blocks = current_multiple_blocks(fundamentals, market, until)
    return {name: block["value"] for name, block in blocks.items()}


def _current_market_value(
    fundamentals: dict[str, Any], market: dict[str, Any], bound: date
) -> tuple[_Series, int | None, dict[str, Any] | None, str | None]:
    """Séries, dernier exercice, capitalisation au comptant et raison de son absence."""
    series = _Series(fundamentals or {})
    years = [
        y for name in ("net_income", "stockholders_equity") for y in (series.values.get(name) or {})
    ]
    if not years:
        return series, None, None, MISSING_INPUTS
    cap_concept, _ = share_count_concept(series)
    spot, reason = capitalisation(
        series, max(years), cap_concept, market, (fundamentals or {}).get("currency"),
        at="latest", until=bound,
    )
    return series, max(years), spot, reason


def current_market_cap_check(
    fundamentals: dict[str, Any],
    market: dict[str, Any] | None,
    until: date | None = None,
) -> dict[str, Any]:
    """`market_cap_check` de la capitalisation que `current_multiple_blocks` divise."""
    market = normalise_market(market)
    _, _, spot, _ = _current_market_value(
        fundamentals, market, price_cutoff() if until is None else until
    )
    return market_cap_check(
        spot, quoted_market_cap(market.get("quote")), (fundamentals or {}).get("currency")
    )


def current_multiple_blocks(
    fundamentals: dict[str, Any],
    market: dict[str, Any] | None,
    until: date | None = None,
) -> dict[str, dict[str, Any]]:
    """Les mêmes, chacun avec la RAISON de son absence (`None` s'il est servi).

    La raison était calculée puis jetée : `TTAN` servait `pe.target: null` sans
    un mot (MCP, 2026-12-05) ; sur neuf titres suivis, 13 cibles vides sur 36
    (`docs/phase0/raison-cible-vide.md`).

    Utilisée pour la cible ET pour chaque pair : un pair dont la devise de
    cotation diffère de sa devise de présentation, ou qui dépose un 20-F, rend
    quatre `null` et n'entre dans aucune médiane.

    **C'est le second consommateur du prix courant**, et il sert
    `/relative-valuation` : onze émetteurs par appel (la cible et ses dix
    pairs). Une médiane de pairs et une prime en % en dérivent, donc une barre
    non close y contamine un chiffre de COMPARAISON et pas seulement le
    chiffre de la cible. Même borne, même défaut.
    """
    market = normalise_market(market)
    bound = price_cutoff() if until is None else until

    def absent(reason: str) -> dict[str, dict[str, Any]]:
        return {name: {"value": None, "reason": reason} for name in MULTIPLE_DEFINITIONS}

    basis = price_basis(fundamentals, market, bound)
    if not basis["usable"]:
        return absent(basis["reason"])
    series, year, spot, reason = _current_market_value(fundamentals, market, bound)
    if year is None:
        return absent(MISSING_INPUTS)
    value = Decimal(str(spot["value"])) if spot else None
    computed = _multiples_for(series, year, value, reason)
    # Un montant non publié ne porte pas de `reason`, seulement son statut.
    return {
        name: {
            "value": block["value"],
            "reason": None if block["value"] is not None
            else block["reason"] or block["status"],
        }
        for name, block in computed.items()
    }


def current_ttm_blocks(
    fundamentals: dict[str, Any],
    market: dict[str, Any] | None,
    until: date | None = None,
) -> tuple[dict[str, dict[str, Any]], str | None, dict[str, Any]]:
    """Les mêmes sur douze mois PROUVÉS, le jour où la fenêtre s'arrête (D228-2) et
    le contrôle du bénéfice (`earnings_check`, D228-3).

    Un émetteur sans fenêtre prouvée rend `null` et sa raison, jamais son
    exercice : une médiane ne mélange pas deux bases.
    """
    market = normalise_market(market)
    bound = price_cutoff() if until is None else until
    basis = price_basis(fundamentals, market, bound)
    series, year, spot, reason = _current_market_value(fundamentals, market, bound)
    if not basis["usable"] or year is None:
        absent = basis["reason"] or MISSING_INPUTS
        return (
            {name: {"value": None, "reason": absent} for name in TTM_INPUTS},
            None,
            earnings_check(None, None, absent),
        )
    trailing = trailing_multiples(
        series, year, fundamentals.get("trailing_twelve_months"),
        Decimal(str(spot["value"])) if spot else None, reason, bound,
    )
    return {
        name: {
            "value": block["value"],
            "reason": None if block["value"] is not None
            else block["reason"] or block["status"],
        }
        for name, block in trailing["multiples"].items()
    }, trailing["window_end"], trailing["earnings_check"]


def peer_comparison(
    target: dict[str, float | None],
    peers: dict[str, dict[str, float | None]],
    target_reasons: dict[str, str | None] | None = None,
    names: Iterable[str] = MULTIPLE_DEFINITIONS,
) -> dict[str, Any]:
    """Médiane des pairs par multiple, et prime ou décote de la cible en %.

    La médiane est celle des pairs SEULS — la cible n'y entre pas, sinon elle
    tirerait sa propre référence vers elle. Un multiple dont moins de trois
    pairs sont calculables n'est pas servi : une « médiane » de deux points est
    une moyenne déguisée.
    """
    out: dict[str, Any] = {}
    for name in names:
        values = sorted(v for v in (p.get(name) for p in peers.values()) if v is not None)
        used = [s for s, p in sorted(peers.items()) if p.get(name) is not None]
        median = _quantile(values, 0.5) if len(values) >= 3 else None
        own = target.get(name)
        premium = None
        if median is not None and own is not None and median > 0:
            premium = round(100.0 * (own / median - 1.0), 1)
        out[name] = {
            "definition": MULTIPLE_DEFINITIONS[name],
            "target": own,
            "target_reason": None if own is not None
            else (target_reasons or {}).get(name),
            "peer_median": median,
            "peer_q1": _quantile(values, 0.25) if len(values) >= 3 else None,
            "peer_q3": _quantile(values, 0.75) if len(values) >= 3 else None,
            "peers_used": used,
            "premium_pct": premium,
            "reason": None if median is not None else "fewer_than_three_comparable_peers",
        }
    return out


# Les métriques dont un percentile SECTORIEL est calculable depuis `frames`.
# Toutes SANS PRIX, et ce n'est pas un choix de confort : `frames` rend un
# concept XBRL pour toutes les sociétés d'une période et ne porte AUCUN cours
# (ni aucun code SIC). Un percentile sectoriel de P/E demanderait une
# capitalisation par société, donc ~5 000 séries de prix. Mesuré et refusé.
SECTOR_METRIC_DEFINITIONS: dict[str, str] = {
    "payout_ratio": "dividendes versés / résultat net",
    "fcf_dividend_coverage": "(flux d'exploitation − capex) / dividendes versés",
    "shares_change_pct": "variation du nombre d'actions d'un exercice à l'autre, en %",
}

# D278 : ce que la métrique NE dit PAS, servi à côté de ce qu'elle dit. Une
# limite nommée dans le payload vaut mieux qu'un filtre — le dépôt proscrit
# les heuristiques d'absurdité, et les valeurs extrêmes sont ici RÉELLES.
SECTOR_METRIC_CAVEATS: dict[str, str | None] = {
    "payout_ratio": None,
    "fcf_dividend_coverage": None,
    "shares_change_pct": (
        "Aucun facteur de division n'est appliqué : les deux cadres SEC sont "
        "peuplés depuis des dépôts différents et ne portent aucune date de "
        "dépôt (D260). Ampleur MESURÉE sur l'exercice servi, pas estimée — "
        "cf. `population.split_shaped`. La queue de cette distribution vient "
        "surtout d'un DÉNOMINATEUR minuscule, pas d'une division : "
        "cf. `population.small_denominator`, et par secteur "
        "`population_sector.small_denominator`. Effet MESURÉ de cette queue sur "
        "le rang servi (D283, cadre 2024) : restreindre la population aux "
        "émetteurs d'au moins un million d'actions déplace le percentile de "
        "**4,70 points au plus** (Health Care, variation de +100 %) et la médiane "
        "de 0,72 point au plus — mais le TROISIÈME QUARTILE de 7,41 points de "
        "pourcentage (Health Care, 33,39 % contre 25,98 %). Le percentile servi "
        "porte sur la population RÉELLE et n'est jamais remplacé."
    ),
}

# Rapports de division courants, et leurs inverses pour les regroupements.
# La tolérance est ÉTROITE à dessein : une émission réelle qui atterrit à un
# demi-pour-cent d'un facteur 2 ou 10 EXACT est improbable, là où une division
# y tombe pile, aux arrondis du nombre d'actions déclaré près. Le compte
# MINORE donc, et c'est le bon sens de l'erreur : on ne veut pas compter une
# émission réelle comme une division.
SPLIT_RATIOS: tuple[float, ...] = (1.5, 2.0, 3.0, 4.0, 5.0, 10.0, 20.0)
SPLIT_TOLERANCE = 0.005

# En dessous, le rapport de deux nombres d'actions mesure surtout la petitesse
# du dénominateur. Mesuré sur l'exercice 2024 : le plus fort rapport du cadre
# part de UNE action (CIK 1852317, 1 -> 230 678 476, soit +23 067 847 500 %).
SMALL_DENOMINATOR_SHARES = 1_000_000


def split_shaped(ratio: float) -> float | None:
    """Le rapport de division dont `ratio` est indiscernable, ou `None`.

    Ne tranche RIEN : un émetteur dont le nombre d'actions double vraiment
    est ici indiscernable d'un deux-pour-un, et c'est précisément ce que la
    mesure dit — « de forme split », jamais « a fait un split ».
    """
    for base in SPLIT_RATIOS:
        for cible in (base, 1.0 / base):
            if abs(ratio / cible - 1.0) < SPLIT_TOLERANCE:
                return cible
    return None


def shares_change_population(
    shares: dict[int, float], shares_previous: dict[int, float]
) -> dict[str, Any]:
    """De quoi est faite la population sur laquelle le percentile est calculé.

    Calculée à CHAQUE construction du cadre, jamais figée dans un document :
    un chiffre écrit dans `docs/` est vrai le jour où il est écrit et faux au
    cadre suivant. C'est la même leçon que les compteurs d'outils MCP.
    """
    total = split = petit = 0
    par_ratio: dict[str, int] = {}
    for cik, now in shares.items():
        before = shares_previous.get(cik)
        if before is None or before <= 0:
            continue
        total += 1
        cible = split_shaped(now / before)
        if cible is not None:
            split += 1
            cle = f"{cible:g}"
            par_ratio[cle] = par_ratio.get(cle, 0) + 1
        if before < SMALL_DENOMINATOR_SHARES:
            petit += 1
    return {
        "issuers": total,
        "split_shaped": split,
        "split_shaped_pct": round(100.0 * split / total, 4) if total else None,
        "split_shaped_by_ratio": dict(sorted(par_ratio.items(), key=lambda kv: float(kv[0]))),
        "split_tolerance": SPLIT_TOLERANCE,
        "small_denominator": petit,
        "small_denominator_pct": round(100.0 * petit / total, 4) if total else None,
        "small_denominator_threshold_shares": SMALL_DENOMINATOR_SHARES,
    }


def sector_comparison(
    own: dict[str, float | None],
    distributions: dict[str, dict[str, Any]],
    own_reasons: dict[str, str | None] | None = None,
) -> dict[str, Any]:
    """Position de l'émetteur dans la distribution SECTORIELLE de chaque métrique."""
    out: dict[str, Any] = {}
    for name, definition in SECTOR_METRIC_DEFINITIONS.items():
        dist = distributions.get(name) or {}
        values = dist.get("values") or []
        value = own.get(name)
        # Sous vingt sociétés, ni percentile ni quartiles : `TTAN` servait une
        # « médiane du secteur » à 0 sur `n: 1` (D75). Même seuil que l'écran
        # secteurs (`/discovery/sectors/fundamentals`).
        enough = len(values) >= 20
        # Secteur assez grand et société vide : c'est SA cause qu'on sert. Sans
        # elle, `ADBE` sortait « — » à côté d'une médiane sur 105 sociétés (D167).
        own_reason = None if value is not None else (own_reasons or {}).get(name)
        out[name] = {
            "definition": definition,
            "caveat": SECTOR_METRIC_CAVEATS.get(name),
            "value": value,
            "n": len(values),
            "q1": _quantile(values, 0.25) if enough else None,
            "median": _quantile(values, 0.5) if enough else None,
            "q3": _quantile(values, 0.75) if enough else None,
            "percentile": percentile_of(values, value) if enough else None,
            "reason": own_reason if enough else "fewer_than_twenty_sector_issuers",
        }
    return out
