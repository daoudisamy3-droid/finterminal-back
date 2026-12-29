"""`docs/etat-chantiers.json` est la vue que Daoudi ouvre : la CI la garde honnête.

Trois défauts se sont produits le 2026-11-09, chacun **sans casser le fichier** :
un compteur écrit à la main et faux, un reformatage qui a fait passer un diff de
trois lignes à cinq cents, et **une dette rangée dans le tableau `journal`** —
elle n'apparaissait alors dans aucun compteur, ni ouverte ni livrée.

Ce fichier de test est ce qui empêche les trois de revenir en silence.
"""

from __future__ import annotations

import json

from scripts import format_etat_chantiers as f


def _data() -> dict[str, object]:
    return json.loads(f.ETAT.read_text(encoding="utf-8"))


def test_no_row_sits_in_the_wrong_table():
    """Une ligne qui n'a pas les clés de son tableau est invisible, pas fausse."""
    assert f.misplaced(_data()) == []


def test_the_counters_are_the_ones_the_table_carries():
    data = _data()
    wanted = f.derive(data)
    served = {b["cle"]: b["valeur"] for b in data["barre"]}
    for cle, valeur in wanted.items():
        assert served[cle] == valeur, (
            f"{cle} : {served[cle]} écrit dans la barre, {valeur} dans le tableau"
        )


def test_the_file_is_in_its_form():
    """Le rendu du script est le fichier, à l'octet près (hors fins de ligne)."""
    current = f.ETAT.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert f.render(_data()) == current


def test_rendering_never_changes_the_content():
    data = _data()
    assert json.loads(f.render(data)) == data


def test_every_state_is_one_of_the_known_words():
    """Un état mal accentué s'affiche comme non livré : la page filtre sur `LIVRÉ`."""
    known = {"LIVRÉ", "PRÊT", "EN COURS", "OUVERTE", "BLOQUÉ", "À LIRE"}
    for row in _data()["chantiers"]:
        assert row["etat"] in known, f"{row['ref']} porte l'état {row['etat']!r}"


def test_every_pr_reference_is_a_string():
    """Un numéro de PR écrit en ENTIER gèle les annonces du pilote, sans rien casser ici.

    Mesuré le 2026-12-27 : D291 portait `"pr": 1417` au lieu de `"#1417"`. Le
    fichier restait valide, sa forme et ses compteurs d'accord avec le tableau,
    la CI verte — et `pilote/moteur.py::_explication` faisait
    `re.search(r"#(\\d+)", pr or "")` sur un `int`. Résultat : `TypeError`,
    l'étape d'annonce tombait à CHAQUE tour, `refs_annoncees` n'avançait plus,
    et plus aucun chantier livré n'était annoncé sur Telegram — six heures et
    vingt-sept tours, un sur 1 018 lignes.

    Le type d'un champ n'est pas une préférence de style : c'est le contrat que
    lit un AUTRE programme, et celui-là ne relit pas ce fichier à la main.
    """
    for row in _data()["chantiers"]:
        pr = row.get("pr")
        assert pr is None or isinstance(pr, str), (
            f"{row['ref']} porte pr={pr!r} ({type(pr).__name__}) : "
            'attendu une chaîne comme "#1417", ou `null`'
        )


def _lignes_de_file() -> list[str]:
    chemin = f.ETAT.parent / "chantiers.md"
    return chemin.read_text(encoding="utf-8").splitlines()


def _cellules(ligne: str) -> list[str]:
    """`\\|` est un pipe DANS une cellule, pas un séparateur."""
    return ligne.replace("\\|", "\x00").split("|")


def test_every_queue_row_has_its_header_s_columns():
    """Une ligne qui porte un pipe nu gagne une colonne, donc DÉCALE son état.

    Mesuré le 2026-12-16 : 24 lignes sur 805 ne tombaient pas sur leur en-tête.
    Sept en portaient trop — `agent|samy` (16-2), deux `|| 0` de JavaScript
    (F104), `|W − V|` (D14-b), `/ |base|` (D100), et trois lignes à cinq
    colonnes (F135, F127, D173). Conséquence : `D100` rendait l'état `base` et
    `D173` l'état `Fait`, alors que les deux sont LIVRÉES. Le pilote lit cette
    colonne pour annoncer le prochain chantier à Daoudi.
    """
    attendu, mauvaises = None, []
    for numero, ligne in enumerate(_lignes_de_file(), 1):
        if not ligne.startswith("|"):
            continue
        cases = _cellules(ligne)
        noms = [c.replace("*", "").strip().lower() for c in cases]
        if "état" in noms:
            attendu = len(cases)
            continue
        if attendu is None:
            continue
        if not any(c.strip("-: ") for c in cases):
            continue  # la ligne de séparation du tableau
        if len(cases) != attendu:
            mauvaises.append(f"ligne {numero} ({cases[1].strip()}) : "
                             f"{len(cases) - 2} colonnes au lieu de {attendu - 2}")
    assert mauvaises == [], "\n".join(mauvaises)


def test_the_state_column_is_named_by_its_header():
    """Les tableaux de lots sont `| N° | Lot | État | … |`, celui des dettes
    `| Id | Dette | Symptôme | État |` : l'état n'est pas au même rang. Lire la
    troisième cellule de force, c'est lire le symptôme d'une dette."""
    entetes = [
        [c.replace("*", "").strip().lower() for c in _cellules(l)]
        for l in _lignes_de_file()
        if l.startswith("|") and "état" in
        [c.replace("*", "").strip().lower() for c in _cellules(l)]
    ]
    assert entetes, "aucun en-tête trouvé"
    rangs = {e.index("état") for e in entetes}
    assert rangs == {3, 4}, f"rangs de la colonne État : {sorted(rangs)}"


def test_every_queue_state_begins_with_a_known_word():
    """Le même contrôle que sur le JSON, mais sur la FILE — et le Markdown était
    le menteur des deux.

    Mesuré le 2026-12-16 : `D100` commençait par « base », `D173` par « Fait »
    et `D5` par « traitée », alors que `docs/etat-chantiers.json` portait déjà
    les trois en LIVRÉ. Un état qui ne commence pas par son mot se lit comme
    non livré — et le pilote ne reconnaît `PRÊT` que par le DÉBUT de la cellule.
    """
    connus = ("LIVRÉ", "LIVRÉE", "PRÊT", "EN COURS", "OUVERTE", "BLOQUÉ", "À LIRE")
    attendu, fautives = None, []
    for numero, ligne in enumerate(_lignes_de_file(), 1):
        if not ligne.startswith("|"):
            continue
        cases = _cellules(ligne)
        noms = [c.replace("*", "").strip().lower() for c in cases]
        if "état" in noms:
            attendu = noms.index("état")
            continue
        if attendu is None or attendu >= len(cases) - 1:
            continue
        if not any(c.strip("-: ") for c in cases):
            continue
        etat = cases[attendu].replace("*", "").strip()
        if not etat:
            continue
        if not etat.startswith(connus):
            fautives.append(f"ligne {numero} ({cases[1].strip()}) : état « {etat[:40]} »")
    assert fautives == [], "\n".join(fautives)


def test_every_queue_row_sits_in_the_table_of_its_prefix():
    """Un lot rangé dans le tableau des dettes PASSE DEVANT les dettes.

    Mesuré le 2026-12-16 sur `main` : `F136`, une feuille du front, était PRÊT
    **dans le tableau des dettes**, donc première de l'ordre que
    `docs/reveil-agent.md` fait suivre — avant `D203-2`, `D208-3`, `D212`,
    `D210-2` et `D213`. 32 lignes étaient dans le mauvais tableau, dont 31
    livrées : le piège était armé, il n'attendait qu'un état `PRÊT`.

    Le préfixe attendu d'un tableau est celui que ses propres lignes portent en
    majorité, jamais une liste écrite ici — une liste se périme, un décompte non.
    """
    import re

    tables, courant = [], None
    for numero, ligne in enumerate(_lignes_de_file(), 1):
        if not ligne.startswith("|"):
            continue
        cases = _cellules(ligne)
        noms = [c.replace("*", "").strip().lower() for c in cases]
        if "état" in noms:
            courant = {"entete": numero, "comptes": {}, "lignes": []}
            tables.append(courant)
            continue
        if courant is None:
            continue
        trouve = re.match(r"^([A-Z]+)\d", cases[1].strip())
        if not trouve:
            continue
        prefixe = trouve.group(1)
        courant["comptes"][prefixe] = courant["comptes"].get(prefixe, 0) + 1
        courant["lignes"].append((numero, cases[1].strip(), prefixe))

    connus = set()
    for table in tables:
        if table["comptes"]:
            connus.add(max(table["comptes"], key=table["comptes"].get))

    fautives = []
    for table in tables:
        if not table["comptes"]:
            continue
        attendu = max(table["comptes"], key=table["comptes"].get)
        for numero, ident, prefixe in table["lignes"]:
            if prefixe != attendu and prefixe in connus:
                fautives.append(
                    f"ligne {numero} ({ident}) : dans le tableau « {attendu} », "
                    f"en-tête ligne {table['entete']}"
                )
    assert fautives == [], "\n".join(fautives)
def test_the_view_carries_every_line_of_the_queue_and_no_other():
    """La vue et la file portent les MÊMES références.

    Mesuré le 2026-12-19 : la file portait 587 lots quand la vue n'en comptait
    que 562, et les **25 lignes manquantes étaient les lots PRÊTS du Parallèle**
    — le travail classé prioritaire, invisible sur le téléphone. Trois
    références (`R75-10`, `R75-11`, `R75-15`) traînaient en sens inverse.

    Le point à retenir : **les compteurs de la barre étaient JUSTES.** Ils
    dérivent du tableau, exactement comme ce fichier l'exige depuis le
    2026-11-09 — et c'est le tableau qui avait un trou. Une dérivation ne vaut
    que ce dont elle dérive, donc la vue est maintenant confrontée à sa source.
    """
    absents, perimes = f.ref_drift(_data())
    assert absents == [], f"la file les porte, la vue les ignore : {absents}"
    assert perimes == [], f"la vue les porte, la file ne les connaît plus : {perimes}"


def test_the_queue_and_the_view_agree_row_by_row():
    """Même référence des deux côtés ne suffit pas : même ÉTAT, même PR (D303).

    Mesuré le 2026-12-28 : R89-1c était « **LIVRÉ** (#1424) » dans la file et
    `PRÊT`, PR vide, dans la vue de la MÊME branche — et `--check` comme ce
    fichier disaient oui. **La file fait foi** ; en cas d'échec, c'est la ligne
    de `docs/etat-chantiers.json` qu'on corrige.
    """
    assert f.row_disagreements(_data()) == []


def test_the_r89_1c_case_makes_the_check_fail(tmp_path, monkeypatch, capsys):
    """Rejoue le cas réel : une ligne livrée dans la file, `PRÊT` sans PR dans la vue."""
    data = _data()
    tetes = {
        ref: f._pr_de_tete(cellule) for ref, (_, cellule) in f.queue_states().items()
    }
    cible = next(
        r for r in data["chantiers"]
        if r["etat"] == f.LIVRE and f._NUMERO_DE_PR.search(tetes.get(r["ref"], ""))
    )
    cible["etat"], cible["pr"] = "PRÊT", ""
    faux = tmp_path / "etat-chantiers.json"
    faux.write_text(f.render(data), encoding="utf-8")
    monkeypatch.setattr(f, "ETAT", faux)

    assert f.main(["--check"]) == 1
    erreurs = [l for l in capsys.readouterr().err.splitlines() if f"{cible['ref']} :" in l]
    assert len(erreurs) == 2, erreurs  # l'état ET la PR, chacun nommé


def test_the_state_word_is_read_where_the_pilot_reads_it():
    assert f._mot_d_etat("**LIVRÉE** — arrivée sur `main` par `#271`") == "LIVRÉ"
    assert f._mot_d_etat("**PRÊT après R89-2**") == "PRÊT"
    assert f._mot_d_etat("**LIVRÉ — ÉCARTÉ** (2026-12-12)") == "LIVRÉ"
    assert f._mot_d_etat("Fait le 2026-12-16") is None


def test_only_the_prs_that_follow_the_state_word_are_the_line_s():
    """Une PR citée plus loin dans la cellule est un contexte, pas la ligne.

    Les quatre formes viennent de la file (`R89-1c`, `13-1`, `F4`, `D37`).
    """
    numeros = lambda c: set(f._NUMERO_DE_PR.findall(f._pr_de_tete(c)))  # noqa: E731
    assert numeros("**LIVRÉ** (#1424)") == {"1424"}
    assert numeros("**LIVRÉ** `#252` (protocole et sonde) + `#478` (la lecture)") == {
        "252", "478"
    }
    assert numeros("**LIVRÉ** `front#158` à `front#163` — découpée en F4-a") == {
        "158", "163"
    }
    assert numeros("**BLOQUÉ** — **D37-0 rendue** `#588` (`docs/phase0/x.md`)") == set()
    assert numeros("**LIVRÉ** `#1325` (F2 : FastAPI) et `#1347` (F61). Mesuré `#9`") == {
        "1325", "1347"
    }


def test_a_missing_or_invented_line_makes_the_check_fail(tmp_path, monkeypatch, capsys):
    """Le contrôle doit REFUSER, pas corriger en silence.

    Sans ce test, le garde-fou pourrait ne rien détecter sans que rien ne le
    dise : c'est le défaut qu'il est censé fermer, un cran au-dessus.
    """
    data = _data()
    retire = data["chantiers"][-1]["ref"]
    data["chantiers"] = data["chantiers"][:-1] + [
        {"ref": "ZZ999", "type": "lot", "titre": "inventée", "etat": "PRÊT", "pr": "", "note": ""}
    ]
    faux = tmp_path / "etat-chantiers.json"
    faux.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    monkeypatch.setattr(f, "ETAT", faux)

    assert f.main(["--check"]) == 1
    erreurs = capsys.readouterr().err
    assert retire in erreurs and "ZZ999" in erreurs
