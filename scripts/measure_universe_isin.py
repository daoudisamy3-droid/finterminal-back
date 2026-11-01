"""La source de `universe` porte-t-elle un ISIN, et que vaudrait-il ?

La Phase 0 commune a conclu « rapprochement par ISIN NUL par construction »
parce que la TABLE `universe` ne porte ni ISIN ni LEI, et que l'ingérer
demanderait « un appel `/profile` par titre, et FMP seul le sert »
(`docs/phase0/equipe-fonds.md` §4).

**Cette mesure teste l'autre moitié de la phrase** : les 88 CSV de
JerBouma/FinanceDatabase — ceux que `scripts/refresh_universe.py` télécharge
DÉJÀ — portent une colonne `isin`, que notre ingestion ne garde pas. Si sa
couverture est bonne, le rapprochement par ISIN ne coûte ni appel réseau ni
fournisseur payant : il coûte une colonne.

    python -m scripts.measure_universe_isin            # tout
    python -m scripts.measure_universe_isin couverture # une sous-mesure

Sous-mesures : `couverture` (part des symboles de l'univers qui ont un ISIN en
amont), `afsc` (taux de rapprochement d'AFSC par ISIN, à comparer aux 56,47 %
par ticker). `DATABASE_URL` est requise, en lecture seule.

Résultats bruts : `docs/phase0/universe-isin-mesures.json`.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

BASE = "https://raw.githubusercontent.com/JerBouma/FinanceDatabase/main/database/equities"
API = "https://api.github.com/repos/JerBouma/FinanceDatabase/contents/database/equities"
TIMEOUT = httpx.Timeout(120.0, connect=20.0)

AFSC_URL = "https://afsc.org/sites/default/files/2025-07/investigate-dataset-july-2025.xlsx"

results: dict[str, Any] = {}


def _write(text: str) -> None:
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


def _cache() -> Path:
    """Le dossier de telechargement, jamais le repertoire courant.

    **`Path("") or defaut` ne rend PAS le defaut** : `Path("")` vaut
    `Path(".")`, qui est VRAI. La variable etant absente, la premiere version
    de cette fonction a donc deverse les 88 CSV et le classeur AFSC — 109 Mo —
    a la RACINE DU DEPOT, ou `git status` les a trouves en 89 fichiers non
    suivis. Le test porte sur la chaine, jamais sur le `Path` construit.
    """
    override = os.environ.get("PHASE0_DL_DIR", "").strip()
    base = Path(override) if override else Path.home() / ".cache" / "finterminal-phase0" / "fdb"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _fichiers(client: httpx.Client) -> list[str]:
    r = client.get(API, headers={"Accept": "application/vnd.github+json"})
    r.raise_for_status()
    return sorted(f["name"] for f in r.json() if f["name"].endswith(".csv"))


def _mapping() -> tuple[dict[str, str], dict[str, Any]]:
    """Symbole → ISIN, lu dans les 88 CSV de l'amont. Rien d'autre n'est gardé."""
    cache = _cache()
    par_symbole: dict[str, str] = {}
    stats = {"fichiers": 0, "lignes": 0, "avec_isin": 0, "octets": 0}
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        noms = _fichiers(client)
        stats["fichiers_amont"] = len(noms)
        for nom in noms:
            dest = cache / nom
            if not dest.exists() or dest.stat().st_size < 10:
                r = client.get(f"{BASE}/{nom}")
                r.raise_for_status()
                dest.write_bytes(r.content)
            data = dest.read_text(encoding="utf-8", errors="replace")
            stats["octets"] += dest.stat().st_size
            stats["fichiers"] += 1
            for row in csv.DictReader(io.StringIO(data)):
                stats["lignes"] += 1
                symbole = (row.get("symbol") or "").strip()
                isin = (row.get("isin") or "").strip()
                if isin:
                    stats["avec_isin"] += 1
                if symbole and isin:
                    par_symbole.setdefault(symbole, isin)
    return par_symbole, stats


async def _universe() -> list[dict[str, Any]]:
    import asyncpg

    url = os.environ["DATABASE_URL"]
    for prefix in ("postgresql+asyncpg://", "postgresql+psycopg://"):
        url = url.replace(prefix, "postgresql://")
    conn = await asyncpg.connect(url)
    try:
        rows = await conn.fetch("SELECT symbol, name, delisted FROM universe")
    finally:
        await conn.close()
    return [dict(r) for r in rows]


def measure_couverture() -> dict[str, str]:
    """Quelle part des symboles de `universe` a un ISIN en amont ?"""
    par_symbole, stats = _mapping()
    univers = asyncio.run(_universe())
    vivants = [r for r in univers if not r["delisted"]]
    couverts = [r for r in univers if r["symbol"] in par_symbole]
    couverts_vivants = [r for r in vivants if r["symbol"] in par_symbole]
    out = {
        "amont": stats,
        "isin_distincts_en_amont": len(set(par_symbole.values())),
        "univers_lignes": len(univers),
        "univers_vivantes": len(vivants),
        "univers_avec_isin": len(couverts),
        "univers_vivantes_avec_isin": len(couverts_vivants),
        "taux_pct": round(100 * len(couverts) / len(univers), 2) if univers else None,
        "taux_vivantes_pct": (
            round(100 * len(couverts_vivants) / len(vivants), 2) if vivants else None
        ),
    }
    results["couverture"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))
    return par_symbole


def measure_afsc(par_symbole: dict[str, str] | None = None) -> None:
    """Le pivot AFSC se rapproche-t-il MIEUX par ISIN que par ticker (56,47 %) ?"""
    import openpyxl

    if par_symbole is None:
        par_symbole, _ = _mapping()
    # L'ISIN amont, inversé : un ISIN peut porter plusieurs cotations.
    par_isin: dict[str, list[str]] = {}
    for symbole, isin in par_symbole.items():
        par_isin.setdefault(isin, []).append(symbole)

    dest = _cache() / "afsc.xlsx"
    if not dest.exists():
        with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
            r = client.get(AFSC_URL, headers={"User-Agent": "FinTerminal/phase0 (mesure)"})
            r.raise_for_status()
            dest.write_bytes(r.content)

    wb = openpyxl.load_workbook(dest, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = ws.iter_rows(values_only=True)
    entete = [str(h).strip() if h is not None else "" for h in next(rows)]
    idx = {h: i for i, h in enumerate(entete)}
    lignes = []
    for row in rows:
        if not any(row):
            continue
        lignes.append(
            {
                "nom": str(row[idx["Company Standard Name"]] or "").strip(),
                "isin": str(row[idx["Primary ISIN"]] or "").strip(),
                "ticker": str(row[idx["Primary Symbol"]] or "").strip(),
            }
        )
    wb.close()

    univers = asyncio.run(_universe())
    symboles = {r["symbol"] for r in univers}

    par_ticker = [a for a in lignes if a["ticker"] and a["ticker"] in symboles]
    par_isin_hits = [a for a in lignes if a["isin"] and a["isin"] in par_isin]
    # Et ce que l'ISIN apporte EN PLUS du ticker : c'est le seul chiffre qui
    # décide d'un lot 2 bis.
    tickers_ok = {a["ticker"] for a in par_ticker}
    en_plus = [a for a in par_isin_hits if a["ticker"] not in tickers_ok]
    # Combien de lignes d'univers chaque ISIN d'AFSC atteint-il ?
    lignes_atteintes = sum(len(par_isin[a["isin"]]) for a in par_isin_hits)
    exemples = [
        {
            "nom": a["nom"],
            "isin": a["isin"],
            "ticker_afsc": a["ticker"],
            "symboles_univers": par_isin[a["isin"]][:6],
        }
        for a in en_plus[:8]
    ]
    out = {
        "afsc_lignes": len(lignes),
        "rapproches_par_ticker": len(par_ticker),
        "taux_ticker_pct": round(100 * len(par_ticker) / len(lignes), 2) if lignes else None,
        "rapproches_par_isin": len(par_isin_hits),
        "taux_isin_pct": round(100 * len(par_isin_hits) / len(lignes), 2) if lignes else None,
        "societes_que_SEUL_l_isin_rapproche": len(en_plus),
        "lignes_univers_atteintes_par_isin": lignes_atteintes,
        "exemples_gagnes": exemples,
        "isin_distincts_en_amont": len(par_isin),
    }
    results["afsc"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))


def main(argv: list[str]) -> int:
    demandees = [a for a in argv if not a.startswith("-")] or ["couverture", "afsc"]
    mapping: dict[str, str] | None = None
    for nom in demandees:
        _write(f"\n===== {nom} =====")
        if nom == "couverture":
            mapping = measure_couverture()
        elif nom == "afsc":
            measure_afsc(mapping)
        else:
            _write(f"sous-mesure inconnue : {nom}")
            return 2
    dest = Path("docs/phase0/universe-isin-mesures.json")
    if dest.parent.is_dir():
        ancien = {}
        if dest.exists():
            try:
                ancien = json.loads(dest.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                ancien = {}
        ancien.update(results)
        dest.write_text(json.dumps(ancien, ensure_ascii=False, indent=2), encoding="utf-8")
        _write(f"\nmesures écrites dans {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
