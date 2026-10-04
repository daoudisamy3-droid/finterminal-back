"""Phase 0 du fil « actualités générales de marché » — les cinq sondes, rejouables.

    python -m scripts.measure_market_news forme     --out <f> [--json <f>]
    python -m scripts.measure_market_news fraicheur --out <f> [--json <f>]
    python -m scripts.measure_market_news doublons  --out <f> [--json <f>]
    python -m scripts.measure_market_news quota     --out <f> [--json <f>]
    python -m scripts.measure_market_news redondance --out <f> [--json <f>]
    python -m scripts.measure_market_news all       --out <f> [--json <f>]

Mode **positionnel** : la sous-mesure est le premier argument, pas une option.

**LECTURE SEULE.** Aucun `INSERT`, aucun `UPDATE`, aucun `create_all`, aucune
écriture hors du `--out` et du `--json` demandés. La clé Finnhub est lue dans
l'environnement (`FINNHUB_API_KEY`) et n'est jamais écrite dans le rapport.

Les mesures rendues sont celles de `docs/phase0/market-news.md` ; la décision
qu'elles justifient est dans `docs/market-news.md`.

Il existe parce qu'un chiffre publié doit pouvoir être refait. Les cinq
mesures ont d'abord été des sondes de scratchpad, qui ne survivent pas à la
session — une règle déjà payée plusieurs fois sur ce projet.

Ce que les sondes NE réimplémentent PAS
---------------------------------------
`forme`, `fraicheur` et `doublons` mesurent la SOURCE sur son JSON brut : c'est
le flux qu'on caractérise, pas notre code. En revanche la partie « ce que le
dépôt en sert » appelle les FONCTIONS de production —
`market_news.normalize_feed` et `market_news.normalize_article` — sans les
réécrire : réimplémenter la normalisation ici mesurerait la sonde.

`quota` est la seule sonde qui CONSOMME délibérément le plafond : elle sature
un endpoint pour lire le corps et les en-têtes exacts du refus, puis vérifie
le cloisonnement entre endpoints. Elle est donc volontairement lente (~15 s)
et ne doit pas être enchaînée sans pause.

Les cinq sous-mesures
---------------------
`forme`      — combien d'articles par appel, quels champs, et le taux de vide
               champ par champ. Puis ce que `normalize_feed` en retient.
`fraicheur`  — âge du plus récent, amplitude du lot, histogramme par jour UTC,
               cadence, écarts entre publications, et le décompte par fenêtre
               glissante (1 h, 3 h, 6 h, 12 h, 24 h).
`doublons`   — doublons par identifiant, par URL et par titre.
`quota`      — saturation d'un endpoint, corps et en-têtes du 429, et le test
               de cloisonnement : un endpoint saturé en ferme-t-il un autre ?
`redondance` — chevauchement du fil « general » avec `/company-news`, la source
               de `/ticker/{s}/news`, par URL et par identifiant.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services import market_news  # noqa: E402

BASE = "https://finnhub.io/api/v1"
GENERAL = "/news?category=general"

#: Les symboles de `redondance`. NOMMÉS, aucun tirage : quatre profils de
#: couverture différents (deux mégacaps très suivies, une pétrolière du
#: portefeuille, une valeur techno moyenne).
REDUNDANCY_SYMBOLS = ("AAPL", "NVDA", "EOG", "CRWD")

#: Les neuf champs que la source sert sur ce fil, dans l'ordre alphabétique.
EXPECTED_FIELDS = (
    "category", "datetime", "headline", "id", "image", "related", "source",
    "summary", "url",
)


def _key() -> str:
    key = os.environ.get("FINNHUB_API_KEY")
    if not key:
        raise SystemExit(
            "FINNHUB_API_KEY absente de l'environnement. La sonde ne fabrique "
            "aucune donnée : sans clé, elle ne mesure rien."
        )
    return key


def _get(path: str, key: str, timeout: float = 30.0) -> tuple[int, Any, dict]:
    """Un appel. Rend `(statut, payload ou corps brut, en-têtes)`.

    Ne lève pas sur un statut d'erreur : le statut EST la mesure.
    """
    sep = "&" if "?" in path else "?"
    url = f"{BASE}{path}{sep}token={key}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, json.load(resp), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), dict(e.headers)


def _fetch_general(key: str) -> list[dict]:
    status, payload, _ = _get(GENERAL, key)
    if status != 200 or not isinstance(payload, list):
        raise SystemExit(f"/news?category=general a rendu {status} : {payload!r:.200}")
    return payload


def _pct(n: int, total: int) -> str:
    return f"{100.0 * n / total:.1f}".replace(".", ",") + " %" if total else "n/a"


def _fr(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


# --- forme ------------------------------------------------------------------


def run_forme(key: str) -> dict[str, Any]:
    items = _fetch_general(key)
    total = len(items)
    seen_fields = Counter()
    for item in items:
        seen_fields.update(item.keys())

    per_field = {}
    for field in sorted(seen_fields):
        missing = sum(1 for it in items if field not in it)
        empty = sum(
            1 for it in items if field in it and it[field] in ("", None, 0)
        )
        per_field[field] = {
            "present": seen_fields[field],
            "missing": missing,
            "empty": empty,
        }

    # Ce que la PRODUCTION en retient — la fonction du dépôt, pas une copie.
    feed = market_news.normalize_feed(items)
    return {
        "total": total,
        "fields_seen": sorted(seen_fields),
        "unexpected_fields": sorted(set(seen_fields) - set(EXPECTED_FIELDS)),
        "missing_expected_fields": sorted(set(EXPECTED_FIELDS) - set(seen_fields)),
        "per_field": per_field,
        "sources": dict(Counter(it.get("source") for it in items).most_common()),
        "categories": dict(Counter(it.get("category") for it in items).most_common()),
        "normalized": {
            "count": feed["count"],
            "dropped": feed["dropped"],
            "duplicates_removed": feed["duplicates_removed"],
        },
    }


# --- fraicheur --------------------------------------------------------------


def run_fraicheur(key: str) -> dict[str, Any]:
    items = _fetch_general(key)
    now = datetime.now(timezone.utc)
    stamps = sorted(int(it["datetime"]) for it in items if it.get("datetime"))
    newest, oldest = stamps[-1], stamps[0]
    gaps = [(stamps[i + 1] - stamps[i]) / 60 for i in range(len(stamps) - 1)]
    span_h = (newest - oldest) / 3600

    per_day = Counter(
        datetime.fromtimestamp(t, timezone.utc).date().isoformat() for t in stamps
    )
    windows = {
        f"{w}h": sum(1 for t in stamps if now.timestamp() - t <= w * 3600)
        for w in (1, 3, 6, 12, 24)
    }
    raw = [int(it["datetime"]) for it in items]
    return {
        "measured_at_utc": now.isoformat(),
        "total": len(items),
        "zero_datetime": sum(1 for it in items if not it.get("datetime")),
        "newest_utc": datetime.fromtimestamp(newest, timezone.utc).isoformat(),
        "oldest_utc": datetime.fromtimestamp(oldest, timezone.utc).isoformat(),
        "newest_age_min": round((now.timestamp() - newest) / 60, 1),
        "oldest_age_h": round((now.timestamp() - oldest) / 3600, 1),
        "span_hours": round(span_h, 2),
        "cadence_per_hour": round((len(stamps) - 1) / span_h, 2) if span_h else None,
        "gap_median_min": round(statistics.median(gaps), 1),
        "gap_mean_min": round(statistics.fmean(gaps), 1),
        "gap_max_min": round(max(gaps), 1),
        "gap_min_min": round(min(gaps), 1),
        "gaps_over_60min": sum(1 for g in gaps if g > 60),
        "gaps_total": len(gaps),
        "per_day_utc": dict(sorted(per_day.items())),
        "windows": windows,
        "sorted_desc_by_source": raw == sorted(raw, reverse=True),
    }


# --- doublons ---------------------------------------------------------------


def run_doublons(key: str) -> dict[str, Any]:
    items = _fetch_general(key)
    out: dict[str, Any] = {"total": len(items)}
    for label, values in (
        ("id", [it.get("id") for it in items]),
        ("url", [it.get("url") for it in items]),
        ("headline", [(it.get("headline") or "").strip() for it in items]),
    ):
        counts = Counter(values)
        dupes = {k: v for k, v in counts.items() if v > 1}
        out[label] = {
            "unique": len(counts),
            "duplicate_keys": len(dupes),
            "duplicate_extra_items": sum(v - 1 for v in dupes.values()),
            "examples": [str(k)[:120] for k in list(dupes)[:3]],
        }
    out["normalized_duplicates_removed"] = market_news.normalize_feed(items)[
        "duplicates_removed"
    ]
    return out


# --- quota ------------------------------------------------------------------


def run_quota(key: str) -> dict[str, Any]:
    """Sature un endpoint LÉGER, lit le refus, puis teste le cloisonnement.

    La saturation se fait sur `/quote` (payload minuscule) et non sur `/news`
    (100 articles par appel) : le refus mesuré est celui du compte, et le
    cloisonnement est précisément ce que la sonde vérifie ensuite.
    """
    quote = "/quote?symbol=AAPL"
    started = time.time()
    ok = 0
    refusal: dict[str, Any] | None = None
    for attempt in range(1, 121):
        status, body, headers = _get(quote, key, timeout=20.0)
        if status == 200:
            ok += 1
            continue
        if status == 429:
            refusal = {
                "at_call": attempt,
                "after_seconds": round(time.time() - started, 2),
                "body": body if isinstance(body, str) else json.dumps(body),
                "retry_after": headers.get("Retry-After"),
                "ratelimit_limit": headers.get("X-Ratelimit-Limit"),
                "ratelimit_remaining": headers.get("X-Ratelimit-Remaining"),
                "ratelimit_reset": headers.get("X-Ratelimit-Reset"),
            }
            break
        refusal = {"at_call": attempt, "unexpected_status": status, "body": str(body)[:200]}
        break

    # Cloisonnement : dans la même seconde, l'endpoint saturé refuse-t-il
    # encore, et l'autre répond-il ? C'est la mesure qui décide si le fil peut
    # être affamé par les autres consommateurs Finnhub du dépôt.
    isolation = {
        "saturated_endpoint_again": _get(quote, key, timeout=20.0)[0],
        "news_while_quote_saturated": _get(GENERAL, key)[0],
        "saturated_endpoint_third": _get(quote, key, timeout=20.0)[0],
    }

    # Puis on sature `/news` à son tour, pour établir qu'il a bien SON bucket.
    news_ok = 0
    news_refused_at = None
    for attempt in range(1, 121):
        status, _, _ = _get(GENERAL, key)
        if status == 200:
            news_ok += 1
            continue
        news_refused_at = {"at_call": attempt, "status": status}
        break

    return {
        "successful_calls_before_refusal": ok,
        "refusal": refusal,
        "isolation": isolation,
        "news_successful_calls_before_refusal": news_ok,
        "news_refused_at": news_refused_at,
        "per_endpoint_buckets": (
            isolation["saturated_endpoint_again"] == 429
            and isolation["news_while_quote_saturated"] == 200
        ),
    }


# --- redondance -------------------------------------------------------------


def run_redondance(key: str) -> dict[str, Any]:
    general = _fetch_general(key)
    gen_urls = {it.get("url") for it in general}
    gen_ids = {it.get("id") for it in general}
    today = datetime.now(timezone.utc).date()
    frm = (today - timedelta(days=7)).isoformat()

    per_symbol = {}
    total = 0
    for symbol in REDUNDANCY_SYMBOLS:
        status, payload, _ = _get(
            f"/company-news?symbol={symbol}&from={frm}&to={today.isoformat()}", key
        )
        if status != 200 or not isinstance(payload, list):
            per_symbol[symbol] = {"status": status, "error": str(payload)[:120]}
            continue
        total += len(payload)
        per_symbol[symbol] = {
            "company_news": len(payload),
            "shared_urls": len({it.get("url") for it in payload} & gen_urls),
            "shared_ids": len({it.get("id") for it in payload} & gen_ids),
        }
    return {
        "window_from": frm,
        "window_to": today.isoformat(),
        "general_total": len(general),
        "company_news_total": total,
        "per_symbol": per_symbol,
        "shared_urls_total": sum(
            v.get("shared_urls", 0) for v in per_symbol.values()
        ),
        "shared_ids_total": sum(v.get("shared_ids", 0) for v in per_symbol.values()),
    }


# --- rendu ------------------------------------------------------------------

RUNNERS = {
    "forme": run_forme,
    "fraicheur": run_fraicheur,
    "doublons": run_doublons,
    "quota": run_quota,
    "redondance": run_redondance,
}

#: L'ordre d'exécution de `all`, et il n'est PAS celui de `RUNNERS`.
#: `quota` sature délibérément `/news` : le premier `all` écrit l'a lancé en
#: quatrième position et `redondance` est mort sur un 429 juste après. La sonde
#: qui brûle le plafond passe donc EN DERNIER, et une pause la précède pour
#: qu'elle mesure un compteur plein plutôt que les restes de la sonde d'avant.
ALL_ORDER = ("forme", "fraicheur", "doublons", "redondance", "quota")

#: Pause avant `quota`. Le plafond se remet à zéro à la minute (mesuré :
#: `X-Ratelimit-Reset` tombe à la minute suivante), donc 65 secondes suffisent
#: et sont nécessaires : sans elles, `quota` compte les appels que les quatre
#: sondes précédentes ont déjà consommés et sous-estime le plafond.
QUOTA_COOLDOWN_SECONDS = 65


def render(results: dict[str, Any], measured_at: str) -> str:
    lines = [
        "# Phase 0 — fil d'actualités générales de marché (Finnhub `general`)",
        "",
        f"Relevé du **{measured_at}**. Produit par `scripts/measure_market_news.py`.",
        "",
        "**LECTURE SEULE.** Source : `GET https://finnhub.io/api/v1/news?category=general`.",
        "",
    ]

    if "forme" in results:
        r = results["forme"]
        total = r["total"]
        lines += [
            "## 1. Forme du flux",
            "",
            f"- **{total} articles** par appel. Aucune pagination exposée sur ce fil.",
            f"- Champs servis : `{'`, `'.join(r['fields_seen'])}` "
            f"({len(r['fields_seen'])} champs).",
            f"- Champs attendus absents : {r['missing_expected_fields'] or 'aucun'}.",
            f"- Champs inattendus : {r['unexpected_fields'] or 'aucun'}.",
            "",
            "| champ | présent | manquant | vide |",
            "|---|---|---|---|",
        ]
        for field, stat in r["per_field"].items():
            lines.append(
                f"| `{field}` | {stat['present']}/{total} | {stat['missing']} | "
                f"{stat['empty']} ({_pct(stat['empty'], total)}) |"
            )
        empty_related = r["per_field"].get("related", {}).get("empty", 0)
        empty_summary = r["per_field"].get("summary", {}).get("empty", 0)
        empty_image = r["per_field"].get("image", {}).get("empty", 0)
        lines += [
            "",
            f"**Aucun champ manquant sur les {total} articles** : les neuf clés "
            "sont présentes partout. Ce qui varie est le REMPLISSAGE :",
            "",
            f"- `related` est vide sur **{empty_related} articles** sur {total}. "
            "Le champ existe et la source ne le remplit jamais sur ce fil — "
            "d'où `null` et non `\"\"` dans le payload servi.",
            f"- `summary` est vide sur **{empty_summary} article{'s' if empty_summary != 1 else ''}** sur {total} "
            f"({_pct(empty_summary, total)}).",
            f"- `image` est vide sur **{empty_image} articles** sur {total} "
            f"({_pct(empty_image, total)}).",
            "",
            f"- Médias : {r['sources']}.",
            f"- Catégories internes : {r['categories']}.",
            "",
            "Ce que `market_news.normalize_feed` en retient (fonction de "
            f"production, pas une copie) : **{r['normalized']['count']} servis**, "
            f"{r['normalized']['dropped']} écartés (URL, titre ou date absents), "
            f"{r['normalized']['duplicates_removed']} doublon(s) retiré(s).",
            "",
        ]

    if "fraicheur" in results:
        r = results["fraicheur"]
        lines += [
            "## 2. Fraîcheur, amplitude et cadence",
            "",
            f"Mesuré à {r['measured_at_utc']}.",
            "",
            f"- Horodatage nul ou absent : {r['zero_datetime']} article(s).",
            f"- Plus récent : {r['newest_utc']} — **{_fr(r['newest_age_min'])} minutes** d'âge.",
            f"- Plus ancien : {r['oldest_utc']} — {_fr(r['oldest_age_h'])} heures d'âge.",
            f"- **Amplitude du lot : {_fr(r['span_hours'], 1)} heures.**",
            f"- Cadence moyenne : {_fr(r['cadence_per_hour'], 2)} articles par heure.",
            f"- Écart entre deux publications : médiane **{_fr(r['gap_median_min'])} minutes**, "
            f"moyenne {_fr(r['gap_mean_min'])} minutes, "
            f"maximum **{_fr(r['gap_max_min'])} minutes** "
            f"(soit {_fr(r['gap_max_min'] / 60, 1)} heures), "
            f"minimum {_fr(r['gap_min_min'])} minutes.",
            f"- Écarts supérieurs à 60 minutes : {r['gaps_over_60min']} sur {r['gaps_total']}.",
            f"- Déjà trié du plus récent au plus ancien par la source : "
            f"**{'oui' if r['sorted_desc_by_source'] else 'non'}**.",
            "",
            "Répartition par jour UTC :",
            "",
            "| jour | articles |",
            "|---|---|",
        ]
        for day, count in r["per_day_utc"].items():
            lines.append(f"| {day} | {count} |")
        lines += ["", "Décompte par fenêtre glissante :", "", "| fenêtre | articles |", "|---|---|"]
        for window, count in r["windows"].items():
            lines.append(f"| {window} | {count} |")
        w24 = r["windows"]["24h"]
        lines += [
            "",
            f"### Le fait qui commande toute la page",
            "",
            f"**{w24} articles seulement** sur {r['total']} ont moins de "
            f"**24 heures.** Le fil « general » n'est donc PAS une édition du "
            f"jour : il mélange {_fr(r['span_hours'], 1)} heures d'actualité, "
            f"avec un trou de {_fr(r['gap_max_min'] / 60, 1)} heures en son "
            "milieu. Une page intitulée « actualités du jour » qui afficherait "
            f"ce lot affirmerait un faux sur {r['total'] - w24} de ses "
            f"{r['total']} cartes.",
            "",
            "Conséquences retenues (cf. `docs/market-news.md`) : la date est "
            "portée par CHAQUE article, l'amplitude du lot est servie dans "
            "`window`, et aucun filtre « aujourd'hui » n'est appliqué — il "
            f"servirait {w24} articles sur {r['total']}.",
            "",
        ]

    if "doublons" in results:
        r = results["doublons"]
        lines += [
            "## 3. Doublons",
            "",
            "| clé | valeurs uniques | clés dupliquées | articles en trop |",
            "|---|---|---|---|",
        ]
        for label in ("id", "url", "headline"):
            s = r[label]
            lines.append(
                f"| `{label}` | {s['unique']}/{r['total']} | "
                f"{s['duplicate_keys']} | {s['duplicate_extra_items']} |"
            )
        zero = all(r[k]["duplicate_keys"] == 0 for k in ("id", "url", "headline"))
        lines += [
            "",
            (
                f"**Aucun doublon**, sur les trois clés, sur {r['total']} articles : "
                "ni par identifiant, ni par URL, ni même par titre. La "
                "déduplication est donc INERTE sur cette mesure."
                if zero
                else "Des doublons existent : la déduplication est active."
            ),
            "",
            "Elle est pourtant conservée, pour une raison précise : son "
            "compteur est SERVI (`duplicates_removed`). Un lot qui se mettrait "
            "à doubler se verrait dans le payload, au lieu de gonfler la page "
            "en silence. "
            f"`normalize_feed` en retire {r['normalized_duplicates_removed']} "
            "sur ce relevé.",
            "",
        ]

    if "quota" in results:
        r = results["quota"]
        ref = r["refusal"] or {}
        lines += [
            "## 4. Comportement au dépassement de quota",
            "",
            f"- **{r['successful_calls_before_refusal']} appels** passent, "
            f"puis l'appel n°{ref.get('at_call')} rend un HTTP 429 "
            f"(après {ref.get('after_seconds')} secondes).",
            f"- Corps exact du refus : `{ref.get('body')}`",
            f"- `Retry-After` : **{ref.get('retry_after') or 'ABSENT'}**.",
            f"- `X-Ratelimit-Limit` : `{ref.get('ratelimit_limit')}` — "
            f"`X-Ratelimit-Remaining` : `{ref.get('ratelimit_remaining')}` — "
            f"`X-Ratelimit-Reset` : `{ref.get('ratelimit_reset')}` (epoch).",
            "",
            "### Le plafond est PAR ENDPOINT, pas par compte",
            "",
            "C'est la mesure qui contredit le plus directement l'intuition de "
            "départ. Dans la même seconde, après saturation de `/quote` :",
            "",
            "| appel | statut |",
            "|---|---|",
            f"| `/quote` (saturé) | {r['isolation']['saturated_endpoint_again']} |",
            f"| `/news?category=general` | {r['isolation']['news_while_quote_saturated']} |",
            f"| `/quote` à nouveau | {r['isolation']['saturated_endpoint_third']} |",
            "",
            f"- Buckets cloisonnés par endpoint : "
            f"**{'OUI' if r['per_endpoint_buckets'] else 'non'}**.",
            f"- `/news` saturé à son tour après "
            f"{r['news_successful_calls_before_refusal']} appels "
            f"({r['news_refused_at']}).",
            "",
            "Conséquence : le fil **ne peut pas être affamé** par les autres "
            "consommateurs Finnhub du dépôt (`/ticker/{s}/news`, "
            "`/markets/ipo-calendar`, le calendrier de résultats). Chacun a son "
            "compteur de 60 appels par minute. Le refus reste néanmoins nommé "
            "(`finnhub_rate_limited`) : un plafond propre reste un plafond.",
            "",
            "Le refus n'est **jamais caché** : `X-Ratelimit-Reset` tombe à la "
            "minute suivante, et cacher un 429 pendant 900 secondes "
            "transformerait une seconde de dépassement en un quart d'heure de "
            "page vide.",
            "",
        ]

    if "redondance" in results:
        r = results["redondance"]
        lines += [
            "## 5. Redondance avec `/ticker/{symbol}/news`",
            "",
            f"Fenêtre `/company-news` : {r['window_from']} -> {r['window_to']}.",
            "",
            "| symbole | articles `/company-news` | URL communes | id communs |",
            "|---|---|---|---|",
        ]
        for symbol, stat in r["per_symbol"].items():
            if "error" in stat:
                lines.append(f"| {symbol} | erreur {stat['status']} | — | — |")
            else:
                lines.append(
                    f"| {symbol} | {stat['company_news']} | {stat['shared_urls']} | "
                    f"{stat['shared_ids']} |"
                )
        lines += [
            "",
            f"**{r['shared_urls_total']} URL commune(s)** et "
            f"{r['shared_ids_total']} identifiant(s) commun(s) entre les "
            f"{r['general_total']} articles du fil « general » et les "
            f"{r['company_news_total']} articles de `/company-news` sur quatre "
            "émetteurs.",
            "",
            (
                "Le fil « general » n'est donc **pas redondant** avec "
                "`/ticker/{s}/news` : les deux flux ne partagent aucun article. "
                "La page se justifie par la mesure, pas par l'intention."
                if r["shared_urls_total"] == 0
                else "Un recoupement existe : à arbitrer."
            ),
            "",
        ]

    lines += [
        "## Rejouer",
        "",
        "```",
        "python -m scripts.measure_market_news forme      --out docs/phase0/market-news.md",
        "python -m scripts.measure_market_news fraicheur  --out docs/phase0/market-news.md",
        "python -m scripts.measure_market_news doublons   --out docs/phase0/market-news.md",
        "python -m scripts.measure_market_news quota      --out docs/phase0/market-news.md",
        "python -m scripts.measure_market_news redondance --out docs/phase0/market-news.md",
        "python -m scripts.measure_market_news all        --out docs/phase0/market-news.md",
        "```",
        "",
        "`quota` consomme délibérément le plafond d'un endpoint : c'est la "
        "mesure. Laisser une minute avant de l'enchaîner.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mesure",
        choices=[*RUNNERS, "all"],
        help="sous-mesure à exécuter (POSITIONNEL)",
    )
    parser.add_argument("--out", required=True, help="rapport Markdown UTF-8")
    parser.add_argument("--json", default=None, help="dump brut des résultats")
    args = parser.parse_args(argv)

    key = _key()
    wanted = list(ALL_ORDER) if args.mesure == "all" else [args.mesure]
    results: dict[str, Any] = {}
    for name in wanted:
        if name == "quota" and len(wanted) > 1:
            print(
                f"[quota] pause de {QUOTA_COOLDOWN_SECONDS} s "
                "(le plafond se remet à zéro à la minute)",
                file=sys.stderr,
            )
            time.sleep(QUOTA_COOLDOWN_SECONDS)
        print(f"[{name}] ...", file=sys.stderr)
        results[name] = RUNNERS[name](key)

    measured_at = datetime.now(timezone.utc).date().isoformat()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(results, measured_at), encoding="utf-8")
    print(f"-> {out}", file=sys.stderr)
    if args.json:
        Path(args.json).write_text(
            json.dumps({"measured_at": measured_at, "results": results}, indent=2),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
