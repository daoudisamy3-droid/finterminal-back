"""Résolution du CIK DÉCLARANT quand `company_tickers.json` pointe une entité vide.

Logique PURE, sans réseau : le service (`EDGARService`) apporte les deux
payloads companyfacts et les agrégats de l'index full-text, ce module tranche.

---------------------------------------------------------------------------
Le défaut
---------------------------------------------------------------------------

`company_tickers.json` fait correspondre un ticker à **UN** CIK. Une société
peut en avoir plusieurs — holding, véhicule de financement, entité successeur —
et la table n'en cite qu'un. Mesuré sur les 10 438 tickers de la table au
2026-09-19, croisés avec l'archive bulk : **534 tickers** se résolvent vers un
CIK qui dépose bien dans une taxonomie exploitable mais dont AUCUN fait ne
vient d'un rapport annuel. `XOM` en est l'exemple : CIK 2115436
« ExxonMobil Holdings Corp », 10-Q et POSASR seulement, pendant que vingt
exercices vivent sous le CIK 34088.

---------------------------------------------------------------------------
Pourquoi le rapprochement par NOM est refusé, et ce qui le remplace
---------------------------------------------------------------------------

Choisir un CIK différent de celui que la SEC publie dans sa propre table ne
produit pas une erreur : il produit **les comptes d'une AUTRE société**,
plausibles, sous le nom du ticker demandé. C'est la pire classe de défaut du
dépôt, et un rapprochement par proximité de nom ne l'attrape pas — il le
fabrique.

Mesuré, et c'est la mesure qui a dessiné la règle : l'index full-text de la SEC
attache le ticker exact à un autre CIK déposant un rapport annuel pour **23**
des 987 tickers des cas B et C. S'arrêter là aurait substitué, entre autres :

| ticker | CIK résolu | CIK « candidat » | ce que la substitution aurait servi |
|---|---|---|---|
| `GORO` | Goldgroup Mining | Gold Resource Corp | 27 ans des comptes du PRÉCÉDENT porteur du ticker |
| `OP` | OpenPayd Global | OceanPal Inc. | un armateur sous le nom d'un prestataire de paiement |
| `HYAC` | Haymaker V | Haymaker 4 | les comptes du SPAC précédent du même sponsor |
| `BRKH` | Burtech II | Blaize Holdings | la société issue de la fusion du SPAC précédent |
| `SHOT` | RMG ML Sports | BONK, INC. | 218 M$ d'actif contre 31 M$ — deux sociétés |

Un ticker est réattribué ; un index qui l'attache historiquement à deux CIK ne
dit pas lequel le porte AUJOURD'HUI. L'attachement de ticker est donc un
**candidat**, jamais une preuve.

**La preuve est numérique, et elle vient des comptes eux-mêmes.** Si les deux
CIK sont la même société, les faits XBRL qu'ils publient l'un et l'autre sur la
MÊME période, le MÊME concept et la MÊME unité portent la MÊME valeur. C'est
une contradiction vérifiable entre champs — le seul type d'écart que la
doctrine du dépôt autorise à trancher (cf. `/governance` et `/short-interest`).

Mesuré sur les 23 candidats (archive bulk du 2026-09-18) :

| ticker | points communs | identiques | contredits | montants > 1 M accordés |
|---|---|---|---|---|
| `CLBK` | 344 | **344** | **0** | 207 |
| `DMRC` | 155 | **155** | **0** | 82 |
| `XOM` | 138 | **138** | **0** | 111 |
| `NVRI` | 457 | 341 | **116** | 256 |
| `RNA` | 112 | 14 | **98** | 13 |
| `SHOT` | 35 | 0 | **35** | 0 |
| `BRKH` | 36 | 0 | **36** | 0 |
| 16 autres | **0** | 0 | 0 | 0 |

La séparation est nette et n'a demandé aucun seuil arbitraire : **100 % ou
rien**. `XOM` accorde `Assets` au 2025-12-31 à 448 980 M$ des deux côtés ;
`NVRI` les donne à 2 742 789 k$ d'un côté et 2 708 671 k$ de l'autre, et c'est
assez pour refuser. Trois tickers passent, vingt sont refusés, et le refus
nommé de la PR #115 reste la sortie par défaut des 531 autres.

---------------------------------------------------------------------------
La règle
---------------------------------------------------------------------------

Substitution acceptée si, et seulement si, les QUATRE conditions tiennent :

1. le CIK de la table ne rend AUCUNE série annuelle (gate de la PR #115) ;
2. l'index full-text de la SEC (`efts.sec.gov`, agrégat `entity_filter`,
   restreint aux formes 10-K/20-F/40-F) attache le ticker **EXACT** à des CIK
   autres que celui de la table — champ écrit par la SEC à côté du CIK, jamais
   une comparaison de noms ;
3. les faits XBRL des deux entités **ne se contredisent sur AUCUN** de leurs
   points communs, et s'accordent sur au moins `MIN_AGREEING_MONETARY_FACTS`
   montants supérieurs à `MONETARY_FLOOR` — un accord sur deux zéros ne prouve
   rien ;
4. **un seul** candidat passe (3). Deux candidats défendables, c'est une
   ambiguïté : on refuse.

Le plancher de montants est mesuré, pas choisi : les trois retenus sont à 82,
111 et 207 ; le meilleur des refusés est à 0. Dix laisse deux ordres de
grandeur de marge des deux côtés.

**La règle est structurellement inapplicable au cas B** (aucune taxonomie
exploitable sous le CIK résolu) : la preuve vit dans les faits du CIK résolu,
donc une entité sans faits ne peut pas être substituée. Ce n'est pas une
limite de commodité, c'est la même exigence lue à l'envers.

---------------------------------------------------------------------------
Les familles qui n'ont AUCUN fait à recouper : elles HÉRITENT
---------------------------------------------------------------------------

`/filings`, `/filings/search`, `/governance` et `/filing-alerts` lisent l'index
`submissions`, jamais un fait XBRL. Le recoupement ci-dessus ne s'y applique
pas ; elles ne peuvent donc que **réutiliser la décision prise par le chemin
XBRL**. C'est défendable — la preuve porte sur l'identité des deux entités, pas
sur la famille qui la consomme — mais ça doit être DIT : `provenance_merged`
sert `proof_inherited_from` et `proof_note`, et aucune famille ne prétend avoir
recoupé quoi que ce soit elle-même.

Trois propriétés à ne pas défaire, mesurées dans
`docs/phase0/cik-cinq-familles.md` :

1. **Le déclencheur est gratuit.** `index_carries_annual_report` se lit sur
   l'index que ces familles téléchargent de toute façon, et ne se déclenche sur
   **aucun** des 82 émetteurs normaux mesurés — `JPM` compris (26 190 dépôts,
   70 pages supplémentaires, **1** rapport annuel dans `recent`). C'est ce qui
   rend le coût réseau nul sur le chemin nominal. Ce n'est qu'un pré-filtre :
   les quatre conditions ci-dessus tranchent ensuite, condition (1) comprise.
2. **On FUSIONNE, on ne substitue pas.** Les deux index sont réels et aucun ne
   répond seul : le CIK de la table porte le `8-K12B` qui documente la
   réorganisation (et, sur `CLBK`, le dépôt le plus RÉCENT des deux côtés), le
   candidat porte trente ans de rapports annuels. Aucun des deux n'a l'histoire.
3. **Le CIK est porté par la LIGNE.** Mesuré : la même accession lue avec le
   CIK de l'en-tête rend un payload de gouvernance quasi vide en 0,4 s, chaque
   champ en `FilingNotFoundError` — rapide, plausible, silencieusement dégradé.
   L'en-tête reste celui de l'entité que le ticker désigne aujourd'hui : les
   deux CIK n'ont pas le même `ein`, donc aucun en-tête de synthèse ne serait
   défendable.
"""

from __future__ import annotations

import re
from typing import Any

# Formes de rapport annuel interrogées dans l'index full-text. Volontairement
# identique à `xbrl_facts.ANNUAL_REPORT_FORMS` moins les `/A` (l'index
# full-text filtre sur la forme RACINE, un `10-K/A` est indexé sous `10-K`).
ANNUAL_SEARCH_FORMS: tuple[str, ...] = ("10-K", "20-F", "40-F")

# Plafond de candidats examinés. Chaque candidat coûte un téléchargement de
# companyfacts (jusqu'à 7,5 Mo) : au-delà de trois, l'ambiguïté est de toute
# façon telle qu'aucune substitution ne serait défendable. Mesuré : aucun
# ticker de la population n'a nommé plus d'un candidat distinct.
MAX_CANDIDATES = 3

# Plancher de preuve. Cf. le tableau du docstring : 82 / 111 / 207 chez les
# retenus, 0 chez tous les refusés.
MIN_AGREEING_MONETARY_FACTS = 10
MONETARY_FLOOR = 1_000_000.0

# `display_names` de l'index full-text : "NOM  (TIC1, TIC2)  (CIK 0000034088)",
# avec DEUX espaces comme séparateur. Le bloc de tickers est absent pour un
# déposant sans titre coté (administrateurs, fonds).
_DISPLAY = re.compile(
    r"^(?P<name>.*?)\s{2}(?:\((?P<tickers>[^()]*)\)\s{2})?\(CIK (?P<cik>\d{10})\)$"
)

# Une unité companyfacts est un code devise à trois lettres pour un montant
# (`USD`, `EUR`, `JPY`), autre chose sinon (`shares`, `USD/shares`, `pure`).
_CURRENCY = re.compile(r"^[A-Z]{3}$")

# Étiquettes servies dans le payload — elles nomment la SOURCE du CIK, jamais
# une qualité de la donnée.
ORIGIN_TABLE = "company_tickers_json"
ORIGIN_SUBSTITUTED = "sec_entity_index_and_fact_crosscheck"
TICKER_ATTACHED_BY = "sec_edgar_full_text_search_entity_filter"
DECISION_DOC = "docs/cik-entite-vide.md"

# Décision et mesures des familles qui héritent (index `submissions`).
INHERITED_DECISION_DOC = "docs/cik-cinq-familles.md"
PROOF_INHERITED_FROM = "fundamentals_long_xbrl_fact_crosscheck"
PROOF_NOTE = (
    "Cette famille ne lit AUCUN fait XBRL : elle n'a rien recoupé elle-même. "
    "La preuve est le recoupement des faits XBRL des deux entités effectué "
    "pour /fundamentals/long, et elle porte sur l'identité des deux CIK, pas "
    "sur les dépôts servis ici."
)

# Formes de rapport annuel telles qu'elles apparaissent dans
# `submissions.filings.recent.form`. Volontairement identique à
# `xbrl_facts.ANNUAL_REPORT_FORMS` — même ensemble, lu sur l'index plutôt que
# sur les faits. Élargir cet ensemble élargirait le pré-filtre, donc le coût
# réseau : ne pas le faire sans remesurer le §7 de la Phase 0.
ANNUAL_REPORT_FORMS_IN_INDEX: frozenset[str] = frozenset(
    {"10-K", "10-KT", "20-F", "40-F"}
    | {f"{form}/A" for form in ("10-K", "10-KT", "20-F", "40-F")}
)

# Colonne ajoutée au bloc `recent` par la fusion : le CIK de CHAQUE ligne.
# C'est la seule, et c'est mesuré. Une colonne de NOMS d'entité par ligne était
# la version naturelle ; elle est **redondante** (deux valeurs répétées sur
# 1 027 lignes, déjà nommées dans `cik_source` et dans `MERGED_ENTITY_NAMES`) et
# elle coûtait 20 Ko — assez pour faire passer `/filings` de 197 590 à 217 367
# octets sur `XOM`, donc pour le faire REFUSER par le plafond de transport MCP
# de 200 Ko. Le CIK, lui, est irréductible : `select_proxy` construit le dépôt
# avec, et l'en-tête donnerait le mauvais.
ROW_CIK_COLUMN = "cik"

# Clé ajoutée à la RACINE de l'index fusionné : `{CIK: nom d'entité}`, deux
# entrées. Elle porte ce que la colonne par ligne aurait répété.
MERGED_ENTITY_NAMES = "cik_entity_names"


def index_carries_annual_report(submissions: Any) -> bool:
    """L'index `submissions` porte-t-il au moins un rapport annuel ?

    PRÉ-FILTRE GRATUIT, et rien de plus. Il décide seulement s'il vaut la peine
    de payer la décision de `resolve_reporting_cik` ; il ne remplace **jamais**
    la condition (1) de la règle, qui se lit sur les faits XBRL. Confondre les
    deux serait inventer une règle de substitution — précisément ce que ce
    chantier ne fait pas.

    Lu sur `recent` seulement : les pages supplémentaires ne sont pas
    téléchargées, et `recent` couvre au moins douze mois même chez les pires
    déposants (mesuré : `JPM` 26 190 dépôts, 70 pages, **1** rapport annuel
    dans `recent` — le pré-filtre reste muet). Faux positifs sur 82 émetteurs
    normaux mesurés : **zéro**.

    Vrai par DÉFAUT sur un index illisible : en cas de doute on ne cherche pas,
    donc on ne paie rien et on ne change rien.
    """
    if not isinstance(submissions, dict):
        return True
    filings = submissions.get("filings")
    recent = filings.get("recent") if isinstance(filings, dict) else None
    if not isinstance(recent, dict):
        return True
    forms = recent.get("form")
    if not isinstance(forms, list):
        return True
    return any(
        str(form).strip().upper() in ANNUAL_REPORT_FORMS_IN_INDEX for form in forms
    )


def _recent_block(submissions: Any) -> dict[str, list[Any]]:
    if not isinstance(submissions, dict):
        return {}
    filings = submissions.get("filings")
    recent = filings.get("recent") if isinstance(filings, dict) else None
    if not isinstance(recent, dict):
        return {}
    return {key: value for key, value in recent.items() if isinstance(value, list)}


def merge_submissions(
    mapped: dict[str, Any], candidate: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Union des deux index `recent`, dédupliquée, avec le CIK par LIGNE.

    Rend `(index fusionné, statistiques)`. Trois choix, tous mesurés :

    - **l'en-tête reste celui de `mapped`** — l'entité que le ticker désigne
      aujourd'hui. Fabriquer un en-tête de synthèse demanderait de choisir un
      `ein`, et les deux CIK n'ont pas le même : ce ne sont pas deux noms d'une
      même personne morale ;
    - **déduplication par `accessionNumber`**, la ligne de `mapped` gagnant.
      Mesuré : 2 accessions communes aux deux CIK sur `XOM`, 1 sur `DMRC`. Une
      concaténation servirait le même dépôt deux fois ;
    - **tri par date de dépôt décroissante**, départagé par accession
      décroissante. `recent` est trié ainsi chez la SEC, et `select_proxy`
      comme `extract_alerts` s'appuient sur cet ordre. Le départage rend la
      sortie déterministe là où deux dépôts partagent leur date.

    Les colonnes `cik` et `entityName` sont ajoutées au bloc : chaque ligne dit
    de quelle entité elle vient. Les pages supplémentaires des DEUX côtés sont
    conservées dans `files` — elles portent le CIK dans leur nom de fichier,
    donc elles restent résolvables.
    """
    block_mapped = _recent_block(mapped)
    block_candidate = _recent_block(candidate)
    columns = [key for key in block_mapped if key != ROW_CIK_COLUMN]
    for key in block_candidate:
        if key not in columns and key != ROW_CIK_COLUMN:
            columns.append(key)

    cik_mapped = str(mapped.get("cik") or "").zfill(10)
    cik_candidate = str(candidate.get("cik") or "").zfill(10)
    name_mapped = mapped.get("name")
    name_candidate = candidate.get("name")

    def rows(block: dict[str, list[Any]], cik: str) -> list[dict[str, Any]]:
        height = len(block.get("accessionNumber") or [])
        out: list[dict[str, Any]] = []
        for index in range(height):
            row: dict[str, Any] = {}
            for key in columns:
                values = block.get(key) or []
                row[key] = values[index] if index < len(values) else None
            row[ROW_CIK_COLUMN] = cik
            out.append(row)
        return out

    rows_mapped = rows(block_mapped, cik_mapped)
    rows_candidate = rows(block_candidate, cik_candidate)

    seen = {str(row.get("accessionNumber")) for row in rows_mapped}
    kept_candidate = [
        row for row in rows_candidate if str(row.get("accessionNumber")) not in seen
    ]
    dropped = len(rows_candidate) - len(kept_candidate)

    merged_rows = rows_mapped + kept_candidate
    merged_rows.sort(
        key=lambda row: (
            str(row.get("filingDate") or ""),
            str(row.get("accessionNumber") or ""),
        ),
        reverse=True,
    )

    out_columns = columns + [ROW_CIK_COLUMN]
    merged_block = {key: [row.get(key) for row in merged_rows] for key in out_columns}

    index = dict(mapped)
    index[MERGED_ENTITY_NAMES] = {
        cik_mapped: name_mapped,
        cik_candidate: name_candidate,
    }
    index["filings"] = {
        "recent": merged_block,
        "files": list((candidate.get("filings") or {}).get("files") or [])
        + list((mapped.get("filings") or {}).get("files") or []),
    }
    stats = {
        "rows_from_mapped_cik": len(rows_mapped),
        "rows_from_reporting_cik": len(kept_candidate),
        "rows_total": len(merged_rows),
        "duplicate_accessions_dropped": dropped,
    }
    return index, stats


def row_cik(recent: Any, accession: str) -> str | None:
    """CIK de la LIGNE qui porte cette accession, `None` si la colonne manque.

    Sans elle, `/governance` construirait le `Filing` du proxy avec le CIK de
    l'en-tête : mesuré, chaque champ sort en `FilingNotFoundError` et le payload
    revient quasi vide en 0,4 s, sans qu'aucune exception ne remonte.
    """
    if not isinstance(recent, dict):
        return None
    accessions = recent.get("accessionNumber")
    ciks = recent.get(ROW_CIK_COLUMN)
    if not isinstance(accessions, list) or not isinstance(ciks, list):
        return None
    for position, value in enumerate(accessions):
        if str(value).strip() == str(accession).strip() and position < len(ciks):
            return str(ciks[position] or "").zfill(10) or None
    return None


def parse_display_name(key: str) -> tuple[str | None, str | None, tuple[str, ...]]:
    """`"EXXON MOBIL CORP  (XOM)  (CIK 0000034088)"` → CIK, nom, tickers."""
    match = _DISPLAY.match(key or "")
    if match is None:
        return None, None, ()
    tickers = tuple(
        part.strip().upper()
        for part in (match.group("tickers") or "").split(",")
        if part.strip()
    )
    return match.group("cik"), (match.group("name") or "").strip() or None, tickers


def candidates_from_entity_filter(
    buckets: list[dict[str, Any]] | None,
    symbol: str,
    resolved_cik: str,
) -> list[dict[str, Any]]:
    """CIK que l'index full-text attache au ticker EXACT, hors CIK de la table.

    Dédupliqué par CIK : une même entité apparaît sous plusieurs `display_names`
    quand elle a changé de nom (`CBAK Energy Technology, Inc.` et
    `CHINA BAK BATTERY INC` sont le même 1117171). Les compter deux fois ferait
    passer un candidat unique pour une ambiguïté.
    """
    wanted = (symbol or "").upper()
    resolved = (resolved_cik or "").zfill(10)
    by_cik: dict[str, dict[str, Any]] = {}
    for bucket in buckets or []:
        cik, name, tickers = parse_display_name(str(bucket.get("key", "")))
        if cik is None or wanted not in tickers:
            continue
        if cik == resolved:
            continue
        entry = by_cik.setdefault(cik, {"cik": cik, "names": [], "documents": 0})
        if name and name not in entry["names"]:
            entry["names"].append(name)
        entry["documents"] += int(bucket.get("doc_count") or 0)
    return sorted(by_cik.values(), key=lambda e: -e["documents"])


def latest_fact_index(facts: dict[str, Any] | None) -> dict[tuple, float]:
    """`{(taxonomie, tag, unité, début, fin): valeur}`, `filed` le plus récent.

    Même déduplication INTRA-tag que `xbrl_facts` : un retraitement change la
    valeur d'un exercice déjà publié, et comparer deux dépôts d'âges différents
    fabriquerait une contradiction là où il n'y a qu'une révision.
    """
    latest: dict[tuple, tuple[float, str]] = {}
    for taxonomy, tags in ((facts or {}).get("facts") or {}).items():
        for tag, body in (tags or {}).items():
            for unit, rows in (((body or {}).get("units")) or {}).items():
                for row in rows or []:
                    value, end = row.get("val"), row.get("end")
                    if value is None or end is None:
                        continue
                    try:
                        numeric = float(value)
                    except (TypeError, ValueError):
                        continue
                    key = (taxonomy, tag, unit, row.get("start"), end)
                    filed = str(row.get("filed") or "")
                    previous = latest.get(key)
                    if previous is None or filed > previous[1]:
                        latest[key] = (numeric, filed)
    return {key: value for key, (value, _) in latest.items()}


def crosscheck(
    mapped: dict[tuple, float], candidate: dict[tuple, float]
) -> dict[str, Any]:
    """Les deux entités publient-elles les MÊMES comptes ?

    Zéro tolérance sur les contradictions : une seule valeur différente sur un
    même (concept, unité, période) dit que les deux CIK ne décrivent pas la
    même société — ou que l'un retraite ce que l'autre a publié, ce qui, pour
    servir une série, revient au même refus.
    """
    common = set(mapped) & set(candidate)
    contradicted = [key for key in common if mapped[key] != candidate[key]]
    agreeing = [key for key in common if mapped[key] == candidate[key]]
    monetary = [
        key
        for key in agreeing
        if _CURRENCY.match(key[2] or "") and abs(mapped[key]) > MONETARY_FLOOR
    ]
    return {
        "facts_compared": len(common),
        "facts_agreeing": len(agreeing),
        "facts_contradicted": len(contradicted),
        "monetary_facts_agreeing": len(monetary),
        "monetary_facts_required": MIN_AGREEING_MONETARY_FACTS,
        "passes": not contradicted and len(monetary) >= MIN_AGREEING_MONETARY_FACTS,
    }


def provenance_from_table(cik: str | None, entity_name: str | None) -> dict[str, Any]:
    """Provenance du cas NORMAL — dire d'où vient le CIK même quand il ne bouge pas.

    Un chiffre qui ne dit pas de quelle entité il provient est inutilisable, et
    « pas de substitution » est une information, pas une absence.
    """
    return {
        "cik": cik,
        "entity_name": entity_name,
        "origin": ORIGIN_TABLE,
        "substituted": False,
    }


def provenance_merged(
    mapped_cik: str | None,
    mapped_entity_name: str | None,
    resolution: dict[str, Any],
    stats: dict[str, Any],
) -> dict[str, Any]:
    """Provenance d'un index FUSIONNÉ — et elle dit d'où vient la preuve.

    `substituted` reste **false** : rien n'a été remplacé, un second index a
    été ajouté. Un `true` ici laisserait croire que les dépôts du CIK de la
    table ont disparu, alors qu'ils sont tous là et nommés ligne à ligne.

    `proof_inherited_from` est la clé de l'honnêteté du chantier : cette
    famille ne lit aucun fait XBRL, donc elle n'a rien prouvé. Elle réutilise la
    décision du chemin XBRL, et le payload le dit au lieu de laisser croire à un
    recoupement propre.
    """
    return {
        "cik": mapped_cik,
        "entity_name": mapped_entity_name,
        "origin": ORIGIN_TABLE,
        "substituted": False,
        "merged": True,
        "reporting_cik": resolution.get("cik"),
        "reporting_entity_name": resolution.get("entity_name"),
        "reporting_cik_origin": ORIGIN_SUBSTITUTED,
        "rows": dict(stats),
        "row_columns": [ROW_CIK_COLUMN],
        "entity_names_key": MERGED_ENTITY_NAMES,
        "proof_inherited_from": PROOF_INHERITED_FROM,
        "proof_note": PROOF_NOTE,
        "evidence": dict(resolution.get("evidence") or {}),
        "decision_doc": INHERITED_DECISION_DOC,
    }


def provenance_not_merged(
    cik: str | None, entity_name: str | None
) -> dict[str, Any]:
    """Provenance du cas normal, côté familles `submissions`.

    « Pas de fusion » est une information, pas une absence : sans ce bloc, un
    consommateur ne saurait pas distinguer un émetteur dont l'index est complet
    d'un émetteur dont on n'a pas cherché le second CIK.
    """
    return {
        **provenance_from_table(cik, entity_name),
        "merged": False,
        "decision_doc": INHERITED_DECISION_DOC,
    }


def provenance_substituted(
    candidate: dict[str, Any],
    mapped_cik: str | None,
    mapped_entity_name: str | None,
    mapped_forms_present: list[str] | None,
    evidence: dict[str, Any],
    candidates_named: int,
) -> dict[str, Any]:
    """Provenance du cas SUBSTITUÉ — le CIK servi, celui écarté, et la preuve."""
    return {
        "cik": candidate["cik"],
        "entity_name": candidate.get("entity_name") or (candidate["names"] or [None])[0],
        "origin": ORIGIN_SUBSTITUTED,
        "substituted": True,
        "mapped_cik": mapped_cik,
        "mapped_entity_name": mapped_entity_name,
        "mapped_forms_present": list(mapped_forms_present or []),
        "rule": (
            "Le CIK de company_tickers.json ne porte aucun fait de rapport "
            "annuel. L'index full-text de la SEC attache le ticker exact à un "
            "autre CIK qui en dépose, et les faits XBRL des deux entités ne se "
            "contredisent sur AUCUN de leurs points communs. Un rapprochement "
            "par proximité de nom n'entre pas dans la décision."
        ),
        "evidence": {
            "ticker_attached_by": TICKER_ATTACHED_BY,
            "annual_search_forms": list(ANNUAL_SEARCH_FORMS),
            "candidates_named": candidates_named,
            **{k: v for k, v in evidence.items() if k != "passes"},
        },
        "decision_doc": DECISION_DOC,
    }
