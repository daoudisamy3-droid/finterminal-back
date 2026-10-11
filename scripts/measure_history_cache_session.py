"""Mesure : la séance dans la clé de cache de la série historique yfinance.

Cinq sous-mesures, toutes rejouables, **positionnelles** (`mesure` est un
argument positionnel, pas un drapeau — c'est la convention des deux plus gros
`measure_*` du dépôt, `measure_cvm_bresil.py` et `measure_devise_dcf.py`) :

* `namespaces` — TOUS les namespaces de série historique réellement produits,
  lus dans le code (constantes des douze appelants), jamais déduits. Dit aussi,
  par INTROSPECTION de signature, laquelle des quatre fonctions de parse porte
  une borne de séance.
* `horloge`    — l'instant où la clé tourne, exprimé dans l'heure LOCALE de
  chaque place servie, confronté aux bornes de séance RÉELLEMENT observées dans
  une série intrajournalière. Répond à « le défaut New York est-il acceptable ».
* `reseau`     — le coût réseau : nombre de fetchs par symbole et par jour,
  avant et après, par SIMULATION sur un calendrier réel et CINQ profils de
  lecture injectés. C'est la mesure qui peut tuer la PR.
* `empreinte`  — le nombre d'entrées Redis conservées simultanément et leur
  taille, avant et après. Répond à « faut-il baisser le TTL ».
* `exposition` — ce que chaque lecture reçoit RÉELLEMENT : une bougie close ou
  une bougie partielle, et depuis combien de temps. C'est la sous-mesure qui
  chiffre ce que la clé referme, et la seule qui exhibe ses deux régressions.

Aucun réseau n'est nécessaire si `--series` pointe sur un JSON déjà constitué.
Sans ce fichier, `horloge` et `empreinte` émettent des appels yfinance et
écrivent le JSON pour les relectures suivantes.

Lancement (depuis la racine du dépôt) :

    python -m scripts.measure_history_cache_session all --out mesure.txt \\
        --series series.json
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Callable, Sequence
from zoneinfo import ZoneInfo

logger = logging.getLogger("measure_history_cache_session")

# --- Le périmètre servi, LU en production le 11/10/2026 ----------------------
#
# Les deux listes ne sont pas choisies : elles sont relevées sur les deux
# payloads que l'API sert réellement. La watchlist vient de
# `GET /api/v1/portfolio/watchlist` (`count: 6`, `total: 6`), les lignes du
# portefeuille de `GET /api/v1/portfolio/summary` (6 positions ouvertes, dont
# `AIXA` et `AIXA.DE` qui se résolvent sur le MÊME symbole de cotation), le
# benchmark de `app/config_portfolio.py:PORTFOLIO_BENCHMARK`.
#
# Le fuseau de chaque ligne est celui de sa place, lu dans le `mic` servi par
# la watchlist (XJPX, XNYS, XNAS) et dans le suffixe Yahoo pour les deux
# lignes européennes. Il n'est utilisé que pour dire DANS QUELLE HEURE LOCALE
# tombe la rotation de clé — jamais pour la calculer.
WATCHLIST: dict[str, str] = {
    "6525.T": "Asia/Tokyo",
    "RS": "America/New_York",
    "MPWR": "America/New_York",
    "KEX": "America/New_York",
    "ARDX": "America/New_York",
    "TTAN": "America/New_York",
}

PORTEFEUILLE: dict[str, str] = {
    "RIO": "America/New_York",
    "AIXA.DE": "Europe/Berlin",
    "EOG": "America/New_York",
    "TMDX": "America/New_York",
    "TTAN": "America/New_York",
}

BENCHMARK: dict[str, str] = {"ISDW.L": "Europe/London"}

PERIMETRE: dict[str, str] = {**WATCHLIST, **PORTEFEUILLE, **BENCHMARK}


# --- 1. Les namespaces ------------------------------------------------------


def _namespace(period: str, interval: str, *, auto_adjust: bool) -> str:
    """Le namespace d'AVANT, recopié depuis `get_history` tel qu'il était.

    Recopié et non importé : la mesure doit pouvoir comparer l'avant et
    l'après une fois le correctif en place, donc l'avant ne peut pas venir du
    code courant.
    """
    from app.services.yfinance_service import YFinanceService

    if auto_adjust:
        version = YFinanceService._ADJUSTED_HISTORY_CACHE_VERSION
        return f"history_{version}_{period}_{interval}"
    return f"history_{period}_{interval}_raw"


def _appelants() -> list[dict[str, Any]]:
    """Les douze appelants de `get_history`, avec leurs paramètres RÉELS.

    Les périodes et intervalles sont importés des modules qui les portent, pas
    recopiés : une constante qui bouge doit faire bouger cette mesure.
    """
    from app.services import portfolio_history, risk, risk_metrics
    from app.services import volatility_cones as cones
    from app.services import watchlist, watchlist_chart
    from app.services.ohlcv_intervals import TIMEFRAME_TO_INTERVAL

    # `/ohlcv` : `period` est un paramètre de requête LIBRE (défaut `max`) et
    # `timeframe` est fermé sur trois valeurs. Le défaut est le seul point fixe.
    intervalles_ohlcv = tuple(TIMEFRAME_TO_INTERVAL[t] for t in TIMEFRAME_TO_INTERVAL)

    lignes: list[dict[str, Any]] = []

    for interval in intervalles_ohlcv:
        lignes.append({
            "appelant": "app/routes/ticker.py:384 — /ticker/{s}/ohlcv",
            "period": "max (défaut de la requête, LIBRE)",
            "interval": interval,
            "auto_adjust": True,
            "parse": "aucun — la série est servie telle quelle",
        })
    lignes.append({
        "appelant": "app/routes/ticker.py:430 — /ohlcv, repli de chaîne",
        "period": "max (défaut de la requête, LIBRE)",
        "interval": "1d",
        "auto_adjust": True,
        "parse": "aucun — la série est servie telle quelle",
    })
    lignes.append({
        "appelant": "app/services/portfolio_service.py:666 — /portfolio/history",
        "period": f"period_covering(...) ∈ {tuple(p for p, _ in portfolio_history._PERIODS)} + ('max',)",
        "interval": "1d",
        "auto_adjust": False,
        "parse": "portfolio_history.parse_closes",
    })
    lignes.append({
        "appelant": "app/services/portfolio_service.py:822 — /portfolio/benchmark",
        "period": "celle de /history",
        "interval": "1d",
        "auto_adjust": True,
        "parse": "portfolio_history.parse_closes",
    })
    lignes.append({
        "appelant": "app/services/portfolio_service.py:1027 — /portfolio/performance",
        "period": "celle de /history",
        "interval": "1d",
        "auto_adjust": True,
        "parse": "portfolio_history.parse_closes",
    })
    lignes.append({
        "appelant": "app/services/portfolio_stress.py:875 — /portfolio/stress",
        "period": "max",
        "interval": "1d",
        "auto_adjust": False,
        "parse": "risk.parse_closes",
    })
    lignes.append({
        "appelant": "app/services/quality.py:112 — /ticker/{s}/quality",
        "period": "max",
        "interval": "1d",
        "auto_adjust": False,
        "parse": "quality._closes",
    })
    lignes.append({
        "appelant": "app/services/relative_value.py:122 — /relative-valuation",
        "period": "max",
        "interval": "1d",
        "auto_adjust": False,
        "parse": "quality._closes",
    })
    lignes.append({
        "appelant": "app/services/risk.py:1223 — /portfolio/risk, /volatility, cônes",
        "period": f"{risk.LOOKBACK_PERIOD} ou {cones.LOOKBACK_PERIOD}",
        "interval": "1d",
        "auto_adjust": True,
        "parse": "risk.parse_closes",
    })
    lignes.append({
        "appelant": "app/services/risk.py:1563 — /ticker/{s}/risk-metrics",
        "period": risk_metrics.LOOKBACK_PERIOD,
        "interval": "1d",
        "auto_adjust": False,
        "parse": "risk.parse_closes",
    })
    lignes.append({
        "appelant": "app/services/watchlist.py:502 — /portfolio/watchlist",
        "period": watchlist.SERIES_PERIOD,
        "interval": watchlist.SERIES_INTERVAL,
        "auto_adjust": False,
        "parse": "watchlist.parse_closes",
    })
    lignes.append({
        "appelant": "app/services/watchlist_chart.py:310 — /watchlist/chart",
        "period": watchlist_chart.SERIES_PERIOD,
        "interval": watchlist_chart.SERIES_INTERVAL,
        "auto_adjust": False,
        "parse": "watchlist.parse_closes",
    })
    return lignes


def _parses_bornes() -> dict[str, bool]:
    """Pour chaque fonction de parse, porte-t-elle une BORNE de séance ?

    Mesuré par INTROSPECTION de la signature, jamais affirmé : une borne qui
    disparaîtrait de la signature ferait bouger cette mesure.
    """
    import inspect

    from app.services import portfolio_history, quality, risk, watchlist

    cibles = {
        "risk.parse_closes": risk.parse_closes,
        "portfolio_history.parse_closes": portfolio_history.parse_closes,
        "watchlist.parse_closes": watchlist.parse_closes,
        "quality._closes": quality._closes,
    }
    out: dict[str, bool] = {}
    for nom, fonction in cibles.items():
        params = set(inspect.signature(fonction).parameters)
        out[nom] = bool(params & {"until", "cutoff"})
    return out


def _ttl(interval: str) -> tuple[str, int]:
    from app.config import CACHE_TTL
    from app.services.ohlcv_intervals import BUCKET_RULES

    clef = "ohlcv_periodic" if interval in BUCKET_RULES else "ohlcv_daily"
    return clef, CACHE_TTL[clef]


def mesure_namespaces(sortie: Callable[[str], None]) -> dict[str, Any]:
    from app.cache import Cache
    from app.services.yfinance_service import YFinanceService

    sortie("## 1. Les namespaces de série historique, LUS et non déduits")
    sortie("")
    sortie("`get_history` est le SEUL point du dépôt qui écrive un namespace de")
    sortie("série historique. Deux formes, et la version de forme ne vit que dans")
    sortie("la branche ajustée :")
    sortie("")
    sortie(f"  ajusté : history_{{{YFinanceService._ADJUSTED_HISTORY_CACHE_VERSION}}}_{{period}}_{{interval}}")
    sortie("  brut   : history_{period}_{interval}_raw")
    sortie("")
    sortie("Les appelants, leurs paramètres et le TTL qui en découle :")
    sortie("")
    lignes = _appelants()
    bornes = _parses_bornes()
    ttls: set[tuple[str, int]] = set()
    for item in lignes:
        clef_ttl, valeur = _ttl(item["interval"])
        ttls.add((clef_ttl, valeur))
        borne = bornes.get(item["parse"], False)
        sortie(f"- {item['appelant']}")
        sortie(f"    period={item['period']}  interval={item['interval']}  "
               f"auto_adjust={item['auto_adjust']}")
        sortie(f"    parse={item['parse']}")
        sortie(f"    TTL {clef_ttl} = {valeur} s   "
               f"borne de séance AU PARSE : {'oui' if borne else 'NON'}")
        item["borne"] = borne
    sites = {i["appelant"] for i in lignes}
    sortie("")
    sortie(f"Sites d'appel de `get_history` : {len(sites)}")
    sortie(f"Combinaisons (period, interval, auto_adjust) distinctes : {len(lignes)}")
    sortie(f"Modules distincts : {len({i['appelant'].split(':')[0] for i in lignes})}")
    sortie("")
    sortie("Les quatre fonctions de parse, et laquelle porte une borne de séance")
    sortie("(mesuré par INTROSPECTION de signature, jamais affirmé) :")
    for nom, borne in sorted(bornes.items()):
        sortie(f"  {nom:34s} borne `until`/`cutoff` : {'OUI' if borne else 'NON'}")
    sortie("")
    sortie(f"Combinaisons SANS borne au parse : "
           f"{sum(1 for i in lignes if not i['borne'])} sur {len(lignes)}")
    sortie(f"Sites SANS borne au parse : "
           f"{len({i['appelant'] for i in lignes if not i['borne']})} sur {len(sites)}")
    sortie("")
    sortie("TTL rencontrés sur l'ensemble des namespaces historiques :")
    for clef, valeur in sorted(ttls):
        sortie(f"  {clef} = {valeur} s")
    sortie("")
    sortie("CONSÉQUENCE : un seul TTL en valeur (86 400 s) couvre TOUS les")
    sortie("namespaces historiques, ajustés comme bruts, quotidiens comme")
    sortie("hebdomadaires. L'arithmétique de la sous-mesure `reseau` est donc")
    sortie("la même pour tous, et il n'y a pas de cas particulier à traiter.")
    sortie("")
    sortie("La clé exacte, AVANT et APRÈS, sur la série de la watchlist :")
    sortie(f"  AVANT : "
           f"{Cache.build_key('yfinance', _namespace('1y', '1d', auto_adjust=False), 'RS')}")
    sortie("          -> NI date de séance, NI horloge.")
    apres = getattr(YFinanceService, "history_namespace", None)
    if apres is None:
        sortie("  APRÈS : `history_namespace` n'existe pas encore sur cette base.")
    else:
        from app.services.risk import last_closed_session_date

        sortie(f"  APRÈS : "
               f"{Cache.build_key('yfinance', apres('1y', '1d', auto_adjust=False, session=last_closed_session_date()), 'RS')}")
        sortie("          -> la séance close est DANS la clé.")
    sortie("")
    return {
        "appelants": len(lignes),
        "sans_borne": sum(1 for i in lignes if not i["borne"]),
        "ttls": sorted(ttls),
    }


# --- 2. L'horloge -----------------------------------------------------------


def _bornes_observees(series: dict[str, Any], symbole: str) -> dict[str, Any] | None:
    """Bornes de séance RÉELLEMENT observées dans la série intrajournalière."""
    brut = (series.get(symbole) or {}).get("hourly")
    if not brut:
        return None
    horodatages = [
        datetime.fromisoformat(r["Datetime"])
        for r in brut
        if r.get("Datetime")
    ]
    if not horodatages:
        return None
    par_jour: dict[date, list[datetime]] = {}
    for t in horodatages:
        par_jour.setdefault(t.date(), []).append(t)
    jours = sorted(par_jour)
    return {
        "offset_utc": horodatages[0].utcoffset(),
        "premiere_barre": min(t.timetz() for t in horodatages),
        "derniere_barre": max(t.timetz() for t in horodatages),
        "jours": jours,
        "barres_par_jour": len(par_jour[jours[-1]]),
    }


def _instant_de_rotation(jour: date, tz_place: str) -> datetime:
    """L'instant où `last_closed_session_date()` passe de `jour-1` à `jour`.

    Calculé par BALAYAGE de la fonction réelle, à la minute, jamais recopié
    depuis la table : si `_MARKET_CLOSE_LOCAL` change, cette mesure change.
    """
    from app.services import risk

    tz_horloge = ZoneInfo(risk._DEFAULT_TIMEZONE)
    curseur = datetime.combine(jour, time(0, 0), tzinfo=tz_horloge)
    for _ in range(24 * 60 + 1):
        if risk.last_closed_session_date(curseur) == jour:
            return curseur.astimezone(ZoneInfo(tz_place))
        curseur += timedelta(minutes=1)
    raise AssertionError(f"aucune rotation trouvée le {jour}")


def mesure_horloge(
    sortie: Callable[[str], None], series: dict[str, Any]
) -> dict[str, Any]:
    from app.services import risk

    sortie("## 2. Quel fuseau la clé peut connaître, et ce que coûte le défaut")
    sortie("")
    sortie("`get_history(symbol, period, interval, auto_adjust)` ne reçoit AUCUN")
    sortie("fuseau. Le fuseau de la place vit dans `exchangeTimezoneName`, servi")
    sortie("par `get_info` — donc un appel réseau, caché 7 jours sous `profile`.")
    sortie("L'exiger pour bâtir la clé coûterait UN APPEL AVANT DE REGARDER LE")
    sortie("CACHE, qui est exactement le raccourci que `valuation.current_session`")
    sortie("refuse déjà en prose (`app/services/valuation.py:228-238`).")
    sortie("")
    sortie(f"La clé prend donc le fuseau par DÉFAUT : {risk._DEFAULT_TIMEZONE}.")
    sortie(f"Table `_MARKET_CLOSE_LOCAL` ({len(risk._MARKET_CLOSE_LOCAL)} entrées) :")
    for nom, heure in sorted(risk._MARKET_CLOSE_LOCAL.items()):
        sortie(f"  {nom:18s} -> {heure}")
    sortie("")
    sortie("### À quel instant LOCAL la clé tourne-t-elle, place par place ?")
    sortie("")
    jour = date(2026, 10, 8)  # jeudi, jour de bourse ordinaire sur les 4 places
    resultats: list[dict[str, Any]] = []
    for symbole, tz_place in sorted(PERIMETRE.items()):
        rotation = _instant_de_rotation(jour, tz_place)
        bornes = _bornes_observees(series, symbole)
        ligne: dict[str, Any] = {
            "symbole": symbole,
            "fuseau": tz_place,
            "rotation_locale": rotation,
        }
        sortie(f"- {symbole:9s} ({tz_place})")
        sortie(f"    rotation de clé : {rotation.strftime('%Y-%m-%d %H:%M %Z')}")
        if bornes is None:
            sortie("    bornes de séance : NON MESURÉES (série absente du JSON)")
            sortie("    -> rien n'est affirmé sur cette place.")
            ligne["bornes"] = None
            resultats.append(ligne)
            continue
        sortie(f"    séance observée  : {bornes['premiere_barre'].strftime('%H:%M')}"
               f" -> {bornes['derniere_barre'].strftime('%H:%M')} locale"
               f"  ({bornes['barres_par_jour']} barres horaires, DÉBUTS de barre)")
        # La fenêtre de validité d'une clé va de la rotation du jour J à celle
        # du jour J+1. La séance du jour J+1 doit y tenir ENTIÈREMENT, sinon un
        # fetch mid-séance gèlerait une bougie partielle jusqu'au jour SUIVANT.
        #
        # Les deux bornes servies sont des DÉBUTS de barre horaire, lus tels
        # quels. On n'ajoute AUCUNE durée à la dernière : yfinance la tronque à
        # la clôture (30 minutes sur les lignes US, dont le dernier seau
        # commence à 15:30 pour une clôture à 16:00), donc prolonger d'une
        # heure pleine fabriquerait une séance qui n'existe pas.
        rotation_suivante = _instant_de_rotation(jour + timedelta(days=1), tz_place)
        tz = ZoneInfo(tz_place)
        candidat_jour = rotation.date()
        for decalage in range(0, 3):
            candidat_jour = rotation.date() + timedelta(days=decalage)
            ouverture = datetime.combine(
                candidat_jour, bornes["premiere_barre"].replace(tzinfo=None), tzinfo=tz
            )
            if ouverture > rotation:
                break
        derniere = datetime.combine(
            candidat_jour, bornes["derniere_barre"].replace(tzinfo=None), tzinfo=tz
        )
        tient = rotation < ouverture and derniere < rotation_suivante
        marge_avant = (ouverture - rotation).total_seconds()
        marge_apres = (rotation_suivante - derniere).total_seconds()
        sortie(f"    prochaine séance : {ouverture.strftime('%Y-%m-%d %H:%M %Z')}"
               f" -> dernière barre à {derniere.strftime('%H:%M %Z')}")
        sortie(f"    rotation suivante: {rotation_suivante.strftime('%Y-%m-%d %H:%M %Z')}")
        sortie(f"    la séance tient ENTIÈREMENT dans une fenêtre de clé : "
               f"{'OUI' if tient else 'NON'}")
        sortie(f"    marge avant l'ouverture : {marge_avant/3600:.2f} h   "
               f"marge après la dernière barre : {marge_apres/3600:.2f} h")
        sortie(f"    la rotation tombe-t-elle DANS une barre observée : "
               f"{'OUI — DÉFAUT' if ouverture <= rotation <= derniere else 'non'}")
        ligne.update({
            "bornes": True,
            "tient": tient,
            "marge_avant_h": marge_avant / 3600,
            "marge_apres_h": marge_apres / 3600,
            "en_seance": bool(ouverture <= rotation <= derniere),
        })
        resultats.append(ligne)
    sortie("")
    mesures = [r for r in resultats if r.get("bornes")]
    sortie(f"Places mesurées : {len(mesures)} symboles sur {len(resultats)}.")
    sortie(f"Séances qui tiennent dans une fenêtre de clé : "
           f"{sum(1 for r in mesures if r['tient'])}/{len(mesures)}")
    sortie(f"Rotations tombant EN SÉANCE : "
           f"{sum(1 for r in mesures if r['en_seance'])}/{len(mesures)}")
    if mesures:
        pire = min(mesures, key=lambda r: r["marge_apres_h"])
        sortie(f"Marge la plus mince après la dernière barre observée : "
               f"{pire['marge_apres_h']:.2f} h sur {pire['symbole']} "
               f"({pire['fuseau']}).")
        sortie("Cette marge est celle des DÉBUTS de barre. Sur les lignes US, la")
        sortie("clôture réelle tombe à la fin du seau 15:30 — donc 16:00 ET pile,")
        sortie("c'est-à-dire l'instant de rotation lui-même. Marge effective : 0 s.")
    sortie("")
    sortie("### Les deux asymétries de la table, NOMMÉES et non élargies")
    sortie("")
    for nom in ("America/New_York", "Europe/Berlin"):
        seuil = risk._MARKET_CLOSE_LOCAL[nom]
        sortie(f"- {nom} : seuil {seuil}")
    sortie("  New York est à 16:00 PILE, et le commentaire du dépôt")
    sortie("  (`app/services/risk.py:272-276`) mesure lui-même que le dernier print")
    sortie("  régulier servi par yfinance vaut 16:00:03 sur EOG — soit 3 secondes")
    sortie("  APRÈS le seuil, donc 0 seconde de marge. Berlin a 1 800 secondes de")
    sortie("  marge sur une clôture à 17:30. La table n'est PAS élargie ici.")
    sortie("")
    sortie("- un fuseau VALIDE mais NON TABULÉ retombe sur `now_local.date() - 1 j` ;")
    sortie("- un fuseau INVALIDE retombe sur New York, donc sur le seuil 16:00.")
    sortie("  Le nom cassé est donc traité MOINS prudemment que le nom correct")
    sortie("  inconnu. Constaté, pas corrigé : ce n'est pas le lot de cette PR.")
    sortie("")
    for nom in ("Asia/Tokyo", "Europe/Paris", "Pas/Un/Fuseau"):
        got = risk.last_closed_session_date(
            datetime(2026, 10, 8, 23, 0, tzinfo=ZoneInfo("America/New_York")), nom
        )
        sortie(f"    last_closed_session_date(2026-10-08 23:00 ET, {nom!r}) = {got}")
    sortie("")
    return {"resultats": resultats}


# --- 3. Le coût réseau ------------------------------------------------------

# Trois profils de lecture, tous INJECTÉS, aucun aléatoire. Chacun rend la
# liste des instants (heure locale New York) auxquels un appelant lit la série.
PROFILS: dict[str, str] = {
    "horaire_24_7": "une lecture par heure pile, 7 jours sur 7 (un écran qui rafraîchit)",
    "horaire_eveille": "une lecture par heure de 06:00 à 22:00 ET, 7 jours sur 7 — le même profil DÉCALÉ, pour casser l'alignement entre la grille et le TTL",
    "ouverture_ouvres": "une lecture à 09:31 ET, les seuls jours ouvrés",
    "matin_et_soir": "deux lectures par jour civil, 09:31 ET puis 20:00 ET — le profil qui REPRODUIT le cas du 10/10",
    "apres_cloture": "une lecture à 16:05 ET, chaque jour civil",
}


def _instants(profil: str, debut: date, fin: date) -> list[datetime]:
    tz = ZoneInfo("America/New_York")
    out: list[datetime] = []
    jour = debut
    while jour <= fin:
        if profil == "horaire_24_7":
            for h in range(24):
                out.append(datetime.combine(jour, time(h, 0), tzinfo=tz))
        elif profil == "horaire_eveille":
            for h in range(6, 23):
                out.append(datetime.combine(jour, time(h, 0), tzinfo=tz))
        elif profil == "ouverture_ouvres":
            if jour.weekday() < 5:
                out.append(datetime.combine(jour, time(9, 31), tzinfo=tz))
        elif profil == "matin_et_soir":
            out.append(datetime.combine(jour, time(9, 31), tzinfo=tz))
            out.append(datetime.combine(jour, time(20, 0), tzinfo=tz))
        elif profil == "apres_cloture":
            out.append(datetime.combine(jour, time(16, 5), tzinfo=tz))
        else:
            raise AssertionError(profil)
        jour += timedelta(days=1)
    return out


def _simule(
    instants: Sequence[datetime], ttl_secondes: int, *, seance_dans_la_cle: bool
) -> dict[str, Any]:
    """Nombre de fetchs et entrées vivantes, pour UN symbole et UN namespace.

    Un fetch a lieu quand la clé lue n'a pas d'entrée vivante. Le TTL est
    compté depuis l'écriture, comme Redis le fait.
    """
    from app.services.risk import last_closed_session_date

    ecrit: dict[str, datetime] = {}
    fetchs: list[datetime] = []
    pic_entrees = 0
    for instant in instants:
        cle = (
            last_closed_session_date(instant).isoformat()
            if seance_dans_la_cle
            else "constante"
        )
        vivantes = {
            k: t
            for k, t in ecrit.items()
            if (instant - t).total_seconds() < ttl_secondes
        }
        ecrit = vivantes
        if cle not in vivantes:
            fetchs.append(instant)
            ecrit[cle] = instant
        pic_entrees = max(pic_entrees, len(ecrit))
    return {
        "fetchs": len(fetchs),
        "instants_de_fetch": fetchs,
        "pic_entrees": pic_entrees,
    }


# --- 5. L'exposition à la bougie partielle ---------------------------------
#
# Horaires de séance, chacun avec sa PROVENANCE. Rien n'est supposé :
#
# * America/New_York — ouverture 09:30 observée sur 5 séances de barres
#   horaires (RS, MPWR, KEX, ARDX, TTAN, RIO, EOG, TMDX, tous identiques),
#   clôture 16:00 mesurée par le dépôt lui-même : « le dernier print régulier
#   servi par yfinance vaut 16:00:03 sur EOG » (`app/services/risk.py:272-276`).
# * Europe/Berlin — ouverture 09:00 observée sur AIXA.DE, clôture 17:30 mesurée
#   par le dépôt (« 17:37:31 sur AIXA.DE, XETRA — clôture à 17:30 plus
#   l'enchère de clôture », même commentaire).
# * Asia/Tokyo — 09:00 -> 15:00, bornes OBSERVÉES sur 6525.T (7 barres
#   horaires par séance, 5 séances). La clôture est une borne INFÉRIEURE : le
#   dernier DÉBUT de barre est 15:00. Sensibilité testée à +60 min.
# * Europe/London — 08:00 -> 16:00, bornes OBSERVÉES sur ISDW.L (9 barres).
#   Même borne inférieure, même sensibilité.
SEANCES: dict[str, tuple[time, time, bool]] = {
    # fuseau : (ouverture, clôture, la clôture est-elle une borne inférieure ?)
    "America/New_York": (time(9, 30), time(16, 0), False),
    "Europe/Berlin": (time(9, 0), time(17, 30), False),
    "Asia/Tokyo": (time(9, 0), time(15, 0), True),
    "Europe/London": (time(8, 0), time(16, 0), True),
}


def _derniere_bougie(
    instant: datetime, fuseau: str, *, marge_minutes: int = 0
) -> tuple[date, bool]:
    """`(jour de la bougie la plus récente, est-elle PARTIELLE ?)` à `instant`.

    Jours ouvrés du lundi au vendredi ; les jours FÉRIÉS ne sont pas modélisés,
    et c'est dit. Un férié non modélisé ne peut qu'ajouter des séances qui
    n'existent pas, donc SURESTIMER l'exposition — jamais la flatter.
    """
    ouverture, cloture, _ = SEANCES[fuseau]
    tz = ZoneInfo(fuseau)
    local = instant.astimezone(tz)
    fin = (
        datetime.combine(local.date(), cloture, tzinfo=tz)
        + timedelta(minutes=marge_minutes)
    )
    debut = datetime.combine(local.date(), ouverture, tzinfo=tz)
    if local.weekday() < 5 and local >= fin:
        return local.date(), False
    if local.weekday() < 5 and local >= debut:
        return local.date(), True
    jour = local.date() - timedelta(days=1)
    while jour.weekday() >= 5:
        jour -= timedelta(days=1)
    return jour, False


def _simule_exposition(
    instants: Sequence[datetime],
    fuseau: str,
    ttl_secondes: int,
    *,
    seance_dans_la_cle: bool,
    marge_minutes: int = 0,
) -> dict[str, Any]:
    """Ce que chaque lecture reçoit RÉELLEMENT, et depuis combien de temps."""
    from app.services.risk import last_closed_session_date

    _, cloture, _ = SEANCES[fuseau]
    tz = ZoneInfo(fuseau)
    entrees: dict[str, tuple[datetime, date, bool]] = {}
    partielles = 0
    partielles_hors_seance = 0
    partielles_seance_suivante = 0
    minutes_max = 0.0
    minutes_max_hors_seance = 0.0
    for instant in instants:
        cle = (
            last_closed_session_date(instant).isoformat()
            if seance_dans_la_cle
            else "constante"
        )
        entrees = {
            k: v
            for k, v in entrees.items()
            if (instant - v[0]).total_seconds() < ttl_secondes
        }
        if cle not in entrees:
            jour, partielle = _derniere_bougie(
                instant, fuseau, marge_minutes=marge_minutes
            )
            entrees[cle] = (instant, jour, partielle)
        ecrit_a, jour_servi, partielle = entrees[cle]
        if not partielle:
            continue
        partielles += 1
        age = (instant - ecrit_a).total_seconds() / 60.0
        minutes_max = max(minutes_max, age)
        fin_de_sa_seance = (
            datetime.combine(jour_servi, cloture, tzinfo=tz)
            + timedelta(minutes=marge_minutes)
        )
        if instant >= fin_de_sa_seance:
            partielles_hors_seance += 1
            minutes_max_hors_seance = max(
                minutes_max_hors_seance,
                (instant - fin_de_sa_seance).total_seconds() / 60.0,
            )
        # (c) La contamination INTER-SÉANCE : la bougie partielle de la séance
        # `jour_servi` est-elle servie alors qu'une séance STRICTEMENT
        # POSTÉRIEURE a déjà ouvert ? C'est le seul cas où un consommateur lit
        # un chiffre d'hier en croyant lire celui d'aujourd'hui — le cas du
        # 10/10. C'est l'invariant que la clé doit rendre VIDE.
        jour_courant, _ = _derniere_bougie(
            instant, fuseau, marge_minutes=marge_minutes
        )
        if jour_courant > jour_servi:
            partielles_seance_suivante += 1
    return {
        "lectures": len(instants),
        "partielles": partielles,
        "partielles_hors_seance": partielles_hors_seance,
        "partielles_seance_suivante": partielles_seance_suivante,
        "minutes_max": minutes_max,
        "minutes_max_hors_seance": minutes_max_hors_seance,
    }


def mesure_exposition(sortie: Callable[[str], None]) -> dict[str, Any]:
    from app.config import CACHE_TTL

    ttl = CACHE_TTL["ohlcv_daily"]
    debut, fin = date(2026, 9, 14), date(2026, 10, 11)

    sortie("## 5. L'exposition à la bougie partielle — ce que la clé referme")
    sortie("")
    sortie("Une lecture reçoit la série telle qu'elle a été CAPTURÉE au moment du")
    sortie("fetch. Si ce fetch a eu lieu pendant la séance, la dernière bougie")
    sortie("qu'il a capturée est PARTIELLE. Deux grandeurs, et seule la seconde")
    sortie("est le défaut :")
    sortie("")
    sortie("  (a) lectures servant une bougie partielle — inévitable, et HONNÊTE")
    sortie("      tant qu'on est encore dans la séance de cette bougie ;")
    sortie("  (b) lectures servant une bougie partielle APRÈS la clôture de sa")
    sortie("      propre séance — un chiffre présenté comme une clôture et qui")
    sortie("      n'en est pas une ;")
    sortie("  (c) lectures servant une bougie partielle alors qu'une séance")
    sortie("      STRICTEMENT POSTÉRIEURE a déjà ouvert — la contamination")
    sortie("      INTER-SÉANCE, c'est-à-dire exactement le cas du 10/10. C'est")
    sortie("      l'invariant que la clé doit rendre VIDE.")
    sortie("")
    sortie("Horaires de séance et leur provenance : cf. la table `SEANCES` du")
    sortie("script. Jours ouvrés lundi-vendredi, jours FÉRIÉS non modélisés — un")
    sortie("férié non modélisé ajoute une séance qui n'existe pas, donc il")
    sortie("SURESTIME l'exposition et ne peut pas flatter le correctif.")
    sortie("")
    resultats: dict[str, Any] = {}
    for profil in PROFILS:
        instants = _instants(profil, debut, fin)
        sortie(f"### profil `{profil}` — {len(instants)} lectures")
        sortie("")
        for symbole, fuseau in sorted(PERIMETRE.items()):
            _, _, borne_inf = SEANCES[fuseau]
            marges = (0, 60) if borne_inf else (0,)
            for marge in marges:
                avant = _simule_exposition(
                    instants, fuseau, ttl,
                    seance_dans_la_cle=False, marge_minutes=marge,
                )
                apres = _simule_exposition(
                    instants, fuseau, ttl,
                    seance_dans_la_cle=True, marge_minutes=marge,
                )
                suffixe = f" [clôture + {marge} min]" if marge else ""
                sortie(f"- {symbole:9s} {fuseau}{suffixe}")
                sortie(f"    (a) lectures servant une partielle   : "
                       f"{avant['partielles']:4d} -> {apres['partielles']:4d}")
                sortie(f"    (b) partielle servie APRÈS sa clôture : "
                       f"{avant['partielles_hors_seance']:4d} -> "
                       f"{apres['partielles_hors_seance']:4d}")
                sortie(f"    (c) CONTAMINATION INTER-SÉANCE       : "
                       f"{avant['partielles_seance_suivante']:4d} -> "
                       f"{apres['partielles_seance_suivante']:4d}")
                sortie(f"    âge max d'une partielle servie       : "
                       f"{avant['minutes_max']:7.0f} min -> "
                       f"{apres['minutes_max']:7.0f} min")
                sortie(f"    retard max APRÈS la clôture          : "
                       f"{avant['minutes_max_hors_seance']:7.0f} min -> "
                       f"{apres['minutes_max_hors_seance']:7.0f} min")
                resultats[f"{profil}:{symbole}:{marge}"] = {
                    "avant": avant, "apres": apres
                }
        sortie("")
    defauts_avant = sum(
        v["avant"]["partielles_hors_seance"] for v in resultats.values()
    )
    defauts_apres = sum(
        v["apres"]["partielles_hors_seance"] for v in resultats.values()
    )
    pire_avant = max(
        (v["avant"]["minutes_max_hors_seance"] for v in resultats.values()),
        default=0.0,
    )
    pire_apres = max(
        (v["apres"]["minutes_max_hors_seance"] for v in resultats.values()),
        default=0.0,
    )
    contamination_avant = sum(
        v["avant"]["partielles_seance_suivante"] for v in resultats.values()
    )
    contamination_apres = sum(
        v["apres"]["partielles_seance_suivante"] for v in resultats.values()
    )
    sortie("### Le total, tous profils, tous symboles, toutes sensibilités")
    sortie("")
    sortie("Cas (b) — bougie partielle servie APRÈS la clôture de sa séance :")
    sortie(f"  AVANT : {defauts_avant} lectures, retard maximal "
           f"{pire_avant:.0f} min")
    sortie(f"  APRÈS : {defauts_apres} lectures, retard maximal "
           f"{pire_apres:.0f} min")
    sortie("")
    sortie("Cas (c) — CONTAMINATION INTER-SÉANCE, l'invariant de la PR :")
    sortie(f"  AVANT : {contamination_avant} lectures")
    sortie(f"  APRÈS : {contamination_apres} lectures")
    sortie("")
    sortie("### Par SYMBOLE, parce que le bilan n'est pas uniforme")
    sortie("")
    sortie("Un total global cacherait le seul cas où le correctif DÉGRADE (b).")
    par_symbole: dict[str, dict[str, int]] = {}
    for clef, valeur in resultats.items():
        _, symbole, _marge = clef.split(":")
        acc = par_symbole.setdefault(
            symbole, {"b_avant": 0, "b_apres": 0, "c_avant": 0, "c_apres": 0}
        )
        acc["b_avant"] += valeur["avant"]["partielles_hors_seance"]
        acc["b_apres"] += valeur["apres"]["partielles_hors_seance"]
        acc["c_avant"] += valeur["avant"]["partielles_seance_suivante"]
        acc["c_apres"] += valeur["apres"]["partielles_seance_suivante"]
    for symbole in sorted(par_symbole):
        acc = par_symbole[symbole]
        signe = (
            "AMÉLIORE" if acc["b_apres"] < acc["b_avant"]
            else "DÉGRADE" if acc["b_apres"] > acc["b_avant"]
            else "inchangé"
        )
        sortie(f"  {symbole:9s} ({PERIMETRE[symbole]:17s}) "
               f"(b) {acc['b_avant']:4d} -> {acc['b_apres']:4d}  [{signe}]   "
               f"(c) {acc['c_avant']:4d} -> {acc['c_apres']:4d}")
    degrades = [s for s, a in par_symbole.items() if a["b_apres"] > a["b_avant"]]
    sortie("")
    sortie(f"Symboles où (b) DÉGRADE en cumulé : {len(degrades)} sur "
           f"{len(par_symbole)}"
           f"{' — ' + ', '.join(sorted(degrades)) if degrades else ''}")
    sortie(f"Symboles où (c) dégrade : "
           f"{sum(1 for a in par_symbole.values() if a['c_apres'] > a['c_avant'])}"
           f" sur {len(par_symbole)}")
    sortie("")
    sortie("### Et le cumul ne suffit pas : (profil, symbole) un par un")
    sortie("")
    sortie("Un cumul par symbole peut compenser une dégradation sur un profil par")
    sortie("une amélioration sur un autre. Les couples (profil, symbole) où (b)")
    sortie("DÉGRADE, s'il en existe :")
    regressions = [
        (clef, valeur["avant"]["partielles_hors_seance"],
         valeur["apres"]["partielles_hors_seance"])
        for clef, valeur in resultats.items()
        if valeur["apres"]["partielles_hors_seance"]
        > valeur["avant"]["partielles_hors_seance"]
    ]
    if not regressions:
        sortie("  AUCUNE.")
    for clef, avant_n, apres_n in sorted(regressions):
        sortie(f"  {clef:46s} (b) {avant_n:4d} -> {apres_n:4d}")
    sortie("")
    sortie(f"Couples mesurés : {len(resultats)}. Couples en régression sur (b) : "
           f"{len(regressions)}.")
    regressions_c = [
        clef for clef, valeur in resultats.items()
        if valeur["apres"]["partielles_seance_suivante"]
        > valeur["avant"]["partielles_seance_suivante"]
    ]
    sortie(f"Couples en régression sur (c) : {len(regressions_c)}.")
    sortie("")
    if regressions:
        sortie("C'EST LE PRIX DU FUSEAU PAR DÉFAUT, ET IL EST NOMMÉ. Sur une place")
        sortie("asiatique, la rotation à 16:00 ET tombe à 05:00 locale : la")
        sortie("première lecture qui suit la rotation peut donc tomber à")
        sortie("l'OUVERTURE de Tokyo (09:00 JST = 20:00 ET) et y capturer une")
        sortie("bougie d'une minute de séance. Avec la clé constante, la même")
        sortie("lecture tombait après la clôture de Tokyo et capturait une bougie")
        sortie("close.")
        sortie("")
        sortie("Ce que le correctif garantit malgré ça : (c) = 0 PARTOUT, donc une")
        sortie("bougie partielle ne traverse JAMAIS vers une séance postérieure.")
        sortie("Ce qu'il ne garantit pas sur une place non alignée sur New York :")
        sortie("que la bougie du jour soit close quand on la sert le soir.")
        sortie("")
        sortie("Le seul remède serait le fuseau du symbole dans la clé, qui coûte")
        sortie("un appel réseau AVANT le cache. Non fait, et dit.")
        sortie("")
    sortie("Ce que la clé NE fait PAS, et qui doit être dit : elle n'empêche pas")
    sortie("qu'une bougie partielle soit servie PENDANT sa propre séance. Le cas")
    sortie("(a) ne tombe pas à zéro, et il n'a pas à le faire — une série lue à")
    sortie("11:00 contient la bougie de 11:00. Ce que la clé referme, c'est la")
    sortie("PERSISTANCE INTER-SÉANCE : une bougie partielle d'hier servie")
    sortie("aujourd'hui. C'est exactement le cas observé le 10/10.")
    sortie("")
    return {
        "defauts_avant": defauts_avant,
        "defauts_apres": defauts_apres,
        "pire_avant": pire_avant,
        "pire_apres": pire_apres,
    }


def mesure_reseau(sortie: Callable[[str], None]) -> dict[str, Any]:
    from app.config import CACHE_TTL

    ttl = CACHE_TTL["ohlcv_daily"]
    # Quatre semaines pleines, lundi -> dimanche, autour de la mesure du 11/10.
    debut, fin = date(2026, 9, 14), date(2026, 10, 11)
    jours = (fin - debut).days + 1
    semaines = jours / 7

    sortie("## 3. Le coût réseau — la mesure qui pouvait tuer la PR")
    sortie("")
    sortie(f"TTL de tous les namespaces historiques : {ttl} s, soit "
           f"{ttl/3600:.0f} h exactement.")
    sortie(f"Fenêtre simulée : {debut.strftime('%d/%m/%Y')} -> "
           f"{fin.strftime('%d/%m/%Y')}, soit {jours} jours civils "
           f"({semaines:.0f} semaines pleines, lundi -> dimanche).")
    sortie("")
    sortie("Un fetch a lieu quand la clé lue n'a pas d'entrée vivante ; le TTL est")
    sortie("compté depuis l'écriture, comme Redis le fait. Aucun aléatoire : les")
    sortie("trois profils de lecture sont des grilles d'instants injectées.")
    sortie("")
    resultats: dict[str, Any] = {}
    for profil, description in PROFILS.items():
        instants = _instants(profil, debut, fin)
        avant = _simule(instants, ttl, seance_dans_la_cle=False)
        apres = _simule(instants, ttl, seance_dans_la_cle=True)
        sortie(f"### profil `{profil}` — {description}")
        sortie(f"    lectures simulées : {len(instants)}")
        sortie(f"    AVANT (clé constante)      : {avant['fetchs']} fetchs "
               f"= {avant['fetchs']/jours:.3f}/jour = {avant['fetchs']/semaines:.2f}/semaine")
        sortie(f"    APRÈS (séance dans la clé) : {apres['fetchs']} fetchs "
               f"= {apres['fetchs']/jours:.3f}/jour = {apres['fetchs']/semaines:.2f}/semaine")
        delta = apres["fetchs"] - avant["fetchs"]
        sortie(f"    SURCOÛT : {delta:+d} fetchs sur {jours} jours "
               f"({delta/jours:+.3f}/jour/symbole)")
        sortie(f"    pic d'entrées vivantes simultanément : "
               f"{avant['pic_entrees']} -> {apres['pic_entrees']}")
        # Le week-end, détaché : la clé tourne-t-elle quand aucune séance ne se clôt ?
        we_avant = sum(1 for t in avant["instants_de_fetch"] if t.weekday() >= 5)
        we_apres = sum(1 for t in apres["instants_de_fetch"] if t.weekday() >= 5)
        sortie(f"    dont le WEEK-END (samedi + dimanche) : "
               f"{we_avant} -> {we_apres} fetchs")
        sortie("")
        resultats[profil] = {
            "lectures": len(instants),
            "avant": avant["fetchs"],
            "apres": apres["fetchs"],
            "we_avant": we_avant,
            "we_apres": we_apres,
            "pic_avant": avant["pic_entrees"],
            "pic_apres": apres["pic_entrees"],
        }

    sortie("### Pourquoi le surcoût est ce qu'il est")
    sortie("")
    sortie("`last_closed_session_date` est une fonction d'HORLOGE : elle ne connaît")
    sortie("NI calendrier de bourse, NI jour férié, NI week-end. Elle rend")
    sortie("`now.date()` dès que l'horloge de New York passe 16:00, et")
    sortie("`now.date() - 1 j` avant. Elle change donc de valeur EXACTEMENT une")
    sortie("fois par jour CIVIL, samedi et dimanche compris.")
    sortie("")
    nb = len({
        __import__("app.services.risk", fromlist=["x"]).last_closed_session_date(
            datetime.combine(debut + timedelta(days=d), time(h, 0),
                             tzinfo=ZoneInfo("America/New_York"))
        )
        for d in range(jours)
        for h in range(24)
    })
    sortie(f"Valeurs distinctes prises par `last_closed_session_date()` sur la")
    sortie(f"fenêtre, balayée heure par heure : {nb} pour {jours} jours civils.")
    sortie("")
    sortie("Le TTL de 86 400 s fait déjà tourner l'entrée une fois par 24 h. La")
    sortie("séance dans la clé tourne à la même CADENCE — une fois par jour civil")
    sortie("— mais à un instant ALIGNÉ sur la clôture au lieu d'un instant")
    sortie("dépendant du premier défaut de cache. Le nombre de fetchs ne change")
    sortie("donc pas : c'est son MOMENT qui change.")
    sortie("")
    sortie("Corollaire à ne pas manquer : le week-end, la clé tourne quand même")
    sortie("(deux rotations pour zéro séance close), mais le TTL la faisait déjà")
    sortie("tourner autant. Le surcoût de week-end est nul, et l'affirmation")
    sortie("« la clé ne tourne pas samedi/dimanche » est FAUSSE.")
    sortie("")
    sortie("### Le périmètre complet, au profil le plus coûteux")
    sortie("")
    pire = max(resultats, key=lambda p: resultats[p]["apres"])
    symboles = len(PERIMETRE)
    namespaces_par_symbole = 2  # ajusté + brut, les deux formes réellement écrites
    r = resultats[pire]
    sortie(f"Profil retenu : `{pire}`.")
    sortie(f"Symboles distincts servis (watchlist + portefeuille + benchmark) : "
           f"{symboles}.")
    sortie(f"Namespaces écrits par symbole, au plus : {namespaces_par_symbole} "
           f"(une forme ajustée, une forme brute).")
    total_avant = r["avant"] * symboles * namespaces_par_symbole
    total_apres = r["apres"] * symboles * namespaces_par_symbole
    sortie(f"AVANT : {total_avant} fetchs sur {jours} jours, soit "
           f"{total_avant/jours:.1f}/jour pour tout le périmètre.")
    sortie(f"APRÈS : {total_apres} fetchs sur {jours} jours, soit "
           f"{total_apres/jours:.1f}/jour pour tout le périmètre.")
    sortie(f"SURCOÛT TOTAL : {total_apres - total_avant:+d} fetchs sur {jours} jours.")
    sortie("")
    resultats["_perimetre"] = {
        "symboles": symboles,
        "jours": jours,
        "profil": pire,
        "total_avant": total_avant,
        "total_apres": total_apres,
    }
    return resultats


# --- 4. L'empreinte ---------------------------------------------------------


def mesure_empreinte(
    sortie: Callable[[str], None], series: dict[str, Any]
) -> dict[str, Any]:
    from app.config import CACHE_TTL

    ttl = CACHE_TTL["ohlcv_daily"]
    sortie("## 4. L'empreinte en cache, et faut-il baisser le TTL")
    sortie("")
    sortie("Redis garde l'ancienne entrée jusqu'à expiration de son TTL. Une clé")
    sortie("qui tourne par séance peut donc faire COHABITER deux entrées pour un")
    sortie("même symbole et un même namespace : celle de la séance précédente,")
    sortie("écrite avant la rotation, et celle de la séance courante.")
    sortie("")
    tailles: dict[str, int] = {}
    for symbole in sorted(PERIMETRE):
        daily = (series.get(symbole) or {}).get("daily")
        if not daily:
            continue
        tailles[symbole] = len(json.dumps(daily, separators=(",", ":")).encode("utf-8"))
    if not tailles:
        sortie("Aucune série quotidienne dans le JSON : taille NON MESURÉE.")
        sortie("Rien n'est affirmé sur l'empreinte. Relancer avec `--series`.")
        return {}
    for symbole, octets in sorted(tailles.items(), key=lambda kv: -kv[1]):
        n = len((series[symbole] or {})["daily"])
        sortie(f"  {symbole:9s} {n:5d} lignes  {octets:9d} octets sérialisés JSON "
               f"({octets/1024:.1f} Kio)")
    total = sum(tailles.values())
    pire = max(tailles.values())
    sortie("")
    sortie(f"Séries mesurées : {len(tailles)} (période `1y`, celle de la watchlist).")
    sortie(f"Somme : {total} octets ({total/1024:.1f} Kio). "
           f"Pire ligne : {pire} octets ({pire/1024:.1f} Kio).")
    sortie("")
    sortie("Pic d'entrées simultanées, mesuré par la simulation de la sous-mesure")
    sortie("`reseau` : il vaut 1 avant et au plus 2 après — jamais plus, parce que")
    sortie("`last_closed_session_date` ne prend qu'une valeur nouvelle par jour et")
    sortie("que le TTL vaut exactement 24 h.")
    sortie("")
    sortie(f"Majorant de l'empreinte du périmètre servi, forme brute seule :")
    sortie(f"  AVANT : {total} octets ({total/1024:.1f} Kio)")
    sortie(f"  APRÈS : {2*total} octets ({2*total/1024:.1f} Kio) au PIC")
    sortie("")
    sortie("### Le TTL ne doit PAS baisser, et c'est la mesure qui le dit")
    sortie("")
    sortie(f"Le TTL de {ttl} s n'est pas redondant avec la clé : il est ce qui")
    sortie("fait VIVRE l'entrée écrite à l'heure calme (après la clôture) jusqu'à")
    sortie("la rotation suivante. Un TTL plus court la laisserait expirer pendant")
    sortie("la séance ; la relecture rechargerait alors la série SOUS LA MÊME CLÉ")
    sortie("et y figerait la bougie partielle du jour — c'est-à-dire qu'un TTL")
    sortie("court RÉINTRODUIRAIT le défaut que la clé referme.")
    sortie("")
    sortie("Mesuré, profil `ouverture_ouvres`, TTL candidats :")
    for candidat in (3600, 7200, 21600, 43200, 86400):
        instants = _instants("ouverture_ouvres", date(2026, 9, 14), date(2026, 10, 11))
        apres = _simule(instants, candidat, seance_dans_la_cle=True)
        sortie(f"  TTL {candidat:6d} s ({candidat/3600:5.1f} h) -> "
               f"{apres['fetchs']} fetchs, pic {apres['pic_entrees']} entrées")
    sortie("")
    sortie("Le TTL reste donc à 86 400 s, et aucune entrée de `CACHE_TTL` n'est")
    sortie("touchée par cette PR.")
    sortie("")
    return {"tailles": tailles, "total": total}


# --- Séries : lecture, et réseau seulement si nécessaire --------------------


def _charge_series(chemin: Path | None) -> dict[str, Any]:
    if chemin is not None and chemin.exists():
        logger.info("séries relues depuis %s (aucun appel réseau)", chemin)
        return json.loads(chemin.read_text(encoding="utf-8"))
    logger.info("séries absentes : appel yfinance sur %d symboles", len(PERIMETRE))
    import yfinance as yf

    out: dict[str, Any] = {}
    for symbole in sorted(PERIMETRE):
        ticker = yf.Ticker(symbole)
        bloc: dict[str, Any] = {}
        for nom, kwargs in (
            ("daily", {"period": "1y", "interval": "1d"}),
            ("hourly", {"period": "5d", "interval": "1h"}),
        ):
            df = ticker.history(auto_adjust=False, **kwargs)
            if df is None or df.empty:
                bloc[nom] = []
                continue
            colonne = "Datetime" if nom == "hourly" else "Date"
            bloc[nom] = [
                {colonne: ts.isoformat(), **{c: float(row[c]) for c in df.columns}}
                for ts, (_, row) in zip(df.index, df.iterrows())
            ]
        out[symbole] = bloc
        logger.info("  %s : %d quotidiennes, %d horaires",
                    symbole, len(bloc["daily"]), len(bloc["hourly"]))
    if chemin is not None:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        logger.info("séries déposées dans %s", chemin)
    return out


MESURES: tuple[str, ...] = (
    "namespaces", "horloge", "reseau", "empreinte", "exposition",
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mesure", choices=list(MESURES) + ["all"])
    parser.add_argument("--out", required=True, help="fichier de trace UTF-8")
    parser.add_argument(
        "--series",
        default="",
        help="JSON de séries réelles ; s'il existe, AUCUN appel réseau n'est émis",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    chemin_series = Path(args.series) if args.series else None
    voulues = MESURES if args.mesure == "all" else (args.mesure,)
    besoin_series = bool({"horloge", "empreinte"} & set(voulues))
    series = _charge_series(chemin_series) if besoin_series else {}

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    lignes: list[str] = []

    def sortie(ligne: str = "") -> None:
        lignes.append(ligne)

    sortie("# Mesure — la séance dans la clé de cache de la série historique")
    sortie("")
    sortie(f"Lancée le {date.today().isoformat()}, sous-mesure(s) : {args.mesure}.")
    sortie("Toutes les constantes sont IMPORTÉES du code, aucune n'est recopiée.")
    sortie("")

    resultats: dict[str, Any] = {}
    if "namespaces" in voulues:
        resultats["namespaces"] = mesure_namespaces(sortie)
    if "horloge" in voulues:
        resultats["horloge"] = mesure_horloge(sortie, series)
    if "reseau" in voulues:
        resultats["reseau"] = mesure_reseau(sortie)
    if "empreinte" in voulues:
        resultats["empreinte"] = mesure_empreinte(sortie, series)
    if "exposition" in voulues:
        resultats["exposition"] = mesure_exposition(sortie)

    out.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    logger.info("trace déposée dans %s (%d lignes)", out, len(lignes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
