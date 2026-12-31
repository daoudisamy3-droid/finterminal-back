"""Client Federal Reserve — documents du FOMC (page du calendrier, flux, textes).

Accès
-----
Trois lectures du site du Board, publiques et sans clé. Mesuré à R63-0
(`docs/phase0/fomc-documents.md`) : la page du calendrier en 0,052 s, le flux
« Monetary Policy » en 0,034 s, 94 documents en 0,145 s de médiane, tout en
200 — d'où une lecture À LA REQUÊTE, sans table, donc sans cron ni `/health`.

Ce que la mesure a tranché sur la forme
---------------------------------------
- La page porte chaque réunion de 2021 à l'année suivante, sans trou : 46
  réunions programmées tenues sur 46 avec communiqué, minutes et date de
  publication (C2), dates cohérentes 48/48 et 46/46 (C3). La liste se sert
  telle que la page la lit, réunions à venir comprises.
- La page se lit avec un cache de quelques heures, et un jour de décision le
  communiqué tombe à 14 h, heure de New York : le FLUX sert de témoin de
  fraîcheur (décision de C4). Un « Federal Reserve issues FOMC statement » du
  flux absent de la page se sert depuis le flux, marqué `statement_source:
  "feed"`. Seul ce titre est pris : la forme de lien `monetaryAAAAMMJJa.htm`
  est celle de TOUT communiqué monétaire (minutes du taux d'escompte, calendrier
  révisé — les neuf absents de R63-0).
- Le texte d'un document est celui de `div#article`, espaces normalisés, servi
  tel quel, EN-TÊTE COMPRIS (date, titre, « For release at… », « Share ») : le
  couper supposerait une forme que la mesure n'a pas fixée. Plus grosses
  minutes 89 932 octets au format servi (C5), sous le plafond MCP.
- Aucune lecture du ton : des documents datés, avec leur lien.

Contrat d'erreur
----------------
Ce client **ne lève jamais** : une panne rend `(None, raison)` et un
`logger.warning`. Rien n'est mis en cache sur une panne ni sur une page dont
aucune réunion ne se lit. Un flux en panne ne fait pas tomber la liste : il
est nommé dans `feed`.
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from typing import Any

import httpx
import lxml.html

from app.cache import Cache
from app.config import CACHE_TTL, FED_BASE_URL, FED_RATE_BURST, FED_RATE_LIMIT_PER_SEC
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

FED_LIMITER = RateLimiter(FED_RATE_LIMIT_PER_SEC, capacity=FED_RATE_BURST)

# Version du payload caché. Entre dans la clé.
FOMC_CACHE_VERSION = "v1"

CALENDAR_URL = FED_BASE_URL + "/monetarypolicy/fomccalendars.htm"
FEED_URL = FED_BASE_URL + "/feeds/press_monetary.xml"

# Conditions du site (`docs/sources/federalreserve-conditions-2026-11-18.md`) :
# domaine public, citer le Board ; aucun encadrement d'une page côté front.
CITATION = "Board of Governors of the Federal Reserve System"
TERMS_URL = FED_BASE_URL + "/disclaimer.htm"
TEXT_NOTE = (
    "Texte de la page de la Fed (bloc de l'article), espaces normalisés, servi "
    "tel quel en-tête compris (date, titre, heure de publication). Aucune "
    "lecture du ton."
)

# Formes de lien fixées par R63-0 §2 (aucune autre n'est lue).
RE_YEAR = re.compile(r"(\d{4}) FOMC Meetings")
RE_STATEMENT = re.compile(r"^/newsevents/pressreleases/monetary(\d{8})a\.htm$")
RE_MINUTES = re.compile(r"^/monetarypolicy/fomcminutes(\d{8})\.htm$")
RE_PRESSCONF = re.compile(r"^/monetarypolicy/fomcpresconf(\d{8})\.htm$")
RE_PROJ = re.compile(r"^/monetarypolicy/fomcprojtabl(\d{8})\.htm$")
RE_RELEASED = re.compile(r"Released ([A-Z][a-z]+) (\d{1,2}), (\d{4})")
# Titre exact des communiqués du FOMC dans le flux (4 sur 4 à R63-0).
FEED_STATEMENT_TITLE = "federal reserve issues fomc statement"
MEETING_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


# --------------------------------------------------------------- logique pure
def _path(url: str) -> str:
    for prefix in (FED_BASE_URL, FED_BASE_URL.replace("https://", "http://")):
        if url.startswith(prefix):
            return url[len(prefix):]
    return url


def _url(path: str | None) -> str | None:
    return FED_BASE_URL + path if path else None


def _iso8(d: str) -> str:
    return f"{d[:4]}-{d[4:6]}-{d[6:]}"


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


def parse_calendar(html: str) -> list[dict[str, Any]]:
    """Les réunions de la page, une entrée chacune, par les règles de R63-0 §2.

    `held` n'y est pas : il dépend du jour de la lecture, pas de la page, et se
    calcule au service (`build_meetings`).
    """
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
            hrefs = [_path(a.get("href", "")) for a in blk.xpath(".//a")]

            def first(rx: re.Pattern[str]) -> str | None:
                return next((h for h in hrefs if rx.match(h)), None)

            rel = RE_RELEASED.search(text)
            released = None
            if rel and rel.group(1).lower()[:3] in MONTHS:
                try:
                    released = date(int(rel.group(3)), MONTHS[rel.group(1).lower()[:3]], int(rel.group(2))).isoformat()
                except ValueError:
                    released = None
            end = _last_day(year, month, days)
            low = text.lower()
            out.append({
                "meeting_date": end.isoformat() if end else None,
                "year": year,
                "month": month,
                "days": days,
                "projections": "*" in days,
                "scheduled": not ("unscheduled" in low or "notation vote" in low),
                "statement_path": first(RE_STATEMENT),
                "minutes_path": first(RE_MINUTES),
                "minutes_released": released,
                "press_conference_path": first(RE_PRESSCONF),
                "projections_path": first(RE_PROJ),
            })
    return out


def parse_feed_statements(xml: str) -> list[dict[str, Any]]:
    """Les communiqués du FOMC du flux : titre exact ET lien de communiqué."""
    out = []
    for item in ET.fromstring(xml).iter("item"):
        title = " ".join((item.findtext("title") or "").split())
        path = _path((item.findtext("link") or "").strip())
        m = RE_STATEMENT.match(path)
        if m and title.lower() == FEED_STATEMENT_TITLE:
            out.append({"title": title, "path": path, "statement_date": _iso8(m.group(1)),
                        "pub_date": (item.findtext("pubDate") or "").strip() or None})
    return out


def extract_text(html: str) -> str | None:
    """Texte de `div#article`, espaces normalisés ; `None` si le bloc manque ou est vide."""
    nodes = lxml.html.fromstring(html).xpath('//div[@id="article"]')
    if not nodes:
        return None
    text = " ".join(nodes[0].text_content().split())
    return text or None


def build_meetings(calendar: dict[str, Any], feed: dict[str, Any], today: date) -> dict[str, Any]:
    """La liste servie : page lue, flux en témoin, `held` au jour du service.

    `calendar` = `{"read_at", "meetings"}` (caché) ; `feed` = `{"status",
    "read_at", "statements", "unavailable_reason"}`. Les réunions sortent de la
    plus récente à la plus ancienne ; une date illisible reste servie, en fin.
    """
    page_paths = {m["statement_path"] for m in calendar["meetings"] if m["statement_path"]}
    by_date = {m["meeting_date"]: m for m in calendar["meetings"] if m["meeting_date"]}
    from_feed: dict[str, dict[str, Any]] = {}
    feed_only = []
    for s in feed.get("statements") or []:
        if s["path"] in page_paths:
            continue
        m = by_date.get(s["statement_date"])
        if m is not None and m["statement_path"] is None:
            from_feed[s["statement_date"]] = s
        else:
            feed_only.append({"statement_date": s["statement_date"], "title": s["title"],
                              "statement_url": _url(s["path"]), "pub_date": s["pub_date"]})

    meetings = []
    for m in calendar["meetings"]:
        md = m["meeting_date"]
        fs = from_feed.get(md) if md else None
        st_path = m["statement_path"] or (fs["path"] if fs else None)
        meetings.append({
            "meeting_date": md,
            "year": m["year"],
            "month": m["month"],
            "days": m["days"],
            "projections": m["projections"],
            "scheduled": m["scheduled"],
            # Tenue = dernier jour antérieur au jour du service (R63-0 §2).
            "held": md is not None and date.fromisoformat(md) < today,
            "statement_url": _url(st_path),
            "statement_source": "calendar_page" if m["statement_path"] else ("feed" if fs else None),
            "minutes_url": _url(m["minutes_path"]),
            "minutes_released": m["minutes_released"],
            "press_conference_url": _url(m["press_conference_path"]),
            "projections_url": _url(m["projections_path"]),
        })
    meetings.sort(key=lambda x: (x["meeting_date"] is not None, x["meeting_date"] or ""), reverse=True)
    dated = [x for x in meetings if x["meeting_date"]]
    held = [x["meeting_date"] for x in dated if x["held"]]
    upcoming = [x["meeting_date"] for x in dated if not x["held"]]
    return {
        "count": len(meetings),
        "years": sorted({m["year"] for m in meetings}),
        "latest_held": max(held, default=None),
        "next_meeting": min(upcoming, default=None),
        "upcoming_count": len(upcoming),
        "undated_count": len(meetings) - len(dated),
        "meetings": meetings,
        "feed_only_statements": feed_only,
        "calendar_read_at": calendar["read_at"],
        "feed": {k: feed.get(k) for k in ("status", "read_at", "unavailable_reason")},
        "calendar_url": CALENDAR_URL,
        "feed_url": FEED_URL,
        "citation": CITATION,
        "terms_url": TERMS_URL,
    }


def document_reason(meeting: dict[str, Any], kind: str) -> str:
    """Pourquoi un document d'une réunion n'a pas de lien : jamais deviné, toujours nommé."""
    if not meeting["held"]:
        return "meeting_not_held_yet"
    # Les minutes paraissent 19 à 21 jours après la réunion (R63-0 §5).
    return "no_statement_link" if kind == "statement" else "minutes_not_released_yet"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------- client
class FomcClient:
    """Client async du site du Board.

    `limiter` est injectable uniquement pour les tests ; en production tout le
    monde partage `FED_LIMITER`.
    """

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or FED_LIMITER
        self.client = count_calls(httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0), follow_redirects=True), "fomc")

    async def close(self) -> None:
        await self.client.aclose()

    async def _get(self, url: str) -> tuple[str | None, str | None]:
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url)
        except httpx.TimeoutException as e:
            logger.warning("fed timeout: %s", type(e).__name__)
            return None, "fed_unreachable"
        except httpx.RequestError as e:
            logger.warning("fed erreur réseau: %s", type(e).__name__)
            return None, "fed_unreachable"
        if resp.status_code != 200:
            logger.warning("fed HTTP %s sur %s", resp.status_code, _path(url))
            return None, "fed_http_error"
        return resp.text, None

    async def _calendar(self) -> tuple[dict[str, Any] | None, str | None]:
        key = Cache.build_key("fomc", "calendar", FOMC_CACHE_VERSION)
        cached = await self.cache.get(key)
        if cached is not None:
            return cached, None
        html, reason = await self._get(CALENDAR_URL)
        if html is None:
            return None, reason
        try:
            meetings = parse_calendar(html)
        except Exception as e:  # HTML illisible : nommé, jamais une liste vide
            logger.warning("fed calendrier illisible: %s", type(e).__name__)
            meetings = []
        if not meetings:
            logger.warning("fed calendrier : aucune réunion lue")
            return None, "fed_calendar_unparsed"
        cached = {"read_at": _now(), "meetings": meetings}
        await self.cache.set(key, cached, CACHE_TTL["fomc_calendar"])
        return cached, None

    async def _feed(self) -> dict[str, Any]:
        key = Cache.build_key("fomc", "feed", FOMC_CACHE_VERSION)
        cached = await self.cache.get(key)
        if cached is not None:
            return cached
        xml, reason = await self._get(FEED_URL)
        if xml is None:
            return {"status": "unavailable", "read_at": None, "statements": None, "unavailable_reason": reason}
        try:
            statements = parse_feed_statements(xml)
        except ET.ParseError:
            logger.warning("fed flux illisible")
            return {"status": "unavailable", "read_at": None, "statements": None, "unavailable_reason": "fed_feed_unparsed"}
        feed = {"status": "ok", "read_at": _now(), "statements": statements, "unavailable_reason": None}
        await self.cache.set(key, feed, CACHE_TTL["fomc_feed"])
        return feed

    async def get_meetings(self, today: date) -> tuple[dict[str, Any] | None, str | None]:
        calendar, reason = await self._calendar()
        if calendar is None:
            return None, reason
        return build_meetings(calendar, await self._feed(), today), None

    async def _document(self, url: str) -> tuple[str | None, str | None]:
        key = Cache.build_key("fomc", "document", FOMC_CACHE_VERSION, _path(url))
        cached = await self.cache.get(key)
        if cached is not None:
            return cached["text"], None
        html, reason = await self._get(url)
        if html is None:
            return None, reason
        text = extract_text(html)
        if text is None:
            logger.warning("fed document sans bloc d'article: %s", _path(url))
            return None, "article_block_missing"
        await self.cache.set(key, {"text": text}, CACHE_TTL["fomc_document"])
        return text, None

    async def get_documents(self, meeting_date: str, today: date) -> tuple[dict[str, Any] | None, str | None]:
        """Communiqué et minutes d'UNE réunion, désignée par son dernier jour.

        `(None, "no_meeting_on_calendar")` si la page ne porte aucune réunion à
        cette date ; la liste en panne rend sa propre raison.
        """
        listing, reason = await self.get_meetings(today)
        if listing is None:
            return None, reason
        meeting = next((m for m in listing["meetings"] if m["meeting_date"] == meeting_date), None)
        if meeting is None:
            return None, "no_meeting_on_calendar"
        docs: dict[str, Any] = {}
        for kind in ("statement", "minutes"):
            url = meeting[f"{kind}_url"]
            block: dict[str, Any] = {"url": url, "text": None, "chars": None, "unavailable_reason": None}
            if kind == "statement":
                block["source"] = meeting["statement_source"]
            else:
                block["released"] = meeting["minutes_released"]
            if url is None:
                block["unavailable_reason"] = document_reason(meeting, kind)
            else:
                text, why = await self._document(url)
                block.update(text=text, chars=len(text) if text else None, unavailable_reason=why)
            docs[kind] = block
        return {
            "meeting": meeting,
            "statement": docs["statement"],
            "minutes": docs["minutes"],
            "text_note": TEXT_NOTE,
            "calendar_read_at": listing["calendar_read_at"],
            "citation": CITATION,
            "terms_url": TERMS_URL,
        }, None
