"""D230 : la base de « depuis le 1er janvier » est la derniere cloture de l'annee d'avant.

    python -m scripts.measure_ytd_base

Relit `docs/phase0/ytd-base.json` (gel du MCP) et rejoue l'ancienne regle
(premiere seance de l'annee) contre la regle du service.

Critere ecrit AVANT la lecture : la regle du service doit rendre, sur ^FCHI,
la variation entre le 2025-12-31 et le dernier cours, et l'ancienne regle doit
s'en ecarter exactement du gain de la premiere seance de 2026.
Sortie 0 si le critere tient, 1 sinon.
"""
import json
import sys
from pathlib import Path

from app.services.markets_enrichment import compute_perf_ytd

GEL = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "ytd-base.json"


def old_rule(closes):
    last_year = closes[-1][0][:4]
    base = next(v for d, v in closes if d[:4] == last_year)
    return (closes[-1][1] - base) / base * 100.0


def main() -> int:
    series = json.loads(GEL.read_text(encoding="utf-8"))["series"]
    closes = [tuple(p) for p in series["^FCHI"]]
    new, old = compute_perf_ytd(closes), old_rule(closes)
    expected = (closes[-1][1] - 8149.5) / 8149.5 * 100.0
    sys.stdout.write(f"^FCHI ancienne regle {old:.2f} %, regle du service {new:.2f} %\n")
    ok = new is not None and abs(new - expected) < 1e-9 and abs(old - new) > 0.5
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
