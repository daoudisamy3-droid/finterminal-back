"""Lot 24-3 — la sortie d'un rapport : le tampon posé, le fichier, Telegram.

Dernier maillon de la chaîne du pilote (`docs/rapports/sortie.md`) : le
rédacteur (`claude -p` sur un gabarit de 24-2) a écrit un rapport, l'assembleur
(24-1) en a figé le dossier ; ici le contrôleur du lot 25
(`scripts.verify_report_figures.verify`) le relit, et SA ligne remplace la
ligne « Statut : » du rédacteur. Règle du lot 25 : « un rapport non vérifié
part marqué « non vérifié » » — un écart, un dossier absent ou illisible ne
retiennent donc pas le rapport, ils le marquent et le disent.

Rien n'est envoyé d'ici : le jeton Telegram appartient au pilote, et à lui
seul (aucun jeton dans Railway ni dans ce dépôt). Ce script écrit, sur le
poste et hors commit (le rapport porte le portefeuille) :

- `<rapport>.envoi.md`      le rapport final, statut et tampon compris ;
- `<rapport>.tampon.json`   le détail du contrôle, quand il a pu se faire ;
- `<rapport>.telegram.json` la liste des messages, chacun sous le plafond
                            de `sendMessage`, à envoyer dans l'ordre.

Usage :

    python -m scripts.report_output <rapport.md> [--dossier <dossier.json>]
        [--calculs <calculs.json>] [--out mesures/rapports]

Codes de sortie : 0 vérifié, sans écart ; 1 écrit, marqué non vérifié (au
moins un écart) ; 2 rapport illisible (rien d'écrit) ; 3 écrit, marqué non
vérifié (contrôle impossible : dossier ou calculs absents ou illisibles).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from scripts.verify_report_figures import verify

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "mesures" / "rapports"
# Plafond d'un `sendMessage` (core.telegram.org/bots/api#sendmessage :
# « 1-4096 characters after entities parsing »), compté en unités UTF-16 comme
# le fait Telegram : un emoji en vaut deux.
TELEGRAM_LIMIT = 4096
_STATUS = re.compile(r"[ \t]*Statut[ \t]*:")


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'s' if count > 1 else ''}"


def status_line(result: dict[str, Any] | None, impossible: str | None) -> str:
    if impossible is not None:
        return f"Statut : non vérifié — contrôle impossible : {impossible}"
    c = result["counts"]
    if c["ecarts"]:
        return (f"Statut : non vérifié — {_plural(c['ecarts'], 'écart')} sur {_plural(c['chiffres'], 'chiffre')} "
                "(liste en fin de rapport)")
    return (f"Statut : vérifié par le contrôleur — {_plural(c['chiffres'], 'chiffre')}, "
            f"{_plural(c['rappeles'], 'rappelé')}, dont {c['sans_preuve']} sans preuve, 0 écart "
            "(tampon en fin de rapport)")


def apply_status(text: str, line: str) -> str:
    """La ligne du contrôleur à la place de toute ligne « Statut : » du rédacteur.

    Sans ligne de statut, elle s'insère sous le titre (première ligne non vide).
    """
    lines = text.split("\n")
    found = [i for i, value in enumerate(lines) if _STATUS.match(value)]
    if found:
        # Une seule ligne de statut dans le rapport final : la première
        # devient celle du contrôleur, les autres partent.
        lines[found[0]] = line
        return "\n".join(value for i, value in enumerate(lines) if i not in found[1:])
    title = next((i for i, value in enumerate(lines) if value.strip()), 0)
    lines.insert(title + 1, line)
    return "\n".join(lines)


def _units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _cut(text: str, budget: int) -> int:
    """Longueur du plus long préfixe sous `budget`, coupé après un paragraphe,
    sinon après une ligne, sinon au caractère."""
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if _units(text[:mid]) <= budget:
            low = mid
        else:
            high = mid - 1
    if low == len(text):
        return low
    for sep in ("\n\n", "\n"):
        at = text.rfind(sep, 0, low)
        if at > 0:
            return at + len(sep)
    return max(low, 1)


def split_telegram(text: str, limit: int = TELEGRAM_LIMIT) -> list[str]:
    """Le rapport en messages, dans l'ordre, sans rien perdre ni ajouter
    d'autre que le numéro « (i/n) » quand il en faut plusieurs."""
    if _units(text) <= limit:
        return [text]
    # Réserve du préfixe « (i/n)\n » : douze unités couvrent 999 parties.
    budget = limit - 12
    bodies = []
    rest = text
    while rest:
        n = _cut(rest, budget)
        bodies.append(rest[:n])
        rest = rest[n:]
    return [f"({i}/{len(bodies)})\n{body}" for i, body in enumerate(bodies, 1)]


def _load_json(path: str | None) -> tuple[Any, str | None]:
    if path is None:
        return None, None
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")), None
    except (OSError, ValueError):
        return None, "illisible"


def control(text: str, dossier_path: str | None, calculs_path: str | None) -> tuple[dict[str, Any] | None, str | None]:
    """Le résultat du contrôleur, ou la raison pour laquelle il n'a pas pu passer."""
    if dossier_path is None:
        return None, "aucun dossier fourni"
    dossier, error = _load_json(dossier_path)
    if error or not isinstance(dossier, dict) or not isinstance(dossier.get("calls"), list):
        return None, "dossier illisible"
    if not any(isinstance(c, dict) and c.get("received") is not None for c in dossier["calls"]):
        return None, "aucune réponse lisible au dossier"
    calculations, error = _load_json(calculs_path)
    if calculs_path is not None and (
            error or not isinstance(calculations, list) or not all(isinstance(c, dict) for c in calculations)):
        return None, "fichier de calculs illisible"
    return verify(text, dossier, calculations or []), None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("report")
    parser.add_argument("--dossier")
    parser.add_argument("--calculs")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    report = Path(args.report)
    try:
        text = report.read_text(encoding="utf-8")
    except (OSError, ValueError):
        sys.stdout.write("rapport illisible : rien d'ecrit\n")
        return 2

    # Le contrôle lit le rapport déjà à sa forme finale (une ligne de statut,
    # sans chiffre) : les lignes nommées par le tampon sont celles envoyées.
    text = apply_status(text, "Statut : non vérifié")
    result, impossible = control(text, args.dossier, args.calculs)
    final = apply_status(text, status_line(result, impossible))
    if result is not None:
        final = final.rstrip("\n") + "\n\n" + result["stamp"]

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{report.stem}.envoi.md").write_text(final, encoding="utf-8")
    if result is not None:
        (out / f"{report.stem}.tampon.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    messages = split_telegram(final)
    (out / f"{report.stem}.telegram.json").write_text(
        json.dumps(messages, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    if impossible is not None:
        sys.stdout.write(f"non verifie, controle impossible ; {len(messages)} message(s)\n")
        return 3
    ecarts = result["counts"]["ecarts"]
    sys.stdout.write(f"{'non verifie' if ecarts else 'verifie'} ; {ecarts} ecart(s) ; {len(messages)} message(s)\n")
    return 1 if ecarts else 0


if __name__ == "__main__":
    raise SystemExit(main())
