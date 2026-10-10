"""Phase 0 du lot « volatilité implicite et chaîne d'options » — sondes rejouables.

    python -m scripts.measure_option_chain source --out <f> [--json <f>]
    python -m scripts.measure_option_chain order  --out <f>
    python -m scripts.measure_option_chain all    --out <f> [--json <f>]

**LECTURE SEULE.** Aucun `INSERT`, aucun `UPDATE`, aucun `create_all`, aucune
écriture ailleurs que dans les fichiers passés en `--out` / `--json`. Les deux
sous-mesures n'émettent que des lectures vers Yahoo, via la session
`curl_cffi` qu'utilise déjà `YFinanceService`.

Les mesures rejouées sont celles de `docs/phase0/implied-volatility-options.md` ;
la décision qu'elles justifient est dans `docs/implied-volatility-options.md`.

**Il existe parce qu'un chiffre publié doit pouvoir être refait.** Tous les
pourcentages servis par `app/services/option_chain.py`, par la description de
la route `/implied-volatility` et par celle de l'outil MCP sortent d'ici, et
`tests/test_option_chain.py::test_every_implied_volatility_figure_SERVED_has
_its_MEASUREMENT` refuse qu'un chiffre y apparaisse sans se retrouver
littéralement dans le document de mesure.

Deux sous-mesures, et elles ne mesurent pas la même chose
---------------------------------------------------------

`source` — CE QUE LA SOURCE SERT VRAIMENT, par symbole. Une lecture sans date
           (qui classe le symbole et rend la chaîne la plus proche), puis une
           lecture par échéance. Pour chaque chaîne : la profondeur en
           strikes, la couverture autour du cours, le taux de lignes dont
           `impliedVolatility` vaut exactement `0.0`, le même taux ventilé par
           liquidité du strike, l'âge de `lastTradeDate`, et l'IV à la monnaie.

           Le panel porte les 6 lignes du portefeuille, AAPL comme témoin
           POSITIF, sept cotations hors US, et `ZZZZ` comme témoin NÉGATIF —
           c'est lui qui mesure le piège central : un symbole inconnu et un
           symbole connu sans options listés servent tous deux une chaîne
           VIDE, et il faut savoir ce qui les distingue dans la MÊME lecture.

`order`  — LA MALADIE ORDRE-DÉPENDANTE, mesurée et pas supposée. Le dépôt a
           payé le cas `funds_data.description` (lève au premier accès, REND
           à un accès ultérieur, 2026-10-04) : un `try/except` avec réessai
           aurait affiché un descriptif faux par intermittence. La sonde
           appelle `options` et `option_chain` dans TROIS ordres différents et
           compare les IV ligne à ligne.

**Toute la trace va dans un fichier UTF-8** (`--out`), jamais dans un `print` :
la console Windows est en cp1252 et un nom hors cp1252 lèverait
`UnicodeEncodeError` au milieu d'un run, c'est-à-dire entre la mesure et sa
sauvegarde. Même motif que `scripts/measure_roic_wacc_spread.py`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

# Les 14 cotations du panel, NOMMÉES, et chacune mesure quelque chose :
#
#   RIO, AIXA, EOG, TMDX, AIXA.DE, TTAN — les 6 lignes du portefeuille, telles
#       qu'elles sont STOCKÉES. `AIXA` n'est pas un symbole Yahoo : le panel le
#       garde exprès, parce que c'est le ticker que le front enverra.
#   AAPL — témoin POSITIF, le marché d'options le plus liquide.
#   RIO.L, PETR4.SA, 6758.T, ISDW.L, VUSA.L, SAP — hors US, dont deux ETF et
#       un ADR (`SAP`, qui cote à New York et passe la regex US du dépôt).
#   ZZZZ — témoin NÉGATIF : symbole qui n'existe pas.
PANEL: tuple[str, ...] = (
    "RIO", "AIXA", "EOG", "TMDX", "AIXA.DE", "TTAN",
    "AAPL",
    "RIO.L", "PETR4.SA", "6758.T", "ISDW.L", "VUSA.L", "SAP",
    "ZZZZ",
)

# Le symbole du test d'ordre, et l'échéance commune aux trois ordres. AAPL
# parce que c'est le seul du panel dont la chaîne soit assez peuplée pour
# qu'une divergence se voie.
ORDER_SYMBOL = "AAPL"

# Pause entre deux lectures. Yahoo n'a pas de quota publié sur cette route :
# on se borne, comme pour les secteurs (cf. le TTL `sectors` de `config.py`),
# parce que le coût d'un appel de trop n'est pas un chiffre périmé mais un
# blocage par IP.
SLEEP_BETWEEN_READS = 0.35

# Les trois classes de sortie que la source produit, nommées ici parce que la
# décision les reprend telles quelles.
CLASS_SERVED = "options_served"
CLASS_NO_LISTED = "known_without_listed_options"
CLASS_UNKNOWN = "symbol_unknown"


def _session() -> Any:
    from curl_cffi import requests as curl_requests

    return curl_requests.Session(impersonate="chrome124")


def _ratio(part: int, whole: int) -> float | None:
    """Part sur total, ou `None` si le total est nul.

    Jamais `0.0` sur un total nul : un taux calculé sur zéro ligne n'est pas
    un taux de zéro, c'est une absence de taux. C'est la règle du dépôt
    (« `null` n'est jamais `0` ») appliquée à la mesure elle-même.
    """
    if whole <= 0:
        return None
    return part / whole


def _fr(value: float | None, digits: int = 1) -> str:
    """Pourcentage à la française, ou `n/a`. Forme attendue par le test."""
    if value is None:
        return "n/a"
    return f"{value * 100:.{digits}f}".replace(".", ",") + " %"


def _rows(frame: Any) -> list[dict[str, Any]]:
    if frame is None:
        return []
    return [
        {str(k): v for k, v in record.items()}
        for record in frame.to_dict(orient="records")
    ]


def _age_days(last_trade: Any, now: datetime) -> float | None:
    """Âge de `lastTradeDate` en jours, ou `None` si la source ne la sert pas."""
    if last_trade is None:
        return None
    try:
        stamp = last_trade.to_pydatetime()
    except AttributeError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    try:
        return (now - stamp).total_seconds() / 86400.0
    except (TypeError, ValueError):
        return None


def _is_missing(value: Any) -> bool:
    """`None`, `NaN`, ou rien du tout. `0.0` n'est PAS manquant."""
    if value is None:
        return True
    try:
        return bool(value != value)  # NaN
    except (TypeError, ValueError):
        return False


def _chain_stats(
    rows: list[dict[str, Any]], spot: float | None, now: datetime
) -> dict[str, Any]:
    """Tout ce qu'une chaîne (calls ou puts) dit d'elle-même."""
    total = len(rows)
    iv_zero = 0
    iv_missing = 0
    iv_positive: list[tuple[float, float]] = []  # (strike, iv)
    bid_zero_or_missing = 0
    ask_zero_or_missing = 0
    volume_missing_or_zero = 0
    oi_zero = 0
    ages: list[float] = []
    # Le taux d'IV à zéro, ventilé par LIQUIDITÉ du strike : c'est la question
    # qui tranche. Un zéro sur un strike jamais traité est banal ; un zéro sur
    # un strike avec de l'intérêt ouvert serait un défaut de la source.
    zero_with_open_interest = 0
    lines_with_open_interest = 0
    zero_without_open_interest = 0
    lines_without_open_interest = 0
    strikes: list[float] = []

    for row in rows:
        strike = row.get("strike")
        if not _is_missing(strike):
            strikes.append(float(strike))
        iv = row.get("impliedVolatility")
        oi = row.get("openInterest")
        has_oi = (not _is_missing(oi)) and float(oi) > 0
        if has_oi:
            lines_with_open_interest += 1
        else:
            lines_without_open_interest += 1
            if _is_missing(oi) or float(oi) == 0:
                oi_zero += 1
        if _is_missing(iv):
            iv_missing += 1
        elif float(iv) == 0.0:
            iv_zero += 1
            if has_oi:
                zero_with_open_interest += 1
            else:
                zero_without_open_interest += 1
        elif not _is_missing(strike):
            iv_positive.append((float(strike), float(iv)))
        bid = row.get("bid")
        if _is_missing(bid) or float(bid) == 0:
            bid_zero_or_missing += 1
        ask = row.get("ask")
        if _is_missing(ask) or float(ask) == 0:
            ask_zero_or_missing += 1
        volume = row.get("volume")
        if _is_missing(volume) or float(volume) == 0:
            volume_missing_or_zero += 1
        age = _age_days(row.get("lastTradeDate"), now)
        if age is not None:
            ages.append(age)

    # L'ATM et sa FRAÎCHEUR PROPRE. C'est la mesure qui décide ce qui est
    # servable : une structure par terme bâtie sur des strikes qui n'ont pas
    # traité depuis des mois n'est pas une anticipation du présent. Le taux
    # global d'ancienneté ne répond pas à la question — il mélange les ailes
    # mortes et le centre vivant.
    atm = None
    if spot and iv_positive:
        strike, iv = min(iv_positive, key=lambda pair: abs(pair[0] - spot))
        row = next(
            (
                r for r in rows
                if not _is_missing(r.get("strike"))
                and float(r["strike"]) == strike
                and not _is_missing(r.get("impliedVolatility"))
                and float(r["impliedVolatility"]) != 0.0
            ),
            {},
        )
        atm = {
            "strike": strike,
            "implied_volatility": iv,
            "moneyness": strike / spot,
            "age_days": _age_days(row.get("lastTradeDate"), now),
            "bid": row.get("bid"),
            "ask": row.get("ask"),
            "volume": row.get("volume"),
            "open_interest": row.get("openInterest"),
        }

    # La BANDE autour du cours — 80 % à 120 % — et sa fraîcheur. C'est le
    # périmètre d'un skew lisible : au-delà, les ailes sont des strikes qui
    # n'ont jamais traité.
    band_ages: list[float] = []
    band_lines = 0
    band_iv: list[float] = []
    if spot:
        for row in rows:
            strike = row.get("strike")
            iv = row.get("impliedVolatility")
            if _is_missing(strike) or _is_missing(iv) or float(iv) == 0.0:
                continue
            m = float(strike) / spot
            if not (0.8 <= m <= 1.2):
                continue
            band_lines += 1
            band_iv.append(float(iv))
            age = _age_days(row.get("lastTradeDate"), now)
            if age is not None:
                band_ages.append(age)
    band = {
        "lines": band_lines,
        "age_over_7d": sum(1 for a in band_ages if a > 7),
        "age_over_7d_rate": _ratio(sum(1 for a in band_ages if a > 7), len(band_ages)),
        "age_over_30d": sum(1 for a in band_ages if a > 30),
        "age_days_max": max(band_ages) if band_ages else None,
        "iv_min": min(band_iv) if band_iv else None,
        "iv_max": max(band_iv) if band_iv else None,
        "age_measurable": len(band_ages),
    }

    return {
        "lines": total,
        "strikes": len(strikes),
        "strike_min": min(strikes) if strikes else None,
        "strike_max": max(strikes) if strikes else None,
        "coverage_low": (min(strikes) / spot) if (strikes and spot) else None,
        "coverage_high": (max(strikes) / spot) if (strikes and spot) else None,
        "iv_zero": iv_zero,
        "iv_zero_rate": _ratio(iv_zero, total),
        "iv_missing": iv_missing,
        "iv_zero_with_open_interest": zero_with_open_interest,
        "iv_zero_rate_with_open_interest": _ratio(
            zero_with_open_interest, lines_with_open_interest
        ),
        "iv_zero_without_open_interest": zero_without_open_interest,
        "iv_zero_rate_without_open_interest": _ratio(
            zero_without_open_interest, lines_without_open_interest
        ),
        "lines_with_open_interest": lines_with_open_interest,
        "bid_zero_or_missing_rate": _ratio(bid_zero_or_missing, total),
        "ask_zero_or_missing_rate": _ratio(ask_zero_or_missing, total),
        "volume_zero_or_missing_rate": _ratio(volume_missing_or_zero, total),
        "open_interest_zero": oi_zero,
        "age_days_max": max(ages) if ages else None,
        "age_days_median": (
            sorted(ages)[len(ages) // 2] if ages else None
        ),
        "age_over_7d": sum(1 for a in ages if a > 7),
        "age_over_7d_rate": _ratio(sum(1 for a in ages if a > 7), len(ages)),
        "age_over_30d": sum(1 for a in ages if a > 30),
        "age_over_30d_rate": _ratio(sum(1 for a in ages if a > 30), len(ages)),
        "age_measurable": len(ages),
        "atm": atm,
        "band_80_120": band,
    }


def measure_source(
    symbols: tuple[str, ...], out: list[str]
) -> dict[str, Any]:
    """Ce que la source sert vraiment, symbole par symbole."""
    import yfinance as yf

    session = _session()
    now = datetime.now(tz=timezone.utc)
    report: dict[str, Any] = {
        "measured_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "yfinance_version": yf.__version__,
        "symbols": {},
    }

    out.append("## 1. Ce que la source sert, par symbole")
    out.append("")
    out.append(f"Mesuré le {report['measured_at']}, yfinance {yf.__version__}.")
    out.append("")

    for symbol in symbols:
        entry: dict[str, Any] = {"symbol": symbol}
        ticker = yf.Ticker(symbol, session=session)
        t0 = time.monotonic()
        raised: str | None = None
        try:
            first = ticker.option_chain()
        except Exception as exc:  # noqa: BLE001 — on MESURE ce qui est levé
            raised = f"{type(exc).__name__}: {exc}"
            first = None
        entry["first_read_seconds"] = round(time.monotonic() - t0, 3)
        entry["first_read_raised"] = raised

        # Le DISCRIMINATEUR, et il est dans la MÊME lecture : après
        # `option_chain()`, `_underlying` porte le bloc `quote` que Yahoo a
        # servi. Vide => `optionChain.result` était une liste VIDE, donc Yahoo
        # ne connaît pas ce symbole. Non vide avec zéro échéance => le symbole
        # existe et n'a pas d'options listées.
        underlying = getattr(ticker, "_underlying", {}) or {}
        expirations = list(ticker.options) if raised is None else []
        entry["underlying_keys"] = len(underlying)
        entry["expirations"] = expirations
        entry["expiration_count"] = len(expirations)
        spot = underlying.get("regularMarketPrice")
        entry["spot"] = spot
        entry["currency"] = underlying.get("currency")
        entry["exchange"] = underlying.get("exchange")
        entry["quote_type"] = underlying.get("quoteType")

        if raised is not None:
            entry["classification"] = "raised"
        elif not underlying:
            entry["classification"] = CLASS_UNKNOWN
        elif not expirations:
            entry["classification"] = CLASS_NO_LISTED
        else:
            entry["classification"] = CLASS_SERVED

        out.append(f"### {symbol} — `{entry['classification']}`")
        out.append("")
        out.append(
            f"- lecture sans date : {entry['first_read_seconds']} s, "
            f"levée : {raised or 'aucune'}"
        )
        out.append(
            f"- bloc `quote` de la MÊME lecture : {len(underlying)} clés, "
            f"cours {spot}, devise {entry['currency']}, "
            f"place {entry['exchange']}, type {entry['quote_type']}"
        )
        out.append(f"- échéances : {len(expirations)}")

        chains: list[dict[str, Any]] = []
        if entry["classification"] == CLASS_SERVED:
            # Les écarts entre échéances consécutives : c'est ça, « y a-t-il
            # des trous ». Un calendrier d'options n'est PAS régulier, et le
            # dire est la moitié de la mesure.
            days = []
            for iso in expirations:
                stamp = datetime.fromisoformat(iso).replace(tzinfo=timezone.utc)
                days.append(round((stamp - now).total_seconds() / 86400.0, 2))
            entry["days_to_expiry"] = days
            entry["gaps_days"] = [
                round(b - a, 2) for a, b in zip(days, days[1:])
            ]
            out.append(
                f"- distance en jours : de {min(days)} à {max(days)} ; "
                f"écarts consécutifs : {sorted(set(entry['gaps_days']))}"
            )
            out.append("")
            out.append(
                "| échéance | j | calls | puts | strikes | couverture "
                "(min/cours → max/cours) | IV=0,0 | IV=0,0 avec OI | "
                "âge max (j) | âge > 7 j | bande 80-120 % : lignes / âge > 7 j "
                "| IV ATM |"
            )
            out.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
            for iso in expirations:
                time.sleep(SLEEP_BETWEEN_READS)
                try:
                    chain = ticker.option_chain(iso)
                except Exception as exc:  # noqa: BLE001
                    chains.append({"expiration": iso,
                                   "raised": f"{type(exc).__name__}: {exc}"})
                    out.append(f"| {iso} | — | levée : {type(exc).__name__} "
                               "| | | | | | | |")
                    continue
                calls = _rows(chain.calls)
                puts = _rows(chain.puts)
                chain_spot = (chain.underlying or {}).get(
                    "regularMarketPrice", spot
                )
                both = calls + puts
                stats = {
                    "expiration": iso,
                    "calls": _chain_stats(calls, chain_spot, now),
                    "puts": _chain_stats(puts, chain_spot, now),
                    "both": _chain_stats(both, chain_spot, now),
                    "spot": chain_spot,
                }
                chains.append(stats)
                b = stats["both"]
                c = stats["calls"]
                atm_txt = (
                    f"{c['atm']['implied_volatility']:.4f} @ "
                    f"{c['atm']['strike']} "
                    f"(âge {c['atm']['age_days'] and round(c['atm']['age_days'], 1)} j)"
                    if c["atm"] else "aucune"
                )
                band = b["band_80_120"]
                out.append(
                    f"| {iso} | {round((datetime.fromisoformat(iso).replace(tzinfo=timezone.utc) - now).total_seconds() / 86400.0, 1)} "
                    f"| {len(calls)} | {len(puts)} | {b['strikes']} "
                    f"| {_fr(b['coverage_low'], 0)} → {_fr(b['coverage_high'], 0)} "
                    f"| {_fr(b['iv_zero_rate'])} ({b['iv_zero']}/{b['lines']}) "
                    f"| {_fr(b['iv_zero_rate_with_open_interest'])} "
                    f"| {b['age_days_max'] and round(b['age_days_max'], 1)} "
                    f"| {_fr(b['age_over_7d_rate'])} "
                    f"| {band['lines']} / {_fr(band['age_over_7d_rate'])} "
                    f"| {atm_txt} |"
                )
        elif entry["classification"] == CLASS_NO_LISTED:
            # La deuxième moitié du piège : une chaîne demandée sur une date
            # arbitraire. Ce qu'elle fait N'EST PAS la même chose que le tuple
            # vide, et les deux doivent être nommés séparément.
            try:
                ticker.option_chain("2026-10-16")
                entry["explicit_date_behaviour"] = "returned"
            except Exception as exc:  # noqa: BLE001
                entry["explicit_date_behaviour"] = (
                    f"{type(exc).__name__}: {exc}"
                )
            no_date = getattr(first, "calls", "n/a")
            entry["no_date_all_none"] = (
                first is not None
                and first.calls is None
                and first.puts is None
                and first.underlying is None
            )
            out.append(
                f"- `option_chain()` sans date : trois champs `None` ? "
                f"{entry['no_date_all_none']} (type servi : "
                f"{type(first).__name__}, {len(first) if first is not None else '-'} champs)"
            )
            out.append(
                f"- `option_chain('2026-10-16')` : "
                f"{entry['explicit_date_behaviour']}"
            )
            del no_date
        else:
            entry["no_date_all_none"] = (
                first is not None
                and first.calls is None
                and first.puts is None
                and first.underlying is None
            )
            try:
                ticker.option_chain("2026-10-16")
                entry["explicit_date_behaviour"] = "returned"
            except Exception as exc:  # noqa: BLE001
                entry["explicit_date_behaviour"] = (
                    f"{type(exc).__name__}: {exc}"
                )
            out.append(
                f"- `option_chain()` sans date : trois champs `None` ? "
                f"{entry['no_date_all_none']}"
            )
            out.append(
                f"- `option_chain('2026-10-16')` : "
                f"{entry['explicit_date_behaviour']}"
            )

        entry["chains"] = chains
        out.append("")
        report["symbols"][symbol] = entry
        time.sleep(SLEEP_BETWEEN_READS)

    # Le tableau de synthèse : une ligne par symbole, et il doit tenir en un
    # écran parce que c'est lui qu'on relit.
    out.append("### Synthèse — une ligne par symbole")
    out.append("")
    out.append(
        "| symbole | classe | clés `quote` | échéances | strikes (tous) | "
        "IV=0,0 (tous) | IV=0,0 avec OI | âge max (j) |"
    )
    out.append("|---|---|---|---|---|---|---|---|")
    for symbol in symbols:
        entry = report["symbols"][symbol]
        chains = [c for c in entry.get("chains", []) if "both" in c]
        lines = sum(c["both"]["lines"] for c in chains)
        zeros = sum(c["both"]["iv_zero"] for c in chains)
        with_oi = sum(c["both"]["lines_with_open_interest"] for c in chains)
        zeros_oi = sum(
            c["both"]["iv_zero_with_open_interest"] for c in chains
        )
        strikes = sum(c["both"]["strikes"] for c in chains)
        ages = [
            c["both"]["age_days_max"] for c in chains
            if c["both"]["age_days_max"] is not None
        ]
        entry["totals"] = {
            "lines": lines,
            "iv_zero": zeros,
            "iv_zero_rate": _ratio(zeros, lines),
            "lines_with_open_interest": with_oi,
            "iv_zero_with_open_interest": zeros_oi,
            "iv_zero_rate_with_open_interest": _ratio(zeros_oi, with_oi),
            "strikes": strikes,
            "age_days_max": max(ages) if ages else None,
        }
        t = entry["totals"]
        out.append(
            f"| {symbol} | `{entry['classification']}` "
            f"| {entry['underlying_keys']} | {entry['expiration_count']} "
            f"| {strikes} | {_fr(t['iv_zero_rate'])} ({zeros}/{lines}) "
            f"| {_fr(t['iv_zero_rate_with_open_interest'])} ({zeros_oi}/{with_oi}) "
            f"| {t['age_days_max'] and round(t['age_days_max'], 1)} |"
        )
    out.append("")
    return report


def measure_order(out: list[str]) -> dict[str, Any]:
    """La maladie ordre-dépendante : trois ordres, comparés ligne à ligne."""
    import yfinance as yf

    session = _session()
    out.append("## 2. La maladie ORDRE-DÉPENDANTE — mesurée, pas supposée")
    out.append("")
    out.append(
        "Le dépôt a payé `funds_data.description` le 2026-10-04 : il LÈVE au "
        "premier accès et REND à un accès ultérieur. Un `try/except` avec "
        "réessai aurait affiché un descriptif faux par intermittence. La "
        "question est donc : `options` / `option_chain` ont-ils la même "
        "maladie ?"
    )
    out.append("")

    report: dict[str, Any] = {"symbol": ORDER_SYMBOL, "orders": {}}
    probe = yf.Ticker(ORDER_SYMBOL, session=session)
    expirations = list(probe.options)
    if not expirations:
        out.append(
            f"**{ORDER_SYMBOL} ne sert aucune échéance : l'ordre n'est pas "
            "mesurable sur ce symbole.**"
        )
        report["measurable"] = False
        return report
    report["measurable"] = True
    # La deuxième échéance et pas la première : la première est aussi celle
    # que `option_chain()` sans date rend, et l'ordre C la lirait deux fois.
    target = expirations[1] if len(expirations) > 1 else expirations[0]
    report["expiration"] = target

    def signature(chain: Any) -> dict[str, Any]:
        calls = _rows(chain.calls)
        return {
            "lines": len(calls),
            # Le `repr` exact de chaque flottant, pas une égalité approchée :
            # c'est la forme d'empreinte que `test_total_return.py` utilise.
            "iv": [repr(row.get("impliedVolatility")) for row in calls],
            "strikes": [repr(row.get("strike")) for row in calls],
            "spot": repr((chain.underlying or {}).get("regularMarketPrice")),
        }

    # Ordre A : la chaîne datée DIRECTEMENT, sans lire `options` d'abord.
    a = yf.Ticker(ORDER_SYMBOL, session=session)
    report["orders"]["A_chain_dated_first"] = signature(a.option_chain(target))
    time.sleep(SLEEP_BETWEEN_READS)
    # Ordre B : `options` d'abord, puis la chaîne datée.
    b = yf.Ticker(ORDER_SYMBOL, session=session)
    _ = b.options
    report["orders"]["B_options_then_chain"] = signature(b.option_chain(target))
    time.sleep(SLEEP_BETWEEN_READS)
    # Ordre C : la chaîne SANS date d'abord, puis la chaîne datée.
    c = yf.Ticker(ORDER_SYMBOL, session=session)
    c.option_chain()
    report["orders"]["C_undated_then_dated"] = signature(c.option_chain(target))

    keys = list(report["orders"])
    ref = report["orders"][keys[0]]
    report["identical"] = all(
        report["orders"][k]["iv"] == ref["iv"]
        and report["orders"][k]["strikes"] == ref["strikes"]
        for k in keys
    )
    out.append(f"Symbole `{ORDER_SYMBOL}`, échéance `{target}`.")
    out.append("")
    out.append("| ordre | lignes calls | empreinte IV | empreinte strikes | cours |")
    out.append("|---|---|---|---|---|")
    for k in keys:
        s = report["orders"][k]
        out.append(
            f"| {k} | {s['lines']} "
            f"| {'identique' if s['iv'] == ref['iv'] else 'DIFFÉRENTE'} "
            f"| {'identique' if s['strikes'] == ref['strikes'] else 'DIFFÉRENTE'} "
            f"| {s['spot']} |"
        )
    out.append("")
    out.append(
        f"**Verdict : {'aucune dépendance à l ordre' if report['identical'] else 'DÉPENDANCE À L ORDRE'}** "
        f"sur les trois ordres mesurés."
    )
    out.append("")

    # Le second accès sur un symbole qui ne sert RIEN : est-ce que le vide
    # devient une chaîne au deuxième appel ?
    out.append("### Le vide est-il STABLE au second accès ?")
    out.append("")
    out.append("| symbole | 1er appel | 2e appel | `options` après |")
    out.append("|---|---|---|---|")
    report["empty_stability"] = {}
    for symbol in ("RIO.L", "AIXA.DE", "ZZZZ"):
        t = yf.Ticker(symbol, session=session)
        first = t.option_chain()
        time.sleep(SLEEP_BETWEEN_READS)
        second = t.option_chain()
        after = list(t.options)
        row = {
            "first_all_none": first.calls is None and first.underlying is None,
            "second_all_none": second.calls is None and second.underlying is None,
            "options_after": after,
            "underlying_keys": len(getattr(t, "_underlying", {}) or {}),
        }
        report["empty_stability"][symbol] = row
        out.append(
            f"| {symbol} | trois `None` : {row['first_all_none']} "
            f"| trois `None` : {row['second_all_none']} | {after} |"
        )
        time.sleep(SLEEP_BETWEEN_READS)
    out.append("")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Phase 0 — volatilité implicite et chaîne d'options"
    )
    parser.add_argument("mode", choices=("source", "order", "all"))
    parser.add_argument("--out", required=True, help="trace Markdown (UTF-8)")
    parser.add_argument("--json", help="rapport JSON brut")
    parser.add_argument(
        "--symbols",
        help="liste de symboles séparés par des virgules (défaut : le PANEL)",
    )
    args = parser.parse_args()

    symbols = (
        tuple(s.strip().upper() for s in args.symbols.split(",") if s.strip())
        if args.symbols
        else PANEL
    )

    out: list[str] = [
        "# Phase 0 — volatilité implicite et chaîne d'options (trace brute)",
        "",
        "Produit par `python -m scripts.measure_option_chain "
        f"{args.mode} --out …`. **Lecture seule.**",
        "",
    ]
    report: dict[str, Any] = {"mode": args.mode}
    if args.mode in ("source", "all"):
        report["source"] = measure_source(symbols, out)
    if args.mode in ("order", "all"):
        report["order"] = measure_order(out)

    Path(args.out).write_text("\n".join(out) + "\n", encoding="utf-8")
    if args.json:
        Path(args.json).write_text(
            json.dumps(report, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
