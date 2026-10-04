"""Phase 0 du lot « OHLCV hebdomadaire et mensuel » — les six sondes, rejouables.

    python -m scripts.measure_ohlcv_intervals octets      --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_intervals plafond     --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_intervals profondeur  --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_intervals partielle   --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_intervals agregation  --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_intervals fixtures    --out <f>
    python -m scripts.measure_ohlcv_intervals all         --out <f> [--json <f>]

**LECTURE SEULE** côté dépôt et côté base : aucun `INSERT`, aucun `create_all`,
aucune écriture hors `--out`, `--json` et — pour la seule sous-mesure
`fixtures` — `tests/fixtures/ohlcv_intervals/`. La seule source interrogée est
Yahoo via `yfinance`, sans clé.

Les mesures rejouées sont celles de `docs/phase0/ohlcv-weekly-monthly.md` ; la
décision qu'elles justifient est dans `docs/ohlcv-weekly-monthly.md`.

**Il existe parce qu'un chiffre publié doit pouvoir être refait.** Les bornes
servies par l'outil MCP `ticker_ohlcv` et par la route `/ohlcv` sortent d'ici,
et `tests/test_ohlcv_intervals.py` refuse tout chiffre servi qui ne se
retrouverait pas littéralement dans le document de mesure.

Les six sous-mesures :

`octets`     — le TABLEAU D'OCTETS. Pour chaque symbole du panel, chaque
               intervalle (`1d`, `1wk`, `1mo`) et chaque profondeur (`1y`,
               `3y`, `5y`, `10y`, `15y`, `20y`, `max`), le nombre d'octets du
               corps JSON servi par `/ticker/{symbol}/ohlcv`, confronté à
               `mcp_server.PAYLOAD_LIMIT_BYTES`. C'est cette mesure qui décide
               des bornes et des refus. **~168 appels Yahoo.**

`plafond`    — la BORNE PRÉCISE par intervalle : la plus grande profondeur
               entière, en années, qui passe sous le plafond sur TOUT le panel,
               et la première qui le dépasse. Elle ne se déduit pas d'une
               moyenne d'octets par bougie — les lignes ne pèsent pas toutes
               pareil (ISDW.L sort 227 octets par bougie contre 207 pour
               AAPL). **~80 appels Yahoo.**

`profondeur` — ce que CHAQUE intervalle couvre réellement. Yahoo ne sert pas la
               même profondeur d'historique en `1mo` qu'en `1d` sur tous les
               titres : la sonde compare les trois premières dates servies,
               symbole par symbole. **~54 appels Yahoo.**

`partielle`  — la BOUGIE INCOMPLÈTE, aux DEUX bords. À droite : le seau
               calendaire en cours, servi comme une période pleine. À gauche :
               la première bougie, qu'une fenêtre ouverte en milieu de semaine
               fait servir TRONQUÉE mais DATÉE du lundi du seau. La sonde sert
               la même bougie deux fois, sur deux fenêtres, et compare.
               **~10 appels Yahoo.**

`agregation` — ce que l'agrégation fait du VOLUME, des DIVIDENDES et des
               SPLITS, et laquelle des trois corrections possibles du défaut
               « sous-unité » est exacte en hebdomadaire et en mensuel. Le
               témoin est RIO.L (GBp), le contrôle AAPL (USD).
               **~14 appels Yahoo.**

`fixtures`   — fige dans `tests/fixtures/ohlcv_intervals/` les réponses RÉELLES
               de `yfinance.Ticker.history` par intervalle, `auto_adjust=True`
               ET `False`, pour que la suite prouve le correctif hors réseau.
               Appel DIRECT à yfinance, pas à `YFinanceService` : le service
               corrige, et la fixture doit porter la réponse FAUTIVE de la
               source. **~24 appels Yahoo.**
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, TextIO

import httpx
import yfinance as yf
from curl_cffi import requests as curl_requests

from app.mcp_server import PAYLOAD_LIMIT_BYTES
from app.services.ohlcv_intervals import (
    BUCKET_RULES,
    aggregate_records,
    bucket_end,
    bucket_start,
)
from app.services.total_return import (
    is_minor_unit_currency,
    parse_dividends,
    rebuild_adjusted_records,
    total_return_factors,
)
from app.services.yfinance_service import _df_to_records

logger = logging.getLogger("measure_ohlcv_intervals")

REPO = Path(__file__).resolve().parents[1]
FIXTURES_DIR = REPO / "tests" / "fixtures" / "ohlcv_intervals"

#: Panel NOMMÉ et DIMENSIONNÉ du tableau d'octets. Aucun tirage : chaque ligne
#: est là pour une raison, et c'est l'enveloppe des cas que le dépôt sert.
#:
#: - `AAPL`    — le plus gros historique quotidien du panel (1980), US ;
#: - `EOG`     — la ligne du portefeuille qui a fait naître le plafond MCP
#:               (1 766 445 octets sur `ohlcv` non borné, §5.2 du rapport) ;
#: - `RIO`     — l'ADR, même émetteur que `RIO.L` dans une autre devise ;
#: - `AIXA.DE` — hors US, EUR, Francfort ;
#: - `NVO`     — ADR danois, le plus grand nombre de bougies mensuelles (547) ;
#: - `CRWD`    — introduite en 2019 : le cas où `max` est plus COURT que `5y` ;
#: - `RIO.L`   — la ligne en GBp, témoin du défaut de sous-unité ;
#: - `ISDW.L`  — la ligne la plus LOURDE par bougie du dépôt (USD à Londres),
#:               et c'est elle qui fixe la borne hebdomadaire ;
#: - `GE`      — le mensuel le plus profond mesuré (778 bougies depuis 1962).
PANEL: tuple[str, ...] = (
    "AAPL",
    "EOG",
    "RIO",
    "AIXA.DE",
    "NVO",
    "CRWD",
    "RIO.L",
    "ISDW.L",
    "GE",
)

#: Panel de la sous-mesure `profondeur`. Les neuf du tableau d'octets, plus neuf
#: très anciennes cotations US : la troncature mensuelle de Yahoo ne se voit que
#: sur des séries antérieures à 1985.
PANEL_PROFONDEUR: tuple[str, ...] = PANEL + (
    "KO",
    "XOM",
    "IBM",
    "PG",
    "JNJ",
    "CAT",
    "BA",
    "MMM",
    "DIS",
)

#: Panel des fixtures hors réseau. `RIO.L` et `BP.L` portent le défaut, `OCDO.L`
#: est une ligne en pence SANS coupon (la reconstruction doit y être neutre),
#: `AAPL` et `ISDW.L` sont les contrôles — dont une ligne en USD cotée à
#: Londres, qui prouve qu'on ne déduit rien du suffixe `.L`.
PANEL_FIXTURES: tuple[str, ...] = ("RIO.L", "BP.L", "OCDO.L", "AAPL", "ISDW.L")

#: Intervalles yfinance mesurés, et le nom que la route sert pour chacun.
INTERVALS: dict[str, str] = {"1d": "1day", "1wk": "1week", "1mo": "1month"}

#: Les deux intervalles a seau, dans l'ordre ou le module les declare.
BUCKET_INTERVALS: tuple[str, ...] = tuple(BUCKET_RULES)

#: Profondeurs du tableau d'octets. `yfinance` accepte toute profondeur de la
#: forme `<N>y` — mesuré : `3y` rend 753 séances, `4y` 1 004, `20y` 5 031 — et
#: pas seulement les étiquettes de son propre menu.
DEPTHS: tuple[str, ...] = ("1y", "3y", "5y", "10y", "15y", "20y", "max")

#: Profondeurs balayées par `plafond`, par intervalle. Bornes volontairement
#: larges de part et d'autre de la limite attendue.
SWEEPS: dict[str, tuple[int, ...]] = {
    "1d": (1, 2, 3, 4, 5),
    "1wk": (13, 14, 15, 16, 17, 18, 19, 20),
    "1mo": (20, 40, 60, 65, 70, 80),
}

#: Fenêtre des fixtures. Assez de détachements sur `RIO.L` et `BP.L` pour que
#: la correction se voie, assez courte pour que la fixture reste lisible.
FIXTURE_PERIOD = "2y"


def _session() -> Any:
    """La MÊME session que le service : `curl_cffi`, empreinte Chrome."""
    return curl_requests.Session(impersonate="chrome124")


async def _served(
    client: httpx.AsyncClient, symbol: str, timeframe: str, period: str
) -> tuple[int, int, str | None, str | None]:
    """Octets RÉELLEMENT servis par `/ticker/{symbol}/ohlcv`, par le vrai transport.

    `(octets, bougies, première date, dernière date)`.

    **Ce n'est pas un `json.dumps` maison, et la distinction a coûté 7 %.** La
    première écriture de cette sonde encodait l'enveloppe à la main avec les
    séparateurs par défaut de `json.dumps` — `", "` et `": "` — alors que la
    `JSONResponse` de FastAPI encode en `","` et `":"`. Deux caractères par
    champ, huit champs par bougie : sur les 888 bougies hebdomadaires d'AAPL,
    la sonde annonçait 185 982 octets là où la route en sert 172 604, soit
    **7,2 % de trop**. Une borne calculée sur ce chiffre serait plus sévère
    que le plafond, sans que rien ne le dise.

    Elle passe donc par `httpx.ASGITransport` sur l'application réelle, comme
    `mcp_server.relay_get`, et mesure `len(response.content)` — enveloppe,
    blocs `partial_candles` et `adjustment_rule` compris, puisqu'eux aussi
    traversent.
    """
    response = await client.get(
        f"/api/v1/ticker/{symbol}/ohlcv",
        params={"timeframe": timeframe, "period": period},
    )
    size = len(response.content)
    if response.status_code != 200:
        return size, 0, None, None
    rows = response.json().get("data") or []
    first = str(rows[0]["Date"])[:10] if rows else None
    last = str(rows[-1]["Date"])[:10] if rows else None
    return size, len(rows), first, last


@asynccontextmanager
async def _route_client():
    """L'application réelle, ouverte UNE fois par sous-mesure.

    Une ouverture par mesure coûtait tout le `lifespan` (garde de DDL, gel de
    l'univers, câblage des sources) 171 fois de suite : la sous-mesure ne
    finissait pas. Le transport, lui, n'ouvre aucun socket.
    """
    from app.main import app

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://finterminal.internal",
            timeout=120.0,
        ) as client:
            yield client


def _history(
    ticker: Any, period: str, interval: str, *, auto_adjust: bool = True
) -> list[dict[str, Any]]:
    frame = ticker.history(period=period, interval=interval, auto_adjust=auto_adjust)
    return _df_to_records(frame)


def _first_day(records: list[dict[str, Any]]) -> str | None:
    return str(records[0]["Date"])[:10] if records else None


def _last_day(records: list[dict[str, Any]]) -> str | None:
    return str(records[-1]["Date"])[:10] if records else None


# --- octets -------------------------------------------------------------------


def m_octets(out: TextIO) -> dict[str, Any]:
    """Le tableau d'octets : intervalle × profondeur × symbole."""
    return asyncio.run(_m_octets(out))


async def _m_octets(out: TextIO) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    print(f"\n## octets servis — plafond = {PAYLOAD_LIMIT_BYTES} octets", file=out)
    print(
        "\n| symbole | intervalle | profondeur | bougies | octets | verdict |",
        file=out,
    )
    print("| --- | --- | --- | --- | --- | --- |", file=out)
    client_cm = _route_client()
    client = await client_cm.__aenter__()
    try:
      for symbol in PANEL:
        for interval, timeframe in INTERVALS.items():
            for depth in DEPTHS:
                try:
                    size, bars, first, last = await _served(
                        client, symbol, timeframe, depth
                    )
                except Exception as exc:  # noqa: BLE001 — la panne EST la mesure
                    print(
                        f"| {symbol} | {interval} | {depth} | — | — | "
                        f"ERREUR {type(exc).__name__} |",
                        file=out,
                    )
                    rows.append(
                        {
                            "symbol": symbol,
                            "interval": interval,
                            "depth": depth,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )
                    continue
                passes = size <= PAYLOAD_LIMIT_BYTES
                print(
                    f"| {symbol} | {interval} | {depth} | {bars} | "
                    f"{size} | {'passe' if passes else 'REFUSÉ'} |",
                    file=out,
                )
                rows.append(
                    {
                        "symbol": symbol,
                        "interval": interval,
                        "depth": depth,
                        "bars": bars,
                        "bytes": size,
                        "passes": passes,
                        "first": first,
                        "last": last,
                    }
                )
    finally:
        await client_cm.__aexit__(None, None, None)
    per_bar = {
        interval: sorted(
            round(r["bytes"] / r["bars"], 1)
            for r in rows
            if r.get("interval") == interval and r.get("bars")
        )
        for interval in INTERVALS
    }
    print("\nOctets par bougie, min → max par intervalle :", file=out)
    for interval, values in per_bar.items():
        print(f"- `{interval}` : {values[0]} → {values[-1]}", file=out)
    return {"limit_bytes": PAYLOAD_LIMIT_BYTES, "rows": rows, "bytes_per_bar": per_bar}


# --- plafond ------------------------------------------------------------------


def m_plafond(out: TextIO) -> dict[str, Any]:
    """La borne précise, en années entières, intervalle par intervalle."""
    return asyncio.run(_m_plafond(out))


async def _m_plafond(out: TextIO) -> dict[str, Any]:
    result: dict[str, Any] = {"limit_bytes": PAYLOAD_LIMIT_BYTES, "intervals": {}}
    print(f"\n## borne par intervalle — plafond = {PAYLOAD_LIMIT_BYTES} octets", file=out)
    client_cm = _route_client()
    client = await client_cm.__aenter__()
    try:
      for interval, years in SWEEPS.items():
        print(f"\n### `{interval}`\n", file=out)
        print("| profondeur | pire symbole | bougies | octets | verdict |", file=out)
        print("| --- | --- | --- | --- | --- | ", file=out)
        detail: list[dict[str, Any]] = []
        for year in years:
            depth = f"{year}y"
            worst: dict[str, Any] | None = None
            for symbol in PANEL:
                try:
                    size, bars, _, _ = await _served(
                        client, symbol, INTERVALS[interval], depth
                    )
                except Exception:  # noqa: BLE001
                    continue
                if worst is None or size > worst["bytes"]:
                    worst = {"symbol": symbol, "bytes": size, "bars": bars}
            if worst is None:
                continue
            worst["depth"] = depth
            worst["years"] = year
            worst["passes"] = worst["bytes"] <= PAYLOAD_LIMIT_BYTES
            detail.append(worst)
            print(
                f"| {depth} | {worst['symbol']} | {worst['bars']} | "
                f"{worst['bytes']} | {'passe' if worst['passes'] else 'REFUSÉ'} |",
                file=out,
            )
        passing = [d["years"] for d in detail if d["passes"]]
        failing = [d["years"] for d in detail if not d["passes"]]
        bound = max(passing) if passing else None
        first_fail = min(failing) if failing else None
        print(
            f"\n**Borne `{interval}` : {bound} ans** "
            f"(première profondeur refusée : {first_fail} ans).",
            file=out,
        )
        result["intervals"][interval] = {
            "bound_years": bound,
            "first_refused_years": first_fail,
            "detail": detail,
        }
    finally:
        await client_cm.__aexit__(None, None, None)
    return result


# --- profondeur ---------------------------------------------------------------


def m_profondeur(out: TextIO) -> dict[str, Any]:
    """Ce que `max` couvre réellement, intervalle par intervalle."""
    session = _session()
    rows: list[dict[str, Any]] = []
    print("\n## profondeur de `max` par intervalle\n", file=out)
    print(
        "| symbole | début `1d` | début `1wk` | début `1mo` | "
        "retard du mensuel (jours) |",
        file=out,
    )
    print("| --- | --- | --- | --- | --- |", file=out)
    for symbol in PANEL_PROFONDEUR:
        ticker = yf.Ticker(symbol, session=session)
        starts: dict[str, str | None] = {}
        counts: dict[str, int] = {}
        for interval in INTERVALS:
            try:
                records = _history(ticker, "max", interval)
            except Exception:  # noqa: BLE001
                starts[interval] = None
                counts[interval] = 0
                continue
            starts[interval] = _first_day(records)
            counts[interval] = len(records)
        lag: int | None = None
        if starts["1d"] and starts["1mo"]:
            lag = (date.fromisoformat(starts["1mo"]) - date.fromisoformat(starts["1d"])).days
        print(
            f"| {symbol} | {starts['1d']} | {starts['1wk']} | {starts['1mo']} | "
            f"{lag} |",
            file=out,
        )
        rows.append({"symbol": symbol, "starts": starts, "bars": counts, "monthly_lag_days": lag})
    truncated = [r["symbol"] for r in rows if (r["monthly_lag_days"] or 0) > 40]
    print(
        f"\n**{len(truncated)} symboles sur {len(rows)}** servent un mensuel "
        f"plus COURT que leur quotidien de plus de 40 jours : "
        f"{', '.join(truncated) if truncated else 'aucun'}.",
        file=out,
    )
    return {"rows": rows, "monthly_truncated": truncated}


# --- partielle ----------------------------------------------------------------


def m_partielle(out: TextIO) -> dict[str, Any]:
    """La bougie incomplète, aux deux bords, servie comme une période pleine."""
    session = _session()
    ticker = yf.Ticker("AAPL", session=session)
    today = datetime.now(timezone.utc).date()
    result: dict[str, Any] = {"measured_at": today.isoformat()}
    print(f"\n## bougie partielle — mesuré le {today.isoformat()}\n", file=out)

    # Bord DROIT : le seau en cours.
    daily = _history(ticker, "3mo", "1d", auto_adjust=False)
    monthly = _history(ticker, "3mo", "1mo", auto_adjust=False)
    weekly = _history(ticker, "3mo", "1wk", auto_adjust=False)
    last_month = monthly[-1] if monthly else {}
    bucket = str(last_month.get("Date", ""))[:7]
    inside = [r for r in daily if str(r["Date"])[:7] == bucket]
    print("### bord droit — le seau calendaire en cours\n", file=out)
    print(
        f"Dernière bougie `1mo` : `{str(last_month.get('Date'))[:10]}` — "
        f"O={last_month.get('Open')} H={last_month.get('High')} "
        f"L={last_month.get('Low')} C={last_month.get('Close')} "
        f"V={last_month.get('Volume')}",
        file=out,
    )
    if inside:
        print(
            f"Les séances que ce seau contient réellement : **{len(inside)}** "
            f"({str(inside[0]['Date'])[:10]} → {str(inside[-1]['Date'])[:10]}), "
            f"somme des volumes = {sum(int(r['Volume']) for r in inside)}.",
            file=out,
        )
        print(
            "\nRien, dans l'enregistrement servi, ne distingue cette bougie "
            "d'un mois plein.",
            file=out,
        )
    result["right_edge"] = {
        "last_monthly_bar": {k: last_month.get(k) for k in last_month},
        "sessions_in_bucket": len(inside),
        "daily_volume_sum": sum(int(r["Volume"]) for r in inside) if inside else None,
        "last_weekly_bar_date": _last_day(weekly),
    }

    # Bord GAUCHE : la même bougie, deux fenêtres.
    left: list[dict[str, Any]] = []
    print("\n### bord gauche — la même bougie servie deux fois\n", file=out)
    print("| fenêtre | date de la 1re bougie `1wk` | Open | Volume |", file=out)
    print("| --- | --- | --- | --- |", file=out)
    for start, end, label in (
        ("2026-08-31", "2026-10-03", "début = lundi 31/08 (semaine PLEINE)"),
        ("2026-09-02", "2026-10-03", "début = mercredi 02/09 (semaine TRONQUÉE)"),
    ):
        frame = ticker.history(start=start, end=end, interval="1wk", auto_adjust=False)
        records = _df_to_records(frame)
        first = records[0] if records else {}
        print(
            f"| {label} | {str(first.get('Date'))[:10]} | "
            f"{first.get('Open')} | {first.get('Volume')} |",
            file=out,
        )
        left.append(
            {
                "window": label,
                "start": start,
                "first_bar_date": str(first.get("Date"))[:10],
                "open": first.get("Open"),
                "volume": first.get("Volume"),
            }
        )
    if len(left) == 2 and left[0]["first_bar_date"] == left[1]["first_bar_date"]:
        print(
            f"\n**Même date de bougie, deux contenus.** Yahoo tronque la "
            f"première bougie à la borne demandée mais la DATE toujours du "
            f"lundi du seau : `{left[0]['first_bar_date']}` sort avec "
            f"Open={left[0]['open']} sur la fenêtre pleine et "
            f"Open={left[1]['open']} sur la fenêtre tronquée.",
            file=out,
        )
    result["left_edge"] = left
    return result


# --- agregation ---------------------------------------------------------------


def _total_return(records: list[dict[str, Any]]) -> float | None:
    if len(records) < 2:
        return None
    first, last = records[0].get("Close"), records[-1].get("Close")
    if not first or not last:
        return None
    return (float(last) / float(first) - 1.0) * 100.0


def _by_bucket(rows):
    """Lignes indexées par leur date de seau (les 10 premiers caractères)."""
    return {str(r["Date"])[:10]: r for r in rows}


def _worst_gap(left, right, column):
    """Plus grand écart RELATIF sur une colonne, entre deux séries indexées."""
    worst, where = 0.0, None
    common = sorted(set(left) & set(right))
    for key in common:
        a, b = left[key].get(column), right[key].get(column)
        if a is None or b is None or not float(b):
            continue
        gap = abs(float(a) - float(b)) / abs(float(b))
        if gap > worst:
            worst, where = gap, key
    return worst, where, len(common)


def m_agregation(out: TextIO) -> dict[str, Any]:
    """Volume, dividendes, splits — et la correction exacte en hebdo/mensuel."""
    session = _session()
    result: dict[str, Any] = {}

    print("\n## conservation du volume, des dividendes et des splits\n", file=out)
    print(
        "Les trois profondeurs ne couvrent pas exactement la même fenêtre "
        "(`20y` en quotidien ouvre un mercredi, en hebdomadaire le lundi du "
        "seau, en mensuel le 1er du mois) : les sommes de volumes diffèrent "
        "donc par les bords, pas par perte.\n",
        file=out,
    )
    print(
        "| symbole | intervalle | bougies | somme des volumes | "
        "somme des dividendes | produit des splits |",
        file=out,
    )
    print("| --- | --- | --- | --- | --- | --- |", file=out)
    conservation: list[dict[str, Any]] = []
    for symbol in ("AAPL", "RIO.L"):
        ticker = yf.Ticker(symbol, session=session)
        for interval in INTERVALS:
            records = _history(ticker, "20y", interval, auto_adjust=False)
            volume = sum(int(r.get("Volume") or 0) for r in records)
            dividends = sum(float(r.get("Dividends") or 0.0) for r in records)
            splits = 1.0
            for row in records:
                ratio = float(row.get("Stock Splits") or 0.0)
                if ratio:
                    splits *= ratio
            print(
                f"| {symbol} | {interval} | {len(records)} | {volume} | "
                f"{dividends:.4f} | {splits} |",
                file=out,
            )
            conservation.append(
                {
                    "symbol": symbol,
                    "interval": interval,
                    "bars": len(records),
                    "volume": volume,
                    "dividends": round(dividends, 4),
                    "splits_product": splits,
                }
            )
    result["conservation"] = conservation

    print("\n## l'agrégation REPRODUIT les bougies brutes de la source\n", file=out)
    print(
        "`aggregate_records` appliqué à la série QUOTIDIENNE brute, confronté "
        "aux bougies hebdomadaires et mensuelles brutes que Yahoo sert "
        "lui-même, sur les seaux communs aux deux séries. Si l'écart est nul, "
        "l'agrégation n'invente rien : elle refait ce que la source fait.\n",
        file=out,
    )
    print(
        "| symbole | intervalle | seaux communs | Open | High | Low | Close | "
        "Volume |",
        file=out,
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- |", file=out)
    fidelity: list[dict[str, Any]] = []
    for symbol in ("AAPL", "RIO.L", "ISDW.L"):
        ticker = yf.Ticker(symbol, session=session)
        daily_raw = _history(ticker, "10y", "1d", auto_adjust=False)
        for interval in BUCKET_INTERVALS:
            mine = _by_bucket(aggregate_records(daily_raw, interval))
            theirs = _by_bucket(_history(ticker, "10y", interval, auto_adjust=False))
            gaps: dict[str, Any] = {}
            common = 0
            for column in ("Open", "High", "Low", "Close", "Volume"):
                gap, where, common = _worst_gap(mine, theirs, column)
                gaps[column] = {"worst_relative_gap": gap, "bucket": where}
            print(
                f"| {symbol} | {interval} | {common} | "
                + " | ".join(
                    f"{gaps[c]['worst_relative_gap']:.3e}"
                    for c in ("Open", "High", "Low", "Close", "Volume")
                )
                + " |",
                file=out,
            )
            fidelity.append(
                {
                    "symbol": symbol,
                    "interval": interval,
                    "common_buckets": common,
                    "gaps": gaps,
                }
            )
    result["fidelity"] = fidelity

    print(
        "\n### les seaux où les DEUX séries de Yahoo se contredisent\n", file=out
    )
    print(
        "Chaque seau dont l'ouverture diffère de plus de 1 % entre "
        "l'agrégation du quotidien et la bougie que Yahoo sert lui-même, avec "
        "la date de la PREMIÈRE séance que le quotidien porte dans ce seau. "
        "Quand cette date n'est pas le premier jour du seau, la place était "
        "fermée ce jour-là — et l'ouverture hebdomadaire de Yahoo porte alors "
        "un prix qu'aucune séance de son propre quotidien ne porte.\n",
        file=out,
    )
    print(
        "| symbole | intervalle | seaux | discordants | exemple | "
        "1er jour du seau | 1re séance tenue | ouverture agrégée | "
        "ouverture de Yahoo |",
        file=out,
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |", file=out)
    discordances: list[dict[str, Any]] = []
    for symbol in ("AAPL", "RIO.L", "ISDW.L"):
        ticker = yf.Ticker(symbol, session=session)
        daily_raw = _history(ticker, "10y", "1d", auto_adjust=False)
        for interval in BUCKET_INTERVALS:
            mine = _by_bucket(aggregate_records(daily_raw, interval))
            theirs = _by_bucket(_history(ticker, "10y", interval, auto_adjust=False))
            offenders: list[tuple[float, str]] = []
            for key in sorted(set(mine) & set(theirs)):
                a, b = mine[key].get("Open"), theirs[key].get("Open")
                if a is None or b is None or not float(b):
                    continue
                gap = abs(float(a) - float(b)) / abs(float(b))
                if gap > 0.01:
                    offenders.append((gap, key))
            offenders.sort(reverse=True)
            sample = offenders[0][1] if offenders else None
            first_session = None
            if sample is not None:
                start = date.fromisoformat(sample)
                inside = [
                    str(r["Date"])[:10]
                    for r in daily_raw
                    if bucket_start(date.fromisoformat(str(r["Date"])[:10]), interval)
                    == start
                ]
                first_session = inside[0] if inside else None
            print(
                f"| {symbol} | {interval} | {len(set(mine) & set(theirs))} | "
                f"{len(offenders)} | {sample} | {sample} | {first_session} | "
                f"{mine[sample]['Open'] if sample else None} | "
                f"{theirs[sample]['Open'] if sample else None} |",
                file=out,
            )
            discordances.append(
                {
                    "symbol": symbol,
                    "interval": interval,
                    "buckets": len(set(mine) & set(theirs)),
                    "open_gap_above_one_percent": len(offenders),
                    "worst_bucket": sample,
                    "first_session_held": first_session,
                }
            )
    result["open_discordances"] = discordances

    print("\n## la correction « sous-unité » en hebdomadaire et en mensuel\n", file=out)
    print(
        "`gt` = la série quotidienne CORRIGÉE par `rebuild_adjusted_records`, "
        "agrégée dans les seaux. C'est la référence : chaque bougie n'y porte "
        "que des prix réellement cotés, chacun multiplié par le facteur de SA "
        "séance. Les écarts sont relatifs, pris sur les seaux communs.\n",
        file=out,
    )
    print(
        "| symbole | devise | intervalle | candidat | rendement total | "
        "écart max Close | écart max Open |",
        file=out,
    )
    print("| --- | --- | --- | --- | --- | --- | --- |", file=out)
    candidates: list[dict[str, Any]] = []
    for symbol in ("RIO.L", "AAPL"):
        ticker = yf.Ticker(symbol, session=session)
        daily_raw = _history(ticker, "10y", "1d", auto_adjust=False)
        currency = (getattr(ticker, "history_metadata", None) or {}).get("currency")
        daily_corrected = rebuild_adjusted_records(daily_raw)
        closes: dict[date, float] = {}
        for row in daily_raw:
            day = date.fromisoformat(str(row["Date"])[:10])
            close = row.get("Close")
            if close:
                closes[day] = float(close)
        factors = total_return_factors(closes, parse_dividends(daily_raw))
        for interval in BUCKET_INTERVALS:
            ground = aggregate_records(daily_corrected, interval)
            bars_raw = _history(ticker, "10y", interval, auto_adjust=False)
            scaled: list[dict[str, Any]] = []
            for row in bars_raw:
                day = date.fromisoformat(str(row["Date"])[:10])
                inside = [d for d in factors if day <= d <= bucket_end(day, interval)]
                later = [d for d in factors if d >= day]
                if not inside and not later:
                    continue
                factor = factors[max(inside)] if inside else factors[min(later)]
                scaled.append(
                    {
                        **row,
                        "Open": (row.get("Open") or 0.0) * factor,
                        "Close": (row.get("Close") or 0.0) * factor,
                    }
                )
            trials = {
                "(a) auto_adjust de Yahoo": _history(
                    ticker, "10y", interval, auto_adjust=True
                ),
                "(b) brut x facteur de fin de seau": scaled,
                "(c) reconstruction sur les bougies": rebuild_adjusted_records(bars_raw),
                "(d) agregation du quotidien corrige": ground,
            }
            reference = _by_bucket(ground)
            for name, rows in trials.items():
                indexed = _by_bucket(rows)
                close_gap, _, common = _worst_gap(indexed, reference, "Close")
                open_gap, _, _ = _worst_gap(indexed, reference, "Open")
                row = {
                    "symbol": symbol,
                    "currency": currency,
                    "minor_unit": is_minor_unit_currency(currency),
                    "interval": interval,
                    "candidate": name,
                    "total_return_pct": _total_return(rows),
                    "worst_close_gap": close_gap,
                    "worst_open_gap": open_gap,
                    "common_buckets": common,
                }
                candidates.append(row)
                print(
                    f"| {symbol} | {currency} | {interval} | {name} | "
                    f"{row['total_return_pct']:+.2f} % | {close_gap:.3e} | "
                    f"{open_gap:.3e} |",
                    file=out,
                )
    result["candidates"] = candidates
    return result



# --- fixtures -----------------------------------------------------------------


def m_fixtures(out: TextIO) -> dict[str, Any]:
    """Fige les réponses réelles de yfinance par intervalle, pour la suite."""
    session = _session()
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    written: list[dict[str, Any]] = []
    print(f"\n## fixtures — {FIXTURES_DIR.relative_to(REPO)}\n", file=out)
    print("| symbole | devise | fichier | octets |", file=out)
    print("| --- | --- | --- | --- |", file=out)
    for symbol in PANEL_FIXTURES:
        ticker = yf.Ticker(symbol, session=session)
        series: dict[str, Any] = {}
        currency: str | None = None
        timezone_name: str | None = None
        for interval in INTERVALS:
            block: dict[str, Any] = {}
            for name, auto in (("adjusted", True), ("raw", False)):
                records = _history(ticker, FIXTURE_PERIOD, interval, auto_adjust=auto)
                metadata = getattr(ticker, "history_metadata", None) or {}
                currency = currency or metadata.get("currency")
                timezone_name = timezone_name or metadata.get("exchangeTimezoneName")
                columns = list(records[0].keys()) if records else []
                block[name] = {
                    "columns": columns,
                    "rows": [[r[c] for c in columns] for r in records],
                }
            series[interval] = block
        payload = {
            "symbol": symbol,
            "source": "yfinance.Ticker.history",
            "yfinance_version": yf.__version__,
            "period": FIXTURE_PERIOD,
            "extracted_at": datetime.now(timezone.utc).isoformat(),
            "currency": currency,
            "exchange_timezone": timezone_name,
            "intervals": series,
        }
        target = FIXTURES_DIR / f"{symbol.replace('.', '_')}.json"
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        size = target.stat().st_size
        print(f"| {symbol} | {currency} | {target.name} | {size} |", file=out)
        written.append({"symbol": symbol, "currency": currency, "bytes": size})
    return {"written": written}


MESURES = {
    "octets": m_octets,
    "plafond": m_plafond,
    "profondeur": m_profondeur,
    "partielle": m_partielle,
    "agregation": m_agregation,
    "fixtures": m_fixtures,
}


def _run(mesure: str, out: TextIO) -> dict[str, Any]:
    if mesure == "all":
        return {name: func(out) for name, func in MESURES.items()}
    return {mesure: MESURES[mesure](out)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mesure",
        choices=[*MESURES, "all"],
        help="sous-mesure a rejouer (positionnel)",
    )
    parser.add_argument("--out", required=True, help="fichier de trace lisible")
    parser.add_argument("--json", dest="json_out", help="fichier JSON de la mesure")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        print(f"# mesure OHLCV hebdo/mensuel — sous-mesure(s) : {args.mesure}", file=handle)
        print(f"# lance le {date.today().isoformat()} depuis {REPO}", file=handle)
        print(f"# yfinance {yf.__version__}", file=handle)
        resultat = _run(args.mesure, handle)
    logger.info("trace deposee dans %s", out)

    if args.json_out:
        target = Path(args.json_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(resultat, ensure_ascii=False, indent=1, default=str),
            encoding="utf-8",
        )
        logger.info("mesure structuree deposee dans %s", target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
