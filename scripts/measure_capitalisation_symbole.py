"""D108 — quel symbole d'un émetteur porte sa capitalisation.

    python -m scripts.measure_capitalisation_symbole --fetch   # lit la SEC, fige
    python -m scripts.measure_capitalisation_symbole           # relit le gel
    python -m scripts.measure_capitalisation_symbole \
        --inities mesures/form345-2025q4.zip mesures/form345-2026q1.zip \
        --panel-neuf mesures/form345-2024q4.zip mesures/form345-2025q1.zip \
                     mesures/form345-2025q2.zip mesures/form345-2025q3.zip \
        --tickers mesures/company_tickers_exchange.json        # C5, puis C6 (§4-5)

Protocole, règles R1 à R8 et critères C0 à C4 :
`docs/phase0/capitalisation-symbole.md` §2, poussés avant la lecture.

`--fetch` lit `company_tickers.json`, `company_tickers_exchange.json`, puis par
CIK à plusieurs symboles `submissions` et la page de garde de son dernier
dépôt balisé ; le contact du poste est lu dans l'environnement, jamais
imprimé. Une source qui ne répond pas après deux reprises : sortie 3, rien
d'écrit. Le gel (`docs/phase0/capitalisation-symbole-gel.json`) ne garde que
ce que l'analyse lit : symboles, ordres, couples (symbole, intitulé).
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.routing import is_us_ticker  # noqa: E402
from app.services import discovery_metrics as dm  # noqa: E402

GEL = Path("docs/phase0/capitalisation-symbole-gel.json")
OUT = Path("docs/phase0/capitalisation-symbole.json")
LISTED = {"Nasdaq", "NYSE", "CBOE"}
FORMS = ("8-K", "10-Q", "10-K")
CANDIDATES = 4
WITNESSES = ("PRU", "CRBG", "HTGC", "KMPR", "DCOM", "AOMR")
PAUSE = 0.2  # 5 requêtes par seconde, la moitié du plafond de la SEC
RETRIES = 2

COMMON = re.compile(r"\b(common|ordinary)\b|beneficial interest|limited partner", re.I)
OTHER = re.compile(
    r"\b(preferred|preference|notes?|debentures?|bonds?|warrants?|rights?|subordinated|senior)\b"
    r"|\bdue\s+\d{4}\b|each consisting|\d\s*%|percent",
    re.I,
)


class NetworkDown(RuntimeError):
    """Une source n'a pas répondu après les reprises : on n'écrit rien."""


def _agent() -> str:
    agent = os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")
    if not agent:
        raise NetworkDown("aucun contact SEC dans l'environnement")
    return agent


def _get(url: str, *, missing_ok: bool = False) -> bytes | None:
    last = ""
    for attempt in range(RETRIES + 1):
        time.sleep(PAUSE)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _agent()})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and missing_ok:
                return None
            last = f"HTTP {exc.code}"
        except Exception as exc:  # noqa: BLE001 - relu, puis sortie 3
            last = type(exc).__name__
        time.sleep(3.0 * (attempt + 1))
    raise NetworkDown(f"{url}: {last}")


def is_common_title(title: str | None) -> bool:
    text = title or ""
    return bool(COMMON.search(text)) and not OTHER.search(text)


def _attr(tag: str, name: str) -> str | None:
    found = re.search(rf'\b{name}\s*=\s*"([^"]*)"', tag, re.I)
    return found.group(1) if found else None


def cover_pairs(document: str) -> list[list[str | None]]:
    """Couples (symbole, intitulé) de la page de garde, appariés par contexte."""
    symbols: dict[str, list[str]] = {}
    titles: dict[str, str] = {}
    for match in re.finditer(r"<ix:nonNumeric\b([^>]*)>(.*?)</ix:nonNumeric>", document, re.I | re.S):
        attrs, body = match.group(1), match.group(2)
        name = (_attr(attrs, "name") or "").lower()
        context = _attr(attrs, "contextRef") or ""
        text = html.unescape(re.sub(r"<[^>]+>", " ", body))
        text = re.sub(r"\s+", " ", text).strip()
        if name == "dei:tradingsymbol":
            for token in re.findall(r"[A-Za-z0-9.\-]+", text):
                symbols.setdefault(context, []).append(token.upper().replace(".", "-"))
        elif name == "dei:security12btitle":
            titles.setdefault(context, text)
    return [[s, titles.get(c)] for c, items in symbols.items() for s in items]


def fetch() -> dict:
    order = json.loads(_get("https://www.sec.gov/files/company_tickers.json"))
    listing = json.loads(_get("https://www.sec.gov/files/company_tickers_exchange.json"))
    rank: dict[str, int] = {}
    for position, row in enumerate(order.values()):
        rank.setdefault(str(row["ticker"]).upper(), position)
    by_cik: dict[int, list[str]] = {}
    for cik, _name, ticker, exchange in listing["data"]:
        symbol = str(ticker or "").upper()
        if exchange in LISTED and is_us_ticker(symbol):
            by_cik.setdefault(int(cik), []).append(symbol)
    several = {c: sorted(set(s)) for c, s in by_cik.items() if len(set(s)) > 1}
    issuers = []
    for count, (cik, symbols) in enumerate(sorted(several.items()), 1):
        raw = _get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", missing_ok=True)
        sub = json.loads(raw) if raw else {}
        recent = (sub.get("filings") or {}).get("recent") or {}
        rows = list(zip(
            recent.get("form") or [], recent.get("accessionNumber") or [],
            recent.get("primaryDocument") or [], recent.get("filingDate") or [],
        ))
        cover, used = [], None
        tried = 0
        for form, accession, document, filed in rows:
            if form not in FORMS or not str(document).lower().endswith((".htm", ".html")):
                continue
            tried += 1
            url = (
                f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                f"{accession.replace('-', '')}/{document}"
            )
            body = _get(url, missing_ok=True)
            pairs = cover_pairs(body.decode("utf-8", "replace")) if body else []
            if pairs:
                cover, used = pairs, {"form": form, "filed": filed, "accession": accession}
                break
            if tried >= CANDIDATES:
                break
        issuers.append({
            "cik": cik,
            "symbols": symbols,
            "order_rank": {s: rank.get(s) for s in symbols},
            "submissions_tickers": [str(t).upper() for t in sub.get("tickers") or []],
            "cover": cover,
            "cover_filing": used,
            "documents_read": tried,
        })
        if count % 50 == 0:
            print(f"{count}/{len(several)}", file=sys.stderr, flush=True)
    return {
        "read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "population": {"cik_listed": len(by_cik), "cik_several": len(several)},
        "issuers": issuers,
    }


def _first(symbols: list[str], key) -> str | None:
    ranked = [s for s in symbols if key(s) is not None]
    return min(ranked, key=lambda s: (key(s), s)) if ranked else None


def choices(issuer: dict) -> dict[str, str | None]:
    symbols = issuer["symbols"]
    rank = issuer["order_rank"]
    sub = issuer["submissions_tickers"]
    kept = [s for s in symbols if not dm._other_paper_symbol(s, symbols)] or symbols
    r1 = next(iter(dm.primary_tickers([(s, 0) for s in symbols])))
    return {
        "R1": r1,
        "R4": _first(symbols, rank.get),
        "R6": _first(symbols, lambda s: sub.index(s) if s in sub else None),
        "R7": next(iter(dm.primary_tickers([(s, 0) for s in kept]))),
        "R8": _first(kept, rank.get),
    }


def analyse(gel: dict) -> dict:
    issuers = gel["issuers"]
    rules = ("R1", "R4", "R6", "R7", "R8")
    established, unknown = [], []
    for issuer in issuers:
        titles: dict[str, list[str | None]] = {}
        for symbol, title in issuer["cover"]:
            titles.setdefault(symbol, []).append(title)
        common = sorted(
            s for s in issuer["symbols"] if any(is_common_title(t) for t in titles.get(s, []))
        )
        row = {
            "cik": issuer["cik"],
            "symbols": issuer["symbols"],
            "A": common,
            "titles": {s: titles.get(s) for s in issuer["symbols"]},
            "choices": choices(issuer),
        }
        (established if common else unknown).append(row)
    witness_rows = {
        w: next((r for r in established + unknown if w in r["symbols"]), None) for w in WITNESSES
    }
    per_rule = {}
    for rule in rules:
        wrong = [r for r in established if r["choices"][rule] not in r["A"]]
        none = [r for r in established if r["choices"][rule] is None]
        share = 1 - len(wrong) / len(established) if established else None
        witnesses = {
            w: (row["choices"][rule] == w) if row else "absent" for w, row in witness_rows.items()
        }
        per_rule[rule] = {
            "dans_A": len(established) - len(wrong),
            "sur": len(established),
            "part": round(share, 4) if share is not None else None,
            "sans_choix": len(none),
            "temoins": witnesses,
            "C1": bool(
                share is not None and share >= 0.99
                and all(v is not False for v in witnesses.values())
            ),
            "hors_A": [
                {"cik": r["cik"], "choix": r["choices"][rule], "A": r["A"], "titres": r["titles"]}
                for r in wrong
            ],
            "ecarts_a_R1_sans_verite": sum(
                1 for r in unknown if r["choices"][rule] != r["choices"]["R1"]
            ),
        }
    total = len(issuers)
    domestic = [i for i in issuers if i["documents_read"] > 0]
    found = {r["cik"] for r in established}
    domestic_found = sum(1 for i in domestic if i["cik"] in found)
    return {
        "read_at": gel["read_at"],
        "population": gel["population"],
        "C0": {
            "etablie": len(established),
            "sur": total,
            "part": round(len(established) / total, 4) if total else None,
            "passe": bool(total and len(established) / total >= 0.85),
        },
        # §4, amendement écrit après la première lecture.
        "C0_prime": {
            "etablie": domestic_found,
            "sur": len(domestic),
            "part": round(domestic_found / len(domestic), 4) if domestic else None,
            "passe": bool(domestic and domestic_found / len(domestic) >= 0.85),
        },
        "regles": per_rule,
        "sans_verite": [
            {"cik": r["cik"], "symbols": r["symbols"], "titres": r["titles"]} for r in unknown
        ],
        "documents_lus": sum(i["documents_read"] for i in issuers),
    }


def common_set(issuer: dict) -> set[str]:
    """`A` du protocole : les symboles du CIK titrés comme une action."""
    return {
        s for s, title in issuer["cover"] if s in issuer["symbols"] and is_common_title(title)
    }


def insider_witness(
    gel: dict, zips: list[str], tickers: str, *, both_common: bool = False
) -> dict:
    """C5 (§4) : R4 et R1 contre R3 de D107, les symboles que les initiés déclarent.

    R3 se rejoue par les fonctions de `measure_symbole_inities`, sur son propre
    périmètre approché ; seuls comptent les CIK que le gel couvre et dont le
    choix de R3 est un de leurs symboles ici.
    """
    import io
    import zipfile

    from scripts import measure_symbole_inities as msi
    from scripts import refresh_discovery_metrics as rdm

    listing = json.load(open(tickers, encoding="utf-8"))["data"]
    by_cik: dict[int, list[str]] = {}
    for cik, _name, ticker, exchange in listing:
        if exchange in msi.LISTED:
            by_cik.setdefault(int(cik), []).append(str(ticker).upper())
    issuers = {i["cik"]: i for i in gel["issuers"]}
    out = {}
    for path in zips:
        payload = open(path, "rb").read()
        aggregates, _window = rdm.read_form345(payload)
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            declared = msi.declared_counts(zf)
        compared, disagree = 0, {"R4": [], "R1": []}
        for cik in aggregates:
            symbols = sorted(by_cik.get(cik, []))
            if len(symbols) < 2 or cik not in issuers:
                continue
            witness = msi.r3(symbols, declared.get(cik, []))
            issuer = issuers[cik]
            if witness is None or witness not in issuer["symbols"]:
                continue
            compared += 1
            picked = choices(issuer)
            common = common_set(issuer)
            for rule in ("R4", "R1"):
                # C6 (§5) : deux actions ordinaires du même CIK s'accordent.
                if both_common and {picked[rule], witness} <= common:
                    continue
                if picked[rule] != witness:
                    disagree[rule].append({"cik": cik, "r3": witness, rule: picked[rule]})
        out[Path(path).name] = {
            "compares": compared,
            "accord_R4": compared - len(disagree["R4"]),
            "accord_R1": compared - len(disagree["R1"]),
            "part_R4": round(1 - len(disagree["R4"]) / compared, 4) if compared else None,
            "desaccords": disagree,
        }
    out["passe"] = all(
        v["part_R4"] is not None and v["part_R4"] >= 0.97
        for k, v in out.items() if k != "passe"
    )
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--inities", nargs="*", default=[], help="jeux Form 345 (C5)")
    parser.add_argument("--panel-neuf", nargs="*", default=[], help="jeux Form 345 (C6)")
    parser.add_argument("--tickers", help="company_tickers_exchange.json de D107 (C5, C6)")
    args = parser.parse_args()
    if args.fetch:
        try:
            gel = fetch()
        except NetworkDown as exc:
            print(f"source muette : {exc}", file=sys.stderr)
            return 3
        GEL.write_text(json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    try:
        gel = json.loads(GEL.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"gel illisible : {type(exc).__name__}", file=sys.stderr)
        return 3
    report = analyse(gel)
    if args.inities and args.tickers:
        try:
            report["C5"] = insider_witness(gel, args.inities, args.tickers)
            if args.panel_neuf:
                report["C6"] = insider_witness(
                    gel, args.panel_neuf, args.tickers, both_common=True
                )
        except (OSError, KeyError, ValueError) as exc:
            print(f"jeu d'initiés illisible : {type(exc).__name__}", file=sys.stderr)
            return 3
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    summary = {
        "C0": report["C0"],
        "C0_prime": report["C0_prime"],
        "C5": report.get("C5"),
        "C6": report.get("C6"),
        "regles": {
            k: {x: v[x] for x in ("dans_A", "sur", "part", "sans_choix", "temoins", "C1")}
            for k, v in report["regles"].items()
        },
    }
    print(json.dumps(summary, ensure_ascii=True, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
