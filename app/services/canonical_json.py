"""Forme canonique d'un JSON (RFC 8785, « JCS ») et son empreinte.

Pourquoi (lot 24-1, `docs/phase0/dossier-rapports.md` §6) : le connecteur
claude.ai relit et réécrit chaque réponse d'outil avant que le pilote la voie
— mesuré sur 3 120 réponses du poste, 339 401 nombres décimaux reçus, **aucun**
écrit `N.0` alors que Python sert toujours `2200.0`. L'empreinte des octets
servis (`mcp_call_log.sha256`) n'est donc pas recalculable côté pilote dès
qu'un corps porte un flottant à partie entière. La forme canonique, elle, écrit
les nombres comme ECMAScript et trie les clés : `2200.0` et `2200` y donnent le
même texte, et l'ordre des clés que JavaScript réarrange (clés entières en
tête) n'y compte plus.

Limite nommée : un entier au-delà de 2**53 est écrit tel que le double le plus
proche (c'est ce que fait le connecteur) ; 0 sur 481 363 entiers reçus.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from decimal import Decimal
from typing import Any

_LONE_SURROGATE = re.compile("[\ud800-\udfff]")


def _number(value: float) -> str:
    """`Number.prototype.toString` d'ECMAScript (RFC 8785 §3.2.2.3)."""
    if math.isnan(value) or math.isinf(value):
        raise ValueError("NaN et l'infini n'ont pas de forme JSON")
    if value == 0:
        return "0"  # -0 compris
    sign = "-" if value < 0 else ""
    # `repr` rend le plus court nombre de chiffres qui redonne le double, comme
    # ECMAScript ; seule la mise en forme diffère (`1e-07`, `2200.0`).
    _, digits_tuple, exponent = Decimal(repr(abs(value))).normalize().as_tuple()
    digits = "".join(str(d) for d in digits_tuple)
    k = len(digits)
    n = k + exponent  # position du point décimal
    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        mantissa = digits[0] + ("." + digits[1:] if k > 1 else "")
        out = f"{mantissa}e{'+' if e >= 0 else '-'}{abs(e)}"
    return sign + out


def _string(value: str) -> str:
    # Mêmes échappements que `JSON.stringify` : `json.dumps` les fait déjà
    # (\b \f \n \r \t, \u00xx en minuscules) ; les demi-paires isolées, que
    # l'UTF-8 ne sait pas écrire, s'échappent comme en ES2019.
    out = json.dumps(value, ensure_ascii=False)
    return _LONE_SURROGATE.sub(lambda m: f"\\u{ord(m.group()):04x}", out)


def canonical(value: Any) -> str:
    """Le texte canonique de `value` (déjà relu par `json.loads`)."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        return _number(float(value))
    if isinstance(value, float):
        return _number(value)
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, list):
        return "[" + ",".join(canonical(v) for v in value) + "]"
    if isinstance(value, dict):
        # Tri par unités UTF-16 (RFC 8785 §3.2.3), pas par points de code.
        keys = sorted(value, key=lambda k: k.encode("utf-16-be", "surrogatepass"))
        return "{" + ",".join(_string(k) + ":" + canonical(value[k]) for k in keys) + "}"
    raise TypeError(f"type non JSON : {type(value).__name__}")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8", "surrogatepass")).hexdigest()
