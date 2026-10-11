"""Le secteur : un CHAMP côté watchlist, un BLOC d'exposition côté portefeuille.

Deux objets distincts, et les confondre servirait un chiffre qui ne veut rien
dire. La watchlist est une **composition** — combien de titres, aucun argent
derrière. Le portefeuille est une **exposition** — combien d'argent, pondéré
par `current_value_eur`, le même dénominateur que `weight` et que
`concentration`. Le back sert le champ d'un côté, le bloc de l'autre, et jamais
le même nom pour les deux.

Toutes les valeurs de ce module sont MESURÉES, le 2026-09-14, et écrites dans
`docs/phase0/watchlist-secteurs-calendrier.md` PARTIE A. Les quantités des six
lignes ouvertes viennent de
`tests/fixtures/portfolio/transactions_2026_09_13.json`, le dump réel de la
base. Aucune ligne synthétique, aucune valeur inventée.

**Le résultat qui justifie le bloc** : la concentration par ligne annonce
**5,70 lignes effectives sur 6** — « pratiquement équipondéré ». L'exposition
sectorielle montre **43,90 %** dans un seul secteur contre **23,96 %** pour la
plus grosse ligne. Le HHI de lignes ne peut pas porter cette information : il
ne sait pas que trois de ses six lignes sont le même secteur, ni que deux
d'entre elles sont le même ÉMETTEUR.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app.services import watchlist as W
from app.services.portfolio_service import (
    SECTOR_TAXONOMY,
    SUMMARY_SHAPE_VERSION,
    compute_concentration,
    compute_sector_exposure,
    load_sector_map,
)
from app.services.ticker_mapping import resolve_quote_ticker

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def run(coro: Any) -> Any:
    """Même pattern que le reste de la suite : pas de pytest-asyncio."""
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Les données réelles
# ---------------------------------------------------------------------------

# Les 8 titres de la watchlist et leur secteur, relevés dans `universe` le
# 2026-09-14. `6525.T` (Kokusai Electric, Tokyo) est PRÉSENT dans l'univers et
# n'a PAS de secteur : la part inconnue vaut 12,5 % dès le premier écran, et
# elle porte un nom.
WATCHLIST_UNIVERSE: dict[str, str | None] = {
    "6525.T": None,
    "AIXA.DE": "Information Technology",
    "ARDX": "Health Care",
    "KEX": "Industrials",
    "MPWR": "Information Technology",
    "RS": "Materials",
    "TMDX": "Health Care",
    "TTAN": "Information Technology",
}

# Secteur des six lignes OUVERTES du portefeuille, par ticker de PORTEFEUILLE.
# `AIXA` n'existe pas dans `universe` : c'est `resolve_quote_ticker` qui le mène
# à `AIXA.DE`, et le secteur suit. Le §A2 mesure que les 19 lignes d'univers
# d'AIXTRON portent toutes le même secteur — la place choisie ne change pas la
# réponse.
PORTFOLIO_SECTORS = {
    "AIXA": "Information Technology",
    "AIXA.DE": "Information Technology",
    "TTAN": "Information Technology",
    "TMDX": "Health Care",
    "EOG": "Energy",
    "RIO": "Materials",
}

# Valeurs de marché EUR des six lignes ouvertes, 2026-09-14. Les agrégats par
# secteur sont MESURÉS (§A6) : IT 129,53 €, Health Care 70,68 €, Energy
# 48,16 €, Materials 46,69 €, total 295,06 €.
#
# `AIXA` et `AIXA.DE` sont le MÊME instrument à la MÊME cotation : leur total
# mesuré de 75,13 € se répartit au prorata des quantités réellement détenues —
# 1,0014 et 1,0000 titres, lues dans le dump du 2026-09-13, et vérifiées par le
# premier test de la section portefeuille. La ligne `TTAN` porte le reste du
# secteur : 129,53 - 75,13 = 54,40 €.
_AIXA_PAIR_EUR = 75.13
_AIXA_QUOTE_EUR = _AIXA_PAIR_EUR / (1.0014 + 1.0000)

OPEN_LINES: list[dict[str, Any]] = [
    {"ticker": "AIXA", "currency": "EUR", "current_value_eur": _AIXA_QUOTE_EUR * 1.0014},
    {"ticker": "AIXA.DE", "currency": "EUR", "current_value_eur": _AIXA_QUOTE_EUR * 1.0},
    {"ticker": "TTAN", "currency": "USD", "current_value_eur": 54.40},
    {"ticker": "TMDX", "currency": "USD", "current_value_eur": 70.68},
    {"ticker": "EOG", "currency": "USD", "current_value_eur": 48.16},
    {"ticker": "RIO", "currency": "USD", "current_value_eur": 46.69},
]


def _net_quantities() -> dict[str, float]:
    """Les quantités nettes du dump réel — la fixture, jamais la mémoire."""
    path = FIXTURES / "portfolio" / "transactions_2026_09_13.json"
    net: dict[str, float] = {}
    for tx in json.loads(path.read_text(encoding="utf-8")):
        kind = str(tx["transaction_type"]).upper()
        if kind == "BUY":
            net[tx["ticker"]] = net.get(tx["ticker"], 0.0) + tx["quantity"]
        elif kind == "SELL":
            net[tx["ticker"]] = net.get(tx["ticker"], 0.0) - tx["quantity"]
    return net


# ---------------------------------------------------------------------------
# CÔTÉ WATCHLIST — un champ, une composition, zéro requête de plus
# ---------------------------------------------------------------------------


def test_the_row_carries_the_sector_of_the_universe_row_already_in_hand():
    """`sector` sort de `universe_row`, exactement comme `company` et `mic`."""
    row = W.build_row(
        {"symbol": "AIXA.DE", "added_at": None, "notes": None},
        {
            "symbol": "AIXA.DE",
            "name": "AIXTRON SE",
            "mic": "XETR",
            "exchange": "GER",
            "sector": "Information Technology",
        },
        "yfinance",
        [],
    )
    assert row["sector"] == "Information Technology"


def test_a_symbol_outside_the_universe_has_a_null_sector_and_not_an_empty_one():
    """Hors univers, l'identité entière est à `null` — le secteur avec elle.

    `null` dit « je ne sais pas ». Une chaîne vide serait un secteur nommé
    « », c'est-à-dire une douzième valeur de taxonomie qui n'existe pas.
    """
    row = W.build_row({"symbol": "AIXA"}, None, "yfinance", [])
    assert row["in_universe"] is False
    assert row["sector"] is None


def test_a_universe_row_without_a_sector_is_not_a_row_without_an_identity():
    """`6525.T` est DANS l'univers, avec un nom, et sans secteur.

    Les deux faits cohabitent : `in_universe: true` et `sector: null`. Les
    confondre ferait disparaître le titre de l'écran au lieu de le ranger dans
    « inconnu ».
    """
    row = W.build_row(
        {"symbol": "6525.T"},
        {
            "symbol": "6525.T",
            "name": "Kokusai Electric Corporation",
            "mic": "XTKS",
            "exchange": "JPX",
            "sector": None,
        },
        "yfinance",
        [],
    )
    assert row["in_universe"] is True
    assert row["company"] == "Kokusai Electric Corporation"
    assert row["sector"] is None


def test_a_blank_sector_is_read_as_unknown_and_never_as_a_twelfth_value():
    """Zéro chaîne vide mesurée dans `universe` (§A1) — et la règle est écrite.

    Le jour où un rafraîchissement en produirait une, elle doit tomber dans
    « inconnu » et non fonder un secteur sans nom.
    """
    row = W.build_row(
        {"symbol": "X"}, {"symbol": "X", "sector": "   "}, "yfinance", []
    )
    assert row["sector"] is None


def test_a_mute_source_keeps_its_sector():
    """Le secteur ne vient pas de la source de prix : il survit à son silence."""
    row = W.build_row(
        {"symbol": "6525.T"}, {"symbol": "6525.T", "sector": None}, "none", None
    )
    assert row["unavailable_reason"] == W.REASON_NO_PRICE_SERIES
    assert "sector" in row


def test_the_payload_names_its_taxonomy_and_the_age_of_its_snapshot():
    """Une classification communautaire, datée, et qui le DIT.

    Sans ces deux champs, un lecteur croirait regarder un GICS sous licence
    tenu à jour, et non un instantané rafraîchi à la main.
    """
    payload = W.build_payload([], sector_snapshot_date="2026-09-06")
    block = payload["sector_classification"]
    assert block["taxonomy"] == W.SECTOR_TAXONOMY == "gics_sector_level_1"
    assert block["snapshot_date"] == "2026-09-06"
    assert block["source"] == "universe"


def test_the_snapshot_date_is_the_freshest_of_the_rows_actually_loaded():
    """Datée par les lignes servies, jamais par une constante du dépôt.

    L'univers est un instantané rafraîchi À LA MAIN : écrire la date ailleurs
    que dans la donnée la ferait mentir dès le rafraîchissement suivant. Une
    watchlist sans aucune ligne d'univers n'a pas de date — `null`, pas
    aujourd'hui.
    """
    rows = [
        {"symbol": "EOG", "snapshot_date": date(2026, 9, 6)},
        {"symbol": "TTAN", "snapshot_date": date(2026, 8, 1)},
    ]
    assert W.sector_snapshot_date(rows) == "2026-09-06"
    assert W.sector_snapshot_date([]) is None
    assert W.sector_snapshot_date([{"symbol": "X", "snapshot_date": None}]) is None


def test_the_watchlist_serves_no_aggregate_because_two_truths_would_diverge():
    """Le back sert le CHAMP ; le front compte. Décision du §A5.

    Un second payload agrégé créerait deux vérités — le tableau et le
    camembert pourraient diverger d'un rafraîchissement — pour économiser un
    `reduce` de trois lignes. Et « exposition » n'a pas de sens ici : une liste
    de veille ne porte pas d'argent.
    """
    payload = W.build_payload([], sector_snapshot_date=None)
    assert "sector_exposure" not in payload
    assert "sector_composition" not in payload
    assert "by_sector" not in payload


def test_the_composition_of_the_eight_real_symbols_is_one_eighth_unknown():
    """12,5 % d'inconnu dès le premier écran, et c'est un COMPTE, pas un poids.

    Le calcul reproduit ici est celui que le front fait sur les lignes servies.
    La part inconnue n'est pas répartie sur les sept autres : elle est une part
    comme les autres, et elle vaut 1/8.
    """
    rows = [
        W.build_row({"symbol": s}, {"symbol": s, "sector": sector}, "none", None)
        for s, sector in WATCHLIST_UNIVERSE.items()
    ]
    counts: dict[str | None, int] = {}
    for row in rows:
        counts[row["sector"]] = counts.get(row["sector"], 0) + 1

    assert counts[None] == 1
    assert counts[None] / len(rows) == 0.125
    assert counts["Information Technology"] == 3
    assert counts["Health Care"] == 2
    assert sum(counts.values()) == 8


# --- La preuve du coût nul : un compte de requêtes et un compte d'appels -----


class _Rows:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return list(self._rows)


class _Item:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


class _Result:
    """Un résultat qui sait répondre aux DEUX requêtes de la route.

    `_read_items` passe par `.scalars()`, `_read_universe` par `.mappings()` :
    le double implémente les deux, sans inspecter l'instruction. Ce qui est
    compté ici, c'est le nombre d'allers-retours, pas leur contenu.
    """

    def __init__(
        self, items: list[dict[str, Any]], universe: list[dict[str, Any]]
    ) -> None:
        self._items, self._universe = items, universe

    def scalars(self) -> _Rows:
        return _Rows([_Item(item) for item in self._items])

    def mappings(self) -> _Rows:
        return _Rows(self._universe)


class _CountingSession:
    """Compte les requêtes SQL et garde leur texte compilé."""

    def __init__(
        self, items: list[dict[str, Any]], universe: list[dict[str, Any]]
    ) -> None:
        self._items, self._universe = items, universe
        self.statements: list[str] = []

    async def execute(self, statement: Any) -> _Result:
        self.statements.append(str(statement))
        return _Result(self._items, self._universe)


class _CountingYFinance:
    """Compte les appels réseau. Muette : le secteur n'en dépend pas."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def get_history(self, symbol: str, **_kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(symbol)
        from app.exceptions import TickerNotFoundError

        raise TickerNotFoundError()


def test_the_sector_costs_zero_extra_query_and_zero_extra_network_call():
    """Le compte d'appels, comme la PR 92 l'a fait pour ses trois colonnes.

    DEUX requêtes SQL pour la page entière — les favoris, puis l'identité
    d'univers en un seul `IN (...)` — et **huit** appels réseau pour huit
    titres. Ce sont exactement les comptes d'avant le secteur : `sector`
    voyage dans la requête d'univers **déjà émise**, à côté de `name`, `mic`
    et `exchange`, et ne touche à aucune source.
    """
    from app.routes.watchlist import list_watchlist

    session = _CountingSession(
        items=[
            {"symbol": symbol, "added_at": None, "notes": None}
            for symbol in WATCHLIST_UNIVERSE
        ],
        universe=[
            {
                "symbol": symbol,
                "name": None,
                "mic": None,
                "exchange": None,
                "sector": sector,
                "snapshot_date": None,
            }
            for symbol, sector in WATCHLIST_UNIVERSE.items()
        ],
    )
    yfinance = _CountingYFinance()
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(yfinance=yfinance))
    )

    payload = run(list_watchlist(request, db=session))

    assert len(session.statements) == 2
    assert len(yfinance.calls) == 8
    # La preuve que le champ voyage DANS la requête déjà émise, et non à côté.
    assert sum("universe" in stmt for stmt in session.statements) == 1
    assert "universe.sector" in session.statements[1]

    served = {row["symbol"]: row["sector"] for row in payload["items"]}
    assert served == WATCHLIST_UNIVERSE


# ---------------------------------------------------------------------------
# CÔTÉ PORTEFEUILLE — un bloc d'exposition, pondéré par la VALEUR
# ---------------------------------------------------------------------------


def test_the_quantities_come_from_the_real_dump():
    """Garde-fou de fixture : six lignes ouvertes, et ce sont celles-là.

    Si le dump changeait, les valeurs mesurées de ce module ne décriraient plus
    le même portefeuille — et ce test tomberait avant les autres.
    """
    open_lines = {
        ticker: round(qty, 4)
        for ticker, qty in _net_quantities().items()
        if round(qty, 6) > 0
    }
    assert open_lines == {
        "RIO": 0.5417,
        "AIXA": 1.0014,
        "EOG": 0.379,
        "TMDX": 0.9976,
        "AIXA.DE": 1.0,
        "TTAN": 1.1539,
    }
    assert set(open_lines) == set(PORTFOLIO_SECTORS)


def test_sector_exposure_on_the_six_real_open_lines():
    """295,06 € de base, et le plus gros pari vaut 43,90 %.

    Les quatre secteurs présents et leurs parts, mesurés le 2026-09-14.
    """
    exposure = compute_sector_exposure(OPEN_LINES, PORTFOLIO_SECTORS)

    assert exposure["basis"] == "current_value_eur"
    assert exposure["taxonomy"] == SECTOR_TAXONOMY == "gics_sector_level_1"
    assert round(exposure["total_eur"], 2) == 295.06
    assert exposure["unpriced_lines"] == 0

    by_sector = exposure["by_sector"]
    assert round(by_sector["Information Technology"]["value_eur"], 2) == 129.53
    assert round(by_sector["Information Technology"]["pct"] * 100, 2) == 43.90
    assert round(by_sector["Health Care"]["value_eur"], 2) == 70.68
    # 23,95 et non les 23,96 du rapport, et l'écart de 0,01 point est nommé
    # plutôt que corrigé : le rapport calcule sur les valeurs PLEINES, ce
    # module rejoue sur les valeurs AFFICHÉES, arrondies au centime. 70,68 /
    # 295,06 tombe à 23,954 %, juste sous la bascule. Ajuster une décimale de
    # la fixture pour atteindre 23,96 reviendrait à inventer un centime qui
    # n'a pas été mesuré — c'est exactement ce que ce module s'interdit.
    assert round(by_sector["Health Care"]["pct"] * 100, 2) == 23.95
    assert round(by_sector["Energy"]["pct"] * 100, 2) == 16.32
    assert round(by_sector["Materials"]["pct"] * 100, 2) == 15.82
    assert len(by_sector) == 4


def test_the_parts_sum_to_one_with_the_unknown_share_included():
    """L'inconnu est DANS le dénominateur, et la somme le prouve.

    Le retirer gonflerait toutes les autres parts ; le répartir au prorata
    inventerait une exposition que personne n'a mesurée. Il reste, nommé.
    """
    exposure = compute_sector_exposure(OPEN_LINES, PORTFOLIO_SECTORS)
    total = sum(part["pct"] for part in exposure["by_sector"].values())
    total += exposure["unknown"]["pct"]
    assert abs(total - 1.0) < 1e-12


def test_a_zero_unknown_share_is_a_measurement_and_is_served():
    """6/6 classées aujourd'hui : `0.0` se sert, il ne s'omet pas.

    `null` dirait « on n'a pas regardé » ; `0.0` dit « on a regardé, et il n'y
    en a pas ». Les deux appellent des réactions différentes.
    """
    unknown = compute_sector_exposure(OPEN_LINES, PORTFOLIO_SECTORS)["unknown"]
    assert unknown["value_eur"] == 0.0
    assert unknown["pct"] == 0.0
    assert unknown["lines"] == 0
    assert unknown["tickers"] == []


def test_a_portfolio_where_no_line_has_a_sector_is_served_at_one_hundred_percent():
    """Le cas symétrique : tout inconnu, servi tel quel, jamais `null`.

    `by_sector` vide et `unknown.pct == 1.0` est une RÉPONSE ; un bloc à `null`
    ferait croire que le calcul n'a pas tourné.
    """
    exposure = compute_sector_exposure(OPEN_LINES, {})

    assert exposure["by_sector"] == {}
    assert round(exposure["total_eur"], 2) == 295.06
    assert exposure["unknown"]["pct"] == 1.0
    assert exposure["unknown"]["lines"] == 6
    assert round(exposure["unknown"]["value_eur"], 2) == 295.06
    assert exposure["unknown"]["tickers"] == [
        "AIXA",
        "AIXA.DE",
        "EOG",
        "RIO",
        "TMDX",
        "TTAN",
    ]


def test_the_unknown_share_names_the_lines_it_is_made_of():
    """Une part inconnue anonyme ne se corrige pas. Celle-ci porte des noms."""
    sectors = dict(PORTFOLIO_SECTORS)
    del sectors["RIO"]
    exposure = compute_sector_exposure(OPEN_LINES, sectors)

    assert exposure["unknown"]["tickers"] == ["RIO"]
    assert round(exposure["unknown"]["pct"] * 100, 2) == 15.82
    assert "Materials" not in exposure["by_sector"]


def test_an_unpriced_line_leaves_the_denominator_and_is_counted():
    """Même règle que `compute_currency_exposure`, et pour la même raison.

    Une ligne NON VALORISÉE a une valeur INCONNUE : elle sort du dénominateur.
    Une ligne valorisée SANS SECTEUR a une valeur parfaitement connue : elle
    reste. Les deux absences ne sont pas la même, et ce test les sépare.
    """
    lines = [
        {"ticker": "EOG", "currency": "USD", "current_value_eur": 50.0},
        {"ticker": "RIO", "currency": "USD", "current_value_eur": None},
    ]
    exposure = compute_sector_exposure(lines, PORTFOLIO_SECTORS)

    assert exposure["unpriced_lines"] == 1
    assert exposure["total_eur"] == 50.0
    assert exposure["by_sector"]["Energy"]["pct"] == 1.0
    assert "Materials" not in exposure["by_sector"]
    assert exposure["unknown"]["lines"] == 0


def test_an_empty_portfolio_has_no_basis_rather_than_a_perfect_unknown():
    """Aucune ligne valorisée -> `total_eur` et `pct` à `null`.

    « 100 % inconnu » sur zéro ligne serait un chiffre inventé : il n'y a pas
    de dénominateur. Le COMPTE, lui, reste servi à `0`.
    """
    exposure = compute_sector_exposure([], {})
    assert exposure["total_eur"] is None
    assert exposure["by_sector"] == {}
    assert exposure["unknown"]["pct"] is None
    assert exposure["unknown"]["lines"] == 0


def test_a_blank_sector_falls_into_unknown_and_never_founds_a_bucket():
    """Symétrique de la règle côté watchlist, sur le bloc agrégé."""
    exposure = compute_sector_exposure(
        [{"ticker": "EOG", "currency": "USD", "current_value_eur": 50.0}],
        {"EOG": "  "},
    )
    assert exposure["by_sector"] == {}
    assert exposure["unknown"]["pct"] == 1.0


# --- Le doublon d'émetteur, et ce que le bloc sectoriel en fait --------------


def test_the_two_aixtron_lines_land_in_a_single_bucket():
    """`AIXA` et `AIXA.DE` : le même émetteur, deux lignes, un seul secteur.

    Le bloc sectoriel les additionne MÉCANIQUEMENT — non parce qu'il détecte le
    doublon, mais parce qu'ils partagent un secteur. Il ne le corrige donc pas :
    il n'en est simplement pas dupe sur SON axe.
    """
    exposure = compute_sector_exposure(OPEN_LINES, PORTFOLIO_SECTORS)
    pair = sum(
        line["current_value_eur"]
        for line in OPEN_LINES
        if line["ticker"].startswith("AIXA")
    )
    assert round(pair, 2) == 75.13
    assert round(pair / exposure["total_eur"] * 100, 2) == 25.46
    # Les deux lignes sont DANS le secteur, et le secteur pèse plus qu'elles.
    assert exposure["by_sector"]["Information Technology"]["lines"] == 3
    assert exposure["by_sector"]["Information Technology"]["value_eur"] > pair


def test_the_sector_block_says_what_the_line_block_cannot():
    """5,70 lignes effectives sur 6 contre 43,90 % dans un secteur.

    C'est le résultat qui justifie le bloc entier. Le HHI de lignes flatte la
    diversification : il compte `AIXA` et `AIXA.DE` — le même émetteur — comme
    deux positions, et il ignore que trois lignes sur six sont le même secteur.
    """
    concentration = compute_concentration(OPEN_LINES)
    exposure = compute_sector_exposure(OPEN_LINES, PORTFOLIO_SECTORS)

    assert round(concentration["effective_lines"], 2) == 5.70
    # 23,95 contre les 23,96 du rapport : même écart d'arrondi que plus haut,
    # et il ne change rien à l'ordre de grandeur qui est le sujet.
    assert round(concentration["max_weight"] * 100, 2) == 23.95

    biggest = max(part["pct"] for part in exposure["by_sector"].values())
    assert round(biggest * 100, 2) == 43.90
    # Le plus gros pari sectoriel vaut PRESQUE LE DOUBLE de la plus grosse
    # ligne. C'est ça, l'information que le bloc de lignes ne peut pas porter.
    assert biggest > 1.8 * concentration["max_weight"]


def test_no_sector_hhi_is_served_next_to_the_line_hhi():
    """Décision ÉCRITE : pas de HHI sectoriel, et le bloc ne le porte pas.

    La raison la plus courte, développée dans `docs/sector-exposure.md` §5 : il
    ne pourrait pas être COMPARABLE au HHI de lignes. Celui-ci a pour base les
    lignes valorisées ; un HHI sectoriel devrait choisir entre compter
    « inconnu » comme un secteur — ce qu'il n'est pas — et le retirer de sa
    base, auquel cas les deux indices ne partageraient plus le même
    dénominateur et leur comparaison serait fausse. Aujourd'hui l'inconnu vaut
    0 € et le choix est invisible ; côté watchlist il vaut déjà 12,5 %.
    """
    exposure = compute_sector_exposure(OPEN_LINES, PORTFOLIO_SECTORS)
    assert "hhi" not in exposure
    assert "effective_sectors" not in exposure
    assert "equal_weight_hhi" not in exposure


# --- La requête : une seule, sur les symboles de COTATION --------------------


class _SectorResult:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def mappings(self) -> _Rows:
        return _Rows(self._rows)


class _SectorSession:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self.statements: list[str] = []

    async def execute(self, statement: Any) -> _SectorResult:
        self.statements.append(str(statement))
        return _SectorResult(self._rows)


def test_the_sector_map_is_one_query_keyed_by_the_portfolio_ticker():
    """UNE requête, sur les symboles de cotation, rendue par ticker de portefeuille.

    `AIXA` n'est pas dans `universe` ; `resolve_quote_ticker` l'y mène. La clé
    rendue reste celle que porte `transactions`, sans quoi l'appelant devrait
    refaire le mapping — et le referait un jour autrement.
    """
    session = _SectorSession(
        [
            {"symbol": "AIXA.DE", "sector": "Information Technology"},
            {"symbol": "EOG", "sector": "Energy"},
        ]
    )

    sectors = run(load_sector_map(session, ["AIXA", "EOG"]))

    assert len(session.statements) == 1
    assert sectors == {"AIXA": "Information Technology", "EOG": "Energy"}
    assert resolve_quote_ticker("AIXA") == "AIXA.DE"


def test_a_ticker_absent_from_the_universe_maps_to_none_and_not_to_nothing():
    """La clé existe et vaut `None` : « cherché, pas trouvé »."""
    session = _SectorSession([])
    assert run(load_sector_map(session, ["ZZZZ"])) == {"ZZZZ": None}


def test_no_symbols_means_no_query_at_all():
    """Un portefeuille vide ne paie pas une requête pour rien."""
    session = _SectorSession([])
    assert run(load_sector_map(session, [])) == {}
    assert session.statements == []


def test_the_shape_versions_moved_because_the_shapes_did():
    """Bump DOCUMENTAIRE : aucune clé de cache n'embarque ces numéros.

    Ils existent pour que deux payloads de formes différentes ne portent pas le
    même. `totals` gagne un bloc, la ligne de watchlist gagne un champ — les
    deux formes ont changé.

    **Ce test épinglait les deux NUMÉROS (`v11` et `v2`), et l'épingle est
    tombée** sur le bump de `WATCHLIST_SHAPE_VERSION` qu'a demandé l'exclusion
    de la bougie partielle (`docs/watchlist-cloture.md`) — un changement qui n'a
    rien à voir avec l'exposition sectorielle. Même leçon que
    `tests/test_portfolio_dca.py::test_the_dca_version_is_INDEPENDENT_of_the_summary_one` :
    une épingle littérale mesure le numéro au lieu de l'intention.

    L'intention est que les deux constantes soient **distinctes** et aient
    **dépassé** la valeur qu'elles avaient quand ce chantier a livré (`v10` et
    `v1`) : chacune peut bouger sans l'autre, et c'est vrai à tous les numéros
    suivants.
    """

    def rang(version: str) -> int:
        assert version.startswith("v"), version
        return int(version[1:])

    assert rang(SUMMARY_SHAPE_VERSION) > 10
    assert rang(W.WATCHLIST_SHAPE_VERSION) > 1
    assert SUMMARY_SHAPE_VERSION != W.WATCHLIST_SHAPE_VERSION
