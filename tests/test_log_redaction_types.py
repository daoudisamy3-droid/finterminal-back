"""D246 — la clé sortait en clair, et le test qui veillait dessus était vert.

Faille **F11** de l'audit du 2026-12-19 (`app/log_redaction.py`). Le filtre ne
traitait un argument de log que s'il était une `str` — or `httpx` passe l'URL
comme un objet **`httpx.URL`**. Mesuré le 2026-12-25 :

    msg   : 'HTTP Request: %s %s "%s %d %s"'
    arg0  : str   GET
    arg1  : URL   https://…/stable/profile?symbol=RIO&apikey=CLE-SECRETE-123456
    arg2  : str   HTTP/1.1

**Le second étage du piège est le plus instructif.** Le test existant
(`test_estimates_snapshot.py`) reproduisait bien la forme de l'appel de `httpx`
— un `msg` à `%s` et l'URL dans `args` — mais il fabriquait le `LogRecord` à la
main **avec une chaîne**. Il imitait la FORME sans les TYPES, et le seul détail
qui comptait était le type.

D'où la règle appliquée ici : **on fait produire la ligne par la vraie
bibliothèque**, via `httpx.MockTransport`, qui ne touche pas le réseau.
"""

from __future__ import annotations

import logging

import httpx
import pytest

from app.log_redaction import install_secret_redaction, redact

CLE = "CLE-SECRETE-123456"


@pytest.fixture
def lignes(monkeypatch: pytest.MonkeyPatch) -> list[logging.LogRecord]:
    """Capture ce que `httpx` journalise RÉELLEMENT, filtre installé."""
    captures: list[logging.LogRecord] = []

    class Mouchard(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captures.append(record)

    journal = logging.getLogger("httpx")
    mouchard = Mouchard()
    journal.addHandler(mouchard)
    ancien = journal.level
    journal.setLevel(logging.INFO)
    install_secret_redaction()
    yield captures
    journal.removeHandler(mouchard)
    journal.setLevel(ancien)


def _appeler(url: str, params: dict[str, str]) -> None:
    transport = httpx.MockTransport(lambda requete: httpx.Response(200, json={}))
    with httpx.Client(transport=transport) as client:
        client.get(url, params=params)


def test_d246_la_cle_FMP_ne_sort_plus_en_clair_du_vrai_client_httpx(lignes) -> None:
    """Le test qui échouait avant le correctif, sur le chemin RÉEL."""
    _appeler(
        "https://financialmodelingprep.com/stable/profile",
        {"symbol": "RIO", "apikey": CLE},
    )

    assert lignes, "httpx doit avoir journalisé sa requête"
    for enregistrement in lignes:
        assert CLE not in enregistrement.getMessage()
        assert "apikey=***" in enregistrement.getMessage()


def test_d246_l_argument_fautif_est_bien_un_objet_URL_et_non_une_chaine() -> None:
    """La mesure qui explique pourquoi le filtre échouait.

    Si une version future de `httpx` passait une `str`, ce test tomberait — et
    il DOIT tomber, parce que la raison écrite dans le code deviendrait fausse.

    **Le filtre est RETIRÉ le temps de la mesure**, et ce détail a fait échouer
    une première version de ce test : `install_secret_redaction` est globale et
    idempotente, donc un test voisin l'avait déjà posée sur le logger `httpx` —
    elle avait converti l'URL en chaîne expurgée avant qu'on puisse en lire le
    type. On ne peut pas observer le type d'origine à travers le correctif.
    """
    from app.log_redaction import SecretRedactingFilter

    captures: list[logging.LogRecord] = []

    class Mouchard(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captures.append(record)

    journal = logging.getLogger("httpx")
    mouchard = Mouchard()
    journal.addHandler(mouchard)
    journal.setLevel(logging.INFO)
    poses = [f for f in journal.filters if isinstance(f, SecretRedactingFilter)]
    for f in poses:
        journal.removeFilter(f)
    try:
        _appeler("https://x.test/v1", {"apikey": CLE})
    finally:
        journal.removeHandler(mouchard)
        for f in poses:
            journal.addFilter(f)

    args = captures[0].args or ()
    types = [type(a).__name__ for a in args]
    assert "URL" in types, (
        f"httpx ne passe plus d'objet URL ({types}) : relire D246, la raison "
        "écrite dans log_redaction.py n'est plus la bonne"
    )
    assert not isinstance(args[1], str), "c'est ce `not isinstance` qui fuyait"


@pytest.mark.parametrize("parametre", ["apikey", "api_key", "token",
                                       "access_token", "apiKey"])
def test_d246_chaque_nom_de_parametre_secret_est_couvert_sur_le_chemin_reel(
    lignes, parametre: str
) -> None:
    """FRED, Finnhub et Twelve Data n'emploient pas le même nom que FMP."""
    _appeler("https://x.test/v1", {parametre: CLE})

    assert all(CLE not in l.getMessage() for l in lignes)


def test_d246_un_entier_reste_un_entier_et_le_formatage_tient(lignes) -> None:
    """Le garde-fou du correctif : `%d` recevant une chaîne casserait la ligne.

    `httpx` journalise le code de statut avec `%d`. Convertir tous les arguments
    en chaîne « pour être sûr » ferait lever le formatage, donc perdre la ligne
    — un filtre de journal ne doit jamais coûter ce qu'il protège.
    """
    _appeler("https://x.test/v1", {"apikey": CLE})

    enregistrement = lignes[0]
    assert any(isinstance(a, int) for a in enregistrement.args or ()), (
        "le code de statut doit rester un entier"
    )
    assert "200" in enregistrement.getMessage()


def test_d246_une_URL_sans_secret_n_est_PAS_convertie_en_chaine(lignes) -> None:
    """On ne convertit que s'il y a quelque chose à retirer.

    Sinon le filtre changerait le type de tous les arguments de toutes les
    lignes de journal du processus, pour rien.
    """
    _appeler("https://x.test/v1", {"symbol": "RIO"})

    args = lignes[0].args or ()
    assert isinstance(args[1], httpx.URL), (
        "une URL sans secret doit traverser le filtre telle quelle"
    )


def test_d246_le_filtre_ne_leve_sur_AUCUN_type_qu_on_puisse_lui_donner() -> None:
    """Un filtre qui lève fait perdre la ligne qu'il devait protéger."""
    from app.log_redaction import SecretRedactingFilter

    class Hostile:
        def __str__(self) -> str:
            raise RuntimeError("str() refusé")

    filtre = SecretRedactingFilter()
    for valeur in (None, 0, 3.5, b"apikey=x", object(), [1, 2], {"a": 1}):
        enregistrement = logging.LogRecord(
            "x", logging.INFO, "f", 1, "msg %s", (valeur,), None
        )
        assert filtre.filter(enregistrement) is True


def test_d246_redact_reste_juste_sur_une_chaine_nue() -> None:
    """La fonction pure n'a pas changé : le correctif est dans l'APPELANT."""
    assert redact("https://x.test/?apikey=SECRET&b=1") == (
        "https://x.test/?apikey=***&b=1"
    )
