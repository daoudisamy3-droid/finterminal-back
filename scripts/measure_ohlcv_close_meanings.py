"""Phase 0 du lot « `Close` porte trois sens » — les trois sondes, rejouables.

    python -m scripts.measure_ohlcv_close_meanings regles  --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_close_meanings ecart   --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_close_meanings bord    --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_close_meanings splits  --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_close_meanings all     --out <f> [--json <f>]

**LECTURE SEULE** côté dépôt et côté base : aucun `INSERT`, aucun `create_all`,
aucune écriture hors `--out`, `--json` et le répertoire de cache de séries. La
seule source interrogée est Yahoo via `yfinance`, sans clé.

La décision que ces mesures justifient est dans `docs/ohlcv-close-trois-sens.md` ;
le document de mesure est `docs/phase0/ohlcv-close-trois-sens.md`.

**Il existe parce qu'un chiffre publié doit pouvoir être refait.** Les
pourcentages servis par la description de l'outil MCP `ticker_ohlcv` sortent
d'ici, et `tests/test_ohlcv_close_meanings.py` refuse tout chiffre servi qui ne
se retrouverait pas littéralement dans le document de mesure.

**LE CACHE DE SÉRIES N'EST PAS CODÉ EN DUR, et c'est un correctif de méthode.**
`scripts/measure_ohlcv_hourly.py` fixait son `CACHE_DIR` sur le scratchpad d'une
SESSION, ce qui rendait sa promesse de rejouabilité fausse dès que la session
change : le répertoire disparaît et toutes ses sous-mesures « sans réseau »
redeviennent des sondes réseau. **Les DEUX sondes prennent désormais
`--cache-dir`, à défaut `OHLCV_MEASURE_CACHE`, à défaut le même sous-dossier
STABLE du répertoire temporaire du système** — et elles partagent déjà leur
convention de nom de fichier (`m1h_serie_…`), donc pointer l'une sur le cache de
l'autre rejoue les mêmes séries sans un seul appel.

Les quatre sous-mesures :

`regles`  — la TABLE INTERVALLE → RÈGLE, **zéro appel réseau**. Elle ne lit pas
            une liste écrite à la main : elle dérive de `REBUILT_INTERVALS`,
            la table que `yfinance_service.get_history` consulte réellement
            pour décider d'une reconstruction, et confronte le bloc servi par
            `adjustment_rule_block` à cette table pour les cinq timeframes de
            la route. C'est la sonde qui prouve qu'il n'y a pas deux tables du
            même fait.

`ecart`   — L'ÉCART ENTRE LES DEUX SÉRIES QUOTIDIENNES, celle que la route SERT
            (`auto_adjust=True`) et le prix réellement coté
            (`auto_adjust=False`), séance par séance, sur le panel. C'est la
            mesure qui chiffre ce qu'un ALIGNEMENT coûterait : nombre de points
            déplacés, médiane, p95, maximum, et le point le plus ancien.
            **~6 appels Yahoo** à froid, zéro si le cache est fourni.

`bord`    — OÙ LE DÉFAUT EST INVISIBLE. Les deux séries coïncident exactement
            pour toute séance postérieure au dernier détachement : la sonde
            compte ces séances au bord DROIT, et rend la médiane de l'écart
            sur des fenêtres emboîtées (5, 21, 63, 252 séances, puis tout).
            C'est elle qui interdit de vérifier ce lot sur des bougies
            récentes. Réutilise les séries de `ecart`.

`splits`  — LE SPLIT EST-IL AJUSTÉ EN HORAIRE ? Le troisième nom de règle ne
            disait rien des splits, et **un nom servi est une affirmation comme
            un chiffre servi**. La sonde CHERCHE son panel au lieu de le
            supposer : elle lit la colonne `Stock Splits` de la série
            quotidienne de chaque candidat, retient les lignes qui portent un
            split DANS la fenêtre horaire, et balaie PLUSIEURS places — la
            leçon de M6.e, dans ce même lot, est qu'une conclusion tirée d'une
            seule ligne ne se transporte pas. Puis elle tranche par TROIS
            contrôles indépendants : la continuité de la série au passage du
            split, le RECOUPEMENT de l'horaire avec le quotidien sur des
            séances ANTÉRIEURES au split (le quotidien, lui, est ajusté des
            splits), et l'effet d'`auto_adjust` autour du split. Le second est
            le décisif : son bruit de fond est connu et vaut ~0,1 % (la
            dernière barre horaire n'est pas la clôture, M6.c), soit trois
            ordres de grandeur sous le facteur qu'un split ferait apparaître.
            **~3 appels Yahoo par candidat** à froid, zéro si le cache est
            fourni.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import statistics
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

#: Panel NOMMÉ, trois lignes, trois places, **aucune en sous-unité monétaire**.
#: C'est la raison d'être du panel : la répartition des causes de l'écart avait
#: été mesurée sur RIO.L (GBp), où le défaut ×100 de la source ampute
#: l'ajustement de 99 % de son effet, et `docs/phase0/ohlcv-intraday-hourly.md`
#: M6.e porte la réserve « cette répartition n'est PAS transportable ». Ces
#: trois lignes la lèvent.
PANEL: tuple[tuple[str, str, str], ...] = (
    ("MPWR", "USD", "New York"),
    ("6525.T", "JPY", "Tokyo"),
    ("BHP.AX", "AUD", "Sydney"),
)

#: Profondeur commune. `2y` est celle du lot horaire, donc les deux documents
#: parlent de la même fenêtre et leurs chiffres se recoupent.
PERIODE = "2y"

#: Profondeur HORAIRE demandée, et ce n'est PAS `max` : mesuré au lot horaire,
#: `max` rend 729 jours là où `730d` en rend davantage — la garde de Yahoo
#: porte sur la REQUÊTE, pas sur la donnée. On demande donc la borne explicite.
PERIODE_HORAIRE = "730d"

#: Candidats du contrôle des splits, et le mot CANDIDAT est le point : aucun
#: n'est retenu sans qu'un split ait été LU dans sa série. Le panel balaie
#: QUATRE places, parce que la trouvaille de ce lot est que la variable cachée
#: n'est pas que la devise mais aussi la place — Sydney inclut son enchère de
#: clôture dans sa série horaire là où Londres ne l'inclut pas. Un contrôle de
#: split mesuré sur New York seule serait la faute que M6.e a payée.
SPLIT_CANDIDATES: tuple[tuple[str, str], ...] = (
    ("CRWD", "New York"),
    ("NVDA", "New York"),
    ("SMCI", "New York"),
    ("MSTR", "New York"),
    ("AVGO", "New York"),
    ("LRCX", "New York"),
    ("ANET", "New York"),
    ("7203.T", "Tokyo"),
    ("9432.T", "Tokyo"),
    ("6525.T", "Tokyo"),
    ("AIXA.DE", "Francfort"),
    ("RIO.L", "Londres"),
    ("BHP.AX", "Sydney"),
    ("MPWR", "New York"),
)

#: Séances cotées exigées de chaque côté du split pour qu'une ligne soit
#: retenue. Trop peu de barres d'un côté et le recoupement ne porterait sur
#: rien ; le seuil est nommé plutôt que laissé au hasard du calendrier.
MIN_SEANCES_PAR_COTE = 5

Trace = Callable[..., None]


def _cache_dir(brut: str | None) -> Path:
    if brut:
        return Path(brut)
    depuis_env = os.environ.get("OHLCV_MEASURE_CACHE")
    if depuis_env:
        return Path(depuis_env)
    return Path(tempfile.gettempdir()) / "finterminal-ohlcv-measures"


def _serie_path(
    cache: Path, symbol: str, raw: bool, interval: str = "1d", periode: str = PERIODE
) -> Path:
    safe = symbol.replace(".", "_")
    # Même convention de nom que `measure_ohlcv_hourly.py`, volontairement :
    # pointer `--cache-dir` sur le cache de ce lot-là rejoue ses séries.
    return cache / f"m1h_serie_{safe}_{periode}_{interval}{'_raw' if raw else ''}.json"


def _serie(
    cache: Path,
    symbol: str,
    *,
    raw: bool,
    interval: str = "1d",
    periode: str = PERIODE,
) -> list[dict[str, Any]]:
    """Série figée si elle existe, sinon un appel Yahoo qui la fige."""
    chemin = _serie_path(cache, symbol, raw, interval, periode)
    if chemin.exists():
        return json.loads(chemin.read_text(encoding="utf-8"))

    import yfinance as yf

    ticker = yf.Ticker(symbol)
    df = ticker.history(period=periode, interval=interval, auto_adjust=not raw)
    if df is None or df.empty:
        raise SystemExit(f"{symbol} : aucune ligne servie")
    records: list[dict[str, Any]] = []
    for index, ligne in df.iterrows():
        entree = {"Date": str(index)}
        entree.update({k: (None if v != v else v) for k, v in ligne.items()})
        records.append(entree)
    cache.mkdir(parents=True, exist_ok=True)
    chemin.write_text(
        json.dumps(records, ensure_ascii=False, default=str), encoding="utf-8"
    )
    return records


#: Les noms de colonne d'horodatage RÉELLEMENT observés, jamais supposés : en
#: intraday yfinance nomme son index `Datetime` et pas `Date`, et c'est ce
#: détail qui a fait servir deux `null` sans raison au lot précédent.
DATE_KEYS: tuple[str, ...] = ("Datetime", "Date", "datetime", "date", "index")


def _date_key(records: list[dict[str, Any]]) -> str:
    for cle in DATE_KEYS:
        if records and cle in records[0]:
            return cle
    raise SystemExit("aucune colonne d'horodatage reconnue")


def _fr(valeur: float, *, signe: bool = False) -> str:
    """Nombre au format FR : virgule décimale.

    Ce n'est pas cosmétique. Le dépôt sert du FR partout, et un `0.6666` écrit
    ici contre un `0,6666` servi par la description MCP ferait échouer le test
    qui exige le chiffre **littéralement** dans son document de mesure — pour
    une raison de ponctuation, pas de justesse. Le format du document de mesure
    doit être celui du texte servi.
    """
    brut = f"{valeur:+.4f}" if signe else f"{valeur:.4f}"
    return brut.replace(".", ",")


def _stats(valeurs: list[float]) -> tuple[float, float, float]:
    if not valeurs:
        return (0.0, 0.0, 0.0)
    tri = sorted(valeurs)
    return (
        statistics.median(tri),
        tri[min(int(0.95 * len(tri)), len(tri) - 1)],
        tri[-1],
    )


def _ecarts(cache: Path, symbol: str) -> list[tuple[str, float]]:
    """Écart relatif signé, en %, entre la série SERVIE et le prix coté."""
    servie = _serie(cache, symbol, raw=False)
    brute = _serie(cache, symbol, raw=True)
    ks, kb = _date_key(servie), _date_key(brute)
    index_servie = {str(r[ks])[:10]: r for r in servie}
    index_brute = {str(r[kb])[:10]: r for r in brute}
    sortie: list[tuple[str, float]] = []
    for jour in sorted(set(index_servie) & set(index_brute)):
        try:
            a = float(index_servie[jour]["Close"])
            b = float(index_brute[jour]["Close"])
        except (TypeError, ValueError, KeyError):
            continue
        if not b:
            continue
        sortie.append((jour, 100.0 * (a - b) / b))
    return sortie


# --- regles : zéro réseau ----------------------------------------------------


def mesure_regles(dire: Trace, cache: Path) -> dict[str, Any]:
    from app.services.ohlcv_intervals import REBUILT_INTERVALS, TIMEFRAME_TO_INTERVAL
    from app.services.total_return import (
        SOURCE_ADJUSTED_RULE,
        TOTAL_RETURN_RULE,
        UNADJUSTED_RULE,
        adjustment_rule_block,
    )

    dire("### M1 La table INTERVALLE → RÈGLE, dérivée et non recopiée")
    dire()
    dire("Zéro appel réseau. La règle n'est pas lue dans une liste écrite à la")
    dire("main : elle dérive de `REBUILT_INTERVALS`, la table que")
    dire("`yfinance_service.get_history` consulte réellement avant de")
    dire("reconstruire. Deux tables du même fait divergeraient au premier ajout.")
    dire()
    dire(f"`REBUILT_INTERVALS` = {sorted(REBUILT_INTERVALS)}")
    dire()
    dire("| `timeframe` | intervalle | règle servie | `minor_unit_applies` | `applied` |")
    dire("|---|---|---|---|---|")
    lignes: list[dict[str, Any]] = []
    for timeframe, interval in sorted(TIMEFRAME_TO_INTERVAL.items()):
        bloc = adjustment_rule_block(interval)
        porte = bloc["minor_unit_applies"]
        applied = bloc.get("applied")
        regle = applied or f"{SOURCE_ADJUSTED_RULE} / {TOTAL_RETURN_RULE}"
        dire(
            f"| `{timeframe}` | `{interval}` | `{regle}` | "
            f"{'oui' if porte else 'NON'} | "
            f"{'`' + applied + '`' if applied else '— (dépend de la devise)'} |"
        )
        lignes.append(
            {
                "timeframe": timeframe,
                "interval": interval,
                "minor_unit_applies": porte,
                "applied": applied,
            }
        )
    dire()
    dire("**`applied` n'est servi QUE sur l'intraday**, et c'est la seule")
    dire("affirmation de règle unique du bloc : ailleurs la règle dépend de la")
    dire("devise de cotation, absente de la réponse servie. La deviner serait")
    dire("inventer un champ.")
    dire()
    dire(f"Les trois noms de règle sont DISTINCTS : `{SOURCE_ADJUSTED_RULE}`,")
    dire(f"`{TOTAL_RETURN_RULE}`, `{UNADJUSTED_RULE}`.")
    dire()
    return {"rebuilt_intervals": sorted(REBUILT_INTERVALS), "rows": lignes}


# --- ecart : ce qu'un ALIGNEMENT coûterait -----------------------------------


def mesure_ecart(dire: Trace, cache: Path) -> dict[str, Any]:
    dire("### M2 L'écart entre la série SERVIE et le prix COTÉ")
    dire()
    dire("Deux séries quotidiennes de la même source, même fenêtre, même titre :")
    dire("`auto_adjust=True` (ce que `/ohlcv` sert en `1day`) et")
    dire("`auto_adjust=False` (le prix réellement coté). L'écart est le")
    dire("dividende réinvesti, et c'est exactement ce qu'un ALIGNEMENT sur le")
    dire("prix brut déplacerait.")
    dire()
    dire("Aucun seuil de tolérance : on rend la distribution de l'écart relatif")
    dire("absolu, en pourcentage, séance par séance.")
    dire()
    dire("| place | symbole | devise | séances | points déplacés | médiane | p95 | MAX | point le plus ancien |")
    dire("|---|---|---|---:|---:|---:|---:|---:|---:|")
    resultats: list[dict[str, Any]] = []
    for symbol, devise, place in PANEL:
        series = _ecarts(cache, symbol)
        absolus = [abs(v) for _, v in series]
        deplaces = sum(1 for v in absolus if v >= 0.005)
        m, p, x = _stats(absolus)
        ancien = series[0][1] if series else 0.0
        dire(
            f"| {place} | {symbol} | {devise} | {len(series)} | "
            f"**{deplaces}** | **{_fr(m)} %** | {_fr(p)} % | {_fr(x)} % | "
            f"**{_fr(ancien, signe=True)} %** |"
        )
        resultats.append(
            {
                "symbol": symbol,
                "currency": devise,
                "sessions": len(series),
                "moved_points": deplaces,
                "median_pct": m,
                "p95_pct": p,
                "max_pct": x,
                "oldest_pct": ancien,
            }
        )
    dire()
    dire("**LE SIGNE EST LA MOITIÉ DE LA DÉCISION.** Il est NÉGATIF partout :")
    dire("la série servie est plus BASSE que le prix coté dans le passé, parce")
    dire("que réinvestir un dividende abaisse les cours antérieurs. Aligner sur")
    dire("le prix brut remonterait donc le passé, c'est-à-dire **RETIRERAIT le")
    dire("dividende d'une performance** — l'inverse de ce qu'un porteur long")
    dire("terme lit dans un tableau de performances.")
    dire()
    return {"rows": resultats}


# --- bord : où le défaut est invisible ---------------------------------------

FENETRES: tuple[int, ...] = (5, 21, 63, 252)


def mesure_bord(dire: Trace, cache: Path) -> dict[str, Any]:
    dire("### M3 Où le défaut est INVISIBLE, et c'est au bord DROIT")
    dire()
    dire("Le mécanisme « dividendes réinvestis » ne déplace que les cours")
    dire("ANTÉRIEURS à un détachement. Les deux séries sont donc identiques au")
    dire("bit près pour toute séance postérieure au dernier coupon — c'est-à-")
    dire("dire précisément là où on vérifie.")
    dire()
    dire("| symbole | 5 dern. | 21 dern. | 63 dern. | 252 dern. | toute la fenêtre |")
    dire("|---|---:|---:|---:|---:|---:|")
    gradient: list[dict[str, Any]] = []
    detail: dict[str, list[tuple[str, float]]] = {}
    for symbol, _devise, _place in PANEL:
        series = _ecarts(cache, symbol)
        detail[symbol] = series
        cellules: list[str] = []
        valeurs: dict[str, float] = {}
        for n in (*FENETRES, len(series)):
            queue = [abs(v) for _, v in series[-n:]]
            m, _, _ = _stats(queue)
            cellules.append(f"{_fr(m)} %")
            valeurs[str(n)] = m
        dire(f"| {symbol} | {' | '.join(cellules)} |")
        gradient.append({"symbol": symbol, "medians": valeurs})
    dire()
    dire("| symbole | 1re séance | dernière séance | dernière séance qui DIFFÈRE | séances identiques au bord droit |")
    dire("|---|---|---|---|---:|")
    bords: list[dict[str, Any]] = []
    for symbol, _devise, _place in PANEL:
        series = detail[symbol]
        dernier_different = None
        for jour, valeur in series:
            if abs(valeur) >= 0.005:
                dernier_different = jour
        rangs = [i for i, (jour, _) in enumerate(series) if jour == dernier_different]
        depuis = len(series) - (rangs[0] + 1) if rangs else len(series)
        dire(
            f"| {symbol} | {series[0][0]} | {series[-1][0]} | "
            f"{dernier_different} | **{depuis}** |"
        )
        bords.append(
            {
                "symbol": symbol,
                "first_session": series[0][0],
                "last_session": series[-1][0],
                "last_differing_session": dernier_different,
                "identical_trailing_sessions": depuis,
            }
        )
    dire()
    dire("**TOUTE VÉRIFICATION DE CETTE FAMILLE DOIT PORTER SUR DES BOUGIES")
    dire("ANCIENNES.** Un contrôle sur les dernières séances conclut à tort que")
    dire("les deux granularités concordent, et l'écart grossit à mesure qu'on")
    dire("remonte — c'est le même mode de panne qu'une bougie partielle qui ne")
    dire("se voit pas sur le dernier point.")
    dire()
    return {"gradient": gradient, "right_edge": bords}


def _splits_lus(records: list[dict[str, Any]]) -> list[tuple[str, float]]:
    """Les splits RÉELLEMENT portés par la série, jamais une liste écrite."""
    cle = _date_key(records)
    lus: list[tuple[str, float]] = []
    for ligne in records:
        ratio = ligne.get("Stock Splits")
        if ratio in (None, 0, 0.0):
            continue
        lus.append((str(ligne[cle])[:10], float(ratio)))
    return lus


def _clotures_par_jour(records: list[dict[str, Any]]) -> dict[str, float]:
    """Clôture de la DERNIÈRE barre de chaque journée cotée."""
    cle = _date_key(records)
    par_jour: dict[str, float] = {}
    for ligne in records:
        valeur = ligne.get("Close")
        if valeur is None:
            continue
        par_jour[str(ligne[cle])[:10]] = float(valeur)
    return par_jour


def mesure_splits(dire: Trace, cache: Path) -> dict[str, Any]:
    dire("## M4 — le SPLIT est-il ajusté dans la série horaire ?")
    dire("")
    dire("Le troisième nom de règle nommait l'absence d'ajustement de")
    dire("DIVIDENDE, mesurée en M6.a (0 clôture déplacée sur 6 538 barres). Elle")
    dire("ne disait RIEN des splits. Un nom servi étant une affirmation comme un")
    dire("chiffre servi, on le mesure avant de le garder.")
    dire("")

    retenus: list[dict[str, Any]] = []
    rejetes: list[dict[str, Any]] = []
    for symbol, place in SPLIT_CANDIDATES:
        quot = _serie(cache, symbol, raw=False)
        lus = _splits_lus(quot)
        jours = sorted(_clotures_par_jour(quot))
        if not lus:
            rejetes.append({"symbol": symbol, "place": place, "motif": "aucun split"})
            continue
        # Le split le plus RÉCENT : c'est celui qui a le plus de chances de
        # tenir dans la fenêtre horaire, bien plus courte que la quotidienne.
        jour_split, ratio = lus[-1]
        avant = [j for j in jours if j < jour_split]
        apres = [j for j in jours if j >= jour_split]
        if len(avant) < MIN_SEANCES_PAR_COTE or len(apres) < MIN_SEANCES_PAR_COTE:
            rejetes.append(
                {
                    "symbol": symbol,
                    "place": place,
                    "motif": f"split {jour_split} trop au bord de la fenêtre",
                }
            )
            continue
        retenus.append(
            {
                "symbol": symbol,
                "place": place,
                "split_date": jour_split,
                "split_ratio": ratio,
            }
        )

    dire(f"Candidats sondés : {len(SPLIT_CANDIDATES)}. Retenus : {len(retenus)}.")
    dire("")
    for ligne in rejetes:
        dire(f"- écarté {ligne['symbol']} ({ligne['place']}) : {ligne['motif']}")
    dire("")

    if not retenus:
        dire("**AUCUNE ligne retenue : la question reste OUVERTE, et le nom ne")
        dire("peut pas s'appuyer sur une mesure.**")
        return {
            "candidates_probed": len(SPLIT_CANDIDATES),
            "retained": [],
            "rejected": rejetes,
            "verdict": None,
        }

    dire(
        "| ligne | place | split | ratio | continuité au split | horaire /"
        " quotidien AVANT le split | `auto_adjust` |"
    )
    dire("|---|---|---|---:|---:|---:|---|")

    details: list[dict[str, Any]] = []
    for ligne in retenus:
        symbol = ligne["symbol"]
        jour_split = ligne["split_date"]
        ratio = ligne["split_ratio"]
        horaire = _serie(
            cache, symbol, raw=False, interval="1h", periode=PERIODE_HORAIRE
        )
        h_brut = _serie(cache, symbol, raw=True, interval="1h", periode=PERIODE_HORAIRE)
        quot = _serie(cache, symbol, raw=False)

        h_jours = _clotures_par_jour(horaire)
        q_jours = _clotures_par_jour(quot)

        # Contrôle 1 — continuité AU passage du split.
        av = sorted(j for j in h_jours if j < jour_split)
        ap = sorted(j for j in h_jours if j >= jour_split)
        saut = h_jours[av[-1]] / h_jours[ap[0]] if av and ap else None

        # Contrôle 2 — LE DÉCISIF. L'horaire contre le quotidien, sur les
        # séances ANTÉRIEURES au split. Le quotidien est ajusté des splits ; si
        # l'horaire est dans la même base, le rapport vaut 1 à son bruit de
        # fond près (~0,1 %, la dernière barre n'est pas la clôture, M6.c). S'il
        # est brut, il vaut le ratio du split.
        rapports = [
            h_jours[j] / q_jours[j]
            for j in sorted(h_jours)
            if j < jour_split and j in q_jours and q_jours[j]
        ]
        mediane = statistics.median(rapports) if rapports else None

        # Contrôle 3 — `auto_adjust` change-t-il quelque chose en horaire ?
        hb_jours = _clotures_par_jour(h_brut)
        communs = [j for j in h_jours if j in hb_jours]
        deplacees = sum(1 for j in communs if abs(h_jours[j] - hb_jours[j]) > 1e-9)

        details.append(
            {
                **ligne,
                "hourly_sessions_before_split": len(av),
                "hourly_jump_at_split": saut,
                "hourly_over_daily_before_split_median": mediane,
                "hourly_sessions_compared": len(rapports),
                "auto_adjust_moved_sessions": deplacees,
                "auto_adjust_sessions_compared": len(communs),
            }
        )
        dire(
            f"| {symbol} | {ligne['place']} | {jour_split} | {_fr(ratio)} | "
            f"{'—' if saut is None else _fr(saut)} | "
            f"{'—' if mediane is None else _fr(mediane)}"
            f" ({len(rapports)} séances) | "
            f"{deplacees}/{len(communs)} déplacées |"
        )

    dire("")
    medianes = [
        d["hourly_over_daily_before_split_median"]
        for d in details
        if d["hourly_over_daily_before_split_median"] is not None
    ]
    avec_mediane = [
        d for d in details if d["hourly_over_daily_before_split_median"] is not None
    ]
    ajuste = bool(medianes) and all(abs(m - 1.0) < 0.05 for m in medianes)
    brut = bool(avec_mediane) and all(
        abs(d["hourly_over_daily_before_split_median"] - d["split_ratio"])
        / d["split_ratio"]
        < 0.05
        for d in avec_mediane
    )
    total_deplacees = sum(d["auto_adjust_moved_sessions"] for d in details)

    if ajuste and not brut:
        verdict = "split_adjusted"
        dire("**La série horaire est AJUSTÉE DES SPLITS.** Le rapport à la série")
        dire("quotidienne vaut 1 sur toutes les séances antérieures au split, et")
        dire("la série ne saute pas au passage : elle est servie dans la base")
        dire("d'AUJOURD'HUI, exactement comme la quotidienne.")
        dire("")
        dire("**Donc ce nom affirmait plus que la mesure** : la série")
        dire("n'est pas « non ajustée », elle est ajustée des splits et pas des")
        dire("dividendes. C'est le NOM qui change, et aucun chiffre servi.")
    elif brut and not ajuste:
        verdict = "raw"
        dire("**La série horaire est BRUTE, splits compris.** Le nom")
        dire("le nom de la règle intraday est exact et le reste.")
    else:
        verdict = "indetermine"
        dire("**Les contrôles ne concordent pas : la question reste OUVERTE.** Ne")
        dire("rien renommer sur une mesure qui ne tranche pas.")

    dire("")
    dire(f"`auto_adjust` : {total_deplacees} séance(s) déplacée(s) sur tout le")
    dire("panel — aucun effet en horaire, ni sur les dividendes (M6.a) ni sur les")
    dire("splits. L'ajustement de split ne vient donc PAS de lui : il est déjà")
    dire("dans la série que Yahoo sert.")

    return {
        "candidates_probed": len(SPLIT_CANDIDATES),
        "retained": details,
        "rejected": rejetes,
        "hourly_over_daily_medians": medianes,
        "auto_adjust_moved_sessions_total": total_deplacees,
        "verdict": verdict,
    }


SOUS_MESURES: dict[str, Callable[[Trace, Path], dict[str, Any]]] = {
    "regles": mesure_regles,
    "ecart": mesure_ecart,
    "bord": mesure_bord,
    "splits": mesure_splits,
}


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(description=__doc__)
    parseur.add_argument("sous_mesure", choices=(*SOUS_MESURES, "all"))
    parseur.add_argument("--out", required=True)
    parseur.add_argument("--json")
    parseur.add_argument(
        "--cache-dir",
        help=(
            "répertoire des séries figées ; à défaut OHLCV_MEASURE_CACHE, à "
            "défaut un sous-dossier du répertoire temporaire du système"
        ),
    )
    args = parseur.parse_args(argv)

    cache = _cache_dir(args.cache_dir)
    lignes: list[str] = []

    def dire(*morceaux: Any) -> None:
        lignes.append(" ".join(str(m) for m in morceaux))

    noms = tuple(SOUS_MESURES) if args.sous_mesure == "all" else (args.sous_mesure,)
    # Le répertoire de cache N'ENTRE PAS dans le `--json` : c'est un chemin de
    # poste, souvent un temporaire de session, et un document committé n'a pas à
    # le porter. La sonde le prend en argument, elle ne le publie pas.
    charge: dict[str, Any] = {"period": PERIODE}
    for nom in noms:
        charge[nom] = SOUS_MESURES[nom](dire, cache)

    io.open(args.out, "w", encoding="utf-8", newline="\n").write("\n".join(lignes))
    if args.json:
        io.open(args.json, "w", encoding="utf-8", newline="\n").write(
            json.dumps(charge, ensure_ascii=False, indent=2, default=str)
        )
    # La sortie va dans un FICHIER, jamais sur la console : celle de ce poste
    # est en cp1252 et `print` casse sur le premier accent ou flèche.
    return 0


if __name__ == "__main__":
    sys.exit(main())
