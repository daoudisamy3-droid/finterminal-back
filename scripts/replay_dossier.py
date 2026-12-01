"""Lot 25-2 — le rappel : les données d'un dossier ont-elles bougé depuis ?

Chaque (outil, paramètres) du dossier de 24-1 est relancé par `claude -p` (le
seul chemin du poste vers le MCP), la session est relue par le même lecteur que
le dossier, et les corps sont comparés : empreinte canonique d'abord, champ par
champ ensuite. Un écart dit qu'une donnée a bougé, PAS que le rapport était
faux — c'est le tampon de 25-1 qui juge le rapport, contre le corps figé.

Idée de la comparaison (réponses normalisées, champs volatils masqués, nature de
chaque écart) : shriramkv/mcp-replay, MIT, commit `db75b44`. Aucun code repris.

Les champs masqués (`VOLATILE_KEYS`) sont ceux que la mesure a relevés
(`docs/phase0/rappel-volatils.md`) ; leurs différences sont comptées, jamais
tues. Une liste dont la longueur change est UNE différence, sans descente.

Usage :

    python -m scripts.replay_dossier <dossier.json> [--claude claude]
    python -m scripts.replay_dossier <dossier.json> --transcript <relecture.jsonl>

Écrit `<dossier>.rappel.json` et `.rappel.md` à côté du dossier.

Codes de sortie : 0 rien n'a bougé hors champs volatils ; 1 au moins un appel a
bougé ou a changé de statut ; 2 dossier ou transcription illisible ; 3 aucune
relecture obtenue (rien d'écrit) ; 4 relecture incomplète sans mouvement.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.services.canonical_json import canonical, canonical_sha256
from scripts.report_dossier import read_transcript

MCP_PREFIX = "mcp__claude_ai_FinTerminal__"
PROJECTS = Path.home() / ".claude" / "projects"
TIMEOUT_S = 900
SHOWN = 20  # différences listées par appel dans le texte ; le JSON les porte toutes

# Masqués par NOM de clé, à toute profondeur : les trois que le lot nomme
# (cours, `as_of`, `fetched_at`) et ce que la mesure y a ajouté.
VOLATILE_KEYS = frozenset({
    "as_of", "fetched_at", "price",  # le texte du lot
    "timestamp", "cached", "computed_at", "age_days", "price_time",  # heure et état de la lecture
})


def differences(before: Any, after: Any, mask: Iterable[str] = VOLATILE_KEYS) -> tuple[list[dict[str, Any]], int]:
    """Les écarts hors masque, et le nombre d'écarts sous une clé masquée."""
    moved: list[dict[str, Any]] = []
    masked = 0
    mask = frozenset(mask)

    def note(path: str, kind: str, old: Any, new: Any, hidden: bool) -> None:
        nonlocal masked
        if hidden:
            masked += 1
        else:
            moved.append({"path": path, "kind": kind, "before": old, "after": new})

    def walk(a: Any, b: Any, path: str, hidden: bool) -> None:
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(a.keys() | b.keys()):
                child = f"{path}.{key}" if path else key
                under = hidden or key in mask
                if key not in b:
                    note(child, "cle_retiree", a[key], None, under)
                elif key not in a:
                    note(child, "cle_ajoutee", None, b[key], under)
                else:
                    walk(a[key], b[key], child, under)
        elif isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                note(path, "longueur", len(a), len(b), hidden)
            elif canonical(a) != canonical(b):
                if sorted(map(canonical, a)) == sorted(map(canonical, b)):
                    note(path, "ordre", None, None, hidden)
                else:
                    for i, (x, y) in enumerate(zip(a, b)):
                        walk(x, y, f"{path}.{i}", hidden)
        # Forme canonique : `2200` et `2200.0` sont le même nombre, `null` et `0` non.
        elif canonical(a) != canonical(b):
            note(path, "valeur", a, b, hidden)

    walk(before, after, "", False)
    return moved, masked


def _key(call: dict[str, Any]) -> tuple[str, str]:
    return call["tool"], canonical(call.get("arguments") or {})


def _compare_call(call: dict[str, Any], again: dict[str, Any] | None) -> dict[str, Any]:
    row = {"tool": call["tool"], "arguments": call.get("arguments") or {}, "status": None,
           "moved": [], "masked": 0, "http_before": call.get("http_status"), "http_after": None}
    if call.get("received") is None:
        row["status"] = "sans_reponse"
    elif again is None:
        row["status"] = "non_relance"
    elif again.get("received") is None:
        row["status"] = "sans_reponse"
    else:
        row["http_after"] = again.get("http_status")
        if row["http_before"] != row["http_after"]:
            row["status"] = "statut_different"
        elif canonical_sha256(call["received"]) == canonical_sha256(again["received"]):
            row["status"] = "identique"
        else:
            row["moved"], row["masked"] = differences(call["received"], again["received"])
            row["status"] = "a_bouge" if row["moved"] else "volatil_seul"
    return row


def compare(dossier: dict[str, Any], replayed: list[dict[str, Any]]) -> dict[str, Any]:
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for call in replayed:
        # La dernière réponse lisible d'un même appel : un nouvel essai gagne.
        if call.get("received") is not None or _key(call) not in latest:
            latest[_key(call)] = call
    rows = [_compare_call(call, latest.get(_key(call))) for call in dossier["calls"]]
    statuses = ("identique", "volatil_seul", "a_bouge", "statut_different", "non_relance", "sans_reponse")
    return {
        "dossier_id": dossier.get("dossier_id"),
        "assembled_at": dossier.get("assembled_at"),
        "replayed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "masked_keys": sorted(VOLATILE_KEYS),
        "counts": {"appels": len(rows), **{s: sum(r["status"] == s for r in rows) for s in statuses}},
        "calls": rows,
    }


def _short(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 60 else text[:57] + "..."


def _line(diff: dict[str, Any]) -> str:
    if diff["kind"] == "ordre":
        return f"  - {diff['path']} : même contenu, autre ordre"
    if diff["kind"] == "longueur":
        return f"  - {diff['path']} : {diff['before']} → {diff['after']} éléments"
    if diff["kind"] == "cle_ajoutee":
        return f"  - {diff['path']} : apparu ({_short(diff['after'])})"
    if diff["kind"] == "cle_retiree":
        return f"  - {diff['path']} : disparu (valait {_short(diff['before'])})"
    return f"  - {diff['path']} : {_short(diff['before'])} → {_short(diff['after'])}"


def render(result: dict[str, Any]) -> str:
    c = result["counts"]
    lines = [
        "## Rappel des données",
        "",
        f"Dossier du {result['assembled_at']}, relu le {result['replayed_at']}. "
        f"{c['appels']} appel(s) : {c['identique']} identique(s), {c['volatil_seul']} avec seuls des champs "
        f"volatils changés, {c['a_bouge']} a bougé, {c['statut_different']} de statut différent, "
        f"{c['non_relance']} non relancé(s), {c['sans_reponse']} sans réponse lisible.",
        f"Champs masqués : {', '.join(result['masked_keys'])}.",
        "",
        "Un écart dit qu'une donnée a bougé depuis le rapport, pas que le rapport était faux.",
    ]
    for row in result["calls"]:
        if row["status"] in ("identique", "volatil_seul"):
            continue
        args = json.dumps(row["arguments"], ensure_ascii=False)
        lines += ["", f"- **{row['tool']}** {args} : {row['status']}"]
        if row["status"] == "statut_different":
            lines.append(f"  - statut HTTP {row['http_before']} → {row['http_after']}")
        lines += [_line(d) for d in row["moved"][:SHOWN]]
        if len(row["moved"]) > SHOWN:
            lines.append(f"  - et {len(row['moved']) - SHOWN} autres (voir le fichier .json)")
    return "\n".join(lines) + "\n"


def replay_command(dossier: dict[str, Any], claude: str, session_id: str) -> tuple[list[str], str]:
    """La commande `claude -p` et son texte : les seuls outils du dossier, rien d'autre."""
    unique = list(dict.fromkeys(_key(call) for call in dossier["calls"]))
    arguments = {_key(c): c.get("arguments") or {} for c in dossier["calls"]}
    listed = "\n".join(
        f"{i}. {tool} {json.dumps(arguments[(tool, args)], ensure_ascii=False)}"
        for i, (tool, args) in enumerate(unique, 1)
    )
    prompt = (
        "Relecture de données. Appelle chacun des outils FinTerminal ci-dessous une fois, avec "
        "exactement ces paramètres, dans l'ordre. Ne commente rien, n'appelle rien d'autre ; "
        "réponds seulement « fait » à la fin.\n\n" + listed + "\n"
    )
    allowed = ",".join(sorted({MCP_PREFIX + tool for tool, _ in unique}))
    return [claude, "-p", "--session-id", session_id, "--allowedTools", allowed], prompt


def _run_claude(dossier: dict[str, Any], claude: str) -> Path | None:
    session_id = str(uuid.uuid4())
    command, prompt = replay_command(dossier, claude, session_id)
    try:
        # Le texte passe par l'entrée standard : `--allowedTools` avale les
        # arguments qui le suivent, et Windows borne la ligne de commande.
        done = subprocess.run(command, input=prompt, text=True, encoding="utf-8",
                              capture_output=True, timeout=TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        sys.stdout.write(f"claude non lance : {type(exc).__name__}\n")
        return None
    if done.returncode != 0:
        sys.stdout.write(f"claude a rendu le code {done.returncode}\n")
    found = next(iter(PROJECTS.glob(f"*/{session_id}.jsonl")), None)
    if found is None:
        sys.stdout.write("transcription de la relecture introuvable\n")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("dossier")
    parser.add_argument("--transcript")
    parser.add_argument("--claude", default="claude")
    args = parser.parse_args(argv)
    path = Path(args.dossier)
    try:
        dossier = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(dossier.get("calls"), list) or not dossier["calls"]:
            raise ValueError("forme")
        transcript = Path(args.transcript) if args.transcript else None
        if transcript is not None and not transcript.is_file():
            raise ValueError("transcription")
    except (OSError, ValueError, AttributeError):
        sys.stdout.write("dossier ou transcription illisible : rien d'ecrit\n")
        return 2
    transcript = transcript or _run_claude(dossier, args.claude)
    replayed = read_transcript(transcript)["calls"] if transcript else []
    result = compare(dossier, replayed)
    c = result["counts"]
    if not (c["identique"] + c["volatil_seul"] + c["a_bouge"] + c["statut_different"]):
        sys.stdout.write("aucun appel relu : rien d'ecrit\n")
        return 3
    path.with_name(f"{path.stem}.rappel.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    path.with_name(f"{path.stem}.rappel.md").write_text(render(result), encoding="utf-8")
    sys.stdout.write(
        f"{c['appels']} appels : {c['identique']} identiques, {c['volatil_seul']} volatils seuls, "
        f"{c['a_bouge']} ont bouge, {c['statut_different']} statuts differents, "
        f"{c['non_relance']} non relances, {c['sans_reponse']} sans reponse\n")
    if c["a_bouge"] or c["statut_different"]:
        return 1
    return 4 if c["non_relance"] or c["sans_reponse"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
