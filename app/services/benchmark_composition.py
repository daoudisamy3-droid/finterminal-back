"""La composition d'ISDW, et l'écart sectoriel du portefeuille contre elle.

Module stdlib pur. Il ne fait AUCUN appel réseau : il reçoit le relevé brut de
`YFinanceService.get_funds_data` d'un côté, le bloc `totals.sector_exposure`
que `/portfolio/summary` sert déjà de l'autre, et met les deux en forme.

Mesures : `docs/phase0/benchmark-isdw-composition.md` (2026-10-04).
Décisions : `docs/benchmark-isdw-composition.md`.

## Deux panneaux, UNE source, et le même benchmark que `/portfolio/benchmark`

Le symbole, la devise et le libellé viennent de `PORTFOLIO_BENCHMARK`
(`app/config_portfolio.py`), édité par PR. Aucun second chemin n'est ouvert :
ISDW est DÉJÀ le benchmark du dépôt, et deux endroits qui déclareraient « le
benchmark » finiraient par en déclarer deux.

## L'ARBITRAGE CENTRAL : deux nomenclatures sectorielles, une table EXPLICITE

Le fonds est classé par Yahoo (11 clés snake_case anglaises) ; le portefeuille
par `universe.sector`, qui est du **GICS niveau 1** (11 libellés capitalisés).
La correspondance est une bijection 11↔11, écrite ci-dessous à la main.

**Pourquoi pas une normalisation de chaînes.** Une règle « minuscules,
souligné → espace » ne rapproche correctement que **4 paires sur 11**, et rate
les 7 autres de trois façons distinctes :

    technology          !=  information technology   (un mot de PLUS côté GICS)
    basic_materials     !=  materials                (un mot de MOINS)
    financial_services  !=  financials               (un mot de MOINS)
    consumer_cyclical   !=  consumer discretionary   (synonyme, 1 mot commun)
    consumer_defensive  !=  consumer staples         (synonyme, 1 mot commun)
    realestate          !=  real estate              (césure absente)
    healthcare          !=  health care              (césure absente)

Une heuristique qui réussit quatre fois sur onze est **pire qu'aucune** : les
sept poids ratés tombent hors du total, l'écart sectoriel somme quand même
presque à zéro, et il se lit donc comme juste. Un test rejoue l'heuristique et
épingle les sept paires qu'elle rate.

**Ce que la table N'EST PAS.** Elle rapproche des LIBELLÉS, pas des
CONSTITUANTS. Yahoo et GICS ne classent pas chaque société identiquement, et
aucune mesure du dépôt ne quantifie ce désaccord — il faudrait la liste
complète des constituants d'ISDW classés dans les deux référentiels, quand
`top_holdings` n'en sert que 10, soit 36,43 % du fonds. L'écart servi est donc
un écart entre deux classifications, et `caveats` le dit.

## Un secteur non rapproché ne s'additionne pas : il se NOMME

Trois postes distincts, aucun jeté en silence :

1. une clé amont inconnue (Yahoo renomme ou ajoute un secteur) va dans
   `unmapped.benchmark_sector_keys`, avec son poids, et `gap_sum_closes`
   tombe à `false` ;
2. une ligne de portefeuille **sans secteur connu** va dans
   `portfolio_unknown_sector`, hors des onze — jamais répartie au prorata, ce
   qui inventerait une exposition, jamais retirée du total, ce qui gonflerait
   toutes les autres parts (`docs/sector-exposure.md` §4) ;
3. un secteur que le portefeuille NE DÉTIENT PAS reste une ligne d'écart à
   `0.0`, parce que le dénominateur est connu et qu'aucun euro ne s'y trouve.

Le point 3 est l'écart assumé avec `by_sector` de `/summary`, qui n'énumère que
les secteurs présents. Là-bas on décrit UNE répartition, et « un secteur absent
n'est jamais un secteur vide ». Ici on compare DEUX répartitions : un secteur
du benchmark que le portefeuille ne détient pas a un écart parfaitement défini,
et c'est la seule lecture qui fait fermer la somme.

## La somme n'est PAS 1,0000, et le MÉCANISME a été mesuré (D284)

`sector_weightings` sommait à **`1.000000004`** le jour de la première mesure
— `healthcare` à `0.122600004`, signature d'un `float32` élargi en amont — et
`WEIGHT_SUM_TOLERANCE` avait été posée à `1e-6`, 250 fois cet écart. **C'était
un tirage chanceux pris pour une propriété de la source.**

Mesuré le 2026-12-25 sur huit fonds (`docs/phase0/d284-tolerance-poids.md`) :

    ISDW.L  -9,999e-05    IWDA.AS -1,000e-04    VWCE.DE +2,0e-09
    SPY     -9,998e-05    VTI     +6,0e-09      EUNL.DE -1,000e-04
    ISAC.L  -1,000e-04    QQQ     +1,000e-04

L'explication écrite dans la dette — « poids arrondis à quatre décimales, donc
erreur cumulée jusqu'à 5,5e-04 » — est **démentie** : les flottants servis
portent 8 à 11 décimales, ce qui borne l'arrondi à 5,5e-11…5,5e-08, mille à dix
millions de fois trop peu. Le vrai mécanisme est ailleurs et il est net :
**Yahoo publie des POURCENTAGES AU CENTIÈME**, donc chaque poids est un multiple
de `1e-4` — **88 sur 88 vérifiés, 0 exception** — et la somme de onze multiples
de `1e-4` ne tombe pas sur 100,00 % mais sur 99,99 % ou 100,01 %. L'écart est un
nombre **entier** de quanta (`-1`, `0`, `+1` observés), jamais une accumulation
de bruit ; le reste au-delà des quanta vaut au pire `2,1e-08`, le `float32`.

## UNE tolérance faisait TROIS métiers — c'est pourquoi il y en a deux (D284)

`WEIGHT_SUM_TOLERANCE` servait à la fois à juger la somme servie par Yahoo, à
vérifier une identité arithmétique que ce module calcule lui-même, et à décider
qu'une part non classée du portefeuille est « nulle ». Les trois n'ont pas la
même unité : la première est quantifiée par la source au centième de point, les
deux autres sont du flottant maison et n'ont aucune raison d'être desserrées.
L'élargir pour la première aurait laissé passer **0,03 % de portefeuille non
classé** lu comme « rien n'est non classé ». Même leçon qu'en D278, où une
constante lue des deux côtés rendait un test vert sur les deux.

## Ce que ce module REFUSE de servir, avec sa mesure

- **l'encours**, des DEUX côtés. `fund_operations` rend `220805.7` et sa
  colonne `Category Average` RÉPÈTE cette valeur — un « average de catégorie »
  exactement égal au fonds n'est pas une moyenne. `.info` rend
  `1 621 580 930.0` pour la même grandeur, irréconciliable, et se contredit
  lui-même (`totalAssets` = `1 621 580 928`).
- **les quatre multiples d'`equity_holdings`.** `Price/Earnings` = `0.03911` ;
  `1/0.03911 = 25,6` serait plausible, donc la valeur est *vraisemblablement*
  inversée en amont. *Vraisemblablement* — et c'est pourquoi on ne la sert pas.
  La servir inversée serait inventer, la servir sous son nom serait servir un
  faux.

`refused_fields` les nomme avec leur mesure : un refus muet est indiscernable
d'un oubli.

## AUCUN VERDICT

Un écart sectoriel est une coordonnée. Ni « sous-exposé », ni « à renforcer »,
ni seuil, ni couleur d'alerte. Le SIGNE porte toute l'information (positif = le
portefeuille pèse plus que le fonds) et il est expliqué dans `note` plutôt que
requalifié par un libellé que le front afficherait tel quel. Un test
paramétré verrouille l'absence de ce vocabulaire dans les deux payloads.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

from app.models.universe import SECTOR_TAXONOMY

# `v2` depuis le 2026-10-04 : `holdings_turnover` était un NOMBRE NU, sans
# unité déclarée, et devient un bloc sur le modèle de `fees`
# (`docs/phase0/benchmark-turnover-unit.md`). Un scalaire et un objet ne se
# lisent pas de la même façon : c'est exactement ce que ce champ existe pour
# signaler au front.
COMPOSITION_SHAPE_VERSION = "v2"
SECTOR_GAPS_SHAPE_VERSION = "v2"
SOURCE = "yfinance"

# Les deux référentiels, NOMMÉS dans les payloads plutôt que devinés.
GICS_TAXONOMY = SECTOR_TAXONOMY
BENCHMARK_SECTOR_TAXONOMY = "yahoo_fund_sector"
SECTOR_MAPPING_RULE = (
    "explicit_table_yahoo_fund_sector_to_gics_sector_level_1"
)

# LA TABLE. 11 clés mesurées sur `ISDW.L` le 2026-10-04 -> 11 valeurs de
# `universe.sector`. Bijection, vérifiée par test dans les deux sens.
#
# Les SEPT lignes marquées sont celles qu'un rapprochement de chaînes rate.
# Seules les quatre non marquées survivraient à une normalisation naïve.
YAHOO_TO_GICS: dict[str, str] = {
    "basic_materials": "Materials",  # heuristique: RATÉE
    "communication_services": "Communication Services",
    "consumer_cyclical": "Consumer Discretionary",  # heuristique: RATÉE
    "consumer_defensive": "Consumer Staples",  # heuristique: RATÉE
    "energy": "Energy",
    "financial_services": "Financials",  # heuristique: RATÉE
    "healthcare": "Health Care",  # heuristique: RATÉE
    "industrials": "Industrials",
    "realestate": "Real Estate",  # heuristique: RATÉE
    "technology": "Information Technology",  # heuristique: RATÉE
    "utilities": "Utilities",
}
GICS_TO_YAHOO: dict[str, str] = {v: k for k, v in YAHOO_TO_GICS.items()}
# Ordonnés, pour que l'écart sorte toujours dans le même ordre.
GICS_SECTORS: tuple[str, ...] = tuple(sorted(GICS_TO_YAHOO))

# Clés camelCase d'`asset_classes` -> snake_case. Table explicite elle aussi :
# `sector_weightings` est en snake_case et `asset_classes` en camelCase dans le
# MÊME objet amont. Deux conventions mesurées, donc deux tables, jamais une
# conversion supposée.
ASSET_CLASS_KEYS: dict[str, str] = {
    "cashPosition": "cash_position",
    "stockPosition": "stock_position",
    "bondPosition": "bond_position",
    "preferredPosition": "preferred_position",
    "convertiblePosition": "convertible_position",
    "otherPosition": "other_position",
}

#: Le pas de quantification de la source. Yahoo publie les parts sectorielles
#: en POURCENTAGES AU CENTIÈME : **88 poids sur 88 sont des multiples de 1e-4,
#: 0 exception**, mesuré le 2026-12-25 sur huit fonds.
SECTOR_WEIGHT_QUANTUM = 1e-4

#: Tolérance de la somme SERVIE PAR LA SOURCE. Trois quanta, et le calcul est
#: ici plutôt que dans un document :
#:
#:   - l'écart observé vaut **au plus UN quantum** (1,00008e-04, huit fonds sur
#:     huit, quanta `-1`, `0`, `+1`) : trois en laissent **trois fois** la marge ;
#:   - le moindre poids réellement servi vaut **9e-4** (`ISDW.L`, 0,09 %) : trois
#:     quanta restent **trois fois** en dessous, donc un secteur manquant fait
#:     toujours tomber la garantie — c'est ce qu'elle existe pour attraper ;
#:   - la borne THÉORIQUE de onze arrondis au centième vaut 5,5e-04, et elle est
#:     écartée : elle ne laisserait que 1,6 fois de marge sous ce moindre poids,
#:     et aucun fonds mesuré n'en approche. **On borne l'écart OBSERVÉ, pas
#:     l'écart concevable.**
#:
#: Le facteur 3 est un CHOIX, et il est écrit comme tel : il n'est pas le plus
#: petit nombre qui fait passer le test, il est encadré par les deux inégalités
#: ci-dessus, que `test_benchmark_composition.py` vérifie toutes les deux.
WEIGHT_SUM_TOLERANCE = 3 * SECTOR_WEIGHT_QUANTUM

#: Tolérance de ce que CE MODULE calcule lui-même : l'identité de somme des
#: écarts, et « la part non classée du portefeuille est nulle ». Du flottant
#: maison, sans quantification de source, donc inchangée à `1e-6` — la desserrer
#: avec l'autre aurait fait lire 0,03 % de portefeuille non classé comme « rien ».
#:
#: **Limite de la vérification, dite plutôt que masquée** : des DEUX emplois de
#: cette constante, seul celui de la part non classée se vérifie par un test de
#: comportement. L'identité de somme des écarts tient PAR CONSTRUCTION — ce
#: module la calcule lui-même — donc aucune entrée ne peut la faire dévier dans
#: la bande `1e-6`…`3e-4` où le desserrement se verrait. Un défi qui l'élargit
#: ne fait donc tomber aucun test, et c'est une propriété du garde-fou, pas un
#: trou de couverture : il n'attrape qu'un défaut FUTUR de cette arithmétique.
#: Écrire un test qui épingle la constante lue à cette ligne serait épingler
#: l'implémentation, c'est-à-dire refaire le défaut que ce lot corrige.
EXACTNESS_TOLERANCE = 1e-6

# LA SONDE DE LA GARDE. `sector_weightings` et PAS `description`.
#
# Mesuré sur MSFT (`docs/phase0/benchmark-isdw-composition.md` §6.2) :
# `funds_data.description` **lève au PREMIER accès et rend le
# `longBusinessSummary` de l'action à tout accès ultérieur**, dès qu'un autre
# attribut a été touché entre-temps.
#
#     description seule, en premier         -> LÈVE
#     sector_weightings PUIS description    -> description REND le résumé
#
# C'est la pire forme du faux vert : **un réessai réussit avec la mauvaise
# donnée.** Un `try/except` qui retenterait une fois — le réflexe le plus banal
# sur une source réseau — déclarerait MSFT « fonds valide avec description »,
# servirait un texte d'entreprise dans un panneau de composition d'ETF, et le
# ferait de façon INTERMITTENTE, donc imputable au réseau.
#
# `sector_weightings` lève, elle, à TOUS les accès. C'est aussi le champ dont
# l'élément « écarts sectoriels » a réellement besoin : la sonde et la donnée
# sont la même lecture, donc elles ne peuvent pas diverger.
FUND_PROBE_ATTRIBUTE = "sector_weightings"
PROBE_REJECTED_ATTRIBUTES: tuple[str, ...] = ("description",)

REASON_NOT_A_FUND = "not_a_fund"
REASON_SYMBOL_NOT_FOUND = "symbol_not_found"
REASON_SOURCE_UNAVAILABLE = "source_unavailable"
REASON_NO_SECTOR_WEIGHTINGS = "no_benchmark_sector_weightings"
REASON_NO_PORTFOLIO_EXPOSURE = "no_portfolio_sector_exposure"

# Les refus, chacun avec LA MESURE qui le justifie. Un refus sans mesure est
# indiscernable d'un oubli, et un test exige qu'ils citent tous un nombre.
REFUSED_FIELDS: dict[str, str] = {
    "net_assets": (
        "Deux témoins irréconciliables : fund_operations rend 220805.7 et sa "
        "colonne Category Average RÉPÈTE cette valeur à l'identique (elle est "
        "null sur les 2 autres lignes), ce qui en fait un artefact ; .info "
        "rend 1621580930.0 pour la même grandeur, soit un facteur 7345 qui "
        "n'est ni 1000 ni un change, et se contredit lui-même puisque "
        "totalAssets y vaut 1621580928, 2 unités de moins. Aucun encours n'est "
        "donc servi."
    ),
    "price_earnings": (
        "equity_holdings rend 0.03911, ce qui n'existe pas pour un fonds "
        "actions. 1/0.03911 = 25.6 serait plausible, donc la valeur est "
        "vraisemblablement inversée ou mal mise à l'échelle en amont — "
        "vraisemblablement, sans mesure qui le démontre. La servir inversée "
        "serait inventer ; la servir sous ce nom serait servir un faux."
    ),
    "price_book": (
        "equity_holdings rend 0.25421, même forme inexploitable que le "
        "Price/Earnings à 0.03911 ; 1/0.25421 = 3.93 serait plausible."
    ),
    "price_sales": (
        "equity_holdings rend 0.35337, même forme inexploitable que le "
        "Price/Earnings à 0.03911 ; 1/0.35337 = 2.83 serait plausible."
    ),
    "price_cashflow": (
        "equity_holdings rend 0.06201, même forme inexploitable que le "
        "Price/Earnings à 0.03911 ; 1/0.06201 = 16.1 serait plausible."
    ),
    "median_market_cap": (
        "equity_holdings rend null sur les 2 colonnes (fonds ET Category "
        "Average). Mesuré le 2026-10-04, aucune valeur à servir."
    ),
    "earnings_growth_3y": (
        "equity_holdings rend null sur les 2 colonnes (fonds ET Category "
        "Average). Mesuré le 2026-10-04, aucune valeur à servir."
    ),
    "category_average": (
        "La colonne Category Average de fund_operations et d'equity_holdings "
        "est null sur 9 des 10 lignes mesurées SUR CE FONDS, et répète "
        "exactement la valeur du fonds sur la 10e (Total Net Assets, 220805.7 "
        "des 2 côtés). Remesuré le 2026-10-04 : ce vide vient de ce fonds-ci, "
        "qui n'a AUCUNE catégorie chez Yahoo, et non de la colonne — elle est "
        "renseignée sur la ligne Annual Holdings Turnover de 12 des 15 ETF "
        "relevés (0,9461 en Large Blend). Elle reste non servie : sur ISDW.L "
        "il n'y a rien à servir, et la seule valeur qu'elle y rend est "
        "l'artefact de Total Net Assets."
    ),
}

EXPENSE_RATIO_SOURCE = (
    "yfinance.funds_data.fund_operations:Annual Report Expense Ratio"
)
EXPENSE_RATIO_UNIT = "fraction"

# Même modèle que les frais, et volontairement le MÊME mot d'unité : une
# seconde convention pour la même échelle serait un piège de plus.
# Mesures : `docs/phase0/benchmark-turnover-unit.md` (2026-10-04).
HOLDINGS_TURNOVER_SOURCE = (
    "yfinance.funds_data.fund_operations:Annual Holdings Turnover"
)
HOLDINGS_TURNOVER_UNIT = "fraction"
HOLDINGS_TURNOVER_NOTE = (
    "FRACTION : 0,3295 = 32,95 % du portefeuille du fonds renouvelé sur "
    "l'exercice. L'unité est MESURÉE sur la même ligne chez d'autres fonds, "
    "pas déduite : elle y sert des valeurs SUPÉRIEURES à 1 (6,35 sur BIL, "
    "4,35 sur BOND, 2,51 sur KMLM, et jusqu'à 1,6444 en moyenne de "
    "catégorie), donc la grandeur n'est pas une part de 1 et AUCUN invariant "
    "ne peut exiger `<= 1`. À l'autre bout, un indiciel large reste à 0,02 "
    "(VOO) — 2 % par an, ce que publie son émetteur ; la lecture en "
    "pourcentage y mettrait 0,02 %, soit un portefeuille gardé 5 000 ans. "
    "Contrairement aux frais, cette ligne n'a AUCUN jumeau en pourcentage : "
    "`.info.annualHoldingsTurnover` est absent des 15 ETF mesurés, et sur les "
    "9 fonds communs il sert la MÊME échelle (4,97 sur PTTRX)."
)

COMPOSITION_CAVEATS: tuple[str, ...] = (
    "`top_holdings` sert les 10 PREMIÈRES lignes, soit 36,43 % du fonds. Ce "
    "n'est pas sa composition : 63,57 % du portefeuille du fonds n'est pas "
    "servi, et ces 10 poids ne se normalisent JAMAIS à 100 %.",
    "Les frais sont servis en FRACTION (0,006 = 0,60 %). Le second témoin "
    "mesuré, `.info.netExpenseRatio`, vaut 0.6 — un POURCENTAGE. Les deux "
    "disent la même chose et ne s'additionnent jamais ; `fees.unit` dit "
    "laquelle des deux unités ce payload porte.",
    "Le taux de rotation est servi en FRACTION (0,3295 = 32,95 %), et cette "
    "fraction n'est PAS bornée par 1 : la même ligne amont rend 6,35 sur BIL. "
    "`holdings_turnover.unit` et `.source` disent l'unité et la ligne lue. "
    "Aucun jumeau en pourcentage n'existe pour cette ligne, contrairement aux "
    "frais.",
    "Un secteur à 0,0 est un ZÉRO SERVI, pas un trou de donnée. Il ne dit pas "
    "que le filtre du fonds exclut le secteur : le secteur est celui que Yahoo "
    "range, et `financial_services` valait 0,0 en octobre puis 0,0022 le "
    "2026-12-25 sans qu'aucune des dix premières lignes soit financière.",
    "Les poids sectoriels somment à 1,000000004 et non à 1 : `healthcare` vaut "
    "0,122600004 en amont, signature d'un float32 élargi. L'écart de 4e-9 est "
    "servi tel quel plutôt qu'arrondi en silence.",
    "Aucun encours et aucun multiple de valorisation ne sont servis. "
    "`refused_fields` nomme chaque refus avec la mesure qui le justifie.",
)

SECTOR_GAPS_CAVEATS: tuple[str, ...] = (
    "L'écart rapproche deux CLASSIFICATIONS, pas deux listes de constituants. "
    "La table de correspondance relie des LIBELLÉS (11 clés Yahoo ↔ 11 "
    "secteurs GICS niveau 1) ; Yahoo et GICS ne classent pas chaque société "
    "identiquement, et aucune mesure du dépôt ne quantifie ce désaccord — "
    "`top_holdings` n'expose que 10 constituants, soit 36,43 % du fonds.",
    "La classification du portefeuille vient de `universe.sector` "
    "(FinanceDatabase), approximée par la communauté et datée par son "
    "instantané. Elle n'alimente aucun signal ni aucun calcul de risque.",
    "Les sept secteurs que le portefeuille ne détient pas sont servis à 0,0 : "
    "le dénominateur est connu et aucun euro n'y est placé. C'est une mesure, "
    "pas une absence de mesure.",
    "La part du portefeuille SANS secteur connu est servie à part, dans "
    "`portfolio_unknown_sector`. Elle n'est jamais répartie au prorata et "
    "jamais retirée du total : c'est pourquoi la somme des écarts ne ferme pas "
    "à zéro dès qu'elle est non nulle.",
    "La somme des écarts vaut `portfolio_mapped_pct − benchmark_pct`, et le "
    "benchmark somme à 1,000000004. `gap_sum_closes` dit si l'identité tient "
    "dans la tolérance ; les trois termes sont servis pour être revérifiés.",
)

GAP_NOTE = (
    "Écart de poids sectoriel, en parts de 1. Positif = le portefeuille pèse "
    "PLUS que le fonds sur ce secteur, négatif = moins. Les onze secteurs sont "
    "énumérés, y compris ceux dont l'un des deux côtés vaut zéro. Base "
    "`current_value_eur`, la même que `weight` et `concentration` : les axes "
    "devise, ligne et secteur découpent le MÊME euro et ne s'additionnent pas."
)


def _clean_text(raw: Any) -> str | None:
    """`""` → `None`. Aucun libellé fabriqué, aucune chaîne vide servie.

    Même règle que `clean_sector` (`app/models/universe.py`) : une chaîne vide
    servie telle quelle s'afficherait comme un libellé blanc, indiscernable
    d'un champ manquant, et se concaténerait sans bruit. Mesuré sur `ISDW.L`,
    `funds_data.description` est la chaîne VIDE et `fund_overview.categoryName`
    est `null` : les deux sortent `null`.
    """
    if not isinstance(raw, str):
        return None
    return raw.strip() or None


def _as_float(raw: Any) -> float | None:
    """Un nombre, ou `None`. Jamais `0.0` par défaut.

    Un ratio de frais absent n'est pas un fonds gratuit, et un poids absent
    n'est pas un poids nul.
    """
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return None if value != value else value  # NaN n'est pas un nombre


def _skeleton(
    *, symbol: str, currency: str, name: str, as_of: datetime | None
) -> dict[str, Any]:
    """Les champs de STRUCTURE, présents même quand il n'y a rien à servir.

    Un champ qui apparaît et disparaît force le consommateur à tester sa
    présence avant sa valeur, et c'est là que naissent les `?? 0`. Même
    discipline que `points`/`sessions` dans `portfolio_benchmark`.
    """
    return {
        "shape_version": COMPOSITION_SHAPE_VERSION,
        "source": SOURCE,
        "benchmark_symbol": symbol,
        "benchmark_currency": (currency or "").upper() or None,
        "benchmark_name": name or None,
        "as_of": as_of.isoformat() if as_of is not None else None,
        "unavailable_reason": None,
        "fund_overview": {
            "family": None,
            "legal_type": None,
            "category_name": None,
            "description": None,
        },
        "top_holdings": {
            "holdings": [],
            "count": 0,
            "weight_covered": None,
            "weight_not_covered": None,
            "is_complete_portfolio": False,
            "note": (
                "Les 10 PREMIÈRES lignes du fonds, pas sa composition. "
                "`weight_covered` dit quelle part du fonds elles représentent ; "
                "ces poids ne se normalisent jamais à 100 %."
            ),
        },
        "sector_weightings": {
            "taxonomy": BENCHMARK_SECTOR_TAXONOMY,
            "weights": {},
            "count": 0,
            "sum": None,
            "sums_to_one": None,
            "sum_tolerance": WEIGHT_SUM_TOLERANCE,
            "zero_weight_sectors": [],
            "note": (
                "Référentiel Yahoo (clés snake_case anglaises), DISTINCT du "
                "`gics_sector_level_1` du portefeuille. La correspondance des "
                "deux est une table explicite, servie par "
                "`/portfolio/benchmark/sector-gaps`."
            ),
        },
        "fees": {
            "expense_ratio": None,
            "expense_ratio_pct": None,
            "unit": EXPENSE_RATIO_UNIT,
            "source": EXPENSE_RATIO_SOURCE,
            "note": (
                "FRACTION : 0,006 = 0,60 %. Le second témoin mesuré "
                "(`.info.netExpenseRatio` = 0.6) est un POURCENTAGE du même "
                "chiffre. Les deux ne s'additionnent jamais."
            ),
        },
        "asset_classes": {"weights": {}, "sum": None},
        "holdings_turnover": {
            "turnover": None,
            "turnover_pct": None,
            "unit": HOLDINGS_TURNOVER_UNIT,
            "source": HOLDINGS_TURNOVER_SOURCE,
            "note": HOLDINGS_TURNOVER_NOTE,
        },
        "refused_fields": dict(REFUSED_FIELDS),
        "caveats": list(COMPOSITION_CAVEATS),
    }


def unavailable(
    reason: str,
    *,
    symbol: str,
    currency: str,
    name: str,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Le squelette, avec sa raison. 200, jamais 404 ni 503.

    C'est le contrat déjà posé par `/portfolio/benchmark` : « un symbole de
    benchmark muet est un défaut de source, pas une ressource absente ». Ces
    deux routes sont des panneaux du MÊME sous-onglet et ne peuvent pas avoir
    deux sémantiques d'erreur.
    """
    payload = _skeleton(symbol=symbol, currency=currency, name=name, as_of=as_of)
    payload["unavailable_reason"] = reason
    return payload


def build_composition(
    raw: Mapping[str, Any],
    *,
    symbol: str,
    currency: str,
    name: str,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Le relevé `funds_data` mis en forme. Rien de calculé, rien d'inventé.

    `raw` est ce que `YFinanceService.get_funds_data` rend : les attributs
    exploitables, déjà extraits de leurs `DataFrame`, sans décision de fond.
    Toutes les décisions de fond — unité des frais, unité du taux de rotation,
    refus, `""` → `null` — sont prises ici, en un seul endroit.
    """
    payload = _skeleton(symbol=symbol, currency=currency, name=name, as_of=as_of)

    overview = raw.get("fund_overview") or {}
    payload["fund_overview"] = {
        "family": _clean_text(overview.get("family")),
        "legal_type": _clean_text(overview.get("legalType")),
        # `null` MESURÉ, pas un trou à combler avec `longName`.
        "category_name": _clean_text(overview.get("categoryName")),
        # La chaîne VIDE mesurée sort `null`.
        "description": _clean_text(raw.get("description")),
    }

    holdings: list[dict[str, Any]] = []
    for row in raw.get("top_holdings") or []:
        weight = _as_float(row.get("weight"))
        holdings.append(
            {
                # Symbole Yahoo, suffixe de place compris (`ASML.AS`) — ce
                # n'est pas un identifiant d'émetteur.
                "symbol": row.get("symbol"),
                "name": _clean_text(row.get("name")),
                "weight": weight,
                # Les DEUX unités, nommées. Le front n'a pas à multiplier par
                # 100 en espérant avoir deviné la bonne.
                "weight_pct": weight * 100 if weight is not None else None,
            }
        )
    if holdings:
        covered = sum(h["weight"] for h in holdings if h["weight"] is not None)
        payload["top_holdings"].update(
            {
                "holdings": holdings,
                "count": len(holdings),
                "weight_covered": covered,
                "weight_not_covered": 1.0 - covered,
                # Mesuré : 36,43 %. Jamais `true` sur dix lignes, et le champ
                # existe pour que personne n'ait à le déduire du compte.
                "is_complete_portfolio": False,
            }
        )

    weights_raw = raw.get("sector_weightings") or {}
    weights = {
        key: value
        for key, value in (
            (str(k), _as_float(v)) for k, v in weights_raw.items()
        )
        if value is not None
    }
    if weights:
        total = sum(weights.values())
        payload["sector_weightings"].update(
            {
                "weights": weights,
                "count": len(weights),
                # La somme MESURÉE, pas une somme arrondie à 1.
                "sum": total,
                "sums_to_one": abs(total - 1.0) <= WEIGHT_SUM_TOLERANCE,
                # Un zéro mesuré se nomme : « on a regardé, il n'y en a pas »
                # et « on n'a pas regardé » appellent deux réactions.
                "zero_weight_sectors": sorted(
                    key for key, value in weights.items() if value == 0.0
                ),
            }
        )

    ratio = _as_float(raw.get("expense_ratio"))
    payload["fees"].update(
        {
            "expense_ratio": ratio,
            # Dérivé, et NOMMÉ comme tel. Servir les deux unités côte à côte
            # est le seul moyen de rendre la confusion impossible.
            "expense_ratio_pct": ratio * 100 if ratio is not None else None,
        }
    )

    classes = {
        ASSET_CLASS_KEYS[key]: value
        for key, value in (
            (k, _as_float(v)) for k, v in (raw.get("asset_classes") or {}).items()
        )
        if key in ASSET_CLASS_KEYS and value is not None
    }
    if classes:
        payload["asset_classes"] = {
            "weights": classes,
            "sum": sum(classes.values()),
        }

    turnover = _as_float(raw.get("holdings_turnover"))
    payload["holdings_turnover"].update(
        {
            "turnover": turnover,
            # Dérivé et NOMMÉ, comme `expense_ratio_pct`. Servir les deux
            # unités côte à côte est le seul moyen de rendre la confusion
            # impossible — et ce champ était justement servi en nombre nu.
            "turnover_pct": turnover * 100 if turnover is not None else None,
        }
    )
    return payload


def build_sector_gaps(
    benchmark_weights: Mapping[str, Any],
    portfolio_exposure: Mapping[str, Any],
    *,
    symbol: str,
    valuation_date: str | None = None,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Écart de poids sectoriel, secteur par secteur, sur les ONZE secteurs.

    `portfolio_exposure` est le bloc `totals.sector_exposure` que
    `compute_sector_exposure` produit déjà — il est LU, jamais refait. Deux
    calculs de la même règle finissent par diverger, et le payload cesserait de
    dire lequel il sert : c'est la leçon des chaînes de sources
    d'`earnings_routes` et de `/peers` appelée plutôt que réimplémentée.
    """
    by_sector = (portfolio_exposure or {}).get("by_sector") or {}
    unknown = (portfolio_exposure or {}).get("unknown") or {}
    total_eur = (portfolio_exposure or {}).get("total_eur")

    base: dict[str, Any] = {
        "shape_version": SECTOR_GAPS_SHAPE_VERSION,
        "source": SOURCE,
        "benchmark_symbol": symbol,
        "basis": (portfolio_exposure or {}).get("basis") or "current_value_eur",
        "portfolio_taxonomy": GICS_TAXONOMY,
        "benchmark_taxonomy": BENCHMARK_SECTOR_TAXONOMY,
        "sector_mapping_rule": SECTOR_MAPPING_RULE,
        "valuation_date": valuation_date,
        "as_of": as_of.isoformat() if as_of is not None else None,
        "unavailable_reason": None,
        "gaps": [],
        "portfolio_unknown_sector": {
            "value_eur": _as_float(unknown.get("value_eur")),
            "pct": _as_float(unknown.get("pct")),
            "lines": unknown.get("lines"),
            "tickers": list(unknown.get("tickers") or []),
            # Il n'y en a pas, et c'est le point : « inconnu » n'est pas un
            # secteur du référentiel Yahoo, donc aucun poids du fonds ne lui
            # répond. Le dire explicitement évite qu'on cherche la ligne.
            "benchmark_counterpart": None,
        },
        "unmapped": {
            "benchmark_sector_keys": [],
            "benchmark_weight_unmapped": 0.0,
            "portfolio_sectors": [],
            "portfolio_weight_unmapped": 0.0,
        },
        "totals": {
            "portfolio_mapped_pct": None,
            "portfolio_unknown_pct": _as_float(unknown.get("pct")),
            "benchmark_pct": None,
            "gap_sum_pct": None,
            "gap_sum_closes": None,
            "tolerance": WEIGHT_SUM_TOLERANCE,
            # D284 : les deux sont servies, parce qu'elles ne mesurent pas la
            # même chose et que `gap_sum_closes` les emploie toutes les deux.
            "exactness_tolerance": EXACTNESS_TOLERANCE,
        },
        "note": GAP_NOTE,
        "caveats": list(SECTOR_GAPS_CAVEATS),
    }

    weights = {
        str(k): v
        for k, v in (
            (k, _as_float(v)) for k, v in (benchmark_weights or {}).items()
        )
        if v is not None
    }
    if not weights:
        # Pas de poids benchmark → pas d'écart. JAMAIS un écart contre zéro,
        # qui se lirait comme « le fonds ne détient rien ».
        base["unavailable_reason"] = REASON_NO_SECTOR_WEIGHTINGS
        return base

    # Les clés amont qu'on ne sait pas rapprocher : NOMMÉES avec leur poids.
    # Sans ce poste, un secteur Yahoo renommé ferait disparaître sa part du
    # total et l'écart continuerait de sommer presque à zéro.
    unmapped_keys = sorted(key for key in weights if key not in YAHOO_TO_GICS)
    base["unmapped"]["benchmark_sector_keys"] = unmapped_keys
    base["unmapped"]["benchmark_weight_unmapped"] = sum(
        weights[key] for key in unmapped_keys
    )

    # Les libellés de portefeuille hors taxonomie : même traitement. Vide
    # aujourd'hui (les onze valeurs de `universe.sector` sont couvertes), le
    # poste existe pour le jour où un rafraîchissement en produira un autre.
    unmapped_sectors = sorted(key for key in by_sector if key not in GICS_TO_YAHOO)
    base["unmapped"]["portfolio_sectors"] = unmapped_sectors
    base["unmapped"]["portfolio_weight_unmapped"] = sum(
        _as_float((by_sector[key] or {}).get("pct")) or 0.0
        for key in unmapped_sectors
    )

    if total_eur is None:
        # Aucun dénominateur : zéro ligne valorisée. Servir onze écarts égaux
        # au benchmark affirmerait que le portefeuille ne détient rien, quand
        # on ignore seulement ce qu'il vaut.
        base["unavailable_reason"] = REASON_NO_PORTFOLIO_EXPOSURE
        return base

    gaps: list[dict[str, Any]] = []
    for sector in GICS_SECTORS:
        key = GICS_TO_YAHOO[sector]
        held = by_sector.get(sector) or {}
        # `0.0` et pas `None` : le dénominateur est connu et aucun euro n'est
        # placé là. C'est une mesure. C'est l'écart assumé avec `by_sector`,
        # qui n'énumère que les secteurs présents — voir le docstring.
        portfolio_pct = _as_float(held.get("pct")) or 0.0
        benchmark_pct = weights.get(key)
        gaps.append(
            {
                "sector": sector,
                "benchmark_sector_key": key,
                "portfolio_pct": portfolio_pct,
                "benchmark_pct": benchmark_pct,
                "gap_pct": (
                    portfolio_pct - benchmark_pct
                    if benchmark_pct is not None
                    else None
                ),
                "portfolio_value_eur": _as_float(held.get("value_eur")) or 0.0,
                "portfolio_lines": held.get("lines") or 0,
            }
        )
    base["gaps"] = gaps

    mapped_pct = sum(g["portfolio_pct"] for g in gaps)
    benchmark_total = sum(weights.values())
    gap_sum = sum(g["gap_pct"] for g in gaps if g["gap_pct"] is not None)
    unknown_pct = _as_float(unknown.get("pct")) or 0.0
    base["totals"].update(
        {
            "portfolio_mapped_pct": mapped_pct,
            "portfolio_unknown_pct": _as_float(unknown.get("pct")),
            # La somme MESURÉE du benchmark : 1,000000004, pas 1.
            "benchmark_pct": benchmark_total,
            "gap_sum_pct": gap_sum,
            # L'identité ne ferme que si TOUT est rapproché des deux côtés et
            # que rien du portefeuille n'est non classé. Les trois causes de
            # non-clôture sont servies à côté, chacune nommée.
            "gap_sum_closes": (
                not unmapped_keys
                and not unmapped_sectors
                # D284 : la part non classée et l'identité de somme sont du
                # flottant MAISON, pas la somme quantifiée de la source.
                and unknown_pct <= EXACTNESS_TOLERANCE
                and abs(gap_sum - (mapped_pct - benchmark_total))
                <= EXACTNESS_TOLERANCE
            ),
        }
    )
    return base
