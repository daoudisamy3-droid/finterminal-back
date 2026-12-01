"""Lot 24-3 : la sortie d'un rapport — le tampon posé, le fichier final, les
messages prêts pour Telegram.

Règles du lot 25 (`docs/lots-14-29.md`) : « un rapport non vérifié part marqué
« non vérifié » », et la ligne de statut n'est remplacée que par le
contrôleur, jamais par le rédacteur (gabarits de 24-2).
"""

from __future__ import annotations

import json

from scripts.report_output import TELEGRAM_LIMIT, apply_status, main, split_telegram

DOSSIER = {
    "dossier_id": "d-1",
    "report_type": "morning",
    "calls": [
        {"tool": "ticker_quote", "arguments": {"symbol": "RIO"}, "unavailable_reason": None,
         "received": {"http_status": 200, "body": {"price": 61.37}}},
    ],
}

RAPPORT = "Rapport du matin — 1er décembre, rédigé à 07:30 (Paris)\nStatut : non vérifié\n\nL'essentiel\n- RIO cote {prix} $.\n"


def _run(tmp_path, report_text, dossier=DOSSIER, calculs=None):
    report = tmp_path / "matin.md"
    report.write_text(report_text, encoding="utf-8")
    argv = [str(report), "--out", str(tmp_path / "sortie")]
    if dossier is not None:
        path = tmp_path / "dossier.json"
        path.write_text(dossier if isinstance(dossier, str) else json.dumps(dossier), encoding="utf-8")
        argv += ["--dossier", str(path)]
    if calculs is not None:
        path = tmp_path / "calculs.json"
        path.write_text(json.dumps(calculs), encoding="utf-8")
        argv += ["--calculs", str(path)]
    code = main(argv)
    out = tmp_path / "sortie"
    final = (out / "matin.envoi.md").read_text(encoding="utf-8") if (out / "matin.envoi.md").exists() else None
    messages = json.loads((out / "matin.telegram.json").read_text(encoding="utf-8")) \
        if (out / "matin.telegram.json").exists() else None
    return code, final, messages


def test_sans_ecart_le_controleur_remplace_le_statut_et_pose_son_tampon(tmp_path):
    code, final, messages = _run(tmp_path, RAPPORT.format(prix="61,37"))
    assert code == 0
    lines = final.splitlines()
    assert lines[1].startswith("Statut : vérifié par le contrôleur — 1 chiffre, 1 rappelé")
    assert "non vérifié" not in final.split("## Tampon du contrôleur")[0]
    assert "## Tampon du contrôleur" in final
    assert messages == [final]


def test_un_ecart_laisse_le_rapport_partir_marque_non_verifie(tmp_path):
    code, final, _ = _run(tmp_path, RAPPORT.format(prix="64,10"))
    assert code == 1
    assert final.splitlines()[1] == "Statut : non vérifié — 1 écart sur 1 chiffre (liste en fin de rapport)"
    assert "- ligne 5 : 64,10 $" in final


def test_un_statut_ecrit_par_le_redacteur_est_ecrase(tmp_path):
    # Le rédacteur ne se décerne pas le tampon : sa ligne est remplacée.
    code, final, _ = _run(tmp_path, RAPPORT.format(prix="64,10").replace("non vérifié", "vérifié"))
    assert code == 1
    assert final.count("Statut :") == 1
    assert final.splitlines()[1].startswith("Statut : non vérifié — 1 écart")


def test_les_lignes_du_tampon_sont_celles_du_fichier_envoye(tmp_path):
    # Sans ligne de statut, le contrôleur en insère une : le numéro de ligne
    # d'un écart doit désigner la ligne du rapport ENVOYÉ.
    sans_statut = "Rapport du matin\n\nL'essentiel\n- RIO cote 64,10 $.\n"
    code, final, _ = _run(tmp_path, sans_statut)
    assert code == 1
    assert "- ligne 5 : 64,10 $" in final
    assert final.splitlines()[4] == "- RIO cote 64,10 $."


def test_sans_dossier_le_rapport_part_quand_meme_marque_non_verifie(tmp_path):
    code, final, messages = _run(tmp_path, RAPPORT.format(prix="61,37"), dossier=None)
    assert code == 3
    assert final.splitlines()[1] == "Statut : non vérifié — contrôle impossible : aucun dossier fourni"
    assert "## Tampon du contrôleur" not in final
    assert messages == [final]


def test_un_dossier_illisible_ou_vide_est_nomme(tmp_path):
    code, final, _ = _run(tmp_path, RAPPORT.format(prix="61,37"), dossier="{pas du json")
    assert code == 3
    assert final.splitlines()[1] == "Statut : non vérifié — contrôle impossible : dossier illisible"
    vide = {"dossier_id": "d-2", "calls": [{"tool": "ticker_news", "received": None, "unavailable_reason": "not_json"}]}
    code, final, _ = _run(tmp_path, RAPPORT.format(prix="61,37"), dossier=vide)
    assert code == 3
    assert final.splitlines()[1] == "Statut : non vérifié — contrôle impossible : aucune réponse lisible au dossier"


def test_des_calculs_illisibles_ne_sont_pas_ignores_en_silence(tmp_path):
    code, final, _ = _run(tmp_path, RAPPORT.format(prix="61,37"), calculs={"pas": "une liste"})
    assert code == 3
    assert final.splitlines()[1] == "Statut : non vérifié — contrôle impossible : fichier de calculs illisible"


def test_un_rapport_illisible_n_ecrit_rien(tmp_path):
    code = main([str(tmp_path / "absent.md"), "--out", str(tmp_path / "sortie")])
    assert code == 2
    assert not (tmp_path / "sortie").exists()


def test_un_rapport_sans_ligne_de_statut_la_recoit_sous_son_titre():
    assert apply_status("Titre\n\nTexte\n", "Statut : X") == "Titre\nStatut : X\n\nTexte\n"
    assert apply_status("\n\nTitre\nTexte", "Statut : X") == "\n\nTitre\nStatut : X\nTexte"


def test_les_regles_du_fonds_ne_sont_pas_prises_pour_une_ligne_de_statut():
    # La ligne recopiée des vetos contient « non vérifié » sans commencer par « Statut ».
    veto = "- Contrôleur des rapports : un rapport non vérifié part marqué « non vérifié »."
    text = f"Titre\nStatut : non vérifié\n{veto}\n"
    assert apply_status(text, "Statut : X") == f"Titre\nStatut : X\n{veto}\n"


def test_un_long_rapport_se_coupe_aux_paragraphes_sous_le_plafond_telegram():
    paragraphs = [f"Paragraphe {i} " + "é" * 900 for i in range(12)]
    text = "\n\n".join(paragraphs)
    parts = split_telegram(text)
    assert len(parts) > 1
    assert all(len(p.encode("utf-16-le")) // 2 <= TELEGRAM_LIMIT for p in parts)
    assert parts[0].startswith(f"(1/{len(parts)})\n")
    # Rien de perdu, rien d'ajouté hors des numéros de partie ; chaque coupe
    # tombe après un paragraphe.
    body = [p.split("\n", 1)[1] for p in parts]
    assert "".join(body) == text
    assert all(b.endswith("\n\n") for b in body[:-1])


def test_un_paragraphe_plus_long_que_le_plafond_est_coupe_sans_perte():
    text = "x" * (TELEGRAM_LIMIT * 2 + 10)
    parts = split_telegram(text)
    assert all(len(p) <= TELEGRAM_LIMIT for p in parts)
    assert "".join(p.split("\n", 1)[1] for p in parts) == text


def test_les_emoji_comptent_double_comme_pour_telegram():
    # Telegram compte en unités UTF-16 : un emoji en vaut deux.
    text = "📈" * TELEGRAM_LIMIT
    parts = split_telegram(text)
    assert all(len(p.encode("utf-16-le")) // 2 <= TELEGRAM_LIMIT for p in parts)
    assert "".join(p.split("\n", 1)[1] for p in parts) == text


def test_un_rapport_court_tient_en_un_message_sans_numero():
    assert split_telegram("Rien de notable depuis le dernier rapport.") == ["Rien de notable depuis le dernier rapport."]
