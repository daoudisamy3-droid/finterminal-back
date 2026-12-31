"""R139 : l'alerte du matin — dire à Daoudi qu'une mise à jour automatique est en panne.

    python -m scripts.alerte_du_matin --health <fichier.json>
    <lecture de /health> | python -m scripts.alerte_du_matin

Décision de Daoudi, ticket `#1543` (« Oui », 2026-12-31) : option 2, le pilote de
son poste lit chaque matin ce que le surveillant dit déjà, et écrit sur Telegram
**uniquement quand il y a une alerte**. Aucun jeton Railway, rien ne part de
Railway.

## Ce que ce script est — et n'est pas

Il ne RECALCULE rien. Le surveillant (`scripts.check_schedules`, 06:00 UTC) juge
déjà chaque jeu ; ce script relit le MÊME bloc `freshness` que sert `/health`
(outil MCP `health`) et lui applique les MÊMES fonctions (`_verdict`,
`watcher_state`, `yahoo_lines_state`). Un second jugement finirait par diverger
du premier sans que rien ne le dise. Il n'envoie rien : le jeton Telegram
appartient au pilote (cf. `scripts/report_output.py`), ce script rend le texte.

## Les trois sorties

- `0` — rien à signaler : **aucune ligne n'est écrite**. Le pilote ne dit rien.
- `1` — au moins une alerte : le message, en clair, sur la sortie standard.
- `3` — `/health` illisible (fichier absent, JSON cassé, bloc `freshness`
  manquant) : un message le dit aussi. Se taire ici serait confondre « tout va
  bien » et « on n'a pas pu regarder », la confusion que le surveillant a payée
  au lot 26-2a.

**L'arriéré amont ne parle pas** : aucun rafraîchissement ne l'éteint, et une
alerte quotidienne qu'on ne peut pas éteindre est celle qu'on apprend à ignorer
(`app/routes/health.py`). Il reste servi par `/health`.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from scripts.check_schedules import _verdict, watcher_state, yahoo_lines_state

EXIT_OK = 0
EXIT_ALERT = 1
EXIT_UNREADABLE = 3

#: Plafond d'un message Telegram (`scripts/report_output.py`, `TELEGRAM_LIMIT`).
#: On reste dessous avec de la marge : au-delà, on compte les alertes restantes.
MAX_CHARS = 3500

#: Le mot du surveillant → ce que ça veut dire pour quelqu'un qui ne lit pas le
#: code. Un motif inconnu reste écrit tel quel : jamais deviné.
_PHRASES = {
    "PASSAGE EN ÉCHEC": "la mise à jour a planté à son dernier passage",
    "PASSAGE MANQUÉ": "la mise à jour n'est pas passée à l'heure prévue",
    "JEU PÉRIMÉ": "les données sont plus vieilles que la limite fixée",
    "JAMAIS LANCÉ": "la mise à jour n'a jamais tourné",
    "JAMAIS ÉCRIT": "la mise à jour a tourné mais n'a rien enregistré",
}


def _en_clair(line: str) -> str:
    """`nom | MOTIF | détail` → `nom : phrase (détail)`, le détail gardé tel quel."""
    parts = [p.strip() for p in line.split("|")]
    if len(parts) >= 2 and parts[1] in _PHRASES:
        detail = " ; ".join(parts[2:])
        return f"{parts[0]} : {_PHRASES[parts[1]]}" + (f" ({detail})" if detail else "")
    return line


def alertes(health: dict[str, Any]) -> list[str]:
    """Les lignes à signaler, dans l'ordre du surveillant. Lève `KeyError` si le
    bloc `freshness` manque : l'appelant le traduit en sortie `3`."""
    alerts, _undecided, _healthy, _arriere = _verdict(health["freshness"])
    # Le surveillant lui-même et son témoin : un surveillant muet n'écrit plus
    # d'alerte, c'est donc ce qu'il faut attraper en premier.
    for nom in ("watchdog", "watchdog_witness"):
        bloc = health.get(nom)
        if isinstance(bloc, dict):
            muet, ligne = watcher_state(bloc)
            if muet:
                alerts.insert(0, f"{nom} | {ligne}")
    perdue, ligne = yahoo_lines_state(health.get("yahoo_lines") or {})
    if perdue:
        alerts.append(ligne)
    return alerts


def message(lignes: list[str]) -> str:
    """Le texte envoyé : un titre, une ligne par panne, rien d'autre."""
    n = len(lignes)
    titre = (
        "FinTerminal : une mise à jour automatique est en panne."
        if n == 1
        else f"FinTerminal : {n} mises à jour automatiques sont en panne."
    )
    corps: list[str] = []
    taille = len(titre)
    for i, ligne in enumerate(lignes):
        texte = "• " + _en_clair(ligne)
        if taille + len(texte) + 1 > MAX_CHARS:
            corps.append(f"… et {n - i} autre(s), à lire sur l'état du service.")
            break
        corps.append(texte)
        taille += len(texte) + 1
    return "\n".join([titre, *corps])


def lire(texte: str) -> dict[str, Any]:
    """Accepte le corps de `/health` tel quel ou enveloppé (`{"body": {…}}`,
    la forme que rend l'outil MCP)."""
    data = json.loads(texte)
    if isinstance(data, dict) and isinstance(data.get("body"), dict):
        data = data["body"]
    if not isinstance(data, dict) or not isinstance(data.get("freshness"), dict):
        raise KeyError("freshness")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--health", help="fichier JSON de /health (défaut : entrée standard)")
    args = parser.parse_args(argv)
    try:
        if args.health:
            with open(args.health, encoding="utf-8") as f:
                texte = f.read()
        else:
            texte = sys.stdin.read()
        health = lire(texte)
    except (OSError, ValueError, KeyError) as e:
        print(
            "FinTerminal : impossible de lire l'état des mises à jour automatiques "
            f"({type(e).__name__}). Rien n'a pu être vérifié ce matin."
        )
        return EXIT_UNREADABLE
    lignes = alertes(health)
    if not lignes:
        return EXIT_OK
    print(message(lignes))
    return EXIT_ALERT


if __name__ == "__main__":
    sys.exit(main())
