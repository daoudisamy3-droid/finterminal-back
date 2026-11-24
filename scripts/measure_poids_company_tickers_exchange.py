"""R30-1a — le poids de `company_tickers_exchange.json` (docs/phase0/place-cotation-sec.md §5).

Lit le fichier public de la SEC avec le contact du poste (variable
`SEC_EDGAR_USER_AGENT`, jamais imprimée), le dépose dans `mesures/` (gitignoré)
et relève : octets bruts, octets compacts, octets gzip, nombre de lignes,
libellés de `exchange` distincts avec leur effectif, et le nombre de tickers
dupliqués. Sort en 3 sans rien écrire si la SEC ne répond pas en 200.

    .venv/Scripts/python -m scripts.measure_poids_company_tickers_exchange
"""

import gzip
import json
import os
import sys
import urllib.request
from collections import Counter
from pathlib import Path

URL = "https://www.sec.gov/files/company_tickers_exchange.json"
OUT = Path("mesures/company_tickers_exchange.json")


def main() -> int:
    contact = os.environ.get("SEC_EDGAR_USER_AGENT")
    if not contact:
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien lu, rien ecrit\n")
        return 3
    req = urllib.request.Request(
        URL, headers={"User-Agent": contact, "Accept-Encoding": "identity"}
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            if resp.status != 200:
                sys.stdout.write(f"statut {resp.status} : rien ecrit\n")
                return 3
            raw = resp.read()
    except OSError as exc:
        sys.stdout.write(f"reseau : {type(exc).__name__} : rien ecrit\n")
        return 3

    doc = json.loads(raw)
    fields = doc["fields"]
    rows = doc["data"]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_bytes(raw)
    compact = json.dumps(doc, separators=(",", ":")).encode()
    idx_ex = fields.index("exchange")
    idx_t = fields.index("ticker")
    exchanges = Counter(r[idx_ex] for r in rows)
    tickers = Counter(r[idx_t] for r in rows)
    dups = {t: n for t, n in tickers.items() if n > 1}

    sys.stdout.write(f"fields {fields}\n")
    sys.stdout.write(f"octets bruts {len(raw)}\n")
    sys.stdout.write(f"octets compacts {len(compact)}\n")
    sys.stdout.write(f"octets gzip {len(gzip.compress(raw))}\n")
    sys.stdout.write(f"lignes {len(rows)}\n")
    sys.stdout.write(f"exchange distincts {len(exchanges)}\n")
    for label, n in exchanges.most_common():
        sys.stdout.write(f"  {label!r} {n}\n")
    sys.stdout.write(f"tickers dupliques {len(dups)} {sorted(dups.items())[:10]}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
