"""R150 / P21-0 — carnet d'ordres : ce qu'IEX publie gratuitement.

    python -m scripts.measure_p21_iex

Critères : `docs/phase0/carnet-ordres-iex.md`, poussés avant la mesure.
Gel : `docs/phase0/carnet-ordres-iex.json`.

Aucun fichier PCAP n'est téléchargé en entier : **64 Kio au plus par fichier**
(plafond écrit d'avance), pour lire l'en-tête gzip. Aucun code de dépôt tiers
n'est téléchargé ni lancé : les lecteurs libres se lisent par `gh api`.

Codes de sortie : 0 relevé écrit ; 3 un contrôle n'a pas répondu (réseau),
rien n'est écrit.
"""

from __future__ import annotations

import html
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "carnet-ordres-iex.json"

#: Un nom de client générique, jamais l'adresse de Daoudi.
AGENT = "FinTerminal/1.0 (measurement probe)"
TIMEOUT = 60.0
LISTING = "https://marketdata.iex.io/equities/pcaps/index.html?embed=1"
BASE = "https://marketdata.iex.io/equities/pcaps/"
TERMS = "https://www.iex.io/legal/hist-data-terms"
FLUX = ("TOPS", "DEEP", "DPLC", "DPLS")
#: Plafond de lecture par fichier, écrit d'avance (critère C2).
PLAFOND_LECTURE = 64 * 1024
#: Plafond de taille d'un fichier d'une séance, écrit d'avance (verdict).
PLAFOND_FICHIER = 1024**3
ECART_MAX = 0.01
#: Dépôts nommés par la file ; le propriétaire est cherché, pas deviné.
LECTEURS = ("iex_parser", "iex-cppparser", "go-iex", "iextrading4j-hist")

ROW = re.compile(
    r'<td class="date">(\d{4}-\d{2}-\d{2})</td><td><a href="\./([^"]+)">[^<]*</a>'
    r'<small>[^<]*</small></td><td class="size" title="([\d,]+) bytes">'
)


class Reseau(Exception):
    """Un contrôle n'a pas répondu : on ne conclut pas sur une panne."""


def _get(client: httpx.Client, url: str, **kw) -> httpx.Response:
    try:
        return client.get(url, **kw)
    except httpx.HTTPError as exc:
        raise Reseau(f"{url} : {type(exc).__name__}") from exc


def lire_listing(client: httpx.Client) -> list[dict]:
    r = _get(client, LISTING)
    if r.status_code != 200:
        raise Reseau(f"listing : HTTP {r.status_code}")
    lignes = []
    for date, chemin, octets in ROW.findall(r.text):
        flux = next((f for f in FLUX if f"_{f}" in chemin), None)
        lignes.append({
            "date": date, "fichier": chemin.rsplit("/", 1)[-1], "chemin": chemin,
            "flux": flux, "octets_listing": int(octets.replace(",", "")),
        })
    if not lignes:
        raise Reseau("listing lu mais aucune ligne reconnue")
    return lignes


def controler_fichier(client: httpx.Client, ligne: dict) -> dict:
    """HEAD pour la taille ; 64 Kio au plus pour l'en-tête gzip."""
    url = BASE + ligne["chemin"]
    try:
        h = client.head(url)
        with client.stream("GET", url, headers={"Range": f"bytes=0-{PLAFOND_LECTURE - 1}"}) as r:
            recu = b""
            for bloc in r.iter_bytes():
                recu += bloc
                if len(recu) >= PLAFOND_LECTURE:
                    break
            statut_get = r.status_code
    except httpx.HTTPError as exc:
        raise Reseau(f"{url} : {type(exc).__name__}") from exc
    octets_head = int(h.headers.get("content-length", -1))
    ecart = abs(octets_head - ligne["octets_listing"]) / ligne["octets_listing"]
    return {
        "octets_head": octets_head,
        "statut_head": h.status_code,
        "statut_get_partiel": statut_get,
        "accept_ranges": h.headers.get("accept-ranges"),
        "octets_lus": min(len(recu), PLAFOND_LECTURE),
        "gzip": recu[:2] == b"\x1f\x8b",
        "ecart_listing_head": round(ecart, 6),
    }


def lire_conditions(client: httpx.Client) -> dict:
    r = _get(client, TERMS)
    if r.status_code != 200:
        raise Reseau(f"conditions : HTTP {r.status_code}")
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", r.text, flags=re.S)
    t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)))
    debut = t.find("This document sets out the terms")
    fin = t.find("3 World Trade Center")
    corps = t[debut:fin].strip()
    clauses = re.split(r"\s(?=\d{2} )", corps)
    clauses = [c.strip() for c in clauses[1:] if re.match(r"\d{2} ", c)]
    interdit = [c for c in clauses if re.search(
        r"\b(shall not|may not|prohibit|not permitted|must not)\b.*\b(copy|copying|store|storing|redistribut|personal|non-?commercial)", c, re.I)]
    citation = next((c for c in clauses if "must cite IEX" in c), None)
    return {
        "url": TERMS,
        "clauses": len(clauses),
        "clauses_texte": clauses,
        "clauses_interdisant_copie_ou_usage": interdit,
        "citation_obligatoire": citation,
    }


def gh(route: str) -> object | None:
    sortie = subprocess.run(["gh", "api", route], capture_output=True, text=True, encoding="utf-8")
    return json.loads(sortie.stdout) if sortie.returncode == 0 else None


def lire_lecteur(nom: str) -> dict:
    """Licence, dernier commit de la branche principale, archivé ou non."""
    trouves = gh(f"search/repositories?q={nom}+in:name&per_page=5")
    items = [i for i in (trouves or {}).get("items", []) if i["name"].lower() == nom.lower()]
    if trouves is None:
        raise Reseau(f"gh search {nom}")
    if not items:
        return {"nom": nom, "depot": None, "note": "aucun dépôt de ce nom exact trouvé par la recherche GitHub"}
    items.sort(key=lambda i: -i["stargazers_count"])
    it = items[0]
    dernier = gh(f"repos/{it['full_name']}/commits?per_page=1")
    return {
        "nom": nom, "depot": it["full_name"], "etoiles": it["stargazers_count"],
        "licence": (it.get("license") or {}).get("spdx_id"),
        "archive": it["archived"], "branche": it["default_branch"],
        "dernier_commit": dernier[0]["commit"]["committer"]["date"] if dernier else None,
        "homonymes": [i["full_name"] for i in items[1:]],
    }


def verdict(fichiers: list[dict], cond: dict) -> tuple[str, str]:
    if cond["clauses_interdisant_copie_ou_usage"]:
        return "conditions d'usage incompatibles", "une clause interdit la copie, le stockage ou l'usage"
    plus_gros = max(fichiers, key=lambda f: f["octets_listing"])
    if plus_gros["octets_listing"] > PLAFOND_FICHIER:
        return "trop lourde pour Railway", (
            f"{plus_gros['fichier']} pèse {plus_gros['octets_listing']} octets compressés, "
            f"plafond fixé d'avance {PLAFOND_FICHIER}"
        )
    return "donnée utilisable", "aucun fichier au-dessus du plafond, aucune clause bloquante"


def main() -> int:
    with httpx.Client(headers={"User-Agent": AGENT}, timeout=TIMEOUT, follow_redirects=True) as client:
        try:
            lignes = lire_listing(client)
            # un fichier par flux, sur la séance la plus récente : HEAD + 64 Kio
            derniere = max(l["date"] for l in lignes)
            for l in lignes:
                l["controle"] = controler_fichier(client, l) if l["date"] == derniere else None
            cond = lire_conditions(client)
            lecteurs = [lire_lecteur(n) for n in LECTEURS]
        except Reseau as exc:
            sys.stderr.write(f"controle sans reponse, rien n'est ecrit : {exc}\n")
            return 3

    seances = sorted({l["date"] for l in lignes})
    par_flux = {}
    for f in FLUX:
        taille = [l["octets_listing"] for l in lignes if l["flux"] == f]
        par_flux[f] = {"fichiers": len(taille), "octets_min": min(taille) if taille else None,
                       "octets_max": max(taille) if taille else None,
                       "octets_total": sum(taille)}
    controles = [l["controle"] for l in lignes if l["controle"]]
    c1 = len(seances) >= 1 and all(par_flux[f]["fichiers"] >= 1 for f in FLUX)
    c2 = bool(controles) and all(
        c["gzip"] and c["ecart_listing_head"] <= ECART_MAX and c["octets_lus"] <= PLAFOND_LECTURE
        for c in controles)
    c3 = cond["clauses"] > 0 and not cond["clauses_interdisant_copie_ou_usage"]
    v, raison = verdict(lignes, cond)
    releve = {
        "mesure_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "listing": LISTING,
        "seances": {"nombre": len(seances), "premiere": seances[0], "derniere": seances[-1],
                    "liste": seances},
        "par_flux": par_flux,
        "fichiers": lignes,
        "conditions": cond,
        "lecteurs": lecteurs,
        "criteres": {"C1": c1, "C2": c2, "C3": c3},
        "verdict": v, "raison": raison,
    }
    GEL.write_text(json.dumps(releve, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(f"verdict : {v} ({raison}) ; C1 {c1} C2 {c2} C3 {c3}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
