"""D304-3 — où passent les 35 minutes d'un appel Yahoo, et quel plafond rend le fil.

Mesuré en production le 2026-12-28 (D304) : `markets/indices résolu par
yfinance en 2080629ms`. La file supposait un appel HTTP sans plafond, passé par
`_safe_call`. Cette sonde vérifie chaque maillon **hors réseau** : rien ne sort
de la machine, les « serveurs Yahoo » sont des sockets de boucle locale
(127.0.0.1) qui se taisent, répondent goutte à goutte ou répondent lentement.

Six mesures, critères posés avant de lancer :

- `inventaire` : chaque `asyncio.to_thread` / `run_in_executor` de `app/`, par
  l'arbre syntaxique, avec ou sans `wait_for` autour, et ceux de
  `yfinance_service.py` qui ne passent PAS par `_safe_call`.
- `m1_wait_for` : un `wait_for` expiré rend-il le fil ? Critère : le nombre de
  fonctions encore en cours à l'instant où `wait_for` a rendu la main, et le
  retard d'un appel instantané soumis juste après (la file de l'exécuteur).
- `m2_curl_timeout` : le `timeout` de `curl_cffi` borne-t-il la DURÉE TOTALE
  (serveur muet, serveur qui envoie un octet toutes les 0,3 s) ? Critère :
  durée rendue à ±1 s du délai demandé.
- `m3_verrou_yfinance` : la vraie `_sync_fetch_market_history`, Yahoo muet
  (mandataire local qui accepte `CONNECT` et se tait), délai ramené à 1 s par
  requête, N fils en même temps. Critère : si les durées croissent comme
  1, 2, …, N fois le délai, les appels sont SÉRIALISÉS par le verrou global de
  yfinance (`YfData._cookie_lock`), et la durée d'un appel est celle de la file.
- `m4_drapeau` : prototype (dans ce script, pas dans `app/`) d'un drapeau
  d'abandon lu par la session avant chaque requête. Critère : instant où le fil
  se libère, avec et sans drapeau, sur un appel de huit requêtes lentes.
- `m5_limiteur` : attente du k-ième demandeur sur un limiteur aux réglages de
  `YAHOO_LIMITER`, horloge figée.

    .venv/Scripts/python -m scripts.measure_d304_3_plafond_yahoo --out docs/phase0/d304-3-plafond-yahoo.json

D304-3b, après le correctif (`--correctif`, ne rejoue que ces deux-là) :

- `m6_correctif` : m3 à travers `YFinanceService._in_thread`, plafond 2 s.
  Critère : la dernière réponse sort vers le plafond, pas vers 12 s.
- `m7_session_singleton` : quelle session yfinance (singleton `YfData`) un
  Ticker du service utilise après qu'un autre module a créé le sien.

    .venv/Scripts/python -m scripts.measure_d304_3_plafond_yahoo --correctif --out docs/phase0/d304-3b-correctif.json

D308, après le correctif des trois modules (`--d308`, hors réseau) :

- `m7_session_singleton` : la sonde d'avant, inchangée (elle crée elle-même
  une `Session` ordinaire : elle doit toujours voir `Session`, c'est le témoin).
- `m8_sessions_des_modules` : la même question posée aux VRAIS `fx.py`,
  `yahoo_discovery.py` et `yahoo_global_screener.py`.

    .venv/Scripts/python -m scripts.measure_d304_3_plafond_yahoo --d308 --out docs/phase0/d308-session-yahoo.json

Sortie 0 quand la mesure a tourné, 1 sur une erreur. Sortie standard en ASCII
(console cp1252 du poste).
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import concurrent.futures
import contextvars
import json
import socketserver
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"

# Délai par requête ramené à 1 s dans m3 : yfinance passe 30 s (cookie, jeton)
# et 10 s (historique) ; l'échelle se multiplie, la FORME (série ou parallèle)
# ne change pas.
CAP_SECONDS = 1.0


# --------------------------------------------------------------------------
# inventaire
# --------------------------------------------------------------------------

def _enclosing(stack: list[ast.AST]) -> str:
    for node in reversed(stack):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node.name
    return "<module>"


def inventaire() -> dict[str, Any]:
    sites: list[dict[str, Any]] = []
    for path in sorted(APP.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        rel = path.relative_to(ROOT).as_posix()

        def visit(node: ast.AST, stack: list[ast.AST], under_wait_for: bool) -> None:
            if isinstance(node, ast.Call):
                func = node.func
                name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
                if name == "wait_for":
                    for child in ast.iter_child_nodes(node):
                        visit(child, stack, True)
                    return
                if name in ("to_thread", "run_in_executor"):
                    sites.append(
                        {
                            "module": rel,
                            "fonction": _enclosing(stack),
                            "ligne": node.lineno,
                            "sous_wait_for": under_wait_for,
                        }
                    )
            for child in ast.iter_child_nodes(node):
                visit(child, stack + [node], under_wait_for)

        visit(tree, [], False)

    par_module: dict[str, dict[str, int]] = {}
    for s in sites:
        m = par_module.setdefault(s["module"], {"sites": 0, "sous_wait_for": 0})
        m["sites"] += 1
        m["sous_wait_for"] += int(s["sous_wait_for"])
    yf_sites = [s for s in sites if s["module"] == "app/services/yfinance_service.py"]
    hors_safe_call = [s for s in yf_sites if s["fonction"] != "_safe_call"]

    # Les appelants de `_safe_call` dans le service.
    yf_tree = ast.parse((APP / "services" / "yfinance_service.py").read_text(encoding="utf-8"))
    appels_safe_call = sum(
        1
        for n in ast.walk(yf_tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "_safe_call"
    )
    importeurs_yfinance = sorted(
        p.relative_to(ROOT).as_posix()
        for p in APP.rglob("*.py")
        if "import yfinance" in p.read_text(encoding="utf-8")
    )
    return {
        "sites_total": len(sites),
        "sites_sous_wait_for": sum(int(s["sous_wait_for"]) for s in sites),
        "par_module": par_module,
        "yfinance_service_sites": yf_sites,
        "yfinance_service_hors_safe_call": len(hors_safe_call),
        "appels_a_safe_call": appels_safe_call,
        "modules_qui_importent_yfinance": importeurs_yfinance,
    }


# --------------------------------------------------------------------------
# m1 — wait_for et le fil
# --------------------------------------------------------------------------

def m1_wait_for() -> dict[str, Any]:
    workers, slow, ceiling = 4, 3.0, 0.5
    running = 0
    lock = threading.Lock()

    def lente() -> None:
        nonlocal running
        with lock:
            running += 1
        time.sleep(slow)
        with lock:
            running -= 1

    async def main() -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        loop.set_default_executor(concurrent.futures.ThreadPoolExecutor(max_workers=workers))
        t0 = time.monotonic()
        results = await asyncio.gather(
            *(asyncio.wait_for(asyncio.to_thread(lente), ceiling) for _ in range(workers)),
            return_exceptions=True,
        )
        rendu = time.monotonic() - t0
        en_cours = running
        t1 = time.monotonic()
        await asyncio.to_thread(lambda: None)
        retard_suivant = time.monotonic() - t1
        return {
            "fils_executeur": workers,
            "duree_fonction_s": slow,
            "plafond_wait_for_s": ceiling,
            "expirations": sum(isinstance(r, (TimeoutError, asyncio.TimeoutError)) for r in results),
            "wait_for_rendu_a_s": round(rendu, 2),
            "fonctions_encore_en_cours": en_cours,
            "appel_instantane_suivant_attend_s": round(retard_suivant, 2),
        }

    return asyncio.run(main())


# --------------------------------------------------------------------------
# serveurs de boucle locale
# --------------------------------------------------------------------------

class _Muet(socketserver.BaseRequestHandler):
    """Lit la requête (ou le CONNECT) et se tait jusqu'à ce que le client coupe."""

    def handle(self) -> None:
        self.request.settimeout(60)
        try:
            self.request.recv(65536)
            while self.request.recv(65536):
                pass
        except OSError:
            pass


class _Goutte(socketserver.BaseRequestHandler):
    """Répond 200 puis un octet toutes les 0,3 s, sans fin."""

    def handle(self) -> None:
        try:
            self.request.recv(65536)
            self.request.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n")
            for _ in range(400):
                self.request.sendall(b"x")
                time.sleep(0.3)
        except OSError:
            pass


class _Lent(socketserver.BaseRequestHandler):
    """Répond correctement, après 0,5 s."""

    def handle(self) -> None:
        try:
            self.request.recv(65536)
            time.sleep(0.5)
            self.request.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
        except OSError:
            pass


class _Serveur(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def _demarrer(handler: type) -> _Serveur:
    srv = _Serveur(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# --------------------------------------------------------------------------
# m2 — le délai de curl_cffi
# --------------------------------------------------------------------------

def m2_curl_timeout() -> dict[str, Any]:
    from curl_cffi import requests as curl_requests

    out: dict[str, Any] = {"timeout_par_defaut_session_s": curl_requests.Session().timeout}
    for nom, handler in (("muet", _Muet), ("goutte_a_goutte", _Goutte)):
        srv = _demarrer(handler)
        url = f"http://127.0.0.1:{srv.server_address[1]}/"
        s = curl_requests.Session()
        t0 = time.monotonic()
        try:
            s.get(url, timeout=2.0)
            issue = "rendu"
        except Exception as e:  # noqa: BLE001 — la classe est la mesure
            issue = type(e).__name__
        out[nom] = {"timeout_demande_s": 2.0, "duree_s": round(time.monotonic() - t0, 2), "issue": issue}
        srv.shutdown()
    return out


# --------------------------------------------------------------------------
# m3 — la vraie fonction des indices, Yahoo muet
# --------------------------------------------------------------------------

def _service_vers_muet() -> tuple[Any, _Serveur, dict[str, int], set[str]]:
    """Le service du dépôt, chaque requête redirigée vers un serveur local muet."""
    import yfinance as yf

    from app.services import yfinance_service as yfs
    from app.services.rate_limiter import RateLimiter

    cache_dir = tempfile.mkdtemp(prefix="d304_3_yf_")
    yf.set_tz_cache_location(cache_dir)

    # L'ADRESSE est réécrite dans la session, et pas confiée à `proxies` : la
    # première version passait par un mandataire, et `YfData._set_session`
    # récrit `session.proxies` avec le sien (vide) — les requêtes sont alors
    # parties vers le vrai Yahoo, et la mesure disait « parallèle » sur un
    # Yahoo qui répondait. Ici chaque requête va à la boucle locale, et
    # `hotes_demandes` dit lesquels yfinance VOULAIT joindre.
    muet = _demarrer(_Muet)
    local_url = f"http://127.0.0.1:{muet.server_address[1]}/"
    compteur = {"requetes": 0}
    hotes: set[str] = set()
    clef = threading.Lock()

    class _SessionPlafonnee(yfs._SessionMesuree):  # noqa: SLF001
        def _cap(self, a: tuple[Any, ...], k: dict[str, Any], pos: int) -> tuple[tuple[Any, ...], dict[str, Any]]:
            args = list(a)
            if "url" in k:
                voulu, k["url"] = k["url"], local_url
            else:
                voulu, args[pos] = args[pos], local_url
            with clef:
                compteur["requetes"] += 1
                hotes.add(str(voulu).split("/")[2] if "://" in str(voulu) else str(voulu))
            k["timeout"] = min(k.get("timeout") or 30, CAP_SECONDS)
            k.pop("proxies", None)
            k.pop("proxy", None)
            return tuple(args), k

        def request(self, *a: Any, **k: Any) -> Any:  # type: ignore[override]
            a, k = self._cap(a, k, 1)
            return super().request(*a, **k)

        def get(self, *a: Any, **k: Any) -> Any:  # type: ignore[override]
            a, k = self._cap(a, k, 0)
            return super().get(*a, **k)

        def post(self, *a: Any, **k: Any) -> Any:  # type: ignore[override]
            a, k = self._cap(a, k, 0)
            return super().post(*a, **k)

    svc = yfs.YFinanceService.__new__(yfs.YFinanceService)
    svc.limiter = RateLimiter(1000.0, 1000, max_wait=None)
    svc.session = _SessionPlafonnee(impersonate="chrome124", limiter=svc.limiter)
    return svc, muet, compteur, hotes


def m3_verrou_yfinance(n_fils: int = 6) -> dict[str, Any]:
    from app.services import yfinance_service as yfs

    svc, muet, compteur, hotes = _service_vers_muet()
    symboles = list(yfs.YFinanceService.YAHOO_INDICES.values())[:n_fils]
    durees: dict[str, Any] = {}

    def un(sym: str, t0: float) -> None:
        debut = time.monotonic()
        try:
            svc._sync_fetch_market_history(sym)  # noqa: SLF001
            issue = "rendu"
        except Exception as e:  # noqa: BLE001
            issue = type(e).__name__
        durees[sym] = {
            "fin_s": round(time.monotonic() - t0, 2),
            "duree_s": round(time.monotonic() - debut, 2),
            "issue": issue,
        }

    # Un appel seul d'abord : sa durée est l'unité.
    t0 = time.monotonic()
    un(symboles[0], t0)
    seul = durees.pop(symboles[0])
    requetes_seul = compteur["requetes"]

    compteur["requetes"] = 0
    t0 = time.monotonic()
    fils = [threading.Thread(target=un, args=(s, t0)) for s in symboles]
    for f in fils:
        f.start()
    for f in fils:
        f.join(timeout=120)
    muet.shutdown()
    fins = sorted(v["fin_s"] for v in durees.values())
    return {
        "delai_par_requete_s": CAP_SECONDS,
        "hotes_demandes_par_yfinance": sorted(hotes),
        "hotes_joints": ["127.0.0.1"],
        "appel_seul": {**seul, "requetes": requetes_seul},
        "fils_simultanes": n_fils,
        "requetes_emises": compteur["requetes"],
        "fins_triees_s": fins,
        "par_symbole": durees,
        "lecture": (
            "parallele" if fins and fins[-1] < 2 * max(seul["duree_s"], CAP_SECONDS)
            else "serialise"
        ),
    }


# --------------------------------------------------------------------------
# m6 — D304-3b : m3 rejoué À TRAVERS le correctif du dépôt
# --------------------------------------------------------------------------

def m6_correctif(n_fils: int = 6, plafond: float = 2.0) -> dict[str, Any]:
    """Critère posé avant (ligne D304-3b, point 4) : six appels plafonnés à 2 s,
    la dernière RÉPONSE sort vers le plafond et pas vers 12 s ; on relève en plus
    l'instant où chaque FIL se libère (sans drapeau : 12,21 s pour le dernier)."""
    from app.services import yfinance_service as yfs

    svc, muet, compteur, _ = _service_vers_muet()
    svc.call_ceiling_s = plafond
    symboles = list(yfs.YFinanceService.YAHOO_INDICES.values())[:n_fils]
    fils_libres: dict[str, float] = {}

    async def main() -> dict[str, Any]:
        t0 = time.monotonic()

        def dans_le_fil(sym: str) -> Any:
            try:
                return svc._sync_fetch_market_history(sym)  # noqa: SLF001
            finally:
                fils_libres[sym] = round(time.monotonic() - t0, 2)

        async def un(sym: str) -> dict[str, Any]:
            try:
                await svc._in_thread(dans_le_fil, sym)  # noqa: SLF001
                issue = "rendu"
            except Exception as e:  # noqa: BLE001 — la classe est la mesure
                issue = type(e).__name__
            return {"symbole": sym, "reponse_s": round(time.monotonic() - t0, 2), "issue": issue}

        reponses = await asyncio.gather(*(un(s) for s in symboles))
        # Laisser les fils abandonnés finir, pour relever leur sortie.
        limite = time.monotonic() + 30
        while len(fils_libres) < len(symboles) and time.monotonic() < limite:
            await asyncio.sleep(0.05)
        return {"reponses": reponses}

    out = asyncio.run(main())
    muet.shutdown()
    reps = sorted(r["reponse_s"] for r in out["reponses"])
    libres = sorted(fils_libres.values())
    return {
        "delai_par_requete_s": CAP_SECONDS,
        "plafond_s": plafond,
        "fils_simultanes": n_fils,
        # Comptées par la redirection, AVANT que la session lise le drapeau :
        # ce sont des tentatives, pas des requêtes parties (yfinance avale
        # l'abandon et tente la suivante, qui lève aussitôt).
        "requetes_tentees": compteur["requetes"],
        "reponses_triees_s": reps,
        "issues": sorted({r["issue"] for r in out["reponses"]}),
        "fils_liberes_tries_s": libres,
        "fils_non_liberes_apres_30_s": n_fils - len(libres),
        "critere_derniere_reponse_vers_le_plafond": bool(reps) and reps[-1] < plafond + 0.5,
    }


def m7_session_singleton() -> dict[str, Any]:
    """`YfData` est un singleton : quelle session voit un Ticker du service
    après qu'un autre module (ici à la manière de `fx.py`) a créé le sien ?
    Aucune requête émise : on lit seulement la session en place."""
    import yfinance as yf
    from curl_cffi import requests as curl_requests
    from yfinance.data import YfData

    from app.services import yfinance_service as yfs
    from app.services.rate_limiter import RateLimiter

    svc = yfs.YFinanceService.__new__(yfs.YFinanceService)
    svc.session = yfs._SessionMesuree(  # noqa: SLF001
        impersonate="chrome124", limiter=RateLimiter(1000.0, 1000, max_wait=None)
    )
    t = yf.Ticker("^GSPC", session=svc.session)
    apres_service = type(YfData()._session).__name__  # noqa: SLF001
    yf.Ticker("EURUSD=X", session=curl_requests.Session(impersonate="chrome124"))
    return {
        "apres_un_ticker_du_service": apres_service,
        "apres_un_ticker_de_fx": type(YfData()._session).__name__,  # noqa: SLF001
        "ticker_du_service_cree_avant_fx_voit": type(t._data._session).__name__,  # noqa: SLF001
    }


def m8_sessions_des_modules() -> dict[str, Any]:
    """D308 : m7 rejoué avec les VRAIS modules, chacun par la porte de
    yfinance qu'il emprunte (`yf.Ticker` pour le change, `yf.Sector` pour la
    découverte, `YfData(session=...)` comme `yf.screen` pour le screener — ce
    dernier émet dès sa construction, d'où l'appel direct). Aucune requête."""
    import yfinance as yf
    from yfinance.data import YfData

    from app.services import yfinance_service as yfs
    from app.services.fx import FXService
    from app.services.yahoo_discovery import YahooDiscoveryService
    from app.services.yahoo_global_screener import YahooGlobalScreener

    class _Rien:
        async def get(self, *a: Any, **k: Any) -> None:
            return None

    portes = {
        "fx": lambda: yf.Ticker("EURUSD=X", session=FXService(cache=_Rien()).session),  # type: ignore[arg-type]
        "yahoo_discovery": lambda: yf.Sector(
            "technology", session=YahooDiscoveryService(cache=_Rien())._get_session()  # type: ignore[arg-type]  # noqa: SLF001
        ),
        "yahoo_global_screener": lambda: YfData(
            session=YahooGlobalScreener(cache=_Rien())._get_session()  # type: ignore[arg-type]  # noqa: SLF001
        ),
    }
    out: dict[str, Any] = {}
    for nom, porte in portes.items():
        service = yfs.YFinanceService.__new__(yfs.YFinanceService)
        service.session = yfs._SessionMesuree(  # noqa: SLF001
            impersonate="chrome124", limiter=yfs.YAHOO_LIMITER
        )
        avant = yf.Ticker("^GSPC", session=service.session)
        porte()
        vue = YfData()._session  # noqa: SLF001
        out[nom] = {
            "session_vue_apres": type(vue).__name__,
            "budget_commun": getattr(vue, "_fin_limiter", None) is yfs.YAHOO_LIMITER,
            "empreinte": getattr(vue, "impersonate", None),
            "ticker_du_service_cree_avant_voit": type(avant._data._session).__name__,  # noqa: SLF001
        }
    out["critere_toutes_mesurees"] = all(
        v["session_vue_apres"] == "_SessionMesuree" and v["budget_commun"]
        for v in out.values()
    )
    return out


# --------------------------------------------------------------------------
# m4 — prototype du drapeau d'abandon
# --------------------------------------------------------------------------

ABANDON: contextvars.ContextVar[threading.Event | None] = contextvars.ContextVar(
    "abandon", default=None
)


class Abandonne(Exception):
    pass


def m4_drapeau(n_requetes: int = 8, plafond: float = 1.2) -> dict[str, Any]:
    from curl_cffi import requests as curl_requests

    srv = _demarrer(_Lent)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"

    class _Session(curl_requests.Session):
        def get(self, *a: Any, **k: Any) -> Any:  # type: ignore[override]
            ev = ABANDON.get()
            if ev is not None and ev.is_set():
                raise Abandonne()
            return super().get(*a, **k)

    def appel(session: Any, fin: dict[str, float], t0: float) -> None:
        try:
            for _ in range(n_requetes):
                session.get(url, timeout=5)
        except Abandonne:
            pass
        finally:
            fin["fil_libre_s"] = round(time.monotonic() - t0, 2)

    async def un(avec_drapeau: bool) -> dict[str, Any]:
        fin: dict[str, float] = {}
        ev = threading.Event()
        if avec_drapeau:
            ABANDON.set(ev)
        t0 = time.monotonic()
        fut = asyncio.ensure_future(asyncio.to_thread(appel, _Session(), fin, t0))
        try:
            await asyncio.wait_for(asyncio.shield(fut), plafond)
        except (TimeoutError, asyncio.TimeoutError):
            ev.set()
        rendu = round(time.monotonic() - t0, 2)
        await fut
        ABANDON.set(None)
        return {"reponse_rendue_s": rendu, **fin}

    async def main() -> dict[str, Any]:
        return {
            "requetes_de_0_5_s": n_requetes,
            "plafond_s": plafond,
            "sans_drapeau": await un(False),
            "avec_drapeau": await un(True),
        }

    out = asyncio.run(main())
    srv.shutdown()
    return out


# --------------------------------------------------------------------------
# m5 — le limiteur aux réglages de YAHOO_LIMITER
# --------------------------------------------------------------------------

def m5_limiteur() -> dict[str, Any]:
    from app.config import YAHOO_RATE_BURST, YAHOO_RATE_LIMIT_PER_SEC
    from app.exceptions import RateLimiterSaturatedError
    from app.services.rate_limiter import DEFAULT_MAX_WAIT_SECONDS, RateLimiter

    attentes: list[float] = []
    lim = RateLimiter(
        YAHOO_RATE_LIMIT_PER_SEC,
        YAHOO_RATE_BURST,
        clock=lambda: 1000.0,
        sync_sleep=attentes.append,
    )
    accordes = refuses = 0
    for _ in range(200):
        avant = len(attentes)
        try:
            lim.acquire_sync()
            accordes += 1
            if len(attentes) == avant:
                attentes.append(0.0)
        except RateLimiterSaturatedError:
            refuses += 1
    return {
        "debit_par_s": YAHOO_RATE_LIMIT_PER_SEC,
        "rafale": YAHOO_RATE_BURST,
        "plafond_attente_s": DEFAULT_MAX_WAIT_SECONDS,
        "demandeurs": 200,
        "accordes": accordes,
        "refuses": refuses,
        "attente_du_12e_s": attentes[11] if len(attentes) > 11 else None,
        "attente_du_dernier_accorde_s": attentes[accordes - 1] if accordes else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument(
        "--correctif",
        action="store_true",
        help="D304-3b : ne rejouer que m6 (m3 à travers le correctif du dépôt)",
    )
    ap.add_argument(
        "--d308",
        action="store_true",
        help="D308 : m7 avec la sonde d'avant, puis m8 avec les vrais modules",
    )
    args = ap.parse_args()
    try:
        if args.d308:
            resultat = {
                "mesure": "D308",
                "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "python": sys.version.split()[0],
                "m7_session_singleton_sonde_d_avant": m7_session_singleton(),
                "m8_sessions_des_modules": m8_sessions_des_modules(),
            }
            args.out.write_text(json.dumps(resultat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            sys.stdout.write(f"ecrit : {args.out}\n")
            return 0
        if args.correctif:
            resultat = {
                "mesure": "D304-3b",
                "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "python": sys.version.split()[0],
                "m6_correctif": m6_correctif(),
                "m7_session_singleton": m7_session_singleton(),
            }
            args.out.write_text(json.dumps(resultat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            sys.stdout.write(f"ecrit : {args.out}\n")
            return 0
        resultat = {
            "mesure": "D304-3",
            "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "python": sys.version.split()[0],
            "inventaire": inventaire(),
            "m1_wait_for": m1_wait_for(),
            "m2_curl_timeout": m2_curl_timeout(),
            "m3_verrou_yfinance": m3_verrou_yfinance(),
            "m4_drapeau": m4_drapeau(),
            "m5_limiteur": m5_limiteur(),
        }
    except Exception as e:  # noqa: BLE001
        sys.stdout.write(f"erreur : {type(e).__name__}: {e}\n")
        return 1
    args.out.write_text(json.dumps(resultat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(f"ecrit : {args.out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
