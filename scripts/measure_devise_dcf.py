"""Phase 0 du chantier « devise du DCF » — les six sondes, rejouables.

    python -m scripts.measure_devise_dcf m1          --out <f> [--json <f>]
    python -m scripts.measure_devise_dcf m1b         --out <f>
    python -m scripts.measure_devise_dcf m2          --out <f>
    python -m scripts.measure_devise_dcf m4          --out <f> [--json <f>]
    python -m scripts.measure_devise_dcf m4-fenetres --out <f> [--json <f>]
    python -m scripts.measure_devise_dcf m5          --out <f> [--json <f>]
    python -m scripts.measure_devise_dcf m6          --out <f>
    python -m scripts.measure_devise_dcf all         --out <f> [--json <f>]

**LECTURE SEULE.** Aucun `INSERT`, aucun `UPDATE`, aucun `create_all`, aucune
écriture dans le dépôt. Les sous-mesures offline lisent les fixtures
versionnées, les sous-mesures réseau n'interrogent que des flux publics sans
clé (BCE SDMX `EXR`, Yahoo via `yfinance`).

Les mesures rejouées sont celles de `docs/phase0/devise-dcf.md` ; la décision
qu'elles justifient est dans `docs/devise-dcf.md` ; le mode d'emploi
sous-mesure par sous-mesure est dans `docs/phase0/devise-dcf-sondes.md`.

**Il existe parce qu'un chiffre publié doit pouvoir être refait.** Les six
mesures de `docs/phase0/devise-dcf.md` ont d'abord été écrites dans six sondes
de scratchpad, qui ne survivent pas à la session — une règle déjà payée
plusieurs fois sur ce projet. Ceci en est le producteur, et la LOGIQUE DE
MESURE y est celle des sondes, consolidée et non réécrite.

Six sous-mesures nommées comme dans le rapport, plus une septième :

`m1`   — l'ampleur. 91 symboles NOMMÉS (aucun tirage), lit exactement les deux
         champs que le dépôt lit — `info["currency"]` (ce que
         `valuation.load_market` sert en `quote_currency`) et
         `info["financialCurrency"]` (ce que `yf_fundamentals` sert en
         `reporting_currency`) — et classe la relation avec la fonction du
         dépôt, `yf_fundamentals.currency_basis`, sans la réécrire.
         **~91 appels Yahoo**, pause de 0,25 s entre deux.

`m1b`  — le périmètre réel. Sur les companyfacts que le dépôt porte, la devise
         de présentation retenue, la FORME du rapport annuel qui porte le
         nombre d'actions, et le verrou ADR de `dcf.share_count`. Offline.

`m2`   — la stabilité dans le temps. Devise dominante exercice par exercice sur
         les 14 companyfacts de `tests/fixtures/xbrl/` — l'information que le
         payload servi ne porte PAS. Offline.

`m4`   — la capacité de la source. Flux BCE SDMX `EXR` en réseau réel, par le
         même chemin qu'`app/services/ecb.py` (même base d'URL, même header
         `Accept`, son `_parse_history` recopié) : fréquences `D`/`M`/`A` sur
         20 devises, la clé `.A` comparée à la moyenne arithmétique des fixings
         de l'année civile, profondeur du quotidien, trous de jours de semaine,
         et les deux jambes EUR d'une paire dérivée. **~66 appels BCE**, dont
         deux très lourds (l'historique complet USD et GBP).

`m4-fenetres` — la limite de fenêtre, seule sous-mesure qui n'était pas dans
         une sonde : le rapport l'a mesurée « en une ligne de `python -u -c` »
         dont la trace a disparu. Elle est **reconstituée** depuis les bornes
         que le rapport nomme (§M4 e). **6 appels BCE, dont un qui DOIT
         échouer** — c'est la mesure.

`m5`   — ce que l'arbitrage coûte. Le témoin Diageo (deux exercices publiés
         dans les DEUX devises : le taux implicite de l'émetteur est un
         témoin, pas une hypothèse) puis RIO sur onze exercices clos. La série
         quotidienne est chargée **en fenêtres de 3 ans** : ce découpage est
         mesuré, pas stylistique (voir `m4-fenetres`). **~10 appels BCE.**

`m6`   — où le taux s'appliquerait. Rejoue `dcf.build_cost_of_capital` +
         `dcf.build_dcf` sur les fixtures RÉELLES par le même chemin que
         `tests/test_dcf.py`, et imprime pour chaque grandeur sa valeur, son
         statut, sa raison et le champ de devise qui l'accompagne — ou son
         absence. Offline. **Lit `app/services/dcf.py` tel qu'il est** : ses
         chiffres suivent le code, et bougent quand le code bouge.

**Ce dont chaque sous-mesure a besoin** : aucune ne demande de base de données,
aucune ne demande de clé d'API. `m1` demande le réseau Yahoo ; `m4`,
`m4-fenetres` et `m5` demandent le réseau BCE ; `m1b`, `m2` et `m6` ne
demandent que le dépôt. Le détail, et ce qui ne tourne donc PAS sur un poste
sans réseau, est dans `docs/phase0/devise-dcf-sondes.md`.

**Toute la trace va dans un fichier UTF-8** (`--out`), jamais dans un `print` :
la console Windows est en cp1252 et un nom d'émetteur hors cp1252 lèverait
`UnicodeEncodeError` au milieu d'un run, c'est-à-dire entre la mesure et sa
lecture. Seul l'avancement, en ASCII, part dans le journal. `--json` dépose en
plus la mesure structurée — l'équivalent des `m1_panel_currency.json`,
`m4_m5_ecb.json` et `m5_deo_rio.json` des sondes.

**Les 504 de la BCE disent la CHARGE, pas l'absence.** Appeler le flux 60 fois
en rafale en provoque ; le dépôt consomme `EXR.D.BRL.EUR.SP00.A` en production
(`docs/b3-market-cap.md:218`). Un `504` sur une devise n'infirme donc aucune
couverture, et le script les rend tels quels sans jamais les retenter en
silence. Le seul refus mesuré est l'inverse : un `200` dont la dernière
observation est vieille (TWD, arrêtée au 2020-10-30).
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any, TextIO

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import httpx  # noqa: E402

logger = logging.getLogger("measure_devise_dcf")

FIX = REPO / "tests" / "fixtures"

# ---------------------------------------------------------------------------
# Le transport BCE, commun à m4, m4-fenetres et m5 — c'est le seul code que
# les sondes dupliquaient strictement. Même base d'URL et même header
# qu'`app/services/ecb.py` ; son `_parse_history` est recopié plutôt
# qu'importé, pour que la sonde mesure la SOURCE et non le cache du dépôt.
# ---------------------------------------------------------------------------
ECB_BASE = "https://data-api.ecb.europa.eu/service/data"
ECB_HEADERS = {"Accept": "application/json"}


def _fetch(flow_key: str, timeout: float = 60.0, **params: Any) -> tuple[int, dict | None, int]:
    """(status, payload JSON ou None, octets). Jamais d'exception.

    Un échec de transport rend `-1` : la sonde doit pouvoir dire « la source
    n'a pas répondu » sans s'arrêter, parce que l'absence de réponse est
    elle-même une mesure.
    """
    flow, _, key = flow_key.partition(".")
    url = f"{ECB_BASE}/{flow}/{key}"
    try:
        response = httpx.get(url, params=params, headers=ECB_HEADERS, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 — l'échec est une mesure, pas un bug
        logger.info("  ! %s %s: %s", flow_key, type(exc).__name__, exc)
        return -1, None, 0
    if response.status_code >= 400:
        return response.status_code, None, len(response.content)
    try:
        return response.status_code, response.json(), len(response.content)
    except Exception:  # noqa: BLE001
        return response.status_code, None, len(response.content)


def _parse_history(payload: dict | None) -> list[tuple[str, float]]:
    """Copie du `_parse_history` d'`app/services/ecb.py`, period en TEXTE."""
    if not payload:
        return []
    try:
        series_map = payload["dataSets"][0].get("series", {})
        if not series_map:
            return []
        observations = next(iter(series_map.values())).get("observations", {})
        time_dim = (
            payload.get("structure", {}).get("dimensions", {}).get("observation", [])
        )
        time_values = time_dim[0].get("values", []) if time_dim else []
    except (KeyError, IndexError, StopIteration, TypeError):
        return []
    hist = []
    for key, entry in observations.items():
        if not entry or entry[0] is None:
            continue
        try:
            idx = int(key)
        except (TypeError, ValueError):
            continue
        if not (0 <= idx < len(time_values)):
            continue
        try:
            hist.append((str(time_values[idx].get("id")), float(entry[0])))
        except (TypeError, ValueError):
            continue
    hist.sort()
    return hist


WINDOW_ATTEMPTS = 4
WINDOW_PAUSE_SECONDS = 5.0


def _one_window(currency: str, start: str, end: str) -> dict[str, float]:
    """Une fenêtre quotidienne, qui LÈVE si la source refuse jusqu'au bout.

    m5 ne peut pas se contenter d'une jambe trouée : un croisement entre deux
    jours différents fabriquerait un taux qui n'a jamais existé (la faute que
    `b3_market_cap.usd_per_brl` nomme). Donc ici, contrairement à `_fetch`,
    une fenêtre manquante arrête la mesure.

    **LA REPRISE EST MESURÉE, pas décorative, et c'est le seul endroit où ce
    script ajoute quelque chose à la sonde d'origine.** Le 2026-10-04, la
    passerelle de la BCE a rendu `504` sur des fenêtres de TROIS ans — celles
    que la sonde croyait sûres — de façon erratique : sur quatre lancements
    successifs, l'échec s'est déplacé de `2020-2022` à `2023-2025` puis à
    `2026`, et aucun lancement n'a pu finir. Une sonde qui abandonne au premier
    `504` n'est donc PAS rejouable un jour de charge, ce qui est exactement ce
    que ce script existe pour empêcher. La reprise ne change aucun chiffre : le
    même intervalle est redemandé à la même source, et chaque tentative est
    journalisée pour que la charge reste visible.
    """
    last: Exception | None = None
    for attempt in range(1, WINDOW_ATTEMPTS + 1):
        try:
            response = httpx.get(
                f"{ECB_BASE}/EXR/D.{currency}.EUR.SP00.A",
                params={"startPeriod": start, "endPeriod": end},
                headers=ECB_HEADERS,
                timeout=120.0,
            )
            response.raise_for_status()
            return dict(_parse_history(response.json()))
        except Exception as exc:  # noqa: BLE001 — la charge BCE, pas une absence
            last = exc
            logger.info("  %s %s->%s tentative %d/%d : %s", currency, start, end,
                        attempt, WINDOW_ATTEMPTS, type(exc).__name__)
            if attempt < WINDOW_ATTEMPTS:
                time.sleep(WINDOW_PAUSE_SECONDS)
    raise RuntimeError(
        f"fenetre {currency} {start}->{end} refusee {WINDOW_ATTEMPTS} fois "
        f"({type(last).__name__}: {last}) — charge de la passerelle BCE, "
        "aucun chiffre n'est servi a la place"
    ) from last


def _ecb_daily(currency: str, start: str, last_year: int = 2026) -> dict[str, float]:
    """Série quotidienne, DÉCOUPÉE en fenêtres de 3 ans.

    MESURE (`m4-fenetres`) : une fenêtre de 13 ans rend HTTP 504 après 30,7 s,
    une de 10 ans rend 200 en 15,2 s, une de 5 ans en 7,3 s. Le client du
    dépôt pose un `httpx.Timeout(30.0)` (`app/services/ecb.py:127`), donc une
    fenêtre longue est à la merci d'un aller-retour lent. Le découpage n'est
    pas une précaution de style, il est mesuré.
    """
    out: dict[str, float] = {}
    for first in range(int(start[:4]), last_year + 1, 3):
        out.update(_one_window(currency, f"{first}-01-01", f"{min(first + 2, last_year)}-12-31"))
    return out


def _table(write: Any, header: list[str], rows: list[list[Any]]) -> None:
    write("| " + " | ".join(str(h) for h in header) + " |")
    write("|" + "|".join("---" for _ in header) + "|")
    for row in rows:
        write("| " + " | ".join(str(c) for c in row) + " |")


# ===========================================================================
# M1 — devise de COTATION vs devise de PUBLICATION, sur un panel nommé
# ===========================================================================
# Bloc A : le portefeuille (mémoire de session + docs/arborescence-sources.md)
PORTFOLIO = ["RIO", "RIO.L", "AIXA.DE", "EOG", "TMDX", "TTAN", "VOXR.DE"]

# Bloc B : les 48 cotations du panel de la PR #117, recopiées de
# `docs/phase0/non-us-coverage.md` §1 (31 locales + 15 lignes US étrangères
# + 2 contrôles US).
PR117_LOCAL = [
    "ASML.AS", "SAP.DE", "AIXA.DE", "MC.PA", "TTE.PA", "ENI.MI", "IBE.MC",
    "NESN.SW", "NOVO-B.CO", "EQNR.OL", "ERIC-B.ST", "RIO.L", "BP.L", "VOD.L",
    "HSBA.L", "AZN.L", "SHEL.L", "7203.T", "6758.T", "8306.T", "SHOP.TO",
    "RY.TO", "ENB.TO", "2330.TW", "005930.KS", "0700.HK", "9988.HK",
    "RELIANCE.NS", "BHP.AX", "NPN.JO", "VALE3.SA",
]
PR117_US_FOREIGN = [
    "RIO", "TM", "ASML", "SAP", "TSM", "BABA", "SHEL", "NVS", "HSBC", "MUFG",
    "STLA", "SPOT", "SHOP", "RY", "CNQ",
]
PR117_US_CONTROL = ["AAPL", "KO"]

# Bloc C : les cotations citées en exemple dans `docs/phase0/non-us-coverage.md`
# §5 (les quatre relations de devise), hors doublons.
DOC_S5 = [
    "TSCO.L", "LGEN.L", "BATS.L", "GSK.L", "NG.L", "BARC.L", "LLOY.L", "RR.L",
    "BA.L", "SSE.L", "REL.L", "SOL.JO", "LUMI.TA", "ULVR.L", "DGE.L", "AAL.L",
    "GLEN.L", "1398.HK", "3690.HK", "CSL.AX", "WDS.AX", "INFY.NS", "EQT.ST",
    "TEVA.TA", "AMX.MX", "ADYEN.AS", "SIE.DE", "9432.T", "BNS.TO", "PETR4.SA",
]

# Bloc D : les émetteurs dont le dépôt porte les companyfacts
# (`tests/fixtures/xbrl/*.json`, `tests/fixtures/quality/*.json`) — ce sont
# ceux sur lesquels le DCF peut RÉELLEMENT tourner.
REPO_FACTS = ["DEO", "EQNR", "BHP", "GE", "JNJ", "WMT", "XOM", "JPM", "CAT"]

PANEL_BLOCS: tuple[tuple[str, list[str]], ...] = (
    ("portefeuille", PORTFOLIO),
    ("pr117_locale", PR117_LOCAL),
    ("pr117_ligne_us", PR117_US_FOREIGN),
    ("pr117_controle_us", PR117_US_CONTROL),
    ("doc_s5", DOC_S5),
    ("companyfacts_depot", REPO_FACTS),
)

PANEL: list[str] = []
for _, _bloc in PANEL_BLOCS:
    for _symbol in _bloc:
        if _symbol not in PANEL:
            PANEL.append(_symbol)

GROUP_OF: dict[str, str] = {}
for _name, _bloc in PANEL_BLOCS:
    for _symbol in _bloc:
        GROUP_OF.setdefault(_symbol, _name)


def mesure_m1(write: Any) -> dict[str, Any]:
    """Les deux devises de chaque symbole du panel, et leur relation."""
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    from app.routing import is_us_ticker
    from app.services.yf_fundamentals import currency_basis

    session = curl_requests.Session(impersonate="chrome124")
    rows: list[dict[str, Any]] = []
    for index, symbol in enumerate(PANEL, 1):
        quote = reporting = None
        err = None
        try:
            info = yf.Ticker(symbol, session=session).info or {}
            quote = info.get("currency")
            reporting = info.get("financialCurrency")
        except Exception as exc:  # noqa: BLE001 — l'échec de la source est une mesure
            err = f"{type(exc).__name__}: {exc}"[:80]
        basis = currency_basis(quote, reporting)
        rows.append({
            "symbol": symbol,
            "group": GROUP_OF.get(symbol, "?"),
            "quote_currency": quote,
            "reporting_currency": reporting,
            "relation": basis["relation"],
            "factor": basis["factor"],
            "fx_pair_needed": basis["fx_pair_needed"],
            "in_dcf_gate_us": is_us_ticker(symbol),
            "error": err,
        })
        write(f"[{index}/{len(PANEL)}] {symbol}: {quote} / {reporting} -> "
              f"{basis['relation']} {basis['fx_pair_needed'] or ''} {err or ''}")
        logger.info("  [%d/%d] %s -> %s", index, len(PANEL), symbol, basis["relation"])
        time.sleep(0.25)

    relations = Counter(r["relation"] for r in rows)
    pairs = sorted({r["fx_pair_needed"] for r in rows if r["fx_pair_needed"]})
    in_gate = [r for r in rows if r["in_dcf_gate_us"]]
    resume = {
        "panel": len(rows),
        "relations": dict(sorted(relations.items())),
        # « la cotation DIFFÈRE de la publication » = `fx_needed` + `minor_unit`,
        # et PAS `unknown` : quand la source ne sert aucune des deux devises, on
        # ne peut pas dire qu'elles diffèrent — on ne peut rien dire. Les deux
        # `unknown` sont donc comptés à part, et c'est ce découpage qui donne le
        # 47 du rapport (34 + 13), pas 49.
        "cotation_differe_de_publication": sum(
            relations[k] for k in ("fx_needed", "minor_unit")
        ),
        "indeterminables": relations["unknown"],
        "paires_distinctes": pairs,
        "n_paires_distinctes": len(pairs),
        "perimetre_dcf_us": {
            "n": len(in_gate),
            "relations": dict(sorted(Counter(r["relation"] for r in in_gate).items())),
            "fx_needed": [
                {"symbol": r["symbol"], "quote": r["quote_currency"],
                 "reporting": r["reporting_currency"], "pair": r["fx_pair_needed"]}
                for r in in_gate if r["relation"] == "fx_needed"
            ],
        },
        "hors_perimetre": {
            "n": len(rows) - len(in_gate),
            "relations": dict(sorted(
                Counter(r["relation"] for r in rows if not r["in_dcf_gate_us"]).items()
            )),
        },
    }
    write("")
    write("-- le compte")
    _table(write, ["relation", "n"], [[k, v] for k, v in resume["relations"].items()])
    write(f"devise de cotation != devise de publication : "
          f"{resume['cotation_differe_de_publication']} sur {len(rows)} "
          f"(+ {resume['indeterminables']} indeterminables, ni l'une ni l'autre servie)")
    write(f"paires distinctes exigees ({len(pairs)}) : {', '.join(pairs)}")
    write("")
    write("-- le perimetre REEL du DCF (gate `is_us_ticker`)")
    _table(
        write,
        ["", "n", "same", "fx_needed", "minor_unit", "unknown"],
        [
            ["dans le perimetre DCF", resume["perimetre_dcf_us"]["n"]]
            + [resume["perimetre_dcf_us"]["relations"].get(k, 0)
               for k in ("same", "fx_needed", "minor_unit", "unknown")],
            ["hors perimetre", resume["hors_perimetre"]["n"]]
            + [resume["hors_perimetre"]["relations"].get(k, 0)
               for k in ("same", "fx_needed", "minor_unit", "unknown")],
        ],
    )
    _table(
        write,
        ["symbole", "cotation", "publication", "paire"],
        [[e["symbol"], e["quote"], e["reporting"], e["pair"]]
         for e in resume["perimetre_dcf_us"]["fx_needed"]],
    )
    write("")
    write("minor_unit : " + ", ".join(r["symbol"] for r in rows if r["relation"] == "minor_unit"))
    write("unknown    : " + ", ".join(r["symbol"] for r in rows if r["relation"] == "unknown"))
    return {"resume": resume, "lignes": rows}


# ===========================================================================
# M1 bis — les DEUX verrous du DCF se recouvrent-ils ?
# ===========================================================================
def mesure_m1b(write: Any) -> dict[str, Any]:
    """Devise de présentation, forme du rapport annuel, verrou ADR. Offline."""
    from app.services import dcf, quality_scores as qs, xbrl_facts as xf

    paths = sorted(
        list((FIX / "xbrl").glob("*.json")) + list((FIX / "quality").glob("*.json"))
    )
    rows: list[dict[str, Any]] = []
    for path in paths:
        if path.name == "market.json":
            continue
        facts = json.loads(path.read_text(encoding="utf-8"))
        fund = xf.extract_fundamentals(facts)
        series = qs._Series(fund)
        years = sorted(series.values.get("net_income", {}), reverse=True)
        year = years[0] if years else None
        forms: list[tuple[str, Any]] = []
        basis_used = None
        share_count = None
        if year is not None:
            for concept, basis in (
                ("shares_outstanding_diluted", "diluted_weighted_average"),
                ("shares_outstanding_end", "outstanding_end"),
            ):
                point = series.point(concept, year)
                if point is None:
                    continue
                forms.append((concept, point.get("form")))
                if basis_used is None:
                    basis_used = basis
            share_count = dcf.share_count(series, year, [])
        rows.append({
            "fixture": f"{path.parent.name}/{path.stem}",
            "entity": (fund.get("entity_name") or "")[:28],
            "taxonomy": fund.get("taxonomy"),
            "presentation_currency": fund.get("currency"),
            "fiscal_year": year,
            "share_forms": ";".join(f"{c}={f}" for c, f in forms) or "-",
            "share_count_value": None if share_count is None else share_count["value"],
            "share_count_reason": None if share_count is None else share_count["reason"],
            "adr_locked": bool(share_count and share_count["reason"] == dcf.REASON_ADR),
        })
        logger.info("  %s", rows[-1]["fixture"])

    header = list(rows[0])
    _table(write, header, [[r[h] for h in header] for r in rows])
    write("")
    write(f"DOMESTIC_ANNUAL_FORMS = {sorted(qs.DOMESTIC_ANNUAL_FORMS)}")
    adr = [r["fixture"] for r in rows if r["adr_locked"]]
    non_usd = [(r["fixture"], r["presentation_currency"]) for r in rows
               if r["presentation_currency"] not in (None, "USD")]
    write(f"verrou ADR actif sur : {adr}")
    write(f"devise de presentation != USD sur : {non_usd}")
    return {
        "lignes": rows,
        "resume": {
            "fixtures": len(rows),
            "adr_locked": adr,
            "n_adr_locked": len(adr),
            "presentation_currency_non_usd": [list(x) for x in non_usd],
            "domestic_annual_forms": sorted(qs.DOMESTIC_ANNUAL_FORMS),
        },
    }


# ===========================================================================
# M2 — la devise de publication est-elle stable exercice par exercice ?
# ===========================================================================
def _annual_currency_by_year(facts: dict) -> dict[int, Counter]:
    """{année de fin de période: Counter(devise -> nb de faits monétaires)}.

    Seuls les faits portés par une forme de rapport ANNUEL sont comptés
    (même filtre que `_scan_annual_reports`).
    """
    from app.services import xbrl_facts as xf

    out: dict[int, Counter] = defaultdict(Counter)
    all_facts = (facts or {}).get("facts") or {}
    for taxonomy in xf.SUPPORTED_TAXONOMIES:
        for node in (all_facts.get(taxonomy) or {}).values():
            for unit, rows in ((node or {}).get("units") or {}).items():
                if not xf._CURRENCY_RE.match(unit):
                    continue
                for row in rows or ():
                    form = row.get("form")
                    if form not in xf.ANNUAL_REPORT_FORMS:
                        form = xf._form_of(row)
                        if form not in xf.ANNUAL_REPORT_FORMS:
                            continue
                    end = str(row.get("end") or "")
                    if len(end) < 4:
                        continue
                    try:
                        year = int(end[:4])
                    except ValueError:
                        continue
                    out[year][unit] += 1
    return out


def mesure_m2(write: Any) -> dict[str, Any]:
    """Devise dominante par exercice, offline, sur les companyfacts réels."""
    from app.services import xbrl_facts as xf

    rows: list[dict[str, Any]] = []
    for path in sorted((FIX / "xbrl").glob("*.json")):
        facts = json.loads(path.read_text(encoding="utf-8"))
        symbol = path.stem
        taxonomy, currency = xf.profile(facts)
        payload = xf.extract_fundamentals(facts)
        coverage = payload["coverage"]
        per_year = _annual_currency_by_year(facts)
        years = sorted(per_year)
        dominant = {y: per_year[y].most_common(1)[0][0] for y in years}
        distinct = sorted(set(dominant.values()))
        off = [y for y in years if dominant[y] != currency]
        rows.append({
            "symbol": symbol,
            "entity": (payload.get("entity_name") or "")[:34],
            "taxonomy": taxonomy,
            "currency_retained": currency,
            "years_served": f"{coverage['years_min']}-{coverage['years_max']}",
            "currency_mismatched_facts": coverage["currency_mismatched"],
            "other_currencies": ",".join(coverage["other_currencies"]) or "-",
            "annual_years_scanned": len(years),
            "distinct_dominant_currencies": ",".join(distinct),
            "years_off_retained": ",".join(str(y) for y in off) or "-",
        })
        write(f"--- {symbol} ({payload.get('entity_name')})")
        for year in years:
            write(f"    {year}: {dict(per_year[year])}")
        logger.info("  %s : %d faits ecartes pour devise", symbol,
                    coverage["currency_mismatched"])

    write("")
    header = list(rows[0])
    _table(write, header, [[r[h] for h in header] for r in rows])

    # La PROFONDEUR réellement servie, concept par concept : c'est ce que le
    # filtre de devise coûte, et le payload ne le dit que sous la forme d'un
    # compteur `currency_mismatched`.
    write("")
    write("-- profondeur reellement servie, concept par concept")
    concepts = ("revenues", "operating_income", "capex",
                "depreciation_amortization", "accounts_payable",
                "shares_outstanding_diluted")
    temoins = ("DEO", "RIO", "SAP")
    depth: dict[str, dict[str, Any]] = {}
    for symbol in temoins:
        path = FIX / "xbrl" / f"{symbol}.json"
        if not path.exists():
            continue
        payload = xf.extract_fundamentals(json.loads(path.read_text(encoding="utf-8")))
        depth[symbol] = {}
        for concept in concepts:
            block = (payload.get("concepts") or {}).get(concept) or {}
            years = sorted(
                int(point["year"]) for point in (block.get("series") or ())
                if point.get("year") is not None and point.get("value") is not None
            )
            depth[symbol][concept] = {
                "n": len(years),
                "span": f"{years[0]}-{years[-1]}" if years else "-",
            }
    _table(
        write,
        ["concept"] + list(depth),
        [[c] + [f"{depth[s][c]['n']} ({depth[s][c]['span']})" for s in depth]
         for c in concepts],
    )
    return {"lignes": rows, "profondeur": depth}


# ===========================================================================
# M4 — la source est-elle capable de servir ce qu'il faut ? (réseau réel)
# ===========================================================================
# Les devises tirées de M1 (bloc `fx_needed`) + USD/GBP du cas canonique.
CURRENCIES = ["USD", "GBP", "EUR", "JPY", "CHF", "CAD", "AUD", "HKD", "CNY",
              "INR", "BRL", "ZAR", "ILS", "SEK", "DKK", "NOK", "TWD", "KRW",
              "MXN", "SGD"]


def _m4_frequencies(write: Any) -> dict[str, Any]:
    write("=== M4 (a)(b) : frequences D / M / A par devise ===")
    res: dict[str, dict] = {}
    for currency in CURRENCIES:
        row: dict[str, Any] = {}
        for freq in ("D", "M", "A"):
            status, payload, _ = _fetch(
                f"EXR.{freq}.{currency}.EUR.SP00.A", lastNObservations=3
            )
            hist = _parse_history(payload)
            row[freq] = {
                "http": status,
                "n_obs": len(hist),
                "last": hist[-1] if hist else None,
            }
        res[currency] = row
        line = f"  {currency}: " + " | ".join(
            f"{f}=HTTP{row[f]['http']} n={row[f]['n_obs']} last={row[f]['last']}"
            for f in ("D", "M", "A")
        )
        write(line)
        logger.info("  %s D=HTTP%s", currency, row["D"]["http"])
    return res


def _m4_annual_vs_average(write: Any) -> dict[str, Any]:
    """Que CONTIENT exactement la clé `.A` ? Comparée à la moyenne du quotidien."""
    write("")
    write("=== M4 (b) : la cle `.A` est-elle la MOYENNE de l'annee ? ===")
    out: dict[str, Any] = {}
    for currency in ("USD", "GBP"):
        _, payload_a, _ = _fetch(f"EXR.A.{currency}.EUR.SP00.A",
                                 startPeriod="2015-01-01", endPeriod="2025-12-31")
        annual = dict(_parse_history(payload_a))
        _, payload_d, _ = _fetch(f"EXR.D.{currency}.EUR.SP00.A",
                                 startPeriod="2015-01-01", endPeriod="2025-12-31")
        daily = _parse_history(payload_d)
        by_year: dict[str, list[float]] = {}
        for day, value in daily:
            by_year.setdefault(day[:4], []).append(value)
        rows = []
        for year in sorted(annual):
            obs = by_year.get(year[:4]) or []
            mean = statistics.fmean(obs) if obs else None
            rows.append({
                "year": year,
                "ecb_A": annual[year],
                "daily_mean": None if mean is None else round(mean, 6),
                "n_daily": len(obs),
                "diff_pct": None if mean is None else
                round((annual[year] / mean - 1.0) * 100.0, 6),
            })
        out[currency] = rows
        write(f"  --- {currency}")
        for row in rows:
            write(f"    {row['year']}: A={row['ecb_A']}  moy.quotidienne="
                  f"{row['daily_mean']} (n={row['n_daily']})  ecart={row['diff_pct']} %")
        logger.info("  .A vs moyenne %s : %d annees", currency, len(rows))
    return out


def _m4_depth_and_gaps(write: Any) -> dict[str, Any]:
    """(c) profondeur de l'historique quotidien ; (d) les trous."""
    write("")
    write("=== M4 (c)(d) : profondeur du quotidien et trous ===")
    out: dict[str, Any] = {}
    for currency in ("USD", "GBP"):
        _, payload, nbytes = _fetch(f"EXR.D.{currency}.EUR.SP00.A",
                                    startPeriod="1990-01-01")
        hist = _parse_history(payload)
        days = {d for d, _ in hist}
        first, last = (hist[0][0], hist[-1][0]) if hist else (None, None)
        # trous : jours de semaine (lun-ven) de 2016-01-01 à `last` sans fixing
        missing_weekdays: list[str] = []
        if first and last:
            cursor = date.fromisoformat("2016-01-01")
            until = date.fromisoformat(last)
            while cursor <= until:
                if cursor.weekday() < 5 and cursor.isoformat() not in days:
                    missing_weekdays.append(cursor.isoformat())
                cursor += timedelta(days=1)
        out[currency] = {
            "n_obs": len(hist), "first": first, "last": last,
            "payload_bytes": nbytes,
            "missing_weekdays_since_2016": len(missing_weekdays),
            "missing_weekdays_sample": missing_weekdays[:12],
        }
        write(f"  {currency}: {len(hist)} fixings, du {first} au {last} "
              f"({nbytes} octets)")
        write(f"      jours de semaine SANS fixing depuis 2016-01-01 : "
              f"{len(missing_weekdays)} -> {missing_weekdays[:12]}")
        logger.info("  %s : %d fixings (%s -> %s)", currency, len(hist), first, last)
    return out


def _m4_derived_pair(write: Any) -> dict[str, Any]:
    """(f) les deux jambes EUR d'une paire dérivée, et leurs jours communs.

    ATTENTION À L'ORIENTATION : cette passe-ci rend **GBP pour 1 USD**
    (`gbp[j] / usd[j]`), là où M5 rend **USD pour 1 GBP** — les deux sondes
    d'origine ne la calculaient pas dans le même sens, et le tableau M5.2 du
    rapport est celui de M5 (1,48334 en 2015, et non son inverse). Les taux
    imprimés ici sont donc les RÉCIPROQUES de ceux de M5 ; les écarts en %, eux,
    ne se transposent pas terme à terme. Ce qui est mesuré ici et qui compte
    pour M4, c'est le nombre de jours communs aux deux jambes.
    """
    write("")
    write("=== M4 (f) : paire derivee de DEUX jambes EUR (orientation GBP par USD) ===")
    _, payload_usd, _ = _fetch("EXR.D.USD.EUR.SP00.A", startPeriod="2014-01-01")
    _, payload_gbp, _ = _fetch("EXR.D.GBP.EUR.SP00.A", startPeriod="2014-01-01")
    usd = dict(_parse_history(payload_usd))   # USD pour 1 EUR
    gbp = dict(_parse_history(payload_gbp))   # GBP pour 1 EUR
    common = sorted(set(usd) & set(gbp))
    if not common:
        write("  jambes indisponibles (la source n'a pas repondu) — rien n'est mesure")
        return {"rows": [], "n_common_days": 0, "n_usd_legs": len(usd),
                "n_gbp_legs": len(gbp), "spot": None, "spot_day": None}
    usd_gbp = {d: gbp[d] / usd[d] for d in common}
    write(f"  jambes EUR communes : {len(common)} jours "
          f"(USD {len(usd)}, GBP {len(gbp)})")

    today_key = max(usd_gbp)
    spot = usd_gbp[today_key]
    rows = []
    for year in range(2015, 2026):
        in_year = [d for d in common if d.startswith(str(year))]
        if not in_year:
            continue
        # exercice RIO = année civile, clôture au 31/12 -> dernier fixing <= 31/12
        close_day = max(in_year)
        close = usd_gbp[close_day]
        mean = statistics.fmean(usd_gbp[d] for d in in_year)
        rows.append({
            "fiscal_year": year,
            "close_day": close_day,
            "rate_close": round(close, 6),
            "rate_mean": round(mean, 6),
            "n_days": len(in_year),
            "rate_spot": round(spot, 6),
            "spot_day": today_key,
            "mean_vs_close_pct": round((mean / close - 1.0) * 100.0, 4),
            "spot_vs_close_pct": round((spot / close - 1.0) * 100.0, 4),
            "spot_vs_mean_pct": round((spot / mean - 1.0) * 100.0, 4),
            "max_spread_pct": round(
                (max(close, mean, spot) / min(close, mean, spot) - 1.0) * 100.0, 4),
        })
    header = ["fiscal_year", "close_day", "rate_close", "rate_mean", "n_days",
              "rate_spot", "mean_vs_close_pct", "spot_vs_close_pct",
              "spot_vs_mean_pct", "max_spread_pct"]
    _table(write, header, [[r[h] for h in header] for r in rows])
    write(f"  spot du {today_key} : 1 USD = {spot:.6f} GBP (= {spot * 100:.4f} GBp)")
    return {"rows": rows, "spot": spot, "spot_day": today_key,
            "n_common_days": len(common),
            "n_usd_legs": len(usd), "n_gbp_legs": len(gbp)}


def mesure_m4(write: Any) -> dict[str, Any]:
    return {
        "m4_frequencies": _m4_frequencies(write),
        "m4_annual_vs_average": _m4_annual_vs_average(write),
        "m4_depth_and_gaps": _m4_depth_and_gaps(write),
        "m4_derived_pair": _m4_derived_pair(write),
    }


# ===========================================================================
# M4 (e) — LA LIMITE DE FENÊTRE. Reconstituée : le rapport l'a mesurée « en une
# ligne de `python -u -c` » dont la trace n'a pas survécu. Les bornes sont
# celles du rapport, §M4 (e). Un des six appels DOIT échouer, et c'est la
# mesure : un 504 à 13 ans quand 28 ans passe dit que la limite n'est pas la
# taille mais un délai de passerelle sur un temps de réponse erratique.
# ===========================================================================
WINDOWS: tuple[tuple[str, str, str], ...] = (
    ("1 an", "2025-01-01", "2025-12-31"),
    ("2 ans", "2024-01-01", "2025-12-31"),
    ("5 ans", "2021-01-01", "2025-12-31"),
    ("10 ans", "2016-01-01", "2025-12-31"),
    ("13 ans", "2014-01-01", "2026-12-31"),
    ("tout", "1999-01-04", "2026-12-31"),
)


def mesure_m4_fenetres(write: Any) -> dict[str, Any]:
    write("=== M4 (e) : la LONGUEUR DE FENETRE, sur EXR.D.USD.EUR.SP00.A ===")
    write("(un echec ici n'est pas un bug : c'est la mesure. Et il est erratique.)")
    rows = []
    for label, start, end in WINDOWS:
        begin = time.monotonic()
        status, payload, nbytes = _fetch(
            "EXR.D.USD.EUR.SP00.A", startPeriod=start, endPeriod=end
        )
        elapsed = time.monotonic() - begin
        hist = _parse_history(payload)
        rows.append({
            "window": label, "start": start, "end": end, "http": status,
            "seconds": round(elapsed, 1), "bytes": nbytes,
            "n_obs": len(hist) or None,
        })
        write(f"  {label:7s} {start} -> {end} : HTTP {status}  "
              f"{elapsed:.1f} s  {nbytes} octets  n={len(hist) or '-'}")
        logger.info("  fenetre %s : HTTP %s en %.1f s", label, status, elapsed)
    _table(
        write,
        ["fenetre", "bornes", "HTTP", "duree", "octets", "n obs"],
        [[r["window"], f"{r['start']} -> {r['end']}", r["http"],
          f"{r['seconds']} s", r["bytes"], r["n_obs"] or "-"] for r in rows],
    )
    write("")
    write("Le client du depot pose `httpx.Timeout(30.0, connect=10.0)` "
          "(`app/services/ecb.py:127`) et `_fetch_raw` rend `None` sur "
          "`TimeoutException` : l'appelant lit alors « indisponible », pas « lent ».")
    return {"windows": rows}


# ===========================================================================
# M5 — l'arbitrage CHIFFRÉ, et un témoin publié par l'émetteur lui-même
# ===========================================================================
# Diageo (DEO) a changé de devise de PUBLICATION (GBP -> USD) et a publié DEUX
# exercices dans les DEUX devises (clos le 2022-06-30 et le 2023-06-30, 20-F de
# 2023 et de 2024). Le rapport des deux valeurs d'une même ligne est donc le
# taux que L'ÉMETTEUR a réellement appliqué — un témoin, pas une hypothèse.
DEO_FISCAL_YEARS: dict[str, tuple[date, date]] = {
    # exercice Diageo : 1er juillet -> 30 juin
    "2022-06-30": (date(2021, 7, 1), date(2022, 6, 30)),
    "2023-06-30": (date(2022, 7, 1), date(2023, 6, 30)),
}


def mesure_m5(write: Any) -> dict[str, Any]:
    from app.services import xbrl_facts as xf

    logger.info("chargement des deux jambes EUR (BCE, flux EXR, quotidien)...")
    usd = _ecb_daily("USD", "2014-01-01")   # USD pour 1 EUR
    gbp = _ecb_daily("GBP", "2014-01-01")   # GBP pour 1 EUR
    common = sorted(set(usd) & set(gbp))
    # taux DÉRIVÉ par division de deux séries : USD pour 1 GBP
    usd_per_gbp = {d: usd[d] / gbp[d] for d in common}
    write(f"  USD {len(usd)} fixings, GBP {len(gbp)}, communs {len(common)} "
          f"({common[0]} -> {common[-1]})")
    logger.info("  USD %d, GBP %d, communs %d", len(usd), len(gbp), len(common))
    spot_day = common[-1]
    spot = usd_per_gbp[spot_day]

    def rate_on_or_before(day: date) -> tuple[str, float]:
        """Dernier fixing commun <= day. Report arrière DATÉ, aucune interpolation."""
        key = max(d for d in common if d <= day.isoformat())
        return key, usd_per_gbp[key]

    def mean_over(start: date, end: date) -> tuple[float, int]:
        days = [d for d in common if start.isoformat() <= d <= end.isoformat()]
        return statistics.fmean(usd_per_gbp[d] for d in days), len(days)

    # --- 1. LE TÉMOIN DIAGEO, grandeur par grandeur ------------------------
    write("")
    write("=" * 78)
    write("M5.1 — TEMOIN DIAGEO : le taux implicite de l'emetteur, grandeur par grandeur")
    write("=" * 78)
    facts = json.loads((FIX / "xbrl" / "DEO.json").read_text(encoding="utf-8"))
    dual: dict[tuple, dict[str, float]] = {}
    for taxonomy, nodes in facts["facts"].items():
        if taxonomy == "dei":
            continue
        for tag, node in nodes.items():
            for unit, rows in (node.get("units") or {}).items():
                if not xf._CURRENCY_RE.match(unit):
                    continue
                for row in rows or ():
                    if (row.get("form") or "") not in xf.ANNUAL_REPORT_FORMS:
                        continue
                    dual.setdefault(
                        (tag, row.get("start"), row.get("end")), {}
                    )[unit] = float(row["val"])

    ref: dict[str, Any] = {}
    for end_iso, (start, end) in DEO_FISCAL_YEARS.items():
        close_day, close = rate_on_or_before(end)
        mean, n_days = mean_over(start, end)
        ref[end_iso] = {"close_day": close_day, "close": close,
                        "mean": mean, "n_days": n_days}
        write("")
        write(f"  exercice clos le {end_iso} : "
              f"BCE cloture {close:.5f} (fixing du {close_day}) | "
              f"BCE moyenne {mean:.5f} ({n_days} fixings) | "
              f"spot {spot:.5f} ({spot_day})")
        write(f"  {'grandeur':52s} {'type':9s} {'GBP':>14s} {'USD':>14s} "
              f"{'taux impl.':>10s} {'vs clot.':>9s} {'vs moy.':>9s} {'vs spot':>9s}")
        rows_out = []
        for (tag, started, ended), values in sorted(dual.items()):
            if ended != end_iso or len(values) < 2:
                continue
            if "GBP" not in values or "USD" not in values:
                continue
            kind = "flux" if started else "position"
            implied = values["USD"] / values["GBP"]
            rows_out.append((tag, kind, values["GBP"], values["USD"], implied))
            write(f"  {tag[:52]:52s} {kind:9s} {values['GBP']:14.0f} "
                  f"{values['USD']:14.0f} {implied:10.5f} "
                  f"{(implied / close - 1) * 100:+8.2f}% "
                  f"{(implied / mean - 1) * 100:+8.2f}% "
                  f"{(implied / spot - 1) * 100:+8.2f}%")
        ref[end_iso]["lines"] = rows_out
        for kind in ("flux", "position"):
            values = [r[4] for r in rows_out if r[1] == kind]
            if not values:
                continue
            median = statistics.median(values)
            write(f"    -> {kind:9s} : n={len(values)} mediane du taux implicite "
                  f"{median:.5f} | ecart a la CLOTURE {(median / close - 1) * 100:+.2f} % | "
                  f"ecart a la MOYENNE {(median / mean - 1) * 100:+.2f} % | "
                  f"ecart au SPOT {(median / spot - 1) * 100:+.2f} %")
            ref[end_iso][f"median_{kind}"] = median
            ref[end_iso][f"n_{kind}"] = len(values)

    # --- 2. RIO : l'arbitrage sur onze exercices clos ----------------------
    write("")
    write("=" * 78)
    write("M5.2 — RIO (comptes USD, cotation GBp) : cloture / moyenne / jour, 11 exercices")
    write("=" * 78)
    header = ["exercice", "jour de cloture", "taux cloture", "taux moyen", "n fixings",
              "taux du jour", "moy/clot %", "jour/clot %", "jour/moy %", "ecart max %"]
    rio_rows: list[list[Any]] = []
    for year in range(2015, 2026):
        start, end = date(year, 1, 1), date(year, 12, 31)
        if end.isoformat() > common[-1]:
            end = date.fromisoformat(common[-1])
        close_day, close = rate_on_or_before(end)
        mean, n_days = mean_over(start, end)
        high, low = max(close, mean, spot), min(close, mean, spot)
        rio_rows.append([
            year, close_day, round(close, 5), round(mean, 5), n_days, round(spot, 5),
            round((mean / close - 1) * 100, 2),
            round((spot / close - 1) * 100, 2),
            round((spot / mean - 1) * 100, 2),
            round((high / low - 1) * 100, 2),
        ])
    _table(write, header, rio_rows)
    write("")
    write(f"  ecart |moyenne - cloture| : min {min(abs(r[6]) for r in rio_rows):.2f} % "
          f"| median {statistics.median(abs(r[6]) for r in rio_rows):.2f} % "
          f"| max {max(abs(r[6]) for r in rio_rows):.2f} %")
    write(f"  ecart |jour - cloture|     : min {min(abs(r[7]) for r in rio_rows):.2f} % "
          f"| median {statistics.median(abs(r[7]) for r in rio_rows):.2f} % "
          f"| max {max(abs(r[7]) for r in rio_rows):.2f} %")
    write(f"  ecart MAXIMAL entre les trois candidats, sur un exercice : "
          f"{max(r[9] for r in rio_rows):.2f} % "
          f"(exercice {max(rio_rows, key=lambda r: r[9])[0]})")
    write(f"  exercices mesures : {len(rio_rows)}")

    return {
        "spot": spot, "spot_day": spot_day, "n_common": len(common),
        "first_common": common[0], "last_common": common[-1],
        "n_usd_legs": len(usd), "n_gbp_legs": len(gbp),
        "deo": {k: {kk: vv for kk, vv in v.items() if kk != "lines"}
                for k, v in ref.items()},
        "deo_lines": {k: v["lines"] for k, v in ref.items()},
        "rio_rows": rio_rows, "rio_header": header,
    }


# ===========================================================================
# M6 — où le taux s'appliquerait : trace des grandeurs du DCF et de leur devise
# ===========================================================================
M6_PATHS = {"AAPL": "quality/AAPL", "EOG": "dcf/EOG", "RIO": "xbrl/RIO",
            "SAP": "xbrl/SAP", "JPM": "quality/JPM"}

# Trois passes, plus un témoin :
#   1. SAP tel quel          -> comptes EUR, cotation USD : le refus actuel
#   2. SAP, gate neutralisée -> `quote_currency` forcé à "EUR" SANS toucher au
#      prix : montre ce que le payload servirait si une conversion débloquait
#      la capitalisation, et OÙ l'unité se mélange
#   3. AAPL                  -> cas USD/USD, témoin
#   4. RIO                   -> le symbole que le brief croyait canonique
M6_PASSES: tuple[tuple[str, str | None], ...] = (
    ("SAP", None), ("SAP", "EUR"), ("AAPL", None), ("RIO", None),
)


def mesure_m6(write: Any) -> dict[str, Any]:
    from app.services import dcf, xbrl_facts

    inputs = json.loads((FIX / "dcf" / "inputs.json").read_text(encoding="utf-8"))

    def fundamentals(symbol: str) -> dict:
        facts = json.loads(
            (FIX / f"{M6_PATHS[symbol]}.json").read_text(encoding="utf-8")
        )
        return xbrl_facts.extract_fundamentals(facts)

    def market(symbol: str, force_quote_currency: str | None = None) -> dict:
        entry = inputs["symbols"][symbol]
        quote = entry["quote"]
        return {
            "status": "loaded", "reason": None, "source": "yfinance",
            "price": quote["regularMarketPrice"], "price_date": "2026-09-17",
            "quote_currency": force_quote_currency or quote["currency"],
            "exchange_timezone": quote["exchangeTimezoneName"],
            "splits": list(entry["splits"].items()),
        }

    def beta(symbol: str) -> dict:
        daily = (inputs["symbols"][symbol]["regression"] or {}).get("daily") or {}
        return dcf.term((daily.get("beta_blume") or {}).get("value"), retained="blume")

    traces: dict[str, Any] = {}
    for symbol, force in M6_PASSES:
        label = symbol + (f"  [quote_currency force a {force}]" if force else "")
        write("")
        write("=" * 78)
        write(f"== {label}")
        write("=" * 78)
        fund = fundamentals(symbol)
        capital = dcf.build_cost_of_capital(
            symbol, fund, market(symbol, force), inputs["rates"], beta(symbol)
        )
        out = dcf.build_dcf(capital, fund)

        write(f"en-tete : currency(comptes)={capital['currency']!r}  "
              f"fiscal_year={capital['fiscal_year']}  status={capital['status']}  "
              f"reason={capital['reason']}")
        header_currency_fields = [k for k in out if "curren" in k]
        write(f"champs de devise dans l'en-tete du payload /dcf : {header_currency_fields}")

        structure = capital["capital_structure"] or {}
        cap = structure.get("market_value_of_equity") or {}
        write("")
        write("-- structure de capital")
        write(f"   market_value_of_equity : value={cap.get('value')} "
              f"status={cap.get('status')} reason={cap.get('reason')}")
        write(f"     price={cap.get('price')} (devise {cap.get('quote_currency')!r})  "
              f"shares={(cap.get('shares') or {}).get('value')} "
              f"(base {(cap.get('shares') or {}).get('basis')!r}, "
              f"raison {(cap.get('shares') or {}).get('reason')!r})")
        write(f"     presentation_currency={cap.get('presentation_currency')!r}")
        no_currency_field = []
        for key in ("book_value_of_debt", "cash_and_equivalents", "net_debt"):
            block = structure.get(key) or {}
            has = any("curren" in x for x in block)
            no_currency_field.append((key, has))
            write(f"   {key:24s}: value={block.get('value')} "
                  f"champ de devise ? {'oui' if has else 'NON'}")
        write(f"   enterprise_capital      : {structure.get('enterprise_capital')}")

        write("")
        write("-- WACC")
        wacc = capital.get("wacc") or {}
        write(f"   wacc={wacc.get('value')} status={wacc.get('status')} "
              f"missing={wacc.get('missing_inputs')} we={wacc.get('weight_equity')} "
              f"wd={wacc.get('weight_debt')}")
        write(f"   cost_of_equity={(capital.get('cost_of_equity') or {}).get('value')}  "
              f"cost_of_debt={(capital.get('cost_of_debt') or {}).get('value')}  "
              f"rf={(capital.get('risk_free_rate') or {}).get('value')} "
              f"(devise du rf : {(capital.get('risk_free_rate') or {}).get('currency')!r})")

        fcf = out.get("free_cash_flow") or {}
        write("")
        write("-- flux")
        write(f"   free_cash_flow.value={fcf.get('value')}  champ de devise ? "
              f"{'oui' if any('curren' in x for x in fcf) else 'NON'}")
        components = fcf.get("components") or {}
        write("   composantes : " + ", ".join(
            f"{k}={components.get(k)}"
            for k in ("operating_income", "depreciation_amortization",
                      "capex", "working_capital_change")))

        reverse = out.get("reverse_dcf") or {}
        market_ev = reverse.get("market_enterprise_value") or {}
        implied = reverse.get("implied_growth") or {}
        write("")
        write("-- DCF inverse")
        write(f"   market_enterprise_value={market_ev.get('value')} "
              f"reason={market_ev.get('reason')}")
        write(f"   implied_growth={implied.get('value')} status={implied.get('status')} "
              f"reason={implied.get('reason')}")

        write("")
        write("-- DCF direct : valeur par action et marge de securite")
        scenarios = {}
        for name, scenario in (out.get("dcf_fcff") or {}).get("scenarios", {}).items():
            write(f"   {name:8s} ev={scenario.get('enterprise_value')} "
                  f"equity={scenario.get('equity_value')} "
                  f"vps={scenario.get('value_per_share')} price={scenario.get('price')} "
                  f"MoS={scenario.get('margin_of_safety_pct')} "
                  f"missing={scenario.get('missing_inputs')}")
            write(f"            champ de devise dans le scenario ? "
                  f"{'oui' if any('curren' in x for x in scenario) else 'NON'}")
            scenarios[name] = {
                "value_per_share": scenario.get("value_per_share"),
                "price": scenario.get("price"),
                "margin_of_safety_pct": scenario.get("margin_of_safety_pct"),
                "missing_inputs": scenario.get("missing_inputs"),
                "has_currency_field": any("curren" in x for x in scenario),
            }
        grid = (out.get("dcf_fcff") or {}).get("sensitivity") or {}
        write("")
        write("-- terminal / sensibilite : champ de devise ?")
        write(f"   cles de la grille : {sorted(grid)[:8]}")

        traces[label] = {
            "currency": capital["currency"],
            "header_currency_fields": header_currency_fields,
            "market_value_of_equity": {
                "value": cap.get("value"), "status": cap.get("status"),
                "reason": cap.get("reason"), "price": cap.get("price"),
                "quote_currency": cap.get("quote_currency"),
                "presentation_currency": cap.get("presentation_currency"),
            },
            "wacc": {"value": wacc.get("value"), "status": wacc.get("status"),
                     "missing_inputs": wacc.get("missing_inputs"),
                     "weight_equity": wacc.get("weight_equity"),
                     "weight_debt": wacc.get("weight_debt")},
            "risk_free_rate": {
                "value": (capital.get("risk_free_rate") or {}).get("value"),
                "currency": (capital.get("risk_free_rate") or {}).get("currency"),
            },
            "free_cash_flow": {"value": fcf.get("value"),
                               "has_currency_field": any("curren" in x for x in fcf)},
            "scenarios": scenarios,
            "sensitivity_keys": sorted(grid),
        }
        logger.info("  passe %s : wacc=%s", label, wacc.get("value"))

    # Le taux sans risque par devise : le TROISIÈME verrou (`dcf.py:203-219`).
    write("")
    write("-- RISK_FREE_BY_CURRENCY : le troisieme verrou")
    risk_free: dict[str, Any] = {}
    for currency in ("USD", "EUR", "GBP", "JPY", "CAD", "TWD", "CNY", None):
        block = dcf.risk_free_block(currency, inputs["rates"])
        risk_free[str(currency)] = {"value": block.get("value"),
                                    "reason": block.get("reason"),
                                    "series_id": block.get("series_id")}
        write(f"   {str(currency):5s} -> {block.get('value')} "
              f"{block.get('series_id') or ''} {block.get('reason') or ''}")
    return {"passes": traces, "risk_free_by_currency": risk_free}


# ===========================================================================
MESURES = {
    "m1": mesure_m1,
    "m1b": mesure_m1b,
    "m2": mesure_m2,
    "m4": mesure_m4,
    "m4-fenetres": mesure_m4_fenetres,
    "m5": mesure_m5,
    "m6": mesure_m6,
}


def _run(mesure: str, handle: TextIO) -> dict[str, Any]:
    def write(line: str = "") -> None:
        print(line, file=handle)

    noms = list(MESURES) if mesure == "all" else [mesure]
    resultat: dict[str, Any] = {}
    for nom in noms:
        logger.info("=== %s ===", nom)
        write("")
        write("#" * 78)
        write(f"# {nom}")
        write("#" * 78)
        try:
            resultat[nom] = MESURES[nom](write)
        except Exception as exc:  # noqa: BLE001
            # Une sous-mesure qui échoue ne doit pas emporter les autres, et son
            # échec est écrit plutôt que deviné. Rien n'est inventé à sa place.
            logger.error("  %s a echoue : %s: %s", nom, type(exc).__name__, exc)
            write(f"!! {nom} N'A PAS PU ETRE MESUREE : {type(exc).__name__}: {exc}")
            write("!! aucun chiffre n'est servi pour cette sous-mesure.")
            resultat[nom] = {"erreur": f"{type(exc).__name__}: {exc}"}
        handle.flush()
    return resultat


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesure", choices=list(MESURES) + ["all"])
    parser.add_argument("--out", required=True, help="fichier de trace UTF-8")
    parser.add_argument("--json", dest="json_out", default="",
                        help="fichier JSON de la mesure structuree")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        print(f"# mesure devise du DCF — sous-mesure(s) : {args.mesure}", file=handle)
        print(f"# lance le {date.today().isoformat()} depuis {REPO}", file=handle)
        resultat = _run(args.mesure, handle)
    logger.info("trace deposee dans %s", out)

    if args.json_out:
        target = Path(args.json_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(resultat, ensure_ascii=False, indent=1, default=str),
            encoding="utf-8",
        )
        logger.info("mesure structuree deposee dans %s", target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
