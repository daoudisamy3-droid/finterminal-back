"""Lot 25-2 — quels champs changent entre deux lectures du MÊME appel ?

Panel : les transcriptions du poste (`~/.claude/projects/*/*.jsonl`), chaque
appel FinTerminal en HTTP 200 ; deux lectures consécutives du même (outil,
paramètres) font une paire, rangée par l'écart entre elles. Aucun réseau, aucune
base. Seuls des comptes et des NOMS de clés sont écrits : aucune valeur.

    python -m scripts.measure_rappel_volatils [--projects <dossier>]

Écrit `docs/phase0/rappel-volatils.json`. Codes : 0 mesuré ; 3 aucune paire
(rien d'écrit). Protocole et critères : `docs/phase0/rappel-volatils.md`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from scripts.replay_dossier import PROJECTS, VOLATILE_KEYS, _key, differences
from scripts.report_dossier import read_transcript

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "phase0" / "rappel-volatils.json"
LOT_KEYS = ("as_of", "fetched_at", "price")  # ceux que le texte du lot nomme
BUCKETS = (("10 min", 600), ("24 h", 86400), ("plus", float("inf")))
TOP = 40
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def leaf_key(path: str) -> str:
    """Le dernier NOM de clé d'un chemin ; un indice, un ticker ou une date n'en est pas un."""
    for part in reversed(path.split(".")):
        if _NAME.match(part) and not part.isupper():
            return part
    return "(racine)"


def readings(projects: Path) -> list[dict[str, Any]]:
    out = []
    for path in sorted(projects.glob("*/*.jsonl")):
        try:
            calls = read_transcript(path)["calls"]
        except (OSError, UnicodeDecodeError):
            continue
        out += [c for c in calls
                if c.get("received") is not None and c.get("http_status") == 200 and c.get("received_at")]
    return out


def pairs(calls: list[dict[str, Any]]) -> list[tuple[str, str, Any, Any]]:
    by_key: dict[tuple[str, str], list[tuple[datetime, Any]]] = {}
    for call in calls:
        by_key.setdefault(_key(call), []).append((datetime.fromisoformat(call["received_at"]), call["received"]))
    out = []
    for (tool, _), seen in by_key.items():
        seen.sort(key=lambda item: item[0])
        for (t0, a), (t1, b) in zip(seen, seen[1:]):
            gap = (t1 - t0).total_seconds()
            out.append((tool, next(name for name, limit in BUCKETS if gap <= limit), a, b))
    return out


def measure(found: list[tuple[str, str, Any, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for bucket, _ in BUCKETS:
        here = [(tool, a, b) for tool, name, a, b in found if name == bucket]
        keys: Counter[str] = Counter()
        tools: Counter[str] = Counter()
        stable = {"sans_masque": 0, "masque_du_lot": 0, "masque_retenu": 0}
        for tool, a, b in here:
            raw, _n = differences(a, b, ())
            keys.update({leaf_key(d["path"]) for d in raw})
            for label, mask in (("sans_masque", ()), ("masque_du_lot", LOT_KEYS), ("masque_retenu", VOLATILE_KEYS)):
                left, _n = differences(a, b, mask)
                stable[label] += not left
                if label == "masque_retenu" and left:
                    tools[tool] += 1
        result[bucket] = {
            "paires": len(here),
            "stables": stable,
            "cles_qui_changent": dict(keys.most_common(TOP)),
            "outils_encore_en_mouvement": dict(tools.most_common(TOP)),
        }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--projects", default=str(PROJECTS))
    args = parser.parse_args(argv)
    calls = readings(Path(args.projects))
    found = pairs(calls)
    if not found:
        sys.stdout.write("aucune paire : rien d'ecrit\n")
        return 3
    result = {"lectures": len(calls), "masque_retenu": sorted(VOLATILE_KEYS), "par_ecart": measure(found)}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for bucket, data in result["par_ecart"].items():
        sys.stdout.write(f"{bucket}: {data['paires']} paires, stables {data['stables']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
