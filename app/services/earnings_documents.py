"""Documents de résultats : quel 8-K porte le communiqué de quel rapport.

Logique PURE, aucun appel réseau. Le module reçoit l'index `submissions` déjà
téléchargé et caché par `/filings` (`EDGARService.get_submissions_resolved`) et
apparie chaque rapport périodique à son communiqué de résultats (13-2a). La
lecture du TEXTE (pièce de communiqué, MD&A) se fait dans `EDGARService`
(13-2b) ; ce module décide, sans réseau, de ce qui en est servi
(`document_payload`, en fin de fichier).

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
LE COMMUNIQUÉ PRÉCÈDE SOUVENT SON RAPPORT
--------------------------------------------------------------------------
Les 2.02 déposés après le rapport le plus récent sont servis à part, dans
`item_202_after_last_report`, et lisibles par `document=release`. Mesuré en
D88 (`docs/phase0/communique-sans-rapport.md`, huit déposants domestiques) :
le communiqué précède son rapport de 0 à 25 jours, et sur 61 2.02 déposés
après un rapport, 52 sont devenus le communiqué du suivant et 9 non (7 d'EOG
sans `9.01`, un TMDX et un ARDX avec). Rien ne permet donc de l'AFFIRMER
communiqué avant le rapport.

--------------------------------------------------------------------------
PAS DE 10-Q, PAS D'APPARIEMENT
--------------------------------------------------------------------------
Un déposant étranger (RIO : 52 `6-K`, 2 `20-F`) n'a aucun communiqué
identifiable dans l'index — **0 `6-K` sur 52** porte une rubrique (13-0, C3).
Il sort `profile: "foreign"` et `reports: []` avec la raison
`results_document_not_identifiable_in_index`, jamais un `6-K` pris au hasard.
"""

from __future__ import annotations

import json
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
            "item_202_after_last_report": [],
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
    # D88 : ce qui suit le rapport le plus récent attend encore le sien. Le
    # 8-K de TTAN du 2026-12-03 n'entrait dans aucune liste.
    after = sorted(
        (_release(k) for k in releases if k["filing_date"] > hi_all),
        key=lambda k: k["filing_date"],
        reverse=True,
    )
    return {
        "profile": "domestic",
        "reports": out_reports,
        "other_item_202": others,
        "item_202_after_last_report": after,
        "unavailable_reason": None,
    }


# --------------------------------------------------------------------------
# 13-2b — LE TEXTE D'UN DOCUMENT, UN PAR APPEL
# --------------------------------------------------------------------------
# La lecture elle-même (edgartools, réseau) vit dans `EDGARService` ; ce qui
# suit décide de ce qui est servi à partir de ce qu'elle rend, sans réseau.

#: Les deux documents lisibles d'un rapport : le communiqué (la pièce du 8-K
#: apparié) et le MD&A du rapport lui-même.
DOCUMENTS = ("release", "mdna")

#: K4 de 13-1 (`resultats-texte.md` §4) : un MD&A est « extrait » à 2 000
#: caractères au moins. En dessous, `edgartools` a rendu autre chose que la
#: section — mesuré sur TTAN et MPWR, `obj["Item 2"]` rend 766 et 1 043
#: caractères de la Partie II. Jamais de repli sur « Item 2 ».
MDNA_MIN_CHARS = 2_000

#: Le plafond du relais MCP (`app.mcp_server.PAYLOAD_LIMIT_BYTES`, recopié ici
#: pour ne pas importer le serveur MCP dans un module pur ; un test épingle
#: l'égalité). Au-delà, le relais refuse la réponse entière.
PAYLOAD_LIMIT_BYTES = 200 * 1024
#: Réserve pour l'enveloppe `{source, data, symbol, family}` de la route
#: (moins de 100 octets) : le texte se juge sur le payload servi, pas seul.
ENVELOPE_RESERVE_BYTES = 1_024

#: 13-2c (`docs/phase0/resultats-coupe.md`) : un texte au-dessus du plafond se
#: sert EN PARTIES, jamais amputé. Budget d'une partie en octets servis du
#: texte ; les 8 Ko restants couvrent le reste du payload (493 octets mesurés
#: sur EOG) et l'enveloppe. Mesuré sur les 8 communiqués d'EOG : 2 parties, 3
#: pour le 10-K du 2026-02-24 (370 014 octets), chaque partie entre 17 789 et
#: 192 721 octets, 9 coupes sur 9 à une ligne vide, aucune perte (SHA-256).
#: La prose seule ne les sauvait pas : leurs tableaux sont des colonnes
#: alignées par des espaces, et même sans les espaces de fin de ligne (20 %
#: du poids), 5 communiqués sur 8 restent au-dessus.
PART_BUDGET_BYTES = 192 * 1024

REASON_NO_RELEASE_EXHIBIT = "no_press_release_exhibit"
REASON_MDNA_NOT_EXTRACTED = "mdna_not_extracted"
REASON_EXCEEDS_PAYLOAD_LIMIT = "exceeds_payload_limit"
REASON_DOCUMENT_UNREADABLE = "document_unreadable"
#: Une partie demandée au-delà de la dernière : la route en fait un 404.
REASON_PART_OUT_OF_RANGE = "part_out_of_range"

#: Les raisons qui tiennent au DOCUMENT et ne changeront pas à la relecture :
#: elles se cachent. `document_unreadable` (une exception d'`edgartools`) non.
CACHEABLE_REASONS = frozenset({
    None,
    REASON_NO_RELEASE_IN_WINDOW,
    REASON_NO_RELEASE_EXHIBIT,
    REASON_MDNA_NOT_EXTRACTED,
    REASON_EXCEEDS_PAYLOAD_LIMIT,
})


def served_bytes(value: Any) -> int:
    """Octets au format SERVI : JSON compact, UTF-8 (doctrine, lot 10a-3)."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _line_bytes(line: str) -> int:
    """Octets servis d'un fragment DANS une chaîne JSON (sans les guillemets)."""
    return served_bytes(line) - 2


def _split_line(line: str, budget: int) -> list[str]:
    """Une ligne qui dépasse seule le budget, coupée au caractère (jamais vu
    sur EOG, où la plus longue ligne fait 1 754 caractères)."""
    out, start, size = [], 0, 2
    for i, ch in enumerate(line):
        add = _line_bytes(ch)
        if size + add > budget and i > start:
            out.append(line[start:i])
            start, size = i, 2
        size += add
    out.append(line[start:])
    return out


def split_parts(text: str, budget: int = PART_BUDGET_BYTES) -> list[str]:
    """Le texte en parties de `budget` octets servis au plus, sans perte.

    La règle de 13-2c, écrite avant lecture : une partie se clôt à la DERNIÈRE
    ligne vide qui tient, si la partie pèse alors au moins la moitié du
    budget ; sinon à la dernière fin de ligne qui tient. Chaque partie sauf la
    dernière finit par son `\\n` : `"".join(parts) == text`, toujours. Un
    texte qui tient sort en une seule partie, lui-même.
    """
    lines = text.split("\n")
    n = len(lines)
    parts: list[str] = []
    start = 0
    while start < n:
        size, end, last_fit, last_blank = 2, start, None, None
        while end < n:
            add = _line_bytes(lines[end]) + (2 if end < n - 1 else 0)
            if size + add > budget:
                break
            size += add
            end += 1
            last_fit = end
            if not lines[end - 1].strip() and size >= budget // 2:
                last_blank = end
        if end == n:
            parts.append("\n".join(lines[start:]))
            break
        if last_fit is None:
            parts.extend(_split_line(lines[start] + "\n", budget))
            start += 1
            continue
        stop = last_blank or last_fit
        parts.append("\n".join(lines[start:stop]) + "\n")
        start = stop
    return parts


def find_report(pairs: dict[str, Any], accession: str) -> dict[str, Any] | None:
    """Le rapport SERVI par `pair_reports` qui porte cette accession, ou None.

    Seuls les rapports servis se lisent : une accession hors de la liste (un
    8-K, un rapport plus ancien que les huit) n'est pas un rapport apparié.
    """
    wanted = (accession or "").strip()
    for rep in pairs.get("reports") or []:
        if rep.get("accession_number") == wanted:
            return rep
    return None


def find_pending_release(pairs: dict[str, Any], accession: str) -> dict[str, Any] | None:
    """Un 2.02 d'après le dernier rapport, sous la forme que lit `release`.

    Aucun rapport ne l'accompagne : `form` est absent, et `document_payload`
    en fait `report: null`. `accession_number` ne sert qu'à la clé de cache.
    """
    wanted = (accession or "").strip()
    for entry in pairs.get("item_202_after_last_report") or []:
        if entry.get("accession_number") == wanted:
            return {"accession_number": wanted, "release": entry}
    return None


def document_payload(
    report: dict[str, Any],
    document: str,
    *,
    source_document: dict[str, Any] | None,
    text: str | None,
    unavailable_reason: str | None = None,
    error_class: str | None = None,
    part: int = 1,
) -> dict[str, Any]:
    """Le payload d'une PARTIE d'un document lu, ou `null` et sa raison.

    `text` est ce que la lecture a rendu, tel quel. Deux refus se décident
    ici : un MD&A sous `MDNA_MIN_CHARS` (K4) et un communiqué vide. Le texte
    retenu est coupé par `split_parts` (13-2c) : `parts` dit combien il en a,
    `part` laquelle est servie — 1 sur 1 pour tout ce qui tient, 2 ou 3 pour
    les communiqués d'EOG. `chars` est celui du document ENTIER, servi aussi
    sur un refus : il dit ce qui a été trouvé. `exceeds_payload_limit` reste
    la garde d'une partie qui passerait encore le plafond.
    """
    chars = len(text) if text is not None else None
    if unavailable_reason is None:
        if document == "mdna" and (chars or 0) < MDNA_MIN_CHARS:
            unavailable_reason = REASON_MDNA_NOT_EXTRACTED
        elif document == "release" and not chars:
            unavailable_reason = REASON_NO_RELEASE_EXHIBIT
    parts = split_parts(text) if unavailable_reason is None and text is not None else None
    if parts is not None and not 1 <= part <= len(parts):
        unavailable_reason = REASON_PART_OUT_OF_RANGE
    payload = {
        "report": {
            k: report.get(k) for k in ("form", "report_date", "filing_date", "accession_number")
        } if report.get("form") else None,
        "document": document,
        "source_document": source_document,
        "text": parts[part - 1] if unavailable_reason is None and parts else None,
        "chars": chars,
        "part": part,
        "parts": len(parts) if parts is not None else None,
        "served_bytes": None,
        "unavailable_reason": unavailable_reason,
        "error_class": error_class,
    }
    if unavailable_reason is None:
        size = served_bytes(payload)
        if size > PAYLOAD_LIMIT_BYTES - ENVELOPE_RESERVE_BYTES:
            payload["text"] = None
            payload["unavailable_reason"] = REASON_EXCEEDS_PAYLOAD_LIMIT
        payload["served_bytes"] = size
    return payload
