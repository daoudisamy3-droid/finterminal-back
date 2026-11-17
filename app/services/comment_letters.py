"""Lettres de commentaires de la SEC : les lignes `UPLOAD` et `CORRESP` de l'index.

Logique PURE, aucun appel réseau (R39-1). Le module reçoit l'index
`submissions` déjà téléchargé et caché 24 h par `/filings`
(`EDGARService.get_submissions_resolved`) : **zéro appel sortant de plus**.

Quand les services de la SEC relisent un rapport, ils écrivent à l'émetteur
(`UPLOAD`) et l'émetteur leur écrit (`CORRESP`). Les deux côtés ne sont rendus
publics qu'APRÈS la clôture de la revue : la date d'une ligne est celle de la
lettre, pas celle de sa mise en ligne, et ce retard ne se lit pas dans l'index.

--------------------------------------------------------------------------
CE QUE LA PHASE 0 A TRANCHÉ — `docs/phase0/lettres-commentaires.md`
--------------------------------------------------------------------------
Huit index lus au MCP le 2026-11-17, 98 lignes (47 `UPLOAD`, 51 `CORRESP`).

- **Des lignes, pas des échanges regroupés.** Regrouper par écart de dates ne
  tient pas : 11 regroupements sur 19 seulement (57,9 %) s'ouvrent et se ferment
  par une lettre de la SEC, et le compte d'un même titre change avec le seuil
  (RIO : 7, 6 ou 3 selon 90, 180 ou 365 jours). Chaque ligne est donc servie
  seule, datée, et rien ne la rattache à une autre.
- **Un `CORRESP` n'est pas toujours lié à une lettre de la SEC.** Les quatre
  séries d'ARDX durent 1 à 17 jours et finissent par un `CORRESP` : le profil
  d'une demande d'effet d'un enregistrement d'émission, qui se dépose sous la
  même forme. L'étiquette dit donc « courrier de l'émetteur », sans en
  qualifier l'objet.
- **L'index est une fenêtre.** Chez MPWR, aucune ligne veut dire « aucune
  depuis le 2019-12-17 » : deux pages plus anciennes ne sont pas lues. La
  fenêtre et `complete` sont servis à chaque réponse.
- **Pas de borne `limit`** : RIO, le plus chargé, pèse 3 750 octets pour 38
  lignes au format de la Phase 0. Les lignes servies ici portent en plus leur
  lien EDGAR ; le payload de RIO est épinglé sous 20 Ko par un test.

Le SUJET d'une lettre (quel rapport, quel poste comptable) est dans son texte,
sur `www.sec.gov` : il n'est pas servi.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.services.filing_alerts import filing_url

# Les deux formes, dans un ordre de LECTURE fixé à l'avance : la lettre du
# régulateur, puis le courrier de l'émetteur. `core_type` est celui que l'index
# porte sur ces lignes, mesuré sur les 98 de la Phase 0 sans une exception.
LETTER_FORMS: tuple[dict[str, str], ...] = (
    {
        "form": "UPLOAD",
        "label": "lettre des services de la SEC à l'émetteur",
        "core_type": "LETTER",
    },
    {
        "form": "CORRESP",
        "label": "courrier de l'émetteur aux services de la SEC",
        "core_type": "CORRESP",
        "note": "une demande d'effet d'un enregistrement d'émission se dépose "
        "aussi sous cette forme : l'index ne dit pas l'objet du courrier",
    },
)

_FORMS = frozenset(spec["form"] for spec in LETTER_FORMS)

DISCLAIMER = (
    "Lignes UPLOAD et CORRESP de l'index `submissions`, telles que la SEC les "
    "déclare : forme, date, numéro d'accession, taille. Aucun document n'est "
    "ouvert : le sujet d'une lettre n'est pas servi. La SEC ne publie ces "
    "lettres qu'après la clôture de sa revue, donc une revue en cours n'apparaît "
    "pas encore. Aucune ligne veut dire « aucune entre `window.covers_from` et "
    "`window.covers_to` » ; quand `window.complete` vaut false, des pages plus "
    "anciennes de l'index n'ont pas été lues."
)


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _size(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _recent(submissions: Any) -> dict[str, Any] | None:
    if not isinstance(submissions, dict):
        return None
    filings = submissions.get("filings")
    recent = filings.get("recent") if isinstance(filings, dict) else None
    return recent if isinstance(recent, dict) else None


def _extra_pages(submissions: Any) -> tuple[int, int]:
    """(nombre de pages non lues, dépôts qu'elles portent)."""
    filings = submissions.get("filings") if isinstance(submissions, dict) else None
    files = filings.get("files") if isinstance(filings, dict) else None
    if not isinstance(files, list):
        return 0, 0
    total = 0
    for page in files:
        if isinstance(page, dict):
            try:
                total += int(page.get("filingCount") or 0)
            except (TypeError, ValueError):
                pass
    return len(files), total


def build_payload(submissions: Any, *, today: date) -> dict[str, Any]:
    """Parcourt `filings.recent` une fois et sert chaque ligne de lettre, seule.

    Les colonnes de `recent` sont parallèles : on tronque à la plus courte des
    trois qui identifient une ligne, pour ne jamais donner à un dépôt la date
    d'un autre (même garde que `filing_alerts._columns`).
    """
    recent = _recent(submissions)
    header_cik = submissions.get("cik") if isinstance(submissions, dict) else None
    entity = _text(submissions.get("name")) if isinstance(submissions, dict) else ""

    forms = list((recent or {}).get("form") or [])
    dates = list((recent or {}).get("filingDate") or [])
    accessions = list((recent or {}).get("accessionNumber") or [])
    sizes = list((recent or {}).get("size") or [])
    # La colonne `cik` n'existe que sur un index fusionné (deux CIK) : chaque
    # ligne y dit de quelle entité elle vient, et le lien doit suivre la ligne.
    row_ciks = list((recent or {}).get("cik") or [])
    height = min(len(forms), len(dates), len(accessions))

    letters: list[dict[str, Any]] = []
    for index in range(height):
        form = _text(forms[index]).upper()
        if form not in _FORMS:
            continue
        filed = _text(dates[index])
        accession = _text(accessions[index])
        if not filed or not accession:
            continue
        cik = row_ciks[index] if index < len(row_ciks) and row_ciks[index] else header_cik
        letters.append(
            {
                "form": form,
                "filing_date": filed,
                "accession_number": accession,
                "size": _size(sizes[index]) if index < len(sizes) else None,
                "url": filing_url(cik, accession),
            }
        )

    letters.sort(key=lambda row: (row["filing_date"], row["accession_number"]), reverse=True)

    counts = {spec["form"]: 0 for spec in LETTER_FORMS}
    for row in letters:
        counts[row["form"]] += 1

    filed_dates = [_text(value) for value in dates[:height] if _text(value)]
    covers_from = min(filed_dates) if filed_dates else None
    covers_to = max(filed_dates) if filed_dates else None
    pages, filings_in_pages = _extra_pages(submissions)
    latest = letters[0]["filing_date"] if letters else None

    return {
        "letters": letters,
        "counts": {**counts, "total": len(letters)},
        "latest_filing_date": latest,
        "latest_age_days": (today - date.fromisoformat(latest)).days if latest else None,
        "window": {
            "index_source": "submissions.filings.recent",
            "filings_scanned": height,
            "covers_from": covers_from,
            "covers_to": covers_to,
            "extra_pages_not_fetched": pages,
            "filings_in_extra_pages": filings_in_pages,
            # Un index illisible ne couvre rien : `null`, jamais « complet ».
            "complete": (pages == 0) if recent is not None else None,
        },
        "entity_name": entity or None,
        "definitions": [dict(spec) for spec in LETTER_FORMS],
        "disclaimer": DISCLAIMER,
    }
