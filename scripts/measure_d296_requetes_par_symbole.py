"""D296 — compter, requête par requête, ce que coûte UNE quote enrichie.

D292 a mesuré le total (48 requêtes HTTP pour les 9 symboles de
`/macro-context`, 5,3 par symbole) sans dire d'OÙ elles viennent. La piste (a)
de D296 — « lire moins par symbole » — ne se juge qu'avec ce détail : quelle
étape de `_sync_fetch_market_history` émet quelle requête, et lesquelles
portent une donnée que le payload n'utilise pas, ou que la session a déjà.

Chaque requête est attribuée à la ligne de `yfinance_service.py` qui l'a
déclenchée (la frame la plus profonde de ce fichier dans la pile), à son hôte,
son chemin, et ses paramètres `range` / `interval` / `modules`.

Deux passages sur la MÊME session, comme en production (un service partagé) :
le premier paie le jeton (`getcrumb`) et le cookie, le second montre le régime
établi. Le budget de débit n'est PAS desserré : le script passe par le vrai
`YAHOO_LIMITER`, donc il dure ce que dure la route.

    python -m scripts.measure_d296_requetes_par_symbole --fetch   # réseau, fige le JSON
    python -m scripts.measure_d296_requetes_par_symbole           # relit le gel

`--gel <nom>` écrit (ou relit) un autre gel de `docs/phase0/` : D296-a1 a figé
`d296-requetes-avant-a1.json` et `d296-requetes-apres-a1.json`, le même jour, pour
comparer le compte ET le contrat servi sans écraser le relevé de départ.

Sortie 3 si Yahoo ne répond à aucun symbole (rien n'est écrit) : une panne du
poste ne doit pas se figer en « zéro requête ».
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
GEL = ROOT / "docs" / "phase0" / "d296-requetes-par-symbole.json"
GEL_CHAMPS = ROOT / "docs" / "phase0" / "d296-champs-lus.json"

# Les neuf symboles de `/macro-context` mesurés par D292 (portefeuille du
# 2026-12-27) : trois indices, six contrats à terme.
SYMBOLES = ["^FTSE", "^GDAXI", "^GSPC", "BZ=F", "CL=F", "GC=F", "HG=F", "NG=F", "SI=F"]
SERVICE_FILE = "yfinance_service.py"


def _origine() -> str:
    """`fonction:ligne` de la frame la plus profonde de `yfinance_service.py`."""
    for frame in reversed(traceback.extract_stack()):
        if frame.filename.endswith(SERVICE_FILE):
            return f"{frame.name}:{frame.lineno}"
    return "hors_service"


def _decrire(url: str, kwargs: dict) -> dict:
    parsed = urlparse(url)
    params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    params.update({k: str(v) for k, v in (kwargs.get("params") or {}).items()})
    return {
        "hote": parsed.netloc,
        "chemin": parsed.path,
        "range": params.get("range"),
        "interval": params.get("interval"),
        "modules": params.get("modules"),
    }


def _instrumenter(journal: list[dict]):
    from app.services import yfinance_service as ys

    def envelopper(nom):
        origine_parent = getattr(ys._SessionMesuree, nom)

        def verbe(self, *args, **kwargs):
            url = args[1] if nom == "request" and len(args) > 1 else (args[0] if args else kwargs.get("url", ""))
            entree = {"verbe": nom, "origine": _origine(), **_decrire(str(url), kwargs)}
            debut = time.perf_counter()
            try:
                reponse = origine_parent(self, *args, **kwargs)
                entree["statut"] = getattr(reponse, "status_code", None)
                return reponse
            except Exception as e:  # noqa: BLE001 — relevé, puis relevé tel quel
                entree["statut"] = f"levee:{type(e).__name__}"
                raise
            finally:
                entree["duree_s"] = round(time.perf_counter() - debut, 3)
                journal.append(entree)

        setattr(ys._SessionMesuree, nom, verbe)

    for nom in ("request", "get", "post"):
        envelopper(nom)


def fetch(gel_path: Path = GEL) -> int:
    from app.cache import Cache
    from app.services.yfinance_service import YFinanceService

    journal: list[dict] = []
    _instrumenter(journal)
    service = YFinanceService(Cache())
    passages = []
    for numero in (1, 2):
        lignes = []
        for symbole in SYMBOLES:
            avant = len(journal)
            debut = time.perf_counter()
            try:
                raw = service._sync_fetch_market_history(symbole)
                erreur = None
            except Exception as e:  # noqa: BLE001
                raw, erreur = None, f"{type(e).__name__}: {e}"
            lignes.append(
                {
                    "symbole": symbole,
                    "duree_s": round(time.perf_counter() - debut, 3),
                    "repondu": raw is not None,
                    "erreur": erreur,
                    "closes_basis": (raw or {}).get("closes_basis"),
                    # D296-a1 : le contrat servi doit rester le même, requêtes en moins.
                    "futures_contract": ((raw or {}).get("quote") or {}).get("futures_contract"),
                    "futures_contract_refusal": ((raw or {}).get("quote") or {}).get("futures_contract_refusal"),
                    "instrument_type": ((raw or {}).get("quote") or {}).get("instrument_type"),
                    "weekend": "last_traded" in ((raw or {}).get("quote") or {}),
                    "requetes": journal[avant:],
                }
            )
        passages.append({"passage": numero, "symboles": lignes})
    if not any(l["repondu"] for p in passages for l in p["symboles"]):
        print("aucun symbole n'a repondu : panne du poste ou de Yahoo, rien d'ecrit")
        return 3
    gel = {
        "mesure_le": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "yfinance": __import__("yfinance").__version__,
        "symboles": SYMBOLES,
        "passages": passages,
    }
    gel_path.write_text(json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"gel ecrit : {gel_path.relative_to(ROOT)}")
    return 0


# Les champs des métadonnées que `_sync_fetch_market_history` et
# `_listed_contract` LISENT. Le reste des métadonnées ne fait pas le payload.
CHAMPS_META = [
    "regularMarketPrice",
    "previousClose",
    "regularMarketChangePercent",
    "regularMarketTime",
    "currentTradingPeriod",
    "exchangeTimezoneName",
    "instrumentType",
    "currency",
]
# Les deux champs de `.info` que `_listed_contract` lit, sur les ~100 qu'il télécharge.
CHAMPS_INFO = ["underlyingExchangeSymbol", "expireIsoDate"]


def _meta_brute(ticker) -> dict:
    """Les métadonnées que `history(period="1y")` a DÉJÀ rapportées, sans requête."""
    ph = ticker._lazy_load_price_history()
    return dict(ph._history_metadata or {})


def _extrait(meta: dict) -> dict:
    out = {k: meta.get(k) for k in CHAMPS_META}
    regular = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    out["currentTradingPeriod"] = {"regular_start": regular.get("start")} if regular else None
    return out


def champs() -> int:
    """C2/C3 : la requête `5d`/`1h` et `.info` portent-elles ce que la `1y` n'a pas ?"""
    import yfinance as yf

    from app.cache import Cache
    from app.services.yfinance_service import YFinanceService

    service = YFinanceService(Cache())
    lignes = []
    for symbole in SYMBOLES:
        t = yf.Ticker(symbole, session=service.session)
        t.history(period="1y")
        m1y = _extrait(_meta_brute(t))
        m5d = _extrait(t.history_metadata)
        ligne = {"symbole": symbole, "meta_1y": m1y, "meta_5d_1h": m5d}
        if m5d.get("instrumentType") == "FUTURE":
            q = t._quote
            v7 = (q._fetch_additional_info() or {}).get("quoteResponse", {}).get("result") or [{}]
            qs = (q._fetch(["financialData", "quoteType", "defaultKeyStatistics", "assetProfile", "summaryDetail"]) or {})
            qs_res = (qs.get("quoteSummary", {}).get("result") or [{}])[0]
            aplati = {k1: v1 for v in qs_res.values() if isinstance(v, dict) for k1, v1 in v.items()}
            ligne["info_v7"] = {k: v7[0].get(k) for k in CHAMPS_INFO}
            ligne["info_quoteSummary"] = {k: aplati.get(k) for k in CHAMPS_INFO}
            contrat = ligne["info_v7"]["underlyingExchangeSymbol"] or ligne["info_quoteSummary"]["underlyingExchangeSymbol"]
            if contrat:
                n = yf.Ticker(contrat, session=service.session)
                n.history(period="1y")
                ligne["contrat"] = contrat
                ligne["contrat_meta_1y"] = _extrait(_meta_brute(n))
                ligne["contrat_meta_5d_1h"] = _extrait(n.history_metadata)
        lignes.append(ligne)
    if not any(l["meta_5d_1h"].get("regularMarketPrice") for l in lignes):
        print("aucune metadonnee lue : panne du poste ou de Yahoo, rien d'ecrit")
        return 3
    gel = {
        "mesure_le": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "champs_meta": CHAMPS_META,
        "champs_info": CHAMPS_INFO,
        "symboles": lignes,
    }
    GEL_CHAMPS.write_text(json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"gel ecrit : {GEL_CHAMPS.relative_to(ROOT)}")
    return 0


def rapport_champs() -> int:
    gel = json.loads(GEL_CHAMPS.read_text(encoding="utf-8"))
    print(f"\nchamps, mesure le {gel['mesure_le']}")
    for l in gel["symboles"]:
        paires = [("", l["meta_1y"], l["meta_5d_1h"])]
        if "contrat" in l:
            paires.append((l["contrat"], l["contrat_meta_1y"], l["contrat_meta_5d_1h"]))
        for nom, a, b in paires:
            ecarts = [k for k in CHAMPS_META if a.get(k) != b.get(k)]
            print(f"  {l['symbole']:7} {nom:11} ecarts 1y vs 5d/1h : {ecarts or 'aucun'}")
            for k in ecarts:
                print(f"      {k}: 1y={a.get(k)!r}  5d/1h={b.get(k)!r}")
        if "info_v7" in l:
            print(f"      v7={l['info_v7']}  quoteSummary={l['info_quoteSummary']}")
        if "contrat" in l:
            # D296-a2 : le contrôle D148 passerait-il par le SEUL cours de la `1y` du contrat ?
            q, c1 = l["meta_5d_1h"], l["contrat_meta_1y"]
            prix_q, prix_c = q.get("regularMarketPrice"), c1.get("regularMarketPrice")
            passe = bool(prix_q and prix_c and abs(prix_c - prix_q) <= abs(prix_q) * 0.0002)
            print(f"      controle D148 par le seul cours de la 1y : {'passe' if passe else 'ECHOUE'} ({prix_c!r} contre {prix_q!r})")
    return 0


def rapport(gel_path: Path = GEL) -> int:
    gel = json.loads(gel_path.read_text(encoding="utf-8"))
    print(f"mesure le {gel['mesure_le']}, yfinance {gel['yfinance']}")
    for p in gel["passages"]:
        total = sum(len(l["requetes"]) for l in p["symboles"])
        print(f"\npassage {p['passage']} : {total} requetes pour {len(p['symboles'])} symboles")
        par_origine: Counter = Counter()
        for l in p["symboles"]:
            contrat = (l.get("futures_contract") or {}).get("symbol") or l.get("futures_contract_refusal") or ""
            print(f"  {l['symbole']:8} {len(l['requetes']):2} req  {l['duree_s']:6.2f} s  {l['instrument_type']}  {l['closes_basis']}  {contrat}")
            for r in l["requetes"]:
                cle = f"{r['origine']} {r['chemin']} range={r['range']} interval={r['interval']} modules={r['modules']}"
                par_origine[cle] += 1
        print("  par origine :")
        for cle, n in par_origine.most_common():
            print(f"    {n:3}  {cle}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--champs", action="store_true", help="réseau : fige les champs lus, 1y contre 5d/1h")
    parser.add_argument("--gel", help="nom d'un autre gel de docs/phase0/ (ex. d296-requetes-apres-a1.json)")
    args = parser.parse_args()
    gel_path = GEL.parent / args.gel if args.gel else GEL
    if args.fetch:
        return fetch(gel_path)
    if args.champs:
        return champs()
    rapport(gel_path)
    return rapport_champs() if GEL_CHAMPS.exists() and not args.gel else 0


if __name__ == "__main__":
    sys.exit(main())
