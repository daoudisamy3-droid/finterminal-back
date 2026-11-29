"""Assemble les états tels que présentés des titres suivis et les écrit (R34-1a).

Planifié (`presented_statements` dans `app/services/scheduled_refresh.py`) et
lançable à la main :

    python -m scripts.refresh_presented_statements                 # titres suivis
    python -m scripts.refresh_presented_statements --symbols EOG   # un titre
    python -m scripts.refresh_presented_statements --dry-run       # n'écrit rien
    python -m scripts.refresh_presented_statements --force         # relit tout

Périmètre : la watchlist et les positions ouvertes du portefeuille. Un titre
qui ne dépose pas à la SEC (AIXA.DE, 6525.T) est nommé et passé, ce n'est pas
un échec.

**Un titre dont le dernier dépôt annuel n'a pas changé n'est pas relu** : une
seule lecture de l'index de ses dépôts, puis `checked_on` avance. C'est ce qui
rend la cadence hebdomadaire tenable — relire cinq 20-F de RIO coûte 135 s
(R34-0, C6), pour un dépôt neuf par an.

**Un titre que la SEC ne sert pas garde sa ligne d'avant**, `checked_on`
compris : son âge monte, et le job sort en 1 pour que l'échec se voie. Les
autres titres sont écrits.

Codes de sortie : 0 fait, 1 au moins un titre en échec, 2 ni `EDGAR_IDENTITY`
ni `SEC_EDGAR_USER_AGENT` (la SEC refuse un client sans contact déclaré),
3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import os
import sys
import time
from datetime import date, datetime, timezone
from typing import Any, Callable
from xml.etree import ElementTree

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import PresentedStatements, WatchlistItem
from app.log_redaction import install_secret_redaction
from app.services.presented_statements import STATEMENTS, assemble

logger = logging.getLogger("refresh_presented_statements")

#: Les formulaires annuels lus, amendements exclus ; on garde celui du dépôt
#: le plus récent (un émetteur passé du 20-F au 10-K ne mélange pas les deux).
FORMS = ("10-K", "20-F", "40-F")
#: Cinq dépôts : 11 titres sur 13 ont ainsi cinq exercices (R34-0, C2).
N_FILINGS = 5
#: Depuis D76, une valeur n'est gardée que si un fait sans dimension la porte.
#: Le premier passage de production (2026-11-29 04:01 UTC) l'a précédée ; la
#: correction ne peut pas être déployée avant ce réveil (04:18 UTC).
READ_RULE_SINCE = datetime(2026, 11, 29, 4, 30, tzinfo=timezone.utc)
#: Depuis D78, chaque ligne assemblée porte `computed` : une ligne écrite sans
#: cette clé est relue une fois, quel que soit le jour du déploiement.
COMPUTED_MARK = '"computed":'
#: De même D79 : chaque ligne assemblée porte `units`.
UNITS_MARK = '"units":'

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_CONFIG = 2
EXIT_NO_DATABASE = 3


class NotAnSecFiler(Exception):
    """Le titre n'a pas de dépôt annuel à la SEC : ce n'est pas une panne."""


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


def _identity() -> str | None:
    return os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")


# --- lecture SEC (edgartools), injectée dans `run` pour que les tests la jouent --


def _num(v: Any) -> float | None:
    """Un nombre, ou `None` — jamais une valeur fabriquée."""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def _same(a: float, b: float) -> bool:
    base = max(abs(a), abs(b))
    return a == b or (base > 0 and abs(a - b) / base <= 1e-9)


def _plain_facts(x: Any) -> dict[str, dict[str, list[float]]]:
    """Les faits SANS dimension du dépôt : concept (forme `us-gaap_X`), période, valeurs."""
    out: dict[str, dict[str, list[float]]] = {}
    for rec in x.facts.query().to_dataframe().to_dict("records"):
        n = _num(rec.get("numeric_value"))
        if rec.get("is_dimensioned") or n is None:
            continue
        concept = str(rec.get("concept") or "").replace(":", "_", 1)
        out.setdefault(concept, {}).setdefault(str(rec.get("period_key")), []).append(n)
    return out


#: Une période est une colonne de l'état si au moins cette part du nombre de
#: lignes de la période la plus portée la porte aussi. CRWD, bilan du 10-K de
#: 2026 : 44 et 48 lignes pour les deux vraies colonnes, 10 au plus ailleurs.
COLUMN_SHARE = 0.5


def _columns(values: list[dict[str, float]]) -> set[str]:
    counts: dict[str, int] = {}
    for v in values:
        for k in v:
            counts[k] = counts.get(k, 0) + 1
    top = max(counts.values(), default=0)
    return {k for k, n in counts.items() if n >= COLUMN_SHARE * top}


def _document_units(instance: str | bytes) -> dict[str, str]:
    """Les unités déclarées par le document d'instance : identifiant -> `USD`,
    `shares`, `USD/shares`.

    Lues dans le DOCUMENT et non dans `XBRL.units` (D79) : edgartools 5.49.0
    cherche la première mesure avant la division, et rend le bénéfice par action
    d'EOG en `USD` (`docs/phase0/etats-presentes-devise.md`, U6)."""
    ns = "{http://www.xbrl.org/2003/instance}"
    root = ElementTree.fromstring(instance.encode("utf-8") if isinstance(instance, str) else instance)

    def measures(node: Any) -> str:
        return "*".join(m.text.strip().split(":", 1)[-1] for m in node.findall(f"{ns}measure") if m.text)

    out: dict[str, str] = {}
    for unit in root.iter(f"{ns}unit"):
        divide = unit.find(f"{ns}divide")
        if divide is None:
            name = measures(unit)
        else:
            num = divide.find(f"{ns}unitNumerator")
            den = divide.find(f"{ns}unitDenominator")
            top = measures(num) if num is not None else ""
            bottom = measures(den) if den is not None else ""
            name = f"{top}/{bottom}" if top and bottom else ""
        if name and unit.get("id"):
            out[unit.get("id")] = name
    return out


def _rows(
    items: list[dict[str, Any]],
    plain: dict[str, dict[str, list[float]]] | None = None,
    units: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Les lignes d'un état. Avec `plain` (D76), une valeur d'une ligne non
    ventilée HORS des colonnes de l'état n'est gardée que si un fait sans
    dimension du dépôt la porte.

    edgartools 5.49.0 remplit une ligne non ventilée avec des faits VENTILÉS
    quand elle n'a pas de fait propre à la date, et mêle au bilan les soldes
    d'autres tableaux : CRWD, primes d'émission au 2023-01-31 servies à 29,3 M$
    (l'ajustement d'un retraitement) au lieu de 2 612,7 M$. Mesuré
    (`docs/phase0/etats-presentes-faits.md`) : toutes les valeurs fausses sont
    hors des colonnes ; DANS une colonne, une valeur sans fait propre est la
    somme des lignes que l'état présente (EOG, chiffre d'affaires 2025 :
    22 582 M$ = quatre produits), qu'une règle stricte aurait effacée."""
    lines = []
    for it in items or []:
        values = {k: n for k, v in (it.get("values") or {}).items() if (n := _num(v)) is not None}
        lines.append((it, values))
    columns = _columns([v for it, v in lines if it.get("concept") and not it.get("is_dimension")])
    out = []
    for it, values in lines:
        computed: list[str] | None = None
        if plain is not None and not it.get("is_dimension"):
            facts = plain.get(it.get("concept") or "", {})
            published = {k for k, v in values.items() if any(_same(v, p) for p in facts.get(k, ()))}
            values = {k: v for k, v in values.items() if k in columns or k in published}
            # D78 : une valeur sans fait propre est la somme de la bibliothèque,
            # pas un chiffre publié (EOG, chiffre d'affaires 2021 : 18 642 puis
            # 19 669 M$, deux sommes de membres différents ; le total publié ne
            # bouge pas). L'assemblage ne la compare à rien.
            computed = [k for k in values if k not in published]
        row = {
            "concept": it.get("concept"),
            "label": it.get("label"),
            "level": it.get("level"),
            "abstract": bool(it.get("is_abstract")),
            "dimension": bool(it.get("is_dimension")),
            "total": bool(it.get("is_total")),
            "values": values,
            "preferred_signs": {k: s for k, s in (it.get("preferred_signs") or {}).items() if k in values},
        }
        if computed is not None:
            row["computed"] = computed
        if units is not None:
            refs = it.get("units") or {}
            row["units"] = {k: units.get(refs.get(k)) for k in values}
        out.append(row)
    return out


def _annual_filings(symbol: str) -> list[Any]:
    from edgar import Company

    from app.services.edgar import _is_company_not_found

    try:
        filings = Company(symbol).get_filings(form=list(FORMS), amendments=False)
    except Exception as exc:
        if _is_company_not_found(exc):
            raise NotAnSecFiler(symbol) from exc
        raise
    latest = filings.latest() if filings is not None else None
    if latest is None:
        raise NotAnSecFiler(symbol)
    return [f for f in filings if f.form == latest.form][:N_FILINGS]


def sec_latest(symbol: str) -> str:
    """Le numéro d'accès du dernier dépôt annuel : une lecture d'index."""
    return _annual_filings(symbol)[0].accession_no


def sec_read(symbol: str) -> dict[str, Any]:
    """Les cinq derniers dépôts annuels, chaque état tel que le dépôt le présente."""
    from edgar.xbrl import XBRL
    from edgar.xbrl.xbrl import XBRLAttachments

    same = _annual_filings(symbol)
    filings: list[dict[str, Any]] = []
    for f in same:
        rec: dict[str, Any] = {"accession_no": f.accession_no, "filing_date": str(f.filing_date)}
        t0 = time.perf_counter()
        try:
            x = XBRL.from_filing(f)
        except Exception as exc:  # noqa: BLE001 - la cause est journalisée, le dépôt écarté
            logger.warning("%s %s illisible : %s", symbol, f.accession_no, type(exc).__name__)
            x = None
        rec["seconds"] = round(time.perf_counter() - t0, 3)
        if x is None:
            rec["unreadable"] = True
            filings.append(rec)
            continue
        try:
            plain = _plain_facts(x)
        except Exception as exc:  # noqa: BLE001 - sans les faits, aucune valeur n'est vérifiable (D76)
            logger.warning("%s %s faits illisibles : %s", symbol, f.accession_no, type(exc).__name__)
            rec["unreadable"] = True
            filings.append(rec)
            continue
        try:
            units = _document_units(XBRLAttachments(f.attachments).get("instance").content)
        except Exception as exc:  # noqa: BLE001 - sans la table, les unités sont `null`, pas supposées
            logger.warning("%s %s unites illisibles : %s", symbol, f.accession_no, type(exc).__name__)
            units = {}
        rec["period_of_report"] = x.period_of_report
        rec["statements"] = {}
        for st in STATEMENTS:
            try:
                rec["statements"][st] = _rows(x.get_statement(st), plain, units)
            except Exception as exc:  # noqa: BLE001 - un état absent reste absent
                logger.warning("%s %s %s absent : %s", symbol, f.accession_no, st, type(exc).__name__)
        filings.append(rec)
    return {"form": same[0].form, "filings": filings}


# --- périmètre ----------------------------------------------------------------


async def tracked_symbols(session_factory: Any) -> list[str]:
    """La watchlist et les positions ouvertes, sans doublon, dans cet ordre."""
    from scripts.snapshot_estimates import portfolio_symbols

    async with session_factory() as session:
        watched = list((await session.execute(select(WatchlistItem.symbol))).scalars())
    held = await portfolio_symbols()
    return list(dict.fromkeys([*watched, *held]))


# --- écriture -----------------------------------------------------------------


async def _existing(session_factory: Any, symbol: str) -> str | None:
    """Le dernier dépôt lu, ou `None` si la ligne est à relire en entier.

    Une ligne calculée avant `READ_RULE_SINCE` a été lue sans la règle des faits
    sans dimension (D76) : elle est relue une fois, même si son dernier dépôt
    n'a pas changé — sinon le montant faux de CRWD resterait servi jusqu'au
    prochain dépôt annuel. De même une ligne écrite sans la marque `computed`
    (D78) : elle servirait encore le « retraité » d'EOG. Ou sans les unités
    (D79) : elle servirait des montants sans devise."""
    async with session_factory() as session:
        row = await session.get(PresentedStatements, symbol)
        if row is None:
            return None
        at = row.computed_at
        if at is not None and at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        written = row.statements or ""
        if at is None or at < READ_RULE_SINCE or COMPUTED_MARK not in written or UNITS_MARK not in written:
            return None
        return row.latest_accession


async def _touch(session_factory: Any, symbol: str, today: date) -> None:
    async with session_factory() as session:
        row = await session.get(PresentedStatements, symbol)
        row.checked_on = today
        await session.commit()


async def persist(
    session_factory: Any,
    symbol: str,
    data: dict[str, Any],
    statements: dict[str, Any],
    *,
    today: date,
    now: datetime,
) -> str:
    """Écrit les états du titre, en place s'il existe déjà. Rend `insert` ou `update`."""
    readable = [f for f in data["filings"] if "statements" in f]
    values = {
        "checked_on": today,
        "computed_on": today,
        "computed_at": now,
        "form": data["form"],
        "latest_accession": data["filings"][0]["accession_no"],
        "filings": json.dumps(
            [{k: f.get(k) for k in ("accession_no", "filing_date", "period_of_report", "seconds", "unreadable")
              if f.get(k) is not None} for f in data["filings"]],
            separators=(",", ":"),
        ),
        "statements": json.dumps(statements, separators=(",", ":"), ensure_ascii=False),
    }
    assert readable  # garanti par l'appelant
    async with session_factory() as session:
        row = await session.get(PresentedStatements, symbol)
        if row is None:
            session.add(PresentedStatements(symbol=symbol, **values))
            outcome = "insert"
        else:
            for key, value in values.items():
                setattr(row, key, value)
            outcome = "update"
        await session.commit()
    return outcome


async def run(
    *,
    session_factory: Any,
    symbols: list[str],
    latest: Callable[[str], str],
    read: Callable[[str], dict[str, Any]],
    today: date,
    dry_run: bool,
    force: bool,
    now: datetime | None = None,
) -> int:
    """Une exécution complète. Les lectures SEC sont injectées."""
    try:
        return await _run(
            session_factory=session_factory, symbols=symbols, latest=latest, read=read,
            today=today, dry_run=dry_run, force=force, now=now or datetime.now(timezone.utc),
        )
    except SQLAlchemyError as exc:
        # Le cas le plus probable est un schéma non encore déployé : la table
        # naît au `create_all` du démarrage de l'app.
        logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
        return EXIT_NO_DATABASE


async def _run(
    *,
    session_factory: Any,
    symbols: list[str],
    latest: Callable[[str], str],
    read: Callable[[str], dict[str, Any]],
    today: date,
    dry_run: bool,
    force: bool,
    now: datetime,
) -> int:
    failed: list[str] = []
    for symbol in symbols:
        try:
            accession = await asyncio.to_thread(latest, symbol)
        except NotAnSecFiler:
            _write(f"ETATS {symbol} | PASSE | aucun dépôt annuel 10-K, 20-F ou 40-F à la SEC")
            continue
        except Exception as exc:  # noqa: BLE001 - l'échec est nommé et compté
            _write(f"ETATS {symbol} | ECHEC | index SEC : {type(exc).__name__}")
            failed.append(symbol)
            continue

        known = await _existing(session_factory, symbol) if session_factory else None
        if known == accession and not force:
            if not dry_run:
                await _touch(session_factory, symbol, today)
            _write(f"ETATS {symbol} | INCHANGE | dernier dépôt {accession}")
            continue

        try:
            data = await asyncio.to_thread(read, symbol)
        except Exception as exc:  # noqa: BLE001
            _write(f"ETATS {symbol} | ECHEC | lecture : {type(exc).__name__}")
            failed.append(symbol)
            continue
        readable = [f for f in data["filings"] if "statements" in f]
        if not readable or data["filings"][0].get("unreadable"):
            # Le dépôt le plus récent illisible : écrire les autres servirait un
            # tableau dont la première colonne manque sans le dire.
            _write(f"ETATS {symbol} | ECHEC | dernier dépôt illisible")
            failed.append(symbol)
            continue
        statements = assemble(readable)
        seconds = sum(f.get("seconds") or 0 for f in data["filings"])
        line = (
            f"ETATS {symbol} | {data['form']} | {len(readable)} dépôts | "
            f"{statements['IncomeStatement']['fiscal_years']} exercices | {seconds:.1f} s"
        )
        if dry_run:
            _write(line + " | DRY-RUN")
            continue
        outcome = await persist(session_factory, symbol, data, statements, today=today, now=now)
        _write(line + f" | {outcome}")

    _write(f"ETATS | {len(symbols)} titres | {len(failed)} en échec" + (f" : {', '.join(failed)}" if failed else ""))
    return EXIT_FAILED if failed else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Assemble les états tels que présentés des titres suivis et les écrit."
    )
    parser.add_argument("--symbols", help="liste séparée par des virgules ; défaut : titres suivis")
    parser.add_argument("--dry-run", action="store_true", help="lit et assemble, n'écrit rien")
    parser.add_argument("--force", action="store_true", help="relit même un dépôt inchangé")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    install_secret_redaction()

    identity = _identity()
    if not identity:
        logger.error("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien lu")
        return EXIT_CONFIG
    # edgartools journalise en INFO le contact déclaré, en clair (relu au poste
    # le 2026-11-23) : il n'a rien à faire dans les journaux du service.
    logging.getLogger("edgar").setLevel(logging.WARNING)
    from edgar import set_identity

    set_identity(identity)

    factory = db_module.AsyncSessionLocal
    if factory is None and not (args.dry_run and args.symbols):
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE

    async def _go() -> int:
        if args.symbols:
            symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
        else:
            try:
                symbols = await tracked_symbols(factory)
            except Exception as exc:  # noqa: BLE001
                logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
                return EXIT_NO_DATABASE
        return await run(
            session_factory=factory,
            symbols=symbols,
            latest=sec_latest,
            read=sec_read,
            today=datetime.now(timezone.utc).date(),
            dry_run=args.dry_run,
            force=args.force,
        )

    return asyncio.run(_go())


if __name__ == "__main__":
    raise SystemExit(main())
