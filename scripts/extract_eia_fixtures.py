"""Fige les fixtures EIA du chantier énergie. Manuel, jamais au boot.

    python -m scripts.extract_eia_fixtures

CE QUE CE SCRIPT PEUT FIGER, ET CE QU'IL NE PEUT PAS
----------------------------------------------------
Il ne touche que `ir.eia.gov`, qui répond **sans clé**. Il fige donc des
octets RÉELS pour :

- les trois tableaux CSV du Weekly Petroleum Status Report réellement lus
  (`table1`, `table2`, `table4`), avec leur `Last-Modified` ;
- le CSV du Weekly Natural Gas Storage Report (`ngs/wngsr.csv`), idem.

Il ne fige RIEN de l'API v2 : `api.eia.gov` rend 403 `API_KEY_MISSING` sur
tout chemin sans clé. La fixture de l'API v2 est donc **construite à la
main depuis la documentation** et vit dans `tests/fixtures/eia/` sous un nom
qui le dit — `api_v2_weekly_stocks_FROM_DOCS.json`. Ne pas la confondre avec
les CSV : ce sont deux natures de preuve différentes, et le jour où une clé
existe, c'est ce fichier-là qu'il faut remplacer par une mesure.

Les ré-extraire fait bouger les nombres attendus de `tests/test_eia_energy.py`
— c'est voulu, comme pour les fixtures risque.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import httpx

from app.config import EIA_IR_BASE_URL
from app.services import eia_energy as energy

OUT_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "eia"


async def _fetch(client: httpx.AsyncClient, path: str) -> dict[str, str | None]:
    resp = await client.get(f"{EIA_IR_BASE_URL}/{path}")
    resp.raise_for_status()
    return {
        "path": path,
        "text": resp.content.decode(energy.CSV_ENCODING),
        "last_modified": resp.headers.get("last-modified"),
        "bytes": len(resp.content),
    }


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(60.0, connect=15.0), follow_redirects=True
    ) as client:
        wpsr = {}
        for number in sorted(energy.WPSR_TABLES):
            path = "wpsr/" + energy.WPSR_TABLE_URL.format(number=number)
            got = await _fetch(client, path)
            wpsr[str(number)] = got
            print(f"{path}: {got['bytes']} octets, {got['last_modified']}")
        ngs = await _fetch(client, "ngs/wngsr.csv")
        print(f"ngs/wngsr.csv: {ngs['bytes']} octets, {ngs['last_modified']}")

    payload = {
        "extracted_on": date.today().isoformat(),
        "provenance": "ir.eia.gov, HTTP 200 sans aucune clé",
        "encoding": energy.CSV_ENCODING,
        "wpsr": wpsr,
        "ngs": ngs,
    }
    target = OUT_DIR / "reports.json"
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"écrit : {target}")


if __name__ == "__main__":
    asyncio.run(main())
