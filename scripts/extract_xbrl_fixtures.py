"""Extraction des fixtures RÉELLES de `xbrl_facts` (taxonomie IFRS, devises, v4).

Fige sur disque des extraits RÉDUITS de companyfacts réels, lus dans une
archive `companyfacts.zip` déjà téléchargée — celle que
`scripts/refresh_bulk_facts.py --archive` réutilise. Aucun appel réseau : le
script ne fait qu'ouvrir un ZIP local.

Réduction, pour tenir en quelques centaines de Ko :

- seuls les tags des chaînes de `xbrl_facts.CONCEPTS` sont gardés ;
- seuls les faits des rapports annuels (`ANNUAL_REPORT_FORMS`) sont gardés,
  plus quelques faits trimestriels pour que le filtre de forme reste exercé.

La réduction ne change ni la taxonomie principale ni la devise de ces
émetteurs : mesuré sur les 7 007 émetteurs du bulk, les tags des chaînes
seuls tranchent comme le dépôt complet dans 7 005 cas, et les deux écarts
(AIB, AVPMF) ne sont pas dans la liste ci-dessous.

Usage :

    python -m scripts.extract_xbrl_fixtures --archive companyfacts.zip

Ré-extraire change les nombres attendus de `tests/test_xbrl_ifrs.py` : c'est
voulu. Une fixture qui bouge doit se voir.
"""

from __future__ import annotations

import argparse
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from app.services import xbrl_facts

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "xbrl"
QUALITY_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "quality"

# Chaque émetteur protège une décision précise (cf. docs/xbrl-ifrs-concepts.md).
ISSUERS: dict[str, int] = {
    "RIO": 863064,     # IFRS, USD — le 404 d'origine
    "SAP": 1000184,    # IFRS, EUR + quelques faits USD
    "BHP": 811809,     # IFRS avec 56 tags us-gaap résiduels
    "TM": 1094517,     # us-gaap 2007-2020 puis IFRS, JPY + traductions USD
    "DEO": 835403,     # changement de devise de présentation GBP -> USD
    "EQNR": 1140625,   # dividendes : tag « part du groupe » incohérent
    "ASML": 937966,    # us-gaap en EUR
    "AAPL": 320193,    # D&A : ligne de flux sous …AccretionNet en 2015-2017
    "JNJ": 200406,     # R&D sous …ExcludingAcquiredInProcessCost
    "EOG": 821189,     # intérêts : composante plus grande que le total
    "GE": 40545,       # créances : ReceivablesNetCurrent plus large
    "WMT": 104169,     # intérêts et créances : null honnête
}

# Le défaut d'ENTITÉ, en deux fixtures qu'il faut lire ensemble (v7).
#
# `company_tickers.json` fait correspondre `XOM` au CIK 2115436, créé en 2025 :
# il DÉPOSE bien en us-gaap, donc il passe la gate de taxonomie, mais ses seuls
# faits viennent de 10-Q et de POSASR — aucune série. Les dix-neuf exercices
# d'ExxonMobil vivent sous le CIK 34088, que la table ne cite plus.
#
# Les deux sont figés parce que l'un sans l'autre ne prouve rien : le premier
# seul se lirait « émetteur sans données », ce qui est exactement l'affirmation
# fausse que le refus `entity_without_xbrl_facts` existe pour ne plus servir.
ENTITY_ISSUERS: dict[str, int] = {
    "XOM_mapped": 2115436,   # le CIK servi par company_tickers.json : muet
    "XOM_filer": 34088,      # le CIK qui publie les comptes : 2006-2025
}

# Émetteurs des tests des scores de qualité (`tests/test_quality_scores.py`),
# gardés sur TOUS les concepts : un score en croise une dizaine. RIO vient de
# la liste ci-dessus, déjà complète.
QUALITY_ISSUERS: dict[str, int] = {
    "AAPL": 320193,    # référence us-gaap, exercice décalé (septembre)
    "CAT": 18230,      # industriel, Altman Z d'origine
    "JPM": 19617,      # banque : bilan non classé, `not_applicable`
}

# Émetteurs US gardés sur quelques concepts seulement : ils ne servent qu'à un
# poste précis, et leurs extraits complets pesaient 250 Ko chacun. `assets`
# reste toujours, pour que le profil (taxonomie, devise) ait de quoi trancher.
FOCUS: dict[str, tuple[str, ...]] = {
    "AAPL": ("depreciation_amortization", "short_term_borrowings", "revenues"),
    "JNJ": ("research_and_development",),
    # `capex` depuis la v7 : EOG est le cas mesuré du tag englobant
    # (`…OilAndGasPropertyAndEquipment`, 6 115 M$) contre sa composante
    # d'acquisition (`…OilAndGasProperty`, 269 M$).
    "EOG": ("interest_expense", "capex"),
    "GE": ("accounts_receivable",),
    "WMT": ("interest_expense", "accounts_receivable", "share_based_compensation"),
}

# Faits trimestriels conservés par tag : de quoi exercer le filtre de forme.
_QUARTERLY_SAMPLE = 2


def _chain_tags(focus: tuple[str, ...] | None = None) -> dict[str, set[str]]:
    tags: dict[str, set[str]] = {t: set() for t in xbrl_facts.SUPPORTED_TAXONOMIES}
    names = (focus + ("assets",)) if focus else tuple(xbrl_facts.CONCEPTS)
    for concept in (xbrl_facts.CONCEPTS[n] for n in names):
        for taxonomy in xbrl_facts.SUPPORTED_TAXONOMIES:
            tags[taxonomy].update(concept.chain(taxonomy))
    return tags


def reduce_facts(facts: dict, focus: tuple[str, ...] | None = None) -> dict:
    keep = _chain_tags(focus)
    out_facts: dict = {}
    for taxonomy, nodes in (facts.get("facts") or {}).items():
        if taxonomy not in keep:
            continue
        reduced: dict = {}
        for tag, node in nodes.items():
            if tag not in keep[taxonomy]:
                continue
            units: dict = {}
            for unit, rows in (node.get("units") or {}).items():
                annual = [r for r in rows if r.get("form") in xbrl_facts.ANNUAL_REPORT_FORMS]
                other = [r for r in rows if r.get("form") not in xbrl_facts.ANNUAL_REPORT_FORMS]
                kept = annual + other[:_QUARTERLY_SAMPLE]
                if kept:
                    units[unit] = [
                        {k: r[k] for k in ("start", "end", "val", "accn", "fy", "fp", "form", "filed") if k in r}
                        for r in kept
                    ]
            if units:
                reduced[tag] = {"units": units}
        out_facts[taxonomy] = reduced
    return {"cik": facts.get("cik"), "entityName": facts.get("entityName"), "facts": out_facts}


def extract(archive: Path) -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
    with zipfile.ZipFile(archive) as zf:
        for symbol, cik in ISSUERS.items():
            facts = json.loads(zf.read(f"CIK{cik:010d}.json"))
            payload = reduce_facts(facts, FOCUS.get(symbol))
            payload["_fixture"] = {
                "symbol": symbol,
                "concepts": list(FOCUS.get(symbol) or ()) or "all",
                "source": "SEC companyfacts.zip (réduit)",
                "extracted_at": stamp,
            }
            path = FIXTURES_DIR / f"{symbol}.json"
            path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            print(f"{symbol}: {path.stat().st_size / 1024:.0f} Ko")
        for symbol, cik in ENTITY_ISSUERS.items():
            facts = json.loads(zf.read(f"CIK{cik:010d}.json"))
            payload = reduce_facts(facts)
            payload["_fixture"] = {
                "symbol": symbol,
                "cik": cik,
                "concepts": "all",
                "source": "SEC companyfacts.zip (réduit)",
                "extracted_at": stamp,
            }
            path = FIXTURES_DIR / f"{symbol}.json"
            path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            print(f"{symbol}: {path.stat().st_size / 1024:.0f} Ko")
        QUALITY_DIR.mkdir(parents=True, exist_ok=True)
        for symbol, cik in QUALITY_ISSUERS.items():
            facts = json.loads(zf.read(f"CIK{cik:010d}.json"))
            payload = reduce_facts(facts)
            payload["_fixture"] = {
                "symbol": symbol,
                "concepts": "all",
                "source": "SEC companyfacts.zip (réduit)",
                "extracted_at": stamp,
            }
            path = QUALITY_DIR / f"{symbol}.json"
            path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            print(f"quality/{symbol}: {path.stat().st_size / 1024:.0f} Ko")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    extract(parser.parse_args().archive)


if __name__ == "__main__":
    main()
