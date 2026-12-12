"""D151 : quand la SEC publie-t-elle les jeux 13F, et le job du 12 les voit-il ?

    python -m scripts.measure_13f_publication

Des requetes `HEAD` seulement, aux adresses que l'application construit. Le
contact SEC se lit dans `SEC_EDGAR_USER_AGENT` et n'est jamais imprime. Un
statut autre que 200 ou 404 arrete la mesure (sortie 3) : une panne ne se fige
pas en « pas publie ».

Question, ecrite avant le code : sur les trimestres publies, combien l'ont ete
APRES le 12 du mois ou passe le job `thirteenf` (mars, juin, septembre,
decembre) ? Un seul suffit pour que ce jeu attende trois mois.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from app.services.thirteenf import dataset_urls

QUARTERS = [(2025, 1), (2025, 2), (2025, 3), (2025, 4), (2026, 1), (2026, 2), (2026, 3)]
OUTPUT = Path("docs/phase0/13f-publication.json")


def main() -> int:
    ua = os.environ.get("SEC_EDGAR_USER_AGENT")
    if not ua:
        print("SEC_EDGAR_USER_AGENT absent")
        return 3
    rows = []
    for year, quarter in QUARTERS:
        row = {"trimestre": f"{year}-Q{quarter}", "publie_le": None}
        for url in dataset_urls(year, quarter):
            request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": ua})
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    stamp = parsedate_to_datetime(response.headers["Last-Modified"])
                    row["publie_le"] = stamp.date().isoformat()
                    break
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    print(f"{row['trimestre']} : HTTP {error.code}, rien d'ecrit")
                    return 3
        if row["publie_le"]:
            day = datetime.fromisoformat(row["publie_le"])
            row["apres_le_12"] = day.day > 12
        rows.append(row)
        print(row)
    OUTPUT.write_text(
        json.dumps(
            {"lu_le": datetime.now(timezone.utc).isoformat(timespec="minutes"), "jeux": rows},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
