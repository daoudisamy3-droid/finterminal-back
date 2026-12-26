"""D254 (reste) — le cache d'ancres d'edgartools : la mesure, rejouable.

    python -m scripts.measure_d254_cache_ancres

Les criteres sont dans `docs/phase0/d254-cache-ancres.md`, pousses AVANT
toute lecture. Ce script les rejoue tous les quatre.

**Le cache de Daoudi n'est jamais touche** : `EDGAR_CACHE_DIR` est detourne
vers un repertoire temporaire, cree et detruit par le script.

**Budget SEC** : cinq emetteurs, par le chemin de service et son limiteur,
un seul processus. On ne mesure pas un fournisseur en le martelant.
"""
from __future__ import annotations

import asyncio
import os
import pathlib
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

EMETTEURS = ("KO", "PFE", "MRK", "JNJ", "XOM")
PLAFOND_DUR = 18.0


class _SansCache:
    """Redis eteint : chaque lecture atteint le chemin edgartools.

    C'est le PIRE cas de C4 — en production la gouvernance est cachee sept
    jours, donc ce chemin n'est pris qu'une fois par emetteur et par semaine.
    """

    def __init__(self) -> None:
        self.redis = None

    async def get(self, _cle: str) -> None:
        return None

    async def set(self, _cle: str, _valeur: object, _ttl: int) -> None:
        return None


def _fichiers(racine: pathlib.Path) -> int:
    if not racine.exists():
        return 0
    return sum(1 for f in racine.rglob("*") if f.is_file())


async def _lire(service: object, ticker: str) -> tuple[bool, float]:
    debut = time.perf_counter()
    try:
        await service.get_governance(ticker)  # type: ignore[attr-defined]
        return True, time.perf_counter() - debut
    except Exception:
        return False, time.perf_counter() - debut


async def c2_et_c3(racine: pathlib.Path) -> None:
    """Le debit de croissance, et le cout de l'extinction DANS un processus."""
    from app.services.edgar import EDGARService

    print("=== C2 et C3 — croissance et cout, un cache NEUF par emetteur ===")
    print(f"{'emetteur':<10}{'froid':>9}{'chaud':>9}{'gain':>9}{'fichiers':>10}")
    service = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], _SansCache())
    froids: list[float] = []
    gains: list[float] = []
    ecrits: list[int] = []
    try:
        for ticker in EMETTEURS:
            dossier = racine / ticker
            dossier.mkdir(parents=True, exist_ok=True)
            os.environ["EDGAR_CACHE_DIR"] = str(dossier)
            ok, froid = await _lire(service, ticker)
            if not ok:
                print(f"{ticker:<10}{froid:>8.2f}s   lecture a froid en echec")
                continue
            n = _fichiers(dossier)
            ok, chaud = await _lire(service, ticker)
            if not ok:
                print(f"{ticker:<10}{froid:>8.2f}s   lecture a chaud en echec")
                continue
            froids.append(froid)
            gains.append(froid - chaud)
            ecrits.append(n)
            print(f"{ticker:<10}{froid:>8.2f}s{chaud:>8.2f}s{froid - chaud:>8.2f}s{n:>10}")
    finally:
        await service.close()

    if not froids:
        print("aucune lecture exploitable")
        return
    print()
    print(f"froid  : median {statistics.median(froids):.2f} s, pire {max(froids):.2f} s "
          f"(plafond dur {PLAFOND_DUR:.2f} s)")
    print(f"gain   : median {statistics.median(gains):.2f} s")
    print(f"fichiers ecrits par lecture a froid : {ecrits}, mediane {statistics.median(ecrits)}")
    print()
    print("Attention : ce gain est mesure DANS un processus. C1 montre que le")
    print("repertoire est ephemere, donc la question qui tranche est celle de")
    print("C4 — le gain survit-il a un redemarrage ? Voir l'etape suivante.")


def c4_entre_processus(racine: pathlib.Path) -> None:
    """La seule question qui tranche : le disque sert-il APRES un redemarrage ?

    Trois processus, un seul facteur qui change — la garniture du cache.
    Le temoin est obligatoire : sans lui on attribuerait au cache ce qui
    n'est que la variance du reseau de la SEC.
    """
    print()
    print("=== C4 — le gain survit-il a un redemarrage ? ===")
    garni = racine / "interproc-garni"
    vide = racine / "interproc-vide"
    garni.mkdir(parents=True, exist_ok=True)
    vide.mkdir(parents=True, exist_ok=True)
    etapes = (
        ("A. cache neuf, il garnit le disque", garni),
        ("B. MEME cache : disque chaud, memoire froide", garni),
        ("C. temoin : cache vide", vide),
    )
    for etiquette, dossier in etapes:
        rendu = subprocess.run(
            [sys.executable, "-c", _UNE_LECTURE, "KO", str(dossier)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        ligne = next((l for l in rendu.stdout.splitlines() if l.startswith("RESULTAT")), "?")
        print(f"  {etiquette:<46} {ligne}")
    print()
    print("Si B n'est pas nettement plus rapide que C, le cache DISQUE n'apporte")
    print("rien entre deux processus, et le gain de C3 est une memoisation EN")
    print("MEMOIRE, qui ne survit a rien.")


_UNE_LECTURE = """
import asyncio, os, pathlib, sys, time
os.environ["EDGAR_CACHE_DIR"] = sys.argv[2]
sys.path.insert(0, ".")
from app.services.edgar import EDGARService
class _C:
    def __init__(self): self.redis = None
    async def get(self, _k): return None
    async def set(self, _k, _v, _t): return None
async def main():
    d = pathlib.Path(sys.argv[2])
    n0 = sum(1 for f in d.rglob("*") if f.is_file()) if d.exists() else 0
    s = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], _C())
    t0 = time.perf_counter()
    try:
        await s.get_governance(sys.argv[1]); etat = "OK"
    except Exception as e:
        etat = type(e).__name__
    d2 = time.perf_counter() - t0
    n1 = sum(1 for f in d.rglob("*") if f.is_file()) if d.exists() else 0
    await s.close()
    print(f"RESULTAT {d2:.2f} s {etat} fichiers {n0}->{n1}")
asyncio.run(main())
"""


async def debit_par_jeton(racine: pathlib.Path) -> None:
    """Combien de requetes HTTP par jeton de `SEC_LIMITER` ?

    C'est la question que D252 a posee a Yahoo, posee ici a la SEC. Elle
    compte double : edgartools tourne en mode NORMAL, donc
    `max_connections=10`, et la sanction d'un depassement SEC est un ban par
    IP a deblocage manuel.
    """
    import httpx

    from app.services import edgar as edgar_mod
    from app.services.edgar import EDGARService

    os.environ["EDGAR_CACHE_DIR"] = str(racine / "debit")
    compte = {"requetes": 0, "jetons": 0}
    hotes: dict[str, int] = {}
    vrai_send, vrai_asend = httpx.Client.send, httpx.AsyncClient.send

    def _send(self, requete, *a, **k):  # type: ignore[no-untyped-def]
        compte["requetes"] += 1
        hotes[requete.url.host] = hotes.get(requete.url.host, 0) + 1
        return vrai_send(self, requete, *a, **k)

    async def _asend(self, requete, *a, **k):  # type: ignore[no-untyped-def]
        compte["requetes"] += 1
        hotes[requete.url.host] = hotes.get(requete.url.host, 0) + 1
        return await vrai_asend(self, requete, *a, **k)

    httpx.Client.send, httpx.AsyncClient.send = _send, _asend
    limiteur = edgar_mod.SEC_LIMITER
    vrai_sync, vrai_async = limiteur.acquire_sync, limiteur.acquire

    def _sync():  # type: ignore[no-untyped-def]
        compte["jetons"] += 1
        return vrai_sync()

    async def _async():  # type: ignore[no-untyped-def]
        compte["jetons"] += 1
        return await vrai_async()

    limiteur.acquire_sync, limiteur.acquire = _sync, _async

    import edgar.core as noyau

    print()
    print("=== Debit — requetes HTTP par jeton de SEC_LIMITER ===")
    print(f"mode d'acces edgartools : {os.getenv('EDGAR_ACCESS_MODE', 'NORMAL')}, "
          f"timeout {noyau.edgar_mode.http_timeout} s, "
          f"max_connections {noyau.edgar_mode.max_connections}")
    service = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], _SansCache())
    try:
        for ticker in ("KO", "MRK"):
            compte["requetes"] = compte["jetons"] = 0
            hotes.clear()
            ok, _ = await _lire(service, ticker)
            r, j = compte["requetes"], compte["jetons"]
            ratio = f"{r / j:.2f}" if j else "n/a"
            print(f"  {ticker:<5} {'OK' if ok else 'ECHEC':<6} requetes {r:>3}  "
                  f"jetons {j:>3}  ratio {ratio}  hotes {dict(sorted(hotes.items(), key=lambda x: -x[1]))}")
    finally:
        await service.close()
        httpx.Client.send, httpx.AsyncClient.send = vrai_send, vrai_asend
        limiteur.acquire_sync, limiteur.acquire = vrai_sync, vrai_async


def c1_ou_vit_le_cache() -> None:
    import edgar

    print("=== C1 — ou ce cache vit-il, et survit-il a un deploiement ? ===")
    print(f"edgartools                 : {getattr(edgar, '__version__', '?')}")
    print(f"stockage local actif       : {edgar.is_using_local_storage()}")
    print(f"stockage nuage actif       : {edgar.is_cloud_storage_enabled()}")
    print(f"variable EDGAR_CACHE_DIR   : {os.getenv('EDGAR_CACHE_DIR') or '(absente)'}")
    print(f"variable EDGAR_LOCAL_DATA_DIR : {os.getenv('EDGAR_LOCAL_DATA_DIR') or '(absente)'}")
    print()
    print("En production, aucune variable RAILWAY_VOLUME_* n'existe sur le")
    print("service : aucun volume n'est monte, donc le repertoire est sur le")
    print("systeme de fichiers EPHEMERE du conteneur, efface a chaque")
    print("deploiement — et il y a eu 17 a 51 fusions par jour en decembre.")


def main() -> None:
    racine = pathlib.Path(tempfile.mkdtemp(prefix="d254-ancres-"))
    os.environ["EDGAR_CACHE_DIR"] = str(racine / "depart")
    try:
        c1_ou_vit_le_cache()
        print()
        asyncio.run(c2_et_c3(racine))
        c4_entre_processus(racine)
        asyncio.run(debit_par_jeton(racine))
    finally:
        shutil.rmtree(racine, ignore_errors=True)
        print()
        print(f"repertoire de mesure efface : {not racine.exists()}")


if __name__ == "__main__":
    main()
