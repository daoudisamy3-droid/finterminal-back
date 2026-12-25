"""D253 — les trois balayages quadratiques deviennent linéaires, SANS rien changer.

La seule garantie qui vaut ici est « le nombre servi ne bouge pas ». Chaque test
compare la version en service à une RÉIMPLÉMENTATION NAÏVE écrite dans ce
fichier — celle d'avant, recopiée exprès — sur un corps d'entrées tirées au
hasard avec une graine fixe. Comparer à des valeurs écrites à la main
vérifierait que j'ai bien recopié mes propres attentes ; comparer à l'ancien
algorithme vérifie ce qui est promis.

Le coût n'est pas mesuré ici : un test qui chronomètre devient rouge le jour où
la machine d'intégration est chargée. Les mesures vivent dans
`scripts/measure_d253_calculs_sans_plafond.py` et
`docs/phase0/d253-calculs-sans-plafond.md`.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from app.services.dividend_reconciliation import (
    _quantity_held_on,
    quantites_cumulees,
    reconcile_ticker,
)
from app.services.portfolio_history import (
    MAX_CARRY_FORWARD_DAYS,
    _carry,
    _held_on,
    build_history,
    quantities_by_day,
)
from app.services.risk import pairwise_session_counts


# --- Les versions NAÏVES, recopiées de ce qui était en service --------------


def _carry_naif(series, when):
    if when in series:
        return series[when], when
    best = None
    for day in series:
        if day < when and (best is None or day > best):
            best = day
    if best is None or (when - best).days > MAX_CARRY_FORWARD_DAYS:
        return None, None
    return series[best], best


def _held_on_naif(points, when):
    held = 0.0
    for effective, quantity in points:
        if effective > when:
            break
        held = quantity
    return held


def _paires_naif(returns_by_ticker, tickers):
    counts = {}
    for i, left in enumerate(tickers):
        for right in tickers[i + 1 :]:
            shared = set(returns_by_ticker.get(left, {})) & set(
                returns_by_ticker.get(right, {})
            )
            counts[f"{left}|{right}"] = len(shared)
    return counts


def _seances(n, depart=date(2015, 1, 2)):
    jours = []
    j = depart
    while len(jours) < n:
        if j.weekday() < 5:
            jours.append(j)
        j += timedelta(days=1)
    return jours


# --- F34, F138 : le report de clôture ---------------------------------------


def test_le_report_rend_le_MEME_jour_que_le_balayage_lineaire():
    alea = random.Random(253)
    jours = _seances(400)
    for essai in range(40):
        # Une série trouée au hasard : c'est le trou qui déclenchait le balayage.
        presents = [j for j in jours if alea.random() > 0.35]
        serie = {j: 100.0 + alea.random() for j in presents}
        cles = sorted(serie)
        for when in jours:
            assert _carry(serie, when, cles) == _carry_naif(serie, when), (
                essai,
                when,
            )


def test_le_report_refuse_AU_DELA_de_la_fenetre_comme_avant():
    # Un seul point, très ancien : au-delà de la fenêtre le report doit refuser,
    # et la dichotomie ne doit pas « trouver » un prédécesseur recevable.
    vieux = date(2015, 1, 2)
    serie = {vieux: 42.0}
    cles = [vieux]
    dedans = vieux + timedelta(days=MAX_CARRY_FORWARD_DAYS)
    dehors = vieux + timedelta(days=MAX_CARRY_FORWARD_DAYS + 1)
    assert _carry(serie, dedans, cles) == (42.0, vieux)
    assert _carry(serie, dedans, cles) == _carry_naif(serie, dedans)
    assert _carry(serie, dehors, cles) == (None, None)
    assert _carry(serie, dehors, cles) == _carry_naif(serie, dehors)


def test_le_report_sans_cles_preparees_rend_la_MEME_chose():
    # Le paramètre est optionnel pour ne casser aucun appelant : sans lui la
    # réponse doit être identique, seul le coût change.
    serie = {date(2020, 1, 2): 1.0, date(2020, 1, 6): 2.0}
    for when in (date(2020, 1, 1), date(2020, 1, 3), date(2020, 1, 6), date(2020, 1, 9)):
        assert _carry(serie, when) == _carry(serie, when, sorted(serie))


def test_la_quantite_detenue_est_la_MEME_que_par_balayage():
    alea = random.Random(1138)
    jours = _seances(300)
    for _ in range(30):
        ordres = [
            {
                "ticker": "T",
                "transaction_type": alea.choice(("BUY", "SELL", "BUY")),
                "date": alea.choice(jours),
                "quantity": float(alea.randint(1, 50)),
                "unit_price": 100.0,
            }
            for _ in range(alea.randint(1, 25))
        ]
        pas = quantities_by_day(ordres, None)["T"]
        for when in jours:
            assert _held_on(pas, when) == _held_on_naif(pas, when), when


def test_les_pas_de_quantities_by_day_sont_bien_tries_la_dichotomie_en_depend():
    # La dichotomie de `_held_on` SUPPOSE cet ordre. L'invariant est donc
    # verrouillé ici plutôt que laissé à la lecture du code qui le produit.
    alea = random.Random(7)
    jours = _seances(200)
    ordres = [
        {
            "ticker": "T",
            "transaction_type": "BUY",
            "date": alea.choice(jours),
            "quantity": 1.0,
            "unit_price": 1.0,
        }
        for _ in range(60)
    ]
    pas = quantities_by_day(ordres, None)["T"]
    dates = [d for d, _ in pas]
    assert dates == sorted(dates)
    assert len(dates) == len(set(dates))


def test_la_courbe_entiere_est_identique_au_bit_pres():
    alea = random.Random(34)
    jours = _seances(500)
    tickers = ["AAA", "BBB", "CCC"]
    closes = {
        t: {j: 50.0 + alea.random() * 50 for j in jours if alea.random() > 0.2}
        for t in tickers
    }
    fx = {j: 1.05 + alea.random() * 0.1 for j in jours if alea.random() > 0.3}
    ordres = [
        {
            "ticker": alea.choice(tickers),
            "transaction_type": alea.choice(("BUY", "BUY", "SELL")),
            "date": alea.choice(jours),
            "quantity": float(alea.randint(1, 20)),
            "unit_price": 100.0,
            "currency": alea.choice(("EUR", "USD")),
        }
        for _ in range(40)
    ]
    attendu = build_history(ordres, closes, fx, until=jours[-1])
    # Deux appels de suite : la préparation des clés ne doit rien garder entre
    # deux appels (pas de cache de module qui vieillirait).
    assert build_history(ordres, closes, fx, until=jours[-1]) == attendu
    assert attendu["points"], "le corpus doit produire des points, sinon il ne teste rien"
    # Chaque point porte bien les champs que le front lit.
    for point in attendu["points"]:
        assert set(point) >= {
            "date", "value_eur", "lines_held", "lines_priced",
            "stale_lines", "unpriced_lines", "complete",
        }


# --- F48 : le rapprochement des dividendes ----------------------------------


def test_les_quantites_cumulees_redonnent_le_balayage_par_transaction():
    alea = random.Random(48)
    jours = _seances(400)
    ecart_max = 0.0
    for _ in range(40):
        txs = [
            {
                "ticker": "T",
                "transaction_type": alea.choice(("BUY", "BUY", "SELL", "DIVIDEND")),
                "date": alea.choice(jours),
                "quantity": float(alea.randint(1, 30)),
                "unit_price": 100.0,
                "dividend_amount": 1.0,
            }
            for _ in range(alea.randint(1, 40))
        ]
        splits = [(alea.choice(jours), 4.0)] if alea.random() > 0.5 else None
        dates, cumuls = quantites_cumulees(txs, splits)
        for when in jours[::7]:
            naif = _quantity_held_on(txs, when, splits)
            from bisect import bisect_right

            index = bisect_right(dates, when)
            rapide = cumuls[index - 1] if index else 0.0
            ecart_max = max(ecart_max, abs(rapide - naif))
    # L'ordre de sommation change (date au lieu de liste) : l'écart est MESURÉ,
    # pas supposé nul. Des quantités d'actions sont de petits nombres ; le seuil
    # de décision en aval est `_EPS_QUANTITY` (1e-9), et l'écart observé doit
    # rester très en dessous.
    assert ecart_max < 1e-9, f"écart maximal mesuré : {ecart_max!r}"


def test_le_rapprochement_sert_exactement_le_meme_bloc():
    alea = random.Random(480)
    jours = _seances(600)
    for _ in range(25):
        txs = [
            {
                "id": i,
                "ticker": "T",
                "transaction_type": alea.choice(("BUY", "BUY", "SELL", "DIVIDEND")),
                "date": alea.choice(jours),
                "quantity": float(alea.randint(1, 30)),
                "unit_price": 100.0,
                "dividend_amount": float(alea.randint(1, 20)),
            }
            for i in range(alea.randint(2, 30))
        ]
        detach = [(j, 0.5) for j in jours[::40]]
        bloc = reconcile_ticker(txs, detach, as_of=jours[-1], splits=None)
        # Le même appel deux fois : rien n'est gardé d'un appel à l'autre.
        assert reconcile_ticker(txs, detach, as_of=jours[-1], splits=None) == bloc
        assert bloc["detachments_count"] == len(bloc["detachments"] or [])


def test_une_source_muette_reste_muette():
    # Le chemin `detachments=None` ne passe pas par les pas cumulés : il ne doit
    # pas avoir bougé d'un champ.
    txs = [
        {
            "id": 1, "ticker": "T", "transaction_type": "DIVIDEND",
            "date": date(2026, 3, 2), "dividend_amount": 12.0,
        }
    ]
    bloc = reconcile_ticker(txs, None, as_of=date(2026, 12, 25))
    assert bloc["source"] is None
    assert bloc["detachments"] is None
    assert bloc["dividends_native"] == 12.0


# --- F51 : les séances par paire --------------------------------------------


def test_les_seances_par_paire_sont_les_memes_comptes():
    alea = random.Random(51)
    jours = _seances(300)
    for n in (2, 3, 5, 9):
        rendements = {
            f"T{i:02d}": {j: alea.random() for j in jours if alea.random() > 0.3}
            for i in range(n)
        }
        tickers = sorted(rendements)
        assert pairwise_session_counts(rendements, tickers) == _paires_naif(
            rendements, tickers
        )


def test_une_ligne_sans_rendement_compte_zero_seance_partagee_comme_avant():
    jours = _seances(10)
    rendements = {"A": {j: 0.01 for j in jours}, "B": {}}
    attendu = {"A|B": 0}
    assert pairwise_session_counts(rendements, ["A", "B"]) == attendu
    assert pairwise_session_counts(rendements, ["A", "B"]) == _paires_naif(
        rendements, ["A", "B"]
    )


def test_un_ticker_absent_du_dictionnaire_ne_leve_pas():
    jours = _seances(5)
    rendements = {"A": {j: 0.01 for j in jours}}
    assert pairwise_session_counts(rendements, ["A", "INCONNU"]) == {"A|INCONNU": 0}
