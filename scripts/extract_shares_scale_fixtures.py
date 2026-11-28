"""D72-1 : fixtures RÉELLES des nombres d'actions redéposés hors d'échelle.

Fige trois extraits réduits de companyfacts, lus dans une archive
`companyfacts.zip` déjà téléchargée (aucun appel réseau) : les cinq points
hors d'échelle de `docs/phase0/actions-echelle.md` (`MPWR` 2010 et 2012,
`KEX` 2019, `AXGN` 2016 et 2017). Seuls les concepts que la garde lit sont
gardés : les deux concepts d'actions et leur témoin (résultat net, BPA dilué),
plus `assets` pour le profil.

    python -m scripts.extract_shares_scale_fixtures --archive mesures/companyfacts.zip

Un script à part, et non `extract_xbrl_fixtures` : ré-extraire celui-là
changerait les douze fixtures existantes sur une archive plus récente.
"""

from __future__ import annotations

import argparse
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from scripts.extract_xbrl_fixtures import FIXTURES_DIR, reduce_facts

ISSUERS: dict[str, int] = {
    "MPWR": 1280452,   # diluées 2010 et clôture 2012, redéposées en milliers
    "KEX": 56047,      # diluées 2019, redéposées en milliers par le 10-K 2021
    "AXGN": 805928,    # diluées 2016 et 2017, redéposées en milliers
}
FOCUS = ("shares_outstanding_diluted", "shares_outstanding_end", "net_income", "eps_diluted")


def extract(archive: Path) -> None:
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
    with zipfile.ZipFile(archive) as zf:
        for symbol, cik in ISSUERS.items():
            facts = json.loads(zf.read(f"CIK{cik:010d}.json"))
            payload = reduce_facts(facts, FOCUS)
            payload["_fixture"] = {
                "symbol": symbol,
                "concepts": list(FOCUS),
                "source": "SEC companyfacts.zip (réduit)",
                "extracted_at": stamp,
            }
            path = FIXTURES_DIR / f"{symbol}.json"
            path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            print(f"{symbol} ({payload['entityName']}): {path.stat().st_size / 1024:.0f} Ko")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    extract(parser.parse_args().archive)


if __name__ == "__main__":
    main()
