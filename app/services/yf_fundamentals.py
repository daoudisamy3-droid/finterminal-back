"""Séries annuelles de fondamentaux SANS la SEC — états normalisés de Yahoo.

Ce module est le **normalizer** qui permet à `/fundamentals/long` de répondre
sur une cotation qui n'a aucun dépôt SEC (`ASML.AS`, `7203.T`, `RIO.L`…). Il
rend exactement la forme de `xbrl_facts.extract_fundamentals` — mêmes 37 clés
de concepts, même `{unit, period_type, series}`, même bloc `coverage` — parce
que trois familles lisent ce payload (`/quality`, et demain les blocs de
valorisation). Une seconde forme les aurait obligés à connaître leur source.

Il est **pur** : il reçoit les trois états déjà aplatis par `YFinanceService`
(`{libellé de ligne: {date: valeur}}`) plus `.info`, et ne fait aucun appel.

---
CE QUE LA MESURE AUTORISE, ET CE QU'ELLE INTERDIT (2026-09-18, 48 cotations)
---------------------------------------------------------------------------

**Profondeur : 4 à 5 exercices, jamais vingt.** Mesuré sur les 31 cotations
locales du panel : `income_stmt` rend 4 colonnes chez 8 émetteurs et 5 chez 23,
`balance_sheet` 4 ou 5, `cashflow` 4 ou 5. C'est la limite dure de la source et
elle est SERVIE (`coverage.years_min/years_max`, `coverage.depth`). Elle
interdit tout percentile et toute bande de multiples : une distribution de
quatre points n'est pas une distribution — le dépôt refuse déjà un quartile sur
quatre exercices côté XBRL (`docs/relative-valuation.md`, cas WMT).

**Le vocabulaire de Yahoo est STANDARDISÉ, et c'est ce qui rend le mapping
possible.** Vingt lignes du compte de résultat, seize du bilan et neuf du
tableau de flux sont présentes sur **48/48** cotations du panel — là où XBRL
demande une chaîne de tags par concept et un arbitrage par émetteur. Les
chaînes ci-dessous sont donc courtes, et chacune est ordonnée par la même
**priorité sémantique** qu'`xbrl_facts` : le total explicite avant ses
composantes, et le premier libellé présent gagne.

**LE PIÈGE DE SIGNE, et il est silencieux.** Yahoo sert les SORTIES de
trésorerie en NÉGATIF (`Capital Expenditure` −12 715 M$ chez AAPL,
`Cash Dividends Paid` −15 421, `Repurchase Of Capital Stock` −90 711) quand la
convention XBRL du dépôt est POSITIVE (`PaymentsToAcquire…`, `PaymentsOfDividends`).
Les consommateurs calculent `flux libre = flux d'exploitation − capex` : sans
retournement, le flux libre d'Apple sortirait à 124 197 M$ au lieu de 98 767 —
un chiffre plausible, plus grand que le vrai, et rien pour le dire. Le signe
est donc porté par le mapping (`flip=True`), mesuré ligne par ligne, jamais
deviné.

**QUATRE LIGNES DE YAHOO SONT ÉCARTÉES, chacune sur une mesure :**

- **`Free Cash Flow`** (48/48) — c'est un calcul de Yahoo, pas une ligne
  publiée. Le dépôt calcule `operating_cash_flow − capex` lui-même et doit
  garder une seule définition du flux libre.
- **`Share Issued`** (48/48) pour `shares_outstanding_end` — ce sont les
  actions ÉMISES, autodétention comprise : Toyota en porte 15 794 987 460 au
  2026-03-31 quand ses actions en circulation sont 13 033 384 474, soit
  **+21,2 %** (l'écart est exactement `Treasury Shares Number`). Deux
  grandeurs, pas un repli. Seul `Ordinary Shares Number` entre, et il recoupe
  le chemin SEC au millier près (13 048 929 774 contre 13 048 930 000 servis
  par `ifrs-full/NumberOfSharesOutstanding` sur l'exercice 2025).
- **`Total Tax Payable`** (45/48) pour `income_taxes_payable` — plus large que
  l'impôt courant à payer (il englobe le différé). Seul `Income Tax Payable`
  (18/48) entre, et les 30 autres sortent en `null` honnête : même arbitrage
  que le refus d'`InterestExpenseDebt` côté XBRL.
- **`Current Debt And Capital Lease Obligation`** (46/48) pour `debt_current` —
  il agrège la dette courante et les loyers financiers. Seul `Current Debt`
  (44/48) entre.

**TROIS CONCEPTS RESTENT VIDES, et ne doivent pas être « réparés ».**
`long_term_debt_current` et `short_term_borrowings` sont les COMPOSANTES de
`debt_current` : Yahoo ne publie pas la décomposition, et le dépôt interdit d'y
substituer une somme (les trois se recouvrent chez 22,5 % des émetteurs qui les
portent — `CLAUDE.md`, « la dette courante tient en TROIS concepts »).
`shares_outstanding_basic` reçoit la moyenne de base, qui existe ; c'est
`share_issuance_proceeds` qui dépend d'une ligne à 28/48 seulement.

**LE ZÉRO DE YAHOO N'EST PAS TOUJOURS UNE MESURE.** `Repurchase Of Capital
Stock` vaut exactement `0.0` chez RIO.L, 2330.TW et VALE3.SA. Un émetteur qui
ne rachète pas et un émetteur dont la ligne n'est pas publiée y sont
**indiscernables**, là où XBRL rend l'un absent et l'autre à zéro. Le zéro est
relayé tel quel — c'est ce que la source dit — et l'ambiguïté est NOMMÉE dans
`coverage.notes` plutôt que tranchée par nous.

**Aucun `filed`, aucun `form`, et ça se voit.** Yahoo ne date pas la
publication et ne nomme pas le document. Chaque point porte donc `filed: null`
et `form: null` : les deux déduplications d'`xbrl_facts` (par `filed` le plus
récent, puis par priorité sémantique) n'ont pas d'objet ici puisque Yahoo sert
déjà une valeur par exercice. Conséquence à connaître : un retraitement
postérieur est invisible, et `/quality` ne peut pas savoir si l'émetteur dépose
un 10-K — d'où le statut explicite du bloc de marché (cf. `app/services/quality.py`).

**La devise est celle de PUBLICATION, servie par la source.**
`info["financialCurrency"]` est l'homologue exact de la devise de présentation
XBRL, et il DIVERGE de la devise de cotation sur **25 des 46 cotations
mesurées** — dont **13 par la seule SOUS-UNITÉ** (GBp/GBP chez TSCO.L, BARC.L,
GSK.L…, ZAc/ZAR chez SOL.JO, ILA/ILS chez LUMI.TA). Les deux sont servies
(`reporting_currency`, `quote_currency`) et **rien n'est jamais converti** :
un montant converti ressemble trait pour trait à un montant publié.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from app.services.xbrl_facts import CONCEPTS, debt_maturity_block, fiscal_year_of, unit_for

#: Étiquette de taxonomie servie par ce chemin. Ni `us-gaap` ni `ifrs-full` :
#: les états de Yahoo sont une NORMALISATION d'états publiés sous l'un ou
#: l'autre, et prétendre le contraire ferait croire qu'un tag est derrière
#: chaque chiffre. `taxonomy` et `tag_used` disent la vérité de la source.
YF_TAXONOMY = "yfinance-normalised"

#: Version de FORME du payload, **documentaire** : ce chemin ne pose aucune clé
#: de cache propre (les trois états et `.info` sont déjà cachés chacun sous la
#: sienne), donc il n'y a rien à invalider. On la bumpe pour dater un changement
#: de contrat, comme `SUMMARY_SHAPE_VERSION` côté portefeuille — et pas pour
#: faire semblant d'invalider quelque chose.
SHAPE_VERSION = "v4"  # v4 : plus de repli `Operating Revenue` (D236-2) ; v3 : `shares_end_check.status` « unverifiable » (D236-1) ; v2 : le bloc (D20-2)

#: Nature de la source, relayée dans le payload. Même franchise que
#: `yahoo_discovery.SOURCE_KIND` : ces états viennent d'un fournisseur qui
#: normalise lui-même, sans contrat public.
SOURCE_KIND = "yahoo_normalised_statements"

INCOME = "income"
BALANCE = "balance"
CASHFLOW = "cashflow"


@dataclass(frozen=True)
class YfLine:
    """Un concept du dépôt, vu par Yahoo.

    `statement` dit dans lequel des trois états chercher, `labels` est la
    chaîne ordonnée par priorité sémantique (le premier présent gagne), et
    `flip` retourne le signe quand Yahoo sert une sortie de trésorerie en
    négatif là où la convention du dépôt est positive.
    """

    statement: str
    labels: tuple[str, ...]
    flip: bool = False
    note: str | None = None


#: Couverture mesurée le 2026-09-18 sur les 48 cotations du panel, notée
#: `n/48` en commentaire. Une chaîne vide dit que Yahoo n'a pas d'équivalent
#: RETENU — jamais qu'on n'a pas cherché.
YF_LINES: dict[str, YfLine] = {
    # --- compte de résultat -------------------------------------------------
    # 48/48 en septembre ; 0 sur 60 le 2026-12-20 (D236). `Operating Revenue`
    # n'est PAS un repli : 84,75 % de concordance avec le chiffre déposé à la
    # SEC sur 223 exercices (Visa +29 %, Philip Morris +131 %, D236-2).
    "revenues": YfLine(INCOME, ("Total Revenue",)),
    # Part du groupe d'abord, consolidé en repli : même hiérarchie que
    # `xbrl_facts` (`ProfitLossAttributableToOwnersOfParent` avant `ProfitLoss`).
    "net_income": YfLine(
        INCOME,
        (
            "Net Income Common Stockholders",
            "Net Income",
            "Net Income Including Noncontrolling Interests",
        ),
    ),  # 48/48
    "operating_income": YfLine(
        INCOME, ("Operating Income", "Total Operating Income As Reported")
    ),  # 42/48 — les banques n'en ont pas, null honnête
    "gross_profit": YfLine(INCOME, ("Gross Profit",)),  # 42/48
    "pretax_income": YfLine(INCOME, ("Pretax Income",)),  # 48/48
    "income_tax": YfLine(INCOME, ("Tax Provision",)),  # 48/48
    "interest_expense": YfLine(INCOME, ("Interest Expense",)),  # 48/48
    "sga": YfLine(INCOME, ("Selling General And Administration",)),  # 47/48
    "research_and_development": YfLine(INCOME, ("Research And Development",)),  # 25/48
    "shares_outstanding_basic": YfLine(INCOME, ("Basic Average Shares",)),  # 48/48
    "shares_outstanding_diluted": YfLine(INCOME, ("Diluted Average Shares",)),  # 48/48
    "eps_diluted": YfLine(INCOME, ("Diluted EPS",)),  # 48/48
    # --- bilan --------------------------------------------------------------
    "assets": YfLine(BALANCE, ("Total Assets",)),  # 48/48
    # 48/48 chez Yahoo, là où le tag XBRL `Liabilities` manque chez EOG, KO et
    # INTC : ce chemin sert donc un passif total à des émetteurs que le chemin
    # SEC laisse sans Altman Z″.
    "liabilities": YfLine(BALANCE, ("Total Liabilities Net Minority Interest",)),
    "stockholders_equity": YfLine(
        BALANCE, ("Stockholders Equity", "Total Equity Gross Minority Interest")
    ),  # 48/48
    "cash_and_equivalents": YfLine(
        BALANCE,
        ("Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"),
    ),  # 48/48
    "assets_current": YfLine(BALANCE, ("Current Assets",)),  # 42/48
    "liabilities_current": YfLine(BALANCE, ("Current Liabilities",)),  # 42/48
    "long_term_debt": YfLine(
        BALANCE, ("Long Term Debt", "Long Term Debt And Capital Lease Obligation")
    ),  # 44/48
    "debt_current": YfLine(BALANCE, ("Current Debt",)),  # 44/48
    # Les deux COMPOSANTES de la dette courante : Yahoo ne les publie pas
    # séparément. Vide, et surtout jamais reconstruites par soustraction.
    "long_term_debt_current": YfLine(BALANCE, ()),
    "short_term_borrowings": YfLine(BALANCE, ()),
    "goodwill": YfLine(BALANCE, ("Goodwill",)),  # 44/48
    "inventory": YfLine(BALANCE, ("Inventory",)),  # 39/48
    "accounts_receivable": YfLine(BALANCE, ("Accounts Receivable", "Receivables")),  # 44/48
    "accounts_payable": YfLine(BALANCE, ("Accounts Payable", "Payables")),  # 44/48
    "retained_earnings": YfLine(BALANCE, ("Retained Earnings",)),  # 47/48
    "ppe_net": YfLine(BALANCE, ("Net PPE",)),  # 48/48
    "income_taxes_payable": YfLine(BALANCE, ("Income Tax Payable",)),  # 18/48
    "shares_outstanding_end": YfLine(BALANCE, ("Ordinary Shares Number",)),  # 48/48
    # --- tableau de flux ----------------------------------------------------
    "operating_cash_flow": YfLine(
        CASHFLOW, ("Operating Cash Flow", "Cash Flow From Continuing Operating Activities")
    ),  # 48/48
    "capex": YfLine(
        CASHFLOW, ("Capital Expenditure", "Purchase Of PPE"), flip=True
    ),  # 48/48 — servi en négatif par Yahoo
    "depreciation_amortization": YfLine(
        CASHFLOW,
        (
            "Depreciation And Amortization",
            "Depreciation Amortization Depletion",
            "Depreciation",
        ),
    ),  # 47/48
    "share_based_compensation": YfLine(CASHFLOW, ("Stock Based Compensation",)),  # 24/48
    "dividends_paid": YfLine(
        CASHFLOW, ("Cash Dividends Paid", "Common Stock Dividend Paid"), flip=True
    ),  # 45/48
    "share_repurchases": YfLine(
        CASHFLOW,
        ("Repurchase Of Capital Stock", "Common Stock Payments"),
        flip=True,
        note="zero_may_be_undisclosed",
    ),  # 39/48
    "share_issuance_proceeds": YfLine(
        CASHFLOW, ("Issuance Of Capital Stock", "Common Stock Issuance")
    ),  # 28/48
}

#: Sous-unités monétaires servies par Yahoo comme devise de COTATION, et leur
#: unité principale. Repris de `total_return` plutôt que recopiés : une seconde
#: liste divergerait. Ici la correspondance sert uniquement à DIRE que l'écart
#: de devise n'est pas un écart de change ; c'est `app/services/currency.py`
#: qui applique le facteur, sur demande explicite de l'appelant.
from app.services.total_return import (  # noqa: E402
    MINOR_UNIT_CURRENCIES,
    MINOR_UNIT_PARENT,
)


@dataclass
class _Tally:
    labels_missing: list[str] = field(default_factory=list)
    zeros_ambiguous: list[str] = field(default_factory=list)


def _to_float(value: Any) -> float | None:
    """Float, ou `None` — un NaN pandas, une chaîne vide et un `None` sont un trou."""
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out:  # NaN
        return None
    return out


def _series_for(
    statements: dict[str, dict[str, Any]], line: YfLine, tally: _Tally, name: str
) -> tuple[list[dict[str, Any]], str | None]:
    """Série d'un concept, du plus récent au plus ancien. Vide si rien ne colle."""
    rows = statements.get(line.statement) or {}
    label_used: str | None = None
    values: dict[str, Any] = {}
    for label in line.labels:
        candidate = rows.get(label)
        if not isinstance(candidate, dict):
            continue
        kept = {
            when: _to_float(raw)
            for when, raw in candidate.items()
            if _to_float(raw) is not None
        }
        if kept:
            label_used = label
            values = kept
            break
    if label_used is None:
        if line.labels:
            tally.labels_missing.append(name)
        return [], None

    out: list[dict[str, Any]] = []
    for when, value in values.items():
        year = fiscal_year_of(when)
        if year is None:
            continue
        if line.flip:
            value = -value
        if value == 0 and line.note == "zero_may_be_undisclosed":
            if name not in tally.zeros_ambiguous:
                tally.zeros_ambiguous.append(name)
        out.append(
            {
                "year": year,
                "value": value,
                "end": str(when)[:10],
                # Yahoo ne date pas la publication et ne nomme pas le document.
                # `null` plutôt qu'une invention : `/quality` lit `form` pour
                # savoir s'il peut croiser un prix.
                "filed": None,
                "form": None,
                "tag_used": label_used,
                "taxonomy": YF_TAXONOMY,
            }
        )
    # Un exercice par année : si Yahoo en sert deux (changement de clôture), on
    # garde la fin la plus tardive — c'est l'exercice le plus récent de l'année.
    best: dict[int, dict[str, Any]] = {}
    for row in out:
        held = best.get(row["year"])
        if held is None or row["end"] > held["end"]:
            best[row["year"]] = row
    return sorted(best.values(), key=lambda r: r["year"], reverse=True), label_used


def currency_basis(quote: str | None, reporting: str | None) -> dict[str, Any]:
    """Comment la devise de cotation se rapporte à la devise de publication.

    Quatre cas, et ils ne se traitent pas de la même façon en aval :

    - `same` — rien à faire.
    - `minor_unit` — MÊME devise, unité différente (GBp/GBP). Ce n'est pas un
      change : un facteur 100 suffit, et il est nommé. Mesuré sur 13 cotations
      du panel ; sans lui, tout multiple serait faux d'un facteur 100.
    - `fx_needed` — deux devises distinctes. Il faudrait un taux DATÉ par
      exercice, que ce module n'a pas et n'inventera pas. La paire est nommée
      pour que l'appelant sache exactement ce qui manque.
    - `unknown` — la source ne dit pas l'une des deux.
    """
    if not quote or not reporting:
        return {"relation": "unknown", "factor": None, "fx_pair_needed": None}
    if quote == reporting:
        return {"relation": "same", "factor": 1, "fx_pair_needed": None}
    parent = MINOR_UNIT_PARENT.get(quote)
    if parent and parent == reporting:
        return {"relation": "minor_unit", "factor": 100, "fx_pair_needed": None}
    return {
        "relation": "fx_needed",
        "factor": None,
        "fx_pair_needed": f"{quote}/{reporting}",
    }


#: Concept dont la BASE peut changer d'un nombre d'actions à l'autre chez Yahoo.
SHARES_END = "shares_outstanding_end"
SHARES_AVG = "shares_outstanding_diluted"

#: Bande du rapport `moyenne diluée / fin d'exercice`, fixée AVANT la lecture du
#: panel neuf (`docs/phase0/actions-fin-exercice-regle.md` §1) : 32 cotations
#: neuves, 0 série saine retirée, gardées de 0,993 à 1,075 ; les défauts de base
#: sont à 1,138 (Samsung préférentielle), 0,68 (Prosus), 0,54 (Bombardier B),
#: 0,50 (Brown-Forman) et plus loin (Berkshire B : 1 / 1 500).
SHARES_END_BAND = (0.9, 1.1)


def withhold_shares_end(concepts: dict[str, Any]) -> dict[str, Any] | None:
    """Retire la série de fin d'exercice dont la base n'est pas celle de la cotation.

    Sur le chemin Yahoo, `Ordinary Shares Number` peut compter une AUTRE classe
    que celle cotée (BRK-B : classe A, ×1 500 ; Brown-Forman : doublé trois ans
    sur quatre ; Samsung préférentielle : ordinaires seules) tandis que la
    moyenne diluée est dans la base de la cotation. Un cours multiplié par ce
    nombre est faux sans qu'aucun test ne le voie. La règle, par SYMBOLE et non
    par exercice (à 0,5 pile, Petrobras et Brown-Forman avaient des exercices
    des deux côtés d'une borne) : **un seul rapport hors de la bande retire
    toute la série**, jamais redressée, jamais remplacée par la moyenne.

    Un exercice sans moyenne diluée n'est pas contrôlé et ne retire rien, tant
    qu'un autre exercice l'est. **Quand AUCUN ne l'est, la série est retirée
    aussi** (`status: "unverifiable"`) : mesuré le 2026-12-20 (D236-1,
    `docs/phase0/actions-sans-temoin.md`), Yahoo ne sert plus la moyenne diluée
    sur 0 des 33 cotations du panel de D20-1, et la règle laissait passer sans
    rien dire les trois qu'elle retirait (`BBD-B.TO` servait +88,6 % d'actions
    en 2025 au Piotroski). Rend `None` seulement quand il n'y a pas de série de
    fin d'exercice ; sinon le bloc `coverage.shares_end_check`, qui porte
    toutes les valeurs servies par Yahoo pour qu'on puisse le contester. Prix
    assumé : tant que la moyenne manque, aucune cotation hors US n'a de nombre
    d'actions de fin d'exercice. Prix assumé aussi : une émission de plus de 10 %
    tard dans l'exercice serait retirée à tort l'année même (aucune sur 32
    cotations) ; `BBD-B.TO` 2025 (0,54, sans exercice suivant pour trancher) est
    retiré sans preuve que ce soit un changement de base.
    """
    end = {r["year"]: r for r in (concepts.get(SHARES_END) or {}).get("series") or []}
    avg = {r["year"]: r for r in (concepts.get(SHARES_AVG) or {}).get("series") or []}
    low, high = SHARES_END_BAND
    rows: list[dict[str, Any]] = []
    for year in sorted(end, reverse=True):
        a, e = avg.get(year), end[year]
        if a is None or not (a["value"] > 0 and e["value"] > 0):
            continue
        ratio = a["value"] / e["value"]
        rows.append(
            {
                "year": year,
                "end": e["end"],
                "shares_outstanding_end": e["value"],
                "shares_outstanding_diluted": a["value"],
                "ratio": ratio,
                "outside_band": not (low <= ratio <= high),
            }
        )
    if not rows:
        if not end:
            return None
        concepts[SHARES_END]["series"] = []
        return {
            "status": "unverifiable",
            "band": [low, high],
            "ratio_definition": "shares_outstanding_diluted / shares_outstanding_end",
            "rows": [],
            "withheld_values": [
                {"year": y, "end": end[y]["end"], "shares_outstanding_end": end[y]["value"]}
                for y in sorted(end, reverse=True)
            ],
            "reason": (
                "aucun exercice n'a de moyenne diluée pour vérifier que le nombre "
                "de fin d'exercice est dans la base de la cotation : la série est "
                "retirée, jamais servie sans contrôle"
            ),
        }
    withheld = any(r["outside_band"] for r in rows)
    if withheld:
        concepts[SHARES_END]["series"] = []
    return {
        "status": "withheld" if withheld else "served",
        "band": [low, high],
        "ratio_definition": "shares_outstanding_diluted / shares_outstanding_end",
        "rows": rows,
        "reason": (
            "le nombre d'actions de fin d'exercice servi par Yahoo n'est pas "
            "dans la base de la cotation : toute la série est retirée, jamais "
            "redressée"
            if withheld
            else None
        ),
    }


#: Ligne de Yahoo qui ressemble au chiffre d'affaires sans l'être (D236-2) :
#: seulement nommée dans la note quand `revenues` est vide.
OPERATING_REVENUE = "Operating Revenue"
TOTAL_REVENUE = "Total Revenue"


def _has_values(line: Any) -> bool:
    return isinstance(line, dict) and any(
        v is not None and not (isinstance(v, float) and math.isnan(v)) for v in line.values()
    )


#: Lignes du compte de résultat que Yahoo rend VIDES depuis décembre 2026 (D236 :
#: les six sur `EOG`, `RIO`, `AIXA.DE`, aucune moyenne diluée sur 33 cotations ;
#: `Total Revenue` sur 0 titre sur 60 à D236-2), alors qu'elles étaient servies
#: en novembre (`Total Revenue` 12 titres sur 12 au gel du 2026-11-23).
#: `/fundamentals` relaie les états tels quels : sans ce nom, l'écran affichait
#: une ligne vide sans raison (D236-3).
WATCHED_INCOME_LINES = (
    "Total Revenue",
    "EBITDA",
    "Basic EPS",
    "Diluted EPS",
    "Basic Average Shares",
    "Diluted Average Shares",
)

ABSENT_LINES_NOTE = (
    "Lignes absentes de la réponse de Yahoo, ou nulles sur toutes les périodes. "
    "Le 2026-12-20, Yahoo ne servait ces six lignes sur aucun titre relu (D236). "
    "`Operating Revenue` et `Normalized EBITDA`, quand ils sont servis, sont "
    "d'autres grandeurs et ne les remplacent pas (D236-2)."
)


def absent_income_lines(income: dict[str, Any] | None) -> list[str]:
    """Les lignes surveillées sans aucune valeur ; un `0` est une valeur."""
    income = income if isinstance(income, dict) else {}
    return [line for line in WATCHED_INCOME_LINES if not _has_values(income.get(line))]


def build_fundamentals_long(
    income: dict[str, Any] | None,
    balance: dict[str, Any] | None,
    cashflow: dict[str, Any] | None,
    info: dict[str, Any] | None,
) -> dict[str, Any]:
    """Payload `/fundamentals/long` depuis les trois états annuels de Yahoo.

    Même forme que `xbrl_facts.extract_fundamentals`, plus quatre clés qui
    disent la provenance et la devise : `source_kind`, `reporting_currency`,
    `quote_currency`, `currency_basis`. Rend un payload VIDE (aucun concept
    servi) plutôt que de lever : c'est l'appelant qui décide si le vide vaut un
    404, comme partout ailleurs dans le dépôt.
    """
    statements = {
        INCOME: income if isinstance(income, dict) else {},
        BALANCE: balance if isinstance(balance, dict) else {},
        CASHFLOW: cashflow if isinstance(cashflow, dict) else {},
    }
    meta = info if isinstance(info, dict) else {}
    reporting = meta.get("financialCurrency") or None
    quote = meta.get("currency") or None

    tally = _Tally()
    concepts: dict[str, Any] = {}
    missing: list[str] = []
    years: list[int] = []
    no_yahoo_equivalent: list[str] = []

    for name, concept in CONCEPTS.items():
        line = YF_LINES.get(name)
        if line is None or not line.labels:
            no_yahoo_equivalent.append(name)
            series: list[dict[str, Any]] = []
        else:
            series, _ = _series_for(statements, line, tally, name)
        concepts[name] = {
            "unit": unit_for(concept.kind, reporting),
            "period_type": concept.period_type,
            "series": series,
        }

    shares_end_check = withhold_shares_end(concepts)
    for name, block in concepts.items():
        series = block["series"]
        if series:
            years.extend(row["year"] for row in series)
        else:
            missing.append(name)

    notes: list[str] = []
    if tally.zeros_ambiguous:
        notes.append(
            "Yahoo sert `0` là où un émetteur n'a rien publié : sur "
            + ", ".join(sorted(tally.zeros_ambiguous))
            + ", un zéro ne se distingue pas d'une ligne absente."
        )
    if no_yahoo_equivalent:
        notes.append(
            "Aucun équivalent retenu chez Yahoo pour "
            + ", ".join(sorted(no_yahoo_equivalent))
            + " — composantes que le dépôt interdit de reconstruire par somme."
        )
    if not concepts["revenues"]["series"] and _has_values(statements[INCOME].get(OPERATING_REVENUE)):
        notes.append(
            "Le chiffre d'affaires (`revenues`) est vide : la source ne sert pas "
            "`Total Revenue`, et `Operating Revenue`, qu'elle sert, n'est pas le "
            "chiffre publié (84,75 % de concordance avec les comptes déposés à la "
            "SEC sur 223 exercices ; Visa +29 %, Philip Morris +131 %). Il n'est "
            "jamais servi à sa place."
        )
    # D236-5 : `revenues` avait sa raison, `eps_diluted` n'en avait AUCUNE.
    # Mesuré le 2026-12-21 sur `AIXA.DE` : `coverage.missing_concepts` le
    # NOMMAIT bien, mais `notes` n'en disait pas la cause — un lecteur voyait
    # le BPA vide sans savoir si le dépôt avait renoncé à le lire, si
    # l'émetteur ne le publiait pas, ou si la source avait cessé de le
    # servir. Nommer sans expliquer est à mi-chemin du silence que D236-3 a
    # fermé côté `/fundamentals` : le même trou, un étage plus haut.
    gone = [
        label
        for label in absent_income_lines(statements[INCOME])
        if label != TOTAL_REVENUE
    ]
    fallen = sorted(
        name
        for name in missing
        if (YF_LINES.get(name) or YfLine(INCOME, ())).statement == INCOME
        and any(label in gone for label in (YF_LINES.get(name) or YfLine(INCOME, ())).labels)
    )
    if fallen:
        notes.append(
            "Vides parce que la source ne sert plus la ligne qu'ils lisent : "
            + ", ".join(f"`{name}`" for name in fallen)
            + " — "
            + ", ".join(
                f"`{label}`"
                for label in sorted(
                    {
                        label
                        for name in fallen
                        for label in YF_LINES[name].labels
                        if label in gone
                    }
                )
            )
            + " absente(s) de la réponse de Yahoo. Rien n'est mis à la place "
            "(D236-2 : `Operating Revenue` et `Normalized EBITDA` sont d'autres "
            "grandeurs). Ces lignes sont relues chaque soir et une disparition "
            "nouvelle réveille le surveillant (D236-5)."
        )
    if shares_end_check and shares_end_check["status"] in ("withheld", "unverifiable"):
        why = (
            "il ne rejoint pas la moyenne diluée de la cotation"
            if shares_end_check["status"] == "withheld"
            else "la source ne sert aucune moyenne diluée pour le vérifier"
        )
        notes.append(
            "Le nombre d'actions de fin d'exercice (`shares_outstanding_end`) est "
            f"retiré : {why} (voir `shares_end_check`). Le critère Piotroski "
            "« n'a pas émis d'actions » ne peut pas être évalué sur ce titre."
        )
    depth = (max(years) - min(years) + 1) if years else 0
    if depth and depth <= 6:
        notes.append(
            f"Profondeur de {depth} exercices : assez pour un ratio ou une "
            "croissance, pas pour un percentile ni une bande de multiples."
        )

    return {
        "entity_name": meta.get("longName") or meta.get("shortName"),
        "cik": None,
        "taxonomy": YF_TAXONOMY,
        "taxonomies_used": [YF_TAXONOMY],
        "shape_version": SHAPE_VERSION,
        "currency": reporting,
        "source_kind": SOURCE_KIND,
        "reporting_currency": reporting,
        "quote_currency": quote,
        "currency_basis": currency_basis(quote, reporting),
        "concepts": concepts,
        # Aucun état Yahoo ne porte la ventilation par année (R65).
        "debt_maturities": debt_maturity_block("source_without_schedule"),
        "coverage": {
            "concepts_requested": len(CONCEPTS),
            "concepts_with_data": len(CONCEPTS) - len(missing),
            "missing_concepts": missing,
            "years_min": min(years) if years else None,
            "years_max": max(years) if years else None,
            "depth": depth,
            # Les deux compteurs d'écarts d'`xbrl_facts` n'ont pas d'objet ici :
            # Yahoo ne sert qu'une devise et qu'une unité par état. Servis à
            # zéro plutôt qu'absents, pour que la forme reste la même.
            "unit_mismatched": 0,
            "currency_mismatched": 0,
            "other_currencies": [],
            "shares_end_check": shares_end_check,
            "notes": notes,
        },
    }


def has_series(payload: dict[str, Any] | None) -> bool:
    """Vrai si au moins un concept porte un point. Sert à trancher le 404."""
    concepts = ((payload or {}).get("concepts") or {}).values()
    return any((block or {}).get("series") for block in concepts)
