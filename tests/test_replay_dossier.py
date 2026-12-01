"""Lot 25-2 : le rappel d'un dossier — ce qui a bougé depuis le rapport.

La relecture est une transcription `claude -p` de la même forme que celle du
dossier (24-1) : les fabriques de `test_report_dossier` servent aux deux.
"""

from __future__ import annotations

import json

from scripts.replay_dossier import compare, differences, main
from scripts.report_dossier import assemble
from tests.test_report_dossier import NOW, _prompt, _result, _use, _write


def _envelope(body: dict, status: int = 200) -> str:
    return json.dumps({"http_status": status, "body": body})


def _session(tmp_path, name: str, calls: list[tuple[str, dict, str]]):
    events = [_prompt("note du matin")]
    for i, (tool, args, text) in enumerate(calls):
        events.append(_use(f"t{i}", tool, args, "2026-12-01T06:00:01Z"))
        events.append(_result(f"t{i}", text, "2026-12-01T06:00:02Z"))
    folder = tmp_path / name
    folder.mkdir()
    return _write(folder, events)


def _one(tmp_path, before: str, after: str, tool="ticker_quote", args=None):
    args = args or {"symbol": "NVO"}
    dossier = assemble(_session(tmp_path, "avant", [(tool, args, before)]), "morning", None, NOW)
    again = assemble(_session(tmp_path, "apres", [(tool, args, after)]), "morning", None, NOW)
    (row,) = compare(dossier, again["calls"])["calls"]
    return row


def test_meme_corps_meme_empreinte(tmp_path):
    row = _one(tmp_path, _envelope({"a": 1, "b": 2.5}), _envelope({"b": 2.5, "a": 1}))
    assert row["status"] == "identique"
    assert row["moved"] == []


def test_seuls_des_champs_volatils_changent(tmp_path):
    row = _one(
        tmp_path,
        _envelope({"data": [{"price": 40.1, "computed_at": "06:00", "name": "Novo"}], "fetched_at": "a"}),
        _envelope({"data": [{"price": 41.0, "computed_at": "07:00", "name": "Novo"}], "fetched_at": "b"}),
    )
    assert row["status"] == "volatil_seul"
    assert row["moved"] == []
    assert row["masked"] == 3


def test_une_donnee_qui_a_bouge_est_nommee_avec_avant_et_apres(tmp_path):
    row = _one(
        tmp_path,
        _envelope({"data": {"target": 50, "price": 40}}),
        _envelope({"data": {"target": 47, "price": 41, "note": "x"}}),
    )
    assert row["status"] == "a_bouge"
    assert row["moved"] == [
        {"path": "body.data.note", "kind": "cle_ajoutee", "before": None, "after": "x"},
        {"path": "body.data.target", "kind": "valeur", "before": 50, "after": 47},
    ]
    assert row["masked"] == 1


def test_une_liste_qui_change_de_longueur_est_une_seule_difference():
    moved, masked = differences({"data": [1, 2]}, {"data": [3, 1, 2]})
    assert moved == [{"path": "data", "kind": "longueur", "before": 2, "after": 3}]
    assert masked == 0


def test_une_liste_reordonnee_est_dite_telle():
    moved, _ = differences({"data": [{"a": 1}, {"a": 2}]}, {"data": [{"a": 2}, {"a": 1}]})
    assert [m["kind"] for m in moved] == ["ordre"]


def test_null_et_zero_ne_sont_pas_egaux_mais_2200_et_2200_virgule_zero_si():
    assert differences({"x": None}, {"x": 0})[0][0]["kind"] == "valeur"
    assert differences({"x": 2200}, {"x": 2200.0}) == ([], 0)


def test_un_statut_http_different(tmp_path):
    row = _one(tmp_path, _envelope({"a": 1}), json.dumps({"http_status": 503, "error": "down"}))
    assert row["status"] == "statut_different"
    assert (row["http_before"], row["http_after"]) == (200, 503)


def test_un_appel_non_relance_ou_sans_reponse_est_nomme_pas_juge(tmp_path):
    dossier = assemble(
        _session(tmp_path, "avant", [
            ("ticker_quote", {"symbol": "NVO"}, _envelope({"a": 1})),
            ("ticker_quote", {"symbol": "RIO"}, "refus du client"),
        ]),
        "morning", None, NOW,
    )
    result = compare(dossier, [])
    assert [r["status"] for r in result["calls"]] == ["non_relance", "sans_reponse"]


def test_un_lot_de_titres_se_compare_symbole_par_symbole(tmp_path):
    def batch(target):
        return json.dumps({"results": [
            {"symbol": "NVO", "response": {"http_status": 200, "body": {"target": 1}}},
            {"symbol": "RIO", "response": {"http_status": 200, "body": {"target": target}}},
        ], "http_statuses": {"200": 2}})

    row = _one(tmp_path, batch(2), batch(3), tool="tickers_batch", args={"symbols": ["NVO", "RIO"]})
    assert row["status"] == "a_bouge"
    assert [m["path"] for m in row["moved"]] == ["results.1.response.body.target"]


def test_le_script_ecrit_le_rappel_a_cote_du_dossier(tmp_path):
    before = _session(tmp_path, "avant", [("ticker_quote", {"symbol": "NVO"}, _envelope({"target": 1}))])
    after = _session(tmp_path, "apres", [("ticker_quote", {"symbol": "NVO"}, _envelope({"target": 2}))])
    dossier = tmp_path / "d.json"
    dossier.write_text(json.dumps(assemble(before, "morning", None, NOW)), encoding="utf-8")
    assert main([str(dossier), "--transcript", str(after)]) == 1
    written = (tmp_path / "d.rappel.md").read_text(encoding="utf-8")
    assert "1 a bougé" in written
    assert "ticker_quote" in written and "body.target : 1 → 2" in written
    assert json.loads((tmp_path / "d.rappel.json").read_text(encoding="utf-8"))["counts"]["a_bouge"] == 1


def test_les_codes_de_sortie(tmp_path):
    session = _session(tmp_path, "avant", [("ticker_quote", {"symbol": "NVO"}, _envelope({"a": 1}))])
    dossier = tmp_path / "d.json"
    dossier.write_text(json.dumps(assemble(session, "morning", None, NOW)), encoding="utf-8")
    assert main([str(dossier), "--transcript", str(session)]) == 0
    assert main([str(tmp_path / "absent.json"), "--transcript", str(session)]) == 2
    # Aucun appel relu : rien d'écrit, ce n'est pas « tout est stable ».
    empty = _session(tmp_path, "vide", [])
    (tmp_path / "d.rappel.json").unlink()
    assert main([str(dossier), "--transcript", str(empty)]) == 3
    assert not (tmp_path / "d.rappel.json").exists()


def test_la_commande_de_relecture_n_autorise_que_les_outils_du_dossier(tmp_path):
    from scripts.replay_dossier import replay_command

    dossier = {"calls": [
        {"tool": "ticker_quote", "arguments": {"symbol": "NVO"}},
        {"tool": "ticker_quote", "arguments": {"symbol": "NVO"}},
        {"tool": "watchlist", "arguments": {}},
    ]}
    command, prompt = replay_command(dossier, "claude", "abc")
    allowed = command[command.index("--allowedTools") + 1]
    assert allowed == "mcp__claude_ai_FinTerminal__ticker_quote,mcp__claude_ai_FinTerminal__watchlist"
    assert command[command.index("--session-id") + 1] == "abc"
    # Un appel répété n'est relancé qu'une fois.
    assert prompt.count('"symbol": "NVO"') == 1
    assert "watchlist {}" in prompt
