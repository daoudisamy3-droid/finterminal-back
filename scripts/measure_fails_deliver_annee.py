"""R40-1a - un an de fichiers de defauts de livraison, tout le marche : ce qui casserait la cle.

Mesure rejouable de `docs/phase0/fails-to-deliver.md` §6, lancee depuis le
pilote (contact SEC pose sur le poste) :

    python -m scripts.measure_fails_deliver_annee

Rend : les couples (symbole, date) portes par plus d'une ligne, les lignes sans
symbole, la plus grande quantite, et les CUSIP de XOM avec leurs dates. Rien
n'est ecrit. Sortie 3 sans contact declare ou sur erreur reseau.
"""

from __future__ import annotations

import io
import sys
import zipfile
from collections import Counter

from app.services.fails_to_deliver import PAGE, list_files
from scripts.refresh_fails_to_deliver import NETWORK_ERRORS, WINDOW, _identity, sec_get


def main() -> int:
    if not _identity():
        sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse\n")
        return 3
    try:
        listed = list_files(sec_get(PAGE).decode("utf-8", "replace"))
        window = list(listed)[-WINDOW:]
        blobs = {p: sec_get(listed[p]) for p in window}
    except NETWORK_ERRORS as exc:
        sys.stdout.write(f"SEC injoignable ({type(exc).__name__})\n")
        return 3
    dups, blank, qmax, xom = [], 0, (0, None), {}
    for p in window:
        with zipfile.ZipFile(io.BytesIO(blobs[p])) as z:
            text = z.read(z.namelist()[0]).decode("latin-1")
        seen = Counter()
        for line in text.splitlines()[1:]:
            cells = [x.strip() for x in line.split("|")]
            if len(cells) != 6 or not cells[0].isdigit():
                continue
            blank += not cells[2]
            seen[(cells[2], cells[0])] += 1
            if int(cells[3]) > qmax[0]:
                qmax = (int(cells[3]), p)
            if cells[2] == "XOM":
                xom.setdefault(cells[1], []).append(cells[0])
        dups += [(p, k, n) for k, n in seen.items() if n > 1]
    sys.stdout.write(f"fenetre {window[0]} a {window[-1]} ({len(window)} fichiers)\n")
    sys.stdout.write(f"couples (symbole, date) en double : {len(dups)} {dups}\n")
    sys.stdout.write(f"lignes sans symbole : {blank}\n")
    sys.stdout.write(f"quantite max : {qmax}\n")
    for cusip, dates in xom.items():
        sys.stdout.write(f"XOM {cusip} : {min(dates)} a {max(dates)}, {len(dates)} lignes\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
