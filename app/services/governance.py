"""Gouvernance : logique pure de mise en forme du proxy annuel (DEF 14A).

Ce module ne fait AUCUN appel réseau. Il reçoit des objets déjà lus par
`app.services.edgar` et rend des dictionnaires JSON-sérialisables, ce qui le
rend testable sur des fixtures réelles capturées sur EDGAR.

--------------------------------------------------------------------------
CE QUE CE MODULE NE SORT PAS, ET POURQUOI (mesuré sur 20 émetteurs)
--------------------------------------------------------------------------
Trois champs d'edgartools sont volontairement absents du payload. Ils ont
l'air disponibles ; ils ne le sont pas. Ne pas les re-proposer :

- `beneficial_ownership` — rempli sur 7/10 du panel, mais `percent_of_class`
  vaut **exactement 0,50 sur toutes les lignes `director_officer`** d'AAPL et
  de MSFT, et se mêle aux vraies valeurs chez NVDA, RDDT et PLTR. C'est
  l'astérisque « moins de 1 % » du proxy transformé en nombre. Rien ne
  distingue en bande un vrai 0,5 % d'un faux, donc rien n'est servable. Les
  vrais pourcentages de détention vivent dans `/ownership-filings` (13D/13G).

- `audit_fees` — 7/10 rendent un objet, mais **2/10 seulement** portent un
  montant, `auditor_name` est vide sur 6 des 7, et l'unité est ambiguë sans
  marqueur : KO rend 30 587 (des milliers), PLTR 6 611 090 (des dollars).
  Deux émetteurs exploitables et une unité indécidable ne font pas un champ.

- `named_executives` — 1/10 le remplit (AAPL, 26 lignes), et sur ces 26
  lignes `total_comp` et `actually_paid_comp` sont à `None`. Ce n'est pas un
  champ optionnel, c'est un champ vide. La rémunération par dirigeant vient
  de `summary_compensation_table`.

TODO — série pluriannuelle du pay ratio. Elle serait lisible (AAPL : 672 →
650 → 533 sur trois exercices, KO : 1799 → 1980 → 1739) mais chaque exercice
supplémentaire demande de parser un proxy de plus : mesuré, trois dépôts
coûtent 21,8 s sur AAPL, 20,7 s sur RIVN et 18,4 s sur KO, au plafond mural
ou au-dessus. Hors de portée d'un endpoint synchrone ; candidat à une tâche
de fond. En attendant, `pay_vs_performance` porte gratuitement la trajectoire
de rémunération du dirigeant sur toute la profondeur du dépôt.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any

from app.services import cik_resolution

# Seule forme retenue. Sur 20 émetteurs sondés, aucune autre n'apparaît :
# ni `DEFM14A` (proxy de fusion) ni `DEFR14A` (révision). `DEFA14A` existe
# bien (5 chez JPM, 3 chez BAC) mais ce sont des documents COMPLÉMENTAIRES —
# les parser rendrait un ProxyStatement quasi vide.
PROXY_FORM = "DEF 14A"

# Bornes de sortie. Le proxy est un document annuel : ces plafonds ne mordent
# sur aucun émetteur du panel (max observé : 13 lignes de rémunération chez
# MSFT, 12 administrateurs chez NVDA, 10 résolutions chez MSFT). Ils existent
# pour borner la réponse sur les ~7 700 émetteurs jamais testés.
MAX_COMPENSATION_ROWS = 60
MAX_DIRECTOR_ROWS = 60
MAX_PROPOSALS = 40

# Tolérance de recoupement entre `ceo_compensation` et `peo_total_comp`.
# Serrée : ce sont deux lectures du MÊME chiffre. JPM, le pire cas conforme du
# panel, diverge de 0,03 % (40 644 723 contre 40 632 724) — un arrondi de
# publication. Au-delà, ce n'est plus un arrondi.
CEO_COMP_TOLERANCE = 0.01

# Tolérance sur le recoupement `ratio ≈ ceo / median`. Lâche : le ratio est
# publié arrondi à l'entier, donc un écart de quelques dixièmes de pourcent
# est normal (AAPL : 532,6 recalculé contre 533 publié).
RATIO_TOLERANCE = 0.05

DISCLAIMER = (
    "Données extraites du dernier proxy annuel (DEF 14A) déposé à la SEC, "
    "telles que publiées par l'émetteur. Le pay ratio et la rémunération "
    "portent sur un seul exercice — celui du proxy ; la série pay-vs-performance "
    "porte sur les exercices que ce même dépôt couvre. Aucun retraitement, "
    "aucun classement, aucun avis."
)


def clean_text(value: Any) -> str | None:
    """Texte de proxy → texte affichable, ou None s'il ne reste rien.

    Les documents SEC sont truffés d'espaces insécables et d'apostrophes
    typographiques : edgartools rend littéralement `The\\xa0Vanguard\\xa0Group`
    et `Mr.\\xa0Huffman`. Un nbsp traverse JSON sans bruit et casse la coupure
    de ligne côté front ; une apostrophe U+2019 casse les comparaisons de
    chaînes. On normalise ici, une fois, plutôt que dans chaque composant.

    NFKC réduit aussi les ligatures et les variantes de largeur que certains
    déposants utilisent. La casse et la ponctuation utile sont préservées :
    ce n'est pas une clé de recherche, c'est un libellé.
    """
    if value is None:
        return None
    text = unicodedata.normalize("NFKC", str(value))
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    text = text.replace("–", "-").replace("—", "-")
    # NFKC transforme déjà U+00A0 en espace ordinaire ; les autres espaces
    # exotiques (U+2007, U+202F) y survivent parfois.
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def coerce_money(value: Any) -> float | None:
    """Montant monétaire : Decimal en interne, float en sortie JSON.

    Le zéro est **conservé**, contrairement à `ownership.coerce_disclosed`.
    Les deux règles sortent du même principe « null ≠ 0 », appliqué dans le
    bon sens à chaque fois : un détenteur de bloc à 0 % est un trou de
    parsing, mais un dirigeant à 0 $ de salaire est un fait courant (Jensen
    Huang, Steve Jobs) et l'écraser en `null` effacerait l'information.

    Le passage par `str` avant `Decimal` est obligatoire : edgartools rend des
    `numpy.float64`, et `Decimal(np.float64(1e11))` traîne la poussière
    binaire du float. `Decimal(str(...))` rend la valeur décimale imprimée.
    """
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not number.is_finite():
        return None
    return float(number)


def coerce_ratio(value: Any) -> float | int | None:
    """Ratio sans unité. Reste entier quand il l'est.

    Le pay ratio n'est pas un montant : lui appliquer `coerce_money` le
    sortirait en `533.0` alors que les 16 émetteurs du panel qui le publient
    le publient entier. Le flottant est conservé pour les rares déposants qui
    arrondissent au dixième — on ne force pas l'entier, on ne l'invente pas
    non plus.
    """
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not number.is_finite():
        return None
    return int(number) if number == number.to_integral_value() else float(number)


def coerce_int(value: Any) -> int | None:
    """Entier (exercice, numéro de résolution), None si illisible."""
    if value is None:
        return None
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, TypeError, ValueError):
        return None


def select_proxy(submissions: Any) -> dict[str, Any] | None:
    """Choisit le dernier DEF 14A dans l'index `submissions`, sans réseau.

    C'est le cœur de la performance de l'endpoint. `Company.get_filings(
    form="DEF 14A")` mesuré à froid coûte 10,8 s sur JPM et jusqu'à 39,6 s —
    au-dessus de tout plafond tenable, donc JPM ne se servirait jamais et son
    cache ne se peuplerait jamais (l'ornière de PR #24). Or `submissions`,
    déjà téléchargé et caché 24 h par `/filings`, porte l'accession qu'il
    nous faut : la sélection retombe à 0,10 s.

    Rend None si le bloc `recent` ne contient aucun proxy. Deux causes très
    différentes, que l'appelant distingue avec `has_extra_pages` :
    l'émetteur n'a jamais déposé de proxy, ou son proxy est sorti de la
    fenêtre glissante de 12 mois de `recent`.
    """
    if not isinstance(submissions, dict):
        return None
    filings = submissions.get("filings")
    recent = filings.get("recent") if isinstance(filings, dict) else None
    if not isinstance(recent, dict):
        return None

    forms = recent.get("form") or []
    dates = recent.get("filingDate") or []
    accessions = recent.get("accessionNumber") or []
    if not (len(forms) == len(dates) == len(accessions)):
        return None

    # `recent` est trié du plus récent au plus ancien : le premier gagne.
    for index, form in enumerate(forms):
        if str(form).strip().upper() != PROXY_FORM:
            continue
        accession = str(accessions[index]).strip()
        if not accession:
            continue
        # Le CIK est celui de la LIGNE quand l'index est fusionné, et ce n'est
        # pas un raffinement : mesuré, la même accession lue avec le CIK de
        # l'en-tête fait échouer CHAQUE champ en `FilingNotFoundError` et rend un
        # payload quasi vide en 0,4 s — rapide, plausible, silencieusement
        # dégradé, sans qu'aucune exception ne remonte. Cf.
        # `docs/phase0/cik-cinq-familles.md` §3.
        line_cik = cik_resolution.row_cik(recent, accession)
        entity = None
        if line_cik is not None:
            # Le nom vit à la RACINE de l'index fusionné, pas dans une colonne :
            # deux valeurs répétées sur un millier de lignes coûtaient 20 Ko et
            # faisaient refuser `/filings` au plafond MCP.
            names = submissions.get(cik_resolution.MERGED_ENTITY_NAMES)
            if isinstance(names, dict):
                entity = names.get(line_cik)
        return {
            "form": PROXY_FORM,
            "filed_date": str(dates[index]),
            "accession_number": accession,
            "cik": coerce_int(line_cik if line_cik is not None else submissions.get("cik")),
            "entity_name": clean_text(
                entity if entity is not None else submissions.get("name")
            ),
        }
    return None


def has_extra_pages(submissions: Any) -> bool:
    """Vrai si l'index déborde de `recent` sur des pages supplémentaires.

    Discrimine les deux causes d'un `select_proxy` à None. `recent` couvre une
    fenêtre glissante de 12 mois chez les gros déposants — JPM y tient 25 800
    dépôts sur 69 pages supplémentaires, et n'y garde qu'UN seul DEF 14A. Un
    proxy déposé en retard peut donc en sortir : c'est le seul cas qui
    justifie le repli coûteux par `get_filings`.

    À l'inverse, `ExxonMobil Holdings Corp` (CIK 2115436, sur lequel pointe
    désormais le ticker XOM) a 28 dépôts, zéro page supplémentaire et aucun
    proxy : une holding neuve qui n'en a pas encore déposé. Il n'y a rien à
    chercher plus loin, et le repli serait du gaspillage pur.
    """
    if not isinstance(submissions, dict):
        return False
    filings = submissions.get("filings")
    if not isinstance(filings, dict):
        return False
    return bool(filings.get("files"))


def edgar_index_url(cik: Any, accession: Any) -> str | None:
    """Lien vers la page d'index EDGAR du dépôt.

    Doit TOUJOURS aboutir : c'est le dernier recours du lecteur quand tout le
    reste du parsing a échoué. On vise la page d'index plutôt que le document
    lui-même — elle liste toutes les pièces et survit aux renommages.
    """
    cik_int = coerce_int(cik)
    accession_str = str(accession or "").strip()
    if cik_int is None or not accession_str:
        return None
    return (
        f"https://www.sec.gov/Archives/edgar/data/{cik_int}/"
        f"{accession_str}-index.html"
    )


def build_pay_ratio(
    ratio: Any,
    ceo_compensation: Any,
    median_employee_compensation: Any,
    peo_total_comp: Any,
) -> dict[str, Any]:
    """Bloc pay ratio, recoupé avant d'être servi.

    Mesuré sur 20 émetteurs : **4 rendent un couple de valeurs incohérent**.
    Un relais brut afficherait « rémunération du CEO de NVIDIA : 282 050 $ ».

    Deux recoupements, tous deux INTERNES et vérifiables :

    1. `ceo_compensation` contre `peo_total_comp`. Ce sont deux lectures du
       même chiffre, lues par deux chemins différents d'edgartools. Quand
       elles divergent, l'une est fausse et on ne sait pas laquelle : le
       champ sort à `null` avec sa raison. Tue NVDA (282 050 contre
       36 343 830 — le champ CEO contient en réalité la médiane des salariés)
       et CRWD (24 757 914 contre 247 579 143 — un facteur 10 exact).

    2. `ratio` contre `ceo / median`. Tue RDDT, dont le ratio publié de 3 ne
       recoupe pas ses propres composantes (11,3).

    On ne sert JAMAIS un chiffre qu'on sait probablement faux, même flanqué
    d'un avertissement : le lecteur retient le chiffre, pas l'astérisque.

    La limite est assumée : on ne flagge que des désaccords vérifiables, pas
    une impression d'absurdité. Si aucun champ n'en contredit un autre, la
    valeur sort telle qu'elle est déposée — y compris un `peo_total_comp` de
    442 (SMCI). Une heuristique d'invraisemblance supprimerait de la vraie
    donnée sur des émetteurs qu'on ne peut pas tester un par un.
    """
    ratio_value = coerce_ratio(ratio)
    ceo = coerce_money(ceo_compensation)
    median = coerce_money(median_employee_compensation)
    peo_total = coerce_money(peo_total_comp)

    degraded_reason: str | None = None
    if ceo is not None and peo_total is not None and peo_total != 0:
        if abs(ceo - peo_total) / abs(peo_total) > CEO_COMP_TOLERANCE:
            ceo = None
            degraded_reason = "ceo_comp_mismatch"

    # `consistent` reste None quand le calcul est impossible — un `false` par
    # défaut accuserait à tort les émetteurs qui ne publient pas de médiane
    # (4 sur les 16 du panel qui ont un ratio).
    consistent: bool | None = None
    if ratio_value and ceo is not None and median:
        consistent = (
            abs(ceo / median - ratio_value) / abs(ratio_value) <= RATIO_TOLERANCE
        )

    return {
        "ratio": ratio_value,
        "ceo_compensation": ceo,
        "median_employee_compensation": median,
        "consistent": consistent,
        "degraded_reason": degraded_reason,
    }


# Colonnes portées par le tableau `pay_vs_performance` d'edgartools.
_PVP_COLUMNS = (
    "peo_actually_paid_comp",
    "neo_avg_actually_paid_comp",
    "total_shareholder_return",
    "peer_group_tsr",
    "net_income",
    "company_selected_measure_value",
)

# Colonnes portées par le tableau `executive_compensation`, et par LUI SEUL.
# Les deux tableaux sont indexés sur le même `fiscal_year_end` mais ne se
# recouvrent pas : `pay_vs_performance` ne contient que les rémunérations
# « actually paid », jamais les totaux. Les chercher dans le mauvais tableau
# rendait `peo_total_comp` à `null` sur tous les exercices — et c'est
# précisément cette série qui remplace le pay ratio pluriannuel, hors budget
# à 18-22 s pour trois exercices.
_COMPENSATION_TOTALS = ("peo_total_comp", "neo_avg_total_comp")


def build_pvp_years(records: Any, compensation_records: Any = None) -> list[dict[str, Any]]:
    """Séries pay-vs-performance, un élément par exercice.

    Le bloc le plus fiable de tout le chantier : rempli sur **19/19** des
    émetteurs du panel qui ont un proxy, et profond de 2 à 5 exercices depuis
    un SEUL dépôt. C'est lui qui donne gratuitement la trajectoire de
    rémunération du dirigeant.

    Les deux tableaux d'edgartools sont fusionnés sur `fiscal_year_end` :
    `pay_vs_performance` porte les rémunérations effectivement versées et les
    mesures de performance, `executive_compensation` porte les totaux. La
    jointure est faite ici plutôt que d'exposer deux blocs quasi identiques
    que le lecteur devrait recoller lui-même.

    La profondeur est celle du dépôt, jamais une profondeur imposée : 5 chez
    les émetteurs établis, 4 chez ALKT, 3 chez CAVA, 2 chez RDDT. Une colonne
    absente sort à `null`, pas à 0.
    """
    totals: dict[str, dict[str, Any]] = {}
    for row in compensation_records or []:
        if not isinstance(row, dict):
            continue
        key = clean_text(row.get("fiscal_year_end"))
        if key:
            totals[key] = row

    if not records:
        return []
    years: list[dict[str, Any]] = []
    for row in records:
        if not isinstance(row, dict):
            continue
        end = clean_text(row.get("fiscal_year_end"))
        year: dict[str, Any] = {"fiscal_year_end": end}
        for column in _PVP_COLUMNS:
            year[column] = coerce_money(row.get(column))
        source = totals.get(end or "", {})
        for column in _COMPENSATION_TOTALS:
            year[column] = coerce_money(source.get(column))
        years.append(year)
    # Ordre chronologique : le tableau d'origine l'est déjà, mais rien ne le
    # garantit sur un émetteur non testé, et une série de valeurs à l'envers
    # se lit comme une tendance inversée.
    years.sort(key=lambda y: y["fiscal_year_end"] or "")
    return years


_COMPENSATION_COLUMNS = (
    "salary",
    "bonus",
    "stock_awards",
    "option_awards",
    "non_equity_incentive",
    "pension_change",
    "other_compensation",
    "total",
)

_DIRECTOR_COLUMNS = (
    "fees_earned",
    "stock_awards",
    "option_awards",
    "non_equity_incentive",
    "pension_change",
    "other_compensation",
    "total",
)


def _build_people_rows(
    records: Any, columns: tuple[str, ...], limit: int, with_title: bool
) -> tuple[list[dict[str, Any]], int]:
    """Lignes de rémunération nominatives. Rend (lignes, nb_sans_montant).

    Une ligne dont tous les montants sont nuls est **conservée** : le nom et
    la fonction sont eux-mêmes de l'information, et JPM produit exactement ce
    cas (6 lignes nominatives, colonnes monétaires vides). Elle est comptée
    à part pour que le front puisse la traiter comme dégradée plutôt que de
    l'afficher au même rang qu'une ligne complète.
    """
    if not records:
        return [], 0
    rows: list[dict[str, Any]] = []
    empty = 0
    for record in records[:limit]:
        if not isinstance(record, dict):
            continue
        name = clean_text(record.get("name"))
        if not name:
            continue
        row: dict[str, Any] = {"name": name}
        if with_title:
            row["title"] = clean_text(record.get("title"))
            row["year"] = coerce_int(record.get("year"))
        amounts = {column: coerce_money(record.get(column)) for column in columns}
        if all(value is None for value in amounts.values()):
            empty += 1
        row.update(amounts)
        rows.append(row)
    return rows, empty


def build_compensation_rows(records: Any) -> tuple[list[dict[str, Any]], int]:
    """Rémunération par dirigeant nommé (summary compensation table).

    Rempli sur 12/19 du panel. C'est la vraie source nominative : la
    profondeur va d'un exercice (AAPL, JPM, PLTR, RDDT) à trois (MSFT, ALKT).
    """
    return _build_people_rows(
        records, _COMPENSATION_COLUMNS, MAX_COMPENSATION_ROWS, with_title=True
    )


def build_director_rows(records: Any) -> tuple[list[dict[str, Any]], int]:
    """Rémunération des administrateurs.

    Rempli sur 6/10 du panel avec une donnée propre — d'où son entrée dans le
    périmètre, contre la première étude de faisabilité qui l'avait déclaré
    vide partout sur une mesure fausse.
    """
    return _build_people_rows(
        records, _DIRECTOR_COLUMNS, MAX_DIRECTOR_ROWS, with_title=False
    )


def build_proposals(proposals: Any) -> tuple[list[dict[str, Any]], int]:
    """Résolutions soumises au vote. Rend (lignes, nb_avec_recommandation).

    `board_recommendation` est relayé **par résolution**, jamais globalement :
    sa présence est erratique et ce n'est pas un défaut de parsing, c'est le
    document. Sept émetteurs du panel le portent sur 100 % de leurs
    résolutions ; AAPL sur 1 des 5, KO sur 3 des 7, ALKT sur aucune des 4.
    """
    if not proposals:
        return [], 0
    rows: list[dict[str, Any]] = []
    with_recommendation = 0
    for proposal in proposals[:MAX_PROPOSALS]:
        number = getattr(proposal, "number", None)
        description = clean_text(getattr(proposal, "description", None))
        if description is None and number is None:
            continue
        recommendation = clean_text(getattr(proposal, "board_recommendation", None))
        if recommendation:
            with_recommendation += 1
        rows.append(
            {
                # Le numéro sort en chaîne : les proxies numérotent aussi en
                # « 1A » / « 4b », et une colonne au type instable casse le
                # tri côté client.
                "number": None if number is None else str(number).strip(),
                "description": description,
                "proposal_type": clean_text(getattr(proposal, "proposal_type", None)),
                "board_recommendation": recommendation,
            }
        )
    return rows, with_recommendation


def build_payload(
    symbol: str,
    proxy: dict[str, Any] | None,
    pay_ratio: dict[str, Any] | None = None,
    pay_vs_performance: dict[str, Any] | None = None,
    compensation_rows: list[dict[str, Any]] | None = None,
    compensation_empty: int = 0,
    director_rows: list[dict[str, Any]] | None = None,
    director_empty: int = 0,
    proposals: list[dict[str, Any]] | None = None,
    proposals_with_recommendation: int = 0,
    parse_failed: int = 0,
    degraded_fields: list[str] | None = None,
    unavailable_reason: str | None = None,
) -> dict[str, Any]:
    """Assemble la réponse. Chaque bloc porte SA profondeur et SON null.

    Aucun bloc n'impose sa couverture aux autres : un émetteur peut avoir cinq
    exercices de pay-vs-performance, aucune table de rémunération nominative
    et aucun pay ratio (WMT, RIVN, DJT). Les trois régimes temporels du proxy
    — résolutions depuis ~2017, pay ratio depuis 2019, taxonomie `ecd` depuis
    2024 — interdisent toute profondeur commune.

    `proxy` à None n'est pas une erreur : une holding neuve n'a pas encore
    déposé de proxy (cas XOM). La réponse sort en 200 avec des blocs vides et
    des compteurs honnêtes, et `unavailable_reason` dit laquelle des deux
    causes s'applique.
    """
    compensation_rows = compensation_rows or []
    director_rows = director_rows or []
    proposals = proposals or []
    years = (pay_vs_performance or {}).get("years") or []

    return {
        "symbol": symbol.upper(),
        "source": "sec_edgar_def14a",
        "proxy": proxy,
        "pay_ratio": pay_ratio,
        "pay_vs_performance": pay_vs_performance,
        "executive_compensation": {
            "years": sorted({row["year"] for row in compensation_rows if row.get("year")}),
            "rows": compensation_rows,
        },
        "director_compensation": {"rows": director_rows},
        "voting_proposals": proposals,
        "coverage": {
            "pay_ratio": bool(pay_ratio and pay_ratio.get("ratio") is not None),
            "pay_vs_performance_years": len(years),
            "executive_compensation_rows": len(compensation_rows),
            "director_compensation_rows": len(director_rows),
            "voting_proposals": len(proposals),
            "proposals_with_recommendation": proposals_with_recommendation,
        },
        "counters": {
            "parse_failed": parse_failed,
            "rows_without_amounts": compensation_empty + director_empty,
            "degraded_fields": sorted(degraded_fields or []),
        },
        "unavailable_reason": unavailable_reason,
        "disclaimer": DISCLAIMER,
    }
