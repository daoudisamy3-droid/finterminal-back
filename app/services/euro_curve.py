"""Courbe des taux zone euro (BCE `YC`) et Bund 10 ans — logique pure.

`CLAUDE.md` n'est pas versionné : la décision vit dans
`docs/euro-yield-curve.md`, les mesures dans `docs/phase0/euro-yield-curve.md`.

**La courbe euro est un MODÈLE, pas des points cotés.** La dimension
`PROVIDER_FM_ID` du flux `YC` ne prend qu'une valeur, et elle est signée :
`SV_C_YM`, « Svensson model - continuous compounding - yield error
minimisation ». La BCE publie même les six paramètres du modèle (`BETA0` à
`BETA3`, `TAU1`, `TAU2`) comme séries de plein droit.

`/macro/us/curve` écarte explicitement Svensson et GSW — « des points cotés,
rien d'autre ». Ce module ne contredit pas cette règle, il relève d'une autre
famille : **aucune courbe euro cotée n'existe**, un composite multi-émetteurs
étant un ajustement par construction. D'où la seule obligation qui en découle :
le modèle est **NOMMÉ dans le payload** (`method`), au même titre que
`fx.approximation` du bloc risque. Une courbe ajustée servie sans le dire se
lit comme une courbe cotée.

Trois choix mesurés que ce module matérialise :

- **les DEUX variantes de notation sont servies**, aucune par défaut : l'écart
  toutes notations − AAA vaut 15,90 pb à 3 mois et **71,93 pb à 10 ans**,
  81,88 pb à 20 ans. Servir « la courbe zone euro » sans dire laquelle, c'est
  se tromper de 72 pb au point le plus lu ;
- **la famille `SR_`** (taux zéro-coupon au comptant), pas `PY_` ni `IF_`.
  `PY_` serait le comparable des `DGS*` américains, qui sont des rendements au
  pair : le coût du choix est borné, mesuré à **2,81 pb à 10 ans et 6,51 pb au
  maximum**, et `SR_` est ce que la BCE titre et ce sur quoi ses écarts
  officiels `SRS_*` sont bâtis. `IF_` est à **47 pb** du comptant au 10 ans
  sous le même nom de maturité : jamais mélangé ;
- **`G_N_W` est écarté** (AAA-AA) : 404 sur 9 maturités sur 11, et son propre
  calendrier — dernière séance et fenêtre différentes des deux autres.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.services.macro_enrichment import find_value_at_or_before, shift_months
from app.services import unit_labels

# Maturité → type de série SDMX → années. Ordre croissant.
#
# **Aucune maturité sous 3 mois n'existe** : `SR_3M` est la plus courte des 358
# séries de taux au comptant du flux. `/macro/us/curve` sert un 1 mois ; on
# n'en fabrique pas un ici par interpolation.
CURVE_TENORS: tuple[tuple[str, str, float], ...] = (
    ("3M", "SR_3M", 0.25),
    ("6M", "SR_6M", 0.5),
    ("1Y", "SR_1Y", 1.0),
    ("2Y", "SR_2Y", 2.0),
    ("3Y", "SR_3Y", 3.0),
    ("5Y", "SR_5Y", 5.0),
    ("7Y", "SR_7Y", 7.0),
    ("10Y", "SR_10Y", 10.0),
    ("15Y", "SR_15Y", 15.0),
    ("20Y", "SR_20Y", 20.0),
    ("30Y", "SR_30Y", 30.0),
)

# Variantes de notation SERVIES. Les libellés nomment le périmètre de notation
# parce qu'un nom servi est une affirmation (règle #172).
RATING_VARIANTS: dict[str, dict[str, str]] = {
    "aaa": {
        "instrument": "G_N_A",
        "label": (
            "Courbe des taux zone euro — émetteurs souverains de notation AAA"
        ),
        "source_label": (
            "Government bond, nominal, all issuers whose rating is triple A"
        ),
    },
    "all_ratings": {
        "instrument": "G_N_C",
        "label": (
            "Courbe des taux zone euro — émetteurs souverains, toutes notations"
        ),
        "source_label": (
            "Government bond, nominal, all issuers all ratings included"
        ),
    },
}

# Écartée, et la raison est mesurée plutôt que déclarée : `G_N_W` (AAA à AA)
# ne porte que `SR_3M` et `SR_6M` — 404 sur les neuf autres maturités — et vit
# sur son propre calendrier (dernière séance 2026-10-23 contre 2026-10-22,
# 16 jours ouvrés manquants sur deux ans contre 13). Deux points ne font pas
# une courbe, et une troisième date dans un payload dont tout l'objet est d'en
# porter une seule serait exactement le mélange que ce module interdit.
EXCLUDED_RATING_VARIANT: dict[str, str] = {
    "instrument": "G_N_W",
    "reason": "only_two_tenors_and_its_own_calendar",
}

# Préfixe de clé SDMX, mesuré : les quatre premières dimensions sont figées à
# une seule valeur (`B` quotidien jour ouvré, `U2` zone euro à composition
# changeante, `EUR`, `4F` BCE), et `SV_C_YM` est l'unique valeur de
# `PROVIDER_FM_ID`.
_FLOW = "YC"
_KEY_PREFIX = "B.U2.EUR.4F"
_PROVIDER_MODEL = "SV_C_YM"

# Version de forme des séries de courbe mises en cache. Famille NEUVE, donc
# constante propre dès l'écriture, comme la doctrine du cache l'exige — et
# `_SERIES_CACHE_VERSION` n'est PAS touché : aucune des sept séries existantes
# ne change de contenu, et on ne bumpe pas un cache dont le contenu ne change
# pas, même quand le code autour change.
CURVE_CACHE_VERSION = "v1"

CURVE_REFERENCE_TENOR = "10Y"
CURVE_COMPARISONS: tuple[tuple[str, int], ...] = (("1m_ago", 1), ("1y_ago", 12))
CURVE_SPREADS: tuple[tuple[str, str, str], ...] = (
    ("10Y_2Y", "10Y", "2Y"),
    ("10Y_3M", "10Y", "3M"),
)

# Six décimales, parce que c'est la précision que la source DÉCLARE
# (`DECIMALS` = « Six ») et parce que c'est à cette précision que le recoupement
# avec les écarts officiels `SRS_*` tient 38 fois sur 38. `/macro/us/curve`
# arrondit à 4 : ses séries FRED n'en portent pas plus.
_SPREAD_DECIMALS = 6

# Ce que le payload dit de lui-même. Servi, pas seulement commenté : un lecteur
# de l'API n'a pas à ouvrir le dépôt pour savoir sur quoi il lit.
CURVE_METHOD: dict[str, Any] = {
    "model": "Svensson (ajustement par minimisation de l'erreur de rendement)",
    "provider_model": _PROVIDER_MODEL,
    "rate_type": "zero_coupon_spot",
    "compounding": "continuous",
    "decimals": 6,
    "quoted_points": False,
    "not_directly_comparable_to": (
        "les rendements au pair cotés servis par /macro/us/curve (séries FRED "
        "DGS*) : la BCE publie aussi une famille de rendements au pair (PY_), "
        "mesurée à 2,81 pb du comptant à 10 ans et 6,51 pb au maximum (20 ans)"
    ),
}

# Le Bund vient d'un AUTRE fournisseur et d'un autre hôte : son modèle et sa
# précision lui sont propres, et les deux ne sont pas également précis.
BUND_METHOD: dict[str, Any] = {
    "model": "Svensson (Zinsstrukturkurve, Svensson-Methode)",
    "rate_type": "zero_coupon_spot",
    "decimals": 2,
    "quoted_points": False,
}
BUND_SOURCE = "bundesbank"

AS_OF_RULE = (
    "dernière séance où la maturité de référence (10 ans) est publiée dans "
    "LES DEUX variantes de notation, à la date demandée ou avant"
)


def series_key(variant: str, data_type: str) -> str:
    """Clé SDMX complète d'une série de courbe, au format de `EcbClient`.

    Le flux est en tête et sera séparé sur le premier point, comme les sept
    séries déjà servies.
    """
    instrument = RATING_VARIANTS[variant]["instrument"]
    return f"{_FLOW}.{_KEY_PREFIX}.{instrument}.{_PROVIDER_MODEL}.{data_type}"


def curve_series_keys() -> dict[tuple[str, str], str]:
    """Les 22 séries à charger : `(variante, maturité)` → clé SDMX."""
    return {
        (variant, label): series_key(variant, data_type)
        for variant in RATING_VARIANTS
        for label, data_type, _ in CURVE_TENORS
    }


def _common_reference_dates(
    histories: dict[str, dict[str, list[tuple[date, float]]]],
) -> list[tuple[date, float]]:
    """Dates où le 10 ans est publié dans TOUTES les variantes servies.

    Mesuré : 0 date propre à une variante sur 520 observations, les deux étant
    rigoureusement synchrones. La règle existe pour le jour où elles
    divergeront — prendre la date de l'une servirait l'autre vide sans le dire,
    et choisir laquelle serait une préférence silencieuse.
    """
    per_variant: list[set[date]] = []
    for variant in RATING_VARIANTS:
        series = histories.get(variant, {}).get(CURVE_REFERENCE_TENOR) or []
        per_variant.append({d for d, _ in series})
    if not per_variant or not all(per_variant):
        return []
    common = set.intersection(*per_variant)
    return [(d, 0.0) for d in sorted(common)]


def _curve_at(
    by_tenor: dict[str, dict[date, float]], on: date
) -> tuple[list[dict[str, Any]], list[str]]:
    points: list[dict[str, Any]] = []
    missing: list[str] = []
    for label, _, years in CURVE_TENORS:
        value = by_tenor.get(label, {}).get(on)
        if value is None:
            missing.append(label)
        points.append({"tenor": label, "years": years, "value": value})
    return points, missing


def _spreads(points: list[dict[str, Any]]) -> dict[str, float | None]:
    """Écarts RECALCULÉS sur la courbe servie.

    Recoupé 38 fois sur 38 contre les séries `SRS_10Y_3M` et `SRS_10Y_2Y`
    publiées par la BCE, 0 désaccord au-delà de 0,01 pb. Et `SRS_*` **n'existe
    pas** en `G_N_C` : les lire plutôt que les recalculer rendrait l'écart
    disponible sur une variante et absent sur l'autre, pour une raison de
    catalogue. Le recalcul est donc le seul choix uniforme, en plus d'être le
    seul qui garantisse que l'écart affiché est la différence des deux taux
    affichés.
    """
    by_tenor = {p["tenor"]: p["value"] for p in points}
    out: dict[str, float | None] = {}
    for label, long_t, short_t in CURVE_SPREADS:
        lv, sv = by_tenor.get(long_t), by_tenor.get(short_t)
        out[label] = (
            round(lv - sv, _SPREAD_DECIMALS)
            if lv is not None and sv is not None
            else None
        )
    return out


def _bund_block(
    bund: list[tuple[date, float]] | None, as_of: date
) -> dict[str, Any]:
    """Le Bund 10 ans, lu à l'`as_of` de la COURBE.

    Mesuré : le Bund porte le 2026-10-23 quand la courbe s'arrête au 22.
    Prendre « la dernière valeur » de chaque série mettrait un Bund du vendredi
    à côté d'une courbe du jeudi. Sa propre dernière date est servie à côté —
    comme `fx_as_of` face à `as_of` dans le bloc risque, pour que l'écart soit
    lisible au lieu d'être déduit.

    Le Bund n'est JAMAIS un point de la courbe : c'est un émetteur, la courbe
    est un agrégat.
    """
    block: dict[str, Any] = {
        "tenor": "10Y",
        "issuer": "DE",
        "label": "Rendement du Bund allemand 10 ans",
        "source": BUND_SOURCE,
        "method": dict(BUND_METHOD),
        "value": None,
        "date": None,
        "source_last_date": None,
        "unavailable_reason": None,
    }
    if not bund:
        block["unavailable_reason"] = "series_unavailable"
        return block
    ordered = sorted(bund)
    block["source_last_date"] = ordered[-1][0].isoformat()
    value = dict(ordered).get(as_of)
    if value is None:
        block["unavailable_reason"] = "no_observation_at_as_of"
        return block
    block["value"] = value
    block["date"] = as_of.isoformat()
    return block


def build_euro_curve(
    histories: dict[str, dict[str, list[tuple[date, float]]]],
    bund: list[tuple[date, float]] | None = None,
    requested: date | None = None,
) -> dict[str, Any] | None:
    """Courbe zone euro à UNE séance, dans les deux variantes de notation.

    `histories` : `{variante: {maturité: [(date, valeur)]}}`.

    Les dates sont ALIGNÉES : une seule `as_of` pour tout le payload, lue sur
    la maturité de référence (10 ans) et commune aux deux variantes. Une
    maturité sans valeur ce jour-là sort à `null` et est nommée dans
    `missing_tenors` — jamais complétée par la valeur d'un autre jour.

    L'alignement mesuré est PARFAIT (40 séances × 11 maturités, 0 trou, dans
    les deux variantes), et c'est précisément pourquoi `missing_tenors` est
    servi même vide : une courbe muette sur ses trous est indiscernable d'une
    courbe sans trou.
    """
    reference = _common_reference_dates(histories)
    if not reference:
        return None
    target = requested or reference[-1][0]
    found = find_value_at_or_before(reference, target)
    if found is None:
        return None
    as_of = found[0]

    targets: list[tuple[str, date | None, date | None]] = [
        ("as_of", as_of, as_of)
    ]
    for name, months in CURVE_COMPARISONS:
        wanted = shift_months(as_of, months)
        resolved = find_value_at_or_before(reference, wanted)
        targets.append((name, wanted, resolved[0] if resolved else None))

    variants: dict[str, Any] = {}
    for variant, meta in RATING_VARIANTS.items():
        by_tenor = {
            label: dict(histories.get(variant, {}).get(label) or [])
            for label, _, _ in CURVE_TENORS
        }
        curves: dict[str, Any] = {}
        for name, wanted, on in targets:
            if on is None:
                curves[name] = {
                    "date": None,
                    "target_date": wanted.isoformat() if wanted else None,
                    "points": [],
                    "missing_tenors": [t for t, _, _ in CURVE_TENORS],
                    "unavailable_reason": "no_observation_before_target",
                }
                continue
            points, missing = _curve_at(by_tenor, on)
            curves[name] = {
                "date": on.isoformat(),
                "target_date": wanted.isoformat() if wanted else None,
                "points": points,
                "missing_tenors": missing,
            }
        variants[variant] = {
            "instrument": meta["instrument"],
            "label": meta["label"],
            "source_label": meta["source_label"],
            "curves": curves,
            "spreads": _spreads(curves["as_of"]["points"]),
        }

    return {
        "as_of": as_of.isoformat(),
        "requested_date": requested.isoformat() if requested else None,
        # D268 : même défaut que la courbe US, même correctif. `spreads` est
        # RECALCULÉ sur la courbe servie (recoupé 38 fois sur 38 contre les
        # séries d'écart de la BCE), donc c'est une différence : des POINTS.
        "unit": "percent_per_annum",
        "curves_unit": "percent_per_annum",
        "spreads_unit": unit_labels.difference_unit("percent_per_annum"),
        "reference_tenor": CURVE_REFERENCE_TENOR,
        "as_of_rule": AS_OF_RULE,
        "method": dict(CURVE_METHOD),
        "tenors": [
            {"tenor": label, "years": years} for label, _, years in CURVE_TENORS
        ],
        "excluded_rating_variant": dict(EXCLUDED_RATING_VARIANT),
        "variants": variants,
        "bund_10y": _bund_block(bund, as_of),
    }
