"""R70 — les facteurs d'AQR se lisent-ils, et de quel droit ?

Critères C1 à C6 écrits et poussés avant la lecture :
``docs/phase0/facteurs-aqr.md``. Le gel ne porte AUCUNE valeur d'AQR : leurs
conditions interdisent la copie, seules des métadonnées sont gardées.

    python -m scripts.measure_facteurs_aqr            # juge le gel
    python -m scripts.measure_facteurs_aqr --fetch    # relit la source

Sortie 0 : les six critères tenus. 1 : un critère tombe. 3 : source injoignable
ou gel absent — rien n'est conclu, rien n'est écrit.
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
from datetime import date, datetime, timezone
from pathlib import Path

import openpyxl

INDEX = "https://www.aqr.com/Insights/Datasets"
FREEZE = Path("docs/phase0/facteurs-aqr.json")
# Générique exprès : ni navigateur imité, ni adresse (C3).
USER_AGENT = "research-probe"
MAX_AGE_DAYS = 184
PROHIBITION = re.compile(r"You may not reproduce[^.]*\.")
PERMISSION = re.compile(r"(?i)\byou (?:may|have the permission to) (?:copy|use, distribute|reproduce|redistribute)[^.]*\.")


def _get(url: str) -> tuple[int, str, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=300) as response:
        return response.status, response.headers.get("Content-Type", ""), response.read()


def links(page: str, pattern: str) -> list[str]:
    """Les liens ``href`` de la page qui répondent au motif, en adresses absolues."""
    hrefs = re.findall(r'href\s*=\s*["\']([^"\']+)["\']', page)
    return list(dict.fromkeys(urllib.parse.urljoin(INDEX, h) for h in hrefs if re.search(pattern, h)))


def read_terms(page: str) -> dict:
    """La condition de reprise, telle que la page des conditions l'écrit."""
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", page)
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)))
    prohibition, permission = PROHIBITION.search(text), PERMISSION.search(text)
    dated = re.search(r"Terms of Use As of: ([A-Z][a-z]+ \d{4})", text)
    return {
        "as_of": dated.group(1) if dated else None,
        "prohibition": prohibition.group(0) if prohibition else None,
        "permission": permission.group(0) if permission else None,
    }


def _as_date(cell: object) -> date | None:
    if isinstance(cell, datetime):
        return cell.date()
    if isinstance(cell, str):
        try:
            return datetime.strptime(cell.strip(), "%m/%d/%Y").date()
        except ValueError:
            return None
    return None


def read_workbook(content: bytes) -> dict | None:
    """Profondeur et fréquence du premier onglet daté. Aucune valeur n'est rendue."""
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    for sheet in book.worksheets:
        dates = []
        for row in sheet.iter_rows(values_only=True):
            day = _as_date(row[0]) if row else None
            if day and any(isinstance(v, (int, float)) for v in row[1:]):
                dates.append(day)
        if len(dates) > 12:
            dates.sort()
            gaps = sorted((b - a).days for a, b in zip(dates, dates[1:]))
            return {
                "sheet": sheet.title,
                "sheets": len(book.sheetnames),
                "rows": len(dates),
                "first_date": dates[0].isoformat(),
                "last_date": dates[-1].isoformat(),
                "median_gap_days": gaps[len(gaps) // 2],
            }
    return None


def fetch() -> dict:
    status, content_type, body = _get(INDEX)
    index = body.decode("utf-8", errors="replace")
    terms_url = links(index, r"/Terms-of-Use$")[0]
    freeze = {
        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "index": {"url": INDEX, "status": status, "content_type": content_type, "bytes": len(body)},
        "terms": {"url": terms_url, **read_terms(_get(terms_url)[2].decode("utf-8", errors="replace"))},
        "files": {},
    }
    for page_url in links(index, r"/Insights/Datasets/[^/?]+$"):
        page = _get(page_url)[2].decode("utf-8", errors="replace")
        own = page_url.rsplit("/", 1)[-1]
        for url in links(page, rf"/{re.escape(own)}\.xlsx$"):
            try:
                status, content_type, content = _get(url)
            except urllib.error.HTTPError as error:
                freeze["files"][own] = {"page": page_url, "url": url, "status": error.code}
                continue
            entry = {
                "page": page_url,
                "url": url,
                "status": status,
                "content_type": content_type,
                "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
                "magic_ok": content.startswith(b"PK\x03\x04"),
            }
            if entry["magic_ok"]:
                entry["data"] = read_workbook(content)
            freeze["files"][own] = entry
    return freeze


def judge(freeze: dict) -> dict:
    """Les six critères, sur le gel seul."""
    files, terms = freeze["files"], freeze["terms"]
    read_on = date.fromisoformat(freeze["read_at"][:10])
    parsed = [f["data"] for f in files.values() if f.get("data")]
    return {
        "C1": bool(files) and all(f["page"].startswith(INDEX + "/") for f in files.values()),
        "C2": bool(files) and all(
            f["status"] == 200 and "text/html" not in f["content_type"] and f["magic_ok"]
            for f in files.values()
        ),
        "C3": bool(files) and all(f["status"] == 200 for f in files.values()),
        "C4": terms["permission"] is not None and terms["prohibition"] is None,
        "C5": bool(parsed)
        and all((read_on - date.fromisoformat(d["last_date"])).days <= MAX_AGE_DAYS for d in parsed),
        "C6": bool(files) and len(parsed) == len(files),
    }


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
    verdict = judge(json.loads(FREEZE.read_text(encoding="utf-8")))
    sys.stdout.write(json.dumps({"criteres": verdict}) + "\n")
    return 0 if all(verdict.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
