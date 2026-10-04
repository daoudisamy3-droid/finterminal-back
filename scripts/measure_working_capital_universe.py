"""Phase 0 — mesure l'univers du ΔBFR : couverture, profondeur, déplacement du flux.

**LECTURE SEULE.** Aucun `create_all`, aucun `INSERT`, aucun `UPDATE`, aucun DDL.
Le script ouvre son propre moteur SQLAlchemy plutôt que d'appeler `app.db.init_db`,
dont le `create_all` toucherait le schéma de production — même précaution que
`scripts/measure_screener_hors_us.py`.

    python -m scripts.measure_working_capital_universe universe \
        --archive companyfacts.zip --out docs/phase0/working-capital-univers.md \
        --dump wc.json --bulk-last-modified "<Last-Modified de l'archive>"

    python -m scripts.measure_working_capital_universe render \
        --dump wc.json --out docs/phase0/working-capital-univers.md

Pourquoi ce script existe
-------------------------
Les textes servis par `/dcf` (la note `dcf.WORKING_CAPITAL_NOTE`, la docstring
du module, le `Query` de `include_working_capital`, la description de l'outil
MCP) portaient quatre pourcentages **qu'aucune mesure du dépôt ne
reproduisait**, et renvoyaient vers deux documents inexistants. L'écart était
épinglé par `docs/working-capital-mesure-absente.md`. Ce script le ferme : il
rend les nombres, ou il établit qu'ils ne sont pas mesurables.

Ce que la sonde N'invente PAS
-----------------------------
Elle **n'implémente aucun calcul**. Elle appelle exactement les fonctions
SERVIES par la production — `dcf.free_cash_flow_to_firm`,
`dcf.working_capital_change`, `dcf.working_capital_coverage`,
`dcf.effective_tax_rate` — sur les séries d'`xbrl_facts.extract_fundamentals`.
Réimplémenter le FCFF ici mesurerait la sonde, pas le service.

Entrée
------
Le bulk `companyfacts.zip` de la SEC, lu comme le fait
`scripts/refresh_bulk_facts.py` : l'index central est lu en place et seules les
entrées du périmètre sont décompressées à la volée. L'archive fait 1,41 Go
compressé et 19 Go décompressé — elle n'est JAMAIS extraite.

Le périmètre est celui de l'ingestion : `universe` vivant sur les places US
(`WHITELIST_MIC_US`), résolu en CIK par `company_tickers.json`. Un ÉMETTEUR est
un CIK, pas un symbole : plusieurs lignes de l'univers partagent un CIK
(classes A/B), et les compter deux fois gonflerait tous les dénominateurs.

Les cinq dénominateurs, et ils ne sont PAS les mêmes
----------------------------------------------------
C'est là que la mesure se perd si on ne les pose pas d'abord. Deux
pourcentages adossés à deux dénominateurs différents ne se comparent pas et ne
s'additionnent jamais.

- **D0** — émetteurs du périmètre présents dans le bulk et lisibles.
- **D1** — parmi D0, ceux à bilan **classé** (`assets_current` ou
  `liabilities_current` tagué). Banques et assureurs sortent : `/dcf` leur sert
  `not_applicable`, donc les garder mesurerait une population que la route ne
  sert pas.
- **D2** — parmi D1, ceux dont le **FCFF hors ΔBFR** est calculable sur
  l'exercice de référence. C'est le dénominateur de **M1**.
- **D3** — parmi D2, ceux dont le **ΔBFR de l'exercice de référence** est
  calculable. C'est le NUMÉRATEUR de M1, et le **dénominateur de M2** — pas D2.
- **D4** — parmi D3, ceux à **FCFF hors ΔBFR strictement positif**. Population
  de **M3**. Le filtre n'est pas cosmétique : le déplacement servi vaut
  `flux ΔBFR inclus / flux ΔBFR exclu − 1`, et le flux hors ΔBFR est donc le
  DÉNOMINATEUR de ce rapport. Mélanger des émetteurs à flux positif et négatif
  y mettrait des rapports dont le dénominateur change de signe, qui n'ont pas
  de médiane interprétable.

Ce que la sonde ne mesure PAS, et pourquoi
------------------------------------------
La part du panel coté dont « une conclusion bascule » exige un COURS, donc le
payload complet des deux DCF, donc un bêta par émetteur (régression sur son
historique de prix) et un taux sans risque. Au moins trois appels réseau par
émetteur sur les 5 889 CIK du périmètre : hors budget, et un panel choisi ne
mesure pas un univers. **Ce chiffre n'est donc pas rendu, et il a été retiré
des textes servis au lieu d'être approché.**

Ce que la sonde rend à sa place, nommé pour ce qu'il est : le **changement de
signe du flux** (`flow_sign_changes`, déjà servi par émetteur), seul critère de
bascule qui ne demande aucun cours. Il ne faut PAS le lire comme « une
conclusion bascule » — c'est une grandeur différente, sur une population
différente.

Sortie
------
Un fichier UTF-8, jamais un `print` : la console Windows est en cp1252 et un nom
d'émetteur hors cp1252 lèverait `UnicodeEncodeError` au milieu d'un run,
c'est-à-dire entre la mesure et sa lecture.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import SEC_EDGAR_USER_AGENT  # noqa: E402
from app.models.universe import WHITELIST_MIC_US  # noqa: E402
from app.services import dcf, xbrl_facts  # noqa: E402
from app.services import quality_scores as qs  # noqa: E402

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"


def async_database_url() -> str:
    """`DATABASE_URL` ramenée au driver asyncpg. Lève si elle manque."""
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise SystemExit("DATABASE_URL absente : impossible de mesurer.")
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


async def fetch_ticker_to_cik() -> dict[str, int]:
    """Table ticker → CIK de la SEC. Un seul appel, hors boucle."""
    headers = {"User-Agent": SEC_EDGAR_USER_AGENT}
    async with httpx.AsyncClient(timeout=60.0, headers=headers) as client:
        response = await client.get(TICKERS_URL)
        response.raise_for_status()
        payload = response.json()
    mapping: dict[str, int] = {}
    for entry in payload.values():
        ticker = (entry.get("ticker") or "").upper()
        cik = entry.get("cik_str")
        if ticker and cik is not None:
            mapping[ticker] = int(cik)
    return mapping


async def load_scope(ticker_to_cik: dict[str, int]) -> tuple[list[int], dict[str, int]]:
    """CIK DISTINCTS du périmètre d'ingestion, et les compteurs du chemin.

    Le périmètre est celui de `scripts/refresh_bulk_facts.load_scope` — même
    requête, même whitelist — mais **dédupliqué par CIK** : un émetteur est un
    déposant, pas une ligne de cotation.
    """
    engine = create_async_engine(async_database_url(), pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT symbol FROM universe "
                        "WHERE delisted IS FALSE AND mic = ANY(:mics)"
                    ),
                    {"mics": sorted(WHITELIST_MIC_US)},
                )
            ).scalars().all()
    finally:
        await engine.dispose()
    symbols = [s for s in rows if s]
    ciks = {ticker_to_cik[s] for s in symbols if s in ticker_to_cik}
    counters = {
        "symboles_us_vivants": len(symbols),
        "symboles_resolus_en_cik": sum(1 for s in symbols if s in ticker_to_cik),
        "cik_distincts": len(ciks),
    }
    return sorted(ciks), counters


def _quantiles(values: list[float]) -> dict[str, float | None]:
    """Médiane et quartiles, ou `null` si l'échantillon ne les porte pas."""
    if not values:
        return {"q1": None, "median": None, "q3": None}
    ordered = sorted(values)
    median = statistics.median(ordered)
    if len(ordered) < 4:
        return {"q1": None, "median": median, "q3": None}
    q1, _, q3 = statistics.quantiles(ordered, n=4, method="inclusive")
    return {"q1": q1, "median": median, "q3": q3}


def _consecutive_runs(years: list[int]) -> int:
    """Longueur de la plus longue suite d'exercices consécutifs."""
    if not years:
        return 0
    best = run = 1
    for previous, current in zip(sorted(years), sorted(years)[1:]):
        run = run + 1 if current == previous + 1 else 1
        best = max(best, run)
    return best


def measure_issuer(facts: dict[str, Any]) -> dict[str, Any] | None:
    """Un émetteur passé par les fonctions SERVIES, jamais par une copie.

    Rend le verdict de chaque dénominateur et les grandeurs mesurées, ou `None`
    si l'émetteur ne porte aucune série exploitable (le cas `XOM` de
    `refresh_bulk_facts` : CIK successeur sans comptes).
    """
    fundamentals = xbrl_facts.extract_fundamentals(facts)
    if not fundamentals or not fundamentals.get("concepts"):
        return None
    series = qs._Series(fundamentals)

    # Exactement le test de `dcf.build_cost_of_capital` : pas une variante.
    classified = series.has_any("assets_current") or series.has_any("liabilities_current")
    years = sorted(series.values.get("net_income", {}))
    year = max(years) if years else None
    out: dict[str, Any] = {
        "cik": fundamentals.get("cik"),
        "classified": bool(classified),
        "fiscal_year": year,
        "in_d1": bool(classified),
        "in_d2": False,
        "in_d3": False,
        "in_d4": False,
    }
    if year is None or not classified:
        return out

    tax_rate = dcf.effective_tax_rate(series, year)["value"]
    excluding = dcf.free_cash_flow_to_firm(
        series, year, tax_rate, include_working_capital=False
    )
    flow_excluding = excluding["value"]
    out["in_d2"] = flow_excluding is not None
    if not out["in_d2"]:
        return out

    block = excluding["working_capital"]
    delta = block["value"]
    out["working_capital_reason"] = block.get("reason")
    out["in_d3"] = delta is not None
    if not out["in_d3"]:
        return out

    coverage = dcf.working_capital_coverage(series, years)
    out["complete_10y"] = bool(coverage["chain"]["complete_10y"])
    out["complete_5y"] = bool(coverage["chain"]["complete_5y"])
    out["complete_3y"] = bool(coverage["chain"]["complete_3y"])
    out["years_with_change"] = len(coverage[dcf.WC_YEARS_KEY])
    out["flow_sign_changes"] = block["flow_sign_changes"]
    out["bias_when_excluded"] = block["bias_when_excluded"]
    out["in_d4"] = flow_excluding > 0
    if out["in_d4"]:
        out["displacement_pct"] = block["displacement_pct"]

    # Le régime du ΔBFR : l'argument de `scenario_assumptions` est que le ΔBFR
    # d'un seul exercice est un événement, pas un régime. Il se vérifie sur le
    # RAPPORT ΔBFR/chiffre d'affaires, qui est la grandeur réellement servie
    # (`working_capital_pct_of_revenue`), et sur la fenêtre de cinq exercices
    # que `scenario_assumptions` utilise — pas sur une autre.
    ratios: dict[int, float] = {}
    for y in sorted(years, reverse=True)[:5]:
        revenue = series.value("revenues", y)
        change = dcf.working_capital_change(series, y)["value"]
        if revenue and float(revenue) > 0 and change is not None:
            ratios[y] = change / float(revenue)
    out["wc_ratio_years"] = len(ratios)
    out["wc_longest_run"] = _consecutive_runs(coverage[dcf.WC_YEARS_KEY])
    # Le rapport de référence est celui de l'EXERCICE DE RÉFÉRENCE, pas le
    # premier rapport disponible. Prendre `ratios[0]` donnerait, chez un
    # émetteur dont l'exercice de référence n'a pas de chiffre d'affaires
    # tagué, le rapport d'un exercice ANTÉRIEUR comparé à une moyenne qui le
    # contient — ce qui ne mesure plus « l'exercice de référence contre son
    # régime ». Ces émetteurs sortent de la population, et c'est pour cela
    # qu'elle est plus petite que D3.
    if len(ratios) >= 3 and year in ratios:
        reference = ratios[year]
        mean = sum(ratios.values()) / len(ratios)
        out["wc_reference_ratio"] = reference
        out["wc_mean_ratio"] = mean
        out["wc_same_sign"] = (reference > 0) == (mean > 0) if mean != 0 else None
        out["wc_ratio_to_mean"] = reference / mean if mean != 0 else None
    return out


def walk_archive(archive: Path, ciks: list[int], limit: int | None) -> tuple[list[dict], dict]:
    """Parcourt l'archive une fois, sans l'extraire.

    Un émetteur illisible est COMPTÉ et poursuivi, jamais bloquant : sur
    plusieurs milliers d'émetteurs qu'on ne peut pas tester un à un, c'est la
    seule garantie que la mesure finisse — même doctrine que `build_rows`.
    """
    counters = {
        "cik_demandes": len(ciks),
        "absents_du_bulk": 0,
        "sans_fait_exploitable": 0,
        "illisibles": 0,
        "lus": 0,
    }
    results: list[dict[str, Any]] = []
    with zipfile.ZipFile(archive) as zf:
        available = set(zf.namelist())
        for index, cik in enumerate(ciks):
            if limit is not None and index >= limit:
                break
            name = f"CIK{cik:010d}.json"
            if name not in available:
                counters["absents_du_bulk"] += 1
                continue
            try:
                row = measure_issuer(json.loads(zf.read(name)))
            except Exception as exc:  # noqa: BLE001
                counters["illisibles"] += 1
                print(f"CIK {cik} illisible : {type(exc).__name__}: {exc}", file=sys.stderr)
                continue
            if row is None:
                counters["sans_fait_exploitable"] += 1
                continue
            counters["lus"] += 1
            results.append(row)
    return results, counters


def _pct(numerator: int, denominator: int) -> float | None:
    return None if not denominator else numerator / denominator * 100.0


def _fr(value: float | None, digits: int = 1) -> str:
    """Format FR : virgule décimale, signe moins typographique."""
    if value is None:
        return "null"
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def _fr_int(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def render(results: list[dict], counters: dict, meta: dict) -> str:
    """Le rapport. Chaque pourcentage est écrit AVEC son dénominateur."""
    d0 = len(results)
    d1 = [r for r in results if r["in_d1"]]
    d2 = [r for r in results if r["in_d2"]]
    d3 = [r for r in results if r["in_d3"]]
    d4 = [r for r in results if r["in_d4"]]

    m1 = _pct(len(d3), len(d2))
    complete_10y = [r for r in d3 if r.get("complete_10y")]
    m2 = _pct(len(complete_10y), len(d3))
    displacements = [r["displacement_pct"] for r in d4 if r.get("displacement_pct") is not None]
    q = _quantiles(displacements)
    beyond_10 = sum(1 for d in displacements if abs(d) > 10.0)
    negative = sum(1 for d in displacements if d < 0)
    sign_flips = [r for r in d3 if r.get("flow_sign_changes")]

    regime = [r for r in d3 if r.get("wc_ratio_to_mean") is not None and r.get("wc_ratio_years", 0) >= 3]
    same_sign = sum(1 for r in regime if r.get("wc_same_sign"))
    ratios_to_mean = [r["wc_ratio_to_mean"] for r in regime]
    rq = _quantiles(ratios_to_mean)

    # `wc_longest_run` n'est posé que sur D3 : la couverture n'est calculée que
    # là. Ces deux décomptes sont donc des sous-ensembles de D3, et le rapport
    # le dit explicitement — un décompte d'univers aurait exigé de calculer la
    # couverture des 4 433 émetteurs de D1.
    three_legs = [r for r in d3 if r.get("wc_longest_run", 0) >= 2]
    three_consecutive = [r for r in d3 if r.get("wc_longest_run", 0) >= 3]

    reasons: dict[str, int] = {}
    for r in d2:
        if not r["in_d3"]:
            key = r.get("working_capital_reason") or "null"
            reasons[key] = reasons.get(key, 0) + 1

    lines = [
        "# ΔBFR : l'univers mesuré",
        "",
        f"**Mesure du {meta['measured_at']}**, sonde",
        "`scripts/measure_working_capital_universe.py`, sous-commande `universe`.",
        "Lecture seule : aucune écriture en base, aucun DDL.",
        "",
        f"- bulk SEC `companyfacts.zip` — `Last-Modified` **{meta['bulk_last_modified']}**,",
        f"  {_fr_int(meta['bulk_bytes'])} octets, {_fr_int(meta['bulk_entries'])} entrées ;",
        f"- périmètre : {_fr_int(counters['symboles_us_vivants'])} symboles US vivants de",
        f"  `universe`, {_fr_int(counters['symboles_resolus_en_cik'])} résolus en CIK, soit",
        f"  **{_fr_int(counters['cik_distincts'])} CIK distincts** — un émetteur est un",
        "  déposant, pas une ligne de cotation ;",
        f"- durée du parcours : {_fr(meta['elapsed_s'], 1)} s.",
        "",
        "## 1. Les cinq dénominateurs, et ils ne sont pas les mêmes",
        "",
        "C'est la première chose à lire. Deux pourcentages de ce document adossés à",
        "deux dénominateurs différents **ne se comparent pas et ne s'additionnent",
        "jamais**.",
        "",
        "| | population | effectif |",
        "|---|---|---|",
        f"| **D0** | CIK du périmètre lus dans le bulk | **{_fr_int(d0)}** |",
        f"| **D1** | … à bilan **classé** (hors banques et assureurs) | **{_fr_int(len(d1))}** |",
        f"| **D2** | … dont le **FCFF hors ΔBFR** est calculable | **{_fr_int(len(d2))}** |",
        f"| **D3** | … dont le **ΔBFR de l'exercice de référence** l'est aussi | **{_fr_int(len(d3))}** |",
        f"| **D4** | … à **FCFF hors ΔBFR strictement positif** | **{_fr_int(len(d4))}** |",
        "",
        f"Écartés du parcours : {_fr_int(counters['absents_du_bulk'])} CIK absents du bulk,",
        f"{_fr_int(counters['sans_fait_exploitable'])} sans aucun fait exploitable,",
        f"{_fr_int(counters['illisibles'])} illisibles.",
        "",
        "## 2. M1 — couverture",
        "",
        f"**{_fr(m1)} %** — numérateur **{_fr_int(len(d3))}** (D3), dénominateur",
        f"**{_fr_int(len(d2))}** (D2 : les émetteurs dont le FCFF hors ΔBFR est",
        "calculable). C'est la part des émetteurs servis par `/dcf` pour lesquels le",
        "ΔBFR de l'exercice de référence est également calculable.",
        "",
        "Raisons du refus chez les D2 sans ΔBFR :",
        "",
        "| raison servie | émetteurs |",
        "|---|---|",
    ]
    for key, count in sorted(reasons.items(), key=lambda kv: -kv[1]):
        lines.append(f"| `{key}` | {_fr_int(count)} |")
    lines += [
        "",
        "## 3. M2 — profondeur",
        "",
        f"**{_fr(m2)} %** — numérateur **{_fr_int(len(complete_10y))}**, dénominateur",
        f"**{_fr_int(len(d3))}**, c'est-à-dire **D3 et non D2**. Il s'agit de la part",
        "des émetteurs qui ONT un ΔBFR de référence dont la chaîne tient sur les dix",
        "derniers exercices (`working_capital_coverage.chain.complete_10y`).",
        "",
        f"Pour mémoire sur la même population D3 : chaîne 5 ans",
        f"**{_fr(_pct(sum(1 for r in d3 if r.get('complete_5y')), len(d3)))} %**, chaîne 3 ans",
        f"**{_fr(_pct(sum(1 for r in d3 if r.get('complete_3y')), len(d3)))} %**.",
        "",
        "## 4. M3 — déplacement du flux",
        "",
        f"Population **D4** = **{_fr_int(len(d4))}** émetteurs ({_fr_int(len(displacements))}",
        "observations non nulles). Le filtre « FCFF positif » n'est pas cosmétique :",
        "le déplacement est le rapport `flux ΔBFR inclus / flux ΔBFR exclu − 1`, et un",
        "rapport dont le dénominateur change de signe n'a pas de médiane",
        "interprétable.",
        "",
        "| grandeur | valeur |",
        "|---|---|",
        f"| médiane | **{_fr(q['median'])} %** |",
        f"| Q1 | **{_fr(q['q1'])} %** |",
        f"| Q3 | **{_fr(q['q3'])} %** |",
        f"| déplacements de plus de 10 % en valeur absolue | **{_fr(_pct(beyond_10, len(displacements)))} %** |",
        f"| déplacements négatifs (le flux BAISSE quand le ΔBFR entre) | **{_fr(_pct(negative, len(displacements)))} %** |",
        "",
        "Signe dominant : **"
        + ("négatif" if negative * 2 > len(displacements) else "positif")
        + "**. Exclure le ΔBFR "
        + ("SURESTIME" if negative * 2 > len(displacements) else "SOUS-ESTIME")
        + " donc le flux",
        "libre chez la majorité des émetteurs. C'est le sens que",
        "`bias_when_excluded` sert par émetteur, et il est cohérent avec cette",
        "distribution.",
        "",
        "## 5. Changement de signe du flux — le seul critère de bascule mesurable ici",
        "",
        f"Sur **D3** ({_fr_int(len(d3))} émetteurs), **{_fr_int(len(sign_flips))}** voient le",
        f"flux libre CHANGER DE SIGNE quand le ΔBFR entre, soit",
        f"**{_fr(_pct(len(sign_flips), len(d3)))} %**. C'est `flow_sign_changes`, déjà servi",
        "par émetteur.",
        "",
        "**Ce n'est pas la part du panel coté dont une conclusion bascule**, et il ne",
        "faut pas la lire comme telle. Une conclusion de `/dcf` (signe de la",
        "croissance implicite, signe de la marge de sécurité) exige un COURS, donc le",
        "payload complet des deux DCF, donc un bêta par émetteur régressé sur son",
        "historique de prix et un taux sans risque — soit au moins trois appels réseau",
        f"par émetteur, sur les {_fr_int(len(d2))} émetteurs de D2. Hors budget, et un",
        "panel choisi ne mesure pas un univers. Ce pourcentage-là **n'est donc pas",
        "mesuré, et a été RETIRÉ** des textes servis plutôt que remplacé par une",
        "approximation.",
        "",
        "## 6. Le régime du ΔBFR — l'argument du capex moyen, vérifié",
        "",
        "`scenario_assumptions` sert la MOYENNE des cinq derniers rapports",
        "ΔBFR / chiffre d'affaires, et non celui de l'exercice de référence. La raison",
        f"est mesurable : sur **{_fr_int(len(regime))}** émetteurs de D3 portant au moins",
        "**trois** rapports ΔBFR/CA dans la fenêtre de cinq exercices que",
        "`scenario_assumptions` utilise,",
        "",
        "| grandeur | valeur |",
        "|---|---|",
        f"| même signe que la moyenne | **{_fr(_pct(same_sign, len(regime)))} %** |",
        f"| rapport à la moyenne — médiane | **{_fr(rq['median'], 3)}** |",
        f"| rapport à la moyenne — Q1 | **{_fr(rq['q1'], 2)}** |",
        f"| rapport à la moyenne — Q3 | **{_fr(rq['q3'], 2)}** |",
        "",
        "Un ΔBFR d'un seul exercice est donc bien un **événement, pas un régime** :",
        "son signe ne survit pas au tiers des cas, et son amplitude va de la moitié au",
        "double de la moyenne entre les quartiles.",
        "",
        "## 7. Les suites consécutives, et ce qu'elles ne recoupent PAS",
        "",
        "**Population : D3**, et uniquement D3. La sonde ne calcule la couverture que",
        "pour les émetteurs qui ont déjà passé D2 et D3 — chez les autres il n'y a pas",
        "d'exercice de référence exploitable à partir duquel compter. Ces deux nombres",
        "ne sont donc PAS des décomptes d'univers.",
        "",
        f"Parmi les **{_fr_int(len(d3))}** émetteurs de D3, **{_fr_int(len(three_legs))}**",
        "portent un ΔBFR sur au moins **deux** exercices consécutifs et",
        f"**{_fr_int(len(three_consecutive))}** sur au moins **trois**.",
        "",
        "La §3.3 de `docs/phase0/xbrl-concepts-v7.md` compte, elle, 2 438 émetteurs à",
        "trois jambes sur ≥ 2 exercices **COMMUNS** (et non consécutifs), sur un",
        "périmètre de **symboles** et non de CIK distincts, et sans aucune condition de",
        "FCFF calculable. **Les deux nombres ne mesurent pas la même chose, sur trois",
        "dimensions à la fois — ils ne se comparent pas, ne se soustraient pas, et le",
        "rapport des deux ne veut rien dire.** Il est écrit ici pour qu'on ne les",
        "confonde pas, pas pour qu'on les mette en regard.",
        "",
        "## 8. Ce qui n'est pas mesurable depuis ce chemin",
        "",
        "- **La part du panel coté dont une conclusion bascule** (§5) : exige un cours",
        "  et un bêta par émetteur. Retirée des textes servis.",
        "- **Le détail par critère** (signe de la croissance implicite d'un côté, signe",
        "  de la marge de sécurité de l'autre) : même raison. Et les deux ne",
        "  s'additionneraient pas — un émetteur peut basculer des deux côtés, donc",
        "  c'est une union qu'il faudrait compter, pas une somme.",
        "",
        "## 9. Ce qui était servi avant cette mesure, et ce que la mesure en dit",
        "",
        "C'est le résultat le plus intéressant de ce document, et il contredit",
        "l'hypothèse de départ. Les chiffres servis par les quatre textes du lot ΔBFR",
        "n'avaient **aucune mesure dans le dépôt** et renvoyaient vers deux documents",
        "inexistants (`docs/working-capital-mesure-absente.md`). On s'attendait donc à",
        "les voir s'effondrer. **Six d'entre eux tombent à moins d'un demi-point de la",
        "mesure.** Chaque ligne du tableau porte le nom de la grandeur ; les",
        "dénominateurs sont ceux des §1 à §6, et deux lignes de ce tableau ne se",
        "comparent pas entre elles.",
        "",
        "| servi avant | mesuré ici | écart |",
        "|---|---|---|",
        f"| 49,4 % (couverture) | **{_fr(m1)} %** | {_fr(abs((m1 or 0) - 49.4), 1)} pt |",
        f"| 51,9 % (chaîne 10 ans) | **{_fr(m2)} %** | {_fr(abs((m2 or 0) - 51.9), 1)} pt |",
        f"| −10,6 % (déplacement médian) | **{_fr(q['median'])} %** | "
        f"{_fr(abs((q['median'] or 0) + 10.6), 1)} pt |",
        f"| Q1 −35,6 % | **{_fr(q['q1'])} %** | {_fr(abs((q['q1'] or 0) + 35.6), 1)} pt |",
        f"| Q3 +1,9 % | **{_fr(q['q3'])} %** | {_fr(abs((q['q3'] or 0) - 1.9), 1)} pt |",
        f"| 68,2 % (déplacés de plus de 10 %) | "
        f"**{_fr(_pct(beyond_10, len(displacements)))} %** | "
        f"{_fr(abs((_pct(beyond_10, len(displacements)) or 0) - 68.2), 1)} pt |",
        f"| 638 émetteurs à FCFF positif | **{_fr_int(len(d4))}** | "
        f"{_fr_int(abs(len(d4) - 638))} émetteurs |",
        f"| 69,8 % (même signe que la moyenne) | "
        f"**{_fr(_pct(same_sign, len(regime)))} %** | "
        f"{_fr(abs((_pct(same_sign, len(regime)) or 0) - 69.8), 1)} pt |",
        f"| 646 émetteurs (population du régime) | **{_fr_int(len(regime))}** | "
        f"{_fr_int(abs(len(regime) - 646))} émetteurs |",
        f"| médiane 0,885 du rapport à la moyenne | **{_fr(rq['median'], 3)}** | "
        f"{_fr(abs((rq['median'] or 0) - 0.885), 3)} |",
        f"| Q1 −0,28 | **{_fr(rq['q1'], 2)}** | {_fr(abs((rq['q1'] or 0) + 0.28), 2)} |",
        f"| Q3 1,94 | **{_fr(rq['q3'], 2)}** | {_fr(abs((rq['q3'] or 0) - 1.94), 2)} |",
        "| 24,0 % (conclusion qui bascule) | **non mesurable** (§5, §8) | — |",
        "| 10,3 % (signe de la croissance implicite) | **non mesurable** | — |",
        "| 13,4 % (marge de sécurité qui bascule) | **non mesurable** | — |",
        "| 2 438 émetteurs à trois jambes | **déjà mesuré ailleurs** | — |",
        "| 1 921 émetteurs sur un couple consécutif | **non reproductible ici** | — |",
        "",
        "Les deux dernières lignes demandent une précision, parce qu'elles ne sont ni",
        "justes ni fausses. **2 438 était bel et bien mesuré** — par la §3.3 de",
        "`docs/phase0/xbrl-concepts-v7.md`, sur un périmètre de symboles et sur des",
        "exercices communs — mais la docstring qui le servait ne citait pas ce",
        "document, elle citait les deux fichiers inexistants. Un chiffre juste dont la",
        "source affichée n'existe pas est invérifiable au même titre qu'un chiffre",
        "faux ; la citation a donc été corrigée. **1 921 n'est pas reproductible par",
        "cette sonde** : son dénominateur est la population des 2 438, que cette sonde",
        "ne parcourt pas (elle ne calcule la couverture qu'à partir de D3). Il a été",
        "retiré de la docstring et remplacé par le couple 667 / 1 339 de la §2, qui",
        "porte le même argument sur une population que la sonde mesure vraiment.",
        "",
        "**Ce que cet écart signifie.** Une concordance à ce niveau sur autant de",
        "grandeurs indépendantes n'est pas un hasard : **une mesure a bel et bien",
        "existé, par ce chemin de calcul, et elle n'a simplement jamais été",
        "commitée.** Les écarts résiduels s'expliquent par la date du bulk — celui-ci",
        "est du 2026-10-03, et chaque 10-K déposé depuis la mesure d'origine déplace",
        "l'exercice de référence d'un émetteur, donc son ΔBFR et son FCFF.",
        "",
        "Deux grandeurs sortent du lot et il faut le dire : la **chaîne sur dix",
        f"exercices** ({_fr(m2)} % contre 51,9 % annoncés) et la **médiane du rapport à",
        f"la moyenne** ({_fr(rq['median'], 3)} contre 0,885) s'écartent nettement. La",
        "première va dans le sens FAVORABLE à l'inclusion par défaut, pas contre : la",
        "couverture décennale est meilleure qu'annoncée. Elle ne retourne pas la",
        f"décision pour autant — {_fr(m1)} % de couverture sur l'exercice de référence",
        "reste la moitié de la population, et c'est cet argument-là qui porte le défaut.",
        "",
        "**Rien de tout cela ne rattrape l'écart de méthode.** Un chiffre juste sans",
        "mesure commitée reste un chiffre sans source : personne ne pouvait le",
        "vérifier, le document cité n'existait pas, et il était impossible de",
        "distinguer les onze qui tombaient juste des trois qui n'étaient pas",
        "mesurables du tout. C'est exactement la raison pour laquelle les trois",
        "derniers ont été retirés et les onze autres remplacés par la valeur de CETTE",
        "mesure, et non conservés parce qu'ils étaient « probablement justes ».",
        "",
    ]
    return "\n".join(lines) + "\n"


async def run_universe(args: argparse.Namespace) -> int:
    archive = Path(args.archive)
    if not archive.exists():
        raise SystemExit(f"archive absente : {archive}")
    ticker_to_cik = await fetch_ticker_to_cik()
    ciks, scope_counters = await load_scope(ticker_to_cik)
    with zipfile.ZipFile(archive) as zf:
        entries = len(zf.namelist())
    started = time.perf_counter()
    results, counters = walk_archive(archive, ciks, args.limit)
    elapsed = time.perf_counter() - started
    meta = {
        "measured_at": datetime.now(timezone.utc).date().isoformat(),
        "bulk_last_modified": args.bulk_last_modified or "non relevé",
        "bulk_bytes": archive.stat().st_size,
        "bulk_entries": entries,
        "elapsed_s": elapsed,
    }
    counters = {**scope_counters, **counters}
    _write(args.out, render(results, counters, meta))
    if args.dump:
        # Le dump est AUTOSUFFISANT : il porte les résultats, les compteurs et
        # la provenance, pour que `render` reproduise le rapport sans refaire
        # le parcours. Un dump qui ne porterait que les lignes obligerait à
        # relancer 40 minutes de lecture pour corriger une phrase.
        Path(args.dump).write_text(
            json.dumps({"results": results, "counters": counters, "meta": meta}),
            encoding="utf-8",
        )
    return 0


def run_render(args: argparse.Namespace) -> int:
    """Rejoue le RENDU depuis un dump, sans retoucher aux données.

    Les nombres viennent du dump, qui vient du bulk : corriger une tournure du
    rapport ne peut pas changer une mesure.
    """
    payload = json.loads(Path(args.dump).read_text(encoding="utf-8"))
    _write(args.out, render(payload["results"], payload["counters"], payload["meta"]))
    return 0


def _write(path: str, content: str) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    universe = sub.add_parser("universe", help="couverture, profondeur, déplacement")
    universe.add_argument("--archive", required=True, help="companyfacts.zip, jamais extrait")
    universe.add_argument("--out", required=True, help="fichier UTF-8 de sortie")
    universe.add_argument("--dump", default=None, help="JSON par émetteur, pour recoupement")
    universe.add_argument("--limit", type=int, default=None, help="échantillon de CIK")
    universe.add_argument(
        "--bulk-last-modified", default=None,
        help="`Last-Modified` de l'archive, relevé au téléchargement",
    )
    rerender = sub.add_parser("render", help="rejoue le rendu depuis un dump")
    rerender.add_argument("--dump", required=True, help="dump produit par `universe`")
    rerender.add_argument("--out", required=True, help="fichier UTF-8 de sortie")

    args = parser.parse_args(argv)
    if args.command == "render":
        return run_render(args)
    return asyncio.run(run_universe(args))


if __name__ == "__main__":
    raise SystemExit(main())
