"""R69 — le risque géopolitique (GPR de Caldara et Iacoviello) se lit-il, et de quel droit ?

Critères C1 à C6 écrits et poussés avant la lecture :
``docs/phase0/risque-geopolitique.md``.

    python -m scripts.measure_risque_geopolitique            # juge le gel
    python -m scripts.measure_risque_geopolitique --fetch    # relit la source

Sortie 3 : source injoignable ou gel absent — rien n'est conclu, rien n'est écrit.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

PAGE = "https://www.matteoiacoviello.com/gpr.htm"
FREEZE = Path("docs/phase0/risque-geopolitique.json")
# Générique exprès : ni navigateur imité, ni adresse (C3).
USER_AGENT = "research-probe"
# Les deux formats que la page annonce, par leur en-tête binaire (C2).
MAGIC = {".xls": b"\xd0\xcf\x11\xe0", ".dta": b"<stata_dta>"}
DAILY_MAX_AGE_DAYS = 10
LICENSE_SENTENCE = re.compile(r"License:.{0,400}?(?:\.\s|$)(?:.{0,300}?\.)?")


def _get(url: str) -> tuple[int, str, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.status, response.headers.get("Content-Type", ""), response.read()


def read_page(page: str) -> dict:
    """Les liens de données et la condition de reprise, tels que la page les écrit."""
    hrefs = dict.fromkeys(re.findall(r'href\s*=\s*["\']([^"\']+)["\']', page))
    files = [h for h in hrefs if re.search(r"data_gpr[^/]*\.(xls|dta)$", h)]
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", page)
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)))
    found = LICENSE_SENTENCE.search(text)
    updated = re.findall(r"Last update: ([A-Z][a-z]+ \d{1,2}, \d{4})", text)
    return {
        "files": [urllib.parse.urljoin(PAGE, h) for h in files],
        "license_sentence": found.group(0).strip() if found else None,
        "license_urls": sorted(h for h in hrefs if "creativecommons.org/licenses" in h),
        "last_update_announced": updated,
    }


def read_stata(content: bytes) -> dict:
    """Profondeur, dernière observation et trous d'un fichier ``.dta``."""
    frame = pd.read_stata(io.BytesIO(content))
    column = next(c for c in frame.columns if pd.api.types.is_datetime64_any_dtype(frame[c]))
    index_column = "GPRD" if "GPRD" in frame.columns else "GPR"
    series = frame.set_index(column)[index_column].dropna().sort_index()
    out = {
        "rows": int(len(frame)),
        "columns": int(frame.shape[1]),
        "column_names_head": [str(c) for c in frame.columns[:12]],
        "series": index_column,
        "n": int(len(series)),
        "first_date": series.index[0].date().isoformat(),
        "last_date": series.index[-1].date().isoformat(),
        "last_value": round(float(series.iloc[-1]), 4),
        "duplicated_dates": int(series.index.duplicated().sum()),
    }
    if index_column == "GPRD":
        calendar = pd.date_range(series.index[0], series.index[-1], freq="D")
        out["missing_calendar_days"] = int(len(calendar.difference(series.index)))
    tail = series.iloc[-400:] if index_column == "GPRD" else series.iloc[-24:]
    out["tail"] = {d.date().isoformat(): round(float(v), 4) for d, v in tail.items()}
    return out


def fetch() -> dict:
    status, content_type, body = _get(PAGE)
    page = read_page(body.decode("utf-8", errors="replace"))
    freeze = {
        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "page": {"url": PAGE, "status": status, "content_type": content_type, "bytes": len(body), **page},
        "files": {},
    }
    for url in page["files"]:
        name = url.rsplit("/", 1)[-1]
        try:
            status, content_type, content = _get(url)
        except urllib.error.HTTPError as error:
            freeze["files"][name] = {"url": url, "status": error.code}
            continue
        suffix = Path(name).suffix
        entry = {
            "url": url,
            "status": status,
            "content_type": content_type,
            "bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "magic_ok": content.startswith(MAGIC[suffix]),
        }
        if suffix == ".dta" and entry["magic_ok"]:
            entry["data"] = read_stata(content)
        freeze["files"][name] = entry
    return freeze


def judge(freeze: dict) -> dict:
    """Les six critères, sur le gel seul."""
    page, files = freeze["page"], freeze["files"]
    read_on = date.fromisoformat(freeze["read_at"][:10])
    parsed = {name: f["data"] for name, f in files.items() if "data" in f}
    daily = [d for d in parsed.values() if d["series"] == "GPRD"]
    monthly = [d for d in parsed.values() if d["series"] == "GPR"]
    # C5 mensuel : le dernier mois complet, ou celui d'avant.
    last_complete = read_on.replace(day=1) - timedelta(days=1)
    floor = last_complete.replace(day=1) - timedelta(days=1)
    return {
        "C1": bool(files) and all(f["url"] in page["files"] for f in files.values()),
        "C2": bool(daily and monthly) and all(
            f["status"] == 200 and "text/html" not in f["content_type"] and f["magic_ok"]
            for f in files.values()
        ),
        # Un seul GET par fichier, sans cookie ni imitation : C3 suit les statuts.
        "C3": bool(files) and all(f["status"] == 200 for f in files.values()),
        "C4": bool(page["license_urls"]) and "permission to use, distribute" in (page["license_sentence"] or ""),
        "C5": bool(daily and monthly)
        and (read_on - date.fromisoformat(daily[0]["last_date"])).days <= DAILY_MAX_AGE_DAYS
        and date.fromisoformat(monthly[0]["last_date"]) >= floor.replace(day=1),
        "C6": bool(daily and monthly),
    }


def monthly_gap(freeze: dict) -> dict | None:
    """Relevé sans seuil : moyenne du quotidien contre le mensuel, mois complets."""
    parsed = [f["data"] for f in freeze["files"].values() if "data" in f]
    daily = next((d for d in parsed if d["series"] == "GPRD"), None)
    monthly = next((d for d in parsed if d["series"] == "GPR"), None)
    if not daily or not monthly:
        return None
    days = pd.Series(daily["tail"])
    days.index = pd.to_datetime(days.index)
    grouped = days.groupby(days.index.to_period("M"))
    means, counts = grouped.mean(), grouped.count()
    gaps = [
        abs(means[month] / value - 1) * 100
        for stamp, value in monthly["tail"].items()
        if (month := pd.Period(stamp, "M")) in means.index and counts[month] == month.days_in_month
    ]
    if not gaps:
        return None
    return {"months": len(gaps), "max_abs_gap_pct": round(float(max(gaps)), 3)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        try:
            freeze = fetch()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            sys.stdout.write(f"source injoignable : {type(error).__name__}\n")
            return 3
        FREEZE.write_text(json.dumps(freeze, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not FREEZE.exists():
        sys.stdout.write("gel absent : lancer --fetch\n")
        return 3
    freeze = json.loads(FREEZE.read_text(encoding="utf-8"))
    verdict = judge(freeze)
    sys.stdout.write(json.dumps({"criteres": verdict, "quotidien_contre_mensuel": monthly_gap(freeze)}) + "\n")
    return 0 if all(verdict.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
