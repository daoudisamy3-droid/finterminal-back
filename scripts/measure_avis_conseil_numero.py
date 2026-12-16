"""Phase 0 de D212-2 - l'avis du conseil, attribue au numero de la resolution.

Protocole et criteres : `docs/phase0/avis-conseil-numero.md`, ecrits avant la
premiere lecture.

    python -m scripts.measure_avis_conseil_numero --fetch dev    # lit la SEC
    python -m scripts.measure_avis_conseil_numero --fetch neuf   # une seule fois
    python -m scripts.measure_avis_conseil_numero --fetch neuf2  # idem, apres la section 6
    python -m scripts.measure_avis_conseil_numero --fetch neuf3  # idem, apres la section 8
    python -m scripts.measure_avis_conseil_numero                # rejoue la regle

Les textes (plusieurs centaines de Ko chacun) restent dans `mesures/`, hors du
depot ; les comptes et les extraits vont dans `docs/phase0/`. Sortie 3 sans rien
ecrire si `EDGAR_IDENTITY` manque, si un document reste illisible pour une cause
reseau, ou si aucun texte n'a ete lu.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from types import ModuleType

from scripts import measure_recommandation_conseil as d207

ROOT = Path(__file__).resolve().parents[1]
PHASE0 = ROOT / "docs" / "phase0"
TEXTS = ROOT / "mesures" / "avis-conseil"
CONTROL = {"KO (controle)": "0001104659-26-028215"}
NEW_QUARTER = "2026/QTR1"
PANELS = ("dev", "neuf", "neuf2", "neuf3")
LAST_QUARTER = "2025/QTR2"


def _targets(name: str) -> dict[str, str]:
    if name != "dev":
        d207.PANELS["d212"] = [LAST_QUARTER if name == "neuf3" else NEW_QUARTER]
        first = d207._panel("d212")
        if name != "neuf2":
            return first
        # Deux fois plus de rangs : un sur deux retombe sur le premier panel, l'autre est neuf.
        size, d207.SIZE = d207.SIZE, 2 * d207.SIZE
        try:
            both = d207._panel("d212")
        finally:
            d207.SIZE = size
        return {who: acc for who, acc in both.items() if acc not in first.values()}
    targets = dict(CONTROL)
    for part in ("dev", "neuf"):
        frozen = json.loads(
            (PHASE0 / f"recommandation-conseil-{part}-brut.json").read_text(encoding="utf-8"))
        targets |= {who: row["accession"] for who, row in frozen["symbols"].items()}
    return targets


def fetch(name: str) -> int:
    import edgar

    TEXTS.mkdir(parents=True, exist_ok=True)
    listing = TEXTS / f"{name}.json"
    if not listing.exists():
        listing.write_text(json.dumps(_targets(name), ensure_ascii=False), encoding="utf-8")
    missing = []
    for who, accession in json.loads(listing.read_text(encoding="utf-8")).items():
        path = TEXTS / f"{accession}.txt"
        for attempt in range(3):
            if path.exists():
                break
            try:
                path.write_text(edgar.find(accession).text() or "", encoding="utf-8")
            except Exception as exc:  # noqa: BLE001 - relu, puis nomme
                sys.stderr.write(f"{accession} {type(exc).__name__}\n")
                time.sleep(5 * (attempt + 1))
        if not path.exists():
            missing.append(who)
    if missing:
        sys.stderr.write(f"illisibles : {len(missing)} (relancer)\n")
        return 3
    return 0


def _read(text: str, governance: ModuleType) -> dict[int, dict]:
    """Les resolutions lues par une copie neuve d'edgartools, sous la regle de `governance`."""
    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    extractor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(extractor)
    governance.read_board_sentence(extractor)
    return {p.number: {"description": p.description, "type": p.proposal_type,
                       "avis": p.board_recommendation}
            for p in extractor.extract_voting_proposals(text)}


def freeze_before(name: str, path: str) -> None:
    """Fige ce que servait le code d'avant, lu dans une copie de son `governance.py`."""
    spec = importlib.util.spec_from_file_location("governance_avant", path)
    before = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(before)
    frozen = {acc: {n: row["avis"] for n, row in
                    _read((TEXTS / f"{acc}.txt").read_text(encoding="utf-8"), before).items()}
              for acc in json.loads((TEXTS / f"{name}.json").read_text(encoding="utf-8")).values()}
    (PHASE0 / f"avis-conseil-numero-{name}-avant.json").write_text(
        json.dumps(frozen), encoding="utf-8")


def report(name: str) -> dict:
    from app.services import governance

    count = {"depots": 0, "resolutions": 0, "avant": 0, "apres": 0, "contre_avant": 0,
             "contre_apres": 0, "gagnees": 0, "perdues": 0, "inversees": 0}
    lines = []
    frozen = json.loads(
        (PHASE0 / f"avis-conseil-numero-{name}-avant.json").read_text(encoding="utf-8"))
    targets = json.loads((TEXTS / f"{name}.json").read_text(encoding="utf-8"))
    for who, accession in targets.items():
        text = (TEXTS / f"{accession}.txt").read_text(encoding="utf-8")
        before, after = frozen[accession], _read(text, governance)
        count["depots"] += 1
        said = governance.board_advice(text)
        for number, row in after.items():
            old, new = before[str(number)], row["avis"]
            count["resolutions"] += 1
            count["avant"] += old is not None
            count["apres"] += new is not None
            count["contre_avant"] += old == "AGAINST"
            count["contre_apres"] += new == "AGAINST"
            count["gagnees"] += old is None and new is not None
            count["perdues"] += old is not None and new is None
            count["inversees"] += None not in (old, new) and old != new
            if old != new or new == "AGAINST":
                lines.append({"titre": who, "depot": accession, "numero": number,
                              "type": row["type"], "description": row["description"][:110],
                              "avant": old, "apres": new,
                              "phrases": [" ".join(s.split())[:260]
                                          for _, s in said.get(number, [])][:3]})
    return {"count": count, "lignes": lines}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", choices=PANELS)
    parser.add_argument("--avant", help="copie du governance.py d'avant : fige ce qu'il sert")
    args = parser.parse_args()
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stderr.write("EDGAR_IDENTITY absente\n")
            return 3
        return fetch(args.fetch)
    names = [n for n in PANELS if (TEXTS / f"{n}.json").exists()]
    if not names:
        sys.stderr.write("aucun texte lu\n")
        return 3
    for name in names:
        if args.avant:
            freeze_before(name, args.avant)
        result = report(name)
        (PHASE0 / f"avis-conseil-numero-{name}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        sys.stdout.write(f"{name}: {json.dumps(result['count'])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
