"""Capitalisation brésilienne — logique pure, aucun réseau, aucune base.

Ce module calcule ce que `scripts/refresh_b3_market_cap.py` écrit dans
`discovery_metrics` pour les lignes de la place BVMF. Décision :
`docs/b3-market-cap.md`. Mesures : `docs/phase0/b3-market-cap.md`,
`docs/phase0/b3-api.md` et `docs/phase0/b3-univers-capitalisation.md`.

LA CAPITALISATION SE CALCULE PAR LIGNE DE COTATION, JAMAIS PAR SOCIÉTÉ
---------------------------------------------------------------------
`capitalisation de la ligne = cours de la ligne × actions B3 de la MÊME
catégorie × taux du jour`.

**Le `marketCap` de yfinance n'est jamais recopié**, et le refus est mesuré, pas
prudentiel : ce champ porte la société ENTIÈRE, pas la ligne.

    PETR4  264,16 Md BRL (PN)
    PETR3  397,49 Md BRL (ON)
    somme  661,64 Md BRL   ≈  `marketCap` 662,68 Md, servi IDENTIQUE sur les DEUX

Sur 60 lignes tirées au sort, l'écart entre `prix × sharesOutstanding` et
`marketCap` est **strictement bimodal** : 31 lignes sous 1 %, **zéro entre 1 %
et 10 %**, 28 au-dessus — et **25 de ces 28 sont des émetteurs multi-classes**.
Ce n'est pas du bruit, c'est une structure. Recopier `marketCap` attribuerait
662,68 Md à la ligne préférentielle : le défaut `BAC-PL à 8 741 Md$` du
périmètre américain, à l'identique, sur **137 lignes sur 324**.

B3 sert les deux nombres séparément et **sans ambiguïté d'échelle** :
`numberCommonShares` (ON) et `numberPreferredShares` (PN), en unités d'actions,
vérifiés sur 10 émetteurs sur 10 — PETR4 à l'ACTION près contre
`sharesOutstanding` (ratio 1,0000000), ITUB4 à 0,09 %. C'est la différence de
nature avec le nombre d'actions de la CVM, écarté par `docs/cvm-bresil.md` §5.2
parce que **183 émetteurs sur 611 le déclarent en milliers sans rien qui les
distingue**.

LE MONTANT EST ÉCRIT EN DOLLARS, ET LE TAUX PORTE SA DATE
---------------------------------------------------------
`discovery_metrics.market_cap` est servi sous la clé `market_cap_usd`, et le
front **épingle le symbole `$` sur le NOM du champ** (`peersSelection.js`, avec
son raisonnement écrit). Y écrire des réaux afficherait « $ 264 Md » pour
51 Md : le défaut RIO.L, à un facteur 5,14 près. La conversion se fait donc à
l'écriture, au taux de référence BCE du jour de l'instantané, **et le taux est
écrit à côté du montant avec sa date** — un montant converti dont on ne peut
pas rejouer le taux n'est pas une mesure, c'est un chiffre.

Il n'existe pas de série USD/BRL à la BCE : la conversion passe par l'euro,
`USD/BRL = (USD/EUR) ÷ (BRL/EUR)`, les deux jambes prises **à la même date**.
Une seule jambe reportée d'un jour fabriquerait un taux qui n'a jamais existé.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping, Sequence

from app.services.b3_listed import accepts_supplement, trading_codes_of_detail
from app.services.discovery_metrics import (
    MARKET_CAP_COMPUTED,
    MARKET_CAP_FX_UNAVAILABLE,
    MARKET_CAP_ISSUER_UNVERIFIED,
    MARKET_CAP_NO_PRICE,
    MARKET_CAP_NO_SHARES,
    MARKET_CAP_PRICE_CURRENCY,
    MARKET_CAP_SHARE_COUNT_DISPUTED,
    MARKET_CAP_SHARED_PREFERRED,
)

__all__ = [
    "PRICE_CURRENCY",
    "SHARES_BASIS_B3_COMMON",
    "SHARES_BASIS_B3_PREFERRED",
    "SHARE_CLASS_COMMON",
    "SHARE_CLASS_PREFERRED",
    "CORROBORATION_BAND",
    "TRADING_CODE_RE",
    "corroboration_ratio",
    "has_single_share_category",
    "issuer_is_corroborated",
    "issuer_market_caps",
    "market_cap_usd",
    "share_count_is_disputed",
    "parse_b3_amount",
    "parse_trading_code",
    "qualify_market_cap",
    "share_class",
    "shares_for_class",
    "usd_per_brl",
]

# Devise de cotation attendue sur BVMF. Elle n'est jamais PRÉSUMÉE : l'ingestion
# la lit dans `history_metadata` de la MÊME réponse que la série de prix, comme
# l'exige la règle du dépôt sur les cotations en sous-unité. Une ligne servie
# dans une autre devise est refusée, pas convertie à l'aveugle.
PRICE_CURRENCY = "BRL"

SHARE_CLASS_COMMON = "ON"
SHARE_CLASS_PREFERRED = "PN"

# Convention publiée par la place, et **le code de classe est le SUFFIXE
# numérique du code de négociation** : 3 = ordinaire (ON), 4 = préférentielle
# (PN), 5/6/7/8 = PNA/PNB/PNC/PND, 11 = unit ou part de fonds, 31 à 39 = BDR,
# 10/12/13 = droits et reçus.
#
# Seuls ON et PN entrent dans ce module, et les trois exclusions sont des
# refus de NATURE, pas des trous :
#
# - un **BDR** (670 lignes vivantes) est le certificat d'un titre étranger : sa
#   capitalisation est celle de l'émetteur étranger, pas de la ligne ;
# - une **unit** (271 lignes) est un panier d'ON et de PN dont B3 ne publie pas
#   la composition — la capitaliser demanderait une proportion qu'on n'a pas ;
# - un **droit** ou un **reçu** (11 lignes) n'est pas un capital.
_CLASS_BY_CODE: dict[str, str] = {
    "3": SHARE_CLASS_COMMON,
    "4": SHARE_CLASS_PREFERRED,
    "5": SHARE_CLASS_PREFERRED,
    "6": SHARE_CLASS_PREFERRED,
    "7": SHARE_CLASS_PREFERRED,
    "8": SHARE_CLASS_PREFERRED,
}

# **Quatre caractères, pas quatre LETTRES.** La racine d'un code de négociation
# B3 peut porter un chiffre : `B3SA3` (B3 elle-même) en est l'exemple, et une
# regex `[A-Z]{4}` la laissait tomber du périmètre — une ligne perdue en
# silence, sans aucune erreur.
TRADING_CODE_RE = re.compile(r"^([A-Z0-9]{4})([0-9]{1,2})$")

# Base du nombre d'actions, SERVIE et jamais substituée en silence — même règle
# que les trois bases américaines. Les deux valeurs disent la catégorie ET la
# source, parce que ce ne sont ni la même donnée ni la même autorité que
# `dei_cover_page` ou `xbrl_period_end`.
#
# **Aucune des deux n'est datée, et c'est la source qui ne date pas.** Le
# payload B3 ne porte aucune date d'arrêté du décompte : `quotedPerSharSince`
# est la date de première cotation (23/06/2000 pour PETR) et le `lastDate` de
# `GetDetail` date la FICHE. `shares_as_of` reste donc **`null`** sur ces
# lignes — écrire la date de lecture y affirmerait un arrêté que B3 ne mesure
# pas.
SHARES_BASIS_B3_COMMON = "b3_common_shares_undated"
SHARES_BASIS_B3_PREFERRED = "b3_preferred_shares_undated"

_BASIS_BY_CLASS: dict[str, str] = {
    SHARE_CLASS_COMMON: SHARES_BASIS_B3_COMMON,
    SHARE_CLASS_PREFERRED: SHARES_BASIS_B3_PREFERRED,
}

_FIELD_BY_CLASS: dict[str, str] = {
    SHARE_CLASS_COMMON: "numberCommonShares",
    SHARE_CLASS_PREFERRED: "numberPreferredShares",
}


def parse_trading_code(symbol: str) -> tuple[str, str] | None:
    """`"PETR4.SA"` → `("PETR", "4")`. `None` si ce n'est pas un code B3.

    Le suffixe `.SA` est celui de Yahoo, pas de la place : il est retiré avant
    toute lecture. Un symbole qui ne se décompose pas en quatre caractères plus
    un ou deux chiffres n'est pas une ligne de cotation B3 ordinaire — les BDR
    à racine numérotée (`A1AP34`) en font partie, et ils n'ont rien à faire
    ici.
    """
    base = (symbol or "").strip().upper().removesuffix(".SA")
    match = TRADING_CODE_RE.match(base)
    if match is None:
        return None
    return match.group(1), match.group(2)


def share_class(class_code: str) -> str | None:
    """`"3"` → `"ON"`, `"5"` → `"PN"`, tout le reste → `None`."""
    return _CLASS_BY_CODE.get((class_code or "").strip())


def shares_basis(klass: str) -> str | None:
    """La base d'actions servie pour une catégorie. `None` hors ON/PN."""
    return _BASIS_BY_CLASS.get(klass)


def parse_b3_amount(raw: Any) -> Decimal | None:
    """`"7.442.231.382"` → `Decimal("7442231382")`. `None` si illisible.

    Format brésilien : le point sépare les milliers, la virgule les décimales.
    Lire ce nombre avec les conventions anglo-saxonnes rendrait 7,442 — sept
    actions au lieu de sept milliards, et un chiffre parfaitement plausible
    pour une coquille de société.

    Zéro et les valeurs négatives rendent `None` : un émetteur sans action
    préférentielle publie `0`, ce qui est un FAIT (ABEV, BBAS, WEGE…) mais pas
    un dénominateur — il n'y a alors aucune ligne PN à capitaliser.
    """
    if raw is None:
        return None
    text = str(raw).strip().replace(".", "").replace(",", ".")
    if not text:
        return None
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    if not value.is_finite() or value <= 0:
        return None
    return value


def shares_for_class(
    fiche: Mapping[str, Any] | None, klass: str
) -> Decimal | None:
    """Le nombre d'actions de la catégorie, dans une fiche B3 déjà gardée.

    **Jamais `totalNumberShares`.** Le total est ON + PN : l'appliquer à une
    ligne PN doublerait à peu près sa capitalisation (PETR4 : 12,89 Md contre
    5,45 Md, soit ×2,37).

    La fiche doit avoir passé `b3_listed.accepts_supplement` AVANT d'arriver
    ici — ce module ne sait pas d'où vient son dictionnaire, et c'est la seule
    chose qu'il ne peut pas vérifier lui-même.
    """
    field = _FIELD_BY_CLASS.get(klass)
    if field is None or not isinstance(fiche, Mapping):
        return None
    return parse_b3_amount(fiche.get(field))


def issuer_is_corroborated(
    *,
    fiche: Mapping[str, Any] | None,
    root: str,
    detail: Mapping[str, Any] | None,
    trading_code: str,
    cvm_cnpj: str | None = None,
) -> bool:
    """L'émetteur que B3 sert pour cette racine est-il bien celui de la ligne ?

    Quatre contrôles, **mesurés le 2026-09-20 sur les 328 racines du périmètre**
    et rangés du plus fort au plus faible. Aucun n'est redondant : chacun
    attrape ce que les autres laissent passer.

    1. **Les deux témoins de la fiche** (`accepts_supplement`) — `codeCVM`
       différent de `"0"` et `code` égal à la racine demandée. Ils refusent
       **34 lignes sur 421**, toutes des racines mortes de l'univers amont
       (`LAME`, `BTOW`, `CCRO`, `BRDT`…). Ils attrapent aussi, par construction,
       les trois faux verts mesurés : `QQQQQQ` (fiche de l'ETF `QQQQ`, 30 000
       actions), `ZZZZ` (« ISIN GENERIC », 2 actions) et `XXXX` (« RCS »,
       1 action), tous trois `codeCVM: "0"`.

    2. **Un capital social non nul.** C'est le contrôle qui ferme le cas
       `EMBR3`, et il a fallu le mesurer pour le découvrir : la racine `EMBR`
       rend « EMBRAST INDÚSTRIA E COMÉRCIO » avec `codeCVM: "917848"` et
       `code: "EMBR"` — **les deux premiers témoins PASSENT**. Ce qui la
       disqualifie est ailleurs : `stockCapital: "0,00"` et
       `totalNumberShares: "0"`. Une société sans aucune action n'est pas
       l'émetteur d'une ligne cotée.

    3. **Le code de négociation, quand `GetDetail` le déclare.** Mesuré :
       **316 lignes confirmées**, **2 CONTREDITES** — `JBSS3`, dont B3 dit que
       l'émetteur est « JBS N.V. » et ne cote plus que `JBSS32` (un BDR), et
       `PNVL4`, dont DIMED ne déclare plus que `PNVL3`. Les deux auraient reçu
       un compte d'actions sous un code que la place ne sert plus.

       **Le silence n'est PAS une contradiction.** 69 lignes reçoivent un
       `GetDetail` qui ne déclare AUCUN code — ce n'est pas propre aux lignes
       mortes : COSERN (`CSRN3`) et PETTENATI (`PTNT3`) sont dans ce cas. Les
       refuser confondrait « la source dit non » et « la source ne dit rien »,
       ce que la doctrine `null ≠ 0` interdit partout ailleurs. Elles restent
       gardées par les trois autres contrôles.

    4. **Le CNPJ, contre l'index de la CVM**, quand la ligne a un enregistrement
       `cvm_financial_metrics`. Deux autorités, deux identifiants, le contrôle
       de `docs/cvm-bresil.md` §6 réappliqué. Mesuré : **313 couples, 313
       concordants, 0 désaccord.** Il n'arbitre donc rien aujourd'hui — et
       c'est exactement pour cela qu'il est gratuit à écrire, et qu'il n'y a
       aucune raison de ne pas l'écrire.
    """
    if not isinstance(fiche, Mapping):
        return False
    if not accepts_supplement(dict(fiche), root):
        return False
    if parse_b3_amount(fiche.get("totalNumberShares")) is None:
        return False
    served = trading_codes_of_detail(detail if isinstance(detail, dict) else None)
    if served and trading_code.strip().upper() not in served:
        return False
    if cvm_cnpj:
        declared = str((detail or {}).get("cnpj") or "")
        if not declared or declared.zfill(14) != str(cvm_cnpj).zfill(14):
            return False
    return True


# Bande du corroborateur, **mesurée et non choisie**. Sur les 160 lignes
# corroborables du 2026-09-20 — celles dont B3 déclare une seule catégorie
# d'actions, donc dont le compte de classe EST le total de la société :
#
#     0,918 ─────────── 1,108      159 lignes
#     0,054                          1 ligne  (`JFEN3`)
#     rien entre 0,11 et 0,91
#
# L'écart légitime maximal vaut donc **11 %** — une différence de date
# d'instantané entre le décompte de B3 et celui de Yahoo. La bande retenue est
# **quatre fois et demie plus large** : elle ne peut pas refuser une ligne pour
# une raison de calendrier, et elle attrape le plus petit split ou regroupement
# qui existe, le facteur 2. C'est le même genre de séparation nette que la
# bimodalité mesurée en amont sur `marketCap` : on borne dans le vide, pas dans
# la distribution.
CORROBORATION_BAND: tuple[float, float] = (0.5, 2.0)


def has_single_share_category(fiche: Mapping[str, Any] | None) -> bool:
    """L'émetteur n'a-t-il qu'UNE catégorie d'actions chez B3 ?

    C'est la condition d'existence du témoin, et elle est lue dans la DONNÉE :
    le compte de la catégorie cotée vaut le total de la société, donc le
    `marketCap` de yfinance — qui porte la société entière — parle de la même
    chose que notre ligne.

    Sur un émetteur à deux catégories il n'y a **aucun témoin** : `marketCap`
    couvre les deux lignes, et le comparer à une seule rendrait un ratio de
    0,4 ou 0,6 sur des lignes parfaitement justes. Ces lignes sont servies sans
    corroboration, et le document le nomme.
    """
    if not isinstance(fiche, Mapping):
        return False
    total = parse_b3_amount(fiche.get("totalNumberShares"))
    if total is None:
        return False
    common = parse_b3_amount(fiche.get("numberCommonShares"))
    preferred = parse_b3_amount(fiche.get("numberPreferredShares"))
    return (common is None) != (preferred is None) and total in (common, preferred)


def corroboration_ratio(
    price: Any, shares: Decimal | None, quoted_market_cap: Any
) -> float | None:
    """`(cours × actions) / capitalisation cotée`, dans la devise de COTATION.

    `None` dès qu'un terme manque : sans témoin on ne refuse rien, on sert et
    on le dit. Le quotient est pris avant conversion — les deux membres sont en
    réaux, donc le taux de change n'entre pas dans le contrôle et ne peut pas
    en être la cause.
    """
    close = _dec(price)
    quoted = _dec(quoted_market_cap)
    if close is None or close <= 0 or shares is None or shares <= 0:
        return None
    if quoted is None or quoted <= 0:
        return None
    try:
        return float(close * shares / quoted)
    except (InvalidOperation, ZeroDivisionError, OverflowError):
        return None


def share_count_is_disputed(ratio: float | None) -> bool:
    """Le témoin contredit-il FRANCHEMENT le décompte ? `False` sans témoin.

    Strictement hors de la bande : un ratio de 2,0 tout rond est exactement ce
    qu'un split 2:1 non répercuté produit, donc il est refusé.
    """
    if ratio is None:
        return False
    low, high = CORROBORATION_BAND
    return not (low < ratio < high)


def usd_per_brl(
    usd_per_eur: Mapping[str, Any] | None,
    brl_per_eur: Mapping[str, Any] | None,
    on_or_before: date,
) -> tuple[float, date] | None:
    """`(taux USD pour 1 BRL, date du fixing)`, ou `None`. Jamais un taux nu.

    **Les deux jambes viennent de la MÊME date de fixing**, la plus récente à
    `on_or_before` ou avant où les deux séries publient. La BCE ne publie ni le
    week-end ni les jours fériés TARGET : chercher « la dernière date connue de
    chaque série » indépendamment fabriquerait un croisement entre deux jours
    différents, c'est-à-dire un taux qui n'a jamais existé. C'est la règle de
    l'`as_of` unique de `/macro/us/curve` — une courbe faite de points pris à
    des jours différents n'est pas une courbe.

    Aucune interpolation. Le report en arrière jusqu'à la dernière publication
    est en revanche assumé et **daté** : c'est exactement ce que
    `/portfolio/performance` fait de son taux sans risque €STR, et la date
    servie permet de voir le report au lieu de le deviner.
    """
    if not usd_per_eur or not brl_per_eur:
        return None
    common = set(usd_per_eur) & set(brl_per_eur)
    best: date | None = None
    for iso in common:
        try:
            day = date.fromisoformat(str(iso)[:10])
        except (TypeError, ValueError):
            continue
        if day > on_or_before:
            continue
        if best is None or day > best:
            best = day
    if best is None:
        return None
    key = best.isoformat()
    try:
        usd = float(usd_per_eur[key])
        brl = float(brl_per_eur[key])
    except (TypeError, ValueError, KeyError):
        return None
    if not (usd > 0 and brl > 0):
        return None
    return usd / brl, best


def qualify_market_cap(
    *,
    klass: str | None,
    issuer_confirmed: bool,
    preferred_class_is_shared: bool,
    price_currency: str | None,
    has_price: bool,
    has_shares: bool,
    share_count_disputed: bool = False,
    has_fx: bool,
) -> str:
    """Le statut d'une ligne BVMF : `computed`, ou une RAISON servie.

    L'ordre des refus est significatif — **le plus structurel d'abord**, pour
    qu'une ligne refusée le soit pour la cause qui la disqualifie vraiment et
    non pour le premier symptôme rencontré. Une ligne dont l'émetteur n'est pas
    corroboré n'a pas besoin qu'on lui cherche un cours.

    1. **Émetteur non corroboré** (`b3_issuer_not_corroborated`) — la garde à
       trois témoins de `b3_listed` n'est pas passée. C'est le refus qui
       existe parce que **B3 ne dit jamais « inconnu »** : `QQQQQQ` rend une
       fiche d'ETF complète en HTTP 200, et la racine `EMBR` rend EMBRAST.
    2. **Compte PN partagé entre plusieurs classes préférentielles**
       (`preferred_share_count_shared_between_classes`) — B3 publie **un seul**
       `numberPreferredShares` pour toutes les classes. Mesuré le 2026-09-20 :
       **12 racines portent deux lignes PN vivantes**, soit **24 lignes**
       (`USIM5`/`USIM6`, `BRKM5`/`BRKM6`, `BRSR5`/`BRSR6`, `CESP5`/`CESP6`…).
       Attribuer le total à chacune compterait le même capital deux fois ; le
       répartir demanderait une proportion que B3 ne publie pas.
    3. **Devise de cotation inattendue** (`price_currency_unexpected`) — la
       devise est lue dans la réponse de prix, jamais déduite du suffixe
       `.SA`. C'est la leçon de `RIO.L`, où le suffixe `.L` porte du GBP, du
       GBp et de l'USD.
    4. **Cours, actions, taux** — les trois termes du produit, dans cet ordre.

    5. **Décompte contredit par la capitalisation cotée**
       (`share_count_contradicted_by_market_cap`) — entre les actions et le
       taux, parce qu'on ne peut disputer un décompte qu'une fois qu'on l'a.
       B3 ne date pas son décompte : un split survenu depuis sa dernière mise à
       jour interne le rend faux d'un FACTEUR. Là où l'émetteur n'a qu'une
       catégorie, `marketCap` porte la même société que notre ligne et sert de
       témoin ; mesuré sur 160 lignes corroborables, **une seule** est hors
       bande — `JFEN3`, à 0,054, soit un facteur 18,6 : B3 lui attribue
       2 560 549 actions pour un capital social de 3,10 Md BRL, ce qui ferait
       1 209 BRL par action sur une ligne qui cote 0,43.

    Aucun refus n'écrit un montant : `null` reste `null`, et un filtre
    `min_market_cap` écarte la ligne comme `roe > 15` écarte un ROE inconnu.
    """
    if klass not in _BASIS_BY_CLASS:
        return MARKET_CAP_NO_SHARES
    if not issuer_confirmed:
        return MARKET_CAP_ISSUER_UNVERIFIED
    if preferred_class_is_shared:
        return MARKET_CAP_SHARED_PREFERRED
    if not has_price:
        return MARKET_CAP_NO_PRICE
    if (price_currency or "").strip().upper() != PRICE_CURRENCY:
        return MARKET_CAP_PRICE_CURRENCY
    if not has_shares:
        return MARKET_CAP_NO_SHARES
    if share_count_disputed:
        return MARKET_CAP_SHARE_COUNT_DISPUTED
    if not has_fx:
        return MARKET_CAP_FX_UNAVAILABLE
    return MARKET_CAP_COMPUTED


def market_cap_usd(
    price_brl: Any, shares: Decimal | None, usd_per_brl_rate: Any
) -> float | None:
    """`cours × actions × taux`, en dollars. `None`, jamais zéro par défaut.

    Les trois termes sont manipulés en `Decimal` : un produit de l'ordre de
    10^11 avec un taux à six décimales perd sa fin en binaire, et le montant
    servi doit être rejouable depuis les trois colonnes qui l'accompagnent.
    """
    close = _dec(price_brl)
    rate = _dec(usd_per_brl_rate)
    if close is None or close <= 0:
        return None
    if shares is None or shares <= 0:
        return None
    if rate is None or rate <= 0:
        return None
    try:
        return float(close * shares * rate)
    except (InvalidOperation, OverflowError):
        return None


def preferred_classes_by_root(symbols: Sequence[str]) -> dict[str, list[str]]:
    """`{racine: [lignes PN vivantes]}`, pour les racines qui en portent PLUSIEURS.

    C'est le périmètre du refus n° 2 de `qualify_market_cap`, calculé sur les
    lignes réellement vivantes et jamais sur l'annuaire : une classe
    préférentielle radiée ne partage plus rien.
    """
    found: dict[str, list[str]] = {}
    for symbol in symbols:
        parsed = parse_trading_code(symbol)
        if parsed is None:
            continue
        root, code = parsed
        if share_class(code) != SHARE_CLASS_PREFERRED:
            continue
        found.setdefault(root, []).append(symbol.strip().upper())
    return {
        root: sorted(lines) for root, lines in found.items() if len(lines) > 1
    }


# --- D262 : la capitalisation de l'ÉMETTEUR, somme de ses classes cotées ------
#
# Mesuré en production le 2026-12-25 (`docs/phase0/d262-capitalisation-b3.md`) :
# 8 racines sur 41 portent deux classes `computed`, et la plus grosse ne pèse que
# 52 à 67 % de l'émetteur — PETR3 servie à 61,0 Md $ pour 100,6 Md $. La voie US
# écrit, elle, l'émetteur entier. Pour comparer les deux voies, il faut donc la
# somme des classes ; et **quand une classe manque, la somme n'existe pas** :
# EQPA3 porte un chiffre, EQPA5 et EQPA6 sortent en
# `preferred_share_count_shared_between_classes`. Une somme partielle servie
# comme un total serait le défaut lui-même, rangé sous un autre nom.
ISSUER_CAP_COMPUTED = "computed"
#: Une classe cotée de la racine n'a pas de capitalisation (refus de la ligne).
ISSUER_CAP_CLASS_WITHOUT_CAP = "share_class_without_market_cap"
#: B3 déclare des actions d'une catégorie qu'aucune ligne vivante ne cote :
#: pas de cours, donc pas de valeur — et aucun cours emprunté à l'autre classe.
ISSUER_CAP_CATEGORY_NOT_LISTED = "declared_share_category_not_listed"
#: Les classes ont clos à des séances différentes : la somme mêlerait deux jours,
#: comme un taux croisé dont les jambes ne sont pas du même fixing.
ISSUER_CAP_DIFFERENT_SESSIONS = "share_classes_priced_on_different_sessions"

_CATEGORY_FIELDS: tuple[tuple[str, str], ...] = (
    (SHARE_CLASS_COMMON, "numberCommonShares"),
    (SHARE_CLASS_PREFERRED, "numberPreferredShares"),
)


def issuer_market_caps(
    lines: Sequence[Mapping[str, Any]],
    fiches: Mapping[str, Mapping[str, Any] | None],
) -> dict[str, tuple[float | None, str]]:
    """`{symbole: (capitalisation de l'émetteur en $, statut)}`, par racine.

    `lines` porte, pour chaque ligne du périmètre : `symbol`, `root`, `class`,
    `market_cap` (celle de la CLASSE, déjà calculée) et `price_date`. `fiches`
    porte la fiche B3 de chaque racine (`GetListedSupplementCompany`).

    Chaque ligne de la racine reçoit le MÊME montant : c'est la taille de
    l'émetteur, ce que la bande de pairs et le tri comparent. Il ne se somme
    donc pas d'une ligne à l'autre.

    Refus, du plus structurel au plus circonstanciel :

    1. une ligne de la racine sans capitalisation → `ISSUER_CAP_CLASS_WITHOUT_CAP`
       (le refus de la ligne, émetteur non corroboré compris, se propage) ;
    2. une catégorie déclarée par B3 (actions > 0) sans ligne vivante →
       `ISSUER_CAP_CATEGORY_NOT_LISTED` ;
    3. des clôtures de dates différentes → `ISSUER_CAP_DIFFERENT_SESSIONS`.
    """
    by_root: dict[str, list[Mapping[str, Any]]] = {}
    for line in lines:
        by_root.setdefault(str(line["root"]), []).append(line)

    out: dict[str, tuple[float | None, str]] = {}
    for root, members in by_root.items():
        status = _issuer_cap_status(members, fiches.get(root))
        total: float | None = None
        if status == ISSUER_CAP_COMPUTED:
            summed = sum(
                (Decimal(str(m["market_cap"])) for m in members), Decimal(0)
            )
            total = float(summed)
        for member in members:
            out[str(member["symbol"])] = (total, status)
    return out


def _issuer_cap_status(
    members: Sequence[Mapping[str, Any]], fiche: Mapping[str, Any] | None
) -> str:
    if any(_dec(m.get("market_cap")) is None for m in members):
        return ISSUER_CAP_CLASS_WITHOUT_CAP
    listed = {m.get("class") for m in members}
    for klass, field in _CATEGORY_FIELDS:
        declared = parse_b3_amount((fiche or {}).get(field)) is not None
        if declared and klass not in listed:
            return ISSUER_CAP_CATEGORY_NOT_LISTED
    if len({m.get("price_date") for m in members}) > 1:
        return ISSUER_CAP_DIFFERENT_SESSIONS
    return ISSUER_CAP_COMPUTED


def _dec(value: Any) -> Decimal | None:
    """Nombre → `Decimal` exact et fini, `None` sinon.

    Passage par `str` obligatoire : `Decimal(float)` traîne la poussière
    binaire du flottant. Même règle que `financial_metrics._dec` et
    `discovery_metrics._dec`.
    """
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return number if number.is_finite() else None
