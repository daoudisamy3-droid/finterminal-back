"""D40 : applique le critère de `docs/phase0/fiche-synthese.md` §9 aux refus figés.

Usage : python -m scripts.measure_fiche_synthese_refus
"""

from __future__ import annotations

import json
from pathlib import Path

FROZEN = Path(__file__).resolve().parents[1] / "docs/phase0/fiche-synthese-refus.json"


def main() -> int:
    data = json.loads(FROZEN.read_text(encoding="utf-8"))
    rows = data["non_200"]
    labelled_404 = [r for r in rows if r["http_status"] == 404 and r.get("error")]
    labelled_5xx = [r for r in rows if r["http_status"] >= 500 and r.get("error")]
    # Un manque durable se dit dans le `detail` : ici, un historique compte en seances.
    transient = [r for r in labelled_404 if "requises" not in r.get("detail", "")]
    answers = len(data["sheets"]) * data["tools_per_sheet"]
    print(f"fiches : {len(data['sheets'])}, reponses d'outils : {answers}")
    print(f"non-200 : {len(rows)}, 404 etiquetes : {len(labelled_404)}")
    print(f"5xx etiquetes : {len(labelled_5xx)}, 404 etiquetes passagers : {len(transient)}")
    passed = not labelled_5xx and not transient
    print("critere : " + ("passe" if passed else "tombe"))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
