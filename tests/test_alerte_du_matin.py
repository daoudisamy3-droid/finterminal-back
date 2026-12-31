"""R139 : l'alerte du matin — ne parle que quand le surveillant a une alerte.

Les deux pannes servent de cas : elles sont recopiées du `/health` lu au MCP le
2026-12-31 à 00:22 UTC (`exclusions` : dernier passage en échec le 26/12 ;
`b3_market_cap` : passage du 30/12 21:30 non constaté), réduites aux champs que
le surveillant lit.
"""

from __future__ import annotations

import json

from scripts import alerte_du_matin as am


def _jeu(*, observed=True, stale=False, last_run=None, age=1, cap=4):
    return {
        "snapshot_date": "2026-12-30",
        "age_days": age,
        "max_age_days": cap,
        "stale": stale,
        "unavailable_reason": None,
        "schedule": {
            "mode": "scheduled",
            "job": "x",
            "cron": "0 4 * * 6",
            "last_expected_run_at": "2026-12-26T04:00:00+00:00",
            "declared_on": "2026-11-01",
            "last_run": last_run,
            "expected_run_observed": observed,
        },
    }


def _veilleur(observed=True):
    return {
        "expected_run_observed": observed,
        "last_expected_run_at": "2026-12-30T06:00:00+00:00",
        "last_run": {
            "outcome": "ok",
            "exit_code": 1,
            "reason": "ALERTE | 2 à signaler",
            "started_at": "2026-12-30T06:02:10+00:00",
        },
    }


def _sain():
    return {
        "freshness": {"bis": _jeu()},
        "watchdog": _veilleur(),
        "watchdog_witness": _veilleur(),
        "yahoo_lines": {
            "checked_on": "2026-12-30",
            "disappeared": [],
            "absent_everywhere": [],
            "not_judged": [],
        },
    }


def _en_panne():
    h = _sain()
    h["freshness"]["exclusions"] = _jeu(
        stale=True,
        age=53,
        cap=10,
        last_run={
            "outcome": "failed",
            "exit_code": 1,
            "reason": "étape 1/1 en échec (code 1) : scripts.refresh_exclusions",
            "started_at": "2026-12-26T04:02:34+00:00",
        },
    )
    h["freshness"]["b3_market_cap"] = _jeu(
        observed=False,
        last_run={"outcome": "ok", "exit_code": 0, "started_at": "2026-12-29T21:33:53+00:00"},
    )
    return h


def test_rien_a_signaler_ne_dit_rien(tmp_path, capsys):
    f = tmp_path / "h.json"
    f.write_text(json.dumps({"http_status": 200, "body": _sain()}), encoding="utf-8")
    assert am.main(["--health", str(f)]) == am.EXIT_OK
    assert capsys.readouterr().out == ""


def test_les_deux_pannes_reelles_sont_dites_en_clair(tmp_path, capsys):
    f = tmp_path / "h.json"
    f.write_text(json.dumps({"body": _en_panne()}), encoding="utf-8")
    assert am.main(["--health", str(f)]) == am.EXIT_ALERT
    out = capsys.readouterr().out
    assert out.startswith("FinTerminal : 2 mises à jour automatiques sont en panne.")
    assert "exclusions : la mise à jour a planté" in out
    assert "b3_market_cap : la mise à jour n'est pas passée" in out


def test_un_surveillant_muet_est_une_alerte():
    h = _sain()
    h["watchdog"] = _veilleur(observed=False)
    assert any(l.startswith("watchdog |") for l in am.alertes(h))


def test_l_arriere_amont_ne_parle_pas():
    # Même règle que le surveillant : ce qu'aucun rafraîchissement n'éteint
    # n'est pas une alerte quotidienne. On ne le teste pas par un payload
    # fabriqué : on vérifie que `alertes` n'ajoute que les lignes du premier
    # rang de `_verdict`.
    h = _sain()
    alerts, _u, _s, arriere = am._verdict(h["freshness"])
    assert am.alertes(h) == alerts and arriere == []


def test_illisible_se_dit_et_sort_en_3(tmp_path, capsys):
    f = tmp_path / "h.json"
    f.write_text('{"body": {"status": "ok"}}', encoding="utf-8")
    assert am.main(["--health", str(f)]) == am.EXIT_UNREADABLE
    assert "Rien n'a pu être vérifié" in capsys.readouterr().out
    assert am.main(["--health", str(tmp_path / "absent.json")]) == am.EXIT_UNREADABLE


def test_un_message_reste_sous_le_plafond_telegram():
    lignes = [f"jeu{i} | JEU PÉRIMÉ | âge 99 j >= seuil 10 j" for i in range(400)]
    texte = am.message(lignes)
    assert len(texte) <= 4096
    assert "autre(s)" in texte.splitlines()[-1]
