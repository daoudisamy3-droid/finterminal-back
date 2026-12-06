"""D109 — un symbole qui n'est pas une action reçoit-il une capitalisation ?

    python -m scripts.measure_capitalisation_intitule --fetch   # lit SEC + Nasdaq, fige
    python -m scripts.measure_capitalisation_intitule           # relit le gel

Protocole, règles N et T, critères C0 à C4 :
`docs/phase0/capitalisation-intitule.md` §2, poussé avant la lecture
(`495d4a1`).

`--fetch` lit `company_tickers.json`, `company_tickers_exchange.json`,
l'annuaire `nasdaqtraded.txt` de Nasdaq Trader, puis les quatre jeux mensuels
« Financial Statement and Notes » (`sub.tsv`, `txt.tsv`), téléchargés dans
`mesures/fsn/` (hors du dépôt). Le contact SEC est lu dans l'environnement,
jamais imprimé. Une source qui ne répond pas après deux reprises : sortie 3,
rien d'écrit. Le gel (`docs/phase0/capitalisation-intitule-gel.json`) ne
garde que ce que l'analyse lit, pour les seuls symboles retenus.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.routing import is_us_ticker  # noqa: E402
from app.services import discovery_metrics as dm  # noqa: E402
from scripts.measure_capitalisation_symbole import COMMON, OTHER  # noqa: E402

GEL = Path("docs/phase0/capitalisation-intitule-gel.json")
OUT = Path("docs/phase0/capitalisation-intitule.json")
CACHE = Path("mesures/fsn")
LISTED = {"Nasdaq", "NYSE", "CBOE"}
MONTHS = ("2026_08", "2026_09", "2026_10", "2026_11")
FSN = "https://www.sec.gov/files/dera/data/financial-statement-notes-data-sets/{month}_notes.zip"
NASDAQ = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt"
WITNESSES = ("CHSCP", "CHSCL", "CHSCM", "CHSCN", "CHSCO", "ENJ", "ENO")
PAUSE = 0.2
RETRIES = 2

C0_MIN = 0.85
C1_MAX = 0.005
C2_MIN = 0.90
T_MAX_BYTES = 1.5e9
T_MAX_SECONDS = 600


class NetworkDown(RuntimeError):
    """Une source n'a pas répondu après les reprises : on n'écrit rien."""


def _agent(url: str) -> str:
    if "sec.gov" not in url:
        return "finterminal-phase0"
    agent = os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")
    if not agent:
        raise NetworkDown("aucun contact SEC dans l'environnement")
    return agent


def _get(url: str, target: Path | None = None) -> bytes | None:
    last = ""
    for attempt in range(RETRIES + 1):
        time.sleep(PAUSE)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _agent(url)})
            with urllib.request.urlopen(req, timeout=120) as resp:
                if target is None:
                    return resp.read()
                partial = target.with_suffix(".part")
                with partial.open("wb") as fh:
                    while chunk := resp.read(1 << 20):
                        fh.write(chunk)
                partial.replace(target)
                return None
        except urllib.error.HTTPError as exc:
            last = f"HTTP {exc.code}"
        except Exception as exc:  # noqa: BLE001 - relu, puis sortie 3
            last = type(exc).__name__
        time.sleep(3.0 * (attempt + 1))
    raise NetworkDown(f"{url}: {last}")


def classify(title: str | None) -> str | None:
    """`other`, `common` ou `None` (non rangé) — expressions de D108-0."""
    text = title or ""
    if OTHER.search(text):
        return "other"
    if COMMON.search(text):
        return "common"
    return None


def truth_of(titles: list[str]) -> str | None:
    """Action si l'un des intitulés du symbole en est une (ensemble `A` de D108-0)."""
    ranks = {classify(t) for t in titles}
    if "common" in ranks:
        return "common"
    if "other" in ranks:
        return "other"
    return None


def _tokens(value: str) -> list[str]:
    """Les symboles d'un fait `TradingSymbol`, séparés par virgule ou
    point-virgule. Un symbole à espaces ou à barre (`EFC PR B`, `VNO/PM`) reste
    UN symbole, qui ne passe pas `is_us_ticker` : découpé (§4), il nommait `B`
    (Barrick) ou `PM` (Philip Morris) comme la préférence d'un autre émetteur."""
    out = []
    for part in re.split(r"[,;]", value or ""):
        symbol = part.strip().upper().replace(".", "-")
        if re.fullmatch(r"[A-Z0-9-]+", symbol):
            out.append(symbol)
    return out


def _rows(zf: zipfile.ZipFile, name: str):
    with zf.open(name) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
        header = text.readline().rstrip("\r\n").split("\t")
        for line in text:
            yield header, line


def read_month(path: Path, owner: dict[str, int]) -> tuple[dict, dict]:
    """`{adsh: (cik, form, filed)}` et `{symbole: (filed, adsh, intitulés)}` d'un mois.

    `owner` : le CIK de chaque symbole du périmètre. Un symbole n'est lu que
    sur un dépôt où son émetteur dépose, seul ou comme co-déposant (`aciks`
    de `sub.tsv` : les filiales d'Entergy déposent avec leur mère, la colonne
    `coreg` y est vide) : la page de garde d'une filiale de crédit nommait
    sinon `CAT` ou `GM` sur ses propres obligations (§4)."""
    subs: dict[str, tuple[int, str, str]] = {}
    filers: dict[str, set[int]] = {}
    with zipfile.ZipFile(path) as zf:
        reader = csv.DictReader(
            io.TextIOWrapper(zf.open("sub.tsv"), encoding="utf-8", errors="replace"),
            delimiter="\t", quoting=csv.QUOTE_NONE,
        )
        for row in reader:
            subs[row["adsh"]] = (int(row["cik"]), row["form"], row["filed"])
            filers[row["adsh"]] = {int(row["cik"])} | {
                int(c) for c in re.findall(r"\d+", row.get("aciks") or "")
            }
        symbols: dict[tuple[str, str, str], list[str]] = {}
        titles: dict[tuple[str, str, str], str] = {}
        index: dict[str, int] | None = None
        for header, line in _rows(zf, "txt.tsv"):
            if "TradingSymbol" not in line and "Security12bTitle" not in line:
                continue
            if index is None:
                index = {name: i for i, name in enumerate(header)}
            cells = line.rstrip("\r\n").split("\t")
            if len(cells) < len(header):
                continue
            tag = cells[index["tag"]]
            key = (cells[index["adsh"]], cells[index["dimh"]], cells[index["coreg"]])
            value = cells[index["value"]]
            if tag == "TradingSymbol":
                symbols.setdefault(key, []).extend(_tokens(value))
            elif tag == "Security12bTitle":
                titles.setdefault(key, value.strip())
    # Un symbole peut être nommé sur PLUSIEURS lignes d'une même page de garde
    # (`MSFT` sur son action et sur ses obligations) : tous ses intitulés du
    # dépôt le plus récent sont gardés, comme l'ensemble `A` de D108-0. En
    # garder un seul (§3) rangeait MSFT, IBM ou BAC en « autre papier ».
    named: dict[str, tuple[str, str, list[str]]] = {}
    for key, found in symbols.items():
        adsh = key[0]
        filed = subs.get(adsh, (0, "", ""))[2]
        title = titles.get(key)
        registrants = filers.get(adsh, set())
        for symbol in found:
            if owner.get(symbol) not in registrants:
                continue
            current = named.get(symbol)
            if current is None or filed > current[0]:
                named[symbol] = (filed, adsh, [])
                current = named[symbol]
            if current[1] == adsh and title is not None and title not in current[2]:
                current[2].append(title)
    return subs, named


def read_nasdaq(raw: bytes) -> dict[str, str]:
    lines = raw.decode("utf-8", "replace").splitlines()
    header = lines[0].split("|")
    out: dict[str, str] = {}
    for line in lines[1:]:
        cells = line.split("|")
        if len(cells) != len(header):
            continue
        row = dict(zip(header, cells))
        if row.get("Test Issue") == "Y":
            continue
        out.setdefault(row["Symbol"].strip().upper(), row["Security Name"].strip())
    return out


def fetch() -> dict:
    order = json.loads(_get("https://www.sec.gov/files/company_tickers.json"))
    listing = json.loads(_get("https://www.sec.gov/files/company_tickers_exchange.json"))
    nasdaq_raw = _get(NASDAQ)
    rank: dict[str, int] = {}
    for position, row in enumerate(order.values()):
        rank.setdefault(str(row["ticker"]).upper(), position)
    scope = sorted({
        (str(ticker or "").upper(), int(cik))
        for cik, _name, ticker, exchange in listing["data"]
        if exchange in LISTED and is_us_ticker(str(ticker or "").upper())
    })
    primary, undetermined = dm.listed_first_tickers(scope, rank)
    siblings: dict[int, int] = {}
    for _symbol, cik in scope:
        siblings[cik] = siblings.get(cik, 0) + 1

    CACHE.mkdir(parents=True, exist_ok=True)
    downloaded = 0
    for month in MONTHS:
        target = CACHE / f"{month}_notes.zip"
        if not target.exists():
            _get(FSN.format(month=month), target)
        downloaded += target.stat().st_size
    started = time.monotonic()
    filers: dict[int, set[str]] = {}
    named: dict[str, tuple[str, str, str | None]] = {}
    forms_by_adsh: dict[str, str] = {}
    for month in MONTHS:
        subs, found = read_month(CACHE / f"{month}_notes.zip", dict(scope))
        for adsh, (cik, form, _filed) in subs.items():
            filers.setdefault(cik, set()).add(form)
            forms_by_adsh[adsh] = form
        for symbol, item in found.items():
            if symbol not in named or item[0] > named[symbol][0]:
                named[symbol] = item
        print(f"{month}: {len(subs)} depots, {len(found)} symboles", file=sys.stderr, flush=True)
    seconds = time.monotonic() - started

    nasdaq = read_nasdaq(nasdaq_raw)
    rows = []
    for symbol, cik in scope:
        if symbol not in primary:
            continue
        truth = named.get(symbol)
        rows.append({
            "symbol": symbol,
            "cik": cik,
            "siblings": siblings[cik],
            "periodic_filer": any(f.startswith(("10-K", "10-Q")) for f in filers.get(cik, ())),
            "cover_titles": truth[2] if truth else [],
            "cover_filing": (
                {"filed": truth[0], "adsh": truth[1], "form": forms_by_adsh.get(truth[1])}
                if truth else None
            ),
            "nasdaq_name": nasdaq.get(symbol),
        })
    return {
        "read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sources": {
            "fsn_months": list(MONTHS),
            "nasdaqtraded_bytes": len(nasdaq_raw),
            "nasdaqtraded_symbols": len(nasdaq),
        },
        "population": {
            "symbols_listed": len(scope),
            "cik_listed": len(siblings),
            "chosen": len(rows),
            "cik_undetermined": len(undetermined),
        },
        "cost_T": {"bytes": downloaded, "read_seconds": round(seconds, 1)},
        "rows": rows,
    }


def analyse(gel: dict) -> dict:
    population = [
        r for r in gel["rows"] if r["periodic_filer"] or r["cover_titles"]
    ]
    truth = {r["symbol"]: truth_of(r["cover_titles"]) for r in population}
    flagged = {r["symbol"] for r in population if classify(r["nasdaq_name"]) == "other"}
    common = [r for r in population if truth[r["symbol"]] == "common"]
    other = [r for r in population if truth[r["symbol"]] == "other"]
    established = len(common) + len(other)

    def brief(r: dict) -> dict:
        return {
            "symbol": r["symbol"], "cik": r["cik"], "siblings": r["siblings"],
            "cover_titles": r["cover_titles"], "nasdaq_name": r["nasdaq_name"],
        }

    wrongly = [brief(r) for r in common if r["symbol"] in flagged]
    seen = [r for r in other if r["symbol"] in flagged]
    missed = [brief(r) for r in other if r["symbol"] not in flagged]
    present = [w for w in WITNESSES if w in truth]
    witnesses = {w: (w in flagged) for w in present}

    c0 = established / len(population) if population else 0.0
    c1 = len(wrongly) / len(common) if common else 0.0
    c2 = len(seen) / len(other) if other else 1.0
    cost = gel["cost_T"]
    verdict = {
        "C0": {"value": round(c0, 4), "threshold": C0_MIN, "pass": c0 >= C0_MIN},
        "C1": {"value": round(c1, 4), "threshold": C1_MAX, "pass": c1 <= C1_MAX},
        "C2": {
            "value": round(c2, 4), "threshold": C2_MIN,
            "witnesses": witnesses,
            "pass": c2 >= C2_MIN and all(witnesses.values()),
        },
        "T_cost": {
            **cost,
            "pass": cost["bytes"] < T_MAX_BYTES and cost["read_seconds"] < T_MAX_SECONDS,
        },
    }
    if not verdict["C0"]["pass"]:
        retained = None
    elif verdict["C1"]["pass"] and verdict["C2"]["pass"]:
        retained = "N"
    elif verdict["T_cost"]["pass"]:
        retained = "T"
    else:
        retained = None
    unranked = [
        brief(r) for r in population
        if truth[r["symbol"]] is None and r["cover_titles"]
    ]
    return {
        "read_at": gel["read_at"],
        "population": {
            **gel["population"],
            "P": len(population),
            "established": established,
            "truth_common": len(common),
            "truth_other": len(other),
            "truth_other_single_symbol": sum(1 for r in other if r["siblings"] == 1),
            "no_cover_title": sum(1 for r in population if not r["cover_titles"]),
            "cover_title_unranked": len(unranked),
            "nasdaq_flagged": len(flagged),
            "nasdaq_flagged_outside_truth": sorted(
                r["symbol"] for r in population
                if r["symbol"] in flagged and truth[r["symbol"]] is None
            ),
        },
        "criteria": verdict,
        "retained": retained,
        "truth_other": [brief(r) for r in other],
        "C1_wrongly_flagged": wrongly,
        "C2_missed": missed,
        "unranked_titles": unranked,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        try:
            gel = fetch()
        except NetworkDown as exc:
            print(f"source muette : {exc}", file=sys.stderr)
            return 3
        # Une ligne par symbole, compacte : le gel en garde 6 009.
        rows = gel.pop("rows")
        head = json.dumps(gel, ensure_ascii=False, indent=1)[:-2]
        body = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows)
        GEL.write_text(f'{head},\n "rows": [\n{body}\n]\n}}\n', encoding="utf-8")
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    result = analyse(gel)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    crit = result["criteria"]
    print(
        "P={P} etablie={established} C0={c0} C1={c1} C2={c2} T={t} retenue={r}".format(
            P=result["population"]["P"], established=result["population"]["established"],
            c0=crit["C0"]["pass"], c1=crit["C1"]["pass"], c2=crit["C2"]["pass"],
            t=crit["T_cost"]["pass"], r=result["retained"],
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
