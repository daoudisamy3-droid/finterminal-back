"""Ratios financiers calculés depuis les séries annuelles XBRL.

Logique pure : aucun réseau, aucune base. Reçoit la sortie de
`xbrl_facts.extract_fundamentals` et rend une ligne de `financial_metrics`.

L'algorithme d'extraction n'est PAS redéfini ici — il vit dans `xbrl_facts` et
sert les deux chemins, `/fundamentals/long` et l'ingestion bulk. Un correctif
de chaînage ou de déduplication profite mécaniquement aux deux.
"""

from __future__ import annotations

from decimal import Decimal, DivisionByZero, InvalidOperation
from typing import Any

# Exercices des CAGR. 3 ans capte un cycle, 5 ans lisse les creux ; au-delà,
# la couverture s'effondre (50,7 % à 5 ans, mesuré).
CAGR_SPANS: tuple[int, ...] = (3, 5)

# Concepts dont la valeur brute du dernier exercice est stockée à côté des
# ratios. Coût marginal nul sur la ligne, et un ratio affiché devient
# justifiable sans second appel.
#
# Ces colonnes sont des MONTANTS sans colonne de devise, et le schéma d'une
# table peuplée ne bouge pas sans migration manuelle. Elles ne sont donc
# remplies que pour un émetteur qui publie en `RAW_INPUTS_CURRENCY` : depuis
# que `xbrl_facts` sert la devise de présentation (EUR chez SAP, JPY chez
# Toyota), écrire le montant tel quel ferait lire des yens comme des dollars.
# Les RATIOS, eux, sont sans unité et restent calculés.
RAW_INPUTS: tuple[str, ...] = (
    "revenues",
    "net_income",
    "stockholders_equity",
    "assets",
)
RAW_INPUTS_CURRENCY = "USD"

METRIC_COLUMNS: tuple[str, ...] = (
    "roe",
    "roa",
    "net_margin",
    "operating_margin",
    "lt_debt_to_equity",
    "current_ratio",
    "revenue_cagr_3y",
    "revenue_cagr_5y",
    "net_income_cagr_3y",
)


def _dec(value: Any) -> Decimal | None:
    """Nombre → Decimal exact, None si illisible ou non fini.

    Le passage par `str` est obligatoire : `Decimal(float)` traîne la poussière
    binaire du flottant, `Decimal(str(float))` rend la valeur décimale imprimée.
    """
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return number if number.is_finite() else None


def series_by_year(concepts: dict[str, Any], key: str) -> dict[int, Decimal]:
    """`{année: Decimal}` d'un concept, points nuls écartés."""
    out: dict[int, Decimal] = {}
    block = (concepts or {}).get(key) or {}
    for point in block.get("series") or []:
        value = _dec(point.get("value"))
        year = point.get("year")
        if value is not None and isinstance(year, int):
            out[year] = value
    return out


def _ratio(
    numerator: Decimal | None,
    denominator: Decimal | None,
    *,
    scale: int = 1,
    positive_denominator: bool = True,
) -> float | None:
    """Quotient, ou None si le dénominateur ne permet pas un résultat sensé.

    `positive_denominator` n'est PAS une précaution contre la division par
    zéro : c'est une règle métier. Un dénominateur négatif produit un quotient
    de signe inversé — mathématiquement défini, économiquement faux (cf.
    `compute_metrics` pour le cas des capitaux propres négatifs).
    """
    if numerator is None or denominator is None:
        return None
    if positive_denominator:
        if denominator <= 0:
            return None
    elif denominator == 0:
        return None
    try:
        return float(numerator / denominator * scale)
    except (DivisionByZero, InvalidOperation):
        return None


def cagr(series: dict[int, Decimal], span: int, end_year: int) -> float | None:
    """Taux de croissance annuel composé sur `span` exercices.

    **Les DEUX bornes doivent être strictement positives, pas seulement la
    base.** Un émetteur passé du bénéfice à la perte donne `end < 0`, et
    `(-x) ** (1/3)` rend en Python un nombre **complexe** — pas une exception,
    une valeur silencieusement fausse qui traverserait jusqu'en base. Le test
    `test_cagr_never_returns_a_complex_number` verrouille ce cas.

    Un CAGR sur une borne négative n'a de toute façon aucun sens : « croissance
    annuelle moyenne » suppose une grandeur qui reste du même côté de zéro.
    C'est ce qui explique l'écart de couverture mesuré entre le CAGR de chiffre
    d'affaires (61,9 %) et celui de résultat net (34,1 %).
    """
    start_year = end_year - span
    start = series.get(start_year)
    end = series.get(end_year)
    if start is None or end is None:
        return None
    if start <= 0 or end <= 0:
        return None
    try:
        growth = float(end) / float(start)
    except (ZeroDivisionError, OverflowError):
        return None
    if growth <= 0:
        return None
    return (growth ** (1 / span) - 1) * 100


def reference_year(concepts: dict[str, Any]) -> int | None:
    """Exercice de référence : le plus récent portant un résultat net.

    Ancré sur `net_income` et non sur le maximum toutes séries confondues :
    un émetteur peut publier un bilan plus récent que son compte de résultat,
    et mélanger les deux daterait la ligne d'un exercice dont les ratios ne
    proviennent pas.
    """
    net_income = series_by_year(concepts, "net_income")
    return max(net_income) if net_income else None


def period_end_of(concepts: dict[str, Any], year: int) -> str | None:
    """Date de clôture réelle de l'exercice de référence.

    Indispensable à l'affichage : 85,4 % des émetteurs clôturent en décembre,
    mais les autres s'étalent sur dix mois. Deux lignes du screener peuvent
    porter des périodes distantes de 11 mois — l'année seule le masquerait.
    """
    for key in ("net_income", "revenues", "assets"):
        for point in ((concepts or {}).get(key) or {}).get("series") or []:
            if point.get("year") == year and point.get("end"):
                return str(point["end"])
    return None


def compute_metrics(fundamentals: dict[str, Any]) -> dict[str, Any]:
    """Ligne de métriques d'un émetteur, depuis ses séries annuelles.

    **Toujours une ligne**, même quand tout est à `null`. Un émetteur déposant
    en `ffd` ou `cef` n'a aucun concept extrait : sa taxonomie est exposée, ses
    ratios sont nuls, et il est compté. Jamais exclu en silence. Un émetteur
    `ifrs-full` a désormais ses ratios (v4 de `xbrl_facts`) ; ses entrées
    brutes restent nulles s'il ne publie pas en dollars (cf. `RAW_INPUTS`).

    Deux gardes de signe, non négociables :

    1. **Capitaux propres ≤ 0 → `roe` ET `lt_debt_to_equity` à `null`.**
       Mesuré : 12,8 % des émetteurs us-gaap du panel. Un ROE sur des capitaux
       propres négatifs rend un pourcentage de signe inversé — une société qui
       perd de l'argent avec des fonds propres négatifs afficherait un ROE
       *positif*. Le null est la seule sortie honnête.
    2. **CAGR : les deux bornes strictement positives** (cf. `cagr`).
    """
    concepts = (fundamentals or {}).get("concepts") or {}
    taxonomy = (fundamentals or {}).get("taxonomy")
    year = reference_year(concepts)

    row: dict[str, Any] = {
        "taxonomy": taxonomy,
        "fiscal_year": year,
        "fiscal_period_end": period_end_of(concepts, year) if year else None,
    }
    for column in METRIC_COLUMNS:
        row[column] = None
    for name in RAW_INPUTS:
        row[name] = None

    if year is None:
        return row

    revenues = series_by_year(concepts, "revenues")
    net_income = series_by_year(concepts, "net_income")
    assets = series_by_year(concepts, "assets")
    equity = series_by_year(concepts, "stockholders_equity")
    operating = series_by_year(concepts, "operating_income")
    long_term_debt = series_by_year(concepts, "long_term_debt")
    assets_current = series_by_year(concepts, "assets_current")
    liabilities_current = series_by_year(concepts, "liabilities_current")

    ni = net_income.get(year)
    eq = equity.get(year)
    rev = revenues.get(year)

    row["roe"] = _ratio(ni, eq, scale=100)
    row["roa"] = _ratio(ni, assets.get(year), scale=100)
    row["net_margin"] = _ratio(ni, rev, scale=100)
    row["operating_margin"] = _ratio(operating.get(year), rev, scale=100)
    row["lt_debt_to_equity"] = _ratio(long_term_debt.get(year), eq)
    row["current_ratio"] = _ratio(
        assets_current.get(year), liabilities_current.get(year)
    )

    for span in CAGR_SPANS:
        row[f"revenue_cagr_{span}y"] = cagr(revenues, span, year)
    row["net_income_cagr_3y"] = cagr(net_income, 3, year)

    if (fundamentals or {}).get("currency", RAW_INPUTS_CURRENCY) != RAW_INPUTS_CURRENCY:
        return row

    for name, series in (
        ("revenues", revenues),
        ("net_income", net_income),
        ("stockholders_equity", equity),
        ("assets", assets),
    ):
        value = series.get(year)
        row[name] = float(value) if value is not None else None

    return row


def has_any_metric(row: dict[str, Any]) -> bool:
    """Vrai si au moins un ratio a pu être calculé. Sert les compteurs."""
    return any(row.get(column) is not None for column in METRIC_COLUMNS)
