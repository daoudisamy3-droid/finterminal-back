"""Validation d'un ISIN — norme ISO 6166, clé de contrôle comprise.

Logique pure stdlib, sans réseau : un ISIN se vérifie **arithmétiquement**,
sans référentiel. C'est ce qui rend le contrôle légitime ici — on ne prétend
pas que le titre existe, seulement que le code est bien formé.

Ce que ça attrape : la faute de frappe. `US7672041008` (Rio Tinto) avec deux
chiffres intervertis passe toutes les autres gardes — 12 caractères, deux
lettres puis dix alphanumériques — et n'échoue que sur la clé. C'est
exactement le cas qu'un champ libre laissait entrer.

Ce que ça n'attrape PAS, et qu'il ne faut pas prétendre : un ISIN bien formé
mais attribué à un autre titre, ou périmé. Vérifier cela demanderait un
référentiel payant.
"""

from __future__ import annotations

_LENGTH = 12


def _expand(code: str) -> str:
    """Lettres -> valeur numérique (A=10 … Z=35), chiffres inchangés."""
    out: list[str] = []
    for char in code:
        if char.isdigit():
            out.append(char)
        else:
            out.append(str(ord(char) - ord("A") + 10))
    return "".join(out)


def _luhn_ok(digits: str) -> bool:
    """Luhn mod 10, doublement des rangs impairs **depuis la droite**.

    Le sens du parcours est le seul piège de l'algorithme : doubler depuis la
    gauche donne un résultat qui « marche » sur la moitié des codes, donc un
    contrôle qui rejette au hasard plutôt qu'un contrôle qui échoue.
    """
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def is_valid_isin(value: str) -> bool:
    """`True` si `value` est un ISIN bien formé ET de clé correcte.

    Casse indifférente, espaces de bordure tolérés — un ISIN copié depuis un
    relevé en traîne souvent. Rien d'autre n'est normalisé : un séparateur
    interne est une faute de saisie, pas une variante de présentation.
    """
    code = value.strip().upper()
    if len(code) != _LENGTH:
        return False
    if not code[:2].isalpha():
        return False
    if not code[2:].isalnum():
        return False
    return _luhn_ok(_expand(code))
