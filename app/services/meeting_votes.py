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

_NULL_CELLS = {"-", "—", "–", "n/a", "na", "*", "?", "​"}
# Un chiffre d'abord : « , » seul dans une cellule (HOPE, page de garde) n'est
# pas un nombre, et `int("")` ferait perdre tout le document.
_NUMBER = re.compile(r"^\(?\$?\s*(\d[\d,]*(?:\.\d+)?)\s*\)?$")
_PERCENT = re.compile(r"^(\d*\.?\d+)\s*%$")
# Gel R43-0, RS : l'en-tête du libellé est « Nominee for director ». Lu comme
# une colonne `for`, il décalait les neuf lignes d'un cran (C3 rendu 89/98).
_LABEL_HEADER = re.compile(r"nominee|director|proposal|name|matter", re.I)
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
    r"not approved|failed|passed|received)\b",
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
    if "broker" in h or "non-vote" in h:
        return "broker_non_votes"
    if _LABEL_HEADER.search(h):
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
    if not c or c.lower() in _NULL_CELLS:
        return ("null", None)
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


def _is_frequency(header: list[str]) -> bool:
    kinds = {_frequency_kind(c) for c in header}
    return "one_year" in kinds and "three_years" in kinds


def _empty_result() -> dict[str, Any]:
    out: dict[str, Any] = {"label": None, "label_source": None, "group": None}
    out.update({k: None for k in _VOTE_KINDS})
    out["pct_published"] = None
    return out


def _transposed(rows: list[list[str]]) -> dict[str, Any] | None:
    """Gel R43-0, KEX : une ligne par sorte de voix, « For | 49,138,056 ».

    D212 : une ligne de titre peut précéder (ALK, « Number of Votes ») et des
    pourcentages suivre le nombre (KO, AMC). De plusieurs, la ligne de titre
    dit lequel porte sur les voix (NEO : « Outstanding % | Voted % ») ; sans
    elle, aucun n'est servi. Une sorte lue deux fois (DIOD, PFE) est une
    seconde résolution : rien n'est servi.
    """
    rows = [_merge_percent_signs([c for c in r if c != _ZERO_WIDTH]) for r in rows]
    rows = [r for r in rows if r]
    title: list[str] = []
    if rows and all(_value(c) is None for c in rows[0]):
        title, rows = rows[0], rows[1:]
    res = _empty_result()
    seen: set[str] = set()
    for r in rows:
        kind = _kind(r[0])
        values = [_value(c) for c in r[1:]]
        if kind not in _VOTE_KINDS or kind in seen or not values or values[0] is None:
            return None
        if values[0][0] == "p" or any(v is None or v[0] == "n" for v in values[1:]):
            return None
        res[kind] = values[0][1]
        if kind == "for":
            shares = [v[1] for v in values[1:] if v[0] == "p"]
            if len(title) == len(values) == len(shares) + 1:
                shares = [x for x, c in zip(shares, title[1:]) if not _OTHER_PERCENT.search(c)][:1]
            res["pct_published"] = shares[0] if len(shares) == 1 else None
        seen.add(kind)
    if len(seen) < 2 or res["for"] is None:
        return None
    return {"kind": "votes", "results": [res], "unaligned": 0}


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
    header = rows[head]
    if _is_frequency(header):
        cols = [k for k in (_frequency_kind(c) for c in header) if k]
        out = []
        for r in rows[head + 1:]:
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

    cols = _columns(header)
    results: list[dict[str, Any]] = []
    group = None
    unaligned = 0
    for r in rows[head + 1:]:
        cells = _merge_percent_signs(r)
        if len(cells) > 1 and _ROW_NUMBER.match(cells[0]) and _value(cells[1]) is None:
            cells = cells[1:]
        values = [_value(c) for c in cells if _value(c) is not None]
        labels = [c for c in cells if _value(c) is None]
        if not any(v[0] in ("n", "p") for v in values):
            # PSX 2025 : « Company's Nominees », « Elliott's Nominees » — une
            # ligne sans nombre, d'une seule cellule, ouvre un groupe.
            if len(labels) == 1 and not values:
                group = _label_text(labels[0])[:GROUP_MAX_CHARS]
            continue
        if len(values) != len(cols):
            # Une ligne dont les nombres ne tombent pas sous leurs en-têtes ne
            # se range pas au hasard : comptée, pas servie (0 sur le panel).
            unaligned += 1
            continue
        res = _empty_result()
        if labels:
            res["label"], res["label_source"] = _label_text(" ".join(labels)), "table"
        res["group"] = group
        for k, v in zip(cols, values):
            if k == "pct_published":
                # KO n'écrit le signe % que dans l'intitulé.
                res[k] = v[1] if v[0] == "p" or (v[0] == "n" and v[1] <= 100) else None
            elif k != _UNSERVED and v[0] == "n":
                res[k] = v[1]
        results.append(res)
    return {"kind": "votes", "results": results, "unaligned": unaligned}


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
            continue
        other = kind == "pct_published" and _OTHER_PERCENT.search(cell)
        cols.append(_UNSERVED if other or kind in cols else kind)
    return cols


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
    if _ACTIVE_OUTCOME.search(text):
        return None
    text = text.strip(" ,;:")
    # Un numéro seul (« 2. », la cellule de gauche d'une liste en tableau) ne
    # nomme rien.
    return text if len(text) >= 15 else None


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
    for _, parts in blocks:
        name = _name_from(" ".join(parts))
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
    for table in soup.find_all("table"):
        read = read_table(_rows_of(table))
        if read:
            parsed.append((table, read))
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
        if any(r["label"] is None for r in read["results"]):
            label = _label_before(table, vote_tables)
            for r in read["results"]:
                if r["label"] is None and label is not None:
                    r["label"], r["label_source"] = label, "text_before_table"
        results.extend(read["results"])
    return {"results": results, "frequency": frequency, "rows_not_read": unaligned}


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
        "note": NOTE,
    }
    reason = None if results or parsed["frequency"] else REASON_NO_TABLE
    return block, reason
