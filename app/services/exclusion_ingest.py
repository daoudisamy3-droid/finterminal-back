"""Ingestion des listes d'exclusion : télécharger, comparer, écrire ce qui bouge.

Le pendant I/O de `exclusion_sources` (pur) et `exclusions` (pur). Ici vivent
les trois choses qu'un module pur ne peut pas faire : l'appel réseau, la
comparaison à ce qui est déjà en base, et l'écriture.

**TROIS PROPRIÉTÉS, et chacune répond à un mode de panne précis.**

1. **On n'écrit un instantané que si le FICHIER a changé** (`content_sha256`).
   Sept sources rechargées quotidiennement feraient 5 040 lignes par jour, soit
   1,8 million par an, pour des listes dont trois bougent par mois. L'empreinte
   remplace une décision sur l'âge : elle est exacte là où l'âge est une
   approximation.

2. **L'état de la source est écrit MÊME quand rien n'est écrit**
   (`exclusion_source_state`). C'est ce qui tient la phrase du plan — « une
   source muette garde sa dernière liste et le dit, jamais une liste vide » :
   sans cette table, une source injoignable est indiscernable d'une source
   jamais ingérée.

3. **Un rapprochement validé à la main n'est JAMAIS réécrit.** Les
   rapprochements déterministes sont insérés s'ils manquent et laissés tels
   quels sinon ; aucune exécution ne touche une ligne portant `validated_at`.

Codes de sortie du script appelant : 0 succès (y compris « rien n'a changé »),
1 au moins une source en échec, 3 base indisponible.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Mapping, Sequence

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ExclusionEntry, ExclusionMatch, ExclusionSourceState, Universe
from app.services.exclusion_sources import (
    BY_KEY,
    PARSERS,
    SOURCE_KEYS,
    ExclusionSourceError,
    Source,
    clean_name,
    discover_klp_file,
    klp_list_date,
)
from app.services.exclusions import METHOD_RANK, derive_matches, index_universe

logger = logging.getLogger(__name__)

OUTCOME_WRITTEN = "written"
OUTCOME_UNCHANGED = "unchanged"
OUTCOME_UNREACHABLE = "unreachable"
OUTCOME_REFUSED = "refused"

# Un plafond par source, très au-dessus du plus gros fichier mesuré (32,9 Mo
# pour GLEIF, écarté ; 25,9 Mo pour l'UE, le plus gros retenu). Il n'est pas là
# pour économiser la bande passante mais pour qu'une page d'erreur HTML de
# 300 Mo ne soit pas parsée comme une liste.
MAX_BYTES = 64 * 1024 * 1024

USER_AGENT = "FinTerminal/1.0 (liste d'exclusion, usage personnel)"


def _http_date(value: str | None) -> date | None:
    """Un en-tête `Last-Modified` en date, ou `None`.

    Jamais la date du jour par défaut : une source qui ne date pas son fichier
    doit rendre `None`, et c'est `list_date` qui sera servie nulle plutôt que
    notre propre fraîcheur déguisée en la sienne.
    """
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).astimezone(timezone.utc).date()
    except (TypeError, ValueError):
        return None


def _looks_like_html(data: bytes) -> bool:
    """Le corps commence par un doctype ou une balise `<html` (BOM et blancs écartés)."""
    tete = data[:512].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return tete.startswith((b"<!doctype html", b"<html"))


class ExclusionIngestService:
    """Rafraîchit les listes d'exclusion. Une instance par exécution."""

    def __init__(self, session_factory: Any, client: Any) -> None:
        self.session_factory = session_factory
        self.client = client

    # ------------------------------------------------------------------ fetch

    async def _download(self, source: Source) -> dict[str, Any]:
        """Télécharge le fichier d'une source, en découvrant son lien si besoin.

        KLP est le seul cas où une page est lue, et elle l'est pour **trouver
        une adresse**, jamais pour en extraire des sociétés : son URL porte un
        UUID et une empreinte SHA-1, donc la coder en dur donnerait un job qui
        réussit pour toujours sur la version du jour où on l'a copiée.
        """
        url = source.url
        list_date_from_name: date | None = None
        if url is None:
            if not source.page:
                raise ExclusionSourceError(f"{source.key} n'a ni URL ni page")
            page = await self.client.get(
                source.page, headers={"User-Agent": USER_AGENT}, follow_redirects=True
            )
            page.raise_for_status()
            url = discover_klp_file(page.text)
            list_date_from_name = klp_list_date(url.rsplit("/", 1)[-1])

        response = await self.client.get(
            url, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        )
        response.raise_for_status()
        data = response.content
        # Une page de connexion servie en 200 (l'UE a mis sa liste derrière EU
        # Login le 2026-11-23, D242) n'est pas le fichier attendu : sans ce
        # contrôle, `ohchr`/`eu_fsf` la lisaient « zéro ligne » ou « XML mal
        # formé », deux issues qui ne disent pas que la porte s'est fermée. La
        # source est alors muette (`unreachable`), sa dernière liste reste servie.
        if _looks_like_html(data):
            raise ExclusionSourceError(
                f"{source.key} : page HTML reçue (connexion ?) au lieu du fichier "
                f"{source.kind} attendu"
            )
        if len(data) > MAX_BYTES:
            raise ExclusionSourceError(
                f"{source.key} : {len(data)} octets au-dessus du plafond de {MAX_BYTES}"
            )
        return {
            "url": url,
            "status": response.status_code,
            "data": data,
            "sha256": hashlib.sha256(data).hexdigest(),
            "http_list_date": _http_date(response.headers.get("last-modified")),
            "name_list_date": list_date_from_name,
        }

    # ------------------------------------------------------------------- read

    async def _state(self, session: AsyncSession, key: str) -> ExclusionSourceState | None:
        result = await session.execute(
            select(ExclusionSourceState).where(ExclusionSourceState.source == key)
        )
        return result.scalar_one_or_none()

    async def _universe_index(self, session: AsyncSession):
        rows = await session.execute(
            select(Universe.symbol, Universe.name, Universe.isin)
        )
        return index_universe(
            {"symbol": r[0], "name": r[1], "isin": r[2]} for r in rows.all()
        )

    # ------------------------------------------------------------------ write

    async def _write_entries(
        self,
        session: AsyncSession,
        key: str,
        entries: Sequence[Any],
        *,
        snapshot_date: date,
        list_date: date | None,
        evidence_url: str,
    ) -> dict[str, int]:
        """Écrit les lignes manquantes de l'instantané du jour.

        Lecture puis insertion du complément, plutôt qu'un `ON CONFLICT` propre
        à un dialecte : la suite tourne sur SQLite et la production sur
        Postgres, et un chemin d'écriture qui ne s'exécute que sur l'un des
        deux n'est pas testé là où il compte.
        """
        existants = await session.execute(
            select(ExclusionEntry.name_clean).where(
                ExclusionEntry.source == key,
                ExclusionEntry.snapshot_date == snapshot_date,
            )
        )
        deja = {row[0] for row in existants.all()}
        ecrits = 0
        doublons = 0
        vus: set[str] = set()
        for entry in entries:
            nom = (entry.company_name or "").strip()
            if not nom:
                continue
            cle = clean_name(nom) or nom.casefold()
            if cle in deja or cle in vus:
                doublons += 1
                continue
            vus.add(cle)
            session.add(
                ExclusionEntry(
                    source=key,
                    snapshot_date=snapshot_date,
                    list_date=list_date,
                    company_name=nom,
                    name_clean=cle,
                    isin=entry.isin,
                    lei=entry.lei,
                    ticker=entry.ticker,
                    country=entry.country,
                    reason=entry.reason,
                    evidence_url=evidence_url,
                )
            )
            ecrits += 1
        return {"ecrits": ecrits, "doublons_de_nom_nettoye": doublons}

    async def _write_matches(
        self, session: AsyncSession, key: str, matches: Sequence[Any]
    ) -> dict[str, int]:
        """Insère les rapprochements manquants, SURCLASSE les plus faibles.

        Ne touche JAMAIS un lien validé : un `validated_at` non nul marque un
        arbitrage humain, et le recalculer ferait perdre la seule information
        de cette table qu'aucune exécution ne peut reproduire.

        **LE SURCLASSEMENT EST LA MOITIÉ QUI MANQUAIT, et c'est le lot 2 bis
        qui l'a montrée.** La version qui n'insérait que l'absent était juste
        tant que les méthodes arrivaient toutes ensemble. Mesuré à l'arrivée
        d'`isin_exact` sur la base locale : 228 couples neufs entraient bien,
        mais **1 231 couples déjà écrits gardaient une méthode plus faible**
        (1 122 un nom, 109 un ticker) alors que l'ISIN les résolvait — Ashot
        Ashkelon se servait en « nom nettoyé » quand son ISIN désigne
        l'instrument. `match_method` est documenté comme une HIÉRARCHIE et sert
        à pondérer un rapprochement : le laisser sous-évalué fait écarter une
        certitude, exactement le symétrique du faux rapprochement que la
        politique par source refuse.

        Un surclassement ne va que dans un sens, du plus faible vers le plus
        fort (`METHOD_RANK`). Jamais l'inverse : une règle qui s'affaiblirait
        ferait perdre une force déjà acquise sans que rien ne le dise.
        """
        existants = await session.execute(
            select(ExclusionMatch).where(ExclusionMatch.source == key)
        )
        deja = {(row.name_clean, row.symbol): row for row in existants.scalars().all()}
        ecrits = 0
        surclasses = 0
        for match in matches:
            ancien = deja.get((match.name_clean, match.symbol))
            if ancien is None:
                session.add(ExclusionMatch(**match.as_row()))
                ecrits += 1
                continue
            if ancien.validated_at is not None:
                continue
            rang_ancien = METHOD_RANK.get(ancien.method, len(METHOD_RANK))
            if METHOD_RANK.get(match.method, len(METHOD_RANK)) >= rang_ancien:
                continue
            row = match.as_row()
            ancien.method = row["method"]
            ancien.score = row["score"]
            ancien.notes = row["notes"]
            surclasses += 1
        return {
            "rapprochements_ecrits": ecrits,
            "rapprochements_surclasses": surclasses,
            "rapprochements_deja_la": len(deja),
        }

    async def _save_state(
        self, session: AsyncSession, key: str, values: Mapping[str, Any]
    ) -> None:
        """Met l'état de la source à jour, en place, qu'il y ait eu écriture ou non."""
        state = await self._state(session, key)
        if state is None:
            session.add(ExclusionSourceState(source=key, **values))
            return
        await session.execute(
            update(ExclusionSourceState)
            .where(ExclusionSourceState.source == key)
            .values(**values)
        )

    # -------------------------------------------------------------------- run

    async def rematch(self, keys: Sequence[str] | None = None) -> dict[str, Any]:
        """Recalcule les rapprochements de l'instantané COURANT, sans rien télécharger.

        **Ce chemin existe parce que l'empreinte protège trop bien.** Le job
        n'écrit un instantané que si le fichier a changé — donc une
        modification de la RÈGLE de rapprochement (`clean_name`, la politique
        de méthodes d'une source, l'arrivée de titres neufs dans `universe`) ne
        se propage pas tant que la source ne bouge pas. C'est exactement le
        défaut que le dépôt a payé sur les caches de payload : un correctif
        appliqué au code mais pas aux entrées déjà écrites.

        Mesuré en l'écrivant : après avoir corrigé l'ordre de retrait de
        l'article dans `clean_name`, les 8 rapprochements KLP neufs n'existaient
        pas tant que ce chemin n'avait pas tourné, et KLP répondait `unchanged`.

        Rien n'est supprimé : les rapprochements déjà présents sont laissés
        tels quels, et un lien validé à la main n'est jamais touché.
        """
        if self.session_factory is None:
            raise RuntimeError("DATABASE_URL absente.")
        demandees = list(keys) if keys else list(SOURCE_KEYS)
        rapport: dict[str, Any] = {"mode": "rematch", "sources": {}}
        async with self.session_factory() as session:
            index = await self._universe_index(session)
            jours = await session.execute(
                select(ExclusionEntry.source, func.max(ExclusionEntry.snapshot_date)).group_by(
                    ExclusionEntry.source
                )
            )
            courant = {s: d for s, d in jours.all()}
            for key in demandees:
                jour = courant.get(key)
                if jour is None:
                    rapport["sources"][key] = {"outcome": "no_snapshot"}
                    continue
                rows = await session.execute(
                    select(ExclusionEntry).where(
                        ExclusionEntry.source == key, ExclusionEntry.snapshot_date == jour
                    )
                )
                entries = rows.scalars().all()
                matches, counts = derive_matches(key, entries, index)
                ecrits = await self._write_matches(session, key, matches)
                rapport["sources"][key] = {
                    "outcome": "rematched",
                    "snapshot_date": jour.isoformat(),
                    "parsed_rows": len(entries),
                    "matches": len(matches),
                    "match_counts": counts,
                    **ecrits,
                }
            await session.commit()
        return rapport

    async def refresh(
        self,
        keys: Sequence[str] | None = None,
        *,
        today: date | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Rafraîchit les sources demandées et rend un rapport par source."""
        if self.session_factory is None:
            raise RuntimeError("DATABASE_URL absente : rien à ingérer.")
        demandees = list(keys) if keys else list(SOURCE_KEYS)
        inconnues = [k for k in demandees if k not in BY_KEY]
        if inconnues:
            raise ExclusionSourceError(
                f"source(s) inconnue(s) : {', '.join(inconnues)} ; "
                f"connues : {', '.join(SOURCE_KEYS)}"
            )
        jour = today or datetime.now(timezone.utc).date()
        rapport: dict[str, Any] = {"as_of": jour.isoformat(), "dry_run": dry_run, "sources": {}}

        for key in demandees:
            source = BY_KEY[key]
            ligne: dict[str, Any] = {"source": key}
            try:
                fetched = await self._download(source)
            except Exception as exc:  # noqa: BLE001
                # Une source muette ne fait pas échouer les autres, et surtout
                # elle n'efface pas sa dernière liste : on n'écrit QUE l'état.
                ligne["outcome"] = OUTCOME_UNREACHABLE
                ligne["error"] = f"{type(exc).__name__}: {exc}"
                async with self.session_factory() as session:
                    # L'ÂGE DE CE QU'ON SERT ENCORE est la seule grandeur qui
                    # dise si le silence est tolérable. Une source muette dont
                    # la dernière liste est fraîche ne rend aucun verdict faux ;
                    # une dont la liste a vieilli **autorise** ce qu'elle devrait
                    # exclure, et c'est exactement ce que le but du job appelle
                    # « pire qu'une liste absente ». `None` veut dire qu'aucun
                    # instantané n'a JAMAIS été écrit : le silence est alors
                    # total, jamais « récent ».
                    state = await self._state(session, key)
                    servie = state.last_written_snapshot_date if state else None
                    ligne["served_snapshot_date"] = servie.isoformat() if servie else None
                    ligne["served_age_days"] = (jour - servie).days if servie else None
                    if not dry_run:
                        await self._save_state(
                            session,
                            key,
                            {
                                "last_outcome": OUTCOME_UNREACHABLE,
                                "last_error": ligne["error"][:2000],
                            },
                        )
                        await session.commit()
                rapport["sources"][key] = ligne
                continue

            ligne["url"] = fetched["url"]
            ligne["bytes"] = len(fetched["data"])
            ligne["sha256"] = fetched["sha256"][:16]

            async with self.session_factory() as session:
                state = await self._state(session, key)
                inchange = state is not None and state.content_sha256 == fetched["sha256"]

                if inchange:
                    ligne["outcome"] = OUTCOME_UNCHANGED
                    ligne["rows"] = state.last_rows
                    ligne["list_date"] = (
                        state.last_list_date.isoformat() if state.last_list_date else None
                    )
                    if not dry_run:
                        await self._save_state(
                            session,
                            key,
                            {
                                "last_fetch_at": datetime.now(timezone.utc),
                                "last_http_status": fetched["status"],
                                "last_bytes": len(fetched["data"]),
                                "url_used": fetched["url"],
                                "last_checked_on": jour,
                                "last_outcome": OUTCOME_UNCHANGED,
                                "last_error": None,
                            },
                        )
                        await session.commit()
                    rapport["sources"][key] = ligne
                    continue

                try:
                    parsed = PARSERS[key](fetched["data"])
                except Exception as exc:  # noqa: BLE001
                    # Un fichier qui a changé de forme est REFUSÉ, pas deviné :
                    # la dernière liste écrite reste servie, et l'état le dit.
                    ligne["outcome"] = OUTCOME_REFUSED
                    ligne["error"] = f"{type(exc).__name__}: {exc}"
                    if not dry_run:
                        await self._save_state(
                            session,
                            key,
                            {
                                "last_fetch_at": datetime.now(timezone.utc),
                                "last_http_status": fetched["status"],
                                "last_bytes": len(fetched["data"]),
                                "content_sha256": None,
                                "url_used": fetched["url"],
                                "last_checked_on": jour,
                                "last_outcome": OUTCOME_REFUSED,
                                "last_error": ligne["error"][:2000],
                            },
                        )
                        await session.commit()
                    rapport["sources"][key] = ligne
                    continue

                # La date de la liste : celle que le DOCUMENT publie d'abord,
                # celle de l'en-tête HTTP ensuite, `None` en dernier ressort.
                # Jamais `jour` : ce serait servir notre fraîcheur pour la leur.
                list_date = (
                    parsed.list_date
                    or fetched["name_list_date"]
                    or (fetched["http_list_date"] if source.dates_its_file else None)
                )
                ligne["list_date"] = list_date.isoformat() if list_date else None
                ligne["parsed_rows"] = len(parsed.entries)
                ligne["announced_count"] = parsed.announced_count
                ligne["discarded"] = parsed.discarded

                if not parsed.entries:
                    ligne["outcome"] = OUTCOME_REFUSED
                    ligne["error"] = "zéro ligne extraite : la dernière liste écrite est gardée"
                    if not dry_run:
                        await self._save_state(
                            session,
                            key,
                            {
                                "last_fetch_at": datetime.now(timezone.utc),
                                "last_http_status": fetched["status"],
                                "last_bytes": len(fetched["data"]),
                                "url_used": fetched["url"],
                                "last_checked_on": jour,
                                "last_outcome": OUTCOME_REFUSED,
                                "last_error": ligne["error"],
                            },
                        )
                        await session.commit()
                    rapport["sources"][key] = ligne
                    continue

                index = await self._universe_index(session)
                matches, counts = derive_matches(key, parsed.entries, index)
                ligne["matches"] = len(matches)
                ligne["match_counts"] = counts
                ligne["universe_rows"] = index.rows

                if dry_run:
                    ligne["outcome"] = "dry_run"
                    rapport["sources"][key] = ligne
                    continue

                ecriture = await self._write_entries(
                    session,
                    key,
                    parsed.entries,
                    snapshot_date=jour,
                    list_date=list_date,
                    evidence_url=fetched["url"],
                )
                ligne.update(ecriture)
                ligne.update(await self._write_matches(session, key, matches))
                await self._save_state(
                    session,
                    key,
                    {
                        "last_fetch_at": datetime.now(timezone.utc),
                        "last_http_status": fetched["status"],
                        "last_bytes": len(fetched["data"]),
                        "content_sha256": fetched["sha256"],
                        "url_used": fetched["url"],
                        "last_list_date": list_date,
                        "last_written_snapshot_date": jour,
                        "last_rows": len(parsed.entries),
                        "last_checked_on": jour,
                        "last_outcome": OUTCOME_WRITTEN,
                        "last_error": None,
                    },
                )
                await session.commit()
                ligne["outcome"] = OUTCOME_WRITTEN
                rapport["sources"][key] = ligne

        rapport["summary"] = {
            outcome: sum(1 for s in rapport["sources"].values() if s.get("outcome") == outcome)
            for outcome in (
                OUTCOME_WRITTEN,
                OUTCOME_UNCHANGED,
                OUTCOME_UNREACHABLE,
                OUTCOME_REFUSED,
                "dry_run",
            )
        }
        return rapport
