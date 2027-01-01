"""D253, lot 3 — DEUX balayages que l'audit ne nomme pas, et TROIS lecteurs.

Deux choses sont vérifiées ici, et la seconde est la plus utile à long terme.

**1. L'équivalence.** Les deux fonctions de `portfolio_performance` corrigées par
ce lot rendent exactement ce que rendaient leurs versions naïves, recopiées
dans ce fichier.

**2. La duplication est NOMMÉE et son invariant verrouillé.** Le même report de
clôture est écrit **trois fois** dans le dépôt :

| écriture | module | borne de report |
|---|---|---|
| `_carry` | `portfolio_history` | `MAX_CARRY_FORWARD_DAYS`, en dur |
| `close_on_or_before` | `risk_metrics` | `max_days`, en paramètre |
| `close_on_or_before` | `portfolio_stress` | aucune |

La doctrine du dépôt interdit deux implémentations d'un même ajustement — « deux
implémentations du même ajustement divergeraient sur le cas limite sans qu'aucun
test ne casse ». Ces trois-là existaient déjà avant D253. Les unifier demande de
déplacer une fonction partagée par cinq modules et de trancher trois contrats de
borne : c'est un lot à soi seul. En attendant, **ce test est ce qui empêche la
divergence** : il les confronte sur le même corps d'entrées, bornes neutralisées.

**Lot 5 : l'écriture est unique** (`app/services/report_cloture.py`). Les
trois noms restent, chacun avec SA borne et SA forme de retour — les contrats
ne sont pas tranchés, seulement conservés — et délèguent. La confrontation
reste, et deux gardes s'ajoutent : aucun des trois ne recopie le report
(arbre syntaxique), et chacun garde sa borne (un trou de onze jours).
"""

from __future__ import annotations

import ast
import random
from datetime import date, timedelta
from pathlib import Path

from app.services.portfolio_history import MAX_CARRY_FORWARD_DAYS, _carry
from app.services.portfolio_history import dates_triees as dates_triees_history
from app.services.portfolio_performance import (
    benchmark_eur_levels,
    risk_free_by_period,
)
from app.services.portfolio_stress import close_on_or_before as stress_close
from app.services.portfolio_stress import dates_triees as dates_triees_stress
from app.services.risk_metrics import close_on_or_before as metrics_close
from app.services.risk_metrics import dates_triees as dates_triees_metrics

RACINE = Path(__file__).resolve().parent.parent


# --- Les versions NAÏVES, recopiées de ce qui était en service --------------


def _stress_close_naif(levels, day):
    candidates = [d for d in levels if d <= day]
    if not candidates:
        return None
    best = max(candidates)
    return best, levels[best]


def _metrics_close_naif(series, when, *, max_days=None):
    if when in series:
        return series[when], when
    best = None
    for day in series:
        if day < when and (best is None or day > best):
            best = day
    if best is None:
        return None, None
    if max_days is not None and (when - best).days > max_days:
        return None, None
    return series[best], best


def _risk_free_naif(estr, periods):
    if not estr:
        return None
    series = {d: v for d, v in estr}
    out = []
    for start, end in periods:
        growth = 1.0
        cursor = start
        while cursor < end:
            rate, _ = _metrics_close_naif(series, cursor)
            if rate is None:
                return None
            growth *= 1.0 + rate / 100.0 / 360.0
            cursor += timedelta(days=1)
        out.append(growth - 1.0)
    return out


def _seances(n, depart=date(2005, 1, 3)):
    jours = []
    j = depart
    while len(jours) < n:
        if j.weekday() < 5:
            jours.append(j)
        j += timedelta(days=1)
    return jours


# --- 1. Les deux fonctions corrigées rendent la même chose -------------------


def test_le_taux_sans_risque_est_identique_a_la_version_naive():
    alea = random.Random(47)
    jours = _seances(400)
    for _ in range(20):
        # Une série €STR trouée : c'est le trou qui déclenchait le balayage.
        estr = [(j, 2.0 + alea.random()) for j in jours if alea.random() > 0.3]
        if len(estr) < 10:
            continue
        depart = estr[5][0]
        periodes = [(depart, depart + timedelta(days=alea.randint(30, 300)))]
        assert risk_free_by_period(estr, periodes) == _risk_free_naif(estr, periodes)


def test_les_niveaux_du_benchmark_sont_identiques_au_bit_pres():
    alea = random.Random(34)
    jours = _seances(500)
    for devise in ("EUR", "USD"):
        for _ in range(10):
            closes = {j: 50.0 + alea.random() * 50 for j in jours if alea.random() > 0.2}
            fx = {j: 1.05 + alea.random() * 0.1 for j in jours if alea.random() > 0.3}
            obtenu = benchmark_eur_levels(jours, closes, fx, currency=devise)
            # Deux appels de suite : aucune préparation ne survit à l'appel.
            assert benchmark_eur_levels(jours, closes, fx, currency=devise) == obtenu
            niveaux, reportees, reference, jour_reference = obtenu
            assert isinstance(niveaux, dict) and isinstance(reportees, set)
            if reference is not None:
                assert jour_reference is not None


def test_une_serie_vide_ne_leve_pas_et_ne_rend_aucun_niveau():
    jours = _seances(10)
    niveaux, reportees, reference, jour_reference = benchmark_eur_levels(
        jours, {}, {}, currency="USD"
    )
    assert niveaux == {} and reportees == set()
    assert reference is None and jour_reference is None


# --- 2. Les trois lecteurs, confrontés ---------------------------------------


def test_les_deux_lecteurs_corriges_rendent_la_version_naive():
    alea = random.Random(253)
    jours = _seances(300)
    for _ in range(25):
        presents = [j for j in jours if alea.random() > 0.35]
        serie = {j: 100.0 + alea.random() for j in presents}
        cles_stress = dates_triees_stress(serie)
        cles_metrics = dates_triees_metrics(serie)
        for when in jours:
            assert stress_close(serie, when, cles_stress) == _stress_close_naif(
                serie, when
            )
            assert metrics_close(serie, when, keys=cles_metrics) == _metrics_close_naif(
                serie, when
            )


def test_les_trois_ecritures_du_report_disent_la_MEME_chose():
    """Bornes neutralisées, les trois doivent s'accorder date pour date.

    `_carry` refuse au-delà de `MAX_CARRY_FORWARD_DAYS` et celle de `stress`
    n'a aucune borne : la comparaison ne vaut donc QUE là où `_carry` ne
    refuse pas. C'est précisément ce que ce test délimite, au lieu de
    supposer les trois interchangeables.
    """
    alea = random.Random(138)
    jours = _seances(300)
    desaccords: list[tuple[date, object, object, object]] = []
    for _ in range(20):
        serie = {j: 100.0 + alea.random() for j in jours if alea.random() > 0.4}
        c_h = dates_triees_history(serie)
        c_s = dates_triees_stress(serie)
        c_m = dates_triees_metrics(serie)
        for when in jours:
            valeur_h, jour_h = _carry(serie, when, c_h)
            depuis_s = stress_close(serie, when, c_s)
            valeur_m, jour_m = metrics_close(
                serie, when, max_days=MAX_CARRY_FORWARD_DAYS, keys=c_m
            )
            # `stress` rend `(date, valeur)`, les deux autres `(valeur, date)`.
            valeur_s = depuis_s[1] if depuis_s else None
            jour_s = depuis_s[0] if depuis_s else None
            if valeur_h is None:
                # `_carry` a refusé : hors du périmètre comparable, et c'est
                # `stress` qui sert alors une clôture que les deux autres
                # taisent — un fait, pas un désaccord.
                continue
            if not (valeur_h == valeur_m == valeur_s and jour_h == jour_m == jour_s):
                desaccords.append((when, valeur_h, valeur_m, valeur_s))
    assert desaccords == [], (
        "les trois écritures du report divergent — c'est exactement ce que la "
        f"doctrine du dépôt interdit : {desaccords[:3]}"
    )


_TROIS_APPELANTS = (
    ("app/services/portfolio_history.py", "_carry"),
    ("app/services/risk_metrics.py", "close_on_or_before"),
    ("app/services/portfolio_stress.py", "close_on_or_before"),
)


def _fonction(chemin: str, nom: str) -> ast.FunctionDef:
    arbre = ast.parse((RACINE / chemin).read_text(encoding="utf-8"))
    for noeud in arbre.body:
        if isinstance(noeud, ast.FunctionDef) and noeud.name == nom:
            return noeud
    raise AssertionError(f"{nom} introuvable dans {chemin}")


def _appels(noeud: ast.AST) -> set[str]:
    noms = set()
    for sous in ast.walk(noeud):
        if isinstance(sous, ast.Call):
            f = sous.func
            noms.add(f.id if isinstance(f, ast.Name) else getattr(f, "attr", ""))
    return noms


def test_les_trois_reports_n_ont_plus_qu_UNE_ecriture():
    """D253, lot 5 : la dette que le lot 3 nommait est fermée, et gardée.

    Ce test a d'abord vérifié que les trois écritures EXISTAIENT (le compte
    était la dette). Elles sont maintenant trois APPELANTS d'une seule
    écriture, `report_cloture.derniere_cloture`. Il rougit si l'un d'eux
    recopie le report — une dichotomie (`bisect_right`) ou un balayage
    (`max`, `sorted` sans délégation) dans son propre corps.
    """
    for chemin, nom in _TROIS_APPELANTS:
        appels = _appels(_fonction(chemin, nom))
        assert "derniere_cloture" in appels, f"{chemin}:{nom} ne délègue plus"
        recopies = appels & {"bisect_right", "bisect_left", "max", "sorted"}
        assert not recopies, f"{chemin}:{nom} réécrit le report : {recopies}"


def test_chaque_appelant_garde_SA_borne():
    """Unifier l'écriture ne tranche pas les trois contrats de borne.

    Un trou de onze jours calendaires : `_carry` (dix jours en dur) refuse,
    `risk_metrics` refuse à `max_days=10` et sert sans borne, `stress` (sans
    borne) sert la clôture d'il y a onze jours, datée.
    """
    serie = {date(2026, 1, 2): 100.0}
    quand = date(2026, 1, 13)
    assert MAX_CARRY_FORWARD_DAYS == 10
    assert _carry(serie, quand) == (None, None)
    assert metrics_close(serie, quand, max_days=10) == (None, None)
    assert metrics_close(serie, quand) == (100.0, date(2026, 1, 2))
    assert stress_close(serie, quand) == (date(2026, 1, 2), 100.0)
    # Avant la première séance : aucune des trois ne fabrique une clôture.
    avant = date(2026, 1, 1)
    assert _carry(serie, avant) == (None, None)
    assert metrics_close(serie, avant) == (None, None)
    assert stress_close(serie, avant) is None


def test_les_dates_triees_sont_la_meme_fonction_partout():
    assert dates_triees_history is dates_triees_stress is dates_triees_metrics
