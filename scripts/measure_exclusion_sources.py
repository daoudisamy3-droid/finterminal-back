"""Phase 0 du lot 2 — ce que la Phase 0 commune n'a PAS mesuré.

`docs/phase0/equipe-fonds.md` §4 a mesuré sept sources d'exclusion : AFSC,
l'OHCHR, OFAC NS-CMIC, les trois listes de sanctions (ONU, UE, Royaume-Uni),
GLEIF, NBIM et le NZ Super Fund. Il en reste **deux que l'arborescence nomme
comme socle et que personne n'a sondées** — KLP et DBIO — plus une question
qu'aucune des deux mesures n'a posée et qui décide de l'ingestion :

    l'URL de chaque source est-elle STABLE, ou faut-il la découvrir dans une
    page à chaque exécution ?

Elle décide, parce qu'une URL à empreinte (`…/_/attachment/inline/<uuid>:<sha>/…`)
codée en dur sert le fichier de la version où on l'a copiée, pour toujours, sans
jamais échouer. C'est le pire mode de panne du lot : la liste vieillit, le job
réussit, et `/health` affiche la fraîcheur de notre TÉLÉCHARGEMENT, pas celle de
la liste.

Rejouable, sans rien écrire en base :

    python -m scripts.measure_exclusion_sources            # tout
    python -m scripts.measure_exclusion_sources klp        # une sous-mesure
    python -m scripts.measure_exclusion_sources klp dbio

Sous-mesures : `klp`, `dbio`, `afsc`, `urls`. Les trois premières rapprochent
leur liste de `universe` ; `urls` ne touche à aucune base.

`DATABASE_URL` est requise par `klp`, `dbio` et `afsc` (lecture seule sur
`universe`). `PHASE0_DL_DIR` déplace le dossier de téléchargement.

Les trois taux de rapprochement sont calculés par `_match_names` et `_clean_name`
de `scripts.measure_equipe_fonds`, IMPORTÉS et non recopiés : deux
normalisations de nom différentes rendraient deux taux qu'on croirait
comparables.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from scripts.measure_equipe_fonds import _clean_name, _match_names

TIMEOUT = httpx.Timeout(60.0, connect=15.0)

# Les deux sources que la Phase 0 commune n'a pas sondées. Pour chacune, la
# PAGE est le point d'entrée et le fichier se découvre dedans : c'est
# précisément ce que `urls` mesure.
KLP_PAGE = (
    "https://www.klp.no/en/corporate-responsibility-and-responsible-investments"
    "/exclusion-and-dialogue"
)
KLP_HOST = "https://www.klp.no"

# DBIO publie un rapport PDF par édition. Le site de la coalition est le point
# d'entrée canonique ; les copies hébergées par les membres (FIDH, Rights Forum,
# CIHRS) sont des MIROIRS, et une mesure qui les lirait sans le dire attribuerait
# à la coalition la fraîcheur d'un tiers.
DBIO_PAGE = "https://www.dontbuyintooccupation.org/"
DBIO_MIRRORS = (
    "https://rightsforum.org/wp-content/uploads/2025/11/2025-DBIO-V-report.pdf",
    "https://cihrs.org/wp-content/uploads/2024/11/2024_DBIO-IV-report.pdf",
)

# AFSC : l'URL figée par la Phase 0 commune, et la page d'où elle vient. La
# question n'est pas « marche-t-elle » mais « est-elle encore la plus récente ».
AFSC_FIGEE = "https://afsc.org/sites/default/files/2025-07/investigate-dataset-july-2025.xlsx"
AFSC_PAGES = (
    "https://investigate.afsc.org/",
    "https://afsc.org/investigate",
)

# Sources déjà mesurées par la Phase 0 commune, reprises ici pour la SEULE
# question de la stabilité d'URL. Chacune porte ce que la mesure cherche :
# un jeton, une empreinte, une date dans le chemin, ou rien.
URLS_DEJA_MESUREES = {
    "afsc": AFSC_FIGEE,
    "ofac_ns_cmic": (
        "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview"
        "/exports/CONS_PRIM.CSV"
    ),
    "un_sc_consolidated": "https://scsanctions.un.org/resources/xml/en/consolidated.xml",
    "eu_fsf": (
        "https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList_1_1"
        "/content?token=dG9rZW4tMjAxNw"
    ),
    "uk_fcdo": "https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.xml",
    "gleif_isin_lei": (
        "https://mapping.gleif.org/api/v2/isin-lei"
        "/dd26207b-a9f7-4f4d-931a-506f893d8442/download"
    ),
    "nbim": "https://nbim.no/en/responsibility/exclusion-of-companies",
}

results: dict[str, Any] = {}


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


def _dl_dir() -> Path:
    base = Path(os.environ.get("PHASE0_DL_DIR", "")) if os.environ.get("PHASE0_DL_DIR") else None
    base = base or Path.home() / ".cache" / "finterminal-phase0" / "exclusions"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _get(url: str, dest: Path | None = None) -> dict[str, Any]:
    """Télécharge une URL et rend ce qu'on peut en dire SANS la parser.

    `last_modified` et `etag` sont relevés parce que ce sont les deux seules
    dates qu'une source puisse donner sur son FICHIER. Leur absence est le
    fait qui compte : sans elles, le seuil d'âge de `/health` ne peut porter
    que sur la date de notre ingestion.
    """
    t0 = time.perf_counter()
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        r = client.get(url, headers={"User-Agent": "FinTerminal/phase0 (mesure, usage personnel)"})
        body = r.content
    if dest is not None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
    return {
        "url": url,
        "http_status": r.status_code,
        "octets": len(body),
        "secondes": round(time.perf_counter() - t0, 1),
        "content_type": r.headers.get("content-type"),
        "last_modified": r.headers.get("last-modified"),
        "etag": r.headers.get("etag"),
        "chemin": str(dest) if dest else None,
        "_body": body,
    }


def _sans_corps(meta: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in meta.items() if k != "_body"}


async def _universe() -> tuple[dict[str, str], dict[str, list[str]]]:
    """Univers tel qu'il est : symbole → nom, et nom normalisé → symboles.

    Même lecture que la Phase 0 commune (`measure_exclusion`), pour que les
    taux des deux documents se comparent.
    """
    import asyncpg

    url = os.environ["DATABASE_URL"]
    for prefix in ("postgresql+asyncpg://", "postgresql+psycopg://"):
        url = url.replace(prefix, "postgresql://")
    conn = await asyncpg.connect(url)
    try:
        rows = await conn.fetch("SELECT symbol, name FROM universe")
    finally:
        await conn.close()
    by_symbol = {r["symbol"]: (r["name"] or "") for r in rows}
    by_name: dict[str, list[str]] = {}
    for r in rows:
        if r["name"]:
            by_name.setdefault(r["name"].strip().casefold(), []).append(r["symbol"])
    return by_symbol, by_name


# --------------------------------------------------------------------- KLP


def _klp_lien(html: str) -> list[str]:
    """Tous les liens de la page qui portent un classeur de la liste KLP."""
    liens = re.findall(r'href="([^"]+\.xlsx[^"]*)"', html, flags=re.IGNORECASE)
    return [lien if lien.startswith("http") else KLP_HOST + lien for lien in liens]


def measure_klp() -> None:
    """La liste KLP : un classeur, une URL à empreinte, et un motif par ligne.

    Trois questions dans l'ordre : le fichier existe-t-il en libre-service, son
    URL est-elle stable, et que rapproche-t-il de l'univers tel qu'il est ?
    """
    import openpyxl

    out: dict[str, Any] = {}
    page = _get(KLP_PAGE)
    html = page["_body"].decode("utf-8", errors="replace")
    liens = _klp_lien(html)
    out["page"] = _sans_corps(page)
    out["classeurs_trouves"] = liens
    if not liens:
        out["conclusion"] = "aucun classeur dans la page : la liste n'est pas en libre-service"
        results["klp"] = out
        _write(json.dumps(out, ensure_ascii=False, indent=2))
        return

    lien = liens[0]
    dest = _dl_dir() / "klp" / "klp-list.xlsx"
    meta = _get(lien, dest)
    out["telechargement"] = _sans_corps(meta)
    # L'URL porte-t-elle une empreinte ? C'est ce qui interdit de la coder en dur.
    out["url_stable"] = not bool(re.search(r"/_/attachment/|:[0-9a-f]{40}|\?token=", lien))
    out["nom_de_fichier"] = lien.rsplit("/", 1)[-1]

    wb = openpyxl.load_workbook(dest, read_only=True, data_only=True)
    feuille = wb[wb.sheetnames[0]]
    lignes = [[c for c in row] for row in feuille.iter_rows(values_only=True)]
    wb.close()
    out["feuilles"] = list(wb.sheetnames) if hasattr(wb, "sheetnames") else None

    # L'en-tête n'est pas toujours la première ligne : on cherche la première
    # ligne qui porte au moins deux cellules non vides et du texte.
    tete_idx = next(
        (
            i
            for i, row in enumerate(lignes)
            if sum(1 for c in row if isinstance(c, str) and c.strip()) >= 2
        ),
        0,
    )
    entete = [str(c).strip() if c is not None else "" for c in lignes[tete_idx]]
    corps = [row for row in lignes[tete_idx + 1 :] if any(c is not None and str(c).strip() for c in row)]
    out["entete"] = entete
    out["lignes"] = len(corps)

    def col(*motifs: str) -> int | None:
        for i, nom in enumerate(entete):
            bas = nom.casefold()
            if any(m in bas for m in motifs):
                return i
        return None

    # LE PIÈGE DE CETTE FEUILLE : elle porte DEUX colonnes de noms, « Excluded
    # companies » et « Re-included companies », plus deux colonnes de dates.
    # Lire « la » colonne de noms mélangerait des sociétés exclues et des
    # sociétés RÉINTÉGRÉES, c'est-à-dire exactement l'inverse de ce qu'on veut.
    def col_exacte(*noms_exacts: str) -> int | None:
        for i, nom in enumerate(entete):
            if nom.casefold().strip() in noms_exacts:
                return i
        return None

    i_nom = col_exacte("excluded companies")
    i_reinclus = col_exacte("re-included companies", "reincluded companies")
    i_date_excl = col_exacte("excluded")
    i_date_revoq = col_exacte("exclusion revoked")
    i_motif = col("criteri", "reason", "basis", "årsak", "arsak", "product")
    i_pays = col("country", "land")
    i_isin = col("isin")
    i_ticker = col("ticker", "symbol")
    out["colonnes_reperees"] = {
        "nom_exclu": entete[i_nom] if i_nom is not None else None,
        "nom_reinclus": entete[i_reinclus] if i_reinclus is not None else None,
        "date_exclusion": entete[i_date_excl] if i_date_excl is not None else None,
        "date_revocation": entete[i_date_revoq] if i_date_revoq is not None else None,
        "motif": entete[i_motif] if i_motif is not None else None,
        "pays": entete[i_pays] if i_pays is not None else None,
        "isin": entete[i_isin] if i_isin is not None else None,
        "ticker": entete[i_ticker] if i_ticker is not None else None,
    }

    def cellule(row: list[Any], i: int | None) -> str:
        if i is None or i >= len(row) or row[i] is None:
            return ""
        return str(row[i]).strip()

    exclus = [cellule(r, i_nom) for r in corps if cellule(r, i_nom)]
    reinclus = [cellule(r, i_reinclus) for r in corps if cellule(r, i_reinclus)]
    revoquees = sum(1 for r in corps if cellule(r, i_date_revoq))
    out["colonnes_comptees"] = {
        "lignes_avec_un_nom_exclu": len(exclus),
        "lignes_avec_un_nom_reinclus": len(reinclus),
        "lignes_avec_une_date_de_revocation": revoquees,
        "lignes_sans_aucun_nom": sum(
            1 for r in corps if not cellule(r, i_nom) and not cellule(r, i_reinclus)
        ),
    }
    # Le périmètre servi par le lot 2 : les sociétés EXCLUES à ce jour.
    noms = exclus
    out["noms"] = len(noms)
    out["noms_distincts"] = len(set(noms))
    if i_motif is not None:
        motifs: dict[str, int] = {}
        for row in corps:
            val = row[i_motif]
            if val is not None and str(val).strip():
                motifs[str(val).strip()] = motifs.get(str(val).strip(), 0) + 1
        out["motifs"] = dict(sorted(motifs.items(), key=lambda kv: -kv[1]))

    _univ_by_symbol, univ_by_name = asyncio.run(_universe())
    out["rapprochement"] = _match_names(noms, univ_by_name)
    results["klp"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))


# -------------------------------------------------------------------- DBIO


def measure_dbio() -> None:
    """DBIO : un rapport PDF, son annexe de sociétés, et l'écart au compte annoncé.

    La règle est celle que l'OHCHR a imposée à la Phase 0 commune : un
    extracteur se vérifie contre le compte ANNONCÉ par le document, jamais
    contre le nombre de lignes qu'il réussit à lire.
    """
    from pypdf import PdfReader

    out: dict[str, Any] = {}
    try:
        page = _get(DBIO_PAGE)
        html = page["_body"].decode("utf-8", errors="replace")
        out["page_canonique"] = _sans_corps(page)
        pdfs = re.findall(r'href="([^"]+\.pdf[^"]*)"', html, flags=re.IGNORECASE)
        out["pdf_dans_la_page"] = pdfs[:10]
    except Exception as exc:  # noqa: BLE001
        out["page_canonique"] = {"erreur": f"{type(exc).__name__}: {exc}"}
        pdfs = []

    candidats = [p if p.startswith("http") else DBIO_PAGE.rstrip("/") + "/" + p.lstrip("/") for p in pdfs]
    # LA PAGE SERT D'ABORD UNE TRADUCTION, et c'est le piège : le premier PDF
    # de la page est le résumé en ARABE de l'édition IV. Un « prends le premier
    # PDF assez gros » mesure donc un résumé de 16 pages et conclut « pas
    # d'annexe ». On ne garde que les rapports, on écarte les traductions
    # nommées, et on trie par année décroissante.
    LANGUES = ("arabic", "norsk", "norwegian", "hebrew", "french", "italian", "german", "dutch")
    def _rang(url: str) -> tuple[int, int]:
        bas = url.casefold()
        annee = max(
            [int(a) for a in re.findall(r"20\d\d", bas)] or [0]
        )
        est_rapport = 1 if "report" in bas else 0
        return (-annee, -est_rapport)

    rapports = [
        u
        for u in dict.fromkeys(candidats)
        if not any(lang in u.casefold() for lang in LANGUES)
    ]
    rapports.sort(key=_rang)
    out["candidats_retenus"] = rapports[:6]
    out["candidats_ecartes_pour_la_langue"] = [
        u for u in dict.fromkeys(candidats) if any(lang in u.casefold() for lang in LANGUES)
    ][:6]
    meta = None
    for url in rapports + list(DBIO_MIRRORS):
        try:
            essai = _get(url, _dl_dir() / "dbio" / url.rsplit("/", 1)[-1])
            if essai["http_status"] == 200 and essai["octets"] > 1_000_000:
                meta = essai
                break
        except Exception:  # noqa: BLE001
            continue
    if meta is None:
        out["conclusion"] = "aucun rapport DBIO téléchargeable parmi les candidats"
        results["dbio"] = out
        _write(json.dumps(out, ensure_ascii=False, indent=2))
        return

    out["telechargement"] = _sans_corps(meta)
    out["miroir"] = meta["url"] in DBIO_MIRRORS
    reader = PdfReader(meta["chemin"])
    pages = [p.extract_text() or "" for p in reader.pages]
    out["pages"] = len(pages)
    out["pages_sans_texte"] = sum(1 for t in pages if not t.strip())

    texte = "\n".join(pages)
    # Le compte annoncé : « ... in 104 companies », « 104 businesses ».
    annonces = re.findall(r"(\d{2,4})\s+(?:global\s+)?(?:companies|businesses)", texte, re.IGNORECASE)
    out["comptes_annonces"] = sorted({int(a) for a in annonces})

    # LA MESURE QUI DÉCIDE DU SORT DE CETTE SOURCE n'est pas un taux de
    # rapprochement : c'est le critère de sélection que le rapport PUBLIE.
    # S'il dit que ses sociétés viennent d'autres bases, DBIO n'est pas une
    # liste de plus, c'est l'union de listes qu'on lit déjà.
    out["criteres_publies"] = {
        "exige_une_des_trois_bases": bool(
            re.search(r"UN\s*Database;?\s*Who\s*Profits;?\s*and\s*AFSC\s*Investigate", texte, re.I)
        ),
        "nomme_who_profits": bool(re.search(r"Who\s*Profits", texte, re.I)),
        "nomme_afsc": bool(re.search(r"AFSC\s*Investigate", texte, re.I)),
        "nomme_base_onu": bool(re.search(r"UN\s*[Dd]atabase", texte, re.I)),
        "profils_tires_des_autres_bases": bool(
            re.search(r"profile is taken from the company profiles", texte, re.I)
        ),
    }

    # L'annexe des sociétés : on borne au titre d'annexe plutôt que de balayer
    # tout le rapport, dont le corps cite des dizaines de banques.
    debut = None
    for motif in (r"Annex\s*2[^\n]*Company\s*list", r"Company\s*list"):
        m = re.search(motif, texte, re.IGNORECASE)
        if m:
            debut = m.end()
            break
    out["annexe_trouvee"] = debut is not None
    noms: list[str] = []
    if debut is not None:
        bloc = texte[debut : debut + 200_000]
        for ligne in bloc.splitlines():
            ligne = ligne.strip()
            if not ligne or len(ligne) < 3:
                continue
            # Les lignes de l'annexe commencent par un numéro SANS point, comme
            # celles de l'OHCHR ; un « 12. » est un paragraphe, pas une société.
            m = re.match(r"^(\d{1,3})(?!\.)\s+(.{3,120}?)\s*$", ligne)
            if m:
                noms.append(m.group(2).strip())
    out["noms_extraits"] = len(noms)
    out["exemples"] = noms[:10]

    if noms:
        _univ_by_symbol, univ_by_name = asyncio.run(_universe())
        out["rapprochement"] = _match_names(noms, univ_by_name)
    results["dbio"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))


# -------------------------------------------------------------------- AFSC


def measure_afsc() -> None:
    """Le fichier AFSC figé par la Phase 0 commune est-il encore le plus récent ?

    La Phase 0 l'a mesuré à 15 mois le 25/10/2026. Si la page en sert un plus
    frais, l'ingestion doit découvrir le lien ; si elle sert toujours le même,
    le lot 2 doit dire que sa source pivot a plus d'un an, et que son seuil
    d'âge ne peut donc pas porter sur la date de la LISTE.
    """
    out: dict[str, Any] = {"page_sondees": {}}
    liens: list[str] = []
    for page_url in AFSC_PAGES:
        try:
            page = _get(page_url)
            html = page["_body"].decode("utf-8", errors="replace")
            trouves = re.findall(r'href="([^"]+\.(?:xlsx|csv)[^"]*)"', html, flags=re.IGNORECASE)
            out["page_sondees"][page_url] = {
                **_sans_corps(page),
                "fichiers": trouves[:10],
            }
            liens += [t if t.startswith("http") else "https://investigate.afsc.org" + t for t in trouves]
        except Exception as exc:  # noqa: BLE001
            out["page_sondees"][page_url] = {"erreur": f"{type(exc).__name__}: {exc}"}

    out["fichiers_decouverts"] = sorted(set(liens))
    figee = _get(AFSC_FIGEE, _dl_dir() / "afsc" / "investigate-dataset.xlsx")
    out["url_figee"] = _sans_corps(figee)
    out["url_figee_repond_encore"] = figee["http_status"] == 200
    out["un_fichier_plus_recent_est_publie"] = any(
        lien != AFSC_FIGEE and "investigate-dataset" in lien.casefold()
        for lien in out["fichiers_decouverts"]
    )
    results["afsc"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))


# -------------------------------------------------------------------- URLs


def measure_urls() -> None:
    """La stabilité de chaque URL, et la DATE que chaque source donne — ou pas.

    Ne touche aucune base. Deux colonnes seulement, et ce sont les deux que
    l'ingestion doit connaître avant d'écrire une ligne : peut-on coder l'URL
    en dur, et la source date-t-elle son fichier ?
    """
    out: dict[str, Any] = {}
    for nom, url in URLS_DEJA_MESUREES.items():
        # Trois formes d'identifiant par VERSION, et la troisième est celle qui
        # a failli passer : un UUID à tirets (GLEIF) n'est pas un chemin stable,
        # c'est l'identifiant du fichier du jour.
        empreinte = bool(
            re.search(
                r"/_/attachment/|:[0-9a-f]{40}|[0-9a-f]{32}"
                r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                url,
            )
        )
        jeton = "token=" in url
        try:
            with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
                r = client.head(
                    url, headers={"User-Agent": "FinTerminal/phase0 (mesure, usage personnel)"}
                )
                status = r.status_code
                heads = dict(r.headers)
            if status >= 400:  # certains hôtes refusent HEAD
                with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
                    with client.stream(
                        "GET",
                        url,
                        headers={"User-Agent": "FinTerminal/phase0 (mesure, usage personnel)"},
                    ) as r:
                        status = r.status_code
                        heads = dict(r.headers)
        except Exception as exc:  # noqa: BLE001
            out[nom] = {"url": url, "erreur": f"{type(exc).__name__}: {exc}"}
            continue
        out[nom] = {
            "url": url,
            "http_status": status,
            "empreinte_dans_le_chemin": empreinte,
            "jeton_en_parametre": jeton,
            "codable_en_dur": not (empreinte or jeton),
            "last_modified": heads.get("last-modified"),
            "etag": heads.get("etag"),
            "content_length": heads.get("content-length"),
        }
    results["urls"] = out
    _write(json.dumps(out, ensure_ascii=False, indent=2))


MESURES = {
    "klp": measure_klp,
    "dbio": measure_dbio,
    "afsc": measure_afsc,
    "urls": measure_urls,
}


def main(argv: list[str]) -> int:
    demandees = [a for a in argv if not a.startswith("-")] or list(MESURES)
    inconnues = [d for d in demandees if d not in MESURES]
    if inconnues:
        _write(f"sous-mesure inconnue : {', '.join(inconnues)} ; connues : {', '.join(MESURES)}")
        return 2
    for nom in demandees:
        _write(f"\n===== {nom} =====")
        try:
            MESURES[nom]()
        except Exception as exc:  # noqa: BLE001
            results[nom] = {"erreur": f"{type(exc).__name__}: {exc}"}
            _write(f"ÉCHEC {nom} : {type(exc).__name__}: {exc}")
    dest = Path("docs/phase0/liste-exclusion-ethique-mesures.json")
    if dest.parent.is_dir():
        ancien = {}
        if dest.exists():
            try:
                ancien = json.loads(dest.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                ancien = {}
        ancien.update(results)
        dest.write_text(json.dumps(ancien, ensure_ascii=False, indent=2), encoding="utf-8")
        _write(f"\nmesures écrites dans {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
