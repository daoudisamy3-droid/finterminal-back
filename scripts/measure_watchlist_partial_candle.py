"""Mesure la bougie partielle du jour dans la watchlist, et le prix de sa bordure.

Décision : `docs/watchlist-cloture.md`. Mesures : `docs/phase0/watchlist-cloture.md`.

## Invocation — POSITIONNELLE, comme les deux plus gros `measure_*` du dépôt

    python -m scripts.measure_watchlist_partial_candle collecte  --out trace.txt \\
        --series series.json
    python -m scripts.measure_watchlist_partial_candle injection --out trace.txt \\
        --series series.json
    python -m scripts.measure_watchlist_partial_candle all       --out trace.txt \\
        --series series.json

`measure_cvm_bresil.py` et `measure_devise_dcf.py` prennent tous deux leur
sous-mesure en PREMIER ARGUMENT POSITIONNEL, avec un `--out` obligatoire. On ne
crée pas une septième convention pour un septième script.

## Les six sous-mesures

| sous-mesure | réseau | ce qu'elle établit |
|---|---|---|
| `collecte`  | **oui** | fige les séries réelles : 1 an en `1d` + 7 jours en `1h` |
| `textes`    | non | OÙ la promesse « c'est une clôture » est RÉELLEMENT servie |
| `injection` | non | les 16 champs servis, instant intraséance par instant |
| `chart`     | non | la contagion de la bougie d'UNE série au calendrier UNION |
| `parse`     | non | les 26 cas de ligne dans les TROIS `parse_closes` homonymes |
| `fenetre`   | non | le retard que la bordure coûte, par fuseau réellement servi |

**Cinq des six ne touchent pas le réseau** : elles rejouent `--series`. C'est
la règle du dépôt — une mesure qui exige un appel sortant se périme le jour où
la source tombe.

## Le protocole d'injection, et pourquoi il n'invente aucun prix

La mesure a été faite un **samedi**, toutes places fermées : aucune bougie
partielle ne circulait, donc tout se mesure par injection. On ne fabrique
aucune valeur pour autant :

1. `SERVI` = `build_metrics(parse_closes(série réelle))` **sans borne** — et il
   a été vérifié identique au payload que la production servait ;
2. `BORNÉ` = la même série privée de sa dernière séance. C'est ce qu'un
   lecteur qui borne aurait servi pendant cette séance ;
3. `INJECTÉ` = `BORNÉ` + UNE barre datée de cette séance, dont le `Close` est
   le prix intraséance **réellement coté** à cette heure-là (bougies `1h` de la
   source). Sept bougies par ligne, six lignes : **42 instants réels**.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from app.services.watchlist import (  # noqa: E402
    SESSION_BOUNDARY,
    build_coverage,
    build_metrics,
    parse_closes,
    session_cutoff,
)

#: Les six lignes réellement suivies au 2026-10-11, lues en production.
#: Cinq places US sur six, ZÉRO ligne européenne — donc la « protection
#: accidentelle » par rejet des `NaN` (yfinance en rend un sur la séance du
#: jour des places européennes) ne protège aucune ligne servie.
SYMBOLS = ("6525.T", "RS", "MPWR", "KEX", "ARDX", "TTAN")
BENCHMARK = "^GSPC"

#: Les seize champs SERVIS par ligne : les douze de `build_metrics` plus les
#: quatre de `build_coverage` qu'une ligne porte dans son bloc `coverage`.
COVERAGE_FIELDS = ("sessions", "window_end", "span_days", "covers_one_year")

#: Heures de clôture locales, UNIQUEMENT pour chiffrer le prix de la bordure.
#: Elles n'entrent dans aucun code servi — c'est tout l'intérêt d'une bordure
#: calendaire, et les recopier dans `app/` serait importer la table que la
#: décision refuse.
VENUES = (
    ("XJPX", "Asia/Tokyo", time(15, 0)),
    ("XNYS", "America/New_York", time(16, 0)),
    ("XNAS", "America/New_York", time(16, 0)),
)
#: Une séance ouvrée par régime d'heure d'été / d'hiver.
REFERENCE_SESSIONS = (date(2026, 10, 9), date(2026, 1, 15))


# ---------------------------------------------------------------------------
# Outils communs
# ---------------------------------------------------------------------------


def _row_date(row: dict[str, Any]) -> datetime:
    raw = (
        row.get("Date")
        or row.get("date")
        or row.get("index")
        or row.get("Datetime")
    )
    return datetime.fromisoformat(str(raw))


def _served(closes: list[tuple[date, float]]) -> dict[str, Any]:
    """Les seize champs servis, à plat, pour une série déjà bornée."""
    out: dict[str, Any] = dict(build_metrics(closes))
    coverage = build_coverage(closes)
    for key in COVERAGE_FIELDS:
        out[f"coverage.{key}"] = coverage[key]
    return out


def _load_series(path: Path) -> dict[str, dict[str, list[dict[str, Any]]]]:
    if not path.exists():
        raise SystemExit(
            f"{path} absent : lancer d'abord la sous-mesure `collecte` "
            "(c'est la seule qui touche le réseau)."
        )
    return json.loads(path.read_text(encoding="utf-8"))


def _fr(value: float, decimals: int = 2) -> str:
    """Un nombre au format FR : virgule décimale, espace fin pour les milliers."""
    text = f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",")
    return text


# ---------------------------------------------------------------------------
# `collecte` — la seule sous-mesure qui touche le réseau
# ---------------------------------------------------------------------------


def measure_collecte(series_path: Path) -> list[str]:
    """Fige les séries réelles : 1 an en `1d`, puis 7 jours en `1h`.

    `auto_adjust=False`, exactement comme `watchlist.load_series` : la colonne
    servie est une clôture ajustée des SPLITS et pas des dividendes, et une
    série ajustée des dividendes passe sous les prix réellement cotés.
    """
    import yfinance as yf

    lines = ["# collecte — séries réelles, auto_adjust=False"]
    out: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for symbol in (*SYMBOLS, BENCHMARK):
        ticker = yf.Ticker(symbol)
        daily = ticker.history(period="1y", interval="1d", auto_adjust=False)
        hourly = ticker.history(period="7d", interval="1h", auto_adjust=False)
        blocks = {}
        for name, frame in (("daily", daily), ("hourly", hourly)):
            frame = frame.reset_index()
            records = json.loads(frame.to_json(orient="records", date_format="iso"))
            # `to_json` rend des millisecondes epoch sur certaines versions :
            # on normalise la date en ISO, jamais en nombre.
            blocks[name] = records
            lines.append(f"  {symbol:8s} {name:6s} {len(records):4d} barres")
        out[symbol] = blocks
    series_path.write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    lines.append(f"# écrit {series_path}")
    return lines


# ---------------------------------------------------------------------------
# `textes` — OÙ la promesse est SERVIE
# ---------------------------------------------------------------------------

#: Les motifs qu'on cherche dans les textes réellement servis. Le premier est
#: la phrase MESURÉE FAUSSE, retirée le 2026-10-11.
PATTERNS = (
    "ne bouge pas en séance",
    "CLÔTURE",
    "clôture datée",
    "session_boundary",
    "séance EN COURS",
    "cachée 24 h",
)


def measure_textes() -> list[str]:
    """Balaie le VRAI OpenAPI et le VRAI `list_tools()`, pas des docstrings relues.

    **Le piège est ici, et il a été payé** : une sonde qui n'enregistre que
    `mcp_tools_data.register` et `mcp_tools_ticker.register` balaie **70**
    outils en croyant en balayer 80. Il en manque dix —
    `mcp_tools_data.register_discovery` (9) et l'outil `health`, déclaré dans
    `app/mcp_server.py`. Seul `build_server()` assemble ce que l'agent reçoit.
    """
    from mcp.server.fastmcp import FastMCP

    from app.main import app
    from app.mcp_server import build_server
    from app.mcp_tools_data import register as register_data
    from app.mcp_tools_ticker import register as register_ticker
    from app.services import watchlist as W
    from app.services import watchlist_chart as WC

    lines = ["# textes — ce que l'appelant LIT réellement"]

    schema = app.openapi()
    operations: dict[str, str] = {}
    for path, methods in schema["paths"].items():
        for verb, operation in methods.items():
            operations[f"openapi {verb.upper()} {path}"] = "\n".join(
                [operation.get("summary") or "", operation.get("description") or ""]
            )
    lines.append(f"  OpenAPI        : {len(operations)} opérations balayées")

    tools = {t.name: (t.description or "") for t in asyncio.run(build_server().list_tools())}
    partial = FastMCP("partiel")
    register_ticker(partial)
    register_data(partial)
    n_partial = len(asyncio.run(partial.list_tools()))
    lines.append(f"  list_tools()   : {len(tools)} outils balayés (build_server)")
    lines.append(
        f"  assemblée PARTIELLE (data+ticker seuls) : {n_partial} outils, "
        f"soit {len(tools) - n_partial} MANQUANTS — register_discovery + health"
    )

    served = {
        **operations,
        **{f"mcp tool {name}": text for name, text in tools.items()},
        "note du payload /watchlist": W.build_payload([])["note"],
        "note du payload /watchlist/chart": WC.build_payload(
            [], [], benchmark_symbol=BENCHMARK, total=0, count=0
        )["note"],
        "docstring du module watchlist": W.__doc__ or "",
        "docstring de parse_closes": parse_closes.__doc__ or "",
    }

    lines.append("")
    lines.append("  OÙ CHAQUE MOTIF EST SERVI")
    for pattern in PATTERNS:
        where = [name for name, text in served.items() if pattern in text]
        lines.append(f"    « {pattern} » : {len(where)} endroit(s)")
        for name in where:
            lines.append(f"        - {name}")

    lines.append("")
    lines.append("  LES DEUX CONSTANTES, ET LA CLÉ DE CACHE DE LA SÉRIE")
    from app.cache import Cache
    from app.config import CACHE_TTL

    lines.append(f"    WATCHLIST_SHAPE_VERSION = {W.WATCHLIST_SHAPE_VERSION!r}")
    lines.append(f"    CHART_SHAPE_VERSION     = {WC.CHART_SHAPE_VERSION!r}")
    lines.append(f"    SESSION_BOUNDARY        = {SESSION_BOUNDARY!r}")
    lines.append(
        f"    TTL de la SÉRIE (ohlcv_daily) = {CACHE_TTL['ohlcv_daily']} s "
        f"= {CACHE_TTL['ohlcv_daily'] // 3600} h"
    )
    lines.append(f"    TTL d'un PRIX (quote)         = {CACHE_TTL['quote']} s")
    key = Cache.build_key("yfinance", "history_1y_1d_raw", "RS")
    lines.append(f"    clé de cache de la série      = {key!r}")
    lines.append(
        "    -> aucune `shape_version` dans la clé : le payload n'est pas "
        "caché, il est reconstruit à chaque appel."
    )
    lines.append(
        "    -> la clé ne porte NI date de séance NI horloge : une série tirée "
        "en séance vit 24 h. CE DÉFAUT N'EST PAS CELUI QUE CE SCRIPT MESURE."
    )
    return lines


# ---------------------------------------------------------------------------
# `injection` — les 42 instants, les 16 champs
# ---------------------------------------------------------------------------


def measure_injection(series_path: Path, session: date) -> list[str]:
    data = _load_series(series_path)
    lines = [
        "# injection — 16 champs servis, instant intraséance par instant",
        f"# séance injectée : {session.isoformat()}",
    ]
    total_instants = 0
    total_inverted = 0

    for symbol in SYMBOLS:
        blocks = data.get(symbol)
        if blocks is None:
            lines.append(f"  {symbol} : absent de {series_path.name}")
            continue
        daily = blocks["daily"]
        closes_real = parse_closes(daily, session)
        if not closes_real or closes_real[-1][0] != session:
            lines.append(
                f"  {symbol} : la série ne finit pas sur {session} — "
                f"dernière séance {closes_real[-1][0] if closes_real else None}"
            )
            continue

        intraday = sorted(
            (_row_date(row), float(row["Close"]))
            for row in blocks["hourly"]
            if row.get("Close") is not None
            and math.isfinite(float(row["Close"]))
            and _row_date(row).date() == session
        )
        bounded_rows = [r for r in daily if _row_date(r).date() < session]
        closes_bounded = parse_closes(bounded_rows, session)

        f_servi = _served(closes_real)
        f_borne = _served(closes_bounded)

        lines.append("")
        lines.append("#" * 76)
        lines.append(
            f"# {symbol} : {len(closes_real)} séances, clôture RÉELLE du "
            f"{session} = {f_servi['last_close']}"
        )
        lines.append(
            f"#   BORNÉ : last_close={f_borne['last_close']} "
            f"({f_borne['last_close_date']}), "
            f"change_1d_pct={f_borne['change_1d_pct']}"
        )
        lines.append(f"#   {len(intraday)} bougies 1 h sur la séance")
        lines.append("#" * 76)

        rows: list[tuple[datetime, float, dict[str, Any]]] = []
        for stamp, price in intraday:
            partial = dict(next(r for r in daily if _row_date(r).date() == session))
            partial["Close"] = price
            rows.append(
                (stamp, price, _served(parse_closes(bounded_rows + [partial], session)))
            )
        if not rows:
            lines.append("  aucune bougie horaire — injection impossible")
            continue

        lines.append(
            f"{'heure locale':>18} {'px':>11} {'last_close':>11} {'chg1d%':>9} "
            f"{'chg1mo%':>9} {'chg1y%':>9} {'high52':>11} {'low52':>11} "
            f"{'pos52%':>8} {'win_end':>11} {'sess':>5}"
        )
        for stamp, price, served in rows:
            lines.append(
                f"{stamp.strftime('%m-%d %H:%M%z'):>18} {price:11.4f} "
                f"{served['last_close']:11.4f} "
                f"{served['change_1d_pct']:9.4f} {served['change_1mo_pct']:9.4f} "
                f"{served['change_1y_pct']:9.4f} {served['high_52w']:11.4f} "
                f"{served['low_52w']:11.4f} {served['position_in_52w_pct']:8.3f} "
                f"{str(served['coverage.window_end']):>11} "
                f"{served['coverage.sessions']:5d}"
            )

        lines.append("")
        lines.append("  CHAMP PAR CHAMP — BOUGE / fixe, et l'amplitude mesurée")
        for field in _served(closes_real):
            values = [served[field] for _, _, served in rows]
            moved = any(value != f_borne[field] for value in values)
            numbers = [v for v in values if isinstance(v, (int, float))]
            line = (
                f"    {'BOUGE' if moved else 'fixe '} {field:26s} "
                f"borné={str(f_borne[field])[:14]:>14s} "
                f"servi={str(f_servi[field])[:14]:>14s}"
            )
            if numbers:
                line += f" injecté[{min(numbers):.6g} .. {max(numbers):.6g}]"
                if isinstance(f_borne[field], (int, float)):
                    deltas = [v - f_borne[field] for v in numbers]
                    line += f" ΔBORNÉ[{min(deltas):+.6g} .. {max(deltas):+.6g}]"
                if isinstance(f_servi[field], (int, float)):
                    deltas = [v - f_servi[field] for v in numbers]
                    line += f" ΔSERVI[{min(deltas):+.6g} .. {max(deltas):+.6g}]"
            else:
                distinct = list(dict.fromkeys(str(v) for v in values))
                line += f" injecté={distinct}"
            lines.append(line)

        changes = [served["change_1d_pct"] for _, _, served in rows]
        true_change = f_servi["change_1d_pct"]
        inverted = [c for c in changes if (c > 0) != (true_change > 0)]
        total_instants += len(changes)
        total_inverted += len(inverted)
        lines.append("")
        lines.append(
            f"  change_1d_pct servi en séance : de {changes and min(changes):+.4f} % "
            f"à {max(changes):+.4f} % (amplitude "
            f"{max(changes) - min(changes):.4f} pt)"
        )
        lines.append(
            f"  change_1d_pct VRAI de la séance = {true_change:+.4f} % ; "
            f"BORNÉ (la veille) = {f_borne['change_1d_pct']:+.4f} %"
        )
        lines.append(
            f"  instants où le SIGNE servi est l'INVERSE du signe de la vraie "
            f"séance : {len(inverted)}/{len(changes)}"
        )

    lines.append("")
    lines.append("=" * 76)
    lines.append(
        f"TOTAL : {total_inverted} instants sur {total_instants} servent le "
        f"SIGNE INVERSE de la vraie séance, soit "
        f"{_fr(100.0 * total_inverted / total_instants if total_instants else 0.0, 1)} %"
    )
    return lines


# ---------------------------------------------------------------------------
# `chart` — la contagion au calendrier UNION
# ---------------------------------------------------------------------------


def measure_chart(series_path: Path, session: date) -> list[str]:
    """La bougie d'UNE série ajoute une date à TOUTES les courbes, par report."""
    from app.services import watchlist_chart as WC

    data = _load_series(series_path)
    lines = ["# chart — contagion de la bougie d'UNE série au calendrier UNION"]

    carrier = "RS"
    intraday = sorted(
        (_row_date(row), float(row["Close"]))
        for row in data[carrier]["hourly"]
        if row.get("Close") is not None
        and math.isfinite(float(row["Close"]))
        and _row_date(row).date() == session
    )
    if not intraday:
        return lines + ["  aucune bougie horaire sur la séance"]
    stamp, price = intraday[0]
    lines.append(f"  bougie injectée : {carrier} à {stamp.isoformat()} -> {price}")

    def build(rows_by_symbol: dict[str, list[dict[str, Any]]], until: date | None):
        async def loader(_yfinance, symbols):
            return {s: ("yfinance", rows_by_symbol.get(s, [])) for s in symbols}

        class _Yf:
            """Transport seulement : les séries rendues sont les séries RÉELLES.

            Nécessaire parce que `build_chart` charge l'indice par son propre
            chemin (`load_index`), pas par le `series_loader` injecté.
            """

            async def get_history(self, symbol, **_kwargs):
                return rows_by_symbol.get(symbol, [])

        return asyncio.run(
            WC.build_chart(
                _Yf(),
                list(SYMBOLS),
                loader,
                total=len(SYMBOLS),
                benchmark_symbol=BENCHMARK,
                until=until,
            )
        )

    real = {s: data[s]["daily"] for s in (*SYMBOLS, BENCHMARK)}
    bounded = {
        s: [r for r in rows if _row_date(r).date() < session]
        for s, rows in real.items()
    }
    injected = dict(bounded)
    partial = dict(next(r for r in real[carrier] if _row_date(r).date() == session))
    partial["Close"] = price
    injected[carrier] = bounded[carrier] + [partial]

    cases = (
        ("A/SERVI   (sans borne)", real, session),
        ("B/BORNÉ   (veille)    ", bounded, session - timedelta(days=1)),
        ("C/INJECTÉ (sans borne)", injected, session),
        ("D/BORDURE (ce correctif)", injected, session - timedelta(days=1)),
    )
    payloads = {}
    for label, rows, until in cases:
        payload = build(rows, until)
        payloads[label] = payload
        lines.append(
            f"  {label} from={payload['from']} to={payload['to']} "
            f"sessions={payload['sessions']}"
        )

    lines.append("")
    lines.append("  LE DERNIER POINT, SÉRIE PAR SÉRIE, ET SES REPORTS")
    header = f"    {'série':10s}" + "".join(
        f"{label.split('/')[0]:>12s}" for label, _, _ in cases
    )
    lines.append(header + "   reports (même ordre)")
    for symbol in (*SYMBOLS, BENCHMARK):
        cells, carried = [], []
        for label, _, _ in cases:
            entry = next(
                s for s in payloads[label]["series"] if s["symbol"] == symbol
            )
            last = next((v for v in reversed(entry["values"]) if v is not None), None)
            cells.append(f"{last if last is not None else float('nan'):12.3f}")
            carried.append(str(entry["carried_forward_points"]))
        lines.append(f"    {symbol:10s}" + "".join(cells) + "   " + " ".join(carried))

    lines.append("")
    new_date = session.isoformat()
    for label in ("C/INJECTÉ (sans borne)", "D/BORDURE (ce correctif)"):
        payload = payloads[label]
        reported = [
            s["symbol"]
            for s in payload["series"]
            if new_date in s["carried_forward_dates"]
        ]
        lines.append(
            f"  {label} : {new_date} dans le calendrier = "
            f"{new_date in payload['dates']} ; séries qui y reçoivent un "
            f"REPORT nommé = {len(reported)} ({reported})"
        )
    lines.append(
        "  -> les reports SONT nommés (`carried_forward_dates`) ; le point de "
        "la série qui PORTE la bougie ne l'est pas. La bordure referme les deux."
    )
    lines.append(
        "  -> le drapeau `partial` d'une série qualifie son DÉBUT, pas sa fin : "
        "même mot, autre chose."
    )
    return lines


# ---------------------------------------------------------------------------
# `parse` — les TROIS homonymes sur 26 cas identiques
# ---------------------------------------------------------------------------

_D1 = "2026-10-08T00:00:00-04:00"
_D2 = "2026-10-09T00:00:00-04:00"

CASES: tuple[tuple[str, Any], ...] = (
    ("série nominale, deux séances", [{"Date": _D1, "Close": 100.0}, {"Date": _D2, "Close": 101.0}]),
    ("clé 'date' minuscule", [{"date": _D1, "Close": 100.0}]),
    ("clé 'index' (ce que rend reset_index sans nom)", [{"index": _D1, "Close": 100.0}]),
    ("clé 'Datetime' (payload INTRADAY 1h)", [{"Datetime": _D1, "Close": 100.0}]),
    ("clé 'close' minuscule", [{"Date": _D1, "close": 100.0}]),
    ("NaN", [{"Date": _D1, "Close": float("nan")}]),
    ("+inf", [{"Date": _D1, "Close": float("inf")}]),
    ("-inf", [{"Date": _D1, "Close": float("-inf")}]),
    ("ZÉRO", [{"Date": _D1, "Close": 0.0}]),
    ("NÉGATIF", [{"Date": _D1, "Close": -12.5}]),
    ("Close = chaîne numérique", [{"Date": _D1, "Close": "100.5"}]),
    ("Close = None", [{"Date": _D1, "Close": None}]),
    ("Date = None", [{"Date": None, "Close": 100.0}]),
    ("Date = chaîne vide", [{"Date": "", "Close": 100.0}]),
    ("Date = datetime naïf", [{"Date": datetime(2026, 10, 8), "Close": 100.0}]),
    ("Date = objet date", [{"Date": date(2026, 10, 8), "Close": 100.0}]),
    ("Date = '2026-10-08'", [{"Date": "2026-10-08", "Close": 100.0}]),
    ("Date = espace + offset", [{"Date": "2026-10-08 00:00:00-04:00", "Close": 100.0}]),
    ("Date = suffixe Z", [{"Date": "2026-10-08T00:00:00Z", "Close": 100.0}]),
    ("Date = microsecondes", [{"Date": "2026-10-08T00:00:00.123456-04:00", "Close": 100.0}]),
    ("Date = illisible", [{"Date": "huit octobre", "Close": 100.0}]),
    ("désordre chronologique", [{"Date": _D2, "Close": 101.0}, {"Date": _D1, "Close": 100.0}]),
    ("DOUBLON de date", [{"Date": _D1, "Close": 100.0}, {"Date": _D1, "Close": 999.0}]),
    ("rows = None", None),
    ("rows = []", []),
    ("ligne vide", [{}]),
)


def measure_parse() -> list[str]:
    """Les trois `parse_closes` homonymes, nourris de lignes IDENTIQUES.

    Ils sont TROIS, pas deux : `risk.py`, `watchlist.py` et
    `portfolio_history.py`. On neutralise la borne pour isoler les AUTRES
    différences, puis on la mesure à part.
    """
    from app.services.portfolio_history import parse_closes as ph_parse
    from app.services.risk import parse_closes as risk_parse

    neutral = date(2099, 12, 31)
    lines = ["# parse — 26 cas de ligne, TROIS fonctions, borne neutralisée"]
    identical = 0
    for label, rows in CASES:
        def call(fn, *args):
            try:
                out = fn(*args)
            except Exception as exc:  # noqa: BLE001
                return f"LÈVE {type(exc).__name__}"
            return dict(sorted(dict(out).items()))

        r = call(risk_parse, rows, neutral)
        w = call(parse_closes, rows, neutral)
        p = call(ph_parse, rows)
        same = r == w == p
        identical += same
        # QUI est l'intrus : la question compte plus que le compte. Après
        # l'alignement du rejet de valeur, le nombre de cas divergents ne
        # baisse PAS — c'est `portfolio_history` qui devient l'intrus là où
        # `watchlist` l'était avec lui.
        outlier = ""
        if not same:
            if r == w != p:
                outlier = "  intrus: portfolio_history"
            elif r == p != w:
                outlier = "  intrus: watchlist"
            elif w == p != r:
                outlier = "  intrus: risk"
            else:
                outlier = "  les TROIS diffèrent"
        lines.append(f"  {'OK  ' if same else 'DIFF'} | {label}{outlier}")
        if not same:
            lines.append(f"         risk      : {r}")
            lines.append(f"         watchlist : {w}")
            lines.append(f"         pf_history: {p}")
    lines.append("")
    lines.append(
        f"  {identical}/{len(CASES)} cas identiques ; "
        f"{len(CASES) - identical} DIVERGENTS"
    )
    lines.append(
        "  -> LE COMPTE NE BAISSE PAS, et c'est la mesure qui compte : avant "
        "l'alignement, `watchlist` était l'intrus sur `+inf`, `-inf`, `0.0` et "
        "`-12,5` ; après, c'est `portfolio_history`. Les quatre cas restent "
        "divergents parce que le TROISIÈME homonyme n'a pas été touché — c'est "
        "un lot à part, nommé et non corrigé ici."
    )
    lines.append(
        "  -> les deux divergences PROPRES à `watchlist` sont DÉLIBÉRÉES : la "
        "clé `index` (que `reset_index()` produit sans nom, lue ici et pas par "
        "`risk`) et `rows = None` (toléré ici, `risk` lève)."
    )
    lines.append("")
    lines.append("  LA BORNE, ET LE TYPE DE RETOUR")
    rows = [{"Date": _D1, "Close": 100.0}, {"Date": _D2, "Close": 101.0}]
    lines.append(f"    risk_parse(rows, 2026-10-08)   : {risk_parse(rows, date(2026, 10, 8))}")
    lines.append(f"    parse_closes(rows, 2026-10-08) : {parse_closes(rows, date(2026, 10, 8))}")
    lines.append(f"    ph_parse(rows)                 : {ph_parse(rows)}")
    lines.append(
        "    -> trois questions, trois TYPES : dict borné (l'ordre ne sert à "
        "rien à une covariance) / liste TRIÉE (« la séance précédente » n'a de "
        "sens que dans une suite) / dict interrogé par date."
    )
    return lines


# ---------------------------------------------------------------------------
# `fenetre` — le prix de la bordure, par fuseau réellement servi
# ---------------------------------------------------------------------------


def measure_fenetre() -> list[str]:
    """Combien de temps la bordure retarde la dernière clôture, par place.

    Et ce que la garde de `risk` aurait coûté sur les mêmes séances — la
    mesure qui tranche l'arbitrage, dans les deux sens.
    """
    from app.services.risk import _MARKET_CLOSE_LOCAL, last_closed_session_date

    lines = [
        "# fenetre — le prix de la bordure, par fuseau RÉELLEMENT servi",
        f"#   règle mesurée : {SESSION_BOUNDARY}",
    ]
    for mic, tzname, local_close in VENUES:
        tz = ZoneInfo(tzname)
        for session in REFERENCE_SESSIONS:
            closed_at = datetime.combine(session, local_close, tzinfo=tz)
            # La séance `session` passe la borne dès que `session_cutoff` >= elle,
            # c'est-à-dire dès minuit UTC du lendemain.
            available = datetime.combine(
                session + timedelta(days=1), time(0, 0), tzinfo=timezone.utc
            )
            assert session_cutoff(available) >= session
            assert session_cutoff(available - timedelta(minutes=1)) < session
            delay = (available - closed_at).total_seconds() / 3600.0
            lines.append(
                f"  {mic:5s} {tzname:17s} séance {session} close à "
                f"{closed_at.strftime('%H:%M %Z')} -> servie à partir de "
                f"{available.astimezone(tz).strftime('%Y-%m-%d %H:%M %Z')} "
                f"= retard {_fr(delay)} h"
            )
            assert available > closed_at, (mic, session)
    lines.append("")
    lines.append(
        "  SÛRETÉ : minuit UTC du lendemain est POSTÉRIEUR à la clôture de la "
        "séance, aux deux régimes d'heure, sur les trois places servies. "
        "Aucune barre encore mouvante ne peut passer."
    )

    lines.append("")
    lines.append("  CE QUE LA GARDE DE `risk` AURAIT COÛTÉ — et elle CONTREDIT")
    lines.append(f"    table _MARKET_CLOSE_LOCAL : {sorted(_MARKET_CLOSE_LOCAL)}")
    for mic, tzname, local_close in VENUES[:1] + VENUES[1:2]:
        tz = ZoneInfo(tzname)
        session = REFERENCE_SESSIONS[0]
        closed_at = datetime.combine(session, local_close, tzinfo=tz)
        for label, tz_arg in (
            ("horloge de la PLACE", tzname),
            ("horloge NEW YORK (défaut portefeuille)", None),
        ):
            instant = closed_at
            step = timedelta(minutes=15)
            guard = None
            while instant < closed_at + timedelta(days=3):
                if last_closed_session_date(instant, tz_arg) >= session:
                    guard = instant
                    break
                instant += step
            if guard is None:
                lines.append(f"    {mic} / {label} : jamais servie en 3 jours")
                continue
            lines.append(
                f"    {mic} / {label:38s} : servie à partir de "
                f"{guard.astimezone(tz).strftime('%Y-%m-%d %H:%M %Z')} "
                f"= retard {_fr((guard - closed_at).total_seconds() / 3600.0)} h"
            )
    lines.append("")
    lines.append(
        "  L'ASYMÉTRIE de `risk`, mesurée : un fuseau INVALIDE retombe sur New "
        "York AVEC son seuil de 16:00, un fuseau VALIDE mais NON TABULÉ retombe "
        "sur « hier ». Le nom cassé est donc traité MOINS prudemment que le nom "
        "correct inconnu."
    )
    for tzname in ("Europe/Paris", "Pas/Un/Fuseau"):
        instant = datetime(2026, 10, 9, 20, 30, tzinfo=timezone.utc)
        lines.append(
            f"    last_closed_session_date({instant.isoformat()}, {tzname!r}) "
            f"= {last_closed_session_date(instant, tzname)}"
        )
    lines.append(
        "  Et la marge de New York est de ZÉRO seconde : le commentaire de "
        "`risk.py` mesure lui-même un dernier print à 16:00:03, soit 3 s APRÈS "
        "le seuil de 16:00, contre 1 800 s de marge côté Berlin (18:00 pour une "
        "clôture à 17:30)."
    )
    return lines


# ---------------------------------------------------------------------------


MESURES = ("collecte", "textes", "injection", "chart", "parse", "fenetre")


def _run(name: str, args: argparse.Namespace) -> list[str]:
    series = Path(args.series)
    session = date.fromisoformat(args.session)
    if name == "collecte":
        return measure_collecte(series)
    if name == "textes":
        return measure_textes()
    if name == "injection":
        return measure_injection(series, session)
    if name == "chart":
        return measure_chart(series, session)
    if name == "parse":
        return measure_parse()
    if name == "fenetre":
        return measure_fenetre()
    raise SystemExit(f"sous-mesure inconnue : {name}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesure", choices=[*MESURES, "all"])
    parser.add_argument("--out", required=True, help="fichier de trace UTF-8")
    parser.add_argument(
        "--series",
        default="watchlist_partial_candle_series.json",
        help="séries réelles figées par `collecte` — les cinq autres "
        "sous-mesures les rejouent SANS réseau",
    )
    parser.add_argument(
        "--session",
        default="2026-10-09",
        help="la séance dont on injecte la bougie partielle (ISO)",
    )
    args = parser.parse_args(argv)

    names = MESURES if args.mesure == "all" else (args.mesure,)
    # `collecte` touche le réseau : elle n'entre pas dans `all`.
    if args.mesure == "all":
        names = tuple(n for n in names if n != "collecte")

    lines = [
        "# mesure de la bougie partielle de la watchlist",
        f"# sous-mesure(s) : {args.mesure}",
        f"# lancée le {datetime.now(tz=timezone.utc).date().isoformat()} (UTC) "
        f"depuis {REPO}",
        f"# borne du jour : session_cutoff() = {session_cutoff().isoformat()}",
        "",
    ]
    for name in names:
        lines.append("=" * 76)
        lines.extend(_run(name, args))
        lines.append("")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"trace déposée dans {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
