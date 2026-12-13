"""Phase 0 — R78 : profondeur des deux historiques longs sectoriels.

Protocole : `docs/phase0/historiques-sectoriels.md`, écrit avant toute lecture
(critères A1 à A6 et B1 à B6).

    python -m scripts.measure_historiques_sectoriels --fetch   # relit les sources
    python -m scripts.measure_historiques_sectoriels           # rejoue le gel

Le gel `docs/phase0/historiques-sectoriels-gel.json` ne porte aucune valeur de
rendement ni de cours : des dates, des comptes, des tailles et des empreintes
(la bibliothèque French ne publie qu'un copyright).

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import time
import urllib.request
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "historiques-sectoriels-gel.json"

BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp"
SIZES = (5, 10, 12, 17, 30, 38, 48, 49)
ARCHIVES = {
    (size, freq): f"{size}_Industry_Portfolios{suffix}_CSV.zip"
    for size in SIZES
    for freq, suffix in (("monthly", ""), ("daily", "_daily"))
}
ETFS = ("XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY")
CALENDAR = "SPY"
MISSING = (-99.99, -999.0)
CEILING = 204_800
USER_AGENT = "FinTerminal/1.0 (measurement script)"
PAUSE_SECONDS = 1.0


def first_block(text: str) -> tuple[list[str], list[tuple[str, list[float]]]]:
    """En-tête et lignes du PREMIER bloc daté du fichier (pondéré par la capitalisation)."""
    columns: list[str] = []
    rows: list[tuple[str, list[float]]] = []
    header: str | None = None
    for line in text.splitlines():
        cells = [c.strip() for c in line.split(",")]
        if cells[0].isdigit() and len(cells[0]) in (6, 8) and len(cells) > 1:
            if not rows:
                columns = [c.strip() for c in (header or "").split(",")][1:]
            rows.append((cells[0], [float(c) for c in cells[1:]]))
        elif rows:
            break
        elif line.startswith(","):
            header = line
    if not rows or len(columns) != len(rows[0][1]):
        raise ValueError("premier bloc illisible")
    return columns, rows


def iso(stamp: str) -> str:
    return f"{stamp[:4]}-{stamp[4:6]}" + (f"-{stamp[6:]}" if len(stamp) == 8 else "")


def month_index(stamp: str) -> int:
    return int(stamp[:4]) * 12 + int(stamp[4:6])


def column_depth(rows: list[tuple[str, list[float]]], position: int) -> dict[str, Any]:
    present = [i for i, (_, v) in enumerate(rows) if v[position] not in MISSING]
    if not present:
        return {"first": None, "last": None, "missing_inside": None}
    first, last = present[0], present[-1]
    return {
        "first": iso(rows[first][0]),
        "last": iso(rows[last][0]),
        "missing_inside": last - first + 1 - len(present),
    }


def compact_size(payload: Any) -> int:
    return len(json.dumps(payload, separators=(",", ":")).encode())


def fetch_archive(name: str, monthly: bool) -> dict[str, Any]:
    request = urllib.request.Request(f"{BASE}/{name}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read()
        content_type = response.headers.get("Content-Type")
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        member = archive.namelist()[0]
        text = archive.read(member).decode("latin-1")
    columns, rows = first_block(text)
    out: dict[str, Any] = {
        "bytes": len(body),
        "content_type": content_type,
        "sha256": hashlib.sha256(body).hexdigest(),
        "member": member,
        "copyright": next((l.strip() for l in text.splitlines() if "opyright" in l), None),
        "preamble": text.splitlines()[0].strip(),
        "rows": len(rows),
        "first": iso(rows[0][0]),
        "last": iso(rows[-1][0]),
        "columns": {c: column_depth(rows, i) for i, c in enumerate(columns)},
    }
    if monthly:
        out["months_absent_from_file"] = (
            month_index(rows[-1][0]) - month_index(rows[0][0]) + 1 - len(rows)
        )
        series = [
            [[iso(d), v[i]] for d, v in rows if v[i] not in MISSING]
            for i in range(len(columns))
        ]
        out["largest_series_bytes"] = max(compact_size(s) for s in series)
        out["all_series_bytes"] = compact_size(dict(zip(columns, series)))
    return out


def fetch_etfs() -> dict[str, Any]:
    import yfinance as yf

    today = datetime.now(timezone.utc).date()

    def history(symbol: str, interval: str):
        frame = yf.Ticker(symbol).history(period="max", interval=interval, auto_adjust=True)
        if frame.empty:
            raise ValueError(f"{symbol} {interval} : réponse vide")
        time.sleep(PAUSE_SECONDS)
        return frame

    calendar = {d.date() for d in history(CALENDAR, "1d").index}
    out: dict[str, Any] = {}
    for symbol in ETFS:
        daily = history(symbol, "1d")
        # La séance du jour, en cours, n'est pas comptée.
        daily = daily[[d.date() < today for d in daily.index]]
        days = [d.date() for d in daily.index]
        sessions = set(days)
        missing = sorted(d for d in calendar if days[0] <= d <= days[-1] and d not in sessions)
        change = daily["Close"].pct_change().abs().dropna()
        splits = daily["Stock Splits"]
        row: dict[str, Any] = {
            "first": days[0].isoformat(),
            "last": days[-1].isoformat(),
            "sessions": len(days),
            "missing_vs_spy": [d.isoformat() for d in missing],
            "max_abs_daily_change": round(float(change.max()), 4),
            "splits": {d.date().isoformat(): float(v) for d, v in splits[splits != 0].items()},
        }
        for label, interval in (("weekly", "1wk"), ("monthly", "1mo")):
            frame = history(symbol, interval)
            first = frame.index[0].date()
            row[label] = {
                "first": first.isoformat(),
                "bars": len(frame),
                "days_after_daily": (first - days[0]).days,
            }
        out[symbol] = row
    return out


def fetch() -> dict[str, Any]:
    french: dict[str, Any] = {}
    for (size, freq), name in ARCHIVES.items():
        french[f"{size}_{freq}"] = fetch_archive(name, freq == "monthly")
        time.sleep(PAUSE_SECONDS)
    return {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "french": french,
        "etfs": fetch_etfs(),
    }


def report(frozen: dict[str, Any]) -> list[str]:
    lines = [f"lu le {frozen['read_at']}"]
    for key, a in frozen["french"].items():
        firsts = [c["first"] for c in a["columns"].values() if c["first"]]
        inside = sum(c["missing_inside"] or 0 for c in a["columns"].values())
        lines.append(
            f"French {key}: {a['bytes']} o, {a['content_type']}, fichier {a['first']} -> {a['last']}, "
            f"colonnes {len(a['columns'])}, debut le plus ancien {min(firsts)}, le plus recent {max(firsts)}, "
            f"absences internes {inside}, mois manquants {a.get('months_absent_from_file', '-')}, "
            f"serie max {a.get('largest_series_bytes', '-')} o, toutes {a.get('all_series_bytes', '-')} o"
        )
    for symbol, e in frozen["etfs"].items():
        lines.append(
            f"{symbol}: {e['first']} -> {e['last']}, {e['sessions']} seances, "
            f"{len(e['missing_vs_spy'])} manquantes, max {e['max_abs_daily_change']}, "
            f"splits {e['splits']}, hebdo {e['weekly']['first']}, mensuel {e['monthly']['first']}"
        )
    return lines


def main() -> int:
    if "--fetch" in sys.argv:
        try:
            frozen = fetch()
        except Exception as error:  # source muette : rien n'est écrit
            sys.stderr.write(f"source muette ({type(error).__name__}: {error})\n".encode(
                "ascii", "replace").decode())
            return 3
        FROZEN.write_text(
            json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
    if not FROZEN.exists():
        sys.stderr.write("gel absent\n")
        return 3
    lines = report(json.loads(FROZEN.read_text(encoding="utf-8")))
    sys.stdout.write("\n".join(lines).encode("ascii", "replace").decode() + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
