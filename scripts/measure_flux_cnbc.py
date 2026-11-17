"""Phase 0 de R28-0 — les flux RSS de CNBC (quatre rubriques).

Protocole : `docs/phase0/flux-cnbc.md` (commité avant ce script). Deux temps :

    python -m scripts.measure_flux_cnbc --fetch   # réseau CNBC, fige
    python -m scripts.measure_flux_cnbc           # relit le figé

`--fetch` sort en 3 sans rien écrire si une adresse ne répond pas en 200 : un
refus ne doit jamais se lire « la rubrique est vide ». Le gel garde les corps
XML bruts ; la page des conditions n'y entre que par son empreinte.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "flux-cnbc-brut.json"
OUT = DOCS / "flux-cnbc.json"

#: Protocole §1 — identifiant et titre de canal attendu, écrits avant toute lecture.
SECTIONS: tuple[tuple[str, str, str], ...] = (
    ("top_news", "100003114", "Top News"),
    ("economy", "20910258", "Economy"),
    ("earnings", "15839135", "Earnings"),
    ("market_insider", "20409666", "Market Insider"),
)
SEARCH_URL = "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id={id}"
SELF_URL = "https://www.cnbc.com/id/{id}/device/rss/rss.html"
TERMS_URL = "https://www.cnbc.com/rss-feeds/"
PAUSE_S = 1.0
META = "{http://search.cnbc.com/rss/2.0/modules/siteContentMetadata}"
#: Protocole §3.
C2_MIN_SHARE = 0.95
C3_MAX_AGE_H = 24.0
C3_MIN_SECTIONS = 3
C5_MAX_BYTES = 51_200
C6_MAX_SECONDS = 3.0
REQUIRED = ("title", "link", "guid", "pubDate")
#: C7 ne se calcule pas : un texte de conditions se lit et se transcrit
#: (`docs/sources/cnbc-rss-conditions-2026-11-17.md`). Lu le 2026-11-17 :
#: « No Repurposing of Content » et « No Data Extraction » de Versant.
TERMS_VERDICT: str | None = "non"


def compact(value: Any) -> int:
    """Octets du JSON compact, tel que Starlette le sert."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _text(node: ET.Element | None) -> str | None:
    if node is None or node.text is None:
        return None
    t = node.text.strip()
    return t or None


def parse_feed(xml: str) -> dict[str, Any] | None:
    """Le canal et ses items, champs bruts ; `None` si le XML n'est pas un RSS."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    channel = root.find("channel") if root.tag == "rss" else None
    if channel is None:
        return None
    ttl = _text(channel.find("ttl"))
    items = []
    for it in channel.findall("item"):
        items.append({
            "title": _text(it.find("title")),
            "link": _text(it.find("link")),
            "guid": _text(it.find("guid")),
            "pubDate": _text(it.find("pubDate")),
            "type": _text(it.find(f"{META}type")),
            "sponsored": _text(it.find(f"{META}sponsored")),
            "description": _text(it.find("description")),
        })
    return {
        "title": _text(channel.find("title")),
        "ttl": int(ttl) if ttl and ttl.isdigit() else None,
        "items": items,
    }


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        d = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if d is None or d.tzinfo is None:
        # Une date sans fuseau n'est pas une date lisible : on ne devine pas l'UTC.
        return None
    return d.astimezone(timezone.utc)


def _call(frozen: dict[str, Any], section: str, form: str) -> dict[str, Any] | None:
    for c in frozen["calls"]:
        if (c["section"], c["form"]) == (section, form):
            return c
    return None


def served_items(feed: dict[str, Any], section: str) -> list[dict[str, Any]]:
    """Ce que R28-1 servirait (protocole §3 C5) : jamais la description."""
    out = []
    for it in feed["items"]:
        if it.get("sponsored") == "true":
            continue
        d = parse_date(it.get("pubDate"))
        out.append({
            "guid": it.get("guid"), "title": it.get("title"), "link": it.get("link"),
            "published_at": d.isoformat() if d else None, "type": it.get("type"), "section": section,
        })
    return out


# ------------------------------------------------------------------ mesure


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    read_at = datetime.fromisoformat(frozen["read_at"].replace("Z", "+00:00"))
    per: dict[str, Any] = {}
    c1_all = True
    dates_ok = dates_n = 0
    fresh = 0
    served: list[dict[str, Any]] = []
    guid_sections: dict[str, set[str]] = {}
    c4: dict[str, bool | None] = {}

    for name, _id, expected in SECTIONS:
        call = _call(frozen, name, "search")
        feed = parse_feed(call["body"]) if call and call.get("status") == 200 else None
        title_ok = bool(feed and feed["title"] and expected.lower() in feed["title"].lower())
        items = feed["items"] if feed else []
        complete = all(all(it.get(k) for k in REQUIRED) for it in items)
        ok = bool(feed) and title_ok and bool(items) and complete
        c1_all = c1_all and ok
        dates = [parse_date(it.get("pubDate")) for it in items]
        good = [d for d in dates if d is not None]
        dates_ok += len(good)
        dates_n += len(dates)
        newest = max(good) if good else None
        oldest = min(good) if good else None
        age_h = round((read_at - newest).total_seconds() / 3600, 2) if newest else None
        if age_h is not None and age_h < C3_MAX_AGE_H:
            fresh += 1
        types: dict[str, int] = {}
        for it in items:
            types[str(it.get("type"))] = types.get(str(it.get("type")), 0) + 1
        descs = [len(it["description"]) for it in items if it.get("description")]
        for it in items:
            if it.get("guid"):
                guid_sections.setdefault(it["guid"], set()).add(name)
        if feed:
            served.extend(served_items(feed, name))

        other = _call(frozen, name, "self")
        other_feed = parse_feed(other["body"]) if other and other.get("status") == 200 else None
        if feed and other_feed:
            c4[name] = {it["guid"] for it in items} == {it["guid"] for it in other_feed["items"]}
        else:
            c4[name] = None

        per[name] = {
            "C1": ok, "channel_title": feed["title"] if feed else None, "title_ok": title_ok,
            "items": len(items), "required_complete": complete, "ttl_min": feed["ttl"] if feed else None,
            "newest": newest.isoformat() if newest else None, "oldest": oldest.isoformat() if oldest else None,
            "newest_age_h": age_h,
            "span_h": round((newest - oldest).total_seconds() / 3600, 2) if newest and oldest else None,
            "types": types, "sponsored": sum(1 for it in items if it.get("sponsored") == "true"),
            "description_present": len(descs), "description_median_chars": statistics.median(descs) if descs else None,
            "self_items": len(other_feed["items"]) if other_feed else None,
        }

    times = [c["elapsed_s"] for c in frozen["calls"] if isinstance(c.get("elapsed_s"), (int, float))]
    median_s = round(statistics.median(times), 3) if times else None
    size = compact(served) if served else None
    share = round(dates_ok / dates_n, 4) if dates_n else None
    return {
        "read_at": frozen["read_at"],
        "sections": per,
        "C1": c1_all,
        "C2_share": share, "C2": share is not None and share >= C2_MIN_SHARE,
        "C3_fresh_sections": fresh, "C3": fresh >= C3_MIN_SECTIONS,
        "C4": c4,
        "C5_bytes": size, "C5_items": len(served), "C5": size is not None and size <= C5_MAX_BYTES,
        "C6_median_s": median_s, "C6": median_s is not None and median_s <= C6_MAX_SECONDS,
        "C7": TERMS_VERDICT,
        "cross_section_guids": sum(1 for s in guid_sections.values() if len(s) > 1),
        "terms": frozen.get("terms"),
    }


# ------------------------------------------------------------------ réseau


def plan() -> list[tuple[str, str, str]]:
    out = []
    for name, sid, _ in SECTIONS:
        out.append((name, "search", SEARCH_URL.format(id=sid)))
        out.append((name, "self", SELF_URL.format(id=sid)))
    return out


def fetch() -> tuple[int, dict[str, Any] | None]:
    from curl_cffi import requests

    session = requests.Session(impersonate="chrome124")
    done: list[dict[str, Any]] = []
    for n, (name, form, url) in enumerate(plan()):
        if n:
            time.sleep(PAUSE_S)
        started = time.perf_counter()
        try:
            resp = session.get(url, timeout=60)
        except Exception as exc:  # noqa: BLE001 — tout échec réseau sort en 3, nommé
            sys.stdout.write(f"CNBC injoignable ({name}, {form}) : {type(exc).__name__}\n")
            return 3, None
        elapsed = round(time.perf_counter() - started, 3)
        if resp.status_code != 200:
            sys.stdout.write(f"CNBC en {resp.status_code} ({name}, {form}) : rien n'est ecrit\n")
            return 3, None
        done.append({
            "section": name, "form": form, "url": url, "status": resp.status_code, "elapsed_s": elapsed,
            "content_type": resp.headers.get("content-type"), "bytes": len(resp.content), "body": resp.text,
        })
    time.sleep(PAUSE_S)
    try:
        terms = session.get(TERMS_URL, timeout=60)
    except Exception as exc:  # noqa: BLE001
        sys.stdout.write(f"page des conditions injoignable : {type(exc).__name__}\n")
        return 3, None
    read_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return 0, {
        "read_at": read_at, "calls": done,
        "terms": {"url": TERMS_URL, "status": terms.status_code, "bytes": len(terms.content),
                  "sha256": hashlib.sha256(terms.content).hexdigest()},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit CNBC et fige")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        code, frozen = fetch()
        if code:
            return code
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("pas de gel : lancer --fetch depuis le poste\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(" | ".join(f"{c} {result[c]}" for c in ("C1", "C2", "C3", "C5", "C6", "C7")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
