"""Alertes de dépôt SEC : les événements qui comptent pour un porteur long.

Logique PURE, aucun appel réseau. Le module reçoit l'index `submissions` déjà
téléchargé et caché 24 h par `/filings` (`EDGARService.get_submissions`) et en
tire les dépôts qui signalent quelque chose à un porteur à 3-10 ans. Le
chantier coûte donc **zéro appel sortant supplémentaire dans le cas nominal** ;
c'est la contrainte qui a dessiné tout le reste.

--------------------------------------------------------------------------
CE QUE `submissions` CONTIENT VRAIMENT — mesuré, pas supposé
--------------------------------------------------------------------------
Le bloc `filings.recent` est un dictionnaire de 16 colonnes parallèles :
`accessionNumber`, `filingDate`, `reportDate`, `acceptanceDateTime`, `act`,
`form`, `fileNumber`, `filmNumber`, `items`, `core_type`, `size`, `isXBRL`,
`isInlineXBRL`, `isXBRLNumeric`, `primaryDocument`, `primaryDocDescription`.

**`items` EXISTE, et il est complet.** C'était le point à trancher avant tout
le reste : un 8-K ne vaut que par son item, et l'item est réputé ne vivre que
dans le document. Mesuré le 2026-09-18 sur 33 émetteurs et **3 631 8-K** —
d'AAPL à SunPower en passant par JPM, Core Scientific et Quantum —, **3 631
portent un `items` non vide, soit 100,00 %**. La colonne sort les items sous
forme de liste séparée par des virgules (`"2.02,9.01"`, `"5.02"`,
`"1.01,2.01,2.03,3.03,5.02,5.03,9.01"`), et elle est renseignée aussi bien sur
`8-K` que sur `8-K/A` et `8-K12B` (112 dépôts modificatifs mesurés).

Conséquence : **aucun item n'est deviné ici.** Un 8-K dont `items` est vide
n'est jamais servi comme alerte ; il est compté dans
`coverage.eight_k_without_items`, qui vaut 0 sur tout le panel. Le seul recours
serait d'ouvrir le document — **un appel réseau par dépôt**, soit 105 appels
pour la seule fenêtre 24 mois d'AAPL. Hors budget, et inutile puisque la
colonne répond.

Ce que `items` ne dit PAS, et qu'on ne prétend donc pas servir :

- **Le motif d'un `10-K/A`.** `primaryDocDescription` vaut « 10-K/A », « FORM
  10-K/A » ou « AMENDMENT TO ANNUAL REPORT » — mesuré sur 39 `10-K/A` et 21
  `10-Q/A` du panel, **il ne distingue jamais** un retraitement de comptes
  d'un simple ajout de la Partie III (rémunération des dirigeants, déposée par
  avenant quand le proxy sort tard). L'étiquette servie dit donc « rapport
  annuel modifié après publication », pas « retraitement » : le second mot
  serait vrai une fois sur deux. Le retraitement, lui, a son propre signal et
  il est explicite — l'item 4.02.
- **Le désaccord avec l'auditeur sortant** sur un item 4.01. Il vit dans
  l'Item 4.01(a)(1)(iv) du document, pas dans l'index. Le chercher coûterait
  un appel par dépôt ; il n'est pas servi, et la description le dit.

--------------------------------------------------------------------------
GRAVITÉ, JAMAIS VERDICT
--------------------------------------------------------------------------
Chaque alerte porte quatre choses : son **type**, sa **date de dépôt**, son
**lien EDGAR** et une **étiquette factuelle**. Rien d'autre. Pas de note, pas
de score, pas d'adjectif. Le vocabulaire est celui des insiders, du short
interest et du COT : « comptes déposés en retard » est un fait, « danger » est
un avis. `test_no_judgement_word_is_ever_served` verrouille l'absence de ces
mots dans le payload ET dans les libellés du module.

L'ordre de `ALERT_TYPES` est un ordre de LECTURE fixé à l'avance, identique
pour tous les émetteurs, et il porte sur des TYPES d'événement — jamais sur
l'émetteur. Il est servi tel quel dans `definitions` pour qu'un consommateur
sache dans quel ordre il lit, sans avoir à le déduire d'un chiffre qui
ressemblerait à une note.

--------------------------------------------------------------------------
L'ABSENCE D'ALERTE N'EST PAS UNE ABSENCE DE RISQUE
--------------------------------------------------------------------------
Et le payload le dit, parce que c'est le contresens naturel. Trois raisons
mesurées, toutes servies dans `coverage` :

1. **La fenêtre demandée n'est pas toujours celle qui a été examinée.** Chez
   les gros déposants, `recent` est une fenêtre glissante : mesuré sur JPM,
   26 173 dépôts couvrant **du 2025-09-18 au 2026-09-17, soit 12 mois**, avec
   70 pages supplémentaires et 140 993 dépôts derrière. Une demande à 24 mois
   n'examine donc que 12 mois de JPM. `index_covers_from`,
   `window_fully_covered` et `extra_pages_not_fetched` le disent ; aller
   chercher les pages coûterait 70 appels SEC, ce que ce chantier refuse.
2. **Tous les émetteurs ne déposent pas de 8-K.** RIO (déposant étranger,
   20-F) en a **zéro** sur 1 001 dépôts : il publie des 6-K, hors périmètre.
   Zéro alerte y signifie « rien de cette forme-là », pas « rien à signaler ».
3. **Le périmètre est fermé, par construction.** Les types sont listés dans
   `ALERT_TYPES`, et les rubriques 8-K écartées dans `EXCLUDED_ITEMS` avec leur
   motif : aucune rubrique du formulaire n'est tue (D89). Un émetteur peut
   aller très mal sans jamais en déposer une.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

# --------------------------------------------------------------------------
# Bornes
# --------------------------------------------------------------------------

# 24 mois : deux exercices complets, donc un retard de dépôt et son
# retraitement éventuel tiennent dans la même fenêtre. Mesuré sur le panel,
# c'est aussi la fenêtre où le volume reste lisible (45 alertes au pire,
# SunPower).
DEFAULT_MONTHS = 24
MIN_MONTHS = 1
# 120 mois = 10 ans, l'horizon haut du porteur visé. Au-delà, `recent` ne
# couvre de toute façon plus rien chez la plupart des émetteurs.
MAX_MONTHS = 120

# Bornage de sortie, appliqué APRÈS la fenêtre, et calé sur le plafond MCP.
# Mesuré : le bloc fixe (définitions, items écartés, avertissement) pèse
# 4,2 Ko et chaque alerte 356 octets au pire (l'étiquette la plus longue, un
# CIK à 10 chiffres). 400 alertes font donc **146 Ko dans l'enveloppe complète,
# sous les 200 Ko par construction** ; 500 en feraient 178, une marge de 22 Ko
# qu'un champ ajouté suffirait à manger. Le pire cas réel du panel est RIOT à
# 139 alertes sur 120 mois (50,1 Ko) — le plafond existe pour les ~7 700
# émetteurs jamais testés, pas pour le panel.
DEFAULT_LIMIT = 200
MAX_LIMIT = 400

# Cap dur de l'extraction, avant toute fenêtre. Le pire cas mesuré est
# MARA (263 8-K dans `recent`, 61 alertes sur toute la profondeur) ; 3 000
# borne un émetteur pathologique sans jamais mordre sur un réel.
MAX_ALERTS_EXTRACTED = 3000

# Un mois grégorien moyen. La fenêtre est une commodité d'appelant, pas une
# borne comptable : on ne fabrique pas un calendrier pour compter des mois.
_DAYS_PER_MONTH = 30.44

# --------------------------------------------------------------------------
# Le périmètre : chaque type est adossé à un champ de l'index
# --------------------------------------------------------------------------
#
# L'ordre est un ordre de LECTURE, fixé à l'avance et identique pour tous les
# émetteurs. Il porte sur des types d'événement, jamais sur un émetteur.

ALERT_TYPES: tuple[dict[str, str], ...] = (
    {
        "type": "accounts_declared_unreliable",
        "label": "comptes publiés déclarés non utilisables par l'émetteur",
        "matched_on": "8-K item 4.02",
        "reference": "Item 4.02 — Non-Reliance on Previously Issued Financial "
        "Statements or a Related Audit Report or Completed Interim Review",
    },
    {
        "type": "late_financial_report",
        "label": "comptes déposés en retard (avis de dépassement du délai)",
        "matched_on": "formes NT",
        "reference": "Rule 12b-25 — Notification of Late Filing (NT 10-K, NT 10-Q, NT 20-F)",
    },
    {
        "type": "annual_report_amended",
        "label": "rapport annuel modifié après publication",
        "matched_on": "formes 10-K/A, 10-KT/A, 20-F/A, 40-F/A",
        "reference": "Dépôt modificatif d'un rapport annuel ; l'index ne porte pas son motif",
    },
    {
        "type": "quarterly_report_amended",
        "label": "rapport trimestriel modifié après publication",
        "matched_on": "formes 10-Q/A, 10-QT/A",
        "reference": "Dépôt modificatif d'un rapport trimestriel ; l'index ne porte pas son motif",
    },
    {
        "type": "auditor_change",
        "label": "changement de commissaire aux comptes",
        "matched_on": "8-K item 4.01",
        "reference": "Item 4.01 — Changes in Registrant's Certifying Accountant",
    },
    {
        "type": "cybersecurity_incident",
        "label": "incident de cybersécurité déclaré",
        "matched_on": "8-K item 1.05",
        "reference": "Item 1.05 — Material Cybersecurity Incidents",
    },
    {
        "type": "asset_acquisition_or_disposition",
        "label": "acquisition ou cession d'actifs déclarée",
        "matched_on": "8-K item 2.01",
        "reference": "Item 2.01 — Completion of Acquisition or Disposition of Assets",
    },
    {
        "type": "material_agreement",
        "label": "conclusion d'un accord déclaré significatif",
        "matched_on": "8-K item 1.01",
        "reference": "Item 1.01 — Entry into a Material Definitive Agreement",
    },
    {
        "type": "officer_or_director_change",
        "label": "départ ou arrivée d'un dirigeant ou d'un administrateur",
        "matched_on": "8-K item 5.02",
        "reference": "Item 5.02 — Departure/Election of Directors or Certain Officers",
    },
    # D89 : le reste des événements du formulaire, titres recopiés de
    # `docs/sources/sec-form-8-k.md`. Lus APRÈS les neuf premiers, dans l'ordre
    # des numéros : aucun classement neuf par importance.
    {
        "type": "material_agreement_terminated",
        "label": "fin d'un accord déclaré significatif",
        "matched_on": "8-K item 1.02",
        "reference": "Item 1.02 — Termination of a Material Definitive Agreement",
    },
    {
        "type": "bankruptcy_or_receivership",
        "label": "procédure de faillite ou de mise sous administration judiciaire déclarée",
        "matched_on": "8-K item 1.03",
        "reference": "Item 1.03 — Bankruptcy or Receivership",
    },
    {
        "type": "mine_safety_report",
        "label": "sécurité minière : arrêt ou manquements répétés déclarés",
        "matched_on": "8-K item 1.04",
        "reference": "Item 1.04 — Mine Safety – Reporting of Shutdowns and Patterns of Violations",
    },
    {
        "type": "financial_obligation_created",
        "label": "obligation financière créée, au bilan ou hors bilan",
        "matched_on": "8-K item 2.03",
        "reference": "Item 2.03 — Creation of a Direct Financial Obligation or an Obligation under an Off-Balance Sheet Arrangement of a Registrant",
    },
    {
        "type": "obligation_acceleration_trigger",
        "label": "événement qui avance ou augmente une obligation financière",
        "matched_on": "8-K item 2.04",
        "reference": "Item 2.04 — Triggering Events That Accelerate or Increase a Direct Financial Obligation or an Obligation under an Off-Balance Sheet Arrangement",
    },
    {
        "type": "exit_or_disposal_costs",
        "label": "coûts d'un retrait ou d'un abandon d'activité déclarés",
        "matched_on": "8-K item 2.05",
        "reference": "Item 2.05 — Costs Associated with Exit or Disposal Activities",
    },
    {
        "type": "material_impairment",
        "label": "dépréciation d'actifs déclarée significative",
        "matched_on": "8-K item 2.06",
        "reference": "Item 2.06 — Material Impairments",
    },
    {
        "type": "listing_notice",
        "label": "avis de radiation, manquement à une règle de cotation ou changement de place",
        "matched_on": "8-K item 3.01",
        "reference": "Item 3.01 — Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard; Transfer of Listing",
    },
    {
        "type": "unregistered_equity_sale",
        "label": "vente de titres de capital non enregistrés",
        "matched_on": "8-K item 3.02",
        "reference": "Item 3.02 — Unregistered Sales of Equity Securities",
    },
    {
        "type": "holder_rights_modified",
        "label": "droits des porteurs de titres modifiés de façon significative",
        "matched_on": "8-K item 3.03",
        "reference": "Item 3.03 — Material Modification to Rights of Security Holders",
    },
    {
        "type": "control_change",
        "label": "changement de contrôle de la société",
        "matched_on": "8-K item 5.01",
        "reference": "Item 5.01 — Changes in Control of Registrant",
    },
    {
        "type": "charter_or_bylaw_amendment",
        "label": "statuts modifiés ou changement d'exercice comptable",
        "matched_on": "8-K item 5.03",
        "reference": "Item 5.03 — Amendments to Articles of Incorporation or Bylaws; Change in Fiscal Year",
    },
    {
        "type": "benefit_plan_trading_suspension",
        "label": "transactions suspendues temporairement dans les plans des salariés",
        "matched_on": "8-K item 5.04",
        "reference": "Item 5.04 — Temporary Suspension of Trading Under Registrant’s Employee Benefit Plans",
    },
    {
        "type": "ethics_code_change",
        "label": "code d'éthique modifié ou dérogation accordée",
        "matched_on": "8-K item 5.05",
        "reference": "Item 5.05 — Amendments to the Registrant’s Code of Ethics, or Waiver of a Provision of the Code of Ethics",
    },
    {
        "type": "shell_status_change",
        "label": "changement du statut de société sans activité",
        "matched_on": "8-K item 5.06",
        "reference": "Item 5.06 — Change in Shell Company Status",
    },
    {
        "type": "shareholder_director_nominations",
        "label": "candidatures d'administrateurs par les actionnaires",
        "matched_on": "8-K item 5.08",
        "reference": "Item 5.08 — Shareholder Director Nominations",
    },
)

_TYPE_ORDER = {spec["type"]: index for index, spec in enumerate(ALERT_TYPES)}
_LABELS = {spec["type"]: spec["label"] for spec in ALERT_TYPES}

# La phrase servie avec chaque réponse. Elle vit APRÈS `ALERT_TYPES` et compte
# ses entrées, au lieu d'écrire le nombre à la main : il a déjà divergé — la
# v1 annonçait « sept types » quand le périmètre en portait neuf. Un périmètre
# fermé qui annonce mal sa taille est pire qu'un périmètre qui se tait : il
# invite à conclure sur ce qu'il n'a pas regardé.
DISCLAIMER = (
    "Dépôts SEC listés tels que l'index `submissions` les déclare : forme, "
    "date, numéro d'accession et, pour les 8-K, la liste d'items publiée par "
    "la SEC. Aucun document n'est ouvert, aucun texte n'est interprété, aucun "
    "avis n'est rendu. L'absence d'alerte n'est pas une absence de risque : "
    f"le périmètre est fermé à {len(ALERT_TYPES)} types, la profondeur "
    "réellement examinée est celle de `coverage.index_covers_from`, et un "
    "émetteur peut n'avoir déposé aucune de ces formes."
)

# Item 8-K → type. Le dict est la source de vérité du périmètre 8-K.
ITEM_TO_TYPE: dict[str, str] = {
    "4.02": "accounts_declared_unreliable",
    "4.01": "auditor_change",
    "1.05": "cybersecurity_incident",
    "2.01": "asset_acquisition_or_disposition",
    "1.01": "material_agreement",
    "5.02": "officer_or_director_change",
    "1.02": "material_agreement_terminated",
    "1.03": "bankruptcy_or_receivership",
    "1.04": "mine_safety_report",
    "2.03": "financial_obligation_created",
    "2.04": "obligation_acceleration_trigger",
    "2.05": "exit_or_disposal_costs",
    "2.06": "material_impairment",
    "3.01": "listing_notice",
    "3.02": "unregistered_equity_sale",
    "3.03": "holder_rights_modified",
    "5.01": "control_change",
    "5.03": "charter_or_bylaw_amendment",
    "5.04": "benefit_plan_trading_suspension",
    "5.05": "ethics_code_change",
    "5.06": "shell_status_change",
    "5.08": "shareholder_director_nominations",
}

# Formes NT retenues : celles qui annoncent un retard sur un rapport
# FINANCIER de l'émetteur. Mesuré sur le panel, `recent` porte aussi `NT 11-K`
# (retard d'un plan d'épargne salariale, 9 dépôts) et `NT N-CEN` (fonds) —
# écartées : ce n'est pas le résultat de l'émetteur qui est en retard.
LATE_FILING_FORMS: frozenset[str] = frozenset(
    {"NT 10-K", "NT 10-Q", "NT 20-F", "NT 10-KT", "NT 10-QT"}
)

ANNUAL_AMENDMENT_FORMS: frozenset[str] = frozenset(
    {"10-K/A", "10-KT/A", "20-F/A", "40-F/A"}
)
QUARTERLY_AMENDMENT_FORMS: frozenset[str] = frozenset({"10-Q/A", "10-QT/A"})

# Items 8-K volontairement ÉCARTÉS, avec leur motif. Servis dans le payload :
# un périmètre fermé doit dire ce qu'il ferme, sinon son silence se lit comme
# une absence d'événement.
EXCLUDED_ITEMS: tuple[dict[str, str], ...] = (
    {
        "item": "2.02",
        "reason": "publication de résultats — trimestriel et attendu ; servi par "
        "`/earnings-surprises` et `/earnings-calendar`",
    },
    {
        "item": "9.01",
        "reason": "états financiers et pièces jointes — accompagne la majorité "
        "des 8-K (19 des 25 de JPM sur 24 mois) et ne porte aucun événement propre",
    },
    {
        "item": "5.07",
        "reason": "résultats du vote de l'assemblée — annuel et attendu ; servi "
        "par `/governance`",
    },
    {
        "item": "7.01",
        "reason": "communication Reg FD — un communiqué de presse, sans fait "
        "qualifié par la SEC",
    },
    {
        "item": "8.01",
        "reason": "« autres événements » — fourre-tout dont le sens n'est pas "
        "défini par la SEC ; le servir reviendrait à qualifier nous-mêmes",
    },
    *(
        {
            "item": f"6.0{n}",
            "reason": "section 6 du formulaire : titres adossés à des actifs "
            "seulement",
        }
        for n in range(1, 7)
    ),
)

# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _form(value: Any) -> str:
    return _text(value).upper()


def parse_items(raw: Any) -> list[str]:
    """`"2.02,9.01"` → `["2.02", "9.01"]`. Jamais d'item deviné.

    La colonne `items` de `submissions` sort les items d'un 8-K séparés par des
    virgules, dans l'ordre du dépôt. Une chaîne vide rend une liste vide — et
    c'est ce qui fait qu'un 8-K sans item identifiable ne devient jamais une
    alerte.
    """
    text = _text(raw)
    if not text:
        return []
    seen: list[str] = []
    for chunk in text.split(","):
        item = chunk.strip()
        if item and item not in seen:
            seen.append(item)
    return seen


def filing_url(cik: Any, accession: str) -> str | None:
    """Page d'index EDGAR du dépôt — jamais le document primaire.

    La page d'index existe pour tout dépôt et porte la liste de ses pièces ;
    `primaryDocument` est parfois vide dans l'index (mesuré sur des dépôts
    anciens) et un lien construit dessus serait alors un 404.
    """
    accession = _text(accession)
    try:
        cik_int = int(str(cik).strip().lstrip("0") or "0")
    except (TypeError, ValueError):
        return None
    if not accession or cik_int <= 0:
        return None
    plain = accession.replace("-", "")
    return (
        f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{plain}/"
        f"{accession}-index.htm"
    )


def _columns(submissions: Any) -> tuple[dict[str, list[Any]], int]:
    """Extrait `filings.recent` en colonnes alignées, ou `({}, 0)`.

    Les colonnes sont parallèles : si leurs longueurs divergent, l'index est
    illisible et on ne devine rien — on tronque à la plus courte pour ne jamais
    associer la date d'un dépôt au numéro d'accession d'un autre.
    """
    if not isinstance(submissions, dict):
        return {}, 0
    filings = submissions.get("filings")
    recent = filings.get("recent") if isinstance(filings, dict) else None
    if not isinstance(recent, dict):
        return {}, 0
    # Cinq colonnes sur seize. `primaryDocDescription` n'en fait PAS partie, et
    # c'est une décision mesurée : sur 39 `10-K/A` et 21 `10-Q/A` du panel, elle
    # ne distingue jamais un retraitement d'un ajout de Partie III (« 10-K/A »,
    # « FORM 10-K/A », « AMENDMENT TO ANNUAL REPORT »). La lire donnerait
    # l'illusion d'une qualification qu'elle ne porte pas.
    wanted = ("form", "filingDate", "reportDate", "accessionNumber", "items")
    columns = {name: list(recent.get(name) or []) for name in wanted}
    lengths = [len(columns[name]) for name in ("form", "filingDate", "accessionNumber")]
    if not lengths or min(lengths) == 0:
        return {}, 0
    size = min(lengths)
    for name in wanted:
        column = columns[name]
        if len(column) < size:
            column.extend([None] * (size - len(column)))
        columns[name] = column[:size]
    return columns, size


def _extra_pages(submissions: Any) -> tuple[int, int]:
    """(nombre de pages supplémentaires, dépôts qu'elles portent)."""
    if not isinstance(submissions, dict):
        return 0, 0
    filings = submissions.get("filings")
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


# --------------------------------------------------------------------------
# Extraction
# --------------------------------------------------------------------------


def extract_alerts(submissions: Any) -> dict[str, Any]:
    """Parcourt `filings.recent` UNE fois et en sort toutes les alertes.

    Rend le jeu COMPLET, sans fenêtre : c'est lui qui est caché, et la fenêtre
    est appliquée à la sortie. Même arbitrage que `/analyst-actions` — les
    paramètres n'entrent pas dans la clé, donc changer de fenêtre ne relit
    rien.
    """
    columns, size = _columns(submissions)
    cik = submissions.get("cik") if isinstance(submissions, dict) else None
    entity = _text(submissions.get("name")) if isinstance(submissions, dict) else ""
    pages, filings_in_pages = _extra_pages(submissions)

    alerts: list[dict[str, Any]] = []
    eight_k_scanned = 0
    eight_k_without_items = 0
    truncated_extraction = False

    forms = columns.get("form", [])
    dates = columns.get("filingDate", [])
    reports = columns.get("reportDate", [])
    accessions = columns.get("accessionNumber", [])
    items_column = columns.get("items", [])

    for index in range(size):
        form = _form(forms[index])
        filed = _text(dates[index])
        accession = _text(accessions[index])
        if not form or not filed or not accession:
            continue

        matched: list[tuple[str, str | None]] = []
        if form in LATE_FILING_FORMS or (
            form.endswith("/A") and form[:-2] in LATE_FILING_FORMS
        ):
            matched.append(("late_financial_report", None))
        elif form in ANNUAL_AMENDMENT_FORMS:
            matched.append(("annual_report_amended", None))
        elif form in QUARTERLY_AMENDMENT_FORMS:
            matched.append(("quarterly_report_amended", None))
        elif form.startswith("8-K"):
            eight_k_scanned += 1
            items = parse_items(items_column[index])
            if not items:
                # Aucun item : on ne devine pas. Le dépôt est compté, jamais
                # servi comme alerte. Aller chercher l'item dans le document
                # coûterait un appel réseau par dépôt.
                eight_k_without_items += 1
                continue
            for item in items:
                alert_type = ITEM_TO_TYPE.get(item)
                if alert_type is not None:
                    matched.append((alert_type, item))

        if not matched:
            continue
        if len(alerts) + len(matched) > MAX_ALERTS_EXTRACTED:
            truncated_extraction = True
            break

        report_date = _text(reports[index]) or None
        url = filing_url(cik, accession)
        for alert_type, item in matched:
            alerts.append(
                {
                    "type": alert_type,
                    "label": _LABELS[alert_type],
                    "form": form,
                    "item": item,
                    "filed_date": filed,
                    "report_date": report_date,
                    "accession_number": accession,
                    "url": url,
                }
            )

    # Chronologie décroissante. À date égale, l'ordre de lecture des types
    # tranche — sinon deux items du même 8-K sortiraient dans l'ordre du dict.
    alerts.sort(key=lambda a: (a["filed_date"], -_TYPE_ORDER[a["type"]]), reverse=True)

    return {
        "alerts": alerts,
        "entity_name": entity or None,
        "cik": cik,
        "index": {
            "filings_scanned": size,
            "covers_from": _text(dates[size - 1]) if size else None,
            "covers_to": _text(dates[0]) if size else None,
            "eight_k_scanned": eight_k_scanned,
            "eight_k_without_items": eight_k_without_items,
            "extra_pages_not_fetched": pages,
            "filings_in_extra_pages": filings_in_pages,
            "extraction_truncated": truncated_extraction,
        },
    }


# --------------------------------------------------------------------------
# Mise en forme : fenêtre, volume, couverture
# --------------------------------------------------------------------------


def build_payload(
    extracted: dict[str, Any],
    *,
    today: date,
    months: int = DEFAULT_MONTHS,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Applique la fenêtre et le plafond, et DIT ce qu'il cache.

    Deux troncatures possibles, et elles ne disent pas la même chose :

    - `window.truncated` — le plafond `limit` a mordu. `alerts_in_window` dit
      combien il y en avait.
    - `coverage.window_fully_covered: false` — l'index lui-même ne remonte pas
      assez loin. `index_covers_from` dit jusqu'où il remonte.

    Confondre les deux ferait lire « rien d'autre » là où il faut lire « rien
    d'autre DANS CE QUI A ÉTÉ EXAMINÉ ».
    """
    months = max(MIN_MONTHS, min(MAX_MONTHS, int(months)))
    limit = max(1, min(MAX_LIMIT, int(limit)))

    start = today - timedelta(days=round(months * _DAYS_PER_MONTH))
    start_iso = start.isoformat()

    all_alerts: list[dict[str, Any]] = extracted.get("alerts") or []
    in_window = [a for a in all_alerts if a["filed_date"] >= start_iso]
    served = in_window[:limit]

    counts: dict[str, int] = {}
    for alert in in_window:
        counts[alert["type"]] = counts.get(alert["type"], 0) + 1

    index = dict(extracted.get("index") or {})
    covers_from = index.get("covers_from")
    # La profondeur RÉELLEMENT examinée. Chez un gros déposant, `recent` est
    # une fenêtre glissante de 12 mois : demander 24 mois n'en examine que 12,
    # et le payload doit le dire plutôt que de servir « aucune alerte ».
    if covers_from:
        examined_days = (today - date.fromisoformat(covers_from)).days
    else:
        examined_days = 0
    fully_covered = bool(covers_from) and covers_from <= start_iso

    return {
        "window": {
            "months_requested": months,
            "from": start_iso,
            "to": today.isoformat(),
            "limit": limit,
            "alerts_in_window": len(in_window),
            "alerts_served": len(served),
            "alerts_hidden": len(in_window) - len(served),
            "truncated": len(served) < len(in_window),
        },
        "alerts": served,
        "counts_by_type": {
            spec["type"]: counts.get(spec["type"], 0) for spec in ALERT_TYPES
        },
        "coverage": {
            "index_source": "submissions.filings.recent",
            "filings_scanned": index.get("filings_scanned", 0),
            "index_covers_from": covers_from,
            "index_covers_to": index.get("covers_to"),
            "depth_examined_months": round(examined_days / _DAYS_PER_MONTH, 1),
            "window_fully_covered": fully_covered,
            "extra_pages_not_fetched": index.get("extra_pages_not_fetched", 0),
            "filings_in_extra_pages": index.get("filings_in_extra_pages", 0),
            "eight_k_scanned": index.get("eight_k_scanned", 0),
            "eight_k_without_items": index.get("eight_k_without_items", 0),
            "extraction_truncated": index.get("extraction_truncated", False),
            "alerts_total_in_index": len(all_alerts),
        },
        "entity_name": extracted.get("entity_name"),
        "definitions": [dict(spec) for spec in ALERT_TYPES],
        "excluded_items": [dict(spec) for spec in EXCLUDED_ITEMS],
        "disclaimer": DISCLAIMER,
    }
