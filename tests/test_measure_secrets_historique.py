"""R138 : le lecteur d'historique ne rend jamais une valeur, seulement des noms."""

from scripts.measure_secrets_historique import (
    classer,
    lignes_ajoutees,
    nom_de_variable,
    resumer,
)

DIFF = [
    b"@@COMMIT aaaaaaaaaaaaaaaa\n",
    b"diff --git a/app/x.py b/app/x.py\n",
    b"--- a/app/x.py\n",
    b"+++ b/app/x.py\n",
    b"@@ -0,0 +1,2 @@\n",
    b"+FAKE_TOKEN = 'valeur-fictive'\n",
    b"-ancienne ligne supprimee\n",
    b"+autre ligne\n",
    b"@@COMMIT bbbbbbbbbbbbbbbb\n",
    b"+++ b/README.md\n",
    b"+texte\n",
]


def test_only_added_lines_with_their_commit_and_file():
    sortie = list(lignes_ajoutees(DIFF))
    assert sortie == [
        ("aaaaaaaaaaaaaaaa", "app/x.py", "FAKE_TOKEN = 'valeur-fictive'"),
        ("aaaaaaaaaaaaaaaa", "app/x.py", "autre ligne"),
        ("bbbbbbbbbbbbbbbb", "README.md", "texte"),
    ]


def test_file_headers_are_not_content():
    assert not any(l.startswith("++") for _, _, l in lignes_ajoutees(DIFF))


def test_variable_name_never_the_value():
    assert nom_de_variable("FINNHUB_API_KEY = 'xyz'") == "FINNHUB_API_KEY"
    assert nom_de_variable("une phrase sans nom") is None
    assert "xyz" not in (nom_de_variable("FINNHUB_API_KEY = 'xyz'") or "")


def test_lockfile_hashes_and_entropy_alone_are_noise():
    assert classer("package-lock.json", "Secret Keyword") == "bruit"
    assert classer("src/a.js", "Base64 High Entropy String") == "bruit"
    assert classer("app/x.py", "Secret Keyword") == "candidat"
    # une cle hexadecimale n'est vue que par l'entropie : sa ligne la sauve
    assert classer("app/x.py", "Hex High Entropy String", "FRED_API_KEY = '…'") == "candidat"
    assert classer("package-lock.json", "Hex High Entropy String", "api_key") == "bruit"


def test_placeholder_values_are_sorted_out_but_a_real_looking_one_is_not():
    from scripts.measure_secrets_historique import est_factice

    assert est_factice("test-key-123")
    assert est_factice("xxxxxxxxxxxxxxxx")
    assert not est_factice("Zq8LwP4mRtV9nB2KdY6HsJ3C")


def test_verdict_short_values_are_not_keys_but_long_unmarked_ones_are_checked():
    from scripts.measure_secrets_historique import verdict

    assert verdict("bruit", "Zq8LwP4mRtV9nB2KdY6HsJ3C") is None
    assert verdict("candidat", None) is None
    assert verdict("candidat", "test-key-1234567890abcdef") == "factice"
    assert verdict("candidat", "Zq8LwP4mR") == "court"
    assert verdict("candidat", "Zq8LwP4mRtV9nB2KdY6HsJ3C") == "a_verifier"


def test_summary_groups_by_file_detector_and_name_without_values():
    resultat = {
        "lignes_ajoutees": 10,
        "trouvailles": [
            {"commit": "aaa", "fichier": "a.py", "detecteur": "Secret Keyword",
             "nom": "X_KEY", "classe": "candidat"},
            {"commit": "bbb", "fichier": "a.py", "detecteur": "Secret Keyword",
             "nom": "X_KEY", "classe": "candidat"},
            {"commit": "ccc", "fichier": "package-lock.json",
             "detecteur": "Secret Keyword", "nom": None, "classe": "bruit"},
        ],
    }
    r = resumer("back", resultat, 5)
    assert (r["detections"], r["bruit"], r["candidats"]) == (3, 1, 2)
    assert r["a_regarder"] == [
        {"fichier": "a.py", "detecteur": "Secret Keyword", "nom": "X_KEY",
         "commits": ["aaa", "bbb"]}
    ]
