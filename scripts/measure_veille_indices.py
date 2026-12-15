"""D145 — après la séance, la veille d'un indice est-elle celle de son cours ?

    python -m scripts.measure_veille_indices collecte --jusqua 2026-12-08T20:40:00Z
    python -m scripts.measure_veille_indices            # relit le gel, rend le verdict

`collecte` relit chaque indice toutes les dix minutes et AJOUTE ses lectures au
gel : plusieurs réveils se relaient sur une même soirée. Les métadonnées et les
lignes sont celles que lit `_sync_fetch_market_history`.

Connu AVANT d'écrire ces critères, le mardi 2026-12-08 à 18:52 UTC au MCP : les
treize indices servis (`SERVIS`). `^AXJO` et `^HSI` portent en `previousClose`
la clôture du 04/12 pour un cours du 08/12, les onze autres la ligne
quotidienne précédente ; le pourcentage publié est juste sur ces deux-là. Aucune
lecture des indices de `NEUFS`, qui jugent donc la règle.

Définitions, pour une lecture :

- « jour » : date locale du cours ; « ligne 1 » et « ligne 2 » : dernière et
  avant-dernière clôtures quotidiennes datées avant ce jour ;
- « accord » de deux niveaux : moins de 0,02 % d'écart (seuil de D126) ;
- « confondue » : veille égale au cours à 1e-6 près. Cas de D120 et D126, déjà
  réglé : ces lectures sont comptées et sorties des critères ;
- « décrochée » : veille non confondue, en désaccord avec la ligne 1 ;
- « publiée » : veille déduite de `regularMarketChangePercent`,
  cours / (1 + pourcentage / 100).

Critères fixés AVANT la lecture :

- C1 (le défaut est général) : au moins une veille décrochée sur un indice de
  `NEUFS`. Sinon il n'est établi que sur `^AXJO` et `^HSI`.
- C2 (c'est la clôture d'avant-hier) : 100 % des veilles décrochées s'accordent
  à la ligne 2.
- C3 (deux témoins contre un) : sur 100 % des lectures décrochées, la veille
  publiée s'accorde à la ligne 1.
- C4 (la ligne 1 ne ment pas hors du défaut) : sur 100 % des lectures non
  décrochées, la veille publiée s'accorde à la ligne 1, sur au moins 20 indices.
- C5 (durée) : lectures décrochées sur au moins deux soirs, dont un lundi (jour
  du cours). Tant qu'il n'est pas tenu, rien n'est codé.

Règle retenue si C2 à C5 passent : veille en désaccord avec la ligne 1 ET
veille publiée en accord avec elle -> variation sur la ligne 1
(`previous_daily_row`). Si C3 échoue : `null` nommé quand les trois se
contredisent. Si C2 échoue seul, la cause n'est pas celle qu'on croit : la
chercher avant de coder.

Informatif : première et dernière lecture décrochées, par indice et par jour.

Règle R2, écrite le 2026-12-09 vers 13:30 UTC APRÈS la lecture de la nuit du 08
au 09/12 : à l'ouverture de Wellington (21:00 UTC) puis de Sydney (23:00 UTC),
la ligne quotidienne de la veille disparaît alors que `previousClose` et le
pourcentage publié redeviennent justes ; C2 et C3 tombent, la ligne 1 ne peut
pas arbitrer seule. R2 prend la valeur sur laquelle deux témoins sur trois
s'accordent (veille, veille publiée, ligne 1), `null` quand aucun accord.
La « vraie » veille d'une lecture est la dernière clôture avant son jour dans
l'UNION des lignes lues sur tout le gel pour ce symbole (une ligne disparue à
une lecture reste vue aux autres). Née sur le gel d'avant `R2_FROM`, elle n'est
jugée que sur les lectures postérieures :

- R2a : 0 lecture fausse (valeur retenue en désaccord avec la vraie veille).
- R2b : la ligne de la veille manquante (ligne 1 antérieure à la vraie veille)
  vue sur au moins deux indices après `R2_FROM` ; sinon R2 n'est pas jugée sur
  le cas qui l'a fait naître.
- `null` compté, et nommé par indice : un `null` n'est pas une faute, mais un
  indice servi qui sort `null` toute une soirée se dit avant de coder.

Référence corrigée le 2026-12-11 vers 02:00 UTC, APRÈS la lecture de la nuit
du 10 au 11/12 (`r2_cours`) : la ligne quotidienne du 10/12 n'a jamais été
servie aux places d'Asie-Pacifique de toute la nuit, et celles de `^NZ50` ont
été récrites deux jours après leur séance. La « vraie » veille tirée des seules
lignes est alors fausse elle-même. `r2_cours` prend pour clôture d'un jour le
dernier cours lu ce jour-là, la ligne seulement à défaut ; `r2` reste calculé
tel qu'écrit, pour qu'on voie l'écart. `lignes_reecrites` nomme les lignes dont
la valeur change après leur séance. Cette référence étant écrite après lecture,
`r2_cours` n'est jugeant que sur les lectures du lundi 14/12 et après.

Un symbole illisible est noté `error` à cette lecture, jamais remplacé. Sortie
3, rien d'écrit, si aucune lecture n'aboutit.

Critères `effet`, écrits le 2026-12-15 vers 02:10 UTC APRÈS la nuit du 14 au 15
et AVANT toute lecture du soir du 15. Le lundi n'a montré aucune veille
d'avant-hier (R2 n'y a rien corrigé) et sa seule lecture fausse (Shanghai à
l'ouverture) est une lecture où R2 sert la même valeur qu'aujourd'hui : R2a et
C5 ne disent rien de ce que le code changerait. Jugés sur les seules lectures
d'après `EFFET_FROM`, contre la référence `r2_cours`, et comparés à ce qui est
servi aujourd'hui (la veille annoncée) :

- E1 : 0 lecture où R2 remplace une veille juste par une valeur fausse ;
- E2 : au moins 50 lectures corrigées, sur au moins 5 indices ;
- E3 : `null` à la place d'une veille juste sur 0,5 % des lectures au plus.

E1 à E3 tenus : le code (branche `fix/d145-veille-indices`) se livre.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

OUT = "docs/phase0/veille-indices.json"
SERVIS = (
    "^GSPC", "^IXIC", "^DJI", "^RUT", "^VIX", "^FCHI", "^GDAXI", "^FTSE",
    "^STOXX50E", "^N225", "^HSI", "^KS11", "^AXJO",
)
NEUFS = (
    "^NZ50", "^AORD", "^TWII", "^STI", "^KLSE", "^JKSE", "000001.SS", "399001.SZ",
    "^BSESN", "^NSEI", "^HSCE", "^KQ11", "^IBEX", "^AEX", "^SSMI", "^BFX",
    "FTSEMIB.MI", "^GSPTSE", "^BVSP", "^MXX",
)
R2_FROM = "2026-12-09T14:00:00Z"
EFFET_FROM = "2026-12-15T06:00:00Z"
EVERY_SECONDS = 600
SAME_RATIO = 1e-6
GAP_PCT = 0.02


def load() -> list[dict]:
    if not os.path.exists(OUT):
        return []
    with open(OUT, encoding="utf-8") as fh:
        return json.load(fh)["reads"]


def save(reads: list[dict]) -> None:
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('{"reads": [\n')
        fh.write(",\n".join(json.dumps(r, ensure_ascii=False) for r in reads))
        fh.write("\n]}\n")


def collect(until: datetime) -> int:
    from curl_cffi import requests as curl_requests

    from scripts.measure_ouverture_indices import read_symbol

    session = curl_requests.Session(impersonate="chrome124")
    reads, read_ok = load(), 0
    while True:
        turn = time.monotonic()
        batch = [read_symbol(session, s) for s in (*SERVIS, *NEUFS)]
        read_ok += sum("error" not in r for r in batch)
        reads += batch
        # Réécrit à chaque tour : un arrêt du poste ne perd pas la soirée.
        if read_ok:
            save(reads)
        wait = max(0.0, EVERY_SECONDS - (time.monotonic() - turn))
        if datetime.now(timezone.utc).timestamp() + wait > until.timestamp():
            break
        time.sleep(wait)
    if not read_ok:
        sys.stdout.write("aucune lecture -- rien d'ecrit\n")
        return 3
    return 0


def agree(a: float | None, b: float | None) -> bool:
    return bool(a and b) and abs(a / b - 1) * 100 <= GAP_PCT


def judge(read: dict) -> dict | None:
    """La lecture jugée, `None` quand un de ses termes manque."""
    price, prev = read["regularMarketPrice"], read["previousClose"]
    pct, at, tz = (
        read["regularMarketChangePercent"], read["regularMarketTime"],
        read["exchangeTimezoneName"],
    )
    if not prev or pct is None or at is None or not tz:
        return None
    day = datetime.fromtimestamp(at, timezone.utc).astimezone(ZoneInfo(tz)).date().isoformat()
    before = [c for d, c in read["rows"] if d < day]
    if len(before) < 2:
        return None
    merged = abs(price / prev - 1) <= SAME_RATIO
    published = price / (1 + pct / 100)
    return {
        "symbol": read["symbol"], "read_at": read["read_at"], "day": day, "merged": merged,
        "prev": prev, "published": published, "row1": before[-1],
        "row1_date": [d for d, _ in read["rows"] if d < day][-1],
        "stale": not merged and not agree(prev, before[-1]),
        "prev_is_row2": agree(prev, before[-2]),
        "published_is_row1": agree(published, before[-1]),
    }


def r2_base(j: dict) -> float | None:
    """Deux témoins sur trois ; `None` quand aucun ne s'accorde à un autre."""
    if agree(j["prev"], j["published"]) or agree(j["prev"], j["row1"]):
        return j["prev"]
    if agree(j["published"], j["row1"]):
        return j["row1"]
    return None


def read_day(read: dict) -> str | None:
    at, tz = read.get("regularMarketTime"), read.get("exchangeTimezoneName")
    if at is None or not tz:
        return None
    return datetime.fromtimestamp(at, timezone.utc).astimezone(ZoneInfo(tz)).date().isoformat()


def closed(read: dict, d: str, day: str | None) -> bool:
    """La séance du jour `d` est-elle finie à cette lecture ?

    Antérieure au jour du cours, ou jour du cours quand la séance annoncée
    (`session_start`) commence après le cours : la place attend la suivante.
    """
    if not day:
        return False
    if d < day:
        return True
    start, at = read.get("session_start"), read.get("regularMarketTime")
    return d == day and bool(start and at) and start > at


def closes(reads: list[dict]) -> list[tuple[str, str, float, str]]:
    """(symbole, jour, clôture, lecture) vus séance close, lignes et cours, dans l'ordre."""
    out = []
    for r in sorted((r for r in reads if "error" not in r), key=lambda r: r["read_at"]):
        day = read_day(r)
        for d, c in r["rows"]:
            if closed(r, d, day):
                out.append((r["symbol"], d, c, r["read_at"]))
        if day and r["regularMarketPrice"] and closed(r, day, day):
            out.append((r["symbol"], day, r["regularMarketPrice"], r["read_at"]))
    return out


def references(reads: list[dict], by_price: bool) -> dict[str, dict[str, float]]:
    """Clôture de chaque jour, par symbole.

    Lignes seules (`by_price` faux) : la référence écrite avec R2, ligne la plus
    récente. Avec `by_price` (ajout du 2026-12-11, voir `r2_cours`) : la valeur
    la plus récente vue séance close, ligne ou cours.
    """
    out: dict[str, dict[str, float]] = {}
    if by_price:
        for s, d, c, _ in closes(reads):
            out.setdefault(s, {})[d] = c
        return out
    for r in sorted((r for r in reads if "error" not in r), key=lambda r: r["read_at"]):
        out.setdefault(r["symbol"], {}).update({d: c for d, c in r["rows"]})
    return out


def previous_weekday(day: str) -> str:
    d = date.fromordinal(date.fromisoformat(day).toordinal() - 1)
    while d.weekday() >= 5:
        d = date.fromordinal(d.toordinal() - 1)
    return d.isoformat()


def rewritten_rows(reads: list[dict]) -> dict[str, list[str]]:
    """Jours dont la clôture, vue séance close, change ensuite de plus de 0,02 %."""
    seen: dict[tuple[str, str], float] = {}
    out: dict[str, set[str]] = {}
    for s, d, c, _ in closes(reads):
        if (s, d) in seen and not agree(seen[(s, d)], c):
            out.setdefault(s, set()).add(d)
        seen[(s, d)] = c
    return {s: sorted(ds) for s, ds in sorted(out.items())}


def r2(reads: list[dict], kept: list[dict], by_price: bool = False) -> dict:
    union = references(reads, by_price)
    out = {k: {"juste": 0, "null": 0, "faux": [], "ligne_manquante": []}
           for k in ("avant", "apres")}
    if by_price:
        for side in out.values():
            side["sans_reference"] = []
    nulls: dict[str, int] = {}
    for j in kept:
        side = out["apres" if j["read_at"] >= R2_FROM else "avant"]
        true_date = max(d for d in union[j["symbol"]] if d < j["day"])
        truth = union[j["symbol"]][true_date]
        # Le jour ouvré d'avant jamais vu séance close : pas d'arbitre, pas de
        # jugement (Wellington ouvre à 21:00 UTC, avant que la collecte ait vu
        # sa clôture). Un jour férié tombe ici aussi : prudent, jamais faux.
        if by_price and true_date < previous_weekday(j["day"]):
            side["sans_reference"].append(f"{j['symbol']} {j['read_at']}")
            continue
        if j["row1_date"] < true_date and j["symbol"] not in side["ligne_manquante"]:
            side["ligne_manquante"].append(j["symbol"])
        base = r2_base(j)
        if base is None:
            side["null"] += 1
            nulls[j["symbol"]] = nulls.get(j["symbol"], 0) + 1
        elif agree(base, truth):
            side["juste"] += 1
        else:
            side["faux"].append(f"{j['symbol']} {j['read_at']}")
    for side in out.values():
        side["ligne_manquante"].sort()
    return {**out, "null_par_indice": nulls,
            "r2a": not out["apres"]["faux"], "r2b": len(out["apres"]["ligne_manquante"]) >= 2}


def effet(reads: list[dict], kept: list[dict], since: str = EFFET_FROM) -> dict:
    """Ce que R2 change face à la veille annoncée, sur les lectures dès `since`."""
    union = references(reads, by_price=True)
    n = {"jugees": 0, "corrigees": 0, "degradees": 0, "null_au_lieu_de_juste": 0,
         "inchangees_fausses": 0}
    fixed: set[str] = set()
    for j in kept:
        if j["read_at"] < since:
            continue
        true_date = max(d for d in union[j["symbol"]] if d < j["day"])
        if true_date < previous_weekday(j["day"]):
            continue
        truth, base = union[j["symbol"]][true_date], r2_base(j)
        today_ok = agree(j["prev"], truth)
        n["jugees"] += 1
        if base == j["prev"]:
            n["inchangees_fausses"] += not today_ok
        elif base is None:
            n["null_au_lieu_de_juste"] += today_ok
        elif agree(base, truth):
            if not today_ok:
                n["corrigees"] += 1
                fixed.add(j["symbol"])
        else:
            n["degradees"] += today_ok
    return {
        **n, "indices_corriges": sorted(fixed),
        "e1": n["jugees"] > 0 and not n["degradees"],
        "e2": n["corrigees"] >= 50 and len(fixed) >= 5,
        "e3": n["jugees"] > 0 and n["null_au_lieu_de_juste"] <= 0.005 * n["jugees"],
    }


def analyse(reads: list[dict]) -> dict:
    errors = sum("error" in r for r in reads)
    judged = [judge(r) for r in reads if "error" not in r]
    kept = [j for j in judged if j and not j["merged"]]
    stale = [j for j in kept if j["stale"]]
    sound = [j for j in kept if not j["stale"]]
    spans: dict[str, dict] = {}
    for j in stale:
        span = spans.setdefault(
            f"{j['symbol']} {j['day']}", {"first": j["read_at"], "last": None, "reads": 0}
        )
        span["last"] = j["read_at"]
        span["reads"] += 1
    days = sorted({j["day"] for j in stale})
    c4_failed = sorted({j["symbol"] for j in sound if not j["published_is_row1"]})
    n_sound = len({j["symbol"] for j in sound})
    return {
        "reads": len(reads), "errors": errors,
        "unjudged": sorted({r["symbol"] for r, j in zip(
            [r for r in reads if "error" not in r], judged) if j is None}),
        "merged": sum(bool(j and j["merged"]) for j in judged),
        "stale": spans,
        "c1": any(j["symbol"] in NEUFS for j in stale),
        "c2": [sum(j["prev_is_row2"] for j in stale), len(stale),
               bool(stale) and all(j["prev_is_row2"] for j in stale)],
        "c3": [sum(j["published_is_row1"] for j in stale), len(stale),
               bool(stale) and all(j["published_is_row1"] for j in stale)],
        "c4": [sum(j["published_is_row1"] for j in sound), len(sound), n_sound,
               n_sound >= 20 and not c4_failed],
        "c4_failed": c4_failed,
        "c5": [days, len(days) >= 2 and any(date.fromisoformat(d).weekday() == 0 for d in days)],
        "r2": r2(reads, kept),
        "r2_cours": r2(reads, kept, by_price=True),
        "effet": effet(reads, kept),
        "lignes_reecrites": rewritten_rows(reads),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", nargs="?", choices=("collecte", "analyse"), default="analyse")
    parser.add_argument("--jusqua", help="instant ISO 8601 avec fuseau ; absent : un seul tour")
    args = parser.parse_args()
    if args.action == "collecte":
        until = (
            datetime.fromisoformat(args.jusqua) if args.jusqua else datetime.now(timezone.utc)
        )
        code = collect(until)
        if code:
            return code
    sys.stdout.write(json.dumps(analyse(load()), indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
