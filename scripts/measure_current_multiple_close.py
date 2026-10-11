"""Mesure le multiple COURANT servi sur une barre non close, et sa bordure.

Décision : `docs/multiple-courant-cloture.md`.
Mesures : `docs/phase0/multiple-courant-cloture.md`.
Tests : `tests/test_current_multiple_close.py`.

## Invocation — POSITIONNELLE, comme les trois plus gros `measure_*` du dépôt

    python -m scripts.measure_current_multiple_close perimetre  --out trace.txt
    python -m scripts.measure_current_multiple_close injection  --out trace.txt \\
        --series series.json
    python -m scripts.measure_current_multiple_close all        --out trace.txt \\
        --series series.json

`measure_cvm_bresil.py`, `measure_devise_dcf.py` et
`measure_watchlist_partial_candle.py` prennent tous leur sous-mesure en
PREMIER ARGUMENT POSITIONNEL, avec un `--out` obligatoire. On ne crée pas une
septième convention pour un septième script.

## Les six sous-mesures

| sous-mesure  | réseau | ce qu'elle établit |
|---|---|---|
| `collecte`   | **oui** | fige les séries réelles : 1 an en `1d` + 7 j en `1h` |
| `perimetre`  | non | QUI sert ce prix — routes, outils, clés de cache |
| `injection`  | non | capitalisation et multiples, instant intraséance par instant |
| `percentile` | non | les seuils EXACTS du panel contre l'amplitude réelle |
| `bordure`    | non | les trois règles candidates, heure par heure |
| `invariance` | non | ce qui NE bouge pas, et c'est une mesure utile |

**Cinq des six ne touchent pas le réseau** : elles rejouent `--series` ou les
fixtures du dépôt. C'est la règle du dépôt — une mesure qui exige un appel
sortant se périme le jour où la source tombe.

## Ce que la sonde n'invente pas

Le 2026-10-11 est un **dimanche** : toutes les places sont fermées, aucune
bougie partielle ne circule. Tout se mesure donc par INJECTION, et aucune
valeur n'est fabriquée pour autant :

1. `SERVI` est le payload que la PRODUCTION a rendu ce jour-là, recopié avec
   sa provenance (outil MCP `ticker_valuation_bands`) ;
2. les instants intraséance sont des **clôtures de bougies 1 h réelles** de la
   séance du 2026-10-09, telles que la source les rend ;
3. la colonne BORNÉ est la **vraie clôture du 2026-10-08**.

Rien d'autre n'entre. Les multiples se recalculent par l'élasticité exacte du
prix, qui est une identité arithmétique et non un modèle : `capitalisation =
prix × actions`, et P/E, P/FCF, P/B sont `capitalisation / base publiée`.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

# --- Le panel, NOMMÉ et DIMENSIONNÉ -----------------------------------------
#
# Les CINQ lignes US de la watchlist réelle. Ce n'est pas un échantillon
# commode : ce sont les seuls symboles pour lesquels le dépôt dispose à la fois
# de séries 1 h réelles figées et d'un payload de production relevé. La
# sixième ligne (`6525.T`, Tokyo) est servie pour comparaison de bordure
# uniquement — aucune de ces trois routes ne l'accepte, `_require_us_coverage`
# la refuse en 404.
PANEL_US = ("MPWR", "RS", "ARDX", "KEX", "TTAN")
PANEL_ALL = PANEL_US + ("6525.T",)

SESSION = date(2026, 10, 9)
PREVIOUS_SESSION = date(2026, 10, 8)

# --- Ce que la PRODUCTION a servi le 2026-10-11 ------------------------------
#
# Relevé par l'outil MCP `ticker_valuation_bands` sur la prod déployée
# (`main` = 24a798f), un dimanche, places fermées. `price` est donc la VRAIE
# clôture du 2026-10-09 : la mesure ne cherche pas à prouver que la prod
# servait faux ce jour-là, elle mesure ce qu'un défaut de cache EN SÉANCE
# aurait servi à sa place.
SERVED = {
    "MPWR": {
        "price": 1386.2900390625, "price_date": "2026-10-09",
        "shares": 47877000, "market_value": 66371408200.19531,
        "multiples": {"pe": 106.79521113239672, "pfcf": 99.62849611776134,
                      "pb": 21.59382547477113},
        "percentiles": {"pe": 100.0, "pfcf": 93.8, "pb": 100.0},
        "dist_max": {"pe": 100.85556749699232, "pfcf": 101.15462502277016,
                     "pb": 18.343848084090016},
    },
    "RS": {
        "price": 402.45001220703125, "price_date": "2026-10-09",
        "shares": 51735000, "market_value": 20820751381.53076,
        "multiples": {"pe": 28.15898212270863, "pfcf": 41.4343311075239,
                      "pb": 2.9038299858482812},
        "percentiles": {"pe": 100.0, "pfcf": 94.1, "pb": 100.0},
        "dist_max": {"pe": 21.514251087675298, "pfcf": 46.58322089097714,
                     "pb": 2.0843069409614503},
    },
}

# Les distributions COMPLÈTES des 14 multiples du panel qui portent un
# percentile servi. Relevées par `ticker_valuation_bands` avec `years` portant
# TOUTE l'histoire servie, le 2026-10-11 — et c'est cette lecture complète qui
# fait la mesure : `min`/`q1`/`median`/`q3`/`max` ne suffisent PAS à trouver la
# barre voisine d'un percentile strictement entre 0 et 100, donc une mesure
# bornée aux quantiles servis aurait manqué les bords actifs.
#
# `pct` est le percentile SERVI. La sonde le recalcule et s'arrête si les deux
# ne coïncident pas : une distribution mal recopiée ne doit pas produire un
# seuil plausible.
PANEL_DISTRIBUTIONS: dict[tuple[str, str], dict[str, Any]] = {
    ("MPWR", "pe"): {"current": 106.79521113239672, "pct": 100.0, "history": (
        44.679744296951554, 17.77376809373581, 70.88663149155146,
        38.059335712488014, 94.28637715790119, 100.85556749699232,
        71.33950611773037, 46.93930016719231, 71.710643151376,
        63.39473638939749, 71.89202074558271, 54.416220458606084,
        57.95991152752455, 0.05044392386993559, 38.324809556959195,
        19.593455373628615)},
    ("MPWR", "pfcf"): {"current": 99.62849611776134, "pct": 93.8, "history": (
        41.681417022650244, 44.05608303353747, 52.17581311335058,
        88.68347386723201, 101.15462502277016, 78.12761923022019,
        64.43745907655507, 41.548927895732604, 68.70948355496863,
        47.28995815220641, 47.07674548822675, 29.889259774971727,
        29.543788214176953, 0.2062793834660538, 22.49297497758965,
        22.525425674142824)},
    ("MPWR", "pb"): {"current": 21.59382547477113, "pct": 100.0, "history": (
        9.034174757233988, 9.588502582498826, 14.778538896557562,
        9.982911191498065, 18.343848084090016, 17.151207193266735,
        10.03828164302837, 7.719513023888716, 8.957253572076946,
        7.752369437573728, 6.8615369581338, 5.575532208062995,
        4.103803827956354, 0.0030770922456375494, 2.098833120950581,
        2.3461038952209754)},
    ("RS", "pe"): {"current": 28.15898212270863, "pct": 100.0, "history": (
        20.211913980778597, 16.52571003720355, 11.990083734212641,
        6.453118112744252, 7.073634397803568, 20.45139634801289,
        11.338953664942009, 7.4166279487930815, 10.030937144084444,
        18.70329803223256, 13.13855043824632, 12.592222705745906,
        18.099766817048838, 11.565618394730059, 10.458546729245727,
        19.624416301315566, 21.514251087675298)},
    ("RS", "pfcf"): {"current": 41.4343311075239, "pct": 94.1, "history": (
        29.740675019677006, 14.474881329624246, 13.32021027903091,
        6.69790658685443, 17.814799920836492, 7.608491508491508,
        7.558232023803976, 11.207892200460089, 26.239309041602528,
        12.258671377784317, 4.871493490353525, 28.61384905901077,
        12.630548647100275, 12.173864373725916, 46.58322089097714,
        37.14261962477806, 3.6508109218777736)},
    ("RS", "pb"): {"current": 2.9038299858482812, "pct": 100.0, "history": (
        2.0843069409614503, 2.0033383323952223, 2.074194587174115,
        1.6791546157297388, 1.6472799466765427, 1.4888571763693943,
        1.5377473174078193, 1.0189211014503383, 1.3347071985765122,
        1.3934606203632578, 1.0613958888565664, 1.1560022942601083,
        1.5168002595095644, 1.3270689047235507, 1.1616541613450198,
        1.3507327908097828, 1.2229394101391469)},
    ("RS", "ev_ebitda"): {"current": 17.061779674282096, "pct": 100.0,
                          "history": (
        12.50986846183879, 10.700427958676102, 8.100938516063614,
        4.319770093379546, 5.216680921227469, 10.807590467784642,
        7.5890129646459705, 5.929983358666956, 9.05564483024119,
        10.256271183783568, 7.7818686041565615, 8.342460784615236,
        10.617216559849197, 7.216087590408665, 6.939686241468491,
        9.7287849187816, 11.048649912395875)},
    ("ARDX", "pb"): {"current": 4.800705103289313, "pct": 50.0, "history": (
        8.53296055793961, 6.963744228474538, 8.63951739439306,
        5.755563228166774, 1.733309023612495, 4.8020158161946815,
        3.5711722502444823, 0.966253874307547, 2.252001671548116,
        3.478075616364626, 4.320288666868069, 5.786737858080242)},
    ("KEX", "pe"): {"current": 21.53637585350101, "pct": 73.3, "history": (
        17.415617600815573, 21.53403711135524, 21.071512148993985,
        31.745353770475766, 0.03768012460303973, 51.24982252117568,
        11.808009173268253, 25.165466811875028, 12.72672116884965,
        16.28136088777892, 22.1795772560766, 16.451951537062456,
        19.574004353117274, 20.25976360406265, 14.744141205953731)},
    ("KEX", "pfcf"): {"current": 18.820674905294396, "pct": 47.1, "history": (
        15.219537371074868, 14.918926859768233, 33.91801730664684,
        31.946240663791347, 15.961411650688953, 10.463982307634744,
        0.02034391443498324, 89.07463947076242, 20.993409074617748,
        19.263717465679267, 16.13458270987676, 54.81336427528183,
        16.137738100372335, 254.04879643289, 41.7756185586441,
        21.725725374370914, 14.595338083073443)},
    ("KEX", "pb"): {"current": 2.258868257234407, "pct": 88.2, "history": (
        1.8266576533683587, 1.8419760225541602, 1.4747070524949288,
        1.2758225383231896, 1.2362954228422287, 1.0067869626756063,
        0.0015922389346830726, 1.2512969448809779, 1.1887910483243531,
        1.4769939044991156, 1.2715664995627727, 2.0369867466708524,
        2.7914781323389133, 2.0328783941757527, 2.4835283414385483,
        2.037176106206025, 1.7643298506636516)},
    ("KEX", "ev_ebitda"): {"current": 11.137781262739837, "pct": 80.0,
                           "history": (
        9.216326872481394, 10.894635877390767, 10.386358505543223,
        12.370178348397536, 2.925054320823094, 14.261310195974014,
        15.751515884833239, 9.53789871220892, 6.377893708591547,
        8.190429217513195, 10.585602520066798, 8.960576544216023,
        9.964842008006082, 7.989812620060537, 6.320346865525)},
    # TTAN : `n` vaut 2, donc `min` et `max` SONT les deux valeurs.
    ("TTAN", "pfcf"): {"current": 63.60580707132993, "pct": 0.0, "history": (
        68.64415132137972, 130.26212815535771)},
    ("TTAN", "pb"): {"current": 4.396551232210336, "pct": 50.0, "history": (
        2.977900587075143, 4.744810921707161)},
}

SEP = "=" * 76


def _fr(value: float, digits: int = 4) -> str:
    """Format FR : virgule décimale, espace insécable fin pour les milliers."""
    text = f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")
    return text


def _fr_pct(value: float, digits: int = 4) -> str:
    return f"{'+' if value >= 0 else ''}{_fr(value, digits)} %"


def _fr_date(value: date | str) -> str:
    when = value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
    return when.strftime("%d/%m/%Y")


# ---------------------------------------------------------------------------
# collecte — la SEULE sous-mesure qui touche le réseau
# ---------------------------------------------------------------------------


def collecte(args: argparse.Namespace) -> list[str]:
    import asyncio

    from app.services.yfinance_service import YFinanceService

    class _NoCache:
        enabled = False

        async def get(self, key: str) -> None:
            return None

        async def set(self, key: str, value: Any, ttl: int) -> None:
            return None

        @staticmethod
        def build_key(namespace: str, *parts: Any) -> str:
            return ":".join([namespace, *(str(p) for p in parts)])

    async def _run() -> dict[str, Any]:
        svc = YFinanceService(_NoCache())
        out: dict[str, Any] = {}
        try:
            for symbol in PANEL_ALL:
                out[symbol] = {
                    "daily": await svc.get_history(
                        symbol, period="1y", interval="1d", auto_adjust=False
                    ),
                    "hourly": await svc.get_history(
                        symbol, period="7d", interval="1h", auto_adjust=False
                    ),
                }
        finally:
            await svc.close()
        return out

    data = asyncio.run(_run())
    path = Path(args.series)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return [
        "## collecte",
        "",
        f"séries figées dans {path}",
        *(
            f"  {s:8s} {len(data[s]['daily']):4d} barres 1d, "
            f"{len(data[s]['hourly']):3d} barres 1h"
            for s in PANEL_ALL
        ),
    ]


# ---------------------------------------------------------------------------
# perimetre — QUI sert ce prix
# ---------------------------------------------------------------------------


def perimetre(args: argparse.Namespace) -> list[str]:
    import asyncio

    from app.cache import Cache
    from app.config import CACHE_TTL
    from app.main import app
    from app.mcp_server import build_server
    from app.services import relative_valuation as rv, relative_value

    lines = ["## perimetre", ""]

    # 1. Les sites d'appel du prix COURANT, lus dans le module.
    source = (REPO / "app/services/relative_valuation.py").read_text(
        encoding="utf-8"
    )
    latest = [
        i + 1 for i, line in enumerate(source.splitlines())
        if 'at="latest"' in line
    ]
    lines += [
        "### 1. Les appels `at=\"latest\"` — les SEULS à servir un prix courant",
        "",
        f"lignes : {', '.join(str(n) for n in latest)}  (total {len(latest)})",
        "",
        "  `compute_valuation_bands`  -> /ticker/{s}/valuation-bands",
        "  `current_multiples`        -> /ticker/{s}/relative-valuation",
        "                                (la cible ET ses dix pairs)",
        "  `compute_shareholder_returns` : AUCUN — toutes ses capitalisations",
        "                                sont `at=\"fiscal_year_end\"`",
        "",
    ]

    # 2. Les routes de l'OpenAPI réellement servi, et les outils MCP.
    paths = sorted(
        p for p in app.openapi()["paths"]
        if any(
            k in p
            for k in ("valuation-bands", "relative-valuation", "shareholder-returns")
        )
    )
    tools = asyncio.run(build_server().list_tools())
    names = sorted(
        t.name for t in tools
        if any(
            k in t.name
            for k in ("valuation_bands", "relative_valuation", "shareholder_returns")
        )
    )
    lines += [
        "### 2. Routes et outils MCP, lus dans `app.openapi()` et `list_tools()`",
        "",
        *(f"  route : {p}" for p in paths),
        *(f"  outil : {n}" for n in names),
        f"  (serveur MCP assemblé par `build_server()` : {len(tools)} outils)",
        "",
    ]

    # 3. Les clés de payload SERVIES, imprimées et jamais devinées.
    bands, returns = _fixture_payloads()
    lines += [
        "### 3. `sorted(d.keys())` des payloads SERVIS",
        "",
        f"  valuation_bands      : {sorted(bands)}",
        f"  .price_basis         : {sorted(bands['price_basis'])}",
        f"  .market_data         : {sorted(bands['market_data'])}",
        f"  .current             : {sorted(bands['current'])}",
        f"  .current.market_value_of_equity :"
        f" {sorted(bands['current']['market_value_of_equity'])}",
        f"  shareholder_returns  : {sorted(returns)}",
        "",
        "Les TROIS noms servis qui promettent une clôture :",
        f"  price_basis.price_series = "
        f"{bands['price_basis']['price_series']!r}",
        "  current.market_value_of_equity.price_close_split_adjusted",
        "  current.market_value_of_equity.price_date  (et `as_of`, sa copie)",
        "",
    ]

    # 4. Les deux caches, et ce que leur clé ne porte PAS.
    core = Cache.build_key(
        "relative_valuation", "MPWR", relative_value.RELATIVE_VALUATION_CACHE_VERSION
    )
    peers = Cache.build_key(
        "relative_valuation_peers", "MPWR", relative_value.PEERS_CACHE_VERSION
    )
    cutoff = rv.price_cutoff().isoformat()
    lines += [
        "### 4. Les deux payloads DÉRIVÉS sont cachés, et leur clé est MUETTE",
        "",
        f"  {core}   TTL {CACHE_TTL['relative_valuation']} s",
        f"  {peers}   TTL {CACHE_TTL['relative_valuation_peers']} s",
        f"  date de séance du jour ({cutoff}) présente dans la clé :"
        f" {cutoff in core} / {cutoff in peers}",
        "",
        "À comparer aux quatre payloads dérivés qui la portent déjà :",
        "  portfolio:risk:{version}:{cutoff}:{empreinte}",
        "  ticker:volatility:{version}:{symbole}:{cutoff}",
        "  ticker:volatility_cones:{version}:{symbole}:{cutoff}",
        "  valuation:{kind}:{version}:{symbole}:{session}:{signature}",
        "",
        "C'est le chiffre qui dicte le lot : #163 a mis la séance dans la clé",
        "de la SÉRIE, pas dans celle du MULTIPLE qui en dérive. Une lecture en",
        "séance figeait donc le prix d'une barre non close pour 86 400 s.",
        "",
        "### 5. `market_data.status` n'est PAS `not_requested` ici",
        "",
        "`quality.load_market` court-circuite sur `no_domestic_share_count` et",
        "sur `unclassified_balance_sheet` ; `relative_value._load_market` RETIRE",
        "le second et garde le premier sous une autre forme. Mesuré sur KEX le",
        "2026-10-11 : `market_data.status = \"loaded\"`, et c'est",
        "`market_value_share_basis` qui replie sur la moyenne diluée avec",
        "`no_period_end_share_count`. Le périmètre du correctif est donc PLUS",
        "LARGE que celui de `/ticker/quality`.",
    ]
    return lines


def _fixture_payloads() -> tuple[dict[str, Any], dict[str, Any]]:
    """Les deux payloads bâtis sur les fixtures RÉELLES du dépôt, hors réseau."""
    from app.services import quality, relative_valuation as rv, xbrl_facts

    root = REPO / "tests/fixtures/quality"
    facts = json.loads((root / "AAPL.json").read_text(encoding="utf-8"))
    fundamentals = xbrl_facts.extract_fundamentals(facts)
    raw = json.loads((root / "market.json").read_text(encoding="utf-8"))["AAPL"]
    closes = quality._closes(raw["history"])
    market = {
        "status": "loaded", "reason": None, "source": quality.PRICE_SOURCE,
        "price_series": quality.PRICE_SERIES, "quote_currency": raw["currency"],
        "history_start": closes[0][0], "history_end": closes[-1][0],
        "closes": closes, "splits": quality._splits(raw["splits"]),
    }
    return (
        rv.compute_valuation_bands(fundamentals, market),
        rv.compute_shareholder_returns(fundamentals, market),
    )


# ---------------------------------------------------------------------------
# injection — le chemin intraséance RÉEL contre la vraie clôture
# ---------------------------------------------------------------------------


def injection(args: argparse.Namespace) -> list[str]:
    data = _series(args)
    lines = ["## injection", ""]

    for symbol in ("MPWR", "RS"):
        ref = SERVED[symbol]
        daily = {str(r["Date"])[:10]: float(r["Close"]) for r in data[symbol]["daily"]}
        bars = sorted(
            (datetime.fromisoformat(str(r["Datetime"])), float(r["Close"]))
            for r in data[symbol]["hourly"]
            if datetime.fromisoformat(str(r["Datetime"])).date() == SESSION
        )
        served_price = ref["price"]
        bounded = daily[PREVIOUS_SESSION.isoformat()]

        lines += [
            f"### {symbol} — séance du {_fr_date(SESSION)}, bougies 1 h réelles",
            "",
            f"actions servies : {_fr(ref['shares'], 0)}   "
            f"prix servi : {_fr(served_price)}   "
            f"capitalisation servie : {_fr(ref['market_value'], 2)}",
            "",
            "| instant | prix | capitalisation | P/E | écart P/E | écart relatif |",
            "|---|---:|---:|---:|---:|---:|",
        ]

        rows: list[tuple[str, float]] = [("SERVI (vraie clôture)", served_price)]
        rows += [(b.strftime("%H:%M"), c) for b, c in bars]
        rows.append((f"BORNÉ (clôture du {_fr_date(PREVIOUS_SESSION)})", bounded))

        worst_pe = 0.0
        worst_cap = 0.0
        for label, price in rows:
            factor = price / served_price
            cap = ref["market_value"] * factor
            pe = ref["multiples"]["pe"] * factor
            gap = pe - ref["multiples"]["pe"]
            rel = (factor - 1.0) * 100.0
            worst_pe = max(worst_pe, abs(gap))
            worst_cap = max(worst_cap, abs(cap - ref["market_value"]))
            lines.append(
                f"| {label} | {_fr(price)} | {_fr(cap, 0)} | {_fr(pe)} | "
                f"{_fr(gap)} | {_fr_pct(rel, 3)} |"
            )

        lines += [
            "",
            f"**Erreur relative max sur le P/E servi : "
            f"{_fr(100.0 * worst_pe / ref['multiples']['pe'], 3)} %.** "
            f"Écart max de capitalisation : {_fr(worst_cap, 0)} USD.",
            "",
            "Les trois multiples sont EXACTEMENT 1:1 en prix "
            "(`capitalisation / base publiée`) :",
            *(
                f"  {name:5s} servi {_fr(value)}  -> "
                f"borné {_fr(value * bounded / served_price)}"
                for name, value in ref["multiples"].items()
            ),
            "",
            "`ev_ebitda` ne l'est PAS : l'écart passe intégralement dans la",
            "valeur d'entreprise, donc le multiple absorbe la dette nette.",
            "",
        ]

    lines += [
        "### Amplitude intraséance RÉELLE et SIGNÉE, panel complet",
        "",
        "| symbole | séances | barres | plus basse | plus haute |",
        "|---|---:|---:|---:|---:|",
    ]
    worst_us = 0.0
    for symbol in PANEL_ALL:
        daily = {str(r["Date"])[:10]: float(r["Close"]) for r in data[symbol]["daily"]}
        by_day: dict[str, list[float]] = defaultdict(list)
        for row in data[symbol]["hourly"]:
            when = datetime.fromisoformat(str(row["Datetime"]))
            by_day[when.date().isoformat()].append(float(row["Close"]))
        devs = [
            (c / daily[day] - 1.0) * 100.0
            for day, closes in by_day.items() if day in daily
            for c in closes
        ]
        if not devs:
            continue
        if symbol in PANEL_US:
            worst_us = max(worst_us, abs(min(devs)), abs(max(devs)))
        lines.append(
            f"| {symbol} | {len(by_day)} | {len(devs)} | "
            f"{_fr_pct(min(devs), 3)} | {_fr_pct(max(devs), 3)} |"
        )
    lines += [
        "",
        f"**Amplitude intraséance max sur les lignes US : "
        f"{_fr(worst_us, 3)} %.** C'est la borne de ce qu'une bougie partielle "
        "peut valoir sur ce panel, et c'est elle qu'on compare aux seuils de "
        "percentile — signe par signe, un percentile ne montant que si le prix "
        "monte.",
    ]
    return lines


# ---------------------------------------------------------------------------
# percentile — le seul bord qui peut BASCULER, et il bascule deux fois
# ---------------------------------------------------------------------------


def percentile(args: argparse.Namespace) -> list[str]:
    from app.services.relative_valuation import percentile_of

    amplitude = _amplitudes(args) if args.series else {}
    total = len(PANEL_DISTRIBUTIONS)
    lines = [
        "## percentile",
        "",
        "Panel NOMMÉ et DIMENSIONNÉ : les CINQ lignes US de la watchlist réelle",
        "(MPWR, RS, ARDX, KEX, TTAN), relevées en production le 2026-10-11.",
        f"**{total} multiples y portent un percentile servi**, et les "
        f"{total} ont été",
        "relus avec leur distribution COMPLÈTE.",
        "",
        "La comparaison est SIGNÉE : un percentile monte si le prix monte, donc",
        "un seuil positif se compare à l'amplitude intraséance HAUTE de la même",
        "ligne, un seuil négatif à son amplitude BASSE. Les deux sont mesurées",
        "sur les cinq séances réelles du 05 au 09/10/2026, bougies 1 h.",
        "",
        "| symbole | multiple | n | pct servi | seuil bas | seuil haut |"
        " ampl. basse | ampl. haute | bord |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    active: list[str] = []
    for (symbol, name), block in sorted(PANEL_DISTRIBUTIONS.items()):
        values = sorted(block["history"])
        current = block["current"]
        recomputed = percentile_of(values, current)
        if recomputed != block["pct"]:
            raise SystemExit(
                f"{symbol}/{name} : percentile recalculé {recomputed} != "
                f"percentile servi {block['pct']} — distribution incomplète"
            )
        above = [v for v in values if v > current]
        below = [v for v in values if v <= current]
        up = (min(above) / current - 1.0) * 100.0 if above else None
        down = (max(below) / current - 1.0) * 100.0 if below else None
        low, high = amplitude.get(symbol, (None, None))
        crossed = (
            (up is not None and high is not None and up <= high)
            or (down is not None and low is not None and down >= low)
        )
        if crossed:
            active.append(f"{symbol} {name}")
        lines.append(
            f"| {symbol} | {name} | {len(values)} | {_fr(block['pct'], 1)} | "
            f"{'—' if down is None else _fr_pct(down, 4)} | "
            f"{'—' if up is None else _fr_pct(up, 4)} | "
            f"{'—' if low is None else _fr_pct(low, 3)} | "
            f"{'—' if high is None else _fr_pct(high, 3)} | "
            f"{'**ACTIF**' if crossed else 'conditionnel'} |"
        )

    interior = sum(
        1 for b in PANEL_DISTRIBUTIONS.values() if 0.0 < b["pct"] < 100.0
    )
    lines += [
        "",
        f"**{len(active)} des {total} percentiles servis sont des bords "
        f"ACTIFS** : "
        f"{', '.join(active) if active else 'aucun'}.",
        "",
        "Leur seuil est franchi par l'amplitude intraséance RÉELLEMENT mesurée",
        "sur la même ligne, et de loin : **ARDX `pb` à +0,0273 %** contre des",
        "bougies à +1,687 %, **KEX `pe` à −0,0109 %** contre −1,340 %, et",
        "**MPWR `pfcf` à +1,5318 %** contre +3,077 %. Un multiple courant",
        "distant de trois centièmes de pourcent de la barre voisine de sa propre",
        "distribution n'a pas besoin d'un krach pour changer de percentile.",
        "",
        f"Les {total - len(active)} autres ne sont PAS franchis sur le panel "
        "mesuré.",
        "**On ne généralise pas : « aucun sur le panel mesuré » ne veut pas dire",
        f"« jamais », et « actif sur {len(active)} multiples » ne veut pas dire",
        "« toujours ».** Les deux faits tiennent ensemble — un percentile peut",
        "être conditionnel sur un émetteur et actif sur un autre, parce que ce",
        "qui le décide n'est pas la volatilité mais la DISTANCE à la barre",
        "voisine de l'histoire.",
        "",
        "### Ce que cette mesure a coûté, et pourquoi elle ne pouvait pas être "
        "plus courte",
        "",
        "Un percentile à **0** ou à **100** a son seuil DANS les champs servis :",
        "c'est `min` ou `max`. Un percentile **strictement entre les deux** ne",
        "l'a pas — `min`/`q1`/`median`/`q3`/`max` ne donnent pas la barre",
        f"voisine. Sur les {total} cas du panel, **{interior} sont intérieurs** "
        "et ont",
        f"exigé une relecture `years` complète. **Les {len(active)} bords actifs "
        f"sont TOUS",
        f"dans ces {interior}.** Une mesure bornée aux quantiles servis aurait "
        "donc conclu",
        "« aucun bord actif » — et se serait trompée trois fois.",
    ]
    return lines


def _amplitudes(args: argparse.Namespace) -> dict[str, tuple[float, float]]:
    """Amplitude intraséance SIGNÉE par symbole : (plus basse, plus haute)."""
    data = _series(args)
    out: dict[str, tuple[float, float]] = {}
    for symbol in PANEL_ALL:
        daily = {str(r["Date"])[:10]: float(r["Close"]) for r in data[symbol]["daily"]}
        devs = []
        for row in data[symbol]["hourly"]:
            when = datetime.fromisoformat(str(row["Datetime"])).date().isoformat()
            if when in daily:
                devs.append((float(row["Close"]) / daily[when] - 1.0) * 100.0)
        if devs:
            out[symbol] = (min(devs), max(devs))
    return out


# ---------------------------------------------------------------------------
# bordure — les trois règles candidates, heure par heure
# ---------------------------------------------------------------------------


def bordure(args: argparse.Namespace) -> list[str]:
    from app.services.relative_valuation import price_cutoff
    from app.services.risk import last_closed_session_date
    from app.services.watchlist import session_cutoff

    rules: dict[str, Callable[[datetime], date]] = {
        "retenue (New York 16:00)": price_cutoff,
        "#162 (calendaire UTC-1j)": session_cutoff,
        "aucune borne": lambda now: date(2099, 1, 1),
    }
    start = datetime(2026, 10, 9, 0, 0, tzinfo=timezone.utc)
    lines = [
        "## bordure",
        "",
        "### A. Les deux règles existantes, heure par heure sur une séance",
        "",
        "| instant UTC | instant ET | retenue | #162 calendaire | écart |",
        "|---|---|---|---|---|",
    ]
    disagree = 0
    for hour in range(24):
        now = start + timedelta(hours=hour)
        mine = price_cutoff(now)
        theirs = session_cutoff(now)
        disagree += mine != theirs
        et = now.astimezone(timezone(timedelta(hours=-4)))
        lines.append(
            f"| {now.strftime('%H:%M')} | {et.strftime('%H:%M')} | "
            f"{_fr_date(mine)} | {_fr_date(theirs)} | "
            f"{'DIFFÈRENT' if mine != theirs else '—'} |"
        )
    lines += [
        "",
        f"**Les deux règles divergent {disagree} h sur 24**, exactement la "
        "fenêtre",
        "16:00 ET -> 00:00 UTC. Appliquer la règle calendaire de #162 ici "
        "coûterait",
        f"donc **{disagree} h de retard de plus** par séance en heure d'été "
        "(3 h en",
        "heure d'hiver), sur une population de symboles qui est "
        "ENTIÈREMENT américaine",
        "par construction — `_require_us_coverage` impose `^[A-Z]{1,5}$`.",
        "",
        "### B. Pourquoi la règle de New York n'approxime RIEN ici",
        "",
        "`risk._MARKET_CLOSE_LOCAL` porte DEUX entrées — New York 16:00 et "
        "Berlin",
        "18:00 — et une place absente retombe sur « hier ». C'est ce repli qui",
        "interdisait à #163 d'employer cette fonction en BORDURE sur la "
        "watchlist :",
        "`6525.T` y aurait pris un jour de retard PERMANENT. Ici la place est",
        "tabulée, donc le repli n'est jamais atteint.",
        "",
        "Ce que la règle coûte, et il est NOMMÉ : le seuil est à 16:00 PILE, "
        "quand",
        "le dépôt mesure lui-même un dernier print régulier à 16:00:03",
        "(`risk.py:272-276`). **Trois secondes par séance.** La table n'est pas",
        "élargie par ce lot.",
        "",
        "### C. La règle réemployée existait déjà — c'est la TROISIÈME",
        "",
        "  1. `risk.last_closed_session_date`    — horloge de place, tabulée",
        "  2. `watchlist.session_cutoff`         — calendaire, sans table (#162)",
        "  3. `valuation.current_session`        — New York, justifiée par la "
        "gate",
        "",
        "La troisième sert déjà `/cost-of-capital` et `/dcf`, sous la MÊME gate",
        "`_require_us_coverage` et avec la MÊME justification écrite. Ce lot ne",
        "crée pas une quatrième règle : `relative_valuation.price_cutoff` "
        "délègue",
        "à `last_closed_session_date` comme elle, et dit pourquoi.",
        "",
        f"  valeur du jour : price_cutoff() = {_fr_date(price_cutoff())} "
        f"(= last_closed_session_date())",
        f"  assertion : {price_cutoff() == last_closed_session_date()}",
    ]
    return lines


# ---------------------------------------------------------------------------
# invariance — ce qui NE bouge pas
# ---------------------------------------------------------------------------


def invariance(args: argparse.Namespace) -> list[str]:
    from app.services import quality, relative_valuation as rv, xbrl_facts
    from app.services import quality_scores

    root = REPO / "tests/fixtures/quality"
    facts = json.loads((root / "AAPL.json").read_text(encoding="utf-8"))
    fundamentals = xbrl_facts.extract_fundamentals(facts)
    raw = json.loads((root / "market.json").read_text(encoding="utf-8"))["AAPL"]
    closes = quality._closes(raw["history"])
    market = {
        "status": "loaded", "reason": None, "source": quality.PRICE_SOURCE,
        "price_series": quality.PRICE_SERIES, "quote_currency": raw["currency"],
        "history_start": closes[0][0], "history_end": closes[-1][0],
        "closes": closes, "splits": quality._splits(raw["splits"]),
    }
    far = date(2099, 1, 1)

    lines = ["## invariance", ""]

    # 1. /shareholder-returns ne demande JAMAIS le prix courant.
    seen: list[str] = []
    real = rv.capitalisation

    def spy(*a: Any, **k: Any):
        seen.append(k.get("at", "fiscal_year_end"))
        return real(*a, **k)

    rv.capitalisation = spy  # type: ignore[assignment]
    try:
        rv.compute_shareholder_returns(fundamentals, market)
    finally:
        rv.capitalisation = real  # type: ignore[assignment]

    lines += [
        "### 1. `/shareholder-returns` ne croise AUCUN prix courant",
        "",
        f"  appels à `capitalisation` : {len(seen)}",
        f"  valeurs de `at` observées : {sorted(set(seen))}",
        "",
        "Le brief de ce chantier la comptait parmi les deux routes affectées.",
        "**Elle ne l'est pas** : son seul contact avec la série de prix est",
        "`market_data.history_end`, un en-tête décalé de +1 jour qui ne borne",
        "aucun calcul en aval.",
        "",
    ]

    # 2. L'Altman Z ne peut jamais choisir une barre du jour.
    series = quality_scores._Series(fundamentals)
    normalised = rv.normalise_market(market)
    lines += [
        "### 2. L'Altman Z de `/ticker/quality` est INATTEIGNABLE par ce défaut",
        "",
        "| exercice | fin d'exercice | clôture choisie | postérieure ? |",
        "|---|---|---|---|",
    ]
    for year, period_end in ((2025, "2025-09-27"), (2024, "2024-09-28"),
                             (2023, "2023-09-30")):
        mv, _ = quality_scores.market_value_of_equity(
            series, year, period_end, normalised, "USD"
        )
        chosen = (mv or {}).get("price_date")
        later = bool(chosen and chosen > period_end)
        lines.append(
            f"| {year} | {_fr_date(period_end)} | "
            f"{'—' if chosen is None else _fr_date(chosen)} | "
            f"{'OUI' if later else 'non'} |"
        )
    lines += [
        "",
        "`bisect_right` sur la FIN D'EXERCICE, plus un écart maximal de",
        f"`PRICE_MAX_GAP_DAYS` = {quality_scores.PRICE_MAX_GAP_DAYS} jours : une "
        "barre datée",
        "d'aujourd'hui n'est jamais candidate. `/ticker/quality` ne voit donc",
        "bouger que `history_end`.",
        "",
    ]

    # 3. La règle réelle ne déplace rien sur la fixture.
    under_rule = rv.compute_valuation_bands(fundamentals, market)
    unbounded = rv.compute_valuation_bands(fundamentals, market, until=far)
    under_rule["price_basis"].pop("price_cutoff")
    unbounded["price_basis"].pop("price_cutoff")
    lines += [
        "### 3. Sous la règle RÉELLE, la fixture du dépôt ne bouge pas",
        "",
        f"  dernière clôture de la fixture : {_fr_date(max(d for d, _ in closes))}",
        f"  borne du jour                  : {_fr_date(rv.price_cutoff())}",
        f"  payload identique à l'ancien   : {under_rule == unbounded}",
        "",
        "**C'est la mesure qui décide du sort de "
        "`tests/test_relative_valuation.py:516`** :",
        "sa fixture ne tombe PAS. Son intention survit à la bordure, et sa",
        "dernière ligne reste éligible parce qu'elle précède la borne de plus",
        "d'un an. Un test littéral peut donc survivre à un changement qui aurait",
        "dû le déplacer — le symétrique de la leçon de",
        "`tests/test_portfolio_dca.py:490`, et aussi peu rassurant. Il est "
        "rouvert",
        "sur son intention plutôt que laissé muet.",
    ]
    return lines


# ---------------------------------------------------------------------------
# Plomberie
# ---------------------------------------------------------------------------

MESURES: dict[str, Callable[[argparse.Namespace], list[str]]] = {
    "collecte": collecte,
    "perimetre": perimetre,
    "injection": injection,
    "percentile": percentile,
    "bordure": bordure,
    "invariance": invariance,
}


def _series(args: argparse.Namespace) -> dict[str, Any]:
    if not args.series:
        raise SystemExit(
            "--series est obligatoire pour cette sous-mesure : elle rejoue des "
            "séries déjà figées et n'émet aucun appel réseau. "
            "`collecte` les produit."
        )
    return json.loads(Path(args.series).read_text(encoding="utf-8"))


def _names(mesure: str) -> Iterable[str]:
    if mesure == "all":
        # `collecte` est exclue d'`all` : elle est la seule à toucher le réseau,
        # et un rejeu ne doit jamais réécrire sa propre entrée.
        return tuple(n for n in MESURES if n != "collecte")
    return (mesure,)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesure", choices=(*MESURES, "all"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--series", default=None)
    args = parser.parse_args()

    from app.services.relative_valuation import price_cutoff

    lines = [
        "# mesure du multiple COURANT et de sa bordure de clôture",
        f"# sous-mesure(s) : {args.mesure}",
        f"# lancée le {datetime.now(tz=timezone.utc).date().isoformat()} (UTC) "
        f"depuis {REPO}",
        f"# borne du jour : price_cutoff() = {price_cutoff().isoformat()}",
        "",
    ]
    for name in _names(args.mesure):
        lines.append(SEP)
        lines.extend(MESURES[name](args))
        lines.append("")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"trace déposée dans {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
