"""D236-5 — la surveillance des lignes que Yahoo cesse de servir.

Logique PURE, sans base ni réseau : elle transforme des lectures de Yahoo en
lignes de surveillance, et deux passages en liste de disparitions. La lecture
vit dans `scripts/watch_yahoo_lines.py`, le bloc servi dans
`app/routes/health.py`.

## Le trou que ça ferme

En décembre 2026, Yahoo a cessé de servir six lignes du compte de résultat sur
tous les titres à la fois (D236). **Personne ne l'a vu venir** : la panne a été
trouvée par hasard pendant F159, et la date où elle a commencé reste inconnue.
Depuis D236-3, `/fundamentals` NOMME ces six lignes quand elles manquent, mais
titre par titre, à la demande : rien ne dit « cette ligne a disparu partout ».

## La règle, mesurée avant d'être écrite

`docs/phase0/surveillance-lignes-yahoo.md`, critères commités et poussés avant
la lecture (`c6e712fa`). Sur le panel des positions et des titres suivis —
11 titres, celui que lit déjà le job quotidien `estimates` — et les 69 libellés
que le dépôt lit chez Yahoo sur quatre cadres :

| critère | mesuré | seuil | verdict |
|---|---|---|---|
| C1 — crie sur la panne connue | 6 / 6 en annuel, 6 / 6 en trimestriel | toutes | passe |
| C2 — ne crie pas pour rien | 0 sur 57 | 0 | passe |
| C3 — lignes à un seul porteur | 0 (le moins porté : 4 / 11) | ≤ 3 | passe |
| C4 — coût de la lecture | 12,0 s | < 120 s | passe |

Les quatre passent, donc la règle s'écrit telle qu'elle a été jugée, **sans
une virgule de plus** :

- une ligne est **absente partout** quand aucun des titres lus sans erreur ne
  la sert, à condition qu'au moins `MIN_SYMBOLS_READ` l'aient été ;
- elle **a disparu** quand elle était servie au passage précédent et qu'elle
  est absente partout à celui-ci.

## Deux refus qui sont la moitié de la décision

**Sous le minimum de titres, AUCUN verdict** — `panel_insuffisant`, et
`absent_everywhere` reste `null`. Un panel de deux titres dont l'un lève
rendrait « absente partout » sur un seul titre muet : ce serait une alerte sur
notre propre panel, pas sur Yahoo. `null` et non `false` : « on n'a pas pu
juger » n'est pas « tout va bien », c'est la doctrine `null ≠ 0` du dépôt
appliquée à un verdict.

**Un titre dont la lecture LÈVE n'est jamais compté comme une ligne absente.**
Il sort du dénominateur et il est nommé. Sans cela, une panne de réseau sur
trois titres se lirait comme trois lignes disparues chez Yahoo — l'alerte
pointerait la mauvaise cause, qui est la pire façon de réveiller quelqu'un.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from app.services import yf_fundamentals as yff

#: Sous ce nombre de titres LUS SANS ERREUR, aucun verdict n'est rendu.
#: Mesuré : le panel du 2026-12-20 en porte 11, et 10 en trimestriel (`RIO`
#: n'a pas de trimestres chez Yahoo, Rio Tinto publiant par semestre). Le
#: minimum garde la règle d'un panel trop mince, pas du panel du jour.
MIN_SYMBOLS_READ = 5

ANNUAL = "annual"
QUARTERLY = "quarterly"

#: Les quatre cadres mesurés : l'état, sa fréquence, et l'attribut yfinance
#: que la lecture appelle. Ce sont exactement ceux que lit l'application.
FRAMES: tuple[tuple[str, str, str], ...] = (
    (yff.INCOME, ANNUAL, "income_stmt"),
    (yff.BALANCE, ANNUAL, "balance_sheet"),
    (yff.CASHFLOW, ANNUAL, "cashflow"),
    (yff.INCOME, QUARTERLY, "quarterly_income_stmt"),
)

REASON_THIN_PANEL = "panel_insuffisant"


def watched_labels(statement: str) -> tuple[str, ...]:
    """Tous les libellés que le DÉPÔT lit chez Yahoo pour cet état.

    Dérivé de `yf_fundamentals.YF_LINES`, jamais recopié : une chaîne qui gagne
    un libellé le fait surveiller sans que personne y pense. `EBITDA` et les
    deux moyennes d'actions viennent de `WATCHED_INCOME_LINES`, que l'écran lit
    sans passer par une chaîne.
    """
    labels: list[str] = []
    for line in yff.YF_LINES.values():
        if line.statement != statement:
            continue
        for label in line.labels:
            if label not in labels:
                labels.append(label)
    if statement == yff.INCOME:
        for label in yff.WATCHED_INCOME_LINES:
            if label not in labels:
                labels.append(label)
    return tuple(labels)


def _has_values(line: Any) -> bool:
    """Au moins une valeur non nulle et non `NaN`. **Un `0` est une valeur.**

    Yahoo sert ses états en DataFrame : une ligne présente mais vide y arrive
    comme un dict de `NaN`. La traiter comme servie masquerait exactement la
    panne qu'on surveille.
    """
    if not isinstance(line, Mapping):
        return False
    return any(
        v is not None and not (isinstance(v, float) and math.isnan(v))
        for v in line.values()
    )


def _frame_was_read(frame: Any) -> bool:
    """Ce cadre a-t-il été LU ? Un état VIDE ne compte pas, et c'est mesuré.

    `RIO` n'a aucun compte de résultat trimestriel chez Yahoo — Rio Tinto
    publie par semestre — et sa lecture ne lève pas : elle rend un état à
    **zéro ligne**. Le compter comme lu le mettrait au dénominateur, où il
    n'apporterait que des absences.

    Le cas limite est ce qui rend ce refus nécessaire, et il n'est pas
    théorique : **le jour où Yahoo cesse de servir un état ENTIER**, les onze
    titres rendraient onze états vides. Un cadre vide compté comme lu donnerait
    alors `symbols_read = 11` et **les 17 libellés signalés « absente partout »
    d'un coup**, alors que rien n'a été lu — soit la fausse alerte la plus
    bruyante possible, précisément celle que `MIN_SYMBOLS_READ` existe pour
    empêcher. Vide ⇒ hors du dénominateur ⇒ le minimum de titres mord, et le
    verdict devient `panel_insuffisant`, qui est la vérité.

    Trouvé en REJOUANT le gel du 2026-12-20 à travers ce module : la mesure
    comptait 10 titres en trimestriel, la première version du code en comptait
    11. L'écart d'UN titre ne changeait aucun verdict sur ce panel ; c'est en
    cherchant d'où il venait que le cas « tout un état disparaît » est apparu.
    """
    return isinstance(frame, Mapping) and len(frame) > 0


@dataclass(frozen=True)
class WatchRow:
    """Une ligne de surveillance : un libellé, un cadre, et ce qu'on a lu."""

    statement: str
    frequency: str
    label: str
    symbols_read: int
    symbols_serving: int
    #: `None` quand le panel est trop mince : on n'a pas jugé.
    absent_everywhere: bool | None
    unavailable_reason: str | None


def build_rows(
    readings: Mapping[str, Mapping[str, Any]],
    *,
    read_errors: Iterable[str] = (),
) -> list[WatchRow]:
    """Les lignes de surveillance d'un passage.

    `readings` : par symbole, par cadre (`"{statement}:{frequency}"`), l'état
    rendu par Yahoo. Un symbole présent dans `read_errors` est exclu de TOUS
    les cadres — sa lecture a levé, on ne sait rien de lui.

    Un symbole peut manquer d'un seul cadre sans avoir levé (`RIO` n'a pas de
    trimestres) : il sort alors du dénominateur de CE cadre, et le compte lu
    est donc par cadre, jamais global.
    """
    failed = set(read_errors)
    rows: list[WatchRow] = []
    for statement, frequency, _attr in FRAMES:
        key = f"{statement}:{frequency}"
        usable = {
            symbol: frames[key]
            for symbol, frames in readings.items()
            if symbol not in failed and _frame_was_read(frames.get(key))
        }
        read = len(usable)
        thin = read < MIN_SYMBOLS_READ
        for label in watched_labels(statement):
            serving = sum(1 for state in usable.values() if _has_values(state.get(label)))
            rows.append(
                WatchRow(
                    statement=statement,
                    frequency=frequency,
                    label=label,
                    symbols_read=read,
                    symbols_serving=serving,
                    absent_everywhere=None if thin else serving == 0,
                    unavailable_reason=REASON_THIN_PANEL if thin else None,
                )
            )
    return rows


def _key(row: Any) -> tuple[str, str, str]:
    return (row.statement, row.frequency, row.label)


def disappeared(previous: Iterable[Any], current: Iterable[Any]) -> list[tuple[str, str, str]]:
    """Les lignes SERVIES au passage précédent et absentes partout à celui-ci.

    Clé de rapprochement : (état, fréquence, libellé). Un libellé absent du
    passage précédent n'a pas disparu — il n'avait jamais été jugé, et une
    surveillance qui crie sur sa propre première lecture crie sur elle-même.

    Les deux côtés doivent avoir JUGÉ : un `absent_everywhere` à `null` d'un
    côté comme de l'autre ne fabrique aucune disparition. C'est la même règle
    que le minimum de titres, appliquée au rapprochement.
    """
    before = {_key(r): r for r in previous}
    out: list[tuple[str, str, str]] = []
    for row in current:
        if row.absent_everywhere is not True:
            continue
        was = before.get(_key(row))
        if was is not None and was.absent_everywhere is False:
            out.append(_key(row))
    return out
