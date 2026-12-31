"""Lot 24-1 — le texte que le pilote reçoit n'est pas celui que le SDK écrit.

24-0 a mesuré que l'empreinte du journal (`mcp_call_log.sha256`, octets servis
par l'API) se recalcule depuis le texte que **le SDK MCP** produit (267 sur
267). 24-1 devait d'abord vérifier, sur une vraie transcription `claude -p`,
que ce texte arrive à l'identique. Il n'arrive pas : le connecteur claude.ai
le relit et le réécrit (compact, nombres à la manière d'ECMAScript). Cette
sonde le mesure en trois parties :

A. **Le relevé du poste** (`--freeze`) : chaque réponse d'outil FinTerminal
   des transcriptions (`~/.claude/projects/*/*.jsonl`, et le fichier
   `tool-results/…` au-dessus du plafond du client), relue littéralement :
   nombres décimaux, ceux écrits `N.0` (Python en écrit toujours), entiers
   au-delà de 2**53, objets à clés entières. **Aucun corps recopié** : des
   comptes seulement, dans `dossier-transport-gel.json`.

B. **Le témoin réel** : un appel `goal_simulator` reçu par le connecteur
   (`dossier-transport-temoin.json`, calcul pur, aucune donnée du
   portefeuille), rejoué par la vraie route du dépôt : mêmes valeurs ? même
   empreinte par la règle de 24-0 ? même empreinte canonique (RFC 8785) ?
   Et la simulation du connecteur (`JSON.parse` puis `JSON.stringify` de
   Node sur le texte du SDK) rend-elle le texte reçu à l'octet près ?

C. **Le panel de 24-0** (chaque `docs/phase0/*.json`, mêmes exclusions),
   passé par `relay_get`, le SDK, puis le connecteur simulé : combien
   d'empreintes la règle de 24-0 retrouve, combien la forme canonique.

Critères — écrits APRÈS avoir vu le témoin de B (dit tel quel), AVANT C :
- C3 : sur le panel, l'empreinte canonique du corps reçu égale celle du corps
  servi pour 100 % des corps transportés. Un écart → la forme canonique ne
  suffit pas, et le dossier ne peut citer le journal que par (outil,
  paramètres, heure).
- C4 : la simulation du connecteur redonne le texte réel du témoin à l'octet
  près ; sinon C3 ne prouve rien sur le vrai transport.

Usage :

    python -m scripts.measure_dossier_transport            # relit le gel
    python -m scripts.measure_dossier_transport --freeze   # refait le gel (poste)

Codes de sortie : 0 mesuré ; 3 gel absent, ou Node absent (rien d'écrit).
"""

from __future__ import annotations

import argparse
import asyncio
import glob
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.services.canonical_json import canonical_sha256
from scripts.measure_dossier_rapports import _has_nan, client_recompute

ROOT = Path(__file__).resolve().parents[1]
PHASE0 = ROOT / "docs" / "phase0"
FROZEN = PHASE0 / "dossier-transport-gel.json"
WITNESS = PHASE0 / "dossier-transport-temoin.json"
RESULTS = PHASE0 / "dossier-transport.json"
# Le panel de 24-0, sans les sorties des deux sondes du lot 24.
NOT_PANEL = {"dossier-rapports.json", FROZEN.name, WITNESS.name, RESULTS.name}
TOOL_MARK = "FinTerminal__"
INTLIKE = re.compile(r"^(0|[1-9][0-9]*)$")
DOT0 = re.compile(r"^-?[0-9]+\.0$")

# `JSON.parse` puis `JSON.stringify`, sur un tableau de textes lu sur l'entrée.
NODE_ROUNDTRIP = (
    "let s='';process.stdin.setEncoding('utf8');process.stdin.on('data',d=>s+=d);"
    "process.stdin.on('end',()=>{process.stdout.write("
    "JSON.stringify(JSON.parse(s).map(t=>JSON.stringify(JSON.parse(t)))))});"
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- A. le relevé du poste ---------------------------------------------------


def _text_of(content: Any) -> str | None:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
    return None


def saved_path(text: str) -> str | None:
    """Le client remplace une réponse trop grosse par le chemin du fichier."""
    if "tool-results" not in text or len(text) > 4000:
        return None
    for tok in text.replace("\\", "/").replace('"', " ").replace("'", " ").split():
        if "tool-results" in tok and tok.rstrip(".,)").endswith((".txt", ".json")):
            return tok.rstrip(".,)")
    return None


def literal_counts(text: str) -> dict[str, int] | None:
    """Les nombres et les clés entières du texte, relus littéralement."""
    counts = {"decimals": 0, "decimals_dot0": 0, "ints": 0, "ints_over_2_53": 0,
              "intkey_objects": 0, "intkey_objects_ascending_first": 0}

    def pf(s: str) -> float:
        counts["decimals"] += 1
        counts["decimals_dot0"] += bool(DOT0.match(s))
        return float(s)

    def pi(s: str) -> int:
        counts["ints"] += 1
        counts["ints_over_2_53"] += abs(int(s)) > 2**53
        return int(s)

    def hook(pairs: list) -> dict:
        keys = [k for k, _ in pairs]
        intkeys = [k for k in keys if INTLIKE.match(k)]
        if intkeys and len(keys) > 1:
            counts["intkey_objects"] += 1
            counts["intkey_objects_ascending_first"] += keys[: len(intkeys)] == sorted(intkeys, key=int)
        return dict(pairs)

    try:
        json.loads(text, parse_float=pf, parse_int=pi, object_pairs_hook=hook)
    except ValueError:
        return None
    return counts


def freeze(base: Path) -> int:
    files = sorted(glob.glob(str(base / "*" / "*.jsonl")))
    if not files:
        sys.stdout.write("aucune transcription : gel non refait\n")
        return 3
    total: dict[str, int] = {}
    responses = {"inline": 0, "file": 0, "file_missing": 0, "non_json": 0}
    shapes = {"compact": 0, "indented": 0}
    connectors: dict[str, int] = {}
    for path in files:
        calls: dict[str, str] = {}
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if TOOL_MARK not in line and "tool_result" not in line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                content = (ev.get("message") or {}).get("content")
                if not isinstance(content, list):
                    continue
                for c in content:
                    if not isinstance(c, dict):
                        continue
                    if c.get("type") == "tool_use" and TOOL_MARK in c.get("name", ""):
                        calls[c["id"]] = c["name"].split(TOOL_MARK)[0]
                    elif c.get("type") == "tool_result" and c.get("tool_use_id") in calls:
                        text = _text_of(c.get("content"))
                        if text is None:
                            continue
                        kind = "inline"
                        saved = saved_path(text)
                        if saved is not None:
                            if not Path(saved).exists():
                                responses["file_missing"] += 1
                                continue
                            text = Path(saved).read_text(encoding="utf-8")
                            kind = "file"
                        counts = literal_counts(text)
                        if counts is None:
                            responses["non_json"] += 1
                            continue
                        responses[kind] += 1
                        shapes["indented" if "\n  " in text else "compact"] += 1
                        prefix = calls[c["tool_use_id"]]
                        connectors[prefix] = connectors.get(prefix, 0) + 1
                        for k, v in counts.items():
                            total[k] = total.get(k, 0) + v
    frozen = {"transcripts": len(files), "responses": responses, "shapes": shapes,
              "tool_prefixes": connectors, "literals": total}
    FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"gel : {sum(responses.values())} reponses, {len(files)} transcriptions\n")
    return 0


# --- B et C. le connecteur simulé -------------------------------------------


def node_roundtrip(texts: list[str]) -> list[str] | None:
    node = shutil.which("node")
    if node is None:
        return None
    out = subprocess.run(
        [node, "-e", NODE_ROUNDTRIP], input=json.dumps(texts), capture_output=True,
        text=True, encoding="utf-8", check=True,
    )
    return json.loads(out.stdout)


async def _served_and_sdk_text(app: FastAPI, path: str, params: dict | None) -> tuple[bytes, str]:
    from mcp.server.fastmcp.utilities.func_metadata import _convert_to_content

    from app.mcp_server import relay_get

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        served = (await client.get(path, params=params)).content
    result = await relay_get(path, params, app=app)
    return served, _convert_to_content(result)[0].text


def measure_witness() -> dict[str, Any] | None:
    from app.main import app

    witness = json.loads(WITNESS.read_text(encoding="utf-8"))
    served, sdk_text = asyncio.run(
        _served_and_sdk_text(app, "/api/v1/goal/simulate", witness["route_params"])
    )
    simulated = node_roundtrip([sdk_text])
    if simulated is None:
        return None
    received = json.loads(witness["text"])
    return {
        "tool": witness["tool"],
        "served_bytes": len(served),
        "received_bytes": len(witness["text"].encode("utf-8")),
        "same_values": json.loads(served) == received["body"],
        "rule_24_0_matches_journal": client_recompute(witness["text"]) == _sha(served),
        "canonical_matches": canonical_sha256(received["body"]) == canonical_sha256(json.loads(served)),
        "C4_simulation_equals_received_text": simulated[0] == witness["text"],
    }


async def _panel_rows() -> list[dict[str, Any]]:
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    rows = []
    for path in sorted(PHASE0.glob("*.json")):
        if path.name in NOT_PANEL:
            continue
        body = json.loads(path.read_text(encoding="utf-8"))
        row: dict[str, Any] = {"file": path.name}
        if _has_nan(body):
            row["excluded"] = "nan_refused_by_starlette"
            rows.append(row)
            continue
        # D311-2 : la classe de réponse de `app/main.py` (FastAPI >= 0.130
        # écrirait sinon par Pydantic, `1e-7` au lieu de `1e-07`).
        app = FastAPI(default_response_class=JSONResponse)

        @app.get("/gel")
        async def _gel(body: Any = body) -> Any:  # noqa: ANN401 - le corps figé, rendu tel quel
            return body

        served, sdk_text = await _served_and_sdk_text(app, "/gel", None)
        if len(served) > PAYLOAD_LIMIT_BYTES:
            row["excluded"] = "above_payload_limit"
        else:
            row.update(served=served, sdk_text=sdk_text)
        rows.append(row)
    return rows


def measure_panel() -> dict[str, Any] | None:
    rows = asyncio.run(_panel_rows())
    kept = [r for r in rows if "excluded" not in r]
    received = node_roundtrip([r["sdk_text"] for r in kept])
    if received is None:
        return None
    rule_ok, canon_ok, canon_miss, rule_miss_files = 0, 0, [], 0
    for row, text in zip(kept, received):
        journal = _sha(row["served"])
        if client_recompute(text) == journal:
            rule_ok += 1
        else:
            rule_miss_files += 1
        if canonical_sha256(json.loads(text)["body"]) == canonical_sha256(json.loads(row["served"])):
            canon_ok += 1
        else:
            canon_miss.append(row["file"])
    return {
        "panel_rule": "chaque docs/phase0/*.json, sauf les sorties des sondes du lot 24",
        "panel_size": len(rows),
        "measured": len(kept),
        "excluded": [{"file": r["file"], "reason": r["excluded"]} for r in rows if "excluded" in r],
        "rule_24_0_matches_journal": rule_ok,
        "rule_24_0_misses": rule_miss_files,
        "canonical_matches": canon_ok,
        "canonical_misses": canon_miss,
        "C3_canonical_all": len(kept) > 0 and canon_ok == len(kept),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--base", default=str(Path.home() / ".claude" / "projects"))
    args = parser.parse_args(argv)
    if args.freeze:
        code = freeze(Path(args.base))
        if code:
            return code
    if not FROZEN.exists():
        sys.stdout.write("gel absent : lancer --freeze sur le poste\n")
        return 3
    witness = measure_witness()
    panel = measure_panel()
    if witness is None or panel is None:
        sys.stdout.write("Node absent : le connecteur ne peut pas etre simule\n")
        return 3
    result = {"station": json.loads(FROZEN.read_text(encoding="utf-8")), "witness": witness, "panel": panel}
    RESULTS.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(
        f"temoin : regle 24-0 {witness['rule_24_0_matches_journal']}, canonique "
        f"{witness['canonical_matches']}, C4 {witness['C4_simulation_equals_received_text']}\n"
        f"panel {panel['measured']} : regle 24-0 {panel['rule_24_0_matches_journal']}, "
        f"canonique {panel['canonical_matches']}, C3 {panel['C3_canonical_all']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
