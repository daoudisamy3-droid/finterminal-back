"""D54, Phase 0 : ce que Yahoo sert comme DERNIÈRE séance autour de la rotation de clé.

La courbe de valeur (`/portfolio/history`) lit ses clôtures par
`get_history(symbol, "1y", "1d", auto_adjust=False)`, sous une clé de cache qui
tourne à 16:00 New York (`history_namespace`, 22:00 Paris en hiver) et vit
24 h. La première lecture après la rotation FIGE donc ce que Yahoo sert à cet
instant jusqu'à la rotation suivante.

Cette sonde relit le même appel, à intervalle fixe, et écrit une ligne JSON par
lecture et par symbole : les trois dernières séances et leur clôture, `null`
quand Yahoo rend `NaN`. C'est ce qui départage « la séance européenne du jour
est servie en NaN au moment de la rotation » de « la courbe perd la séance
ailleurs ».

Usage, depuis le poste (Yahoo n'est pas joignable du cloud) :

    python -m scripts.measure_courbe_derniere_seance --fin 21:40 \
        --sortie docs/phase0/courbe-derniere-seance.jsonl

Sortie 0 : lectures écrites. Sortie 3 : aucune lecture n'a abouti (réseau),
rien d'écrit — une panne du poste ne se fige pas en « séance absente ».
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time

SYMBOLES = ("AIXA.DE", "ISDW.L", "EOG", "TMDX")


def lire(symbole: str) -> list[list]:
    import yfinance as yf

    df = yf.Ticker(symbole).history(period="1y", interval="1d", auto_adjust=False)
    queue = df.tail(3)
    return [
        [str(i)[:10], None if c != c else round(float(c), 4)]
        for i, c in zip(queue.index, queue["Close"])
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--fin", required=True, help="heure UTC de fin, HH:MM")
    p.add_argument("--pas", type=int, default=300, help="secondes entre deux lectures")
    p.add_argument("--sortie", required=True)
    args = p.parse_args(argv)
    hh, mm = (int(x) for x in args.fin.split(":"))

    lignes: list[dict] = []
    while True:
        now = dt.datetime.now(dt.timezone.utc)
        for sym in SYMBOLES:
            try:
                rows, err = lire(sym), None
            except Exception as e:  # noqa: BLE001 - la panne est ÉCRITE, pas tue
                rows, err = [], f"{type(e).__name__}: {e}"[:200]
            lignes.append(
                {
                    "lu_utc": now.isoformat(timespec="seconds"),
                    "symbole": sym,
                    "dernieres": rows,
                    "erreur": err,
                }
            )
        if (now.hour, now.minute) >= (hh, mm):
            break
        time.sleep(args.pas)

    if not any(x["dernieres"] for x in lignes):
        sys.stdout.write("aucune lecture n'a abouti : rien d'ecrit\n")
        return 3
    with open(args.sortie, "a", encoding="utf-8") as f:
        for x in lignes:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    sys.stdout.write(f"{len(lignes)} lectures ecrites\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
