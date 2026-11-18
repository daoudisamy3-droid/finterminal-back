"""Phase 0 — R63-0 : les documents du FOMC se servent-ils à la requête, depuis la page du calendrier ?

Protocole : `docs/phase0/fomc-documents.md`, poussé avant toute lecture
(`edff3c2`). Lit la page du calendrier des réunions (E1), le flux « Monetary
Policy » (E2), puis chaque communiqué et chaque minutes liés (E3), et tranche la
forme de R63-1.

    python -m scripts.measure_fomc_documents            # relit le gel
    python -m scripts.measure_fomc_documents --freeze   # relit le site de la Fed

`--freeze` lit E1 et E2 trois fois (latence), garde la dernière réponse, lit
chaque document d'E3 une fois et écrit `docs/phase0/fomc-documents-gel.json`.
Le gel garde le HTML d'E1 et le XML d'E2 entiers ; d'un document d'E3, il ne
garde que statut, latence, octets, longueurs du texte extrait, son empreinte et
ses 200 premiers caractères (les textes entiers pèseraient des mégaoctets, et le
domaine public les laisse relire). Le calcul ne lit que le gel. Sortie :
`docs/phase0/fomc-documents.json`.
Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import hashlib
import json
import re
import statistics
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "fomc-documents-gel.json"
OUT = ROOT / "docs" / "phase0" / "fomc-documents.json"

SITE = "https://www.federalreserve.gov"
CALENDAR = SITE + "/monetarypolicy/fomccalendars.htm"
FEED = SITE + "/feeds/press_monetary.xml"
TRIALS = 3
PAUSE_S = 0.5

LAT_MAX_S = 2.0            # C1
FULL_YEARS = range(2021, 2026)  # C2
MEETINGS_MIN = 8           # C2
MINUTES_GRACE_DAYS = 28    # C2
DATE_MATCH_MIN = 0.98      # C3
STATEMENT_CHARS = (1_000, 15_000)  # C5
STATEMENT_SHARE_MIN = 0.95  # C5
LIST_MAX_BYTES = 40_000    # C5
MCP_CEILING = 204_800      # C5, descriptif

RE_YEAR = re.compile(r"(\d{4}) FOMC Meetings")
RE_STATEMENT = re.compile(r"^/newsevents/pressreleases/monetary(\d{8})a\.htm$")
RE_MINUTES = re.compile(r"^/monetarypolicy/fomcminutes(\d{8})\.htm$")
RE_PRESSCONF = re.compile(r"^/monetarypolicy/fomcpresconf(\d{8})\.htm$")
RE_PROJ = re.compile(r"^/monetarypolicy/fomcprojtabl(\d{8})\.htm$")
RE_RELEASED = re.compile(r"Released ([A-Z][a-z]+) (\d{1,2}), (\d{4})")
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


# --------------------------------------------------------------------- gel
def _path(url: str) -> str:
    return url[len(SITE):] if url.startswith(SITE) else url


def _text(html: str) -> str | None:
    """Texte de `div#article`, espaces normalisés ; None si le bloc manque."""
    import lxml.html

    nodes = lxml.html.fromstring(html).xpath('//div[@id="article"]')
    return " ".join(nodes[0].text_content().split()) if nodes else None


def _get(client: Any, url: str) -> tuple[int, str | None, int, float]:
    t0 = time.perf_counter()
    r = client.get(url)
    lat = round(time.perf_counter() - t0, 3)
    return r.status_code, (r.text if r.status_code == 200 else None), len(r.content), lat


def _timed(client: Any, url: str) -> dict[str, Any]:
    st: list[int] = []
    lat: list[float] = []
    body: str | None = None
    size = 0
    for _ in range(TRIALS):
        code, body, size, t = _get(client, url)
        st.append(code)
        lat.append(t)
    return {"http_status": st, "latency_s": lat, "bytes": size, "body": body}


def freeze() -> int:
    import httpx

    read_at = datetime.now(timezone.utc)
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        try:
            e1 = _timed(client, CALENDAR)
            e2 = _timed(client, FEED)
        except httpx.HTTPError as exc:
            sys.stdout.write(f"source muette : {type(exc).__name__}\n")
            return 3
        if e1["body"] is None or e2["body"] is None:
            sys.stdout.write(f"source muette : E1 {e1['http_status']}, E2 {e2['http_status']}\n")
            return 3
        docs: dict[str, Any] = {}
        for m in parse_calendar(e1["body"], read_at.date()):
            for kind in ("statement", "minutes"):
                path = m[f"{kind}_path"]
                if path is None or path in docs:
                    continue
                time.sleep(PAUSE_S)
                try:
                    code, body, size, lat = _get(client, SITE + path)
                except httpx.HTTPError as exc:
                    docs[path] = {"kind": kind, "http_status": None, "error": type(exc).__name__}
                    continue
                text = _text(body) if body else None
                docs[path] = {
                    "kind": kind, "http_status": code, "latency_s": lat, "bytes": size,
                    "text_chars": len(text) if text is not None else None,
                    "text_json_bytes": len(json.dumps(text, ensure_ascii=False).encode("utf-8")) if text is not None else None,
                    "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest() if text is not None else None,
                    "text_head": text[:200] if text is not None else None,
                }
    payload = {
        "read_at": read_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "Federal Reserve Board, federalreserve.gov (fomccalendars.htm, feeds/press_monetary.xml)",
        "E1": {k: e1[k] for k in ("http_status", "latency_s", "bytes")} | {"html": e1["body"]},
        "E2": {k: e2[k] for k in ("http_status", "latency_s", "bytes")} | {"xml": e2["body"]},
        "E3": docs,
    }
    FROZEN.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    sys.stdout.write(f"gel ecrit : E1 {e1['bytes']} o, E2 {e2['bytes']} o, {len(docs)} documents\n")
    return 0


# ------------------------------------------------------------ lecture d'E1
def _last_day(year: int, month_text: str, days_text: str) -> date | None:
    """Dernier jour d'une réunion : mois du dernier jour (« Apr/May » → mai), dernier entier des jours."""
    months = [MONTHS.get(t.strip().lower()[:3]) for t in month_text.split("/")]
    nums = re.findall(r"\d+", days_text.split("(")[0])
    if not months or months[-1] is None or not nums:
        return None
    try:
        return date(year, months[-1], int(nums[-1]))
    except ValueError:
        return None


def parse_calendar(html: str, today: date) -> list[dict[str, Any]]:
    import lxml.html

    root = lxml.html.fromstring(html)
    out: list[dict[str, Any]] = []
    for h4 in root.xpath("//h4"):
        mt = RE_YEAR.search(h4.text_content())
        if not mt:
            continue
        year = int(mt.group(1))
        panel = h4.getparent().getparent()
        for blk in panel.xpath('.//div[contains(concat(" ", normalize-space(@class), " "), " fomc-meeting ")]'):
            month = " ".join(" ".join(n.text_content() for n in blk.xpath('.//div[contains(@class,"fomc-meeting__month")]')).split())
            days = " ".join(" ".join(n.text_content() for n in blk.xpath('.//div[contains(@class,"fomc-meeting__date")]')).split())
            text = " ".join(blk.text_content().split())
            hrefs = [a.get("href", "") for a in blk.xpath(".//a")]
            hrefs = [_path(h) for h in hrefs]

            def first(rx: re.Pattern[str]) -> tuple[str | None, str | None]:
                for h in hrefs:
                    m = rx.match(h)
                    if m:
                        return h, m.group(1)
                return None, None

            st_path, st_d = first(RE_STATEMENT)
            mn_path, mn_d = first(RE_MINUTES)
            pc_path, _ = first(RE_PRESSCONF)
            pj_path, _ = first(RE_PROJ)
            rel = RE_RELEASED.search(text)
            released = None
            if rel and rel.group(1).lower()[:3] in MONTHS:
                released = date(int(rel.group(3)), MONTHS[rel.group(1).lower()[:3]], int(rel.group(2))).isoformat()
            end = _last_day(year, month, days)
            low = text.lower()
            out.append({
                "year": year, "month": month, "days": days,
                "end_date": end.isoformat() if end else None,
                "projections": "*" in days,
                "scheduled": not ("unscheduled" in low or "notation vote" in low),
                "held": end is not None and end < today,
                "statement_path": st_path, "statement_date": st_d,
                "minutes_path": mn_path, "minutes_date": mn_d, "minutes_released": released,
                "press_conference_path": pc_path, "projections_path": pj_path,
            })
    return out


def _iso8(d: str | None) -> str | None:
    return f"{d[:4]}-{d[4:6]}-{d[6:]}" if d else None


def parse_feed(xml: str) -> list[dict[str, str]]:
    root = ET.fromstring(xml)
    return [{"title": (i.findtext("title") or "").strip(), "path": _path((i.findtext("link") or "").strip()),
             "pub_date": (i.findtext("pubDate") or "").strip()} for i in root.iter("item")]


# ------------------------------------------------------------------ mesure
def _bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _med(xs: list[float]) -> float | None:
    return statistics.median(xs) if xs else None


def _spread(xs: list[int]) -> dict[str, Any]:
    return {"n": len(xs), "min": min(xs, default=None), "median": _med(xs), "max": max(xs, default=None)}


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    today = date.fromisoformat(frozen["read_at"][:10])
    meetings = parse_calendar(frozen["E1"]["html"], today)
    feed = parse_feed(frozen["E2"]["xml"])
    docs = frozen["E3"]

    # C1 : statuts et latences.
    def all200(block: dict[str, Any]) -> bool:
        return len(block["http_status"]) == TRIALS and all(c == 200 for c in block["http_status"])

    e3_lat = [d["latency_s"] for d in docs.values() if d.get("latency_s") is not None]
    e3_bad = sorted(p for p, d in docs.items() if d.get("http_status") != 200)
    lat = {"E1": _med(frozen["E1"]["latency_s"]), "E2": _med(frozen["E2"]["latency_s"]), "E3": _med(e3_lat),
           "E3_max": max(e3_lat, default=None)}

    # C2 : complétude des années pleines et des réunions tenues.
    by_year: dict[int, int] = {}
    for m in meetings:
        by_year[m["year"]] = by_year.get(m["year"], 0) + 1
    grace = today - timedelta(days=MINUTES_GRACE_DAYS)
    due = [m for m in meetings if m["scheduled"] and m["end_date"] and date.fromisoformat(m["end_date"]) <= grace]
    holes = [{"year": m["year"], "month": m["month"], "days": m["days"],
              "missing": [k for k in ("statement_path", "minutes_path", "minutes_released") if m[k] is None]}
             for m in due if m["statement_path"] is None or m["minutes_path"] is None or m["minutes_released"] is None]
    unparsed = [{"year": m["year"], "month": m["month"], "days": m["days"]} for m in meetings if m["end_date"] is None]

    # C3 : cohérence des dates.
    with_st = [m for m in meetings if m["statement_date"] and m["end_date"]]
    st_match = [m for m in with_st if _iso8(m["statement_date"]) == m["end_date"]]
    with_both = [m for m in meetings if m["statement_date"] and m["minutes_date"]]
    mn_match = [m for m in with_both if m["minutes_date"] == m["statement_date"]]
    with_rel = [m for m in meetings if m["minutes_released"] and m["end_date"]]
    rel_after = [m for m in with_rel if m["minutes_released"] > m["end_date"]]
    lags = [(date.fromisoformat(m["minutes_released"]) - date.fromisoformat(m["end_date"])).days for m in with_rel]

    def share(a: list[Any], b: list[Any]) -> float | None:
        return round(len(a) / len(b), 4) if b else None

    # C4 : chaque communiqué ou minutes du flux est sur la page.
    cal_paths = {m[k] for m in meetings for k in ("statement_path", "minutes_path") if m[k]}
    feed_fomc = [i for i in feed if RE_STATEMENT.match(i["path"]) or RE_MINUTES.match(i["path"])]
    feed_missing = [i for i in feed_fomc if i["path"] not in cal_paths]

    # C5 : texte extrait et tailles.
    empty = sorted(p for p, d in docs.items() if d.get("http_status") == 200 and not d.get("text_chars"))
    st_chars = [d["text_chars"] for d in docs.values() if d["kind"] == "statement" and d.get("text_chars")]
    mn_chars = [d["text_chars"] for d in docs.values() if d["kind"] == "minutes" and d.get("text_chars")]
    mn_bytes = [d["text_json_bytes"] for d in docs.values() if d["kind"] == "minutes" and d.get("text_json_bytes")]
    st_in = [c for c in st_chars if STATEMENT_CHARS[0] <= c <= STATEMENT_CHARS[1]]
    n_st_docs = sum(d["kind"] == "statement" for d in docs.values())
    list_block = [{
        "year": m["year"], "month": m["month"], "days": m["days"], "end_date": m["end_date"],
        "projections": m["projections"], "scheduled": m["scheduled"], "held": m["held"],
        **{k.replace("_path", "_url"): (SITE + m[k]) if m[k] else None
           for k in ("statement_path", "minutes_path", "press_conference_path", "projections_path")},
        "minutes_released": m["minutes_released"],
    } for m in meetings]
    list_bytes = _bytes(list_block)

    c = {
        "C1_on_request": all200(frozen["E1"]) and all200(frozen["E2"]) and not e3_bad and bool(docs)
        and lat["E1"] is not None and lat["E1"] <= LAT_MAX_S and lat["E3"] is not None and lat["E3"] <= LAT_MAX_S,
        "C2_complete": all(by_year.get(y, 0) >= MEETINGS_MIN for y in FULL_YEARS) and not holes and bool(due),
        "C3_dates": (share(st_match, with_st) or 0) >= DATE_MATCH_MIN and (share(mn_match, with_both) or 0) >= DATE_MATCH_MIN
        and len(rel_after) == len(with_rel) and bool(with_rel),
        "C4_up_to_date": bool(feed_fomc) and not feed_missing,
        "C5_text_and_size": not empty and n_st_docs > 0 and len(st_in) / n_st_docs >= STATEMENT_SHARE_MIN
        and list_bytes <= LIST_MAX_BYTES,
    }
    status_ok = all200(frozen["E1"]) and all200(frozen["E2"]) and not e3_bad
    if all(c.values()):
        minutes_as_text = bool(mn_bytes) and max(mn_bytes) <= MCP_CEILING
        decision = "R63-1_on_request_route" + ("_minutes_as_text" if minutes_as_text else "_minutes_as_link")
    elif not (c["C2_complete"] and c["C3_dates"]):
        decision = "R63_blocked_calendar_page_not_sufficient"
    elif not c["C1_on_request"] and status_ok:
        decision = "R63-1_rebuilt_dataset_with_cron"
    elif not c["C4_up_to_date"]:
        decision = "R63-1_reads_page_and_feed"
    else:
        decision = "undecided_see_criteria"

    upcoming = [{"end_date": m["end_date"], "month": m["month"], "days": m["days"], "projections": m["projections"]}
                for m in meetings if m["end_date"] and not m["held"]]
    return {
        "read_at": frozen["read_at"],
        "latency_median_s": lat,
        "E1_bytes": frozen["E1"]["bytes"],
        "E2_items": len(feed),
        "E2_fomc_items": len(feed_fomc),
        "E3_documents": {"statement": n_st_docs, "minutes": sum(d["kind"] == "minutes" for d in docs.values()),
                         "not_200": e3_bad},
        "meetings": len(meetings),
        "meetings_by_year": dict(sorted(by_year.items())),
        "unparsed_dates": unparsed,
        "due_meetings": len(due),
        "holes": holes,
        "statement_date_is_end_date": {"n": len(with_st), "match": len(st_match), "share": share(st_match, with_st),
                                       "mismatches": [{"end_date": m["end_date"], "statement_date": _iso8(m["statement_date"]),
                                                       "month": m["month"], "days": m["days"]}
                                                      for m in with_st if m not in st_match]},
        "minutes_date_is_statement_date": {"n": len(with_both), "match": len(mn_match), "share": share(mn_match, with_both)},
        "minutes_released_after_meeting": {"n": len(with_rel), "after": len(rel_after)},
        "feed_missing_from_page": feed_missing,
        "empty_texts": empty,
        "list_block_bytes_compact": list_bytes,
        "criteria": c,
        "decision": decision,
        "descriptive": {
            "unscheduled": [{"year": m["year"], "month": m["month"], "days": m["days"]} for m in meetings if not m["scheduled"]],
            "projections_meetings": sum(m["projections"] for m in meetings),
            "minutes_lag_days": _spread(lags),
            "statement_chars": _spread(st_chars),
            "minutes_chars": _spread(mn_chars),
            "minutes_text_json_bytes_max": max(mn_bytes, default=None),
            "minutes_over_mcp_ceiling": sum(b > MCP_CEILING for b in mn_bytes),
            "upcoming": upcoming,
            "latest_held": max((m["end_date"] for m in meetings if m["held"]), default=None),
        },
    }


def main(argv: list[str]) -> int:
    if "--freeze" in argv:
        code = freeze()
        if code:
            return code
    if not FROZEN.exists():
        sys.stdout.write("gel absent : lancer avec --freeze\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: result[k] for k in ("criteria", "decision", "meetings_by_year", "due_meetings",
                                                        "list_block_bytes_compact", "latency_median_s")},
                                ensure_ascii=True, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
