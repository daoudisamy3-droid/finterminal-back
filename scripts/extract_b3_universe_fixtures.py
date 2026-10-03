"""Fige les fiches `GetDetail` dont le chantier `b3_universe` a besoin.

    python -m scripts.extract_b3_universe_fixtures

Écrit `tests/fixtures/b3/universe_details.json`. Lecture seule côté base :
ce script ne parle qu'à B3, et n'écrit que dans `tests/fixtures/`.

**Chaque code CVM retenu protège une décision NOMMÉE** — c'est la règle du
dépôt sur les fixtures (`CLAUDE.md` § Tests) : ajouter un émetteur sans dire
quelle décision il protège, c'est ajouter du poids sans ajouter de garde.

| code CVM | ligne concernée | décision protégée |
|---|---|---|
| 26174 | `AESO3.SA` | le cas NOMINAL : un seul code déclaré, `activity` servi, classification à 3 niveaux en portugais (A3, A4) |
| 11975 | `AZEV11.SA`, `AZEV12.SA` | le REFUS `trading_code_not_declared` : B3 ne déclare que `AZEV3` et `AZEV4` (§2 de la spec) |
| 23825 | `MOVI9.SA` | le même refus sur un suffixe de droit/reçu : B3 ne déclare que `MOVI3` |
| 24112 | `AZUL97/98/99`, `AZUL19` | A5 : des suffixes de droit/reçu que B3 DÉCLARE, donc qu'on écrit — et le `97` que le recensement de la spec avait omis |
| 19305 | `BIOM13.SA`, `BIOM14.SA` | A5 encore, sur un émetteur qui déclare cinq codes dont trois de souscription |
| 906   | `BBDC9.SA`, `BBDC10.SA` | le suffixe à DEUX chiffres sur une racine de 4 : `BBDC10` ne doit pas se lire « classe 1 » |
| 999999 | — | le refus `b3_fiche_vide` : B3 rend 200 et `{}` sur un code inconnu |
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import b3_listed  # noqa: E402

logger = logging.getLogger("extract_b3_universe_fixtures")

CIBLE = (
    Path(__file__).resolve().parents[1]
    / "tests"
    / "fixtures"
    / "b3"
    / "universe_details.json"
)

# code CVM -> la décision que la fiche protège (recopiée dans le fichier).
CODES: dict[str, str] = {
    "26174": "AESO3 — cas nominal : un seul code declare, activity servi",
    "11975": "AZEV — refus trading_code_not_declared (B3 declare AZEV3/AZEV4)",
    "23825": "MOVI — refus trading_code_not_declared (B3 declare MOVI3)",
    "24112": "AZUL — suffixes de droit/recu DECLARES, dont le 97 omis par A5",
    "19305": "BIOM — cinq codes declares dont trois de souscription",
    "906": "BBDC — suffixe a deux chiffres sur une racine de quatre",
    "999999": "code inconnu — B3 rend 200 et {} (refus b3_fiche_vide)",
}


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    fiches: dict[str, dict | None] = {}
    for code, raison in CODES.items():
        fiche = b3_listed.get_detail(code)
        logger.info(
            "codeCVM %s : %s (%s)",
            code,
            "fiche servie" if fiche else "VIDE",
            raison,
        )
        fiches[code] = fiche
    CIBLE.parent.mkdir(parents=True, exist_ok=True)
    CIBLE.write_text(
        json.dumps(
            {
                "extracted_at": datetime.now(timezone.utc).isoformat(
                    timespec="seconds"
                ),
                "source": "B3 GetDetail",
                "decisions": CODES,
                "fiches": fiches,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    logger.info("%d fiches écrites dans %s", len(fiches), CIBLE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
