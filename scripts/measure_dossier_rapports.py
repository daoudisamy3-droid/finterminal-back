"""Lot 24-0 — Phase 0 : le dossier figé des rapports, et le lien au journal du lot 23.

Le texte du lot 24 (ticket `#749`, Daoudi le 2026-11-30) demande un dossier
`report_dossier` qui porte « les identifiants du journal du lot 23 », et place
la rédaction sur le pilote local (`claude -p`). Or le pilote n'a pas de base :
il ne voit le journal (`mcp_call_log`) qu'à travers ce que le MCP lui rend.
Cette sonde mesure ce que le rédacteur peut en retrouver, avant qu'une ligne
n'entre dans `app/` :

1. **Le numéro de ligne.** `relay_get` rend `{"http_status", "body"}` et rien
   d'autre ; `record` ne rend rien. Constat lu dans le code, rappelé ici par
   un appel réel de `relay_get` sur une application de test.

2. **L'empreinte.** Le journal garde `sha256(octets servis)`. Le client, lui,
   reçoit le résultat réécrit par le SDK MCP (`pydantic_core.to_json(...,
   indent=2)`, `mcp/server/fastmcp/utilities/func_metadata.py`). Question :
   en relisant ce texte (`json.loads`) puis en le réécrivant comme Starlette
   (`ensure_ascii=False`, `allow_nan=False`, `separators=(",", ":")`), le
   rédacteur retrouve-t-il l'empreinte du journal, octet pour octet ?

   Panel fixé par une règle, pas choisi : **chaque** `docs/phase0/*.json` du
   dépôt sert de corps (des réponses réelles figées par les lots précédents,
   flottants, accents, listes imbriquées). Chacun est servi par une route
   FastAPI de test, comme les vraies routes (le corps rendu tel quel), traverse
   `relay_get`, puis la conversion du SDK, puis la relecture côté client.

   Critères fixés AVANT la lecture :
   - C1 : sur les corps transportés (sous le plafond, sérialisables sans NaN),
     l'empreinte recalculée égale celle du journal pour **100 %** d'entre eux.
     Un seul écart → le dossier ne peut pas citer le journal par l'empreinte,
     et 24-1 doit faire rendre le numéro de ligne par `relay_get`.
   - C2 : les corps exclus (au-dessus du plafond, NaN refusé par Starlette)
     sont comptés et nommés, jamais retirés en silence.

3. **Les sources déposées** (`docs/sources/anthropics-fs-*`) : empreintes.

Aucun réseau, aucune base (`DATABASE_URL` absente : `record` ne journalise
rien, c'est son chemin documenté).

Usage :

    python -m scripts.measure_dossier_rapports

Codes de sortie : 0 mesuré ; 2 source déposée altérée (rien d'écrit).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parents[1]
PHASE0 = ROOT / "docs" / "phase0"
SOURCES = ROOT / "docs" / "sources"
RESULTS = PHASE0 / "dossier-rapports.json"

# Empreintes relevées au dépôt, le 2026-11-30, commit
# 18162e3e891fc005e5e44523e392e73a1a202da8 d'anthropics/financial-services.
DEPOSITED = {
    "anthropics-fs-morning-note-SKILL.md": "38f0b36cd414bb0b702bdef0f7f3d53480f8338f8495286d7ebb012f0a92774c",
    "anthropics-fs-LICENSE.txt": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def client_recompute(mcp_text: str) -> str | None:
    """Ce que le rédacteur peut calculer depuis le texte reçu, sans base.

    Relit l'enveloppe, prend `body`, la réécrit comme Starlette. `None` si
    l'enveloppe n'est pas un succès (il n'y a alors pas de corps servi).
    """
    envelope = json.loads(mcp_text)
    if not isinstance(envelope, dict) or envelope.get("http_status") != 200 or "body" not in envelope:
        return None
    rewritten = json.dumps(
        envelope["body"], ensure_ascii=False, allow_nan=False, indent=None, separators=(",", ":")
    ).encode("utf-8")
    return _sha(rewritten)


def _has_nan(value: Any) -> bool:
    if isinstance(value, float):
        return math.isnan(value) or math.isinf(value)
    if isinstance(value, dict):
        return any(_has_nan(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_nan(v) for v in value)
    return False


async def _measure_one(name: str, body: Any) -> dict[str, Any]:
    from mcp.server.fastmcp.utilities.func_metadata import _convert_to_content

    from app.mcp_server import PAYLOAD_LIMIT_BYTES, relay_get

    # D311-2 : la classe de réponse de `app/main.py`, déclarée comme elle ;
    # (les routes de ce banc sont typées `-> Any`)
    # laissée par défaut, FastAPI >= 0.130 écrirait par Pydantic (`1e-7`).
    app = FastAPI(default_response_class=JSONResponse)

    @app.get("/gel")
    async def _gel() -> Any:  # noqa: ANN401 - le corps figé, rendu tel quel
        return body

    row: dict[str, Any] = {"file": name}
    if _has_nan(body):
        row.update(status="excluded", reason="nan_refused_by_starlette")
        return row

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        served = await client.get("/gel")
    row["bytes"] = len(served.content)
    if len(served.content) > PAYLOAD_LIMIT_BYTES:
        row.update(status="excluded", reason="above_payload_limit")
        return row

    journal_sha = _sha(served.content)
    result = await relay_get("/gel", app=app)
    row["envelope_keys"] = sorted(result)
    text = _convert_to_content(result)[0].text
    recomputed = client_recompute(text)
    row["journal_sha256_visible"] = journal_sha in text
    row["status"] = "match" if recomputed == journal_sha else "mismatch"
    # Témoin : une réécriture « presque » juste (séparateurs par défaut de
    # `json.dumps`) doit échouer, sinon C1 ne prouverait rien.
    witness = json.dumps(json.loads(text)["body"], ensure_ascii=False).encode("utf-8")
    row["witness_differs"] = _sha(witness) != journal_sha
    row["has_non_ascii"] = any(b > 127 for b in served.content)
    return row


def measure_panel() -> list[dict[str, Any]]:
    rows = []
    for path in sorted(PHASE0.glob("*.json")):
        if path.name == RESULTS.name:
            continue
        body = json.loads(path.read_text(encoding="utf-8"))
        rows.append(asyncio.run(_measure_one(path.name, body)))
    return rows


def check_sources() -> list[str]:
    # Fichiers texte : un clone Windows (`core.autocrlf`) les rend en CRLF, et
    # l'empreinte relevée au dépôt est celle des octets LF servis par GitHub.
    return [
        name
        for name, sha in DEPOSITED.items()
        if _sha((SOURCES / name).read_bytes().replace(b"\r\n", b"\n")) != sha
    ]


def main() -> int:
    altered = check_sources()
    if altered:
        sys.stdout.write("Source deposee alteree : " + ", ".join(altered) + "\n")
        return 2

    rows = measure_panel()
    measured = [r for r in rows if r["status"] in ("match", "mismatch")]
    matches = [r for r in measured if r["status"] == "match"]
    excluded = [r for r in rows if r["status"] == "excluded"]
    envelopes = sorted({tuple(r["envelope_keys"]) for r in measured})
    result = {
        "panel_rule": "chaque docs/phase0/*.json sauf ce fichier",
        "panel_size": len(rows),
        "measured": len(measured),
        "match": len(matches),
        "mismatch": [r["file"] for r in measured if r["status"] == "mismatch"],
        "excluded": [{"file": r["file"], "reason": r["reason"]} for r in excluded],
        "envelope_keys_seen": [list(e) for e in envelopes],
        "journal_sha256_visible_in_client_text": sum(r["journal_sha256_visible"] for r in measured),
        "served_bytes_max_measured": max(r["bytes"] for r in measured),
        "witness_default_separators_differs": sum(r["witness_differs"] for r in measured),
        "bodies_with_non_ascii": sum(r["has_non_ascii"] for r in measured),
        "C1_all_recomputed": len(measured) > 0 and len(matches) == len(measured),
        "sources_sha256": DEPOSITED,
    }
    RESULTS.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(
        f"panel {len(rows)} ; mesures {len(measured)} ; egaux {len(matches)} ; "
        f"exclus {len(excluded)} ; C1 {result['C1_all_recomputed']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
