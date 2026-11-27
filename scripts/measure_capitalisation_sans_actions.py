"""D31 — Phase 0 : pourquoi une ligne du filtre d'actions n'a pas d'actions.

`ticker_peers("TTAN")` sert `share_count_unavailable`, `MPWR`
`share_basis_unverified`, alors que `/relative-valuation` trouve un nombre
d'actions pour TTAN. Cette sonde rejoue la qualification de l'étape `market`
de `scripts/refresh_discovery_metrics.py`, PAR SES PROPRES FONCTIONS, en deux
modes (cadres seuls, comme la passe quotidienne ; cadres puis archive), et
mesure la justesse d'une passe avec archive contre le `marketCap` de Yahoo.
Protocole et critères, écrits avant la lecture :
`docs/phase0/capitalisation-sans-actions.md`.

    python -m scripts.measure_capitalisation_sans_actions --archive mesures/companyfacts.zip

Réseau : SEC (`company_tickers.json`, trois cadres) sous le User-Agent du
poste, lu dans l'environnement et jamais imprimé ; Yahoo pour les cours et
les `marketCap` du panel. Erreur réseau persistante : sortie 3, rien d'écrit.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import zipfile
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.routing import is_us_ticker  # noqa: E402
from app.services import discovery_metrics as dm  # noqa: E402
from app.services import relative_valuation as rv  # noqa: E402
from app.services import xbrl_facts  # noqa: E402
from app.services.quality_scores import _Series  # noqa: E402
from scripts import refresh_discovery_metrics as rdm  # noqa: E402

OUT_JSON = Path("docs/phase0/capitalisation-sans-actions.json")
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
NAMED = ("TTAN", "NAVN", "MPWR")
RETRIES = 2
BAND = (0.9, 1.1)
PANEL_MAX = 40
K4_SHARE = 0.90


class NetworkDown(RuntimeError):
    """Une source n'a pas répondu après les reprises : on n'écrit rien."""


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


async def _get(url: str) -> Any:
    last: Exception | None = None
    for attempt in range(RETRIES + 1):
        try:
            resp = await rdm._sec_get(url, timeout=300.0)
            if resp.status_code == 200:
                return resp
            if resp.status_code == 404:
                return None
            last = RuntimeError(f"HTTP {resp.status_code}")
        except Exception as exc:  # noqa: BLE001 - relu, puis sortie 3
            last = exc
        await asyncio.sleep(5.0 * (attempt + 1))
    raise NetworkDown(f"{url}: {type(last).__name__}")


async def read_frames(today) -> tuple[dict[str, dict[int, dict[str, Any]]], dict[int, dict[str, Any]]]:
    """Chaque cadre à part (présence par cadre) et l'union telle que l'étape la bâtit."""
    taxonomy, concept, unit = rdm.FRAMES_COVER_PAGE
    per_frame: dict[str, dict[int, dict[str, Any]]] = {}
    union: dict[int, dict[str, Any]] = {}
    for quarter in rdm.quarters_before(today, 3):
        url = f"{rdm.SEC_DATA}/api/xbrl/frames/{taxonomy}/{concept}/{unit}/{quarter}.json"
        resp = await _get(url)
        rows: dict[int, dict[str, Any]] = {}
        if resp is not None:
            for row in (resp.json() or {}).get("data") or []:
                try:
                    cik = int(row["cik"])
                except (KeyError, TypeError, ValueError):
                    continue
                rows[cik] = {"val": row.get("val"), "end": row.get("end")}
        per_frame[quarter] = rows
        for cik, row in rows.items():
            union.setdefault(cik, row)
    return per_frame, union


async def read_scope(available: set[str]) -> list[tuple[str, int]]:
    resp = await _get(TICKERS_URL)
    if resp is None:
        raise NetworkDown(f"{TICKERS_URL}: 404")
    scope = []
    for row in (resp.json() or {}).values():
        symbol = str(row.get("ticker") or "").upper()
        cik = int(row["cik_str"])
        if is_us_ticker(symbol) and f"CIK{cik:010d}.json" in available:
            scope.append((symbol, cik))
    primary = dm.primary_tickers(scope)
    return sorted((s, c) for s, c in scope if s in primary)


def share_concepts(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Tous les concepts de l'archive dont l'unité est `shares`, au dernier `end`."""
    out = []
    for taxonomy, concepts in (raw.get("facts") or {}).items():
        for name, block in concepts.items():
            points = ((block or {}).get("units") or {}).get("shares") or []
            dated = [p for p in points if p.get("end")]
            if not dated:
                continue
            last = max(dated, key=lambda p: (p["end"], p.get("filed") or ""))
            out.append({
                "concept": f"{taxonomy}:{name}",
                "points": len(dated),
                "end": last["end"],
                "val": last.get("val"),
                "form": last.get("form"),
            })
    return sorted(out, key=lambda r: r["concept"])


def qualify(symbol: str, cover: dict[str, Any] | None, fundamentals: dict[str, Any] | None,
            mode: str) -> dict[str, Any]:
    funda = fundamentals if mode == "B" else None
    shares = dm.resolve_shares(cover, funda)
    form = dm.latest_share_form(funda) if funda is not None else None
    status = dm.qualify_market_cap(
        symbol, has_price=True, has_shares=shares is not None, filer_form=form,
        is_primary_ticker=True, verified=form is not None,
    )
    return {"status": status, "shares": shares, "form": form}


def relative_basis(fundamentals: dict[str, Any] | None) -> dict[str, Any]:
    series = _Series(fundamentals or {})
    concept, reason = rv.share_count_concept(series)
    years = series.values.get(concept) or {}
    if not years:
        return {"concept": concept, "reason": reason, "value": None, "year": None}
    year = max(years)
    return {"concept": concept, "reason": reason, "value": years[year], "year": year}


def yahoo_market_caps(symbols: list[str]) -> dict[str, dict[str, Any]]:
    import yfinance as yf

    out: dict[str, dict[str, Any]] = {}
    for symbol in symbols:
        info: dict[str, Any] = {}
        for _attempt in range(RETRIES + 1):
            try:
                info = yf.Ticker(symbol).info or {}
                break
            except Exception:  # noqa: BLE001 - relu, puis nommé
                time.sleep(2.0)
        out[symbol] = {
            "marketCap": info.get("marketCap"),
            "price": info.get("currentPrice") or info.get("regularMarketPrice"),
            "sharesOutstanding": info.get("sharesOutstanding"),
            "impliedSharesOutstanding": info.get("impliedSharesOutstanding"),
        }
    return out


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()
    today = datetime.now(timezone.utc).date()

    try:
        with zipfile.ZipFile(args.archive) as zf:
            available = set(zf.namelist())
        scope = await read_scope(available)
        per_frame, cover = await read_frames(today)
    except NetworkDown as exc:
        sys.stdout.write(f"reseau: {exc} -- sortie 3, rien d'ecrit\n")
        return 3

    cik_of = dict(scope)
    raw_named: dict[str, dict[str, Any]] = {}
    fundamentals: dict[int, dict[str, Any]] = {}
    unreadable = 0
    with zipfile.ZipFile(args.archive) as zf:
        for symbol, cik in scope:
            try:
                raw = json.loads(zf.read(f"CIK{cik:010d}.json"))
                fundamentals[cik] = xbrl_facts.extract_fundamentals(raw)
            except Exception:  # noqa: BLE001 - compté
                unreadable += 1
                continue
            if symbol in NAMED:
                raw_named[symbol] = raw

    rows = []
    for symbol, cik in scope:
        a = qualify(symbol, cover.get(cik), fundamentals.get(cik), "A")
        b = qualify(symbol, cover.get(cik), fundamentals.get(cik), "B")
        rows.append({"symbol": symbol, "cik": cik, "A": a, "B": b})

    counts = {
        "scope": len(scope),
        "illisibles": unreadable,
        "A_sans_actions": sum(1 for r in rows if r["A"]["shares"] is None),
        "A_sans_actions_B_avec": sum(
            1 for r in rows if r["A"]["shares"] is None and r["B"]["shares"] is not None),
        "A_sans_actions_B_computed": sum(
            1 for r in rows if r["A"]["shares"] is None and r["B"]["status"] == dm.MARKET_CAP_COMPUTED),
        "A_avec_actions_B_computed": sum(
            1 for r in rows if r["A"]["shares"] is not None and r["B"]["status"] == dm.MARKET_CAP_COMPUTED),
        "B_par_statut": {},
        "B_base": {},
    }
    for r in rows:
        st = r["B"]["status"]
        counts["B_par_statut"][st] = counts["B_par_statut"].get(st, 0) + 1
        basis = (r["B"]["shares"] or {}).get("basis")
        counts["B_base"][str(basis)] = counts["B_base"].get(str(basis), 0) + 1

    # Q1, Q2, Q3 — le panel nommé
    named = {}
    for symbol in NAMED:
        cik = cik_of.get(symbol)
        row = next((r for r in rows if r["symbol"] == symbol), None)
        named[symbol] = {
            "cik": cik,
            "in_scope": row is not None,
            "in_frames": {q: (cik in f) for q, f in per_frame.items()} if cik else None,
            "share_concepts": share_concepts(raw_named.get(symbol) or {}),
            "A": row["A"] if row else None,
            "B": row["B"] if row else None,
            "relative_valuation_basis": relative_basis(fundamentals.get(cik)) if cik else None,
        }

    # Q4 — le panel de justesse, tiré par la règle du protocole
    flipped = sorted(r["symbol"] for r in rows
                     if r["A"]["shares"] is None and r["B"]["status"] == dm.MARKET_CAP_COMPUTED)
    step = max(1, len(flipped) // PANEL_MAX)
    panel = flipped[::step][:PANEL_MAX]
    for symbol in NAMED:
        if symbol in flipped and symbol not in panel:
            panel.append(symbol)

    prices = rdm.fetch_prices(sorted(set(panel) | set(NAMED)))
    yahoo = yahoo_market_caps(sorted(set(panel) | set(NAMED)))
    by_symbol = {r["symbol"]: r for r in rows}
    checks = []
    for symbol in panel:
        r = by_symbol[symbol]
        quote = prices.get(symbol) or {}
        shares = r["B"]["shares"]
        factor = dm.split_factor_since(quote.get("splits"), shares["as_of"] if shares else None)
        cap = dm.market_capitalization(quote.get("close"), shares, factor)
        ycap = (yahoo.get(symbol) or {}).get("marketCap")
        ratio = (cap / ycap) if cap and ycap else None
        checks.append({
            "symbol": symbol, "basis": shares["basis"] if shares else None,
            "shares": shares["value"] if shares else None,
            "shares_as_of": shares["as_of"] if shares else None,
            "close": quote.get("close"), "split_factor": factor,
            "market_cap": cap, "yahoo_market_cap": ycap, "ratio": ratio,
            "in_band": (ratio is not None and BAND[0] <= ratio <= BAND[1]),
        })
    readable = [c for c in checks if c["ratio"] is not None]
    in_band = sum(1 for c in readable if c["in_band"])
    ttan = next((c for c in checks if c["symbol"] == "TTAN"), None)
    k4 = {
        "flipped": len(flipped), "panel": len(panel), "readable": len(readable),
        "in_band": in_band,
        "share": (in_band / len(readable)) if readable else None,
        "ttan_in_band": bool(ttan and ttan["in_band"]),
    }
    k4["passes"] = bool(k4["share"] is not None and k4["share"] >= K4_SHARE and k4["ttan_in_band"])

    # Q3 — la base de `/relative-valuation` contre les actions implicites de Yahoo
    for symbol in NAMED:
        basis = (named[symbol] or {}).get("relative_valuation_basis") or {}
        y = yahoo.get(symbol) or {}
        implied = (y["marketCap"] / y["price"]) if y.get("marketCap") and y.get("price") else None
        value = basis.get("value")
        ratio = float(value) / implied if value and implied else None
        basis["yahoo_implied_shares"] = implied
        basis["ratio_to_yahoo"] = ratio
        basis["safe"] = ratio is not None and BAND[0] <= ratio <= BAND[1]
        named[symbol]["yahoo"] = y

    out = {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archive": str(args.archive),
        "frames": {q: len(f) for q, f in per_frame.items()},
        "counts": counts,
        "named": named,
        "k4": k4,
        "panel": checks,
        "seconds": round(time.monotonic() - started),
    }
    OUT_JSON.write_text(json.dumps(_plain(out), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"ecrit {OUT_JSON} en {out['seconds']} s\n")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
