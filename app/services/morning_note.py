"""La note du matin, faits seuls — assemblage PUR, sans entrée/sortie.

Décision : `docs/note-du-matin.md`, mesures : `docs/phase0/note-du-matin.md`.

Ce module ne connaît aucune source : il reçoit des blocs déjà récoltés par la
route et n'en fait que trois choses, qui sont toute la valeur du lot.

## 1. Un bloc vide a DEUX causes, et les confondre est le défaut à éviter

`rows_in_window: 0` avec `rows_available: 253` dit « il ne s'est rien passé ».
La même liste vide sans ce compte dirait « on ne sait pas ». Mesuré le
2026-12-12 : aucune note de courtier sur MPWR depuis le 2026-11-12, pour 253
lignes disponibles depuis 2012. Deux étiquettes, jamais mélangées —
`nothing_in_window` (la source a répondu, la fenêtre est vide : un FAIT) et
`source_unavailable` (la source est muette : rappeler peut servir). C'est la
doctrine `null ≠ 0` du dépôt, appliquée à un compte de lignes.

## 2. Une note n'est PAS une séance, contrairement à une courbe

`/macro/us/curve` impose « une courbe est UNE séance ». Une note du matin ne
peut pas tenir cette règle : le change ferme du vendredi 17:00 au dimanche
17:00 à New York, donc sa dernière ligne n'est pas celle des actions, et
l'agenda macro porte des dates À VENIR. L'ancre est donc la séance ACTIONS,
chaque bloc porte SA séance, et `aligned_on_anchor` dit si elles coïncident.
`sessions_distinct` liste les dates réellement présentes. Forcer une ancre
unique rendrait la note nulle la plupart des jours ; la taire ferait lire deux
dates comme une seule.

## 3. Aucun avis, et l'ordre lui-même en est un

Les blocs sortent dans l'ordre de lecture déclaré (`BLOCK_ORDER`), les lignes
dans l'ordre que la source a servi — **jamais triées par variation**. Un tri
par amplitude met en avant, donc juge. Le gabarit repris dit l'inverse (« Be
opinionated »), et cette ligne ne passe pas : elle produirait un verdict dans
un terminal qui n'en sert aucun.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

SHAPE_VERSION = "v1"

# L'ordre de LECTURE de la note, et le seul tri qu'elle s'autorise. Repris du
# gabarit `morning-note` d'`anthropics/financial-services` (Apache-2.0), sa
# colonne d'opinion retirée.
BLOCK_ORDER: tuple[str, ...] = (
    "marches_secteurs",
    "matieres_premieres",
    "devises",
    "notes_analystes",
    "resultats_a_venir",
    "agenda_macro",
)

# La séance de référence est celle des ACTIONS : c'est la seule des six qui
# soit une séance au sens strict (cf. §2 du docstring).
ANCHOR_BLOCK = "marches_secteurs"

# Les deux causes d'un bloc vide. Ce ne sont pas des synonymes.
EMPTY_NOTHING = "nothing_in_window"
EMPTY_UNAVAILABLE = "source_unavailable"

# Les révisions de prévisions des DIRECTIONS d'entreprise n'ont aucune source
# gratuite propre : le consensus d'analystes répondrait à une autre question.
# Le trou est NOMMÉ dans le payload plutôt que comblé par un voisin.
# `docs/phase0/note-du-matin.md` §6.
KNOWN_GAPS: tuple[dict[str, str], ...] = (
    {
        "id": "revisions_guidance",
        "libelle": "Révisions de prévisions données par les directions",
        "reason": "no_free_source",
        "detail": (
            "Le consensus d'analystes (`analyst-estimates`, `estimate-revisions`) "
            "mesure l'avis des analystes, pas la prévision de l'émetteur : le "
            "servir ici donnerait une provenance fausse."
        ),
    },
)


def empty_reason(
    served: bool,
    rows_in_window: int | None,
) -> str | None:
    """L'étiquette du vide, ou `None` quand le bloc porte des lignes.

    `served=False` l'emporte toujours : une source muette ne peut pas prouver
    qu'il ne s'est rien passé. Un bloc servi dont la fenêtre est vide porte
    `nothing_in_window`, qui est un fait mesuré.

    `rows_in_window=None` sur un bloc servi est un bloc qui ne compte pas ses
    lignes (l'agenda macro, par exemple, dont la fenêtre est un horizon) : on
    retombe sur la longueur de ses items, calculée par `build`.
    """
    if not served:
        return EMPTY_UNAVAILABLE
    if rows_in_window is None:
        return None
    return EMPTY_NOTHING if rows_in_window == 0 else None


def aligned_on_anchor(session: str | None, anchor: str | None) -> bool | None:
    """`None` quand l'une des deux dates manque — jamais `False` par défaut.

    Un `False` par défaut accuserait un bloc de porter une autre séance alors
    qu'on ignore laquelle, ce qui est le même défaut que le `consistent: false`
    par défaut écarté dans `/governance`.
    """
    if session is None or anchor is None:
        return None
    return session == anchor


def _normalise(bloc: Mapping[str, Any]) -> dict[str, Any]:
    """Un bloc brut devient un bloc servi : rien n'est inventé, tout est nommé."""
    items = list(bloc.get("items") or [])
    served = bool(bloc.get("served"))
    rows_in_window = bloc.get("rows_in_window")
    if rows_in_window is None and served:
        rows_in_window = len(items)
    vide = empty_reason(served, rows_in_window)
    return {
        "id": bloc["id"],
        "libelle": bloc.get("libelle"),
        "served": served,
        "unavailable_reason": bloc.get("unavailable_reason") if not served else None,
        "session": bloc.get("session"),
        "aligned_on_anchor": None,  # rempli par `build`, qui seul connaît l'ancre
        "window": bloc.get("window"),
        "rows_in_window": rows_in_window if served else None,
        "rows_available": bloc.get("rows_available"),
        "empty_reason": vide,
        "items": items if served else [],
        "source": bloc.get("source"),
    }


def build(blocs: Iterable[Mapping[str, Any]], *, generated_at: str) -> dict[str, Any]:
    """La note complète : l'ancre, les six blocs dans l'ordre, et les trous.

    `blocs` arrive dans n'importe quel ordre : `build` le remet dans l'ordre de
    lecture. Un identifiant inconnu de `BLOCK_ORDER` est servi APRÈS les
    autres plutôt que jeté — un bloc qu'on ne voit plus est indiscernable d'un
    bloc perdu.
    """
    par_id = {b["id"]: _normalise(b) for b in blocs}

    anchor_bloc = par_id.get(ANCHOR_BLOCK)
    anchor = anchor_bloc.get("session") if anchor_bloc else None
    anchor_reason: str | None = None
    if anchor is None:
        anchor_reason = (
            "anchor_block_unavailable"
            if anchor_bloc is None or not anchor_bloc["served"]
            else "anchor_block_without_session"
        )

    rang = {bid: i for i, bid in enumerate(BLOCK_ORDER)}
    ordonnes = sorted(par_id.values(), key=lambda b: (rang.get(b["id"], len(rang)), b["id"]))
    for b in ordonnes:
        b["aligned_on_anchor"] = aligned_on_anchor(b.get("session"), anchor)

    sessions = sorted({b["session"] for b in ordonnes if b.get("session")})
    servis = [b for b in ordonnes if b["served"]]

    return {
        "shape_version": SHAPE_VERSION,
        "generated_at": generated_at,
        "as_of": anchor,
        "as_of_basis": "derniere_seance_complete_actions",
        "as_of_unavailable_reason": anchor_reason,
        "sessions_distinct": sessions,
        "blocks_served": len(servis),
        "blocks_total": len(ordonnes),
        "blocks": ordonnes,
        "known_gaps": [dict(g) for g in KNOWN_GAPS],
        "opinion": None,
        "opinion_policy": (
            "aucun avis, aucun classement, aucun titre mis en avant : les lignes "
            "sortent dans l'ordre servi par la source, jamais triées par variation"
        ),
        "note": (
            "Relevé de la dernière séance complète, pas un fil d'actualités. Un bloc "
            "vide porte sa cause : `nothing_in_window` (la source a répondu, il ne "
            "s'est rien passé) ou `source_unavailable` (la source est muette). "
            "Chaque bloc porte SA séance et `aligned_on_anchor` dit si elle coïncide "
            "avec l'ancre actions : une note n'est pas une séance unique."
        ),
    }
