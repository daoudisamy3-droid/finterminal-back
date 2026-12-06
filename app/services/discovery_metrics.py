"""Le screener comme outil de DÉCOUVERTE : logique pure, aucun réseau, aucune base.

Ce module calcule ce que `scripts/refresh_discovery_metrics.py` écrit dans
`discovery_metrics`. Il ne redéfinit RIEN de ce qui existe déjà :

- les séries annuelles viennent de `xbrl_facts.extract_fundamentals` ;
- les ratios du screener restent ceux de `financial_metrics` ;
- les scores viennent de `quality_scores.compute_quality`, importés et non
  recopiés — deux implémentations du Piotroski divergeraient sur le critère
  d'émission d'actions sans qu'aucun test ne casse ;
- la dette courante passe par `quality_scores.resolve_current_debt`, donc elle
  ne s'additionne toujours jamais.

Ce qu'il ajoute, et qui n'existait nulle part : la **capitalisation en
montant**, et l'agrégation des jeux trimestriels d'initiés de la SEC.

La capitalisation, et les trois termes du produit
------------------------------------------------
`capitalisation = cours × actions × facteur de splits`.

Le troisième terme est celui qu'on oublie, et le dépôt l'a déjà payé trois
fois (module portefeuille, Altman Z de `/quality`, bandes de multiples de
`/relative-valuation`). Un nombre d'actions XBRL est dans la base de son
DÉPÔT ; une clôture d'aujourd'hui est dans la base d'AUJOURD'HUI. Mesuré le
2026-09-18 sur 600 émetteurs du périmètre : **40 (6,7 %) ont subi au moins un
split sur douze mois**, dont ALCE (1 pour 2 500) et ADTX (trois regroupements
successifs). Sans le facteur, la capitalisation d'ALCE serait 2 500 fois trop
grande — un résultat qui ne ressemble pas à une panne, seulement à une grosse
société.

Le `null` reste `null`
----------------------
Une capitalisation sans cours, sans actions ou sans facteur de splits
exploitable n'est pas zéro et n'est pas approchée : elle est absente. Un filtre
`min_market_cap` écarte alors l'émetteur, exactement comme `roe > 15` écarte un
ROE inconnu — la doctrine `null ≠ 0` appliquée au filtrage.
"""

from __future__ import annotations

import logging
import re
import statistics
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping, Sequence

from app.services import quality_scores
from app.services.edgar_smart_money import (
    form345_declaration,
    split_duplicate_transactions,
    split_plan_purchases,
)

logger = logging.getLogger(__name__)

# Version de FORME des lignes écrites par l'ingestion. Elle n'entre dans aucune
# clé de cache (rien n'est caché ici) : c'est une version DOCUMENTAIRE, au même
# titre que les `*_SHAPE_VERSION` du module portefeuille, pour dater un
# changement de contrat de la table.
DISCOVERY_SHAPE_VERSION = "v1"

# Bases d'actions possibles, de la plus fraîche à la plus ancienne. La base est
# SERVIE et jamais substituée en silence : `dei` est le nombre de la page de
# garde du dernier dépôt (quelques semaines), `xbrl_period_end` celui de la
# clôture d'exercice (jusqu'à douze mois), `xbrl_diluted_average` une MOYENNE
# d'exercice, qui n'est pas un encours.
SHARES_BASIS_COVER_PAGE = "dei_cover_page"
SHARES_BASIS_PERIOD_END = "xbrl_period_end"
SHARES_BASIS_DILUTED_AVERAGE = "xbrl_diluted_average"

SHARES_BASIS_ORDER: tuple[str, ...] = (
    SHARES_BASIS_COVER_PAGE,
    SHARES_BASIS_PERIOD_END,
    SHARES_BASIS_DILUTED_AVERAGE,
)

# Code de transaction Form 4 d'un ACHAT SUR LE MARCHÉ. Le seul retenu, et ce
# choix est la moitié de la mesure.
#
# Mesuré sur le jeu `2026q1` (103 733 transactions non dérivées) : `F`
# (retenue d'actions pour l'impôt) 27 019, `A` (attribution) 24 690, `S`
# (vente) 22 822, `M` (exercice d'option) 16 300, **`P` (achat) 5 935**. Compter
# `A` comme un achat ferait passer chaque attribution de RSU pour une
# conviction ; c'est exactement l'erreur que le vocabulaire de `/insiders`
# interdit.
INSIDER_BUY_CODE = "P"

# Prix par action aberrants (D46-1, `docs/phase0/prix-aberrants.md` §5) : la
# référence d'un achat est la médiane des AUTRES lignes au prix du marché
# (achat, vente, retenue fiscale) du même émetteur et du même titre du papier.
# Facteur et plafond fixés à D46-0, non retouchés ; jugés sur `2025q4` et
# `2025q3` non lus : 6 lignes écartées, 6 prix faux (un total dans la case du
# prix, une quantité recopiée, 1 377 $ pour 1,377 $). Sans le même papier,
# 5 000 $ par action de préférence (`PRHI`) passait pour aberrant.
MARKET_PRICE_CODES = frozenset({"P", "S", "F"})
ABERRANT_PRICE_FACTOR = Decimal(100)
ABERRANT_AMOUNT_CEILING = Decimal(100_000_000_000)

# Un autre papier que l'action (D47-2, `docs/phase0/papier-ordinaire.md` §5 et
# §8) : le tableau non dérivé du Form 4 porte aussi actions de préférence,
# obligations et bons. Liste tirée des catégories de titres, non du jeu ; jugée
# sur `2024q4` non lu : 66 lignes écartées, toutes un autre papier, aucun
# manqué. Les certificats de dépôt « American » sont l'action (ADS de `QFIN`,
# `SBSW`, `ZLAB`, `IPX`, `TOUR`) ; un libellé fait du seul nom de l'émetteur
# aussi (`ISD`, « PGIM High Yield Bond Fund, Inc. », écartée à tort par D47-1).
OTHER_PAPER_WORDS = frozenset(
    {
        "preferred", "preference", "pref", "note", "notes", "debenture",
        "debentures", "bond", "bonds", "warrant", "warrants",
    }
)
DEPOSITARY_WORDS = frozenset({"depositary", "depository"})
SHARE_DEPOSITARY_WORDS = frozenset({"american", "common", "ordinary"})

# Symboles SENTINELLES du jeu SEC, à écarter. Mesuré : `ISSUERTRADINGSYMBOL`
# vaut littéralement « NONE » sur 141 dépôts du jeu `2026q1` et « N/A » sur 34.
# Sans ce filtre, « NONE » serait le PREMIER titre du classement des achats
# groupés, avec 141 initiés acheteurs et 1,04 Md$ — un fantôme en tête de la
# famille de découverte. On joint donc par CIK et le symbole ne sert qu'au
# rattachement de secours.
INSIDER_SYMBOL_SENTINELS: frozenset[str] = frozenset(
    {"", "NONE", "N/A", "NA", "NONE.", "-", "--"}
)

# Divisions SIC de la SEC (bornes officielles du manuel SIC 1987). Servies à
# côté du GICS approximé de FinanceDatabase, jamais à sa place : l'un parle le
# vocabulaire de l'investisseur, l'autre celui du régulateur, et c'est le
# second qui décide si l'Altman Z d'origine s'applique (SIC 2000-3999).
SIC_DIVISIONS: tuple[tuple[int, int, str, str], ...] = (
    (100, 999, "A", "Agriculture, sylviculture et pêche"),
    (1000, 1499, "B", "Industries extractives"),
    (1500, 1799, "C", "Construction"),
    (2000, 3999, "D", "Industrie manufacturière"),
    (4000, 4999, "E", "Transports, communications et services publics"),
    (5000, 5199, "F", "Commerce de gros"),
    (5200, 5999, "G", "Commerce de détail"),
    (6000, 6799, "H", "Finance, assurance et immobilier"),
    (7000, 8999, "I", "Services"),
    (9100, 9999, "J", "Administration publique"),
)


def sic_division(code: Any) -> tuple[str | None, str | None]:
    """(lettre, libellé) de la division SIC d'un code, ou `(None, None)`.

    Un code hors des bornes du manuel — il en existe, la SEC utilise `6770`
    « blank checks » comme d'autres codes de commodité — ne se range pas dans
    une division voisine. `null` plutôt que le voisin, comme partout ailleurs.
    """
    try:
        number = int(str(code).strip())
    except (TypeError, ValueError):
        return None, None
    for low, high, letter, label in SIC_DIVISIONS:
        if low <= number <= high:
            return letter, label
    return None, None


def _dec(value: Any) -> Decimal | None:
    """Nombre → `Decimal` exact et fini, `None` sinon.

    Passage par `str` obligatoire : `Decimal(float)` traîne la poussière
    binaire du flottant. Même règle que `financial_metrics._dec`. Elle est
    répétée plutôt qu'importée parce que c'est une CONVERSION de trois lignes,
    sans décision dedans ; ce qui n'est jamais recopié ici, ce sont les
    arbitrages — la dette courante et les scores passent par leur module.
    """
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return number if number.is_finite() else None


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Capitalisation
# ---------------------------------------------------------------------------


def shares_candidates(fundamentals: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Les bases d'actions lisibles dans un payload `/fundamentals/long`.

    Rendues dans l'ordre de `SHARES_BASIS_ORDER`, chacune avec sa valeur et sa
    date. Le point retenu est le PLUS RÉCENT de chaque concept, daté par son
    `end` — jamais par `fy`, qui porte l'exercice du dépôt et non celui de la
    donnée (piège documenté dans `xbrl_facts`).
    """
    concepts = (fundamentals or {}).get("concepts") or {}
    out: list[dict[str, Any]] = []
    for basis, concept in (
        (SHARES_BASIS_PERIOD_END, "shares_outstanding_end"),
        (SHARES_BASIS_DILUTED_AVERAGE, "shares_outstanding_diluted"),
    ):
        series = (concepts.get(concept) or {}).get("series") or []
        best: dict[str, Any] | None = None
        for point in series:
            when = _as_date(point.get("end"))
            value = _dec(point.get("value"))
            if when is None or value is None or value <= 0:
                continue
            if best is None or when > best["as_of"]:
                best = {"basis": basis, "value": value, "as_of": when}
        if best is not None:
            out.append(best)
    return out


def resolve_shares(
    cover_page: Mapping[str, Any] | None,
    fundamentals: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    """La base d'actions retenue : la plus FRAÎCHE disponible, nommée.

    `cover_page` est une ligne du cadre SEC `frames`
    `dei/EntityCommonStockSharesOutstanding` : `{"val": …, "end": …}`. Elle
    passe en tête parce qu'elle est datée de quelques semaines quand la clôture
    d'exercice peut avoir douze mois — et une capitalisation d'aujourd'hui se
    marie mieux avec un encours d'il y a un mois qu'avec un encours d'il y a un
    an.

    **C'est le contraire de l'arbitrage de `/quality`, et c'est délibéré.**
    `quality-scores.md` écarte la page de garde `dei` parce que son nombre est
    daté du DÉPÔT et non de la clôture : pour un Altman Z, qui croise ce nombre
    avec un cours de FIN D'EXERCICE, c'est disqualifiant. Ici le cours est celui
    d'aujourd'hui, donc la propriété qui disqualifiait le `dei` — être daté du
    dépôt — devient exactement ce qu'on cherche. Même donnée, deux emplois,
    deux verdicts opposés, et la date est servie dans les deux cas.

    Rend `None` si aucune base n'est lisible. Jamais zéro, jamais une moyenne
    de bases.
    """
    if cover_page:
        value = _dec(cover_page.get("val"))
        when = _as_date(cover_page.get("end"))
        if value is not None and value > 0 and when is not None:
            return {"basis": SHARES_BASIS_COVER_PAGE, "value": value, "as_of": when}

    candidates = shares_candidates(fundamentals or {})
    for basis in SHARES_BASIS_ORDER:
        for candidate in candidates:
            if candidate["basis"] == basis:
                return candidate
    return None


def split_factor_since(
    splits: Sequence[tuple[Any, Any]] | None, as_of: date | None
) -> Decimal:
    """Produit des splits STRICTEMENT postérieurs à `as_of`. `1` si aucun.

    Le sens : `actions d'aujourd'hui = actions déposées × ce facteur`. Un
    regroupement (reverse split) a un ratio inférieur à 1 et réduit donc le
    nombre d'actions, ce qui est le cas dominant du périmètre — 40 émetteurs
    sur 600, presque tous des micro-capitalisations.

    Strictement postérieurs : un split daté du jour même de la clôture est déjà
    pris en compte dans le nombre déposé. L'inclure le compterait deux fois.
    """
    factor = Decimal(1)
    if not splits or as_of is None:
        return factor
    for when, ratio in splits:
        day = _as_date(when)
        value = _dec(ratio)
        if day is None or value is None or value <= 0:
            continue
        if day > as_of:
            factor *= value
    return factor


# Statuts de la capitalisation. Ils sont SERVIS, jamais tus : une
# capitalisation absente et une capitalisation refusée ne se diagnostiquent pas
# pareil, et « pourquoi AAPL n'a-t-il pas de capitalisation ? » doit avoir une
# réponse dans la ligne elle-même.
MARKET_CAP_COMPUTED = "computed"
MARKET_CAP_NO_PRICE = "price_unavailable"
MARKET_CAP_NO_SHARES = "share_count_unavailable"
MARKET_CAP_NOT_COMMON = "non_common_share_ticker"
MARKET_CAP_ADR = "foreign_private_issuer_adr_ratio_unknown"
MARKET_CAP_SECONDARY = "secondary_ticker_of_the_same_cik"
MARKET_CAP_UNVERIFIED = "share_basis_unverified"
# D108 : l'émetteur a plusieurs symboles et l'ordre de la SEC qui désigne
# l'action n'a pas pu être lu. Retomber sur le plus court remettrait la
# capitalisation de Prudential sur une obligation (`PRH`, 7,00 Md$).
MARKET_CAP_PRIMARY_UNDETERMINED = "primary_ticker_undetermined"
# D110 : un montant sur un cours ou des actions périmés. Mesuré sur les 3 039
# capitalisations servies du 2026-12-04 (`docs/phase0/capitalisation-perimee.md`) :
# 14 cours de plus de 7 jours, dont 13 symboles que la SEC ne liste plus
# (`SWKHL`, une obligation, à 305 M$ sur un cours du 2026-11-02) ; 41 comptes
# d'actions de plus de 200 jours (`CTNT` à 1 700 $ sur des actions de mars).
MARKET_CAP_PRICE_STALE = "price_stale"
MARKET_CAP_SHARES_STALE = "share_count_stale"
# Sept jours civils : un week-end, un jour férié et un passage manqué. Deux
# cents jours : un déposant à jour sort une page de garde au plus tous les
# ~105 jours, et les cadres SEC clos ajoutent au plus un trimestre.
PRICE_MAX_AGE_DAYS = 7
SHARES_MAX_AGE_DAYS = 200

# --- Les cinq refus de la place BVMF ---------------------------------------
#
# **Un seul registre de `market_cap_status` pour tout le dépôt**, et c'est
# délibéré : la colonne est indexée et lue par un seul consommateur, donc deux
# vocabulaires côte à côte obligeraient chaque lecteur à savoir de quelle place
# vient la ligne avant de savoir ce que le mot veut dire. Les valeurs
# américaines et brésiliennes sont disjointes et se lisent sans contexte.
#
# La logique qui les attribue vit dans `app/services/b3_market_cap.py` — elle
# n'a aucune entrée en commun avec `qualify_market_cap` ci-dessous, qui repose
# sur la regex `is_us_ticker` et sur la forme du dépôt SEC.
MARKET_CAP_ISSUER_UNVERIFIED = "b3_issuer_not_corroborated"
MARKET_CAP_SHARED_PREFERRED = "preferred_share_count_shared_between_classes"
MARKET_CAP_PRICE_CURRENCY = "price_currency_unexpected"
MARKET_CAP_FX_UNAVAILABLE = "fx_rate_unavailable"
# Le décompte d'actions de B3 n'est pas daté : un split survenu depuis sa
# dernière mise à jour interne le rend faux d'un FACTEUR, sans que rien dans le
# payload ne le dise. Là où l'émetteur n'a qu'une seule catégorie d'actions, le
# `marketCap` de yfinance porte la même société que notre ligne et sert de
# témoin. Mesuré sur 160 lignes corroborables : **159 entre 0,918 et 1,108, une
# seule à 0,054** — et RIEN entre 0,11 et 0,91. Ce refus est celui de cette
# unique ligne, pas une prudence.
MARKET_CAP_SHARE_COUNT_DISPUTED = "share_count_contradicted_by_market_cap"

# Formes de rapport annuel d'un déposant DOMESTIQUE. Importées de
# `quality_scores`, jamais réécrites : c'est la même frontière, et deux listes
# divergeraient le jour où la SEC en ajoute une.
DOMESTIC_ANNUAL_FORMS = quality_scores.DOMESTIC_ANNUAL_FORMS


def latest_share_form(fundamentals: Mapping[str, Any] | None) -> str | None:
    """La forme du dépôt qui porte le point d'actions le plus récent.

    Cherchée sur les deux concepts d'actions, le plus récent par `end`. C'est
    ce qui distingue un déposant domestique (10-K) d'un déposant privé
    étranger (20-F/40-F) — donc, en pratique, une action ordinaire d'un ADR.
    """
    concepts = (fundamentals or {}).get("concepts") or {}
    best: tuple[date, str] | None = None
    for concept in ("shares_outstanding_end", "shares_outstanding_diluted"):
        for point in (concepts.get(concept) or {}).get("series") or []:
            when = _as_date(point.get("end"))
            form = point.get("form")
            if when is None or not form:
                continue
            if best is None or when > best[0]:
                best = (when, str(form))
    return best[1] if best else None


def qualify_market_cap(
    symbol: str,
    *,
    has_price: bool,
    has_shares: bool,
    filer_form: str | None,
    is_primary_ticker: bool | None,
    verified: bool,
) -> str:
    """Le statut de la capitalisation d'une ligne. `computed` ou une RAISON.

    Quatre refus, tous mesurés le 2026-09-18 sur les 6 985 émetteurs du
    périmètre, et chacun corrige un chiffre qui était faux ET plausible :

    1. **Ticker qui n'est pas une action ordinaire.** `BAC-PL` sortait à
       8 741 Md$ et `WFC-PL` à 3 381 Md$ : `company_tickers.json` fait pointer
       une préférentielle sur le CIK de la banque, donc le cours de la
       préférentielle (1 250 $) rencontrait le nombre d'actions ORDINAIRES. Le
       filtre est la regex stricte `is_us_ticker` du dépôt (`^[A-Z]{1,5}$`),
       pas une liste de suffixes : elle existe déjà et elle écarte la même
       chose sur les neuf endpoints à couverture US.

    2. **Déposant privé étranger (20-F/40-F).** VIK sortait à 37 561 Md$, BBD
       à 36 491, LTM à 29 443, TSM à 11 264 — les capitalisations de quatre
       sociétés qui, ensemble, ne pèsent pas le dixième de ces chiffres. La
       cause est nommée dans `docs/relative-valuation.md` : chez un déposant
       privé étranger, les companyfacts comptent des actions ORDINAIRES et le
       cours est celui d'un **ADR**, dont le ratio (1 pour 5 chez TSMC) n'est
       nulle part dans les données. Le refus est le même que celui des
       multiples de `/relative-valuation`, pour la même raison.

    3. **Second ticker du même CIK.** `GOOG` et `GOOGL` reçoivent tous deux le
       nombre total d'actions, donc la capitalisation du groupe **en double**
       dans une liste de découverte ; `HQWWW` (un bon de souscription) hérite
       du compte d'actions de `HQ`. Le premier symbole du CIK dans
       `company_tickers.json` l'emporte (`listed_first_tickers`, D108) ;
       `None` : cet ordre n'a pas pu être lu, aucun symbole n'est deviné.

    4. **Base non vérifiée.** Sans les companyfacts, la forme du dépôt est
       inconnue : on ne peut pas distinguer un 10-K d'un 20-F, donc on ne peut
       pas savoir si le produit a un sens. `null` plutôt qu'un nombre dont on
       ne sait pas s'il est faux d'un facteur cinq.
    """
    from app.routing import is_us_ticker

    if not is_us_ticker(symbol):
        return MARKET_CAP_NOT_COMMON
    if is_primary_ticker is None:
        return MARKET_CAP_PRIMARY_UNDETERMINED
    if not is_primary_ticker:
        return MARKET_CAP_SECONDARY
    if not has_price:
        return MARKET_CAP_NO_PRICE
    if not has_shares:
        return MARKET_CAP_NO_SHARES
    if not verified:
        return MARKET_CAP_UNVERIFIED
    if filer_form is not None and filer_form not in DOMESTIC_ANNUAL_FORMS:
        return MARKET_CAP_ADR
    if filer_form is None:
        return MARKET_CAP_UNVERIFIED
    return MARKET_CAP_COMPUTED


def stale_market_cap_reason(
    price_date: date | None, shares_as_of: date | None, today: date
) -> str | None:
    """La raison de refuser un montant `computed` sur des données périmées, ou `None`.

    Le cours d'abord : vieux de plus d'une semaine, il dit que le symbole ne
    cote plus (13 des 14 cas de D110-0), et le nombre d'actions n'y change rien.
    Une date absente ne décide rien : `qualify_market_cap` a déjà refusé.
    """
    if price_date is not None and (today - price_date).days > PRICE_MAX_AGE_DAYS:
        return MARKET_CAP_PRICE_STALE
    if shares_as_of is not None and (today - shares_as_of).days > SHARES_MAX_AGE_DAYS:
        return MARKET_CAP_SHARES_STALE
    return None


def primary_tickers(scope: Sequence[tuple[str, int]]) -> set[str]:
    """Les symboles qui portent la capitalisation de leur CIK.

    Un CIK, une capitalisation. Le symbole le plus COURT gagne, départagé par
    l'ordre alphabétique — `GOOG` avant `GOOGL`, `HQ` avant `HQWWW`. Mesuré :
    le périmètre compte 6 985 symboles pour 5 763 CIK, donc **1 222 lignes**
    sont des secondes cotations du même émetteur, qui recevraient toutes la
    capitalisation du groupe.

    Plus lu par l'étape `market` depuis D108 (`listed_first_tickers`) : il
    rendait une dette ou une préférence sur 21 émetteurs sur 520. Gardé comme
    repère R1 des sondes de D107 et D108.
    """
    best: dict[int, str] = {}
    for symbol, cik in scope:
        current = best.get(cik)
        if current is None or (len(symbol), symbol) < (len(current), current):
            best[cik] = symbol
    return set(best.values())


def listed_first_tickers(
    scope: Sequence[tuple[str, int]], order: Mapping[str, int] | None
) -> tuple[set[str], set[int]]:
    """Le symbole qui porte la capitalisation de chaque CIK, et les CIK indécidés.

    Le premier des symboles du CIK dans `company_tickers.json` (`order` :
    symbole → rang). Mesuré en D108-0 (`docs/phase0/capitalisation-symbole.md`) :
    une action sur 517 des 520 émetteurs à plusieurs symboles dont la page de
    garde nomme les titres, contre 499 pour `primary_tickers` (`PFH`, une
    dette, pour Prudential) ; d'accord avec les symboles que déclarent les
    initiés sur 234 émetteurs sur 234, sur quatre trimestres. Un symbole seul
    n'a rien à départager ; sans ordre, ou sans aucun symbole classé, le CIK
    est indécidé plutôt que deviné.
    """
    by_cik: dict[int, list[str]] = {}
    for symbol, cik in scope:
        by_cik.setdefault(cik, []).append(symbol)
    primary: set[str] = set()
    undetermined: set[int] = set()
    for cik, symbols in by_cik.items():
        if len(symbols) == 1:
            primary.add(symbols[0])
            continue
        ranked = [s for s in symbols if order is not None and s in order]
        if not ranked:
            undetermined.add(cik)
            continue
        primary.add(min(ranked, key=lambda s: (order[s], s)))
    return primary, undetermined


def declared_symbols(text: str | None) -> set[str]:
    """Les symboles qu'un dépôt écrit dans `ISSUERTRADINGSYMBOL` (texte libre)."""
    return set(re.findall(r"[A-Z0-9-]+", (text or "").upper().replace(".", "-")))


def _other_paper_symbol(symbol: str, siblings: Sequence[str]) -> bool:
    """Préférence, bon, unité ou droit, lu à la FORME du symbole : suffixe
    `-P…`, `-W…`, `-U…`, `-R…`, ou cinquième lettre ajoutée à un frère."""
    if re.search(r"-[PWUR]", symbol):
        return True
    return len(symbol) == 5 and symbol[-1] in "WPRU" and symbol[:4] in siblings


def insider_symbols(
    scope: Sequence[tuple[str, int]], declared: Mapping[int, Sequence[set[str]]]
) -> dict[int, str]:
    """Le symbole qui porte les achats d'initiés de chaque CIK (D107).

    La forme écarte d'abord les autres papiers ; entre ce qui reste, le plus
    nommé par les déclarants, égalité au plus court. Aucun nommé : le CIK est
    absent, rien n'est deviné. La forme passe AVANT la déclaration parce que
    les initiés d'un SPAC écrivent le symbole de l'unité (`XSLLU`, `ACAAU` sur
    `2026q1`) ; la déclaration tranche ce que la forme ne voit pas (`HCXY`,
    une dette cotée, contre `HTGC`). `docs/phase0/symbole-inities.md`.
    """
    siblings: dict[int, list[str]] = {}
    for symbol, cik in scope:
        siblings.setdefault(cik, []).append(symbol)
    chosen: dict[int, str] = {}
    for cik, symbols in siblings.items():
        kept = [s for s in symbols if not _other_paper_symbol(s, symbols)] or symbols
        if len(kept) == 1:
            chosen[cik] = kept[0]
            continue
        named = Counter(s for tokens in declared.get(cik, ()) for s in tokens if s in kept)
        if named:
            chosen[cik] = min(named, key=lambda s: (-named[s], len(s), s))
    return chosen


def market_capitalization(
    price: Any, shares: Mapping[str, Any] | None, factor: Decimal | None
) -> float | None:
    """`cours × actions × facteur`, ou `None`. Jamais zéro par défaut."""
    close = _dec(price)
    if close is None or close <= 0 or not shares:
        return None
    count = _dec(shares.get("value"))
    if count is None or count <= 0:
        return None
    multiplier = factor if factor is not None else Decimal(1)
    if multiplier <= 0:
        return None
    try:
        return float(close * count * multiplier)
    except (InvalidOperation, OverflowError):
        return None


def dividends_in_current_basis(
    dividends: Sequence[tuple[Any, Any]] | None,
    splits: Sequence[tuple[Any, Any]] | None,
) -> Decimal | None:
    """Somme des coupons de la fenêtre, TOUS ramenés dans la base d'aujourd'hui.

    **Le piège des splits, quatrième instance, et il se voit dans le chiffre.**
    Mesuré le 2026-09-18 sur les 6 985 émetteurs du périmètre : GMEX sortait à
    un rendement de **13 340 %** — 50,40 $ de coupons sur douze mois pour un
    cours de 0,38 $. La société a subi un regroupement de 1 pour 8 064 dans la
    fenêtre : les coupons versés avant valent, par action d'aujourd'hui,
    8 064 fois moins. Chaque coupon est donc multiplié par le produit des
    splits POSTÉRIEURS à son détachement, exactement comme la clôture l'est
    déjà par Yahoo.

    C'est la même règle que `total_return.py` applique aux séries de
    rendement : on ne compare jamais deux montants par action de deux bases
    différentes. Ce module ne recopie pas `total_return_factors` — il applique
    la règle à une somme de coupons, pas à une série de clôtures — mais il en
    partage la doctrine, et il l'écrit ici pour que le lecteur la retrouve.

    **Ce qui reste APRÈS correction n'est pas écrêté**, et c'est délibéré :
    les douze autres rendements au-dessus de 50 % mesurés le même jour sont
    RÉELS (ELME 894 %, NLOP 183 %, AIV 226 % : des distributions de
    liquidation de foncières). Même doctrine que le ROE de 649 % de HALO —
    `max_dividend_yield` est le levier offert à l'appelant, pas un écrêtage
    imposé.
    """
    if not dividends:
        return None
    total = Decimal(0)
    seen = False
    for when, amount in dividends:
        day = _as_date(when)
        coupon = _dec(amount)
        if day is None or coupon is None or coupon <= 0:
            continue
        seen = True
        total += coupon * split_factor_since(splits, day)
    return total if seen else None


def dividend_yield(dividend_ttm: Any, price: Any) -> float | None:
    """Rendement du dividende en %, ou `None`.

    **Un émetteur sans dividende rend `None`, pas `0`**, et c'est le point qui
    compte : `dividend_yield >= 3` et `dividend_yield <= 3` doivent tous deux
    l'écarter. Écrire zéro le ferait apparaître dans « rendement au plus 3 % »,
    où il n'a rien à faire — c'est une société qui ne distribue pas, pas une
    société qui distribue peu. Mesuré : 38,2 % des émetteurs du périmètre ont
    versé au moins un dividende sur douze mois glissants.

    Le dividende et le cours viennent de la MÊME réponse yfinance, donc de la
    même devise et de la même unité. C'est ce qui met ce quotient hors de
    portée du piège `Adj Close` des cotations en sous-unité : on ne lit ni
    `Adj Close`, ni une devise déduite d'un suffixe.
    """
    coupon = _dec(dividend_ttm)
    close = _dec(price)
    if coupon is None or close is None:
        return None
    if coupon <= 0 or close <= 0:
        return None
    return float(coupon / close * 100)


# ---------------------------------------------------------------------------
# Scores de qualité, aplatis en colonnes filtrables
# ---------------------------------------------------------------------------


def total_debt(fundamentals: Mapping[str, Any], year: int | None) -> Decimal | None:
    """Dette financière totale d'un exercice : long terme + courante.

    La composante courante passe par `quality_scores.resolve_current_debt`, qui
    prend le total publié s'il existe, sinon la composante publiée SEULE, et
    jamais une somme de composantes — leur addition dépasse le total publié
    chez 22,5 % des émetteurs qui publient les trois.

    **Une dette courante non résolue ne vaut pas zéro** : l'absence rend la
    dette long terme seule, `debt_basis` le dira côté appelant. Une dette long
    terme absente rend `None` — un émetteur qui ne tague rien n'est pas un
    émetteur sans dette.

    `quality_scores._Series` est un nom privé, et l'emprunter est assumé :
    `resolve_current_debt` l'exige en argument, et la seule alternative serait
    de réécrire ici l'arbitrage des trois concepts de dette courante. Une
    seconde implémentation divergerait sur `ShorttermBorrowings` — le concept
    qui inclut déjà les échéances du long terme une fois sur deux en IFRS —
    sans qu'aucun test ne casse. Un import privé se voit ; une divergence non.
    """
    if year is None:
        return None
    series = quality_scores._Series(dict(fundamentals or {}))
    long_term = series.value("long_term_debt", year)
    if long_term is None:
        return None
    current, _basis, _reason = quality_scores.resolve_current_debt(series, year)
    return long_term + current if current is not None else long_term


def _score(block: Any) -> float | None:
    """La valeur d'un bloc de score, ou `None`. `status` prime sur `value`."""
    if not isinstance(block, Mapping):
        return None
    value = block.get("value")
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None  # NaN écarté


def flatten_quality(quality: Mapping[str, Any] | None) -> dict[str, Any]:
    """Les scores du DERNIER exercice, à plat, prêts pour des colonnes SQL.

    Un seul exercice, et c'est une décision : filtrer l'univers demande une
    valeur par émetteur, pas une série. `/quality` reste la route qui sert
    l'historique complet, avec ses statuts, ses seuils de référence et ses
    raisons — ce qui est aplati ici est une COORDONNÉE de filtrage, jamais un
    substitut au payload.

    **Le Z d'origine n'est pas aplati.** Il exige un cours daté à sept jours de
    la clôture, un code SIC 2000-3999 et un déposant domestique : trois entrées
    qui appartiennent à trois étapes d'ingestion différentes. Mesuré sur 500
    émetteurs sans bloc de marché, il sort à 0 % — une colonne toujours nulle
    n'est pas un filtre. Le Z″ (1995) n'exige aucun prix : **63,4 %**.

    `piotroski` est rendu avec `piotroski_criteria_evaluated` parce que 6 sur 7
    n'est pas 6 sur 9. Un score partiel sans son dénominateur se lirait comme
    un score complet médiocre.
    """
    years = (quality or {}).get("years") or []
    if not years:
        return {
            "quality_fiscal_year": None,
            "piotroski": None,
            "piotroski_criteria_evaluated": None,
            "altman_z2": None,
            "roic": None,
            "dupont_roe": None,
            "beneish_m": None,
        }
    latest = years[0]
    piotroski_block = latest.get("piotroski") or {}
    dupont_block = (latest.get("dupont") or {}).get("three_factor") or {}
    roic_block = latest.get("roic") or {}
    altman_block = (latest.get("altman") or {}).get("z_double_prime") or {}

    roic_value = _score(roic_block)
    dupont_value = _score(dupont_block)
    return {
        "quality_fiscal_year": latest.get("fiscal_year"),
        "piotroski": _score(piotroski_block),
        "piotroski_criteria_evaluated": piotroski_block.get("criteria_evaluated"),
        "altman_z2": _score(altman_block),
        # ROIC et ROE sont servis par `/quality` en FRACTION (0,25 = 25 %) ;
        # les colonnes du screener sont en POURCENT, comme `roe` et `roa` de
        # `financial_metrics`. Mélanger les deux unités dans une même ligne de
        # screener rendrait « ROIC ≥ 10 » ambigu, et l'ambiguïté se trancherait
        # au détriment de l'appelant.
        "roic": roic_value * 100 if roic_value is not None else None,
        "dupont_roe": dupont_value * 100 if dupont_value is not None else None,
        "beneish_m": _score(latest.get("beneish") or {}),
    }


# ---------------------------------------------------------------------------
# Achats groupés d'initiés — une MESURE, jamais un signal
# ---------------------------------------------------------------------------


# Les renvois de note qui décrivent la détention après coup, pas l'achat (D117).
HOLDING_NOTE_COLUMNS = frozenset(
    {
        "SHRS_OWND_FOLWNG_TRANS_FN", "VALU_OWND_FOLWNG_TRANS_FN",
        "DIRECT_INDIRECT_OWNERSHIP_FN", "NATURE_OF_OWNERSHIP_FN",
    }
)


def clean_issuer_symbol(raw: Any) -> str | None:
    """Le symbole de l'émetteur d'un dépôt Form 4, ou `None`.

    `ISSUERTRADINGSYMBOL` n'est pas un champ de confiance : mesuré sur le jeu
    `2026q1`, il vaut littéralement « NONE » sur 141 dépôts et « N/A » sur 34.
    Ces chaînes ne sont pas vides — elles traverseraient tout traitement qui ne
    teste que la vacuité, et « NONE » arriverait EN TÊTE du classement des
    achats groupés avec 141 initiés et 1,04 Md$.
    """
    if raw is None:
        return None
    symbol = str(raw).strip().upper()
    if symbol in INSIDER_SYMBOL_SENTINELS:
        return None
    return symbol or None


def aggregate_insider_buys(
    submissions: Mapping[str, Mapping[str, Any]],
    owners: Mapping[str, Iterable[str]],
    transactions: Iterable[Mapping[str, Any]],
    owner_names: Mapping[str, Iterable[str]] | None = None,
    footnotes: Mapping[tuple[str, str], str] | None = None,
    exclude_other_paper: bool = True,
    other_paper_counts: dict[int, int] | None = None,
    plan_counts: dict[int, int] | None = None,
) -> dict[int, dict[str, Any]]:
    """`{cik émetteur: agrégat}` des achats de marché d'un jeu trimestriel.

    **La clé est le CIK de l'émetteur, pas son symbole.** Le symbole est un
    champ déclaratif du dépôt (cf. `clean_issuer_symbol`) ; le CIK est
    l'identifiant que la SEC attribue, et c'est celui que `financial_metrics`
    porte déjà. Joindre par CIK supprime d'un coup les sentinelles, les
    symboles vides et les changements de ticker.

    **Les initiés sont comptés DISTINCTS, par leur CIK de déclarant.** Un
    dirigeant qui achète trois fois dans le trimestre dépose trois Form 4 : les
    compter comme trois personnes ferait passer une conviction individuelle
    pour un mouvement collectif, ce qui est précisément ce que la famille
    prétend mesurer. Le nombre de transactions est servi à part.

    Seul le code `P` est retenu (achat sur le marché). Mesuré sur `2026q1` :
    5 935 achats contre 24 690 attributions et 27 019 retenues fiscales.

    Une ligne de ZÉRO titre déclaré n'est ni un achat ni un acheteur (16 sur
    5 935, et 4 émetteurs n'avaient « des acheteurs » que par elles,
    `docs/phase0/ventes-vides.md`). Une quantité vide reste un achat.

    **Un achat déclaré par deux dépôts compte une fois** (D43-2), par la règle
    de `ticker_insiders` (`split_duplicate_transactions`) : mesuré sur
    `2026q1`, 267 paires d'achats étaient la même détention déclarée deux fois
    (un fonds et l'administrateur qui le représente, un dépôt refait), et 14
    émetteurs n'atteignaient deux acheteurs que par elles. Les mêmes chiffres
    ne suffisent pas : 136 paires de mêmes chiffres étaient deux acheteurs
    (`docs/phase0/ventes-doublees.md` §3). Le doublon écarté est compté dans
    `duplicates_excluded`. Sans `owner_names` ni `footnotes`, seule la
    condition du déclarant commun peut relier deux dépôts.

    **Les déclarants d'un dépôt conjoint sont un acheteur** (D44) : 17 CFR
    240.16a-3(j) ne permet le dépôt conjoint qu'aux détenteurs des mêmes titres.
    `buyers` reste l'ensemble des CIK déclarants ; `owner_groups` porte les
    déclarants de chaque dépôt gardé, et `count_buyers` compte les groupes.
    Mesuré sur `2026q1` : `docs/phase0/achats-conjoints.md`.

    **Un prix par action aberrant est un prix absent** (D46-1) : plus de 100
    fois la référence du même papier (`MARKET_PRICE_CODES`, lignes de
    `transactions` autres que la sienne), ou un montant au-delà de 100 Md$.
    L'achat et l'acheteur restent comptés, le montant n'entre pas dans
    `value`, la ligne est comptée dans `aberrant_prices_excluded` ; le prix
    n'est jamais corrigé. Sur `2026q1`, `REEMF` servait 4,8 × 10¹⁵ $ et `MYNZ`
    258,8 Md$. Sans ventes ni retenues dans `transactions`, la référence ne
    se forme que des autres achats.

    **Un achat d'un autre papier que l'action n'est ni un achat, ni un
    acheteur, ni une valeur** (D47-2, cf. `is_other_paper`) : il est compté
    dans `other_paper_excluded`, et dans `other_paper_counts` (par CIK) si
    l'appelant en passe un — un émetteur qui n'a acheté que cela sort des
    agrégats (14 en `2025q2`). `exclude_other_paper=False` rend le calcul
    d'avant, pour la sonde. Sans `footnotes`, la clause (c) ne peut rien
    écarter.

    **Un achat fait par un plan n'est ni un achat ni un acheteur** (D117, cf.
    `split_plan_purchases`) : plan des salariés ou dividendes réinvestis, dit
    par une note que la ligne appelle hors de la détention. Compté dans
    `plan_excluded`, et dans `plan_counts` (par CIK) si l'appelant en passe un.
    """
    names = owner_names or {}
    notes = footnotes or {}
    filing_notes: dict[str, list[str]] = {}
    for (note_accession, _note_id), text in notes.items():
        filing_notes.setdefault(note_accession, []).append(text or "")
    other_paper: dict[int, int] = {} if other_paper_counts is None else other_paper_counts
    candidates: dict[int, list[dict[str, Any]]] = {}
    market_prices: dict[tuple[int, str], list[tuple[int, Decimal]]] = {}
    for row in transactions:
        code = (row.get("TRANS_CODE") or "").strip()
        if code not in MARKET_PRICE_CODES:
            continue
        accession = row.get("ACCESSION_NUMBER")
        submission = submissions.get(accession) if accession else None
        if not submission:
            continue
        try:
            cik = int(str(submission.get("ISSUERCIK")).strip())
        except (TypeError, ValueError):
            continue
        market_price = _dec(row.get("TRANS_PRICEPERSHARE"))
        if market_price is not None and market_price > 0:
            market_prices.setdefault((cik, _security_title(row)), []).append(
                (id(row), market_price)
            )
        if code != INSIDER_BUY_CODE:
            continue
        if exclude_other_paper and is_other_paper(
            row.get("SECURITY_TITLE"),
            str(submission.get("ISSUERNAME") or ""),
            " ".join(filing_notes.get(accession, ())),
        ):
            other_paper[cik] = other_paper.get(cik, 0) + 1
            continue
        shares = _dec(row.get("TRANS_SHARES"))
        if shares == 0:
            continue
        note_ids = sorted(
            {
                i.strip()
                for column, value in row.items()
                if column.endswith("_FN") and value
                for i in str(value).split(",")
                if i.strip()
            }
        )
        trade_note_ids = {
            i.strip()
            for column, value in row.items()
            if column.endswith("_FN") and column not in HOLDING_NOTE_COLUMNS and value
            for i in str(value).split(",")
            if i.strip()
        }
        candidates.setdefault(cik, []).append(
            {
                # La clé de `split_duplicate_transactions` : date, sens,
                # quantité, prix ; une date ou une quantité absente ne relie
                # rien, un prix vide n'égale qu'un prix vide (D45).
                "date": (row.get("TRANS_DATE") or "").strip() or None,
                "type": "purchase",
                "shares": shares,
                "price": _dec(row.get("TRANS_PRICEPERSHARE")),
                "_row": row,
                "_submission": submission,
                "_form4": form345_declaration(
                    accession,
                    owners.get(accession, ()),
                    names.get(accession, ()),
                    row.get("DIRECT_INDIRECT_OWNERSHIP"),
                    row.get("NATURE_OF_OWNERSHIP"),
                    [notes.get((accession, i)) or "" for i in note_ids],
                    [notes.get((accession, i)) or "" for i in trade_note_ids],
                ),
            }
        )

    aggregates: dict[int, dict[str, Any]] = {}
    for cik, declared in candidates.items():
        purchases, planned = split_plan_purchases(declared)
        if planned and plan_counts is not None:
            plan_counts[cik] = planned
        if not purchases:
            continue
        # À égalité, `split_duplicate_transactions` garde la PREMIÈRE ligne :
        # triées par dépôt, deux dirigeants qui déclarent la même détention
        # (`TPVG`, « By TriplePoint Capital LLC ») sont crédités au même dépôt
        # à chaque achat. Dans l'ordre du jeu, l'un puis l'autre : deux acheteurs.
        purchases.sort(key=lambda p: str(p["_row"].get("ACCESSION_NUMBER") or ""))
        kept, excluded = split_duplicate_transactions(purchases)
        bucket = aggregates.setdefault(
            cik,
            {
                "cik": cik,
                "symbol": None,
                "buyers": set(),
                "owner_groups": set(),
                "transactions": 0,
                "value": Decimal(0),
                "first_trade": None,
                "last_trade": None,
                "duplicates_excluded": excluded,
                "aberrant_prices_excluded": 0,
                "other_paper_excluded": other_paper.get(cik, 0),
                "plan_excluded": planned,
            },
        )
        for purchase in kept:
            row, submission = purchase["_row"], purchase["_submission"]
            accession = row.get("ACCESSION_NUMBER")
            if bucket["symbol"] is None:
                bucket["symbol"] = clean_issuer_symbol(
                    submission.get("ISSUERTRADINGSYMBOL")
                )
            bucket["transactions"] += 1
            group = frozenset(
                owner_id
                for owner in owners.get(accession, ())  # type: ignore[arg-type]
                if (owner_id := str(owner or "").strip())
            )
            if group:
                bucket["buyers"].update(group)
                bucket["owner_groups"].add(group)

            shares, price = purchase["shares"], purchase["price"]
            # **Un achat à prix nul n'est pas compté en valeur, et la transaction
            # l'est quand même.** Un prix absent (exercice conditionnel, plan)
            # n'annule pas l'achat ; l'écrire à zéro écraserait la valeur du titre.
            if shares is not None and price is not None and shares > 0 and price > 0:
                if _is_aberrant_price(
                    shares, price, row, market_prices.get((cik, _security_title(row)), ())
                ):
                    bucket["aberrant_prices_excluded"] += 1
                else:
                    bucket["value"] += shares * price

            traded = parse_dataset_date(row.get("TRANS_DATE"))
            if traded is not None:
                if bucket["first_trade"] is None or traded < bucket["first_trade"]:
                    bucket["first_trade"] = traded
                if bucket["last_trade"] is None or traded > bucket["last_trade"]:
                    bucket["last_trade"] = traded

    return aggregates


def _words(text: str | None) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").casefold()))


def is_other_paper(title: str | None, issuer_name: str = "", filing_notes: str = "") -> bool:
    """Règle D47-2 (cf. `aggregate_insider_buys`), dans l'ordre de §8 :

    (n) un libellé d'au moins un mot, tous mots du nom de l'émetteur, est
    l'action ; sinon (a) un mot de `OTHER_PAPER_WORDS`, (b) un certificat de
    dépôt sans `american`, `common` ni `ordinary`, ou (c) un certificat de
    dépôt dont une note du même dépôt dit `preferred`, est un autre papier.
    """
    words = _words(title)
    if words and words <= _words(issuer_name):
        return False
    if words & OTHER_PAPER_WORDS:
        return True
    if not words & DEPOSITARY_WORDS:
        return False
    return not words & SHARE_DEPOSITARY_WORDS or "preferred" in _words(filing_notes)


def _security_title(row: Mapping[str, Any]) -> str:
    return " ".join(str(row.get("SECURITY_TITLE") or "").split()).casefold()


def _is_aberrant_price(
    shares: Decimal,
    price: Decimal,
    row: Mapping[str, Any],
    same_paper: Iterable[tuple[int, Decimal]],
) -> bool:
    """Règle D46-1 (cf. `aggregate_insider_buys`) ; la ligne elle-même n'est
    jamais sa propre référence."""
    if shares * price > ABERRANT_AMOUNT_CEILING:
        return True
    others = [p for row_id, p in same_paper if row_id != id(row)]
    if not others:
        return False
    return price > ABERRANT_PRICE_FACTOR * Decimal(str(statistics.median(others)))


def count_buyers(bucket: Mapping[str, Any]) -> int:
    """Nombre d'acheteurs d'un agrégat : les déclarants reliés par un dépôt
    conjoint gardé comptent pour un (D44), et le lien est transitif.

    Un agrégat sans `owner_groups` (écrit avant D44) compte ses déclarants.
    """
    buyers = bucket.get("buyers") or ()
    parent = {b: b for b in buyers}

    def root(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for group in bucket.get("owner_groups") or ():
        members = [m for m in group if m in parent]
        for other in members[1:]:
            parent[root(other)] = root(members[0])
    return len({root(b) for b in parent})


_MONTHS = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}


def parse_dataset_date(raw: Any) -> date | None:
    """Date d'un jeu structuré SEC : `31-MAR-2026`, ou ISO en repli.

    Le format n'est pas ISO et ne l'a jamais été dans ces jeux. Le parser à la
    main plutôt que par `strptime` évite de dépendre de la locale du process :
    `%b` lit les mois dans la langue courante, et un serveur en français
    refuserait `MAR`.
    """
    if raw is None:
        return None
    text = str(raw).strip().upper()
    if not text:
        return None
    parts = text.split("-")
    if len(parts) == 3 and parts[1] in _MONTHS:
        try:
            return date(int(parts[2]), _MONTHS[parts[1]], int(parts[0]))
        except ValueError:
            return None
    return _as_date(text)


def insider_rows(
    aggregates: Mapping[int, Mapping[str, Any]],
    cik_to_symbol: Mapping[int, str],
    window: tuple[date | None, date | None],
    dataset: str,
    today: date,
) -> list[dict[str, Any]]:
    """Agrégats → lignes de `discovery_metrics`, pour les CIK du périmètre.

    Un émetteur du jeu absent du périmètre n'est pas écrit : la table est clée
    par symbole, et un achat groupé sur un titre que le screener ne sait pas
    servir n'est atteignable par aucun filtre.
    """
    start, end = window
    rows: list[dict[str, Any]] = []
    for cik, bucket in aggregates.items():
        symbol = cik_to_symbol.get(cik)
        if not symbol:
            continue
        rows.append(
            {
                "symbol": symbol,
                "cik": cik,
                "insider_buyers": count_buyers(bucket),
                "insider_buy_transactions": bucket.get("transactions") or 0,
                "insider_buy_value": float(bucket.get("value") or 0) or None,
                "insider_window_start": start,
                "insider_window_end": end,
                "insider_dataset": dataset,
                "insider_snapshot_date": today,
            }
        )
    return rows
