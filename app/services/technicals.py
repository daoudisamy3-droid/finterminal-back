"""Indicateurs techniques servis par l'API (R32-1, décision A de R32-0).

Module PUR : des lignes `1day` yfinance en entrée, neuf séries en sortie. Le
front les calculait sur la FENÊTRE AFFICHÉE ; mesuré en Phase 0
(`docs/phase0/indicateurs-techniques.md`), la même séance y portait un autre
RSI selon la fenêtre (CRWD 47,46 sur 1M contre 40,46 sur 3 ans) et sur 1M la
SMA 50, la SMA 200 et le MACD manquaient — six titres sur six. Ici tout est
calculé sur la série ENTIÈRE que la route lit déjà, aux définitions de
StockCharts ChartSchool (`docs/sources/stockcharts-chartschool-indicateurs-
2026-11-17.md`), et 3 ans suffisent : 0 écart sur 54 valeurs entre deux et
trois ans (Phase 0 §5, C2).

Définitions (Phase 0 §2), et ce qui les distingue des formules du front :

- SMA n : moyenne des n dernières clôtures ;
- EMA n : multiplicateur 2/(n+1), **amorcée par la moyenne simple des n
  premières valeurs** (le front l'amorçait sur la première valeur) ;
- MACD : EMA 12 − EMA 26 ; signal = EMA 9 de la ligne (amorcée sur ses 9
  premières valeurs, donc 34 séances) ; histogramme = ligne − signal ;
- Bollinger : SMA 20 ± 2 écarts-types, **population** (÷ n), comme le front ;
- RSI 14 : lissage de Wilder, **100 quand la perte moyenne est nulle** (le front
  rendait 99,0099) ;
- ATR 14 : vrai range max(H−L, |H−C₋₁|, |L−C₋₁|), lissage de Wilder.

Un indicateur qui manque d'historique vaut `null` avec `insufficient_history`
et le nombre de séances qu'il exige : jamais une valeur calculée sur moins.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

SHAPE_VERSION = 1
DECIMALS = 4

# Séances exigées pour qu'une valeur existe — Phase 0 §6 (200 pour la SMA 200,
# 34 pour le signal du MACD) ; les autres suivent de la définition.
MIN_SESSIONS = {
    "sma_50": 50,
    "sma_200": 200,
    "bb_upper": 20,
    "bb_lower": 20,
    "rsi_14": 15,
    "macd": 26,
    "macd_signal": 34,
    "macd_hist": 34,
    "atr_14": 15,
}
INDICATORS = tuple(MIN_SESSIONS)

REASON_INSUFFICIENT = "insufficient_history"
REASON_HIGH_LOW_MISSING = "high_low_missing"
REASON_NO_SESSION = "no_complete_session"

NOTICE = (
    "Calculé par le back sur la série `1day` entière, jamais sur une fenêtre "
    "d'affichage. La série est un RENDEMENT TOTAL (`close_basis`) : une moyenne "
    "mobile y est abaissée par les dividendes alors que la clôture de prix ne "
    "l'est pas (SMA 200 de 1,2 à 1,8 % plus basse que sur le prix chez RIO, "
    "NVO et EOG, Phase 0 C4)."
)


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _pick(row: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in row:
            return row[key]
    return None


def clean_rows(
    bars: Sequence[Mapping[str, Any]], partial_last: Mapping[str, Any] | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Garde les séances complètes à clôture lue ; compte ce qui est retiré.

    Une ligne à clôture `null` (AIXA.DE le 2026-11-16 : OHLC `null` et un
    volume) est RETIRÉE et comptée. La bougie nommée en cours par
    `partial_candles.last` l'est aussi : une valeur calculée sur une barre qui
    bouge ne se présente pas comme close.
    """
    rows: list[dict[str, Any]] = []
    dropped_null = 0
    for bar in bars:
        close = _num(_pick(bar, "Close", "close"))
        date = _pick(bar, "Date", "date")
        if close is None or date is None:
            dropped_null += 1
            continue
        rows.append(
            {
                "date": str(date)[:10],
                "h": _num(_pick(bar, "High", "high")),
                "l": _num(_pick(bar, "Low", "low")),
                "c": close,
            }
        )
    excluded_partial = None
    if partial_last and rows:
        if rows[-1]["date"] == str(partial_last.get("date", ""))[:10]:
            excluded_partial = rows.pop()["date"]
    return rows, {
        "dropped_null_close": dropped_null,
        "excluded_partial": excluded_partial,
    }


def sma_series(values: Sequence[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    running = 0.0
    for i, v in enumerate(values):
        running += v
        if i >= n:
            running -= values[i - n]
        if i >= n - 1:
            out[i] = running / n
    return out


def bollinger_series(
    values: Sequence[float], n: int = 20, k: float = 2.0
) -> tuple[list[float | None], list[float | None]]:
    upper: list[float | None] = [None] * len(values)
    lower: list[float | None] = [None] * len(values)
    for i in range(n - 1, len(values)):
        window = values[i - n + 1 : i + 1]
        mean = sum(window) / n
        std = math.sqrt(sum((x - mean) ** 2 for x in window) / n)
        upper[i] = mean + k * std
        lower[i] = mean - k * std
    return upper, lower


def ema_series(values: Sequence[float | None], n: int) -> list[float | None]:
    """EMA amorcée par la moyenne simple des n premières valeurs non nulles.

    `values` peut commencer par des `None` (la ligne MACD n'existe qu'à partir
    de la 26ᵉ séance) : l'amorce part de la première valeur lue.
    """
    out: list[float | None] = [None] * len(values)
    first = next((i for i, v in enumerate(values) if v is not None), None)
    if first is None or len(values) - first < n:
        return out
    k = 2 / (n + 1)
    seed = first + n - 1
    out[seed] = sum(values[first : seed + 1]) / n  # type: ignore[arg-type]
    for i in range(seed + 1, len(values)):
        out[i] = (values[i] - out[i - 1]) * k + out[i - 1]  # type: ignore[operator]
    return out


def macd_series(
    values: Sequence[float],
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    fast, slow = ema_series(values, 12), ema_series(values, 26)
    line = [
        None if f is None or s is None else f - s for f, s in zip(fast, slow)
    ]
    signal = ema_series(line, 9)
    hist = [
        None if m is None or s is None else m - s for m, s in zip(line, signal)
    ]
    return line, signal, hist


def rsi_series(values: Sequence[float], n: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < n + 1:
        return out
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    avg_gain = sum(max(c, 0.0) for c in changes[:n]) / n
    avg_loss = sum(max(-c, 0.0) for c in changes[:n]) / n

    def rsi() -> float:
        return 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)

    out[n] = rsi()
    for j in range(n, len(changes)):
        avg_gain = (avg_gain * (n - 1) + max(changes[j], 0.0)) / n
        avg_loss = (avg_loss * (n - 1) + max(-changes[j], 0.0)) / n
        out[j + 1] = rsi()
    return out


def atr_series(rows: Sequence[Mapping[str, Any]], n: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(rows)
    if len(rows) < n + 1:
        return out
    trs: list[float] = []
    for i in range(1, len(rows)):
        h, l, prev = rows[i]["h"], rows[i]["l"], rows[i - 1]["c"]
        trs.append(max(h - l, abs(h - prev), abs(l - prev)))
    atr = sum(trs[:n]) / n
    out[n] = atr
    for j in range(n, len(trs)):
        atr = (atr * (n - 1) + trs[j]) / n
        out[j + 1] = atr
    return out


def compute_series(rows: Sequence[Mapping[str, Any]]) -> dict[str, list[float | None]]:
    """Les neuf séries, alignées sur `rows` (`None` là où l'historique manque)."""
    closes = [r["c"] for r in rows]
    upper, lower = bollinger_series(closes)
    macd, signal, hist = macd_series(closes)
    if all(r["h"] is not None and r["l"] is not None for r in rows):
        atr = atr_series(rows)
    else:
        atr = [None] * len(rows)
    return {
        "sma_50": sma_series(closes, 50),
        "sma_200": sma_series(closes, 200),
        "bb_upper": upper,
        "bb_lower": lower,
        "rsi_14": rsi_series(closes),
        "macd": macd,
        "macd_signal": signal,
        "macd_hist": hist,
        "atr_14": atr,
    }


def _round(x: float | None) -> float | None:
    return None if x is None else round(x, DECIMALS)


def _reason(name: str, rows: Sequence[Mapping[str, Any]]) -> str:
    if name == "atr_14" and len(rows) >= MIN_SESSIONS[name]:
        return REASON_HIGH_LOW_MISSING
    return REASON_INSUFFICIENT


def build(
    symbol: str,
    bars: Sequence[Mapping[str, Any]],
    partial_last: Mapping[str, Any] | None,
    close_basis: str | None,
    *,
    with_series: bool = False,
    sessions: int = 252,
) -> dict[str, Any]:
    """Le bloc `data` : dernières valeurs et, sous paramètre, les séries."""
    rows, removed = clean_rows(bars, partial_last)
    block: dict[str, Any] = {
        "shape_version": SHAPE_VERSION,
        "symbol": symbol,
        "as_of": rows[-1]["date"] if rows else None,
        "sessions": len(rows),
        "close": _round(rows[-1]["c"]) if rows else None,
        "close_basis": close_basis,
        **removed,
        "min_sessions": dict(MIN_SESSIONS),
        "notice": NOTICE,
    }
    if not rows:
        block["latest"] = {
            name: {"value": None, "unavailable_reason": REASON_NO_SESSION}
            for name in INDICATORS
        }
        return block
    series = compute_series(rows)
    latest: dict[str, Any] = {}
    for name in INDICATORS:
        value = _round(series[name][-1])
        latest[name] = {
            "value": value,
            "unavailable_reason": None if value is not None else _reason(name, rows),
        }
    block["latest"] = latest
    if with_series:
        tail = rows[-sessions:]
        start = len(rows) - len(tail)
        block["series"] = {
            "sessions": len(tail),
            "columns": ["date", "close", *INDICATORS],
            "rows": [
                [r["date"], _round(r["c"])]
                + [_round(series[name][start + i]) for name in INDICATORS]
                for i, r in enumerate(tail)
            ],
        }
    return block
