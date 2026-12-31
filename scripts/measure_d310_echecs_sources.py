"""D310-0 — un taux d'échec des sources peut-il se compter en mémoire ?

Les échecs d'appel aux sources ne vivent que dans les journaux Railway (le
full-text SEC a rendu 44 HTTP 500 sur 987 appels sans que rien ne les compte).
Avant d'écrire une ligne dans `app/`, cette sonde mesure HORS RÉSEAU, sur le
dépôt et sur un gel du MCP `health deep=true` :

  M1  les clients HTTP sortants : quels modules, combien de constructions ;
  M2  les hôtes qu'ils joignent (la clé d'un compteur borné) ;
  M3  ce que couvrent les deux routeurs (`try_sources`, `try_sources_chain`) ;
  M4  les sources que `/health` nomme, contre les clients qui existent ;
  M5  la sonde profonde : un `ok` servi en moins de 20 ms vient d'un cache ;
  M6  le modèle de processus (un compteur en mémoire n'a de sens que si un
      seul processus sert les requêtes) ;
  M7  la fenêtre qu'un compteur remis à zéro par chaque déploiement couvrirait
      au passage du surveillant (06:00 UTC), chaque commit sur `main`
      redéployant (doctrine, mesure du 2026-11-09) ;
  M8  `httpx.AsyncClient(transport=...)` garde-t-il le proxy d'environnement ?

Critères FIXÉS D'AVANCE :
  C1  chaque module sortant construit son client httpx en UN seul endroit
      (une instrumentation = une ligne par module) ;
  C2  au plus 64 clés (modules sortants), borne d'un dictionnaire en mémoire ;
  C3  un seul processus uvicorn (pas de `--workers`) ;
  C4  la fenêtre médiane vue par le surveillant de 06:00 UTC fait au moins
      12 heures (sinon un compteur en mémoire lu par lui ne voit que la fin de
      nuit, et le taux se lit ailleurs ou se persiste) ;
  C5  passer `transport=` garde le proxy d'environnement (sinon
      l'instrumentation se pose SUR le transport que httpx a choisi, pas à sa
      place).

Sortie 0, mesure écrite dans `docs/phase0/d310-echecs-sources.json`.
Rejouer : `.venv/Scripts/python -m scripts.measure_d310_echecs_sources`
"""

from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

RACINE = Path(__file__).resolve().parent.parent
APP = RACINE / "app"
GEL = RACINE / "docs" / "phase0" / "d310-health-deep.json"
OUT = RACINE / "docs" / "phase0" / "d310-echecs-sources.json"

MAX_HOSTS = 64
MIN_WINDOW_HOURS = 12
CACHE_MS = 20.0
WATCHDOG_HOUR_UTC = 6
DAYS = 14

_CLIENT = re.compile(r"httpx\.AsyncClient\(")
_URL = re.compile(r"https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_ROUTER_CALL = re.compile(r"await try_sources(_chain)?\(")
_AUTRES = {
    "curl_cffi": re.compile(r"curl_cffi"),
    "yfinance": re.compile(r"\bimport yfinance\b|\byf\.Ticker\("),
    "edgartools": re.compile(r"from edgar import|import edgar\b"),
    "urllib": re.compile(r"urllib\.request\.urlopen"),
}


def _modules() -> list[Path]:
    return sorted(p for p in APP.rglob("*.py") if "__pycache__" not in p.parts)


def _rel(p: Path) -> str:
    return p.relative_to(RACINE).as_posix()


def m1_m2_clients() -> tuple[dict, dict]:
    clients: dict[str, int] = {}
    hosts: dict[str, list[str]] = {}
    autres: dict[str, list[str]] = {k: [] for k in _AUTRES}
    for p in _modules():
        t = p.read_text(encoding="utf-8")
        for nom, motif in _AUTRES.items():
            if motif.search(t):
                autres[nom].append(_rel(p))
        n = len(_CLIENT.findall(t))
        if not n or "ASGITransport" in t:
            # `mcp_server.py` appelle l'application elle-même, pas une source.
            continue
        clients[_rel(p)] = n
        hs = sorted({urlparse(u).hostname for u in _URL.findall(t)})
        hosts[_rel(p)] = hs
    distinct = sorted({h for hs in hosts.values() for h in hs})
    m1 = {
        "httpx_modules": len(clients),
        "httpx_constructions": clients,
        "single_site_per_module": all(n == 1 for n in clients.values()),
        "outside_httpx": autres,
    }
    # Borne BASSE : une adresse écrite dans `config.py` ou composée en f-string
    # n'est pas vue (FMP et la SEC manquent). La clé retenue est donc le MODULE
    # (`httpx_modules` + ceux hors httpx), borné par construction.
    m2 = {
        "hosts_per_module": hosts,
        "distinct_hosts_in_literals": len(distinct),
        "hosts": distinct,
        "is_lower_bound": True,
    }
    return m1, m2


def m3_routeurs() -> dict:
    sites: dict[str, int] = {}
    for p in _modules():
        n = len(_ROUTER_CALL.findall(p.read_text(encoding="utf-8")))
        if n:
            sites[_rel(p)] = n
    routes = sorted((APP / "routes").glob("*.py"))
    avec = [r for r in routes if _rel(r) in sites]
    return {
        "call_sites": sites,
        "call_sites_total": sum(sites.values()),
        "route_files": len(routes),
        "route_files_through_a_router": len(avec),
    }


def m4_health_sources(m1: dict) -> dict:
    t = (APP / "routes" / "health.py").read_text(encoding="utf-8")
    bloc = t.split("sources: dict[str, Any] = {", 1)[1].split("\n    }\n", 1)[0]
    noms = re.findall(r'^\s{8}"([a-z0-9_]+)":', bloc, flags=re.M)
    return {
        "named_by_health": noms,
        "count": len(noms),
        "httpx_modules": m1["httpx_modules"],
        "failure_counter_served": "fail" in bloc or "error_rate" in t,
    }


def m5_sonde_profonde() -> dict:
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    checks = gel["deep_checks"]
    sous = {k: v["latency_ms"] for k, v in checks.items() if v["latency_ms"] < CACHE_MS}
    return {
        "frozen_at": gel["timestamp"],
        "checks": checks,
        "answered_under_ms": CACHE_MS,
        "probably_cached": sous,
        "symbol_hardcoded": "AAPL",
    }


def m6_processus() -> dict:
    proc = (RACINE / "Procfile").read_text(encoding="utf-8")
    web = [l for l in proc.splitlines() if l.startswith("web:")][0]
    return {"web": web, "workers_flag": "--workers" in web}


def _commits_main() -> list[datetime]:
    depuis = (datetime.now(timezone.utc) - timedelta(days=DAYS + 1)).date().isoformat()
    out = subprocess.run(
        ["git", "-C", str(RACINE), "log", "--first-parent", "origin/main",
         f"--since={depuis}", "--format=%cI"],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    return sorted(datetime.fromisoformat(s).astimezone(timezone.utc) for s in out)


def m7_fenetre() -> dict:
    commits = _commits_main()
    today = datetime.now(timezone.utc).date()
    fenetres = []
    for i in range(1, DAYS + 1):
        jour = today - timedelta(days=i)
        passage = datetime(jour.year, jour.month, jour.day, WATCHDOG_HOUR_UTC, tzinfo=timezone.utc)
        avant = [c for c in commits if c <= passage]
        if not avant:
            continue
        heures = (passage - avant[-1]).total_seconds() / 3600
        fenetres.append({"watchdog_at": passage.isoformat(), "hours_since_last_deploy": round(heures, 2)})
    par_jour: dict[str, int] = {}
    for c in commits:
        par_jour[c.date().isoformat()] = par_jour.get(c.date().isoformat(), 0) + 1
    h = [f["hours_since_last_deploy"] for f in fenetres]
    return {
        "days": DAYS,
        "main_commits": len(commits),
        "commits_per_day": dict(sorted(par_jour.items())),
        "windows": fenetres,
        "median_window_hours": round(statistics.median(h), 2) if h else None,
        "windows_under_min": sum(1 for x in h if x < MIN_WINDOW_HOURS),
    }


def m8_proxy() -> dict:
    import httpx

    ancien = os.environ.get("HTTPS_PROXY")
    os.environ["HTTPS_PROXY"] = "http://proxy.exemple.invalid:3128"
    try:
        nu = httpx.AsyncClient()
        avec = httpx.AsyncClient(transport=httpx.AsyncHTTPTransport())
        cible = httpx.URL("https://api.stlouisfed.org/")
        res = {
            "httpx_version": httpx.__version__,
            "default_client_uses_env_proxy": nu._transport_for_url(cible) is not nu._transport,
            "explicit_transport_uses_env_proxy": avec._transport_for_url(cible) is not avec._transport,
        }
    finally:
        if ancien is None:
            os.environ.pop("HTTPS_PROXY", None)
        else:
            os.environ["HTTPS_PROXY"] = ancien
    return res


def main() -> int:
    m1, m2 = m1_m2_clients()
    m3 = m3_routeurs()
    m4 = m4_health_sources(m1)
    m5 = m5_sonde_profonde()
    m6 = m6_processus()
    m7 = m7_fenetre()
    m8 = m8_proxy()
    criteres = {
        "C1_single_site_per_module": m1["single_site_per_module"],
        "C2_keys_bounded": m1["httpx_modules"]
        + len({f for fs in m1["outside_httpx"].values() for f in fs}) <= MAX_HOSTS,
        "C3_single_process": not m6["workers_flag"],
        "C4_watchdog_window": (m7["median_window_hours"] or 0) >= MIN_WINDOW_HOURS,
        "C5_transport_keeps_env_proxy": m8["explicit_transport_uses_env_proxy"],
    }
    out = {
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "criteria": criteres,
        "M1_clients": m1,
        "M2_hosts": m2,
        "M3_routers": m3,
        "M4_health_sources": m4,
        "M5_deep_probe": m5,
        "M6_process": m6,
        "M7_watchdog_window": m7,
        "M8_proxy": m8,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(criteres) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
