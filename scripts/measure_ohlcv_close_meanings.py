"""Phase 0 du lot « `Close` porte trois sens » — les trois sondes, rejouables.

    python -m scripts.measure_ohlcv_close_meanings regles  --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_close_meanings ecart   --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_close_meanings bord    --out <f> [--json <f>]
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
`scripts/measure_ohlcv_hourly.py` fixe son `CACHE_DIR` sur le scratchpad d'une
SESSION (`.../4936cde7-.../scratchpad`), ce qui rend sa promesse de rejouabilité
fausse dès que la session change : le répertoire disparaît et toutes ses
sous-mesures « sans réseau » redeviennent des sondes réseau. Ici le répertoire
se donne par `--cache-dir` ou par `OHLCV_MEASURE_CACHE`, et le défaut est un
sous-dossier stable du répertoire temporaire du système. Pointer l'option sur le
cache d'un lot précédent rejoue les mêmes séries sans un seul appel.

Les trois sous-mesures :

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

Trace = Callable[..., None]


def _cache_dir(brut: str | None) -> Path:
    if brut:
        return Path(brut)
    depuis_env = os.environ.get("OHLCV_MEASURE_CACHE")
    if depuis_env:
        return Path(depuis_env)
    return Path(tempfile.gettempdir()) / "finterminal-ohlcv-measures"


def _serie_path(cache: Path, symbol: str, raw: bool) -> Path:
    safe = symbol.replace(".", "_")
    # Même convention de nom que `measure_ohlcv_hourly.py`, volontairement :
    # pointer `--cache-dir` sur le cache de ce lot-là rejoue ses séries.
    return cache / f"m1h_serie_{safe}_{PERIODE}_1d{'_raw' if raw else ''}.json"


def _serie(cache: Path, symbol: str, *, raw: bool) -> list[dict[str, Any]]:
    """Série figée si elle existe, sinon un appel Yahoo qui la fige."""
    chemin = _serie_path(cache, symbol, raw)
    if chemin.exists():
        return json.loads(chemin.read_text(encoding="utf-8"))

    import yfinance as yf

    ticker = yf.Ticker(symbol)
    df = ticker.history(period=PERIODE, interval="1d", auto_adjust=not raw)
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


SOUS_MESURES: dict[str, Callable[[Trace, Path], dict[str, Any]]] = {
    "regles": mesure_regles,
    "ecart": mesure_ecart,
    "bord": mesure_bord,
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
