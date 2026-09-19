"""Extraction des fixtures RÉELLES de `cik_resolution` (le CIK déclarant, v1).

Six tickers, six décisions nommées — c'est la règle du dépôt : une fixture qui
ne protège pas une décision n'ajoute que du poids.

| ticker | décision protégée |
|---|---|
| `XOM`  | substitution retenue — 138 points communs, **0 contredit** |
| `CLBK` | seconde substitution retenue — 344/344, une banque : la règle n'est pas taillée pour XOM |
| `NVRI` | **refus** malgré 341 accords : 116 contradictions, et la tolérance est zéro |
| `SHOT` | **refus** — 35 points communs, 0 accord (218 M$ d'actif contre 31 M$) |
| `GORO` | **refus** — ticker réattribué : l'index attache `GORO` aux deux, 0 point commun |
| `CNI`  | **refus** — l'index ne nomme que le CIK résolu : aucun candidat |

Deux sources, aucune inventée :

- les **companyfacts** viennent d'une archive bulk déjà téléchargée, comme
  `scripts/extract_xbrl_fixtures.py` — aucun appel sortant ;
- les **agrégats `entity_filter`** de l'index full-text viennent d'un appel par
  ticker à `efts.sec.gov`, sous `SEC_LIMITER`. Ils sont figés tels quels : ce
  sont eux qui portent l'attachement de ticker écrit par la SEC.

Réduction des companyfacts, et elle est conçue pour ne RIEN déplacer. Le
recoupement ne porte que sur les clés `(taxonomie, tag, unité, début, fin)`
PRÉSENTES DES DEUX CÔTÉS : tout ce qui est hors de cette intersection est du
poids sans garde. On garde donc, de chaque côté, toutes les lignes des clés
partagées, plus ce qui préserve les autres propriétés lues par les tests :

- côté CIK résolu, un recensement des formes déposées, pour que
  `xbrl_facts.forms_present` rende exactement la même liste (c'est elle qui
  distingue les trois causes de refus) ;
- côté candidat RETENU, les faits de rapport annuel des tags des chaînes de
  `CONCEPTS`, pour que les séries restent extractibles. Un candidat refusé
  n'est jamais parsé par le service : ses exercices ne sont pas figés.

Le script VÉRIFIE que la réduction ne change ni le recoupement ni la couverture
du candidat, et échoue sinon : une fixture réduite qui déplacerait le nombre
attendu ne testerait plus la mesure.

Usage :

    python -m scripts.extract_cik_resolution_fixtures --archive companyfacts.zip

Ré-extraire fait bouger les nombres attendus de `tests/test_cik_resolution.py`.
C'est voulu : un nombre attendu qui ne bouge pas quand la donnée bouge ne teste
rien.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from app.config import SEC_EDGAR_SEARCH_URL, SEC_RATE_LIMIT_PER_SEC
from app.services import cik_resolution, xbrl_facts
from app.services.rate_limiter import RateLimiter

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "cik_resolution"

# (ticker, CIK de company_tickers.json, décision attendue)
CASES: list[tuple[str, int, str]] = [
    ("XOM", 2115436, "substituted"),
    ("CLBK", 2115119, "substituted"),
    ("NVRI", 2104052, "refused_contradicted"),
    ("SHOT", 2104879, "refused_contradicted"),
    ("GORO", 1515964, "refused_no_common_facts"),
    ("CNI", 16868, "refused_no_candidate"),
]


def chain_tags() -> set[str]:
    tags: set[str] = set()
    for concept in xbrl_facts.CONCEPTS.values():
        for taxonomy in xbrl_facts.SUPPORTED_TAXONOMIES:
            tags.update(concept.chain(taxonomy))
    return tags


def fact_keys(facts: dict[str, Any]) -> set[tuple]:
    keys: set[tuple] = set()
    for taxonomy, tags in (facts.get("facts") or {}).items():
        for tag, body in (tags or {}).items():
            for unit, rows in (((body or {}).get("units")) or {}).items():
                for row in rows or []:
                    if row.get("val") is None or row.get("end") is None:
                        continue
                    keys.add((taxonomy, tag, unit, row.get("start"), row.get("end")))
    return keys


def _reduce(facts: dict[str, Any], keep) -> dict[str, Any]:
    out: dict[str, Any] = {
        "cik": facts.get("cik"),
        "entityName": facts.get("entityName"),
        "facts": {},
    }
    for taxonomy, tags in (facts.get("facts") or {}).items():
        for tag, body in (tags or {}).items():
            for unit, rows in (((body or {}).get("units")) or {}).items():
                kept = [
                    row
                    for row in rows or []
                    if keep(taxonomy, tag, unit, row)
                ]
                if not kept:
                    continue
                node = out["facts"].setdefault(taxonomy, {}).setdefault(
                    tag, {"label": body.get("label"), "units": {}}
                )
                node["units"][unit] = kept
    return out


def reduce_mapped(facts: dict[str, Any], shared: set[tuple]) -> dict[str, Any]:
    """Les clés partagées + un recensement des formes déposées.

    Le recensement garde `n - rang` lignes par forme, dans l'ordre réel des
    fréquences : `forms_present` classe par nombre décroissant, et un quota
    identique pour toutes les formes rendrait cet ordre arbitraire.
    """
    # Recensé exactement comme `forms_present` : seulement les taxonomies
    # extraites, et la forme normalisée. Compter `dei` ici déplacerait le
    # classement sans qu'aucun test ne le montre.
    census: Counter[str] = Counter()
    for taxonomy in xbrl_facts.SUPPORTED_TAXONOMIES:
        for body in ((facts.get("facts") or {}).get(taxonomy) or {}).values():
            for rows in (((body or {}).get("units")) or {}).values():
                for row in rows or []:
                    form = str(row.get("form") or "").strip().upper()
                    if form:
                        census[form] += 1
    ranked = census.most_common()
    quota = {form: len(ranked) - rank for rank, (form, _) in enumerate(ranked)}
    seen: Counter[str] = Counter()

    def keep(taxonomy, tag, unit, row) -> bool:
        key = (taxonomy, tag, unit, row.get("start"), row.get("end"))
        if key in shared:
            return True
        if taxonomy not in xbrl_facts.SUPPORTED_TAXONOMIES:
            return False
        form = str(row.get("form") or "").strip().upper()
        if form and seen[form] < quota.get(form, 0):
            seen[form] += 1
            return True
        return False

    return _reduce(facts, keep)


def reduce_candidate(
    facts: dict[str, Any], shared: set[tuple], keep_series: bool
) -> dict[str, Any]:
    """Les clés partagées, et les séries seulement quand elles seront lues.

    Un candidat que le recoupement refuse n'est jamais parsé par le service :
    figer ses vingt exercices n'ajouterait aucune garde, seulement des
    centaines de kilo-octets.
    """
    wanted_tags = chain_tags()

    def keep(taxonomy, tag, unit, row) -> bool:
        key = (taxonomy, tag, unit, row.get("start"), row.get("end"))
        if key in shared:
            return True
        return (
            keep_series
            and tag in wanted_tags
            and str(row.get("form") or "") in xbrl_facts.ANNUAL_REPORT_FORMS
        )

    return _reduce(facts, keep)


async def entity_filter_buckets(symbol: str) -> list[dict[str, Any]]:
    limiter = RateLimiter(SEC_RATE_LIMIT_PER_SEC)
    user_agent = os.environ.get("SEC_EDGAR_USER_AGENT")
    if not user_agent:
        raise SystemExit("SEC_EDGAR_USER_AGENT absent : l'index full-text est refusé")
    async with httpx.AsyncClient(
        timeout=45.0,
        headers={"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"},
    ) as client:
        for attempt in range(5):
            await limiter.acquire()
            resp = await client.get(
                SEC_EDGAR_SEARCH_URL,
                params={
                    "entityName": symbol.upper(),
                    "forms": ",".join(cik_resolution.ANNUAL_SEARCH_FORMS),
                },
            )
            if resp.status_code == 200:
                aggs = (resp.json().get("aggregations") or {}).get("entity_filter") or {}
                return list(aggs.get("buckets") or [])
            await asyncio.sleep(1.5 * (attempt + 1))
        raise SystemExit(f"index full-text : HTTP {resp.status_code} sur {symbol}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", default="companyfacts.zip")
    args = parser.parse_args()

    archive = Path(args.archive)
    if not archive.exists():
        raise SystemExit(f"archive introuvable : {archive}")
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(archive) as zf:
        members = set(zf.namelist())

        def facts_of(cik: int) -> dict[str, Any] | None:
            name = f"CIK{cik:010d}.json"
            if name not in members:
                return None
            return json.loads(zf.read(name))

        for symbol, mapped_cik, decision in CASES:
            mapped = facts_of(mapped_cik)
            if mapped is None:
                raise SystemExit(f"{symbol} : CIK {mapped_cik} absent de l'archive")
            buckets = asyncio.run(entity_filter_buckets(symbol))
            candidates = cik_resolution.candidates_from_entity_filter(
                buckets, symbol, f"{mapped_cik:010d}"
            )
            mapped_index = cik_resolution.latest_fact_index(mapped)
            mapped_keys = fact_keys(mapped)

            shared: set[tuple] = set()
            fulls: dict[str, dict[str, Any]] = {}
            for candidate in candidates[: cik_resolution.MAX_CANDIDATES]:
                full = facts_of(int(candidate["cik"]))
                if full is None:
                    continue
                fulls[candidate["cik"]] = full
                shared |= mapped_keys & fact_keys(full)

            small_mapped = reduce_mapped(mapped, shared)
            if xbrl_facts.forms_present(mapped) != xbrl_facts.forms_present(small_mapped):
                raise SystemExit(f"{symbol} : la réduction déplace les formes déposées")
            if (
                xbrl_facts.extract_fundamentals(small_mapped)["coverage"][
                    "concepts_with_data"
                ]
                != 0
            ):
                raise SystemExit(f"{symbol} : le CIK résolu réduit n'est plus muet")

            reduced: dict[str, Any] = {}
            for cik, full in fulls.items():
                before = cik_resolution.crosscheck(
                    mapped_index, cik_resolution.latest_fact_index(full)
                )
                small = reduce_candidate(full, shared, keep_series=before["passes"])
                after = cik_resolution.crosscheck(
                    cik_resolution.latest_fact_index(small_mapped),
                    cik_resolution.latest_fact_index(small),
                )
                if before != after:
                    raise SystemExit(
                        f"{symbol} : la réduction déplace le recoupement "
                        f"{before} -> {after}"
                    )
                if before["passes"]:
                    full_cover = xbrl_facts.extract_fundamentals(full)["coverage"]
                    small_cover = xbrl_facts.extract_fundamentals(small)["coverage"]
                    for field in ("concepts_with_data", "years_min", "years_max"):
                        if full_cover[field] != small_cover[field]:
                            raise SystemExit(
                                f"{symbol} : la réduction déplace {field} "
                                f"{full_cover[field]} -> {small_cover[field]}"
                            )
                reduced[cik] = small
            mapped = small_mapped

            payload = {
                "source": "SEC companyfacts bulk + efts.sec.gov entity_filter",
                "archive": archive.name,
                "extracted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "symbol": symbol,
                "decision": decision,
                "mapped_cik": f"{mapped_cik:010d}",
                "entity_search_buckets": buckets,
                "mapped_facts": mapped,
                "candidate_facts": reduced,
            }
            path = FIXTURES_DIR / f"{symbol}.json"
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
            )
            size = path.stat().st_size / 1024
            print(
                f"{symbol}: {len(candidates)} candidat(s), "
                f"{len(reduced)} figé(s), {size:.0f} Ko -> {path.name}"
            )


if __name__ == "__main__":
    main()
