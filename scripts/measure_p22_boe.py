"""R155 (P22-5) : la Banque d'Angleterre, « A millennium of macroeconomic data » : Phase 0.

    python -m scripts.measure_p22_boe --fetch     # decouvre le lien sur la page, telecharge (une fois)
    python -m scripts.measure_p22_boe             # mesure le classeur, sans reseau
    python -m scripts.measure_p22_boe --freeze    # ecrit docs/phase0/p22-boe.json (resultats)

Phase 0 seulement : rien dans `app/`. Le classeur est FIGE (version 3.1, mise a
jour jusqu'en 2016 d'apres la page) : pas de job, pas de surveillant, un fichier
versionne avec sa date de telechargement, son empreinte SHA-256 et la phrase de
licence, comme R149-5d.

CRITERES (fixes AVANT d'ouvrir le classeur, jamais ajustes apres) :

- C1 licence : on part de la PAGE de la Banque (`PAGE`), jamais d'une adresse
  memorisee, et on releve (a) le lien du classeur, (b) la phrase de licence de la
  page `/legal` qui couvre ce classeur, (c) la date que le classeur se donne
  LUI-MEME (feuille de titre). « licence claire » = la licence ouverte du
  gouvernement britannique (OGL) est nommee pour CE classeur, par la page ou par
  le classeur ; « usage interne » = seul l'usage personnel ou interne non
  commercial est decrit ; sinon « sans licence claire ».
- C2 feuilles utiles : une feuille SERT un badge de Matieres premieres si son nom
  ou l'un de ses en-tetes (les quinze premieres lignes) contient un mot de la
  liste `BADGES` (anglais, liste fixee ici), ET si au moins une de ses colonnes
  porte 50 annees numeriques ou plus. Pour chaque feuille : premiere et derniere
  annee reelles de chaque colonne utile (pas celle du titre), annees manquantes a
  l'interieur de l'etendue (trous), et l'unite relevee dans les en-tetes.
- C3 taille : les seules feuilles de C2, au format SERVI (JSON compact,
  `separators=(",", ":")`, `[annee, valeur]`), tiennent chacune sous le plafond MCP
  de 200 Ko, et toutes ensemble sous 200 Ko (sinon : une feuille par appel).
- C4 raccord : pour chaque colonne de C2 dont l'etendue recouvre au moins dix ans
  avec un gel de la Banque mondiale (`commodities_pink_sheet_series`, fige dans
  `docs/phase0/p22-boe-pinksheet.json`, lu par le MCP), on mesure sur les annees
  communes l'ecart de variation annuelle en points et la correlation. Les NIVEAUX
  ne se comparent que si l'unite est la meme (livres sterling contre dollars : non
  comparables, dit tel quel). Rien n'est lisse, rien n'est raccorde par nous.

VERDICTS (un seul, pour le classeur) :

- « sans licence claire » : C1 ne nomme pas l'OGL pour ce classeur. Il ne peut
  alors etre servi qu'a Daoudi, jamais republie ;
- « trop lourd » : une feuille de C2 depasse 200 Ko compact ;
- « servable en fichier fige » : C1 claire ou « usage interne » pour un outil
  personnel, ET chaque feuille de C2 <= 200 Ko.

Jamais de prix reel calcule par nous sans dire avec quel indice de prix.
Sortie 0 si la mesure va au bout, 3 si le classeur est absent.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://www.bankofengland.co.uk"
PAGE = BASE + "/statistics/research-datasets"
LEGAL = BASE + "/legal"
LIEN_RE = re.compile(r'href="([^"]*a-millennium-of-macroeconomic-data[^"]*\.xlsx)"', re.I)
XLSX = ROOT / "mesures" / "boe" / "a-millennium-of-macroeconomic-data-for-the-uk.xlsx"
FREEZE = ROOT / "docs" / "phase0" / "p22-boe.json"
PLAFOND_MCP = 200 * 1024
ENTETES = 15  # lignes d'en-tete lues par feuille
ANNEES_MIN = 50  # une colonne utile porte au moins 50 annees numeriques
UA = {"User-Agent": "Mozilla/5.0"}

# Mots des badges de S20 (anglais, tels qu'ils paraissent dans un classeur britannique).
BADGES = {
    "petrole": ("oil", "petroleum", "crude"),
    "gaz": ("natural gas",),
    "charbon": ("coal",),
    "or": ("gold",),
    "argent": ("silver",),
    "platine": ("platinum",),
    "cuivre": ("copper",),
    "aluminium": ("aluminium", "aluminum"),
    "nickel": ("nickel",),
    "zinc": ("zinc",),
    "fer": ("iron ore", "pig iron", "iron"),
    "etain": ("tin",),
    "ble": ("wheat",),
    "mais": ("maize", "corn"),
    "riz": ("rice",),
    "soja": ("soya", "soy"),
    "orge": ("barley",),
    "cafe": ("coffee",),
    "cacao": ("cocoa",),
    "sucre": ("sugar",),
    "coton": ("cotton",),
    "laine": ("wool",),
    "palme": ("palm",),
    "colza": ("rapeseed",),
    "boeuf": ("beef",),
    "porc": ("pork",),
    "volaille": ("poultry",),
}


def _http(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.read()


def fetch() -> int:
    """Releve le lien du classeur SUR la page, puis le telecharge avec son empreinte."""
    html = _http(PAGE).decode("utf-8", "replace")
    liens = sorted(set(LIEN_RE.findall(html)))
    if len(liens) != 1:
        sys.stdout.write(f"liens du classeur sur la page : {liens} (un seul attendu)\n")
        return 3
    url = BASE + liens[0] if liens[0].startswith("/") else liens[0]
    XLSX.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r, XLSX.open("wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
            h.update(chunk)
    sys.stdout.write(f"{url}\n{XLSX.stat().st_size} octets, sha256 {h.hexdigest()}, le {date.today()}\n")
    return 0


YEAR_RE = re.compile(r"^\s*(1\d{3}|20\d{2})(?:[-/\sMmQq.]\d{1,2})?\s*$")
UNIT_RE = re.compile(
    r"£|pence|shilling|\bper\b|index|=\s*100|\bmn\b|tonnes|bushels|quarters|volume|000s|%|\$|price|output|yield",
    re.I,
)
NATURE_PRIX = re.compile(r"price|£\s*per|pence|shilling|\bper (ton|tonne|bushel|quarter|ounce|oz|lb|cwt)", re.I)
NATURE_QTE = re.compile(r"output|volume|tonnes|bushel|quarters|production|yield|sacks|tons|acres|hectare", re.I)


def year_of(v) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v) if float(v).is_integer() and 1000 <= v <= 2100 else None
    if hasattr(v, "year") and not isinstance(v, str):
        return v.year
    if isinstance(v, str):
        m = YEAR_RE.match(v)
        return int(m.group(1)) if m else None
    return None


def is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def _kw_re(mots) -> re.Pattern:
    return re.compile(r"(?<![a-z])(?:" + "|".join(re.escape(m) for m in mots) + r")(?![a-z])", re.I)


BADGE_RES = {b: _kw_re(m) for b, m in BADGES.items()}


def badges_of(texte: str) -> list[str]:
    return [b for b, rx in BADGE_RES.items() if rx.search(texte)]


def read_sheet(ws) -> list[tuple]:
    return [tuple(r[:130]) for r in ws.iter_rows(values_only=True)]


def find_blocks(rows: list[tuple]) -> tuple[int, list[tuple[int, int]]]:
    """Colonne des annees (parmi les trois premieres) et blocs [debut, fin) de lignes-annees."""
    best, ycol = 0, 0
    for c in range(3):
        n = sum(1 for r in rows if len(r) > c and year_of(r[c]) is not None)
        if n > best:
            best, ycol = n, c
    blocks: list[tuple[int, int]] = []
    start = last_year = last_row = None
    for i, r in enumerate(rows):
        y = year_of(r[ycol]) if len(r) > ycol else None
        if y is None:
            if start is not None and i - last_row >= 3:
                blocks.append((start, last_row + 1))
                start = None
            continue
        if start is not None and y < last_year - 1:  # une annee qui recule : nouveau tableau
            blocks.append((start, last_row + 1))
            start = None
        if start is None:
            start = i
        last_year, last_row = y, i
    if start is not None:
        blocks.append((start, last_row + 1))
    return ycol, blocks


def sheet_columns(title: str, rows: list[tuple]) -> list[dict]:
    """Une entree par colonne de chaque bloc : en-tetes, premiere et derniere annee reelles, trous."""
    ycol, blocks = find_blocks(rows)
    out = []
    prev_end = 0
    for bi, (a, b) in enumerate(blocks):
        width = max(len(r) for r in rows[a:b])
        haut = rows[max(prev_end, a - 8) : a]
        if bi == 0:
            haut = rows[:ENTETES] + haut
        for c in range(width):
            if c == ycol:
                continue
            textes = []
            for r in haut:
                v = r[c] if len(r) > c else None
                if isinstance(v, str) and v.strip() and v.strip() not in textes:
                    textes.append(" ".join(v.split())[:140])
            par_an: dict[int, float] = {}
            points = 0
            for r in rows[a:b]:
                y = year_of(r[ycol])
                v = r[c] if len(r) > c else None
                if y is not None and is_num(v):
                    points += 1
                    par_an.setdefault(y, v)
            if not par_an:
                continue
            ys = sorted(par_an)
            entete = " | ".join(textes)
            out.append(
                {
                    "feuille": title,
                    "bloc": bi + 1,
                    "colonne": c,
                    "entete": entete,
                    "unites": [t for t in textes if UNIT_RE.search(t)][:3],
                    "premiere_annee": ys[0],
                    "derniere_annee": ys[-1],
                    "annees": len(ys),
                    "trous": (ys[-1] - ys[0] + 1) - len(ys),
                    "points": points,
                    "sous_annuelle": points > len(ys),
                    "badges": badges_of(title + " " + entete),
                    "_points": [[y, round(par_an[y], 4)] for y in ys],
                }
            )
        prev_end = b
    return out


def compact_bytes(points: list) -> int:
    import json

    return len(json.dumps(points, separators=(",", ":")).encode())


def nature(col: dict) -> str:
    t = col["entete"]
    if NATURE_PRIX.search(t):
        return "prix"
    if NATURE_QTE.search(t):
        return "quantite"
    return "autre"


def measure() -> dict:
    import openpyxl

    wb = openpyxl.load_workbook(XLSX, read_only=True, data_only=True)
    prop = wb.properties
    res: dict = {
        "classeur": XLSX.name,
        "octets": XLSX.stat().st_size,
        "sha256": hashlib.sha256(XLSX.read_bytes()).hexdigest(),
        "feuilles": len(wb.worksheets),
        "proprietes": {
            "titre": prop.title,
            "createur": prop.creator,
            "cree": str(prop.created),
            "modifie": str(prop.modified),
        },
        "texte_licence": [],
        "colonnes": [],
    }
    for ws in wb.worksheets:
        rows = read_sheet(ws)
        if ws.title in ("Disclaimer", "Corrections to V3.1", "Front page"):
            for r in rows:
                for v in r:
                    if isinstance(v, str) and re.search(
                        r"licen|copyright|permission|please cite|open government|version|updated|©", v, re.I
                    ):
                        res["texte_licence"].append({"feuille": ws.title, "texte": " ".join(v.split())[:300]})
        cols = [c for c in sheet_columns(ws.title, rows) if c["annees"] >= ANNEES_MIN and c["badges"]]
        res["colonnes"].extend(cols)
    return res


def main() -> int:
    import json

    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    args = ap.parse_args()
    if args.fetch:
        return fetch()
    if not XLSX.exists():
        sys.stdout.write("classeur absent : lancer --fetch\n")
        return 3
    res = measure()
    for c in res["colonnes"]:
        c["octets_compact"] = compact_bytes(c["_points"])
        c["nature"] = NATURE_LUE.get((c["feuille"][:3].strip(". "), c["colonne"]), nature(c))
    out = ROOT / "mesures" / "boe" / "mesure.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.stdout.write(f"{res['feuilles']} feuilles, {len(res['colonnes'])} colonnes candidates -> {out.name}\n")
    verdict = conclure(res)
    sys.stdout.write(json.dumps(verdict, ensure_ascii=False, indent=1) + "\n")
    if args.freeze:
        res["verdict"] = verdict
        for c in res["colonnes"]:
            c.pop("_points")
        FREEZE.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"ecrit {FREEZE.name}\n")
    return 0


# NATURE LUE DANS LE CLASSEUR, ecrite APRES la premiere mesure (CORRECTION de la regle, dite ici) :
# le filtre par mots de `nature()` laisse « autre » des colonnes dont le titre de tableau est sur
# une autre cellule. Lus dans l'extrait de chaque feuille : A3 ligne 11 (« Beef / Pork / Wool »,
# unite « m. lb », sous les tableaux 3.06 et 3.07) et A4 ligne 8 (Tin, Iron, Coal, Wool/Textiles,
# sous « Table 4.02: Output of key industries »). Toutes des QUANTITES. Les colonnes de A13,
# A15, A16, A36, W2 nomment un metal ou un charbon sans etre ni un prix ni une quantite de la
# matiere (ajustements de comptes, valeur ajoutee, soldes de balance, bilans) : « autre ».
NATURE_LUE = {
    ("A3", 29): "quantite",
    ("A3", 32): "quantite",
    ("A3", 33): "quantite",
    ("A4", 2): "quantite",
    ("A4", 3): "quantite",
    ("A4", 4): "quantite",
    # Le filtre par mots a pris pour des PRIX : le salaire des mineurs de charbon (A47, pence par
    # jour : un salaire) et les exportations reelles de coton (M2, « 1880 constant prices » : des
    # exportations en valeur constante). La consommation de coton brut (M2, balles par semaine)
    # est une quantite.
    ("A47", 26): "autre",
    ("M2", 6): "autre",
    ("M2", 8): "autre",
    ("M2", 7): "quantite",
}
PINK = ROOT / "docs" / "phase0" / "p22-boe-pinksheet.json"
PINK_CLES = ("crude_oil_brent", "crude_oil_wti", "crude_oil_dubai")


def _corr(a: list[float], b: list[float]) -> float:
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    return cov / (va * vb) ** 0.5


def raccord(points: list, pink: dict, debut: int = 0) -> dict:
    """C4 : ecart de NIVEAU (meme unite, $/baril) et de variation annuelle, sur les annees communes."""
    boe = {int(y): v for y, v in points}
    out = {}
    for cle in PINK_CLES:
        s = pink["series"].get(cle)
        if not s:
            continue
        pk = {int(a): v for a, v in s["moyenne_annuelle"].items()}
        ans = sorted(a for a in set(boe) & set(pk) if a >= debut)
        if len(ans) < 10:
            continue
        niv = [abs(boe[a] - pk[a]) / pk[a] * 100 for a in ans]
        var_b = [(boe[a] / boe[a - 1] - 1) * 100 for a in ans if a - 1 in boe and a - 1 in pk]
        var_p = [(pk[a] / pk[a - 1] - 1) * 100 for a in ans if a - 1 in boe and a - 1 in pk]
        ecarts = sorted(abs(x - y) for x, y in zip(var_b, var_p))
        a_max_niv = max(ans, key=lambda a: abs(boe[a] - pk[a]) / pk[a])
        niv.sort()
        out[cle] = {
            "annees_communes": len(ans),
            "de": ans[0],
            "a": ans[-1],
            "ecart_niveau_median_pct": round(niv[len(niv) // 2], 2),
            "ecart_niveau_max_pct": round(niv[-1], 2),
            "annees_ecart_niveau_sup_10_pct": sum(1 for x in niv if x > 10),
            "ecart_variation_median_pt": round(ecarts[len(ecarts) // 2], 2),
            "ecart_variation_max_pt": round(ecarts[-1], 2),
            "correlation_variations": round(_corr(var_b, var_p), 4),
            "annee_du_plus_grand_ecart_de_niveau": a_max_niv,
            "boe_et_banque_mondiale_cette_annee": [boe[a_max_niv], pk[a_max_niv]],
        }
    return out


def conclure(res: dict) -> dict:
    cols = [c for c in res["colonnes"] if c["nature"] in ("prix", "quantite")]
    par_feuille: dict[str, int] = {}
    for c in cols:
        par_feuille[c["feuille"]] = par_feuille.get(c["feuille"], 0) + c["octets_compact"]
    prix = [c for c in cols if c["nature"] == "prix" and "petrole" in c["badges"]]
    doublons = {}
    if len(prix) > 1:
        base = dict(map(tuple, prix[0]["_points"]))
        for c in prix[1:]:
            autre = dict(map(tuple, c["_points"]))
            doublons[c["feuille"]] = {str(y): [base.get(y), v] for y, v in autre.items() if base.get(y) != v}
    pink = json.loads(PINK.read_text(encoding="utf-8")) if PINK.exists() else None
    badges_prix = sorted({b for c in cols if c["nature"] == "prix" for b in c["badges"]})
    badges_qte = sorted({b for c in cols if c["nature"] == "quantite" for b in c["badges"]})
    return {
        "colonnes_utiles": len(cols),
        "octets_compact_par_feuille": par_feuille,
        "octets_compact_total": sum(par_feuille.values()),
        "plafond_mcp": PLAFOND_MCP,
        "badges_avec_un_prix": badges_prix,
        "badges_avec_une_quantite_seulement": sorted(set(badges_qte) - set(badges_prix)),
        "serie_petrole_en_triple": doublons,
        "raccord_banque_mondiale": raccord(prix[0]["_points"], pink) if prix and pink else "non mesure",
        # la serie de la Banque d'Angleterre change de cotation en 1984 (Arabian Light affiche
        # jusque-la, Brent ensuite, d'apres sa propre note) : le raccord est mesure aussi depuis 1984
        "raccord_banque_mondiale_depuis_1984": raccord(prix[0]["_points"], pink, 1984) if prix and pink else "non mesure",
    }


if __name__ == "__main__":
    sys.exit(main())
