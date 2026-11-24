"""Le volume des sections d'un 10-K, et les sections refusées avec leur cause (R47-1a).

Rangement pur, sans réseau : le job `tenk_sections`
(`scripts/refresh_tenk_sections.py`) lit le 10-K par edgartools et range ici ce
qu'il a lu. Aucun texte n'est gardé : la Phase 0 (`docs/phase0/sections-10k.md`)
n'a retenu que le VOLUME d'une section, N contre N−1 (P3 1/9 : les paragraphes
« nouveaux » sont des retouches, `basis: "volume_only"`).

Chaque item rend `{"chars": n, "cause": None}` ou `{"chars": None, "cause": …}` :

- `not_found` : edgartools ne rend rien pour l'item (un 1C avant 2023) ;
- `under_1000_chars` : moins de 1 000 caractères, un renvoi « voir ailleurs »
  ou « non requis » et pas une section (§3) ;
- `summary_only` : la règle de bornes de R47-0b (§7.1), tirée de 17 CFR
  229.105(b) — un Item 1A qui s'ouvre sur `summary` et fait moins de
  30 000 caractères est le résumé seul ; l'Item 1A ET l'Item 1 sont refusés,
  c'est leur frontière qui a cédé (NAVN : la discussion est partie dans
  l'Item 1, 302 390 caractères). La longueur lue n'est pas gardée : elle
  mesure autre chose que la section.
"""

from __future__ import annotations

import re
from typing import Any

ITEMS = ("1", "1A", "1C", "7", "7A")

# §3 de la Phase 0, fixés avant la lecture du panel.
MIN_PARA_CHARS = 40
MIN_SECTION_CHARS = 1_000

# §7.1 (R47-0b). Jugée sur 60 dépôts : NAVN refusé, 0 faux refus ; le plancher
# épargne MPWR et AVGO, qui portent `summary` en tête d'une vraie section.
SUMMARY_WORD = re.compile(r"\bsummary\b", re.IGNORECASE)
SUMMARY_PARAS = 5
# Le marqueur se cherche dans les 160 premiers caractères de chaque paragraphe,
# ce que les gels de R47-0 et R47-0b gardaient : la règle jugée, pas une voisine.
HEAD_CHARS = 160
FLOOR_CHARS = 15 * 2_000  # plus de 15 pages, 2 000 caractères par page au moins
REFUSED_WITH_1A = ("1A", "1")


def paragraphs(text: str | None) -> list[str]:
    """§3 : coupe sur les sauts de ligne, espaces réduits, 40 caractères au moins."""
    out = []
    for line in (text or "").splitlines():
        p = re.sub(r"\s+", " ", line.replace("\xa0", " ")).strip()
        if len(p) >= MIN_PARA_CHARS:
            out.append(p)
    return out


def summary_only(chars_1a: int | None, heads_1a: list[str]) -> bool:
    """§7.1 : le marqueur dans les cinq premiers paragraphes ET un 1A lu sous le plancher."""
    if not (MIN_SECTION_CHARS <= (chars_1a or 0) < FLOOR_CHARS):
        return False
    return any(SUMMARY_WORD.search(h[:HEAD_CHARS]) for h in heads_1a[:SUMMARY_PARAS])


def classify(chars: dict[str, int | None], heads_1a: list[str]) -> dict[str, dict[str, Any]]:
    """Chaque item du 10-K : sa longueur lue, ou `null` et la cause."""
    refused = summary_only(chars.get("1A"), heads_1a)
    out: dict[str, dict[str, Any]] = {}
    for item in ITEMS:
        n = chars.get(item)
        if refused and item in REFUSED_WITH_1A:
            out[item] = {"chars": None, "cause": "summary_only"}
        elif not n:
            out[item] = {"chars": None, "cause": "not_found"}
        elif n < MIN_SECTION_CHARS:
            out[item] = {"chars": None, "cause": "under_1000_chars"}
        else:
            out[item] = {"chars": n, "cause": None}
    return out
