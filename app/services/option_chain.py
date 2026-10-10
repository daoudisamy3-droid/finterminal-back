"""Volatilité implicite et chaîne d'options — logique PURE, zéro réseau.

**AUCUNE OPTION N'EST DÉTENUE ET AUCUNE NE LE SERA.** Ce module sert une
MESURE DE RISQUE, jamais une suggestion de position : aucun verdict, aucun
classement, aucun qualificatif. `tests/test_option_chain.py` grep une liste de
mots interdits dans les textes RÉELLEMENT servis (OpenAPI réelle et
`list_tools()`), sur le modèle de `scripts/check-benchmark.mjs` côté front.

Décision : `docs/implied-volatility-options.md`.
Mesures : `docs/phase0/implied-volatility-options.md`.
Sonde rejouable : `scripts/measure_option_chain.py`.

CE QUE LA SOURCE SERT VRAIMENT, ET CE QU'ELLE NE SERT PAS
---------------------------------------------------------

Panel de 14 cotations, 4 907 lignes de contrats, 2026-10-10, yfinance 0.2.66
(`docs/phase0/implied-volatility-options.md`).

**1. `impliedVolatility == 0.0` n'existe pas — 0 ligne sur 4 907.** La
sentinelle de la source n'est pas zéro, c'est **`1.0000000000000003e-05`**,
servie **288 fois sur 4 907 (5,87 %)**, et toujours le MÊME flottant au
dernier bit. Une volatilité réellement calculée ne retomberait pas 288 fois
sur les dix-sept chiffres du même nombre : c'est un plancher de solveur, donc
une ABSENCE. Sa cause est nommée et mesurée — **288 lignes sur 288 sont
`inTheMoney`, soit 100,0 %** : Yahoo ne sait pas inverser une option dans la
monnaie dont la cotation est sous sa valeur intrinsèque. Le `bid` à zéro ne la
caractérise pas (64,2 % seulement), l'intérêt ouvert nul non plus (68,1 %).

Conséquence : `implied_volatility` sort à **`null`** avec
`IV_SENTINEL_REASON`, jamais à `0.0` ni à `0.00001`. C'est la règle du dépôt
(« `null` n'est jamais `0` ») appliquée à une sentinelle qui n'est pas zéro —
et c'est le point où le brief de ce chantier était mesurablement faux.

**2. Le vrai défaut de cette source est l'ÂGE, pas le zéro.**
`lastTradeDate` dit quand le strike a traité pour la dernière fois.
**43,73 % des 4 907 lignes n'ont pas traité depuis plus de 7 jours** et
**18,61 % depuis plus de 30 jours**, jusqu'à **689,9 jours** sur TMDX. Une IV
lue sur un strike qui n'a pas traité depuis 690 jours est un prix PÉRIMÉ servi
comme une mesure du présent, et rien dans la ligne ne le signale.

Elle n'est pourtant **pas nullée** : un prix réellement traité est un fait, et
fabriquer une absence là où il y a une donnée datée serait l'erreur
symétrique. Chaque point servi porte donc son `age_days`, son `as_of` (la date
du dernier échange de CE strike) et un `stale` contre un seuil NOMMÉ. C'est le
traitement de `data_age_days` du short interest FINRA, pas celui de la
sentinelle.

**3. La fraîcheur se concentre au centre, et c'est ce qui rend quelque chose
servable.** Le point à la monnaie, lui, est frais : sur les **77** points ATM
mesurés, **53,25 % ont moins d'un jour**, 66,23 % moins de trois, et
**24,68 % dépassent 7 jours** (maximum 43,81 j). Dans la bande 80-120 % du
cours, **23,30 %** des 1 953 lignes dépassent 7 jours contre 43,73 % sur
l'ensemble. Les ailes sont mortes, le centre vit — d'où une structure par
terme et un skew bornés à la bande, et jamais un chiffre agrégé sans son âge.

**4. Hors US, la source ne LÈVE PAS : elle sert un vide indiscernable de
celui d'un symbole inconnu.** Les six cotations hors US du panel (RIO.L,
AIXA.DE, PETR4.SA, 6758.T, ISDW.L, VUSA.L) rendent toutes `options == ()` et
`option_chain()` à trois champs `None` — exactement comme `ZZZZ`, qui
n'existe pas. C'est le piège #1 du dépôt (le gestionnaire d'erreur de
yfinance) qui se reproduit ici, et **en 0.2.66, pas seulement en 1.7.0**.

Le discriminateur existe, il est dans la MÊME lecture, et c'est `_underlying`
(cf. `YFinanceService.get_option_chain`) : **0 clé** pour `ZZZZ` et `AIXA`,
**62 à 84 clés** avec un cours réel pour les six hors US. `Ticker.options`
l'efface — il réduit les deux cas au même tuple vide — donc il ne suffit pas.

**5. « Hors US » n'est pas le bon critère : c'est la PLACE.** `SAP` sert
**15 échéances et 658 lignes** sur sa cotation de New York, quand `SAP.DE` n'en
sert aucune. Le texte servi ne dit donc jamais « ce titre n'a pas de
volatilité implicite » : il dit que la source ne liste aucune option **sur
cette cotation**, et nomme le contre-exemple.

**6. AUCUNE dépendance à l'ordre.** Le dépôt a payé
`funds_data.description` (lève au premier accès, REND ensuite, 2026-10-04).
Mesuré ici sur trois ordres — chaîne datée d'abord, `options` puis chaîne,
chaîne sans date puis datée — les empreintes `repr` des IV et des strikes sont
**identiques** sur les trois, et le vide reste vide au second accès sur RIO.L,
AIXA.DE et ZZZZ. La parade du dépôt est quand même appliquée : **la sonde et
la donnée sont la MÊME lecture**, le cours de référence venant du bloc
`underlying` de la réponse qui porte la chaîne, jamais d'un `.info` séparé.

CE QUI EST REFUSÉ, PAR CHAMP, AVEC SA RAISON
---------------------------------------------

Cf. `REFUSED_FIELDS`. Aucun de ces champs n'est approché : un chiffre voisin
d'une grandeur absente ressemble trait pour trait à cette grandeur.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Mapping, Sequence

# Version de forme du payload. Elle entre dans la clé de cache : changer la
# forme sans l'incrémenter servirait l'ancienne jusqu'à expiration du TTL.
SHAPE_VERSION = "v1"

# --- LA SENTINELLE -------------------------------------------------------
#
# Mesurée : `1.0000000000000003e-05`, 288 occurrences sur 4 907 lignes, et
# AUCUNE ligne du panel ne tombe dans l'intervalle ouvert
# ]1e-05 ; 1e-02[. On ne compare pas à ce flottant par égalité : son dernier
# bit est un détail d'implémentation du solveur de Yahoo, et une égalité
# exacte redeviendrait fausse en silence le jour où il change. On borne par un
# PLAFOND nommé, à 1e-4 — soit 0,01 % de volatilité annualisée, qu'aucune
# option listée ne porte réellement.
IV_SENTINEL_MEASURED = 1.0000000000000003e-05
IV_SENTINEL_CEILING = 1e-4
IV_SENTINEL_REASON = "source_sentinel_not_a_volatility"
IV_MISSING_REASON = "not_served_by_source"

# Seuil d'ancienneté. 7 jours, et il est NOMMÉ dans le payload plutôt que
# choisi en silence : au-delà, le dernier échange de ce strike est antérieur à
# la semaine de bourse en cours. Ce n'est pas un seuil de validité — rien n'est
# nullé par l'âge — c'est le seuil contre lequel `stale` se lit.
STALE_AFTER_DAYS = 7

# La bande de moneyness servie pour le skew. 80 % à 120 % du cours : mesuré,
# elle concentre la fraîcheur (23,30 % de lignes au-delà de 7 jours contre
# 43,73 % sur toute la chaîne) et elle couvre 31,9 % à 56,7 % des lignes selon
# le symbole. Au-delà, les strikes n'ont jamais traité.
MONEYNESS_BAND_LOW = 0.8
MONEYNESS_BAND_HIGH = 1.2

# Plafond de lectures. AAPL, le marché d'options le plus liquide du panel,
# sert 21 échéances ; 24 laisse de la marge sans ouvrir la porte à un symbole
# qui en servirait cent. Coût mesuré : 0,077 s par lecture datée (médiane
# AAPL), donc ~1,9 s pour 24, loin des 20 s du front.
MAX_EXPIRATIONS_MEASURED = 24

# Les trois classes de sortie de la source. Elles ne se confondent pas, et
# c'est toute la décision de ce module.
CLASS_SERVED = "options_served"
CLASS_NO_LISTED = "known_without_listed_options"
CLASS_UNKNOWN = "symbol_unknown"

NO_LISTED_REASON = "no_listed_options_on_this_quotation"

# L'unité COMMUNE des deux jambes de la confrontation. Une seule constante,
# partagée par les deux, parce que c'est l'égalité des deux étiquettes qui
# garantit la soustraction — cf. `comparison_block`.
UNIT_ANNUALIZED_PCT = "pourcentage annualisé"

# LE TEXTE SERVI. Il dit la seule chose qu'un lecteur ne peut pas inférer du
# payload, et le test exige sa présence littérale : une volatilité implicite
# est un PRIX, pas une mesure du passé.
IMPLIED_VOLATILITY_NOTE = (
    "La volatilité implicite est un PRIX, pas une mesure du passé. Elle est "
    "extraite par la source du prix auquel un contrat se négocie aujourd'hui, "
    "donc elle décrit ce que le marché fait payer pour une incertitude "
    "FUTURE. La volatilité réalisée et le GARCH(1,1) que sert "
    "/api/v1/ticker/{symbol}/volatility sont au contraire calculés sur des "
    "clôtures DÉJÀ observées. Les deux grandeurs s'expriment en pourcentage "
    "annualisé et ne mesurent pas la même chose : les confondre, ou les "
    "additionner, reviendrait à ranger deux grandeurs sous un seul nom. "
    "Chaque base est étiquetée dans le bloc `comparison`. Aucune option n'est "
    "détenue et aucune position n'est suggérée ici : c'est une mesure de "
    "risque. Décision : docs/implied-volatility-options.md, mesures : "
    "docs/phase0/implied-volatility-options.md."
)

# L'ÂGE, dit dans le payload. Même règle que `fx.approximation` du bloc
# risque : un lecteur de l'API n'a pas à ouvrir le dépôt pour l'apprendre.
AGE_NOTE = (
    "Chaque point porte `age_days` et `as_of`, qui datent le DERNIER ÉCHANGE "
    "du contrat, et non la lecture. Mesuré sur 4 907 lignes le 2026-10-10 : "
    "43,73 % des lignes n'avaient pas traité depuis plus de 7 jours et "
    "18,61 % depuis plus de 30 jours, jusqu'à 689,9 jours. Un point dont "
    "`stale` vaut vrai porte une volatilité implicite extraite d'un prix "
    "antérieur au seuil `params.stale_after_days` : la valeur est réelle, sa "
    "date ne l'est pas. Elle n'est pas remplacée par `null` — un échange qui a "
    "eu lieu est un fait. Mesures : docs/phase0/implied-volatility-options.md."
)

# Le refus de la sentinelle, dit dans le payload.
SENTINEL_NOTE = (
    "`impliedVolatility == 0.0` n'a JAMAIS été servi par la source : 0 ligne "
    "sur 4 907. Sa sentinelle d'absence vaut 1.0000000000000003e-05, servie "
    "288 fois sur 4 907 (5,87 %) et toujours au même bit — un plancher de "
    "solveur, pas une volatilité. Sa cause est mesurée : 288 lignes sur 288, "
    "soit 100,0 %, sont `inTheMoney`, la source ne sachant pas inverser une "
    "option dans la monnaie cotée sous sa valeur intrinsèque. Toute valeur "
    "sous `params.sentinel_ceiling` sort donc à `null` avec la raison "
    "`source_sentinel_not_a_volatility`, et la valeur brute reste lisible "
    "dans `implied_volatility_source` pour que le refus soit auditable. "
    "Mesures : docs/phase0/implied-volatility-options.md."
)

# --- LES REFUS, PAR CHAMP ------------------------------------------------
#
# Chacun porte sa raison NOMMÉE. Un champ absent coûte moins cher qu'un champ
# rempli par une approximation : une approximation ressemble trait pour trait à
# une mesure.
REFUSED_FIELDS: dict[str, str] = {
    # Aucun grec n'est dans la réponse de la source. Les recalculer exigerait
    # un modèle (Black-Scholes), un taux sans risque et un dividende attendu
    # par échéance — trois hypothèses qu'on servirait sous un nom qui promet
    # une lecture de marché.
    "greeks": (
        "La source ne sert aucun grec : les 14 colonnes mesurées sont "
        "contractSymbol, lastTradeDate, strike, lastPrice, bid, ask, change, "
        "percentChange, volume, openInterest, impliedVolatility, inTheMoney, "
        "contractSize, currency. Les recalculer demanderait un modèle, un taux "
        "sans risque et un dividende attendu par échéance : trois hypothèses "
        "servies sous un nom qui promet une lecture de marché."
    ),
    # Un rang de volatilité implicite demande un historique d'IV. Le dépôt
    # n'en stocke aucun, et le reconstruire depuis la chaîne du jour est
    # impossible par construction.
    "implied_volatility_rank": (
        "Un rang ou un percentile de volatilité implicite se calcule sur un "
        "HISTORIQUE d'IV. La source ne sert que la chaîne de l'instant et le "
        "dépôt n'archive aucune IV : il n'y a pas de fenêtre sur laquelle "
        "ranger la valeur du jour. Le servir supposerait une distribution "
        "qu'on n'a pas mesurée."
    ),
    # Un skew scalaire (risk reversal 25 delta) exige des deltas.
    "skew_measure": (
        "Un skew résumé en un nombre — écart entre deux strikes de delta "
        "donné — exige les deltas, que la source ne sert pas, et une "
        "convention de delta qui n'a pas été mesurée ici. La courbe IV par "
        "strike est servie telle quelle dans `skew.points`, avec la moneyness "
        "et l'âge de chaque point ; la réduire à un scalaire est une décision "
        "que ce module ne prend pas."
    ),
    # Pas d'IV à maturité constante.
    "constant_maturity_implied_volatility": (
        "Une volatilité implicite à maturité constante (30 jours, par exemple) "
        "EXIGE d'interpoler entre deux échéances. Deux échéances "
        "interpolées produisent un nombre qu'aucune date ne porte, et les "
        "échéances mesurées sont irrégulières — les écarts consécutifs vont de "
        "2 à 364 jours sur le panel. C'est la règle de /macro/us/curve : des "
        "points cotés, aucune interpolation."
    ),
    # Pas de volume ou d'intérêt ouvert agrégé en ratio put/call servi comme
    # un indicateur : ce serait un classement déguisé.
    "put_call_ratio": (
        "Le ratio put/call est servable arithmétiquement mais il est lu "
        "partout comme un indicateur de sens de marché, c'est-à-dire comme un "
        "verdict. Ce module n'en sert aucun. Les volumes et intérêts ouverts "
        "bruts sont dans `coverage`, par échéance, sans agrégat directionnel."
    ),
}


def _is_missing(value: Any) -> bool:
    """`None`, `NaN`, ou rien du tout. **`0.0` n'est PAS manquant.**"""
    if value is None:
        return True
    try:
        return bool(value != value)  # NaN
    except (TypeError, ValueError):
        return False


def _as_float(value: Any) -> float | None:
    if _is_missing(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int | None:
    f = _as_float(value)
    return None if f is None else int(f)


def implied_volatility_of(row: Mapping[str, Any]) -> tuple[float | None, str | None]:
    """L'IV d'une ligne de contrat, ou `None` avec sa raison NOMMÉE.

    Trois sorties, et elles ne se confondent pas :

    - un nombre strictement au-dessus du plafond de sentinelle ;
    - `None` + `source_sentinel_not_a_volatility` quand la source a rendu son
      plancher de solveur (mesuré à 1.0000000000000003e-05, 288 fois sur
      4 907, dont 288 sur 288 dans la monnaie) ;
    - `None` + `not_served_by_source` quand le champ est absent ou `NaN`.

    **Jamais `0.0`.** Un zéro de volatilité implicite serait une option sans
    incertitude, ce qui n'existe pas ; un zéro servi à la place d'un `null`
    entrerait dans une moyenne.
    """
    raw = _as_float(row.get("impliedVolatility"))
    if raw is None:
        return None, IV_MISSING_REASON
    if raw < IV_SENTINEL_CEILING:
        return None, IV_SENTINEL_REASON
    return raw, None


def age_days(last_trade: Any, now: datetime) -> float | None:
    """Âge du DERNIER ÉCHANGE du contrat, en jours, ou `None`.

    `None` et pas `0.0` : une date absente n'est pas un échange d'aujourd'hui.
    """
    if _is_missing(last_trade):
        return None
    stamp = last_trade
    to_py = getattr(stamp, "to_pydatetime", None)
    if callable(to_py):
        stamp = to_py()
    if isinstance(stamp, str):
        try:
            stamp = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(stamp, datetime):
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return (now - stamp).total_seconds() / 86400.0


def _iso(last_trade: Any) -> str | None:
    if _is_missing(last_trade):
        return None
    to_py = getattr(last_trade, "to_pydatetime", None)
    stamp = to_py() if callable(to_py) else last_trade
    if isinstance(stamp, str):
        return stamp
    if not isinstance(stamp, datetime):
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def contract_point(
    row: Mapping[str, Any], spot: float | None, side: str, now: datetime
) -> dict[str, Any]:
    """Un point servi, avec son IV, sa moneyness, son âge et son refus éventuel.

    `implied_volatility_source` porte la valeur BRUTE de la source, y compris
    quand elle est refusée : un écrêtage muet serait un chiffre fabriqué, et
    c'est la règle de `tax_rate_bounded` et de `days_to_cover_finra`.
    """
    iv, reason = implied_volatility_of(row)
    strike = _as_float(row.get("strike"))
    age = age_days(row.get("lastTradeDate"), now)
    return {
        "contract": row.get("contractSymbol"),
        "side": side,
        "strike": strike,
        "moneyness": (strike / spot) if (strike is not None and spot) else None,
        "implied_volatility": iv,
        "implied_volatility_unavailable_reason": reason,
        "implied_volatility_source": _as_float(row.get("impliedVolatility")),
        "in_the_money": bool(row.get("inTheMoney")) if row.get("inTheMoney") is not None else None,
        "bid": _as_float(row.get("bid")),
        "ask": _as_float(row.get("ask")),
        "last_price": _as_float(row.get("lastPrice")),
        "volume": _as_int(row.get("volume")),
        "open_interest": _as_int(row.get("openInterest")),
        "currency": row.get("currency"),
        "contract_size": row.get("contractSize"),
        "as_of": _iso(row.get("lastTradeDate")),
        "age_days": age,
        "stale": None if age is None else age > STALE_AFTER_DAYS,
    }


def at_the_money_point(
    rows: Sequence[Mapping[str, Any]],
    spot: float | None,
    side: str,
    now: datetime,
) -> dict[str, Any] | None:
    """Le point à la monnaie : le strike le plus proche du cours qui porte une IV.

    Les lignes dont l'IV est la sentinelle sont ÉCARTÉES de la recherche, pas
    servies avec un `null` : un point ATM à `null` serait indiscernable d'une
    échéance sans ATM, alors qu'il existe presque toujours un strike voisin
    qui porte une vraie IV. Le compte des lignes écartées reste dans
    `coverage`.
    """
    candidates = [
        row
        for row in rows
        if implied_volatility_of(row)[0] is not None
        and _as_float(row.get("strike")) is not None
    ]
    if not candidates or not spot:
        return None
    best = min(candidates, key=lambda r: abs(float(r["strike"]) - spot))
    return contract_point(best, spot, side, now)


def _chain_coverage(
    rows: Sequence[Mapping[str, Any]], now: datetime
) -> dict[str, Any]:
    """Les compteurs d'une chaîne. Aucun taux calculé sur zéro ligne."""
    total = len(rows)
    sentinel = 0
    missing = 0
    stale = 0
    measurable = 0
    oldest: float | None = None
    for row in rows:
        iv, reason = implied_volatility_of(row)
        if reason == IV_SENTINEL_REASON:
            sentinel += 1
        elif reason == IV_MISSING_REASON:
            missing += 1
        age = age_days(row.get("lastTradeDate"), now)
        if age is not None:
            measurable += 1
            if age > STALE_AFTER_DAYS:
                stale += 1
            oldest = age if oldest is None else max(oldest, age)
    return {
        "contracts": total,
        "implied_volatility_sentinel": sentinel,
        "implied_volatility_sentinel_rate": (sentinel / total) if total else None,
        "implied_volatility_missing": missing,
        "stale_contracts": stale,
        "stale_rate": (stale / measurable) if measurable else None,
        "age_days_max": oldest,
        "age_measurable": measurable,
    }


def term_structure_point(
    expiration: str,
    calls: Sequence[Mapping[str, Any]],
    puts: Sequence[Mapping[str, Any]],
    spot: float | None,
    now: datetime,
    today: date,
) -> dict[str, Any]:
    """Un point de la structure par terme : l'IV à la monnaie d'une échéance.

    **Le call ET le put sont servis côte à côte, jamais moyennés.** Deux
    contrats différents sur le même strike peuvent porter deux IV différentes,
    et leur moyenne serait un nombre qu'aucun contrat ne cote.
    """
    exp = date.fromisoformat(expiration)
    call_atm = at_the_money_point(calls, spot, "call", now)
    put_atm = at_the_money_point(puts, spot, "put", now)
    ages = [
        p["age_days"]
        for p in (call_atm, put_atm)
        if p is not None and p["age_days"] is not None
    ]
    return {
        "expiration": expiration,
        "days_to_expiry": (exp - today).days,
        "call_at_the_money": call_atm,
        "put_at_the_money": put_atm,
        # `stale` du POINT : vrai dès qu'une des deux jambes servies dépasse le
        # seuil. Un point de structure par terme dont une moitié est périmée
        # n'est pas comparable à un point frais.
        "stale": None if not ages else max(ages) > STALE_AFTER_DAYS,
        "coverage": _chain_coverage(list(calls) + list(puts), now),
    }


def skew_block(
    expiration: str,
    calls: Sequence[Mapping[str, Any]],
    puts: Sequence[Mapping[str, Any]],
    spot: float | None,
    now: datetime,
) -> dict[str, Any]:
    """L'IV par strike dans la bande 80-120 %, chaque point avec son âge.

    Bornée à la bande, et la borne est servie : hors bande, les strikes n'ont
    pour l'essentiel jamais traité (43,73 % de lignes au-delà de 7 jours sur
    toute la chaîne contre 23,30 % dans la bande). Servir la chaîne entière
    noierait les points vivants, et la tronquer sans le dire serait pire.
    """
    points: list[dict[str, Any]] = []
    for side, rows in (("call", calls), ("put", puts)):
        for row in rows:
            iv, _ = implied_volatility_of(row)
            strike = _as_float(row.get("strike"))
            if iv is None or strike is None or not spot:
                continue
            m = strike / spot
            if not (MONEYNESS_BAND_LOW <= m <= MONEYNESS_BAND_HIGH):
                continue
            points.append(contract_point(row, spot, side, now))
    points.sort(key=lambda p: (p["strike"], p["side"]))
    stale = [p for p in points if p["stale"]]
    return {
        "expiration": expiration,
        "moneyness_band": [MONEYNESS_BAND_LOW, MONEYNESS_BAND_HIGH],
        "points": points,
        "points_served": len(points),
        "points_stale": len(stale),
        "points_stale_rate": (len(stale) / len(points)) if points else None,
        # Le refus du scalaire, répété ICI et pas seulement dans `refused` :
        # c'est à côté de la courbe qu'un lecteur cherchera le nombre.
        "skew_measure": None,
        "skew_measure_unavailable_reason": REFUSED_FIELDS["skew_measure"],
    }


def comparison_block(
    implied_point: dict[str, Any] | None,
    expiration: str | None,
    days_to_expiry: int | None,
    volatility_payload: Mapping[str, Any] | None,
    volatility_unavailable_reason: str | None,
) -> dict[str, Any]:
    """La CONFRONTATION, avec ses DEUX BASES ÉTIQUETÉES et aucun verdict.

    Même forme que l'écart ROIC − WACC (back #150) : deux grandeurs servies
    côte à côte, chacune nommée avec la base qui la produit, et l'écart en
    POINTS de volatilité annualisée — jamais un ratio, jamais un qualificatif.

    **`comparable` est toujours faux sur l'horizon, et c'est mesuré, pas
    prudentiel** : le GARCH servi par `/volatility` est une prévision à H+1,
    annualisée ; l'IV servie ici porte sur la durée restante jusqu'à
    l'échéance. Les deux s'expriment en pourcentage annualisé et ne portent
    pas sur la même fenêtre. Les soustraire reste informatif à condition que
    l'écart d'horizon soit lisible — il l'est, dans `mismatches`.
    """
    # --- LES DEUX UNITÉS, ET C'EST LE PIÈGE LE PLUS COÛTEUX DU BLOC --------
    #
    # La source sert l'IV en FRACTION (0,2345). `/volatility` sert son GARCH en
    # POURCENTAGE (`garch.volatility.annualized_pct`, 23,45). C'est trait pour
    # trait le défaut des frais d'ISDW (`0.006` contre `0.6`) et celui du
    # facteur 100 de `GBp` : deux fois le même nombre dans deux unités, donc
    # une soustraction qui rend un chiffre plausible et faux d'un facteur 100.
    # Les deux jambes sont donc servies en POURCENTAGE, l'unité est nommée sur
    # chacune, la fraction brute reste lisible à côté, et un test épingle
    # l'égalité des deux étiquettes d'unité.
    implied_fraction = (
        implied_point.get("implied_volatility") if implied_point else None
    )
    implied = None if implied_fraction is None else implied_fraction * 100.0
    garch = None
    garch_reason = volatility_unavailable_reason
    if volatility_payload is not None:
        block = volatility_payload.get("garch") or {}
        garch = ((block.get("volatility") or {}).get("annualized_pct"))
        if garch is None:
            garch_reason = block.get("degraded_reason") or "garch_null"
    mismatches = ["horizon_mismatch"]
    if implied is not None and implied_point and implied_point.get("stale"):
        mismatches.append("implied_leg_stale")
    difference = (
        (implied - garch)
        if (implied is not None and garch is not None)
        else None
    )
    return {
        "implied": {
            # L'étiquette de base, servie : c'est elle qui empêche de ranger
            # les deux chiffres sous un seul nom.
            "basis": "anticipation de prix (volatilité implicite des options)",
            "value": implied,
            "unit": UNIT_ANNUALIZED_PCT,
            "value_source_fraction": implied_fraction,
            "unit_note": (
                "La source sert cette grandeur en FRACTION (0,2345) ; "
                "/volatility sert la sienne en POURCENTAGE (23,45). Les deux "
                "jambes de ce bloc sont servies en POURCENTAGE et la fraction "
                "brute reste dans `value_source_fraction`. Additionner les "
                "deux unités donnerait un chiffre plausible et faux d'un "
                "facteur 100 — la classe de défaut du ratio de frais d'ISDW "
                "et du facteur 100 des cotations en pence."
            ),
            "expiration": expiration,
            "days_to_expiry": days_to_expiry,
            "horizon": "jusqu'à l'échéance",
            # La RÈGLE de sélection de cette jambe, servie : c'est l'échéance
            # la plus PROCHE, et rien d'autre. Choisir « la plus liquide » ou
            # « celle à 30 jours » serait un arbitrage financier que ce module
            # ne prend pas, et l'échéance la plus proche porte parfois deux
            # jours de vie résiduelle — `days_to_expiry` le dit.
            "leg_selection": "échéance la plus proche, sans autre critère",
            "as_of": implied_point.get("as_of") if implied_point else None,
            "age_days": implied_point.get("age_days") if implied_point else None,
            "stale": implied_point.get("stale") if implied_point else None,
            "source": "yfinance option_chain",
        },
        "realized_model": {
            "basis": "historique observé (GARCH(1,1) sur clôtures)",
            "value": garch,
            "unit": UNIT_ANNUALIZED_PCT,
            "horizon": "H+1",
            "unavailable_reason": garch_reason if garch is None else None,
            "as_of": (volatility_payload or {}).get("as_of"),
            "source": "/api/v1/ticker/{symbol}/volatility",
        },
        "difference_points": difference,
        "difference_unit": "points de volatilité annualisée",
        # Aucun verdict, et le dire dans le payload plutôt que de compter sur
        # la retenue du lecteur.
        "interpretation": None,
        "interpretation_note": (
            "Aucune lecture n'est servie avec cet écart. Il est la "
            "soustraction de deux grandeurs dont les bases sont nommées "
            "ci-dessus, et rien d'autre."
        ),
        "comparable": False,
        "mismatches": mismatches,
        "mismatch_note": (
            "Les deux jambes s'expriment en pourcentage annualisé mais ne "
            "portent pas sur la même fenêtre : la jambe implicite court "
            "jusqu'à l'échéance, la jambe modèle prévoit la séance suivante. "
            "L'écart est servi pour être lu avec cette différence, pas malgré "
            "elle."
        ),
    }


def build_payload(
    *,
    requested_symbol: str,
    resolved_symbol: str,
    classification: str,
    underlying: Mapping[str, Any],
    expirations_available: Sequence[str],
    chains: Mapping[str, tuple[Sequence[Mapping[str, Any]], Sequence[Mapping[str, Any]]]],
    skew_expiration: str | None,
    volatility_payload: Mapping[str, Any] | None,
    volatility_unavailable_reason: str | None,
    now: datetime,
) -> dict[str, Any]:
    """Le payload complet. Fonction PURE : aucun appel réseau, aucune horloge
    implicite — `now` est passé, donc le payload est reproductible sur fixture.
    """
    today = now.astimezone(timezone.utc).date()
    spot = _as_float(underlying.get("regularMarketPrice"))
    measured = [e for e in expirations_available if e in chains]

    term: list[dict[str, Any]] = []
    for expiration in measured:
        calls, puts = chains[expiration]
        term.append(
            term_structure_point(expiration, calls, puts, spot, now, today)
        )

    skew = None
    if skew_expiration and skew_expiration in chains:
        calls, puts = chains[skew_expiration]
        skew = skew_block(skew_expiration, calls, puts, spot, now)

    nearest = term[0] if term else None
    implied_point = (
        (nearest.get("call_at_the_money") or nearest.get("put_at_the_money"))
        if nearest
        else None
    )

    all_rows: list[Mapping[str, Any]] = []
    for expiration in measured:
        calls, puts = chains[expiration]
        all_rows.extend(calls)
        all_rows.extend(puts)
    coverage = _chain_coverage(all_rows, now)
    stale_points = [p for p in term if p["stale"]]

    return {
        "symbol": requested_symbol.upper(),
        "resolved_symbol": resolved_symbol.upper(),
        "classification": classification,
        "unavailable_reason": (
            NO_LISTED_REASON if classification == CLASS_NO_LISTED else None
        ),
        "shape_version": SHAPE_VERSION,
        "computed_at": now.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "underlying": {
            # Le cours vient du bloc `underlying` de la MÊME lecture que la
            # chaîne — jamais d'un `.info` séparé. C'est la parade du dépôt
            # contre le faux vert ordre-dépendant : la sonde et la donnée sont
            # la même lecture, donc aucun désaccord n'est possible entre le
            # cours et les strikes auxquels on le compare.
            "price": spot,
            "price_source": "bloc `underlying` de la réponse de chaîne",
            "currency": underlying.get("currency"),
            "exchange": underlying.get("exchange"),
            "quote_type": underlying.get("quoteType"),
            "exchange_timezone": underlying.get("exchangeTimezoneName"),
        },
        "expirations": {
            "available": list(expirations_available),
            "available_count": len(expirations_available),
            "measured": measured,
            "measured_count": len(measured),
            "max_measured": MAX_EXPIRATIONS_MEASURED,
            # Les écarts entre échéances consécutives : un calendrier d'options
            # n'est PAS régulier, et le dire est la moitié de l'information.
            "gaps_days": [
                (date.fromisoformat(b) - date.fromisoformat(a)).days
                for a, b in zip(expirations_available, expirations_available[1:])
            ],
        },
        "term_structure": {
            "points": term,
            "points_served": len(term),
            "points_stale": len(stale_points),
            # Le drapeau qui empêche de lire la courbe comme une mesure
            # homogène, sur le modèle de `pair_consistent` et de
            # `gap_sum_closes` : dès qu'un point servi est périmé, les points
            # ne sont pas datés du même marché.
            "points_all_fresh": (len(stale_points) == 0) if term else None,
        },
        "skew": skew,
        "comparison": comparison_block(
            implied_point,
            nearest.get("expiration") if nearest else None,
            nearest.get("days_to_expiry") if nearest else None,
            volatility_payload,
            volatility_unavailable_reason,
        ),
        "coverage": coverage,
        "params": {
            "stale_after_days": STALE_AFTER_DAYS,
            "sentinel_ceiling": IV_SENTINEL_CEILING,
            "sentinel_measured": IV_SENTINEL_MEASURED,
            "moneyness_band": [MONEYNESS_BAND_LOW, MONEYNESS_BAND_HIGH],
            "max_expirations_measured": MAX_EXPIRATIONS_MEASURED,
            "implied_volatility_annualization": "celle de la source, non recalculée",
        },
        "notes": {
            "implied_volatility_is_a_price": IMPLIED_VOLATILITY_NOTE,
            "age": AGE_NOTE,
            "sentinel": SENTINEL_NOTE,
        },
        "refused": dict(REFUSED_FIELDS),
    }


def empty_payload(
    *,
    requested_symbol: str,
    resolved_symbol: str,
    underlying: Mapping[str, Any],
    volatility_payload: Mapping[str, Any] | None,
    volatility_unavailable_reason: str | None,
    now: datetime,
) -> dict[str, Any]:
    """Le payload d'une cotation CONNUE sans options listées.

    **200 et pas 404**, même arbitrage que `no_proxy_filed` et que le statut
    halal jamais vérifié : la cotation existe, et ne pas porter d'options
    listées est un FAIT, pas une panne ni une ressource absente. Un 404 se
    confondrait avec « symbole inconnu », qui est l'autre sortie de cette
    famille et qui, elle, est un vrai 404.

    Le texte servi ne dit JAMAIS que le titre n'a pas de volatilité implicite :
    il dit que la source ne liste aucune option sur CETTE cotation, et nomme
    le contre-exemple mesuré.
    """
    payload = build_payload(
        requested_symbol=requested_symbol,
        resolved_symbol=resolved_symbol,
        classification=CLASS_NO_LISTED,
        underlying=underlying,
        expirations_available=(),
        chains={},
        skew_expiration=None,
        volatility_payload=volatility_payload,
        volatility_unavailable_reason=volatility_unavailable_reason,
        now=now,
    )
    payload["notes"]["no_listed_options"] = (
        "La source ne liste AUCUNE option sur cette cotation. Ce n'est pas "
        "une absence de volatilité implicite pour l'émetteur : la cotation de "
        "New York de SAP sert 15 échéances et 658 lignes quand SAP.DE n'en "
        "sert aucune (mesuré le 2026-10-10). Six cotations hors US du panel "
        "sont dans ce cas — RIO.L, AIXA.DE, PETR4.SA, 6758.T, ISDW.L, "
        "VUSA.L — et la source rend pour elles le MÊME vide que pour un "
        "symbole qui n'existe pas. Les deux sont distingués par le bloc de "
        "cotation de la même lecture, jamais par le tuple d'échéances."
    )
    return payload
