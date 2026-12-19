"""D208-4b : les montants sans case, relus dans la reponse de la VRAIE route.

    python -m scripts.measure_montants_sans_case_route PRK WOR ALLO ...

Compare chaque societe au gel de D208-4 (`montants-sans-case-brut.json`) : memes lignes, memes intitules,
memes montants. Sort en 1 au premier ecart, en 3 si la SEC ne repond pas. Les societes sont independantes :
plusieurs commandes peuvent tourner ensemble.
"""

from __future__ import annotations

import json
import sys

from fastapi.testclient import TestClient

from app.main import app
from scripts.measure_actions_administrateurs import ROOT


def _amounts(rows: list[dict]) -> dict[str, list]:
    return {f"{r['name']} {r['year']} {round(r['total'])}": [[a["title"], a["amount"]] for a in r["unclassified"]]
            for r in rows if r.get("unclassified")}


def main(symbols: list[str]) -> int:
    frozen = {r["symbol"]: r for r in json.loads(
        (ROOT / "montants-sans-case-brut.json").read_text(encoding="utf-8"))["fetched"] if "completed" in r}
    code = 0
    with TestClient(app) as client:
        for symbol in symbols:
            for _ in range(4):  # plafond mural de 18 s sur un cache froid : la relance repond
                response = client.get(f"/api/v1/ticker/{symbol}/governance")
                if response.status_code != 503:
                    break
            if response.status_code != 200:
                sys.stdout.write(f"{symbol} : HTTP {response.status_code}\n")
                return 3
            pay = response.json()["data"]["executive_compensation"]
            served, expected = _amounts(pay["rows"]), _amounts(frozen[symbol]["completed"])
            same = served == expected
            code = code if same else 1
            sys.stdout.write(f"{symbol} : {len(served)} servies, {len(expected)} attendues, "
                             f"hors total {pay['rows_off_total']}, {'identique' if same else 'ECART'}\n")
            if not same:
                sys.stdout.write(ascii({"servi": served, "attendu": expected}) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
