"""D104-0 : la liste vide du calendrier des introductions est-elle une mesure ?

Protocole ecrit AVANT lecture du temoin.

Constat : `markets_ipo_calendar` sert `data: []` au nom de Finnhub (lectures
gelees des 27-28/11 dans `journal-mcp-gel.json`, puis le 05/12). La fenetre
demandee est [jour de lecture, +30 jours].

Temoin publie : l'index trimestriel des depots de la SEC (`form.idx`). Une
introduction temoin = un emetteur qui depose un prospectus final (`424B4`) entre
le 2026-11-30 et le 2026-12-04, ET un enregistrement de cote (`8-A12B`) date au
plus 30 jours avant ce prospectus. Elle tombe dans la fenetre demandee le 27/11.

Criteres :
- C0 (controle) : l'index porte au moins 500 `8-K` sur la semaine ; sinon
  sortie 3, rien d'ecrit.
- C1 : au moins 3 introductions temoins -> la liste vide du 27/11 est
  contredite, elle ne peut pas etre servie ni lue comme « aucune introduction ».

Seconde mesure, hors reseau : ce que la vraie route rend et met en cache quand
Finnhub repond autre chose qu'une liste sous `ipoCalendar`.

`--fetch` lit la SEC (EDGAR_IDENTITY ou SEC_EDGAR_USER_AGENT, jamais imprime) et
gele `docs/phase0/introductions-vides.json` ; sans argument, rejoue le gel.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

GEL = Path("docs/phase0/introductions-vides.json")
URL = "https://www.sec.gov/Archives/edgar/full-index/2026/QTR4/form.idx"
DEBUT, FIN = date(2026, 11, 30), date(2026, 12, 4)
AVANT_8A = timedelta(days=30)
LIGNE = re.compile(r"^(\S.*?)\s{2,}(.+?)\s{2,}(\d+)\s+(\d{4}-\d{2}-\d{2})\s+(edgar/\S+)")
NETWORK_ERRORS = (TimeoutError, ConnectionError, OSError)

REPONSES = {
    "liste_vide": {"ipoCalendar": []},
    "objet_vide": {},
    "cle_nulle": {"ipoCalendar": None},
    "message_en_200": {"error": "message"},
    "liste_nue": [],
}


def fetch() -> int:
    agent = os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")
    if not agent:
        sys.stdout.write("identite SEC absente : rien d'ecrit\n")
        return 3
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": agent})
        with urllib.request.urlopen(req, timeout=180) as r:
            texte = r.read().decode("latin-1")
    except NETWORK_ERRORS as exc:
        sys.stdout.write(f"index illisible ({type(exc).__name__}) : rien d'ecrit\n")
        return 3
    lignes = [m.groups() for m in map(LIGNE.match, texte.splitlines()) if m]
    semaine_8k = sum(
        1 for f, _, _, d, _ in lignes if f == "8-K" and DEBUT <= date.fromisoformat(d) <= FIN
    )
    if semaine_8k < 500:
        sys.stdout.write(f"C0 tombe : {semaine_8k} 8-K sur la semaine, rien d'ecrit\n")
        return 3
    cote = {}
    for f, _, cik, d, _ in lignes:
        if f == "8-A12B":
            cote.setdefault(cik, []).append(date.fromisoformat(d))
    temoins = {}
    prospectus = 0
    for f, nom, cik, d, chemin in lignes:
        jour = date.fromisoformat(d)
        if f != "424B4" or not DEBUT <= jour <= FIN:
            continue
        prospectus += 1
        dates = [x for x in cote.get(cik, []) if jour - AVANT_8A <= x <= FIN]
        if dates:
            temoins.setdefault(
                cik,
                {
                    "nom": nom,
                    "cik": cik,
                    "424B4": d,
                    "8-A12B": min(dates).isoformat(),
                    "depot": chemin,
                },
            )
    GEL.write_text(
        json.dumps(
            {
                "source": URL,
                "lu_le": date.today().isoformat(),
                "semaine": [DEBUT.isoformat(), FIN.isoformat()],
                "controle_8k": semaine_8k,
                "424B4_de_la_semaine": prospectus,
                "temoins": sorted(temoins.values(), key=lambda t: (t["424B4"], t["nom"])),
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


async def rejouer_route() -> dict:
    from app.routes.markets import ipo_calendar

    rendu = {}
    for nom, reponse in REPONSES.items():
        ecrit = []

        class Memoire:
            async def get(self, key):
                return None

            async def set(self, key, value, ttl):
                ecrit.append(value)

        class Finnhub:
            async def get_ipo_calendar(self, a, b):
                return reponse

        state = SimpleNamespace(finnhub=Finnhub(), cache=Memoire())
        requete = SimpleNamespace(app=SimpleNamespace(state=state))
        rendu[nom] = {"servi": await ipo_calendar(requete), "mis_en_cache": bool(ecrit)}
    return rendu


def main(argv: list[str]) -> int:
    if "--fetch" in argv:
        code = fetch()
        if code:
            return code
    if not GEL.exists():
        sys.stdout.write("gel absent : rien a juger\n")
        return 3
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    n = len(gel["temoins"])
    sys.stdout.write(
        f"C0 : {gel['controle_8k']} 8-K ; 424B4 : {gel['424B4_de_la_semaine']} ; "
        f"introductions temoins : {n} ; C1 {'passe' if n >= 3 else 'tombe'}\n"
    )
    for t in gel["temoins"]:
        sys.stdout.write(
            f"  {t['424B4']} {t['nom']} (8-A12B {t['8-A12B']})\n".encode("ascii", "replace").decode()
        )
    for nom, r in asyncio.run(rejouer_route()).items():
        sys.stdout.write(f"route / {nom} : {json.dumps(r, ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
