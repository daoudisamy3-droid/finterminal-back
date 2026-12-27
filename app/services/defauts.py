"""Distinguer un défaut de NOTRE code d'une panne de fournisseur.

D288. Les cinq clients qui « ne lèvent jamais » (Finnhub, FRED, TwelveData,
BCE, CFTC) appliquent la doctrine de dégradation gracieuse : clé absente ou
fournisseur muet ne doivent jamais mettre l'API par terre. La doctrine est
juste. Ce qui ne l'était pas, c'est que **mon bug et la panne d'un tiers
sortent par la même porte, avec le même mot**.

Le défaut a été rencontré, pas supposé : pendant D251, une constante non
importée dans `FredClient` a levé `NameError`, la garde de
`get_series_observations` l'a avalée, et la route a servi `source: "none"`.
Les tests de la route ont lu cela comme une coupure de FRED
(`assert 'none' == 'fred'`), et il a fallu quarante-quatre échecs pour
remonter à une ligne d'import.

Mesuré le 2026-12-26 en injectant chaque famille d'exception dans le `client.get`
de chacun des cinq clients (`docs/phase0/d288-defaut-de-code-en-panne.md`) :

| client | erreur de CODE | erreur de RÉSEAU |
|---|---|---|
| FRED | avalée → `WARNING … unexpected` | `WARNING … failed` |
| Finnhub | avalée → `WARNING … unexpected error` | `WARNING … failed` |
| TwelveData | avalée → `WARNING … unexpected error` | `WARNING … failed` |
| **BCE** | **PROPAGE** (garde réduite à `resp.json()`) | `WARNING` |
| **CFTC** | **PROPAGE** (garde réduite à `resp.json()`) | `WARNING` |

Le constat de la file portait sur cinq clients ; **il n'en vise que trois**.
BCE et CFTC gardent étroitement leur seul décodage JSON et laissent remonter
tout le reste : elles sortent du lot par la clause de réfutation du critère C1,
et **rien n'a été changé chez elles**.

**ON CLASSE PAR TYPE, JAMAIS PAR LE MESSAGE.** Un message est de la donnée du
fournisseur, pas un contrat : il change sans préavis, il est traduit, et le
lire reviendrait à faire dépendre notre journal du texte d'un tiers.

Et la famille est **étroite à dessein**. `KeyError`, `ValueError`, `IndexError`
et `RuntimeError` n'y sont PAS, bien qu'un bug en produise souvent : un payload
mal formé produit exactement ces quatre-là, et les ranger parmi les défauts de
code ferait accuser notre code pour une réponse biscornue du fournisseur. Le
test `test_source_resilience.py` le montre en un exemple — il lève
`RuntimeError("FRED muet")` pour simuler un fournisseur muet, et il a raison de
le faire. Mieux vaut manquer un bug que désigner un coupable au hasard.
"""

from __future__ import annotations

import logging
from typing import Any

# Les types qu'un fournisseur ne peut PAS provoquer : ils ne naissent que d'un
# programme mal écrit. Un `NameError` n'a aucune cause réseau possible.
FAMILLE_DEFAUT_DE_CODE: tuple[type[BaseException], ...] = (
    NameError,
    UnboundLocalError,
    AttributeError,
    TypeError,
    ImportError,
    IndentationError,
    SyntaxError,
    ZeroDivisionError,
    RecursionError,
    NotImplementedError,
    AssertionError,
)


def est_defaut_de_code(exc: BaseException) -> bool:
    """Vrai si l'exception ne peut venir que de notre propre code."""
    return isinstance(exc, FAMILLE_DEFAUT_DE_CODE)


def journaliser_exception(
    journal: logging.Logger,
    exc: BaseException,
    gabarit: str,
    *args: Any,
) -> None:
    """Journalise une exception avalée par une garde de dégradation gracieuse.

    Un défaut de code sort en **ERROR**, avec sa pile, et le mot qui le nomme.
    Tout le reste garde le **WARNING** d'avant : une panne de fournisseur n'est
    pas un incident de notre côté, et la promouvoir en ERROR noierait les vrais.

    Le gabarit et ses arguments sont ceux de l'appelant, inchangés : on ne
    réécrit pas le message existant, on change le niveau et on ajoute le type.
    """
    if est_defaut_de_code(exc):
        journal.error(
            gabarit + " — DÉFAUT DE CODE PROBABLE (%s), pas une panne de fournisseur",
            *args,
            type(exc).__name__,
            exc_info=exc,
        )
    else:
        journal.warning(gabarit + " (%s)", *args, type(exc).__name__)
