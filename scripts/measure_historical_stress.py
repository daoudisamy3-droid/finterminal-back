"""Phase 0 du lot « stress tests historiques » — quatre sondes, rejouables.

    python -m scripts.measure_historical_stress depth     --out <f> [--json <f>]
    python -m scripts.measure_historical_stress episodes  --out <f> [--json <f>]
    python -m scripts.measure_historical_stress fx        --out <f> [--json <f>]
    python -m scripts.measure_historical_stress coverage  --out <f> [--json <f>]
    python -m scripts.measure_historical_stress all       --out <f> [--json <f>]

**LECTURE SEULE.** Aucun `INSERT`, aucun `UPDATE`, aucun `create_all`, aucune
écriture ailleurs que dans les fichiers passés en `--out` / `--json`. Les
quatre sondes n'émettent que des `GET` vers Yahoo et l'API SDMX de la BCE.

Les mesures rejouées sont celles de `docs/phase0/portfolio-historical-stress.md` ;
la décision qu'elles justifient est dans `docs/portfolio-historical-stress.md`.

**Il existe parce qu'un chiffre publié doit pouvoir être refait.** Tous les
pourcentages servis par la route, par l'outil MCP et par la docstring du module
`portfolio_stress` sortent d'ici, et
`tests/test_portfolio_stress.py::test_every_historical_stress_figure_SERVED_has_its_MEASUREMENT`
refuse qu'un chiffre apparaisse dans un texte servi sans se retrouver
littéralement dans le document de mesure.

Quatre sous-mesures, et elles ne mesurent pas la même chose
------------------------------------------------------------

`depth`    — la PROFONDEUR d'historique par ligne, qui DÉCIDE la forme du
             payload. Pour chaque symbole de cotation : nombre de séances
             quotidiennes servies, première et dernière séance, devise lue
             dans `history_metadata` (jamais déduite du suffixe). C'est elle
             qui dit quel épisode couvre quelle ligne, et c'est la seule
             mesure dont dépend la couverture.

             Elle sonde aussi la série de RÉFÉRENCE et son alternative
             (`^SP500TR`, `^STOXX50E`, `URTH`) : un refus de série doit être
             mesuré, pas supposé.

`episodes`  — les DATES de pic et de creux, dérivées des clôtures de la série
             de référence dans chaque fenêtre calendaire. Elle rejoue la même
             dérivation sur `^SP500TR` : si le choix de la série déplaçait les
             dates, la décision de servir `^GSPC` aurait un coût, et il faut
             le chiffrer avant de choisir.

`fx`        — la PROFONDEUR de la série ECB `EXR.D.USD.EUR.SP00.A` et les
             taux aux bornes mesurées. Elle mesure aussi le mode de panne
             d'une fenêtre TROP LARGE, parce que c'est lui qui a dicté « un
             appel par épisode » plutôt qu'un appel unique.

`coverage`  — la COUVERTURE et les deux grandeurs étiquetées, ligne par
             ligne, à partir des poids RÉELLEMENT SERVIS par
             `/api/v1/portfolio/risk`. Les poids ne sont pas recalculés ici :
             la sonde lit ceux de la production, précisément pour pouvoir
             vérifier que la route de stress sert les MÊMES.

             Exige `FINTERMINAL_API_KEY` dans l'environnement (ou `--key`). La
             clé n'est JAMAIS écrite dans la trace.

**Toute la trace va dans un fichier UTF-8** (`--out`), jamais dans un `print` :
la console Windows est en cp1252 et un symbole hors cp1252 lèverait
`UnicodeEncodeError` au milieu d'un run, c'est-à-dire entre la mesure et sa
sauvegarde. Même motif que `scripts/measure_roic_wacc_spread.py`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from scripts._acces_api import en_tete_proprietaire

# --- Panels sondés, et chacun protège une décision nommée --------------------

#: Les cotations du portefeuille servi, plus `RIO.L`. `RIO.L` n'est PAS une
#: ligne du portefeuille : il est là parce qu'il cote en GBp, donc parce qu'il
#: est le seul à mesurer que la reconstruction du rendement total s'applique
#: bien aux lignes en sous-unité sur la profondeur d'un épisode.
QUOTE_SYMBOLS = ("RIO", "EOG", "AIXA.DE", "TMDX", "TTAN", "RIO.L")

#: Séries de référence candidates. `^GSPC` est retenue ; les trois autres sont
#: là pour que leur refus soit MESURÉ.
#: - `^SP500TR` : rendement total, mais 61 ans de moins — l'alternative sérieuse.
#: - `^STOXX50E` : ne remonte pas assez haut pour dater 2008.
#: - `URTH` : ETF monde, ne remonte pas assez haut non plus.
REFERENCE_CANDIDATES = ("^GSPC", "^SP500TR", "^STOXX50E", "URTH")

#: La fenêtre calendaire est la SEULE constante d'un épisode. Elle est reprise
#: de `app.services.portfolio_stress.EPISODES` plutôt que recopiée : deux
#: tables de la même fenêtre divergeraient au premier ajustement, et la sonde
#: cesserait de mesurer ce que le service sert.
def _episodes() -> tuple[tuple[str, date, date], ...]:
    from app.services.portfolio_stress import EPISODES

    return tuple((e.key, e.start, e.end) for e in EPISODES)


class _NoCache:
    """Cache INERTE, et ce n'est pas un détail de confort.

    Une sonde qui lirait le cache de production mesurerait une mesure
    précédente et pas la source — exactement le faux vert que ce dépôt
    proscrit. `EcbClient` n'appelle que `get`, `set` et le `build_key`
    statique de la classe `Cache`, donc ces deux méthodes suffisent.
    """

    enabled = False

    async def get(self, key: str) -> Any:
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        return None


def _history(symbol: str) -> tuple[dict[date, float], dict[date, float], str | None]:
    """Clôtures cotées, dividendes et devise d'un symbole. `auto_adjust=False`.

    On ne lit JAMAIS `Adj Close` (faux d'un facteur 100 sur une sous-unité) :
    la sonde reconstruit comme le service, par `total_return`, pour que les
    deux ne puissent pas diverger.
    """
    import yfinance as yf

    ticker = yf.Ticker(symbol)
    frame = ticker.history(period="max", interval="1d", auto_adjust=False)
    closes: dict[date, float] = {}
    dividends: dict[date, float] = {}
    if frame is None or frame.empty:
        return closes, dividends, None
    for stamp, row in zip(frame.index, frame.to_dict("records")):
        day = stamp.date()
        close = row.get("Close")
        if close is not None and close == close and close > 0:
            closes[day] = float(close)
        amount = row.get("Dividends")
        if amount is not None and amount == amount and amount > 0:
            dividends[day] = float(amount)
    currency = (getattr(ticker, "history_metadata", None) or {}).get("currency")
    return closes, dividends, currency


# --- Sonde 1 : la profondeur, qui décide la forme ----------------------------


def measure_depth() -> tuple[list[str], dict[str, Any]]:
    lines = ["# Sonde `depth` — profondeur d'historique par ligne", ""]
    raw: dict[str, Any] = {}
    for symbol in QUOTE_SYMBOLS + REFERENCE_CANDIDATES:
        closes, dividends, currency = _history(symbol)
        if not closes:
            raw[symbol] = {"sessions": 0, "reason": "no_daily_history_served"}
            lines.append(f"- `{symbol}` : AUCUNE séance servie")
            continue
        entry = {
            "sessions": len(closes),
            "first_session": min(closes).isoformat(),
            "last_session": max(closes).isoformat(),
            "currency": currency,
            "nonzero_dividends": len(dividends),
        }
        raw[symbol] = entry
        lines.append(
            f"- `{symbol}` : {entry['sessions']} séances, "
            f"{entry['first_session']} → {entry['last_session']}, "
            f"devise `{currency}`, {entry['nonzero_dividends']} détachements"
        )
    lines.append("")
    return lines, raw


# --- Sonde 2 : les dates, dérivées et jamais écrites en dur ------------------


def _derive(closes: dict[date, float], start: date, end: date) -> dict[str, Any]:
    window = sorted(d for d in closes if start <= d <= end)
    if not window:
        return {"reason": "no_reference_session_in_search_window"}
    peak_day = max(window, key=lambda d: closes[d])
    trough_day = min((d for d in window if d >= peak_day), key=lambda d: closes[d])
    return {
        "sessions_in_window": len(window),
        "peak_date": peak_day.isoformat(),
        "peak_close": closes[peak_day],
        "trough_date": trough_day.isoformat(),
        "trough_close": closes[trough_day],
        "drawdown_pct": (closes[trough_day] / closes[peak_day] - 1.0) * 100.0,
        "peak_on_window_edge": peak_day == window[0],
    }


def measure_episodes() -> tuple[list[str], dict[str, Any]]:
    lines = ["# Sonde `episodes` — pic et creux MESURÉS, deux séries", ""]
    raw: dict[str, Any] = {}
    for series in ("^GSPC", "^SP500TR"):
        closes, _, _ = _history(series)
        raw[series] = {}
        for key, start, end in _episodes():
            block = _derive(closes, start, end)
            raw[series][key] = block
            if "reason" in block:
                lines.append(f"- `{series}` / {key} : {block['reason']}")
                continue
            lines.append(
                f"- `{series}` / {key} : pic {block['peak_date']} "
                f"({block['peak_close']:.2f}), creux {block['trough_date']} "
                f"({block['trough_close']:.2f}), drawdown "
                f"{block['drawdown_pct']:.3f} %, "
                f"{block['sessions_in_window']} séances dans la fenêtre"
            )
    agree = all(
        raw["^GSPC"][k].get("peak_date") == raw["^SP500TR"][k].get("peak_date")
        and raw["^GSPC"][k].get("trough_date") == raw["^SP500TR"][k].get("trough_date")
        for k, _, _ in _episodes()
    )
    raw["series_choice_moves_the_dates"] = not agree
    lines += [
        "",
        f"Le choix de la série DÉPLACE les dates : **{'oui' if not agree else 'non'}**.",
        "",
    ]
    return lines, raw


# --- Sonde 3 : la devise, sa profondeur et son mode de panne -----------------


def measure_fx() -> tuple[list[str], dict[str, Any]]:
    from app.services.ecb import EcbClient

    async def _run() -> dict[str, Any]:
        client = EcbClient(_NoCache())
        out: dict[str, Any] = {}
        windows: list[tuple[str, date, date]] = [
            # La fenêtre TROP LARGE, mesurée pour son mode de panne.
            ("full_1990_today", date(1990, 1, 1), date.today()),
            # L'origine réelle de la série.
            ("origin_probe", date(1995, 1, 1), date(2000, 12, 31)),
        ]
        windows += [(key, start, end) for key, start, end in _episodes()]
        for label, start, end in windows:
            rates = await client.get_reference_rates("USD", start, end)
            if not rates:
                out[label] = {"rates": 0, "reason": "none_returned"}
                continue
            days = sorted(rates)
            out[label] = {
                "rates": len(days),
                "first": days[0],
                "first_value": rates[days[0]],
                "last": days[-1],
                "last_value": rates[days[-1]],
            }
        await client.close()
        return out

    raw = asyncio.run(_run())
    lines = ["# Sonde `fx` — profondeur ECB `EXR.D.USD.EUR.SP00.A`", ""]
    for label, entry in raw.items():
        if entry.get("rates", 0) == 0:
            lines.append(f"- `{label}` : AUCUN taux rendu ({entry.get('reason')})")
            continue
        lines.append(
            f"- `{label}` : {entry['rates']} taux, {entry['first']} "
            f"({entry['first_value']}) → {entry['last']} ({entry['last_value']})"
        )
    lines.append("")
    return lines, raw


# --- Sonde 4 : la couverture, sur les poids RÉELLEMENT SERVIS ----------------


def measure_coverage(
    base: str, key: str, risk_json: str | None = None
) -> tuple[list[str], dict[str, Any]]:
    """Couverture par épisode, en poids et en lignes, et les deux grandeurs.

    Les poids viennent de `/api/v1/portfolio/risk`, **jamais recalculés ici** :
    c'est précisément ce qui permet de vérifier que la route de stress sert les
    MÊMES poids, et pas une seconde version du même chiffre.

    `--risk-json` accepte une CAPTURE de ce payload au lieu de l'appel. Ce
    n'est pas une commodité : la clé partagée vit sur Railway et le poste qui
    rejoue la mesure ne l'a pas toujours sous la main (`railway link` est
    interactif). Une capture datée est une entrée mesurée ; ce qui serait faux
    serait d'inventer les poids. La capture porte son `as_of`, donc la trace
    dit toujours de quelle séance elle parle.
    """
    from app.services.total_return import total_return_factors

    if risk_json:
        risk = json.loads(Path(risk_json).read_text(encoding="utf-8"))
        # Le relais MCP enveloppe la réponse dans `{http_status, body}` : on
        # accepte les deux formes plutôt que d'exiger un découpage manuel,
        # qui est exactement l'endroit où une capture se corrompt.
        risk = risk.get("body", risk)
    else:
        headers = {"X-FinTerminal-Key": key, **en_tete_proprietaire()}
        with httpx.Client(timeout=60.0, headers=headers) as client:
            risk = client.get(f"{base}/api/v1/portfolio/risk").json()

    positions = risk["positions"]
    weights = risk["portfolio"]["weights"]
    weights_eur = risk["portfolio_eur"]["weights"]

    # Les séries, une fois, réutilisées par les trois épisodes.
    series: dict[str, tuple[dict[date, float], dict[date, float]]] = {}
    for position in positions:
        quote = position["quote_ticker"]
        if quote not in series:
            closes, dividends, _ = _history(quote)
            series[quote] = (closes, dividends)

    reference_closes, _, _ = _history("^GSPC")

    from app.services.ecb import EcbClient

    async def _rates() -> dict[str, dict[str, float]]:
        client = EcbClient(_NoCache())
        out: dict[str, dict[str, float]] = {}
        for label, start, end in _episodes():
            out[label] = await client.get_reference_rates("USD", start, end) or {}
        await client.close()
        return out

    fx_by_episode = asyncio.run(_rates())

    lines = ["# Sonde `coverage` — couverture et deux grandeurs étiquetées", ""]
    raw: dict[str, Any] = {
        "as_of": risk["as_of"],
        "lines_total": len(positions),
        "weights_from": "/api/v1/portfolio/risk",
        "episodes": {},
    }

    for key_ep, start, end in _episodes():
        reference = _derive(reference_closes, start, end)
        peak = date.fromisoformat(reference["peak_date"])
        trough = date.fromisoformat(reference["trough_date"])
        rates = fx_by_episode[key_ep]
        rows: list[dict[str, Any]] = []
        for position in positions:
            ticker = position["ticker"]
            quote = position["quote_ticker"]
            currency = position["currency"]
            closes, dividends = series[quote]
            weight = weights.get(ticker, 0.0)
            weight_eur_value = weights_eur.get(ticker, 0.0)
            if not closes or min(closes) > peak:
                rows.append(
                    {
                        "ticker": ticker,
                        "covered": False,
                        "weight": weight,
                        "reason": f"no_price_history_before_{peak.isoformat()}",
                        "first_session": min(closes).isoformat() if closes else None,
                    }
                )
                continue
            factors = total_return_factors(closes, dividends)
            peak_session = max(d for d in closes if d <= peak)
            trough_session = max(d for d in closes if d <= trough)
            level_peak = closes[peak_session] * factors[peak_session]
            level_trough = closes[trough_session] * factors[trough_session]
            native = (level_trough / level_peak - 1.0) * 100.0
            rate_peak = rates.get(peak_session.isoformat())
            rate_trough = rates.get(trough_session.isoformat())
            usd = eur = None
            if currency.upper() == "USD":
                usd = native
                if rate_peak and rate_trough:
                    eur = (
                        (level_trough / rate_trough) / (level_peak / rate_peak) - 1.0
                    ) * 100.0
            else:
                eur = native
                if rate_peak and rate_trough:
                    usd = (
                        (level_trough * rate_trough) / (level_peak * rate_peak) - 1.0
                    ) * 100.0
            rows.append(
                {
                    "ticker": ticker,
                    "covered": True,
                    "weight": weight,
                    "weight_eur": weight_eur_value,
                    "currency": currency,
                    "peak_session": peak_session.isoformat(),
                    "trough_session": trough_session.isoformat(),
                    "sessions_aligned": peak_session == peak
                    and trough_session == trough,
                    "fx_peak": rate_peak,
                    "fx_trough": rate_trough,
                    "r_native_pct": native,
                    "r_usd_pct": usd,
                    "r_eur_pct": eur,
                    # Le PRIX seul, pour chiffrer ce que coûterait de ne pas
                    # reconstruire le rendement total. Jamais servi.
                    "r_price_only_pct": (
                        closes[trough_session] / closes[peak_session] - 1.0
                    )
                    * 100.0,
                }
            )

        covered = [r for r in rows if r["covered"]]
        weight_covered = sum(r["weight"] for r in covered)
        weight_covered_eur = sum(r["weight_eur"] for r in covered)
        impact_usd = sum(r["weight"] * r["r_usd_pct"] for r in covered)
        impact_eur = sum(r["weight_eur"] * r["r_eur_pct"] for r in covered)
        # L'agrégat NON CONVERTI : mesuré pour montrer qu'il est faux, jamais
        # servi. Une somme pondérée de rendements mesurés dans deux devises
        # différentes ne répond à aucune question.
        impact_unconverted = sum(r["weight"] * r["r_native_pct"] for r in covered)
        entry = {
            "reference": reference,
            "lines": rows,
            "lines_covered": len(covered),
            "lines_total": len(positions),
            "distinct_underlyings_covered": len({r["ticker"] for r in covered}),
            "weight_covered": weight_covered,
            "weight_uncovered": 1.0 - weight_covered,
            "weight_covered_eur": weight_covered_eur,
            "impact_portfolio_usd_pct": impact_usd,
            "impact_portfolio_eur_pct": impact_eur,
            "impact_on_covered_usd_pct": impact_usd / weight_covered
            if weight_covered
            else None,
            "impact_on_covered_eur_pct": impact_eur / weight_covered_eur
            if weight_covered_eur
            else None,
            "impact_unconverted_pct_NOT_SERVED": impact_unconverted,
            "currency_gap_points": impact_eur - impact_usd,
        }
        raw["episodes"][key_ep] = entry
        lines += [
            f"## {key_ep} — pic {reference['peak_date']}, "
            f"creux {reference['trough_date']}",
            "",
            f"- référence `^GSPC` : drawdown {reference['drawdown_pct']:.3f} %",
            f"- lignes couvertes : {len(covered)} sur {len(positions)}",
            f"- poids couvert : {weight_covered * 100:.4f} %, "
            f"non couvert {(1.0 - weight_covered) * 100:.4f} %",
            f"- impact portefeuille USD : {impact_usd:.4f} % "
            f"(sous-estimé par construction)",
            f"- impact sur la part couverte USD : "
            f"{entry['impact_on_covered_usd_pct']:.4f} %",
            f"- impact portefeuille EUR : {impact_eur:.4f} %",
            f"- impact sur la part couverte EUR : "
            f"{entry['impact_on_covered_eur_pct']:.4f} %",
            f"- écart de devise : {impact_eur - impact_usd:.4f} points",
            f"- agrégat NON converti (jamais servi) : {impact_unconverted:.4f} %",
            "",
            "| ligne | poids | couverte | natif | USD | EUR | prix seul |",
            "|---|---:|---|---:|---:|---:|---:|",
        ]
        for row in rows:
            if not row["covered"]:
                lines.append(
                    f"| `{row['ticker']}` | {row['weight'] * 100:.4f} % | "
                    f"non — `{row['reason']}` | — | — | — | — |"
                )
                continue
            lines.append(
                f"| `{row['ticker']}` | {row['weight'] * 100:.4f} % | oui | "
                f"{row['r_native_pct']:.4f} % | {row['r_usd_pct']:.4f} % | "
                f"{row['r_eur_pct']:.4f} % | {row['r_price_only_pct']:.4f} % |"
            )
        lines.append("")
    return lines, raw


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mesure",
        choices=("depth", "episodes", "fx", "coverage", "all"),
        help="la sonde à jouer — POSITIONNEL, jamais une option",
    )
    parser.add_argument("--out", required=True, help="trace Markdown, UTF-8")
    parser.add_argument("--json", dest="json_out", help="mesures brutes, JSON")
    parser.add_argument(
        "--base",
        default="https://finterminal-back-production.up.railway.app",
        help="base de l'API pour la sonde `coverage`",
    )
    parser.add_argument(
        "--key",
        help="par défaut : $FINTERMINAL_API_KEY. Jamais écrite dans la trace.",
    )
    parser.add_argument(
        "--risk-json",
        dest="risk_json",
        help=(
            "capture de `/api/v1/portfolio/risk` (forme nue ou enveloppe MCP) "
            "à la place de l'appel réseau, quand la clé n'est pas disponible"
        ),
    )
    args = parser.parse_args(argv)

    lines: list[str] = []
    raw: dict[str, Any] = {}

    if args.mesure in ("depth", "all"):
        block, data = measure_depth()
        lines += block
        raw["depth"] = data
    if args.mesure in ("episodes", "all"):
        block, data = measure_episodes()
        lines += block
        raw["episodes"] = data
    if args.mesure in ("fx", "all"):
        block, data = measure_fx()
        lines += block
        raw["fx"] = data
    if args.mesure in ("coverage", "all"):
        key = args.key or os.environ.get("FINTERMINAL_API_KEY") or ""
        if not key and not args.risk_json:
            parser.error(
                "`coverage` exige la clé : $FINTERMINAL_API_KEY ou --key, OU "
                "une capture de `/portfolio/risk` en `--risk-json`. La clé se "
                "lit avec `railway variables --service finterminal-back --kv`, "
                "en LECTURE SEULE, et ne doit jamais atterrir dans le dépôt."
            )
        block, data = measure_coverage(args.base.rstrip("/"), key, args.risk_json)
        lines += block
        raw["coverage"] = data

    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if args.json_out and raw:
        Path(args.json_out).write_text(
            json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    print(f"{len(lines)} lignes ecrites dans {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
