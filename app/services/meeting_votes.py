"""Résultats de vote en assemblée : le dernier 8-K, item 5.07 (R43-1).

Logique pure, sans réseau : la sélection du dépôt se fait dans l'index
`submissions` déjà lu par `/governance`, la lecture du document par
`app.services.edgar`, et ce module ne voit que du HTML.

Ce que la Phase 0 a tranché (`docs/phase0/votes-assemblee.md`, 15 titres) :

- les voix se lisent en TABLEAUX, chiffre par chiffre, telles que publiées :
  102 résultats lus sur 105 publiés, contrôle à la main identique ;
- une résolution écrite en PHRASES n'est pas servie (RS en écrit trois sur
  quatre : « The vote was 39,282,052 for; … ») : `tables_only` le dit, au lieu
  de laisser croire que la liste est entière ;
- aucun « adopté » ni « rejeté » : le document le dit, ce bloc ne le recopie
  pas, et aucun seuil n'est appliqué.

Ce que les tests de R43-1 ont tranché, sur les douze documents figés
(`tests/fixtures/meeting_votes/documents.json.gz`) :

- **le libellé d'un tableau sans libellé** (26 résultats sur 102) se reprend
  dans le texte qui le précède, mais ce texte porte presque toujours l'issue
  (« … was ratified by the following vote », « The shareholders approved … »).
  On ne garde que ce qui NOMME la résolution : le sujet d'une phrase passive,
  coupé avant « was ratified » (KEX, EOG), ou un intitulé sans verbe d'issue
  (JNJ, PSX, CRWD). Une phrase active (« The shareholders approved … », TMDX)
  ne nomme rien sans juger : libellé `null` ;
- **la ligne de liste d'un scrutin disputé** (« Company's Nominees »,
  « Elliott's Nominees », PSX 2025) devient le `group` des lignes qui suivent ;
- **« Voted Three Year »** au singulier est un vote de fréquence.
"""

from __future__ import annotations

import re
import warnings
from typing import Any

from app.services import cik_resolution

ITEM = "5.07"
FORMS = ("8-K", "8-K/A")
FOREIGN_FORMS = ("20-F", "20-F/A", "40-F", "40-F/A", "6-K", "6-K/A")

# Plafonds de sortie. Le pire de la Phase 0 est DIS : 16 résultats, 3 023
# octets ; une seule fréquence par assemblée (ARDX). Ils bornent un émetteur
# jamais lu, sans mordre sur aucun du panel, et fixent la borne haute du bloc
# que `ticker_governance` déclare (`test_the_block_upper_bound`).
MAX_RESULTS = 25
MAX_FREQUENCY_ROWS = 3
LABEL_MAX_CHARS = 160
GROUP_MAX_CHARS = 60

REASON_NO_8K = "no_8k_filed"
REASON_NO_ITEM = "no_item_507_8k_filed"
REASON_NOT_IN_RECENT = "no_item_507_8k_in_recent_index"
REASON_NO_DOCUMENT = "no_primary_document_in_index"
REASON_NO_TABLE = "no_vote_table_in_document"
REASON_SOURCE = "source_unavailable"
REASON_UNREADABLE = "document_unreadable"

# Une lecture qui tient au DOCUMENT se cache ; une panne de la SEC non.
CACHEABLE_REASONS = (None, REASON_NO_TABLE)

NOTE = (
    "Résultats lus dans les tableaux du dernier 8-K (item 5.07), tels que "
    "publiés. Une résolution dont les voix sont écrites en phrases n'est pas "
    "servie. Aucune issue (adoptée, rejetée) n'est déduite ni recopiée ; un "
    "pourcentage n'est servi que s'il est publié."
)

_NULL_CELLS = {"n/a", "na", "none", "*", "**", "?", "not applicable", "​"}
# D214 : « -- » (UNF), « —— » (SBUX), un trait combinant seul (GNL).
_DASHES = re.compile(r"^[-–—\u2e3a\u2e3b\u0336]+$")
# « -0- » (SCI, CVBF) est un zéro publié, pas une absence.
_DASHED_ZERO = re.compile(r"^[-–—]\s*0\s*[-–—]$")
_SEVERAL_NUMBERS = re.compile(r"^\d[\d,]*(?:\s+\d[\d,]*)+$")
# Un chiffre d'abord : « , » seul dans une cellule (HOPE, page de garde) n'est
# pas un nombre, et `int("")` ferait perdre tout le document.
_NUMBER = re.compile(r"^\(?\$?\s*(\d[\d,]*(?:\.\d+)?)\s*\)?\*{0,2}$")
_PERCENT = re.compile(r"^\(?(\d*\.?\d+)\s*%\s*\)?$")
# « 180,121,816 (96.25% of the votes cast) » (APD, CP) : deux valeurs, une case.
_VOTES_AND_PERCENT = re.compile(r"^(\d[\d,]*(?:\.\d+)?)\s*\((\d+(?:\.\d+)?)\s*%[^)]*\)?$")
# Gel R43-0, RS : l'en-tête du libellé est « Nominee for director ». Lu comme
# une colonne `for`, il décalait les neuf lignes d'un cran (C3 rendu 89/98).
_LABEL_HEADER = re.compile(r"nominee|director|proposal|name|matter", re.I)
# D214 : « Shares Voted For Proposal » (DE), « Total Votes For Each Director » (DTE).
_VOTED_FOR = re.compile(r"\b(?:votes?|voted|shares)\s+(?:cast\s+)?for\b", re.I)
# « Ratification of … LLP for 2026 » (SYF) n'est pas la colonne « For ».
_FOR_MAX_CHARS = 40
_NAME_MIN_CHARS = 25
_NON_VOTES = re.compile(r"broker|\bnon\s*-?\s*votes?\b|\bbnv\b", re.I)
# Des colonnes chiffrées qui ne sont pas une sorte de voix : elles gardent leur
# place, sans être servies (MRVL, SYY, CPRI, LIF, SPXC).
_EXTRA_COLUMN = re.compile(
    r"^(?:uncast|total(?: votes| shares)?(?: cast| voted)?|votes cast|"
    r"(?:number of )?shares voted|term expir\w+(?:\s*\(.*\))?)\s*\*?$",
    re.I,
)
# Une unité ou un mot de mise en page, jamais le nom d'une résolution.
_UNIT = re.compile(
    r"^(?:(?:total )?(?:number of )?(?:votes|shares|units)(?: voted| cast)?|number|"
    r"vote results?|results?|(?:proposal|item|matter)s?(?: no\.?| number)?)\s*[*:.]*$",
    re.I,
)
_OUTCOME_CELL = re.compile(
    r"^(?:not |re-?)?(?:elected|approved|ratified|adopted|passed|carried|rejected|defeated|failed)\.?$",
    re.I,
)
# « (2) » ou « 2. » devant le libellé (D212, HIW) : un rang, pas des voix.
_ROW_NUMBER = re.compile(r"^\(?\d{1,2}[.)]?$")
# Un pourcentage d'une autre sorte de voix, ou de toutes les actions émises (ESE).
_OTHER_PERCENT = re.compile(r"against|withh|abst|outstanding", re.I)
_ZERO_WIDTH = "\u200b"
_UNSERVED = "unserved"
_VOTE_KINDS = ("for", "against", "withheld", "abstain", "broker_non_votes")
_FREQUENCY_KINDS = ("one_year", "two_years", "three_years", "abstain", "broker_non_votes")

_BLOCK_TAGS = ("p", "div", "td", "th", "li", "h1", "h2", "h3", "h4", "h5", "h6")
# Combien de blocs de texte on remonte au plus avant un tableau sans libellé.
_BLOCKS_BACK = 3
_PASSIVE_OUTCOME = re.compile(
    r",?\s+(?:was|were)\s+(?:duly\s+)?(?:not\s+)?"
    r"(?:approved|ratified|elected|re-elected|adopted|rejected|defeated)\b",
    re.I,
)
_ACTIVE_OUTCOME = re.compile(
    r"\b(?:approved|ratified|elected|adopted|rejected|defeated|did not approve|"
    r"not approved|failed|passed|received|accepted|"
    # D214, ORLY, ORI : « The shareholders voted to approve … ».
    r"voted\s+(?:to|for|against|in favou?r))\b",
    re.I,
)


_NUMBERED = re.compile(r"\W*(?:\d|proposal|item|matter|agenda)", re.I)
_VOTED_ON = re.compile(
    r"\bvoted\s*,?\s+(?:to\s+(?:approve|ratify|adopt)(?:\s+and\s+adopt)?|for|against|"
    r"in favou?r of(?:\s+(?:approving|ratifying))?)\b",
    re.I,
)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def _label_text(text: str) -> str:
    """Libellé affichable : apostrophes droites, coupé à `LABEL_MAX_CHARS`."""
    text = text.replace("’", "'").replace("‘", "'").replace("\x92", "'")
    text = text.replace("“", '"').replace("”", '"')
    return text[:LABEL_MAX_CHARS]


# --------------------------------------------------------------- l'index


def select_filing(submissions: Any) -> tuple[dict[str, Any] | None, str | None]:
    """Le dernier 8-K (ou 8-K/A) dont la colonne `items` porte 5.07.

    Rend `(sélection, None)` ou `(None, raison)`. Trois absences distinctes,
    parce qu'elles ne disent pas la même chose : aucun 8-K du tout (émetteur
    étranger, C6 : TTAM, RIO, NVO, VOXR), des 8-K mais aucun 5.07 dans un index
    entier, ou aucun 5.07 dans `recent` alors que l'index déborde sur des pages
    que `/governance` ne lit pas — là, on ne sait pas.
    """
    filings = submissions.get("filings") if isinstance(submissions, dict) else None
    recent = filings.get("recent") if isinstance(filings, dict) else None
    if not isinstance(recent, dict):
        return None, REASON_SOURCE

    def col(name: str) -> list[Any]:
        values = recent.get(name)
        return values if isinstance(values, list) else []

    forms, dates, accessions = col("form"), col("filingDate"), col("accessionNumber")
    items, documents = col("items"), col("primaryDocument")
    any_8k = False
    # `recent` est trié du plus récent au plus ancien (index fusionné compris).
    for i, form in enumerate(forms):
        if str(form).strip().upper() not in FORMS:
            continue
        any_8k = True
        row_items = [s.strip() for s in str(items[i] if i < len(items) else "").split(",")]
        if ITEM not in row_items:
            continue
        accession = str(accessions[i]).strip() if i < len(accessions) else ""
        document = str(documents[i] or "").strip() if i < len(documents) else ""
        line_cik = cik_resolution.row_cik(recent, accession)
        cik = int(str(line_cik if line_cik is not None else submissions.get("cik") or 0))
        if not accession or not document or cik <= 0:
            return None, REASON_NO_DOCUMENT
        plain = accession.replace("-", "")
        return {
            "form": str(form).strip().upper(),
            "filing_date": str(dates[i]) if i < len(dates) else None,
            "accession_number": accession,
            "items": [s for s in row_items if s],
            "edgar_url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession}-index.html",
            "document_url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{plain}/{document}",
        }, None
    # Un émetteur étranger (20-F, 40-F, 6-K) ne dépose pas de 8-K : c'est un
    # fait, même quand son index déborde (RIO : 0 sur 1 001 dépôts, R43-0 C6).
    foreign = any(str(f).strip().upper() in FOREIGN_FORMS for f in forms)
    if not any_8k and foreign:
        return None, REASON_NO_8K
    if filings.get("files"):
        return None, REASON_NOT_IN_RECENT
    return None, REASON_NO_ITEM if any_8k else REASON_NO_8K


# --------------------------------------------------------------- le document


def _kind(cell: str) -> str | None:
    h = cell.lower()
    # D212, KO : « % AGAINST » porte les deux mots. Lu « against », ses 4,24
    # remplaçaient les 135 974 332 voix de la colonne voisine.
    if "%" in h or "percent" in h:
        return "pct_published"
    if "withh" in h:
        return "withheld"
    if "against" in h:
        return "against"
    if "abstain" in h or "abstention" in h:
        return "abstain"
    if _NON_VOTES.search(h):
        return "broker_non_votes"
    if _VOTED_FOR.search(h):
        return "for"
    if _LABEL_HEADER.search(h) or len(h) > _FOR_MAX_CHARS:
        return None
    if re.search(r"\bfor\b", h):
        return "for"
    return None


def _frequency_kind(cell: str) -> str | None:
    h = cell.lower()
    # Gel R43-0, ARDX : « One Year » en toutes lettres ; PSX 2025 : « Voted
    # Three Year », au singulier.
    if re.search(r"\b(?:1|one)\s*years?\b", h):
        return "one_year"
    if re.search(r"\b(?:2|two)\s*years?\b", h):
        return "two_years"
    if re.search(r"\b(?:3|three)\s*years?\b", h):
        return "three_years"
    kind = _kind(cell)
    return kind if kind in ("abstain", "broker_non_votes") else None


def _value(cell: str) -> tuple[str, Any] | None:
    """('n', nombre), ('p', pourcentage), ('null', None) ; None si c'est du texte."""
    c = cell.strip()
    if not c or c.lower() in _NULL_CELLS or _DASHES.match(c):
        return ("null", None)
    if _DASHED_ZERO.match(c):
        return ("n", 0)
    m = _PERCENT.match(c)
    if m:
        return ("p", float(m.group(1)))
    m = _NUMBER.match(c)
    if m:
        s = m.group(1).replace(",", "")
        return ("n", float(s) if "." in s else int(s))
    return None


def _merge_percent_signs(cells: list[str]) -> list[str]:
    """`99.42` puis `%` dans deux cellules -> `99.42%` (EOG)."""
    out: list[str] = []
    for c in cells:
        if c == "%" and out:
            out[-1] = out[-1] + "%"
        else:
            out.append(c)
    return out


def _tidy(cells: list[str]) -> list[str]:
    """Une case par valeur : caractères invisibles ôtés du texte, une case qui
    n'a qu'eux réduite à `_ZERO_WIDTH`, voix et pourcentage séparés."""
    out: list[str] = []
    for c in cells:
        c = _clean(c.replace(_ZERO_WIDTH, " ")) or _ZERO_WIDTH
        both = _VOTES_AND_PERCENT.match(c)
        if both:
            out += [both.group(1), both.group(2) + "%"]
        elif c != ")":
            out.append(c)
    return out


def _heading(cells: list[str]) -> list[str]:
    return [c for c in _tidy(cells) if c != _ZERO_WIDTH]


def _is_frequency(header: list[str]) -> bool:
    kinds = {_frequency_kind(c) for c in header}
    return "one_year" in kinds and "three_years" in kinds


def _empty_result() -> dict[str, Any]:
    out: dict[str, Any] = {"label": None, "label_source": None, "group": None}
    out.update({k: None for k in _VOTE_KINDS})
    out["pct_published"] = None
    return out


def _share(values: list[tuple[str, Any]], title: list[str]) -> float | None:
    """Le pourcentage publié des voix pour, dans la ligne « For ».

    De plusieurs, la ligne de titre dit lequel porte sur les voix (NEO :
    « Outstanding % | Voted % ») ; sans elle, aucun n'est servi.
    """
    shares = [v[1] for v in values[1:] if v[0] == "p"]
    if len(title) == len(values) == len(shares) + 1:
        shares = [x for x, c in zip(shares, title[1:]) if not _OTHER_PERCENT.search(c)][:1]
    return shares[0] if len(shares) == 1 else None


def _block_results(block: dict[str, Any]) -> list[dict[str, Any]] | None:
    """Une résolution par bloc, ou une par colonne (PEGA : un candidat chacune)."""
    votes: dict[str, list[tuple[str, Any]]] = block["votes"]
    if len(votes) < 2 or "for" not in votes:
        return None
    title, label = block["title"], block["label"]
    width = len(votes["for"])
    if width > 1 and all(len(v) == width and all(x[0] != "p" for x in v) for v in votes.values()):
        if len(title) != width or any(_UNIT.match(c) or _kind(c) or _LABEL_HEADER.search(c) for c in title):
            return None
        out = []
        for i, name in enumerate(title):
            res = _empty_result()
            res["label"], res["label_source"] = _label_text(name), "table"
            res.update({k: v[i][1] for k, v in votes.items()})
            out.append(res)
        return out
    if any(v[0][0] == "p" or any(x[0] == "n" for x in v[1:]) for v in votes.values()):
        return None
    if label is None and title and (len(title) == 1 or len(title) == block["cells"]):
        # « Fred M. Diaz | shares voted | … » (VLO), « 2. The proposal to … » (PFE).
        label, title = title[0], title[1:]
    if label is not None and (
        _UNIT.match(label) or _kind(label) == "pct_published" or re.match(r"class\b", label, re.I)
    ):  # IMKTA : « Class A & B * » dit qui vote, pas sur quoi.
        label = None
    if label is not None and _ACTIVE_OUTCOME.search(label):
        label = _name_from(label)
    res = _empty_result()
    if label is not None:
        res["label"], res["label_source"] = _label_text(label), "table"
    res.update({k: v[0][1] for k, v in votes.items()})
    res["pct_published"] = _share(votes["for"], title) if block["pct"] is None else block["pct"]
    return None if res["for"] is None else [res]


def _transposed(rows: list[list[str]]) -> dict[str, Any] | None:
    """Gel R43-0, KEX : une ligne par sorte de voix, « For | 49,138,056 ».

    D212 : une ligne de titre peut précéder (ALK, « Number of Votes ») et des
    pourcentages suivre le nombre (KO, AMC). D214 : plusieurs résolutions
    s'empilent, séparées par une ligne de texte (PFE, VLO) ou par un nom devant
    la première sorte (DIOD), et le pourcentage peut tenir sa propre ligne (TGT,
    NWSA). Une sorte lue deux fois sans séparation : rien n'est servi.
    """
    blocks: list[dict[str, Any]] = []
    title: list[str] = []
    block: dict[str, Any] | None = None
    last = None
    for raw in rows:
        r = _merge_percent_signs(_heading(raw))
        if not r:
            continue
        if len(r) > 1 and _ROW_NUMBER.match(r[0]) and _value(r[1]) is None and _kind(r[1]) is None:
            r = r[1:]  # CVX : « (2) | The Board's proposal to … ».
        if len(r) == 2 and _value(r[0]) is not None and _kind(r[1]) in _VOTE_KINDS:
            r = r[::-1]  # BFH : « 34,147,196 | For ».
        name = None
        if len(r) > 2 and _value(r[0]) is None and _kind(r[0]) is None and _kind(r[1]) in _VOTE_KINDS:
            name, r = r[0], r[1:]
        kind = _kind(r[0])
        # VLO : « >50.0 % », la majorité requise, n'est pas un résultat.
        cells = [c for c in r[1:] if not _UNIT.match(c) and not c.startswith(">")]
        values = [_value(c) for c in cells]
        if kind in _VOTE_KINDS and values and None not in values:
            if block is None or name is not None:
                block = {"label": name, "title": [c for c in title if "required" not in c.lower()],
                         "cells": len(cells) + 1, "votes": {}, "pct": None}
                blocks.append(block)
                title = []
            if kind in block["votes"]:
                return None
            block["votes"][kind] = values
            last = kind
            continue
        shares = [v for v in map(_value, r) if v is not None]
        if block and len(shares) == 1 and shares[0][0] in "pn" and len(r) <= 2 and (
            len(r) == 1 and shares[0][0] == "p" or len(r) == 2 and kind == "pct_published"
        ):
            about = last if len(r) == 1 or r[0] == "%" else None if _OTHER_PERCENT.search(r[0]) else "for"
            if about == "for" and block["pct"] is None:
                block["pct"] = shares[0][1]
            continue
        if block and len(shares) == 1 and shares[0][1] == sum(v[0][1] or 0 for v in block["votes"].values()):
            continue  # SSB : une ligne de total, reconnue à sa somme.
        if shares:
            return None
        title, block = r, None
    results: list[dict[str, Any]] = []
    for b in blocks:
        read = _block_results(b)
        if read is None:
            return None
        results += read
    return {"kind": "votes", "results": results, "unaligned": 0} if results else None


def read_table(rows: list[list[str]]) -> dict[str, Any] | None:
    """Lecture du §3 de la Phase 0 ; None si ce n'est pas un tableau de votes."""
    flipped = _transposed(rows)
    if flipped:
        return flipped
    head = None
    for i, r in enumerate(rows):
        kinds = {_kind(c) for c in r}
        if _is_frequency(r) or ("for" in kinds and {"against", "withheld"} & kinds):
            head = i
            break
    if head is None:
        return None
    header = _heading(rows[head])
    if _is_frequency(header):
        cols = [k for k in (_frequency_kind(c) for c in header) if k]
        out = []
        for r in rows[head + 1:]:
            r = _heading(r)
            values = [_value(c) for c in r if _value(c) is not None]
            labels = [c for c in r if _value(c) is None]
            if len(values) != len(cols) or not any(v[0] == "n" for v in values):
                continue
            row: dict[str, Any] = {"label": _label_text(" ".join(labels)) if labels else None}
            row.update({k: None for k in _FREQUENCY_KINDS})
            for k, v in zip(cols, values):
                row[k] = v[1] if v[0] == "n" else None
            out.append(row)
        return {"kind": "frequency", "rows": out}

    cols, body = _columns(header), rows[head + 1:]
    above = _heading(rows[head - 1]) if head else []
    tiers = _second_tier(header, body[0]) if body else None
    if tiers:
        cols, body = tiers, body[1:]
    elif above and _kind(above[-1]) == "broker_non_votes" and "broker_non_votes" not in cols:
        # CDP : « Votes Cast | Broker Non-Votes » au-dessus de « For | Against | Abstain ».
        cols.append("broker_non_votes")
    elif not body and head == 1 and all(_value(c) for c in above):
        body = [rows[0]]  # IESC : les voix au-dessus de leur intitulé.
    results: list[dict[str, Any]] = []
    group = None
    unaligned = 0
    for r in body:
        cells = _merge_percent_signs(_tidy(r))
        if len(cells) > 1 and _ROW_NUMBER.match(cells[0]) and _value(cells[1]) is None:
            cells = cells[1:]
        values = [_value(c) for c in cells if _value(c) is not None]
        labels = [c for c in cells if _value(c) is None and not _OUTCOME_CELL.match(c)]
        if not any(v[0] in ("n", "p") for v in values):
            # PSX 2025 : « Company's Nominees », « Elliott's Nominees » — une
            # ligne sans nombre, d'une seule cellule, ouvre un groupe.
            if any(_SEVERAL_NUMBERS.match(c) for c in labels):
                unaligned += 1  # TR : deux candidats dans la même ligne.
            elif len(labels) == 1 and all(c == _ZERO_WIDTH for c in cells if c not in labels):
                group = _label_text(labels[0])[:GROUP_MAX_CHARS]
            continue
        if not labels and results and "pct_published" not in cols and all(v[0] != "n" for v in values):
            # BNY : sous les voix, la même résolution en pourcentages.
            if cols[0] == "for" and len(values) == len(cols) and values[0][0] == "p":
                results[-1]["pct_published"] = values[0][1]
            continue
        row = _align(cells, cols)
        if row is None:
            # Une ligne dont les nombres ne tombent pas sous leurs en-têtes ne
            # se range pas au hasard : comptée, pas servie (0 sur le panel).
            unaligned += 1
            continue
        res = _empty_result()
        label = " ".join(labels)
        if label and not _UNIT.match(label):
            res["label"], res["label_source"] = _label_text(label), "table"
        res["group"] = group
        res.update(row)
        if (tiers or "pct_published" not in cols) and not _is_share_of_votes(res):
            res["pct_published"] = None
        results.append(res)
    if len(results) == 1 and results[0]["label"] is None and len(header[0]) >= _NAME_MIN_CHARS:
        # SYF : « Ratification of Selection of KPMG LLP … | FOR | AGAINST ».
        name = None if _kind(header[0]) else _name_from(header[0])
        if name:
            results[0]["label"], results[0]["label_source"] = _label_text(name), "table"
    return {"kind": "votes", "results": results, "unaligned": unaligned}


def _align(cells: list[str], cols: list[str]) -> dict[str, Any] | None:
    """Les valeurs d'une ligne sous leurs colonnes, ou `None` si elles n'y tombent pas."""
    kept = [c for c in cells if c != _ZERO_WIDTH]
    values = [v for v in map(_value, kept) if v is not None]
    if len(values) == len(cols) + 1 and _ROW_NUMBER.match(kept[0]):
        kept, values = kept[1:], values[1:]  # SYBT : « 2 | 24,983,466 | … ».
    share = None
    if len(values) != len(cols) and "pct_published" not in cols:
        # ACN, CP, APD : des pourcentages entre les voix, sans colonne à eux.
        votes = [v for v in values if v[0] != "p"]
        if len(votes) == len(cols) and cols[0] == "for":
            after = values[1:]
            count = next((i for i, v in enumerate(after) if v[0] != "p"), len(after))
            share = after[0][1] if count == 1 and values[0][0] == "n" else None
        values = votes
    if len(values) < len(cols):
        # Un espacement ne tient la place d'une colonne vide qu'en fin de ligne.
        tail = len(cells) - len(kept)
        if tail == len(cols) - len(values) and all(c == _ZERO_WIDTH for c in cells[-tail:]):
            values = values + [("null", None)] * tail
    if len(values) != len(cols):
        return None
    out: dict[str, Any] = {"pct_published": share}
    for k, v in zip(cols, values):
        if k == "pct_published":
            # KO n'écrit le signe % que dans l'intitulé.
            out[k] = v[1] if v[0] == "p" or (v[0] == "n" and v[1] <= 100) else None
        elif k != _UNSERVED and v[0] == "n":
            out[k] = v[1]
    return out


def _is_share_of_votes(res: dict[str, Any]) -> bool:
    """Un pourcentage sans intitulé clair retombe-t-il sur les voix de sa ligne ?

    ULTA : « Percentage (3) », 69,77 %, porte sur toutes les actions émises, ce
    que seule une note de bas de page dit.
    """
    if res["pct_published"] is None or not res["for"]:
        return True
    cast = res["for"] + (res["against"] or 0) + (res["withheld"] or 0)
    bases = [cast, cast + (res["abstain"] or 0), cast + (res["abstain"] or 0) + (res["broker_non_votes"] or 0)]
    # WTM publie « 98% », sans décimale.
    return any(abs(100 * res["for"] / b - res["pct_published"]) <= 0.5 for b in bases)


def _second_tier(header: list[str], below: list[str]) -> list[str] | None:
    """SHOP, TGT, BPRE : « For | Against » au-dessus de « Shares | % | Shares | % ».

    Une case d'unité prend la sorte suivante du premier étage, une case qui
    nomme une sorte la garde. Une sorte du premier étage laissée sans colonne :
    `None`, l'intitulé se lit comme un seul étage.
    """
    below = _heading(below)
    if any(_value(c) for c in below) or not any(_UNIT.match(c) for c in below):
        return None
    upper = [k for k in map(_kind, header) if k]
    cols: list[str] = []
    last = None
    for cell in below:
        kind = _kind(cell)
        if kind == "pct_published":
            served = last == "for" and kind not in cols and not _OTHER_PERCENT.search(cell)
            cols.append(kind if served else _UNSERVED)
        elif kind:
            cols.append(kind)
        elif _UNIT.match(cell) and not _LABEL_HEADER.search(cell):
            if not upper:
                return None
            last = upper.pop(0)
            cols.append(last)
    named = [c for c in cols if c != _UNSERVED]
    return cols if set(upper) <= set(cols) and len(named) == len(set(named)) else None


def _columns(header: list[str]) -> list[str]:
    """La sorte de chaque colonne chiffrée, chacune une seule fois.

    Le pourcentage servi est le premier qui ne nomme ni une autre sorte de
    voix ni les actions émises (AXTI : « For | % | Withheld | % »). Les
    colonnes en trop gardent leur place, sans être servies.
    """
    cols: list[str] = []
    for cell in header:
        kind = _kind(cell)
        if kind is None:
            if _EXTRA_COLUMN.match(cell):
                cols.append(_UNSERVED)
            continue
        other = kind == "pct_published" and _OTHER_PERCENT.search(cell)
        cols.append(_UNSERVED if other or kind in cols else kind)
    return cols


def _looks_like_votes(rows: list[list[str]]) -> bool:
    """Un tableau qui nomme au moins deux sortes de voix et porte deux nombres."""
    cells = [c for r in rows for c in _tidy(r)]
    kinds = {_kind(c) for c in cells if len(c) <= _FOR_MAX_CHARS}
    numbers = sum((_value(c) or ("",))[0] == "n" for c in cells)
    return "for" in kinds and bool({"against", "withheld"} & kinds) and numbers >= 2


def _rows_of(table: Any) -> list[list[str]]:
    rows = []
    for tr in table.find_all("tr"):
        cells = [_clean(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
        cells = [c for c in cells if c]
        if cells:
            rows.append(cells)
    return rows


def _name_from(text: str) -> str | None:
    """Ce qui NOMME la résolution dans un bloc de texte, sans son issue."""
    passive = _PASSIVE_OUTCOME.search(text)
    if passive:
        subject = text[: passive.start()].strip(" ,;:")
        return subject if len(subject) >= 15 and not _ACTIVE_OUTCOME.search(subject) else None
    active = _ACTIVE_OUTCOME.search(text)
    if active:
        # AMG, ZS : « 2. Advisory Vote on … . The stockholders voted to … » : le
        # titre nomme, la phrase qui le suit juge.
        title = re.split(r"\.\s+(?:The|At)\b", text[: active.start()])[0]
        if title == text[: active.start()] or not _NUMBERED.match(title):
            return None
        text = title
    text = text.strip(" ,;:")
    # Un numéro seul (« 2. », la cellule de gauche d'une liste en tableau) ne
    # nomme rien.
    return text if len(text) >= 15 else None


def _voted_object(text: str) -> str | None:
    """PEP : « The shareholders voted against a shareholder proposal regarding … » :
    l'objet du vote, sans son sens."""
    m = _VOTED_ON.search(text)
    if not m:
        return None
    name = re.split(r"\.\s+(?:The|There)\b|,?\s+(?:as follows|(?:by|with) the following)\b", text[m.end():])[0]
    name = name.strip(" ,;:.")
    if len(name) < 15 or _ACTIVE_OUTCOME.search(name) or re.search(r"\bthis\b|\bfollow", name, re.I):
        return None
    return name


def _label_before(table: Any, vote_tables: set[int]) -> str | None:
    """Remonte au plus `_BLOCKS_BACK` blocs de texte avant `table`, sans
    franchir le tableau de votes précédent, et rend le premier qui nomme."""
    blocks: list[tuple[int, list[str]]] = []
    for s in table.find_all_previous(string=True):
        parent_table = s.find_parent("table")
        if parent_table is not None and id(parent_table) in vote_tables:
            break
        text = _clean(str(s))
        if not text:
            continue
        block = s.find_parent(_BLOCK_TAGS)
        key = id(block)
        if blocks and blocks[-1][0] == key:
            blocks[-1][1].insert(0, text)
            continue
        if len(blocks) == _BLOCKS_BACK:
            break
        blocks.append((key, [text]))
    texts = [" ".join(parts) for _, parts in blocks]
    for read in (_name_from, _voted_object):
        for text in texts:
            name = read(text)
            if name:
                return _label_text(name)
    return None


def parse_document(html: str) -> dict[str, Any]:
    """Les résultats et les votes de fréquence d'un 8-K 5.07, dans l'ordre."""
    from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning  # dépendance d'edgartools

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        soup = BeautifulSoup(html, "lxml")
    parsed: list[tuple[Any, dict[str, Any]]] = []
    not_read = 0
    for table in soup.find_all("table"):
        rows = _rows_of(table)
        read = read_table(rows)
        empty = not read or not (read.get("results") or read.get("rows") or read.get("unaligned"))
        if read:
            parsed.append((table, read))
        if empty and table.find("table") is None and _looks_like_votes(rows):
            not_read += 1
    vote_tables = {id(t) for t, _ in parsed}
    results: list[dict[str, Any]] = []
    frequency: list[dict[str, Any]] = []
    unaligned = 0
    for table, read in parsed:
        if read["kind"] == "frequency":
            label = _label_before(table, vote_tables)
            for row in read["rows"]:
                if row["label"] is None:
                    row["label"] = label
            frequency.extend(read["rows"])
            continue
        unaligned += read["unaligned"]
        unnamed = [r for r in read["results"] if r["label"] is None]
        if len(unnamed) == 1:  # un seul texte ne nomme pas plusieurs résolutions
            label = _label_before(table, vote_tables)
            if label is not None:
                unnamed[0]["label"], unnamed[0]["label_source"] = label, "text_before_table"
        results.extend(read["results"])
    return {"results": results, "frequency": frequency, "rows_not_read": unaligned,
            "tables_not_read": not_read}


def build_block(selection: dict[str, Any], parsed: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Le bloc `meeting_votes` et sa raison d'absence (aucun tableau lu)."""
    results = parsed["results"]
    block = {
        **selection,
        "tables_only": True,
        "results_total": len(results),
        "results": results[:MAX_RESULTS],
        "frequency": parsed["frequency"][:MAX_FREQUENCY_ROWS],
        "rows_not_read": parsed["rows_not_read"],
        "tables_not_read": parsed["tables_not_read"],
        "note": NOTE,
    }
    reason = None if results or parsed["frequency"] else REASON_NO_TABLE
    return block, reason
