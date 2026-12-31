"""D311-2 : FastAPI >= 0.130 sérialise par Pydantic — les octets servis changent-ils ?

Rejouable, hors réseau : `.venv/Scripts/python -m scripts.measure_d311_2_octets_servis`.

Avec un type de retour déclaré (`-> dict[str, Any]`, presque toutes nos routes)
et la classe de réponse par défaut, FastAPI 0.133 écrit la réponse par
`TypeAdapter.dump_json` (le cœur Rust de Pydantic) au lieu de
`JSONResponse.render` (`json.dumps`, `ensure_ascii=False`, `allow_nan=False`,
séparateurs compacts). On compare les deux écritures sur chaque gel JSON de
`docs/phase0/` (des réponses réellement servies, figées par le MCP), plus un
témoin : un flottant à exposant.

Ne dépend PAS de la version de FastAPI installée : les deux écritures sont
appelées directement. Sortie ASCII.
"""

from __future__ import annotations

import json
import math
import pathlib
import sys
from typing import Any

from pydantic import TypeAdapter

PHASE0 = pathlib.Path("docs/phase0")
ADAPTER = TypeAdapter(dict[str, Any] | list[Any])


def starlette(body: Any) -> bytes:
    return json.dumps(body, ensure_ascii=False, allow_nan=False, indent=None,
                      separators=(",", ":")).encode("utf-8")


def pydantic(body: Any) -> bytes:
    return ADAPTER.dump_json(body)


def _a_nan(x: Any) -> bool:
    if isinstance(x, float):
        return math.isnan(x) or math.isinf(x)
    if isinstance(x, dict):
        return any(_a_nan(v) for v in x.values())
    if isinstance(x, list):
        return any(_a_nan(v) for v in x)
    return False


def main() -> int:
    total = differents = 0
    exemples: list[str] = []
    for chemin in sorted(PHASE0.glob("*.json")):
        try:
            body = json.loads(chemin.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        if not isinstance(body, (dict, list)) or _a_nan(body):
            continue
        total += 1
        if starlette(body) != pydantic(body):
            differents += 1
            if len(exemples) < 5:
                exemples.append(chemin.name)
    print("gels compares", total, "octets differents", differents)
    for nom in exemples:
        print("  ex.", nom)
    print("temoin 1e-07 :", starlette({"x": 1e-07}), pydantic({"x": 1e-07}))
    # Pas de témoin NaN ici : sur une route TYPÉE, FastAPI 0.115.14 le servait
    # déjà `null` (validation du type de retour), mesuré des deux côtés ; le
    # comparer à `json.dumps` nu ferait croire à un changement qui n'en est pas un.
    return 0


if __name__ == "__main__":
    sys.exit(main())
