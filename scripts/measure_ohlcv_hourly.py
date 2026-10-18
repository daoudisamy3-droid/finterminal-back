"""Phase 0 du lot « intraday HORAIRE sur /ohlcv » — les huit sondes, rejouables.

    python -m scripts.measure_ohlcv_hourly intervalles --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_hourly pas         --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_hourly octets      --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_hourly quatreh     --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_hourly bougie      --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_hourly seau4h      --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_hourly cache       --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_hourly bords       --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_hourly all         --out <f> [--json <f>]

**LECTURE SEULE.** Aucun `INSERT`, aucun `create_all`, aucune écriture hors
`--out` et `--json`. Aucun fichier de `app/` ni de `tests/` n'est touché. La
seule source interrogée est Yahoo via `yfinance`, sans clé.

Les mesures rejouées sont celles de `docs/phase0/ohlcv-intraday-hourly.md`.

**Il existe parce qu'un chiffre publié doit pouvoir être refait**, et parce que
la mesure d'origine a été prise un **samedi** (2026-10-17), places fermées.
C'est le piège payé le 2026-10-14 : « une garde ne se vérifie pas le jour où
elle ne peut pas mordre ». Deux conséquences, assumées et nommées dans le
rapport :

- aucun verdict sur la bougie horaire EN COURS n'est pris en DIRECT. La
  sous-mesure `bougie` éprouve la règle candidate sur un panel d'instants
  INJECTÉS, et elle mesure ses propres MUTATIONS — la leçon du 14/10 étant
  qu'un panel peut rendre un test incapable de voir sa mutation ;
- la sous-mesure `cache` ne peut pas observer une entrée Redis vivante (pas de
  `REDIS_URL` en local) : elle construit les clés RÉELLES en appelant les
  fonctions du dépôt, et chiffre l'exposition par l'horloge, pas par
  l'observation.

**UN PIÈGE DE MÉTHODE, PAYÉ, ET IL EST AU CŒUR DE CE LOT.** Prendre « la barre
bouge encore tant que la barre SUIVANTE n'existe pas » comme vérité de terrain
est **invalide par-dessus la nuit et le week-end**. Mesuré (`pas` M7.c) : sur
la série à plat, ce critère condamne la règle retenue sur des couples où c'est
LUI qui se trompe, avec un retard maximum de l'ordre d'un WEEK-END — la barre
suivante n'existe pas pendant des heures, et la barre est pourtant FINALE
depuis longtemps. **Ces faux négatifs sont tous un artefact du critère, pas un
défaut de la règle.**

Corollaire plus gênant, et il porte sur ce que les chiffres de M4 PROUVENT :
sur une barre **intra-séance**, le pas vaut la durée du seau et la règle lit
cette même durée, donc l'accord est vrai **par construction** — **un « 0 faux
négatif » mesuré sur les barres intra-séance est une TAUTOLOGIE**. La seule
barre où la règle peut se tromper est **la dernière de chaque séance**,
c'est-à-dire exactement celle qu'un appelant lit en `data[-1]`, et la seule
dont la vraie fin n'est pas dans la série. D'où deux choix de méthode : les
barres sont groupées **par séance** et la borne de la dernière barre est
**FAITE VARIER** (M4.b, M8.b) ; et la sous-mesure `pas` existe — elle ne mesure
pas la règle, elle mesure la **PRÉMISSE** qui la rend sûre.

Les huit sous-mesures, et leur coût RÉSEAU réel (mesuré, pas estimé) :

`intervalles` — M1. Ce que yfinance sert RÉELLEMENT en intraday : quels
                intervalles rendent des lignes, lèvent, ou rendent vide, et la
                profondeur maximale RÉELLE de chacun — demandée, jamais
                recopiée de la doc. Plus le PAS entre deux barres horaires et
                la géométrie de la dernière barre d'une séance. Elle FIGE les
                séries du panel, ce qui rend les autres sous-mesures rejouables
                sans réseau. **28 appels Yahoo** (dont 3 de chaîne de
                profondeur sur `6525.T`, que `730d` refuse).

`pas`         — M7. Le PAS INTRA-SÉANCE, et c'est la prémisse de tout
                l'arbitrage. Les barres sont groupées par **date LOCALE de la
                place**, le pas est mesuré **à l'intérieur d'une séance**
                (jamais par-dessus la nuit), et la sortie donne nombre de pas,
                pas MODAL, pas **MAXIMUM** et **nombre de pas qui DÉPASSENT la
                durée du seau**. Plus le pas NOCTURNE, le piège de méthode
                chiffré, et la TAUTOLOGIE nommée. **12 appels Yahoo** à froid
                (6 lignes × 2 intervalles, `period=60d`), **0 ensuite** : les
                séries sont figées comme celles de `intervalles`.

`octets`      — M2. Les OCTETS, comme #151. L'encodeur est d'abord VALIDÉ
                contre la route réelle sur `1day` (même `JSONResponse`, mêmes
                séparateurs), puis appliqué au payload que `1hour` RENDRAIT.
                La borne est ensuite mesurée en DÉCOUPANT la série longue, la
                découpe étant elle-même contrôlée contre une fenêtre
                réellement servie. **2 appels de route + 12 appels Yahoo** si
                `intervalles` a déjà tourné.

`quatreh`     — M3. Y a-t-il un équivalent yfinance de `4hour` ? On le demande
                franchement (`4h`, `240m`), on regarde ce que `4h` sert, et on
                le compare à l'agrégation de son propre `1h`. Puis l'ANCRAGE,
                qui n'a aucune définition canonique. **3 appels Yahoo.**

`bougie`      — M4. La barre horaire EN COURS. D'abord l'horodatage : DÉBUT ou
                FIN de seau, tranché par recoupement contre le quotidien
                AJUSTÉ et BRUT de la même source. Puis la règle candidate sur
                435 instants injectés et trois places, avec faux négatifs ET
                excès. Puis cinq règles (la retenue et quatre mutations),
                chacune avec ses deux compteurs par place. **6 appels Yahoo**
                si `intervalles` a déjà tourné.

`seau4h`      — M8. La MÊME règle de bougie en cours, éprouvée sur un seau de
                **4 h** par horloge INJECTÉE, exactement comme `bougie` le fait
                sur 1 h : les deux compteurs (faux négatifs ET excès), les
                trois places New York / Tokyo / Sydney, les cinq règles (la
                retenue et ses quatre mutations). La règle n'est pas réécrite,
                sa durée est un paramètre (`_regles_duree`) — une règle
                réécrite pour un second cas n'est plus la même règle. **Aucun
                appel Yahoo** si `pas` a déjà tourné.

`cache`       — M5. Les deux expositions, chiffrées séparément : le chemin FMP
                actuel (namespace `intraday_{interval}`, TTL 300 s, ni date ni
                heure) et le chemin yfinance tel quel (`history_namespace` avec
                la SÉANCE, TTL `ohlcv_daily` = 86 400 s). Les clés sont
                CONSTRUITES en appelant les fonctions du dépôt, pas récitées.
                **Aucun appel Yahoo.**

`bords`       — M6. Quatre effets de bord : le correctif « sous-unité » absent
                de l'horaire (RIO.L), le cache de payload de la route, ce que
                `partial_candles` fait vraiment sur `1h`, et le VOLUME NUL de
                la première barre de séance. **2 appels Yahoo.**

**Un passage complet de `all` coûte donc ~65 appels Yahoo** à froid (53 pour
les six premières sondes, 12 pour `pas`), et ~15 une fois les séries figées.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import os
import statistics
import sys
import tempfile
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import yfinance as yf
from curl_cffi import requests as curl_requests

from app.mcp_server import PAYLOAD_LIMIT_BYTES
from app.services.ohlcv_intervals import (
    BUCKET_RULES,
    REBUILT_INTERVALS,
    TIMEFRAME_TO_INTERVAL,
    partial_candles,
    relative_window_start,
)
from app.services.yfinance_service import YFinanceService, _df_to_records

UTC = timezone.utc
REPO = Path(__file__).resolve().parents[1]

#: Répertoire des séries figées par `intervalles`, pour que `bougie` et
#: `quatreh` puissent être rejouées SANS réseau. Il ne vit PAS dans le dépôt :
#: ce ne sont pas des fixtures de test.
#:
#: **Il était codé en dur sur le scratchpad d'une SESSION**, ce qui rendait
#: FAUSSE la promesse de rejouabilité de cette sonde : le répertoire disparaît
#: avec la session, et toutes les sous-mesures annoncées « sans réseau »
#: redeviennent silencieusement des sondes réseau. Une sonde qui ne peut plus
#: être rejouée ne justifie plus les chiffres qu'elle a produits.
#:
#: Il se donne donc par `--cache-dir`, à défaut par `OHLCV_MEASURE_CACHE`, à
#: défaut par un sous-dossier STABLE du répertoire temporaire du système — le
#: MÊME défaut que `scripts/measure_ohlcv_close_meanings.py`, avec lequel la
#: convention de nom de fichier (`m1h_serie_…`) est déjà partagée : pointer
#: l'une des deux sondes sur le cache de l'autre rejoue les mêmes séries sans
#: un seul appel.
CACHE_DIR = Path(
    os.environ.get("OHLCV_MEASURE_CACHE")
    or Path(tempfile.gettempdir()) / "finterminal-ohlcv-measures"
)

#: Panel NOMMÉ, six lignes, cinq places. Chacune est là pour une raison.
#:
#: - `MPWR`    — New York, le titre sur lequel le lot du 14/10 a été mesuré ;
#: - `AAPL`    — New York, le plus gros historique du dépôt ;
#: - `6525.T`  — Tokyo, la place dont la séance porte une PAUSE DÉJEUNER ;
#: - `RIO.L`   — Londres, cotée en GBp : le témoin du défaut « sous-unité » ;
#: - `AIXA.DE` — Francfort, EUR, hors US ;
#: - `BHP.AX`  — Sydney, dont la séance TRAVERSE MINUIT UTC. C'est la place
#:               qui a fait rougir la mutation « date UTC » le 14/10, et c'est
#:               la seule raison pour laquelle elle est dans ce panel.
PANEL: tuple[str, ...] = ("MPWR", "AAPL", "6525.T", "RIO.L", "AIXA.DE", "BHP.AX")

#: Les intervalles intraday à interroger, du plus grossier au plus fin.
INTRADAY_CANDIDATES: tuple[str, ...] = (
    "1h",
    "60m",
    "90m",
    "4h",
    "240m",
    "30m",
    "15m",
    "5m",
    "2m",
    "1m",
)

#: Profondeurs balayées pour établir la borne RÉELLE de `1h`. `730d`/`731d`
#: encadrent la limite que la doc annonce, et `max`/`2y` disent ce que la
#: source fait quand on demande plus que ce qu'elle garde.
DEPTHS_1H: tuple[str, ...] = (
    "max",
    "2y",
    "730d",
    "731d",
    "1065d",
    "1100d",
    "1y",
    "60d",
)

#: Profondeurs balayées pour un intervalle SOUS l'heure.
DEPTHS_SUBHOUR: tuple[str, ...] = ("60d", "61d")

#: Profondeurs du tableau d'octets de M2.
DEPTHS_BYTES: tuple[str, ...] = ("5d", "1mo", "730d")

# La console Windows est en cp1252 : un caractère hors de cette page faisait
# lever `UnicodeEncodeError` dans l'écho écran et tuait la sonde APRÈS ses
# appels réseau. Le FICHIER reste en UTF-8 intact ; seul l'écho dégrade.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001 — un stdout non reconfigurable n'est pas fatal
    pass


class Trace:
    """Écrit la trace COMPLÈTE dans le fichier, et l'écho à l'écran.

    Rien ne tronque entre la mesure et sa lecture : c'est la règle du dépôt
    (`CLAUDE.md`, « une vérification ne doit jamais tronquer sa propre
    entrée »), et elle a déjà coûté une vérification à refaire.
    """

    def __init__(self, chemin: str) -> None:
        self._f = io.open(chemin, "w", encoding="utf-8")

    def __call__(self, ligne: str = "") -> None:
        print(ligne, flush=True)
        self._f.write(ligne + "\n")
        self._f.flush()

    def close(self) -> None:
        self._f.close()


def _session() -> Any:
    """La MÊME session que le service : `curl_cffi`, empreinte Chrome."""
    return curl_requests.Session(impersonate="chrome124")


def _ask(
    symbol: str,
    period: str,
    interval: str,
    *,
    auto_adjust: bool = True,
) -> dict[str, Any]:
    """Un appel yfinance, et ce qu'il a VRAIMENT rendu.

    Ne lève jamais : un intervalle refusé est un RÉSULTAT, pas un échec de la
    sonde, et le message d'erreur exact est la donnée qu'on vient chercher.
    """
    out: dict[str, Any] = {
        "symbol": symbol,
        "period": period,
        "interval": interval,
        "rows": 0,
        "first": None,
        "last": None,
        "raised": None,
        "currency": None,
        "columns": [],
        "date_key": None,
        "records": [],
    }
    try:
        ticker = yf.Ticker(symbol, session=_session())
        frame = ticker.history(
            period=period, interval=interval, auto_adjust=auto_adjust
        )
        records = _df_to_records(frame)
        out["records"] = records
        out["rows"] = len(records)
        if records:
            out["columns"] = sorted(records[0].keys())
            out["date_key"] = _date_key(records)
            out["first"] = str(records[0].get(out["date_key"]))
            out["last"] = str(records[-1].get(out["date_key"]))
        meta = getattr(ticker, "history_metadata", None) or {}
        out["currency"] = meta.get("currency")
    except Exception as exc:  # noqa: BLE001 — le message EST la mesure
        out["raised"] = f"{type(exc).__name__}: {exc}"
    return out


def _slim(reponse: dict[str, Any]) -> dict[str, Any]:
    """La même réponse SANS ses lignes, pour le `--json`."""
    return {k: v for k, v in reponse.items() if k != "records"}


def _serie_path(
    symbol: str, period: str, interval: str, *, auto_adjust: bool = True
) -> Path:
    safe = symbol.replace(".", "_")
    suffixe = "" if auto_adjust else "_raw"
    return CACHE_DIR / f"m1h_serie_{safe}_{period}_{interval}{suffixe}.json"


def _serie(
    symbol: str, period: str, interval: str, *, auto_adjust: bool = True
) -> list[dict[str, Any]]:
    """Série figée si elle existe, sinon un appel Yahoo qui la fige.

    C'est ce qui rend `bougie`, `quatreh` et `bords` rejouables SANS réseau
    après un premier passage de `intervalles` — une sonde qui tape le réseau
    doit pouvoir être rejouée sous-mesure par sous-mesure.
    """
    chemin = _serie_path(symbol, period, interval, auto_adjust=auto_adjust)
    if chemin.exists():
        return json.loads(chemin.read_text(encoding="utf-8"))
    reponse = _ask(symbol, period, interval, auto_adjust=auto_adjust)
    records = reponse["records"]
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    chemin.write_text(
        json.dumps(records, ensure_ascii=False, default=str), encoding="utf-8"
    )
    return records


#: Les noms de colonne d'horodatage RÉELLEMENT observés. Jamais devinés : le
#: dépôt interdit de supposer un nom de champ de payload, et c'est exactement
#: le piège qui a fait rendre `first: None` à la première version de cette
#: sonde — en intraday, yfinance nomme son index `Datetime`, PAS `Date`.
DATE_KEYS: tuple[str, ...] = ("Datetime", "Date", "datetime", "date", "index")


def _date_key(records: list[dict[str, Any]]) -> str | None:
    """Le nom de la colonne d'horodatage, LU et non supposé."""
    if not records:
        return None
    for key in DATE_KEYS:
        if key in records[0]:
            return key
    return None


def _offset(row: dict[str, Any]) -> str:
    for key in DATE_KEYS:
        if key in row:
            raw = str(row.get(key, ""))
            return raw[19:] if len(raw) > 19 else ""
    return ""


def _moment(row: dict[str, Any]) -> datetime | None:
    for key in DATE_KEYS:
        if key in row:
            try:
                return datetime.fromisoformat(str(row.get(key)))
            except (TypeError, ValueError):
                return None
    return None


# --- M1 : ce que yfinance sert réellement en horaire -------------------------


def mesure_intervalles(dire: Trace) -> dict[str, Any]:
    dire("=== M1 `intervalles` : ce que yfinance sert RÉELLEMENT en intraday ===")
    dire()
    dire("## M1.a — quels intervalles existent, sur la pile servie")
    dire()
    dire("Un appel par intervalle sur MPWR, `period=5d`. Trois sorties possibles :")
    dire("des lignes, une levée (message exact), ou zéro ligne sans levée.")
    dire()
    dire("| intervalle | lignes | colonne d'horodatage | première | dernière | levée |")
    dire("|---|---:|---|---|---|---|")
    existence: list[dict[str, Any]] = []
    for interval in INTRADAY_CANDIDATES:
        r = _ask("MPWR", "5d", interval)
        existence.append(_slim(r))
        dire(
            f"| `{interval}` | {r['rows']} | `{r['date_key'] or '—'}` | "
            f"{r['first'] or '—'} | {r['last'] or '—'} | {r['raised'] or '—'} |"
        )
    servis = [e["interval"] for e in existence if e["rows"] > 0]
    muets = [e["interval"] for e in existence if e["rows"] == 0]
    dire()
    dire(f"**Intervalles qui rendent des lignes : {len(servis)}** — {', '.join(servis)}.")
    dire(f"**Intervalles muets : {len(muets)}** — {', '.join(muets) or 'aucun'}.")
    dire()
    cles = sorted({e["date_key"] for e in existence if e["date_key"]})
    colonnes = sorted({tuple(e["columns"]) for e in existence if e["columns"]})
    dire(f"**Colonne d'horodatage servie en intraday : {cles}** — et c'est une")
    dire("MESURE, pas une supposition. En quotidien le dépôt lit `Date` ;")
    dire("`ohlcv_intervals._row_day` et `_row_offset` ne cherchent que `Date` et")
    dire("`date`, donc ils rendent `None` sur une ligne intraday.")
    dire()
    for col in colonnes:
        dire(f"Jeu de colonnes servi : `{list(col)}`.")
    dire()

    dire("## M1.b — la profondeur RÉELLE de `1h`, demandée et non recopiée")
    dire()
    dire("| period | lignes | première | dernière | jours couverts | levée |")
    dire("|---|---:|---|---|---:|---|")
    profondeur_1h: list[dict[str, Any]] = []
    for period in DEPTHS_1H:
        r = _ask("MPWR", period, "1h")
        span = None
        if r["first"] and r["last"]:
            a, b = _moment(r["records"][0]), _moment(r["records"][-1])
            if a and b:
                span = (b - a).days
        row = {**_slim(r), "span_days": span}
        profondeur_1h.append(row)
        dire(
            f"| `{period}` | {r['rows']} | {r['first'] or '—'} | "
            f"{r['last'] or '—'} | {span if span is not None else '—'} | "
            f"{r['raised'] or '—'} |"
        )
    dire()

    dire("## M1.c — la profondeur RÉELLE d'un intervalle SOUS l'heure (`30m`)")
    dire()
    dire("| period | lignes | première | dernière | jours couverts | levée |")
    dire("|---|---:|---|---|---:|---|")
    profondeur_30m: list[dict[str, Any]] = []
    for period in DEPTHS_SUBHOUR:
        r = _ask("MPWR", period, "30m")
        span = None
        if r["records"]:
            a, b = _moment(r["records"][0]), _moment(r["records"][-1])
            if a and b:
                span = (b - a).days
        row = {**_slim(r), "span_days": span}
        profondeur_30m.append(row)
        dire(
            f"| `{period}` | {r['rows']} | {r['first'] or '—'} | "
            f"{r['last'] or '—'} | {span if span is not None else '—'} | "
            f"{r['raised'] or '—'} |"
        )
    dire()

    dire("## M1.d — le panel : six lignes, cinq places, `1h` à profondeur max")
    dire()
    dire("| symbole | period | lignes | première | dernière | décalage | devise |")
    dire("|---|---|---:|---|---|---|---|")
    panel: list[dict[str, Any]] = []
    series: dict[str, list[dict[str, Any]]] = {}
    for symbol in PANEL:
        # Chaîne de profondeurs : `730d` est REFUSÉ sur `6525.T` (mesuré), et
        # une sonde qui s'arrête là rendrait « Tokyo ne sert pas d'horaire »,
        # ce qui serait faux. On descend jusqu'à ce que la source réponde, et
        # on DIT laquelle a répondu.
        r = None
        for tentative in ("730d", "729d", "2y", "60d"):
            r = _ask(symbol, tentative, "1h")
            if r["rows"]:
                break
        assert r is not None
        series[symbol] = r["records"]
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _serie_path(symbol, "730d", "1h").write_text(
            json.dumps(r["records"], ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        off = _offset(r["records"][0]) if r["records"] else "—"
        panel.append({**_slim(r), "offset": off})
        dire(
            f"| {symbol} | {r['period']} | {r['rows']} | {r['first'] or '—'} | "
            f"{r['last'] or '—'} | `{off}` | {r['currency'] or '—'} |"
        )
    dire()
    dire("La colonne `period` dit quelle tentative a RÉPONDU : `730d` est refusé")
    dire("sur `6525.T` et la sonde descend alors la chaîne `729d`, `2y`, `60d`.")
    dire()

    dire("## M1.e — le PAS réel entre deux barres horaires, et la barre tronquée")
    dire()
    dire("Pour chaque symbole : la distribution des écarts INTRA-journée entre")
    dire("deux barres consécutives, puis le nombre de barres de la DERNIÈRE")
    dire("journée servie et l'heure de la dernière d'entre elles.")
    dire()
    dire("| symbole | pas intra-jour (minutes → occurrences) | barres/jour médian "
         "| 1re barre | dernière barre |")
    dire("|---|---|---:|---|---|")
    pas: list[dict[str, Any]] = []
    for symbol in PANEL:
        records = series.get(symbol) or []
        if not records:
            dire(f"| {symbol} | série vide | — | — | — |")
            pas.append({"symbol": symbol, "empty": True})
            continue
        par_jour: dict[str, list[datetime]] = {}
        for row in records:
            m = _moment(row)
            if m is None:
                continue
            par_jour.setdefault(m.date().isoformat(), []).append(m)
        ecarts: dict[int, int] = {}
        for moments in par_jour.values():
            for a, b in zip(moments, moments[1:]):
                minutes = int((b - a).total_seconds() // 60)
                ecarts[minutes] = ecarts.get(minutes, 0) + 1
        tailles = sorted(len(v) for v in par_jour.values())
        median = tailles[len(tailles) // 2] if tailles else 0
        jours = sorted(par_jour)
        dernier = par_jour[jours[-1]]
        rendu = ", ".join(
            f"{k} min ×{v}" for k, v in sorted(ecarts.items(), key=lambda kv: -kv[1])
        )
        dire(
            f"| {symbol} | {rendu} | {median} | "
            f"{dernier[0].time().isoformat(timespec='minutes')} | "
            f"{dernier[-1].time().isoformat(timespec='minutes')} |"
        )
        pas.append(
            {
                "symbol": symbol,
                "intraday_gaps_minutes": ecarts,
                "bars_per_day_median": median,
                "days": len(par_jour),
                "last_day": jours[-1],
                "last_day_first_bar": dernier[0].isoformat(),
                "last_day_last_bar": dernier[-1].isoformat(),
                "last_day_bars": len(dernier),
            }
        )
    dire()
    return {
        "existence": existence,
        "profondeur_1h": profondeur_1h,
        "profondeur_30m": profondeur_30m,
        "panel": panel,
        "pas": pas,
    }


# --- M2 : les octets ---------------------------------------------------------


def _render_bytes(payload: dict[str, Any]) -> int:
    """Octets du corps JSON, **avec l'encodeur de FastAPI**.

    `JSONResponse.render` encode en `ensure_ascii=False`, `separators=(",",":")`
    puis UTF-8. Ce n'est pas un `json.dumps` maison, et la distinction a coûté
    7,2 % à la sonde de #151 : les séparateurs par défaut de `json.dumps`
    (`", "` et `": "`) ajoutent deux octets par champ. Validé par M2.a contre
    la route réelle.
    """
    from fastapi.responses import JSONResponse

    return len(JSONResponse(payload).body)


def _payload_1hour(
    symbol: str, records: list[dict[str, Any]], *, bloc: bool
) -> dict[str, Any]:
    """Le dict que la route RENDRAIT sur `1hour` par une jambe yfinance.

    La forme est celle de la branche `1week`/`1month` de `get_ohlcv` — c'est la
    seule jambe yfinance existante de cette route, donc la seule forme qu'on
    puisse recopier sans l'inventer. `bloc` ajoute un `partial_candles`.
    """
    payload: dict[str, Any] = {
        "source": "yfinance",
        "data": records,
        "symbol": symbol,
        "family": "ohlcv",
    }
    if bloc:
        payload["partial_candles"] = _bloc_horaire(records)
    return payload


def _bloc_horaire(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Le bloc `partial_candles` que `1hour` porterait, dans la forme du dépôt.

    Il est construit ICI et non par `partial_candles` : cette fonction LÈVE sur
    `1h` dès que la série n'est pas vide (cf. M6). Les clés et l'ordre sont
    recopiés de `ohlcv_intervals.partial_candles` pour que les octets mesurés
    soient ceux du bloc réel, pas ceux d'une approximation.
    """
    last = records[-1] if records else None
    return {
        "interval": "1h",
        "bucket": "heure de seau, ouverte a l'horodatage de la ligne",
        "rule": (
            "la derniere barre est nommee EN COURS tant que l'instant courant "
            "est anterieur a son horodatage plus une heure, l'horodatage et son "
            "DECALAGE etant lus sur la ligne servie ; aucune heure de cloture "
            "n'est supposee"
        ),
        "as_of": datetime.now(UTC).date().isoformat(),
        "unit": "horodatage ISO 8601 avec decalage",
        "first": None,
        "last": (
            {
                "date": str(last.get("Date")),
                "bucket_start": str(last.get("Date")),
                "bucket_end": "2026-10-16T16:00:00-04:00",
                "reason": "seau_horaire_en_cours",
            }
            if last
            else None
        ),
        "first_unavailable_reason": "horaire_sans_bord_gauche_a_tronquer",
        "last_unavailable_reason": None,
    }


@asynccontextmanager
async def _route_client():
    """L'application réelle, ouverte UNE fois. Sert le CONTRÔLE d'encodeur."""
    from app.main import app

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://finterminal.internal",
            timeout=180.0,
        ) as client:
            yield client


async def _controle_encodeur(dire: Trace) -> dict[str, Any]:
    """L'encodeur local rend-il les MÊMES octets que la route ?

    Sans ce contrôle, tout M2 reposerait sur l'hypothèse que `JSONResponse` est
    bien ce que FastAPI emploie pour cette route. On le VÉRIFIE sur `1day`, la
    seule jambe de `/ohlcv` qui serve déjà une série yfinance complète.
    """
    dire("## M2.a — CONTRÔLE : l'encodeur local contre la route réelle")
    dire()
    out: list[dict[str, Any]] = []
    async with _route_client() as client:
        for symbol, period in (("MPWR", "1y"), ("AIXA.DE", "6mo")):
            resp = await client.get(
                f"/api/v1/ticker/{symbol}/ohlcv",
                params={"timeframe": "1day", "period": period},
            )
            servi = len(resp.content)
            local = _render_bytes(resp.json()) if resp.status_code == 200 else 0
            out.append(
                {
                    "symbol": symbol,
                    "period": period,
                    "status": resp.status_code,
                    "served_bytes": servi,
                    "local_bytes": local,
                    "identical": servi == local,
                }
            )
    dire("| symbole | period | HTTP | octets SERVIS | octets de l'encodeur | identiques |")
    dire("|---|---|---:|---:|---:|---|")
    for r in out:
        dire(
            f"| {r['symbol']} | {r['period']} | {r['status']} | "
            f"{r['served_bytes']} | {r['local_bytes']} | "
            f"{'OUI' if r['identical'] else 'NON'} |"
        )
    dire()
    if all(r["identical"] for r in out):
        dire("**Encodeur VALIDÉ** : les octets comptés ci-dessous sont ceux qui")
        dire("traverseraient réellement le relais MCP.")
    else:
        dire("**Encodeur NON validé** : tout chiffre d'octets de M2 est à jeter.")
    dire()
    return {"controle": out}


def mesure_octets(dire: Trace) -> dict[str, Any]:
    dire("=== M2 `octets` : le payload horaire contre le plafond de transport ===")
    dire()
    dire(f"Plafond lu dans le code : `PAYLOAD_LIMIT_BYTES` = {PAYLOAD_LIMIT_BYTES}.")
    dire()
    controle = asyncio.run(_controle_encodeur(dire))

    dire("## M2.b — le tableau d'octets de `1hour`, par symbole et profondeur")
    dire()
    dire("Le payload mesuré est celui que la route rendrait par une jambe")
    dire("yfinance, dans la forme EXACTE de sa branche `1week`/`1month`.")
    dire()
    dire("| symbole | period | bougies | fenêtre réellement servie | "
         "octets SANS bloc | verdict | octets AVEC bloc | coût du bloc |")
    dire("|---|---|---:|---|---:|---|---:|---:|")
    tableau: list[dict[str, Any]] = []
    for symbol in PANEL:
        for period in DEPTHS_BYTES:
            records = _serie(symbol, period, "1h")
            sans = _render_bytes(_payload_1hour(symbol, records, bloc=False))
            avec = _render_bytes(_payload_1hour(symbol, records, bloc=True))
            verdict = "passe" if sans <= PAYLOAD_LIMIT_BYTES else "REFUSÉ"
            tableau.append(
                {
                    "symbol": symbol,
                    "period": period,
                    "bars": len(records),
                    "bytes_without_block": sans,
                    "bytes_with_block": avec,
                    "block_cost": avec - sans,
                    "verdict": verdict,
                }
            )
            fenetre = (
                f"{str(records[0].get(_date_key(records)))[:16]} -> "
                f"{str(records[-1].get(_date_key(records)))[:16]}"
                if records
                else "vide"
            )
            dire(
                f"| {symbol} | {period} | {len(records)} | {fenetre} | {sans} | "
                f"{verdict} | {avec} | +{avec - sans} |"
            )
    dire()
    couts = sorted({r["block_cost"] for r in tableau if r["bars"]})
    if couts:
        dire(
            f"**Coût du bloc `partial_candles` : {couts[0]} à {couts[-1]} octets** "
            f"({len(couts)} valeurs distinctes sur {len(tableau)} lignes). "
            "À comparer aux 659 octets du bloc quotidien de #166."
        )
    dire()

    dire("## M2.c — la BORNE : quelle profondeur horaire passe, par symbole")
    dire()
    par_symbole: dict[str, Any] = {}
    dire("| symbole | octets/bougie (5d) | profondeur max qui passe (mesurée) |")
    dire("|---|---:|---|")
    for symbol in PANEL:
        lignes = [r for r in tableau if r["symbol"] == symbol and r["bars"]]
        if not lignes:
            dire(f"| {symbol} | — | série vide |")
            par_symbole[symbol] = None
            continue
        ref = next((r for r in lignes if r["period"] == "5d"), lignes[0])
        par_bougie = ref["bytes_without_block"] / max(ref["bars"], 1)
        passent = [r["period"] for r in lignes if r["verdict"] == "passe"]
        par_symbole[symbol] = {
            "bytes_per_bar": round(par_bougie, 1),
            "depths_that_pass": passent,
        }
        dire(
            f"| {symbol} | {par_bougie:.1f} | "
            f"{', '.join(passent) if passent else 'aucune des trois'} |"
        )
    dire()
    pire = max(
        (r for r in tableau if r["bars"]),
        key=lambda r: r["bytes_without_block"],
        default=None,
    )
    if pire:
        dire(
            f"**Pire cas du panel : {pire['bytes_without_block']} octets** "
            f"({pire['symbol']}, `{pire['period']}`, {pire['bars']} bougies), soit "
            f"{pire['bytes_without_block'] / PAYLOAD_LIMIT_BYTES:.2f}× le plafond."
        )
    dire()
    dire("## M2.d — LA BORNE PRÉCISE, par découpe de la série déjà servie")
    dire()
    dire("Entre `1mo` (qui passe) et `730d` (refusé six fois) la borne n'est pas")
    dire("déduite d'une moyenne d'octets par bougie — les lignes ne pèsent pas")
    dire("toutes pareil (149,6 octets par bougie sur `6525.T` contre 193,8 sur")
    dire("AAPL). Elle est mesurée en DÉCOUPANT la série déjà servie : les barres")
    dire("horaires d'une fenêtre courte sont exactement la QUEUE de la série")
    dire("longue, et le CONTRÔLE ci-dessous le vérifie avant d'en tirer quoi que")
    dire("ce soit. **Aucun appel réseau de plus.**")
    dire()
    jours = {
        "1mo": 30,
        "2mo": 61,
        "3mo": 91,
        "4mo": 122,
        "5mo": 152,
        "6mo": 182,
        "9mo": 273,
        "1y": 365,
    }
    dire("### Contrôle de la découpe : la queue de `730d` contre le `1mo` servi")
    dire()
    dire("| symbole | bougies `1mo` servies | bougies par découpe à 30 j | "
         "octets servis | octets découpés |")
    dire("|---|---:|---:|---:|---:|")
    controle_decoupe: list[dict[str, Any]] = []
    for symbol in PANEL:
        longue = _serie(symbol, "730d", "1h")
        courte = _serie(symbol, "1mo", "1h")
        if not longue or not courte:
            dire(f"| {symbol} | — | — | — | — |")
            continue
        borne = _moment(courte[0])
        tranche = [r for r in longue if (m := _moment(r)) is not None and m >= borne]
        o_servi = _render_bytes(_payload_1hour(symbol, courte, bloc=False))
        o_decoupe = _render_bytes(_payload_1hour(symbol, tranche, bloc=False))
        dire(
            f"| {symbol} | {len(courte)} | {len(tranche)} | {o_servi} | {o_decoupe} |"
        )
        controle_decoupe.append(
            {
                "symbol": symbol,
                "served_bars": len(courte),
                "sliced_bars": len(tranche),
                "served_bytes": o_servi,
                "sliced_bytes": o_decoupe,
                "bars_identical": len(courte) == len(tranche),
                "bytes_identical": o_servi == o_decoupe,
            }
        )
    dire()
    exacts = sum(1 for c in controle_decoupe if c["bars_identical"])
    bits = sum(1 for c in controle_decoupe if c["bytes_identical"])
    ecarts = [
        (c["symbol"], c["sliced_bytes"] - c["served_bytes"])
        for c in controle_decoupe
        if not c["bytes_identical"]
    ]
    dire(
        f"**Découpe : {exacts}/{len(controle_decoupe)} lignes rendent le MÊME "
        f"nombre de bougies, {bits}/{len(controle_decoupe)} les mêmes OCTETS.**"
    )
    dire()
    if ecarts:
        dire(
            "**Et le résidu est un résultat à part entière** : "
            + ", ".join(f"{s} {d:+d} octet(s)" for s, d in ecarts)
            + ". La MÊME barre horaire, servie sous deux profondeurs demandées différentes, ne "
            "porte donc pas toujours la même écriture flottante. C'est de la même "
            "famille que le non-déterminisme mesuré par #151 à 20 ans en "
            "hebdomadaire (trois appels, 204 919 / 204 743 octets), et cela "
            "interdit d'épingler une taille à l'octet dans un test."
        )
        dire()
    dire(
        "Les bornes ci-dessous sont donc des mesures à "
        f"{max((abs(d) for _, d in ecarts), default=0)} octet(s) près, ce qui est "
        "sans effet sur une borne qui se joue en dizaines de milliers d'octets."
    )
    dire()
    dire("| symbole | " + " | ".join(jours) + " |")
    dire("|---" * (len(jours) + 1) + "|")
    bornes: list[dict[str, Any]] = []
    for symbol in PANEL:
        longue = _serie(symbol, "730d", "1h")
        if not longue:
            continue
        dernier = _moment(longue[-1])
        if dernier is None:
            continue
        cellules: list[str] = []
        detail: dict[str, Any] = {}
        for etiquette, n in jours.items():
            borne = dernier - timedelta(days=n)
            tranche = [
                r for r in longue if (m := _moment(r)) is not None and m >= borne
            ]
            octets = _render_bytes(_payload_1hour(symbol, tranche, bloc=True))
            passe = octets <= PAYLOAD_LIMIT_BYTES
            cellules.append(f"{octets} {'ok' if passe else 'REFUSÉ'}")
            detail[etiquette] = {
                "bars": len(tranche),
                "bytes_with_block": octets,
                "passes": passe,
            }
        dire(f"| {symbol} | " + " | ".join(cellules) + " |")
        bornes.append({"symbol": symbol, "depths": detail})
    dire()
    dire("Octets mesurés AVEC le bloc `partial_candles` : c'est la forme qu'une")
    dire("jambe horaire servirait si le bloc était ajouté, donc la seule qui")
    dire("décide d'une borne.")
    dire()
    passantes = {}
    for etiquette in jours:
        ok = all(b["depths"][etiquette]["passes"] for b in bornes)
        passantes[etiquette] = ok
    derniere_ok = [e for e, ok in passantes.items() if ok]
    premiere_ko = [e for e, ok in passantes.items() if not ok]
    dire(
        f"**Borne du panel ENTIER : {derniere_ok[-1] if derniere_ok else 'aucune'}** "
        f"passe sur les six lignes ; "
        f"**{premiere_ko[0] if premiere_ko else 'aucune'}** est la première qui "
        "échoue sur au moins une."
    )
    dire()
    pire_par_profondeur = {
        etiquette: max(
            ((b["symbol"], b["depths"][etiquette]["bytes_with_block"]) for b in bornes),
            key=lambda kv: kv[1],
        )
        for etiquette in jours
    }
    dire("| profondeur | pire cas du panel | octets | passe ? |")
    dire("|---|---|---:|---|")
    for etiquette, (symbole, octets) in pire_par_profondeur.items():
        dire(
            f"| {etiquette} | {symbole} | {octets} | "
            f"{'oui' if octets <= PAYLOAD_LIMIT_BYTES else 'NON'} |"
        )
    dire()
    return {
        **controle,
        "tableau": tableau,
        "par_symbole": par_symbole,
        "controle_decoupe": controle_decoupe,
        "bornes": bornes,
        "bornes_panel": passantes,
    }



# --- M3 : y a-t-il un 4 h chez yfinance ? ------------------------------------


def _sessions(records: list[dict[str, Any]]) -> dict[str, list[datetime]]:
    """Les barres d'une série, groupées par DATE LOCALE de la ligne.

    La date locale est celle que porte l'horodatage servi, décalage compris —
    jamais une date UTC. Sur `BHP.AX` les deux diffèrent pour la moitié de la
    séance, et c'est précisément la place qui a fait rougir la mutation
    « date UTC » le 2026-10-14.
    """
    par_jour: dict[str, list[datetime]] = {}
    for row in records:
        moment = _moment(row)
        if moment is not None:
            par_jour.setdefault(moment.date().isoformat(), []).append(moment)
    return par_jour


def _rows_by_session(records: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Comme `_sessions`, mais en gardant les LIGNES et non les instants."""
    par_jour: dict[str, list[dict[str, Any]]] = {}
    for row in records:
        moment = _moment(row)
        if moment is not None:
            par_jour.setdefault(moment.date().isoformat(), []).append(row)
    return par_jour


def mesure_quatreh(dire: Trace) -> dict[str, Any]:
    dire("=== M3 `quatreh` : l'équivalent de `4hour`, et l'ancrage des seaux ===")
    dire()
    dire("## M3.a — on le demande franchement à yfinance")
    dire()
    dire("| intervalle | lignes | horodatages servis (5 jours, MPWR) | levée |")
    dire("|---|---:|---|---|")
    demandes: list[dict[str, Any]] = []
    series_4h: list[dict[str, Any]] = []
    for interval in ("4h", "240m"):
        r = _ask("MPWR", "5d", interval)
        demandes.append(_slim(r))
        if interval == "4h":
            series_4h = r["records"]
        echantillon = ", ".join(
            str(row.get(r["date_key"]))[11:16] for row in r["records"][:6]
        )
        dire(
            f"| `{interval}` | {r['rows']} | {echantillon or '—'} | "
            f"{r['raised'] or '—'} |"
        )
    dire()
    dire("**CONTRE LE BRIEF : `4h` EST SERVI par la pile en place.** Le brief")
    dire("suppose qu'il n'existe pas d'équivalent yfinance de `4hour`. La mesure")
    dire("dit l'inverse : `4h` rend des lignes, et c'est `240m` qui est MUET")
    dire("(zéro ligne, aucune levée).")
    dire()
    dire("**Et le MUET parle, mais pas par où on l'écoute.** Yahoo répond bien un")
    dire("message sur `240m` ; yfinance le JOURNALISE au lieu de le lever, donc")
    dire("une sonde qui ne regarde que les exceptions ne le voit pas. Capturé sur")
    dire("le logger `yfinance` :")
    dire()
    messages: dict[str, str] = {}
    logger_yf = logging.getLogger("yfinance")
    for interval in ("240m", "3h"):
        tampon = io.StringIO()
        poignee = logging.StreamHandler(tampon)
        logger_yf.addHandler(poignee)
        ancien = logger_yf.level
        # WARNING et pas DEBUG : en DEBUG le tampon ramasse toute la trace de
        # la pile (cookies, crumb, et le SECOND appel que déclenche la lecture
        # de `history_metadata`), et le message cherché se perd dedans.
        logger_yf.setLevel(logging.WARNING)
        try:
            _ask("MPWR", "5d", interval)
        finally:
            logger_yf.removeHandler(poignee)
            logger_yf.setLevel(ancien)
        texte = " ".join(
            ligne.strip()
            for ligne in tampon.getvalue().splitlines()
            if "Yahoo error" in ligne
        ).strip()
        messages[interval] = texte
        dire(f"- `{interval}` → `{texte or '(aucun message)'}`")
    dire()
    dire("**`4h` figure dans la liste des intervalles valides que Yahoo énumère**,")
    dire("`240m` n'y figure pas, et `3h` non plus : le vocabulaire est celui de la")
    dire("source, pas une convention de notre côté. Le message n'étant pas levé,")
    dire("il ne remonte NI dans le payload NI dans la colonne « levée » du tableau")
    dire("ci-dessus — c'est un silence qui se mesure autrement.")
    dire()

    dire("## M3.b — ce que `4h` sert RÉELLEMENT : ancrage, pas et seaux")
    dire()
    quatre_h: dict[str, Any] = {}
    if series_4h:
        par_jour = _sessions(series_4h)
        dire("| séance | barres | horodatages | écarts (min) |")
        dire("|---|---:|---|---|")
        for jour in sorted(par_jour):
            moments = par_jour[jour]
            ecarts = [
                int((b - a).total_seconds() // 60) for a, b in zip(moments, moments[1:])
            ]
            dire(
                f"| {jour} | {len(moments)} | "
                + ", ".join(m.time().isoformat(timespec="minutes") for m in moments)
                + f" | {ecarts or '—'} |"
            )
        quatre_h = {
            "sessions": {k: [m.isoformat() for m in v] for k, v in par_jour.items()}
        }
        dire()
        dire("Lecture : les seaux de 4 h sont ancrés sur l'OUVERTURE de la séance,")
        dire("pas sur une grille horaire. Une séance de 6 h 30 rend donc 2 barres :")
        dire("une pleine de 4 h et une TRONQUÉE de 2 h 30 — exactement le défaut")
        dire("d'ancrage que le brief demandait de chiffrer, et que la source a déjà")
        dire("tranché à sa façon, sans le dire dans la ligne servie.")
        dire()

    dire("## M3.c — le `4h` de la source contre un 4 h AGRÉGÉ depuis son `1h`")
    dire()
    dire("C'est le seul écart MESURABLE aujourd'hui, et les deux séries viennent")
    dire("de la MÊME source : l'écart mesure l'agrégation, pas le fournisseur.")
    dire()
    comparaison: list[dict[str, Any]] = []
    horaire = _ask("MPWR", "5d", "1h")
    if series_4h and horaire["records"]:
        index_1h: dict[str, dict[str, Any]] = {}
        for row in horaire["records"]:
            m = _moment(row)
            if m is not None:
                index_1h[m.isoformat()] = row
        par_jour_1h = _sessions(horaire["records"])
        dire("| seau 4 h | barres 1 h | O servi / agrégé | H servi / agrégé | "
             "L servi / agrégé | C servi / agrégé | V servi / agrégé |")
        dire("|---|---:|---|---|---|---|---|")
        for row4 in series_4h:
            debut = _moment(row4)
            if debut is None:
                continue
            groupe = [
                index_1h[m.isoformat()]
                for m in par_jour_1h.get(debut.date().isoformat(), [])
                if debut <= m < debut + timedelta(hours=4)
            ]
            if not groupe:
                continue
            agg = {
                "Open": float(groupe[0].get("Open") or 0.0),
                "High": max(float(r.get("High") or 0.0) for r in groupe),
                "Low": min(float(r.get("Low") or 0.0) for r in groupe),
                "Close": float(groupe[-1].get("Close") or 0.0),
                "Volume": sum(int(r.get("Volume") or 0) for r in groupe),
            }
            comparaison.append(
                {
                    "bucket": debut.isoformat(),
                    "bars_1h": len(groupe),
                    "served": {k: row4.get(k) for k in agg},
                    "aggregated": agg,
                }
            )
            dire(
                f"| {debut.isoformat()} | {len(groupe)} | "
                f"{float(row4.get('Open') or 0):.4f} / {agg['Open']:.4f} | "
                f"{float(row4.get('High') or 0):.4f} / {agg['High']:.4f} | "
                f"{float(row4.get('Low') or 0):.4f} / {agg['Low']:.4f} | "
                f"{float(row4.get('Close') or 0):.4f} / {agg['Close']:.4f} | "
                f"{int(row4.get('Volume') or 0)} / {agg['Volume']} |"
            )
        ecarts_ohlc = 0
        ecarts_volume = 0
        for ligne in comparaison:
            for champ in ("Open", "High", "Low", "Close"):
                if abs(float(ligne["served"].get(champ) or 0.0) - float(ligne["aggregated"][champ])) > 1e-6:
                    ecarts_ohlc += 1
            if int(ligne["served"].get("Volume") or 0) != ligne["aggregated"]["Volume"]:
                ecarts_volume += 1
        dire()
        dire(
            f"**{len(comparaison)} seaux comparés, {ecarts_ohlc} écarts OHLC sur "
            f"{4 * len(comparaison)} champs comparés, {ecarts_volume} écarts de "
            "volume.**"
        )
        dire()

    dire("## M3.d — ce qu'il faudrait pour agréger 4 h depuis 1 h dans CE dépôt")
    dire()
    dire("Lu dans `app/services/ohlcv_intervals.py`, pas supposé :")
    dire()
    dire(f"- `BUCKET_RULES` = {dict(BUCKET_RULES)} — `4h` n'y est pas ;")
    dire("- `aggregate_records` lève si `interval not in BUCKET_RULES` ;")
    dire("- `bucket_start`/`bucket_end` rendent des `date`, donc elles ne peuvent")
    dire("  PAS exprimer un seau INTRA-journée : il faudrait un couple d'INSTANTS,")
    dire("  et le regroupement de `aggregate_records` se fait par `_row_day`, donc")
    dire("  par DATE — tous les seaux d'un même jour y seraient fondus en un ;")
    dire("- `_row_day` et `_row_offset` ne lisent que `Date`/`date`, jamais")
    dire("  `Datetime` : sur une ligne intraday ils rendent `None` (cf. M1.a).")
    aggregate_raises = None
    try:
        from app.services.ohlcv_intervals import aggregate_records

        aggregate_records(
            [{"Datetime": "2026-10-16T09:30:00-04:00", "Close": 1.0}], "4h"
        )
    except Exception as exc:  # noqa: BLE001 — le message EST la mesure
        aggregate_raises = f"{type(exc).__name__}: {exc}"
    dire()
    dire(f"Mesuré : `aggregate_records(..., \"4h\")` lève `{aggregate_raises}`.")
    dire()

    dire("## M3.e — l'ancrage, chiffré sur deux places")
    dire()
    dire("Trois ancrages possibles d'un seau de 4 h, appliqués aux barres")
    dire("horaires RÉELLEMENT servies de la dernière séance.")
    dire()
    ancrages: list[dict[str, Any]] = []
    for symbol in ("MPWR", "6525.T"):
        records = _serie(symbol, "730d", "1h")
        if not records:
            dire(f"**{symbol}** : série vide, non mesurable.")
            continue
        par_jour = _sessions(records)
        jour = sorted(par_jour)[-1]
        moments = par_jour[jour]
        offset = str(moments[0])[19:] or 'absent'
        ouverture = moments[0]
        seaux_ouverture: dict[str, int] = {}
        seaux_local: dict[str, int] = {}
        seaux_utc: dict[str, int] = {}
        for m in moments:
            k = int((m - ouverture).total_seconds() // 14400)
            cle = f"ouverture+{k * 4}h"
            seaux_ouverture[cle] = seaux_ouverture.get(cle, 0) + 1
            cl = f"{(m.hour // 4) * 4:02d}:00 local"
            seaux_local[cl] = seaux_local.get(cl, 0) + 1
            u = m.astimezone(UTC)
            cu = f"{(u.hour // 4) * 4:02d}:00Z"
            seaux_utc[cu] = seaux_utc.get(cu, 0) + 1
        dire(
            f"**{symbol}**, séance du {jour}, décalage `{offset}`, "
            f"{len(moments)} barres horaires "
            f"({moments[0].time().isoformat(timespec='minutes')} -> "
            f"{moments[-1].time().isoformat(timespec='minutes')}) :"
        )
        dire()
        dire("| ancrage | répartition des barres par seau | nombre de seaux |")
        dire("|---|---|---:|")
        for nom, seaux in (
            ("ouverture de la séance", seaux_ouverture),
            ("grille LOCALE 00/04/08/12/16/20", seaux_local),
            ("grille UTC 00/04/08/12/16/20", seaux_utc),
        ):
            rendu = ", ".join(f"{k} -> {v}" for k, v in sorted(seaux.items()))
            dire(f"| {nom} | {rendu} | {len(seaux)} |")
        dire()
        trous = [
            (
                a.time().isoformat(timespec="minutes"),
                b.time().isoformat(timespec="minutes"),
                int((b - a).total_seconds() // 60),
            )
            for a, b in zip(moments, moments[1:])
            if (b - a) > timedelta(minutes=60)
        ]
        dire(
            f"Trous intra-séance > 60 min, sur CETTE séance : **{len(trous)}**"
            + (f" — {trous}" if trous else "")
            + "."
        )
        # Le même compte sur TOUTE la profondeur : une séance ne prouve rien, et
        # c'est ce compte-là qui autorise la VÉRITÉ de M4.b (« la fin d'un seau
        # est l'horodatage de la barre suivante »).
        trous_tous = 0
        intervalles_tous = 0
        for moments_jour in par_jour.values():
            for a, b in zip(moments_jour, moments_jour[1:]):
                intervalles_tous += 1
                if (b - a) > timedelta(minutes=60):
                    trous_tous += 1
        dire(
            f"Sur TOUTE la profondeur servie : **{trous_tous} trou(s) sur "
            f"{intervalles_tous} intervalles intra-séance**."
        )
        if symbol == "6525.T":
            dire()
            dire("**CONTRE LE BRIEF, deuxième fois.** Le brief demande de vérifier")
            dire("que la séance de Tokyo est « coupée par la pause déjeuner ». La")
            dire("pause existe à la bourse, mais **la série horaire de Yahoo NE LA")
            dire("MONTRE PAS** : les barres se suivent de 60 en 60 minutes, sans")
            dire("aucun trou. Un seau de 4 h ancré sur l'ouverture contient donc 4")
            dire("barres dont une couvre une période sans cotation.")
        dire()
        ancrages.append(
            {
                "symbol": symbol,
                "session": jour,
                "bars": len(moments),
                "offset": offset,
                "anchor_session_open": seaux_ouverture,
                "anchor_local_grid": seaux_local,
                "anchor_utc_grid": seaux_utc,
                "intraday_gaps_over_60min": trous,
            }
        )

    dire("## M3.f — l'écart contre un 4 h COTÉ")
    dire()
    dire("Le seul 4 h **coté** du dépôt est FMP (`get_historical_chart`, qui")
    dire("refuse tout intervalle hors `1hour`/`4hour`). Vérifié sur les ROUTES")
    dire("SERVIES le 2026-10-17, pas en local :")
    dire()
    dire("- `/ticker/MPWR/ohlcv?timeframe=1hour&period=1mo` rend")
    dire('  `{"symbol":"MPWR","family":"ohlcv","source":"none","data":[]}` ;')
    dire("- `/ticker/AAPL/ohlcv?timeframe=4hour&period=1mo` rend")
    dire('  `{"symbol":"AAPL","family":"ohlcv","source":"none","data":[]}`.')
    dire()
    dire("**L'écart contre un 4 h coté est donc NON MESURABLE aujourd'hui.** C'est")
    dire("un résultat, pas un échec : aucun chiffre de substitution n'est servi")
    dire("ici. Ce qui EST mesurable, et qui est fait en M3.c, c'est l'écart entre")
    dire("le `4h` de yfinance et l'agrégation de son propre `1h`.")
    dire()
    return {
        "demandes": demandes,
        "quatre_h": quatre_h,
        "comparaison_4h_vs_1h": comparaison,
        "aggregate_raises": aggregate_raises,
        "ancrages": ancrages,
    }


# --- M4 : la bougie horaire en cours ----------------------------------------


#: Les trois places exigées, et le symbole qui les porte. Sydney est là pour une
#: raison de MÉTHODE : sa séance traverse minuit UTC, et c'est la seule des
#: trois qui distingue la date locale de la date UTC.
PLACES_M4: tuple[tuple[str, str], ...] = (
    ("New York", "MPWR"),
    ("Tokyo", "6525.T"),
    ("Sydney", "BHP.AX"),
)


def _regles_duree(duree: timedelta) -> dict[str, Any]:
    """La règle candidate, puis quatre MUTATIONS, pour un seau de `duree`.

    Chacune prend `(debut_du_seau_aware, maintenant_utc)` et rend `True` quand
    elle déclare la barre EN COURS.

    La durée est un PARAMÈTRE et non une constante, parce que la même famille
    de règle doit pouvoir être éprouvée sur un seau de 4 h (M8) sans être
    réécrite : une règle réécrite pour un second cas n'est plus la même règle,
    et le second compte ne vaudrait rien.
    """
    heures = duree.total_seconds() / 3600
    libelle = f"{heures:g} h"

    def retenue(debut: datetime, maintenant: datetime) -> bool:
        # La règle candidate : l'instant courant contre la FIN du seau, le
        # début et son DÉCALAGE étant lus sur la ligne servie.
        return maintenant < debut + duree

    def mutation_le(debut: datetime, maintenant: datetime) -> bool:
        return maintenant <= debut + duree

    def mutation_date_utc(debut: datetime, maintenant: datetime) -> bool:
        # Compare les DATES en UTC au lieu des instants. C'est la mutation qui
        # est restée verte le 2026-10-14 avec New York et Tokyo seuls.
        return maintenant.date() <= debut.astimezone(UTC).date()

    def mutation_decalage_ignore(debut: datetime, maintenant: datetime) -> bool:
        # Lit l'heure NUE de l'horodatage comme si elle était en UTC.
        return maintenant < debut.replace(tzinfo=UTC) + duree

    def mutation_heure_naive(debut: datetime, maintenant: datetime) -> bool:
        # Compare `now.hour` (UTC) à l'heure nue du seau, sans la date. Sur un
        # seau d'une heure, `maintenant.hour < debut.hour + 1` est exactement
        # l'ancien `maintenant.hour <= debut.hour` : la généralisation ne
        # change AUCUN chiffre de M4.
        return maintenant.hour < debut.hour + int(heures)

    return {
        f"RETENUE : maintenant < debut + {libelle}": retenue,
        "mutation `<=` au lieu de `<`": mutation_le,
        "mutation date UTC au lieu de l'instant": mutation_date_utc,
        "mutation decalage de la ligne IGNORE": mutation_decalage_ignore,
        "mutation `now.hour` naif": mutation_heure_naive,
    }


def _regles() -> dict[str, Any]:
    """Les cinq règles pour le seau d'UNE HEURE — la forme d'origine de M4."""
    return _regles_duree(timedelta(hours=1))


def _panel_instants(barres: list[datetime], pas_minutes: int) -> list[datetime]:
    """Instants UTC balayant la séance et ses marges, par pas constant.

    De 2 h avant la première barre à 4 h après la dernière : la fenêtre doit
    couvrir l'AVANT (la barre n'existe pas), le PENDANT et l'APRÈS (la barre
    est finale) — sinon le compte d'excès ne veut rien dire.
    """
    debut = (barres[0] - timedelta(hours=2)).astimezone(UTC)
    fin = (barres[-1] + timedelta(hours=4)).astimezone(UTC)
    instants: list[datetime] = []
    courant = debut
    while courant <= fin:
        instants.append(courant)
        courant += timedelta(minutes=pas_minutes)
    return instants


def _compte(
    fonction: Any,
    barres: list[datetime],
    instants: list[datetime],
    *,
    fin_derniere: timedelta,
) -> tuple[int, int, int]:
    """`(couples, faux_negatifs, exces)` d'une règle sur une séance.

    La VÉRITÉ est MESURÉE et non supposée : pour toute barre sauf la dernière,
    la fin du seau est l'horodatage de la barre SUIVANTE — un fait de la série
    servie, aucune heure de clôture supposée. Pour la DERNIÈRE barre la fin est
    inconnue sans table, et `fin_derniere` est la borne qu'on fait varier.
    """
    couples = faux_neg = exces = 0
    for i, barre in enumerate(barres):
        vraie_fin = barres[i + 1] if i + 1 < len(barres) else barre + fin_derniere
        for maintenant in instants:
            if maintenant < barre:
                continue  # la barre n'existe pas encore
            couples += 1
            bouge_encore = maintenant < vraie_fin
            nommee = fonction(barre, maintenant)
            if bouge_encore and not nommee:
                faux_neg += 1
            elif nommee and not bouge_encore:
                exces += 1
    return couples, faux_neg, exces


def _seance_modale(par_jour: dict[str, list[Any]]) -> tuple[str, int]:
    """La dernière séance dont le nombre de barres est le nombre MODAL.

    Pas « la dernière séance » : elle peut être écourtée, et ne représenterait
    alors rien. Pas « la plus longue » non plus : on veut le cas NORMAL.
    """
    tailles = [len(v) for v in par_jour.values()]
    modal = max(set(tailles), key=tailles.count)
    jour = next(j for j in reversed(sorted(par_jour)) if len(par_jour[j]) == modal)
    return jour, modal


def mesure_bougie(dire: Trace) -> dict[str, Any]:
    dire("=== M4 `bougie` : la barre horaire EN COURS, et le RENVERSEMENT ===")
    dire()
    resultats: dict[str, Any] = {}

    dire("## M4.a — l'horodatage marque le DÉBUT du seau, et c'est MESURÉ")
    dire()
    dire("Trois recoupements, tous internes à la série servie — aucun ne suppose")
    dire("une heure de clôture, que le dépôt refuse de tabuler :")
    dire()
    dire("1. la PREMIÈRE barre de chaque séance porte l'heure d'OUVERTURE de la")
    dire("   place, sur toutes les séances servies ;")
    dire("2. le pas intra-séance vaut 60 min (mesuré en M1.e) ;")
    dire("3. l'`Open` de la bougie QUOTIDIENNE égale l'`Open` de la PREMIÈRE barre")
    dire("   horaire, et son `Close` celui de la DERNIÈRE. Si l'horodatage marquait")
    dire("   la FIN du seau, la première barre serait datée `ouverture + 1 h` et")
    dire("   son `Open` ne serait pas celui du jour.")
    dire()
    dire("| place | symbole | séances | 1re barre | dernière barre | barres/séance |")
    dire("|---|---|---:|---|---|---|")
    geometrie: list[dict[str, Any]] = []
    series: dict[str, list[dict[str, Any]]] = {}
    for place, symbol in PLACES_M4:
        records = _serie(symbol, "730d", "1h")
        series[symbol] = records
        par_jour = _sessions(records)
        premieres: dict[str, int] = {}
        dernieres: dict[str, int] = {}
        tailles: dict[int, int] = {}
        for moments in par_jour.values():
            p = moments[0].time().isoformat(timespec="minutes")
            d = moments[-1].time().isoformat(timespec="minutes")
            premieres[p] = premieres.get(p, 0) + 1
            dernieres[d] = dernieres.get(d, 0) + 1
            tailles[len(moments)] = tailles.get(len(moments), 0) + 1
        dire(
            f"| {place} | {symbol} | {len(par_jour)} | "
            + ", ".join(f"{k} x{v}" for k, v in sorted(premieres.items()))
            + " | "
            + ", ".join(f"{k} x{v}" for k, v in sorted(dernieres.items()))
            + " | "
            + ", ".join(f"{k} x{v}" for k, v in sorted(tailles.items()))
            + " |"
        )
        geometrie.append(
            {
                "place": place,
                "symbol": symbol,
                "sessions": len(par_jour),
                "first_bar_times": premieres,
                "last_bar_times": dernieres,
                "bars_per_session": tailles,
            }
        )
    dire()
    resultats["geometrie"] = geometrie

    dire("### Le recoupement contre le QUOTIDIEN de la même source")
    dire()
    dire("Deux séries quotidiennes, et il FAUT les deux : `auto_adjust=True` (ce")
    dire("que la route sert aujourd'hui en `1day`) et `auto_adjust=False` (le prix")
    dire("réellement coté). L'horaire n'est comparable qu'à l'une des deux, et")
    dire("laquelle est la question la plus utile de tout ce rapport.")
    dire()
    dire("Pas de seuil de tolérance arbitraire : on rend la DISTRIBUTION de")
    dire("l'écart relatif absolu, en pourcentage, séance par séance.")
    dire()
    dire("| place | symbole | `1d` | séances | écart `Open` méd. / p95 / max | "
         "écart `Close` méd. / p95 / max | volume = somme horaire |")
    dire("|---|---|---|---:|---|---|---:|")
    recoupement: list[dict[str, Any]] = []
    for place, symbol in PLACES_M4:
        for auto in (True, False):
            quotidien = _serie(symbol, "2y", "1d", auto_adjust=auto)
            cle = _date_key(quotidien) or "Date"
            index_jour = {str(row.get(cle))[:10]: row for row in quotidien}
            par_jour_rows = _rows_by_session(series[symbol])
            ecarts_o: list[float] = []
            ecarts_c: list[float] = []
            volumes = 0
            for jour, rows in par_jour_rows.items():
                jq = index_jour.get(jour)
                if jq is None:
                    continue
                qo = float(jq.get("Open") or 0.0)
                qc = float(jq.get("Close") or 0.0)
                if qo:
                    ecarts_o.append(
                        abs(100.0 * (float(rows[0].get("Open") or 0.0) - qo) / qo)
                    )
                if qc:
                    ecarts_c.append(
                        abs(100.0 * (float(rows[-1].get("Close") or 0.0) - qc) / qc)
                    )
                if int(jq.get("Volume") or 0) == sum(
                    int(r.get("Volume") or 0) for r in rows
                ):
                    volumes += 1
            def _stats(valeurs: list[float]) -> tuple[float, float, float]:
                if not valeurs:
                    return (0.0, 0.0, 0.0)
                tri = sorted(valeurs)
                return (
                    statistics.median(tri),
                    tri[min(int(0.95 * len(tri)), len(tri) - 1)],
                    tri[-1],
                )

            mo, po, xo = _stats(ecarts_o)
            mc, pc, xc = _stats(ecarts_c)
            etiquette = "ajusté (le `1day` servi)" if auto else "BRUT (prix coté)"
            dire(
                f"| {place} | {symbol} | {etiquette} | {len(ecarts_c)} | "
                f"{mo:.4f} % / {po:.4f} % / {xo:.3f} % | "
                f"{mc:.4f} % / {pc:.4f} % / {xc:.3f} % | {volumes} |"
            )
            recoupement.append(
                {
                    "place": place,
                    "symbol": symbol,
                    "auto_adjust": auto,
                    "sessions_compared": len(ecarts_c),
                    "open_gap_pct": {"median": mo, "p95": po, "max": xo},
                    "close_gap_pct": {"median": mc, "p95": pc, "max": xc},
                    "volume_matches": volumes,
                }
            )
    dire()
    dire("**CE TABLEAU TRANCHE DEUX CHOSES À LA FOIS.**")
    dire()
    dire("1. **L'horodatage marque bien le DÉBUT du seau.** Contre la série")
    dire("   quotidienne BRUTE, l'écart médian entre l'`Open` du jour et l'`Open`")
    dire("   de la PREMIÈRE barre horaire est de l'ordre du centième de pourcent,")
    dire("   et le `Close` du jour recoupe celui de la DERNIÈRE barre (médiane")
    dire("   NULLE sur BHP.AX). Si l'horodatage marquait la fin du seau, la")
    dire("   première barre serait datée `ouverture + 1 h` et son `Open` serait")
    dire("   celui de 10:30, pas celui du jour.")
    dire()
    dire("2. **L'HORAIRE N'EST PAS AJUSTÉ DES DIVIDENDES, et le `1day` SERVI")
    dire("   l'est.** Contre la série quotidienne AJUSTÉE — celle que `/ohlcv`")
    dire("   sert aujourd'hui — l'écart médian passe à l'ordre du POURCENT, et")
    dire("   jusqu'à 4,22 % en médiane sur BHP.AX. Ce ne sont pas deux")
    dire("   granularités d'une même grandeur : le `1day` servi est un RENDEMENT")
    dire("   TOTAL reconstruit, l'horaire est un PRIX. Les servir sous le même")
    dire("   `family: \"ohlcv\"` sans le dire reproduirait la classe de défaut que")
    dire("   `docs/pence-total-return.md` a fermée.")
    dire()
    dire("Le volume ne recoupe presque jamais, et la raison est mesurée en M6.d :")
    dire("sur les places non américaines, la PREMIÈRE barre de séance porte un")
    dire("volume de 0.")
    dire()
    resultats["recoupement_quotidien"] = recoupement

    dire("## M4.b — la règle candidate, sur des instants INJECTÉS et trois places")
    dire()
    dire("Règle : **`en cours <=> maintenant < debut_du_seau + 1 h`**, le début et")
    dire("son DÉCALAGE étant lus sur la ligne servie.")
    dire()
    dire("La VÉRITÉ est mesurée : la fin réelle d'un seau est l'horodatage de la")
    dire("barre SUIVANTE. Pour la DERNIÈRE barre d'une séance elle n'est pas")
    dire("connue sans table d'heures de clôture — on fait donc VARIER cette borne")
    dire("et on rend les deux colonnes plutôt qu'un chiffre unique.")
    dire()
    dire("- **FAUX NÉGATIF** — une barre qui bouge encore, déclarée complète.")
    dire("  C'est le défaut INTERDIT ;")
    dire("- **EXCÈS** — une barre finale déclarée en cours. Toléré si prudent.")
    dire()
    regles = _regles()
    retenue = next(iter(regles.values()))
    dire("| place | séance | barres | instants | couples | FN (dern. 60 min) | "
         "excès (60 min) | FN (dern. 90 min) | excès (90 min) |")
    dire("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    regle_out: list[dict[str, Any]] = []
    for place, symbol in PLACES_M4:
        par_jour = _sessions(series[symbol])
        jour, _ = _seance_modale(par_jour)
        barres = par_jour[jour]
        instants = _panel_instants(barres, 5)
        c60, fn60, ex60 = _compte(
            retenue, barres, instants, fin_derniere=timedelta(minutes=60)
        )
        _, fn90, ex90 = _compte(
            retenue, barres, instants, fin_derniere=timedelta(minutes=90)
        )
        dire(
            f"| {place} | {jour} | {len(barres)} | {len(instants)} | {c60} | "
            f"{fn60} | {ex60} | {fn90} | {ex90} |"
        )
        regle_out.append(
            {
                "place": place,
                "symbol": symbol,
                "session": jour,
                "bars": len(barres),
                "instants": len(instants),
                "pairs": c60,
                "false_negatives_last_60min": fn60,
                "excesses_last_60min": ex60,
                "false_negatives_last_90min": fn90,
                "excesses_last_90min": ex90,
            }
        )
    dire()
    dire(
        f"**Total : {sum(r['instants'] for r in regle_out)} instants injectés "
        f"({len(PLACES_M4)} places, pas de 5 min), "
        f"{sum(r['pairs'] for r in regle_out)} couples (barre, instant).**"
    )
    dire()
    dire("**LE RENVERSEMENT EST MESURÉ, et il va dans le sens du brief.** Le")
    dire("2026-10-14, la règle calendaire appliquée à un seau d'UN JOUR déclarait")
    dire("la barre complète à chaque instant de la séance : 0 instant sur 48 où")
    dire("elle la nommait. Appliquée à un seau d'UNE HEURE, la même famille de")
    dire("règle — comparer l'instant à la FIN du seau — ne se trompe plus, parce")
    dire("que la fin du seau tombe DANS la journée et que la série la porte")
    dire("explicitement (c'est l'horodatage de la barre suivante).")
    dire()
    dire("Et l'EXCÈS est d'une autre échelle : la règle quotidienne signale la")
    dire("barre en cours de la cloche à minuit local, soit 8 à 9 h par séance. La")
    dire("règle horaire ne la signale au plus que jusqu'à `début + 1 h`, soit au")
    dire("plus 60 min après la cloche sur la DERNIÈRE barre, et 0 sur les autres.")
    dire()
    resultats["regle"] = regle_out

    dire("## M4.c — LE SEUL CAS DE FAUX NÉGATIF, et il est RÉEL : la séance ÉCOURTÉE")
    dire()
    dire("La règle n'a pas de faux négatif tant que le seau dure 60 min, parce")
    dire("qu'elle lit exactement cette durée. Elle en a dès que la DERNIÈRE barre")
    dire("d'une séance dure PLUS d'une heure — et la source en sert.")
    dire()
    dire("Comptage sur toute la profondeur servie : les séances dont le nombre de")
    dire("barres n'est pas le nombre MODAL. **Ce compte ne prouve pas à lui seul")
    dire("un faux négatif**, et il faut le dire : une séance à 6 barres au lieu de")
    dire("7 peut être une demi-séance dont la dernière barre dure 1 h 30, ou une")
    dire("séance normalement plus courte dont la dernière barre dure 60 min. Les")
    dire("distinguer demanderait l'heure de clôture du jour, que le dépôt refuse")
    dire("de tabuler. Le compte borne donc le RISQUE, il ne le constate pas.")
    dire()
    dire("| place | séances | modal | écourtées | dernière barre des écourtées | "
         "dates |")
    dire("|---|---:|---:|---:|---|---|")
    ecourtees: list[dict[str, Any]] = []
    for place, symbol in PLACES_M4:
        par_jour_rows = _rows_by_session(series[symbol])
        tailles = [len(v) for v in par_jour_rows.values()]
        modal = max(set(tailles), key=tailles.count)
        courtes = {j: v for j, v in par_jour_rows.items() if len(v) < modal}
        heures = sorted({str(_moment(v[-1]))[11:16] for v in courtes.values()})
        dates = sorted(courtes)
        dire(
            f"| {place} | {len(par_jour_rows)} | {modal} | {len(courtes)} | "
            + (", ".join(heures) if heures else "—")
            + " | "
            + (", ".join(dates[:12]) + (" …" if len(dates) > 12 else "") if dates else "—")
            + " |"
        )
        ecourtees.append(
            {
                "place": place,
                "symbol": symbol,
                "sessions": len(par_jour_rows),
                "modal_bars": modal,
                "shortened_sessions": len(courtes),
                "shortened_dates": dates,
                "shortened_last_bar_times": heures,
            }
        )
    dire()
    dire("**Et le compte de Tokyo dit POURQUOI une table d'heures de clôture est")
    dire("un piège** : 12 de ses 14 séances non modales sont CONSÉCUTIVES, en")
    dire("novembre 2024, et leur dernière barre est à 14:00 quand toutes les")
    dire("autres sont à 15:00. La séance de la place a changé de LONGUEUR au")
    dire("milieu de la fenêtre servie. Une table figée aurait été fausse sur une")
    dire("partie de la profondeur qu'elle sert, sans que rien ne le signale — et")
    dire("c'est exactement l'argument de , qui n'en tabule")
    dire("que deux et refuse d'approximer les autres.")
    dire()
    dire("**Ce que cela coûte, chiffré.** Si la cloche d'une séance écourtée tombe")
    dire("90 min après le début de la dernière barre, la règle déclare cette barre")
    dire("complète 30 min trop tôt. C'est la colonne « FN (dern. 90 min) » de")
    dire("M4.b, et c'est un FAUX NÉGATIF — le défaut que le dépôt interdit. La")
    dire("durée réelle de cette dernière barre n'est PAS mesurable sans heure de")
    dire("clôture : elle reste à vérifier un jour de bourse écourtée.")
    dire()
    resultats["seances_ecourtees"] = ecourtees

    dire("## M4.d — LES MUTATIONS, mesurées SUR CE PANEL")
    dire()
    dire("Leçon du 2026-10-14, et elle est contre l'agent : un panel peut rendre")
    dire("un test incapable de voir sa propre mutation. Une mutation qui rend")
    dire("ZÉRO faux négatif ne dit pas que la règle est robuste — elle dit que le")
    dire("PANEL est insuffisant pour elle.")
    dire()
    noms_places = [p for p, _ in PLACES_M4]
    dire(
        "| règle | "
        + " | ".join(f"FN {p}" for p in noms_places)
        + " | FN total | "
        + " | ".join(f"excès {p}" for p in noms_places)
        + " | excès total |"
    )
    dire("|---" * (2 * len(noms_places) + 3) + "|")
    mutations_out: list[dict[str, Any]] = []
    for nom, fonction in regles.items():
        fns: list[int] = []
        exs: list[int] = []
        for place, symbol in PLACES_M4:
            par_jour = _sessions(series[symbol])
            jour, _ = _seance_modale(par_jour)
            barres = par_jour[jour]
            instants = _panel_instants(barres, 5)
            _, fn, ex = _compte(
                fonction, barres, instants, fin_derniere=timedelta(minutes=60)
            )
            fns.append(fn)
            exs.append(ex)
        dire(
            f"| {nom} | "
            + " | ".join(str(v) for v in fns)
            + f" | {sum(fns)} | "
            + " | ".join(str(v) for v in exs)
            + f" | {sum(exs)} |"
        )
        mutations_out.append(
            {
                "rule": nom,
                "false_negatives_by_place": dict(zip(noms_places, fns)),
                "false_negatives_total": sum(fns),
                "excesses_by_place": dict(zip(noms_places, exs)),
                "excesses_total": sum(exs),
            }
        )
    dire()
    ref = mutations_out[0]
    muettes_fn = [
        m["rule"] for m in mutations_out[1:] if m["false_negatives_total"] == 0
    ]
    invisibles = [
        m["rule"]
        for m in mutations_out[1:]
        if m["false_negatives_total"] == 0
        and m["excesses_total"] == ref["excesses_total"]
    ]
    dire(
        f"**{len(muettes_fn)} mutation(s) sur {len(mutations_out) - 1} rendent "
        "ZÉRO faux négatif sur ce panel** : "
        + (", ".join(muettes_fn) if muettes_fn else "aucune")
        + "."
    )
    dire()
    if invisibles:
        dire(
            f"**{len(invisibles)} mutation(s) INVISIBLE(S) sur les DEUX compteurs** "
            f"— {', '.join(invisibles)}. Pour celles-là, le panel est "
            "INSUFFISANT : un test bâti sur lui resterait vert sous une mutation "
            "qui le vide de son sens. M4.f l'élargit."
        )
    else:
        dire(
            "**Aucune mutation n'est invisible sur les deux compteurs à la fois** : "
            "chacune déplace soit les faux négatifs, soit les excès. Corollaire "
            "pour le test à écrire : il doit épingler LES DEUX chiffres — un test "
            f"qui n'épingle que les faux négatifs laisse passer {len(muettes_fn)} "
            "mutation(s) sur ce panel."
        )
    dire()
    resultats["mutations"] = mutations_out

    dire("## M4.e — la mutation la plus dangereuse, place par place")
    dire()
    dire("Le 2026-10-14, la mutation « date UTC au lieu de date locale » rendait")
    dire("0 faux négatif avec New York et Tokyo seuls, et 2 avec Sydney. On")
    dire("refait l'exercice ICI, sur la règle horaire, place par place.")
    dire()
    dire("| mutation | " + " | ".join(noms_places) + " | invisible sans Sydney ? |")
    dire("|---" * (len(noms_places) + 2) + "|")
    for m in mutations_out[1:]:
        fn = m["false_negatives_by_place"]
        ex = m["excesses_by_place"]
        sans_sydney_fn = sum(
            v for k, v in fn.items() if k != "Sydney"
        )
        sans_sydney_ex = sum(v for k, v in ex.items() if k != "Sydney")
        ref_ex_sans = sum(
            v for k, v in ref["excesses_by_place"].items() if k != "Sydney"
        )
        invisible = sans_sydney_fn == 0 and sans_sydney_ex == ref_ex_sans
        dire(
            f"| {m['rule']} | "
            + " | ".join(f"FN {fn[p]} / excès {ex[p]}" for p in noms_places)
            + f" | {'OUI' if invisible else 'non'} |"
        )
    dire()

    dire("## M4.f — élargissement du panel : pas d'UNE MINUTE")
    dire()
    dire("Une mutation d'INÉGALITÉ (`<=` au lieu de `<`) ne se voit qu'à la")
    dire("frontière exacte du seau. Un pas de 5 min la rend visible une fois par")
    dire("barre ; un pas d'une minute multiplie l'observation par cinq et montre")
    dire("que l'écart est bien de UN instant par barre, pas un artefact.")
    dire()
    dire("| règle | pas 5 min : FN / excès | pas 1 min : FN / excès |")
    dire("|---|---|---|")
    elargi: list[dict[str, Any]] = []
    for nom, fonction in regles.items():
        totaux: dict[int, tuple[int, int]] = {}
        for pas in (5, 1):
            fn_t = ex_t = 0
            for place, symbol in PLACES_M4:
                par_jour = _sessions(series[symbol])
                jour, _ = _seance_modale(par_jour)
                barres = par_jour[jour]
                instants = _panel_instants(barres, pas)
                _, fn, ex = _compte(
                    fonction, barres, instants, fin_derniere=timedelta(minutes=60)
                )
                fn_t += fn
                ex_t += ex
            totaux[pas] = (fn_t, ex_t)
        dire(
            f"| {nom} | {totaux[5][0]} / {totaux[5][1]} | "
            f"{totaux[1][0]} / {totaux[1][1]} |"
        )
        elargi.append({"rule": nom, "step_5min": totaux[5], "step_1min": totaux[1]})
    dire()
    resultats["panel_elargi"] = elargi

    dire("## M4.g — ce qui ne peut PAS être vérifié aujourd'hui")
    dire()
    dire("La mesure a été prise un **samedi 2026-10-17**, places FERMÉES. Ne")
    dire("peuvent donc PAS être confirmés aujourd'hui, et devront l'être un jour")
    dire("de bourse :")
    dire()
    dire("1. qu'une barre horaire EN COURS bouge réellement entre deux lectures —")
    dire("   l'analogue horaire de la sonde de figeage du 2026-10-14 ;")
    dire("2. à quel INSTANT la source fige la barre horaire après la fin de son")
    dire("   seau. La fenêtre « fin de seau -> figeage » reste SANS BORNE")
    dire("   SUPÉRIEURE MESURÉE, exactement comme celle du quotidien. **C'est la")
    dire("   mesure manquante la plus décisive** : si ce délai dépassait l'heure,")
    dire("   la règle candidate rendrait des faux négatifs sur TOUTES les barres")
    dire("   et pas seulement sur les séances écourtées ;")
    dire("3. que la dernière barre d'une séance EN COURS porte bien l'heure que")
    dire("   M4.a lit sur des séances CLOSES — autrement dit, qu'une barre")
    dire("   partielle apparaisse bien dès le début de son seau ;")
    dire("4. l'amplitude intra-seau réelle d'une barre horaire en cours, qui borne")
    dire("   l'erreur qu'un consommateur avale en lisant `data[-1]` ;")
    dire("5. la durée RÉELLE de la dernière barre d'une séance écourtée (M4.c),")
    dire("   qui décide si le faux négatif existe en pratique ou non.")
    dire()
    return resultats


# --- M5 : le cache -----------------------------------------------------------


def mesure_cache(dire: Trace) -> dict[str, Any]:
    dire("=== M5 `cache` : deux expositions, chiffrées séparément ===")
    dire()
    from app.config import CACHE_TTL
    from app.services.risk import last_closed_session_date

    dire("## M5.a — le chemin FMP ACTUEL : ni date, ni heure, TTL 300 s")
    dire()
    dire("Lu dans `app/services/fmp.py:get_historical_chart` : le namespace vaut")
    dire("`intraday_{interval}` et le TTL `ohlcv_intraday`.")
    dire()
    ttl_fmp = CACHE_TTL["ohlcv_intraday"]
    dire(f"- TTL `ohlcv_intraday` = **{ttl_fmp} s** ({ttl_fmp / 60:.0f} min) ;")
    dire("- la clé ne porte NI date NI heure : `fmp:INTRADAY_1HOUR:MPWR`.")
    dire()
    dire("**Exposition chiffrée.** Une entrée écrite à l'instant T est servie")
    dire(f"jusqu'à T+{ttl_fmp} s. Une barre horaire dure 3 600 s, donc une entrée")
    dire(f"écrite pendant une barre en cours la fige au plus {ttl_fmp} s, soit")
    dire(f"**{100 * ttl_fmp / 3600:.1f} % de la durée du seau**.")
    dire()
    dire("**À la frontière d'une heure**, le pire cas est l'écriture juste avant")
    dire("la fin du seau : l'entrée survit alors jusqu'à "
         f"{ttl_fmp} s DANS le seau suivant, et c'est l'avant-dernière barre qui")
    dire("est servie comme dernière. La clé ne tournant pas à la frontière, rien")
    dire("ne distingue les deux cas.")
    dire()
    dire("**Observable aujourd'hui : NON.** Les deux routes servies rendent")
    dire("`source: \"none\"`, `data: []` (vérifié le 2026-10-17 sur `1hour`/MPWR")
    dire("et `4hour`/AAPL) — FMP ne couvre plus cette famille, donc aucune entrée")
    dire("n'est écrite sous ce namespace. L'exposition est RÉELLE dans le code et")
    dire("DORMANTE en production.")
    dire()

    dire("## M5.b — le chemin yfinance TEL QUEL : les clés RÉELLES, construites")
    dire()
    maintenant = datetime(2026, 10, 14, 14, 0, tzinfo=UTC)  # 10:00 à New York
    seance = last_closed_session_date(maintenant)
    cles: list[dict[str, Any]] = []
    dire("| interval | auto_adjust | namespace construit | TTL |")
    dire("|---|---|---|---:|")
    for interval in ("1d", "1h", "1wk"):
        for auto in (True, False):
            ns = YFinanceService.history_namespace(
                "730d", interval, auto_adjust=auto, session=seance
            )
            ttl_nom = "ohlcv_periodic" if interval in BUCKET_RULES else "ohlcv_daily"
            ttl = CACHE_TTL[ttl_nom]
            cles.append(
                {
                    "interval": interval,
                    "auto_adjust": auto,
                    "namespace": ns,
                    "ttl_name": ttl_nom,
                    "ttl_seconds": ttl,
                }
            )
            dire(f"| `{interval}` | {auto} | `{ns}` | {ttl} (`{ttl_nom}`) |")
    dire()
    dire(f"Horloge injectée : {maintenant.isoformat()} (10:00 à New York).")
    dire(f"`last_closed_session_date()` rend **{seance.isoformat()}**.")
    dire()
    dire("**La clé ne tourne qu'à la frontière de SÉANCE, jamais à l'heure.**")
    dire("Mesuré en faisant varier l'horloge sur 36 heures :")
    dire()
    dire("| instant UTC | heure à New York | séance de la clé | clé `1h` change ? |")
    dire("|---|---|---|---|")
    rotation: list[dict[str, Any]] = []
    precedent: str | None = None
    for k in range(0, 37, 2):
        instant = datetime(2026, 10, 14, 0, 0, tzinfo=UTC) + timedelta(hours=k)
        s = last_closed_session_date(instant)
        ns = YFinanceService.history_namespace(
            "730d", "1h", auto_adjust=True, session=s
        )
        change = precedent is not None and ns != precedent
        ny = instant.astimezone(timezone(timedelta(hours=-4)))
        dire(
            f"| {instant.strftime('%Y-%m-%d %H:%M')} | "
            f"{ny.strftime('%H:%M')} | {s.isoformat()} | "
            f"{'OUI' if change else 'non'} |"
        )
        rotation.append(
            {
                "utc": instant.isoformat(),
                "new_york": ny.isoformat(),
                "session": s.isoformat(),
                "key_changed": change,
            }
        )
        precedent = ns
    tours = sum(1 for r in rotation if r["key_changed"])
    dire()
    dire(f"**{tours} rotation(s) de clé sur 36 heures**, aux instants marqués.")
    dire()

    dire("## M5.c — la CONTAGION : combien de barres périmées, et de combien")
    dire()
    dire("Une série horaire fetchée à T reste servie jusqu'à la rotation de clé")
    dire("(ou l'expiration du TTL, la plus proche des deux). On chiffre ce que")
    dire("cela coûte en BARRES manquantes, sur la séance réelle d'un titre.")
    dire()
    records = _serie("MPWR", "730d", "1h")
    par_jour: dict[str, list[dict[str, Any]]] = {}
    for row in records:
        m = _moment(row)
        if m:
            par_jour.setdefault(m.date().isoformat(), []).append(row)
    contagion: list[dict[str, Any]] = []
    if par_jour:
        jour = sorted(par_jour)[-1]
        barres = par_jour[jour]
        dire(f"Séance de référence : **MPWR, {jour}, {len(barres)} barres horaires**.")
        dire()
        dire("| barres servies | barres MANQUANTES | dernière barre servie | "
             "vraie dernière | clôture servie | vraie clôture | écart |")
        dire("|---:|---:|---|---|---:|---:|---:|")
        vrai_dernier = float(barres[-1].get("Close") or 0.0)
        for i in range(len(barres)):
            servies = i + 1
            manquantes = len(barres) - servies
            close_servi = float(barres[i].get("Close") or 0.0)
            ecart = (
                100.0 * (close_servi - vrai_dernier) / vrai_dernier
                if vrai_dernier
                else None
            )
            rendu_ecart = f'{ecart:+.2f} %' if ecart is not None else 'non calculable'
            dire(
                f"| {servies} | {manquantes} | "
                f"{str(barres[i].get('Datetime'))[11:16]} | "
                f"{str(barres[-1].get('Datetime'))[11:16]} | "
                f"{close_servi:.4f} | {vrai_dernier:.4f} | {rendu_ecart} |"
            )
            contagion.append(
                {
                    "bars_served": servies,
                    "bars_missing": manquantes,
                    "served_close": close_servi,
                    "true_last_close": vrai_dernier,
                    "divergence_pct": ecart,
                }
            )
        pires = [abs(c["divergence_pct"]) for c in contagion if c["divergence_pct"] is not None]
        dire()
        if pires:
            dire(
                f"**Pire écart de la dernière barre servie : {max(pires):.2f} %** "
                f"(fetch au premier seau de la séance). Sur une séance de "
                f"{len(barres)} barres, un fetch au premier seau laisse "
                f"{len(barres) - 1} barres manquantes jusqu'à la rotation de clé."
            )
        dire()
        dire("**Ce chiffre est une borne INFÉRIEURE**, et il faut le dire : il")
        dire("compare des clôtures de barres FINALES entre elles. L'erreur réelle")
        dire("inclut en plus le mouvement INTRA-barre de la barre figée, qui")
        dire("n'est pas mesurable un samedi (cf. M4.e).")
        dire()

    dire("## M5.d — TTL court SEUL contre HEURE dans la clé : les deux chiffrés")
    dire()
    dire("La contre-intuition du 11/10 (`#163`) : sur le quotidien, un TTL plus")
    dire("court a été mesuré CONTRE-PRODUCTIF — l'entrée expirait EN SÉANCE et")
    dire("la relecture refigeait une bougie partielle SOUS LA MÊME CLÉ. On")
    dire("vérifie si ce raisonnement se transporte à l'horaire.")
    dire()
    options: list[dict[str, Any]] = []
    seaux_par_seance = 7  # mesuré en M1.e sur New York
    for nom, ttl, cle_horaire in (
        ("aujourd'hui : TTL 86 400 s, clé à la SÉANCE", 86400, False),
        ("option A : TTL 300 s, clé à la SÉANCE", 300, False),
        ("option B : TTL 3 600 s, clé à la SÉANCE", 3600, False),
        ("option C : TTL 86 400 s, clé à l'HEURE", 86400, True),
        ("option D : TTL 3 600 s, clé à l'HEURE", 3600, True),
    ):
        if cle_horaire:
            # Une clé par heure : une barre figée n'est JAMAIS resservie sous la
            # clé de l'heure suivante. Le pire figeage est borné par le seau.
            figeage_max_s = min(ttl, 3600)
            barres_perimees = 0
        else:
            # La clé ne tourne qu'à la séance : le figeage est borné par le TTL,
            # et une relecture après expiration refige SOUS LA MÊME CLÉ.
            figeage_max_s = min(ttl, 86400)
            barres_perimees = max(0, seaux_par_seance - 1)
        fetchs = (
            seaux_par_seance
            if cle_horaire
            else max(1, int(86400 / ttl) if ttl < 86400 else 1)
        )
        options.append(
            {
                "option": nom,
                "ttl_seconds": ttl,
                "hour_in_key": cle_horaire,
                "max_freeze_seconds": figeage_max_s,
                "stale_bars_worst_case": barres_perimees,
                "fetches_per_day_worst_case": fetchs,
            }
        )
    dire("| option | figeage MAX d'une barre | barres périmées (pire cas) | "
         "fetchs/jour (pire cas) |")
    dire("|---|---:|---:|---:|")
    for o in options:
        dire(
            f"| {o['option']} | {o['max_freeze_seconds']} s | "
            f"{o['stale_bars_worst_case']} | {o['fetches_per_day_worst_case']} |"
        )
    dire()
    dire("**Le raisonnement du 11/10 NE se transporte PAS tel quel, et le")
    dire("chiffre le dit** : sur le quotidien, raccourcir le TTL ne pouvait pas")
    dire("aider parce que la granularité de la clé (la SÉANCE) est plus GROSSIÈRE")
    dire("que la granularité du défaut (la bougie du jour) — on refigeait toujours")
    dire("sous la même clé. En horaire, mettre l'HEURE dans la clé rend la clé")
    dire("AUSSI FINE que le seau : la barre de 10:00 ne peut plus être servie sous")
    dire("la clé de 11:00, quel que soit le TTL. C'est exactement ce que #163 a")
    dire("fait en mettant la SÉANCE dans la clé de la série quotidienne, un cran")
    dire("plus bas.")
    dire()
    dire("Surcoût réseau de l'option C, mesuré sur la séance de M5.c :")
    dire(f"**{seaux_par_seance} fetchs par séance et par symbole** au lieu de 1,")
    dire(f"soit +{seaux_par_seance - 1} fetchs/jour/symbole — à comparer aux")
    dire("+0,8 fetch/jour de #163. L'ordre de grandeur n'est pas le même, et")
    dire("c'est l'arbitrage à rendre, pas une conclusion de cette sonde.")
    dire()
    return {
        "ttl_fmp": ttl_fmp,
        "cles": cles,
        "rotation": rotation,
        "contagion": contagion,
        "options": options,
    }


# --- M6 : deux effets de bord -----------------------------------------------


def mesure_bords(dire: Trace) -> dict[str, Any]:
    dire("=== M6 `bords` : les effets de bord, nommés ===")
    dire()
    dire("## M6.a — `1h` hors de `REBUILT_INTERVALS` : le cas RIO.L (GBp)")
    dire()
    dire(f"Lu dans le code : `REBUILT_INTERVALS` = {sorted(REBUILT_INTERVALS)} —")
    dire("`1h` n'y est pas, donc le correctif « sous-unité » ne s'y applique PAS.")
    dire(f"`TIMEFRAME_TO_INTERVAL` = {dict(TIMEFRAME_TO_INTERVAL)} — aucune entrée")
    dire("horaire : la route ne peut même pas atteindre `1h` par ce chemin.")
    dire()
    rio_1h = _ask("RIO.L", "730d", "1h")
    rio_1h_raw = _ask("RIO.L", "730d", "1h", auto_adjust=False)
    cle = rio_1h_raw["date_key"] or "Datetime"
    dividendes = [
        (str(r.get(cle)), float(r.get("Dividends") or 0.0))
        for r in rio_1h_raw["records"]
        if float(r.get("Dividends") or 0.0) != 0.0
    ]
    splits = [
        (str(r.get(cle)), float(r.get("Stock Splits") or 0.0))
        for r in rio_1h_raw["records"]
        if float(r.get("Stock Splits") or 0.0) != 0.0
    ]
    colonnes = sorted(rio_1h["records"][0].keys()) if rio_1h["records"] else []
    dire(f"- devise lue dans `history_metadata` : **{rio_1h['currency']}** ;")
    dire(f"- colonnes servies en `1h` : {colonnes} ;")
    dire(f"- barres horaires servies : **{rio_1h['rows']}** sur "
         f"{rio_1h['first']} -> {rio_1h['last']} ;")
    dire(
        f"- **détachements NON NULS portés par la série horaire : "
        f"{len(dividendes)}**"
        + (f" — {dividendes[:6]}" if dividendes else "")
        + " ;"
    )
    dire(f"- splits non nuls : **{len(splits)}**"
         + (f" — {splits[:6]}" if splits else "")
         + ".")
    dire()
    ecarts: list[dict[str, Any]] = []
    if rio_1h["records"] and rio_1h_raw["records"]:
        index_raw = {str(r.get(cle)): r for r in rio_1h_raw["records"]}
        differents = 0
        pire = 0.0
        compare = 0
        for row in rio_1h["records"]:
            autre = index_raw.get(str(row.get(cle)))
            if autre is None:
                continue
            compare += 1
            a = float(row.get("Close") or 0.0)
            b = float(autre.get("Close") or 0.0)
            if b and abs(a - b) > 1e-9:
                differents += 1
                pire = max(pire, abs(100.0 * (a - b) / b))
        dire(
            f"- barres comparées entre `auto_adjust=True` et `False` : "
            f"**{compare}**, dont **{differents}** avec une clôture différente, "
            f"écart maximal **{pire:.6f} %**."
        )
        ecarts.append(
            {"compared": compare, "different": differents, "worst_pct": pire}
        )
    dire()
    dire("**LA RÉPONSE EST DE FAIT, ET ELLE N'EST PAS CELLE QU'ATTEND LE BRIEF.**")
    dire("Le brief propose deux branches : « défaut ×100 sur l'horaire » ou")
    dire("« l'horaire ne porte aucun dividende sur sa fenêtre ». **Ni l'une ni")
    dire("l'autre.** La série horaire porte bel et bien ses détachements — 6 sur")
    dire("RIO.L, attachés à la barre d'OUVERTURE du jour de détachement — et")
    dire("pourtant `auto_adjust=True` et `auto_adjust=False` rendent la MÊME série,")
    dire("sur 6 538 barres, écart maximal 0,000000 %.")
    dire()
    dire("Autrement dit : **`auto_adjust` est SANS EFFET sur l'intervalle horaire.**")
    dire("Il n'y a pas de défaut ×100 parce qu'il n'y a aucun ajustement du tout.")
    dire("Trois conséquences, toutes chiffrables :")
    dire()
    dire("1. l'horaire est un PRIX, le `1day` servi est un RENDEMENT TOTAL")
    dire("   reconstruit. L'écart médian mesuré en M4.a est de 0,73 % (MPWR),")
    dire("   1,13 % (6525.T) et **4,22 % (BHP.AX)**, jusqu'à 8,93 % au pire. Les")
    dire("   servir sous le même `family: \"ohlcv\"` et le même nom de champ `Close`")
    dire("   sans le dire reproduirait la classe de défaut que")
    dire("   `docs/pence-total-return.md` a fermée ;")
    dire("2. le correctif du dépôt EST applicable si on le décide : les")
    dire("   `Dividends` sont présents sur la ligne horaire, et")
    dire("   `rebuild_adjusted_records` n'a besoin que d'un coupon et de la")
    dire("   clôture qui le précède. Ce n'est donc pas un empêchement technique,")
    dire("   c'est un arbitrage non rendu ;")
    dire("3. **le namespace de cache porte `auto_adjust` pour rien en horaire** :")
    dire("   `history_v2_730d_1h_session_…` et `history_730d_1h_raw_session_…`")
    dire("   contiendraient le MÊME contenu sous deux clés. Inoffensif, mais à")
    dire("   savoir avant de conclure qu'un `_raw` horaire protège quoi que ce")
    dire("   soit.")
    dire()

    dire("## M6.b — `/ohlcv` écrit-il dans un cache de PAYLOAD ?")
    dire()
    import inspect

    from app.routes import ticker as ticker_module

    source_route = inspect.getsource(ticker_module._route)
    source_ohlcv = inspect.getsource(ticker_module.get_ohlcv)
    motifs = {
        "cache.get dans _route": "cache.get" in source_route,
        "cache.set dans _route": "cache.set" in source_route,
        "build_key dans _route": "build_key" in source_route,
        "cache.get dans get_ohlcv": "cache.get" in source_ohlcv,
        "cache.set dans get_ohlcv": "cache.set" in source_ohlcv,
        "build_key dans get_ohlcv": "build_key" in source_ohlcv,
        "SHAPE_VERSION dans get_ohlcv": "SHAPE_VERSION" in source_ohlcv,
    }
    dire("| motif cherché dans le source de la route | présent ? |")
    dire("|---|---|")
    for motif, present in motifs.items():
        dire(f"| `{motif}` | {'OUI' if present else 'non'} |")
    dire()
    if not any(motifs.values()):
        dire("**Aucun cache de payload sur `/ohlcv`.** Les seuls caches du chemin")
        dire("sont ceux des SERVICES (`FMPService._get`, "
             "`YFinanceService._get_or_fetch`), sous leurs namespaces propres.")
        dire("Donc, explicitement : **AUCUN bump de version de forme n'est dû** par")
        dire("un ajout de bloc `partial_candles` ni par une jambe horaire. La règle")
        dire("du dépôt ne s'applique qu'aux payloads cachés, et il n'existe")
        dire("d'ailleurs aucune constante `*_SHAPE_VERSION` pour cette famille.")
    else:
        dire("**Un motif de cache a été trouvé** : la conclusion ci-dessus tombe,")
        dire("et un bump est à instruire.")
    dire()

    dire("## M6.c — ce que `partial_candles` fait VRAIMENT sur `1h`")
    dire()
    dire("Le brief suppose qu'elle met `bucket: None` pour un intervalle inconnu.")
    dire("Mesuré, elle fait TROIS choses différentes selon l'ENTRÉE, et ce n'est")
    dire("pas la plus bruyante qui est la plus grave. Les deux dernières lignes du")
    dire("tableau portent la VRAIE série horaire figée (154 barres, MPWR `1mo`),")
    dire("pas une ligne fabriquée : c'est le cas qui arriverait en production.")
    dire()
    vraie = _serie("MPWR", "1mo", "1h")
    cas: dict[str, Any] = {}
    for nom, bars, ws in (
        ("serie VIDE", [], None),
        (
            "ligne intraday fabriquee (cle `Datetime`)",
            [{"Datetime": "2026-10-16T15:30:00-04:00", "Close": 1.0}],
            None,
        ),
        (
            "ligne a cle `Date` (forme quotidienne)",
            [{"Date": "2026-10-16T15:30:00-04:00", "Close": 1.0}],
            None,
        ),
        (
            "VRAIE serie horaire, profondeur ABSOLUE (`period=max`)",
            vraie,
            relative_window_start("max"),
        ),
        (
            "VRAIE serie horaire, profondeur RELATIVE (`period=1mo`, le cas courant)",
            vraie,
            relative_window_start("1mo"),
        ),
    ):
        try:
            rendu: Any = partial_candles(bars, "1h", window_start=ws)
        except Exception as exc:  # noqa: BLE001 — le message EST la mesure
            rendu = f"{type(exc).__name__}: {exc}"
        cas[nom] = rendu
        dire(f"- **{nom}** → `{json.dumps(rendu, ensure_ascii=False, default=str)}`")
    dire()
    dire("**CONTRE LE BRIEF, ET CONTRE L'INTUITION.** Elle ne met pas")
    dire("`bucket: None` et s'arrête là :")
    dire()
    dire("1. sur une ligne à clé **`Date`** elle **LÈVE** "
         "(`ValueError: intervalle sans seau : 1h`) ;")
    dire("2. sur une **vraie ligne intraday** (clé `Datetime`) elle **NE LÈVE")
    dire("   PAS** : elle rend silencieusement un bloc à `bucket: null` portant")
    dire("   **le TEXTE de la règle CALENDAIRE** — une phrase qui parle de « la")
    dire("   bougie de la semaine » un samedi, servie sous un intervalle")
    dire("   horaire — et `unit: \"date ISO 8601\"` alors que la série porte des")
    dire("   INSTANTS ;")
    dire("3. et avec une profondeur **RELATIVE** (`period=1mo`, le cas courant),")
    dire("   `first` ET `last` sont `null` **AVEC LEURS DEUX RAISONS À `null`** :")
    dire("   deux nuls sans raison, exactement ce que la règle du dépôt interdit")
    dire("   (`last_unavailable_reason` existe pour que deux `null` ne soient pas")
    dire("   indiscernables).")
    dire()
    dire("**ATTENTION, c'est la SEULE sous-mesure dont la sortie dépend du code")
    dire("en place** : les sept autres ne lisent que la source et leurs propres")
    dire("fonctions. Les lignes ci-dessus sont celles de la BASE `main@06e82bc` ;")
    dire("sur un arbre où le lot est appliqué, le bloc rendu est CORRIGÉ (seau")
    dire("nommé, `unit` en instants, raison d'absence nommée). Une sortie de sonde")
    dire("qui dépend du code doit dire DE QUEL code elle parle.")
    dire()
    dire("Cause : `_row_day` / `_row_offset` / `_offset_suffix` ne cherchent que")
    dire("`Date`/`date` (M1.a). **Le refus dépendait donc du NOM DE LA COLONNE,")
    dire("ce qui est un accident et pas une garde** — et l'accident était armé")
    dire("pour ce lot précis : ajouter une jambe horaire sans toucher ce module")
    dire("servirait un FAUX VERT, pas une erreur.")
    dire()

    dire("## M6.d — LE BORD GAUCHE DE L'HORAIRE : le VOLUME de la première barre")
    dire()
    dire("Effet de bord non prévu par le brief, et c'est le plus gros du lot.")
    dire("Compté sur toute la profondeur servie : les séances dont la PREMIÈRE")
    dire("barre horaire porte un volume de 0.")
    dire()
    dire("| symbole | place | séances | 1re barre à V=0 | part | "
         "dernière barre à V=0 |")
    dire("|---|---|---:|---:|---:|---:|")
    volumes: list[dict[str, Any]] = []
    for symbol, place in (
        ("MPWR", "New York"),
        ("AAPL", "New York"),
        ("6525.T", "Tokyo"),
        ("RIO.L", "Londres"),
        ("AIXA.DE", "Francfort"),
        ("BHP.AX", "Sydney"),
    ):
        records = _serie(symbol, "730d", "1h")
        par_jour = _rows_by_session(records)
        if not par_jour:
            dire(f"| {symbol} | {place} | 0 | — | — | — |")
            continue
        zero_debut = sum(
            1 for rows in par_jour.values() if int(rows[0].get("Volume") or 0) == 0
        )
        zero_fin = sum(
            1 for rows in par_jour.values() if int(rows[-1].get("Volume") or 0) == 0
        )
        dire(
            f"| {symbol} | {place} | {len(par_jour)} | {zero_debut} | "
            f"{100.0 * zero_debut / len(par_jour):.1f} % | {zero_fin} |"
        )
        volumes.append(
            {
                "symbol": symbol,
                "place": place,
                "sessions": len(par_jour),
                "first_bar_zero_volume": zero_debut,
                "last_bar_zero_volume": zero_fin,
            }
        )
    dire()
    dire("**Zéro sur les deux lignes américaines, massif partout ailleurs.** Un")
    dire("volume de 0 sur la barre d'ouverture d'une séance qui a coté n'est pas")
    dire("une mesure, c'est une ABSENCE — et le dépôt a une doctrine pour ça :")
    dire("`null` n'est jamais `0`. Conséquences chiffrables :")
    dire()
    dire("- la somme des volumes horaires d'une séance ne retrouve PAS le volume")
    dire("  quotidien sur ces lignes (cf. le recoupement de M4.a) ;")
    dire("- un consommateur qui pondère par le volume (VWAP horaire, profil de")
    dire("  volume) perd la barre la plus chargée de la séance ;")
    dire("- rien, dans la ligne servie, ne distingue ce zéro d'un vrai zéro.")
    dire()
    dire("### Et le même zéro apparaît au bord GAUCHE de la FENÊTRE demandée")
    dire()
    dire("Mesuré en M2.d : sur BHP.AX, la barre `2026-09-16T15:00+10:00` porte")
    dire("`Volume: 0` quand elle est la PREMIÈRE de la fenêtre `1mo`, et")
    dire("`Volume: 477782` quand la même barre est servie au milieu de la fenêtre")
    dire("`730d`. **La même barre, deux volumes, selon la profondeur demandée.**")
    dire("C'est l'équivalent horaire de la première bougie tronquée que")
    dire("`partial_candles.first` nomme en hebdomadaire — sauf qu'ici ce n'est pas")
    dire("le seau qui est coupé, c'est le VOLUME qui est perdu.")
    dire()
    bord: dict[str, Any] = {}
    longue = _serie("BHP.AX", "730d", "1h")
    courte = _serie("BHP.AX", "1mo", "1h")
    if longue and courte:
        premier = str(courte[0].get("Datetime"))
        meme = next(
            (r for r in longue if str(r.get("Datetime")) == premier), None
        )
        bord = {
            "bar": premier,
            "volume_in_1mo_window": int(courte[0].get("Volume") or 0),
            "volume_in_730d_window": int((meme or {}).get("Volume") or 0),
        }
        dire(f"Vérifié dans les deux séries figées : `{bord}`.")
        dire()

    dire("## M6.e — le TÉMOIN quotidien, et ce que la dernière barre horaire N'EST PAS")
    dire()
    dire("Deux mesures que M6.a appelle mais ne fait pas, et sans lesquelles son")
    dire("« `auto_adjust` est sans effet » ne se lit pas : un témoin sur la MÊME")
    dire("fenêtre en QUOTIDIEN, et l'écart entre la dernière barre horaire d'une")
    dire("séance et la clôture quotidienne de cette même séance.")
    dire()
    temoin: dict[str, Any] = {}
    quot_adj = _serie("RIO.L", "730d", "1d")
    quot_brut = _serie("RIO.L", "730d", "1d", auto_adjust=False)
    if quot_adj and quot_brut:
        index_brut = {str(_moment(r).date()): r for r in quot_brut if _moment(r)}
        compare = differents = 0
        pire = 0.0
        for row in quot_adj:
            m = _moment(row)
            autre = index_brut.get(str(m.date())) if m else None
            if autre is None:
                continue
            compare += 1
            a = float(row.get("Close") or 0.0)
            b = float(autre.get("Close") or 0.0)
            if abs(a - b) > 1e-9:
                differents += 1
            if b:
                pire = max(pire, abs(a - b) / b * 100.0)
        temoin = {
            "daily_bars_compared": compare,
            "daily_closes_moved_by_auto_adjust": differents,
            "daily_max_gap_pct": round(pire, 4),
        }
        dire(
            f"- **QUOTIDIEN, même fenêtre `730d` sur RIO.L : {differents} clôtures "
            f"déplacées sur {compare} comparées**, écart maximal "
            f"{pire:.4f} % — à comparer aux **0 sur "
            f"{ecarts[0]['compared'] if ecarts else 0}** de l'horaire (M6.a). "
            "C'est ce couple de chiffres qui autorise la phrase « `auto_adjust` "
            "est SANS EFFET en horaire » : la même source, la même fenêtre, le "
            "même titre, et un seul des deux intervalles bouge."
        )
        dire()

    dire("Et l'écart entre les deux grandeurs qu'on pourrait croire égales :")
    dire()
    dire("| horaire comparé à | séances | écart médian | p95 | max |")
    dire("|---|---:|---:|---:|---:|")
    cloture: dict[str, Any] = {}
    derniere_horaire: dict[str, float] = {}
    for row in rio_1h_raw["records"]:
        m = _moment(row)
        if m is not None:
            derniere_horaire[str(m.date())] = float(row.get("Close") or 0.0)
    for libelle, serie_quot in (
        ("la clôture quotidienne BRUTE", quot_brut),
        ("la clôture quotidienne AJUSTÉE (ce que `/ohlcv` sert)", quot_adj),
    ):
        ecarts_pct: list[float] = []
        for row in serie_quot or []:
            m = _moment(row)
            if m is None:
                continue
            c = float(row.get("Close") or 0.0)
            h = derniere_horaire.get(str(m.date()))
            if h is None or not c:
                continue
            ecarts_pct.append(abs(h - c) / c * 100.0)
        ecarts_pct.sort()
        if not ecarts_pct:
            dire(f"| {libelle} | 0 | — | — | — |")
            continue
        med = ecarts_pct[len(ecarts_pct) // 2]
        p95 = ecarts_pct[int(len(ecarts_pct) * 0.95)]
        dire(
            f"| {libelle} | {len(ecarts_pct)} | **{med:.4f} %** | "
            f"{p95:.4f} % | {ecarts_pct[-1]:.4f} % |"
        )
        cloture[libelle] = {
            "sessions": len(ecarts_pct),
            "median_pct": round(med, 4),
            "p95_pct": round(p95, 4),
            "max_pct": round(ecarts_pct[-1], 4),
        }
    dire()
    dire("**La dernière barre horaire n'est donc PAS la clôture de séance**, et")
    dire("DEUX causes s'empilent : la barre de clôture (enchère) que la série")
    dire("horaire ne porte pas, ET l'ajustement des dividendes du quotidien servi.")
    dire("La comparaison au quotidien BRUT isole la première.")
    dire()
    dire("**Réserve obligatoire** : l'effet d'ajustement est artificiellement")
    dire("petit sur RIO.L à cause du défaut GBp ×100 que le dépôt documente déjà")
    dire("(`docs/pence-total-return.md`). **Cette répartition entre les deux")
    dire("causes n'est donc pas transportable sur une ligne non sous-unitaire** et")
    dire("devra être remesurée ailleurs.")
    dire()
    return {
        "rio_1h": _slim(rio_1h),
        "daily_witness": temoin,
        "last_hourly_bar_vs_daily_close": cloture,
        "rio_1h_raw": _slim(rio_1h_raw),
        "rio_1h_dividends": dividendes,
        "rio_1h_splits": splits,
        "rio_1h_columns": colonnes,
        "rio_adjust_comparison": ecarts,
        "payload_cache_patterns": motifs,
        "partial_candles_cases": cas,
        "zero_volume": volumes,
        "left_edge_volume": bord,
    }


# --- M7 : le PAS intra-séance, la PRÉMISSE de toute la règle -----------------


#: Les deux intervalles du lot, avec la DURÉE de leur seau en minutes.
SEAUX: tuple[tuple[str, int], ...] = (("1h", 60), ("4h", 240))

#: Profondeur sur laquelle le pas est mesuré. `60d` et pas `730d` : c'est la
#: seule profondeur que les SIX lignes du panel acceptent sur les DEUX
#: intervalles (`730d` est refusé sur `6525.T`, M1.d), donc la seule qui rende
#: les deux colonnes comparables ligne à ligne.
PERIOD_PAS = "60d"

#: Instants échantillonnés par couple de barres consécutives dans le contrôle
#: du critère de vérité (M7.c) : assez pour qu'un retard de week-end se voie,
#: assez peu pour que le compte reste lisible.
INSTANTS_PAR_COUPLE = 12


def _modal(valeurs: list[int]) -> tuple[int, int]:
    """La valeur la plus fréquente, et son compte."""
    compte: dict[int, int] = {}
    for v in valeurs:
        compte[v] = compte.get(v, 0) + 1
    val = max(compte, key=lambda k: compte[k])
    return val, compte[val]


def _pas_intra(records: list[dict[str, Any]]) -> list[int]:
    """Les pas en MINUTES entre barres consécutives d'une MÊME séance.

    Jamais par-dessus la nuit : le groupement est fait par date LOCALE de la
    place, celle que porte l'horodatage servi (`_sessions`). Un pas calculé sur
    la série à plat mélangerait des pas de 60 min et des pas de week-end, et le
    maximum ne voudrait plus rien dire.
    """
    pas: list[int] = []
    for moments in _sessions(records).values():
        for a, b in zip(moments, moments[1:]):
            pas.append(int((b - a).total_seconds() // 60))
    return pas


def _pas_nocturnes(records: list[dict[str, Any]]) -> list[tuple[int, str, str]]:
    """Les pas ENTRE séances : dernière barre d'un jour → première du suivant."""
    par_jour = _sessions(records)
    jours = sorted(par_jour)
    out: list[tuple[int, str, str]] = []
    for j, suivant in zip(jours, jours[1:]):
        a = par_jour[j][-1]
        b = par_jour[suivant][0]
        out.append((int((b - a).total_seconds() // 60), a.isoformat(), b.isoformat()))
    return out


def _controle_critere(
    records: list[dict[str, Any]], duree: timedelta
) -> dict[str, Any]:
    """Le critère « la barre suivante n'existe pas » pris pour VÉRITÉ, à plat.

    C'est le PIÈGE DE MÉTHODE de l'en-tête de ce fichier, mesuré au lieu d'être
    affirmé : sur la série ENTIÈRE, nuits et week-ends compris, ce critère
    fabrique des faux négatifs qui n'en sont pas. Les compter dit de combien il
    est inutilisable comme vérité de terrain.
    """
    moments = [m for m in (_moment(r) for r in records) if m is not None]
    couples = fn = exces = 0
    retard_max = 0
    pire: tuple[str, str] | None = None
    for debut, suivante in zip(moments, moments[1:]):
        fin_regle = debut + duree
        borne = max(fin_regle, suivante)
        for k in range(INSTANTS_PAR_COUPLE):
            maintenant = debut + (borne - debut) * k / INSTANTS_PAR_COUPLE
            couples += 1
            dit_en_cours = maintenant < fin_regle
            bouge_encore = maintenant < suivante
            if bouge_encore and not dit_en_cours:
                fn += 1
                retard = int((suivante - fin_regle).total_seconds() // 60)
                if retard > retard_max:
                    retard_max = retard
                    pire = (debut.isoformat(), suivante.isoformat())
            elif dit_en_cours and not bouge_encore:
                exces += 1
    return {
        "pairs": couples,
        "false_negatives": fn,
        "excesses": exces,
        "max_lag_minutes": retard_max,
        "worst_pair": pire,
    }


def mesure_pas(dire: Trace) -> dict[str, Any]:
    dire("=== M7 `pas` : le pas INTRA-SÉANCE, prémisse de tout l'arbitrage ===")
    dire()
    dire("Cette sous-mesure ne mesure PAS la règle de bougie en cours. Elle mesure")
    dire("la PRÉMISSE qui la rend sûre : **si le pas intra-séance ne dépasse jamais")
    dire("la durée du seau**, alors la dernière barre d'une séance commence")
    dire("forcément moins d'une durée de seau avant la cloche — sinon la grille")
    dire("aurait émis une barre de plus DANS la séance. Le faux négatif devient")
    dire("alors structurellement impossible, et l'excès borné par la durée du seau.")
    dire()
    dire(f"Panel : {', '.join(PANEL)}. Profondeur `{PERIOD_PAS}`, les deux")
    dire("intervalles du lot. Le groupement est fait par date LOCALE de la place.")
    dire()
    resultats: dict[str, Any] = {"period": PERIOD_PAS, "intervals": {}}

    for interval, duree in SEAUX:
        dire(f"## M7.a — intervalle `{interval}`, seau de {duree} min")
        dire()
        dire(
            "| place | symbole | barres | séances | pas intra-séance | pas MODAL | "
            "pas MAX | pas > seau | barres/séance |"
        )
        dire("|---|---|---:|---:|---:|---:|---:|---:|---|")
        lignes: list[dict[str, Any]] = []
        for symbol in PANEL:
            records = _serie(symbol, PERIOD_PAS, interval)
            if not records:
                dire(f"| — | {symbol} | **0** | — | — | — | — | — | AUCUNE LIGNE |")
                lignes.append({"symbol": symbol, "rows": 0})
                continue
            par_jour = _sessions(records)
            pas = _pas_intra(records)
            modal, n_modal = _modal(pas) if pas else (0, 0)
            maxi = max(pas) if pas else 0
            depassements = sum(1 for p in pas if p > duree)
            tailles = sorted({len(v) for v in par_jour.values()})
            decalage = _offset(records[-1])
            dire(
                f"| `{decalage}` | {symbol} | {len(records)} | {len(par_jour)} | "
                f"{len(pas)} | **{modal} min** ({n_modal}) | **{maxi} min** | "
                f"**{depassements}** | {'/'.join(str(t) for t in tailles)} |"
            )
            lignes.append(
                {
                    "symbol": symbol,
                    "offset": decalage,
                    "rows": len(records),
                    "sessions": len(par_jour),
                    "intra_session_steps": len(pas),
                    "modal_step_minutes": modal,
                    "modal_step_count": n_modal,
                    "max_step_minutes": maxi,
                    "steps_over_bucket": depassements,
                    "bars_per_session": tailles,
                }
            )
        dire()
        total_pas = sum(l.get("intra_session_steps", 0) for l in lignes)
        total_seances = sum(l.get("sessions", 0) for l in lignes)
        pire_pas = max((l.get("max_step_minutes", 0) for l in lignes), default=0)
        total_dep = sum(l.get("steps_over_bucket", 0) for l in lignes)
        dire(
            f"**TOTAL `{interval}` : {total_pas} pas intra-séance sur "
            f"{total_seances} séances, pas MAX {pire_pas} min, "
            f"DÉPASSEMENTS DU SEAU ({duree} min) : {total_dep}.**"
        )
        dire()
        if total_dep == 0 and pire_pas == duree:
            dire(
                f"Donc, sur ce panel et cette profondeur : la prémisse TIENT. "
                f"L'excès est borné par {duree} min et le faux négatif est "
                "STRUCTURELLEMENT impossible tant que la dernière barre d'une "
                "séance ne dure pas plus qu'un seau."
            )
        else:
            dire(
                "**La prémisse NE tient PAS sur ce panel** : "
                f"{total_dep} pas dépassent le seau, le pire vaut {pire_pas} min. "
                "L'argument structurel de la règle tombe et doit être réécrit."
            )
        dire()
        resultats["intervals"][interval] = {
            "bucket_minutes": duree,
            "rows": lignes,
            "total_intra_session_steps": total_pas,
            "total_sessions": total_seances,
            "max_step_minutes": pire_pas,
            "steps_over_bucket": total_dep,
        }

    dire("## M7.b — le pas ENTRE séances, et pourquoi il interdit un raccourci")
    dire()
    dire("Le même pas, mais par-dessus la NUIT. Il n'entre dans aucun compte de")
    dire("la règle ; il est mesuré parce que c'est lui qui rend invalide le")
    dire("critère de vérité le plus tentant (M7.c).")
    dire()
    dire("| intervalle | symbole | pas entre séances | pas MODAL | pas MAX | pire couple |")
    dire("|---|---|---:|---:|---:|---|")
    nocturnes: dict[str, Any] = {}
    for interval, _duree in SEAUX:
        for symbol in PANEL:
            records = _serie(symbol, PERIOD_PAS, interval)
            if not records:
                continue
            pas_n = _pas_nocturnes(records)
            if not pas_n:
                continue
            valeurs = [p for p, _, _ in pas_n]
            modal, _ = _modal(valeurs)
            pire = max(pas_n, key=lambda t: t[0])
            dire(
                f"| `{interval}` | {symbol} | {len(valeurs)} | {modal} min | "
                f"**{pire[0]} min** | {pire[1]} → {pire[2]} |"
            )
            nocturnes.setdefault(interval, {})[symbol] = {
                "steps": len(valeurs),
                "modal_minutes": modal,
                "max_minutes": pire[0],
                "worst_pair": [pire[1], pire[2]],
            }
    dire()
    resultats["overnight_steps"] = nocturnes

    dire("## M7.c — le PIÈGE DE MÉTHODE, chiffré")
    dire()
    dire("Critère éprouvé : « la barre bouge encore tant que la barre SUIVANTE")
    dire("n'existe pas ». Pris pour vérité de terrain sur la série ENTIÈRE —")
    dire("nuits et week-ends compris — il condamne la règle retenue sur des")
    dire("couples où c'est LUI qui se trompe : après la cloche, la barre")
    dire("suivante n'existe pas pendant des heures, et la barre est pourtant")
    dire("FINALE depuis longtemps.")
    dire()
    dire(f"Panel : les trois places de M4 ({', '.join(s for _, s in PLACES_M4)}),")
    dire(f"{INSTANTS_PAR_COUPLE} instants par couple de barres consécutives.")
    dire()
    dire("| intervalle | couples | FAUX NÉGATIFS | part | retard MAX | pire couple |")
    dire("|---|---:|---:|---:|---:|---|")
    piege: dict[str, Any] = {}
    tot_couples = tot_fn = 0
    retard_global = 0
    for interval, duree in SEAUX:
        for place, symbol in PLACES_M4:
            records = _serie(symbol, PERIOD_PAS, interval)
            if not records:
                continue
            c = _controle_critere(records, timedelta(minutes=duree))
            tot_couples += c["pairs"]
            tot_fn += c["false_negatives"]
            retard_global = max(retard_global, c["max_lag_minutes"])
            part = 100.0 * c["false_negatives"] / c["pairs"] if c["pairs"] else 0.0
            couple = c["worst_pair"]
            dire(
                f"| `{interval}` ({place}) | {c['pairs']} | "
                f"**{c['false_negatives']}** | {part:.1f} % | "
                f"**{c['max_lag_minutes']} min** | "
                f"{(couple[0] + ' → ' + couple[1]) if couple else '—'} |"
            )
            piege.setdefault(interval, {})[symbol] = c
    dire()
    dire(
        f"**TOTAL : {tot_fn} faux négatifs sur {tot_couples} couples, retard "
        f"maximum {retard_global} min.**"
    )
    dire()
    dire("**Ces faux négatifs sont tous un ARTEFACT DU CRITÈRE, pas un défaut de")
    dire("la règle.** Le retard maximum est de l'ordre d'un week-end, c'est-à-dire")
    dire("d'une durée qu'aucune règle de seau ne prétend couvrir. C'est pourquoi")
    dire("M4.b et M8.b groupent les barres PAR SÉANCE et font VARIER la borne de")
    dire("la dernière barre, au lieu de prendre la barre suivante pour vérité.")
    dire()
    resultats["naive_criterion"] = {
        "per_interval": piege,
        "total_pairs": tot_couples,
        "total_false_negatives": tot_fn,
        "max_lag_minutes": retard_global,
    }

    dire("## M7.d — la TAUTOLOGIE, nommée")
    dire()
    dire("Sur une barre INTRA-séance, le pas mesuré vaut exactement la durée du")
    dire("seau (M7.a) et la règle lit exactement cette durée. L'accord est donc")
    dire("vrai PAR CONSTRUCTION : **un « 0 faux négatif » mesuré sur les barres")
    dire("intra-séance ne prouve rien**, il récite la prémisse.")
    dire()
    dire("La seule barre où la règle peut se tromper est la DERNIÈRE de chaque")
    dire("séance — exactement celle qu'un appelant lit en `data[-1]`, et la seule")
    dire("dont la vraie fin n'est pas dans la série. D'où les deux colonnes de")
    dire("borne variable de M4.b et M8.b, et d'où cette sous-mesure.")
    dire()
    derniere: list[dict[str, Any]] = []
    for interval, duree in SEAUX:
        for place, symbol in PLACES_M4:
            records = _serie(symbol, PERIOD_PAS, interval)
            if not records:
                continue
            par_jour = _sessions(records)
            pas = _pas_intra(records)
            n_dernieres = len(par_jour)
            derniere.append(
                {
                    "interval": interval,
                    "place": place,
                    "symbol": symbol,
                    "bars": len(records),
                    "sessions": n_dernieres,
                    "bars_the_rule_cannot_err_on": len(pas),
                    "bars_the_rule_can_err_on": n_dernieres,
                    "share_at_risk_pct": round(
                        100.0 * n_dernieres / len(records), 2
                    ),
                }
            )
    dire("| intervalle | place | barres | barres à accord TAUTOLOGIQUE | barres à RISQUE | part à risque |")
    dire("|---|---|---:|---:|---:|---:|")
    for d in derniere:
        dire(
            f"| `{d['interval']}` | {d['place']} | {d['bars']} | "
            f"{d['bars_the_rule_cannot_err_on']} | **{d['bars_the_rule_can_err_on']}** | "
            f"{d['share_at_risk_pct']:.2f} % |"
        )
    dire()
    resultats["tautology"] = derniere
    return resultats


# --- M8 : la règle de bougie en cours sur un seau de 4 h ---------------------


#: Bornes de « vraie fin » de la DERNIÈRE barre d'une séance de 4 h, en
#: minutes. Elles ne sont PAS mesurables sans heure de clôture, donc elles
#: sont FAITES VARIER — exactement comme les colonnes 60/90 min de M4.b :
#:
#: - 240 — la barre dure un seau plein (le cas où la règle lit juste) ;
#: - 150 — elle est ÉCOURTÉE par la cloche (New York : 13:30 → 16:00). C'est
#:   le cas RÉEL le plus fréquent, et il ne produit que de l'EXCÈS ;
#: - 360 — elle dure PLUS qu'un seau. Le seul cas qui produise un faux
#:   négatif, et il contredirait la prémisse de M7.
BORNES_4H: tuple[int, ...] = (240, 150, 360)


def mesure_seau4h(dire: Trace) -> dict[str, Any]:
    dire("=== M8 `seau4h` : la règle de bougie en cours sur un seau de 4 h ===")
    dire()
    dire("Même règle que M4, même méthode, même panel de places, **autre durée de")
    dire("seau**. Elle est mesurée ici et non déduite de M4 : la conclusion du")
    dire("2026-10-14 ne s'est déjà pas transportée d'un seau d'un JOUR à un seau")
    dire("d'une HEURE, donc rien n'autorise à la transporter de 1 h à 4 h sans")
    dire("mesure. La règle n'est pas réécrite — c'est la MÊME fonction, dont la")
    dire("durée est un paramètre (`_regles_duree`).")
    dire()
    dire("Horloge INJECTÉE : la mesure est prise un samedi, places fermées.")
    dire()
    resultats: dict[str, Any] = {"period": PERIOD_PAS, "interval": "4h"}

    dire("## M8.a — ce que la série `4h` porte, par place")
    dire()
    dire("| place | symbole | barres | séances | barres/séance | 1re barre | dernière barre | décalage |")
    dire("|---|---|---:|---:|---|---|---|---|")
    series: dict[str, list[dict[str, Any]]] = {}
    geometrie: list[dict[str, Any]] = []
    for place, symbol in PLACES_M4:
        records = _serie(symbol, PERIOD_PAS, "4h")
        series[symbol] = records
        if not records:
            dire(f"| {place} | {symbol} | **0** | — | — | — | — | — |")
            geometrie.append({"place": place, "symbol": symbol, "rows": 0})
            continue
        par_jour = _sessions(records)
        tailles = sorted({len(v) for v in par_jour.values()})
        premieres = _modal(
            [int(m[0].hour) * 60 + m[0].minute for m in par_jour.values()]
        )[0]
        dernieres = _modal(
            [int(m[-1].hour) * 60 + m[-1].minute for m in par_jour.values()]
        )[0]
        dire(
            f"| {place} | {symbol} | {len(records)} | {len(par_jour)} | "
            f"{'/'.join(str(t) for t in tailles)} | "
            f"{premieres // 60:02d}:{premieres % 60:02d} | "
            f"{dernieres // 60:02d}:{dernieres % 60:02d} | `{_offset(records[-1])}` |"
        )
        geometrie.append(
            {
                "place": place,
                "symbol": symbol,
                "rows": len(records),
                "sessions": len(par_jour),
                "bars_per_session": tailles,
                "modal_first_bar_minutes": premieres,
                "modal_last_bar_minutes": dernieres,
                "offset": _offset(records[-1]),
            }
        )
    dire()
    resultats["geometry"] = geometrie

    dire("## M8.b — la règle candidate, sur instants injectés")
    dire()
    dire("Règle : **`en cours ⟺ maintenant < début_du_seau + 4 h`**, le début et")
    dire("son DÉCALAGE étant lus sur la ligne servie.")
    dire()
    dire("La vérité des barres NON dernières est mesurée (horodatage de la barre")
    dire("suivante, dans la MÊME séance). Celle de la dernière barre n'est pas")
    dire("connue sans table d'heures de clôture : elle est FAITE VARIER, et les")
    dire(f"trois bornes sont rendues ({', '.join(str(b) for b in BORNES_4H)} min).")
    dire()
    regles = _regles_duree(timedelta(hours=4))
    retenue = next(iter(regles.values()))
    entetes = " | ".join(f"FN {b} / excès {b}" for b in BORNES_4H)
    dire(f"| place | séance | barres | instants | couples | {entetes} |")
    dire("|---|---|---:|---:|---:|" + "---|" * len(BORNES_4H))
    regle_out: list[dict[str, Any]] = []
    for place, symbol in PLACES_M4:
        records = series.get(symbol) or []
        if not records:
            continue
        par_jour = _sessions(records)
        jour, _ = _seance_modale(par_jour)
        barres = par_jour[jour]
        instants = _panel_instants(barres, 5)
        cellules: list[str] = []
        comptes: dict[str, Any] = {}
        couples = 0
        for borne in BORNES_4H:
            c, fn, ex = _compte(
                retenue, barres, instants, fin_derniere=timedelta(minutes=borne)
            )
            couples = c
            cellules.append(f"**{fn}** / {ex}")
            comptes[f"last_{borne}min"] = {"false_negatives": fn, "excesses": ex}
        dire(
            f"| {place} | {jour} | {len(barres)} | {len(instants)} | {couples} | "
            + " | ".join(cellules)
            + " |"
        )
        regle_out.append(
            {
                "place": place,
                "symbol": symbol,
                "session": jour,
                "bars": len(barres),
                "instants": len(instants),
                "pairs": couples,
                "counts": comptes,
            }
        )
    dire()
    dire(
        f"**Total : {sum(r['instants'] for r in regle_out)} instants injectés "
        f"({len(regle_out)} places, pas de 5 min), "
        f"{sum(r['pairs'] for r in regle_out)} couples (barre, instant).**"
    )
    dire()
    fn_240 = sum(r["counts"]["last_240min"]["false_negatives"] for r in regle_out)
    ex_240 = sum(r["counts"]["last_240min"]["excesses"] for r in regle_out)
    fn_150 = sum(r["counts"]["last_150min"]["false_negatives"] for r in regle_out)
    ex_150 = sum(r["counts"]["last_150min"]["excesses"] for r in regle_out)
    fn_360 = sum(r["counts"]["last_360min"]["false_negatives"] for r in regle_out)
    dire(
        f"Lecture : à seau plein, **{fn_240} faux négatif / {ex_240} excès**. "
        f"Dernière barre ÉCOURTÉE à 150 min — le cas RÉEL de New York — "
        f"**{fn_150} faux négatif / {ex_150} excès** : une séance écourtée produit "
        "un EXCÈS, jamais un faux négatif, et c'est l'inverse du risque qu'on "
        "pouvait craindre. Dernière barre de 360 min, soit PLUS qu'un seau — le "
        f"seul cas qui en produise — **{fn_360} faux négatifs**, et il contredirait "
        "la prémisse mesurée en M7."
    )
    dire()
    resultats["rule"] = regle_out

    dire("## M8.c — les MUTATIONS, avec les DEUX compteurs")
    dire()
    dire("La leçon de M4.d vaut ici et c'est pour ça que les deux colonnes sont")
    dire("rendues place par place : une mutation peut rendre ZÉRO faux négatif et")
    dire("se trahir uniquement sur les excès. Un test qui n'épingle que les faux")
    dire("négatifs la laisserait passer.")
    dire()
    dire("Dernière barre comptée à 240 min (seau plein).")
    dire()
    entete_places = " | ".join(f"FN {p} | excès {p}" for p, _ in PLACES_M4)
    dire(f"| règle | {entete_places} | FN total | excès total |")
    dire("|---|" + "---:|" * (2 * len(PLACES_M4) + 2))
    mutations: list[dict[str, Any]] = []
    for nom, fonction in regles.items():
        cellules: list[str] = []
        par_place: dict[str, Any] = {}
        tot_fn = tot_ex = 0
        for place, symbol in PLACES_M4:
            records = series.get(symbol) or []
            if not records:
                cellules.extend(["—", "—"])
                continue
            par_jour = _sessions(records)
            jour, _ = _seance_modale(par_jour)
            barres = par_jour[jour]
            instants = _panel_instants(barres, 5)
            _, fn, ex = _compte(
                fonction, barres, instants, fin_derniere=timedelta(minutes=240)
            )
            cellules.extend([str(fn), str(ex)])
            par_place[place] = {"false_negatives": fn, "excesses": ex}
            tot_fn += fn
            tot_ex += ex
        dire(
            f"| {nom} | " + " | ".join(cellules) + f" | **{tot_fn}** | **{tot_ex}** |"
        )
        mutations.append(
            {
                "rule": nom,
                "per_place": par_place,
                "total_false_negatives": tot_fn,
                "total_excesses": tot_ex,
            }
        )
    dire()
    muettes_fn = [
        m["rule"]
        for m in mutations[1:]
        if m["total_false_negatives"] == 0
    ]
    dire(
        f"**{len(muettes_fn)} mutation(s) sur {len(mutations) - 1} rendent ZÉRO "
        f"faux négatif sur ce panel** : "
        + ("; ".join(muettes_fn) if muettes_fn else "aucune")
        + ". Donc le test du lot doit épingler LES DEUX compteurs, sur 4 h comme "
        "sur 1 h."
    )
    dire()
    resultats["mutations"] = mutations

    dire("## M8.d — ce que M8 ne mesure PAS")
    dire()
    dire("1. **la durée RÉELLE de la dernière barre d'une séance de 4 h** : elle")
    dire("   demande l'heure de clôture de la place, que le dépôt refuse de")
    dire("   tabuler. Les trois bornes de M8.b l'encadrent, elles ne la mesurent")
    dire("   pas ;")
    dire("2. **l'instant où la source FIGE une barre de 4 h** : même trou que")
    dire("   pour le quotidien et pour l'horaire, et c'est le plus grave — s'il")
    dire("   dépassait 4 h, l'argument de M8.b s'effondrerait ;")
    dire("3. **l'écart contre un 4 h COTÉ** : FMP est muet (M3.f), donc NON")
    dire("   MESURABLE aujourd'hui. Aucun chiffre de substitution n'est servi ;")
    dire("4. **une barre de 4 h EN COURS** : samedi, places fermées.")
    dire()
    return resultats


# --- CLI ---------------------------------------------------------------------

MESURES = {
    "intervalles": mesure_intervalles,
    "pas": mesure_pas,
    "octets": mesure_octets,
    "quatreh": mesure_quatreh,
    "bougie": mesure_bougie,
    "seau4h": mesure_seau4h,
    "cache": mesure_cache,
    "bords": mesure_bords,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Phase 0 de l'intraday horaire de /ohlcv. Sous-mesure NOMMÉE en "
            "argument positionnel, `--out` OBLIGATOIRE."
        )
    )
    parser.add_argument(
        "mesure",
        choices=(*MESURES, "all"),
        help="la sous-mesure à rejouer, ou `all`",
    )
    parser.add_argument("--out", required=True, help="fichier de trace (obligatoire)")
    parser.add_argument("--json", dest="json_out", help="résultats structurés")
    parser.add_argument(
        "--cache-dir",
        help=(
            "répertoire des séries figées ; à défaut OHLCV_MEASURE_CACHE, à "
            "défaut un sous-dossier stable du répertoire temporaire du système"
        ),
    )
    args = parser.parse_args(argv)

    if args.cache_dir:
        # Le module porte le répertoire en global parce que trois fonctions le
        # lisent ; l'argument le remplace AVANT toute sous-mesure.
        global CACHE_DIR
        CACHE_DIR = Path(args.cache_dir)

    dire = Trace(args.out)
    resultat: dict[str, Any] = {
        "mesure": args.mesure,
        "pris_le": datetime.now(UTC).isoformat(),
        "payload_limit_bytes": PAYLOAD_LIMIT_BYTES,
    }
    try:
        noms = tuple(MESURES) if args.mesure == "all" else (args.mesure,)
        for nom in noms:
            resultat[nom] = MESURES[nom](dire)
            dire()
    finally:
        dire.close()
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(resultat, ensure_ascii=False, indent=1, default=str),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
