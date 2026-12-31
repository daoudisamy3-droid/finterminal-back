"""R141 (P2-1) — failles des dépendances et du code, chaque détection rangée.

Rejouable (les outils s'installent HORS du `.venv`) :

    .venv/Scripts/python -m pip install --target mesures/r141_pkg pip-audit bandit semgrep
    python mesures/r141_lance.py pip_audit -l -s pypi -f json -o mesures/pip_audit_pypi.json
    python mesures/r141_lance.py pip_audit -l -s osv  -f json -o mesures/pip_audit_osv.json
    python mesures/r141_lance.py bandit -r app scripts -f json -o mesures/bandit_brut.json -q
    python mesures/r141_semgrep.py            # p/python, métriques coupées
    npm --prefix ../depot-front audit --json            > mesures/npm_audit_brut.json
    npm --prefix ../depot-front audit --omit=dev --json > mesures/npm_audit_prod.json
    python mesures/r141_osv_front.py ../depot-front/package-lock.json
    python mesures/r141_ghsa.py               # avis GitHub : sévérité, texte
    .venv/Scripts/python -m scripts.measure_analyse_statique --brut mesures \\
        --front ../depot-front --sortie docs/phase0/analyse-statique.json

Lecture seule : rien n'est corrigé, rien n'est écrit hors de `--sortie`. Les
critères, écrits avant la première détection, sont dans
`docs/phase0/analyse-statique.md` (commit `74f068f8`). Le rangement est fait
ICI : une détection sans case est un défaut du script (sortie 1).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

# --------------------------------------------------------------------------
# Les avis des dépendances du back, relus un à un (2026-12-31). Chaque raison
# nomme la ligne du dépôt qui la prouve.
# --------------------------------------------------------------------------
NON_ATTEINTE, ATTEIGNABLE, NON_TRANCHEE, HORS_IMAGE = (
    "dans l'image, non atteinte", "dans l'image, atteignable", "non tranchée", "hors image")

DECISIONS_BACK: dict[str, tuple[str, str]] = {
    # curl_cffi
    "GHSA-qw2m-4pqf-rmpp": (NON_ATTEINTE, "l'avis vise une URL fournie par un tiers ; app/ n'appelle "
                            "curl_cffi que sur les adresses de ses sources, écrites dans le dépôt"),
    # mcp — le serveur est sans état, protégé sur `Host`, sans transport WebSocket ni client
    "GHSA-9h52-p55h-vw2f": (NON_ATTEINTE, "protection contre le rebinding DNS posée (mcp_server.py, "
                            "TransportSecuritySettings, D254)"),
    "GHSA-jpw9-pfvf-9f58": (NON_ATTEINTE, "stateless_http=True : aucune session à détourner"),
    "GHSA-84m7-p3x7-pcfv": (NON_ATTEINTE, "stateless_http=True : aucune session accumulée"),
    "GHSA-vj7q-gjh5-988w": (NON_ATTEINTE, "transport WebSocket jamais monté"),
    "GHSA-w4fh-qvv9-3v23": (NON_ATTEINTE, "AuthSettings / token_verifier du SDK non employés : le jeton "
                            "est vérifié par app/services/oauth_provider.py"),
    "GHSA-5h93-6whr-6q8j": (NON_ATTEINTE, "client MCP : app/ n'est que serveur"),
    "GHSA-qx49-fqc8-xw99": (NON_ATTEINTE, "client OAuth MCP : app/ n'est que serveur"),
    "GHSA-rwrf-2pqf-9j8j": (NON_ATTEINTE, "client MCP : app/ n'est que serveur"),
    # orjson — tiré par edgartools ; aucun correctif publié
    "GHSA-x24x-6cph-g679": (NON_ATTEINTE, "vise orjson.dumps ; personne ne l'appelle dans l'image "
                            "(edgartools et curl_cffi n'emploient que loads, ORJSONResponse jamais utilisée)"),
    "GHSA-gxwc-9pfr-x84p": (NON_ATTEINTE, "vise orjson.dumps, jamais appelé dans l'image"),
    "GHSA-8w9h-qcf8-jg86": (NON_ATTEINTE, "orjson.loads ne lit que les réponses des sources (SEC, Yahoo), "
                            "jamais une requête entrante ; aucun champ d'autorisation n'y est lu"),
    "GHSA-xx49-6mph-j9xm": (NON_ATTEINTE, "exige un memoryview libéré passé à loads : aucun appel de ce type"),
    # pypdf — l'annexe I du rapport OHCHR (cron-exclusions)
    "GHSA-vxwm-8m4v-3m2w": (ATTEIGNABLE, "app/services/exclusion_sources.parse_ohchr extrait le texte du PDF "
                            "de l'ONU ; un PDF piégé ferait gonfler la mémoire du cron, pas du serveur"),
    # python-dotenv
    "GHSA-mf9w-mj56-hr94": (NON_ATTEINTE, "set_key jamais appelé"),
    # starlette — tirée par FastAPI 0.115.14, qui la plafonne sous 0.47
    "GHSA-86qp-5c8j-p5mr": (ATTEIGNABLE, "la garde de la clé (middleware.py) et la garde propriétaire "
                            "(owner_access.py) décident sur request.url.path : mesuré hors réseau, un Host "
                            "« …/health? » fait passer une route protégée (401 -> 200)"),
    "GHSA-2c2j-9gv5-cj73": (ATTEIGNABLE, "UploadFile sur l'import de transactions (routes/portfolio.py), "
                            "derrière la clé publique : un gros fichier bloque la boucle"),
    "GHSA-82w8-qh3p-5jfq": (NON_ATTEINTE, "formulaire urlencodé seulement sur le flux OAuth, plafonné à "
                            "16 Ko avant la route (OAuthBodyLimitMiddleware, D245)"),
    "GHSA-7f5h-v6xp-fcq8": (NON_ATTEINTE, "FileResponse jamais employée"),
    "GHSA-jp82-jpqv-5vv3": (NON_ATTEINTE, "request.url.hostname / netloc jamais lus"),
    "GHSA-wqp7-x3pw-xc5r": (NON_ATTEINTE, "StaticFiles jamais monté, et le serveur est sous Linux"),
    "GHSA-x746-7m8f-x49c": (NON_ATTEINTE, "HTTPEndpoint jamais employé"),
}
# Un paquet dont TOUS les avis se rangent de la même façon.
DECISIONS_PAQUET_BACK: dict[str, tuple[str, str]] = {
    "filelock": (NON_ATTEINTE, "app/ n'importe pas filelock ; chaque avis vise une classe de verrou "
                 "(ReadWriteLock, SoftFileLock…) et un second compte sur la même machine"),
}

# --------------------------------------------------------------------------
# Le front. `vite preview` sert la production (`npm start`) : Vite n'est donc
# PAS un simple outil de construction, et chacun de ses avis se juge sur ce
# que `preview` lance.
# --------------------------------------------------------------------------
LIVRE, CONSTRUCTION, SERVEUR = (
    "livré au navigateur", "outil de construction ou de test", "serveur du front en production")

DECISIONS_FRONT: dict[str, tuple[str, str]] = {
    "axios": (NON_ATTEINTE, "au navigateur, axios passe par XMLHttpRequest : les avis visent "
              "l'adaptateur Node, HTTP/2 ou fetch (aucun `adapter` dans src/), un baseURL réduit à « / » "
              "(src/lib/api.js porte l'adresse complète) ou un prototype déjà pollué"),
    "follow-redirects": (NON_ATTEINTE, "n'entre pas dans le paquet du navigateur : axios y remplace "
                         "son adaptateur Node par un module vide (champ `browser`)"),
}


def _norme(nom: str) -> str:
    return re.sub(r"[-_.]+", "-", nom).lower()


def image_du_back() -> set[str]:
    """Les paquets de l'image : déclarés par requirements.txt, ou tirés par eux."""
    from scripts.measure_code_mort import _dependants, _requis  # noqa: PLC0415

    requis = {_norme(r) for r in _requis(RACINE / "requirements.txt")}
    return requis | set(_dependants(requis))


def ranger_back(nom: str, ghsa: str | None, image: set[str]) -> tuple[str, str]:
    if _norme(nom) not in image:
        return HORS_IMAGE, "ni déclaré par requirements.txt ni tiré par un paquet déclaré"
    if ghsa in DECISIONS_BACK:
        return DECISIONS_BACK[ghsa]
    if _norme(nom) in DECISIONS_PAQUET_BACK:
        return DECISIONS_PAQUET_BACK[_norme(nom)]
    return "", ""


def role_front(nom: str, prod: set[str], start: str) -> str:
    if nom == "vite" and "vite preview" in start:
        return SERVEUR
    return LIVRE if nom in prod else CONSTRUCTION


def ranger_front(nom: str, role: str, avis: dict) -> tuple[str, str]:
    if role == CONSTRUCTION:
        return HORS_IMAGE, "jamais dans le paquet servi"
    if role == SERVEUR:
        texte = (avis.get("description") or "") + (avis.get("summary") or "")
        if re.search(r"\bpreview\b", texte, re.I):
            return "", ""  # un avis qui vise `preview` doit être relu : pas de case automatique
        return NON_ATTEINTE, "vise le serveur de développement ; `vite preview` ne le lance pas"
    return DECISIONS_FRONT.get(nom, ("", ""))


# --------------------------------------------------------------------------
# Le code : bandit et semgrep. Sévérité haute (bandit HIGH, semgrep ERROR) =
# relue une à une, ici par règle et fichier.
# --------------------------------------------------------------------------
DECISIONS_CODE: dict[tuple[str, str], tuple[str, str]] = {
    ("B324", "scripts/measure_resultats_guidance_coupe.py"): ("fausse", "SHA-1 d'empreinte de dédoublonnage, pas de sécurité"),
    ("B324", "scripts/measure_sections_10k.py"): ("fausse", "SHA-1 d'empreinte de dédoublonnage, pas de sécurité"),
}
SQL_CONSTANT = ("fausse", "SQL composé de constantes du dépôt (nom de table, regclass), aucune entrée d'appelant")


def ranger_code(outil: str, regle: str, fichier: str) -> tuple[str, str]:
    if (regle, fichier) in DECISIONS_CODE:
        return DECISIONS_CODE[(regle, fichier)]
    if outil == "semgrep" and regle == "avoid-sqlalchemy-text":
        return SQL_CONSTANT
    return "", ""


def garde_host() -> dict[str, int]:
    """GHSA-86qp, rejoué HORS RÉSEAU : la garde de la clé du dépôt devant une
    route protégée, clé FACTICE, ASGI appelé à la main pour choisir `Host`.
    Rend le code HTTP par en-tête. Rien n'est envoyé à la production."""
    import asyncio  # noqa: PLC0415

    from fastapi import FastAPI  # noqa: PLC0415

    from app.middleware import SharedKeyMiddleware  # noqa: PLC0415

    app = FastAPI()

    @app.get("/api/v1/protege")
    async def protege() -> dict:
        return {"ok": True}

    app.add_middleware(SharedKeyMiddleware, expected_key="cle-factice-r141", header_name="X-API-Key")

    async def appel(host: str) -> int:
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
                 "scheme": "https", "path": "/api/v1/protege", "raw_path": b"/api/v1/protege",
                 "query_string": b"", "root_path": "", "headers": [(b"host", host.encode())],
                 "client": ("192.0.2.1", 1234), "server": ("x", 443)}
        statut: dict[str, int] = {}

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(msg):
            if msg["type"] == "http.response.start":
                statut["code"] = msg["status"]

        await app(scope, receive, send)
        return statut["code"]

    return {h: asyncio.run(appel(h)) for h in ("api.example", "api.example/health?")}


def _comptes(lignes: list[dict], cle: str = "case") -> dict:
    return dict(Counter(x[cle] for x in lignes).most_common())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--brut", type=Path, required=True)
    ap.add_argument("--front", type=Path, required=True)
    ap.add_argument("--sortie", type=Path, required=True)
    a = ap.parse_args(argv)
    b = a.brut
    lire = lambda n: json.loads((b / n).read_text(encoding="utf-8"))  # noqa: E731

    gh = lire("r141_ghsa.json")
    image = image_du_back()

    # --- dépendances du back : PyPI et OSV doivent rendre les mêmes avis
    bases = {}
    for base in ("pypi", "osv"):
        bases[base] = {(d["name"], v["id"]) for d in lire(f"pip_audit_{base}.json")["dependencies"]
                       for v in d.get("vulns", [])}
    une_seule_base = sorted(bases["pypi"] ^ bases["osv"])
    osv = lire("r141_osv_details.json")
    back, vus = [], set()
    for s in osv:
        cle = s["ghsa"] or s["id"]
        if cle in vus:
            continue  # même faille sous deux identifiants (PYSEC et CVE)
        vus.add(cle)
        av = gh.get(cle, {})
        case, raison = ranger_back(s["paquet"], s["ghsa"], image)
        back.append({"paquet": s["paquet"], "version": s["version"], "avis": cle,
                     "severite": av.get("severity"), "titre": av.get("summary"),
                     "corrige": sorted(s["corrige"]) or None, "case": case, "raison": raison})

    # --- dépendances du front
    paquet = json.loads((a.front / "package.json").read_text(encoding="utf-8"))
    start = paquet.get("scripts", {}).get("start", "")
    prod = set(lire("npm_audit_prod.json")["vulnerabilities"])
    npm = lire("npm_audit_brut.json")
    osv_front = {k.rsplit("@", 1)[0] for k in lire("r141_osv_front.json")["touches"]}
    front = []
    for nom, v in npm["vulnerabilities"].items():
        role = role_front(nom, prod, start)
        for via in v["via"]:
            if not isinstance(via, dict):
                continue
            g = via["url"].rsplit("/", 1)[1]
            case, raison = ranger_front(nom, role, gh.get(g, {}))
            front.append({"paquet": nom, "role": role, "avis": g, "severite": via["severity"],
                          "titre": via["title"], "case": case, "raison": raison})
    npm_touches = {x["paquet"] for x in front}

    # --- code
    code = []
    bandit = lire("bandit_brut.json")["results"]
    for x in bandit:
        if x["issue_severity"] == "HIGH":
            f = x["filename"].replace("\\", "/")
            case, raison = ranger_code("bandit", x["test_id"], f)
            code.append({"outil": "bandit", "regle": x["test_id"], "fichier": f,
                         "ligne": x["line_number"], "case": case, "raison": raison})
    semgrep = lire("semgrep_brut.json")
    for x in semgrep["results"]:
        if x["extra"]["severity"] == "ERROR":
            f = x["path"].replace("\\", "/")
            r = x["check_id"].rsplit(".", 1)[-1]
            case, raison = ranger_code("semgrep", r, f)
            code.append({"outil": "semgrep", "regle": r, "fichier": f,
                         "ligne": x["start"]["line"], "case": case, "raison": raison})

    def par_regle(lignes, sev, regle, fich):
        """« sévérité règle racine » -> nombre (racine = app ou scripts)."""
        return dict(Counter(f"{sev(x)} {regle(x)} {fich(x).split('/')[0]}" for x in lignes).most_common())

    sans_case = [x for x in back + front + code if not x["case"]]
    critiques_servies = [x for x in back if x["severite"] == "critical" and x["case"] != HORS_IMAGE] + \
                        [x for x in front if x["severite"] == "critical" and x["role"] != CONSTRUCTION]
    resultat = {
        "outils": {"pip-audit": "2.10.1", "bandit": "1.9.4", "semgrep": semgrep.get("version"),
                   "npm audit": "npm 11.17.0", "osv": "api.osv.dev querybatch"},
        "back": {
            "avis": len(back), "paquets": len({x["paquet"] for x in back}),
            "bases_en_desaccord": [list(t) for t in une_seule_base],
            "par_case": _comptes(back), "par_severite": _comptes(back, "severite"),
            "detections": back,
        },
        "front": {
            "start": start, "avis": len(front), "paquets": len(npm_touches),
            "osv_sans_npm": sorted(osv_front - npm_touches),
            "npm_sans_osv": sorted(npm_touches - osv_front),
            "par_case": _comptes(front), "par_role": _comptes(front, "role"),
            "detections": front,
        },
        "code": {
            "bandit": {"total": len(bandit), "par_severite": _comptes(bandit, "issue_severity"),
                       "par_regle": par_regle(bandit, lambda x: x["issue_severity"],
                                              lambda x: x["test_id"], lambda x: x["filename"].replace("\\", "/"))},
            "semgrep": {"total": len(semgrep["results"]), "erreurs_outil": len(semgrep.get("errors", [])),
                        "par_regle": par_regle(semgrep["results"], lambda x: x["extra"]["severity"],
                                               lambda x: x["check_id"].rsplit(".", 1)[-1],
                                               lambda x: x["path"].replace("\\", "/"))},
            "hautes_relues": code,
        },
        "garde_host_sans_cle": garde_host(),
        "critiques_servies": [{"paquet": x["paquet"], "avis": x["avis"], "case": x["case"]} for x in critiques_servies],
        "sans_case": len(sans_case),
    }
    a.sortie.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"back {len(back)} avis, front {len(front)} avis, code {len(code)} hautes, "
                     f"critiques servies {len(critiques_servies)}, sans case {len(sans_case)}\n")
    return 1 if sans_case else 0


if __name__ == "__main__":
    raise SystemExit(main())
