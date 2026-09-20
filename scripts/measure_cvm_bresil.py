"""Phase 0 — le contenu réel des CSV de la CVM, et l'appariement au symbole Yahoo.

**LECTURE SEULE.** Aucun `create_all`, aucun `INSERT`, aucun `UPDATE`. Les
sous-commandes qui touchent la base ouvrent leur propre moteur plutôt que
d'appeler `app.db.init_db`, dont le `create_all` toucherait le schéma de
production.

Ce que `docs/phase0/screener-hors-us.md` a mesuré : l'archive
`dfp_cia_aberta_<ANNÉE>.zip` de `dados.cvm.gov.br` existe, sans clé ni compte,
sur seize exercices, pour ~215 Mo et 16 requêtes. Ce qu'il n'a **pas** mesuré et
qui décide de tout (son §7 point 7) : **le CONTENU**. Personne n'avait ouvert un
CSV pour vérifier que les postes brésiliens se mappent sur les 37 concepts de
`app/services/xbrl_facts.CONCEPTS`, ni compté combien d'émetteurs de BVMF y
figurent, ni prouvé l'appariement CNPJ → symbole Yahoo.

Cinq sous-commandes, parce que les cinq mesures n'ont ni la même source ni le
même budget :

    python -m scripts.measure_cvm_bresil inventory --archive <zip> --out <f>
    python -m scripts.measure_cvm_bresil mapping   --archive <zip> --out <f>
    python -m scripts.measure_cvm_bresil scale     --archive <zip> --out <f>
    python -m scripts.measure_cvm_bresil match     --archive <zip> --out <f>
    python -m scripts.measure_cvm_bresil depth     --archives <z1,z2,…> --out <f>

`inventory` n'émet **aucun** appel sortant et ne touche pas la base : il lit
l'archive en flux et rend l'inventaire des comptes standardisés.

`mapping` applique la correspondance proposée (`ACCOUNT_MAP`) et compte la
couverture concept par concept, sur les émetteurs de l'archive. Aucun réseau.

`scale` est le contrôle de vraisemblance de l'échelle : il confronte les
montants de la CVM à une source INDÉPENDANTE (yfinance) sur trois émetteurs
connus. **~18 appels sortants vers Yahoo**, et pas un de plus.

`match` mesure l'appariement. Il interroge l'API des sociétés cotées de B3
(~30 requêtes, sans clé) pour obtenir le triplet que B3 publie elle-même —
`issuingCompany` (la racine du code de négociation), `cnpj`, `codeCVM` — puis le
recoupe avec `universe`. **Aucun rapprochement par nom** : la leçon de
`docs/cik-entite-vide.md` est que deux entités peuvent porter un nom identique
au caractère près.

`depth` mesure la profondeur réellement servie sur plusieurs millésimes.

**Lecture en FLUX.** L'archive n'est jamais décompressée sur disque : `zipfile`
lit l'index central puis chaque CSV entrée par entrée, comme le fait
`scripts/refresh_bulk_facts.py` avec ses 1,41 Go. Le millésime 2024 fait 13 Mo
compressés pour 298 Mo décompressés — l'extraire serait gratuit en place mais
poserait la question du nettoyage, et le poste n'a pas de marge.

**Toutes les sorties vont dans un fichier UTF-8**, jamais dans un `print` : la
console Windows est en cp1252 et un nom d'émetteur hors cp1252 (`BCO BRASIL`
passe, `AXIA ENERGIA` aussi, mais pas `ITAÚ`) lèverait `UnicodeEncodeError` au
milieu d'un run, c'est-à-dire entre la mesure et sa lecture.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import csv
import io
import json
import os
import re
import sys
import urllib.request
import zipfile
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterator

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import cvm_facts  # noqa: E402

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

Pair = tuple[str, str]

# Les CSV de la CVM sont en latin-1 et séparés par des points-virgules. Mesuré,
# pas supposé : un `utf-8` lève sur `Demonstração` dès la première ligne.
CVM_ENCODING = "latin-1"
CVM_DELIMITER = ";"

# Les six états dont on a besoin, en version CONSOLIDÉE puis INDIVIDUELLE.
# `con` d'abord : c'est la base sur laquelle un ratio consolidé se calcule, et
# c'est celle que les sources de marché servent. `ind` est le repli des
# émetteurs qui ne consolident pas (pas de filiale) — jamais un complément du
# `con`, sous peine de mélanger deux périmètres dans une même ligne.
STATEMENTS: tuple[str, ...] = ("BPA", "BPP", "DRE", "DFC_MI", "DRA", "DMPL")

# `ORDEM_EXERC` : « ÚLTIMO » est l'exercice du document, « PENÚLTIMO » son
# comparatif. Un millésime porte donc DEUX exercices.
LAST = "ÚLTIMO"
PREVIOUS = "PENÚLTIMO"

# `ESCALA_MOEDA` : le facteur est un FAIT à lire, jamais à supposer. Le dépôt a
# été mordu deux fois par une échelle supposée — le reverse repo en milliards
# contre millions (+38 % silencieux) et les cotations en sous-unité (x100).
SCALE_FACTORS: dict[str, int] = {"UNIDADE": 1, "MIL": 1_000}


def load_env_file(path: Path = ENV_FILE) -> None:
    """Charge `.env` sans écraser l'environnement déjà posé (`railway run`)."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def async_database_url() -> str:
    """`DATABASE_URL` ramenée au driver asyncpg. Lève si elle manque."""
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise SystemExit("DATABASE_URL absente : impossible de mesurer.")
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


# ---------------------------------------------------------------------------
# Lecture en flux de l'archive
# ---------------------------------------------------------------------------


def archive_year(archive: Path) -> str:
    """L'année du millésime, lue dans le nom de fichier de l'INDEX de l'archive.

    Lue dans l'archive et non dans le nom local : un fichier renommé à la main
    ne doit pas décider de l'exercice qu'on croit lire.
    """
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            match = re.fullmatch(r"dfp_cia_aberta_(\d{4})\.csv", name)
            if match:
                return match.group(1)
    raise SystemExit(f"{archive} ne porte pas d'index `dfp_cia_aberta_<ANNÉE>.csv`.")


def csv_name(statement: str, scope: str, year: str) -> str:
    return f"dfp_cia_aberta_{statement}_{scope}_{year}.csv"


def stream_rows(
    archive: Path, statement: str, scope: str, year: str
) -> Iterator[dict[str, str]]:
    """Itère les lignes d'un CSV de l'archive, SANS décompresser sur disque."""
    name = csv_name(statement, scope, year)
    with zipfile.ZipFile(archive) as z:
        if name not in z.namelist():
            return
        with z.open(name) as raw:
            wrapper = io.TextIOWrapper(raw, encoding=CVM_ENCODING, newline="")
            yield from csv.DictReader(wrapper, delimiter=CVM_DELIMITER)


def stream_index(archive: Path, year: str) -> Iterator[dict[str, str]]:
    with zipfile.ZipFile(archive) as z:
        with z.open(f"dfp_cia_aberta_{year}.csv") as raw:
            wrapper = io.TextIOWrapper(raw, encoding=CVM_ENCODING, newline="")
            yield from csv.DictReader(wrapper, delimiter=CVM_DELIMITER)


def digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def account_sort_key(code: str) -> list[int]:
    out: list[int] = []
    for part in code.split("."):
        out.append(int(part) if part.isdigit() else 0)
    return out


# ---------------------------------------------------------------------------
# `inventory`
# ---------------------------------------------------------------------------


def measure_inventory(archive: Path) -> list[str]:
    year = archive_year(archive)
    out: list[str] = [
        "# Inventaire du millésime CVM",
        "",
        f"archive            : {archive.name}",
        f"exercice de l'index: {year}",
        f"octets compressés  : {archive.stat().st_size:,}",
    ]

    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
    out.append(f"entrées dans le ZIP: {len(infos)}")
    out.append(f"octets décompressés: {sum(i.file_size for i in infos):,}")
    out.append("")
    out.append("## Les entrées")
    out.append("")
    out.append("| fichier | décompressé | compressé |")
    out.append("|---|---:|---:|")
    for info in infos:
        out.append(f"| `{info.filename}` | {info.file_size:,} | {info.compress_size:,} |")

    # L'index : combien de sociétés, et combien de versions par société.
    versions: dict[str, set[str]] = defaultdict(set)
    index_rows = 0
    categ: dict[str, int] = defaultdict(int)
    for row in stream_index(archive, year):
        index_rows += 1
        versions[row["CNPJ_CIA"]].add(row["VERSAO"])
        categ[row["CATEG_DOC"]] += 1
    multi = {k: v for k, v in versions.items() if len(v) > 1}

    # La SAISON DE DÉPÔT, mesurée et non lue dans une doc : c'est elle qui
    # justifiera la cadence du job, et la règle du dépôt est que le seuil se cale
    # sur la fréquence de CHANGEMENT. Un `DT_RECEB` par ligne d'index suffit.
    months: dict[str, int] = defaultdict(int)
    received: list[str] = []
    for row in stream_index(archive, year):
        stamp = (row.get("DT_RECEB") or "").strip()
        if len(stamp) >= 7:
            months[stamp[:7]] += 1
            received.append(stamp)

    out += [
        "",
        "## L'index du millésime",
        "",
        f"lignes d'index                : {index_rows}",
        f"CNPJ distincts                : {len(versions)}",
        f"CNPJ avec PLUSIEURS versions  : {len(multi)}",
        f"CATEG_DOC                     : {dict(categ)}",
        "",
        "### La saison de dépôt — mesurée, pas lue dans une doc",
        "",
        f"premier dépôt reçu : {min(received) if received else '—'}",
        f"dernier dépôt reçu : {max(received) if received else '—'}",
        "",
        "| mois de réception | dépôts | part cumulée |",
        "|---|---:|---:|",
    ]
    running = 0
    for month in sorted(months):
        running += months[month]
        share = 100.0 * running / len(received) if received else 0.0
        out.append(f"| {month} | {months[month]} | {share:.1f} % |")
    out += [
        "",
        "La cadence d'un futur job se lit ici et nulle part ailleurs : la CVM ne",
        "republie pas un millésime au fil de l'eau, elle le remplit pendant sa",
        "saison. Un rafraîchissement mensuel hors saison retéléchargerait 185 Mo",
        "pour réécrire les mêmes lignes — exactement ce que",
        "`docs/doctrine-donnee-reconstruite.md` reproche à un refresh 13F planifié",
        "entre deux publications SEC.",
        "",
        "**Plusieurs versions par société est la règle, pas l'exception.** C'est",
        "le même piège que la déduplication `filed` de `xbrl_facts` : un document",
        "rectifié republie les mêmes comptes avec d'autres valeurs. On retient",
        "la version la PLUS HAUTE, jamais la première rencontrée.",
    ]

    # Par état : échelles, devises, ORDEM_EXERC, comptes standardisés.
    for statement in STATEMENTS:
        for scope in ("con", "ind"):
            scales: dict[str, int] = defaultdict(int)
            moedas: dict[str, int] = defaultdict(int)
            ordem: dict[str, int] = defaultdict(int)
            fixed: dict[tuple[str, str], set[str]] = defaultdict(set)
            free_keys: set[tuple[str, str]] = set()
            issuers: set[str] = set()
            rows = 0
            for row in stream_rows(archive, statement, scope, year):
                rows += 1
                issuers.add(row["CNPJ_CIA"])
                scales[row["ESCALA_MOEDA"]] += 1
                moedas[row["MOEDA"]] += 1
                ordem[row["ORDEM_EXERC"]] += 1
                key = (row["CD_CONTA"], row["DS_CONTA"])
                if row["ST_CONTA_FIXA"] == "S":
                    fixed[key].add(row["CNPJ_CIA"])
                else:
                    free_keys.add(key)
            if rows == 0:
                out += ["", f"### {statement}_{scope} — ABSENT de l'archive"]
                continue
            out += [
                "",
                f"### {statement}_{scope}",
                "",
                f"lignes              : {rows:,}",
                f"CNPJ distincts      : {len(issuers)}",
                f"ESCALA_MOEDA        : {dict(scales)}",
                f"MOEDA               : {dict(moedas)}",
                f"ORDEM_EXERC         : {dict(ordem)}",
                f"comptes STANDARDISÉS: {len(fixed)}",
                f"comptes LIBRES      : {len(free_keys)}",
                "",
                "| CD_CONTA | DS_CONTA | émetteurs |",
                "|---|---|---:|",
            ]
            ranked = sorted(fixed.items(), key=lambda kv: (-len(kv[1]), account_sort_key(kv[0][0])))
            for (code, label), who in ranked[:60]:
                out.append(f"| `{code}` | {label} | {len(who)} |")
            if len(ranked) > 60:
                out.append(f"| … | {len(ranked) - 60} autres comptes standardisés | |")
    return out


# ---------------------------------------------------------------------------
# `mapping` — la correspondance, et elle est mesurée poste par poste
# ---------------------------------------------------------------------------

# LA CORRESPONDANCE N'EST PAS DÉFINIE ICI — elle vit dans
# `app/services/cvm_facts.py`, et ce script la LIT.
#
# Elle y était dupliquée pendant la mesure, ce qui était acceptable tant que
# rien d'exécutable n'existait. Ça ne l'est plus : deux dictionnaires décrivant
# la même correspondance dérivent, et le tableau de couverture de
# `docs/phase0/cvm-bresil.md` cesserait alors de décrire ce que l'ingestion fait
# réellement — une mesure qui ne mesure plus son sujet. Même règle que le
# registre macro, dont `FredClient` DÉRIVE ses trois dictionnaires au lieu de
# les tenir en phase à la main.
ACCOUNT_MAP: dict[str, tuple[tuple[str, tuple[Pair, ...]], ...]] = {
    name: ((account.statement, account.pairs),)
    for name, account in cvm_facts.ACCOUNT_MAP.items()
}
NO_STANDARD_ACCOUNT = cvm_facts.NO_STANDARD_ACCOUNT
SHARES_FILE_CONCEPT = "shares_outstanding_end"


def scale_factor(row: dict[str, str]) -> int | None:
    return SCALE_FACTORS.get((row.get("ESCALA_MOEDA") or "").strip().upper())


def parse_amount(raw: str) -> Decimal | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def latest_versions(archive: Path, year: str) -> dict[str, str]:
    """La version la plus haute par CNPJ, lue dans l'index du millésime."""
    best: dict[str, int] = {}
    for row in stream_index(archive, year):
        cnpj = row["CNPJ_CIA"]
        try:
            version = int(row["VERSAO"])
        except (TypeError, ValueError):
            continue
        if version > best.get(cnpj, -1):
            best[cnpj] = version
    return {k: str(v) for k, v in best.items()}


def collect_statement(
    archive: Path,
    statement: str,
    year: str,
    keep: dict[str, str],
    wanted: frozenset[Pair] | None = None,
) -> tuple[dict[tuple[str, str, str, str], Decimal], dict[str, str], dict[str, set[str]]]:
    """Agrège un état, périmètre CONSOLIDÉ d'abord, INDIVIDUEL en repli.

    Rend :
      - les montants par `(cnpj, code, libellé, fin d'exercice)`, remis à l'unité,
      - le périmètre effectivement retenu par émetteur (`con` ou `ind`),
      - les échelles rencontrées par émetteur.

    `con` d'abord et `ind` en REPLI, jamais en complément : mélanger les deux
    dans une même ligne mêlerait deux périmètres de consolidation — un actif
    consolidé face à un résultat social. Un émetteur qui publie un `con` n'a donc
    aucune de ses lignes `ind` retenues, pour CET état.
    """
    values: dict[tuple[str, str, str, str], Decimal] = {}
    scope_used: dict[str, str] = {}
    scales_seen: dict[str, set[str]] = defaultdict(set)
    consolidated: set[str] = set()

    for scope in ("con", "ind"):
        for row in stream_rows(archive, statement, scope, year):
            cnpj = row["CNPJ_CIA"]
            if keep.get(cnpj) != row["VERSAO"]:
                continue
            if scope == "ind" and cnpj in consolidated:
                continue
            if scope == "con":
                consolidated.add(cnpj)
            # Seuls les comptes du plan STANDARDISÉ sont recevables : un compte
            # libre porte un libellé choisi par l'émetteur.
            if row["ST_CONTA_FIXA"] != "S":
                continue
            pair = (row["CD_CONTA"], row["DS_CONTA"])
            if wanted is not None and pair not in wanted:
                continue
            scales_seen[cnpj].add((row.get("ESCALA_MOEDA") or "").strip().upper())
            factor = scale_factor(row)
            amount = parse_amount(row["VL_CONTA"])
            if factor is None or amount is None:
                # Échelle inconnue : on n'écrit RIEN. Supposer « unité » serait
                # exactement le défaut du reverse repo (+38 % silencieux).
                continue
            end = row["DT_FIM_EXERC"]
            values[(cnpj, pair[0], pair[1], end)] = amount * factor
            scope_used.setdefault(cnpj, scope)
    return values, scope_used, scales_seen


def collect_share_counts(archive: Path, year: str, keep: dict[str, str]) -> dict[str, int]:
    """`shares_outstanding_end` : actions souscrites moins actions en trésorerie."""
    out: dict[str, int] = {}
    with zipfile.ZipFile(archive) as z:
        name = f"dfp_cia_aberta_composicao_capital_{year}.csv"
        if name not in z.namelist():
            return out
        with z.open(name) as raw:
            reader = csv.DictReader(
                io.TextIOWrapper(raw, encoding=CVM_ENCODING, newline=""),
                delimiter=CVM_DELIMITER,
            )
            for row in reader:
                cnpj = row["CNPJ_CIA"]
                if keep.get(cnpj) != row["VERSAO"]:
                    continue
                total = parse_amount(row.get("QT_ACAO_TOTAL_CAP_INTEGR", ""))
                treasury = parse_amount(row.get("QT_ACAO_TOTAL_TESOURO", "")) or Decimal(0)
                if total is None:
                    continue
                out[cnpj] = int(total - treasury)
    return out


def measure_mapping(archive: Path) -> list[str]:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.services.xbrl_facts import CONCEPTS

    year = archive_year(archive)
    keep = latest_versions(archive, year)

    needed: dict[str, set[Pair]] = defaultdict(set)
    for _concept, entries in ACCOUNT_MAP.items():
        for statement, pairs in entries:
            needed[statement].update(pairs)

    per_statement: dict[str, dict[tuple[str, str, str, str], Decimal]] = {}
    scope_by_issuer: dict[str, dict[str, str]] = {}
    scales_by_issuer: dict[str, set[str]] = defaultdict(set)
    for statement in sorted(needed):
        values, scopes, scales = collect_statement(
            archive, statement, year, keep, frozenset(needed[statement])
        )
        per_statement[statement] = values
        scope_by_issuer[statement] = scopes
        for cnpj, seen in scales.items():
            scales_by_issuer[cnpj] |= seen
    shares = collect_share_counts(archive, year, keep)

    issuers = set(keep)
    ends: set[str] = set()
    # L'exercice de référence est PAR ÉMETTEUR, jamais le maximum global. 85 % des
    # brésiliens clôturent en décembre, les autres en février, mars ou juin : un
    # `max()` transversal aurait compté les décalés comme des absences, ce qui est
    # le défaut que `fiscal_period_end` existe pour rendre visible côté screener.
    last_end_of: dict[str, str] = {}
    for values in per_statement.values():
        for (cnpj, _code, _label, end) in values:
            ends.add(end)
            if end > last_end_of.get(cnpj, ""):
                last_end_of[cnpj] = end

    mapped = len(ACCOUNT_MAP)
    out: list[str] = [
        "# La correspondance CVM → les 37 concepts du dépôt",
        "",
        f"archive                        : {archive.name}",
        f"exercice de l'index            : {year}",
        f"émetteurs de l'index           : {len(issuers)}",
        f"dates de fin d'exercice vues   : {len(ends)} — {', '.join(sorted(ends))}",
        f"émetteurs clôturant en décembre: "
        f"{sum(1 for e in last_end_of.values() if e.endswith('-12-31'))} / {len(last_end_of)}",
        f"lignes `composicao_capital`    : {len(shares)} "
        f"(mesurées puis ÉCARTÉES, cf. l'échelle inconnaissable)",
        f"concepts du dépôt              : {len(CONCEPTS)} (`len(CONCEPTS)`, relu, jamais mémorisé)",
        f"concepts AVEC correspondance   : {mapped}",
        f"concepts SANS correspondance   : {len(CONCEPTS) - mapped}",
        "",
        "## Couverture poste par poste",
        "",
        "`émetteurs` compte les CNPJ pour lesquels le concept porte une valeur",
        "sur l'exercice le plus récent du millésime. Le dénominateur est le",
        "nombre d'émetteurs de l'index du millésime.",
        "",
        "| concept | état | couples `(code, libellé)` retenus | émetteurs | % |",
        "|---|---|---|---:|---:|",
    ]

    covered: dict[str, set[str]] = {}
    for concept in CONCEPTS:
        entries = ACCOUNT_MAP.get(concept)
        if not entries:
            continue
        who = set()
        used: dict[Pair, set[str]] = defaultdict(set)
        for statement, pairs in entries:
            values = per_statement.get(statement, {})
            for cnpj in issuers:
                if cnpj in who:
                    continue
                ref = last_end_of.get(cnpj)
                if not ref:
                    continue
                for code, label in pairs:
                    if (cnpj, code, label, ref) in values:
                        who.add(cnpj)
                        used[(code, label)].add(cnpj)
                        break
        covered[concept] = who
        statements = "/".join(e[0] for e in entries)
        detail = ", ".join(
            f"`{c}` {label} ({len(used[(c, label)])})"
            for e in entries
            for (c, label) in e[1]
            if used[(c, label)]
        ) or "aucun couple servi"
        pct = 100.0 * len(who) / len(issuers) if issuers else 0.0
        out.append(f"| `{concept}` | {statements} | {detail} | {len(who)} | {pct:.1f} % |")

    out += [
        "",
        "## Les concepts SANS correspondance, et la raison de chacun",
        "",
        "| concept | raison mesurée |",
        "|---|---|",
    ]
    for concept in CONCEPTS:
        if concept in ACCOUNT_MAP:
            continue
        out.append(f"| `{concept}` | {NO_STANDARD_ACCOUNT.get(concept, 'non mesuré')} |")

    # Les neuf colonnes de ratio du screener : lesquelles deviennent calculables ?
    ratios = {
        "roe": ("net_income", "stockholders_equity"),
        "roa": ("net_income", "assets"),
        "net_margin": ("net_income", "revenues"),
        "operating_margin": ("operating_income", "revenues"),
        "lt_debt_to_equity": ("long_term_debt", "stockholders_equity"),
        "current_ratio": ("assets_current", "liabilities_current"),
        "revenue_cagr_3y": ("revenues", "revenues"),
        "revenue_cagr_5y": ("revenues", "revenues"),
        "net_income_cagr_3y": ("net_income", "net_income"),
    }
    out += [
        "",
        "## Ce que ça rend calculable — les neuf colonnes de `financial_metrics`",
        "",
        "Le compte est l'INTERSECTION des deux postes : un ratio n'existe que si",
        "son numérateur ET son dénominateur existent chez le même émetteur, sur",
        "le même exercice. C'est le seul chiffre qui dit ce que le screener",
        "porterait réellement.",
        "",
        "| colonne | numérateur ÷ dénominateur | émetteurs | % |",
        "|---|---|---:|---:|",
    ]
    for column, (num, den) in ratios.items():
        both = covered.get(num, set()) & covered.get(den, set())
        pct = 100.0 * len(both) / len(issuers) if issuers else 0.0
        note = " (un seul millésime ici : la profondeur vient des autres)" if "cagr" in column else ""
        out.append(f"| `{column}` | `{num}` ÷ `{den}`{note} | {len(both)} | {pct:.1f} % |")

    # Périmètre retenu et échelles : deux faits à ne pas supposer.
    scope_counts: dict[str, int] = defaultdict(int)
    for cnpj in issuers:
        distinct = {
            scope_by_issuer[s].get(cnpj)
            for s in per_statement
            if scope_by_issuer[s].get(cnpj)
        }
        if not distinct:
            scope_counts["aucun état standardisé"] += 1
        elif len(distinct) == 1:
            scope_counts[distinct.pop()] += 1
        else:
            scope_counts["mixte con/ind selon l'état"] += 1
    mixed_scale = {c for c, s in scales_by_issuer.items() if len(s - {""}) > 1}
    unknown_values = {
        v for s in scales_by_issuer.values() for v in s if v and v not in SCALE_FACTORS
    }
    out += [
        "",
        "## Périmètre et échelle",
        "",
        f"périmètre retenu par émetteur : {dict(scope_counts)}",
        f"émetteurs mêlant DEUX échelles sur les postes retenus : {len(mixed_scale)}",
        f"valeurs d'`ESCALA_MOEDA` INCONNUES rencontrées : {sorted(unknown_values) or 'aucune'}",
        "",
        "Un émetteur qui mêle deux échelles n'est pas une anomalie de source :",
        "`UNIDADE` et `MIL` cohabitent légitimement dans un même document. C'est",
        "précisément pourquoi le facteur est lu LIGNE PAR LIGNE et jamais déduit",
        "de l'en-tête du fichier.",
    ]
    return out


# ---------------------------------------------------------------------------
# `scale` — le contrôle de vraisemblance contre une source indépendante
# ---------------------------------------------------------------------------

# Le panel est défini par CNPJ, **jamais par nom**, et c'est une décision et non
# un détail. La première version cherchait « ITAU » dans `DENOM_CIA` : elle a
# retenu **« COMPANHIA ITAUNENSE ENERGIA E PARTICIPAÇÕES »** (CNPJ
# 21.254.073/0001-80), une société d'énergie de 45 M R$ d'actif, au lieu d'Itaú
# Unibanco (2 854 Md R$). Le contrôle de vraisemblance rendait alors un rapport
# de x0,0000 — et l'aurait rendu tout aussi silencieusement s'il était tombé sur
# une société de taille voisine. C'est la leçon de `docs/cik-entite-vide.md`
# reproduite en direct, sur le chemin même qui existait pour attraper les
# chiffres faux.
#
# Les CNPJ ci-dessous viennent de l'annuaire B3 (`GetDetail`), pas d'une
# recherche de nom. Chacun protège une décision NOMMÉE :
#   PETR4 — Petrobras : le plus gros bilan de BVMF, une échelle fausse d'un
#           facteur 1 000 y serait visible à l'œil nu.
#   VALE3 — Vale : publie aussi en USD, donc le contrôle dit que la CVM sert
#           bien des RÉAUX et pas une traduction de commodité.
#   ITUB4 — Itaú Unibanco : BANQUE au bilan NON CLASSÉ, donc le plan de comptes
#           bancaire, là où le mapping par code seul se trompe en silence.
#           Dépose un 20-F **en réaux** : le seul contrôle BRL contre BRL.
#   BBDC4 — Bradesco : seconde banque, même propriété de devise. Deux banques
#           plutôt qu'une, parce qu'un seul recoupement ne distingue pas une
#           règle juste d'une coïncidence.
SCALE_PANEL: tuple[tuple[str, str, str, str, str], ...] = (
    ("PETR4.SA", "33000167000101", "PBR", "USD", "Petrobras — le plus gros bilan de BVMF"),
    ("VALE3.SA", "33592510000154", "VALE", "USD", "Vale — publie aussi en dollars"),
    ("ITUB4.SA", "60872504000123", "ITUB", "BRL", "Itaú Unibanco — banque, bilan non classé, 20-F en réaux"),
    ("BBDC4.SA", "60746948000112", "BBD", "BRL", "Bradesco — seconde banque, 20-F en réaux"),
)

# Les concepts confrontés : un instantané de bilan, deux flux de résultat, un
# flux de trésorerie et un dénombrement d'actions. Quatre natures, quatre pièges
# d'échelle différents — et le dénombrement sert de témoin : il n'a AUCUNE
# échelle, donc un écart sur lui viendrait de l'appariement et pas du facteur.
SCALE_CONCEPTS: tuple[str, ...] = (
    "assets",
    "stockholders_equity",
    "revenues",
    "net_income",
    "operating_cash_flow",
)

# Les libellés yfinance, par concept. Ce sont ceux que
# `app/services/yf_fundamentals.py` lit déjà — pas des noms devinés.
YF_LABELS: dict[str, tuple[str, str, ...]] = {
    "assets": ("balance", "Total Assets"),
    "stockholders_equity": ("balance", "Stockholders Equity", "Total Equity Gross Minority Interest"),
    "revenues": ("financials", "Total Revenue", "Operating Revenue"),
    "net_income": ("financials", "Net Income", "Net Income Common Stockholders"),
    "operating_cash_flow": ("cashflow", "Operating Cash Flow"),
}


def yahoo_amount(
    frames: dict[tuple[str, str], Any], needle: str, concept: str, end: str
) -> Decimal | None:
    """Le montant yfinance de CE concept à CETTE date de clôture, ou `None`.

    La date est imposée, jamais « la plus récente » : comparer deux exercices
    différents rendrait un écart qui n'aurait rien à voir avec l'échelle.
    """
    spec = YF_LABELS.get(concept)
    if not spec:
        return None
    frame_key, labels = spec[0], spec[1:]
    frame = frames.get((needle, frame_key)) or {}
    for label in labels:
        row = frame.get(label)
        if not isinstance(row, dict):
            continue
        for key, value in row.items():
            if str(key)[:10] != end or value in (None, ""):
                continue
            try:
                return Decimal(str(value))
            except InvalidOperation:
                continue
    return None


async def measure_scale(archive: Path) -> list[str]:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

    year = archive_year(archive)
    keep = latest_versions(archive, year)

    # Le côté CVM, indexé par CNPJ — le panel est défini par identifiant, pas
    # par nom (cf. le commentaire de `SCALE_PANEL`).
    denom_of: dict[str, str] = {}
    cnpj_present: dict[str, str] = {}
    wanted_cnpj = {normalize_cnpj(c) for _s, c, _t, _cur, _w in SCALE_PANEL}
    for row in stream_index(archive, year):
        if keep.get(row["CNPJ_CIA"]) != row["VERSAO"]:
            continue
        norm = normalize_cnpj(row["CNPJ_CIA"])
        denom_of[norm] = row["DENOM_CIA"]
        if norm in wanted_cnpj:
            cnpj_present[norm] = row["CNPJ_CIA"]

    needed: dict[str, set[Pair]] = defaultdict(set)
    for concept in SCALE_CONCEPTS:
        for statement, pairs in ACCOUNT_MAP[concept]:
            needed[statement].update(pairs)

    cvm: dict[tuple[str, str, str], Decimal] = {}
    scales: dict[str, set[str]] = defaultdict(set)
    scopes: dict[tuple[str, str], str] = {}
    for statement in sorted(needed):
        values, scope_used, seen = collect_statement(
            archive, statement, year, keep, frozenset(needed[statement])
        )
        for norm, raw_cnpj in cnpj_present.items():
            scales[norm] |= seen.get(raw_cnpj, set())
            if raw_cnpj in scope_used:
                scopes[(norm, statement)] = scope_used[raw_cnpj]
            for concept in SCALE_CONCEPTS:
                for stmt, pairs in ACCOUNT_MAP[concept]:
                    if stmt != statement:
                        continue
                    for code, label in pairs:
                        for (c, cd, lb, end), value in values.items():
                            if c == raw_cnpj and cd == code and lb == label:
                                cvm.setdefault((norm, concept, end), value)

    shares = collect_share_counts(archive, year, keep)

    out: list[str] = [
        "# Contrôle de vraisemblance de l'échelle",
        "",
        f"archive             : {archive.name}",
        f"exercice de l'index : {year}",
        "",
        "`ESCALA_MOEDA` est traité comme un FAIT à lire, jamais à supposer. Le",
        "dépôt a été mordu deux fois par une échelle supposée — le reverse repo",
        "en milliards contre millions (**+38 %** silencieux) et les cotations en",
        "sous-unité (**x100**). Le contrôle confronte donc la CVM à DEUX sources",
        "INDÉPENDANTES, sur quatre émetteurs désignés par leur CNPJ, AVANT toute",
        "écriture en base.",
        "",
        "| symbole | dénomination CVM | CNPJ | échelles rencontrées | périmètre |",
        "|---|---|---|---|---|",
    ]
    for symbol, cnpj, _tic, _cur, why in SCALE_PANEL:
        norm = normalize_cnpj(cnpj)
        scope = ", ".join(f"{s}={scopes.get((norm, s), '—')}" for s in sorted(needed))
        out.append(
            f"| {symbol} — {why} | {denom_of.get(norm, 'ABSENT de l index')} | "
            f"`{norm}` | {sorted(scales.get(norm, set())) or 'aucune'} | {scope} |"
        )

    # La source indépendante : yfinance, en BRL, par le service du dépôt.
    from app.services.yfinance_service import YFinanceService

    class _NoCache:
        """Cache inerte : la mesure ne doit rien écrire, même dans Redis."""

        async def get(self, key: str) -> Any | None:
            return None

        async def set(self, key: str, value: Any, ttl: int) -> None:
            return None

        async def delete(self, key: str) -> None:
            return None

        @staticmethod
        def build_key(namespace: str, *parts: Any) -> str:
            return ":".join([namespace, *(str(p).upper() for p in parts)])

    service = YFinanceService(_NoCache())  # type: ignore[arg-type]
    frames: dict[tuple[str, str], Any] = {}
    errors: list[str] = []
    yahoo_calls = 0
    try:
        for symbol, cnpj, _tic, _cur, _why in SCALE_PANEL:
            norm = normalize_cnpj(cnpj)
            for key, getter in (
                ("financials", service.get_financials),
                ("balance", service.get_balance_sheet),
                ("cashflow", service.get_cashflow),
                ("info", service.get_info),
            ):
                try:
                    frames[(norm, key)] = await getter(symbol)
                except Exception as exc:  # la mesure ne doit pas mourir dessus
                    errors.append(f"{symbol} {key} : {type(exc).__name__} {exc}")
                yahoo_calls += 1
    finally:
        await service.close()

    # SECONDE source indépendante, et la seule qui soit en RÉAUX : les
    # companyfacts SEC des deux banques, qui déposent un 20-F en BRL. C'est le
    # chemin du dépôt (`EDGARService`), donc `SEC_LIMITER` est respecté.
    sec: dict[tuple[str, str, str], Decimal] = {}
    sec_currency: dict[str, str] = {}
    sec_errors: list[str] = []
    user_agent = os.environ.get("SEC_EDGAR_USER_AGENT", "")
    if user_agent:
        from app.services.edgar import EDGARService

        edgar = EDGARService(user_agent, _NoCache())  # type: ignore[arg-type]
        try:
            for _symbol, cnpj, sec_ticker, presentation, _why in SCALE_PANEL:
                if presentation != "BRL" or not sec_ticker:
                    continue
                norm = normalize_cnpj(cnpj)
                try:
                    payload = await edgar.get_fundamentals_long(sec_ticker)
                except Exception as exc:
                    sec_errors.append(f"{sec_ticker} : {type(exc).__name__} {exc}")
                    continue
                sec_currency[norm] = str(payload.get("currency") or "?")
                for concept, series in (payload.get("concepts") or {}).items():
                    for point in series.get("series") or []:
                        end = str(point.get("period_end") or point.get("end") or "")[:10]
                        value = point.get("value")
                        if not end or value is None:
                            continue
                        try:
                            sec[(norm, concept, end)] = Decimal(str(value))
                        except InvalidOperation:
                            continue
        finally:
            await edgar.close()
    else:
        sec_errors.append(
            "SEC_EDGAR_USER_AGENT absente : le contrôle BRL contre BRL n'a pas été fait"
        )

    out += [
        "",
        f"appels au service yfinance émis par cette mesure : {yahoo_calls}",
        f"émetteurs interrogés chez la SEC (20-F en réaux) : {len(sec_currency)} "
        f"— devises de présentation servies : {sec_currency or 'aucune'}",
    ]
    if errors:
        out += ["", "Erreurs côté yfinance :"] + [f"  - {e}" for e in errors]
    if sec_errors:
        out += ["", "Erreurs côté SEC :"] + [f"  - {e}" for e in sec_errors]

    out += [
        "",
        "## CVM contre les deux sources, À LA MÊME DATE DE CLÔTURE",
        "",
        "La date est IMPOSÉE des deux côtés, jamais « la plus récente » :",
        "comparer deux exercices différents rendrait un écart qui n'aurait rien à",
        "voir avec l'échelle.",
        "",
        "| symbole | concept | clôture | CVM (BRL) | yfinance | rapport | SEC (BRL) | rapport |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    yahoo_ratios: list[float] = []
    sec_ratios: list[float] = []
    for symbol, cnpj, _tic, _cur, _why in SCALE_PANEL:
        norm = normalize_cnpj(cnpj)
        for concept in SCALE_CONCEPTS:
            for (n, c, end) in sorted(k for k in cvm if k[0] == norm and k[1] == concept):
                ours = cvm[(n, c, end)]
                y = yahoo_amount(frames, norm, concept, end)
                s = sec.get((norm, concept, end))
                y_txt, y_ratio_txt = "absent", "—"
                if y is not None:
                    y_txt = f"{y:,.0f}"
                    if float(y):
                        r = float(ours) / float(y)
                        yahoo_ratios.append(r)
                        y_ratio_txt = f"x{r:.4f}"
                s_txt, s_ratio_txt = "absent", "—"
                if s is not None:
                    s_txt = f"{s:,.0f}"
                    if float(s):
                        r = float(ours) / float(s)
                        sec_ratios.append(r)
                        s_ratio_txt = f"**x{r:.4f}**"
                out.append(
                    f"| {symbol} | `{concept}` | {end} | {ours:,.0f} | {y_txt} | "
                    f"{y_ratio_txt} | {s_txt} | {s_ratio_txt} |"
                )

    out += [
        "",
        "## LE NOMBRE D'ACTIONS EST LE PIÈGE, et il était censé être le témoin",
        "",
        "`composicao_capital` porte des DÉNOMBREMENTS et **n'a aucune colonne",
        "`ESCALA_MOEDA`**. Ce fichier avait donc été retenu comme le seul poste",
        "sans question d'échelle — le témoin qui devait séparer un défaut de",
        "facteur d'un défaut d'appariement. La mesure dit l'inverse : **c'est le",
        "seul endroit de l'archive où l'échelle est INCONNAISSABLE.**",
        "",
        "| symbole | CVM `composicao_capital` | source indépendante | rapport |",
        "|---|---:|---:|---:|",
    ]
    share_ratios: list[tuple[str, float]] = []
    for symbol, cnpj, _tic, presentation, _why in SCALE_PANEL:
        norm = normalize_cnpj(cnpj)
        raw = cnpj_present.get(norm, "")
        count = shares.get(raw)
        reference: Decimal | None = None
        for end in sorted({k[2] for k in sec if k[0] == norm}, reverse=True):
            reference = sec.get((norm, SHARES_FILE_CONCEPT, end))
            if reference is not None:
                break
        if reference is None:
            info = frames.get((norm, "info"))
            if isinstance(info, dict) and info.get("sharesOutstanding"):
                try:
                    reference = Decimal(str(info["sharesOutstanding"]))
                except InvalidOperation:
                    reference = None
        if count is None:
            out.append(f"| {symbol} | absent | — | — |")
            continue
        if reference is None or not float(reference):
            out.append(f"| {symbol} | {count:,} | absente | — |")
            continue
        ratio = float(reference) / float(count)
        share_ratios.append((symbol, ratio))
        out.append(f"| {symbol} | {count:,} | {reference:,.0f} | **x{ratio:.1f}** |")
    if share_ratios:
        out += [
            "",
            "Rapports mesurés : "
            + ", ".join(f"{s} x{r:.1f}" for s, r in share_ratios)
            + ".",
            "",
            "Deux de ces quatre rapports ne sont PAS comparables et il faut le dire :",
            "`sharesOutstanding` de Yahoo sur `PETR4.SA` rend **une classe** (5,45 Md",
            "de préférentielles) là où la CVM rend le capital TOTAL (12,89 Md, ON +",
            "PN) — d'où le x0,4, qui n'est pas une échelle ; et la série SEC de",
            "Bradesco est elle-même mille fois trop grande (10 577 **milliards**",
            "d'actions), donc son x998 ne prouve rien sur la CVM. Un contrôle qui",
            "confondrait ces deux cas avec les deux autres serait un contrôle qui",
            "mesure sa propre référence.",
        ]

    # LE contrôle décisif, et il est INTERNE à l'archive : la CVM publie
    # elle-même le bénéfice par action. Le quotient `résultat / nombre d'actions`
    # doit tomber dans l'ordre de grandeur du BPA publié. Un facteur mille dit
    # alors que le dénombrement est en milliers — sans aucune source externe,
    # donc sans qu'on puisse suspecter la référence.
    eps: dict[str, Decimal] = {}
    net: dict[str, Decimal] = {}
    for scope in ("con", "ind"):
        for row in stream_rows(archive, "DRE", scope, year):
            cnpj = row["CNPJ_CIA"]
            if keep.get(cnpj) != row["VERSAO"] or row["ORDEM_EXERC"] != LAST:
                continue
            if row["CD_CONTA"] == "3.99.01.01" and row["DS_CONTA"].strip().upper() == "ON":
                value = parse_amount(row["VL_CONTA"])
                if value is not None and value != 0:
                    eps.setdefault(cnpj, value)
            for code, label in ACCOUNT_MAP["net_income"][0][1]:
                if row["CD_CONTA"] == code and row["DS_CONTA"] == label:
                    factor = scale_factor(row)
                    value = parse_amount(row["VL_CONTA"])
                    if factor is not None and value is not None and value != 0:
                        net.setdefault(cnpj, value * factor)

    units = 0
    thousands = 0
    neither = 0
    examples_thousands: list[str] = []
    examples_units: list[str] = []
    for cnpj, count in shares.items():
        if count <= 0 or cnpj not in eps or cnpj not in net:
            continue
        implied = Decimal(net[cnpj]) / Decimal(count)
        ratio = abs(float(implied) / float(eps[cnpj]))
        if 0.2 <= ratio <= 5.0:
            units += 1
            if len(examples_units) < 6:
                examples_units.append(f"{denom_of.get(normalize_cnpj(cnpj), cnpj)[:34]} (x{ratio:.2f})")
        elif 200.0 <= ratio <= 5000.0:
            thousands += 1
            if len(examples_thousands) < 6:
                examples_thousands.append(
                    f"{denom_of.get(normalize_cnpj(cnpj), cnpj)[:34]} (x{ratio:.0f})"
                )
        else:
            neither += 1
    total_tested = units + thousands + neither

    out += [
        "",
        "### Le contrôle DÉCISIF, et il est INTERNE à l'archive",
        "",
        "La CVM publie elle-même le bénéfice par action (`3.99.01.01 ON`). Le",
        "quotient `résultat net ÷ nombre d'actions` doit donc tomber dans l'ordre",
        "de grandeur de ce BPA. Un facteur mille dit que le dénombrement est en",
        "milliers — **sans aucune source externe**, donc sans qu'on puisse",
        "suspecter la référence plutôt que la donnée. Le rapport n'est pas exact",
        "(le BPA est par action ORDINAIRE, le capital compte aussi les",
        "préférentielles), mais 1 et 1 000 ne se confondent pas.",
        "",
        f"| émetteurs testés (BPA `ON` **et** résultat **et** capital) | {total_tested} |",
        "|---|---:|",
        f"| quotient de l'ordre du BPA → capital **à l'unité** | {units} |",
        f"| quotient mille fois le BPA → capital **en milliers** | {thousands} |",
        f"| ni l'un ni l'autre (classes, pertes, capital nul) | {neither} |",
        "",
        f"Exemples à l'unité : {', '.join(examples_units) or 'aucun'}",
        "",
        f"Exemples en milliers : {', '.join(examples_thousands) or 'aucun'}",
        "",
        "**Les deux régimes coexistent dans le même millésime, dans le même",
        "fichier, sans colonne pour les distinguer.**",
        "",
        "**Conséquence, et elle est doctrinale** : `shares_outstanding_end` SORT de",
        "la correspondance. Le rattraper demanderait une règle d'ordre de grandeur",
        "— « si le nombre paraît trop petit, multiplier par mille » — c'est-à-dire",
        "exactement l'**heuristique d'absurdité** que le dépôt proscrit de",
        "`/governance` au screener. Et le rattraper PAR LE BPA serait pire : on",
        "dériverait l'unité d'un poste depuis un autre poste dont l'unité n'est pas",
        "garantie non plus, sur une ligne LIBRE (`ST_CONTA_FIXA = 'N'`).",
        "",
        "Un facteur 1 000 sur un nombre d'actions est un facteur 1 000 sur tout BPA",
        "et toute capitalisation qui en dériverait — et il est **plausible** : un",
        "capital de 4,3 millions d'actions ne choque personne. C'est la signature",
        "exacte du défaut que ce chantier existe pour éviter.",
        "",
        "Le témoin sans échelle, lui, n'existe pas dans cette archive : les dix-huit",
        "autres CSV portent tous `ESCALA_MOEDA`, celui-ci est le seul sans — et",
        "c'est précisément le seul dont les valeurs ne sont pas homogènes.",
    ]

    out += ["", "## Lecture"]
    if sec_ratios:
        worst = max(sec_ratios, key=lambda r: abs(r - 1.0))
        out += [
            "",
            f"rapports CVM / SEC comparables : {len(sec_ratios)}, "
            f"écart le plus grand à 1,00 : **x{worst:.4f}**",
        ]
    if yahoo_ratios:
        out += [
            "",
            f"rapports CVM / yfinance comparables : {len(yahoo_ratios)}, "
            f"de x{min(yahoo_ratios):.4f} à x{max(yahoo_ratios):.4f}",
        ]
    out += [
        "",
        "**yfinance n'est PAS une source en réaux, et c'est la mesure qui le dit.**",
        "Les rapports CVM / yfinance ne sont pas des puissances de dix mais des",
        "taux de change : x4,8413 pour Petrobras ET pour Vale à la clôture du",
        "2023-12-31, x6,1923 pour les deux au 2024-12-31 — soit le BRL/USD de ces",
        "deux dates, IDENTIQUE à la quatrième décimale chez deux émetteurs sans",
        "rapport. Deux sociétés indépendantes ne peuvent pas partager un facteur",
        "d'échelle à quatre décimales ; elles peuvent partager un cours de change.",
        "Yahoo sert donc ces états en dollars, et le confronter en réaux aurait",
        "conclu à tort que la CVM se trompe d'un facteur.",
        "",
        "**Le contrôle qui tranche est celui des deux banques, BRL contre BRL** :",
        "leurs 20-F sont déposés en réaux, donc les companyfacts SEC servent la",
        "même devise que la CVM, sur le même exercice, par un chemin entièrement",
        "distinct (XBRL `ifrs-full` contre CSV normalisé).",
        "",
        "Un rapport de **x1,00** dit que l'échelle est bien lue. Un rapport de",
        "**x1 000** ou **x0,001** dirait qu'elle est supposée. Un rapport voisin de",
        "1 sans l'être (x1,02) ne serait PAS un défaut d'échelle mais un écart de",
        "périmètre ou de retraitement, et il faudrait le nommer comme tel plutôt",
        "que de le corriger.",
    ]
    return out


# ---------------------------------------------------------------------------
# `match` — l'appariement, et ce qui le PROUVE
# ---------------------------------------------------------------------------

# B3 publie, dans UNE réponse par société, tout ce qu'il faut : les CODES DE
# NÉGOCIATION (`code` et `otherCodes`, chacun avec son ISIN), le `cnpj` et le
# `codeCVM`. Trois identifiants écrits côte à côte par la place, dont deux que
# la CVM écrit aussi dans son propre index. C'est le seul type de preuve que
# `docs/cik-entite-vide.md` accepte : un champ écrit par l'autorité À CÔTÉ de
# l'identifiant, jamais une comparaison de libellés.
B3_INITIAL = (
    "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/"
    "CompanyCall/GetInitialCompanies/{payload}"
)
B3_DETAIL = (
    "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/"
    "CompanyCall/GetDetail/{payload}"
)
B3_PAGE_SIZE = 120

# Pas de limiteur partagé pour B3 : ce n'est ni la SEC, ni la FINRA, ni la CFTC,
# et la règle du dépôt est « un limiteur par régulateur, sans exception de
# commodité ». Faute d'en avoir un, la mesure s'auto-borne par une pause
# explicite et **écrit le nombre d'appels émis dans sa sortie**.
B3_DELAY_SECONDS = 0.20


def b3_get(url_template: str, body: dict[str, Any]) -> Any:
    """Un appel B3. Deux pièges de transport, tous deux mesurés, pas supposés.

    1. **`GetDetail` rend du JSON DOUBLEMENT encodé** — un `json.loads` rend une
       `str`, pas un `dict`. Sans le second `loads`, chaque réponse passait le
       `try` sans lever et ressortait sans `cnpj` : **709 requêtes émises pour
       0 appariement, et zéro erreur signalée.** Un faux vert exact, que seule
       la relecture du type a attrapé. `GetInitialCompanies`, lui, rend un objet.
    2. **Le jeu de caractères n'est pas le même d'un point d'entrée à l'autre** :
       `GetInitialCompanies` annonce `utf-8`, `GetDetail` sert du `ISO-8859-1`.
       Il est donc lu dans l'en-tête et jamais présumé — un `decode("utf-8")` en
       dur mutile « PETRÓLEO » ou lève selon l'octet.
    """
    payload = base64.b64encode(
        json.dumps(body, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")
    request = urllib.request.Request(
        url_template.format(payload=payload),
        headers={"Accept": "application/json", "User-Agent": "finterminal-phase0"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        text = response.read().decode(charset, errors="replace")
    decoded = json.loads(text)
    if isinstance(decoded, str):
        decoded = json.loads(decoded)
    return decoded


def fetch_b3_registry() -> tuple[list[dict[str, Any]], int]:
    """L'annuaire B3 complet, et le nombre de requêtes qu'il a coûté."""
    first = b3_get(B3_INITIAL, {"language": "pt-br", "pageNumber": 1, "pageSize": B3_PAGE_SIZE})
    total_pages = int(first["page"]["totalPages"] or 1)
    results = list(first.get("results") or [])
    calls = 1
    for page in range(2, total_pages + 1):
        payload = b3_get(
            B3_INITIAL,
            {"language": "pt-br", "pageNumber": page, "pageSize": B3_PAGE_SIZE},
        )
        results += list(payload.get("results") or [])
        calls += 1
    return results, calls


def normalize_cnpj(raw: str) -> str:
    """CNPJ sur 14 chiffres, zéros de tête COMPRIS.

    Piège mesuré : B3 sert le CNPJ de Banco do Brasil comme `"191"`, la CVM
    comme `"00.000.000/0001-91"`. Un `re.sub(r"\\D", "")` des deux côtés donne
    `191` contre `00000000000191` — deux chaînes différentes pour le même
    numéro, donc un appariement manqué en silence. Le zéro-remplissage à 14 est
    ce qui referme ce cas.
    """
    return digits(raw).rjust(14, "0") if digits(raw) else ""


# La classe d'un code de négociation B3 se lit sur son SUFFIXE NUMÉRIQUE, et
# c'est une convention publiée par la place, pas une heuristique de nom :
#   3 = ordinaire (ON), 4 à 8 = préférentielle (PN, PNA…), 11 = unit ou fonds,
#   31 à 39 = BDR (certificat de dépôt d'un titre ÉTRANGER).
# Un BDR n'a pas de comptes à la CVM : l'émetteur est étranger. Un fonds
# immobilier (FII) non plus : il ne dépose pas de DFP de société. Les compter au
# dénominateur de l'appariement ferait passer un périmètre exact pour un trou.
BDR_SUFFIX_RE = re.compile(r"3[1-9]$")
SHARE_SUFFIX_RE = re.compile(r"(3|4|5|6|7|8|9|10|11)$")


def symbol_base(symbol: str) -> str:
    return symbol.upper().removesuffix(".SA")


def classify_code(base: str) -> str:
    """La famille d'un code de négociation B3, lue sur son suffixe numérique.

    Convention PUBLIÉE par la place, pas une heuristique : `3` ordinaire, `4` à
    `8` préférentielle, `11` unit ou part de fonds, `31` à `39` BDR.
    """
    if BDR_SUFFIX_RE.search(base):
        return "BDR (titre étranger)"
    if base.endswith("11"):
        return "unit ou part de fonds (suffixe 11)"
    if re.search(r"[3-8]$", base):
        return "action (suffixe 3 à 8)"
    return "autre"


async def measure_match(
    archive: Path, limit: int = 0, cache_file: Path | None = None
) -> list[str]:
    import time

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    year = archive_year(archive)
    keep = latest_versions(archive, year)

    # Le côté CVM : les émetteurs qui ont DÉPOSÉ, indexés par leurs deux
    # identifiants. C'est le point de départ, et le sens compte — partir de
    # l'univers ferait payer une requête par BDR et par fonds.
    cvm_name_by_cnpj: dict[str, str] = {}
    cvm_name_by_code: dict[int, str] = {}
    cvm_code_of_cnpj: dict[str, int] = {}
    for row in stream_index(archive, year):
        if keep.get(row["CNPJ_CIA"]) != row["VERSAO"]:
            continue
        cnpj = normalize_cnpj(row["CNPJ_CIA"])
        cvm_name_by_cnpj[cnpj] = row["DENOM_CIA"]
        try:
            code = int(row["CD_CVM"])
        except (TypeError, ValueError):
            continue
        cvm_name_by_code[code] = row["DENOM_CIA"]
        cvm_code_of_cnpj[cnpj] = code

    codes = sorted(cvm_name_by_code)
    if limit:
        codes = codes[:limit]

    # Une requête B3 par déposant CVM. Chaque réponse porte les codes de
    # négociation ET le CNPJ : c'est l'appariement et sa preuve dans le même
    # paquet.
    calls = 0
    detail_by_code: dict[int, dict[str, Any]] = {}
    detail_errors: list[str] = []
    cached: dict[str, Any] = {}
    if cache_file and cache_file.exists():
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
    for code in codes:
        key = str(code)
        if key in cached:
            payload = cached[key]
        else:
            try:
                payload = b3_get(B3_DETAIL, {"codeCVM": key, "language": "pt-br"})
                calls += 1
            except Exception as exc:
                calls += 1
                detail_errors.append(f"codeCVM {code} : {type(exc).__name__}")
                time.sleep(B3_DELAY_SECONDS)
                continue
            cached[key] = payload
            time.sleep(B3_DELAY_SECONDS)
        if isinstance(payload, dict) and payload.get("cnpj"):
            detail_by_code[code] = payload
    if cache_file:
        cache_file.write_text(json.dumps(cached), encoding="utf-8")

    # Codes de négociation → CNPJ, avec la CONCORDANCE des deux identifiants.
    ticker_to_cnpj: dict[str, str] = {}
    concordant = 0
    discordant: list[tuple[int, str, str]] = []
    no_quotation: list[int] = []
    for code, detail in detail_by_code.items():
        cnpj = normalize_cnpj(str(detail.get("cnpj") or ""))
        name_by_code = cvm_name_by_code.get(code, "")
        name_by_cnpj = cvm_name_by_cnpj.get(cnpj, "")
        if not cnpj or cnpj not in cvm_name_by_cnpj or name_by_code != name_by_cnpj:
            discordant.append((code, name_by_code, name_by_cnpj or "absent de l'index CVM"))
            continue
        concordant += 1
        tickers = {str(detail.get("code") or "").strip().upper()}
        for other in detail.get("otherCodes") or []:
            tickers.add(str(other.get("code") or "").strip().upper())
        found = False
        for ticker in tickers:
            # Les codes de débenture (`PETR-DEB62`) ne sont pas des actions.
            if not ticker or not ticker.isalnum():
                continue
            ticker_to_cnpj[ticker] = cnpj
            found = True
        if not found:
            no_quotation.append(code)

    engine = create_async_engine(async_database_url(), pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text(
                    "select symbol, name, delisted from universe "
                    "where mic = 'BVMF' order by symbol"
                )
            )
            universe = [tuple(r) for r in result.fetchall()]
    finally:
        await engine.dispose()

    alive = [(s, n) for s, n, d in universe if not d]
    all_bases = {symbol_base(s): d for s, _n, d in universe}

    matched: list[tuple[str, str, str]] = []
    by_family: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # [appariées, total]
    unmatched_other: list[str] = []
    for symbol, _name in alive:
        base = symbol_base(symbol)
        family = classify_code(base)
        by_family[family][1] += 1
        cnpj = ticker_to_cnpj.get(base)
        if cnpj:
            matched.append((symbol, cnpj, cvm_name_by_cnpj[cnpj]))
            by_family[family][0] += 1
        elif not BDR_SUFFIX_RE.search(base):
            unmatched_other.append(symbol)

    # Le dénominateur HONNÊTE : les lignes qui PEUVENT porter des comptes
    # brésiliens. Un BDR est le certificat d'un titre ÉTRANGER — son émetteur ne
    # dépose rien à la CVM, et le compter au dénominateur ferait passer un
    # périmètre exact pour un trou.
    bdr_lines = [s for s, _n in alive if BDR_SUFFIX_RE.search(symbol_base(s))]
    eligible = len(alive) - len(bdr_lines)
    issuers_matched = {cnpj for _s, cnpj, _n in matched}

    # L'autre moitié de la mesure, et elle sépare DEUX causes qu'un taux unique
    # confondrait : un déposant CVM coté que nous n'atteignons pas, est-ce la
    # source qui manque, ou NOTRE inventaire ?
    listed_absent: list[tuple[str, str]] = []
    listed_delisted: list[tuple[str, str]] = []
    listed_reached = 0
    for code, detail in detail_by_code.items():
        cnpj = normalize_cnpj(str(detail.get("cnpj") or ""))
        if cnpj not in cvm_name_by_cnpj:
            continue
        tickers = {str(detail.get("code") or "").strip().upper()}
        for other in detail.get("otherCodes") or []:
            tickers.add(str(other.get("code") or "").strip().upper())
        tickers = {t for t in tickers if t and t.isalnum()}
        if not tickers:
            continue
        present = {t: all_bases[t] for t in tickers if t in all_bases}
        if not present:
            listed_absent.append((", ".join(sorted(tickers)), cvm_name_by_cnpj[cnpj]))
        elif all(present.values()):
            listed_delisted.append((", ".join(sorted(present)), cvm_name_by_cnpj[cnpj]))
        else:
            listed_reached += 1

    out: list[str] = [
        "# L'appariement CNPJ ↔ symbole Yahoo, et ce qui le PROUVE",
        "",
        f"archive                            : {archive.name}",
        f"exercice de l'index                : {year}",
        f"déposants CVM du millésime         : {len(cvm_name_by_code)}",
        f"requêtes émises vers B3            : {calls} (sans clé, sans compte, "
        f"pause de {B3_DELAY_SECONDS:.2f} s)",
        f"réponses B3 exploitables           : {len(detail_by_code)}",
        f"erreurs réseau B3                  : {len(detail_errors)}",
        "",
        f"lignes `universe` sur BVMF         : {len(universe)}",
        f"dont non radiées                   : {len(alive)}",
        f"dont BDR (suffixe 31 à 39)         : {len(bdr_lines)}",
        f"**dénominateur éligible**          : {eligible}",
        "",
        "## Le résultat",
        "",
        "| issue | lignes | % de l'éligible |",
        "|---|---:|---:|",
    ]

    def row(label: str, n: int) -> str:
        pct = 100.0 * n / eligible if eligible else 0.0
        return f"| {label} | {n} | {pct:.1f} % |"

    out += [
        row("**appariées, les DEUX identifiants concordent**", len(matched)),
        row("non appariées, hors BDR", len(unmatched_other)),
        "",
        f"émetteurs CVM distincts atteints : **{len(issuers_matched)}** sur "
        f"{len(cvm_name_by_code)} déposants du millésime "
        f"({100.0 * len(issuers_matched) / len(cvm_name_by_code):.1f} %)",
        "",
        "### Par FAMILLE de code — le taux unique cachait trois populations",
        "",
        "| famille | lignes vivantes | appariées | % |",
        "|---|---:|---:|---:|",
    ]
    for family, (hit, total) in sorted(by_family.items(), key=lambda kv: -kv[1][1]):
        pct = 100.0 * hit / total if total else 0.0
        out.append(f"| {family} | {total} | {hit} | {pct:.1f} % |")
    out += [
        "",
        "Une part de fonds (suffixe 11) n'est pas une action : un FII ou un ETF ne",
        "dépose pas de DFP de société. Les ranger au dénominateur de",
        "l'appariement mesurerait notre univers, pas la source.",
        "",
        "### Et dans l'autre sens — la source ou NOTRE inventaire ?",
        "",
        "Un taux unique confondrait deux causes. Pour chaque déposant CVM que B3",
        "dit coté, le code de négociation est-il dans `universe` ?",
        "",
        f"  déposants cotés que nous atteignons (au moins une ligne vivante) : {listed_reached}",
        f"  déposants cotés dont TOUTES nos lignes sont marquées radiées     : {len(listed_delisted)}",
        f"  déposants cotés totalement ABSENTS de `universe`                 : {len(listed_absent)}",
        "",
        "Les deux dernières catégories sont des trous de **notre** inventaire, pas",
        "de la CVM — et `docs/phase0/screener-hors-us.md` §2.4 a déjà mesuré que",
        "`universe.delisted` n'est pas fiable (`RPS.L`, racheté en 2023, y est",
        "`false`). Ici le défaut joue dans l'autre sens : des sociétés bien cotées",
        "et bien déposantes que notre univers ignore ou a enterrées.",
        "",
        "## La preuve, et pourquoi ce n'est PAS une heuristique de nom",
        "",
        "Chaque appariement repose sur **une seule réponse de B3** qui porte, côte",
        "à côte : les codes de négociation (`code`, `otherCodes`), le `cnpj` et le",
        "`codeCVM`. La CVM écrit les deux derniers dans son propre index. Le",
        "contrôle est donc que **les deux autorités désignent la même société par",
        "leurs deux identifiants** :",
        "",
        f"  déposants où `codeCVM` et `cnpj` désignent la MÊME dénomination : {concordant}",
        f"  déposants en DÉSACCORD, ÉCARTÉS                                : {len(discordant)}",
        f"  déposants sans aucun code de négociation coté                  : {len(no_quotation)}",
        "",
        "**Un désaccord n'est pas tranché, il est écarté.** C'est la règle de",
        "`docs/cik-entite-vide.md` : deux entités peuvent porter un nom identique",
        "au caractère près, et l'une être la mauvaise.",
        "",
        "### Le contre-exemple qui interdit la voie courte",
        "",
        "La première version de cette mesure dérivait l'émetteur de la RACINE du",
        "symbole Yahoo (`PETR4.SA` → `PETR`) et la cherchait dans",
        "`issuingCompany`. C'est faux, et mesuré faux : dans l'annuaire B3,",
        "**`EMBR` est « EMBRAST INDÚSTRIA E COMÉRCIO »** (`marketIndicator` 99,",
        "enregistrée et non cotée), pas Embraer. La racine n'est pas une clé :",
        "1 604 des 3 525 entrées de l'annuaire portent une racine sans être",
        "cotées.",
        "",
        "Et **`EMBR3` n'existe pas** : Embraer cote `EMBJ3` (ISIN",
        "`BREMBJACNOR1`), mesuré le 2026-09-20 par `GetDetail`, par l'indice",
        "IBRA et par l'échec de yfinance. La ligne `EMBR3.SA` vient de l'amont",
        "FinanceDatabase, avec l'ISIN de l'ADR. La voie courte aurait donc servi",
        "les comptes d'EMBRAST sous un symbole qui n'est pas un code de",
        "négociation B3 (cf. `docs/phase0/b3-api.md` §2.4).",
        "",
        "Second piège, refermé : **le CNPJ doit être ZÉRO-REMPLI à 14 chiffres.**",
        "B3 sert celui de Banco do Brasil comme `191`, la CVM comme",
        "`00.000.000/0001-91`. Sans remplissage, `BBAS3` sortait de l'appariement",
        "par le CNPJ — il n'était retenu que par le code CVM, donc sans son",
        "second témoin.",
    ]

    if discordant:
        out += [
            "",
            "### Les déposants écartés pour désaccord",
            "",
            "| codeCVM | nom par code CVM | nom par CNPJ |",
            "|---|---|---|",
        ]
        for code, a, b in discordant[:40]:
            out.append(f"| {code} | {a} | {b} |")
        if len(discordant) > 40:
            out.append(f"| … | {len(discordant) - 40} autres | |")

    out += [
        "",
        "## Échantillon d'appariements",
        "",
        "| symbole | CNPJ | dénomination CVM |",
        "|---|---|---|",
    ]
    for symbol, cnpj, name in matched[:30]:
        out.append(f"| {symbol} | `{cnpj}` | {name} |")

    out += [
        "",
        "## Les non appariés",
        "",
        f"BDR, hors dénominateur ({len(bdr_lines)}) : "
        + ", ".join(bdr_lines[:25])
        + (" …" if len(bdr_lines) > 25 else ""),
        "",
        f"hors BDR et non appariées ({len(unmatched_other)}) : "
        + ", ".join(unmatched_other[:60])
        + (" …" if len(unmatched_other) > 60 else ""),
    ]
    if listed_absent:
        out += [
            "",
            "### Déposants CVM cotés ABSENTS de `universe`",
            "",
            "| codes de négociation B3 | dénomination CVM |",
            "|---|---|",
        ]
        for tickers, name in sorted(listed_absent)[:40]:
            out.append(f"| {tickers} | {name} |")
        if len(listed_absent) > 40:
            out.append(f"| … | {len(listed_absent) - 40} autres |")
    if listed_delisted:
        out += [
            "",
            "### Déposants CVM cotés que `universe` croit RADIÉS",
            "",
            "| codes de négociation B3 | dénomination CVM |",
            "|---|---|",
        ]
        for tickers, name in sorted(listed_delisted)[:40]:
            out.append(f"| {tickers} | {name} |")
        if len(listed_delisted) > 40:
            out.append(f"| … | {len(listed_delisted) - 40} autres |")
    if detail_errors:
        out += ["", "Erreurs réseau B3 :"] + [f"  - {e}" for e in detail_errors[:20]]
    return out


# ---------------------------------------------------------------------------
# `depth` — la profondeur réellement servie
# ---------------------------------------------------------------------------


# Les cinq concepts dont dépendent les neuf colonnes de ratio du screener. Si la
# liste blanche de couples tient sur ces cinq depuis 2010, elle tient pour le
# screener ; si elle lâche sur un millésime ancien, la profondeur annoncée est
# fausse et le CAGR 5 ans avec elle.
DEPTH_CONCEPTS: tuple[str, ...] = (
    "revenues",
    "net_income",
    "assets",
    "stockholders_equity",
    "operating_cash_flow",
    "assets_current",
    "liabilities_current",
    "long_term_debt",
    "operating_income",
)


def measure_depth(archives: tuple[Path, ...]) -> list[str]:
    needed: dict[str, set[Pair]] = defaultdict(set)
    for concept in DEPTH_CONCEPTS:
        for statement, pairs in ACCOUNT_MAP[concept]:
            needed[statement].update(pairs)

    out: list[str] = [
        "# La profondeur réellement servie, et la liste blanche à l'épreuve du temps",
        "",
        "La question n'est pas « combien de millésimes existent » —",
        "`docs/phase0/screener-hors-us.md` l'a déjà mesuré à seize — mais **si la",
        "correspondance tient sur les anciens.** Un plan de comptes qui a changé en",
        "2013 ferait tomber la couverture des millésimes anciens sans rien casser,",
        "et le CAGR 5 ans annoncé serait faux.",
        "",
        "| millésime | émetteurs | exercices | " + " | ".join(f"`{c}`" for c in DEPTH_CONCEPTS) + " |",
        "|---" * (3 + len(DEPTH_CONCEPTS)) + "|",
    ]
    all_ends: set[str] = set()
    all_issuers: set[str] = set()
    years_by_issuer: dict[str, set[str]] = defaultdict(set)
    for archive in archives:
        year = archive_year(archive)
        keep = latest_versions(archive, year)
        per_statement: dict[str, dict[tuple[str, str, str, str], Decimal]] = {}
        for statement in sorted(needed):
            values, _scope, _scales = collect_statement(
                archive, statement, year, keep, frozenset(needed[statement])
            )
            per_statement[statement] = values
        ends: set[str] = set()
        last_end_of: dict[str, str] = {}
        for values in per_statement.values():
            for (cnpj, _code, _label, end) in values:
                ends.add(end)
                if end > last_end_of.get(cnpj, ""):
                    last_end_of[cnpj] = end
        counts: list[int] = []
        for concept in DEPTH_CONCEPTS:
            who: set[str] = set()
            for statement, pairs in ACCOUNT_MAP[concept]:
                values = per_statement.get(statement, {})
                for cnpj, ref in last_end_of.items():
                    if cnpj in who:
                        continue
                    for code, label in pairs:
                        if (cnpj, code, label, ref) in values:
                            who.add(cnpj)
                            break
            counts.append(len(who))
        all_ends |= ends
        all_issuers |= set(keep)
        for cnpj in keep:
            years_by_issuer[cnpj] |= {e[:4] for e in ends}
        cells = " | ".join(str(c) for c in counts)
        out.append(f"| {year} | {len(keep)} | {len(ends)} | {cells} |")

    out += [
        "",
        f"millésimes lus                                     : {len(archives)}",
        f"dates de fin d'exercice distinctes, tous millésimes : {len(all_ends)}",
        f"émetteurs distincts, tous millésimes               : {len(all_issuers)}",
        f"années d'exercice couvertes                        : "
        f"{min(e[:4] for e in all_ends)} → {max(e[:4] for e in all_ends)} "
        f"({len({e[:4] for e in all_ends})} années)",
        "",
        "Chaque millésime porte DEUX exercices (`ÚLTIMO` et `PENÚLTIMO`) : seize",
        "millésimes ne donnent donc pas seize exercices mais dix-sept, le",
        "recouvrement servant de contrôle plutôt que de profondeur — et c'est",
        "aussi ce qui permet de voir un RETRAITEMENT, exactement comme les trois",
        "ans de comparatifs d'un 10-K côté SEC.",
    ]
    return out


# ---------------------------------------------------------------------------


async def amain() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("inventory", "mapping", "scale", "match", "depth"))
    parser.add_argument("--out", required=True, help="fichier de sortie UTF-8")
    parser.add_argument("--archive", default="", help="un millésime `dfp_cia_aberta_<ANNÉE>.zip`")
    parser.add_argument("--archives", default="", help="plusieurs millésimes, séparés par des virgules")
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="borne le nombre de déposants interrogés chez B3 (`match`) — 0 = tous",
    )
    parser.add_argument(
        "--b3-cache",
        default="",
        help="fichier JSON où mémoriser les réponses B3, pour qu'une relecture "
        "n'émette aucun appel",
    )
    args = parser.parse_args()

    load_env_file()

    if args.mode == "depth":
        paths = tuple(Path(p.strip()) for p in args.archives.split(",") if p.strip())
        if not paths:
            raise SystemExit("--archives est obligatoire pour `depth`.")
        lines = measure_depth(paths)
    else:
        if not args.archive:
            raise SystemExit("--archive est obligatoire.")
        archive = Path(args.archive)
        if args.mode == "inventory":
            lines = measure_inventory(archive)
        elif args.mode == "mapping":
            lines = measure_mapping(archive)
        elif args.mode == "scale":
            lines = await measure_scale(archive)
        else:
            lines = await measure_match(
                archive, args.limit, Path(args.b3_cache) if args.b3_cache else None
            )

    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(amain())
