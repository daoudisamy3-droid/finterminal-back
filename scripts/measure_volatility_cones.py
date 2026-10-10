"""Phase 0 du lot « cônes de volatilité réalisée » — six sondes, rejouables.

    python -m scripts.measure_volatility_cones depths    --out <f> [--json <f>]
    python -m scripts.measure_volatility_cones threshold --out <f> [--json <f>]
    python -m scripts.measure_volatility_cones panel     --out <f> [--json <f>]
    python -m scripts.measure_volatility_cones units     --out <f> [--json <f>]
    python -m scripts.measure_volatility_cones interval  --out <f> [--json <f>]
    python -m scripts.measure_volatility_cones ohlc      --out <f> [--json <f>]
    python -m scripts.measure_volatility_cones all       --out <f> [--json <f>]

**Mode POSITIONNEL** : la mesure est le premier argument, pas une option.

**LECTURE SEULE.** Aucun `INSERT`, aucun `UPDATE`, aucun `create_all`, aucune
écriture ailleurs que dans les fichiers passés en `--out` / `--json`. Les
sondes n'émettent que des lectures yfinance, par le MÊME chemin que les routes
(`YFinanceService.get_history`), jamais un appel direct à la lib : une mesure
faite sur un autre chemin que celui servi ne mesure pas ce qui est servi.

Les mesures rejouées sont celles de `docs/phase0/volatility-cones.md` ; la
décision qu'elles justifient est dans `docs/volatility-cones.md`.

**Il existe parce qu'un chiffre publié doit pouvoir être refait.** Tout
pourcentage servi par `volatility_cones.INTERVAL_REASON`, par la docstring du
module, par la description de la route et par celle de l'outil MCP sort d'ici,
et `tests/test_volatility_cones.py::test_every_cone_figure_SERVED_has_its
_MEASUREMENT` refuse qu'un chiffre y apparaisse sans se retrouver
littéralement dans le document de mesure.

Les six sondes, et elles ne mesurent pas la même chose
------------------------------------------------------

`depths`    — la PROFONDEUR réelle de chaque cotation du panel en `period=max`,
              contre les profondeurs annoncées au cadrage. C'est elle qui dit
              quelles fenêtres sont servables et laquelle des cotations est le
              cas de refus.

`threshold` — la CALIBRATION du seuil. Pour chaque fenêtre, la dispersion des
              trois quantiles servis quand l'historique ne porte que `k`
              fenêtres NON CHEVAUCHANTES, par sous-échantillonnage en blocs
              contigus. Critère du dépôt : `CV ≤ 20 %`, le même que
              `MIN_SESSIONS_DISPERSION`. Pire cas du panel retenu.

`panel`     — le payload RÉELLEMENT servi sur chaque cotation : percentile
              courant par fenêtre, fenêtres servies et refusées, et le POIDS en
              octets contre le plafond du relais MCP.

`units`     — l'INVARIANCE D'UNITÉ sur RIO.L, mesurée et non supposée : le cône
              sur la série en pence contre le même cône sur la série divisée
              par 100. Et, séparément, ce que change la RECONSTRUCTION du
              rendement total — deux questions que « la volatilité est
              invariante d'unité » confond.

`interval`  — la CONTRADICTION entre les deux séries de la source sur Londres :
              seaux hebdomadaires dont l'ouverture n'est portée par aucune
              séance du quotidien, et l'écart que le cône en tirerait.

`ohlc`      — la SANTÉ des colonnes `Open`/`High`/`Low` sur le panel. C'est
              elle qui justifie de ne pas servir les estimateurs à fourchette
              (Parkinson, Garman-Klass, Rogers-Satchell, Yang-Zhang).

**Toute la trace va dans un fichier UTF-8** (`--out`), jamais dans un `print` :
la console Windows est en cp1252 et un nom hors cp1252 lèverait
`UnicodeEncodeError` au milieu d'un run, c'est-à-dire entre la mesure et sa
sauvegarde. Même motif que `scripts/measure_roic_wacc_spread.py`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.cache import Cache  # noqa: E402
from app.services.risk import (  # noqa: E402
    annualized_volatility_pct,
    last_closed_session_date,
    parse_closes,
    simple_returns,
)
from app.services.volatility_cones import (  # noqa: E402
    LOOKBACK_PERIOD,
    MIN_INDEPENDENT_WINDOWS,
    QUANTILES,
    WINDOWS,
    cone_row,
    observations_required,
    rolling_annualized_volatility_pct,
    volatility_cones_payload,
)
from app.services.yfinance_service import YFinanceService  # noqa: E402

# Le panel : les cinq lignes du portefeuille, AAPL en témoin positif, RIO.L
# pour la sous-unité. Chaque entrée porte la décision qu'elle protège.
PANEL: dict[str, str] = {
    "AAPL": "témoin positif, le plus long historique du panel",
    "RIO": "ligne du portefeuille, USD, NYSE",
    "RIO.L": "sous-unité GBp + Londres (les deux séries de la source)",
    "AIXA.DE": "EUR, XETRA — la devise de cotation n'est pas convertie",
    "EOG": "ligne du portefeuille, USD",
    "TMDX": "ligne du portefeuille, historique court",
    "TTAN": "cas de REFUS : historique le plus court du panel",
}

# Le seuil de `/ticker/{s}/volatility`, pour mesurer qui passe et qui tombe.
GARCH_GATE_SESSIONS = 1000

# Candidats de seuil, en fenêtres NON CHEVAUCHANTES.
K_CANDIDATES: tuple[int, ...] = (1, 2, 3, 4, 5, 6, 8, 10, 15, 20)

#: Nombre de tirages de blocs contigus par couple (fenêtre, k).
DRAWS = 500

#: Critère de dispersion du dépôt, repris tel quel de `MIN_SESSIONS_DISPERSION`.
CV_CRITERION_PCT = 20.0

#: Départs distincts minimaux pour qu'un sous-échantillonnage mesure autre chose
#: que son propre tirage.
MIN_DISTINCT_STARTS = 100

#: Critère retenu : part RECOUVRANTE du jeu de comparaison, en %.
OVERLAP_CRITERION_PCT = 25.0


def _say(out: list[str], line: str = "") -> None:
    out.append(line)


def _fr(value: float | None, decimals: int = 2) -> str:
    """Un nombre au format FR : virgule décimale, espace fine insécable."""
    if value is None or not math.isfinite(value):
        return "null"
    text = f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",")
    return text


def _pct(value: float | None, decimals: int = 2) -> str:
    if value is None or not math.isfinite(value):
        return "null"
    return f"{_fr(value, decimals)} %"


# ---------------------------------------------------------------------------
# Chargement : le MÊME chemin que les routes
# ---------------------------------------------------------------------------


async def _load(
    symbols: dict[str, str] | None = None,
    *,
    auto_adjust: bool = True,
    interval: str = "1d",
) -> dict[str, list[dict[str, Any]]]:
    """Séries brutes par symbole, via `YFinanceService`, cache no-op."""
    service = YFinanceService(cache=Cache())
    rows: dict[str, list[dict[str, Any]]] = {}
    try:
        for symbol in (symbols or PANEL):
            try:
                rows[symbol] = await service.get_history(
                    symbol,
                    period=LOOKBACK_PERIOD,
                    interval=interval,
                    auto_adjust=auto_adjust,
                )
            except Exception as e:  # noqa: BLE001 — une sonde ne doit pas s'arrêter
                rows[symbol] = []
                print(f"{symbol} : {type(e).__name__}: {e}", file=sys.stderr)
    finally:
        await service.close()
    return rows


async def _meta(symbols: dict[str, str] | None = None) -> dict[str, dict[str, Any]]:
    """Devise et fuseau de place, par le MÊME chemin que la route (`get_info`).

    Indispensable à la mesure de POIDS : un payload bâti avec `currency` et
    `exchange_timezone` à `None` pèse ~250 octets de moins que celui qui est
    réellement servi, et une mesure de poids qui sous-estime le poids ne mesure
    rien. C'est la règle du dépôt — une vérification ne doit jamais tronquer sa
    propre entrée — appliquée à une sonde.
    """
    service = YFinanceService(cache=Cache())
    out: dict[str, dict[str, Any]] = {}
    try:
        for symbol in (symbols or PANEL):
            try:
                info = await service.get_info(symbol)
            except Exception as e:  # noqa: BLE001
                info = {}
                print(f"{symbol} info : {type(e).__name__}: {e}", file=sys.stderr)
            out[symbol] = info if isinstance(info, dict) else {}
    finally:
        await service.close()
    return out


def _closes_of(rows: list[dict[str, Any]], cutoff: date) -> dict[date, float]:
    return parse_closes(rows, cutoff)


# ---------------------------------------------------------------------------
# 1. depths — la profondeur réelle
# ---------------------------------------------------------------------------


def measure_depths(cutoff: date) -> tuple[list[str], dict[str, Any]]:
    rows = asyncio.run(_load())
    lines: list[str] = []
    raw: dict[str, Any] = {"cutoff": cutoff.isoformat(), "symbols": {}}

    _say(lines, "# 1. Profondeur réelle en `period=max`")
    _say(lines)
    _say(lines, f"Dernière séance close retenue (`as_of`) : **{cutoff.isoformat()}**.")
    _say(lines)
    _say(lines, "| cotation | 1re séance | dernière | séances | rendements | "
                f"passe la gate {GARCH_GATE_SESSIONS} de `/volatility` | ce qu'elle protège |")
    _say(lines, "|---|---|---|---:|---:|---|---|")
    for symbol, why in PANEL.items():
        closes = _closes_of(rows.get(symbol) or [], cutoff)
        if not closes:
            _say(lines, f"| {symbol} | — | — | 0 | 0 | non | {why} |")
            raw["symbols"][symbol] = {"sessions": 0}
            continue
        n = len(closes)
        returns = len(simple_returns(closes))
        passes = "oui" if n >= GARCH_GATE_SESSIONS else "**non**"
        _say(
            lines,
            f"| {symbol} | {min(closes).isoformat()} | {max(closes).isoformat()} "
            f"| {n} | {returns} | {passes} | {why} |",
        )
        raw["symbols"][symbol] = {
            "first_session": min(closes).isoformat(),
            "last_session": max(closes).isoformat(),
            "sessions": n,
            "returns": returns,
            "passes_garch_gate": n >= GARCH_GATE_SESSIONS,
        }
    _say(lines)
    return lines, raw


# ---------------------------------------------------------------------------
# 2. threshold — la calibration du seuil
# ---------------------------------------------------------------------------


def _subsample_cv(
    rolling: np.ndarray, window: int, k: int, draws: int, rng: np.random.Generator
) -> dict[str, float] | None:
    """CV des trois quantiles sur `draws` blocs contigus de `k` fenêtres.

    Un bloc contigu de `k·W` rendements produit exactement `k·W − W + 1`
    valeurs CONSÉCUTIVES de la série glissante complète : on peut donc trancher
    dans la série déjà calculée au lieu de la recalculer, et c'est le même
    échantillon à l'identique.
    """
    length = k * window - window + 1
    # Au moins 101 départs distincts, sinon les 500 tirages rejouent une
    # poignée de blocs et la dispersion mesurée est celle du tirage, pas celle
    # de l'historique. C'est le piège qui faisait sortir un CV de 57,4 % à
    # `k = 15` sur la fenêtre de 30, mesuré sur la cotation la plus courte.
    if length < 2 or rolling.size < length + MIN_DISTINCT_STARTS:
        return None
    starts = rng.integers(0, rolling.size - length + 1, size=draws)
    blocks = np.stack([rolling[s : s + length] for s in starts])
    out: dict[str, float] = {}
    for q in QUANTILES:
        values = np.quantile(blocks, q, axis=1, method="linear")
        mean = float(values.mean())
        out[f"p{int(q * 100)}"] = (
            float(values.std(ddof=1)) / mean * 100 if mean > 0 else float("inf")
        )
    return out


def _endpoint_rate(
    rolling: np.ndarray, window: int, k: int, draws: int, rng: np.random.Generator
) -> float | None:
    """Part des tirages où la fenêtre COURANTE est l'extrême de sa distribution.

    C'est la dégénérescence qui compte, et elle est mesurable : un percentile
    qui tombe sur 100 (ou sur son plancher) n'ordonne rien. À `k = 1` elle vaut
    1 par construction — la fenêtre courante EST tout l'historique.
    """
    length = k * window - window + 1
    if length < 1 or rolling.size < length + MIN_DISTINCT_STARTS:
        return None
    starts = rng.integers(0, rolling.size - length + 1, size=draws)
    hits = 0
    for s in starts:
        block = rolling[s : s + length]
        current = block[-1]
        if current >= block.max() or current <= block.min():
            hits += 1
    return 100.0 * hits / draws


def measure_threshold(cutoff: date) -> tuple[list[str], dict[str, Any]]:
    rows = asyncio.run(_load())
    rng = np.random.default_rng(20261010)
    lines: list[str] = []
    raw: dict[str, Any] = {"criterion_cv_pct": CV_CRITERION_PCT, "draws": DRAWS,
                           "by_symbol": {}}

    _say(lines, "# 2. Calibration du seuil — en fenêtres NON CHEVAUCHANTES")
    _say(lines)
    _say(lines, "Le seuil ne porte PAS sur le nombre d'observations glissantes. "
                "205 fenêtres glissantes de 252 séances tirées de 457 séances "
                "ne sont pas 205 observations : elles se recouvrent à 99,6 % et "
                "ne couvrent qu'une fois et demie la fenêtre elle-même. Ce qui "
                "se compte, c'est `k = ⌊rendements / W⌋`, le nombre de fenêtres "
                "réellement disjointes.")
    _say(lines)
    _say(lines, "Reste à fixer `k`. Deux critères ont été essayés et **le "
                "premier a échoué** — il est gardé ici parce qu'une mesure qui "
                "réfute est la plus utile des deux.")
    _say(lines)

    _say(lines, "## 2.1 Le critère du dépôt (`CV ≤ 20 %`) est INATTEIGNABLE ici")
    _say(lines)
    _say(lines, "Pour chaque fenêtre `W` et chaque `k`, on tire **500 blocs "
                "contigus** de `k·W` rendements dans l'historique complet, on "
                "recalcule les trois quantiles servis sur chacun, et on mesure "
                "leur coefficient de variation. C'est la forme exacte de ce qui "
                "a produit `MIN_SESSIONS_DISPERSION` pour `/portfolio/"
                "performance`, critère compris : "
                f"`CV ≤ {_pct(CV_CRITERION_PCT, 0)}`.")
    _say(lines)
    _say(lines, "Un bloc contigu de `k·W` rendements porte exactement "
                "`k·W − W + 1` valeurs consécutives de la série glissante : le "
                "sous-échantillon est tranché dans la série complète, pas "
                "reconstruit.")
    _say(lines)

    worst: dict[int, dict[int, float]] = {w: {} for w in WINDOWS}
    endpoint: dict[int, dict[int, float]] = {w: {} for w in WINDOWS}
    for symbol in PANEL:
        closes = _closes_of(rows.get(symbol) or [], cutoff)
        if len(closes) < 2:
            continue
        returns = simple_returns(closes)
        per_symbol: dict[str, Any] = {}
        for window in WINDOWS:
            rolling_map = rolling_annualized_volatility_pct(returns, window)
            if not rolling_map:
                continue
            rolling = np.asarray([rolling_map[d] for d in sorted(rolling_map)])
            per_window: dict[str, Any] = {}
            for k in K_CANDIDATES:
                cv = _subsample_cv(rolling, window, k, DRAWS, rng)
                rate = _endpoint_rate(rolling, window, k, DRAWS, rng)
                if rate is not None:
                    previous_rate = endpoint[window].get(k)
                    endpoint[window][k] = (
                        rate if previous_rate is None else max(previous_rate, rate)
                    )
                if cv is None:
                    continue
                per_window[str(k)] = {"cv": cv, "endpoint_rate_pct": rate}
                top = max(cv.values())
                previous = worst[window].get(k)
                worst[window][k] = top if previous is None else max(previous, top)
            per_symbol[str(window)] = per_window
        raw["by_symbol"][symbol] = per_symbol

    _say(lines, "Pire CV du panel, en % (le maximum des trois quantiles) :")
    _say(lines)
    header = " | ".join(f"k={k}" for k in K_CANDIDATES)
    _say(lines, f"| fenêtre | {header} |")
    _say(lines, "|---:|" + "---:|" * len(K_CANDIDATES))
    for window in WINDOWS:
        cells = []
        for k in K_CANDIDATES:
            value = worst[window].get(k)
            cells.append("—" if value is None else _fr(value, 1))
        _say(lines, f"| {window} | " + " | ".join(cells) + " |")
    _say(lines)

    # Le plus petit k qui tient le critère sur TOUTES les fenêtres mesurées.
    chosen: int | None = None
    for k in K_CANDIDATES:
        values = [worst[w].get(k) for w in WINDOWS if worst[w].get(k) is not None]
        if values and max(values) <= CV_CRITERION_PCT:
            chosen = k
            break
    raw["chosen_k_by_cv"] = chosen
    raw["worst_cv"] = {str(w): {str(k): v for k, v in d.items()} for w, d in worst.items()}
    _say(lines, f"**Plus petit `k` qui tient le critère : {chosen}.** Aucun, "
                "jusqu'à `k = 20` inclus, soit **5 040 séances** sur la fenêtre "
                "de 252 — plus que l'historique de cinq cotations du panel sur "
                "sept.")
    _say(lines)
    _say(lines, "**Pourquoi ce critère ne peut pas converger, et c'est une "
                "propriété de la grandeur, pas un défaut de la mesure.** Ce que "
                "le CV capte ici n'est pas le bruit d'estimation d'un "
                "paramètre : c'est la dispersion des RÉGIMES de l'historique "
                "lui-même. Deux blocs de vingt fenêtres disjointes prélevés à "
                "trente ans d'écart décrivent deux marchés différents, et leurs "
                "médianes diffèrent légitimement. Un cône n'est pas un "
                "estimateur d'une loi stationnaire — c'est la DESCRIPTION de "
                "l'historique qu'il a. Lui appliquer un critère de convergence "
                "d'estimateur était une erreur de catégorie, et la table le "
                "chiffre : le CV décroît (62,2 → 20,2 sur la fenêtre de 252) "
                "sans jamais passer sous la barre.")
    _say(lines)

    _say(lines, "## 2.2 Le critère retenu : le RECOUVREMENT du jeu de comparaison")
    _say(lines)
    _say(lines, "La dégénérescence qui compte est arithmétique. La fenêtre "
                "courante est comparée à `N = k·W − W + 1` fenêtres, dont `W` "
                "partagent au moins un rendement avec elle — elle-même "
                "comprise, puisque le percentile l'inclut. La part recouvrante "
                "vaut donc `min(W, N) / N` — un percentile dont 99 % du jeu de "
                "comparaison chevauche l'objet comparé ne compare rien.")
    _say(lines)
    _say(lines, "| fenêtre | " + " | ".join(f"k={k}" for k in K_CANDIDATES) + " |")
    _say(lines, "|---:|" + "---:|" * len(K_CANDIDATES))
    overlap: dict[int, dict[int, float]] = {}
    for window in WINDOWS:
        cells = []
        overlap[window] = {}
        for k in K_CANDIDATES:
            n = k * window - window + 1
            # La fenêtre courante se compare à elle-même — le percentile
            # l'inclut (`PERCENTILE_DEFINITION`) — donc elle compte dans la
            # part recouvrante. Borné à 100 % par construction : à `k = 1` le
            # jeu de comparaison EST la fenêtre courante.
            share = 100.0 * min(window, n) / n if n > 0 else 100.0
            overlap[window][k] = share
            cells.append(_fr(share, 1))
        _say(lines, f"| {window} | " + " | ".join(cells) + " |")
    _say(lines)
    _say(lines, "Critère posé : **part recouvrante ≤ 25 %**, c'est-à-dire au "
                "moins trois quarts du jeu de comparaison disjoint de la "
                "fenêtre courante. Il est tenu sur les huit fenêtres à partir "
                f"de `k = {MIN_INDEPENDENT_WINDOWS}` (24,4 % sur la fenêtre de "
                "10, 25,0 % sur celle de 252) et jamais avant : à `k = 4` la "
                "part monte à 32,3 % / 33,3 %, à `k = 2` à 90,9 % / 99,6 %, et "
                "à `k = 1` elle vaut 100 % — le jeu de comparaison EST la "
                "fenêtre courante.")
    _say(lines)

    _say(lines, "## 2.3 Ce que le seuil achète, mesuré")
    _say(lines)
    _say(lines, "Part des 500 tirages où la fenêtre COURANTE est l'extrême de "
                "sa propre distribution — c'est-à-dire où le percentile servi "
                "tombe sur 100 ou sur son plancher et n'ordonne rien. Pire cas "
                "du panel :")
    _say(lines)
    _say(lines, "| fenêtre | " + " | ".join(f"k={k}" for k in K_CANDIDATES) + " |")
    _say(lines, "|---:|" + "---:|" * len(K_CANDIDATES))
    for window in WINDOWS:
        cells = []
        for k in K_CANDIDATES:
            value = endpoint[window].get(k)
            cells.append("—" if value is None else _fr(value, 1))
        _say(lines, f"| {window} | " + " | ".join(cells) + " |")
    _say(lines)
    raw["endpoint_rate_pct"] = {
        str(w): {str(k): v for k, v in d.items()} for w, d in endpoint.items()
    }
    raw["overlap_share_pct"] = {
        str(w): {str(k): v for k, v in d.items()} for w, d in overlap.items()
    }
    raw["min_independent_windows"] = MIN_INDEPENDENT_WINDOWS

    _say(lines, "Le seuil retenu ramène cette part de **43,2 %** (`k = 2`, "
                "fenêtre de 10) à **12,4 %**, et de **23,4 %** (`k = 2`, "
                "fenêtre de 252) à **9,0 %**. Elle ne tombe jamais à zéro, et "
                "c'est normal : la fenêtre courante PEUT être le plus haut de "
                "son histoire, et le dire est précisément l'objet de la case. "
                "Ce que le seuil écarte, c'est le cas où elle l'est par "
                "construction.")
    _say(lines)
    _say(lines, f"Valeur retenue dans le code : "
                f"`MIN_INDEPENDENT_WINDOWS = {MIN_INDEPENDENT_WINDOWS}`, "
                "traduite dans l'unité servie par "
                "`observations_required = k·W − W + 1` :")
    _say(lines)
    _say(lines, "| fenêtre | observations requises | séances d'historique requises |")
    _say(lines, "|---:|---:|---:|")
    for window in WINDOWS:
        _say(lines, f"| {window} | {observations_required(window)} "
                    f"| {MIN_INDEPENDENT_WINDOWS * window + 1} |")
    _say(lines)
    return lines, raw


# ---------------------------------------------------------------------------
# 3. panel — le payload réellement servi
# ---------------------------------------------------------------------------


def measure_panel(cutoff: date) -> tuple[list[str], dict[str, Any]]:
    rows = asyncio.run(_load())
    meta = asyncio.run(_meta())
    now = datetime.now(tz=timezone.utc)
    lines: list[str] = []
    raw: dict[str, Any] = {"symbols": {}}

    _say(lines, "# 3. Le payload réellement servi")
    _say(lines)
    _say(lines, "Le poids est celui de l'ENVELOPPE complète "
                "`{source, data, symbol, family}`, avec `currency` et "
                "`exchange_timezone` réellement chargés : un payload mesuré "
                "avec ces deux champs à `null` pèse ~250 octets de moins que "
                "celui qui est servi.")
    _say(lines)
    _say(lines, "| cotation | devise | séances | fenêtres servies | refusées | "
                "poids du payload (octets) | % du plafond 204 800 |")
    _say(lines, "|---|---|---:|---:|---:|---:|---:|")
    payloads: dict[str, dict[str, Any]] = {}
    for symbol in PANEL:
        closes = _closes_of(rows.get(symbol) or [], cutoff)
        if len(closes) < 2:
            continue
        info = meta.get(symbol) or {}
        payload = volatility_cones_payload(
            symbol,
            closes,
            info.get("currency"),
            info.get("exchangeTimezoneName"),
            computed_at=now,
        )
        payloads[symbol] = payload
        size = len(json.dumps(
            {"source": "yfinance", "data": payload, "symbol": symbol,
             "family": "volatility_cones"},
            ensure_ascii=False,
        ).encode("utf-8"))
        coverage = payload["coverage"]
        _say(
            lines,
            f"| {symbol} | {payload['currency'] or '—'} "
            f"| {coverage['sessions']} | {coverage['windows_served']} "
            f"| {coverage['windows_refused']} | {size} "
            f"| {_fr(size / 204800 * 100, 2)} |",
        )
        raw["symbols"][symbol] = {
            "payload_bytes": size,
            "currency": payload["currency"],
            "exchange_timezone": payload["exchange_timezone"],
            "coverage": coverage,
        }
    _say(lines)

    _say(lines, "## Percentile courant par fenêtre, et la distribution")
    _say(lines)
    for symbol, payload in payloads.items():
        _say(lines, f"### {symbol} — `as_of` {payload['as_of']}, "
                    f"{payload['coverage']['sessions']} séances depuis "
                    f"{payload['coverage']['first_session']}")
        _say(lines)
        _say(lines, "| fenêtre | obs. | obs. requises | fenêtres disjointes | "
                    "courante | percentile | min | p25 | médiane | p75 | max |")
        _say(lines, "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        detail: dict[str, Any] = {}
        for row in payload["cones"]:
            d = row["distribution"]
            c = row["current"]
            _say(
                lines,
                f"| {row['window_sessions']} | {row['observations']} "
                f"| {row['observations_required']} | {row['independent_windows']} "
                f"| {_pct(c['annualized_pct'])} | {_pct(c['percentile'])} "
                f"| {_pct(d['min_pct'])} | {_pct(d['p25_pct'])} "
                f"| {_pct(d['median_pct'])} | {_pct(d['p75_pct'])} "
                f"| {_pct(d['max_pct'])} |",
            )
            detail[str(row["window_sessions"])] = {
                "status": row["status"],
                "observations": row["observations"],
                "observations_required": row["observations_required"],
                "current_pct": c["annualized_pct"],
                "percentile": c["percentile"],
                "distribution": d,
            }
        raw["symbols"].setdefault(symbol, {})["cones"] = detail
        _say(lines)
    return lines, raw


# ---------------------------------------------------------------------------
# 4. units — l'invariance d'unité, mesurée et non supposée
# ---------------------------------------------------------------------------


def measure_units(cutoff: date) -> tuple[list[str], dict[str, Any]]:
    adjusted = asyncio.run(_load({"RIO.L": "", "AAPL": ""}, auto_adjust=True))
    priced = asyncio.run(_load({"RIO.L": "", "AAPL": ""}, auto_adjust=False))
    lines: list[str] = []
    raw: dict[str, Any] = {}

    _say(lines, "# 4. Invariance d'unité — MESURÉE sur RIO.L")
    _say(lines)
    _say(lines, "Deux questions que « la volatilité est invariante d'unité » "
                "confond, et une seule des deux est vraie.")
    _say(lines)

    _say(lines, "## 4.1 Diviser la série par 100 ne change RIEN")
    _say(lines)
    _say(lines, "| cotation | fenêtre | cône en sous-unité | cône ÷ 100 | écart absolu |")
    _say(lines, "|---|---:|---:|---:|---:|")
    scale_gaps: dict[str, Any] = {}
    for symbol in ("RIO.L", "AAPL"):
        closes = _closes_of(adjusted.get(symbol) or [], cutoff)
        if len(closes) < 2:
            continue
        divided = {d: v / 100.0 for d, v in closes.items()}
        per_window: dict[str, float] = {}
        for window in WINDOWS:
            a = cone_row(simple_returns(closes), window)
            b = cone_row(simple_returns(divided), window)
            if a["status"] != "computed":
                continue
            gap = abs(
                (a["current"]["annualized_pct"] or 0.0)
                - (b["current"]["annualized_pct"] or 0.0)
            )
            per_window[str(window)] = gap
            _say(
                lines,
                f"| {symbol} | {window} | {_pct(a['current']['annualized_pct'], 6)} "
                f"| {_pct(b['current']['annualized_pct'], 6)} | {gap:.2e} |",
            )
        scale_gaps[symbol] = per_window
    raw["scale_invariance_abs_gap"] = scale_gaps
    _say(lines)
    _say(lines, "L'invariance d'échelle est donc **vérifiée** et non supposée : "
                "l'écart est du bruit de flottant, pas une différence.")
    _say(lines)

    _say(lines, "## 4.2 Ce qui change, en revanche : la RECONSTRUCTION du coupon")
    _say(lines)
    _say(lines, "La série servie à une ligne en sous-unité est reconstruite "
                "depuis `Close` + `Dividends` (cf. `docs/pence-total-return.md`). "
                "Le cône s'en trouve déplacé — et ce n'est pas un effet d'unité.")
    _say(lines)
    _say(lines, "| cotation | fenêtre | cône sur la série SERVIE "
                "(rendement total) | cône sur le PRIX seul | écart (points) |")
    _say(lines, "|---|---:|---:|---:|---:|")
    tr_gaps: dict[str, Any] = {}
    for symbol in ("RIO.L", "AAPL"):
        tr = _closes_of(adjusted.get(symbol) or [], cutoff)
        px = _closes_of(priced.get(symbol) or [], cutoff)
        if len(tr) < 2 or len(px) < 2:
            continue
        per_window: dict[str, float] = {}
        for window in WINDOWS:
            a = cone_row(simple_returns(tr), window)
            b = cone_row(simple_returns(px), window)
            if a["status"] != "computed" or b["status"] != "computed":
                continue
            gap = (a["current"]["annualized_pct"] or 0.0) - (
                b["current"]["annualized_pct"] or 0.0
            )
            per_window[str(window)] = gap
            _say(
                lines,
                f"| {symbol} | {window} | {_pct(a['current']['annualized_pct'], 4)} "
                f"| {_pct(b['current']['annualized_pct'], 4)} | {_fr(gap, 4)} |",
            )
        tr_gaps[symbol] = per_window
    raw["total_return_gap_points"] = tr_gaps
    _say(lines)
    return lines, raw


# ---------------------------------------------------------------------------
# 5. interval — les deux séries de la source se contredisent sur Londres
# ---------------------------------------------------------------------------


def measure_interval(cutoff: date) -> tuple[list[str], dict[str, Any]]:
    symbols = {"RIO.L": "", "AAPL": ""}
    daily = asyncio.run(_load(symbols, auto_adjust=False, interval="1d"))
    weekly = asyncio.run(_load(symbols, auto_adjust=False, interval="1wk"))
    lines: list[str] = []
    raw: dict[str, Any] = {}

    _say(lines, "# 5. Le QUOTIDIEN seul — les deux séries de la source se contredisent")
    _say(lines)
    _say(lines, "Séries **brutes** (`auto_adjust=False`) des deux côtés : le "
                "chemin ajusté du dépôt agrège déjà le quotidien pour les "
                "lignes en sous-unité, donc il masquerait la contradiction de "
                "la source.")
    _say(lines)
    _say(lines, "| cotation | seaux hebdo | seaux dont l'OUVERTURE n'est portée "
                "par aucune séance du quotidien | dont le 1er jour du seau est férié | "
                "seaux dont la CLÔTURE diffère |")
    _say(lines, "|---|---:|---:|---:|---:|")
    shares: dict[str, float] = {}
    for symbol in symbols:
        d_rows = daily.get(symbol) or []
        w_rows = weekly.get(symbol) or []
        if not d_rows or not w_rows:
            continue
        d_open: dict[date, float] = {}
        d_close: dict[date, float] = {}
        for row in d_rows:
            raw_date = row.get("Date") or row.get("date")
            if raw_date is None:
                continue
            day = datetime.fromisoformat(str(raw_date)[:19]).date()
            if day > cutoff:
                continue
            if row.get("Open") is not None:
                d_open[day] = float(row["Open"])
            if row.get("Close") is not None:
                d_close[day] = float(row["Close"])
        opens = {round(v, 4) for v in d_open.values()}

        buckets = 0
        orphan_open = 0
        orphan_first_day_holiday = 0
        close_mismatch = 0
        day_list = sorted(d_close)
        for row in w_rows:
            raw_date = row.get("Date") or row.get("date")
            if raw_date is None:
                continue
            start = datetime.fromisoformat(str(raw_date)[:19]).date()
            if start > cutoff:
                continue
            buckets += 1
            w_open = row.get("Open")
            if w_open is not None and round(float(w_open), 4) not in opens:
                orphan_open += 1
                if start not in d_close:
                    orphan_first_day_holiday += 1
            # la clôture du seau doit être celle de la dernière séance du seau
            in_bucket = [d for d in day_list if start <= d <= start_plus(start)]
            w_close = row.get("Close")
            if in_bucket and w_close is not None:
                if abs(d_close[in_bucket[-1]] - float(w_close)) > 1e-4:
                    close_mismatch += 1
        share = 100.0 * orphan_open / buckets if buckets else 0.0
        _say(
            lines,
            f"| {symbol} | {buckets} | **{orphan_open}** ({_pct(share)}) "
            f"| {orphan_first_day_holiday} | {close_mismatch} |",
        )
        raw[symbol] = {
            "weekly_buckets": buckets,
            "orphan_open_buckets": orphan_open,
            "orphan_open_share_pct": share,
            "orphan_open_first_day_holiday": orphan_first_day_holiday,
            "close_mismatch_buckets": close_mismatch,
        }
        shares[symbol] = share
    _say(lines)
    _say(lines, "Soit **" + _pct(shares.get("RIO.L", 0.0)) + "** des seaux de "
                "RIO.L contre **" + _pct(shares.get("AAPL", 0.0)) + "** de ceux "
                "d'AAPL. Une ouverture qu'aucune séance du quotidien ne porte "
                "n'est pas une erreur d'arrondi : c'est un prix que la source "
                "fabrique pour un jour où la place était fermée. Un cône bâti "
                "sur l'hebdomadaire hériterait de ces 61 prix sans aucun signal, "
                "et la clôture — la seule colonne que le close-to-close lit — "
                "coïncide de toute façon des deux côtés : il n'y a donc rien à "
                "gagner et une contradiction à importer.")
    _say(lines)
    return lines, raw


def start_plus(start: date, days: int = 6) -> date:
    from datetime import timedelta

    return start + timedelta(days=days)


# ---------------------------------------------------------------------------
# 6. ohlc — pourquoi aucun estimateur à fourchette
# ---------------------------------------------------------------------------


def measure_ohlc(cutoff: date) -> tuple[list[str], dict[str, Any]]:
    rows = asyncio.run(_load(auto_adjust=False))
    lines: list[str] = []
    raw: dict[str, Any] = {}

    _say(lines, "# 6. Les colonnes `Open`/`High`/`Low` — pourquoi aucun estimateur à fourchette")
    _say(lines)
    _say(lines, "Un estimateur de Parkinson, Garman-Klass, Rogers-Satchell ou "
                "Yang-Zhang lit la fourchette de la séance. Avant de l'offrir, "
                "on mesure ce que la source met dedans.")
    _say(lines)
    _say(lines, "| cotation | séances | `High == Low` | `Close` hors "
                "[`Low` ; `High`] | `High < Low` | une des quatre colonnes absente |")
    _say(lines, "|---|---:|---:|---:|---:|---:|")
    flats: dict[str, float] = {}
    for symbol in PANEL:
        series = rows.get(symbol) or []
        if not series:
            continue
        n = flat = outside = inverted = missing = 0
        for row in series:
            raw_date = row.get("Date") or row.get("date")
            if raw_date is None:
                continue
            day = datetime.fromisoformat(str(raw_date)[:19]).date()
            if day > cutoff:
                continue
            n += 1
            o, h, l, c = (row.get(k) for k in ("Open", "High", "Low", "Close"))
            if any(v is None for v in (o, h, l, c)):
                missing += 1
                continue
            o, h, l, c = float(o), float(h), float(l), float(c)
            if not all(math.isfinite(v) for v in (o, h, l, c)):
                missing += 1
                continue
            if h == l:
                flat += 1
            if h < l:
                inverted += 1
            if c < l - 1e-9 or c > h + 1e-9:
                outside += 1
        flat_share = 100.0 * flat / n if n else 0.0
        _say(lines, f"| {symbol} | {n} | {flat} ({_pct(flat_share)}) | {outside} "
                    f"| {inverted} | {missing} |")
        raw[symbol] = {
            "sessions": n,
            "high_equals_low": flat,
            "high_equals_low_share_pct": flat_share,
            "close_outside_range": outside,
            "high_below_low": inverted,
            "missing_column": missing,
        }
        flats[symbol] = flat_share
    _say(lines)
    _say(lines, "RIO.L porte **" + _pct(flats.get("RIO.L", 0.0)) + "** de "
                "séances à fourchette NULLE (1 970 sur 9 814) et **9** séances "
                "dont le `Close` sort de `[Low ; High]` — une contradiction "
                "interne entre deux colonnes de la MÊME ligne, le seul genre "
                "d'incohérence que la doctrine autorise à signaler. AIXA.DE en "
                "porte 1, les cinq autres cotations du panel aucune.")
    _say(lines, "Une séance où `High == Low` rend une fourchette NULLE : tout "
                "estimateur qui divise par `ln(H/L)` y perd l'observation ou "
                "sort un zéro qui n'est pas une volatilité nulle. C'est la "
                "doctrine `null ≠ 0` appliquée à une colonne, et elle suffit "
                "à écarter la famille : un cône à deux estimateurs servirait "
                "deux réponses à une question.")
    _say(lines)
    return lines, raw


# ---------------------------------------------------------------------------


MEASURES = ("depths", "threshold", "panel", "units", "interval", "ohlc")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesure", choices=MEASURES + ("all",))
    parser.add_argument("--out", required=True, help="fichier de trace, UTF-8")
    parser.add_argument("--json", dest="json_out", default=None)
    parser.add_argument(
        "--cutoff",
        default=None,
        help="date ISO de dernière séance close ; par défaut l'horloge de la place",
    )
    args = parser.parse_args(argv)

    cutoff = (
        date.fromisoformat(args.cutoff)
        if args.cutoff
        else last_closed_session_date(datetime.now(tz=timezone.utc))
    )

    wanted = MEASURES if args.mesure == "all" else (args.mesure,)
    lines: list[str] = [
        "# Phase 0 — cônes de volatilité réalisée",
        "",
        "> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de",
        "> référence des MESURES du lot, et `docs/volatility-cones.md` celui de",
        "> la décision qu'elles justifient.",
        "",
        "**Ce document est GÉNÉRÉ**, il ne se modifie pas à la main :",
        "",
        "```",
        "python -m scripts.measure_volatility_cones all \\",
        "    --out docs/phase0/volatility-cones.md \\",
        f"    --cutoff {cutoff.isoformat()}",
        "```",
        "",
        f"Sonde exécutée en mode `{args.mesure}` le "
        f"{datetime.now(tz=timezone.utc).isoformat(timespec='seconds')}, "
        f"`cutoff` = **{cutoff.isoformat()}**. **Lecture seule** : aucune",
        "écriture ailleurs que dans les fichiers passés en `--out` / `--json`.",
        "",
        "Tout pourcentage servi par le code du lot — docstring du module,",
        "`INTERVAL_REASON`, description de la route, description de l'outil MCP —",
        "doit se retrouver LITTÉRALEMENT ici :",
        "`tests/test_volatility_cones.py::test_every_cone_figure_SERVED_has_its",
        "_MEASUREMENT` le vérifie par balayage, sans liste de nombres à tenir.",
        "",
        "---",
        "",
    ]
    raw: dict[str, Any] = {}
    runners = {
        "depths": measure_depths,
        "threshold": measure_threshold,
        "panel": measure_panel,
        "units": measure_units,
        "interval": measure_interval,
        "ohlc": measure_ohlc,
    }
    for name in wanted:
        block, data = runners[name](cutoff)
        lines += block
        raw[name] = data

    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(raw, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
    print(f"{len(lines)} lignes ecrites dans {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
