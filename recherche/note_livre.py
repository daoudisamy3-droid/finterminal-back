"""La note datée et sourcée du livre fictif — ce que le carnet marimo affiche.

Bibliothèque standard seulement : le venv de recherche ne porte que marimo
(`requirements-research.txt`), et la suite de tests du back doit pouvoir lire
ce module sans lui.

LECTURE SEULE, et c'est la troisième condition de `P9-DECISION.md` : un
carnet lit nos routes, il n'écrit rien que l'équipe citerait. La seule
requête émise est un `GET /api/v1/fund/book`.
"""

import json
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

ROUTE = "/api/v1/fund/book"
OUTIL_MCP = "fund_book"
# `app/config.py:API_KEY_HEADER`. La clé n'est pas un secret (doctrine,
# règle 5) mais elle ne s'écrit nulle part : elle se lit dans l'environnement.
EN_TETE_CLE = "X-FinTerminal-Key"

ETATS = {
    "PENDING_ENTRY": "entrée en attente",
    "OPEN": "ouverte",
    "CLOSED": "soldée",
}
# Les quatre cas de `pending_reason`, tels que la description de l'outil MCP
# `fund_book` les nomme.
ATTENTES = {
    "no_session_after_proposal": "pas encore de séance après la proposition",
    "price_unavailable": "cours illisible",
    "fx_rate_unavailable": "aucun fixing BCE pour la séance d'entrée",
    "fx_unsupported_currency": "devise hors du livre (euro et dollar seulement)",
}


def lire_gel(chemin: str | Path) -> dict[str, Any]:
    """Une réponse de la route figée sur disque (par exemple relevée au MCP)."""
    return json.loads(Path(chemin).read_text(encoding="utf-8"))


def lire_route(base: str, cle: str | None, delai: float = 30.0) -> dict[str, Any]:
    """`GET <base>/api/v1/fund/book`. Une erreur HTTP ou réseau LÈVE : un carnet
    qui rendrait un livre vide sur une panne mentirait."""
    requete = urllib.request.Request(base.rstrip("/") + ROUTE, method="GET")
    if cle:
        requete.add_header(EN_TETE_CLE, cle)
    with urllib.request.urlopen(requete, timeout=delai) as reponse:
        return json.loads(reponse.read().decode("utf-8"))


def _nombre(valeur: Any, decimales: int = 2) -> str:
    """Format français : espace fine insécable aux milliers, virgule décimale.
    `None` rend « — » : une absence n'est pas un zéro."""
    if valeur is None:
        return "—"
    texte = f"{float(valeur):,.{decimales}f}"
    return texte.replace(",", "\u202f").replace(".", ",")


def _date(valeur: Any) -> str:
    """`2026-12-28` → `28/12/2026` ; absent → « — »."""
    if not valeur:
        return "—"
    texte = str(valeur)[:10]
    try:
        return datetime.strptime(texte, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return texte


def _etat(ligne: Mapping[str, Any]) -> str:
    etat = ETATS.get(ligne.get("status"), ligne.get("status") or "—")
    raison = ligne.get("pending_reason")
    if raison:
        etat += f" ({ATTENTES.get(raison, raison)})"
    return etat


def rediger_note(
    reponse: Mapping[str, Any],
    lu_le: datetime,
    provenance: str,
) -> str:
    """La note en Markdown. `lu_le` est l'heure de rédaction (UTC), `provenance`
    dit d'où vient la réponse : « route en direct », ou le gel AVEC la date de
    son relevé — sans elle, un gel ancien se lirait comme une lecture du jour."""
    donnees = reponse.get("data") or {}
    totaux = donnees.get("totals") or {}
    lignes = donnees.get("lines") or []
    devises = ", ".join(donnees.get("book_currencies") or []) or "—"

    sortie = [
        f"# Note — le livre fictif du fonds, au {lu_le.strftime('%d/%m/%Y')}",
        "",
        f"Rédigée le {lu_le.strftime('%d/%m/%Y à %H:%M')} UTC · source : "
        f"`GET {ROUTE}` (outil MCP `{OUTIL_MCP}`), champ `source` servi : "
        f"`{reponse.get('source') or '—'}` · provenance : {provenance}",
        "",
        "> Livre **fictif** : aucun ordre n'a jamais été passé. Ces lignes ne "
        "s'additionnent pas au portefeuille réel, et cette note ne recommande rien.",
        "",
        "## Totaux",
        "",
        "| lignes | ouvertes | non valorisées | valeur (€) | coût (€) | résultat (€) |",
        "| ---: | ---: | ---: | ---: | ---: | ---: |",
        f"| {totaux.get('lines', '—')} | {totaux.get('open', '—')} "
        f"| {totaux.get('unpriced_lines', '—')} | {_nombre(totaux.get('value_eur'))} "
        f"| {_nombre(totaux.get('cost_eur'))} | {_nombre(totaux.get('pnl_eur'))} |",
        "",
    ]
    non_valorisees = totaux.get("unpriced_lines") or 0
    if non_valorisees:
        sortie += [
            f"{non_valorisees} ligne(s) ouverte(s) sans valorisation sortent des "
            "totaux : la valeur et le coût ne couvrent pas tout le livre.",
            "",
        ]

    sortie += ["## Lignes", ""]
    if not lignes:
        sortie += [
            "Le livre ne porte **aucune ligne** : aucune proposition d'entrée "
            "n'y a été enregistrée à cette date.",
            "",
        ]
    else:
        sortie += [
            "| titre | poste | état | entrée | prix d'entrée | dernière séance "
            "| valeur (€) | résultat (€) |",
            "| --- | --- | --- | --- | ---: | --- | ---: | ---: |",
        ]
        for ligne in lignes:
            prix = _nombre(ligne.get("entry_price"))
            if ligne.get("entry_price") is not None and ligne.get("currency"):
                prix += f" {ligne['currency']}"
            sortie.append(
                f"| {ligne.get('symbol') or '—'} | {ligne.get('role') or '—'} "
                f"| {_etat(ligne)} | {_date(ligne.get('entry_date'))} | {prix} "
                f"| {_date(ligne.get('last_session'))} "
                f"| {_nombre(ligne.get('value_eur'))} | {_nombre(ligne.get('pnl_eur'))} |"
            )
        sortie.append("")

    sortie += [
        "## Ce que cette note ne dit pas",
        "",
        "- Le prix d'entrée est la première clôture **après** la proposition, "
        "ajustée des seules divisions d'actions : ce n'est pas un rendement total.",
        f"- Devises que le livre sait porter : {devises}.",
        "- « — » est une valeur absente, jamais un zéro.",
        "",
    ]
    return "\n".join(sortie)
