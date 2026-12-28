"""Scores de qualité fondamentale, calculés depuis les séries XBRL annuelles.

Logique PURE : aucun réseau, aucune base. Reçoit la sortie de
`xbrl_facts.extract_fundamentals` (le payload de `/fundamentals/long`) et,
quand il existe, un bloc de marché préparé par `app/services/quality.py`.

Six familles, par exercice : DuPont 3 et 5 facteurs, ROIC, Piotroski F-score,
Altman Z (d'origine) et Z″, Beneish M-score, accruals de Sloan (bilan et flux)
— plus le bloc `solvency` (couverture des intérêts, dette / EBITDA, R3-1).
Formules, choix et références : `docs/quality-scores.md`. Mesures :
`docs/phase0/quality-scores.md`.

Ce sont des SCORES DE LA LITTÉRATURE, PAS DES VERDICTS
------------------------------------------------------
Les seuils (1,81 / 2,99 pour Altman, −1,78 pour Beneish…) sont servis comme
références publiées, avec la position du chiffre par rapport à eux, dans un
vocabulaire descriptif : `above_reference_threshold`, jamais
« manipulateur » ni « en faillite ». Aucun verdict maison n'est dérivé.

Doctrine commune, héritée de `financial_metrics`
------------------------------------------------
- **`null` n'est pas `0`.** Une entrée absente rend le score `null` avec la
  liste des entrées manquantes ; jamais un terme compté pour zéro. Le
  Piotroski sert son score AVEC le nombre de critères évalués.
- **Gardes de signe.** Un dénominateur négatif rend un quotient de signe
  inversé, mathématiquement défini et économiquement faux : `null` avec sa
  raison (`status: "undefined"`).
- **Bilan non classé** (banques, assureurs : ni actif ni passif courant, la
  distinction n'existe pas chez eux) : les scores qui en dépendent sortent en
  `not_applicable` avec `not_applicable_to_unclassified_balance_sheet`,
  jamais un chiffre. Seul le DuPont 3 facteurs leur reste servi.
- **Une devise**, celle de présentation, jamais convertie. Les ratios sont
  sans unité ; la capitalisation du Z d'origine n'est calculée que si la
  devise de cotation est la devise de présentation.
"""

from __future__ import annotations

from bisect import bisect_right
from datetime import date
from decimal import Decimal, DivisionByZero, InvalidOperation
from typing import Any, Callable

from app.services.financial_metrics import period_end_of, series_by_year

FORMULA_DOC = "docs/quality-scores.md"

COMPUTED = "computed"
PARTIAL = "partial"
MISSING_INPUTS = "missing_inputs"
UNDEFINED = "undefined"
NOT_APPLICABLE = "not_applicable"

UNCLASSIFIED = "not_applicable_to_unclassified_balance_sheet"

# ---------------------------------------------------------------------------
# Constantes publiées — ne pas « ajuster »
# ---------------------------------------------------------------------------

# Taux d'impôt effectif du ROIC, BORNÉ. Un taux négatif (produit d'impôt)
# ferait du NOPAT un résultat subventionné par le fisc ; un taux au-delà de
# 50 % vient presque toujours d'un résultat avant impôt proche de zéro ou de
# charges non déductibles ponctuelles. Distribution mesurée sur le bulk :
# `docs/phase0/quality-scores.md` §3. Les deux bornes, le taux brut et le taux
# appliqué sont servis : l'écrêtage se voit.
TAX_RATE_FLOOR = Decimal("0")
TAX_RATE_CAP = Decimal("0.5")

# Altman (1968), sociétés industrielles cotées.
ALTMAN_Z_COEFFICIENTS = {
    "x1": Decimal("1.2"), "x2": Decimal("1.4"), "x3": Decimal("3.3"),
    "x4": Decimal("0.6"), "x5": Decimal("1.0"),
}
ALTMAN_Z_THRESHOLDS = (1.81, 2.99)
# Altman (1995, repris dans Altman & Hotchkiss 2006), non-industriels et
# marchés émergents : sans capitalisation ni rotation de l'actif.
ALTMAN_Z2_COEFFICIENTS = {
    "x1": Decimal("6.56"), "x2": Decimal("3.26"), "x3": Decimal("6.72"),
    "x4": Decimal("1.05"),
}
ALTMAN_Z2_THRESHOLDS = (1.10, 2.60)
# Codes SIC de l'industrie manufacturière (divisions D, 2000-3999) : la
# population sur laquelle le Z d'origine a été estimé.
MANUFACTURING_SIC = (2000, 3999)

# Beneish (1999), modèle à 8 variables.
# R107 — trois modèles de détresse de plus, FORMULES ET COEFFICIENTS RECOPIÉS
# DEPUIS LES PUBLICATIONS, jamais le code de `FinanceToolkit` (mesuré 15/20,
# écarté comme dépendance : il exige `yfinance>=1.6` contre notre `yfinance<0.3`).
#
# **Cinq des huit modèles du lot ne sont PAS ici, et chacun pour une raison
# mesurée** : CHS (2008) et Shumway (2001) demandent une capitalisation, une
# volatilité et un rendement en excès d'un indice — des entrées de MARCHÉ, et un
# modèle de marché posé dans un module de scores comptables hériterait d'une
# couverture et d'une date qui ne sont pas les siennes ; Taffler (1983) divise
# par des charges d'exploitation JOURNALIÈRES, que le XBRL ne publie pas ;
# Ohlson (1980) déflate l'actif par un indice de prix du PNB, série macro dont
# le choix déplacerait le score ; **Fulmer (1984) est SUSPENDU** (voir plus bas).
# Aucun n'est approché par un substitut : un nombre qui porte le nom d'un modèle
# publié sans en être un serait pire que son absence.
ZMIJEWSKI_INTERCEPT = Decimal("-4.336")
ZMIJEWSKI_COEFFICIENTS = {
    "roa": Decimal("-4.513"),
    "leverage": Decimal("5.679"),
    "liquidity": Decimal("0.004"),
}
#: **LE SIGNE DE CE TERME EST DISPUTÉ, et ce n'est pas une incertitude de ma
#: part : les sources secondaires se contredisent.** Plusieurs reprises donnent
#: `− 0,004 × (actif courant / passif courant)` là où d'autres donnent `+`. Le
#: coefficient est petit et déclaré non significatif dans la publication
#: d'origine, mais le dépôt n'arbitre pas un désaccord de sources par
#: préférence. Les DEUX signes sont donc calculés, et quand ils placent le score
#: de part et d'autre du seuil, **la position sort à `null`** avec
#: `liquidity_sign_disputed` — le score, lui, reste servi.
ZMIJEWSKI_DISPUTED_TERM = "liquidity"
ZMIJEWSKI_THRESHOLD = 0.0

# Springate (1978). Seuil 0,862, et les quatre entrées sont celles de la reprise
# la plus répandue : fonds de roulement/actif, EBIT/actif, résultat avant
# impôt/passif courant, chiffre d'affaires/actif.
SPRINGATE_COEFFICIENTS = {
    "a": Decimal("1.03"),
    "b": Decimal("3.07"),
    "c": Decimal("0.66"),
    "d": Decimal("0.40"),
}
SPRINGATE_THRESHOLD = 0.862

# Grover (2001), reprise du Z d'Altman. **La constante +0,057 fait partie de la
# formule** : l'omettre déplace chaque score de 0,057, soit **1,9 fois la largeur
# de la zone grise** (−0,02 à 0,01), mesuré. J'avais d'abord écrit « près de trois
# fois » ici, avant de poser le quotient : 0,057 / 0,03 = 1,9.
GROVER_COEFFICIENTS = {
    "x1": Decimal("1.650"),
    "x3": Decimal("3.404"),
    "roa": Decimal("-0.016"),
}
GROVER_INTERCEPT = Decimal("0.057")
GROVER_THRESHOLDS = (-0.02, 0.01)

#: **FULMER (1984) EST SUSPENDU, ET C'EST UNE DÉCISION, PAS UN OUBLI.** Son
#: modèle à neuf facteurs porte neuf coefficients, et **aucune source consultée
#: ne les publie**. Les écrire de mémoire dans un terminal financier serait
#: exactement le défaut que ce dépôt traque — une conclusion posée avant la
#: mesure. S5 le nomme : « aucun modèle servi sans validation ». Les neuf termes
#: comptables, eux, SONT disponibles : c'est la publication qui manque, pas la
#: donnée, et le lot rouvrira le jour où elle sera lue.
FULMER_SUSPENDED_REASON = "coefficients_not_replicated"

BENEISH_INTERCEPT = Decimal("-4.84")
BENEISH_COEFFICIENTS = {
    "dsri": Decimal("0.920"), "gmi": Decimal("0.528"), "aqi": Decimal("0.404"),
    "sgi": Decimal("0.892"), "depi": Decimal("0.115"), "sgai": Decimal("-0.172"),
    "tata": Decimal("4.679"), "lvgi": Decimal("-0.327"),
}
BENEISH_THRESHOLD = -1.78

# Une clôture est acceptée jusqu'à 7 jours calendaires AVANT la fin
# d'exercice : un exercice qui s'achève un week-end ou un jour férié prend la
# dernière séance. Au-delà, pas de prix — et pas de Z d'origine.
PRICE_MAX_GAP_DAYS = 7

# Formulaires de rapport annuel d'un émetteur DOMESTIQUE. Un 20-F / 40-F cote
# en ADR (ou au Canada) : le ratio ADR / action ordinaire n'est pas dans les
# companyfacts, donc prix × actions n'a pas de sens.
DOMESTIC_ANNUAL_FORMS = frozenset({"10-K", "10-K/A", "10-KT", "10-KT/A"})

# Base de splits du nombre d'actions servi par les séries, déclarée par le BLOC
# DE MARCHÉ et non devinée ici. Deux valeurs, et l'écart entre elles est
# exactement le piège des splits rencontré trois fois dans le dépôt :
#
# - `filing_dated` (défaut, chemin XBRL) — le nombre d'actions est dans la base
#   de son DÉPÔT, la clôture est rétro-ajustée jusqu'à aujourd'hui, donc le
#   prix doit être remultiplié par les splits postérieurs au dépôt.
# - `current_split_base` (chemin yfinance) — tous les exercices sont DÉJÀ dans
#   la base du jour. Mesuré le 2026-09-18 : Yahoo sert `Ordinary Shares Number`
#   à **24 640 M** pour l'exercice NVDA clos le 2024-01-31, alors que le 10-K en
#   déclarait 2 464 M — la source a retraité le 10:1 de juin 2024. Comparer deux
#   exercices n'y demande donc aucun facteur de split.
#
# Un seul critère lit cette déclaration : « n'a pas émis d'actions » du
# Piotroski, qui compare deux exercices. Sans elle, une cotation locale comme
# `ASML.AS` se voyait refuser le critère au motif d'un `ratio ADR inconnu` —
# une justification FAUSSE, puisqu'`ASML.AS` n'est pas un certificat américain.
# La clé est ABSENTE du bloc de marché côté XBRL : le comportement d'origine est
# donc inchangé au bit près, et un test le verrouille.
FILING_DATED_SHARE_BASIS = "filing_dated"
CURRENT_SPLIT_SHARE_BASIS = "current_split_base"

REFERENCES = {
    "dupont": "Soliman (2008) ; décomposition classique ROE = marge × rotation × levier",
    "roic": "Koller, Goedhart & Wessels, Valuation (McKinsey), NOPAT / capital investi",
    "piotroski": "Piotroski (2000), Journal of Accounting Research 38",
    "altman_z": "Altman (1968), Journal of Finance 23(4)",
    "altman_z2": "Altman (1995) ; Altman & Hotchkiss (2006)",
    "beneish": "Beneish (1999), Financial Analysts Journal 55(5)",
    "zmijewski": "Zmijewski (1984), Journal of Accounting Research 22",
    "springate": "Springate (1978), Simon Fraser University",
    "grover": "Grover (2001), reprise du Z d'Altman (1968)",
    "sloan": "Sloan (1996), The Accounting Review 71(3)",
    "solvency": "CFA Institute, Financial Analysis Techniques (EBIT / intérêts) et "
                "Fundamentals of Credit Analysis (dette / EBITDA)",
}

# Les trois ratios de solidité, servis dans le bloc `solvency` de chaque exercice.
SOLVENCY_RATIOS = ("interest_coverage", "net_debt_to_ebitda", "gross_debt_to_ebitda")

# Entrées de chaque score, `t` = exercice servi. Servies une fois pour toutes
# dans `definitions` : les répéter par exercice triplait le payload.
DEFINITIONS: dict[str, dict[str, Any]] = {
    "dupont_3": {
        "formula": "ROE = (NI/Rev) × (Rev/TA) × (TA/E)",
        "inputs": ["net_income[t]", "revenues[t]", "assets[t]", "stockholders_equity[t]"],
    },
    "dupont_5": {
        "formula": "ROE = (NI/EBT) × (EBT/EBIT) × (EBIT/Rev) × (Rev/TA) × (TA/E)",
        "inputs": ["net_income[t]", "pretax_income[t]", "operating_income[t]",
                   "revenues[t]", "assets[t]", "stockholders_equity[t]"],
    },
    "roic": {
        "formula": "EBIT × (1 − taux effectif borné) / (E + dette LT + dette courante − trésorerie)",
        "inputs": ["operating_income[t]", "income_tax[t]", "pretax_income[t]",
                   "stockholders_equity[t]", "long_term_debt[t]",
                   "debt_current[t] | long_term_debt_current[t] | short_term_borrowings[t]",
                   "cash_and_equivalents[t]"],
    },
    "piotroski": {
        "formula": "somme de 9 critères binaires ; score servi avec le nombre de critères évalués",
        "inputs": ["net_income[t, t-1]", "operating_cash_flow[t]", "assets[t, t-1, t-2]",
                   "long_term_debt[t, t-1]", "assets_current[t, t-1]",
                   "liabilities_current[t, t-1]", "shares_outstanding_end[t, t-1]",
                   "gross_profit[t, t-1]", "revenues[t, t-1]"],
    },
    "altman_z": {
        "formula": "1,2·X1 + 1,4·X2 + 3,3·X3 + 0,6·X4 + 1,0·X5 ; X4 = capitalisation / passif total",
        "reference_thresholds": list(ALTMAN_Z_THRESHOLDS),
        "calibration_population": "industriels cotés (SIC 2000-3999)",
        "inputs": ["assets_current[t]", "liabilities_current[t]", "retained_earnings[t]",
                   "operating_income[t]", "liabilities[t]", "revenues[t]", "assets[t]",
                   "shares_outstanding_end[t]", "cours de clôture à la fin d'exercice"],
    },
    "altman_z2": {
        "formula": "6,56·X1 + 3,26·X2 + 6,72·X3 + 1,05·X4 ; X4 = fonds propres comptables / passif total",
        "reference_thresholds": list(ALTMAN_Z2_THRESHOLDS),
        "calibration_population": "non-industriels et émetteurs émergents",
        "inputs": ["assets_current[t]", "liabilities_current[t]", "retained_earnings[t]",
                   "operating_income[t]", "stockholders_equity[t]", "liabilities[t]",
                   "assets[t]"],
    },
    "zmijewski": {
        "formula": "−4,336 − 4,513·(NI/actif) + 5,679·(passif/actif) ± 0,004·(actif courant/passif courant)",
        "inputs": ["net_income[t]", "assets[t]", "liabilities[t]",
                   "assets_current[t]", "liabilities_current[t]"],
        "reference_thresholds": [ZMIJEWSKI_THRESHOLD],
        "calibration_population": "40 sociétés en défaut et 800 appariées, 1972-1978",
        "known_limits": ("le signe du terme de liquidité est disputé entre "
                         "reprises secondaires ; les deux sont calculés, et la "
                         "position sort à null quand ils ne s'accordent pas"),
    },
    "springate": {
        "formula": "1,03·(FdR/actif) + 3,07·(EBIT/actif) + 0,66·(avant impôt/passif courant) + 0,40·(CA/actif)",
        "inputs": ["assets_current[t]", "liabilities_current[t]", "operating_income[t]",
                   "pretax_income[t]", "revenues[t]", "assets[t]"],
        "reference_thresholds": [SPRINGATE_THRESHOLD],
        "calibration_population": "40 sociétés canadiennes, 1978",
    },
    "grover": {
        "formula": "1,650·(FdR/actif) + 3,404·(EBIT/actif) − 0,016·(NI/actif) + 0,057",
        "inputs": ["assets_current[t]", "liabilities_current[t]", "operating_income[t]",
                   "net_income[t]", "assets[t]"],
        "reference_thresholds": list(GROVER_THRESHOLDS),
        "calibration_population": "reprise du panel d'Altman (1968)",
    },
    "beneish": {
        "formula": "−4,84 + 0,920·DSRI + 0,528·GMI + 0,404·AQI + 0,892·SGI + 0,115·DEPI "
                   "− 0,172·SGAI + 4,679·TATA − 0,327·LVGI",
        "inputs": ["accounts_receivable[t, t-1]", "revenues[t, t-1]", "gross_profit[t, t-1]",
                   "assets_current[t, t-1]", "ppe_net[t, t-1]", "assets[t, t-1]",
                   "depreciation_amortization[t, t-1]", "sga[t, t-1]",
                   "liabilities_current[t, t-1]", "long_term_debt[t, t-1]",
                   "net_income[t]", "operating_cash_flow[t]"],
        "reference_thresholds": [BENEISH_THRESHOLD],
    },
    "sloan_cash_flow": {
        "formula": "(NI − CFO) / actif moyen",
        "inputs": ["net_income[t]", "operating_cash_flow[t]", "assets[t, t-1]"],
    },
    "sloan_balance_sheet": {
        "formula": "[(ΔCA − ΔCash) − (ΔCL − ΔSTD − ΔTP) − Dep] / actif moyen",
        "inputs": ["assets_current[t, t-1]", "cash_and_equivalents[t, t-1]",
                   "liabilities_current[t, t-1]",
                   "debt_current | long_term_debt_current | short_term_borrowings [t, t-1]",
                   "income_taxes_payable[t, t-1]", "depreciation_amortization[t]",
                   "assets[t, t-1]"],
    },
    "interest_coverage": {
        "formula": "EBIT / charge d'intérêts",
        "inputs": ["operating_income[t]", "interest_expense[t]"],
    },
    "net_debt_to_ebitda": {
        "formula": "(dette LT + dette courante − trésorerie) / (EBIT + D&A)",
        "inputs": ["operating_income[t]", "depreciation_amortization[t]", "long_term_debt[t]",
                   "debt_current[t] | long_term_debt_current[t] | short_term_borrowings[t]",
                   "cash_and_equivalents[t]"],
    },
    "gross_debt_to_ebitda": {
        "formula": "(dette LT + dette courante) / (EBIT + D&A)",
        "inputs": ["operating_income[t]", "depreciation_amortization[t]", "long_term_debt[t]",
                   "debt_current[t] | long_term_debt_current[t] | short_term_borrowings[t]"],
    },
}
for _name, _definition in DEFINITIONS.items():
    _definition["doc"] = f"{FORMULA_DOC}#{_name.replace('_', '-')}"
    _definition["reference"] = REFERENCES[
        "dupont" if _name.startswith("dupont") else
        "sloan" if _name.startswith("sloan") else
        "solvency" if _name in SOLVENCY_RATIOS else _name
    ]

# Chaque concept utilisé, pour la table des tags servie à part.
_USED_CONCEPTS = (
    "net_income", "revenues", "assets", "stockholders_equity", "pretax_income",
    "operating_income", "income_tax", "long_term_debt", "debt_current",
    "long_term_debt_current", "short_term_borrowings", "cash_and_equivalents",
    "operating_cash_flow", "assets_current", "liabilities_current",
    "shares_outstanding_end", "gross_profit", "retained_earnings", "liabilities",
    "accounts_receivable", "ppe_net", "depreciation_amortization", "sga",
    "income_taxes_payable", "interest_expense",
)


# ---------------------------------------------------------------------------
# Lecture des séries
# ---------------------------------------------------------------------------


# Le nombre d'actions déposé pour la clôture est celui des actions émises :
# retiré en amont (`xbrl_facts._check_issued_shares`, D160).
ISSUED_SHARES_FILED = "share_count_filed_is_issued_shares"


class _Series:
    """Les séries d'un payload `/fundamentals/long`, indexées par année."""

    def __init__(self, fundamentals: dict[str, Any]) -> None:
        concepts = (fundamentals or {}).get("concepts") or {}
        self.concepts = concepts
        self.values: dict[str, dict[int, Decimal]] = {
            name: series_by_year(concepts, name) for name in concepts
        }
        self.points: dict[str, dict[int, dict[str, Any]]] = {
            name: {
                p["year"]: p
                for p in (block or {}).get("series") or []
                if isinstance(p.get("year"), int)
            }
            for name, block in concepts.items()
        }
        # Exercices dont le nombre d'actions de clôture a été retiré (D160).
        coverage = (fundamentals or {}).get("coverage") or {}
        check = coverage.get("issued_shares_check") or {}
        self.issued_share_years = frozenset(w["year"] for w in check.get("withheld") or ())
        # La moyenne diluée relaie un nombre de clôture arrêté (D166).
        self.diluted_count_confirmed = bool(
            (coverage.get("stopped_shares_check") or {}).get("confirmed"))
        # D33 : le passif reconstruit, lu seulement quand le total publié manque.
        rebuilt = (fundamentals or {}).get("liabilities_reconstructed") or {}
        self.reconstructed: dict[str, dict[int, Decimal]] = {"liabilities": {
            p["year"]: Decimal(str(p["value"]))
            for p in rebuilt.get("series") or []
            if isinstance(p.get("year"), int) and p.get("value") is not None
        }}

    def value(self, concept: str, year: int) -> Decimal | None:
        return self.values.get(concept, {}).get(year)

    def reconstructed_value(self, concept: str, year: int) -> Decimal | None:
        return self.reconstructed.get(concept, {}).get(year)

    def point(self, concept: str, year: int) -> dict[str, Any] | None:
        return self.points.get(concept, {}).get(year)

    def has_any(self, concept: str) -> bool:
        return bool(self.values.get(concept))


class _Inputs:
    """Lecteur qui note les entrées manquantes d'un calcul."""

    def __init__(self, series: _Series, year: int) -> None:
        self.series = series
        self.year = year
        self.missing: list[str] = []
        self.reconstructed: list[str] = []

    def __call__(self, concept: str, offset: int = 0) -> Decimal | None:
        year = self.year - offset
        value = self.series.value(concept, year)
        if value is None:
            value = self.series.reconstructed_value(concept, year)
            if value is not None:
                label = f"{concept}[{year}]"
                if label not in self.reconstructed:
                    self.reconstructed.append(label)
                return value
        if value is None:
            label = f"{concept}[{year}]"
            if label not in self.missing:
                self.missing.append(label)
        return value

    def mark_missing(self, label: str) -> None:
        if label not in self.missing:
            self.missing.append(label)


def _div(numerator: Decimal | None, denominator: Decimal | None) -> Decimal | None:
    """Quotient exact, None si une entrée manque ou si le dénominateur est nul."""
    if numerator is None or denominator is None or denominator == 0:
        return None
    try:
        return numerator / denominator
    except (DivisionByZero, InvalidOperation):
        return None


def _f(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _block(
    value: Decimal | float | None,
    inputs: _Inputs | None,
    definition: str,
    *,
    status: str | None = None,
    reason: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    missing = list(inputs.missing) if inputs is not None else []
    if status is None:
        if value is not None:
            status = COMPUTED
        elif missing:
            status = MISSING_INPUTS
        else:
            status = UNDEFINED
    out: dict[str, Any] = {
        "value": float(value) if value is not None else None,
        "status": status,
        "reason": reason,
        "missing_inputs": missing,
        # D33 : les entrées lues dans `liabilities_reconstructed` et non dans
        # un total publié. Vide quand tout est publié.
        "reconstructed_inputs": list(inputs.reconstructed) if inputs is not None else [],
        "definition": definition,
    }
    out.update(extra)
    return out


def _not_applicable(definition: str, **extra: Any) -> dict[str, Any]:
    return _block(None, None, definition, status=NOT_APPLICABLE, reason=UNCLASSIFIED, **extra)


def _position(value: float | None, lower: float, upper: float | None = None) -> str | None:
    """Position descriptive par rapport aux seuils publiés — jamais un verdict."""
    if value is None:
        return None
    if upper is None:
        return "above_reference_threshold" if value > lower else "at_or_below_reference_threshold"
    if value < lower:
        return "below_lower_reference_threshold"
    if value > upper:
        return "above_upper_reference_threshold"
    return "between_reference_thresholds"


# ---------------------------------------------------------------------------
# Dette courante — un seul concept, jamais une somme
# ---------------------------------------------------------------------------


def resolve_current_debt(
    series: _Series, year: int
) -> tuple[Decimal | None, str | None, str | None]:
    """(montant, base, raison) de la dette financière courante d'un exercice.

    Les trois concepts de `xbrl_facts` ne sont JAMAIS additionnés (mesures
    dans `docs/phase0/quality-scores.md` §2) :

    - le total `debt_current` s'il est publié ;
    - sinon la composante publiée si elle est SEULE (`long_term_debt_current`
      ou `short_term_borrowings`) — la base est servie, on sait ce qu'on lit ;
    - les deux composantes sans total : `null`. Leur somme dépasse le total
      publié chez 22,5 % des émetteurs us-gaap qui publient les trois, et IFRS
      `ShorttermBorrowings` inclut les échéances du long terme chez la moitié
      des déposants : additionner compterait deux fois ;
    - aucune des trois : `null`. Ne rien publier n'est pas publier zéro.
    """
    total = series.value("debt_current", year)
    if total is not None:
        return total, "debt_current", None
    ltc = series.value("long_term_debt_current", year)
    stb = series.value("short_term_borrowings", year)
    if ltc is not None and stb is None:
        return ltc, "long_term_debt_current_only", None
    if stb is not None and ltc is None:
        return stb, "short_term_borrowings_only", None
    if ltc is not None and stb is not None:
        return None, None, "current_debt_components_without_total"
    return None, None, "current_debt_not_reported"


# ---------------------------------------------------------------------------
# DuPont
# ---------------------------------------------------------------------------


def dupont(series: _Series, year: int, classified: bool) -> dict[str, Any]:
    """DuPont 3 et 5 facteurs, sur les soldes de CLÔTURE.

    Clôture et non moyenne : c'est la convention de `financial_metrics.roe`,
    et c'est ce qui fait que le ROE décomposé ici EST celui du screener. Le
    produit des facteurs se recompose exactement au `roe` servi (vérifié par
    les tests), à la précision du flottant près.
    """
    inputs = _Inputs(series, year)
    ni = inputs("net_income")
    rev = inputs("revenues")
    assets = inputs("assets")
    equity = inputs("stockholders_equity")

    three: dict[str, Any]
    guard: str | None = None
    if not inputs.missing:
        if equity <= 0:
            guard = "non_positive_equity"
        elif rev <= 0:
            guard = "non_positive_revenue"
        elif assets <= 0:
            guard = "non_positive_assets"

    if inputs.missing or guard:
        three = _block(None, inputs, "dupont_3", reason=guard,
                       net_margin=None, asset_turnover=None, equity_multiplier=None)
        factors_ok = False
    else:
        three = _block(
            ni / equity, inputs, "dupont_3",
            net_margin=_f(ni / rev),
            asset_turnover=_f(rev / assets),
            equity_multiplier=_f(assets / equity),
        )
        factors_ok = True

    empty5 = dict(tax_burden=None, interest_burden=None, operating_margin=None,
                  asset_turnover=None, equity_multiplier=None)
    inputs5 = _Inputs(series, year)
    inputs5.missing = list(inputs.missing)
    ebt = inputs5("pretax_income")
    ebit = inputs5("operating_income")
    if not classified and ebit is None:
        five = _not_applicable("dupont_5", **empty5)
    elif inputs5.missing:
        five = _block(None, inputs5, "dupont_5", **empty5)
    elif not factors_ok:
        five = _block(None, inputs5, "dupont_5", reason=guard, **empty5)
    elif ebt <= 0 or ebit <= 0:
        # Deux négatifs se compensent : une charge d'intérêts « positive »
        # sur une perte opérationnelle. Le 3 facteurs reste servi.
        five = _block(None, inputs5, "dupont_5",
                      reason="non_positive_pretax_or_operating_income", **empty5)
    else:
        five = _block(
            ni / equity, inputs5, "dupont_5",
            tax_burden=_f(ni / ebt),
            interest_burden=_f(ebt / ebit),
            operating_margin=_f(ebit / rev),
            asset_turnover=_f(rev / assets),
            equity_multiplier=_f(assets / equity),
        )
    return {"three_factor": three, "five_factor": five}


# ---------------------------------------------------------------------------
# ROIC
# ---------------------------------------------------------------------------


def roic(series: _Series, year: int, classified: bool) -> dict[str, Any]:
    """NOPAT / capital investi, soldes de clôture (même convention que DuPont)."""
    empty = dict(nopat=None, invested_capital=None, tax_rate_effective=None,
                 tax_rate_applied=None, tax_rate_bounded=None, current_debt_basis=None)
    if not classified:
        return _not_applicable("roic", **empty)
    inputs = _Inputs(series, year)
    ebit = inputs("operating_income")
    tax = inputs("income_tax")
    ebt = inputs("pretax_income")
    equity = inputs("stockholders_equity")
    ltd = inputs("long_term_debt")
    cash = inputs("cash_and_equivalents")
    current_debt, basis, debt_reason = resolve_current_debt(series, year)
    if current_debt is None:
        inputs.mark_missing(f"current_debt[{year}]")
    if inputs.missing:
        return _block(None, inputs, "roic", reason=debt_reason, **empty)

    if ebt <= 0:
        return _block(None, inputs, "roic", reason="tax_rate_undefined_non_positive_pretax_income",
                      **{**empty, "current_debt_basis": basis})
    rate = tax / ebt
    applied = min(max(rate, TAX_RATE_FLOOR), TAX_RATE_CAP)
    nopat = ebit * (1 - applied)
    invested = equity + ltd + current_debt - cash
    extra = dict(
        nopat=_f(nopat),
        invested_capital=_f(invested),
        tax_rate_effective=_f(rate),
        tax_rate_applied=_f(applied),
        tax_rate_bounded=applied != rate,
        current_debt_basis=basis,
    )
    if invested <= 0:
        return _block(None, inputs, "roic", reason="non_positive_invested_capital", **extra)
    return _block(nopat / invested, inputs, "roic", **extra)


# ---------------------------------------------------------------------------
# Solidité : couverture des intérêts, dette / EBITDA
# ---------------------------------------------------------------------------


def solvency(series: _Series, year: int, classified: bool) -> dict[str, Any]:
    """Couverture des intérêts, dette nette et brute / EBITDA (R3-1).

    Définitions fixées avant la lecture : `docs/phase0/ratios-solidite.md` §2.
    EBITDA = EBIT + D&A, la forme de l'EV/EBITDA servi : un titre n'a pas deux
    EBITDA. La dette courante non publiée compte 0 ET se nomme
    (`current_debt_reason`), règle de l'EV/EBITDA ; elle n'était absente que
    chez 2 des 6 titres à dette nette calculée du panel (Phase 0 §5.2, C2).
    Dette LT absente → `null`, jamais 0 (MPWR). Une couverture négative et une
    dette nette négative sont des mesures, servies.
    """
    empty = dict(ebitda=None, gross_debt=None, net_debt=None,
                 current_debt_basis=None, current_debt_reason=None)
    if not classified:
        # Banque, assureur : la charge d'intérêts est leur coût de production.
        return {**{name: _not_applicable(name) for name in SOLVENCY_RATIOS}, **empty}

    cover_in = _Inputs(series, year)
    ebit = cover_in("operating_income")
    interest = cover_in("interest_expense")
    if cover_in.missing:
        cover = _block(None, cover_in, "interest_coverage")
    elif interest <= 0:
        cover = _block(None, cover_in, "interest_coverage", reason="non_positive_interest_expense")
    else:
        cover = _block(ebit / interest, cover_in, "interest_coverage")

    gross_in = _Inputs(series, year)
    ebit = gross_in("operating_income")
    da = gross_in("depreciation_amortization")
    ltd = gross_in("long_term_debt")
    net_in = _Inputs(series, year)
    net_in.missing = list(gross_in.missing)
    cash = net_in("cash_and_equivalents")
    current_debt, basis, debt_reason = resolve_current_debt(series, year)

    ebitda = ebit + da if ebit is not None and da is not None else None
    gross_debt = ltd + (current_debt or Decimal(0)) if ltd is not None else None
    net_debt = gross_debt - cash if gross_debt is not None and cash is not None else None

    def leverage(debt: Decimal | None, inputs: _Inputs, name: str) -> dict[str, Any]:
        if inputs.missing:
            return _block(None, inputs, name)
        if ebitda <= 0:
            return _block(None, inputs, name, reason="non_positive_ebitda")
        return _block(debt / ebitda, inputs, name)

    return {
        "interest_coverage": cover,
        "net_debt_to_ebitda": leverage(net_debt, net_in, "net_debt_to_ebitda"),
        "gross_debt_to_ebitda": leverage(gross_debt, gross_in, "gross_debt_to_ebitda"),
        "ebitda": _f(ebitda),
        "gross_debt": _f(gross_debt),
        "net_debt": _f(net_debt),
        "current_debt_basis": basis,
        "current_debt_reason": debt_reason,
    }


# ---------------------------------------------------------------------------
# Piotroski
# ---------------------------------------------------------------------------


def _split_factor(splits: list[tuple[date, Decimal]], after: str, until: str | None) -> Decimal:
    """Produit des splits de date dans `]after, until]` (`until` None = jusqu'à aujourd'hui)."""
    factor = Decimal(1)
    start = date.fromisoformat(after[:10])
    stop = date.fromisoformat(until[:10]) if until else None
    for when, ratio in splits:
        if when > start and (stop is None or when <= stop):
            factor *= ratio
    return factor


def piotroski(
    series: _Series,
    year: int,
    classified: bool,
    splits: list[tuple[date, Decimal]] | None,
    share_basis: str | None = None,
) -> dict[str, Any]:
    """F-score de Piotroski (2000) : neuf critères, chacun servi à part.

    Le score est la somme des critères ÉVALUÉS, et il est toujours servi avec
    leur nombre : 6 sur 7 évalués n'est pas 6 sur 9. `complete` dit si les
    neuf l'ont été.
    """
    names = (
        "roa_positive", "cfo_positive", "roa_improving", "cfo_exceeds_net_income",
        "leverage_not_increasing", "current_ratio_improving", "no_share_issuance",
        "gross_margin_improving", "asset_turnover_improving",
    )
    if not classified:
        block = _not_applicable("piotroski", score=None, criteria_evaluated=0,
                                criteria_total=len(names), complete=False)
        block["criteria"] = {n: None for n in names}
        return block

    criteria: dict[str, dict[str, Any]] = {}

    def crit(name: str, fn: Callable[[_Inputs], tuple[Decimal | None, bool | None, str | None]]) -> None:
        inputs = _Inputs(series, year)
        value, passed, reason = fn(inputs)
        if inputs.missing:
            value, passed = None, None
        status = COMPUTED if passed is not None else (MISSING_INPUTS if inputs.missing else UNDEFINED)
        criteria[name] = {
            "value": _f(value),
            "passed": passed,
            "status": status,
            "reason": reason if passed is None else None,
            "missing_inputs": inputs.missing,
        }

    def positive_base(inputs: _Inputs, offset: int) -> Decimal | None:
        base = inputs("assets", offset)
        return base if base is not None and base > 0 else None

    def roa(inputs: _Inputs, offset: int) -> tuple[Decimal | None, str | None]:
        ni = inputs("net_income", offset)
        base = inputs("assets", offset + 1)
        if base is not None and base <= 0:
            return None, "non_positive_assets"
        return _div(ni, base), None

    def c_roa(inputs):
        value, reason = roa(inputs, 0)
        return value, (value > 0) if value is not None else None, reason

    def c_cfo(inputs):
        cfo = inputs("operating_cash_flow")
        base = inputs("assets", 1)
        if base is not None and base <= 0:
            return None, None, "non_positive_assets"
        value = _div(cfo, base)
        return value, (value > 0) if value is not None else None, None

    def c_droa(inputs):
        now, r1 = roa(inputs, 0)
        before, r2 = roa(inputs, 1)
        if now is None or before is None:
            return None, None, r1 or r2
        value = now - before
        return value, value > 0, None

    def c_accrual(inputs):
        cfo = inputs("operating_cash_flow")
        ni = inputs("net_income")
        base = inputs("assets", 1)
        if base is not None and base <= 0:
            return None, None, "non_positive_assets"
        if cfo is None or ni is None or base is None:
            return None, None, None
        value = (cfo - ni) / base
        return value, value > 0, None

    def leverage(inputs, offset):
        ltd = inputs("long_term_debt", offset)
        a0 = inputs("assets", offset)
        a1 = inputs("assets", offset + 1)
        if a0 is None or a1 is None or ltd is None:
            return None, None
        average = (a0 + a1) / 2
        if average <= 0:
            return None, "non_positive_assets"
        return ltd / average, None

    def c_lever(inputs):
        now, r1 = leverage(inputs, 0)
        before, r2 = leverage(inputs, 1)
        if now is None or before is None:
            return None, None, r1 or r2
        value = now - before
        # « N'a pas augmenté » : une société sans dette les deux années ne
        # perd pas le point.
        return value, value <= 0, None

    def current_ratio(inputs, offset):
        ca = inputs("assets_current", offset)
        cl = inputs("liabilities_current", offset)
        if ca is None or cl is None:
            return None, None
        if cl <= 0:
            return None, "non_positive_current_liabilities"
        return ca / cl, None

    def c_liquid(inputs):
        now, r1 = current_ratio(inputs, 0)
        before, r2 = current_ratio(inputs, 1)
        if now is None or before is None:
            return None, None, r1 or r2
        value = now - before
        return value, value > 0, None

    def c_shares(inputs):
        now = inputs("shares_outstanding_end")
        before = inputs("shares_outstanding_end", 1)
        if now is None or before is None:
            withheld = {year, year - 1} & series.issued_share_years
            return None, None, ISSUED_SHARES_FILED if withheld else None
        p_now = series.point("shares_outstanding_end", year)
        p_before = series.point("shares_outstanding_end", year - 1)
        if share_basis == CURRENT_SPLIT_SHARE_BASIS:
            # Les deux nombres sont déjà dans la base du jour : la source les a
            # retraités elle-même (cf. `CURRENT_SPLIT_SHARE_BASIS`). Aucun
            # facteur, et surtout AUCUN refus — invoquer ici un ratio ADR
            # inconnu serait faux pour une cotation locale comme `ASML.AS`.
            adjusted_before = before
            if adjusted_before <= 0:
                return None, None, "non_positive_shares"
            value = now / adjusted_before - 1
            return value, now <= adjusted_before, None
        forms = {str(p_now.get("form") or ""), str(p_before.get("form") or "")}
        # Les deux points viennent en général de DEUX rapports différents
        # (l'exercice t-1 est repris en comparatif du rapport t, l'exercice t
        # dans celui de t+1). Un split entre les deux dépôts change la base
        # d'un seul des deux nombres : sans plan de splits, pas de critère.
        if not forms <= DOMESTIC_ANNUAL_FORMS:
            return None, None, "foreign_private_issuer_share_basis_unknown"
        if splits is None:
            return None, None, "split_plan_unavailable"
        factor = _split_factor(splits, p_before["filed"], p_now["filed"])
        if p_now["filed"] < p_before["filed"]:
            factor = 1 / _split_factor(splits, p_now["filed"], p_before["filed"])
        adjusted_before = before * factor
        if adjusted_before <= 0:
            return None, None, "non_positive_shares"
        value = now / adjusted_before - 1
        return value, now <= adjusted_before, None

    def gross_margin(inputs, offset):
        gp = inputs("gross_profit", offset)
        rev = inputs("revenues", offset)
        if gp is None or rev is None:
            return None, None
        if rev <= 0:
            return None, "non_positive_revenue"
        return gp / rev, None

    def c_margin(inputs):
        now, r1 = gross_margin(inputs, 0)
        before, r2 = gross_margin(inputs, 1)
        if now is None or before is None:
            return None, None, r1 or r2
        value = now - before
        return value, value > 0, None

    def turnover(inputs, offset):
        rev = inputs("revenues", offset)
        base = inputs("assets", offset + 1)
        if rev is None or base is None:
            return None, None
        if base <= 0:
            return None, "non_positive_assets"
        return rev / base, None

    def c_turn(inputs):
        now, r1 = turnover(inputs, 0)
        before, r2 = turnover(inputs, 1)
        if now is None or before is None:
            return None, None, r1 or r2
        value = now - before
        return value, value > 0, None

    for name, fn in zip(names, (c_roa, c_cfo, c_droa, c_accrual, c_lever,
                                c_liquid, c_shares, c_margin, c_turn)):
        crit(name, fn)

    evaluated = [c for c in criteria.values() if c["passed"] is not None]
    n = len(evaluated)
    score = sum(1 for c in evaluated if c["passed"]) if n else None
    missing = sorted({m for c in criteria.values() for m in c["missing_inputs"]})
    status = COMPUTED if n == len(names) else (PARTIAL if n else MISSING_INPUTS)
    return {
        "value": score,
        "status": status,
        "reason": None,
        "missing_inputs": missing,
        "definition": "piotroski",
        "score": score,
        "criteria_evaluated": n,
        "criteria_total": len(names),
        "complete": n == len(names),
        "criteria": criteria,
    }


# ---------------------------------------------------------------------------
# Altman
# ---------------------------------------------------------------------------


def market_value_of_equity(
    series: _Series,
    year: int,
    period_end: str | None,
    market: dict[str, Any] | None,
    currency: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Capitalisation à la clôture d'exercice, ou (None, raison).

    `prix × actions`, avec trois exigences :

    1. **La devise de cotation est la devise de présentation.** Aucune
       conversion : ASML cote en USD et publie en EUR, pas de Z d'origine.
    2. **Un rapport domestique (10-K).** Un 20-F cote en ADR, dont le ratio
       n'est pas connu ici.
    3. **Les deux nombres dans la même base.** La clôture yfinance est
       rétro-ajustée des splits jusqu'à AUJOURD'HUI ; le nombre d'actions est
       dans la base de son DÉPÔT (retraité des splits antérieurs au dépôt).
       Le prix est donc remis dans la base du dépôt :
       `prix = clôture ajustée × Π(splits postérieurs au dépôt)`.
    """
    if not market or market.get("status") != "loaded":
        return None, (market or {}).get("reason") or "market_data_not_loaded"
    if market.get("quote_currency") != currency:
        return None, "quote_currency_differs_from_presentation_currency"
    point = series.point("shares_outstanding_end", year)
    if point is None:
        return None, None
    if str(point.get("form") or "") not in DOMESTIC_ANNUAL_FORMS:
        return None, "foreign_private_issuer_adr_ratio_unknown"
    if not period_end:
        return None, "fiscal_period_end_unknown"
    closes: list[tuple[date, Decimal]] = market.get("closes") or []
    end = date.fromisoformat(period_end[:10])
    index = bisect_right([d for d, _ in closes], end) - 1
    if index < 0 or (end - closes[index][0]).days > PRICE_MAX_GAP_DAYS:
        return None, "no_close_near_fiscal_year_end"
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
        "shares_filed": point["filed"],
        "price_source": market.get("source"),
        "price_series": market.get("price_series"),
    }, None


def altman(
    series: _Series,
    year: int,
    classified: bool,
    period_end: str | None,
    market: dict[str, Any] | None,
    currency: str | None,
    sic: int | None,
) -> dict[str, Any]:
    empty_z = dict(x1=None, x2=None, x3=None, x4=None, x5=None, position=None,
                   market_value_of_equity=None)
    empty_z2 = dict(x1=None, x2=None, x3=None, x4=None, position=None)
    if not classified:
        return {"z": _not_applicable("altman_z", **empty_z),
                "z_double_prime": _not_applicable("altman_z2", **empty_z2)}

    inputs = _Inputs(series, year)
    ca = inputs("assets_current")
    cl = inputs("liabilities_current")
    re = inputs("retained_earnings")
    ebit = inputs("operating_income")
    assets = inputs("assets")
    liabilities = inputs("liabilities")
    shared_missing = list(inputs.missing)
    shared_reconstructed = list(inputs.reconstructed)

    guard = None
    if assets is not None and assets <= 0:
        guard = "non_positive_assets"
    elif liabilities is not None and liabilities <= 0:
        guard = "non_positive_liabilities"

    x1 = _div(ca - cl, assets) if ca is not None and cl is not None else None
    x2 = _div(re, assets)
    x3 = _div(ebit, assets)

    # Z″ — fonds propres comptables.
    in2 = _Inputs(series, year)
    in2.missing = list(shared_missing)
    in2.reconstructed = list(shared_reconstructed)
    equity = in2("stockholders_equity")
    if in2.missing or guard:
        z2 = _block(None, in2, "altman_z2", reason=guard, **empty_z2)
    else:
        x4b = equity / liabilities
        k = ALTMAN_Z2_COEFFICIENTS
        value = k["x1"] * x1 + k["x2"] * x2 + k["x3"] * x3 + k["x4"] * x4b
        z2 = _block(value, in2, "altman_z2", **{
            **empty_z2, "x1": _f(x1), "x2": _f(x2), "x3": _f(x3), "x4": _f(x4b),
            "position": _position(float(value), *ALTMAN_Z2_THRESHOLDS),
        })

    # Z d'origine — capitalisation, et population d'estimation.
    in1 = _Inputs(series, year)
    in1.missing = list(shared_missing)
    in1.reconstructed = list(shared_reconstructed)
    rev = in1("revenues")
    in1("shares_outstanding_end")
    mve = None
    reason: str | None = None
    if sic is not None and not (MANUFACTURING_SIC[0] <= sic <= MANUFACTURING_SIC[1]):
        # Hors de la population d'estimation : le Z″ est le modèle prévu
        # pour ces émetteurs, et il est servi à côté.
        z = _block(None, None, "altman_z", status=NOT_APPLICABLE,
                   reason="outside_calibration_population_use_z_double_prime", **empty_z)
        return {"z": z, "z_double_prime": z2}
    if sic is None:
        reason = "sic_unavailable"
    elif guard:
        reason = guard
    elif year in series.issued_share_years:
        reason = ISSUED_SHARES_FILED
    elif not in1.missing:
        mve, reason = market_value_of_equity(series, year, period_end, market, currency)
    if in1.missing or reason or mve is None:
        z = _block(None, in1, "altman_z", reason=reason,
                   **{**empty_z, "market_value_of_equity": mve})
    else:
        x4 = Decimal(str(mve["value"])) / liabilities
        x5 = rev / assets
        k = ALTMAN_Z_COEFFICIENTS
        value = (k["x1"] * x1 + k["x2"] * x2 + k["x3"] * x3
                 + k["x4"] * x4 + k["x5"] * x5)
        z = _block(value, in1, "altman_z", **{
            **empty_z, "x1": _f(x1), "x2": _f(x2), "x3": _f(x3), "x4": _f(x4),
            "x5": _f(x5), "position": _position(float(value), *ALTMAN_Z_THRESHOLDS),
            "market_value_of_equity": mve,
        })
    return {"z": z, "z_double_prime": z2}


# ---------------------------------------------------------------------------
# Beneish
# ---------------------------------------------------------------------------


def beneish(series: _Series, year: int, classified: bool) -> dict[str, Any]:
    """M-score à 8 variables. Servi seulement si les 8 sont calculables."""
    names = ("dsri", "gmi", "aqi", "sgi", "depi", "sgai", "lvgi", "tata")
    if not classified:
        return _not_applicable("beneish", variables={n: None for n in names},
                               missing_variables=list(names), position=None)
    inputs = _Inputs(series, year)
    g = inputs
    variables: dict[str, Decimal | None] = {}
    undefined: list[str] = []

    def ratio(name: str, num: Decimal | None, den: Decimal | None, positive: bool = True) -> None:
        if num is None or den is None:
            variables[name] = None
            return
        if (den <= 0) if positive else (den == 0):
            variables[name] = None
            undefined.append(name)
            return
        variables[name] = num / den

    rev0, rev1 = g("revenues"), g("revenues", 1)
    ta0, ta1 = g("assets"), g("assets", 1)
    ok_rev = rev0 is not None and rev1 is not None and rev0 > 0 and rev1 > 0
    ok_ta = ta0 is not None and ta1 is not None and ta0 > 0 and ta1 > 0

    # DSRI — créances / ventes.
    ar0, ar1 = g("accounts_receivable"), g("accounts_receivable", 1)
    if ok_rev and ar0 is not None and ar1 is not None:
        ratio("dsri", ar0 / rev0, ar1 / rev1)
    else:
        variables["dsri"] = None
        if ar0 is not None and ar1 is not None and rev0 is not None and rev1 is not None:
            undefined.append("dsri")

    # GMI — marge brute de t-1 sur celle de t ; deux marges positives exigées.
    gp0, gp1 = g("gross_profit"), g("gross_profit", 1)
    if ok_rev and gp0 is not None and gp1 is not None:
        gm0, gm1 = gp0 / rev0, gp1 / rev1
        if gm0 > 0 and gm1 > 0:
            variables["gmi"] = gm1 / gm0
        else:
            variables["gmi"] = None
            undefined.append("gmi")
    else:
        variables["gmi"] = None

    # AQI — qualité de l'actif : part hors actif courant et corporel.
    ca0, ca1 = g("assets_current"), g("assets_current", 1)
    ppe0, ppe1 = g("ppe_net"), g("ppe_net", 1)
    if ok_ta and None not in (ca0, ca1, ppe0, ppe1):
        ratio("aqi", 1 - (ca0 + ppe0) / ta0, 1 - (ca1 + ppe1) / ta1)
    else:
        variables["aqi"] = None

    # SGI — croissance des ventes.
    if rev0 is not None and rev1 is not None:
        ratio("sgi", rev0, rev1)
    else:
        variables["sgi"] = None

    # DEPI — taux d'amortissement de t-1 sur celui de t.
    d0, d1 = g("depreciation_amortization"), g("depreciation_amortization", 1)
    if None not in (d0, d1, ppe0, ppe1):
        if d0 > 0 and d1 > 0 and d0 + ppe0 > 0 and d1 + ppe1 > 0:
            variables["depi"] = (d1 / (d1 + ppe1)) / (d0 / (d0 + ppe0))
        else:
            variables["depi"] = None
            undefined.append("depi")
    else:
        variables["depi"] = None

    # SGAI — SG&A / ventes.
    s0, s1 = g("sga"), g("sga", 1)
    if ok_rev and s0 is not None and s1 is not None:
        ratio("sgai", s0 / rev0, s1 / rev1)
    else:
        variables["sgai"] = None

    # LVGI — (passif courant + dette LT) / actif.
    cl0, cl1 = g("liabilities_current"), g("liabilities_current", 1)
    ltd0, ltd1 = g("long_term_debt"), g("long_term_debt", 1)
    if ok_ta and None not in (cl0, cl1, ltd0, ltd1):
        ratio("lvgi", (cl0 + ltd0) / ta0, (cl1 + ltd1) / ta1)
    else:
        variables["lvgi"] = None

    # TATA — accruals totaux / actif.
    ni0, cfo0 = g("net_income"), g("operating_cash_flow")
    if None not in (ni0, cfo0, ta0):
        ratio("tata", ni0 - cfo0, ta0)
    else:
        variables["tata"] = None

    missing_variables = [n for n in names if variables.get(n) is None]
    served = {n: _f(variables.get(n)) for n in names}
    if missing_variables:
        reason = None
        if not inputs.missing and undefined:
            reason = "non_positive_denominator:" + ",".join(sorted(set(undefined)))
        return _block(None, inputs, "beneish", reason=reason, variables=served,
                      missing_variables=missing_variables, position=None)
    value = BENEISH_INTERCEPT + sum(
        BENEISH_COEFFICIENTS[n] * variables[n] for n in names
    )
    return _block(value, inputs, "beneish", variables=served, missing_variables=[],
                  position=_position(float(value), BENEISH_THRESHOLD))


# ---------------------------------------------------------------------------
# Sloan
# ---------------------------------------------------------------------------


def sloan(series: _Series, year: int, classified: bool) -> dict[str, Any]:
    if not classified:
        return {"cash_flow": _not_applicable("sloan_cash_flow"),
                "balance_sheet": _not_applicable("sloan_balance_sheet",
                                                 current_debt_basis=None)}

    inputs = _Inputs(series, year)
    ni = inputs("net_income")
    cfo = inputs("operating_cash_flow")
    ta0, ta1 = inputs("assets"), inputs("assets", 1)
    average = (ta0 + ta1) / 2 if ta0 is not None and ta1 is not None else None
    guard = "non_positive_assets" if average is not None and average <= 0 else None
    if inputs.missing or guard:
        cash_flow = _block(None, inputs, "sloan_cash_flow", reason=guard)
    else:
        cash_flow = _block((ni - cfo) / average, inputs, "sloan_cash_flow")

    bs = _Inputs(series, year)
    ca0, ca1 = bs("assets_current"), bs("assets_current", 1)
    c0, c1 = bs("cash_and_equivalents"), bs("cash_and_equivalents", 1)
    cl0, cl1 = bs("liabilities_current"), bs("liabilities_current", 1)
    tp0, tp1 = bs("income_taxes_payable"), bs("income_taxes_payable", 1)
    dep = bs("depreciation_amortization")
    bs("assets")
    bs("assets", 1)
    std0, basis0, r0 = resolve_current_debt(series, year)
    std1, basis1, r1 = resolve_current_debt(series, year - 1)
    if std0 is None:
        bs.mark_missing(f"current_debt[{year}]")
    if std1 is None:
        bs.mark_missing(f"current_debt[{year - 1}]")
    if bs.missing:
        balance = _block(None, bs, "sloan_balance_sheet", reason=r0 or r1,
                         current_debt_basis=None)
    elif basis0 != basis1:
        # Une variation entre deux bases différentes mesurerait le changement
        # de tag, pas celui de la dette.
        balance = _block(None, bs, "sloan_balance_sheet",
                         reason="current_debt_basis_changed", current_debt_basis=None)
    elif guard:
        balance = _block(None, bs, "sloan_balance_sheet", reason=guard,
                         current_debt_basis=basis0)
    else:
        accruals = ((ca0 - ca1) - (c0 - c1)) - ((cl0 - cl1) - (std0 - std1) - (tp0 - tp1)) - dep
        balance = _block(accruals / average, bs, "sloan_balance_sheet",
                         current_debt_basis=basis0)
    return {"cash_flow": cash_flow, "balance_sheet": balance}


# ---------------------------------------------------------------------------
# Assemblage
# ---------------------------------------------------------------------------


def _tag_ranges(series: _Series) -> dict[str, list[dict[str, Any]]]:
    """`{concept: [{from, to, tag}]}` — les tags utilisés, par plages d'années."""
    out: dict[str, list[dict[str, Any]]] = {}
    for concept in _USED_CONCEPTS:
        points = series.points.get(concept) or {}
        ranges: list[dict[str, Any]] = []
        for year in sorted(points):
            tag = f"{points[year].get('taxonomy')}:{points[year].get('tag_used')}"
            if ranges and ranges[-1]["tag"] == tag and ranges[-1]["to"] == year - 1:
                ranges[-1]["to"] = year
            else:
                ranges.append({"from": year, "to": year, "tag": tag})
        out[concept] = ranges
    return out


def _parse_splits(raw: Any) -> list[tuple[date, Decimal]]:
    out: list[tuple[date, Decimal]] = []
    for when, ratio in (raw or []):
        try:
            d = when if isinstance(when, date) else date.fromisoformat(str(when)[:10])
            r = Decimal(str(ratio))
        except (ValueError, InvalidOperation):
            continue
        if r > 0:
            out.append((d, r))
    return sorted(out)


def _detresse_termes(series: _Series, year: int) -> tuple[_Inputs, dict[str, Decimal | None]]:
    """Les termes comptables communs aux trois modèles, lus UNE fois.

    Les trois partagent fonds de roulement / actif et EBIT / actif : les lire
    séparément ferait trois listes de `missing_inputs` qui divergeraient sur le
    même trou de données.
    """
    g = _Inputs(series, year)
    actif = g("assets")
    courant, passif_courant = g("assets_current"), g("liabilities_current")
    fdr = None if courant is None or passif_courant is None else courant - passif_courant
    return g, {
        "assets": actif,
        "working_capital_to_assets": _div(fdr, actif),
        "ebit_to_assets": _div(g("operating_income"), actif),
        "roa": _div(g("net_income"), actif),
        "current_ratio": _div(courant, passif_courant),
        "pretax_to_current_liabilities": _div(g("pretax_income"), passif_courant),
        "sales_to_assets": _div(g("revenues"), actif),
    }


def zmijewski(series: _Series, year: int, classified: bool) -> dict[str, Any]:
    """X-score (1984), et le signe disputé est SERVI comme tel.

    Le terme de liquidité porte un coefficient de 0,004, déclaré non
    significatif dans la publication, et **les reprises secondaires se
    contredisent sur son signe**. Les deux sont calculés : quand ils placent le
    score de part et d'autre du seuil, la POSITION sort à `null` — le score,
    lui, reste servi, parce que c'est bien un chiffre et que le lecteur doit
    pouvoir voir de combien le désaccord le déplace.
    """
    if not classified:
        return _not_applicable("zmijewski", position=None, value_negative_sign=None,
                               liquidity_sign_disputed=True)
    g, t = _detresse_termes(series, year)
    # Lu ici et non dans les termes communs : Springate et Grover n'ont pas de
    # passif total, et ne doivent ni le réclamer ni se dire reconstruits (D33).
    t["liabilities_to_assets"] = _div(g("liabilities"), t["assets"])
    c = ZMIJEWSKI_COEFFICIENTS
    socle = None
    if t["roa"] is not None and t["liabilities_to_assets"] is not None:
        socle = (ZMIJEWSKI_INTERCEPT + c["roa"] * t["roa"]
                 + c["leverage"] * t["liabilities_to_assets"])
    terme = None if t["current_ratio"] is None else c["liquidity"] * t["current_ratio"]
    plus = None if socle is None or terme is None else socle + terme
    moins = None if socle is None or terme is None else socle - terme
    pos_plus = _position(_f(plus), ZMIJEWSKI_THRESHOLD)
    pos_moins = _position(_f(moins), ZMIJEWSKI_THRESHOLD)
    accord = pos_plus is not None and pos_plus == pos_moins
    return _block(
        plus, g, "zmijewski",
        reason=None if accord or plus is None else "liquidity_sign_disputed",
        value_negative_sign=_f(moins),
        position=pos_plus if accord else None,
        liquidity_sign_disputed=True,
        signs_agree=accord if plus is not None else None,
    )


def springate(series: _Series, year: int, classified: bool) -> dict[str, Any]:
    """S-score (1978), quatre termes, seuil 0,862."""
    if not classified:
        return _not_applicable("springate", position=None)
    g, t = _detresse_termes(series, year)
    c = SPRINGATE_COEFFICIENTS
    noms = ("working_capital_to_assets", "ebit_to_assets",
            "pretax_to_current_liabilities", "sales_to_assets")
    value = None
    if all(t[n] is not None for n in noms):
        value = (c["a"] * t[noms[0]] + c["b"] * t[noms[1]]
                 + c["c"] * t[noms[2]] + c["d"] * t[noms[3]])
    return _block(value, g, "springate",
                  position=_position(_f(value), SPRINGATE_THRESHOLD))


def grover(series: _Series, year: int, classified: bool) -> dict[str, Any]:
    """G-score (2001). **La constante +0,057 fait partie de la formule.**

    L'omettre déplacerait chaque score de 0,057, soit **1,9 fois la largeur de la
    zone grise** (−0,02 à 0,01) : un score dans la zone grise en sortirait, et
    ce n'est pas un détail de transcription.
    """
    if not classified:
        return _not_applicable("grover", position=None)
    g, t = _detresse_termes(series, year)
    c = GROVER_COEFFICIENTS
    noms = ("working_capital_to_assets", "ebit_to_assets", "roa")
    value = None
    if all(t[n] is not None for n in noms):
        value = (c["x1"] * t[noms[0]] + c["x3"] * t[noms[1]]
                 + c["roa"] * t[noms[2]] + GROVER_INTERCEPT)
    return _block(value, g, "grover",
                  position=_position(_f(value), *GROVER_THRESHOLDS))


def compute_quality(
    fundamentals: dict[str, Any],
    market: dict[str, Any] | None = None,
    issuer: dict[str, Any] | None = None,
    years: int | None = None,
) -> dict[str, Any]:
    """Payload de `/quality`, depuis `/fundamentals/long` et le bloc de marché.

    `market` (optionnel) : `{"status": "loaded", "source", "price_series",
    "quote_currency", "closes": [(date, Decimal)], "splits": [(date,
    Decimal)]}` ou `{"status": "not_requested"|"unavailable", "reason"}`.
    `issuer` (optionnel) : `{"sic": int|None, "sic_description": str|None}`.
    `years` borne le nombre d'exercices servis (les plus récents).
    """
    fundamentals = fundamentals or {}
    series = _Series(fundamentals)
    currency = fundamentals.get("currency")
    classified = series.has_any("assets_current") or series.has_any("liabilities_current")
    market = dict(market or {"status": "not_requested", "reason": None})
    loaded = market.get("status") == "loaded"
    if loaded:
        market["closes"] = sorted(
            (d if isinstance(d, date) else date.fromisoformat(str(d)[:10]), Decimal(str(c)))
            for d, c in market.get("closes") or []
        )
    splits = _parse_splits(market.get("splits")) if loaded else None
    if loaded:
        market["splits"] = splits
    sic = (issuer or {}).get("sic")

    # Exercices ancrés sur le RÉSULTAT NET, comme `financial_metrics` : un
    # bilan seul (soldes d'ouverture d'un tableau de variation des capitaux
    # propres, parfois vieux de trente ans) ne fait pas un exercice.
    served_years = sorted(series.values.get("net_income", {}), reverse=True)
    if years is not None:
        served_years = served_years[: max(years, 0)]

    rows = []
    counts: dict[str, int] = {}
    for year in served_years:
        period_end = period_end_of(series.concepts, year)
        row = {
            "fiscal_year": year,
            "fiscal_period_end": period_end,
            "dupont": dupont(series, year, classified),
            "roic": roic(series, year, classified),
            "piotroski": piotroski(
                series, year, classified, splits, market.get("share_basis")
            ),
            "altman": altman(series, year, classified, period_end, market, currency, sic),
            "beneish": beneish(series, year, classified),
            "zmijewski": zmijewski(series, year, classified),
            "springate": springate(series, year, classified),
            "grover": grover(series, year, classified),
            "sloan": sloan(series, year, classified),
            "solvency": solvency(series, year, classified),
        }
        for key, block in (
            ("dupont_3", row["dupont"]["three_factor"]),
            ("dupont_5", row["dupont"]["five_factor"]),
            ("roic", row["roic"]),
            ("piotroski_complete", row["piotroski"] if row["piotroski"]["complete"] else {}),
            ("piotroski_any", row["piotroski"]),
            ("altman_z", row["altman"]["z"]),
            ("altman_z2", row["altman"]["z_double_prime"]),
            ("beneish", row["beneish"]),
            ("zmijewski", row["zmijewski"]),
            ("springate", row["springate"]),
            ("grover", row["grover"]),
            ("sloan_cash_flow", row["sloan"]["cash_flow"]),
            ("sloan_balance_sheet", row["sloan"]["balance_sheet"]),
            *((name, row["solvency"][name]) for name in SOLVENCY_RATIOS),
        ):
            counts.setdefault(key, 0)
            if block.get("value") is not None:
                counts[key] += 1
        rows.append(row)

    public_market = {
        k: v for k, v in market.items() if k not in ("closes", "splits", "quote")
    }
    return {
        "entity_name": fundamentals.get("entity_name"),
        "cik": fundamentals.get("cik"),
        # D'où vient ce CIK, et — quand ce n'est pas celui de
        # `company_tickers.json` — ce qui a permis de le retenir. Un score bâti
        # sur les comptes d'une entité doit nommer l'entité ; le lecteur n'a
        # pas à ouvrir le dépôt pour l'apprendre. `null` hors chemin SEC.
        "cik_source": fundamentals.get("cik_source"),
        "taxonomy": fundamentals.get("taxonomy"),
        "currency": currency,
        "balance_sheet": "classified" if classified else "unclassified",
        "issuer": {
            # Lu, absent pour de bon, ou SEC en panne (D138) : `sic: null` seul
            # ne dit pas lequel.
            "status": (issuer or {}).get("status"),
            "reason": (issuer or {}).get("reason"),
            "sic": sic,
            "sic_description": (issuer or {}).get("sic_description"),
        },
        "market_data": public_market,
        "notice": (
            "Scores de la littérature, pas des verdicts. Les seuils sont des "
            "références publiées ; aucune conclusion n'en est tirée ici."
        ),
        "ratios_unit": "fraction (0.25 = 25 %)",
        "definitions": DEFINITIONS,
        "input_tags": _tag_ranges(series),
        # D33 : la règle et sa précision mesurée, pour lire `reconstructed_inputs`.
        "liabilities_reconstruction": {
            k: v for k, v in (fundamentals.get("liabilities_reconstructed") or {}).items()
            if k not in ("series", "withheld")
        } or None,
        "years": rows,
        # `scores_computed` compte les exercices où chaque score a une valeur,
        # sur TOUS les exercices disponibles — même quand `years` coupe la
        # liste servie.
        "coverage": {
            "years_available": len(rows),
            "years_served": len(rows),
            "scores_computed": counts,
        },
    }
