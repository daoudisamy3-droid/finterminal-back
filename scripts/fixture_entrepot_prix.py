"""Fixture de `tests/test_entrepot_prix.py`, tirée de la collecte RÉELLE de R118.

    python -m scripts.fixture_entrepot_prix      # poste : SEC_EDGAR_USER_AGENT posée

Lit `mesures/entrepot/brut.parquet` (Yahoo, 2026-12-28, gitignoré, écrit par
`scripts/measure_entrepot_prix.py --fetch`) et la liste de la SEC, et écrit
dans `tests/fixtures/entrepot_prix/` :

- `titres.json` : les lignes de l'univers (règle de R118) des quatre titres ;
- `seances.csv` : leurs séances du 2025-12-01 au 2026-12-24.

Les quatre titres sont choisis par ce qu'ils testent, pas par leur cours :
REGN et SNDK (les tests de S24/S25), MBGL (premier coté après le 18/06/2026
dans l'échantillon trié de R118 : un exclu), SMX (le seul symbole de
l'échantillon que Yahoo n'a pas servi : un sans-donnée). La division 8:1 de
SNDK du 2026-11-20 vient de `fetch_meta.json` (R118 lisait `actions=False`).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from scripts.remplir_entrepot_prix import univers_sec

RACINE = Path(__file__).resolve().parent.parent
BRUT = RACINE / "mesures" / "entrepot"
SORTIE = RACINE / "tests" / "fixtures" / "entrepot_prix"
SYMBOLES = ("REGN", "SNDK", "MBGL", "SMX")


def main() -> int:
    if not (BRUT / "brut.parquet").exists():
        sys.stdout.write("brut absent : lancer measure_entrepot_prix --fetch\n")
        return 2
    meta = json.loads((BRUT / "fetch_meta.json").read_text(encoding="utf-8"))
    univ = [u for u in univers_sec() if u["symbole"] in SYMBOLES]
    if {u["symbole"] for u in univ} != set(SYMBOLES):
        sys.stdout.write("un symbole manque a la SEC\n")
        return 3
    b = pd.read_parquet(BRUT / "brut.parquet")
    b = b[b["symbole"].isin(SYMBOLES) & (b["date"] >= pd.Timestamp("2025-12-01").date())]
    b = b[["date", "symbole", "cloture", "cloture_ajustee", "volume"]].sort_values(["symbole", "date"])
    div = {("SNDK", d): f for d, f in meta["sndk_divisions"].items()}
    b["division"] = [div.get((s, d.isoformat())) for s, d in zip(b["symbole"], b["date"])]
    SORTIE.mkdir(parents=True, exist_ok=True)
    (SORTIE / "titres.json").write_text(
        json.dumps(sorted(univ, key=lambda u: u["symbole"]), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    b.to_csv(SORTIE / "seances.csv", index=False, lineterminator="\n")
    sys.stdout.write(f"ecrit : {len(b)} seances, {b['symbole'].nunique()} symboles\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
