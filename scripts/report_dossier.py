"""Lot 24-1 — l'assembleur du dossier figé d'un rapport.

Lit la transcription d'une session `claude -p` du pilote
(`~/.claude/projects/<projet>/<session>.jsonl`), garde chaque appel d'outil
FinTerminal et sa réponse TELLE QUE REÇUE, et écrit le dossier JSON sur le
poste (hors commit : aucune donnée du portefeuille ne va dans le dépôt).

Forme : `docs/phase0/dossier-rapports.md` §3. Une différence, mesurée en
24-1 (`docs/phase0/dossier-transport.md`) : le connecteur claude.ai réécrit
chaque réponse (`2200.0` servi, `2200` reçu), donc l'empreinte des octets
servis ne se recalcule pas ici — la règle de 24-0 ne la retrouvait que pour
131 corps sur 267. Le dossier porte l'empreinte **canonique** (RFC 8785) du
corps reçu, `body_canonical_sha256`, retrouvée 267 fois sur 267 : un appel cité
se relit au journal par `scripts.find_dossier_calls` (24-1b).

Une réponse au-dessus du plafond du client est sur disque
(`tool-results/…`) : on lit le fichier. Un fichier disparu, une réponse
absente ou un texte qui n'est pas du JSON sont gardés et nommés
(`unavailable_reason`), jamais devinés.

Usage :

    python -m scripts.report_dossier <transcription.jsonl> --type morning
        [--template <gabarit.md>] [--out mesures/dossiers]

Codes de sortie : 0 dossier écrit ; 2 transcription illisible ; 3 aucun appel
FinTerminal dans la transcription (rien d'écrit).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.services.canonical_json import canonical_sha256

ROOT = Path(__file__).resolve().parents[1]

# --- D255 (F27, F124) — LA RACINE SOUS LAQUELLE UN CHEMIN EST RECEVABLE -----
#
# `saved_path` lit un chemin DANS LE TEXTE d'une réponse d'outil, et l'appelant
# l'ouvre. Mesuré le 2026-12-25, avant correctif, sur six chemins fabriqués
# (aucun n'a été ouvert par la sonde) : **les six étaient acceptés**, dont
#
#   \\attaquant.invalid\partage\tool-results\a.json   -> accepté
#   //attaquant.invalid/partage/tool-results/a.json    -> accepté
#   C:/Windows/Temp/tool-results/a.json                -> accepté
#   .../tool-results/../../../../secret.json           -> accepté
#
# Le premier est le plus coûteux : sur Windows, un simple `Path(...).exists()`
# sur un chemin UNC ouvre une session SMB vers l'hôte nommé et lui présente les
# identifiants de l'utilisateur. Il n'y a pas besoin d'ouvrir le fichier pour
# fuiter — `exists()` suffit, et c'est exactement ce que faisait la ligne
# suivante.
#
# La racine est le dossier temporaire de Claude, pas celui d'UNE session : le
# script assemble des transcriptions d'autres sessions (celles du pilote) et ne
# peut pas connaître leur identifiant. Le reste est dit franchement : un chemin
# sous le `tool-results` d'une AUTRE session de la même machine reste
# recevable. Ce qui est fermé, c'est la machine distante et le reste du disque.
RACINE_RESULTATS = Path(tempfile.gettempdir()) / "claude"
DEFAULT_OUT = ROOT / "mesures" / "dossiers"
TOOL_MARK = "FinTerminal__"
REPORT_TYPES = ("morning", "weekly", "monthly")
TRANSPORT = (
    "connecteur claude.ai : texte relu et réécrit avant le client ; empreinte "
    "canonique RFC 8785 du corps reçu (docs/phase0/dossier-transport.md)"
)


def _text_of(content: Any) -> str | None:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
    return None


def _recevable(brut: str, racine: Path) -> str | None:
    """Un chemin de résultat, ou `None` — SANS jamais toucher au disque.

    **D255.** Les deux contrôles sont dans cet ordre pour une raison : le refus
    de l'UNC doit précéder toute opération de chemin, parce que c'est l'accès
    lui-même qui fuite, pas sa réussite.
    """
    # 1. UNC, dans les deux écritures. `saved_path` convertit déjà les
    #    antislashs en barres obliques, mais le contrôle couvre les deux : il
    #    ne doit pas dépendre d'une normalisation faite ailleurs.
    if brut.startswith("//") or brut.startswith("\\\\"):
        return None

    # 2. `normpath` et non `resolve` : `resolve` interroge le système de
    #    fichiers pour suivre les liens, donc il toucherait au disque avant
    #    qu'on ait décidé si le chemin est recevable.
    chemin = Path(os.path.normpath(brut))
    if not chemin.is_absolute():
        return None
    try:
        chemin.relative_to(racine)
    except ValueError:
        return None
    # Barres obliques : c'est la forme que `result_file` porte depuis
    # l'origine dans le dossier, et un correctif de sécurité n'a pas à
    # changer un champ servi.
    return chemin.as_posix()


def saved_path(text: str, racine: Path | None = None) -> str | None:
    """Le client remplace une réponse trop grosse par le chemin du fichier.

    Ce chemin vient du TEXTE d'une réponse d'outil : il n'est pas de confiance.
    Voir `RACINE_RESULTATS` pour ce qui est refusé et pourquoi.
    """
    if "tool-results" not in text or len(text) > 4000:
        return None
    racine = RACINE_RESULTATS if racine is None else racine
    for tok in text.replace("\\", "/").replace('"', " ").replace("'", " ").split():
        if "tool-results" in tok and tok.rstrip(".,)").endswith((".txt", ".json")):
            recevable = _recevable(tok.rstrip(".,)"), racine)
            if recevable is not None:
                return recevable
    return None


def _envelope_fields(received: Any) -> dict[str, Any]:
    """Statut et empreinte d'une enveloppe `relay_get`, ou d'un `tickers_batch`."""
    if not isinstance(received, dict):
        return {"http_status": None, "body_canonical_sha256": None}
    if isinstance(received.get("results"), list) and "http_statuses" in received:
        # `tickers_batch` : une enveloppe INCHANGÉE par symbole, donc une ligne
        # de journal par symbole (23-1) et une empreinte par élément.
        items = []
        for item in received["results"]:
            response = item.get("response") if isinstance(item, dict) else None
            response = response if isinstance(response, dict) else {}
            items.append({
                "symbol": item.get("symbol") if isinstance(item, dict) else None,
                "http_status": response.get("http_status"),
                "body_canonical_sha256": canonical_sha256(response["body"]) if "body" in response else None,
            })
        return {"http_status": None, "body_canonical_sha256": None, "items": items}
    return {
        "http_status": received.get("http_status"),
        # Une réponse en erreur n'a pas de `body` : rien à hacher (24-0 §2).
        "body_canonical_sha256": canonical_sha256(received["body"]) if "body" in received else None,
    }


def _call_entry(use: dict[str, Any], called_at: str | None, result: tuple[str | None, str] | None) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "tool": use["name"].split(TOOL_MARK, 1)[1],
        "arguments": use.get("input") or {},
        "called_at": called_at,
        "received_at": None,
        "http_status": None,
        "body_canonical_sha256": None,
        "received": None,
        "unavailable_reason": None,
    }
    if result is None:
        entry["unavailable_reason"] = "no_result"
        return entry
    entry["received_at"], text = result
    saved = saved_path(text)
    if saved is not None:
        if not Path(saved).exists():
            entry["unavailable_reason"] = "result_file_missing"
            entry["result_file"] = saved
            return entry
        text = Path(saved).read_text(encoding="utf-8")
        entry["result_file"] = saved
    try:
        received = json.loads(text)
    except ValueError:
        # Un refus du client ou du connecteur, pas une réponse de l'API.
        entry["unavailable_reason"] = "not_json"
        entry["text"] = text
        return entry
    entry.update(_envelope_fields(received))
    entry["received"] = received
    return entry


def read_transcript(path: Path) -> dict[str, Any]:
    """Le prompt, le modèle et les appels FinTerminal d'une transcription."""
    prompt: str | None = None
    model: str | None = None
    uses: list[tuple[dict[str, Any], str | None]] = []
    results: dict[str, tuple[str | None, str]] = {}
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            message = ev.get("message") or {}
            content = message.get("content")
            if ev.get("type") == "user" and prompt is None and not ev.get("isMeta"):
                text = _text_of(content)
                if text and not (isinstance(content, list) and any(
                    isinstance(c, dict) and c.get("type") == "tool_result" for c in content
                )):
                    prompt = text
            if ev.get("type") == "assistant" and model is None and message.get("model"):
                model = message["model"]
            if not isinstance(content, list):
                continue
            for c in content:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "tool_use" and TOOL_MARK in c.get("name", ""):
                    uses.append((c, ev.get("timestamp")))
                elif c.get("type") == "tool_result":
                    text = _text_of(c.get("content"))
                    if text is not None:
                        results.setdefault(c.get("tool_use_id"), (ev.get("timestamp"), text))
    calls = [_call_entry(use, ts, results.get(use.get("id"))) for use, ts in uses]
    return {"prompt": prompt, "model": model, "calls": calls}


def assemble(transcript: Path, report_type: str, template: Path | None, now: datetime) -> dict[str, Any]:
    read = read_transcript(transcript)
    template_version = None
    if template is not None:
        # Octets LF : un clone Windows (`core.autocrlf`) rend le gabarit en CRLF.
        template_version = hashlib.sha256(template.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    prompt = read["prompt"]
    return {
        "dossier_id": str(uuid.uuid4()),
        "report_type": report_type,
        "template_version": template_version,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest() if prompt is not None else None,
        "model": read["model"],
        "assembled_at": now.isoformat(timespec="seconds"),
        "transcript": transcript.name,
        "transport": TRANSPORT,
        "calls": read["calls"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("transcript")
    parser.add_argument("--type", required=True, choices=REPORT_TYPES)
    parser.add_argument("--template")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    transcript = Path(args.transcript)
    if not transcript.is_file():
        sys.stdout.write("transcription introuvable\n")
        return 2
    dossier = assemble(transcript, args.type, Path(args.template) if args.template else None, datetime.now(UTC))
    if not dossier["calls"]:
        sys.stdout.write("aucun appel FinTerminal : dossier non ecrit\n")
        return 3
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{dossier['dossier_id']}.json"
    target.write_text(json.dumps(dossier, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    missing = sum(1 for c in dossier["calls"] if c["unavailable_reason"])
    sys.stdout.write(f"dossier {target.name} : {len(dossier['calls'])} appels, {missing} sans reponse lisible\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
