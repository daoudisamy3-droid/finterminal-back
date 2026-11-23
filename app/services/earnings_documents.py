"""Documents de résultats : quel 8-K porte le communiqué de quel rapport.

Logique PURE, aucun appel réseau. Le module reçoit l'index `submissions` déjà
téléchargé et caché par `/filings` (`EDGARService.get_submissions_resolved`) et
apparie chaque rapport périodique à son communiqué de résultats. C'est le
premier morceau du lot 13-2 ; la lecture du TEXTE (pièce `EX-99.1`, MD&A) et la
route viennent après lui, et partent de ce qu'il rend.

--------------------------------------------------------------------------
LA RÈGLE, ET CE QUI L'A TRANCHÉE
--------------------------------------------------------------------------
Un rapport `10-Q` ou `10-K` d'origine (sans `/A`) est apparié au 8-K dont
`items` contient `2.02`, déposé dans `[reportDate, filingDate du rapport]` —
**le plus tardif** s'il y en a plusieurs. Mesuré en 13-0
(`docs/phase0/resultats-documents.md`) : **56 rapports sur 56** appariés sur
les sept titres domestiques du panel, aucun appel de plus que l'index. 13-1
(`docs/phase0/resultats-texte.md` §5.1, K2) a rejoué la règle « le plus tardif
QUI PORTE UNE PIÈCE » sur les documents lus : **0 appariement sur 56 ne
change**. La règle de l'index reste donc, et elle ne coûte aucune lecture.

--------------------------------------------------------------------------
UN 8-K 2.02 N'EST PAS TOUJOURS LE COMMUNIQUÉ
--------------------------------------------------------------------------
Les 2.02 non appariés sont servis à part, dans `other_item_202`, comme des
documents datés de plus — jamais comme le communiqué. Mesuré en 13-1 §5.2 :
EOG en dépose un vers le 10 du premier mois de chaque trimestre (**7 sur 7
sans `9.01`, donc sans pièce**, une mise à jour de prévision dans le corps du
8-K) ; ARDX deux en janvier (`2.02,8.01,9.01`, un chiffre d'affaires non
audité) ; TMDX un complément trois jours après son 10-K. `has_item_901` est
servi tel que l'index le porte : sans `9.01`, aucune pièce n'est jointe.

--------------------------------------------------------------------------
PAS DE 10-Q, PAS D'APPARIEMENT
--------------------------------------------------------------------------
Un déposant étranger (RIO : 52 `6-K`, 2 `20-F`) n'a aucun communiqué
identifiable dans l'index — **0 `6-K` sur 52** porte une rubrique (13-0, C3).
Il sort `profile: "foreign"` et `reports: []` avec la raison
`results_document_not_identifiable_in_index`, jamais un `6-K` pris au hasard.
"""

from __future__ import annotations

from typing import Any

#: Les rapports appariés : les formulaires d'ORIGINE. Un avenant `/A` porte une
#: partie III ou une correction, pas un nouveau trimestre (13-0 §2, protocole).
PERIODIC_FORMS = ("10-Q", "10-K")
FOREIGN_FORMS = frozenset({"20-F", "20-F/A", "40-F", "40-F/A", "6-K", "6-K/A"})
EARNINGS_ITEM = "2.02"
EXHIBIT_ITEM = "9.01"

#: Les rapports servis, du plus récent au plus ancien. Huit = deux exercices,
#: la fenêtre des deux Phases 0.
DEFAULT_LIMIT = 8

REASON_NOT_IN_INDEX = "results_document_not_identifiable_in_index"
REASON_NO_RELEASE_IN_WINDOW = "no_item_202_8k_between_period_end_and_report"


def _items(raw: Any) -> list[str]:
    return [s.strip() for s in (raw or "").split(",") if s.strip()]


def _rows(recent: dict[str, Any]) -> list[dict[str, Any]]:
    """Les colonnes parallèles de `filings.recent`, en lignes.

    `cik` n'existe que sur un index fusionné (deux CIK, `/filings`) : absent,
    il vaut `None` et la ligne est celle du CIK de la table SEC.
    """
    forms = recent.get("form") or []
    out = []
    for i, form in enumerate(forms):
        def col(name: str) -> Any:
            values = recent.get(name)
            return values[i] if values is not None and i < len(values) else None

        out.append({
            "form": form,
            "filing_date": col("filingDate"),
            "report_date": col("reportDate") or None,
            "accession_number": col("accessionNumber"),
            "items": _items(col("items")),
            "cik": col("cik"),
        })
    return out


def _release(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "form": row["form"],
        "filing_date": row["filing_date"],
        "accession_number": row["accession_number"],
        "cik": row["cik"],
        "items": row["items"],
        "has_item_901": EXHIBIT_ITEM in row["items"],
    }


def pair_reports(recent: dict[str, Any], limit: int = DEFAULT_LIMIT) -> dict[str, Any]:
    """Apparie les `limit` derniers rapports périodiques à leur 8-K 2.02.

    `recent` est le bloc `filings.recent` de `submissions`. Rend le profil du
    déposant, les rapports (le plus récent en tête) avec leur communiqué ou
    `null` et sa raison, et les 2.02 que la règle n'a appariés à rien, dans la
    même fenêtre de dates que les rapports servis.
    """
    rows = _rows(recent)
    reports = [r for r in rows if r["form"] in PERIODIC_FORMS]
    releases = [
        r for r in rows
        if r["form"].split("/")[0] == "8-K" and EARNINGS_ITEM in r["items"]
    ]
    if not reports:
        foreign = any(r["form"] in FOREIGN_FORMS for r in rows)
        return {
            "profile": "foreign" if foreign else "no_periodic_report",
            "reports": [],
            "other_item_202": [],
            "unavailable_reason": REASON_NOT_IN_INDEX,
        }

    reports.sort(key=lambda r: r["filing_date"], reverse=True)
    served = reports[:limit]
    used: set[str] = set()
    out_reports = []
    for rep in served:
        lo, hi = rep["report_date"], rep["filing_date"]
        cands = [k for k in releases if lo and lo <= k["filing_date"] <= hi]
        match = max(cands, key=lambda k: k["filing_date"]) if cands else None
        if match is not None:
            used.add(match["accession_number"])
        out_reports.append({
            "form": rep["form"],
            "report_date": lo,
            "filing_date": hi,
            "accession_number": rep["accession_number"],
            "cik": rep["cik"],
            "release": _release(match) if match is not None else None,
            "release_unavailable_reason": None if match is not None else REASON_NO_RELEASE_IN_WINDOW,
        })

    # Les 2.02 non appariés, bornés à la période que couvrent les rapports
    # servis : du début de la période du plus ancien au dépôt du plus récent.
    # Au-delà, un 2.02 ne serait « non apparié » que parce que son rapport
    # n'est pas servi.
    starts = [r["report_date"] for r in served if r["report_date"]]
    lo_all = min(starts) if starts else served[-1]["filing_date"]
    hi_all = served[0]["filing_date"]
    others = sorted(
        (
            _release(k) for k in releases
            if k["accession_number"] not in used and lo_all <= k["filing_date"] <= hi_all
        ),
        key=lambda k: k["filing_date"],
        reverse=True,
    )
    return {
        "profile": "domestic",
        "reports": out_reports,
        "other_item_202": others,
        "unavailable_reason": None,
    }
