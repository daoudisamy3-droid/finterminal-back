"""D293 — un moteur ne se jette pas sous la session qui le tient.

Protocole et mesures : `docs/phase0/d293-moteur-jete-sous-la-session.md`.

Le défaut, en une phrase : `_with_db` de `test_isin_ticker.py` appelait
`await engine.dispose()` dans un `finally` **placé à l'intérieur** du bloc
`async with ...sessionmaker()... as db`. La connexion aiosqlite était donc
fermée pendant que la session la tenait encore, et c'est `Session.close`, au
sortir du `async with`, qui levait `sqlite3.OperationalError: no active
connection`.

**Ce fichier porte deux choses de nature différente, et la seconde est celle qui
compte.** La première vérifie que le fichier réparé passe. La seconde refuse le
motif **dans tout le dépôt** : sans elle, le prochain helper écrit sur le même
modèle rouvrirait exactement la même porte, et il la rouvrirait en silence tant
que la CI tourne sur une version tolérante.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

TESTS = pathlib.Path(__file__).resolve().parent
ROOT = TESTS.parent


def _dispose_sous_une_session(arbre: ast.AST) -> list[int]:
    """Lignes où un `dispose()` est exécuté session encore ouverte.

    On lit l'ARBRE et pas le texte : le motif tient à l'imbrication de trois
    nœuds (un `async with` de session, un `Try`, un `dispose` dans son
    `finalbody`), et aucune expression régulière ne lit une imbrication. Un
    relevé par `grep` l'aurait manqué ou aurait ramassé les 105 appels légitimes
    du dépôt — mesuré : un seul des 106 est fautif.
    """
    coupables: list[int] = []

    class _Visiteur(ast.NodeVisitor):
        def __init__(self) -> None:
            self.sessions_ouvertes = 0

        def visit_AsyncWith(self, noeud: ast.AsyncWith) -> None:
            ouvre_une_session = any(
                "sessionmaker" in ast.unparse(item.context_expr)
                for item in noeud.items
            )
            self.sessions_ouvertes += ouvre_une_session
            self.generic_visit(noeud)
            self.sessions_ouvertes -= ouvre_une_session

        def visit_Try(self, noeud: ast.Try) -> None:
            if self.sessions_ouvertes:
                for final in noeud.finalbody:
                    for inner in ast.walk(final):
                        if (
                            isinstance(inner, ast.Call)
                            and isinstance(inner.func, ast.Attribute)
                            and inner.func.attr == "dispose"
                        ):
                            coupables.append(inner.lineno)
            self.generic_visit(noeud)

    _Visiteur().visit(arbre)
    return coupables


# --- 1. le fichier réparé -------------------------------------------------


def test_le_fichier_repare_ne_porte_plus_le_motif() -> None:
    fichier = TESTS / "test_isin_ticker.py"
    arbre = ast.parse(fichier.read_text(encoding="utf-8"))
    assert _dispose_sous_une_session(arbre) == []


def test_le_dispose_est_bien_DEHORS_et_toujours_appele() -> None:
    """Déplacer le `finally` ne doit pas l'avoir supprimé.

    Le correctif facile — retirer le `dispose` — ferait passer le test
    précédent en laissant fuiter un moteur par appel, soit une centaine de
    connexions aiosqlite sur la durée du fichier.
    """
    texte = (TESTS / "test_isin_ticker.py").read_text(encoding="utf-8")
    assert "await engine.dispose()" in texte
    arbre = ast.parse(texte)
    fonction = next(
        n for n in ast.walk(arbre)
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "_go"
    )
    essais = [n for n in fonction.body if isinstance(n, ast.Try)]
    assert len(essais) == 1, "le `try` doit envelopper TOUT le corps, une fois"
    assert "dispose" in ast.unparse(essais[0].finalbody)


def test_la_raison_est_ECRITE_a_cote_du_correctif() -> None:
    """Sans la raison, le `try` large se « simplifie » au prochain passage.

    Un `finally` déplacé d'une indentation ne se lit pas comme un correctif :
    il se lit comme un style. La mesure qui le justifie est donc dans le code,
    pas seulement dans le document.
    """
    texte = (TESTS / "test_isin_ticker.py").read_text(encoding="utf-8")
    bloc = texte[texte.index("async def _go") : texte.index("return asyncio.run")]
    assert "D293" in bloc
    assert "no active connection" in bloc
    assert "2.0.52" in bloc and "2.1.10" in bloc


# --- 2. la garde transverse, et c'est elle qui compte ----------------------


@pytest.mark.parametrize(
    "fichier",
    sorted(TESTS.glob("test_*.py")),
    ids=lambda p: p.name,
)
def test_AUCUN_fichier_ne_jette_son_moteur_sous_une_session(fichier: pathlib.Path) -> None:
    """42 fichiers montent un vrai moteur sqlite ; un seul était fautif.

    La garde est paramétrée par fichier, et pas repliée en une seule assertion
    sur l'ensemble : un échec doit nommer LE fichier, sinon le relevé est à
    refaire à la main. C'est la même raison qui fait que la suite épingle les
    compteurs d'outils MCP par module et pas seulement en total.
    """
    lignes = _dispose_sous_une_session(ast.parse(fichier.read_text(encoding="utf-8")))
    assert lignes == [], (
        f"{fichier.name} appelle dispose() ligne(s) {lignes} alors qu'une session "
        "est encore ouverte : sortez le `finally` du bloc `async with`"
    )


def test_la_garde_COUVRE_bien_tout_le_dossier_de_tests() -> None:
    """Restreindre la liste paramétrée est le moyen le plus simple de la vider.

    Mesuré pendant les défis de ce lot : remplacer `sorted(TESTS.glob("test_*.py"))`
    par la liste d'un seul fichier — celui-ci, qui est propre — fait passer la
    garde **sans aucun échec**. Une garde dont le périmètre n'est pas lui-même
    vérifié n'est pas une garde, c'est une décoration. On épingle donc ce que la
    paramétrisation doit contenir.
    """
    couverts = {p.name for p in sorted(TESTS.glob("test_*.py"))}
    assert "test_isin_ticker.py" in couverts, "le fichier du défaut doit être couvert"
    # Mesuré : 517 fichiers `test_*.py`, dont 42 montent un vrai moteur sqlite.
    # Les planchers sont larges exprès : ils refusent l'effondrement de la
    # liste, pas une suppression légitime.
    assert len(couverts) >= 400, f"{len(couverts)} fichiers seulement"
    montent_un_moteur = {
        p.name
        for p in sorted(TESTS.glob("test_*.py"))
        if "sqlite+aiosqlite" in p.read_text(encoding="utf-8", errors="replace")
    }
    assert len(montent_un_moteur) >= 35, f"{len(montent_un_moteur)} fichiers à moteur"
    assert montent_un_moteur <= couverts


def test_la_garde_ATTRAPE_vraiment_le_motif() -> None:
    """Une garde qui ne pique pas vaut moins que pas de garde.

    Trois lots de suite ont vu des pièges tomber à zéro parce qu'ils étaient
    plus faibles que le code. On vérifie donc ici que le détecteur voit le motif
    quand il est là — sur le code fautif d'origine, recopié tel quel.
    """
    fautif = (
        "async def _go():\n"
        "    engine = create_async_engine('x')\n"
        "    async with async_sessionmaker(engine, class_=AsyncSession)() as db:\n"
        "        try:\n"
        "            return await action(db)\n"
        "        finally:\n"
        "            await engine.dispose()\n"
    )
    assert _dispose_sous_une_session(ast.parse(fautif)) == [7]


def test_la_garde_NE_PIQUE_PAS_le_motif_correct() -> None:
    """Et elle doit laisser passer les 105 appels légitimes.

    Un détecteur qui refuse aussi la bonne forme ferait abandonner la garde au
    premier faux positif — c'est ainsi que meurent les règles de dépôt.
    """
    correct = (
        "async def _go():\n"
        "    engine = create_async_engine('x')\n"
        "    try:\n"
        "        async with async_sessionmaker(engine, class_=AsyncSession)() as db:\n"
        "            return await action(db)\n"
        "    finally:\n"
        "        await engine.dispose()\n"
    )
    assert _dispose_sous_une_session(ast.parse(correct)) == []


# --- 3. ce que le document doit dire ---------------------------------------


def test_le_document_dit_que_le_constat_etait_FAUX() -> None:
    texte = (ROOT / "docs" / "phase0" / "d293-moteur-jete-sous-la-session.md").read_text(
        encoding="utf-8"
    )
    debut = texte.index("Le constat tel qu'il était noté")
    section = texte[debut : debut + 1400]
    assert "en compagnie non plus" in section
    assert "la CI, elle, le voit passer" in section


def test_le_document_porte_les_DEUX_versions_mesurees() -> None:
    """Dire « ça dépend de la version » sans les deux numéros n'apprend rien.

    C'est le reproche que le dépôt se fait sur les compteurs d'outils MCP :
    une affirmation sans sa mesure se recopie et se périme.
    """
    texte = (ROOT / "docs" / "phase0" / "d293-moteur-jete-sous-la-session.md").read_text(
        encoding="utf-8"
    )
    assert "2.0.52" in texte and "2.1.10" in texte
    assert "12 284" in texte, "le verdict de la CI doit être chiffré"
