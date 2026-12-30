"""L'entrepôt de prix en masse (S24) et sa première lecture, `universe_returns` (S25).

R119-1 (lot P26). Mesure : `docs/parallele/P26.md` (R118,
`docs/phase0/entrepot-prix-mesure.json`). Le contenant est décidé (DuckDB sur
Parquet, Daoudi le 2026-12-20), le stockage aussi (un volume Railway, « oui »
au ticket `#1467` le 2026-12-30). Ce module écrit et lit des fichiers ; il ne
touche jamais la base Postgres, et il ne lit jamais la source à la volée.

## 1. La disposition sur disque

Sous la racine `ENTREPOT_PRIX_DIR` :

- `titres.parquet` : l'univers (symbole, cik, nom, place, devise), figé au
  début d'un remplissage ;
- `lots/lot-NNNNN.parquet` : ce que la collecte a rapporté, un fichier par lot
  de symboles. C'est la **reprise** : un remplissage interrompu repart du
  premier lot absent, sans relire la source pour les autres ;
- `seances/place=X/annee=AAAA/*.parquet` : les lots compactés, partitionnés
  par place et par année comme S24 le demande (R118 : 9,45 octets par ligne en
  ZSTD, ≈ 120 Mo pour la vague US). C'est la seule partie que la lecture lit.

## 2. Le prix : la clôture ajustée de Yahoo, et pas de « clôture brute »

R118 a mesuré que Yahoo sert `Close` **déjà corrigé des divisions** (SNDK
vaut ~100 $ avant sa division 8:1 du 2026-11-20, pas ~800 $). La colonne
`cloture` est donc gardée sous ce nom, avec la division du jour (`division`,
`null` sans division) : le cours réellement traité se reconstruit par
`cloture` × le produit des facteurs de division postérieurs. Le rendement se
calcule sur `cloture_ajustee` (dividendes et divisions), et c'est elle que les
prix de début et de fin servent.

## 3. La séance de référence : la dernière séance de la place ≤ la date

Mesuré à R118 : le 19/06/2026 est Juneteenth, bourse US fermée, et l'égalité
stricte sur la date excluait 303 titres sur 303. La séance de référence est
donc la dernière séance de la PLACE ≤ la date demandée (calculée sur tous les
titres de la place, pas sur le titre), et la réponse la nomme. Un titre sans
cours à cette séance est exclu et compté, jamais interpolé (S25).

## 4. Ce qui est compté, pour que rien ne disparaisse

`servis + exclus + sans_donnee = univers` (test de S25) :

- **sans donnée** : un titre de `titres.parquet` qui n'a aucune séance dans
  l'entrepôt (R118 : `SMX`, que Yahoo ne sert pas) ;
- **exclu** : un titre qui a des séances, mais aucune à la séance de début
  (coté après, ou radié avant) ;
- **servi** : tout le reste, avec ses drapeaux.

Les drapeaux nomment, ils ne retirent rien : `division` (une division datée
dans la fenêtre), `prix_fige` (au moins cinq séances de suite au même cours),
`trou` (moins de séances que sa place sur la fenêtre), `incomplet` (pas de
cours à la séance de fin : la dernière séance ≤ fin est prise, et nommée).

**Titres radiés** : Yahoo ne sert pas leur historique (R118 : FRC, SIVB, TWTR,
0 ligne) et aucune source gratuite n'a été trouvée. Chaque réponse le porte.

## 5. Le plafond

Pagination sous 204 800 octets. Mesuré le 2026-12-30 : 400 lignes au nom de
100 caractères (le plus long des 6 019 émetteurs SEC en fait 71) pèsent
159 330 octets en JSON compact, 176 Ko avec les quatre drapeaux sur chaque
ligne ; d'où `LIMIT_MAX = 400`. Les listes d'exclus et de sans-donnée sont
bornées à `SYMBOLES_MAX` noms (les nombres restent entiers) : sur douze ans,
la moitié de l'univers coté après 2014 aurait ajouté ~25 Ko et crevé le
plafond. `mode="summary"` ne sert que l'en-tête et les `limit` premières
lignes.

DuckDB est importé à l'appel, pas au chargement : l'API ne paie sa mémoire que
le jour où l'entrepôt est lu (R118 : roue de 47 Mo, empreinte dans le
processus non mesurée).
"""

from __future__ import annotations

import math
import os
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

import pandas as pd

__all__ = [
    "COLONNES_SEANCES",
    "COLONNES_TITRES",
    "EntrepotAbsent",
    "HORIZONS",
    "LIMIT_MAX",
    "compacter",
    "ecrire_lot",
    "ecrire_titres",
    "lots_ecrits",
    "maintenant",
    "racine_configuree",
    "universe_returns",
]

COLONNES_TITRES = ("symbole", "cik", "nom", "place", "devise")
COLONNES_SEANCES = (
    "date", "symbole", "place", "devise", "cloture", "cloture_ajustee",
    "volume", "division", "source", "fetched_at",
)
HORIZONS = {"1m": 1, "3m": 3, "6m": 6, "1y": 12, "2y": 24, "5y": 60, "10y": 120, "12y": 144}
LIMIT_MAX = 400
SYMBOLES_MAX = 500
SEANCES_FIGEES = 5
TRI = {"rendement": "rendement", "volatilite": "volatilite", "drawdown": "drawdown_max"}
BIAIS_SURVIVANT = (
    "biais du survivant non corrigé : les titres radiés n'ont pas d'historique "
    "dans l'entrepôt (aucune source gratuite trouvée)"
)


class EntrepotAbsent(RuntimeError):
    """La racine n'est pas configurée, ou rien n'y a encore été compacté."""


def racine_configuree() -> Path | None:
    brut = (os.getenv("ENTREPOT_PRIX_DIR") or "").strip()
    return Path(brut) if brut else None


def _posix(p: Path) -> str:
    return str(p).replace("\\", "/")


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------


def _ecrire_atomique(df: pd.DataFrame, cible: Path) -> Path:
    cible.parent.mkdir(parents=True, exist_ok=True)
    tmp = cible.with_suffix(".tmp")
    df.to_parquet(tmp, index=False, compression="zstd")
    os.replace(tmp, cible)
    return cible


def ecrire_titres(racine: Path, titres: list[dict]) -> Path:
    df = pd.DataFrame([{k: t.get(k) for k in COLONNES_TITRES} for t in titres], columns=list(COLONNES_TITRES))
    return _ecrire_atomique(df, racine / "titres.parquet")


def ecrire_lot(racine: Path, numero: int, df: pd.DataFrame) -> Path:
    """Un lot de séances, écrit d'un coup : un lot à moitié écrit n'existe pas."""
    manque = [c for c in COLONNES_SEANCES if c not in df.columns]
    if manque:
        raise ValueError(f"colonnes absentes du lot : {manque}")
    out = df[list(COLONNES_SEANCES)].copy()
    out["date"] = pd.to_datetime(out["date"]).dt.date
    return _ecrire_atomique(out, racine / "lots" / f"lot-{numero:05d}.parquet")


def lots_ecrits(racine: Path) -> set[int]:
    d = racine / "lots"
    if not d.is_dir():
        return set()
    return {int(f.stem.split("-")[1]) for f in d.glob("lot-*.parquet")}


def compacter(racine: Path) -> dict:
    """Les lots → `seances/`, partitionné par place et par année, puis bascule.

    La lecture ne voit jamais un entrepôt à moitié compacté : le nouveau
    dossier est écrit à côté, puis échangé avec l'ancien.
    """
    import duckdb

    if not lots_ecrits(racine):
        raise EntrepotAbsent(f"aucun lot sous {racine / 'lots'}")
    neuf, actuel, ancien = racine / "seances.neuf", racine / "seances", racine / "seances.ancien"
    shutil.rmtree(neuf, ignore_errors=True)
    con = duckdb.connect()
    con.execute(
        f"COPY (SELECT *, year(date) AS annee FROM read_parquet('{_posix(racine / 'lots')}/lot-*.parquet') "
        f"ORDER BY place, annee, symbole, date) TO '{_posix(neuf)}' "
        "(FORMAT PARQUET, PARTITION_BY (place, annee), COMPRESSION ZSTD)"
    )
    lignes, symboles = con.execute(
        f"SELECT count(*), count(DISTINCT symbole) FROM read_parquet('{_posix(neuf)}/**/*.parquet')"
    ).fetchone()
    shutil.rmtree(ancien, ignore_errors=True)
    if actuel.exists():
        os.replace(actuel, ancien)
    os.replace(neuf, actuel)
    shutil.rmtree(ancien, ignore_errors=True)
    octets = sum(f.stat().st_size for f in actuel.rglob("*.parquet"))
    return {"lignes": int(lignes), "symboles": int(symboles), "octets": int(octets)}


# ---------------------------------------------------------------------------
# Lecture : universe_returns (S25)
# ---------------------------------------------------------------------------


def _moins_mois(d: date, mois: int) -> date:
    a, m = divmod(d.year * 12 + d.month - 1 - mois, 12)
    m += 1
    jours = [31, 29 if (a % 4 == 0 and (a % 100 or a % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return date(a, m, min(d.day, jours[m - 1]))


_FENETRE = """
WITH t AS (SELECT symbole FROM read_parquet($titres) WHERE $place IS NULL OR place = $place),
p AS (
  SELECT s.symbole, s.place, s.date, s.cloture, s.cloture_ajustee AS aj, s.volume, s.division
  FROM read_parquet($seances, hive_partitioning = true) s
  WHERE s.annee BETWEEN $a0 AND $a1 AND s.date <= $fin AND s.symbole IN (SELECT symbole FROM t)
),
sp AS (
  SELECT place, max(date) FILTER (WHERE date <= $debut) AS sd, max(date) AS sf FROM p GROUP BY place
),
w AS (SELECT p.*, sp.sd, sp.sf FROM p JOIN sp USING (place) WHERE p.date >= sp.sd),
r AS (
  SELECT w.*,
    aj / lag(aj) OVER (PARTITION BY symbole ORDER BY date) AS ratio,
    aj / max(aj) OVER (PARTITION BY symbole ORDER BY date ROWS UNBOUNDED PRECEDING) - 1 AS dd,
    coalesce((cloture = lag(cloture) OVER (PARTITION BY symbole ORDER BY date))::INT, 0) AS meme
  FROM w
),
r2 AS (SELECT *, sum(1 - meme) OVER (PARTITION BY symbole ORDER BY date ROWS UNBOUNDED PRECEDING) AS ilot FROM r),
fige AS (SELECT symbole, max(n) AS plus_long FROM (SELECT symbole, ilot, count(*) AS n FROM r2 GROUP BY 1, 2) GROUP BY 1),
np AS (SELECT place, count(DISTINCT date) AS n FROM w GROUP BY place)
SELECT a.symbole, a.place, a.premiere, a.derniere, a.aj_debut, a.aj_fin, a.n, a.vol, a.dd_max,
       a.vol_moyen, a.n_div, a.sd, a.sf, np.n AS n_place, fige.plus_long
FROM (
  SELECT symbole, any_value(place) AS place, min(date) AS premiere, max(date) AS derniere,
         arg_min(aj, date) AS aj_debut, arg_max(aj, date) AS aj_fin, count(*) AS n,
         stddev_samp(CASE WHEN ratio > 0 THEN ln(ratio) END) * sqrt(252) AS vol,
         min(dd) AS dd_max, avg(cloture * volume) AS vol_moyen,
         count(division) FILTER (WHERE date > sd) AS n_div,
         any_value(sd) AS sd, any_value(sf) AS sf
  FROM r2 GROUP BY symbole
) a JOIN np USING (place) LEFT JOIN fige USING (symbole)
"""


def _r(x, n: int):
    if x is None:
        return None
    x = float(x)
    return None if math.isnan(x) else round(x, n)


def _quantile(tri: list[float], q: float) -> float:
    # Interpolation linéaire, la même que `quantile_cont` de DuckDB et `numpy.percentile`.
    pos = (len(tri) - 1) * q
    bas = math.floor(pos)
    haut = min(bas + 1, len(tri) - 1)
    return tri[bas] + (tri[haut] - tri[bas]) * (pos - bas)


def universe_returns(
    racine: Path | None = None,
    *,
    start: date | None = None,
    end: date | None = None,
    horizon: str | None = None,
    place: str | None = None,
    sort: Literal["rendement", "volatilite", "drawdown"] = "rendement",
    order: Literal["asc", "desc"] = "desc",
    limit: int = 50,
    offset: int = 0,
    mode: Literal["full", "summary"] = "full",
) -> dict:
    import duckdb

    racine = racine or racine_configuree()
    if racine is None:
        raise EntrepotAbsent("ENTREPOT_PRIX_DIR n'est pas posée")
    titres_f, seances_d = racine / "titres.parquet", racine / "seances"
    if not titres_f.exists() or not any(seances_d.rglob("*.parquet")):
        raise EntrepotAbsent(f"entrepôt vide sous {racine}")
    if sort not in TRI or order not in ("asc", "desc") or mode not in ("full", "summary"):
        raise ValueError("sort, order ou mode inconnu")
    if not 1 <= limit <= LIMIT_MAX or offset < 0:
        raise ValueError(f"limit entre 1 et {LIMIT_MAX}, offset positif")
    if (start is None) == (horizon is None):
        raise ValueError("donner start OU horizon, pas les deux ni aucun")
    if horizon is not None and horizon not in HORIZONS:
        raise ValueError(f"horizon parmi {', '.join(HORIZONS)}")

    con = duckdb.connect()
    seances_glob = f"{_posix(seances_d)}/**/*.parquet"
    titres_glob = _posix(titres_f)
    if end is None:
        end = con.execute(
            f"SELECT max(date) FROM read_parquet('{seances_glob}', hive_partitioning = true)"
        ).fetchone()[0]
    if horizon is not None:
        start = _moins_mois(end, HORIZONS[horizon])
    if start >= end:
        raise ValueError("start doit précéder end")

    titres = con.execute(
        "SELECT symbole, nom, place, devise FROM read_parquet($t) WHERE $p IS NULL OR place = $p",
        {"t": titres_glob, "p": place},
    ).fetchall()
    presents = {
        s for (s,) in con.execute(
            f"SELECT DISTINCT symbole FROM read_parquet('{seances_glob}', hive_partitioning = true)"
            + (" WHERE place = $p" if place else ""),
            {"p": place} if place else {},
        ).fetchall()
    }
    lignes = con.execute(
        _FENETRE,
        {"titres": titres_glob, "seances": seances_glob, "place": place, "debut": start, "fin": end,
         "a0": start.year - 1, "a1": end.year},
    ).fetchall()
    instantane = con.execute(
        f"SELECT max(fetched_at) FROM read_parquet('{seances_glob}', hive_partitioning = true)"
    ).fetchone()[0]

    meta = {s: (nom, pl, dev) for s, nom, pl, dev in titres}
    par_symbole = {row[0]: row for row in lignes}
    sans_donnee, exclus, servis, seances = [], [], [], {}
    for symbole in sorted(meta):
        nom, pl, dev = meta[symbole]
        if symbole not in presents:
            sans_donnee.append(symbole)
            continue
        row = par_symbole.get(symbole)
        if row is None or row[2] != row[11]:
            exclus.append(symbole)
            continue
        (_, place_s, premiere, derniere, aj_d, aj_f, n, vol, dd, vol_moy, n_div, sd, sf, n_place, plus_long) = row
        seances[place_s] = {"debut": sd.isoformat(), "fin": sf.isoformat()}
        drapeaux = []
        if n_div:
            drapeaux.append("division")
        if (plus_long or 0) >= SEANCES_FIGEES:
            drapeaux.append("prix_fige")
        if n < n_place:
            drapeaux.append("trou")
        if derniere < sf:
            drapeaux.append("incomplet")
        servis.append({
            "symbole": symbole, "nom": nom, "place": place_s, "devise": dev,
            "premiere_seance": premiere.isoformat(), "derniere_seance": derniere.isoformat(),
            "prix_debut": _r(aj_d, 4), "prix_fin": _r(aj_f, 4),
            "rendement": _r(aj_f / aj_d - 1, 6),
            "volatilite": _r(vol, 6), "drawdown_max": _r(dd, 6),
            "volume_moyen_devise": _r(vol_moy, 0), "seances": int(n), "drapeaux": drapeaux,
        })

    rdts = sorted(s["rendement"] for s in servis if s["rendement"] is not None)
    distribution = None
    if rdts:
        distribution = {
            "mediane": _r(_quantile(rdts, 0.5), 6),
            **{f"p{q}": _r(_quantile(rdts, q / 100), 6) for q in (5, 25, 75, 95)},
            "part_en_hausse": _r(sum(1 for x in rdts if x > 0) / len(rdts), 4),
        }

    cle = TRI[sort]
    presents_cle = [s for s in servis if s[cle] is not None]
    presents_cle.sort(key=lambda s: (s[cle], s["symbole"]), reverse=(order == "desc"))
    ordonnes = presents_cle + sorted((s for s in servis if s[cle] is None), key=lambda s: s["symbole"])
    page = ordonnes[offset:offset + limit] if mode == "full" else ordonnes[:limit]

    return {
        "fenetre": {"debut_demande": start.isoformat(), "fin_demandee": end.isoformat(), "horizon": horizon,
                    "seances_de_reference": dict(sorted(seances.items()))},
        "filtres": {"place": place},
        "univers": len(meta),
        "servis": len(servis),
        "exclus": {"nombre": len(exclus), "raison": "aucun cours à la séance de début",
                   "symboles": exclus[:SYMBOLES_MAX], "liste_complete": len(exclus) <= SYMBOLES_MAX},
        "sans_donnee": {"nombre": len(sans_donnee), "raison": "aucune séance dans l'entrepôt",
                        "symboles": sans_donnee[:SYMBOLES_MAX], "liste_complete": len(sans_donnee) <= SYMBOLES_MAX},
        "distribution": distribution,
        "rendement_parts_egales": _r(sum(rdts) / len(rdts), 6) if rdts else None,
        "prix": "clôture ajustée (dividendes et divisions), source Yahoo ; rendement en devise locale",
        "biais_survivant": BIAIS_SURVIVANT,
        "instantane": instantane,
        "tri": {"cle": sort, "ordre": order},
        "pagination": {"mode": mode, "limit": limit, "offset": offset if mode == "full" else 0,
                       "total": len(ordonnes)},
        "lignes": page,
    }


def maintenant() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
