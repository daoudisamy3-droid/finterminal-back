"""D251 (reste) — cinq paramètres libres, et ce qu'ils écrivaient dans Redis.

Les cinq constats ne disaient PAS la même chose, et c'est ce que les critères
poussés d'avance (`docs/phase0/d251-parametres-libres-reste.md`, commit
`82447444`) ont servi à séparer :

| constat | famille | mesuré |
|---|---|---|
| F59 | **collision** de clé | 2 couples de requêtes sur 3 donnaient la MÊME clé |
| F67 | **durée** d'une entrée fausse | un vide, un illisible et un absent, gardés 7 jours |
| F66 | **volume** d'une entrée | brut = **28 fois** ses parsés ; 30,4 Gio sur le bulk |
| F38, F45 | **cardinalité** | **2,5 × 10^14** identifiants pour UNE série |

Les quatre critères tiennent, donc les cinq constats tiennent. Et chacun a
rendu quelque chose que l'audit n'avait pas dit.
"""

from __future__ import annotations

import json

import pytest

from app.cache import Cache, payload_exceeds
from app.config import CACHE_TTL, MAX_CACHED_PAYLOAD_BYTES
from app.services.edgar import EDGARService
from app.services.yfinance_service import _df_to_dict, _statement_ttl_key


# ---------------------------------------------------------------------------
# F59 — la collision de clé
# ---------------------------------------------------------------------------


def _ancienne_forme(symbol, query, forms, start, end, offset, ciks):
    """La clé telle qu'elle était construite avant ce lot."""
    return Cache.build_key(
        "edgar",
        "filings_search_bounded",
        f"{symbol}:{query}:{forms}:{start}:{end}:{offset}:{ciks}:v1",
    )


def _nouvelle_forme(symbol, query, forms, start, end, offset, ciks):
    return Cache.build_key(
        "edgar",
        "filings_search_bounded",
        EDGARService._cache_id(symbol, query, forms, start, end, offset, ciks, "v2"),
    )


ABSENT = ("AAPL", None, None, None, None, 0, "0000320193")
MOT_NONE = ("AAPL", "none", "none", "none", "none", 0, "0000320193")


def test_la_collision_EXISTAIT_vraiment_et_le_test_la_reproduit() -> None:
    """C1, le critère : trouver un couple de requêtes à la clé identique.

    Chercher le mot « none » dans les dépôts d'Apple servait — et empoisonnait
    pour vingt-quatre heures — l'entrée de la recherche SANS phrase. Les deux
    requêtes sont légales par la route servie ; rien dans l'une n'est malformé.
    """
    assert _ancienne_forme(*ABSENT) == _ancienne_forme(*MOT_NONE)
    assert _ancienne_forme(*ABSENT).endswith("NONE:NONE:NONE:NONE:0:0000320193:V1")


def test_le_correctif_SEPARE_l_absence_du_mot_qui_la_nomme() -> None:
    """`json.dumps` tranche : `null` sans guillemets, `"none"` avec.

    Et les guillemets survivent au passage en MAJUSCULES de `build_key`, qui
    est précisément ce qui confondait les deux.
    """
    assert _nouvelle_forme(*ABSENT) != _nouvelle_forme(*MOT_NONE)
    assert "NULL" in _nouvelle_forme(*ABSENT)
    assert '"NONE"' in _nouvelle_forme(*MOT_NONE)


def test_la_faille_n_etait_PAS_une_injection_de_separateur() -> None:
    """Le troisième couple ne collisionnait pas, et la raison vaut d'être dite.

    Écrire des deux-points dans la phrase décale le NOMBRE de champs, et deux
    identifiants de longueurs différentes ne se confondent pas. Chercher à
    échapper le séparateur aurait donc corrigé un défaut qui n'existait pas,
    en laissant celui qui existait.
    """
    a = _ancienne_forme("X", None, "8-K", None, None, 0, "1,2")
    b = _ancienne_forme("X", "8-K:None:None:0:1", None, None, None, 2, "")
    assert a != b, "l'injection de séparateur ne produisait PAS la collision"
    assert a.count(":") != b.count(":")


@pytest.mark.parametrize(
    "champs",
    [
        ("AAPL", None, None, None, None, 0, "1"),
        ("AAPL", "null", None, None, None, 0, "1"),
        ("AAPL", "", None, None, None, 0, "1"),
        ("AAPL", "a,b", None, None, None, 0, "1"),
        ("AAPL", '"', None, None, None, 0, "1"),
        ("AAPL", "[1,2]", None, None, None, 0, "1"),
    ],
)
def test_aucun_couple_de_ces_requetes_ne_partage_une_cle(champs) -> None:
    """Six valeurs choisies pour se ressembler une fois encodées — aucune ne collisionne.

    `null` écrit à la main, la chaîne vide, une virgule, un guillemet, un
    tableau : chacune aurait pu se confondre avec la syntaxe de l'encodage.
    """
    autres = [
        ("AAPL", None, None, None, None, 0, "1"),
        ("AAPL", "null", None, None, None, 0, "1"),
        ("AAPL", "", None, None, None, 0, "1"),
        ("AAPL", "a,b", None, None, None, 0, "1"),
        ("AAPL", '"', None, None, None, 0, "1"),
        ("AAPL", "[1,2]", None, None, None, 0, "1"),
    ]
    cle = _nouvelle_forme(*champs)
    jumeaux = [a for a in autres if a != champs and _nouvelle_forme(*a) == cle]
    assert jumeaux == [], f"collision avec {jumeaux}"


def test_la_version_de_cle_a_BOUGE_de_v1_a_v2() -> None:
    """Sans bump, les entrées empoisonnées survivraient leurs 24 heures.

    Le correctif ne sert à rien tant que l'ancienne entrée est encore servie :
    c'est la règle de cache du dépôt, appliquée à une clé qui change de FORME
    et non de contenu.
    """
    import pathlib

    source = pathlib.Path(EDGARService.__module__.replace(".", "/") + ".py").read_text(
        encoding="utf-8"
    )
    assert '"v2"' in source.split("filings_search_bounded")[1][:200]


def test_les_deux_familles_de_recherche_passent_par_le_MEME_encodage() -> None:
    """Corriger une seule des deux aurait laissé l'autre collisionner.

    `/filings/search` et sa variante bornée construisent leur clé par le même
    helper : un correctif local à l'une se serait périmé au premier appelant
    de l'autre.
    """
    import pathlib

    source = pathlib.Path(EDGARService.__module__.replace(".", "/") + ".py").read_text(
        encoding="utf-8"
    )
    assert source.count("self._cache_id(") >= 2
    assert 'f"{symbol}:{query}:{ciks}' not in source, "l'ancienne forme a disparu"


# ---------------------------------------------------------------------------
# F67 — la durée d'un vide
# ---------------------------------------------------------------------------


class _CadreVide:
    empty = True


class _CadreIllisible:
    empty = False

    def to_dict(self, orient):
        raise ValueError("colonne manquante, comme une panne de parse")


def test_le_vide_l_illisible_et_l_absent_sont_INDISCERNABLES() -> None:
    """C2, et c'est PIRE que ce que l'audit affirmait.

    L'audit parlait d'un relevé VIDE gardé sept jours. La mesure a trouvé que
    `_df_to_dict` rend `{}` dans TROIS cas, dont une **exception de parse** —
    donc une coupure passagère de la source devenait « cet émetteur ne publie
    pas de comptes » pour une semaine.
    """
    assert _df_to_dict(_CadreVide()) == _df_to_dict(_CadreIllisible()) == _df_to_dict(None) == {}


def test_un_releve_SANS_comptes_ne_vit_plus_que_dix_minutes() -> None:
    """Dix minutes amortissent une rafale ; sept jours figent une panne."""
    assert _statement_ttl_key({}) == "input_unavailable"
    assert CACHE_TTL["input_unavailable"] == 600
    assert CACHE_TTL["fundamentals"] == 604800
    assert CACHE_TTL["input_unavailable"] * 1008 == CACHE_TTL["fundamentals"]


def test_un_releve_AVEC_des_comptes_garde_ses_sept_jours() -> None:
    """Le correctif ne raccourcit QUE les entrées sans donnée.

    Raccourcir aussi les bonnes aurait multiplié les appels Yahoo par mille
    sur l'écran le plus consulté, pour corriger un défaut qui ne les touche
    pas.
    """
    assert _statement_ttl_key({"2025-09-30": {"Total Revenue": 1.0}}) == "fundamentals"


def test_le_TTL_court_est_pose_sur_les_TROIS_releves() -> None:
    """Compte de résultat, bilan ET flux : le défaut était dans les trois.

    N'en corriger qu'un aurait laissé l'écran des fondamentaux servir deux
    relevés frais et un troisième figé une semaine — plus difficile à
    diagnostiquer que le défaut entier.
    """
    import pathlib

    source = pathlib.Path("app/services/yfinance_service.py").read_text(encoding="utf-8")
    # 3-1b : une QUATRIÈME lecture prend la même règle, `get_shares_full` — une
    # série d'actions vide n'est pas « aucune action » non plus. Les trois relevés
    # restent couverts : chacun est vérifié par son nom ci-dessous.
    assert source.count("ttl_key_of=_statement_ttl_key") == 4
    for namespace in ('f"financials_{period}"', 'f"balance_{period}"', 'f"cashflow_{period}"', '"shares_full_v1"'):
        after = source.split(namespace, 1)[1][:400]
        assert "ttl_key_of=_statement_ttl_key" in after, namespace


# ---------------------------------------------------------------------------
# F66 — le volume du companyfacts brut
# ---------------------------------------------------------------------------


def test_le_companyfacts_brut_ne_va_PLUS_en_cache() -> None:
    """C3 : x28 mesuré, donc au-dessus du seuil de dix décidé d'avance.

    Les deux portes du brut passent `skip_cache` — celle par symbole et celle
    par CIK. Ne fermer que la première aurait laissé la résolution d'entité
    écrire jusqu'à trois archives complètes par émetteur.
    """
    import pathlib

    source = pathlib.Path("app/services/edgar.py").read_text(encoding="utf-8")
    bloc = source.split("async def get_company_facts(")[1].split("async def get_submissions")[0]
    assert bloc.count("skip_cache=True") == 2


def test_le_PARSE_reste_cache_et_c_est_tout_l_arbitrage() -> None:
    """On ne retire pas un cache, on retire le PLUS GROS des deux.

    Le payload parsé pèse un vingt-huitième du brut et reste caché sept
    jours : la lecture répétée ne coûte toujours rien. Ce qui disparaît est
    l'archive de 4 Mio gardée une semaine pour économiser UN appel.
    """
    import pathlib

    source = pathlib.Path("app/services/edgar.py").read_text(encoding="utf-8")
    assert "_FUNDAMENTALS_LONG_CACHE_VERSION" in source
    bloc = source.split("async def get_fundamentals_long")[1].split("async def get_quarters_10q")[0]
    assert 'await self.cache.set(cache_key, parsed, CACHE_TTL["fundamentals"])' in bloc, (
        "le payload PARSÉ reste écrit sept jours"
    )
    assert "skip_cache" not in bloc, "et il n'hérite PAS du saut du brut"


def test_la_docstring_porte_le_PRIX_du_retrait_et_pas_seulement_son_gain() -> None:
    """+1 appel SEC contre −90,4 % de Redis : les deux chiffres, ou aucun.

    Un correctif qui n'annonce que son gain ne se relit pas : la session
    suivante ne saura pas ce qu'elle rouvre en le défaisant.
    """
    doc = EDGARService.get_company_facts.__doc__ or ""
    assert "90,4" in doc, "le gain mesuré"
    assert "+1 appel" in doc, "le prix mesuré"
    assert "30,4 Gio" in doc, "l'extrapolation à l'univers"


# ---------------------------------------------------------------------------
# F38, F45 — la cardinalité, et ce que le plafond ne fait PAS
# ---------------------------------------------------------------------------


def test_le_plafond_borne_l_ECRITURE_jamais_la_REPONSE() -> None:
    """La contrainte du protocole, vérifiée sur la fonction elle-même.

    `payload_exceeds` ne lève pas, ne tronque pas, ne transforme rien : elle
    rend une taille. L'appelant sert sa réponse dans les deux cas.
    """
    petit = {"observations": [{"date": "2026-12-26", "value": "4.21"}]}
    assert payload_exceeds(petit, MAX_CACHED_PAYLOAD_BYTES) is None
    # 20 000 observations pèsent 0,92 Mio, SOUS le plafond : la première
    # version de ce test l'avait supposé au-dessus et s'est fait démentir.
    # C'est la mesure qui fixe la bascule, pas l'intuition du gros chiffre.
    assert payload_exceeds(
        {"observations": [{"date": "2026-12-26", "value": "4.21"}] * 20_000},
        MAX_CACHED_PAYLOAD_BYTES,
    ) is None
    gros = {"observations": [{"date": "2026-12-26", "value": "4.21"}] * 30_000}
    taille = payload_exceeds(gros, MAX_CACHED_PAYLOAD_BYTES)
    assert isinstance(taille, int) and taille > MAX_CACHED_PAYLOAD_BYTES


def test_le_refus_rend_sa_TAILLE_et_pas_un_booleen() -> None:
    """« Non écrit » sans l'octet est un refus qu'on ne peut pas instruire."""
    gros = {"x": "a" * (MAX_CACHED_PAYLOAD_BYTES + 10)}
    taille = payload_exceeds(gros, MAX_CACHED_PAYLOAD_BYTES)
    assert taille is not None and taille >= MAX_CACHED_PAYLOAD_BYTES + 10


def test_le_plafond_mesure_EXACTEMENT_la_serialisation_que_le_cache_ecrit() -> None:
    """Ce test a été écrit pour autre chose, et la mesure l'a corrigé.

    Il affirmait d'abord qu'un objet « non sérialisable » ne serait pas
    déclaré trop gros. Faux : `json.dumps(..., default=str)` **n'échoue
    presque jamais** — il convertit en chaîne ce qu'il ne sait pas encoder, y
    compris un ensemble d'objets quelconques, qui est ressorti à 164 octets.

    Mais c'est le bon comportement, et c'est ce que le test garde maintenant :
    `payload_exceeds` emploie **le même `default=str` que `Cache.set`**. Une
    sérialisation différente mesurerait un AUTRE payload que celui qui part
    dans Redis, et le plafond porterait sur un chiffre qui n'existe nulle
    part. Mesurer avant d'écrire n'a de sens que si on mesure la même chose.
    """
    import json as _json

    class _Refractaire:
        pass

    valeur = {"x": {_Refractaire()}, "y": [1, 2, 3]}
    attendu = len(_json.dumps(valeur, default=str).encode("utf-8"))
    assert payload_exceeds(valeur, 10) == attendu
    assert payload_exceeds(valeur, attendu) is None, "l'égalité stricte ne dépasse pas"
    assert payload_exceeds(valeur, attendu - 1) == attendu


def test_le_plafond_laisse_passer_TOUT_ce_qu_un_agent_peut_recevoir() -> None:
    """Le mégaoctet n'est pas tiré au sort : c'est cinq fois le plafond MCP.

    Rien de ce qui tient dans une réponse MCP n'est jamais refusé au cache, et
    le tableau de bord écrit des entrées quatre-vingt-cinq fois plus petites.
    """
    assert MAX_CACHED_PAYLOAD_BYTES == 1_048_576
    plafond_mcp = 200_000
    assert MAX_CACHED_PAYLOAD_BYTES > 5 * plafond_mcp
    une_observation = len(json.dumps(
        {"realtime_start": "2026-12-26", "realtime_end": "2026-12-26",
         "date": "2026-12-26", "value": "4.21"}
    ))
    assert une_observation == 101
    assert MAX_CACHED_PAYLOAD_BYTES // une_observation > 10_000


def test_le_plafond_n_est_pose_QUE_la_ou_les_parametres_sont_LIBRES() -> None:
    """Un plafond général aurait cessé de cacher l'index de JPM, à 4,5 Mo.

    C'est exactement la donnée dont le parse est ce que le cache existe pour
    éviter. Le plafond se pose où un appelant peut faire varier sans borne,
    pas partout — et `Cache.set` reste sans plafond par défaut.
    """
    import inspect

    assert "max_bytes" not in inspect.signature(Cache.set).parameters


def test_ce_que_le_plafond_NE_FAIT_PAS_est_ECRIT() -> None:
    """Il borne le volume d'UNE entrée, pas leur NOMBRE — et c'est dit.

    2,5 × 10^14 identifiants restent atteignables sur une seule série. Seule
    la politique d'éviction de Redis les borne, et c'est de l'infrastructure.
    Un correctif qui laisserait croire la cardinalité fermée serait pire que
    pas de correctif : on cesserait de chercher.
    """
    import pathlib

    doc = pathlib.Path("app/config.py").read_text(encoding="utf-8")
    bloc = doc.split("MAX_CACHED_PAYLOAD_BYTES")[0][-2500:]
    assert "cardinalité" in bloc.lower()
    assert "éviction" in bloc.lower()
    assert "2,5 × 10^14" in bloc or "10^14" in bloc


# ---------------------------------------------------------------------------
# Le defi 8 est tombe a ZERO : retirer le plafond de FRED ne cassait RIEN.
#
# Les tests ci-dessus interrogent `payload_exceeds` et la constante, jamais
# les DEUX CLIENTS qui doivent les appeler. C'est la meme lecon qu'en D283,
# rencontree une seconde fois en deux lots : **un test de fonction pure ne
# prouve pas son cablage.** Ce qui suit exerce les clients.
# ---------------------------------------------------------------------------


class _CacheEspion(Cache):
    """Un cache qui ENREGISTRE ce qu'on lui demande d'ecrire, et rien d'autre."""

    def __init__(self) -> None:
        self.redis = None
        self.ecrites: list[tuple[str, int]] = []

    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        self.ecrites.append((key, ttl))


class _Reponse:
    status_code = 200

    def __init__(self, charge) -> None:
        self._charge = charge

    def json(self):
        return self._charge


def _observations(n: int) -> dict:
    return {
        "observations": [
            {"realtime_start": "2026-12-26", "realtime_end": "2026-12-26",
             "date": "2026-12-26", "value": "4.21"}
            for _ in range(n)
        ]
    }


@pytest.mark.parametrize(
    "n, attendu_ecrit",
    [(120, True), (8_000, True), (30_000, False)],
)
def test_le_client_FRED_ecrit_sous_le_plafond_et_PAS_au_dessus(
    monkeypatch, n, attendu_ecrit
) -> None:
    """Le cablage, exerce : on appelle `_get` et on regarde ce qui part en cache.

    120 observations (le tableau de bord) et 8 000 (une lecture profonde du
    front) sont ECRITES ; 30 000 ne le sont pas. Et dans les TROIS cas la
    reponse est servie — c'est la contrainte du protocole, et elle se verifie
    ici sur la valeur rendue, pas sur une intention.
    """
    import asyncio

    from app.services import fred as fred_mod

    client = fred_mod.FredClient("cle-de-test", _CacheEspion())
    charge = _observations(n)

    async def _faux_get(url, **kw):
        return _Reponse(charge)

    monkeypatch.setattr(client.client, "get", _faux_get)
    monkeypatch.setattr(client.limiter, "acquire", lambda: asyncio.sleep(0))

    rendu = asyncio.run(
        client._get("/series/observations", {"series_id": "DGS10"},
                    "observations", "v2:DGS10", "macro")
    )
    espion = client.cache
    assert rendu == charge, "la reponse est SERVIE dans tous les cas"
    assert bool(espion.ecrites) is attendu_ecrit, (
        f"{n} observations : ecrit={bool(espion.ecrites)}, attendu {attendu_ecrit}"
    )


def test_les_DEUX_clients_a_parametres_libres_portent_le_plafond() -> None:
    """FRED et la BCE, pas l'un sans l'autre.

    F45 nommait FRED et F38 la BCE : ce sont deux constats distincts de la
    meme famille, et corriger un seul aurait laisse l'autre grossir. Les deux
    importent la MEME constante depuis `app/config.py` — une valeur recopiee
    aurait diverge au premier ajustement.
    """
    import pathlib

    for chemin in ("app/services/fred.py", "app/services/ecb.py"):
        source = pathlib.Path(chemin).read_text(encoding="utf-8")
        assert "payload_exceeds(" in source, f"{chemin} n'appelle pas le plafond"
        assert "MAX_CACHED_PAYLOAD_BYTES" in source
        assert "MAX_CACHED_PAYLOAD_BYTES = " not in source, (
            f"{chemin} REDEFINIT le plafond au lieu de l'importer"
        )


def test_le_refus_d_ecrire_est_JOURNALISE_avec_son_chiffre() -> None:
    """Un cache qui refuse en silence est un cache qu'on croit chaud.

    Le journal porte l'octet mesure et le plafond : sans eux, un lot futur
    verrait des appels FRED repetes sans pouvoir dire pourquoi.
    """
    import pathlib

    for chemin in ("app/services/fred.py", "app/services/ecb.py"):
        source = pathlib.Path(chemin).read_text(encoding="utf-8")
        bloc = source.split("payload_exceeds(")[1][:600]
        assert "logger.info(" in bloc
        assert "non mis en cache" in bloc
