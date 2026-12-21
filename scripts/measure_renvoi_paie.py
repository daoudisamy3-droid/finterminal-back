"""R117 : combien de circulaires RENVOIENT leur tableau de paie à un autre dépôt.

    python -m scripts.measure_renvoi_paie --fetch   # lit la SEC (poste)
    python -m scripts.measure_renvoi_paie           # relit le gel

Protocole et critères, commités et poussés AVANT la lecture :
`docs/phase0/renvoi-paie.md` (premier commit de `lot/r117-renvoi-paie`).

Le panel vient du gel de `D203-29` (`tableaux-de-paie-vides-brut.json`), qui ne
porte que des COMPTES : il dit « 0 ligne servie », jamais `rows_not_read`. Le
panel est donc « tableau sorti VIDE » et non « vide avec des lignes non lues »
comme les critères l'écrivaient — un ensemble PLUS LARGE, qui ne peut pas
cacher un renvoi, seulement ajouter des sociétés qui n'ont rien publié. L'écart
est dit ici plutôt qu'arrangé.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

GEL = Path("docs/phase0/tableaux-de-paie-vides-brut.json")
BRUT = Path("docs/phase0/renvoi-paie-brut.json")
OUT = Path("docs/phase0/renvoi-paie.json")

# Les trois cas que la dette a NOMMÉS, cités du document. C1 porte sur eux.
TEMOINS_C1 = ("PGY", "LOGC", "ABVC")
#: Au plus ce nombre de sociétés SERVIES, pour C2. Dix suffisent au critère, et
#: lire les 86 doublerait la lecture pour une garde déjà franche.
TEMOINS_C2 = 12
SEUIL_C3 = 0.20
C4_SECONDS = 600

#: La règle JUGÉE, écrite avant : `incorporated by reference` ET, dans la même
#: phrase, un rapport annuel ou `Part III`. Rien ne se devine.
_RENVOI = re.compile(
    r"[^.;]{0,400}incorporated\s+(?:herein\s+)?by\s+reference[^.;]{0,400}",
    re.I | re.S,
)
_CIBLE = re.compile(r"10-?K(?:/A)?|annual\s+report\s+on\s+form\s+10-?K|part\s+III", re.I)
#: RESSERRAGE DECIDE APRES LA PREMIERE LECTURE, et c'est dit plutot qu'arrange.
#: La regle ecrite avant ne demandait que `incorporated by reference` + une
#: cible. Jugee sur `PGY`, elle a « passe » C1 SUR LA MAUVAISE PHRASE : celle
#: de l'independance des administrateurs, alors que la circulaire en porte
#: trois renvois et que la bonne est « the following executive compensation
#: tables and information is incorporated by reference to Part III, Item 11 ».
#: Un renvoi trouve au mauvais endroit n'est pas une mesure : une circulaire
#: renvoie toujours QUELQUE CHOSE. Sur les 15 candidats du premier passage,
#: ZERO citait les tableaux de remuneration.
_PAIE = re.compile(r"compensation|salary|fees\s+earned", re.I)
#: Les TABLEAUX eux-memes, au present : c'est la seule formulation qui dise
#: « ils sont ailleurs », par opposition a une reference incidente a un
#: rapport annuel de 2014 ou a un exhibit de reglement.
_TABLEAUX = re.compile(r"compensation\s+tables", re.I)
#: Presence d'un en-tete de tableau de paie, independamment du renvoi.
_ENTETE = re.compile(r"\bSalary\b|\bFees\s+Earned\b", re.I)


def _texte(html: str) -> str:
    sans = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    sans = re.sub(r"(?s)<[^>]+>", " ", sans)
    sans = sans.replace("&nbsp;", " ").replace("&#160;", " ").replace("&amp;", "&")
    return re.sub(r"\s+", " ", sans)


def classer(texte: str) -> dict[str, Any]:
    """La cause du vide, CITÉE. Jamais déduite."""
    texte = texte or ""
    phrases = [
        p for p in _RENVOI.findall(texte) if _CIBLE.search(p) and _PAIE.search(p)
    ]
    tableaux = [p for p in phrases if _TABLEAUX.search(p)]
    retenues = tableaux or phrases
    if retenues:
        return {
            "cause": "incorporated_by_reference",
            "quote": " ".join(retenues[0].split())[:420],
            "names_10ka": any(re.search(r"10-?K/A", p, re.I) for p in retenues),
            "names_the_tables": bool(tableaux),
            "referral_sentences": len(phrases),
            "serves_pay_headers": bool(_ENTETE.search(texte)),
        }
    # LA CAUSE « TIRET IMPRIME » N'EST PAS SERVIE PAR CE LOT, et c'est un refus
    # mesure : sur le texte d'`ABVC`, le cas qui l'a motivee, aucun detecteur de
    # tiret ne mord -- le tiret vit DANS UNE CELLULE, et la mise a plat du texte
    # le colle a ses voisins. Livrer un detecteur qui ne detecte pas serait pire
    # qu'un trou : il dirait « ce n'est pas ca » avec l'autorite d'une mesure.
    return {
        "cause": None,
        "quote": None,
        "names_10ka": False,
        "names_the_tables": False,
        "referral_sentences": 0,
        "serves_pay_headers": bool(_ENTETE.search(texte)),
    }


def panel() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    blocs = json.loads(GEL.read_text(encoding="utf-8"))["panels"]
    vides: list[tuple[str, str]] = []
    servies: list[tuple[str, str]] = []
    for bloc in blocs.values():
        for symbol, row in bloc.items():
            n = (row.get("executives") or {}).get("after")
            acc = row.get("accession")
            if not acc:
                continue
            if n == 0:
                vides.append((symbol, acc))
            elif isinstance(n, int) and n > 0:
                servies.append((symbol, acc))
    return vides, servies


def _primary(submissions: Any, accession: str) -> str | None:
    """Le nom du document PRINCIPAL, lu dans l'index des dépôts.

    La première version devinait : premier `.htm` de `index.json` qui ne finit
    pas par `-index.htm`. **C'est faux et c'est pour ça qu'elle a été jetée** —
    un répertoire de DEF 14A liste aussi ses annexes et son `FilingSummary`, et
    rien ne garantit que le principal arrive en tête. Une sonde qui lit la
    mauvaise pièce ne trouve aucun renvoi et conclut « rien à signaler » : le
    faux négatif le plus coûteux, parce qu'il ressemble à une mesure.

    `primaryDocument` est servi par la SEC à côté de l'accession, il est déjà
    caché 24 h avec `submissions`, et il coûte donc UNE requête de moins par
    société — la lecture du panel passe de deux appels à un.
    """
    recent = ((submissions or {}).get("filings") or {}).get("recent") or {}
    accs = recent.get("accessionNumber") or []
    docs = recent.get("primaryDocument") or []
    for acc, doc in zip(accs, docs):
        if acc == accession:
            return doc or None
    return None


async def _document(service: Any, cik: str, accession: str, document: str) -> str:
    """Le document principal de la circulaire, par le chemin du dépôt.

    `service.limiter` EST `SEC_LIMITER` en production, et `service.client`
    porte l'en-tête d'identification : aucune requête ne sort du budget.
    """
    naked = accession.replace("-", "")
    url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{naked}/{document}"
    await service.limiter.acquire()
    return (await service.client.get(url)).text


async def fetch() -> None:
    from app.cache import Cache
    from app.services.edgar import EDGARService

    vides, servies = panel()
    cibles = (
        [(s, a, "vide") for s, a in vides]
        + [(s, a, "servie") for s, a in servies[:TEMOINS_C2]]
        + [(s, None, "temoin_c1") for s in TEMOINS_C1]
    )
    service = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], Cache())
    out: dict[str, Any] = {}
    started = time.monotonic()
    try:
        for symbol, accession, kind in cibles:
            try:
                cik = await service.get_cik(symbol)
                # `submissions` est caché 24 h et porte DEUX choses dont on a
                # besoin : l'accession du témoin C1, et le nom du document
                # principal de chaque circulaire.
                sub = await service.get_submissions(symbol)
                if accession is None:
                    recent = ((sub or {}).get("filings") or {}).get("recent") or {}
                    forms = recent.get("form") or []
                    accs = recent.get("accessionNumber") or []
                    accession = next(
                        (a for f, a in zip(forms, accs) if f == "DEF 14A"), None
                    )
                    if accession is None:
                        out[symbol] = {"kind": kind, "error": "no_def14a"}
                        continue
                document = _primary(sub, accession)
                if not document:
                    out[symbol] = {
                        "kind": kind,
                        "accession": accession,
                        "error": "primary_document_absent_from_index",
                    }
                    print(f"  {symbol}: document principal introuvable", flush=True)
                    continue
                html = await _document(service, cik, accession, document)
                verdict = classer(_texte(html))
                out[symbol] = {
                    "kind": kind,
                    "accession": accession,
                    "bytes": len(html),
                    **verdict,
                }
                print(f"  {symbol}: {verdict['cause'] or 'aucune cause nommee'}", flush=True)
            except Exception as e:  # noqa: BLE001
                out[symbol] = {"kind": kind, "error": f"{type(e).__name__}: {e}"[:160]}
                print(f"  {symbol}: erreur {type(e).__name__}", flush=True)
    finally:
        await service.close()
    BRUT.write_text(
        json.dumps(
            {"seconds_total": round(time.monotonic() - started, 1), "rows": out},
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print("gel ecrit :", BRUT.resolve(), flush=True)


def juger() -> None:
    raw = json.loads(BRUT.read_text(encoding="utf-8"))
    rows = raw["rows"]
    vides = {s: r for s, r in rows.items() if r.get("kind") == "vide" and not r.get("error")}
    servies = {s: r for s, r in rows.items() if r.get("kind") == "servie" and not r.get("error")}
    renvois = {s: r for s, r in vides.items() if r.get("cause") == "incorporated_by_reference"}
    faux = {s: r for s, r in servies.items() if r.get("cause") == "incorporated_by_reference"}
    c1 = {
        s: rows.get(s, {}).get("cause")
        for s in TEMOINS_C1
    }
    part = len(renvois) / len(vides) if vides else 0.0
    verdicts = {
        "C1": (
            c1.get("PGY") == "incorporated_by_reference"
            and c1.get("LOGC") == "incorporated_by_reference"
            and c1.get("ABVC") != "incorporated_by_reference"
        ),
        "C2": not faux,
        "C3": part >= SEUIL_C3,
        "C4": raw["seconds_total"] < C4_SECONDS,
    }
    resume = {
        "panel_vides_lues": len(vides),
        "temoins_servies_lues": len(servies),
        "renvois": len(renvois),
        "part_renvois": round(part, 4),
        "seuil_C3": SEUIL_C3,
        "faux_positifs": sorted(faux),
        "temoins_C1": c1,
        "seconds_total": raw["seconds_total"],
        "verdicts": verdicts,
        "renvois_cites": {s: r.get("quote") for s, r in sorted(renvois.items())[:12]},
        "nomment_10ka": sum(1 for r in renvois.values() if r.get("names_10ka")),
        "erreurs": sorted(s for s, r in rows.items() if r.get("error")),
    }
    OUT.write_text(json.dumps(resume, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in resume.items():
        if k != "renvois_cites":
            print(f"{k}: {v}")
    print("juge ecrit :", OUT.resolve())


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args()
    if args.fetch:
        asyncio.run(fetch())
    juger()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
